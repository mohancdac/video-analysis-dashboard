"""The launch panel: read one named channel, on your terms, and watch it happen.

Lives beside the Investigation view rather than inside it. `views/investigation.py` is already
2,600 lines and every module under `views/` is a page with a `main()`; this is a component that
page renders, and `nav` must not be able to mistake it for a seventh page.

Three things it has to get right, all of them about not misleading the person waiting:

- **An account that cannot take the work is offered, and labelled.** Hiding a flooded or
  logged-out account would turn "why is this greyed out" into "why is this one missing",
  which has no answer on the page. Every account appears; the ones that cannot run the job
  say so, and the control refuses them.
- **A queued job is not a running job.** Queueing puts a row in a table. Whether anything
  picks it up depends on a worker being alive for an account that can read the channel, and
  the panel says which — before the button is pressed, not after.
- **Progress is polled, and silence is reported as silence.** The fragment re-reads the queue
  every couple of seconds. When a task has written nothing for a while, `progress.is_stalled`
  is what the panel shows, rather than leaving the last count on screen looking current.

No module-level `st.*`: this module is imported once and its functions run per rerun.
"""

from datetime import date, datetime, timezone

import streamlit as st

import account_manager
import process_manager as pm
from crawler.application import launch_investigation, queue_actions
from crawler.application.launch_investigation import LaunchError
from crawler.application.queue_actions import QueueActionError
from crawler.domain.extraction.seeds import parse_target
from crawler.adapters import crawl_budget
from crawler.domain.policy import fetch_window, progress as progress_policy, waiting
from crawler.domain.policy.crawl_limits import MAX_REFETCH_MESSAGES
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.streamlit import context, deps

#: Session-state keys. Namespaced because Streamlit serves every browser session from one
#: process and a bare "target" would collide with any other widget that ever wants the name.
_TARGET = "launch_target"
_PREFILL = "launch_prefill"      # the prefill that produced the current target, see `render`
_ACTIVE = "launch_active"        # {"launch_id", "task_id", "kind", "identifier", "started"}
_MESSAGE = "launch_message"

#: The launch id, in the URL. A browser reload is a new Streamlit session, so session state
#: alone loses the job while it is still running -- see `render_progress`. In the query string
#: it survives a reload, a bookmark and a link pasted to a colleague.
_URL_KEY = "launch"

#: Depths offered as buttons. The ceiling is the domain's, not a number typed here — see
#: `crawl_limits.MAX_REFETCH_MESSAGES`, which `config.MAX_MESSAGES_PER_REQUEST` must equal.
_PRESETS = (200, 500, 1000, 3000)

_CSS = """
<style>
  .launch-box { background:#0b1220; border:1px solid #1e3a5f; border-left:4px solid #3b82f6;
                border-radius:6px; padding:12px 16px; margin-bottom:10px; }
  .launch-box .plan { color:#e2e8f0; font-size:0.92rem; }
  .launch-box .warn { color:#fbbf24; font-size:0.83rem; margin-top:4px; }
  .stage-row { display:flex; gap:6px; flex-wrap:wrap; margin:6px 0 10px 0; }
  .stage { padding:3px 10px; border-radius:999px; font-size:0.76rem; font-weight:600;
           border:1px solid #334155; background:#0f172a; color:#64748b; }
  .stage-now  { background:#12304d; color:#93c5fd; border-color:#1d4ed8; }
  .stage-past { background:#0f2419; color:#86efac; border-color:#064e3b; }
  .stage-bad  { background:#451a1a; color:#fca5a5; border-color:#7f1d1d; }
</style>
"""


