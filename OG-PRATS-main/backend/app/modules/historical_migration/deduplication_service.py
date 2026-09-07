"""Target Deduplication and Complaint-to-Indicator Linking (Phase 2).

Rebuilds the canonical Indicator Registry from the investigation targets
already imported by Phase 1, collapsing every way the same real-world
target was written into ONE Indicator, and recording every occurrence in
`complaint_indicators` so the original source rows stay auditable.

Deliberately does NOT touch Report Intelligence: this module never imports
`report_intelligence_*`, never reads `report_coverage`, and never sets
`primary_report_id`. Report linking is the next phase.

Indicator identity is (indicator_type, normalized_value) — so two Telegram
channels promoting the same website stay two separate Telegram Indicators
while their shared website collapses to one (Scenario 4).
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.complaint_indicator import ComplaintIndicator
from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget
from app.modules.historical_migration.normalization import normalize_indicator

logger = logging.getLogger(__name__)


@dataclass
class DeduplicationSummary:
    """Every figure the Phase 2 Import Summary must display."""

    total_imported_targets: int = 0
    unique_indicators: int = 0
    duplicate_targets: int = 0
    duplicate_percentage: float = 0.0
    duplicates_by_platform: dict[str, int] = field(default_factory=dict)
    unique_by_platform: dict[str, int] = field(default_factory=dict)
    top_repeated: list[tuple[str, str, int]] = field(default_factory=list)  # (type, value, complaint_count)
    complaints_linked: int = 0
    skipped_unnormalizable: int = 0


def deduplicate(session: Session, *, rebuild: bool = True) -> DeduplicationSummary:
    """Build the Indicator Registry and Complaint-to-Indicator map.

    `rebuild=True` clears `complaint_indicators` first so the operation is
    idempotent — running it twice produces the same result rather than
    doubling every occurrence. Indicators themselves are never deleted
    (other rows may already reference them); their counters are recomputed.
    """

    summary = DeduplicationSummary()

    if rebuild:
        session.execute(delete(ComplaintIndicator))
        session.flush()

    complaints_by_id = {
        complaint.id: complaint
        for complaint in session.scalars(select(Complaint).where(Complaint.deleted_at.is_(None))).all()
    }

    targets = session.scalars(
        select(InvestigationTarget)
        .where(InvestigationTarget.deleted_at.is_(None))
        .order_by(InvestigationTarget.created_at.asc())
    ).all()
    summary.total_imported_targets = len(targets)

    indicator_cache: dict[tuple[str, str], Indicator] = {
        (indicator.indicator_type, indicator.normalized_value): indicator
        for indicator in session.scalars(select(Indicator)).all()
    }

    # (indicator_key) -> set of complaint_ids, and -> total occurrences
    complaints_per_indicator: dict[tuple[str, str], set] = defaultdict(set)
    occurrences_per_indicator: dict[tuple[str, str], int] = defaultdict(int)
    # (complaint_id, indicator_key) -> next occurrence_index within that complaint
    occurrence_index_counter: dict[tuple, int] = defaultdict(int)
    linked_complaint_ids: set = set()
    raw_examples_per_indicator: dict[tuple[str, str], list[str]] = defaultdict(list)

    for target in targets:
        complaint = complaints_by_id.get(target.complaint_id)
        if complaint is None:
            continue

        raw_value = (target.target_url or target.target_name or "").strip()
        indicator_type = _indicator_type_for(target, raw_value)
        normalized_value = normalize_indicator(indicator_type, raw_value)
        if not normalized_value or normalized_value in (":", "game:"):
            summary.skipped_unnormalizable += 1
            continue

        key = (indicator_type, normalized_value)

        indicator = indicator_cache.get(key)
        if indicator is None:
            indicator = Indicator(
                indicator_type=indicator_type,
                normalized_value=normalized_value,
                raw_examples=json.dumps([raw_value]) if raw_value else None,
            )
            session.add(indicator)
            session.flush()  # assign id before ComplaintIndicator references it
            indicator_cache[key] = indicator

        if raw_value and raw_value not in raw_examples_per_indicator[key]:
            raw_examples_per_indicator[key].append(raw_value)

        # Point the existing Work Item at its canonical Indicator.
        target.indicator_id = indicator.id

        occurrence_index = occurrence_index_counter[(target.complaint_id, key)]
        occurrence_index_counter[(target.complaint_id, key)] += 1

        session.add(
            ComplaintIndicator(
                complaint_id=complaint.id,
                indicator_id=indicator.id,
                occurrence_index=occurrence_index,
                complaint_number=complaint.complaint_number,
                source_row=raw_value[:2000] or None,
                platform=target.platform,
                imported_date=complaint.received_date,
            )
        )

        complaints_per_indicator[key].add(complaint.id)
        occurrences_per_indicator[key] += 1
        linked_complaint_ids.add(complaint.id)

    # --- Recompute counters and finalize the summary --- #
    for key, indicator in indicator_cache.items():
        complaint_ids = complaints_per_indicator.get(key, set())
        indicator.occurrence_count = occurrences_per_indicator.get(key, 0)
        indicator.complaint_count = len(complaint_ids)
        if complaint_ids:
            latest = max(
                (complaints_by_id[cid] for cid in complaint_ids if cid in complaints_by_id),
                key=lambda c: (c.received_date or c.created_at.date(), c.created_at),
                default=None,
            )
            if latest is not None:
                indicator.last_seen_complaint_number = latest.complaint_number
        merged = raw_examples_per_indicator.get(key)
        if merged:
            indicator.raw_examples = json.dumps(merged[:20])

    used_keys = [key for key in indicator_cache if occurrences_per_indicator.get(key, 0) > 0]
    summary.unique_indicators = len(used_keys)
    summary.duplicate_targets = summary.total_imported_targets - summary.unique_indicators - summary.skipped_unnormalizable
    if summary.total_imported_targets:
        summary.duplicate_percentage = round(
            100.0 * summary.duplicate_targets / summary.total_imported_targets, 1
        )
    summary.complaints_linked = len(linked_complaint_ids)

    for indicator_type in ("website", "telegram", "android", "ios", "game_name"):
        type_keys = [k for k in used_keys if k[0] == indicator_type]
        unique_count = len(type_keys)
        total_occurrences = sum(occurrences_per_indicator[k] for k in type_keys)
        summary.unique_by_platform[indicator_type] = unique_count
        summary.duplicates_by_platform[indicator_type] = max(0, total_occurrences - unique_count)

    summary.top_repeated = sorted(
        (
            (key[0], key[1], len(complaints_per_indicator[key]))
            for key in used_keys
        ),
        key=lambda row: -row[2],
    )[:20]

    session.commit()
    return summary


def _indicator_type_for(target: InvestigationTarget, raw_value: str) -> str:
    """A target's indicator type follows its platform, except that a
    website-platform Work Item holding only a bare game name (no URL at
    all) is a game_name indicator — otherwise unrelated game titles would
    be normalized as if they were domains."""

    platform = (target.platform or "website").lower()
    if platform in ("android", "ios", "telegram"):
        return platform
    looks_like_target = "." in raw_value or "/" in raw_value or raw_value.startswith("@")
    return "website" if looks_like_target else "game_name"
