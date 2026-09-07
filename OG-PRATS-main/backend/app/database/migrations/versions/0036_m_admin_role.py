"""Seed the new `m_admin` role -- a limited management role, separate from
and additional to the existing `admin`/`analyst` roles.

Additive only: inserts one row into the existing `roles` table. No RBAC
structure, table, or existing role is modified. m_admin's actual
permissions are enforced entirely in the application layer (per-endpoint
dependencies), not by this migration -- this only makes the role
selectable/assignable.

Revision ID: 0036_m_admin_role
Revises: 0035_health_status
Create Date: 2026-08-21 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036_m_admin_role"
down_revision: str | None = "0035_health_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            INSERT INTO roles (code, name, description)
            SELECT 'm_admin',
                   'M-Admin',
                   'Limited management role: create complaints, change priority, '
                   'view Dashboard, view/download Daily Reports (without Google Docs '
                   'source links), and Sheet Export. No Work Item, report, user, or '
                   'system-configuration access.'
            WHERE NOT EXISTS (
                SELECT 1 FROM roles WHERE lower(code) = 'm_admin' AND deleted_at IS NULL
            )
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM roles WHERE code = 'm_admin'"))
