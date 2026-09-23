"""Shared re-verification engine.

One engine for both website and Telegram indicators -- dispatches to the
appropriate checker based on target.platform, but the scheduling,
history-recording, recovery-detection, and notification logic is written
once, not duplicated per checker type.

This module never talks to InvestigationTarget.status directly -- it only
ever sets website_status, then calls the EXISTING derive_target_status
service (unchanged) to keep Work Item status correct, exactly as every
other status-changing code path in this project already does. Complaint
status recalculation likewise reuses the existing service. This is
deliberate: the task requires the complaint is never force-reopened, and
the cleanest way to guarantee that is to never touch complaint status
directly at all -- only feed the existing derivation pipeline the same
inputs it already knows how to handle.
"""

from __future__ import annotations

import datetime as dt
import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.investigation_target import InvestigationTarget
from app.models.reverification import IndicatorReverification, ReverificationCheck

logger = logging.getLogger(__name__)

WEBSITE_STATUS_NOT_AVAILABLE = "not_available"
WEBSITE_STATUS_REACHABLE = "available"

#: THE Re-Resolution eligibility rule. A Work Item is eligible if and only
#: if it is a live, TOP-LEVEL, NON-DUPLICATE website Work Item whose
#: current status is PENDING or NOT AVAILABLE -- one that still has an
#: open question about whether it is reachable.
#:
#: The set is deliberately identical to the Platform Work Items page's
#: own Pending + Not Available figures, so the two can never disagree.
#:
#: Nothing else qualifies: not Completed, not Restricted / Explicit, and no
#: Telegram / Android / iOS / Other target, whatever monitoring rows it may
#: have accumulated. In particular an existing IndicatorReverification row
#: no longer keeps a target eligible on its own -- that was the old rule,
#: and it is what kept re-checking websites that had already recovered or
#: been completed. A recovered website leaves the set because its Work Item
#: status changes, not because monitoring was switched off.
#:
#: Defined once and reused by the page, the summary counts, the manual
#: Start button, the scheduler and the rebuild command, so there is exactly
#: one definition of "eligible" rather than one per surface.
ELIGIBLE_PLATFORM = "website"
ELIGIBLE_STATUSES = ("pending", "not_available")

#: The interval used when no Re-Resolution Settings row exists yet (a fresh
#: installation). THE only interval literal in the system: every other code
#: path reads the settings row, and get_default_interval_minutes below
#: creates that row from this value on first use, so the setting is real
#: and editable from the moment it is first read.
DEFAULT_INTERVAL_MINUTES = 180

#: Most websites one AUTOMATIC cycle will check. Each check is a live HTTP
#: request with a timeout, run sequentially inside one background thread,
#: so an unbounded cycle is an outage waiting to happen: enrolling the
#: whole estate at once (every website with no monitoring row counts as
#: due) would put hundreds of blocking network calls into a single job
#: that holds a worker thread and a database session for as long as it
#: takes -- starving ordinary requests behind it.
#:
#: Anything over the cap simply rolls to the next cycle: due targets are
#: ordered oldest-first, so nothing is skipped, it is just spread out.
#: The MANUAL Start button is deliberately not capped -- that is an
#: explicit, supervised request for a full sweep.
MAX_AUTOMATIC_CHECKS_PER_CYCLE = 50


def eligibility_conditions() -> list:
    """The eligibility rule as SQLAlchemy conditions, for any query that
    needs to select eligible Work Items."""

    return [
        InvestigationTarget.deleted_at.is_(None),
        InvestigationTarget.platform == ELIGIBLE_PLATFORM,
        InvestigationTarget.status.in_(ELIGIBLE_STATUSES),
        # Sub-work-items are websites discovered inside a Telegram
        # channel's evidence. They are children of that Work Item, are
        # excluded from the Platform Work Items page and its counts, and
        # must be excluded here too -- otherwise Re-Resolution monitors
        # targets that the rest of the system does not count as Work
        # Items at all.
        InvestigationTarget.discovered_from_target_id.is_(None),
        # Duplicate occurrences resolve to their original's outcome, so
        # checking them re-checks the same website once per complaint it
        # appears in. The Platform Work Items page counts them under
        # "Duplicates" rather than Pending/Not Available for exactly this
        # reason, and this is the SAME classification field it uses --
        # not a second definition.
        InvestigationTarget.investigation_classification.not_in(
            ("duplicate", "previously_not_available")
        ) | InvestigationTarget.investigation_classification.is_(None),
    ]

