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
from docx.shared import Emu, Inches, Mm, Pt, RGBColor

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

#: **Type, taken from the reference report C-DAC issues.** Every measurement below was read
#: out of `example_report/Telegram-216-…docx` rather than chosen, because a document filed
#: beside that one has to look like it came from the same office.
#:
#: Its `docDefaults` say Arial 11pt and then every single run overrides to Cambria, so Cambria
#: is what the document actually is.
BODY_FONT = "Cambria"
_BODY_PT = Pt(11)                       # sz 22
_LINE_SPACING = 1.15                    # w:line 276

#: Section headings: Cambria bold 14pt in Word's default heading blue. The reference report
#: styles them `Heading1`; ours are one level deeper (the channel name is the h1), so the
#: same look is applied to `Heading 2` and the levels either side step around it.
_HEADING_BLUE = RGBColor(0x36, 0x60, 0x91)
_HEADING_PT = {1: Pt(17), 2: Pt(14), 3: Pt(12)}

#: The cover. All three title lines are the same size in the reference; only the report id
#: below them is smaller. Bold and underlined throughout.
_COVER_TITLE_PT = Pt(17)                # sz 34
_COVER_ID_PT = Pt(13)                   # sz 26

#: The furniture. `Confidential` is *italic* and the body colour -- not bold, not red. The
#: footer's identifier carries no size and no colour at all in the reference: it inherits the
#: 11pt body and prints black. Only its page number is set, at 10pt.
_MARK_PT = Pt(11)
_FOOTER_PAGE_PT = Pt(10)                # sz 20

#: The footer's own width and indent, in twips, measured off the reference's rendered page:
#: its report id starts 45pt past the left margin and its page number ends 7pt short of the
#: right one, so the strip is narrower than the body and inset from it. Its own `w:ind`
#: attributes are a hand-dragged mess (left 153.07, right -607.79) and not worth copying.
FOOTER_WIDTH_DXA = 8180
FOOTER_INDENT_DXA = 900

#: How much of that strip the report id gets. The deliverable's identifier is the reference
#: report's own scheme -- `Telegram-216-2026-10092026-MahadevOnline-11Sep2026`, sixty
#: characters with the `ReportId:` prefix, about 349pt of Cambria at 11pt. At 0.7 and again at
#: 0.85 it wrapped onto a second line on every page; 0.90 gives it 368pt. The remainder still
#: holds a three-digit page number at 10pt.
#:
#: The footer table is `tblLayout: fixed` for the same reason every other grid is -- under
#: auto layout these widths are advisory and the column sizes itself to its content.
FOOTER_ID_SHARE = 0.90

#: Table text. The reference sets no size on cell runs, so they inherit the 11pt body; ours
#: carry far more rows per table than a hand-written report does, and 11pt turns the message
#: sample into forty pages. 8pt is the one deliberate departure from the reference.
_CELL_PT = Pt(8)

#: The deliverable's own tables: a handful of short rows, set at the reference's body size.
#: The annexures keep 8pt -- a 300-row message sample at 10.5 would run to forty pages.
_WIDE_CELL_PT = Pt(10.5)

#: Cells at or under this many characters are centred, as the reference centres its serials,
#: verdicts and timestamps. Longer ones stay ranged left so a paragraph is readable.
_CENTRE_UNDER = 28

#: Word's own hyperlink blue. Links are printed in it and underlined, which is the only
#: signal a reader has that one is clickable.
_LINK_BLUE = "0563C1"

#: What a nested table gets when the cell around it declares no width of its own.
NESTED_TABLE_WIDTH_DXA = 6000

_MUTED = RGBColor(0x66, 0x66, 0x66)
_ALERT = RGBColor(0x7A, 0x1C, 0x16)

#: Page furniture `channel_report` marks with a class, and where each goes in Word. The PDF
#: gets these through CSS (`position: fixed`, `break-after: page`); Word has real objects for
#: them, which is why it is worth reading them out rather than letting them fall into the body.
RUNNING_HEADER = "running-header"
RUNNING_FOOTER = "running-footer"
COVER = "cover"
TOC = "toc"
REGIONS = (RUNNING_HEADER, RUNNING_FOOTER, COVER, TOC)

#: Only these tags can open a region. `channel_report` wraps the furniture in a `div`, except
#: the contents block, which is a `nav`.
_REGION_TAGS = ("div", "nav")

#: Word's own field instruction for a table of contents over heading levels 1-3. Word fills
#: in the page numbers when the document is opened, which is the one thing the PDF cannot do.
TOC_INSTRUCTION = r'TOC \o "1-3" \h \z \u'

#: Risk colours, matching the PDF's verdict line.
_BANDS = {"high": RGBColor(0xB3, 0x26, 0x1E), "medium": RGBColor(0xA3, 0x5A, 0x00),
          "low": RGBColor(0x3A, 0x7D, 0x44)}


class Cell(str):
    """Cell text that is a link. A `str` subclass, so everything that already treats a cell as
    text keeps working and only the writer needs to know the difference."""

    def __new__(cls, text, href):
        value = super().__new__(cls, text)
        value.href = href
        return value


