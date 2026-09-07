"""Historical Complaint Migration and Intelligence Mapping Engine — schema.

Adds the Indicator registry and Report Coverage link table, and a nullable
indicator_id on investigation_targets. Complaints and Complaint Targets
(investigation_targets) are reused unmodified — this migration only adds
the two new tables the architecture requires: Complaint -> Complaint
Target -> Indicator -> Report Coverage -> Report Intelligence Document.

Revision ID: 0019_indicator_registry
Revises: 0018_report_intel_dedup
Create Date: 2026-08-16 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019_indicator_registry"
down_revision: str | None = "0018_report_intel_dedup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "indicators",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("indicator_type", sa.String(length=20), nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=False),
        sa.Column("raw_examples", sa.Text(), nullable=True),
        sa.Column("coverage_status", sa.String(length=30), server_default="pending_mapping", nullable=False),
        sa.Column("primary_report_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_verification_status", sa.String(length=30), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "indicator_type IN ('website', 'telegram', 'android', 'ios', 'game_name')",
            name="indicators_type_valid",
        ),
        sa.CheckConstraint(
            "coverage_status IN ('new_investigation', 'reused', 'related_report_found', "
            "'needs_reverification', 'pending_mapping', 'linked')",
            name="indicators_coverage_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["primary_report_id"], ["report_intelligence_documents.id"],
            name="fk_indicators_primary_report_id_report_intelligence_documents",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_indicators"),
        sa.UniqueConstraint("indicator_type", "normalized_value", name="uq_indicators_type_normalized_value"),
    )
    op.create_index("ix_indicators_normalized_value", "indicators", ["normalized_value"])

    op.create_table(
        "report_coverage",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("indicator_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("report_document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relationship_type", sa.String(length=10), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("relationship_type IN ('primary', 'related')", name="report_coverage_relationship_valid"),
        sa.ForeignKeyConstraint(
            ["indicator_id"], ["indicators.id"], name="fk_report_coverage_indicator_id_indicators", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["report_document_id"], ["report_intelligence_documents.id"],
            name="fk_report_coverage_report_document_id_ri_documents",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_report_coverage"),
        sa.UniqueConstraint(
            "indicator_id", "report_document_id", "relationship_type",
            name="uq_report_coverage_indicator_document_relationship",
        ),
    )

    op.add_column("investigation_targets", sa.Column("indicator_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_investigation_targets_indicator_id_indicators",
        "investigation_targets", "indicators", ["indicator_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_investigation_targets_indicator_id_indicators", "investigation_targets", type_="foreignkey"
    )
    op.drop_column("investigation_targets", "indicator_id")
    op.drop_table("report_coverage")
    op.drop_index("ix_indicators_normalized_value", table_name="indicators")
    op.drop_table("indicators")