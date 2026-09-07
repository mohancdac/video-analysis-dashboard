"""Reconcile missing Work Items and auto-link reports for Completed
complaints, using Complaint_Links_Individual_12Aug.xlsx as reference data.

Reuses, never duplicates:
  - read_excel / normalize_complaint_number / classify_platform from the
    existing reconcile_excel_reference.py
  - normalize_indicator from app.modules.historical_migration.normalization
    -- the exact same identity rule the rest of the app already uses
  - create_work_items_from_bulk_text -- the exact same bulk parser the
    "Add Work Items" UI already calls -- for actually creating missing
    Work Items. Never a second parser.
  - set_target_report_reference -- the exact same report-linking
    mechanism the "Link Report" UI already calls.

Dry-run by default. Nothing is written to the database unless --apply is
passed, and even then, only for:
  - complaints with genuinely missing Work Items (existing ones are never
    touched, recreated, or reset)
  - Completed complaints with an EXACT, UNAMBIGUOUS report-name match that
    aren't already linked

Protected and never modified, regardless of mode:
  - Completed Work Items (status itself is untouched; only a missing
    report LINK may be added, never an existing one replaced)
  - Not Available Work Items (status, re-verification record, and
    monitoring state all left exactly as they are)
  - Duplicate-classified Work Items
  - Any Work Item that already has a report link

    python reconcile_missing_and_reports.py                  # dry-run (default)
    python reconcile_missing_and_reports.py --apply
    python reconcile_missing_and_reports.py --apply --log recon2_log.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field

sys.path.insert(0, ".")

from reconcile_excel_reference import classify_platform, normalize_complaint_number, read_excel


@dataclass
class ComplaintReconciliation:
    complaint_number: str
    db_status: str | None = None
    db_complaint_id: str | None = None
    excel_target_count: int = 0
    existing_work_item_count: int = 0
    protected_count: int = 0
    missing_targets: list[tuple[str, str]] = field(default_factory=list)  # (platform, raw_value)
    report_status: str = "NOT_CHECKED"  # NOT_APPLICABLE / ALREADY_LINKED / FOUND / AMBIGUOUS / NOT_FOUND
    matching_reports: list[str] = field(default_factory=list)
    match_reason: str | None = None
    errors: list[str] = field(default_factory=list)


# Matches the complaint number as a whole token in a report filename --
# e.g. "163-2026" inside "163-2026_Report.pdf" or "Investigation_163-2026
# _Final.pdf", but NEVER as a substring of a larger number, so "1163-2026"
# or "163-20260" can never match "163-2026". This is the safe-boundary
# rule the task explicitly requires.
def _report_name_matches_complaint(report_name: str, complaint_number: str) -> bool:
    escaped = re.escape(complaint_number)
    pattern = rf"(?<!\d){escaped}(?!\d)"
    return bool(re.search(pattern, report_name))


def build_reconciliation(session, excel_rows) -> list[ComplaintReconciliation]:
    from sqlalchemy import select

    from app.models.complaint import Complaint
    from app.models.investigation_target import InvestigationTarget
    from app.models.indicator import Indicator
    from app.models.report_intelligence_document import ReportIntelligenceDocument
    from app.modules.historical_migration.normalization import normalize_indicator

    by_complaint: dict[str, list] = defaultdict(list)
    for row in excel_rows:
        if row.complaint_number and row.link_handle:
            by_complaint[row.complaint_number].append(row)

    results: list[ComplaintReconciliation] = []

    for complaint_number, rows in sorted(by_complaint.items()):
        rec = ComplaintReconciliation(complaint_number=complaint_number, excel_target_count=len(rows))

        complaint = session.scalar(
            select(Complaint).where(Complaint.complaint_number == complaint_number, Complaint.deleted_at.is_(None))
        )
        if complaint is None:
            rec.errors.append("Complaint not found in database — skipped (this script never creates new complaints).")
            results.append(rec)
            continue

        rec.db_complaint_id = str(complaint.id)
        rec.db_status = complaint.status

        existing_targets = session.scalars(
            select(InvestigationTarget).where(
                InvestigationTarget.complaint_id == complaint.id, InvestigationTarget.deleted_at.is_(None),
            )
        ).all()
        rec.existing_work_item_count = len(existing_targets)

        from app.models.report_link import ReportLink

        report_links_by_target = {
            rl.investigation_target_id: rl
            for rl in session.scalars(
                select(ReportLink).where(ReportLink.investigation_target_id.in_([t.id for t in existing_targets]))
            ).all()
        } if existing_targets else {}

        def _has_report(t) -> bool:
            rl = report_links_by_target.get(t.id)
            return rl is not None and rl.report_document_id is not None

        # Protected: Completed, Not Available, Duplicate-classified, or
        # already report-linked -- counted for visibility, never touched.
        protected_statuses = {"completed", "not_available"}
        rec.protected_count = sum(
            1 for t in existing_targets
            if t.status in protected_statuses
            or t.investigation_classification in ("duplicate", "previously_not_available")
            or _has_report(t)
        )

        # Build the set of (platform, normalized_value) already present for
        # THIS complaint, using the exact same normalize_indicator the rest
        # of the app uses -- never a second, ad-hoc matching rule.
        existing_normalized = set()
        for t in existing_targets:
            try:
                norm = normalize_indicator(t.platform, t.target_url or t.target_name)
                existing_normalized.add((t.platform, norm))
            except Exception:  # noqa: BLE001 - a single bad existing row must not abort reconciliation
                continue

        for row in rows:
            platform = row.platform_guess
            if platform is None:
                rec.errors.append(f"Row {row.row_number}: could not classify platform for {row.link_handle!r} — skipped.")
                continue
            try:
                norm = normalize_indicator(platform, row.link_handle)
            except Exception as exc:  # noqa: BLE001
                rec.errors.append(f"Row {row.row_number}: normalization failed for {row.link_handle!r}: {exc}")
                continue
            if (platform, norm) not in existing_normalized:
                rec.missing_targets.append((platform, row.link_handle))

        # Report matching -- ONLY for complaints whose CURRENT DB status is
        # Completed (never Partially Completed, per explicit requirement).
        if rec.db_status == "completed":
            already_linked = any(_has_report(t) for t in existing_targets)
            if already_linked:
                rec.report_status = "ALREADY_LINKED"
            else:
                candidates = session.scalars(select(ReportIntelligenceDocument)).all()

                # PRIMARY match: the dedicated complaint_number field,
                # populated during ingestion from the structured filename
                # convention (Platform-ComplaintNumber-Year-DDMMYYYY-Brand-...).
                # Confirmed against real data to be reliable where the
                # human-readable report_name is not (it's the investigated
                # brand name, not the complaint number, and was never a
                # trustworthy matching signal on its own).
                #
                # is_duplicate=True documents are the password-protected
                # copy of the same report (per the ingestion pipeline's own
                # dedup logic) -- excluded here, otherwise every genuine
                # single-report match would incorrectly present as two
                # matches (AMBIGUOUS) instead of one.
                field_matches = [
                    c for c in candidates
                    if c.complaint_number == complaint_number and not c.is_duplicate
                ]

                if field_matches:
                    if len(field_matches) == 1:
                        rec.report_status = "FOUND"
                        rec.matching_reports = [field_matches[0].report_name]
                        rec.match_reason = "complaint_number field (exact)"
                    else:
                        rec.report_status = "AMBIGUOUS"
                        rec.matching_reports = [c.report_name for c in field_matches]
                else:
                    # FALLBACK: some older/legacy documents may predate the
                    # complaint_number field being populated at all -- only
                    # reached when the reliable field yields nothing.
                    regex_matches = [
                        c.report_name for c in candidates
                        if not c.is_duplicate and _report_name_matches_complaint(c.report_name, complaint_number)
                    ]
                    if len(regex_matches) == 1:
                        rec.report_status = "FOUND"
                        rec.matching_reports = regex_matches
                        rec.match_reason = "filename regex (fallback — complaint_number field was empty)"
                    elif len(regex_matches) > 1:
                        rec.report_status = "AMBIGUOUS"
                        rec.matching_reports = regex_matches
                    else:
                        rec.report_status = "NOT_FOUND"
        else:
            rec.report_status = "NOT_APPLICABLE"

        results.append(rec)

    return results


def print_dry_run_summary(results: list[ComplaintReconciliation]) -> None:
    total_missing_targets = sum(len(r.missing_targets) for r in results)
    complaints_with_missing = sum(1 for r in results if r.missing_targets)
    complaints_zero_wi = sum(1 for r in results if r.existing_work_item_count == 0 and r.db_complaint_id)
    total_protected = sum(r.protected_count for r in results)
    not_in_db = sum(1 for r in results if r.db_complaint_id is None)

    completed = [r for r in results if r.db_status == "completed"]
    found = sum(1 for r in completed if r.report_status == "FOUND")
    already_linked = sum(1 for r in completed if r.report_status == "ALREADY_LINKED")
    not_found = sum(1 for r in completed if r.report_status == "NOT_FOUND")
    ambiguous = sum(1 for r in completed if r.report_status == "AMBIGUOUS")

    print("=" * 70)
    print("DRY RUN SUMMARY")
    print("=" * 70)
    print(f"Total complaints in Excel:          {len(results)}")
    print(f"Complaints not found in database:   {not_in_db}")
    print(f"Complaints with zero Work Items:     {complaints_zero_wi}")
    print(f"Complaints with missing targets:    {complaints_with_missing}")
    print(f"Total missing Work Items to create:  {total_missing_targets}")
    print(f"Total protected Work Items:          {total_protected}")
    print()
    print(f"Completed complaints:                {len(completed)}")
    print(f"  Reports found (unambiguous):        {found}")
    print(f"  Already linked:                     {already_linked}")
    print(f"  Reports not found:                  {not_found}")
    print(f"  Ambiguous (multiple matches):        {ambiguous}")
    print("=" * 70)

    print("\nPER-COMPLAINT DETAIL:\n")
    for r in results:
        if r.db_complaint_id is None:
            print(f"{r.complaint_number}: NOT IN DATABASE — {'; '.join(r.errors)}")
            continue
        print(f"{r.complaint_number}")
        print(f"  DB Status: {r.db_status}")
        print(f"  Excel Targets: {r.excel_target_count}")
        print(f"  Existing Work Items: {r.existing_work_item_count}")
        print(f"  Protected: {r.protected_count}")
        print(f"  Missing: {len(r.missing_targets)}")
        if r.missing_targets:
            action = f"CREATE {len(r.missing_targets)} WORK ITEM(S)"
            for plat, val in r.missing_targets[:5]:
                print(f"    - [{plat}] {val}")
            if len(r.missing_targets) > 5:
                print(f"    ... and {len(r.missing_targets) - 5} more")
        else:
            action = "NO MISSING WORK ITEMS"
        if r.db_status == "completed":
            if r.report_status == "FOUND":
                action += " + LINK REPORT"
                print(f"  Report: FOUND — {r.matching_reports[0]}")
            elif r.report_status == "ALREADY_LINKED":
                print("  Report: ALREADY LINKED")
            elif r.report_status == "AMBIGUOUS":
                action += " + REPORT AMBIGUOUS (no auto-link)"
                print(f"  Report: AMBIGUOUS — {len(r.matching_reports)} matches:")
                for m in r.matching_reports:
                    print(f"    - {m}")
            elif r.report_status == "NOT_FOUND":
                print("  Report: NOT FOUND")
        if r.errors:
            for e in r.errors:
                print(f"  ERROR: {e}")
        print(f"  Action: {action}")
        print()


def apply_changes(session, results: list[ComplaintReconciliation]) -> dict:
    """Only ever CREATEs missing Work Items and LINKs unambiguous report
    matches. Never touches an existing Work Item's status, classification,
    or report link."""

    from uuid import UUID

    from app.modules.complaints.bulk_entry_service import create_work_items_from_bulk_text
    from app.modules.complaints.repository import set_target_report_reference
    from app.models.report_intelligence_document import ReportIntelligenceDocument
    from sqlalchemy import select

    counts = {"work_items_created": 0, "reports_linked": 0, "errors": 0}

    for r in results:
        if r.db_complaint_id is None:
            continue

        if r.missing_targets:
            text = "\n".join(val for _plat, val in r.missing_targets)
            try:
                summary = create_work_items_from_bulk_text(session, UUID(r.db_complaint_id), text)
                counts["work_items_created"] += summary.created

                # This script creates Work Items directly (bypassing the
                # normal bulk-add HTTP endpoint), which is where the initial
                # health check is normally triggered via BackgroundTasks.
                # Reuse the exact same function here so newly-created
                # website Work Items don't sit at Pending forever with no
                # health-check record at all.
                from app.modules.reverification.engine import run_initial_check

                for result_row in summary.results:
                    if result_row.target_id is None or result_row.platform != "website":
                        continue
                    try:
                        run_initial_check(session, result_row.target_id)
                    except Exception as exc:  # noqa: BLE001 - one Work Item's check failure must never abort reconciliation
                        counts["errors"] += 1
                        r.errors.append(f"Initial health check failed for {result_row.target_id}: {exc}")
            except Exception as exc:  # noqa: BLE001 - one complaint's failure must never abort the rest
                counts["errors"] += 1
                r.errors.append(f"Work Item creation failed: {exc}")

        if r.report_status == "FOUND" and r.matching_reports:
            report_name = r.matching_reports[0]
            if r.match_reason and "fallback" in r.match_reason:
                doc = session.scalar(
                    select(ReportIntelligenceDocument).where(
                        ReportIntelligenceDocument.report_name == report_name,
                        ReportIntelligenceDocument.is_duplicate.is_(False),
                    )
                )
            else:
                doc = session.scalar(
                    select(ReportIntelligenceDocument).where(
                        ReportIntelligenceDocument.complaint_number == r.complaint_number,
                        ReportIntelligenceDocument.is_duplicate.is_(False),
                    )
                )
            if doc is not None:
                from app.models.investigation_target import InvestigationTarget
                from app.models.report_link import ReportLink

                all_targets = session.scalars(
                    select(InvestigationTarget).where(
                        InvestigationTarget.complaint_id == UUID(r.db_complaint_id),
                        InvestigationTarget.deleted_at.is_(None),
                    )
                ).all()
                already_linked_ids = {
                    rl.investigation_target_id
                    for rl in session.scalars(
                        select(ReportLink).where(
                            ReportLink.investigation_target_id.in_([t.id for t in all_targets]),
                            ReportLink.report_document_id.is_not(None),
                        )
                    ).all()
                }
                targets = [t for t in all_targets if t.id not in already_linked_ids]
                for t in targets:
                    try:
                        set_target_report_reference(session, UUID(r.db_complaint_id), t.id, doc.id)
                        counts["reports_linked"] += 1
                    except Exception as exc:  # noqa: BLE001
                        counts["errors"] += 1
                        r.errors.append(f"Report link failed for target {t.id}: {exc}")

    session.commit()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--excel", default="Complaint_Links_Individual_12Aug.xlsx")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--log", default=None)
    args = parser.parse_args()

    from app.database.session import create_session_factory

    excel_rows = read_excel(args.excel)
    session = create_session_factory()()
    try:
        results = build_reconciliation(session, excel_rows)
        print_dry_run_summary(results)

        if args.log:
            with open(args.log, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["complaint_number", "db_status", "existing_work_items", "missing", "report_status"])
                for r in results:
                    writer.writerow([r.complaint_number, r.db_status, r.existing_work_item_count, len(r.missing_targets), r.report_status])

        if args.apply:
            print("\n" + "=" * 70)
            print("APPLYING CHANGES")
            print("=" * 70)
            counts = apply_changes(session, results)
            print(f"Work Items created: {counts['work_items_created']}")
            print(f"Reports linked: {counts['reports_linked']}")
            print(f"Errors: {counts['errors']}")
        else:
            print("\nDRY RUN ONLY — no changes were made. Re-run with --apply to perform them.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
