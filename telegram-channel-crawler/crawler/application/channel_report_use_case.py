"""The channel report: one fixed format, every time.

**This module owns the format, exactly as `application/exports.py` owns the
fourteen columns of the channel CSV.** Reports leave the building — they are attached to
referrals and handed to recipients who will never see this console — so two reports produced
a month apart have to be comparable documents, not two arrangements of the same facts. A
section is added at the end or not at all; sections are never reordered or dropped, and one
that has no data says so rather than vanishing, because a missing section and an empty one
mean very different things to someone reading a stack of these.

**Provenance is part of the document, not decoration.** Every report states who generated it,
when, from which run, and how many messages the crawl actually held at that moment. A report
that omits its own basis invites being read as current long after it stopped being.

Pure string building — no I/O, no database, no PDF. `render_pdf` on the adapter turns the HTML
this produces into a PDF; keeping the two apart means the format is testable without a browser
and the browser is replaceable without touching the format.
"""

import hashlib
from datetime import datetime, timezone

from crawler.application import report_layout as layout
from crawler.domain.policy import bans, risk
from crawler.domain.policy.permissions import Action, require

# The layout furniture is shared with `search_report` so the two documents look like one
# system produced them. Aliased under the old private names: this module's callers and tests
# have referred to them that way since the first version, and renaming working code to make an
# extraction tidier is how a refactor earns a regression.
_section = layout.section
_table = layout.table
_fields = layout.fields
_empty = layout.empty
_note = layout.note
_iso = layout.iso
_link = layout.link
_stamp = layout.stamp
_day = layout.day
_esc = layout.esc
_SHELL = layout.SHELL

#: Bumped when the layout changes in a way that makes two reports non-comparable. Printed on
#: the document so a reader holding an old one can tell.
#:
#: 2.1 — the Assessment section reports the *effective* verdict. Until now it printed the
#: classifier's, so a channel an analyst had escalated came out at the score the model
#: computed. Two reports on the same channel across this boundary legitimately disagree, which
#: is exactly what this number is for.
#:
#: 2.2 — Identity gained "Still up?". Before this the document said whether Telegram had acted
#: and never whether the channel exists, so a report on a channel taken down in June read
#: exactly like one on a channel serving today. Two reports across this boundary carry
#: different claims about the same channel.
#:
#: 2.3 — "Websites and infrastructure" gained the full URLs. The section had listed hosts only
#: since it was written, so a report named `pay.example.com` and never the affiliate path that
#: identifies who was paid. The URLs were collected, carried in the case file, exported in JSON
#: and shown on the console the whole time; only the document dropped them. Two reports across
#: this boundary carry different evidence for the same channel.
#:
#: 2.3 also dates the website verdicts. "Operator-linked hosts" gained "Checked", "Last up"
#: and "Last down", and the stale ones are re-probed as the document is produced -- a verdict
#: from June printed on a report issued in September reads as current because nothing on the
#: page says it is not, which is the failure "Still up?" fixed for the channel itself. The
#: HTTP column was folded into the verdict cell to pay for them.
#:
#: 2.3 also trims the footer to the document id, the time and this version. The generating
#: analyst and the run came off at the owner's instruction: the analyst is on the
#: `REPORT_GENERATE` audit row, which is the attributable copy, and `run` has printed the
#: single word `default` since the per-run schemas were merged.
#:
#: 3.0 — a second document, not a revision of this one. Cover page, table of contents, the
#: C-DAC/MeitY letterhead on every page, and the four sections an assessment is written into:
#: executive summary, brief description, observations, screenshots. It carries none of the
#: twelve evidence sections -- `EVIDENCE` is where those live, and the two reports divide the
#: work rather than one of them superseding the other.
#:
#: 3.0 also prints every timestamp in IST. `report_layout.REPORT_TZ` carries the reasoning.
#: Stored data is untouched -- the database is UTC and stays UTC.
#:
#: 3.0 gained the address each promoted host resolves to and the SHA-256 of the certificate it
#: served, both collected by the same probe that dates the liveness verdict.
FORMAT_VERSION = "2.3"

#: The two documents this module can produce, and the version each carries.
#:
#: **Both paths are live.** `DELIVERABLE` is the report modelled on what C-DAC issues today;
#: `EVIDENCE` is byte-for-byte what this module produced before 2026-09-18. Keeping the old
#: one is not sentiment: this format is going to a recipient who has not agreed to it yet, and
#: "we can go back" has to be one line rather than a revert through a week of other work.
EVIDENCE = "evidence"
DELIVERABLE = "deliverable"
FORMAT_VERSIONS = {EVIDENCE: FORMAT_VERSION, DELIVERABLE: "3.0"}

#: **The flip.** Change this to `EVIDENCE` and every report reverts, including the complaint
#: dispatcher's. Nothing else needs touching; `tests/test_channel_report.py` exercises both.
#: A caller may override per document with `meta["layout"]`.
LAYOUT = DELIVERABLE


def format_version(layout=None):
    """The version string for a layout. Unknown layouts fall back to the active one rather
    than raising: a report with a slightly wrong version number still reaches the recipient."""
    return FORMAT_VERSIONS.get(layout or LAYOUT, FORMAT_VERSIONS[LAYOUT])


#: How many sample messages the report carries. The full set goes in the CSV/JSON exports —
#: this is a document meant to be read, and a 900-page PDF is not read.
MESSAGE_SAMPLE = 40

#: How many creatives the contact sheet carries. Measured across the corpus: the median
#: channel has 13 distinct images and the 90th percentile 164, so this renders every image
#: for all but a handful of channels. Thumbnails are ~11KB of base64 each at 240px JPEG
#: (a 360px PNG is 127KB — sixteen times larger for a picture nobody reads text off), so
#: 200 costs about 2MB of PDF.
IMAGE_LIMIT = 200

#: How many URLs the report lists. Measured 2026-09-15 over `message_urls`: the median channel
#: posts 36 distinct URLs, the 90th percentile 293, and one channel 7,825. So this prints every
#: URL for nine channels in ten and states what it truncated for the rest — the full set is in
#: the JSON extract, which is where a several-thousand-row list belongs.
URL_LIMIT = 300


