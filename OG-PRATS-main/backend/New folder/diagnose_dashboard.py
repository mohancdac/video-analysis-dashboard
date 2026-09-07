"""Read-only diagnostic for the Complaint Dashboard.

Answers one question: are the dashboard zeros a QUERY bug, or are the
underlying tables actually empty on this database?

Writes nothing. Safe to run at any time.

    python diagnose_dashboard.py
"""

from __future__ import annotations

from sqlalchemy import func, select, text

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory


def _count(session, sql: str) -> int:
    try:
        return session.execute(text(sql)).scalar() or 0
    except Exception as exc:  # noqa: BLE001 - table may not exist yet
        return f"(table missing: {type(exc).__name__})"  # type: ignore[return-value]


def main() -> None:
    settings = get_settings()
    configure_logging("WARNING")

    with create_session_factory()() as session:
        print("\n=== Row counts in THIS database ===\n")

        checks = [
            ("complaints (active)", "SELECT count(*) FROM complaints WHERE deleted_at IS NULL"),
            ("complaints (soft-deleted)", "SELECT count(*) FROM complaints WHERE deleted_at IS NOT NULL"),
            ("investigation_targets (active)",
             "SELECT count(*) FROM investigation_targets WHERE deleted_at IS NULL"),
            ("investigation_targets (soft-deleted)",
             "SELECT count(*) FROM investigation_targets WHERE deleted_at IS NOT NULL"),
            ("report_links", "SELECT count(*) FROM report_links"),
            ("indicators", "SELECT count(*) FROM indicators"),
            ("complaint_indicators", "SELECT count(*) FROM complaint_indicators"),
            ("indicator_resolutions", "SELECT count(*) FROM indicator_resolutions"),
            ("work_item_reports", "SELECT count(*) FROM work_item_reports"),
            ("report_intelligence_documents", "SELECT count(*) FROM report_intelligence_documents"),
            ("report_intelligence_iocs", "SELECT count(*) FROM report_intelligence_iocs"),
        ]
        for label, sql in checks:
            print(f"  {label:<40} {_count(session, sql)}")

        print("\n=== Work items per platform (the dashboard's source) ===\n")
        try:
            rows = session.execute(
                text(
                    "SELECT platform, count(*) AS work_items, "
                    "count(DISTINCT complaint_id) AS distinct_complaints "
                    "FROM investigation_targets WHERE deleted_at IS NULL "
                    "GROUP BY platform ORDER BY platform"
                )
            ).all()
            if not rows:
                print("  (no active investigation_targets rows at all)")
            for platform, work_items, complaints in rows:
                print(f"  {platform:<12} work_items={work_items:<6} distinct_complaints={complaints}")
        except Exception as exc:  # noqa: BLE001
            print(f"  query failed: {exc}")

        print("\n=== Work items by investigation status ===\n")
        try:
            rows = session.execute(
                text(
                    "SELECT status, count(*) FROM investigation_targets "
                    "WHERE deleted_at IS NULL GROUP BY status ORDER BY status"
                )
            ).all()
            for status, count in rows:
                print(f"  {status:<20} {count}")
        except Exception as exc:  # noqa: BLE001
            print(f"  query failed: {exc}")

        print("\n=== Work items by availability (Automatic Detection) ===\n")
        try:
            rows = session.execute(
                text(
                    "SELECT COALESCE(availability_status, '(not set)'), count(*) "
                    "FROM investigation_targets WHERE deleted_at IS NULL "
                    "GROUP BY availability_status ORDER BY 2 DESC"
                )
            ).all()
            for status, count in rows:
                print(f"  {status:<24} {count}")
        except Exception as exc:  # noqa: BLE001
            print(f"  query failed: {exc}")

        print("\n=== Duplicate vs original Work Items (same complaint+platform+indicator) ===\n")
        try:
            row = session.execute(
                text(
                    """
                    WITH ranked AS (
                        SELECT id, complaint_id, platform, indicator_id, created_at,
                               row_number() OVER (
                                   PARTITION BY complaint_id, platform, indicator_id
                                   ORDER BY created_at ASC
                               ) AS rn
                        FROM investigation_targets
                        WHERE deleted_at IS NULL AND indicator_id IS NOT NULL
                    )
                    SELECT
                        count(*) FILTER (WHERE rn = 1) AS originals,
                        count(*) FILTER (WHERE rn > 1) AS duplicates
                    FROM ranked
                    """
                )
            ).one()
            print(f"  Original investigations:  {row.originals}")
            print(f"  Duplicate occurrences:    {row.duplicates}")
            print("  (Duplicate = a later Work Item sharing complaint+platform+indicator with an earlier one —")
            print("   this is the number that was inflated by re-running the importer before it was idempotent.)")
        except Exception as exc:  # noqa: BLE001
            print(f"  query failed: {exc}")

        print("\n=== Work items with / without a report reference ===\n")
        try:
            with_report = session.execute(
                text(
                    "SELECT count(DISTINCT it.id) FROM investigation_targets it "
                    "WHERE it.deleted_at IS NULL AND ("
                    "  EXISTS (SELECT 1 FROM report_links rl WHERE rl.investigation_target_id = it.id)"
                    "  OR EXISTS (SELECT 1 FROM work_item_reports wr WHERE wr.investigation_target_id = it.id)"
                    ")"
                )
            ).scalar() or 0
            total = session.execute(
                text("SELECT count(*) FROM investigation_targets WHERE deleted_at IS NULL")
            ).scalar() or 0
            print(f"  With a report reference:     {with_report}")
            print(f"  Without a report reference:  {total - with_report}")
        except Exception as exc:  # noqa: BLE001
            print(f"  query failed: {exc}")

        print("\n=== 10 example records: duplicate Work Items ===\n")
        try:
            rows = session.execute(
                text(
                    """
                    WITH ranked AS (
                        SELECT it.id, it.complaint_id, it.platform, it.target_name, c.complaint_number,
                               row_number() OVER (
                                   PARTITION BY it.complaint_id, it.platform, it.indicator_id
                                   ORDER BY it.created_at ASC
                               ) AS rn
                        FROM investigation_targets it
                        JOIN complaints c ON c.id = it.complaint_id
                        WHERE it.deleted_at IS NULL AND it.indicator_id IS NOT NULL
                    )
                    SELECT complaint_number, platform, target_name FROM ranked WHERE rn > 1 LIMIT 10
                    """
                )
            ).all()
            if not rows:
                print("  none")
            for complaint_number, platform, name in rows:
                print(f"  complaint={complaint_number:<12} platform={platform:<10} target={name}")
        except Exception as exc:  # noqa: BLE001
            print(f"  query failed: {exc}")


        try:
            rows = session.execute(
                text(
                    "SELECT indicator_type, normalized_value, coverage_status "
                    "FROM indicators WHERE coverage_status = 'invalid_artifact' "
                    "ORDER BY normalized_value LIMIT 30"
                )
            ).all()
            if not rows:
                print("  none flagged (either already cleaned, or none exist)")
            for indicator_type, value, status in rows:
                print(f"  [{indicator_type}] {value}  -> {status}")
        except Exception as exc:  # noqa: BLE001
            print(f"  query failed: {exc}")

        print("\n=== Diagnosis ===\n")
        targets = _count(session, "SELECT count(*) FROM investigation_targets WHERE deleted_at IS NULL")
        complaints = _count(session, "SELECT count(*) FROM complaints WHERE deleted_at IS NULL")
        if isinstance(targets, int) and isinstance(complaints, int):
            if complaints > 0 and targets == 0:
                print("  Complaints exist but there are ZERO work items on this database.")
                print("  The dashboard zeros are CORRECT — there is genuinely nothing to count.")
                print("  Fix: run the historical import against THIS database, not a different copy:")
                print('      python import_historical_complaints.py "<path to Assignment Status.xlsx>"')
                print("      python deduplicate_indicators.py")
                print("      python resolve_indicators.py")
            elif targets > 0:
                print(f"  {targets} work items exist — platform counts SHOULD be non-zero.")
                print("  If the dashboard still shows 0, the frontend file was not updated.")
            else:
                print("  No complaints found — this database has not been imported into.")


if __name__ == "__main__":
    main()
