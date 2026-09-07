"""Reverse Lookup — paste anything, get everything the corpus holds about it.

Every other page starts from a channel. Leads do not: they arrive as a domain, a wallet, a
UPI ID, half a referral code, a phone number from a complaint or a takedown notice, and the
question is who was pushing it.

**One search, every kind at once, down to the message.** The page used to run one kind at a
time — `selectors.detect` picked a best guess and the other readings became buttons an analyst
had to press and re-search — and it stopped at "twelve channels, 340 mentions". Three sections
answer the question now, and they are deliberately in this order:

1. **Matches** — what matched, across all eight kinds. Tiered, because an exact hit and a
   substring hit are different claims about evidence and a report will quote one of them.
2. **Channels** — who posted them, and which values each one posted.
3. **Where it was found** — the messages. The thing that actually goes in the report, and the
   part that previously meant leaving for the Investigation page and reading until you found
   it again.

Then **Also shared by these channels**, ranked by exclusivity rather than by count: ranked on
raw count every crypto lookup returns `x.com` and `etherscan.io` at the top, shared by 35 of 36
matched channels and by six hundred others, so they say nothing about *this* group.

**Message-text search is opt-in.** It answers a different question — who *said* this, not who
posted this identifier — and it costs a ~0.5 s scan of 129 MB that six or seven concurrent
analysts should not pay on every search. Measured, it earns its place: `satta` matches no
selector at all and nine messages in two channels.

**Nothing is capped silently.** A truncated result and a complete one look identical, and the
difference decides whether "nothing else matched" is a finding or an artefact. Every cap that
binds prints what it cut.

The export uses `exports.CHANNEL_COLUMNS` — the same fourteen leading columns as the
Dashboard's channel CSV — with this page's evidence columns appended after them, so two
exports from this app can be compared or concatenated.

**Results live in session state, not in a cache.** `st.download_button` triggers a rerun, so a
result recomputed only on submit would vanish the moment anyone clicked download.

A view module: `main()` runs per rerun and nothing may call `st.*` at module level.
"""

import csv
import hashlib
import io
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import streamlit as st

from crawler.application.lookup_selector import LABELS, SelectorQueryError
from crawler.domain.policy import bans
from crawler.domain.policy import risk as risk_policy
from crawler.domain.policy import search as policy
from crawler.domain.policy import selectors as sel
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation import client
from crawler.presentation.streamlit import context, deps, exports, reports

_CSS = """
<style>
    .main .block-container { padding-top: 1.2rem; max-width: 96%; }
    .rl-hosts { background:#0f172a; border:1px solid #334155; border-radius:6px;
                padding:10px 14px; margin:4px 0 10px 0; font-family:monospace;
                font-size:0.85rem; line-height:1.9; word-break:break-all; }
    .rl-note { color:#94a3b8; font-size:0.8rem; }
    .rl-empty { background:#1e293b; border:1px solid #334155; border-left:3px solid #64748b;
                border-radius:4px; padding:12px 16px; margin-bottom:10px; }
    .rl-kind { background:#0f172a; border:1px solid #334155; border-left:3px solid #3b82f6;
               border-radius:4px; padding:8px 14px; margin-bottom:10px; font-size:0.88rem; }
    .rl-msg { background:#0f172a; border:1px solid #334155; border-radius:4px;
              padding:10px 14px; margin-bottom:8px; font-size:0.85rem; }
    .rl-msg-head { color:#94a3b8; font-size:0.78rem; margin-bottom:6px; }
    .rl-msg-body { white-space:pre-wrap; word-break:break-word; line-height:1.5; }
    .rl-msg-body mark { background:#facc15; color:#0f172a; padding:0 2px; border-radius:2px; }
</style>
"""

_STATE_KEY = "_reverse_lookup_state"

#: This page's columns, appended after `exports.CHANNEL_COLUMNS` — never inserted among them.
#: `query_kind` is now `matched_kinds`: a universal search can match a channel on a wallet and
#: a domain at once, and an export of channels sharing a wallet is different evidence from one
#: of channels sharing a domain. A file found on a share six months later has to say which.
_EXTRA_COLUMNS = [
    "query",
    "matched_kinds",
    "campaigns",
    "matched_values",
    "promotion_mentions",
    "promoting_messages",
    "first_promoted_at",
    "last_promoted_at",
    "last_observed",
    "targets_india",
    "last_crawled",
]

#: Columns for the co-occurrence export — the operator-clustering evidence.
_SHARED_COLUMNS = ["query", "kind", "value", "channels_sharing", "channels_total",
                   "exclusivity", "mentions", "first_at", "last_at", "channel_ids"]

#: Columns for the sightings export — the message-level evidence.
_SIGHTING_COLUMNS = ["query", "tier_source", "kind", "value", "channel_id", "channel_title",
                     "username", "message_id", "message_date", "message_link", "has_media",
                     "text"]

#: Columns for the matches export — what matched and how strongly.
_MATCH_COLUMNS = ["query", "tier", "kind", "value", "channels", "mentions", "first_at",
                  "last_at", "channel_ids"]

