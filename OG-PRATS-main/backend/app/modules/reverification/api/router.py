"""HTTP adapter for the re-verification system.

Manual recheck calls the EXACT SAME run_one_check() the scheduler uses --
not a second implementation, per the explicit requirement.
"""

from __future__ import annotations

import datetime as dt_module
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_database_session
from app.modules.auth.dependencies import CurrentUser, get_current_user, require_admin
from app.modules.complaints.envelope import success
from app.modules.reverification.engine import _WEBSITE_LIVE_VERDICTS, eligibility_conditions
from app.modules.reverification.website_checker import check as website_check
from app.models.investigation_target import InvestigationTarget
from app.models.reverification import IndicatorReverification, ReverificationCheck

router = APIRouter(tags=["Re-verification"])


class BatchCheckRequest(BaseModel):
    urls: list[str]


class ReverificationSettingsUpdate(BaseModel):
    default_interval_minutes: int


def _serialize_row(reverif: IndicatorReverification | None, target: InvestigationTarget, complaint_number: str | None) -> dict:
    if reverif is None:
        # Not_available (or merely Pending) but never entered monitoring --
        # e.g. marked Not Available through a path that predates
        # re-verification, or a Pending Work Item that's simply never been
        # checked at all. Still shown -- with sensible defaults -- rather
        # than silently hidden: the whole point of counting "eligible"
        # separately from "has a monitoring row" (see list_reverification)
        # is to surface every eligible Work Item, not just enrolled ones.
        return {
            "target_id": str(target.id),
            "complaint_id": str(target.complaint_id),
            "complaint_number": complaint_number,
            "platform": target.platform,
            "target_name": target.target_name,
            "current_status": "not_available" if target.website_status == "not_available" else None,
            "recheck_enabled": False,
            "check_interval_minutes": None,
            "last_checked_at": None,
            "next_check_at": None,
            "last_available_at": None,
        }
    return {
        "target_id": str(target.id),
        "complaint_id": str(target.complaint_id),
        "complaint_number": complaint_number,
        "platform": target.platform,
        "target_name": target.target_name,
        "current_status": reverif.current_health_status,
        "recheck_enabled": reverif.recheck_enabled,
        "check_interval_minutes": reverif.check_interval_minutes,
        "last_checked_at": reverif.last_checked_at.isoformat() if reverif.last_checked_at else None,
        "next_check_at": reverif.next_check_at.isoformat() if reverif.next_check_at else None,
        "last_available_at": reverif.last_available_at.isoformat() if reverif.last_available_at else None,
    }


@router.post("/reverification/check-batch")
def batch_check_website_status(
    payload: BatchCheckRequest,
    current_user: CurrentUser = Depends(get_current_user),
):
    """Bulk-add preview check. Reuses the exact same website_checker.check()
    that run_one_check()/run_initial_check() use -- not a second checking
    implementation, per this module's convention (see engine.py docstring)."""

    results: dict[str, dict] = {}
    for url in payload.urls:
        if not url:
            continue
        try:
            result = website_check(url)
            verdict = result["verdict"]
            if verdict in _WEBSITE_LIVE_VERDICTS:
                status = "available"
            elif verdict == "dead" and result.get("http_status") is not None:
                # A real HTTP response said the page is gone (404/410/5xx) -- trust it.
                status = "not_available"
            else:
                # "dead" with no http_status means the request never got a response at
                # all (timeout, connection refused, DNS failure, TLS failure). Many sites
                # firewall or rate-limit datacenter/server IP ranges while answering normal
                # browser traffic fine -- so a connection-level failure from this backend
                # is not proof the site is actually down. Surface it for a human to
                # confirm instead of reporting a false "Confirmed Offline".
                status = "manual_check"
            results[url] = {
                "status": status, "http_status": result.get("http_status"),
                "detail": result.get("detail"),
            }
        except Exception:
            results[url] = {"status": "manual_check", "http_status": None, "detail": None}

    return success({"results": results})


