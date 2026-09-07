"""Fetch — read a channel from Telegram, and see what the crawlers are already doing.

Split out of the Investigation page, which had become two jobs on one screen: a fetch
configuration form with a dozen controls sat *above* the case file, so the first thing an
analyst saw was a form rather than the channel they came to read.

The two are genuinely different concerns and the permissions already said so. Reading a channel
spends shared API budget and is gated on `CRAWL_REQUEST`; viewing a case file is
`VIEW_INVESTIGATION`. Note this is **not** the Seeds page and must not become it: a seed is
queued at `ADMIN_SEED`, steers the crawl and is re-fed on every worker start, and `SEED_ADD` is
admin-only. A fetch is `ANALYST_REQUEST` — somebody is waiting on a page right now — and every
analyst may do it. Folding one into the other would lock analysts out of their own tool.

**The queue is shown before the form, on purpose.** A pin is exclusive: `claim_next_task` gates
on `params.account_id`, so a task pinned to a busy account waits behind everything else pinned
to it however idle the other crawlers are. Nothing anywhere said so, and the honest failure was
an analyst watching a queued job with no way to know that naming a different account would have
started it immediately. Reading the queue first is what makes choosing an account a decision
rather than a guess.

No module-level `st.*`: this module is imported once and `main()` runs per rerun.
"""

import html
from datetime import datetime, timezone

import streamlit as st

import process_manager as pm

from crawler.application import queue_actions
from crawler.domain.policy import clock, progress as progress_policy
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.streamlit import context, deps, launcher

_CSS = """
<style>
    .main .block-container { padding-top: 1.2rem; max-width: 96%; }
    .q-free  { color:#86efac; }
    .q-busy  { color:#fbbf24; }
    .q-idle  { color:#64748b; }
    .q-note  { color:#94a3b8; font-size:0.82rem; }
    .q-pos   { display:inline-block; min-width:20px; height:20px; line-height:20px;
               text-align:center; border-radius:50%; background:#1e293b; color:#94a3b8;
               font-size:0.72rem; font-weight:700; margin-right:4px; }
    .q-id    { color:#64748b; font-size:0.74rem; font-family:monospace; }
    .q-pill  { display:inline-block; padding:1px 8px; border-radius:999px; font-size:0.68rem;
               font-weight:700; letter-spacing:0.04em; margin-right:6px; }
    .q-wait  { background:#3b2c14; color:#fde68a; border:1px solid #78350f; }
    .q-run   { background:#12304d; color:#93c5fd; border:1px solid #1d4ed8; }
    .q-bad   { background:#451a1a; color:#fca5a5; border:1px solid #7f1d1d; }
</style>
"""

#: Above this many tasks pinned to one account, queueing another is worth a second thought.
_BUSY = 3


def main():
    st.markdown(_CSS, unsafe_allow_html=True)
    run = context.selected_run()
    st.title("Fetch a channel")
    st.caption("Read a channel from Telegram into this dataset. Anything already collected is "
               "on the Investigation page, and this is how new messages get there.")

    channel_id, prefill = _target_from_url(run)
    _render_queue(run)
    st.divider()

    launcher.render(run, prefill=prefill, channel_id=channel_id)
    if channel_id is not None:
        # Only a link can carry `?channel=` across a page switch; `st.page_link` resolves a
        # module path and these pages are registered from callables, so it raises at render.
        st.markdown(f'<a href="investigation?channel={channel_id}" target="_self">'
                    f'← Back to the case file for this channel</a>', unsafe_allow_html=True)

    st.divider()
    launcher.render_progress(run)
    st.divider()
    _render_queue_manager(run)


#: How a task's status reads at a glance. A queue is a thing you scan, not a thing you query,
#: so the state is a coloured pill on every row rather than a field you have to go and read.
_STATE = {
    "PENDING": ("q-wait", "WAITING"),
    "CLAIMED": ("q-run", "RUNNING"),
}

