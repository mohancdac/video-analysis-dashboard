"""Why a task is not moving.

Two questions, both of which a queue row answers with "waiting" or "running" and neither of
which those words actually answer: `reason_for` explains a PENDING row nothing will claim, and
`orphaned_claim` explains a CLAIMED row with no process behind it. They are separate functions
because they are separate readings, and a single one would have to be told the status twice.

"Queued" is technically true and completely unhelpful. The gap this closes is the one an
analyst actually hit: a resolve pinned to an account sitting at its hourly cap.
`claim_next_task` computes `allow_resolve = used < cap` and drops every RESOLVE_ENTITY from the
query when it is false, and a pinned task cannot be taken by anyone else -- so the row sat
PENDING with no assignment, no error and no reason, and nothing anywhere could explain it.

**A pin cannot fall back.** That is the point of pinning and also the hazard, and it is the
reason this module exists rather than a status column: the queue is behaving exactly as
designed, so the explanation has to be derived from the roster rather than read off the row.

Pure and stdlib-only. The caller reads each account's caps -- they come from
`account_manager.get_rate_limit` and `config.INVITE_CHECKS_PER_HOUR`, neither of which the
domain may import -- and passes a roster whose rows already carry `resolve_cap` and
`invite_cap`. `frontier.py` is the model: the adapter runs the query, the policy decides.
"""

from dataclasses import dataclass

#: Machine-readable causes, so a caller can branch without matching on prose.
NOT_IN_ROSTER = "pinned_account_missing"
NO_READ_ACCESS = "pinned_account_cannot_read"
NO_READER = "no_account_can_read"
RESOLVE_BUDGET = "resolve_budget_spent"
INVITE_BUDGET = "invite_budget_spent"
PINNED = "pinned"
ORPHANED = "claim_has_no_worker"

#: Slack between a claim's age and the uptime of the worker supposedly holding it, before the
#: two are called incompatible. Both are sampled at slightly different moments, and a claim
#: made in the first instants of a worker's life must not read as predating it.
UPTIME_MARGIN_SECONDS = 90

#: Task types `claim_next_task` will only hand to an account holding READABLE or MEMBER. A
#: RESOLVE_ENTITY needs no access at all -- asking Telegram who a handle belongs to is what
#: produces the access -- and a JOIN_CHANNEL needs JOIN_REQUIRED, which is the remedy for the
#: very state this reports, so neither belongs here.
_NEEDS_READ_ACCESS = frozenset({"FETCH_HISTORY"})


def needs_read_access(task):
    """Whether nothing can claim this task until some account can read its channel.

    A RECHECK_STATUS is in or out depending on how it will run: against a bare channel id it is
    an InputPeerChannel lookup needing this account's own `access_hash`, and against a username
    it is a resolve, which any account may make. `claim_next_task` splits it exactly there, so
    this does too -- a copy that split it anywhere else would explain a task the queue is not
    actually blocking.
    """
    kind = task.get("task_type")
    if kind in _NEEDS_READ_ACCESS:
        return True
    return kind == "RECHECK_STATUS" and not task.get("target_identifier")


@dataclass(frozen=True)
class Wait:
    """Why this task is waiting. `reason` is None when it is simply queued behind other work."""

    reason: str = None
    message: str = ""

    def __bool__(self):
        return bool(self.reason)


def invite_cap(configured, resolve_cap):
    """An account's invite ceiling, computed the way the worker computes it.

    `min(INVITE_CHECKS_PER_HOUR, resolve_cap)` -- the sub-budget can never exceed its parent,
    because above it the cap never binds and reads as protection that is not there.
    """
    return min(configured, resolve_cap) if resolve_cap else configured


def has_invite_room(account):
    """Whether this account may still make a `CheckChatInvite` this hour."""
    cap = account.get("invite_cap")
    return not cap or (account.get("invites_used") or 0) < cap


def has_resolve_room(account):
    cap = account.get("resolve_cap")
    return not cap or (account.get("resolves_used") or 0) < cap


