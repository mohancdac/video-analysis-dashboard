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
# Adult/18+ or otherwise explicit content that was added to a complaint by
# mistake. A TERMINAL outcome, like Not Available: the Work Item is
# resolved and deliberately excluded from the investigation workflow, so
# it never counts as outstanding work and is never sent to an external
# service. It is NOT a kind of "completed" -- no report is expected, and
# none is ever produced.
TARGET_RESTRICTED = "restricted"

WEBSITE_STATUS_REACHABLE = "available"
WEBSITE_STATUS_NOT_AVAILABLE = "not_available"
WEBSITE_STATUS_OTHER = "other"
# The analyst's own conclusion that drives TARGET_RESTRICTED. Restricted
# lives in the EXISTING architecture -- Website Status is the analyst's
# input, `status` is derived from it -- rather than in a new field, so
# every existing code path that reads a Work Item's status sees it
# without being taught about a parallel concept.
WEBSITE_STATUS_RESTRICTED = "restricted"

# Outcomes that mean "resolved, no further work expected". Restricted
# joins Not Available here; exported so nothing has to re-list them.
TERMINAL_TARGET_STATUSES = frozenset({TARGET_NOT_AVAILABLE, TARGET_RESTRICTED})

COMPLAINT_PENDING = "pending"
COMPLAINT_IN_PROGRESS = "in_progress"
COMPLAINT_PARTIALLY_COMPLETED = "partially_completed"
COMPLAINT_COMPLETED = "completed"
COMPLAINT_CLOSED = "closed"

# --- Administrative complaint-level statuses ------------------------- #
# Set EXPLICITLY by an Admin/M-Admin, never derived from Work Items --
# which is the whole point: they describe complaints that have no Work
# Items to derive from, or that nobody intends to process.
#
#   NOT AVAILABLE      the complaint's expected resource/link exists but
#                      cannot be reached. UNCHANGED: still produced by
#                      marking the Work Items Not Available, and still
#                      derived. Listed here only for contrast.
#   NOT APPLICABLE     there is no applicable link/target to investigate
#                      at all -- nothing to analyse, so no Work Item.
#   SKIPPED            a real complaint, deliberately not processed.
COMPLAINT_NOT_AVAILABLE = "not_available"
COMPLAINT_NOT_APPLICABLE = "not_applicable"
COMPLAINT_SKIPPED = "skipped"

#: Everything an Admin/M-Admin may set explicitly. All of them live in
#: complaints.manual_status_override, never in `status` -- so "a person
#: decided this" has exactly one home and `status` stays purely derived.
MANUAL_OVERRIDE_STATUSES = frozenset({
    COMPLAINT_COMPLETED, COMPLAINT_NOT_AVAILABLE,
    COMPLAINT_NOT_APPLICABLE, COMPLAINT_SKIPPED,
})

#: Overrides that take a complaint out of the "effective" (actionable)
#: population. Completed and Not Available are legitimate outcomes of
#: real work and stay counted; these two mean there was no work to do.
NON_EFFECTIVE_OVERRIDES = frozenset({COMPLAINT_NOT_APPLICABLE, COMPLAINT_SKIPPED})

#: Kept for callers written against the old name.
ADMINISTRATIVE_COMPLAINT_STATUSES = NON_EFFECTIVE_OVERRIDES


def display_status(complaint) -> str:
    """The status a complaint SHOWS, everywhere.

    An explicit Admin decision wins over the derived value; otherwise the
    derived value stands. One function, used by the Dashboard, the
    Complaints list, its filters and Complaint Details, so no two pages
    can answer differently for the same complaint.

    The derived status is never overwritten, so clearing the override
    returns the complaint to whatever its Work Items actually say.
    """

    return complaint.manual_status_override or complaint.status

COMPLAINT_STATUS_LABELS = {
    COMPLAINT_PENDING: "Pending",
    COMPLAINT_IN_PROGRESS: "In Progress",
    COMPLAINT_PARTIALLY_COMPLETED: "Partially Completed",
    COMPLAINT_COMPLETED: "Completed",
    COMPLAINT_CLOSED: "Closed",
    COMPLAINT_NOT_AVAILABLE: "Not Available",
    COMPLAINT_NOT_APPLICABLE: "Not Applicable",
    COMPLAINT_SKIPPED: "Complaint Skipped",
}


def derive_target_status(
    *, website_status: str | None, has_report_link: bool, has_linked_report: bool = False
) -> str:
    """Derive one target's Work Item Status from Website Status + whether
    there's a report — either the analyst's own submitted report link, OR
    an Admin's manually-linked existing Report Intelligence report. Both
    count equally as "this target has a report." Exact rules:

      Website Status = Reachable, no report at all   -> Pending
      Website Status = Reachable, a report exists      -> Completed
      Website Status = Restricted                       -> Restricted (always wins, even
                                                           over an existing report -- see below)
      Website Status = Not Available                   -> Not Available (no report needed, always wins)
      Website Status = Other (+ mandatory Reason)       -> Completed (no report needed)
      Website Status not yet set                        -> Pending, unless a report
                                                           already exists (legacy data,
                                                           or an Admin linked one) -> Completed
    """

    has_report = has_report_link or has_linked_report

    # Checked FIRST, and deliberately ignores `has_report`: a Work Item an
    # analyst has marked explicit must not be dragged back to Completed by
    # a report an earlier processing step already produced. The report
    # itself is kept (nothing here deletes it) -- it simply stops deciding
    # this Work Item's status.
    if website_status == WEBSITE_STATUS_RESTRICTED:
        return TARGET_RESTRICTED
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
    # Restricted counts with Not Available: both are resolved outcomes
    # that need no report, so neither leaves a complaint looking pending.
    not_available = sum(1 for s in target_statuses if s in TERMINAL_TARGET_STATUSES)
    pending = total - completed - not_available

    if pending == 0:
        return COMPLAINT_COMPLETED
    if completed == 0 and not_available == 0:
        return COMPLAINT_PENDING
    if completed > 0 and not_available == 0:
        return COMPLAINT_IN_PROGRESS
    return COMPLAINT_PARTIALLY_COMPLETED
