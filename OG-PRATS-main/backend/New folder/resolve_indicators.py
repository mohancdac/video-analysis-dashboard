"""Run the Indicator Resolution Engine.

    python resolve_indicators.py

Computes exactly one Resolution for every Indicator, then re-derives every
complaint's status from those Resolutions. Idempotent — safe to re-run, and
should be re-run whenever new reports are indexed so Pending Mapping
indicators automatically become Existing Report without touching any
complaint data by hand.
"""

import logging

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.modules.resolution.resolution_service import (
    RESOLUTION_LABELS,
    ResolutionRunSummary,
    resolve_all,
)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = resolve_all(session)

    logging.getLogger(__name__).info("resolution_run_completed", extra={"summary": summary})
    _print_summary(summary)


def _print_summary(summary: ResolutionRunSummary) -> None:
    print("\nIndicator Resolution Engine complete\n")
    print(f"  Indicators examined:  {summary.indicators_examined}")
    print(f"  Resolutions created:  {summary.resolutions_created}")
    print(f"  Resolutions updated:  {summary.resolutions_updated}")
    print(f"  Unchanged:            {summary.resolutions_unchanged}")

    print("\n  Resolution breakdown:")
    for resolution_type, label in RESOLUTION_LABELS.items():
        print(f"    {label + ':':<24} {summary.counts_by_type.get(resolution_type, 0)}")

    print("\n  Complaint status (auto-derived):")
    print(f"    Complaints examined:   {summary.complaints_examined}")
    print(f"    Statuses changed:      {summary.complaints_changed}")
    for status in ("completed", "partially_completed", "pending"):
        print(f"    {status.replace('_', ' ').title() + ':':<24} {summary.complaint_status_counts.get(status, 0)}")


if __name__ == "__main__":
    main()
