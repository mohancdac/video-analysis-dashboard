"""Reconcile the database against Complaint_Links_Individual_12Aug.xlsx,
using the workbook ONLY as complaint-number/link mapping reference data.

THE EXCEL STATUS COLUMN IS NEVER IMPORTED. Work Item status, Report
Intelligence linking, and complaint-status recalculation remain fully
governed by the application's existing services -- this script never
writes a status value taken from the spreadsheet.

    python reconcile_excel_reference.py --dry-run                 # default
    python reconcile_excel_reference.py --apply
    python reconcile_excel_reference.py --apply --log recon_log.csv

What this script does, precisely:
  1. Reads both sheets, forward-fills blank Complaint No cells.
  2. Normalizes each row's complaint number to the database's own
     "NNN-2026" format, regardless of whether the source cell was
     written as "38/2026", "1.0", or "102-2026".
  3. Classifies each Link/Handle value's platform using the same
     Telegram/Website distinction the rest of the app already uses, and
     normalizes it with the existing normalize_indicator() -- the exact
     same identity rule used everywhere else, no fuzzy matching.
  4. Cross-references each normalized (platform, value) against the
     database's existing Indicator/InvestigationTarget records.
  5. For rows genuinely missing from the database, this is reported as
     reference data only -- nothing is auto-created from the Excel; a
     missing link is surfaced for manual review, not silently added.
  6. Report Intelligence auto-matching and Not Available/Completed
     propagation reuse sync_exact_match_resolutions() -- NOT a second
     matching engine.
  7. Duplicate Of (S.No) values (including the same information found in
     free-text Status/Remarks via a specific misspelling pattern seen in
     this workbook, e.g. "Duplcate as 52") are surfaced as CANDIDATE
     complaint relationships for manual confirmation via the existing
     "Link Entire Complaint as Duplicate" feature -- never auto-applied.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
from dataclasses import dataclass, field

import openpyxl

_COMPLAINT_NUMBER_DECIMAL_RE = re.compile(r"^(\d+)\.0$")
_COMPLAINT_NUMBER_DOTYEAR_RE = re.compile(r"^(\d+)\.(\d{4})$")
_COMPLAINT_NUMBER_SLASH_RE = re.compile(r"^(\d+)/(\d{4})$")
_COMPLAINT_NUMBER_DASH_RE = re.compile(r"^(\d+)-(\d{4})$")

_TELEGRAM_RE = re.compile(r"(?:https?://)?(?:t(?:elegram)?\.me/|@)", re.IGNORECASE)
_DOMAIN_RE = re.compile(r"^(?:https?://)?(?:www\.)?[a-zA-Z0-9][a-zA-Z0-9-]*\.[a-zA-Z]{2,}(?:/\S*)?/?$")

# The "Duplicate Of (S.No)" relationship sometimes only appears embedded
# in a misspelled Status value in this specific workbook, e.g.
# "Duplcate as 52" -- never assumed for any OTHER phrasing, so this stays
# narrow and specific to what was actually observed in the source file.
_STATUS_DUPLICATE_HINT_RE = re.compile(r"dupl?[ie]?cate\s+as\s+(\d+)", re.IGNORECASE)


def normalize_complaint_number(raw: str, default_year: str = "2026") -> str | None:
    """Normalize '1.0' / '38/2026' / '102-2026' all to '38-2026' form,
    matching the database's own complaint_number convention."""

    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    # Strip a trailing "(Ad-hoc)" annotation seen on some rows in this
    # workbook — the underlying number is still parsed normally once removed.
    text = re.sub(r"\s*\(ad-hoc\)\s*$", "", text, flags=re.IGNORECASE).strip()

    m = _COMPLAINT_NUMBER_DASH_RE.match(text)
    if m:
        return f"{m.group(1)}-{m.group(2)}"

    m = _COMPLAINT_NUMBER_SLASH_RE.match(text)
    if m:
        return f"{m.group(1)}-{m.group(2)}"

    m = _COMPLAINT_NUMBER_DOTYEAR_RE.match(text)
    if m:
        return f"{m.group(1)}-{m.group(2)}"

    m = _COMPLAINT_NUMBER_DECIMAL_RE.match(text)
    if m:
        return f"{m.group(1)}-{default_year}"

    if text.isdigit():
        return f"{text}-{default_year}"

    return None  # anything else (e.g. a literal company name in that cell) — not a real complaint number


def classify_platform(raw_value: str) -> str | None:
    """Conservative platform classification for a single isolated
    value (not a text block) -- Telegram and Website are determinable
    from the string shape alone; anything else (a bare app/game name
    with no URL pattern) is ambiguous between Android/iOS and returned
    as 'app' for the caller to check against both."""

    value = (raw_value or "").strip()
    if not value:
        return None
    if _TELEGRAM_RE.match(value) or "t.me/" in value.lower():
        return "telegram"
    if _DOMAIN_RE.match(value) and "." in value:
        return "website"
    return "app"  # ambiguous — Android or iOS, disambiguated by DB lookup across both


