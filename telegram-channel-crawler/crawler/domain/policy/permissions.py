"""Who may do what.

The whole rule set is the `_GRANTS` table below, as a pure function of role and action —
no database, no Streamlit session, no request context. That is the point: these rules
can be read in one place and tested exhaustively in milliseconds.

**Where the check goes.** Hiding an admin page from an analyst is navigation, not
authorization: the underlying function stays importable and callable, and the next view
written will not know it was supposed to ask. So `require()` is called inside the use
case that performs the operation, where it protects every caller — views, CLI scripts,
and backfills alike. `allowed_actions()` exists so the UI can *also* hide what it should,
as a courtesy on top of the real check.

**Viewing is not restricted.** Every analyst may view every run and every case; only
actions are gated. Investigations overlap by nature, and hiding a colleague's work is how
two people end up crawling the same channel twice.
"""

from enum import Enum

from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.entities.service import ServiceClient


class Action(str, Enum):
    """Every gated operation in the system.

    New actions default to admin-only — see `_GRANTS`. That is deliberate: forgetting to
    grant a capability is a support ticket, forgetting to withhold one is an incident.
    """

    # -- viewing: granted to every authenticated analyst ----------------------------
    VIEW_DASHBOARD = "view_dashboard"
    VIEW_INVESTIGATION = "view_investigation"
    VIEW_ANY_RUN = "view_any_run"
    VIEW_CASE_REGISTRY = "view_case_registry"
    VIEW_ANY_CASE = "view_any_case"

    # -- analyst work --------------------------------------------------------------
    # Gates the Reverse Lookup page and the use case behind it as one capability: the page
    # exists only to run that query, so seeing it and using it are the same thing. Same
    # reasoning as ANALYST_MANAGE below.
    WEBSITE_REVERSE_LOOKUP = "website_reverse_lookup"
    CHANNEL_REFETCH = "channel_refetch"      # queue a deeper re-fetch of one channel
    CHANNEL_RESCORE = "channel_rescore"      # re-run the classifier locally; no API cost
    CRAWL_REQUEST = "crawl_request"          # queue a resolve for a handle not yet seen
    WEBSITE_PROBE = "website_probe"          # send this machine's own HTTP request to a site
    # Managing a row somebody else may be waiting on. Granted to analysts deliberately: the
    # situation these exist for is a task stuck on an account that cannot run it, and requiring
    # an admin to unstick it means the person watching the page cannot fix the thing they are
    # watching. Every call is audited with who did it and what the value was before.
    TASK_REPOINT = "task_repoint"            # move a queued task to a different crawler
    TASK_CANCEL = "task_cancel"              # withdraw a queued task
    TASK_RELEASE = "task_release"            # hand an orphaned claim back to the queue
    TASK_STOP = "task_stop"                  # ask a running fetch to finish early
    CASE_RECORD = "case_record"              # file a report against a channel
    CASE_UPDATE_OWN = "case_update_own"
    REPORT_GENERATE = "report_generate"      # produce the channel PDF handed to a recipient
    CHANNEL_RISK_OVERRIDE = "channel_risk_override"  # overrule the classifier; steers the crawl
    CHANNEL_RECHECK_STATUS = "channel_recheck_status"  # is it still up? one resolve, per press

    # -- operating the crawler: admin ----------------------------------------------
    CASE_UPDATE_ANY = "case_update_any"      # edit a case someone else filed
    SEED_ADD = "seed_add"                    # a seed is a permanent crawl root
    DOMAIN_SUPPRESS = "domain_suppress"      # changes scoring for everyone
    RUN_RECLASSIFY = "run_reclassify"        # rewrites classification for a whole run
    # Rewrites classification for every channel whose image text has been read since it was
    # last scored — a batch write, not scoped to one channel like CHANNEL_RESCORE above.
    OCR_RESCORE = "ocr_rescore"
    RUN_RESET = "run_reset"                  # destructive: empties a run
    QUEUE_CLEAR_PENDING = "queue_clear_pending"
    QUEUE_RETRY_FAILED = "queue_retry_failed"
    WORKER_START = "worker_start"
    WORKER_STOP = "worker_stop"
    TELEGRAM_ACCOUNT_MANAGE = "telegram_account_manage"
    CONFIG_TUNE = "config_tune"              # crawl knobs; process-wide effect
    # Issuing or revoking an OCR desktop's credential. The desktop itself has no Action — it
    # is authenticated by its token and has exactly one capability, and giving a machine a
    # role would put a service credential in the same space as a person's. *Handing out* that
    # credential is a person's decision, and this is it.
    OCR_WORKER_MANAGE = "ocr_worker_manage"
    ANALYST_MANAGE = "analyst_manage"        # create/deactivate logins, reset passwords
    # Issuing or revoking a sister project's API credential. Admin-only, like OCR_WORKER_MANAGE
    # and for the same reason: handing a machine a credential is a person's decision.
    SERVICE_CLIENT_MANAGE = "service_client_manage"
    VIEW_CONTROL_CENTER = "view_control_center"

    # -- complaints filed from outside -----------------------------------------------
    # The complaint-tracking tool files a complaint and later reads it back. Two Actions
    # rather than reusing CRAWL_REQUEST and REPORT_GENERATE, both of which stay withheld
    # from services for reasons that survive this: CRAWL_REQUEST queues open-ended work
    # against the ban-prone budget that caps the whole crawl, and REPORT_GENERATE issues the
    # document handed to a recipient. A complaint is bounded on both counts -- a capped list
    # of channels, every one attributable to a complaint number, and a report that can only
    # be pulled for a channel that complaint actually named.
    COMPLAINT_FILE = "complaint_file"        # record a complaint and queue its channels
    COMPLAINT_READ = "complaint_read"        # read one, and report on the channels it names
    VIEW_COMPLAINTS = "view_complaints"      # the console's work queue
    COMPLAINT_RESEND = "complaint_resend"    # send a dead-lettered result to their tool again
    VIEW_DIAGNOSTICS = "view_diagnostics"    # the machine's own logs: requests, faults, units

    # -- the labelling study ---------------------------------------------------------
    # Reading channels and writing a judgement to `research.channel_labels`, which nothing
    # in the crawl reads. Deliberately NOT CHANNEL_RISK_OVERRIDE: that one writes
    # `manual_classifier_result`, which COALESCEs into `effective_classifier_result` and
    # gates `schedule_new_targets` -- so a thousand study judgements made through it would
    # silently re-steer the live crawl. Two different capabilities because they are two
    # different acts, and only one of them changes what gets crawled.
    CHANNEL_LABEL = "channel_label"          # judge a channel for the study; no crawl effect
    LABEL_COHORT_BUILD = "label_cohort_build"  # draw the sample; admin, and done once


