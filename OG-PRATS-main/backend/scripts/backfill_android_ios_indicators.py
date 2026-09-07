"""One-time backfill: merge Indicator rows that an OLDER normalization
incorrectly split apart, now that normalize_indicator correctly
recognizes:

- Android: just the Play Store package ID, ignoring locale/tracking
  query parameters (hl=, gl=, referrer=, etc.)
- iOS: just the numeric App Store ID, ignoring the locale path segment
  and display-name slug
- Telegram: t.me, telegram.me, telegram.dog, and the web client
  (web.telegram.org / web.telegram.com) as the SAME identity for the
  same channel/user, including the web client's fragment-based URL shape

WHY THIS IS NEEDED, SEPARATELY FROM THE CODE FIX:
The code fix (app/modules/historical_migration/normalization.py) only
changes what a BRAND NEW target computes. An existing target created
before that fix still points at its OLD indicator row, whose
normalized_value was computed the old way. A newly-created or re-added
target for the same real target now correctly normalizes to the fixed
canonical form -- a DIFFERENT string than the old indicator's stored
value -- so find_or_create_indicator creates ANOTHER new indicator
instead of finding the existing one, and duplicate detection still
fails for that pair even with the code fix in place. Reconciling
existing data is this script's job.

WHAT THIS DOES:
1. For every Android/iOS/Telegram Indicator, recompute its
   normalized_value with the CURRENT normalize_indicator.
2. Group indicators by (type, new normalized_value). Any group with more
   than one existing Indicator row is a split that must be merged: the
   OLDEST indicator in the group becomes canonical; every other row is
   merged into it and then removed.
3. Every foreign key into indicators.id (investigation_targets,
   report_coverage, complaint_indicators, indicator_resolutions) is
   re-pointed onto the canonical row first, resolving the handful of
   uniqueness constraints those tables have along the way. Nothing here
   deletes a Work Item, a report link, or a complaint occurrence record
   -- rows are re-pointed, not dropped (except an exact-duplicate
   report_coverage/indicator_resolution row that would otherwise violate
   a unique constraint once both sides point at the same indicator).
4. Every indicator's normalized_value is corrected to match the current
   rules, whether or not it needed a merge.
5. Finally, for every investigation_target that just changed which
   indicator it points to, AND whose classification was machine-decided
   (classification_source == "auto" -- an explicit Admin classification
   is never touched), classification is RE-DERIVED using the exact same
   resolve_new_work_item function every new Work Item's classification
   already goes through -- processed oldest-first per merged group, so
   the correct chain (first occurrence = Original, later ones =
   Duplicate, linked to the SAME report) comes out the same as if they'd
   all been created under the current, correct normalization from the
   start. The UNTOUCHED canonical Work Item (the one that didn't move to
   a different indicator) is never re-classified -- only ones that
   actually moved.

USAGE:
    python scripts/backfill_android_ios_indicators.py            # preview only, changes nothing
    python scripts/backfill_android_ios_indicators.py --apply    # actually commits the changes

Safe to run more than once -- a second run finds nothing left to merge
and reports zero changes.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database.session import create_session_factory  # noqa: E402
from app.models.complaint_indicator import ComplaintIndicator  # noqa: E402
from app.models.indicator import Indicator  # noqa: E402
from app.models.indicator_resolution import IndicatorResolution  # noqa: E402
from app.models.investigation_target import InvestigationTarget  # noqa: E402
from app.models.report_coverage import ReportCoverage  # noqa: E402
from app.modules.historical_migration.normalization import normalize_indicator  # noqa: E402
from app.modules.resolution.new_work_item_resolution import resolve_new_work_item  # noqa: E402

_TARGET_TYPES = ("android", "ios", "telegram")


def _merge_report_coverage(session: Session, canonical_id, redundant_id) -> None:
    existing_pairs = {
        (row.report_document_id, row.relationship_type)
        for row in session.scalars(select(ReportCoverage).where(ReportCoverage.indicator_id == canonical_id)).all()
    }
    for row in session.scalars(select(ReportCoverage).where(ReportCoverage.indicator_id == redundant_id)).all():
        key = (row.report_document_id, row.relationship_type)
        if key in existing_pairs:
            session.delete(row)  # canonical already has this exact coverage row
        else:
            row.indicator_id = canonical_id
            existing_pairs.add(key)


def _merge_complaint_indicators(session: Session, canonical_id, redundant_id) -> None:
    used_occurrences: dict = defaultdict(set)
    for row in session.scalars(select(ComplaintIndicator).where(ComplaintIndicator.indicator_id == canonical_id)).all():
        used_occurrences[row.complaint_id].add(row.occurrence_index)
    for row in session.scalars(select(ComplaintIndicator).where(ComplaintIndicator.indicator_id == redundant_id)).all():
        occ = row.occurrence_index
        while occ in used_occurrences[row.complaint_id]:
            occ += 1  # keep every raw occurrence row -- shift into the next free slot rather than dropping it
        row.indicator_id = canonical_id
        row.occurrence_index = occ
        used_occurrences[row.complaint_id].add(occ)


def _merge_indicator_resolution(session: Session, canonical_id, redundant_id) -> None:
    canonical_has_one = session.scalar(
        select(IndicatorResolution).where(IndicatorResolution.indicator_id == canonical_id)
    ) is not None
    redundant_row = session.scalar(select(IndicatorResolution).where(IndicatorResolution.indicator_id == redundant_id))
    if redundant_row is None:
        return
    if canonical_has_one:
        session.delete(redundant_row)  # canonical's own resolution is authoritative
    else:
        redundant_row.indicator_id = canonical_id


def run(*, apply: bool) -> None:
    session = create_session_factory()()
    try:
        indicators = session.scalars(select(Indicator).where(Indicator.indicator_type.in_(_TARGET_TYPES))).all()

        # raw_examples is never actually populated by the normal creation
        # path (find_or_create_indicator only ever sets normalized_value) --
        # re-deriving from it would mean re-normalizing an ALREADY-normalized
        # string, double-prefixing it (android:android:...). The one place a
        # genuine original raw value still exists is an actual linked Work
        # Item's own target_url, so that's what's used here instead.
        sample_raw_value_by_indicator_id: dict = {}
        if indicators:
            indicator_ids = [i.id for i in indicators]
            for target in session.scalars(
                select(InvestigationTarget)
                .where(InvestigationTarget.indicator_id.in_(indicator_ids))
                .order_by(InvestigationTarget.created_at.asc())
            ).all():
                sample_raw_value_by_indicator_id.setdefault(target.indicator_id, target.target_url or target.target_name)

        groups: dict[tuple[str, str], list[Indicator]] = defaultdict(list)
        skipped_no_sample = 0
        for indicator in indicators:
            sample_raw_value = sample_raw_value_by_indicator_id.get(indicator.id)
            if not sample_raw_value:
                # No Work Item is linked to this indicator at all -- nothing
                # to re-derive its identity from, so it's left completely
                # untouched rather than guessed at.
                skipped_no_sample += 1
                groups[(indicator.indicator_type, indicator.normalized_value)].append(indicator)
                continue
            new_value = normalize_indicator(indicator.indicator_type, sample_raw_value)
            groups[(indicator.indicator_type, new_value)].append(indicator)

        merge_count = 0
        renormalize_only_count = 0
        retargeted_ids: set = set()

        for (indicator_type, new_value), group in groups.items():
            group.sort(key=lambda i: i.created_at)
            canonical = group[0]

            for redundant in group[1:]:
                print(f"  [merge] {indicator_type}:{redundant.normalized_value!r} -> {indicator_type}:{new_value!r} "
                      f"(indicator {redundant.id} -> {canonical.id})")
                merge_count += 1

                moved_targets = session.scalars(
                    select(InvestigationTarget).where(InvestigationTarget.indicator_id == redundant.id)
                ).all()
                for target in moved_targets:
                    target.indicator_id = canonical.id
                    retargeted_ids.add(target.id)

                _merge_report_coverage(session, canonical.id, redundant.id)
                _merge_complaint_indicators(session, canonical.id, redundant.id)
                _merge_indicator_resolution(session, canonical.id, redundant.id)

                canonical.occurrence_count = (canonical.occurrence_count or 0) + (redundant.occurrence_count or 0)
                canonical_examples = json.loads(canonical.raw_examples) if canonical.raw_examples else []
                redundant_examples = json.loads(redundant.raw_examples) if redundant.raw_examples else []
                merged_examples = list(dict.fromkeys(canonical_examples + redundant_examples))[:20]
                canonical.raw_examples = json.dumps(merged_examples)

                session.flush()  # the redundant row's FKs must be empty before it's deleted
                session.delete(redundant)
                session.flush()  # ...and gone before canonical is ever renamed onto its old value, below

            # Renamed LAST, only once every conflicting row in this group has
            # already been merged away -- renaming first would collide with
            # a redundant indicator's normalized_value that still exists at
            # that moment, even though it's about to be deleted moments later.
            if canonical.normalized_value != new_value:
                print(f"  [renormalize] {indicator_type}:{canonical.normalized_value!r} -> {new_value!r}")
                canonical.normalized_value = new_value
                renormalize_only_count += 1

        session.flush()

        # Re-derive classification ONLY for Work Items that actually moved
        # onto a different indicator just now -- never the canonical
        # target(s) that stayed put, whose classification didn't depend on
        # anything that changed here and must not be re-decided (re-running
        # resolve_new_work_item on an untouched "Original" risks downgrading
        # it if its own Report Intelligence match isn't independently
        # re-findable, which is a real risk this backfill must never take).
        # Processed oldest-first so a group of 3+ merged targets chains
        # correctly (second-oldest becomes Duplicate of the true original,
        # third-oldest becomes Duplicate of whichever is earliest, etc.).
        reclassified_count = 0
        if retargeted_ids:
            moved_targets_ordered = session.scalars(
                select(InvestigationTarget)
                .where(InvestigationTarget.id.in_(retargeted_ids), InvestigationTarget.deleted_at.is_(None))
                .order_by(InvestigationTarget.created_at.asc())
            ).all()
            for target in moved_targets_ordered:
                if target.classification_source == "admin":
                    continue  # an explicit Admin decision is never overwritten by this backfill
                before = (target.investigation_classification, target.duplicate_of_target_id, target.status)
                resolve_new_work_item(session, target)
                after = (target.investigation_classification, target.duplicate_of_target_id, target.status)
                if before != after:
                    print(f"  [reclassify] Work Item {target.id}: {before} -> {after}")
                    reclassified_count += 1

        print()
        print(f"Indicators merged: {merge_count}")
        print(f"Indicators re-normalized only (no merge needed): {renormalize_only_count}")
        print(f"Indicators with no linked Work Item at all (left untouched): {skipped_no_sample}")
        print(f"Work Items reclassified: {reclassified_count}")

        if apply:
            session.commit()
            print("\nChanges committed.")
        else:
            session.rollback()
            print("\nDRY RUN -- nothing was saved. Re-run with --apply to commit these changes.")
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Actually commit the changes (default is a dry run).")
    args = parser.parse_args()
    run(apply=args.apply)
