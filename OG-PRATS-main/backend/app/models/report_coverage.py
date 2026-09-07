"""Persistence model linking an Indicator to a Report Intelligence document.

This is the only table that ever points at report_intelligence_documents
from the migration/mapping side — Complaints and Complaint Targets never
reference a report directly (see Indicator's docstring for the full chain).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Float, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

COVERAGE_RELATIONSHIP_PRIMARY = "primary"
COVERAGE_RELATIONSHIP_RELATED = "related"


class ReportCoverage(Base):
    """One (Indicator, Report) link — 'primary' (the report is about this
    indicator) or 'related' (the indicator merely appears inside a report
    that's primarily about something else, e.g. a website mentioned inside
    a Telegram channel's report)."""

    __tablename__ = "report_coverage"
    __table_args__ = (
        UniqueConstraint(
            "indicator_id", "report_document_id", "relationship_type",
            name="uq_report_coverage_indicator_document_relationship",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    indicator_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("indicators.id", ondelete="CASCADE"), nullable=False
    )
    report_document_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("report_intelligence_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(String(10), nullable=False)
    confidence_score: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="Set for fuzzy 'possible match' candidates surfaced for admin review."
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
