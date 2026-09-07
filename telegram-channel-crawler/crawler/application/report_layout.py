"""Layout primitives shared by every report this system produces.

Two documents leave the building — the channel report and the search report — and they have to
look like the same system produced them. That is not a style preference: a recipient holding
both should be able to tell they came from one tool and one dataset, and a reader working
through a stack should not have to relearn where the provenance block sits.

**Format lives in the report modules; only the furniture lives here.** `channel_report` decides
what a channel report contains and in what order, `search_report` decides the same for a
search. This module knows how to draw a table, a field list, a section heading and an empty
marker, and nothing about what any of them hold. One module deciding both formats is exactly
what the "one definition" rule in `channel_report` exists to prevent.

Extracted rather than copied. Two sets of these drift, and the drift is invisible — the tables
simply stop matching between documents that are supposed to be comparable.

Pure string building: no I/O, no database, no PDF. `adapters/reporting.py` turns the HTML into
a PDF and `adapters/docx_report.py` into a Word file, so the format stays testable without a
browser and either container can be replaced without touching it.
"""

import html


def section(index, name, body, records):
    """One section. Always emitted, even when empty — a missing section and an empty one mean
    different things to someone working through a stack of these.

    `index` and `records` are accepted and deliberately not printed. Numbering every heading
    and captioning it with a row count is the kind of decoration that makes a page look busy
    without helping anyone: the count is the length of the table directly beneath it.
    """
    return f"<section><h2 data-section=\"{esc(name)}\">{esc(name)}</h2>" \
           f"{body or empty()}</section>"
def table(headers, rows, *, breakable=False, whole=()):
    """`breakable` opts a table into breaking inside words; `whole` exempts columns from it.

    Breaking is off by default. `word-break: break-word` lets the layout engine treat a
    mid-word break as a wrap opportunity when sizing columns, so it shrinks a column to its
    narrowest letter and renders SEVERITY as "SEV / ERIT" — which reads as a broken document.
    Only tables holding space-free tokens (hashes, wallet addresses, URLs, raw message text)
    need it, and there a mid-token split is expected.

    `whole` exists because that setting is per *table* and the damage is per *column*. A
    timestamp beside a 700-character message body came out as "2026-0 / 7-28T0 / 0:55:16 / Z"
    — four lines of shrapnel where the wide neighbour had squeezed the column. Columns listed
    here never break.
    """
    if not rows:
        return empty()
    whole = set(whole)
    head = "".join(
        f"<th{' class=\'nb\'' if i in whole else ''}>{esc(h)}</th>"
        for i, h in enumerate(headers))
    body = "".join(
        "<tr>" + "".join(
            f"<td{' class=\'nb\'' if i in whole else ''}>{esc(c)}</td>"
            for i, c in enumerate(r)) + "</tr>"
        for r in rows)
    cls = " class='brk'" if breakable else ""
    return f"<table{cls}><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
def fields(rows):
    present = [(k, v) for k, v in rows if v not in (None, "")]
    if not present:
        return empty()
    return "<table class='fields'>" + "".join(
        f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in present) + "</table>"
def empty():
    return "<p class='none'>None.</p>"
def note(text):
    return f"<p class='note'>{esc(text)}</p>"
def iso(when):
    """A timestamp a reader can read: `2026-07-28 00:55 UTC`.

    Not `2026-07-28T00:55:16Z`. The `T` and the `Z` are ISO-8601 — `Z` is the zone designator
    for UTC, from "Zulu" — and they are correct, terse and completely opaque to a recipient
    who does not already know the notation. This document goes to people outside the console;
    a field that has to be explained is the wrong field. Spelling out UTC keeps the one thing
    the notation was carrying, which is that the time is not local.

    Seconds are dropped too. Nothing here is reasoned about to the second, and they were
    only ever making the column wider.
    """
    if not when:
        return "n/a"
    if isinstance(when, str):
        text = when[:16].replace("T", " ")
        return esc(f"{text} UTC" if len(text) >= 16 else text)
    try:
        return when.strftime("%Y-%m-%d %H:%M UTC")
    except (AttributeError, ValueError):
        return esc(when)
