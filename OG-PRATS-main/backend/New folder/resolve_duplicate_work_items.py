"""Retroactively resolve duplicate Work Items across the ENTIRE database.

Groups every Work Item by its normalized indicator (same identity rule
the rest of the app already uses -- normalize_indicator), then for each
group with more than one member, determines which one is the "original"
and marks the rest investigation_classification="duplicate" +
duplicate_of_target_id=<original>.

TIE-BREAKING RULES (exactly as specified):
  1. If any member's status is Completed or Not Available, that member
     (or members) becomes the original. If MULTIPLE members are each
     independently Completed/Not Available AND each has its own report
     link, ALL of those are treated as original -- never marked as a
     duplicate of each other.
  2. If no member is Completed/Not Available, but multiple members each
     have their own report link, all of those are treated as original.
  3. Otherwise (no Completed/Not Available, no independent reports),
     the member belonging to the LOWEST complaint number becomes the
     original.

NEVER touched, regardless of outcome:
  - status (a Work Item's own Pending/In Progress/etc is never changed)
  - report links (never created, removed, or reassigned)
  - re-verification / monitoring state
  - which Work Item is the "original" itself -- only the Work Items that
    become newly-classified as duplicates are touched, and only their
    investigation_classification + duplicate_of_target_id fields

Dry-run by default -- makes ZERO writes unless --apply is passed.

    python resolve_duplicate_work_items.py                  # dry-run (default)
    python resolve_duplicate_work_items.py --apply
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field

sys.path.insert(0, ".")


def _leading_int(complaint_number: str) -> tuple:
    """Sort key: numeric leading value first, then the full string as a
    tiebreaker -- '9-2026' sorts before '12-2026', not after."""

    m = re.match(r"^(\d+)", complaint_number or "")
    return (int(m.group(1)) if m else float("inf"), complaint_number or "")


@dataclass
class DuplicateGroup:
    indicator_key: tuple
    members: list = field(default_factory=list)  # list of dicts: target_id, complaint_number, status, has_report
    original_ids: list = field(default_factory=list)
    duplicate_ids: list = field(default_factory=list)
    reason: str = ""


def build_resolution_plan(session) -> list[DuplicateGroup]:
    from sqlalchemy import select

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget
    from app.models.report_link import ReportLink
    from app.modules.historical_migration.normalization import normalize_indicator

    targets = session.scalars(
        select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))
    ).all()
    complaints_by_id = {c.id: c for c in session.scalars(select(Complaint)).all()}

    report_link_target_ids = {
        rl.investigation_target_id
        for rl in session.scalars(select(ReportLink).where(ReportLink.report_document_id.is_not(None))).all()
    }

    groups: dict[tuple, list] = defaultdict(list)
    for t in targets:
        try:
            norm = normalize_indicator(t.platform, t.target_url or t.target_name)
        except Exception:  # noqa: BLE001 - one bad row must never abort the whole pass
            continue
        key = (t.platform, norm)
        complaint = complaints_by_id.get(t.complaint_id)
        groups[key].append({
            "target": t,
            "target_id": t.id,
            "complaint_number": complaint.complaint_number if complaint else "?",
            "status": t.status,
            "has_report": t.id in report_link_target_ids,
            "already_duplicate": t.investigation_classification == "duplicate",
        })

    plans: list[DuplicateGroup] = []

    for key, members in groups.items():
        if len(members) < 2:
            continue  # no duplicates possible -- exactly one Work Item for this indicator

        plan = DuplicateGroup(indicator_key=key, members=members)

        protected = [m for m in members if m["status"] in ("completed", "not_available")]

        if protected:
            with_own_report = [m for m in protected if m["has_report"]]
            if len(with_own_report) > 1:
                plan.original_ids = [m["target_id"] for m in with_own_report]
                plan.reason = f"{len(with_own_report)} members are each Completed/Not Available WITH their own report -- all treated as original"
                plan.duplicate_ids = [m["target_id"] for m in members if m["target_id"] not in plan.original_ids]
            else:
                original = protected[0]
                plan.original_ids = [original["target_id"]]
                plan.reason = f"Complaint {original['complaint_number']} is {original['status']} -- treated as original"
                plan.duplicate_ids = [m["target_id"] for m in members if m["target_id"] != original["target_id"]]
        else:
            with_own_report = [m for m in members if m["has_report"]]
            if len(with_own_report) > 1:
                plan.original_ids = [m["target_id"] for m in with_own_report]
                plan.reason = f"{len(with_own_report)} members each have their own report (none Completed/Not Available) -- all treated as original"
                plan.duplicate_ids = [m["target_id"] for m in members if m["target_id"] not in plan.original_ids]
            else:
                sorted_members = sorted(members, key=lambda m: _leading_int(m["complaint_number"]))
                original = sorted_members[0]
                plan.original_ids = [original["target_id"]]
                plan.reason = f"No Completed/Not Available/independent-report member -- lowest complaint number ({original['complaint_number']}) treated as original"
                plan.duplicate_ids = [m["target_id"] for m in members if m["target_id"] != original["target_id"]]

        newly_duplicate = [
            m for m in members
            if m["target_id"] in plan.duplicate_ids and not m["already_duplicate"]
        ]
        if newly_duplicate:
            plans.append(plan)

    return plans


def print_plan(plans: list[DuplicateGroup]) -> None:
    total_new_duplicates = sum(
        sum(1 for m in p.members if m["target_id"] in p.duplicate_ids and not m["already_duplicate"])
        for p in plans
    )
    print("=" * 70)
    print("DUPLICATE RESOLUTION -- DRY RUN")
    print("=" * 70)
    print(f"Groups with a new duplicate to reclassify: {len(plans)}")
    print(f"Total Work Items to newly mark as duplicate: {total_new_duplicates}")
    print()

    for p in plans:
        platform, norm = p.indicator_key
        print(f"[{platform}] {norm}")
        print(f"  Reason: {p.reason}")
        for m in p.members:
            role = "ORIGINAL" if m["target_id"] in p.original_ids else "DUPLICATE"
            already = " (already classified as duplicate -- unchanged)" if m["already_duplicate"] and role == "DUPLICATE" else ""
            print(
                f"    {role:9s} Complaint {m['complaint_number']:10s} "
                f"status={m['status']:15s} has_report={m['has_report']}{already}"
            )
        print()


def apply_plan(session, plans: list[DuplicateGroup]) -> dict:
    counts = {"reclassified": 0}
    for p in plans:
        original_id = p.original_ids[0]
        for m in p.members:
            if m["target_id"] in p.duplicate_ids and not m["already_duplicate"]:
                target = m["target"]
                target.investigation_classification = "duplicate"
                target.duplicate_of_target_id = original_id
                counts["reclassified"] += 1
    session.commit()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    from app.database.session import create_session_factory

    session = create_session_factory()()
    try:
        plans = build_resolution_plan(session)
        print_plan(plans)

        if args.apply:
            counts = apply_plan(session, plans)
            print(f"\nReclassified: {counts['reclassified']}")
        else:
            print("\nDRY RUN ONLY -- no changes were made. Re-run with --apply to perform them.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
