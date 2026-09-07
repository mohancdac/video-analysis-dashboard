"""
Streamlit Investigation UI & Network Analysis Dashboard.
Professional, sober enterprise interface for Telegram channel investigation,
graph exploration, risk classification, and message evidence review.

A view module: `main()` is invoked by st.navigation on every rerun. Nothing may call st.*
at module level here — module bodies run once, on import, so a stylesheet injected there
would show on first load and then disappear. Hence `_CSS` plus an inject inside `main()`.
`st.set_page_config` moved to app.py, which is the only place Streamlit accepts it.
"""

import csv
import io
import html
import json
import streamlit as st
import streamlit.components.v1 as components

from pyvis.network import Network


from crawler.domain.policy import bans
from crawler.domain.policy import risk as risk_policy
from crawler.presentation.streamlit import context, deps, evidence, exports, paths

_CSS = """
<style>
    /* Global & Typography */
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
    
    /* Sleek Metric Cards */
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
    
    /* Evidence & Content Cards */
    .evidence-card {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-left: 3px solid #64748b;
        padding: 10px 14px;
        margin-bottom: 10px;
        border-radius: 4px;
        font-size: 0.9rem;
    }
    .evidence-meta {
        color: #94a3b8;
        font-size: 0.8rem;
        font-family: monospace;
        margin-bottom: 6px;
    }
    .evidence-text {
        color: #e2e8f0;
        font-family: monospace;
        white-space: pre-wrap;
        font-size: 0.85rem;
        background-color: #0f172a;
        padding: 8px;
        border-radius: 4px;
        border: 1px solid #1e293b;
    }
    
    /* Subdued Status Badges */
    .badge-high {
        background-color: #451a1a;
        color: #fca5a5;
        border: 1px solid #7f1d1d;
        padding: 3px 8px;
        border-radius: 3px;
        font-size: 0.8rem;
        font-weight: 600;
    }
    .badge-med {
        background-color: #3b2c14;
        color: #fde68a;
        border: 1px solid #78350f;
        padding: 3px 8px;
        border-radius: 3px;
        font-size: 0.8rem;
        font-weight: 600;
    }
    .badge-low {
        background-color: #142e23;
        color: #86efac;
        border: 1px solid #064e3b;
        padding: 3px 8px;
        border-radius: 3px;
        font-size: 0.8rem;
        font-weight: 600;
    }
    .badge-neutral {
        background-color: #1e293b;
        color: #cbd5e1;
        border: 1px solid #475569;
        padding: 3px 8px;
        border-radius: 3px;
        font-size: 0.8rem;
    }
    
    /* Domain Chips */
    .domain-chip {
        display: inline-block;
        background-color: #0f172a;
        color: #cbd5e1;
        border: 1px solid #334155;
        padding: 2px 8px;
        border-radius: 4px;
        font-size: 0.8rem;
        font-family: monospace;
        margin-right: 6px;
        margin-bottom: 6px;
    }
    
    /* Custom tab styling */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 4px 4px 0px 0px;
        padding: 8px 16px;
        background-color: #0f172a;
        color: #94a3b8;
    }
    .stTabs [aria-selected="true"] {
        background-color: #1e293b !important;
        color: #f8fafc !important;
        border-bottom: 2px solid #3b82f6 !important;
    }
    
    /* Legend Styles */
    .legend-container {
        display: flex;
        flex-wrap: wrap;
        gap: 20px;
        background-color: #0f172a;
        padding: 15px;
        border-radius: 8px;
        border: 1px solid #1e293b;
        margin-bottom: 10px;
        font-size: 0.85rem;
        color: #94a3b8;
    }
    .legend-group {
        display: flex;
        flex-direction: column;
        gap: 8px;
        border-right: 1px solid #334155;
        padding-right: 20px;
    }
    .legend-group:last-child {
        border-right: none;
    }
    .legend-title {
        font-weight: 600;
        color: #cbd5e1;
        margin-bottom: 4px;
        text-transform: uppercase;
        font-size: 0.75rem;
        letter-spacing: 0.05em;
    }
    .legend-item {
        display: flex;
        align-items: center;
        gap: 8px;
    }
    .legend-node {
        width: 14px;
        height: 14px;
        border-radius: 50%;
    }
    .legend-edge {
        width: 24px;
        height: 2px;
    }

    /* --- Channel report: verdict banner --- */
    .verdict {
        padding: 16px 20px;
        border-radius: 8px;
        margin-bottom: 14px;
        border: 1px solid;
    }
    .verdict h2 { margin: 0 0 4px 0; font-size: 1.4rem; }
    .verdict .sub { font-size: 0.9rem; opacity: 0.9; }
    .verdict-high   { background:#2a1010; border-color:#7f1d1d; color:#fca5a5; }
    .verdict-med    { background:#2a2110; border-color:#78350f; color:#fde68a; }
    .verdict-low    { background:#0f2419; border-color:#064e3b; color:#86efac; }
    .verdict-none   { background:#1e293b; border-color:#475569; color:#cbd5e1; }

    /* --- Evidence tier blocks --- */
    .tier { border-left: 4px solid; padding: 4px 0 4px 12px; margin: 8px 0; }
    .tier-strong     { border-color:#dc2626; }
    .tier-moderate   { border-color:#ca8a04; }
    .tier-contextual { border-color:#64748b; }
    .tier-info       { border-color:#334155; }
    .tier-cat { font-weight:600; color:#f1f5f9; font-size:0.92rem; }
    .tier-pts { color:#94a3b8; font-size:0.78rem; font-weight:600; }
    .tier-detail { color:#cbd5e1; font-size:0.85rem; margin:2px 0 4px 0; }
    .kw { display:inline-block; background:#0f172a; color:#e2e8f0; border:1px solid #334155;
          padding:1px 6px; border-radius:3px; font-family:monospace; font-size:0.76rem;
          margin:2px 4px 2px 0; }

    /* --- Copy-friendly clickable IOC list --- */
    .ioc-list {
        background:#0f172a; border:1px solid #334155; border-radius:6px;
        padding:10px 14px; margin-bottom:6px; line-height:1.9;
        font-family:monospace; font-size:0.85rem;
        max-height:320px; overflow-y:auto; word-break:break-all;
    }
    .ioc-list a { color:#93c5fd; text-decoration:none; }
    .ioc-list a:hover { text-decoration:underline; }
    .ioc-shared { color:#fca5a5; font-size:0.72rem; font-family:-apple-system,sans-serif; }
    .ioc-mentions { color:#64748b; font-size:0.72rem; font-family:-apple-system,sans-serif; }

    mark { background:#facc15; color:#0f172a; padding:0 2px; border-radius:2px; }

    /* Hand-off link into the Investigation page */
    .inv-link { display:block; text-align:center; margin-top:8px; padding:6px 10px;
                background:#1e293b; border:1px solid #334155; border-radius:6px;
                color:#93c5fd; text-decoration:none; font-size:0.88rem; }
    .inv-link:hover { background:#243449; }
</style>
"""


