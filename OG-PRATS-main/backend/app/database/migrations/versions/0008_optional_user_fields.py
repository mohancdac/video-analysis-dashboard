"""Make users.full_name and users.email optional — only username/password/role
are required to create a user now.

Revision ID: 0008_optional_user_fields
Revises: 0007_rbac_foundation
Create Date: 2026-08-05 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008_optional_user_fields"
down_revision: str | None = "0007_rbac_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("users", "full_name", nullable=True)
    op.alter_column("users", "email", nullable=True)


def downgrade() -> None:
    # Backfill so the NOT NULL re-add doesn't fail on any rows created while optional.
    op.execute("UPDATE users SET full_name = username WHERE full_name IS NULL")
    op.execute("UPDATE users SET email = username || '@local.invalid' WHERE email IS NULL")
    op.alter_column("users", "email", nullable=False)
    op.alter_column("users", "full_name", nullable=False)
