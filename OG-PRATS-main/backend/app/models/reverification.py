"""Re-verification models -- purely additive alongside InvestigationTarget."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class IndicatorReverification(Base):
    """One row per Work Item currently under automated re-verification.
    Created only when a Work Item first becomes Not Available and
    monitoring is enabled -- never created speculatively for every
    target."""

    __tablename__ = "indicator_reverification"

    id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    target_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("investigation_targets.id", ondelete="CASCADE"),
        nullable=False, unique=True,
    )
    recheck_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    check_interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="180")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The single source of truth for a Work Item's "Health Status" shown
    # in the UI: checking | available | not_available | unknown. Fed by
    # both the automatic initial check and the existing manual re-check
    # flow -- deliberately not derived from website_status/availability_status,
    # see the migration docstring for why.
    current_health_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="checking")
    # 'manual' (existing Mark Not Available flow) or 'initial_check' (the
    # new automatic check right after Work Item creation) -- purely
    # informational, does not change how monitoring behaves.
    enrolled_via: Mapped[str] = mapped_column(String(20), nullable=False, server_default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ReverificationSettings(Base):
    """Single-row table (id is always 1) holding the Admin-configurable
    global default check interval, in minutes -- minutes rather than hours
    specifically so a 30-minute option is representable. Changing this
    updates every currently-monitored IndicatorReverification row's own
    interval too (see engine.apply_global_interval), not just the default
    new enrollments get; the row itself only ever records the current
    setting and who last changed it."""

    __tablename__ = "reverification_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    default_interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="180")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )


class ReverificationCheck(Base):
    """Append-only history of every automated or manual check. Never
    updated after creation, never deleted -- the full lifecycle of an
    indicator's availability must be reconstructable from this table
    alone."""

    __tablename__ = "reverification_checks"

    id: Mapped[uuid.UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    target_id: Mapped[uuid.UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("investigation_targets.id", ondelete="CASCADE"), nullable=False,
    )
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    checker_type: Mapped[str] = mapped_column(String(20), nullable=False)  # website | telegram
    previous_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    new_status: Mapped[str] = mapped_column(String(20), nullable=False)  # available | not_available | unknown
    # The checker's own raw verdict (live/blocked/dead/unknown) -- more
    # detailed than new_status, which collapses "live" and "blocked" into
    # the same "available" bucket. Nullable: rows recorded before this
    # column existed have no retroactive value for it.
    raw_verdict: Mapped[str | None] = mapped_column(String(20), nullable=True)
    verdict_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Snapshot of whatever check_interval_minutes was configured AT THE
    # TIME of this check -- IndicatorReverification only ever holds the
    # current, live value, which can change later (Admin settings), so
    # history needs its own copy to answer "what interval was in effect
    # when this ran". Nullable for the same reason as raw_verdict above.
    check_interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    triggered_by: Mapped[str] = mapped_column(String(20), nullable=False, server_default="scheduled")  # scheduled | manual
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
