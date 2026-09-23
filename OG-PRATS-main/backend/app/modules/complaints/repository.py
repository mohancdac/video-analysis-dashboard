"""Data access layer for the complaint operations workflow.

Every function takes an open SQLAlchemy `Session` and commits its own unit
of work. Status fields (`complaints.status`, `investigation_targets.status`)
are recomputed here — and only here — immediately after any write that could
change them, per `status_service`.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

from app.models.complaint import Complaint
from app.models.investigation_target import TOP_LEVEL_ONLY, InvestigationTarget
from app.models.report_link import ReportLink
from app.models.user import User
from app.modules.complaints import aging, bulk_import_service, status_service
from app.modules.complaints.intelligence_search_service import normalize_target, search_previous_investigations
from app.modules.complaints.schemas import (
    AnalystTargetUpdate,
    ComplaintCreate,
    ComplaintUpdate,
    InvestigationTargetCreate,
    InvestigationTargetUpdate,
    ReportLinkUpsert,
)

SORTABLE_COMPLAINT_FIELDS = {
    "complaint_number": Complaint.complaint_number,
    "received_date": Complaint.received_date,
    "created_at": Complaint.created_at,
    "updated_at": Complaint.updated_at,
    "status": Complaint.status,
}


# --------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------- #

def _get_complaint_or_404(session: Session, complaint_id: UUID) -> Complaint:
    complaint = session.get(Complaint, complaint_id)
    if complaint is None or complaint.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    return complaint


def _get_target_or_404(session: Session, complaint_id: UUID, target_id: UUID) -> InvestigationTarget:
    target = session.get(InvestigationTarget, target_id)
    if target is None or target.deleted_at is not None or target.complaint_id != complaint_id:
        raise HTTPException(status_code=404, detail="Investigation target not found.")
    return target


def get_target_for_authorization(session: Session, complaint_id: UUID, target_id: UUID) -> InvestigationTarget:
    """Public accessor used by the router's ownership checks (404s if not found)."""

    return _get_target_or_404(session, complaint_id, target_id)


def assert_complaint_exists(session: Session, complaint_id: UUID) -> None:
    """404s if the complaint doesn't exist — used by endpoints that don't
    otherwise need the full complaint row (e.g. Bulk Import preview)."""

    _get_complaint_or_404(session, complaint_id)


def _active_targets(session: Session, complaint_id: UUID) -> list[InvestigationTarget]:
    """EVERY live row on this complaint, sub-work-items included.

    Used only where the physical rows are what matter (soft-deleting a
    complaint must take its children down with it). Anything that means
    "this complaint's Work Items" wants _top_level_targets below.
    """

    stmt = (
        select(InvestigationTarget)
        .where(InvestigationTarget.complaint_id == complaint_id, InvestigationTarget.deleted_at.is_(None))
        .order_by(InvestigationTarget.created_at.asc())
    )
    return list(session.scalars(stmt).all())


def _top_level_targets(session: Session, complaint_id: UUID) -> list[InvestigationTarget]:
    """This complaint's actual Work Items -- sub-work-items excluded.

    A website discovered inside a Telegram channel's evidence is a CHILD
    of that Telegram Work Item, not an independent one: it is not
    assigned, not counted, and not listed here. It is returned nested
    under its parent instead (see _sub_work_items_by_parent).
    """

    stmt = (
        select(InvestigationTarget)
        .where(
            InvestigationTarget.complaint_id == complaint_id,
            InvestigationTarget.deleted_at.is_(None),
            TOP_LEVEL_ONLY,
        )
        .order_by(InvestigationTarget.created_at.asc())
    )
    return list(session.scalars(stmt).all())


def _sub_work_items_by_parent(session: Session, parent_ids: list[UUID]) -> dict[UUID, list[dict[str, Any]]]:
    """Discovered sub-work-items, grouped by the Work Item that owns them.

    `health_status` comes from the IndicatorReverification row the
    existing website checker already writes -- the same source the
    Re-Resolution page reads. It is NOT recomputed here and no second
    availability concept is introduced: this only surfaces the verdict
    that was already recorded, so the Send controls can be withheld for a
    website the checker found dead.
    """

    if not parent_ids:
        return {}

    from app.models.reverification import IndicatorReverification

    rows = session.scalars(
        select(InvestigationTarget)
        .where(
            InvestigationTarget.discovered_from_target_id.in_(parent_ids),
            InvestigationTarget.deleted_at.is_(None),
        )
        .order_by(InvestigationTarget.created_at.asc())
    ).all()
    if not rows:
        return {}

    health_by_target = {
        r.target_id: r.current_health_status
        for r in session.scalars(
            select(IndicatorReverification).where(
                IndicatorReverification.target_id.in_([t.id for t in rows])
            )
        ).all()
    }

    grouped: dict[UUID, list[dict[str, Any]]] = {}
    for target in rows:
        grouped.setdefault(target.discovered_from_target_id, []).append({
            "id": str(target.id),
            "parent_work_item_id": str(target.discovered_from_target_id),
            "platform": target.platform,
            "target_name": target.target_name,
            "target_url": target.target_url,
            "status": target.status,
            "website_status": target.website_status,
            "availability_status": target.availability_status,
            "health_status": health_by_target.get(target.id),
            "created_at": target.created_at,
        })
    return grouped


def _report_links_by_target(session: Session, target_ids: list[UUID]) -> dict[UUID, ReportLink]:
    if not target_ids:
        return {}
    stmt = select(ReportLink).where(ReportLink.investigation_target_id.in_(target_ids))
    return {link.investigation_target_id: link for link in session.scalars(stmt).all()}


def _recompute_complaint_status(session: Session, complaint: Complaint) -> None:
    """Re-derive this complaint's status from the Resolution of every one of
    its targets, via the Resolution Service.

    Complaint status is ALWAYS calculated and is never hand-edited — this
    phase deliberately supersedes the earlier Admin-editable behaviour.
    Wrapped defensively so a complaint write can never fail just because
    resolutions haven't been generated yet (e.g. before migration 0021 has
    been applied, or before the first `resolve_indicators.py` run).
    """

    # Complaint-level duplication is re-derived here too: it depends
    # entirely on which Work Items a complaint holds, so every path that
    # changes those already calls this function. Wrapped defensively for
    # the same reason as the status recompute below -- a complaint write
    # must never fail because of a derived field.
    try:
        from app.modules.complaints.complaint_duplicate_service import recompute_complaint_duplicate

        recompute_complaint_duplicate(session, complaint.id)
    except Exception:  # noqa: BLE001
        logger.exception("complaint_duplicate_recompute_failed", extra={"complaint_id": str(complaint.id)})

    try:
        from app.modules.resolution.resolution_service import complaint_status_for

        new_status = complaint_status_for(session, complaint.id)
    except Exception:  # noqa: BLE001 - never block a complaint write on this
        logger.warning("complaint_status_derivation_unavailable", exc_info=True)
        return

    if new_status is not None and new_status != complaint.status:
        complaint.status = new_status


def mark_target_in_progress(session: Session, complaint_id: UUID, target_id: UUID) -> dict[str, Any]:
    """Called when a user opens a Work Item's investigation controls —
    only transitions Pending -> In Progress, never touches any other
    status, never overwrites a Completed/Not Available/already-In-Progress
    Work Item, and never propagates to any linked/duplicate occurrence
    (opening one occurrence isn't evidence about another)."""

    complaint = _get_complaint_or_404(session, complaint_id)
    target = _get_target_or_404(session, complaint_id, target_id)

    if target.status == "pending":
        target.status = "in_progress"
        session.flush()
        _recompute_complaint_status(session, complaint)
        session.commit()

    return {"status": target.status}


def _serialize_target(
    target: InvestigationTarget, report_link: ReportLink | None, assigned_user: User | None = None
) -> dict[str, Any]:
    return {
        "id": str(target.id),
        "platform": target.platform,
        "target_name": target.target_name,
        "target_url": target.target_url,
        "created_at": target.created_at.isoformat() if target.created_at else None,
        "status": target.status,
        "priority": target.priority,
        "is_not_available": target.is_not_available,
        "not_available_reason": target.not_available_reason,
        "remarks": target.remarks,
        "source_urls": json.loads(target.source_urls) if target.source_urls else [],
        "redirect_chain": json.loads(target.redirect_chain) if target.redirect_chain else [],
        "availability_status": target.availability_status,
        "availability_remarks": target.availability_remarks,
        "website_status": target.website_status,
        "investigation_classification": target.investigation_classification,
        "duplicate_of_target_id": str(target.duplicate_of_target_id) if target.duplicate_of_target_id else None,
        # Set only for a website Work Item the Telegram evidence pipeline
        # created automatically -- points at the Telegram Work Item it
        # was discovered from, so the UI can show "discovered from" and
        # link back to the source channel.
        "discovered_from_target_id": str(target.discovered_from_target_id) if target.discovered_from_target_id else None,
        "classification_source": target.classification_source,
        "assigned_to_user_id": str(target.assigned_to_user_id) if target.assigned_to_user_id else None,
        "assigned_at": target.assigned_at.isoformat() if target.assigned_at else None,
        "scheduled_for": target.scheduled_for.isoformat() if target.scheduled_for else None,
        "assigned_to_name": (assigned_user.full_name or assigned_user.username) if assigned_user else None,
        "report_link": (
            {
                "id": str(report_link.id),
                "google_doc_url": report_link.google_doc_url,
                "submission_date": report_link.submission_date,
                "analyst_name": report_link.analyst_name,
                "remarks": report_link.remarks,
                "created_at": report_link.created_at,
                "updated_at": report_link.updated_at,
                "download_status": report_link.download_status,
                "report_document_id": str(report_link.report_document_id) if report_link.report_document_id else None,
                "co_submitted_with_report_link_id": (
                    str(report_link.co_submitted_with_report_link_id)
                    if report_link.co_submitted_with_report_link_id else None
                ),
            }
            if report_link
            else None
        ),
        "created_at": target.created_at,
        "updated_at": target.updated_at,
        "pending_since": target.pending_since.isoformat() if target.pending_since else None,
        "unassigned_aging": aging.compute_unassigned_aging(target),
        "pending_aging": aging.compute_pending_aging(target),
    }


def _serialize_complaint_summary(
    complaint: Complaint, targets: list[InvestigationTarget], assigned_users: dict[UUID, User] | None = None
) -> dict[str, Any]:
    platforms = sorted({t.platform for t in targets})
    reports_submitted = sum(1 for t in targets if t.status == status_service.TARGET_COMPLETED)
    completed_count = reports_submitted
    pending_count = sum(1 for t in targets if t.status == status_service.TARGET_PENDING)
    not_available_count = sum(1 for t in targets if t.status == status_service.TARGET_NOT_AVAILABLE)
    assigned_users = assigned_users or {}
    assignees = sorted(
        {
            assigned_users[t.assigned_to_user_id].full_name or assigned_users[t.assigned_to_user_id].username
            for t in targets
            if t.assigned_to_user_id and t.assigned_to_user_id in assigned_users
        }
    )
    return {
        "id": str(complaint.id),
        "complaint_number": complaint.complaint_number,
        "subject": complaint.title,
        "received_date": complaint.received_date,
        "priority": complaint.priority,
        # The DISPLAY status -- an Admin override wins. Serialized under
        # the existing key so every consumer (badges, Complaint Details,
        # the list) shows the same answer without being changed, with the
        # underlying values exposed alongside for the override note.
        "status": status_service.display_status(complaint),
        "derived_status": complaint.status,
        "manual_status_override": complaint.manual_status_override,
        "manual_status_set_at": complaint.manual_status_set_at,
        "remarks": complaint.remarks,
        "reference_link": complaint.reference_link,
        "duplicate_of_complaint_id": str(complaint.duplicate_of_complaint_id) if complaint.duplicate_of_complaint_id else None,
        "platforms": platforms,
        "target_count": len(targets),
        "reports_submitted": reports_submitted,
        "completed_count": completed_count,
        "pending_count": pending_count,
        "not_available_count": not_available_count,
        "assignees": assignees,
        "work_items": [
            {
                "platform": t.platform,
                "label": t.target_url or t.target_name,
                "status": t.status,
                "availability_status": t.availability_status,
                "assigned_to_user_id": str(t.assigned_to_user_id) if t.assigned_to_user_id else None,
                "assigned_to_name": (
                    (assigned_users[t.assigned_to_user_id].full_name or assigned_users[t.assigned_to_user_id].username)
                    if t.assigned_to_user_id and t.assigned_to_user_id in assigned_users
                    else None
                ),
            }
            for t in targets
        ],
        "created_at": complaint.created_at,
        "updated_at": complaint.updated_at,
    }


# --------------------------------------------------------------------- #
# Complaints
# --------------------------------------------------------------------- #

