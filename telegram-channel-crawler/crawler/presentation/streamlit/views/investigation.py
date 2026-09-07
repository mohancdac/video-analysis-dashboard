"""Investigation — the full case file for one channel, on one page.

The risk CSVs on the dashboard home answer "which channels are bad". They do not answer
the question an analyst actually has to write down in a case note: *why* is this one bad,
what infrastructure is it running, is that infrastructure still live, and what did it
actually post? This page answers exactly that, for a single channel you name:

  1. Verdict & reasoning   — every signal the classifier scored, in plain language, plus
                             Telegram's own restriction status where it applies.
  2. Websites              — every site the channel promotes, each probed on demand so the
                             team knows which are still serving and which are already gone.
  3. Attachments           — what media/files rode along with those messages (an .apk in a
                             betting channel is a different problem from a photo).
  4. Messages              — the stored window of recent messages, scrollable and searchable.

Everything here is read from the run's Postgres schema; the one outward action is the
website probe, which only ever runs when someone presses the button.
"""

import csv
import html
import io
import json
import urllib.parse
from datetime import datetime, timezone

import streamlit as st

import config
from crawler.domain.extraction import extractors
from crawler.adapters import link_check
import process_manager as pm
import rescore_channels

from crawler.application import investigation_actions
from crawler.application.investigation_actions import InvestigationActionError
from crawler.application import channel_case
from crawler.adapters import clustering
from crawler.domain.policy import bans, frontier, risk as risk_policy
from crawler.domain.policy.permissions import NotAuthorized
from crawler.presentation.streamlit import context, deps, evidence, network_graph, reports

MESSAGE_WINDOW = getattr(config, "MESSAGES_PER_CHANNEL", 300)


def _domain_action(call, run):
    """Run a domain suppression use case. Returns the count, or None if refused/failed.

    Suppression is admin-only: it changes scoring for every analyst, not just the view of
    whoever clicked. An analyst gets the refusal as a message rather than a traceback.
    """
    try:
        with deps.investigation(run) as (repo, audit_log):
            return call(repo, audit_log)
    except (NotAuthorized, InvestigationActionError) as exc:
        st.error(str(exc))
    except Exception as exc:  # noqa: BLE001
        st.error(f"Failed: {exc}")
    return None


_CSS = """
<style>
    .main .block-container { padding-top: 1.2rem; padding-bottom: 2rem; max-width: 96%; }
    h1, h2, h3, h4, h5, h6 {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
        color: #f1f5f9; font-weight: 600;
    }
    div[data-testid="stMetricValue"] { font-size: 1.5rem !important; font-weight: 600 !important; color: #f8fafc !important; }
    div[data-testid="stMetricLabel"] { font-size: 0.78rem !important; color: #94a3b8 !important;
        text-transform: uppercase; letter-spacing: 0.05em; }
    .stMetric { background-color: #1e293b; border: 1px solid #334155; padding: 10px 14px; border-radius: 6px; }

    .stTabs [data-baseweb="tab-list"] { gap: 8px; }
    .stTabs [data-baseweb="tab"] { border-radius: 4px 4px 0 0; padding: 8px 16px;
        background-color: #0f172a; color: #94a3b8; }
    .stTabs [aria-selected="true"] { background-color: #1e293b !important; color: #f8fafc !important;
        border-bottom: 2px solid #3b82f6 !important; }

    /* Verdict banner */
    .verdict { padding: 16px 20px; border-radius: 8px; margin-bottom: 14px; border: 1px solid; }
    .verdict h2 { margin: 0 0 4px 0; font-size: 1.4rem; }
    .verdict .sub { font-size: 0.9rem; opacity: 0.9; }
    .verdict-high { background:#2a1010; border-color:#7f1d1d; color:#fca5a5; }
    .verdict-med  { background:#2a2110; border-color:#78350f; color:#fde68a; }
    .verdict-low  { background:#0f2419; border-color:#064e3b; color:#86efac; }
    .verdict-none { background:#1e293b; border-color:#475569; color:#cbd5e1; }

    /* Classifier reasoning tiers */
    .tier { border-left: 4px solid; padding: 4px 0 4px 12px; margin: 8px 0; }
    .tier-strong { border-color:#dc2626; } .tier-moderate { border-color:#ca8a04; }
    .tier-contextual { border-color:#64748b; } .tier-info { border-color:#334155; }
    .tier-cat { font-weight:600; color:#f1f5f9; font-size:0.92rem; }
    .tier-pts { color:#94a3b8; font-size:0.78rem; font-weight:600; }
    .tier-detail { color:#cbd5e1; font-size:0.85rem; margin:2px 0 4px 0; }
    .kw { display:inline-block; background:#0f172a; color:#e2e8f0; border:1px solid #334155;
          padding:1px 6px; border-radius:3px; font-family:monospace; font-size:0.76rem;
          margin:2px 4px 2px 0; }

    /* Narrative summary block */
    .summary { background:#0f172a; border:1px solid #334155; border-left:4px solid #3b82f6;
               border-radius:6px; padding:14px 18px; color:#e2e8f0; font-size:0.95rem;
               line-height:1.65; margin-bottom:8px; }

    /* Message log — the scrollable evidence window */
    .msg-scroll { max-height: 660px; overflow-y: auto; padding: 4px 10px 4px 4px;
                  border: 1px solid #334155; border-radius: 6px; background: #0b1220; }
    .evidence-card { background-color:#1e293b; border:1px solid #334155; border-left:3px solid #64748b;
        padding:10px 14px; margin-bottom:10px; border-radius:4px; font-size:0.9rem; }
    .evidence-card.has-media { border-left-color:#3b82f6; }
    .evidence-meta { color:#94a3b8; font-size:0.78rem; font-family:monospace; margin-bottom:6px; }
    .evidence-meta a { color:#93c5fd; text-decoration:none; }
    .evidence-text { color:#e2e8f0; font-family:monospace; white-space:pre-wrap; font-size:0.85rem;
        background-color:#0f172a; padding:8px; border-radius:4px; border:1px solid #1e293b; }
    mark { background:#facc15; color:#0f172a; padding:0 2px; border-radius:2px; }

    /* Reference tree */
    .tree-row { padding:3px 0; font-size:0.87rem; border-left:1px solid transparent; }
    .tree-root { font-size:0.95rem; padding-bottom:6px; border-bottom:1px solid #334155;
                 margin-bottom:6px; }
    .tree-l1 { padding-left:14px; border-left:1px solid #334155; margin-left:6px; }
    .tree-l2 { padding-left:44px; border-left:1px solid #1e293b; margin-left:6px; color:#cbd5e1; }
    .tree-link { color:#e2e8f0; text-decoration:none; font-weight:500; }
    .tree-link:hover { color:#93c5fd; text-decoration:underline; }
    .tree-handle { color:#64748b; font-family:monospace; font-size:0.8rem; }
    .tree-meta { color:#64748b; font-size:0.76rem; }
    .tree-note { color:#64748b; font-size:0.76rem; font-style:italic; }
    .tree-unres { color:#94a3b8; font-family:monospace; }
    .rdot { display:inline-block; min-width:30px; text-align:center; padding:1px 6px;
            border-radius:3px; font-size:0.72rem; font-weight:700; font-family:monospace;
            margin-right:6px; }
    .rdot-high { background:#451a1a; color:#fca5a5; border:1px solid #7f1d1d; }
    .rdot-med  { background:#3b2c14; color:#fde68a; border:1px solid #78350f; }
    .rdot-low  { background:#142e23; color:#86efac; border:1px solid #064e3b; }
    .rdot-none { background:#1e293b; color:#64748b; border:1px solid #334155;
                 font-size:0.68rem; font-weight:400; }

    /* Website status pills */
    .pill { display:inline-block; padding:2px 9px; border-radius:999px; font-size:0.76rem;
            font-weight:600; letter-spacing:0.02em; }
    .pill-live    { background:#0f2419; color:#86efac; border:1px solid #064e3b; }
    .pill-blocked { background:#3b2c14; color:#fde68a; border:1px solid #78350f; }
    .pill-dead    { background:#451a1a; color:#fca5a5; border:1px solid #7f1d1d; }
    .pill-unknown { background:#1e293b; color:#cbd5e1; border:1px solid #475569; }
    .pill-unchecked { background:#0f172a; color:#64748b; border:1px solid #334155; }
</style>
"""


# ================================================================= data access

@st.cache_data(ttl=30)
def load_channel_index(run):
    """Every channel in the run, highest risk first — the picker's option list."""
    with deps.channels(run) as repo:
        return repo.index()


def parse_channel_query(raw):
    """Normalizes whatever the analyst pasted into a (numeric_id, handle) pair.

    Accepts @handle, a bare handle, t.me/handle, https://t.me/handle?before=…, the in-app
    t.me/c/<internal>/<msg> form, and a raw channel id.
    """
    q = (raw or "").strip()
    if not q:
        return None, None
    for prefix in ("https://", "http://"):
        if q.lower().startswith(prefix):
            q = q[len(prefix):]
    q = q.split("?")[0].split("#")[0]
    for host in ("t.me/", "telegram.me/", "telegram.dog/"):
        if q.lower().startswith(host):
            q = q[len(host):]
            break
    q = q.strip("/")
    if q.lower().startswith("c/"):          # t.me/c/<internal id>/<msg id>
        q = q[2:].split("/")[0]
    q = q.split("/")[0].lstrip("@").strip()
    if not q:
        return None, None
    if q.lstrip("-").isdigit():
        return int(q.lstrip("-")), None
    return None, q


@st.cache_data(ttl=30)
def find_channels(run, raw_query):
    """Channels matching the pasted identifier — exact handle/id first, then title contains."""
    numeric, handle = parse_channel_query(raw_query)
    if numeric is None and not handle:
        return []
    with deps.channels(run) as repo:
        if numeric is not None:
            return repo.by_id(numeric)
        rows = repo.search(handle)
    exact = [r for r in rows if r.get("exact")]
    return exact or rows


@st.cache_data(ttl=30)
def load_channel(run, channel_id):
    """The channel row plus its aliases, operators and bots."""
    with deps.channels(run) as repo:
        return repo.detail(channel_id)


@st.cache_data(ttl=30)
def load_websites(run, channel_id):
    """Every domain and full URL this channel posted, with reach across the rest of the run."""
    with deps.channel_evidence(run) as repo:
        return repo.websites(channel_id)


@st.cache_data(ttl=30)
def load_channel_images(run, channel_id):
    """Every image the crawler downloaded from this channel, with whatever OCR read from it.

    Joins the run's `message_media` to the global `media.objects`: the link is per-run because
    a message id only means something inside a run, while the blob and its text are global so
    one creative reposted across channels is read once.

    DISTINCT on the hash — a channel that posted the same creative five times has one image
    here, with the message ids it appeared in. Listing it five times would suggest five pieces
    of evidence where there is one.
    """
    with deps.channel_evidence(run) as repo:
        return repo.images(channel_id)


def load_iocs(run, channel_id):
    """This channel's own financial and contact identifiers, with cross-channel counts.

    `load_shared_infrastructure` answers "what does this channel have in common with its
    neighbours"; this answers "what does this channel have", which the case file never
    carried. A report that lists a channel's domains but not the UPI ID it collects deposits
    through is missing the part a recipient can act on.

    `also_channels` is how many *other* channels in this run carry the same value — the
    single most useful column here, because a payment identifier shared across channels is
    the strongest evidence in the dataset that one operator runs all of them.
    """
    with deps.channel_evidence(run) as repo:
        return repo.iocs(channel_id)


def report_images(run, channel_id, limit):
    """`(sha256, thumbnail data URI, ...)` for the report's contact sheet.

    The building is `adapters/thumbnails.contact_sheet`, shared with the API so the same
    channel yields the same contact sheet whichever produced the document.
    """
    from crawler.adapters.storage.filesystem import FilesystemMediaStore
    from crawler.adapters.thumbnails import contact_sheet

    return contact_sheet(load_channel_images(run, channel_id),
                         FilesystemMediaStore(config.MEDIA_ROOT), limit)


