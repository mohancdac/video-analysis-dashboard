"""Daily Report Collection & Ingestion.

Integration layer only: Complaint Tracking -> this service -> the EXISTING
Report Intelligence ingestion pipeline. No PDF parser, indexer, or search
engine is duplicated here.

Pipeline per submission:
    ReportLink.google_doc_url
        -> resolved to an actual export/download URL
        -> downloaded
        -> saved under the existing Report Intelligence storage root,
           in Year/Month/Day folders
        -> hashed (reusing the same sha256 identity Report Intelligence
           already uses for its own duplicate detection)
        -> handed to PdfIngestionService._ingest_pdf -- the exact same
           entry point retry_failed_reports.py already reuses
        -> the resulting ReportIntelligenceDocument is referenced from
           the ReportLink AND materialized as a WorkItemReport, so the
           Work Item's "Report: Yes" and Open Report both work through
           the existing, unmodified machinery
        -> Work Item status + parent Complaint status recalculated via
           the existing resolution functions
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import re
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

_GOOGLE_DOC_ID_RE = re.compile(r"docs\.google\.com/document/d/([a-zA-Z0-9_-]+)")
_GOOGLE_DRIVE_FILE_ID_RE = re.compile(r"drive\.google\.com/file/d/([a-zA-Z0-9_-]+)")
_GOOGLE_DRIVE_OPEN_ID_RE = re.compile(r"drive\.google\.com/open\?id=([a-zA-Z0-9_-]+)")

_ILLEGAL_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

DOWNLOAD_STATUS_SUBMITTED = "submitted"
DOWNLOAD_STATUS_DOWNLOADING = "downloading"
DOWNLOAD_STATUS_DOWNLOADED = "downloaded"
DOWNLOAD_STATUS_INGESTING = "ingesting"
DOWNLOAD_STATUS_INGESTED = "ingested"
DOWNLOAD_STATUS_FAILED = "failed"
DOWNLOAD_STATUS_INGESTION_FAILED = "ingestion_failed"
DOWNLOAD_STATUS_NEEDS_MANUAL_REVIEW = "needs_manual_review"


def resolve_download_url(google_doc_url: str) -> tuple[str | None, str]:
    """Returns (actual download URL or None, a short method label). None
    means the URL format isn't one we know how to fetch a real PDF from --
    that's reported to the Admin rather than pretending it worked."""

    match = _GOOGLE_DOC_ID_RE.search(google_doc_url)
    if match:
        return f"https://docs.google.com/document/d/{match.group(1)}/export?format=pdf", "google_docs_export"

    match = _GOOGLE_DRIVE_FILE_ID_RE.search(google_doc_url) or _GOOGLE_DRIVE_OPEN_ID_RE.search(google_doc_url)
    if match:
        return f"https://drive.google.com/uc?export=download&id={match.group(1)}", "google_drive_download"

    if google_doc_url.lower().split("?")[0].endswith(".pdf"):
        return google_doc_url, "direct_pdf"

    return None, "unsupported"


def sanitize_filename(name: str) -> str:
    """Strip characters illegal in Windows filenames -- this server may be
    Windows (confirmed by the paths seen throughout this deployment)."""

    cleaned = _ILLEGAL_FILENAME_CHARS_RE.sub("_", name).strip().strip(".")
    return (cleaned or "report")[:200]


def build_deterministic_filename(complaint_number: str, target_name: str, platform: str, submission_date: dt.date) -> str:
    parts = [complaint_number, platform, target_name, submission_date.isoformat()]
    return sanitize_filename("_".join(p for p in parts if p)) + ".pdf"


def build_storage_path(source_dir: Path, submission_date: dt.date, filename: str) -> Path:
    """<root>/<Month YYYY>/<DD Month YYYY>/<file> — directly under the
    existing Report Intelligence storage root, no extra subfolder. Uses
    the report SUBMISSION date, not the date it happens to be
    downloaded/processed on. Never overwrites: an existing filename gets
    a '(1)', '(2)', ... suffix instead, matching the convention already
    implied by the task's own example."""

    month_folder = f"{submission_date.strftime('%B')} {submission_date.year}"
    day_folder = f"{submission_date.day:02d} {submission_date.strftime('%B')} {submission_date.year}"
    folder = source_dir / month_folder / day_folder
    folder.mkdir(parents=True, exist_ok=True)

    path = folder / filename
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    n = 1
    while True:
        candidate = folder / f"{stem} ({n}){suffix}"
        if not candidate.exists():
            return candidate
        n += 1