# ============================================================================ the launch form
def render(run, *, prefill="", channel_id=None):
    """Draw the launch panel. Returns nothing; the work goes through the use case.

    `prefill` is the handle of whatever channel is open, so the common case — "read more of
    this one" — is one press. `channel_id` lets the deeper-pass control read the ids already
    stored.
    """
    st.markdown(_CSS, unsafe_allow_html=True)

    # Follow the channel the page is on, but never overwrite something an analyst typed here.
    # Passing `value=` beside `key=` would do neither: session state wins after the first
    # render, so the box would keep the first channel's handle for the rest of the session
    # while the case file below it showed a different channel. Tracking which prefill produced
    # the current value is what distinguishes "the page moved" from "somebody edited this".
    if st.session_state.get(_PREFILL) != prefill:
        st.session_state[_PREFILL] = prefill
        st.session_state[_TARGET] = prefill
    target = st.text_input(
        "Channel to read", key=_TARGET,
        placeholder="@handle, https://t.me/handle, a t.me/+invite, or a numeric channel id",
        help="A channel nobody has crawled works too. It is identified first, then read with "
             "the settings below.")

    # One trip for everything the controls need, after the target is known: the roster, the
    # stored id range, and whether this launch will have to spend a resolve. The last one
    # decides whether a spent resolve budget is a blocker or merely a fact — a fetch of a known
    # channel spends none, and warning about a cost that is not being paid is noise.
    with deps.launch(run) as (repo, accounts, _registry, _audit):
        roster = accounts.roster()
        oldest = newest = None
        if channel_id is not None:
            oldest, newest = repo.message_id_range(channel_id)
        needs_resolve = _needs_resolve(repo, target)
        # Who can actually read the target, when it is a channel we already know. An
        # `access_hash` is issued per account, so this is not a preference — an account without
        # a row here cannot address the channel at all.
        readable_by = _readers_of(repo, accounts, target)

    window, problem = _window_controls(oldest=oldest, newest=newest)
    account = _account_control(roster, needs_resolve=needs_resolve,
                               readable_by=readable_by)

    # The plan, in words, before anything is spent. `describe()` is the same string the audit
    # entry stores, so what an analyst read and what was recorded cannot disagree.
    if problem:
        st.error(problem)
    elif window is not None:
        st.markdown(
            f'<div class="launch-box"><div class="plan">📋 <b>{window.describe()}</b>, '
            f'as {account["label"] if account else "any available crawler"}.</div>'
            + ('<div class="warn">⚠ This is a narrowed read. The messages are stored as '
               'evidence, but the risk score will <b>not</b> be recomputed from them — a '
               'filtered sample is not the channel. Use “Re-scan stored messages” after it '
               'finishes.</div>' if window.is_narrowed else "")
            # Not `and not is_narrowed`: the two are the same condition today, so that
            # spelling produced a note that could never appear. Kept as its own line because
            # it is a different fact — one is about what the result may claim, the other about
            # what the request costs — and a future filter could be one without the other.
            + ('<div class="warn">It goes through Telegram’s search, which is a different '
               'call from an ordinary history read and carries its own rate limit.</div>'
               if window.uses_search_api else "")
            # The two cost notes. Stated here rather than only in a tooltip, because this is
            # the moment somebody decides to spend an account on it.
            + ('<div class="warn">⏳ The whole history has no upper bound. This holds '
               + (f'<b>{account["label"]}</b>' if account else "one account")
               + ' on this one channel until it finishes, and the rest of the queue waits on '
                 'it. On a large channel that is hours'
               + ('.' if not window.download_media else
                  ' — consider ticking “do not download attachments”, which is usually the '
                  'difference between hours and minutes.')
               + '</div>' if window.is_everything else "")
            + ('<div class="warn">Attachments will not be downloaded. The posts and every '
               'indicator in them are still collected, and a post that carried a file is '
               'still recorded as having carried one — but the file is not fetched, so it '
               'will not appear in image search, it will not be read by OCR, and no .apk is '
               'kept. Telegram file references expire, so collecting them later means reading '
               'these messages again.</div>' if not window.download_media else "")
            + '</div>', unsafe_allow_html=True)

    disabled = problem is not None or not (target or "").strip()
    if st.button("Read this channel", type="primary", use_container_width=True,
                 disabled=disabled, key="launch_go"):
        _submit(run, target, window, account)
        st.rerun()

    note = st.session_state.pop(_MESSAGE, None)
    if note:
        st.success(note) if note.startswith(("Queued", "A fetch")) else st.warning(note)