class Nested:
    """A table that lives inside another table's cell, as the reference report nests its
    Website/IP grid inside "Network Endpoint Details"."""

    __slots__ = ("block",)

    def __init__(self, block):
        self.block = block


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
            parsed = read_document(document)
        except Exception as exc:  # noqa: BLE001 - reported, never a traceback on the page
            raise ReportRenderError(f"The report could not be read: {exc}") from exc

        if not parsed.blocks:
            raise ReportRenderError("The report came out empty.")

        try:
            return self._write(parsed.blocks, parsed.regions)
        except ReportRenderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ReportRenderError(f"The Word document could not be built: {exc}") from exc

    # ------------------------------------------------------------------ writing
    def _write(self, blocks, regions=None):
        doc = Document()
        _set_base_style(doc)
        _page_setup(doc)
        _update_fields_on_open(doc)

        regions = regions or {}
        _letterhead(doc, regions.get(RUNNING_HEADER) or [])
        _page_footer(doc, regions.get(RUNNING_FOOTER) or [])
        if regions.get(COVER):
            _cover_page(doc, regions[COVER])
        if regions.get(TOC):
            _contents_page(doc, regions[TOC])

        pending_images = []
        previous = None
        for block in blocks:
            kind = block[0]
            # **Two tables with nothing between them become one table.** Word and LibreOffice
            # both merge adjacent `w:tbl` elements, so three tables in a row render as one and
            # the first one's header repeats over the others' rows -- which is exactly how the
            # contact table came to be captioned "Telegram Channel". An empty paragraph is the
            # separator; there is no attribute that says "these are two tables".
            if kind == "table" and previous == "table":
                spacer = doc.add_paragraph()
                spacer.paragraph_format.space_after = Pt(4)
            previous = kind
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
                _table(doc, block[1], block[2], block[3],
                       wide=block[4] if len(block) > 4 else False)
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
        # The same footprint as every other grid, so the sheet lines up with the tables above
        # and below it — then its rules taken off, because this one is a layout grid holding
        # pictures and a ruled box round each thumbnail reads as data.
        _grid(table)
        _borders(table, "none", "0")
        share = TABLE_WIDTH_DXA // self._columns
        _apply_widths(table, [share] * (self._columns - 1)
                             + [TABLE_WIDTH_DXA - share * (self._columns - 1)])
        for row in table.rows:
            _keep_row_whole(row)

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
    return read_document(document).blocks


def read_document(document):
    """The parsed report: `.blocks` for the body, `.regions` for the page furniture."""
    reader = _Reader()
    reader.feed(document)
    reader.close()
    return reader


class _Reader(HTMLParser):
    """Reads the constructs `channel_report` emits. Deliberately not a general converter."""

    _HEADINGS = {"h1": 1, "h2": 2, "h3": 3}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        #: Blocks that belong to page furniture rather than the body. `channel_report` marks
        #: them with a class on a wrapping element; Word puts each somewhere the body cannot
        #: reach -- a real `section.header`, a real `section.footer`, a real TOC field.
        self.regions = {name: [] for name in REGIONS}
        self._region = None
        self._region_depth = 0
        self._text = []
        self._mode = None            # heading | para
        self._level = 0
        self._style = "plain"
        self._in_style = False       # inside <style>, whose CSS must never become text
        # table state
        #: A *stack*, because the reference report nests one table inside a cell of another
        #: -- "Network Endpoint Details" against a Website/IP grid. Flat state lost the outer
        #: table the moment the inner one closed.
        self._tables = []
        self._row = None
        self._cell = None
        self._cell_href = None       # the link the cell being read is inside, if any
        self._saw_th = False         # whether the row being read is a heading row

    # -- text ----------------------------------------------------------------
    def handle_data(self, data):
        if self._in_style:
            return
        if self._cell is not None:
            self._cell.append(data)
        elif self._mode:
            self._text.append(data)

    def _sink(self):
        """Where blocks go right now: the body, or the furniture region we are inside."""
        return self.blocks if self._region is None else self.regions[self._region]

    # -- open ----------------------------------------------------------------
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())

        if tag in _REGION_TAGS:
            if self._region is not None:
                # Nested div inside a region: count it so the matching close does not end
                # the region early.
                self._region_depth += 1
            else:
                found = next((name for name in REGIONS if name in classes), None)
                if found:
                    self._flush()
                    self._region, self._region_depth = found, 1
            return

        if tag == "style":
            self._in_style = True
        elif tag in self._HEADINGS:
            self._flush()
            self._mode, self._level = "heading", self._HEADINGS[tag]
        elif tag == "p":
            self._flush()
            self._mode = "para"
            self._style = next((c for c in ("sub", "verdict", "flag", "note", "none",
                                            "label", "value", "toc-entry")
                                if c in classes), "plain")
        elif tag == "table":
            self._flush()
            self._tables.append({"headers": [], "rows": [], "row": self._row,
                                 "cell": self._cell,
                                 "kind": "fields" if "fields" in classes else "data",
                                 "wide": "wide" in classes})
            self._row, self._cell = None, None
        elif tag == "tr":
            self._row, self._saw_th = [], False
        elif tag in ("th", "td"):
            self._cell = []
            self._saw_th = self._saw_th or tag == "th"
        elif tag == "a":
            # Kept so the writer can make a real hyperlink. The reference report prints its
            # links blue and clickable, and a reader has to be able to tell.
            if self._cell is not None:
                self._cell_href = attrs.get("href") or self._cell_href
        elif tag == "img":
            self._flush()
            self._image(attrs.get("src") or "")
        elif tag == "figcaption":
            self._flush()
            self._mode, self._style = "para", "caption"
        elif tag == "footer":
            self._flush()
            self._sink().append(("rule",))
        elif tag == "br":
            if self._cell is not None:
                self._cell.append("\n")
            elif self._mode:
                self._text.append("\n")

    # -- close ---------------------------------------------------------------
    def handle_endtag(self, tag):
        if tag in _REGION_TAGS and self._region is not None:
            self._region_depth -= 1
            if self._region_depth <= 0:
                self._flush()
                self._region, self._region_depth = None, 0
            return
        if tag == "style":
            self._in_style = False
        elif tag in self._HEADINGS or tag == "p" or tag == "figcaption":
            self._flush()
        elif tag in ("th", "td"):
            if self._cell is not None and self._row is not None:
                # A cell holding a table holds nothing else worth keeping -- the only other
                # content is the whitespace the markup is indented with.
                nested = next((p for p in self._cell if isinstance(p, Nested)), None)
                if nested is not None:
                    self._row.append(nested)
                else:
                    text = _clean("".join(self._cell))
                    self._row.append(Cell(text, self._cell_href)
                                     if self._cell_href else text)
            self._cell, self._cell_href = None, None
        elif tag == "tr":
            if self._tables and self._row:
                # A `_fields` table has no thead: it is `<tr><th>key</th><td>value</td></tr>`,
                # so its first cell is a label rather than a column heading.
                table = self._tables[-1]
                if table["kind"] == "data" and not table["headers"] \
                        and not table["rows"] and self._saw_th:
                    table["headers"] = self._row
                else:
                    table["rows"].append(self._row)
            self._row = None
        elif tag == "table":
            if self._tables:
                table = self._tables.pop()
                block = ("table", table["headers"], table["rows"], table["kind"],
                         table["wide"])
                self._row, self._cell = table["row"], table["cell"]
                if self._cell is not None:
                    # A nested table: it belongs to the cell of the table around it, not to
                    # the body, so it travels as that cell's value.
                    self._cell.append(Nested(block))
                else:
                    self._sink().append(block)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    # -- helpers -------------------------------------------------------------
    def _image(self, src):
        match = _DATA_URI_RE.match((src or "").strip())
        if not match:
            # A URL rather than a data: URI. The report is self-contained by contract, so
            # this cannot be fetched — and quietly dropping it would leave a gap nobody sees.
            self._sink().append(("para", "note", "[an image could not be included]"))
            return
        try:
            payload = base64.b64decode(match.group("payload"), validate=False)
        except (ValueError, TypeError):
            self._sink().append(("para", "note", "[an image could not be decoded]"))
            return
        self._sink().append(("image", payload, "", match.group("mime")))

    def _flush(self):
        text = _clean("".join(self._text))
        self._text = []
        mode, self._mode = self._mode, None
        if not mode or not text:
            return
        if mode == "heading":
            self._sink().append(("heading", self._level, text))
        elif self._style == "caption":
            self._attach_caption(text)
        else:
            self._sink().append(("para", self._style, text))
        self._style = "plain"

    def _attach_caption(self, text):
        """A `<figcaption>` belongs to the `<figure>`'s image, which is already recorded."""
        sink = self._sink()
        for index in range(len(sink) - 1, -1, -1):
            if sink[index][0] == "image":
                kind, data, _old, mime = sink[index]
                sink[index] = (kind, data, text, mime)
                return
        sink.append(("para", "note", text))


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
    normal.font.name = BODY_FONT
    normal.font.size = _BODY_PT
    _font_everywhere(normal.element.rPr.rFonts, BODY_FONT)
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = _LINE_SPACING

    # Headings inherit Normal's font but carry their own size and colour in Word's built-in
    # styles, so each has to be restated or the document arrives in Calibri blue.
    for level, size in _HEADING_PT.items():
        style = doc.styles[f"Heading {level}"]
        style.font.name = BODY_FONT
        style.font.size = size
        style.font.bold = True
        style.font.color.rgb = _HEADING_BLUE
        style.font.italic = False
        _font_everywhere(style.element.rPr.rFonts, BODY_FONT)