@dataclass
class ExcelRow:
    row_number: int
    complaint_number_raw: str | None
    complaint_number: str | None
    file_name: str | None
    link_handle: str
    excel_status: str | None  # kept for reference/logging ONLY — never imported
    duplicate_of_sno: str | None
    remarks: str | None
    platform_guess: str | None


@dataclass
class ReconciliationReport:
    excel_total_complaints: int = 0
    db_total_complaints: int = 0
    missing_complaint_numbers: list[str] = field(default_factory=list)
    extra_db_complaint_numbers: list[str] = field(default_factory=list)
    excel_link_rows: int = 0
    exact_matches: int = 0
    excel_links_missing_from_db: list[dict] = field(default_factory=list)
    db_items_not_in_excel: int = 0
    duplicate_relationship_candidates: list[dict] = field(default_factory=list)
    unclassifiable_rows: list[dict] = field(default_factory=list)


def read_excel(path: str) -> list[ExcelRow]:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb["Individual Links by Complaint"]

    rows: list[ExcelRow] = []
    current_complaint_raw: str | None = None
    current_file_name: str | None = None

    for i, raw_row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        complaint_no, file_name, link_handle, status, dup_of, remarks = raw_row

        if complaint_no is not None:
            current_complaint_raw = complaint_no
            current_file_name = file_name
        # blank Complaint No rows belong to the PREVIOUS complaint — forward-filled, never treated as new

        if not link_handle or not str(link_handle).strip():
            continue  # a metadata-only row (shouldn't normally happen, but never treated as a target)

        link_value = str(link_handle).strip()
        if link_value.upper() == "MISSING":
            continue  # placeholder row, e.g. Complaint 179 — not a real target

        normalized_complaint = normalize_complaint_number(current_complaint_raw)

        # Duplicate Of: prefer the dedicated column; fall back to the
        # specific misspelling pattern observed in THIS workbook's Status
        # column when the dedicated column is empty.
        dup_value = str(dup_of).strip() if dup_of else None
        if not dup_value and status:
            hint = _STATUS_DUPLICATE_HINT_RE.search(str(status))
            if hint:
                dup_value = hint.group(1)

        rows.append(
            ExcelRow(
                row_number=i, complaint_number_raw=str(current_complaint_raw) if current_complaint_raw else None,
                complaint_number=normalized_complaint, file_name=current_file_name, link_handle=link_value,
                excel_status=str(status) if status else None, duplicate_of_sno=dup_value,
                remarks=str(remarks) if remarks else None, platform_guess=classify_platform(link_value),
            )
        )

    return rows


def build_report(session, excel_rows: list[ExcelRow]) -> ReconciliationReport:
    """Read-only: compares the Excel against the database, writes nothing."""

    from sqlalchemy import select

    from app.models.complaint import Complaint
    from app.models.indicator import Indicator
    from app.models.investigation_target import InvestigationTarget
    from app.modules.historical_migration.normalization import normalize_indicator

    report = ReconciliationReport()

    excel_complaint_numbers = {r.complaint_number for r in excel_rows if r.complaint_number}
    report.excel_total_complaints = len(excel_complaint_numbers)

    db_complaints = {c.complaint_number: c for c in session.scalars(select(Complaint)).all()}
    report.db_total_complaints = len(db_complaints)

    report.missing_complaint_numbers = sorted(excel_complaint_numbers - set(db_complaints.keys()))
    report.extra_db_complaint_numbers = sorted(set(db_complaints.keys()) - excel_complaint_numbers)

    db_indicators = {i.normalized_value: i for i in session.scalars(select(Indicator)).all()}
    db_targets_by_indicator: dict[str, list[InvestigationTarget]] = {}
    for t in session.scalars(select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))).all():
        if t.indicator_id:
            ind = session.get(Indicator, t.indicator_id)
            if ind:
                db_targets_by_indicator.setdefault(ind.normalized_value, []).append(t)

    linked_db_target_ids: set = set()

    for row in excel_rows:
        report.excel_link_rows += 1

        if row.platform_guess is None:
            report.unclassifiable_rows.append({"row": row.row_number, "value": row.link_handle})
            continue

        platforms_to_try = ["android", "ios"] if row.platform_guess == "app" else [row.platform_guess]
        matched = False
        for platform in platforms_to_try:
            norm = normalize_indicator(platform, row.link_handle)
            if norm in db_indicators and norm in db_targets_by_indicator:
                report.exact_matches += 1
                matched = True
                for t in db_targets_by_indicator[norm]:
                    linked_db_target_ids.add(t.id)
                break

        if not matched:
            report.excel_links_missing_from_db.append(
                {
                    "complaint_number": row.complaint_number, "complaint_number_raw": row.complaint_number_raw,
                    "link_handle": row.link_handle, "platform_guess": row.platform_guess,
                }
            )

        if row.duplicate_of_sno:
            report.duplicate_relationship_candidates.append(
                {
                    "complaint_number": row.complaint_number, "duplicate_of_sno": row.duplicate_of_sno,
                    "link_handle": row.link_handle, "source": "column" if not row.excel_status or "dupl" not in (row.excel_status or "").lower() else "status_text",
                }
            )

    total_db_targets = sum(len(v) for v in db_targets_by_indicator.values())
    report.db_items_not_in_excel = total_db_targets - len(linked_db_target_ids)

    return report


