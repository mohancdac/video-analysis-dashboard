"""Automatic status derivation for investigation targets and complaints.

Nothing in this module accepts a status value from a client. Target status
is derived from Website Status (the analyst's own conclusion) and whether a
report link exists. Complaint status is derived from the mix of its
targets' statuses. Both are recomputed and persisted by the repository
layer immediately after any write that could change them.
"""

from __future__ import annotations

TARGET_PENDING = "pending"
TARGET_COMPLETED = "completed"
TARGET_NOT_AVAILABLE = "not_available"

WEBSITE_STATUS_REACHABLE = "available"
WEBSITE_STATUS_NOT_AVAILABLE = "not_available"
WEBSITE_STATUS_OTHER = "other"

COMPLAINT_PENDING = "pending"
COMPLAINT_IN_PROGRESS = "in_progress"
COMPLAINT_PARTIALLY_COMPLETED = "partially_completed"
COMPLAINT_COMPLETED = "completed"
COMPLAINT_CLOSED = "closed"


def derive_target_status(
    *, website_status: str | None, has_report_link: bool, has_linked_report: bool = False
) -> str:
    """Derive one target's Work Item Status from Website Status + whether
    there's a report — either the analyst's own submitted report link, OR
    an Admin's manually-linked existing Report Intelligence report. Both
    count equally as "this target has a report." Exact rules:

      Website Status = Reachable, no report at all   -> Pending
      Website Status = Reachable, a report exists      -> Completed
      Website Status = Not Available                   -> Not Available (no report needed, always wins)
      Website Status = Other (+ mandatory Reason)       -> Completed (no report needed)
      Website Status not yet set                        -> Pending, unless a report
                                                           already exists (legacy data,
                                                           or an Admin linked one) -> Completed
    """

    has_report = has_report_link or has_linked_report

    if website_status == WEBSITE_STATUS_NOT_AVAILABLE:
        return TARGET_NOT_AVAILABLE
    if website_status == WEBSITE_STATUS_OTHER:
        return TARGET_COMPLETED
    if website_status == WEBSITE_STATUS_REACHABLE:
        return TARGET_COMPLETED if has_report else TARGET_PENDING
    # Not yet set by the analyst — fall back to report presence alone (keeps
    # any legacy/imported data sane without forcing a Website Status choice
    # before it's meaningful).
    return TARGET_COMPLETED if has_report else TARGET_PENDING


def compute_complaint_status(target_statuses: list[str]) -> str:
    """Derive a complaint's status from the statuses of all its (active) targets.

    NOTE: as of the operational-workflow update, this is no longer called
    automatically anywhere — complaint status is now set directly by an
    Admin (see ``ComplaintUpdate.status``) and is independent of work-item
    statuses. Kept here for reference / possible future reuse.

    The source rules, as specified, are:
      1. No completed targets                                -> Pending
      2. Some completed                                      -> In Progress
      3. Some completed and some pending                     -> Partially Completed
      4. All targets either Completed or Not Available        -> Completed

    Rules 2 and 3 overlap as literally written, so this implementation applies
    them in the following precedence order, which preserves every rule's
    intent without contradiction:

      - No targets at all                                     -> Pending
      - No pending targets remain (rule 4)                     -> Completed
      - Nothing resolved yet (no completed, no not-available)  -> Pending (rule 1)
      - Completed + pending only, no not-available present     -> In Progress (rule 2)
      - Completed/not-available mixed with still-pending items -> Partially Completed (rule 3)
    """

    total = len(target_statuses)
    if total == 0:
        return COMPLAINT_PENDING

    completed = sum(1 for s in target_statuses if s == TARGET_COMPLETED)
    not_available = sum(1 for s in target_statuses if s == TARGET_NOT_AVAILABLE)
    pending = total - completed - not_available

    if pending == 0:
        return COMPLAINT_COMPLETED
    if completed == 0 and not_available == 0:
        return COMPLAINT_PENDING
    if completed > 0 and not_available == 0:
        return COMPLAINT_IN_PROGRESS
    return COMPLAINT_PARTIALLY_COMPLETED