def _needs_resolve(repo, text):
    """Whether this launch will have to ask Telegram who the target is.

    False for anything already in the dataset, and for a target that cannot be parsed at all —
    there is no launch to warn about in that case, and the parse error is shown separately.

    An invite hash always says True. It matches neither a username nor an alias, which is
    correct: the hash is not the channel's name, and only `CheckChatInvite` can say which
    channel it opens.
    """
    try:
        target = parse_target(text)
    except ValueError:
        return False
    if target.channel_id is not None:
        return repo.find_channel(numeric_id=target.channel_id) is None
    return repo.find_channel(handle=target.seed.identifier) is None


def _readers_of(repo, accounts, text):
    """Account ids that can read this target, or None when the question does not apply.

    None means "not a known channel" — a resolve is coming, and any account can ask Telegram
    who a handle belongs to, so no account should be marked as unable.

    A set means the target is a channel already in the dataset, and `claim_next_task` will only
    hand a FETCH_HISTORY to an account holding READABLE or MEMBER on it. That is not a
    preference: a channel's `access_hash` is issued per account, so an account without a row
    cannot address the channel even to try.
    """
    try:
        target = parse_target(text)
    except ValueError:
        return None
    known = repo.find_channel(
        numeric_id=target.channel_id,
        handle=None if target.channel_id is not None else target.seed.identifier)
    if known is None:
        return None
    return {a["account_id"] for a in accounts.for_channel(known["channel_id"])}