#: Query parameters that carry an affiliate or referral identifier. A code shared by several
#: channels is the cleanest evidence in the dataset that one affiliate is running all of them.
_REFERRAL_PARAMS = {"ref", "code", "refcode", "invite", "invitecode", "aff", "affiliate",
                    "agent", "promo", "promocode", "r", "inviter", "referral", "utm_source"}

_RISK_FILTERS = {
    "All": 0,
    f"High + Medium (≥{risk_policy.MEDIUM_RISK_THRESHOLD})": risk_policy.MEDIUM_RISK_THRESHOLD,
    f"High only (≥{risk_policy.HIGH_RISK_THRESHOLD})": risk_policy.HIGH_RISK_THRESHOLD,
}

_PLACEHOLDER = ("fair247play.fun  ·  rummy  ·  0x21cD589a98…  ·  merchant@okaxis  ·  "
                "https://toprummy.cc/?code=ABC  ·  @channelname  ·  a SHA-256")

#: Kinds whose stored value is not worth showing as a list of "exact values" —
#: a hash is the same string as the query and the table would say nothing.
_NO_VALUE_TABLE = frozenset({sel.IMAGE_SHA256, sel.APK_SHA256, sel.TG_INVITE})

#: How many messages are rendered in full, with the match highlighted. The rest stay in the
#: table above and in the CSV — reading is a different activity from scanning, and 300
#: formatted cards is neither.
_READABLE_MESSAGES = 12

#: How many images are rendered as cards, with a thumbnail. The rest stay in the CSV — a
#: thumbnail is a decode plus a downscale each, and a hundred of them is a slow page for a
#: section that is skimmed.
_IMAGE_CARDS = 24


def main():
    st.markdown(_CSS, unsafe_allow_html=True)
    st.title("Reverse Lookup")


    actor = context.current_actor()
    run = context.selected_run()

    _render_form(actor, run)

    state = st.session_state.get(_STATE_KEY) or {}
    if state.get("error"):
        st.warning(state["error"])
        return

    result = state.get("result")
    if result is None:
        _render_intro()
        return

    _render_reading(actor, run, result)
    _render_notes(result)

    if not result.found:
        _render_empty(actor, run, result)
        return

    _render_summary(result)
    for section in result.sections:
        _render_section(result, section)
    _render_shared(result)
    _render_report(result)


# ------------------------------------------------------------------------------ search
def _render_form(actor, run):
    with st.form("reverse_lookup_form"):
        text = st.text_input(
            "Search", placeholder=_PLACEHOLDER,
            help="Anything the crawler extracts, whole or partial. Defanged forms "
                 "(fair247play[.]fun, hxxps://) are accepted, and every kind is searched at "
                 "once — you do not have to say what you pasted.")
        left, middle, right = st.columns([1, 1, 1])
        include_subdomains = left.checkbox(
            "Include subdomains", value=True,
            help="When the paste reads as a website, also match hosts beneath it — "
                 "casino.sharkroll.io for sharkroll.io. Operators spread infrastructure "
                 "across subdomains.")
        include_message_text = middle.checkbox(
            "Also search messages and image text", value=False,
            help="Searches the words of every stored message AND the OCR text read out of "
                 "every stored image — 50,117 of them carry readable text, and none of it is "
                 "reachable any other way. Both are sequential scans (~0.9s together), so "
                 "they are off by default rather than paid on every search.")
        submitted = right.form_submit_button("Search", type="primary",
                                             use_container_width=True)

    if submitted:
        _search(actor, run, text, include_subdomains=include_subdomains,
                include_message_text=include_message_text)

    _render_image_search(actor, run)
    _render_apk_search(actor, run)


def _render_image_search(actor, run):
    """Reverse image search: upload a creative, get the channels that posted it.

    An image is the one selector an analyst cannot type, so it gets its own control. The file
    is hashed in the browser session and never stored — the hash is the query, and the image
    itself is only shown back so it is obvious what was searched.

    **Exact bytes.** A re-encoded, resized or watermarked copy of the same creative has a
    different SHA-256 and will not match, which is said plainly below rather than left for an
    analyst to infer from an empty result. Measured on this corpus, a perceptual hash would
    have linked one additional channel pair out of 48 — so the honest limitation is cheap and
    the fix for it is not yet worth building.
    """
    with st.expander("Search by image — upload a creative"):
        upload = st.file_uploader(
            "Image", type=["png", "jpg", "jpeg", "webp", "gif", "bmp"],
            key="rl_image", label_visibility="collapsed",
            help="The file is hashed and the hash is searched. Nothing is uploaded to the "
                 "crawler or stored.")
        st.caption("Matches the **exact file**. A re-encoded, cropped or watermarked copy of "
                   "the same creative hashes differently and will not be found — so 'no "
                   "match' means this exact file is not in the corpus, not that the picture "
                   "has never been posted.")
        if upload is None:
            return
        data = upload.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        preview, detail = st.columns([1, 3])
        preview.image(data, width=140)
        detail.code(digest, language=None)
        detail.caption(f"{len(data):,} bytes · SHA-256 above")
        if detail.button("Find channels that posted this image", type="primary",
                         key="rl_image_go"):
            _search(actor, run, digest, kind=sel.IMAGE_SHA256)
            st.rerun()


