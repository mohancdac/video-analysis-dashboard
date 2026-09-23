"""Request/response schemas for the complaint operations module.

Response bodies deliberately stay as plain dicts built in `repository.py`
(serialized through `fastapi.encoders.jsonable_encoder`) rather than
response_model classes, so nested target/report-link shapes stay easy to
extend. Request bodies use real Pydantic models so invalid input — including
any attempt to set `status` directly — is rejected with a proper
`VALIDATION_ERROR` envelope.
"""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field, model_validator

PLATFORMS = ("website", "telegram", "android", "ios", "other")
PRIORITIES = ("low", "medium", "high")


class InvestigationTargetCreate(BaseModel):
    """Only one of `target_name` / `target_url` is required — if a URL is
    given, a display name is derived from it automatically."""

    model_config = ConfigDict(extra="forbid")

    platform: str = Field(pattern="^(website|telegram|android|ios|other)$")
    target_name: str | None = Field(default=None, max_length=500)
    target_url: str | None = Field(default=None, max_length=2000)
    remarks: str | None = None
    assigned_to_user_id: str | None = None

    @model_validator(mode="after")
    def _require_name_or_url(self) -> "InvestigationTargetCreate":
        if not (self.target_name or "").strip() and not (self.target_url or "").strip():
            raise ValueError("Provide a target name or a target URL.")
        return self


class BulkTargetEntry(BaseModel):
    """Admin pastes a block of mixed targets (newline/comma/semicolon
    separated) — each becomes its own Work Item, never rejected or
    silently dropped, whatever its duplicate/report resolution turns out
    to be.

    Deliberately standalone: it must NOT inherit
    InvestigationTargetCreate's name/URL validator, which requires fields
    this model doesn't have.
    """

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=500000)
    assigned_to_user_id: str | None = None
    assignments_by_index: dict[int, str | None] | None = None


class ComplaintCreate(BaseModel):
    """Only complaint_number is required — everything else is optional."""

    model_config = ConfigDict(extra="forbid")

    complaint_number: str = Field(min_length=1, max_length=100)
    subject: str | None = Field(default=None, max_length=500)
    received_date: dt.date | None = None
    priority: str = Field(default="medium", pattern="^(low|medium|high)$")
    reference_link: str | None = Field(default=None, max_length=2000)
    remarks: str | None = None
    targets: list[InvestigationTargetCreate] = Field(default_factory=list)


class ComplaintPriorityUpdate(BaseModel):
    """Priority-only update -- used by the M-Admin priority-change endpoint,
    which must never allow any other complaint field to change."""

    model_config = ConfigDict(extra="forbid")

    priority: str = Field(pattern="^(low|medium|high)$")


class WorkItemPriorityUpdate(BaseModel):
    """Priority-only update for a single Work Item -- deliberately
    independent of Complaint.priority; changing one never touches the
    other."""

    model_config = ConfigDict(extra="forbid")

    priority: str = Field(pattern="^(low|medium|high)$")


class WorkItemRemarksUpdate(BaseModel):
    """Remarks-only update for a single Work Item -- never touches status,
    priority, assignment, or the report link."""

    model_config = ConfigDict(extra="forbid")

    remarks: str | None = Field(default=None, max_length=4000)


class ComplaintUpdate(BaseModel):
    """Editable complaint fields.

    `status` is intentionally ABSENT: complaint status is always calculated
    automatically from its targets' Resolutions by the Resolution Engine.
    Accepting a status here would let a manual value be silently overwritten
    on the next write, so it is not editable at all.
    """

    model_config = ConfigDict(extra="forbid")

    complaint_number: str | None = Field(default=None, min_length=1, max_length=100)
    subject: str | None = Field(default=None, max_length=500)
    received_date: dt.date | None = None
    priority: str | None = Field(default=None, pattern="^(low|medium|high)$")
    reference_link: str | None = Field(default=None, max_length=2000)
    remarks: str | None = None


_WEBSITE_STATUS_PATTERN = "^(available|not_available|other|restricted)$"


_CLASSIFICATION_PATTERN = "^(original|duplicate|previously_not_available|new_investigation|pending_mapping)$"


class InvestigationTargetUpdate(BaseModel):
    """Admin's full edit schema. Automatic Detection (availability_status /
    availability_remarks) is intentionally absent — it's read-only for
    everyone now, set only at import time, never editable by anyone.

    investigation_classification / duplicate_of_target_id are Admin-only
    (absent from AnalystTargetUpdate below) — an Admin's manual correction
    here is authoritative and the automatic classifier will never overwrite
    it on a later run.

    `status` is a direct, Admin-only override of Work Item Status. Linking
    a report sets Completed by default, but the report stays linked
    regardless of what status is set afterward — the two are independent
    (report existence vs. investigation status; report existence and
    Website Status still normally drive status through the usual
    derivation, but this field lets an Admin correct it directly when
    needed without unlinking the report)."""

    model_config = ConfigDict(extra="forbid")

    platform: str | None = Field(default=None, pattern="^(website|telegram|android|ios|other)$")
    target_name: str | None = Field(default=None, min_length=1, max_length=500)
    target_url: str | None = Field(default=None, max_length=2000)
    remarks: str | None = None
    status: str | None = Field(default=None, pattern="^(pending|completed|not_available)$")
    website_status: str | None = Field(default=None, pattern=_WEBSITE_STATUS_PATTERN)
    not_available_reason: str | None = Field(
        default=None, max_length=1000, description="'Reason' — mandatory only when website_status = 'other'."
    )
    investigation_classification: str | None = Field(default=None, pattern=_CLASSIFICATION_PATTERN)
    duplicate_of_target_id: str | None = Field(
        default=None, description="Set with investigation_classification='duplicate' or 'previously_not_available'."
    )
    target_date: dt.date | None = Field(
        default=None, description="Corrects when this Work Item was identified (updates created_at's date only)."
    )


