"""READ-ONLY investigation script -- makes ZERO writes to the database.

Checks, for specific complaints:
  1. Does a ReportIntelligenceDocument exist with a matching dedicated
     complaint_number field (NOT the filename regex the reconciliation
     script currently uses)?
  2. What is the exact report_name / file_name / complaint_number stored?
  3. Does the filename-regex approach the reconciliation script currently
     uses actually match, or is that where it's failing?

Also checks:
  - The lowest complaint_number currently in the complaints table
  - Whether 85-2027 and 86-2028 exist in the database at all

    python investigate_report_matching.py --complaints 103-2026 104-2026 105-2026
"""

from __future__ import annotations

import argparse
import re
import sys

sys.path.insert(0, ".")


def _report_name_matches_complaint(report_name: str, complaint_number: str) -> bool:
    escaped = re.escape(complaint_number)
    pattern = rf"(?<!\d){escaped}(?!\d)"
    return bool(re.search(pattern, report_name))


def investigate_complaint(session, complaint_number: str) -> None:
    from sqlalchemy import select
    from app.models.complaint import Complaint
    from app.models.report_intelligence_document import ReportIntelligenceDocument

    print(f"\n{'=' * 70}")
    print(f"Complaint: {complaint_number}")
    print("=" * 70)

    complaint = session.scalar(
        select(Complaint).where(Complaint.complaint_number == complaint_number, Complaint.deleted_at.is_(None))
    )
    if complaint is None:
        print("  Complaint not found in database at all.")
        return
    print(f"  DB Status: {complaint.status}")

    # Check 1: dedicated complaint_number field (exact match, normalized)
    exact_field_matches = session.scalars(
        select(ReportIntelligenceDocument).where(ReportIntelligenceDocument.complaint_number == complaint_number)
    ).all()

    if exact_field_matches:
        print(f"\n  ✅ FOUND via dedicated complaint_number field ({len(exact_field_matches)} match(es)):")
        for doc in exact_field_matches:
            print(f"     Report name:      {doc.report_name!r}")
            print(f"     File name:        {doc.file_name!r}")
            print(f"     complaint_number: {doc.complaint_number!r}")
            print(f"     is_duplicate:     {doc.is_duplicate}")
            regex_would_match = _report_name_matches_complaint(doc.report_name, complaint_number)
            print(f"     Old regex-on-filename would have matched: {regex_would_match}")
            if not regex_would_match:
                print(f"     >>> THIS is why the old logic reported NOT FOUND — the complaint_number")
                print(f"     >>> field is correctly populated, but the report_name text doesn't")
                print(f"     >>> literally contain '{complaint_number}' as the regex required.")
    else:
        print("\n  No exact match via the dedicated complaint_number field.")

        # Check 2: does ANY document's complaint_number look related (different normalization)?
        all_docs = session.scalars(select(ReportIntelligenceDocument)).all()
        loose_number = complaint_number.split("-")[0]
        near_matches = [
            d for d in all_docs
            if d.complaint_number and loose_number in d.complaint_number
        ]
        if near_matches:
            print(f"  Possible near-matches by complaint_number field (different format?):")
            for d in near_matches[:5]:
                print(f"     complaint_number={d.complaint_number!r}  report_name={d.report_name!r}")
        else:
            print(f"  No document's complaint_number field contains '{loose_number}' either.")

        # Check 3: does the OLD regex-on-filename approach find anything?
        regex_matches = [d for d in all_docs if _report_name_matches_complaint(d.report_name, complaint_number)]
        if regex_matches:
            print(f"\n  Note: old regex-on-filename approach WOULD have matched {len(regex_matches)} doc(s):")
            for d in regex_matches[:5]:
                print(f"     report_name={d.report_name!r}  complaint_number field={d.complaint_number!r}")
        else:
            print(f"\n  Old regex-on-filename approach also finds nothing.")
            print(f"  -> Likely Case E (never imported) or Case F (genuinely doesn't exist).")


def check_lowest_complaint_and_year_typos(session) -> None:
    from sqlalchemy import select, func
    from app.models.complaint import Complaint

    print(f"\n{'=' * 70}")
    print("DATABASE-WIDE CHECKS")
    print("=" * 70)

    all_numbers = session.scalars(
        select(Complaint.complaint_number).where(Complaint.deleted_at.is_(None))
    ).all()
    print(f"Total complaints in database: {len(all_numbers)}")

    # Sort numerically by the leading integer, not lexicographically
    def _leading_int(s):
        m = re.match(r"^(\d+)", s or "")
        return int(m.group(1)) if m else float("inf")

    sorted_numbers = sorted(all_numbers, key=_leading_int)
    print(f"Lowest complaint number present: {sorted_numbers[0] if sorted_numbers else 'N/A'}")
    print(f"Highest complaint number present: {sorted_numbers[-1] if sorted_numbers else 'N/A'}")

    for weird in ("85-2027", "86-2028", "85-2026", "86-2026"):
        exists = weird in all_numbers
        print(f"  '{weird}' exists in database: {exists}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--complaints", nargs="+", default=["103-2026", "104-2026", "105-2026"])
    args = parser.parse_args()

    from app.database.session import create_session_factory

    session = create_session_factory()()
    try:
        for cn in args.complaints:
            investigate_complaint(session, cn)
        check_lowest_complaint_and_year_typos(session)
        print(f"\n{'=' * 70}")
        print("No changes were made -- this script is read-only.")
        print("=" * 70)
    finally:
        session.close()


if __name__ == "__main__":
    main()
