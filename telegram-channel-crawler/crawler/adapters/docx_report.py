"""The channel report as a Word document.

Analysts work in Word: they paste sections into referrals, add a covering note, mark up a
message they want to draw attention to. A PDF is a fixed artefact and an HTML case file is not
something anybody edits, so this is the format that actually gets used, and it has to arrive as
a *real* `.docx` — proper heading styles so the navigation pane works, proper tables that can
be sorted and re-styled, images embedded rather than linked.

**It is a renderer, not a second report.** `application/channel_report` owns the format and
says why: reports leave the building, so two produced a month apart have to be comparable
documents. A DOCX writer that walked the case file independently would be a second definition
of that format, and the two would drift — a section added to one and not the other is exactly
the failure that rule exists to prevent.

So this takes the *same* HTML `build_report_html` produces for the PDF and re-renders it. Both
documents therefore carry the same sections, in the same order, with the same content, by
construction rather than by discipline. `channel_report` is not touched by any of it.

**The markup read here is our own, not the web's.** `_Reader` handles exactly the constructs
`channel_report` emits — `_masthead`, `_section`, `_table`, `_fields`, `_note`, `_empty`, the
contact sheet and `_provenance`. It is not a general HTML converter and must not become one;
`tests/test_docx_report.py` pins every primitive so a new one cannot be added upstream without
this failing rather than silently dropping it.
"""

import base64
import io
import re
from html.parser import HTMLParser

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from crawler.adapters.reporting import ReportRenderError

#: Container format. Surfaced so the use case can record which one it produced and the view
#: can name the file — a report handed on is identified by its format as much as its content.
FORMAT = "docx"
EXTENSION = "docx"
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

#: Contact-sheet grid. Four across at 1.45" fits A4's text width with room for the caption,
#: and matches the density of the PDF's sheet closely enough that the two read the same.
SHEET_COLUMNS = 4
TILE_WIDTH = Inches(1.45)

#: A `data:` URI, which is how every image reaches the document — the report is self-contained
#: by necessity because the PDF renderer has no network access. See `application/channel_report`.
_DATA_URI_RE = re.compile(r"^data:(?P<mime>[\w./+-]+);base64,(?P<payload>.+)$", re.S)

#: Body text. Matches the PDF's intent rather than its literal size: 10px in a browser is not
#: 10pt on a page, and a Word document that arrives at 7.5pt reads as broken.
_BODY_PT = Pt(9.5)
_MUTED = RGBColor(0x66, 0x66, 0x66)
_ALERT = RGBColor(0x7A, 0x1C, 0x16)

#: Risk colours, matching the PDF's verdict line.
_BANDS = {"high": RGBColor(0xB3, 0x26, 0x1E), "medium": RGBColor(0xA3, 0x5A, 0x00),
          "low": RGBColor(0x3A, 0x7D, 0x44)}


class DocxRenderer:
    """Renders the report HTML to Word bytes. Same `render(document)` contract as the PDF."""

    #: Read by the use case for the audit row and by the view for the filename, exactly as on
    #: `ChromePdfRenderer`. Declared on the class, not only at module level: the caller has a
    #: renderer instance, not the module, and `getattr(renderer, "FORMAT", "pdf")` would
    #: otherwise fall through to its default and log every Word report as a PDF.
    FORMAT = FORMAT
    EXTENSION = EXTENSION
    MIME = MIME

    def __init__(self, *, sheet_columns=SHEET_COLUMNS):
        self._columns = max(1, int(sheet_columns))

    @property
    def available(self):
        """Always. Unlike the PDF path there is no external binary to find — which is worth
        stating, because it makes DOCX the export that still works on a machine with no
        browser installed."""
        return True

    def render(self, document):
        """DOCX bytes for `document`. Raises `ReportRenderError` with a usable message."""
        if not document:
            raise ReportRenderError("There is nothing to render.")
        try:
            blocks = read_blocks(document)
        except Exception as exc:  # noqa: BLE001 - reported, never a traceback on the page
            raise ReportRenderError(f"The report could not be read: {exc}") from exc

        if not blocks:
            raise ReportRenderError("The report came out empty.")

        try:
            return self._write(blocks)
        except ReportRenderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ReportRenderError(f"The Word document could not be built: {exc}") from exc

    # ------------------------------------------------------------------ writing
    def _write(self, blocks):
        doc = Document()
        _set_base_style(doc)
        _widen_margins(doc)

        pending_images = []
        for block in blocks:
            kind = block[0]
            if kind == "image":
                # Buffered so the contact sheet lays out as a grid rather than one per line.
                pending_images.append(block)
                continue
            if pending_images:
                self._sheet(doc, pending_images)
                pending_images = []

            if kind == "heading":
                _heading(doc, block[1], block[2])
            elif kind == "para":
                _paragraph(doc, block[1], block[2])
            elif kind == "table":
                _table(doc, block[1], block[2], block[3])
            elif kind == "rule":
                _rule(doc)

        if pending_images:
            self._sheet(doc, pending_images)

        buffer = io.BytesIO()
        doc.save(buffer)
        return buffer.getvalue()

    def _sheet(self, doc, images):
        """The contact sheet as a grid, caption under each tile."""
        rows = (len(images) + self._columns - 1) // self._columns
        table = doc.add_table(rows=rows * 2, cols=self._columns)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        table.autofit = False

        for index, (_kind, data, caption, mime) in enumerate(images):
            row, column = divmod(index, self._columns)
            cell = table.cell(row * 2, column)
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
            try:
                cell.paragraphs[0].add_run().add_picture(io.BytesIO(data), width=TILE_WIDTH)
            except Exception:  # noqa: BLE001
                # One unreadable thumbnail must not cost the whole report. The manifest table
                # below the sheet still lists its hash, so nothing is silently lost.
                run = cell.paragraphs[0].add_run("[image could not be embedded]")
                run.font.size = Pt(7)
                run.font.color.rgb = _MUTED

            label = table.cell(row * 2 + 1, column).paragraphs[0]
            label.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = label.add_run(caption)
            run.font.size = Pt(6.5)
            run.font.color.rgb = _MUTED


