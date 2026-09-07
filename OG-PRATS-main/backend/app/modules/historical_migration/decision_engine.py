"""The Coverage Decision Engine.

Every extracted indicator passes through here exactly once. This module
only ever READS from report_intelligence_documents / report_intelligence_iocs
(never modifies Report Intelligence) and writes to the new indicators /
report_coverage tables only.
"""

from __future__ import annotations

import difflib
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.indicator import (
    COVERAGE_LINKED,
    COVERAGE_NEEDS_REVERIFICATION,
    COVERAGE_NEW_INVESTIGATION,
    COVERAGE_PENDING_MAPPING,
    COVERAGE_RELATED_REPORT_FOUND,
    COVERAGE_REUSED,
    Indicator,
)
from app.models.report_coverage import (
    COVERAGE_RELATIONSHIP_PRIMARY,
    COVERAGE_RELATIONSHIP_RELATED,
    ReportCoverage,
)
from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.models.report_intelligence_ioc import ReportIntelligenceIoc

logger = logging.getLogger(__name__)

# CASE 4: how old a "Not Available" verification can be before it must be
# re-checked rather than reused as-is.
REVERIFICATION_THRESHOLD_DAYS = 90

# CASE 8: below this, two indicators are considered unrelated, not a
# "Possible Match" needing admin review. Tuned against the real register:
# 0.55 flooded the summary with thousands of false pairs (unrelated short
# game names like "poppo"/"tango" score 0.60 once their shared "game:"
# prefix is counted), while the genuine spec example 4rabet.com ~
# 4ra-bet.com scores 0.95. Comparison is done on the bare value below.
POSSIBLE_MATCH_THRESHOLD = 0.85

# Short, generic game names fuzzy-match each other indiscriminately and are
# never redirect-variants of one another, so they're excluded from CASE 8.
_POSSIBLE_MATCH_TYPES = {"website", "telegram"}


@dataclass(slots=True)
class DecisionResult:
    indicator: Indicator
    is_new_indicator: bool
    possible_matches: list[tuple[Indicator, float]] = field(default_factory=list)


def resolve_indicator(
    session: Session, *, indicator_type: str, normalized_value: str, raw_value: str,
    row_status_hint: str | None,
) -> DecisionResult:
    """Run one normalized indicator through Cases 1-5 and return the
    Indicator row it now belongs to (existing or freshly created)."""

    existing = session.scalar(
        select(Indicator).where(
            Indicator.indicator_type == indicator_type, Indicator.normalized_value == normalized_value
        )
    )

    if existing is None:
        return _handle_new_indicator(session, indicator_type, normalized_value, raw_value)

    _add_raw_example(existing, raw_value)

    if existing.primary_report_id is not None:
        # CASE 2: a primary report already exists -> reuse it, no new work.
        existing.coverage_status = COVERAGE_REUSED
        return DecisionResult(existing, is_new_indicator=False)

    if existing.coverage_status == COVERAGE_NEEDS_REVERIFICATION or _is_not_available(existing):
        # CASE 4: previously Not Available — recent enough to reuse, or
        # stale enough to need a fresh look.
        if _needs_reverification(existing):
            existing.coverage_status = COVERAGE_NEEDS_REVERIFICATION
        # else: recent enough — leave coverage_status as-is (reused as previous result).
        return DecisionResult(existing, is_new_indicator=False)

    related_report_id = _find_related_report(session, indicator_type, normalized_value, exclude_primary_of=existing)
    if related_report_id is not None:
        # CASE 3: mentioned inside another report, but nothing is primarily
        # about this indicator yet — surface it, never auto-create a report.
        existing.coverage_status = COVERAGE_RELATED_REPORT_FOUND
        _add_coverage(session, existing.id, related_report_id, COVERAGE_RELATIONSHIP_RELATED)
        return DecisionResult(existing, is_new_indicator=False)

    # CASE 5: indicator exists, nothing linkable yet.
    existing.coverage_status = COVERAGE_PENDING_MAPPING
    return DecisionResult(existing, is_new_indicator=False)


def _handle_new_indicator(
    session: Session, indicator_type: str, normalized_value: str, raw_value: str
) -> DecisionResult:
    indicator = Indicator(
        indicator_type=indicator_type,
        normalized_value=normalized_value,
        raw_examples=json.dumps([raw_value]),
        coverage_status=COVERAGE_PENDING_MAPPING,
    )
    session.add(indicator)
    session.flush()  # assign an id before any coverage row references it

    primary_report_id = _find_primary_report(session, indicator_type, normalized_value)
    if primary_report_id is not None:
        indicator.coverage_status = COVERAGE_LINKED
        indicator.primary_report_id = primary_report_id
        _add_coverage(session, indicator.id, primary_report_id, COVERAGE_RELATIONSHIP_PRIMARY)
    else:
        related_report_id = _find_related_report(session, indicator_type, normalized_value, exclude_primary_of=None)
        if related_report_id is not None:
            indicator.coverage_status = COVERAGE_RELATED_REPORT_FOUND
            _add_coverage(session, indicator.id, related_report_id, COVERAGE_RELATIONSHIP_RELATED)
        else:
            indicator.coverage_status = COVERAGE_NEW_INVESTIGATION

    possible_matches = _find_possible_matches(session, indicator_type, normalized_value, exclude_id=indicator.id)
    return DecisionResult(indicator, is_new_indicator=True, possible_matches=possible_matches)


