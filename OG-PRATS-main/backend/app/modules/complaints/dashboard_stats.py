"""Operational statistics for the Complaint Dashboard.

Everything here is computed from Complaint / Work Item / Report data. The
Indicator Registry is deliberately NOT consulted — indicator/resolution
figures belong to a different layer and were confusing on this dashboard.

Nothing is hardcoded; every figure is recalculated from live rows.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget

PLATFORMS = ("website", "telegram", "android", "ios", "other")

# Work Item investigation statuses.
STATUS_COMPLETED = "completed"
STATUS_NOT_AVAILABLE = "not_available"
STATUS_RESTRICTED = "restricted"
STATUS_PENDING = "pending"

# A Work Item needs no further investigation when it is completed, when the
# analyst recorded it as Not Available (that IS a finished investigation —
# distinct from "the website is unreachable"), or when it reuses an
# existing report as a duplicate occurrence.
DASHBOARD_CATEGORY_FULLY_COMPLETED = "fully_completed"
DASHBOARD_CATEGORY_PARTIALLY_COMPLETED = "partially_completed"
DASHBOARD_CATEGORY_NOT_APPLICABLE = "not_applicable"
DASHBOARD_CATEGORY_SKIPPED = "skipped"
DASHBOARD_CATEGORY_PENDING_IN_PROGRESS = "pending_in_progress"
DASHBOARD_CATEGORY_NOT_AVAILABLE = "not_available"


def classify_complaint_for_dashboard(complaint: Complaint) -> str:
    """The exact rule the Dashboard's Complaint Overview cards use to bucket
    a complaint into one of its four categories.

    This now simply maps the complaint's own stored `status` field (set by
    resolution_service.derive_complaint_status -- the single authoritative
    place complaint status is computed) onto the Dashboard's four display
    categories. It previously recomputed its own separate classification
    from each target's status directly, which could -- and did -- disagree
    with the stored status for a Completed+Not-Available mix (the stored
    status correctly calls that "Partially Completed"; the old bespoke
    logic called it "fully_completed" instead, since it treated Not
    Available as "covered" the same as Completed). That meant a Dashboard
    card, the Complaints page filter, and the status badge shown on each
    row could each show a different answer for the same complaint.
    Deferring to the one stored value here means all three now agree by
    construction -- there is exactly one status calculation, not two.
    """

    # The DISPLAY status: an Admin override wins. A complaint overridden
    # to Completed is counted under Completed, not under the Partially
    # Completed its Work Items derive to -- and clearing the override
    # puts it straight back.
    from app.modules.complaints.status_service import display_status

    status = display_status(complaint)
    if status == "completed":
        return DASHBOARD_CATEGORY_FULLY_COMPLETED
    if status == "partially_completed":
        return DASHBOARD_CATEGORY_PARTIALLY_COMPLETED
    if status == "not_available":
        return DASHBOARD_CATEGORY_NOT_AVAILABLE
    # Administrative statuses get their OWN categories -- folding them
    # into "pending" would show work that nobody intends to do.
    if status == "not_applicable":
        return DASHBOARD_CATEGORY_NOT_APPLICABLE
    if status == "skipped":
        return DASHBOARD_CATEGORY_SKIPPED
    return DASHBOARD_CATEGORY_PENDING_IN_PROGRESS  # pending, in_progress, or None


def complaint_dashboard_stats(session: Session) -> dict[str, Any]:
    """Every metric the Complaint Dashboard displays."""

    complaints = session.scalars(
        select(Complaint).where(Complaint.deleted_at.is_(None))
    ).all()
    targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.deleted_at.is_(None),
            # Sub-work-items are not Work Items for counting purposes.
            InvestigationTarget.discovered_from_target_id.is_(None),
        )
    ).all()

    targets_by_complaint: dict[Any, list[InvestigationTarget]] = {}
    for target in targets:
        targets_by_complaint.setdefault(target.complaint_id, []).append(target)

    duplicate_ids, original_ids = _duplicate_work_item_ids(targets)

    # --- 1. Complaint overview --- #
    fully = partially = pending = not_available = not_applicable = skipped = 0
    duplicate_complaints_count = 0
    for complaint in complaints:
        if complaint.duplicate_of_complaint_id is not None:
            duplicate_complaints_count += 1
        category = classify_complaint_for_dashboard(complaint)
        if category == DASHBOARD_CATEGORY_FULLY_COMPLETED:
            fully += 1
        elif category == DASHBOARD_CATEGORY_PARTIALLY_COMPLETED:
            partially += 1
        elif category == DASHBOARD_CATEGORY_NOT_AVAILABLE:
            not_available += 1
        elif category == DASHBOARD_CATEGORY_NOT_APPLICABLE:
            not_applicable += 1
        elif category == DASHBOARD_CATEGORY_SKIPPED:
            skipped += 1
        else:
            pending += 1

    # --- 2. Platform-wise: raw WORK ITEM count per platform --- #
    platform_counts = {platform: 0 for platform in PLATFORMS}
    for target in targets:
        if target.platform in platform_counts:
            platform_counts[target.platform] += 1

    # --- 3. Work item overview --- #
    total_work_items = len(targets)
    completed_work_items = sum(
        1 for t in targets if t.status == STATUS_COMPLETED and t.id not in duplicate_ids
    )
    not_available_items = sum(
        1 for t in targets if t.status == STATUS_NOT_AVAILABLE and t.id not in duplicate_ids
    )
    restricted_work_items = sum(
        1 for t in targets if t.status == STATUS_RESTRICTED and t.id not in duplicate_ids
    )
    duplicate_work_items = len(duplicate_ids)
    pending_work_items = sum(
        1 for t in targets
        if t.status not in (STATUS_COMPLETED, STATUS_NOT_AVAILABLE, STATUS_RESTRICTED)
        and t.id not in duplicate_ids
    )
    unassigned_work_items = sum(
        1 for t in targets if t.assigned_to_user_id is None and t.id not in duplicate_ids
    )

    # --- 4. Report coverage --- #
    with_report = _work_items_with_report(session)
    awaiting_mapping = duplicate_work_items
    # Restricted items need no report and no investigation, so they are
    # subtracted here too -- leaving them in would inflate "requiring new
    # investigation" with work nobody intends to do.
    requiring_new = max(
        0, total_work_items - with_report - not_available_items - restricted_work_items - awaiting_mapping
    )

    return {
        "complaint_overview": {
            "total_complaints": len(complaints),
            "duplicate_complaints": duplicate_complaints_count,
            "fully_completed": fully,
            "partially_completed": partially,
            "pending_in_progress": pending,
            "not_available": not_available,
            # Own buckets, never folded into pending -- a complaint
            # nobody intends to process is not outstanding work.
            "not_applicable": not_applicable,
            "skipped": skipped,
            # The actionable population: every complaint minus the ones
            # that were never real work. Not Available is NOT subtracted
            # -- it is a legitimate outcome of an investigation that did
            # happen, and an Admin override to Completed or Not Available
            # likewise leaves a complaint effective.
            "effective": (
                len(complaints) - duplicate_complaints_count - not_applicable - skipped
            ),
        },
        "platform_complaints": platform_counts,
        "work_item_overview": {
            "total_work_items": total_work_items,
            "completed": completed_work_items,
            "duplicates": duplicate_work_items,
            "not_available": not_available_items,
            # Unique/logical work: total minus duplicate occurrences of a
            # canonical target. Not Available, Restricted and Completed
            # are real work and stay counted.
            "effective": total_work_items - duplicate_work_items,
            "restricted": restricted_work_items,
            "pending": pending_work_items,
            "unassigned": unassigned_work_items,
        },
        "report_coverage": {
            "with_existing_report": with_report,
            "requiring_new_investigation": requiring_new,
            "awaiting_mapping": awaiting_mapping,
        },
    }


def platform_work_item_stats(session: Session, platform: str) -> dict[str, Any]:
    """Total/Completed/Duplicates/Pending/Not Available counts for ONE
    platform's Work Items -- exactly what the Platform Work Items
    drill-down page shows above its table.

    `total` here uses the identical filter (this platform, deleted_at is
    null) as the per-platform figure inside `platform_complaints` above, so
    the two numbers are always equal by construction. That equality is
    verified directly -- not just assumed -- in
    tests/unit/test_platform_work_item_stats.py.

    The four buckets below partition `total` the same way the global Work
    Item Overview does: a duplicate Work Item counts once, under
    "duplicates", never also under its own status.
    """

    targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.platform == platform,
            InvestigationTarget.deleted_at.is_(None),
            # Sub-work-items excluded -- see the identical exclusion in
            # list_work_items, which this figure must stay equal to.
            InvestigationTarget.discovered_from_target_id.is_(None),
        )
    ).all()

    duplicate_ids, _ = _duplicate_work_item_ids(targets)

    completed = sum(1 for t in targets if t.status == STATUS_COMPLETED and t.id not in duplicate_ids)
    not_available = sum(1 for t in targets if t.status == STATUS_NOT_AVAILABLE and t.id not in duplicate_ids)
    restricted = sum(1 for t in targets if t.status == STATUS_RESTRICTED and t.id not in duplicate_ids)
    # Restricted is excluded from `pending` rather than folded into it: it
    # is a resolved outcome, and counting explicit channels as outstanding
    # work would overstate the queue.
    pending = sum(
        1 for t in targets
        if t.status not in (STATUS_COMPLETED, STATUS_NOT_AVAILABLE, STATUS_RESTRICTED)
        and t.id not in duplicate_ids
    )

    return {
        "platform": platform,
        "total": len(targets),
        "completed": completed,
        "duplicates": len(duplicate_ids),
        "pending": pending,
        "not_available": not_available,
        "restricted": restricted,
    }


def _duplicate_work_item_ids(targets: list[InvestigationTarget]) -> tuple[set, set]:
    """Split work items into (later duplicate occurrences, originals) using
    the explicit `investigation_classification` field set by the
    classification engine (or corrected by an Admin) — NOT recomputed here,
    so an Admin's manual correction is always respected. The original is
    never counted as a duplicate — target X in complaints 36/52/63 yields a
    duplicate count of 2, not 3.
    """

    duplicates = {
        t.id for t in targets
        if t.investigation_classification in ("duplicate", "previously_not_available")
    }
    originals = {t.id for t in targets if t.investigation_classification == "original"}
    return duplicates, originals


def _work_items_with_report(session: Session) -> int:
    """Count work items that reference a report — either their own report
    link, or an attached existing Report Intelligence report."""

    from app.models.report_link import ReportLink

    own = session.scalar(
        select(func.count(func.distinct(ReportLink.investigation_target_id)))
    ) or 0

    try:
        from app.models.work_item_report import WorkItemReport

        attached = session.scalar(
            select(func.count(func.distinct(WorkItemReport.investigation_target_id)))
        ) or 0
    except Exception:  # noqa: BLE001 - table may not exist before migration 0023
        attached = 0

    return own + attached


def operations_monitor_stats(session: Session) -> dict[str, Any]:
    """Three admin-facing operational views for the Dashboard, computed
    together since they all read the same org-wide, non-deleted Work Item
    rows:

    - `todays_activity`: org-wide counts of what actually happened today
      (assigned / completed / reports submitted / investigations updated /
      re-verification checks completed), all from real timestamps.
    - `analyst_activity`: one row per active analyst -- active complaints,
      active Work Items, completed today, pending, oldest pending, last
      activity -- so an Admin can spot who's overloaded or stalled without
      opening each analyst's own work individually.
    - `overdue_pending`: every currently-pending, non-duplicate Work Item
      pending 24+ hours, using the exact same `aging.compute_pending_aging`
      the per-target aging badge elsewhere in the app already uses, so
      this list and that badge can never disagree about what counts as
      overdue. Capped at the 50 oldest -- a bounded, most-actionable list,
      not an ever-growing dump.
    """

    import datetime as dt
    from uuid import UUID

    from app.models.report_link import ReportLink
    from app.models.reverification import ReverificationCheck
    from app.models.role import Role
    from app.models.user import User
    from app.modules.complaints import aging

    now = dt.datetime.now(dt.timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    targets = list(session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.deleted_at.is_(None),
            # Sub-work-items are never assigned to an analyst, so they must
            # not appear in the unassigned/pending>24h operational warnings.
            InvestigationTarget.discovered_from_target_id.is_(None),
        )
    ).all())
    complaints_by_id = {c.id: c for c in session.scalars(select(Complaint).where(Complaint.deleted_at.is_(None))).all()}
    users_by_id = {u.id: u for u in session.scalars(select(User)).all()}

    def _is_completed_today(target: InvestigationTarget) -> bool:
        return target.status == STATUS_COMPLETED and bool(target.updated_at) and target.updated_at >= today_start

    def _display_name(user_id: UUID | None) -> str | None:
        user = users_by_id.get(user_id) if user_id else None
        return (user.full_name or user.username) if user else None

    # ---------- Today's Activity ----------
    reports_submitted_today = session.scalar(
        select(func.count()).select_from(ReportLink).where(
            func.coalesce(ReportLink.submission_date, func.date(ReportLink.created_at)) == today_start.date()
        )
    ) or 0
    reverification_completed_today = session.scalar(
        select(func.count()).select_from(ReverificationCheck).where(ReverificationCheck.checked_at >= today_start)
    ) or 0

    todays_activity = {
        "assigned": sum(1 for t in targets if t.assigned_at and t.assigned_at >= today_start),
        "completed": sum(1 for t in targets if _is_completed_today(t)),
        "reports_submitted": reports_submitted_today,
        "investigations_updated": sum(1 for t in targets if t.updated_at and t.updated_at >= today_start),
        "reverification_completed": reverification_completed_today,
    }

    # ---------- Analyst Activity Monitor ----------
    analysts = session.scalars(
        select(User).where(User.role_id.in_(select(Role.id).where(Role.code == "analyst")), User.is_active.is_(True))
    ).all()

    targets_by_analyst: dict[UUID, list[InvestigationTarget]] = {}
    for t in targets:
        if t.assigned_to_user_id:
            targets_by_analyst.setdefault(t.assigned_to_user_id, []).append(t)

    analyst_activity = []
    for analyst in analysts:
        their_targets = targets_by_analyst.get(analyst.id, [])
        active_targets = [
            t for t in their_targets
            if t.status not in (STATUS_COMPLETED, STATUS_NOT_AVAILABLE) and t.investigation_classification != "duplicate"
        ]
        pending_agings = [a for a in (aging.compute_pending_aging(t, now) for t in their_targets) if a]
        oldest_hours = max((a["hours"] for a in pending_agings), default=None)
        last_activity = max((t.updated_at for t in their_targets if t.updated_at), default=None)
        analyst_activity.append({
            "user_id": str(analyst.id),
            "username": analyst.username,
            "full_name": analyst.full_name or analyst.username,
            "active_complaints": len({t.complaint_id for t in active_targets}),
            "active_work_items": len(active_targets),
            "completed_today": sum(1 for t in their_targets if _is_completed_today(t)),
            "pending": len(pending_agings),
            "oldest_pending_duration": aging.format_duration(dt.timedelta(hours=oldest_hours)) if oldest_hours is not None else None,
            "last_activity_at": last_activity.isoformat() if last_activity else None,
        })
    analyst_activity.sort(key=lambda a: a["pending"], reverse=True)

    # ---------- Pending > 24h Warning ----------
    overdue_pending = []
    for t in targets:
        pending = aging.compute_pending_aging(t, now)
        if pending and pending["hours"] >= 24:
            complaint = complaints_by_id.get(t.complaint_id)
            overdue_pending.append({
                "target_id": str(t.id),
                "complaint_id": str(t.complaint_id),
                "complaint_number": complaint.complaint_number if complaint else None,
                "platform": t.platform,
                "target_name": t.target_name,
                "target_url": t.target_url,
                "assigned_to_name": _display_name(t.assigned_to_user_id),
                "status": t.status,
                "age_hours": pending["hours"],
                "age_duration": pending["duration"],
                "last_updated": t.updated_at.isoformat() if t.updated_at else None,
            })
    overdue_pending.sort(key=lambda o: o["age_hours"], reverse=True)

    return {
        "todays_activity": todays_activity,
        "analyst_activity": analyst_activity,
        "overdue_pending": overdue_pending[:50],
    }
