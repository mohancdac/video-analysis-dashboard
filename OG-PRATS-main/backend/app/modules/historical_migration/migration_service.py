"""Historical Complaint Migration and Intelligence Mapping Engine.

Orchestrates: read the register -> group into complaints -> extract every
plausible target per row -> normalize -> run the Coverage Decision Engine
-> create Complaint (`complaints`) and Complaint Target (`investigation_targets`)
rows directly via the ORM. This module never imports from or calls
`app.modules.complaints.*` — the existing complaint workflow, assignment
logic, and RBAC are never touched or exercised by this migration.

A Complaint import never fails because a report couldn't be linked —
anything unresolved becomes Pending Mapping, and the complaint is still
created.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.indicator import (
    COVERAGE_LINKED,
    COVERAGE_NEW_INVESTIGATION,
    COVERAGE_PENDING_MAPPING,
    COVERAGE_RELATED_REPORT_FOUND,
    COVERAGE_REUSED,
    Indicator,
)
from app.models.investigation_target import InvestigationTarget
from app.modules.historical_migration.decision_engine import resolve_indicator
from app.modules.historical_migration.normalization import normalize_indicator
from app.modules.historical_migration.target_extraction import extract_from_text
from app.modules.historical_migration.xlsx_reader import ComplaintRecord, ComplaintRow, read_complaints

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class MigrationSummary:
    """Every count the Import Summary must display."""

    total_complaints_imported: int = 0
    continuation_rows: int = 0
    total_targets_extracted: int = 0
    unique_indicators: int = 0
    duplicate_indicators_within_complaint: int = 0
    reports_linked: int = 0
    reports_reused: int = 0
    related_reports_found: int = 0
    needs_reverification: int = 0
    pending_mapping: int = 0
    new_investigations: int = 0
    possible_matches: int = 0
    complaints_skipped_already_existing: int = 0
    work_items_skipped_already_existing: int = 0
    possible_match_details: list[str] = field(default_factory=list)


def migrate(session: Session, xlsx_path: Path, sheet_name: str) -> MigrationSummary:
    """Run the full historical migration and return the Import Summary."""

    summary = MigrationSummary()
    complaint_records = read_complaints(xlsx_path, sheet_name)

    for record in complaint_records:
        summary.continuation_rows += max(0, len(record.rows) - 1)
        try:
            _migrate_one_complaint(session, record, summary)
            session.flush()
        except Exception:  # noqa: BLE001 - never let one bad complaint abort the whole migration
            logger.exception(
                "historical_migration_complaint_failed", extra={"complaint_number": record.complaint_number}
            )
            session.rollback()

    session.commit()
    return summary


def _migrate_one_complaint(session: Session, record: ComplaintRecord, summary: MigrationSummary) -> None:
    complaint = session.scalar(
        select(Complaint).where(
            Complaint.complaint_number == record.complaint_number, Complaint.deleted_at.is_(None)
        )
    )
    if complaint is None:
        complaint = Complaint(
            complaint_number=record.complaint_number,
            received_date=record.received_date,
            status="pending",
            priority="medium",
        )
        session.add(complaint)
        session.flush()  # assign complaint.id before targets reference it
        summary.total_complaints_imported += 1
    else:
        # Same complaint_number seen twice in the source register (a known
        # data-quality issue, e.g. '147-2026' appears twice) — reuse the
        # complaint rather than creating a duplicate; its extra rows'
        # targets are simply added to the existing complaint.
        summary.complaints_skipped_already_existing += 1

    seen_indicator_keys_this_complaint: set[tuple[str, str]] = set()

    for row in record.rows:
        for work_item_platform, indicator_type, raw_value in _extract_row_targets(row):
            summary.total_targets_extracted += 1
            normalized_value = normalize_indicator(indicator_type, raw_value)
            key = (indicator_type, normalized_value)
            if key in seen_indicator_keys_this_complaint:
                summary.duplicate_indicators_within_complaint += 1
                continue
            seen_indicator_keys_this_complaint.add(key)

            result = resolve_indicator(
                session,
                indicator_type=indicator_type,
                normalized_value=normalized_value,
                raw_value=raw_value,
                row_status_hint=_status_for_platform(row, work_item_platform),
            )
            indicator = result.indicator
            _apply_verification_hint(indicator, row, work_item_platform)
            _tally_coverage(summary, indicator.coverage_status, is_new=result.is_new_indicator)
            if result.possible_matches:
                summary.possible_matches += len(result.possible_matches)
                for match_indicator, score in result.possible_matches:
                    summary.possible_match_details.append(
                        f"{normalized_value} ~ {match_indicator.normalized_value} (score={score})"
                    )

            if _complaint_already_has_work_item(session, complaint.id, work_item_platform, indicator.id):
                summary.work_items_skipped_already_existing += 1
                continue
            _create_complaint_target(session, complaint.id, work_item_platform, raw_value, indicator.id)


def _complaint_already_has_work_item(
    session: Session, complaint_id: UUID, platform: str, indicator_id: UUID
) -> bool:
    """Makes the importer idempotent: re-running it must never create a
    second Work Item for a target this complaint already has."""

    existing = session.scalar(
        select(InvestigationTarget.id).where(
            InvestigationTarget.complaint_id == complaint_id,
            InvestigationTarget.platform == platform,
            InvestigationTarget.indicator_id == indicator_id,
            InvestigationTarget.deleted_at.is_(None),
        )
    )
    return existing is not None


def _create_complaint_target(
    session: Session, complaint_id: UUID, platform: str, raw_value: str, indicator_id: UUID
) -> None:
    is_url_like = platform in ("website", "telegram") and ("." in raw_value or "t.me" in raw_value.lower() or raw_value.startswith("@"))
    target = InvestigationTarget(
        complaint_id=complaint_id,
        platform=platform,
        target_name=raw_value[:500],
        target_url=raw_value[:2000] if is_url_like else None,
        status="pending",
        indicator_id=indicator_id,
    )
    session.add(target)


def _extract_row_targets(row: ComplaintRow) -> list[tuple[str, str, str]]:
    """Return (work_item_platform, indicator_type, raw_value) for every
    target this row implies — one or more per row (Scenario 6: two
    Telegram channels in one row both become their own Work Item)."""

    extracted = (
        extract_from_text(row.file_name, "file_name")
        + extract_from_text(row.game_name, "game_name")
        + extract_from_text(row.platform_telegram, "platform_telegram")
        + extract_from_text(row.remarks, "remarks")
    )
    website_hits = [t.raw_value for t in extracted if t.indicator_type == "website"]
    telegram_hits = [t.raw_value for t in extracted if t.indicator_type == "telegram"]

    targets: list[tuple[str, str, str]] = []
    consumed_website = consumed_telegram = False

    if row.platform_web:
        if website_hits:
            targets += [("website", "website", v) for v in website_hits]
            consumed_website = True
        elif row.game_name:
            targets.append(("website", "game_name", row.game_name))

    if row.platform_telegram:
        if telegram_hits:
            targets += [("telegram", "telegram", v) for v in telegram_hits]
            consumed_telegram = True
        elif row.game_name:
            targets.append(("telegram", "game_name", row.game_name))

    if row.platform_android and row.game_name:
        targets.append(("android", "game_name", row.game_name))

    if row.platform_ios and row.game_name:
        targets.append(("ios", "game_name", row.game_name))

    if not consumed_website:
        targets += [("website", "website", v) for v in website_hits]
    if not consumed_telegram:
        targets += [("telegram", "telegram", v) for v in telegram_hits]

    if not targets and row.game_name:
        # Never lose the mapping — nothing else was extractable at all.
        targets.append(("website", "game_name", row.game_name))

    return targets


def _status_for_platform(row: ComplaintRow, platform: str) -> str | None:
    return {
        "website": row.status_web,
        "android": row.status_android,
        "ios": row.status_ios,
        "telegram": row.status_telegram,
    }.get(platform) or row.effective_status


def _apply_verification_hint(indicator: Indicator, row: ComplaintRow, platform: str) -> None:
    """Snapshot 'Not Available' as a verification result — feeds CASE 4 for
    the *next* time this same indicator is seen (this migration run or a
    future complaint)."""

    status_text = (_status_for_platform(row, platform) or "").strip().lower()
    if "not available" in status_text:
        indicator.last_verification_status = "not_available"
        indicator.last_verified_at = None  # unknown historical timestamp; treated as due for reverification


def _tally_coverage(summary: MigrationSummary, coverage_status: str, *, is_new: bool) -> None:
    if is_new:
        summary.unique_indicators += 1
    if coverage_status == COVERAGE_LINKED:
        summary.reports_linked += 1
    elif coverage_status == COVERAGE_REUSED:
        summary.reports_reused += 1
    elif coverage_status == COVERAGE_RELATED_REPORT_FOUND:
        summary.related_reports_found += 1
    elif coverage_status == "needs_reverification":
        summary.needs_reverification += 1
    elif coverage_status == COVERAGE_PENDING_MAPPING:
        summary.pending_mapping += 1
    elif coverage_status == COVERAGE_NEW_INVESTIGATION:
        summary.new_investigations += 1
