"""Detect when one complaint is a COMPLETE duplicate of another.

The rule, as specified: complaint A duplicates complaint B only when they
name EXACTLY the same set of targets -- same count, same links. If A has
2 work items and B has 5, A is not a duplicate of B even when both of A's
items appear in B. Partial overlap is a work-item-level relationship
(already handled by duplicate_of_target_id) and deliberately not a
complaint-level one.

Set equality is computed on indicator_id, the canonical identity
duplicate detection already uses, so the same channel written as
t.me/x, telegram.me/x or @x counts once and matches across complaints.

The OLDER complaint is always the original: whichever was created first
holds the investigation, and the newer one points at it. That keeps the
relationship stable -- re-running never flips the direction.

This complements complaint_link_service, which records the same
relationship when an ADMIN links two complaints by hand. An explicit
admin link is never overwritten here.
"""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget

logger = logging.getLogger(__name__)


def _target_identity_set(session: Session, complaint_id: UUID) -> frozenset[UUID]:
    """The set of canonical identities this complaint names. Work Items
    with no indicator are excluded -- an unidentified target cannot be
    matched against anything, and letting it count would make two
    complaints look equal on the strength of something unknown."""

    rows = session.scalars(
        select(InvestigationTarget.indicator_id).where(
            InvestigationTarget.complaint_id == complaint_id,
            InvestigationTarget.deleted_at.is_(None),
            InvestigationTarget.indicator_id.is_not(None),
        )
    ).all()
    return frozenset(rows)


def find_complete_duplicate_of(session: Session, complaint_id: UUID) -> UUID | None:
    """The OLDER complaint this one exactly duplicates, or None.

    Returns None for a complaint with no identified work items: an empty
    set trivially equals another empty set, which would make every such
    complaint a duplicate of every other -- a meaningless answer that
    would flood the count.
    """

    complaint = session.get(Complaint, complaint_id)
    if complaint is None or complaint.deleted_at is not None:
        return None

    identities = _target_identity_set(session, complaint_id)
    if not identities:
        return None

    candidates = session.scalars(
        select(Complaint).where(
            Complaint.id != complaint_id,
            Complaint.deleted_at.is_(None),
            Complaint.created_at <= complaint.created_at,
        ).order_by(Complaint.created_at.asc())
    ).all()

    for candidate in candidates:
        # Same created_at is broken by id so the pair never both claim to
        # be the original -- the same deterministic tie-break duplicate
        # detection uses for work items.
        if candidate.created_at == complaint.created_at and candidate.id >= complaint.id:
            continue
        if _target_identity_set(session, candidate.id) == identities:
            return candidate.id
    return None


def recompute_complaint_duplicate(session: Session, complaint_id: UUID) -> UUID | None:
    """Set (or clear) this complaint's duplicate_of_complaint_id.

    Never touches a complaint an admin linked by hand -- that decision
    outranks automatic detection, the same way an admin work-item
    classification does. Returns the id it now points at, or None.
    """

    complaint = session.get(Complaint, complaint_id)
    if complaint is None:
        return None

    original_id = find_complete_duplicate_of(session, complaint_id)
    if complaint.duplicate_of_complaint_id != original_id:
        complaint.duplicate_of_complaint_id = original_id
        session.flush()
        logger.info(
            "complaint_duplicate_recomputed complaint=%s -> %s",
            complaint.complaint_number, original_id,
        )
    return original_id


def recompute_all(session: Session) -> dict[str, int]:
    """Re-evaluate every complaint. Used by the backfill script and safe
    to re-run -- it recomputes from current data rather than accumulating."""

    complaint_ids = list(session.scalars(
        select(Complaint.id).where(Complaint.deleted_at.is_(None))
        .order_by(Complaint.created_at.asc())
    ).all())

    linked = 0
    cleared = 0
    for complaint_id in complaint_ids:
        complaint = session.get(Complaint, complaint_id)
        before = complaint.duplicate_of_complaint_id
        after = recompute_complaint_duplicate(session, complaint_id)
        if before is None and after is not None:
            linked += 1
        elif before is not None and after is None:
            cleared += 1
    return {"complaints": len(complaint_ids), "newly_linked": linked, "cleared": cleared}
