"""Clear the historical-import placeholder remark ("Imported by Historical
Complaint Migration engine.") from existing Complaints and Work Items.

    python cleanup_migration_remarks.py             # DRY RUN — default
    python cleanup_migration_remarks.py --apply      # perform the cleanup

Only clears a remark when it is an EXACT match (after stripping whitespace)
to the known placeholder text. Any remark an Admin or Analyst has actually
written — including one that happens to start the same way but has more
text appended — is left completely untouched.
"""

from __future__ import annotations

import argparse

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget

_PLACEHOLDER = "Imported by Historical Complaint Migration engine."


def main() -> None:
    parser = argparse.ArgumentParser(description="Clear the historical-import placeholder remark.")
    parser.add_argument("--apply", action="store_true", help="Actually perform the cleanup (default is dry run).")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        complaints = session.scalars(
            select(Complaint).where(Complaint.remarks == _PLACEHOLDER)
        ).all()
        targets = session.scalars(
            select(InvestigationTarget).where(InvestigationTarget.remarks == _PLACEHOLDER)
        ).all()

        mode = "APPLY" if args.apply else "DRY RUN — nothing will be written"
        print(f"\nMigration placeholder remark cleanup ({mode})\n")
        print(f"  Complaints with the exact placeholder remark:   {len(complaints)}")
        print(f"  Work Items with the exact placeholder remark:   {len(targets)}")

        if complaints:
            print("\n  Complaints:", ", ".join(c.complaint_number for c in complaints[:25]))
            if len(complaints) > 25:
                print(f"    ... and {len(complaints) - 25} more")
        if targets:
            print(f"\n  Work Items (showing up to 10):")
            for t in targets[:10]:
                print(f"    id={t.id}  platform={t.platform}  target={t.target_name!r}")
            if len(targets) > 10:
                print(f"    ... and {len(targets) - 10} more")

        if not args.apply:
            print("\n  Dry run complete. Re-run with --apply to perform the cleanup.")
            return

        for c in complaints:
            c.remarks = None
        for t in targets:
            t.remarks = None
        session.commit()

        print(f"\n  Cleanup applied: {len(complaints)} complaint(s) + {len(targets)} Work Item(s) cleared.")
        print("  No other remark text was touched.")


if __name__ == "__main__":
    main()