def _render_apk_search(actor, run):
    """Reverse APK search: upload an app, get the channels that handed it out.

    Same shape as the image search and the same honest limitation — the hash is of the exact
    bytes, so this finds literal file reuse. It matters more here: these operators build
    **per affiliate**, baking a referral code into the package, so two affiliates of one
    operator ship the same app under different hashes by design. A miss is therefore weaker
    evidence of "unrelated" than it looks, which is why it is stated on screen.

    Nothing is uploaded to the crawler and nothing is stored: the file is hashed in this
    session and only the hash is searched. The APK is never unpacked, installed or run.
    """
    with st.expander("Search by APK — upload an app"):
        upload = st.file_uploader(
            "APK", type=["apk"], key="rl_apk", label_visibility="collapsed",
            help="The file is hashed and the hash is searched. Nothing is uploaded to the "
                 "crawler, stored, unpacked or executed.")
        st.caption("Matches the **exact file**. These operators rebuild per affiliate with "
                   "the referral code baked in, so the same app from a different affiliate "
                   "hashes differently — 'no match' means this exact build is not in the "
                   "corpus, not that the app was never promoted.")
        if upload is None:
            return
        data = upload.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        st.code(digest, language=None)
        st.caption(f"{upload.name} · {len(data):,} bytes · SHA-256 above")
        if st.button("🔎 Find channels that promoted this APK", type="primary",
                     key="rl_apk_go"):
            _search(actor, run, digest, kind=sel.APK_SHA256)
            st.rerun()


def _search(actor, run, text, *, include_subdomains=True, include_message_text=False,
            kind=None):
    """Run the search and park the outcome in session state.

    Through `client.for_run`, not the use case directly: in this process that is the same
    call it always was, and with CRAWLER_API_URL set it is the API instead. Same result
    either way — `tests/test_client_parity.py` and the live differential hold them to it.
    """
    try:
        result = client.for_run(run).search(
            actor, text, kind=kind, include_subdomains=include_subdomains,
            include_message_text=include_message_text)
    except client.ApiError as exc:
        st.session_state[_STATE_KEY] = {"error": f"The API refused the search: {exc.detail}"}
        return
    except NotAuthorized as exc:
        st.session_state[_STATE_KEY] = {"error": str(exc)}
        return
    except SelectorQueryError as exc:
        st.session_state[_STATE_KEY] = {"error": str(exc)}
        return
    except Exception as exc:  # noqa: BLE001 - shown rather than raised into a traceback
        st.session_state[_STATE_KEY] = {"error": f"The search failed: {exc}"}
        return

    st.session_state[_STATE_KEY] = {"result": result,
                                    "subdomains": bool(include_subdomains)}


# ------------------------------------------------------------------------------ results
def _render_reading(actor, run, result):
    """What the paste was read as, and how to read it otherwise.

    Shown on every result, hit or miss. It matters less than it used to — every reading is now
    searched rather than only the best one — but it is still the line that tells an analyst
    whether an empty result means "not in the index" or "read as the wrong thing".
    """
    readings = result.readings
    if readings:
        names = " · ".join(f"<b>{_label(g.kind)}</b> ({g.why})" for g in readings)
        body = f"Read as {names}"
    else:
        body = ("Not recognised as any particular kind of identifier, so this was searched as "
                "<b>plain text</b> across every stored value")
    st.markdown(f"<div class='rl-kind'>{body}. "
                f"{result.searched:,} stored values searched.</div>", unsafe_allow_html=True)

    if len(readings) < 2:
        return
    st.caption("Search as one kind only:")
    columns = st.columns(min(4, len(readings)))
    for index, guess in enumerate(readings):
        if columns[index % len(columns)].button(f"Only {_label(guess.kind)}",
                                                key=f"rl_only_{guess.kind}",
                                                use_container_width=True):
            _search(actor, run, result.raw, kind=guess.kind)
            st.rerun()


def _render_notes(result):
    """Anything that was capped or skipped. Never left for the analyst to infer."""
    for note in result.notes:
        st.warning(note)


