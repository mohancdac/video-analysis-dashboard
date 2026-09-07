"""Many-to-many link between a Complaint and a canonical Indicator.

One row per OCCURRENCE, not per unique pair — the same indicator written
three different ways inside one complaint (Scenario 3) collapses to ONE
Indicator but keeps all three rows here, so the original source rows stay
auditable. `occurrence_index` distinguishes those repeats.

    Complaint -> ComplaintIndicator -> Indicator
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ComplaintIndicator(Base):
    """One recorded occurrence of an Indicator within a Complaint."""

    __tablename__ = "complaint_indicators"
    __table_args__ = (
        UniqueConstraint(
            "complaint_id", "indicator_id", "occurrence_index",
            name="uq_complaint_indicators_complaint_indicator_occurrence",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    complaint_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False
    )
    indicator_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("indicators.id", ondelete="CASCADE"), nullable=False
    )
    occurrence_index: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0",
        comment="0 for the first occurrence in this complaint; 1, 2, ... for repeats written differently (Scenario 3).",
    )
    complaint_number: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="Denormalized for fast analytics/audit without a join."
    )
    source_row: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="The original raw text this occurrence was extracted from."
    )
    platform: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="Platform this occurrence was recorded under (website/telegram/android/ios)."
    )
    imported_date: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="The complaint's received date, carried through from the register."
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