_ANALYST_ACTIONS = frozenset({
    Action.VIEW_DASHBOARD,
    Action.VIEW_INVESTIGATION,
    Action.VIEW_ANY_RUN,
    Action.VIEW_CASE_REGISTRY,
    Action.VIEW_ANY_CASE,
    Action.WEBSITE_REVERSE_LOOKUP,
    Action.CHANNEL_REFETCH,
    Action.CHANNEL_RESCORE,
    Action.CRAWL_REQUEST,
    Action.TASK_REPOINT,
    Action.TASK_CANCEL,
    Action.TASK_RELEASE,
    Action.TASK_STOP,
    Action.CASE_RECORD,
    Action.CASE_UPDATE_OWN,
    # Filing reports is the analyst's job; a report they cannot produce is a report an admin
    # has to produce for them.
    Action.REPORT_GENERATE,
    # Spotting a misclassified channel is the analyst's core judgement, and the people who
    # read the messages are the ones who notice. Granted rather than withheld, but held to a
    # mandatory written reason and audited with the previous value — this steers the crawl,
    # so it has to be attributable.
    Action.CHANNEL_RISK_OVERRIDE,
    # "Is this channel still up?" is the question an analyst asks while writing the report,
    # and the answer goes in it. Granted, but it is a guarded action rather than a free read:
    # it spends one resolve from the shared per-account budget that caps the whole crawl.
    Action.CHANNEL_RECHECK_STATUS,
    # Checking whether a linked site still answers is part of writing the case file. It is a
    # guarded action rather than a read because it reaches OUTWARD: the request leaves this
    # machine and puts its address in the logs of a site the crawl is investigating. A sister
    # project holds VIEW_INVESTIGATION and must not be able to spend that on our behalf.
    Action.WEBSITE_PROBE,
    # Labelling is the analyst's judgement and the study needs more than one person's. It is
    # granted rather than withheld because it writes only to `research`, spends no API budget
    # and cannot move a channel in the crawl. Drawing the cohort stays admin-only: the sample
    # is the study's foundation and re-drawing it mid-way would invalidate every label already
    # made.
    Action.CHANNEL_LABEL,
    # Analysts take their channels from the complaint-tracking tool, so this is the screen
    # their day starts on rather than a reporting sidebar.
    Action.VIEW_COMPLAINTS,
    Action.COMPLAINT_READ,
    # Pressing "send it again" on a dead letter. Analysts, and deliberately NOT the filing
    # tool: their token would be asking us to re-send them something they can already fetch by
    # polling, and the button exists for a delivery that failed at THEIR end -- which is the
    # one moment their own service's word for what happened is worth least.
    Action.COMPLAINT_RESEND,
    # Granted to analysts as well as to the service token, because the complaint-tracking tool
    # is operated by analysts: a filing has a person behind it either way, and the token is
    # them reaching us through their own tool rather than a machine acting on its own account.
    # Withholding it here would have been a rule about which window the same person used.
    Action.COMPLAINT_FILE,
})