def esc(value):
    return html.escape(str(value if value is not None else ""))
SHELL = """<!doctype html>
<html><head><meta charset="utf-8"><title>{title}</title>
<style>
  /* Plain and quiet. An earlier version boxed every value in a grid at 8px monospace with
     numbered headings and a banner repeated on each page; it carried the same facts and was
     much harder to read. Rules only where a rule separates something, one weight of type,
     and space instead of borders. */
  @page {{ size: A4; margin: 18mm 16mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: system-ui, "DejaVu Sans", "Noto Sans", Arial, sans-serif;
         color: #1a1a1a; font-size: 10px; line-height: 1.55; margin: 0; }}

  header {{ margin-bottom: 26px; }}
  h1 {{ font-size: 19px; font-weight: 600; margin: 0; line-height: 1.3; }}
  .sub {{ color: #666; margin: 3px 0 0; }}
  .verdict {{ margin: 8px 0 0; font-size: 11px; }}
  .verdict .high {{ color: #b3261e; }}
  .verdict .medium {{ color: #a35a00; }}
  .verdict .low {{ color: #3a7d44; }}
  .flag {{ margin: 10px 0 0; padding: 8px 11px; background: #fcf0ef; color: #7a1c16; }}

  section {{ margin: 0 0 22px; break-inside: auto; }}
  h2 {{ font-size: 11px; font-weight: 600; margin: 0 0 8px; padding-bottom: 4px;
       border-bottom: 1px solid #1a1a1a; break-after: avoid; }}
  h3 {{ font-size: 10px; font-weight: 600; color: #444; margin: 14px 0 4px;
       break-after: avoid; }}

  table {{ border-collapse: collapse; width: 100%; margin: 2px 0 0; }}
  th, td {{ text-align: left; vertical-align: top; padding: 4px 10px 4px 0;
           border-bottom: 1px solid #e6e6e6; word-break: normal;
           overflow-wrap: break-word; }}
  thead th {{ color: #666; font-weight: 500; border-bottom: 1px solid #bbb;
             white-space: nowrap; }}
  thead {{ display: table-header-group; }}
  tr {{ break-inside: avoid; }}
  table.brk td {{ word-break: break-all; }}
  th.nb, td.nb {{ word-break: normal; white-space: nowrap; }}

  /* Field lists carry no rules at all — they are two columns of text, not a table. */
  table.fields td, table.fields th, table.counts td, table.counts th {{ border: none;
      padding: 1px 14px 1px 0; }}
  table.fields th, table.counts th {{ color: #666; font-weight: 400; white-space: nowrap;
      width: 150px; }}
  table.counts {{ width: auto; }}

  .none {{ color: #888; margin: 2px 0 0; }}
  .note {{ color: #666; margin: 6px 0 0; font-size: 9px; }}
  .verbatim {{ margin: 4px 0 0; padding: 8px 11px; background: #f6f6f6;
              white-space: pre-wrap; font-family: inherit; font-size: 9.5px; }}

  .sheet {{ display: flex; flex-wrap: wrap; gap: 7px; margin-top: 6px; }}
  .tile {{ width: 92px; margin: 0; break-inside: avoid; }}
  .tile img {{ width: 92px; height: 92px; object-fit: cover; display: block;
              background: #f0f0f0; }}
  .tile figcaption {{ font-size: 6.5px; line-height: 1.35; color: #777; margin-top: 2px;
                     word-break: break-all; }}
  .tile .idx {{ color: #1a1a1a; }}
  .tile .mark {{ display: block; color: #a35a00; }}
  .tile .ocr {{ display: none; }}   /* the manifest carries it; on a tile it is unreadable */

  footer {{ margin-top: 26px; padding-top: 8px; border-top: 1px solid #e6e6e6;
           color: #888; font-size: 9px; }}
  footer p {{ margin: 0 0 3px; }}
</style></head>
<body>
{body}
</body></html>
"""


__all__ = ["SHELL", "empty", "esc", "fields", "iso", "note", "section", "table"]
