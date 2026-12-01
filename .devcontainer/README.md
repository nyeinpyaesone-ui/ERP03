# ERP03 Codespaces Development Environment

This directory defines the **development-only** GitHub Codespaces environment.
It does not restore, replace, or invoke production deployment Compose files.

## Design

- Python 3.12 and Node.js 22 LTS in a reproducible development image.
- A virtual environment at `/opt/erp03-venv`, outside the workspace bind mount.
- PostgreSQL 15 and Redis 7 as isolated, health-checked Compose services.
- The application container waits for both stateful services before Codespaces attaches.
- Backend and frontend dependencies are installed by the repository bootstrap after the workspace mount is active.
- No Docker-in-Docker feature and no dependency on a published GHCR development image.
- PostgreSQL remains the business-data authority; Redis is an operational service only.

## First start

Open the repository in GitHub Codespaces and select **Reopen in Container** if prompted.
The post-create hook runs:

```bash
bash .devcontainer/post-create.sh
```

The bootstrap uses the repository's existing `scripts/setup.sh` workflow and installs
frontend dependencies with `npm ci`. It does not run production migrations or deploy
application services.

## Start the application

Open two terminals in the Codespace.

Backend:

```bash
cd ERP-BACKEND
/opt/erp03-venv/bin/alembic upgrade head
/opt/erp03-venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Frontend:

```bash
cd frontend
npm run dev -- --host 0.0.0.0 --port 5173
```

The frontend Vite proxy forwards `/api` requests to the backend on port 8000.

## Service endpoints from the app container

- PostgreSQL: `postgres:5432`
- Redis: `redis:6379`
- Backend API: `http://localhost:8000`
- Frontend: `http://localhost:5173`

The default PostgreSQL and Redis passwords in the Compose file are **development-only
local defaults**. They must never be reused in production. Override them through the
Codespaces environment when needed.

## Qualification

```bash
VENV_DIR=/opt/erp03-venv bash scripts/doctor.sh
VENV_DIR=/opt/erp03-venv bash scripts/agent/verify.sh
```

The doctor validates only this development Compose file. It does not expect production
Compose manifests to exist.

## Lifecycle and persistence

- `postgres_data` and `redis_data` are named development volumes.
- Stopping the Codespace stops the Compose stack; named volumes persist.
- Deleting the Codespace or its volumes may remove development data.
- Do not place production data or production credentials in this environment.
