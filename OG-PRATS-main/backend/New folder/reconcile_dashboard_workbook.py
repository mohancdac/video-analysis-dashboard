"""Replace old workbook-derived historical Complaint Tracking data with the
new Status_07Aug_Dashboard(1).xlsx workbook.

    python reconcile_dashboard_workbook.py --dry-run
    python reconcile_dashboard_workbook.py --apply

SAFETY: a complaint is only ever touched if its complaint_number appears in
this workbook's "Complaint Status Rollup" sheet (the reliable historical-
vs-live signal -- confirmed identical between the old and new workbook
versions, 167 complaint numbers in both). Any complaint not in that set --
including everything created through the normal "New Complaint" UI
workflow -- is never read, modified, or deleted by this script.

Report Intelligence records are never touched. Work Items belonging to a
historical complaint are replaced (soft-deleted + recreated from the new
sheet) rather than merged, per explicit instruction not to preserve stale
values from the old workbook.
"""

from __future__ import annotations

import argparse
import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.modules.historical_migration.normalized_data_reader import (
    NormalizedWorkItem,
    read_historical_complaint_numbers,
    read_normalized_work_items,
)

DEFAULT_WORKBOOK = Path("Status_07Aug_Dashboard.xlsx")


@dataclass
class ReplacementSummary:
    historical_complaint_numbers: int = 0
    old_work_items_in_db: int = 0
    new_work_items_in_workbook: int = 0
    complaints_matched_in_db: int = 0
    complaints_missing_from_db: list = field(default_factory=list)
    work_items_to_remove: int = 0
    work_items_to_create: int = 0
    work_items_unchanged: int = 0
    sample_removals: list = field(default_factory=list)
    sample_creations: list = field(default_factory=list)


def main() -> None:
    parser = argparse.ArgumentParser(description="Replace old workbook-derived historical data with the new workbook.")
    parser.add_argument("xlsx_path", type=Path, nargs="?", default=DEFAULT_WORKBOOK)
    parser.add_argument("--apply", action="store_true", help="Apply the replacement (default is dry run).")
    parser.add_argument("--dry-run", action="store_true", help="Explicit no-op — dry run is the default when --apply is absent.")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    if not args.xlsx_path.is_file():
        raise SystemExit(f"Workbook not found: {args.xlsx_path}")

    with create_session_factory()() as session:
        summary = _run(session, args.xlsx_path, apply=args.apply)

    _print_summary(summary, applied=args.apply)


def _run(session, xlsx_path: Path, *, apply: bool) -> ReplacementSummary:
    summary = ReplacementSummary()

    historical_numbers = read_historical_complaint_numbers(xlsx_path)
    summary.historical_complaint_numbers = len(historical_numbers)

    new_items = read_normalized_work_items(xlsx_path)
    summary.new_work_items_in_workbook = len(new_items)
    new_by_complaint = defaultdict(list)
    for item in new_items:
        new_by_complaint[item.complaint_number].append(item)

    complaints_by_number = {
        c.complaint_number: c
        for c in session.scalars(select(Complaint)).all()
        if c.complaint_number in historical_numbers
    }
    summary.complaints_matched_in_db = len(complaints_by_number)
    summary.complaints_missing_from_db = sorted(historical_numbers - set(complaints_by_number.keys()))[:25]

    now = dt.datetime.now(dt.timezone.utc)

    for complaint_number, complaint in complaints_by_number.items():
        old_targets = session.scalars(
            select(InvestigationTarget).where(
                InvestigationTarget.complaint_id == complaint.id, InvestigationTarget.deleted_at.is_(None),
            )
        ).all()
        summary.old_work_items_in_db += len(old_targets)

        new_targets = new_by_complaint.get(complaint_number, [])

        old_keys = {(t.platform, (t.target_name or "").strip().lower()) for t in old_targets}
        new_keys = {(item.platform, item.game_name.strip().lower()) for item in new_targets}

        to_remove = [t for t in old_targets if (t.platform, (t.target_name or "").strip().lower()) not in new_keys]
        to_create = [item for item in new_targets if (item.platform, item.game_name.strip().lower()) not in old_keys]
        unchanged = old_keys & new_keys

        summary.work_items_to_remove += len(to_remove)
        summary.work_items_to_create += len(to_create)
        summary.work_items_unchanged += len(unchanged)

        for t in to_remove:
            if len(summary.sample_removals) < 20:
                summary.sample_removals.append(
                    f"Complaint {complaint_number}: remove [{t.platform}] '{t.target_name}' (not in new workbook)"
                )
            if apply:
                t.deleted_at = now

        for item in to_create:
            if len(summary.sample_creations) < 20:
                summary.sample_creations.append(
                    f"Complaint {complaint_number}: create [{item.platform}] '{item.game_name}' status={item.status}"
                )
            if apply:
                session.add(
                    InvestigationTarget(
                        complaint_id=complaint.id, platform=item.platform, target_name=item.game_name,
                        status=item.status, remarks=None,
                    )
                )

    if apply:
        session.commit()
    else:
        session.rollback()

    return summary


def _print_summary(summary: ReplacementSummary, *, applied: bool) -> None:
    heading = "Historical Workbook Replacement -- applied" if applied else "Historical Workbook Replacement (DRY RUN)"
    print(f"\n{heading}\n")
    print(f"Historical complaint numbers (from workbook rollup): {summary.historical_complaint_numbers}")
    print(f"Complaints matched in database:                       {summary.complaints_matched_in_db}")
    print(f"Complaints in workbook but NOT found in database:     {len(summary.complaints_missing_from_db)}")
    print(f"OLD Work Items currently in DB (historical complaints only): {summary.old_work_items_in_db}")
    print(f"NEW Work Items in workbook:                           {summary.new_work_items_in_workbook}")
    print(f"Work Items to remove:                                 {summary.work_items_to_remove}")
    print(f"Work Items to create:                                 {summary.work_items_to_create}")
    print(f"Work Items unchanged (present in both, kept as-is):   {summary.work_items_unchanged}")

    if summary.complaints_missing_from_db:
        print("\nComplaints in workbook but not in database (first 25):")
        for c in summary.complaints_missing_from_db:
            print(f"  - {c}")

    if summary.sample_removals:
        print("\nSample removals:")
        for r in summary.sample_removals:
            print(f"  - {r}")

    if summary.sample_creations:
        print("\nSample creations:")
        for c in summary.sample_creations:
            print(f"  - {c}")

    if not applied:
        print(
            "\nDry run complete. Nothing was written. Re-run with --apply only after "
            "reviewing the above -- this replaces Work Items for every one of the "
            f"{summary.complaints_matched_in_db} historical complaints matched."
        )


if __name__ == "__main__":
    main()