def _window_controls(*, oldest=None, newest=None):
    """The fetch options. Returns `(FetchWindow, None)` or `(None, problem)`.

    Everything Telethon will honour is here. The plain controls are in front, and the ones
    that change *what is collected* rather than *how much* sit behind an expander with the
    consequence written next to them.
    """
    everything = st.checkbox(
        "Read the **entire** channel history", key="launch_everything",
        help="No message limit at all. This is the only control that is not capped, because "
             "it is a deliberate choice rather than a number that could be a typo — and it "
             "holds one account on this one channel until it finishes, which on a large "
             "channel is hours. Pair it with 'do not download attachments' below.")

    row = st.columns([2, 2, 3])
    with row[0]:
        depth = st.number_input(
            "How many messages", min_value=1, max_value=MAX_REFETCH_MESSAGES,
            value=int(st.session_state.get("launch_depth_value", 500)), step=50,
            key="launch_depth", disabled=everything,
            help=f"Newest first unless you change the direction. {MAX_REFETCH_MESSAGES:,} is "
                 f"the ceiling for one *numbered* pass — a typed number is capped because a "
                 f"typo should be. Tick the box above to read everything instead.")
    with row[1]:
        direction = st.radio(
            "Read from", ["Newest first", "Oldest first"], key="launch_direction",
            help="Oldest first starts at the beginning of the channel's history. It is how "
                 "you reach a channel's earliest posts, which is where the operator's own "
                 "setup messages usually are.")
    with row[2]:
        preset = st.columns(len(_PRESETS))
        st.caption("Quick depths")
        for column, value in zip(preset, _PRESETS):
            if column.button(f"{value:,}", key=f"launch_preset_{value}",
                             use_container_width=True, disabled=everything):
                st.session_state["launch_depth_value"] = value
                st.rerun()

    # The two controls that decide how long this takes, next to each other because they are
    # usually chosen together: read the whole history, but do not stop to download every file.
    speed = st.columns([3, 2])
    with speed[0]:
        content = speed[0].radio(
            "What to keep", fetch_window.CONTENT_KINDS, horizontal=True,
            format_func=lambda k: fetch_window.CONTENT_LABEL[k], key="launch_content",
            help="Telegram has no 'no attachment' filter, so this one is applied as the "
                 "messages arrive. It narrows what is stored; it does not make the read "
                 "cheaper. To make it cheaper, use the box beside this or pick a single "
                 "media type below.")
    with speed[1]:
        download = not speed[1].checkbox(
            "Do not download attachments", key="launch_no_media",
            disabled=content == fetch_window.CONTENT_TEXT,
            help="The fastest setting by a wide margin — measured at 58x on a channel where "
                 "almost every post carries a file (150 messages: 132s with downloads, 2.3s "
                 "without). Messages arrive a hundred at a time; files arrive one at a time, "
                 "so a media-heavy channel spends nearly all of its fetch transferring. The "
                 "posts, the links, the wallets, the phone numbers and the edges are all "
                 "still collected, and a post that carried an attachment is still recorded as "
                 "having carried one. What is lost is the file itself: no image search, no "
                 "OCR text, no .apk.")

    # **No message-id controls.** They asked an analyst for Telegram's internal numbering,
    # which is not a thing anyone can know: the ids exist only inside the protocol, the help
    # text could only quote them for a channel already crawled, and the two together let
    # somebody queue a window that provably holds nothing. `after_id=1, before_id=2` reads like
    # a small range and is empty by construction — both bounds are exclusive — and eight such
    # fetches were queued against two channels, each returning zero messages, which then let
    # the classifier stamp both 0/100. A date and a count express every real request without
    # any of that, and are the two things somebody investigating a channel actually knows.
    #
    # The *vocabulary* stays: `FetchWindow.after_id` / `before_id` are still parsed, validated
    # and honoured, because 31 tasks in the queue were written with them and `from_params` must
    # keep reading rows it did not write. What is gone is asking a person for the number.
    with st.expander("Narrow it down — dates, a search term, one media type"):
        st.caption("Everything here is Telegram's own filtering, applied before the messages "
                   "reach us, so a narrower window costs less rather than more. The one "
                   "exception is “stop at”, which Telegram has no parameter for: it is "
                   "applied while reading, and only ever ends a pass early.")

        dates = st.columns(2)
        use_before = dates[0].checkbox("Only messages posted before a date",
                                       key="launch_use_before")
        before_date = dates[0].date_input(
            "Posted before", value=date.today(), key="launch_before_date",
            disabled=not use_before) if use_before else None
        use_stop = dates[1].checkbox("Stop when it reaches a date", key="launch_use_stop")
        stop_date = dates[1].date_input(
            "Stop at", value=date.today(), key="launch_stop_date",
            disabled=not use_stop) if use_stop else None

        after_id = before_id = None

        finding = st.columns([3, 2])
        search = finding[0].text_input(
            "Containing this text", key="launch_search", max_chars=fetch_window.SEARCH_MAX,
            placeholder="upi, withdraw, a domain, a phone number…",
            help="Telegram searches the channel itself and returns only matching posts. It "
                 "reaches the whole history, not the part we have stored — but it does not "
                 "look inside images.")
        media = finding[1].selectbox(
            "Only this kind", fetch_window.MEDIA_KINDS,
            format_func=lambda k: fetch_window.MEDIA_LABEL[k], key="launch_media")

    try:
        window = fetch_window.build(
            depth, everything=everything,
            oldest_first=(direction == "Oldest first"),
            before_date=_at_midnight(before_date),
            stop_date=_at_midnight(stop_date),
            after_id=after_id, before_id=before_id,
            search=search, media=media,
            content=content, download_media=download)
    except fetch_window.InvalidWindow as exc:
        return None, str(exc)
    return window, None


