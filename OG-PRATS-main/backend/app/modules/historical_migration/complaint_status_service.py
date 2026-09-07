"""Recalculate Complaint Status from the resolution state of its targets.

    All targets resolved (report linked or confirmed Not Available) -> Completed
    Some resolved, some not                                          -> Partially Completed
    None resolved                                                    -> Pending
    No targets at all                                                -> left untouched

IMPORTANT — this is an EXPLICIT, one-time operation invoked from the CLI.
It deliberately does NOT re-enable `_recompute_complaint_status` in the
complaints repository, which an earlier phase turned into a no-op so that
Admins could set complaint status by hand. Re-enabling automatic recompute
on every write would silently overwrite those manual decisions on the next
edit. Running this script is therefore a conscious "re-derive from the
registry" action, not a behavioural change to the daily workflow.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget
from app.modules.historical_migration.indicator_stats import RESOLVED_BUCKETS, classify_indicator

logger = logging.getLogger(__name__)

STATUS_PENDING = "pending"
STATUS_PARTIALLY_COMPLETED = "partially_completed"
STATUS_COMPLETED = "completed"


@dataclass
class StatusRecalculationSummary:
    complaints_examined: int = 0
    complaints_changed: int = 0
    skipped_no_targets: int = 0
    resulting_counts: dict[str, int] = field(default_factory=dict)
    changes: list[tuple[str, str, str]] = field(default_factory=list)  # (number, old, new)


def derive_complaint_status(resolved: int, total: int) -> str | None:
    """Return the status a complaint should hold, or None to leave it alone."""

    if total == 0:
        return None
    if resolved == total:
        return STATUS_COMPLETED
    if resolved == 0:
        return STATUS_PENDING
    return STATUS_PARTIALLY_COMPLETED


def recalculate_complaint_statuses(session: Session, *, dry_run: bool = False) -> StatusRecalculationSummary:
    """Re-derive every active complaint's status from its targets' indicators."""

    summary = StatusRecalculationSummary()
    now = dt.datetime.now(dt.timezone.utc)

    indicators_by_id = {
        indicator.id: indicator for indicator in session.scalars(select(Indicator)).all()
    }
    bucket_cache: dict[object, str] = {
        indicator_id: classify_indicator(indicator, now=now)
        for indicator_id, indicator in indicators_by_id.items()
    }

    targets_by_complaint: dict[object, list[InvestigationTarget]] = {}
    for target in session.scalars(
        select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))
    ).all():
        targets_by_complaint.setdefault(target.complaint_id, []).append(target)

    for complaint in session.scalars(
        select(Complaint).where(Complaint.deleted_at.is_(None))
    ).all():
        summary.complaints_examined += 1
        targets = targets_by_complaint.get(complaint.id, [])
        if not targets:
            summary.skipped_no_targets += 1
            continue

        resolved = 0
        for target in targets:
            bucket = bucket_cache.get(target.indicator_id)
            if bucket is not None and bucket in RESOLVED_BUCKETS:
                resolved += 1
            elif target.status == "not_available":
                # A target explicitly marked unavailable is resolved even if
                # its indicator carries no verification snapshot.
                resolved += 1

        new_status = derive_complaint_status(resolved, len(targets))
        if new_status is None:
            continue

        summary.resulting_counts[new_status] = summary.resulting_counts.get(new_status, 0) + 1
        if new_status != complaint.status:
            summary.changes.append((complaint.complaint_number, complaint.status, new_status))
            summary.complaints_changed += 1
            if not dry_run:
                complaint.status = new_status

    if dry_run:
        session.rollback()
    else:
        session.commit()
    return summary
