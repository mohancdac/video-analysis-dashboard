"""Receives results from the external processing services.

Every callback resolves to exactly one already-existing
ExternalProcessingJob row, matched on (service, job_id, target_id) --
the same triple the outbound dispatch created it with. That matching is
what makes duplicate callbacks safe (protocol section 17): a retried
callback for a target that was already processed finds the SAME row and
updates it, so no second report is ever created no matter how many times
the service retries.

A callback for a job the Core App never dispatched is rejected rather
than silently creating a row -- the Core App is the source of truth for
which work exists (section 23), so a result for work it never asked for
is a real error worth surfacing, not something to absorb quietly.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.complaint import Complaint
from app.models.external_processing_job import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    ExternalProcessingJob,
)

logger = logging.getLogger(__name__)

_UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class CallbackJobNotFoundError(LookupError):
    """No dispatched job matches this (service, job_id, target_id)."""


def _safe_filename(name: str) -> str:
    """A filename arriving from an external service is untrusted input --
    strip any path separators and traversal so it can only ever land in
    the directory we chose, never somewhere else on disk."""

    cleaned = _UNSAFE_FILENAME_CHARS.sub("_", Path(name).name).strip().strip(".")
    return cleaned or "report.docx"


def find_job(session: Session, *, service: str, job_id: str, target_id: str) -> ExternalProcessingJob:
    try:
        target_uuid = uuid.UUID(target_id)
    except (ValueError, AttributeError) as exc:
        raise CallbackJobNotFoundError(f"target_id {target_id!r} is not a valid identifier.") from exc

    job = session.scalar(
        select(ExternalProcessingJob).where(
            ExternalProcessingJob.service == service,
            ExternalProcessingJob.job_id == job_id,
            ExternalProcessingJob.investigation_target_id == target_uuid,
        )
    )
    if job is None:
        # Fall back to a row that USED to carry this job_id: a retry
        # reassigns the id, but the service may still be delivering a
        # result for the earlier attempt it had already queued. Matching
        # it here means that result is recorded instead of 404'd away.
        job = session.scalar(
            select(ExternalProcessingJob).where(
                ExternalProcessingJob.service == service,
                ExternalProcessingJob.investigation_target_id == target_uuid,
                ExternalProcessingJob.previous_job_ids.is_not(None),
            )
        )
        if job is not None and job_id not in (job.previous_job_ids or "").split(","):
            job = None

    if job is None:
        raise CallbackJobNotFoundError(
            f"No dispatched {service} job {job_id!r} found for target {target_id}."
        )
    return job


def find_web_job(
    session: Session, *, service: str, job_id: str | None, target_id: str | None,
    complaint_number: str | None = None, url: str | None = None,
) -> ExternalProcessingJob:
    """Resolve a web-service job, preferring the identifiers we sent.

    (service, job_id, target_id) is the PRIMARY path and stays that way:
    the web services receive both in the submission and echo them back,
    and that triple is what makes duplicate callbacks and retried jobs
    unambiguous. It is used whenever it is present.

    complaint_number + url is a FALLBACK for a sender that omits them --
    tolerance so a slightly different callback shape is still recorded
    rather than 404'd away. It cannot distinguish two attempts at the
    same target, which is exactly why it is second and not first.
    """

    if job_id and target_id:
        try:
            return find_job(session, service=service, job_id=job_id, target_id=target_id)
        except CallbackJobNotFoundError:
            if not (complaint_number and url):
                raise  # nothing else to try -- report the real failure

    if not (complaint_number and url):
        raise CallbackJobNotFoundError(
            f"A {service} callback needs either job_id+target_id, or complaint_number+url."
        )

    from app.modules.historical_migration.normalization import normalize_indicator

    number = (complaint_number or "").strip()
    complaint = session.scalar(select(Complaint).where(Complaint.complaint_number == number))
    if complaint is None:
        complaint = session.scalar(select(Complaint).where(Complaint.complaint_number.like(f"{number}-%")))
    if complaint is None:
        raise CallbackJobNotFoundError(f"No complaint matches {complaint_number!r}.")

    jobs = session.scalars(
        select(ExternalProcessingJob).where(
            ExternalProcessingJob.service == service,
            ExternalProcessingJob.complaint_id == complaint.id,
        )
    ).all()

    wanted = normalize_indicator("website", url or "")
    for job in jobs:
        if normalize_indicator("website", job.url or "") == wanted:
            return job

    raise CallbackJobNotFoundError(
        f"Complaint {complaint.complaint_number} has no dispatched {service} job for {url!r}."
    )


def find_telegram_job_by_channel(
    session: Session, *, complaint_number: str, channel: str,
) -> ExternalProcessingJob:
    """Resolve a Telegram job from the complaint number and channel URL.

    The Telegram crawler's API carries neither our job_id nor our
    target_id -- its submission only takes a complaint number and a list
    of channels, so it has nothing of ours to echo back. Requiring those
    was a leftover from the web services, whose APIs DO carry them.
    Complaint number plus channel is enough: it is exactly what we sent,
    and the Core App can resolve the rest itself.

    The channel is compared in normalised form, so t.me/x, telegram.me/x,
    telegram.dog/x and @x all match whichever way we happened to store
    it -- the sender never has to echo it character-for-character.
    """

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget
    from app.modules.historical_migration.normalization import normalize_indicator

    number = (complaint_number or "").strip()
    complaint = session.scalar(select(Complaint).where(Complaint.complaint_number == number))
    if complaint is None:
        # We submit the year-stripped integer ("194-2026" -> 194), so a
        # callback quoting 194 has to find complaint 194-2026 again.
        complaint = session.scalar(
            select(Complaint).where(Complaint.complaint_number.like(f"{number}-%"))
        ) or session.scalar(
            select(Complaint).where(Complaint.complaint_number.like(f"{number}/%"))
        )
    if complaint is None:
        raise CallbackJobNotFoundError(f"No complaint matches {complaint_number!r}.")

    wanted = normalize_indicator("telegram", channel or "")
    jobs = session.scalars(
        select(ExternalProcessingJob).where(
            ExternalProcessingJob.service == "telegram_scraper",
            ExternalProcessingJob.complaint_id == complaint.id,
        )
    ).all()

    for job in jobs:
        if normalize_indicator("telegram", job.url or "") == wanted:
            return job

    # The job row's stored URL is what we sent; fall back to the Work
    # Item's own URL in case the two were ever recorded differently.
    for job in jobs:
        target = session.get(InvestigationTarget, job.investigation_target_id)
        if target is None:
            continue
        for candidate in (target.target_url, target.target_name):
            if candidate and normalize_indicator("telegram", candidate) == wanted:
                return job

    raise CallbackJobNotFoundError(
        f"Complaint {complaint.complaint_number} has no dispatched Telegram job for channel {channel!r}."
    )


def _archive_current_report(session: Session, job: ExternalProcessingJob) -> None:
    """Copy the report about to be replaced into history.

    The FILE is deliberately left on disk -- report_file_path in the
    archived row still points at the original bytes, so a superseded
    report remains openable for audit. Only the active association moves
    to the new report.
    """

    from app.models.external_report_attempt import ExternalReportAttempt

    session.add(ExternalReportAttempt(
        external_job_id=job.id,
        job_id=job.job_id,
        attempt_number=job.report_attempt_number or 1,
        report_file_path=job.report_file_path,
        report_file_name=job.report_file_name,
        error_message=job.error_message,
        completed_at=job.completed_at,
    ))
    session.flush()
    logger.info(
        "external_report_superseded service=%s target=%s replaced=%s",
        job.service, job.investigation_target_id, job.report_file_name,
    )


def record_result(
    session: Session, job: ExternalProcessingJob, *, status: str,
    file_bytes: bytes | None = None, file_name: str | None = None, error: str | None = None,
) -> ExternalProcessingJob:
    """Record a service's result, replacing the current report when a
    RETRY delivers a better one.

    Two cases that both arrive as "a callback for a completed job", and
    must be told apart:

      DUPLICATE CALLBACK -- the service re-delivering the report already
        stored. Ignored: no second file, no overwrite, nothing changes.
        This is what keeps callbacks idempotent.

      RETRY RESULT -- a new attempt the user explicitly asked for.
        Replaces the current report. The outgoing one is archived to
        external_report_attempts first, so history survives while the job
        row still holds exactly ONE current report.

    They are distinguished by attempt_number: retry_job increments it
    when dispatching, so a callback arriving for a higher attempt than
    the stored report is genuinely new work.

    A retry that FAILS never clears the existing report -- the last good
    report stays current and viewable, which is the whole point of not
    clearing it at dispatch time.
    """

    stored_attempt = job.report_attempt_number or 0
    current_attempt = job.attempt_number or 1
    is_retry_result = current_attempt > stored_attempt

    if job.status == STATUS_COMPLETED and not is_retry_result:
        logger.info(
            "external_callback_ignored_duplicate service=%s job_id=%s target=%s",
            job.service, job.job_id, job.investigation_target_id,
        )
        return job

    if status == STATUS_COMPLETED and file_bytes:
        # Archive the report being replaced BEFORE overwriting the
        # association, so a superseded report is never lost. The file
        # itself is left on disk -- only the active association moves.
        if job.report_file_path:
            _archive_current_report(session, job)

        settings = get_settings()
        output_dir = Path(settings.storage_root) / "external_reports" / job.service
        output_dir.mkdir(parents=True, exist_ok=True)
        # Prefixed with the job row's own id so two targets returning
        # identically-named files (report.docx, very likely) can never
        # overwrite each other.
        stored_name = _safe_filename(file_name or "report.docx")
        stored_path = output_dir / f"{job.id}_{stored_name}"
        stored_path.write_bytes(file_bytes)
        job.report_file_path = str(stored_path)
        job.report_file_name = stored_name
        # The report now stored came from THIS attempt -- what a later
        # duplicate callback is compared against.
        job.report_attempt_number = job.attempt_number or 1

    if status != STATUS_COMPLETED and job.report_file_path:
        # A retry failed, but this Work Item still holds a perfectly
        # good report from an earlier attempt. Flipping the job to
        # "failed" would hide View/Download and make it look as though
        # the report were gone, so the job stays COMPLETED and the
        # report stays current -- the failure is recorded alongside it
        # rather than replacing it.
        job.error_message = f"Retry attempt {job.attempt_number} failed: {error or 'no reason given'}"
        # The Work Item still HAS a valid report, so the job is completed
        # -- retry_job had set it to accepted while the attempt was in
        # flight, and leaving it there would hide View/Download behind a
        # "Processing" badge that never resolves.
        job.status = STATUS_COMPLETED
        # Roll back to the attempt that actually produced the stored
        # report, so the NEXT callback for it is correctly treated as a
        # duplicate rather than mistaken for another retry result.
        job.attempt_number = job.report_attempt_number or 1
        session.commit()
        logger.info(
            "external_retry_failed_previous_report_kept service=%s target=%s",
            job.service, job.investigation_target_id,
        )
        _notify_job_finished(session, job)
        return job

    job.status = status
    job.error_message = error
    job.completed_at = dt.datetime.now(dt.timezone.utc)
    session.commit()

    # Only AFTER the result is safely committed -- notifying is a
    # side-effect of a recorded result, never a precondition for one.
    # A repeat callback for an already-completed job returns above
    # before reaching here, so a retry never re-notifies either.
    _notify_job_finished(session, job)
    return job


_SERVICE_LABELS = {
    "telegram_scraper": "Telegram Scraper",
    "web_scraper": "Web Scraper",
    "web_investigator": "Web Investigator",
}


def _notify_job_finished(session: Session, job: ExternalProcessingJob) -> None:
    """Reuses the EXISTING notification infrastructure (protocol section
    13 explicitly requires not building a second one). Goes to the Work
    Item's assigned analyst; if it's unassigned there's no single right
    person, so every active admin is notified instead rather than the
    result landing silently with nobody told.

    Never allowed to fail the callback: the result itself is already
    committed by the time this runs, and losing a notification is far
    better than rejecting a result the external service will then retry.
    """

    from app.models.investigation_target import InvestigationTarget
    from app.models.role import Role
    from app.models.user import User
    from app.modules.notifications.notification_service import create_notification

    try:
        target = session.get(InvestigationTarget, job.investigation_target_id)
        complaint = session.get(Complaint, job.complaint_id)
        if target is None or complaint is None:
            return

        service_label = _SERVICE_LABELS.get(job.service, job.service)
        succeeded = job.status == STATUS_COMPLETED
        title = f"{service_label} {'completed' if succeeded else 'failed'}"
        message = (
            f"Complaint {complaint.complaint_number} · {target.target_name}"
            if succeeded
            else f"Complaint {complaint.complaint_number} · {target.target_name} — {job.error_message or 'no reason given'}"
        )

        recipient_ids: list[uuid.UUID] = []
        if target.assigned_to_user_id is not None:
            recipient_ids = [target.assigned_to_user_id]
        else:
            recipient_ids = list(session.scalars(
                select(User.id).join(Role, Role.id == User.role_id).where(
                    Role.code == "admin", User.is_active.is_(True), User.deleted_at.is_(None),
                )
            ).all())

        for recipient_id in recipient_ids:
            create_notification(
                session, recipient_user_id=recipient_id,
                notification_type="EXTERNAL_REPORT_COMPLETED" if succeeded else "EXTERNAL_REPORT_FAILED",
                title=title, message=message,
                complaint_id=job.complaint_id, work_item_id=job.investigation_target_id,
            )
        session.commit()
    except Exception:  # noqa: BLE001 -- a notification failure must never fail an already-recorded result
        logger.exception(
            "external_job_notification_failed service=%s job_id=%s target=%s",
            job.service, job.job_id, job.investigation_target_id,
        )
        session.rollback()


def serialize_job(job: ExternalProcessingJob) -> dict:
    return {
        "id": str(job.id),
        "service": job.service,
        "job_id": job.job_id,
        "complaint_id": str(job.complaint_id),
        "target_id": str(job.investigation_target_id),
        "url": job.url,
        "status": job.status,
        "error_message": job.error_message,
        "has_report": bool(job.report_file_path),
        "report_file_name": job.report_file_name,
        "dispatched_at": job.dispatched_at.isoformat() if job.dispatched_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        # Telegram-only pipeline status: null for web_scraper/web_investigator jobs.
        "channel_id": job.channel_id,
        "evidence_fetched_at": job.evidence_fetched_at.isoformat() if job.evidence_fetched_at else None,
        "evidence_url_count": job.evidence_url_count,
    }


def jobs_for_target(session: Session, target_id: uuid.UUID) -> list[ExternalProcessingJob]:
    return list(session.scalars(
        select(ExternalProcessingJob)
        .where(ExternalProcessingJob.investigation_target_id == target_id)
        .order_by(ExternalProcessingJob.dispatched_at.desc())
    ).all())


def jobs_for_complaint(session: Session, complaint_id: uuid.UUID) -> list[ExternalProcessingJob]:
    return list(session.scalars(
        select(ExternalProcessingJob)
        .where(ExternalProcessingJob.complaint_id == complaint_id)
        .order_by(ExternalProcessingJob.dispatched_at.desc())
    ).all())


__all__ = [
    "CallbackJobNotFoundError",
    "STATUS_COMPLETED",
    "STATUS_FAILED",
    "find_job",
    "jobs_for_complaint",
    "jobs_for_target",
    "record_result",
    "serialize_job",
]