def reason_for(task, roster, *, readers=None, is_invite=False, join_candidates=()):
    """A `Wait` for one queue row.

    `readers` is the set of account ids holding read access to the task's channel, or None when
    that was not looked up. `is_invite` says whether a RESOLVE_ENTITY is an invite check -- read
    from the recorded kind rather than guessed from the string, because a 16-character invite
    hash is sixteen alphanumerics beginning with a letter, which is also exactly what an
    ordinary username looks like. `join_candidates` are accounts holding JOIN_REQUIRED on the
    channel, which name the remedy when the answer is that nobody can read it.
    """
    if (task.get("status") or "").upper() != "PENDING":
        return Wait()

    params = task.get("params") or {}
    pinned = params.get("account_id")
    eligible = [a for a in roster
                if pinned is None or str(a.get("account_id")) == str(pinned)]
    if pinned is not None and not eligible:
        return Wait(NOT_IN_ROSTER,
                    f"It is pinned to account {pinned}, which is not in the roster, so nothing "
                    f"can claim it.")

    notes = []
    if readers is not None and not readers and needs_read_access(task):
        # Stronger than the pinned case below and checked before it: "move it to an account
        # that can read this" is unactionable advice when there is no such account, and that
        # is precisely the state an analyst hits on a private channel nobody has joined.
        # Naming the remedy is the whole value -- an account holding JOIN_REQUIRED has been
        # offered the channel and is one join away, and saying only "nothing can read it" left
        # somebody staring at an empty control with no idea which of a join or a re-launch
        # applied, or who could do it.
        joiners = ", ".join(str(a.get("name") or a.get("account_id"))
                            for a in join_candidates)
        notes.append(
            (f"no crawler can read this channel yet, so nothing can claim it -- which is why "
             f"there is no crawler to choose. **{joiners}** has been offered the channel and "
             f"has not joined: queue the join from the Control Center and this becomes "
             f"claimable. Re-launching the t.me/+invite works too -- importing an invite is "
             f"what grants an account access"
             if joiners else
             "no crawler can read this channel yet, so nothing can claim it -- which is why "
             "there is no crawler to choose. Re-launch it by its @handle or t.me/+invite so "
             "an account gets admitted first; a fetch cannot grant its own access"))
        return _finish(NO_READER, notes, params, pinned)

    if needs_read_access(task) and pinned is not None:
        if readers is not None and str(pinned) not in {str(r) for r in readers}:
            # The stall that took a real request out of the queue entirely. `claim_next_task`
            # only offers these to an account holding READABLE or MEMBER, because an
            # access_hash is issued per account -- and the pin stops the account that *does*
            # hold it from taking the job. Nothing claims it, ever, and the row says PENDING.
            #
            # Gated on `needs_read_access` rather than on FETCH_HISTORY alone, which is what
            # it used to say. A differential caught the gap: a RECHECK_STATUS with no
            # target_identifier runs off the account's own access_hash and stalls exactly the
            # same way, and this reported it as merely pinned. The two branches read the same
            # rule now, so a task cannot be unclaimable by one of them and fine by the other.
            notes.append(
                f"it is pinned to **{params.get('account_label') or pinned}**, which has no "
                f"read access to this channel. Access is issued per account, so no worker can "
                f"take this until it is re-run on an account that has it")
            return Wait(NO_READ_ACCESS, " Waiting because " + "; and ".join(notes) + ".")

    if task.get("task_type") == "RESOLVE_ENTITY":
        free = [a for a in eligible if has_resolve_room(a)]
        if not free:
            spent = ", ".join(f"{a.get('name') or a['account_id']} "
                              f"{a.get('resolves_used')}/{a.get('resolve_cap')}"
                              for a in eligible)
            notes.append(
                f"every account that may take it has spent its hourly resolve budget "
                f"({spent}). The cap is a rolling hour, so a slot frees as earlier resolves "
                f"age out — this is the anti-ban budget doing its job, not a fault.")
            return _finish(RESOLVE_BUDGET, notes, params, pinned)
        if is_invite:
            # The stricter half, and the one that actually stalls things. `claim_next_task`
            # needs BOTH `allow_resolve` and `allow_invite`, and INVITE_CHECKS_PER_HOUR is 5
            # against a 50/hour resolve cap -- so an account reported as 5/50 above looks
            # completely free and still cannot take this. Reported only when the resolve budget
            # itself is not already the answer, so the message names one cause, not two.
            blocked = [a for a in free if not has_invite_room(a)]
            if len(blocked) == len(free):
                spent = ", ".join(f"{a.get('name') or a['account_id']} "
                                  f"{a.get('invites_used') or 0}/{a.get('invite_cap')}"
                                  for a in free)
                notes.append(
                    f"this is a **private invite**, which needs the stricter invite-check "
                    f"budget on top of the resolve budget, and that is spent ({spent}). "
                    f"`CheckChatInvite` is the most ban-prone call the crawler makes, so it is "
                    f"paced separately — an account can look free on resolves and still be at "
                    f"its invite limit. It is a rolling hour, so a slot frees on its own")
                return _finish(INVITE_BUDGET, notes, params, pinned)
    return _finish(None, notes, params, pinned)