def _account_control(roster, *, needs_resolve=False, readable_by=None):
    """Which crawler runs the job. Returns `{"account_id", "label"}` or None for the pool.

    The pool is the default and the honest one: `claim_next_task` already restricts a fetch to
    accounts holding read access, so leaving this alone routes correctly and lets whichever
    worker is free take it. Naming an account matters when only one of them has joined a
    private channel.

    **The resolve budget is on every label.** A pin is exclusive — no other account may take
    the task — so pinning one that is at its hourly cap produces a row that sits PENDING with
    no error, no assignment and no reason. That happened to a real request on 2026-08-11,
    pinned to an account at 20/20, and nothing on the page could have shown it. Now the label
    says `resolves 20/20 — budget spent`, and when the target needs a resolve the panel warns
    outright rather than leaving it to be read off a list.
    """
    workers = {w["session_name"]: w for w in pm.get_all_worker_statuses()}

    options = [None]
    labels = {None: "Any available crawler (recommended)"}
    blocked = {}
    for account in roster:
        session = (account.get("session_file") or "").removesuffix(".session")
        worker = workers.get(session) or {}
        used = account.get("resolves_used") or 0
        cap = account_manager.get_rate_limit(session) if session else 0
        marks, stops = [], []

        if not account.get("is_active"):
            stops.append("inactive")
        if account.get("in_flood"):
            stops.append("in a flood wait")
        if session and not pm.is_session_authorized(session):
            stops.append("not logged in")
        # Only a blocker when this launch actually has to resolve. A fetch of a known channel
        # spends no resolve budget at all, so reporting a spent one as a blocker there would be
        # a warning about a cost that is not being paid.
        if cap and used >= cap and needs_resolve:
            stops.append(f"resolves {used}/{cap} — budget spent this hour")
        elif cap:
            marks.append(f"resolves {used}/{cap}")
        # The hardest blocker of the lot, and the one that stopped a real request: an
        # `access_hash` is issued per account, so an account with no row in `channel_access`
        # cannot address this channel even to try. `claim_next_task` will never offer it the
        # task, and a pinned task cannot fall back to the account that can.
        if readable_by is not None and account["account_id"] not in readable_by:
            stops.append("no read access to this channel")

        marks.append("worker running" if worker.get("running") else "no worker up")
        name = account.get("name") or f"account {account['account_id']}"
        account_id = account["account_id"]
        options.append(account_id)
        labels[account_id] = (f"{name} · {session or 'no session'} — "
                              + ", ".join(stops + marks))
        if stops:
            blocked[account_id] = stops

    chosen = st.selectbox("Run it as", options, format_func=lambda a: labels[a],
                          key="launch_account",
                          help="Access to a private channel belongs to the account that "
                               "joined it, so a specific account is sometimes the only one "
                               "that can read a channel at all. A pinned task is claimable "
                               "by that account and by no other — which is the point, and "
                               "also why an account that cannot take work is worth avoiding.")
    if chosen is None:
        return None
    if chosen in blocked:
        st.warning(
            f"**{labels[chosen].split(' — ')[0]}** cannot take this right now: "
            f"{'; '.join(blocked[chosen])}. A pinned task is claimable by that account and no "
            f"other, so it will wait rather than move to a crawler that is free. Leave **Any "
            f"available crawler** selected unless only this account can read the channel.")
    return {"account_id": chosen, "label": labels[chosen].split(" — ")[0]}


def _submit(run, target, window, account):
    """Queue the work and remember what to follow."""
    try:
        with deps.launch(run) as (repo, accounts, registry, audit_log):
            result = launch_investigation.launch(
                context.current_actor(), run, target,
                investigation=repo, window=window, account=account,
                registry=registry, audit=audit_log, accounts=accounts)
            started = _start_worker(run, result, accounts)
    except (NotAuthorized, LaunchError) as exc:
        st.session_state[_MESSAGE] = str(exc)
        return
    except Exception as exc:  # noqa: BLE001 - a launch failure must not be a traceback
        st.session_state[_MESSAGE] = f"Could not launch: {exc}"
        return

    st.session_state[_ACTIVE] = {"launch_id": result.launch_id, "task_id": result.task_id,
                                 "kind": result.kind, "identifier": result.identifier,
                                 "channel_id": result.channel_id, "started": started}
    # In the URL too, so a reload keeps watching this job rather than losing it while it runs.
    st.query_params[_URL_KEY] = result.launch_id
    st.session_state[_MESSAGE] = f"{result.message} {started}".strip()


