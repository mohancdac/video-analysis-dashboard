"""Add reverification_jobs -- a minimal, DB-backed record of each
re-verification scan's status/progress, so the frontend can poll for
scan state across page navigation and browser refresh, and so scan
state is never held only in module-level Python memory (which would be
unsafe with multiple server workers/processes).

Only one column set is needed: this is deliberately NOT a full
per-target progress tracker (that would need a second table keyed by
target, which is a larger change) -- it tracks the job as a whole:
whether one is currently running, and the aggregate result once it
completes.

Revision ID: 0040_reverification_jobs
Revises: 0039_work_item_priority
Create Date: 2026-08-27 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0040_reverification_jobs"
down_revision: str | None = "0039_work_item_priority"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reverification_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="running"),  # running | completed | failed
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("monitored_count", sa.Integer, nullable=True),
        sa.Column("eligible_count", sa.Integer, nullable=True),
        sa.Column("checked_count", sa.Integer, nullable=True),
        sa.Column("recovered_count", sa.Integer, nullable=True),
        sa.Column("error_count", sa.Integer, nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
    )
    op.create_index("ix_reverification_jobs_status", "reverification_jobs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_reverification_jobs_status", table_name="reverification_jobs")
    op.drop_table("reverification_jobs")
