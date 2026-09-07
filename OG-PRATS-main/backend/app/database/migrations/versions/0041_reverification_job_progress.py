"""Add per-target progress columns to reverification_jobs -- total/
processed counts, current target, and live available/not-available/
failed tallies, so the frontend can show real progress (not simulated)
while a scan is running, and recover that progress on page refresh.

Revision ID: 0041_reverification_job_progress
Revises: 0040_reverification_jobs
Create Date: 2026-08-27 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0041_reverification_job_progress"
down_revision: str | None = "0040_reverification_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("reverification_jobs", sa.Column("total_targets", sa.Integer, nullable=True))
    op.add_column("reverification_jobs", sa.Column("processed_targets", sa.Integer, nullable=False, server_default="0"))
    op.add_column("reverification_jobs", sa.Column("current_target_name", sa.Text, nullable=True))
    op.add_column("reverification_jobs", sa.Column("available_count", sa.Integer, nullable=False, server_default="0"))
    op.add_column("reverification_jobs", sa.Column("not_available_count", sa.Integer, nullable=False, server_default="0"))
    op.add_column("reverification_jobs", sa.Column("failed_count", sa.Integer, nullable=False, server_default="0"))


def downgrade() -> None:
    for col in ("total_targets", "processed_targets", "current_target_name", "available_count", "not_available_count", "failed_count"):
        op.drop_column("reverification_jobs", col)
