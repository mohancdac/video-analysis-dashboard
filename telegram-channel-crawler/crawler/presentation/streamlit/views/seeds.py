"""The seed list: what a human told the crawler to look at, and what came of it.

Replaces `seeds.txt` and the tab that displayed it. A text file could not say who added a
line, when, whether it ever resolved, or whether somebody had already tried it — and it was
silently different per run, because `seeds_<run>.txt` shadows the shared file. Every one of
those is a question asked here.

A seed is a decision about a target rather than about a crawl, so the registry behind it is
global and outlived the per-run schemas entirely. `campaigns` still records which crawls a
seed was fed into — one decision, however many crawls act on it.
"""

import streamlit as st

from crawler.application.add_seed import add_seed
from crawler.domain.extraction import seeds as seed_kinds
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.streamlit import context, deps

_CSS = """
<style>
    .main .block-container { padding-top: 1.2rem; max-width: 96%; }
    .seed-note { color:#94a3b8; font-size:0.82rem; }
    .seed-box { background:#1e293b; border:1px solid #334155; border-left:3px solid #64748b;
                border-radius:4px; padding:12px 16px; margin-bottom:10px; }
</style>
"""

_STATUS_LABEL = {
    seed_kinds.QUEUED: "⏳ waiting",
    seed_kinds.RESOLVED: "✅ resolved",
    seed_kinds.NOT_A_CHANNEL: "🚫 not a channel",
    seed_kinds.FAILED: "⚠️ failed",
}

_FILTERS = {"All": None, "⏳ Waiting": seed_kinds.QUEUED, "✅ Resolved": seed_kinds.RESOLVED,
            "⚠️ Failed": seed_kinds.FAILED, "🚫 Not a channel": seed_kinds.NOT_A_CHANNEL}


def main():
    st.markdown(_CSS, unsafe_allow_html=True)
    actor = context.current_actor()
    run = context.selected_run()

    st.title("🌱 Seeds")
    st.caption("Shared across every run, so adding a "
               "seed here tells you if it has been tried before, by whom, and what happened.")

    try:
        with deps.seeds(run) as (queue, registry, audit_log):
            _render_add(actor, run, queue, registry, audit_log)
            st.divider()
            _render_registry(registry)
    except NotAuthorized as exc:
        st.warning(str(exc))
    except Exception as exc:  # noqa: BLE001 - shown rather than raised into a traceback
        st.error(f"The seed registry is unavailable: {exc}")


# ------------------------------------------------------------------------------- adding
def _render_add(actor, run, queue, registry, audit_log):
    st.subheader("Add seeds")
    with st.form("seed_add", clear_on_submit=True):
        text = st.text_area(
            "One per line", height=130,
            placeholder="abhilooters1\nhttps://t.me/PayalEarningTrick\n@some_channel\n"
                        "https://t.me/+AbCdEfGhIjKlMnOp",
            help="A username with or without @, a t.me link, or a private invite link. "
                 "Lines starting with # are ignored.")
        note = st.text_input("Note (optional)",
                             placeholder="why this target — shown beside it in the list")
        submitted = st.form_submit_button("🌱 Add seeds", type="primary")

    if not submitted or not text.strip():
        return

    results = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            ok, message = add_seed(actor, run, line, seeds=queue, registry=registry,
                                   audit=audit_log, note=note or None)
        except NotAuthorized as exc:
            st.error(str(exc))
            return
        results.append((ok, line, message))

    if not results:
        return

    good = [r for r in results if r[0]]
    bad = [r for r in results if not r[0]]
    st.success(f"Processed {len(good)} seed(s)." + (f" {len(bad)} rejected." if bad else ""))
    # Every line reported individually. A bulk paste that says only "12 added" hides the one
    # that was already resolved months ago and the one that was a typo, which are the two
    # outcomes worth knowing about.
    for _ok, line, message in good:
        st.markdown(f"<div class='seed-note'>• <code>{line}</code> — {message}</div>",
                    unsafe_allow_html=True)
    if bad:
        with st.expander(f"{len(bad)} line(s) could not be parsed"):
            st.code("\n".join(f"{line} — {message}" for _ok, line, message in bad))
    st.cache_data.clear()


# ------------------------------------------------------------------------------ the list
def _render_registry(registry):
    counts = registry.counts()
    if not counts.get("total"):
        st.markdown(
            "<div class='seed-box'>No seeds recorded yet. Anything added above appears here, "
            "and stays on the record even after the channel is crawled or banned.</div>",
            unsafe_allow_html=True)
        return

    st.subheader(f"{counts['total']} seed{'s' if counts['total'] != 1 else ''} on record")
    columns = st.columns(4)
    columns[0].metric("⏳ Waiting", counts.get(seed_kinds.QUEUED, 0))
    columns[1].metric("✅ Resolved", counts.get(seed_kinds.RESOLVED, 0))
    columns[2].metric("⚠️ Failed", counts.get(seed_kinds.FAILED, 0))
    columns[3].metric("🚫 Not a channel", counts.get(seed_kinds.NOT_A_CHANNEL, 0))

    left, right = st.columns([1, 2])
    chosen = left.selectbox("Show", list(_FILTERS), key="seed_filter")
    search = right.text_input("Search", key="seed_search",
                              placeholder="filter by username or invite hash")

    rows = registry.all_seeds(status=_FILTERS[chosen], search=search or None)
    if not rows:
        st.info("Nothing matches that filter.")
        return

    st.dataframe([_row(r) for r in rows], use_container_width=True, hide_index=True,
                 column_config={
                     "Times": st.column_config.NumberColumn(
                         "Times", help="How often this target has been submitted. More than "
                                       "one means two people independently picked it."),
                     # Wide, because this is the column that answers "why is this not
                     # crawled". Truncated to a tooltip it was unreadable, and a seed with no
                     # stated outcome is what made 151 of them look stuck.
                     "Why": st.column_config.TextColumn(
                         "Why", width="large",
                         help="What became of this seed. Blank while it is genuinely waiting "
                              "for a worker."),
                 })
    st.caption("`Seen in` lists the runs this seed was fed into. `Times` counts submissions, "
               "not crawls — a repeat is recorded rather than refused, because two analysts "
               "choosing the same target independently is itself a signal.")


def _row(record):
    channel = record.get("resolved_channel_id")
    return {
        "Status": _STATUS_LABEL.get(record.get("status"), record.get("status") or ""),
        "Seed": record.get("identifier") or "",
        "Kind": "invite" if record.get("kind") == seed_kinds.PRIVATE_INVITE else "username",
        "Channel": channel or "",
        "Added by": record.get("first_added_by") or "—",
        "Added": _date(record.get("first_added_at")),
        "Times": record.get("times_submitted") or 1,
        "Last added": _date(record.get("last_added_at")),
        "Seen in": ", ".join(record.get("campaigns") or ()),
        "Note": record.get("note") or "",
        # Named "Why" rather than "Error": most of these are not errors. A bot
        # handle or a channel we already hold is a perfectly ordinary outcome,
        # and calling it an error invites chasing something that is not wrong.
        "Why": record.get("last_error") or "",
    }


def _date(value):
    return value.strftime("%d %b %Y") if hasattr(value, "strftime") else ""