# --------------------------------------------------------------------- #
# Report Intelligence search (read-only)
# --------------------------------------------------------------------- #

def _find_primary_report(session: Session, indicator_type: str, normalized_value: str) -> object | None:
    """A report is 'primary' for this indicator when the indicator's own
    identifying text appears in the report's own name/filename — i.e. the
    report is *about* this target, not merely mentioning it in passing."""

    search_term = _search_term_for(indicator_type, normalized_value)
    if not search_term:
        return None
    like_term = f"%{search_term}%"
    document_id = session.scalar(
        select(ReportIntelligenceDocument.id)
        .where(
            or_(
                ReportIntelligenceDocument.report_name.ilike(like_term),
                ReportIntelligenceDocument.file_name.ilike(like_term),
            )
        )
        .order_by(ReportIntelligenceDocument.created_at.asc())
        .limit(1)
    )
    return document_id


def _find_related_report(
    session: Session, indicator_type: str, normalized_value: str, *, exclude_primary_of: Indicator | None
) -> object | None:
    """A report is merely 'related' when the target shows up in its IOC
    list or body text, without being what the report's own name is about
    (that stronger case is handled by _find_primary_report already)."""

    search_term = _search_term_for(indicator_type, normalized_value)
    if not search_term:
        return None

    ioc_document_id = session.scalar(
        select(ReportIntelligenceIoc.document_id).where(ReportIntelligenceIoc.ioc_value.ilike(f"%{search_term}%")).limit(1)
    )
    if ioc_document_id is not None:
        return ioc_document_id

    like_term = f"%{search_term}%"
    return session.scalar(
        select(ReportIntelligenceDocument.id)
        .where(ReportIntelligenceDocument.extracted_text.ilike(like_term))
        .order_by(ReportIntelligenceDocument.created_at.asc())
        .limit(1)
    )


def _search_term_for(indicator_type: str, normalized_value: str) -> str | None:
    """Strip the type prefix ('telegram:', 'game:') so the search term is
    the bare value Report Intelligence's own text would actually contain."""

    if ":" in normalized_value:
        return normalized_value.split(":", 1)[1] or None
    return normalized_value or None


def _find_possible_matches(
    session: Session, indicator_type: str, normalized_value: str, *, exclude_id: object
) -> list[tuple[Indicator, float]]:
    """CASE 8: fuzzy-similar-but-not-identical indicators (e.g. a redirect
    chain variant like 4rabet.com ~ 4ra-bet.com) are surfaced for admin
    review, never auto-merged."""

    if indicator_type not in _POSSIBLE_MATCH_TYPES:
        return []

    own_value = _search_term_for(indicator_type, normalized_value) or normalized_value
    candidates = session.scalars(
        select(Indicator).where(Indicator.indicator_type == indicator_type, Indicator.id != exclude_id)
    ).all()
    matches: list[tuple[Indicator, float]] = []
    for candidate in candidates:
        candidate_value = (
            _search_term_for(candidate.indicator_type, candidate.normalized_value) or candidate.normalized_value
        )
        score = difflib.SequenceMatcher(None, own_value, candidate_value).ratio()
        if POSSIBLE_MATCH_THRESHOLD <= score < 1.0:
            matches.append((candidate, round(score, 3)))
    return sorted(matches, key=lambda pair: -pair[1])[:5]


# --------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------- #

def _add_coverage(session: Session, indicator_id: object, report_document_id: object, relationship_type: str) -> None:
    existing = session.scalar(
        select(ReportCoverage).where(
            ReportCoverage.indicator_id == indicator_id,
            ReportCoverage.report_document_id == report_document_id,
            ReportCoverage.relationship_type == relationship_type,
        )
    )
    if existing is not None:
        return
    session.add(
        ReportCoverage(
            indicator_id=indicator_id, report_document_id=report_document_id, relationship_type=relationship_type
        )
    )


def _add_raw_example(indicator: Indicator, raw_value: str) -> None:
    try:
        examples = json.loads(indicator.raw_examples) if indicator.raw_examples else []
    except (json.JSONDecodeError, TypeError):
        examples = []
    if raw_value not in examples:
        examples.append(raw_value)
        indicator.raw_examples = json.dumps(examples[:20])  # cap — this is an audit trail, not full history


def _is_not_available(indicator: Indicator) -> bool:
    return (indicator.last_verification_status or "").lower() == "not_available"


def _needs_reverification(indicator: Indicator) -> bool:
    if indicator.last_verified_at is None:
        return True
    threshold = datetime.now(timezone.utc) - timedelta(days=REVERIFICATION_THRESHOLD_DAYS)
    last_verified = indicator.last_verified_at
    if last_verified.tzinfo is None:
        last_verified = last_verified.replace(tzinfo=timezone.utc)
    return last_verified < threshold
