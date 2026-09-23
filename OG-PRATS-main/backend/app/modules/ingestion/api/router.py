"""HTTP surface for external service integration.

The three callback endpoints are deliberately NOT behind the normal
user-auth dependency: they're called by external processing engines, not
by a logged-in person. They're protected instead by requiring a
(service, job_id, target_id) triple that matches a job THIS app actually
dispatched -- an unknown triple is rejected outright.
"""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_database_session
from app.models.complaint import Complaint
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
from app.modules.ingestion import callback_service, combined_report_service, dispatch_service

router = APIRouter(tags=["External Processing"])
logger = logging.getLogger(__name__)


def _require_own_work_item_or_admin(session: Session, target, current_user: CurrentUser) -> None:
    """Who may send THIS Work Item to an external service.

    Admin: any Work Item, unchanged.

    Analyst: only a Work Item assigned to them. An analyst owns their own
    queue -- they should not have to wait for an Admin to press Send on
    work that is already theirs -- but they get no reach whatsoever over
    another analyst's items.

    A SUB-WORK ITEM (a website discovered inside a Telegram channel's
    evidence) has no assignee of its own by design, so ownership is
    INHERITED from the parent Telegram Work Item. Without that, the
    analyst who owns the channel could never send the very websites it
    produced -- which is the whole point of the discovered-websites flow.
    Inheritance walks one level only: a sub-work-item's parent is always
    a real, assignable Telegram Work Item, never another sub-work-item.

    Every other role (m_admin included) is refused: m_admin is a
    view-only role, and dispatching is a write that spends an external
    service's capacity.
    """

    if current_user.role == "admin":
        return
    if current_user.role != "analyst":
        raise HTTPException(status_code=403, detail="You do not have permission to perform this action.")

    owner_id = target.assigned_to_user_id
    if owner_id is None and target.discovered_from_target_id is not None:
        from app.models.investigation_target import InvestigationTarget

        parent = session.get(InvestigationTarget, target.discovered_from_target_id)
        owner_id = parent.assigned_to_user_id if parent is not None else None

    if owner_id is None or str(owner_id) != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="You can only send Work Items assigned to you to an external service.",
        )


def _target_for_job_or_404(session: Session, job: ExternalProcessingJob):
    from app.models.investigation_target import InvestigationTarget

    target = session.get(InvestigationTarget, job.investigation_target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="The Work Item for this job no longer exists.")
    return target


def _handle_callback(
    session: Session, *, service: str, job_id: str | None, target_id: str | None, status: str,
    file: UploadFile | None, error: str | None,
    complaint_number: str | None = None, url: str | None = None,
) -> dict:
    try:
        job = callback_service.find_web_job(
            session, service=service, job_id=job_id, target_id=target_id,
            complaint_number=complaint_number, url=url,
        )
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


