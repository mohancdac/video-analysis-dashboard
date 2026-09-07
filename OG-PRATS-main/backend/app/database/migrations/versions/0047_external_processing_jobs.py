"""Add external_processing_jobs.

One row per (Work Item, external service) -- see
app/models/external_processing_job.py for why that shape (rather than one
per complaint or one per outbound request) is what makes per-target
independence and duplicate-callback protection work.

Purely additive: a new table only, nothing existing is altered.

Revision ID: 0047_external_processing_jobs
Revises: 0046_other_platform
Create Date: 2026-09-03 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0047_external_processing_jobs"
down_revision: str | None = "0046_other_platform"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "external_processing_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("service", sa.String(32), nullable=False),
        sa.Column("job_id", sa.String(100), nullable=False),
        sa.Column(
            "complaint_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "investigation_target_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("investigation_targets.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("report_file_path", sa.Text(), nullable=True),
        sa.Column("report_file_name", sa.Text(), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        # Duplicate-callback protection (protocol section 17): a retried
        # callback for the same target in the same job resolves to the
        # existing row instead of creating a second report.
        sa.UniqueConstraint("service", "job_id", "investigation_target_id", name="uq_external_job_service_job_target"),
    )
    op.create_index(
        "ix_external_processing_jobs_target_id", "external_processing_jobs", ["investigation_target_id"],
    )
    op.create_index(
        "ix_external_processing_jobs_complaint_id", "external_processing_jobs", ["complaint_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_external_processing_jobs_complaint_id", table_name="external_processing_jobs")
    op.drop_index("ix_external_processing_jobs_target_id", table_name="external_processing_jobs")
    op.drop_table("external_processing_jobs")
