"""Daily Reports "Download All" and "Ingest All" -- across ALL dates.

GLOBAL, not per-date. The previous buttons were scoped to the date being
viewed, and Download All called download_and_ingest_batch, which
downloaded AND ingested in one pass -- so a report only ever looked
"downloaded" once it had also been ingested. These two operations are now
separate, and each runs over every date.

NO SECOND DOWNLOAD OR INGEST IMPLEMENTATION. Each report goes through the
exact single-report functions the per-report buttons use:
    download  -> daily_report_service.download_report_only   (never ingests)
    ingest    -> daily_report_service.ingest_report          (never downloads)
Those set the report's real status; this module only chooses WHICH
reports, records progress, and judges success by re-reading the status
they wrote -- never by trusting a return value or a timer.

WHAT EACH OPERATION PICKS (disjoint by construction, so running both at
once can never touch the same report twice):
    Download All  no file yet, status submitted or failed. A failed
                  download stays retryable, so it is picked up again.
    Ingest All    file present, status downloaded or ingestion_failed.
Reports mid-flight (downloading / ingesting) or awaiting a human
(needs_manual_review) are never picked -- that is not "pending".
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.daily_report_bulk_job import (
    JOB_COMPLETED,
    JOB_RUNNING,
    OPERATION_DOWNLOAD,
    OPERATION_INGEST,
    DailyReportBulkJob,
)
from app.models.report_link import ReportLink
from app.modules.complaints.daily_report_service import (
    DOWNLOAD_STATUS_DOWNLOADED,
    DOWNLOAD_STATUS_FAILED,
    DOWNLOAD_STATUS_INGESTED,
    DOWNLOAD_STATUS_INGESTING,
    DOWNLOAD_STATUS_INGESTION_FAILED,
    DOWNLOAD_STATUS_NEEDS_MANUAL_REVIEW,
    DOWNLOAD_STATUS_SUBMITTED,
)

logger = logging.getLogger(__name__)

_DOWNLOADABLE = (DOWNLOAD_STATUS_SUBMITTED, DOWNLOAD_STATUS_FAILED)
_INGESTABLE = (DOWNLOAD_STATUS_DOWNLOADED, DOWNLOAD_STATUS_INGESTION_FAILED)

#: A running job that has not advanced for this long is treated as dead
#: (the server restarted mid-run), so a new run is allowed to start.
_STALE_AFTER = dt.timedelta(minutes=15)


# --------------------------------------------------------------------- #
# Selection
# --------------------------------------------------------------------- #

def pending_download_ids(session: Session) -> list[UUID]:
    """Every report, on any date, still to be downloaded."""

    return list(session.scalars(
        select(ReportLink.id).where(
            ReportLink.local_file_path.is_(None),
            ReportLink.download_status.in_(_DOWNLOADABLE),
        ).order_by(ReportLink.submission_date, ReportLink.created_at)
    ).all())


def pending_ingestion_ids(session: Session) -> list[UUID]:
    """Every report, on any date, downloaded but not yet ingested."""

    return list(session.scalars(
        select(ReportLink.id).where(
            ReportLink.local_file_path.is_not(None),
            ReportLink.download_status.in_(_INGESTABLE),
        ).order_by(ReportLink.submission_date, ReportLink.created_at)
    ).all())


def global_counts(session: Session) -> dict[str, int]:
    """The whole repository's state, across every date, in one query.

    `downloaded` means "the file is on disk" -- so it INCLUDES reports that
    have since been ingested. Download state and ingestion state are two
    different questions, and a report that was ingested was downloaded.
    """

    row = session.execute(
        select(
            func.count().label("total"),
            func.count().filter(ReportLink.local_file_path.is_not(None)).label("downloaded"),
            func.count().filter(
                ReportLink.local_file_path.is_(None),
                ReportLink.download_status == DOWNLOAD_STATUS_SUBMITTED,
            ).label("pending_download"),
            func.count().filter(ReportLink.download_status == DOWNLOAD_STATUS_FAILED).label("download_failed"),
            func.count().filter(
                ReportLink.local_file_path.is_not(None),
                ReportLink.download_status == DOWNLOAD_STATUS_DOWNLOADED,
            ).label("pending_ingestion"),
            func.count().filter(ReportLink.download_status == DOWNLOAD_STATUS_INGESTED).label("ingested"),
            func.count().filter(
                ReportLink.download_status == DOWNLOAD_STATUS_INGESTION_FAILED
            ).label("ingestion_failed"),
            func.count().filter(
                ReportLink.download_status == DOWNLOAD_STATUS_NEEDS_MANUAL_REVIEW
            ).label("needs_manual_review"),
        ).select_from(ReportLink)
    ).one()
    return dict(row._mapping)


# --------------------------------------------------------------------- #
# Jobs
# --------------------------------------------------------------------- #

def active_job(session: Session, operation: str) -> DailyReportBulkJob | None:
    """The run in progress for this operation, if one is genuinely alive."""

    job = session.scalar(
        select(DailyReportBulkJob)
        .where(DailyReportBulkJob.operation == operation, DailyReportBulkJob.status == JOB_RUNNING)
        .order_by(DailyReportBulkJob.started_at.desc())
    )
    if job is None:
        return None
    if dt.datetime.now(dt.timezone.utc) - job.updated_at > _STALE_AFTER:
        # Abandoned -- the server stopped mid-run. Close it so a new run
        # can start, instead of leaving the button stuck forever.
        job.status = JOB_COMPLETED
        job.finished_at = dt.datetime.now(dt.timezone.utc)
        session.flush()
        return None
    return job


def start_job(session: Session, operation: str, *, actor_user_id: UUID | None = None) -> tuple[DailyReportBulkJob, bool]:
    """Start a run -- or return the one already running.

    Clicking twice never starts two runs over the same reports: the second
    click gets the live run back (created=False) and simply watches it.
    """

    if operation not in (OPERATION_DOWNLOAD, OPERATION_INGEST):
        raise ValueError(f"Unknown bulk operation {operation!r}.")

    existing = active_job(session, operation)
    if existing is not None:
        return existing, False

    ids = pending_download_ids(session) if operation == OPERATION_DOWNLOAD else pending_ingestion_ids(session)
    counts = global_counts(session)
    previously = counts["downloaded"] if operation == OPERATION_DOWNLOAD else counts["ingested"]

    from app.models.user import User

    actor = session.get(User, actor_user_id) if actor_user_id else None
    job = DailyReportBulkJob(
        operation=operation, report_link_ids=ids, total=len(ids),
        previously_done=previously, started_by_user_id=actor.id if actor else None,
        status=JOB_RUNNING if ids else JOB_COMPLETED,
        finished_at=None if ids else dt.datetime.now(dt.timezone.utc),
    )
    session.add(job)
    session.flush()
    return job, True


def run_job(job_id: UUID) -> None:
    """Work through a run, one report at a time, on its own session.

    Each report is committed as it finishes, so its real status is visible
    to the page immediately -- a downloaded report shows as downloaded the
    moment its download commits, not when the whole run ends.
    """

    from app.database.session import create_session_factory
    from app.modules.complaints import daily_report_service as reports

    with create_session_factory()() as session:
        job = session.get(DailyReportBulkJob, job_id)
        if job is None or job.status != JOB_RUNNING:
            return

        for link_id in list(job.report_link_ids):
            link = session.get(ReportLink, link_id)
            job.current_label = _label(link)
            session.commit()

            succeeded = False
            # Each report in its OWN savepoint: if it raises, exactly that
            # report's partial writes are undone -- never the run's
            # progress, and never another report's committed result.
            savepoint = session.begin_nested()
            try:
                if job.operation == OPERATION_DOWNLOAD:
                    reports.download_report_only(session, link_id)
                else:
                    reports.ingest_report(session, link_id)
                savepoint.commit()
                session.commit()
                succeeded = _succeeded(session, job.operation, link_id)
            except Exception as exc:  # noqa: BLE001 -- one report must never stop the run
                savepoint.rollback()
                logger.warning("daily_bulk_item_failed op=%s link=%s error=%s", job.operation, link_id, exc)

            job = session.get(DailyReportBulkJob, job_id)
            job.processed += 1
            if succeeded:
                job.succeeded += 1
            else:
                job.failed += 1
            session.commit()

        job.status = JOB_COMPLETED
        job.current_label = None
        job.finished_at = dt.datetime.now(dt.timezone.utc)
        session.commit()


def _succeeded(session: Session, operation: str, link_id: UUID) -> bool:
    """Judged from the status the single-report function actually wrote."""

    session.expire_all()
    link = session.get(ReportLink, link_id)
    if link is None:
        return False
    if operation == OPERATION_DOWNLOAD:
        return link.local_file_path is not None and link.download_status in (
            DOWNLOAD_STATUS_DOWNLOADED, DOWNLOAD_STATUS_INGESTED,
            DOWNLOAD_STATUS_INGESTING, DOWNLOAD_STATUS_INGESTION_FAILED,
        )
    return link.download_status == DOWNLOAD_STATUS_INGESTED


def _label(link: ReportLink | None) -> str | None:
    if link is None:
        return None
    return link.analyst_name and f"{link.submission_date} · {link.analyst_name}" or str(link.submission_date)


def serialize_job(job: DailyReportBulkJob) -> dict[str, Any]:
    """Every number here is a count of reports actually processed."""

    remaining = job.total - job.processed
    return {
        "id": str(job.id),
        "operation": job.operation,
        "status": job.status,
        "total": job.total,
        "processed": job.processed,
        "succeeded": job.succeeded,
        "failed": job.failed,
        "remaining": remaining,
        # Failed reports are still pending: they were not downloaded /
        # ingested and stay retryable.
        "still_pending": remaining + job.failed,
        "previously_done": job.previously_done,
        "progress_percent": round(100 * job.processed / job.total) if job.total else 100,
        "current": job.current_label,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
    }
