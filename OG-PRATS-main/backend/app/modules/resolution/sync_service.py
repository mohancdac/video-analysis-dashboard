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
class GroupReconciliation:
    """What reconciling ONE canonical-target group actually did.

    Returned by reconcile_indicator_group so both callers -- the live
    per-group sync and the historical batch backfill -- report from the
    same facts instead of each counting its own way.
    """

    indicator_id: UUID
    canonical_target: str
    platform: str
    member_count: int
    # no_resolution | conflict | completed | not_available
    resolution: str
    affected_complaint_ids: set[UUID] = field(default_factory=set)
    work_items_updated: int = 0
    statuses_changed: int = 0
    report_associations_created: int = 0
    members_already_correct: int = 0
    members_skipped_admin_locked: int = 0
    conflict_detail: str | None = None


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
    # --- Added for the historical backfill's operator-facing summary. --- #
    work_items_already_correct: int = 0
    report_associations_created: int = 0
    statuses_updated: int = 0
    work_items_skipped_admin_locked: int = 0
    errors: int = 0
    error_detail: list[str] = field(default_factory=list)
    conflict_detail: list[str] = field(default_factory=list)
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


def reconcile_indicator_group(
    session: Session, indicator_id: UUID, *,
    exclude_target_id: UUID | None = None,
    members: list[InvestigationTarget] | None = None,
    report_by_target_id: dict[UUID, UUID] | None = None,
) -> GroupReconciliation:
    """THE propagation implementation. One canonical-target group, one set
    of rules, both callers.

    Used by sync_one_indicator_group (live, one group at a time, called on
    every status change and on report ingestion) and by
    sync_exact_match_resolutions (the historical batch backfill). They were
    previously two hand-written copies of this loop, which is exactly how
    the live path and the backfill drift into disagreeing about what a
    duplicate is.

    The rules, unchanged from both originals:
      * Strongest confirmed outcome in the group wins
        (completed+report > completed > not_available > pending).
      * A group whose best outcome is still Pending is left alone -- there
        is nothing confirmed to propagate.
      * Two occurrences tied at the top but backed by DIFFERENT reports is
        a genuine conflict: the whole group is left untouched and
        reported, never guessed at.
      * classification_source='admin' is a lock -- a person decided that
        row deliberately and synchronization never overrides it.
      * A member already at the winning outcome is left alone.
      * The report is ASSOCIATED (a work_item_reports row pointing at the
        existing report_document_id), never copied: one stored file, one
        report record, many associations. No ReportLink is ever created
        here, which is what keeps Analyst Performance counting one real
        submission as one report.

    Purely a database reconciliation: nothing in this path contacts the
    Telegram Scraper, the Evidence API, the Web Scraper, the Web
    Investigator, or re-verification, and it never creates an external job.

    `exclude_target_id` is the Work Item whose own edit triggered this. It
    still counts toward the group's strongest outcome (so its result
    propagates OUT), it is simply never overwritten by the propagation it
    caused -- otherwise an analyst's own edit could be reverted a moment
    later by a sibling occurrence.

    `members` / `report_by_target_id` let the batch caller pass rows it has
    already loaded, so a full-database run stays two queries rather than
    two per group. Omitted, they are loaded here.
    """

    if members is None:
        members = list(session.scalars(
            select(InvestigationTarget).where(
                InvestigationTarget.indicator_id == indicator_id, InvestigationTarget.deleted_at.is_(None),
            )
        ).all())

    indicator = session.get(Indicator, indicator_id)
    result = GroupReconciliation(
        indicator_id=indicator_id,
        canonical_target=indicator.normalized_value if indicator else str(indicator_id),
        platform=members[0].platform if members else "",
        member_count=len(members),
        resolution="no_resolution",
    )

    if len(members) < 2:
        return result

    if report_by_target_id is None:
        report_by_target_id = {
            row.investigation_target_id: row.report_document_id
            for row in session.scalars(
                select(WorkItemReport).where(
                    WorkItemReport.investigation_target_id.in_([m.id for m in members])
                )
            ).all()
        }

    strengths = [(_strength(m, m.id in report_by_target_id), m) for m in members]
    max_strength = max(s for s, _ in strengths)
    if max_strength == _STRENGTH_PENDING:
        return result

    strongest_members = [m for s, m in strengths if s == max_strength]

    winning_report_id: UUID | None = None
    if max_strength == _STRENGTH_COMPLETED_WITH_REPORT:
        winning_report_ids = {report_by_target_id.get(m.id) for m in strongest_members}
        if len(winning_report_ids) > 1:
            result.resolution = "conflict"
            result.conflict_detail = (
                f"{result.canonical_target} ({result.platform}): "
                f"{len(winning_report_ids)} different reports across "
                f"{len(strongest_members)} equally-resolved occurrences - left untouched for manual review."
            )
            return result
        winning_report_id = next(iter(winning_report_ids))

    target_status = "completed" if max_strength >= _STRENGTH_COMPLETED_NO_REPORT else "not_available"
    result.resolution = target_status

    for member in members:
        if member.id == exclude_target_id:
            continue
        if member.classification_source == SOURCE_ADMIN:
            result.members_skipped_admin_locked += 1
            continue
        if member.status == "restricted":
            # A person ruled this occurrence explicit. Propagating another
            # occurrence's report onto it would silently undo that, and
            # would re-admit an explicit target into the workflow through
            # the back door. Treated as locked, like an Admin correction.
            result.members_skipped_admin_locked += 1
            continue
        if _strength(member, member.id in report_by_target_id) == max_strength:
            result.members_already_correct += 1
            continue

        changed = False
        if member.status != target_status:
            member.status = target_status
            result.statuses_changed += 1
            changed = True

        if winning_report_id is not None and member.id not in report_by_target_id:
            # Checked before inserting, so a second run of the backfill
            # adds nothing -- this is what makes the whole operation
            # idempotent at the association level.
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
                result.report_associations_created += 1
                changed = True
            report_by_target_id[member.id] = winning_report_id

        if changed:
            result.work_items_updated += 1
            result.affected_complaint_ids.add(member.complaint_id)

    session.flush()
    return result


