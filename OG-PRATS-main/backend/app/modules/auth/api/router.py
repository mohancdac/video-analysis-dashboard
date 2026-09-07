"""HTTP adapter for authentication: Login, Logout, Current User, Refresh."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_database_session
from app.modules.auth import service
from app.modules.auth.dependencies import CurrentUser, get_current_user
from app.modules.auth.schemas import LoginRequest, LogoutRequest, RefreshRequest
from app.modules.complaints.envelope import success

router = APIRouter(tags=["Auth"])


@router.post("/auth/login")
def login(payload: LoginRequest, session: Session = Depends(get_database_session)):
    data = service.login(session, username_or_email=payload.username_or_email, password=payload.password)
    return success(data, message="Signed in.")


@router.post("/auth/refresh")
def refresh(payload: RefreshRequest, session: Session = Depends(get_database_session)):
    data = service.refresh(session, raw_refresh_token=payload.refresh_token)
    return success(data, message="Token refreshed.")


@router.post("/auth/logout")
def logout(
    payload: LogoutRequest,
    session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    service.logout(session, raw_refresh_token=payload.refresh_token)
    return success(None, message="Signed out.")


@router.get("/auth/me")
def me(session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user)):
    from app.modules.auth.repository import get_user_by_id
    from uuid import UUID

    user = get_user_by_id(session, UUID(current_user.id))
    return success(service.current_user_payload(session, user))