#: Reference resolution, done once in SQL instead of a 66k-row dict built in Python.
#:
#: **`ctid DESC` is not a preference, it is the old behaviour written down.** The Python this
#: replaced was `{r["ref_key"]: r for r in references}` over an unordered `SELECT`, and a dict
#: comprehension keeps the *last* row for a repeated key — so for the 1,053 identifiers that
#: resolve to more than one channel, the winner was whichever row the sequential scan happened
#: to hand over last, which is physical order, which is `ctid`. Verified against the live
#: table: `ctid DESC` matches the old dict on all 37,299 identifiers, `ctid ASC` differs on
#: 1,003.
#:
#: That the tie-break was ever physical order is a latent bug — 95,604 edge rows, 18.6% of the
#: table, resolve through it, and a VACUUM FULL would silently re-decide them. Fixing it means
#: choosing a *rule* (newest observation? prefer a resolved channel?) and is a change to what
#: the page claims, so it is deliberately not bundled into a performance change. Preserved
#: exactly here; worth doing on purpose, separately.
@st.cache_data(ttl=60)
def load_graph_data(run):
    """Load graph data, channels, edges, and evidence messages for the given run (cache key).

    Aggregates in SQL rather than in Python. The page draws at most `max_nodes` (default 200)
    channels and never reads an individual edge row except for the one an analyst selects in
    the Edge Explorer, so pulling 514k edge rows and 66k observations into the process to
    `GROUP BY` them here cost ~150 MB per concurrent session for numbers Postgres will produce
    directly.

    `st.cache_data` hands every caller its **own copy** of the return value — that is what makes
    it safe against one session mutating another's data — so the size of what this returns is
    multiplied by the number of analysts on the page, not shared between them. With six or
    seven people that multiplication is the whole ballgame.
    """
    with deps.dashboard(run) as (channels_repo, graph_repo, messages_repo):
        channels = channels_repo.roster_with_links()
        reference_count = graph_repo.reference_count()
        aggregated_edges = graph_repo.aggregated_edges()
        messages = messages_repo.all_rows()

    msg_map = {}
    for msg in messages:
        c_id = msg["channel_id"]
        if c_id not in msg_map:
            msg_map[c_id] = []
        msg_map[c_id].append(msg)
        
    # `extracted_domains` / `_wallets` / `_emails` / `_phones` used to be attached to every
    # channel here, from four joins totalling ~520k rows. Nothing read them — not this page,
    # not the export, not any other module. Every per-channel IOC display has its own scoped
    # query and always did: the Dashboard inspector uses `load_channel_detail`, the IOC tab
    # uses `load_iocs`, and the Investigation page uses its own `load_websites` / `load_iocs`.
    # The one place that could have carried them out of here is the CSV, which goes through
    # `exports.channels_csv` -> `csv.DictWriter(..., extrasaction="ignore")` against a fixed
    # column list, so unknown keys were dropped on the floor. They were a fourth copy of data
    # three other paths already fetch on demand.
    channel_dict = {}
    for ch in channels:
        c_id = ch["channel_id"]
        msgs = msg_map.get(c_id, [])
        ch_data = dict(ch)
        ch_data["messages"] = msgs
        ch_data["evidence_count"] = len(msgs)
        # Precomputed here so every view links a channel the same way. Private channels get
        # their invite link; those we have no public handle for get "" rather than a
        # t.me/c/<id> URL, which is an in-app-only deep link and dead in a browser.
        # Resolve an analyst's override here, once, rather than at each of the twenty-odd
        # places below that read `risk_score` or `classifier_result`. This page is the whole
        # reason the bug was visible: every band, count, table, export and mini-report on it
        # read the classifier's columns, so escalating a channel on the Investigation page
        # left it sitting in Low Risk here. `applied` also attaches `risk_source`/`risk_set_by`
        # so the tables can say which verdict they are showing. See domain/policy/risk.py.
        channel_dict[c_id] = risk_policy.applied(ch_data)
        
    return channel_dict, aggregated_edges, messages, reference_count


@st.cache_data(ttl=60)
def load_edge_evidence(run, from_channel_id, edge_type, target):
    """The raw edge rows behind one aggregated edge, fetched when an analyst opens it.

    The Edge Explorer shows message provenance for the **one** edge selected in a dropdown.
    Carrying an `evidence` list on all 91k aggregated edges to serve that meant holding every
    one of the 514k rows in memory, per session, on the chance that one of them was clicked.

    `target` is an int when the reference resolved to a channel and a str otherwise, matching
    the aggregated row — so the lookup is by resolved channel or by raw handle, the same split
    the grouping uses.
    """
    with deps.graph(run) as repo:
        return repo.edge_evidence(from_channel_id, edge_type, target)


def _render_banned(banned, column_config):
    """Channels Telegram has already taken down, and the reason it gave.

    These arrive scoring 0 and labelled `Unclassified`, because a restricted channel returns
    an empty history and the classifier has nothing to read. That is the weakest label in the
    system attached to the strongest evidence in it: a third party acting, in 23 cases under
    Indian law, which is precisely the finding this crawler exists to produce.

    **The score is deliberately not raised.** A ban is a disposition, not a risk assessment,
    and inventing a number for a channel that is already gone would put an outcome on the
    classifier's scale. The tab is the answer; the reason column is the evidence.

    All reasons are listed, not only the Indian ones. A channel removed under Telegram's terms
    or Apple's may be just as illegal here and simply tripped a different wire first — but the
    reason is always shown, because "restricted under local law (India)" and "restricted"
    are very different claims to put in a referral.
    """
    if not banned:
        st.info("No channel in this dataset has been restricted by Telegram.")
        return

    counts = bans.summary(banned)
    legal = [ch for ch in banned if (bans.of(ch) or bans.Ban()).targets_india]
    st.caption(
        "Channels **Telegram has already restricted**. They score 0 and read as "
        "`Unclassified` only because a restricted channel returns no messages — the score is "
        "left alone deliberately, since a ban is an outcome rather than an assessment. "
        "Listed by how directly the reason bears on Indian law."
    )
    if legal:
        st.success(
            f"**{len(legal)} restricted by Telegram under local law (India).** That is an "
            f"external authority acting on the same conduct this crawler looks for — the "
            f"strongest single class of evidence in the dataset, and it is independent of "
            f"our own classifier.", icon="⚖️")

    chips = " · ".join(f"{bans.LABELS.get(c, c)}: {n}"
                       for c, n in sorted(counts.items(),
                                          key=lambda kv: bans.SEVERITY.index(kv[0])
                                          if kv[0] in bans.SEVERITY else 99))
    st.caption(chips)

    rows = []
    for ch in banned:
        ban = bans.of(ch) or bans.Ban()
        rows.append({
            "Banned for": ban.label,
            "🇮🇳 law": "yes" if ban.targets_india else "",
            "Title": ch.get("title") or "Untitled",
            "Channel": ch.get("tme_link", ""),
            "Risk": ch.get("risk_score") or 0,
            "Classification": ch.get("classifier_result", ""),
            "Members": ch.get("member_count") or 0,
            "Evidence": ch.get("evidence_count") or 0,
            "Telegram's words": ban.text,
        })
    st.dataframe(rows, use_container_width=True, hide_index=True, column_config={
        **column_config,
        "Risk": st.column_config.NumberColumn(
            "Risk", format="%d/100",
            help="The classifier's score, untouched. Usually 0 — a restricted channel "
                 "returns no messages to score."),
        "Evidence": st.column_config.NumberColumn(
            "Evidence", help="Messages collected before the restriction took effect"),
        "Telegram's words": st.column_config.TextColumn("Telegram's words", width="large"),
    })

    readable = [ch for ch in banned if (ch.get("evidence_count") or 0) > 0]
    st.caption(
        f"{len(readable)} of {len(banned)} were crawled before the restriction landed, so "
        f"there is stored evidence to describe them with. The rest are on the list on "
        f"Telegram's word alone.")

    platform = [ch for ch in banned if (bans.of(ch) or bans.Ban()).platform_only]
    if platform:
        st.caption(
            f"⚠️ {len(platform)} are **iOS/Apple restrictions** — Apple declined to display "
            f"them on a platform this crawler does not run on. Kept on the list because the "
            f"conduct may still be illegal here, but it is not a jurisdiction acting and "
            f"should not be reported as one.")

    st.download_button(
        f"⬇ Download the {len(banned)} banned channels (CSV)",
        exports.channels_csv(
            banned, extra_columns=_BANNED_COLUMNS,
            extra_for=lambda ch: _banned_cells(ch)),
        file_name="banned_channels.csv", mime="text/csv", key="dash_banned_csv")
    st.caption(f"Same first {len(exports.CHANNEL_COLUMNS)} columns as every other channel "
               f"export from this app, then the ban columns.")


#: Appended after `exports.CHANNEL_COLUMNS`, never inserted among them — the rule
#: `presentation/streamlit/exports.py` states for every channel export in this app.
_BANNED_COLUMNS = ["ban_category", "ban_label", "ban_jurisdiction", "ban_scope",
                   "ban_is_legal", "ban_platform_only", "ban_reason"]


