"""Dispatches Work Items to the external processing services.

Routing is decided HERE, by the platform the Core App already stores --
an external service never inspects a URL to work out its own platform
(protocol section 19):

    platform == "telegram"  ->  Telegram Scraper  (one batched request per
                                complaint carrying every Telegram URL, but
                                one tracked job row per Work Item)
    platform == "website"   ->  Web Scraper AND Web Investigator
                                (two independent jobs for the same target)

Android/iOS/other targets are not dispatched anywhere -- the protocol
covers Telegram and Website only, and silently inventing a destination
for the others would be worse than leaving them alone.

Every dispatch is best-effort per service: a service being unreachable
marks only its own job rows dispatch_failed and never prevents the other
service (or the other complaint's targets) from being dispatched.
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid
from typing import Any
from urllib.parse import urljoin

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.complaint import Complaint
from app.models.external_processing_job import (
    SERVICE_TELEGRAM_SCRAPER,
    SERVICE_WEB_INVESTIGATOR,
    SERVICE_WEB_SCRAPER,
    STATUS_ACCEPTED,
    STATUS_DISPATCH_FAILED,
    STATUS_FAILED,
    ExternalProcessingJob,
)
from app.models.investigation_target import InvestigationTarget

logger = logging.getLogger(__name__)

_CALLBACK_PATHS = {
    SERVICE_TELEGRAM_SCRAPER: "/api/v1/ingestion/telegram/callback",
    SERVICE_WEB_SCRAPER: "/api/v1/ingestion/web-scraper/callback",
    SERVICE_WEB_INVESTIGATOR: "/api/v1/ingestion/web-investigator/callback",
}


class ServiceNotConfiguredError(RuntimeError):
    """The submit URL for a service hasn't been configured yet."""


def _submit_url_for(service: str) -> str:
    settings = get_settings()
    url = {
        SERVICE_TELEGRAM_SCRAPER: settings.telegram_scraper_submit_url,
        SERVICE_WEB_SCRAPER: settings.web_scraper_submit_url,
        SERVICE_WEB_INVESTIGATOR: settings.web_investigator_submit_url,
    }[service]
    if not url:
        raise ServiceNotConfiguredError(f"No submit URL configured for {service}.")
    return str(url)


def _callback_url_for(service: str) -> str:
    settings = get_settings()
    base = settings.external_callback_base_url or settings.public_api_base_url
    if not base:
        raise ServiceNotConfiguredError(
            "Neither CMS_EXTERNAL_CALLBACK_BASE_URL nor CMS_PUBLIC_API_BASE_URL is set -- "
            "external services would have no address to call back on."
        )
    return urljoin(str(base).rstrip("/") + "/", _CALLBACK_PATHS[service].lstrip("/"))


def _auth_headers_for(service: str) -> dict[str, str]:
    """The token the service issued us, presented the way it expects.

    Defaults to the standard `Authorization: Bearer <token>`. If a
    service wants something else (commonly `X-API-Key: <token>`), that's
    configuration -- CMS_EXTERNAL_SERVICE_AUTH_HEADER and
    CMS_EXTERNAL_SERVICE_AUTH_SCHEME -- rather than a code change.
    No token configured means no header sent, which is correct for a
    service that doesn't require one.
    """

    settings = get_settings()
    token = {
        SERVICE_TELEGRAM_SCRAPER: settings.telegram_scraper_auth_token,
        SERVICE_WEB_SCRAPER: settings.web_scraper_auth_token,
        SERVICE_WEB_INVESTIGATOR: settings.web_investigator_auth_token,
    }[service]
    if not token:
        return {}
    scheme = (settings.external_service_auth_scheme or "").strip()
    value = f"{scheme} {token}" if scheme else token
    return {settings.external_service_auth_header: value}


def _post(url: str, payload: dict[str, Any], *, service: str | None = None) -> httpx.Response:
    settings = get_settings()
    headers = _auth_headers_for(service) if service else {}
    with httpx.Client(timeout=settings.external_service_timeout_seconds) as client:
        response = client.post(url, json=payload, headers=headers)
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        # httpx's own message is just "Client error '422 Unprocessable
        # Entity'", which says nothing about WHY. The response body is
        # where a validating service (FastAPI included) names the exact
        # field that was rejected -- without it a 422 is undebuggable, so
        # it's attached here and ends up stored on the job row.
        detail = (response.text or "").strip()
        if len(detail) > 1000:
            detail = detail[:1000] + "…"
        raise httpx.HTTPStatusError(
            f"{exc} -- response body: {detail or '(empty)'}",
            request=exc.request, response=exc.response,
        ) from exc
    return response


def _record_jobs(
    session: Session, *, service: str, job_id: str, complaint_id: uuid.UUID,
    targets: list[InvestigationTarget], status: str, error_message: str | None = None,
) -> list[ExternalProcessingJob]:
    jobs = []
    for target in targets:
        job = ExternalProcessingJob(
            service=service, job_id=job_id, complaint_id=complaint_id,
            investigation_target_id=target.id, url=target.target_url or target.target_name,
            status=status, error_message=error_message,
        )
        session.add(job)
        jobs.append(job)
    session.flush()
    return jobs


