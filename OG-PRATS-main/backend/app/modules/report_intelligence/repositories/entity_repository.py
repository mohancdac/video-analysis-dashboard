"""Persist classified investigation entities for one report."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.indicator import Indicator
from app.models.report_intelligence_entity import ReportIntelligenceEntity
from app.modules.report_intelligence.services.intelligence_extraction_service import (
    ExtractionContext,
    extract_entities,
)


def known_target_domains(session: Session) -> frozenset[str]:
    """Canonical domains that already have a Work Item on this system.

    The strongest available signal that a domain is an investigation
    target rather than infrastructure: a person opened a case on it.
    Loaded once per extraction run, never per report.
    """

    rows = session.scalars(
        select(Indicator.normalized_value).where(Indicator.indicator_type == "website")
    ).all()
    return frozenset(value for value in rows if value)


def replace_entities_for_document(
    session: Session, document_id: UUID, text: str, *,
    platform: str | None = None, target_domains: frozenset[str] | None = None,
) -> int:
    """Re-extract and replace this document's entities.

    Delete-then-insert, so re-running is idempotent and an improved
    extractor supersedes its own earlier output instead of accumulating
    alongside it. Scoped to one document, so it can never touch another
    report's rows.
    """

    session.execute(
        delete(ReportIntelligenceEntity).where(ReportIntelligenceEntity.document_id == document_id)
    )

    entities = extract_entities(
        text,
        ExtractionContext(
            platform=platform,
            known_target_domains=target_domains if target_domains is not None else known_target_domains(session),
        ),
    )
    session.add_all([
        ReportIntelligenceEntity(
            document_id=document_id, entity_type=entity.entity_type,
            raw_value=entity.raw_value[:2000], normalized_value=entity.normalized_value,
            role=entity.role, occurrence_count=entity.occurrences,
            source_section=entity.source_section,
        )
        for entity in entities
    ])
    return len(entities)
