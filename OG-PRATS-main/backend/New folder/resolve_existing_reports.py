"""Resolve existing Report Intelligence reports against existing Work Items.

    python resolve_existing_reports.py --dry-run     # preview, writes nothing
    python resolve_existing_reports.py                # apply

This is the missing bridge: `resolve_indicators.py` finds a report for an
INDICATOR and records it there, but nothing previously propagated that down
to the actual Work Item's `work_item_reports` row, which is what Complaint
Details reads from. This script closes that gap, then re-runs Work Item
classification (Original/Duplicate/...) so it reflects the newly-linked
reports.

Ambiguous matches (multiple candidate reports) are NEVER auto-linked, with
or without --dry-run — they are always left for Admin review.
"""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass, field

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.complaint import Complaint
from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget
from app.models.report_intelligence_document import ReportIntelligenceDocument
from app.modules.resolution.classification_service import classify_all_work_items
from app.modules.resolution.report_matching_service import (
    MATCH_ALREADY_LINKED,
    MATCH_AMBIGUOUS,
    MATCH_EXACT_TARGET,
    MATCH_INDICATOR_RELATIONSHIP,
    MATCH_IOC_EXACT,
    MATCH_NONE,
    MATCH_PROBABLE_FILENAME,
    find_match,
    materialize_match,
)

logger = logging.getLogger(__name__)

_WATCH_TARGETS = {"chingari", "vone", "poppo", "tango"}


@dataclass
class BackfillSummary:
    work_items_examined: int = 0
    existing_reports_available: int = 0
    already_linked: int = 0
    exact_matches: int = 0
    ioc_matches: int = 0
    probable_matches: int = 0
    indicator_relationship_matches: int = 0
    new_matches_created: int = 0
    ambiguous: int = 0
    new_investigation_required: int = 0
    missing_report_files: int = 0
    examples: list[dict] = field(default_factory=list)
    watch_results: list[dict] = field(default_factory=list)


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill Work Item <-> existing Report Intelligence relationships.")
    parser.add_argument("--dry-run", action="store_true", help="Preview only — write nothing.")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = _run(session, dry_run=args.dry_run)
        if not args.dry_run:
            classify_all_work_items(session)
            session.commit()

    _print_summary(summary, dry_run=args.dry_run)


def _run(session, *, dry_run: bool) -> BackfillSummary:
    from sqlalchemy import func as sa_func

    summary = BackfillSummary()
    summary.existing_reports_available = session.scalar(
        select(sa_func.count()).select_from(ReportIntelligenceDocument).where(ReportIntelligenceDocument.is_duplicate.is_(False))
    ) or 0

    targets = session.scalars(
        select(InvestigationTarget)
        .where(InvestigationTarget.deleted_at.is_(None), InvestigationTarget.indicator_id.is_not(None))
        .order_by(InvestigationTarget.created_at.asc())
    ).all()
    summary.work_items_examined = len(targets)

    indicators_by_id = {i.id: i for i in session.scalars(select(Indicator)).all()}
    complaints_by_id = {c.id: c.complaint_number for c in session.scalars(select(Complaint)).all()}

    for target in targets:
        indicator = indicators_by_id.get(target.indicator_id)
        if indicator is None:
            continue

        outcome = find_match(session, target, indicator)
        watch = _search_term(indicator) in _WATCH_TARGETS

        if outcome.match_type == MATCH_ALREADY_LINKED:
            summary.already_linked += 1
        elif outcome.match_type == MATCH_AMBIGUOUS:
            summary.ambiguous += 1
        elif outcome.match_type == MATCH_NONE:
            summary.new_investigation_required += 1
        else:
            if outcome.match_type == MATCH_INDICATOR_RELATIONSHIP:
                summary.indicator_relationship_matches += 1
            elif outcome.match_type == MATCH_EXACT_TARGET:
                summary.exact_matches += 1
            elif outcome.match_type == MATCH_IOC_EXACT:
                summary.ioc_matches += 1
            elif outcome.match_type == MATCH_PROBABLE_FILENAME:
                summary.probable_matches += 1

            if outcome.report_document_id is not None:
                document = session.get(ReportIntelligenceDocument, outcome.report_document_id)
                if document is not None:
                    from pathlib import Path
                    if not Path(document.file_path).is_file():
                        summary.missing_report_files += 1

            if not dry_run:
                if materialize_match(session, target, outcome):
                    summary.new_matches_created += 1
            else:
                summary.new_matches_created += 1  # counts what WOULD be created

            example = {
                "complaint_number": complaints_by_id.get(target.complaint_id, "?"),
                "platform": target.platform,
                "target": target.target_name,
                "report_id": str(outcome.report_document_id),
                "report_name": outcome.report_name,
                "match_type": outcome.match_type,
                "confidence": outcome.confidence,
                "reason": outcome.reason,
            }
            if len(summary.examples) < 20:
                summary.examples.append(example)
            if watch:
                summary.watch_results.append(example)

        if watch and outcome.match_type in (MATCH_AMBIGUOUS, MATCH_NONE):
            summary.watch_results.append({
                "complaint_number": complaints_by_id.get(target.complaint_id, "?"),
                "platform": target.platform, "target": target.target_name,
                "match_type": outcome.match_type, "reason": outcome.reason,
                "candidates": outcome.candidates,
            })

    return summary