def _start_worker(run, result, accounts):
    """Make the queued task actually run now, and say what was done about it.

    A queued row is not work in progress. If a worker for a capable account is already up it
    will claim this within seconds, so nothing is started — a second process would only
    compete for the same account. Otherwise a one-shot is launched: it runs this task and
    exits, rather than draining a 3,000-task queue on somebody's behalf.
    """
    workers = {w["session_name"]: w for w in pm.get_all_worker_statuses()}
    roster = {a["account_id"]: a for a in accounts.roster()}

    if result.account_id is not None:
        candidates = [roster[result.account_id]] if result.account_id in roster else []
    elif result.channel_id is not None:
        candidates = accounts.for_channel(result.channel_id)
    else:
        # A resolve needs no channel access — any logged-in account can ask Telegram who a
        # handle belongs to. Active accounts only: an inactive one is a decision somebody made.
        candidates = [a for a in roster.values() if a.get("is_active")]

    for account in candidates:
        session = (account.get("session_file") or "").removesuffix(".session")
        if session and (workers.get(session) or {}).get("running"):
            return f"`{session}` is already running and will pick it up within seconds."

    for account in candidates:
        session = (account.get("session_file") or "").removesuffix(".session")
        if not session or not pm.is_session_authorized(session):
            continue
        phone = next((a.get("phone") for a in pm.load_accounts()
                      if a.get("session_name") == session), None)
        ok, message = pm.start_oneshot_worker(session_name=session, run=run,
                                              task_id=result.task_id, phone=phone)
        return message if ok else f"The task is queued, but no worker would start: {message}"

    if not candidates:
        return ("No account can take this yet — none holds read access to the channel. Queue "
                "a join from the Control Center; the task stays queued meanwhile.")
    return ("No account with a logged-in session is available, so nothing was started. The "
            "task stays queued and any worker that comes up will take it.")


# ================================================================================== progress
def render_progress(run):
    """The live panel for whatever is being followed.

    Renders nothing when there is nothing to follow, so the page is unchanged for an analyst
    who has not pressed the button.

    **Three places the launch id can come from, in this order:** the URL, this session, and the
    queue. The URL is what makes a browser reload harmless — a reload is a brand new Streamlit
    session, so anything held only in `st.session_state` is gone while the job it was following
    carries on running, unwatched and unreported. That is the worst shape this page can fail
    in, because nothing anywhere says the work is still happening.
    """
    active = _followed_launch(run)
    if not active:
        _offer_unfinished(run)
        return
    st.markdown(_CSS, unsafe_allow_html=True)
    st.subheader("⏳ What the crawler is doing")
    _progress_fragment(run, active)


def _followed_launch(run):
    """The launch this page is watching, from the URL or from this session.

    The URL wins, and writing it back to session state keeps the two in step so a later
    interaction does not lose it again.
    """
    from_url = st.query_params.get(_URL_KEY)
    if from_url:
        current = st.session_state.get(_ACTIVE) or {}
        if current.get("launch_id") != from_url:
            st.session_state[_ACTIVE] = {"launch_id": from_url}
        return st.session_state[_ACTIVE]
    return st.session_state.get(_ACTIVE)


def _offer_unfinished(run):
    """Nothing is being followed — so say whether anything of this analyst's is still running.

    Silence here would be the same claim as "nothing is running", and those are different.
    """
    actor = context.current_actor()
    with deps.launch(run) as (repo, _accounts, _registry, _audit):
        pending = repo.unfinished_launches(getattr(actor, "username", None))
    if not pending:
        return
    st.info(f"You have {len(pending)} investigation"
            f"{'s' if len(pending) > 1 else ''} still running from an earlier visit.")
    for row in pending:
        params = row.get("params") or {}
        target = row.get("target_identifier") or f"channel {row.get('channel_id')}"
        window = fetch_window.from_params(params)
        if st.button(f"Follow: {target} — {window.describe()}",
                     key=f"launch_follow_{row['launch_id']}"):
            st.query_params[_URL_KEY] = row["launch_id"]
            st.session_state[_ACTIVE] = {"launch_id": row["launch_id"]}
            st.rerun()


