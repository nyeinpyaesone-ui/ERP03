# ERP03 Project Structure

ERP03 is a modular monolith. Keep code grouped by runtime boundary and responsibility; do not split deployable services or add layers solely to create more folders.

## Repository map

```text
.
├── ERP-BACKEND/              # FastAPI application and Python runtime
│   ├── app/
│   │   ├── api/              # HTTP routes, dependencies and request validation
│   │   ├── core/             # Cross-cutting config, security, audit, telemetry
│   │   ├── db/               # Database engine, sessions and metadata
│   │   ├── models/           # SQLAlchemy persistence models
│   │   ├── schemas/          # API input/output contracts
│   │   ├── services/         # ERP domain rules and orchestration
│   │   ├── workers/          # Background/operation worker entry points
│   │   └── main.py           # FastAPI composition and router registration
│   ├── alembic/              # Versioned database migrations
│   ├── tests/                # Backend tests
│   └── scripts/              # Backend-only maintenance/migration helpers
├── frontend/                 # React/Vite application
│   ├── src/
│   │   ├── components/       # Shared presentation and route guards
│   │   ├── contexts/         # React application contexts
│   │   ├── pages/            # Route-level screens
│   │   └── services/         # API clients and browser-side integrations
│   └── tests/                # Frontend tests
├── infra/                    # Docker/Kubernetes/Terraform/observability
├── scripts/                  # Repository-level setup, CI, release and ops scripts
├── tests/                    # Cross-cutting repository/workflow tests
└── docs/                     # Architecture, decisions, operations and runbooks
```

## File placement rules

| Change | Canonical location |
|---|---|
| FastAPI route or HTTP dependency | `ERP-BACKEND/app/api/` |
| Shared configuration, auth/security, logging, metrics | `ERP-BACKEND/app/core/` |
| Database engine/session/base | `ERP-BACKEND/app/db/` |
| ORM entity | `ERP-BACKEND/app/models/` |
| Pydantic request/response contract | `ERP-BACKEND/app/schemas/` |
| Business rules, ERP workflows, orchestration | `ERP-BACKEND/app/services/` |
| Background execution | `ERP-BACKEND/app/workers/` |
| Schema migration | `ERP-BACKEND/alembic/versions/` |
| Shared React component | `frontend/src/components/` |
| Route-level UI | `frontend/src/pages/` |
| Global React state/context | `frontend/src/contexts/` |
| HTTP client/browser integration | `frontend/src/services/` |
| Backend-only script | `ERP-BACKEND/scripts/` |
| Repo-wide developer/CI/operations script | `scripts/` |
| Infrastructure manifests and IaC | `infra/` |
| Architecture decisions | `docs/adr/` or `docs/decisions/` (follow the existing document's subject and established series) |
| Deployment and release procedures | `docs/deployment/` or `docs/operations/` |
| Agent workflow and environment guidance | `docs/agent/` |

## Boundaries to preserve

- PostgreSQL remains the authoritative ERP relational store; Redis is coordination/cache infrastructure, not the system of record.
- Keep the backend and frontend as one modular-monolith product with separately buildable runtime artifacts.
- Keep Alembic migrations in their existing ordered directory. Never rename or regroup migration revisions without a migration-specific compatibility plan.
- Keep root-level tool configuration where tools expect it (for example `pyproject.toml`, `Makefile`, `docker-compose*.yml`, package manifests and GitHub metadata).
- Keep environment templates separate from real credentials. Never move secrets, local state, `.agent/` evidence or ignored runtime artifacts into tracked source directories.
- Before moving an existing source file, search and update all imports, scripts, Docker build contexts, CI paths, documentation links and deployment references in the same change.
- Prefer extending an existing responsibility folder over creating a parallel `common`, `utils`, `shared` or `misc` folder without a concrete ownership need.

## Current organization notes

- The short deployment checklist is maintained at [deployment checklist](deployment/DEPLOYMENT_CHECKLIST.md).
- The detailed delivery and production qualification procedure remains in [deployment runbook](DEPLOY_RUNBOOK.md).
- The legacy `docs/DEPLOYMENT_RUNBOOK.md` path is retained as a compatibility pointer.
