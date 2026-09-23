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
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.complaint import Complaint
from app.models.external_processing_job import (
    SERVICE_TELEGRAM_SCRAPER,
    SERVICE_WEB_INVESTIGATOR,
    SERVICE_WEB_SCRAPER,
    STATUS_ACCEPTED,
    STATUS_COMPLETED,
    STATUS_DISPATCH_FAILED,
    STATUS_FAILED,
    STATUS_PENDING,
    ExternalProcessingJob,
)
from app.models.investigation_target import TOP_LEVEL_ONLY, InvestigationTarget
from app.modules.ingestion.telegram_crawler_client import format_received_date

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
        detail = (response.text or "").strip()
        if len(detail) > 1000:
            detail = detail[:1000] + "…"
        raise httpx.HTTPStatusError(
            f"{exc} -- response body: {detail or '(empty)'}",
            request=exc.request, response=exc.response,
        ) from exc
    return response


def _existing_jobs_by_target(
    session: Session, *, service: str, target_ids: list[uuid.UUID],
) -> dict[uuid.UUID, ExternalProcessingJob]:
    """Every job that already exists for this service, among these
    targets. Called before dispatching anything -- a target with a row
    here is skipped entirely, at whatever status it's currently at,
    rather than re-dispatched. Re-sending an already-completed job here
    is exactly the bug this function exists to prevent: it used to reset
    a completed job's status back to "accepted", which hid an
    already-stored report behind a "Processing" badge even though the
    file itself was untouched on disk.
    """

    if not target_ids:
        return {}
    return {
        job.investigation_target_id: job
        for job in session.scalars(
            select(ExternalProcessingJob).where(
                ExternalProcessingJob.service == service,
                ExternalProcessingJob.investigation_target_id.in_(target_ids),
            )
        ).all()
    }


def _insert_job_safely(
    session: Session, *, service: str, job_id: str, complaint_id: uuid.UUID,
    target: InvestigationTarget, status: str, error_message: str | None = None,
) -> ExternalProcessingJob:
    """Insert one job row, safe against a genuine race: two requests both
    seeing "no existing job" a moment ago and both trying to create one.

    uq_external_job_service_target (one job per Work Item + service, full
    stop) means the SECOND insert is rejected by Postgres itself, not
    merely discouraged by the existence check above -- that check closes
    the common case, this closes the race a check alone can't. On that
    rejection, the just-attempted insert is rolled back via SAVEPOINT and
    the row the OTHER request created is returned instead, so the loser
    of the race gets the winner's job back rather than an error.
    """

    try:
        with session.begin_nested():
            job = ExternalProcessingJob(
                service=service, job_id=job_id, complaint_id=complaint_id,
                investigation_target_id=target.id, url=dispatch_url(target),
                status=status, error_message=error_message,
            )
            session.add(job)
            session.flush()
        return job
    except IntegrityError:
        existing = session.scalar(
            select(ExternalProcessingJob).where(
                ExternalProcessingJob.service == service,
                ExternalProcessingJob.investigation_target_id == target.id,
            )
        )
        if existing is None:
            raise  # the constraint fired for some OTHER reason -- a real error, not a race to swallow
        return existing


