"""Reconcile exact-match Work Items, reports, duplicates, and statuses
across every complaint.

    python sync_work_item_resolutions.py --dry-run     # preview, writes nothing (default)
    python sync_work_item_resolutions.py --apply        # apply
    python sync_work_item_resolutions.py --apply --log reconciliation_log.csv

For every group of Work Items sharing the same canonical (Platform +
normalized target) identity:
  1. If NO occurrence has a linked report, search Report Intelligence for
     a true-exact match (never the substring/"probable" tier) and link it
     if found -- applies even to single-occurrence groups.
  2. Propagate the strongest confirmed resolution
     (Completed+Report > Completed > Not Available > Pending) to every
     other member -- a valid report always beats an old Not Available.
  3. Never overwrites an Admin's manual correction.
  4. Never guesses -- a group with conflicting reports, or a Work Item
     with no confident report match, is left alone and reported, not
     forced.

Safe to run repeatedly: a second run on already-reconciled data reports
zero new changes, never creates duplicate reports/relationships.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import logging

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.modules.resolution.sync_service import SyncSummary, sync_exact_match_resolutions


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile exact-match Work Items, reports, duplicates, and statuses.")
    parser.add_argument("--apply", action="store_true", help="Apply changes (default is dry run).")
    parser.add_argument("--dry-run", action="store_true", help="Explicit no-op -- dry run is the default.")
    parser.add_argument("--log", default=None, help="Write a per-group reconciliation log to this CSV path.")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = sync_exact_match_resolutions(session, dry_run=not args.apply)

    _print_summary(summary, applied=args.apply)

    if args.log:
        _write_log(summary, args.log, applied=args.apply)
        print(f"\nReconciliation log written to: {args.log}")


def _print_summary(summary: SyncSummary, *, applied: bool) -> None:
    heading = "RECONCILIATION — APPLIED" if applied else "RECONCILIATION DRY RUN"
    print(f"\n{heading}\n")
    print(f"Exact Work Item groups:        {summary.exact_match_groups}")
    print(f"Work Items examined:           {summary.total_work_items_examined}")
    print(f"Work Items backfilled (indicator linked): {summary.work_items_backfilled_with_indicator}")
    print(f"Exact duplicate occurrences:   {summary.exact_duplicate_occurrences}")
    print()
    print(f"Existing report links:         {summary.existing_report_links}")
    print(f"New report matches:            {summary.new_report_matches}")
    print()
    print(f"Will mark Completed:           {summary.work_items_marked_completed}")
    print(f"Will mark Not Available:       {summary.work_items_marked_not_available}")
    print()
    print(f"Complaints affected:           {summary.complaints_recalculated}")
    print(f"Complaint relationships:       0 (not automated this run — see note below)")
    print()
    print(f"Conflicts requiring review:    {summary.groups_needing_manual_review}")
    print(f"No confident report match:     {summary.no_confident_report_match}")

    interesting = [o for o in summary.group_outcomes if o.resolution != "no_change" or o.updated_count]
    if interesting:
        print("\nGroup detail (first 50):")
        for o in interesting[:50]:
            print(f"\n  Canonical Target      : {o.canonical_target}")
            print(f"  Platform              : {o.platform}")
            print(f"  Original Complaint    : {o.original_complaint_number}")
            print(f"  Duplicate Complaints  : {[c for c in o.member_complaint_numbers if c != o.original_complaint_number]}")
            print(f"  Proposed Resolution   : {o.resolution}")
            if o.updated_count:
                print(f"  Work Items updated    : {o.updated_count}")

    print(
        "\nNote — complaint-level relationships (§7): this run identifies and\n"
        "reconciles Work Item-level exact matches only. Creating the\n"
        "complaint-to-complaint 'Duplicate Of' relationship is NOT automated\n"
        "here, since that decision has broader implications than a single\n"
        "Work Item and the task's own safety rule says never to guess. Use\n"
        "the existing 'Mark/Link Entire Complaint as Duplicate' feature in\n"
        "Complaint Details to create those relationships explicitly, once\n"
        "you've reviewed which complaints share exact-match Work Items above."
    )

    if not applied:
        print("\nDry run complete. Nothing was written. Re-run with --apply after reviewing the above.")


def _write_log(summary: SyncSummary, path: str, *, applied: bool) -> None:
    timestamp = dt.datetime.now(dt.timezone.utc).isoformat()
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "timestamp", "applied", "canonical_target", "platform", "original_complaint",
            "duplicate_complaints", "resolution", "work_items_updated",
        ])
        for o in summary.group_outcomes:
            writer.writerow([
                timestamp, applied, o.canonical_target, o.platform, o.original_complaint_number,
                ";".join(c for c in o.member_complaint_numbers if c != o.original_complaint_number),
                o.resolution, o.updated_count,
            ])


if __name__ == "__main__":
    main()