def generate_channel_report(actor, run, case, *, renderer, generated_by=None, audit=None,
                            logos=None):
    """The report as bytes, in whatever container `renderer` produces.

    **The format is the renderer's business and the content is this module's.** A PDF and a
    Word document are the same report — same sections, same order, same facts — differing only
    in what a recipient can do with them, so both come from `build_report_html` below and
    neither gets its own idea of what a report contains.

    `require` runs first, before the case is read or a single tag is written: an analyst
    without the capability must be told "not permitted", not handed a partly-built document
    or an error that implies the report would otherwise have worked.

    `logos` is the letterhead, as `{"cdac": data-uri, "meity": data-uri}` -- from
    `adapters/branding.logos()`, because this module may not open a file. Omitted, the
    document says the letterhead is missing rather than quietly rendering without it.
    """
    require(actor, Action.REPORT_GENERATE)

    channel = (case or {}).get("channel") or {}
    meta = {
        "run": run,
        "generated_by": generated_by or getattr(actor, "username", None) or "unknown",
        "generated_at": datetime.now(timezone.utc),
        "layout": LAYOUT,
        "format_version": format_version(LAYOUT),
        "logos": logos or {},
    }
    document = build_report_html(case, meta)
    rendered = renderer.render(document)

    if audit is not None:
        # What left, not what was in it. The report body is a second copy of the evidence and
        # has no business in an audit row; counts are enough to show a document was produced
        # and how much of the case it carried.
        #
        # `format` is recorded because the container is part of what was handed over: a PDF is
        # a fixed artefact and a Word file is one the recipient can alter, and a year later
        # "which of these did we send" is a question the log should answer.
        audit.record(
            actor, Action.REPORT_GENERATE, outcome="ok", run=run,
            target_platform="telegram", target_key=str(channel.get("channel_id") or ""),
            detail={
                "username": channel.get("username"),
                "format": getattr(renderer, "FORMAT", "pdf"),
                "format_version": meta["format_version"],
                "layout": LAYOUT,
                "bytes": len(rendered or b""),
                "messages": len(case.get("messages") or []),
                "images": len(case.get("images") or []),
            })
    return rendered


def report_filename(case, *, when=None, extension="pdf"):
    """A stable, sortable filename. Same inputs, same name.

    The stem does **not** vary with the format: a PDF and a Word file of the same extract are
    the same document, and an analyst holding both should be able to see that from the names.
    """
    channel = (case or {}).get("channel") or {}
    who = channel.get("username") or channel.get("channel_id") or "channel"
    stamp = (when or datetime.now(timezone.utc)).strftime("%Y%m%d")
    safe = "".join(c if (c.isalnum() or c in "-_") else "_" for c in str(who))
    return f"channel_report_{safe}_{stamp}.{str(extension).lstrip('.') or 'pdf'}"


def deliverable_filename(case, meta, *, extension="docx"):
    """The document id as the filename, which is how the reference report is named:
    `Telegram-216-2026-10092026-MahadevOnline-11Sep2026.docx`."""
    identifier = (meta or {}).get("document_id") or document_id(case, meta)
    return f"{identifier}.{str(extension).lstrip('.') or 'docx'}"


# --------------------------------------------------------------------------- the document
def build_report_html(case, meta):
    """The full report as one self-contained HTML document.

    Self-contained by necessity: the renderer prints a local file with no network, so an
    external stylesheet or webfont would silently not load and the report would come out
    unstyled without anything failing.

    **Plain, and quiet.** One weight of type, rules only where a rule separates something, and
    space instead of borders. Two earlier versions each failed in a different direction: the
    first wrapped the data in explanatory paragraphs, which reads as conclusions the tool did
    not draw; the second answered that with 8px monospace, boxed grids, numbered headings,
    record counts and a banner repeated on every page, which carried the same facts and was
    harder to read than either. Density is not the opposite of prose — restraint is.

    So: no section numbers, no row counts beside headings (the count is the length of the
    table underneath), no per-page furniture. Provenance sits at the end, where it can be
    checked without being read first.
    """
    case = case or {}
    channel = case.get("channel") or {}
    verdict = case.get("verdict") or {}
    meta = dict(meta or {})
    meta.setdefault("document_id", document_id(case, meta))
    layout = meta.get("layout") or LAYOUT
    meta.setdefault("format_version", format_version(layout))

    if layout == DELIVERABLE:
        # No trailing provenance block: the reference report has none, and nothing is lost by
        # dropping it. The document id is in the running footer of every page and the
        # generation date is a row of "Web Application Details", so the two facts it carried
        # are both still on the document -- in the places the reference puts them.
        blocks = _deliverable_blocks(case, channel, verdict, meta)
    else:
        blocks = [_masthead(channel, verdict, meta)]
        for index, (name, builder) in enumerate(_BUILDERS, start=1):
            body, records = builder(case)
            blocks.append(_section(index, name, body, records))
        blocks.append(_provenance(meta))

    return _SHELL.format(title=_esc(_display_name(channel)), body="\n".join(blocks))


def _deliverable_blocks(case, channel, verdict, meta):
    """The 3.0 document: letterhead, cover, contents, four numbered sections. Nothing else.

    **No annexures, and no masthead.** The two documents divide the work. The evidence layout
    carries everything the crawl collected; this one is the shape every report from this office
    is in, and appending twelve evidence sections behind its four would make it a different
    document from the one it is modelled on -- which is the whole reason it exists. Set
    `LAYOUT = EVIDENCE` for the collected detail.
    """
    blocks = [_DELIVERABLE_CSS,
              _running_header(meta), _running_footer(meta),
              _cover(channel, meta), _contents()]
    for index, (name, builder) in enumerate(_DELIVERABLE_BUILDERS, start=1):
        body, records = builder(case, meta)
        blocks.append(_section(index, name, body, records, label=f"{index}."))
    return blocks


def document_id(case, meta):
    """The identifier printed on the document, in the layout's own scheme.

    The deliverable follows the reference report exactly:
    `Telegram-216-2026-10092026-MahadevOnline-11Sep2026` --
    platform, complaint number, year, date the complaint was received (ddmmyyyy), channel,
    date of report generation (ddMonyyyy). A recipient files ours beside theirs, and an
    identifier in a different shape is one that does not sort with the rest of the folder.

    A channel the crawl found for itself has no complaint, so the number and the date of
    receipt are both left out: `Telegram-2026-mahadevbook888-21Sep2026`.

    The evidence layout keeps `TCR-<channel>-<date>-<digest>`. It is an internal record, its
    identifier is already quoted in audit rows, and changing it would break the one thing an
    identifier is for.
    """
    channel = (case or {}).get("channel") or {}
    meta = meta or {}
    when = meta.get("generated_at") or datetime.now(timezone.utc)
    if isinstance(when, str):
        stamp = when[:19]
    else:
        stamp = when.strftime("%Y%m%dT%H%M%S")

    if (meta.get("layout") or LAYOUT) != DELIVERABLE:
        seed = f"{channel.get('channel_id')}|{meta.get('run')}|{stamp}"
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:6].upper()
        return f"TCR-{channel.get('channel_id') or 'UNKNOWN'}-{stamp[:8]}-{digest}"

    # **Both complaint segments come out together when there is no complaint.** A report on a
    # channel the crawl found for itself was not filed under one: it has no number and no date
    # of receipt. Neither is substituted -- the channel id in the number's place reads as a
    # complaint reference that does not exist, and the generation date in the date's place
    # states a receipt that never happened.
    #
    #   filed      Telegram-216-2026-10092026-MahadevOnline-11Sep2026
    #   crawled    Telegram-2026-mahadevbook888-21Sep2026
    received = layout.as_ist(meta.get("complaint_date"))
    generated = layout.as_ist(when)
    segments = ["Telegram"]
    if meta.get("complaint_number"):
        segments.append(str(meta["complaint_number"]))
    segments.append(f"{(received or generated).year}")
    if received:
        segments.append(received.strftime("%d%m%Y"))
    segments.append(_id_name(channel))
    if generated:
        segments.append(f"{generated.day}{generated:%b}{generated.year}")
    return "-".join(segments)


