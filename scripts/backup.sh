#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

: "${DATABASE_URL:?DATABASE_URL must be set to the PostgreSQL connection URL}"

BACKUP_DIR="${BACKUP_DIR:-/data/backups}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"

if [[ ! "$BACKUP_RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
  echo "BACKUP_RETENTION_DAYS must be a non-negative integer" >&2
  exit 2
fi

for command in pg_dump pg_restore sha256sum find mktemp python3; do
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
WORK_DIR="$(mktemp -d "$BACKUP_DIR/.erp03-backup.XXXXXX")"

cleanup() {
  rm -rf -- "$WORK_DIR"
}
trap cleanup EXIT

# Parse the SQLAlchemy/libpq URL into a protected .pgpass file and a sanitized
# URI. The database password is never placed in pg_dump's command-line args.
python3 - "$WORK_DIR/pgpass" "$WORK_DIR/connection-uri" <<'PY'
import os
import sys
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

pgpass_path, uri_path = sys.argv[1:3]
raw_url = os.environ["DATABASE_URL"]
parsed = urlsplit(raw_url)

if parsed.scheme not in {"postgresql", "postgresql+asyncpg"}:
    raise SystemExit("DATABASE_URL must use postgresql:// or postgresql+asyncpg://")
if not parsed.hostname or not parsed.path or parsed.path == "/":
    raise SystemExit("DATABASE_URL must include a database host and database name")
if parsed.fragment:
    raise SystemExit("DATABASE_URL must not contain a URL fragment")

host = parsed.hostname
port = parsed.port or 5432
database = unquote(parsed.path.lstrip("/"))
username = unquote(parsed.username or "")
password = unquote(parsed.password or "")
if not username or not database:
    raise SystemExit("DATABASE_URL must include a database username and database name")
if any("\n" in value or "\r" in value for value in (host, database, username, password)):
    raise SystemExit("DATABASE_URL fields must not contain newline characters")

def pgpass_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace(":", "\\:")

pgpass_line = ":".join(
    pgpass_escape(value) for value in (host, str(port), database, username, password)
)
with open(pgpass_path, "w", encoding="utf-8") as handle:
    handle.write(pgpass_line + "\n")
os.chmod(pgpass_path, 0o600)

host_literal = f"[{host}]" if ":" in host else host
port_literal = f":{port}" if parsed.port else ""
query_items = parse_qsl(parsed.query, keep_blank_values=True)
query_items = [("sslmode" if key == "ssl" else key, value) for key, value in query_items]
safe_uri = urlunsplit(
    ("postgresql", f"{quote(username, safe='')}@{host_literal}{port_literal}", parsed.path, urlencode(query_items), "")
)
with open(uri_path, "w", encoding="utf-8") as handle:
    handle.write(safe_uri)
os.chmod(uri_path, 0o600)
PY

# Do not pass the original credential-bearing URL to PostgreSQL child processes.
unset DATABASE_URL
export PGPASSFILE="$WORK_DIR/pgpass"
PG_DUMP_DATABASE_URL="$(< "$WORK_DIR/connection-uri")"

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
mv -- "$CHECKSUM_TMP" "$BACKUP_PATH.sha256"

printf 'Backup published: %s\n' "$BACKUP_PATH"
printf 'Backup size: %s\n' "$(du -h "$BACKUP_PATH" | cut -f1)"

# Retention runs only after a new backup has been validated and published.
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'erp03-*.dump' \
  -mtime "+$BACKUP_RETENTION_DAYS" -delete
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'erp03-*.dump.sha256' \
  -mtime "+$BACKUP_RETENTION_DAYS" -delete
