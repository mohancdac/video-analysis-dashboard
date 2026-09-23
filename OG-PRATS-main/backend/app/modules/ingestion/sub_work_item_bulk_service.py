"""Send every applicable sub-work-item of a parent to one web service.

There is NO second dispatch implementation here. Every item goes through
dispatch_service.dispatch_target_to_service -- the exact function the
single-item "Send to Web Scraper" / "Send to Web Investigator" buttons
call -- so the bulk action inherits all of its rules unchanged: the
Restricted / Explicit refusal, the unavailable-discovered-site refusal,
the commit-before-POST callback safety, and per (service, Work Item)
idempotency.

Two steps, split so the UI never freezes:

  plan_send_all      Synchronous and read-only. Decides, from each item's
                     EXISTING job state, what will be sent and what will
                     be skipped and why. Returned to the caller at once.
  execute_send_all   Runs afterwards, in the background, on its own
                     session. Dispatches only the planned items, one at a
                     time; the existing job polling shows each landing.

Duplicate protection. The plan skips anything already processing,
completed, or failed (a failed item is RETRIED through Retry, exactly as
for a single item -- Send never silently resubmits it). If two clicks
race, the underlying dispatch is still idempotent per (service, Work
Item) and the second attempt returns the existing job without POSTing.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.external_processing_job import (
    SERVICE_WEB_INVESTIGATOR,
    SERVICE_WEB_SCRAPER,
    STATUS_ACCEPTED,
    STATUS_COMPLETED,
    STATUS_PENDING,
    ExternalProcessingJob,
)
from app.models.investigation_target import InvestigationTarget

logger = logging.getLogger(__name__)

BULK_SERVICES = (SERVICE_WEB_SCRAPER, SERVICE_WEB_INVESTIGATOR)

OUTCOME_QUEUED = "queued"
OUTCOME_ALREADY_PROCESSING = "already_processing"
OUTCOME_ALREADY_COMPLETED = "already_completed"
OUTCOME_FAILED_USE_RETRY = "failed_use_retry"
OUTCOME_NOT_ELIGIBLE = "not_eligible"


def _sub_work_items(session: Session, parent_id: UUID) -> list[InvestigationTarget]:
    return list(session.scalars(
        select(InvestigationTarget)
        .where(
            InvestigationTarget.discovered_from_target_id == parent_id,
            InvestigationTarget.deleted_at.is_(None),
            # The web services only ever take website Work Items.
            InvestigationTarget.platform == "website",
        )
        .order_by(InvestigationTarget.created_at, InvestigationTarget.id)
    ).all())


def plan_send_all(session: Session, parent: InvestigationTarget, service: str) -> dict[str, Any]:
    """Decide what Send All would do, without doing any of it."""

    if service not in BULK_SERVICES:
        raise ValueError(f"Send All supports the web services only, not {service!r}.")
    if parent.discovered_from_target_id is not None:
        raise ValueError("Send All runs from a parent Work Item, not from a sub-work-item.")

    from app.modules.ingestion.dispatch_service import _discovered_site_is_live

    subs = _sub_work_items(session, parent.id)
    existing = {
        job.investigation_target_id: job
        for job in session.scalars(
            select(ExternalProcessingJob).where(
                ExternalProcessingJob.service == service,
                ExternalProcessingJob.investigation_target_id.in_([s.id for s in subs]),
            )
        ).all()
    } if subs else {}

    items = []
    for sub in subs:
        job = existing.get(sub.id)
        if job is not None and job.status in (STATUS_PENDING, STATUS_ACCEPTED):
            outcome, reason = OUTCOME_ALREADY_PROCESSING, "Already being processed."
        elif job is not None and job.status == STATUS_COMPLETED:
            outcome, reason = OUTCOME_ALREADY_COMPLETED, "Already has a completed report."
        elif job is not None:
            outcome, reason = OUTCOME_FAILED_USE_RETRY, "Previous attempt failed -- use Retry on this item."
        elif parent.status == "restricted" or sub.status == "restricted":
            outcome, reason = OUTCOME_NOT_ELIGIBLE, "Restricted / Explicit."
        elif not _discovered_site_is_live(session, sub):
            outcome, reason = OUTCOME_NOT_ELIGIBLE, "Website was not reachable when checked."
        else:
            outcome, reason = OUTCOME_QUEUED, None
        items.append({
            "work_item_id": str(sub.id), "target_name": sub.target_name,
            "outcome": outcome, "reason": reason,
        })

    counts: dict[str, int] = {}
    for item in items:
        counts[item["outcome"]] = counts.get(item["outcome"], 0) + 1
    return {
        "parent_work_item_id": str(parent.id), "service": service,
        "total": len(items), "counts": counts, "items": items,
        "queued_ids": [item["work_item_id"] for item in items if item["outcome"] == OUTCOME_QUEUED],
    }


def execute_send_all(complaint_id: UUID, service: str, target_ids: list[str]) -> None:
    """Dispatch the planned items, one at a time, on a fresh session.

    Runs after the response has been sent. One item failing never stops
    the rest: a transport failure is already recorded by the existing
    dispatch as a DISPATCH_FAILED job, which the UI shows with a Retry.
    """

    from app.database.session import create_session_factory
    from app.modules.ingestion import dispatch_service

    with create_session_factory()() as session:
        complaint = session.get(Complaint, complaint_id)
        if complaint is None:
            return
        for raw_id in target_ids:
            try:
                target = session.get(InvestigationTarget, UUID(raw_id))
                if target is None or target.deleted_at is not None:
                    continue
                dispatch_service.dispatch_target_to_service(session, complaint, target, service)
                session.commit()
            except Exception as exc:  # noqa: BLE001 -- one item must never stop the batch
                session.rollback()
                logger.warning("send_all_item_failed service=%s target=%s error=%s", service, raw_id, exc)