def _id_name(channel):
    """The channel as an identifier segment: ASCII letters and digits, nothing else.

    A handle carries underscores and a title carries spaces, emoji and mathematical-bold
    letters; none of them belong in something used as a filename.

    **Normalised first.** `str.isalnum()` is True for `𝐌` and every other mathematical-bold
    letter, which is how operators title themselves here -- so filtering on it alone left
    `𝐌𝐀𝐇𝐀𝐃𝐄𝐕BOOK` in the identifier and in the filename built from it.

    `NFKC` rather than `extractors.fold_text`: the fold lowercases, and this segment is a name
    a reader recognises -- the reference writes `MahadevOnline`, not `mahadevonline`. NFKC maps
    `𝐌` to `M` and leaves the case alone.

    A title with no ASCII at all -- a wholly Cyrillic one, and there are plenty -- falls back
    to the channel id rather than a shared word, which would make two such reports collide.
    """
    import unicodedata

    raw = channel.get("username") or channel.get("title") or ""
    normalised = unicodedata.normalize("NFKC", str(raw))
    cleaned = "".join(c for c in normalised if c.isascii() and c.isalnum())
    return cleaned or str(channel.get("channel_id") or "UNKNOWN")


def _ban_field(channel):
    """"yes — Local law (India)", or "no". Never blank: `_fields` drops empty values, and a
    silently missing "Restricted" row would read as though the question was never asked."""
    ban = bans.of(channel)
    return f"yes, {ban.label}" if ban is not None else "no"


def _liveness_field(channel, now=None):
    """Whether the channel is still up, when anybody last looked, and what looked.

    **This is the field the whole document was missing.** A report that describes a channel
    without saying whether it still exists reads as current however old it is, and the request
    this system answers is specifically about channels that have *not* been taken down.

    `bans.status` returns UNCHECKED, never LIVE, when nothing has verified it — so the honest
    majority answer here is "not checked", and it says so rather than implying the channel is
    fine. `checked_by` separates an analyst who pressed the button from the crawl that read
    the restriction on its way past; both are evidence, and they are not the same claim.
    """
    state = bans.status(channel, now=now or datetime.now(timezone.utc))
    if not state.is_known:
        return ("not checked. No liveness check has run against this channel. "
                "This is not evidence that it is up.")
    when = _iso(state.checked_at) or "an unrecorded time"
    who = (channel.get("status_checked_by") or "").strip()
    by = (" by the crawl, while resolving it for other work"
          if who == bans.CHECKED_BY_CRAWL
          else f" by {_esc(who)}" if who else "")
    stale = ", and that is now stale" if state.is_stale else ""
    detail = f", {_esc(state.detail)}" if state.detail else ""
    return f"{state.label}{detail} (checked {when}{by}{stale})"


def _display_name(channel):
    return (channel.get("title") or channel.get("username")
            or f"Channel {channel.get('channel_id')}")


# --------------------------------------------------------------------------- masthead
def _masthead(channel, verdict, meta):
    """Title, handle, verdict, and the four facts that place the document. Nothing else.

    An earlier version put document id, run, generator, timestamp, format version and extract
    source in a boxed three-column grid above the title. All of it is true and almost none of
    it is what a reader opens the page for; provenance belongs at the end, where it can be
    checked without being read first.
    """
    risk = verdict.get("risk_score")
    band = _risk_band(risk)
    handle = channel.get("username")
    # The ban category leads. "Restricted by Telegram under local law (India)" is a
    # jurisdiction acting on the conduct this report describes, and burying that inside
    # Telegram's own sentence understates the strongest external evidence the document has.
    ban = bans.of(channel)
    restricted = ""
    if ban is not None:
        # When Telegram gave no parseable category there is nothing to lead with, and
        # "Already banned — Restricted" would be saying the same word twice.
        headline = ("Telegram has restricted this channel"
                    if ban.category == bans.UNKNOWN
                    else f"Already banned: {_esc(ban.label)}")
        restricted = (f"<p class='flag'>{headline}. "
                      + (f"Telegram's words: “{_esc(ban.text)}” " if ban.text else "")
                      + "Its stored history may be incomplete.</p>")
    return f"""
<header>
  <h1>{_esc(_display_name(channel))}</h1>
  <p class="sub">{('@' + _esc(handle) + ' · ') if handle else ''}{_esc(
        channel.get('channel_id'))}</p>
  <p class="verdict"><b class="{band['cls']}">{_esc(verdict.get('classification')
        or 'Unassessed')}</b> · risk {_fmt(risk)}/100</p>
  {restricted}
</header>"""


def _provenance(meta):
    """What this document is, when it was made, and -- when there was one -- why. At the end.

    At the end rather than the top: it is what a reader checks, not what they open the page
    for. An earlier version put it in a boxed grid above the title and repeated a condensed
    form on every page, which is a lot of furniture for a line nobody reads twice.

    **The generating analyst and the run were removed on 2026-09-15, at the owner's
    instruction.** Neither is lost: `generate_channel_report` records the actor on the
    `REPORT_GENERATE` audit row, which is the attributable copy and the one that survives the
    document being forwarded, and `run` has been pinned to `default` since the single-dataset
    move -- a field that can only ever print one value tells a reader nothing. `meta` still
    carries both, because the audit row and `document_id` are built from them.

    `issued_for` names the reason a document exists when something other than an analyst
    pressing the button asked for it -- today, the complaint number a report was pulled under.
    It is a line rather than a section, and absent when nothing set it.
    """
    issued = (meta.get("issued_for") or "").strip()
    reason = f" · issued for {_esc(issued)}" if issued else ""
    # One source line, because `docx_report._clean` keeps an explicit newline as a line break
    # -- wrapped for the margin here, the Word file split the sentence after the timestamp.
    ident, when = _esc(meta.get("document_id")), _iso(meta.get("generated_at"))
    version = _esc(meta.get("format_version"))
    return f"""
<footer>
  <p>{ident} · generated {when} · format v{version}{reason}</p>
</footer>"""


# ----------------------------------------------------------------- the deliverable, 3.0
#: The standing front matter. Constants because they are the same on every report and an
#: analyst editing the wording should not have to find it inside a format string.
PURPOSE = ("The purpose of this report is to provide the technical assessment of the targeted "
           "Telegram channel, to determine whether it is an online money game or otherwise, "
           "and to categorise the channel accordingly.")
PREPARED_FOR = ("PMU (Legal) Team, Online Gaming Authority of India (OGAI), "
                "Cyber Law Division, MeitY")
PREPARED_BY = "Centre for Development of Advanced Computing (C-DAC), Hyderabad"

#: How many promoted items the executive summary lists before pointing at the annexures.
#: It is a summary; a channel referencing three hundred others belongs in annexure J.
SUMMARY_ROWS = 25

#: What marks a URL as a messaging contact rather than a site. `wa.link` is a shortener the
#: operators in this corpus use as often as the official host.
_WHATSAPP_MARKS = ("wa.me", "wa.link", "whatsapp.com", "chat.whatsapp")

