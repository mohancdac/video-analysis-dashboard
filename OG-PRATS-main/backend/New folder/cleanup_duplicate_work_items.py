"""Remove Work Items duplicated by re-running the historical importer
before it was made idempotent.

    python cleanup_duplicate_work_items.py             # DRY RUN — default
    python cleanup_duplicate_work_items.py --apply      # perform the cleanup

This is NARROWLY SCOPED: it only removes a work item when another ACTIVE
work item on the SAME complaint, SAME platform, and SAME indicator already
exists (an exact re-import duplicate) — never for two legitimately
different targets, and never across different complaints (that's the
historical-duplicate relationship, a different concept, untouched here).

The earliest-created row in each group is always kept — including its
report link, if any — so no report reference or analyst work is lost.
"""

from __future__ import annotations

import argparse
import datetime as dt
from collections import defaultdict

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.models.report_link import ReportLink


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove exact re-import duplicate Work Items.")
    parser.add_argument("--apply", action="store_true", help="Actually perform the cleanup (default is dry run).")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        targets = session.scalars(
            select(InvestigationTarget)
            .where(InvestigationTarget.deleted_at.is_(None), InvestigationTarget.indicator_id.is_not(None))
            .order_by(InvestigationTarget.created_at.asc())
        ).all()

        groups: dict[tuple, list[InvestigationTarget]] = defaultdict(list)
        for target in targets:
            groups[(target.complaint_id, target.platform, target.indicator_id)].append(target)

        to_remove: list[InvestigationTarget] = []
        to_keep_ids: set = set()
        for group in groups.values():
            if len(group) <= 1:
                continue
            to_keep_ids.add(group[0].id)
            to_remove.extend(group[1:])

        if not to_remove:
            print("\nNo exact re-import duplicate Work Items found — nothing to clean up.")
            return

        remove_ids = {t.id for t in to_remove}
        report_links_lost = session.scalars(
            select(ReportLink).where(ReportLink.investigation_target_id.in_(remove_ids))
        ).all()

        complaint_ids = {t.complaint_id for t in to_remove}
        complaint_numbers = sorted(
            session.scalars(
                select(Complaint.complaint_number).where(Complaint.id.in_(complaint_ids))
            ).all()
        )

        mode = "APPLY" if args.apply else "DRY RUN — nothing will be written"
        print(f"\nDuplicate Work Item cleanup ({mode})\n")
        print(f"  Duplicate Work Items to remove:  {len(to_remove)}")
        print(f"  Originals kept:                  {len(to_keep_ids)}")
        print(f"  Affected complaints:             {len(complaint_ids)}")
        if report_links_lost:
            print(f"  ⚠️  {len(report_links_lost)} of the removed rows carry a report link.")
            print("      Each such group's ORIGINAL (earliest) row is kept — verify none of these")
            print("      report links were actually on a later duplicate that should have been kept:")
            for link in report_links_lost[:15]:
                print(f"        report_link on target {link.investigation_target_id}: {link.google_doc_url}")

        print("\n  Example records to remove (up to 15):")
        for target in to_remove[:15]:
            print(
                f"    id={target.id}  complaint={target.complaint_id}  platform={target.platform}  "
                f"name={target.target_name!r}  reason=exact duplicate of an earlier Work Item on the same "
                f"complaint (same platform + indicator)"
            )
        if len(to_remove) > 15:
            print(f"    ... and {len(to_remove) - 15} more")

        if complaint_numbers:
            shown = ", ".join(complaint_numbers[:25])
            more = f" ... and {len(complaint_numbers) - 25} more" if len(complaint_numbers) > 25 else ""
            print(f"\n  Affected complaint numbers: {shown}{more}")

        if not args.apply:
            print("\n  Dry run complete. Re-run with --apply to perform the cleanup.")
            return

        for target in to_remove:
            target.deleted_at = dt.datetime.now(dt.timezone.utc)
        session.commit()

        print(f"\n  Cleanup applied: {len(to_remove)} duplicate Work Item(s) soft-deleted.")
        print("  Originals, report links, complaints and all other data preserved.")


if __name__ == "__main__":
    main()
