"""
Control Center — the single operational cockpit for the crawl.

Tabs:
  • Overview          — live pipeline status, queue breakdown, entity/risk stats, activity feed.
  • Workers & Accounts — start/stop a background worker per account, session + health status, logs.
  • Queue             — retry failed / clear pending tasks, recent-task table.
  • Seeds & Targets   — add new seed channels, view the current seed list.
  • Tuning            — edit crawl knobs (applied to newly started workers).

This page controls the *operation*; the analytics dashboard is `views/dashboard.py` and the
per-channel case file is `views/investigation.py`. Admin-only — it is left out of an
analyst's navigation, and each destructive action is separately guarded in its use case.
"""

import hashlib
import html
import io
import zipfile
from datetime import datetime, timezone

import streamlit as st

import config
import process_manager as pm
import rescore_channels
import account_manager as am

from crawler.adapters.runs import RunLifecycle
from crawler.adapters.settings import RuntimeOverrides
from crawler.application import (
    crawl_settings,
    ocr_rescore,
    ocr_service,
    queue_admin,
    reclassify,
    run_admin,
    telegram_accounts,
    worker_control,
)
from crawler.domain.policy import claims, crawl_limits
from crawler.domain.policy.ocr_queue import OcrQueueError
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.streamlit import context, deps, paths

# These were `Path(__file__).parent.parent`, which resolved to the repo root only while this
# file lived in pages/. Moving it would have silently repointed seeds.txt and outputs/ at
# crawler/presentation/. Sourced from `paths` now so relocating a view cannot do that again.
WORKSPACE_DIR = paths.WORKSPACE_DIR
OUTPUTS_DIR = paths.OUTPUTS_DIR




# Same file config.py overlays at import; defined locally so the page does not depend
# on a possibly-stale cached `config` module inside a long-running Streamlit process.
RUNTIME_OVERRIDES_FILE = paths.RUNTIME_OVERRIDES_FILE

_CSS = """
<style>
    .main .block-container {
        padding-top: 1.2rem;
        padding-bottom: 2rem;
        max-width: 96%;
    }
    h1, h2, h3, h4, h5, h6 {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
        color: #f1f5f9;
        font-weight: 600;
    }

    /* Metric Cards */
    div[data-testid="stMetricValue"] {
        font-size: 1.6rem !important;
        font-weight: 600 !important;
        color: #f8fafc !important;
    }
    div[data-testid="stMetricLabel"] {
        font-size: 0.85rem !important;
        color: #94a3b8 !important;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    .stMetric {
        background-color: #1e293b;
        border: 1px solid #334155;
        padding: 10px 14px;
        border-radius: 6px;
    }

    /* Status Banner */
    .crawl-status-banner {
        padding: 16px 24px;
        border-radius: 8px;
        margin-bottom: 16px;
        display: flex;
        align-items: center;
        gap: 12px;
        font-size: 1.1rem;
        font-weight: 600;
    }
    .crawl-active {
        background: linear-gradient(135deg, #064e3b 0%, #0f172a 100%);
        border: 1px solid #10b981;
        color: #6ee7b7;
    }
    .crawl-idle {
        background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
        border: 1px solid #475569;
        color: #94a3b8;
    }

    /* Activity Feed */
    .activity-item {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-left: 3px solid #3b82f6;
        padding: 10px 14px;
        margin-bottom: 8px;
        border-radius: 4px;
        font-size: 0.88rem;
    }
    .activity-item.resolve { border-left-color: #8b5cf6; }
    .activity-item.fetch { border-left-color: #3b82f6; }
    .activity-item.join { border-left-color: #f59e0b; }
    .activity-item.failed { border-left-color: #ef4444; }

    .activity-meta {
        color: #64748b;
        font-size: 0.78rem;
        font-family: monospace;
    }
    .activity-label {
        color: #e2e8f0;
        font-weight: 500;
    }

    /* Progress bar container */
    .funnel-bar {
        display: flex;
        height: 32px;
        border-radius: 6px;
        overflow: hidden;
        margin-bottom: 8px;
        border: 1px solid #334155;
    }
    .funnel-segment {
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 0.75rem;
        font-weight: 600;
        color: #f8fafc;
        transition: width 0.5s ease;
    }

    /* Entity stat cards */
    .entity-stat {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 6px;
        padding: 12px 16px;
        text-align: center;
    }
    .entity-stat .count {
        font-size: 1.8rem;
        font-weight: 700;
        color: #f8fafc;
    }
    .entity-stat .label {
        font-size: 0.8rem;
        color: #94a3b8;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }

    /* Worker cards */
    .worker-card {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 14px 18px;
        margin-bottom: 6px;
    }
    .badge {
        display: inline-block;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.03em;
    }
    .badge-run { background: #064e3b; color: #6ee7b7; border: 1px solid #10b981; }
    .badge-stop { background: #1e293b; color: #94a3b8; border: 1px solid #475569; }
    .badge-ok { background: #172554; color: #93c5fd; border: 1px solid #3b82f6; }
    .badge-warn { background: #451a03; color: #fdba74; border: 1px solid #f59e0b; }
</style>
"""


@st.cache_data(ttl=3)
def load_crawl_stats(run):
    """Load all crawl monitoring data from PostgreSQL for the given run (cache key)."""
    with deps.crawl_stats(run) as repo:
        return repo.snapshot()


# ----------------------------------------------------------------------------- Overview tab

