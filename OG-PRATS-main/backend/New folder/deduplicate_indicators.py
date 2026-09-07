"""Convenience entry point for Phase 2: Target Deduplication and
Complaint-to-Indicator Linking.

Run from the `backend/` directory after the historical import has completed:

    python deduplicate_indicators.py

Idempotent — safe to re-run. It rebuilds the Complaint-to-Indicator
occurrence map from scratch each time rather than double-counting.

This phase does NOT search or link Report Intelligence, does not assign
analysts, and does not create Work Items. It only builds the canonical
Indicator Registry and the Complaint-to-Indicator mapping.
"""

import logging

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.modules.historical_migration.deduplication_service import DeduplicationSummary, deduplicate


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = deduplicate(session)

    logging.getLogger(__name__).info("deduplication_completed", extra={"summary": summary})
    _print_summary(summary)


def _print_summary(summary: DeduplicationSummary) -> None:
    print("\nTarget Deduplication complete\n")
    print(f"  Total Imported Targets:   {summary.total_imported_targets}")
    print(f"  Unique Indicators:        {summary.unique_indicators}")
    print(f"  Duplicate Targets:        {summary.duplicate_targets}")
    print(f"  Duplicate Percentage:     {summary.duplicate_percentage}%")
    print(f"  Complaints Linked:        {summary.complaints_linked}")
    if summary.skipped_unnormalizable:
        print(f"  Skipped (unnormalizable): {summary.skipped_unnormalizable}")

    print("\n  Duplicates by platform:")
    labels = {
        "website": "Website", "telegram": "Telegram", "android": "Android",
        "ios": "iOS", "game_name": "Game Name",
    }
    for key, label in labels.items():
        dupes = summary.duplicates_by_platform.get(key, 0)
        unique = summary.unique_by_platform.get(key, 0)
        print(f"    {label + ' Duplicates:':<22} {dupes:>5}   (unique: {unique})")

    if summary.top_repeated:
        print("\n  Top 20 Most Repeated Indicators:")
        for indicator_type, value, complaint_count in summary.top_repeated:
            suffix = "complaint" if complaint_count == 1 else "complaints"
            print(f"    {value:<50} appears in {complaint_count:>3} {suffix}   [{indicator_type}]")


if __name__ == "__main__":
    main()
