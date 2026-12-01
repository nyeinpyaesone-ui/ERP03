#!/usr/bin/env bash
# ERP03 repository health check — supports Codespaces and local virtualenvs.
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/ERP-BACKEND"
FRONTEND_DIR="$ROOT_DIR/frontend"
VENV_DIR="${VENV_DIR:-$ROOT_DIR/.venv}"
PYTHON="$VENV_DIR/bin/python"
RUFF="$VENV_DIR/bin/ruff"
ALEMBIC="$VENV_DIR/bin/alembic"

log() { printf '\033[1;32m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; }
fail() { printf '\033[1;31mFAIL:\033[0m %s\n' "$*" >&2; exit 1; }

log "ERP03 Repository Health Check"
log "Virtual environment: $VENV_DIR"

log "1. Git state"
git -C "$ROOT_DIR" status --short | grep -q . && fail "Working tree is not clean" || echo "  OK: working tree clean"
git -C "$ROOT_DIR" rev-parse --abbrev-ref HEAD

log "2. Backend quality gates"
cd "$BACKEND_DIR"
[ -x "$PYTHON" ] || fail "Python virtualenv not found at $PYTHON"
if [ -x "$RUFF" ]; then
  "$RUFF" check app tests alembic || fail "ruff check failed"
  "$RUFF" format --check app tests alembic || fail "ruff format check failed"
  echo "  OK: Ruff check + format"
else
  warn "Ruff not found at $RUFF"
fi
"$PYTHON" -m compileall -q app alembic || fail "backend compileall failed"
echo "  OK: backend compileall"

log "3. Backend tests"
"$PYTHON" -m pytest -q || fail "pytest failed"
echo "  OK: pytest"

log "4. Frontend checks"
cd "$FRONTEND_DIR"
if [ -f package-lock.json ] && command -v npm >/dev/null 2>&1; then
  npm ci --no-audit --no-fund || fail "npm ci failed"
  npm run lint || fail "frontend lint failed"
  npm test || fail "frontend tests failed"
  npm run build || fail "frontend build failed"
  echo "  OK: frontend lint + tests + build"
else
  warn "package-lock.json or npm missing; frontend checks skipped"
fi

log "5. Codespaces Compose configuration"
cd "$ROOT_DIR"
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  docker compose -f .devcontainer/docker-compose.yml config --quiet || fail "Codespaces Compose configuration invalid"
  echo "  OK: development Compose configuration valid"
else
  warn "Docker Compose CLI unavailable; static Compose validation skipped"
fi

log "6. Alembic migration head"
[ -x "$ALEMBIC" ] || fail "Alembic not found at $ALEMBIC"
HEADS="$("$ALEMBIC" heads 2>/dev/null | grep -c "head" || true)"
[ "$HEADS" -eq 1 ] || fail "expected exactly one Alembic head; found $HEADS"
echo "  OK: single Alembic head"

log "Repository health check complete."
