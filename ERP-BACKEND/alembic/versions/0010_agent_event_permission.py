"""Register the permission to submit and inspect agent events."""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

from app.db.base import GUID

revision: str = "0010_agent_event_permission"
down_revision: str | Sequence[str] | None = "0009_invoice_numbering_index"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PERMISSION_ID = "00000000-0000-0000-0000-000000001001"


def upgrade() -> None:
    permissions = sa.table(
        "permissions",
        sa.column("id", GUID()),
        sa.column("code", sa.String(120)),
        sa.column("description", sa.String(300)),
    )
    op.execute(permissions.delete().where(permissions.c.code == "agent.events.execute"))
    op.bulk_insert(
        permissions,
        [
            {
                "id": _PERMISSION_ID,
                "code": "agent.events.execute",
                "description": "Submit and inspect automated agent events",
            },
        ],
    )
    roles = sa.table("roles", sa.column("id", GUID()), sa.column("name", sa.String(120)))
    role_permissions = sa.table(
        "role_permissions",
        sa.column("role_id", GUID()),
        sa.column("permission_id", GUID()),
    )
    op.execute(
        role_permissions.insert().from_select(
            ["role_id", "permission_id"],
            sa.select(roles.c.id, sa.literal(_PERMISSION_ID, type_=GUID())).where(
                roles.c.name == "Owner"
            ),
        )
    )


def downgrade() -> None:
    role_permissions = sa.table("role_permissions", sa.column("permission_id", GUID()))
    permissions = sa.table("permissions", sa.column("id", GUID()))
    op.execute(
        role_permissions.delete().where(role_permissions.c.permission_id == _PERMISSION_ID)
    )
    op.execute(permissions.delete().where(permissions.c.id == _PERMISSION_ID))
