"""Add report version tracking + version history.

Extends the existing report_intelligence_documents row in place -- the
same row keeps the same id across every refresh/correction (via the
existing upsert-by-file_path mechanism), so search never shows stale
duplicate versions. This migration only adds the metadata needed to know
WHICH version is current and to keep a lightweight audit trail.

Revision ID: 0029_report_versioning
Revises: 0028_complaint_duplicate_of
Create Date: 2026-08-17 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0029_report_versioning"
down_revision: str | None = "0028_complaint_duplicate_of"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "report_intelligence_documents",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("report_intelligence_documents", sa.Column("source_url", sa.Text(), nullable=True))
    op.add_column(
        "report_intelligence_documents", sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "report_intelligence_documents",
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_ri_documents_updated_by_user_id", "report_intelligence_documents",
        "users", ["updated_by_user_id"], ["id"], ondelete="SET NULL",
    )

    op.create_table(
        "report_version_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "report_document_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_intelligence_documents.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("file_hash", sa.String(length=64), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=True),
        sa.Column("changed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("change_source", sa.String(length=30), nullable=False, comment="'initial' | 'refresh_from_source' | 'upload_corrected'"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_report_version_history_document_id", "report_version_history", ["report_document_id"])


def downgrade() -> None:
    op.drop_index("ix_report_version_history_document_id", table_name="report_version_history")
    op.drop_table("report_version_history")
    op.drop_constraint("fk_ri_documents_updated_by_user_id", "report_intelligence_documents", type_="foreignkey")
    op.drop_column("report_intelligence_documents", "updated_by_user_id")
    op.drop_column("report_intelligence_documents", "last_checked_at")
    op.drop_column("report_intelligence_documents", "source_url")
    op.drop_column("report_intelligence_documents", "version")
