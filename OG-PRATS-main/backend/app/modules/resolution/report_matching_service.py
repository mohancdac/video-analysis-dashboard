"""Existing Report -> Work Item matching and materialization.

The gap this fixes: `resolution_service.py` finds a report for an
INDICATOR and records `indicators.primary_report_id` — but nothing ever
propagated that down to the actual Work Item's `work_item_reports` row,
which is what Complaint Details reads from. So a fully-resolved indicator
still showed "Report: No" on every Work Item that uses it. This module is
the missing bridge.

Matching priority, per spec:
  1. Already has an explicit work_item_reports row       -> Already Linked
  2. Its Indicator already has primary_report_id resolved -> Indicator relationship
  3. Exact normalized-target == report_name/file_name      -> Exact Target Match
  4. Exact normalized-target == an IOC value                -> IOC Exact Match
  5. Substring match, but ONLY if exactly one candidate     -> Probable Target Match
  6. Multiple candidates at any tier                        -> Ambiguous (never auto-linked)
  7. Nothing found                                          -> New Investigation Required

A text-search hit is never proof by itself — every tier above requires the
target to correspond to the report's OWN identity fields (name/filename/
IOC), not merely appearing somewhere in its body text. Platform is checked
at every tier (case-insensitively, since Report Intelligence's `platform`
column is free text from filename parsing, not a strict enum).

Never modifies a Report Intelligence record. Only ever creates a
`work_item_reports` reference row.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget
from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.models.report_intelligence_ioc import ReportIntelligenceIoc
from app.models.work_item_report import WorkItemReport

MATCH_ALREADY_LINKED = "already_linked"
MATCH_INDICATOR_RELATIONSHIP = "indicator_relationship"
MATCH_EXACT_TARGET = "exact_target_match"
MATCH_IOC_EXACT = "ioc_exact_match"
MATCH_PROBABLE_FILENAME = "probable_target_match"
MATCH_AMBIGUOUS = "ambiguous"
MATCH_NONE = "new_investigation_required"


@dataclass(frozen=True, slots=True)
class MatchOutcome:
    match_type: str
    report_document_id: Any | None = None
    report_name: str | None = None
    confidence: float = 0.0
    reason: str = ""
    candidates: list[dict[str, Any]] = field(default_factory=list)  # populated only when ambiguous


def _search_term_for(indicator: Indicator) -> str:
    value = indicator.normalized_value
    return value.split(":", 1)[1] if ":" in value else value


def find_match(session: Session, target: InvestigationTarget, indicator: Indicator) -> MatchOutcome:
    """Determine (never write) the best available match for one Work Item."""

    already = session.scalar(
        select(WorkItemReport).where(WorkItemReport.investigation_target_id == target.id)
    )
    if already is not None:
        return MatchOutcome(MATCH_ALREADY_LINKED, already.report_document_id, reason="Already linked.")

    if indicator.primary_report_id is not None:
        document = session.get(ReportIntelligenceDocument, indicator.primary_report_id)
        if document is not None:
            return MatchOutcome(
                MATCH_INDICATOR_RELATIONSHIP, document.id, document.report_name, confidence=1.0,
                reason="This target's Indicator already has a resolved primary report.",
            )

    term = _search_term_for(indicator).strip().lower()
    if not term:
        return MatchOutcome(MATCH_NONE, reason="No usable search term for this target.")

    platform_filter = func.lower(ReportIntelligenceDocument.platform) == target.platform.lower()

    # Tier 3: exact normalized target == report_name or file_name (stem, no extension)
    exact_stmt = select(ReportIntelligenceDocument).where(
        ReportIntelligenceDocument.is_duplicate.is_(False),
        platform_filter,
        (func.lower(func.trim(ReportIntelligenceDocument.report_name)) == term)
        | (func.lower(func.trim(ReportIntelligenceDocument.file_name)) == term)
        | (func.lower(func.trim(ReportIntelligenceDocument.file_name)) == f"{term}.pdf"),
    )
    exact_matches = session.scalars(exact_stmt).all()
    if len(exact_matches) == 1:
        d = exact_matches[0]
        return MatchOutcome(
            MATCH_EXACT_TARGET, d.id, d.report_name, confidence=1.0,
            reason=f"Report name/filename exactly matches the normalized target '{term}'.",
        )
    if len(exact_matches) > 1:
        return _ambiguous(exact_matches, term)

    # Tier 4: exact normalized target == an IOC value on a report of the same platform
    ioc_stmt = (
        select(ReportIntelligenceDocument)
        .join(ReportIntelligenceIoc, ReportIntelligenceIoc.document_id == ReportIntelligenceDocument.id)
        .where(
            ReportIntelligenceDocument.is_duplicate.is_(False), platform_filter,
            func.lower(func.trim(ReportIntelligenceIoc.ioc_value)) == term,
        )
        .distinct()
    )
    ioc_matches = session.scalars(ioc_stmt).all()
    if len(ioc_matches) == 1:
        d = ioc_matches[0]
        return MatchOutcome(
            MATCH_IOC_EXACT, d.id, d.report_name, confidence=0.9,
            reason=f"An indexed IOC value exactly matches the normalized target '{term}'.",
        )
    if len(ioc_matches) > 1:
        return _ambiguous(ioc_matches, term)

    # Tier 5: substring match on name/filename — only a signal if it's the ONLY hit.
    like_term = f"%{term}%"
    substring_stmt = select(ReportIntelligenceDocument).where(
        ReportIntelligenceDocument.is_duplicate.is_(False), platform_filter,
        (ReportIntelligenceDocument.report_name.ilike(like_term))
        | (ReportIntelligenceDocument.file_name.ilike(like_term)),
    )
    substring_matches = session.scalars(substring_stmt).all()
    if len(substring_matches) == 1:
        d = substring_matches[0]
        return MatchOutcome(
            MATCH_PROBABLE_FILENAME, d.id, d.report_name, confidence=0.7,
            reason=f"Report name/filename contains the normalized target '{term}' (single candidate).",
        )
    if len(substring_matches) > 1:
        return _ambiguous(substring_matches, term)

    return MatchOutcome(MATCH_NONE, reason=f"No report found for target '{term}' on platform '{target.platform}'.")


def _ambiguous(documents: list[ReportIntelligenceDocument], term: str) -> MatchOutcome:
    return MatchOutcome(
        MATCH_AMBIGUOUS,
        reason=f"Multiple reports could match '{term}' — an Admin must choose.",
        candidates=[{"report_id": str(d.id), "report_name": d.report_name, "file_name": d.file_name} for d in documents],
    )


def materialize_match(session: Session, target: InvestigationTarget, outcome: MatchOutcome) -> bool:
    """Create the work_item_reports row for a confident (non-ambiguous,
    non-'already linked', non-'no match') outcome. Never modifies the
    Report Intelligence record itself — only a reference."""

    if outcome.match_type in (MATCH_ALREADY_LINKED, MATCH_AMBIGUOUS, MATCH_NONE):
        return False
    if outcome.report_document_id is None:
        return False

    existing = session.scalar(
        select(WorkItemReport).where(
            WorkItemReport.investigation_target_id == target.id,
            WorkItemReport.report_document_id == outcome.report_document_id,
        )
    )
    if existing is not None:
        return False

    session.add(
        WorkItemReport(
            investigation_target_id=target.id, report_document_id=outcome.report_document_id,
            attachment_type="existing", notes=f"Auto-linked: {outcome.reason}",
        )
    )
    return True
