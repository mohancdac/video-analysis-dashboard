"""Add external_report_attempts + external_processing_jobs.attempt_number.

Retry previously could not run at all once a report had been received
(retry_job rejected any status that was not failed), and a callback for
an already-completed job was discarded outright -- so there was no way to
replace a bad report with a corrected one.

Allowing that raises the obvious risk of a Work Item accumulating R1, R2,
R3 all active at once. It cannot: uq_external_job_service_target already
guarantees exactly ONE job row per (Work Item, service), and that row
holds the current report. This migration adds the history table the
replacement writes the OUTGOING report into, so a superseded report is
preserved for audit rather than destroyed.

Purely additive: a new table plus one nullable-with-default column. No
existing row changes meaning, and nothing reads this table to decide
which report is current -- the job row alone does that.

Revision ID: 0053_external_report_attempts
Revises: 0052_website_status_source
Create Date: 2026-09-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0053_external_report_attempts"
down_revision: str | None = "0052_website_status_source"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "external_report_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("external_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", sa.String(length=200), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("report_file_path", sa.Text(), nullable=True),
        sa.Column("report_file_name", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["external_job_id"], ["external_processing_jobs.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_report_attempts_job", "external_report_attempts", ["external_job_id"])

    # Which attempt the CURRENT report came from. Existing rows are
    # attempt 1 by definition -- they have never been retried, since
    # retry-after-completion was impossible before this change.
    op.add_column(
        "external_processing_jobs",
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
    )
    # Which attempt the STORED report came from -- compared against
    # attempt_number to tell a retry result from a duplicate callback.
    op.add_column(
        "external_processing_jobs",
        sa.Column("report_attempt_number", sa.Integer(), nullable=True),
    )
    # Existing rows that already hold a report came from attempt 1.
    op.execute(
        "UPDATE external_processing_jobs SET report_attempt_number = 1 "
        "WHERE report_file_path IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("external_processing_jobs", "report_attempt_number")
    op.drop_column("external_processing_jobs", "attempt_number")
    op.drop_index("ix_report_attempts_job", table_name="external_report_attempts")
    op.drop_table("external_report_attempts")
