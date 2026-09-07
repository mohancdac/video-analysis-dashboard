"""Normalize inconsistent complaint number formats (e.g. '12/2026' -> '12-2026',
an off-year typo like '85-2027' -> '85-2026') so portal search works
consistently.

Dry-run by default -- makes ZERO database writes unless --apply is passed.

WHAT COUNTS AS NORMALIZABLE (touched):
  A number, any separator (/ . \\ or none), then a 4-digit year that is
  either the dominant year across the whole complaints table, OR clearly
  a one-digit-off typo of it (e.g. dominant=2026, found=2027/2028/2025).
  Examples: "12/2026", "12.2026", "85-2027" (typo for 85-2026).

WHAT COUNTS AS AD-HOC (never touched):
  Anything that doesn't match {digits}{separator}{4-digit-year} at all --
  e.g. a bare "1" with no year, or a genuinely different numbering scheme.
  These are left completely alone, per explicit instruction.

SAFETY: since complaint_number has NO database-level unique constraint,
a rename that collides with an EXISTING different complaint's number would
not error -- it would silently create two complaints sharing one number,
which is the exact confusion this script exists to fix. Every such
collision is detected and refused automatically; never renamed, always
flagged for manual review instead.

    python normalize_complaint_numbers.py                  # dry-run (default)
    python normalize_complaint_numbers.py --apply
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from dataclasses import dataclass

sys.path.insert(0, ".")


_PATTERN = re.compile(r"^(\d+)\s*([-/.\\]?)\s*(\d{4})$")


@dataclass
class RenamePlan:
    complaint_id: str
    old_number: str
    new_number: str
    reason: str
    conflict: bool = False
    conflict_with_id: str | None = None


def _dominant_year(all_numbers: list[str]) -> str | None:
    years = []
    for n in all_numbers:
        m = _PATTERN.match(n.strip())
        if m:
            years.append(m.group(3))
    if not years:
        return None
    return Counter(years).most_common(1)[0][0]


def build_rename_plan(session) -> list[RenamePlan]:
    from sqlalchemy import select
    from app.models.complaint import Complaint

    complaints = session.scalars(select(Complaint).where(Complaint.deleted_at.is_(None))).all()
    all_numbers = [c.complaint_number for c in complaints]
    by_number: dict[str, list] = {}
    for c in complaints:
        by_number.setdefault(c.complaint_number, []).append(c)

    dominant_year = _dominant_year(all_numbers)
    if dominant_year is None:
        return []

    plans: list[RenamePlan] = []

    for c in complaints:
        raw = c.complaint_number.strip()
        m = _PATTERN.match(raw)
        if not m:
            continue  # ad-hoc -- e.g. a bare "1" with no year -- never touched

        number_part, separator, year_part = m.groups()

        year_is_off_by_one = False
        try:
            year_is_off_by_one = abs(int(year_part) - int(dominant_year)) == 1
        except ValueError:
            pass

        needs_separator_fix = separator != "-"
        needs_year_fix = year_part != dominant_year and year_is_off_by_one

        if not needs_separator_fix and not needs_year_fix:
            continue  # already in the canonical format, or a year that's too different to assume a typo

        new_year = dominant_year if needs_year_fix else year_part
        new_number = f"{number_part}-{new_year}"

        if new_number == raw:
            continue

        reasons = []
        if needs_separator_fix:
            reasons.append(f"separator '{separator or '(none)'}' -> '-'")
        if needs_year_fix:
            reasons.append(f"year {year_part} -> {new_year} (likely typo)")

        plan = RenamePlan(
            complaint_id=str(c.id), old_number=raw, new_number=new_number, reason="; ".join(reasons),
        )

        # Conflict check: does another, DIFFERENT complaint already use the target number?
        existing_at_target = by_number.get(new_number, [])
        other_owners = [x for x in existing_at_target if x.id != c.id]
        if other_owners:
            plan.conflict = True
            plan.conflict_with_id = str(other_owners[0].id)

        plans.append(plan)

    return plans


def print_plan(plans: list[RenamePlan]) -> None:
    safe = [p for p in plans if not p.conflict]
    conflicts = [p for p in plans if p.conflict]

    print("=" * 70)
    print("COMPLAINT NUMBER NORMALIZATION -- DRY RUN")
    print("=" * 70)
    print(f"Total renames proposed: {len(plans)}")
    print(f"  Safe to apply:  {len(safe)}")
    print(f"  CONFLICTS (will NOT be renamed automatically): {len(conflicts)}")
    print()

    if safe:
        print("SAFE RENAMES:")
        for p in safe:
            print(f"  {p.old_number!r} -> {p.new_number!r}   ({p.reason})")

    if conflicts:
        print("\nCONFLICTS -- another complaint already uses the target number, skipped:")
        for p in conflicts:
            print(f"  {p.old_number!r} -> {p.new_number!r} WOULD COLLIDE with complaint id={p.conflict_with_id}")
            print(f"    Manual review required -- these may be genuine duplicates needing a merge decision.")


def apply_plan(session, plans: list[RenamePlan]) -> dict:
    from uuid import UUID

    from app.models.complaint import Complaint

    counts = {"renamed": 0, "skipped_conflicts": 0}
    for p in plans:
        if p.conflict:
            counts["skipped_conflicts"] += 1
            continue
        complaint = session.get(Complaint, UUID(p.complaint_id))
        if complaint is None:
            continue
        complaint.complaint_number = p.new_number
        counts["renamed"] += 1

    session.commit()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    from app.database.session import create_session_factory

    session = create_session_factory()()
    try:
        plans = build_rename_plan(session)
        print_plan(plans)

        if args.apply:
            safe_count = sum(1 for p in plans if not p.conflict)
            if safe_count == 0:
                print("\nNo safe renames to apply.")
            else:
                print(f"\nApplying {safe_count} safe rename(s)...")
                counts = apply_plan(session, plans)
                print(f"Renamed: {counts['renamed']}")
                print(f"Skipped (conflicts, unchanged): {counts['skipped_conflicts']}")
        else:
            print("\nDRY RUN ONLY -- no changes were made. Re-run with --apply to perform the SAFE renames only.")
            print("Conflicts are never auto-applied, even with --apply.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
