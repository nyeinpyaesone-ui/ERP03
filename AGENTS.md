# ERP03 — Agent Instructions

**Canonical repository:** `nyeinpyaesone-ui/ERP03`  
**Architecture authority:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)  
**Deployment runbook:** [docs/DEPLOY_RUNBOOK.md](docs/DEPLOY_RUNBOOK.md)

## Required workflow

1. Inspect the current branch, commit, working tree, relevant files and open PRs before editing.
2. Follow [docs/agent/WORKFLOW.md](docs/agent/WORKFLOW.md) and the environment matrix in [docs/agent/ENVIRONMENTS.md](docs/agent/ENVIRONMENTS.md).
3. Run `bash scripts/agent/bootstrap.sh` when the environment requires setup.
4. Run `bash scripts/agent/verify.sh`; completion requires its explicit `RESULT PASS` and the generated evidence path. Never fabricate a pass when a capability is unavailable.
5. Record exact commit SHA, commands, results, skipped gates and limitations in the PR.
6. Keep changes minimal and scoped to one coherent reviewed change.

## Architecture invariants

- One FastAPI + SQLAlchemy + Alembic modular monolith and one React/Vite frontend.
- PostgreSQL is the sole source of truth for ERP/financial state.
- Redis is operational coordination only; never the financial ledger or sole durable queue.
- Tenant/branch authorization is enforced server-side and at persistence boundaries.
- Preserve idempotency, transaction atomicity, auditability, Decimal precision and recovery semantics.
- AI/external providers cannot directly commit authoritative financial or inventory mutations.
- See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the full contract.

## Source-of-truth rules

- Read actual manifests, lockfiles, migrations, workflows and current branch code before relying on documentation.
- Update manifests, lockfiles, images, CI and docs together when changing a dependency/runtime version.
- Alembic history and audit/business records are durable history; do not rewrite or delete them as cleanup.
- Historical dated reports are not current status. GitHub is authoritative for code/PR/check status; Linear for work status; runtime providers for deployed state.
- Do not treat Supabase as a second ERP database or Vercel project names as proof of ERP03 hosting.
- Do not add a queue, broker, framework, service or database without an ADR and measured requirement.

## Security and operational boundaries

- Never commit real credentials, tokens, private keys, `.env` files, or generated `.agent/` evidence.
- Never weaken or remove a security, policy, test, lint or deployment gate to obtain a green result.
- Never force-push or rewrite history.
- No production deployment, remote migration, live business-data deletion, secret rotation or branch-protection mutation without explicit approval.
- Preserve audit trails and recovery paths.

## Required completion report

Report only verified outcomes: changed paths, commit/PR URL and SHA, exact checks run and results, unrun/skipped gates, and outstanding blockers. A task is not complete until the required qualification result is observed.
