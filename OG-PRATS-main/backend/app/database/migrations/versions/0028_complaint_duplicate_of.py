"""Add complaint-level duplicate-of relationship.

A separate, coarser relationship from Work Item-level duplicate_of_target_id
-- "most/all of this complaint is a duplicate" vs "only this particular
target is a duplicate". Both coexist; this migration only adds the new one.

Revision ID: 0028_complaint_duplicate_of
Revises: 0027_target_assigned_at
Create Date: 2026-08-15 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0028_complaint_duplicate_of"
down_revision: str | None = "0027_target_assigned_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "complaints",
        sa.Column("duplicate_of_complaint_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_complaints_duplicate_of_complaint_id", "complaints",
        "complaints", ["duplicate_of_complaint_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_complaints_duplicate_of_complaint_id", "complaints", ["duplicate_of_complaint_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_complaints_duplicate_of_complaint_id", table_name="complaints")
    op.drop_constraint("fk_complaints_duplicate_of_complaint_id", "complaints", type_="foreignkey")
    op.drop_column("complaints", "duplicate_of_complaint_id")
