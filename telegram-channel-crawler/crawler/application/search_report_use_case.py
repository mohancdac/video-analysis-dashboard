"""The search report: what was asked, what came back, and what did not.

The counterpart to `channel_report`, and it follows the same rules for the same reason —
these documents leave the building. `report_layout` supplies the furniture so the two look
like one system produced them; this module owns what a *search* report contains and in what
order, and nothing else decides that.

**Every section appears, including the empty ones.** That is the whole point of reporting a
search rather than exporting its hits. "We looked for this across wallets, UPI IDs, phone
numbers, emails, channel names, message text and the text inside images, and seven of those
returned nothing" is a finding. A document listing only the hits cannot be told apart from one
where those kinds were never searched, and the second is a much weaker claim — the same
distinction the page makes with `searched` versus empty.

**A section that was not searched says so, distinctly from one that found nothing.** Message
text and image OCR are opt-in, so a report of a search that skipped them must not read as a
search that ran them and came back empty.

**Provenance is the point, not decoration.** A search result is a snapshot of a moving corpus:
the same query run a week later returns more, because more has been crawled. So the document
records who ran it, when, against which dataset, and how much of the index existed at that
moment. Without those, the reader cannot tell whether an absence means "not there" or "not yet
collected".
"""

import hashlib
from datetime import datetime, timezone

from crawler.application import report_layout as layout
from crawler.domain.policy import bans
from crawler.domain.policy import search as policy
from crawler.domain.policy.permissions import Action, require

#: Bumped when the layout changes in a way that makes two reports non-comparable.
FORMAT_VERSION = "1.0"

#: Rows carried per section. A report is a document meant to be read; the complete set is in
#: the per-section CSVs, which is where anyone working at that volume should be.
ROWS_PER_SECTION = 50

#: Message bodies are long, so fewer of them and truncated. Same reasoning as
#: `channel_report.MESSAGE_SAMPLE`.
MESSAGE_SAMPLE = 30
MESSAGE_CHARS = 300

#: OCR text carried per image. Enough to show why it matched.
OCR_CHARS = 200


def generate_search_report(actor, run, result, *, renderer, thumbnails=None,
                           generated_by=None, audit=None):
    """The search as bytes, in whatever container `renderer` produces.

    Same shape as `generate_channel_report`: the format is this module's business and the
    container is the renderer's, so a PDF and a Word file are the same document. `require`
    runs first, before a single tag is written.
    """
    require(actor, Action.REPORT_GENERATE)

    meta = {
        "run": run,
        "generated_by": generated_by or getattr(actor, "username", None) or "unknown",
        "generated_at": datetime.now(timezone.utc),
        "format_version": FORMAT_VERSION,
    }
    document = build_report_html(result, meta, thumbnails=thumbnails)
    rendered = renderer.render(document)

    if audit is not None:
        # What left, not what was in it — no matched values, no message bodies. The counts
        # show a document was produced and how much of the search it carried.
        audit.record(
            actor, Action.REPORT_GENERATE, outcome="ok", run=run,
            target_platform="telegram", target_key=result.raw,
            detail={
                "report": "search",
                "query": result.raw,
                "format": getattr(renderer, "FORMAT", "pdf"),
                "format_version": FORMAT_VERSION,
                "bytes": len(rendered or b""),
                "sections": {s.kind: len(s.rows) for s in result.sections if s.rows},
                "searched_message_text": bool(result.searched_message_text),
                "thumbnails": len(thumbnails or {}),
            })
    return rendered


def report_filename(result, *, when=None, extension="pdf"):
    """A stable, sortable filename. The stem does not vary with the format — a PDF and a Word
    file of the same search are the same document."""
    stamp = (when or datetime.now(timezone.utc)).strftime("%Y%m%d")
    safe = "".join(c if (c.isalnum() or c in "-_") else "_"
                   for c in str(getattr(result, "raw", "") or "search"))[:48]
    return f"search_report_{safe}_{stamp}.{str(extension).lstrip('.') or 'pdf'}"


def document_id(result, meta):
    """A stable identifier for this search, printed in the footer, so one can be referred to
    without ambiguity when two were run on the same query days apart."""
    when = (meta or {}).get("generated_at") or datetime.now(timezone.utc)
    stamp = when[:19] if isinstance(when, str) else when.strftime("%Y%m%dT%H%M%S")
    seed = f"{getattr(result, 'raw', '')}|{(meta or {}).get('run')}|{stamp}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:6].upper()
    return f"TSR-{stamp[:8]}-{digest}"