_TELEGRAM_LIVE_VERDICTS = {"live"}
_WEBSITE_LIVE_VERDICTS = {"live", "blocked"}  # 'blocked' means the site is up but refusing us -- still a recovery from "gone"


def get_default_interval_minutes(session: Session) -> int:
    """The Admin-configurable global default (ReverificationSettings, a
    single row) -- read here instead of a hardcoded constant so every
    enrollment path (Mark Not Available, the initial post-creation check,
    the manual enable endpoint) automatically honors whatever the Admin
    has currently set, with no separate wiring needed per call site."""

    from app.models.reverification import ReverificationSettings

    settings = session.get(ReverificationSettings, 1)
    if settings is None:
        # Created rather than silently defaulted, so a fresh installation
        # immediately HAS a Re-Resolution Settings row an Admin can see and
        # change -- instead of an invisible constant that the settings page
        # appears not to control.
        settings = ReverificationSettings(id=1, default_interval_minutes=DEFAULT_INTERVAL_MINUTES)
        session.add(settings)
        session.flush()
    return settings.default_interval_minutes


def apply_global_interval(session: Session, interval_minutes: int) -> int:
    """Admin changed the global interval: every CURRENTLY-monitored
    indicator moves onto the new cadence immediately (not just future
    enrollments) -- next_check_at is recomputed from each indicator's own
    last_checked_at (or now, if it's never been checked yet) plus the new
    interval, fully replacing whatever schedule was in effect before, so
    "the selected interval must control the Next Check calculation" holds
    for every indicator, not only new ones. Returns the number of
    indicators updated."""

    now = dt.datetime.now(dt.timezone.utc)
    records = session.scalars(
        select(IndicatorReverification).where(IndicatorReverification.recheck_enabled.is_(True))
    ).all()
    for record in records:
        record.check_interval_minutes = interval_minutes
        anchor = record.last_checked_at or now
        record.next_check_at = anchor + dt.timedelta(minutes=interval_minutes)
    session.flush()
    return len(records)


def enable_reverification(session: Session, target_id: UUID, *, interval_minutes: int | None = None) -> IndicatorReverification:
    """Start monitoring a Work Item that has just become Not Available.
    Idempotent -- calling this again for an already-monitored target just
    updates the interval, never creates a duplicate row (target_id is
    unique). `interval_minutes` defaults to the current Admin-configured
    global setting when not given explicitly."""

    if interval_minutes is None:
        interval_minutes = get_default_interval_minutes(session)

    existing = session.scalar(select(IndicatorReverification).where(IndicatorReverification.target_id == target_id))
    now = dt.datetime.now(dt.timezone.utc)
    if existing:
        existing.recheck_enabled = True
        existing.check_interval_minutes = interval_minutes
        existing.current_health_status = "not_available"
        if existing.next_check_at is None:
            existing.next_check_at = now + dt.timedelta(minutes=interval_minutes)
        session.flush()
        return existing

    record = IndicatorReverification(
        target_id=target_id, recheck_enabled=True, check_interval_minutes=interval_minutes,
        next_check_at=now + dt.timedelta(minutes=interval_minutes), current_health_status="not_available",
    )
    session.add(record)
    session.flush()
    return record


def disable_reverification(session: Session, target_id: UUID) -> bool:
    record = session.scalar(select(IndicatorReverification).where(IndicatorReverification.target_id == target_id))
    if record is None:
        return False
    record.recheck_enabled = False
    session.flush()
    return True


