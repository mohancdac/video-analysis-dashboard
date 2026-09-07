"""Report version/update: refresh-from-source and upload-corrected-report.

The authoritative report is the SERVER-stored PDF at its existing path.
Both operations here share one core replacement routine:

    download/receive new content -> temp file
    -> validate as a real PDF
    -> compute SHA-256
    -> compare with the CURRENT stored hash
    -> unchanged: update last_checked_at only, nothing else touched
    -> changed: atomically replace the server file, re-index via the
       EXISTING PdfIngestionService (force=True so the same file path is
       genuinely re-extracted, not skipped as "already indexed"),
       increment version, record version history

Never overwrites the live file before the new one is validated. If
anything fails partway, the existing working file and index are left
completely untouched -- never a half-updated state.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


@dataclass
class RefreshResult:
    status: str  # "unchanged" | "updated" | "failed" | "indexing_failed"
    old_version: int
    new_version: int
    old_hash: str
    new_hash: str | None = None
    error: str | None = None


def _sha256_of_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _validate_pdf(path: Path) -> bool:
    """A real, minimal validation: can this actually be opened as a PDF
    and does it have at least one page — catches a truncated/corrupt
    download before it ever touches the live file."""

    try:
        from pypdf import PdfReader

        reader = PdfReader(path)
        return len(reader.pages) > 0
    except Exception:  # noqa: BLE001 - any parse failure means "not a valid PDF"
        return False


def _replace_report_document(
    session: Session, document, new_content: bytes, *, change_source: str, changed_by_user_id: UUID | None,
) -> RefreshResult:
    """The shared core: validate, hash-compare, atomically replace,
    re-index, version, and record history. document is a
    ReportIntelligenceDocument row already loaded by the caller."""

    old_version = document.version
    old_hash = document.file_hash

    import datetime as dt

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(new_content)
        tmp_path = Path(tmp.name)

    try:
        if not _validate_pdf(tmp_path):
            return RefreshResult(
                status="failed", old_version=old_version, new_version=old_version, old_hash=old_hash,
                error="The downloaded/uploaded file is not a valid PDF — the existing report was left untouched.",
            )

        new_hash = _sha256_of_bytes(new_content)

        if new_hash == old_hash:
            document.last_checked_at = dt.datetime.now(dt.timezone.utc)
            session.flush()
            return RefreshResult(status="unchanged", old_version=old_version, new_version=old_version, old_hash=old_hash, new_hash=new_hash)

        real_path = Path(document.file_path)
        # Atomic replace: write alongside the real file first, then a
        # single filesystem rename — a failure here still leaves the
        # ORIGINAL file fully intact, never a partially-written one.
        staging_path = real_path.with_suffix(real_path.suffix + ".new")
        shutil.copyfile(tmp_path, staging_path)
        staging_path.replace(real_path)

        from app.modules.report_intelligence.services.pdf_ingestion_service import IngestionSummary, PdfIngestionService

        ingestion_service = PdfIngestionService(session)
        try:
            result_summary = ingestion_service._ingest_pdf(real_path, IngestionSummary(), force=True)
        except Exception as exc:  # noqa: BLE001
            logger.exception("report_refresh_reindex_failed", extra={"document_id": str(document.id)})
            return RefreshResult(
                status="indexing_failed", old_version=old_version, new_version=old_version, old_hash=old_hash,
                new_hash=new_hash, error=f"File replaced but re-indexing failed: {exc}",
            )

        if result_summary.failed or result_summary.empty_skipped or result_summary.encrypted_skipped or result_summary.decryption_failed:
            return RefreshResult(
                status="indexing_failed", old_version=old_version, new_version=old_version, old_hash=old_hash,
                new_hash=new_hash, error="File replaced but the new PDF could not be indexed — needs review.",
            )

        from app.models.report_intelligence_document import ReportIntelligenceDocument
        from app.models.report_version_history import ReportVersionHistory

        # Re-fetch: upsert_document (inside _ingest_pdf) wrote the new
        # extracted content/hash to this same row via ON CONFLICT DO
        # UPDATE — refresh our in-memory copy of it.
        session.refresh(document)

        new_version = old_version + 1
        document.version = new_version
        document.updated_by_user_id = changed_by_user_id
        document.last_checked_at = dt.datetime.now(dt.timezone.utc)

        session.add(
            ReportVersionHistory(
                report_document_id=document.id, version=new_version, file_hash=new_hash,
                file_size=len(new_content), changed_by_user_id=changed_by_user_id, change_source=change_source,
            )
        )
        session.commit()

        return RefreshResult(status="updated", old_version=old_version, new_version=new_version, old_hash=old_hash, new_hash=new_hash)
    finally:
        tmp_path.unlink(missing_ok=True)


def refresh_report_from_source(session: Session, report_document_id: UUID, *, changed_by_user_id: UUID | None) -> RefreshResult:
    """Re-download from the report's own stored source_url and compare."""

    from app.models.report_intelligence_document import ReportIntelligenceDocument

    document = session.get(ReportIntelligenceDocument, report_document_id)
    if document is None:
        return RefreshResult(status="failed", old_version=0, new_version=0, old_hash="", error="Report not found.")
    if not document.source_url:
        return RefreshResult(
            status="failed", old_version=document.version, new_version=document.version, old_hash=document.file_hash,
            error="This report has no known source URL — it can't be refreshed automatically. Use Upload Corrected Report instead.",
        )

    from app.modules.complaints.daily_report_service import _download_bytes, resolve_download_url

    download_url, _method = resolve_download_url(document.source_url)
    if download_url is None:
        return RefreshResult(
            status="failed", old_version=document.version, new_version=document.version, old_hash=document.file_hash,
            error=f"Unsupported source URL format: {document.source_url}",
        )

    try:
        content, _suggested_name = _download_bytes(download_url)
    except Exception as exc:  # noqa: BLE001
        return RefreshResult(
            status="failed", old_version=document.version, new_version=document.version, old_hash=document.file_hash,
            error=f"Download failed: {exc}",
        )

    return _replace_report_document(
        session, document, content, change_source="refresh_from_source", changed_by_user_id=changed_by_user_id,
    )


def upload_corrected_report(session: Session, report_document_id: UUID, file_bytes: bytes, *, changed_by_user_id: UUID | None) -> RefreshResult:
    """Admin/authorized user uploads a locally-corrected PDF directly."""

    from app.models.report_intelligence_document import ReportIntelligenceDocument

    document = session.get(ReportIntelligenceDocument, report_document_id)
    if document is None:
        return RefreshResult(status="failed", old_version=0, new_version=0, old_hash="", error="Report not found.")

    return _replace_report_document(
        session, document, file_bytes, change_source="upload_corrected", changed_by_user_id=changed_by_user_id,
    )


def get_version_history(session: Session, report_document_id: UUID) -> list[dict]:
    from app.models.report_version_history import ReportVersionHistory

    rows = session.scalars(
        select(ReportVersionHistory)
        .where(ReportVersionHistory.report_document_id == report_document_id)
        .order_by(ReportVersionHistory.version.asc())
    ).all()
    return [
        {
            "version": r.version, "file_hash": r.file_hash, "file_size": r.file_size,
            "change_source": r.change_source, "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
