"""The Admin operational monitor (Dashboard "Today's Activity", per-analyst
Activity Monitor, and the Pending > 24h warning list) is new aggregation
logic over real rows -- this proves it against an actual database rather
than assuming the SQL/Python is right.
"""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import select, update

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.models.role import Role
from app.models.user import User
from app.modules.complaints.dashboard_stats import operations_monitor_stats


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


def _make_target(session, complaint, *, platform="website", status="pending", assigned_to=None,
                  pending_since=None, assigned_at=None, updated_at=None, classification=None) -> InvestigationTarget:
    target = InvestigationTarget(
        complaint_id=complaint.id, platform=platform, target_name=f"test-{uuid.uuid4()}",
        status=status, assigned_to_user_id=assigned_to.id if assigned_to else None,
        pending_since=pending_since, assigned_at=assigned_at,
        investigation_classification=classification,
    )
    session.add(target)
    session.flush()
    if updated_at is not None:
        # updated_at has an onupdate=func.now() default -- set it directly
        # after the insert so the test can simulate "touched N hours ago".
        session.execute(update(InvestigationTarget).where(InvestigationTarget.id == target.id).values(updated_at=updated_at))
        session.flush()
        session.refresh(target)
    return target


def test_overdue_pending_uses_the_same_24h_threshold_as_the_aging_badge(db_session) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    complaint = _make_complaint(db_session, number=f"TEST-{uuid.uuid4()}")
    analyst = _make_analyst(db_session, username=f"analyst-{uuid.uuid4().hex[:8]}")

    overdue = _make_target(db_session, complaint, status="pending", assigned_to=analyst, pending_since=now - dt.timedelta(hours=30))
    not_yet_overdue = _make_target(db_session, complaint, status="pending", assigned_to=analyst, pending_since=now - dt.timedelta(hours=5))
    completed = _make_target(db_session, complaint, status="completed", pending_since=now - dt.timedelta(hours=100))

    result = operations_monitor_stats(db_session)
    overdue_ids = {row["target_id"] for row in result["overdue_pending"]}

    assert str(overdue.id) in overdue_ids
    assert str(not_yet_overdue.id) not in overdue_ids
    assert str(completed.id) not in overdue_ids  # completed targets never age at all

    overdue_row = next(row for row in result["overdue_pending"] if row["target_id"] == str(overdue.id))
    assert overdue_row["complaint_number"] == complaint.complaint_number
    assert overdue_row["age_hours"] >= 24


def test_analyst_activity_counts_only_that_analysts_own_targets(db_session) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    complaint = _make_complaint(db_session, number=f"TEST-{uuid.uuid4()}")
    analyst_a = _make_analyst(db_session, username=f"analyst-a-{uuid.uuid4().hex[:8]}")
    analyst_b = _make_analyst(db_session, username=f"analyst-b-{uuid.uuid4().hex[:8]}")

    _make_target(db_session, complaint, status="pending", assigned_to=analyst_a, pending_since=now - dt.timedelta(hours=1))
    _make_target(db_session, complaint, status="pending", assigned_to=analyst_a, pending_since=now - dt.timedelta(hours=50))
    _make_target(db_session, complaint, status="pending", assigned_to=analyst_b, pending_since=now - dt.timedelta(hours=1))

    result = operations_monitor_stats(db_session)
    by_user = {row["user_id"]: row for row in result["analyst_activity"]}

    assert by_user[str(analyst_a.id)]["active_work_items"] == 2
    assert by_user[str(analyst_a.id)]["pending"] == 2
    assert by_user[str(analyst_b.id)]["active_work_items"] == 1


def test_todays_activity_counts_reflect_real_timestamps(db_session) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    complaint = _make_complaint(db_session, number=f"TEST-{uuid.uuid4()}")
    analyst = _make_analyst(db_session, username=f"analyst-{uuid.uuid4().hex[:8]}")

    before = operations_monitor_stats(db_session)["todays_activity"]["assigned"]
    _make_target(db_session, complaint, status="pending", assigned_to=analyst, assigned_at=now)
    after = operations_monitor_stats(db_session)["todays_activity"]["assigned"]

    assert after == before + 1
