"""Launching an investigation against one channel, crawled or not.

The Investigation page could only ever open a case file on a channel the crawl had already
found. An analyst holding a handle from a complaint had to add it as a seed, on another page,
with no depth control and no way to say which account should read it, and then wait for a crawl
pass to reach it — at which point it was fetched at the standing default and nobody was told.
The two halves of one job lived on two pages and neither could see the other.

This is that job, as one request: *read this channel, this deeply, as this account, and show me
where you are.* It queues whichever of resolve, join and fetch are still missing and returns a
`Launch` naming the row to watch.

**No new `Action`.** Two existing ones cover it exactly and are already granted to analysts:
`CHANNEL_REFETCH` for the fetch, which every launch ends in, and `CRAWL_REQUEST` -- "queue a
resolve for a handle not yet seen" -- for the step before it, which is checked only on the path
that actually resolves. Inventing a third would put a capability analysts already hold behind a
name nobody had granted them, and the failure would be an analyst who cannot do their job.

**Naming an account is a scheduling choice, not a new capability.** Every account already
crawls on an analyst's behalf; picking one decides whose hourly budget pays and whose ban
exposure grows. That is worth recording, and it is recorded -- but refusing it would mean an
analyst who knows only account 3 has joined a private channel cannot say so.

The window is validated here and clamped in the domain, so a depth typed into a browser cannot
reach the queue claiming a number the worker will silently not honour. That is the older half
of this file's reason to exist: the queue row is what the audit reads, and a row that says 9,000
when 3,000 will be read is a record of something that did not happen.
"""

from dataclasses import dataclass
from uuid import uuid4

from crawler.domain.extraction.seeds import parse_target
from crawler.domain.policy import fetch_window, frontier
from crawler.domain.policy.permissions import Action, require


class LaunchError(Exception):
    """The launch was refused for a reason that is not about permissions."""


#: What the launch had to start with. Reported rather than inferred by the caller, because
#: "queued a fetch" and "queued a resolve, and a fetch will follow it" are different waits --
#: one is minutes and the other depends on the resolve budget -- and a panel that showed the
#: same message for both would be wrong half the time.
FETCH = "fetch"
RESOLVE = "resolve"


@dataclass(frozen=True)
class Launch:
    """One launched investigation: what was queued, and what to watch."""

    launch_id: str
    kind: str
    task_id: int
    identifier: str
    window: object
    channel_id: int = None
    account_id: int = None
    account_label: str = ""
    created: bool = True
    message: str = ""

    @property
    def is_new_target(self):
        """Whether Telegram still has to be asked who this is."""
        return self.kind == RESOLVE


