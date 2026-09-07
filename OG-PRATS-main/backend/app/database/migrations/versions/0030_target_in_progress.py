"""Widen investigation_targets status constraint to allow 'in_progress'.

complaints_status_valid already permits 'in_progress' from the original
migration (0005) -- this migration only needs to widen the Work Item
constraint, which currently only allows pending/completed/not_available.

Revision ID: 0030_target_in_progress
Revises: 0029_report_versioning
Create Date: 2026-08-18 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0030_target_in_progress"
down_revision: str | None = "0029_report_versioning"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("investigation_targets_status_valid", "investigation_targets", type_="check")
    op.create_check_constraint(
        "investigation_targets_status_valid", "investigation_targets",
        "status IN ('pending', 'in_progress', 'completed', 'not_available')",
    )


def downgrade() -> None:
    op.execute("UPDATE investigation_targets SET status = 'pending' WHERE status = 'in_progress'")
    op.drop_constraint("investigation_targets_status_valid", "investigation_targets", type_="check")
    op.create_check_constraint(
        "investigation_targets_status_valid", "investigation_targets",
        "status IN ('pending', 'completed', 'not_available')",
    )
