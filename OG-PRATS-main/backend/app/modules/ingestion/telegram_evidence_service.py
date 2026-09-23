"""Turns a Telegram channel's discovered evidence into SUB-WORK ITEMS.

    Telegram Scraper report received (channel_id known)
        |
        v
    Evidence API  ->  domains[] + urls[]
        |
        v
    normalize + dedupe (existing URL normalization -- one Indicator per
    distinct website, exactly like Bulk Add)
        |
        v
    for each distinct website:
        already covered on this complaint? -> skip, don't recreate
        else -> create it as a CHILD of the Telegram Work Item
                (discovered_from_target_id = the Telegram Work Item), and
                run the SAME resolve_new_work_item every other Work Item
                goes through (duplicate/classification logic)
        |
        v
    run the EXISTING website checker (reverification.run_initial_check)
        |
        +-- LIVE  -> recorded as live; Send buttons appear on the
        |            sub-work-item. NOTHING IS DISPATCHED HERE.
        +-- DEAD  -> recorded with its check result; no Send offered.

NOTHING IS EVER DISPATCHED AUTOMATICALLY FROM THIS MODULE. That is the
whole point of the sub-work-item model: a website mentioned in a channel
is EVIDENCE, not an accepted investigation target, and an analyst decides
per-website and per-service whether it is worth sending to the Web
Scraper and/or the Web Investigator. The earlier behaviour -- auto-
dispatching every live discovered website to both services -- turned one
Telegram channel into a dozen unrequested external jobs.

Dispatch happens only through the ordinary single-target endpoint
(POST /work-items/{target_id}/dispatch-service/{service}), driven by an
explicit click, which is already idempotent per (Work Item, service).

OG-PRATS is the only orchestrator here: the Telegram service never talks
to the website services directly, and this module never talks back to
the Telegram crawler -- it only ever creates 'website' sub-work-items,
so there is no route back to dispatch_telegram_targets and therefore no
possibility of a Telegram -> Telegram loop.

IDEMPOTENT: guarded by ExternalProcessingJob.evidence_fetched_at, checked
before calling the Evidence API at all. A duplicate Telegram callback for
an already-processed job returns immediately without a second API call,
a second batch of sub-work-items, or any dispatch. Re-running evidence
deliberately (Fetch Evidence) also never duplicates: every URL is matched
on its NORMALIZED value against what this job already recorded, and every
website against the Indicator already covering it on this complaint.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.external_processing_job import ExternalProcessingJob
from app.models.investigation_target import InvestigationTarget

logger = logging.getLogger(__name__)

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
# Their report filenames follow "complaint-<n>-channel-<channel_id>.html" --
# a reliable fallback for recovering channel_id when no dedicated field
# was sent in the callback (which is what actually happened for every
# job dispatched before this was noticed).
_FILENAME_CHANNEL_ID_RE = re.compile(r"channel[-_](\d+)", re.IGNORECASE)


def extract_channel_id_from_filename(filename: str | None) -> str | None:
    """"complaint-214-channel-4405853297.html" -> "4405853297".

    A fallback, not the primary source: a dedicated channel_id field in
    the callback is always preferred when present. This exists because
    their filenames turned out to encode it reliably even on callbacks
    that never included the field.
    """

    if not filename:
        return None
    match = _FILENAME_CHANNEL_ID_RE.search(filename)
    return match.group(1) if match else None


def _as_url(raw: str) -> str | None:
    """A bare domain ("example.com") and a full URL
    ("https://example.com/register") both represent a website -- the
    Evidence API's `domains` and `urls` lists are combined and normalized
    through the exact same path, per the spec. A bare domain is given a
    scheme so it normalizes identically to the same domain seen as a full
    URL elsewhere.
    """

    raw = (raw or "").strip()
    if not raw:
        return None
    return raw if _SCHEME_RE.match(raw) else f"https://{raw}"


def _entry_value(entry) -> str | None:
    """One entry from `domains` or `urls` -- either a plain string, or
    their real shape: an object like
    {"value": "wa.link", "mentions": 156, "first_msg": ..., "also_channels": ...}.
    Their sample response only ever showed EMPTY arrays, so a non-empty
    entry's actual shape was never seen until real data exposed it -- a
    dict entry was being str()'d whole, producing garbage like
    "https://{'value': 'wa.link', 'mentions': 156, ...}" as the "website".
    """

    if isinstance(entry, str):
        value = entry
    elif isinstance(entry, dict):
        value = entry.get("value") or entry.get("domain") or entry.get("url") or entry.get("host")
    else:
        value = None
    return value.strip() if isinstance(value, str) and value.strip() else None


def _extract_website_urls(evidence: dict) -> list[tuple[str, int | None]]:
    """Every (url, mention_count) from domains + urls, combined, in the
    order they appeared. NOT filtered here -- classification and
    filtering happen downstream so that a filtered-out URL is still
    RECORDED rather than silently dropped. Deduplication also happens
    downstream, keyed on the normalized Indicator identity."""

    entries: list[tuple[str, int | None]] = []
    for key in ("domains", "urls"):
        for entry in evidence.get(key) or []:
            value = _entry_value(entry)
            as_url = _as_url(value) if value else None
            if not as_url:
                continue
            mentions = entry.get("mentions") if isinstance(entry, dict) else None
            entries.append((as_url, mentions if isinstance(mentions, int) else None))
    return entries


def fetch_evidence_manually(session: Session, job: ExternalProcessingJob) -> dict:
    """Manual entry point for a job that COMPLETED before channel_id
    capture existed (or whose callback simply never included the field)
    -- the "Fetch Evidence" action for an already-completed Telegram job
    that has a report but never had its evidence processed.

    If the job has no channel_id on file, one is recovered from the
    stored report's own filename before giving up -- their filenames
    follow "complaint-<n>-channel-<id>.html", which turned out to encode
    it reliably even when the callback's fields didn't.

    Refuses anything that isn't a genuinely completed Telegram job: a
    failed or still-in-flight job has no report to derive evidence from,
    and any other service was never sent a channel_id in the first place.
    """

    if job.service != "telegram_scraper":
        raise ValueError("Evidence can only be fetched for a Telegram Scraper job.")
    if job.status != "completed":
        raise ValueError(f"Only a completed job has a report to derive evidence from (this one is '{job.status}').")

    if not job.channel_id:
        recovered = extract_channel_id_from_filename(job.report_file_name)
        if recovered is None:
            raise ValueError(
                "No channel_id is recorded for this job, and none could be recovered from its "
                f"report filename ({job.report_file_name!r}). Nothing to fetch evidence for."
            )
        job.channel_id = recovered
        session.commit()
        logger.info("telegram_channel_id_recovered_from_filename job=%s channel_id=%s", job.id, recovered)

    return process_telegram_evidence(session, job)


def process_telegram_evidence(session: Session, job: ExternalProcessingJob) -> dict:
    """Fetch evidence for one completed Telegram job and turn its
    discovered websites into Work Items, checking + dispatching only the
    live ones.

    Called once per job, right after a successful callback -- never
    re-entrant for the same job (see the idempotency guard below).
    Never raises: a failure here must not take down the callback that
    triggered it, since the report itself is already safely stored by
    the time this runs.
    """

    if job.evidence_fetched_at is not None:
        logger.info("telegram_evidence_already_fetched job=%s", job.id)
        return {"status": "already_fetched"}

    if not job.channel_id:
        return {"status": "no_channel_id"}

    from app.modules.ingestion import telegram_crawler_client as crawler

    try:
        evidence = crawler.fetch_channel_evidence(job.channel_id)
    except Exception as exc:  # noqa: BLE001 -- evidence fetch failing must never fail the callback that triggered it
        logger.warning("telegram_evidence_fetch_failed job=%s channel_id=%s error=%s", job.id, job.channel_id, exc)
        return {"status": "evidence_fetch_failed", "error": str(exc)}

    entries = _extract_website_urls(evidence)

    complaint = session.get(Complaint, job.complaint_id)
    source_target = session.get(InvestigationTarget, job.investigation_target_id)
    if complaint is None or source_target is None:
        return {"status": "complaint_or_target_missing"}

    summary = _record_and_process_entries(
        session, job=job, complaint=complaint, source_target=source_target, entries=entries,
    )

    job.evidence_fetched_at = dt.datetime.now(dt.timezone.utc)
    job.evidence_url_count = len(entries)
    session.commit()

    return {"status": "processed", "urls_found": len(entries), **summary}


def _record_and_process_entries(
    session: Session, *, job: ExternalProcessingJob, complaint: Complaint,
    source_target: InvestigationTarget, entries: list[tuple[str, int | None]],
) -> dict:
    """Record EVERY discovered URL, then create + check + dispatch only
    the ones that are genuine websites.

    Every URL gets a TelegramEvidenceUrl row regardless of what it turns
    out to be -- a WhatsApp or Telegram link is filtered out of
    investigation but still visible to an analyst, with the reason why.
    Only CLASSIFICATION_WEBSITE entries go on to become Work Items.
    """

    from app.models.telegram_evidence_url import CLASSIFICATION_WEBSITE, TelegramEvidenceUrl
    from app.modules.complaints.bulk_entry_service import find_or_create_indicator
    from app.modules.historical_migration.normalization import normalize_indicator
    from app.modules.ingestion.evidence_url_classifier import classify_url

    existing_rows = {
        row.normalized_value: row
        for row in session.scalars(
            select(TelegramEvidenceUrl).where(TelegramEvidenceUrl.external_job_id == job.id)
        ).all()
    }

    dispatchable: list[tuple[str, TelegramEvidenceUrl]] = []
    counts = {"website": 0, "filtered_out": 0}
    seen_normalized: set[str] = set()

    for url, mentions in entries:
        classification, is_dispatchable, skip_reason = classify_url(url)
        normalized = normalize_indicator("website", url) if is_dispatchable else url.lower()
        if normalized in seen_normalized:
            continue  # the same website mentioned twice is one record
        seen_normalized.add(normalized)

        row = existing_rows.get(normalized)
        if row is None:
            row = TelegramEvidenceUrl(
                external_job_id=job.id, complaint_id=complaint.id,
                # The parent Work Item -- the Telegram channel this link
                # was found in. Required on every discovered link.
                parent_work_item_id=job.investigation_target_id,
                raw_value=url, normalized_value=normalized,
            )
            session.add(row)
        row.classification = classification
        row.is_dispatchable = is_dispatchable
        row.skip_reason = skip_reason
        row.mention_count = mentions

        if is_dispatchable:
            counts["website"] += 1
            dispatchable.append((url, row))
        else:
            counts["filtered_out"] += 1

    session.flush()

    created, already_existing, live, dead = _create_and_check_websites(
        session, parent_target=source_target, complaint=complaint, dispatchable=dispatchable,
    )
    return {
        "websites": counts["website"], "filtered_out": counts["filtered_out"],
        "created": len(created), "already_existing": already_existing,
        "live": len(live), "dead": len(dead),
    }


def _create_and_check_websites(
    session: Session, *, complaint: Complaint, parent_target: InvestigationTarget,
    dispatchable: list[tuple[str, object]],
) -> tuple[list[InvestigationTarget], int, list[InvestigationTarget], list[InvestigationTarget]]:
    """Create each discovered website as a SUB-WORK ITEM of the Telegram
    Work Item, then check availability. Never dispatches."""

    from app.modules.complaints.bulk_entry_service import find_or_create_indicator
    from app.modules.complaints.repository import _recompute_complaint_status
    from app.modules.resolution.new_work_item_resolution import resolve_new_work_item

    # Same same-complaint existence check Bulk Add already uses: a
    # website already covered on THIS complaint -- whether as a top-level
    # Work Item or as a sub-work-item of this or another Telegram Work
    # Item -- is never recreated. This is what makes re-running evidence
    # idempotent at the Work Item level, not just at the URL-record level.
    existing_indicator_ids: set = set(
        session.scalars(
            select(InvestigationTarget.indicator_id).where(
                InvestigationTarget.complaint_id == complaint.id,
                InvestigationTarget.deleted_at.is_(None),
                InvestigationTarget.indicator_id.is_not(None),
            )
        ).all()
    )

    created: list[InvestigationTarget] = []
    already_existing = 0
    seen_this_batch: set = set()

    for url, record in dispatchable:
        indicator = find_or_create_indicator(session, "website", url)
        if indicator.id in existing_indicator_ids or indicator.id in seen_this_batch:
            already_existing += 1
            # Point the record at the Work Item that ALREADY covers this
            # website, so the UI can still link to it -- "already existed"
            # is a different outcome from "filtered out", and both need
            # to be distinguishable from "became a new Work Item".
            existing_target = session.scalar(
                select(InvestigationTarget).where(
                    InvestigationTarget.complaint_id == complaint.id,
                    InvestigationTarget.indicator_id == indicator.id,
                    InvestigationTarget.deleted_at.is_(None),
                )
            )
            if existing_target is not None:
                record.investigation_target_id = existing_target.id
                record.indicator_id = existing_target.indicator_id
                record.skip_reason = "Already a Work Item on this complaint."
            continue
        seen_this_batch.add(indicator.id)

        target_name = urlparse(url).netloc or url
        target = InvestigationTarget(
            complaint_id=complaint.id, platform="website", target_name=target_name,
            target_url=url, status="pending", indicator_id=indicator.id,
            classification_source="auto", discovered_from_target_id=parent_target.id,
        )
        session.add(target)
        session.flush()
        resolve_new_work_item(session, target)
        record.investigation_target_id = target.id
        record.indicator_id = target.indicator_id
        created.append(target)

    session.flush()

    live: list[InvestigationTarget] = []
    dead: list[InvestigationTarget] = []
    for target in created:
        if _check_availability(session, target):
            live.append(target)
        else:
            dead.append(target)

    _recompute_complaint_status(session, complaint)
    session.commit()
    return created, already_existing, live, dead


def _check_availability(session: Session, target: InvestigationTarget) -> bool:
    """The EXISTING website checker, reused exactly as the initial-add
    path already uses it -- not a second implementation.

    CHECKS ONLY. It deliberately does not dispatch, and deliberately does
    not write a placeholder "Skipped -- Website Unavailable" job row for
    an unreachable site.

    Those placeholder rows existed to explain why an AUTOMATIC dispatch
    hadn't happened. Now that nothing is ever dispatched automatically,
    they would be actively misleading: the Integration cell would show a
    terminal "Skipped" badge for a website that was simply never sent,
    and the analyst's Send buttons would be replaced by a status implying
    the decision had already been made for them.

    The unreachable website is still KEPT -- as a sub-work-item with its
    recorded check result -- so the analyst can see that the channel
    mentioned it and that it was dead when checked.

    Returns True if the checker reported the site live.
    """

    from app.modules.reverification.engine import run_initial_check

    result = run_initial_check(session, target.id)
    return result.get("health_status") == "available"
