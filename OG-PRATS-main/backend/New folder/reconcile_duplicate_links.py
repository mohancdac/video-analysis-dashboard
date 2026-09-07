"""Create complaint-level DUPLICATE RELATIONSHIPS ONLY, using the Excel's
Duplicate Of (S.No) column as reference. This is NOT a data migration and
NOT a status/report reconciliation.

The ONLY database write this script ever performs is setting
Complaint.duplicate_of_complaint_id. It never touches:
  Work Item target/platform/status/assignment/remarks/classification,
  report links, Report Intelligence records, submitted-report data,
  complaint number/status/priority/remarks, or anything else.

    python reconcile_duplicate_links.py --dry-run     # default, writes nothing
    python reconcile_duplicate_links.py --apply
    python reconcile_duplicate_links.py --apply --log duplicate_links_log.csv

Complaint-number matching: the Excel and database use different formats
for the same complaint (e.g. Excel "165-2026" vs DB "165" vs DB
"165/2026"). Rather than assuming any specific format equivalence, this
script extracts the LEADING INTEGER from both sides and matches on that
alone -- if that produces exactly one database complaint, the mapping is
used; if it produces zero or more than one, the relationship is logged
as "could not confidently map", never guessed.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
from dataclasses import dataclass, field

from reconcile_excel_reference import ExcelRow, read_excel

_LEADING_INT_RE = re.compile(r"^\s*(\d+)")


def leading_int(value: str | None) -> int | None:
    if not value:
        return None
    m = _LEADING_INT_RE.match(str(value))
    return int(m.group(1)) if m else None


@dataclass
class DuplicateCandidate:
    excel_complaint_number: str
    excel_sno_reference: str
    resolved_original_excel_number: str | None
    db_duplicate_complaint_number: str | None
    db_original_complaint_number: str | None
    work_item_platform: str | None
    work_item_target: str | None
    status: str  # "proposed" | "already_exists" | "could_not_map" | "no_exact_work_item_match" | "conflict"
    detail: str = ""


@dataclass
class DryRunReport:
    excel_duplicate_relationships_reviewed: int = 0
    candidates: list[DuplicateCandidate] = field(default_factory=list)

    @property
    def proposed(self) -> list[DuplicateCandidate]:
        return [c for c in self.candidates if c.status == "proposed"]

    @property
    def already_existing(self) -> list[DuplicateCandidate]:
        return [c for c in self.candidates if c.status == "already_exists"]

    @property
    def could_not_map(self) -> list[DuplicateCandidate]:
        return [c for c in self.candidates if c.status == "could_not_map"]

    @property
    def no_exact_match(self) -> list[DuplicateCandidate]:
        return [c for c in self.candidates if c.status == "no_exact_work_item_match"]

    @property
    def conflicts(self) -> list[DuplicateCandidate]:
        return [c for c in self.candidates if c.status == "conflict"]


def _resolve_sno_to_excel_complaint(sno: str, excel_by_leading_int: dict[int, list[ExcelRow]]) -> str | None:
    """'S.No 36' refers to the complaint whose own leading number is 36
    -- resolved by leading-integer match against the Excel's own
    complaint numbers, the same principle used for the DB side."""

    n = leading_int(sno)
    if n is None:
        return None
    matches = excel_by_leading_int.get(n, [])
    numbers = {r.complaint_number for r in matches if r.complaint_number}
    if len(numbers) == 1:
        return next(iter(numbers))
    return None  # zero or ambiguous — never guessed


def build_dry_run(session, excel_rows: list[ExcelRow]) -> DryRunReport:
    from sqlalchemy import select

    from app.models.complaint import Complaint
    from app.models.indicator import Indicator
    from app.models.investigation_target import InvestigationTarget
    from app.modules.historical_migration.normalization import normalize_indicator

    report = DryRunReport()

    # Group Excel rows by their own leading integer, for S.No resolution.
    excel_by_leading_int: dict[int, list[ExcelRow]] = {}
    for r in excel_rows:
        n = leading_int(r.complaint_number)
        if n is not None:
            excel_by_leading_int.setdefault(n, []).append(r)

    # Database complaints indexed by leading integer.
    db_complaints = list(session.scalars(select(Complaint)).all())
    db_by_leading_int: dict[int, list[Complaint]] = {}
    for c in db_complaints:
        n = leading_int(c.complaint_number)
        if n is not None:
            db_by_leading_int.setdefault(n, []).append(c)

    def resolve_db_complaint(excel_number: str) -> tuple[object | None, str]:
        n = leading_int(excel_number)
        candidates = db_by_leading_int.get(n, []) if n is not None else []
        if len(candidates) == 1:
            return candidates[0], ""
        if len(candidates) == 0:
            return None, f"no DB complaint with leading number {n}"
        return None, f"ambiguous — {len(candidates)} DB complaints share leading number {n}"

    # Database indicator/target lookup for exact-match verification.
    db_indicators = {i.normalized_value: i for i in session.scalars(select(Indicator)).all()}
    db_targets_by_indicator_and_complaint: dict[tuple[str, object], list[InvestigationTarget]] = {}
    for t in session.scalars(select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))).all():
        if t.indicator_id:
            ind = session.get(Indicator, t.indicator_id)
            if ind:
                db_targets_by_indicator_and_complaint.setdefault((ind.normalized_value, t.complaint_id), []).append(t)

    seen_pairs: set[tuple[str, str]] = set()  # (excel_dup_number, excel_orig_number) — avoid duplicate rows for the same relationship

    for row in excel_rows:
        if not row.duplicate_of_sno or not row.complaint_number:
            continue

        # A cell can list multiple S.No values ("52, 55") — each is its own candidate relationship.
        for sno_part in re.split(r"[,;]+", row.duplicate_of_sno):
            sno_part = sno_part.strip()
            if not sno_part or not sno_part.isdigit():
                continue  # e.g. "not specified in source" — never guessed

            report.excel_duplicate_relationships_reviewed += 1

            resolved_original_excel = _resolve_sno_to_excel_complaint(sno_part, excel_by_leading_int)
            pair_key = (row.complaint_number, resolved_original_excel or f"S.No {sno_part}")
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            if resolved_original_excel is None:
                report.candidates.append(
                    DuplicateCandidate(
                        excel_complaint_number=row.complaint_number, excel_sno_reference=sno_part,
                        resolved_original_excel_number=None, db_duplicate_complaint_number=None,
                        db_original_complaint_number=None, work_item_platform=row.platform_guess,
                        work_item_target=row.link_handle, status="could_not_map",
                        detail=f"S.No {sno_part} does not resolve to exactly one Excel complaint number",
                    )
                )
                continue

            if resolved_original_excel == row.complaint_number:
                continue  # a complaint referencing itself — not a real relationship, skip silently

            db_dup, dup_reason = resolve_db_complaint(row.complaint_number)
            db_orig, orig_reason = resolve_db_complaint(resolved_original_excel)

            if db_dup is None or db_orig is None:
                report.candidates.append(
                    DuplicateCandidate(
                        excel_complaint_number=row.complaint_number, excel_sno_reference=sno_part,
                        resolved_original_excel_number=resolved_original_excel,
                        db_duplicate_complaint_number=db_dup.complaint_number if db_dup else None,
                        db_original_complaint_number=db_orig.complaint_number if db_orig else None,
                        work_item_platform=row.platform_guess, work_item_target=row.link_handle,
                        status="could_not_map", detail=f"{dup_reason or ''} {orig_reason or ''}".strip(),
                    )
                )
                continue

            if db_dup.id == db_orig.id:
                continue  # both sides resolved to the same DB complaint — nothing to link

            # Verify an EXACT Work Item match exists between the two DB complaints —
            # never link on the strength of the Excel row alone.
            platforms_to_try = ["android", "ios"] if row.platform_guess == "app" else [row.platform_guess] if row.platform_guess else []
            exact_match_found = False
            matched_platform = None
            for platform in platforms_to_try:
                norm = normalize_indicator(platform, row.link_handle)
                if (norm, db_dup.id) in db_targets_by_indicator_and_complaint and (norm, db_orig.id) in db_targets_by_indicator_and_complaint:
                    exact_match_found = True
                    matched_platform = platform
                    break

            if not exact_match_found:
                report.candidates.append(
                    DuplicateCandidate(
                        excel_complaint_number=row.complaint_number, excel_sno_reference=sno_part,
                        resolved_original_excel_number=resolved_original_excel,
                        db_duplicate_complaint_number=db_dup.complaint_number,
                        db_original_complaint_number=db_orig.complaint_number,
                        work_item_platform=row.platform_guess, work_item_target=row.link_handle,
                        status="no_exact_work_item_match",
                        detail="No exact Work Item match found in both complaints for this target — not linked",
                    )
                )
                continue

            already_linked = db_dup.duplicate_of_complaint_id == db_orig.id
            if already_linked:
                status = "already_exists"
            elif db_dup.duplicate_of_complaint_id is not None:
                status = "conflict"
            else:
                status = "proposed"

            report.candidates.append(
                DuplicateCandidate(
                    excel_complaint_number=row.complaint_number, excel_sno_reference=sno_part,
                    resolved_original_excel_number=resolved_original_excel,
                    db_duplicate_complaint_number=db_dup.complaint_number, db_original_complaint_number=db_orig.complaint_number,
                    work_item_platform=matched_platform, work_item_target=row.link_handle, status=status,
                    detail="" if status != "conflict" else f"already linked to a DIFFERENT complaint (id={db_dup.duplicate_of_complaint_id})",
                )
            )

    # A single complaint can only have ONE duplicate_of_complaint_id. If the
    # source Excel itself lists more than one distinct original for the
    # same duplicate complaint (e.g. a "Duplicate Of (S.No)" cell reading
    # "53, 34"), that is a genuine ambiguity in the source data, not
    # something to silently resolve by picking whichever happened to be
    # proposed first — every such candidate is reclassified as a conflict.
    proposed_originals_by_duplicate: dict[str, set[str]] = {}
    for c in report.candidates:
        if c.status == "proposed":
            proposed_originals_by_duplicate.setdefault(c.db_duplicate_complaint_number, set()).add(c.db_original_complaint_number)

    ambiguous_duplicates = {k for k, v in proposed_originals_by_duplicate.items() if len(v) > 1}
    for c in report.candidates:
        if c.status == "proposed" and c.db_duplicate_complaint_number in ambiguous_duplicates:
            others = proposed_originals_by_duplicate[c.db_duplicate_complaint_number] - {c.db_original_complaint_number}
            c.status = "conflict"
            c.detail = f"Excel lists multiple distinct originals for this complaint: {sorted(proposed_originals_by_duplicate[c.db_duplicate_complaint_number])} — not applied, needs Admin review"

    return report


def apply_duplicate_links(session, report: DryRunReport) -> dict:
    """The ONLY write this script performs: setting
    Complaint.duplicate_of_complaint_id on the DUPLICATE side of each
    'proposed' candidate. Nothing about the Work Item, its status, its
    report, or its assignment is touched — this deliberately does NOT
    call apply_complaint_link/apply_admin_classification, since those
    also materialize Work Item status/report changes, which this task
    explicitly forbids."""

    from sqlalchemy import select

    from app.models.complaint import Complaint

    created = 0
    for c in report.proposed:
        dup_complaint = session.scalar(select(Complaint).where(Complaint.complaint_number == c.db_duplicate_complaint_number))
        orig_complaint = session.scalar(select(Complaint).where(Complaint.complaint_number == c.db_original_complaint_number))
        if dup_complaint is None or orig_complaint is None:
            continue
        if dup_complaint.duplicate_of_complaint_id is not None:
            continue  # a concurrent change since the dry run — skip rather than overwrite
        dup_complaint.duplicate_of_complaint_id = orig_complaint.id
        created += 1

    session.commit()
    return {"created": created}


def print_report(report: DryRunReport, *, applied: bool) -> None:
    heading = "DUPLICATE LINK RECONCILIATION — APPLIED" if applied else "DUPLICATE LINK RECONCILIATION DRY RUN"
    print(f"\n{heading}\n")
    print(f"Excel duplicate relationships reviewed: {report.excel_duplicate_relationships_reviewed}")
    print(f"Valid database duplicate relationships found: {len(report.proposed) + len(report.already_existing)}")
    print(f"{'Created' if applied else 'New duplicate relationships proposed'}: {len(report.proposed)}")
    print(f"Already-existing relationships: {len(report.already_existing)}")
    print(f"Could not confidently map: {len(report.could_not_map)}")
    print(f"No exact Work Item match (not linked): {len(report.no_exact_match)}")
    print(f"Conflicts requiring Admin review: {len(report.conflicts)}")

    if report.proposed:
        print(f"\n{'Applied' if applied else 'Proposed'} relationships:")
        for c in report.proposed[:50]:
            print(f"  Complaint {c.db_duplicate_complaint_number}  ->  Duplicate of  ->  Complaint {c.db_original_complaint_number}")
            print(f"    Work Item: {c.work_item_platform} — {c.work_item_target}")

    if report.conflicts:
        print("\nConflicts (existing DB relationship points elsewhere — NOT overwritten):")
        for c in report.conflicts:
            print(f"  Complaint {c.db_duplicate_complaint_number}: Excel suggests {c.db_original_complaint_number}, but {c.detail}")

    print(
        "\nDatabase complaints changed: 0 (only duplicate_of_complaint_id may be set)\n"
        "Work Items changed: 0\nStatuses changed: 0\nAssignments changed: 0\n"
        "Report links changed: 0\nReport Intelligence records changed: 0\n"
        "Submitted reports changed: 0\nDownloaded files changed: 0"
    )


def write_log(report: DryRunReport, path: str, *, applied: bool) -> None:
    timestamp = dt.datetime.now(dt.timezone.utc).isoformat()
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([
            "timestamp", "applied", "excel_complaint", "sno_reference", "db_duplicate_complaint",
            "db_original_complaint", "platform", "target", "status", "detail",
        ])
        for c in report.candidates:
            writer.writerow([
                timestamp, applied, c.excel_complaint_number, c.excel_sno_reference,
                c.db_duplicate_complaint_number, c.db_original_complaint_number,
                c.work_item_platform, c.work_item_target, c.status, c.detail,
            ])


def main() -> None:
    parser = argparse.ArgumentParser(description="Create complaint-level duplicate relationships ONLY, from Excel reference data.")
    parser.add_argument("--excel", default="Complaint_Links_Individual_12Aug.xlsx")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--log", default=None)
    parser.add_argument("--investigate", action="store_true", help="Read-only: investigate a chain for one Work Item, no writes.")
    parser.add_argument("--platform", default=None, help="Platform for --investigate (e.g. telegram).")
    parser.add_argument("--target", default=None, help="Target value for --investigate (e.g. https://t.me/example).")
    args = parser.parse_args()

    from app.core.config import get_settings
    from app.database.session import create_session_factory

    if args.investigate:
        if not args.platform or not args.target:
            parser.error("--investigate requires --platform and --target")
        get_settings()
        with create_session_factory()() as session:
            result = investigate_work_item_chain(session, args.platform, args.target)
            print_chain_investigation(result, args.platform, args.target)
        return

    excel_rows = read_excel(args.excel)
    print(f"Read {len(excel_rows)} link rows from {args.excel}")

    get_settings()
    with create_session_factory()() as session:
        report = build_dry_run(session, excel_rows)

        if args.apply:
            result = apply_duplicate_links(session, report)
            print_report(report, applied=True)
            print(f"\nRelationships actually created this run: {result['created']}")
        else:
            print_report(report, applied=False)
            print("\nDry run only. Nothing was written. Re-run with --apply after review.")

        if args.log:
            write_log(report, args.log, applied=args.apply)
            print(f"\nLog written to: {args.log}")


if __name__ == "__main__":
    main()


# --------------------------------------------------------------------- #
# Read-only chain investigation — gathers database evidence for a
# specific exact Work Item and determines whether a confident canonical
# occurrence exists, WITHOUT writing anything and WITHOUT guessing when
# the evidence is ambiguous.
# --------------------------------------------------------------------- #

def investigate_work_item_chain(session, platform: str, target_value: str) -> dict:
    """Read-only. Finds every exact occurrence of (platform, target_value)
    across the whole database and gathers full evidence for each:
    complaint number, received date, Work Item id/created_at/status,
    assigned analyst, report association, and any EXISTING duplicate
    relationship (both Work Item-level and complaint-level).

    Uses the exact same strength ranking already used everywhere else in
    this project (Completed+Report > Completed > Not Available > Pending)
    -- not a new ranking system. A canonical occurrence is only declared
    when exactly ONE occurrence has the strictly highest strength; any
    tie, or any existing relationship that disagrees with the proposed
    one, falls back to 'ADMIN REVIEW REQUIRED' rather than being decided
    automatically.
    """

    from sqlalchemy import select

    from app.models.complaint import Complaint
    from app.models.indicator import Indicator
    from app.models.investigation_target import InvestigationTarget
    from app.models.user import User
    from app.models.work_item_report import WorkItemReport
    from app.modules.historical_migration.normalization import normalize_indicator
    from app.modules.resolution.sync_service import _strength

    norm = normalize_indicator(platform, target_value)
    indicator = session.scalar(select(Indicator).where(Indicator.normalized_value == norm))
    if indicator is None:
        return {"found": False, "reason": f"No Indicator record exists for {platform}:{target_value}"}

    targets = session.scalars(
        select(InvestigationTarget).where(
            InvestigationTarget.indicator_id == indicator.id, InvestigationTarget.deleted_at.is_(None),
        )
    ).all()

    occurrences = []
    for t in targets:
        complaint = session.get(Complaint, t.complaint_id)
        report_row = session.scalar(select(WorkItemReport).where(WorkItemReport.investigation_target_id == t.id))
        assigned_user = session.get(User, t.assigned_to_user_id) if t.assigned_to_user_id else None
        existing_original_complaint = session.get(Complaint, complaint.duplicate_of_complaint_id) if complaint.duplicate_of_complaint_id else None

        occurrences.append(
            {
                "complaint_number": complaint.complaint_number,
                "complaint_received_date": complaint.received_date.isoformat() if complaint.received_date else None,
                "work_item_id": str(t.id),
                "work_item_created_at": t.created_at.isoformat() if t.created_at else None,
                "status": t.status,
                "assigned_analyst": (assigned_user.full_name or assigned_user.username) if assigned_user else None,
                "has_report": report_row is not None,
                "report_document_id": str(report_row.report_document_id) if report_row else None,
                "classification_source": t.classification_source,
                "existing_duplicate_of_complaint": existing_original_complaint.complaint_number if existing_original_complaint else None,
                "strength": _strength(t, report_row is not None),
            }
        )

    if not occurrences:
        return {"found": True, "occurrences": [], "canonical": None, "reason": "Indicator exists but no active Work Item occurrences found."}

    max_strength = max(o["strength"] for o in occurrences)
    strongest = [o for o in occurrences if o["strength"] == max_strength]

    # Any existing complaint-level relationship that disagrees with what
    # the strength evidence alone would suggest is itself ambiguous —
    # never silently overridden.
    existing_relationships = {o["complaint_number"]: o["existing_duplicate_of_complaint"] for o in occurrences if o["existing_duplicate_of_complaint"]}

    if len(strongest) == 1 and max_strength > 0:
        canonical = strongest[0]
        conflicting_existing = [
            (num, orig) for num, orig in existing_relationships.items()
            if num != canonical["complaint_number"] and orig is not None and orig != canonical["complaint_number"]
        ]
        if conflicting_existing:
            return {
                "found": True, "occurrences": occurrences, "canonical": None,
                "reason": (
                    f"Strength evidence alone points to {canonical['complaint_number']}, but the database already "
                    f"has a conflicting relationship on record: {conflicting_existing} — needs Admin review, not overridden automatically."
                ),
            }
        return {
            "found": True, "occurrences": occurrences, "canonical": canonical["complaint_number"],
            "reason": (
                f"{canonical['complaint_number']} is the unique strongest occurrence "
                f"(status={canonical['status']}, has_report={canonical['has_report']}) — every other occurrence is weaker."
            ),
        }

    if max_strength == 0:
        return {
            "found": True, "occurrences": occurrences, "canonical": None,
            "reason": "Every occurrence is Pending — no occurrence has stronger evidence than any other. Cannot determine a canonical original.",
        }

    return {
        "found": True, "occurrences": occurrences, "canonical": None,
        "reason": f"{len(strongest)} occurrences tie for the strongest evidence ({[o['complaint_number'] for o in strongest]}) — ambiguous, cannot determine a canonical original automatically.",
    }


def print_chain_investigation(result: dict, platform: str, target_value: str) -> None:
    print(f"\nCHAIN INVESTIGATION (read-only — nothing modified)\n")
    print(f"Work Item: {platform} — {target_value}\n")

    if not result.get("found"):
        print(result["reason"])
        return

    print(f"{len(result['occurrences'])} occurrence(s) found in the database:\n")
    for o in sorted(result["occurrences"], key=lambda x: x["complaint_number"]):
        print(f"  Complaint {o['complaint_number']}")
        print(f"    Received date        : {o['complaint_received_date']}")
        print(f"    Work Item ID         : {o['work_item_id']}")
        print(f"    Work Item created    : {o['work_item_created_at']}")
        print(f"    Status               : {o['status']}")
        print(f"    Assigned analyst     : {o['assigned_analyst']}")
        print(f"    Report linked        : {o['has_report']}")
        print(f"    Classification source: {o['classification_source']}")
        print(f"    Existing Duplicate Of: {o['existing_duplicate_of_complaint']}")
        print()

    print("EVIDENCE USED FOR CANONICAL SELECTION:")
    print(f"  {result['reason']}\n")

    if result["canonical"]:
        non_canonical = [o["complaint_number"] for o in result["occurrences"] if o["complaint_number"] != result["canonical"]]
        print(f"A)\nCanonical complaint: {result['canonical']}")
        for num in non_canonical:
            print(f"Complaint {num}:\n    Duplicate of {result['canonical']}")
        print(f"    Reason: {result['reason']}")
    else:
        print(f"B)\nADMIN REVIEW REQUIRED\n    Reason: {result['reason']}")