#: What each task type is *for*, in the analyst's words rather than the queue's. "Identify the
#: channel" is what RESOLVE_ENTITY does; the type name is an implementation detail.
_KIND = {
    "RESOLVE_ENTITY": ("Identify", "work out which channel this is"),
    "JOIN_CHANNEL": ("Join", "join it so it can be read"),
    "FETCH_HISTORY": ("Read messages", "pull the messages in"),
    "RECHECK_STATUS": ("Check it is up", "ask Telegram whether it is still live"),
}


def _render_queue_manager(run):
    """The queue, drawn as a queue: one card per job, each with its own controls.

    Replaces a selectbox. A dropdown is the wrong shape for this entirely: it shows one item
    at a time, hides position, hides how long anything has waited, and makes acting on a job a
    two-step "find it, then select it". A queue is a thing somebody scans.

    **Human-requested work only.** The crawl's own backlog is 3,434 rows and nobody is waiting
    on any of them. Mixing them in would bury the handful an analyst pressed a button for, and
    those are the only rows a person can act on anyway.
    """
    st.subheader("Jobs people are waiting on")
    with deps.launch(run) as (repo, accounts, _registry, _audit):
        tasks = repo.pending_tasks(human_only=True)
        roster = accounts.roster()
        readers, related = {}, {}
        for task in tasks:
            cid = task.get("channel_id")
            if cid is None or cid in readers:
                continue
            readers[cid] = {str(a["account_id"]) for a in accounts.for_channel(cid)}
            # Everything with *any* relationship to the channel, not only the accounts that can
            # read it. JOIN_REQUIRED is the case that matters: an account holding it is one join
            # away, and `for_channel` filters it out by default — so a card built only from
            # readers reported "nobody can read this" and offered an empty control, with no way
            # to see that the remedy was a join by a named account.
            related[cid] = [dict(a) for a in accounts.for_channel(
                cid, capabilities=("MEMBER", "READABLE", "JOIN_REQUIRED"))]

    if not tasks:
        st.success("Nothing anybody is waiting on. Everything requested has finished.")
        return

    running = sum(1 for t in tasks if (t.get("status") or "").upper() == "CLAIMED")
    waiting = len(tasks) - running
    st.caption(f"**{waiting} waiting · {running} running.** The crawl's own backlog is not "
               f"shown — nobody is waiting on it, and it cannot be acted on here.")

    # How long each account's worker has been up, which is what decides whether a claim can
    # still belong to it. `session_file` is how a roster row maps to the session name
    # `process_manager` reports on.
    uptimes = {w.get("session_name"): w.get("uptime")
               for w in pm.get_all_worker_statuses() if w.get("running")}
    worker_uptime = {str(a["account_id"]):
                     uptimes.get((a.get("session_file") or "").removesuffix(".session"))
                     for a in roster}

    roster_by_id = {str(a["account_id"]): a for a in roster}
    for position, task in enumerate(tasks, start=1):
        cid = task.get("channel_id")
        _render_task_card(run, task, position, roster, roster_by_id,
                          readers.get(cid), related.get(cid) or [],
                          worker_uptime.get(str(task.get("assigned_to"))))


