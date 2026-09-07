"""HTTP surface for external service integration.

The three callback endpoints are deliberately NOT behind the normal
user-auth dependency: they're called by external processing engines, not
by a logged-in person. They're protected instead by requiring a
(service, job_id, target_id) triple that matches a job THIS app actually
dispatched -- an unknown triple is rejected outright.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database.session import get_database_session
from app.models.external_processing_job import (
    SERVICE_TELEGRAM_SCRAPER,
    SERVICE_WEB_INVESTIGATOR,
    SERVICE_WEB_SCRAPER,
    STATUS_COMPLETED,
    STATUS_FAILED,
    ExternalProcessingJob,
)
from app.modules.auth.dependencies import CurrentUser, get_current_user, require_admin
from app.modules.complaints.envelope import success
from app.modules.ingestion import callback_service, dispatch_service

router = APIRouter(tags=["External Processing"])


def _handle_callback(
    session: Session, *, service: str, job_id: str, target_id: str, status: str,
    file: UploadFile | None, error: str | None,
) -> dict:
    try:
        job = callback_service.find_job(session, service=service, job_id=job_id, target_id=target_id)
    except callback_service.CallbackJobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    # Their JobStatus enum is UPPERCASE (QUEUED/RUNNING/COMPLETED/FAILED),
    # and other services may use other casings -- comparing case-sensitively
    # meant "COMPLETED" silently normalised to FAILED while still returning
    # 2xx, so the sender saw a successful delivery and the job never moved
    # to completed. Anything not recognisably a success is treated as a
    # failure, which is the safe direction: a real result is never
    # discarded, and a genuinely unknown status shows as failed with the
    # raw value preserved rather than being mistaken for success.
    raw_status = (status or "").strip().lower()
    normalized_status = STATUS_COMPLETED if raw_status in ("completed", "complete", "success", "succeeded") else STATUS_FAILED
    file_bytes = file.file.read() if (file is not None and normalized_status == STATUS_COMPLETED) else None

    if normalized_status == STATUS_FAILED and not error and raw_status not in ("failed", "failure", "error"):
        error = f"Service reported status '{status}'."

    if normalized_status == STATUS_COMPLETED and not file_bytes:
        raise HTTPException(
            status_code=422,
            detail="A completed callback must include the generated report file.",
        )

    job = callback_service.record_result(
        session, job, status=normalized_status, file_bytes=file_bytes,
        file_name=file.filename if file else None, error=error,
    )
    return callback_service.serialize_job(job)


@router.post("/ingestion/telegram/callback")
async def telegram_callback(
    job_id: str = Form(...), complaint_id: str = Form(...), target_id: str = Form(...),
    status: str = Form(...), url: str | None = Form(default=None), error: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    session: Session = Depends(get_database_session),
):
    """One callback PER TELEGRAM TARGET (protocol sections 4-8) -- each
    carries its own DOCX and its own status, so one link failing never
    affects the others. `complaint_id` and `url` are accepted and echoed
    for traceability, but the job is resolved on (service, job_id,
    target_id) alone, which is what the Core App itself dispatched."""

    data = _handle_callback(
        session, service=SERVICE_TELEGRAM_SCRAPER, job_id=job_id, target_id=target_id,
        status=status, file=file, error=error,
    )
    return success(data, message="Telegram result recorded.")


@router.post("/ingestion/web-scraper/callback")
async def web_scraper_callback(
    job_id: str = Form(...), complaint_id: str = Form(...), target_id: str = Form(...),
    status: str = Form(...), url: str | None = Form(default=None), error: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    session: Session = Depends(get_database_session),
):
    data = _handle_callback(
        session, service=SERVICE_WEB_SCRAPER, job_id=job_id, target_id=target_id,
        status=status, file=file, error=error,
    )
    return success(data, message="Web scraper result recorded.")


@router.post("/ingestion/web-investigator/callback")
async def web_investigator_callback(
    job_id: str = Form(...), complaint_id: str = Form(...), target_id: str = Form(...),
    status: str = Form(...), url: str | None = Form(default=None), error: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    session: Session = Depends(get_database_session),
):
    data = _handle_callback(
        session, service=SERVICE_WEB_INVESTIGATOR, job_id=job_id, target_id=target_id,
        status=status, file=file, error=error,
    )
    return success(data, message="Web investigator result recorded.")


@router.post("/complaints/{complaint_id}/dispatch-external", dependencies=[Depends(require_admin)])
def dispatch_complaint_endpoint(
    complaint_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Send every eligible Work Item on this complaint to its correct
    service(s) -- Telegram targets as one batch, each website target to
    both the Web Scraper and the Web Investigator."""

    try:
        counts = dispatch_service.dispatch_complaint(session, complaint_id)
    except dispatch_service.ServiceNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    total = sum(counts.values())
    return success({"jobs_created": counts}, message=f"{total} external job(s) dispatched.")


@router.get("/complaints/{complaint_id}/external-jobs")
def list_complaint_jobs(
    complaint_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    jobs = callback_service.jobs_for_complaint(session, complaint_id)
    return success([callback_service.serialize_job(j) for j in jobs])


@router.post("/external-jobs/{job_row_id}/retry", dependencies=[Depends(require_admin)])
def retry_job_endpoint(
    job_row_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Re-send one failed target to its service. Refused for a job that
    hasn't actually failed, so a retry can never race an in-flight job
    for the same target."""

    job = session.get(ExternalProcessingJob, job_row_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    try:
        job = dispatch_service.retry_job(session, job)
    except dispatch_service.ServiceNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return success(callback_service.serialize_job(job), message="Retry dispatched.")


@router.post("/complaints/{complaint_id}/poll-telegram", dependencies=[Depends(require_admin)])
def poll_telegram_endpoint(
    complaint_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Ask the Telegram crawler where this complaint's channels have got
    to, and pull any reports that are ready.

    Telegram is poll-based -- unlike the web services, it never calls us
    back -- so this is how those job rows advance.
    """

    from app.modules.ingestion import telegram_poll_service

    result = telegram_poll_service.poll_complaint(session, complaint_id)
    return success(
        result,
        message=f"{result['completed']} report(s) collected, {result['failed']} failed.",
    )


@router.get("/external-jobs/{job_row_id}/download")
def download_job_report(
    job_row_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Serves the stored report for one job. The SAME stored file is
    returned however many times it's requested -- opening or refreshing
    the page never re-runs anything or produces a second report
    (protocol section 16)."""

    job = session.get(ExternalProcessingJob, job_row_id)
    if job is None or not job.report_file_path:
        raise HTTPException(status_code=404, detail="No report available for this job.")

    # The services return different formats -- the web ones a DOCX, the
    # Telegram crawler HTML -- so the type comes from the stored file
    # rather than being hardcoded. Claiming DOCX for an HTML report makes
    # a browser download something it can't open.
    name = job.report_file_name or "report"
    media_type = (
        "text/html" if name.lower().endswith((".html", ".htm"))
        else "application/pdf" if name.lower().endswith(".pdf")
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return FileResponse(job.report_file_path, media_type=media_type, filename=name)