def dispatch_telegram_targets(
    session: Session, complaint: Complaint, targets: list[InvestigationTarget],
) -> list[ExternalProcessingJob]:
    """Submit every Telegram channel on this complaint to the crawler --
    but ONLY the ones that don't already have a job.

    A target that already has a telegram_scraper job (at ANY status --
    queued, processing, completed, or failed) is returned UNCHANGED, not
    re-submitted. This used to overwrite the existing row instead: a
    second "Send to Processing Services" click reset an already-completed
    job's status back to "accepted" and re-sent it to the crawler, which
    is exactly what hid an already-stored report behind a "Processing"
    badge. Retrying a genuinely FAILED job is a deliberate action through
    retry_job, never an accidental side-effect of dispatching again.

    Only the genuinely new channels are sent to the crawler -- not the
    whole complaint every time -- so a partially-dispatched complaint
    (some targets already queued, some newly added) submits just the new
    ones instead of resubmitting everything.
    """

    if not targets:
        return []

    existing_by_target = _existing_jobs_by_target(
        session, service=SERVICE_TELEGRAM_SCRAPER, target_ids=[t.id for t in targets],
    )
    new_targets = [t for t in targets if t.id not in existing_by_target]
    jobs: list[ExternalProcessingJob] = list(existing_by_target.values())

    if not new_targets:
        return jobs  # every target here already has a job -- nothing to dispatch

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

    # The batch job_id is deterministic per complaint (tg-complaint-<n>).
    # That's still fine under the new one-job-per-target constraint: the
    # constraint is (service, target_id), and each NEW target here gets
    # its own row with this same job_id -- nothing re-inserts for a
    # target that already has one.
    job_id = f"tg-complaint-{number_int}"
    channels = [telegram_dispatch_url(t) for t in new_targets]

    try:
        result = crawler.submit_complaint(
            number_int, channels,
            note=f"Filed via OG-PRATS complaint {complaint.complaint_number}.",
            received_date=complaint.received_date,
        )
    except Exception as exc:  # noqa: BLE001 -- a transport/API failure fails only this complaint's submission
        logger.warning("telegram_crawler_dispatch_failed complaint=%s error=%s", complaint.complaint_number, exc)
        for target in new_targets:
            jobs.append(_insert_job_safely(
                session, service=SERVICE_TELEGRAM_SCRAPER, job_id=job_id, complaint_id=complaint.id,
                target=target, status=STATUS_DISPATCH_FAILED, error_message=str(exc),
            ))
        return jobs

    by_raw = {row.get("raw"): row for row in (result or {}).get("targets", [])}
    for target in new_targets:
        url = target.target_url or target.target_name
        row = by_raw.get(url, {})
        rejected = row.get("state") == "rejected"
        jobs.append(_insert_job_safely(
            session, service=SERVICE_TELEGRAM_SCRAPER, job_id=job_id, complaint_id=complaint.id,
            target=target, status=STATUS_FAILED if rejected else STATUS_ACCEPTED,
            error_message=row.get("reason") if rejected else None,
        ))
    return jobs


_WEB_SERVICE_PREFIX = {SERVICE_WEB_SCRAPER: "web-scrape", SERVICE_WEB_INVESTIGATOR: "web-investigate"}


def dispatch_website_target_to_service(
    session: Session, complaint: Complaint, target: InvestigationTarget, service: str,
) -> ExternalProcessingJob | None:
    """Dispatch ONE website target to ONE named web service -- the
    primitive both dispatch_website_target (both services together) and
    the single-service dispatch endpoints ("Send to Web Scraper" /
    "Send to Web Investigation" as genuinely separate actions) are built
    from, so there is exactly one place this logic lives.

    Idempotent the same way every other dispatch path is: an existing job
    for (service, target) is returned unchanged, never re-submitted.
    Returns None only when the service isn't configured -- there is
    nothing to report back for that case, the caller decides how to
    surface it.
    """

    existing = _existing_jobs_by_target(session, service=service, target_ids=[target.id]).get(target.id)
    if existing is not None:
        return existing

    try:
        submit_url = _submit_url_for(service)
    except ServiceNotConfiguredError:
        logger.info("%s not configured -- skipping for target %s", service, target.id)
        return None

    job_id = f"{_WEB_SERVICE_PREFIX[service]}-{uuid.uuid4()}"
    url_value = target.target_url or target.target_name
    payload = _build_service_payload(service, job_id, complaint, str(target.id), url_value)

    # The job row must EXIST, and be COMMITTED, before the service is
    # told about the job. The old order -- POST first, insert after, and
    # the insert only visible when the whole request committed -- left a
    # window in which a fast service's callback reached OG-PRATS for a job
    # that did not exist yet. That callback was 404'd ("has no dispatched
    # web_investigator job for ..."), the result was lost, and the row
    # then committed as ACCEPTED and sat at "processing" forever. The web
    # services have no poller to recover a lost callback (the Telegram
    # path does), so the loss was permanent.
    #
    # Committing here is what makes the row visible to the callback's own
    # separate request. It is the whole point, not a side effect.
    job = _insert_job_safely(
        session, service=service, job_id=job_id, complaint_id=complaint.id,
        target=target, status=STATUS_PENDING,
    )
    if job.job_id != job_id:
        # A concurrent request won the insert and owns this dispatch --
        # its row came back instead of ours. It has POSTed (or will);
        # POSTing again would submit the site twice under a job_id no row
        # records.
        return job
    session.commit()

    try:
        _post(submit_url, payload, service=service)
    except Exception as exc:  # noqa: BLE001 -- one service failing must never stop the other
        logger.warning("%s_dispatch_failed target=%s error=%s", service, target.id, exc)
        session.refresh(job)
        if job.status == STATUS_PENDING:
            job.status = STATUS_DISPATCH_FAILED
            job.error_message = str(exc)
            session.flush()
        return job

    # Re-read before moving to ACCEPTED: the service may ALREADY have
    # called back and completed (or failed) the job in its own request
    # while the POST was still returning. Overwriting that with ACCEPTED
    # would reopen a finished job and strand it at "processing" -- the
    # very symptom this fixes.
    session.refresh(job)
    if job.status == STATUS_PENDING:
        job.status = STATUS_ACCEPTED
        session.flush()
    return job


