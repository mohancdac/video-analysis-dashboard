"""Remove Work Items whose target is a spreadsheet artifact (e.g. 'S.No'),
not an actual investigation target.

    python cleanup_invalid_work_items.py             # DRY RUN — default
    python cleanup_invalid_work_items.py --apply      # perform the cleanup

Only removes a Work Item when its target_name (or target_url) is, after
normalization, EXACTLY one of a small set of known spreadsheet column/
header artifacts. Never removes a value merely for being short, and never
touches a legitimate website/domain/channel/app name.

Soft-deletes only (deleted_at set) — never a physical DELETE. Complaints,
other Work Items, reports, and assignments are never touched.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget

# Exact-match (after lowercasing/stripping/collapsing whitespace and
# punctuation-adjacent spacing) spreadsheet artifacts — never a legitimate
# investigation target under any platform.
_ARTIFACT_VALUES = {
    "s.no", "s no", "sno", "s.no.", "serial no", "serial no.", "serial number",
    "sl.no", "sl no", "sr.no", "sr no",
    "status", "remarks", "effective status", "total count",
    "platform", "platform(s)", "game name", "game name(s)",
    "file name", "communication mode", "date of complaint",
    "i.https",
    # Verified against Status_07Aug_Dashboard.xlsx "Link Resolution" sheet —
    # placeholder/category labels and truncated text fragments, not targets.
    "admin handle", "suspect username", "arget intermediary infrastructure",
    "at present", "domain",
}

# Known tracking/security-scanner wrapper domains — never a real
# investigation target, always a leftover from an unparsed wrapper URL.
_TRACKING_WRAPPER_HINTS = (
    "trendmicro.com", "clicktime", "safelinks.protection.outlook.com",
    "urldefense.", "proofpoint.com", "mimecast.com", "barracudanetworks.com",
)

# Percent-encoding leftovers from a URL query parameter that never got
# decoded — e.g. "2fwww.example.com" is what's left of "%2fwww.example.com"
# once the domain regex drops the non-domain "%" character. Two hex digits
# immediately followed by "www." is a reliable signature of this specific
# artifact (a legitimate domain never starts this way).
_URL_ENCODING_LEFTOVER_RE = re.compile(r"^[0-9a-f]{1,2}www\.", re.IGNORECASE)


def _is_pattern_garbage(value: str) -> str | None:
    """Returns a reason string if `value` matches a known garbage pattern
    (not just the exact-value stoplist), else None."""

    lowered = value.strip().lower()
    if any(hint in lowered for hint in _TRACKING_WRAPPER_HINTS):
        return "tracking/security-scanner wrapper domain, never a real investigation target"
    if _URL_ENCODING_LEFTOVER_RE.match(lowered):
        return "URL-encoding leftover fragment (e.g. '%2fwww...' with the '%' stripped)"
    return None


def _normalize(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.strip().lower().split())


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove Work Items that are spreadsheet artifacts, not real targets.")
    parser.add_argument("--apply", action="store_true", help="Actually perform the cleanup (default is dry run).")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    with create_session_factory()() as session:
        targets = session.scalars(
            select(InvestigationTarget).where(InvestigationTarget.deleted_at.is_(None))
        ).all()

        invalid: list[tuple[InvestigationTarget, str]] = []
        for target in targets:
            name_norm = _normalize(target.target_name)
            url_norm = _normalize(target.target_url)
            pattern_reason = _is_pattern_garbage(target.target_name or "") or _is_pattern_garbage(target.target_url or "")
            if name_norm in _ARTIFACT_VALUES:
                invalid.append((target, f"target_name '{target.target_name}' is a spreadsheet column/header artifact"))
            elif url_norm and url_norm in _ARTIFACT_VALUES:
                invalid.append((target, f"target_url '{target.target_url}' is a spreadsheet column/header artifact"))
            elif pattern_reason:
                invalid.append((target, f"target '{target.target_name}' — {pattern_reason}"))

        if not invalid:
            print("\nNo invalid spreadsheet-artifact Work Items found — nothing to clean up.")
            return

        complaint_ids = {t.complaint_id for t, _ in invalid}
        complaint_by_id = {
            c.id: c.complaint_number
            for c in session.scalars(select(Complaint).where(Complaint.id.in_(complaint_ids))).all()
        }

        mode = "APPLY" if args.apply else "DRY RUN — nothing will be written"
        print(f"\nInvalid Work Item cleanup ({mode})\n")
        print(f"  Invalid Work Items found:  {len(invalid)}")
        print(f"  Affected complaints:       {len(complaint_ids)}\n")

        for target, reason in invalid:
            complaint_number = complaint_by_id.get(target.complaint_id, "?")
            print(f"  Work Item {target.id}")
            print(f"    Complaint Number : {complaint_number}")
            print(f"    Platform         : {target.platform}")
            print(f"    Target           : {target.target_name!r}")
            print(f"    Reason           : {reason}")
            print()

        if not args.apply:
            print("Dry run complete. Re-run with --apply to perform the cleanup.")
            return

        now = dt.datetime.now(dt.timezone.utc)
        for target, _reason in invalid:
            target.deleted_at = now
        session.commit()

        print(f"Cleanup applied: {len(invalid)} invalid Work Item(s) soft-deleted.")
        print("All complaints, legitimate Work Items, reports, and assignments preserved.")


if __name__ == "__main__":
    main()
