"""Per-analyst performance, for the Admin Dashboard.

Driven by the OUTCOME of each assigned Work Item, not by report
submissions. An assigned Work Item ends up in exactly one of three
states, and only the first two count as completed performance:

    Total Work Items
        |- Reports          an analyst report was actually submitted
        |- Not Available    marked not_available (the canonical status)
        `- Pending          still open -- visible in the detail, but
                            never counted as completed performance

So an analyst with one report and one Not Available shows Reports = 1
and Not Available = 1, never Reports = 2.

Built entirely from EXISTING records -- no new fields, no migration:

  who        investigation_targets.assigned_to_user_id (a real FK; the
             report_links.analyst_name column is client-supplied free
             text and cannot be trusted for attribution)
  work       investigation_targets.assigned_at    -- the period anchor
  outcome    investigation_targets.status          -- status_service.TARGET_NOT_AVAILABLE
  the report report_links                          -- the submission record
  submitted  report_links.created_at

REPORT COUNT -- one submission is ONE report however many Work Items it
covers. A co-submitted ("linked") row carries
co_submitted_with_report_link_id pointing at the primary submission, so
only rows where that is NULL attach as a report. A report linked across
four Work Items counts once; the detail still lists every Work Item it
covered, so nothing is hidden -- only the COUNT is de-duplicated.

AVG TIME -- from SUBMITTED REPORTS ONLY. Not Available and Pending Work
Items never enter the average: neither has a report, so neither has a
meaningful duration. A report whose Work Item has no assigned_at yields
None ("N/A") and is excluded rather than counted as a fake 0, which
would silently drag every average down.

Deliberately EXCLUDED from these numbers:
  - external_processing_jobs (Telegram Scraper / Web Scraper / Web
    Investigator output is machine work, not an analyst's report)
  - Telegram evidence URLs and the websites discovered from them
  - inactive users (User.is_active is False) -- excluded in the QUERY,
    not hidden in React
"""

from __future__ import annotations

import datetime as dt
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.models.report_link import ReportLink
from app.models.role import Role
from app.models.user import User
from app.modules.complaints import status_service

# Outcome labels used by both the counts and the detail rows, so the two
# can never disagree about what a Work Item's outcome was.
OUTCOME_REPORT = "report"
OUTCOME_NOT_AVAILABLE = "not_available"
# A terminal, non-report outcome, exactly like Not Available: the work is
# resolved, but no report was expected and none was produced. Kept as its
# OWN outcome rather than folded into not_available so the count stays
# separately visible.
OUTCOME_RESTRICTED = "restricted"
OUTCOME_PENDING = "pending"
# Covered by a report submitted against ANOTHER Work Item. Genuinely
# completed work, but deliberately NOT counted as a second report -- kept
# distinct from Pending so it doesn't inflate the pending figure either.
OUTCOME_COVERED_BY_LINKED = "covered_by_linked_report"


def resolve_period(period: str, start: dt.date | None = None, end: dt.date | None = None) -> tuple[dt.datetime, dt.datetime]:
    """The half-open [start, end) window for a period name.

    Weeks start Monday, matching the ISO convention the rest of the
    application uses. A custom range is inclusive of its end DATE, so
    "1st to 10th" includes everything that happened on the 10th.
    """

    today = dt.date.today()
    if period == "custom" and start and end:
        first, last = start, end
    elif period == "month":
        first = today.replace(day=1)
        last = today
    else:  # "week" is the default
        first = today - dt.timedelta(days=today.weekday())
        last = today

    begin = dt.datetime.combine(first, dt.time.min, tzinfo=dt.timezone.utc)
    # Half-open: + 1 day on the end date, so the final day is fully
    # included without an off-by-one that silently drops its work.
    finish = dt.datetime.combine(last + dt.timedelta(days=1), dt.time.min, tzinfo=dt.timezone.utc)
    return begin, finish


def _format_duration(minutes: float | None) -> str | None:
    """38 -> "38 min"; 72 -> "1h 12m". None stays None so the UI shows
    "N/A" rather than a misleading 0."""

    if minutes is None:
        return None
    total = int(round(minutes))
    if total < 60:
        return f"{total} min"
    return f"{total // 60}h {total % 60:02d}m"


