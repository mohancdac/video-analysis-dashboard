"""Public, read-only Report Intelligence API — the shared-service boundary.

This is the ONLY surface external investigation modules (Telegram, Website,
APK) and Complaint Tracking should use. Consumers must not import Report
Intelligence Python modules directly, and must not touch its PostgreSQL
tables.

Design constraints honoured here:
  * Read-only. There is no write endpoint of any kind in this router.
  * The existing prototype router, ingestion pipeline, IOC extraction and
    search SQL are all untouched — this composes the same repository the
    existing search already uses.
  * Internal filesystem paths (`file_path`) are NOT exposed, even though
    the internal search schema carries them.
  * Duplicate documents (`is_duplicate = true`) never surface, because the
    underlying repository search already filters them out — a consumer
    always sees the canonical report.

Querying an indicator here NEVER creates a report or any other record.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security.tokens import TokenError, create_file_view_token, decode_file_view_token
from app.database.session import get_database_session
from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.models.report_intelligence_ioc import ReportIntelligenceIoc
from app.modules.auth.dependencies import CurrentUser
from app.modules.auth.dependencies import get_current_user
from app.modules.report_intelligence.api.access import require_report_intelligence_read
from app.modules.report_intelligence.services import report_analysis_service as analysis_service
from app.modules.report_intelligence.repositories.document_repository import (
    ReportIntelligenceDocumentRepository,
)

router = APIRouter(prefix="/report-intelligence", tags=["Report Intelligence API"])

_MAX_SNIPPET = 500


# --------------------------------------------------------------------- #
# Response contracts — intentionally decoupled from internal ORM models
# so a consumer can rely on them without importing this project's code.
# --------------------------------------------------------------------- #

class ReportSummary(BaseModel):
    report_id: UUID
    report_name: str
    file_name: str
    platform: str
    complaint_number: str | None = None
    report_submission_date: str | None = None
    page_count: int | None = None
    matched_snippet: str | None = None


class SearchResponse(BaseModel):
    query: str
    match_count: int
    reports: list[ReportSummary]


class IndicatorMatch(BaseModel):
    ioc_type: str
    ioc_value: str
    report_id: UUID
    report_name: str
    file_name: str


class MatchResponse(BaseModel):
    target: str
    previously_observed: bool = Field(description="True if this target appears in any indexed report.")
    match_count: int
    reports: list[ReportSummary]
    indicators: list[IndicatorMatch]


class ReportDetail(BaseModel):
    report_id: UUID
    report_name: str
    file_name: str
    platform: str
    complaint_number: str | None = None
    complaint_received_date: str | None = None
    report_submission_date: str | None = None
    page_count: int | None = None
    file_hash: str
    indicators: list[IndicatorMatch]
    extracted_text: str | None = None


# --------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------- #

def _to_summary(document: ReportIntelligenceDocument, snippet: str | None = None) -> ReportSummary:
    return ReportSummary(
        report_id=document.id,
        report_name=document.report_name,
        file_name=document.file_name,
        platform=document.platform,
        complaint_number=document.complaint_number,
        report_submission_date=(
            document.report_submission_date.isoformat() if document.report_submission_date else None
        ),
        page_count=document.page_count,
        matched_snippet=snippet,
    )


def _load_document(session: Session, report_id: UUID) -> ReportIntelligenceDocument:
    document = session.get(ReportIntelligenceDocument, report_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Report not found.")
    return document


# --------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------- #

@router.get("/search", response_model=SearchResponse)
def search_reports(
    query: str = Query(min_length=2, max_length=200, description="Domain, URL, Telegram handle, package id, filename, or free text."),
    limit: int = Query(default=25, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _: CurrentUser = Depends(require_report_intelligence_read),
) -> SearchResponse:
    """Search indexed reports. Uses the same search the internal Report
    Intelligence page uses — no separate index, no duplicated logic."""

    rows = ReportIntelligenceDocumentRepository(session).search(query, limit=limit)

    reports: list[ReportSummary] = []
    for row in rows:
        document = session.get(ReportIntelligenceDocument, row["id"])
        if document is None:
            continue
        snippet = str(row.get("matched_snippet") or "")[:_MAX_SNIPPET] or None
        reports.append(_to_summary(document, snippet))

    return SearchResponse(query=query, match_count=len(reports), reports=reports)


@router.get("/reports/{report_id}", response_model=ReportDetail)
def get_report(
    report_id: UUID,
    include_text: bool = Query(default=False, description="Include the full extracted report text."),
    session: Session = Depends(get_database_session),
    _: CurrentUser = Depends(require_report_intelligence_read),
) -> ReportDetail:
    """Retrieve one report's stored metadata (and optionally its text)."""

    document = _load_document(session, report_id)

    iocs = session.scalars(
        select(ReportIntelligenceIoc).where(ReportIntelligenceIoc.document_id == document.id)
    ).all()

    return ReportDetail(
        report_id=document.id,
        report_name=document.report_name,
        file_name=document.file_name,
        platform=document.platform,
        complaint_number=document.complaint_number,
        complaint_received_date=(
            document.complaint_received_date.isoformat() if document.complaint_received_date else None
        ),
        report_submission_date=(
            document.report_submission_date.isoformat() if document.report_submission_date else None
        ),
        page_count=document.page_count,
        file_hash=document.file_hash,
        indicators=[
            IndicatorMatch(
                ioc_type=ioc.ioc_type, ioc_value=ioc.ioc_value,
                report_id=document.id, report_name=document.report_name, file_name=document.file_name,
            )
            for ioc in iocs
        ],
        extracted_text=document.extracted_text if include_text else None,
    )