def _font_everywhere(element, name):
    """Name one font for ascii, high-ansi, east-asian and complex scripts at once.

    All four, because this corpus is written in Devanagari, Cyrillic, CJK and mathematical-bold
    alphabets. Word falls back on its own, but only after the run's declared font fails --
    naming a broad font up front is what stops a channel titled `𝐌𝐀𝐇𝐀𝐃𝐄𝐕 𝐁𝐎𝐎𝐊` arriving
    as a row of boxes.
    """
    for attribute in ("w:eastAsia", "w:cs", "w:ascii", "w:hAnsi"):
        element.set(qn(attribute), name)
    return element


def _page_setup(doc):
    """A4, with margins matching the PDF's 16-18mm and room for the running header.

    **The page size is set explicitly.** python-docx defaults to US Letter, so every Word
    report this system produced before 2026-09-18 came out 216x279mm -- close enough to look
    right on screen and wrong on every printer and in every document it was filed beside. The
    PDF has said `@page { size: A4 }` the whole time, so the two containers of one report
    disagreed about the paper.
    """
    for section in doc.sections:
        section.page_width, section.page_height = Mm(210), Mm(297)
        # One inch all round, and half an inch to the header and footer: the reference
        # report's own `pgMar`. **`_LOGO_PLACEMENT` depends on this.** Those offsets are
        # measured from the text column, so a narrower margin slides both marks outward and
        # the left one off the edge of the paper -- which is exactly how it first came out.
        section.left_margin = section.right_margin = Inches(1.0)
        section.top_margin = section.bottom_margin = Inches(1.0)
        section.header_distance = Inches(0.5)
        # 0.64in, not the 0.5in `pgMar` declares: measured against the reference, ours sat
        # 10pt lower on the page. The two documents are read side by side.
        section.footer_distance = Inches(0.64)


def _update_fields_on_open(doc):
    """Ask the reader to evaluate fields when the document opens.

    Without it the table of contents is an *empty* page: a `TOC` field holds no cached result
    until something computes one, and neither Word nor LibreOffice does that on its own. Word
    otherwise prompts, which a recipient will decline, and a PDF converted straight from the
    file has a blank contents page with nothing to say why.
    """
    from docx.oxml import OxmlElement
    settings = doc.settings.element
    element = OxmlElement("w:updateFields")
    element.set(qn("w:val"), "true")
    settings.append(element)


