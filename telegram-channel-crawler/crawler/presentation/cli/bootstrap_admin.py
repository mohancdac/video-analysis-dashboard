"""Create the very first admin account.

Chicken and egg: creating an analyst needs ANALYST_MANAGE, which only an admin has, and
at install time no admin exists. This script is the way in, and it deliberately refuses to
run once `registry.analysts` has any rows in it — so it cannot be used later to mint a
second admin behind the audit log's back. After this, accounts are created through the
Analysts admin page by a signed-in admin.

    python -m crawler.presentation.cli.bootstrap_admin --username vedant

Prints a generated temporary password once, with `must_change_password` set, so the
plaintext is never stored anywhere and is retired on first sign-in. Pass --password to
choose your own (it is validated against the same strength rules).

Also creates the `registry` schema if it is not there yet, which makes this the natural
first command to run on a new deployment.
"""

import argparse
import getpass
import sys

from crawler.adapters.persistence.postgres.connection import registry_connection
from crawler.adapters.persistence.postgres.registry import schema
from crawler.adapters.persistence.postgres.registry.analyst_repository import AnalystRepository
from crawler.adapters.persistence.postgres.registry.audit_log import AuditLog
from crawler.domain.entities.analyst import Role
from crawler.domain.policy import credentials as creds


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Create the first admin account and the registry schema.")
    parser.add_argument("--username", required=True, help="Login name for the admin.")
    parser.add_argument("--display-name", default=None, help="Name shown in the UI.")
    parser.add_argument("--email", default=None)
    parser.add_argument("--password", default=None,
                        help="Set a password instead of generating one. Prompts if given "
                             "as an empty string, to keep it out of your shell history.")
    parser.add_argument("--schema-only", action="store_true",
                        help="Create the registry schema and exit; make no account.")
    args = parser.parse_args(argv)

    with registry_connection() as conn:
        conn.autocommit = True
        schema.ensure_schema(conn)
        print("registry schema ready (created if it did not exist).")
        if args.schema_only:
            return 0

        analysts = AnalystRepository(conn)
        existing = analysts.count()
        if existing:
            print(f"\nRefusing to run: registry.analysts already has {existing} row(s).",
                  file=sys.stderr)
            print("This command only bootstraps an empty registry. Create further "
                  "accounts as a signed-in admin so the action is attributable.",
                  file=sys.stderr)
            return 1

        password, generated = _resolve_password(args.password)
        problems = creds.validate_password(password)
        if problems:
            print("\nPassword rejected: " + " ".join(problems), file=sys.stderr)
            return 1

        analyst_id = analysts.create(
            args.username,
            creds.hash_password(password),
            Role.ADMIN,
            display_name=args.display_name or args.username,
            email=args.email,
            created_by="bootstrap_admin",
            must_change_password=True,
        )
        AuditLog(conn).record(None, "analyst_create", outcome="ok",
                              detail={"username": args.username, "role": "admin",
                                      "via": "bootstrap_admin"})

    print(f"\nAdmin created: {args.username} (analyst_id={analyst_id})")
    if generated:
        print(f"Temporary password: {password}")
        print("Shown once and not stored anywhere. It must be changed on first sign-in.")
    else:
        print("Password set. It must still be changed on first sign-in.")
    return 0


def _resolve_password(supplied):
    """Return (password, was_generated). An empty --password prompts instead."""
    if supplied is None:
        return creds.generate_temporary_password(), True
    if supplied == "":
        return getpass.getpass("Password for the new admin: "), False
    return supplied, False


if __name__ == "__main__":
    sys.exit(main())