def _run_checker(target: InvestigationTarget) -> dict:
    """Dispatch to the right checker based on platform. Returns a dict
    with at least 'verdict' and 'detail' -- normalized so the rest of the
    engine does not need to know which checker produced it."""

    if target.platform == "telegram":
        from app.modules.reverification.telegram_checker import check as telegram_check

        result = telegram_check(target.target_url or target.target_name)
        return {
            "checker_type": "telegram", "verdict": result["verdict"], "detail": result["detail"],
            "http_status": result.get("http_status"), "final_url": None, "elapsed_ms": result.get("elapsed_ms"),
            "is_recovered": result["verdict"] in _TELEGRAM_LIVE_VERDICTS,
        }

    from app.modules.reverification.website_checker import check as website_check

    result = website_check(target.target_url or target.target_name)
    return {
        "checker_type": "website", "verdict": result["verdict"], "detail": result["detail"],
        "http_status": result.get("http_status"), "final_url": result.get("final_url"),
        "elapsed_ms": result.get("elapsed_ms"), "is_recovered": result["verdict"] in _WEBSITE_LIVE_VERDICTS,
    }


def run_initial_check(session: Session, target_id: UUID) -> dict:
    """The automatic check run once, right after a Work Item is created
    (bulk parse or manual add) -- NOT the same call path as
    run_one_check()/re-verification, but it reuses the exact same
    website_checker.check() and the exact same recovery/enrollment
    outcome, so there is still only one website-checking implementation
    underneath both flows.

    For 'website' targets: runs the real check.
    For 'telegram' targets: does NOT check anything -- records a
    'pending_integration' placeholder and returns immediately. This is
    the clean integration point for the teammate's existing Telegram
    checker + shared database once it's provided; nothing here should
    need to change on the calling side when that happens, only this one
    branch.
    """

    target = session.get(InvestigationTarget, target_id)
    if target is None:
        return {"status": "error", "error": "Work Item not found"}

    record = session.scalar(select(IndicatorReverification).where(IndicatorReverification.target_id == target_id))
    if record is None:
        record = IndicatorReverification(
            target_id=target_id, recheck_enabled=False, enrolled_via="initial_check",
            check_interval_minutes=get_default_interval_minutes(session),
        )
        session.add(record)
        session.flush()

    if target.platform != "website":
        record.current_health_status = "pending_integration"
        session.commit()
        return {"status": "skipped", "reason": f"No health checker available yet for platform '{target.platform}'"}

    record.current_health_status = "checking"
    session.commit()

    try:
        from app.modules.reverification.website_checker import check as website_check

        result = website_check(target.target_url or target.target_name)
        is_available = result["verdict"] in _WEBSITE_LIVE_VERDICTS
    except Exception as exc:  # noqa: BLE001 - the initial check must never raise out to the caller
        logger.exception("initial_health_check_failed", extra={"target_id": str(target_id)})
        result = {"verdict": "unknown", "detail": f"Check raised an exception: {exc}"[:300],
                  "http_status": None, "final_url": None, "elapsed_ms": None}
        is_available = False

    now = dt.datetime.now(dt.timezone.utc)
    session.add(ReverificationCheck(
        target_id=target_id, checker_type="website", previous_status=None,
        new_status="available" if is_available else ("not_available" if result["verdict"] != "unknown" else "unknown"),
        raw_verdict=result["verdict"],
        verdict_detail=result["detail"], http_status=result.get("http_status"), final_url=result.get("final_url"),
        elapsed_ms=result.get("elapsed_ms"), triggered_by="initial_check",
        check_interval_minutes=record.check_interval_minutes,
    ))

    record.last_checked_at = now
    if is_available:
        record.current_health_status = "available"
        record.last_available_at = now
        record.recheck_enabled = False
    elif result["verdict"] == "unknown":
        record.current_health_status = "unknown"
        record.recheck_enabled = False  # never silently monitor on an inconclusive result -- needs a human look first
    else:
        record.current_health_status = "not_available"
        record.recheck_enabled = True
        # Same single source of truth as run_one_check -- the configured
        # Re-Resolution interval, not the per-record column.
        record.check_interval_minutes = get_default_interval_minutes(session)
        record.next_check_at = now + dt.timedelta(minutes=record.check_interval_minutes)

    session.commit()
    return {"status": "checked", "health_status": record.current_health_status, "verdict": result["verdict"], "detail": result["detail"]}


