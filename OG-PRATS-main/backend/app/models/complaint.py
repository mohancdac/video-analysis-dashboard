"""Complaint persistence model used by the database foundation."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Complaint(Base):
    """Represent a repository complaint record without ticket workflow behavior.

    ``status`` is set directly by an Admin (see the operational-workflow
    update) — it is NOT derived from investigation-target statuses. A
    target's own status (pending/completed/not_available) remains fully
    independent and never overwrites this field.

    ``title`` continues to store what the complaint-operations UI calls
    "Subject" (the existing column is reused rather than renamed).

    Only ``complaint_number`` is required to create a complaint — every
    other field, including ``received_date``, is optional.
    """

    __tablename__ = "complaints"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    complaint_number: Mapped[str] = mapped_column(String(100), nullable=False)
    received_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default="pending")
    priority: Mapped[str] = mapped_column(String(20), nullable=False, server_default="medium")
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    duplicate_of_complaint_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("complaints.id", ondelete="SET NULL"), nullable=True,
        comment="Complaint-level duplicate relationship — separate from Work Item-level duplicate_of_target_id.",
    )
    reference_link: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Reference-only link to the original complaint PDF/document (e.g. Google Drive)."
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