#: Layout for the parts the evidence report never had. Kept here rather than in
#: `report_layout.SHELL` because the search report shares that shell and has no cover, no
#: contents page and no letterhead -- rules it never uses would be rules somebody later has to
#: work out the purpose of.
#:
#: **The running header and footer are `position: fixed`.** That is what makes a print engine
#: repeat them on every page. Word does not read CSS at all -- `adapters/docx_report.py` lifts
#: these two blocks into a real `section.header` and `section.footer`.
_DELIVERABLE_CSS = """
<style>
  @page { size: A4; margin: 30mm 16mm 22mm; }

  .running-header, .running-footer { position: fixed; left: 0; right: 0;
      display: flex; align-items: center; justify-content: space-between; color: #444; }
  .running-header { top: -22mm; border-bottom: 1px solid #1a1a1a; padding-bottom: 4px; }
  .running-footer { bottom: -14mm; border-top: 1px solid #e6e6e6; padding-top: 4px;
      font-size: 8.5px; color: #888; }
  .running-header p, .running-footer p { margin: 0; }
  .running-header img { height: 13mm; width: auto; }
  .running-header .mark { font-size: 11px; font-weight: 600; letter-spacing: .14em;
      text-transform: uppercase; color: #7a1c16; }

  .cover { break-after: page; padding-top: 42mm; text-align: center; }
  .cover .doc-title { font-size: 26px; font-weight: 700; letter-spacing: .04em; margin: 0; }
  .cover .for { margin: 14px 0; color: #666; font-size: 13px; }
  .cover .subject { font-size: 19px; font-weight: 600; margin: 0; }
  .cover .rid { margin-top: 34px; font-size: 10px; color: #666; }

  .toc { break-after: page; }
  .toc h2 { font-size: 13px; letter-spacing: .08em; text-transform: uppercase; }
  .toc .toc-entry { margin: 5px 0; }
  /* A cell holding one entry per line -- the endpoint and certificate lists -- keeps its
     newlines. Without this they collapse to spaces here while the Word renderer, which reads
     an explicit newline as a line break, shows them one per line: the same report, two
     shapes. */
  table.wide td { white-space: pre-line; }
</style>"""


def _running_header(meta):
    """The letterhead, repeated on every page: MeitY left, `Confidential` centre, C-DAC right.

    **Says so when a logo is missing**, rather than rendering a narrower header that looks
    deliberate. `meta["logos"]` is filled by the composition root -- this module may not open
    a file -- so the failure mode worth guarding is a caller that forgot, and a report that
    silently loses its letterhead is one nobody notices until it has been sent.
    """
    logos = meta.get("logos") or {}
    left = logos.get("meity")
    right = logos.get("cdac")
    missing = "" if (left and right) else _note("Letterhead images unavailable.")
    # `<p>`, not `<span>`: the Word reader only collects text inside a block element, so a
    # bare span here would render in the PDF and silently vanish from the DOCX header.
    return f"""
<div class="running-header">
  {f'<img src="{_esc(left)}" alt="MeitY">' if left else ''}
  <p class="mark">Confidential</p>
  {f'<img src="{_esc(right)}" alt="C-DAC">' if right else ''}
</div>{missing}"""


def _running_footer(meta):
    """Repeated on every page. The report id and nothing else.

    No page number: Chrome's `--print-to-pdf` has no header/footer template and CSS page
    counters live in `@page` margin boxes it does not implement, so a counter here would
    render as literal text. The Word renderer inserts a real `PAGE` field, which is the
    container this document is actually worked in.
    """
    return (f'<div class="running-footer">'
            f'<p class="rid">ReportId:{_esc(meta.get("document_id"))}</p>'
            f'</div>')


def _cover(channel, meta):
    """Page one. Title, subject, report id — nothing a reader has to act on."""
    return f"""
<div class="cover">
  <p class="doc-title">TECHNICAL ASSESSMENT REPORT</p>
  <p class="for">for the</p>
  <p class="subject">{_esc(_display_name(channel))} : Telegram Channel</p>
  <p class="rid">ReportId:{_esc(meta.get("document_id"))}</p>
</div>"""


def _contents():
    """Page two. Names only, no page numbers — see `_running_footer` for why the PDF cannot
    have them. `adapters/docx_report.py` replaces this whole block with a real Word TOC field,
    which Word fills in with page numbers when the document is opened."""
    rows = [f'<p class="toc-entry">{index}. {_esc(name)}</p>'
            for index, (name, _b) in enumerate(_DELIVERABLE_BUILDERS, start=1)]
    return f'<nav class="toc"><h2>Table of contents</h2>{"".join(rows)}</nav>'


# --------------------------------------------------------------- the written sections
# Stage 1 puts the headings in and leaves the writing to the analyst. The tables arrive in
# stage 2 and the screenshots in stage 4; an empty section that says what belongs in it is a
# document somebody can work in, which is the whole point of the re-cut.
def _d_executive(case, meta):
    """§1, laid out and labelled as the reference report lays it out.

    Bold labels over indented values for the front matter, then the three tables it draws,
    its Major Observations row, and its Web Application Details. **The column names are its
    own** -- `Promote`, `Whatsapp Number`, `Links Promoted`, `Time Stamp` -- because a
    recipient reads these beside reports from the same office and a renamed column reads as a
    different field.

    **A row with nothing in it is left out**, as the reference leaves them out. What is not
    left out is a row we hold nothing for *yet*: "Network Endpoint Details" says it is not
    collected, because the field exists in this format and a silent absence reads as "none
    found" rather than "not looked for".

    **The status columns say what we checked and when, not "Active & Available".**
    `bans.status` returns `unchecked` rather than `live` when nothing has looked, and
    `link_liveness` separates `blocked` -- a site refusing *us* -- from `dead`. Printing a
    stronger word than the evidence supports is the failure both of those modules exist to
    prevent, and this is the page a recipient reads.
    """
    channel = case.get("channel") or {}
    issued = (meta.get("issued_for") or "").strip()

    body = _label("Purpose of the Report:") + _value(PURPOSE)
    body += _label("Prepared For:") + _value(PREPARED_FOR)
    body += _label("Prepared By:") + _value(PREPARED_BY)
    if issued:
        body += _label("Complaint:") + _value(issued)

    body += _label("Channels Details:")
    body += _table(
        ["S.No", "Telegram Channel", "Telegram Link", "Status", "Time Stamp"],
        [("1", _display_name(channel), _channel_link(channel),
          _channel_status(channel), _stamp(bans.status(channel).checked_at))],
        wide=True, whole=(0,))

    promoted = _promoted_rows(case)[:SUMMARY_ROWS]
    body += _table(
        ["S.No", "Promote", "Link", "Status", "Time Stamp"],
        [(str(index), row["name"], row["link"], row["status"], row["checked"])
         for index, row in enumerate(promoted, start=1)],
        wide=True, breakable=True, whole=(0,))

    contacts = _contact_rows(case)
    body += _table(
        ["S.No", "Whatsapp Number", "Links Promoted", "Status", "Time Stamp"],
        [(str(index), row["number"], "", "", "")
         for index, row in enumerate(contacts, start=1)],
        wide=True, breakable=True, whole=(0,))
    if contacts:
        body += _note("Links Promoted is filled in by the assessing analyst, from what the "
                      "operator sends once the number is contacted. The crawl collects the "
                      "number; it does not have that conversation.")

    body += _table(None, [("Major Observations", _observations(case))], wide=True)

    body += _label("Web Application Details:")
    endpoints = _endpoints(case)
    body += _table(None, [row for row in (
        ("Network Endpoint Details", endpoints),
        ("SHA256 Certificate", _certificates(case)),
        ("Merchant A/c Details", _merchant_accounts(case)),
        ("Date of Complaint", _day(meta.get("complaint_date"))),
        ("Date of Testing", _tested_on(case)),
        ("Date of Report Generation", _day(meta.get("generated_at"))),
    ) if row[1]], wide=True, raw=True)
    return body, 1 + len(promoted) + len(contacts)


