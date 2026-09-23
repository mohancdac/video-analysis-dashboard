"""Repair Work Items whose Indicator was computed under the WRONG platform.

THE PROBLEM THIS FIXES
A Telegram link whose invite code contained a hyphen (or a percent-encoded
'+') used to fail the Telegram pattern and fall through to WEBSITE
handling. Website normalization keeps only the host, so

    https://telegram.me/+8aEd-Pw-NYMzMmNk   ->   "telegram.me"

The invite code is gone. Two consequences, both live in the data:

1. The Work Item can never match the same channel added correctly
   elsewhere -- the reported case where one link on a complaint was
   detected as a duplicate and its sibling was not.
2. Far worse: EVERY mis-detected Telegram link collapses onto the single
   identity "telegram.me", so unrelated channels silently share one
   Indicator and look like duplicates of each other.

WHY THE OTHER BACKFILL DOESN'T CATCH THESE
backfill_android_ios_indicators.py re-derives each Indicator using its
OWN indicator_type. These rows are type "website" holding a bare host, so
re-deriving them as a website changes nothing and they're skipped. The
authority here has to be the WORK ITEM's platform -- which the Core App
owns and gets right -- not the indicator's stale type.

WHAT THIS DOES
For every active Work Item, recompute its identity from its own platform
and URL. Where that disagrees with the Indicator it currently points at,
attach it to the correct Indicator (creating one if needed) and re-derive
its classification through the same resolve_new_work_item every new Work
Item already uses. An explicit Admin classification is never overwritten.

Indicators left with no Work Items are reported, not deleted -- removing
rows referenced by report_coverage or complaint_indicators is not
something to do automatically.

USAGE (from the backend folder)
    python scripts/repair_mismatched_indicators.py            # preview only
    python scripts/repair_mismatched_indicators.py --apply    # commit

Safe to re-run: a second pass finds nothing.
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.database.session import create_session_factory  # noqa: E402
from app.models.indicator import Indicator  # noqa: E402
from app.models.investigation_target import InvestigationTarget  # noqa: E402
from app.modules.historical_migration.normalization import normalize_indicator  # noqa: E402
from app.modules.resolution.new_work_item_resolution import resolve_new_work_item  # noqa: E402

# game_name isn't a Work Item platform -- these are the ones a Work Item
# can actually carry.
_PLATFORMS = ("website", "telegram", "android", "ios", "other")


def run(*, apply: bool) -> None:
    session = create_session_factory()()
    try:
        targets = session.scalars(
            select(InvestigationTarget).where(
                InvestigationTarget.deleted_at.is_(None),
                InvestigationTarget.platform.in_(_PLATFORMS),
            ).order_by(InvestigationTarget.created_at.asc())
        ).all()

        indicators_by_key: dict[tuple[str, str], Indicator] = {
            (i.indicator_type, i.normalized_value): i
            for i in session.scalars(select(Indicator)).all()
        }
        current_by_id = {i.id: i for i in indicators_by_key.values()}

        mismatched: list[tuple[InvestigationTarget, str, str]] = []
        for target in targets:
            raw = target.target_url or target.target_name
            if not raw:
                continue
            expected = normalize_indicator(target.platform, raw)
            current = current_by_id.get(target.indicator_id)
            current_value = current.normalized_value if current else None
            current_type = current.indicator_type if current else None
            if current_value != expected or current_type != target.platform:
                mismatched.append((target, current_value or "(none)", expected))

        if not mismatched:
            print("No mismatched Work Items found -- every indicator already matches its Work Item's platform.")
            session.rollback()
            return

        print(f"{len(mismatched)} Work Item(s) point at an indicator that disagrees with their platform:\n")
        by_wrong_value: dict[str, int] = defaultdict(int)
        for target, current_value, expected in mismatched:
            by_wrong_value[current_value] += 1

        for wrong_value, count in sorted(by_wrong_value.items(), key=lambda kv: -kv[1]):
            print(f"   {count:5}  currently identified as {wrong_value!r}")
        print()

        repointed = 0
        reclassified = 0
        for target, current_value, expected in mismatched:
            key = (target.platform, expected)
            indicator = indicators_by_key.get(key)
            if indicator is None:
                indicator = Indicator(indicator_type=target.platform, normalized_value=expected)
                session.add(indicator)
                session.flush()
                indicators_by_key[key] = indicator
                current_by_id[indicator.id] = indicator

            target.indicator_id = indicator.id
            repointed += 1

        # Committed BEFORE reclassifying: resolve_new_work_item searches
        # for sibling occurrences by indicator, so every re-point has to be
        # visible first. Reclassifying inside the same uncommitted batch
        # made an item look like the only occurrence of its channel and
        # come back "new_investigation" even though its sibling had just
        # been attached to the same indicator.
        session.flush()
        if apply:
            session.commit()

        # Re-derive classification for EVERY Work Item on an affected
        # indicator -- not only the repaired ones.
        #
        # A repaired item often becomes the OLDEST occurrence of its
        # corrected identity (its sibling may have been added later), so
        # it correctly resolves to "original". But that only makes sense
        # if the sibling is then resolved to "duplicate" -- and the
        # sibling was already pointing at the right indicator, so it is
        # not in the repaired list. Reclassifying only the repaired items
        # left the pair half-applied and stripped a real duplicate
        # relationship. Both sides of every affected group are resolved
        # here, oldest first, so the chain comes out the same as if the
        # data had always been correct.
        affected_indicator_ids = {t.indicator_id for t, _c, _e in mismatched}
        group_members = session.scalars(
            select(InvestigationTarget)
            .where(
                InvestigationTarget.indicator_id.in_(affected_indicator_ids),
                InvestigationTarget.deleted_at.is_(None),
            )
            .order_by(InvestigationTarget.created_at.asc())
        ).all()

        for target in group_members:
            if target.classification_source == "admin":
                continue  # an explicit Admin decision is never overwritten
            before = (target.investigation_classification, target.duplicate_of_target_id, target.status)
            resolve_new_work_item(session, target)
            after = (target.investigation_classification, target.duplicate_of_target_id, target.status)
            if before != after:
                label = target.target_url or target.target_name
                print(f"   [reclassify] {label}: {before[0]} -> {after[0]}")
                reclassified += 1

        orphaned = [
            i for i in indicators_by_key.values()
            if not session.scalar(
                select(InvestigationTarget.id).where(InvestigationTarget.indicator_id == i.id).limit(1)
            )
        ]

        print()
        print(f"Work Items re-pointed to the correct indicator: {repointed}")
        print(f"Work Items whose classification changed:        {reclassified}")
        print(f"Indicators now with no Work Items (left alone): {len(orphaned)}")

        if apply:
            session.commit()
            print("\nChanges committed.")
        else:
            session.rollback()
            print("\nDRY RUN -- nothing was saved. Re-run with --apply to commit.")
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Actually commit the changes (default is a dry run).")
    run(apply=parser.parse_args().apply)