def _heading(doc, level, text):
    """A real Word heading, so the navigation pane and the TOC field both find it.

    The runs are left to inherit the style rather than being coloured here. An earlier version
    stamped every heading run near-black, which silently beat the blue `_set_base_style` puts
    on the style -- the document ended up not matching the reference and nothing in the style
    definition explained why.
    """
    paragraph = doc.add_heading(text, level=min(level, 3))
    for run in paragraph.runs:
        run.font.name = BODY_FONT
        _font_everywhere(run._r.get_or_add_rPr().get_or_add_rFonts(), BODY_FONT)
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
    elif style == "label":
        # A bold run-in label on its own line: how the reference writes its front matter.
        run.bold = True
        paragraph.paragraph_format.space_before = Pt(6)
        paragraph.paragraph_format.space_after = Pt(2)
    elif style == "value":
        paragraph.paragraph_format.left_indent = Inches(0.35)
        paragraph.paragraph_format.space_after = Pt(6)
    elif style == "toc-entry":
        run.bold = True
        paragraph.paragraph_format.left_indent = Inches(0.1)
    run.font.name = BODY_FONT
    _font_everywhere(run._r.get_or_add_rPr().get_or_add_rFonts(), BODY_FONT)
    return paragraph


def _band_colour(text):
    lowered = (text or "").lower()
    if "high" in lowered:
        return _BANDS["high"]
    if "medium" in lowered:
        return _BANDS["medium"]
    return _BANDS["low"]


def _table(doc, headers, rows, kind, *, wide=False):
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
    _grid(table)
    columns = _column_widths(headers, width, kind)

    size = _WIDE_CELL_PT if wide else _CELL_PT
    _apply_widths(table, columns)
    if headers:
        # Sized before it is filled: a nested table reads its container's width to size
        # itself, and a cell that has not been measured yet hands it a default that overflows.
        cells = _sized_row(table, columns)
        for index, value in enumerate(headers[:width]):
            # The reference centres its header row. A blank header means the table is
            # key/value with no column names, and centring an empty cell does nothing.
            _fill(cells[index], value, bold=True, size=size,
                  centre=wide and any(h for h in headers))
        _repeat_header(table.rows[0])

    for row in rows:
        cells = _sized_row(table, columns)
        for index, value in enumerate(row[:width]):
            # A `_fields` table is key/value, and so is a wide table with no header row --
            # "Major Observations" against its paragraph. Either way the first column is a
            # label: bold, and never centred.
            label = index == 0 and (kind == "fields" or not headers)
            _fill(cells[index], value, bold=label, size=size,
                  centre=wide and not label and _short(value))

    _apply_widths(table, columns)
    for row in table.rows:
        _keep_row_whole(row)
    return table


#: `w:tblPr` children, in the order the schema fixes. Word is usually forgiving about it and
#: sometimes is not, and a file it refuses to open is not worth the saved line.
_TBLPR_ORDER = ("w:tblStyle", "w:tblpPr", "w:tblOverlap", "w:bidiVisual",
                "w:tblStyleRowBandSize", "w:tblStyleColBandSize", "w:tblW", "w:jc",
                "w:tblCellSpacing", "w:tblInd", "w:tblBorders", "w:shd", "w:tblLayout",
                "w:tblCellMar", "w:tblLook")


def _set_tblpr(properties, tag, attributes=None, children=()):
    """Put one `w:tblPr` child in place, replacing any that is already there.

    **Replacing, not appending.** python-docx writes its own `w:tblW` when a table is created;
    a second one appended after it is ignored, so the table kept the width python-docx chose
    (zero) while the document looked as though it had been set. Nothing failed and every
    table came out the wrong width.
    """
    for stale in properties.findall(qn(tag)):
        properties.remove(stale)
    element = properties.makeelement(qn(tag), {})
    for name, value in (attributes or {}).items():
        element.set(qn(name), str(value))
    for child_tag, child_attributes in children:
        child = element.makeelement(qn(child_tag), {})
        for name, value in child_attributes.items():
            child.set(qn(name), str(value))
        element.append(child)

    rank = _TBLPR_ORDER.index(tag) if tag in _TBLPR_ORDER else len(_TBLPR_ORDER)
    for existing in properties:
        name = existing.tag.split("}")[-1]
        known = f"w:{name}"
        if (_TBLPR_ORDER.index(known) if known in _TBLPR_ORDER else len(_TBLPR_ORDER)) > rank:
            existing.addprevious(element)
            return element
    properties.append(element)
    return element


def _grid(table):
    """Every table in the document drawn the same way: same width, same rules, same padding.

    **This is what makes the grids look like one document.** Left to `autofit`, Word sizes
    each table to its own content, so eight tables on a page have eight different right edges
    and none of them line up with the text. Fixed layout at the full column width gives every
    table the same footprint, which is the property the reference report is read for -- though
    not one it actually has: its 29 tables carry 29 generated styles, widths from 8250 to
    10365 twips and indents from -720 to +425, the marks of a person dragging edges over
    months. The intent is copied; the drift is not.

    Cell padding is the reference's own 100 twips on all four sides, set once on the table
    rather than on each cell -- 168 cells carry it there, which is the same rendering and four
    elements per cell of XML.
    """
    properties = table._tbl.tblPr
    table.autofit = False
    _bordered(table)
    _set_tblpr(properties, "w:tblW", {"w:w": TABLE_WIDTH_DXA, "w:type": "dxa"})
    _set_tblpr(properties, "w:tblInd", {"w:w": 0, "w:type": "dxa"})
    _set_tblpr(properties, "w:tblLayout", {"w:type": "fixed"})
    _set_tblpr(properties, "w:tblCellMar", children=[
        (f"w:{edge}", {"w:w": CELL_PADDING_DXA, "w:type": "dxa"})
        for edge in ("top", "left", "bottom", "right")])
    return table


