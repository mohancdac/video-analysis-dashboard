"""Add IOC artifact storage linked to report-intelligence documents.

Revision ID: 0004_report_intelligence_iocs
Revises: 0003_report_intelligence_engine
Create Date: 2026-07-31 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_report_intelligence_iocs"
down_revision: str | None = "0003_report_intelligence_engine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the report_intelligence_iocs table with its FK, uniqueness, and indexes."""

    op.create_table(
        "report_intelligence_iocs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("ioc_type", sa.String(length=32), nullable=False),
        sa.Column("ioc_value", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["report_intelligence_documents.id"],
            name="fk_report_intelligence_iocs_document_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "document_id",
            "ioc_type",
            "ioc_value",
            name="uq_report_intelligence_iocs_document_type_value",
        ),
    )
    op.create_index(
        "ix_report_intelligence_iocs_document_id",
        "report_intelligence_iocs",
        ["document_id"],
    )
    op.create_index(
        "ix_report_intelligence_iocs_ioc_type",
        "report_intelligence_iocs",
        ["ioc_type"],
    )


def downgrade() -> None:
    """Drop the report_intelligence_iocs table and its indexes."""

    op.drop_index("ix_report_intelligence_iocs_ioc_type", table_name="report_intelligence_iocs")
    op.drop_index("ix_report_intelligence_iocs_document_id", table_name="report_intelligence_iocs")
    op.drop_table("report_intelligence_iocs")