@st.cache_data(ttl=300, max_entries=200, show_spinner=False)
def load_thumbnail(sha256, box=360):
    """A small PNG of a stored image, or None.

    Downscaled rather than served whole, and cached by hash. A channel's window can hold a
    hundred images at a couple of megabytes each; handing those to the browser at full size
    would make the tab unusable and hold the bytes in this process for every analyst viewing
    it. The thumbnail is for recognising a creative — the full file is on the crawler box if
    anyone needs it as evidence.
    """
    from PIL import Image

    from crawler.adapters.storage.filesystem import FilesystemMediaStore
    data = FilesystemMediaStore(config.MEDIA_ROOT).get(sha256)
    if not data:
        return None
    try:
        image = Image.open(io.BytesIO(data))
        image.thumbnail((box, box))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        out = io.BytesIO()
        image.save(out, format="PNG")
        return out.getvalue()
    except Exception:  # noqa: BLE001 - a corrupt or exotic file is not worth a broken page
        return None


def _render_downloaded_images(run, channel_id, uname):
    """Images the crawler actually downloaded, and what OCR read out of them.

    Distinct from the table above it, which lists what Telegram *said* was attached, taken
    from the stored message JSON. This section is what is on disk and what was read from it —
    the difference matters when a channel is scoring low because its posts are pictures.
    """
    images = load_channel_images(run, channel_id)
    st.divider()
    st.subheader("Images read by OCR")

    if not images:
        st.info("No images have been downloaded from this channel. Media capture happens "
                "during a crawl — Telegram file references expire, so images cannot be "
                "fetched after the fact. If this channel was crawled before capture was "
                "switched on, a re-fetch below will collect them.")
        return

    read = [i for i in images if i["ocr_state"] == "DONE"]
    with_text = [i for i in read if (i["ocr_text"] or "").strip()]
    waiting = [i for i in images if i["ocr_state"] in ("PENDING", "LEASED")]
    skipped = [i for i in images if i["ocr_state"] == "SKIPPED"]
    failed = [i for i in images if i["ocr_state"] == "FAILED"]

    cols = st.columns(5)
    cols[0].metric("Images", len(images))
    cols[1].metric("Read", len(read))
    cols[2].metric("With text", len(with_text))
    cols[3].metric("Waiting", len(waiting),
                   help="Queued for an OCR desktop, or being read right now.")
    cols[4].metric("Skipped", len(skipped),
                   help="Thumbnails, video and unrecognised files — stored, never queued.")

    if failed:
        st.warning(f"{len(failed)} image(s) defeated three desktops and were given up on. "
                   f"An admin can requeue them from the Control Center's OCR tab.")
    if waiting and not read:
        st.info(f"{len(waiting)} image(s) are queued but nothing has been read yet — either no "
                f"OCR desktop is running, or it has not reached these.")

    if with_text:
        st.caption("Text read out of this channel's pictures. It counts towards the risk score "
                   "but is **not** stored as message text — an analyst must be able to see "
                   "what the channel actually posted.")
        st.dataframe(
            [{"Msg": i["first_msg"],
              "Posted": i["posted_times"],
              "Also in": i["also_channels"] or 0,
              "Text read": (i["ocr_text"] or "").replace("\n", " ⏎ "),
              "Chars": len((i["ocr_text"] or "")),
              "Engine": i["ocr_engine"] or "",
              "Open": (f"https://t.me/{uname}/{i['first_msg']}" if uname else "")}
             for i in with_text],
            use_container_width=True, hide_index=True,
            column_config={
                "Open": st.column_config.LinkColumn("Open", display_text="↗"),
                "Also in": st.column_config.NumberColumn(
                    "Also in", help="Other channels that posted this exact image"),
                "Posted": st.column_config.NumberColumn(
                    "Posted", help="Times this channel posted it"),
                "Text read": st.column_config.TextColumn("Text read", width="large")})

        shared = [i for i in with_text if (i["also_channels"] or 0) > 0]
        if shared:
            st.info(f"**{len(shared)} of these images were also posted by other channels.** The "
                    f"same creative across several channels is one of the cleaner signals that "
                    f"they are run by the same operator.")
    elif read:
        st.success(f"All {len(read)} image(s) were read and none contained text — this "
                   f"channel's pictures are not carrying hidden captions.")

    _render_image_gallery(images)


#: How many images to render at once. Each is a decoded, downscaled PNG held in this process,
#: and an analyst is recognising creatives rather than reading a contact sheet.
_GALLERY_PAGE = 12


def _render_image_gallery(images):
    with st.expander(f"Show the images ({len(images)})"):
        page = 0
        if len(images) > _GALLERY_PAGE:
            pages = (len(images) + _GALLERY_PAGE - 1) // _GALLERY_PAGE
            page = st.number_input(
                f"Page (of {pages}, {_GALLERY_PAGE} per page)", min_value=1, max_value=pages,
                value=1, key="inv_img_page") - 1
        window = images[page * _GALLERY_PAGE:(page + 1) * _GALLERY_PAGE]

        columns = st.columns(3)
        for index, item in enumerate(window):
            with columns[index % 3]:
                thumb = load_thumbnail(item["sha256"])
                if thumb:
                    st.image(thumb, use_container_width=True)
                else:
                    st.caption(f"_(no preview — {item['format'] or 'unknown format'})_")
                caption = f"msg {item['first_msg']} · {human_size(item['size_bytes'])}"
                if (item["also_channels"] or 0) > 0:
                    caption += f" · also in {item['also_channels']} channel(s)"
                st.caption(caption)

                text = (item["ocr_text"] or "").strip()
                if item["ocr_state"] == "DONE" and text:
                    st.text_area("read", text, height=110, disabled=True,
                                 key=f"ocr_{item['sha256'][:16]}", label_visibility="collapsed")
                elif item["ocr_state"] == "DONE":
                    st.caption("_read — no text_")
                elif item["ocr_state"] == "SKIPPED":
                    st.caption(f"_skipped — {item['ocr_skip_reason'] or 'not eligible'}_")
                elif item["ocr_state"] == "FAILED":
                    st.caption("_could not be read_")
                else:
                    st.caption("_waiting for a desktop_")


def load_statuses(run, targets):
    """Stored probe results for these targets. Not cached — a fresh probe must show at once."""
    with deps.websites(run) as (repo, _audit):
        return repo.probe_results(targets)


@st.cache_data(ttl=30)
def load_suppressions(run):
    """Domains the team has removed from the website views on this run."""
    with deps.investigation(run) as (repo, _audit):
        return repo.domain_suppressions()




# ----------------------------------------------------------------- reference network

# Only `forward` edges carry a resolved to_channel_id (the worker reads it straight off the
# message header). Every link/mention/invite edge stores just the ref_key, so walking the
# graph means resolving those strings back to channels — via an alias first, since channels
# rename and the handle in an old post is often the previous one.
MAX_PRIMARY = 25         # widest real out-degree in the data is ~487 — the tree needs a cap
MAX_SECONDARY = 8        # per primary node
MAX_EGO_NODES = 400      # ceiling before community detection, by edge weight


@st.cache_data(ttl=60)
def load_network(run, channel_id, idents, include_bots=False):
    """The channel's reference neighbourhood: what it points at, what those point at, and
    who points back. Pure graph data — no message text, no API calls."""
    net = {"out": [], "in": [], "secondary": {}, "nodes": {}, "resolve": {}}
    with deps.graph(run) as repo:
            out = repo.out_edges([channel_id], include_bots)
            resolve = repo.resolve_refs([e["ref_key"] for e in out])
            for e in out:
                e["target_id"] = e["to_channel_id"] or resolve.get((e["ref_key"] or "").lower())
            # Channels sign almost every post with their own handle — @mad_apes_call cites
            # itself 214 times. That is branding, not a reference, and it dominates the tree.
            net["out"] = [e for e in out if e["target_id"] != channel_id]

            # Inbound: resolved forward edges plus anyone whose ref_key is one of our handles.
            net["in"] = [r for r in repo.inbound_edges(channel_id, idents)
                         if r["from_channel_id"] != channel_id]

            # Depth 2, for the strongest primaries only — one query, not one per node.
            primaries = []
            for e in net["out"]:
                if e["target_id"] and e["target_id"] != channel_id and e["target_id"] not in primaries:
                    primaries.append(e["target_id"])
            primaries = primaries[:MAX_PRIMARY]
            if primaries:
                sec = repo.out_edges(primaries, include_bots)
                resolve.update(repo.resolve_refs([e["ref_key"] for e in sec]))
                for e in sec:
                    e["target_id"] = e["to_channel_id"] or resolve.get((e["ref_key"] or "").lower())
                    if e["target_id"] == e["from_channel_id"]:
                        continue  # same self-branding as above, one level down
                    net["secondary"].setdefault(e["from_channel_id"], []).append(e)

            net["resolve"] = resolve
            ids = ({channel_id} | set(primaries)
                   | {r["from_channel_id"] for r in net["in"] if r["from_channel_id"]}
                   | {e["target_id"] for lst in net["secondary"].values() for e in lst
                      if e["target_id"]})
            ids.discard(None)
            net["nodes"] = repo.nodes(ids)
    return net


@st.cache_data(ttl=30)
def load_promotions(run, channel_id, idents):
    """Backup/successor claims involving this channel, both directions."""
    with deps.investigation(run) as (repo, _audit):
        return repo.promotions(channel_id, idents)


@st.cache_data(ttl=60)
def load_ego_edges(run, node_ids, include_bots=False):
    """Every reference *between* the given channels — the induced subgraph the clustering
    runs on. Returns [(from_id, to_id, weight)]."""
    node_ids = list(node_ids)
    if len(node_ids) < 2:
        return []
    with deps.graph(run) as repo:
        rows = repo.out_edges(node_ids, include_bots)
        resolve = repo.resolve_refs([r["ref_key"] for r in rows])
    return clustering.ego_weights(rows, resolve, node_ids)


def cluster_ego_network(channel_id, edges):
    """Communities in the neighbourhood. The rule is `adapters/clustering.py`, shared with the
    API so both consoles group a neighbourhood the same way."""
    return clustering.cluster(channel_id, edges)


@st.cache_data(ttl=60)
def load_shared_infrastructure(run, channel_id, peer_ids):
    """What concretely ties this channel to its cluster: the same operator, bot, domain or
    wallet appearing on both sides. This is the evidence behind a cluster claim."""
    with deps.channel_evidence(run) as repo:
        return repo.shared_with(channel_id, peer_ids)


@st.cache_data(ttl=30)
def count_messages(run, channel_id):
    """How many messages are stored for this channel — which is more than the crawl default
    once someone has requested a deeper re-fetch."""
    with deps.messages(run) as repo:
        return repo.count_for_channel(channel_id)


@st.cache_data(ttl=30)
def load_messages(run, channel_id, limit=MESSAGE_WINDOW):
    """The most recent `limit` stored messages, newest first."""
    with deps.messages(run) as repo:
        return repo.recent(channel_id, limit)


@st.cache_data(ttl=30)
def load_media(run, channel_id, message_ids):
    """Media descriptors for the given messages, pulled straight out of the stored Telegram
    payload. Only the small fields are selected — the raw JSON carries embedded thumbnails."""
    with deps.messages(run) as repo:
        return repo.media(channel_id, message_ids)


# ================================================================= media classification

# Telegram ships photos, videos, voice notes, GIFs, stickers and real file attachments all
# as one "document" type; only the attribute list tells them apart. An investigator asking
# "were documents attached" means the last of those — a file someone could download and run.
classify_media = channel_case.classify_media


# Extensions worth calling out by name. A betting channel handing out an .apk is
# distributing an unvetted app; a spreadsheet or PDF is usually a payout/rate card.
INSTALLER_EXT = channel_case.INSTALLER_EXT
DOCUMENT_EXT = channel_case.DOCUMENT_EXT
file_flag = channel_case.file_flag


