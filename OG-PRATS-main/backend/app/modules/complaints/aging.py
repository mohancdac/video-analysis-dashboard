"""Work Item aging computation -- one shared definition of thresholds and
human-readable formatting, used by every caller (Work Items list,
Complaint detail, Dashboard) so they can never disagree.

Only PENDING, non-duplicate targets participate in aging at all --
Completed/Not Available/Duplicate targets are excluded entirely by
`is_active_for_aging`, matching the explicit status rule.
"""

from __future__ import annotations

import datetime as dt

from app.models.investigation_target import InvestigationTarget

UNASSIGNED_LOW = "unassigned_low"      # < 4h
UNASSIGNED_MEDIUM = "unassigned_medium"  # 4-24h
UNASSIGNED_HIGH = "unassigned_high"     # > 24h

PENDING_LOW = "pending_low"        # < 24h
PENDING_MEDIUM = "pending_medium"  # 24-48h
PENDING_HIGH = "pending_high"      # > 48h


def is_active_for_aging(target: InvestigationTarget) -> bool:
    """Only Pending, non-duplicate targets age. Completed, Not Available,
    and Duplicate-classified targets never participate, regardless of
    what their raw .status happens to be."""

    if target.status != "pending":
        return False
    if target.investigation_classification == "duplicate":
        return False
    return True


def format_duration(delta: dt.timedelta) -> str:
    """Human-readable: '2h', '8h', '1d 5h', '3d'. Never shows minutes for
    anything over an hour, and never shows 0h/0d components."""

    total_minutes = max(0, int(delta.total_seconds() // 60))
    days, rem_minutes = divmod(total_minutes, 24 * 60)
    hours, minutes = divmod(rem_minutes, 60)

    if days > 0:
        return f"{days}d {hours}h" if hours else f"{days}d"
    if hours > 0:
        return f"{hours}h"
    return f"{minutes}m" if minutes > 0 else "0m"


def compute_unassigned_aging(target: InvestigationTarget, now: dt.datetime | None = None) -> dict | None:
    """None if the target isn't active-for-aging, or is assigned. Only
    unassigned, active Work Items age this way -- once assigned, this
    stops applying (pending aging takes over instead, see below)."""

    if not is_active_for_aging(target) or target.assigned_to_user_id is not None:
        return None

    now = now or dt.datetime.now(dt.timezone.utc)
    since = target.created_at
    if since.tzinfo is None:
        since = since.replace(tzinfo=dt.timezone.utc)
    delta = now - since
    hours = delta.total_seconds() / 3600

    if hours < 4:
        level = UNASSIGNED_LOW
    elif hours < 24:
        level = UNASSIGNED_MEDIUM
    else:
        level = UNASSIGNED_HIGH

    return {
        "level": level,
        "since": since.isoformat(),
        "duration": format_duration(delta),
        "hours": round(hours, 1),
    }


def compute_pending_aging(target: InvestigationTarget, now: dt.datetime | None = None) -> dict | None:
    """None if the target isn't active-for-aging. Applies whether or not
    it's assigned -- an assigned-but-still-pending Work Item is exactly
    the "forgotten while handling something else" case this feature
    exists for."""

    if not is_active_for_aging(target):
        return None

    now = now or dt.datetime.now(dt.timezone.utc)
    since = target.pending_since or target.created_at
    if since.tzinfo is None:
        since = since.replace(tzinfo=dt.timezone.utc)
    delta = now - since
    hours = delta.total_seconds() / 3600

    if hours < 24:
        level = PENDING_LOW
    elif hours < 48:
        level = PENDING_MEDIUM
    else:
        level = PENDING_HIGH

    return {
        "level": level,
        "since": since.isoformat(),
        "duration": format_duration(delta),
        "hours": round(hours, 1),
    }
