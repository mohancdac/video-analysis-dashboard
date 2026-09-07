"""Target Deduplication and Complaint-to-Indicator Linking.

Adds the complaint_indicators many-to-many occurrence table and the
occurrence/complaint counters on indicators. No report linking in this
phase — Report Intelligence is untouched.

Revision ID: 0020_complaint_indicators
Revises: 0019_indicator_registry
Create Date: 2026-08-17 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020_complaint_indicators"
down_revision: str | None = "0019_indicator_registry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "indicators", sa.Column("occurrence_count", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "indicators", sa.Column("complaint_count", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "indicators", sa.Column("last_seen_complaint_number", sa.String(length=100), nullable=True)
    )

    op.create_table(
        "complaint_indicators",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("complaint_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("indicator_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("occurrence_index", sa.Integer(), server_default="0", nullable=False),
        sa.Column("complaint_number", sa.String(length=100), nullable=True),
        sa.Column("source_row", sa.Text(), nullable=True),
        sa.Column("platform", sa.String(length=20), nullable=True),
        sa.Column("imported_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["complaint_id"], ["complaints.id"],
            name="fk_complaint_indicators_complaint_id_complaints", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["indicator_id"], ["indicators.id"],
            name="fk_complaint_indicators_indicator_id_indicators", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_complaint_indicators"),
        sa.UniqueConstraint(
            "complaint_id", "indicator_id", "occurrence_index",
            name="uq_complaint_indicators_complaint_indicator_occurrence",
        ),
    )
    op.create_index("ix_complaint_indicators_indicator_id", "complaint_indicators", ["indicator_id"])
    op.create_index("ix_complaint_indicators_complaint_id", "complaint_indicators", ["complaint_id"])


def downgrade() -> None:
    op.drop_index("ix_complaint_indicators_complaint_id", table_name="complaint_indicators")
    op.drop_index("ix_complaint_indicators_indicator_id", table_name="complaint_indicators")
    op.drop_table("complaint_indicators")
    op.drop_column("indicators", "last_seen_complaint_number")
    op.drop_column("indicators", "complaint_count")
    op.drop_column("indicators", "occurrence_count")