def _label(text):
    """A bold run-in label on its own line, the way the reference writes its front matter."""
    return f"<p class='label'>{_esc(text)}</p>"


def _value(text):
    """The line under a label, indented one step. Not a table cell: the reference only becomes
    tabular once there is more than one of something."""
    return f"<p class='value'>{_esc(text)}</p>"


def _observations(case):
    """The one-paragraph summary of what was found, drawn from the counts.

    Not prose about the channel -- that is section 2, and it is the analyst's to write. This
    states what the evidence tables above it contain, so the cell is never empty and never
    says more than the rows behind it.
    """
    websites = [w for w in (case.get("websites") or []) if not w.get("mainstream_platform")]
    live = [w for w in websites if w.get("verdict") in ("live", "blocked")]
    iocs = case.get("iocs") or {}
    parts = [_count(len(case.get("messages") or []), "message held", "messages held"),
             f"{_count(len(websites), 'operator-linked domain', 'operator-linked domains')} "
             f"({len(live)} responding when checked)",
             _count(len(iocs.get("phones") or []), "contact number", "contact numbers"),
             _count(len(iocs.get("upi_ids") or []), "UPI ID", "UPI IDs"),
             _count(len(iocs.get("wallets") or []), "crypto wallet", "crypto wallets")]
    return "; ".join(parts) + "."


def _count(number, one, many):
    """"1 message held", "2 messages held". A report that says "1 messages" reads as
    machine-written, which is the one thing this document cannot afford to look like."""
    return f"{number} {one if number == 1 else many}"


def _channel_link(channel):
    return (channel.get("tme_link")
            or (f"https://t.me/{channel['username']}" if channel.get("username") else None)
            or f"id {channel.get('channel_id')}")


#: The reference report's own status vocabulary, mapped from ours. It prints
#: `Active & Available` against every row because every site in it was up; these are the same
#: register for the answers it never had to write.
#:
#: **`unchecked` is not in it, and must not be.** `bans.status` returns `Not Checked` when
#: nothing has looked, `link_liveness` separates `blocked` -- a site refusing *us* -- from
#: `dead`, and both distinctions are the reason those modules exist. Printing
#: `Active & Available` for a host nobody probed would be the confident wrong answer they were
#: written to prevent, so it keeps its own words.
#:
#: The evidence layout is untouched: `Live (200)` is the right register for an internal
#: record, and the HTTP code belongs with it.
AVAILABILITY = {
    "live": "Active & Available",
    "blocked": "Active, Access Restricted",
    "dead": "Not Available",
    "unknown": "Not Determined",
}
NOT_CHECKED = "Not Checked"


def _availability(website):
    """A site's status in the reference report's words. No HTTP code: the reference carries
    none, and the code is in annexure H of the evidence report for anyone who needs it."""
    return AVAILABILITY.get((website or {}).get("verdict"), NOT_CHECKED)


def _channel_status(channel):
    """"Live", "Restricted: local law (India)", or "Not checked" -- with a stale marker.

    One short cell, unlike the Identity annexure's sentence: a table column has to be readable
    down the page. What it must not do is soften `unchecked` into anything that reads as up.
    """
    state = bans.status(channel)
    if not state.is_known:
        return NOT_CHECKED
    if state.state == bans.LIVE:
        return AVAILABILITY["live"] + (", stale" if state.is_stale else "")
    # A restricted channel is not "not available" -- it is available and acted against, and
    # which authority acted is the strongest external evidence the document has.
    return f"{_title(state.label)}{', stale' if state.is_stale else ''}"


def _promoted_rows(case):
    """What this channel pushes: its operator's sites, its WhatsApp contacts, its referrals.

    Mainstream platforms are left out. Every channel links to youtube and instagram and
    listing them here would bury the four hosts the report is about -- the same judgement
    `link_liveness.due_for_probe` makes about what is worth a probe.
    """
    rows = []
    for site in case.get("websites") or []:
        if site.get("mainstream_platform") or site.get("suppressed"):
            continue
        rows.append({"name": site.get("domain"), "link": site.get("domain"),
                     "kind": "Website", "status": _availability(site),
                     "checked": _stamp(site.get("checked_at")),
                     "rank": -(site.get("mentions") or 0)})
    for url in case.get("urls") or []:
        value = (url.get("url") or "")
        if not any(mark in value.lower() for mark in _WHATSAPP_MARKS):
            continue
        rows.append({"name": "WhatsApp contact", "link": value, "kind": "WhatsApp",
                     "status": _availability(url), "checked": "",
                     "rank": -(url.get("mentions") or 0)})
    for edge in (case.get("network") or {}).get("out") or []:
        label = _row_get(edge, "label", "ref_key", "target_id")
        if not label:
            continue
        rows.append({"name": label, "link": f"https://t.me/{str(label).lstrip('@')}",
                     "kind": "Telegram channel", "status": NOT_CHECKED, "checked": "",
                     "rank": -int(_row_get(edge, "cnt", "count") or 0)})
    # Grouped by kind, then by how hard each was pushed -- the order the reference report
    # lists them in: the channels it feeds, then the sites, then the number to message.
    order = {"Telegram channel": 0, "Website": 1, "WhatsApp": 2}
    rows.sort(key=lambda r: (order.get(r["kind"], 9), r["rank"], str(r["name"])))
    return rows


def _contact_rows(case):
    """The contact numbers the channel published. One row each, and the rest left blank.

    **"Links Promoted" is what the operator sends *after* somebody messages the number.** That
    is a WhatsApp conversation an analyst has, and the crawl has no access to it -- so the
    column is theirs to fill, along with the status and timestamp that describe those sites.

    An earlier version filled it by co-occurrence: a number and a domain appearing in the same
    Telegram message. That is a different claim from the one this column makes, and a weaker
    one -- and it fired on a transaction reference that happened to contain the number's
    digits. A blank an analyst fills is worth more than a guess they have to check.
    """
    return [{"number": phone.get("value")}
            for phone in (case.get("iocs") or {}).get("phones") or []]


def _merchant_accounts(case):
    """The UPI IDs collected, as one cell.

    The account-holder *name* beside them in the reference report is read off a payment page's
    DOM, which is the sister team's work on the promoted application, not the crawl's. Left to
    the analyst rather than guessed at.
    """
    upis = (case.get("iocs") or {}).get("upi_ids") or []
    if not upis:
        return None
    return ", ".join(str(u.get("value")) for u in upis[:12])


def _tested_on(case):
    """When the promoted hosts were last probed -- the nearest thing we have to the
    reference's "Date of Testing"."""
    stamps = [w.get("checked_at") for w in (case.get("websites") or [])
              if w.get("checked_at")]
    if not stamps:
        return None
    try:
        return _day(max(stamps))
    except TypeError:
        return _day(stamps[0])


