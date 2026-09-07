"""Recalculate Complaint Status from its Work Items' own status field.

Run from the `backend/` directory:

    python recalculate_complaint_status.py --dry-run   # preview, changes nothing
    python recalculate_complaint_status.py             # apply

This is for manual/bulk reconciliation only. Normal day-to-day operations
(editing a Work Item, linking/unlinking a report, any status-affecting
action) already recalculate the parent Complaint automatically — you do
NOT need to run this script for the UI to reflect current status.
"""

import argparse
import logging

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.modules.resolution.resolution_service import (
    ComplaintStatusRecalcSummary,
    recalculate_all_complaint_statuses,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Re-derive complaint status from Work Item status.")
    parser.add_argument("--dry-run", action="store_true", help="Show what would change without writing.")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = recalculate_all_complaint_statuses(session, dry_run=args.dry_run)

    logging.getLogger(__name__).info("complaint_status_recalculated", extra={"summary": summary})
    _print_summary(summary, dry_run=args.dry_run)


def _print_summary(summary: ComplaintStatusRecalcSummary, *, dry_run: bool) -> None:
    heading = "Complaint Status recalculation (DRY RUN — nothing written)" if dry_run else "Complaint Status recalculated"
    print(f"\n{heading}\n")
    print(f"  Complaints examined:      {summary.complaints_examined}")
    print(f"  Complaints changed:       {summary.complaints_changed}")
    print(f"  Skipped (no work items):  {summary.skipped_no_targets}")

    if summary.resulting_counts:
        print("\n  Resulting status distribution:")
        for status in ("completed", "partially_completed", "pending", "not_available"):
            print(f"    {status.replace('_', ' ').title():<22} {summary.resulting_counts.get(status, 0)}")

    if summary.changes:
        print(f"\n  First {min(20, len(summary.changes))} change(s):")
        for number, old, new in summary.changes[:20]:
            print(f"    {number:<16} {old:<20} -> {new}")
        if len(summary.changes) > 20:
            print(f"    ... and {len(summary.changes) - 20} more")


if __name__ == "__main__":
    main()