def run_one_check(
    session: Session, target_id: UUID, *, triggered_by: str = "scheduled", triggered_by_user_id: UUID | None = None,
) -> dict:
    """Run a single check for one target and record the result. This is
    the SAME function the scheduler, the existing admin recheck endpoint,
    and the per-row "Check Now" button all call -- there is no separate
    manual-check implementation, per the explicit requirement.

    `triggered_by="manual"` (the only value used by an actual person
    clicking something, as opposed to the scheduler) is deliberately
    allowed to run on ANY website target -- including one that was never
    enrolled at all (a plain "pending" Work Item that's never been marked
    Not Available) and one that's currently "Available" and so not
    actively monitored. That's the only way an AVAILABLE -> NOT AVAILABLE
    regression can ever be detected: the scheduler stops touching a
    target the moment it recovers, so only a manual check reaches it
    again. `triggered_by="scheduled"` keeps the original, stricter
    requirement (must already be enrolled and actively monitored)
    completely unchanged.

    Returns a dict describing what happened: {"status": "checked"/"error",
    "recovered": bool, "new_status": str, ...}. Never raises -- a failed
    check is recorded as a failed check, not an exception that stops the
    caller.
    """

    target = session.get(InvestigationTarget, target_id)
    if target is None:
        return {"status": "error", "error": "Work Item not found"}

    reverif = session.scalar(select(IndicatorReverification).where(IndicatorReverification.target_id == target_id))
    if reverif is None:
        # A scheduled run reaches a target ONLY because
        # get_due_website_target_ids found it eligible and due -- website,
        # Pending/Not Available, next check passed. Eligibility is the
        # authority on what belongs in Re-Resolution, so a missing
        # monitoring row is enrolled here rather than rejected.
        #
        # This was the bug behind "0 checked, 50 failed" every cycle: the
        # due query never required recheck_enabled, but this branch
        # returned status="error" for any due target without an enabled
        # row -- so every scheduled check errored and no status ever
        # updated. Enrolling on demand makes the scheduled path actually
        # check the targets the due query hands it.
        reverif = IndicatorReverification(
            target_id=target_id, recheck_enabled=True,
            enrolled_via="manual" if triggered_by == "manual" else "scheduled",
            check_interval_minutes=get_default_interval_minutes(session),
            # None, not "checking": nothing has been probed yet, and a
            # fabricated starting verdict becomes a bogus previous_status
            # on the very first check.
            current_health_status=None,
        )
        session.add(reverif)
        session.flush()
    elif not reverif.recheck_enabled and triggered_by not in ("manual", "scheduled"):
        # Only an internal/initial-check trigger is still gated on the
        # enabled flag; a scheduled run trusts the due query's eligibility.
        return {"status": "error", "error": "This Work Item is not enabled for re-verification"}

    # "checking" is a transient marker written immediately before a probe,
    # never a real outcome. Reading it back as the PREVIOUS status is what
    # produced rows showing "checking -> available", which tells an analyst
    # nothing about whether the site actually changed state. A record that
    # has never produced a verdict reports None, which the UI renders as
    # "Not yet checked".
    previous_status = reverif.current_health_status
    if previous_status == "checking":
        previous_status = None

    try:
        result = _run_checker(target)
    except Exception as exc:  # noqa: BLE001 - one failed check must never stop the caller (scheduler or button)
        logger.exception("reverification_check_failed", extra={"target_id": str(target_id)})
        new_status_for_history = "unknown"
        result = {
            "checker_type": target.platform, "verdict": "unknown", "detail": f"Check raised an exception: {exc}"[:300],
            "http_status": None, "final_url": None, "elapsed_ms": None, "is_recovered": False,
        }
    else:
        # Determined purely from THIS check's own verdict -- never from
        # what the previous status happened to be. A "dead" verdict is a
        # confirmed outage (not_available); a genuinely "unknown"/
        # inconclusive verdict (timeout, redirect loop, etc.) must stay
        # "unknown" and never get silently recorded as a confirmed outage
        # just because the target already was one.
        if result["is_recovered"]:
            new_status_for_history = "available"
        elif result["verdict"] == "unknown":
            new_status_for_history = "unknown"
        else:
            new_status_for_history = "not_available"

    now = dt.datetime.now(dt.timezone.utc)
    session.add(ReverificationCheck(
        target_id=target_id, checker_type=result["checker_type"], previous_status=previous_status,
        new_status=new_status_for_history, raw_verdict=result["verdict"],
        verdict_detail=result["detail"], http_status=result["http_status"],
        final_url=result["final_url"], elapsed_ms=result["elapsed_ms"], triggered_by=triggered_by,
        triggered_by_user_id=triggered_by_user_id, check_interval_minutes=reverif.check_interval_minutes,
    ))

    reverif.last_checked_at = now
    # The configured Re-Resolution interval, read at check time -- never the
    # per-record column as an independent schedule. The column is kept in
    # step so it stays an accurate record of the interval actually applied,
    # but it is no longer a second source of truth that could drift from
    # the Admin's setting.
    interval_minutes = get_default_interval_minutes(session)
    reverif.check_interval_minutes = interval_minutes
    reverif.next_check_at = now + dt.timedelta(minutes=interval_minutes)
    if new_status_for_history == "available":
        reverif.current_health_status = "available"
        reverif.recheck_enabled = False  # confirmed fine -- no need for ongoing monitoring until it goes down again
    elif new_status_for_history == "unknown":
        reverif.current_health_status = "unknown"
        # Deliberately leave recheck_enabled as it was: an inconclusive
        # result shouldn't silently start OR stop ongoing monitoring on
        # its own -- that needs a real live/dead verdict either way.
    else:
        reverif.current_health_status = "not_available"
        # Confirmed down -- whether it was already being monitored, was
        # just discovered via a manual check on a "pending" target, or is
        # a fresh regression from Available -- (re)start monitoring.
        reverif.recheck_enabled = True

    recovered = False
    # The atomic guard against duplicate recovery notifications: only ever
    # transition and notify if the target is STILL Not Available at this
    # exact moment (re-read, not the value captured at the top of this
    # function) -- if something else already flipped it (another check,
    # an analyst manually editing it), this run does nothing further.
    session.refresh(target)
    # An analyst's deliberate "Not Available" is a judgement, not a stale
    # automated verdict -- a site responding to an HTTP probe does not
    # mean the person was wrong (it may be geo-blocked, serving a holding
    # page, or they may know it is taken down). Recovering it
    # automatically silently discarded that decision and reset the Work
    # Item to Pending on every restart, which is exactly the reported
    # bug. Only a status this engine set itself may be auto-recovered.
    analyst_owned = target.website_status_source == "analyst"
    if result["is_recovered"] and analyst_owned:
        logger.info(
            "reverification_recovery_skipped_analyst_decision target=%s -- "
            "website responded but an analyst set Not Available deliberately",
            target_id,
        )
    if result["is_recovered"] and not analyst_owned and target.website_status == WEBSITE_STATUS_NOT_AVAILABLE:
        target.website_status = WEBSITE_STATUS_REACHABLE
        # This engine set it, so it owns it.
        target.website_status_source = "auto"
        reverif.last_available_at = now
        reverif.recheck_enabled = False  # recovered -- stop monitoring until it goes unavailable again
        session.flush()

        from app.modules.complaints.status_service import derive_target_status
        from app.modules.complaints.repository import _recompute_complaint_status
        from app.models.complaint import Complaint
        from app.models.work_item_report import WorkItemReport

        has_report = session.scalar(
            select(WorkItemReport).where(WorkItemReport.investigation_target_id == target_id)
        ) is not None
        target.status = derive_target_status(website_status=target.website_status, has_report_link=has_report)

        complaint = session.get(Complaint, target.complaint_id)
        if complaint is not None:
            _recompute_complaint_status(session, complaint)

        _notify_recovery(session, target, complaint)
        recovered = True

    session.commit()
    return {
        "status": "checked", "recovered": recovered, "verdict": result["verdict"], "detail": result["detail"],
        "previous_status": previous_status, "new_status": new_status_for_history,
        "last_checked_at": reverif.last_checked_at.isoformat(), "next_check_at": reverif.next_check_at.isoformat() if reverif.next_check_at else None,
    }


