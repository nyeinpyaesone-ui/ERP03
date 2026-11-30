# ERP03 — Agent Instructions

Production FastAPI backend (`ERP-BACKEND/`), React/Vite frontend (`frontend/`), Terraform infra (`infra/`). Single deployable unit.

## The two-command contract (everything)

Run these, in order, in every environment:

```bash
bash scripts/agent/bootstrap.sh   # idempotent; safe to re-run (creates .venv)
bash scripts/agent/verify.sh      # the only completion gate (writes .agent/evidence/*.json)
```

A task is **not** complete without `RESULT PASS`. Quote `.agent/evidence/<stamp>.json` and the `RESULT` line.

`make agent-verify` = `scripts/agent/verify.sh` = `scripts/qualify.sh` (ruff → compile → migrate → tests → frontend build). Do not run two different verification gates.

## Exact commands

Run from repo root unless noted.

| Purpose | Command |
|---------|---------|
| Bootstrap | `bash scripts/agent/bootstrap.sh` |
| Full setup (dev env) | `./scripts/setup.sh` |
| Full gate (completion) | `bash scripts/agent/verify.sh` |
| Lint + format | `cd ERP-BACKEND && ruff check app tests alembic && ruff format --check app tests alembic` |
| Tests | `cd ERP-BACKEND && pytest -q` (report the current run output; PostgreSQL-only tests must be validated against PostgreSQL CI) |
| Single test | `cd ERP-BACKEND && .venv/bin/pytest tests/test_api.py -k <name> -q` |
| Alembic head | `cd ERP-BACKEND && .venv/bin/alembic heads` (verify the current head count in the provisioned backend environment) |
| Migrate | `cd ERP-BACKEND && DATABASE_URL=<url> .venv/bin/alembic upgrade head` (before backend start) |
| Frontend build | `./scripts/build-frontend.sh` (Vite 8.4.0 from `frontend/package-lock.json`) |
| Start backend | `cd ERP-BACKEND && .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000` |

CI uses Python 3.12 and Node 22. The frontend lockfile resolves Vite 8.4.0, whose Node engine range is `^20.19.0 || >=22.12.0`. Use `bash scripts/agent/bootstrap.sh` to validate the local environment.

## Critical invariants (verify before changes)

| Invariant | How to check |
|-----------|--------------|
| GitHub Actions pinned to full commit SHAs | `python scripts/pin-github-actions.py --check` must PASS (`sha_pinning_required=true`; 23 refs) |
| Single Alembic head | `alembic heads` must return exactly one revision; verify in the provisioned backend environment |
| `Settings.extra == "forbid"` | Any undeclared env var → startup crash (`app/core/config.py`) |
| Production rejects SQLite | `ENVIRONMENT=production` + SQLite URL → `ValueError` (`app/core/config.py`) |
| Ruff config in `pyproject.toml` | target-version py312, line-length 100, excludes `alembic/versions` from src but `ruff check` still scans `alembic/` dir |

## Environment & secrets

Two `.env` files — never mix:

