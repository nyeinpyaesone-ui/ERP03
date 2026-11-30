#!/usr/bin/env bash
set -Eeuo pipefail

AGENT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=env.sh
source "$AGENT_DIR/env.sh"
agent_detect
cd "$AGENT_ROOT_DIR"

mkdir -p .agent/evidence
agent_record_env .agent/evidence

if [ "$AGENT_TERMUX" -eq 1 ]; then
  cat >&2 <<'MSG'
ERROR: native Termux detected (bionic libc).
manylinux aarch64 wheels (asyncpg, cryptography, argon2-cffi) cannot install here.

Enter the glibc environment first:

  pkg install proot-distro
  proot-distro install ubuntu
  proot-distro login ubuntu --user builder --shared-tmp

Then re-run:  bash scripts/agent/bootstrap.sh
MSG
  exit 3
fi

if ! command -v node >/dev/null 2>&1; then
  echo "ERROR: node not found (Vite 8 requires Node >=20.19 or >=22.12)" >&2
  exit 4
fi

NODE_VERSION="$(node -p 'process.versions.node')"
IFS=. read -r NODE_MAJOR NODE_MINOR NODE_PATCH <<< "$NODE_VERSION"
NODE_MAJOR="${NODE_MAJOR:-0}"
NODE_MINOR="${NODE_MINOR:-0}"

NODE_SUPPORTED=0
if (( NODE_MAJOR == 20 && NODE_MINOR >= 19 )); then
  NODE_SUPPORTED=1
elif (( NODE_MAJOR == 22 && NODE_MINOR >= 12 )); then
  NODE_SUPPORTED=1
elif (( NODE_MAJOR > 22 )); then
  NODE_SUPPORTED=1
fi

if (( NODE_SUPPORTED != 1 )); then
  echo "ERROR: Node ${NODE_VERSION} is unsupported by the locked Vite 8 engine range." >&2
  echo "Use Node >=20.19.0 (20.x) or >=22.12.0 (22.x or newer)." >&2
  exit 4
fi

if (( NODE_MAJOR != 22 )); then
  echo "warn: CI currently uses Node 22; local runtime is Node ${NODE_VERSION}" >&2
fi

# Toolchain, venv, pinned backend deps, .env generation. Idempotent.
bash scripts/setup.sh --skip-frontend --env-type development

if [ ! -d frontend/node_modules ]; then
  ( cd frontend && npm ci --no-audit --no-fund --include=optional )
fi

if [ "$AGENT_ARCH" = "aarch64" ] \
   && [ ! -d frontend/node_modules/@rollup/rollup-linux-arm64-gnu ]; then
  echo "warn: arm64 rollup binary missing; reinstalling node_modules" >&2
  ( cd frontend && rm -rf node_modules && npm ci --no-audit --no-fund --include=optional )
fi

if [ "${AGENT_SERVICES:-0}" = "1" ]; then
  if command -v redis-server >/dev/null 2>&1; then
    redis-cli ping >/dev/null 2>&1 || redis-server --daemonize yes --port 6379
  fi
  if [ "$AGENT_IS_ROOT" -eq 1 ]; then
    echo "skip: local postgres (refuses to run as root; use --user or SQLite)" >&2
  fi
fi

if [ "$AGENT_PROOT" -eq 1 ] || [ "$AGENT_ARCH" = "aarch64" ]; then
  export CHOKIDAR_USEPOLLING=1
  export NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=512}"
fi

echo "bootstrap: env=$AGENT_ENV_NAME arch=$AGENT_ARCH docker=$AGENT_DOCKER node=$(node -v)"
