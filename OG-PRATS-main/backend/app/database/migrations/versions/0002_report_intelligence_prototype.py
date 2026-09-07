"""Create report-intelligence PDF search prototype storage.

Revision ID: 0002_report_intelligence_prototype
Revises: 0001_database_foundation
Create Date: 2026-07-30 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_report_intelligence"
down_revision: str | None = "0001_database_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the prototype document table and its PostgreSQL FTS index."""

    op.create_table(
        "report_intelligence_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("report_name", sa.Text(), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("platform", sa.String(length=200), nullable=False),
        sa.Column("complaint_number", sa.String(length=100), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=False),
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed(
                "setweight(to_tsvector('simple', coalesce(report_name, '')), 'A') || "
                "setweight(to_tsvector('simple', coalesce(complaint_number, '')), 'B') || "
                "setweight(to_tsvector('simple', coalesce(platform, '')), 'B') || "
                "setweight(to_tsvector('simple', coalesce(extracted_text, '')), 'C')",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("btrim(report_name) <> ''", name="report_intelligence_documents_name_not_blank"),
        sa.CheckConstraint("btrim(file_path) <> ''", name="report_intelligence_documents_path_not_blank"),
        sa.CheckConstraint("btrim(platform) <> ''", name="report_intelligence_documents_platform_not_blank"),
        sa.PrimaryKeyConstraint("id", name="pk_report_intelligence_documents"),
        sa.UniqueConstraint("file_path", name="uq_report_intelligence_documents_file_path"),
    )
    op.create_index(
        "ix_report_intelligence_documents_search_vector",
        "report_intelligence_documents",
        ["search_vector"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_report_intelligence_documents_complaint_number",
        "report_intelligence_documents",
        ["complaint_number"],
    )
    op.create_index("ix_report_intelligence_documents_platform", "report_intelligence_documents", ["platform"])


def downgrade() -> None:
    """Remove the standalone report-intelligence prototype storage."""

    op.drop_table("report_intelligence_documents")