def dispatch_website_target(
    session: Session, complaint: Complaint, target: InvestigationTarget,
) -> list[ExternalProcessingJob]:
    """A website goes to BOTH the Web Scraper and the Web Investigator as
    two completely separate jobs (protocol sections 9-12) -- they are
    dispatched independently, tracked independently, and one failing has
    no effect on the other. Built from dispatch_website_target_to_service,
    called once per service.
    """

    jobs: list[ExternalProcessingJob] = []
    for service in (SERVICE_WEB_SCRAPER, SERVICE_WEB_INVESTIGATOR):
        job = dispatch_website_target_to_service(session, complaint, target, service)
        if job is not None:
            jobs.append(job)
    return jobs


def dispatch_target_to_service(
    session: Session, complaint: Complaint, target: InvestigationTarget, service: str,
) -> ExternalProcessingJob | None:
    """Dispatch ONE Work Item to ONE named service -- the single-work-item,
    single-service primitive behind "send just this one" for any
    platform. Refuses a platform/service combination that doesn't make
    sense (a Telegram target sent to the Web Scraper, for instance)
    rather than silently doing nothing.
    """

    # Checked first: a Restricted / Explicit Work Item is refused for that
    # reason whatever service was asked for, rather than reporting an
    # incidental platform/service mismatch instead.
    _refuse_if_restricted(session, target)

    valid_services = {
        "telegram": (SERVICE_TELEGRAM_SCRAPER,),
        "website": (SERVICE_WEB_SCRAPER, SERVICE_WEB_INVESTIGATOR),
    }.get(target.platform, ())
    if service not in valid_services:
        raise ValueError(f"A {target.platform} Work Item cannot be sent to {service}.")

    # A website discovered inside a Telegram channel's evidence is only
    # ever sent once the existing website checker has found it live. The
    # UI withholds the Send control for a dead one, but the rule is
    # enforced HERE so it holds for any caller, not just the button.
    # Deliberately scoped to sub-work-items: a top-level website Work
    # Item stays manually dispatchable regardless of its check result,
    # exactly as before.
    if target.discovered_from_target_id is not None and not _discovered_site_is_live(session, target):
        raise ValueError(
            "This website was not reachable when it was checked, so it cannot be sent for investigation. "
            "Re-check it first if you believe it is back up."
        )

    if service == SERVICE_TELEGRAM_SCRAPER:
        jobs = dispatch_telegram_targets(session, complaint, [target])
        return jobs[0] if jobs else None

    return dispatch_website_target_to_service(session, complaint, target, service)

def dispatch_url(target: InvestigationTarget) -> str:
    """The URL sent to an external service for this Work Item.

    Only Telegram needs rebuilding (see telegram_dispatch_url); every
    other platform's stored URL is sent exactly as held, unchanged.
    """

    if target.platform == "telegram":
        return telegram_dispatch_url(target)
    return (target.target_url or target.target_name or "").strip()


