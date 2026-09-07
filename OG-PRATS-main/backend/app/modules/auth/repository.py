"""Data access for authentication."""

from __future__ import annotations

import datetime as dt
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security.tokens import hash_refresh_token
from app.models.refresh_token import RefreshToken
from app.models.role import Role
from app.models.user import User


def get_user_by_username_or_email(session: Session, username_or_email: str) -> User | None:
    value = username_or_email.strip().lower()
    return session.scalar(
        select(User).where(
            User.deleted_at.is_(None),
            (User.username.ilike(value)) | (User.email.ilike(value)),
        )
    )


def get_user_by_id(session: Session, user_id: UUID) -> User | None:
    user = session.get(User, user_id)
    if user is None or user.deleted_at is not None:
        return None
    return user


def get_role(session: Session, role_id: UUID) -> Role | None:
    return session.get(Role, role_id)


def get_role_by_code(session: Session, code: str) -> Role | None:
    return session.scalar(select(Role).where(Role.code == code, Role.deleted_at.is_(None)))


def store_refresh_token(session: Session, *, user_id: UUID, raw_token: str, expires_at: dt.datetime) -> None:
    session.add(RefreshToken(user_id=user_id, token_hash=hash_refresh_token(raw_token), expires_at=expires_at))
    session.commit()


def get_active_refresh_token(session: Session, raw_token: str) -> RefreshToken | None:
    token_hash = hash_refresh_token(raw_token)
    token = session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if token is None:
        return None
    now = dt.datetime.now(dt.timezone.utc)
    expires_at = token.expires_at
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=dt.timezone.utc)
    if token.revoked_at is not None or (expires_at is not None and expires_at < now):
        return None
    return token


def revoke_refresh_token(session: Session, token: RefreshToken) -> None:
    token.revoked_at = dt.datetime.now(dt.timezone.utc)
    session.commit()


def revoke_all_user_refresh_tokens(session: Session, user_id: UUID) -> None:
    """Used by Reset Password / Disable User so old sessions can't outlive the change."""

    now = dt.datetime.now(dt.timezone.utc)
    for token in session.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    ).all():
        token.revoked_at = now
    session.commit()
