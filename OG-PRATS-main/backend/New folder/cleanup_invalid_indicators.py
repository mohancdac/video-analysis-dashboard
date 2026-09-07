"""Inspect and (optionally) remove invalid spreadsheet-artifact indicators.

    python cleanup_invalid_indicators.py             # DRY RUN — nothing is written
    python cleanup_invalid_indicators.py --apply     # perform the cleanup

Dry run is the DEFAULT — `--apply` is required to write anything.

Only indicators quarantined by migration 0023 as `invalid_artifact` are
touched ('s.no', 'status', column headers, ...). Legitimate complaints,
work items, reports and Report Intelligence data are never deleted: work
items pointing at an invalid indicator simply have `indicator_id` cleared,
so the complaint and its history remain fully intact.
"""

from __future__ import annotations

import argparse

from sqlalchemy import delete, func, select, update

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.complaint import Complaint
from app.models.complaint_indicator import ComplaintIndicator
from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget

INVALID_STATUS = "invalid_artifact"


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove invalid spreadsheet-artifact indicators.")
    parser.add_argument("--apply", action="store_true", help="Actually perform the cleanup (default is dry run).")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        invalid = session.scalars(
            select(Indicator).where(Indicator.coverage_status == INVALID_STATUS)
        ).all()

        if not invalid:
            print("\nNo invalid artifact indicators found — nothing to clean up.")
            print("(If you expected some, run `alembic upgrade head` first so migration 0023 can flag them.)")
            return

        invalid_ids = [indicator.id for indicator in invalid]

        affected_targets = session.scalars(
            select(InvestigationTarget).where(InvestigationTarget.indicator_id.in_(invalid_ids))
        ).all()
        affected_complaint_ids = {t.complaint_id for t in affected_targets}
        complaint_numbers = sorted(
            session.scalars(
                select(Complaint.complaint_number).where(Complaint.id.in_(affected_complaint_ids))
            ).all()
        ) if affected_complaint_ids else []

        occurrence_count = session.scalar(
            select(func.count()).select_from(ComplaintIndicator).where(
                ComplaintIndicator.indicator_id.in_(invalid_ids)
            )
        ) or 0

        mode = "APPLY" if args.apply else "DRY RUN — nothing will be written"
        print(f"\nInvalid indicator cleanup ({mode})\n")
        print(f"  Invalid indicators found:        {len(invalid)}")
        print(f"  Occurrence rows to remove:       {occurrence_count}")
        print(f"  Work items to unlink:            {len(affected_targets)}")
        print(f"  Affected complaints:             {len(affected_complaint_ids)}")

        print("\n  Records to remove:")
        for indicator in invalid[:40]:
            print(f"    [{indicator.indicator_type}] {indicator.normalized_value}")
            print("        Reason: spreadsheet metadata, not an investigation target")
        if len(invalid) > 40:
            print(f"    ... and {len(invalid) - 40} more")

        if complaint_numbers:
            shown = ", ".join(complaint_numbers[:25])
            more = f" ... and {len(complaint_numbers) - 25} more" if len(complaint_numbers) > 25 else ""
            print(f"\n  Affected complaints: {shown}{more}")
            print("  (These complaints are NOT deleted — only the bad indicator link is cleared.)")

        if not args.apply:
            print("\n  Dry run complete. Re-run with --apply to perform the cleanup.")
            return

        session.execute(
            update(InvestigationTarget)
            .where(InvestigationTarget.indicator_id.in_(invalid_ids))
            .values(indicator_id=None)
        )
        session.execute(delete(ComplaintIndicator).where(ComplaintIndicator.indicator_id.in_(invalid_ids)))
        session.execute(delete(Indicator).where(Indicator.id.in_(invalid_ids)))
        session.commit()

        print(f"\n  Cleanup applied: {len(invalid)} invalid indicator(s) removed.")
        print("  All complaints, work items and reports preserved.")


if __name__ == "__main__":
    main()