def launch(actor, run, target_text, *, investigation, window=None, account=None,
           requested_depth=None, registry=None, audit=None, accounts=None):
    """Queue whatever this channel still needs, and return the `Launch` to follow.

    `window` is a `fetch_window.FetchWindow`; omit it for the ordinary newest-first pass at the
    caller's depth. `account` is `{"account_id": ..., "label": ...}` or None for the pool.

    `accounts` answers "can anything actually read this channel", which decides whether a known
    channel can go straight to a fetch or still needs the resolve that grants access. Optional
    so a caller without a roster keeps the old behaviour rather than failing; see `_has_a_reader`
    for why that default errs toward queueing the resolve.

    Raises `NotAuthorized` for a refusal and `LaunchError` for a bad target or an unusable
    window. Returns without queueing anything only when a job for this channel is already in
    flight — reported as `created=False` with the existing task id, so the panel follows the
    running job instead of telling somebody who pressed a button that nothing happened.
    """
    require(actor, Action.CHANNEL_REFETCH)

    try:
        target = parse_target(target_text)
    except ValueError as exc:
        raise LaunchError(str(exc)) from None

    window = window or fetch_window.build(
        requested_depth if requested_depth is not None else 500)

    known = investigation.find_channel(
        numeric_id=target.channel_id,
        handle=None if target.channel_id is not None else target.seed.identifier)

    launch_id = uuid4().hex[:12]
    params = dict(window.as_params())
    params["launch"] = launch_id
    params["requested_by"] = getattr(actor, "username", None)
    if account and account.get("account_id") is not None:
        # A string, because the claim gate compares it against `%(account_id_str)s`. JSONB
        # `->>` always yields text, so storing an int here would produce "3" on one side and
        # 3 on the other and the pin would match nothing -- a task no account could ever
        # claim, sitting PENDING with everything about it looking correct.
        params["account_id"] = str(account["account_id"])
        params["account_label"] = account.get("label") or ""

    # **Knowing the channel is not the same as being able to read it**, and a fetch queued
    # without read access is a task `claim_next_task` can never offer to anybody:
    # FETCH_HISTORY is gated on the claiming account holding READABLE or MEMBER, because an
    # `access_hash` is issued per account.
    #
    # This became reachable when `find_channel` learned to answer from `observations`. An
    # invite hash the crawl had resolved once now reports its channel — which is the saving —
    # but a channel reached only by invite may have no account holding read access at all.
    # Seen immediately: `AMIR TRADING | Channel`, known through `yfs7uHHMVVQyZDAy`, where the
    # one account with any relationship to it holds JOIN_REQUIRED. The fetch failed with
    # "channel is private and has no public username to join", and the next one queued behind
    # it could not be claimed. Before the shortcut this took the resolve path, and the resolve
    # is what *grants* the access — so the optimisation removed the step that made the fetch
    # possible.
    #
    # Falling through to the resolve is right for the username case too, and always was: a
    # public channel nobody has resolved needs resolving before it can be read, and queueing
    # the fetch first only produced a row that waited for an access_hash nothing was going to
    # issue.
    if known is not None and _can_go_straight_to_fetch(known, accounts):
        return _launch_fetch(actor, run, known, window, params, launch_id, account,
                             investigation=investigation, audit=audit)
    if target.channel_id is not None:
        # A bare numeric id, and either nothing knows it or nothing can read it. A resolve
        # cannot help either way: `get_entity` against an id needs an access_hash this account
        # has never been issued, and without one Telegram answers ChannelInvalidError — which
        # reads as "the channel is gone" and is not. Say so rather than queueing work that can
        # only fail.
        if known is not None:
            raise LaunchError(
                f"No crawler can read channel {target.channel_id} yet — the accounts that know "
                f"of it hold no read access, and Telegram issues the access key per account. A "
                f"numeric id cannot be resolved on its own, so paste the @handle or the "
                f"t.me/+invite instead; that is what gets an account admitted.")
        raise LaunchError(
            f"Channel {target.channel_id} is not in this dataset, and a numeric id alone "
            f"cannot be resolved: Telegram issues the access key per account, and no account "
            f"here has ever been given one for it. Paste the @handle or the t.me link instead.")

    return _launch_resolve(actor, run, target, window, params, launch_id, account,
                           investigation=investigation, registry=registry, audit=audit)


def _can_go_straight_to_fetch(channel, accounts):
    """Whether this known channel can be fetched without resolving it first.

    **Only an `observations` match is questioned**, and that is deliberate. A username or alias
    match means some account resolved this channel at some point; queueing the fetch there is
    what this has always done and what the roster of tests below pins. An observations match is
    the new path — the invite-hash saving — and it is the one that can name a channel no account
    holds read access on, because the resolve that would have granted access is the step being
    skipped.

    A missing roster answers True: the caller could not tell us, so the long-standing behaviour
    stands rather than a silent change of path for every script that calls this.
    """
    if (channel.get("matched_by") or "name") != "observation":
        return True
    if accounts is None:
        return True
    try:
        return bool(accounts.for_channel(channel["channel_id"]))
    except Exception:  # noqa: BLE001 - a roster read must not turn a launch into a traceback
        return True