def _endpoints(case):
    """The Website/IP grid the reference report nests here, as a nested table.

    One row per host, **every address it resolved to on its own line** in the second cell, and
    the host as a clickable link. The host is not repeated beside each address -- it is the
    column, which is the whole reason the reference draws a grid rather than a list.

    Nothing is collapsed and nothing is summarised under it. An earlier version folded shared
    CDN edges into a count, which reads well and loses the addresses; a later one kept the
    rows and explained them in a note, which said the same thing twice and got the provider
    names inconsistent between the two. The reference lists what resolved, and so does this.
    """
    rows = [(_link(site.get("domain")), "\n".join(a for a, _p, _n in _address_rows(site)))
            for site in _operator_sites(case) if site.get("ip_addresses")]
    if not rows:
        return _pending("No probed host resolved to an address.")
    return _table(["Website Name", "IP Details"], rows, wide=True, raw=True)


def _address_rows(site):
    """`(address, provider, ptr)` for one site, tolerating arrays of different lengths.

    `zip` and not an index: the three are written together by one probe, and a report is not
    the place to find out that one of them is short.
    """
    addresses = list(site.get("ip_addresses") or ())
    providers = list(site.get("ip_providers") or ())
    names = list(site.get("ip_ptr") or ())
    providers += [""] * (len(addresses) - len(providers))
    names += [""] * (len(addresses) - len(names))
    return list(zip(addresses, providers, names))


def _certificates(case):
    """"host - <sha256>", one per line.

    **The strongest link this table draws.** Two sites serving one certificate are one
    deployment, whatever their domains say, and that is a finding a recipient can act on
    without any further access.
    """
    rows = [(_link(site.get("domain")), site["cert_sha256"])
            for site in _operator_sites(case) if site.get("cert_sha256")]
    if not rows:
        return _pending("No probed host completed a TLS handshake.")
    return _table(["Website Name", "SHA 256 Certificate"], rows, wide=True, raw=True,
                  breakable=True)


def _operator_sites(case):
    """The channel's own hosts, most-mentioned first. Mainstream platforms are left out for
    the reason `_promoted_rows` leaves them out: their addresses say nothing about anybody."""
    sites = [w for w in (case.get("websites") or [])
             if w.get("domain") and not w.get("mainstream_platform")]
    sites.sort(key=lambda w: (-(w.get("mentions") or 0), str(w.get("domain"))))
    return sites


def _pending(reason):
    """A row that exists so the gap is visible in the draft rather than found at review."""
    return f"Not collected. {reason}"


def _d_description(case, meta):
    return "", 0


def _d_observations(case, meta):
    return "", 0


def _d_screenshots(case, meta):
    return "", 0


#: (canonical name, builder). Builders take `(case, meta)` — unlike `_BUILDERS`, which take
#: the case alone — because this half of the document is about the assignment as much as the
#: channel: who asked for it, under which complaint, and when it was produced.
_DELIVERABLE_BUILDERS = (
    ("Executive summary", _d_executive),
    ("Brief description", _d_description),
    ("Observations", _d_observations),
    ("Screenshots", _d_screenshots),
)

DELIVERABLE_SECTIONS = tuple(name for name, _builder in _DELIVERABLE_BUILDERS)


# --------------------------------------------------------------------------- sections
def _s_summary(case):
    messages = case.get("messages") or []
    websites = case.get("websites") or []
    operator_sites = [w for w in websites if not w.get("mainstream_platform")]
    files = ((case.get("attachments") or {}).get("files")) or []
    installers = [f for f in files if "installer" in (f.get("flag") or "")]
    iocs = case.get("iocs") or {}
    images = case.get("images") or []

    counts = [
        ("Messages stored", len(messages)),
        ("Domains", len(websites)),
        ("Operator-linked domains", len(operator_sites)),
        ("URLs", len(case.get("urls") or [])),
        ("Crypto wallets", len(iocs.get("wallets") or [])),
        ("UPI IDs", len(iocs.get("upi_ids") or [])),
        ("Phone numbers", len(iocs.get("phones") or [])),
        ("Email addresses", len(iocs.get("emails") or [])),
        ("File attachments", len(files)),
        ("Installers", len(installers)),
        ("Images", len(images)),
    ]
    body = "<table class='counts'>" + "".join(
        f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in counts) + "</table>"
    if not messages:
        body += _note("MESSAGES-STORED=0. Channel not fetched, platform-restricted, or "
                      "image-only. Not evidence of inactivity.")
    return body, len(counts)


def _s_identity(case):
    channel = case.get("channel") or {}
    aliases = channel.get("aliases") or []
    rows = [
        ("Title", channel.get("title")),
        ("Handle", f"@{channel['username']}" if channel.get("username") else None),
        ("Link", channel.get("tme_link")),
        ("Aliases", ", ".join(str(a) for a in aliases) if aliases else None),
        ("Members", channel.get("members")),
        ("Language", channel.get("language")),
        ("Crawl status", channel.get("status")),
        # The label, not a bare yes/no: a reader deciding what to do about this channel needs
        # to know whether a jurisdiction acted or a storefront declined to display it.
        ("Restricted", _ban_field(channel)),
        # And whether it is still there. "Restricted: no" says Telegram has not acted; it does
        # not say the channel exists. A recipient acting on this document needs both.
        ("Still up?", _liveness_field(channel)),
    ]
    body = _fields(rows)
    description = channel.get("description")
    if description:
        body += ("<h3>Profile text, as published</h3>"
                 f"<pre class='verbatim'>{_esc(description)}</pre>")
    return body, len([r for r in rows if r[1] not in (None, "")])


def _s_assessment(case):
    """The verdict, and who reached it.

    An analyst may overrule the classifier, and the two are different claims: one is a score a
    model computed from stored evidence, the other is a person saying they read the channel.
    A document that prints 85/100 without saying which is misleading in the direction that
    matters, so an override states itself, names who set it, gives the reason they typed, and
    keeps the classifier's own numbers underneath. Removing the machine's figures would make
    the override unreviewable; the point of the section is that both are visible.
    """
    verdict = case.get("verdict") or {}
    signals = verdict.get("signals") or []
    manual = verdict.get("risk_source") == "analyst"

    rows = [("Classification", verdict.get("classification")),
            ("Risk score", f"{_fmt(verdict.get('risk_score'))}/100")]
    if manual:
        who = verdict.get("risk_set_by") or "an analyst"
        when = verdict.get("risk_set_at")
        rows += [("Set by", f"{who}{f' on {when}' if when else ''}"),
                 ("Reason given", verdict.get("risk_reason")),
                 ("Classifier said",
                  f"{verdict.get('classifier_classification') or 'nothing'}"
                  f" ({_fmt(verdict.get('classifier_risk_score'))}/100)")]
    body = _fields(rows)

    body += _table(["Severity", "Category", "Detail", "Matched", "Points"],
                   [(_title(s.get("severity")), _title(s.get("category")), s.get("detail"),
                     ", ".join(str(x) for x in (s.get("matched") or [])), s.get("points"))
                    for s in signals])
    body += _note(
        "Analyst assessment, recorded against this channel. The signal table below is the "
        "automated classifier's working, which the assessment above overrides."
        if manual else
        "Automated classifier output. Triage input, not a conclusion.")
    return body, len(signals)