def _assigned_work_items(session: Session, begin: dt.datetime, finish: dt.datetime):
    """Every Work Item assigned to an analyst in the window, with its
    complaint and -- where one exists -- the analyst report submitted for
    it.

    The period anchor is assigned_at: this measures what an analyst was
    given to do in the period, then what became of it. An OUTER join to
    report_links means a Work Item with no report still appears (as Not
    Available or Pending) rather than vanishing from the numbers.

    The co_submitted filter on the join is what keeps a linked report
    from counting once per Work Item it covers.

    ONE query, joined -- not a per-analyst or per-Work-Item follow-up.
    """

    return session.execute(
        select(
            InvestigationTarget.id.label("target_id"),
            # The canonical target this occurrence belongs to -- what
            # makes "one work item" mean one investigation rather than
            # one row per complaint it appears in.
            InvestigationTarget.indicator_id.label("indicator_id"),
            InvestigationTarget.platform,
            InvestigationTarget.target_name,
            InvestigationTarget.status,
            InvestigationTarget.assigned_at,
            InvestigationTarget.assigned_to_user_id,
            Complaint.id.label("complaint_id"),
            Complaint.complaint_number,
            ReportLink.id.label("report_link_id"),
            ReportLink.created_at.label("submitted_at"),
            # The date the ANALYST recorded, which for backfilled
            # historical work is the only truthful one -- created_at is
            # simply when the row was typed in.
            ReportLink.submission_date,
            ReportLink.google_doc_url,
        )
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .outerjoin(
            ReportLink,
            (ReportLink.investigation_target_id == InvestigationTarget.id)
            # Only a PRIMARY submission attaches here. A linked row
            # belongs to another report and must not make this Work Item
            # look like a separate report of its own.
            & ReportLink.co_submitted_with_report_link_id.is_(None),
        )
        # Whether a LINKED report covers this Work Item. It must not
        # attach as a report above (that would double-count), but it is
        # also not Pending -- the work genuinely was reported on, just
        # under another Work Item's submission. Without this such a Work
        # Item fell through to "pending" and inflated the pending count.
        .add_columns(
            select(ReportLink.co_submitted_with_report_link_id)
            .where(
                ReportLink.investigation_target_id == InvestigationTarget.id,
                ReportLink.co_submitted_with_report_link_id.is_not(None),
            )
            .limit(1)
            .correlate(InvestigationTarget)
            .scalar_subquery()
            .label("covered_by_report_id")
        )
        .where(
            InvestigationTarget.assigned_to_user_id.is_not(None),
            InvestigationTarget.assigned_at >= begin,
            InvestigationTarget.assigned_at < finish,
            InvestigationTarget.deleted_at.is_(None),
        )
        .order_by(InvestigationTarget.assigned_at.desc())
    ).all()


def _linked_targets_by_report(session: Session, report_ids: list[UUID]) -> dict[UUID, list[dict]]:
    """The additional Work Items each report also covered.

    One query for ALL reports rather than one per report -- the N+1 this
    avoids would otherwise scale with the number of reports on screen.
    """

    if not report_ids:
        return {}

    rows = session.execute(
        select(
            ReportLink.co_submitted_with_report_link_id,
            InvestigationTarget.id,
            InvestigationTarget.platform,
            InvestigationTarget.target_name,
        )
        .join(InvestigationTarget, InvestigationTarget.id == ReportLink.investigation_target_id)
        .where(ReportLink.co_submitted_with_report_link_id.in_(report_ids))
    ).all()

    grouped: dict[UUID, list[dict]] = {}
    for primary_id, target_id, platform, target_name in rows:
        grouped.setdefault(primary_id, []).append({
            "target_id": str(target_id), "platform": platform, "target_name": target_name,
        })
    return grouped


def _outcome_of(row) -> str:
    """A Work Item's final outcome. A submitted report wins over status:
    it is the strongest evidence the work was actually done.

    Restricted / Explicit is the ONE exception, and is checked before
    everything else. If a report exists from an earlier processing step
    and the Work Item is then ruled explicit, that report must not go on
    earning report credit -- the target should never have been in the
    complaint. The report row itself is untouched and still viewable;
    this only decides how the work is counted.
    """

    if row.status == status_service.TARGET_RESTRICTED:
        return OUTCOME_RESTRICTED
    if row.report_link_id is not None:
        return OUTCOME_REPORT
    if row.covered_by_report_id is not None:
        # Reported on under another Work Item's submission -- completed
        # work, but not a second report and not pending either.
        return OUTCOME_COVERED_BY_LINKED
    if row.status == status_service.TARGET_NOT_AVAILABLE:
        return OUTCOME_NOT_AVAILABLE
    return OUTCOME_PENDING


def _effective_submitted_at(row) -> dt.datetime | None:
    """When the report was ACTUALLY submitted.

    created_at is when the row was written to the database. For work
    entered as it happens those are the same thing, but for backfilled
    historical work they are months apart -- and using created_at there
    produced durations like "816h 23m" for work that genuinely took 42
    minutes.

    submission_date is what the analyst recorded, so it wins whenever it
    disagrees with created_at's date. It is a DATE with no time, so it is
    anchored to the same clock time created_at carries: that keeps a
    same-day report's real duration intact, and for a backfilled one any
    time-of-day is equally arbitrary.
    """

    if row.submitted_at is None:
        return None
    recorded = getattr(row, "submission_date", None)
    if recorded is None or recorded == row.submitted_at.date():
        return row.submitted_at
    return dt.datetime.combine(recorded, row.submitted_at.timetz())