def _column_widths(headers, width, kind, *, total=None):
    """Twips per column, summing to exactly `TABLE_WIDTH_DXA`.

    Weighted rather than equal. Equal shares put `Status` and a full URL in the same width, so
    the URL wrapped to four lines while `Live` sat in an inch of blank -- which is what the
    reference avoids by giving its link column roughly twice its status column. A serial
    column takes a fixed sliver instead of a share at all.
    """
    total = TABLE_WIDTH_DXA if total is None else total
    heads = [str(h or "").strip().lower() for h in (headers or [])]
    # A two-column table with no header row is key/value too -- "Network Endpoint Details"
    # against its grid. Split evenly it gave the label half the page and squeezed the grid.
    if width == 2 and (kind == "fields" or not headers):
        label = int(total * 0.32)
        return [label, total - label]

    fixed = {index: SERIAL_WIDTH_DXA for index, head in enumerate(heads[:width])
             if head in SERIAL_HEADS}
    weights = {index: _COLUMN_WEIGHTS.get(
                   next((key for key in _COLUMN_WEIGHTS if key in heads[index]), None), 1.0)
               for index in range(width) if index not in fixed and index < len(heads)}
    for index in range(width):
        weights.setdefault(index, 1.0)
    for index in fixed:
        weights.pop(index, None)

    spare = total - sum(fixed.values())
    # Named apart from `total`: the parameter is the table's width and this is the sum of the
    # weights, and one shadowing the other made every column a single twip wide.
    weight_total = sum(weights.values()) or 1.0
    widths = [fixed.get(index, int(spare * weights.get(index, 1.0) / weight_total))
              for index in range(width)]
    # The rounding remainder goes to the widest flexible column, so the total is exact; a
    # table a few twips short of the others is the misalignment this function exists to remove.
    flexible = [index for index in range(width) if index not in fixed]
    # Lift anything under the floor, and pay for it out of the widest column -- which has the
    # room, being the one holding URLs or message text.
    for index in flexible:
        shortfall = MIN_COLUMN_DXA - widths[index]
        if shortfall <= 0:
            continue
        donor = max((i for i in flexible if i != index), key=lambda i: widths[i], default=None)
        if donor is not None and widths[donor] - shortfall >= MIN_COLUMN_DXA:
            widths[index] += shortfall
            widths[donor] -= shortfall
    if flexible:
        widest = max(flexible, key=lambda index: widths[index])
        widths[widest] += total - sum(widths)
    return widths


def _sized_row(table, widths):
    """Add a row and give its cells their widths before anything is written into them."""
    row = table.add_row()
    for cell, value in zip(row.cells, widths):
        cell.width = Emu(int(value) * 635)
    return row.cells


def _apply_widths(table, widths):
    """Set the width on the grid and on every cell.

    Both, because Word reads `tblGrid` when it lays the table out and `tcW` when a cell
    disagrees; setting only one leaves the other free to win.
    """
    grid = table._tbl.find(qn("w:tblGrid"))
    if grid is not None:
        for column, value in zip(grid.findall(qn("w:gridCol")), widths):
            column.set(qn("w:w"), str(value))
    for row in table.rows:
        for cell, value in zip(row.cells, widths):
            cell.width = Emu(int(value) * 635)     # a twip is 635 EMU
    return table


def _keep_row_whole(row):
    """`cantSplit`: a row does not break across a page. The reference sets it on every row,
    and a half-row at a page foot is the worst thing a grid can do to a reader."""
    properties = row._tr.get_or_add_trPr()
    properties.append(properties.makeelement(qn("w:cantSplit"), {}))
    return row


def _short(value):
    """Whether a cell holds a value rather than a sentence.

    The reference centres its short cells -- serials, verdicts, timestamps -- and leaves the
    long ones ranged left, which is what stops a paragraph of observations arriving centred.
    """
    return len(str(value or "")) <= _CENTRE_UNDER


def _fill(cell, value, *, bold=False, size=None, centre=False):
    if isinstance(value, Nested):
        return _nested_table(cell, value.block)

    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(1)
    if centre:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    href = getattr(value, "href", None)
    if href:
        return _hyperlink(paragraph, str(value), href, size=size or _CELL_PT)

    run = paragraph.add_run("" if value is None else str(value))
    run.bold = bold
    run.font.name = BODY_FONT
    _font_everywhere(run._r.get_or_add_rPr().get_or_add_rFonts(), BODY_FONT)
    run.font.size = size or _CELL_PT


def _hyperlink(paragraph, text, url, *, size=None):
    """A real, clickable hyperlink, blue and underlined.

    python-docx has no API for one, so the relationship is added to the part and the
    `w:hyperlink` element written directly. Blue and underlined because that is the only
    signal a reader has that a link *is* one -- the reference report prints every URL that
    way and a recipient clicks them.
    """
    from docx.oxml import OxmlElement
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    part = paragraph.part
    relationship = part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), relationship)

    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    _font_everywhere(properties.makeelement(qn("w:rFonts"), {}), BODY_FONT)
    fonts = OxmlElement("w:rFonts")
    _font_everywhere(fonts, BODY_FONT)
    properties.append(fonts)
    colour = OxmlElement("w:color")
    colour.set(qn("w:val"), _LINK_BLUE)
    properties.append(colour)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    properties.append(underline)
    if size is not None:
        for tag in ("w:sz", "w:szCs"):
            element = OxmlElement(tag)
            element.set(qn("w:val"), str(int(size.pt * 2)))
            properties.append(element)
    run.append(properties)

    body = OxmlElement("w:t")
    body.text = text
    run.append(body)
    link.append(run)
    paragraph._p.append(link)
    return paragraph