def telegram_dispatch_url(target: InvestigationTarget) -> str:
    """The Telegram link actually sent to the scraper.

    Stored target_url is whatever was entered or extracted, and some rows
    hold malformed links -- "https://t.me/@kheloindiavideo" being the one
    that broke the scraper. A t.me PATH never carries an '@' (that is the
    web-client fragment form, web.telegram.org/k/#@name), so the scraper
    treats "@kheloindiavideo" as a channel named "@kheloindiavideo",
    fails to resolve it, and reports the whole Work Item unscrapeable.

    Rebuilt here from the canonical identity normalize_indicator already
    computes -- which strips the '@', the protocol and the domain form --
    so every stored variant converges on one correct link:

        https://t.me/@name   -> https://t.me/name
        t.me/name            -> https://t.me/name
        @name                -> https://t.me/name
        t.me/+AbCdEf         -> https://t.me/+AbCdEf   ('+' is kept: an
                                invite hash, not a username decoration)

    Display and storage are untouched -- this only fixes what goes out on
    the wire, so it repairs every existing row without a data migration.
    """

    from app.modules.historical_migration.normalization import normalize_indicator

    raw = (target.target_url or target.target_name or "").strip()
    normalized = normalize_indicator("telegram", raw)
    handle = normalized[len("telegram:"):] if normalized.startswith("telegram:") else ""
    if not handle:
        return raw  # nothing recognisable -- send it unchanged rather than send nothing
    return f"https://t.me/{handle}"


def _refuse_if_restricted(session: Session, target: InvestigationTarget) -> None:
    """Restricted / Explicit Work Items are never sent anywhere.

    Enforced in the SERVICE, not in the endpoints, so every route into
    dispatch is covered by one rule -- the Send buttons, the bulk
    complaint-wide dispatch, Retry, and anything added later.

    A Telegram parent marked restricted also blocks the websites
    discovered under it. Those sub-work-items are evidence of an explicit
    channel; they are kept and stay visible for audit, but they are not
    investigation targets and must not be crawled on the strength of a
    parent the analyst has ruled out. The check walks one level, which is
    all the hierarchy has.

    Nothing here deletes a report an earlier processing step already
    produced -- it only stops NEW work being sent.
    """

    from app.modules.complaints import status_service

    if target.status == status_service.TARGET_RESTRICTED:
        raise ValueError(
            "This Work Item is marked Restricted / Explicit and cannot be sent for processing."
        )

    if target.discovered_from_target_id is not None:
        parent = session.get(InvestigationTarget, target.discovered_from_target_id)
        if parent is not None and parent.status == status_service.TARGET_RESTRICTED:
            raise ValueError(
                "The Telegram Work Item this website was discovered under is marked "
                "Restricted / Explicit, so it cannot be sent for processing."
            )


def _discovered_site_is_live(session: Session, target: InvestigationTarget) -> bool:
    """The verdict the EXISTING website checker already recorded for this
    target -- read, never recomputed, so there is still exactly one
    availability implementation in the system.

    An absent record (checked before this existed, or the check never
    ran) is treated as live: refusing to dispatch on missing data would
    block the analyst with no way forward.
    """

    from app.models.reverification import IndicatorReverification

    record = session.scalar(
        select(IndicatorReverification).where(IndicatorReverification.target_id == target.id)
    )
    if record is None:
        return True
    return record.current_health_status != "not_available"


def dispatch_single_target(session: Session, target: InvestigationTarget) -> list[ExternalProcessingJob]:
    """Send ONE Work Item to its correct service(s), regardless of what
    else is on its complaint. A website target still goes to both
    services (section 9-12 applies per-target, not per-batch); a
    Telegram target still goes through the batched crawler API, just
    with a batch of one."""

    _refuse_if_restricted(session, target)

    complaint = session.get(Complaint, target.complaint_id)
    if complaint is None:
        raise ValueError(f"Complaint for target {target.id} not found.")

    if target.platform == "telegram":
        return dispatch_telegram_targets(session, complaint, [target])
    if target.platform == "website":
        return dispatch_website_target(session, complaint, target)
    raise ValueError(f"Platform {target.platform!r} is not dispatched to any service.")


