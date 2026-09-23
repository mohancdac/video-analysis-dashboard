"""One document combining a Telegram Work Item's report with the reports
of every website discovered inside that channel's evidence.

    TELEGRAM CHANNEL REPORT      <- the parent Work Item's own report
    DISCOVERED WEBSITE REPORTS   <- each sub-work-item, in discovery order
        bet1.com
            Web Scraper report
            Web Investigator report (if one exists)
        bet2.com
            ...

Deliberately built at REQUEST TIME from the stored files, not saved as a
new artefact: the underlying reports change (a Retry replaces one, a
newly-sent website adds one), and a stored copy would silently go stale.
Nothing here writes to the database or to disk.

FORMAT. The output is a single self-contained HTML document, because
that is already how every one of these reports is viewed -- the Telegram
crawler returns HTML, the two web services return DOCX which the
existing /view endpoint converts with mammoth, and both are rendered in a
sandboxed iframe. This reuses exactly that conversion rather than
introducing a PDF toolchain and a second rendering path.

SAFETY. Every embedded report is untrusted third-party HTML. Each one is
reduced to its <body> contents and wrapped in its own section, and the
combined document is served for display inside the SAME sandboxed iframe
the single-report viewer already uses -- so nothing here is ever executed
as part of the application.
"""

from __future__ import annotations

import html
import logging
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.external_processing_job import (
    SERVICE_TELEGRAM_SCRAPER,
    SERVICE_WEB_INVESTIGATOR,
    SERVICE_WEB_SCRAPER,
    ExternalProcessingJob,
)
from app.models.investigation_target import InvestigationTarget

logger = logging.getLogger(__name__)

_BODY_RE = re.compile(r"<body[^>]*>(.*?)</body>", re.IGNORECASE | re.DOTALL)
# A nested <html>/<head> is invalid inside a host document and browsers
# handle it inconsistently; strip the document-level wrappers and keep
# only what was inside them.
_DOC_WRAPPER_RE = re.compile(r"</?(?:html|head|body|!DOCTYPE)[^>]*>", re.IGNORECASE)
_SERVICE_TITLES = {
    SERVICE_WEB_SCRAPER: "Web Scraper Report",
    SERVICE_WEB_INVESTIGATOR: "Web Investigator Report",
}


def _extract_fragment(raw_html: str) -> str:
    """The inner content of a standalone HTML report, safe to nest."""

    match = _BODY_RE.search(raw_html)
    fragment = match.group(1) if match else raw_html
    return _DOC_WRAPPER_RE.sub("", fragment)


def _render_job_report(job: ExternalProcessingJob) -> str:
    """One job's stored report as an embeddable HTML fragment.

    Never raises: one unreadable or malformed report must not cost the
    analyst the whole combined document -- it is reported in place, with
    the other reports still assembled around it.
    """

    if not job.report_file_path or not Path(job.report_file_path).is_file():
        return _note("The stored report file for this job is missing on disk.")

    name = (job.report_file_name or "report").lower()
    try:
        if name.endswith((".html", ".htm")):
            return _extract_fragment(Path(job.report_file_path).read_text(encoding="utf-8", errors="replace"))
        if name.endswith(".docx"):
            import mammoth

            with open(job.report_file_path, "rb") as handle:
                return mammoth.convert_to_html(handle).value
    except Exception as exc:  # noqa: BLE001 -- one bad report must not break the whole document
        logger.warning("combined_report_render_failed job=%s error=%s", job.id, exc)
        return _note("This report could not be rendered here. Open or download it individually instead.")

    return _note(
        f"{html.escape(job.report_file_name or 'This report')} is not a format that can be shown inline. "
        "Open or download it individually instead."
    )


def _note(message: str) -> str:
    return f'<p class="cr-note">{message}</p>'