- `ERP-BACKEND/.env` — backend runtime (`SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, `REDIS_URL`)
- `.env.compose` — Docker Compose only (`POSTGRES_PASSWORD`, `DOCKERHUB_IMAGE_*`, `SECRET_KEY`)

The compose file is **not** read by the backend (Settings uses `extra="forbid"`).

Docker Hub images (multi-arch amd64/arm64): `nyeinpyaesone-ui/erp03-backend`, `nyeinpyaesone-ui/erp03-frontend` (`IMAGE_TAG=latest`).

Never commit real credentials, `.env` files, or anything under `secrets/` or `.agent/`. All three are gitignored.

## Database & migrations

- Keep one Alembic head; verify the current revision with `alembic heads` before migration or release.
- `alembic upgrade head` before starting the backend.
- Integration tests require PostgreSQL; `qualify.sh` falls back to hermetic SQLite when PG is unreachable (expected in proot/Termux).
- Markers: `integration`, `requires_database`. There is no `postgres` marker.

## Idempotency & concurrency (core domain logic — easy to get wrong)

POS sale (`app/services/sales.py`):
- Fingerprint = SHA-256(canonical JSON of the sale command); key = `{business_id}:{client_idempotency_key}`
- Conflict codes: `IDEMPOTENCY_PAYLOAD_MISMATCH` | `IDEMPOTENCY_KEY_REUSED`
- Locks: `SELECT ... FOR UPDATE` on Branch (serializes `invoice_no`), then Warehouse/Customer/Product; savepoint per InvoiceItem + Payment; duplicate `invoice_no` → replay existing.

Cross-module (`app/services/orchestration.py`):
- 6-state machine: `PENDING → PROCESSING → COMMITTED | FAILED → RECONCILIATION_REQUIRED | CANCELLED`
- Claim = conditional UPDATE; `SKIP LOCKED` on PostgreSQL, plain `FOR UPDATE` on SQLite
- Exponential backoff `2^retry_count` s (capped 1 hr); reconciliation reclaims stale `PROCESSING` (>5 min)

SQLite journal (`app/core/transaction_store.py`): WAL mode + `BEGIN IMMEDIATE`; legacy rows without fingerprint → `IDEMPOTENCY_KEY_REUSED`.

## Rate limiting (Redis-backed)

`RedisRateLimitMiddleware` (`app/main.py`): Redis ZSET sliding window; returns 429 + `Retry-After`. Settings: `rate_limit_enabled`, `rate_limit_requests`, `rate_limit_window`, `redis_url`, `trusted_proxies`.

## TypeSafe (optional)

Enable: `TYPESAFE_ENABLED=true`, `TYPESAFE_API_KEY=<key>`. Non-blocking (error returned even if TypeSafe fails). Confidence: act ≥ 0.70, escalate ≥ 0.40; risk score ≥ 75 is a high-risk gate; same command → replay.

## Common tasks

Add a new API endpoint: schema in `app/schemas/<domain>.py` → service in `app/services/<domain>.py` → route in `app/api/<domain>.py` → `app.include_router(...)` in `app/main.py` → test in `tests/test_<domain>.py`. Not live until registered in `main.py`.

Add a DB column: modify `app/models/*.py` → `alembic revision --autogenerate -m "<name>"` → review `alembic/versions/` → `alembic upgrade head`.

## CI workflows

| Workflow | Trigger | Key steps |
|----------|---------|-----------|
| `ci.yml` | push/PR `main`, `feat/**`, `fix/**` | PG + Redis services → compile → migrate (5 retries) → pytest (3 retries) → frontend build |
| `quality.yml` | push/PR | ruff check/format + compileall + frontend build |
| `security.yml` | schedule/PR | pip-audit + CodeQL |
| `container.yml` | push tag/main/release | Docker Hub multi-arch (amd64/arm64) + provenance + SBOM |
| `iac.yml` | push/PR | terraform fmt/validate/plan |
| `release.yml` | push tags `v*` | SemVer tag → GitHub Release → PyPI |

All GitHub Actions references pinned to 40-char commit SHAs. Concurrency groups (`ci-${{ github.ref }}`, `quality-${{ github.ref }}`) cancel in-progress runs. CI secrets: `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`; `PYPI_TOKEN` (release).

## Local development quirks (verified)

| Issue | Workaround |
|---------|------------|
| `gh auth` (no browser) | `echo "<pat>\|gh auth login --with-token` |
| Docker unavailable (proot/Termux) | `[SKIP] docker reason=no-daemon` expected; never fake a pass |
| `[SKIP] postgres reason=sqlite-fallback` | Expected when PG unreachable; suite fully green on SQLite |

Environment differences (proot arm64, Codespaces, CI) live inside `scripts/agent/`. **Never hardcode `apt`, `sudo`, `docker` or `systemd`.** See `docs/agent/ENVIRONMENTS.md` and `docs/agent/WORKFLOW.md`.

## Boundaries (do not)

- Do not add dependencies to make a gate pass.
- Do not disable a gate (`|| true`, `continue-on-error`, `# noqa`) to go green.
- Do not commit `.env`, `secrets/`, or `.agent/`.
- Do not force-push or rewrite history; no credential rotation without approval.

## References

- `docs/agent/WORKFLOW.md` — agent loop (detect → bootstrap → work → verify → evidence → commit)
- `docs/agent/ENVIRONMENTS.md` — per-environment capability matrix
- `scripts/pin-github-actions.py` — SHA-pin audit (`--check` must PASS)
- `docs/PR_MERGE_ORDER.md` — merge sequence for open PRs
- `infra/` — Terraform modules for cloud deployment