def _render_summary(result):
    """What came back, counted per section rather than as one merged total.

    The headline is deliberately the number of *sections that answered*, not a total across
    them: one website matched by forty channels and forty websites matched by one are the same
    number added up, and they are completely different findings.
    """
    filled = result.filled_sections
    channels = {c["channel_id"]: c for c in result.channels}
    for section in result.sections:
        for channel in section.channels:
            channels.setdefault(channel["channel_id"], channel)
    high = sum(1 for c in channels.values()
              if (c.get("risk_score") or 0) >= risk_policy.HIGH_RISK_THRESHOLD)
    medium = sum(1 for c in channels.values()
                if risk_policy.MEDIUM_RISK_THRESHOLD <= (c.get("risk_score") or 0)
                < risk_policy.HIGH_RISK_THRESHOLD)

    st.subheader(f"`{result.raw}` matched in {len(filled)} "
                 f"section{'s' if len(filled) != 1 else ''}")
    columns = st.columns(4)
    columns[0].metric("Channels involved", len(channels))
    columns[1].metric("🔴 High risk", high)
    columns[2].metric("🟡 Medium risk", medium)
    columns[3].metric("Values matched", sum(len(s.rows) for s in filled))

    _render_channel_export(result)

    parts = [f"{s.label}: {len(s.rows):,}" for s in filled]
    tiers = result.tiers_matched
    parts += [f"{policy.TIER_LABELS.get(t, t)}: {n}" for t, n in
              sorted(tiers.items(), key=lambda kv: policy.TIER_RANK.get(kv[0], 9))]
    st.caption(" · ".join(parts))

    if high == 0 and medium == 0 and channels:
        st.caption("No channel here scores 30 or above. That is not the same as clean — see "
                   "the note under the channel table.")


def _render_channel_export(result):
    """Every channel this search touched, in the shared 14-column shape.

    Kept as one file across all the sections rather than one per section. `exports.py` owns
    those columns precisely so a channel export from any page in this app can be diffed or
    concatenated with another — splitting them per kind would break that for the one export
    analysts actually combine.
    """
    channels = {c["channel_id"]: c for c in result.channels}
    for section in result.sections:
        for channel in section.channels:
            channels.setdefault(channel["channel_id"], channel)
    if not channels:
        return
    rows = sorted(channels.values(),
                  key=lambda c: -(c.get("risk_score") or 0))
    st.download_button(
        f"⬇ All {len(rows)} channels in this search (CSV)",
        exports.channels_csv(rows, extra_columns=_EXTRA_COLUMNS,
                             extra_for=lambda c: _extra_cells(c, result)),
        file_name=f"channels_{_slug(result.raw)}.csv", mime="text/csv",
        key="rl_channels_csv", type="primary")
    st.caption(f"Same first {len(exports.CHANNEL_COLUMNS)} columns as the Dashboard's channel "
               f"export, then this search's evidence columns. Each section below has its own "
               f"CSV in its own shape.")


# ------------------------------------------------------------------- what matched
def _render_section(result, section):
    """One kind's panel. The shared shape for the six selector kinds; three have their own.

    Rendered even when empty, with the reason. A blank panel and an absent one mean different
    things — "no wallet matches, out of 10,799 collected" is a statement about the query, and
    "no APKs have been collected" is a statement about the crawl — and an analyst deciding what
    to do next needs to know which they are looking at.
    """
    st.divider()
    header, meta = st.columns([3, 1])
    header.subheader(section.label)

    if not section.searched:
        header.caption("Not searched — tick **Also search messages and image text** above.")
        return
    if not section.rows:
        header.caption(section.note)
        return

    shown = f"{len(section.rows):,}"
    meta.metric(policy.section_noun(section.kind).title(),
                shown if not section.truncated else f"{shown} of {section.total:,}")
    if section.truncated:
        header.caption(f"Showing the top {len(section.rows):,} of {section.total:,} — ranked "
                       f"by how many channels share each one, so what is cut is what fewest "
                       f"channels had in common.")

    if section.kind == policy.SECTION_CHANNEL:
        _render_channel_rows(section)
    elif section.kind == policy.SECTION_MESSAGE:
        _render_message_rows(result, section)
    elif section.kind == policy.SECTION_IMAGE:
        _render_image_rows(result, section)
    else:
        _render_value_rows(result, section)


# ------------------------------------------------------------- the six that share a shape
def _render_value_rows(result, section):
    """Matched values, and who posts each one — the question the page exists to answer."""
    rows = [{
        "Tier": row["tier"],
        "Value": row["value"],
        "Channels": row.get("channels_total") or row.get("channels") or 0,
        "Posted by": ", ".join(_name(c) for c in (row.get("promoting") or ())[:6]),
        "Sightings": row.get("mentions") or 0,
        "Top risk": max([(c.get("risk_score") or 0)
                         for c in (row.get("promoting") or ())] or [0]),
        "First": _date(row.get("first_at")),
        "Last": _date(row.get("last_at")),
        "Referral code": (_referral_code(row["value"])
                          if section.kind in (sel.URL, sel.DOMAIN) else ""),
    } for row in section.rows]

    st.dataframe(rows, use_container_width=True, hide_index=True, column_config={
        "Channels": st.column_config.NumberColumn(
            "Channels", help="How many channels posted this exact value"),
        "Top risk": st.column_config.NumberColumn("Top risk", format="%d/100",
                                                  help="The worst channel posting it"),
        "Posted by": st.column_config.TextColumn("Posted by", width="large"),
    })
    _section_download(result, section, rows)

    referrals = [r for r in rows if r["Channels"] > 1 and r["Referral code"]]
    if referrals:
        st.info(f"**{len(referrals)} referral link{'s' if len(referrals) != 1 else ''} shared "
                f"across channels.** The same code posted by different channels ties them to "
                f"one affiliate account.")


