"""Add telegram_evidence_urls: a record of every URL found in a channel's evidence.

Previously the evidence pipeline turned domains straight into Work Items
and discarded everything else -- a WhatsApp link or a Telegram link left
no trace, so "what did this channel mention, and what happened to each
one?" was unanswerable, and "0 websites created" was indistinguishable
from "the fetch never ran".

Purely additive: a new table, no existing table or row is touched.

Revision ID: 0051_telegram_evidence_urls
Revises: 0050_telegram_evidence
Create Date: 2026-09-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0051_telegram_evidence_urls"
down_revision: str | None = "0050_telegram_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "telegram_evidence_urls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("external_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("complaint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=False),
        sa.Column("classification", sa.String(length=20), nullable=False),
        sa.Column("is_dispatchable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("investigation_target_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("skip_reason", sa.Text(), nullable=True),
        sa.Column("mention_count", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["external_job_id"], ["external_processing_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["investigation_target_id"], ["investigation_targets.id"], ondelete="SET NULL"),
        # One row per URL per job -- re-running Fetch Evidence updates the
        # existing rows rather than accumulating duplicates.
        sa.UniqueConstraint("external_job_id", "normalized_value", name="uq_evidence_url_job_value"),
    )
    op.create_index("ix_evidence_urls_job", "telegram_evidence_urls", ["external_job_id"])
    op.create_index("ix_evidence_urls_complaint", "telegram_evidence_urls", ["complaint_id"])


def downgrade() -> None:
    op.drop_index("ix_evidence_urls_complaint", table_name="telegram_evidence_urls")
    op.drop_index("ix_evidence_urls_job", table_name="telegram_evidence_urls")
    op.drop_table("telegram_evidence_urls")