# --------------------------------------------------------------------------- the document
def build_report_html(result, meta, *, thumbnails=None):
    """The full search report as one self-contained HTML document.

    `thumbnails` is `{sha256: data URI}`, supplied by the caller rather than read here: this
    module does no I/O, and building them is a decode plus a downscale per image that should
    only happen when somebody actually asks for a document.
    """
    meta = dict(meta or {})
    meta.setdefault("document_id", document_id(result, meta))

    blocks = [_masthead(result, meta), _s_summary(result)]
    for section in result.sections:
        blocks.append(layout.section(0, policy.section_label(section.kind),
                                     _section_body(result, section, thumbnails or {}),
                                     len(section.rows)))
    blocks.append(layout.section(0, SHARED_SECTION, _s_shared(result),
                                 len(result.shared)))
    blocks.append(_provenance(result, meta))
    return layout.SHELL.format(title=layout.esc(f"Search: {result.raw}"),
                               body="\n".join(blocks))


#: The document's sections, in order. The middle is derived from the search's own vocabulary
#: so a kind added to `SECTION_ORDER` cannot silently fail to appear in the report — the same
#: reason `channel_report.SECTIONS` is derived from `_BUILDERS` rather than written twice.
SUMMARY_SECTION = "What was searched"
SHARED_SECTION = "Also shared by these channels"
SECTIONS = ((SUMMARY_SECTION,)
            + tuple(policy.section_label(k) for k in policy.SECTION_ORDER)
            + (SHARED_SECTION,))


def _masthead(result, meta):
    """The query, and how it was read. Nothing else above the fold."""
    readings = ", ".join(layout.esc(g.kind) for g in result.readings) or "plain text"
    filled = len(result.filled_sections)
    return f"""
<header>
  <h1>{layout.esc(result.raw)}</h1>
  <p class="sub">read as {readings}</p>
  <p class="verdict">matched in <b>{filled}</b> of {len(result.sections)} sections</p>
</header>"""


def _s_summary(result):
    """Every section and what it returned — including the ones that returned nothing.

    This table is the report's reason for existing. It is the only place that states, in one
    view, that a kind was searched and came back empty rather than never being asked.
    """
    rows = []
    for section in result.sections:
        if not section.searched:
            outcome = "not searched"
        elif section.rows:
            outcome = f"{len(section.rows):,}" + (f" of {section.total:,}"
                                                  if section.truncated else "")
        else:
            outcome = "none"
        rows.append((policy.section_label(section.kind), outcome,
                     f"{section.corpus:,}" if section.corpus else "n/a"))
    body = layout.table(["Searched for", "Matched", "In the dataset"], rows)
    body += layout.note(
        "\u201cnone\u201d means the kind was searched and returned nothing. \u201cnot searched\u201d "
        "means it was not asked. Message text and image text are opt-in, and the two are "
        "different claims: only the first says anything about the query.")
    return layout.section(0, SUMMARY_SECTION, body, len(rows))


def _section_body(result, section, thumbnails=None):
    """One section's table. Empty ones say which kind of empty they are."""
    if not section.searched:
        return layout.note("Not searched. Message text and the text inside images are "
                           "opt-in, and this search did not ask for them.")
    if not section.rows:
        return layout.empty() + layout.note(section.note)

    rows = section.rows[:ROWS_PER_SECTION]
    if section.kind == policy.SECTION_CHANNEL:
        # "Still up?" rather than a bare risk score. A search report is read by somebody
        # deciding what to act on, and a channel Telegram removed last month needs a different
        # action from one that is still serving. `_liveness` answers "not checked" for the
        # majority, which is the honest answer and not the same as "fine".
        body = layout.table(
            ["Risk", "Channel", "Matched on", "Members", "Evidence", "Still up?"],
            [(_score(c.get("risk_score")), c.get("title") or c.get("username") or "",
              c.get("matched_on") or "", c.get("member_count") or "",
              c.get("evidence_count") or 0, _liveness(c)) for c in rows],
            breakable=True, whole=(0,))
    elif section.kind == policy.SECTION_MESSAGE:
        body = layout.table(
            ["Posted", "Channel", "Message"],
            [(layout.iso(m.get("message_date")), m.get("title") or m.get("channel_id"),
              _clip(m.get("text"), MESSAGE_CHARS))
             for m in section.rows[:MESSAGE_SAMPLE]], breakable=True, whole=(0,))
    elif section.kind == policy.SECTION_IMAGE:
        rows = [{**r, "thumbnail": (thumbnails or {}).get(r.get("sha256"))} for r in rows]
        body = _contact_sheet(rows)
        body += "<h3>Image manifest</h3>"
        body += layout.table(
            ["#", "SHA-256", "Channels", "Posted", "Text read from the image"],
            [(f"{index:03d}", i.get("sha256"), i.get("channels") or 0,
              i.get("postings") or 0, _clip(i.get("ocr_text"), OCR_CHARS))
             for index, i in enumerate(rows, 1)], breakable=True, whole=(0, 2, 3))
        body += layout.note("Image text is machine-read (OCR) and imperfect. Open the "
                            "original before quoting it. Paste a SHA-256 into Reverse Lookup "
                            "to list every channel carrying that exact file.")
    else:
        body = layout.table(
            ["Match", "Value", "Channels", "Sightings", "Posted by"],
            [(r.get("tier") or "", r.get("value") or "",
              r.get("channels_total") or r.get("channels") or 0,
              r.get("mentions") or 0,
              ", ".join(_name(c) for c in (r.get("promoting") or ())[:8]))
             for r in rows], breakable=True, whole=(0, 2, 3))

    shown = len(rows) if section.kind != policy.SECTION_MESSAGE else min(len(section.rows),
                                                                        MESSAGE_SAMPLE)
    if section.total > shown:
        body += layout.note(f"Showing {shown:,} of {section.total:,}. The complete set is in "
                            f"this section's CSV export.")
    return body