# ------------------------------------------------------------------------------ the reader
def read_blocks(document):
    """The report HTML as a flat list of blocks.

    Flat rather than nested because the document is flat: a run of headings, paragraphs,
    tables and images in order. Blocks are

        ("heading", level, text)
        ("para", style, text)              style: sub | verdict | flag | note | none | plain
        ("table", headers, rows, kind)     kind: data | fields
        ("image", bytes, caption, mime)
        ("rule",)
    """
    reader = _Reader()
    reader.feed(document)
    reader.close()
    return reader.blocks


class _Reader(HTMLParser):
    """Reads the constructs `channel_report` emits. Deliberately not a general converter."""

    _HEADINGS = {"h1": 1, "h2": 2, "h3": 3}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self._text = []
        self._mode = None            # heading | para
        self._level = 0
        self._style = "plain"
        self._in_style = False       # inside <style>, whose CSS must never become text
        # table state
        self._table = None           # {"headers": [...], "rows": [...], "kind": ...}
        self._row = None
        self._cell = None
        self._saw_th = False         # whether the row being read is a heading row

    # -- text ----------------------------------------------------------------
    def handle_data(self, data):
        if self._in_style:
            return
        if self._cell is not None:
            self._cell.append(data)
        elif self._mode:
            self._text.append(data)

    # -- open ----------------------------------------------------------------
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())

        if tag == "style":
            self._in_style = True
        elif tag in self._HEADINGS:
            self._flush()
            self._mode, self._level = "heading", self._HEADINGS[tag]
        elif tag == "p":
            self._flush()
            self._mode = "para"
            self._style = next((c for c in ("sub", "verdict", "flag", "note", "none")
                                if c in classes), "plain")
        elif tag == "table":
            self._flush()
            self._table = {"headers": [], "rows": [],
                           "kind": "fields" if "fields" in classes else "data"}
        elif tag == "tr":
            self._row, self._saw_th = [], False
        elif tag in ("th", "td"):
            self._cell = []
            self._saw_th = self._saw_th or tag == "th"
        elif tag == "img":
            self._flush()
            self._image(attrs.get("src") or "")
        elif tag == "figcaption":
            self._flush()
            self._mode, self._style = "para", "caption"
        elif tag == "footer":
            self._flush()
            self.blocks.append(("rule",))
        elif tag == "br":
            if self._cell is not None:
                self._cell.append("\n")
            elif self._mode:
                self._text.append("\n")

    # -- close ---------------------------------------------------------------
    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False
        elif tag in self._HEADINGS or tag == "p" or tag == "figcaption":
            self._flush()
        elif tag in ("th", "td"):
            if self._cell is not None and self._row is not None:
                self._row.append(_clean("".join(self._cell)))
            self._cell = None
        elif tag == "tr":
            if self._table is not None and self._row:
                # A `_fields` table has no thead: it is `<tr><th>key</th><td>value</td></tr>`,
                # so its first cell is a label rather than a column heading.
                if self._table["kind"] == "data" and not self._table["headers"] \
                        and not self._table["rows"] and self._saw_th:
                    self._table["headers"] = self._row
                else:
                    self._table["rows"].append(self._row)
            self._row = None
        elif tag == "table":
            if self._table is not None:
                self.blocks.append(("table", self._table["headers"], self._table["rows"],
                                    self._table["kind"]))
            self._table = None

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    # -- helpers -------------------------------------------------------------
    def _image(self, src):
        match = _DATA_URI_RE.match((src or "").strip())
        if not match:
            # A URL rather than a data: URI. The report is self-contained by contract, so
            # this cannot be fetched — and quietly dropping it would leave a gap nobody sees.
            self.blocks.append(("para", "note", "[an image could not be included]"))
            return
        try:
            payload = base64.b64decode(match.group("payload"), validate=False)
        except (ValueError, TypeError):
            self.blocks.append(("para", "note", "[an image could not be decoded]"))
            return
        self.blocks.append(("image", payload, "", match.group("mime")))

    def _flush(self):
        text = _clean("".join(self._text))
        self._text = []
        mode, self._mode = self._mode, None
        if not mode or not text:
            return
        if mode == "heading":
            self.blocks.append(("heading", self._level, text))
        elif self._style == "caption":
            self._attach_caption(text)
        else:
            self.blocks.append(("para", self._style, text))
        self._style = "plain"

    def _attach_caption(self, text):
        """A `<figcaption>` belongs to the `<figure>`'s image, which is already recorded."""
        for index in range(len(self.blocks) - 1, -1, -1):
            if self.blocks[index][0] == "image":
                kind, data, _old, mime = self.blocks[index]
                self.blocks[index] = (kind, data, text, mime)
                return
        self.blocks.append(("para", "note", text))


