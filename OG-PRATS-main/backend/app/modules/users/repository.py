"""Data access for user administration (Admin only)."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security.passwords import hash_password
from app.models.role import Role
from app.models.user import User
from app.modules.auth.repository import get_role_by_code, revoke_all_user_refresh_tokens
from app.modules.users.schemas import UserCreate


def _serialize(user: User, role: Role | None) -> dict:
    return {
        "id": str(user.id),
        "username": user.username,
        "full_name": user.full_name or user.username,
        "email": user.email,
        "role": role.code if role else None,
        "is_active": user.is_active,
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }


def list_users(session: Session, *, role: str | None = None, is_active: bool | None = None) -> list[dict]:
    stmt = select(User).where(User.deleted_at.is_(None)).order_by(User.full_name.asc())
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)

    users = list(session.scalars(stmt).all())
    roles_by_id = {r.id: r for r in session.scalars(select(Role)).all()}

    results = []
    for user in users:
        role_row = roles_by_id.get(user.role_id)
        if role and (role_row is None or role_row.code != role):
            continue
        results.append(_serialize(user, role_row))
    return results


def create_user(session: Session, payload: UserCreate) -> dict:
    duplicate_filter = User.username.ilike(payload.username)
    if payload.email:
        duplicate_filter = duplicate_filter | User.email.ilike(payload.email)
    duplicate = session.scalar(select(User).where(User.deleted_at.is_(None), duplicate_filter))
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="A user with this username or email already exists.")

    role = get_role_by_code(session, payload.role)
    if role is None:
        raise HTTPException(status_code=422, detail=f"Unknown role '{payload.role}'.")

    user = User(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role_id=role.id,
        is_active=True,
    )
    session.add(user)
    session.commit()
    return _serialize(user, role)


def disable_user(session: Session, user_id: UUID) -> dict:
    user = session.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.is_active = False
    session.flush()
    revoke_all_user_refresh_tokens(session, user.id)  # a disabled account's sessions die immediately
    role = session.get(Role, user.role_id)
    return _serialize(user, role)


def reset_password(session: Session, user_id: UUID, *, new_password: str) -> dict:
    user = session.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.password_hash = hash_password(new_password)
    session.flush()
    revoke_all_user_refresh_tokens(session, user.id)  # force re-login with the new password everywhere
    session.commit()
    role = session.get(Role, user.role_id)
    return _serialize(user, role)