def account_blockers(account, *, needs_resolve=False, can_read=None):
    """Why this crawler account cannot take a job right now, as short phrases.

    Empty means it can. Every account is offered whether or not this is empty and the ones that
    cannot are labelled, because hiding a flooded or logged-out account turns "why is this
    greyed out" into "why is this one missing", which has no answer on the page.

    **A spent resolve budget is a blocker only when the job has to resolve.** A fetch of a
    channel already in the dataset spends none, and reporting a cost that is not being paid as
    a reason not to pick an account is noise that trains people to ignore the real ones.

    `can_read` is the set of account ids holding read access to the target channel, or None
    when the target is not a known channel -- in which case a resolve is coming and no account
    should be marked as unable, since asking Telegram who a handle belongs to needs no access.
    """
    blockers = []
    if not account.get("is_active"):
        blockers.append("inactive")
    if account.get("in_flood"):
        blockers.append("in a flood wait")
    if account.get("authorized") is False:
        blockers.append("not logged in")
    cap = account.get("resolve_cap") or 0
    used = account.get("resolves_used") or 0
    if cap and used >= cap and needs_resolve:
        blockers.append(f"resolves {used}/{cap} — budget spent this hour")
    # The hardest blocker of the lot, and the one that stopped a real request: an `access_hash`
    # is issued per account, so an account with no `channel_access` row cannot address this
    # channel even to try. `claim_next_task` never offers it the task, and a pinned task cannot
    # fall back to the account that can.
    if can_read is not None and account.get("account_id") not in can_read:
        blockers.append("no read access to this channel")
    return blockers


def orphaned_claim(task, *, worker_uptime, now, age_seconds):
    """Whether a CLAIMED row has nothing behind it.

    **The test is whether the claim predates the process supposedly holding it**, not whether
    the account has *a* worker. That distinction is the whole thing: after the workers are
    restarted every account has a live worker again, so "is a worker up for this account" says
    yes -- while the claim it is being asked about was made by a process that no longer exists.
    Seen exactly that way: five workers up for 610 seconds, holding claims 4.7 hours old, all
    reported as running.

    A claim older than the uptime of the only worker that could be running it cannot be that
    worker's. This is decisive on its own, so staleness is not also required: a worker sitting
    in a flood wait reports nothing for hours and is perfectly healthy, and conflating the two
    was how the first version of this got it wrong in the other direction.

    `worker_uptime` is seconds for the claiming account's session, or None when no worker is up
    at all -- which is orphaned by definition. `age_seconds` is the caller's clock function,
    since the domain reads no timestamp convention of its own.
    """
    if (task.get("status") or "").upper() != "CLAIMED":
        return Wait()
    started = task.get("started_at")
    reason = None
    if started is None:
        reason = "the row is CLAIMED with no claim time, which is already inconsistent"
    elif worker_uptime is None:
        reason = "no crawler process is running for the account holding it"
    else:
        age = age_seconds(started, now)
        if age is not None and age > worker_uptime + UPTIME_MARGIN_SECONDS:
            reason = ("the claim is older than the crawler process now holding the account, "
                      "so the worker that took it is gone")
    if reason is None:
        return Wait()
    # Not "running", and the distinction costs something real: `open_fetch_task` will not queue
    # a replacement while a row is open, so a claim with nothing behind it blocks its channel
    # until the six-hour lease expires.
    return Wait(ORPHANED,
                f" This is not running: {reason}. Restarting the workers does not adopt an "
                f"existing claim. It blocks any replacement fetch for this channel until the "
                f"six-hour lease expires -- return it to the queue and a live crawler will "
                f"pick it up.")


def _finish(reason, notes, params, pinned):
    """Append the pin note, which qualifies every other cause rather than replacing one."""
    if pinned is not None:
        notes.append(f"it is pinned to **{params.get('account_label') or pinned}**, so no "
                     f"other crawler may take it")
        reason = reason or PINNED
    if not notes:
        return Wait()
    return Wait(reason, " Waiting because " + "; and ".join(notes) + ".")
