"""Add assigned_at to investigation_targets.

Required to correctly distinguish "assigned today" from "submitted
today" in Daily Reports (Part 2) -- previously there was no way to know
WHEN a Work Item was assigned, only WHO it's assigned to.

Revision ID: 0027_target_assigned_at
Revises: 0026_daily_report_fields
Create Date: 2026-08-14 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027_target_assigned_at"
down_revision: str | None = "0026_daily_report_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("investigation_targets", sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True))
    # Backfill: existing already-assigned targets get their assignment
    # timestamp set to their own created_at, as the best available
    # approximation -- never fabricated as "today".
    op.execute(
        "UPDATE investigation_targets SET assigned_at = created_at "
        "WHERE assigned_to_user_id IS NOT NULL AND assigned_at IS NULL"
    )


def downgrade() -> None:
    op.drop_column("investigation_targets", "assigned_at")
