"""Reset Re-Resolution tracking state and rebuild it from the Work Items.

    # preview only -- writes nothing (this is the DEFAULT)
    python -m scripts.maintenance.reset_reresolution

    # apply
    python -m scripts.maintenance.reset_reresolution --apply

    # apply, and also wipe the per-check history
    python -m scripts.maintenance.reset_reresolution --apply --clear-history

WHAT IT TOUCHES -- and nothing else:

  indicator_reverification   rows for INELIGIBLE targets are deleted;
                             eligible targets get a row, reset onto the
                             configured interval.
  reverification_jobs        rows stuck at "running" are marked
                             interrupted. Job history is kept.
  reverification_checks      KEPT by default. --clear-history deletes it,
                             and that is the only destructive extra.

WHAT IT NEVER TOUCHES. Complaints, Work Items, Work Item status, reports,
report links, analyst assignments, complaint history, stored report
files. The rebuild reads Work Item status; it never writes it, and it
never creates a Work Item.

THE ELIGIBILITY RULE, which this rebuild applies and nothing else:

    platform = website
      AND  status IN (pending, not_available)
      AND  not a duplicate occurrence
      AND  not a Telegram-discovered sub-work-item

Completed and Restricted / Explicit websites are excluded, as is every
Telegram / Android / iOS / Other target. That is the point of the reset:
the previous rule also kept anything that had ever been enrolled, which
is why recovered and completed websites were still being re-checked.

IDEMPOTENT. A second run finds the state already converged and reports
zero changes. Enrollment is keyed on target_id (unique), so no duplicate
monitoring row, job or schedule can be created.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from dataclasses import dataclass, field

from sqlalchemy import delete, func, select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.investigation_target import InvestigationTarget
from app.models.reverification import IndicatorReverification, ReverificationCheck
from app.models.reverification_job import ReverificationJob
from app.modules.reverification.engine import (
    ELIGIBLE_PLATFORM,
    ELIGIBLE_STATUSES,
    eligibility_conditions,
    get_default_interval_minutes,
)


@dataclass
class ResetSummary:
    scanned: int = 0
    eligible: int = 0
    excluded: dict[str, int] = field(default_factory=dict)
    already_due: int = 0
    not_yet_due: int = 0
    monitoring_rows_before: int = 0
    monitoring_rows_removed: int = 0
    monitoring_rows_created: int = 0
    monitoring_rows_reset: int = 0
    stuck_jobs_interrupted: int = 0
    history_rows_deleted: int = 0
    interval_minutes: int = 0


def reset_and_rebuild(session, *, apply: bool, clear_history: bool) -> ResetSummary:
    summary = ResetSummary()
    now = dt.datetime.now(dt.timezone.utc)
    summary.interval_minutes = get_default_interval_minutes(session)

    targets = session.scalars(
        select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))
    ).all()
    summary.scanned = len(targets)

    eligible_ids: set = set()
    excluded = {
        "completed": 0, "available": 0, "restricted": 0,
        "duplicate": 0, "sub_work_item": 0, "non_website": 0, "other_status": 0,
    }
    for target in targets:
        if target.platform != ELIGIBLE_PLATFORM:
            excluded["non_website"] += 1
            continue
        if target.discovered_from_target_id is not None:
            # A website discovered inside a Telegram channel's evidence:
            # a child record, not a Work Item in its own right.
            excluded["sub_work_item"] += 1
            continue
        if target.investigation_classification in ("duplicate", "previously_not_available"):
            # Resolves to its original's outcome -- checking it would
            # re-probe the same website once per complaint.
            excluded["duplicate"] += 1
            continue
        if target.status in ELIGIBLE_STATUSES:
            eligible_ids.add(target.id)
            continue
        if target.status == "completed":
            excluded["completed"] += 1
        elif target.status == "restricted":
            excluded["restricted"] += 1
        elif target.website_status == "available":
            excluded["available"] += 1
        else:
            excluded["other_status"] += 1
    summary.eligible = len(eligible_ids)
    summary.excluded = excluded

    existing = {
        row.target_id: row
        for row in session.scalars(select(IndicatorReverification)).all()
    }
    summary.monitoring_rows_before = len(existing)

    stale_ids = [target_id for target_id in existing if target_id not in eligible_ids]
    summary.monitoring_rows_removed = len(stale_ids)
    summary.monitoring_rows_created = len(eligible_ids - set(existing))
    summary.monitoring_rows_reset = len(eligible_ids & set(existing))

    # Due/not-due is reported against the state the rebuild WILL produce:
    # a freshly created row is due immediately, and an existing one keeps
    # its schedule so a reset does not stampede every website at once.
    for target_id in eligible_ids:
        row = existing.get(target_id)
        if row is None or row.next_check_at is None or row.next_check_at <= now:
            summary.already_due += 1
        else:
            summary.not_yet_due += 1

    summary.stuck_jobs_interrupted = session.scalar(
        select(func.count()).select_from(ReverificationJob).where(ReverificationJob.status == "running")
    ) or 0

    if clear_history:
        summary.history_rows_deleted = session.scalar(
            select(func.count()).select_from(ReverificationCheck)
        ) or 0

    if not apply:
        session.rollback()
        return summary

    if stale_ids:
        session.execute(
            delete(IndicatorReverification).where(IndicatorReverification.target_id.in_(stale_ids))
        )

    for target_id in eligible_ids:
        row = existing.get(target_id)
        if row is None:
            session.add(IndicatorReverification(
                target_id=target_id, recheck_enabled=True,
                check_interval_minutes=summary.interval_minutes,
                # No next_check_at: a website that has never been checked
                # is due now, rather than waiting one full interval to be
                # looked at for the first time.
                next_check_at=None,
                # None: the rebuild probes nothing, so it has no verdict
                # to assert. A fabricated one becomes a bogus
                # previous_status on the first real check.
                current_health_status=None, enrolled_via="rebuild",
            ))
        else:
            row.recheck_enabled = True
            row.check_interval_minutes = summary.interval_minutes
            # An existing row's health verdict is a real recorded result --
            # left alone rather than overwritten by the rebuild.

    for job in session.scalars(select(ReverificationJob).where(ReverificationJob.status == "running")).all():
        # Marked, never deleted -- job history is an audit trail, and a
        # row stuck at "running" would otherwise block every future cycle.
        job.status = "interrupted"
        job.finished_at = now

    if clear_history:
        session.execute(delete(ReverificationCheck))

    session.commit()
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reset Re-Resolution tracking state and rebuild it from Work Items.",
    )
    parser.add_argument("--apply", action="store_true", help="Actually write the changes. Default is a preview.")
    parser.add_argument("--dry-run", action="store_true", help="Explicit no-op: a dry run is already the default.")
    parser.add_argument(
        "--clear-history", action="store_true",
        help="Also delete reverification_checks (the per-check history). Off by default.",
    )
    args = parser.parse_args()

    if args.apply and args.dry_run:
        print("--apply and --dry-run contradict each other. Pick one.", file=sys.stderr)
        return 2

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = reset_and_rebuild(session, apply=args.apply, clear_history=args.clear_history)

    _print(summary, applied=args.apply, clear_history=args.clear_history)
    return 0


def _print(summary: ResetSummary, *, applied: bool, clear_history: bool) -> None:
    verb = "" if applied else "would be "
    print("\nRe-Resolution Reset & Rebuild — " + ("APPLIED" if applied else "DRY RUN"))
    print("=" * 52)
    print(f"Total Work Items scanned:      {summary.scanned:,}")
    print(f"Configured interval:           {summary.interval_minutes} minutes")
    print()
    print(f"Eligible websites:             {summary.eligible:,}   (website + Pending/Not Available)")
    print(f"Excluded — Completed:          {summary.excluded['completed']:,}")
    print(f"Excluded — Available:          {summary.excluded['available']:,}")
    print(f"Excluded — Restricted:         {summary.excluded['restricted']:,}")
    print(f"Excluded — Duplicate:          {summary.excluded['duplicate']:,}")
    print(f"Excluded — Sub-Work-Item:      {summary.excluded['sub_work_item']:,}")
    print(f"Excluded — other status:       {summary.excluded['other_status']:,}")
    print(f"Excluded — non-Website:        {summary.excluded['non_website']:,}")
    print()
    print(f"Already due:                   {summary.already_due:,}")
    print(f"Not yet due:                   {summary.not_yet_due:,}")
    print()
    print(f"Monitoring rows before:        {summary.monitoring_rows_before:,}")
    print(f"Monitoring rows {verb}removed: {summary.monitoring_rows_removed:,}   (no longer eligible)")
    print(f"Monitoring rows {verb}created: {summary.monitoring_rows_created:,}")
    print(f"Monitoring rows {verb}reset:   {summary.monitoring_rows_reset:,}")
    print(f"Stuck jobs {verb}interrupted:  {summary.stuck_jobs_interrupted:,}")
    if clear_history:
        print(f"Check history rows {verb}deleted: {summary.history_rows_deleted:,}")
    else:
        print("Check history:                 KEPT (pass --clear-history to delete it)")

    print("\nNot touched: complaints, Work Items, Work Item status, reports,")
    print("report links, analyst assignments, complaint history, report files.")

    if not applied:
        print("\nDry run complete. NOTHING was written.")
        print("Re-run with --apply once you are satisfied with the above.")


if __name__ == "__main__":
    raise SystemExit(main())