def _render_channel_rows(section):
    """Channels whose own name matched. The channel *is* the answer here, not a promoter."""
    st.caption("Matched on the channel's own title, current handle, or a handle it used "
               "before — a handle survives a rename, so an old one out of a complaint still "
               "resolves. **Which** field matched is shown, because a hit on a former handle "
               "means the channel has been renamed since somebody wrote that complaint.")
    rows = [{
        "Risk": ch.get("risk_score") or 0,
        "🇮🇳": "yes" if ch.get("targets_india") else "",
        "Matched on": ch.get("matched_on") or "",
        "Title": ch.get("title") or "Untitled",
        "Channel": ch.get("tme_link") or "",
        "Members": ch.get("member_count") or 0,
        "Evidence": ch.get("evidence_count") or 0,
        "Classification": ch.get("classifier_result") or "",
        "Set by": ch.get("risk_set_by") or "",
        "Former handles": ", ".join(ch.get("matched_aliases") or ()),
        "Status": _ban_label(ch) or ch.get("status") or "",
    } for ch in section.rows]
    st.dataframe(rows, use_container_width=True, hide_index=True, column_config={
        "Channel": st.column_config.LinkColumn("Channel",
                                               display_text=r"https?://t\.me/(.+)"),
        "Risk": st.column_config.NumberColumn("Risk", format="%d/100"),
    })


def _render_message_rows(result, section):
    """The posts themselves."""
    st.caption("Stored message text — what the channel actually published. Text inside "
               "images is a separate section; a phrase that only exists in a picture will "
               "not appear here.")
    rows = [{
        "Posted": _stamp(s.get("message_date")),
        "Channel": s.get("title") or f"channel {s.get('channel_id')}",
        "Message": policy.snippet(s.get("text") or "", result.raw)[0],
        "📎": "yes" if s.get("has_media") else "",
        "Open": s.get("message_link") or "",
    } for s in section.rows]
    st.dataframe(rows, use_container_width=True, hide_index=True, column_config={
        "Open": st.column_config.LinkColumn("Open", display_text="t.me ↗"),
        "Message": st.column_config.TextColumn("Message", width="large"),
    })
    _section_download(result, section, rows)
    _render_readable(result, section)


def _render_image_rows(result, section):
    """Pictures whose OCR text matched, with the channels that posted them.

    **OCR is derived, not evidence.** It is what a reader made of a picture and it gets things
    wrong — the sample above shows why the original is one click away and the hash is printed:
    an analyst quoting this needs to look at the image, not at the transcription.
    """
    st.caption(f"Read out of stored pictures by OCR, across {section.corpus:,} images that "
               f"carry readable text. **The transcription is machine-read and imperfect** — "
               f"open the image before quoting it. Paste a hash into *Search by image* above "
               f"to pivot to every channel carrying that exact file.")

    for row in section.rows[:_IMAGE_CARDS]:
        thumb, detail = st.columns([1, 4])
        with thumb:
            data = _thumbnail(row["sha256"])
            if data:
                st.image(data, width=120)
            else:
                st.caption("(image not on disk)")
        with detail:
            names = ", ".join(_name(c) for c in (row.get("promoting") or ())[:8])
            st.markdown(f"**{row['channels']} channel"
                        f"{'s' if row['channels'] != 1 else ''}** · posted {row['postings']}× · "
                        f"`{row['sha256'][:16]}…`")
            snippet, offset = policy.snippet(row.get("ocr_text") or "", result.raw, width=260)
            st.markdown(f"<div class='rl-msg'><div class='rl-msg-body'>"
                        f"{_highlight(snippet, offset, len(result.raw))}</div></div>",
                        unsafe_allow_html=True)
            if names:
                st.caption(f"Posted by {names}")

    if len(section.rows) > _IMAGE_CARDS:
        st.caption(f"{len(section.rows) - _IMAGE_CARDS} more in the CSV below.")
    _section_download(result, section, [{
        "sha256": r["sha256"], "channels": r["channels"], "postings": r["postings"],
        "ocr_text": r.get("ocr_text") or "",
        "channel_ids": " ".join(str(c) for c in r.get("channel_ids") or ()),
        "posted_by": ", ".join(_name(c) for c in (r.get("promoting") or ())),
    } for r in section.rows])