# A comment, not a function: nothing may be defined directly above a decorated `def`, because
# Python attaches the decorator to whichever `def` follows it and the intended target silently
# loses it. See `tests/test_no_cached_widgets.py`, which was written after exactly that.
@st.fragment(run_every=2)
def _progress_fragment(run, active):
    """Re-read the queue every two seconds and draw where the job is.

    A fragment rather than a whole-page refresh: the case file above it is expensive to
    rebuild, and rebuilding it twice a second while a fetch runs would make the page slower
    the more closely somebody watched it.
    """
    with deps.launch(run) as (repo, accounts, _registry, _audit):
        chain = repo.chain(active["launch_id"])
        roster = accounts.roster()
        # Attached per row rather than looked up in the renderer: a chain holds at most three
        # tasks and usually one channel, so this is one query, and `_waiting_reason` stays a
        # pure function of what it is handed.
        readers = {}
        for task in chain:
            cid = task.get("channel_id")
            if cid is not None and cid not in readers:
                readers[cid] = [a["account_id"] for a in accounts.for_channel(cid)]
            task["_readers"] = readers.get(cid)
            # Whether this resolve is an invite check, which is what decides whether the
            # stricter budget applies. Read from the recorded kind rather than guessed from
            # the string: a 16-character invite hash is sixteen alphanumerics beginning with a
            # letter, which is also exactly what an ordinary username looks like.
            task["_is_invite"] = (task.get("task_type") == "RESOLVE_ENTITY"
                                  and repo.is_invite(task.get("target_identifier")))

    if not chain:
        st.info("The task is no longer in the queue. It may have been cleared.")
        return

    now = datetime.now(timezone.utc)
    finished = True
    for task in chain:
        state = progress_policy.of(task, now=now)
        finished = finished and state.is_finished
        _render_task(task, state, run=run, now=now, roster=roster)

    if finished:
        _render_finished(chain)
    else:
        st.caption("Refreshing every 2 seconds.")


def _waiting_reason(task, roster):
    """Why a PENDING task is not moving, or "" when it is simply queued behind other work.

    The rule is `domain/policy/waiting.py`, shared with the API: an analyst polling the launch
    over HTTP has to be told the same thing this panel tells them, and "queued" is exactly the
    unhelpful answer the policy exists to replace.
    """
    return waiting.reason_for(task, crawl_budget.with_caps(roster),
                              readers=task.get("_readers"),
                              is_invite=bool(task.get("_is_invite"))).message


def _render_task(task, state, *, run, now, roster=()):
    """One queue row: what it is, where it is, and who is running it."""
    kind = task.get("task_type", "")
    heading = {"RESOLVE_ENTITY": "1 · Identify the channel",
               "JOIN_CHANNEL": "2 · Join it",
               "FETCH_HISTORY": "3 · Read the messages",
               "RECHECK_STATUS": "· Check it is still up"}.get(kind, kind)
    st.markdown(f"**{heading}** — task `{task['task_id']}`")
    st.markdown(_stage_pills(state), unsafe_allow_html=True)

    fraction = state.fraction
    if fraction is not None:
        st.progress(fraction, text=state.describe())
    else:
        st.write(state.describe())

    waiting = _waiting_reason(task, roster)
    if waiting:
        st.info(waiting.strip())

    stalled = progress_policy.is_stalled(state, now=now)
    if stalled and not state.is_finished:
        age = int(state.age_seconds) if state.age_seconds is not None else None
        st.warning(
            (f"No word from this task for {age // 60} min {age % 60} s. "
             if age is not None else "This task has never reported. ")
            + "The worker may have stopped. The queue releases an abandoned claim by itself, "
              "and the task then returns to the front of the queue.")

    if state.stage == progress_policy.FAILED and task.get("last_error"):
        st.error(f"Failed: {task['last_error']}")

    if kind == "FETCH_HISTORY" and (task.get("status") or "").upper() == "CLAIMED":
        params = task.get("params") or {}
        if params.get("stop_requested"):
            by = params.get("stop_requested_by")
            st.caption("Stopping" + (f" — requested by {by}" if by else "") +
                       ". Finishing the current batch, then moving on to the next task.")
        elif st.button("Stop reading", key=f"launch_stop_{task['task_id']}"):
            _stop_task(run, task["task_id"])

    who = (task.get("params") or {}).get("account_label")
    bits = []
    if who:
        bits.append(f"pinned to **{who}**")
    if task.get("assigned_to"):
        bits.append(f"claimed by account `{task['assigned_to']}`")
    if task.get("retry_count"):
        bits.append(f"{task['retry_count']} retries")
    if bits:
        st.caption(" · ".join(bits))


