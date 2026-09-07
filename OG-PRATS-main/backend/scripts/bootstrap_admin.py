"""Bootstrap the first Admin account.

Run once, after `alembic upgrade head`, to create a login-capable Admin —
there is no seed migration with a baked-in password (that would mean a real
credential checked into version control).

Usage:
    python -m scripts.bootstrap_admin
"""

from __future__ import annotations

import getpass
import sys

from sqlalchemy import select

from app.core.security.passwords import hash_password
from app.database.session import create_session_factory
from app.models.role import Role
from app.models.user import User


def main() -> None:
    username = input("Admin username: ").strip()
    email = input("Admin email: ").strip()
    full_name = input("Admin full name: ").strip()
    password = getpass.getpass("Admin password (min 8 chars, not echoed): ")
    confirm = getpass.getpass("Confirm password: ")

    if not all([username, email, full_name, password]):
        print("All fields are required.", file=sys.stderr)
        raise SystemExit(1)
    if password != confirm:
        print("Passwords did not match.", file=sys.stderr)
        raise SystemExit(1)
    if len(password) < 8:
        print("Password must be at least 8 characters.", file=sys.stderr)
        raise SystemExit(1)

    session = create_session_factory()()
    try:
        role = session.scalar(select(Role).where(Role.code == "admin", Role.deleted_at.is_(None)))
        if role is None:
            print("No 'admin' role found — run `alembic upgrade head` first.", file=sys.stderr)
            raise SystemExit(1)

        existing = session.scalar(
            select(User).where(
                User.deleted_at.is_(None), (User.username.ilike(username)) | (User.email.ilike(email))
            )
        )
        if existing is not None:
            print("A user with this username or email already exists.", file=sys.stderr)
            raise SystemExit(1)

        user = User(
            username=username, email=email, full_name=full_name,
            password_hash=hash_password(password), role_id=role.id, is_active=True,
        )
        session.add(user)
        session.commit()
        print(f"Admin account '{username}' created.")
    finally:
        session.close()


if __name__ == "__main__":
    main()
