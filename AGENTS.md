# ERP03 — Agent Instructions

FastAPI backend (`ERP-BACKEND/`), React/Vite frontend (`frontend/`), Terraform + Kubernetes (`infra/`). Modular monolith, one deployable unit. Root `tests/` holds CI workflow-contract tests, not app tests.

## Completion contract

```bash
bash scripts/agent/bootstrap.sh   # idempotent; creates .venv, installs backend + frontend deps
bash scripts/agent/verify.sh      # the only completion gate
```

A task is not complete without `RESULT PASS`. Quote `.agent/evidence/<stamp>.json` and the `RESULT` line. `make agent-verify` = `scripts/agent/verify.sh` = `scripts/qualify.sh` (ruff → compile → migrate → pytest → frontend build). Do not invent a second gate.

## Commands

Run from repo root unless noted.

| Purpose | Command |
|---|---|
| Gate | `bash scripts/agent/verify.sh` |
| Backend lint | `cd ERP-BACKEND && ruff check app tests alembic && ruff format --check app tests alembic` |
| Black (CI-only) | `black --check <changed .py>` — black 26.10.1 from `dev-requirements.txt`, not installed by bootstrap |
| Typecheck (CI gate) | `cd ERP-BACKEND && ../.venv/bin/python -m mypy app/ --ignore-missing-imports --no-error-summary` |
| Tests | `cd ERP-BACKEND && ../.venv/bin/pytest -q` → 97 passed, 3 skipped on SQLite |
| One test | `cd ERP-BACKEND && ../.venv/bin/pytest tests/test_api.py -k <name> -q` |
| Force PostgreSQL | `QUALIFY_REQUIRE_POSTGRES=1 bash scripts/agent/verify.sh` (runs the 3 skipped lock tests) |
| Workflow contracts | `.venv/bin/python -m unittest discover -s tests -p "test_*_contracts.py" -v` (also `test_docker_image_workflow.py`) |
| Alembic head | `cd ERP-BACKEND && ../.venv/bin/alembic heads` → `0009_invoice_numbering_index` |
| Migrate | `cd ERP-BACKEND && DATABASE_URL=<url> ../.venv/bin/alembic upgrade head` |
| Frontend build | `./scripts/build-frontend.sh` (Vite 8.4.0, React 19) |
| Frontend lint/test | `cd frontend && npm run lint && npm test` |
| API | `cd ERP-BACKEND && ../.venv/bin/uvicorn app.main:app --port 8000` |
| Worker | `cd ERP-BACKEND && PROCESS_ROLE=worker ../.venv/bin/python -m app.workers.operations` |

CI is Python 3.12 / Node 22; this workspace runs Python 3.14 / Node 22. `scripts/qualify.sh` falls back to `sqlite+aiosqlite:////tmp/erp03-qualify.sqlite3` when PostgreSQL is unreachable and records `used_pg:false`.

## GitHub / CI quirks (hard-earned)

- `pull_request` workflows only fire when the PR base is **`main`**. Retargeting an existing PR may not trigger them; opening a fresh PR from the same branch does.
- Workflows are read from the PR merge commit, so a branch that restores `.github/workflows/` gets checks even while `main` has none.
- An empty YAML job (a `job-name:` with no body) makes GitHub reject the whole workflow as a zero-job `startup_failure`. Validate edits with `actionlint`; `.github/actionlint.yaml` declares the self-hosted `erp03-k8s` label.
- Actions policy is `allowed_actions: selected` + `sha_pinning_required`. Third-party actions that are not GitHub-owned/verified are rejected before any job starts — that produced the #268/#333 zero-job failures. Install tools with checksum-pinned downloads (see `policy.yml`, `iac.yml`).
- Every `uses:` must be a 40-char SHA. Audit: `python scripts/pin-github-actions.py --check` (91 refs).
- `main` ruleset: 1 approval, thread resolution, deployments to `copilot`/`Docker01`; the required-checks list is empty. Do not use the admin bypass.
- CI gates that local `ruff` misses: Black, `mypy app/`, `conftest` OPA on `kustomize build` output, `terraform fmt/validate/plan`, and the root workflow-contract tests.