def build_combined_report(session: Session, parent_target: InvestigationTarget) -> str:
    """Assemble the combined HTML document for one Telegram Work Item."""

    if parent_target.platform != "telegram":
        raise ValueError("A combined report is built from a Telegram Work Item and the websites discovered under it.")

    complaint = session.get(Complaint, parent_target.complaint_id)

    jobs_by_target: dict[object, list[ExternalProcessingJob]] = {}
    sub_targets = list(session.scalars(
        select(InvestigationTarget)
        .where(
            InvestigationTarget.discovered_from_target_id == parent_target.id,
            InvestigationTarget.deleted_at.is_(None),
        )
        .order_by(InvestigationTarget.created_at.asc())
    ).all())

    target_ids = [parent_target.id] + [t.id for t in sub_targets]
    for job in session.scalars(
        select(ExternalProcessingJob).where(ExternalProcessingJob.investigation_target_id.in_(target_ids))
    ).all():
        jobs_by_target.setdefault(job.investigation_target_id, []).append(job)

    parts: list[str] = []

    # --- 1. The Telegram channel report, always first. --- #
    parts.append('<section class="cr-section"><h2>Telegram Channel Report</h2>')
    parts.append(
        f'<p class="cr-meta">{html.escape(parent_target.target_url or parent_target.target_name)}'
        + (f" &middot; Channel ID {html.escape(_channel_id(jobs_by_target.get(parent_target.id, [])) or '—')}")
        + "</p>"
    )
    telegram_job = next(
        (j for j in jobs_by_target.get(parent_target.id, [])
         if j.service == SERVICE_TELEGRAM_SCRAPER and j.report_file_path),
        None,
    )
    parts.append(
        f'<div class="cr-report">{_render_job_report(telegram_job)}</div>' if telegram_job
        else _note("No Telegram Scraper report has been received for this Work Item yet.")
    )
    parts.append("</section>")

    # --- 2. Each discovered website, in the order it was discovered. --- #
    parts.append('<section class="cr-section"><h2>Discovered Website Reports</h2>')
    if not sub_targets:
        parts.append(_note("No websites have been discovered from this channel's evidence."))
    for sub in sub_targets:
        parts.append('<article class="cr-website">')
        parts.append(f"<h3>{html.escape(sub.target_name)}</h3>")
        if sub.target_url:
            parts.append(f'<p class="cr-meta">{html.escape(sub.target_url)}</p>')

        sub_jobs = [
            j for j in jobs_by_target.get(sub.id, [])
            if j.service in _SERVICE_TITLES and j.report_file_path
        ]
        if not sub_jobs:
            # Not an error: a discovered website only has a report if an
            # analyst chose to send it somewhere. Saying so is more useful
            # than omitting the website entirely.
            parts.append(_note("Not sent for investigation — no report."))
        for job in sorted(sub_jobs, key=lambda j: j.service):
            parts.append(f"<h4>{_SERVICE_TITLES[job.service]}</h4>")
            parts.append(f'<div class="cr-report">{_render_job_report(job)}</div>')
        parts.append("</article>")
    parts.append("</section>")

    title = f"Combined Report — {complaint.complaint_number if complaint else ''} — {parent_target.target_name}".strip(" —")
    return _document(title, "".join(parts))


def _channel_id(jobs: list[ExternalProcessingJob]) -> str | None:
    return next((j.channel_id for j in jobs if j.service == SERVICE_TELEGRAM_SCRAPER and j.channel_id), None)


def _document(title: str, body: str) -> str:
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        f"<title>{html.escape(title)}</title>"
        "<style>"
        "body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;max-width:960px;margin:2rem auto;"
        "padding:0 1.25rem;line-height:1.55;color:#1a1a1a;}"
        "h1{font-size:1.5rem;border-bottom:2px solid #1a1a1a;padding-bottom:.5rem;}"
        ".cr-section>h2{font-size:1.15rem;text-transform:uppercase;letter-spacing:.04em;"
        "background:#1a1a1a;color:#fff;padding:.5rem .75rem;margin-top:2.5rem;}"
        ".cr-website{border:1px solid #d8d8d8;border-radius:6px;padding:1rem;margin:1rem 0;}"
        ".cr-website>h3{margin:0 0 .25rem;font-size:1.05rem;}"
        ".cr-website>h4{margin:1.25rem 0 .35rem;font-size:.9rem;color:#444;"
        "text-transform:uppercase;letter-spacing:.04em;}"
        ".cr-meta{margin:.15rem 0 .75rem;color:#666;font-size:.85rem;word-break:break-all;}"
        ".cr-note{color:#666;font-style:italic;font-size:.9rem;}"
        ".cr-report{overflow-x:auto;}"
        ".cr-report img{max-width:100%;}"
        ".cr-report table{border-collapse:collapse;}"
        ".cr-report td,.cr-report th{border:1px solid #ddd;padding:.3rem .5rem;}"
        "</style></head><body>"
        f"<h1>{html.escape(title)}</h1>{body}</body></html>"
    )