def print_report(report: ReconciliationReport) -> None:
    print("\nRECONCILIATION DRY RUN (Excel reference vs. database)\n")
    print(f"Total complaints in Excel:      {report.excel_total_complaints}")
    print(f"Total complaints in database:   {report.db_total_complaints}")
    print(f"\nMissing complaint numbers (in Excel, not in DB): {len(report.missing_complaint_numbers)}")
    if report.missing_complaint_numbers:
        print(" ", report.missing_complaint_numbers[:30], "..." if len(report.missing_complaint_numbers) > 30 else "")
    print(f"\nExtra DB complaint numbers (in DB, not in Excel): {len(report.extra_db_complaint_numbers)}")
    if report.extra_db_complaint_numbers:
        print(" ", report.extra_db_complaint_numbers[:30], "..." if len(report.extra_db_complaint_numbers) > 30 else "")
    print(f"\nExcel link rows:                {report.excel_link_rows}")
    print(f"Exact Work Item matches:        {report.exact_matches}")
    print(f"Excel links missing from DB:    {len(report.excel_links_missing_from_db)}")
    print(f"DB Work Items not found in Excel: {report.db_items_not_in_excel}")
    print(f"\nDuplicate-of candidates found (NOT auto-applied): {len(report.duplicate_relationship_candidates)}")
    print(f"Unclassifiable rows (could not determine platform): {len(report.unclassifiable_rows)}")
    print(
        "\nNote — this script never reads or imports the Excel Status column into\n"
        "the database. Completed/Not Available/report-linking changes come\n"
        "exclusively from sync_exact_match_resolutions() (the existing exact-\n"
        "match reconciliation engine), run separately below."
    )


def write_log(report: ReconciliationReport, path: str) -> None:
    timestamp = dt.datetime.now(dt.timezone.utc).isoformat()
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["timestamp", "category", "complaint_number", "value", "detail"])
        for m in report.missing_complaint_numbers:
            writer.writerow([timestamp, "missing_complaint", m, "", ""])
        for row in report.excel_links_missing_from_db:
            writer.writerow([timestamp, "link_missing_from_db", row["complaint_number"], row["link_handle"], row["platform_guess"]])
        for c in report.duplicate_relationship_candidates:
            writer.writerow([timestamp, "duplicate_candidate", c["complaint_number"], c["link_handle"], f"S.No {c['duplicate_of_sno']} ({c['source']})"])
        for u in report.unclassifiable_rows:
            writer.writerow([timestamp, "unclassifiable", "", u["value"], f"row {u['row']}"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile the database against the Excel reference workbook.")
    parser.add_argument("--excel", default="Complaint_Links_Individual_12Aug.xlsx")
    parser.add_argument("--apply", action="store_true", help="Also run sync_exact_match_resolutions() to apply propagation.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--log", default=None)
    args = parser.parse_args()

    excel_rows = read_excel(args.excel)
    print(f"Read {len(excel_rows)} link rows from {args.excel}")

    from app.core.config import get_settings
    from app.database.session import create_session_factory

    get_settings()
    with create_session_factory()() as session:
        report = build_report(session, excel_rows)
        print_report(report)

        if args.log:
            write_log(report, args.log)
            print(f"\nReconciliation log written to: {args.log}")

        if args.apply:
            from app.modules.resolution.sync_service import sync_exact_match_resolutions

            print("\n--- Running existing exact-match resolution engine (Completed/Not Available propagation) ---")
            sync_summary = sync_exact_match_resolutions(session, dry_run=False)
            print(f"Work Items examined: {sync_summary.total_work_items_examined}")
            print(f"New report matches: {sync_summary.new_report_matches}")
            print(f"Marked Completed: {sync_summary.work_items_marked_completed}")
            print(f"Marked Not Available: {sync_summary.work_items_marked_not_available}")
            print(f"Complaints recalculated: {sync_summary.complaints_recalculated}")
        else:
            print("\nDry run only. Re-run with --apply to run the existing exact-match resolution engine.")


if __name__ == "__main__":
    main()