def dispatch_telegram_targets(
    session: Session, complaint: Complaint, targets: list[InvestigationTarget],
) -> list[ExternalProcessingJob]:
    """Submit every Telegram channel on this complaint to the crawler.

    Their API is POLL-based, not callback-based: this queues the channels
    and gets a 202 back, and results are collected later by
    telegram_poll_service. One tracked job row per Work Item is still
    created so each channel is followed independently -- those rows are
    just advanced by polling rather than by an incoming callback.

    Their `complaint_number` is an INTEGER; ours is "194-2026". Agreed
    convention with their team: drop the year. A complaint number with no
    leading digits cannot be represented at all, so it is refused up
    front rather than submitted under a number whose results could never
    be fetched back.
    """

    if not targets:
        return []

    from app.modules.ingestion import telegram_crawler_client as crawler

    settings = get_settings()
    if not settings.telegram_scraper_base_url:
        raise ServiceNotConfiguredError(
            "CMS_TELEGRAM_SCRAPER_BASE_URL is not set -- cannot submit to the Telegram crawler."
        )

    number_int = crawler.complaint_number_to_int(complaint.complaint_number)
    if number_int is None:
        raise ServiceNotConfiguredError(
            f"Complaint number {complaint.complaint_number!r} has no leading number, so it cannot be "
            "submitted to the Telegram crawler (their API keys everything on an integer)."
        )

    # Their API has no per-job id -- the complaint number IS the handle
    # for everything afterwards -- so that is what the row records, while
    # keeping the (service, job_id, target_id) shape used elsewhere.
    job_id = f"tg-complaint-{number_int}"
    channels = [t.target_url or t.target_name for t in targets]

    try:
        crawler.submit_complaint(
            number_int, channels,
            note=f"Filed via OG-PRATS complaint {complaint.complaint_number}.",
        )
    except Exception as exc:  # noqa: BLE001 -- a transport/API failure fails only this complaint's submission
        logger.warning("telegram_crawler_dispatch_failed complaint=%s error=%s", complaint.complaint_number, exc)
        return _record_jobs(
            session, service=SERVICE_TELEGRAM_SCRAPER, job_id=job_id, complaint_id=complaint.id,
            targets=targets, status=STATUS_DISPATCH_FAILED, error_message=str(exc),
        )

    return _record_jobs(
        session, service=SERVICE_TELEGRAM_SCRAPER, job_id=job_id, complaint_id=complaint.id,
        targets=targets, status=STATUS_ACCEPTED,
    )


def dispatch_website_target(
    session: Session, complaint: Complaint, target: InvestigationTarget,
) -> list[ExternalProcessingJob]:
    """A website goes to BOTH the Web Scraper and the Web Investigator as
    two completely separate jobs (protocol sections 9-12) -- they are
    dispatched independently, tracked independently, and one failing has
    no effect on the other."""

    jobs: list[ExternalProcessingJob] = []
    for service, prefix in ((SERVICE_WEB_SCRAPER, "web-scrape"), (SERVICE_WEB_INVESTIGATOR, "web-investigate")):
        # A website may legitimately be sent to only ONE of these (both
        # may even be the same upstream service). An unconfigured service
        # is skipped rather than aborting the whole dispatch, so having
        # just one of them set up still works.
        try:
            submit_url = _submit_url_for(service)
        except ServiceNotConfiguredError:
            logger.info("%s not configured -- skipping for target %s", service, target.id)
            continue

        job_id = f"{prefix}-{uuid.uuid4()}"
        # Matches the Web Investigation Framework's own
        # ExternalInvestigationJobRequest schema exactly: the URL field is
        # named `target` (not `url`), and `authorized` is REQUIRED -- a
        # request without it is rejected 422 before any work starts.
        # No callback_url is sent because their schema doesn't accept one:
        # they hold our callback address in their own configuration.
        payload = _build_web_payload(
            job_id, complaint, str(target.id), target.target_url or target.target_name,
        )
        try:
            _post(submit_url, payload, service=service)
        except Exception as exc:  # noqa: BLE001 -- one service failing must never stop the other
            logger.warning("%s_dispatch_failed target=%s error=%s", service, target.id, exc)
            jobs += _record_jobs(
                session, service=service, job_id=job_id, complaint_id=complaint.id,
                targets=[target], status=STATUS_DISPATCH_FAILED, error_message=str(exc),
            )
            continue
        jobs += _record_jobs(
            session, service=service, job_id=job_id, complaint_id=complaint.id,
            targets=[target], status=STATUS_ACCEPTED,
        )
    return jobs


