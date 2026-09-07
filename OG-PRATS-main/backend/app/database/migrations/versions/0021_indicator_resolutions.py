"""Indicator Resolution Engine — one authoritative resolution per Indicator.

Revision ID: 0021_indicator_resolutions
Revises: 0020_complaint_indicators
Create Date: 2026-08-18 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0021_indicator_resolutions"
down_revision: str | None = "0020_complaint_indicators"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "indicator_resolutions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("indicator_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resolution_type", sa.String(length=30), nullable=False),
        sa.Column("primary_report_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("related_report_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_source", sa.String(length=50), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.String(length=100), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("auto_resolved", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "resolution_type IN ('existing_report', 'new_investigation', 'not_available', "
            "'needs_reverification', 'pending_mapping', 'related_report_found')",
            name="indicator_resolutions_type_valid",
        ),
        sa.ForeignKeyConstraint(
            ["indicator_id"], ["indicators.id"],
            name="fk_indicator_resolutions_indicator_id_indicators", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["primary_report_id"], ["report_intelligence_documents.id"],
            name="fk_indicator_resolutions_primary_report_id_ri_documents", ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["related_report_id"], ["report_intelligence_documents.id"],
            name="fk_indicator_resolutions_related_report_id_ri_documents", ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_indicator_resolutions"),
        sa.UniqueConstraint("indicator_id", name="uq_indicator_resolutions_indicator_id"),
    )
    op.create_index("ix_indicator_resolutions_type", "indicator_resolutions", ["resolution_type"])


def downgrade() -> None:
    op.drop_index("ix_indicator_resolutions_type", table_name="indicator_resolutions")
    op.drop_table("indicator_resolutions")
