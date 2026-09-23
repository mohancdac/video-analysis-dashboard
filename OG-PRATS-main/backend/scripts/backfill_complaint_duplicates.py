"""Populate complaint-level duplicate links for existing data.

A complaint is a duplicate of another only when it names EXACTLY the same
set of targets -- same count, same links. See
app/modules/complaints/complaint_duplicate_service for the full rule.

New and edited complaints maintain this automatically; this is the
one-time pass over records that predate it.

    python scripts/backfill_complaint_duplicates.py            # preview
    python scripts/backfill_complaint_duplicates.py --apply    # commit
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import create_session_factory  # noqa: E402
from app.models.complaint import Complaint  # noqa: E402
from app.modules.complaints.complaint_duplicate_service import recompute_all  # noqa: E402


def run(*, apply: bool) -> None:
    session = create_session_factory()()
    try:
        result = recompute_all(session)
        print(f"Complaints examined:            {result['complaints']}")
        print(f"Newly linked as duplicates:     {result['newly_linked']}")
        print(f"Links cleared (no longer equal): {result['cleared']}")

        if result["newly_linked"]:
            print("\nNewly linked:")
            for complaint in session.query(Complaint).filter(
                Complaint.duplicate_of_complaint_id.isnot(None),
                Complaint.deleted_at.is_(None),
            ).all():
                original = session.get(Complaint, complaint.duplicate_of_complaint_id)
                print(f"   {complaint.complaint_number}  ->  duplicate of  {original.complaint_number if original else '?'}")

        if apply:
            session.commit()
            print("\nChanges committed.")
        else:
            session.rollback()
            print("\nDRY RUN -- nothing was saved. Re-run with --apply to commit.")
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Actually commit the changes (default is a dry run).")
    run(apply=parser.parse_args().apply)