def _clean(text):
    """Collapse the whitespace the generated markup indents with, keeping explicit breaks."""
    parts = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in (text or "").split("\n")]
    return "\n".join(p for p in parts if p).strip()


# ------------------------------------------------------------------------------ styling
def _set_base_style(doc):
    """One weight of type, the same restraint the PDF settled on.

    The east-asian and complex-script fonts are set explicitly because this corpus is written
    in Devanagari, Cyrillic, CJK and mathematical-bold alphabets. Word falls back on its own,
    but only after the run's declared font fails — naming a broad font up front is what stops
    a channel titled `𝐌𝐀𝐇𝐀𝐃𝐄𝐕 𝐁𝐎𝐎𝐊` arriving as a row of boxes.
    """
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = _BODY_PT
    element = normal.element.rPr.rFonts
    for attribute in ("w:eastAsia", "w:cs", "w:ascii", "w:hAnsi"):
        element.set(qn(attribute), "Calibri")
    normal.paragraph_format.space_after = Pt(4)


def _widen_margins(doc):
    """A4-ish text width, matching the PDF's 16-18mm."""
    for section in doc.sections:
        section.left_margin = section.right_margin = Inches(0.7)
        section.top_margin = section.bottom_margin = Inches(0.7)


def _heading(doc, level, text):
    paragraph = doc.add_heading(text, level=min(level, 3))
    for run in paragraph.runs:
        run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
    return paragraph


def _paragraph(doc, style, text):
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(text)
    if style == "sub":
        run.font.color.rgb = _MUTED
    elif style == "verdict":
        run.bold = True
        run.font.color.rgb = _band_colour(text)
    elif style == "flag":
        run.font.color.rgb = _ALERT
        run.bold = True
    elif style in ("note", "none"):
        run.font.size = Pt(8)
        run.font.color.rgb = _MUTED
        run.italic = style == "note"
    return paragraph


def _band_colour(text):
    lowered = (text or "").lower()
    if "high" in lowered:
        return _BANDS["high"]
    if "medium" in lowered:
        return _BANDS["medium"]
    return _BANDS["low"]


def _table(doc, headers, rows, kind):
    """A real Word table — sortable, re-styleable, and editable, which is the point of DOCX.

    The header row is marked as a *repeating* header so a table running over a page break
    still says what its columns are. A twelve-page message sample whose second page is
    unlabelled columns is the single most common way a long report becomes unreadable.
    """
    if not rows and not headers:
        return None
    width = max([len(headers)] + [len(r) for r in rows]) if (headers or rows) else 0
    if not width:
        return None

    table = doc.add_table(rows=0, cols=width)
    table.style = "Table Grid"
    table.autofit = True

    if headers:
        cells = table.add_row().cells
        for index, value in enumerate(headers[:width]):
            _fill(cells[index], value, bold=True)
        _repeat_header(table.rows[0])

    for row in rows:
        cells = table.add_row().cells
        for index, value in enumerate(row[:width]):
            # A `_fields` table is key/value: its first column is the label.
            _fill(cells[index], value, bold=(kind == "fields" and index == 0))
    return table


def _fill(cell, value, *, bold=False):
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(1)
    run = paragraph.add_run("" if value is None else str(value))
    run.bold = bold
    run.font.size = Pt(8)


def _repeat_header(row):
    """Mark a table row as a header that repeats on every page."""
    properties = row._tr.get_or_add_trPr()
    header = properties.makeelement(qn("w:tblHeader"), {})
    properties.append(header)


def _rule(doc):
    """The separator before the provenance block."""
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(10)
    run = paragraph.add_run("—" * 30)
    run.font.size = Pt(7)
    run.font.color.rgb = _MUTED


__all__ = ["EXTENSION", "FORMAT", "MIME", "SHEET_COLUMNS", "DocxRenderer", "read_blocks"]
