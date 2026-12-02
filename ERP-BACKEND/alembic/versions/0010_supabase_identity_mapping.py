"""Add stable Supabase Auth subject mapping to ERP users."""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0010_supabase_identity_mapping"
down_revision: str | Sequence[str] | None = "0009_invoice_numbering_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("supabase_user_id", sa.String(length=36), nullable=True))
        batch_op.create_unique_constraint("uq_users_supabase_user_id", ["supabase_user_id"])


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("uq_users_supabase_user_id", type_="unique")
        batch_op.drop_column("supabase_user_id")
