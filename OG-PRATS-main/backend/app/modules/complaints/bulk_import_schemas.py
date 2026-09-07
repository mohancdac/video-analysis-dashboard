"""Request/response schemas for Bulk Investigation Target Import."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class BulkImportGroupCommit(BaseModel):
    """One finalized (possibly admin-edited) group, ready to become one Work Item."""

    model_config = ConfigDict(extra="forbid")

    platform: str = Field(pattern="^(website|telegram|android|ios|other)$")
    target_url: str = Field(min_length=1, max_length=2000)
    target_name: str | None = Field(default=None, max_length=500)
    source_urls: list[str] = Field(default_factory=list)
    redirect_chain: list[str] = Field(default_factory=list)
    assigned_to_user_id: str | None = None
    availability: str = Field(
        default="reachable",
        pattern="^(reachable|needs_manual_verification|confirmed_offline|not_checked)$",
    )


class BulkImportCommitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    groups: list[BulkImportGroupCommit] = Field(min_length=1)
