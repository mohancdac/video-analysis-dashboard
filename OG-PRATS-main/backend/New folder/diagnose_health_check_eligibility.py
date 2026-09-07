"""READ-ONLY diagnostic -- makes ZERO writes.

Produces exactly the counts requested before any health-check fix:
  Pending Website Work Items
  Pending Website Work Items with no health check
  Not Available Website Work Items
  Not Available Website Work Items currently due
  Not Available Website Work Items not yet due
  Available Website Work Items

Also separately flags Work Items with NO IndicatorReverification row at
all (never checked even once) vs ones that have a row but are stuck.
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")


def main() -> None:
    import datetime as dt

    from sqlalchemy import select

    from app.database.session import create_session_factory
    from app.models.investigation_target import InvestigationTarget
    from app.models.reverification import IndicatorReverification

    session = create_session_factory()()
    try:
        website_targets = session.scalars(
            select(InvestigationTarget).where(
                InvestigationTarget.platform == "website", InvestigationTarget.deleted_at.is_(None),
            )
        ).all()

        reverif_by_target = {
            r.target_id: r
            for r in session.scalars(select(IndicatorReverification)).all()
        }

        now = dt.datetime.now(dt.timezone.utc)

        pending = [t for t in website_targets if t.status == "pending"]
        not_available = [t for t in website_targets if t.status == "not_available"]

        # "Available" is a HEALTH-CHECK concept (current_health_status),
        # not a target.status value -- run_initial_check never touches
        # target.status regardless of result, so a Pending Work Item whose
        # health check already found it available must be excluded from
        # "still needs checking", not miscounted as still-pending-for-check.
        already_available = [
            t for t in pending
            if reverif_by_target.get(t.id) and reverif_by_target[t.id].current_health_status == "available"
        ]
        pending_for_check = [t for t in pending if t not in already_available]

        pending_no_check = [t for t in pending_for_check if t.id not in reverif_by_target]
        pending_with_check_record = [t for t in pending_for_check if t.id in reverif_by_target]

        na_due, na_not_due, na_no_record = [], [], []
        for t in not_available:
            r = reverif_by_target.get(t.id)
            if r is None:
                na_no_record.append(t)
            elif not r.recheck_enabled:
                na_not_due.append(t)  # disabled -- won't be picked up regardless of time
            else:
                next_check = r.next_check_at
                if next_check is not None and next_check.tzinfo is None:
                    next_check = next_check.replace(tzinfo=dt.timezone.utc)
                if next_check and next_check <= now:
                    na_due.append(t)
                else:
                    na_not_due.append(t)

        print("=" * 70)
        print("HEALTH-CHECK ELIGIBILITY DIAGNOSTIC")
        print("=" * 70)
        print(f"Pending Website Work Items:                  {len(pending)}")
        print(f"  ...still needing an initial check:          {len(pending_for_check)}")
        print(f"  ...with NO health-check record at all:      {len(pending_no_check)}")
        print(f"  ...with a health-check record already:      {len(pending_with_check_record)}")
        print()
        print(f"Not Available Website Work Items:            {len(not_available)}")
        print(f"  ...currently due for recheck:                {len(na_due)}")
        print(f"  ...not yet due (or disabled):                {len(na_not_due)}")
        print(f"  ...with NO reverification record at all:     {len(na_no_record)}")
        print()
        print(f"Available Website Work Items (out of scope):  {len(already_available)}")
        print("=" * 70)

        if pending_no_check:
            print(f"\nSample of Pending items with no health check yet (first 10):")
            for t in pending_no_check[:10]:
                print(f"  {t.id}  {t.target_name}")

        if na_due:
            print(f"\nSample of Not Available items currently due (first 10):")
            for t in na_due[:10]:
                r = reverif_by_target[t.id]
                print(f"  {t.id}  {t.target_name}  next_check_at={r.next_check_at}")

        print("\nNo changes were made -- this script is read-only.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
