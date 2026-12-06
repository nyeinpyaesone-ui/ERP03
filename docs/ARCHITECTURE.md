# ERP03 — Canonical Architecture

**Status:** canonical engineering baseline; repository configuration inspected 2026-12-06.  
**Repository:** `nyeinpyaesone-ui/ERP03`  
**Baseline:** `main` at `f0b873cd880fcc05ae0551dc65004004cbd33b34`

## 1. Product and deployment boundary

ERP03 is a multi-tenant Myanmar business ERP delivered as one deployable modular monolith. The canonical application is the React/Vite frontend and FastAPI backend in this repository. Keep ARIMA and ERPNext as separate products/repositories/workstreams.

## 2. Canonical stack (repository evidence, not production attestation)

| Layer | Current repository evidence |
|---|---|
| Backend runtime | Python 3.12.13 |
| API | FastAPI 0.165.0; Uvicorn 0.55.0 |
| Persistence | SQLAlchemy 2.1.9 async; asyncpg 0.32.0 |
| Migrations | Alembic 1.20.1 |
| Cache/coordination client | redis-py 8.2.0 |
| Frontend | React 19.3.1 |
| Build | Vite 8.4.0; @vitejs/plugin-react 6.3.0 (resolved lockfile) |
| Local full stack | PostgreSQL 15.20; Redis 7.4.12 (pinned Compose images) |
| Delivery | GitHub Actions, GHCR, Docker Compose, Kubernetes/Kustomize and Terraform assets |

Version changes must update manifests, lockfiles, container images, CI and documentation together. Never copy version claims from historical notes without checking the target commit.

## 3. Architecture decisions

1. **One modular monolith.** Keep domain boundaries explicit in the existing FastAPI application. No microservices, service mesh, broker, or new worker framework without an ADR, workload evidence, operational owner, failure model and rollback plan.
2. **PostgreSQL owns business truth.** Tenants, branches, catalog, inventory, sales, purchases, receivables, payables, payments, journals, audit records, idempotency outcomes and outbox events live in the authoritative PostgreSQL transaction boundary.
3. **Redis is operational only.** The current backend uses Redis sorted sets for distributed rate limiting, with a configured pool cap of 50 connections, 2-second connect/socket timeouts and a 30-second health check. Its current circuit breaker fails open when Redis is unavailable; Redis is not part of the readiness probe. Alert on degradation and review fail-open behavior as an explicit availability/security trade-off. Use cache, short-lived locks/signals and worker wake-ups only with documented tenant scope and TTL. Redis is never the financial ledger or sole durable copy of work.
4. **Durable async work uses a PostgreSQL outbox.** Insert the outbox event in the same transaction as the business mutation. Dispatch at least once with leases, bounded retries, replay protection, idempotent consumers and visible dead-letter/reconciliation states. Redis may wake a dispatcher.
5. **Frontend is not a trust boundary.** React/Vite presents workflows and calls versioned APIs. Authorization, pricing, tax, stock and financial calculations are enforced by backend services and PostgreSQL constraints.
6. **Supabase Auth is optional identity only.** Verify JWT signature/algorithm/issuer/audience/expiry, map the subject to an active ERP identity, then enforce ERP tenant/RBAC rules. Supabase is not a second ERP database.
7. **Vercel is not assumed to host ERP03.** Use only after an ERP03 project/repository connection and environment topology are verified. Existing connected project named `erpnext` is not proof of an ERP03 deployment.
8. **AI stays outside authoritative commits.** AI may summarize, classify, recommend or prepare a command; an authenticated ERP workflow must validate and commit it.

## 4. Domain module ownership

- Identity, tenant, business and branch administration.
- Catalog, product, SKU/barcode, UOM, pricing and tax.
- Inventory, warehouses, reservations, stock ledger and valuation.
- Sales, POS, cashier sessions, tender allocation, receivables, returns and refunds.
- Purchasing, receiving, supplier returns, payables and settlement.
- Accounting, double-entry journals, reconciliation and period controls.
- Reporting, localization, approvals, audit and integration adapters.

Dependency direction: HTTP routes → schemas/application services → domain rules → repositories/session → PostgreSQL. External systems are accessed through explicit adapters. Avoid circular imports and cross-module private imports.

## 5. Non-negotiable data invariants

- Tenant identity comes from verified authentication context, never an untrusted request payload.
- Every tenant-owned read/write is tenant-scoped; branch and warehouse ownership are validated at the database boundary where practical.
- Use PostgreSQL transactions, foreign keys, unique/check constraints, deterministic row-lock ordering and atomic conditional updates for contested state.
- Money and quantities use Decimal/Numeric with explicit scale, currency, rounding and valuation rules.
- Idempotency keys are scoped by tenant and caller. Persist canonical payload fingerprints and final outcomes. Same key/same payload replays; same key/different payload returns a stable conflict.
- Stock movements and posted journals are append-only. Corrections use compensating entries, not destructive edits.
- A sale/receipt/payment/refund/settlement commits with its ledger effects atomically.
- Migrations use expand → deploy compatible code → backfill/reconcile → contract. Test upgrade, downgrade and re-upgrade on PostgreSQL.
- SQLite fallback is useful for hermetic unit tests but does not qualify PostgreSQL locking, RLS, isolation or concurrency.
- Backup/restore and recovery tests are release gates, not documentation-only claims.