def _search_term(indicator: Indicator) -> str:
    value = indicator.normalized_value
    return (value.split(":", 1)[1] if ":" in value else value).strip().lower()


def _print_summary(summary: BackfillSummary, *, dry_run: bool) -> None:
    heading = "Existing Report Resolution (DRY RUN — nothing written)" if dry_run else "Existing Report Resolution — applied"
    print(f"\n{heading}\n")
    print(f"Existing Work Items examined : {summary.work_items_examined}")
    print(f"Existing Reports available   : {summary.existing_reports_available}")
    print(f"Exact matches                : {summary.exact_matches}")
    print(f"IOC exact matches            : {summary.ioc_matches}")
    print(f"Probable (filename) matches  : {summary.probable_matches}")
    print(f"Existing relationships       : {summary.indicator_relationship_matches}")
    print(f"New matches created          : {summary.new_matches_created}")
    print(f"Already linked               : {summary.already_linked}")
    print(f"Pending Mapping / Ambiguous  : {summary.ambiguous}")
    print(f"New Investigation Required   : {summary.new_investigation_required}")
    print(f"Missing Report Files         : {summary.missing_report_files}")

    if summary.examples:
        print("\nExample matches:")
        for e in summary.examples:
            print(f"\n  Complaint {e['complaint_number']}")
            print(f"  Platform: {e['platform']}")
            print(f"  Target: {e['target']}")
            print(f"\n  Matched Report:")
            print(f"  Report ID: {e['report_id']}")
            print(f"  Report Name: {e['report_name']}")
            print(f"\n  Match: {e['match_type']} (confidence={e['confidence']})")
            print(f"  Reason: {e['reason']}")

    print("\n" + "=" * 60)
    print("Watched targets (Chingari / Vone / Poppo / Tango):")
    print("=" * 60)
    if not summary.watch_results:
        print("  None of these targets were found among examined Work Items.")
    for w in summary.watch_results:
        print(f"\n  Complaint {w['complaint_number']} | {w['platform']} | {w['target']}")
        if "match_type" in w and w.get("match_type") in (MATCH_AMBIGUOUS, MATCH_NONE):
            print(f"    Result: {w['match_type']} — {w.get('reason')}")
            for c in w.get("candidates", []):
                print(f"      candidate: {c['report_name']} ({c['report_id']})")
        else:
            print(f"    Result: {w.get('match_type')} -> Report: {w.get('report_name')} ({w.get('report_id')})")


if __name__ == "__main__":
    main()
