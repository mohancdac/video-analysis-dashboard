"""Persistence model for IOC artifacts extracted from report-intelligence PDFs."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReportIntelligenceIoc(Base):
    """Represent one indicator of compromise extracted from an indexed PDF's text."""

    __tablename__ = "report_intelligence_iocs"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    document_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("report_intelligence_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    ioc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    ioc_value: Mapped[str] = mapped_column(Text, nullable=False)
    #: Canonical grouping key -- see services/ioc_normalization.normalize_ioc.
    #: Persisted so cross-report aggregation groups in SQL rather than
    #: normalizing every row in the application on each request. NULL means
    #: the raw value carried no usable identity and is excluded from analysis.
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
