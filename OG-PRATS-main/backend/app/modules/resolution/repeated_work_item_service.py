"""Assignment and analyst attribution across repeated Work Items.

One underlying target can appear in many complaints -- Telegram X in
complaints 15, 30, 45 and later 200. Those are separate Work Item rows by
design (each belongs to its own complaint), but they are ONE piece of
work: one analyst, one investigation, one report.

Two things follow, and this module owns both so they are defined once
rather than re-derived at each endpoint:

  * ASSIGNMENT PROPAGATES. Assigning any occurrence assigns the whole
    group, so an analyst never has to be assigned the same channel four
    times and no occurrence sits unassigned.

  * ATTRIBUTION IS DERIVED, NEVER STORED. Who worked a repeated Work Item
    and which complaint the report came from are read from the group's
    own rows -- the occurrence holding the primary ReportLink is the
    originating one, and its analyst is who worked it. No `worked_by_user_id`
    column: the ReportLink already records exactly this, and a second
    copy would be one more thing to keep in step.

Grouping is by `indicator_id` -- the project's existing canonical target
identity, the same key duplicate detection and report reconciliation
already use. No second duplicate system, and no text matching.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.models.report_link import ReportLink
from app.models.user import User


def group_members(session: Session, indicator_id: UUID) -> list[InvestigationTarget]:
    """Every live occurrence of one canonical target, oldest first."""

    if indicator_id is None:
        return []
    return list(session.scalars(
        select(InvestigationTarget)
        .where(
            InvestigationTarget.indicator_id == indicator_id,
            InvestigationTarget.deleted_at.is_(None),
        )
        .order_by(InvestigationTarget.created_at.asc(), InvestigationTarget.id.asc())
    ).all())


def propagate_assignment(
    session: Session, target: InvestigationTarget, *, notify=None,
) -> list[InvestigationTarget]:
    """Give every other occurrence of this target the same analyst.

    Idempotent: an occurrence already holding this analyst is skipped, so
    re-running changes nothing and raises no duplicate notification.

    Unassigning propagates too -- otherwise removing an analyst from one
    complaint would leave them silently owning the same work elsewhere.

    Returns the occurrences actually changed, so the caller can notify
    only for real changes.
    """

    if target.indicator_id is None:
        return []

    changed: list[InvestigationTarget] = []
    for member in group_members(session, target.indicator_id):
        if member.id == target.id:
            continue
        if member.assigned_to_user_id == target.assigned_to_user_id:
            continue
        member.assigned_to_user_id = target.assigned_to_user_id
        # Same work, same schedule.
        member.scheduled_for = target.scheduled_for
        # The assignment instant is the ORIGINATING one, not now: these
        # occurrences were assigned by the same decision, and stamping
        # them with the propagation time would distort every
        # time-to-report figure derived from assigned_at.
        member.assigned_at = target.assigned_at
        changed.append(member)
        if notify is not None and target.assigned_to_user_id is not None:
            notify(member)

    session.flush()
    return changed


def propagate_schedule(session: Session, target: InvestigationTarget) -> list[InvestigationTarget]:
    """Move the rest of the group to this target's scheduled date.

    Used when an existing assignment is RESCHEDULED without changing the
    analyst -- propagate_assignment only runs on an analyst change, and
    without this the other occurrences would stay on the old date.
    Only occurrences held by the same analyst move. Idempotent.
    """

    if target.indicator_id is None:
        return []
    changed = []
    for member in group_members(session, target.indicator_id):
        if member.id == target.id or member.assigned_to_user_id != target.assigned_to_user_id:
            continue
        if member.scheduled_for != target.scheduled_for:
            member.scheduled_for = target.scheduled_for
            changed.append(member)
    session.flush()
    return changed


def resolve_attribution(session: Session, target: InvestigationTarget) -> dict | None:
    """Who actually worked this repeated Work Item, and where the report
    came from.

    Returns None when `target` is itself the originating occurrence, or
    when the group has no report yet -- in both cases there is nothing to
    attribute elsewhere and the UI shows its normal state.

    The originating occurrence is the one holding a PRIMARY ReportLink (a
    real analyst submission, not a co-submission). If several somehow do,
    the earliest wins, matching the ordering duplicate detection already
    uses to pick an original.
    """

    if target.indicator_id is None:
        return None

    row = session.execute(
        select(InvestigationTarget, ReportLink, Complaint, User)
        .join(ReportLink, ReportLink.investigation_target_id == InvestigationTarget.id)
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .outerjoin(User, User.id == InvestigationTarget.assigned_to_user_id)
        .where(
            InvestigationTarget.indicator_id == target.indicator_id,
            InvestigationTarget.deleted_at.is_(None),
            # A co-submitted link is not its own submission -- the
            # originating occurrence is the one that actually submitted.
            ReportLink.co_submitted_with_report_link_id.is_(None),
        )
        .order_by(
            tuple_(InvestigationTarget.created_at, InvestigationTarget.id).asc()
        )
        .limit(1)
    ).first()

    if row is None:
        return None

    origin_target, link, complaint, assignee = row
    if origin_target.id == target.id:
        return None  # this IS the originating occurrence

    return {
        "origin_target_id": str(origin_target.id),
        "origin_complaint_id": str(origin_target.complaint_id),
        "origin_complaint_number": complaint.complaint_number,
        # The analyst recorded on the submission itself, falling back to
        # whoever the originating occurrence is assigned to.
        "worked_by_name": (assignee.full_name or assignee.username) if assignee else link.analyst_name,
        "worked_by_user_id": str(origin_target.assigned_to_user_id) if origin_target.assigned_to_user_id else None,
    }


def inherit_from_group(session: Session, target: InvestigationTarget) -> bool:
    """Give a newly created occurrence the group's existing analyst.

    This is the gap that left a new repeated occurrence Completed, with a
    report, and Unassigned: duplicate resolution copied the status and the
    report across but never the assignment, so the work looked like
    nobody's. Assignment is inherited whether or not a report exists yet
    -- an occurrence of work already owned by an analyst is theirs from
    the moment it appears.

    Never overwrites an assignment the new occurrence already has.
    """

    if target.indicator_id is None or target.assigned_to_user_id is not None:
        return False

    for member in group_members(session, target.indicator_id):
        if member.id == target.id or member.assigned_to_user_id is None:
            continue
        target.assigned_to_user_id = member.assigned_to_user_id
        target.assigned_at = member.assigned_at
        target.scheduled_for = member.scheduled_for
        return True
    return False
