"""HTTP adapter for the report-intelligence search prototype.

Protected by JWT (any authenticated role — both Admin's "View Report
Intelligence" and Analyst's "Search Report Intelligence" permissions cover
this). This is the only change made to this module for RBAC; the search
logic itself is untouched.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_database_session
from app.modules.auth.dependencies import CurrentUser, get_current_user
from app.modules.report_intelligence.repositories.document_repository import (
    ReportIntelligenceDocumentRepository,
)
from app.modules.report_intelligence.schemas.search import (
    ReportIntelligenceSearchData,
    ReportIntelligenceSearchResponse,
    ReportIntelligenceSearchResult,
)

router = APIRouter(prefix="/prototype/report-intelligence", tags=["Report Intelligence Prototype"])


@router.get("/search", response_model=ReportIntelligenceSearchResponse)
def search_report_intelligence(
    query: str = Query(min_length=2, max_length=200, description="Full-text search query."),
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
) -> ReportIntelligenceSearchResponse:
    """Search indexed PDF reports by content and filename-derived metadata."""

    rows = ReportIntelligenceDocumentRepository(session).search(query)
    results = [ReportIntelligenceSearchResult.model_validate(row) for row in rows]
    return ReportIntelligenceSearchResponse(data=ReportIntelligenceSearchData(query=query, items=results))