def create_complaint(session: Session, payload: ComplaintCreate) -> dict[str, Any]:
    duplicate = session.scalar(
        select(Complaint).where(
            Complaint.complaint_number == payload.complaint_number, Complaint.deleted_at.is_(None)
        )
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="A complaint with this number already exists.")

    complaint = Complaint(
        complaint_number=payload.complaint_number,
        title=payload.subject,
        received_date=payload.received_date,
        priority=payload.priority,
        reference_link=payload.reference_link,
        remarks=payload.remarks,
        status=status_service.COMPLAINT_PENDING,
    )
    session.add(complaint)
    session.flush()

    for target_payload in payload.targets:
        session.add(
            InvestigationTarget(
                complaint_id=complaint.id,
                platform=target_payload.platform,
                target_name=_resolve_target_name(
                    target_payload.platform, target_payload.target_name, target_payload.target_url
                ),
                target_url=target_payload.target_url,
                remarks=target_payload.remarks,
                assigned_to_user_id=UUID(target_payload.assigned_to_user_id)
                if target_payload.assigned_to_user_id else None,
                assigned_at=dt.datetime.now(dt.timezone.utc) if target_payload.assigned_to_user_id else None,
                status=status_service.TARGET_PENDING,
            )
        )
    session.flush()
    _recompute_complaint_status(session, complaint)
    session.commit()

    detail = get_complaint_detail(session, complaint.id)
    new_targets = _top_level_targets(session, complaint.id)
    by_id = {str(t.id): t for t in new_targets}
    for serialized in detail["targets"]:
        target = by_id.get(serialized["id"])
        if target is None:
            continue
        serialized["previous_investigations"] = _safe_search_previous_investigations(
            session, platform=target.platform, target_name=target.target_name,
            target_url=target.target_url, exclude_target_id=target.id, exclude_complaint_id=complaint.id,
        )
    return detail


def get_complaint_duplicate_relationships(session: Session) -> list[dict[str, Any]]:
    """One row per complaint that's involved in a duplicate relationship in
    ANY way -- either it IS a duplicate of another complaint, or it's an
    ORIGINAL that one or more other complaints are marked as duplicates
    of. Computed globally (not scoped to whatever filter the Complaints
    list happens to have active), since "how many times has this
    complaint been duplicated" is an intrinsic property of the complaint,
    not something that should change depending on an unrelated platform/
    status filter -- built for the Export page's dedicated Duplicates
    sheet, kept separate from the general list_complaints/_complaint_list_summary
    machinery rather than overloading those with a different-shaped
    result."""

    duplicate_count_by_original_id: dict[UUID, int] = {
        original_id: count
        for original_id, count in session.execute(
            select(Complaint.duplicate_of_complaint_id, func.count())
            .where(Complaint.duplicate_of_complaint_id.is_not(None), Complaint.deleted_at.is_(None))
            .group_by(Complaint.duplicate_of_complaint_id)
        ).all()
    }

    duplicates = session.scalars(
        select(Complaint).where(Complaint.duplicate_of_complaint_id.is_not(None), Complaint.deleted_at.is_(None))
    ).all()
    original_ids = {c.duplicate_of_complaint_id for c in duplicates} | set(duplicate_count_by_original_id.keys())
    originals_by_id = {
        c.id: c
        for c in session.scalars(select(Complaint).where(Complaint.id.in_(original_ids))).all()
    } if original_ids else {}

    rows: list[dict[str, Any]] = []
    for original in originals_by_id.values():
        rows.append({
            "complaint_number": original.complaint_number,
            "role": "original",
            "duplicate_of_complaint_number": None,
            "duplicate_count": duplicate_count_by_original_id.get(original.id, 0),
            "status": original.status,
            "priority": original.priority,
        })
    for duplicate in duplicates:
        original = originals_by_id.get(duplicate.duplicate_of_complaint_id)
        rows.append({
            "complaint_number": duplicate.complaint_number,
            "role": "duplicate",
            "duplicate_of_complaint_number": original.complaint_number if original else None,
            "duplicate_count": 0,
            "status": duplicate.status,
            "priority": duplicate.priority,
        })
    rows.sort(key=lambda r: (r["duplicate_of_complaint_number"] or r["complaint_number"], r["role"]))
    return rows


def _complaint_list_summary(
    session: Session, base_conditions: list,
    platform_scope_conditions: list | None = None,
    status_count_conditions: list | None = None,
) -> dict[str, Any]:
    """Counts for the Complaints page cards.

    `base_conditions` scopes the `total`.

    `status_count_conditions` scopes the per-status cards -- search and
    assignment, but NOT the selected status, so the status cards stay
    stable while one is active. Falls back to base_conditions if omitted.

    `platform_scope_conditions` scopes the platform cards. It is
    deliberately SEPARATE and excludes the platform filter itself:
      * the platform card shows how many work items of that platform sit
        in the currently selected COMPLAINT STATUS (and search), so the
        count an analyst sees BEFORE clicking a platform is the honest
        "how much is there", and
      * folding the platform filter in would make selecting Website drop
        every other card to reflect "Website AND Telegram", which is not
        what the cards mean.
    When omitted it falls back to base_conditions, preserving the prior
    behaviour for any other caller.
    """
    """Total/status/platform breakdown for THIS Complaints page, computed
    from the exact same search/status/platform-AND/assigned-to filter
    conditions the main query above uses -- so selecting a filter changes
    this summary the same way it changes the table, never a stale
    unfiltered figure sitting above a filtered table. Deliberately does
    NOT additionally account for dashboard_category/aging_level (the
    Dashboard-card-click filters), which are applied via Python
    post-filtering rather than a SQL WHERE condition; those are a rarer,
    secondary entry point than the platform/status checkboxes this exists
    for.

    `total` here counts complaints, not Work Items -- see
    dashboard_stats.platform_work_item_stats / complaint_dashboard_stats
    for the equivalent Work-Item-level aggregations used elsewhere."""

    total = session.scalar(select(func.count()).select_from(Complaint).where(*base_conditions)) or 0

    # Per-status cards are scoped by search/assignment but NOT by the
    # selected status itself -- otherwise picking "Completed" would zero
    # every other status card. So each status card keeps showing how many
    # complaints hold that status within the current search.
    status_conditions = base_conditions if status_count_conditions is None else status_count_conditions
    display_status = func.coalesce(Complaint.manual_status_override, Complaint.status)
    status_rows = session.execute(
        select(display_status, func.count()).where(*status_conditions).group_by(display_status)
    ).all()
    # Every known complaint status is present, at zero if unused, so its
    # filter card is discoverable on the Complaints page before any
    # complaint has been given that status -- otherwise Not Applicable and
    # Complaint Skipped only appear once someone has already found another
    # way to set them.
    status_counts = {status: 0 for status in status_service.COMPLAINT_STATUS_LABELS}
    for status, count in status_rows:
        status_counts[status] = count

    # Platform cards now show the number of WORK ITEMS (applications) of
    # each platform within the scoped complaints -- not the number of
    # complaints containing that platform. Two complaints with 3 + 2
    # website targets read as 5, not 2. Scoped by the STATUS conditions
    # (and search), so selecting a complaint status re-scopes every card,
    # and clearing it restores the overall totals.
    #
    # One grouped query, not one per platform: work items joined to their
    # (status-scoped) complaints, grouped by platform. Sub-work-items are
    # excluded, matching the platform filter and the Dashboard.
    platform_conditions = base_conditions if platform_scope_conditions is None else platform_scope_conditions
    platform_counts = {p: 0 for p in ("website", "telegram", "android", "ios", "other")}
    scoped_complaint_ids = select(Complaint.id).where(*platform_conditions)
    rows = session.execute(
        select(InvestigationTarget.platform, func.count())
        .where(
            InvestigationTarget.deleted_at.is_(None),
            TOP_LEVEL_ONLY,
            InvestigationTarget.complaint_id.in_(scoped_complaint_ids),
        )
        .group_by(InvestigationTarget.platform)
    ).all()
    for platform, count in rows:
        key = platform if platform in platform_counts else "other"
        platform_counts[key] += count

    return {"total": total, "status_counts": status_counts, "platform_counts": platform_counts}


