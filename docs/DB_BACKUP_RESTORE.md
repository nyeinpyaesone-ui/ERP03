# ERP03 Database Backup and Restore

## Backup format and prerequisites

The backup scripts use PostgreSQL's custom archive format. This format supports selective restore and is validated with `pg_restore --list`.

Required runtime tools:

- `pg_dump` and `pg_restore` (same supported PostgreSQL major version as the server)
- `python3` (standard library only; parses the application connection URL and creates a protected password file)
- `sha256sum`

Required environment:

- `DATABASE_URL`: PostgreSQL connection URL used by the application. Both `postgresql://` and SQLAlchemy's `postgresql+asyncpg://` scheme are accepted.
- `BACKUP_DIR`: dedicated backup directory; defaults to `/data/backups`.
- `BACKUP_RETENTION_DAYS`: non-negative retention period; defaults to 7.

The script writes credentials to a temporary `.pgpass` file with mode `0600`, removes `DATABASE_URL` from its child-process environment, and invokes `pg_dump` with a sanitized URI that contains no password. Do not log or print the connection URL. Inject it through the deployment secret store.

## Create and verify a backup

Inject `DATABASE_URL` from the deployment secret manager, then run:

```bash
export BACKUP_DIR=/data/backups
export BACKUP_RETENTION_DAYS=14

./scripts/backup.sh
./scripts/backup_verify.sh
# Or verify a specific archive:
./scripts/backup_verify.sh /data/backups/erp03-<timestamp>-<pid>.dump
```

The backup script:

1. Creates the backup directory with owner-only permissions.
2. Writes a temporary custom-format archive.
3. Checks that PostgreSQL can list the archive contents.
4. Computes a SHA-256 checksum.
5. Publishes the archive and checksum only after validation.
6. Applies retention cleanup after a new backup has been published.

Archive files and checksum files are created with mode `0600`. The verifier checks the checksum and archive structure. **It does not restore the database and is not evidence of a successful restore drill.**

## Restore drill (isolated target only)

Run restore drills against a disposable PostgreSQL database or isolated recovery instance—not production. Inject `RESTORE_DATABASE_URL` from a secret manager for the isolated target.

```bash
pg_restore --exit-on-error --no-owner --no-acl \
  --dbname="$RESTORE_DATABASE_URL" \
  /data/backups/erp03-<timestamp>-<pid>.dump
```

After restore, verify the Alembic revision, expected tables and indexes, tenant-scoped records, and representative business invariants. Record the backup timestamp, source database identity, restore target, elapsed time, validation results, and operator. Do not treat a successful `pg_restore` exit code alone as business-level recovery evidence.

## Encryption and scheduling are external deployment requirements

The scripts do not encrypt backup archives. Production backup storage must provide encryption at rest through an approved encrypted volume or object-storage KMS policy, restricted access, and encrypted transport. Configure lifecycle retention and an automated schedule in the actual hosting environment. Do not claim the encryption or automated-backup checklist items complete until those controls are configured and independently verified.

## Automated contract tests

`tests/test_backup_scripts.py` exercises the scripts with stubbed PostgreSQL client binaries. It verifies required configuration, URL normalization, protected password-file permissions, that the password is not passed in child-process arguments, archive/checksum creation, archive verification, tamper detection, and invalid retention rejection. These are script contract tests only; they do not replace a live PostgreSQL backup and restore drill.