def human_size(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


MEDIA_LABELS = [
    ("photo", "Photos"), ("video", "Videos"), ("file", "Files / documents"),
    ("gif", "GIFs"), ("sticker", "Stickers"), ("voice", "Voice notes"),
    ("audio", "Audio"), ("webpage", "Link previews"), ("poll", "Polls"),
    ("contact", "Contacts"), ("geo", "Locations"), ("story", "Stories"),
    ("giveaway", "Giveaways"), ("paid", "Paid media"), ("other", "Other"),
]


# ================================================================= narrative summary

def build_summary(ch, signal_domains, media_counts, messages, live_counts):
    """A short, plain-language case note assembled from stored facts only.

    Deliberately templated rather than generated: this text gets pasted into reports, so
    every clause has to be traceable to a row in the database.
    """
    name = ch.get("title") or (f"@{ch['username']}" if ch.get("username") else f"channel {ch['channel_id']}")
    res = ch.get("classifier_result") or "Unclassified"
    score = ch.get("risk_score") or 0
    reasons = evidence.reasons_norm(ch.get("classifier_reasons"))
    strong = [r for r in reasons if r.get("severity") == "strong"]
    moderate = [r for r in reasons if r.get("severity") == "moderate"]

    parts = [f"<b>{html.escape(str(name))}</b> is classified <b>{html.escape(res)}</b> "
             f"at <b>{score}/100</b>."]

    if strong:
        cats = ", ".join(html.escape(r.get("category") or "") for r in strong[:3])
        parts.append(f"The score is driven by {len(strong)} strong signal"
                     f"{'s' if len(strong) != 1 else ''} — {cats}"
                     f"{' and others' if len(strong) > 3 else ''} — "
                     f"plus {len(moderate)} moderate one{'s' if len(moderate) != 1 else ''}.")
    elif reasons:
        parts.append(f"No strong signals fired; the score rests on {len(reasons)} weaker indicator"
                     f"{'s' if len(reasons) != 1 else ''}.")
    else:
        parts.append("The classifier recorded no indicators for this channel.")

    if ch.get("restricted"):
        why = ch.get("restriction_reason") or "no reason given"
        parts.append(f"Telegram itself has <b>restricted</b> this channel ({html.escape(str(why))}).")

    doms = signal_domains
    if doms:
        checked = live_counts["live"] + live_counts["blocked"] + live_counts["dead"] + live_counts["unknown"]
        sentence = (f"It promotes <b>{len(doms)}</b> distinct website"
                    f"{'s' if len(doms) != 1 else ''}")
        if checked:
            sentence += (f", of which <b>{live_counts['live']}</b> "
                         f"{'was' if live_counts['live'] == 1 else 'were'} still responding when "
                         f"last checked and <b>{live_counts['dead']}</b> "
                         f"{'was' if live_counts['dead'] == 1 else 'were'} unreachable")
        parts.append(sentence + ".")
        shared = [d for d in doms if (d.get("also_channels") or 0) > 0]
        if shared:
            top = max(shared, key=lambda d: d.get("also_channels") or 0)
            parts.append(f"{len(shared)} of those domains also "
                         f"{'appears' if len(shared) == 1 else 'appear'} in other channels in this "
                         f"run (<code>{html.escape(str(top['value']))}</code> in "
                         f"{top['also_channels']} more) — a shared-infrastructure link.")

    files = media_counts.get("file", 0)
    if files:
        parts.append(f"<b>{files}</b> file attachment{'s were' if files != 1 else ' was'} posted "
                     f"in the stored message window.")
    elif media_counts:
        parts.append("No downloadable file attachments were found in the stored message window.")

    with_text = sum(1 for m in messages if (m.get("raw_text") or "").strip())
    if messages and with_text < len(messages) * 0.3:
        parts.append(f"⚠️ Only {with_text} of {len(messages)} stored messages carry any text — this "
                     f"channel posts mostly images, so the score is based on very little "
                     f"readable content.")
    return " ".join(parts)


# ================================================================= website rendering

VERDICT_PILL = {"live": ("pill-live", "WORKING"), "blocked": ("pill-blocked", "BLOCKED"),
                "dead": ("pill-dead", "NOT WORKING"), "unknown": ("pill-unknown", "UNCLEAR")}


# ================================================================= network rendering

def risk_dot(node):
    """A coloured risk pill for a channel node, or a grey one for anything uncrawled."""
    if not node:
        return '<span class="rdot rdot-none">not crawled</span>'
    score = node.get("risk_score") or 0
    res = node.get("classifier_result") or ""
    cls = "rdot-high" if "High" in res else "rdot-med" if "Medium" in res \
        else "rdot-low" if "Low" in res else "rdot-none"
    return f'<span class="rdot {cls}">{score}</span>'


def node_html(target_id, ref_key, nodes, edge_type=None, count=None):
    """One line of the tree: risk pill · name · handle · how it was referenced · weight."""
    node = nodes.get(target_id) if target_id else None
    if node:
        name = html.escape(str(node.get("title") or "Untitled"))
        handle = f' <span class="tree-handle">@{html.escape(node["username"])}</span>' \
            if node.get("username") else ' <span class="tree-handle">private</span>'
        label = f'<a class="tree-link" href="?channel={target_id}" target="_self">{name}</a>{handle}'
        if (node.get("status") or "").upper() != "DONE":
            label += ' <span class="tree-note">· not yet crawled</span>'
        if node.get("restricted"):
            label += ' <span class="tree-note">· restricted</span>'
    else:
        # An unresolved reference: we saw the handle but never got a channel out of it.
        label = (f'<span class="tree-unres">{html.escape(str(ref_key or "?"))}</span>'
                 f' <span class="tree-note">· unresolved</span>')
    meta = []
    if edge_type:
        meta.append(network_graph.EDGE_LABEL.get(edge_type, edge_type))
    if count:
        meta.append(f"{count}×")
    meta_html = f' <span class="tree-meta">{" · ".join(meta)}</span>' if meta else ""
    return f"{risk_dot(node)} {label}{meta_html}"


def render_tree(net, channel_id, ch, show_secondary=True, limit=MAX_PRIMARY):
    """The outbound reference tree as one HTML block, two levels deep."""
    nodes, secondary = net["nodes"], net["secondary"]
    # Collapse per target so a channel referenced as both a link and a mention is one branch.
    branches = {}
    for e in net["out"]:
        key = e["target_id"] or f"?{(e['ref_key'] or '').lower()}"
        b = branches.setdefault(key, {"target_id": e["target_id"], "ref_key": e["ref_key"],
                                      "types": set(), "cnt": 0})
        b["types"].add(e["edge_type"])
        b["cnt"] += e["cnt"]
    ordered = sorted(branches.values(), key=lambda b: (-b["cnt"], str(b["ref_key"])))

    root = (f'{risk_dot(ch)} <b>{html.escape(ch.get("title") or "This channel")}</b>'
            f' <span class="tree-meta">{len(ordered)} references</span>')
    rows = [f'<div class="tree-row tree-root">{root}</div>']
    for b in ordered[:limit]:
        types = " / ".join(sorted(b["types"]))
        rows.append(f'<div class="tree-row tree-l1">'
                    f'{node_html(b["target_id"], b["ref_key"], nodes, types, b["cnt"])}</div>')
        if not show_secondary or not b["target_id"]:
            continue
        kids = {}
        for e in secondary.get(b["target_id"], []):
            if e["target_id"] == channel_id:
                continue  # points back at us — that is the inbound view, not a new branch
            k = e["target_id"] or f"?{(e['ref_key'] or '').lower()}"
            kid = kids.setdefault(k, {"target_id": e["target_id"], "ref_key": e["ref_key"],
                                      "types": set(), "cnt": 0})
            kid["types"].add(e["edge_type"])
            kid["cnt"] += e["cnt"]
        kid_rows = sorted(kids.values(), key=lambda k: -k["cnt"])
        for kid in kid_rows[:MAX_SECONDARY]:
            rows.append(f'<div class="tree-row tree-l2">'
                        f'{node_html(kid["target_id"], kid["ref_key"], nodes, " / ".join(sorted(kid["types"])), kid["cnt"])}'
                        f'</div>')
        if len(kid_rows) > MAX_SECONDARY:
            rows.append(f'<div class="tree-row tree-l2 tree-note">'
                        f'… and {len(kid_rows) - MAX_SECONDARY} more references</div>')
    if len(ordered) > limit:
        rows.append(f'<div class="tree-row tree-l1 tree-note">'
                    f'… and {len(ordered) - limit} more — raise the branch cap to see them</div>')
    return f'<div class="msg-scroll">{"".join(rows)}</div>'


def status_row(target, status):
    """One website's stored check, flattened for the table."""
    if not status:
        return {"Status": "— not checked —", "Detail": "", "HTTP": None, "Page title": "",
                "Redirects to": "", "Checked": ""}
    v = status.get("verdict") or "unknown"
    label = VERDICT_PILL.get(v, VERDICT_PILL["unknown"])[1]
    checked = status.get("checked_at")
    return {
        "Status": {"live": "🟢 " + label, "blocked": "🟡 " + label,
                   "dead": "🔴 " + label}.get(v, "⚪ " + label),
        "Detail": status.get("detail") or "",
        "HTTP": status.get("http_status"),
        "Page title": status.get("page_title") or "",
        "Redirects to": status.get("final_url") or "",
        "Checked": checked.strftime("%Y-%m-%d %H:%M") if isinstance(checked, datetime) else "",
    }


def run_probe(run, targets):
    """Probes targets with a live progress bar and stores the results for the whole team."""
    if not targets:
        st.warning("Nothing to check.")
        return
    bar = st.progress(0.0, text=f"Checking {len(targets)} websites…")

    def on_result(done, total, res):
        bar.progress(done / total, text=f"{done}/{total} — {res['target']} → {res['verdict']}")

    results = link_check.check_many(targets, on_result=on_result)
    with deps.websites(run) as (repo, _audit):
        repo.save_probe_results(results)
    bar.empty()
    # Stashed rather than shown: the caller reruns immediately to pick the new rows up, which
    # would wipe anything written here.
    st.session_state["inv_last_probe"] = (
        f"Checked {len(results)} websites — "
        f"🟢 {sum(1 for r in results if r['verdict'] == 'live')} working · "
        f"🟡 {sum(1 for r in results if r['verdict'] == 'blocked')} blocked · "
        f"🔴 {sum(1 for r in results if r['verdict'] == 'dead')} not working.")


# ================================================================= channel selection

#: Session keys for the picker, namespaced because Streamlit serves every browser session from
#: one process and a bare "query" would collide with anything else that ever wants the name.
_QUERY = "inv_query"
_URL_SEEN = "inv_url_seen"      # the URL value that last filled the box -- see `pick_channel`
_BROWSE = "inv_browse"
_MATCH = "inv_match"


def _url_quote(text):
    """A typed handle, safe to put in a query string. `@` and `+` both occur in real targets."""
    return urllib.parse.quote(str(text or "").strip(), safe="")


def _channel_label(channel):
    """One line for a channel in a picker. Display only — never an identity.

    Everything in here is mutable: the crawler rewrites `risk_score` continuously and a channel
    can be renamed. That is fine for something drawn on screen and fatal for something a widget
    remembers a selection by, which is exactly the bug `pick_channel` documents.
    """
    return (f"{channel.get('risk_score') or 0}/100 · "
            f"{channel.get('title') or 'Untitled'} (@{channel.get('username') or '—'})")


def pick_channel(run, channels):
    """Which channel this page is showing. Returns `(channel_id, typed, unknown)`.

    One function decides, reading three sources in order — the URL, what was typed, then the
    browse list — because the page previously had three controls that could each answer the
    question and no rule about which won.

    **Both of the bugs this replaces made the page change channel on its own.**

    The browse dropdown was built as `{label: channel_id}` and offered `list(labels)`, so
    Streamlit remembered the selection *by its label string* — and that string carries the risk
    score. Three workers re-score channels continuously (19 in a ten-minute sample), the option
    list is rebuilt every 30 seconds when its cache expires, and the moment the open channel's
    score moved, its old label was no longer among the options. Streamlit fell back to
    `index=0`, which is the highest-risk channel. An analyst reading a case file was moved to a
    different one, silently, roughly every half minute. Options are now `channel_id`s — an
    immutable integer — with `format_func` doing the rendering, so a re-score changes what the
    row *says* and never which row is selected.

    The text box passed `value=` beside `key=`, which `launcher.render` documents at length
    after the same mistake was fixed there: session state wins after the first render, so the
    box keeps its first value for the rest of the session while everything below it moves on.
    Tracking which URL produced the current text is what separates "the page navigated" from
    "somebody typed here", and it is the reason clicking a node in the network graph now
    actually opens that channel instead of being overwritten on the next rerun.
    """
    # `selected_node` is what the Dashboard's graph canvas writes; `channel` is this page's own
    # link convention and what the Investigation graph emits. Both are accepted.
    from_url = st.query_params.get("channel") or st.query_params.get("selected_node") or ""
    if from_url and st.session_state.get(_URL_SEEN) != from_url:
        st.session_state[_URL_SEEN] = from_url
        st.session_state[_QUERY] = str(from_url)

    pick_col, help_col = st.columns([3, 2])
    with pick_col:
        typed = st.text_input(
            "Channel to investigate", key=_QUERY,
            placeholder="@handle, https://t.me/handle, or numeric channel ID")
    with help_col:
        st.caption("&nbsp;", unsafe_allow_html=True)
        st.caption("Paste a handle or link, or pick from the full list below.")

    if (typed or "").strip():
        matches = find_channels(run, typed)
        if not matches:
            # Not an error. This list only holds channels the crawl already found, so an
            # analyst arriving with a handle from a complaint had nowhere to go. Reading it is
            # now the Fetch page's job, so hand over with the handle already filled in rather
            # than leaving them to retype it.
            st.info(f"`{typed}` is not in this dataset yet.")
            st.markdown(
                f'<a href="fetch?channel={_url_quote(typed)}" target="_self">'
                f'📥 Read it from Telegram →</a>', unsafe_allow_html=True)
            return None, typed, True
        if len(matches) == 1:
            return matches[0]["channel_id"], typed, False
        by_id = {m["channel_id"]: m for m in matches}
        chosen = st.selectbox(
            f"{len(matches)} channels match — pick one:", list(by_id), key=_MATCH,
            format_func=lambda cid: _channel_label(by_id[cid]))
        return chosen, typed, False

    if not channels:
        return None, typed, False

    by_id = {c["channel_id"]: c for c in channels}
    chosen = st.selectbox(
        "…or browse every crawled channel (highest risk first):", list(by_id), index=0,
        key=_BROWSE, format_func=lambda cid: _channel_label(by_id[cid]))
    # A channel can leave the list between reruns (a reset, a new dataset). Streamlit then has
    # a remembered id that is no longer an option, so fall back rather than raise.
    return (chosen if chosen in by_id else next(iter(by_id))), typed, False


# ================================================================= page

def main():
    st.markdown(_CSS, unsafe_allow_html=True)
    # This session's run. It used to come from db_pg.load_active_run(), i.e. active_run.txt
    # plus a process-wide global — so the run the analyst thought they had selected could be
    # changed under them by anyone else connected. Now every view reads the same
    # session-scoped value, which is what the old comment here was trying to achieve.
    active_run = context.selected_run()
    st.title(" Channel Investigation")
    st.caption("Full case file for a single channel.")

    channels = load_channel_index(active_run)

    # ---- Pick the channel ------------------------------------------------------------
    channel_id, typed, unknown = pick_channel(active_run, channels)

    # Reading a channel from Telegram lives on the Fetch page now. It is a different job from
    # reading a case file -- it spends shared API budget, it is gated on a different Action,
    # and as an expander above the case file it meant the first thing on this page was a form
    # with a dozen controls rather than the channel somebody came here for.
    ch = load_channel(active_run, channel_id) if channel_id is not None else None

    if channel_id is None:
        if not channels:
            st.warning("No channels in this dataset yet.")
            st.markdown('<a href="fetch" target="_self">📥 Read the first one →</a>',
                        unsafe_allow_html=True)
        return

    if not ch:
        st.error("That channel is no longer in this run.")
        return
    # Every handle this channel has ever gone by — an inbound reference in an old post names
    # the old alias, so matching on the current username alone loses those edges.
    idents = sorted({i.lower() for i in
                     ([ch.get("username")] if ch.get("username") else []) + (ch.get("aliases") or [])
                     if i})

    # ---- Header ----------------------------------------------------------------------
    # The *effective* verdict: an analyst's override if one exists, the classifier's otherwise.
    # Reading `classifier_result` directly here would show the machine's opinion on a channel
    # a human has already corrected, while the crawler acts on the correction.
    verdict = risk_policy.effective(ch)
    res = verdict.classification
    risk = verdict.score
    vclass, vicon, vmsg = evidence.verdict_meta(res)
    if verdict.is_manual:
        vmsg = (f"set by {verdict.set_by}" if verdict.set_by else "set by an analyst") + \
               f" · classifier said {html.escape(ch.get('classifier_result') or 'nothing')}"
    uname, tme = ch.get("username"), ch.get("tme_link")
    if uname:
        handle = f'<a href="{tme}" target="_blank" style="color:inherit">@{html.escape(uname)}</a>'
    elif tme:
        handle = f'<a href="{tme}" target="_blank" style="color:inherit">private · invite link</a>'
    else:
        handle = "private · no invite link captured"
    st.markdown(
        f'<div class="verdict {vclass}"><h2>{vicon} {html.escape(res)} · {risk}/100</h2>'
        f'<div class="sub"><b>{html.escape(ch.get("title") or "Untitled Channel")}</b> · '
        f'{handle} · {vmsg}</div></div>', unsafe_allow_html=True)

    # "Read more of this one" is the common follow-on from a case file, so it stays one click
    # even though it now happens on another page. Only a link can carry `?channel=` across a
    # page switch — `st.page_link` resolves a module path, and these pages are registered from
    # callables, so it raises at render time.
    st.markdown(f'<a href="fetch?channel={channel_id}" target="_self">'
                f'📥 Read more of this channel from Telegram →</a>', unsafe_allow_html=True)

    _render_risk_override(active_run, ch, channel_id, verdict)

    # The crawl default is MESSAGE_WINDOW, but a re-fetch can deepen the stored history well
    # past it — so the window follows what is actually there rather than a fixed 300.
    stored_total = count_messages(active_run, channel_id)
    window = st.session_state.get("inv_window", MESSAGE_WINDOW)
    messages = load_messages(active_run, channel_id, min(window, max(stored_total, 1)))
    media = load_media(active_run, channel_id, [m["message_id"] for m in messages])
    websites = load_websites(active_run, channel_id)

    media_rows, media_counts = channel_case.media_rows_and_counts(media)

    # The header counts only domains that say something about this operator. Mainstream
    # platforms and team-suppressed domains stay in the database and keep scoring — they are
    # simply not what "this channel promotes N websites" should mean.
    suppressed = load_suppressions(active_run)
    signal_domains = [d for d in websites["domains"]
                      if d["value"].lower() not in suppressed
                      and not extractors.is_noise_domain(d["value"])]
    targets = [d["value"] for d in signal_domains]
    statuses = load_statuses(active_run, [d["value"] for d in websites["domains"]]
                             + [u["value"] for u in websites["urls"]])
    live_counts = {"live": 0, "blocked": 0, "dead": 0, "unknown": 0}
    for t in targets:
        s = statuses.get(t)
        if s:
            live_counts[s.get("verdict", "unknown")] = live_counts.get(s.get("verdict", "unknown"), 0) + 1

    m = st.columns(6)
    m[0].metric("Members", f"{ch.get('member_count') or 0:,}")
    m[1].metric("Messages stored", stored_total,
                help=f"showing the most recent {len(messages)}"
                     if len(messages) < stored_total else None)
    m[2].metric("Websites", len(signal_domains),
                help=f"{len(websites['domains']) - len(signal_domains)} mainstream/suppressed "
                     f"domains not counted" if len(signal_domains) != len(websites["domains"]) else None)
    m[3].metric("Websites live", live_counts["live"] if any(live_counts.values()) else "—")
    m[4].metric("File attachments", media_counts.get("file", 0))
    m[5].metric("Signals scored", len(evidence.reasons_norm(ch.get("classifier_reasons"))))

    st.markdown(f'<div class="summary">'
                f'{build_summary(ch, signal_domains, media_counts, messages, live_counts)}</div>',
                unsafe_allow_html=True)

    net = load_network(active_run, channel_id, tuple(idents))
    n_refs = len({e["target_id"] or e["ref_key"] for e in net["out"]})

    tab_why, tab_net, tab_web, tab_files, tab_msgs = st.tabs([
        "🧾 Why it was flagged",
        f"🕸 Network ({n_refs})",
        f"🌐 Websites ({len(signal_domains)})",
        f"📎 Attachments ({sum(media_counts.values())})",
        f"💬 Messages ({len(messages)})",
    ])

    # ---- 1. Reasoning ----------------------------------------------------------------
    with tab_why:
        st.caption("Every signal the classifier scored, in the order it weighted them. "
                   "Highlighted words are the exact terms matched in this channel's messages.")

        _render_status_panel(active_run, ch, channel_id)

        ban = bans.of(ch)
        if ban is not None:
            # The category leads, because "restricted under local law (India)" and
            # "restricted" are very different claims to carry into a referral — one is a
            # jurisdiction acting on the same conduct this crawler looks for.
            st.error(f"**Already banned — {ban.label}.** "
                     + (f"Telegram's words: “{ban.text}” " if ban.text else "")
                     + "A restricted channel serves an empty history to blocked accounts, so "
                       "any low score below reflects what we could read, not what it posted.")
            if ban.platform_only:
                st.caption("This is an iOS/Apple restriction — Apple declined to display it "
                           "on a platform this crawler does not run on. The conduct may still "
                           "be illegal here, but no jurisdiction has acted.")
        if (ch.get("status") or "").upper() == "RESTRICTED" and ban is None:
            st.warning("Crawl status is RESTRICTED — the collected evidence is partial.")

        left, right = st.columns([3, 2])
        with left:
            st.subheader("Scored signals")
            evidence.render_tiered_evidence(st, ch.get("classifier_reasons"))

            reasons = evidence.reasons_norm(ch.get("classifier_reasons"))
            if reasons:
                st.markdown("**Score breakdown**")
                st.dataframe(
                    [{"Tier": evidence.TIER_LABEL.get(r.get("severity", "info"), r.get("severity", "")),
                      "Signal": r.get("category") or "",
                      "Points": r.get("points") or 0,
                      "Matched": ", ".join(str(x) for x in (r.get("matched") or []))}
                     for r in reasons],
                    use_container_width=True, hide_index=True)
                st.caption(f"Total: **{sum(r.get('points') or 0 for r in reasons)} points** → "
                           f"capped risk score {risk}/100.")

        with right:
            st.subheader("Channel facts")
            bits = [f"**ID** `{ch['channel_id']}`",
                    f"**Status** {ch.get('status') or '—'}",
                    f"**Language** {ch.get('language') or 'Unknown'}",
                    f"**Members** {ch.get('member_count') or 0:,}"]
            if ch.get("first_seen"):
                bits.append(f"**First seen** {str(ch['first_seen'])[:10]}")
            if ch.get("last_crawled"):
                bits.append(f"**Last crawled** {str(ch['last_crawled'])[:16]}")
            if ch.get("aliases"):
                bits.append("**Also known as** " + ", ".join(f"@{a}" for a in ch["aliases"]))
            st.markdown("  \n".join(bits))

            if ch.get("targets_india"):
                sig = ch.get("india_signals") or []
                st.info("🇮🇳 **Targets an Indian audience** — "
                        + (", ".join(str(s) for s in sig) if sig else "signals recorded"))

            if ch.get("description"):
                with st.expander("Channel description"):
                    st.write(ch["description"])

            st.markdown("**Operators**")
            if ch["admins"]:
                for a in ch["admins"]:
                    name = a.get("username") or a.get("display_name") or str(a.get("tg_user_id"))
                    role = "👑 owner" if a.get("role") == "creator" else "admin"
                    link = f"[{name}](https://t.me/{a['username']})" if a.get("username") else f"`{name}`"
                    shared = f" · also in {a['also_channels']} channel(s)" if a.get("also_channels") else ""
                    st.markdown(f"- {link} — {role}{shared}")
            else:
                st.caption("No admins/owners captured (the channel hides them).")
            if ch["bots"]:
                st.markdown("**Bots used**")
                for b in ch["bots"]:
                    shared = f" · also in {b['also_channels']} channel(s)" if b.get("also_channels") else ""
                    st.markdown(f"- [@{b['username']}](https://t.me/{b['username']}) "
                                f"— {b.get('mention_count', 0)}×{shared}")

    # ---- 2. Network ------------------------------------------------------------------
    with tab_net:
        nodes = net["nodes"]
        out_targets = {e["target_id"] for e in net["out"] if e["target_id"]}
        in_sources = {r["from_channel_id"] for r in net["in"] if r["from_channel_id"]}
        unresolved = {(e["ref_key"] or "").lower() for e in net["out"] if not e["target_id"]}

        nm = st.columns(4)
        nm[0].metric("Points at", len(out_targets))
        nm[1].metric("Pointed at by", len(in_sources))
        nm[2].metric("Unresolved refs", len(unresolved))
        nm[3].metric("Forwards from", sum(1 for e in net["out"] if e["edge_type"] == "forward"))
        st.caption("Who this channel references and who references it. Risk score is the "
                   "coloured badge; click any name to investigate it. **Unresolved** means the "
                   "handle was seen but never resolved to a channel — usually a person, "
                   "sometimes a channel the crawler has not reached yet.")

        t1, t2 = st.columns([1, 3])
        with t1:
            show_secondary = st.checkbox("Show second level", value=True, key="inv_tree_l2")
        with t2:
            branch_cap = st.slider("Branches to show", 5, 100, MAX_PRIMARY, step=5,
                                   key="inv_tree_cap")

        network_graph.render(net, channel_id, ch, show_secondary=show_secondary,
                             limit=branch_cap)
        st.divider()

        st.subheader("Outbound — what this channel points to")
        if net["out"]:
            st.markdown(render_tree(net, channel_id, ch, show_secondary, branch_cap),
                        unsafe_allow_html=True)
        else:
            st.info("This channel references no other channels in the stored messages.")

        st.subheader(f"Inbound — who points at this channel ({len(in_sources)})")
        if net["in"]:
            inbound = {}
            for r in net["in"]:
                src = r["from_channel_id"]
                b = inbound.setdefault(src, {"types": set(), "cnt": 0})
                b["types"].add(r["edge_type"])
                b["cnt"] += r["cnt"]
            rows = [f'<div class="tree-row tree-l1">'
                    f'{node_html(src, src, nodes, " / ".join(sorted(b["types"])), b["cnt"])}</div>'
                    for src, b in sorted(inbound.items(), key=lambda kv: -kv[1]["cnt"])]
            st.markdown(f'<div class="msg-scroll">{"".join(rows)}</div>', unsafe_allow_html=True)
            st.caption("A high-risk channel pointing *here* is how this one was recruited into "
                       "the network — usually more telling than what it points at.")
        else:
            st.info("No stored channel references point at this one.")

        # ---- Backup / successor channels ----
        promo_out, promo_in = load_promotions(active_run, channel_id, tuple(idents))
        if promo_out or promo_in:
            st.divider()
            st.subheader("🔁 Backup / successor channels")
            st.caption("References where the wording marks the target as a *replacement* — "
                       "the channel traffic moves to when this one is banned. Each row keeps "
                       "the message it came from so you can judge the call yourself.")

            def promo_rows(rows, direction):
                # One row per channel pair, not per message: the same boilerplate post
                # repeats for weeks and would otherwise fill the table with copies.
                grouped = {}
                for p in rows:
                    if direction == "out":
                        key = p["ref_key"]
                        who = f"@{p['ref_key']}"
                        crawled = "yes" if p.get("tgt_status") == "DONE" else (
                            "queued" if p.get("to_channel_id") else "not yet")
                    else:
                        key = p["from_channel_id"]
                        who = (f"@{p['src_username']}" if p.get("src_username")
                               else p.get("src_title") or f"channel {key}")
                        crawled = f"{p.get('src_risk') or 0}/100"
                    g = grouped.setdefault(key, {"Channel": who, "Claim": "hint",
                                                 "Confidence": 0.0, "Phrase": "", "Posts": 0,
                                                 "Crawled?" if direction == "out" else
                                                 "Promoter risk": crawled, "Evidence": ""})
                    g["Posts"] += 1
                    if p["promo_kind"] == "backup":
                        g["Claim"] = "explicit backup"
                    if (p["confidence"] or 0) > g["Confidence"]:
                        g["Confidence"] = p["confidence"] or 0
                        g["Phrase"] = p.get("keyword") or ""
                        g["Evidence"] = (p.get("snippet") or "")[:220]
                out = sorted(grouped.values(), key=lambda r: -r["Confidence"])
                for r in out:
                    r["Confidence"] = f"{r['Confidence']:.2f}"
                return out

            if promo_in:
                st.markdown(f"**⚠️ This channel is advertised as a backup by "
                            f"{len({p['from_channel_id'] for p in promo_in})} other channel(s)**")
                st.caption("It is somebody's fallback. Expect it to go active when they are "
                           "taken down — worth watching even if it is empty today.")
                st.dataframe(promo_rows(promo_in, "in"), use_container_width=True,
                             hide_index=True)
            if promo_out:
                st.markdown(f"**This channel names {len(promo_out)} backup / successor "
                            f"channel(s) of its own**")
                st.dataframe(promo_rows(promo_out, "out"), use_container_width=True,
                             hide_index=True)

        # ---- Local cluster ----
        st.divider()
        st.subheader("Local cluster")
        ego_ids = ({channel_id} | out_targets | in_sources
                   | {e["target_id"] for lst in net["secondary"].values() for e in lst
                      if e["target_id"]})
        ego_ids.discard(None)
        if len(ego_ids) > MAX_EGO_NODES:
            ranked = sorted(ego_ids, key=lambda i: -( (nodes.get(i) or {}).get("risk_score") or 0))
            ego_ids = set(ranked[:MAX_EGO_NODES]) | {channel_id}
            st.caption(f"Neighbourhood capped at {MAX_EGO_NODES} channels (highest risk first).")

        ego_edges = load_ego_edges(active_run, tuple(sorted(ego_ids)))
        cl = cluster_ego_network(channel_id, ego_edges)
        peers = [c for c in cl["community"] if c != channel_id]

        if not ego_edges:
            st.info("Not enough resolved references around this channel to detect a cluster. "
                    "Most of its references are unresolved handles.")
        else:
            cm = st.columns(4)
            cm[0].metric("Neighbourhood", cl["size"])
            cm[1].metric("Its cluster", len(cl["community"]))
            cm[2].metric("Cluster density", f"{cl['density']:.2f}")
            cm[3].metric("Mutual pairs", len(cl["mutual"]))
            st.caption("Communities are detected with Louvain over the two-hop neighbourhood, "
                       "weighted by how often each reference was posted. Density near 1.0 means "
                       "everyone in the cluster references everyone else — a tightly run "
                       "group rather than a loose chain of shout-outs.")

            if peers:
                st.markdown("**Channels clustered with this one**")
                prows = sorted(peers, key=lambda i: -((nodes.get(i) or {}).get("risk_score") or 0))
                st.markdown(
                    '<div class="msg-scroll">'
                    + "".join(f'<div class="tree-row tree-l1">{node_html(p, p, nodes)}</div>'
                              for p in prows)
                    + "</div>", unsafe_allow_html=True)
            else:
                st.caption("This channel sits alone in its community — no tight group around it.")

            mutual_here = [(a, b) for a, b in cl["mutual"] if channel_id in (a, b)]
            if mutual_here:
                st.markdown("**Mutual references — both channels cite each other**")
                for a, b in mutual_here:
                    other = b if a == channel_id else a
                    st.markdown(f'<div class="tree-row tree-l1">{node_html(other, other, nodes)}'
                                f' <span class="tree-meta">↔ mutual</span></div>',
                                unsafe_allow_html=True)
                st.caption("A two-way reference is far stronger than a one-way shout-out — the "
                           "operators know each other.")

        # ---- What actually ties them together ----
        if peers:
            shared = load_shared_infrastructure(active_run, channel_id, tuple(sorted(peers)))
            st.markdown("**Shared infrastructure with the cluster**")
            if not shared:
                st.caption("No shared operators, bots, domains, wallets or UPI IDs — the link "
                           "is references only.")
            else:
                st.caption("The same operator, bot, domain, wallet or payment ID appearing on "
                           "both sides. This is the hard evidence behind the cluster.")
                for label, rows in shared.items():
                    with st.expander(f"{label} — {len(rows)} shared"):
                        st.dataframe(
                            [{label.rstrip('s'): r["value"],
                              "Shared with": ", ".join(
                                  ((nodes.get(p) or {}).get("username")
                                   or (nodes.get(p) or {}).get("title") or str(p))
                                  for p in (r["peers"] or []))}
                             for r in rows],
                            use_container_width=True, hide_index=True)

    # ---- 3. Websites -----------------------------------------------------------------
    with tab_web:
        doms = websites["domains"]
        suppressed = load_suppressions(active_run)

        f1, f2 = st.columns([1, 1])
        with f1:
            hide_noise = st.checkbox(
                "Hide mainstream platforms (Telegram, YouTube, X, Instagram…)", value=True,
                key="inv_hide_noise")
        with f2:
            show_hidden = st.checkbox("Show what is hidden", value=False, key="inv_show_hidden")

        def hidden_reason(domain):
            """Why a domain is off the list, or None if it belongs on it."""
            d = domain.lower()
            if d in suppressed:
                return "suppressed by the team"
            if hide_noise and extractors.is_noise_domain(d):
                return "mainstream platform"
            return None

        shown, hidden = [], []
        for d in doms:
            (hidden if hidden_reason(d["value"]) else shown).append(d)
        shown_targets = [d["value"] for d in shown]

        st.caption("Every website this channel linked to. Press **Check** to probe them now — "
                   "one ordinary HTTP request each, sent from this machine, results saved so "
                   "the rest of the team sees the same answer.")
        if hidden:
            st.caption(f"**{len(hidden)}** of {len(doms)} domains hidden as noise or suppressed — "
                       f"they are still stored and still count towards the risk score, they are "
                       f"just not evidence about this operator.")
        st.caption("🟢 **working** — the site answered.  "
                   "🟡 **blocked** — the site is up but refused *our* request (bot protection); "
                   "treat it as live.  "
                   "🔴 **not working** — no DNS record, nothing listening, or the page is gone.  "
                   "Domains parked on the apex are retried on `www.`, and the Detail column "
                   "names the host that actually answered.")

        last_probe = st.session_state.pop("inv_last_probe", None)
        if last_probe:
            st.success(last_probe)

        unchecked = [t for t in shown_targets if t not in statuses]
        # Counted over what is actually on screen, so the tally always matches the table.
        shown_counts = {"live": 0, "blocked": 0, "dead": 0, "unknown": 0}
        for t in shown_targets:
            s = statuses.get(t)
            if s:
                shown_counts[s.get("verdict") or "unknown"] = \
                    shown_counts.get(s.get("verdict") or "unknown", 0) + 1

        b1, b2, b3 = st.columns([1, 1, 3])
        with b1:
            if st.button(f"🔍 Check {len(unchecked)} new", disabled=not unchecked,
                         use_container_width=True, key="inv_check_new"):
                run_probe(active_run, unchecked)
                st.rerun()
        with b2:
            if st.button(f"🔄 Re-check all {len(shown_targets)}", disabled=not shown_targets,
                         use_container_width=True, key="inv_check_all"):
                run_probe(active_run, shown_targets)
                st.rerun()
        with b3:
            if shown_targets:
                done = len(shown_targets) - len(unchecked)
                st.caption("&nbsp;", unsafe_allow_html=True)
                st.caption(f"{done} of {len(shown_targets)} checked · "
                           f"🟢 {shown_counts['live']} working · "
                           f"🔴 {shown_counts['dead']} not working · "
                           f"🟡 {shown_counts['blocked']} blocked")

        if not shown:
            if doms:
                st.info(f"All {len(doms)} of this channel's domains are mainstream platforms or "
                        f"suppressed — untick the filter above to see them.")
            else:
                st.info("No websites were extracted from this channel's messages.")
        else:
            rows = []
            for d in shown:
                s = statuses.get(d["value"])
                rows.append({
                    "Website": d["value"],
                    **status_row(d["value"], s),
                    # A channel routing every link through a shortener is hiding its
                    # destination — that is a finding, so these are tagged, never hidden.
                    "Note": ("🔀 link shortener — real destination hidden"
                             if d["value"].lower() in extractors.LINK_SHORTENERS else ""),
                    "Mentions": d["mentions"],
                    "Also in": d.get("also_channels") or 0,
                    "Open": f"https://{d['value']}",
                })
            # Working sites first: those are the ones still doing harm today.
            order = {"🟢": 0, "🟡": 1, "⚪": 2, "🔴": 3, "—": 4}
            rows.sort(key=lambda r: (order.get(str(r["Status"])[:1], 5), -r["Mentions"]))
            st.dataframe(rows, use_container_width=True, hide_index=True,
                         column_config={
                             "Open": st.column_config.LinkColumn("Open", display_text="↗"),
                             "Also in": st.column_config.NumberColumn(
                                 "Also in", help="Other channels in this run posting the same domain"),
                             "Mentions": st.column_config.NumberColumn("Mentions"),
                         })
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
            st.download_button("⬇ Download this website list (CSV)", buf.getvalue(),
                               file_name=f"websites_{uname or channel_id}.csv", mime="text/csv",
                               key="inv_web_csv")

            # ---- Suppress the ones that are still noise ----
            with st.expander("🚫 Remove domains from this list"):
                st.caption("For sites that are not this operator's infrastructure but are not on "
                           "the built-in platform list either. Applies to the whole run, for "
                           "everyone — the data stays in the database and keeps counting towards "
                           "the risk score, it just stops cluttering the website views.")
                pick = st.multiselect("Domains to remove", shown_targets, key="inv_suppress_pick")
                why = st.text_input("Reason (optional)", key="inv_suppress_why",
                                    placeholder="e.g. news site, not operator infrastructure")
                if st.button("🚫 Remove selected", disabled=not pick, key="inv_suppress_go"):
                    n = _domain_action(
                        lambda repo, audit_log: investigation_actions.suppress_domains(
                            context.current_actor(), active_run, pick, why,
                            investigation=repo, audit=audit_log),
                        active_run)
                    if n is not None:
                        load_suppressions.clear()
                        st.session_state["inv_suppress_msg"] = \
                            f"Removed {n} domain(s) from the list."
                        st.rerun()

        msg = st.session_state.pop("inv_suppress_msg", None)
        if msg:
            st.success(msg)

        if show_hidden and hidden:
            st.markdown(f"**Hidden from the list ({len(hidden)})**")
            st.dataframe(
                [{"Website": d["value"], "Why hidden": hidden_reason(d["value"]),
                  "Mentions": d["mentions"], "Also in": d.get("also_channels") or 0}
                 for d in hidden],
                use_container_width=True, hide_index=True)
            restorable = [d["value"] for d in hidden if d["value"].lower() in suppressed]
            if restorable:
                back = st.multiselect("Put back on the list", restorable, key="inv_unsuppress_pick")
                if st.button("↩ Restore selected", disabled=not back, key="inv_unsuppress_go"):
                    n = _domain_action(
                        lambda repo, audit_log: investigation_actions.unsuppress_domains(
                            context.current_actor(), active_run, back,
                            investigation=repo, audit=audit_log),
                        active_run)
                    if n is not None:
                        load_suppressions.clear()
                        st.session_state["inv_suppress_msg"] = f"Restored {n} domain(s)."
                        st.rerun()

        urls = websites["urls"]
        with st.expander(f"Full URLs as posted ({len(urls)})"):
            if not urls:
                st.caption("None recorded.")
            else:
                st.caption("The exact links, including paths and affiliate/referral codes — "
                           "a referral code repeated across channels ties them to one promoter.")
                st.dataframe(
                    [{"URL": u["value"], "Mentions": u["mentions"],
                      **{k: v for k, v in status_row(u["value"], statuses.get(u["value"])).items()
                         if k in ("Status", "Detail")}}
                     for u in urls],
                    use_container_width=True, hide_index=True,
                    column_config={"URL": st.column_config.LinkColumn("URL")})
                url_targets = [u["value"] for u in urls]
                if st.button(f"🔍 Check all {len(url_targets)} full URLs", key="inv_check_urls"):
                    run_probe(active_run, url_targets)
                    st.rerun()

    # ---- 4. Attachments --------------------------------------------------------------
    with tab_files:
        st.caption(f"What was attached to the last {len(messages)} messages "
                   f"of {stored_total} stored. The crawler keeps the most recent "
                   f"{MESSAGE_WINDOW} per pass — request a deeper fetch below to go further back.")
        if not media_rows:
            st.info("No media of any kind in the stored message window — this channel is text only.")
        else:
            present = [(k, label) for k, label in MEDIA_LABELS if media_counts.get(k)]
            cols = st.columns(min(6, len(present)) or 1)
            for i, (kind, label) in enumerate(present):
                cols[i % len(cols)].metric(label, media_counts[kind])

            files = [r for r in media_rows if r["kind"] in ("file", "audio")]
            st.subheader(f"Documents & files ({len(files)})")
            if not files:
                st.success("No downloadable documents or files were attached — the media here is "
                           "photos, videos and stickers only.")
            else:
                st.caption("Files a member could download. Installers are called out: an APK in a "
                           "betting channel is an unvetted app, not a photo.")
                frows = []
                for r in files:
                    flag = file_flag(r["file_name"], r.get("mime_type"))
                    frows.append({
                        "⚑": flag,
                        "File name": r["file_name"] or "(no filename)",
                        "Type": r.get("mime_type") or r["detail"],
                        "Size": human_size(r.get("file_size")),
                        "Date": str(r.get("message_date") or "")[:16],
                        "Message": (f"https://t.me/{uname}/{r['msg_id']}" if uname else ""),
                        "Msg ID": r["msg_id"],
                    })
                frows.sort(key=lambda x: (x["⚑"] == "", -int(x["Msg ID"])))
                st.dataframe(frows, use_container_width=True, hide_index=True,
                             column_config={"Message": st.column_config.LinkColumn(
                                 "Open", display_text="↗")})
                flagged = [f for f in frows if "installer" in f["⚑"]]
                if flagged:
                    st.error(f"⚠️ {len(flagged)} installer/executable file(s) were distributed by "
                             f"this channel — treat as an app-distribution finding, not just media.")

            _render_downloaded_images(active_run, channel_id, uname)

            with st.expander(f"Every media message in the window ({len(media_rows)})"):
                st.dataframe(
                    [{"Msg ID": r["msg_id"],
                      "Date": str(r.get("message_date") or "")[:16],
                      "Kind": dict(MEDIA_LABELS).get(r["kind"], r["kind"]),
                      "Detail": (r["file_name"] or r["detail"] or "")[:120],
                      "Size": human_size(r.get("file_size")),
                      "Message": (f"https://t.me/{uname}/{r['msg_id']}" if uname else "")}
                     for r in media_rows],
                    use_container_width=True, hide_index=True, height=420,
                    column_config={"Message": st.column_config.LinkColumn("Open", display_text="↗")})

    # ---- 5. Messages -----------------------------------------------------------------
    with tab_msgs:
        if not messages:
            st.info("No messages stored for this channel. It may be restricted, empty, or not "
                    "yet crawled.")
        else:
            st.caption(f"The most recent {len(messages)} of {stored_total} stored messages, "
                       f"newest first. Terms the classifier matched are highlighted.")
            if stored_total > len(messages):
                choices = sorted({c for c in (MESSAGE_WINDOW, 1000, stored_total)
                                  if c <= stored_total})
                st.select_slider(
                    f"Messages to load (of {stored_total} stored)", options=choices,
                    value=min(window, stored_total), key="inv_window",
                    help="More history is stored than is shown. Loading all of it is slower.")
            f1, f2 = st.columns([3, 1])
            with f1:
                needle = st.text_input("Filter messages containing…", "", key="inv_msg_search")
            with f2:
                st.caption("&nbsp;", unsafe_allow_html=True)
                media_only = st.checkbox("Only messages with media", key="inv_media_only")

            media_by_id = {r["msg_id"]: r for r in media_rows}
            shown_msgs = messages
            if needle:
                shown_msgs = [m for m in shown_msgs
                              if needle.lower() in (m.get("raw_text") or "").lower()]
            if media_only:
                shown_msgs = [m for m in shown_msgs if m.get("has_media")]

            terms = []
            for r in evidence.reasons_norm(ch.get("classifier_reasons")):
                terms.extend(r.get("matched") or [])
            if needle:
                terms.append(needle)

            st.caption(f"Showing **{len(shown_msgs)}** of {len(messages)} stored messages.")
            cards = []
            for msg in shown_msgs:
                mid = msg["message_id"]
                med = media_by_id.get(mid)
                if med:
                    label = dict(MEDIA_LABELS).get(med["kind"], med["kind"])
                    extra = f" · 📎 {html.escape(label)}"
                    if med.get("file_name"):
                        extra += f" <code>{html.escape(str(med['file_name']))}</code>"
                elif msg.get("has_media"):
                    extra = " · 📎 media"
                else:
                    extra = ""
                link = (f' · <a href="https://t.me/{html.escape(uname)}/{mid}" target="_blank">open ↗</a>'
                        if uname else "")
                body = evidence.highlight(msg.get("raw_text") or "", terms) or \
                    '<span style="color:#64748b">[no text — media only]</span>'
                cards.append(
                    f'<div class="evidence-card{" has-media" if med or msg.get("has_media") else ""}">'
                    f'<div class="evidence-meta">#{mid} · '
                    f'{html.escape(str(msg.get("message_date") or "date unknown"))}{extra}{link}</div>'
                    f'<div class="evidence-text">{body}</div></div>')
            if cards:
                st.markdown(f'<div class="msg-scroll">{"".join(cards)}</div>',
                            unsafe_allow_html=True)
            else:
                st.info("No messages match that filter.")

            st.download_button(
                "⬇ Download these messages (CSV)",
                _messages_csv(shown_msgs, media_by_id),
                file_name=f"messages_{uname or channel_id}.csv", mime="text/csv",
                key="inv_msg_csv")

    # ---- Get more data on this channel -----------------------------------------------
    st.divider()
    render_refetch_panel(active_run, channel_id, len(messages))

    # ---- Case-file export ------------------------------------------------------------
    st.divider()
    dl1, dl2, dl3, dl4 = st.columns([1, 1, 1, 1])
    case = build_case_file(ch, websites, statuses, media_rows, media_counts, messages,
                           suppressed)
    with dl1:
        st.download_button("⬇ Full case file (JSON)", json.dumps(case, indent=2, ensure_ascii=False,
                                                                 default=str),
                           file_name=f"investigation_{uname or channel_id}.json",
                           mime="application/json", use_container_width=True, key="inv_json")
    with dl2:
        st.download_button("⬇ Full case file (HTML)", case_file_html(case),
                           file_name=f"investigation_{uname or channel_id}.html",
                           mime="text/html", use_container_width=True, key="inv_html")
    with dl3:
        _render_report_button(active_run, ch, websites, statuses, media_rows,
                              media_counts, messages, suppressed, channel_id, idents)
    with dl4:
        _render_docx_button(active_run, ch, websites, statuses, media_rows,
                            media_counts, messages, suppressed, channel_id, idents)



#: How the four states read at a glance. A ban gets its category rather than the bare word,
#: because "Banned — Local law (India)" is the line that goes in a referral.
_STATE_ICON = {bans.LIVE: "🟢", bans.BANNED: "🚫", bans.GONE: "⚫",
               bans.UNCHECKED: "⚪"}


def _render_status_panel(run, ch, channel_id):
    """Is this channel still up, and when did anybody last look?

    Both halves or neither. "Live" on its own cannot be told apart from "nobody has checked",
    and those are opposite conclusions — the same argument `docs/unified-index.md` makes for
    keeping observation time beside event time. So the date is never omitted, and when it is
    missing the panel says the status is unverified rather than showing a green light.

    A ban recorded at first resolve is **not** re-checked by anything: `fetch_history` takes
    the `InputPeerChannel` path whenever the account holds an access hash, and an InputPeer
    carries no restriction data. So a channel banned since it was crawled looks fine here
    until somebody presses the button — which is exactly why the button exists and why the
    staleness is stated rather than implied.
    """
    from crawler.application.investigation_actions import (InvestigationActionError,
                                                           recheck_channel_status)

    actor = context.current_actor()
    state = bans.status(ch, now=datetime.now(timezone.utc))

    note = st.session_state.pop("_status_note", None)
    if note:
        st.success(note, icon="✅")

    icon = _STATE_ICON.get(state.state, "⚪")
    when = (f"checked {_ago(state.age_days)}" if state.checked_at is not None
            else "never checked")
    left, right = st.columns([4, 1])
    with left:
        st.markdown(f"**Availability:** {icon} {state.label} — {when}")
        if not state.is_known:
            st.caption("Nothing has verified this channel's availability. A crawl that "
                       "returned messages is not a check: a restricted channel serves an "
                       "empty history with no error, so a clean-looking crawl proves less "
                       "than it appears to.")
        elif state.is_stale:
            st.caption(f"Older than {bans.STALE_AFTER_DAYS} days — treat as unverified. "
                       f"Anything this report says about the channel being live should be "
                       f"re-checked before it goes out.")
    with right:
        _render_recheck_button(run, channel_id, actor, recheck_channel_status,
                               InvestigationActionError)


def _render_recheck_button(run, channel_id, actor, recheck, error_type):
    """The one control that spends an API call, so it says what it costs."""
    with deps.investigation(run) as (repo, audit_log):
        pending = repo.open_status_task(channel_id)
    if pending:
        st.button("Re-check queued", disabled=True, use_container_width=True,
                  key="inv_status_queued",
                  help=f"Task {pending['task_id']} is {pending['status'].lower()}. The answer "
                       f"lands when a worker picks it up.")
        return

    if not st.button("Re-check now", use_container_width=True, key="inv_status_go",
                     help="Asks Telegram whether this channel is still up. Costs one resolve "
                          "from the shared per-account budget and jumps the queue, so the "
                          "answer usually arrives within a minute."):
        return
    try:
        with deps.investigation(run) as (repo, audit_log):
            _current, task_id = recheck(actor, run, channel_id,
                                        investigation=repo, audit=audit_log)
    except NotAuthorized as exc:
        st.warning(str(exc))
        return
    except error_type as exc:
        st.warning(str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - shown, not raised into a traceback
        st.error(f"The check could not be queued: {exc}")
        return

    st.session_state["_status_note"] = (
        f"Queued a liveness check (task {task_id}) at the front of the queue."
        if task_id else "A liveness check is already queued for this channel.")
    st.rerun()


def _ago(days):
    """"today" / "3 days ago". None means the caller had no date and must not call this."""
    if days is None:
        return "at an unknown time"
    if days == 0:
        return "today"
    return f"{days} day{'s' if days != 1 else ''} ago"


def _render_risk_override(run, ch, channel_id, verdict):
    """Let an analyst overrule the classifier, with a reason that is kept.

    Collapsed by default: correcting a classification is occasional, and an always-open form
    beside the verdict invites treating the score as a dial rather than a judgement.

    The crawl consequence is stated **before** the change, not after. Moving a channel into
    the gambling set makes every reference it ever posted eligible to become crawl work; the
    reverse makes its pending references prunable. Neither is apparent from picking a label
    off a list, and a 3,000-task queue reshaping itself afterwards is not a good way to find
    out. See `application/investigation_actions.set_channel_risk`.
    """
    from crawler.application.investigation_actions import (clear_channel_risk,
                                                           set_channel_risk)

    actor = context.current_actor()
    header = ("Risk assessment — set by "
              f"{verdict.set_by or 'an analyst'}" if verdict.is_manual
              else "Risk assessment — classifier")

    note = st.session_state.pop("_risk_queue_note", None)
    if note:
        st.success(note, icon="✅")

    with st.expander(header, expanded=False):
        if verdict.is_manual:
            st.info(f"**{verdict.classification} · {verdict.score}/100** — "
                    f"{verdict.reason or 'no reason recorded'}", icon="✍️")
            st.caption(f"The classifier said *{ch.get('classifier_result') or 'nothing'} · "
                       f"{ch.get('risk_score') or 0}/100*. Re-scanning this channel will not "
                       "change the override.")

        current = verdict.classification
        options = list(risk_policy.CLASSIFICATIONS)
        index = options.index(current) if current in options else 0

        with st.form(f"risk_override_{channel_id}"):
            left, right = st.columns([2, 1])
            classification = left.selectbox("Classification", options, index=index)
            score = right.number_input(
                "Score", min_value=0, max_value=100, step=5,
                value=int(risk_policy.DEFAULT_SCORES.get(classification, verdict.score)),
                help="Defaults to the middle of the chosen band. The classification is what "
                     "the crawler acts on; this number is for reading.")
            reason = st.text_area(
                "Why", placeholder="What in the messages makes this the right call? Stored "
                                   "with the change and shown to whoever reads it next.",
                help=f"At least {risk_policy.MIN_REASON_LENGTH} characters.")

            expandable = frontier.expandable_classes(
                getattr(config, "EXPAND_MIN_RISK", 30))
            effect = risk_policy.expands_the_crawl(current, classification, expandable)
            if effect == "opened":
                st.warning("This moves the channel into the set the crawl expands from. "
                           "Everything it mentions or forwards goes to the **front of the "
                           "queue** — a human finding something the classifier missed is "
                           "the best reason to look at its neighbours next.", icon="🕸️")
            elif effect == "closed":
                st.warning("This moves the channel out of the set the crawl expands from. "
                           "Its references stop being followed, and pending ones become "
                           "prunable.", icon="🛑")

            if st.form_submit_button("Save assessment", type="primary"):
                _apply_risk(run, channel_id, actor,
                            lambda repo, log: set_channel_risk(
                                actor, run, channel_id, classification, int(score), reason,
                                investigation=repo,
                                expand_min_risk=getattr(config, "EXPAND_MIN_RISK", 30),
                                audit=log))

        if verdict.is_manual and st.button("Clear override — use the classifier again",
                                           key=f"risk_clear_{channel_id}"):
            _apply_risk(run, channel_id, actor,
                        lambda repo, log: clear_channel_risk(
                            actor, run, channel_id, investigation=repo, audit=log))


def _apply_risk(run, channel_id, actor, call):
    """Run a risk use case, report what it did to the queue, and refresh the page.

    The queue counts are surfaced rather than swallowed: the analyst asked to relabel a
    channel, and the crawl reprioritising underneath them is a consequence they should see
    stated, not infer from the Control Center later.
    """
    try:
        with deps.investigation(run) as (repo, audit_log):
            result = call(repo, audit_log)
    except (NotAuthorized, InvestigationActionError) as exc:
        st.error(str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - shown, not raised into a traceback
        st.error(f"Could not save the assessment: {exc}")
        return

    queue = result[3] if isinstance(result, tuple) and len(result) > 3 else None
    if queue:
        moved = queue.get("raised", 0) + queue.get("fetches_raised", 0)
        created = queue.get("created", 0)
        skipped = queue.get("skipped", 0)
        parts = []
        if moved:
            parts.append(f"moved {moved} queued task{'s' if moved != 1 else ''} to the front")
        if created:
            parts.append(f"queued {created} new target{'s' if created != 1 else ''}")
        note = ("Saved — " + " and ".join(parts) + "." if parts else
                "Saved. This channel had no references left to promote.")
        if skipped:
            # Said outright: a silently truncated promotion looks like the rest were
            # considered and rejected, when they are simply still in the ordinary queue.
            note += (f" {skipped} further reference{'s' if skipped != 1 else ''} stayed at "
                     "their existing position rather than jumping the whole queue.")
        st.session_state["_risk_queue_note"] = note
    load_channel.clear()
    st.rerun()


def _build_report(run, ch, websites, statuses, media_rows, media_counts, messages,
                  suppressed, channel_id, idents, renderer):
    """Assemble the full case and render it. Returns `(bytes, filename)`.

    Shared by the PDF and DOCX buttons so the expensive half — the contact sheet decodes and
    re-encodes every stored image for the channel — is written once. The two differ only in
    the renderer they pass, which is the same split `channel_report` makes: it owns the
    format, the renderer owns the container.
    """
    from crawler.application import channel_report

    # Read here rather than taken as an argument: `main()` never binds an actor — every other
    # place in this module that needs one calls this (see `user_label`).
    actor = context.current_actor()
    case = build_case_file(
        ch, websites, statuses, media_rows, media_counts, messages, suppressed,
        iocs=load_iocs(run, channel_id),
        network=load_network(run, channel_id, tuple(idents)),
        images=report_images(run, channel_id, channel_report.IMAGE_LIMIT))
    with deps.audit() as audit_log:
        rendered = channel_report.generate_channel_report(
            actor, run, case, renderer=renderer, audit=audit_log)
    name = channel_report.report_filename(
        case, extension=getattr(renderer, "EXTENSION", "pdf"))
    return rendered, name


def _render_report_button(run, ch, websites, statuses, media_rows, media_counts,
                          messages, suppressed, channel_id, idents):
    """The PDF report: one fixed format, images and all.

    Built on demand rather than alongside the other two exports. The contact sheet decodes
    and re-encodes every stored image for this channel and then runs a browser over the
    result — a couple of seconds of work that would otherwise happen on every rerun of the
    page, for the large majority of visits where nobody wants a report.

    The result is parked in session state because `st.download_button` triggers a rerun:
    rendering on click and offering the bytes in the same pass would discard them before
    anyone could press it.
    """
    from crawler.adapters.reporting import ChromePdfRenderer, ReportRenderError

    state_key = f"_report_pdf_{channel_id}"
    ready = st.session_state.get(state_key)

    if st.button("Generate report (PDF)", use_container_width=True, key="inv_pdf_go",
                 help="A fixed-format report of everything held on this channel, with every "
                      "downloaded image at the end."):
        try:
            with st.spinner("Building the report — decoding images and rendering…"):
                pdf, name = _build_report(run, ch, websites, statuses, media_rows,
                                          media_counts, messages, suppressed, channel_id,
                                          idents, ChromePdfRenderer())
            st.session_state[state_key] = {"bytes": pdf, "name": name}
            st.rerun()
        except NotAuthorized as exc:
            st.warning(str(exc))
        except ReportRenderError as exc:
            st.error(str(exc))
        except Exception as exc:  # noqa: BLE001 - shown, not raised into a traceback
            st.error(f"The report could not be built: {exc}")

    if ready:
        reports.render_opener(ready["bytes"], ready["name"])


def _render_docx_button(run, ch, websites, statuses, media_rows, media_counts,
                        messages, suppressed, channel_id, idents):
    """The same report as a Word document.

    **The same report, not another one** — it is rendered from the HTML the PDF is rendered
    from, so the two carry the same sections in the same order by construction. What differs
    is what a recipient can do with it: analysts paste sections into referrals, add a covering
    note and mark up a message, and none of that is possible with a PDF.

    A plain download rather than the PDF's open-in-a-tab control: no browser renders a `.docx`,
    so offering to open one would produce a download with extra steps.
    """
    from crawler.adapters.docx_report import MIME, DocxRenderer
    from crawler.adapters.reporting import ReportRenderError

    state_key = f"_report_docx_{channel_id}"
    ready = st.session_state.get(state_key)

    if st.button("Generate report (Word)", use_container_width=True, key="inv_docx_go",
                 help="The same report as an editable .docx — real headings, real tables, "
                      "and every downloaded image at the end."):
        try:
            with st.spinner("Building the Word report — decoding images…"):
                data, name = _build_report(run, ch, websites, statuses, media_rows,
                                           media_counts, messages, suppressed, channel_id,
                                           idents, DocxRenderer())
            st.session_state[state_key] = {"bytes": data, "name": name}
            st.rerun()
        except NotAuthorized as exc:
            st.warning(str(exc))
        except ReportRenderError as exc:
            st.error(str(exc))
        except Exception as exc:  # noqa: BLE001 - shown, not raised into a traceback
            st.error(f"The Word report could not be built: {exc}")

    if ready:
        reports.render_download(ready["bytes"], ready["name"], MIME, key="inv_docx_dl",
                                caption=f"{human_size(len(ready['bytes']))} · "
                                        f"same content as the PDF")


#: The viewer control. A blob URL rather than a `data:` URI because Chrome refuses top-level
#: navigation to `data:` — the tab would open blank with nothing said about why. The bytes go
#: over as base64 inside the component and are turned into a blob in the browser.
#:
#: `window.open` is called from a real click so it counts as a user gesture; without one every
#: popup blocker stops it silently. A plain download link sits beside it regardless, because a
#: blocker that ignores the gesture is not something this page can detect or argue with.




TASK_BADGE = {"PENDING": "🕓 waiting for a worker", "CLAIMED": "⚙️ running now",
              "DONE": "✅ finished", "FAILED": "❌ failed", "BLOCKED": "⛔ blocked"}


# `start_fetch_now` was removed on 2026-08-11. Launching a fetch — deciding the depth, the
# account, whether a worker has to be started for it — now happens in one place,
# `presentation/streamlit/launcher.py`, which offers the whole window rather than a message
# count. Two buttons queueing the same task type with different options is the shape that
# drifts: the one with fewer controls keeps working, so nothing fails, and an analyst who used
# it gets a pass they did not ask for with nothing to say so.


def account_names(rows):
    """Accounts named the way the Control Center names them — by session, since that is what
    the operator actually starts and stops."""
    out = []
    for a in rows:
        sess = a.get("session_file") or ""
        label = a.get("name") or f"account {a['account_id']}"
        out.append(f"`{sess}` ({label})" if sess else label)
    return ", ".join(out)


def render_refetch_panel(run, channel_id, stored_count):
    """Two ways to get more out of this channel, with very different costs.

    Re-scanning is free and instant (it re-reads what is already in Postgres). Re-fetching
    spends Telegram API budget and only happens when a worker that can actually read this
    channel is running — so the panel shows who that is instead of silently queueing.
    """
    st.subheader("🔄 Get more on this channel")
    left, right = st.columns(2)

    # ---- (a) Re-score what we already have ----
    with left:
        st.markdown("**Re-scan stored messages**")
        st.caption(f"Re-runs the classifier over the {stored_count} messages already in the "
                   f"database. No Telegram calls, instant. Press this after the scoring rules "
                   f"or keyword lists change.")
        if st.button("🧮 Re-scan now", use_container_width=True, key="inv_rescan"):
            with st.spinner("Re-scoring…"):
                try:
                    with deps.audit() as audit_log:
                        result = investigation_actions.rescore_channel(
                            context.current_actor(), run, channel_id,
                            rescorer=rescore_channels.rescore_channel, audit=audit_log)
                except NotAuthorized as exc:
                    st.error(str(exc))
                    result = None
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Re-scan failed: {exc}")
                    result = None
            if result is None:
                pass                      # the error is already on screen
            elif not result:
                st.error("Channel not found.")
            else:
                old_risk, old_res, new_risk, new_res = result
                load_channel.clear()
                load_channel_index.clear()
                if (old_risk, old_res) == (new_risk, new_res):
                    st.session_state["inv_rescan_msg"] = \
                        f"Re-scanned — unchanged at {new_risk}/100 ({new_res})."
                else:
                    st.session_state["inv_rescan_msg"] = \
                        (f"Re-scanned — {old_risk}/100 ({old_res}) → **{new_risk}/100 "
                         f"({new_res})**.")
                st.rerun()
        msg = st.session_state.pop("inv_rescan_msg", None)
        if msg:
            st.success(msg)

    # ---- (b) Who can read it, and what the last passes did ----
    # The fetch itself moved to the launch panel at the top of the page, which offers the
    # whole window (depth, direction, dates, message ids, a search term, one media type) and
    # which account runs it. What stays here is the half that answers *why a fetch is not
    # moving*: a queued task on a private channel whose only account is logged out sits at
    # PENDING looking exactly like a broken button, and this is where that is visible.
    with right:
        st.markdown("**Fetch more messages from Telegram**")
        st.caption("Use **Read this channel from Telegram** at the top of the page. It takes "
                   "the depth, the direction, a date or message-id window, a search term and "
                   "which crawler runs it, and it shows progress while it runs. Fetched "
                   "messages are merged into what is stored; nothing is overwritten.")
        with deps.fetch_panel(run) as (account_repo, inv_repo):
            access = account_repo.access_for_channel(channel_id)
            open_task = inv_repo.open_fetch_task(channel_id)
            recent = inv_repo.recent_fetch_tasks(channel_id)

        capable = [a for a in access if a.get("capability") in ("READABLE", "MEMBER")]
        workers = {w["session_name"]: w for w in pm.get_all_worker_statuses()}
        running = []
        for a in capable:
            sess = (a.get("session_file") or "").removesuffix(".session")
            w = workers.get(sess) or workers.get(a.get("name") or "")
            if w and w.get("running"):
                running.append(a)

        if open_task:
            st.info(f"A fetch is already queued for this channel — task "
                    f"`{open_task['task_id']}`, {TASK_BADGE.get(open_task['status'], open_task['status'])}.")

        # Who can actually pick this up. Without this, a queued task on a private channel
        # whose account is offline just sits at PENDING and looks like a broken button.
        if not capable:
            st.error("No account has read access to this channel, so a fetch cannot be "
                     "claimed. It needs a JOIN first, so queue that from the Control Center.")
        elif not running:
            st.info(f"No worker is currently up. Reading will start one just for this job "
                    f"— it runs the single fetch and exits, leaving the rest of the queue "
                    f"alone. Accounts with access: {account_names(capable)}.")
        else:
            private = any(a["capability"] == "MEMBER" for a in running)
            st.success(f"Will be picked up by: {account_names(running)}"
                       + (" — the account that joined this private channel." if private else "."))

        with st.expander("Access & recent fetches"):
            if access:
                st.markdown("**Accounts with access**")
                st.dataframe(
                    [{"Account": a.get("name") or f"#{a['account_id']}",
                      "Access": a.get("capability"),
                      "How": a.get("join_method") or "",
                      "Joined": str(a.get("joined_at") or "")[:16],
                      "Blocked": a.get("join_blocked_reason") or ""}
                     for a in access],
                    use_container_width=True, hide_index=True)
            else:
                st.caption("No access records for this channel.")
            if recent:
                st.markdown("**Recent fetch tasks**")
                st.dataframe(
                    [{"Task": t["task_id"],
                      "Status": TASK_BADGE.get(t["status"], t["status"]),
                      # str() throughout: a crawler-scheduled task has no limit and shows
                      # "default", and Arrow rejects a column mixing that with ints.
                      "Requested": str((t.get("params") or {}).get("limit") or "default"),
                      "By": (t.get("params") or {}).get("requested_by") or "crawler",
                      "Created": str(t.get("created_at") or "")[:16],
                      "Finished": str(t.get("finished_at") or "")[:16],
                      "Retries": t.get("retry_count") or 0}
                     for t in recent],
                    use_container_width=True, hide_index=True)
            # The one-shot process has no pid file by design, so its log is how an analyst
            # sees what happened after the task row goes DONE or FAILED.
            logs = []
            for a in capable:
                sess = (a.get("session_file") or "").removesuffix(".session")
                tail = pm.oneshot_log_tail(sess) if sess else []
                if tail:
                    logs.append((sess, tail))
            if logs:
                st.markdown("**On-demand fetch log**")
                for sess, tail in logs:
                    st.caption(f"`{sess}`")
                    st.code("\n".join(tail), language=None)

            if st.button("↻ Refresh status", key="inv_task_refresh"):
                load_messages.clear()
                count_messages.clear()
                load_channel.clear()
                st.rerun()


def _messages_csv(messages, media_by_id):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["message_id", "date", "has_media", "media_kind", "file_name", "text"])
    for m in messages:
        med = media_by_id.get(m["message_id"]) or {}
        w.writerow([m["message_id"], m.get("message_date"), m.get("has_media"),
                    med.get("kind", ""), med.get("file_name") or "", m.get("raw_text") or ""])
    return buf.getvalue()


#: Assembly moved to `application/channel_case.py` so the API can build the same case.
#: Aliased rather than re-exported by name, following `channel_report`'s `_table =
#: layout.table`: the call sites here read exactly as they did.
build_case_file = channel_case.build_case_file


def case_file_html(case):
    """A self-contained, printable case file — the thing to attach to a referral or ticket."""
    def esc(x):
        return html.escape(str(x if x is not None else ""))

    def table(headers, rows):
        if not rows:
            return "<p style='color:#777'>None.</p>"
        head = "".join(f"<th>{esc(h)}</th>" for h in headers)
        body = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in rows)
        return f"<table><tr>{head}</tr>{body}</table>"

    c, v = case["channel"], case["verdict"]
    sig_rows = [(s.get("severity"), s.get("category"), s.get("detail"),
                 ", ".join(str(x) for x in (s.get("matched") or [])), s.get("points"))
                for s in v["signals"]]
    web_rows = [(w["domain"], (w.get("verdict") or "not checked"), w.get("detail") or "",
                 w.get("http_status") or "", w.get("page_title") or "", w["mentions"],
                 w["also_in_channels"]) for w in case["websites"]]
    file_rows = [(f["file_name"] or "(no filename)", f.get("mime_type") or "",
                  f.get("size") or "", str(f.get("date") or "")[:16], f.get("flag") or "")
                 for f in case["attachments"]["files"]]
    msg_rows = [(m["message_id"], str(m.get("date") or "")[:16], "yes" if m["has_media"] else "",
                 (m.get("text") or "")[:600]) for m in case["messages"]]
    counts = ", ".join(f"{k}: {n}" for k, n in sorted(case["attachments"]["counts"].items())) or "none"

    restricted = ""
    if c["restricted"]:
        restricted = (f"<p class='warn'><b>Telegram has restricted this channel.</b> "
                      f"Reason: {esc(c['restriction_reason'] or 'not stated')}.</p>")

    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Investigation — {esc(c['title'] or c['username'] or c['channel_id'])}</title>
<style>
body{{font-family:system-ui,Arial,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px;color:#111}}
h1{{margin-bottom:0}} h2{{border-bottom:2px solid #eee;padding-bottom:4px;margin-top:30px}}
table{{border-collapse:collapse;width:100%;margin-top:6px}}
td,th{{border:1px solid #ddd;padding:6px;text-align:left;font-size:13px;vertical-align:top}}
th{{background:#f6f6f6}} code{{background:#f4f4f4;padding:1px 4px;border-radius:3px}}
.verdict{{display:inline-block;padding:6px 12px;border-radius:4px;font-weight:700;background:#f4f4f4}}
.warn{{background:#fff4f4;border-left:4px solid #c00;padding:8px 12px}}
.meta{{color:#666;font-size:13px}} pre{{white-space:pre-wrap;font-size:12px}}
</style></head><body>
<h1>{esc(c['title'] or 'Untitled Channel')}</h1>
<p class="meta">@{esc(c['username'] or 'private')} ·
 <a href="{esc(c['tme_link'] or '#')}">{esc(c['tme_link'] or 'no public link')}</a> ·
 ID <code>{esc(c['channel_id'])}</code> · generated {esc(case['generated_at'])}</p>
<p><span class="verdict">{esc(v['classification'])} — {esc(v['risk_score'])}/100</span></p>
{restricted}
<h2>Channel</h2>
{table(["Field", "Value"], [
    ("Members", c['members']), ("Language", c['language']), ("Crawl status", c['status']),
    ("Also known as", ", ".join(c['aliases'] or []) or "—"),
    ("Targets Indian audience", ("yes — " + ", ".join(map(str, c['india_signals']))) if c['targets_india'] else "not detected"),
    ("Description", c['description'] or "—")])}
<h2>Why it was flagged</h2>
{table(["Tier", "Signal", "Detail", "Matched terms", "Points"], sig_rows)}
<h2>Operators &amp; bots</h2>
{table(["Name", "Role", "Also in N channels"],
       [(o.get('username') or o.get('display_name') or o.get('tg_user_id'), o.get('role'),
         o.get('also_channels')) for o in (case['operators'] or [])])}
{table(["Bot", "Mentions", "Also in N channels"],
       [(b.get('username'), b.get('mention_count'), b.get('also_channels')) for b in (case['bots'] or [])])}
<h2>Websites promoted</h2>
{table(["Website", "Status", "Detail", "HTTP", "Page title", "Mentions", "Also in N channels"], web_rows)}
<h2>Attachments</h2>
<p class="meta">Media in the stored message window — {esc(counts)}.</p>
{table(["File name", "Type", "Size", "Date", "Flag"], file_rows)}
<h2>Messages ({len(msg_rows)})</h2>
{table(["ID", "Date", "Media", "Text"], msg_rows)}
</body></html>"""