def _render_task_card(run, task, position, roster, roster_by_id, can_read, related,
                      worker_uptime):
    """One job: where it is, who wants it, how long it has waited, and what you can do."""
    status = (task.get("status") or "").upper()
    params = task.get("params") or {}
    orphaned = status == "CLAIMED" and _is_orphaned(task, worker_uptime)
    css, state_label = (("q-bad", "STALLED") if orphaned
                        else _STATE.get(status, ("q-idle", status or "?")))
    kind, kind_help = _KIND.get(task.get("task_type"), (task.get("task_type") or "?", ""))
    target = task.get("target_identifier") or f"channel {task.get('channel_id')}"
    who = params.get("requested_by") or "unknown"
    age = _age(task.get("started_at") if status == "CLAIMED" else task.get("created_at"))
    pin = params.get("account_label") or params.get("account_id")

    with st.container(border=True):
        head, act = st.columns([5, 2])
        with head:
            # The task id is on the row because it is the only durable handle on a job: it is
            # what the logs print, what a colleague can be given, and what somebody comes back
            # asking about. Position changes as the queue drains; the id does not.
            line = (f"<span class='q-pos'>{position}</span> "
                    f"<span class='q-pill {css}'>{state_label}</span> "
                    f"<b>{html.escape(kind)}</b> · <code>{html.escape(str(target)[:40])}</code>"
                    f" <span class='q-id'>task #{task['task_id']}</span>")
            note = [f"asked by <b>{html.escape(who)}</b>", f"{'running for' if status == 'CLAIMED' else 'waiting'} {age}" if age else ""]
            if pin:
                note.append(f"on <b>{html.escape(str(pin).split(' · ')[0])}</b>")
            if task.get("assigned_to"):
                note.append(f"claimed by account {task['assigned_to']}")
            st.markdown(line + f"<br><span class='q-note'>{kind_help} — "
                        + " · ".join(n for n in note if n) + "</span>",
                        unsafe_allow_html=True)

            state = progress_policy.of(task, now=datetime.now(timezone.utc))
            fraction = state.fraction
            if fraction is not None:
                st.progress(fraction, text=state.describe())
            elif status == "CLAIMED":
                st.caption(state.describe())

            if orphaned:
                # Not "running". `open_fetch_task` will not queue a replacement while a row is
                # open, so a claim with nothing behind it blocks its channel until the six-hour
                # lease expires — and the card said "Running … until it finishes", which was
                # wrong on both halves.
                st.warning(
                    f"**This is not running.** The claim is older than the crawler process now "
                    f"holding the account, so the worker that took it is gone, and restarting "
                    f"the workers does not adopt an existing claim. Last report "
                    f"{_age(task.get('progress_at') or task.get('started_at'))} ago. It blocks "
                    f"any replacement fetch for this channel until the six-hour lease expires. "
                    f"Return it to the queue and a live crawler will pick it up.")
            reason = _stall_note(task, can_read, roster_by_id, related)
            if reason:
                st.warning(reason)

        with act:
            if status != "PENDING":
                if orphaned:
                    st.caption("No worker is behind this claim.")
                    if st.button("Return to queue", key=f"qm_release_{task['task_id']}",
                                 use_container_width=True):
                        _queue_action(run, lambda actor, repo, accounts, audit:
                                      queue_actions.release_task(
                                          actor, run, task["task_id"],
                                          reason="no worker running for the claiming account",
                                          tasks=repo, audit=audit))
                elif task.get("task_type") == "FETCH_HISTORY":
                    if params.get("stop_requested"):
                        st.caption("Stopping: finishing the current batch, then moving on.")
                    else:
                        st.caption("Running: it cannot be moved or withdrawn until it "
                                   "finishes reading.")
                        if st.button("Stop reading", key=f"qm_stop_{task['task_id']}",
                                     use_container_width=True):
                            _queue_action(run, lambda actor, repo, accounts, audit:
                                          queue_actions.stop_task(
                                              actor, run, task["task_id"],
                                              reason="stopped from the queue panel",
                                              tasks=repo, audit=audit))
                else:
                    st.caption("Running: it cannot be moved or withdrawn until it finishes.")
                return
            options = [None] + [a["account_id"] for a in roster
                                if can_read is None or str(a["account_id"]) in can_read]
            picked = st.selectbox(
                "Run it on", options, key=f"qm_acct_{task['task_id']}",
                format_func=lambda a: ("Any free crawler" if a is None
                                       else (roster_by_id.get(str(a), {}).get("name")
                                             or f"account {a}")))
            move, drop = st.columns(2)
            if move.button("Move", key=f"qm_move_{task['task_id']}",
                           use_container_width=True):
                account = (None if picked is None
                           else {"account_id": picked,
                                 "label": roster_by_id.get(str(picked), {}).get("name") or ""})
                _queue_action(run, lambda actor, repo, accounts, audit:
                              queue_actions.repoint_task(
                                  actor, run, task["task_id"], account=account,
                                  tasks=repo, accounts=accounts, audit=audit))
            if drop.button("Cancel", key=f"qm_cancel_{task['task_id']}",
                           use_container_width=True):
                _queue_action(run, lambda actor, repo, accounts, audit:
                              queue_actions.cancel_task(
                                  actor, run, task["task_id"],
                                  reason="withdrawn from the queue panel",
                                  tasks=repo, audit=audit))


