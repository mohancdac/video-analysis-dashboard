"""Add last_ingested_hash to report_links.

Separates two previously-conflated concepts: file_hash is the hash of
whatever is CURRENTLY downloaded; last_ingested_hash is the hash of
whatever was actually ingested into Report Intelligence last. When they
differ, the report has changed since ingestion and needs re-ingestion --
this is what makes Download and Ingest genuinely independent operations.

Revision ID: 0032_report_link_ingest_hash
Revises: 0031_ingestion_failed_status
Create Date: 2026-08-18 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_report_link_ingest_hash"
down_revision: str | None = "0031_ingestion_failed_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("report_links", sa.Column("last_ingested_hash", sa.String(length=64), nullable=True))
    # Backfill: for rows already fully ingested, the current file_hash IS
    # what was ingested -- never guessed for any other status.
    op.execute(
        "UPDATE report_links SET last_ingested_hash = file_hash "
        "WHERE download_status = 'ingested' AND file_hash IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("report_links", "last_ingested_hash")
