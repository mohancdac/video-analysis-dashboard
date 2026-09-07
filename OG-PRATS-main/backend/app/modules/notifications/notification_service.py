"""Centralized notification creation/query service.

The ONE place notifications are created -- every successful assignment
or report-submission code path calls create_notification() here rather
than constructing a Notification row itself. This is what makes it safe
to reason about "no duplicate notifications": there is exactly one
function that writes a row.

Notifications are only ever created AFTER the underlying business
operation has already succeeded (the caller is responsible for calling
this after its own commit/flush of the real change, never before).
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.notification import Notification

NOTIFICATION_WORK_ITEM_ASSIGNED = "WORK_ITEM_ASSIGNED"
NOTIFICATION_REPORT_SUBMITTED = "REPORT_SUBMITTED"
NOTIFICATION_PRIORITY_CHANGED = "PRIORITY_CHANGED"
NOTIFICATION_COMPLAINT_CREATED = "COMPLAINT_CREATED"


def create_notification(
    session: Session,
    *,
    recipient_user_id: UUID,
    notification_type: str,
    title: str,
    message: str,
    complaint_id: UUID | None = None,
    work_item_id: UUID | None = None,
    report_id: UUID | None = None,
) -> Notification:
    notification = Notification(
        recipient_user_id=recipient_user_id,
        notification_type=notification_type,
        title=title,
        message=message,
        complaint_id=complaint_id,
        work_item_id=work_item_id,
        report_id=report_id,
    )
    session.add(notification)
    session.flush()
    return notification


def list_notifications_for_user(session: Session, user_id: UUID, *, limit: int = 30, unread_only: bool = False) -> list[dict]:
    """Most recent first. Deliberately does not join to complaint/work
    item details here -- the caller (API layer) resolves display fields
    from complaint_id/work_item_id using the existing complaint-detail
    services, so this stays a thin, fast query."""

    stmt = select(Notification).where(Notification.recipient_user_id == user_id)
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = session.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit)).all()

    return [
        {
            "id": str(n.id),
            "notification_type": n.notification_type,
            "title": n.title,
            "message": n.message,
            "complaint_id": str(n.complaint_id) if n.complaint_id else None,
            "work_item_id": str(n.work_item_id) if n.work_item_id else None,
            "report_id": str(n.report_id) if n.report_id else None,
            "created_at": n.created_at.isoformat() if n.created_at else None,
            "read_at": n.read_at.isoformat() if n.read_at else None,
            "is_read": n.read_at is not None,
        }
        for n in rows
    ]


def unread_count_for_user(session: Session, user_id: UUID) -> int:
    return session.scalar(
        select(func.count()).select_from(Notification).where(
            Notification.recipient_user_id == user_id, Notification.read_at.is_(None),
        )
    ) or 0


def mark_notification_read(session: Session, user_id: UUID, notification_id: UUID) -> bool:
    """Only marks the notification read if it genuinely belongs to
    user_id -- security requirement: a user must never be able to read
    or modify another user's notification by guessing/passing an ID."""

    import datetime as dt

    notification = session.scalar(
        select(Notification).where(Notification.id == notification_id, Notification.recipient_user_id == user_id)
    )
    if notification is None:
        return False
    if notification.read_at is None:
        notification.read_at = dt.datetime.now(dt.timezone.utc)
        session.flush()
    return True


def mark_all_notifications_read(session: Session, user_id: UUID) -> int:
    """Only ever touches this user's own notifications."""

    import datetime as dt

    now = dt.datetime.now(dt.timezone.utc)
    unread = session.scalars(
        select(Notification).where(Notification.recipient_user_id == user_id, Notification.read_at.is_(None))
    ).all()
    for n in unread:
        n.read_at = now
    session.flush()
    return len(unread)