def list_complaints(
    session: Session,
    *,
    q: str | None,
    platforms: list[str] | None,
    statuses: list[str] | None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 25,
    return_all: bool = False,
    assigned_to_user_id: UUID | None = None,
    deleted_only: bool = False,
    dashboard_category: str | None = None,
    aging_level: str | None = None,
) -> dict[str, Any]:
    # Captured as a plain list (not just baked into `stmt` below) so the
    # exact same filter -- search/status/platform-AND/assigned-to -- can
    # be reused for the summary aggregation further down, independent of
    # whichever pagination branch (plain / dashboard_category / aging_level
    # / pending_longest) ends up handling this particular request. Every
    # condition appended here is unchanged from before this refactor.
    base_conditions: list[Any] = [
        Complaint.deleted_at.is_not(None) if deleted_only else Complaint.deleted_at.is_(None)
    ]

    if q:
        like = f"%{q.strip()}%"
        base_conditions.append((Complaint.complaint_number.ilike(like)) | (Complaint.title.ilike(like)))
    # The scope BEFORE status and platform filters -- deleted flag,
    # search, (assignment is added below). The per-status cards use this,
    # so selecting a status never zeroes the other status cards.
    status_filter_condition = None
    if statuses:
        # The DISPLAY status: an Admin override wins over the derived
        # value, so filtering by Completed finds a complaint an Admin
        # marked Completed even though its Work Items are mixed.
        status_filter_condition = (
            func.coalesce(Complaint.manual_status_override, Complaint.status).in_(statuses)
        )
        base_conditions.append(status_filter_condition)
    # Snapshot everything EXCEPT the platform filter, so the platform
    # cards are counted against status/search/assignment scope but not
    # against the platform selection itself -- collected below.
    platform_filter_conditions: list[Any] = []
    if platforms:
        # AND semantics, not OR: selecting Telegram + Website must return
        # only complaints that have AT LEAST ONE target of EACH selected
        # platform -- one "must have this platform" subquery per selected
        # platform, ANDed together. With one platform selected this runs
        # once and is identical to the old single-IN query. UNCHANGED.
        for platform in platforms:
            has_platform_subquery = (
                select(InvestigationTarget.complaint_id)
                .where(
                    InvestigationTarget.platform == platform,
                    InvestigationTarget.deleted_at.is_(None),
                    # Sub-work-items excluded, matching the Platform Work
                    # Items page and the Dashboard's platform counts.
                    TOP_LEVEL_ONLY,
                )
                .distinct()
            )
            platform_filter_conditions.append(Complaint.id.in_(has_platform_subquery))
    if assigned_to_user_id is not None:
        # Analyst scoping ("View ONLY work assigned to them"): only complaints
        # that have at least one active target assigned to this user.
        assigned_subquery = (
            select(InvestigationTarget.complaint_id)
            .where(
                InvestigationTarget.assigned_to_user_id == assigned_to_user_id,
                InvestigationTarget.deleted_at.is_(None),
            )
            .distinct()
        )
        base_conditions.append(Complaint.id.in_(assigned_subquery))

    # base_conditions currently holds: deleted + search + status + assignment.
    #
    #   status_scope_conditions  = that, MINUS the platform filter
    #                              (added just below) -> scopes the
    #                              PLATFORM cards, so they react to the
    #                              selected status but a platform pick
    #                              doesn't shrink the other platform cards.
    #   search_scope_conditions  = that, MINUS the selected status too ->
    #                              scopes the STATUS cards, so they stay
    #                              stable while a status is active.
    status_scope_conditions = list(base_conditions)
    search_scope_conditions = [
        c for c in base_conditions if status_filter_condition is None or c is not status_filter_condition
    ]
    base_conditions.extend(platform_filter_conditions)

    stmt = select(Complaint).where(*base_conditions)

    if sort_by not in ("pending_longest", "unassigned_longest"):
        sort_column = SORTABLE_COMPLAINT_FIELDS.get(sort_by, Complaint.created_at)
        stmt = stmt.order_by(sort_column.desc() if sort_order == "desc" else sort_column.asc())

    if sort_by in ("pending_longest", "unassigned_longest"):
        # Cannot be a plain SQL ORDER BY -- depends on each complaint's
        # oldest active (non-duplicate, Pending) Work Item, an aggregation
        # across targets. Load everything matching the other filters,
        # compute in Python via the shared aging module, sort, paginate.
        from app.modules.complaints import aging as aging_module

        all_matching = list(session.scalars(stmt).all())
        all_ids = [c.id for c in all_matching]
        all_targets_stmt = select(InvestigationTarget).where(
            InvestigationTarget.complaint_id.in_(all_ids),
            InvestigationTarget.deleted_at.is_not(None) if deleted_only else InvestigationTarget.deleted_at.is_(None),
            TOP_LEVEL_ONLY,
        )
        targets_by_complaint_sort: dict[UUID, list[InvestigationTarget]] = {cid: [] for cid in all_ids}
        for target in session.scalars(all_targets_stmt).all():
            targets_by_complaint_sort.setdefault(target.complaint_id, []).append(target)

        def _oldest_active_age_hours(complaint_targets: list[InvestigationTarget]) -> float:
            """The largest (oldest) age among this complaint's active Work
            Items for the relevant aging type -- complaints with no
            matching active item sort last (age -1, i.e. "not aging")."""

            ages = []
            for t in complaint_targets:
                if sort_by == "pending_longest":
                    result = aging_module.compute_pending_aging(t)
                else:
                    result = aging_module.compute_unassigned_aging(t)
                if result:
                    ages.append(result["hours"])
            return max(ages) if ages else -1.0

        all_matching.sort(
            key=lambda c: _oldest_active_age_hours(targets_by_complaint_sort.get(c.id, [])),
            reverse=True,  # oldest (longest-waiting) first, always -- "longest" has only one sensible direction
        )

        total_items = len(all_matching)
        if return_all:
            complaints = all_matching
        else:
            start = (page - 1) * page_size
            complaints = all_matching[start:start + page_size]
    elif dashboard_category == "effective":
        # The Effective card's population, expressed as the SAME rule the
        # count uses: every complaint except duplicates, Not Applicable
        # and Complaint Skipped. Not Available is deliberately kept -- a
        # real outcome of work that did happen.
        stmt = stmt.where(
            Complaint.duplicate_of_complaint_id.is_(None),
            func.coalesce(Complaint.manual_status_override, Complaint.status).not_in(
                ("not_applicable", "skipped")
            ),
        )
        all_matching = list(session.scalars(stmt).all())
        total_items = len(all_matching)
        if return_all:
            complaints = all_matching
        else:
            start = (page - 1) * page_size
            complaints = all_matching[start:start + page_size]
    elif dashboard_category == "duplicate_complaints":
        # Independent of classify_complaint_for_dashboard's four categories --
        # a direct column check, kept as its own branch so the existing,
        # carefully-tuned classification matching logic below is untouched.
        stmt = stmt.where(Complaint.duplicate_of_complaint_id.is_not(None))
        all_matching = list(session.scalars(stmt).all())
        total_items = len(all_matching)
        if return_all:
            complaints = all_matching
        else:
            start = (page - 1) * page_size
            complaints = all_matching[start:start + page_size]
    elif dashboard_category:
        # This classification (Fully/Partially Completed, Pending/In
        # Progress, Not Available) depends on each complaint's targets --
        # it cannot be expressed as a simple SQL WHERE clause, and must use
        # the EXACT SAME function the Dashboard itself uses, or the two
        # counts could silently disagree. So: load every complaint matching
        # the other filters (unpaginated), classify each in Python using
        # that shared function, filter to matches, THEN paginate the
        # filtered list. All other filter combinations are unaffected.
        from app.modules.complaints.dashboard_stats import classify_complaint_for_dashboard

        all_matching = list(session.scalars(stmt).all())
        matching_complaints = [c for c in all_matching if classify_complaint_for_dashboard(c) == dashboard_category]

        total_items = len(matching_complaints)
        if return_all:
            complaints = matching_complaints
        else:
            start = (page - 1) * page_size
            complaints = matching_complaints[start:start + page_size]
    elif aging_level:
        # Same reasoning as dashboard_category above: aging level depends
        # on each target's own timestamps and can't be a simple SQL WHERE
        # clause without duplicating the shared aging module's logic. A
        # complaint matches if ANY of its targets currently has this exact
        # aging level.
        from app.modules.complaints import aging as aging_module

        all_matching = list(session.scalars(stmt).all())
        all_ids = [c.id for c in all_matching]
        all_targets_stmt = select(InvestigationTarget).where(
            InvestigationTarget.complaint_id.in_(all_ids),
            InvestigationTarget.deleted_at.is_not(None) if deleted_only else InvestigationTarget.deleted_at.is_(None),
            TOP_LEVEL_ONLY,
        )
        targets_by_complaint_prelim: dict[UUID, list[InvestigationTarget]] = {cid: [] for cid in all_ids}
        for target in session.scalars(all_targets_stmt).all():
            targets_by_complaint_prelim.setdefault(target.complaint_id, []).append(target)

        def _complaint_has_aging_level(complaint_targets: list[InvestigationTarget]) -> bool:
            for t in complaint_targets:
                unassigned = aging_module.compute_unassigned_aging(t)
                if unassigned and unassigned["level"] == aging_level:
                    return True
                pending = aging_module.compute_pending_aging(t)
                if pending and pending["level"] == aging_level:
                    return True
            return False

        matching_complaints = [
            c for c in all_matching if _complaint_has_aging_level(targets_by_complaint_prelim.get(c.id, []))
        ]

        total_items = len(matching_complaints)
        if return_all:
            complaints = matching_complaints
        else:
            start = (page - 1) * page_size
            complaints = matching_complaints[start:start + page_size]
    else:
        total_items = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0

        if not return_all:
            stmt = stmt.offset((page - 1) * page_size).limit(page_size)

        complaints = list(session.scalars(stmt).all())
    complaint_ids = [c.id for c in complaints]

    targets_stmt = select(InvestigationTarget).where(
        InvestigationTarget.complaint_id.in_(complaint_ids),
        InvestigationTarget.deleted_at.is_not(None) if deleted_only else InvestigationTarget.deleted_at.is_(None),
        TOP_LEVEL_ONLY,
    )
    targets_by_complaint: dict[UUID, list[InvestigationTarget]] = {cid: [] for cid in complaint_ids}
    all_targets: list[InvestigationTarget] = []
    for target in session.scalars(targets_stmt).all():
        targets_by_complaint.setdefault(target.complaint_id, []).append(target)
        all_targets.append(target)

    assigned_users = _users_by_id(session, [t.assigned_to_user_id for t in all_targets])

    items = [
        _serialize_complaint_summary(complaint, targets_by_complaint.get(complaint.id, []), assigned_users)
        for complaint in complaints
    ]

    page_size_effective = total_items if return_all else page_size
    total_pages = 1 if return_all else max(1, (total_items + page_size - 1) // page_size)

    return {
        "items": items,
        "summary": _complaint_list_summary(
            session, base_conditions,
            platform_scope_conditions=status_scope_conditions,
            status_count_conditions=search_scope_conditions,
        ),
        "pagination": {
            "page": 1 if return_all else page,
            "page_size": page_size_effective,
            "total_items": total_items,
            "total_pages": total_pages,
        },
    }


def _resolve_target_name(platform: str, target_name: str | None, target_url: str | None) -> str:
    """If no name was given, derive a display name from the URL (validated
    upstream to guarantee at least one of the two is present)."""

    if target_name and target_name.strip():
        return target_name.strip()
    derived = normalize_target(platform, target_url)
    return derived or (target_url or "").strip()


def _safe_search_previous_investigations(session: Session, **kwargs: Any) -> list[dict[str, Any]]:
    """Never let a Complaint Intelligence search failure break target/complaint
    creation — it is a read-only informational panel, per spec. Any error here
    is logged and swallowed, returning no matches instead of a 500."""

    try:
        return search_previous_investigations(session, **kwargs)
    except Exception:  # noqa: BLE001 - deliberately broad: this must never bubble up
        logger.exception("Complaint Intelligence search failed; continuing without matches.")
        return []


def _users_by_id(session: Session, user_ids: list[UUID]) -> dict[UUID, User]:
    ids = [uid for uid in user_ids if uid is not None]
    if not ids:
        return {}
    return {u.id: u for u in session.scalars(select(User).where(User.id.in_(ids))).all()}


def _attach_duplicate_and_report_context(
    session: Session, targets: list[InvestigationTarget], serialized_targets: list[dict[str, Any]]
) -> None:
    """Resolve, in one batch, each target's own report reference plus —
    for a duplicate/previously-not-available Work Item — its original's
    complaint number, target name, and report. Never N+1: two queries
    total regardless of how many targets are on the page."""

    from app.models.report_intelligence_document import ReportIntelligenceDocument
    from app.models.work_item_report import WorkItemReport

    target_ids = [t.id for t in targets]
    original_ids = [t.duplicate_of_target_id for t in targets if t.duplicate_of_target_id is not None]
    all_ids_needed = list({*target_ids, *original_ids})
    if not all_ids_needed:
        return

    from app.models.user import User

    report_rows = session.execute(
        select(
            WorkItemReport.investigation_target_id, ReportIntelligenceDocument.id, ReportIntelligenceDocument.report_name,
            WorkItemReport.created_at, User.full_name, User.username,
        )
        .join(ReportIntelligenceDocument, ReportIntelligenceDocument.id == WorkItemReport.report_document_id)
        .outerjoin(User, User.id == WorkItemReport.attached_by_user_id)
        .where(WorkItemReport.investigation_target_id.in_(all_ids_needed))
    ).all()
    report_by_target_id = {
        target_id: {
            "report_document_id": str(report_id), "report_name": report_name,
            "linked_at": linked_at.isoformat() if linked_at else None,
            "linked_by": (full_name or username) if (full_name or username) else None,
        }
        for target_id, report_id, report_name, linked_at, full_name, username in report_rows
    }

    originals_by_id = {}
    if original_ids:
        originals_by_id = {
            t.id: t
            for t in session.scalars(select(InvestigationTarget).where(InvestigationTarget.id.in_(original_ids))).all()
        }
    original_complaint_numbers: dict[UUID, str] = {}
    if originals_by_id:
        complaint_ids = {t.complaint_id for t in originals_by_id.values()}
        original_complaint_numbers = {
            c.id: c.complaint_number
            for c in session.scalars(select(Complaint).where(Complaint.id.in_(complaint_ids))).all()
        }

    for target, serialized in zip(targets, serialized_targets):
        own_report = report_by_target_id.get(target.id)
        serialized["report_document_id"] = own_report["report_document_id"] if own_report else None
        serialized["report_name"] = own_report["report_name"] if own_report else None
        serialized["report_linked_at"] = own_report["linked_at"] if own_report else None
        serialized["report_linked_by"] = own_report["linked_by"] if own_report else None
        # True once this target has its OWN work_item_reports row (as
        # opposed to inheriting one from its original below) -- exposed so
        # callers can tell "this Work Item's own linked report" apart from
        # "showing the original's report because this one has none yet",
        # the same distinction report_link/report_via_original already
        # makes for submitted reports.
        serialized["report_document_owned_directly"] = own_report is not None

        if target.duplicate_of_target_id is not None:
            original = originals_by_id.get(target.duplicate_of_target_id)
            if original is not None:
                serialized["duplicate_of_complaint_number"] = original_complaint_numbers.get(original.complaint_id)
                serialized["duplicate_of_target_name"] = original.target_name
                if own_report is None:
                    # Inherit the original's report reference for display,
                    # even if this duplicate has no work_item_reports row
                    # of its own yet (e.g. classified but not yet materialized).
                    inherited = report_by_target_id.get(original.id)
                    if inherited is not None:
                        serialized["report_document_id"] = inherited["report_document_id"]
                        serialized["report_name"] = inherited["report_name"]
                        serialized["report_linked_at"] = inherited["linked_at"]
                        serialized["report_linked_by"] = inherited["linked_by"]

        # ONE authoritative "does this Work Item have a report" concept —
        # true if EITHER the analyst's own submitted report link OR an
        # Admin-linked existing report exists. Every "Report: Yes/No"
        # display, in every view, must read this field and nothing else —
        # `report_link` and `report_document_id` remain separately
        # available (they represent genuinely different relationships,
        # self-submitted vs. an attached existing report) but neither one
        # alone answers "Report: Yes/No" correctly on its own.
        serialized["has_report"] = bool(serialized.get("report_link")) or serialized["report_document_id"] is not None

    # GLOBAL, bidirectional "where else has this exact target appeared"
    # relationship -- deliberately computed from indicator_id (the same
    # canonical grouping key exact-match duplicate detection and
    # cross-complaint sync already use), NEVER from duplicate_of_target_id
    # alone. That single FK only ever points one way (a duplicate ->
    # whichever occurrence resolve_new_work_item happened to find first),
    # so the true "original" occurrence had no way to see who repeats IT,
    # and three-or-more occurrences formed an accidental chain
    # (145 -> 133, 160 -> 145) instead of one shared group. Grouping by
    # indicator_id sidesteps all of that: every row sharing the same
    # indicator IS the same real-world target, full stop, regardless of
    # which one was created first or what duplicate_of_target_id says.
    # This also means existing data is automatically correct the moment
    # this is read -- nothing to backfill, no migration, since indicator_id
    # was already being set on every Work Item before this was added.
    indicator_ids = {t.indicator_id for t in targets if t.indicator_id is not None}
    if indicator_ids:
        sibling_rows = session.execute(
            select(
                InvestigationTarget.indicator_id, InvestigationTarget.id, InvestigationTarget.complaint_id,
                InvestigationTarget.target_name, InvestigationTarget.status, Complaint.complaint_number,
            )
            .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
            .where(
                InvestigationTarget.indicator_id.in_(indicator_ids),
                InvestigationTarget.deleted_at.is_(None),
                Complaint.deleted_at.is_(None),
            )
        ).all()
        siblings_by_indicator: dict[UUID, list[dict[str, Any]]] = {}
        for indicator_id, sib_target_id, sib_complaint_id, sib_target_name, sib_status, sib_complaint_number in sibling_rows:
            siblings_by_indicator.setdefault(indicator_id, []).append({
                "target_id": str(sib_target_id), "complaint_id": str(sib_complaint_id),
                "complaint_number": sib_complaint_number, "target_name": sib_target_name, "status": sib_status,
            })

        for target, serialized in zip(targets, serialized_targets):
            if target.indicator_id is None:
                serialized["related_occurrences"] = []
                continue
            all_in_group = siblings_by_indicator.get(target.indicator_id, [])
            serialized["related_occurrences"] = sorted(
                (row for row in all_in_group if row["target_id"] != str(target.id)),
                key=lambda row: row["complaint_number"] or "",
            )
    else:
        for serialized in serialized_targets:
            serialized["related_occurrences"] = []


def get_complaint_detail(
    session: Session, complaint_id: UUID, *,
    include_previous_investigation: bool = False, scope_to_user_id: UUID | None = None,
) -> dict[str, Any]:
    """`scope_to_user_id` restricts both the returned targets AND the summary
    counts to only that user's assigned Work Items — used when an Analyst
    (not an Admin) opens Complaint Details, so a complaint with 71 Work
    Items only shows their own ~18, never other analysts' work. Admins
    always pass None and see everything, unchanged."""

    complaint = _get_complaint_or_404(session, complaint_id)
    targets = _top_level_targets(session, complaint_id)
    if scope_to_user_id is not None:
        targets = [t for t in targets if t.assigned_to_user_id == scope_to_user_id]
    links_by_target = _report_links_by_target(session, [t.id for t in targets])
    assigned_users = _users_by_id(session, [t.assigned_to_user_id for t in targets])

    serialized_targets = [
        _serialize_target(t, links_by_target.get(t.id), assigned_users.get(t.assigned_to_user_id))
        for t in targets
    ]
    _attach_duplicate_and_report_context(session, targets, serialized_targets)

    # Discovered websites hang off their parent Work Item rather than
    # appearing as rows of their own -- one query for the whole page, not
    # one per Telegram Work Item.
    sub_items = _sub_work_items_by_parent(session, [t.id for t in targets])
    for target, serialized in zip(targets, serialized_targets):
        serialized["sub_work_items"] = sub_items.get(target.id, [])

    # Where a repeated occurrence's report actually came from, and who
    # worked it. Derived from the group, never stored -- see
    # repeated_work_item_service.resolve_attribution. None on the
    # originating occurrence, which needs no such note.
    from app.modules.resolution.repeated_work_item_service import resolve_attribution

    for target, serialized in zip(targets, serialized_targets):
        serialized["repeated_attribution"] = resolve_attribution(session, target)

    if include_previous_investigation:
        for target, serialized in zip(targets, serialized_targets):
            matches = _safe_search_previous_investigations(
                session, platform=target.platform, target_name=target.target_name,
                target_url=target.target_url, exclude_target_id=target.id, exclude_complaint_id=complaint_id,
            )
            tiers = {m.get("similarity_type") for m in matches}
            tier = "exact" if "exact" in tiers else ("similar" if "similar" in tiers else None)
            serialized["previous_investigation"] = {"tier": tier, "matches": matches[:5]} if matches else None

    complaint_summary = _serialize_complaint_summary(complaint, targets, assigned_users)
    if complaint.duplicate_of_complaint_id is not None:
        original_complaint = session.get(Complaint, complaint.duplicate_of_complaint_id)
        complaint_summary["duplicate_of_complaint_number"] = (
            original_complaint.complaint_number if original_complaint is not None else None
        )
    else:
        complaint_summary["duplicate_of_complaint_number"] = None

    return {
        "complaint": complaint_summary,
        "targets": serialized_targets,
    }


def update_complaint(session: Session, complaint_id: UUID, payload: ComplaintUpdate) -> dict[str, Any]:
    complaint = _get_complaint_or_404(session, complaint_id)
    fields = payload.model_dump(exclude_unset=True)

    if "complaint_number" in fields and fields["complaint_number"] != complaint.complaint_number:
        duplicate = session.scalar(
            select(Complaint).where(
                Complaint.complaint_number == fields["complaint_number"],
                Complaint.deleted_at.is_(None),
                Complaint.id != complaint_id,
            )
        )
        if duplicate is not None:
            raise HTTPException(status_code=409, detail="A complaint with this number already exists.")
        complaint.complaint_number = fields["complaint_number"]

    if "subject" in fields:
        complaint.title = fields["subject"]
    if "received_date" in fields:
        complaint.received_date = fields["received_date"]
    if "priority" in fields:
        complaint.priority = fields["priority"]
    if "reference_link" in fields:
        complaint.reference_link = fields["reference_link"]
    if "remarks" in fields:
        complaint.remarks = fields["remarks"]

    session.flush()
    # Status is always derived, never taken from the payload.
    _recompute_complaint_status(session, complaint)
    session.commit()
    return get_complaint_detail(session, complaint_id)


def delete_complaint(session: Session, complaint_id: UUID, *, deleted_by_user_id: UUID | None = None) -> dict[str, Any]:
    """Soft delete only — no physical DELETE statement anywhere in this path.

    Cascades to this complaint's Work Items (also soft-deleted) so they stop
    appearing in every view that already filters on
    ``investigation_targets.deleted_at`` (including Complaint Intelligence's
    previous-investigation search, untouched here). Report Links have no
    deleted_at of their own — they simply become unreachable once their
    parent target is hidden. Report Intelligence rows are never touched.
    """

    complaint = _get_complaint_or_404(session, complaint_id)
    now = dt.datetime.now(dt.timezone.utc)
    complaint.deleted_at = now
    complaint.deleted_by = deleted_by_user_id
    for target in _active_targets(session, complaint_id):
        target.deleted_at = now
    session.commit()
    return {"id": str(complaint.id), "deleted_at": complaint.deleted_at, "deleted_by": str(deleted_by_user_id) if deleted_by_user_id else None}


def restore_complaint(session: Session, complaint_id: UUID) -> dict[str, Any]:
    """Reverse a soft delete: clears the complaint's deleted_at/deleted_by,
    and — best-effort — the deleted_at of any Work Item that was cascaded
    when this complaint was deleted (matched by the same deleted_at instant)."""

    complaint = session.get(Complaint, complaint_id)
    if complaint is None or complaint.deleted_at is None:
        raise HTTPException(status_code=404, detail="Deleted complaint not found.")

    cascade_timestamp = complaint.deleted_at
    complaint.deleted_at = None
    complaint.deleted_by = None

    targets = session.scalars(
        select(InvestigationTarget).where(InvestigationTarget.complaint_id == complaint_id)
    ).all()
    for target in targets:
        if target.deleted_at == cascade_timestamp:
            target.deleted_at = None

    session.commit()
    return get_complaint_detail(session, complaint_id)


# --------------------------------------------------------------------- #
# Investigation targets
# --------------------------------------------------------------------- #

_AVAILABILITY_LABELS = {
    "reachable": None,
    "needs_manual_verification": "Could not be automatically verified during import — Analyst to confirm.",
    "confirmed_offline": "Domain did not resolve during import (strong evidence of being offline).",
    "not_checked": None,
}


def bulk_create_targets(session: Session, complaint_id: UUID, groups: list) -> dict[str, Any]:
    """Create one Work Item per Bulk Import group (already deduplicated/grouped
    by the caller). Each group's original URLs, redirect chain, and website
    availability result are stored. An uncertain/offline website is still
    created — never discarded — but 'confirmed_offline' is forced Unassigned
    regardless of what the client requested, since there's nothing to verify.
    'needs_manual_verification' stays eligible — that's exactly what
    assigning an Analyst is for."""

    complaint = _get_complaint_or_404(session, complaint_id)
    for group in groups:
        name = _resolve_target_name(group.platform, group.target_name, group.target_url)
        is_eligible = group.availability in bulk_import_service.ELIGIBLE_FOR_AUTO_ASSIGN
        assigned_to_user_id = (
            UUID(group.assigned_to_user_id) if (group.assigned_to_user_id and is_eligible) else None
        )
        target = InvestigationTarget(
            complaint_id=complaint.id,
            platform=group.platform,
            target_name=name,
            target_url=group.target_url,
            availability_remarks=_AVAILABILITY_LABELS.get(group.availability),
            assigned_to_user_id=assigned_to_user_id,
            assigned_at=dt.datetime.now(dt.timezone.utc) if assigned_to_user_id else None,
            status=status_service.TARGET_PENDING,
            source_urls=json.dumps(group.source_urls) if group.source_urls else None,
            redirect_chain=json.dumps(group.redirect_chain) if group.redirect_chain else None,
            availability_status=group.availability,
        )
        session.add(target)
    session.commit()
    return get_complaint_detail(session, complaint_id)


def add_target(
    session: Session, complaint_id: UUID, payload: InvestigationTargetCreate, *, dry_run: bool = False,
) -> dict[str, Any]:
    complaint = _get_complaint_or_404(session, complaint_id)
    target_name = _resolve_target_name(payload.platform, payload.target_name, payload.target_url)

    from app.modules.complaints.bulk_entry_service import find_or_create_indicator
    from app.modules.resolution.new_work_item_resolution import resolve_new_work_item

    # Same exact-match identity Bulk Add uses — one Indicator per
    # (platform, normalized target), never fuzzy.
    indicator = find_or_create_indicator(session, payload.platform, payload.target_url or target_name)

    target = InvestigationTarget(
        complaint_id=complaint.id,
        platform=payload.platform,
        target_name=target_name,
        target_url=payload.target_url,
        remarks=payload.remarks,
        assigned_to_user_id=UUID(payload.assigned_to_user_id) if payload.assigned_to_user_id else None,
        assigned_at=dt.datetime.now(dt.timezone.utc) if payload.assigned_to_user_id else None,
        status=status_service.TARGET_PENDING,
        indicator_id=indicator.id,
    )
    session.add(target)
    session.flush()

    # Exact-match duplicate detection, status propagation, and report
    # reuse — exactly the same service Bulk Add already uses.
    resolve_new_work_item(session, target)
    session.flush()

    _recompute_complaint_status(session, complaint)

    if dry_run:
        # Read the would-be result before rolling back — nothing is
        # actually persisted. Reuses this exact same detection with zero
        # duplicated logic for the Manual Add "exact match found" preview.
        detail = get_complaint_detail(session, complaint_id)
        preview_target = next((t for t in detail["targets"] if t["id"] == str(target.id)), None)
        session.rollback()
        return {"preview": True, "target": preview_target}

    session.commit()

    detail = get_complaint_detail(session, complaint_id)
    previous_investigations = _safe_search_previous_investigations(
        session, platform=target.platform, target_name=target.target_name,
        target_url=target.target_url, exclude_target_id=target.id, exclude_complaint_id=complaint.id,
    )
    for serialized in detail["targets"]:
        if serialized["id"] == str(target.id):
            serialized["previous_investigations"] = previous_investigations
    # Which Work Item this call actually created -- the response is the
    # whole complaint, so without this a caller can't tell the new target
    # from the existing ones. Used to schedule its initial health check.
    detail["created_target_id"] = str(target.id)
    return detail


def _has_any_report(session: Session, target_id: UUID) -> tuple[bool, bool]:
    """Returns (has_report_link, has_linked_report) — the analyst's own
    submitted report link, and an Admin's manually-linked existing report,
    checked separately so callers can log which one applies but treat
    either as sufficient evidence of completion."""

    from app.models.work_item_report import WorkItemReport

    has_report_link = session.scalar(
        select(ReportLink).where(ReportLink.investigation_target_id == target_id)
    ) is not None
    has_linked_report = session.scalar(
        select(WorkItemReport).where(WorkItemReport.investigation_target_id == target_id)
    ) is not None
    return has_report_link, has_linked_report


def update_target(
    session: Session, complaint_id: UUID, target_id: UUID, payload: "InvestigationTargetUpdate | AnalystTargetUpdate",
    *, scope_to_user_id: UUID | None = None,
) -> dict[str, Any]:
    complaint = _get_complaint_or_404(session, complaint_id)
    target = _get_target_or_404(session, complaint_id, target_id)
    fields = payload.model_dump(exclude_unset=True)
    old_website_status = target.website_status

    # Reason is mandatory only when Website Status = Other (never for Not Available).
    new_website_status = fields.get("website_status", target.website_status)
    new_reason = fields.get("not_available_reason", target.not_available_reason)
    if new_website_status == status_service.WEBSITE_STATUS_OTHER and not (new_reason or "").strip():
        raise HTTPException(status_code=422, detail="A reason is required when Website Status is set to 'Other'.")

    # Corrects exactly the recurring mistake this app has repeatedly had to
    # trace and fix elsewhere: a Telegram link (t.me/telegram.me) saved
    # under platform="website". Only checked in that one direction --
    # platform="telegram" with a URL that happens to look like an ordinary
    # website is NOT rejected, since a Telegram target legitimately may
    # have no URL at all (bare handle/invite code) or an evidence link
    # pointing elsewhere; there's no reliable positive signal to validate
    # there, unlike the unambiguous t.me/telegram.me pattern.
    effective_platform = fields.get("platform", target.platform)
    effective_url = fields["target_url"] if "target_url" in fields else target.target_url
    if effective_platform == "website" and effective_url:
        from app.modules.complaints.bulk_import_service import detect_platform

        if detect_platform(effective_url) == "telegram":
            raise HTTPException(
                status_code=422,
                detail="This link looks like a Telegram link (t.me/telegram.me) but the platform is set to "
                       "Website. Set the platform to Telegram, or correct the link, before saving.",
            )

    for simple_field in ("platform", "target_name", "target_url", "remarks", "website_status", "not_available_reason"):
        if simple_field in fields:
            setattr(target, simple_field, fields[simple_field])

    # "Work Item Date" -- when this Work Item was actually identified, as
    # distinct from `created_at`'s normal role as an immutable system audit
    # timestamp elsewhere. Correcting it is expected to correct downstream
    # Age/aging displays that read `created_at` (aging.py) -- that's the
    # whole point of fixing a wrong date, not a side effect to avoid. Only
    # the calendar date changes; the original time-of-day is preserved.
    if "target_date" in fields and fields["target_date"] is not None:
        target.created_at = dt.datetime.combine(
            fields["target_date"], target.created_at.timetz() if target.created_at else dt.time(0, 0, tzinfo=dt.timezone.utc),
        )

    # Clear the reason automatically once Website Status moves away from Other
    # (never required for Reachable/Not Available, so stale text shouldn't linger).
    if "website_status" in fields and fields["website_status"] != status_service.WEBSITE_STATUS_OTHER:
        if "not_available_reason" not in fields:
            target.not_available_reason = None

    # A person just decided this, so record that they own it -- the
    # Re-Resolution engine checks this before auto-"recovering" a Not
    # Available target, which is what previously reset an analyst's
    # decision back to Pending on every restart.
    if "website_status" in fields:
        target.website_status_source = "analyst"

    # Keep is_not_available in sync automatically — it's now purely derived
    # from Website Status, not a separately editable field (the "Not
    # Available" tab no longer exists).
    target.is_not_available = target.website_status == status_service.WEBSITE_STATUS_NOT_AVAILABLE

    if (
        old_website_status != status_service.WEBSITE_STATUS_NOT_AVAILABLE
        and target.website_status == status_service.WEBSITE_STATUS_NOT_AVAILABLE
    ):
        from app.modules.reverification.engine import enable_reverification

        enable_reverification(session, target.id)

    if "investigation_classification" in fields:
        from app.modules.resolution.classification_service import apply_admin_classification

        duplicate_of_raw = fields.get("duplicate_of_target_id")
        duplicate_of_target_id = UUID(duplicate_of_raw) if duplicate_of_raw else None
        if duplicate_of_target_id is not None:
            original_row = session.get(InvestigationTarget, duplicate_of_target_id)
            if original_row is None or original_row.deleted_at is not None:
                raise HTTPException(status_code=422, detail="duplicate_of_target_id does not refer to an existing Work Item.")
            if original_row.id == target.id:
                raise HTTPException(status_code=422, detail="A Work Item cannot be a duplicate of itself.")
        apply_admin_classification(
            session, target,
            classification=fields["investigation_classification"],
            duplicate_of_target_id=duplicate_of_target_id,
        )

    if "status" in fields:
        # A direct Admin override wins for this call — lets an Admin correct
        # status after linking a report without having to unlink it (§6/§18).
        target.status = fields["status"]
    else:
        has_report_link, has_linked_report = _has_any_report(session, target.id)
        target.status = status_service.derive_target_status(
            website_status=target.website_status, has_report_link=has_report_link, has_linked_report=has_linked_report,
        )

    session.flush()

    # Propagate this resolution to every other Work Item that shares the
    # same exact canonical identity (indicator_id) — the same identity
    # used by both automatic exact-match detection and manual duplicate
    # linking, so both paths stay in sync through one mechanism. Every
    # affected complaint, not just this one, gets recalculated below.
    affected_complaint_ids: set[UUID] = {complaint.id}
    if target.indicator_id is not None:
        from app.modules.resolution.sync_service import sync_one_indicator_group

        affected_complaint_ids |= sync_one_indicator_group(session, target.indicator_id, exclude_target_id=target.id)

    from app.modules.resolution.resolution_service import complaint_status_for

    complaints_by_id = {
        c.id: c for c in session.scalars(select(Complaint).where(Complaint.id.in_(affected_complaint_ids))).all()
    }
    for affected_id in affected_complaint_ids:
        affected_complaint = complaints_by_id.get(affected_id)
        if affected_complaint is None:
            continue
        new_status = complaint_status_for(session, affected_id)
        if new_status is not None and new_status != affected_complaint.status:
            affected_complaint.status = new_status

    session.commit()
    return get_complaint_detail(session, complaint_id, scope_to_user_id=scope_to_user_id)


def get_complaints_linked_to_report(session: Session, report_document_id: UUID) -> list[dict[str, Any]]:
    """Which complaints (via Complaint Tracking's own work_item_reports
    relationship) reference this Report Intelligence report. Read-only —
    never touches Report Intelligence's own `complaint_number` field
    (which is separately, independently derived from the PDF filename at
    ingestion time and often blank; this is a different, additive answer
    sourced entirely from Complaint Tracking's own data)."""

    from app.models.work_item_report import WorkItemReport

    rows = session.execute(
        select(Complaint.complaint_number, InvestigationTarget.platform, Complaint.status)
        .join(InvestigationTarget, InvestigationTarget.complaint_id == Complaint.id)
        .join(WorkItemReport, WorkItemReport.investigation_target_id == InvestigationTarget.id)
        .where(WorkItemReport.report_document_id == report_document_id, Complaint.deleted_at.is_(None))
        .distinct()
    ).all()
    return [
        {"complaint_number": number, "platform": platform, "complaint_status": status}
        for number, platform, status in rows
    ]


def bulk_add_targets(
    session: Session, complaint_id: UUID, text: str, *, dry_run: bool = False,
    assigned_to_user_id: str | None = None, assignments_by_index: dict[int, str | None] | None = None,
) -> dict[str, Any]:
    """Admin pastes a block of targets — each becomes a real Work Item,
    classified via the shared exact-match resolution service. Never
    rejects the complaint or drops a target for being a duplicate. A
    single problematic line is isolated (its own SAVEPOINT) and reported
    as invalid — it never aborts the rest of the batch.

    dry_run=True: runs the exact same parsing and duplicate-detection
    logic, then rolls back instead of committing — a zero-write preview
    with zero duplicated logic. Assignment is never applied during a
    dry run, regardless of assigned_to_user_id/assignments_by_index.

    assigned_to_user_id, if given, is applied to every successfully
    created Work Item as a default. assignments_by_index (keyed by
    position in the parsed record list, matching the preview table's row
    order) overrides that default for specific rows — this is how the
    Bulk Add preview lets Admin assign different rows to different
    analysts, or leave some Unassigned, before any Work Item exists yet.
    Both reuse the exact same assigned_to_user_id/assigned_at fields
    Manual Add and Admin reassignment already use, not a second
    assignment mechanism. A duplicate/previously-not-available Work Item
    still receives its own selected assignment; the ORIGINAL Work Item
    it's linked to is never touched by this.

    The created Work Items are committed on their own, before anything
    else runs — so even if complaint-status recalculation or the full
    detail refresh afterward hits a problem, the already-successful
    creation is never silently discarded behind a generic 500. Each of
    those two steps has its own error handling and degrades to a partial
    but honest response instead of failing the whole request.
    """

    import logging

    logger = logging.getLogger(__name__)

    from app.modules.complaints.bulk_entry_service import create_work_items_from_bulk_text

    complaint = _get_complaint_or_404(session, complaint_id)
    summary = create_work_items_from_bulk_text(session, complaint_id, text)

    if not dry_run and (assigned_to_user_id or assignments_by_index):
        assignments_by_index = assignments_by_index or {}
        for index, result in enumerate(summary.results):
            if result.target_id is None:
                continue  # invalid/unrecognized line — nothing was created
            effective_assignee = assignments_by_index.get(index, assigned_to_user_id)
            if effective_assignee is None and index not in assignments_by_index:
                continue  # no per-row override AND no uniform default — leave Unassigned
            target = session.get(InvestigationTarget, result.target_id)
            if target is not None:
                _apply_assignment(session, target, effective_assignee)
        session.flush()

    if dry_run:
        session.rollback()
        return {
            "preview": True,
            "summary": {
                "total_submitted": summary.total_submitted, "created": summary.created,
                "new_investigation": summary.new_investigation, "duplicates": summary.duplicates,
                "previously_not_available": summary.previously_not_available,
                "existing_report_found": summary.existing_report_found, "invalid": summary.invalid,
                "already_existing": summary.already_existing, "duplicate_in_input": summary.duplicate_in_input,
            },
            "results": [
                {
                    "platform": r.platform, "target_name": r.target_name, "classification": r.classification,
                    "duplicate_of_complaint_number": r.duplicate_of_complaint_number, "error": r.error,
                }
                for r in summary.results
            ],
        }

    session.commit()  # the created Work Items are now safely persisted, independent of what follows

    summary_dict = {
        "total_submitted": summary.total_submitted,
        "created": summary.created,
        "new_investigation": summary.new_investigation,
        "duplicates": summary.duplicates,
        "previously_not_available": summary.previously_not_available,
        "existing_report_found": summary.existing_report_found,
        "invalid": summary.invalid,
        "already_existing": summary.already_existing,
        "duplicate_in_input": summary.duplicate_in_input,
    }

    try:
        _recompute_complaint_status(session, complaint)
        session.commit()
    except Exception:
        logger.exception("bulk_add_targets_status_recompute_failed", extra={"complaint_id": str(complaint_id)})
        session.rollback()

    try:
        detail = get_complaint_detail(session, complaint_id)
        created_target_ids = [str(r.target_id) for r in summary.results if r.target_id is not None]
        return {
            "complaint": detail["complaint"], "targets": detail["targets"], "summary": summary_dict,
            "created_target_ids": created_target_ids,
        }
    except Exception:
        logger.exception("bulk_add_targets_detail_refresh_failed", extra={"complaint_id": str(complaint_id)})
        # The Work Items were still created successfully above — return
        # that fact plainly rather than a bare 500, even though we can't
        # refresh the full complaint view right now.
        return {
            "complaint": None, "targets": None, "summary": summary_dict,
            "created_target_ids": [str(r.target_id) for r in summary.results if r.target_id is not None],
            "warning": (
                f"{summary.created} Work Item(s) were created successfully, but refreshing the "
                "full complaint view failed — reload the page to see them."
            ),
        }


def get_not_available_impact(session: Session, complaint_id: UUID) -> dict[str, Any]:
    """Read-only: what 'Mark Entire Complaint as Not Available' would
    affect, so the frontend can show the stronger warning when any Work
    Item is already completed/report-linked, before the admin confirms."""

    complaint = _get_complaint_or_404(session, complaint_id)
    targets = _top_level_targets(session, complaint_id)

    from app.models.work_item_report import WorkItemReport

    report_linked_ids = set(
        session.scalars(
            select(WorkItemReport.investigation_target_id).where(
                WorkItemReport.investigation_target_id.in_([t.id for t in targets])
            )
        ).all()
    )

    already_completed = sum(1 for t in targets if t.status == "completed")
    already_report_linked = len(report_linked_ids)

    return {
        "complaint_number": complaint.complaint_number,
        "total_work_items": len(targets),
        "already_completed": already_completed,
        "already_report_linked": already_report_linked,
    }


def set_complaint_status_override(
    session: Session, complaint_id: UUID, status: str | None, *, actor_user_id: UUID | None = None,
) -> dict[str, Any]:
    """Set (or clear) the complaint-level status an Admin decided.

    `status` is one of completed / not_available / not_applicable /
    skipped, or None to hand the complaint back to its derived status.

    THE IMPORTANT RULE: this never touches a Work Item. Not its status,
    not its assignment, not its reports, not its duplicate relationships,
    and it creates nothing. A complaint whose Work Items are three
    Completed and one Not Available can be shown as Completed while those
    four Work Items stay exactly as they are -- the Work Items remain the
    truth about the investigation, and the override is an administrative
    classification laid over it.

    Because the derived status is left intact in `complaints.status`,
    clearing the override returns the complaint to whatever its Work
    Items actually say -- Partially Completed, in that example.

    Who set it and when are recorded on the complaint itself, so an
    override is auditable without a separate table.
    """

    from app.modules.complaints import status_service

    complaint = _get_complaint_or_404(session, complaint_id)

    if status is not None and status not in status_service.MANUAL_OVERRIDE_STATUSES:
        raise ValueError(
            "A complaint's status can only be overridden to Completed, Not Available, "
            "Not Applicable or Complaint Skipped. Every other status is derived from its Work Items."
        )

    # The actor is recorded only when the row genuinely exists. A stale
    # or unknown id would otherwise fail the foreign key and turn an
    # ordinary status change into a 500 -- the audit detail is worth
    # having, but never at the cost of the operation itself.
    from app.models.user import User

    actor = session.get(User, actor_user_id) if actor_user_id else None

    complaint.manual_status_override = status
    complaint.manual_status_set_by_user_id = actor.id if (status and actor) else None
    complaint.manual_status_set_at = dt.datetime.now(dt.timezone.utc) if status else None

    # The derived status is refreshed but never replaced by the override,
    # so "what the Work Items say" stays available underneath it.
    from app.modules.resolution.resolution_service import complaint_status_for

    derived = complaint_status_for(session, complaint_id)
    if derived is not None and derived != complaint.status:
        complaint.status = derived

    session.commit()
    return get_complaint_detail(session, complaint_id)


def mark_complaint_not_available(session: Session, complaint_id: UUID) -> dict[str, Any]:
    """Admin-only: set every active Work Item's status to Not Available.
    Duplicate relationships (investigation_classification,
    duplicate_of_target_id) and report links (work_item_reports) are
    deliberately never touched — only the operational status field
    changes. All-or-nothing: if anything raises before commit, nothing
    is persisted (the session's own atomicity provides this — no target
    is flushed to a state the caller can observe until commit succeeds).

    Propagates to every duplicate occurrence of each of these targets
    elsewhere (same mechanism update_target already uses for an
    individual Work Item) — this is the fix for "marking a whole
    complaint Not Available didn't update the SAME target's status in
    other complaints, even though updating one Work Item at a time did":
    this bulk action used to skip that propagation step entirely, so its
    result silently differed from the per-Work-Item path depending purely
    on which UI action was used to get there.
    """

    from app.modules.resolution.sync_service import sync_one_indicator_group

    complaint = _get_complaint_or_404(session, complaint_id)
    targets = _top_level_targets(session, complaint_id)

    affected_complaint_ids: set[UUID] = {complaint.id}
    for target in targets:
        target.status = "not_available"
        session.flush()
        if target.indicator_id is not None:
            affected_complaint_ids |= sync_one_indicator_group(session, target.indicator_id, exclude_target_id=target.id)

    from app.modules.resolution.resolution_service import complaint_status_for

    complaints_by_id = {
        c.id: c for c in session.scalars(select(Complaint).where(Complaint.id.in_(affected_complaint_ids))).all()
    }
    for affected_id in affected_complaint_ids:
        affected_complaint = complaints_by_id.get(affected_id)
        if affected_complaint is None:
            continue
        new_status = complaint_status_for(session, affected_id)
        if new_status is not None and new_status != affected_complaint.status:
            affected_complaint.status = new_status

    session.commit()

    detail = get_complaint_detail(session, complaint_id)
    return {"complaint": detail["complaint"], "targets": detail["targets"], "updated_count": len(targets)}


def set_target_report_reference(
    session: Session, complaint_id: UUID, target_id: UUID, report_document_id: UUID | None,
    *, linked_by_user_id: UUID | None = None,
) -> dict[str, Any]:
    """Attach, change, or remove a Work Item's reference to an existing
    Report Intelligence document. Never creates a new report — always
    just a reference, and multiple Work Items may reference the same
    report (that's exactly how one report gets linked to more than one
    Work Item on the same complaint). Callable by an Admin for any Work
    Item, or an Analyst for their own assigned Work Item (ownership
    enforced by the caller, api/router.py's _require_own_target_or_admin —
    this function itself does not re-check it).

    Linking sets Work Item Status to Completed by default (via the same
    status-derivation function everything else uses — Website Status =
    Not Available still always wins). This is only a default: whoever
    linked it can change status afterward via Website Status / a manual
    correction, and the report stays linked regardless (§18 — the two are
    independent)."""

    from app.models.work_item_report import WorkItemReport

    complaint = _get_complaint_or_404(session, complaint_id)
    target = _get_target_or_404(session, complaint_id, target_id)

    session.execute(
        delete(WorkItemReport).where(WorkItemReport.investigation_target_id == target.id)
    )
    if report_document_id is not None:
        session.add(
            WorkItemReport(
                investigation_target_id=target.id, report_document_id=report_document_id,
                attachment_type="existing", attached_by_user_id=linked_by_user_id,
            )
        )
        session.flush()
        # Linking sets status by default (§5) — unlinking deliberately does
        # NOT auto-revert it (§7): the system must never blindly overwrite
        # the investigation status just because a reference was removed.
        has_report_link, has_linked_report = _has_any_report(session, target.id)
        target.status = status_service.derive_target_status(
            website_status=target.website_status, has_report_link=has_report_link, has_linked_report=has_linked_report,
        )
        # Duplicate classification and report linking are two completely
        # separate concepts -- linking a report here must NEVER touch
        # investigation_classification/classification_source, in either
        # direction. A Work Item that's genuinely unclassified stays
        # unclassified; a Work Item already marked Duplicate stays
        # Duplicate. This used to auto-promote an unclassified Work Item to
        # "Original" purely because a report got linked, which produced
        # exactly the reported bug: a target that SHOULD have been
        # recognized as a duplicate (its real classification was simply
        # never computed) got permanently mislabeled "Original" the moment
        # someone linked its report, for a reason that had nothing to do
        # with whether it's actually a duplicate.
    session.flush()

    # Propagate to every other Work Item sharing the same exact canonical
    # identity (indicator_id) — the same mechanism update_target already
    # uses for status changes, so report linking behaves consistently
    # rather than only ever updating the one complaint currently open.
    affected_complaint_ids: set[UUID] = {complaint.id}
    if target.indicator_id is not None:
        from app.modules.resolution.sync_service import sync_one_indicator_group

        affected_complaint_ids |= sync_one_indicator_group(session, target.indicator_id, exclude_target_id=target.id)

    from app.modules.resolution.resolution_service import complaint_status_for

    complaints_by_id = {
        c.id: c for c in session.scalars(select(Complaint).where(Complaint.id.in_(affected_complaint_ids))).all()
    }
    for affected_id in affected_complaint_ids:
        affected_complaint = complaints_by_id.get(affected_id)
        if affected_complaint is None:
            continue
        new_status = complaint_status_for(session, affected_id)
        if new_status is not None and new_status != affected_complaint.status:
            affected_complaint.status = new_status

    session.commit()
    return get_complaint_detail(session, complaint_id)


#: "No scheduled date was sent" -- distinct from None, which CLEARS it.
_SCHEDULE_UNCHANGED = object()


def validate_scheduled_for(value: dt.date | None) -> None:
    """A scheduled date may be today or any later date -- never the past.

    Scheduling is forward-looking; recording when work was ACTUALLY
    assigned in the past is what assigned_at is for. "Today" is the
    application's calendar date, the same one the dashboard uses.
    """

    if value is None:
        return
    from app.modules.complaints.activity_service import application_today

    if value < application_today():
        raise ValueError(
            "The scheduled date cannot be in the past. To record when work was "
            "actually assigned earlier, use the assignment date instead."
        )


def _apply_assignment(
    session: Session, target: InvestigationTarget, assigned_to_user_id: str | None,
    assigned_at: dt.datetime | None = None,
    scheduled_for: Any = _SCHEDULE_UNCHANGED,
) -> None:
    """The one place assignment is actually set — used by assign_target,
    bulk_reassign_targets, auto_assign_targets, and bulk_add_targets'
    per-item assignment, so every assignment path stamps assigned_at
    identically AND generates the WORK_ITEM_ASSIGNED notification
    identically — a single integration point rather than duplicating
    notification logic at every call site.

    `assigned_at` lets an Admin record when the work was ACTUALLY
    assigned, not when the backfill was performed. Much of the historical
    data predates OG-PRATS: a Work Item completed in August, entered in
    September, must carry August, or the analyst's performance figures
    land in the wrong period entirely. Omitted means "now", which is the
    right default for a genuinely new assignment.

    Only notifies when the assignment genuinely changes to a real
    (non-None) analyst — never on Unassign, and never when re-applying
    the same assignment that already exists (a page rerun or a bulk
    operation re-selecting an already-correctly-assigned Work Item must
    not generate a duplicate notification). Correcting only the DATE is
    likewise not a new assignment, so it notifies nobody.
    """

    new_user_id = UUID(assigned_to_user_id) if assigned_to_user_id else None
    genuinely_changed = new_user_id != target.assigned_to_user_id

    if new_user_id is None:
        # Unassigning clears the date -- an unassigned Work Item has no
        # assignment to be dated -- and its schedule with it.
        target.assigned_at = None
        target.scheduled_for = None
    elif assigned_at is not None:
        # An explicit date always wins, including when the analyst is
        # unchanged -- that is exactly the "fix the date afterwards" case,
        # which the genuinely_changed check below would otherwise skip.
        target.assigned_at = assigned_at
    elif genuinely_changed:
        target.assigned_at = dt.datetime.now(dt.timezone.utc)

    target.assigned_to_user_id = new_user_id

    # The SCHEDULE (the date the analyst is to work it). An explicit value
    # always wins -- that is how an existing assignment is rescheduled
    # without re-picking the analyst. A new analyst with no date given
    # starts unscheduled (today), never inheriting the previous analyst's
    # plan.
    schedule_changed = False
    if new_user_id is not None:
        if scheduled_for is not _SCHEDULE_UNCHANGED:
            schedule_changed = target.scheduled_for != scheduled_for
            target.scheduled_for = scheduled_for
        elif genuinely_changed:
            schedule_changed = target.scheduled_for is not None
            target.scheduled_for = None

    # The same underlying target in other complaints is the same work, so
    # it gets the same analyst -- one decision, not one per complaint.
    # Centralised here because this is the ONE place assignment is
    # written, so every caller (single assign, bulk reassign, auto-assign)
    # propagates without each having to remember to.
    propagated: list = []
    if genuinely_changed:
        from app.modules.resolution.repeated_work_item_service import propagate_assignment

        propagated = propagate_assignment(session, target)
    if schedule_changed and not genuinely_changed:
        # A reschedule of the SAME analyst's work: the group moves with it,
        # or its occurrences in other complaints would sit on the old date.
        from app.modules.resolution.repeated_work_item_service import propagate_schedule

        propagate_schedule(session, target)

    if genuinely_changed and new_user_id is not None:
        from app.modules.notifications.notification_service import (
            NOTIFICATION_WORK_ITEM_ASSIGNED,
            create_notification,
        )

        complaint = session.get(Complaint, target.complaint_id)
        complaint_number = complaint.complaint_number if complaint else "unknown"
        extra = (
            f" (+{len(propagated)} repeated occurrence{'s' if len(propagated) != 1 else ''})"
            if propagated else ""
        )
        # One notification for the whole group, not one per occurrence --
        # the analyst was given one piece of work.
        create_notification(
            session,
            recipient_user_id=new_user_id,
            notification_type=NOTIFICATION_WORK_ITEM_ASSIGNED,
            title="New Work Item Assigned",
            message=(
                f"Complaint {complaint_number} — {target.platform.title()} — {target.target_name}{extra}"
                + _scheduled_suffix(target)
            ),
            complaint_id=target.complaint_id,
            work_item_id=target.id,
        )


def _scheduled_suffix(target: InvestigationTarget) -> str:
    """" — scheduled for 25 September 2026", only for a genuinely future date."""

    if target.scheduled_for is None:
        return ""
    from app.modules.complaints.activity_service import application_today

    if target.scheduled_for <= application_today():
        return ""
    return f" — scheduled for {target.scheduled_for.day} {target.scheduled_for.strftime('%B %Y')}"


def assign_target(
    session: Session, complaint_id: UUID, target_id: UUID, assigned_to_user_id: str | None,
    assigned_at: dt.datetime | None = None,
    scheduled_for: Any = _SCHEDULE_UNCHANGED,
) -> dict[str, Any]:
    """Admin-only: set/change which single analyst owns this target, and
    optionally WHEN it was assigned (for historical backfill)."""

    if scheduled_for is not _SCHEDULE_UNCHANGED:
        validate_scheduled_for(scheduled_for)
    complaint = _get_complaint_or_404(session, complaint_id)
    target = _get_target_or_404(session, complaint_id, target_id)
    _apply_assignment(session, target, assigned_to_user_id, assigned_at, scheduled_for)
    session.commit()
    return get_complaint_detail(session, complaint_id)


def bulk_reassign_targets(
    session: Session, complaint_id: UUID, target_ids: list[str], assigned_to_user_id: str | None,
    assigned_at: dt.datetime | None = None,
    scheduled_for: Any = _SCHEDULE_UNCHANGED,
) -> dict[str, Any]:
    """Admin-only: apply the SAME assignment (including None/Unassign) to
    several existing Work Items in one transaction. Only the specifically
    listed targets are touched — never the whole complaint, never a
    target's status/report/classification. Reuses the exact same
    _apply_assignment logic assign_target uses, not a second mechanism."""

    if scheduled_for is not _SCHEDULE_UNCHANGED:
        validate_scheduled_for(scheduled_for)
    complaint = _get_complaint_or_404(session, complaint_id)
    updated = 0
    for tid in target_ids:
        target = session.scalar(
            select(InvestigationTarget).where(
                InvestigationTarget.id == UUID(tid), InvestigationTarget.complaint_id == complaint_id,
                InvestigationTarget.deleted_at.is_(None),
            )
        )
        if target is None:
            continue
        # The SAME date for every selected Work Item -- computing "now"
        # per item would give each a slightly different timestamp, and a
        # supplied historical date must apply to all of them equally.
        _apply_assignment(session, target, assigned_to_user_id, assigned_at, scheduled_for)
        updated += 1

    session.commit()
    detail = get_complaint_detail(session, complaint_id)
    detail["_bulk_reassign_updated_count"] = updated
    return detail


def auto_assign_targets(
    session: Session, complaint_id: UUID, target_ids: list[str], excluded_analyst_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Admin-only: distribute the given Work Items across active analysts
    using least-current-workload round robin. Touches ONLY the given
    target_ids — no other Work Item in the complaint is read or written.

    No automatic assignment algorithm existed anywhere in this codebase
    before this — confirmed by inspection. This is a new, minimal rule
    (not a fuzzy/ML algorithm): each Work Item goes to whichever eligible
    analyst currently has the fewest Pending+In-Progress Work Items
    assigned to them, recalculated after each assignment so the batch
    spreads evenly rather than piling onto whichever analyst happened to
    have the least at the start.

    excluded_analyst_ids is purely a request-scoped filter for THIS one
    call — it is never written to the database, never touches the User
    model, and has no effect on manual assignment or any other Auto
    Assign call. There is no "unavailable"/"absent" concept anywhere in
    this system; this is temporary exclusion from one operation, nothing
    more.
    """

    from app.models.role import Role
    from app.models.user import User

    complaint = _get_complaint_or_404(session, complaint_id)
    excluded_ids = {UUID(x) for x in (excluded_analyst_ids or [])}

    analysts = session.scalars(
        select(User).where(User.role_id.in_(select(Role.id).where(Role.code == "analyst")), User.is_active.is_(True))
    ).all()
    analysts = [a for a in analysts if a.id not in excluded_ids]
    if not analysts:
        detail = get_complaint_detail(session, complaint_id)
        detail["_auto_assign_updated_count"] = 0
        detail["_auto_assign_error"] = "No eligible analysts available (all active analysts are excluded or none exist)."
        return detail

    workload = {
        a.id: session.scalar(
            select(func.count()).select_from(InvestigationTarget).where(
                InvestigationTarget.assigned_to_user_id == a.id,
                InvestigationTarget.status.in_(["pending", "in_progress"]),
                InvestigationTarget.deleted_at.is_(None),
            )
        )
        for a in analysts
    }

    updated = 0
    for tid in target_ids:
        target = session.scalar(
            select(InvestigationTarget).where(
                InvestigationTarget.id == UUID(tid), InvestigationTarget.complaint_id == complaint_id,
                InvestigationTarget.deleted_at.is_(None),
            )
        )
        if target is None:
            continue
        least_loaded_analyst_id = min(workload, key=workload.get)
        _apply_assignment(session, target, str(least_loaded_analyst_id))
        workload[least_loaded_analyst_id] += 1
        updated += 1

    session.commit()
    detail = get_complaint_detail(session, complaint_id)
    detail["_auto_assign_updated_count"] = updated
    return detail


def complaint_has_assignment(session: Session, complaint_id: UUID, user_id: UUID) -> bool:
    """True if the given user is assigned to at least one active target on this complaint."""

    return (
        session.scalar(
            select(InvestigationTarget.id).where(
                InvestigationTarget.complaint_id == complaint_id,
                InvestigationTarget.assigned_to_user_id == user_id,
                InvestigationTarget.deleted_at.is_(None),
            ).limit(1)
        )
        is not None
    )


def delete_target(session: Session, complaint_id: UUID, target_id: UUID) -> dict[str, Any]:
    complaint = _get_complaint_or_404(session, complaint_id)
    target = _get_target_or_404(session, complaint_id, target_id)
    target.deleted_at = dt.datetime.now(dt.timezone.utc)
    session.flush()
    _recompute_complaint_status(session, complaint)
    session.commit()
    return get_complaint_detail(session, complaint_id)


# --------------------------------------------------------------------- #
# Report links
# --------------------------------------------------------------------- #

def get_eligible_link_work_items(
    session: Session, complaint_id: UUID, exclude_target_id: UUID, *, restrict_to_user_id: UUID | None = None,
) -> list[InvestigationTarget]:
    """"Link Work Items" candidates for the Submit Report flow: other,
    non-deleted Work Items on this EXACT complaint (never another
    complaint), excluding the one currently being submitted from.
    `restrict_to_user_id`, when given (an Analyst submitting, never an
    Admin), additionally requires the SAME assignee -- an Analyst may
    only ever bundle their OWN assigned Work Items into one submission,
    never another analyst's. This is the single source of truth for
    eligibility -- both the read-only listing endpoint and upsert_report_link's
    own server-side re-validation of whatever the client submitted call
    this, never two separate eligibility rules."""

    conditions = [
        InvestigationTarget.complaint_id == complaint_id,
        InvestigationTarget.id != exclude_target_id,
        InvestigationTarget.deleted_at.is_(None),
    ]
    if restrict_to_user_id is not None:
        conditions.append(InvestigationTarget.assigned_to_user_id == restrict_to_user_id)
    return list(session.scalars(select(InvestigationTarget).where(*conditions)).all())


def upsert_report_link(
    session: Session, complaint_id: UUID, target_id: UUID, payload: ReportLinkUpsert,
    *, scope_to_user_id: UUID | None = None,
) -> dict[str, Any]:
    complaint = _get_complaint_or_404(session, complaint_id)
    target = _get_target_or_404(session, complaint_id, target_id)

    link = session.scalar(select(ReportLink).where(ReportLink.investigation_target_id == target.id))
    if link is None:
        link = ReportLink(investigation_target_id=target.id, google_doc_url=payload.google_doc_url)
        session.add(link)

    link.google_doc_url = payload.google_doc_url
    # The analyst who owns the Work Item (enforced by scope_to_user_id
    # above) and Admin may both set this, including on an existing
    # report -- correcting a wrong date is the main reason it is
    # editable, and most of this data is backfilled from before OG-PRATS
    # existed.
    #
    # Two restrictions, because this date is not cosmetic: the analyst
    # performance view measures duration from assignment to THIS date, so
    # a bad value produces a meaningless figure rather than an obvious
    # error.
    submitted_on = payload.submission_date or dt.date.today()
    if submitted_on > dt.date.today():
        raise ValueError("Submitted date cannot be in the future.")
    if target.assigned_at is not None and submitted_on < target.assigned_at.date():
        raise ValueError(
            f"Submitted date cannot be before the work was assigned "
            f"({target.assigned_at.date().isoformat()})."
        )
    link.submission_date = submitted_on
    link.analyst_name = payload.analyst_name
    link.remarks = payload.remarks
    session.flush()

    # Report Link only drives completion when Website Status = Reachable (or
    # not yet set, for legacy data) — Not Available / Other already reached
    # their own conclusion without a report, so this recompute leaves them
    # exactly as they were rather than forcing "completed" unconditionally.
    target.status = status_service.derive_target_status(
        website_status=target.website_status, has_report_link=True, has_linked_report=_has_any_report(session, target.id)[1],
    )
    session.flush()

    # "Link Work Items" -- the other Work Items selected to share THIS
    # exact submission, never a second report record. Every requested ID
    # is re-validated here against the real complaint/assignment
    # relationships (get_eligible_link_work_items), regardless of what the
    # client sent -- an ID for another complaint, another analyst's Work
    # Item, or a nonexistent target is simply dropped, never acted on.
    if payload.additional_target_ids:
        requested_ids = {UUID(tid) for tid in payload.additional_target_ids}
        eligible_targets = {
            t.id: t for t in get_eligible_link_work_items(
                session, complaint_id, target.id, restrict_to_user_id=scope_to_user_id,
            )
        }
        for additional_id in requested_ids:
            additional_target = eligible_targets.get(additional_id)
            if additional_target is None:
                continue  # not on this complaint, not this analyst's, or deleted -- silently skipped, never actioned

            additional_link = session.scalar(
                select(ReportLink).where(ReportLink.investigation_target_id == additional_target.id)
            )
            if additional_link is None:
                additional_link = ReportLink(investigation_target_id=additional_target.id, google_doc_url=link.google_doc_url)
                session.add(additional_link)
            additional_link.google_doc_url = link.google_doc_url
            additional_link.submission_date = link.submission_date
            additional_link.analyst_name = link.analyst_name
            additional_link.co_submitted_with_report_link_id = link.id
            session.flush()

            additional_target.status = status_service.derive_target_status(
                website_status=additional_target.website_status, has_report_link=True,
                has_linked_report=_has_any_report(session, additional_target.id)[1],
            )
        session.flush()

    # Propagate to this target's OTHER occurrences across complaints --
    # the same step update_target, set_target_report_reference and
    # mark_complaint_not_available already take. Submitting a report was
    # the ONE path that skipped it, so a duplicate occurrence filed under
    # another complaint kept showing Pending with no report even though
    # the identical channel had just been investigated and reported on.
    # Targets covered by "Link Work Items" above are handled the same
    # way, so one submission reaches every occurrence of every channel
    # it covered.
    from app.modules.resolution.sync_service import sync_one_indicator_group

    affected_complaint_ids: set[UUID] = {complaint.id}
    synced_targets = [target] + [
        session.get(InvestigationTarget, UUID(tid))
        for tid in (payload.additional_target_ids or [])
    ]
    for synced in synced_targets:
        if synced is not None and synced.indicator_id is not None:
            affected_complaint_ids |= sync_one_indicator_group(
                session, synced.indicator_id, exclude_target_id=synced.id,
            )

    from app.modules.resolution.resolution_service import complaint_status_for

    complaints_by_id = {
        c.id: c for c in session.scalars(select(Complaint).where(Complaint.id.in_(affected_complaint_ids))).all()
    }
    for affected_id in affected_complaint_ids:
        affected_complaint = complaints_by_id.get(affected_id)
        if affected_complaint is None:
            continue
        new_status = complaint_status_for(session, affected_id)
        if new_status is not None and new_status != affected_complaint.status:
            affected_complaint.status = new_status

    _recompute_complaint_status(session, complaint)

    from app.models.user import User
    from app.models.role import Role
    from app.modules.notifications.notification_service import (
        NOTIFICATION_REPORT_SUBMITTED,
        create_notification,
    )

    admins = session.scalars(
        select(User).where(User.role_id.in_(select(Role.id).where(Role.code == "admin")), User.is_active.is_(True))
    ).all()
    for admin in admins:
        create_notification(
            session,
            recipient_user_id=admin.id,
            notification_type=NOTIFICATION_REPORT_SUBMITTED,
            title="Report Submitted",
            message=(
                f"{payload.analyst_name or 'An analyst'} submitted a report for Complaint "
                f"{complaint.complaint_number} — {target.platform.title()} — {target.target_name}"
            ),
            complaint_id=complaint.id,
            work_item_id=target.id,
        )

    session.commit()
    return get_complaint_detail(session, complaint_id, scope_to_user_id=scope_to_user_id)


def delete_report_link(
    session: Session, complaint_id: UUID, target_id: UUID, *, scope_to_user_id: UUID | None = None
) -> dict[str, Any]:
    complaint = _get_complaint_or_404(session, complaint_id)
    target = _get_target_or_404(session, complaint_id, target_id)

    link = session.scalar(select(ReportLink).where(ReportLink.investigation_target_id == target.id))
    if link is not None:
        session.delete(link)
        session.flush()

    target.status = status_service.derive_target_status(
        website_status=target.website_status, has_report_link=False, has_linked_report=_has_any_report(session, target.id)[1],
    )
    session.flush()

    _recompute_complaint_status(session, complaint)
    session.commit()
    return get_complaint_detail(session, complaint_id, scope_to_user_id=scope_to_user_id)


# --------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------- #

def analyst_dashboard_summary(session: Session, analyst_user_id: UUID) -> dict[str, Any]:
    """Analyst dashboard: only this user's assigned targets — never org-wide data.

    Note: the target status vocabulary is pending/completed/not_available (no
    separate "in_progress" — that's a complaint-level, not target-level,
    state in this schema), so this reports those three buckets.
    """

    today_start = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)

    targets = list(
        session.scalars(
            select(InvestigationTarget).where(
                InvestigationTarget.assigned_to_user_id == analyst_user_id,
                InvestigationTarget.deleted_at.is_(None),
            )
        ).all()
    )
    status_counts = {
        status_service.TARGET_PENDING: 0,
        status_service.TARGET_COMPLETED: 0,
        status_service.TARGET_NOT_AVAILABLE: 0,
    }
    for target in targets:
        status_counts[target.status] = status_counts.get(target.status, 0) + 1

    complaints_by_id = {
        c.id: c
        for c in session.scalars(
            select(Complaint).where(
                Complaint.id.in_({t.complaint_id for t in targets}), Complaint.deleted_at.is_(None)
            )
        ).all()
    } if targets else {}
    links_by_target = _report_links_by_target(session, [t.id for t in targets])

    # Report relationship (Primary/Linked + which report), via the SAME
    # WorkItemReport table _attach_duplicate_and_report_context already
    # reads for Complaint Details -- one batched query, not N+1, and not
    # a second "what report is this Work Item on" implementation.
    from app.models.report_intelligence_document import ReportIntelligenceDocument
    from app.models.work_item_report import WorkItemReport

    target_ids = [t.id for t in targets]
    report_doc_by_target: dict[UUID, dict[str, str | None]] = {}
    if target_ids:
        doc_rows = session.execute(
            select(WorkItemReport.investigation_target_id, ReportIntelligenceDocument.id, ReportIntelligenceDocument.report_name)
            .join(ReportIntelligenceDocument, ReportIntelligenceDocument.id == WorkItemReport.report_document_id)
            .where(WorkItemReport.investigation_target_id.in_(target_ids))
        ).all()
        for tid, rid, rname in doc_rows:
            report_doc_by_target[tid] = {"report_document_id": str(rid), "report_name": rname}

    def _brief(target: InvestigationTarget) -> dict[str, Any]:
        complaint = complaints_by_id.get(target.complaint_id)
        link = links_by_target.get(target.id)
        doc_info = report_doc_by_target.get(target.id)
        # Primary = submitted its OWN report (a report_link that isn't
        # itself a "Link Work Items" rider on someone else's submission).
        # Linked = covered by a report through either mechanism -- an
        # existing document reference, or riding along on a co-submission
        # that hasn't been ingested into a document yet.
        is_primary = bool(link) and not link.co_submitted_with_report_link_id
        is_linked = bool(doc_info) or (bool(link) and bool(link.co_submitted_with_report_link_id))
        return {
            "target_id": str(target.id),
            "complaint_id": str(complaint.id) if complaint else None,
            "complaint_number": complaint.complaint_number if complaint else None,
            "platform": target.platform,
            "target_name": target.target_name,
            "target_url": target.target_url,
            "status": target.status,
            "assigned_at": target.assigned_at.isoformat() if target.assigned_at else None,
            # The date the analyst is scheduled to work it (null = not
            # scheduled ahead). Separate from status: a Pending item
            # scheduled for next week is still Pending.
            "scheduled_for": target.scheduled_for.isoformat() if target.scheduled_for else None,
            "priority": complaint.priority if complaint else None,
            "updated_at": target.updated_at,
            "report_date": link.submission_date if link else None,
            "report_document_id": doc_info["report_document_id"] if doc_info else None,
            "report_name": doc_info["report_name"] if doc_info else None,
            "report_relationship": "primary" if is_primary else ("linked" if is_linked else None),
        }

    recently_assigned = sorted(targets, key=lambda t: t.updated_at, reverse=True)[:5]
    recently_completed = sorted(
        (t for t in targets if t.status == status_service.TARGET_COMPLETED),
        key=lambda t: t.updated_at, reverse=True,
    )[:5]

    # "Today's Work" -- this analyst's own targets touched today, by any of
    # the three ways a target can be "touched": newly assigned, completed,
    # or simply updated (remarks/result changed, etc.). A target can match
    # more than one of these -- e.g. assigned AND completed the same day --
    # and still appears once, since this is "what did I touch today", not
    # three independent buckets that must sum to the list length.
    #
    # Scheduled-ahead work is taken OUT of Today's Work: an item assigned
    # today but scheduled for 29 September belongs to Upcoming Work, not
    # here. Only while it is still OPEN -- once completed (even early) it
    # follows the normal completed-work behaviour below, and is never
    # pulled back into Today's Work by its schedule.
    from app.modules.complaints.activity_service import application_today

    today = application_today()

    def _scheduled_ahead(t: InvestigationTarget) -> bool:
        return (
            t.scheduled_for is not None and t.scheduled_for > today
            and t.status == status_service.TARGET_PENDING
        )

    todays_targets = [
        t for t in targets
        if not _scheduled_ahead(t)
        and ((t.assigned_at and t.assigned_at >= today_start) or (t.updated_at and t.updated_at >= today_start))
    ]

    # Upcoming Work: open items scheduled after today, nearest date first,
    # grouped by that date. Status is untouched -- this is a schedule, not
    # a status.
    upcoming_targets = sorted(
        (t for t in targets if _scheduled_ahead(t)),
        key=lambda t: (t.scheduled_for, t.assigned_at or t.created_at),
    )
    upcoming_groups: list[dict[str, Any]] = []
    for target in upcoming_targets:
        key = target.scheduled_for.isoformat()
        if not upcoming_groups or upcoming_groups[-1]["date"] != key:
            upcoming_groups.append({"date": key, "items": []})
        upcoming_groups[-1]["items"].append(_brief(target))

    todays_work = {
        "assigned_today": sum(
            1 for t in targets if t.assigned_at and t.assigned_at >= today_start and not _scheduled_ahead(t)
        ),
        "completed_today": sum(
            1 for t in targets if t.status == status_service.TARGET_COMPLETED and t.updated_at and t.updated_at >= today_start
        ),
        "items": [_brief(t) for t in sorted(todays_targets, key=lambda t: t.updated_at, reverse=True)],
    }

    # "My Complaints" -- the complaint-centric view: what am I actually
    # working ON, not just a flat list of individual targets. Grouped from
    # the exact same `targets` already fetched above, no separate query.
    targets_by_complaint: dict[UUID, list[InvestigationTarget]] = {}
    for target in targets:
        targets_by_complaint.setdefault(target.complaint_id, []).append(target)

    def _complaint_summary(complaint_id: UUID, complaint_targets: list[InvestigationTarget]) -> dict[str, Any]:
        from app.modules.complaints.dashboard_stats import _duplicate_work_item_ids

        complaint = complaints_by_id.get(complaint_id)
        duplicate_ids, _ = _duplicate_work_item_ids(complaint_targets)
        return {
            "complaint_id": str(complaint_id),
            "complaint_number": complaint.complaint_number if complaint else None,
            "complaint_status": complaint.status if complaint else None,
            "priority": complaint.priority if complaint else None,
            "total_work_items": len(complaint_targets),
            "completed": sum(1 for t in complaint_targets if t.status == status_service.TARGET_COMPLETED and t.id not in duplicate_ids),
            "pending": sum(1 for t in complaint_targets if t.status == status_service.TARGET_PENDING and t.id not in duplicate_ids),
            "not_available": sum(1 for t in complaint_targets if t.status == status_service.TARGET_NOT_AVAILABLE and t.id not in duplicate_ids),
            "restricted": sum(1 for t in complaint_targets if t.status == status_service.TARGET_RESTRICTED and t.id not in duplicate_ids),
            "duplicate": len(duplicate_ids),
            "last_updated": max((t.updated_at for t in complaint_targets), default=None),
        }

    my_complaints = [_complaint_summary(cid, cts) for cid, cts in targets_by_complaint.items()]
    # Complaints that still have pending work surface first (most
    # actionable), each group then ordered by most recently touched.
    my_complaints.sort(
        key=lambda c: (
            c["pending"] == 0,
            -(c["last_updated"].timestamp() if c["last_updated"] else 0),
        )
    )

    return {
        "status_counts": status_counts,
        "total_assigned": len(targets),
        "recently_assigned": [_brief(t) for t in recently_assigned],
        "recently_completed": [_brief(t) for t in recently_completed],
        "todays_work": todays_work,
        "upcoming_work": {"count": len(upcoming_targets), "groups": upcoming_groups},
        "my_complaints": my_complaints,
        # Every currently-assigned Work Item (pending AND completed), each
        # carrying its OWN assigned_at -- the frontend groups the pending
        # ones by this actual assignment date (never complaint creation
        # date), and moves a Work Item out of its pending group the moment
        # its status changes, while the assignment date itself remains
        # visible as historical information either way.
        "all_assigned_items": [_brief(t) for t in targets],
    }


def dashboard_summary(session: Session) -> dict[str, Any]:
    complaints = list(
        session.scalars(select(Complaint).where(Complaint.deleted_at.is_(None))).all()
    )
    complaint_ids = [c.id for c in complaints]
    targets = list(
        session.scalars(
            select(InvestigationTarget).where(
                InvestigationTarget.complaint_id.in_(complaint_ids),
                InvestigationTarget.deleted_at.is_(None),
                TOP_LEVEL_ONLY,
            )
        ).all()
    ) if complaint_ids else []

    status_counts = {
        status_service.COMPLAINT_PENDING: 0,
        status_service.COMPLAINT_IN_PROGRESS: 0,
        status_service.COMPLAINT_PARTIALLY_COMPLETED: 0,
        status_service.COMPLAINT_COMPLETED: 0,
        status_service.COMPLAINT_CLOSED: 0,
        status_service.COMPLAINT_NOT_AVAILABLE: 0,
        status_service.COMPLAINT_NOT_APPLICABLE: 0,
        status_service.COMPLAINT_SKIPPED: 0,
    }
    for complaint in complaints:
        status_counts[complaint.status] = status_counts.get(complaint.status, 0) + 1

    # NOTE: platform counts now come from dashboard_stats as DISTINCT COMPLAINTS
    # per platform. The old target-counting version was removed — it reported
    # "2 websites" for one complaint holding two website work items.
    from app.modules.complaints.dashboard_stats import _duplicate_work_item_ids

    duplicate_ids, _ = _duplicate_work_item_ids(targets)
    platform_counts = {platform: 0 for platform in ("website", "telegram", "android", "ios", "other")}
    for target in targets:
        if target.id in duplicate_ids:
            continue
        platform_counts[target.platform] = platform_counts.get(target.platform, 0) + 1

    # Reports Required / Submitted / Pending are deliberately NOT computed
    # here. Counting one report per imported target was wrong — duplicate
    # targets collapse to a single Indicator, so the real figure cannot be
    # known until the Report Linking Engine exists. The Indicator Registry
    # stats below replace them for now.
    recent = list_complaints(
        session, q=None, platforms=None, statuses=None, sort_by="created_at", sort_order="desc",
        page=1, page_size=10,
    )["items"]

    now = dt.datetime.now(dt.timezone.utc)
    attention_counts = {
        "unassigned_low": 0, "unassigned_medium": 0, "unassigned_high": 0,
        "pending_low": 0, "pending_medium": 0, "pending_high": 0,
    }
    for target in targets:
        unassigned = aging.compute_unassigned_aging(target, now)
        if unassigned:
            attention_counts[unassigned["level"]] += 1
        pending = aging.compute_pending_aging(target, now)
        if pending:
            attention_counts[pending["level"]] += 1

    return {
        "total_complaints": len(complaints),
        "status_counts": status_counts,
        "platform_work_items": platform_counts,
        "work_items_needing_attention": attention_counts,
        **_safe_dashboard_stats(session),
        **_safe_operations_monitor(session),
        "recent_complaints": recent,
        "generated_at": dt.datetime.now(dt.timezone.utc),
    }


def _safe_operations_monitor(session: Session) -> dict[str, Any]:
    """Wrapped the same way _safe_dashboard_stats is -- a dashboard load
    must never fail outright because one additional panel's query hit an
    unexpected edge case."""

    try:
        from app.modules.complaints.dashboard_stats import operations_monitor_stats

        return operations_monitor_stats(session)
    except Exception:  # noqa: BLE001 - dashboard must render regardless
        logger.warning("operations_monitor_unavailable", exc_info=True)
        return {"todays_activity": {}, "analyst_activity": [], "overdue_pending": []}


def _safe_dashboard_stats(session: Session) -> dict[str, Any]:
    """Indicator figures for the dashboard, sourced from the Resolution
    Service — the single authority. Wrapped so a dashboard load never fails
    if migration 0021 hasn't been applied or resolutions haven't run yet."""

    try:
        from app.modules.complaints.dashboard_stats import complaint_dashboard_stats

        return complaint_dashboard_stats(session)
    except Exception:  # noqa: BLE001 - dashboard must render regardless
        logger.warning("resolution_dashboard_stats_unavailable", exc_info=True)
        return {
            "complaint_overview": {}, "platform_complaints": {},
            "work_item_overview": {}, "report_coverage": {},
        }
