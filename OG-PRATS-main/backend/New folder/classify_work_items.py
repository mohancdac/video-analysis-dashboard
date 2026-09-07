"""Classify every Work Item as Original / Duplicate / Previously Not
Available / New Investigation / Pending Mapping.

    python classify_work_items.py

Idempotent — safe to re-run (e.g. after new complaints are imported or new
reports are linked). Never overwrites an Admin's manual correction.
"""

import logging

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.modules.resolution.classification_service import ClassificationRunSummary, classify_all_work_items


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = classify_all_work_items(session)

    logging.getLogger(__name__).info("work_item_classification_completed", extra={"summary": summary})
    _print_summary(summary)


def _print_summary(summary: ClassificationRunSummary) -> None:
    print("\nWork Item Classification complete\n")
    print(f"  Work Items examined:        {summary.work_items_examined}")
    print(f"  Classified this run:        {summary.classified}")
    print(f"  Skipped (Admin-locked):     {summary.skipped_admin_locked}")
    print(f"  Duplicate Occurrences:      {summary.duplicate_occurrences}  (originals never counted)")
    print("\n  By classification:")
    labels = {
        "original": "Original Investigation", "duplicate": "Duplicate / Previously Investigated",
        "previously_not_available": "Previously Not Available", "new_investigation": "New Investigation",
        "pending_mapping": "Pending Mapping",
    }
    for key, label in labels.items():
        print(f"    {label:<38} {summary.counts_by_classification.get(key, 0)}")


if __name__ == "__main__":
    main()
