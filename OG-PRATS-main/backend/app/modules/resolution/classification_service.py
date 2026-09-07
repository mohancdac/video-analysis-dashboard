"""Per-Work-Item duplicate/original classification.

Distinct from (and complementary to) `resolution_service.py`, which decides
Indicator-level coverage shared across every complaint referencing that
indicator. THIS module decides, for each individual Work Item, which of
five states it's in — and critically, WHICH SPECIFIC Work Item it is a
duplicate of, always resolved to the ultimate original (never chained: a
duplicate of a duplicate still points directly at the root).

An Admin's manual correction (classification_source='admin') is always
authoritative and is never overwritten by a later run of this engine.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.investigation_target import InvestigationTarget
from app.models.report_link import ReportLink
from app.models.work_item_report import WorkItemReport

CLASSIFICATION_ORIGINAL = "original"
CLASSIFICATION_DUPLICATE = "duplicate"
CLASSIFICATION_PREVIOUSLY_NOT_AVAILABLE = "previously_not_available"
CLASSIFICATION_NEW_INVESTIGATION = "new_investigation"
CLASSIFICATION_PENDING_MAPPING = "pending_mapping"

SOURCE_AUTO = "auto"
SOURCE_ADMIN = "admin"

# A duplicate occurrence is "resolved" for complaint-status/dashboard
# purposes in the same two cases a directly-investigated target is:
# it reused an existing report, or it was confirmed unavailable.
RESOLVED_CLASSIFICATIONS = frozenset({CLASSIFICATION_DUPLICATE, CLASSIFICATION_PREVIOUSLY_NOT_AVAILABLE})


@dataclass
class ClassificationRunSummary:
    work_items_examined: int = 0
    classified: int = 0
    skipped_admin_locked: int = 0
    counts_by_classification: dict[str, int] = field(default_factory=dict)
    duplicate_occurrences: int = 0  # excludes originals — matches the dashboard's "Duplicate Occurrences"


def classify_all_work_items(session: Session) -> ClassificationRunSummary:
    """Classify every active Work Item. Idempotent and safe to re-run —
    Admin-corrected rows (classification_source='admin') are always
    skipped, so a re-run can never undo a manual correction."""

    summary = ClassificationRunSummary()

    targets = session.scalars(
        select(InvestigationTarget)
        .where(InvestigationTarget.deleted_at.is_(None))
        .order_by(InvestigationTarget.created_at.asc())
    ).all()
    summary.work_items_examined = len(targets)

    groups: dict[Any, list[InvestigationTarget]] = {}
    unlinked: list[InvestigationTarget] = []
    for target in targets:
        if target.indicator_id is None:
            unlinked.append(target)
        else:
            groups.setdefault(target.indicator_id, []).append(target)

    has_report_by_target_id = _targets_with_a_report(session, targets)

    for group in groups.values():
        _classify_group(group, has_report_by_target_id, summary)

    for target in unlinked:
        if target.classification_source == SOURCE_ADMIN:
            summary.skipped_admin_locked += 1
            continue
        _apply(target, CLASSIFICATION_PENDING_MAPPING, None, summary)

    session.flush()
    from app.modules.resolution.resolution_service import recalculate_all_complaint_statuses

    recalculate_all_complaint_statuses(session, dry_run=False)
    return summary


def _classify_group(
    group: list[InvestigationTarget], has_report_by_target_id: set, summary: ClassificationRunSummary
) -> None:
    if len(group) == 1:
        target = group[0]
        if target.classification_source == SOURCE_ADMIN:
            summary.skipped_admin_locked += 1
            return
        _apply(target, CLASSIFICATION_NEW_INVESTIGATION, None, summary)
        return

    # The earliest occurrence is always the original — UNLESS an Admin has
    # explicitly designated a different one as original for this indicator,
    # in which case that Admin choice is respected instead.
    admin_original = next(
        (t for t in group if t.classification_source == SOURCE_ADMIN and t.investigation_classification == CLASSIFICATION_ORIGINAL),
        None,
    )
    original = admin_original or group[0]

    if original.classification_source != SOURCE_ADMIN:
        _apply(original, CLASSIFICATION_ORIGINAL, None, summary)
    else:
        summary.skipped_admin_locked += 1
        summary.counts_by_classification[CLASSIFICATION_ORIGINAL] = (
            summary.counts_by_classification.get(CLASSIFICATION_ORIGINAL, 0) + 1
        )

    original_has_report = original.id in has_report_by_target_id
    original_is_not_available = original.status == "not_available"

    for target in group:
        if target.id == original.id:
            continue
        if target.classification_source == SOURCE_ADMIN:
            summary.skipped_admin_locked += 1
            summary.duplicate_occurrences += 1
            continue

        if original_is_not_available and not original_has_report:
            _apply(target, CLASSIFICATION_PREVIOUSLY_NOT_AVAILABLE, original.id, summary)
        else:
            _apply(target, CLASSIFICATION_DUPLICATE, original.id, summary)
            if original_has_report:
                # Genuinely resolved — materialize into `status`, the one
                # field complaint status is derived from (Test 7).
                target.status = "completed"
        summary.duplicate_occurrences += 1


def _apply(
    target: InvestigationTarget, classification: str, duplicate_of_target_id: Any, summary: ClassificationRunSummary
) -> None:
    target.investigation_classification = classification
    target.duplicate_of_target_id = duplicate_of_target_id
    target.classification_source = SOURCE_AUTO
    summary.classified += 1
    summary.counts_by_classification[classification] = summary.counts_by_classification.get(classification, 0) + 1


def _targets_with_a_report(session: Session, targets: list[InvestigationTarget]) -> set:
    target_ids = [t.id for t in targets]
    if not target_ids:
        return set()
    from_report_links = set(
        session.scalars(
            select(ReportLink.investigation_target_id).where(ReportLink.investigation_target_id.in_(target_ids))
        ).all()
    )
    from_work_item_reports = set(
        session.scalars(
            select(WorkItemReport.investigation_target_id).where(
                WorkItemReport.investigation_target_id.in_(target_ids)
            )
        ).all()
    )
    return from_report_links | from_work_item_reports


def resolve_original_report(session: Session, target: InvestigationTarget) -> Any | None:
    """The report_document_id a duplicate/previously-not-available Work Item
    should display — inherited from its original, never stored twice as a
    separate Report Intelligence record."""

    if target.duplicate_of_target_id is None:
        return None
    return session.scalar(
        select(WorkItemReport.report_document_id).where(
            WorkItemReport.investigation_target_id == target.duplicate_of_target_id
        )
    )


def apply_admin_classification(
    session: Session,
    target: InvestigationTarget,
    *,
    classification: str,
    duplicate_of_target_id: Any | None,
) -> None:
    """An Admin's manual correction — always resolved to the ULTIMATE
    original (never chained), and always authoritative going forward."""

    resolved_duplicate_of = duplicate_of_target_id
    if classification in RESOLVED_CLASSIFICATIONS and duplicate_of_target_id is not None:
        pointed_at = session.get(InvestigationTarget, duplicate_of_target_id)
        if pointed_at is not None and pointed_at.duplicate_of_target_id is not None:
            # The Admin pointed at something that is itself a duplicate —
            # resolve to ITS original instead, so no chain is ever created.
            resolved_duplicate_of = pointed_at.duplicate_of_target_id

    target.investigation_classification = classification
    target.duplicate_of_target_id = resolved_duplicate_of if classification in RESOLVED_CLASSIFICATIONS else None
    target.classification_source = SOURCE_ADMIN

    if classification in RESOLVED_CLASSIFICATIONS and resolved_duplicate_of is not None:
        # Inherit the original's report reference, if any — never a new
        # Report Intelligence record, just another reference to the same one.
        report_id = session.scalar(
            select(WorkItemReport.report_document_id).where(
                WorkItemReport.investigation_target_id == resolved_duplicate_of
            )
        )
        if report_id is not None:
            existing = session.scalar(
                select(WorkItemReport).where(
                    WorkItemReport.investigation_target_id == target.id,
                    WorkItemReport.report_document_id == report_id,
                )
            )
            if existing is None:
                session.add(
                    WorkItemReport(
                        investigation_target_id=target.id, report_document_id=report_id, attachment_type="existing",
                    )
                )
            # A duplicate genuinely linked to an existing report is resolved
            # — materialize this into `status` (the single field complaint
            # status is derived from) rather than requiring the complaint
            # calculation to separately understand classification. Never
            # applies to 'previously_not_available', which never has a
            # report_id here — that case must stay untouched, pending
            # reverification, not auto-completed.
            target.status = "completed"
