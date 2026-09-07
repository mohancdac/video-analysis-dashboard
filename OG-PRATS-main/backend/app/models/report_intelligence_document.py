"""Persistence model for the report-intelligence PDF search engine."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReportIntelligenceDocument(Base):
    """Represent an indexed PDF source document without CMS report workflow dependencies."""

    __tablename__ = "report_intelligence_documents"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    report_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    platform: Mapped[str] = mapped_column(String(200), nullable=False)
    complaint_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    complaint_received_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    report_submission_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pdf_metadata: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)
    text_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True,
        comment="SHA-256 of the normalized extracted text — used to detect a protected/"
        "unprotected pair (or any other byte-different copy) of the same report by content, "
        "not by filename or file hash.",
    )
    is_duplicate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false",
        comment="True if an earlier document with the same text_hash + page_count already exists. "
        "Excluded from search — the canonical document is what's searchable.",
    )
    duplicate_of_document_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("report_intelligence_documents.id", ondelete="SET NULL"),
        nullable=True, comment="The canonical document this one duplicates, when is_duplicate is true.",
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_by_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    search_vector: Mapped[object] = mapped_column(TSVECTOR, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
