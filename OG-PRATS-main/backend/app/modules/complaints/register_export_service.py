"""Backend data for the "Complaint Register (all)" export.

Two things the spreadsheet needs, both computed here so React receives
finished data rather than aggregating in the browser:

  * The register itself, ordered by complaint number ASCENDING and
    NUMERICALLY -- 1, 2, 10, 100, not the lexicographic 1, 10, 100, 2.
  * An Application Summary: for each display-status bucket, BOTH how many
    COMPLAINTS sit in it and how many Work Items ("applications") those
    complaints carry between them, split by platform.

APPLICATION = one investigation_target (Work Item / target URL), counted
per OCCURRENCE. Sub-work-items (websites discovered inside a Telegram
channel's evidence) are excluded here exactly as they are everywhere
else. total_applications is usually larger than total_complaints for a
bucket, since one complaint commonly carries several Work Items across
platforms -- that's expected, not a double-count.

STATUS is the DISPLAY status -- a manual Admin override wins over the
derived value -- via status_service.display_status, the same resolution
the Dashboard, the list and Complaint Details use. There is deliberately
no second status calculation for Excel.

DUPLICATE is a distinct bucket keyed on duplicate_of_complaint_id (a
duplicate COMPLAINT), not on duplicate Work Items -- the two are
different concepts. A duplicate complaint's applications are reported
under Duplicate and nowhere else, so nothing is double-counted.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.modules.complaints.status_service import display_status

PLATFORMS = ("website", "telegram", "android", "ios", "other")

#: The five status rows the summary reports, in order. Not Applicable and
#: Complaint Skipped are deliberately omitted -- they describe complaints
#: with nothing to investigate, so they have no application counts to add.
SUMMARY_STATUSES = ("completed", "partially_completed", "pending", "duplicate", "not_available")
_STATUS_LABELS = {
    "completed": "Completed",
    "partially_completed": "Partially Completed",
    "pending": "Pending",
    "duplicate": "Duplicate Complaints",
    "not_available": "Not Available",
}

_LEADING_INT = re.compile(r"\d+")


def _natural_key(complaint_number: str) -> tuple:
    """Sort key that orders 1, 2, 10, 100 numerically.

    Complaint numbers look like "194-2026" -- a running number, a dash,
    then a year. The leading integer is what an analyst means by "in
    order", so it sorts first; the raw string breaks ties and keeps any
    non-numeric complaint number deterministic rather than crashing.
    """

    match = _LEADING_INT.match(complaint_number or "")
    leading = int(match.group()) if match else float("inf")
    return (leading, complaint_number or "")


def register_rows(session: Session) -> list[Complaint]:
    """Every non-deleted complaint, numerically ascending by number.

    Sorted in Python rather than SQL because the numeric order lives in
    the leading integer of a text column; a plain ORDER BY on that text
    gives the lexicographic 1, 10, 100, 2. The set is the whole register
    either way, so this is one query and one in-memory sort, not N+1.
    """

    complaints = list(session.scalars(
        select(Complaint).where(Complaint.deleted_at.is_(None))
    ).all())
    complaints.sort(key=lambda c: _natural_key(c.complaint_number))
    return complaints


def _bucket(complaint: Complaint) -> str | None:
    """Which summary row a complaint's applications belong to.

    A duplicate complaint goes to Duplicate regardless of its status, so
    its applications are counted once, there. Otherwise the display
    status decides -- and a status outside the five summary buckets
    (not_applicable / skipped / in_progress / closed) contributes no
    application counts.
    """

    if complaint.duplicate_of_complaint_id is not None:
        return "duplicate"
    status = display_status(complaint)
    return status if status in SUMMARY_STATUSES else None


def application_summary(session: Session) -> list[dict[str, Any]]:
    """Complaint counts AND Application (Work Item) counts, per
    display-status bucket x platform.

    Each row reports two totals:
      * total_complaints -- how many COMPLAINTS sit in this bucket. Same
        complaint-level count the Dashboard's Complaint Overview cards
        and the Duplicates export sheet use (duplicate_of_complaint_id
        for Duplicate; display_status for the other four).
      * total_applications -- how many Work Items (investigation_targets,
        i.e. target URLs) those complaints carry between them, and the
        per-platform breakdown of that same figure. One complaint can
        own several Work Items across platforms, so this is usually
        larger than total_complaints -- that is expected, not a bug.

    Two grouped queries total -- complaints by (id -> bucket), then Work
    Items grouped by (complaint_id, platform) -- joined in Python. No
    per-complaint or per-work-item follow-up query.
    """

    complaints = session.scalars(
        select(Complaint).where(Complaint.deleted_at.is_(None))
    ).all()
    bucket_by_complaint = {c.id: _bucket(c) for c in complaints}

    complaint_totals = dict.fromkeys(SUMMARY_STATUSES, 0)
    for bucket in bucket_by_complaint.values():
        if bucket is not None:
            complaint_totals[bucket] += 1

    # Work Item occurrences per complaint and platform. Sub-work-items
    # excluded, matching every other platform count in the system.
    rows = session.execute(
        select(
            InvestigationTarget.complaint_id,
            InvestigationTarget.platform,
            func.count().label("n"),
        )
        .where(
            InvestigationTarget.deleted_at.is_(None),
            InvestigationTarget.discovered_from_target_id.is_(None),
        )
        .group_by(InvestigationTarget.complaint_id, InvestigationTarget.platform)
    ).all()

    counts = {status: dict.fromkeys(PLATFORMS, 0) for status in SUMMARY_STATUSES}
    for complaint_id, platform, n in rows:
        bucket = bucket_by_complaint.get(complaint_id)
        if bucket is None:
            continue
        key = platform if platform in PLATFORMS else "other"
        counts[bucket][key] += n

    summary = []
    for status in SUMMARY_STATUSES:
        per_platform = counts[status]
        summary.append({
            "status": _STATUS_LABELS[status],
            "total_complaints": complaint_totals[status],
            "total_applications": sum(per_platform.values()),
            **{platform: per_platform[platform] for platform in PLATFORMS},
        })
    return summary


def register_export(session: Session) -> dict[str, Any]:
    """The whole payload the export endpoint returns: the ascending
    register plus the Application Summary."""

    complaints = register_rows(session)
    return {
        "complaints": [_register_row(c) for c in complaints],
        "application_summary": application_summary(session),
    }


def _register_row(complaint: Complaint) -> dict[str, Any]:
    """One register row. Reads the CURRENT complaint record, so an edited
    subject (Complaint.title) exports its new value."""

    return {
        "complaint_id": str(complaint.id),
        "complaint_number": complaint.complaint_number,
        "subject": complaint.title,
        "status": display_status(complaint),
        "priority": complaint.priority,
        "received_date": complaint.received_date.isoformat() if complaint.received_date else None,
        "remarks": complaint.remarks,
        "is_duplicate": complaint.duplicate_of_complaint_id is not None,
    }
