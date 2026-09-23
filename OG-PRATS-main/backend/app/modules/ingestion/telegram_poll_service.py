"""Collects Telegram results by polling.

The Telegram crawler never calls us back. Their API has no separate
status endpoint -- re-submitting the SAME complaint_number + channels is
how status is checked (already-queued channels come back as
"already_present" with their current state), so this module re-POSTs
via submit_complaint rather than hitting a dedicated status endpoint.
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

_DONE_STATES = {"done", "completed", "complete", "reported", "ready", "fetched", "read", "queued"}
_FAILED_STATES = {"failed", "error", "rejected", "unavailable", "dead", "not_found"}


def _channel_matches(row: dict[str, Any], submitted_url: str) -> bool:
    from app.modules.historical_migration.normalization import normalize_indicator

    ours = normalize_indicator("telegram", submitted_url)
    for key in ("raw", "input", "submitted", "channel", "handle", "target", "url", "username", "name", "alias"):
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
    """Advance every outstanding Telegram job on one complaint."""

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
        result = crawler.submit_complaint(
            number_int, [job.url for job in open_jobs], received_date=complaint.received_date,
        )
    except crawler.TelegramAuthError:
        logger.error("telegram_poll_auth_failed complaint=%s -- token likely expired", complaint.complaint_number)
        return {"checked": 0, "completed": 0, "failed": 0}
    except Exception as exc:  # noqa: BLE001 -- an unreachable crawler is transient; leave jobs open to retry
        logger.warning("telegram_poll_failed complaint=%s error=%s", complaint.complaint_number, exc)
        return {"checked": 0, "completed": 0, "failed": 0}

    rows = [r for r in result.get("targets", []) if isinstance(r, dict)]
    summary = {"checked": len(open_jobs), "completed": 0, "failed": 0}

    for job in open_jobs:
        row = next((r for r in rows if _channel_matches(r, job.url)), None)
        if row is None:
            continue

        state = _state_of(row)
        if state in _FAILED_STATES:
            job.status = STATUS_FAILED
            job.error_message = str(row.get("reason") or f"Crawler reported '{state}'.")
            job.completed_at = dt.datetime.now(dt.timezone.utc)
            summary["failed"] += 1
            continue

        channel_id = _channel_id_of(row)
        if channel_id is None:
            continue  # ready but unidentifiable -- can't fetch its report yet

        try:
            html = crawler.fetch_channel_report(number_int, channel_id)
        except crawler.TelegramNotReadyError:
            continue  # genuinely not ready yet -- try again next cycle
        except crawler.TelegramAuthError:
            logger.error("telegram_report_auth_failed complaint=%s channel=%s", number_int, channel_id)
            continue
        except Exception as exc:  # noqa: BLE001
            logger.warning("telegram_report_fetch_failed complaint=%s channel=%s: %s", number_int, channel_id, exc)
            continue

        _store_report(job, html, channel_id)
        summary["completed"] += 1

    session.commit()

    from app.modules.ingestion.callback_service import _notify_job_finished

    for job in open_jobs:
        if job.status in (STATUS_COMPLETED, STATUS_FAILED):
            _notify_job_finished(session, job)

    return summary


def _store_report(job: ExternalProcessingJob, html: str, channel_id: str) -> None:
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