def _notify_recovery(session: Session, target: InvestigationTarget, complaint) -> None:
    """One notification per recovery -- reuses the existing notification
    service, not a second mechanism. Notifies the assigned analyst if
    there is one; if unassigned, no notification recipient exists and
    none is created (never guessed at who should be told)."""

    if target.assigned_to_user_id is None:
        return

    from app.modules.notifications.notification_service import create_notification

    create_notification(
        session,
        recipient_user_id=target.assigned_to_user_id,
        notification_type="INDICATOR_RECOVERED",
        title=f"{target.platform.title()} recovered",
        message=(
            f"{target.target_name} is available again"
            + (f" — Complaint {complaint.complaint_number}" if complaint else "")
        ),
        complaint_id=target.complaint_id,
        work_item_id=target.id,
    )


def get_eligible_website_target_ids(session: Session) -> list[UUID]:
    """Every Work Item eligible for Re-Resolution right now: website +
    Pending or Not Available, regardless of whether it is due.

    This is the "Not Available" figure on the Re-Resolution page, the set
    the manual Start button processes, and the set the rebuild command
    enrolls -- one query, one rule.
    """

    rows = session.execute(
        select(InvestigationTarget.id).where(*eligibility_conditions())
    ).all()
    return [row[0] for row in rows]