#: Slack between a claim's age and a worker's uptime before the two are called incompatible.
#: Both are sampled at slightly different moments, and a claim made in the first instants of a
#: worker's life must not read as predating it.
_UPTIME_MARGIN_SECONDS = 90


def _is_orphaned(task, worker_uptime):
    """Whether a CLAIMED row has nothing behind it.

    **The test is whether the claim predates the process supposedly holding it**, not whether
    the account has *a* worker. That distinction is the whole thing: after the workers are
    restarted every account has a live worker again, so "is a worker up for this account" says
    yes, even though the claim it is being asked about was made by a process that no longer
    exists.
    Seen exactly that way: five workers up for 610 seconds, holding claims 4.7 hours old, all
    reported as running.

    A claim older than the uptime of the only worker that could be running it cannot be that
    worker's. This is decisive on its own, so staleness is not also required: a worker sitting
    in a flood wait reports nothing for hours and is perfectly healthy, and conflating the two
    was how the previous version got this wrong in the other direction.

    `worker_uptime` is seconds for the account's session, or None when no worker is up at all,
    which is orphaned by definition.
    """
    started = task.get("started_at")
    if started is None:
        return True                       # CLAIMED without a claim time is already inconsistent
    if worker_uptime is None:
        return True                       # nothing is running for this account
    age = clock.age_seconds(started, datetime.now(timezone.utc))
    return age is not None and age > worker_uptime + _UPTIME_MARGIN_SECONDS


def _stall_note(task, can_read, roster_by_id, related=()):
    """Why this job is not moving, when the answer is knowable from the row itself.

    A PENDING row records no reason, so "waiting" is all the queue can say on its own, and that
    is true and useless. The two answers worth having are both derivable: a pin onto an account
    that cannot read the channel never gets claimed at all, and no worker running for the
    accounts that *can* read it means nothing will pick it up however correct the row is.
    """
    if (task.get("status") or "").upper() != "PENDING":
        return ""
    params = task.get("params") or {}
    pinned = params.get("account_id")
    if pinned is not None and can_read is not None and str(pinned) not in can_read:
        names = ", ".join(roster_by_id.get(a, {}).get("name") or a for a in sorted(can_read))
        return (f"Pinned to a crawler with no read access to this channel, so nothing can "
                f"claim it. Access is issued per account. Move it to: {names or 'nobody yet'}.")
    if can_read is not None and not can_read:
        # Name the remedy, not just the obstacle. An account holding JOIN_REQUIRED is one join
        # away, and saying "a resolve or a join" left somebody staring at an empty control with
        # no idea which of the two applied or who could do it.
        joiners = [a for a in related if (a.get("capability") or "") == "JOIN_REQUIRED"]
        if joiners:
            names = ", ".join(str(a.get("name") or a.get("account_id")) for a in joiners)
            return (f"No crawler can read this channel yet, so nothing can claim this job — "
                    f"which is why there is no crawler to choose. **{names}** has been offered "
                    f"the channel and has not joined: queue the join from the Control Center, "
                    f"and this fetch becomes claimable. Re-launching the t.me/+invite works too, "
                    f"because importing an invite is what grants an account access.")
        return ("No crawler can read this channel yet, so nothing can claim this job — which is "
                "why there is no crawler to choose. Re-launch it by its @handle or t.me/+invite "
                "so an account gets admitted first; a fetch cannot grant its own access.")
    return ""


def _queue_action(run, call):
    """Run a queue use case, showing a refusal as a message rather than a traceback."""
    try:
        with deps.launch(run) as (repo, accounts, _registry, audit):
            call(context.current_actor(), repo, accounts, audit)
    except (NotAuthorized, queue_actions.QueueActionError) as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - a queue edit must not be a traceback
        st.error(f"Could not change the task: {exc}")
        return
    st.rerun()


