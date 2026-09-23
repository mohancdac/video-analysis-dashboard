"""External processing jobs dispatched to the scraper/investigator services.

ONE ROW PER (WORK ITEM, SERVICE) -- never one per complaint and never one
per outbound HTTP request. This shape is what makes the protocol's
independence requirements work:

- A Telegram submission sends ONE batched request carrying every Telegram
  URL on the complaint, but creates one row per Work Item in it, so each
  target completes or fails on its own (protocol section 7) without the
  complaint being considered failed because one link failed.
- A Website target is dispatched to TWO services (web_scraper and
  web_investigator) and therefore has TWO rows, which finish at different
  times and are tracked separately (section 12).

`job_id` is the id sent to the external service; `service` + `target_id`
is what a callback identifies itself by. The (service, job_id, target_id)
uniqueness constraint is the duplicate-callback protection from section
17: a retried callback for an already-processed target hits the existing
row instead of creating a second report.

A SECOND, stricter constraint -- (service, investigation_target_id) alone
-- guarantees at most ONE job can ever exist per (Work Item, service),
regardless of job_id. This is the DB-level enforcement behind idempotent
dispatch: two "Send to Processing Services" clicks (or two concurrent
requests) racing to dispatch the same Work Item can insert at most one
row between them -- the loser's insert is rejected by Postgres itself,
not merely discouraged by an application-level check that a race could
still slip past. retry_job stays compatible because it reuses the
existing row (updates job_id in place) rather than inserting a new one.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

# The external processing engines the Core App dispatches to. The Core App
# alone decides which one a target goes to, based on the platform it
# already stores -- an external service never inspects a URL to work out
# its own platform (protocol section 19).
SERVICE_TELEGRAM_SCRAPER = "telegram_scraper"
SERVICE_WEB_SCRAPER = "web_scraper"
SERVICE_WEB_INVESTIGATOR = "web_investigator"
SERVICES = (SERVICE_TELEGRAM_SCRAPER, SERVICE_WEB_SCRAPER, SERVICE_WEB_INVESTIGATOR)

# dispatch_failed is distinct from failed: the Core App could not even
# hand the target over (the service was unreachable / returned non-202),
# so no callback is ever coming and a retry is the Core App's own job.
# `failed` means the service accepted the target, processed it, and
# reported back that it could not complete it.
STATUS_PENDING = "pending"
STATUS_ACCEPTED = "accepted"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
STATUS_DISPATCH_FAILED = "dispatch_failed"
# A website discovered via Telegram evidence that the existing website
# checker found unreachable. Deliberately distinct from FAILED: nothing
# was ever sent to a service and nothing failed there -- OG-PRATS itself
# decided not to dispatch, which the UI needs to show differently from
# "the service tried and failed."
STATUS_SKIPPED_UNAVAILABLE = "skipped_unavailable"


class ExternalProcessingJob(Base):
    __tablename__ = "external_processing_jobs"
    __table_args__ = (
        UniqueConstraint("service", "job_id", "investigation_target_id", name="uq_external_job_service_job_target"),
        # At most ONE job per (Work Item, service), full stop. This is
        # what makes a second dispatch click -- or two concurrent ones --
        # structurally unable to create a duplicate: the database itself
        # rejects the second insert, rather than relying only on an
        # application-level check that a race condition could slip past.
        UniqueConstraint("service", "investigation_target_id", name="uq_external_job_service_target"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service: Mapped[str] = mapped_column(String(32), nullable=False)
    job_id: Mapped[str] = mapped_column(String(100), nullable=False)
    complaint_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False,
    )
    investigation_target_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("investigation_targets.id", ondelete="CASCADE"), nullable=False,
    )
    # Snapshotted at dispatch time: the exact URL handed to the service,
    # so a callback can be reconciled against what was actually sent even
    # if the Work Item's own URL is edited afterwards.
    url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=STATUS_PENDING)
    # Comma-separated job_ids this row previously used, from earlier retry
    # attempts. A service may still deliver a callback quoting an older id
    # (its work was already queued when we retried), so those must remain
    # resolvable -- see dispatch_service.retry_job.
    previous_job_ids: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Which attempt the CURRENT report came from. 1 until a retry
    # replaces it. The reports this superseded live in
    # external_report_attempts -- this row always holds only the
    # current one.
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1", default=1)
    # Which attempt the STORED report came from. Compared against
    # attempt_number to tell a genuine retry result apart from a
    # duplicate callback re-delivering the report already held.
    report_attempt_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Where the returned report file (DOCX for the Telegram scraper) was
    # stored, plus its original filename for download. Null until a
    # completed callback actually delivers one -- a failed target returns
    # no file at all (protocol section 8).
    report_file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_file_name: Mapped[str | None] = mapped_column(Text, nullable=True)

    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Telegram-specific: the crawler's own channel identifier, returned
    # alongside the HTML report. Required to call the separate Evidence
    # API. Null for web_scraper/web_investigator jobs and for any
    # telegram_scraper job dispatched before the crawler started sending
    # it.
    channel_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Idempotency marker for the evidence pipeline: set once evidence has
    # actually been fetched and processed for this job, so a duplicate
    # Telegram callback (same report re-delivered) can't re-fetch
    # evidence and re-create/re-dispatch the same discovered websites a
    # second time. Checked BEFORE calling the Evidence API, not after.
    evidence_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # How many distinct website URLs the evidence pipeline found, for the
    # pipeline-status UI ("12 URLs found"). Not a count of Work Items
    # created -- some may already have existed in this complaint.
    evidence_url_count: Mapped[int | None] = mapped_column(nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False,
    )
