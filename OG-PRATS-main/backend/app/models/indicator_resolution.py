"""The authoritative operational state of one Indicator.

Exactly ONE row per Indicator (enforced by a unique constraint). Every
other module — Dashboard, Complaint Status, Assignment, Exports, Analytics
— reads resolution from here via the Resolution Service rather than
recomputing its own view of "is this covered?".

Resolution is always derived, never hand-edited: `auto_resolved` records
that provenance so a future manual-override feature can be added without
ambiguity about which rows were machine-decided.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

# --------------------------------------------------------------------- #
# Resolution types
# --------------------------------------------------------------------- #
RESOLUTION_EXISTING_REPORT = "existing_report"
RESOLUTION_NEW_INVESTIGATION = "new_investigation"
RESOLUTION_NOT_AVAILABLE = "not_available"
RESOLUTION_NEEDS_REVERIFICATION = "needs_reverification"
RESOLUTION_PENDING_MAPPING = "pending_mapping"
RESOLUTION_RELATED_REPORT_FOUND = "related_report_found"

RESOLUTION_TYPES = (
    RESOLUTION_EXISTING_REPORT,
    RESOLUTION_NEW_INVESTIGATION,
    RESOLUTION_NOT_AVAILABLE,
    RESOLUTION_NEEDS_REVERIFICATION,
    RESOLUTION_PENDING_MAPPING,
    RESOLUTION_RELATED_REPORT_FOUND,
)

# A target counts as RESOLVED for complaint-status purposes when no further
# investigation work is outstanding on it: a report already covers it, or it
# was confirmed unavailable. Everything else still needs work.
RESOLVED_TYPES = frozenset({RESOLUTION_EXISTING_REPORT, RESOLUTION_NOT_AVAILABLE})


class IndicatorResolution(Base):
    """The one current resolution for one Indicator."""

    __tablename__ = "indicator_resolutions"
    __table_args__ = (
        UniqueConstraint("indicator_id", name="uq_indicator_resolutions_indicator_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    indicator_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("indicators.id", ondelete="CASCADE"), nullable=False
    )
    resolution_type: Mapped[str] = mapped_column(String(30), nullable=False)
    primary_report_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("report_intelligence_documents.id", ondelete="SET NULL"), nullable=True,
    )
    related_report_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("report_intelligence_documents.id", ondelete="SET NULL"), nullable=True,
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_source: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
        comment="Where the decision came from, e.g. 'indicator_registry', 'historical_register'.",
    )
    confidence: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="1.0 for a directly-linked report; lower for inferred/related matches."
    )
    reason: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Human-readable explanation of why this resolution was chosen."
    )
    resolved_by: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="'resolution_engine' for automatic decisions."
    )
    resolved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    auto_resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