def _contact_sheet(rows):
    """The matched images as tiles, mirroring the channel report's sheet.

    Same markup and same CSS — `report_layout.SHELL` already carries `.sheet` / `.tile`, which
    is most of why the two documents look like one system produced them.

    A row without a `thumbnail` still gets a tile, with the index and hash and no picture.
    Dropping it would renumber everything after it and silently break the manifest below,
    where the numbers are the only way to tie a tile to its hash — a tile is 92px wide and a
    SHA-256 is 64 characters, so the caption can never carry more than a prefix.
    """
    tiles = []
    for index, row in enumerate(rows, 1):
        thumbnail = row.get("thumbnail")
        picture = (f"<img src=\"{layout.esc(thumbnail)}\" alt=\"{index:03d}\">"
                   if thumbnail else "")
        channels = int(row.get("channels") or 0)
        mark = (f"<span class='mark'>{channels}ch</span>" if channels > 1 else "")
        tiles.append(
            "<figure class='tile'>" + picture
            + f"<figcaption><span class='idx'>{index:03d}</span> "
            + layout.esc(str(row.get("sha256") or "")[:12]) + mark + "</figcaption></figure>")
    body = f"<div class='sheet'>{''.join(tiles)}</div>"
    missing = sum(1 for r in rows if not r.get("thumbnail"))
    if missing:
        body += layout.note(f"{missing} of {len(rows)} could not be rendered: the blob is not "
                            f"on this machine, or the file is not readable as an image. They "
                            f"keep their place in the manifest so the numbering still ties.")
    return body


def _s_shared(result):
    """What the matched channels also have in common — the operator signal."""
    if not result.shared:
        return layout.empty()
    body = layout.table(
        ["Kind", "Value", "Shared by", "In corpus", "Exclusivity"],
        [(row["kind"], row["value_norm"], row["channels"], row["everywhere"],
          f"{row['exclusivity']:.2f}") for row in result.shared[:ROWS_PER_SECTION]],
        breakable=True, whole=(0, 2, 3, 4))
    body += layout.note(
        "Ranked by exclusivity: matched channels divided by channels anywhere in the corpus. "
        "1.00 means the value appears in this group and nowhere else, which is the strongest "
        "available evidence that one operator runs all of them. Ranking by raw count instead "
        "puts x.com and etherscan.io at the top of every crypto search.")
    return body


def _provenance(result, meta):
    """Who ran this search, when, and against how much. At the end, where it is checked."""
    optional = ("searched" if result.searched_message_text
                else "NOT searched; this report covers extracted identifiers only")
    return f"""
<footer>
  <p>{layout.esc(meta.get('document_id'))} · search run {layout.iso(meta.get('generated_at'))}
     by {layout.esc(meta.get('generated_by'))} · dataset {layout.esc(meta.get('run'))}
     · format v{layout.esc(meta.get('format_version'))}</p>
  <p>Query <b>{layout.esc(result.raw)}</b> against {result.searched:,} indexed values.
     Message text and image text: {layout.esc(optional)}.</p>
  <p>A search describes what the crawler held at that moment. The same query run later may
     return more, because more will have been collected. An absence here is not evidence
     that something does not exist, only that it had not been collected when this was run.</p>
</footer>"""


# --------------------------------------------------------------------------- helpers
def _name(channel):
    return (channel.get("username") or channel.get("title")
            or str(channel.get("channel_id") or ""))


def _score(value):
    return "n/a" if value in (None, "") else f"{value}/100"


def _liveness(channel):
    """Whether this channel is still there, in three words or fewer.

    Reads `bans.status`, which returns "not checked" rather than "live" when nothing has
    verified it. The request this system answers is about the channels that have **not** been
    taken down, so a document that cannot separate them is not answering it.
    """
    state = bans.status(channel, now=datetime.now(timezone.utc))
    if state.state == bans.BANNED:
        return f"banned: {state.ban.label}" if state.ban else "banned"
    if state.state == bans.GONE:
        return "gone"
    if state.state == bans.LIVE:
        return "live (stale)" if state.is_stale else "live"
    return "not checked"


def _clip(text, limit):
    body = " ".join(str(text or "").split())
    return body[:limit] + "…" if len(body) > limit else body


__all__ = ["FORMAT_VERSION", "MESSAGE_SAMPLE", "ROWS_PER_SECTION", "SECTIONS",
           "SHARED_SECTION", "SUMMARY_SECTION",
           "build_report_html", "document_id", "generate_search_report", "report_filename"]