@router.post(
    "/ingestion/telegram/callback",
    summary="Telegram Callback (one per channel)",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {"schema": {'type': 'object', 'required': ['complaint_number', 'channel', 'status'], 'properties': {'complaint_number': {'type': 'string', 'example': '194', 'description': "The complaint number we sent you (the year-stripped integer). '194' or '194-2026' both resolve."}, 'channel': {'type': 'string', 'example': 'https://t.me/example_channel', 'description': 'The channel URL we submitted. Matched in normalised form -- t.me/x, telegram.me/x, telegram.dog/x and @x all resolve, so it need not be echoed character-for-character.'}, 'status': {'type': 'string', 'example': 'completed', 'description': 'completed | failed (case-insensitive; done/success/ok also accepted).'}, 'error': {'type': 'string', 'example': 'invite expired', 'description': 'Why this channel failed. Only for status=failed.'}, 'file': {'type': 'string', 'format': 'binary', 'description': 'The HTML report as a file part. Required when status=completed.'}}}},
                "application/json": {"schema": {'type': 'object', 'required': ['complaint_number', 'channel', 'status'], 'properties': {'complaint_number': {'type': 'string', 'example': '194', 'description': "The complaint number we sent you (the year-stripped integer). '194' or '194-2026' both resolve."}, 'channel': {'type': 'string', 'example': 'https://t.me/example_channel', 'description': 'The channel URL we submitted. Matched in normalised form -- t.me/x, telegram.me/x, telegram.dog/x and @x all resolve, so it need not be echoed character-for-character.'}, 'status': {'type': 'string', 'example': 'completed', 'description': 'completed | failed (case-insensitive; done/success/ok also accepted).'}, 'error': {'type': 'string', 'example': 'invite expired', 'description': 'Why this channel failed. Only for status=failed.'}, 'report': {'type': 'string', 'example': '<html>...</html>', 'description': "The HTML report, as a string. Required when status=completed. 'html' and 'content' are also accepted."}}}},
            },
        }
    },
)
async def telegram_callback(request: Request, session: Session = Depends(get_database_session)):
    """One callback PER CHANNEL as each finishes.

    Accepts EITHER multipart/form-data (report as a file part) OR JSON
    (report as an html/report string) -- the crawler team hadn't settled
    on one, and supporting both costs a content-type check while getting
    it wrong costs a failed integration.

    Identification is by `complaint_number` + the channel URL we
    submitted. The crawler's API carries neither our job_id nor our
    target_id -- its submission only takes a complaint number and a list
    of channels -- so requiring those was a leftover from the web
    services. The channel is matched in normalised form, so t.me/x,
    telegram.me/x and @x all resolve; the sender never has to echo it
    exactly. job_id/target_id are still accepted if present, purely so a
    sender that does have them isn't refused.
    """

    content_type = (request.headers.get("content-type") or "").lower()
    upload: UploadFile | None = None

    if "application/json" in content_type:
        payload = await request.json()
        html = payload.get("report") or payload.get("html") or payload.get("content")
        report_bytes = html.encode("utf-8") if isinstance(html, str) and html.strip() else None
        report_name = payload.get("filename") or payload.get("report_file_name")
    else:
        form = await request.form()
        payload = {k: v for k, v in form.items() if not hasattr(v, "filename")}
        upload = next((v for v in form.values() if hasattr(v, "filename")), None)
        report_bytes = await upload.read() if upload is not None else None
        report_name = getattr(upload, "filename", None)

    def _first(*keys: str) -> str | None:
        for key in keys:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    complaint_number = _first("complaint_number", "complaint_id", "complaint")
    channel = _first("channel", "url", "channel_url", "target", "input", "handle")
    raw_status = _first("status", "state") or ""
    error = _first("error", "reason", "message")

    # The channel_id the crawler now returns alongside the report,
    # needed to call the separate Evidence API. Read directly from the
    # parsed payload rather than through _first() -- their JSON example
    # sends it as a raw integer (4242092443), and _first() only accepts
    # strings, so a numeric channel_id would otherwise be silently
    # dropped. Never assumed to be under the same key as the channel
    # URL/handle -- "channel" is already taken by that field.
    raw_channel_id = payload.get("channel_id") if isinstance(payload, dict) else None
    if raw_channel_id in (None, ""):
        raw_channel_id = payload.get("channelId") if isinstance(payload, dict) else None
    channel_id = str(raw_channel_id) if raw_channel_id not in (None, "") else None
    if channel_id is None and report_name:
        # Their filenames turned out to encode channel_id reliably
        # ("complaint-214-channel-4405853297.html") even on callbacks
        # that never included a dedicated field for it -- discovered
        # after several completed jobs came back with channel_id
        # missing entirely. Preferred field wins when present; this is
        # only ever a fallback.
        from app.modules.ingestion.telegram_evidence_service import extract_channel_id_from_filename

        channel_id = extract_channel_id_from_filename(report_name)

    # Logged every time -- cheap, and this is exactly what settles
    # "did they send channel_id and under what name" without guessing.
    # Only the KEYS are logged, never values: a value could be the
    # multipart file object, arbitrarily large, or itself the report.
    logger.info(
        "telegram_callback_received keys=%s content_type=%s channel_id_found=%s",
        sorted(payload.keys()) if isinstance(payload, dict) else "(not a dict)",
        content_type, channel_id is not None,
    )

    if not complaint_number or not channel:
        raise HTTPException(
            status_code=422,
            detail="A Telegram callback must include complaint_number and the channel URL we submitted.",
        )

    try:
        job = callback_service.find_telegram_job_by_channel(
            session, complaint_number=complaint_number, channel=channel,
        )
    except callback_service.CallbackJobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    succeeded = raw_status.lower() in ("completed", "complete", "success", "succeeded", "done", "ok")
    normalized_status = STATUS_COMPLETED if succeeded else STATUS_FAILED

    if normalized_status == STATUS_COMPLETED and not report_bytes:
        raise HTTPException(status_code=422, detail="A completed callback must include the report.")
    if normalized_status == STATUS_FAILED and not error:
        error = f"Crawler reported status '{raw_status}'." if raw_status else "Crawler reported a failure."

    if channel_id and not job.channel_id:
        job.channel_id = channel_id

    job = callback_service.record_result(
        session, job, status=normalized_status,
        file_bytes=report_bytes if succeeded else None,
        # Their report is HTML, so default the stored name accordingly --
        # the download route picks its content type from this.
        file_name=report_name or "telegram_report.html",
        error=None if succeeded else error,
    )

    # OG-PRATS is the orchestrator: the Telegram service's job ends at
    # the report + channel_id, and this is the one place that decides
    # what happens next -- never the crawler calling anything itself.
    # Best-effort and never allowed to fail the callback response: the
    # report is already safely stored by this point regardless of what
    # happens here.
    if succeeded and job.channel_id:
        from app.modules.ingestion import telegram_evidence_service

        try:
            telegram_evidence_service.process_telegram_evidence(session, job)
        except Exception:  # noqa: BLE001
            logger.exception("telegram_evidence_pipeline_failed job=%s", job.id)

    return success(callback_service.serialize_job(job), message="Telegram result recorded.")