def _build_web_payload(job_id: str, complaint: Complaint, target_id: str, url: str) -> dict[str, Any]:
    """The Web Investigation Framework's ExternalInvestigationJobRequest.

    Deliberately the ONE place this payload is built, used by both the
    initial dispatch and retry. They were previously built separately and
    silently drifted apart -- the fix to the real contract landed on
    dispatch only, so every retry kept sending the old shape and failed
    422 forever. A single builder makes that class of bug impossible.

    `target` (not `url`) and `authorized` are both REQUIRED by their
    schema; no callback_url is sent because their schema doesn't accept
    one -- they hold our callback address in their own configuration.
    """

    return {
        "job_id": job_id,
        "complaint_id": complaint.complaint_number,
        "target_id": target_id,
        "target": url,
        "authorized": get_settings().external_investigation_authorized,
    }


def _build_telegram_payload(
    job_id: str, complaint: Complaint, targets: list[tuple[str, str]], callback_url: str,
) -> dict[str, Any]:
    """The batched Telegram scraper request. `targets` is a list of
    (target_id, url) so the scraper can echo the right target_id back per
    URL instead of the Core App guessing from a filename."""

    return {
        "job_id": job_id,
        "complaint_id": complaint.complaint_number,
        "urls": [url for _tid, url in targets],
        "callback_url": callback_url,
        "targets": [{"target_id": tid, "url": url} for tid, url in targets],
    }


def retry_job(session: Session, job: ExternalProcessingJob) -> ExternalProcessingJob:
    """Re-dispatch ONE failed target to the same service it failed on.

    A NEW job_id is issued rather than reusing the old one: the previous
    job_id may still be live on the service's side, and reusing it would
    collide with the (service, job_id, target_id) uniqueness that makes
    duplicate-callback protection work -- a late callback from the
    original attempt would be indistinguishable from the retry's.

    Only a genuinely finished-unsuccessfully job can be retried. Retrying
    something still in flight would leave two live jobs racing to write
    the same target's result, so that's refused rather than allowed.
    """

    if job.status not in (STATUS_FAILED, STATUS_DISPATCH_FAILED):
        raise ValueError(
            f"Only a failed job can be retried (this one is '{job.status}')."
        )

    complaint = session.get(Complaint, job.complaint_id)
    target = session.get(InvestigationTarget, job.investigation_target_id)
    if complaint is None or target is None:
        raise ValueError("The complaint or work item for this job no longer exists.")

    new_job_id = f"retry-{uuid.uuid4()}"
    callback_url = _callback_url_for(job.service)

    if job.service == SERVICE_TELEGRAM_SCRAPER:
        payload = _build_telegram_payload(
            new_job_id, complaint, [(str(target.id), job.url)], callback_url,
        )
    else:
        payload = _build_web_payload(new_job_id, complaint, str(target.id), job.url)

    # Reuses the SAME row rather than creating a second one, so a target
    # never accumulates a pile of historical rows and the UI keeps
    # showing exactly one status per (target, service).
    #
    # The OLD job_id is kept in previous_job_ids: the service may still
    # deliver a callback for the original attempt (it was already queued
    # on their side when we retried), and that callback quite correctly
    # quotes the id we first gave them. Without this the row's job_id has
    # already been overwritten, find_job can't match it, and a perfectly
    # good result is rejected 404 and lost.
    prior_ids = [i for i in (job.previous_job_ids or "").split(",") if i]
    if job.job_id and job.job_id not in prior_ids:
        prior_ids.append(job.job_id)
    job.previous_job_ids = ",".join(prior_ids[-10:])  # bounded -- only recent attempts can still be in flight

    job.job_id = new_job_id
    job.error_message = None
    job.completed_at = None
    job.report_file_path = None
    job.report_file_name = None
    job.dispatched_at = dt.datetime.now(dt.timezone.utc)

    try:
        _post(_submit_url_for(job.service), payload, service=job.service)
    except Exception as exc:  # noqa: BLE001 -- a failed retry is recorded, not raised at the caller
        logger.warning("%s_retry_dispatch_failed target=%s error=%s", job.service, target.id, exc)
        job.status = STATUS_DISPATCH_FAILED
        job.error_message = str(exc)
        session.commit()
        return job

    job.status = STATUS_ACCEPTED
    session.commit()
    return job


def dispatch_complaint(session: Session, complaint_id: uuid.UUID) -> dict[str, int]:
    """Dispatch every eligible Work Item on a complaint to its correct
    service(s). Telegram targets go out as one batch; each website target
    goes to two services. Returns a per-service count of jobs created."""

    complaint = session.get(Complaint, complaint_id)
    if complaint is None:
        raise ValueError(f"Complaint {complaint_id} not found.")

    targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.complaint_id == complaint_id,
            InvestigationTarget.deleted_at.is_(None),
        )
    ).all()

    telegram_targets = [t for t in targets if t.platform == "telegram" and (t.target_url or t.target_name)]
    website_targets = [t for t in targets if t.platform == "website" and (t.target_url or t.target_name)]

    created: list[ExternalProcessingJob] = []
    created += dispatch_telegram_targets(session, complaint, telegram_targets)
    for target in website_targets:
        created += dispatch_website_target(session, complaint, target)

    session.commit()

    counts: dict[str, int] = {}
    for job in created:
        counts[job.service] = counts.get(job.service, 0) + 1
    return counts
