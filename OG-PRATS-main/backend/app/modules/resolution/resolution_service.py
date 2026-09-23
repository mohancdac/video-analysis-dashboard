"""The Indicator Resolution Engine.

The single place resolution logic lives. Dashboard, Complaint Status,
Assignment, Exports and Analytics all consume this service rather than
each deciding independently what "covered" means.

Read-only with respect to Report Intelligence: this reads
`report_intelligence_documents` / `report_coverage` to see what already
exists, but never parses, searches, modifies or creates reports.

Resolution rules, evaluated in strict priority order:

    CASE 1  primary report linked                 -> Existing Report
    CASE 2  previously Not Available, recent      -> Not Available
    CASE 3  previously Not Available, stale       -> Needs Reverification
    CASE 6  mentioned inside another report       -> Related Report Found
    CASE 5  never seen before                     -> New Investigation
    CASE 4  exists, no report linked              -> Pending Mapping
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.complaint_indicator import ComplaintIndicator
from app.models.indicator import Indicator
from app.models.indicator_resolution import (
    RESOLUTION_EXISTING_REPORT,
    RESOLUTION_NEEDS_REVERIFICATION,
    RESOLUTION_NEW_INVESTIGATION,
    RESOLUTION_NOT_AVAILABLE,
    RESOLUTION_PENDING_MAPPING,
    RESOLUTION_RELATED_REPORT_FOUND,
    RESOLVED_TYPES,
    IndicatorResolution,
)
from app.models.investigation_target import InvestigationTarget
from app.models.report_coverage import COVERAGE_RELATIONSHIP_RELATED, ReportCoverage

logger = logging.getLogger(__name__)

REVERIFICATION_THRESHOLD_DAYS = 90

COMPLAINT_PENDING = "pending"
COMPLAINT_IN_PROGRESS = "in_progress"
COMPLAINT_PARTIALLY_COMPLETED = "partially_completed"
COMPLAINT_COMPLETED = "completed"

RESOLUTION_LABELS = {
    RESOLUTION_EXISTING_REPORT: "Existing Report",
    RESOLUTION_NEW_INVESTIGATION: "New Investigation",
    RESOLUTION_NOT_AVAILABLE: "Not Available",
    RESOLUTION_NEEDS_REVERIFICATION: "Needs Reverification",
    RESOLUTION_PENDING_MAPPING: "Pending Mapping",
    RESOLUTION_RELATED_REPORT_FOUND: "Related Report Found",
}


@dataclass(frozen=True, slots=True)
class ResolutionDecision:
    """One computed resolution, before persistence."""

    resolution_type: str
    primary_report_id: Any = None
    related_report_id: Any = None
    last_verified_at: dt.datetime | None = None
    verification_source: str | None = None
    confidence: float | None = None
    reason: str | None = None


@dataclass
class ResolutionRunSummary:
    indicators_examined: int = 0
    resolutions_created: int = 0
    resolutions_updated: int = 0
    resolutions_unchanged: int = 0
    counts_by_type: dict[str, int] = field(default_factory=dict)
    complaints_examined: int = 0
    complaints_changed: int = 0
    complaint_status_counts: dict[str, int] = field(default_factory=dict)


# --------------------------------------------------------------------- #
# Rule evaluation
# --------------------------------------------------------------------- #

def decide_resolution(
    indicator: Indicator,
    *,
    related_report_id: Any = None,
    now: dt.datetime | None = None,
) -> ResolutionDecision:
    """Apply the six resolution rules to one indicator, in priority order.

    Pure and side-effect free — takes everything it needs as arguments so
    it can be unit-tested without a database.
    """

    now = now or dt.datetime.now(dt.timezone.utc)

    # CASE 1 — a primary report is linked. Outranks everything else,
    # including a stale not-available history: the report already covers it.
    if indicator.primary_report_id is not None:
        return ResolutionDecision(
            RESOLUTION_EXISTING_REPORT,
            primary_report_id=indicator.primary_report_id,
            last_verified_at=indicator.last_verified_at,
            verification_source="indicator_registry",
            confidence=1.0,
            reason="A primary report is already linked to this indicator.",
        )

    # CASE 2 / CASE 3 — previously marked Not Available.
    if (indicator.last_verification_status or "").lower() == "not_available":
        if _is_stale(indicator.last_verified_at, now=now):
            return ResolutionDecision(
                RESOLUTION_NEEDS_REVERIFICATION,
                last_verified_at=indicator.last_verified_at,
                verification_source="historical_register",
                confidence=0.5,
                reason=(
                    "Previously unavailable; last verification is older than "
                    f"{REVERIFICATION_THRESHOLD_DAYS} days (or was never recorded)."
                ),
            )
        return ResolutionDecision(
            RESOLUTION_NOT_AVAILABLE,
            last_verified_at=indicator.last_verified_at,
            verification_source="historical_register",
            confidence=0.9,
            reason="Confirmed unavailable, and the verification is still recent.",
        )

    # CASE 6 — appears inside a report that is primarily about something else.
    if related_report_id is not None:
        return ResolutionDecision(
            RESOLUTION_RELATED_REPORT_FOUND,
            related_report_id=related_report_id,
            verification_source="report_coverage",
            confidence=0.6,
            reason="Mentioned inside an existing report that is primarily about another target.",
        )

    # CASE 5 — never investigated before.
    if indicator.coverage_status == RESOLUTION_NEW_INVESTIGATION:
        return ResolutionDecision(
            RESOLUTION_NEW_INVESTIGATION,
            verification_source="indicator_registry",
            confidence=1.0,
            reason="No prior investigation of this indicator exists.",
        )

    # CASE 4 — exists, but nothing is linked yet.
    return ResolutionDecision(
        RESOLUTION_PENDING_MAPPING,
        verification_source="indicator_registry",
        confidence=0.4,
        reason="Indicator is known, but no report has been linked to it yet.",
    )


def _is_stale(last_verified_at: dt.datetime | None, *, now: dt.datetime) -> bool:
    """An unrecorded verification date cannot be shown to be recent, so it
    is treated as stale and must be re-checked."""

    if last_verified_at is None:
        return True
    if last_verified_at.tzinfo is None:
        last_verified_at = last_verified_at.replace(tzinfo=dt.timezone.utc)
    return last_verified_at < now - dt.timedelta(days=REVERIFICATION_THRESHOLD_DAYS)


# --------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------- #

def resolve_all(session: Session, *, recalculate_complaints: bool = True) -> ResolutionRunSummary:
    """Compute and persist exactly one resolution for every indicator, then
    (optionally) re-derive every complaint's status from those resolutions.

    Idempotent — re-running produces the same rows, updating in place.
    """

    summary = ResolutionRunSummary()
    now = dt.datetime.now(dt.timezone.utc)

    related_by_indicator = {
        indicator_id: report_id
        for indicator_id, report_id in session.execute(
            select(ReportCoverage.indicator_id, ReportCoverage.report_document_id).where(
                ReportCoverage.relationship_type == COVERAGE_RELATIONSHIP_RELATED
            )
        ).all()
    }

    existing_by_indicator = {
        resolution.indicator_id: resolution
        for resolution in session.scalars(select(IndicatorResolution)).all()
    }

    for indicator in session.scalars(select(Indicator)).all():
        summary.indicators_examined += 1
        decision = decide_resolution(
            indicator, related_report_id=related_by_indicator.get(indicator.id), now=now
        )
        summary.counts_by_type[decision.resolution_type] = (
            summary.counts_by_type.get(decision.resolution_type, 0) + 1
        )

        resolution = existing_by_indicator.get(indicator.id)
        if resolution is None:
            session.add(
                IndicatorResolution(
                    indicator_id=indicator.id,
                    resolution_type=decision.resolution_type,
                    primary_report_id=decision.primary_report_id,
                    related_report_id=decision.related_report_id,
                    last_verified_at=decision.last_verified_at,
                    verification_source=decision.verification_source,
                    confidence=decision.confidence,
                    reason=decision.reason,
                    resolved_by="resolution_engine",
                    resolved_at=now,
                    auto_resolved=True,
                )
            )
            summary.resolutions_created += 1
            continue

        changed = (
            resolution.resolution_type != decision.resolution_type
            or resolution.primary_report_id != decision.primary_report_id
            or resolution.related_report_id != decision.related_report_id
        )
        if changed:
            resolution.resolution_type = decision.resolution_type
            resolution.primary_report_id = decision.primary_report_id
            resolution.related_report_id = decision.related_report_id
            resolution.last_verified_at = decision.last_verified_at
            resolution.verification_source = decision.verification_source
            resolution.confidence = decision.confidence
            resolution.reason = decision.reason
            resolution.resolved_by = "resolution_engine"
            resolution.resolved_at = now
            resolution.auto_resolved = True
            summary.resolutions_updated += 1
        else:
            summary.resolutions_unchanged += 1

    session.flush()

    if recalculate_complaints:
        _recalculate_all_complaint_statuses(session, summary)

    session.commit()
    return summary


# --------------------------------------------------------------------- #
# Complaint status derivation
# --------------------------------------------------------------------- #

def derive_complaint_status(work_item_statuses: list[str]) -> str | None:
    """Derive a complaint's status directly from its Work Items' own
    `status` field (pending/in_progress/completed/not_available) — this
    is the single source of truth for complaint status; nothing about
    Report Intelligence, indicator resolution, or availability detection
    is consulted here.

        no Work Items                        -> None (leave alone)
        all Not Available                    -> Not Available
        all Completed (and only Completed)   -> Completed
        some Completed, not all               -> Partially Completed
          (this includes a Completed + Not Available mix — that is NOT
          "fully completed", since Not Available items still didn't reach
          a genuine investigation outcome)
        no Completed, but some In Progress    -> In Progress
        no Completed, nothing started yet     -> Pending
    """

    if not work_item_statuses:
        return None

    total = len(work_item_statuses)
    completed = sum(1 for s in work_item_statuses if s == "completed")
    # Restricted counts as Not Available for COMPLAINT-level status only.
    # Both are resolved outcomes needing no report, so neither should leave
    # a complaint looking like it still has outstanding work. Deliberately
    # NOT a new complaint status: a complaint containing one explicit
    # channel among four legitimate targets is not itself "restricted",
    # and the Work Item keeps its own distinct status and count.
    not_available = sum(1 for s in work_item_statuses if s in ("not_available", "restricted"))
    in_progress = sum(1 for s in work_item_statuses if s == "in_progress")

    if not_available == total:
        return "not_available"
    if completed == total:
        return COMPLAINT_COMPLETED
    if completed > 0:
        return COMPLAINT_PARTIALLY_COMPLETED
    if in_progress > 0:
        return COMPLAINT_IN_PROGRESS
    return COMPLAINT_PENDING


def complaint_status_for(session: Session, complaint_id: Any) -> str | None:
    """The status one complaint should hold, derived from its Work Items'
    own status field. Used by the complaints repository on every write —
    this is the single place complaint status is computed; nothing else
    should reimplement this logic."""

    from app.models.investigation_target import TOP_LEVEL_ONLY, InvestigationTarget as _Target

    # No special-casing here any more. An Admin's decision lives in
    # complaints.manual_status_override, not in `status`, so deriving
    # `status` can never overwrite it -- see status_service.display_status.

    # Sub-work-items (websites discovered inside a Telegram channel's
    # evidence) are excluded: they are evidence records an analyst may
    # never choose to investigate, so leaving them in would pin a
    # complaint at "Pending" forever after its real Work Items are done.
    statuses = session.scalars(
        select(_Target.status).where(
            _Target.complaint_id == complaint_id, _Target.deleted_at.is_(None), TOP_LEVEL_ONLY,
        )
    ).all()
    return derive_complaint_status(list(statuses))


@dataclass
class ComplaintStatusRecalcSummary:
    complaints_examined: int = 0
    complaints_changed: int = 0
    skipped_no_targets: int = 0
    resulting_counts: dict[str, int] = field(default_factory=dict)
    changes: list[tuple[str, str, str]] = field(default_factory=list)


def recalculate_all_complaint_statuses(session: Session, *, dry_run: bool = False) -> ComplaintStatusRecalcSummary:
    """Standalone bulk recalculation — the same single source of truth as
    every live API write (`derive_complaint_status`, based on Work Item
    status), just runnable on its own without a full indicator-resolution
    pass. Used by `recalculate_complaint_status.py` for manual/bulk
    reconciliation; normal UI operations never need to run this."""

    summary = ComplaintStatusRecalcSummary()

    targets_by_complaint: dict[Any, list[InvestigationTarget]] = {}
    for target in session.scalars(
        select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))
    ).all():
        targets_by_complaint.setdefault(target.complaint_id, []).append(target)

    for complaint in session.scalars(select(Complaint).where(Complaint.deleted_at.is_(None))).all():
        summary.complaints_examined += 1
        targets = targets_by_complaint.get(complaint.id, [])
        if not targets:
            summary.skipped_no_targets += 1
            continue

        new_status = derive_complaint_status([t.status for t in targets])
        if new_status is None:
            continue

        summary.resulting_counts[new_status] = summary.resulting_counts.get(new_status, 0) + 1
        if new_status != complaint.status:
            summary.changes.append((complaint.complaint_number, complaint.status, new_status))
            summary.complaints_changed += 1
            if not dry_run:
                complaint.status = new_status

    if dry_run:
        session.rollback()
    else:
        session.commit()
    return summary


def _recalculate_all_complaint_statuses(session: Session, summary: ResolutionRunSummary) -> None:
    targets_by_complaint: dict[Any, list[InvestigationTarget]] = {}
    for target in session.scalars(
        select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))
    ).all():
        targets_by_complaint.setdefault(target.complaint_id, []).append(target)

    for complaint in session.scalars(select(Complaint).where(Complaint.deleted_at.is_(None))).all():
        summary.complaints_examined += 1
        targets = targets_by_complaint.get(complaint.id, [])
        new_status = derive_complaint_status([t.status for t in targets])
        if new_status is None:
            continue
        summary.complaint_status_counts[new_status] = (
            summary.complaint_status_counts.get(new_status, 0) + 1
        )
        if complaint.status != new_status:
            complaint.status = new_status
            summary.complaints_changed += 1


# --------------------------------------------------------------------- #
# Dashboard figures
# --------------------------------------------------------------------- #

def resolution_dashboard_stats(session: Session) -> dict[str, Any]:
    """The Indicator Dashboard figures, all sourced from resolutions."""

    total_occurrences = session.scalar(select(func.count()).select_from(ComplaintIndicator)) or 0

    counts = {resolution_type: 0 for resolution_type in RESOLUTION_LABELS}
    for resolution_type, count in session.execute(
        select(IndicatorResolution.resolution_type, func.count())
        .group_by(IndicatorResolution.resolution_type)
    ).all():
        counts[resolution_type] = count

    unique_indicators = sum(counts.values())

    return {
        "unique_indicators": unique_indicators,
        "duplicate_occurrences": max(0, total_occurrences - unique_indicators),
        "existing_reports": counts[RESOLUTION_EXISTING_REPORT],
        "new_investigations": counts[RESOLUTION_NEW_INVESTIGATION],
        "not_available": counts[RESOLUTION_NOT_AVAILABLE],
        "needs_reverification": counts[RESOLUTION_NEEDS_REVERIFICATION],
        "pending_mapping": counts[RESOLUTION_PENDING_MAPPING],
        "related_reports": counts[RESOLUTION_RELATED_REPORT_FOUND],
        "top_repeated_targets": _top_repeated(session, indicator_type=None),
        "top_repeated_telegram": _top_repeated(session, indicator_type="telegram"),
        "top_repeated_websites": _top_repeated(session, indicator_type="website"),
    }


def _top_repeated(session: Session, *, indicator_type: str | None, limit: int = 10) -> list[dict[str, Any]]:
    """Most-repeated indicators, each tagged with its resolution — this is
    what makes the duplicate rule visible: an indicator in 18 complaints
    with a linked report shows Existing Report, not 18 pending items."""

    complaint_count = func.count(func.distinct(ComplaintIndicator.complaint_id)).label("complaint_count")
    statement = (
        select(Indicator.indicator_type, Indicator.normalized_value,
               IndicatorResolution.resolution_type, complaint_count)
        .select_from(Indicator)
        .join(ComplaintIndicator, ComplaintIndicator.indicator_id == Indicator.id)
        .outerjoin(IndicatorResolution, IndicatorResolution.indicator_id == Indicator.id)
        .group_by(Indicator.id, Indicator.indicator_type, Indicator.normalized_value,
                  IndicatorResolution.resolution_type)
        .having(func.count(func.distinct(ComplaintIndicator.complaint_id)) > 1)
        .order_by(complaint_count.desc())
        .limit(limit)
    )
    if indicator_type is not None:
        statement = statement.where(Indicator.indicator_type == indicator_type)

    return [
        {
            "indicator_type": row[0],
            "normalized_value": row[1],
            "resolution_type": row[2],
            "resolution_label": RESOLUTION_LABELS.get(row[2], "Unresolved"),
            "complaint_count": row[3],
        }
        for row in session.execute(statement).all()
    ]
