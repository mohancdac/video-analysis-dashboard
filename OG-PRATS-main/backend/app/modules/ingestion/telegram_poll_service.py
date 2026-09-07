"""Collects Telegram results by polling.

The Telegram crawler never calls us back, so this is what advances its
job rows: for each complaint with Telegram work still outstanding, ask
where its channels have got to, and pull the report for any that are
ready.

RESPONSE-SHAPE CAVEAT: their published collection documents what these
endpoints MEAN but not their exact JSON field names, and their host isn't
reachable from here to sample a real one. So the readers below accept
several plausible spellings rather than guessing one and failing
silently on all the others. `_extract_channels` and `_channel_matches`
are the two places to adjust once a real response has been seen -- the
rest of the flow doesn't depend on the naming.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.complaint import Complaint
from app.models.external_processing_job import (
    SERVICE_TELEGRAM_SCRAPER,
    STATUS_ACCEPTED,
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_PENDING,
    ExternalProcessingJob,
)
from app.modules.ingestion import telegram_crawler_client as crawler

logger = logging.getLogger(__name__)

# States their API may report per channel. Anything not recognised is
# left alone rather than guessed at -- a job that stays "processing" is
# recoverable, one wrongly marked failed needs a human to notice.
_DONE_STATES = {"done", "completed", "complete", "reported", "ready", "fetched", "read"}
_FAILED_STATES = {"failed", "error", "rejected", "unavailable", "dead", "not_found"}


def _extract_channels(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The per-channel list out of a complaint response, whatever it's
    called. Their docs describe "every channel named, and where each has
    got to" alongside a `counts` block."""

    for key in ("channels", "targets", "items", "results"):
        value = payload.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
    return []


def _channel_matches(row: dict[str, Any], submitted_url: str) -> bool:
    """Whether this response row is the channel we submitted.

    Matched on the value WE sent, since that's the only identifier shared
    by both sides at submit time -- their channel_id is assigned by them
    and unknown to us until it appears here. Compared on the trailing
    handle so t.me/foo, @foo and telegram.me/foo all match, which is the
    same normalisation duplicate detection already uses.
    """

    from app.modules.historical_migration.normalization import normalize_indicator

    ours = normalize_indicator("telegram", submitted_url)
    for key in ("input", "submitted", "channel", "handle", "target", "url", "username", "name", "alias"):
        value = row.get(key)
        if isinstance(value, str) and value and normalize_indicator("telegram", value) == ours:
            return True
    return False


def _channel_id_of(row: dict[str, Any]) -> str | None:
    for key in ("channel_id", "id", "tg_id", "telegram_id"):
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    return None


def _state_of(row: dict[str, Any]) -> str:
    for key in ("state", "status", "stage"):
        value = row.get(key)
        if isinstance(value, str) and value:
            return value.strip().lower()
    return ""


def poll_complaint(session: Session, complaint_id: UUID) -> dict[str, int]:
    """Advance every outstanding Telegram job on one complaint.

    Only touches jobs that are still open -- a completed one is never
    re-fetched, so re-polling is safe and cheap.
    """

    complaint = session.get(Complaint, complaint_id)
    if complaint is None:
        return {"checked": 0, "completed": 0, "failed": 0}

    open_jobs = list(session.scalars(
        select(ExternalProcessingJob).where(
            ExternalProcessingJob.complaint_id == complaint_id,
            ExternalProcessingJob.service == SERVICE_TELEGRAM_SCRAPER,
            ExternalProcessingJob.status.in_([STATUS_PENDING, STATUS_ACCEPTED]),
        )
    ).all())
    if not open_jobs:
        return {"checked": 0, "completed": 0, "failed": 0}

    number_int = crawler.complaint_number_to_int(complaint.complaint_number)
    if number_int is None:
        return {"checked": 0, "completed": 0, "failed": 0}

    try:
        payload = crawler.fetch_complaint_state(number_int)
    except Exception as exc:  # noqa: BLE001 -- an unreachable crawler is transient; leave jobs open to retry
        logger.warning("telegram_poll_failed complaint=%s error=%s", complaint.complaint_number, exc)
        return {"checked": 0, "completed": 0, "failed": 0}

    rows = _extract_channels(payload)
    summary = {"checked": len(open_jobs), "completed": 0, "failed": 0}

    for job in open_jobs:
        row = next((r for r in rows if _channel_matches(r, job.url)), None)
        if row is None:
            continue  # not reported on yet, or a naming difference -- left open rather than failed

        state = _state_of(row)
        if state in _FAILED_STATES:
            job.status = STATUS_FAILED
            job.error_message = str(row.get("error") or row.get("reason") or f"Crawler reported '{state}'.")
            job.completed_at = dt.datetime.now(dt.timezone.utc)
            summary["failed"] += 1
            continue

        if state not in _DONE_STATES:
            continue  # still queued or in progress

        channel_id = _channel_id_of(row)
        if channel_id is None:
            continue  # ready but unidentifiable -- can't fetch its report, so leave it open

        try:
            html = crawler.fetch_channel_report(number_int, channel_id)
        except Exception as exc:  # noqa: BLE001 -- a 409 here means "not read yet"; stay open and try again
            logger.info("telegram_report_not_ready complaint=%s channel=%s: %s", number_int, channel_id, exc)
            continue

        _store_report(job, html, channel_id)
        summary["completed"] += 1

    session.commit()

    # Notify through the same path the callback services use -- one
    # notification concept for all of them, never a Telegram-specific one.
    from app.modules.ingestion.callback_service import _notify_job_finished

    for job in open_jobs:
        if job.status in (STATUS_COMPLETED, STATUS_FAILED):
            _notify_job_finished(session, job)

    return summary


def _store_report(job: ExternalProcessingJob, html: str, channel_id: str) -> None:
    """Their report is HTML, not the DOCX the web services return. Stored
    as .html and served with its own content type -- converting it would
    add a failure mode and lose the contact sheet their docs describe."""

    from pathlib import Path

    settings = get_settings()
    output_dir = Path(settings.storage_root) / "external_reports" / job.service
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{job.id}_channel_{channel_id}.html"
    path.write_text(html, encoding="utf-8")

    job.report_file_path = str(path)
    job.report_file_name = f"telegram_channel_{channel_id}.html"
    job.status = STATUS_COMPLETED
    job.error_message = None
    job.completed_at = dt.datetime.now(dt.timezone.utc)


def poll_all_open(session: Session) -> dict[str, int]:
    """Every complaint with outstanding Telegram work. This is what a
    scheduled poll calls."""

    complaint_ids = list(session.scalars(
        select(ExternalProcessingJob.complaint_id).where(
            ExternalProcessingJob.service == SERVICE_TELEGRAM_SCRAPER,
            ExternalProcessingJob.status.in_([STATUS_PENDING, STATUS_ACCEPTED]),
        ).distinct()
    ).all())

    totals = {"complaints": len(complaint_ids), "checked": 0, "completed": 0, "failed": 0}
    for complaint_id in complaint_ids:
        result = poll_complaint(session, complaint_id)
        totals["checked"] += result["checked"]
        totals["completed"] += result["completed"]
        totals["failed"] += result["failed"]
    return totals
