"""Add external_processing_jobs.previous_job_ids.

A retry reassigns a job row's job_id, but the external service may still
deliver a callback quoting the ORIGINAL id -- its work was already queued
on their side when we retried. Without remembering the old ids, that
callback can't be matched and a genuine result is rejected 404 and lost.

Purely additive: a nullable column, no existing row changes.

Revision ID: 0048_job_previous_ids
Revises: 0047_external_processing_jobs
Create Date: 2026-09-07 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048_job_previous_ids"
down_revision: str | None = "0047_external_processing_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("external_processing_jobs", sa.Column("previous_job_ids", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("external_processing_jobs", "previous_job_ids")
