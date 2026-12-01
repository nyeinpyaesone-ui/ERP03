#!/usr/bin/env bash
set -Eeuo pipefail

AGENT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=env.sh
source "$AGENT_DIR/env.sh"
agent_detect
cd "$AGENT_ROOT_DIR"

EVIDENCE_DIR="${AGENT_EVIDENCE_DIR:-.agent/evidence}"
mkdir -p "$EVIDENCE_DIR"
agent_record_env "$EVIDENCE_DIR"

if [ "$AGENT_TERMUX" -eq 1 ]; then
  cat >&2 <<'MSG'
ERROR: native Termux detected (bionic libc).
manylinux aarch64 wheels cannot be installed reliably in native Termux.
Enter a glibc environment first, then rerun this script.
MSG
  exit 3
fi

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: Node.js and npm are required." >&2
  exit 4
fi

# Vite 8 supports Node >=20.19 or >=22.12. Node 22 LTS is installed
# by the Codespaces image; newer supported major releases are also accepted.
if ! node -e '
const [major, minor] = process.versions.node.split(".").map(Number);
const supported = (major === 20 && minor >= 19) ||
                  (major === 22 && minor >= 12) ||
                  major > 22;
process.exit(supported ? 0 : 1);
'; then
  echo "ERROR: unsupported Node $(node -v); Vite 8 requires Node >=20.19 or >=22.12." >&2
  exit 4
fi

NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
[ "$NODE_MAJOR" -eq 22 ] || echo "warn: CI baseline is Node 22; found $(node -v)" >&2

bash scripts/setup.sh --skip-frontend --env-type development

# The workspace bind mount is active at post-create time, so install frontend
# dependencies here rather than baking node_modules into the image layer.
(
  cd frontend
  npm ci --no-audit --no-fund --include=optional
)

# Verify the ARM64 optional Rollup package after npm ci; do not delete unrelated
# workspace files or the backend virtual environment.
if [ "$AGENT_ARCH" = "aarch64" ] &&
   [ ! -d frontend/node_modules/@rollup/rollup-linux-arm64-gnu ]; then
  echo "ERROR: ARM64 Rollup optional dependency is missing after npm ci." >&2
  exit 5
fi

echo "bootstrap: env=$AGENT_ENV_NAME arch=$AGENT_ARCH node=$(node -v) python=$(python3 -V 2>&1)"
echo "bootstrap: virtualenv=$VENV_DIR"
