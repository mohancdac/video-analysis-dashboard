import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ReverificationJob(Base):
    """A single re-verification scan run, tracked in the database (not
    module-level Python state) so it survives across requests, server
    restarts, and multiple worker processes -- and so the frontend can
    poll for scan state from any page."""

    __tablename__ = "reverification_jobs"

    id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    monitored_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eligible_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checked_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recovered_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_targets: Mapped[int | None] = mapped_column(Integer, nullable=True)
    processed_targets: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    current_target_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    available_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    not_available_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
