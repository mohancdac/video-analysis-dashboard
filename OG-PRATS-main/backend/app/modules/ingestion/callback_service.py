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


def record_result(
    session: Session, job: ExternalProcessingJob, *, status: str,
    file_bytes: bytes | None = None, file_name: str | None = None, error: str | None = None,
) -> ExternalProcessingJob:
    """Idempotent: a repeat callback for an ALREADY-completed job is a
    no-op that returns the existing row untouched, rather than writing a
    second copy of the file or overwriting the first result."""

    if job.status == STATUS_COMPLETED:
        logger.info(
            "external_callback_ignored_already_completed service=%s job_id=%s target=%s",
            job.service, job.job_id, job.investigation_target_id,
        )
        return job

    if status == STATUS_COMPLETED and file_bytes:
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
