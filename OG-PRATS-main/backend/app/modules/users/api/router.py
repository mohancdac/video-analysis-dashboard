"""HTTP adapter for user administration. Every route requires the Admin role."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_database_session
from app.modules.auth.dependencies import require_admin
from app.modules.complaints.envelope import success
from app.modules.users import repository
from app.modules.users.schemas import PasswordReset, UserCreate

router = APIRouter(tags=["Users"], dependencies=[Depends(require_admin)])


@router.get("/users")
def list_users(
    role: str | None = Query(default=None, pattern="^(admin|analyst)$"),
    is_active: bool | None = Query(default=None),
    session: Session = Depends(get_database_session),
):
    return success(repository.list_users(session, role=role, is_active=is_active))


@router.post("/users", status_code=201)
def create_user(payload: UserCreate, session: Session = Depends(get_database_session)):
    data = repository.create_user(session, payload)
    return success(data, message="User created.", status_code=201)


@router.post("/users/{user_id}/disable")
def disable_user(user_id: UUID, session: Session = Depends(get_database_session)):
    data = repository.disable_user(session, user_id)
    return success(data, message="User disabled.")


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: UUID, payload: PasswordReset, session: Session = Depends(get_database_session)):
    data = repository.reset_password(session, user_id, new_password=payload.new_password)
    return success(data, message="Password reset. All existing sessions for this user were revoked.")
