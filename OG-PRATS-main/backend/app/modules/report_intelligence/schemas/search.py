"""HTTP response schemas for report-intelligence search."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ReportIntelligenceSearchResult(BaseModel):
    """Represent one ranked PDF search result."""

    id: UUID
    report_name: str
    complaint_number: str | None
    platform: str
    matched_snippet: str
    file_path: str
    file_hash: str


class ReportIntelligenceSearchData(BaseModel):
    """Represent a completed report-intelligence search response payload."""

    query: str
    items: list[ReportIntelligenceSearchResult]


class ReportIntelligenceSearchResponse(BaseModel):
    """Wrap report-intelligence search data in the standard API success envelope."""

    success: Literal[True] = True
    message: str = "Search completed."
    data: ReportIntelligenceSearchData