def _download_bytes(url: str, timeout: int = 60) -> tuple[bytes, str | None]:
    import requests

    response = requests.get(url, timeout=timeout, allow_redirects=True)
    response.raise_for_status()
    content_type = response.headers.get("content-type", "").lower()
    if "text/html" in content_type:
        raise PermissionError(
            "Download returned an HTML page instead of a PDF -- the document likely requires authentication "
            "the application does not have (it may not be shared as 'Anyone with the link')."
        )

    # Google's export endpoint (and most real file servers) send the
    # document's actual title in Content-Disposition -- the real name, not
    # a guess derived from the URL. None if absent -- caller falls back to
    # the existing deterministic naming as a safe default.
    suggested_name = None
    disposition = response.headers.get("content-disposition", "")
    match = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";\n]+)"?', disposition)
    if match:
        suggested_name = match.group(1).strip()

    return response.content, suggested_name


def list_daily_assignments(session: Session, assignment_date: dt.date) -> list[dict]:
    """Every Work Item whose actual assignment date is this date — shown
    regardless of report/status, per §9. Uses assigned_at (a real
    timestamp column), never complaint creation date and never report
    submission date — those are deliberately different concepts (§12)."""

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget
    from app.models.report_link import ReportLink
    from app.models.user import User

    range_start = dt.datetime.combine(assignment_date, dt.time.min, tzinfo=dt.timezone.utc)
    range_end = dt.datetime.combine(assignment_date, dt.time.max, tzinfo=dt.timezone.utc)

    rows = session.execute(
        select(InvestigationTarget, Complaint, User)
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .outerjoin(User, User.id == InvestigationTarget.assigned_to_user_id)
        .where(
            InvestigationTarget.assigned_at.is_not(None),
            InvestigationTarget.assigned_at >= range_start,
            InvestigationTarget.assigned_at <= range_end,
            InvestigationTarget.deleted_at.is_(None),
        )
        .order_by(InvestigationTarget.assigned_at.asc())
    ).all()

    target_ids = [target.id for target, _, _ in rows]
    report_link_by_target: dict = {}
    if target_ids:
        for link in session.scalars(select(ReportLink).where(ReportLink.investigation_target_id.in_(target_ids))).all():
            report_link_by_target[link.investigation_target_id] = link

    results = []
    for target, complaint, user in rows:
        link = report_link_by_target.get(target.id)
        results.append(
            {
                "target_id": str(target.id),
                "complaint_number": complaint.complaint_number,
                "platform": target.platform,
                "target_name": target.target_name,
                "assigned_analyst": (user.full_name or user.username) if user else "Unassigned",
                "assigned_at": target.assigned_at.isoformat() if target.assigned_at else None,
                "status": target.status,
                "report_submitted": link is not None,
                "report_name": link.google_doc_url if link else None,
                "report_submission_time": link.created_at.isoformat() if link and link.created_at else None,
                "investigation_classification": target.investigation_classification,
                "duplicate_of_complaint_number": None,  # filled by caller if needed (avoids an extra join here)
                "remarks": target.remarks,
                "not_available_reason": target.not_available_reason,
                "report_remarks": link.remarks if link else None,
            }
        )
    return results


