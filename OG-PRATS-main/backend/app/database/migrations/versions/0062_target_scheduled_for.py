"""Add investigation_targets.scheduled_for: the date an analyst is
scheduled to work an item.

A NEW column rather than reusing assigned_at, because assigned_at already
means "when the work was actually assigned" (the historical-backfill
field) and three features depend on that meaning: report submission
validation (a report may not predate assigned_at -- a future value would
block an analyst who finishes early), analyst performance (time-to-report
is measured from assigned_at -- a future value goes negative), and Today's
Activity (placed on assigned_at's day).

NULL means "not scheduled ahead": the item belongs to whenever it was
assigned, exactly as every item behaves today. Only a date AFTER today
makes an item Upcoming Work. Not a deadline -- a schedule.

Additive; no existing row changes.

Revision ID: 0062_target_scheduled_for
Revises: 0061_daily_report_bulk_jobs
Create Date: 2026-09-22 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0062_target_scheduled_for"
down_revision: str | None = "0061_daily_report_bulk_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("investigation_targets", sa.Column("scheduled_for", sa.Date(), nullable=True))
    # Serves "this analyst's upcoming work, nearest first".
    op.create_index(
        "ix_investigation_targets_assignee_scheduled",
        "investigation_targets", ["assigned_to_user_id", "scheduled_for"],
    )


def downgrade() -> None:
    op.drop_index("ix_investigation_targets_assignee_scheduled", table_name="investigation_targets")
    op.drop_column("investigation_targets", "scheduled_for")
