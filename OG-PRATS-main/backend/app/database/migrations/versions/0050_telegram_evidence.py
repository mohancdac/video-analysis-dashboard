"""Add Telegram evidence pipeline fields.

- external_processing_jobs.channel_id: the crawler's channel identifier,
  returned alongside the HTML report, needed to call the Evidence API.
- external_processing_jobs.evidence_fetched_at: idempotency marker so a
  duplicate Telegram callback can't re-fetch evidence and re-create the
  same discovered websites.
- external_processing_jobs.evidence_url_count: for the pipeline-status
  UI ("12 URLs found").
- investigation_targets.discovered_from_target_id: self-referencing FK
  tracing a discovered website back to the Telegram Work Item it came
  from.

Purely additive: every new column is nullable, no existing row changes.

Revision ID: 0050_telegram_evidence
Revises: 0049_external_job_one_per_target
Create Date: 2026-09-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0050_telegram_evidence"
down_revision: str | None = "0049_external_job_one_per_target"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("external_processing_jobs", sa.Column("channel_id", sa.String(length=64), nullable=True))
    op.add_column("external_processing_jobs", sa.Column("evidence_fetched_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("external_processing_jobs", sa.Column("evidence_url_count", sa.Integer(), nullable=True))

    op.add_column(
        "investigation_targets",
        sa.Column("discovered_from_target_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_investigation_targets_discovered_from",
        "investigation_targets", "investigation_targets",
        ["discovered_from_target_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_investigation_targets_discovered_from", "investigation_targets", type_="foreignkey")
    op.drop_column("investigation_targets", "discovered_from_target_id")
    op.drop_column("external_processing_jobs", "evidence_url_count")
    op.drop_column("external_processing_jobs", "evidence_fetched_at")
    op.drop_column("external_processing_jobs", "channel_id")
