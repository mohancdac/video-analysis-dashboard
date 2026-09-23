"""A merged final report for a parent Work Item.

Built from the INDIVIDUAL reports of the parent's sub-work-items, and
stored SEPARATELY from them. The individual reports stay exactly where
they have always lived -- on each sub-work-item's external_processing_jobs
row -- and nothing that creates or regenerates a final report ever writes
to those rows or their files.

One row per generated version. Regenerating after a new sub-work-item
report arrives adds a NEW row and flips `is_latest`; earlier versions are
kept, so it is always possible to see what a final report contained at
the time it was produced. A partial unique index guarantees exactly one
latest version per parent.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class FinalReport(Base):
    __tablename__ = "final_reports"

    id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    parent_work_item_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("investigation_targets.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="The parent Work Item this final report belongs to.",
    )
    complaint_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False,
    )

    #: The external_processing_jobs rows whose reports were merged, in
    #: order -- exactly which individual reports this version was built
    #: from. Plain ids, never copies of the reports.
    source_job_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(PostgreSQLUUID(as_uuid=True)), nullable=False,
    )
    source_count: Mapped[int] = mapped_column(Integer, nullable=False)
    #: Identity of the exact input set (which jobs, which report attempt of
    #: each). Regenerating with an unchanged input set returns the existing
    #: version instead of writing a duplicate.
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    generated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        # Exactly one latest final report per parent Work Item.
        Index(
            "uq_final_reports_one_latest_per_parent", "parent_work_item_id",
            unique=True, postgresql_where=text("is_latest"),
        ),
    )
