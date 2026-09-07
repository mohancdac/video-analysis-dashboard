"""Reproduce a bulk Work Item entry failure directly, with the full
traceback printed here instead of being swallowed by the API's generic
error response.

    python diagnose_bulk_entry.py <complaint_id_or_number> "pasted text"

Example:
    python diagnose_bulk_entry.py 999 "https://t.me/channel_one
https://t.me/channel_two"

Writes to the database exactly like the real endpoint would (this is not
a dry run) -- only run it once you're ready to actually add these Work
Items, or point it at a throwaway/test complaint.
"""

from __future__ import annotations

import sys
import traceback

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.complaint import Complaint


def main() -> None:
    if len(sys.argv) >= 2 and sys.argv[1] == "--list":
        settings = get_settings()
        configure_logging("WARNING")
        with create_session_factory()() as session:
            numbers = session.scalars(
                select(Complaint.complaint_number).where(Complaint.deleted_at.is_(None)).limit(20)
            ).all()
            print("Sample ACTIVE complaint numbers actually in your database:")
            for n in numbers:
                print(f"  {n!r}")
        return

    if len(sys.argv) < 3:
        print(__doc__)
        print("\nOr run: python diagnose_bulk_entry.py --list")
        print("to see real complaint numbers from your database.")
        raise SystemExit(1)

    complaint_ref = sys.argv[1]
    text = sys.argv[2]

    settings = get_settings()
    configure_logging("WARNING")

    with create_session_factory()() as session:
        complaint = session.scalar(
            select(Complaint).where(
                Complaint.complaint_number == complaint_ref, Complaint.deleted_at.is_(None)
            )
        )
        if complaint is None:
            # Maybe they passed an actual UUID instead of a complaint number.
            try:
                import uuid
                candidate = session.get(Complaint, uuid.UUID(complaint_ref))
                if candidate is not None and candidate.deleted_at is None:
                    complaint = candidate
            except (ValueError, TypeError):
                complaint = None
        if complaint is None:
            print(f"No ACTIVE complaint found with number or id {complaint_ref!r}.")
            print("(It may exist but be soft-deleted — check Deleted Complaints in the app,")
            print("or run --list to see other active complaint numbers.)")
            raise SystemExit(1)

        print(f"Using complaint {complaint.complaint_number} ({complaint.id})\n")
        print("Pasted text:")
        print(text)
        print()

        from app.modules.complaints.repository import bulk_add_targets

        try:
            result = bulk_add_targets(session, complaint.id, text)
            print("SUCCESS:")
            print(result["summary"])
        except Exception:
            print("FAILED -- full traceback below:\n")
            traceback.print_exc()


if __name__ == "__main__":
    main()