"""Reference from a Work Item to an existing Report Intelligence report.

Stores ONLY the relationship — "Work Item X uses Report Y" — never a copy
of the report itself. Report Intelligence remains the single owner of
report data; Complaint Tracking reads it through the Report Intelligence
API and keeps just this pointer.

One report may be referenced by many work items across many complaints
(the duplicate-reuse case, and the two-Telegram-channels-one-website
case). Attaching a report NEVER creates a Report Intelligence record.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class WorkItemReport(Base):
    """One (Work Item -> Report) reference."""

    __tablename__ = "work_item_reports"
    __table_args__ = (
        UniqueConstraint(
            "investigation_target_id", "report_document_id",
            name="uq_work_item_reports_target_document",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    investigation_target_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("investigation_targets.id", ondelete="CASCADE"), nullable=False,
    )
    report_document_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("report_intelligence_documents.id", ondelete="RESTRICT"), nullable=False,
        comment="RESTRICT: attaching a reference must never enable deleting a Report Intelligence report.",
    )
    attachment_type: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="existing",
        comment="'existing' = reused a prior report; 'new' = report produced by this investigation.",
    )
    attached_by_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
