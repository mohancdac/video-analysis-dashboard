"""Complaint-level duplicate linking.

"Most/all of this complaint is a duplicate of another complaint" -- a
coarser relationship than Work Item-level duplicate_of_target_id, which
remains fully intact and unrelated to this. Both coexist.

This is an ORCHESTRATION layer only: it finds exact-match pairs (using
the same indicator_id identity everything else in this project uses) and
then calls the existing apply_admin_classification for each matched pair
-- no second duplicate-detection or status-propagation engine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session


@dataclass
class WorkItemMatchPreview:
    duplicate_target_id: UUID
    platform: str
    target_name: str
    matched: bool
    original_target_id: UUID | None = None
    already_linked: bool = False


@dataclass
class LinkPreview:
    current_complaint_number: str
    original_complaint_number: str
    current_work_item_count: int
    matching_count: int
    non_matching_count: int
    already_linked_count: int
    items: list[WorkItemMatchPreview] = field(default_factory=list)
    error: str | None = None


def _would_create_circular_link(session: Session, complaint_id: UUID, proposed_original_id: UUID) -> bool:
    """Walk the proposed original's own duplicate-of chain -- if it ever
    leads back to complaint_id, linking would create a cycle."""

    from app.models.complaint import Complaint

    seen: set[UUID] = set()
    current_id: UUID | None = proposed_original_id
    while current_id is not None:
        if current_id == complaint_id:
            return True
        if current_id in seen:
            break
        seen.add(current_id)
        current = session.get(Complaint, current_id)
        current_id = current.duplicate_of_complaint_id if current else None
    return False


def preview_complaint_link(session: Session, complaint_id: UUID, original_complaint_id: UUID) -> LinkPreview:
    """Read-only: what linking would do, without writing anything."""

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget

    if complaint_id == original_complaint_id:
        raise ValueError("A complaint cannot be marked as a duplicate of itself.")

    complaint = session.get(Complaint, complaint_id)
    original = session.get(Complaint, original_complaint_id)
    if complaint is None or original is None:
        raise ValueError("Complaint not found.")

    if _would_create_circular_link(session, complaint_id, original_complaint_id):
        return LinkPreview(
            current_complaint_number=complaint.complaint_number, original_complaint_number=original.complaint_number,
            current_work_item_count=0, matching_count=0, non_matching_count=0, already_linked_count=0,
            error=(
                f"Linking to {original.complaint_number} would create a circular relationship -- "
                f"{original.complaint_number} is already (directly or indirectly) a duplicate of {complaint.complaint_number}."
            ),
        )

    current_targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.complaint_id == complaint_id, InvestigationTarget.deleted_at.is_(None),
        )
    ).all()
    original_targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.complaint_id == original_complaint_id, InvestigationTarget.deleted_at.is_(None),
        )
    ).all()
    original_by_indicator = {t.indicator_id: t for t in original_targets if t.indicator_id is not None}

    items: list[WorkItemMatchPreview] = []
    matching = already_linked = 0
    for target in current_targets:
        original_match = original_by_indicator.get(target.indicator_id) if target.indicator_id else None
        is_already_linked = (
            target.duplicate_of_target_id is not None
            and original_match is not None
            and target.duplicate_of_target_id == original_match.id
        )
        items.append(
            WorkItemMatchPreview(
                duplicate_target_id=target.id, platform=target.platform, target_name=target.target_name,
                matched=original_match is not None, original_target_id=original_match.id if original_match else None,
                already_linked=is_already_linked,
            )
        )
        if original_match is not None:
            matching += 1
            if is_already_linked:
                already_linked += 1

    return LinkPreview(
        current_complaint_number=complaint.complaint_number, original_complaint_number=original.complaint_number,
        current_work_item_count=len(current_targets), matching_count=matching,
        non_matching_count=len(current_targets) - matching, already_linked_count=already_linked, items=items,
    )


def apply_complaint_link(session: Session, complaint_id: UUID, original_complaint_id: UUID) -> dict:
    """Create the complaint-level relationship and auto-link every exact-
    match Work Item pair, reusing apply_admin_classification (the same
    engine every other admin-driven duplicate link already uses). Leaves
    unmatched Work Items completely untouched -- never deleted, hidden, or
    excluded. One transaction: either the whole operation succeeds, or
    nothing is committed.
    """

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget
    from app.models.work_item_report import WorkItemReport
    from app.modules.resolution.classification_service import apply_admin_classification

    preview = preview_complaint_link(session, complaint_id, original_complaint_id)
    if preview.error:
        raise ValueError(preview.error)

    complaint = session.get(Complaint, complaint_id)
    complaint.duplicate_of_complaint_id = original_complaint_id

    linked_count = 0
    for item in preview.items:
        if not item.matched or item.already_linked:
            continue
        target = session.get(InvestigationTarget, item.duplicate_target_id)
        original_target = session.get(InvestigationTarget, item.original_target_id)
        if target is None or original_target is None:
            continue

        # Same decision the automatic exact-match resolver already uses:
        # inherit Not Available only when the original has no report to
        # back a Completed conclusion, otherwise inherit as a resolved
        # duplicate (materializing Completed if the original has a report).
        original_has_report = session.scalar(
            select(WorkItemReport).where(WorkItemReport.investigation_target_id == original_target.id)
        ) is not None

        if original_target.status == "not_available" and not original_has_report:
            classification = "previously_not_available"
        else:
            classification = "duplicate"

        apply_admin_classification(
            session, target, classification=classification, duplicate_of_target_id=original_target.id,
        )
        linked_count += 1

    session.flush()

    from app.modules.resolution.resolution_service import complaint_status_for

    for affected_id in (complaint_id, original_complaint_id):
        affected = session.get(Complaint, affected_id)
        new_status = complaint_status_for(session, affected_id)
        if new_status is not None and new_status != affected.status:
            affected.status = new_status

    session.commit()

    return {
        "linked_count": linked_count,
        "matching_count": preview.matching_count,
        "non_matching_count": preview.non_matching_count,
    }


def remove_complaint_link(session: Session, complaint_id: UUID) -> None:
    """Remove the complaint-level relationship. Never deletes the actual
    Work Items, reports, or classification history -- those stay exactly
    as they were, per the explicit requirement to preserve history."""

    from app.models.complaint import Complaint

    complaint = session.get(Complaint, complaint_id)
    if complaint is None:
        raise ValueError("Complaint not found.")
    complaint.duplicate_of_complaint_id = None
    session.commit()
