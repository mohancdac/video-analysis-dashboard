"""Merge a parent Work Item's sub-work-item reports into one final report.

INDIVIDUAL REPORTS ARE NEVER TOUCHED. Each sub-work-item's report lives on
its external_processing_jobs row (report_file_path). This module only READS
those rows and files -- it never writes to them, never moves or deletes a
file, and stores the merged result as a separate file plus a separate
final_reports row. Deleting or regenerating a final report cannot affect a
single individual report.

WHAT IS MERGED. For every live sub-work-item of the parent (and ONLY that
parent -- jobs are selected by the parent's own sub-work-item ids, so a
report from another Work Item can never leak in), each Web Scraper / Web
Investigator job that is COMPLETED and has a report file actually on disk.
Anything else is reported as unavailable with its real state -- never
included, and never replaced by a placeholder.

IDEMPOTENT. The exact input set (which jobs, which report attempt of each)
is fingerprinted. Regenerating with an unchanged set returns the existing
latest version; only a genuinely changed set -- a new report, or a retry
that replaced one -- produces a new version.

TEMPLATE. Deliberately plain for now: each report in turn, under its
sub-work-item. The final template, and appending to the Telegram report,
are separate work.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import logging
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.external_processing_job import (
    SERVICE_WEB_INVESTIGATOR,
    SERVICE_WEB_SCRAPER,
    STATUS_ACCEPTED,
    STATUS_COMPLETED,
    STATUS_PENDING,
    ExternalProcessingJob,
)
from app.models.final_report import FinalReport
from app.models.investigation_target import InvestigationTarget
from app.modules.ingestion.combined_report_service import _document, _render_job_report

logger = logging.getLogger(__name__)

#: The web services whose sub-work-item reports are merged. Order is the
#: order they appear under each sub-work-item.
MERGED_SERVICES = (SERVICE_WEB_INVESTIGATOR, SERVICE_WEB_SCRAPER)
_SERVICE_TITLES = {SERVICE_WEB_INVESTIGATOR: "Web Investigator", SERVICE_WEB_SCRAPER: "Web Scraper"}

# Availability states, as the spec distinguishes them.
AVAILABILITY_NO_REPORT = "no_report"
AVAILABILITY_PROCESSING = "processing"
AVAILABILITY_FAILED = "failed"
AVAILABILITY_AVAILABLE = "available"


class FinalReportError(ValueError):
    """A final-report request that cannot be satisfied."""


def _sub_work_items(session: Session, parent_id: UUID) -> list[InvestigationTarget]:
    return list(session.scalars(
        select(InvestigationTarget)
        .where(
            InvestigationTarget.discovered_from_target_id == parent_id,
            InvestigationTarget.deleted_at.is_(None),
        )
        .order_by(InvestigationTarget.created_at, InvestigationTarget.id)
    ).all())


def _availability(job: ExternalProcessingJob | None) -> str:
    """One job's report state. A report counts as AVAILABLE only when the
    job completed AND its file is genuinely on disk -- a completed row
    whose file has gone missing is not a report."""

    if job is None:
        return AVAILABILITY_NO_REPORT
    if job.status in (STATUS_PENDING, STATUS_ACCEPTED):
        return AVAILABILITY_PROCESSING
    if job.status == STATUS_COMPLETED:
        if job.report_file_path and Path(job.report_file_path).is_file():
            return AVAILABILITY_AVAILABLE
        return AVAILABILITY_NO_REPORT
    return AVAILABILITY_FAILED  # failed / dispatch_failed / skipped_*


def report_availability(session: Session, parent: InvestigationTarget) -> dict[str, Any]:
    """Per sub-work-item, per service: what exists and what does not. Two
    queries regardless of how many sub-work-items there are."""

    subs = _sub_work_items(session, parent.id)
    jobs = {}
    if subs:
        for job in session.scalars(
            select(ExternalProcessingJob).where(
                ExternalProcessingJob.investigation_target_id.in_([s.id for s in subs]),
                ExternalProcessingJob.service.in_(MERGED_SERVICES),
            )
        ).all():
            jobs[(job.investigation_target_id, job.service)] = job

    items = []
    available_jobs: list[ExternalProcessingJob] = []
    for sub in subs:
        services = {}
        for service in MERGED_SERVICES:
            job = jobs.get((sub.id, service))
            state = _availability(job)
            services[service] = {"state": state, "job_id": str(job.id) if job else None}
            if state == AVAILABILITY_AVAILABLE:
                available_jobs.append(job)
        items.append({
            "work_item_id": str(sub.id), "target_name": sub.target_name, "services": services,
        })

    return {
        "parent_work_item_id": str(parent.id),
        "sub_work_items": items,
        "available_report_count": len(available_jobs),
        "_available_jobs": available_jobs,
    }


def _fingerprint(jobs: list[ExternalProcessingJob]) -> str:
    """Identity of the input set: each job and WHICH attempt of its report.
    A retry that replaces a report changes its attempt number, so the
    fingerprint changes and a new version is produced."""

    parts = sorted(f"{j.id}:{j.report_attempt_number or j.attempt_number}" for j in jobs)
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def latest_final_report(session: Session, parent_id: UUID) -> FinalReport | None:
    return session.scalar(
        select(FinalReport).where(
            FinalReport.parent_work_item_id == parent_id, FinalReport.is_latest.is_(True),
        )
    )


def generate_final_report(
    session: Session, parent: InvestigationTarget, *, actor_user_id: UUID | None = None,
) -> dict[str, Any]:
    """Merge the parent's available sub-work-item reports into a new final
    report -- or return the current one if nothing has changed.

    Raises FinalReportError when there is nothing to merge: a final report
    with no reports in it would be a placeholder, which the spec forbids.
    """

    if parent.discovered_from_target_id is not None:
        raise FinalReportError("A final report belongs to a parent Work Item, not a sub-work-item.")

    availability = report_availability(session, parent)
    jobs: list[ExternalProcessingJob] = availability.pop("_available_jobs")
    if not jobs:
        raise FinalReportError(
            "No sub-work-item of this Work Item has a completed report yet, so there is nothing to merge."
        )

    fingerprint = _fingerprint(jobs)
    current = latest_final_report(session, parent.id)
    if current is not None and current.source_fingerprint == fingerprint:
        # Same inputs as the latest version: no duplicate.
        return {"final_report": _serialize(current), "created": False, "availability": availability}

    body = _merged_body(session, parent, jobs)
    file_name, path = _write_file(parent, body)

    # Supersede, then insert -- in this order, because the partial unique
    # index allows only ONE latest row per parent at any moment.
    session.execute(
        update(FinalReport)
        .where(FinalReport.parent_work_item_id == parent.id, FinalReport.is_latest.is_(True))
        .values(is_latest=False)
    )
    # The actor is recorded only when that user genuinely exists: an
    # unknown or stale id would fail the foreign key and turn a report
    # generation into an error -- the audit detail is worth having, never
    # at the cost of the operation itself.
    from app.models.user import User

    actor = session.get(User, actor_user_id) if actor_user_id else None

    report = FinalReport(
        parent_work_item_id=parent.id, complaint_id=parent.complaint_id,
        source_job_ids=[j.id for j in jobs], source_count=len(jobs),
        source_fingerprint=fingerprint, storage_path=str(path), file_name=file_name,
        is_latest=True, generated_by_user_id=actor.id if actor else None,
    )
    session.add(report)
    session.flush()
    return {"final_report": _serialize(report), "created": True, "availability": availability}


def _merged_body(session: Session, parent: InvestigationTarget, jobs: list[ExternalProcessingJob]) -> str:
    """Each available report, in sub-work-item order. Rendered with the
    SAME renderer the combined view uses -- which only READS the file."""

    by_target: dict[UUID, list[ExternalProcessingJob]] = {}
    for job in jobs:
        by_target.setdefault(job.investigation_target_id, []).append(job)

    parts: list[str] = []
    for sub in _sub_work_items(session, parent.id):
        sub_jobs = by_target.get(sub.id)
        if not sub_jobs:
            continue  # nothing available for this one -- listed in availability, not faked
        parts.append(f'<article class="cr-website"><h3>{html.escape(sub.target_name)}</h3>')
        for job in sorted(sub_jobs, key=lambda j: MERGED_SERVICES.index(j.service)):
            parts.append(f"<h4>{_SERVICE_TITLES[job.service]} Report</h4>")
            parts.append(f'<div class="cr-report">{_render_job_report(job)}</div>')
        parts.append("</article>")

    return _document(f"Final Report — {parent.target_name}", "".join(parts))


def _write_file(parent: InvestigationTarget, body: str) -> tuple[str, Path]:
    """A NEW file per version, under its own directory -- never on top of
    an individual report's file, and never overwriting an earlier final."""

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    directory = Path(get_settings().storage_root) / "final_reports" / str(parent.id)
    directory.mkdir(parents=True, exist_ok=True)
    file_name = f"final_report_{stamp}.html"
    path = directory / file_name
    path.write_text(body, encoding="utf-8")
    return file_name, path


def _serialize(report: FinalReport) -> dict[str, Any]:
    return {
        "id": str(report.id),
        "parent_work_item_id": str(report.parent_work_item_id),
        "source_job_ids": [str(j) for j in report.source_job_ids],
        "source_count": report.source_count,
        "file_name": report.file_name,
        "is_latest": report.is_latest,
        "generated_at": report.generated_at,
    }
