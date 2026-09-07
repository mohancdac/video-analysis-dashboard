"""Report-link persistence model for the complaint operations workflow.

One investigation target has at most one report link. Entering a report
link is the sole trigger that marks a target ``completed`` — there is no
separate manual "complete" action anywhere in this workflow.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReportLink(Base):
    """Represent the single report-link record for one investigation target."""

    __tablename__ = "report_links"
    __table_args__ = (
        UniqueConstraint("investigation_target_id", name="uq_report_links_investigation_target_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    investigation_target_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("investigation_targets.id", ondelete="CASCADE"),
        nullable=False,
    )
    google_doc_url: Mapped[str] = mapped_column(Text, nullable=False)
    submission_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    analyst_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    download_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="submitted",
        comment="submitted/download_pending/downloading/downloaded/ingestion_pending/ingesting/ingested/failed/needs_manual_review",
    )
    local_file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_ingested_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_document_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("report_intelligence_documents.id", ondelete="SET NULL"), nullable=True,
    )
    # Set when this Work Item was selected via "Link Work Items" during
    # someone else's Submit Report flow, rather than submitting its own
    # report -- points at the PRIMARY submission's own ReportLink.id.
    # This exists specifically so multiple Work Items can share ONE
    # submission at submit time, before there's even a report_document_id
    # to group on (that only appears after Daily Reports ingestion) --
    # report_document_id remains the grouping key everywhere once it's
    # set; this is the pre-ingestion equivalent of the same idea. A
    # co-submitted row is never independently downloaded or ingested --
    # only the primary's row is ever actioned; see daily_report_service.
    co_submitted_with_report_link_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("report_links.id", ondelete="SET NULL"), nullable=True,
    )
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
