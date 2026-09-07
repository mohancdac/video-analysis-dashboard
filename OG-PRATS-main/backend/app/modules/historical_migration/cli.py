"""Command-line entry point for the Historical Complaint Migration engine.

One-time utility — NOT the daily complaint creation workflow.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.modules.historical_migration.migration_service import MigrationSummary, migrate

DEFAULT_SHEET = "Status - 06 August 2026"


def main() -> None:
    parser = argparse.ArgumentParser(description="Import the historical Assignment Status register.")
    parser.add_argument("xlsx_path", type=Path, help="Path to Assignment_Status.xlsx")
    parser.add_argument(
        "--sheet", default=DEFAULT_SHEET,
        help=f"Worksheet name to import (default: {DEFAULT_SHEET!r}).",
    )
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    if not args.xlsx_path.is_file():
        raise SystemExit(f"Register not found: {args.xlsx_path}")

    with create_session_factory()() as session:
        summary = migrate(session, args.xlsx_path, args.sheet)

    logging.getLogger(__name__).info("historical_migration_completed", extra={"summary": summary})
    _print_summary(summary)


def _print_summary(summary: MigrationSummary) -> None:
    print("\nHistorical Complaint Migration complete\n")
    print(f"  Total Complaints Imported:            {summary.total_complaints_imported}")
    print(f"  Continuation Rows:                    {summary.continuation_rows}")
    print(f"  Total Targets Extracted:              {summary.total_targets_extracted}")
    print(f"  Unique Indicators:                    {summary.unique_indicators}")
    print(f"  Duplicate Indicators Within Complaint:{summary.duplicate_indicators_within_complaint}")
    print(f"  Reports Linked:                       {summary.reports_linked}")
    print(f"  Reports Reused:                       {summary.reports_reused}")
    print(f"  Related Reports Found:                {summary.related_reports_found}")
    print(f"  Needs Reverification:                 {summary.needs_reverification}")
    print(f"  Pending Mapping:                      {summary.pending_mapping}")
    print(f"  New Investigations:                   {summary.new_investigations}")
    print(f"  Possible Matches:                     {summary.possible_matches}")
    if summary.complaints_skipped_already_existing:
        print(
            f"\n  (Note: {summary.complaints_skipped_already_existing} complaint number(s) appeared more than once "
            "in the register — reused the existing complaint rather than creating a duplicate.)"
        )
    if summary.possible_match_details:
        print("\n  Possible Matches (admin decides — never auto-merged):")
        for detail in summary.possible_match_details[:20]:
            print(f"    - {detail}")
        if len(summary.possible_match_details) > 20:
            print(f"    ... and {len(summary.possible_match_details) - 20} more")


if __name__ == "__main__":
    main()