def _banned_cells(channel):
    ban = bans.of(channel) or bans.Ban()
    return {
        "ban_category": ban.category,
        "ban_label": ban.label,
        "ban_jurisdiction": ban.jurisdiction,
        "ban_scope": ban.scope,
        "ban_is_legal": ban.is_legal,
        "ban_platform_only": ban.platform_only,
        "ban_reason": ban.text,
    }


@st.cache_data(ttl=10)
def load_iocs(run):
    """Loads all extracted IOCs for a run, each with mention + distinct-channel counts."""
    with deps.ioc_rollup(run) as repo:
        return repo.all_kinds()


@st.cache_data(ttl=30)
def load_backup_watchlist(run):
    """Channels advertised as somebody's successor — see db_pg.backup_watchlist."""
    with deps.channels(run) as repo:
        return repo.backup_watchlist()


@st.cache_data(ttl=10)
def load_entity_kinds(run):
    """Maps lowercased username -> 'bot' so the graph can render mentioned bots as their
    own node type. (Plain users are out of scope and never rendered.)"""
    with deps.ioc_rollup(run) as repo:
        return repo.bot_usernames()


def _iocs_to_csv(rows):
    if not rows:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def _render_ioc_section(label, rows, run, key, value_header="Value", search=""):
    if search:
        rows = [r for r in rows if search in str(r.get("value", "")).lower()]
    st.markdown(f"**{label}** — {len(rows)} unique")
    if not rows:
        st.caption("None found.")
        return
    display = [{value_header: r.get("value"), **({"Type": r["type"]} if "type" in r else {}),
               "Mentions": r.get("mentions", 0), "Channels": r.get("channels", 0)} for r in rows]
    st.dataframe(display, use_container_width=True, hide_index=True, height=min(360, 44 + 36 * len(display)))
    st.download_button(f"⬇ Download {label} CSV", _iocs_to_csv(rows),
                       file_name=f"{run}_{key}.csv", mime="text/csv", key=f"dl_{key}")


# ============================================================ per-channel dashboard helpers

@st.cache_data(ttl=10)
def load_channel_detail(run, channel_id, username=None):
    """Loads everything the per-channel report needs beyond the base channel row: operators,
    bots, full URLs, IOCs (each with 'also in N other channels'), and in/out connections."""
    with deps.channel_evidence(run) as repo:
        return repo.dashboard_detail(channel_id, username)


# The evidence/verdict renderers are shared with the Investigation page (views/investigation.py),
# which cannot import app.py — they live in crawler.presentation.streamlit.evidence so both
# read from one definition. (`_reason_text` used to be aliased here too; its last caller was
# the channel CSV, which now formats reasons in `exports.py`.)
_reasons_norm = evidence.reasons_norm


def _render_tiered_evidence(reasons):
    evidence.render_tiered_evidence(st, reasons)


_wallet_explorer = evidence.wallet_explorer
# Aliased rather than called as `evidence.verdict_meta` at its one call site: `main()` below
# also has a local named `evidence` (the per-edge lookup result), which would shadow the
# module for the whole function and make the module-qualified call raise UnboundLocalError.
_verdict_meta = evidence.verdict_meta


def _render_clickable_iocs(label, rows, kind, key):
    """Renders IOCs one-per-line, clickable, with a 'copy all as text' block. `kind` drives
    the link scheme: domain/url -> http(s), email -> mailto, phone -> tel, wallet -> explorer."""
    st.markdown(f"**{label}** — {len(rows)}")
    if not rows:
        st.caption("None detected.")
        return
    lines = []
    for r in rows:
        val = r.get("value", "")
        esc = html.escape(str(val))
        if kind == "domain":
            href = f"https://{val}"
        elif kind == "url":
            href = val if str(val).startswith("http") else f"http://{val}"
        elif kind == "email":
            href = f"mailto:{val}"
        elif kind == "phone":
            href = f"tel:{val}"
        elif kind == "wallet":
            href = _wallet_explorer(r.get("wtype"), val)
        else:
            href = None
        label_txt = f"[{html.escape(str(r.get('wtype')))}] {esc}" if kind == "wallet" and r.get("wtype") else esc
        link = f'<a href="{html.escape(href)}" target="_blank" rel="noopener">{label_txt}</a>' if href else label_txt
        extra = ""
        also = r.get("also_channels")
        if also and also > 0:
            extra += f' <span class="ioc-shared">· also in {also} channel{"s" if also != 1 else ""}</span>'
        m = r.get("mentions")
        if m:
            extra += f' <span class="ioc-mentions">· {m}×</span>'
        # Provenance badge: where the IOC was read from (message text vs image OCR / QR code).
        src = r.get("source")
        if src and src != "text":
            extra += f' <span class="ioc-shared">· via {html.escape(str(src))}</span>'
        lines.append(link + extra)
    st.markdown(f'<div class="ioc-list">{"<br>".join(lines)}</div>', unsafe_allow_html=True)
    raw = "\n".join(str(r.get("value", "")) for r in rows)
    with st.expander(f"📋 Copy all {label.lower()} as text"):
        st.code(raw, language=None)


_highlight = evidence.highlight


def _channel_report(ch, detail):
    """Builds a plain dict of a single channel's full findings (for JSON/HTML export)."""
    uname = ch.get("username")
    return {
        "channel_id": ch.get("channel_id"),
        "title": ch.get("title"),
        "username": uname,
        "tme_link": ch.get("tme_link") or None,
        "member_count": ch.get("member_count"),
        "language": ch.get("language"),
        "status": ch.get("status"),
        "risk_score": ch.get("risk_score"),
        "classifier_result": ch.get("classifier_result"),
        # The rows here come through `risk_policy.applied`, so the two above are the effective
        # verdict. These say whose it is — a downloaded case file that cannot distinguish an
        # analyst's call from the model's is the same failure as the CSV without them.
        "risk_source": ch.get("risk_source"),
        "risk_set_by": ch.get("risk_set_by"),
        "first_seen": str(ch.get("first_seen")) if ch.get("first_seen") else None,
        "last_seen": str(ch.get("last_seen")) if ch.get("last_seen") else None,
        "description": ch.get("description"),
        "evidence": _reasons_norm(ch.get("classifier_reasons")),
        "admins": [{"username": a.get("username"), "display_name": a.get("display_name"),
                    "tg_user_id": a.get("tg_user_id"), "role": a.get("role"),
                    "also_channels": a.get("also_channels")} for a in detail["admins"]],
        "bots": [{"username": b.get("username"), "mentions": b.get("mention_count"),
                  "also_channels": b.get("also_channels")} for b in detail["bots"]],
        "domains": [r["value"] for r in detail["domains"]],
        "urls": [r["value"] for r in detail["urls"]],
        "emails": [r["value"] for r in detail["emails"]],
        "phones": [r["value"] for r in detail["phones"]],
        "upis": [r["value"] for r in detail["upis"]],
        "wallets": [{"type": r.get("wtype"), "address": r["value"]} for r in detail["wallets"]],
    }