# ------------------------------------------------------------------------------- the paths
def _launch_fetch(actor, run, channel, window, params, launch_id, account, *,
                  investigation, audit=None):
    """The channel is known: queue the read itself."""
    channel_id = channel["channel_id"]
    open_task = investigation.open_fetch_task(channel_id)
    if open_task:
        # Not an error and not a silent success. Somebody is already reading this channel, and
        # the useful answer is the task id so the panel can follow *that* job -- pressing again
        # and seeing nothing is what makes an analyst press a third time.
        #
        # **And the task is adopted, or the id handed back cannot be followed anywhere.** The
        # open task is often the crawl's own, carrying no `requested_by` and no `launch` --
        # 4,476 crawl-created fetches have NULL params. The queue panel filters on
        # `requested_by` and the progress panel follows the `launch` id, so an analyst was
        # pointed at a row that both panels then hid, which is indistinguishable from their
        # request having vanished. Seen on `LOTUS365 ORIGINAL`: three launches by danush12,
        # then the crawl queued its own fetch, and the fourth launch attached to it and
        # disappeared from view.
        #
        # Stamping the two keys is simply true -- somebody is now waiting on it, which is what
        # the fields mean. The window is deliberately *not* copied: that task is already
        # running under its own terms and rewriting them mid-flight would change a job while
        # a worker executes it. What is recorded is who is waiting, not a new request.
        adopted = investigation.adopt_task(
            open_task["task_id"], launch_id=launch_id,
            requested_by=getattr(actor, "username", None))
        _record(audit, actor, run, Action.CHANNEL_REFETCH, "already_queued", channel_id,
                launch_id, window, account, task_id=open_task["task_id"])
        return Launch(launch_id=launch_id, kind=FETCH, task_id=open_task["task_id"],
                      identifier=str(channel_id), window=window, channel_id=channel_id,
                      account_id=_account_id(account), account_label=_label(account),
                      created=False,
                      message=(f"A fetch is already running for this channel — task "
                               f"{open_task['task_id']}. Following that one."
                               + ("" if adopted else
                                  " It finished just now, so nothing further was queued.")))

    task_id = investigation.request_refetch(
        channel_id, window.limit, getattr(actor, "username", None), params=params)
    _record(audit, actor, run, Action.CHANNEL_REFETCH, "ok", channel_id, launch_id, window,
            account, task_id=task_id)
    return Launch(launch_id=launch_id, kind=FETCH, task_id=task_id,
                  identifier=str(channel_id), window=window, channel_id=channel_id,
                  account_id=_account_id(account), account_label=_label(account),
                  message=f"Queued fetch task {task_id} — {window.describe()}.")


def _launch_resolve(actor, run, target, window, params, launch_id, account, *,
                    investigation, registry=None, audit=None):
    """Nothing here knows this handle: Telegram has to identify it first.

    The window rides on the resolve and is copied onto the fetch it creates
    (`worker.followup_params`), so the analyst's instructions survive a hop they never see.
    """
    require(actor, Action.CRAWL_REQUEST)

    identifier = target.seed.identifier

    # **An analyst asking for a channel overrules the skip-list, always.** No confirmation and
    # no second press: a person typed this target, which is the strongest signal the system
    # gets, and making them press twice to be told what the crawl concluded is friction in
    # front of the one judgement the page exists to serve.
    #
    # This is not a hole in the flood protection. `resolved_non_channels` exists to stop the
    # *scheduler* re-checking the same hash on every tick -- the endless CheckChatInvite loop
    # behind every multi-hour flood wait in the logs -- and the scheduler still treats it as
    # final. One deliberate request is not that loop, and it is still inside
    # `INVITE_CHECKS_PER_HOUR`.
    #
    # It also has to be overruled, because a wrong entry was otherwise permanent: an invite
    # queued without its kind was read as a username, `get_entity` said no such username, and
    # the permanent-error path wrote `dead` against a live channel that no page could then
    # reach or explain.
    #
    # What the crawl previously concluded is not thrown away -- it is reported back and
    # audited, so an analyst re-queueing a handle that resolved to a bot last week is told so
    # rather than quietly spending a call to learn it again.
    settled = investigation.settled_as(identifier)
    if settled:
        investigation.clear_settled(identifier)
        if audit is not None:
            audit.record(actor, Action.CRAWL_REQUEST, outcome="ok", run=run,
                         target_platform="telegram", target_key=identifier,
                         detail={"operation": "clear_skip_list",
                                 "previous_kind": settled.get("kind"),
                                 "skip_listed_at": str(settled.get("first_seen") or ""),
                                 "launch": launch_id})
    # The whole `SeedTarget` goes down, not just its identifier. It carries the *kind*, and the
    # kind is the only thing standing between an invite hash and being resolved as a username:
    # `worker.resolve_is_invite` reads the recorded type and otherwise guesses from the string,
    # where a 16-character hash looks exactly like a handle. This takes the same path a seed
    # takes, for the same reason — see `InvestigationRepository.queue_resolve`.
    # Nominated by a person, and recorded as such. The queue answers "is this being worked
    # on"; `crawl.seeds` answers "who asked for this, when, how many times, and what became
    # of it" — and it survives the run *and the channel being banned*, which is exactly when
    # reconstructing the history from live data fails. A launch is a human nominating a
    # target by any reading, and until now only the Seeds page recorded one, so a channel an
    # analyst had investigated looked, in the registry, like a channel nobody had ever named.
    #
    # **The tier does not change.** A seed is queued at ADMIN_SEED and steers the crawl; this
    # stays at ANALYST_REQUEST, which is higher and means something different — somebody is
    # waiting on a page right now. Registering provenance and choosing a priority are separate
    # decisions, and conflating them is how an analyst's one-off question would quietly become
    # a permanent crawl root.
    #
    # The worker closes the loop for free: `resolve_entity` already calls
    # `SeedRegistry.mark_by_identifier`, which matched nothing for these targets before.
    nominated = registry.lookup(target.seed) if registry is not None else None
    if registry is not None:
        registry.remember(target.seed, actor=actor, campaign=run,
                          note="Nominated from the Investigation page")

    task_id, created = investigation.queue_resolve(
        target.seed, frontier.ANALYST_REQUEST, params=params)
    if task_id is None:
        # `create_resolve_task_if_new` declined and left nothing open, which means it has
        # already been settled: a resolved alias, or an identifier established not to be a
        # channel. Neither is a failure and both are worth saying out loud, because the
        # alternative is a launch that reports success and never produces a task.
        # Reached only when nothing is skip-listed and nothing is open, which means the
        # identifier already resolves to a channel on file. Say that, rather than offering the
        # old message's guess between two very different outcomes.
        raise LaunchError(
            f"'{identifier}' already resolves to a channel in this dataset. Search for it by "
            f"its @handle or its channel id and read it from there.")

    _record(audit, actor, run, Action.CRAWL_REQUEST, "ok" if created else "already_queued",
            None, launch_id, window, account, task_id=task_id, identifier=identifier)
    note = ("" if created
            else " It was already queued; your fetch settings now apply to it.")
    note += _nomination_note(nominated)
    note += _settled_note(settled)
    return Launch(launch_id=launch_id, kind=RESOLVE, task_id=task_id, identifier=identifier,
                  window=window, account_id=_account_id(account), account_label=_label(account),
                  created=created,
                  message=(f"Queued resolve task {task_id} for @{identifier}. Telegram is "
                           f"asked who this is first; the fetch ({window.describe()}) is "
                           f"queued automatically when it answers.{note}"))


