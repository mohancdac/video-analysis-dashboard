"""Date-scoped Work Item activity for the Dashboard.

Answers "what work happened on this date, who owned it, and where do I
open it" -- rather than dumping every row created that day.

WHAT COUNTS AS ACTIVITY. Only timestamps the system genuinely records.
Nothing is fabricated for historical dates:

    investigation_targets.assigned_at   the work item was assigned
    investigation_targets.updated_at    its status/investigation changed
    report_links.submission_date        a report was submitted for it
    reverification_checks.checked_at    re-resolution checked it

A Work Item qualifies if ANY of those fell on the selected date AND it is
assigned to an analyst AND it is not Not Available -- this table is a
record of work somebody owned and performed, not of every row the
database touched that day.

ONE ROW PER WORK ITEM, not per event. A work item assigned at 10:00,
updated at 11:00 and reported at 14:00 is one line of work, so it appears
once with its current state -- which is what an Admin scanning the day
actually needs.

REPEATED WORK ITEMS. Assignment propagates across every occurrence of a
canonical target, stamping them all with the SAME assigned_at. Listing
each would make one investigation look like three days' work on one
screen. So occurrences are collapsed by `indicator_id`, the existing
canonical identity: the occurrence that actually holds the report wins
(else the earliest), and the other complaint numbers are carried on the
row as `also_in_complaints` so traceability is kept without inflation.

TIMEZONE. The day boundary uses settings.activity_timezone, defaulting to
UTC so existing behaviour is unchanged.
"""

from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.models.report_link import ReportLink
from app.models.reverification import ReverificationCheck
from app.models.user import User
from app.models.work_item_report import WorkItemReport
from app.modules.historical_migration.normalization import normalize_indicator


def _display_name(target: InvestigationTarget) -> str:
    """What to show in the Application Name column.

    Telegram rows were showing bare normalized identities -- "amit_dmbot",
    "+uuz4am_s3piwy2y9" -- because that is what some rows carry as
    target_name. Rebuilt into a real link so every Telegram row reads the
    same way and can be pasted straight into a browser. Every other
    platform is shown exactly as stored.
    """

    raw = (target.target_url or target.target_name or "").strip()
    if target.platform != "telegram":
        return raw

    normalized = normalize_indicator("telegram", raw)
    handle = normalized[len("telegram:"):] if normalized.startswith("telegram:") else ""
    return f"https://t.me/{handle}" if handle else raw


