"""Report Intelligence Phase 1: content-based duplicate detection.

Adds text_hash (SHA-256 of normalized extracted text), is_duplicate, and
duplicate_of_document_id to report_intelligence_documents, then:
  1. Backfills text_hash for every already-indexed document from its
     already-stored extracted_text (no PDF re-reading required).
  2. Retroactively marks any pre-existing duplicate pairs (same text_hash +
     page_count) found among the ~200 already-indexed documents, keeping
     the earliest-created row of each group as canonical.

Does not touch Complaint Management, Complaint Intelligence, RBAC, or the
public search API contract.

Revision ID: 0018_report_intel_dedup
Revises: 0017_drop_na_reason_check
Create Date: 2026-08-15 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018_report_intel_dedup"
down_revision: str | None = "0017_drop_na_reason_check"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("report_intelligence_documents", sa.Column("text_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "report_intelligence_documents",
        sa.Column("is_duplicate", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "report_intelligence_documents",
        sa.Column("duplicate_of_document_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_report_intelligence_documents_duplicate_of_document_id",
        "report_intelligence_documents", "report_intelligence_documents",
        ["duplicate_of_document_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_report_intelligence_documents_text_hash_canonical",
        "report_intelligence_documents", ["text_hash", "page_count"],
        postgresql_where=sa.text("is_duplicate = false"),
    )

    _backfill_and_dedupe_existing_documents()


def _backfill_and_dedupe_existing_documents() -> None:
    """Data migration: compute text_hash for existing rows from their already-
    stored extracted_text, then retroactively mark content-duplicates among
    them — reuses the exact same normalization logic ingestion uses going
    forward, so behavior is identical for old and new data."""

    from app.modules.report_intelligence.services.duplicate_detection_service import compute_text_hash

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, extracted_text, page_count, created_at "
            "FROM report_intelligence_documents ORDER BY created_at ASC"
        )
    ).fetchall()

    canonical_by_key: dict[tuple[str, object], str] = {}
    for row in rows:
        document_id, extracted_text, page_count, _created_at = row
        text_hash = compute_text_hash(extracted_text or "")
        key = (text_hash, page_count)

        canonical_id = canonical_by_key.get(key)
        if canonical_id is None:
            # First document with this content -> it becomes canonical.
            canonical_by_key[key] = str(document_id)
            bind.execute(
                sa.text(
                    "UPDATE report_intelligence_documents "
                    "SET text_hash = :text_hash, is_duplicate = false, duplicate_of_document_id = NULL "
                    "WHERE id = :id"
                ),
                {"text_hash": text_hash, "id": document_id},
            )
        else:
            bind.execute(
                sa.text(
                    "UPDATE report_intelligence_documents "
                    "SET text_hash = :text_hash, is_duplicate = true, duplicate_of_document_id = :canonical_id "
                    "WHERE id = :id"
                ),
                {"text_hash": text_hash, "canonical_id": canonical_id, "id": document_id},
            )


def downgrade() -> None:
    op.drop_index("ix_report_intelligence_documents_text_hash_canonical", table_name="report_intelligence_documents")
    op.drop_constraint(
        "fk_report_intelligence_documents_duplicate_of_document_id",
        "report_intelligence_documents", type_="foreignkey",
    )
    op.drop_column("report_intelligence_documents", "duplicate_of_document_id")
    op.drop_column("report_intelligence_documents", "is_duplicate")
    op.drop_column("report_intelligence_documents", "text_hash")