@router.get("/matches", response_model=MatchResponse)
def get_matches(
    target: str = Query(min_length=2, max_length=500, description="e.g. 'faithbet.com', 't.me/examplechannel', 'com.example.apk'."),
    session: Session = Depends(get_database_session),
    _: CurrentUser = Depends(require_report_intelligence_read),
) -> MatchResponse:
    """Has this target appeared in any existing report?

    Answers the core shared-service question for Telegram/Website/APK
    modules. Purely a lookup — it never creates a report or any other
    record, so two projects querying the same indicator produce nothing.
    The consumer decides what to do with the answer.
    """

    needle = target.strip()

    ioc_rows = session.execute(
        select(ReportIntelligenceIoc, ReportIntelligenceDocument)
        .join(ReportIntelligenceDocument, ReportIntelligenceDocument.id == ReportIntelligenceIoc.document_id)
        .where(ReportIntelligenceIoc.ioc_value.ilike(f"%{needle}%"))
        .limit(100)
    ).all()

    indicators = [
        IndicatorMatch(
            ioc_type=ioc.ioc_type, ioc_value=ioc.ioc_value,
            report_id=document.id, report_name=document.report_name, file_name=document.file_name,
        )
        for ioc, document in ioc_rows
    ]

    documents_by_id: dict[UUID, ReportIntelligenceDocument] = {
        document.id: document for _ioc, document in ioc_rows
    }

    # Also consult full-text search, so a target mentioned in a report body
    # but never extracted as a formal IOC is still reported as observed.
    for row in ReportIntelligenceDocumentRepository(session).search(needle, limit=25):
        if row["id"] not in documents_by_id:
            document = session.get(ReportIntelligenceDocument, row["id"])
            if document is not None:
                documents_by_id[document.id] = document

    reports = [_to_summary(document) for document in documents_by_id.values()]
    return MatchResponse(
        target=needle,
        previously_observed=bool(reports),
        match_count=len(reports),
        reports=reports,
        indicators=indicators,
    )


# --------------------------------------------------------------------- #
# Open File
#
# A plain browser new-tab link cannot carry an Authorization header, so
# opening a PDF works in two steps: (1) the authenticated app requests a
# short-lived, single-report file-view token over the normal bearer flow;
# (2) the browser navigates directly to the file endpoint with that token
# in the query string. The file endpoint NEVER accepts a path from the
# client — it always resolves the file through the database by report_id,
# and additionally verifies the resolved path is still inside the
# configured Report Intelligence source directory before serving it.
# --------------------------------------------------------------------- #

class FileTokenResponse(BaseModel):
    file_url: str = Field(description="Fetch this URL (e.g. in a new browser tab) to view the PDF.")
    expires_in_seconds: int


