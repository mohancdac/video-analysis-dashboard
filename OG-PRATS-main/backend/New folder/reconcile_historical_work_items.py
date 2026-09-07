"""Reconcile historical Work Items against the authoritative source sheet.

    python reconcile_historical_work_items.py --dry-run     # diagnostic only, writes nothing
    python reconcile_historical_work_items.py --apply       # remove confirmed-invalid Work Items

Compares the CURRENT database against the known-bad extraction patterns
documented from "Status - 07 August 2026" and reports discrepancies. Never
trusts the current database's existing extraction as correct — the whole
point is that it's known to contain garbage (S.No, tracking-wrapper
fragments, etc.).

Scope of --apply in this pass: SAFE REMOVAL of confirmed-invalid Work Items
only (exact stoplist matches + known garbage patterns — the same detection
`cleanup_invalid_work_items.py` uses). It does NOT auto-create replacement
Work Items for removed garbage, and does NOT auto-apply Total Count
mismatches — those require case-by-case review and are reported, not acted
on, to avoid silently rewriting history on ambiguous cases.
"""

from __future__ import annotations

import argparse
import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from cleanup_invalid_work_items import _ARTIFACT_VALUES, _is_pattern_garbage, _normalize


@dataclass
class ReconciliationSummary:
    total_complaints: int = 0
    total_current_work_items: int = 0
    invalid_sno_work_items: int = 0
    invalid_tracking_url_work_items: int = 0
    invalid_drive_link_work_items: int = 0
    telegram_targets: int = 0
    website_targets: int = 0
    android_targets: int = 0
    ios_targets: int = 0
    invalid_samples: list[str] = field(default_factory=list)
    complaints_affected: set = field(default_factory=set)
    platforms_affected: set = field(default_factory=set)


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile historical Work Items against known-bad extraction patterns.")
    parser.add_argument("--apply", action="store_true", help="Remove confirmed-invalid Work Items (default is dry run / diagnostic only).")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        summary = _diagnose(session)
        _print_summary(summary)

        if args.apply:
            removed = _apply_safe_cleanup(session)
            print(f"\n--apply: removed {removed} confirmed-invalid Work Item(s) (soft-deleted).")
            print("Total Count mismatches and missing-target gaps were NOT auto-created — review and add manually.")
        else:
            print("\nDry run complete. Re-run with --apply to remove the confirmed-invalid Work Items listed above.")


def _diagnose(session) -> ReconciliationSummary:
    summary = ReconciliationSummary()

    targets = session.scalars(
        select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))
    ).all()
    complaints = {c.id: c.complaint_number for c in session.scalars(select(Complaint)).all()}
    summary.total_complaints = len(complaints)
    summary.total_current_work_items = len(targets)

    for target in targets:
        name_norm = _normalize(target.target_name)
        url_norm = _normalize(target.target_url)
        pattern_reason = _is_pattern_garbage(target.target_name or "") or _is_pattern_garbage(target.target_url or "")

        is_sno = name_norm in ("s.no", "s no", "sno", "s.no.") or url_norm in ("s.no", "s no", "sno", "s.no.")
        is_stoplist = name_norm in _ARTIFACT_VALUES or url_norm in _ARTIFACT_VALUES
        is_pattern_garbage = pattern_reason is not None  # tracking wrapper OR URL-encoding leftover
        is_drive = "drive.google.com" in (target.target_url or "").lower() or "docs.google.com" in (target.target_url or "").lower()

        if is_sno:
            summary.invalid_sno_work_items += 1
            summary.complaints_affected.add(complaints.get(target.complaint_id, "?"))
            summary.platforms_affected.add(target.platform)
        elif is_pattern_garbage:
            summary.invalid_tracking_url_work_items += 1
            summary.complaints_affected.add(complaints.get(target.complaint_id, "?"))
            summary.platforms_affected.add(target.platform)
        elif is_drive:
            summary.invalid_drive_link_work_items += 1
            summary.complaints_affected.add(complaints.get(target.complaint_id, "?"))
        elif is_stoplist:
            summary.complaints_affected.add(complaints.get(target.complaint_id, "?"))

        if (is_sno or is_pattern_garbage or is_drive or is_stoplist) and len(summary.invalid_samples) < 20:
            summary.invalid_samples.append(
                f"Work Item {target.id}  complaint={complaints.get(target.complaint_id, '?')}  "
                f"platform={target.platform}  target={target.target_name!r}"
            )

        if target.platform == "android":
            summary.android_targets += 1
        elif target.platform == "ios":
            summary.ios_targets += 1
        elif target.platform == "telegram":
            summary.telegram_targets += 1
        elif target.platform == "website":
            summary.website_targets += 1

    return summary


def _apply_safe_cleanup(session) -> int:
    """Reuses the exact same detection as cleanup_invalid_work_items.py —
    no second competing implementation. Soft-deletes only."""

    targets = session.scalars(
        select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))
    ).all()
    removed = 0
    now = dt.datetime.now(dt.timezone.utc)
    for target in targets:
        name_norm = _normalize(target.target_name)
        url_norm = _normalize(target.target_url)
        pattern_reason = _is_pattern_garbage(target.target_name or "") or _is_pattern_garbage(target.target_url or "")
        is_drive = "drive.google.com" in (target.target_url or "").lower() or "docs.google.com" in (target.target_url or "").lower()
        if name_norm in _ARTIFACT_VALUES or url_norm in _ARTIFACT_VALUES or pattern_reason or is_drive:
            target.deleted_at = now
            removed += 1
    session.commit()
    return removed


def _print_summary(summary: ReconciliationSummary) -> None:
    print("\nHistorical Work Item Reconciliation — Diagnostic\n")
    print(f"Total complaints                      : {summary.total_complaints}")
    print(f"Total current Work Items               : {summary.total_current_work_items}")
    print(f"Invalid S.No Work Items                : {summary.invalid_sno_work_items}")
    print(f"Invalid tracking-wrapper Work Items     : {summary.invalid_tracking_url_work_items}")
    print(f"Invalid Google Drive/Docs Work Items    : {summary.invalid_drive_link_work_items}")
    print(f"Telegram targets (current DB)           : {summary.telegram_targets}")
    print(f"Website targets (current DB)            : {summary.website_targets}")
    print(f"Android targets (current DB)            : {summary.android_targets}")
    print(f"iOS targets (current DB)                : {summary.ios_targets}")
    print(f"Complaints affected by invalid data     : {len(summary.complaints_affected)}")
    print(f"Platforms affected                      : {sorted(summary.platforms_affected)}")

    if summary.invalid_samples:
        print("\nSample invalid records:")
        for s in summary.invalid_samples:
            print(f"  {s}")

    print(
        "\nNOTE: Total Count validation against the source sheet and automatic "
        "replacement-Work-Item creation are NOT performed by this script — see "
        "'Known Ambiguities' in the delivery summary. For a specific complaint, "
        "re-run its text through app.modules.historical_migration.target_extraction"
        ".classify_targets_from_text() directly to see what the corrected "
        "extraction would produce."
    )


if __name__ == "__main__":
    main()
