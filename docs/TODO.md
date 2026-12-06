# ERP03 — Point-in-Time Reconciliation Snapshot

**Inspected:** 2026-12-05  
**Repository:** `nyeinpyaesone-ui/ERP03`  
**Main:** `3e42677fc65085946eb83bb0ff7ecff21e8fe866`  
**Status:** documentation/architecture baseline created; implementation qualification and release remain open.

This file is a dated evidence snapshot, not a live task tracker. Linear project [ERP03 — Canonical Architecture & Delivery](https://linear.app/anynoob/project/erp03-canonical-architecture-and-delivery-d9bcff3c6cf8) owns current work. GitHub owns PR/check status. Runtime providers own deployed-state evidence.

## Verified repository facts

- Default branch `main` is protected.
- 12 open PRs and 90 branches were returned after creating this cleanup PR.
- Open PRs include seven Dependabot PRs (#353–#359), Supabase Auth PR #349, agent skills PR #348, draft Codespaces PR #347, and draft registration/branch-scope PR #346.
- PR #349 is open and unmerged; its description states automated verification has not yet run.
- PR #347 is draft/non-mergeable; recorded runs failed at startup with zero jobs, so job-level checks did not execute.
- PR #346 is draft/non-mergeable; runtime qualification remains outstanding.
- Eight Dev Container branches point to one identical commit; two additional branches point to another identical commit. These are consolidation candidates only, not auto-delete instructions.

## Verified integration state

- Supabase project `erp03` is `ACTIVE_HEALTHY`, PostgreSQL 17.11. Public schema has zero application tables; one migration `20261115125601` is recorded. Security/performance advisor results were empty.
- Vercel project `erp-03` is connected (Vite). Its latest inspected deployment is READY preview; project `live=false`, deployment target null, and SSO protection is enabled. This is not production.
- Repository Compose files pin PostgreSQL 15.20 and Redis 7.4.12.
- README.md contained stale FastAPI, SQLAlchemy, redis-py and Vite versions; the cleanup branch aligns it to current requirements and lockfile values.
- No direct Redis control-plane inspection was available.
- Linear now has a dedicated `ERP03 — Canonical Architecture & Delivery` project, separate from ARIMA ERP.

## Priority blockers

1. Reconcile all open PRs against current main; preserve security/policy gates and investigate Actions startup failures as admission failures.
2. Review Supabase Auth PR #349: JWT algorithm/issuer/audience/expiry, active ERP user mapping, tenant/RBAC preservation, registration failure reconciliation, PostgreSQL migration and exact-head tests.
3. Review draft PR #347 separately; require actual job admission, backend/frontend/PostgreSQL/Redis/Codespaces qualification.
4. Resolve SQLite WAL journal single-volume versus horizontally scaled backend risk; migrate durable idempotency/journal state to PostgreSQL with backfill/replay/recovery tests.
5. Complete durable PostgreSQL outbox processing, bounded retries, leases, dead-letter visibility and reconciliation.
6. Fix purchasing receipt idempotency and source-document traceability; verify inventory ownership constraints and valuation scope.
7. Qualify POS, returns/refunds, AP/AR, accounting double-entry, daily close and branch reconciliation.
8. Prove staging backup/restore, immutable image digests, rollback and observability before production consideration.

## Safety

No PR was merged. No production deployment, remote migration, business-data deletion, secret rotation, branch-protection change or Vercel/Supabase/Redis configuration mutation was performed.
