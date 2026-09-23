"""A superseded report attempt, kept for audit after a retry replaced it.

The external_processing_jobs row holds exactly ONE report per (Work Item,
service) -- that is what uq_external_job_service_target guarantees, and
it is the whole reason a Work Item can never end up with R1, R2 and R3
all active at once.

But a retry that produces a better report must not silently destroy the
one it replaced: an analyst may need to see what the earlier attempt
said, and a report that was already delivered onward is evidence. So on
a successful retry the OUTGOING report is copied here first, then the job
row is updated to point at the new one.

    external_processing_jobs   ONE row, always the CURRENT report
    external_report_attempts   every report it previously held

The file itself is never deleted -- report_file_path still points at the
original bytes on disk, so a superseded report remains openable. Only the
ACTIVE association moves.

Nothing reads this table to decide what is current: the job row alone
does that. This is history, deliberately kept out of the path that
answers "which report do I show?" so it can never introduce ambiguity.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ExternalReportAttempt(Base):
    __tablename__ = "external_report_attempts"

    id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    external_job_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("external_processing_jobs.id", ondelete="CASCADE"), nullable=False,
        comment="The job whose current report this attempt used to be.",
    )
    # The job_id the external service knew this attempt by -- retry mints
    # a fresh one, so this is what ties a superseded report back to the
    # specific dispatch that produced it.
    job_id: Mapped[str] = mapped_column(String(200), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    report_file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_file_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # When the service originally delivered this report, preserved from
    # the job row rather than set to the time it was superseded.
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    superseded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False,
        comment="When a retry replaced this report as the current one.",
    )