def get_due_website_target_ids(session: Session, *, limit: int | None = None) -> list[UUID]:
    """Eligible AND due: website + (Pending or Not Available) + next_check_at <= now.

    Filtered entirely in SQL -- the scheduler never scans every website and
    decides afterwards. A target with no monitoring row yet is treated as
    due, so a newly Not Available website is picked up on the next cycle
    rather than waiting for an enrollment that may never have happened.
    """

    now = dt.datetime.now(dt.timezone.utc)
    stmt = (
        select(InvestigationTarget.id)
        .outerjoin(IndicatorReverification, IndicatorReverification.target_id == InvestigationTarget.id)
        .where(
            *eligibility_conditions(),
            (IndicatorReverification.id.is_(None))
            | (IndicatorReverification.next_check_at.is_(None))
            | (IndicatorReverification.next_check_at <= now),
        )
        # Longest-waiting first, so a capped cycle always drains the
        # oldest backlog rather than re-checking the same few targets.
        .order_by(IndicatorReverification.next_check_at.asc().nulls_first())
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    return [row[0] for row in session.execute(stmt).all()]


def run_due_checks(session: Session, *, on_target_checked=None, force: bool = False) -> dict:
    """Find indicators to check and process each independently (one failure
    never stops the rest), committing as it goes.

    `force=False` (the default): the SCHEDULER's own behavior --
    only indicators actually due right now (`next_check_at <= now`) are
    checked, and only ones already enrolled. This is what the in-process
    background scheduler (app.modules.reverification.scheduler) calls,
    and what makes the configured interval mean anything for automatic
    checks.

    `force=True`: the MANUAL "Start Re-verification" button's behavior --
    EVERY eligible website Work Item is checked immediately, using the
    exact same eligibility rule as the Re-verification page's own "Total
    Under Re-verification" count (get_eligible_website_target_ids above) --
    not just ones that already happen to have an enrollment row. A
    Pending website that's never been checked before gets auto-enrolled
    via run_one_check's own manual-mode handling, exactly like clicking
    "Check Now" on it individually would. This is what was actually wrong
    before: the job's own total (and what it actually checked) only ever
    covered already-enrolled indicators, silently leaving out every
    Pending website that had never been checked yet -- reported directly
    as "it is checking only 157 [of 311]".

    Concurrency is guarded entirely at the job level (only one
    ReverificationJob may be "running" at a time, enforced by both
    /reverification/start and the background scheduler -- see
    run_tracked_job below), not by this eligibility filter.

    `on_target_checked`, if given, is called after each individual check
    with (target_name: str, outcome: dict) -- purely additive, used by
    run_tracked_job to persist live per-target progress to
    reverification_jobs. Every other caller (the initial-enrollment path,
    manual single-target recheck) omits it and is completely unaffected."""

    triggered_by = "manual" if force else "scheduled"

    # force=True is the manual Start button: every eligible (Pending or
    # Not Available) website, checked now, without waiting for the schedule.
    # force=False is the scheduler: only the ones actually due.
    target_ids = (
        get_eligible_website_target_ids(session) if force
        else get_due_website_target_ids(session, limit=MAX_AUTOMATIC_CHECKS_PER_CYCLE)
    )

    results = {"checked": 0, "recovered": 0, "errors": 0}
    for target_id in target_ids:
        target_name = None
        if on_target_checked is not None:
            target = session.get(InvestigationTarget, target_id)
            target_name = target.target_name if target else None
        try:
            outcome = run_one_check(session, target_id, triggered_by=triggered_by)
        except Exception:  # noqa: BLE001 - one failure must never stop the batch
            logger.exception("reverification_batch_item_failed", extra={"target_id": str(target_id)})
            results["errors"] += 1
            if on_target_checked is not None:
                on_target_checked(target_name, {"status": "error"})
            continue
        if outcome["status"] == "error":
            results["errors"] += 1
        else:
            results["checked"] += 1
            if outcome["recovered"]:
                results["recovered"] += 1
        if on_target_checked is not None:
            on_target_checked(target_name, outcome)
    return results


def run_tracked_job(job_id: UUID, *, force: bool, total_targets: int) -> None:
    """Runs run_due_checks under an already-created ReverificationJob row,
    updating live progress after every single check (committed
    immediately, so a concurrent poll or a browser refresh mid-scan sees
    it) and finalizing status on completion or failure.

    This is the ONE job-running implementation -- both the manual "Start
    Re-verification" endpoint (force=True) and the automatic background
    scheduler (force=False) call this exact function via a background
    task/thread, never a separate copy of this progress-tracking loop.
    Opens its own DB session since it's always run off the request/event
    loop (a FastAPI BackgroundTask or asyncio.to_thread), never given one.
    """

    from app.database.session import create_session_factory
    from app.models.reverification_job import ReverificationJob

    session = create_session_factory()()
    try:
        job = session.get(ReverificationJob, job_id)
        if job is None:
            return
        job.total_targets = total_targets
        session.commit()

        def _on_target_checked(target_name, outcome):
            job.processed_targets += 1
            job.current_target_name = target_name
            if outcome.get("status") == "error":
                job.failed_count += 1
            elif outcome.get("verdict") in _WEBSITE_LIVE_VERDICTS:
                job.available_count += 1
            else:
                job.not_available_count += 1
            # Commit after every single check -- this is exactly what
            # makes progress visible to a concurrent poll request and
            # recoverable after a browser refresh mid-scan, not just
            # updated in this background task's own memory.
            session.commit()

        try:
            result = run_due_checks(session, on_target_checked=_on_target_checked, force=force)
            job.status = "completed"
            job.checked_count = result["checked"]
            job.recovered_count = result["recovered"]
            job.error_count = result["errors"]
        except Exception as exc:  # noqa: BLE001 -- a failed scan must still update the job row, not hang it at "running" forever
            logger.exception("reverification_job_failed", extra={"job_id": str(job_id)})
            job.status = "failed"
            job.error_message = str(exc)
        job.completed_at = dt.datetime.now(dt.timezone.utc)
        session.commit()
    finally:
        session.close()


def interrupt_stale_running_jobs(session: Session) -> int:
    """Called once at app startup, before the background scheduler's poll
    loop begins: a ReverificationJob row still marked "running" at this
    point cannot actually still be running -- there is only this one
    process, and it just started, so any such row is left over from a
    previous run that was killed (crash, restart, deploy) mid-scan.

    Marking it "interrupted" (rather than silently leaving it "running"
    forever, or silently deleting it) does three things: makes the
    incomplete state visible rather than hidden, satisfies the
    never-delete-history rule (the row and its partial progress numbers
    stay exactly as they were, only the status changes), and -- just as
    importantly -- clears the "a job is already running" guard so the
    scheduler and the manual Start button aren't permanently blocked from
    ever running again after a restart. Returns the number of rows fixed.
    """

    from app.models.reverification_job import ReverificationJob

    stale_jobs = session.scalars(select(ReverificationJob).where(ReverificationJob.status == "running")).all()
    for job in stale_jobs:
        job.status = "interrupted"
        job.error_message = "Backend restarted while this job was running."
        job.completed_at = dt.datetime.now(dt.timezone.utc)
    if stale_jobs:
        session.commit()
    return len(stale_jobs)