@router.get("/reverification")
def list_reverification(
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    from app.models.complaint import Complaint

    rows = session.execute(
        select(InvestigationTarget, IndicatorReverification, Complaint.complaint_number)
        .outerjoin(IndicatorReverification, IndicatorReverification.target_id == InvestigationTarget.id)
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        # engine.eligibility_conditions() -- website + Not Available, the
        # one shared rule. The page, the summary counts below, the manual
        # Start button, the scheduler and the rebuild command all use it,
        # so the Dashboard can never disagree with this table.
        .where(*eligibility_conditions())
        .order_by(IndicatorReverification.next_check_at.asc().nulls_last())
    ).all()

    items = [_serialize_row(reverif, target, complaint_number) for target, reverif, complaint_number in rows]

    # Most recent check per target, in one query (window function, not
    # N+1) -- this is where "previous status" actually comes from; the
    # IndicatorReverification row itself only tracks the current state.
    from sqlalchemy import func as sa_func

    target_ids = [target.id for target, _r, _c in rows]
    if target_ids:
        ranked = (
            select(
                ReverificationCheck.target_id, ReverificationCheck.previous_status, ReverificationCheck.new_status,
                ReverificationCheck.checked_at,
                sa_func.row_number().over(
                    partition_by=ReverificationCheck.target_id, order_by=ReverificationCheck.checked_at.desc(),
                ).label("rn"),
            )
            .where(ReverificationCheck.target_id.in_(target_ids))
            .subquery()
        )
        latest_check_rows = session.execute(
            select(ranked.c.target_id, ranked.c.previous_status, ranked.c.new_status, ranked.c.checked_at).where(ranked.c.rn == 1)
        ).all()
        latest_check_by_target = {
            str(target_id): {"previous_status": prev, "new_status": new, "checked_at": checked_at.isoformat()}
            for target_id, prev, new, checked_at in latest_check_rows
        }
        for item in items:
            latest = latest_check_by_target.get(item["target_id"])
            item["previous_status"] = latest["previous_status"] if latest else None
            item["last_check_result"] = latest["new_status"] if latest else None

    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    from app.models.report_link import ReportLink

    report_linked_target_ids = set(
        session.scalars(
            select(ReportLink.investigation_target_id).where(ReportLink.report_document_id.is_not(None))
        ).all()
    )
    todays_website_checks = session.execute(
        select(ReverificationCheck, InvestigationTarget, Complaint.complaint_number)
        .join(InvestigationTarget, InvestigationTarget.id == ReverificationCheck.target_id)
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .where(
            ReverificationCheck.checked_at >= today_start,
            ReverificationCheck.checker_type == "website",
        )
    ).all()

    recovered_rows = [
        {
            "target_id": str(target.id),
            "complaint_id": str(target.complaint_id),
            "complaint_number": complaint_number,
            "target_name": target.target_name,
            "previous_status": check.previous_status,
            "current_status": check.new_status,
            "recovered_at": check.checked_at.isoformat(),
            "has_report": target.id in report_linked_target_ids,
        }
        for check, target, complaint_number in todays_website_checks
        if check.new_status == "available" and check.previous_status not in (None, "available")
    ]
    failed_today = sum(1 for check, _t, _c in todays_website_checks if check.new_status == "unknown")

    def _is_due(item: dict) -> bool:
        """Due = eligible AND next_check_at has passed. Never checked yet
        counts as due: a website that just became Not Available should be
        picked up on the next cycle, not held back by a schedule it never
        had."""

        return not item["next_check_at"] or item["next_check_at"] <= now.isoformat()

    for item in items:
        item["is_due"] = _is_due(item)

    summary = {
        # "Eligible for re-verification" per the stated rule (Pending or
        # Not Available website Work Items) -- exactly the same WHERE
        # clause that produced `items` above, NOT "has an actual
        # IndicatorReverification row with recheck_enabled=True". A Work
        # Item can be eligible (Pending, say) without ever having been
        # enrolled yet -- it still belongs in this count, which is why
        # `len(items)` and not a recheck_enabled-filtered sum is used
        # here. This was the actual source of the reported undercount
        # (156 shown vs the true ~301 eligible Pending+Not Available
        # websites): the old summary silently excluded every eligible
        # Work Item that had no monitoring row yet, while the table
        # itself (`items`) already correctly included them.
        # Every eligible Work Item: website + Not Available.
        "total_monitored": len(items),
        "not_available": len(items),
        # Due now. Deliberately NOT gated on recheck_enabled: eligibility
        # is decided by the Work Item's status, not by whether a monitoring
        # row happens to exist, so a newly Not Available website shows as
        # due immediately instead of silently sitting outside the count.
        "due_for_checking": sum(1 for i in items if i["is_due"]),
        "not_due": sum(1 for i in items if not i["is_due"]),
        # These four are mutually exclusive and MUST sum to total_monitored
        # -- current_status is always exactly one of these four values
        # (see _serialize_row). Reported directly as confusing before:
        # only "still_unavailable" was ever shown, so "total minus still
        # unavailable" looked like it must mean "available", when it's
        # actually a mix of genuinely available, inconclusive ("unknown"),
        # and never-checked-at-all Work Items -- now every one of those is
        # its own visible number instead of an implied leftover.
        "available": sum(1 for i in items if i["current_status"] == "available"),
        "still_unavailable": sum(1 for i in items if i["current_status"] == "not_available"),
        "unknown": sum(1 for i in items if i["current_status"] == "unknown"),
        "never_checked": sum(1 for i in items if i["current_status"] is None),
        "recovered_today": len(recovered_rows),
        "failed_checks": failed_today,
        # Global (not per-item) values, purely for the Dashboard's own
        # Re-Resolution panel -- "the actual latest completed
        # verification", never the page-load time, and computed the same
        # way /reverification/history-export's summary already does.
        "last_checked_at": max(
            (i["last_checked_at"] for i in items if i["last_checked_at"]), default=None,
        ),
        "next_check_at": min(
            (i["next_check_at"] for i in items if i["recheck_enabled"] and i["next_check_at"]), default=None,
        ),
    }
    return success({"items": items, "summary": summary, "recovered_today_details": recovered_rows})


@router.get("/reverification/{target_id}/history")
def get_reverification_history(
    target_id: UUID, session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    rows = session.scalars(
        select(ReverificationCheck).where(ReverificationCheck.target_id == target_id).order_by(ReverificationCheck.checked_at.desc())
    ).all()
    return success({
        "history": [
            {
                "checked_at": r.checked_at.isoformat() if r.checked_at else None,
                "checker_type": r.checker_type,
                "previous_status": r.previous_status,
                "new_status": r.new_status,
                "raw_verdict": r.raw_verdict,
                "verdict_detail": r.verdict_detail,
                "http_status": r.http_status,
                "final_url": r.final_url,
                "check_interval_minutes": r.check_interval_minutes,
                "triggered_by": r.triggered_by,
            }
            for r in rows
        ]
    })


@router.get("/reverification/history-export", dependencies=[Depends(require_admin)])
def export_reverification_history(
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """The complete, never-deleted verification audit trail -- every row
    ever inserted into reverification_checks, joined with the Complaint
    and Work Item it belongs to, plus a computed per-target attempt
    number, for building a structured Excel export in the frontend (same
    client-side xlsx generation pattern the existing Export page already
    uses -- not a second export implementation). `current status` (on
    IndicatorReverification) is intentionally NOT what this returns: this
    is the append-only history table, kept strictly separate from current
    state, exactly as the data model already enforces."""

    from app.models.complaint import Complaint

    attempt_number = (
        func.row_number()
        .over(partition_by=ReverificationCheck.target_id, order_by=ReverificationCheck.checked_at.asc())
        .label("attempt_number")
    )
    rows = session.execute(
        select(
            ReverificationCheck, InvestigationTarget.target_name, InvestigationTarget.target_url,
            Complaint.complaint_number, attempt_number,
        )
        .join(InvestigationTarget, InvestigationTarget.id == ReverificationCheck.target_id)
        .join(Complaint, Complaint.id == InvestigationTarget.complaint_id)
        .where(ReverificationCheck.checker_type == "website")
        .order_by(ReverificationCheck.target_id, ReverificationCheck.checked_at.asc())
    ).all()

    history = [
        {
            "target_id": str(check.target_id),
            "complaint_number": complaint_number,
            "target_name": target_name,
            "target_url": target_url,
            "checked_at": check.checked_at.isoformat() if check.checked_at else None,
            "previous_status": check.previous_status,
            "new_status": check.new_status,
            "raw_verdict": check.raw_verdict,
            "http_status": check.http_status,
            "final_url": check.final_url,
            "verdict_detail": check.verdict_detail,
            "check_interval_minutes": check.check_interval_minutes,
            "triggered_by": check.triggered_by,
            "attempt_number": attempt_num,
        }
        for check, target_name, target_url, complaint_number, attempt_num in rows
    ]

    now = dt_module.datetime.now(dt_module.timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    from app.modules.reverification.engine import get_eligible_website_target_ids

    total_unique_websites = len(get_eligible_website_target_ids(session))
    total_attempts = len(history)

    indicator_rows = session.execute(
        select(IndicatorReverification, InvestigationTarget.platform)
        .join(InvestigationTarget, InvestigationTarget.id == IndicatorReverification.target_id)
        .where(InvestigationTarget.platform == "website")
    ).all()
    available_now = sum(1 for i, _p in indicator_rows if i.current_health_status == "available")
    still_unavailable_now = sum(1 for i, _p in indicator_rows if i.current_health_status == "not_available")

    recovered_all_time = sum(
        1 for h in history if h["new_status"] == "available" and h["previous_status"] not in (None, "available")
    )
    failed_all_time = sum(1 for h in history if h["new_status"] == "unknown")

    todays_history = [h for h in history if h["checked_at"] and h["checked_at"] >= today_start.isoformat()]
    todays_target_ids = {
        check.target_id for check, _tn, _tu, _cn, _an in rows
        if check.checked_at and check.checked_at >= today_start
    }
    websites_checked_today = len(todays_target_ids)
    websites_recovered_today = sum(
        1 for h in todays_history if h["new_status"] == "available" and h["previous_status"] not in (None, "available")
    )

    # "Changed status" -- among websites with 2+ recorded checks, whether
    # their MOST RECENT check's new_status differs from the one right
    # before it (i.e. did the last check actually change anything).
    # `rows` is ordered oldest -> newest per target (see the query above),
    # so the last assignment into this dict for each target_id is always
    # that target's most recent check.
    latest_by_target: dict = {}
    for check, _tn, _tu, _cn, _an in rows:
        latest_by_target[check.target_id] = check
    changed_status_count = sum(
        1 for check in latest_by_target.values()
        if check.previous_status is not None and check.previous_status != check.new_status
    )

    earliest_recorded_check = min((h["checked_at"] for h in history if h["checked_at"]), default=None)
    last_checked_at = max((h["checked_at"] for h in history if h["checked_at"]), default=None)
    next_check_candidates = session.scalars(
        select(IndicatorReverification.next_check_at).where(
            IndicatorReverification.recheck_enabled.is_(True), IndicatorReverification.next_check_at.is_not(None),
        )
    ).all()
    next_check_at = min(next_check_candidates) if next_check_candidates else None

    from app.modules.reverification.engine import get_default_interval_minutes

    summary = {
        "total_unique_websites": total_unique_websites,
        "total_verification_attempts": total_attempts,
        "available": available_now,
        "not_available": still_unavailable_now,
        "recovered": recovered_all_time,
        "still_unavailable": still_unavailable_now,
        "failed_checks": failed_all_time,
        "websites_checked_today": websites_checked_today,
        "websites_recovered_today": websites_recovered_today,
        "websites_changed_status": changed_status_count,
        # No date filter is ever applied above -- `history` is genuinely
        # every check ever recorded, going back to the very first one, and
        # will only ever grow. These two timestamps are here specifically
        # so that's independently verifiable in the exported file itself,
        # rather than something the person opening it has to just trust:
        # the actual span of real data is whatever's between them, which
        # is naturally short if the system has only been running a few
        # hours -- not a sign the export is cutting anything off.
        "earliest_recorded_check": earliest_recorded_check,
        "last_checked_at": last_checked_at,
        "next_check_at": next_check_at.isoformat() if next_check_at else None,
        "current_checking_interval_minutes": get_default_interval_minutes(session),
    }

    return success({"history": history, "summary": summary})


@router.post("/reverification/{target_id}/recheck", dependencies=[Depends(require_admin)])
def manual_recheck(
    target_id: UUID, session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    from app.modules.reverification.engine import run_one_check

    result = run_one_check(session, target_id, triggered_by="manual", triggered_by_user_id=UUID(current_user.id))
    return success(result)


@router.post("/reverification/{target_id}/disable", dependencies=[Depends(require_admin)])
def disable_monitoring(
    target_id: UUID, session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    from app.modules.reverification.engine import disable_reverification

    found = disable_reverification(session, target_id)
    session.commit()
    return success({"disabled": found})


@router.post("/reverification/{target_id}/enable", dependencies=[Depends(require_admin)])
def enable_monitoring(
    target_id: UUID, interval_minutes: int | None = None, session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    from app.modules.reverification.engine import enable_reverification

    record = enable_reverification(session, target_id, interval_minutes=interval_minutes)
    session.commit()
    return success({"enabled": True, "check_interval_minutes": record.check_interval_minutes})


@router.put("/reverification/{target_id}/interval", dependencies=[Depends(require_admin)])
def set_check_interval(
    target_id: UUID, interval_minutes: int, session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    if interval_minutes < 1:
        return success({"updated": False, "error": "Interval must be at least 1 minute"})

    record = session.scalar(select(IndicatorReverification).where(IndicatorReverification.target_id == target_id))
    if record is None:
        return success({"updated": False, "error": "This Work Item is not under re-verification"})

    record.check_interval_minutes = interval_minutes
    session.commit()
    return success({"updated": True, "check_interval_minutes": record.check_interval_minutes})


# --------------------------------------------------------------------- #
# Global settings -- the Admin-configurable default check interval
# --------------------------------------------------------------------- #

_ALLOWED_INTERVAL_MINUTES = (30, 60, 180, 360, 720, 1440)  # 30m/1h/3h/6h/12h/24h


@router.get("/reverification/settings")
def get_reverification_settings(
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    from app.modules.reverification.engine import get_default_interval_minutes

    return success({
        "default_interval_minutes": get_default_interval_minutes(session),
        "allowed_interval_minutes": list(_ALLOWED_INTERVAL_MINUTES),
    })


@router.put("/reverification/settings", dependencies=[Depends(require_admin)])
def update_reverification_settings(
    payload: "ReverificationSettingsUpdate",
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Updates the global default AND moves every currently-monitored
    indicator onto the new cadence immediately (engine.apply_global_interval)
    -- "the selected interval must control the Next Check calculation and
    scheduled verification" applies to indicators already under
    monitoring, not only ones enrolled after this change. Manual "Start
    Re-verification" / "Check Now" remain completely independent of this
    value -- they never check `next_check_at` at all."""

    from app.models.reverification import ReverificationSettings
    from app.modules.reverification.engine import apply_global_interval

    if payload.default_interval_minutes not in _ALLOWED_INTERVAL_MINUTES:
        return success({
            "updated": False,
            "error": f"Interval must be one of: {', '.join(str(m) for m in _ALLOWED_INTERVAL_MINUTES)} minutes.",
        })

    settings = session.get(ReverificationSettings, 1)
    if settings is None:
        settings = ReverificationSettings(id=1, default_interval_minutes=payload.default_interval_minutes)
        session.add(settings)
    else:
        settings.default_interval_minutes = payload.default_interval_minutes
    settings.updated_by_user_id = UUID(current_user.id)
    session.flush()

    updated_count = apply_global_interval(session, payload.default_interval_minutes)
    session.commit()
    return success({
        "updated": True, "default_interval_minutes": settings.default_interval_minutes,
        "indicators_rescheduled": updated_count,
    })


@router.post("/reverification/start", dependencies=[Depends(require_admin)])
def start_reverification_now(
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Non-blocking: creates a job row and returns immediately: the actual
    scan (engine.run_due_checks(force=True) -- the SAME check-and-record
    logic the scheduled run_reverification.py cron job uses, just without
    its next_check_at eligibility filter, never a second verification
    implementation) runs afterward via BackgroundTasks, exactly the same
    pattern already used and proven for Daily Reports'
    download-all/ingest-all. Job state lives in the reverification_jobs
    table, never module-level Python memory, so it survives across
    requests/restarts/worker processes and can be polled from any page.

    Deliberately always runnable regardless of the 3-hour interval -- that
    interval only paces the unattended scheduled job; an admin manually
    clicking Start must never be told to wait for it. The only thing that
    blocks a new manual run is a job already "running" (checked above)."""

    from app.models.reverification_job import ReverificationJob
    from app.modules.reverification.engine import get_eligible_website_target_ids

    existing_running = session.scalar(
        select(ReverificationJob).where(ReverificationJob.status == "running").order_by(ReverificationJob.started_at.desc())
    )
    if existing_running is not None:
        return success(_serialize_job(existing_running), message="Verification already in progress.")

    monitored_website_count = session.scalar(
        select(func.count()).select_from(IndicatorReverification)
        .join(InvestigationTarget, InvestigationTarget.id == IndicatorReverification.target_id)
        .where(IndicatorReverification.recheck_enabled.is_(True), InvestigationTarget.platform == "website")
    )
    # The exact same eligibility rule the Re-verification page's own
    # "Total Under Re-verification" count and table use (get_eligible_
    # website_target_ids), NOT "has an existing enrollment row with
    # recheck_enabled=True" -- that narrower definition was the actual
    # cause of a real reported bug: the job claimed to check 157 targets
    # (only the already-enrolled ones) while the page showed 311 eligible
    # (Pending or Not Available) websites. run_due_checks(force=True)
    # below now processes this exact same full set, auto-enrolling any
    # that were never checked before -- so this count and what actually
    # gets checked can never drift apart again.
    eligible_target_ids = get_eligible_website_target_ids(session)
    eligible_count = len(eligible_target_ids)

    job = ReverificationJob(
        status="running", started_by_user_id=UUID(current_user.id),
        monitored_count=monitored_website_count, eligible_count=eligible_count,
    )
    session.add(job)
    session.commit()
    session.refresh(job)

    # The exact same job-runner the background scheduler calls for its own
    # automatic runs (app.modules.reverification.engine.run_tracked_job) --
    # not a second implementation of this progress-tracking loop.
    from app.modules.reverification.engine import run_tracked_job

    background_tasks.add_task(run_tracked_job, job.id, force=True, total_targets=eligible_count)

    return success(_serialize_job(job), message=f"{eligible_count} website(s) queued for re-verification.")


@router.get("/reverification/job-status")
def get_reverification_job_status(session: Session = Depends(get_database_session)):
    """Poll this from anywhere in the app to detect an in-progress or
    just-completed scan, regardless of which page started it or whether
    the user has navigated away since."""

    from app.models.reverification_job import ReverificationJob

    job = session.scalar(select(ReverificationJob).order_by(ReverificationJob.started_at.desc()))
    if job is None:
        return success(None)
    return success(_serialize_job(job))


@router.get("/reverification/{target_id}/checks")
def recent_checks_for_target(
    target_id: UUID, limit: int = 10,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """The most recent checks for ONE website, newest first.

    Reads the existing ReverificationCheck history that every check has
    always written -- this only exposes it per-target; nothing new is
    recorded and no existing row is altered. Capped so a target checked
    every 30 minutes for months can't return thousands of rows to a page
    that only shows a handful.
    """

    from app.models.reverification import ReverificationCheck

    capped = max(1, min(limit, 100))
    rows = session.scalars(
        select(ReverificationCheck)
        .where(ReverificationCheck.target_id == target_id)
        .order_by(ReverificationCheck.checked_at.desc())
        .limit(capped)
    ).all()

    return success([
        {
            "id": str(check.id),
            "checked_at": check.checked_at.isoformat() if check.checked_at else None,
            "previous_status": check.previous_status,
            "new_status": check.new_status,
            "raw_verdict": check.raw_verdict,
            "verdict_detail": check.verdict_detail,
            "http_status": check.http_status,
            "triggered_by": check.triggered_by,
        }
        for check in rows
    ])


def _serialize_job(job) -> dict:
    return {
        "id": str(job.id),
        "status": job.status,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "monitored_count": job.monitored_count,
        "eligible_count": job.eligible_count,
        "checked_count": job.checked_count,
        "recovered_count": job.recovered_count,
        "error_count": job.error_count,
        "error_message": job.error_message,
        "total_targets": job.total_targets,
        "processed_targets": job.processed_targets,
        "current_target_name": job.current_target_name,
        "available_count": job.available_count,
        "not_available_count": job.not_available_count,
        "failed_count": job.failed_count,
    }
