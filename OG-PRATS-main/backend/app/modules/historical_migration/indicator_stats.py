"""Operational coverage classification for the Indicator Registry.

Replaces the raw developer statistics (repeated-occurrence counts) with the
four operational buckets an investigator actually acts on. Read-only with
respect to Report Intelligence — this never searches or opens reports, it
only reads `indicators.primary_report_id` / verification fields that the
migration engine already populated.

Bucket rules, in priority order:

    Already Covered      primary_report_id is set (a report is linked)
    Not Available        previously verified unavailable, still recent
    Needs Reverification previously unavailable, older than the threshold
    Pending Mapping      everything else — no report linked yet
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.complaint_indicator import ComplaintIndicator
from app.models.indicator import Indicator

# Matches the decision engine's CASE 4 threshold.
REVERIFICATION_THRESHOLD_DAYS = 90

COVERED = "already_covered"
NOT_AVAILABLE = "not_available"
NEEDS_REVERIFICATION = "needs_reverification"
PENDING_MAPPING = "pending_mapping"

# An indicator counts as "resolved" for complaint-status purposes when it
# either has a report linked or was confirmed unavailable — both mean no
# further investigation work is outstanding.
RESOLVED_BUCKETS = frozenset({COVERED, NOT_AVAILABLE})

_TOP_N = 10


def classify_indicator(indicator: Indicator, *, now: dt.datetime | None = None) -> str:
    """Return which operational bucket one indicator falls into."""

    if indicator.primary_report_id is not None:
        return COVERED

    if (indicator.last_verification_status or "").lower() == "not_available":
        if _is_stale(indicator.last_verified_at, now=now):
            return NEEDS_REVERIFICATION
        return NOT_AVAILABLE

    if indicator.coverage_status == "needs_reverification":
        return NEEDS_REVERIFICATION

    return PENDING_MAPPING


def _is_stale(last_verified_at: dt.datetime | None, *, now: dt.datetime | None = None) -> bool:
    """An unknown verification date is treated as stale — it cannot be
    demonstrated to be recent, so it must be re-checked."""

    if last_verified_at is None:
        return True
    current = now or dt.datetime.now(dt.timezone.utc)
    if last_verified_at.tzinfo is None:
        last_verified_at = last_verified_at.replace(tzinfo=dt.timezone.utc)
    return last_verified_at < current - dt.timedelta(days=REVERIFICATION_THRESHOLD_DAYS)


def indicator_registry_stats(session: Session) -> dict[str, Any]:
    """The operational figures the dashboard displays."""

    total_imported_targets = session.scalar(select(func.count()).select_from(ComplaintIndicator)) or 0

    # Fetch the in-use indicators via a join rather than round-tripping their
    # IDs back into an IN clause — one query, and no dependence on how a
    # driver marshals UUIDs.
    used_indicators = session.scalars(
        select(Indicator).join(ComplaintIndicator, ComplaintIndicator.indicator_id == Indicator.id).distinct()
    ).all()
    unique_indicators = len(used_indicators)
    duplicate_occurrences = max(0, total_imported_targets - unique_indicators)

    buckets = {COVERED: 0, NOT_AVAILABLE: 0, NEEDS_REVERIFICATION: 0, PENDING_MAPPING: 0}
    now = dt.datetime.now(dt.timezone.utc)
    for indicator in used_indicators:
        buckets[classify_indicator(indicator, now=now)] += 1

    return {
        "unique_indicators": unique_indicators,
        "duplicate_occurrences": duplicate_occurrences,
        "already_covered": buckets[COVERED],
        "not_available": buckets[NOT_AVAILABLE],
        "needs_reverification": buckets[NEEDS_REVERIFICATION],
        "pending_mapping": buckets[PENDING_MAPPING],
        "top_repeated_targets": _top_repeated(session, indicator_type=None),
        "top_repeated_telegram": _top_repeated(session, indicator_type="telegram"),
        "top_repeated_websites": _top_repeated(session, indicator_type="website"),
    }


def _top_repeated(session: Session, *, indicator_type: str | None) -> list[dict[str, Any]]:
    """Most-repeated indicators, ranked by DISTINCT complaints referencing
    them, each tagged with its operational bucket."""

    complaint_count = func.count(func.distinct(ComplaintIndicator.complaint_id)).label("complaint_count")

    statement = (
        select(Indicator, complaint_count)
        .join(ComplaintIndicator, ComplaintIndicator.indicator_id == Indicator.id)
        .group_by(Indicator.id)
        .having(func.count(func.distinct(ComplaintIndicator.complaint_id)) > 1)
        .order_by(complaint_count.desc())
        .limit(_TOP_N)
    )
    if indicator_type is not None:
        statement = statement.where(Indicator.indicator_type == indicator_type)

    now = dt.datetime.now(dt.timezone.utc)
    return [
        {
            "indicator_type": indicator.indicator_type,
            "normalized_value": indicator.normalized_value,
            "complaint_count": count,
            "coverage": classify_indicator(indicator, now=now),
        }
        for indicator, count in session.execute(statement).all()
    ]
