"""One-time catch-up: run the initial health check for PENDING website
Work Items that have never had one -- primarily the backlog created by
reconcile_missing_and_reports.py before this fix existed.

Reuses run_initial_check() exactly -- the same function the normal
bulk-add flow and this reconciliation script (after the fix) both call.
Never touches AVAILABLE Work Items, per explicit scope for this task.

Dry-run by default -- makes ZERO health-check calls unless --apply is passed.

    python catch_up_pending_health_checks.py            # dry-run (default)
    python catch_up_pending_health_checks.py --apply
"""

from __future__ import annotations

import argparse
import sys

sys.path.insert(0, ".")


def find_eligible(session) -> list:
    from sqlalchemy import select

    from app.models.investigation_target import InvestigationTarget
    from app.models.reverification import IndicatorReverification

    website_pending = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.platform == "website",
            InvestigationTarget.status == "pending",
            InvestigationTarget.deleted_at.is_(None),
        )
    ).all()

    already_checked_ids = {
        r.target_id for r in session.scalars(select(IndicatorReverification)).all()
    }

    return [t for t in website_pending if t.id not in already_checked_ids]


def find_orphaned_not_available(session) -> list:
    """Not Available Work Items that were never enrolled in re-verification
    at all -- likely marked unavailable before this monitoring system
    existed, or through a path that predates the enable_reverification
    wiring. These are not being monitored despite being unavailable, which
    is exactly what this system exists to prevent."""

    from sqlalchemy import select

    from app.models.investigation_target import InvestigationTarget
    from app.models.reverification import IndicatorReverification

    website_not_available = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.platform == "website",
            InvestigationTarget.status == "not_available",
            InvestigationTarget.deleted_at.is_(None),
        )
    ).all()

    already_monitored_ids = {
        r.target_id for r in session.scalars(select(IndicatorReverification)).all()
    }

    return [t for t in website_not_available if t.id not in already_monitored_ids]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    from app.database.session import create_session_factory

    session = create_session_factory()()
    try:
        eligible = find_eligible(session)
        orphaned_na = find_orphaned_not_available(session)

        print("=" * 70)
        print("CATCH-UP: PENDING WEBSITE WORK ITEMS WITH NO HEALTH CHECK YET")
        print("=" * 70)
        print(f"Eligible: {len(eligible)}")
        for t in eligible[:20]:
            print(f"  [HEALTH CHECK] Pending item eligible: {t.id}  {t.target_name}")
        if len(eligible) > 20:
            print(f"  ... and {len(eligible) - 20} more")

        print(f"\n{'=' * 70}")
        print("CATCH-UP: NOT AVAILABLE ITEMS WITH NO MONITORING RECORD AT ALL")
        print("=" * 70)
        print(f"Orphaned (not_available, never enrolled in re-verification): {len(orphaned_na)}")
        for t in orphaned_na:
            print(f"  [REVERIFICATION] Not currently monitored: {t.id}  {t.target_name}")

        if len(eligible) > 50:
            print(
                f"\n⚠️  {len(eligible)} real network checks is a significant amount -- each is a genuine "
                "HTTP request with up to an 8-second timeout, run sequentially. This could take a long "
                "time (worst case, over an hour if many sites are slow or unreachable) and will block "
                "this terminal for the whole run. Consider this before running --apply."
            )

        if not args.apply:
            print("\nDRY RUN ONLY -- no changes were made. Re-run with --apply to execute them.")
            return

        from app.modules.reverification.engine import enable_reverification, run_initial_check

        for t in orphaned_na:
            enable_reverification(session, t.id)
        session.commit()
        print(f"\nEnrolled {len(orphaned_na)} previously-unmonitored Not Available item(s) into re-verification.")

        results = {"checked": 0, "available": 0, "not_available": 0, "errors": 0}
        for t in eligible:
            print(f"[HEALTH CHECK] Queued: {t.id}")
            try:
                outcome = run_initial_check(session, t.id)
                results["checked"] += 1
                if outcome.get("health_status") == "available":
                    results["available"] += 1
                elif outcome.get("health_status") == "not_available":
                    results["not_available"] += 1
            except Exception as exc:  # noqa: BLE001 - one failure must never stop the rest
                results["errors"] += 1
                print(f"  ERROR: {exc}")

        print(f"\nChecked: {results['checked']}")
        print(f"  Available: {results['available']}")
        print(f"  Not Available: {results['not_available']}")
        print(f"  Errors: {results['errors']}")
    finally:
        session.close()


if __name__ == "__main__":
    main()