def list_submissions_for_date(session: Session, submission_date: dt.date) -> list[dict]:
    """Everything the Admin Daily Reports page needs, in one query set --
    read-only, no side effects.

    Falls back to created_at's date when submission_date is NULL --
    reports submitted before submission_date was reliably populated
    (a real bug: the frontend never sent it, so it stayed NULL forever)
    would otherwise never appear under any date at all. This is a query-
    level fallback, not a data migration -- existing NULL rows are left
    exactly as they are; only how they're matched against a requested
    date changes."""

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget
    from app.models.report_link import ReportLink

    effective_date = func.coalesce(ReportLink.submission_date, func.date(ReportLink.created_at))

    rows = session.execute(
        select(ReportLink, InvestigationTarget, Complaint)
        .join(InvestigationTarget, InvestigationTarget.id == ReportLink.investigation_target_id)
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .where(effective_date == submission_date, ReportLink.co_submitted_with_report_link_id.is_(None))
        .order_by(ReportLink.created_at.asc())
    ).all()

    # Work Items linked to the SAME report via "Link Existing Report"
    # (WorkItemReport, no ReportLink of their own) never appear as their
    # own row here -- they have nothing of their own to download or
    # ingest -- but the report itself is still linked to more than just
    # the Work Item that submitted it, so each row is enriched with who
    # else shares its report_document_id. One batched query, not N+1.
    from app.models.work_item_report import WorkItemReport

    document_ids = {link.report_document_id for link, _t, _c in rows if link.report_document_id is not None}
    linked_by_document: dict[UUID, list[dict]] = {}
    if document_ids:
        linked_rows = session.execute(
            select(WorkItemReport.report_document_id, InvestigationTarget.id, InvestigationTarget.target_name, Complaint.complaint_number)
            .join(InvestigationTarget, InvestigationTarget.id == WorkItemReport.investigation_target_id)
            .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
            .where(WorkItemReport.report_document_id.in_(document_ids))
        ).all()
        for document_id, target_id, target_name, complaint_number in linked_rows:
            linked_by_document.setdefault(document_id, []).append(
                {"target_id": str(target_id), "target_name": target_name, "complaint_number": complaint_number}
            )

    # "Link Work Items" siblings, chosen at submit time via THIS row's own
    # report_link.id -- distinct from the WorkItemReport lookup above
    # because these exist even before ingestion (no report_document_id
    # yet). Keyed by the primary's report_link.id, not its
    # report_document_id, for exactly that reason.
    primary_link_ids = [link.id for link, _t, _c in rows]
    co_submitted_by_primary_link_id: dict[UUID, list[dict]] = {}
    if primary_link_ids:
        co_submitted_rows = session.execute(
            select(ReportLink.co_submitted_with_report_link_id, InvestigationTarget.id, InvestigationTarget.target_name, Complaint.complaint_number)
            .join(InvestigationTarget, InvestigationTarget.id == ReportLink.investigation_target_id)
            .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
            .where(ReportLink.co_submitted_with_report_link_id.in_(primary_link_ids))
        ).all()
        for primary_link_id, target_id, target_name, complaint_number in co_submitted_rows:
            co_submitted_by_primary_link_id.setdefault(primary_link_id, []).append(
                {"target_id": str(target_id), "target_name": target_name, "complaint_number": complaint_number}
            )

    result = []
    for link, target, complaint in rows:
        # Deduplicated union of both sources: WorkItemReport-linked (only
        # exists post-ingestion) and co-submitted via "Link Work Items"
        # (exists from the moment of submission, before any ingestion).
        # The same Work Item could in principle appear via both once
        # ingested -- a set on target_id keeps it listed once.
        via_document = linked_by_document.get(link.report_document_id, []) if link.report_document_id else []
        via_co_submission = co_submitted_by_primary_link_id.get(link.id, [])
        seen_ids: set[str] = set()
        linked_work_items = []
        for item in [*via_co_submission, *via_document]:
            if item["target_id"] == str(target.id) or item["target_id"] in seen_ids:
                continue
            seen_ids.add(item["target_id"])
            linked_work_items.append(item)

        result.append({
            "report_link_id": str(link.id),
            "time": link.created_at.isoformat() if link.created_at else None,
            "analyst": link.analyst_name,
            "complaint_id": str(complaint.id),
            "complaint_number": complaint.complaint_number,
            "platform": target.platform,
            "target_name": target.target_name,
            "target_url": target.target_url,
            "work_item_id": str(target.id),
            "google_doc_url": link.google_doc_url,
            "download_status": link.download_status,
            "report_document_id": str(link.report_document_id) if link.report_document_id else None,
            "local_file_path": link.local_file_path,
            "needs_ingestion": bool(link.local_file_path) and link.file_hash != link.last_ingested_hash,
            "error_message": link.error_message,
            "linked_work_items": linked_work_items,
            # Every row from this loop is an ANALYST-SUBMITTED report (a
            # ReportLink -- a Google Doc the analyst pasted). Scraper
            # reports are appended separately below with their own
            # source, so the two are never conflated (protocol
            # sections 9 and 10).
            "report_source": "analyst_submission",
        })

    result.extend(_external_report_rows_for_date(session, submission_date))
    return result


_EXTERNAL_SERVICE_SOURCES = {
    "telegram_scraper": "telegram_scraper",
    "web_scraper": "web_scraper",
    "web_investigator": "web_investigator",
}


def _external_report_rows_for_date(session: Session, submission_date: dt.date) -> list[dict]:
    """Automatically-generated reports returned by the external services,
    shaped to slot into the same Daily Reports listing as analyst
    submissions -- but explicitly marked with their own report_source so
    the UI can tell them apart rather than treating a scraper DOCX as a
    manually submitted Google Doc.

    Only COMPLETED jobs that actually produced a stored file appear here:
    a still-processing or failed target has no report to list. Keyed off
    completed_at (when the report actually arrived), which is the
    equivalent of a submission's own date for these.
    """

    from app.models.complaint import Complaint
    from app.models.external_processing_job import ExternalProcessingJob
    from app.models.investigation_target import InvestigationTarget

    rows = session.execute(
        select(ExternalProcessingJob, InvestigationTarget, Complaint)
        .join(InvestigationTarget, InvestigationTarget.id == ExternalProcessingJob.investigation_target_id)
        .join(Complaint, Complaint.id == ExternalProcessingJob.complaint_id)
        .where(
            ExternalProcessingJob.status == "completed",
            ExternalProcessingJob.report_file_path.is_not(None),
            func.date(ExternalProcessingJob.completed_at) == submission_date,
        )
        .order_by(ExternalProcessingJob.completed_at.asc())
    ).all()

    return [
        {
            # Namespaced so an external job's id can never collide with a
            # ReportLink id in the same list, and so the frontend can tell
            # which download route a row belongs to.
            "report_link_id": None,
            "external_job_id": str(job.id),
            "report_source": _EXTERNAL_SERVICE_SOURCES.get(job.service, job.service),
            "time": job.completed_at.isoformat() if job.completed_at else None,
            "analyst": None,  # nobody submitted it -- a service generated it
            "complaint_id": str(complaint.id),
            "complaint_number": complaint.complaint_number,
            "platform": target.platform,
            "target_name": target.target_name,
            "target_url": target.target_url,
            "work_item_id": str(target.id),
            "google_doc_url": None,
            "download_status": "ingested",
            "report_document_id": None,
            "local_file_path": job.report_file_path,
            "needs_ingestion": False,
            "error_message": job.error_message,
            "linked_work_items": [],
            "report_file_name": job.report_file_name,
        }
        for job, target, complaint in rows
    ]


