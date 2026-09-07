"""Extend report-intelligence storage into the full PDF search engine.

Revision ID: 0003_report_intelligence_engine
Revises: 0002_report_intelligence_prototype
Create Date: 2026-07-30 00:00:01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_report_intelligence_engine"
down_revision: str | None = "0002_report_intelligence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEARCH_VECTOR_EXPRESSION = (
    "setweight(to_tsvector('simple', coalesce(report_name, '')), 'A') || "
    "setweight(to_tsvector('simple', coalesce(file_name, '')), 'B') || "
    "setweight(to_tsvector('simple', coalesce(complaint_number, '')), 'B') || "
    "setweight(to_tsvector('simple', coalesce(platform, '')), 'B') || "
    "setweight(to_tsvector('simple', coalesce(extracted_text, '')), 'C')"
)


def upgrade() -> None:
    """Add file identity, filename-derived dates, PDF metadata, and page count columns."""

    op.drop_index(
        "ix_report_intelligence_documents_search_vector",
        table_name="report_intelligence_documents",
    )
    op.drop_column("report_intelligence_documents", "search_vector")

    op.add_column(
        "report_intelligence_documents",
        sa.Column("file_name", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "report_intelligence_documents",
        sa.Column("file_hash", sa.String(length=64), nullable=False, server_default=""),
    )
    op.add_column(
        "report_intelligence_documents",
        sa.Column("complaint_received_date", sa.Date(), nullable=True),
    )
    op.add_column(
        "report_intelligence_documents",
        sa.Column("report_submission_date", sa.Date(), nullable=True),
    )
    op.add_column(
        "report_intelligence_documents",
        sa.Column("page_count", sa.Integer(), nullable=True),
    )
    op.add_column(
        "report_intelligence_documents",
        sa.Column("pdf_metadata", postgresql.JSONB(), nullable=True),
    )
    op.alter_column("report_intelligence_documents", "file_name", server_default=None)
    op.alter_column("report_intelligence_documents", "file_hash", server_default=None)

    op.add_column(
        "report_intelligence_documents",
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed(_SEARCH_VECTOR_EXPRESSION, persisted=True),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_report_intelligence_documents_search_vector",
        "report_intelligence_documents",
        ["search_vector"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_report_intelligence_documents_file_hash",
        "report_intelligence_documents",
        ["file_hash"],
    )
    op.create_check_constraint(
        "report_intelligence_documents_file_name_not_blank",
        "report_intelligence_documents",
        "btrim(file_name) <> ''",
    )
    op.create_check_constraint(
        "report_intelligence_documents_file_hash_not_blank",
        "report_intelligence_documents",
        "btrim(file_hash) <> ''",
    )


def downgrade() -> None:
    """Revert the report-intelligence documents table to its prototype shape."""

    op.drop_constraint(
        "report_intelligence_documents_file_hash_not_blank",
        "report_intelligence_documents",
        type_="check",
    )
    op.drop_constraint(
        "report_intelligence_documents_file_name_not_blank",
        "report_intelligence_documents",
        type_="check",
    )
    op.drop_index(
        "ix_report_intelligence_documents_file_hash",
        table_name="report_intelligence_documents",
    )
    op.drop_index(
        "ix_report_intelligence_documents_search_vector",
        table_name="report_intelligence_documents",
    )
    op.drop_column("report_intelligence_documents", "search_vector")
    op.drop_column("report_intelligence_documents", "pdf_metadata")
    op.drop_column("report_intelligence_documents", "page_count")
    op.drop_column("report_intelligence_documents", "report_submission_date")
    op.drop_column("report_intelligence_documents", "complaint_received_date")
    op.drop_column("report_intelligence_documents", "file_hash")
    op.drop_column("report_intelligence_documents", "file_name")

    op.add_column(
        "report_intelligence_documents",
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
    )
    op.create_index(
        "ix_report_intelligence_documents_search_vector",
        "report_intelligence_documents",
        ["search_vector"],
        postgresql_using="gin",
    )
