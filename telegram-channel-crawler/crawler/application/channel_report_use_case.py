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
FORMAT_VERSION = "2.3"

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


def generate_channel_report(actor, run, case, *, renderer, generated_by=None, audit=None):
    """The report as bytes, in whatever container `renderer` produces.

    **The format is the renderer's business and the content is this module's.** A PDF and a
    Word document are the same report — same sections, same order, same facts — differing only
    in what a recipient can do with them, so both come from `build_report_html` below and
    neither gets its own idea of what a report contains.

    `require` runs first, before the case is read or a single tag is written: an analyst
    without the capability must be told "not permitted", not handed a partly-built document
    or an error that implies the report would otherwise have worked.
    """
    require(actor, Action.REPORT_GENERATE)

    channel = (case or {}).get("channel") or {}
    meta = {
        "run": run,
        "generated_by": generated_by or getattr(actor, "username", None) or "unknown",
        "generated_at": datetime.now(timezone.utc),
        "format_version": FORMAT_VERSION,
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
                "format_version": FORMAT_VERSION,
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

    blocks = [_masthead(channel, verdict, meta)]
    for index, (name, builder) in enumerate(_BUILDERS, start=1):
        body, records = builder(case)
        blocks.append(_section(index, name, body, records))
    blocks.append(_provenance(meta))

    return _SHELL.format(title=_esc(_display_name(channel)), body="\n".join(blocks))


def document_id(case, meta):
    """A stable identifier for this extract, printed in the footer.

    Derived from the channel, the run and the generation time, so two reports on the same
    channel are distinguishable and one can be referred to without ambiguity.
    """
    channel = (case or {}).get("channel") or {}
    when = (meta or {}).get("generated_at") or datetime.now(timezone.utc)
    if isinstance(when, str):
        stamp = when[:19]
    else:
        stamp = when.strftime("%Y%m%dT%H%M%S")
    seed = f"{channel.get('channel_id')}|{(meta or {}).get('run')}|{stamp}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:6].upper()
    return f"TCR-{channel.get('channel_id') or 'UNKNOWN'}-{stamp[:8]}-{digest}"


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
  <p class="sub">{('@' + _esc(handle)) if handle else ''}
     {'·' if handle else ''} {_esc(channel.get('channel_id'))}</p>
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
    verdict = _title(website.get("verdict") or "not checked")
    status = website.get("http_status")
    return f"{verdict} ({status})" if status else verdict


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






