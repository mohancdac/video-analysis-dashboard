"""The Analyst dashboard's "Today's Work" section (assigned today,
completed today, and the combined list of what was touched today) is new
aggregation logic -- proven here against real rows.
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import select, update

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.models.role import Role
from app.models.user import User
from app.modules.complaints.repository import analyst_dashboard_summary


def _make_complaint(session, *, number: str) -> Complaint:
    complaint = Complaint(complaint_number=number)
    session.add(complaint)
    session.flush()
    return complaint


def _make_analyst(session, *, username: str) -> User:
    role = session.scalars(select(Role).where(Role.code == "analyst")).one()
    user = User(username=username, full_name=f"Test {username}", password_hash="x", role_id=role.id, is_active=True)
    session.add(user)
    session.flush()
    return user


def _make_target(session, complaint, analyst, *, status="pending", assigned_at=None, updated_at=None) -> InvestigationTarget:
    target = InvestigationTarget(
        complaint_id=complaint.id, platform="website", target_name=f"test-{uuid.uuid4()}",
        status=status, assigned_to_user_id=analyst.id, assigned_at=assigned_at,
    )
    session.add(target)
    session.flush()
    if updated_at is not None:
        session.execute(update(InvestigationTarget).where(InvestigationTarget.id == target.id).values(updated_at=updated_at))
        session.flush()
        session.refresh(target)
    return target


def test_todays_work_counts_only_targets_touched_today(db_session) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    yesterday = now - dt.timedelta(days=1, hours=1)
    analyst = _make_analyst(db_session, username=f"analyst-{uuid.uuid4().hex[:8]}")
    complaint = _make_complaint(db_session, number=f"TEST-{uuid.uuid4()}")

    assigned_today = _make_target(db_session, complaint, analyst, status="pending", assigned_at=now)
    completed_today = _make_target(db_session, complaint, analyst, status="completed", assigned_at=yesterday, updated_at=now)
    old_untouched = _make_target(db_session, complaint, analyst, status="pending", assigned_at=yesterday, updated_at=yesterday)

    result = analyst_dashboard_summary(db_session, analyst.id)
    todays_work = result["todays_work"]

    assert todays_work["assigned_today"] == 1
    assert todays_work["completed_today"] == 1

    item_ids = {item["target_id"] for item in todays_work["items"]}
    assert str(assigned_today.id) in item_ids
    assert str(completed_today.id) in item_ids
    assert str(old_untouched.id) not in item_ids