@router.post(
    "/ingestion/web-scraper/callback",
    summary="Web Scraper Callback (one per target)",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"multipart/form-data": {"schema": {'type': 'object', 'required': ['complaint_number', 'url', 'status'], 'properties': {'complaint_number': {'type': 'string', 'example': '194', 'description': "The complaint number we sent you. '194' or '194-2026' both resolve."}, 'url': {'type': 'string', 'example': 'https://example.com', 'description': "The target URL we submitted."}, 'channel': {'type': 'string', 'description': "Alias for 'url' -- Telegram-style naming, also accepted."}, 'status': {'type': 'string', 'example': 'completed', 'description': 'completed | failed (case-insensitive; done/success/ok also accepted).'}, 'error': {'type': 'string', 'example': 'site unreachable', 'description': 'Why this target failed. Only for status=failed.'}, 'job_id': {'type': 'string', 'example': 'web-scrape-abc123', 'description': 'OPTIONAL but recommended: the job_id we sent you. When present it identifies the job exactly, which is the only way to tell a retried attempt apart from its original.'}, 'target_id': {'type': 'string', 'example': '18813e08-4b2c-49f7-a3d1-9e0f77c2ab55', 'description': 'OPTIONAL but recommended: the target_id we sent you. Used together with job_id.'}, 'file': {'type': 'string', 'format': 'binary', 'description': 'The report as a file part. Required when status=completed.'}}}}},
        }
    },
)
async def web_scraper_callback(
    status: str = Form(...), job_id: str | None = Form(default=None),
    complaint_id: str | None = Form(default=None), complaint_number: str | None = Form(default=None),
    target_id: str | None = Form(default=None),
    url: str | None = Form(default=None), channel: str | None = Form(default=None),
    error: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    session: Session = Depends(get_database_session),
):
    data = _handle_callback(
        session, service=SERVICE_WEB_SCRAPER, job_id=job_id, target_id=target_id,
        status=status, file=file, error=error,
        # Either naming works: the Telegram callback uses
        # complaint_number/channel, the web services historically used
        # complaint_id/url. Accepting both means one documented contract
        # covers all three services without breaking either sender.
        complaint_number=complaint_number or complaint_id, url=url or channel,
    )
    return success(data, message="Web scraper result recorded.")


