from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKUP_SCRIPT = ROOT / "scripts" / "backup.sh"
VERIFY_SCRIPT = ROOT / "scripts" / "backup_verify.sh"


class BackupScriptContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.backups = self.root / "backups"
        self.bin.mkdir()
        self.backups.mkdir()
        self._executable(
            "pg_dump",
            """#!/usr/bin/env bash
set -Eeuo pipefail
[[ -n "${PGPASSFILE:-}" && -f "$PGPASSFILE" ]]
[[ -z "${DATABASE_URL:-}" ]]
[[ "$*" != *test-password* ]]
if [[ "${EXPECT_SSLMODE:-}" == "require" ]]; then
  [[ "$*" == *"sslmode=require"* ]]
fi
output=''
for arg in "$@"; do
  case "$arg" in
    --file=*) output="${arg#--file=}" ;;
    --dbname=postgresql://*) ;;
    --dbname=*) echo "unexpected database URL scheme" >&2; exit 7 ;;
  esac
done
[[ -n "$output" ]]
[[ "$(stat -c '%a' "$PGPASSFILE")" == "600" ]]
grep -q 'test-password' "$PGPASSFILE"
printf 'test-custom-postgres-archive\\n' > "$output"
""",
        )
        self._executable(
            "pg_restore",
            """#!/usr/bin/env bash
set -Eeuo pipefail
[[ "$1" == --list && -s "$2" ]]
echo 'TABLE public.backup_contract_fixture'
""",
        )
        self.env = os.environ.copy()
        self.env.update(
            {
                "PATH": f"{self.bin}{os.pathsep}{self.env['PATH']}",
                "DATABASE_URL": (
                    "postgresql://test-user:test-password@"
                    "127.0.0.1:5432/test-db"
                ),
                "BACKUP_DIR": str(self.backups),
                "BACKUP_RETENTION_DAYS": "7",
            }
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _executable(self, name: str, content: str) -> None:
        path = self.bin / name
        path.write_text(content, encoding="utf-8")
        path.chmod(0o755)

    def _run(
        self, script: Path, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(script), *args],
            check=False,
            capture_output=True,
            text=True,
            env=env or self.env,
        )

    def test_backup_requires_database_url(self) -> None:
        env = self.env.copy()
        env.pop("DATABASE_URL")
        result = self._run(BACKUP_SCRIPT, env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATABASE_URL must be set", result.stderr)

    def test_backup_and_archive_verification_succeed(self) -> None:
        created = self._run(BACKUP_SCRIPT)
        self.assertEqual(created.returncode, 0, created.stderr)
        dumps = list(self.backups.glob("erp03-*.dump"))
        self.assertEqual(len(dumps), 1)
        self.assertTrue(Path(f"{dumps[0]}.sha256").is_file())
        self.assertEqual(dumps[0].stat().st_mode & 0o777, 0o600)

        verified = self._run(VERIFY_SCRIPT)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertIn("archive integrity verified", verified.stdout)
        self.assertIn("does not replace a restore drill", verified.stdout)

    def test_verifier_rejects_tampered_backup(self) -> None:
        created = self._run(BACKUP_SCRIPT)
        self.assertEqual(created.returncode, 0, created.stderr)
        dump = next(self.backups.glob("erp03-*.dump"))
        dump.write_bytes(dump.read_bytes() + b"tampered")

        verified = self._run(VERIFY_SCRIPT, str(dump))
        self.assertNotEqual(verified.returncode, 0)

    def test_asyncpg_url_normalizes_ssl_and_hides_password(self) -> None:
        env = self.env.copy()
        env["DATABASE_URL"] = (
            "postgresql+asyncpg://test-user:test-password@"
            "127.0.0.1:5432/test-db?ssl=require"
        )
        env["EXPECT_SSLMODE"] = "require"
        result = self._run(BACKUP_SCRIPT, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_non_postgresql_url_is_rejected(self) -> None:
        env = self.env.copy()
        env["DATABASE_URL"] = "sqlite:///erp03.db"
        result = self._run(BACKUP_SCRIPT, env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must use postgresql://", result.stderr)

    def test_invalid_retention_period_is_rejected(self) -> None:
        env = self.env.copy()
        env["BACKUP_RETENTION_DAYS"] = "-1"
        result = self._run(BACKUP_SCRIPT, env=env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("non-negative integer", result.stderr)


if __name__ == "__main__":
    unittest.main()