class ReportReferenceUpdate(BaseModel):
    """Admin-only: attach, change, or remove a Work Item's reference to an
    existing Report Intelligence document. Never creates a new report —
    only a reference to one that already exists."""

    model_config = ConfigDict(extra="forbid")

    report_document_id: str | None = Field(
        default=None, description="A Report Intelligence report ID to attach, or null to remove the reference."
    )


class AnalystTargetUpdate(BaseModel):
    """The field set an Analyst may edit on their own assigned target.
    Assignment and deletion remain Admin-only regardless — this schema has
    no `assigned_to_user_id` field at all, so an Analyst can never touch it.
    Automatic Detection is absent here too — read-only for everyone."""

    model_config = ConfigDict(extra="forbid")

    platform: str | None = Field(default=None, pattern="^(website|telegram|android|ios|other)$")
    target_name: str | None = Field(default=None, min_length=1, max_length=500)
    target_url: str | None = Field(default=None, max_length=2000)
    remarks: str | None = None
    website_status: str | None = Field(default=None, pattern=_WEBSITE_STATUS_PATTERN)
    not_available_reason: str | None = Field(default=None, max_length=1000)
    target_date: dt.date | None = Field(
        default=None, description="Corrects when this Work Item was identified (updates created_at's date only)."
    )



class TargetAssignmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assigned_to_user_id: str | None = None
    # When the work was ACTUALLY assigned, for historical backfill. Much
    # of the data predates OG-PRATS: a Work Item completed in August but
    # entered in September must carry August, or the analyst's
    # performance lands in the wrong period. Omitted means "now", the
    # right default for a genuinely new assignment.
    #
    # A DATE (no time) is accepted and anchored to 00:00 UTC by the
    # endpoint -- documented rather than silently using the current
    # clock time, which would put backfilled work at whatever hour the
    # Admin happened to do the data entry.
    assigned_at: dt.datetime | dt.date | None = None
    # The date the analyst is SCHEDULED to work this -- today or later.
    # Not a deadline, and not assigned_at (when it was actually assigned).
    # A date after today puts the item in the analyst's Upcoming Work.
    # Omit to leave an existing schedule unchanged; send null to clear it.
    scheduled_for: dt.date | None = None



class BulkAssignmentUpdate(BaseModel):
    """Apply the same assignment (including Unassign, when
    assigned_to_user_id is None) to several existing Work Items at once."""

    model_config = ConfigDict(extra="forbid")

    target_ids: list[str] = Field(min_length=1)
    assigned_to_user_id: str | None = None
    # When the work was ACTUALLY assigned, for historical backfill. Much
    # of the data predates OG-PRATS: a Work Item completed in August but
    # entered in September must carry August, or the analyst's
    # performance lands in the wrong period. Omitted means "now", the
    # right default for a genuinely new assignment.
    #
    # A DATE (no time) is accepted and anchored to 00:00 UTC by the
    # endpoint -- documented rather than silently using the current
    # clock time, which would put backfilled work at whatever hour the
    # Admin happened to do the data entry.
    assigned_at: dt.datetime | dt.date | None = None
    # The date the analyst is SCHEDULED to work this -- today or later.
    # Not a deadline, and not assigned_at (when it was actually assigned).
    # A date after today puts the item in the analyst's Upcoming Work.
    # Omit to leave an existing schedule unchanged; send null to clear it.
    scheduled_for: dt.date | None = None


class BulkAutoAssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_ids: list[str] = Field(min_length=1)
    excluded_analyst_ids: list[str] | None = None


class ReportLinkUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    google_doc_url: str = Field(min_length=1, max_length=2000)
    submission_date: dt.date | None = None
    analyst_name: str | None = Field(default=None, max_length=200)
    remarks: str | None = None
    # "Link Work Items" -- other Work Items on the SAME complaint this one
    # submission also covers. Server re-validates every ID against the
    # actual complaint/assignment relationships regardless of what the
    # client sends; never trusted at face value.
    additional_target_ids: list[str] | None = None


class PreviousInvestigationSearchRequest(BaseModel):
    """Body for the standalone Complaint Intelligence search — usable before a
    complaint/target even exists yet (e.g. while drafting a New Complaint)."""

    model_config = ConfigDict(extra="forbid")

    platform: str = Field(pattern="^(website|telegram|android|ios|other)$")
    target_name: str | None = Field(default=None, max_length=500)
    target_url: str | None = Field(default=None, max_length=2000)
    exclude_target_id: str | None = None

    @model_validator(mode="after")
    def _require_name_or_url(self) -> "PreviousInvestigationSearchRequest":
        if not (self.target_name or "").strip() and not (self.target_url or "").strip():
            raise ValueError("Provide a target name or a target URL.")
        return self
