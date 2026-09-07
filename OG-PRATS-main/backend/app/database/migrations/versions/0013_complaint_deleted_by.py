"""Add complaints.deleted_by — completes the soft-delete audit trail
(deleted_at/is_deleted-equivalent already existed; this adds who deleted it).

Revision ID: 0013_complaint_deleted_by
Revises: 0012_target_availability
Create Date: 2026-08-10 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_complaint_deleted_by"
down_revision: str | None = "0012_target_availability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("complaints", sa.Column("deleted_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_complaints_deleted_by_users", "complaints", "users", ["deleted_by"], ["id"], ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("fk_complaints_deleted_by_users", "complaints", type_="foreignkey")
    op.drop_column("complaints", "deleted_by")
