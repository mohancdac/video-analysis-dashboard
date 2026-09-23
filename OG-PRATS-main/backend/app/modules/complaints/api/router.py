"""HTTP adapter for the complaint operations workflow — now RBAC-protected.

Routes are intentionally listed with full paths (rather than a shared
`prefix=`) so `/complaints/...` and `/dashboard/...` can live in one router,
mirroring how `report_intelligence`'s router is mounted in `app/main.py`.

Authorization summary (Admin vs Analyst):
  - Admin: full access to every route below.
  - Analyst: read-only on complaints/targets they're NOT assigned to; can
    only edit remarks/not-available/report-link on their OWN assigned
    targets; cannot create/edit/delete complaints, add/assign/delete
    targets, export org-wide data, or manage users.
"""

from __future__ import annotations

import datetime as dt
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_database_session
from app.modules.auth.dependencies import CurrentUser, get_current_user, require_admin, require_admin_or_m_admin
from app.modules.complaints import bulk_import_service, repository
from app.modules.complaints.bulk_import_schemas import BulkImportCommitRequest
from app.modules.complaints.envelope import success
from app.modules.complaints.intelligence_search_service import search_previous_investigations
from app.modules.complaints.schemas import (
    PLATFORMS,
    AnalystTargetUpdate,
    BulkAssignmentUpdate,
    BulkAutoAssignRequest,
    ComplaintCreate,
    ComplaintPriorityUpdate,
    ComplaintUpdate,
    BulkTargetEntry,
    InvestigationTargetCreate,
    InvestigationTargetUpdate,
    PreviousInvestigationSearchRequest,
    ReportLinkUpsert,
    ReportReferenceUpdate,
    TargetAssignmentUpdate,
    WorkItemPriorityUpdate,
    WorkItemRemarksUpdate,
)

router = APIRouter(tags=["Complaint Operations"])


def _require_own_target_or_admin(
    session: Session, complaint_id: UUID, target_id: UUID, current_user: CurrentUser
) -> None:
    """Analysts may only touch a target they are assigned to; Admins may touch any."""

    if current_user.role == "admin":
        return
    target = repository.get_target_for_authorization(session, complaint_id, target_id)  # 404s if wrong complaint
    if str(target.assigned_to_user_id) != current_user.id:
        raise HTTPException(status_code=403, detail="You are not assigned to this investigation target.")


def _redact_google_doc_urls(data):
    """Recursively strips 'google_doc_url' from any nested dict/list
    structure -- used for M-Admin responses, so the Google Docs source
    link is removed from the JSON payload itself before it's ever sent,
    regardless of how deeply it's nested (complaint -> targets ->
    report_link -> google_doc_url, or any other shape)."""

    if isinstance(data, dict):
        return {k: _redact_google_doc_urls(v) for k, v in data.items() if k != "google_doc_url"}
    if isinstance(data, list):
        return [_redact_google_doc_urls(item) for item in data]
    return data


def _require_assigned_complaint_or_admin(session: Session, complaint_id: UUID, current_user: CurrentUser) -> None:
    """Deprecated as a visibility gate — every analyst can now view every
    complaint (team visibility). Kept only so 404-on-missing-complaint still
    happens consistently; no longer restricts by assignment."""

    repository.assert_complaint_exists(session, complaint_id)


# --------------------------------------------------------------------- #
# Complaints
# --------------------------------------------------------------------- #