#: What a sister project calling the API may do. Reads only, and deliberately narrower than
#: an analyst's.
#:
#: Nothing here writes or steers the crawl.
#:
#: **CHANNEL_RECHECK_STATUS is the one exception to "reads only", granted deliberately.**
#: "Is this channel still up?" is the question a sister project most needs answered, and the
#: answer cannot be read from stored data: `bans.status` returns `unchecked` until somebody
#: looks, so serving the stored value would mean answering a liveness question with silence.
#: It costs one resolve from the shared per-account budget (~110/hour, and the cap on the
#: whole crawl), so it is the one grant here that can take throughput away from the analysts.
#: Pace it at the endpoint; the budget itself gives no per-caller accounting.
#:
#: CHANNEL_REFETCH and CRAWL_REQUEST stay withheld for that same cost without that
#: justification: both queue open-ended work rather than answering one question.
#:
#: REPORT_GENERATE is withheld for a different reason. It is a read, but it produces the
#: document that gets handed to a recipient, and `FORMAT_VERSION` exists because two reports
#: on the same channel must be comparable. Those are issued by a named person.
_SERVICE_ACTIONS = frozenset({
    # The complaint-tracking tool's two. Filing queues a capped list at ANALYST_REQUEST, and
    # reading is scoped to the channels a complaint named -- so this token cannot become a
    # general crawl-request or report-generation credential, which is exactly why the two
    # broad Actions above it stay withheld.
    Action.COMPLAINT_FILE,
    Action.COMPLAINT_READ,
    Action.VIEW_DASHBOARD,
    Action.VIEW_INVESTIGATION,
    Action.VIEW_ANY_RUN,
    Action.VIEW_CASE_REGISTRY,
    Action.VIEW_ANY_CASE,
    Action.WEBSITE_REVERSE_LOOKUP,
    Action.CHANNEL_RECHECK_STATUS,
})

# Listed explicitly rather than as "everything not admin-only", so that adding an Action
# without touching this set leaves it admin-only by default.
_GRANTS = {
    Role.ANALYST: _ANALYST_ACTIONS,
    Role.ADMIN: frozenset(Action),
    Role.SERVICE: _SERVICE_ACTIONS,
}


class NotAuthorized(Exception):
    """Raised by `require()` when an actor may not perform an action.

    Carries the actor and action so the caller can log the refusal without re-deriving
    them, and so a UI can render a specific message instead of a generic failure.
    """

    def __init__(self, actor, action, reason=None):
        self.actor = actor
        self.action = action
        self.reason = reason
        who = getattr(actor, "username", None) or "unauthenticated"
        what = getattr(action, "value", action)
        detail = f" ({reason})" if reason else ""
        super().__init__(f"{who} is not permitted to {what}{detail}")


def can(role, action):
    """Whether `role` may perform `action`.

    Fails closed. An unrecognised, missing or malformed role gets no permissions at all,
    so a corrupted `registry.analysts.role` value can never read as privileged.
    """
    resolved = Role.parse(role)
    if resolved is None:
        return False
    return action in _GRANTS.get(resolved, frozenset())


def allowed_actions(role):
    """Everything `role` may do — for building role-appropriate navigation.

    A convenience for the UI. It is not the enforcement point; `require()` is.
    """
    resolved = Role.parse(role)
    if resolved is None:
        return frozenset()
    return _GRANTS.get(resolved, frozenset())


def require(actor, action):
    """Assert that `actor` may perform `action`, or raise NotAuthorized.

    Call this at the top of the use case, before any work and before any write. An
    unauthenticated (None) actor and a deactivated account are both refused: revoking
    access has to take effect for someone already holding a session.
    """
    if actor is None:
        raise NotAuthorized(None, action, "not signed in")
    if not getattr(actor, "is_active", False):
        raise NotAuthorized(actor, action, "account is deactivated")
    if not can(getattr(actor, "role", None), action):
        raise NotAuthorized(actor, action)


def require_case_edit(actor, case_owner_id):
    """Assert that `actor` may edit a case filed by `case_owner_id`.

    Analysts edit their own reports; editing someone else's needs CASE_UPDATE_ANY. Kept
    here rather than at each call site so the own-versus-any distinction is decided once
    — it is the kind of check that gets written three different ways otherwise.
    """
    if actor is not None and getattr(actor, "analyst_id", None) == case_owner_id:
        require(actor, Action.CASE_UPDATE_OWN)
    else:
        require(actor, Action.CASE_UPDATE_ANY)


__all__ = [
    "Action",
    "ServiceClient",
    "Analyst",
    "NotAuthorized",
    "Role",
    "allowed_actions",
    "can",
    "require",
    "require_case_edit",
]
