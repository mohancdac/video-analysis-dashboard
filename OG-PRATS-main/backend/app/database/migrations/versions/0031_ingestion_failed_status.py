"""Add 'ingestion_failed' as a distinct report_links.download_status value.

Previously both a download failure and an ingestion failure shared the
same 'failed' status, so a retry ('Download All Reports' clicked again)
had no way to tell "the file never downloaded" from "the file downloaded
fine but parsing failed" -- it always re-downloaded from Google Docs.

Revision ID: 0031_ingestion_failed_status
Revises: 0030_target_in_progress
Create Date: 2026-08-18 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0031_ingestion_failed_status"
down_revision: str | None = "0030_target_in_progress"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("report_links_download_status_valid", "report_links", type_="check")
    op.create_check_constraint(
        "report_links_download_status_valid", "report_links",
        "download_status IN ('submitted', 'download_pending', 'downloading', 'downloaded', "
        "'ingestion_pending', 'ingesting', 'ingested', 'failed', 'ingestion_failed', 'needs_manual_review')",
    )


def downgrade() -> None:
    op.execute("UPDATE report_links SET download_status = 'failed' WHERE download_status = 'ingestion_failed'")
    op.drop_constraint("report_links_download_status_valid", "report_links", type_="check")
    op.create_check_constraint(
        "report_links_download_status_valid", "report_links",
        "download_status IN ('submitted', 'download_pending', 'downloading', 'downloaded', "
        "'ingestion_pending', 'ingesting', 'ingested', 'failed', 'needs_manual_review')",
    )