def _channel_report_html(rep):
    """A self-contained, printable HTML report for sharing with non-technical teammates."""
    def esc(x):
        return html.escape(str(x if x is not None else ""))

    def ul(items):
        if not items:
            return "<p style='color:#888'>None</p>"
        return "<ul>" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>"

    ev_rows = ""
    for r in rep["evidence"]:
        matched = ", ".join(r.get("matched") or [])
        ev_rows += (f"<tr><td>{esc(r.get('severity'))}</td><td>{esc(r.get('category'))}</td>"
                    f"<td>{esc(r.get('detail'))}</td><td>{esc(matched)}</td>"
                    f"<td>{esc(r.get('points'))}</td></tr>")
    admins = [f"{a['username'] or a['display_name'] or a['tg_user_id']} ({a['role']})"
              + (f" — also in {a['also_channels']} channels" if a.get('also_channels') else "")
              for a in rep["admins"]]
    bots = [f"{b['username']}" + (f" — also in {b['also_channels']} channels" if b.get('also_channels') else "")
            for b in rep["bots"]]
    wallets = [f"{w['type']}: {w['address']}" for w in rep["wallets"]]
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Channel Report — {esc(rep['title'])}</title>
<style>body{{font-family:system-ui,Arial,sans-serif;max-width:900px;margin:24px auto;padding:0 16px;color:#111}}
h1{{margin-bottom:0}} h2{{border-bottom:2px solid #eee;padding-bottom:4px;margin-top:28px}}
table{{border-collapse:collapse;width:100%}} td,th{{border:1px solid #ddd;padding:6px;text-align:left;font-size:14px;vertical-align:top}}
.risk{{display:inline-block;padding:4px 10px;border-radius:4px;font-weight:700}}
code{{background:#f4f4f4;padding:1px 4px;border-radius:3px}}</style></head><body>
<h1>{esc(rep['title'] or 'Untitled Channel')}</h1>
<p>@{esc(rep['username'] or 'N/A')} · <a href="{esc(rep['tme_link'] or '#')}">{esc(rep['tme_link'] or '')}</a></p>
<p><span class="risk">{esc(rep['classifier_result'])} — {esc(rep['risk_score'])}/100</span></p>
<h2>Overview</h2>
<table>
<tr><th>Channel ID</th><td><code>{esc(rep['channel_id'])}</code></td></tr>
<tr><th>Members</th><td>{esc(rep['member_count'])}</td></tr>
<tr><th>Language</th><td>{esc(rep['language'])}</td></tr>
<tr><th>Status</th><td>{esc(rep['status'])}</td></tr>
<tr><th>First / Last seen</th><td>{esc(rep['first_seen'])} → {esc(rep['last_seen'])}</td></tr>
<tr><th>Description</th><td>{esc(rep['description'])}</td></tr>
</table>
<h2>Risk evidence</h2>
<table><tr><th>Tier</th><th>Category</th><th>Detail</th><th>Matched</th><th>Pts</th></tr>{ev_rows or '<tr><td colspan=5>None</td></tr>'}</table>
<h2>Operators (admins / owners)</h2>{ul(admins)}
<h2>Bots</h2>{ul(bots)}
<h2>Domains</h2>{ul(rep['domains'])}
<h2>URLs</h2>{ul(rep['urls'])}
<h2>Emails</h2>{ul(rep['emails'])}
<h2>Phones</h2>{ul(rep['phones'])}
<h2>UPI IDs</h2>{ul(rep.get('upis', []))}
<h2>Crypto wallets</h2>{ul(wallets)}
</body></html>"""


def main():
    st.markdown(_CSS, unsafe_allow_html=True)
    st.title("Telegram Channel Investigation Dashboard")
    st.caption("Intelligence console for mapping Telegram networks, risk classification, and message provenance.")

    # This session's run, not a process-wide global. db_pg.load_active_run() used to be read
    # here, which meant another analyst switching runs redirected this dashboard mid-view.
    active_run = context.selected_run()

    channel_dict, aggregated_edges, all_messages, reference_count = load_graph_data(active_run)
    entity_kinds = load_entity_kinds(active_run)  # {username: 'bot'} for graph node styling

    # --- Sidebar Filters ---
    st.sidebar.header("Graph Controls & Search")
    channels_only = st.sidebar.checkbox(
        "Channels only (hide users, bots & unresolved mentions)", value=True,
        help="This project analyses channels. When on, the graph shows only the channel-to-channel "
             "network and drops person/bot/loose-mention nodes — far cleaner and it stops the graph wobbling."
    )

    min_risk = st.sidebar.slider("Minimum Risk Score Threshold", 0, 100, 0, step=5)

    # The graph is drawn in-browser by vis.js physics, which bogs down badly past a few
    # hundred nodes. Cap how many are rendered (highest-risk first) so the canvas stays
    # responsive as the dataset grows; the tables/inspector below still see everything.
    max_nodes = st.sidebar.slider("Max graph nodes (render cap)", 50, 800, 200, step=50,
                                   help="Only the top-N channels by risk are drawn on the canvas. "
                                        "Raise Min Risk to focus the graph instead of showing everything.")

    _default_edges = ["forward", "link", "mention", "whatsapp"] if channels_only else ["forward", "link", "mention", "whatsapp", "bot"]
    selected_edge_types = st.sidebar.multiselect(
        "Edge Type Filter",
        ["forward", "link", "mention", "whatsapp", "bot"],
        default=_default_edges
    )
    
    search_query = st.sidebar.text_input("Search Channel Username / Title", "").strip().lower()
    
    show_canvas_labels = st.sidebar.checkbox("Display Labels on Graph Nodes", value=True)
    
    st.sidebar.divider()
    st.sidebar.subheader("Dataset Summary")
    st.sidebar.markdown(f"**Crawled Channels:** {len(channel_dict)}")
    st.sidebar.markdown(f"**Discovered References:** {reference_count}")
    st.sidebar.markdown(f"**Network Edges:** {len(aggregated_edges)}")
    st.sidebar.markdown(f"**Evidence Messages:** {len(all_messages)}")
    

    if st.sidebar.button("Refresh Database"):

        st.cache_data.clear()
        st.rerun()

    # --- Export ---
    # Always generated from the run currently being viewed.
    #
    # This used to be fronted by an "Active Run Output Folder" selectbox that picked a
    # directory under outputs/ and served `discovered_channels.csv` from it if the file
    # existed, generating from the database only as a fallback. Three things were wrong with
    # that, and together they made the download untrustworthy:
    #
    #   - The dropdown was decoupled from the run on screen, so you could be looking at
    #     `default` and downloading another run's snapshot.
    #   - It defaulted to `outputs/output_folder1` — config.OUTPUT_DIR does not exist, so the
    #     getattr default always won — which held an 8-day-old file with 11 channels while
    #     the run had 2031.
    #   - Nothing writes those files any more. They were left over from when a "run" *was* an
    #     output folder, before runs became Postgres schemas.
    #
    # outputs/<run>/ remains where workers write exports. It is no longer an input to the UI.
    st.sidebar.divider()
    st.sidebar.subheader("Export & Reports")
    st.sidebar.caption(f"Generated live — {len(channel_dict)} channels.")

    # Columns and formatting live in `exports.py` because the Reverse Lookup page exports the
    # same 14 columns, and two hand-written copies of that list would drift into two files
    # that look comparable and are not.
    channel_csv = exports.channels_csv(
        {**ch, "channel_id": c_id} for c_id, ch in channel_dict.items())

    st.sidebar.download_button(
        label="Download Discovered Channels (CSV)",
        data=channel_csv,
        file_name="discovered_channels.csv",
        mime="text/csv"
    )

    json_data = json.dumps([
        {
            "channel_id": c_id,
            "username": ch.get("username", ""),
            "tme_link": ch.get("tme_link", ""),
            "title": ch.get("title", ""),
            "member_count": ch.get("member_count", 0),
            "risk_score": ch.get("risk_score", 0),
            "classifier_result": ch.get("classifier_result", ""),
            "classifier_reasons": ch.get("classifier_reasons", []),
            "linked_domains": ch.get("linked_domains", []),
            "evidence_count": ch.get("evidence_count", 0),
            "status": ch.get("status", ""),
            "language": ch.get("language", ""),
            "description": ch.get("description", "")
        } for c_id, ch in channel_dict.items()
    ], indent=2, ensure_ascii=False)

    st.sidebar.download_button(
        label="Download Discovered Channels (JSON)",
        data=json_data,
        file_name="discovered_channels.json",
        mime="application/json"
    )

    # Metrics Overview.
    # "Unassessed" is split out of the low band deliberately: a channel we could not read
    # (image-only, or geo-RESTRICTED so it returned an empty history) scores 0 for lack of
    # evidence, which is not the same as being clean. Leaving them in "Low Risk" reads as a
    # clean bill of health for exactly the channels that still need looking at.
    # A banned channel is not unassessed — Telegram assessed it and acted. It scores 0 only
    # because a restricted channel returns no messages, so there was never anything to read,
    # and leaving it under "we could not read this" hides the strongest disposition in the
    # dataset behind the weakest label. It moves to its own tab; `bans.py` has the reasoning.
    # The band rule is `risk_policy.bucket`, shared with the API so both consoles group the
    # same way. It was three expressions here and the comments explaining them; the reasoning
    # moved with the code.
    banned_channels = sorted((ch for ch in channel_dict.values() if bans.is_banned(ch)),
                             key=bans.sort_key)

    _counts = risk_policy.tally(channel_dict.values())
    high_risk_count = _counts[risk_policy.HIGH]
    med_risk_count = _counts[risk_policy.MEDIUM]
    low_risk_count = _counts[risk_policy.LOW]
    unassessed_count = _counts[risk_policy.UNASSESSED]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Crawled Channels", len(channel_dict))
    col2.metric("High Risk Channels", high_risk_count)
    col3.metric("Medium Risk Channels", med_risk_count)
    col4.metric("Evidence Messages", len(all_messages))

    st.divider()

    # --- Channels grouped by risk category (High / Medium / Low) ---
    st.subheader("Channels by Risk Category")
    st.caption("Crawled channels grouped by gambling-risk tier (score bands: High ≥60, Medium 30–59, "
               "Low <30). Click a column header to sort; open a channel in the Inspector below for full detail. "
               "🇮🇳 marks channels whose content targets an Indian audience (script, UPI/INR, Indian "
               "bookmakers or Hinglish) — the actual niche. "
               "**Set by** names the analyst where a channel's verdict was set by hand on the "
               "Investigation page; blank means it is the classifier's own.")
    india_only = st.checkbox("🇮🇳 India-targeting channels only", value=False,
                             help="Filter these tables to channels aimed at Indian users.")

    def _risk_rows(band):
        """Channel rows in one band, highest risk first.

        Through `risk_policy.bucket`, so a table can no longer disagree with its own tab
        label — which it did when the counts and the rows applied the rule separately.
        """
        rows = []
        for ch in channel_dict.values():
            r = ch.get("risk_score", 0)
            if risk_policy.bucket(ch) != band:
                continue
            if india_only and not ch.get("targets_india"):
                continue
            msgs = ch.get("messages", [])
            with_text = sum(1 for m in msgs if (m.get("raw_text") or "").strip())
            rows.append({
                "Risk": r,
                "🇮🇳": "yes" if ch.get("targets_india") else "",
                "Classification": ch.get("classifier_result", ""),
                # Blank for the classifier's own verdict, a username where an analyst
                # overruled it. The two are different claims and the table has to be able to
                # say which one the row in front of you is.
                "Set by": ch.get(risk_policy.SET_BY_KEY) or "",
                "Title": ch.get("title") or "Untitled",
                "Channel": ch.get("tme_link", ""),
                "Members": ch.get("member_count") or 0,
                "Evidence": len(msgs),
                # Messages carrying any text at all. A big gap vs Evidence means the channel
                # posts images with no caption, so the score is based on almost nothing.
                "With text": with_text,
                "Language": ch.get("language") or "",
                "Status": ch.get("status") or "",
            })
        return sorted(rows, key=lambda x: x["Risk"], reverse=True)

    _rc_cfg = {
        "Channel": st.column_config.LinkColumn("Channel", display_text=r"https?://t\.me/(.+)"),
        "Risk": st.column_config.NumberColumn("Risk", format="%d/100"),
    }
    watchlist = load_backup_watchlist(active_run)
    rt_high, rt_med, rt_low, rt_un, rt_ban, rt_bk = st.tabs([
        f"🔴 High Risk ({high_risk_count})",
        f"🟡 Medium Risk ({med_risk_count})",
        f"⚪ Low Risk ({low_risk_count})",
        f"❓ Unassessed ({unassessed_count})",
        f"🚫 Already banned ({len(banned_channels)})",
        f" Backup watchlist ({len(watchlist)})",
    ])
    for _tab, (_band, _empty) in zip(
        (rt_high, rt_med, rt_low, rt_un),
        ((risk_policy.HIGH, "No high-risk channels."),
         (risk_policy.MEDIUM, "No medium-risk channels."),
         (risk_policy.LOW, "No low-risk channels."),
         (risk_policy.UNASSESSED,
          "No unassessed channels — everything scored low was actually readable.")),
    ):
        with _tab:
            if _band == risk_policy.UNASSESSED:
                st.caption("⚠️ Scored low because we could not read them, **not** because they are "
                           "clean: image-only channels (captions absent — needs OCR) and channels "
                           "Telegram geo-restricts for this account. Treat as pending review.")
            _rows = _risk_rows(_band)
            if _rows:
                st.dataframe(_rows, use_container_width=True, hide_index=True, column_config=_rc_cfg)
            else:
                st.info(_empty)

    with rt_ban:
        _render_banned(banned_channels, _rc_cfg)

    with rt_bk:
        st.caption("Channels named as somebody's **backup / successor** — where the audience "
                   "goes when the main channel is banned. They score low or Unassessed by "
                   "design (most are still empty), so they never appear in the tabs above. "
                   "Ranked by how dangerous the channel advertising them is.")
        if not watchlist:
            st.info("No backup/successor claims found in this run yet. Populate it with "
                    "`.venv/bin/python scripts/detect_backups.py --run " + str(active_run) +
                    "` — it reads the messages already stored and costs no Telegram API "
                    "calls.")
        else:
            st.dataframe(
                [{"Backup channel": f"@{w['ref_key']}",
                  "Promoter risk": w.get("top_promoter_risk") or 0,
                  "Promoted by": w.get("promoted_by") or "",
                  "Promoters": w.get("promoters") or 0,
                  "Confidence": round(w.get("confidence") or 0, 2),
                  "Phrase": w.get("keyword") or "",
                  "Messages stored": w.get("target_messages") or 0,
                  "Status": w.get("target_status") or "NOT CRAWLED",
                  "Evidence": (w.get("snippet") or "")[:200]}
                 for w in watchlist],
                use_container_width=True, hide_index=True,
                column_config={"Promoter risk": st.column_config.NumberColumn(
                    "Promoter risk", format="%d/100",
                    help="Risk score of the highest-risk channel advertising this backup")})
            empty = [w for w in watchlist if not (w.get("target_messages") or 0)]
            if empty:
                st.warning(f"**{len(empty)} of {len(watchlist)} have no stored messages** — "
                           f"empty or never crawled. Those are the ones that go live the "
                           f"moment a ban lands; they are queued at link-level priority.")

    st.divider()

    # Filtered Channels
    filtered_channels = {}
    for c_id, ch in channel_dict.items():
        if ch.get("risk_score", 0) < min_risk:
            continue
        if search_query:
            title_match = search_query in (ch.get("title") or "").lower()
            user_match = search_query in (ch.get("username") or "").lower()
            if not (title_match or user_match):
                continue
        filtered_channels[c_id] = ch

    # Render cap: keep only the top-N highest-risk (then largest) channels on the canvas so
    # vis.js physics stays responsive. Everything below (tables, inspector) still uses the
    # full channel_dict — this only bounds what the browser has to draw.
    total_matching = len(filtered_channels)
    if total_matching > max_nodes:
        top = sorted(filtered_channels.items(),
                     key=lambda kv: (kv[1].get("risk_score", 0), kv[1].get("member_count") or 0),
                     reverse=True)[:max_nodes]
        filtered_channels = dict(top)
        st.info(f"Graph is showing the top **{max_nodes}** of **{total_matching}** matching "
                f"channels (by risk). Raise **Min Risk** or lower **Max graph nodes** to focus; "
                f"the tables and inspector below still cover all {total_matching}.")

    # --- PyVis Network Graph Canvas Setup ---
    net = Network(
        height="480px",
        width="100%",
        bgcolor="#0d1117",
        font_color="#cbd5e1",
        directed=True
    )
    
    # Physics tuned to settle quickly (high damping) and stabilize, then freeze via JS below
    # so the layout stops oscillating instead of wobbling indefinitely.
    options_dict = {
        "physics": {
            "solver": "barnesHut",
            "barnesHut": {
                "gravitationalConstant": -8000,
                "centralGravity": 0.3,
                "springLength": 160,
                "springConstant": 0.04,
                "damping": 0.4,
                "avoidOverlap": 1.0
            },
            "maxVelocity": 30,
            "minVelocity": 0.75,
            "timestep": 0.4,
            "adaptiveTimestep": True,
            "stabilization": {
                "enabled": True,
                # Fewer physics iterations for bigger graphs so stabilization doesn't stall
                # the browser; small graphs still get a full settle.
                "iterations": 100 if len(filtered_channels) > 120 else 220,
                "updateInterval": 25,
                "fit": True
            }
        }
    }
    net.set_options(json.dumps(options_dict))

    added_nodes = set()

    for c_id, ch in filtered_channels.items():
        node_id = f"channel:{c_id}"
        added_nodes.add(node_id)
        risk = ch.get("risk_score", 0)
        
        # Background: Crawl Status
        if ch.get("status", "").upper() == "DONE":
            bg_color = "#1e40af"
        else:
            bg_color = "#b45309"
            
        # Border: Risk Score
        if risk >= risk_policy.HIGH_RISK_THRESHOLD:
            border_color = "#dc2626"
            border_width = 3
        elif risk >= risk_policy.MEDIUM_RISK_THRESHOLD:
            border_color = "#ca8a04"
            border_width = 2
        else:
            border_color = "#1e293b"
            border_width = 1
            
        color_dict = {
            "background": bg_color,
            "border": border_color,
            "highlight": {"background": bg_color, "border": border_color}
        }
            
        full_title = ch.get("title") or ch.get("username") or f"Channel {c_id}"
        
        # Truncate canvas label to prevent clashing text overlaps
        if show_canvas_labels:
            display_label = full_title[:18] + "..." if len(full_title) > 20 else full_title
            display_label += f" [{risk}]"
        else:
            display_label = ""

        tooltip = (
            f"Title: {html.escape(full_title)}\n"
            f"Username: @{html.escape(ch.get('username') or 'N/A')}\n"
            f"Members: {ch.get('member_count') or 0:,}\n"
            f"Language: {ch.get('language')}\n"
            f"Risk Score: {risk}/100\n"
            f"Classification: {ch.get('classifier_result')}"
        )
        
        net.add_node(
            node_id,
            label=display_label,
            title=tooltip,
            color=color_dict,
            borderWidth=border_width,
            size=18 + min(20, (ch.get("member_count") or 0) // 8000),
            shape="dot",
            font={"size": 11, "color": "#cbd5e1", "face": "sans-serif"}
        )

    # Add Edges
    for edge in aggregated_edges:
        if edge["edge_type"] not in selected_edge_types:
            continue
        
        src_node = f"channel:{edge['from_channel_id']}"
        target = edge["target"]
        # An integer target means the reference resolved to a real channel; a string means
        # it's a user / bot / not-yet-resolved mention. In channel-analysis mode we keep only
        # channel→channel edges, which both declutters and stabilises the graph.
        if channels_only and not isinstance(target, int):
            continue
        tgt_node = f"channel:{target}" if isinstance(target, int) else str(target)

        # Respect the render cap: don't let edge targets re-inflate the node set past it.
        # Edges whose target isn't drawn are simply skipped by the guard further down.
        if tgt_node not in added_nodes and len(added_nodes) < max_nodes:
            if isinstance(target, int) and target in channel_dict:
                ch = channel_dict[target]
                if ch.get("risk_score", 0) >= min_risk:
                    full_title = ch.get("title") or f"Channel {target}"
                    lbl = (full_title[:18] + "...") if (show_canvas_labels and len(full_title) > 20) else (full_title if show_canvas_labels else "")
                    net.add_node(
                        tgt_node,
                        label=lbl,
                        title=f"Title: {full_title}",
                        color={"background": "#b45309", "border": "#1e293b"}, # Treat target-only as pending
                        borderWidth=1,
                        size=14,
                        shape="dot"
                    )
                    added_nodes.add(tgt_node)
            elif str(target).startswith("bot:"):
                # Bots are a shared infrastructure entity: one node per bot, linked to
                # every channel that references it (the operator pivot).
                bot_name = str(target)[4:]
                lbl = f"🤖 {bot_name}"[:18] if show_canvas_labels else ""
                net.add_node(
                    tgt_node,
                    label=lbl,
                    title=f"Bot: @{bot_name}",
                    color={"background": "#7c3aed", "border": "#1e293b"},
                    borderWidth=1,
                    size=12,
                    shape="triangle"
                )
                added_nodes.add(tgt_node)
            elif entity_kinds.get(str(target).lower()) == "bot":
                uname = str(target)
                lbl = f"🤖 {uname}"[:18] if show_canvas_labels else ""
                net.add_node(
                    tgt_node, label=lbl, title=f"Bot: @{uname}",
                    color={"background": "#7c3aed", "border": "#1e293b"},
                    borderWidth=1, size=12, shape="triangle",
                )
                added_nodes.add(tgt_node)
            else:
                lbl = str(target)[:16] if show_canvas_labels else ""
                net.add_node(
                    tgt_node,
                    label=lbl,
                    title=f"Reference Target: {target}",
                    color={"background": "#475569", "border": "#1e293b"},
                    borderWidth=1,
                    size=10,
                    shape="diamond"
                )
                added_nodes.add(tgt_node)

        if src_node in added_nodes and tgt_node in added_nodes:
            e_type = edge["edge_type"]
            edge_color = "#475569" if e_type == "forward" else ("#334155" if e_type == "link" else "#64748b")
            
            dashes = False
            if e_type == "mention":
                dashes = True
            elif e_type == "link":
                dashes = [2, 4]
            elif e_type == "whatsapp":
                edge_color = "#16a34a"
                dashes = [4, 4]
            elif e_type == "bot":
                edge_color = "#7c3aed"
                dashes = [1, 3]

            clean_src = src_node.replace("channel:", "")
            clean_tgt = tgt_node.replace("channel:", "")
            
            net.add_edge(
                src_node,
                tgt_node,
                title=f"Channel {clean_src} {e_type}ed {clean_tgt}\nOccurrences: {edge['count']}\nFirst: {edge['first_seen']}\nLast: {edge['last_seen']}",
                value=max(1, min(5, edge["count"])),
                color=edge_color,
                dashes=dashes
            )

    st.subheader("Network Graph Canvas")
    st.caption("Directed graph representing discovery relationships. Information is flowing opposite to the arrows (Source channel discovered Target channel).")
    
    _high = risk_policy.HIGH_RISK_THRESHOLD
    _med = risk_policy.MEDIUM_RISK_THRESHOLD
    st.markdown(f"""
    <div class="legend-container">
        <div class="legend-group">
            <div class="legend-title">Exploration Status (Fill)</div>
            <div class="legend-item"><div class="legend-node" style="background-color: #1e40af; border: 1px solid #1e293b;"></div> Crawled (Messages fetched)</div>
            <div class="legend-item"><div class="legend-node" style="background-color: #b45309; border: 1px solid #1e293b;"></div> Pending (Discovered, waiting)</div>
            <div class="legend-item"><div class="legend-node" style="background-color: #475569; border: 1px solid #1e293b; border-radius: 2px; transform: rotate(45deg);"></div> Unresolved Mention</div>
        </div>
        <div class="legend-group">
            <div class="legend-title">Risk Score (Border)</div>
            <div class="legend-item"><div class="legend-node" style="background-color: transparent; border: 3px solid #dc2626;"></div> High Risk ({_high}+)</div>
            <div class="legend-item"><div class="legend-node" style="background-color: transparent; border: 2px solid #ca8a04;"></div> Medium Risk ({_med}-{_high - 1})</div>
            <div class="legend-item"><div class="legend-node" style="background-color: transparent; border: 1px solid #1e293b;"></div> Low Risk (0-{_med - 1})</div>
        </div>
        <div class="legend-group">
            <div class="legend-title">Connection Type (Edge)</div>
            <div class="legend-item"><div class="legend-edge" style="background-color: #475569;"></div> Forward</div>
            <div class="legend-item"><div class="legend-edge" style="border-bottom: 2px dashed #64748b; background-color: transparent;"></div> Mention</div>
            <div class="legend-item"><div class="legend-edge" style="border-bottom: 2px dotted #334155; background-color: transparent;"></div> Link</div>
            <div class="legend-item"><div class="legend-edge" style="border-bottom: 2px dashed #16a34a; background-color: transparent;"></div> WhatsApp</div>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    # Absolute, so this no longer depends on the process's working directory.
    html_file = str(paths.GRAPH_CANVAS_HTML)
    net.save_graph(html_file)
    with open(html_file, "r", encoding="utf-8") as f:
        graph_html = f.read()

    # Inject Vis.js node click listener and reset button into canvas HTML
    click_script = """
    <script type="text/javascript">
    if (typeof network !== 'undefined') {
        network.on("click", function(params) {
            if (params.nodes && params.nodes.length > 0) {
                var nodeVal = String(params.nodes[0]);
                var cleanId = nodeVal.replace("channel:", "");
                try {
                    var parentUrl = new URL(window.parent.location.href);
                    parentUrl.searchParams.set("selected_node", cleanId);
                    window.parent.location.href = parentUrl.toString();
                } catch(e) {
                    console.log("Click navigation error:", e);
                }
            }
        });

        // Freeze physics once the layout settles so it stops wobbling. Dragging a node
        // afterwards won't re-trigger the oscillation.
        network.on("stabilizationIterationsDone", function() {
            network.setOptions({ physics: false });
        });
        setTimeout(function() { try { network.setOptions({ physics: false }); } catch (e) {} }, 6000);

        // Add floating Reset View button
        var btn = document.createElement("button");
        btn.innerHTML = "⌂ Reset View";
        btn.style.position = "absolute";
        btn.style.top = "15px";
        btn.style.left = "15px";
        btn.style.zIndex = "9999";
        btn.style.padding = "6px 12px";
        btn.style.background = "#1e293b";
        btn.style.color = "#cbd5e1";
        btn.style.border = "1px solid #334155";
        btn.style.borderRadius = "4px";
        btn.style.cursor = "pointer";
        btn.style.fontFamily = "sans-serif";
        btn.style.fontSize = "12px";
        btn.style.boxShadow = "0 2px 4px rgba(0,0,0,0.2)";
        btn.onclick = function() {
            network.fit();
        };
        document.body.appendChild(btn);
    }
    </script>
    </body>
    """
    graph_html = graph_html.replace("</body>", click_script)
    components.html(graph_html, height=500, scrolling=False)

    st.divider()

    # --- Investigation Inspector Panel ---
    st.header("Investigation Inspector")
    
    # Three tabs since 2026-08-10. The fourth was "ClickHouse Analytics & Search", and it
    # was the reason ClickHouse had to go rather than merely be tidied: it called itself a
    # PostgreSQL fallback and there was no fallback. Searching `casino` returned "Found 0
    # matching message records" against 3,740 real matches in `message_evidence`. Reverse
    # Lookup answers that question properly, over every selector kind.
    tab1, tab2, tab4 = st.tabs([
        "Channel Node Inspection", "Network Edge Inspection", " Extracted IOCs",
    ])

    with tab1:
        query_node = st.query_params.get("selected_node")
        node_options = {}
        default_index = 0
        
        for c_id, ch in channel_dict.items():
            label = f"{ch.get('title') or 'Untitled'} (@{ch.get('username') or 'N/A'}) - Score: {ch.get('risk_score')}/100 [{ch.get('classifier_result')}]"
            node_options[label] = c_id
            if query_node and (str(c_id) == str(query_node) or (ch.get('username') and ch.get('username').lower() == str(query_node).lower())):
                default_index = len(node_options) - 1

        for edge in aggregated_edges:
            target = edge["target"]
            if not isinstance(target, int) and target not in node_options.values():
                label = f"Unresolved: {target}"
                node_options[label] = target
                if query_node and str(target) == str(query_node):
                    default_index = len(node_options) - 1

        selected_label = st.selectbox("Select Channel Entity:", list(node_options.keys()), index=default_index)
        
        if selected_label:
            ch_id = node_options[selected_label]
            
            if isinstance(ch_id, str):
                st.info("This is an unresolved mention. No detailed metadata or messages have been collected yet.")
                st.markdown(f"**Raw Identifier:** `{ch_id}`")
            else:
                ch = channel_dict[ch_id]
                detail = load_channel_detail(active_run, ch_id, ch.get("username"))
                risk = ch.get("risk_score", 0)
                res = ch.get("classifier_result", "Unclassified")

                # ---- Verdict banner (plain-language, for non-technical teammates) ----
                vclass, vicon, vmsg = _verdict_meta(res)
                uname = ch.get("username")
                tme = ch.get("tme_link") or None
                title_txt = html.escape(ch.get("title") or "Untitled Channel")
                if uname:
                    handle = f'<a href="{tme}" target="_blank" style="color:inherit">@{html.escape(uname)}</a>'
                elif tme:
                    # Private channel: the invite we found it through is the only way in.
                    handle = f'<a href="{tme}" target="_blank" style="color:inherit">private · invite link</a>'
                else:
                    handle = "private · no invite link captured"
                st.markdown(
                    f'<div class="verdict {vclass}"><h2>{vicon} {res} · {risk}/100</h2>'
                    f'<div class="sub"><b>{title_txt}</b> · {handle} · {vmsg}</div></div>',
                    unsafe_allow_html=True)

                # ---- Top row: identity + per-channel export ----
                id_col, exp_col = st.columns([3, 1])
                with id_col:
                    members = ch.get("member_count") or 0
                    bits = [f"**ID** `{ch.get('channel_id')}`", f"**Members** {members:,}",
                            f"**Language** {ch.get('language')}", f"**Status** {ch.get('status')}"]
                    if ch.get("first_seen"):
                        bits.append(f"**First seen** {str(ch.get('first_seen'))[:10]}")
                    if detail["aliases"]:
                        bits.append("**Aliases** " + ", ".join(f"@{a}" for a in detail["aliases"]))
                    st.markdown(" · ".join(bits))
                    if tme:
                        st.markdown(f"🔗 [Open in Telegram]({tme})")
                with exp_col:
                    rep = _channel_report(ch, detail)
                    safe = (uname or str(ch_id))
                    st.download_button("⬇ JSON report", json.dumps(rep, indent=2, ensure_ascii=False),
                                       file_name=f"channel_{safe}.json", mime="application/json",
                                       key=f"rep_json_{ch_id}", use_container_width=True)
                    st.download_button("⬇ HTML report", _channel_report_html(rep),
                                       file_name=f"channel_{safe}.html", mime="text/html",
                                       key=f"rep_html_{ch_id}", use_container_width=True)
                    # Hand-off to the Investigation page, pre-loaded with this channel. A plain
                    # relative link (not st.page_link) because only a link can carry the
                    # ?channel= parameter across the page switch.
                    st.markdown(f'<a href="Investigation?channel={ch_id}" target="_self" '
                                f'class="inv-link">🔎 Open full investigation →</a>',
                                unsafe_allow_html=True)

                st.progress(min(1.0, risk / 100.0))
                if ch.get("description"):
                    with st.expander("Channel description"):
                        st.write(ch.get("description"))

                st.divider()

                # ---- Incriminating evidence, grouped by the 3-tier risk architecture ----
                ev_col, op_col = st.columns([3, 2])
                with ev_col:
                    st.subheader("Risk Evidence")
                    st.caption("Why this channel scored the way it did — grouped by severity.")
                    _render_tiered_evidence(ch.get("classifier_reasons"))

                with op_col:
                    st.subheader("Operators & Infrastructure")
                    st.caption("Shared operators/bots are strong same-owner links.")
                    if detail["admins"]:
                        st.markdown("**Admins / Owners**")
                        for a in detail["admins"]:
                            name = a.get("username") or a.get("display_name") or str(a.get("tg_user_id"))
                            role = "👑 owner" if a.get("role") == "creator" else "admin"
                            link = f"[{name}](https://t.me/{a['username']})" if a.get("username") else f"`{name}`"
                            shared = f" · also in {a['also_channels']} channel(s)" if a.get("also_channels") else ""
                            st.markdown(f"- {link} — {role}{shared}")
                    else:
                        st.caption("No admins/owners captured (channel may hide them).")
                    if detail["bots"]:
                        st.markdown("**Bots**")
                        for b in detail["bots"]:
                            shared = f" · also in {b['also_channels']} channel(s)" if b.get("also_channels") else ""
                            st.markdown(f"- [@{b['username']}](https://t.me/{b['username']}) — {b.get('mention_count', 0)}×{shared}")

                st.divider()

                # ---- Copy-friendly, clickable IOC lists ----
                st.subheader("Extracted Indicators (IOCs)")
                st.caption("Click any item to open it; use the “copy all” expander under each list to grab the whole set as text.")
                i_left, i_right = st.columns(2)
                with i_left:
                    _render_clickable_iocs("Domains", detail["domains"], "domain", f"d_{ch_id}")
                    _render_clickable_iocs("URLs", detail["urls"], "url", f"u_{ch_id}")
                    _render_clickable_iocs("Emails", detail["emails"], "email", f"e_{ch_id}")
                with i_right:
                    _render_clickable_iocs("Phone numbers", detail["phones"], "phone", f"p_{ch_id}")
                    _render_clickable_iocs("Crypto wallets", detail["wallets"], "wallet", f"w_{ch_id}")
                    _render_clickable_iocs("UPI IDs (payment rail)", detail["upis"], "upi", f"upi_{ch_id}")

                st.divider()

                # ---- Network connections (walk the graph from this node) ----
                st.subheader("Network Connections")
                cn_out, cn_in = st.columns(2)
                with cn_out:
                    st.markdown(f"**Outbound — this channel points to ({len(detail['conn_out'])})**")
                    if detail["conn_out"]:
                        for c in detail["conn_out"][:40]:
                            tgt_id = c.get("to_channel_id")
                            if tgt_id and tgt_id in channel_dict:
                                tname = channel_dict[tgt_id].get("title") or channel_dict[tgt_id].get("username") or tgt_id
                                label = f"[{html.escape(str(tname))}](?selected_node={tgt_id})"
                            else:
                                label = f"`{html.escape(str(c.get('ref_key')))}`"
                            st.markdown(f"- {label} · _{c['edge_type']}_ · {c['cnt']}×")
                    else:
                        st.caption("None recorded.")
                with cn_in:
                    st.markdown(f"**Inbound — points to this channel ({len(detail['conn_in'])})**")
                    if detail["conn_in"]:
                        for c in detail["conn_in"][:40]:
                            src_id = c.get("from_channel_id")
                            if src_id in channel_dict:
                                sname = channel_dict[src_id].get("title") or channel_dict[src_id].get("username") or src_id
                                label = f"[{html.escape(str(sname))}](?selected_node={src_id})"
                            else:
                                label = f"`channel {src_id}`"
                            st.markdown(f"- {label} · _{c['edge_type']}_ · {c['cnt']}×")
                    else:
                        st.caption("None recorded.")

                st.divider()

                # ---- Message evidence log, with matched risk keywords highlighted ----
                msgs = ch.get("messages", [])
                st.subheader(f"Message Evidence Log ({len(msgs)} records)")
                highlight_terms = []
                for r in _reasons_norm(ch.get("classifier_reasons")):
                    highlight_terms.extend(r.get("matched") or [])
                if msgs:
                    msg_search = st.text_input("Filter message evidence log:", "", key=f"msg_search_{ch_id}")
                    filtered_msgs = [m for m in msgs if not msg_search or msg_search.lower() in (m.get("raw_text") or "").lower()]
                    st.caption(f"Showing {min(len(filtered_msgs), 50)} of {len(filtered_msgs)} matching ({len(msgs)} total)")
                    for m in filtered_msgs[:50]:
                        text = m.get("raw_text", "")
                        body = _highlight(text or "[No Text Content]", highlight_terms)
                        st.markdown(f'''
                        <div class="evidence-card">
                            <div class="evidence-meta">Message ID: {m['message_id']} | Date: {m.get('message_date') or 'N/A'} | Media Attachment: {'Yes' if m.get('has_media') else 'No'}</div>
                            <div class="evidence-text">{body}</div>
                        </div>
                        ''', unsafe_allow_html=True)
                    if len(filtered_msgs) > 50:
                        st.info("Display capped at 50 messages. Use filter search to refine results.")
                else:
                    st.info("No message evidence records stored for this channel.")

    with tab2:
        edge_options = {}
        for idx, e in enumerate(aggregated_edges):
            src_name = channel_dict.get(e["from_channel_id"], {}).get("title") or f"Channel {e['from_channel_id']}"
            tgt = e["target"]
            tgt_name = channel_dict.get(tgt, {}).get("title") if isinstance(tgt, int) and tgt in channel_dict else str(tgt)
            label = f"{src_name} -> {tgt_name} [{e['edge_type']}] (Count: {e['count']})"
            edge_options[label] = e

        selected_edge_label = st.selectbox("Select Network Edge:", list(edge_options.keys()))

        if selected_edge_label:
            edge = edge_options[selected_edge_label]
            
            e_col1, e_col2 = st.columns(2)
            with e_col1:
                st.markdown(f"**Source Channel ID:** `{edge['from_channel_id']}`")
                st.markdown(f"**Target Reference:** `{edge['target']}`")
                st.markdown(f"**Reference Key:** `{edge['ref_key']}`")
            with e_col2:
                st.markdown(f"**Relationship Type:** `{edge['edge_type']}`")
                st.markdown(f"**Total Occurrences:** `{edge['count']}`")
                st.markdown(f"**First Observed:** {edge['first_seen']}")
                st.markdown(f"**Last Observed:** {edge['last_seen']}")

            st.subheader("Message Provenance")
            # Fetched for the selected edge only. Previously every aggregated edge carried its
            # own list of raw rows, which meant all 514k of them were resident to serve the one
            # an analyst clicks.
            evidence = load_edge_evidence(active_run, edge["from_channel_id"],
                                          edge["edge_type"], edge["target"])
            for ev in evidence:
                st.markdown(f"""
                <div class="evidence-card">
                    <div class="evidence-meta">Edge Record ID: {ev['id']} | Source Message ID: {ev['message_id']} | Date: {ev.get('message_date')}</div>
                    <div>Relationship: <code>{ev['edge_type']}</code> to <code>{ev['ref_key']}</code></div>
                </div>
                """, unsafe_allow_html=True)

    with tab4:
        st.subheader("🧬 Extracted IOCs")
        st.caption("Every indicator extracted from crawled messages in this run, straight from PostgreSQL. "
                   "Mentions = times seen; Channels = distinct channels it appeared in (shared indicators link operators).")

        iocs = load_iocs(active_run)
        m = st.columns(8)
        m[0].metric("Domains", len(iocs["domains"]))
        m[1].metric("URLs", len(iocs["urls"]))
        m[2].metric("Emails", len(iocs["emails"]))
        m[3].metric("Phones", len(iocs["phones"]))
        m[4].metric("UPI IDs", len(iocs["upis"]))
        m[5].metric("Wallets", len(iocs["wallets"]))
        m[6].metric("Bots", len(iocs["bots"]))
        m[7].metric("Admins/Owners", len(iocs["admins"]))

        ioc_search = st.text_input("Filter indicators (substring match)", "", key="ioc_search").strip().lower()
        st.divider()

        left, right = st.columns(2)
        with left:
            _render_ioc_section("Domains", iocs["domains"], active_run, "domains", "Domain", ioc_search)
            _render_ioc_section("Emails", iocs["emails"], active_run, "emails", "Email", ioc_search)
            _render_ioc_section("Phone Numbers", iocs["phones"], active_run, "phones", "Phone", ioc_search)
        with right:
            _render_ioc_section("UPI IDs", iocs["upis"], active_run, "upis", "UPI ID", ioc_search)
            _render_ioc_section("Crypto Wallets", iocs["wallets"], active_run, "wallets", "Address", ioc_search)
            _render_ioc_section("Bots", iocs["bots"], active_run, "bots", "Bot", ioc_search)
            _render_ioc_section("Channel Admins / Owners", iocs["admins"], active_run, "admins", "Admin", ioc_search)
            _render_ioc_section("URLs", iocs["urls"], active_run, "urls", "URL", ioc_search)
