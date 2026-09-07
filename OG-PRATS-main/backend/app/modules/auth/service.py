"""Auth service: login, refresh, logout.

Login updates `users.last_login_at` and issues one access token (JWT) plus
one refresh token (opaque, tracked in `refresh_tokens` so it can actually be
revoked on logout/password-reset/disable — a bare JWT can't be "logged out").
"""

from __future__ import annotations

import datetime as dt

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.security.passwords import verify_password
from app.core.security.tokens import (
    TokenError,
    create_access_token,
    decode_access_token,
    generate_refresh_token_value,
    refresh_token_expiry,
)
from app.models.user import User
from app.modules.auth import repository


def _serialize_user(session: Session, user: User) -> dict:
    role = repository.get_role(session, user.role_id)
    return {
        "id": str(user.id),
        "username": user.username,
        "full_name": user.full_name or user.username,
        "email": user.email,
        "role": role.code if role else None,
        "role_name": role.name if role else None,
        "is_active": user.is_active,
    }


def _issue_tokens(session: Session, user: User, role_code: str) -> dict:
    access_token = create_access_token(user_id=user.id, username=user.username, role_code=role_code)
    refresh_token = generate_refresh_token_value()
    repository.store_refresh_token(
        session, user_id=user.id, raw_token=refresh_token, expires_at=refresh_token_expiry()
    )
    return {"access_token": access_token, "refresh_token": refresh_token, "token_type": "bearer"}


def login(session: Session, *, username_or_email: str, password: str) -> dict:
    user = repository.get_user_by_username_or_email(session, username_or_email)
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username/email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been disabled.")

    role = repository.get_role(session, user.role_id)
    if role is None:
        raise HTTPException(status_code=500, detail="User has no valid role assigned.")

    user.last_login_at = dt.datetime.now(dt.timezone.utc)
    session.flush()

    tokens = _issue_tokens(session, user, role.code)
    session.commit()
    return {**tokens, "user": _serialize_user(session, user)}


def refresh(session: Session, *, raw_refresh_token: str) -> dict:
    token = repository.get_active_refresh_token(session, raw_refresh_token)
    if token is None:
        raise HTTPException(status_code=401, detail="Refresh token is invalid or has expired.")

    user = repository.get_user_by_id(session, token.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=403, detail="This account is no longer active.")

    role = repository.get_role(session, user.role_id)
    if role is None:
        raise HTTPException(status_code=500, detail="User has no valid role assigned.")

    # Rotate: the old refresh token is single-use.
    repository.revoke_refresh_token(session, token)
    tokens = _issue_tokens(session, user, role.code)
    session.commit()
    return {**tokens, "user": _serialize_user(session, user)}


def logout(session: Session, *, raw_refresh_token: str) -> None:
    token = repository.get_active_refresh_token(session, raw_refresh_token)
    if token is not None:
        repository.revoke_refresh_token(session, token)


def current_user_payload(session: Session, user: User) -> dict:
    return _serialize_user(session, user)
