# Operation reconciliation worker

## Runtime
The worker is a separate process in the existing modular monolith. It uses the same backend image and PostgreSQL database as the API, with `PROCESS_ROLE=worker` to cap its connection pool at two connections plus two overflow connections.

Run locally from `ERP-BACKEND`:

```bash
ENVIRONMENT=development PROCESS_ROLE=worker DATABASE_URL=postgresql+asyncpg://... python -m app.workers.operations
```

Kubernetes runs one `erp03-operation-worker` Deployment by default. It has no SQLite PVC mount and does not use Redis for durable operation state. SIGTERM/SIGINT stops polling and closes the SQLAlchemy engine; in-flight transactions roll back and remain recoverable after the lease expires.

## Handler contract
- Every operation type must be explicitly registered.
- A handler receives the claimed operation and the same PostgreSQL session/transaction used for its domain reads and writes.
- Successful handler work and the operation's COMMITTED result are committed in one PostgreSQL transaction.
- A transient exception rolls back handler work, then records FAILED with bounded exponential backoff in a separate transaction.
- A permanent domain inconsistency or missing handler moves the operation to RECONCILIATION_REQUIRED for operator review.
- The worker never replays a payment or stock decrement as a generic retry.

## POS recovery
The synchronous POS API commits invoice, invoice items, payments, stock movements and operation result atomically. The registered `pos.sale` handler is intentionally a read-only reconciliation handler: it verifies invoice identity, line totals, payment totals and stock movements, then commits the operation result. It does not create financial or inventory side effects. A pending POS operation with missing or inconsistent domain rows is escalated for manual reconciliation.

## Recovery controls
- PostgreSQL row locks and worker leases prevent concurrent claims.
- Heartbeats renew live leases; stale PROCESSING rows are recovered after the configured timeout.
- Lease expiry counts as a failed attempt: increment retry_count, apply capped exponential backoff, and move to RECONCILIATION_REQUIRED when max_retries is reached. Crashed workers therefore cannot create an unlimited immediate retry loop.
- A handler failure rolls back its domain transaction before retry metadata is written.
- Unregistered operation types and permanent invariant violations are never retried automatically.
- Inspect `operations` by `operation_id`, `state`, `retry_count`, `error_code`, `claimed_by` and timestamps before any manual recovery.
- Do not manually set an operation to COMMITTED unless the invoice, payment and stock evidence reconciles.

## Qualification branch status
The current qualification PR combines the POS transaction-outcome work from PR #312 with this worker lifecycle and targets main so repository pull-request workflows can validate the integrated diff. It remains Draft. This branch is not a production release: PR #294's fail-closed SQLite guard and PR #328's rounding policy still require independent review and integration before production qualification.

## Production gate
The manifest is an implementation artifact, not deployment evidence. Do not deploy this worker to production until the PostgreSQL concurrency, restart, ambiguous-commit, rollback and staging recovery tests pass and the PRs have independent review.
