"""Divide the labelling cohort between the analysts who will judge it.

Everyone judges the same `CORE_SIZE` channels at the head of the queue -- that is what the
agreement statistic is computed from -- and the remainder is dealt out randomly, one channel
per person, so nobody judges the same channel twice by accident.

    .venv/bin/python scripts/assign_labelling.py --list
    .venv/bin/python scripts/assign_labelling.py --all-analysts
    .venv/bin/python scripts/assign_labelling.py --who Ajay,danush12,trisha12 --commit

Dry by default. Re-running is safe: assignments are replaced, and no verdict is touched -- a
labeller dropped from the plan keeps every judgement they already made.
"""

import argparse
import sys

sys.path.insert(0, ".")

from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.adapters.persistence.postgres.connection import registry_connection
from crawler.adapters.persistence.postgres.registry.audit_log import AuditLog
from crawler.adapters.persistence.postgres.research.label_study_repository import LabelStudyRepository
from crawler.application import channel_labelling_use_case as channel_labelling
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy import labelling


def roster():
    """Active analysts, as (analyst_id, username, role). The pool the work can be dealt to."""
    with registry_connection() as conn:
        cur = conn.cursor()
        cur.execute("""SELECT analyst_id, username, role FROM registry.analysts
                       WHERE COALESCE(is_active, TRUE) ORDER BY username""")
        return cur.fetchall()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--who", help="comma-separated usernames")
    ap.add_argument("--all-analysts", action="store_true",
                    help="everyone active with the analyst role (admins run the study)")
    ap.add_argument("--core", type=int, default=labelling.CORE_SIZE)
    ap.add_argument("--replicas", type=int, default=labelling.REPLICAS)
    ap.add_argument("--as", dest="actor", default="vedant", help="the admin doing this")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args()

    people = roster()
    if args.list:
        print("  active analysts:")
        for _id, username, role in people:
            print(f"    {username:<22} {role}")
        return

    if args.who:
        chosen = [w.strip() for w in args.who.split(",") if w.strip()]
        known = {u for _i, u, _r in people}
        unknown = [c for c in chosen if c not in known]
        if unknown:
            # Refused rather than assigned: a typo would deal 150 channels to a name nobody
            # holds, and the work would look assigned while nobody could see it.
            raise SystemExit(f"not active analysts: {', '.join(unknown)}")
    elif args.all_analysts:
        chosen = [u for _i, u, role in people if role == "analyst"]
    else:
        raise SystemExit("give --who or --all-analysts (or --list to see the roster)")

    # The REAL analyst_id, not a placeholder. `audit_log.analyst_id` is a foreign key, so a
    # made-up id makes the insert fail -- and `AuditLog.record` swallows its own failures, so
    # the assignment lands and the record of who made it silently does not.
    actors = {u: i for i, u, _r in people}
    if args.actor not in actors:
        raise SystemExit(f"--as {args.actor} is not an active analyst")
    actor = Analyst(analyst_id=actors[args.actor], username=args.actor, role=Role.ADMIN,
                    display_name=args.actor)
    with run_connection(DEFAULT_RUN) as conn:
        conn.autocommit = False
        study = LabelStudyRepository(conn)
        with registry_connection() as reg:
            reg.autocommit = True
            tally = channel_labelling.assign_cohort(
                actor, study=study, labellers=chosen, core_size=args.core,
                replicas=args.replicas, audit=AuditLog(reg) if args.commit else None)

        print(f"  {len(chosen)} labeller(s), core {args.core}, replicas {args.replicas}")
        for row in tally:
            print(f"    {row['labelled_by']:<22} {row['assigned']:>4} assigned "
                  f"({row['core']} shared) · {row['done']} judged")
        if args.commit:
            conn.commit(); print("  COMMITTED")
        else:
            conn.rollback(); print("  ROLLED BACK (dry run) -- pass --commit")


if __name__ == "__main__":
    main()