def _target_from_url(run):
    """`(channel_id, prefill)` for a channel named in the URL, or `(None, "")`.

    The Investigation page hands over with `?channel=<id>`, so "read more of this one" stays
    one click even though the two jobs now live on different pages. The handle is looked up
    rather than passed, because a numeric id in the target box is correct but unreadable, and
    the box is the thing an analyst checks before spending an account's budget on it.
    """
    raw = st.query_params.get("channel") or ""
    if not str(raw).strip().lstrip("-").isdigit():
        return None, str(raw or "")
    channel_id = int(raw)
    with deps.launch(run) as (repo, _accounts, _registry, _audit):
        known = repo.find_channel(numeric_id=channel_id)
    if not known:
        return None, str(channel_id)
    handle = known.get("username")
    return channel_id, (f"@{handle}" if handle else str(channel_id))


def _render_queue(run):
    """Who is waiting on which crawler, so picking an account is informed.

    Pinned accounts and the shared pool are listed separately and never summed: an unpinned
    task is claimable by any account holding read access on its channel, so pool depth says
    nothing about how long a *pinned* job will wait, and vice versa.
    """
    with deps.launch(run) as (repo, _accounts, _registry, _audit):
        rows = repo.queue_pressure()
    if not rows:
        st.success("Nothing is queued. Whichever crawler you pick will start immediately.")
        return

    st.subheader("What the crawlers are doing")
    pinned = [r for r in rows if r["account_id"]]
    pool = next((r for r in rows if not r["account_id"]), None)

    if pinned:
        columns = st.columns(min(len(pinned), 4))
        for column, row in zip(columns, pinned):
            column.markdown(_pinned_card(row), unsafe_allow_html=True)
    else:
        st.markdown("<span class='q-note'>No task is pinned to a specific crawler right now, so "
                    "leaving <b>Any available crawler</b> selected will start soonest.</span>",
                    unsafe_allow_html=True)

    if pool:
        human = pool.get("pending_human") or 0
        st.caption(
            f"**Shared pool:** {pool['pending']:,} tasks any crawler may take "
            f"({human} requested by a person, the rest found by the crawl), "
            f"{pool['running']} running now. A pinned task never waits behind these, and these "
            f"never wait behind a pinned one: the two queues are separate.")

    st.markdown(
        "<span class='q-note'>Pinning is exclusive: a task named for one crawler is claimable "
        "by that crawler and no other, so it waits behind that column however idle the rest "
        "are. Pick a busy account only when it is the one that can read the channel.</span>",
        unsafe_allow_html=True)


def _pinned_card(row):
    """One crawler's column: how much is pinned to it, how old, and who put it there.

    Built as a string by a function rather than inline in the loop so the quoting stays
    legible, because an unreadable f-string in a view is where a wrong number hides.
    """
    label = (row.get("label") or f"account {row['account_id']}").split(" · ")[0]
    pending, running = row.get("pending") or 0, row.get("running") or 0
    css = "q-busy" if pending > _BUSY else ("q-free" if pending == 0 else "q-idle")

    line = f"<span class='{css}'>{pending} waiting</span>"
    if running:
        line += f" · {running} running"

    waiting = _age(row.get("waiting_since"))
    note = f"oldest {waiting}" if waiting else "nothing queued"
    requesters = row.get("requesters") or []
    if requesters:
        note += "<br>from " + ", ".join(requesters[:3])
        if len(requesters) > 3:
            note += f" +{len(requesters) - 3}"

    return f"**{label}**<br>{line}<br><span class='q-note'>{note}</span>"


def _age(when):
    """"12 min" / "3 h" for a queued-since timestamp, or "" when there is none.

    Through `clock.age_seconds`, which reads a naive value as **server-local**, and these columns
    are written by Postgres `NOW()` on a box running IST. Read as UTC they sat 5h30m in the
    future, and the `max(0, …)` guard turned every running task into "0 s": the longer a job had
    run, the more confidently this said it had just started.
    """
    seconds = clock.age_seconds(when, datetime.now(timezone.utc))
    if seconds is None:
        return ""
    if seconds < 90:
        return f"{int(seconds)} s"
    if seconds < 5400:
        return f"{int(seconds // 60)} min"
    return f"{seconds / 3600:.1f} h"


__all__ = ["main"]