## Invariants

| Invariant | Check |
|---|---|
| Actions SHA-pinned | `python scripts/pin-github-actions.py --check` |
| Single Alembic head | `alembic heads` → `0009_invoice_numbering_index` |
| `Settings.extra="forbid"` | An undeclared env var crashes startup (`app/core/config.py`) |
| Production rejects SQLite | `ENVIRONMENT=production` + SQLite URL → `ValueError` |
| Ruff config | Root `pyproject.toml`: py312, 100 cols; `alembic/versions` excluded from `src` but still linted |
| Evidence ignored | `.agent/` is gitignored; a few legacy evidence files are force-tracked — don't add more |

## Environment & secrets

- `ERP-BACKEND/.env` — backend runtime. `.env.compose` — Compose only; the backend never reads it (`extra="forbid"`).
- `PROCESS_ROLE=api|worker`; the worker pool is capped at 2 pooled + 2 overflow connections.
- Never commit `.env*`, `secrets/`, or `.agent/`.
- `scripts/deploy-production.sh` is intentionally a fail-closed guard (exit 78). Do not turn it into a deployer; the production overlay still has `REPLACE_WITH_REAL_*` digests.

## Domain logic (easy to break)

POS sale (`app/services/sales.py`):
- Fingerprint = SHA-256(canonical JSON); key = `{business_id}:{client_idempotency_key}`.
- Conflicts: `IDEMPOTENCY_PAYLOAD_MISMATCH` | `IDEMPOTENCY_KEY_REUSED`.
- Lock order: Branch (`FOR UPDATE`, serializes `invoice_no`) → Warehouse/Customer/Product; savepoint per item/payment; duplicate `invoice_no` → replay.

Orchestration (`app/services/orchestration.py`, `app/workers/operations.py`):
- `PENDING → PROCESSING → COMMITTED | FAILED → RECONCILIATION_REQUIRED | CANCELLED`.
- Claim is a conditional UPDATE; `SKIP LOCKED` on PostgreSQL, `FOR UPDATE` on SQLite. Backoff `2^retry_count`, capped at 1 h.
- The lease is `updated_at`; `heartbeat` advances it and `reconcile_stale` reclaims rows older than `OPERATION_WORKER_STALE_SECONDS`. Keep heartbeat < stale (startup validation enforces it). Reclaim counts as a failed attempt.
- POS reclaim verifies the committed invoice/items/payments; it must never re-charge.
- Metrics are emitted only after commit (`app/core/operation_metrics.py`), never inside savepoints.

SQLite journal (`app/core/transaction_store.py`): WAL + `BEGIN IMMEDIATE`; legacy rows without a fingerprint → `IDEMPOTENCY_KEY_REUSED`.

## Rate limiting & TypeSafe

- `RedisRateLimitMiddleware` (`app/main.py`): Redis ZSET sliding window → 429 + `Retry-After`.
- TypeSafe is optional (`TYPESAFE_ENABLED`, `TYPESAFE_API_KEY`) and non-blocking. Act ≥ 0.70, escalate ≥ 0.40, risk ≥ 75 gates; the same command replays.

## Common tasks

- Endpoint: schema `app/schemas/<d>.py` → service `app/services/<d>.py` → route `app/api/<d>.py` → `include_router` in `app/main.py` → test. Not live until registered.
- Column: model → `alembic revision --autogenerate -m "<name>"` → review → `alembic upgrade head`.

## Boundaries

- Don't add dependencies or disable gates (`|| true`, `continue-on-error`, `# noqa`) to go green.
- Don't force-push, rewrite history, or change rulesets/credentials without explicit approval.
- Don't claim completion without quoted evidence.

## References

- `docs/agent/WORKFLOW.md`, `docs/agent/ENVIRONMENTS.md`
- `ERP-BACKEND/docs/OPERATION_RECOVERY.md`, `ERP-BACKEND/docs/OPERATION_WORKER.md`
- `docs/DEPLOY_RUNBOOK.md`, `docs/PR_MERGE_ORDER.md`
