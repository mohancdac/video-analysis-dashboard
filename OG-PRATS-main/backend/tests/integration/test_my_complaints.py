"""The Analyst dashboard's "My Complaints" view groups the SAME targets
`analyst_dashboard_summary` already fetches by complaint -- this proves
the grouping and per-complaint counts are correct against real rows,
rather than assumed from reading the aggregation code.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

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


def _make_target(session, complaint, analyst, *, status="pending", classification=None) -> InvestigationTarget:
    target = InvestigationTarget(
        complaint_id=complaint.id, platform="website", target_name=f"test-{uuid.uuid4()}",
        status=status, assigned_to_user_id=analyst.id, investigation_classification=classification,
    )
    session.add(target)
    session.flush()
    return target


def test_my_complaints_groups_targets_by_complaint_with_correct_counts(db_session) -> None:
    analyst = _make_analyst(db_session, username=f"analyst-{uuid.uuid4().hex[:8]}")
    complaint_a = _make_complaint(db_session, number=f"TEST-{uuid.uuid4()}")
    complaint_b = _make_complaint(db_session, number=f"TEST-{uuid.uuid4()}")

    original = _make_target(db_session, complaint_a, analyst, status="completed", classification="original")
    _make_target(db_session, complaint_a, analyst, status="completed", classification="duplicate")
    _make_target(db_session, complaint_a, analyst, status="pending")
    _make_target(db_session, complaint_b, analyst, status="not_available")

    result = analyst_dashboard_summary(db_session, analyst.id)
    by_id = {c["complaint_id"]: c for c in result["my_complaints"]}

    complaint_a_summary = by_id[str(complaint_a.id)]
    assert complaint_a_summary["complaint_number"] == complaint_a.complaint_number
    assert complaint_a_summary["total_work_items"] == 3
    assert complaint_a_summary["completed"] == 1  # the original -- the duplicate is excluded
    assert complaint_a_summary["pending"] == 1
    assert complaint_a_summary["duplicate"] == 1

    complaint_b_summary = by_id[str(complaint_b.id)]
    assert complaint_b_summary["total_work_items"] == 1
    assert complaint_b_summary["not_available"] == 1

    # Complaint A still has pending work -- it must surface before
    # Complaint B, which has none.
    ids_in_order = [c["complaint_id"] for c in result["my_complaints"]]
    assert ids_in_order.index(str(complaint_a.id)) < ids_in_order.index(str(complaint_b.id))

    del original  # only referenced for clarity above
