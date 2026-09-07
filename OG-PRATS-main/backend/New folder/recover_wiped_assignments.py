"""Recover Work Item assignments cleared by the inline-assignment UI bug.

ROOT CAUSE (now fixed in the frontend): the assignment dropdown only
listed currently-ACTIVE analysts. If the analyst actually assigned to a
Work Item was no longer active, the dropdown would silently default to
"-- Unassigned --" the moment it opened -- even though the button that
opened it still correctly showed their name. Clicking "Confirm" at that
point silently wrote assigned_to_user_id = NULL.

RECOVERY SOURCE: report_links.analyst_name is a separate field, recorded
at report-submission time, that this bug never touched. For any target
that is Completed with a submitted report AND currently unassigned, this
script matches that name against the users table and restores
assigned_to_user_id -- using the analyst who actually did the work as
the source of truth, not a guess.

Only touches: InvestigationTarget.assigned_to_user_id (and, for the
enrollment side-effect only, InvestigationTarget.assigned_at is left
alone deliberately -- we don't know or want to fabricate the ORIGINAL
assignment time). Nothing else is modified. No reports, no statuses, no
other targets.

SAFE BY DEFAULT: dry-run. Pass --apply to actually write.
"""

from __future__ import annotations

import argparse
import sys

sys.path.insert(0, ".")

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import create_session_factory
from app.models.investigation_target import InvestigationTarget
from app.models.report_link import ReportLink
from app.models.user import User


def find_recoverable(session: Session) -> list[tuple[InvestigationTarget, ReportLink, User | None]]:
    """Every currently-unassigned, Completed target that has a submitted
    report with an analyst_name -- these are the ones the bug could have
    wiped and that we can confidently attribute back."""

    rows = session.execute(
        select(InvestigationTarget, ReportLink)
        .join(ReportLink, ReportLink.investigation_target_id == InvestigationTarget.id)
        .where(
            InvestigationTarget.assigned_to_user_id.is_(None),
            InvestigationTarget.status == "completed",
            ReportLink.analyst_name.is_not(None),
            InvestigationTarget.deleted_at.is_(None),
        )
    ).all()

    results = []
    for target, link in rows:
        matched_user = session.scalar(select(User).where(User.username == link.analyst_name, User.is_active.is_(True)))
        if matched_user is None:
            # Try full_name too -- analyst_name has historically been
            # populated from either field depending on submission path.
            matched_user = session.scalar(select(User).where(User.full_name == link.analyst_name, User.is_active.is_(True)))
        results.append((target, link, matched_user))
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Actually write changes. Default is dry-run.")
    args = parser.parse_args()

    session_factory = create_session_factory()
    session = session_factory()

    try:
        candidates = find_recoverable(session)
        print(f"Found {len(candidates)} Completed, currently-unassigned target(s) with a submitted report.\n")

        recoverable = 0
        unmatched = 0
        for target, link, matched_user in candidates:
            if matched_user:
                print(
                    f"  [{'WOULD RESTORE' if not args.apply else 'RESTORING'}] "
                    f"{target.platform} — {target.target_name} (complaint {target.complaint_id}) "
                    f"→ {matched_user.full_name} ({matched_user.username}), "
                    f"from report analyst_name={link.analyst_name!r}"
                )
                recoverable += 1
                if args.apply:
                    target.assigned_to_user_id = matched_user.id
            else:
                print(
                    f"  [UNMATCHED] {target.platform} — {target.target_name}: "
                    f"report analyst_name={link.analyst_name!r} does not match any active user by username or full name. "
                    f"Needs manual review."
                )
                unmatched += 1

        print(f"\nSummary: {recoverable} recoverable via exact match, {unmatched} need manual review.")

        if args.apply:
            session.commit()
            print(f"\nApplied: restored {recoverable} assignment(s).")
        else:
            print("\nDry run only -- no changes written. Re-run with --apply to write these changes.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