def _section_download(result, section, rows):
    """Per-section CSV. Each section is a different shape, so each gets its own file rather
    than one flattened export where most columns are blank for most rows."""
    if not rows:
        return
    buffer = io.StringIO()
    fieldnames = list(rows[0].keys())
    writer = csv.DictWriter(buffer, fieldnames=["query"] + fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({"query": result.raw, **row})
    st.download_button(
        f"⬇ {len(rows):,} {policy.section_noun(section.kind)} (CSV)", buffer.getvalue(),
        file_name=f"{section.kind}_{_slug(result.raw)}.csv", mime="text/csv",
        key=f"rl_csv_{section.kind}")


def _render_readable(result, section):
    """The first few messages in full, with the match highlighted."""
    shown = section.rows[:_READABLE_MESSAGES]
    if not shown:
        return
    with st.expander(f"Read the {len(shown)} most recent in full"):
        for sighting in shown:
            _render_message(sighting, result.raw)


def _render_message(sighting, query):
    needle = sighting.get("value") or query
    body, offset = policy.snippet(sighting.get("text") or "", needle,
                                  width=policy.SNIPPET_CHARS * 3)
    marked = _highlight(body, offset, len(needle))
    link = sighting.get("message_link")
    where = (f"<a href='{link}' target='_blank'>t.me ↗</a>" if link
             else f"message {sighting.get('message_id')}")
    head = (f"{_stamp(sighting.get('message_date'))} · "
            f"{_escape(sighting.get('title') or '')} · {where}")
    st.markdown(f"<div class='rl-msg'><div class='rl-msg-head'>{head}</div>"
                f"<div class='rl-msg-body'>{marked}</div></div>", unsafe_allow_html=True)


def _highlight(text, offset, length):
    """`text` HTML-escaped, with the match wrapped in `<mark>`.

    Escaping happens per fragment and *before* the tag is inserted. Escaping afterwards would
    turn the `<mark>` into visible text; not escaping at all would render whatever HTML an
    operator chose to put in a message, on a page an analyst is reading as evidence.
    """
    if offset < 0 or length <= 0:
        return _escape(text)
    end = offset + length
    return (_escape(text[:offset]) + "<mark>" + _escape(text[offset:end]) + "</mark>"
            + _escape(text[end:]))


def _escape(text):
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _name(channel):
    return channel.get("username") or channel.get("title") or str(channel.get("channel_id"))


def _ban_label(channel):
    """What we believe about this channel, and how sure we are.

    `bans.status` returns UNCHECKED rather than LIVE when nothing has verified the channel, so
    the common answer here is "not checked" — which is the honest one. This page is the reason
    the distinction matters: the request behind the whole system is to keep the channels that
    have **not** been taken down reverse-searchable, and a list that shows a dead channel and a
    live one identically cannot answer it.
    """
    state = bans.status(channel, now=datetime.now(timezone.utc))
    if state.state == bans.BANNED:
        return f"banned — {state.ban.label}" if state.ban else "banned"
    if state.state == bans.GONE:
        return "gone"
    if state.state == bans.LIVE:
        return "live (stale)" if state.is_stale else "live"
    return "not checked"


def _thumbnail(sha256):
    """Reuses the Investigation page's cached loader rather than a second implementation."""
    from crawler.presentation.streamlit.views.investigation import load_thumbnail
    try:
        return load_thumbnail(sha256, box=200)
    except Exception:  # noqa: BLE001 - a missing blob is not worth a broken page
        return None


def _render_report(result):
    """The search as a document — the same two containers the Investigation page produces.

    Built on demand rather than with the results: rendering runs a browser over the HTML, a
    second or so of work that would otherwise happen on every rerun of the page for the large
    majority of searches where nobody wants a document.

    Parked in session state because `st.download_button` triggers a rerun — rendering on click
    and offering the bytes in the same pass would discard them before anyone could press it.
    """
    from crawler.adapters.docx_report import MIME, DocxRenderer
    from crawler.adapters.reporting import ChromePdfRenderer, ReportRenderError
    from crawler.application import search_report

    st.divider()
    st.subheader("Report")
    st.caption("Every section above, **including the ones that found nothing** — a search that "
               "looked across wallets, UPI IDs and image text and came back empty on all three "
               "is a finding, and a document listing only the hits cannot show it. Carries the "
               "query, who ran it, when, and against how much of the index.")

    actor = context.current_actor()
    state_key = f"_search_report_{_slug(result.raw)}"
    ready = st.session_state.get(state_key) or {}

    left, right = st.columns(2)
    for column, label, renderer, key in (
            (left, "Generate report (PDF)", ChromePdfRenderer, "rl_pdf_go"),
            (right, "Generate report (Word)", DocxRenderer, "rl_docx_go")):
        with column:
            if st.button(label, use_container_width=True, key=key):
                try:
                    with st.spinner("Building the report — decoding images and rendering…"):
                        engine = renderer()
                        # Built here, not with the search: a decode plus a downscale per image
                        # is a couple of seconds nobody should pay on the large majority of
                        # searches where no document is wanted.
                        images = result.section(policy.SECTION_IMAGE)
                        thumbs = reports.thumbnail_uris(
                            [r["sha256"] for r in (images.rows if images else ())
                             [:search_report.ROWS_PER_SECTION]])
                        with deps.audit() as audit_log:
                            data = search_report.generate_search_report(
                                actor, context.selected_run(), result, renderer=engine,
                                thumbnails=thumbs, audit=audit_log)
                    ready = dict(ready)
                    ready[engine.FORMAT] = {
                        "bytes": data,
                        "name": search_report.report_filename(
                            result, extension=engine.EXTENSION)}
                    st.session_state[state_key] = ready
                    st.rerun()
                except NotAuthorized as exc:
                    st.warning(str(exc))
                except ReportRenderError as exc:
                    st.error(str(exc))
                except Exception as exc:  # noqa: BLE001 - shown, not a traceback
                    st.error(f"The report could not be built: {exc}")

    if ready.get("pdf"):
        reports.render_opener(ready["pdf"]["bytes"], ready["pdf"]["name"])
    if ready.get("docx"):
        reports.render_download(ready["docx"]["bytes"], ready["docx"]["name"], MIME,
                                key="rl_docx_dl")


# ------------------------------------------------------------- the operator-clustering part
def _render_shared(result):
    """What else the matched channels have in common — the finding, not the list."""
    if not result.shared:
        return
    st.divider()
    st.subheader("Also shared by these channels")
    st.caption("Ranked by how *exclusive* each one is, not by how many channels share it. "
               "An exclusivity of 1.00 means it appears in this group and nowhere else in the "
               "corpus — which is what identifies an operator. Ranking by raw count instead "
               "would put `x.com` and `etherscan.io` at the top of every crypto lookup.")

    rows = [{
        "Kind": row["kind"],
        "Value": row["value_norm"],
        "Shared by": row["channels"],
        "In corpus": row["everywhere"],
        "Exclusivity": round(row["exclusivity"], 2),
        "Mentions": row["mentions"],
    } for row in result.shared]

    st.dataframe(rows, use_container_width=True, hide_index=True, column_config={
        "Shared by": st.column_config.NumberColumn(
            "Shared by", help="How many of the matched channels have this"),
        "In corpus": st.column_config.NumberColumn(
            "In corpus", help="How many channels anywhere have it — the denominator"),
        "Exclusivity": st.column_config.NumberColumn(
            "Exclusivity", format="%.2f",
            help="Shared by ÷ in corpus. 1.00 means it appears nowhere else."),
    })

    exclusive = [r for r in result.shared if r["exclusivity"] >= 0.99 and r["channels"] >= 2]
    if exclusive:
        st.info(f"**{len(exclusive)} selector{'s' if len(exclusive) != 1 else ''} appear in "
                f"these channels and nowhere else in the corpus.** That is the strongest "
                f"available evidence that one operator runs all of them.")

    st.download_button(
        f"⬇ Download the {len(result.shared)} shared selectors (CSV)",
        _shared_csv(result), file_name=f"shared_with_{_slug(result.raw)}.csv",
        mime="text/csv", key="rl_shared_csv")


# ------------------------------------------------------------------------------- exports
def _matches_csv(result):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=_MATCH_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in result.matches:
        writer.writerow({
            "query": result.raw, "tier": row["tier"], "kind": row["kind"],
            "value": row["value"], "channels": row.get("channels") or 0,
            "mentions": row.get("mentions") or 0,
            "first_at": _stamp(row.get("first_at")), "last_at": _stamp(row.get("last_at")),
            "channel_ids": " ".join(str(c) for c in row.get("channel_ids") or ()),
        })
    return buffer.getvalue()


def _sightings_csv(result):
    """The message-level evidence, in full rather than snipped.

    The table shows a window around the match because a screen is small; the file carries the
    whole message, because what gets exported is what gets quoted.
    """
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=_SIGHTING_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in result.sightings:
        writer.writerow({
            "query": result.raw, "tier_source": row.get("source") or "",
            "kind": row.get("kind") or "", "value": row.get("value") or "",
            "channel_id": row.get("channel_id"), "channel_title": row.get("title") or "",
            "username": row.get("username") or "", "message_id": row.get("message_id"),
            "message_date": _stamp(row.get("message_date")),
            "message_link": row.get("message_link") or "",
            "has_media": bool(row.get("has_media")), "text": row.get("text") or "",
        })
    return buffer.getvalue()


def _shared_csv(result):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=_SHARED_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in result.shared:
        writer.writerow({
            "query": result.raw,
            "kind": row["kind"], "value": row["value_norm"],
            "channels_sharing": row["channels"], "channels_total": row["everywhere"],
            "exclusivity": round(row["exclusivity"], 4), "mentions": row["mentions"],
            "first_at": _stamp(row.get("first_at")), "last_at": _stamp(row.get("last_at")),
            "channel_ids": " ".join(str(c) for c in row.get("channel_ids") or ()),
        })
    return buffer.getvalue()


def _referral_code(value):
    """The affiliate identifier in a URL's query string, or ""."""
    try:
        params = parse_qs(urlparse(value if "//" in value else f"//{value}").query)
    except ValueError:
        return ""
    for name, values in params.items():
        if name.strip().lower() in _REFERRAL_PARAMS and values and values[0]:
            return f"{name}={values[0]}"
    return ""


# ------------------------------------------------------------------------- rows and cells
def _table_row(channel):
    return {
        "Risk": channel.get("risk_score") or 0,
        "🇮🇳": "yes" if channel.get("targets_india") else "",
        "Classification": channel.get("classifier_result") or "",
        # Blank unless an analyst overruled the classifier for this channel. See
        # domain/policy/risk.py -- the score and the class above are the effective ones.
        "Set by": channel.get("risk_set_by") or "",
        "Title": channel.get("title") or "Untitled",
        "Channel": channel.get("tme_link") or "",
        "Members": channel.get("member_count") or 0,
        "Matched on": ", ".join(channel.get("matched_kinds") or ()),
        "Sightings": channel.get("mentions") or 0,
        "First posted": _date(channel.get("first_promoted_at")),
        "Last posted": _date(channel.get("last_promoted_at")),
        # The second clock. "Last posted" without "Last checked" makes a channel that went
        # quiet indistinguishable from one nobody has looked at since.
        "Last checked": _date(channel.get("last_observed")),
        "Matched": ", ".join(str(v) for v in (channel.get("matched_values") or ())[:3]),
        # The crawl status says whether we read it. This says whether it is still there, which
        # is the question this page exists to answer and the one it could not answer before.
        "Still up?": _ban_label(channel),
        "Status": channel.get("status") or "",
        "Note": "could not be read — see below" if _is_unassessed(channel) else "",
    }


def _extra_cells(channel, result):
    """This page's CSV columns for one channel."""
    return {
        "query": result.raw,
        "matched_kinds": ", ".join(channel.get("matched_kinds") or ()),
        "campaigns": ", ".join(channel.get("campaigns") or ()),
        "matched_values": ", ".join(str(v) for v in (channel.get("matched_values") or ())),
        "promotion_mentions": channel.get("mentions") or 0,
        "promoting_messages": channel.get("promoting_messages") or 0,
        "first_promoted_at": _stamp(channel.get("first_promoted_at")),
        "last_promoted_at": _stamp(channel.get("last_promoted_at")),
        "last_observed": _stamp(channel.get("last_observed")),
        "targets_india": bool(channel.get("targets_india")),
        "last_crawled": _stamp(channel.get("last_crawled")),
    }


# ------------------------------------------------------------------------- empty states
def _render_intro():
    st.markdown(
        "<div class='rl-empty'>Paste anything the crawler extracts — a website, a crypto "
        "address, a UPI ID, an email, a phone number, a full link with its referral code, a "
        "Telegram handle, or just a fragment of one.</div>",
        unsafe_allow_html=True)
    st.caption("Defanged forms copied out of a report (fair247play[.]fun, hxxps://) are "
               "understood, and so is a bare 64-character SHA-256 from a report's image "
               "manifest — no need to re-upload the file. Tick **Also search message text** "
               "to search the words of the posts as well as the identifiers in them.")


def _render_empty(actor, run, result):
    st.markdown(
        f"<div class='rl-empty'><b>Nothing in the corpus matches <code>{result.raw}</code></b>. "
        f"{result.searched:,} stored values were searched"
        + (f", and {result.message_total:,} messages." if result.searched_message_text
           else ", but not the text of the messages themselves.")
        + "</div>", unsafe_allow_html=True)

    if not result.searched_message_text:
        st.caption("Tick **Also search message text** and search again — a phrase that was "
                   "never extracted as an identifier is only findable that way.")

    if result.suggestions:
        st.markdown("**Similar values in this dataset** — one of these may be what you meant, "
                    "or a sibling of it:")
        columns = st.columns(min(3, len(result.suggestions)))
        for index, value in enumerate(result.suggestions):
            if columns[index % len(columns)].button(value[:40], key=f"rl_sugg_{index}",
                                                    use_container_width=True):
                _search(actor, run, value)
                st.rerun()
    else:
        st.caption("Nothing similar is stored either. If it should be here, the channels "
                   "posting it may not have been crawled yet — add a seed on the Seeds page.")


# ----------------------------------------------------------------------------- internals
def _is_unassessed(channel):
    """Scored low because we could not read it, rather than because it is clean.

    Same rule as the Dashboard's Unassessed tab. It matters more here: a channel that posted a
    known gambling site and still scores zero is almost always an image-only channel whose
    captions never arrived, which is a gap in the evidence rather than a verdict.
    """
    if (channel.get("risk_score") or 0) >= risk_policy.MEDIUM_RISK_THRESHOLD:
        return False
    result = str(channel.get("classifier_result") or "")
    return result.startswith(("Unassessed", "Unclassified")) or \
        channel.get("status") == "RESTRICTED"


def _label(kind):
    return LABELS.get(kind, kind)


def _slug(value):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in str(value))[:60]


def _date(value):
    return value.strftime("%Y-%m-%d") if isinstance(value, datetime) else ""


def _stamp(value):
    return value.strftime("%Y-%m-%d %H:%M") if isinstance(value, datetime) else ""