def _duration_minutes(row) -> float | None:
    """Minutes from assignment to report submission, or None when that
    genuinely cannot be computed -- never a fake 0."""

    submitted = _effective_submitted_at(row)
    if row.report_link_id is None or row.assigned_at is None or submitted is None:
        return None
    # Excluded from Avg Time even when an earlier report link exists: the
    # elapsed time to a report on a target that turned out to be explicit
    # is not a measure of investigation work.
    if row.status == status_service.TARGET_RESTRICTED:
        return None
    if submitted < row.assigned_at:
        return None  # clock skew or a corrected timestamp -- not a real duration
    return (submitted - row.assigned_at).total_seconds() / 60


def analyst_report_performance(
    session: Session, *, period: str = "week",
    start: dt.date | None = None, end: dt.date | None = None,
    analyst_id: UUID | None = None,
) -> dict:
    """Summary per analyst, plus every assigned Work Item behind those
    numbers.

    `analyst_id` narrows to a single analyst for the "View More" view --
    the same computation, filtered, so the detail can never disagree with
    the summary row it was opened from.
    """

    begin, finish = resolve_period(period, start, end)
    rows = _assigned_work_items(session, begin, finish)

    if analyst_id is not None:
        rows = [r for r in rows if r.assigned_to_user_id == analyst_id]

    linked = _linked_targets_by_report(
        session, [r.report_link_id for r in rows if r.report_link_id is not None]
    )

    # ACTIVE analysts only, excluded in the query rather than hidden in
    # React. An active analyst with no completed work still belongs in
    # the table, at zero.
    analysts = session.scalars(
        select(User).join(Role, Role.id == User.role_id).where(
            Role.code == "analyst",
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        ).order_by(User.full_name)
    ).all()
    if analyst_id is not None:
        analysts = [a for a in analysts if a.id == analyst_id]

    by_analyst: dict[UUID, list] = {}
    for row in rows:
        by_analyst.setdefault(row.assigned_to_user_id, []).append(row)

    summaries = []
    for analyst in analysts:
        analyst_rows = by_analyst.get(analyst.id, [])
        outcomes = [_outcome_of(r) for r in analyst_rows]

        # Durations come ONLY from submitted reports -- a Not Available
        # or Pending Work Item has no report and therefore no meaningful
        # duration, and must never drag the average.
        durations = [d for d in (_duration_minutes(r) for r in analyst_rows) if d is not None]
        reports = outcomes.count(OUTCOME_REPORT)
        average = sum(durations) / len(durations) if durations else None
        total = sum(durations) if durations else None

        summaries.append({
            "analyst_id": str(analyst.id),
            "analyst_name": analyst.full_name or analyst.username,
            "complaints": len({r.complaint_id for r in analyst_rows}),
            # Distinct CANONICAL targets, not rows. Assignment now
            # propagates across every occurrence of one target, so
            # counting rows would turn one channel investigated once into
            # four work items the moment it appeared in four complaints.
            # Rows without an indicator fall back to their own id, so
            # nothing is silently merged.
            "work_items": len({
                r.indicator_id if getattr(r, "indicator_id", None) else r.target_id
                for r in analyst_rows
            }),
            # Kept separate and unchanged: how many occurrences the
            # analyst is attributed on, which is real coverage
            # information rather than workload.
            "work_item_occurrences": len(analyst_rows),
            "reports": reports,
            "not_available": outcomes.count(OUTCOME_NOT_AVAILABLE),
            "restricted": outcomes.count(OUTCOME_RESTRICTED),
            "pending": outcomes.count(OUTCOME_PENDING),
            # Completed under another Work Item's report -- surfaced
            # so Reports + Not Available + Pending + this always adds
            # up to Work Items, with no unexplained remainder.
            "covered_by_linked_report": outcomes.count(OUTCOME_COVERED_BY_LINKED),
            "average_minutes": round(average, 1) if average is not None else None,
            "average_time": _format_duration(average),
            "total_time": _format_duration(total),
            # Reports whose duration could not be computed -- shown so a
            # partial average never looks like a complete one.
            "reports_with_unknown_duration": reports - len(durations),
        })

    details = [
        {
            "target_id": str(r.target_id),
            "target_name": r.target_name,
            "platform": r.platform,
            "complaint_id": str(r.complaint_id),
            "complaint_number": r.complaint_number,
            "assigned_at": r.assigned_at.isoformat() if r.assigned_at else None,
            "outcome": _outcome_of(r),
            "analyst_id": str(r.assigned_to_user_id) if r.assigned_to_user_id else None,
            # Null for a Not Available or Pending Work Item -- there is no
            # report to open.
            "report_link_id": str(r.report_link_id) if r.report_link_id else None,
            "submitted_at": (_effective_submitted_at(r).isoformat() if _effective_submitted_at(r) else None),
            "google_doc_url": r.google_doc_url,
            "time_taken": _format_duration(_duration_minutes(r)),
            # The other Work Items this same report also covered -- the
            # count treats them as one report, so they are shown here
            # rather than silently dropped.
            "also_covers": linked.get(r.report_link_id, []) if r.report_link_id else [],
        }
        for r in rows
    ]

    return {
        "period": period,
        "period_start": begin.date().isoformat(),
        "period_end": (finish - dt.timedelta(days=1)).date().isoformat(),
        "analysts": summaries,
        "work_items": details,
    }