@router.get("/work-items")
def list_work_items(
    platform: str = Query(pattern="^(website|telegram|android|ios|other)$"),
    status: list[str] | None = Query(default=None, description="One or more of: completed, pending, not_available, duplicate. OR-combined."),
    search_target: str | None = Query(default=None, max_length=200, description="Case-insensitive substring match against the Work Item's name or URL."),
    search_complaint: str | None = Query(default=None, max_length=200, description="Case-insensitive substring match against the parent Complaint Number."),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    session: Session = Depends(get_database_session),
):
    """Cross-complaint Work Item listing, filtered by platform (and
    optionally status/search) at the SQL level -- built for the Dashboard's
    platform cards, which had nowhere to navigate to before (every
    existing endpoint scopes to one complaint at a time).

    Report resolution follows the duplicate -> original chain: a
    duplicate Work Item with no report of its own is NOT simply "No
    Report" -- if its `duplicate_of_target_id` points at an original
    that DOES have a report, that report is surfaced here as
    `report_link_id` (via_original=True), never a new/duplicate report.

    `search_target` and `search_complaint` are independent filters, both
    AND-combined with each other and with the OR-combined `status`
    checkboxes -- so "Telegram" + "pending" + "acme" narrows to pending
    Telegram Work Items whose target name/URL contains "acme", not any one
    of those alone.

    The `summary` block in `meta` is deliberately computed from the
    platform alone, ignoring status/search -- it must always match the
    Dashboard's own platform-wise Work Item count (see
    dashboard_stats.platform_work_item_stats), which itself is a fixed,
    unfiltered figure.
    """
    from sqlalchemy.orm import aliased

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget
    from app.models.report_link import ReportLink
    from app.models.user import User
    from app.modules.complaints.dashboard_stats import platform_work_item_stats

    OriginalTarget = aliased(InvestigationTarget)
    OriginalReportLink = aliased(ReportLink)
    OriginalComplaint = aliased(Complaint)

    # Sub-work-items (websites discovered in a Telegram channel's
    # evidence) are children of their Telegram Work Item, not independent
    # Work Items, so they never appear on this cross-complaint listing --
    # which also keeps it equal to the Dashboard's platform counts, since
    # platform_work_item_stats applies the same exclusion.
    base_filter = (
        (InvestigationTarget.platform == platform)
        & (InvestigationTarget.deleted_at.is_(None))
        & InvestigationTarget.discovered_from_target_id.is_(None)
    )

    if status:
        status_conditions = []
        if "completed" in status:
            status_conditions.append(InvestigationTarget.status == "completed")
        if "pending" in status:
            status_conditions.append(InvestigationTarget.status == "pending")
        if "not_available" in status:
            status_conditions.append(InvestigationTarget.status == "not_available")
        if "restricted" in status:
            status_conditions.append(InvestigationTarget.status == "restricted")
        if "duplicate" in status:
            status_conditions.append(InvestigationTarget.investigation_classification == "duplicate")
        if status_conditions:
            from sqlalchemy import or_
            base_filter = base_filter & or_(*status_conditions)

    if search_target:
        like = f"%{search_target.strip()}%"
        base_filter = base_filter & (
            InvestigationTarget.target_name.ilike(like) | InvestigationTarget.target_url.ilike(like)
        )

    if search_complaint:
        like = f"%{search_complaint.strip()}%"
        base_filter = base_filter & Complaint.complaint_number.ilike(like)

    # `search_complaint` needs the Complaint join even for the bare count,
    # so this join is unconditional here (unlike the old version, which
    # only needed Complaint for display columns in the row query below).
    total_items = session.scalar(
        select(func.count())
        .select_from(InvestigationTarget)
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .where(base_filter)
    )

    stmt = (
        select(
            InvestigationTarget, Complaint.complaint_number, User.full_name,
            ReportLink.id, ReportLink.google_doc_url, OriginalReportLink.id, OriginalReportLink.google_doc_url,
            OriginalComplaint.complaint_number,
        )
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .outerjoin(User, User.id == InvestigationTarget.assigned_to_user_id)
        .outerjoin(ReportLink, ReportLink.investigation_target_id == InvestigationTarget.id)
        .outerjoin(OriginalTarget, OriginalTarget.id == InvestigationTarget.duplicate_of_target_id)
        .outerjoin(OriginalReportLink, OriginalReportLink.investigation_target_id == OriginalTarget.id)
        .outerjoin(OriginalComplaint, OriginalComplaint.id == OriginalTarget.complaint_id)
        .where(base_filter)
        .order_by(InvestigationTarget.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = session.execute(stmt).all()

    items = []
    targets_for_enrichment = []
    for (target, complaint_number, assignee_name, own_report_id, own_google_doc_url,
         original_report_id, original_google_doc_url, original_complaint_number) in rows:
        report_link_id = own_report_id or original_report_id
        google_doc_url = own_google_doc_url or original_google_doc_url
        items.append({
            "id": str(target.id),
            "complaint_id": str(target.complaint_id),
            "complaint_number": complaint_number,
            "platform": target.platform,
            "target_name": target.target_name,
            "target_url": target.target_url,
            "assigned_to_name": assignee_name,
            "status": target.status,
            "priority": target.priority,
            "investigation_classification": target.investigation_classification,
            "duplicate_of_complaint_number": original_complaint_number,
            "created_at": target.created_at.isoformat() if target.created_at else None,
            "report_link_id": str(report_link_id) if report_link_id else None,
            "google_doc_url": google_doc_url,
            "availability_status": target.availability_status,
            "report_via_original": own_report_id is None and original_report_id is not None,
        })
        targets_for_enrichment.append(target)

    # A Work Item's report can come from either of two independent
    # relationships: an analyst's own submitted report (ReportLink, handled
    # entirely above) or an Admin's "Link Existing Report" attachment
    # (WorkItemReport -> ReportIntelligenceDocument). This endpoint used to
    # only know about the first, so a Work Item with ONLY a linked-existing
    # report showed as "No Report" here even though Complaint Details
    # correctly showed it. Reusing the exact same helper Complaint Details
    # already uses (not a second, parallel implementation) closes that gap,
    # including the same duplicate -> original inheritance chain.
    from app.modules.complaints.repository import _attach_duplicate_and_report_context

    _attach_duplicate_and_report_context(session, targets_for_enrichment, items)
    for item in items:
        item["report_via_original"] = item["report_via_original"] or (
            item["report_document_id"] is not None and not item.get("report_document_owned_directly", True)
        )
        item.pop("report_document_owned_directly", None)
        item.pop("duplicate_of_target_name", None)  # this endpoint already has its own duplicate_of_complaint_number
        item["has_report"] = bool(item.get("google_doc_url")) or item.get("report_document_id") is not None

    # Scraper status enrichment (deferred feature, never part of this
    # deployment) removed -- it referenced app.modules.telegram_scraper,
    # a module that doesn't exist here, and crashed every request to
    # this endpoint for platform="telegram" specifically (every other
    # platform skipped this block entirely and worked fine).

    return success(
        items,
        message=f"{total_items} {platform} Work Item(s).",
        meta={
            "pagination": {
                "page": page, "page_size": page_size, "total_items": total_items,
                "total_pages": max(1, (total_items + page_size - 1) // page_size),
            },
            "summary": platform_work_item_stats(session, platform),
        },
    )


@router.get("/complaints/register-export", dependencies=[Depends(require_admin_or_m_admin)])
def complaint_register_export(session: Session = Depends(get_database_session)):
    """The Complaint Register (all) export: every complaint ordered by
    complaint number ascending (numerically), plus an Application Summary
    of Work Item counts per display-status bucket and platform.

    Admin/M-Admin only, like every other export. Aggregated here so the
    spreadsheet uses the same status resolution and platform counts as the
    rest of the app rather than recomputing them in the browser.
    """

    from app.modules.complaints import register_export_service

    return success(register_export_service.register_export(session))


@router.get("/complaints/duplicates-export")
def get_complaints_duplicates_export(
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Backs the Export page's dedicated Duplicates sheet -- every complaint
    involved in a duplicate relationship, which one is the original, which
    complaint each duplicate is a duplicate OF, and how many times each
    original has been duplicated. Global (not scoped to the Complaints
    list's own filters), since this is an intrinsic property of the
    complaint, not something that should change with an unrelated filter."""

    return success(repository.get_complaint_duplicate_relationships(session))


@router.get("/complaints")
def list_complaints(
    q: str | None = Query(default=None, max_length=200),
    platform: list[str] | None = Query(default=None),
    status: list[str] | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    all: bool = Query(default=False, description="Return every matching row, ignoring pagination. Admin-only (Export)."),
    deleted: bool = Query(default=False, description="List soft-deleted complaints instead of active ones. Admin-only."),
    dashboard_category: str | None = Query(
        default=None,
        pattern="^(fully_completed|partially_completed|pending_in_progress|not_available"
                "|not_applicable|skipped|effective|duplicate_complaints)$",
        description="Filter by the exact same classification the Dashboard's Complaint Overview cards use.",
    ),
    aging_level: str | None = Query(
        default=None,
        pattern="^(unassigned_low|unassigned_medium|unassigned_high|pending_low|pending_medium|pending_high)$",
        description="Filter by the exact same aging classification the Dashboard's Work Items Needing Attention cards use.",
    ),
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    if deleted and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Only Admins can view deleted complaints.")

    # `all=true` is used for two very different things: an Admin export,
    # and the Complaints page's natural sort, which needs every row
    # because "194-2026" before "95-2026" cannot be expressed in SQL.
    # Refusing it outright to analysts broke the SECOND case -- sorting
    # by Complaint Number is the page's DEFAULT, so every analyst hit a
    # 403 on load and saw "Unable to load complaints".
    #
    # Capping instead of refusing keeps the page working while leaving
    # genuine bulk extraction Admin-only: an analyst gets enough rows to
    # sort and browse, never an unbounded dump of the whole table.
    non_admin_all_cap: int | None = None
    if all and current_user.role not in ("admin", "m_admin"):
        non_admin_all_cap = 500

    # Analyst scoping: an analyst sees ONLY complaints where they have an
    # assigned Work Item, not every complaint on file. Admin and M-Admin
    # keep full visibility.
    #
    # The repository already implemented this filter (and its docstring
    # says so) -- the endpoint was simply passing None, so the scoping
    # never took effect.
    scope_to_user_id = UUID(current_user.id) if current_user.role == "analyst" else None

    result = repository.list_complaints(
        session, q=q, platforms=platform, statuses=status, sort_by=sort_by, sort_order=sort_order,
        page=page, page_size=page_size, return_all=all, assigned_to_user_id=scope_to_user_id,
        deleted_only=deleted,
        dashboard_category=dashboard_category,
        aging_level=aging_level,
    )
    items = result["items"]
    if non_admin_all_cap is not None:
        items = items[:non_admin_all_cap]
    if current_user.role == "m_admin":
        items = _redact_google_doc_urls(items)
    return success(items, meta={"pagination": result["pagination"], "summary": result["summary"]})


@router.post("/complaints", status_code=201, dependencies=[Depends(require_admin_or_m_admin)])
def create_complaint(
    payload: ComplaintCreate, session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    if current_user.role == "m_admin" and payload.targets:
        # M-Admin can create a complaint, but never Work Items -- the
        # existing schema allows passing targets at creation time, which
        # would otherwise let M-Admin cross into Work Item territory.
        raise HTTPException(status_code=403, detail="M-Admin cannot create Work Items.")
    data = repository.create_complaint(session, payload)

    if current_user.role == "m_admin":
        from app.models.user import User
        from app.models.role import Role
        from app.modules.notifications.notification_service import NOTIFICATION_COMPLAINT_CREATED, create_notification

        new_complaint_id = UUID(data["complaint"]["id"])
        admins = session.scalars(
            select(User).where(User.role_id.in_(select(Role.id).where(Role.code == "admin")), User.is_active.is_(True))
        ).all()
        for admin in admins:
            create_notification(
                session,
                recipient_user_id=admin.id,
                notification_type=NOTIFICATION_COMPLAINT_CREATED,
                title="New Complaint Created",
                message=f"Complaint {payload.complaint_number} was created by {current_user.full_name} (M-Admin).",
                complaint_id=new_complaint_id,
            )
        session.commit()

    return success(data, message="Complaint created.", status_code=201)


@router.get("/complaints/{complaint_id}")
def get_complaint(
    complaint_id: UUID,
    include_previous_investigation: bool = Query(default=False),
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    _require_assigned_complaint_or_admin(session, complaint_id, current_user)
    scope = None if current_user.role in ("admin", "m_admin") else UUID(current_user.id)
    return success(
        repository.get_complaint_detail(
            session, complaint_id, include_previous_investigation=include_previous_investigation,
            scope_to_user_id=scope,
        )
    )


@router.patch("/complaints/{complaint_id}", dependencies=[Depends(require_admin)])
def update_complaint(
    complaint_id: UUID, payload: ComplaintUpdate, session: Session = Depends(get_database_session)
):
    data = repository.update_complaint(session, complaint_id, payload)
    return success(data, message="Complaint updated.")


@router.patch("/complaints/{complaint_id}/priority", dependencies=[Depends(require_admin_or_m_admin)])
def update_complaint_priority(
    complaint_id: UUID, payload: ComplaintPriorityUpdate, session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    """The ONLY way M-Admin can modify a complaint -- reuses the existing
    update_complaint mechanism underneath (true partial update, only
    priority is ever touched), then notifies every Admin, but ONLY when
    the priority genuinely changed."""

    from app.models.complaint import Complaint

    complaint = session.get(Complaint, complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found.")
    old_priority = complaint.priority

    data = repository.update_complaint(session, complaint_id, ComplaintUpdate(priority=payload.priority))

    if payload.priority != old_priority:
        import datetime as _dt

        from app.models.user import User
        from app.models.role import Role
        from app.modules.notifications.notification_service import NOTIFICATION_PRIORITY_CHANGED, create_notification

        admins = session.scalars(
            select(User).where(User.role_id.in_(select(Role.id).where(Role.code == "admin")), User.is_active.is_(True))
        ).all()
        now = _dt.datetime.now(_dt.timezone.utc)
        for admin in admins:
            create_notification(
                session,
                recipient_user_id=admin.id,
                notification_type=NOTIFICATION_PRIORITY_CHANGED,
                title="Complaint Priority Changed",
                message=(
                    f"Complaint {complaint.complaint_number} priority changed from "
                    f"{old_priority.title()} to {payload.priority.title()} by {current_user.full_name} "
                    f"at {now.strftime('%Y-%m-%d %H:%M UTC')}."
                ),
                complaint_id=complaint_id,
            )
        session.commit()

    return success(data, message="Priority updated.")


@router.patch(
    "/complaints/{complaint_id}/targets/{target_id}/priority", dependencies=[Depends(require_admin_or_m_admin)],
)
def update_work_item_priority(
    complaint_id: UUID, target_id: UUID, payload: WorkItemPriorityUpdate,
    session: Session = Depends(get_database_session),
):
    """Priority-only -- never touches status, assignment, remarks, or the
    report link. Deliberately independent of Complaint.priority (never
    reads or writes it). No notification: not explicitly required for
    Work Item priority, unlike complaint priority."""

    target = repository._get_target_or_404(session, complaint_id, target_id)
    target.priority = payload.priority
    session.commit()
    return success({"id": str(target.id), "priority": target.priority}, message="Work Item priority updated.")


@router.patch(
    "/complaints/{complaint_id}/targets/{target_id}/remarks", dependencies=[Depends(require_admin_or_m_admin)],
)
def update_work_item_remarks(
    complaint_id: UUID, target_id: UUID, payload: WorkItemRemarksUpdate,
    session: Session = Depends(get_database_session),
):
    """Remarks-only -- never touches status, priority, assignment, or the
    report link, and never requires a report to exist."""

    target = repository._get_target_or_404(session, complaint_id, target_id)
    target.remarks = payload.remarks
    session.commit()
    return success({"id": str(target.id), "remarks": target.remarks}, message="Work Item remarks updated.")


@router.delete("/complaints/{complaint_id}", dependencies=[Depends(require_admin)])
def delete_complaint(
    complaint_id: UUID, session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user)
):
    data = repository.delete_complaint(session, complaint_id, deleted_by_user_id=UUID(current_user.id))
    return success(data, message="Complaint moved to Deleted Complaints. It remains stored, not permanently removed.")


@router.post("/complaints/{complaint_id}/restore", dependencies=[Depends(require_admin)])
def restore_complaint(complaint_id: UUID, session: Session = Depends(get_database_session)):
    data = repository.restore_complaint(session, complaint_id)
    return success(data, message="Complaint restored.")


# --------------------------------------------------------------------- #
# Investigation targets
# --------------------------------------------------------------------- #

def _schedule_initial_health_checks(background_tasks: BackgroundTasks, target_ids: list[str]) -> None:
    """Queue the EXISTING website checker for newly created Work Items.

    Shared by every Work Item creation path (single add, bulk paste, bulk
    from PDF) so a website gets its initial health check regardless of
    how it was added -- previously only the bulk-paste endpoint did this,
    so an individually added website was never checked at all.

    Runs in the background with its OWN session: the check makes real
    network requests, and holding the request's transaction open for
    them would make adding a Work Item as slow as the slowest site.
    """

    if not target_ids:
        return

    def _run(ids: list[str]) -> None:
        from app.database.session import create_session_factory
        from app.modules.reverification.engine import run_initial_check

        bg_session = create_session_factory()()
        try:
            for tid in ids:
                try:
                    run_initial_check(bg_session, UUID(tid))
                except Exception:  # noqa: BLE001 - one failed initial check must never stop the rest
                    import logging

                    logging.getLogger(__name__).exception(
                        "initial_health_check_batch_item_failed", extra={"target_id": tid},
                    )
        finally:
            bg_session.close()

    background_tasks.add_task(_run, target_ids)


@router.post("/complaints/{complaint_id}/targets", status_code=201, dependencies=[Depends(require_admin)])
def add_target(
    complaint_id: UUID, payload: InvestigationTargetCreate, background_tasks: BackgroundTasks,
    preview: bool = False,
    session: Session = Depends(get_database_session),
):
    data = repository.add_target(session, complaint_id, payload, dry_run=preview)
    if preview:
        return success(data)

    # An individually added website never got its initial health check --
    # only the bulk-paste path scheduled one, which is why "add one
    # website" always showed no health status.
    created_id = data.get("created_target_id")
    if created_id:
        _schedule_initial_health_checks(background_tasks, [str(created_id)])

    return success(data, message="Investigation target added.", status_code=201)


@router.post(
    "/complaints/{complaint_id}/targets/bulk", status_code=201, dependencies=[Depends(require_admin)]
)
def bulk_add_targets(
    complaint_id: UUID, payload: BulkTargetEntry, background_tasks: BackgroundTasks, preview: bool = False,
    session: Session = Depends(get_database_session),
):
    data = repository.bulk_add_targets(
        session, complaint_id, payload.text, dry_run=preview,
        assigned_to_user_id=payload.assigned_to_user_id, assignments_by_index=payload.assignments_by_index,
    )
    if preview:
        return success(data)

    created_target_ids = data.get("created_target_ids") or []
    _schedule_initial_health_checks(background_tasks, [str(tid) for tid in created_target_ids])

    summary = data["summary"]
    invalid_suffix = f", {summary['invalid']} invalid" if summary["invalid"] else ""
    message = (
        f"{summary['created']} Work Item(s) created "
        f"({summary['duplicates']} duplicate, {summary['previously_not_available']} previously not available, "
        f"{summary['existing_report_found']} existing report found, {summary['new_investigation']} new"
        f"{invalid_suffix})."
    )
    if data.get("warning"):
        message = f"{message} {data['warning']}"
    return success(data, message=message, status_code=201)


@router.post(
    "/complaints/{complaint_id}/targets/bulk-from-pdf", status_code=201, dependencies=[Depends(require_admin)]
)
def bulk_add_targets_from_pdf(
    complaint_id: UUID, background_tasks: BackgroundTasks, preview: bool = False,
    file: UploadFile = File(...), assigned_to_user_id: str | None = Form(default=None),
    session: Session = Depends(get_database_session),
):
    """Same Bulk Add pipeline as POST .../targets/bulk above -- the only
    difference is where the pasted-text-shaped input comes from. The
    PDF's extracted text is handed to the exact same
    create_work_items_from_bulk_text pipeline (by calling bulk_add_targets
    above directly), so every parsing/classification/duplicate-detection
    rule behaves identically whether the analyst pasted text directly or
    uploaded a PDF containing it -- never a second, parallel pipeline.
    """

    from app.modules.complaints import bulk_entry_service

    content = file.file.read()
    try:
        text = bulk_entry_service.extract_text_from_pdf(content)
    except bulk_entry_service.BulkPdfExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    if not text.strip():
        raise HTTPException(
            status_code=422,
            detail="No extractable text was found in this PDF (it may be a scanned image with no text layer).",
        )

    payload = BulkTargetEntry(text=text, assigned_to_user_id=assigned_to_user_id, assignments_by_index=None)
    return bulk_add_targets(complaint_id, payload, background_tasks, preview=preview, session=session)


@router.post("/complaints/{complaint_id}/targets/{target_id}/mark-in-progress")
def mark_target_in_progress_endpoint(
    complaint_id: UUID, target_id: UUID, current_user: CurrentUser = Depends(get_current_user),
    session: Session = Depends(get_database_session),
):
    _require_own_target_or_admin(session, complaint_id, target_id, current_user)
    data = repository.mark_target_in_progress(session, complaint_id, target_id)
    return success(data)


@router.patch("/complaints/{complaint_id}/targets/{target_id}")
def update_target(
    complaint_id: UUID,
    target_id: UUID,
    payload: dict,
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    _require_own_target_or_admin(session, complaint_id, target_id, current_user)

    # Analysts get the narrower field set (no platform/name/URL edits — that's
    # Admin's "Edit Investigation Targets" permission); Admins get the full one.
    try:
        validated = (
            InvestigationTargetUpdate(**payload) if current_user.role == "admin" else AnalystTargetUpdate(**payload)
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    scope = None if current_user.role == "admin" else UUID(current_user.id)
    data = repository.update_target(session, complaint_id, target_id, validated, scope_to_user_id=scope)
    return success(data, message="Investigation target updated.")


@router.delete("/complaints/{complaint_id}/targets/{target_id}", dependencies=[Depends(require_admin)])
def delete_target(complaint_id: UUID, target_id: UUID, session: Session = Depends(get_database_session)):
    data = repository.delete_target(session, complaint_id, target_id)
    return success(data, message="Investigation target removed.")


def _resolve_assigned_at(value) -> dt.datetime | None:
    """Normalise a supplied assignment date, or None for "use now".

    A bare DATE is anchored to 00:00 UTC. That is deliberate and
    documented: falling back to the current clock time would stamp
    backfilled historical work with whatever hour the Admin happened to
    do the data entry, which is meaningless and would distort the
    duration figures the analyst performance view derives from it.

    A future date is refused. Assignment records work that was actually
    given out; a date that has not happened yet is a typo, and silently
    accepting it would put the Work Item in a period that does not exist.
    """

    if value is None:
        return None

    if isinstance(value, dt.datetime):
        resolved = value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
    else:  # a plain date
        resolved = dt.datetime.combine(value, dt.time.min, tzinfo=dt.timezone.utc)

    # Compared against end-of-today so an assignment dated "today" is
    # always accepted regardless of the server's clock or timezone.
    end_of_today = dt.datetime.combine(
        dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=1), dt.time.min, tzinfo=dt.timezone.utc,
    )
    if resolved >= end_of_today:
        raise HTTPException(
            status_code=422,
            detail="Assigned date cannot be in the future.",
        )
    return resolved


def _scheduled_for_arg(payload):
    """The schedule to apply: the sent value (a date, or null to clear) --
    or "leave it alone" when the field was not sent at all."""

    if "scheduled_for" not in payload.model_fields_set:
        return repository._SCHEDULE_UNCHANGED
    return payload.scheduled_for


@router.put("/complaints/{complaint_id}/targets/{target_id}/assignment", dependencies=[Depends(require_admin)])
def assign_target(
    complaint_id: UUID, target_id: UUID, payload: TargetAssignmentUpdate,
    session: Session = Depends(get_database_session),
):
    try:
        data = repository.assign_target(
            session, complaint_id, target_id, payload.assigned_to_user_id,
            _resolve_assigned_at(payload.assigned_at),
            _scheduled_for_arg(payload),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return success(data, message="Assignment updated.")


@router.put("/complaints/{complaint_id}/targets/bulk-assignment", dependencies=[Depends(require_admin)])
def bulk_reassign_targets(
    complaint_id: UUID, payload: BulkAssignmentUpdate, session: Session = Depends(get_database_session),
):
    try:
        data = repository.bulk_reassign_targets(
            session, complaint_id, payload.target_ids, payload.assigned_to_user_id,
            # Resolved ONCE, then applied to every selected Work Item -- so a
            # bulk historical assignment gives them all the same date rather
            # than a spread of per-item timestamps.
            _resolve_assigned_at(payload.assigned_at),
            _scheduled_for_arg(payload),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    updated = data.pop("_bulk_reassign_updated_count", 0)
    return success(data, message=f"{updated} Work Item(s) reassigned.")


@router.post("/complaints/{complaint_id}/targets/auto-assign", dependencies=[Depends(require_admin)])
def auto_assign_targets(
    complaint_id: UUID, payload: BulkAutoAssignRequest, session: Session = Depends(get_database_session),
):
    data = repository.auto_assign_targets(session, complaint_id, payload.target_ids, payload.excluded_analyst_ids)
    updated = data.pop("_auto_assign_updated_count", 0)
    error = data.pop("_auto_assign_error", None)
    if error:
        return success(data, message=error)
    return success(data, message=f"{updated} Work Item(s) automatically assigned.")


# --------------------------------------------------------------------- #
# Bulk Investigation Target Import (Admin only)
#
# Preview parses the uploaded sheet, auto-detects the URL column, follows
# redirects, and groups converging URLs into one Work Item each — running
# the *existing, unmodified* Complaint Intelligence search per group so
# already-investigated targets are excluded from becoming new Work Items
# (shown informationally instead) while similar-but-not-exact matches are
# still offered for assignment. Nothing is written to the database until
# /commit is called. Never blocks on an unreachable URL, invalid row, or
# search failure — all are surfaced informationally instead.
# --------------------------------------------------------------------- #

@router.post("/complaints/{complaint_id}/bulk-import/preview", dependencies=[Depends(require_admin)])
def bulk_import_preview(
    complaint_id: UUID, file: UploadFile = File(...), session: Session = Depends(get_database_session)
):
    repository.assert_complaint_exists(session, complaint_id)

    content = file.file.read()
    try:
        rows = bulk_import_service.read_rows(file.filename or "upload", content)
        url_column = bulk_import_service.detect_url_column(rows)
        raw_urls, invalid_rows = bulk_import_service.extract_targets(rows, url_column)
    except bulk_import_service.BulkImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    if not raw_urls:
        raise HTTPException(status_code=422, detail=f"No valid targets found in the detected column ('{url_column}').")

    platform_by_url = {url: bulk_import_service.detect_platform(url) for url in raw_urls}
    resolved = bulk_import_service.resolve_many(raw_urls, platform_by_url)
    groups = bulk_import_service.group_by_final_destination(platform_by_url, resolved)

    excluded: list[dict] = []
    new_targets: list[dict] = []
    availability_counts = {
        "reachable": 0, "needs_manual_verification": 0, "confirmed_offline": 0, "not_checked": 0,
    }
    for i, group in enumerate(groups):
        try:
            matches = search_previous_investigations(
                session, platform=group.platform, target_name=None, target_url=group.final_url,
                exclude_complaint_id=complaint_id,
            )
        except Exception:  # noqa: BLE001 - Complaint Intelligence must never block import
            matches = []
        tiers = {m.get("similarity_type") for m in matches}
        top_tier = "exact" if "exact" in tiers else ("similar" if "similar" in tiers else ("partial" if tiers else None))

        base = {
            "group_id": str(i),
            "platform": group.platform,
            "final_url": group.final_url,
            "normalized_target": group.normalized_key,
            "original_urls": group.original_urls,
            "url_count": len(group.original_urls),
            "availability": group.availability,
            "eligible_for_auto_assign": group.availability in bulk_import_service.ELIGIBLE_FOR_AUTO_ASSIGN,
            "redirect_chains": group.redirect_chains,
        }

        if top_tier == "exact":
            top_match = next((m for m in matches if m.get("similarity_type") == "exact"), matches[0])
            excluded.append(
                {
                    **base,
                    "reason": "Already Investigated",
                    "previous_complaint_id": top_match.get("complaint_id"),
                    "previous_complaint_number": top_match.get("complaint_number"),
                    "previous_analyst": top_match.get("analyst_name"),
                    "previous_status": top_match.get("current_status"),
                    "report_date": top_match.get("report_date"),
                    "report_intelligence": top_match.get("report_intelligence"),
                }
            )
        else:
            availability_counts[group.availability] = availability_counts.get(group.availability, 0) + 1
            new_targets.append(
                {
                    **base,
                    "previous_investigation_tier": top_tier,  # "similar" or None — never blocks, never excludes
                    "previous_investigation_matches": matches[:5],
                }
            )

    grouped_redirects = sum(1 for g in groups if len(g.original_urls) > 1)

    return success(
        {
            "detected_column": url_column,
            "total_urls": len(raw_urls) + len(invalid_rows),
            "imported_count": len(raw_urls),
            "grouped_redirects": grouped_redirects,
            "final_work_item_count": len(groups),
            "already_investigated_count": len(excluded),
            "new_target_count": len(new_targets),
            "invalid_count": len(invalid_rows),
            "availability_counts": availability_counts,
            "invalid_rows": invalid_rows,
            "excluded": excluded,
            "new_targets": new_targets,
        }
    )


@router.post("/complaints/{complaint_id}/bulk-import/commit", status_code=201, dependencies=[Depends(require_admin)])
def bulk_import_commit(
    complaint_id: UUID, payload: BulkImportCommitRequest, session: Session = Depends(get_database_session)
):
    data = repository.bulk_create_targets(session, complaint_id, payload.groups)
    return success(data, message=f"{len(payload.groups)} Work Item(s) created.", status_code=201)


# --------------------------------------------------------------------- #
# Report reference (Admin-only: attach/change/remove a reference to an
# existing Report Intelligence document — never creates a new report)
# --------------------------------------------------------------------- #

@router.get("/reports/{report_document_id}/linked-complaints")
def get_complaints_linked_to_report(
    report_document_id: UUID, session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Read-only: which complaints reference this Report Intelligence
    report via Complaint Tracking's own relationship. Used to enrich
    Report Intelligence search results with the actual linked complaint
    number(s) — Report Intelligence's own filename-derived complaint_number
    field is separate and often blank."""

    data = repository.get_complaints_linked_to_report(session, report_document_id)
    return success(data)


@router.put("/complaints/{complaint_id}/targets/{target_id}/report-reference")
def set_target_report_reference(
    complaint_id: UUID, target_id: UUID, payload: ReportReferenceUpdate,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Attach/change/remove a Work Item's reference to an existing Report
    Intelligence document. Analysts may do this for their OWN assigned
    Work Item (the same ownership rule upsert_report_link and update_target
    already enforce) -- e.g. completing two Website Work Items on the same
    complaint with one report, linking that same report to the second Work
    Item without re-submitting or re-uploading anything. Admins may do
    this for any Work Item, same as before."""

    _require_own_target_or_admin(session, complaint_id, target_id, current_user)
    report_document_id = UUID(payload.report_document_id) if payload.report_document_id else None
    data = repository.set_target_report_reference(
        session, complaint_id, target_id, report_document_id, linked_by_user_id=UUID(current_user.id),
    )
    message = "Report reference attached." if report_document_id else "Report reference removed."
    return success(data, message=message)


# --------------------------------------------------------------------- #
# Report links
# --------------------------------------------------------------------- #

@router.put("/complaints/{complaint_id}/targets/{target_id}/report-link")
def upsert_report_link(
    complaint_id: UUID,
    target_id: UUID,
    payload: ReportLinkUpsert,
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    _require_own_target_or_admin(session, complaint_id, target_id, current_user)
    scope = None if current_user.role == "admin" else UUID(current_user.id)
    # analyst_name is never taken from the client -- always the authenticated
    # user's own name, so a report can never be attributed to someone else.
    payload = payload.model_copy(update={"analyst_name": current_user.full_name})
    try:
        data = repository.upsert_report_link(session, complaint_id, target_id, payload, scope_to_user_id=scope)
    except ValueError as exc:
        # An invalid submitted date -- surfaced as a readable message the
        # analyst can act on, not a 500.
        raise HTTPException(status_code=422, detail=str(exc))
    return success(data, message="Report link saved — target marked completed.")


@router.delete("/complaints/{complaint_id}/targets/{target_id}/report-link")
def delete_report_link(
    complaint_id: UUID, target_id: UUID,
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    _require_own_target_or_admin(session, complaint_id, target_id, current_user)
    scope = None if current_user.role == "admin" else UUID(current_user.id)
    data = repository.delete_report_link(session, complaint_id, target_id, scope_to_user_id=scope)
    return success(data, message="Report link removed.")


# --------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------- #

# --------------------------------------------------------------------- #
# Complaint-level Mark Not Available
# --------------------------------------------------------------------- #

@router.get("/complaints/{complaint_id}/not-available-impact", dependencies=[Depends(require_admin)])
def get_not_available_impact(complaint_id: UUID, session: Session = Depends(get_database_session)):
    data = repository.get_not_available_impact(session, complaint_id)
    return success(data)


class AdministrativeStatusUpdate(BaseModel):
    """Not Applicable / Complaint Skipped, or null to return the complaint
    to normal derivation. Every other status stays derived."""

    status: str | None = Field(
        default=None, pattern="^(completed|not_available|not_applicable|skipped)$",
    )


@router.get("/dashboard/activity", dependencies=[Depends(require_admin_or_m_admin)])
def dashboard_activity(
    date: dt.date | None = Query(default=None, description="Defaults to today."),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    search: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    status: str | None = Query(default=None),
    all_rows: bool = Query(default=False, description="Ignore paging -- used by the export."),
    session: Session = Depends(get_database_session),
):
    """The Dashboard's date-scoped activity table.

    Admin/M-Admin only, matching every other Dashboard statistic. A future
    date is refused rather than silently returning nothing, since no
    activity can have been recorded yet.

    The export endpoint below calls the SAME function with all_rows=True,
    so the spreadsheet and the table can never disagree.
    """

    from app.modules.complaints import activity_service

    selected = date or dt.datetime.now(dt.timezone.utc).date()
    if selected > dt.datetime.now(dt.timezone.utc).date():
        raise HTTPException(status_code=400, detail="Activity cannot be shown for a future date.")

    return success(activity_service.daily_activity(
        session, selected, page=page, page_size=page_size,
        search=search, platform=platform, status=status, all_rows=all_rows,
    ))


@router.patch(
    "/complaints/{complaint_id}/administrative-status",
    dependencies=[Depends(require_admin_or_m_admin)],
)
def set_complaint_administrative_status(
    complaint_id: UUID, payload: AdministrativeStatusUpdate,
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Set the complaint-level status an Admin decided.

    Completed / Not Available / Not Applicable / Complaint Skipped, or
    null to return the complaint to its derived status.

    NEVER touches a Work Item. A complaint whose Work Items are three
    Completed and one Not Available can be displayed as Completed while
    all four keep their own status -- the Work Items stay the truth about
    the investigation.

    Admin/M-Admin only, following the existing complaint-status permission
    model -- analysts cannot set complaint-level status today and do not
    gain that here.

    Non-destructive: no Work Item, report, assignment or duplicate
    relationship is touched. Passing null hands the complaint back to the
    normal Work-Item-derived status.
    """

    try:
        data = repository.set_complaint_status_override(
            session, complaint_id, payload.status, actor_user_id=UUID(current_user.id),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return success(data)


@router.post("/complaints/{complaint_id}/mark-not-available", dependencies=[Depends(require_admin)])
def mark_complaint_not_available(complaint_id: UUID, session: Session = Depends(get_database_session)):
    data = repository.mark_complaint_not_available(session, complaint_id)
    return success(data, message=f"{data['updated_count']} Work Item(s) marked Not Available.")


# --------------------------------------------------------------------- #
# Daily Report Collection & Ingestion
# --------------------------------------------------------------------- #

@router.get("/daily-reports", dependencies=[Depends(require_admin)])
def list_daily_reports(
    date: str, session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    import datetime as _dt

    from app.modules.complaints.daily_report_service import list_submissions_for_date

    parsed_date = _dt.date.fromisoformat(date)
    data = list_submissions_for_date(session, parsed_date)

    if current_user.role == "m_admin":
        # The Google Docs source link is never returned to M-Admin at all --
        # removed from the response dict here, before serialization, not
        # merely hidden in the frontend. M-Admin still gets everything else
        # (status, target, timestamps) needed to view and download reports.
        for row in data:
            row.pop("google_doc_url", None)

    return success(data)


@router.get("/daily-reports/{report_link_id}/file-token", dependencies=[Depends(require_admin)])
def issue_daily_report_file_token(
    report_link_id: UUID, session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Reuses the exact same file-view-token mechanism Report Intelligence
    already uses for its 'Open Report' feature -- the token binds a user
    to one specific record, never the raw file path or Google Docs URL.
    This is how M-Admin downloads an already-generated report without
    ever seeing its Google Docs source link."""

    from app.core.security.tokens import create_file_view_token
    from app.models.report_link import ReportLink

    link = session.get(ReportLink, report_link_id)
    if link is None or not link.local_file_path:
        raise HTTPException(status_code=404, detail="This report has not been downloaded yet.")

    token = create_file_view_token(user_id=UUID(current_user.id), report_id=report_link_id)
    return success({"file_url": f"/daily-reports/{report_link_id}/file?token={token}", "expires_in_seconds": 300})


@router.get("/daily-reports/{report_link_id}/file")
def get_daily_report_file(
    report_link_id: UUID, token: str, session: Session = Depends(get_database_session),
):
    """Serves the already-downloaded local PDF only -- never triggers a
    fresh download, never touches the Google Docs URL. Auth is the token
    itself (scoped to exactly this report_link_id), same pattern as
    Report Intelligence's existing file-serving endpoint."""

    from pathlib import Path

    from fastapi.responses import FileResponse

    from app.core.config import get_settings
    from app.core.security.tokens import TokenError, decode_file_view_token
    from app.models.report_link import ReportLink

    try:
        payload = decode_file_view_token(token)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if payload.get("report_id") != str(report_link_id):
        raise HTTPException(status_code=403, detail="This link is not valid for this report.")

    link = session.get(ReportLink, report_link_id)
    if link is None or not link.local_file_path:
        raise HTTPException(status_code=404, detail="Report file is not available.")

    settings = get_settings()
    source_dir = settings.report_intelligence_source_dir
    try:
        file_path = Path(link.local_file_path).resolve()
        if source_dir is not None and source_dir.resolve() not in file_path.parents and file_path != source_dir.resolve():
            raise HTTPException(status_code=404, detail="Report file is not accessible.")
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="Report file is no longer available on disk.")
    except HTTPException:
        raise
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Report file is not accessible.") from exc

    return FileResponse(path=file_path, media_type="application/pdf", filename=file_path.name)


@router.get("/daily-assignments", dependencies=[Depends(require_admin)])
def list_daily_assignments_endpoint(date: str, session: Session = Depends(get_database_session)):
    import datetime as _dt

    from app.modules.complaints.daily_report_service import list_daily_assignments

    parsed_date = _dt.date.fromisoformat(date)
    data = list_daily_assignments(session, parsed_date)
    return success(data)


@router.post("/daily-reports/{report_link_id}/download", dependencies=[Depends(require_admin)])
def download_one_daily_report(report_link_id: UUID, session: Session = Depends(get_database_session)):
    from app.modules.complaints.daily_report_service import download_report_only

    result = download_report_only(session, report_link_id)
    session.commit()
    return success(result)


@router.post("/daily-reports/{report_link_id}/ingest", dependencies=[Depends(require_admin)])
def ingest_one_daily_report(report_link_id: UUID, session: Session = Depends(get_database_session)):
    from app.modules.complaints.daily_report_service import ingest_report

    result = ingest_report(session, report_link_id)
    session.commit()
    return success(result)


# --------------------------------------------------------------------- #
# GLOBAL Download All / Ingest All -- across every date
# --------------------------------------------------------------------- #

@router.get("/daily-reports/summary", dependencies=[Depends(require_admin)])
def daily_reports_global_summary(session: Session = Depends(get_database_session)):
    """Whole-repository counts across ALL dates -- what the bulk buttons
    act on, independent of the date currently being viewed."""

    from app.modules.complaints import daily_report_bulk_service as bulk

    return success({
        "counts": bulk.global_counts(session),
        "active": {
            op: (bulk.serialize_job(job) if (job := bulk.active_job(session, op)) else None)
            for op in ("download", "ingest")
        },
    })


def _start_daily_reports_bulk(
    operation: str, background_tasks: BackgroundTasks, session: Session, current_user: CurrentUser,
):
    """Start Download All or Ingest All over EVERY pending report on EVERY
    date -- the date being viewed plays no part.

    Download All only downloads; Ingest All only ingests. Returns the run
    at once; the work continues in the background and the page polls
    GET /daily-reports/bulk/jobs/{id} for real progress. A second click
    while a run is live returns that run instead of starting another.
    """

    from app.modules.complaints import daily_report_bulk_service as bulk

    job, created = bulk.start_job(session, operation, actor_user_id=UUID(current_user.id))
    session.commit()
    if created and job.status == "running":
        background_tasks.add_task(bulk.run_job, job.id)
    return success({"job": bulk.serialize_job(job), "created": created})


# Two fixed paths, NOT "/daily-reports/bulk/{operation}": that shape
# collides with the existing per-report "/daily-reports/{report_link_id}/
# download" route, which is registered first and would swallow the request
# (trying to parse "bulk" as a report id).
@router.post("/daily-reports/bulk-download", dependencies=[Depends(require_admin)])
def start_global_download_all(
    background_tasks: BackgroundTasks, session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    return _start_daily_reports_bulk("download", background_tasks, session, current_user)


@router.post("/daily-reports/bulk-ingest", dependencies=[Depends(require_admin)])
def start_global_ingest_all(
    background_tasks: BackgroundTasks, session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    return _start_daily_reports_bulk("ingest", background_tasks, session, current_user)


@router.get("/daily-reports/bulk/jobs/{job_id}", dependencies=[Depends(require_admin)])
def daily_reports_bulk_job(job_id: UUID, session: Session = Depends(get_database_session)):
    from app.models.daily_report_bulk_job import DailyReportBulkJob
    from app.modules.complaints import daily_report_bulk_service as bulk

    job = session.get(DailyReportBulkJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Bulk run not found.")
    return success(bulk.serialize_job(job))


@router.post("/daily-reports/download-all", dependencies=[Depends(require_admin)])
def download_all_daily_reports(date: str, background_tasks: BackgroundTasks, session: Session = Depends(get_database_session)):
    """Returns immediately -- the actual download/password/ingest work for
    each report runs afterward via BackgroundTasks, each report fully
    independent (same download_and_ingest_batch logic, just no longer
    blocking this HTTP response). The frontend should re-fetch
    /daily-reports to see per-report progress as it happens, since each
    report's own download_status is committed to the database as soon as
    that report finishes, not all at once at the end.
    """

    import datetime as _dt

    from app.models.report_link import ReportLink

    parsed_date = _dt.date.fromisoformat(date)
    eligible_count = session.scalar(
        select(func.count()).select_from(ReportLink).where(
            func.coalesce(ReportLink.submission_date, func.date(ReportLink.created_at)) == parsed_date,
            ReportLink.download_status != "ingested",
        )
    )

    def _run_batch_in_background(target_date: _dt.date) -> None:
        from app.database.session import create_session_factory
        from app.modules.complaints.daily_report_service import download_and_ingest_batch

        bg_session = create_session_factory()()
        try:
            download_and_ingest_batch(bg_session, target_date)
        finally:
            bg_session.close()

    background_tasks.add_task(_run_batch_in_background, parsed_date)

    return success(
        {"queued": eligible_count, "date": date},
        message=(
            f"{eligible_count} report(s) queued for processing. "
            "Refresh this page in a moment to see progress — each report updates independently as it completes."
        ),
    )


@router.post("/daily-reports/ingest-all", dependencies=[Depends(require_admin)])
def ingest_all_daily_reports(date: str, background_tasks: BackgroundTasks, session: Session = Depends(get_database_session)):
    """Same non-blocking pattern as Download All -- returns immediately,
    actual ingestion runs afterward via BackgroundTasks with its own
    independent session. Only ever ingests reports that already have a
    local file (i.e. were already downloaded); never triggers a download."""

    import datetime as _dt

    from app.models.report_link import ReportLink

    parsed_date = _dt.date.fromisoformat(date)
    eligible_count = session.scalar(
        select(func.count()).select_from(ReportLink).where(
            func.coalesce(ReportLink.submission_date, func.date(ReportLink.created_at)) == parsed_date,
            ReportLink.local_file_path.is_not(None),
        )
    )

    def _run_ingest_batch_in_background(target_date: _dt.date) -> None:
        from app.database.session import create_session_factory
        from app.modules.complaints.daily_report_service import ingest_all_reports

        bg_session = create_session_factory()()
        try:
            ingest_all_reports(bg_session, target_date)
        finally:
            bg_session.close()

    background_tasks.add_task(_run_ingest_batch_in_background, parsed_date)

    return success(
        {"queued": eligible_count, "date": date},
        message=(
            f"{eligible_count} report(s) queued for ingestion. "
            "Refresh this page in a moment to see progress."
        ),
    )


# --------------------------------------------------------------------- #
# Complaint-level duplicate linking
# --------------------------------------------------------------------- #

@router.get("/complaints/{complaint_id}/link-preview", dependencies=[Depends(require_admin)])
def preview_complaint_duplicate_link(
    complaint_id: UUID, original_complaint_id: UUID, session: Session = Depends(get_database_session)
):
    from dataclasses import asdict

    from app.modules.complaints.complaint_link_service import preview_complaint_link

    try:
        preview = preview_complaint_link(session, complaint_id, original_complaint_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return success(asdict(preview))


@router.post("/complaints/{complaint_id}/link", dependencies=[Depends(require_admin)])
def apply_complaint_duplicate_link(
    complaint_id: UUID, original_complaint_id: UUID, session: Session = Depends(get_database_session)
):
    from app.modules.complaints.complaint_link_service import apply_complaint_link

    try:
        result = apply_complaint_link(session, complaint_id, original_complaint_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return success(
        result, message=f"{result['linked_count']} of {result['matching_count']} matching Work Item(s) linked."
    )


@router.delete("/complaints/{complaint_id}/link", dependencies=[Depends(require_admin)])
def remove_complaint_duplicate_link(complaint_id: UUID, session: Session = Depends(get_database_session)):
    from app.modules.complaints.complaint_link_service import remove_complaint_link

    try:
        remove_complaint_link(session, complaint_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return success(None, message="Complaint-level duplicate relationship removed.")


# --------------------------------------------------------------------- #
# Report version / refresh
# --------------------------------------------------------------------- #

@router.post("/report-intelligence/reports/{report_id}/refresh", dependencies=[Depends(require_admin)])
def refresh_report_from_source_endpoint(
    report_id: UUID, current_user: CurrentUser = Depends(get_current_user), session: Session = Depends(get_database_session),
):
    from app.modules.report_intelligence.services.report_refresh_service import refresh_report_from_source

    result = refresh_report_from_source(session, report_id, changed_by_user_id=UUID(current_user.id))
    if result.status == "failed":
        raise HTTPException(status_code=400, detail=result.error)
    from dataclasses import asdict
    return success(asdict(result))


@router.post("/report-intelligence/reports/{report_id}/upload-corrected", dependencies=[Depends(require_admin)])
async def upload_corrected_report_endpoint(
    report_id: UUID, file: UploadFile = File(...),
    current_user: CurrentUser = Depends(get_current_user), session: Session = Depends(get_database_session),
):
    from app.modules.report_intelligence.services.report_refresh_service import upload_corrected_report

    file_bytes = await file.read()
    result = upload_corrected_report(session, report_id, file_bytes, changed_by_user_id=UUID(current_user.id))
    if result.status == "failed":
        raise HTTPException(status_code=400, detail=result.error)
    from dataclasses import asdict
    return success(asdict(result))


@router.get("/report-intelligence/reports/{report_id}/version-history", dependencies=[Depends(require_admin)])
def report_version_history_endpoint(report_id: UUID, session: Session = Depends(get_database_session)):
    from app.modules.report_intelligence.services.report_refresh_service import get_version_history

    return success(get_version_history(session, report_id))


@router.get("/dashboard/summary", dependencies=[Depends(require_admin_or_m_admin)])
def dashboard_summary(session: Session = Depends(get_database_session)):
    return success(repository.dashboard_summary(session))


@router.get("/dashboard/analyst-report-performance", dependencies=[Depends(require_admin_or_m_admin)])
def analyst_report_performance(
    period: str = Query(default="week", pattern="^(week|month|custom)$"),
    start: dt.date | None = Query(default=None),
    end: dt.date | None = Query(default=None),
    analyst_id: UUID | None = Query(default=None),
    session: Session = Depends(get_database_session),
):
    """Per-analyst report statistics for the selected period, plus the
    reports behind them.

    All filtering and aggregation happens HERE, not in React -- the
    frontend never fetches complaints/work items/reports separately to
    compute this itself.

    `analyst_id` narrows to one analyst for the "View More" view, using
    the same computation so the detail can never disagree with the
    summary row it was opened from.
    """

    from app.modules.complaints import analyst_performance_service

    if period == "custom" and (start is None or end is None):
        raise HTTPException(status_code=422, detail="A custom period needs both start and end dates.")
    if start and end and end < start:
        raise HTTPException(status_code=422, detail="end must not be before start.")

    return success(analyst_performance_service.analyst_report_performance(
        session, period=period, start=start, end=end, analyst_id=analyst_id,
    ))


@router.get("/search")
def universal_search(
    q: str = Query(min_length=1, max_length=200),
    type: str | None = Query(default=None, pattern="^(complaints|work_items|reports|users)$"),
    platform: str | None = Query(default=None, pattern="^(website|telegram|android|ios|other)$"),
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    assigned_to_user_id: str | None = Query(default=None),
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Real backend-performed search across complaints, Work Items, users,
    and reports -- never a frontend download-everything-then-filter. Each
    category is capped at 10 results after ranking. Analyst results are
    scoped to their own assigned Work Items/complaints, matching the same
    rule already applied to list_complaints elsewhere -- Universal Search
    does not grant broader visibility than the rest of the app already
    allows.

    Ranking: an exact match on the primary identifier (complaint number,
    target URL/name) ranks above a prefix match, which ranks above a
    plain substring match -- fetched as a modest superset (30, not
    everything) then ordered in Python, since the tie-breaking logic
    spans multiple columns and is clearer this way than as nested SQL
    CASE expressions, while still being cheap at this result-set size.

    `type` narrows to one category; omitted, all four are searched. The
    other filters (platform/status/priority/assigned_to) apply only to
    the categories they're meaningful for (Work Items, and status/priority
    also narrow Complaints)."""

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget
    from app.models.role import Role
    from app.models.user import User
    from app.modules.report_intelligence.repositories.document_repository import (
        ReportIntelligenceDocumentRepository,
    )

    query_stripped = q.strip()
    query_lower = query_stripped.lower()
    like = f"%{query_stripped}%"
    is_analyst = current_user.role == "analyst"
    analyst_id = UUID(current_user.id) if is_analyst else None
    want = lambda category: type is None or type == category  # noqa: E731

    def rank_key(primary_value: str | None) -> int:
        """0 = exact match, 1 = prefix match, 2 = everything else."""
        if not primary_value:
            return 2
        lowered = primary_value.lower()
        if lowered == query_lower:
            return 0
        if lowered.startswith(query_lower):
            return 1
        return 2

    # --- Complaints --- #
    complaint_results: list[dict] = []
    if want("complaints"):
        complaint_stmt = select(Complaint).where(
            Complaint.deleted_at.is_(None),
            (Complaint.complaint_number.ilike(like)) | (Complaint.title.ilike(like)) | (Complaint.remarks.ilike(like))
            | (Complaint.priority.ilike(like)) | (Complaint.status.ilike(like)),
        )
        if is_analyst:
            assigned_subq = (
                select(InvestigationTarget.complaint_id)
                .where(InvestigationTarget.assigned_to_user_id == analyst_id, InvestigationTarget.deleted_at.is_(None))
                .distinct()
            )
            complaint_stmt = complaint_stmt.where(Complaint.id.in_(assigned_subq))
        if status:
            complaint_stmt = complaint_stmt.where(Complaint.status == status)
        if priority:
            complaint_stmt = complaint_stmt.where(Complaint.priority == priority)
        complaints = session.scalars(complaint_stmt.order_by(Complaint.complaint_number.desc()).limit(30)).all()
        ranked_complaints = sorted(complaints, key=lambda c: (rank_key(c.complaint_number), c.complaint_number))[:10]
        complaint_results = [
            {"complaint_number": c.complaint_number, "priority": c.priority, "status": c.status, "id": str(c.id)}
            for c in ranked_complaints
        ]

    # --- Work Items (also matches by assigned analyst's name/username) --- #
    work_items: list[dict] = []
    if want("work_items"):
        target_stmt = (
            select(InvestigationTarget, Complaint.complaint_number)
            .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
            .outerjoin(User, User.id == InvestigationTarget.assigned_to_user_id)
            .where(
                InvestigationTarget.deleted_at.is_(None),
                (InvestigationTarget.target_name.ilike(like)) | (InvestigationTarget.target_url.ilike(like))
                | (InvestigationTarget.platform.ilike(like)) | (InvestigationTarget.status.ilike(like))
                | (InvestigationTarget.priority.ilike(like)) | (InvestigationTarget.remarks.ilike(like))
                | (Complaint.complaint_number.ilike(like)) | (User.full_name.ilike(like)) | (User.username.ilike(like)),
            )
        )
        if is_analyst:
            target_stmt = target_stmt.where(InvestigationTarget.assigned_to_user_id == analyst_id)
        if platform:
            target_stmt = target_stmt.where(InvestigationTarget.platform == platform)
        if status:
            target_stmt = target_stmt.where(InvestigationTarget.status == status)
        if priority:
            target_stmt = target_stmt.where(InvestigationTarget.priority == priority)
        if assigned_to_user_id:
            target_stmt = target_stmt.where(InvestigationTarget.assigned_to_user_id == UUID(assigned_to_user_id))
        target_rows = session.execute(target_stmt.order_by(InvestigationTarget.created_at.desc()).limit(30)).all()
        ranked_rows = sorted(
            target_rows,
            key=lambda row: min(rank_key(row[0].target_url), rank_key(row[0].target_name), rank_key(row[1])),
        )[:10]
        work_items = [
            {
                "id": str(target.id), "complaint_id": str(target.complaint_id), "complaint_number": complaint_number,
                "platform": target.platform, "target_name": target.target_name, "target_url": target.target_url,
                "status": target.status, "priority": target.priority,
                "investigation_classification": target.investigation_classification,
            }
            for target, complaint_number in ranked_rows
        ]

    # --- Users (admin/m_admin only -- analysts don't get a user directory) --- #
    users: list[dict] = []
    if want("users") and current_user.role in ("admin", "m_admin"):
        user_stmt = (
            select(User, Role.code)
            .join(Role, Role.id == User.role_id)
            .where(User.deleted_at.is_(None), (User.username.ilike(like)) | (User.full_name.ilike(like)))
            .limit(30)
        )
        user_rows = session.execute(user_stmt).all()
        ranked_users = sorted(user_rows, key=lambda row: min(rank_key(row[0].username), rank_key(row[0].full_name)))[:10]
        users = [
            {"id": str(u.id), "username": u.username, "full_name": u.full_name, "role": role_code}
            for u, role_code in ranked_users
        ]

    # --- Reports: reuses the EXISTING Report Intelligence search directly,
    # not a second implementation --- #
    reports: list[dict] = []
    if want("reports") and current_user.role in ("admin", "analyst"):  # matches ROLES_WITH_REPORT_INTELLIGENCE_READ
        try:
            report_rows = ReportIntelligenceDocumentRepository(session).search(q, limit=10)
            reports = [
                {
                    "id": str(row["id"]), "report_name": row["report_name"], "platform": row["platform"],
                    "complaint_number": row.get("complaint_number"),
                    "matched_snippet": str(row.get("matched_snippet") or "").replace("<mark>", "").replace("</mark>", ""),
                }
                for row in report_rows
            ]
        except Exception:  # noqa: BLE001 -- report search failing must never break the rest of universal search
            reports = []

    return success({
        "query": q,
        "total": len(complaint_results) + len(work_items) + len(users) + len(reports),
        "complaints": complaint_results,
        "work_items": work_items,
        "users": users,
        "reports": reports,
    })


@router.get("/dashboard/my-work")
def my_work_summary(
    analyst_id: UUID | None = Query(default=None),
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """The assigned-Work-Item summary for ONE analyst.

    Serves two callers through the same computation, so the two views can
    never drift apart:

      - an analyst with no analyst_id -> their OWN work
      - an admin/m_admin WITH an analyst_id -> that analyst's work, for
        the Activity Monitor drill-down

    Previously this returned 403 to anything that wasn't an analyst,
    which is what produced the generic "could not load" state whenever an
    admin reached /my-work -- the page was fine, the request was being
    rejected.

    An analyst may never pass analyst_id: that would let one analyst read
    another's workload. Read-only either way -- viewing never modifies
    assignments.
    """

    if analyst_id is not None:
        if current_user.role not in ("admin", "m_admin"):
            raise HTTPException(
                status_code=403,
                detail="Only Admin or M-Admin may view another analyst's work.",
            )
        target_user_id = analyst_id
    else:
        if current_user.role != "analyst":
            raise HTTPException(
                status_code=400,
                detail="Specify analyst_id to view an analyst's work.",
            )
        target_user_id = UUID(current_user.id)

    return success(repository.analyst_dashboard_summary(session, target_user_id))


# --------------------------------------------------------------------- #
# Complaint Intelligence — automatic previous-investigation search
# (unchanged; available to both roles per spec, purely read-only)
# --------------------------------------------------------------------- #

@router.post("/complaints/intelligence/search")
def search_intelligence(
    payload: PreviousInvestigationSearchRequest,
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Read-only cross-source search. Never blocks creation or flags duplicates."""

    exclude_id = UUID(payload.exclude_target_id) if payload.exclude_target_id else None
    matches = search_previous_investigations(
        session, platform=payload.platform, target_name=payload.target_name,
        target_url=payload.target_url, exclude_target_id=exclude_id,
    )
    return success(matches)


# --------------------------------------------------------------------- #
# Reference data
# --------------------------------------------------------------------- #

@router.get("/complaints/reference/platforms")
def list_platforms(current_user: CurrentUser = Depends(get_current_user)):
    return success(list(PLATFORMS))
