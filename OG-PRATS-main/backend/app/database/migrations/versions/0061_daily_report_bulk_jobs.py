"""Create daily_report_bulk_jobs: real progress for Download All / Ingest All.

One row per run. The worker records each report it actually finishes, so
the page shows processed / succeeded / failed from real work, and a run
survives navigating away. The work itself still goes through the existing
single-report download and ingest functions.

Purely additive.

Revision ID: 0061_daily_report_bulk_jobs
Revises: 0060_final_reports
Create Date: 2026-09-22 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0061_daily_report_bulk_jobs"
down_revision: str | None = "0060_final_reports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_report_bulk_jobs",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column("operation", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="running"),
        sa.Column("report_link_ids", ARRAY(PGUUID(as_uuid=True)), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("succeeded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("previously_done", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_label", sa.Text(), nullable=True),
        sa.Column("started_by_user_id", PGUUID(as_uuid=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("operation IN ('download', 'ingest')", name="ck_bulk_jobs_operation"),
        sa.CheckConstraint("status IN ('running', 'completed')", name="ck_bulk_jobs_status"),
        sa.ForeignKeyConstraint(["started_by_user_id"], ["users.id"],
                                name="fk_bulk_jobs_started_by", ondelete="SET NULL"),
    )
    op.create_index("ix_bulk_jobs_operation_status", "daily_report_bulk_jobs", ["operation", "status"])


def downgrade() -> None:
    op.drop_index("ix_bulk_jobs_operation_status", table_name="daily_report_bulk_jobs")
    op.drop_table("daily_report_bulk_jobs")
