"""Add business-scoped permission for the transaction journal."""

from collections.abc import Sequence
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision: str = "0010_transactions_manage_permission"
down_revision: str | Sequence[str] | None = "0009_invoice_numbering_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("description", sa.String()),
    )
    roles = sa.table(
        "roles",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
    )
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )

    permission_id = bind.execute(
        sa.select(permissions.c.id).where(permissions.c.code == "transactions.manage")
    ).scalar_one_or_none()
    if permission_id is None:
        permission_id = uuid4()
        bind.execute(
            sa.insert(permissions).values(
                id=permission_id,
                code="transactions.manage",
                description="Manage the tenant-scoped transaction journal",
            )
        )

    owner_role_ids = bind.execute(
        sa.select(roles.c.id).where(roles.c.name == "Owner")
    ).scalars()
    for role_id in owner_role_ids:
        existing = bind.execute(
            sa.select(role_permissions.c.role_id).where(
                role_permissions.c.role_id == role_id,
                role_permissions.c.permission_id == permission_id,
            )
        ).first()
        if existing is None:
            bind.execute(
                sa.insert(role_permissions).values(
                    role_id=role_id,
                    permission_id=permission_id,
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    permissions = sa.table(
        "permissions",
        sa.column("id", sa.Uuid()),
        sa.column("code", sa.String()),
    )
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
    )
    permission_id = bind.execute(
        sa.select(permissions.c.id).where(permissions.c.code == "transactions.manage")
    ).scalar_one_or_none()
    if permission_id is not None:
        bind.execute(
            sa.delete(role_permissions).where(role_permissions.c.permission_id == permission_id)
        )
        bind.execute(sa.delete(permissions).where(permissions.c.id == permission_id))
