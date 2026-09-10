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

    **A ban is read from the channel, not inferred from `last_crawled`.** That column means
    *messages were read* and is deliberately not written when a restricted channel serves an
    empty history -- so testing it alone reintroduces the very failure the paragraph above
    rules out, one level down. Seen live on complaint 212: two channels Telegram had already
    taken down sat in `crawling` for ever, with the case file beside them saying `banned`.
    """
    if not parsed:
        return REJECTED

    if channel:
        if channel.get("last_crawled") or _is_taken_down(channel):
            return READY
        return CRAWLING

    if settled:
        return _settled_state(settled)

    if open_task:
        return RESOLVING if open_task.get("status") == "CLAIMED" else QUEUED

    # Accepted, nothing running, nothing settled. Either a worker has not reached it yet or
    # its task has already failed out; the caller passes `settled="failed"` for the second.
    return QUEUED


def _is_taken_down(channel):
    """Whether Telegram has removed this channel, from the facts the crawl recorded.

    Either source is enough and they arrive by different routes: `restricted` is what the
    entity carried when it was resolved, `status_state` is what a deliberate liveness check
    concluded. A channel can have one without the other -- a ban found at resolve time stamps
    the first, a `RECHECK_STATUS` task the second.

    Being taken down does not mean nothing more can be learned: another account outside the
    blocked region may still read it. It does mean the crawl has an answer worth reporting,
    which is what `ready` claims.
    """
    return bool(channel.get("restricted")) or channel.get("status_state") == "banned"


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
    """Whether re-filing a complaint should work this target again.

    **Two states, for two different reasons.**

    `failed` is the queue giving up: it retries a few times and then stops, and after that
    nothing anywhere tries again. Left alone the complaint stays incomplete for ever with one
    row reading `failed`.

    `rejected` is *our parser* having refused the text. That verdict is only as good as the
    parser was on the day, and the parser changes: a percent-encoded invite link
    (`t.me/%2B<hash>`) was refused as unreadable until it was taught to decode one. Re-reading
    a rejected target costs a string operation and no API budget, and if it still does not
    parse the row simply stays as it is.

    Everything else is working or worked, and re-queueing it would spend a resolve confirming
    what is already known -- against the budget that caps the entire crawl.
    """
    return state in (FAILED, REJECTED)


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


#: Their callback matches a result on the complaint number and the channel URL we were given,
#: in normalised form -- `t.me/x`, `telegram.me/x` and `@x` all resolve to the same target. So
#: the identity of a result is something we already hold for every target, and nothing has to
#: be minted or echoed exactly.
#:
#: `job_id` is theirs and is sent when a filing carried one. It identifies the dispatch attempt
#: rather than the target, so it is passed through and never invented: an id we made up would
#: address nothing at their end, and a missing one costs nothing because it is not what the
#: result is matched on.

#: How long to wait before each retry of a delivery, in minutes, indexed by attempts already
#: made. Widening on purpose: their service being down for a minute and their service being
#: down for an afternoon are the same event seen at two scales, and a fixed one-minute retry
#: turns the second into thousands of pointless requests against a box that is already ill.
DELIVERY_BACKOFF_MINUTES = (1, 5, 15, 60, 240)

#: After this many attempts the delivery is a dead letter: `next_attempt_at` NULL, the last
#: error kept, and nothing will try again on its own. It is deliberately not silent -- the
#: console shows it and an analyst can send it again.
#:
#: One more than the number of waits, because n attempts need n-1 waits between them: six
#: attempts spread over about five and a half hours, and the last one happens rather than
#: being scheduled and abandoned.
MAX_DELIVERY_ATTEMPTS = len(DELIVERY_BACKOFF_MINUTES) + 1


def retry_delay_minutes(attempts):
    """How long to wait after `attempts` failed attempts, or None once we give up.

    Counting attempts and not retries, because that is what the row holds: after the first
    failure `attempts` is 1 and the first wait applies.
    """
    if attempts < 1:
        attempts = 1
    if attempts >= MAX_DELIVERY_ATTEMPTS:
        return None
    return DELIVERY_BACKOFF_MINUTES[attempts - 1]


def worth_retrying(status):
    """Whether an answer of `status` is worth sending again. `None` means nothing answered.

    **A 4xx other than 429 is not retried.** Their validator will refuse the same body
    identically for ever, so five more attempts only delay the moment somebody looks at it --
    and leave the dead letter reading like a network problem rather than a body they reject.

    A timeout, a refused connection and a 5xx all are: those are their service having a bad
    minute, which is the case retrying exists for.
    """
    if status is None:
        return True
    if status == 429:
        return True
    return not 400 <= status < 500


#: What a delivery row looks like to a person, which is not the same question as whether one
#: is owed. Four answers, and the distinction that matters is the last two: a delivery that
#: will be tried again on its own needs nobody, and one that will not needs somebody.
NOT_SENT = "not_sent"
DELIVERED = "delivered"
RETRYING = "retrying"
DEAD = "dead"


def delivery_state(row):
    """How a delivery is going. `row` is the outbox row, or None if nothing was ever sent.

    **A dead letter is a result that exists here and nowhere else.** With polling, a delivery
    that never happened is invisible and harmless because they ask again; with push it is the
    one failure mode that loses evidence, so it is named separately rather than folded into
    "not delivered" -- the console shows it and a person can send it again.
    """
    if row is None:
        return NOT_SENT
    if row.get("delivered_at"):
        return DELIVERED
    return RETRYING if row.get("next_attempt_at") else DEAD
