"""What a complaint may contain, and what state each channel it names is in.

The vocabulary and the rule, stated as plain functions over plain values. The adapter gathers
the facts -- has it parsed, is there a channel row, is a task open, did the crawl settle it --
and this decides what to call the result. Same split `frontier.py` uses everywhere.
"""

# --- what a complaint may hold ------------------------------------------------------------
#: Channels accepted in one request.
#:
#: A complaint naming five hundred channels would consume days of the resolve budget, which is
#: the only thing capping the whole crawl (~110/hour across every account). Fifty is a filing
#: somebody wrote; five hundred is a conversation to have before it is queued.
MAX_CHANNELS_PER_REQUEST = 50

#: Free text from the filing officer, kept beside the complaint.
MAX_NOTE = 1000


def is_complaint_number(value):
    """Whether `value` is a complaint number: a positive integer and nothing else.

    Their tool assigns these, 1..N. We do not invent a format and do not validate one we made
    up -- a rule we wrote would reject their real numbers the first time they changed anything.
    The only thing asserted is what the column can store.

    Nothing here mints one. The number always arrives from the complaint-tracking tool, which
    owns the sequence; this side only ever records the number it was handed.
    """
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


# --- the states ---------------------------------------------------------------------------
#: Refused at intake: `parse_target` could not read it. Nothing was queued. Terminal.
REJECTED = "rejected"
#: Accepted and waiting for a worker to pick up the resolve.
QUEUED = "queued"
#: A worker holds the resolve now.
RESOLVING = "resolving"
#: It resolved to a channel; the history has not been read yet.
CRAWLING = "crawling"
#: A crawl of it has completed. A report can be issued.
READY = "ready"
#: It resolved to a user or a bot. Terminal.
NOT_A_CHANNEL = "not_a_channel"
#: Private, and no account here can read it -- or the invite needs an admin's approval.
#: Terminal until somebody joins; a crawler account cannot borrow a membership.
UNREACHABLE = "unreachable"
#: The resolve was attempted and did not succeed. Retryable -- see `should_requeue`.
FAILED = "failed"

STATES = (REJECTED, QUEUED, RESOLVING, CRAWLING, READY, NOT_A_CHANNEL, UNREACHABLE, FAILED)

#: States nothing will move on its own. `FAILED` is deliberately NOT here: a flood wait or a
#: dropped connection is worth another attempt, and treating it as final would make a
#: recoverable failure permanent -- the same reading `seeds.SETTLED` takes.
TERMINAL = (REJECTED, NOT_A_CHANNEL, UNREACHABLE)


def state_for(*, parsed, channel=None, open_task=None, settled=None):
    """One target's state.

    `parsed`      False when intake could not read the target at all.
    `channel`     the channels row as a dict, or None if it has not resolved yet.
    `open_task`   {"task_type": ..., "status": ...} for its in-flight task, or None.
    `settled`     the crawl's own conclusion for an identifier it will not try again --
                  `"dead"`, `"bot"`, `"user"`, `"needs_approval"` and so on, or None.

    **`ready` is "a crawl completed", not "has messages".** A restricted channel returns an
    empty history and is still a real finding: the report's "Still up?" row says it was taken
    down, which is often exactly what the complaint asked. Gating on message count would leave
    a banned channel reading as never-ready for ever, and a complaint about a channel that has
    since been removed is the most ordinary complaint there is.
    """
    if not parsed:
        return REJECTED

    if channel:
        if channel.get("last_crawled"):
            return READY
        return CRAWLING

    if settled:
        return _settled_state(settled)

    if open_task:
        return RESOLVING if open_task.get("status") == "CLAIMED" else QUEUED

    # Accepted, nothing running, nothing settled. Either a worker has not reached it yet or
    # its task has already failed out; the caller passes `settled="failed"` for the second.
    return QUEUED


#: What `resolved_non_channels.kind` means for a complaint. The crawl writes these; they are
#: its vocabulary, not ours, so they are mapped rather than renamed.
#:
#: Two of them are NOT terminal and must not read as though they were. `invite_join_queued`
#: means a JOIN task is waiting, and `invite_member` means the account is already inside and a
#: fetch has been queued -- both are work in progress that happens to be recorded in the
#: skip-list, because the list's job is to stop the identifier being resolved again rather than
#: to say the target is finished with.
_SETTLED = {
    "bot": NOT_A_CHANNEL,
    "user": NOT_A_CHANNEL,
    "dead": NOT_A_CHANNEL,
    "other": NOT_A_CHANNEL,
    "invite_skipped": UNREACHABLE,
    "invite_join_queued": QUEUED,
    "invite_member": CRAWLING,
    "failed": FAILED,
}