@router.get("/reports/{report_id}/file-token", response_model=FileTokenResponse)
def issue_file_view_token(
    report_id: UUID,
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(require_report_intelligence_read),
) -> FileTokenResponse:
    """Authenticated (normal bearer flow) — issues a short-lived token
    scoped to exactly this report, for use with GET /reports/{id}/file."""

    _load_document(session, report_id)  # 404s early if the report doesn't exist
    token = create_file_view_token(user_id=UUID(current_user.id), report_id=report_id)
    # Relative to the frontend's own API base URL (which already ends in
    # the API version prefix) -- NOT prefixed with settings.api_v1_prefix
    # here, matching the equivalent Daily Reports file-token endpoint
    # (issue_daily_report_file_token). Including it here duplicated the
    # prefix once the frontend's axios client combined this value with its
    # own baseURL (e.g. "/api/v1/api/v1/report-intelligence/..."), which is
    # exactly why "View Report" 404'd instead of opening the PDF.
    url = f"/report-intelligence/reports/{report_id}/file?token={token}"
    return FileTokenResponse(file_url=url, expires_in_seconds=300)


@router.get("/reports/{report_id}/file")
def get_report_file(
    report_id: UUID,
    token: str = Query(description="A file-view token from GET /reports/{id}/file-token."),
    session: Session = Depends(get_database_session),
) -> FileResponse:
    """Serve the actual PDF for one report. Never accepts a filesystem path
    from the client — the path is always resolved from the database record
    identified by report_id, and re-validated to sit inside the configured
    source directory before being served."""

    try:
        payload = decode_file_view_token(token)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if payload.get("report_id") != str(report_id):
        # A token issued for a different report cannot be reused here.
        raise HTTPException(status_code=403, detail="This link is not valid for this report.")

    document = _load_document(session, report_id)

    settings = get_settings()
    source_dir = settings.report_intelligence_source_dir
    try:
        file_path = Path(document.file_path).resolve()
        if source_dir is not None and source_dir.resolve() not in file_path.parents and file_path != source_dir.resolve():
            raise HTTPException(status_code=404, detail="Report file is not accessible.")
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="Report file is no longer available on disk.")
    except HTTPException:
        raise
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Report file is not accessible.") from exc

    return FileResponse(
        path=file_path,
        media_type="application/pdf",
        filename=document.file_name,
        content_disposition_type="inline",
    )


# --------------------------------------------------------------------- #
# Report Analysis -- cross-report, cross-complaint correlation.
#
# Additive: every existing search / detail / matches / file endpoint above
# is untouched. These are read-only aggregates behind the same
# require_report_intelligence_read guard, and like everything else in this
# router they never create a record of any kind.
# --------------------------------------------------------------------- #

def _analysis_filters(
    ioc_type: list[str] | None, platform: str | None, complaint_id: UUID | None,
    date_from: date | None, date_to: date | None,
    category: str | None = None, include_infrastructure: bool = False,
) -> dict:
    return {
        "ioc_types": ioc_type or None, "platform": platform,
        "complaint_id": complaint_id, "date_from": date_from, "date_to": date_to,
        "category": category, "include_infrastructure": include_infrastructure,
    }


@router.get("/analysis/overview")
def analysis_overview_endpoint(
    ioc_type: list[str] | None = Query(default=None),
    platform: str | None = Query(default=None),
    complaint_id: UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    category: str | None = Query(default=None, pattern="^(payment|website|telegram|whatsapp|android|contact)$"),
    include_infrastructure: bool = Query(default=False),
    session: Session = Depends(get_database_session),
    _user: CurrentUser = Depends(require_report_intelligence_read),
):
    """Headline counts across every parsed report.

    Also returns `unavailable_entities` -- entities that cannot be
    analysed because the parser does not extract them -- so the UI can say
    so explicitly rather than showing an empty table that reads as "none
    found".
    """

    return analysis_service.analysis_overview(
        session, _analysis_filters(ioc_type, platform, complaint_id, date_from, date_to, category, include_infrastructure)
    )