def _cell_room(cell):
    """The usable width inside `cell`, in twips: its own width less the padding on both sides.

    Falls back to `NESTED_TABLE_WIDTH_DXA` when the cell declares no width, which happens if
    `_apply_widths` has not reached it yet.
    """
    try:
        width = int(cell.width.emu / 635)
    except (AttributeError, TypeError, ValueError):
        return NESTED_TABLE_WIDTH_DXA
    room = width - 2 * CELL_PADDING_DXA
    return room if room > 0 else NESTED_TABLE_WIDTH_DXA


def _nested_table(cell, block):
    """A table inside a cell, as the reference nests its Website/IP grid.

    The cell's own empty paragraph is removed first: left in place it prints a blank line
    above the nested table and the outer row grows by a line for nothing.
    """
    _kind, headers, rows, kind, wide = (block + (False,))[:5]
    width = max([len(headers)] + [len(r) for r in rows] + [1])
    inner = cell.add_table(rows=0, cols=width)
    inner.style = "Table Grid"
    _grid(inner)
    # **Sized to the cell it is in, not to the page.** A nested table given the page width
    # overflows its own container and the outer table's right edge disappears off the margin.
    total = _cell_room(cell)
    _apply_widths(inner, _column_widths(headers, width, kind, total=total))
    _set_tblpr(inner._tbl.tblPr, "w:tblW", {"w:w": total, "w:type": "dxa"})
    size = _WIDE_CELL_PT if wide else _CELL_PT
    if headers:
        cells = inner.add_row().cells
        for index, value in enumerate(headers[:width]):
            _fill(cells[index], value, bold=True, size=size, centre=True)
        _repeat_header(inner.rows[0])
    for row in rows:
        cells = inner.add_row().cells
        for index, value in enumerate(row[:width]):
            _fill(cells[index], value, size=size, centre=_short(value))
    for row in inner.rows:
        _keep_row_whole(row)
    # **A cell must end with a paragraph.** OOXML requires it, and stripping every paragraph
    # to get rid of the blank line above the nested table left `<w:tc><w:tbl/></w:tc>` --
    # which LibreOffice recovers from by rendering the row outside its own table. So: drop the
    # empty one *before* the table, and put one back after it.
    for stale in list(cell.paragraphs):
        if not stale.text.strip():
            stale._element.getparent().remove(stale._element)
    closing = cell.add_paragraph()
    closing.paragraph_format.space_after = Pt(0)
    closing.paragraph_format.line_spacing = Pt(2)
    return inner


def _repeat_header(row):
    """Mark a table row as a header that repeats on every page."""
    properties = row._tr.get_or_add_trPr()
    header = properties.makeelement(qn("w:tblHeader"), {})
    properties.append(header)


# --------------------------------------------------------------------- page furniture
#: `(width, height, x, y)` in EMU for each letterhead mark, read out of the reference
#: report's own header. The first is MeitY, pulled an inch into the left margin; the second is
#: C-DAC, out at 6.08in. Both are lifted 0.375in above the paragraph so they straddle the rule.
#: Empty lines above the cover title, as the reference has them, and the exact height of each.
#: Measured rather than chosen: the reference sets `TECHNICAL ASSESSMENT REPORT` at y=333pt on
#: an A4 page, and these two values are what put ours at the same place. `tests/` pins it.
_COVER_LEAD_IN = 7
_COVER_LEAD_LINE = Pt(33.3)

_LOGO_PLACEMENT = (
    (1633538, 496265, -914386, -342883),
    (804863, 567771, 5562600, -342883),
)


def _field(paragraph, instruction):
    """A Word field -- `PAGE`, `TOC` -- as three runs Word recognises and evaluates.

    python-docx has no API for this, so the XML is written directly. A field is not a string:
    `PAGE` has to renumber itself on every page and a TOC has to find the headings, and both
    are the reason the Word file can carry what the PDF cannot.
    """
    begin = paragraph.add_run()._r
    begin.append(_fld_char("begin"))

    text = paragraph.add_run()._r
    instr = text.makeelement(qn("w:instrText"), {qn("xml:space"): "preserve"})
    instr.text = instruction
    text.append(instr)

    end = paragraph.add_run()._r
    end.append(_fld_char("end"))
    return paragraph


def _fld_char(kind):
    from docx.oxml import OxmlElement
    element = OxmlElement("w:fldChar")
    element.set(qn("w:fldCharType"), kind)
    return element


#: Table rules, as the reference report draws them: single, 1pt (`w:sz` is eighths of a
#: point), black. Word's built-in "Table Grid" style draws 0.5pt, which is visibly lighter
#: beside a document set from the reference.
_BORDER_EIGHTHS = "8"

#: Table width in twips. **The reference report's own**, and deliberately wider than the text
#: column it sits in: its four top-level data tables are 9615, 9630, 9600 and 9615 against a
#: 9029-twip column, so the grids run about 0.4in into the right margin. That is the house
#: look, it is consistent to within 30 twips across the document, and every report from that
#: office carries it.
#:
#: Not to be confused with the §4 screenshot frames, which are single-cell tables sized to the
#: picture each holds and run 8250 to 10365 — those vary because the images do.
TABLE_WIDTH_DXA = 9615

#: Cell padding, all four sides. The reference report's own, on all 168 of its cells.
CELL_PADDING_DXA = 100

#: Columns that hold a row number, and what they get instead of an equal share.
#:
#: 700 twips, not 520: the narrower value left 0.22in of text space once the 100-twip padding
#: was taken off each side, and the header `S.No` wrapped to two lines in every table that
#: had one. A serial column is the one column whose width can be reasoned about exactly --
#: four characters of 8pt type -- so it is worth getting right rather than nearly right.
SERIAL_HEADS = {"s.no", "#", "no", "sr", "sr.no"}
SERIAL_WIDTH_DXA = 700

