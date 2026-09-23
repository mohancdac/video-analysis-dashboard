"""Every URL returned by the Telegram Evidence API, kept as a record.

Previously the evidence pipeline turned domains straight into Work Items
and discarded everything else -- so there was no way to answer "what did
this channel actually mention, and what happened to each one?". A URL
that was skipped (a WhatsApp link, a Telegram link, a mainstream
platform) left no trace at all, which made the pipeline impossible to
audit and made "0 websites created" indistinguishable from "the fetch
never ran".

One row per (job, normalized URL). Holds:
  - the raw value exactly as their API returned it
  - the normalized form used for deduplication
  - `classification`: what kind of thing this is (website / whatsapp /
    telegram / social / shortener / other)
  - `is_dispatchable`: whether it is a real website worth investigating,
    which is what gates Work Item creation
  - `investigation_target_id`: the Work Item it became, when it became one
  - `skip_reason`: why it did NOT become one, when it didn't

This is deliberately a RECORD, not a queue -- the Work Item remains the
unit of investigation. This table exists so the UI can show the full
picture of what a channel mentioned, including the parts correctly
filtered out.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

# What a discovered URL turned out to be. Classification is DATA on the
# row -- there is no table per kind. `is_dispatchable` (not the label) is
# what decides eligibility, so a new label never silently changes which
# links get investigated.
#
# Values in use today, written by the current evidence classifier. They
# stay exactly as they are: existing rows hold them.
CLASSIFICATION_WEBSITE = "website"
CLASSIFICATION_WHATSAPP = "whatsapp"
CLASSIFICATION_TELEGRAM = "telegram"
CLASSIFICATION_SOCIAL = "social"
CLASSIFICATION_SHORTENER = "shortener"
CLASSIFICATION_OTHER = "other"

# Investigation pipeline values (Phase 1 defines them; the classifier that
# assigns them is a later phase). SHORTENED and WHATSAPP from the pipeline
# design map onto the existing "shortener" and "whatsapp" values above
# rather than duplicating them.
#   betting      an eligible betting site -- the one kind that becomes a
#                sub-work-item and goes to the Web Investigator
#   non_betting  a real website, but not a betting operator
#   invalid      not a usable URL at all
#   duplicate    already covered by an existing investigation target
CLASSIFICATION_BETTING = "betting"
CLASSIFICATION_NON_BETTING = "non_betting"
CLASSIFICATION_INVALID = "invalid"
CLASSIFICATION_DUPLICATE = "duplicate"

#: Every recognised value. The column carries no CHECK constraint (none
#: existed, and adding one could reject rows already in production), so
#: the domain service validates against this instead.
ALL_CLASSIFICATIONS = frozenset({
    CLASSIFICATION_WEBSITE, CLASSIFICATION_WHATSAPP, CLASSIFICATION_TELEGRAM,
    CLASSIFICATION_SOCIAL, CLASSIFICATION_SHORTENER, CLASSIFICATION_OTHER,
    CLASSIFICATION_BETTING, CLASSIFICATION_NON_BETTING,
    CLASSIFICATION_INVALID, CLASSIFICATION_DUPLICATE,
})


class TelegramEvidenceUrl(Base):
    __tablename__ = "telegram_evidence_urls"
    __table_args__ = (
        # One row per URL per job -- re-running Fetch Evidence for a job
        # updates the existing rows rather than accumulating duplicates.
        UniqueConstraint("external_job_id", "normalized_value", name="uq_evidence_url_job_value"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    external_job_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("external_processing_jobs.id", ondelete="CASCADE"), nullable=False,
        comment="The Telegram Scraper job whose evidence produced this URL.",
    )
    complaint_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False,
    )
    # The parent Work Item this link was discovered under (the Telegram
    # channel). The job it came from is provenance; this is the domain
    # relationship, indexed for "every link found under Work Item X".
    parent_work_item_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("investigation_targets.id", ondelete="CASCADE"),
        nullable=False, index=True,
        comment="The parent Work Item this link was discovered under.",
    )

    raw_value: Mapped[str] = mapped_column(Text, nullable=False, comment="Exactly as their API returned it.")
    normalized_value: Mapped[str] = mapped_column(Text, nullable=False, comment="Normalized form, used for dedup.")
    classification: Mapped[str] = mapped_column(String(20), nullable=False)
    is_dispatchable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Set when this URL became a Work Item. Null when it was filtered out
    # (see skip_reason) or when the same website already existed on the
    # complaint.
    # The SUB-WORK ITEM this link became (its discovered_from_target_id is
    # parent_work_item_id). Null when filtered out -- a filtered link is
    # not a Work Item and never gets a Work Item status.
    investigation_target_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("investigation_targets.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    # The canonical investigation target, in the EXISTING indicators
    # system -- not a second canonical model. Null when there is none.
    indicator_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("indicators.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    skip_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # How many times the channel mentioned it, when their API says so --
    # useful for triage (a domain mentioned 156 times matters more than
    # one mentioned twice).
    mention_count: Mapped[int | None] = mapped_column(nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False,
    )