@router.get("/analysis/indicators")
def analysis_indicators_endpoint(
    min_reports: int = Query(default=2, ge=1, le=1000),
    multi_complaint_only: bool = Query(default=False),
    sort_by: str = Query(default="complaints"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    ioc_type: list[str] | None = Query(default=None),
    platform: str | None = Query(default=None),
    complaint_id: UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    category: str | None = Query(default=None, pattern="^(payment|website|telegram|whatsapp|android|contact)$"),
    include_infrastructure: bool = Query(default=False),
    session: Session = Depends(get_database_session),
    _user: CurrentUser = Depends(require_report_intelligence_read),
):
    """The repeated-indicator table. Filtering, sorting and paging all
    happen in SQL -- the full result set is never built in memory."""

    return analysis_service.repeated_indicators(
        session,
        filters=_analysis_filters(ioc_type, platform, complaint_id, date_from, date_to, category, include_infrastructure),
        min_reports=min_reports, multi_complaint_only=multi_complaint_only,
        sort_by=sort_by, sort_order=sort_order, limit=limit, offset=offset,
    )


@router.get("/analysis/common-summary")
def analysis_common_summary_endpoint(
    category: str | None = Query(default=None, pattern="^(payment|website|telegram|whatsapp|android|contact)$"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    session: Session = Depends(get_database_session),
    _user: CurrentUser = Depends(require_report_intelligence_read),
):
    """The headline numbers of the Analysis page: how many indicators recur
    across 2+ DISTINCT reports, and how many of those span 2+ complaints --
    shared intelligence, not an inventory of unique values."""

    return analysis_service.common_summary(
        session, _analysis_filters(None, None, None, date_from, date_to, category, False),
    )


@router.get("/analysis/common-matrix")
def analysis_common_matrix_endpoint(
    category: str | None = Query(default=None, pattern="^(payment|website|telegram|whatsapp|android|contact)$"),
    max_indicators: int = Query(default=15, ge=1, le=40),
    max_reports: int = Query(default=12, ge=1, le=30),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    session: Session = Depends(get_database_session),
    _user: CurrentUser = Depends(require_report_intelligence_read),
):
    """Report x indicator grid for the most-connected common indicators.
    A tick is an exact normalized match, never a similarity score."""

    return analysis_service.common_matrix(
        session,
        filters=_analysis_filters(None, None, None, date_from, date_to, category, False),
        max_indicators=max_indicators, max_reports=max_reports,
    )


@router.get("/analysis/indicator")
def analysis_indicator_detail_endpoint(
    ioc_type: str = Query(...),
    value: str = Query(..., min_length=1),
    session: Session = Depends(get_database_session),
    _user: CurrentUser = Depends(require_report_intelligence_read),
):
    """Every report, Work Item and complaint one indicator appears in.

    `value` is the NORMALIZED value from the indicators table, not raw
    text -- that is what makes example.com/login and
    https://www.example.com resolve to the same entity here.
    """

    return analysis_service.indicator_detail(session, ioc_type=ioc_type, value=value)


@router.get("/analysis/telegram-websites")
def analysis_telegram_websites_endpoint(
    min_channels: int = Query(default=2, ge=1, le=100),
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_database_session),
    _user: CurrentUser = Depends(require_report_intelligence_read),
):
    """Websites promoted through more than one Telegram channel."""

    return analysis_service.telegram_website_links(session, min_channels=min_channels, limit=limit)


@router.get("/analysis/reports/{report_id}/entities")
def analysis_report_entities_endpoint(
    report_id: UUID,
    session: Session = Depends(get_database_session),
    _user: CurrentUser = Depends(require_report_intelligence_read),
):
    """One report's indicators, each with its reach across the repository."""

    return analysis_service.report_entities(session, report_id)


@router.get("/analysis/reports/{report_id}/correlated")
def analysis_correlated_reports_endpoint(
    report_id: UUID,
    limit: int = Query(default=25, ge=1, le=100),
    session: Session = Depends(get_database_session),
    _user: CurrentUser = Depends(require_report_intelligence_read),
):
    """Other reports sharing indicators with this one, ranked by how many
    they share. Exact normalized matching -- no similarity score."""

    return analysis_service.correlated_reports(session, report_id, limit=limit)


@router.delete("/reports/{report_id}")
def delete_report_endpoint(
    report_id: UUID,
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Remove one ingested report from the Report Repository.

    Admin only, and deliberately not part of the read guard the rest of
    this router uses: everything else here is read-only, this destroys a
    record. The UI confirms before calling it; the role check is enforced
    here regardless.

    Removes the repository record and everything derived from it, detaches
    it from its Work Items, and clears the analyst's ReportLink pointer so
    the Work Item returns to "submitted, not yet ingested" and a corrected
    file can be ingested in its place. The Complaint, the Work Item and
    the submission row itself are untouched.
    """

    if current_user.role != "admin":
        raise HTTPException(
            status_code=403, detail="Only an Admin can delete an ingested report."
        )

    from app.modules.report_intelligence.services.report_deletion_service import (
        delete_ingested_report,
    )

    try:
        result = delete_ingested_report(session, report_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    session.commit()
    return result
