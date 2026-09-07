"""Rendering the classifier's findings: reason text, severity tiers, verdict wording.

Shared by the Dashboard and the Investigation page. They live in one module — rather than
each page keeping its own copy — because a Streamlit page cannot import another page's
module without re-running it, and two copies of the evidence rendering would drift apart the
first time the classifier gains a tier.

Moved from the flat `ui_common.py`, which predates the `crawler/` package layout. Every
caller was already in `crawler/presentation/streamlit/`, so this is a straight relocation
with no behavioural change.
"""

import html
import re
from crawler.application import channel_case


reason_text = channel_case.reason_text
#: One definition, in `application/channel_case.py`, because the case file and this page must
#: agree about what a classifier reason is -- two copies would drift and the drift would show
#: as a report disagreeing with the page it was generated from.
reasons_norm = channel_case.reasons_norm


TIER_META = [
    ("strong",     "🔴 Strong signals",     "tier-strong"),
    ("moderate",   "🟡 Moderate signals",   "tier-moderate"),
    ("contextual", "⚪ Contextual signals",  "tier-contextual"),
    ("info",       "ℹ️ Notes",              "tier-info"),
]

TIER_LABEL = {sev: heading for sev, heading, _ in TIER_META}


def tiered_evidence_html(reasons):
    """The classifier's reasoning as HTML, grouped by severity tier. Returns "" if empty."""
    by_sev = {}
    for r in reasons_norm(reasons):
        by_sev.setdefault(r.get("severity", "info"), []).append(r)
    out = []
    for sev, heading, css in TIER_META:
        group = by_sev.get(sev)
        if not group:
            continue
        out.append(f"<p style='margin:10px 0 2px 0'><b>{heading}</b></p>")
        for r in group:
            cat = html.escape(r.get("category") or "")
            detail = html.escape(r.get("detail") or "")
            pts = r.get("points") or 0
            pts_html = f'<span class="tier-pts">+{pts} pts</span>' if pts else ""
            cat_html = f'<span class="tier-cat">{cat}</span> {pts_html}' if cat else pts_html
            kws = "".join(f'<span class="kw">{html.escape(str(m))}</span>'
                          for m in (r.get("matched") or []))
            out.append(f'<div class="tier {css}">{cat_html}'
                       f'<div class="tier-detail">{detail}</div>{kws}</div>')
    return "".join(out)


def render_tiered_evidence(st, reasons):
    """Renders the incriminating evidence grouped by the 3-tier severity architecture."""
    body = tiered_evidence_html(reasons)
    if body:
        st.markdown(body, unsafe_allow_html=True)
    else:
        st.caption("No indicators recorded.")


def verdict_meta(classifier_result):
    """(css class, icon, plain-language line) for a classification — for non-technical readers."""
    res = classifier_result or ""
    if "High" in res:
        return "verdict-high", "🔴", "Strong evidence of gambling / betting promotion."
    if "Medium" in res:
        return "verdict-med", "🟡", "Some risk indicators present — review recommended."
    if "Low" in res:
        return "verdict-low", "🟢", "No significant risk indicators found."
    return "verdict-none", "⚪", "Not enough data collected to classify yet."


def wallet_explorer(wtype, addr):
    """Public block-explorer URL for a wallet address, or None for unknown chains."""
    w = (wtype or "").upper()
    if w == "BTC":
        return f"https://www.blockchain.com/btc/address/{addr}"
    if w in ("ETH", "BSC"):
        return f"https://etherscan.io/address/{addr}"
    if w == "TRX":
        return f"https://tronscan.org/#/address/{addr}"
    if w == "LTC":
        return f"https://blockchair.com/litecoin/address/{addr}"
    return None


def highlight(text, terms):
    """HTML-escapes text, then wraps any matched keyword in <mark> (case-insensitive)."""
    esc = html.escape(text or "")
    seen = set()
    for t in sorted([t for t in terms if t], key=len, reverse=True):
        tl = str(t).lower()
        if tl in seen:
            continue
        seen.add(tl)
        try:
            esc = re.sub(f"({re.escape(html.escape(str(t)))})", r"<mark>\1</mark>", esc,
                         flags=re.IGNORECASE)
        except re.error:
            pass
    return esc
