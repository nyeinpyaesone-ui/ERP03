#!/usr/bin/env bash
set -Eeuo pipefail

BACKUP_DIR="${BACKUP_DIR:-/data/backups}"
BACKUP_FILE="${1:-}"

for command in pg_restore sha256sum; do
  command -v "$command" >/dev/null 2>&1 || {
    echo "Required command not found: $command" >&2
    exit 127
  }
done

if [[ -z "$BACKUP_FILE" ]]; then
  BACKUP_FILE="$(ls -1t "$BACKUP_DIR"/erp03-*.dump 2>/dev/null | head -n 1 || true)"
fi

if [[ -z "$BACKUP_FILE" || ! -f "$BACKUP_FILE" ]]; then
  echo "No backup file found. Pass a backup path or set BACKUP_DIR." >&2
  exit 2
fi

CHECKSUM_FILE="${BACKUP_FILE}.sha256"
if [[ ! -f "$CHECKSUM_FILE" ]]; then
  echo "Backup checksum file is missing: $CHECKSUM_FILE" >&2
  exit 1
fi

printf 'Verifying checksum: %s\n' "$BACKUP_FILE"
(cd "$(dirname "$BACKUP_FILE")" && sha256sum --check "$(basename "$CHECKSUM_FILE")")

printf 'Verifying PostgreSQL archive structure\n'
pg_restore --list "$BACKUP_FILE" >/dev/null

printf 'Backup archive integrity verified.\n'
printf 'Note: this checks archive readability; it does not replace a restore drill.\n'