## 6. Existing migration and scaling risks to resolve

- The architecture history documents a SQLite WAL transaction journal on a ReadWriteOnce volume while the backend can scale horizontally. This does not prove safe cross-replica idempotency. Migrate journal/idempotency ownership to PostgreSQL with compatibility, backfill, replay, crash-window and reconciliation tests before claiming horizontal safety.
- Verify current PostgreSQL pool caps against the actual number of API/worker processes and database limits.
- Replace all deployment image placeholders with verified immutable digests before applying manifests.
- Keep staging Compose and Kubernetes overlays clearly distinguished; one is not evidence for the other.
- CI startup failures with zero jobs are infrastructure/admission failures, not passing tests and not evidence of a code-level job failure.

## 7. Integrations — observed state on 2026-12-05

| System | Correct role | Observed boundary |
|---|---|---|
| GitHub | Canonical source, migration history, review and CI evidence | 11 open PRs; 89 branches; `main` protected |
| Linear | Implementation plan, ownership and acceptance criteria | ERP03 project created separately from ARIMA |
| Notion | Human-readable architecture/decision record | Canonical reconciliation page created privately |
| Ace Knowledge Graph | Architecture relationship visualization | Graph created in private graph library |
| Supabase | Optional Auth provider | Project `erp03` healthy, PostgreSQL 17.11; public schema has no application tables; one migration recorded |
| Redis | Operational rate limiting/cache/coordination | Repository integration exists; no direct Redis control-plane connection verified |
| Vercel | Optional frontend preview hosting | Connected project returned as `erpnext`, not ERP03 |

No live Supabase business schema, Redis settings, Vercel project settings, secrets or production environments were modified during this reconciliation.

## 8. Repository hygiene and documentation authority

- This file is the canonical architecture. Dated architecture snapshots are historical evidence.
- `AGENTS.md` is the canonical contributor/agent workflow contract. `CLAUDE.md` and other agent entrypoints must link to it, not duplicate version-sensitive facts.
- `docs/DEPLOY_RUNBOOK.md` is the deployment runbook. The similarly named `docs/DEPLOYMENT_RUNBOOK.md` is a pointer only.
- `docs/TODO.md` is a point-in-time audit snapshot, not a live issue tracker. Linear is the work tracker.
- Never commit credentials, `.env`, generated `.agent/` evidence, build output or caches.
- Preserve migrations, audit trails, backups and business data. Delete generated artifacts only after confirming they are generated and contain no unique evidence that must be retained.
- Branch cleanup is a separate reviewed operation: verify open PRs, unique commits, reviews, release refs and branch protection before deletion. Identical branch heads are candidates for consolidation, not automatic deletion.

## 9. Delivery sequence

1. Canonical documentation, dependency/version alignment, secret ignore rules and generated artifact cleanup.
2. Reconcile open PRs with current `main`; restore real CI job admission and exact-head checks without weakening security/policy gates.
3. Qualify authentication, tenant/branch isolation, RLS, migration lineage and PostgreSQL concurrency.
4. Migrate SQLite journal/idempotency to PostgreSQL and verify replay/recovery.
5. Complete PostgreSQL outbox dispatcher, leases, retries, replay protection and dead-letter/reconciliation.
6. Complete purchasing receipt idempotency/traceability, inventory ownership and valuation, POS returns/refunds, AP/AR and accounting reconciliation.
7. Validate Myanmar/English UX, MMK precision, Asia/Yangon dates, payment adapters, imports/exports and reporting.
8. Execute staging E2E, backup/restore, rollback, security and observability qualification.
9. Production release only after exact-head evidence, independent review and separate explicit approval.

## 10. Release acceptance

- Required CI/security/policy jobs actually start and pass on the exact commit SHA.
- Independent review and required approvals are recorded.
- PostgreSQL migrations and restore drill pass.
- Tenant/branch isolation, idempotency, concurrency and financial reconciliation pass.
- Images are immutable, digest-verified, multi-architecture and traceable to source SHA.
- Staging health, rollback and alerts are demonstrated.
- No production-ready claim is based solely on documentation, SQLite tests, mergeability or image build success.

## Explicit safety boundary

Architecture reconciliation and documentation cleanup do not authorize production deployment, remote database migration, business-data deletion, secret rotation, branch-protection changes, or merging existing PRs. Each requires separate explicit approval.
