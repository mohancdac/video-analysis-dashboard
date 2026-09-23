"""Classified investigation indicators extracted from a report's text.

Separate from report_intelligence_iocs by design. That table serves
full-text search and keeps every string found in a PDF; this one keeps
only indicators that have been classified -- with a role (target vs
infrastructure), an occurrence count and the section they appeared under.
Search behaviour is therefore untouched by anything the analysis layer does.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReportIntelligenceEntity(Base):
    __tablename__ = "report_intelligence_entities"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("report_intelligence_documents.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    #: Exactly as it appeared in the report -- preserved as evidence.
    raw_value: Mapped[str] = mapped_column(Text, nullable=False)
    #: The canonical grouping key. Correlation joins on this.
    normalized_value: Mapped[str] = mapped_column(Text, nullable=False)
    #: target | infrastructure -- see intelligence_extraction_service.
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="target")
    #: How many times the value appears in this one report (§16).
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    #: The report heading it sat under, e.g. "Merchant Details" -- context
    #: for the value, never an indicator in its own right.
    source_section: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "document_id", "entity_type", "normalized_value",
            name="uq_report_intelligence_entities_doc_type_value",
        ),
        Index("ix_report_intelligence_entities_type_value", "entity_type", "normalized_value"),
        Index("ix_report_intelligence_entities_role_type", "role", "entity_type"),
    )