def _s_india(case):
    channel = case.get("channel") or {}
    signals = channel.get("india_signals") or []
    body = _fields([("Targets India", "yes" if channel.get("targets_india") else "no")])
    body += _table(["Signal"], [(s,) for s in signals])
    return body, len(signals)


def _s_operators(case):
    operators = case.get("operators") or []
    bots = case.get("bots") or []
    body = "<h3>Administrators</h3>" + _table(
        ["Identifier", "Name"],
        [(_row_get(o, "username", "identifier", "id"), _row_get(o, "name", "title"))
         for o in operators])
    if not operators:
        body += _note("Platform hides administrators for most broadcast channels. "
                      "Absence is expected.")
    body += "<h3>Bots referenced</h3>" + _table(
        ["Bot", "Mentions"],
        [(_row_get(b, "username", "identifier", "name"), _row_get(b, "mentions", "count"))
         for b in bots])
    return body, len(operators) + len(bots)


def _s_financial(case):
    iocs = case.get("iocs") or {}
    wallets = iocs.get("wallets") or []
    upi = iocs.get("upi_ids") or []
    body = "<h3>Crypto wallets</h3>" + _table(
        ["Address", "Chain", "Mentions", "Also in"],
        [(w.get("value"), _title(w.get("wallet_type")), w.get("mentions"),
          _peers(w.get("also_channels"))) for w in wallets], breakable=True)
    body += "<h3>UPI IDs</h3>" + _table(
        ["UPI ID", "Mentions", "Also in"],
        [(u.get("value"), u.get("mentions"), _peers(u.get("also_channels"))) for u in upi],
        breakable=True)
    if wallets or upi:
        body += _note("“Also in” counts further channels in this run carrying the same "
                      "identifier. That is the strongest single sign one operator runs "
                      "them all.")
    return body, len(wallets) + len(upi)


def _s_contacts(case):
    iocs = case.get("iocs") or {}
    phones = iocs.get("phones") or []
    emails = iocs.get("emails") or []
    body = "<h3>Phone numbers</h3>" + _table(
        ["Number", "Found via", "Mentions", "Also in"],
        [(p.get("value"), _phone_source(p.get("source")), p.get("mentions"),
          _peers(p.get("also_channels"))) for p in phones], breakable=True)
    if phones:
        body += _note("“Found via” records how each number was identified. A WhatsApp link is "
                      "the contact by construction; wording nearby is an inference.")
    body += "<h3>Email addresses</h3>" + _table(
        ["Address", "Mentions", "Also in"],
        [(e.get("value"), e.get("mentions"), _peers(e.get("also_channels")))
         for e in emails], breakable=True)
    return body, len(phones) + len(emails)


def _s_websites(case):
    """Hosts, then the full URLs as posted.

    **A host is not the evidence; the path usually is.** The section listed domains only until
    2026-09-15, so a report named `pay.example.com` and never
    `pay.example.com/r/?aff=9134` — and the affiliate id in that query string is what ties a
    site to the operator promoting it. The URLs were in the case file, the JSON export and the
    console's Websites tab the whole time; only the document dropped them.

    They go last and under their own heading rather than replacing the host tables. A host
    with nine mentions is a summary a reader acts on; three hundred URLs are the working
    underneath it, and putting them first would bury the finding in its own evidence.
    """
    websites = case.get("websites") or []
    urls = case.get("urls") or []
    operator = [w for w in websites if not w.get("mainstream_platform")]
    mainstream = [w for w in websites if w.get("mainstream_platform")]
    body = _fields([("Liveness checked", _sweep(operator))])
    body += "<h3>Operator-linked hosts</h3>" + _table(
        ["Domain", "Mentions", "Also in", "Link check", "Checked", "Last up", "Last down",
         "Page title"],
        [(w.get("domain"), w.get("mentions"), _peers(w.get("also_in_channels")),
          _link_check(w), _iso(w.get("checked_at")),
          _iso(w.get("last_live_at")), _iso(w.get("last_dead_at")),
          (w.get("page_title") or "")[:40]) for w in operator], breakable=True,
        whole=(1, 2))
    if operator:
        body += _note(
            "“Checked” is when the site was last probed — the stale ones are re-probed as "
            "this document is produced. “Last up” and “Last down” are the last time each "
            "answer was true, so a host can carry both: one that served in August and is "
            "gone now is a different finding from one that never resolved. n/a means no "
            "probe has ever recorded that answer, which is not the same as it never "
            "happening. “Blocked” is the site refusing this machine, which is a site that "
            "is up.")
    body += (f"<h3>Mainstream platforms ({len(mainstream)})</h3>"
             + _table(["Domain", "Mentions"],
                      [(w.get("domain"), w.get("mentions")) for w in mainstream], breakable=True))
    if mainstream:
        body += _note("Excluded from OPERATOR-LINKED count. Present in most channels; "
                      "non-discriminating.")

    # Every URL the channel posted, mainstream and operator alike, in one list — the section
    # above already separates them by host, and a second split here would ask a reader to
    # reconcile two partial lists to answer "what did it link to".
    shown = urls[:URL_LIMIT]
    # "Checked" here for the same reason it is on the hosts table: a verdict with no date on
    # it reads as current however old it is, and this table used to carry exactly that.
    body += "<h3>Full URLs as posted</h3>" + _table(
        ["URL", "Mentions", "Link check", "Checked"],
        [(u.get("url"), u.get("mentions"), _link_check(u), _iso(u.get("checked_at")))
         for u in shown], breakable=True, whole=(1,))
    if len(urls) > len(shown):
        body += _note(f"Showing {len(shown)} of {len(urls)} distinct URLs, "
                      f"{len(urls) - len(shown)} omitted (limit {URL_LIMIT}). "
                      f"Full set in the JSON extract.")
    return body, len(websites) + len(shown)


def _s_attachments(case):
    attachments = case.get("attachments") or {}
    counts = attachments.get("counts") or {}
    files = attachments.get("files") or []
    body = ""
    if counts:
        body += "<table class='counts'>" + "".join(
            f"<tr><th>{_esc(k)}</th><td>{v}</td></tr>"
            for k, v in sorted(counts.items())) + "</table>"
    body += "<h3>Downloadable files</h3>" + _table(
        ["File name", "Type", "Size", "Date", "Flag"],
        [(f.get("file_name") or "(unnamed)", f.get("mime_type") or "",
          f.get("size") or "", _iso(f.get("date")), _title(f.get("flag") or ""))
         for f in files], breakable=True, whole=(3,))
    return body, len(files)


def _s_network(case):
    network = case.get("network") or {}
    outbound = network.get("out") or []
    inbound = network.get("in") or []
    body = "<h3>References made</h3>" + _table(
        ["Target", "Relationship", "Times"],
        [(_row_get(e, "label", "ref_key", "target_id"), _title(_row_get(e, "edge_type")),
          _row_get(e, "cnt", "count")) for e in outbound])
    body += "<h3>References received</h3>" + _table(
        ["Source", "Relationship", "Times"],
        [(_row_get(e, "label", "from_channel_id"), _title(_row_get(e, "edge_type")),
          _row_get(e, "cnt", "count")) for e in inbound])
    return body, len(outbound) + len(inbound)


