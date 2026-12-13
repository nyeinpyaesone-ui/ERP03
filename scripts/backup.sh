#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

# Create a PostgreSQL custom-format backup using the same connection URL as the
# application. The URL is passed to libpq but is never printed or persisted.
: "${DATABASE_URL:?DATABASE_URL must be set to the PostgreSQL connection URL}"

# SQLAlchemy's async driver suffix is not understood by PostgreSQL CLI tools.
PG_DUMP_DATABASE_URL="$DATABASE_URL"
case "$PG_DUMP_DATABASE_URL" in
  postgresql+asyncpg://*)
    PG_DUMP_DATABASE_URL="postgresql://${PG_DUMP_DATABASE_URL#postgresql+asyncpg://}"
    ;;
  postgresql://*) ;;
  *)
    echo "DATABASE_URL must use postgresql:// or postgresql+asyncpg://" >&2
    exit 2
    ;;
esac

BACKUP_DIR="${BACKUP_DIR:-/data/backups}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"

if [[ ! "$BACKUP_RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
  echo "BACKUP_RETENTION_DAYS must be a non-negative integer" >&2
  exit 2
fi

for command in pg_dump pg_restore sha256sum find mktemp; do
  command -v "$command" >/dev/null 2>&1 || {
    echo "Required command not found: $command" >&2
    exit 127
  }
done

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_NAME="erp03-${STAMP}-${BASHPID}.dump"
BACKUP_PATH="$BACKUP_DIR/$BACKUP_NAME"
CHECKSUM_PATH="${BACKUP_PATH}.sha256"
WORK_DIR="$(mktemp -d "$BACKUP_DIR/.erp03-backup.XXXXXX")"

cleanup() {
  rm -rf -- "$WORK_DIR"
}
trap cleanup EXIT

DUMP_TMP="$WORK_DIR/$BACKUP_NAME"
CHECKSUM_TMP="$WORK_DIR/${BACKUP_NAME}.sha256"

printf 'Creating PostgreSQL backup: %s\n' "$BACKUP_NAME"
pg_dump --dbname="$PG_DUMP_DATABASE_URL" --format=custom --no-owner --no-acl --file="$DUMP_TMP"
test -s "$DUMP_TMP"

printf 'Validating archive structure\n'
pg_restore --list "$DUMP_TMP" > "$WORK_DIR/archive.list"
test -s "$WORK_DIR/archive.list"

(cd "$WORK_DIR" && sha256sum "$BACKUP_NAME" > "$CHECKSUM_TMP")
chmod 600 "$DUMP_TMP" "$CHECKSUM_TMP"

# Publish only after the dump, archive listing and checksum all succeed.
mv -- "$DUMP_TMP" "$BACKUP_PATH"
mv -- "$CHECKSUM_TMP" "$CHECKSUM_PATH"

printf 'Backup published: %s\n' "$BACKUP_PATH"
printf 'Backup size: %s\n' "$(du -h "$BACKUP_PATH" | cut -f1)"

# Retention runs only after a new backup has been validated and published.
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'erp03-*.dump' \
  -mtime "+$BACKUP_RETENTION_DAYS" -delete
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'erp03-*.dump.sha256' \
  -mtime "+$BACKUP_RETENTION_DAYS" -delete