def _stop_task(run, task_id):
    """Ask a running fetch to finish early, showing a refusal as a message, not a traceback."""
    try:
        with deps.launch(run) as (repo, _accounts, _registry, audit):
            queue_actions.stop_task(context.current_actor(), run, task_id,
                                     reason="stopped from the progress panel",
                                     tasks=repo, audit=audit)
    except (NotAuthorized, QueueActionError) as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - a queue edit must not be a traceback
        st.error(f"Could not stop the task: {exc}")
        return
    st.rerun()


def _render_finished(chain):
    """What to do next, once nothing is moving.

    The clear button matters more than it looks: without it the fragment keeps polling a job
    that ended, and the panel stays on screen for the rest of the session claiming the analyst
    is waiting for something.
    """
    fetched = next((t for t in chain if t.get("task_type") == "FETCH_HISTORY"), None)
    failed = [t for t in chain if (t.get("status") or "") == "FAILED"]

    # A step that finished *deliberately* without producing work, and said why. An invite that
    # needs an admin's approval is the case that matters: the resolve succeeds, queues nothing,
    # and the panel would otherwise show "Finished" against zero messages.
    settled = [t for t in chain
               if (t.get("progress") or {}).get("note", "").startswith("invite not followed")]

    if failed:
        st.error("This investigation stopped before it finished. The reason is above.")
    elif settled:
        note = (settled[0].get("progress") or {}).get("note", "")
        st.warning(
            f"Nothing was read. {note[0].upper()}{note[1:]}. The crawler's own account is not "
            f"a member — an account you joined with in the Telegram app is a different account "
            f"and cannot lend its membership, because Telegram issues the access key per "
            f"account. Have a crawler account approved into the channel, then read it by its "
            f"@handle or channel id.")
    elif fetched is not None and (fetched.get("status") or "") == "DONE":
        window = fetch_window.from_params(fetched.get("params") or {})
        st.success(f"Finished. {window.describe()}.")
        if window.is_narrowed:
            st.info("This was a narrowed read, so the risk score was left as it was. Press "
                    "**Re-scan stored messages** to fold the new messages into it from the "
                    "channel's full stored history.")
    else:
        st.info("Nothing further is queued for this launch.")

    if st.button("Clear this panel", key="launch_clear"):
        st.session_state.pop(_ACTIVE, None)
        # The URL as well. Left in place it would be read straight back by `_followed_launch`
        # on the very next rerun, and the button would look broken.
        if _URL_KEY in st.query_params:
            del st.query_params[_URL_KEY]
        st.rerun(scope="app")


def _stage_pills(state):
    """The stages as a row of pills, with the current one lit.

    A stage the task never reached is not marked done. A resolve that goes straight to the
    fetch skips `joining`, and drawing that as completed would say a join happened.
    """
    reached = state.index
    pills = []
    for position, stage in enumerate(progress_policy.STAGES):
        if state.stage == progress_policy.FAILED:
            css = "stage-bad" if position == 0 else "stage"
        elif reached is None:
            css = "stage"
        elif position < reached:
            css = "stage-past"
        elif position == reached:
            css = "stage-now"
        else:
            css = "stage"
        pills.append(f'<span class="stage {css}">{progress_policy.STAGE_LABEL[stage]}</span>')
    if state.stage == progress_policy.FAILED:
        pills.append('<span class="stage stage-bad">Failed</span>')
    return f'<div class="stage-row">{"".join(pills)}</div>'


def _at_midnight(value):
    """A date from a widget as a UTC datetime, or None.

    UTC because Telegram timestamps in UTC. Left naive, this would be read against the
    crawler box's zone — IST, five and a half hours out — so a "since yesterday" fetch would
    quietly start in the middle of the previous morning.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)


__all__ = ["render", "render_progress"]