def _s_messages(case):
    messages = case.get("messages") or []
    shown = messages[:MESSAGE_SAMPLE]
    body = _table(
        ["ID", "Date", "Media", "Text"],
        [(m.get("message_id"), _iso(m.get("date")), "Y" if m.get("has_media") else "-",
          (m.get("text") or "")[:700]) for m in shown], breakable=True, whole=(0, 1, 2))
    if len(messages) > len(shown):
        body += _note(f"SAMPLE {len(shown)} OF {len(messages)}. Full set in JSON/CSV extract.")
    return body, len(shown)


def _s_images(case):
    """The contact sheet — last, because it is the bulk of the document."""
    images = case.get("images") or []
    shown = [i for i in images if i.get("thumbnail")][:IMAGE_LIMIT]
    if not shown:
        return "", 0

    tiles = []
    for index, image in enumerate(shown, 1):
        digest = str(image.get("sha256") or "")
        marks = []
        if int(image.get("posted_times") or 1) > 1:
            marks.append(f"x{image.get('posted_times')}")
        if int(image.get("also_channels") or 0) > 0:
            marks.append(f"+{image.get('also_channels')}ch")
        ocr = (image.get("ocr_text") or "").strip()
        tiles.append(
            "<figure class='tile'>"
            f"<img src=\"{_esc(image['thumbnail'])}\" alt=\"{index:03d}\">"
            f"<figcaption><span class='idx'>{index:03d}</span> "
            f"{_esc(digest[:12])}"
            + (f"<span class='mark'>{_esc(' '.join(marks))}</span>" if marks else "")
            + (f"<span class='ocr'>{_esc(ocr[:120])}</span>" if ocr else "")
            + "</figcaption></figure>")

    body = f"<div class='sheet'>{''.join(tiles)}</div>"
    omitted = len(images) - len(shown)
    if omitted > 0:
        body += _note(f"Showing {len(shown)} of {len(images)} distinct images, {omitted} "
                      f"omitted (limit {IMAGE_LIMIT}, or no readable thumbnail).")
    body += _note("240px thumbnails. Originals retained in the media store. "
                  "x<n> = times posted, +<n>ch = further channels carrying the same file.")

    # The manifest exists because the tile caption cannot. A tile is 84px wide and a SHA-256
    # is 64 characters, so the caption can only ever show a prefix — and a prefix is not
    # something a reader can act on. Telling them the hash is reverse-searchable while
    # printing twelve characters of it would be an instruction they cannot follow.
    body += "<h3>Image manifest</h3>"
    body += _table(
        ["#", "SHA-256", "Posted", "Also in"],
        [(f"{index:03d}", image.get("sha256"), image.get("posted_times") or 1,
          _peers(image.get("also_channels")))
         for index, image in enumerate(shown, 1)], breakable=True)
    body += _note("Paste a SHA-256 into Reverse Lookup to list every channel carrying the "
                  "same file.")
    return body, len(shown)


#: (canonical name, builder). Order is the document order and is fixed — see the module
#: docstring. `SECTIONS` is derived from it so the two can never disagree.
_BUILDERS = (
    ("Summary", _s_summary),
    ("Channel identity", _s_identity),
    ("Assessment", _s_assessment),
    ("India targeting", _s_india),
    ("Operators and bots", _s_operators),
    ("Financial indicators", _s_financial),
    ("Contact points", _s_contacts),
    ("Websites and infrastructure", _s_websites),
    ("Attachments", _s_attachments),
    ("Reference network", _s_network),
    ("Message sample", _s_messages),
    ("Images posted", _s_images),
)

SECTIONS = tuple(name for name, _builder in _BUILDERS)


# --------------------------------------------------------------------------- primitives










def _sweep(websites):
    """When the liveness checks on this page were taken, in one line.

    **The oldest is the load-bearing half.** A reader looking at a page of verdicts needs to
    know the worst case, not the best: "most recent today" says nothing if one row on the
    same table was last probed in July. Never-checked hosts are counted separately, because
    an unprobed host has not been found to be up -- the same rule as `bans.status` answering
    `unchecked` rather than `live`.
    """
    checked = [w.get("checked_at") for w in websites if w.get("checked_at")]
    never = len(websites) - len(checked)
    if not checked:
        return (f"none of the {len(websites)} hosts here has been probed. No statement is "
                f"made about whether any of them is up.")
    stamps = sorted(str(c) for c in checked)
    span = (f"most recent {_iso(stamps[-1])}" if len(stamps) == 1 or stamps[0] == stamps[-1]
            else f"most recent {_iso(stamps[-1])}, oldest {_iso(stamps[0])}")
    tail = (f"; {never} never probed" if never else "")
    return f"{len(checked)} of {len(websites)} hosts — {span}{tail}"


def _link_check(website):
    """"Live (200)", or "Not checked". The status code joins the verdict rather than taking a
    column of its own: it qualifies that one word and nothing else, and three date columns had
    to come from somewhere."""
    verdict = _status_word(website.get("verdict"))
    status = website.get("http_status")
    return f"{verdict} ({status})" if status else verdict


def _status_word(verdict):
    """One verdict, sentence-cased: `Live`, `Blocked`, `Dead`, `Unknown`, `Not checked`.

    Its own helper rather than `_title`, which only re-cases SCREAMING_SNAKE identifiers and
    leaves `live` alone -- so a status column came out reading "Live", "live (200)", "dead",
    three cases in four rows. These five words are the document's answer to "is it up", and
    they have to look like one answer down the page.
    """
    return _title(str(verdict or "not checked").upper())


def _peers(count):
    try:
        return str(int(count or 0))
    except (TypeError, ValueError):
        return "0"


def _phone_source(source):
    return {
        "whatsapp_link": "WhatsApp link",
        "international": "written with country code",
        "india_cc": "written with 91 prefix",
        "telegram_entity": "Telegram marked it",
        "contextual": "inferred from wording",
    }.get(source, _esc(source) or "unrecorded")


def _risk_band(score):
    return risk.band(score)


def _fmt(value):
    """A value, or an em dash. `0` is a real score and must not print as a dash."""
    return "n/a" if value is None else value


def _score(value):
    try:
        return f"{int(value):03d}/100"
    except (TypeError, ValueError):
        return "---/100"


def _handle(channel):
    return f"@{_esc(channel['username'])}" if channel.get("username") else "-"


def _row_get(row, *keys):
    for key in keys:
        try:
            value = row[key]
        except (KeyError, IndexError, TypeError):
            value = getattr(row, key, None)
        if value not in (None, ""):
            return value
    return ""


def _title(value):
    """A stored key as readable text: `HIGH_MEDIA_RATIO` -> `High media ratio`.

    The classifier stores screaming-snake keys because they are identifiers. Printing them
    that way in a report shouts at the reader and adds nothing — the identifier is not what
    the recipient of a referral needs.
    """
    if value in (None, ""):
        return ""
    text = str(value).replace("_", " ").replace("-", " ").strip()
    return _esc(text[:1].upper() + text[1:].lower() if text.isupper() else text)