def render_overview(data, any_worker_running):
    ch = data["channel_stats"]
    ts = data["task_stats"]
    ents = data["entity_counts"]
    risk = data["risk_dist"]

    pending_tasks = ts.get("PENDING", 0)
    active_tasks_count = len(data["active_tasks"])
    # A running worker process decides this, never the CLAIMED count. The two used to be
    # combined with `or`, so a claim left behind by a dead worker reported an active crawl
    # indefinitely — the banner read "CRAWL IN PROGRESS — 6 task(s) executing" for eight days
    # with nothing running. Claims are still shown, as claims rather than as evidence of life.
    is_active = claims.crawl_is_running(any_worker_running, active_tasks_count)

    if is_active:
        st.markdown(f"""
        <div class="crawl-status-banner crawl-active">
            <span style="font-size: 1.5rem;">⚡</span>
            CRAWL IN PROGRESS — {active_tasks_count} task(s) executing, {pending_tasks} queued
        </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown(f"""
        <div class="crawl-status-banner crawl-idle">
            <span style="font-size: 1.5rem;">💤</span>
            IDLE — No worker running. {pending_tasks} task(s) queued.
        </div>
        """, unsafe_allow_html=True)
        if active_tasks_count:
            st.caption(f"{active_tasks_count} task(s) are still marked as claimed by a worker "
                       f"that is no longer running. They are released automatically after "
                       f"{claims.LEASE_SECONDS // 3600}h and picked up by the next worker — "
                       f"until then their channels cannot be re-queued.")

    total_channels = sum(ch.values())
    done_channels = ch.get("DONE", 0)
    discovered_channels = ch.get("DISCOVERED", 0)
    total_tasks = sum(ts.values())
    done_tasks = ts.get("DONE", 0)
    failed_tasks = ts.get("FAILED", 0)

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total Channels", total_channels)
    c2.metric("Crawled", done_channels)
    c3.metric("Discovered (Pending)", discovered_channels)
    c4.metric("Total Tasks", total_tasks)
    c5.metric("Tasks Done", done_tasks)
    c6.metric("Tasks Failed", failed_tasks)

    st.divider()

    left_col, right_col = st.columns([3, 2])

    with left_col:
        st.subheader("Channel Discovery Funnel")
        if total_channels > 0:
            done_pct = (done_channels / total_channels) * 100
            disc_pct = (discovered_channels / total_channels) * 100
            other_pct = 100 - done_pct - disc_pct
            st.markdown(f"""
            <div class="funnel-bar">
                <div class="funnel-segment" style="width: {done_pct}%; background-color: #1d4ed8;">
                    {done_channels} Done
                </div>
                <div class="funnel-segment" style="width: {disc_pct}%; background-color: #b45309;">
                    {discovered_channels} Queued
                </div>
                {"" if other_pct <= 0 else f'<div class="funnel-segment" style="width: {other_pct}%; background-color: #475569;">{total_channels - done_channels - discovered_channels} Other</div>'}
            </div>
            """, unsafe_allow_html=True)
            st.caption(f"Crawl Completion: **{done_pct:.1f}%** ({done_channels}/{total_channels} channels)")
        else:
            st.info("No channels discovered yet. Start a worker to begin.")

        st.subheader("Task Queue Breakdown")
        task_types = data["task_type_stats"]
        if task_types:
            table_rows = []
            for tt, statuses in sorted(task_types.items()):
                table_rows.append({
                    "Task Type": tt,
                    "Total": sum(statuses.values()),
                    "Pending": statuses.get("PENDING", 0),
                    "Running": statuses.get("CLAIMED", 0),
                    "Done": statuses.get("DONE", 0),
                    "Failed": statuses.get("FAILED", 0),
                    "Blocked": statuses.get("BLOCKED", 0),
                })
            st.dataframe(table_rows, use_container_width=True, hide_index=True)
        else:
            st.info("No tasks in the queue yet.")

    with right_col:
        st.subheader("Extracted Entities")
        cards = [
            (f"{ents['messages']:,}", "Messages", None),
            (f"{ents['edges']:,}", "Graph Edges", None),
            (f"{ents['urls']:,}", "URLs", None),
            (f"{ents['domains']:,}", "Domains", None),
            (f"{ents['wallets']:,}", "Crypto Wallets", "#fde68a"),
            (f"{ents['emails']:,}", "Emails", "#93c5fd"),
            (f"{ents['phones']:,}", "Phone Numbers", "#93c5fd"),
            (f"{ents['bots']:,}", "Bots", "#c4b5fd"),
        ]
        for i in range(0, len(cards), 2):
            cols = st.columns(2)
            for col, (count, label, color) in zip(cols, cards[i:i + 2]):
                color_style = f' style="color: {color};"' if color else ""
                col.markdown(f"""
                <div class="entity-stat">
                    <div class="count"{color_style}>{count}</div>
                    <div class="label">{label}</div>
                </div>
                """, unsafe_allow_html=True)

        st.subheader("Risk Distribution")
        if (risk["high_risk"] + risk["med_risk"] + risk["low_risk"]) > 0:
            r1, r2, r3 = st.columns(3)
            r1.metric("🔴 High Risk", risk["high_risk"])
            r2.metric("🟡 Medium Risk", risk["med_risk"])
            r3.metric("🟢 Low Risk", risk["low_risk"])
        else:
            st.caption("No classified channels yet.")

    st.divider()

    st.subheader("🔄 Currently Executing")
    if data["active_tasks"]:
        for task in data["active_tasks"]:
            ch_label = task.get("title") or f"Channel {task['channel_id']}" if task["channel_id"] else "Discovery"
            elapsed = ""
            if task.get("started_at"):
                try:
                    started = task["started_at"]
                    if started.tzinfo is None:
                        started = started.replace(tzinfo=timezone.utc)
                    delta = datetime.now(timezone.utc) - started
                    elapsed = f" | Elapsed: {delta.seconds}s"
                except Exception:
                    pass
            st.markdown(f"""
            <div class="activity-item" style="border-left-color: #10b981;">
                <div class="activity-label">⚡ {task['task_type']} → {ch_label}</div>
                <div class="activity-meta">
                    Task #{task['task_id']} | Target: {task.get('target_identifier') or 'N/A'}{elapsed}
                </div>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.info("No tasks are currently executing.")

    st.subheader("📜 Recent Activity Feed")
    if data["recent_tasks"]:
        for task in data["recent_tasks"]:
            tt = task["task_type"]
            status = task["status"]
            ch_label = task.get("title") or task.get("target_identifier") or f"Channel {task['channel_id']}" if task.get("channel_id") else task.get("target_identifier") or "Unknown"

            if status == "DONE":
                icon, css_class = "✅", ("fetch" if tt == "FETCH_HISTORY" else "resolve")
            elif status == "FAILED":
                icon, css_class = "❌", "failed"
            elif status == "CLAIMED":
                icon, css_class = "⚡", "fetch"
            elif status == "BLOCKED":
                icon, css_class = "🚫", "failed"
            else:
                icon, css_class = "⏳", "resolve"

            time_str = ""
            if task.get("finished_at"):
                time_str = task["finished_at"].strftime("%H:%M:%S")
            elif task.get("started_at"):
                time_str = task["started_at"].strftime("%H:%M:%S")

            retries = f" | Retries: {task['retry_count']}" if task.get("retry_count", 0) > 0 else ""
            # The feed's whole job is telling you what just happened. A red ❌ with no reason
            # makes you open a terminal to find out, which is what this column exists to stop.
            why = f" | {html.escape(str(task['last_error'])[:120])}" if task.get("last_error") else ""
            st.markdown(f"""
            <div class="activity-item {css_class}">
                <div class="activity-label">{icon} {tt} → {ch_label}</div>
                <div class="activity-meta">
                    {status} | Task #{task['task_id']} | {time_str}{retries}{why}
                </div>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.info("No task activity recorded yet.")


# ----------------------------------------------------------------------------- Runs

# The _create_run / _reset_run / _delete_run / _clone_run helpers that used to live here
# moved to crawler.adapters.runs.RunLifecycle — a run spans a Postgres schema and an
# outputs/ folder, so the orchestration is adapter work — and are reached through
# crawler.application.run_admin, which checks the actor and audits the result.

def render_run_bar(picked, actor):
    """Dataset stats, and the one lifecycle control left. Returns the dataset.

    Create, clone, delete and set-default are gone along with the sidebar picker. With a
    single dataset they had nothing to act on: creating or cloning produced a schema no page
    could display, deleting refused `default` and there was nothing else to delete, and a
    default is not a choice when there is one option.

    The use cases survive in `application/run_admin.py`, guarded and audited. Nothing offers
    them, which is the correct state for an operation that cannot currently be meaningful —
    not a capability removed, a control withdrawn.

    Reset stays. It is the only way to start the corpus over, and an escape hatch that exists
    is better than one improvised against the database at 2am.
    """
    c1, c2, c3 = st.columns(3)
    stats = RunLifecycle(paths.OUTPUTS_DIR).stats(picked)
    c1.metric("Channels", stats["channels"])
    c2.metric("Tasks", f"{stats['tasks']} ({stats['pending']} pend)")
    c3.metric("Bots", stats["bots"])

    with st.expander("⚠️ Reset the dataset"):
        st.markdown(
            "**This empties every table** — channels, messages, evidence, tasks. It cannot be "
            "undone from here and no backup is taken.")
        st.caption("Messages from channels Telegram has since banned cannot be re-fetched at "
                   "any price, so this is not a corpus that can be rebuilt by crawling again. "
                   "Take a pg_dump first.")
        confirm_reset = st.checkbox("I understand this destroys the corpus",
                                    key="confirm_reset_run")
        if st.button("🧹 Reset data", disabled=not confirm_reset):
            n = _run_admin_action(
                lambda runs, audit_log: run_admin.reset_run(
                    actor, picked, runs=runs, audit=audit_log),
                "Reset failed")
            if n is not None:
                st.success(f"Reset ({n} tables emptied).")
                st.cache_data.clear(); st.rerun()

    return picked


def _run_admin_action(call, failure_label):
    """Invoke a run_admin use case with a RunLifecycle and an audit log.

    Returns the use case's result, or None if it was refused or failed — the caller reports
    success so it can word the message itself.
    """
    try:
        with deps.audit() as audit_log:
            return call(RunLifecycle(paths.OUTPUTS_DIR), audit_log)
    except NotAuthorized as exc:
        st.error(str(exc))
    except run_admin.RunAdminError as exc:
        st.error(str(exc))
    except Exception as exc:  # noqa: BLE001
        st.error(f"{failure_label}: {exc}")
    return None


# ----------------------------------------------------------------------------- Workers tab

def _fmt_uptime(seconds):
    if seconds is None:
        return "—"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def _reset_acct_wizard():
    for k in ("acct_stage", "acct_new"):
        st.session_state.pop(k, None)


@st.cache_data(ttl=120, show_spinner=False)
def real_auth_status(session_name, worker_running):
    """Is this session *actually* logged in — not merely "the .session file exists"?

    pm.is_session_authorized only stats the file, so a number Telegram has logged out still
    reads as authorized; the worker then dies on the login prompt and its tasks sit PENDING
    with no visible cause. This asks Telegram.

    Cached for two minutes because it opens a real connection, and skipped entirely when a
    worker is live for the session: that worker proves authorization, and opening a second
    client against the same SQLite session file risks a lock conflict.
    """
    if worker_running:
        return True
    if not pm.is_session_authorized(session_name):
        return False        # no session file at all — no point dialling Telegram
    return am.is_authorized(session_name)


def _relogin_key(session_name, suffix):
    return f"relogin_{suffix}_{session_name}"


class _GuardedAccounts:
    """`account_manager`, with every mutating call routed through the guarded use cases.

    Deliberately mirrors account_manager's method names and return shapes so the multi-step
    login stage machine below is untouched — only *who* is allowed to drive it changes. That
    flow holds a connected Telethon client in a background thread between Streamlit reruns
    and is the last thing worth restructuring for tidiness.

    A refusal is returned as the flow's own error shape (`("error", message)` or
    `(False, message)`) rather than raised, so it surfaces through the error branch each
    caller already has instead of crashing the page.
    """

    def __init__(self, actor, run=None):
        self._actor = actor
        self._run = run

    def send_login_code(self, session_name, phone, api_id=None, api_hash=None):
        return self._status(lambda audit_log: telegram_accounts.begin_login(
            self._actor, session_name, phone, accounts=am,
            api_id=api_id, api_hash=api_hash, audit=audit_log))

    def submit_login_code(self, session_name, code):
        return self._status(lambda audit_log: telegram_accounts.complete_login(
            self._actor, session_name, code, accounts=am, audit=audit_log))

    def submit_2fa_password(self, session_name, password):
        return self._status(lambda audit_log: telegram_accounts.complete_2fa(
            self._actor, session_name, password, accounts=am, audit=audit_log))

    def cancel_login(self, session_name):
        try:
            with deps.audit() as audit_log:
                telegram_accounts.cancel_login(self._actor, session_name, accounts=am,
                                               audit=audit_log)
        except Exception as exc:  # noqa: BLE001
            # Cancelling is cleanup. Reporting a failure here would leave the operator
            # stuck in a stage they were trying to leave.
            st.warning(f"Could not cancel cleanly: {exc}")

    def add_account(self, name, phone, session_name, api_id=None, api_hash=None,
                    resolves_per_hour=None):
        return self._ok(lambda audit_log: telegram_accounts.save_account(
            self._actor, name, phone, session_name, accounts=am, api_id=api_id,
            api_hash=api_hash, resolves_per_hour=resolves_per_hour, audit=audit_log))

    def remove_account(self, session_name, delete_session_file=False):
        """Both rosters, not just accounts.json.

        The page lists the union of the two and they disagree, so removing from the file
        alone did nothing for an account only the database knew — and said "removed".
        """
        if self._run is None:
            return self._ok(lambda audit_log: telegram_accounts.remove_account(
                self._actor, session_name, accounts=am,
                delete_session_file=delete_session_file, audit=audit_log))
        with deps.accounts(self._run) as crawler_accounts:
            return self._ok(lambda audit_log: telegram_accounts.remove_account(
                self._actor, session_name, accounts=am,
                crawler_accounts=crawler_accounts,
                delete_session_file=delete_session_file, audit=audit_log))

    def set_rate_limit(self, session_name, resolves_per_hour):
        return self._ok(lambda audit_log: telegram_accounts.set_rate_limit(
            self._actor, session_name, resolves_per_hour, accounts=am, audit=audit_log))

    # -------------------------------------------------------------------- internals
    def _status(self, call):
        """For the login steps, which return ('already'|'code_sent'|'ok'|'need_2fa'|'error', msg)."""
        try:
            with deps.audit() as audit_log:
                return call(audit_log)
        except (NotAuthorized, telegram_accounts.TelegramAccountError) as exc:
            return "error", str(exc)
        except Exception as exc:  # noqa: BLE001
            return "error", f"Telegram login failed: {exc}"

    def _ok(self, call):
        """For the roster operations, which return (ok, msg)."""
        try:
            with deps.audit() as audit_log:
                return call(audit_log)
        except (NotAuthorized, telegram_accounts.TelegramAccountError) as exc:
            return False, str(exc)
        except Exception as exc:  # noqa: BLE001
            return False, f"Failed: {exc}"


def render_relogin(session_name, phone, account, tg):
    """Inline OTP login for a number that has been logged out.

    Reuses the same account_manager flow the add-account wizard uses (send_login_code →
    submit_login_code → submit_2fa_password); the pending Telethon client is held by
    account_manager between reruns, so this only drives the steps.
    """
    stage = st.session_state.get(_relogin_key(session_name, "stage"))

    if not stage:
        if st.button("🔑 Log in", key=f"relogin_start_{session_name}",
                     help="Send a login code to this number and sign the session back in"):
            if not phone:
                st.session_state[_relogin_key(session_name, "msg")] = \
                    ("error", "No phone number on file for this account.")
            else:
                status, msg = tg.send_login_code(
                    session_name, phone, account.get("api_id"), account.get("api_hash"))
                if status == "code_sent":
                    st.session_state[_relogin_key(session_name, "stage")] = "code"
                    st.session_state[_relogin_key(session_name, "msg")] = ("info", msg)
                else:
                    # 'already' means Telegram considers it logged in after all — drop the
                    # cached verdict so the badge stops lying.
                    real_auth_status.clear()
                    st.session_state[_relogin_key(session_name, "msg")] = (
                        "success" if status == "already" else "error", msg)
            st.rerun()
        return

    st.markdown(f"**Signing in `{session_name}`** ({phone})")
    st.caption("The code arrives in the Telegram app itself — the 'Telegram' service chat, "
               "not SMS.")
    if stage == "code":
        code = st.text_input("Login code", key=f"relogin_code_{session_name}",
                             placeholder="12345")
        c1, c2 = st.columns([1, 1])
        if c1.button("✅ Sign in", key=f"relogin_submit_{session_name}", disabled=not code):
            status, msg = tg.submit_login_code(session_name, code)
            if status == "ok":
                _clear_relogin(session_name)
                real_auth_status.clear()
                st.session_state[_relogin_key(session_name, "msg")] = ("success", msg)
            elif status == "need_2fa":
                st.session_state[_relogin_key(session_name, "stage")] = "2fa"
                st.session_state[_relogin_key(session_name, "msg")] = ("info", msg)
            else:
                st.session_state[_relogin_key(session_name, "msg")] = ("error", msg)
            st.rerun()
        if c2.button("Cancel", key=f"relogin_cancel_{session_name}"):
            tg.cancel_login(session_name)
            _clear_relogin(session_name)
            st.rerun()

    elif stage == "2fa":
        pwd = st.text_input("Two-factor password", type="password",
                            key=f"relogin_pwd_{session_name}")
        c1, c2 = st.columns([1, 1])
        if c1.button("✅ Complete login", key=f"relogin_2fa_{session_name}", disabled=not pwd):
            status, msg = tg.submit_2fa_password(session_name, pwd)
            if status == "ok":
                _clear_relogin(session_name)
                real_auth_status.clear()
                st.session_state[_relogin_key(session_name, "msg")] = ("success", msg)
            else:
                st.session_state[_relogin_key(session_name, "msg")] = ("error", msg)
            st.rerun()
        if c2.button("Cancel", key=f"relogin_cancel2_{session_name}"):
            tg.cancel_login(session_name)
            _clear_relogin(session_name)
            st.rerun()


def _clear_relogin(session_name):
    for suffix in ("stage",):
        st.session_state.pop(_relogin_key(session_name, suffix), None)


def render_account_manager(tg):
    roster = am.load_accounts_raw()
    with st.expander("➕ Manage numbers (accounts) — add / log in / remove", expanded=not roster):
        st.caption("Add a Telegram number and log in right here. All accounts share the current run's "
                   "queue, so a fresh number continues the same crawl where a flood-locked one left off.")

        stage = st.session_state.get("acct_stage", "idle")
        newacct = st.session_state.get("acct_new", {})

        if stage == "idle":
            c1, c2, c3 = st.columns(3)
            name = c1.text_input("Label", key="am_name", placeholder="acct2")
            phone = c2.text_input("Phone (+country code)", key="am_phone", placeholder="+91...")
            session = c3.text_input("Session name", key="am_session", placeholder="crawler_session2")
            c4, c5, c6 = st.columns([2, 2, 1])
            api_id = c4.text_input("API ID (this number's own)", key="am_apiid", placeholder="e.g. 123456")
            api_hash = c5.text_input("API Hash (this number's own)", key="am_apihash", type="password",
                                     placeholder="from my.telegram.org")
            rph_in = c6.number_input(f"Resolves/hr (blank → {config.RESOLVES_PER_HOUR})", key="am_rph",
                                     min_value=0, max_value=100, value=config.RESOLVES_PER_HOUR, step=1,
                                     help="Per-account cap on username resolutions/hour (the flood-prone op). "
                                          "Set lower for a fresh/risky number, higher for an aged trusted one.")
            st.caption("Give each number its **own** API ID/Hash (my.telegram.org → API Development Tools) so a "
                       "flag on one app can't take the others down with it. Leave both blank to use the shared `.env` default. "
                       "**Resolves/hr** paces each number to its own trust level.")
            aid = api_id.strip() or None
            ah = api_hash.strip() or None
            rph = int(rph_in)
            if st.button("📲 Send login code", disabled=not (phone.strip() and session.strip())):
                status, msg = tg.send_login_code(session.strip(), phone.strip(), aid, ah)
                if status == "already":
                    tg.add_account(name or session, phone, session, aid, ah, resolves_per_hour=rph)
                    st.success(msg + " Added to roster.")
                    st.rerun()
                elif status == "code_sent":
                    st.session_state["acct_stage"] = "code_sent"
                    st.session_state["acct_new"] = {"name": (name or session).strip(),
                                                    "phone": phone.strip(), "session_name": session.strip(),
                                                    "api_id": aid, "api_hash": ah, "resolves_per_hour": rph}
                    st.rerun()
                else:
                    st.error(msg)

        elif stage == "code_sent":
            st.info(f"Logging in **{newacct.get('phone')}** (session `{newacct.get('session_name')}`). "
                    "Enter the code Telegram just sent.")
            code = st.text_input("Login code", key="am_code")
            cc1, cc2 = st.columns([1, 1])
            if cc1.button("✅ Verify code", disabled=not code.strip()):
                status, msg = tg.submit_login_code(newacct["session_name"], code.strip())
                if status == "ok":
                    tg.add_account(newacct["name"], newacct["phone"], newacct["session_name"],
                                   newacct.get("api_id"), newacct.get("api_hash"),
                                   resolves_per_hour=newacct.get("resolves_per_hour"))
                    _reset_acct_wizard()
                    st.success(msg + " Account added.")
                    st.rerun()
                elif status == "need_2fa":
                    st.session_state["acct_stage"] = "need_2fa"
                    st.rerun()
                else:
                    st.error(msg)
            if cc2.button("Cancel", key="am_cancel1"):
                tg.cancel_login(newacct.get("session_name", ""))
                _reset_acct_wizard()
                st.rerun()

        elif stage == "need_2fa":
            st.info("This account has two-factor auth enabled. Enter its password.")
            pwd = st.text_input("2FA password", type="password", key="am_2fa")
            cc1, cc2 = st.columns([1, 1])
            if cc1.button("🔓 Submit password", disabled=not pwd):
                status, msg = tg.submit_2fa_password(newacct["session_name"], pwd)
                if status == "ok":
                    tg.add_account(newacct["name"], newacct["phone"], newacct["session_name"],
                                   newacct.get("api_id"), newacct.get("api_hash"),
                                   resolves_per_hour=newacct.get("resolves_per_hour"))
                    _reset_acct_wizard()
                    st.success(msg + " Account added.")
                    st.rerun()
                else:
                    st.error(msg)
            if cc2.button("Cancel", key="am_cancel2"):
                tg.cancel_login(newacct.get("session_name", ""))
                _reset_acct_wizard()
                st.rerun()

        if roster:
            st.divider()
            head_l, head_r = st.columns([3, 1])
            head_l.caption("Current numbers — status is checked against Telegram, not just "
                           "the presence of a session file.")
            if head_r.button("↻ Re-check logins", key="recheck_auth",
                             help="Ask Telegram whether each session is still signed in"):
                real_auth_status.clear()
                st.rerun()
            hdr = st.columns([3, 2, 3, 2, 1])
            hdr[0].caption("Account"); hdr[1].caption("Phone"); hdr[2].caption("Status")
            hdr[3].caption("Resolves/hr"); hdr[4].caption("")
            live_sessions = {s["session_name"] for s in pm.get_all_worker_statuses()
                             if s.get("running")}
            for a in roster:
                sess = a.get("session_name", "")
                authed = real_auth_status(sess, sess in live_sessions)
                cols = st.columns([3, 2, 3, 2, 1])
                cols[0].write(f"**{a.get('name', sess)}**  \n`{sess}`")
                cols[1].write(a.get("phone", ""))
                with cols[2]:
                    # Status only here; the OTP login lives on the worker card below, so the
                    # flow exists in exactly one place (two copies would collide on widget
                    # keys and split the login state across them).
                    if authed:
                        st.markdown("🟢 authorized")
                    else:
                        st.markdown("🔴 **logged out** — sign in from its worker card below")
                cur_rph = a.get("resolves_per_hour")
                new_rph = cols[3].number_input(
                    "rph", key=f"rph_{sess}", min_value=0, max_value=100, step=1,
                    value=int(cur_rph) if cur_rph is not None else config.RESOLVES_PER_HOUR,
                    label_visibility="collapsed",
                    help=f"Blank/default = global {config.RESOLVES_PER_HOUR}/hr. Applies to this number's next start.")
                if int(new_rph) != (int(cur_rph) if cur_rph is not None else config.RESOLVES_PER_HOUR):
                    if cols[3].button("save", key=f"saverph_{sess}"):
                        tg.set_rate_limit(sess, int(new_rph))
                        st.rerun()
                if cols[4].button("🗑", key=f"rm_{sess}", help="Remove from roster (keeps session file)"):
                    tg.remove_account(sess)
                    st.rerun()


def _configured_rph(session_name):
    """The resolve cap this account is set to use on its next start."""
    for account in am.load_accounts_raw():
        if account.get("session_name") == session_name:
            value = account.get("resolves_per_hour")
            if value is not None:
                try:
                    return int(value)
                except (TypeError, ValueError):
                    break
            break
    return int(config.RESOLVES_PER_HOUR)


def _budget_lines(st_info, running):
    """(inline text, warning or "") describing a live worker's effective resolve budget.

    Returns the warning separately so a drift between the running process and the saved
    setting is stated outright rather than left for someone to spot in two small numbers.
    """
    if not running:
        return "", ""
    runtime = st_info.get("runtime") or {}
    effective = runtime.get("resolves_per_hour")
    if effective is None:
        # A worker started before this file existed. Say so rather than showing the
        # configured value as though it were confirmed.
        return " · budget: unknown (started before this was recorded)", ""

    invite = runtime.get("invite_checks_per_hour")
    invite_txt = f", invites {invite}/hr" if invite is not None else ""
    line = f" · budget: {effective}/hr{invite_txt}"

    configured = _configured_rph(st_info["session_name"])
    if int(effective) != configured:
        return line, (
            f"This worker is running at **{effective}/hr** but the roster now says "
            f"**{configured}/hr**. The cap is read once at startup — restart it to apply.")
    return line, ""


def _worker_action(call):
    """Run a worker_control use case and report each result.

    Accepts both result shapes process_manager uses — (ok, message) from the single-worker
    commands and (name, ok, message) from start_all/stop_all — by reading from the end.
    """
    try:
        with deps.audit() as audit_log:
            results = call(audit_log)
    except NotAuthorized as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Worker command failed: {exc}")
        return

    if not results:
        st.info("No workers matched — nothing to do.")
        return
    for result in results:
        ok, message = result[-2], result[-1]
        (st.success if ok else st.warning)(message)
    st.rerun()


def render_workers(worker_statuses, selected_run, actor):
    st.subheader("Workers & Accounts")

    tg = _GuardedAccounts(actor, selected_run)
    render_account_manager(tg)

    ca, cb, _ = st.columns([1, 1, 3])
    with ca:
        if st.button("▶ Start all", use_container_width=True):
            _worker_action(lambda audit_log: worker_control.start_all_workers(
                actor, selected_run, workers=pm, audit=audit_log))
    with cb:
        if st.button("⏹ Stop all", use_container_width=True):
            _worker_action(lambda audit_log: worker_control.stop_all_workers(
                actor, workers=pm, audit=audit_log))

    # DB-side account health, keyed by session_file for joining to the roster. Read against
    # the selected run explicitly: this was db_pg.get_accounts_health(), which opened its
    # own connection with no run and so reported whichever run the global happened to hold.
    try:
        with deps.accounts(selected_run) as account_repo:
            health_by_session = {h.get("session_file"): h for h in account_repo.health()}
    except Exception as e:
        health_by_session = {}
        st.warning(f"Could not load account health for run '{selected_run}': {e}")

    for st_info in worker_statuses:
        session_name = st_info["session_name"]
        running = st_info["running"]
        health = health_by_session.get(session_name, {})

        with st.container():
            st.markdown('<div class="worker-card">', unsafe_allow_html=True)
            head, ctrl = st.columns([3, 1])
            with head:
                run_badge = ('<span class="badge badge-run">● RUNNING</span>' if running
                             else '<span class="badge badge-stop">○ STOPPED</span>')
                # Real check, not "the file is there" — a logged-out session otherwise reads
                # as OK right up until the worker dies on the login prompt.
                authed = real_auth_status(session_name, running)
                auth_badge = ('<span class="badge badge-ok">SESSION OK</span>' if authed
                              else '<span class="badge badge-warn">LOGGED OUT</span>')

                flood_badge = ""
                flood_until = health.get("flood_until")
                if flood_until and flood_until > datetime.now():
                    flood_badge = f'<span class="badge badge-warn">FLOOD until {flood_until.strftime("%H:%M")}</span>'

                # Bound-run badge: warn if a live worker is writing to a different run than
                # the one currently selected/viewed (its writes stay in its own run — no bleed).
                bound_run = st_info.get("run")
                run_tag = ""
                if running and bound_run:
                    cls = "badge-ok" if bound_run == selected_run else "badge-warn"
                    run_tag = f'<span class="badge {cls}">run: {bound_run}</span>'

                pid_line = f"PID {st_info['pid']} · up {_fmt_uptime(st_info['uptime'])}" if running else "not running"
                db_status = health.get("status") or "unknown"

                # The budget the live process is actually using. The cap is read once at
                # startup, so an edit in the Account Manager above applies to the *next*
                # start — without showing both, a worker on a stale budget is indistinguishable
                # from one running the configured value, and the difference is only findable
                # by reading the log.
                budget_line, budget_warning = _budget_lines(st_info, running)

                st.markdown(f"""
                    <div style="font-size:1.05rem; font-weight:600; color:#f1f5f9;">
                        🧩 {st_info.get('name', session_name)} &nbsp; {run_badge} {auth_badge} {run_tag} {flood_badge}
                    </div>
                    <div class="activity-meta" style="margin-top:4px;">
                        session: {session_name} · {pid_line} · health: {db_status}{budget_line}
                    </div>
                """, unsafe_allow_html=True)
                if budget_warning:
                    st.info(budget_warning, icon="♻️")
                if running and bound_run and bound_run != selected_run:
                    st.warning(f"This worker is writing to run **`{bound_run}`**, not the selected **`{selected_run}`**. "
                               "Stop it and restart under the selected run if that's not intended.", icon="⚠️")
            with ctrl:
                if running:
                    if st.button("⏹ Stop", key=f"stop_{session_name}", use_container_width=True):
                        _worker_action(lambda audit_log: [worker_control.stop_worker(
                            actor, session_name, workers=pm, audit=audit_log)])
                else:
                    if st.button("▶ Start", key=f"start_{session_name}",
                                 use_container_width=True, disabled=not authed):
                        phone = st_info.get("phone") or None
                        _worker_action(lambda audit_log: [worker_control.start_worker(
                            actor, session_name, selected_run, workers=pm, phone=phone,
                            audit=audit_log)])
                    if not authed:
                        st.caption("Logged out — sign it back in below.")
                        # Each number has its own api_id/api_hash in the roster; the login
                        # must use that pair, not the shared .env default.
                        acct = next((r for r in am.load_accounts_raw()
                                     if r.get("session_name") == session_name), {})
                        render_relogin(session_name, st_info.get("phone") or acct.get("phone"),
                                       acct, tg)
                        kind, msg = st.session_state.get(
                            _relogin_key(session_name, "msg"), (None, None))
                        if msg:
                            {"success": st.success, "error": st.error}.get(kind, st.info)(msg)
                            st.session_state.pop(_relogin_key(session_name, "msg"), None)

            with st.expander(f"📄 Log tail — {session_name}"):
                if st_info["log_tail"]:
                    st.code("\n".join(st_info["log_tail"]), language="log")
                else:
                    st.caption("No log output yet.")
            st.markdown('</div>', unsafe_allow_html=True)


# ----------------------------------------------------------------------------- Queue tab

def render_queue(actor, run):
    """Queue metrics plus the two queue-wide admin actions.

    Both actions go through the use cases in crawler.application.queue_admin, which check
    the actor and audit the result. They used to be `db_pg` calls that opened their own
    connection with no run — so they operated on whatever the process-wide active-run
    global held, and could hit a run other than the one on screen.
    """
    st.subheader("Task Queue Management")
    st.caption(f"Run **{run}**.")
    try:
        with deps.queue(run) as (queue, _audit):
            queue.ensure_error_columns()
            summary = queue.summary()
            recent_rows = queue.recent(limit=50)
            failure_rows = queue.failures(limit=200)
    except Exception as e:
        st.error(f"Could not load the queue for run '{run}': {e}")
        return

    m = st.columns(5)
    m[0].metric("Pending", summary.get("PENDING", 0))
    m[1].metric("Running", summary.get("CLAIMED", 0))
    m[2].metric("Done", summary.get("DONE", 0))
    m[3].metric("Failed", summary.get("FAILED", 0))
    m[4].metric("Blocked", summary.get("BLOCKED", 0))

    st.divider()
    ca, cb = st.columns(2)
    with ca:
        st.markdown("**Retry failed tasks** — reset every FAILED task back to PENDING.")
        if st.button("♻️ Retry all failed", use_container_width=True):
            _run_queue_action(
                actor, run, queue_admin.retry_failed_tasks,
                lambda n: f"Requeued {n} failed task(s) in '{run}'.")
    with cb:
        st.markdown(f"**Clear pending queue** — delete every PENDING task in `{run}`. "
                    f"Destructive and not undoable: the discovery that produced those "
                    f"targets is not replayed.")
        confirm = st.checkbox("I understand this permanently deletes pending tasks",
                              key="confirm_clear")
        if st.button("🗑️ Clear pending", use_container_width=True, disabled=not confirm):
            _run_queue_action(
                actor, run, queue_admin.clear_pending_queue,
                lambda n: f"Deleted {n} pending task(s) from '{run}'.")

    st.divider()
    st.subheader("Why tasks are not finishing")
    st.caption("Failed tasks, and tasks that keep going back to the queue. **Most of these "
               "are not incidents** — a dead handle, an expired invite or an identifier that "
               "was never a channel is an ordinary outcome and the crawl is right to stop. "
               "The column is here so those can be told apart from a flood wait or a bug "
               "without reading the worker log. Blank means the task failed before the "
               "reason was recorded.")
    if failure_rows:
        st.dataframe(
            [{
                "Task": row["task_id"],
                "Type": row["task_type"],
                "Status": row["status"],
                # A retrying task is not FAILED and would otherwise look like ordinary
                # pending work while failing on a loop.
                "Tries": row.get("retry_count") or 0,
                "Target": row.get("title") or row.get("target_identifier")
                          or (f"channel {row['channel_id']}" if row.get("channel_id") else ""),
                "Why": row.get("last_error") or "",
                "When": row.get("last_error_at"),
            } for row in failure_rows],
            use_container_width=True, hide_index=True,
            column_config={"Why": st.column_config.TextColumn("Why", width="large")})
    else:
        st.success("Nothing failed and nothing is retrying.")

    st.divider()
    st.subheader("Recent Tasks")
    if recent_rows:
        st.dataframe(recent_rows, use_container_width=True, hide_index=True)
    else:
        st.info("No tasks recorded yet.")


def _run_queue_action(actor, run, use_case, message):
    """Invoke a queue use case, reporting a refusal as a message rather than a traceback."""
    try:
        with deps.queue(run) as (tasks, audit_log):
            count = use_case(actor, run, tasks=tasks, audit=audit_log)
    except NotAuthorized as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Failed: {exc}")
        return
    st.success(message(count))
    st.cache_data.clear()
    st.rerun()


# ----------------------------------------------------------------------------- Seeds tab

def render_seeds(actor, run):
    """Points at the Seeds page rather than duplicating it.

    The add form and the bulk paste moved to `views/seeds.py` when seeds became a global
    registry. Keeping a second copy here would have meant two places that add seeds and only
    one that records who added them — and the tab's `seeds.txt` listing was actively
    misleading, since workers stopped reading that file.
    """
    st.subheader("Seeds & Targets")
    st.markdown(
        "Seeds now live on the **🌱 Seeds** page, where they are shared across every run.\n\n"
        "Adding one there tells you whether it has been tried before, who tried it, and what "
        "became of it — none of which `seeds.txt` could record."
    )
    # Deliberately not a `st.page_link`: pages here are registered from callables through
    # `st.Page`, so there is no module path for it to resolve and it raises at render time.
    st.caption("It is in the sidebar, above Control Center.")


# ----------------------------------------------------------------------------- Tuning tab

def render_tuning(selected_run, actor):
    st.subheader("Crawl Tuning")
    st.caption("These knobs are read at worker startup. Saving affects **newly started** workers; "
               "workers already running keep the values they launched with.")

    # From the overrides FILE, not from `config`. config.py applies the file with
    # `globals()[key] = value` at import, so this long-running Streamlit process holds
    # whatever the file said when it started -- and the form redrew with those old numbers
    # after every save, which read as the save having failed.
    live = crawl_limits.effective_values(
        defaults={key: getattr(config, key, None) for key in crawl_limits.TUNABLES},
        overrides=RuntimeOverrides(RUNTIME_OVERRIDES_FILE).load())

    with st.form("tuning_form"):
        messages_per_channel = st.number_input(
            "Messages per channel", min_value=1, max_value=10000,
            value=int(live["MESSAGES_PER_CHANNEL"]), step=50,
            help="How many recent messages to pull per channel per pass.")
        max_channels = st.number_input(
            "Max channels per run", min_value=1, max_value=10000,
            value=int(live["MAX_CHANNELS_PER_RUN"]), step=10,
            help="Safety cap: a worker stops after processing this many channels.")
        rd1, rd2 = st.columns(2)
        request_delay_min = rd1.number_input(
            "Request delay min (s)", min_value=0.0, max_value=60.0,
            value=float(live["REQUEST_DELAY_MIN"]), step=0.5,
            help="Each API call waits a random time in [min, max] seconds — randomising the gap "
                 "makes the request cadence look less robotic.")
        request_delay_max = rd2.number_input(
            "Request delay max (s)", min_value=0.0, max_value=60.0,
            value=float(live["REQUEST_DELAY_MAX"]), step=0.5,
            help="Upper bound of the random per-call wait.")
        resolves_per_hour = st.number_input(
            "Resolves per hour (per account)", min_value=1, max_value=500,
            value=int(live["RESOLVES_PER_HOUR"]), step=1,
            help="Self-imposed cap on username resolutions/account/hour — the flood-prone op. "
                 "When spent, the worker keeps fetching + analysing already-resolved channels. "
                 "Raise it as accounts age; keep it low (~10) for fresh numbers.")
        enforce_niche = st.checkbox(
            "Enforce the niche gate", value=bool(live["ENFORCE_NICHE_FILTER"]),
            help="If on, a discovered channel is queued only when the name gate — a local "
                 "model reading its name — says it is in scope. If off, everything discovered "
                 "is queued, which is for small test crawls only.")

        submitted = st.form_submit_button("💾 Save overrides")
        if submitted:
            # The min/max swap and the range clamping now live in
            # crawler.domain.policy.crawl_limits, so they apply to a hand-edited file too —
            # not only to someone using this form.
            overrides = {
                "MESSAGES_PER_CHANNEL": messages_per_channel,
                "MAX_CHANNELS_PER_RUN": max_channels,
                "REQUEST_DELAY_MIN": request_delay_min,
                "REQUEST_DELAY_MAX": request_delay_max,
                "ENFORCE_NICHE_FILTER": enforce_niche,
                "RESOLVES_PER_HOUR": resolves_per_hour,
            }
            store = RuntimeOverrides(RUNTIME_OVERRIDES_FILE)
            try:
                with deps.audit() as audit_log:
                    cleaned, problems = crawl_settings.save_crawl_tuning(
                        actor, overrides, store=store, audit=audit_log)
            except NotAuthorized as exc:
                st.error(str(exc))
            except OSError as exc:
                st.error(f"Could not write overrides: {exc}")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not save overrides: {exc}")
            else:
                if cleaned:
                    st.success("Saved to runtime_overrides.json. Newly started workers will "
                               "use these values; workers already running keep theirs.")
                for problem in problems:
                    st.warning(problem)

    store = RuntimeOverrides(RUNTIME_OVERRIDES_FILE)
    if store.exists():
        st.caption("Active overrides file:")
        st.code(store.raw(), language="json")

    st.divider()
    st.subheader("Maintenance")
    st.caption("**Re-classify all channels** — re-scores every channel from "
               "already-stored messages using the current classifier. This is a **local** pass: no "
               "Telegram API calls, safe to run any time. Use it to refresh risk scores and rebuild the "
               "tiered evidence shown on the channel dashboard after a classifier change.")
    st.caption("It **overwrites** every channel's risk score and evidence in this run, with "
               "no record of the previous values — so it is audited with the resulting "
               "tier counts.")
    if st.button("Re-classify all channels", key="reclassify_btn"):
        with st.spinner(f"Re-scoring channels in run '{selected_run}'…"):
            try:
                with deps.audit() as audit_log:
                    updated, tiers = reclassify.reclassify_run(
                        actor, selected_run,
                        reclassifier=deps.reclassifier(), audit=audit_log)
            except NotAuthorized as exc:
                st.error(str(exc))
            except Exception as exc:  # noqa: BLE001
                st.error(f"Re-classification failed: {exc}")
            else:
                st.cache_data.clear()
                summary = ", ".join(f"{k}: {v}" for k, v in (tiers or {}).items() if v)
                st.success(f"Re-classified {updated} channel(s). {summary}")


# ----------------------------------------------------------------------------- OCR tab

def render_ocr(actor, selected_run):
    """OCR desktops and the queue they drain.

    Global, not per-run: a blob's OCR text does not depend on which run downloaded it, so this
    tab is not scoped to a dataset at all. Said in the caption, because every
    other tab on this page *is* scoped to the selected run and a reader would reasonably
    assume this one is too.
    """
    st.subheader("OCR desktops")
    st.caption("Images are read on other machines. Each desktop pulls work from a shared "
               "queue, so adding one adds throughput. **This queue is global** — it covers "
               "every run, unlike the rest of this page.")

    try:
        with deps.ocr() as (queue, workers, audit_log):
            status = ocr_service.queue_status(queue=queue)
            roster = ocr_service.list_workers(actor, workers=workers)
    except NotAuthorized as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not read the OCR queue: {exc}")
        st.caption("If media has never been downloaded, the schema may not exist yet — it is "
                   "created the first time a worker stores an image.")
        return

    cols = st.columns(5)
    cols[0].metric("Waiting", status["pending"])
    cols[1].metric("In progress", status["leased"])
    cols[2].metric("Read", status["done"])
    cols[3].metric("Skipped", status["skipped"],
                   help="Thumbnails, video and unrecognised files — stored, never queued.")
    cols[4].metric("Failed", status["failed"],
                   help="Defeated three desktops. Fix the engine, then requeue below.")

    if status["total"] == 0:
        st.info("No images have been downloaded yet. Media capture is controlled by "
                "`DOWNLOAD_MEDIA` and happens during a crawl — Telegram file references "
                "expire, so images cannot be fetched after the fact.")

    _render_worker_roster(actor, roster)
    _render_new_worker(actor)
    st.divider()
    _render_client_download()

    _render_ocr_rescore(actor, selected_run)

    if status["failed"]:
        st.divider()
        if st.button(f"↻ Requeue {status['failed']} failed image(s)", key="ocr_requeue"):
            _ocr_action(lambda queue, workers, audit_log: ocr_service.requeue_failed(
                actor, queue=queue, audit=audit_log), "Could not requeue")


def _client_zip():
    """The desktop client as a zip, built from the repository at request time.

    Built on demand rather than kept as a checked-in artifact so the download can never be a
    stale copy of the client — the API contract lives in this repository too, and a zip built
    last month against an older contract is exactly the kind of thing that produces a desktop
    failing in a way nobody can reproduce.

    Contains no secret. The token is issued separately and pasted in by whoever sets the
    machine up, so the file itself is safe to email or leave on a share.
    """

    source = paths.WORKSPACE_DIR / "ocr_client"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            info = zipfile.ZipInfo.from_file(
                path, arcname=f"crawler-ocr/ocr_client/{path.name}")
            # `ZipFile.write` drops the executable bit, so an unzipped `run.sh` comes out
            # non-executable and the first thing a new desktop does is fail with "Permission
            # denied". Carrying the mode across costs one line and removes a step from the
            # setup instructions that nobody would think to write down. Found by unzipping the
            # download and trying to run it, not by reading the code.
            info.external_attr = (path.stat().st_mode & 0xFFFF) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())
    return buffer.getvalue()

def _render_client_download():
    st.markdown("**Desktop client**")
    st.caption("Unzip on the desktop, then `./ocr_client/run.sh --api https://"
               f"{_server_host()}/ocr --token <token>`. It needs `tesseract-ocr` and "
               "`python3-venv`; everything else installs into a virtualenv beside it.")
    try:
        payload = _client_zip()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not build the client archive: {exc}")
        return

    digest = hashlib.sha256(payload).hexdigest()
    st.download_button("⬇ Download the OCR desktop client (zip)", payload,
                       file_name="crawler-ocr-client.zip", mime="application/zip",
                       key="ocr_client_zip")
    st.caption(f"SHA-256 `{digest}` — check it on the desktop with `sha256sum` before "
               "unzipping if the file travelled via a share or email.")
    st.caption("The server certificate is bundled inside, so the client verifies this server "
               "out of the box and will not talk to anything else. Nothing secret is in the "
               "archive — the token is issued above and entered on the desktop.")


def _server_host():
    """Best guess at the address a desktop should use, for the copy-paste instructions."""
    try:
        return (st.context.headers or {}).get("Host", "").split(":")[0] or "this-server"
    except Exception:  # noqa: BLE001
        return "this-server"


def _render_ocr_rescore(actor, run):
    """Fold newly-read image text into channel scores for the selected run.

    Batched rather than automatic on every result, and the numbers are why: one widely
    reposted creative belongs to as many as 29 channels, and a large channel costs ~760ms to
    rescore, so scoring eagerly would spend seconds of CPU per image to arrive at the answer a
    single pass reaches at the end. Rescoring is idempotent — only the final state matters.

    Scoped to the selected run, unlike the rest of this tab: scores live in a run's schema even
    though the image text does not.

    Goes through `crawler.application.ocr_rescore`, which checks `Action.OCR_RESCORE` — this
    tab used to call `rescore_channels.rescore_stale_ocr` directly with no guard at all,
    unlike the Investigation page's single-channel re-scan.
    """
    st.divider()
    st.markdown("**Apply image text to channel scores**")
    try:
        with deps.channels(run) as repo:
            stale = repo.needing_ocr_rescore()
    except Exception as exc:  # noqa: BLE001
        st.caption(f"Could not check for stale scores: {exc}")
        return

    if not stale:
        st.caption(f"Every channel in `{run}` is scored with the image text read so far.")
        return

    st.info(f"**{len(stale)} channel(s) in `{run}` have image text that has not been scored "
            f"yet.** Their risk scores do not yet reflect what was read from their images.")
    if not st.button(f"↻ Rescore {len(stale)} channel(s)", key="ocr_rescore", type="primary"):
        return

    try:
        with deps.audit() as audit_log:
            total, changed = ocr_rescore.rescore_stale_ocr(
                actor, run, rescorer=rescore_channels.rescore_stale_ocr, audit=audit_log)
    except NotAuthorized as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Rescoring failed: {exc}")
        return

    if not changed:
        st.success(f"Rescored {total} channel(s); no score changed.")
    else:
        st.success(f"Rescored {total} channel(s); {len(changed)} moved.")
        st.dataframe(
            [{"Channel": c[0], "Risk before": c[1], "Risk after": c[3],
              "Was": c[2], "Now": c[4]} for c in changed],
            use_container_width=True, hide_index=True)
    st.cache_data.clear()


def _render_worker_roster(actor, roster):
    st.markdown("**Registered desktops**")
    if not roster:
        st.caption("None yet. Add one below, then run the client on that machine.")
        return

    rows = []
    for w in roster:
        last = w.get("last_seen_at")
        rows.append({
            "Desktop": w["name"],
            "Status": "🟢 active" if w["is_active"] else "⚪ disabled",
            "Last seen": last.strftime("%Y-%m-%d %H:%M") if isinstance(last, datetime) else "never",
            "Claimed": w.get("claimed_total") or 0,
            "Completed": w.get("completed_total") or 0,
            "Address": w.get("last_ip") or "",
            "Added by": w.get("created_by") or "",
        })
    st.dataframe(rows, use_container_width=True, hide_index=True)

    options = {f"{w['name']} ({'active' if w['is_active'] else 'disabled'})": w
               for w in roster}
    pick = st.selectbox("Switch a desktop on or off", list(options),
                        key="ocr_worker_pick", index=None,
                        placeholder="Choose a desktop…")
    if not pick:
        return
    target = options[pick]
    turn_on = not target["is_active"]
    label = "Enable" if turn_on else "Disable"
    st.caption("Disabling stops that machine authenticating on its very next claim — the "
               "token is re-checked every time, never cached.")
    if st.button(f"{label} {target['name']}", key="ocr_worker_toggle"):
        _ocr_action(
            lambda queue, workers, audit_log: ocr_service.set_worker_active(
                actor, target["worker_id"], turn_on, workers=workers, audit=audit_log),
            f"Could not {label.lower()} the desktop")


def _render_new_worker(actor):
    with st.expander("➕ Add an OCR desktop"):
        st.caption("Issues a token for one machine. It is shown **once** — it is stored "
                   "hashed and cannot be recovered, only replaced by removing the desktop "
                   "and adding it again.")
        name = st.text_input("Machine name", key="ocr_worker_name",
                             placeholder="desk-01",
                             help="Letters, digits, hyphen, underscore and dot.")
        if st.button("Issue token", key="ocr_worker_add", disabled=not name):
            try:
                with deps.ocr() as (queue, workers, audit_log):
                    _, token = ocr_service.issue_worker_token(
                        actor, name, workers=workers, audit=audit_log)
            except NotAuthorized as exc:
                st.error(str(exc))
                return
            except OcrQueueError as exc:
                st.error(str(exc))
                return
            except Exception as exc:  # noqa: BLE001
                st.error(f"Could not add the desktop: {exc}")
                return

            st.success(f"Added **{name}**. Copy this token now — it will not be shown again.")
            st.code(token, language=None)
            st.caption("On that machine: set `OCR_TOKEN` to this value and point "
                       "`OCR_API` at this server.")


def _ocr_action(call, failure_label):
    """Run an OCR admin use case and report the outcome, catching a refusal as a message."""
    try:
        with deps.ocr() as (queue, workers, audit_log):
            result = call(queue, workers, audit_log)
    except NotAuthorized as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"{failure_label}: {exc}")
        return
    st.success(f"Done ({result})." if result is not None else "Done.")
    st.cache_data.clear()
    st.rerun()


# ----------------------------------------------------------------------------- Main

def main():
    st.markdown(_CSS, unsafe_allow_html=True)
    st.title("Control Center")
    st.caption("Operate the crawl: run workers, manage the queue and seeds, tune parameters, watch progress.")

    # Who is asking. Navigation already keeps analysts off this page, but the actor is
    # threaded down so each destructive action can be checked at its own boundary — a page
    # that is merely hidden is not a permission boundary.
    actor = context.current_actor()

    # This session's run, then the selector (which may switch it for this session only).
    # Everything below reflects the selected run's isolated dataset.
    current_run = context.selected_run()
    selected_run = render_run_bar(current_run, actor)
    st.divider()

    worker_statuses = pm.get_all_worker_statuses()
    any_running = any(s["running"] for s in worker_statuses)
    data = load_crawl_stats(selected_run)

    tab_overview, tab_workers, tab_queue, tab_seeds, tab_ocr, tab_tuning = st.tabs(
        ["📊 Overview", "🧩 Workers & Accounts", "📋 Queue", "🌱 Seeds & Targets",
         "🔤 OCR", "⚙️ Tuning"]
    )

    with tab_overview:
        render_overview(data, any_running)
    with tab_workers:
        render_workers(worker_statuses, selected_run, actor)
    with tab_queue:
        render_queue(actor, selected_run)
    with tab_seeds:
        render_seeds(actor, selected_run)
    with tab_ocr:
        render_ocr(actor, selected_run)
    with tab_tuning:
        render_tuning(selected_run, actor)

    st.divider()
    col_refresh, col_auto = st.columns([1, 3])
    with col_refresh:
        if st.button("🔄 Refresh Now", use_container_width=True):
            st.cache_data.clear()
            st.rerun()
    with col_auto:
        auto_refresh = st.checkbox("Auto-refresh every 5 seconds", value=False)

    if auto_refresh:
        import time
        time.sleep(5)
        st.cache_data.clear()
        st.rerun()

