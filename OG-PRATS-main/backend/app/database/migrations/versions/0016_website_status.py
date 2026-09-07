"""Simplify the Analyst workflow:
  - Remove Investigation Result entirely (investigation_result, investigation_remarks)
  - Add website_status (reachable/not_available/other) — replaces the separate
    "Not Available" tab; drives Work Item Status going forward
  - availability_status/availability_remarks become read-only everywhere
    ("Automatic Detection") — no schema change needed for that, enforced in
    application code only (removed from every editable schema)

Revision ID: 0016_website_status
Revises: 0015_investigation_result_v2
Create Date: 2026-08-13 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_website_status"
down_revision: str | None = "0015_investigation_result_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("investigation_targets", sa.Column("website_status", sa.String(length=20), nullable=True))

    # Backfill a reasonable Website Status for existing rows so history isn't lost:
    #   - already marked Not Available -> not_available
    #   - already Completed (had a report link) -> reachable (they were investigated while reachable)
    #   - everything else -> left NULL (unset; the analyst hasn't concluded yet)
    op.execute(
        "UPDATE investigation_targets SET website_status = 'not_available' WHERE is_not_available = true"
    )
    op.execute(
        "UPDATE investigation_targets SET website_status = 'reachable' "
        "WHERE is_not_available = false AND status = 'completed'"
    )

    op.drop_column("investigation_targets", "investigation_result")
    op.drop_column("investigation_targets", "investigation_remarks")


def downgrade() -> None:
    op.add_column("investigation_targets", sa.Column("investigation_result", sa.String(length=40), nullable=True))
    op.add_column("investigation_targets", sa.Column("investigation_remarks", sa.Text(), nullable=True))
    op.drop_column("investigation_targets", "website_status")
