"""Create report_intelligence_entities -- classified investigation indicators.

The Analysis layer ranked raw extracted strings, so the most repeated
"indicators" were drive.google.com (where reports are stored),
telegram.me (the link domain rather than the channel) and CDN hosts. This
table stores CLASSIFIED entities instead: a type, a role (target vs
infrastructure), an occurrence count and the report section each value
appeared under.

Deliberately a NEW table rather than more columns on
report_intelligence_iocs: that table backs full-text search and must keep
holding every string found in a PDF. Nothing here changes search, and no
existing parsed data is modified or deleted.

Revision ID: 0056_ri_entities
Revises: 0055_ioc_normalized_value
Create Date: 2026-09-16 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "0056_ri_entities"
down_revision: str | None = "0055_ioc_normalized_value"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "report_intelligence_entities",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column("document_id", PGUUID(as_uuid=True), nullable=False),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=False),
        sa.Column("normalized_value", sa.Text(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default="target"),
        sa.Column("occurrence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("source_section", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(
            ["document_id"], ["report_intelligence_documents.id"],
            name="fk_report_intelligence_entities_document_id", ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "document_id", "entity_type", "normalized_value",
            name="uq_report_intelligence_entities_doc_type_value",
        ),
    )
    op.create_index(
        "ix_report_intelligence_entities_document_id", "report_intelligence_entities", ["document_id"]
    )
    op.create_index(
        "ix_report_intelligence_entities_entity_type", "report_intelligence_entities", ["entity_type"]
    )
    # Serves every GROUP BY (entity_type, normalized_value) aggregation
    # and the entity-detail lookup.
    op.create_index(
        "ix_report_intelligence_entities_type_value",
        "report_intelligence_entities", ["entity_type", "normalized_value"],
    )
    # Serves "targets only" filtering, which every ranked view applies.
    op.create_index(
        "ix_report_intelligence_entities_role_type",
        "report_intelligence_entities", ["role", "entity_type"],
    )


def downgrade() -> None:
    op.drop_index("ix_report_intelligence_entities_role_type", table_name="report_intelligence_entities")
    op.drop_index("ix_report_intelligence_entities_type_value", table_name="report_intelligence_entities")
    op.drop_index("ix_report_intelligence_entities_entity_type", table_name="report_intelligence_entities")
    op.drop_index("ix_report_intelligence_entities_document_id", table_name="report_intelligence_entities")
    op.drop_table("report_intelligence_entities")
