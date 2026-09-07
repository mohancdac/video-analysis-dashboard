"""Investigation-target persistence model for the complaint operations workflow."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class InvestigationTarget(Base):
    """Represent one platform-specific investigation target filed under a complaint.

    ``status`` is derived, not client-editable directly:
      - ``completed``     set automatically the moment a report link exists
      - ``not_available`` set explicitly via the not-available toggle + reason
      - ``pending``       the default state otherwise

    See ``app.modules.complaints.status_service.derive_target_status``.

    ``assigned_to_user_id`` is the single analyst who owns this target (RBAC).
    Only Admins may set/change it; only that analyst (or an Admin) may edit
    the target's remarks/report-link/not-available fields.
    """

    __tablename__ = "investigation_targets"

    id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    complaint_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("complaints.id", ondelete="CASCADE"), nullable=False
    )
    assigned_to_user_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pending_since: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
        comment="When this Work Item most recently entered pending/in_progress. "
                "Deliberately independent of assigned_at -- reassignment must never "
                "reset it. Set automatically by an ORM event listener whenever "
                "status transitions INTO pending from anything else; untouched on "
                "every other change, including staying pending and reassignment.",
    )
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    target_name: Mapped[str] = mapped_column(Text, nullable=False)
    target_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_urls: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="JSON list of original URLs grouped into this target by Bulk Import (redirect grouping)."
    )
    redirect_chain: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="JSON list documenting the redirect chain resolved to target_url, if any."
    )
    availability_status: Mapped[str | None] = mapped_column(
        String(40), nullable=True,
        comment="'Automatic Detection' — read-only, import-time reachability check: reachable/needs_manual_verification/confirmed_offline/not_checked. Never changes after import; not editable by anyone.",
    )
    availability_remarks: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Read-only notes captured at import time alongside Automatic Detection (e.g. 'Cloudflare challenge')."
    )
    indicator_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("indicators.id", ondelete="SET NULL"), nullable=True,
        comment="Links this Complaint Target to its normalized Indicator (historical migration / intelligence mapping). Purely additive — untouched by the existing complaint workflow.",
    )
    investigation_classification: Mapped[str | None] = mapped_column(
        String(30), nullable=True,
        comment="original/duplicate/previously_not_available/new_investigation/pending_mapping. "
        "Auto-computed but Admin-overridable — see classification_source.",
    )
    duplicate_of_target_id: Mapped[UUID | None] = mapped_column(
        PostgreSQLUUID(as_uuid=True), ForeignKey("investigation_targets.id", ondelete="SET NULL"), nullable=True,
        comment="Always resolved to the ORIGINAL Work Item — never chained (a duplicate of a duplicate still "
        "points directly at the root original).",
    )
    classification_source: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="auto",
        comment="'auto' (the classification engine set it) or 'admin' (an Admin corrected it — the "
        "automatic classifier must never overwrite an admin correction).",
    )
    website_status: Mapped[str | None] = mapped_column(
        String(20), nullable=True,
        comment="Analyst-editable final conclusion: available/not_available/other. Drives Work Item Status — independent of availability_status.",
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="medium",
        comment="This Work Item's own priority -- deliberately independent of Complaint.priority. "
                "Neither one changes when the other does.",
    )
    is_not_available: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    not_available_reason: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="'Reason' — mandatory only when website_status = 'other'."
    )
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


from sqlalchemy import event  # noqa: E402


@event.listens_for(InvestigationTarget.status, "set")
def _track_pending_since(target: "InvestigationTarget", new_value: str, old_value: str, initiator) -> None:
    """Sets pending_since exactly once per pending lifecycle, regardless of
    which of the several existing call sites assigns .status. Fires only
    on a genuine transition INTO pending from something else (or from
    SQLAlchemy's "no value yet" sentinel on a brand-new row) -- staying
    pending, or moving to completed/not_available, never touches it. This
    intentionally never fires from reassignment or unrelated field edits,
    since those never touch .status at all."""

    import datetime as _dt

    if new_value == "pending" and old_value != "pending":
        target.pending_since = _dt.datetime.now(_dt.timezone.utc)