def dispatch_complaint_service(session: Session, complaint_id: uuid.UUID, service: str) -> int:
    """Dispatch every eligible Work Item on this complaint to ONE named
    service only -- "Send to Telegram Scraper" / "Send to Web Scraper" /
    "Send to Web Investigation" as three genuinely separate actions, not
    the platform-level "send everything applicable" dispatch_complaint_
    platform already provides.

    Returns the count of jobs NEWLY created (an already-dispatched target
    is skipped and not counted, same honesty rule as dispatch_complaint).
    """

    if service not in (SERVICE_TELEGRAM_SCRAPER, SERVICE_WEB_SCRAPER, SERVICE_WEB_INVESTIGATOR):
        raise ValueError(f"Unknown service {service!r}.")

    complaint = session.get(Complaint, complaint_id)
    if complaint is None:
        raise ValueError(f"Complaint {complaint_id} not found.")

    platform = "telegram" if service == SERVICE_TELEGRAM_SCRAPER else "website"
    targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.complaint_id == complaint_id,
            InvestigationTarget.deleted_at.is_(None),
            InvestigationTarget.platform == platform,
            InvestigationTarget.target_url.is_not(None) | InvestigationTarget.target_name.is_not(None),
            # Sub-work-items are never part of a complaint-wide or
            # platform-wide dispatch. A website discovered in a Telegram
            # channel is sent only by an explicit per-website click on
            # its own Send control -- see dispatch_target_to_service.
            TOP_LEVEL_ONLY,
            # Restricted / Explicit Work Items are filtered OUT of a bulk
            # dispatch rather than raising: one explicit target on a
            # complaint must not block the legitimate ones around it.
            InvestigationTarget.status != "restricted",
        )
    ).all()

    pre_existing_ids = {
        job.id for job in _existing_jobs_by_target(session, service=service, target_ids=[t.id for t in targets]).values()
    }

    newly_created = 0
    if service == SERVICE_TELEGRAM_SCRAPER:
        for job in dispatch_telegram_targets(session, complaint, targets):
            if job.id not in pre_existing_ids:
                newly_created += 1
    else:
        for target in targets:
            job = dispatch_website_target_to_service(session, complaint, target, service)
            if job is not None and job.id not in pre_existing_ids:
                newly_created += 1

    session.commit()
    return newly_created


def dispatch_complaint_platform(
    session: Session, complaint_id: uuid.UUID, platform: str,
) -> dict[str, int]:
    """Dispatch only ONE platform's Work Items on this complaint --
    Telegram targets as one batch, OR every website target to both
    services -- leaving the other platform's items untouched."""

    if platform not in ("telegram", "website"):
        raise ValueError(f"Unknown platform {platform!r}.")

    complaint = session.get(Complaint, complaint_id)
    if complaint is None:
        raise ValueError(f"Complaint {complaint_id} not found.")

    targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.complaint_id == complaint_id,
            InvestigationTarget.deleted_at.is_(None),
            InvestigationTarget.platform == platform,
            InvestigationTarget.target_url.is_not(None) | InvestigationTarget.target_name.is_not(None),
            # Sub-work-items are never part of a complaint-wide or
            # platform-wide dispatch. A website discovered in a Telegram
            # channel is sent only by an explicit per-website click on
            # its own Send control -- see dispatch_target_to_service.
            TOP_LEVEL_ONLY,
            # Restricted / Explicit Work Items are filtered OUT of a bulk
            # dispatch rather than raising: one explicit target on a
            # complaint must not block the legitimate ones around it.
            InvestigationTarget.status != "restricted",
        )
    ).all()

    # See dispatch_complaint for why this is captured before dispatching:
    # the counts returned must reflect what was NEWLY sent, not what
    # dispatch_telegram_targets/dispatch_website_target hand back (which
    # now includes pre-existing jobs, returned unchanged rather than
    # silently dropped).
    target_ids = [t.id for t in targets]
    services = (SERVICE_TELEGRAM_SCRAPER,) if platform == "telegram" else (SERVICE_WEB_SCRAPER, SERVICE_WEB_INVESTIGATOR)
    pre_existing_ids = {
        job.id
        for service in services
        for job in _existing_jobs_by_target(session, service=service, target_ids=target_ids).values()
    }

    created: list[ExternalProcessingJob] = []
    if platform == "telegram":
        created += dispatch_telegram_targets(session, complaint, targets)
    else:
        for target in targets:
            created += dispatch_website_target(session, complaint, target)

    session.commit()

    counts: dict[str, int] = {}
    for job in created:
        if job.id in pre_existing_ids:
            continue
        counts[job.service] = counts.get(job.service, 0) + 1
    return counts