@router.post(
    "/ingestion/web-investigator/callback",
    summary="Web Investigator Callback (one per target)",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"multipart/form-data": {"schema": {'type': 'object', 'required': ['complaint_number', 'url', 'status'], 'properties': {'complaint_number': {'type': 'string', 'example': '194', 'description': "The complaint number we sent you. '194' or '194-2026' both resolve."}, 'url': {'type': 'string', 'example': 'https://example.com', 'description': "The target URL we submitted."}, 'channel': {'type': 'string', 'description': "Alias for 'url' -- Telegram-style naming, also accepted."}, 'status': {'type': 'string', 'example': 'completed', 'description': 'completed | failed (case-insensitive; done/success/ok also accepted).'}, 'error': {'type': 'string', 'example': 'site unreachable', 'description': 'Why this target failed. Only for status=failed.'}, 'job_id': {'type': 'string', 'example': 'web-scrape-abc123', 'description': 'OPTIONAL but recommended: the job_id we sent you. When present it identifies the job exactly, which is the only way to tell a retried attempt apart from its original.'}, 'target_id': {'type': 'string', 'example': '18813e08-4b2c-49f7-a3d1-9e0f77c2ab55', 'description': 'OPTIONAL but recommended: the target_id we sent you. Used together with job_id.'}, 'file': {'type': 'string', 'format': 'binary', 'description': 'The report as a file part. Required when status=completed.'}}}}},
        }
    },
)
async def web_investigator_callback(
    status: str = Form(...), job_id: str | None = Form(default=None),
    complaint_id: str | None = Form(default=None), complaint_number: str | None = Form(default=None),
    target_id: str | None = Form(default=None),
    url: str | None = Form(default=None), channel: str | None = Form(default=None),
    error: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    session: Session = Depends(get_database_session),
):
    data = _handle_callback(
        session, service=SERVICE_WEB_INVESTIGATOR, job_id=job_id, target_id=target_id,
        status=status, file=file, error=error,
        # Either naming works: the Telegram callback uses
        # complaint_number/channel, the web services historically used
        # complaint_id/url. Accepting both means one documented contract
        # covers all three services without breaking either sender.
        complaint_number=complaint_number or complaint_id, url=url or channel,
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


@router.post("/external-jobs/{job_row_id}/retry")
def retry_job_endpoint(
    job_row_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Re-send one failed target to its service. Refused for a job that
    hasn't actually failed, so a retry can never race an in-flight job
    for the same target.

    An analyst may retry a job belonging to their OWN Work Item; the
    route-level admin guard was replaced by that per-Work-Item ownership
    check, since a retry only ever re-sends one target the caller
    already owns.
    """

    job = session.get(ExternalProcessingJob, job_row_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    _require_own_work_item_or_admin(session, _target_for_job_or_404(session, job), current_user)

    try:
        job = dispatch_service.retry_job(session, job)
    except dispatch_service.ServiceNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return success(callback_service.serialize_job(job), message="Retry dispatched.")


@router.post("/external-jobs/{job_row_id}/fetch-evidence")
def fetch_evidence_endpoint(
    job_row_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """"Fetch Evidence" for an already-completed Telegram job whose
    channel_id was never captured -- either because it completed before
    that capture existed, or its callback simply never included the
    field. Recovers channel_id from the stored report's own filename
    when possible, then runs the same evidence pipeline a live callback
    triggers automatically.

    Open to the analyst assigned to the Telegram Work Item, not Admins
    only: it discovers the websites under their own channel and, since
    the pipeline no longer dispatches anything automatically, produces
    nothing but sub-work-item records for them to act on.
    """

    job = session.get(ExternalProcessingJob, job_row_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    _require_own_work_item_or_admin(session, _target_for_job_or_404(session, job), current_user)

    from app.modules.ingestion import telegram_evidence_service

    try:
        result = telegram_evidence_service.fetch_evidence_manually(session, job)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    session.refresh(job)
    return success(
        {"job": callback_service.serialize_job(job), "result": result},
        message=f"Evidence: {result.get('status', 'unknown')}.",
    )


@router.get("/external-jobs/{job_row_id}/evidence-urls")
def list_evidence_urls(
    job_row_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Every URL this Telegram job's evidence produced, including the
    ones deliberately NOT investigated (WhatsApp links, Telegram links,
    social platforms, shorteners) with the reason why.

    Filtered out is not the same as thrown away -- an analyst needs to
    see everything a channel mentioned, not only the parts that became
    Work Items.
    """

    from app.models.telegram_evidence_url import TelegramEvidenceUrl

    job = session.get(ExternalProcessingJob, job_row_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")

    rows = session.scalars(
        select(TelegramEvidenceUrl)
        .where(TelegramEvidenceUrl.external_job_id == job_row_id)
        # Dispatchable websites first, then by how often the channel
        # mentioned it -- the most-mentioned domain is the most likely
        # to matter for triage.
        .order_by(
            TelegramEvidenceUrl.is_dispatchable.desc(),
            TelegramEvidenceUrl.mention_count.desc().nullslast(),
        )
    ).all()

    return success([
        {
            "id": str(row.id),
            "url": row.raw_value,
            "classification": row.classification,
            "is_dispatchable": row.is_dispatchable,
            "skip_reason": row.skip_reason,
            "mention_count": row.mention_count,
            "work_item_id": str(row.investigation_target_id) if row.investigation_target_id else None,
        }
        for row in rows
    ])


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


@router.get("/external-jobs/{job_row_id}/view")
def view_job_report(
    job_row_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """The same stored report as /download, but for VIEWING in the
    browser rather than forcing a save -- "View Report" without a
    download step first.

    HTML (the Telegram crawler's report) is served with an inline
    disposition. The frontend loads it in a SANDBOXED iframe (no
    allow-scripts) rather than injecting it into the page directly --
    this endpoint returning the content safely and the frontend never
    executing it as part of the app are two separate protections, and
    both matter: an external service's HTML is untrusted input either
    way.

    DOCX (both web services) is converted to HTML on the fly with
    mammoth for the SAME inline/sandboxed treatment -- the ORIGINAL DOCX
    file is never modified or replaced, and /download continues to serve
    exactly that original file untouched.
    """

    job = session.get(ExternalProcessingJob, job_row_id)
    if job is None or not job.report_file_path:
        raise HTTPException(status_code=404, detail="No report available for this job.")

    name = (job.report_file_name or "report").lower()

    if name.endswith((".html", ".htm")):
        with open(job.report_file_path, "rb") as f:
            content = f.read()
        return Response(
            content=content, media_type="text/html",
            headers={"Content-Disposition": "inline"},
        )

    if name.endswith(".docx"):
        import mammoth

        try:
            with open(job.report_file_path, "rb") as f:
                result = mammoth.convert_to_html(f)
        except Exception as exc:  # noqa: BLE001 -- a malformed DOCX must not break the page, just the preview
            logger.warning("docx_preview_conversion_failed job=%s error=%s", job_row_id, exc)
            raise HTTPException(status_code=422, detail="This report could not be converted for preview. Try Download instead.")

        html = (
            "<!doctype html><html><head><meta charset=\"utf-8\">"
            "<style>body{font-family:sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;line-height:1.5;}"
            "img{max-width:100%;}</style></head><body>" + result.value + "</body></html>"
        )
        return Response(
            content=html.encode("utf-8"), media_type="text/html",
            headers={"Content-Disposition": "inline"},
        )

    # A format with no in-browser preview (e.g. PDF renders natively in
    # most browsers already) -- fall back to the original file inline.
    return FileResponse(job.report_file_path, media_type="application/octet-stream")


@router.post(
    "/complaints/{complaint_id}/dispatch-external/{platform}",
    dependencies=[Depends(require_admin)],
)
def dispatch_complaint_platform_endpoint(
    complaint_id: uuid.UUID, platform: str,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Send only this complaint's Telegram OR Website Work Items, leaving
    the other platform untouched."""

    try:
        counts = dispatch_service.dispatch_complaint_platform(session, complaint_id, platform)
    except dispatch_service.ServiceNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    total = sum(counts.values())
    return success({"jobs_created": counts}, message=f"{total} {platform} job(s) dispatched.")


@router.post("/work-items/{target_id}/dispatch-external")
def dispatch_single_target_endpoint(
    target_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Send just ONE Work Item to its correct service(s).

    Admins may send any Work Item; an analyst may send one assigned to
    them. Scoped per Work Item rather than by role alone -- unlike the
    complaint-level dispatch endpoints above, which stay Admin-only
    because they sweep up every analyst's items at once.
    """

    from app.models.investigation_target import InvestigationTarget

    target = session.get(InvestigationTarget, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Work Item not found.")

    _require_own_work_item_or_admin(session, target, current_user)

    try:
        jobs = dispatch_service.dispatch_single_target(session, target)
    except dispatch_service.ServiceNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    session.commit()
    return success([callback_service.serialize_job(j) for j in jobs], message=f"{len(jobs)} job(s) dispatched.")


@router.post(
    "/complaints/{complaint_id}/dispatch-service/{service}",
    dependencies=[Depends(require_admin)],
)
def dispatch_complaint_service_endpoint(
    complaint_id: uuid.UUID, service: str,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """"Send to Telegram Scraper" / "Send to Web Scraper" / "Send to Web
    Investigation" as three genuinely separate complaint-level actions --
    unlike /dispatch-external/{platform}, a website Work Item here goes
    to ONLY the one named service, not both.
    """

    try:
        created = dispatch_service.dispatch_complaint_service(session, complaint_id, service)
    except dispatch_service.ServiceNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    return success({"jobs_created": created}, message=f"{created} job(s) dispatched to {service}.")


@router.post("/work-items/{target_id}/dispatch-service/{service}")
def dispatch_single_target_service_endpoint(
    target_id: uuid.UUID, service: str,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Send just ONE Work Item to just ONE named service -- e.g. a
    website that should go to the Web Investigator only, not the Web
    Scraper too.

    Admins may send any Work Item; an analyst may send one assigned to
    them, including the websites discovered under their own Telegram
    Work Item (which inherit its assignment). This is the endpoint every
    per-website Send button on the Discovered Websites panel uses.
    """

    from app.models.investigation_target import InvestigationTarget

    target = session.get(InvestigationTarget, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Work Item not found.")

    _require_own_work_item_or_admin(session, target, current_user)

    complaint = session.get(Complaint, target.complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found.")

    try:
        job = dispatch_service.dispatch_target_to_service(session, complaint, target, service)
    except dispatch_service.ServiceNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    session.commit()
    if job is None:
        return success(None, message=f"{service} is not configured -- nothing was sent.")
    return success(callback_service.serialize_job(job), message="1 job dispatched.")


@router.get("/work-items/{target_id}/combined-report")
def combined_report(
    target_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """One document for a Telegram Work Item: its own channel report
    first, then the reports of every website discovered under it.

    Built fresh from the stored files on every request rather than saved
    -- a Retry replaces an underlying report and a newly-sent website
    adds one, so a stored copy would go stale silently. Nothing is
    written, dispatched or re-run here.

    Served inline as HTML for the SAME sandboxed-iframe treatment
    /external-jobs/{id}/view already gets: the embedded content is
    untrusted third-party output either way.
    """

    from app.models.investigation_target import InvestigationTarget

    target = session.get(InvestigationTarget, target_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Work Item not found.")

    try:
        document = combined_report_service.build_combined_report(session, target)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return Response(
        content=document.encode("utf-8"), media_type="text/html",
        headers={"Content-Disposition": "inline"},
    )


# --------------------------------------------------------------------- #
# Sub-work-item bulk send + merged final report
# --------------------------------------------------------------------- #

def _parent_or_404(session: Session, parent_id: uuid.UUID):
    from app.models.investigation_target import InvestigationTarget

    parent = session.get(InvestigationTarget, parent_id)
    if parent is None or parent.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Work Item not found.")
    return parent


@router.post("/work-items/{parent_id}/sub-work-items/send-all/{service}")
def send_all_sub_work_items(
    parent_id: uuid.UUID, service: str, background_tasks: BackgroundTasks,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Send every applicable sub-work-item of this parent to one web service.

    Returns the plan immediately -- what will be sent, and what is skipped
    and why -- then dispatches in the background, so the UI never waits on
    many sequential external calls. Each item goes through the SAME
    single-item dispatch the individual Send buttons use.

    Same permission as sending one sub-work-item: Admin, or the analyst who
    owns the parent (sub-work-items inherit its assignment).
    """

    from app.modules.ingestion import sub_work_item_bulk_service as bulk

    parent = _parent_or_404(session, parent_id)
    _require_own_work_item_or_admin(session, parent, current_user)
    try:
        plan = bulk.plan_send_all(session, parent, service)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if plan["queued_ids"]:
        background_tasks.add_task(bulk.execute_send_all, parent.complaint_id, service, plan["queued_ids"])
    return success(plan)


@router.get("/work-items/{parent_id}/final-report/availability")
def final_report_availability(
    parent_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Per sub-work-item, per service: no report / processing / failed /
    available -- plus the latest final report, if one exists."""

    from app.modules.ingestion import final_report_service as frs

    parent = _parent_or_404(session, parent_id)
    availability = frs.report_availability(session, parent)
    availability.pop("_available_jobs", None)
    latest = frs.latest_final_report(session, parent.id)
    availability["latest_final_report"] = frs._serialize(latest) if latest else None
    return success(availability)


@router.post("/work-items/{parent_id}/final-report")
def generate_final_report_endpoint(
    parent_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """Merge the available sub-work-item reports into a new final report,
    or return the current one when nothing has changed. Individual reports
    are only read, never modified."""

    from app.modules.ingestion import final_report_service as frs

    parent = _parent_or_404(session, parent_id)
    _require_own_work_item_or_admin(session, parent, current_user)
    try:
        result = frs.generate_final_report(session, parent, actor_user_id=uuid.UUID(current_user.id))
    except frs.FinalReportError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    session.commit()
    return success(result)


@router.get("/work-items/{parent_id}/final-report")
def view_final_report(
    parent_id: uuid.UUID,
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    """The latest final report, inline, for the same sandboxed viewing the
    individual reports already get."""

    from pathlib import Path

    from app.modules.ingestion import final_report_service as frs

    parent = _parent_or_404(session, parent_id)
    latest = frs.latest_final_report(session, parent.id)
    if latest is None:
        raise HTTPException(status_code=404, detail="No final report has been generated for this Work Item yet.")
    path = Path(latest.storage_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="The final report file is missing on disk.")
    return Response(content=path.read_bytes(), media_type="text/html", headers={"Content-Disposition": "inline"})
