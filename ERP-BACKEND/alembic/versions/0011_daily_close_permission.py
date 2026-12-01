"""Register read-only daily-close reporting permission."""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

from app.db.base import GUID

revision: str = "0011_daily_close_permission"
down_revision: str | Sequence[str] | None = "0010_inventory_transfer_permission"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PERMISSION_ID = "00000000-0000-0000-0000-000000000511"
_PERMISSION_CODE = "reports.daily_close.view"


def upgrade() -> None:
    permissions = sa.table(
        "permissions",
        sa.column("id", GUID()),
        sa.column("code", sa.String(120)),
        sa.column("description", sa.String(300)),
    )
    op.execute(permissions.delete().where(permissions.c.code == _PERMISSION_CODE))
    op.bulk_insert(
        permissions,
        [{
            "id": _PERMISSION_ID,
            "code": _PERMISSION_CODE,
            "description": "View branch-scoped daily sales and collections summaries",
        }],
    )


def downgrade() -> None:
    role_permissions = sa.table(
        "role_permissions",
        sa.column("permission_id", GUID()),
    )
    permissions = sa.table("permissions", sa.column("id", GUID()))
    op.execute(role_permissions.delete().where(role_permissions.c.permission_id == _PERMISSION_ID))
    op.execute(permissions.delete().where(permissions.c.id == _PERMISSION_ID))