# ------------------------------------------------------------------------------- internals
def _account_id(account):
    return (account or {}).get("account_id")


def _label(account):
    return (account or {}).get("label") or ""


def _record(audit, actor, run, action, outcome, channel_id, launch_id, window, account,
            *, task_id, identifier=None):
    """One audit entry per launch.

    Records the window as its own parameters *and* as the sentence an analyst read before
    pressing the button. The parameters are what ran; the sentence is what they believed they
    were asking for, and a review of a disputed export needs both — they agree here and would
    not if a control were ever mislabelled.

    The account is recorded by id and by the name shown, never by session file: a session name
    is the file a login token lives in, and an audit entry is not a place to put one.
    """
    if audit is None:
        return
    audit.record(actor, action, outcome=outcome, run=run,
                 target_platform="telegram",
                 target_key=str(channel_id if channel_id is not None else identifier or ""),
                 detail={"launch": launch_id,
                         "task_id": task_id,
                         "window": window.as_params(),
                         "window_text": window.describe(),
                         "narrowed": window.is_narrowed,
                         "rescored": window.is_representative,
                         "account_id": _account_id(account),
                         "account": _label(account) or "any available"})


def _nomination_note(nominated):
    """Who nominated this target before, or "".

    The registry's whole reason to exist, surfaced at the moment it is useful: two analysts
    independently naming the same channel is the cheapest corroboration this system has, and
    it was being thrown away every time somebody re-typed a handle.
    """
    if not nominated:
        return ""
    who = nominated.get("first_added_by") or "somebody"
    when = nominated.get("first_added_at")
    when_text = f" on {when:%d %b %Y}" if hasattr(when, "strftime") else " earlier"
    times = nominated.get("times_submitted") or 1
    again = f" ({times} submissions before yours)" if times > 1 else ""
    return f" {who} nominated this target{when_text}{again}."


def _settled_note(settled):
    """What the crawl had previously concluded about this target, or "".

    Reported rather than enforced. The work happens either way -- an analyst's request wins --
    but "this resolved to a bot in July" is worth knowing before waiting for the same answer,
    and a `dead` entry is worth knowing because it may have been a transient failure or a bug.
    """
    if not settled:
        return ""
    kind = settled.get("kind")
    when = settled.get("first_seen")
    when_text = f" on {when:%d %b %Y}" if hasattr(when, "strftime") else ""
    note = (f" Note: the crawl had written this target off{when_text} — "
            f"{frontier.settled_reason(kind)}. Queued anyway at your request")
    if not frontier.is_worth_rechecking(kind):
        note += ", though Telegram will most likely say the same thing again"
    return note + "."


__all__ = ["FETCH", "RESOLVE", "Launch", "LaunchError", "launch"]