#: The key the Web Investigator receives the complaint's received date
#: under. Its own constant (rather than reusing the Telegram one) so the
#: two services' field names can diverge without either affecting the other.
WEB_INVESTIGATOR_DATE_FIELD = "complaint_date"


def _build_service_payload(service: str, job_id: str, complaint: Complaint, target_id: str, url: str) -> dict[str, Any]:
    """The request body for ONE web service.

    The two web services have genuinely DIFFERENT contracts -- the Web
    Scraper takes `target` + `authorized` + `target_id`, the Web
    Investigator takes `url` + `callback_url` + `complaint_date` and
    ignores the rest. This
    is the single place that difference is expressed.

    Dispatch and retry both call this. They previously built their
    payloads separately, and a retry of a Web Investigator job sent the
    SCRAPER's shape -- so `url` was absent, their API had nothing to work
    with, and every retry failed 400 "No valid targets/URLs provided"
    while the first dispatch worked fine.
    """

    if service == SERVICE_WEB_SCRAPER:
        return _build_web_payload(job_id, complaint, target_id, url)
    payload = {
        "job_id": job_id,
        "complaint_number": complaint.complaint_number,
        "url": url,
        "callback_url": _callback_url_for(SERVICE_WEB_INVESTIGATOR),
    }
    # The complaint's received date, exactly as the Telegram Scraper gets
    # it: `complaint_date`, YYYY-MM-DD. Formatted by the SAME function so
    # the two services can never drift apart. Built here, in the one place
    # every Web Investigator request comes from, so the first dispatch and
    # every retry both carry it. Omitted entirely when the complaint has no
    # received date, never sent as an empty or placeholder value.
    formatted_date = format_received_date(complaint.received_date)
    if formatted_date is not None:
        payload[WEB_INVESTIGATOR_DATE_FIELD] = formatted_date
    return payload


def _build_web_payload(
    job_id: str, complaint: Complaint, target_id: str, url: str, *, include_target_id: bool = True,
) -> dict[str, Any]:
    payload = {
        "job_id": job_id,
        "complaint_id": complaint.complaint_number,
        "target": url,
        "authorized": get_settings().external_investigation_authorized,
    }
    if include_target_id:
        payload["target_id"] = target_id
    return payload


