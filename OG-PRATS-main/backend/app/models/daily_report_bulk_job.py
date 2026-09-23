"""One run of the Daily Reports "Download All" or "Ingest All".

Exists so progress is REAL and survives navigation: the background worker
records each report it actually finishes, and the page polls this row. It
is not a second queue -- the work itself is done by the same single-report
download / ingest functions the per-report buttons use. This row only
counts what they did.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

OPERATION_DOWNLOAD = "download"
OPERATION_INGEST = "ingest"

JOB_RUNNING = "running"
JOB_COMPLETED = "completed"


class DailyReportBulkJob(Base):
    __tablename__ = "daily_report_bulk_jobs"

    id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=JOB_RUNNING)

    #: Exactly which reports this run covers, fixed when it starts -- so a
    #: report submitted mid-run is left for the next run rather than
    #: changing the total under the user's feet.
    report_link_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(PostgreSQLUUID(as_uuid=True)), nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)
    processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    succeeded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Snapshot at start, for the "Previously downloaded: 60" line.
    previously_done: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_label: Mapped[str | None] = mapped_column(Text, nullable=True)

    started_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False,
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