#: Relative column widths by what the heading says the column holds. A link needs room a
#: verdict does not, and the reference report's own tables are proportioned this way.
#: Matched as a substring of the lower-cased heading, so "Telegram Link" and "Link" both hit.
_COLUMN_WEIGHTS = {"link": 2.0, "url": 2.0, "message": 2.2, "text": 2.2,
                   "promoted": 1.6, "channel": 1.6, "domain": 1.6, "number": 1.4,
                   "found via": 1.0, "status": 0.9, "kind": 0.8, "checked": 1.2,
                   "mentions": 0.7}

#: No flexible column narrower than this. A column sized purely by weight can end up too
#: narrow for its own heading -- `Mentions` came out at 1028 twips and wrapped to "Mentio/ns",
#: which reads as a broken table whatever the data underneath it does. 1400 twips is an inch,
#: which holds eight characters of 10.5pt bold Cambria inside the 100-twip padding.
MIN_COLUMN_DXA = 1400


def _bordered(table):
    """Explicit 1pt black rules on every edge, matching the reference report.

    Set on the table rather than left to the style: a style can be redefined by whatever the
    recipient opens the file in, and the rules are how the reference's tables read.
    """
    return _borders(table, "single", _BORDER_EIGHTHS)


def _borders(table, value, size):
    _set_tblpr(table._tbl.tblPr, "w:tblBorders", children=[
        (f"w:{edge}", {"w:val": value, "w:sz": size, "w:space": "0", "w:color": "000000"})
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV")])
    return table


def _letterhead(doc, blocks):
    """The running header, laid out exactly as the reference report lays it out.

    Both marks are **floating anchors**, not inline pictures: the reference positions them at
    fixed offsets from the column, one pulled out into the left margin and one past the right,
    so they sit wider than the text and clear of the `Confidential` line between them. An
    inline image cannot leave the text column, which is why the first version of this had the
    marks crowded in and the word squeezed between them.

    Offsets and sizes are the reference's own, in EMU.
    """
    if not blocks:
        return
    header = doc.sections[0].header
    header.is_linked_to_previous = False
    marks = header.paragraphs[0]
    marks.text = ""

    images = [b for b in blocks if b[0] == "image"]
    words = " ".join(b[2] for b in blocks if b[0] == "para" and b[2])

    # **The marks get a paragraph of their own**, and the word a second one under it, which is
    # how the reference builds its header. Both in one paragraph put `Confidential` 14pt higher
    # than the reference has it, and every page of the document with it.
    for index, (width, height, x, y) in enumerate(_LOGO_PLACEMENT):
        if index >= len(images):
            continue
        try:
            run = marks.add_run()
            run.add_picture(io.BytesIO(images[index][1]), width=Emu(width), height=Emu(height))
            _float(run, x, y)
        except Exception:  # noqa: BLE001 - a missing mark must not cost the document
            continue

    paragraph = header.add_paragraph()
    run = paragraph.add_run(words or "Confidential")
    run.italic = True
    run.font.size = _MARK_PT
    run.font.name = BODY_FONT
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _float(run, x_emu, y_emu):
    """Turn the run's inline picture into a floating one at (x, y) from the column.

    python-docx only writes `wp:inline`. Rather than build the whole drawing by hand -- which
    means owning the image part and its relationship as well -- the picture is added inline so
    python-docx does that half, and the `wp:inline` element is then rewritten as a `wp:anchor`
    carrying the position. The children are re-ordered because the schema fixes their order
    and Word rejects a file that gets it wrong.
    """
    from docx.oxml import OxmlElement
    inline = run._r.find(qn("w:drawing")).find(qn("wp:inline"))
    anchor = OxmlElement("wp:anchor")
    for name, value in (("behindDoc", "0"), ("distT", "0"), ("distB", "0"),
                        ("distL", "114300"), ("distR", "114300"), ("simplePos", "0"),
                        ("locked", "0"), ("layoutInCell", "1"), ("allowOverlap", "1"),
                        ("relativeHeight", "0")):
        anchor.set(name, value)

    simple = OxmlElement("wp:simplePos")
    simple.set("x", "0")
    simple.set("y", "0")
    anchor.append(simple)
    for tag, relative, offset in (("wp:positionH", "column", x_emu),
                                  ("wp:positionV", "paragraph", y_emu)):
        position = OxmlElement(tag)
        position.set("relativeFrom", relative)
        child = OxmlElement("wp:posOffset")
        child.text = str(int(offset))
        position.append(child)
        anchor.append(position)

    # extent and effectExtent first, then the wrap, then the identity and the picture: that is
    # the order the schema requires.
    for tag in ("wp:extent", "wp:effectExtent"):
        found = inline.find(qn(tag))
        if found is not None:
            anchor.append(found)
    anchor.append(OxmlElement("wp:wrapNone"))
    for tag in ("wp:docPr", "wp:cNvGraphicFramePr", "a:graphic"):
        found = inline.find(qn(tag))
        if found is not None:
            anchor.append(found)

    drawing = inline.getparent()
    drawing.remove(inline)
    drawing.append(anchor)
    return anchor


def _page_footer(doc, blocks):
    """The running footer: the report id on the left, the page number on the right.

    **A borderless two-cell table, not a tab stop.** A right-aligned `w:tabs` entry is written
    correctly and then ignored -- measured: the page number rendered immediately after the
    report id instead of at the right margin. A table positions reliably, and the header above
    already uses the same trick for the same reason.

    The page number is a real `PAGE` field, so it is right on every page. This is the half of
    the furniture the PDF has to go without: Chrome's `--print-to-pdf` has no header/footer
    template and CSS page counters live in `@page` margin boxes it does not implement.
    """
    if not blocks:
        return
    footer = doc.sections[0].footer
    footer.is_linked_to_previous = False
    for stale in list(footer.paragraphs):
        stale._element.getparent().remove(stale._element)

    words = " ".join(b[2] for b in blocks if b[0] == "para" and b[2])
    table = footer.add_table(rows=1, cols=2, width=Emu(FOOTER_WIDTH_DXA * 635))
    table.autofit = False
    _borders(table, "none", "0")
    _set_tblpr(table._tbl.tblPr, "w:tblW", {"w:w": FOOTER_WIDTH_DXA, "w:type": "dxa"})
    _set_tblpr(table._tbl.tblPr, "w:tblInd", {"w:w": FOOTER_INDENT_DXA, "w:type": "dxa"})
    # Fixed, or the column widths are advisory: auto layout sizes a column to its content and
    # wrapped the fifty-character identifier onto a second line on every page.
    _set_tblpr(table._tbl.tblPr, "w:tblLayout", {"w:type": "fixed"})
    identifier_share = int(FOOTER_WIDTH_DXA * FOOTER_ID_SHARE)
    _apply_widths(table, [identifier_share, FOOTER_WIDTH_DXA - identifier_share])

    left, right = table.rows[0].cells
    # No size on the identifier: the reference leaves it to inherit the 11pt body, and no
    # colour on either run -- **its footer is black.** Ours was grey, which is the whole of
    # what "the font is not correct" was pointing at.
    left.paragraphs[0].add_run(words)

    number = right.paragraphs[0]
    number.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _field(number, "PAGE")
    for run in number.runs:
        run.font.size = _FOOTER_PAGE_PT
    for cell in (left, right):
        for paragraph in cell.paragraphs:
            paragraph.paragraph_format.space_after = Pt(0)
            for run in paragraph.runs:
                run.font.name = BODY_FONT
                _font_everywhere(run._r.get_or_add_rPr().get_or_add_rFonts(), BODY_FONT)


def _cover_page(doc, blocks):
    """Page one, then a page break.

    The reference sets all three title lines at one size and only the report id smaller, all
    of them Cambria, bold, underlined and centred, over seven empty lines of lead-in. Matched
    here line for line -- a cover that is nearly the reference's is a cover somebody has to
    re-make.
    """
    texts = [b[2] for b in blocks if b[0] == "para" and b[2]]
    for _ in range(_COVER_LEAD_IN):
        spacer = doc.add_paragraph()
        spacer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        # An exact line height, not a multiple of the font size: the lead-in is a measured
        # drop to where the reference puts its title, and tying it to the body font would move
        # the title every time that changed.
        spacer.paragraph_format.line_spacing = _COVER_LEAD_LINE
        spacer.paragraph_format.space_after = Pt(4)

    for index, text in enumerate(texts):
        paragraph = doc.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.line_spacing = 1.5
        paragraph.paragraph_format.space_after = Pt(4)
        run = paragraph.add_run(text)
        run.font.name = BODY_FONT
        run.bold = True
        run.underline = True
        # The last line is the report id, which the reference sets smaller than the title.
        run.font.size = _COVER_ID_PT if index == len(texts) - 1 else _COVER_TITLE_PT
        _font_everywhere(run._r.get_or_add_rPr().get_or_add_rFonts(), BODY_FONT)
    _page_break(doc)


def _contents_page(doc, blocks):
    """A real Word TOC field carrying a pre-computed result, then a page break.

    **The entries are the field's cached result, not a second list.** A `TOC` field holds
    nothing until a reader evaluates it, and headless converters never do -- so a field on its
    own produces a document whose contents page is *blank*, which is how this first came out.
    Writing the section names into the field's result slot means the page is right the moment
    the file is opened, by anything, and Word still replaces it with its own list (page numbers
    included) when fields update.

    The names come from the same `_contents()` block the PDF renders, so there is still one
    list of sections; this is where it is put, not a second copy of it.
    """
    entries = [b[2] for b in blocks if b[0] == "para" and b[2]]
    titles = [b[2] for b in blocks if b[0] == "heading" and b[2]]

    heading = doc.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = heading.add_run(titles[0].upper() if titles else "TABLE OF CONTENTS")
    run.bold = True
    run.font.name = BODY_FONT
    run.font.size = _COVER_TITLE_PT
    heading.paragraph_format.space_after = Pt(24)
    _toc_field(doc, entries)
    _page_break(doc)


def _toc_field(doc, entries):
    """`begin / instruction / separate / <entries> / end`, spread over one paragraph each.

    That is how Word stores a field whose result is more than a single run: everything between
    `separate` and `end` is the cached result, and it is what any reader displays until the
    field is recomputed.
    """
    first = doc.add_paragraph()
    first.add_run()._r.append(_fld_char("begin"))
    holder = first.add_run()._r
    instruction = holder.makeelement(qn("w:instrText"), {qn("xml:space"): "preserve"})
    instruction.text = TOC_INSTRUCTION
    holder.append(instruction)
    first.add_run()._r.append(_fld_char("separate"))

    paragraph = first
    for index, entry in enumerate(entries or ["(no sections)"]):
        if index:
            paragraph = doc.add_paragraph()
        run = paragraph.add_run(entry)
        run.font.name = BODY_FONT
        run.font.size = Pt(11)
        run.bold = True
        paragraph.paragraph_format.left_indent = Inches(0.1)
        paragraph.paragraph_format.space_after = Pt(2)
    paragraph.add_run()._r.append(_fld_char("end"))
    return paragraph


def _page_break(doc):
    from docx.enum.text import WD_BREAK
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _rule(doc):
    """The separator before the provenance block."""
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(10)
    run = paragraph.add_run("—" * 30)
    run.font.size = Pt(7)
    run.font.color.rgb = _MUTED


__all__ = ["COVER", "EXTENSION", "FORMAT", "MIME", "REGIONS", "RUNNING_FOOTER",
           "RUNNING_HEADER", "SHEET_COLUMNS", "TOC", "DocxRenderer", "read_blocks",
           "read_document"]
