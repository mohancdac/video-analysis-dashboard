"""The Platform Work Items drill-down page's summary counts must always
agree with the Dashboard's own platform-wise Work Item figure.

`dashboard_stats.complaint_dashboard_stats` (the Dashboard) and
`dashboard_stats.platform_work_item_stats` (the drill-down page) are two
separately written aggregations over the same `investigation_targets`
rows. Nothing in the type system stops them from drifting apart if either
one is edited later -- this test is the thing that actually catches that,
rather than the equality being assumed because the code "looks" like it
should agree.
"""

from __future__ import annotations

import uuid

from app.models.complaint import Complaint
from app.models.investigation_target import InvestigationTarget
from app.modules.complaints.dashboard_stats import (
    complaint_dashboard_stats,
    platform_work_item_stats,
)


def _make_complaint(session, *, number: str) -> Complaint:
    complaint = Complaint(complaint_number=number)
    session.add(complaint)
    session.flush()
    return complaint


def _make_target(
    session,
    complaint: Complaint,
    *,
    platform: str,
    status: str = "pending",
    classification: str | None = None,
    duplicate_of: InvestigationTarget | None = None,
) -> InvestigationTarget:
    target = InvestigationTarget(
        complaint_id=complaint.id,
        platform=platform,
        target_name=f"test-target-{uuid.uuid4()}",
        status=status,
        investigation_classification=classification,
        duplicate_of_target_id=duplicate_of.id if duplicate_of else None,
    )
    session.add(target)
    session.flush()
    return target


def test_platform_total_matches_dashboard_platform_count(db_session) -> None:
    platform = "telegram"  # arbitrary -- the equality must hold for any of the four

    before = platform_work_item_stats(db_session, platform)
    before_dashboard_total = complaint_dashboard_stats(db_session)["platform_complaints"][platform]
    assert before["total"] == before_dashboard_total, (
        "Pre-existing data already disagrees between the two aggregations -- "
        "fix that before this test can prove anything about newly added rows."
    )

    complaint = _make_complaint(db_session, number=f"TEST-{uuid.uuid4()}")
    original = _make_target(db_session, complaint, platform=platform, status="completed", classification="original")
    _make_target(db_session, complaint, platform=platform, status="completed",
                 classification="duplicate", duplicate_of=original)
    _make_target(db_session, complaint, platform=platform, status="not_available")
    _make_target(db_session, complaint, platform=platform, status="pending")
    _make_target(db_session, complaint, platform=platform, status="pending")
    # A target on a DIFFERENT platform must never leak into telegram's counts.
    _make_target(db_session, complaint, platform="website", status="completed")

    after = platform_work_item_stats(db_session, platform)
    after_dashboard_total = complaint_dashboard_stats(db_session)["platform_complaints"][platform]

    # Exactly the 5 telegram targets just inserted, no more, no less.
    assert after["total"] == before["total"] + 5
    assert after["duplicates"] == before["duplicates"] + 1
    assert after["completed"] == before["completed"] + 1  # the original -- the duplicate is excluded
    assert after["not_available"] == before["not_available"] + 1
    assert after["pending"] == before["pending"] + 2

    # The four buckets shown on the page must exactly partition the Total.
    assert after["completed"] + after["duplicates"] + after["pending"] + after["not_available"] == after["total"]

    # The actual requirement: this page's Total == the Dashboard's own
    # platform-wise Work Item count, after real data changes, not just at
    # a snapshot in time.
    assert after_dashboard_total == before_dashboard_total + 5
    assert after["total"] == after_dashboard_total


def test_stats_hold_for_every_platform(db_session) -> None:
    """Same equality, for all four platforms in one pass -- guards against
    a fix that happens to work for one platform value but not the others
    (e.g. a hardcoded string instead of the actual `platform` parameter)."""

    complaint = _make_complaint(db_session, number=f"TEST-{uuid.uuid4()}")
    for platform in ("website", "telegram", "android", "ios"):
        _make_target(db_session, complaint, platform=platform, status="pending")

    dashboard_totals = complaint_dashboard_stats(db_session)["platform_complaints"]
    for platform in ("website", "telegram", "android", "ios"):
        assert platform_work_item_stats(db_session, platform)["total"] == dashboard_totals[platform]