def download_report_only(session: Session, report_link_id: UUID) -> dict:
    """Download + password-protect ONLY -- never triggers ingestion. This
    is the actual fix for repeated downloads creating duplicate files: if
    link.local_file_path is already recorded from a previous download,
    that EXACT path is reused/replaced, never a freshly-generated one.
    Only the very first download for a given ReportLink computes a new
    filename; every subsequent download replaces that same file.

    Downloads to a temporary file first, validates it, password-protects
    it, then atomically replaces the real path -- a failure here never
    destroys a previously valid file.
    """

    from app.models.report_link import ReportLink
    from app.models.investigation_target import InvestigationTarget
    from app.models.complaint import Complaint

    link = session.get(ReportLink, report_link_id)
    if link is None:
        return {"status": "failed", "error": "Report submission not found."}

    from app.core.config import get_settings

    settings = get_settings()
    source_dir = settings.report_intelligence_source_dir
    if not source_dir:
        link.download_status = DOWNLOAD_STATUS_FAILED
        link.error_message = "Report storage directory (CMS_REPORT_INTELLIGENCE_SOURCE_DIR) is not configured."
        return {"status": "failed", "error": link.error_message}

    target = session.get(InvestigationTarget, link.investigation_target_id)
    if target is None:
        link.download_status = DOWNLOAD_STATUS_FAILED
        link.error_message = "The Work Item this report was submitted for no longer exists."
        return {"status": "failed", "error": link.error_message}
    complaint = session.get(Complaint, target.complaint_id)

    download_url, method = resolve_download_url(link.google_doc_url)
    if download_url is None:
        link.download_status = DOWNLOAD_STATUS_NEEDS_MANUAL_REVIEW
        link.error_message = f"Unsupported document URL format -- cannot determine how to download: {link.google_doc_url}"
        return {"status": "needs_manual_review", "error": link.error_message}

    # If another ReportLink already downloaded this EXACT SAME report (same
    # google_doc_url -- the "link one report to multiple Work Items"
    # workflow), reuse that file directly rather than fetching and
    # password-protecting the same content again. The suggested filename
    # comes from the shared Google Doc's own title (not the Work Item's
    # name), so it -- and the password derived from it -- would be
    # identical anyway; there is nothing genuinely different to produce.
    siblings = session.scalars(
        select(ReportLink).where(
            ReportLink.google_doc_url == link.google_doc_url,
            ReportLink.id != link.id,
            ReportLink.local_file_path.is_not(None),
        )
    ).all()
    sibling = next(
        (s for s in siblings if s.local_file_path and Path(s.local_file_path).exists()), None,
    )
    if sibling is not None:
        link.local_file_path = sibling.local_file_path
        link.file_hash = sibling.file_hash
        link.download_status = DOWNLOAD_STATUS_INGESTED if link.report_document_id else DOWNLOAD_STATUS_DOWNLOADED
        link.downloaded_at = dt.datetime.now(dt.timezone.utc)
        link.error_message = None
        session.flush()
        return {"status": "already_current", "local_file_path": link.local_file_path, "reused_from_shared_report": True}

    link.download_status = DOWNLOAD_STATUS_DOWNLOADING
    session.flush()

    try:
        content, suggested_name = _download_bytes(download_url)
    except PermissionError as exc:
        link.download_status = DOWNLOAD_STATUS_NEEDS_MANUAL_REVIEW
        link.error_message = f"Authentication required: {exc}"
        return {"status": "needs_manual_review", "error": link.error_message}
    except Exception as exc:  # noqa: BLE001 - genuinely any download failure must be captured, not raised
        link.download_status = DOWNLOAD_STATUS_FAILED
        link.error_message = f"Download failed: {exc}"
        return {"status": "failed", "error": link.error_message}

    new_hash = hashlib.sha256(content).hexdigest()

    if link.local_file_path and link.file_hash == new_hash and Path(link.local_file_path).exists():
        # Same content already downloaded and present on disk -- nothing to do.
        # Restore whatever the correct settled state actually is (ingested
        # if it already was, downloaded otherwise) rather than leaving the
        # transient 'downloading' status that was flushed at the top of
        # this function before this check ran.
        link.download_status = DOWNLOAD_STATUS_INGESTED if link.report_document_id else DOWNLOAD_STATUS_DOWNLOADED
        link.error_message = None
        session.flush()
        return {"status": "already_current", "local_file_path": link.local_file_path}

    # Reuse the EXISTING path if one is already recorded for this link --
    # this is the actual fix: without this check, every download computed
    # a brand new filename/path, creating a duplicate file each time.
    if link.local_file_path:
        file_path = Path(link.local_file_path)
    else:
        submission_date = link.submission_date or dt.date.today()
        if suggested_name:
            stem = re.sub(r"\.(?:pdf|docx?|gdoc)\b", "", suggested_name, flags=re.IGNORECASE)
            filename = sanitize_filename(stem) + ".pdf"
        else:
            filename = build_deterministic_filename(
                complaint.complaint_number if complaint else "unknown", target.target_name, target.platform, submission_date,
            )
        file_path = build_storage_path(Path(source_dir), submission_date, filename)

    # Temp file first, validated, THEN atomically replace the real path --
    # a failed/corrupt download must never destroy a previously valid file.
    tmp_path = file_path.with_suffix(file_path.suffix + ".tmp")
    tmp_path.write_bytes(content)
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            PdfReader(tmp_path)  # a basic structural validity check
        except (PdfReadError, Exception) as exc:  # noqa: BLE001
            link.download_status = DOWNLOAD_STATUS_FAILED
            link.error_message = f"Downloaded file is not a valid PDF: {exc}"
            return {"status": "failed", "error": link.error_message}

        tmp_path.replace(file_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    password_used: str | None = None
    workbook_path_setting = getattr(settings, "report_intelligence_password_workbook", None)
    if workbook_path_setting:
        from app.modules.report_intelligence.services.report_password_protection import (
            extract_brand_from_filename,
            extract_generation_date_from_filename,
            generate_pdf_password,
            lookup_existing_password,
            protect_pdf_with_password,
        )

        lookup = lookup_existing_password(Path(workbook_path_setting), file_path.name)
        if lookup.found and lookup.password:
            candidate_password = lookup.password
        else:
            generation_date = extract_generation_date_from_filename(file_path.name) or dt.date.today()
            brand = extract_brand_from_filename(file_path.name) or target.target_name
            candidate_password = generate_pdf_password(brand, generation_date)

        protected = protect_pdf_with_password(file_path, candidate_password)
        if protected:
            password_used = candidate_password
        else:
            logger.warning(
                "report_password_protection_failed_leaving_unprotected",
                extra={"path": str(file_path)},
            )

    link.local_file_path = str(file_path)
    link.file_hash = new_hash
    link.downloaded_at = dt.datetime.now(dt.timezone.utc)
    link.download_status = DOWNLOAD_STATUS_DOWNLOADED
    link.error_message = None
    session.flush()

    _update_password_workbook_if_configured(link, target, complaint, str(file_path), password_used=password_used)

    return {
        "status": "downloaded", "local_file_path": str(file_path), "password_protected": password_used is not None,
        "needs_ingestion": link.report_document_id is None or link.last_ingested_hash != new_hash,
    }


def ingest_report(session: Session, report_link_id: UUID) -> dict:
    """Ingest the ALREADY-downloaded file only -- never downloads. A
    no-op ("already_current") when the current file_hash already matches
    last_ingested_hash and a Report Intelligence record already exists,
    so re-clicking Ingest on an unchanged report never creates a
    duplicate record."""

    from app.models.report_link import ReportLink
    from app.models.investigation_target import InvestigationTarget
    from app.models.complaint import Complaint

    link = session.get(ReportLink, report_link_id)
    if link is None:
        return {"status": "failed", "error": "Report submission not found."}

    if not link.local_file_path or not Path(link.local_file_path).exists():
        return {"status": "failed", "error": "No downloaded file found for this report — download it first."}

    if link.report_document_id and link.file_hash == link.last_ingested_hash:
        return {"status": "already_current", "report_document_id": str(link.report_document_id)}

    target = session.get(InvestigationTarget, link.investigation_target_id)
    if target is None:
        return {"status": "failed", "error": "The Work Item this report was submitted for no longer exists."}
    complaint = session.get(Complaint, target.complaint_id)

    from app.core.config import get_settings

    settings = get_settings()
    password_used: str | None = None
    workbook_path_setting = getattr(settings, "report_intelligence_password_workbook", None)
    if workbook_path_setting:
        from app.modules.report_intelligence.services.report_password_protection import lookup_existing_password

        lookup = lookup_existing_password(Path(workbook_path_setting), Path(link.local_file_path).name)
        if lookup.found and lookup.password:
            password_used = lookup.password

    return _run_ingestion_stage(
        session, link, target, complaint, Path(link.local_file_path), link.file_hash, password_used,
    )


def download_and_ingest_one(session: Session, report_link_id: UUID) -> dict:
    """Backward-compatible combined pipeline -- download, then ingest.
    Kept for any existing caller relying on the old coupled behavior;
    new code should call download_report_only() and ingest_report()
    separately, since they are now genuinely independent operations."""

    from app.models.report_link import ReportLink

    link = session.get(ReportLink, report_link_id)
    if link is None:
        return {"status": "failed", "error": "Report submission not found."}

    if link.download_status == DOWNLOAD_STATUS_INGESTED:
        return {"status": "already_processed", "download_status": link.download_status}

    if link.download_status == DOWNLOAD_STATUS_INGESTION_FAILED and link.local_file_path:
        existing_file_path = Path(link.local_file_path)
        if existing_file_path.exists():
            return _retry_ingestion_only(session, link, existing_file_path)

    download_result = download_report_only(session, report_link_id)
    if download_result["status"] not in ("downloaded", "already_current"):
        return download_result

    return ingest_report(session, report_link_id)


def _run_ingestion_stage(
    session: Session, link, target, complaint, file_path: Path, file_hash: str, password_used: str | None,
) -> dict:
    """The ingestion stage only -- shared by the main download flow and
    _retry_ingestion_only, so a retry after an ingestion-only failure runs
    the EXACT same logic as a first attempt, not a second implementation.

    Distinguishes ingestion-stage failures (DOWNLOAD_STATUS_INGESTION_FAILED)
    from download-stage failures (DOWNLOAD_STATUS_FAILED, set earlier in
    download_and_ingest_one) -- this is the actual fix for 'Download All'
    re-downloading a file that already downloaded successfully but whose
    ingestion failed; the two used to share one 'failed' status with no
    way to tell them apart.
    """

    from app.models.report_intelligence_document import ReportIntelligenceDocument

    link.download_status = DOWNLOAD_STATUS_INGESTING
    session.flush()

    from app.modules.report_intelligence.services.pdf_ingestion_service import IngestionSummary, PdfIngestionService

    ingestion_service = PdfIngestionService(session)
    try:
        result_summary = ingestion_service._ingest_pdf(file_path, IngestionSummary(), password=password_used)
    except Exception as exc:  # noqa: BLE001 - genuinely unexpected failure (PDF-specific failures are already handled gracefully inside _ingest_pdf and never raise here)
        import logging

        logging.getLogger(__name__).error(
            "ingestion_unexpected_error", extra={"report_link_id": str(link.id), "file_path": str(file_path), "error": str(exc)},
        )
        link.download_status = DOWNLOAD_STATUS_INGESTION_FAILED
        link.error_message = "An unexpected error occurred while processing this report. It can be retried."
        return {"status": "ingestion_failed", "error_code": "unknown_error", "error": link.error_message}

    if result_summary.encrypted_skipped or result_summary.decryption_failed:
        link.download_status = DOWNLOAD_STATUS_NEEDS_MANUAL_REVIEW
        link.error_message = "The document is password-protected and no working password is available."
        return {"status": "needs_manual_review", "error_code": "password_required", "error": link.error_message}

    if result_summary.failed:
        link.download_status = DOWNLOAD_STATUS_INGESTION_FAILED
        link.error_message = "The downloaded file could not be parsed as a valid report."
        return {"status": "ingestion_failed", "error_code": "invalid_pdf", "error": link.error_message}

    if result_summary.empty_skipped:
        link.download_status = DOWNLOAD_STATUS_INGESTION_FAILED
        link.error_message = "The downloaded file could not be parsed as a valid report."
        return {"status": "ingestion_failed", "error_code": "empty_text", "error": link.error_message}

    # Look up by the CURRENT on-disk file's hash, not the passed-in
    # file_hash -- those can legitimately differ once password protection
    # has changed the file's bytes (file_hash represents the source
    # content hash, used for already_current detection across download
    # attempts; _ingest_pdf hashes whatever it actually reads from disk).
    on_disk_hash = hashlib.sha256(file_path.read_bytes()).hexdigest()
    document = session.scalar(select(ReportIntelligenceDocument).where(ReportIntelligenceDocument.file_hash == on_disk_hash))
    if document is None:
        link.download_status = DOWNLOAD_STATUS_INGESTION_FAILED
        link.error_message = "Ingestion completed but the resulting report record could not be found."
        return {"status": "ingestion_failed", "error_code": "indexing_failed", "error": link.error_message}

    link.report_document_id = document.id
    link.ingested_at = dt.datetime.now(dt.timezone.utc)
    link.last_ingested_hash = file_hash
    link.download_status = DOWNLOAD_STATUS_INGESTED
    link.error_message = None

    _link_and_recalculate(session, target, complaint, document.id)
    _update_password_workbook_if_configured(link, target, complaint, str(file_path), password_used=password_used)

    # Every Work Item selected via "Link Work Items" at submit time rides
    # along with THIS ingestion -- never downloaded or ingested
    # separately (there is nothing separate for them to download; they
    # share this exact file). Each still gets its own WorkItemReport
    # reference and status recalculation, via the SAME _link_and_recalculate
    # every other report-linking path already uses.
    from app.models.investigation_target import InvestigationTarget as _InvestigationTarget
    from app.models.report_link import ReportLink

    co_submitted_links = session.scalars(
        select(ReportLink).where(ReportLink.co_submitted_with_report_link_id == link.id)
    ).all()
    for co_link in co_submitted_links:
        co_link.report_document_id = document.id
        co_link.ingested_at = link.ingested_at
        co_link.last_ingested_hash = file_hash
        co_link.download_status = DOWNLOAD_STATUS_INGESTED
        co_link.error_message = None
        co_target = session.get(_InvestigationTarget, co_link.investigation_target_id)
        if co_target is not None:
            _link_and_recalculate(session, co_target, complaint, document.id)

    return {"status": "ingested", "report_document_id": str(document.id)}


def _retry_ingestion_only(session: Session, link, file_path: Path) -> dict:
    """A prior run already downloaded (and, if a password was available,
    already protected) this file successfully -- only ingestion failed.
    Never re-downloads from Google Docs; reuses the exact file already on
    disk and link.file_hash already recorded from that successful download."""

    from app.models.investigation_target import InvestigationTarget
    from app.models.complaint import Complaint

    target = session.get(InvestigationTarget, link.investigation_target_id)
    if target is None:
        link.download_status = DOWNLOAD_STATUS_FAILED
        link.error_message = "The Work Item this report was submitted for no longer exists."
        return {"status": "failed", "error": link.error_message}
    complaint = session.get(Complaint, target.complaint_id)

    file_hash = link.file_hash or hashlib.sha256(file_path.read_bytes()).hexdigest()

    # The file may already be password-protected from the prior run --
    # re-resolve which password to hand to ingestion for decryption, the
    # same lookup used on first download, never a new mechanism.
    password_used: str | None = None
    from app.core.config import get_settings

    settings = get_settings()
    workbook_path_setting = getattr(settings, "report_intelligence_password_workbook", None)
    if workbook_path_setting:
        from app.modules.report_intelligence.services.report_password_protection import lookup_existing_password

        lookup = lookup_existing_password(Path(workbook_path_setting), file_path.name)
        if lookup.found and lookup.password:
            password_used = lookup.password

    return _run_ingestion_stage(session, link, target, complaint, file_path, file_hash, password_used)


def _update_password_workbook_if_configured(
    link, target, complaint, pdf_path: str, *, password_used: str | None = None,
) -> None:
    """Best-effort: a Password Excel problem never blocks the Daily
    Reports pipeline itself — the report is already downloaded and
    ingested regardless of whether this succeeds. Only runs on the
    machine configured as the Excel's owner (CMS_PASSWORD_EXCEL_OWNER_MACHINE)
    — on every other machine this is a silent no-op, so the shared Excel
    is never touched from an Analyst's or another Admin's computer.

    password_used, if given, must already be a value confirmed via
    lookup_existing_password — never a newly-generated one. See
    report_password_protection.record_confirmed_password for why this is
    a separate call from update_password_workbook_metadata's existing
    metadata-only write below.
    """

    from app.core.config import get_settings
    from app.modules.report_intelligence.services.report_password_protection import is_primary_machine

    if not is_primary_machine():
        return

    settings = get_settings()
    workbook_path = getattr(settings, "report_intelligence_password_workbook", None)
    if not workbook_path:
        return

    from app.modules.report_intelligence.services.password_workbook_updater import update_password_workbook_metadata
    from app.modules.report_intelligence.services.report_password_protection import extract_generation_date_from_filename

    generation_date = extract_generation_date_from_filename(Path(pdf_path).name) or dt.date.today()

    update_password_workbook_metadata(
        Path(workbook_path),
        platform=target.platform.title(),
        full_pdf_filename=Path(pdf_path).name,
        pdf_path=pdf_path,
        complaint_number=complaint.complaint_number if complaint else None,
        date_of_assignment=target.assigned_at.date().isoformat() if target.assigned_at else None,
        date_of_report_generation=generation_date.isoformat(),
        date_of_submission=link.submission_date.isoformat() if link.submission_date else None,
        document_url=link.google_doc_url,
        status=link.download_status,
        report_id=str(link.report_document_id) if link.report_document_id else None,
    )

    if password_used:
        from app.modules.report_intelligence.services.report_password_protection import record_confirmed_password

        record_confirmed_password(
            Path(workbook_path), pdf_path=pdf_path, full_pdf_filename=Path(pdf_path).name, password=password_used,
        )


def _link_and_recalculate(session, target, complaint, report_document_id: UUID) -> None:
    """Materialize the Work Item -> Report relationship (so 'Report: Yes'
    and Open Report work through the existing, unmodified machinery) and
    recalculate status through the exact same functions every other
    report-linking path in this project already uses -- no second status
    system."""

    from app.models.work_item_report import WorkItemReport
    from app.modules.complaints import status_service
    from app.modules.complaints.repository import _has_any_report

    existing_ref = session.scalar(
        select(WorkItemReport).where(
            WorkItemReport.investigation_target_id == target.id, WorkItemReport.report_document_id == report_document_id,
        )
    )
    if existing_ref is None:
        session.add(
            WorkItemReport(
                investigation_target_id=target.id, report_document_id=report_document_id,
                attachment_type="existing", notes="Auto-linked via Daily Report Collection.",
            )
        )
    session.flush()

    has_report_link, has_linked_report = _has_any_report(session, target.id)
    target.status = status_service.derive_target_status(
        website_status=target.website_status, has_report_link=has_report_link, has_linked_report=has_linked_report,
    )
    session.flush()

    if complaint is not None:
        from app.modules.resolution.resolution_service import complaint_status_for

        new_status = complaint_status_for(session, complaint.id)
        if new_status is not None and new_status != complaint.status:
            complaint.status = new_status


def download_and_ingest_batch(session: Session, submission_date: dt.date) -> dict:
    """Process every eligible submission for a date, one at a time, each
    inside its own SAVEPOINT -- one failure never aborts the rest of the
    batch, same principle already established for Bulk Add.

    Despite the name (kept for backward compatibility with existing
    callers), this now calls download_report_only, NOT the combined
    download+ingest pipeline -- 'Download All Reports' must never
    trigger ingestion; ingestion is a separate, explicit action per
    report via ingest_report().
    """

    from app.models.report_link import ReportLink

    links = session.scalars(
        select(ReportLink).where(func.coalesce(ReportLink.submission_date, func.date(ReportLink.created_at)) == submission_date)
    ).all()

    results = []
    counts = {"selected": len(links), "downloaded": 0, "already_current": 0, "failed": 0, "needs_manual_review": 0}

    for link in links:
        savepoint = session.begin_nested()
        try:
            result = download_report_only(session, link.id)
            savepoint.commit()
        except Exception as exc:  # noqa: BLE001 - guarantees the batch always continues
            savepoint.rollback()
            logger.exception("daily_report_batch_item_failed", extra={"report_link_id": str(link.id)})
            link.download_status = DOWNLOAD_STATUS_FAILED
            link.error_message = str(exc)
            result = {"status": "failed", "error": str(exc)}

        result["report_link_id"] = str(link.id)
        results.append(result)
        status_key = result.get("status", "failed")
        if status_key in counts:
            counts[status_key] += 1
        else:
            counts["failed"] += 1

    session.commit()
    return {"counts": counts, "results": results}


def ingest_all_reports(session: Session, submission_date: dt.date) -> dict:
    """Process ingestion for every eligible submission for a date, one at
    a time, each inside its own SAVEPOINT -- one failure never aborts the
    rest of the batch, same principle as download_and_ingest_batch.

    Reuses ingest_report() per report -- not a second ingestion
    mechanism. Only reports that have a local file at all are attempted;
    a report never downloaded is simply skipped (it has nothing to
    ingest), not counted as a failure.
    """

    from app.models.report_link import ReportLink

    links = session.scalars(
        select(ReportLink).where(
            func.coalesce(ReportLink.submission_date, func.date(ReportLink.created_at)) == submission_date,
            ReportLink.local_file_path.is_not(None),
        )
    ).all()

    results = []
    counts = {"selected": len(links), "ingested": 0, "already_current": 0, "failed": 0}

    for link in links:
        savepoint = session.begin_nested()
        try:
            result = ingest_report(session, link.id)
            savepoint.commit()
        except Exception as exc:  # noqa: BLE001 - guarantees the batch always continues
            savepoint.rollback()
            logger.exception("daily_report_ingest_batch_item_failed", extra={"report_link_id": str(link.id)})
            link.download_status = DOWNLOAD_STATUS_INGESTION_FAILED
            link.error_message = str(exc)
            result = {"status": "failed", "error": str(exc)}

        result["report_link_id"] = str(link.id)
        results.append(result)
        status_key = result.get("status", "failed")
        if status_key in counts:
            counts[status_key] += 1
        else:
            counts["failed"] += 1

    session.commit()
    return {"counts": counts, "results": results}
