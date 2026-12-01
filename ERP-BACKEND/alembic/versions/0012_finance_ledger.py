"""Create double-entry finance ledger and permission catalog."""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

from app.db.base import GUID

revision: str = "0012_finance_ledger"
down_revision: str | Sequence[str] | None = "0011_daily_close_permission"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PERMISSIONS = (
    ("00000000-0000-0000-0000-000000000520", "finance.accounts.view", "View chart of accounts"),
    ("00000000-0000-0000-0000-000000000521", "finance.accounts.manage", "Manage chart of accounts"),
    ("00000000-0000-0000-0000-000000000522", "finance.journals.view", "View posted journal entries"),
    ("00000000-0000-0000-0000-000000000523", "finance.journals.post", "Post balanced journal entries"),
    ("00000000-0000-0000-0000-000000000524", "finance.reports.view", "View finance reports and trial balance"),
)


def upgrade() -> None:
    op.create_table(
        "finance_accounts",
        sa.Column("id", GUID(), primary_key=True, nullable=False),
        sa.Column("business_id", GUID(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("account_type", sa.String(16), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("allow_posting", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("business_id", "code", name="uq_finance_accounts_business_code"),
    )
    op.create_index("ix_finance_accounts_business_type", "finance_accounts", ["business_id", "account_type"])
    op.create_table(
        "journal_entries",
        sa.Column("id", GUID(), primary_key=True, nullable=False),
        sa.Column("business_id", GUID(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", GUID(), sa.ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("entry_no", sa.String(64), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
        sa.Column("source_type", sa.String(40)),
        sa.Column("source_id", GUID()),
        sa.Column("idempotency_key", sa.String(255)),
        sa.Column("request_fingerprint", sa.String(64)),
        sa.Column("status", sa.String(16), nullable=False, server_default="posted"),
        sa.Column("created_by", GUID(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("business_id", "branch_id", "entry_no", name="uq_journal_entries_branch_no"),
        sa.UniqueConstraint("business_id", "branch_id", "idempotency_key", name="uq_journal_entries_idempotency"),
    )
    op.create_index("ix_journal_entries_branch_posted", "journal_entries", ["branch_id", "posted_at"])
    op.create_index("ix_journal_entries_source", "journal_entries", ["business_id", "source_type", "source_id"])
    op.create_table(
        "journal_lines",
        sa.Column("id", GUID(), primary_key=True, nullable=False),
        sa.Column("entry_id", GUID(), sa.ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", GUID(), sa.ForeignKey("finance_accounts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(240)),
        sa.Column("debit", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.Column("credit", sa.Numeric(18, 2), nullable=False, server_default="0"),
        sa.UniqueConstraint("entry_id", "line_no", name="uq_journal_lines_entry_line"),
        sa.CheckConstraint("(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)", name="ck_journal_lines_journal_line_one_sided"),
    )
    op.create_index("ix_journal_lines_account", "journal_lines", ["account_id", "entry_id"])
    permissions = sa.table("permissions", sa.column("id", GUID()), sa.column("code", sa.String(120)),
                           sa.column("description", sa.String(300)))
    op.bulk_insert(permissions, [{"id": uid, "code": code, "description": description}
                                 for uid, code, description in _PERMISSIONS])


def downgrade() -> None:
    role_permissions = sa.table("role_permissions", sa.column("permission_id", GUID()))
    permissions = sa.table("permissions", sa.column("id", GUID()))
    ids = [item[0] for item in _PERMISSIONS]
    op.execute(role_permissions.delete().where(role_permissions.c.permission_id.in_(ids)))
    op.execute(permissions.delete().where(permissions.c.id.in_(ids)))
    op.drop_index("ix_journal_lines_account", table_name="journal_lines")
    op.drop_table("journal_lines")
    op.drop_index("ix_journal_entries_source", table_name="journal_entries")
    op.drop_index("ix_journal_entries_branch_posted", table_name="journal_entries")
    op.drop_table("journal_entries")
    op.drop_index("ix_finance_accounts_business_type", table_name="finance_accounts")
    op.drop_table("finance_accounts")
