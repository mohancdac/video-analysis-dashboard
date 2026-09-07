"""Password hashing. Passwords are never stored or logged in plain text."""

from __future__ import annotations

import bcrypt

_BCRYPT_MAX_BYTES = 72  # bcrypt silently truncates beyond this; enforce explicitly instead.


def hash_password(plain_password: str) -> str:
    if not plain_password:
        raise ValueError("Password must not be empty.")
    if len(plain_password.encode("utf-8")) > _BCRYPT_MAX_BYTES:
        raise ValueError("Password is too long (bcrypt supports at most 72 bytes).")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        # Malformed hash in the database — never let that crash the request.
        return False
