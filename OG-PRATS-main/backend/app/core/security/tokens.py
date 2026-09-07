"""JWT access/refresh token issuance and verification.

Access tokens are short-lived and carry the user's id and role code so most
requests never need a database round trip to authorize. Refresh tokens are
opaque, long-lived, and tracked in the `refresh_tokens` table so logout and
revocation are real (a bare stateless JWT can't be "logged out").
"""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets
import uuid
from typing import Any, Literal

import jwt

from app.core.config import get_settings

TokenType = Literal["access", "refresh"]


class TokenError(Exception):
    """Raised for any invalid, expired, or malformed token."""


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(*, user_id: uuid.UUID, username: str, role_code: str) -> str:
    settings = get_settings()
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role_code,
        "type": "access",
        "iat": now,
        "exp": now + dt.timedelta(minutes=settings.jwt_access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Access token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("Access token is invalid.") from exc
    if payload.get("type") != "access":
        raise TokenError("Not an access token.")
    return payload


def generate_refresh_token_value() -> str:
    """A high-entropy opaque string — never a JWT. Only its hash is stored."""

    return secrets.token_urlsafe(64)


def refresh_token_expiry() -> dt.datetime:
    settings = get_settings()
    return dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=settings.jwt_refresh_token_expire_days)


# --------------------------------------------------------------------- #
# Report Intelligence "Open File" — a narrowly-scoped, short-lived token
#
# A plain browser link (new-tab navigation) cannot carry an Authorization
# header, so the normal bearer-token flow can't serve a PDF that way. This
# token is scoped to exactly one report_id, expires in minutes, and has its
# own "type" claim — it cannot be used to call any other endpoint, and a
# token issued for one report cannot be reused to view a different one.
# --------------------------------------------------------------------- #

FILE_VIEW_TOKEN_EXPIRE_MINUTES = 5


def create_file_view_token(*, user_id: uuid.UUID, report_id: uuid.UUID) -> str:
    settings = get_settings()
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": str(user_id),
        "report_id": str(report_id),
        "type": "file_view",
        "iat": now,
        "exp": now + dt.timedelta(minutes=FILE_VIEW_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_file_view_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("File view link has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("File view link is invalid.") from exc
    if payload.get("type") != "file_view":
        raise TokenError("Not a file view token.")
    return payload