def _settled_state(settled):
    """The state for a conclusion the crawl recorded against an identifier.

    An unrecognised value reads as `NOT_A_CHANNEL` rather than raising: the crawl may add a
    kind, and a complaint status endpoint that fell over on an unfamiliar string would be
    worse than one that reports the target as unworkable. The mapping above is what should be
    extended when that happens.
    """
    return _SETTLED.get(str(settled).lower(), NOT_A_CHANNEL)


#: The two reasons the crawl writes `invite_skipped`, which are not the same thing at all.
#:
#: One is that the channel approves join requests by hand, so an unattended crawler cannot get
#: in. The other is that the NAME GATE judged the channel off-niche.
#:
#: **The second is wrong for a complaint and the caller has to know.** A complaint is a person
#: naming a channel, which `frontier.SETTLED_REASONS` already treats as stronger than any
#: conclusion the crawl reached on its own -- the launch panel overrules the skip-list without
#: asking. A complaint target dropped because a local model did not like its title would be a
#: filing quietly ignored. See `unreachable_needs_review`.
INVITE_SKIPPED = "invite_skipped"


def unreachable_needs_review(state, settled):
    """Whether an `unreachable` target was set aside by the crawl's own judgement.

    True for a skipped invite, which is either a channel needing manual approval or one the
    name gate rejected. Both deserve a person's eye on a complaint; neither should sit in a
    status response looking like a settled fact about the world.
    """
    return state == UNREACHABLE and str(settled).lower() == INVITE_SKIPPED


def should_requeue(state):
    """Whether re-filing a complaint should queue this target again.

    **Only a failure.** A target already `queued`, `resolving`, `crawling` or `ready` is
    working or worked, and re-queueing it would spend a resolve confirming what is already
    known -- against the budget that caps the entire crawl. A terminal one would be spent
    finding out the same thing twice.

    A `failed` one is the case this exists for: the queue retries a few times and then gives
    up, and after that nothing anywhere tries again. Left alone the complaint stays incomplete
    for ever, and the only sign is one row reading `failed`. Their tool re-files a complaint to
    add channels as a matter of course, so this costs them nothing.
    """
    return state == FAILED


def report_available(state):
    """Whether a report may be issued for a target in this state.

    A report for a channel nobody has read has every section empty, which is indistinguishable
    from a channel investigated and found clean -- and these documents get handed on.
    """
    return state == READY


# --- pushing a result back -----------------------------------------------------------------
#: What we tell their callback. Their model is binary; ours has eight states, and the mapping
#: is here rather than in the sender so it can be tested with plain calls.
COMPLETED = "completed"
FAILED_OUT = "failed"

#: A state we say nothing about. The target is still moving and their job stays open.
_IN_FLIGHT = (QUEUED, RESOLVING, CRAWLING)


def deliverable(state):
    """What to tell the complaint-tracking tool about a target in this state, or None.

    None means "not yet", not "never": a queued or crawling target is work in progress and
    their job stays open. Every other state is an answer, including the unhappy ones -- a
    complaint that resolved to a bot is finished with, and leaving their job open for ever
    would be worse than telling them it failed.

    **`ready` is the only `completed`.** `report_available` says the same thing for the report
    route, and the two must agree: telling them a target is done while refusing them the
    document would be a result they cannot read.
    """
    if state in _IN_FLIGHT:
        return None
    return COMPLETED if state == READY else FAILED_OUT


#: The prefix their UI puts on a shortened work-item id: `WI-18813e08`. It is the first block
#: of a UUID and is NOT what their API resolves on.
UI_TARGET_PREFIX = "WI-"


def id_problem(job_id, target_id):
    """Why this pair cannot be pushed back to their callback, or None if it can.

    Their callback resolves a job on `(service, job_id, target_id)`, both minted by their
    dispatcher. We never invent either -- an id we made up addresses nothing -- so a target
    filed without them is recorded and crawled exactly as any other and simply cannot be
    pushed. The filing response says which, per target, because silently accepting a target we
    can never report on is the failure this exists to avoid.

    The shortened form is refused for the same reason: `WI-18813e08` is what their UI shows a
    person, and a callback carrying it would be rejected at the far end long after the filing
    looked accepted.
    """
    if not (job_id or "").strip() and not (target_id or "").strip():
        return "no job_id or target_id was filed, so no result can be pushed back"
    if not (job_id or "").strip():
        return "no job_id was filed"
    if not (target_id or "").strip():
        return "no target_id was filed"
    if target_id.strip().upper().startswith(UI_TARGET_PREFIX):
        return (f"target_id {target_id!r} is the shortened form their console displays; "
                f"the callback resolves on the full work-item id")
    return None