def sync_one_indicator_group(session: Session, indicator_id: UUID, *, exclude_target_id: UUID | None = None) -> set[UUID]:
    """Live propagation for exactly one indicator group -- called
    synchronously by update_target, set_target_report_reference,
    mark_complaint_not_available, upsert_report_link and report ingestion,
    so a linked occurrence on another complaint picks up a change
    immediately rather than waiting for the batch backfill to run.

    A thin wrapper over reconcile_indicator_group; returns just the
    affected complaint IDs, which is all its callers have ever used.
    """

    return reconcile_indicator_group(
        session, indicator_id, exclude_target_id=exclude_target_id,
    ).affected_complaint_ids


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


def sync_exact_match_resolutions(
    session: Session, *, dry_run: bool = False, batch_size: int | None = None,
) -> SyncSummary:
    """The historical backfill: reconcile EVERY canonical-target group in
    the database in one pass.

    Repairs records created before live synchronization existed -- an
    occurrence left Pending on one complaint while the identical target
    was investigated and reported on under another.

    Runs the SAME reconcile_indicator_group the live path runs, once per
    group, so historical data and new data end up under one set of rules
    rather than two implementations that quietly disagree.

    dry_run rolls the whole transaction back at the end, so a preview
    writes nothing at all while still reporting exactly what it would have
    done. batch_size commits every N groups when applying, so a large
    database is not reconciled inside one enormous transaction; each batch
    is atomic on its own. Batching is ignored during a dry run, which must
    never commit anything.

    Never contacts an external service, never creates an external job,
    never triggers re-verification, never creates a report or a ReportLink,
    and never deletes anything. It only associates existing reports and
    updates statuses.
    """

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
    pending_batch_ids: set[UUID] = set(auto_match_complaint_ids)
    groups_since_commit = 0

    for indicator_id, members in groups.items():
        if len(members) < 2:
            continue
        summary.exact_match_groups += 1

        try:
            result = reconcile_indicator_group(
                session, indicator_id, members=members, report_by_target_id=report_by_target_id,
            )
        except Exception as exc:  # noqa: BLE001 - one bad group must never abort the whole backfill
            summary.errors += 1
            summary.error_detail.append(f"indicator {indicator_id}: {exc}")
            continue

        outcome = GroupOutcome(
            canonical_target=result.canonical_target, platform=result.platform,
            original_complaint_number=complaint_numbers.get(members[0].complaint_id),
            member_complaint_numbers=[complaint_numbers.get(m.complaint_id, "?") for m in members],
            resolution="no_change" if result.resolution == "no_resolution" else result.resolution,
            updated_count=result.work_items_updated,
        )

        if result.resolution == "conflict":
            outcome.resolution = "needs_manual_review"
            summary.groups_needing_manual_review += 1
            if result.conflict_detail:
                summary.conflict_detail.append(result.conflict_detail)
            summary.group_outcomes.append(outcome)
            continue

        summary.work_items_already_correct += result.members_already_correct
        summary.work_items_skipped_admin_locked += result.members_skipped_admin_locked
        summary.report_associations_created += result.report_associations_created
        summary.statuses_updated += result.statuses_changed
        summary.work_items_updated += result.work_items_updated
        if result.resolution == "completed":
            summary.work_items_marked_completed += result.statuses_changed
        elif result.resolution == "not_available":
            summary.work_items_marked_not_available += result.statuses_changed

        affected_complaint_ids |= result.affected_complaint_ids
        pending_batch_ids |= result.affected_complaint_ids
        summary.group_outcomes.append(outcome)
        if result.work_items_updated > 0:
            summary.groups_synchronized += 1
        else:
            summary.groups_unchanged += 1

        groups_since_commit += 1
        if batch_size and not dry_run and groups_since_commit >= batch_size:
            _recalculate_complaints(session, pending_batch_ids, complaint_status_for)
            session.commit()
            pending_batch_ids = set()
            groups_since_commit = 0

    session.flush()
    _recalculate_complaints(session, pending_batch_ids, complaint_status_for)
    summary.complaints_recalculated = len(affected_complaint_ids)

    if dry_run:
        session.rollback()
    else:
        session.commit()

    return summary


def _recalculate_complaints(session: Session, complaint_ids: set[UUID], complaint_status_for) -> None:
    """Re-derive each affected complaint's status through the single
    canonical function -- a sibling occurrence turning Completed can
    complete ITS complaint, which is not the one that triggered the run."""

    if not complaint_ids:
        return

    complaints_by_id = {
        c.id: c for c in session.scalars(select(Complaint).where(Complaint.id.in_(complaint_ids))).all()
    }
    for complaint_id in complaint_ids:
        complaint = complaints_by_id.get(complaint_id)
        if complaint is None:
            continue
        new_status = complaint_status_for(session, complaint_id)
        if new_status is not None and new_status != complaint.status:
            complaint.status = new_status
    session.flush()
