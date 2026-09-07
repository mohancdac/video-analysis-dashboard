"""Persistence model for the normalized Indicator registry.

An Indicator is the single canonical record for one real-world target
(a website, Telegram channel, Android/iOS app, or bare game name),
independent of how many times it's been typed differently across
complaints ("faithbet.com", "www.faithbet.com", "https://faithbet.com").
Complaint Targets (investigation_targets) link to an Indicator; an
Indicator links to zero or more Report Intelligence documents through
ReportCoverage. Complaints are never linked to Reports directly.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

INDICATOR_TYPES = ("website", "telegram", "android", "ios", "other", "game_name")

COVERAGE_NEW_INVESTIGATION = "new_investigation"
COVERAGE_REUSED = "reused"
COVERAGE_RELATED_REPORT_FOUND = "related_report_found"
COVERAGE_NEEDS_REVERIFICATION = "needs_reverification"
COVERAGE_PENDING_MAPPING = "pending_mapping"
COVERAGE_LINKED = "linked"


class Indicator(Base):
    """One canonical, normalized investigation target."""

    __tablename__ = "indicators"
    __table_args__ = (
        UniqueConstraint("indicator_type", "normalized_value", name="uq_indicators_type_normalized_value"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    indicator_type: Mapped[str] = mapped_column(String(20), nullable=False)
    normalized_value: Mapped[str] = mapped_column(
        Text, nullable=False, comment="e.g. 'telegram:fairplayofficial', 'faithbet.com', 'game:poppo'."
    )
    raw_examples: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="JSON list of original raw strings seen for this indicator, for audit."
    )
    coverage_status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=COVERAGE_PENDING_MAPPING)
    primary_report_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("report_intelligence_documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_verification_status: Mapped[str | None] = mapped_column(
        String(30), nullable=True, comment="Snapshot of the most recent known verification outcome, e.g. 'not_available'."
    )
    occurrence_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0",
        comment="Total times this indicator appeared across every source row (including repeats inside one complaint).",
    )
    complaint_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0",
        comment="Number of DISTINCT complaints referencing this indicator — the 'appears in N complaints' figure.",
    )
    last_seen_complaint_number: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="Complaint number of the most recent complaint referencing this indicator."
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
