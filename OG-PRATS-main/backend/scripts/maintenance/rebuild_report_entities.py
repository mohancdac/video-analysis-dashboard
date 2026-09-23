"""Rebuild classified investigation entities for every parsed report.

    # preview only -- writes nothing (this is the DEFAULT)
    python -m scripts.maintenance.rebuild_report_entities

    # apply, committing every 200 reports
    python -m scripts.maintenance.rebuild_report_entities --apply

No PDF is re-read. Every document keeps its `extracted_text`, so the whole
archive is reprocessed from the database. That also means the extractor
can be improved and re-run at any time without touching the report files.

Delete-then-insert per document, so running it twice converges to the same
state rather than accumulating rows.

It does NOT touch report_intelligence_documents, report_intelligence_iocs,
complaints, Work Items, reports or report files. Full-text search is
completely unaffected: it reads the document text and the IOC table, and
neither is written here.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.models.report_intelligence_entity import ReportIntelligenceEntity
from app.modules.report_intelligence.repositories.entity_repository import (
    known_target_domains,
    replace_entities_for_document,
)
from app.modules.report_intelligence.services.intelligence_extraction_service import (
    ENTITY_LABELS,
    ROLE_TARGET,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild classified report entities from stored text.")
    parser.add_argument("--apply", action="store_true", help="Actually write. Default is a preview.")
    parser.add_argument("--batch-size", type=int, default=200, help="Commit every N reports when applying.")
    parser.add_argument("--limit", type=int, default=None, help="Process at most N reports (for a trial run).")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    per_type: Counter[str] = Counter()
    per_role: Counter[str] = Counter()
    processed = 0
    empty_text = 0

    with create_session_factory()() as session:
        # Loaded ONCE for the whole run, not per report: the set of
        # domains that already have a Work Item is what promotes a domain
        # to "target" regardless of how it looks.
        target_domains = known_target_domains(session)

        stmt = select(ReportIntelligenceDocument.id, ReportIntelligenceDocument.platform,
                      ReportIntelligenceDocument.extracted_text).order_by(ReportIntelligenceDocument.id)
        if args.limit:
            stmt = stmt.limit(args.limit)

        for document_id, platform, text in session.execute(stmt).all():
            if not (text or "").strip():
                empty_text += 1
                continue
            replace_entities_for_document(
                session, document_id, text, platform=platform, target_domains=target_domains,
            )
            processed += 1
            if args.apply and processed % args.batch_size == 0:
                session.commit()

        counts = session.execute(
            select(ReportIntelligenceEntity.entity_type, ReportIntelligenceEntity.role,
                   func.count()).group_by(ReportIntelligenceEntity.entity_type, ReportIntelligenceEntity.role)
        ).all()
        for entity_type, role, count in counts:
            per_type[entity_type] += count
            per_role[role] += count

        if args.apply:
            session.commit()
        else:
            session.rollback()

    verb = "" if args.apply else "would be "
    print("\nReport Entity Rebuild — " + ("APPLIED" if args.apply else "DRY RUN"))
    print("=" * 52)
    print(f"Reports processed:             {processed:,}")
    print(f"Reports with no stored text:   {empty_text:,}")
    print(f"Entities {verb}written:{'':<8}{sum(per_type.values()):,}")
    print()
    print(f"  role=target (ranked):        {per_role.get(ROLE_TARGET, 0):,}")
    print(f"  role=infrastructure (kept,   {per_role.get('infrastructure', 0):,}")
    print("       never ranked)")
    print()
    for entity_type, count in per_type.most_common():
        print(f"  {ENTITY_LABELS.get(entity_type, entity_type):<32} {count:,}")

    if not args.apply:
        print("\nDry run complete. NOTHING was written.")
        print("Re-run with --apply once you are satisfied with the above.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
