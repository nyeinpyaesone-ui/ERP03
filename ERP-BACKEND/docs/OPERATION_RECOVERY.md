# ERP03 Durable Operation Recovery Runbook

## Safety invariants

- PostgreSQL is authoritative for operation state and ERP business records.
- An operation is `committed` only when its domain transaction commits.
- POS invoice, payment, stock-balance, stock-movement and operation-result writes must commit or roll back together.
- The SQLite transaction journal is not proof that a sale or other business mutation succeeded.
- Reuse the original idempotency key for a retry. Never invent a new key to force a retry.

## Operation lifecycle

| State | Meaning | Operator action |
|---|---|---|
| `pending` | Durable command is waiting to be claimed | Allow the worker to claim it |
| `processing` | A worker owns a time-limited lease | Check owner and last heartbeat before recovery |
| `committed` | Domain mutation and operation result committed atomically | Treat as complete; replay only with the same idempotency key |
| `failed` | Attempt failed and bounded backoff is scheduled | Inspect stable error code and retry count |
| `reconciliation_required` | Retry limit reached; automatic retry stops | Manual review; do not blindly retry |
| `cancelled` | Operation was manually stopped | Terminal; preserve audit record |

Legal transitions are enforced by `OperationState.can_transition_to` and `OperationService`. Retry backoff is exponential and capped at one hour; `max_retries` bounds automatic attempts.

## Lease semantics

- A claim sets `state=processing`, `claimed_by` and `claimed_at` with a conditional update, so two workers cannot both own the same row.
- `heartbeat(operation_id)` extends the lease by advancing `updated_at`, and refuses when the caller no longer owns a `processing` row.
- `reconcile_stale` reclaims rows whose `updated_at` is older than `OPERATION_WORKER_STALE_SECONDS`. The reclaim counts as a failed attempt and applies the normal retry backoff.
- Keep `OPERATION_WORKER_HEARTBEAT_SECONDS` strictly below `OPERATION_WORKER_STALE_SECONDS`; startup validation rejects other values. A handler that blocks longer than the stale window without a heartbeat can be reclaimed while it is still running, so keep handlers short or raise the stale window rather than the heartbeat.
- Reclaiming a POS sale is safe because the handler verifies the committed invoice, items and payments before completing the operation; it never re-charges the customer.

## Read-only triage

Run against the intended environment using a read-only database role:

```sql
SELECT
    operation_id,
    operation_type,
    business_id,
    branch_id,
    state,
    retry_count,
    max_retries,
    backoff_until,
    claimed_by,
    claimed_at,
    committed_at,
    updated_at,
    error_code
FROM operations
WHERE state IN (
    'pending',
    'processing',
    'failed',
    'reconciliation_required'
)
ORDER BY updated_at ASC;
```

Do not select or print `payload_json` or `error_message` into shared logs or tickets; they may contain sensitive business context. Use `operation_id` as the primary correlation key. When a trusted request ID is present in the operation payload, transition logs include it without logging the payload.

## Recovery procedure

1. Confirm the environment, database identity and current application revision.
2. Inspect the operation row and its timestamps, retry count, error code and worker owner.
3. For `processing`, confirm the worker is stopped or its lease has expired. A live worker should renew the lease with `OperationService.heartbeat(operation_id)`. 
4. For `failed`, wait until `backoff_until` and let the worker claim it through `claim_next()`.
5. For `reconciliation_required`, stop automatic retries. Verify the invoice, payment records, stock balance and stock movements before any manual action.
6. For `committed`, use the stored result and original idempotency key. Do not create a compensating sale merely because the client timed out.
7. Record the operator, operation ID, evidence, decision and approval in the incident/change record.

Never update operation states directly with SQL, delete journal rows, or manually decrement/increment stock to make a dashboard appear consistent. Use the domain service and its idempotency contract.

## Worker lifecycle

The repository now includes:
- `python -m app.workers.operations`: polling worker with graceful SIGINT/SIGTERM shutdown.
- Explicit operation-handler registry; unregistered operation types go directly to `reconciliation_required`.
- PostgreSQL-backed claim/lease, heartbeat, stale recovery, bounded transient retry and permanent-failure escalation.
- A read-only `pos.sale` reconciliation handler. It verifies invoice identity, line totals, payment totals and stock movements; it never replays a payment or stock decrement.
- A separate Kubernetes Deployment using the backend image, no SQLite PVC, and `PROCESS_ROLE=worker` with a bounded two-connection pool.
- An operator-approved manual reconciliation command that records an immutable audit row in the same transaction as the manual claim.

Run the worker from `ERP-BACKEND`:

```bash
ENVIRONMENT=development PROCESS_ROLE=worker DATABASE_URL=postgresql+asyncpg://... python -m app.workers.operations
```

A manual reconciliation attempt requires an explicit operator, reason and confirmation:

```bash
python -m app.workers.operations reconcile --operation-id OPERATION_ID --operator OPERATOR_ID --reason "Verified invoice, payment and stock evidence" --confirm
```

The manual command is permitted only for `reconciliation_required` operations and executes the registered handler. It does not accept arbitrary SQL or replay financial side effects.

**Deployment status:** implementation and manifest are present in the PR branch; no staging or production deployment has been performed. PostgreSQL crash/restart, ambiguous-commit and multi-replica evidence must pass before production qualification.

## Validation

From `ERP-BACKEND` in the matching checkout:

```bash
pytest -q tests/test_orchestration_service.py tests/test_erp_integration.py
ruff check app tests alembic
ruff format --check app tests alembic
```

PostgreSQL is required for the independent-session claim and concurrent idempotency tests. SQLite-only results do not qualify multi-replica concurrency.
