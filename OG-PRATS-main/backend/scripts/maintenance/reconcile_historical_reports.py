"""One-time reconciliation of historical Work Items against reports that
already exist.

    # preview only -- writes nothing (this is the DEFAULT)
    python -m scripts.maintenance.reconcile_historical_reports

    # apply, committing every 100 groups
    python -m scripts.maintenance.reconcile_historical_reports --apply

    # apply and keep a per-group CSV audit trail
    python -m scripts.maintenance.reconcile_historical_reports --apply --log reconcile.csv

WHAT IT REPAIRS. Work Items created before live synchronization existed:
the same underlying target investigated and reported on under one
complaint, while an identical occurrence on another complaint sat at
Pending with no report attached.

    Complaint 73  example.com  Completed  Report R1
    Complaint 81  example.com  Pending    (no report)      -> Completed, R1
    Complaint 95  example.com  Pending    (no report)      -> Completed, R1

HOW IT MATCHES. By indicator_id -- the project's one canonical target
identity. `https://example.com`, `http://www.example.com/` and
`example.com` are already a single Indicator row before this runs. There
is no second normalization and no fuzzy/substring matching anywhere in
this path.

SAFETY. It runs reconcile_indicator_group, the identical function live
report ingestion runs, so historical and new data follow one set of rules.
It never creates a report, never creates a ReportLink, never touches
analyst assignment, never contacts the Telegram Scraper, Evidence API,
Web Scraper, Web Investigator or re-verification, never creates an
external job, and never deletes anything. An Admin's manual correction
(classification_source='admin') is never overwritten, and a group whose
occurrences are backed by two different reports is left untouched and
reported rather than guessed at.

It is safe to run twice: the second run finds the associations already in
place and reports zero changes.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import sys

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.modules.resolution.sync_service import SyncSummary, sync_exact_match_resolutions


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Reconcile historical Work Items against reports that already exist.",
    )
    parser.add_argument(
        "--apply", action="store_true",
        help="Actually write the changes. Without this the run is a preview and nothing is committed.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Explicit no-op: a dry run is already the default.",
    )
    parser.add_argument(
        "--batch-size", type=int, default=100,
        help="Commit every N reconciled groups when applying, so a large database is not "
             "reconciled inside one enormous transaction. Ignored during a dry run.",
    )
    parser.add_argument("--log", default=None, help="Write a per-group CSV audit trail to this path.")
    args = parser.parse_args()

    if args.apply and args.dry_run:
        print("--apply and --dry-run contradict each other. Pick one.", file=sys.stderr)
        return 2

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = sync_exact_match_resolutions(
            session, dry_run=not args.apply, batch_size=args.batch_size,
        )

    _print_summary(summary, applied=args.apply)
    if args.log:
        _write_log(summary, args.log, applied=args.apply)
        print(f"\nPer-group audit trail written to: {args.log}")

    return 1 if summary.errors else 0


def _print_summary(summary: SyncSummary, *, applied: bool) -> None:
    # Label the mutating rows honestly: in a dry run nothing has happened
    # yet, and "Work Items updated: 512" on a preview reads as a
    # completed action.
    verb = "" if applied else "would be "
    print("\nHistorical Report Reconciliation — " + ("APPLIED" if applied else "DRY RUN"))
    print("=" * 52)
    print(f"Scanned Work Items:            {summary.total_work_items_examined:,}")
    print(f"Matching target groups:        {summary.exact_match_groups:,}")
    print(f"Duplicate occurrences:         {summary.exact_duplicate_occurrences:,}")
    print(f"Indicators backfilled:         {summary.work_items_backfilled_with_indicator:,}")
    print()
    print(f"Work Items already correct:    {summary.work_items_already_correct:,}")
    print(f"Work Items {verb}updated:{'':<8}{summary.work_items_updated:,}")
    print(f"Report associations {verb}created: {summary.report_associations_created:,}")
    print(f"Statuses {verb}updated:{'':<10}{summary.statuses_updated:,}")
    print(f"  ... marked Completed:        {summary.work_items_marked_completed:,}")
    print(f"  ... marked Not Available:    {summary.work_items_marked_not_available:,}")
    print(f"Complaints recalculated:       {summary.complaints_recalculated:,}")
    print()
    print(f"Skipped (Admin-locked):        {summary.work_items_skipped_admin_locked:,}")
    print(f"Conflicts (left untouched):    {summary.groups_needing_manual_review:,}")
    print(f"No confident report match:     {summary.no_confident_report_match:,}")
    print(f"Errors:                        {summary.errors:,}")

    if summary.conflict_detail:
        print("\nConflicts requiring manual review:")
        for detail in summary.conflict_detail[:50]:
            print(f"  - {detail}")
        if len(summary.conflict_detail) > 50:
            print(f"  ... and {len(summary.conflict_detail) - 50:,} more (see --log).")

    if summary.error_detail:
        print("\nErrors:")
        for detail in summary.error_detail[:50]:
            print(f"  - {detail}")

    changed = [o for o in summary.group_outcomes if o.updated_count]
    if changed:
        print(f"\nGroups {verb}changed (first 25 of {len(changed):,}):")
        for outcome in changed[:25]:
            others = [c for c in outcome.member_complaint_numbers if c != outcome.original_complaint_number]
            print(f"\n  {outcome.canonical_target}  [{outcome.platform}]")
            print(f"    Resolution        : {outcome.resolution}")
            print(f"    Work Items updated: {outcome.updated_count}")
            print(f"    Complaints        : {', '.join(str(c) for c in others[:12])}")

    if not applied:
        print("\nDry run complete. NOTHING was written.")
        print("Re-run with --apply once you are satisfied with the above.")


def _write_log(summary: SyncSummary, path: str, *, applied: bool) -> None:
    timestamp = dt.datetime.now(dt.timezone.utc).isoformat()
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "timestamp", "applied", "canonical_target", "platform",
            "original_complaint", "member_complaints", "resolution", "work_items_updated",
        ])
        for outcome in summary.group_outcomes:
            writer.writerow([
                timestamp, applied, outcome.canonical_target, outcome.platform,
                outcome.original_complaint_number,
                ";".join(str(c) for c in outcome.member_complaint_numbers),
                outcome.resolution, outcome.updated_count,
            ])


if __name__ == "__main__":
    raise SystemExit(main())
