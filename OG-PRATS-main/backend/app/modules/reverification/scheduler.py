"""In-process periodic scheduler for automatic Re-Resolution checks.

Runs only for as long as this app process is alive -- started from
main.py's lifespan on startup, cancelled on shutdown. By design there is
no separate always-on process: if the backend isn't running, no automatic
checks happen either, and they resume the moment it's started again.

Every automatic run is tracked through the EXACT SAME reverification_jobs
row and engine.run_tracked_job the manual "Start Re-Resolution" button
uses -- never a second, separate job-tracking or checking implementation.
This is what makes an automatic run show up identically to a manual one
in the Re-Resolution page's live progress, the Dashboard, and the
cross-page completion banner (AppShell) -- they all just read
reverification_jobs, with no idea which one started it.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging

from sqlalchemy import select

from app.core.config import get_settings
from app.database.session import create_session_factory

logger = logging.getLogger(__name__)

_task: asyncio.Task | None = None

# No real scan of a few hundred websites takes anywhere near this long,
# so a job still "running" past it is stuck, not busy.
_STUCK_JOB_TIMEOUT = dt.timedelta(hours=2)


def _run_due_checks_as_tracked_job() -> None:
    """One poll cycle's worth of work, run off the event loop (see
    asyncio.to_thread below): if nothing is due, do nothing at all -- a
    ReverificationJob row is only ever created when there's real work,
    so idle polling (most cycles, since real checks are only due every
    N hours) never spams the job history or the completion banner with
    empty "0 checked" runs. If a job (manual or automatic) is already
    running, this cycle is skipped entirely rather than queueing a
    second one -- the same "only one job at a time" rule the manual
    Start button already enforces, extended to cover automatic runs too.
    """

    from app.models.reverification_job import ReverificationJob
    from app.modules.reverification.engine import (
        MAX_AUTOMATIC_CHECKS_PER_CYCLE,
        get_due_website_target_ids,
        run_tracked_job,
    )

    session = create_session_factory()()
    try:
        existing_running = session.scalar(
            select(ReverificationJob).where(ReverificationJob.status == "running")
        )
        if existing_running is not None:
            # A job row stuck at "running" would otherwise block EVERY
            # future cycle indefinitely -- and until now that was only
            # ever cleared at startup, so a scan that died without
            # finalizing (process killed mid-run, an unhandled failure
            # inside the thread) silently stopped all automatic
            # re-resolution for as long as the app stayed up. A job that
            # has been "running" for far longer than any real scan could
            # take cannot actually still be running, so it's marked
            # interrupted here and this cycle proceeds.
            started = existing_running.started_at
            if started is not None:
                if started.tzinfo is None:
                    started = started.replace(tzinfo=dt.timezone.utc)
                stuck_for = dt.datetime.now(dt.timezone.utc) - started
                if stuck_for > _STUCK_JOB_TIMEOUT:
                    logger.warning(
                        "reverification_stuck_job_cleared job_id=%s running_for=%s",
                        existing_running.id, stuck_for,
                    )
                    existing_running.status = "interrupted"
                    existing_running.error_message = (
                        f"Marked interrupted automatically after {stuck_for} without completing."
                    )
                    existing_running.completed_at = dt.datetime.now(dt.timezone.utc)
                    session.commit()
                else:
                    return  # genuinely still running -- leave it alone
            else:
                return

        # Capped, and capped HERE as well as inside run_due_checks so the
        # job row's eligible_count matches what the cycle will actually
        # check rather than the size of the whole backlog.
        due_target_ids = get_due_website_target_ids(
            session, limit=MAX_AUTOMATIC_CHECKS_PER_CYCLE
        )
        if not due_target_ids:
            return

        job = ReverificationJob(
            status="running", started_by_user_id=None,  # None marks this as an automatic/scheduled run, not a person
            eligible_count=len(due_target_ids),
        )
        session.add(job)
        session.commit()
        job_id = job.id
    finally:
        session.close()

    logger.info("reverification_auto_run_started job_id=%s targets=%s", job_id, len(due_target_ids))
    run_tracked_job(job_id, force=False, total_targets=len(due_target_ids))


async def _poll_loop() -> None:
    settings = get_settings()
    poll_seconds = settings.reverification_poll_seconds

    while True:
        try:
            await asyncio.sleep(poll_seconds)
            # Off the event loop -- checking due websites is real,
            # potentially slow network I/O plus blocking DB calls, and
            # must never stall request handling while it runs. This also
            # means a long-running batch naturally blocks this loop's own
            # next iteration until it finishes -- a second overlapping
            # automatic run from this same loop can't happen even before
            # the DB-level "already running" guard is checked.
            await asyncio.to_thread(_run_due_checks_as_tracked_job)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 -- one bad poll cycle must never kill the loop for good
            logger.exception("reverification_auto_run_failed")


def start() -> None:
    """Called once from main.py's startup. Idempotent -- calling it again
    while a loop is already running (e.g. a dev-server reload) never
    starts a second, duplicate loop.

    Also handles restart-safety here, once, before the loop begins: any
    ReverificationJob still marked "running" cannot actually still be
    running (this process just started), so it's a leftover from a
    previous run that was killed mid-scan -- see
    engine.interrupt_stale_running_jobs for why this matters."""

    global _task
    if _task is not None and not _task.done():
        return

    from app.modules.reverification.engine import interrupt_stale_running_jobs

    session = create_session_factory()()
    try:
        fixed = interrupt_stale_running_jobs(session)
        if fixed:
            logger.warning("reverification_stale_jobs_interrupted count=%s", fixed)
    finally:
        session.close()

    _task = asyncio.create_task(_poll_loop())


def stop() -> None:
    """Called once from main.py's shutdown."""

    global _task
    if _task is not None:
        _task.cancel()
        _task = None