def _application_zone():
    try:
        return ZoneInfo(get_settings().activity_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        return dt.timezone.utc


def application_today() -> dt.date:
    """Today's calendar date in the application's configured timezone.

    The single definition of "today" for date-based features (Today's
    Activity, and Today's vs Upcoming Work), so they cannot disagree about
    which day it is. Defaults to UTC, matching the existing behaviour.
    """

    return dt.datetime.now(_application_zone()).date()


def _day_bounds(day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    """Local midnight-to-midnight for the configured timezone, returned as
    UTC instants -- every stored timestamp is timezone-aware UTC, so the
    comparison has to happen in UTC after converting the boundary, not by
    comparing date parts."""

    try:
        zone = ZoneInfo(get_settings().activity_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = dt.timezone.utc
    start_local = dt.datetime.combine(day, dt.time.min, tzinfo=zone)
    return (
        start_local.astimezone(dt.timezone.utc),
        (start_local + dt.timedelta(days=1)).astimezone(dt.timezone.utc),
    )


def _active_target_ids_for(session: Session, day: dt.date) -> set:
    """Work Items showing any recorded activity on this date."""

    start, end = _day_bounds(day)

    reported = select(ReportLink.investigation_target_id).where(
        or_(
            ReportLink.submission_date == day,
            (ReportLink.submission_date.is_(None))
            & (ReportLink.created_at >= start) & (ReportLink.created_at < end),
        )
    )
    rechecked = select(ReverificationCheck.target_id).where(
        ReverificationCheck.checked_at >= start, ReverificationCheck.checked_at < end,
    )

    rows = session.scalars(
        select(InvestigationTarget.id).where(
            InvestigationTarget.deleted_at.is_(None),
            # Sub-work-items are children of a Telegram Work Item, not
            # work in their own right -- excluded here exactly as they are
            # from the Work Items page and every platform count.
            InvestigationTarget.discovered_from_target_id.is_(None),
            # Not Available is excluded everywhere this feature reaches:
            # it is a resolved outcome with nothing to action, so listing
            # it as the day's work is noise. Filtered HERE, in the one
            # query both the table and the export run, so the spreadsheet
            # can never contain rows the screen does not.
            InvestigationTarget.status != "not_available",
            # Only work an analyst actually owns. An unassigned Work Item
            # is not somebody's day's work, and listing it under an
            # "Unassigned" assignee made the table read as activity that
            # nobody performed. Excluded in this one query, so the table
            # and the export stay identical.
            InvestigationTarget.assigned_to_user_id.is_not(None),
            or_(
                (InvestigationTarget.assigned_at >= start) & (InvestigationTarget.assigned_at < end),
                (InvestigationTarget.updated_at >= start) & (InvestigationTarget.updated_at < end),
                InvestigationTarget.id.in_(reported),
                InvestigationTarget.id.in_(rechecked),
            ),
        )
    ).all()
    return set(rows)


def daily_activity(
    session: Session, day: dt.date, *, page: int = 1, page_size: int = 25,
    search: str | None = None, platform: str | None = None,
    status: str | None = None, assignee_id: Any = None,
    all_rows: bool = False,
) -> dict[str, Any]:
    """The activity table for one date.

    `all_rows` returns the complete set regardless of paging -- used by
    the export so the spreadsheet is the whole day, not the visible page,
    while still going through THIS function so the two can never diverge.
    """

    target_ids = _active_target_ids_for(session, day)
    if not target_ids:
        return {
            "date": day.isoformat(), "total": 0, "page": page,
            "page_size": page_size, "items": [],
        }

    # One query for the rows, one for the reports. No per-row lookups.
    rows = session.execute(
        select(InvestigationTarget, Complaint, User)
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .outerjoin(User, User.id == InvestigationTarget.assigned_to_user_id)
        .where(InvestigationTarget.id.in_(target_ids))
        .order_by(InvestigationTarget.assigned_at.desc().nulls_last(), Complaint.complaint_number)
    ).all()

    reports = {
        row.investigation_target_id: row.report_document_id
        for row in session.scalars(
            select(WorkItemReport).where(WorkItemReport.investigation_target_id.in_(target_ids))
        ).all()
    }

    # --- collapse repeated occurrences of one canonical target --- #
    grouped: dict[Any, list] = {}
    for target, complaint, assignee in rows:
        key = target.indicator_id or target.id
        grouped.setdefault(key, []).append((target, complaint, assignee))

    items: list[dict[str, Any]] = []
    for members in grouped.values():
        # The occurrence holding the report is the one the work actually
        # happened on; otherwise the earliest is the original.
        primary = next(
            (m for m in members if m[0].id in reports),
            min(members, key=lambda m: (m[0].created_at, m[0].id)),
        )
        target, complaint, assignee = primary
        others = [m[1].complaint_number for m in members if m[0].id != target.id]

        items.append({
            "complaint_id": str(complaint.id),
            "complaint_number": complaint.complaint_number,
            "work_item_id": str(target.id),
            "application_name": _display_name(target),
            "platform": target.platform,
            "status": target.status,
            # Always a real analyst: unassigned rows never reach here.
            "assignee_name": (assignee.full_name or assignee.username) if assignee else "Unassigned",
            "report_id": str(reports[target.id]) if target.id in reports else None,
            # Other complaints holding the same canonical target -- shown
            # for traceability, never as extra rows.
            "also_in_complaints": sorted(others),
        })

    items = _apply_filters(items, search=search, platform=platform, status=status)
    total = len(items)

    if not all_rows:
        offset = max(0, (page - 1) * page_size)
        items = items[offset: offset + page_size]

    return {
        "date": day.isoformat(), "total": total, "page": page,
        "page_size": page_size, "items": items,
    }


def _apply_filters(items, *, search, platform, status):
    """Applied after grouping, because grouping decides which occurrence
    represents the work -- filtering the raw rows first could keep an
    occurrence that grouping would then have discarded."""

    if platform:
        items = [i for i in items if i["platform"] == platform]
    if status:
        items = [i for i in items if i["status"] == status]
    if search:
        needle = search.strip().lower()
        items = [
            i for i in items
            if needle in (i["complaint_number"] or "").lower()
            or needle in (i["application_name"] or "").lower()
            or needle in (i["assignee_name"] or "").lower()
        ]
    return items
