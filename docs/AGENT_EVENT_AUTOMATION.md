# ERP03 Agent Event Automation

## Architecture

ERP event producers call `POST /api/v1/agents/events`. The API authenticates the user,
checks the tenant-scoped `agent.events.execute` permission, validates the event allowlist
and payload size, then persists a pending `Operation` in PostgreSQL. It returns HTTP 202;
it never runs an agent task in the request process.

The existing `app.workers.operations` worker claims operations using PostgreSQL row locks
(`FOR UPDATE SKIP LOCKED`), lease heartbeats and bounded retry/backoff. It dispatches
only registered handlers. `agent.event.evaluate` evaluates the supported event policy
and commits an auditable result into the same operation record.

## Supported events

| Event | Required data | Proposed action |
|---|---|---|
| `inventory.low_stock` | `available_quantity`, `reorder_point` | Draft replenishment (approval required) |
| `sales.payment.overdue` | `days_overdue`, `outstanding_balance` | Draft collection follow-up (approval required) |
| `sales.invoice.created` | none | Record observation |

The runtime is deterministic by design. It does not execute model-generated code,
arbitrary shell commands, arbitrary URLs, or external side effects. Approval-gated
proposals are stored as results; a separate audited approval-and-action workflow is
required before any purchase, payment, email, or other consequential mutation.

## API

Submit an event:

```http
POST /api/v1/agents/events
Authorization: Bearer <access-token>
X-Idempotency-Key: inv-low-stock-00001
Content-Type: application/json

{
  "event_name": "inventory.low_stock",
  "event_data": {"available_quantity": 0, "reorder_point": 5}
}
```

Poll its state:

```http
GET /api/v1/agents/events/agent-event:<business-uuid>:inv-low-stock-00001
Authorization: Bearer <access-token>
```

Possible states are `pending`, `processing`, `committed`, `failed`, and
`reconciliation_required`. Reusing an idempotency key with a different command is
rejected by the existing orchestration service.

## Run and deploy

Apply database migrations before starting the API and worker:

```bash
cd ERP-BACKEND
alembic upgrade head
python -m app.workers.operations
```

Compose deployments run a dedicated `agent-worker` process. Scale workers horizontally;
PostgreSQL row-level claims prevent two workers from processing the same operation.
Set `OPERATION_WORKER_POLL_SECONDS`, `OPERATION_WORKER_HEARTBEAT_SECONDS`, and
`OPERATION_WORKER_STALE_SECONDS` to tune polling and lease recovery.

## Monitoring and operations

Operation transitions and retries are exported by the worker Prometheus endpoint at
`http://agent-worker:9101/metrics` on the internal Compose network. The worker exposes
`erp03_operation_queue_depth{state=...}` and
`erp03_operation_oldest_pending_age_seconds` gauges, alongside operation transition and
retry counters. The worker container healthcheck probes its local metrics endpoint.
Alert on growing pending/failed counts, oldest-event age, repeated lease loss, retry
exhaustion, and heartbeat failures. The API `/metrics` endpoint remains bearer-authenticated.
Do not log event payloads, credentials, access tokens, or personal data.

## Security controls

- JWT authentication and tenant-scoped RBAC.
- Event allowlist and 16 KiB JSON payload limit.
- Idempotency key required; cross-command replay is rejected.
- Registered handlers only; no dynamic code/tool execution.
- Approval required for consequential proposals.
- PostgreSQL is the source of truth; Redis is not the job ledger.
- Worker runs as a separate process with graceful shutdown and bounded DB pool.
