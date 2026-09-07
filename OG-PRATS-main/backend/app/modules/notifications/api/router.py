"""HTTP adapter for the notification system.

Every route scopes to the current authenticated user's own
recipient_user_id -- a user can only ever read or modify their own
notifications, enforced in notification_service itself (not just here),
so there is no way to bypass this by manipulating an ID/URL.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends

from app.database.session import get_database_session
from app.modules.auth.dependencies import CurrentUser, get_current_user
from app.modules.complaints.envelope import success
from app.modules.notifications import notification_service
from sqlalchemy.orm import Session

router = APIRouter(tags=["Notifications"])


@router.get("/notifications")
def list_notifications(
    limit: int = 30, unread_only: bool = True, session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    notifications = notification_service.list_notifications_for_user(session, UUID(current_user.id), limit=limit, unread_only=unread_only)
    unread_count = notification_service.unread_count_for_user(session, UUID(current_user.id))
    return success({"notifications": notifications, "unread_count": unread_count})


@router.get("/notifications/unread-count")
def get_unread_count(
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    return success({"unread_count": notification_service.unread_count_for_user(session, UUID(current_user.id))})


@router.post("/notifications/{notification_id}/read")
def mark_read(
    notification_id: UUID, session: Session = Depends(get_database_session),
    current_user: CurrentUser = Depends(get_current_user),
):
    found = notification_service.mark_notification_read(session, UUID(current_user.id), notification_id)
    session.commit()
    return success({"marked_read": found})


@router.post("/notifications/mark-all-read")
def mark_all_read(
    session: Session = Depends(get_database_session), current_user: CurrentUser = Depends(get_current_user),
):
    count = notification_service.mark_all_notifications_read(session, UUID(current_user.id))
    session.commit()
    return success({"marked_read_count": count})
