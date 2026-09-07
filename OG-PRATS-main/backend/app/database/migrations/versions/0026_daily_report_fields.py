"""Daily Report Collection & Ingestion: extend report_links with
download/ingestion state.

Reuses the existing analyst submission record (ReportLink) rather than
creating a parallel table -- per the task's own explicit instruction to
only create a new table if absolutely necessary.

Revision ID: 0026_daily_report_fields
Revises: 0025_complaint_not_available
Create Date: 2026-08-13 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0026_daily_report_fields"
down_revision: str | None = "0025_complaint_not_available"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "report_links",
        sa.Column("download_status", sa.String(length=30), server_default="submitted", nullable=False),
    )
    op.add_column("report_links", sa.Column("local_file_path", sa.Text(), nullable=True))
    op.add_column("report_links", sa.Column("file_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "report_links",
        sa.Column("report_document_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column("report_links", sa.Column("downloaded_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("report_links", sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("report_links", sa.Column("error_message", sa.Text(), nullable=True))

    op.create_check_constraint(
        "report_links_download_status_valid",
        "report_links",
        "download_status IN ('submitted', 'download_pending', 'downloading', 'downloaded', "
        "'ingestion_pending', 'ingesting', 'ingested', 'failed', 'needs_manual_review')",
    )
    op.create_foreign_key(
        "fk_report_links_report_document_id", "report_links", "report_intelligence_documents",
        ["report_document_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_report_links_report_document_id", "report_links", type_="foreignkey")
    op.drop_constraint("report_links_download_status_valid", "report_links", type_="check")
    op.drop_column("report_links", "error_message")
    op.drop_column("report_links", "ingested_at")
    op.drop_column("report_links", "downloaded_at")
    op.drop_column("report_links", "report_document_id")
    op.drop_column("report_links", "file_hash")
    op.drop_column("report_links", "local_file_path")
    op.drop_column("report_links", "download_status")
