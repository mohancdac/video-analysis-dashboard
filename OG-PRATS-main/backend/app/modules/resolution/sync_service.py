"""Global exact-match Work Item resolution synchronization.

Not a new status system: this reads and writes the exact same fields
everything else already uses (`investigation_targets.status`,
`work_item_reports`, `classification_source`). What's new is that it
looks ACROSS every complaint, not just within one, and keeps every
occurrence of the same canonical (Platform + normalized target) in sync
with whichever occurrence currently has the strongest confirmed evidence.

Matching key: Platform + Indicator.normalized_value -- the same exact,
non-fuzzy identity used everywhere else in this project (indicator_id
grouping). Two Work Items are "the same" only when they share one
Indicator row; nothing here does substring/similarity matching.

Strength ranking (weakest to strongest):
    pending < not_available < completed (no report) < completed + report

An Admin's manual correction (classification_source='admin') is a lock:
that specific Work Item is never overwritten by synchronization, exactly
like every other place in this project that already respects that flag.
When two or more Work Items in the same group tie for the strongest rank
but disagree on WHICH report backs it, that's a genuine conflict -- the
group is left untouched and reported as needing manual review, never
guessed at.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget
from app.models.work_item_report import WorkItemReport
from app.modules.complaints.bulk_entry_service import find_or_create_indicator
from app.modules.resolution.classification_service import SOURCE_ADMIN

_STRENGTH_PENDING = 0
_STRENGTH_NOT_AVAILABLE = 1
_STRENGTH_COMPLETED_NO_REPORT = 2
_STRENGTH_COMPLETED_WITH_REPORT = 3


@dataclass
class GroupOutcome:
    canonical_target: str
    platform: str
    original_complaint_number: str | None
    member_complaint_numbers: list[str]
    resolution: str
    updated_count: int = 0


@dataclass
class SyncSummary:
    total_work_items_examined: int = 0
    work_items_backfilled_with_indicator: int = 0
    exact_match_groups: int = 0
    exact_duplicate_occurrences: int = 0
    existing_report_links: int = 0
    new_report_matches: int = 0
    no_confident_report_match: int = 0
    groups_synchronized: int = 0
    groups_unchanged: int = 0
    groups_needing_manual_review: int = 0
    work_items_updated: int = 0
    work_items_marked_completed: int = 0
    work_items_marked_not_available: int = 0
    complaints_recalculated: int = 0
    group_outcomes: list[GroupOutcome] = field(default_factory=list)


def _strength(target: InvestigationTarget, has_report: bool) -> int:
    if target.status == "completed" and has_report:
        return _STRENGTH_COMPLETED_WITH_REPORT
    if target.status == "completed":
        return _STRENGTH_COMPLETED_NO_REPORT
    if target.status == "not_available":
        return _STRENGTH_NOT_AVAILABLE
    return _STRENGTH_PENDING


def _backfill_missing_indicators(session: Session, summary: SyncSummary) -> None:
    targets_missing_indicator = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.deleted_at.is_(None), InvestigationTarget.indicator_id.is_(None),
        )
    ).all()

    for target in targets_missing_indicator:
        value = target.target_url or target.target_name
        if not value or target.platform not in ("website", "telegram", "android", "ios", "other"):
            continue
        indicator = find_or_create_indicator(session, target.platform, value)
        target.indicator_id = indicator.id
        summary.work_items_backfilled_with_indicator += 1

    session.flush()


def sync_one_indicator_group(session: Session, indicator_id: UUID, *, exclude_target_id: UUID | None = None) -> set[UUID]:
    """Scoped version of the same propagation rules used by
    sync_exact_match_resolutions, for exactly one indicator group --
    called synchronously by update_target on every live status change, so
    a linked occurrence (Complaint 169) picks up a resolution change made
    on another occurrence (Complaint 162) immediately, not only when the
    batch CLI happens to run.

    `exclude_target_id`, when given, is the Work Item whose OWN edit just
    triggered this call -- update_target already set its status directly
    moments ago, from what the analyst/admin actually just entered. That
    target's new value still counts toward max_strength/strongest_members
    below (so if it just became the group's strongest result, that still
    propagates OUT to its weaker siblings, same as always) -- it's only
    ever skipped in the overwrite loop, so this call can never immediately
    revert the very edit that caused it to run. Without this, marking a
    duplicate occurrence's own Website Status back to Available got
    silently reverted to Not Available a moment later whenever another
    occurrence of the same site elsewhere was still recorded Not
    Available -- correct investigation_classification-based propagation
    behaved as an accidental "your own edit doesn't stick" bug.
    """

    targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.indicator_id == indicator_id, InvestigationTarget.deleted_at.is_(None),
        )
    ).all()
    if len(targets) < 2:
        return set()

    report_by_target_id: dict[UUID, UUID] = {
        row.investigation_target_id: row.report_document_id
        for row in session.scalars(
            select(WorkItemReport).where(WorkItemReport.investigation_target_id.in_([t.id for t in targets]))
        ).all()
    }

    strengths = [(_strength(m, m.id in report_by_target_id), m) for m in targets]
    max_strength = max(s for s, _ in strengths)
    if max_strength == _STRENGTH_PENDING:
        return set()

    strongest_members = [m for s, m in strengths if s == max_strength]

    winning_report_id = None
    if max_strength == _STRENGTH_COMPLETED_WITH_REPORT:
        winning_report_ids = {report_by_target_id.get(m.id) for m in strongest_members}
        if len(winning_report_ids) > 1:
            return set()
        winning_report_id = next(iter(winning_report_ids))

    target_status = "completed" if max_strength >= _STRENGTH_COMPLETED_NO_REPORT else "not_available"
    affected_complaint_ids: set[UUID] = set()

    for member in targets:
        if member.id == exclude_target_id:
            continue
        if member.classification_source == SOURCE_ADMIN:
            continue
        member_strength = _strength(member, member.id in report_by_target_id)
        if member_strength == max_strength:
            continue

        member.status = target_status
        if winning_report_id is not None and member.id not in report_by_target_id:
            existing = session.scalar(
                select(WorkItemReport).where(
                    WorkItemReport.investigation_target_id == member.id,
                    WorkItemReport.report_document_id == winning_report_id,
                )
            )
            if existing is None:
                session.add(
                    WorkItemReport(
                        investigation_target_id=member.id, report_document_id=winning_report_id,
                        attachment_type="existing",
                        notes="Auto-synchronized: exact canonical match to an already-resolved Work Item.",
                    )
                )
        affected_complaint_ids.add(member.complaint_id)

    session.flush()
    return affected_complaint_ids


def _auto_match_report_intelligence(
    session: Session, groups: dict[UUID, list[InvestigationTarget]], report_by_target_id: dict[UUID, UUID], summary: SyncSummary,
) -> set[UUID]:
    """For every exact-match group with NO existing linked report at all
    (regardless of current status — a confirmed report is stronger
    evidence than an old Not Available, per the explicit conflict rule),
    search Report Intelligence using the same true-exact tiers
    resolve_new_work_item already uses at creation time. Applies even to
    single-occurrence groups, since this is about finding a report for a
    Work Item that doesn't have one yet, not about propagating between
    occurrences. Never the 'probable filename' substring tier — that is
    never confident enough to auto-link here. Returns the set of affected
    complaint IDs, since single-occurrence groups are never touched by
    the main propagation loop below and would otherwise never get their
    complaint status recalculated."""

    from app.modules.resolution.report_matching_service import (
        MATCH_EXACT_TARGET,
        MATCH_INDICATOR_RELATIONSHIP,
        MATCH_IOC_EXACT,
        find_match,
        materialize_match,
    )

    true_exact_tiers = frozenset({MATCH_INDICATOR_RELATIONSHIP, MATCH_EXACT_TARGET, MATCH_IOC_EXACT})
    affected_complaint_ids: set[UUID] = set()

    for indicator_id, members in groups.items():
        if any(m.id in report_by_target_id for m in members):
            continue  # this group already has a report somewhere — nothing to search for

        # An admin-locked member is never overridden, but other members of
        # the SAME group may still receive a newly-found report — only
        # skip the search entirely if EVERY member is locked.
        candidates = [m for m in members if m.classification_source != SOURCE_ADMIN]
        if not candidates:
            continue

        representative = candidates[0]
        indicator = session.get(Indicator, indicator_id)
        if indicator is None:
            continue

        outcome = find_match(session, representative, indicator)
        if outcome.match_type not in true_exact_tiers:
            summary.no_confident_report_match += 1
            continue

        materialize_match(session, representative, outcome)
        representative.status = "completed"
        session.flush()

        linked_report_id = session.scalar(
            select(WorkItemReport.report_document_id).where(
                WorkItemReport.investigation_target_id == representative.id
            )
        )
        if linked_report_id is not None:
            report_by_target_id[representative.id] = linked_report_id
            summary.new_report_matches += 1
            affected_complaint_ids.add(representative.complaint_id)

    return affected_complaint_ids


def sync_exact_match_resolutions(session: Session, *, dry_run: bool = False) -> SyncSummary:
    from app.modules.resolution.resolution_service import complaint_status_for

    summary = SyncSummary()
    _backfill_missing_indicators(session, summary)

    targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.deleted_at.is_(None), InvestigationTarget.indicator_id.is_not(None),
        )
    ).all()
    summary.total_work_items_examined = len(targets)

    groups: dict[UUID, list[InvestigationTarget]] = {}
    for target in targets:
        groups.setdefault(target.indicator_id, []).append(target)

    report_by_target_id: dict[UUID, UUID] = {
        row.investigation_target_id: row.report_document_id
        for row in session.scalars(
            select(WorkItemReport).where(WorkItemReport.investigation_target_id.in_([t.id for t in targets]))
        ).all()
    }
    summary.existing_report_links = len(report_by_target_id)
    summary.exact_duplicate_occurrences = sum(len(m) - 1 for m in groups.values() if len(m) > 1)

    auto_match_complaint_ids = _auto_match_report_intelligence(session, groups, report_by_target_id, summary)

    complaint_numbers = {c.id: c.complaint_number for c in session.scalars(select(Complaint)).all()}
    affected_complaint_ids: set[UUID] = set(auto_match_complaint_ids)

    for indicator_id, members in groups.items():
        if len(members) < 2:
            continue
        summary.exact_match_groups += 1

        indicator = session.get(Indicator, indicator_id)
        canonical_name = indicator.normalized_value if indicator else str(indicator_id)
        platform = members[0].platform

        strengths = [(_strength(m, m.id in report_by_target_id), m) for m in members]
        max_strength = max(s for s, _ in strengths)
        strongest_members = [m for s, m in strengths if s == max_strength]

        outcome = GroupOutcome(
            canonical_target=canonical_name, platform=platform,
            original_complaint_number=complaint_numbers.get(strongest_members[0].complaint_id),
            member_complaint_numbers=[complaint_numbers.get(m.complaint_id, "?") for m in members],
            resolution="no_change",
        )

        if max_strength == _STRENGTH_PENDING:
            summary.groups_unchanged += 1
            summary.group_outcomes.append(outcome)
            continue

        if max_strength == _STRENGTH_COMPLETED_WITH_REPORT:
            winning_report_ids = {report_by_target_id.get(m.id) for m in strongest_members}
            if len(winning_report_ids) > 1:
                outcome.resolution = "needs_manual_review"
                summary.groups_needing_manual_review += 1
                summary.group_outcomes.append(outcome)
                continue
            winning_report_id = next(iter(winning_report_ids))
        else:
            winning_report_id = None

        target_status = "completed" if max_strength >= _STRENGTH_COMPLETED_NO_REPORT else "not_available"
        updated = 0

        for member in members:
            if member.classification_source == SOURCE_ADMIN:
                continue
            member_strength = _strength(member, member.id in report_by_target_id)
            if member_strength == max_strength:
                continue

            member.status = target_status
            if winning_report_id is not None and member.id not in report_by_target_id:
                existing = session.scalar(
                    select(WorkItemReport).where(
                        WorkItemReport.investigation_target_id == member.id,
                        WorkItemReport.report_document_id == winning_report_id,
                    )
                )
                if existing is None:
                    session.add(
                        WorkItemReport(
                            investigation_target_id=member.id, report_document_id=winning_report_id,
                            attachment_type="existing",
                            notes="Auto-synchronized: exact canonical match to an already-resolved Work Item.",
                        )
                    )
                report_by_target_id[member.id] = winning_report_id
            updated += 1
            affected_complaint_ids.add(member.complaint_id)
            if target_status == "completed":
                summary.work_items_marked_completed += 1
            else:
                summary.work_items_marked_not_available += 1

        outcome.resolution = target_status
        outcome.updated_count = updated
        summary.group_outcomes.append(outcome)
        summary.work_items_updated += updated
        if updated > 0:
            summary.groups_synchronized += 1
        else:
            summary.groups_unchanged += 1

    session.flush()
    complaints_by_id = {c.id: c for c in session.scalars(select(Complaint)).all()}
    for complaint_id in affected_complaint_ids:
        complaint = complaints_by_id.get(complaint_id)
        if complaint is None:
            continue
        new_status = complaint_status_for(session, complaint_id)
        if new_status is not None and new_status != complaint.status:
            complaint.status = new_status
    summary.complaints_recalculated = len(affected_complaint_ids)

    if dry_run:
        session.rollback()
    else:
        session.commit()

    return summary
