"""Diagnose why resolve_existing_reports.py found zero matches.

    python diagnose_report_matching.py

Read-only. Prints the actual stored platform values in Report Intelligence
(case, spelling, anything unexpected) and shows several real Work Items
next to any reports that share a normalized target — the exact comparison
find_match() makes, laid out for a human to eyeball.
"""

from __future__ import annotations

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget
from app.models.report_intelligence_document import ReportIntelligenceDocument


def main() -> None:
    settings = get_settings()
    configure_logging("WARNING")

    with create_session_factory()() as session:
        print("\n=== Distinct platform values actually stored ===\n")

        print("Report Intelligence documents (report_intelligence_documents.platform):")
        for platform, count in session.execute(
            select(ReportIntelligenceDocument.platform, func.count())
            .group_by(ReportIntelligenceDocument.platform)
            .order_by(func.count().desc())
        ).all():
            print(f"  {platform!r:20s} {count}")

        print("\nWork Items (investigation_targets.platform):")
        for platform, count in session.execute(
            select(InvestigationTarget.platform, func.count())
            .where(InvestigationTarget.deleted_at.is_(None))
            .group_by(InvestigationTarget.platform)
            .order_by(func.count().desc())
        ).all():
            print(f"  {platform!r:20s} {count}")

        print("\n=== 10 sample Report Intelligence report_name / file_name values ===\n")
        for doc in session.scalars(
            select(ReportIntelligenceDocument).where(ReportIntelligenceDocument.is_duplicate.is_(False)).limit(10)
        ).all():
            print(f"  report_name={doc.report_name!r}  file_name={doc.file_name!r}  platform={doc.platform!r}")

        print("\n=== 10 sample Work Item target_name values (with an Indicator) ===\n")
        for target in session.scalars(
            select(InvestigationTarget)
            .where(InvestigationTarget.deleted_at.is_(None), InvestigationTarget.indicator_id.is_not(None))
            .limit(10)
        ).all():
            indicator = session.get(Indicator, target.indicator_id)
            print(
                f"  target_name={target.target_name!r}  platform={target.platform!r}  "
                f"indicator_normalized={indicator.normalized_value if indicator else None!r}"
            )

        print("\n=== Specifically: does ANY report contain 'chingari' anywhere? ===\n")
        rows = session.execute(
            select(ReportIntelligenceDocument.report_name, ReportIntelligenceDocument.file_name, ReportIntelligenceDocument.platform)
            .where(
                ReportIntelligenceDocument.report_name.ilike("%chingari%")
                | ReportIntelligenceDocument.file_name.ilike("%chingari%")
            )
        ).all()
        if not rows:
            print("  No report anywhere has 'chingari' in report_name or file_name.")
            print("  -> resolve_existing_reports.py's Tier 3/5 (report_name/file_name match) genuinely cannot find it.")
            print("  -> Check IOC table next, or the report may be indexed under a different name entirely.")
        for r in rows:
            print(f"  report_name={r[0]!r}  file_name={r[1]!r}  platform={r[2]!r}")

        print("\n=== Does the IOC table have 'chingari' anywhere? ===\n")
        from app.models.report_intelligence_ioc import ReportIntelligenceIoc

        ioc_rows = session.execute(
            select(ReportIntelligenceIoc.ioc_type, ReportIntelligenceIoc.ioc_value, ReportIntelligenceIoc.document_id)
            .where(ReportIntelligenceIoc.ioc_value.ilike("%chingari%"))
        ).all()
        if not ioc_rows:
            print("  No IOC row contains 'chingari' either.")
        for r in ioc_rows:
            print(f"  ioc_type={r[0]!r}  ioc_value={r[1]!r}  document_id={r[2]}")


if __name__ == "__main__":
    main()