def retry_job(session: Session, job: ExternalProcessingJob) -> ExternalProcessingJob:
    """Re-dispatch ONE target to the same service, as an EXPLICIT user
    action.

    Allowed from COMPLETED as well as failed: a received report can be
    wrong, incomplete, or corrupted, and the user must be able to ask for
    a better one. That is deliberately different from normal dispatch,
    which still refuses to touch a target that already has a job -- see
    dispatch_website_target. Only a human clicking Retry gets here.

    Still refused while a previous attempt is IN FLIGHT (pending /
    accepted): two live attempts would race to write the same Work
    Item's report, and whichever callback landed second would win
    arbitrarily.

    The existing report is NOT cleared here. It stays current until a
    retry actually delivers a better one, so a retry that fails or never
    returns leaves the last good report viewable (see record_result).

    Refused outright for a Restricted / Explicit Work Item: a retry is
    still a dispatch, and "it had a job before" is not a reason to send
    an explicit target somewhere after an analyst has ruled it out.
    """

    if job.status in (STATUS_PENDING, STATUS_ACCEPTED):
        raise ValueError(
            "This job is still being processed -- wait for it to finish before retrying."
        )

    complaint = session.get(Complaint, job.complaint_id)
    target = session.get(InvestigationTarget, job.investigation_target_id)
    if complaint is None or target is None:
        raise ValueError("The complaint or work item for this job no longer exists.")

    _refuse_if_restricted(session, target)

    if job.service == SERVICE_TELEGRAM_SCRAPER:
        from app.modules.ingestion import telegram_crawler_client as crawler
        number_int = crawler.complaint_number_to_int(complaint.complaint_number)
        try:
            result = (
                crawler.submit_complaint(number_int, [job.url], received_date=complaint.received_date)
                if number_int is not None else {}
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("telegram_retry_dispatch_failed target=%s error=%s", target.id, exc)
            job.status = STATUS_DISPATCH_FAILED
            job.error_message = str(exc)
            job.dispatched_at = dt.datetime.now(dt.timezone.utc)
            session.commit()
            return job
        row = next((r for r in result.get("targets", []) if r.get("raw") == job.url), {})
        job.status = STATUS_FAILED if row.get("state") == "rejected" else STATUS_ACCEPTED
        job.error_message = row.get("reason")
        # job_id is deterministic (tg-complaint-<n>) and stays the SAME
        # on retry -- unlike the web services below, there is no new id
        # to mint, so previous_job_ids/job_id are left untouched.
    else:
        new_job_id = f"retry-{uuid.uuid4()}"
        payload = _build_service_payload(job.service, new_job_id, complaint, str(target.id), job.url)
        try:
            _post(_submit_url_for(job.service), payload, service=job.service)
        except Exception as exc:  # noqa: BLE001
            logger.warning("%s_retry_dispatch_failed target=%s error=%s", job.service, target.id, exc)
            job.status = STATUS_DISPATCH_FAILED
            job.error_message = str(exc)
            job.dispatched_at = dt.datetime.now(dt.timezone.utc)
            session.commit()
            return job

        prior_ids = [i for i in (job.previous_job_ids or "").split(",") if i]
        if job.job_id and job.job_id not in prior_ids:
            prior_ids.append(job.job_id)
        job.previous_job_ids = ",".join(prior_ids[-10:])
        job.job_id = new_job_id
        job.status = STATUS_ACCEPTED
        # The old failure reason belongs to the attempt just superseded --
        # leaving it in place would show "site unreachable" next to a
        # fresh "Processing" badge, which reads as if the retry itself
        # already failed.
        job.error_message = None

    # A new attempt is now in flight. record_result uses this to tell a
    # RETRY RESULT (attempt 2 delivering a replacement) apart from a
    # DUPLICATE CALLBACK for the report already stored -- the first must
    # replace, the second must be ignored.
    job.attempt_number = (job.attempt_number or 1) + 1

    # The CURRENT report is deliberately left in place. Clearing it here
    # would destroy a perfectly good report the moment Retry is clicked,
    # so a retry that fails -- or never returns -- would leave the Work
    # Item with nothing viewable. The replacement happens only when a
    # retry actually delivers a better report (see record_result), which
    # is also where the outgoing one is archived.
    #
    # completed_at is likewise kept: it describes the report still being
    # shown, not the attempt now in flight.
    job.dispatched_at = dt.datetime.now(dt.timezone.utc)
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
            # Websites discovered inside a Telegram channel's evidence are
            # sub-work-items and are never swept up by "Send to Processing
            # Services" -- each is sent individually, by an explicit click.
            TOP_LEVEL_ONLY,
            # Restricted / Explicit Work Items are skipped, never raised on:
            # one explicit target must not block the rest of the complaint.
            InvestigationTarget.status != "restricted",
        )
    ).all()

    telegram_targets = [t for t in targets if t.platform == "telegram" and (t.target_url or t.target_name)]
    website_targets = [t for t in targets if t.platform == "website" and (t.target_url or t.target_name)]

    # Captured BEFORE dispatching: dispatch_telegram_targets and
    # dispatch_website_target now return an EXISTING job unchanged rather
    # than skipping it silently, so the raw result mixes genuinely new
    # jobs with ones that were already there. Diffing against this set is
    # what keeps the returned counts honest -- a duplicate "Send to
    # Processing Services" click must report 0 newly sent, not the same
    # counts as the first click.
    all_target_ids = [t.id for t in telegram_targets] + [t.id for t in website_targets]
    pre_existing_ids = {
        job.id
        for service in (SERVICE_TELEGRAM_SCRAPER, SERVICE_WEB_SCRAPER, SERVICE_WEB_INVESTIGATOR)
        for job in _existing_jobs_by_target(session, service=service, target_ids=all_target_ids).values()
    }

    created: list[ExternalProcessingJob] = []
    created += dispatch_telegram_targets(session, complaint, telegram_targets)
    for target in website_targets:
        created += dispatch_website_target(session, complaint, target)

    session.commit()

    counts: dict[str, int] = {}
    for job in created:
        if job.id in pre_existing_ids:
            continue  # already had a job -- not newly sent, must not be counted as such
        counts[job.service] = counts.get(job.service, 0) + 1
    return counts