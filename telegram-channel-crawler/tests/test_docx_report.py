"""The channel report as a Word document.

The format itself is `test_channel_report.py`'s business. What is tested here is the thing
that could quietly go wrong once there are two containers for one report:

* **They must not drift.** `channel_report` is explicit that sections are never reordered or
  dropped, because reports leave the building and two produced a month apart have to be
  comparable. The DOCX is rendered from the same HTML the PDF is, and the test below asserts
  the document carries exactly `channel_report.SECTIONS`, in order — so a section added
  upstream cannot silently fail to appear here.
* **The reader must keep up with the writer.** It handles the constructs `channel_report`
  emits and nothing else, deliberately. Every primitive is pinned so a new one added upstream
  fails here rather than being dropped from the document without a word.
* **Nothing may be lost in the scripts this corpus is written in.** Devanagari, Cyrillic, CJK,
  emoji and the mathematical-bold alphabets gambling channels title themselves in — the same
  reason the PDF path uses a browser rather than a PDF library.
"""

import io
import re
import zipfile
from xml.etree import ElementTree as ET

import pytest
from docx import Document
from docx.shared import Inches, Mm, Pt

from crawler.adapters.docx_report import DocxRenderer, read_blocks
from crawler.adapters.reporting import ChromePdfRenderer, ReportRenderError
from crawler.application import channel_report_use_case as CR

#: A one-pixel PNG, as a data URI — the shape every image reaches the report in.
PIXEL = ("data:image/png;base64,"
         "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

SCRIPTS = {
    "devanagari": "व्हाट्सएप संपर्क",
    "cyrillic": "Банки, деньги",
    "cjk": "抖音",
    "emoji": "🎰💰",
    "math_bold": "𝐌𝐀𝐇𝐀𝐃𝐄𝐕 𝐁𝐎𝐎𝐊",
    "word_joiner": "docs.chartfidocs.xyz⁠",
    "idn": "дом.рф",
}


def _case(**over):
    case = {
        "channel": {"channel_id": 4242, "username": "mahadev_book",
                    "title": SCRIPTS["math_bold"], "member_count": 20298},
        "verdict": {"classification": "High Risk (Gambling)", "risk_score": 95},
        "iocs": {"domains": [{"value": SCRIPTS["idn"], "count": 3},
                             {"value": SCRIPTS["word_joiner"], "count": 1}],
                 "wallets": [{"value": "0x" + "a" * 40, "count": 2}]},
        "messages": [{"message_id": n, "date": "2026-08-01", "text": text}
                     for n, text in enumerate(SCRIPTS.values(), 1)],
        "images": [{"sha256": "d" * 64, "thumbnail": PIXEL, "posted_times": 3,
                    "also_channels": 2, "ocr_text": "DEPOSIT NOW"}],
        # Probed hosts, so the deliverable's nested Website/IP grid has something to draw.
        "websites": [{"domain": "allpanel9.global", "mentions": 12, "verdict": "live",
                      "http_status": 200, "mainstream_platform": False,
                      "checked_at": "2026-09-18T04:00:00Z",
                      "ip_addresses": ["3.171.76.67", "3.171.76.9"],
                      "ip_providers": ["Amazon Data Services", "Amazon.com"],
                      "ip_ptr": ["ec2-3-171-76-67.compute-1.amazonaws.com",
                                 "server-q.maa51.r.cloudfront.net"],
                      "cert_sha256": "e" * 64}],
    }
    case.update(over)
    return case


def _html(case=None, **meta_over):
    """**Defaults to the evidence layout.** Most of what this file checks — every script in
    the corpus, the tables, the contact sheet — lives in the twelve collected sections, and
    the 3.0 deliverable does not carry them: it is the analyst's four-section starting point.
    Tests for the deliverable pass `layout=CR.DELIVERABLE`."""
    meta = {"run": "default", "generated_by": "asha", "generated_at": None,
            "layout": CR.EVIDENCE, "format_version": CR.FORMAT_VERSION}
    meta.update(meta_over)
    return CR.build_report_html(case if case is not None else _case(), meta)


def _render(case=None, **meta_over):
    return DocxRenderer().render(_html(case, **meta_over))


def _deliverable(**meta_over):
    """The 3.0 document, with a letterhead. What the page-furniture tests render."""
    return DocxRenderer().render(_html(None, layout=CR.DELIVERABLE, logos=_logos(),
                                       **meta_over))


def _expected_headings(layout=CR.EVIDENCE):
    """The section headings a layout should produce, derived from the module's own tuples —
    so a section added to either list shows up here without anybody editing a test."""
    if layout == CR.EVIDENCE:
        return list(CR.SECTIONS)
    return [f"{index}. {name}"
            for index, name in enumerate(CR.DELIVERABLE_SECTIONS, start=1)]


def _document(data):
    return Document(io.BytesIO(data))


def _all_text(doc):
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)


# ------------------------------------------------------------------ the two must not drift
def test_the_word_report_carries_exactly_the_sections_the_format_declares():
    """The whole reason this is a renderer rather than a second document builder. A section
    added to `_BUILDERS` appears here automatically; one that does not appear is a bug this
    test exists to catch before a recipient finds it missing."""
    doc = _document(_render())
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 2"]
    assert headings == _expected_headings()


def test_an_empty_section_is_present_and_says_so_rather_than_vanishing():
    """A missing section and an empty one mean different things to someone working through a
    stack of these — the rule `channel_report` states and this must not undo."""
    doc = _document(_render(_case(iocs={}, images=[], messages=[])))
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 2"]
    assert headings == _expected_headings()
    assert "None." in _all_text(doc)


def test_both_renderers_declare_a_format_so_the_audit_can_name_it():
    for renderer in (ChromePdfRenderer, DocxRenderer):
        assert renderer.FORMAT and renderer.EXTENSION and renderer.MIME


# ------------------------------------------------------------------------- a real document
def test_the_output_is_a_valid_openable_docx():
    data = _render()
    assert data[:2] == b"PK"
    archive = zipfile.ZipFile(io.BytesIO(data))
    assert archive.testzip() is None
    assert "word/document.xml" in archive.namelist()


def test_headings_use_word_styles_so_the_navigation_pane_works():
    """This is most of what "easy to work with" means: an analyst jumps to Assessment rather
    than scrolling. Text that merely looks like a heading does not do that."""
    doc = _document(_render())
    styles = {p.style.name for p in doc.paragraphs if p.text.strip()}
    assert "Heading 1" in styles
    assert "Heading 2" in styles


def test_tables_are_real_tables_not_preformatted_text():
    """So they can be sorted, re-styled and pasted into a referral."""
    doc = _document(_render())
    assert doc.tables
    assert any(len(t.rows) > 1 for t in doc.tables)


def test_a_long_table_repeats_its_header_row_across_pages():
    """A twelve-page message sample whose second page is unlabelled columns is the commonest
    way a long report becomes unreadable."""
    rows = [{"message_id": n, "date": "2026-08-01", "text": f"line {n}"} for n in range(60)]
    doc = _document(_render(_case(messages=rows)))
    marked = [t for t in doc.tables
              if t.rows and t.rows[0]._tr.find(
                  "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}trPr") is not None]
    assert marked, "no table marked its header row as repeating"


def test_images_are_embedded_rather_than_linked():
    """The report is self-contained by contract — a linked image would resolve to nothing on
    the recipient's machine."""
    data = _render()
    archive = zipfile.ZipFile(io.BytesIO(data))
    assert [n for n in archive.namelist() if n.startswith("word/media/")]


def test_the_image_manifest_survives_so_a_hash_is_still_reverse_searchable():
    """The tile caption can only show a hash prefix. The manifest is what a reader can act on,
    and it is the link between this document and Reverse Lookup."""
    assert "d" * 64 in _all_text(_document(_render()))


# --------------------------------------------------------------------------- the scripts
@pytest.mark.parametrize("name,value", sorted(SCRIPTS.items()))
def test_every_script_in_this_corpus_survives(name, value):
    """A PDF library would draw blank boxes for most of these, which is why the PDF path uses
    a browser. Word does its own fallback — this checks the text actually arrives, so a
    failure is a lost operator name rather than a cosmetic one."""
    assert value in _all_text(_document(_render()))


def test_the_channel_title_survives_into_the_heading():
    doc = _document(_render())
    heading = next(p for p in doc.paragraphs if p.style.name == "Heading 1")
    assert SCRIPTS["math_bold"] in heading.text


# ------------------------------------------------------------------------------ the reader
def test_a_data_table_keeps_its_header_row_separate_from_its_body():
    blocks = read_blocks(CR._table(["A", "B"], [("1", "2"), ("3", "4")]))
    table = next(b for b in blocks if b[0] == "table")
    assert table[1] == ["A", "B"]
    assert table[2] == [["1", "2"], ["3", "4"]]
    assert table[3] == "data"


def test_a_fields_table_is_key_value_and_has_no_header_row():
    """`_fields` emits `<tr><th>key</th><td>value</td></tr>` — its first cell is a label, not
    a column heading, and treating it as one would eat the first row of every identity block."""
    blocks = read_blocks(CR._fields([("Username", "mahadev_book"), ("Members", "20298")]))
    table = next(b for b in blocks if b[0] == "table")
    assert table[1] == []
    assert table[2] == [["Username", "mahadev_book"], ["Members", "20298"]]
    assert table[3] == "fields"


def test_an_empty_marker_is_read_as_a_paragraph():
    blocks = read_blocks(CR._empty())
    assert blocks == [("para", "none", "None.")]


def test_a_note_is_read_as_a_note():
    blocks = read_blocks(CR._note("240px thumbnails."))
    assert blocks == [("para", "note", "240px thumbnails.")]


def test_a_section_heading_is_read_at_level_two():
    blocks = read_blocks(CR._section(1, "Assessment", "", 0))
    assert blocks[0] == ("heading", 2, "Assessment")


def test_the_stylesheet_never_becomes_document_text():
    """`_SHELL` carries a long CSS block. Rendering it as prose would put the report's
    stylesheet in the middle of the evidence."""
    text = _all_text(_document(_render()))
    assert "border-collapse" not in text
    assert "font-family" not in text


def test_an_image_with_a_url_source_is_reported_rather_than_dropped():
    """It cannot be fetched — the document is self-contained — and a silent gap is worse than
    a stated one."""
    blocks = read_blocks("<img src='https://example.com/x.png'>")
    assert blocks == [("para", "note", "[an image could not be included]")]


def test_a_caption_attaches_to_its_image():
    blocks = read_blocks(
        f"<figure class='tile'><img src=\"{PIXEL}\"><figcaption>001 abcdef</figcaption></figure>")
    images = [b for b in blocks if b[0] == "image"]
    assert len(images) == 1
    assert "abcdef" in images[0][2]


def test_undecodable_image_data_does_not_take_the_report_down():
    blocks = read_blocks("<img src='data:image/png;base64,!!!not base64!!!'>")
    assert [b[0] for b in blocks] == ["para"]


# ------------------------------------------------------------------------------ failures
def test_an_empty_document_is_refused_with_a_message_not_a_traceback():
    with pytest.raises(ReportRenderError):
        DocxRenderer().render("")


def test_the_word_renderer_needs_no_external_binary():
    """The point worth stating: on a machine with no browser the PDF export fails and this
    one still works."""
    assert DocxRenderer().available is True


# ------------------------------------------------------------------------------ filenames
def test_the_filename_stem_does_not_change_with_the_format():
    """A PDF and a Word file of the same extract are the same document, and an analyst holding
    both should see that from the names."""
    case = _case()
    pdf = CR.report_filename(case, extension="pdf")
    docx = CR.report_filename(case, extension="docx")
    assert pdf.rsplit(".", 1)[0] == docx.rsplit(".", 1)[0]
    assert pdf.endswith(".pdf") and docx.endswith(".docx")


def test_the_filename_still_defaults_to_pdf():
    """Existing callers pass no extension and must be unaffected."""
    assert CR.report_filename(_case()).endswith(".pdf")


# --------------------------------------------------------------------------------- audit
def test_the_audit_records_which_container_was_produced():
    """A PDF is fixed and a Word file is one the recipient can alter. A year later, "which of
    these did we send" is a question the log should answer."""
    from crawler.domain.entities.analyst import Analyst
    from crawler.domain.policy.permissions import Role

    entries = []

    class Audit:
        def record(self, actor, action, **kwargs):
            entries.append(kwargs)

    actor = Analyst(analyst_id=1, username="asha", role=Role.ANALYST)
    CR.generate_channel_report(actor, "default", _case(),
                               renderer=DocxRenderer(), audit=Audit())
    assert entries[0]["detail"]["format"] == "docx"


def test_the_audit_never_carries_the_report_body():
    """An audit row records that a document was produced, never a second copy of the evidence
    in it."""
    from crawler.domain.entities.analyst import Analyst
    from crawler.domain.policy.permissions import Role

    entries = []

    class Audit:
        def record(self, actor, action, **kwargs):
            entries.append(kwargs)

    actor = Analyst(analyst_id=1, username="asha", role=Role.ANALYST)
    CR.generate_channel_report(actor, "default", _case(),
                               renderer=DocxRenderer(), audit=Audit())
    blob = repr(entries[0])
    assert SCRIPTS["cyrillic"] not in blob
    assert "0x" + "a" * 40 not in blob


# --------------------------------------------------------------- the 3.0 page furniture
def _part(data, pattern):
    """One part of the .docx package as text, or "" — the header and footer are separate
    XML parts and never reachable through `Document.paragraphs`."""
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        name = next((n for n in package.namelist() if re.match(pattern, n)), None)
        return package.read(name).decode("utf-8") if name else ""


def _logos():
    return {"cdac": PIXEL, "meity": PIXEL}


def test_the_letterhead_reaches_a_real_word_header_not_the_body():
    """A running header is a `section.header` in Word, which is what repeats it on every page.
    Left in the body it would print once, at the top of page one, and look correct there."""
    data = _deliverable()
    header = _part(data, r"word/header\d+\.xml")
    assert "Confidential" in header
    assert header.count("<a:blip") == 2, "both marks embed into the header part"
    assert "Confidential" not in "\n".join(
        p.text for p in _document(data).paragraphs), "not also in the body"


def test_the_footer_carries_the_report_id_and_a_real_page_field():
    """The page number the PDF cannot have. A literal string here would say "Page 1" on every
    page, which is worse than no number at all."""
    data = _deliverable()
    footer = _part(data, r"word/footer\d+\.xml")
    # The reference report's scheme: Telegram-<complaint>-<year>-<assigned>-<name>-<issued>.
    assert "ReportId:Telegram-" in footer
    assert "PAGE" in footer and 'w:fldCharType="begin"' in footer


def test_the_cover_and_contents_each_end_in_a_page_break():
    data = _deliverable()
    document = _part(data, r"word/document\.xml")
    assert "TECHNICAL ASSESSMENT REPORT" in document
    assert r'TOC \o' in document, "a real TOC field, so Word fills in the page numbers"
    assert document.count('w:type="page"') == 2, "one after the cover, one after the contents"


def test_a_report_built_without_the_letterhead_says_so_rather_than_looking_deliberate():
    """`letterhead()` returns {} when an asset is missing, because losing the document over a
    logo is the wrong trade. The document has to show that it happened."""
    data = DocxRenderer().render(_html(None, layout=CR.DELIVERABLE, logos={}))
    assert "Letterhead images unavailable." in _all_text(_document(data))


def test_the_evidence_layout_still_renders_whole_so_the_format_can_be_reverted():
    """The flip. `channel_report.LAYOUT` going back to EVIDENCE has to produce the pre-3.0
    document, or "we can revert" is a claim nobody has checked."""
    data = DocxRenderer().render(_html(None))
    document = _document(data)
    headings = [p.text for p in document.paragraphs if p.style.name == "Heading 2"]
    assert headings == list(CR.SECTIONS)
    assert "TECHNICAL ASSESSMENT REPORT" not in _all_text(document)
    assert _part(data, r"word/header\d+\.xml") == "", "no letterhead in the old format"


def test_the_letterhead_offsets_and_the_page_margins_agree():
    """`_LOGO_PLACEMENT` is measured from the *text column*, so the margins decide where the
    marks actually land. At the 0.7in margin this renderer used to set, the left mark hung
    0.3in off the edge of the paper and was clipped — the offsets were right and the page was
    wrong. Both halves are pinned here because neither is correct alone."""
    from docx.shared import Inches
    from crawler.adapters import docx_report as D

    data = _deliverable()
    document = _document(data)
    section = document.sections[0]
    assert section.left_margin == section.right_margin == Inches(1.0)
    # Within a twip: Word stores the page in twips, so 210mm round-trips as 11906 rather
    # than exactly Mm(210) in EMU. A4 to the nearest twip is A4.
    assert abs(section.page_width - Mm(210)) < Mm(0.1)
    assert abs(section.page_height - Mm(297)) < Mm(0.1)

    header = _part(data, r"word/header\d+\.xml")
    for width, height, x, y in D._LOGO_PLACEMENT:
        assert f'cx="{width}" cy="{height}"' in header or f'cy="{height}"' in header
        assert f"<wp:posOffset>{x}</wp:posOffset>" in header
        assert f"<wp:posOffset>{y}</wp:posOffset>" in header
    assert "<wp:anchor" in header, "floating, not inline — an inline image cannot leave the column"


def test_the_document_is_set_in_the_font_the_reference_report_uses():
    """Cambria. The reference's `docDefaults` say Arial and then every run overrides, so the
    document it is filed beside is Cambria throughout — headings included."""
    from crawler.adapters import docx_report as D

    document = _document(_deliverable())
    assert document.styles["Normal"].font.name == D.BODY_FONT
    for level in (1, 2, 3):
        style = document.styles[f"Heading {level}"]
        assert style.font.name == D.BODY_FONT
        assert style.font.bold and style.font.color.rgb == D._HEADING_BLUE


def test_every_grid_in_the_document_has_the_same_footprint():
    """The point of the fixed layout. Left to autofit, Word sizes each table to its content,
    so eight tables on a page have eight right edges and none line up. The reference report's
    data grids agree to within 30 twips, and this holds ours to zero."""
    import collections
    from crawler.adapters import docx_report as D

    data = _deliverable()
    document = _part(data, r"word/document\.xml")
    root = ET.fromstring(document)
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    # Top-level only: a nested table is deliberately sized to the cell around it, not to
    # the page, which is the whole point of `_cell_room`.
    nested = {id(inner) for cell in root.iter(w + "tc")
              for inner in cell if inner.tag == w + "tbl"}
    shapes = collections.Counter()
    for table in root.iter(w + "tbl"):
        if id(table) in nested:
            continue
        properties = table.find(w + "tblPr")
        grid = table.find(w + "tblGrid")
        shapes[(properties.find(w + "tblW").get(w + "w"),
                properties.find(w + "tblLayout").get(w + "type"),
                properties.find(w + "tblInd").get(w + "w"),
                sum(int(c.get(w + "w")) for c in grid.findall(w + "gridCol")))] += 1

    assert len(shapes) == 1, f"tables disagree about their footprint: {dict(shapes)}"
    (width, layout, indent, grid_total), _count = shapes.most_common(1)[0]
    assert (width, layout, indent) == (str(D.TABLE_WIDTH_DXA), "fixed", "0")
    assert grid_total == D.TABLE_WIDTH_DXA, "columns must sum to the table width, exactly"


def test_cell_padding_and_unsplittable_rows_match_the_reference():
    from crawler.adapters import docx_report as D

    data = _deliverable()
    root = ET.fromstring(_part(data, r"word/document\.xml"))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    for table in root.iter(w + "tbl"):
        margins = table.find(w + "tblPr").find(w + "tblCellMar")
        assert margins is not None
        assert {side.get(w + "w") for side in margins} == {str(D.CELL_PADDING_DXA)}

    rows = list(root.iter(w + "tr"))
    assert rows, "the fixture has tables"
    for row in rows:
        properties = row.find(w + "trPr")
        assert properties is not None and properties.find(w + "cantSplit") is not None


def test_a_serial_column_is_wide_enough_for_its_own_heading():
    """`S.No` at 8pt inside 100-twip padding. At 520 twips it wrapped to two lines in every
    table that had one — the kind of defect only a render shows."""
    from crawler.adapters import docx_report as D

    widths = D._column_widths(["S.No", "A", "B"], 3, "data")
    assert widths[0] == D.SERIAL_WIDTH_DXA >= 700
    assert sum(widths) == D.TABLE_WIDTH_DXA


def test_two_tables_in_a_row_do_not_become_one_table():
    """Word and LibreOffice merge adjacent `w:tbl` elements. Section 1 draws three tables in
    succession, and merged they rendered as one — with the first table's header repeating over
    the second's rows, so the contact numbers table came out captioned "Telegram Channel"."""
    document = Document(io.BytesIO(_deliverable()))
    body = document.element.body
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    previous = None
    for child in body:
        tag = child.tag
        assert not (tag == w + "tbl" and previous == w + "tbl"), \
            "two tables with nothing between them will be merged by Word"
        previous = tag
    assert len(document.tables) >= 3, "section 1 draws several tables"


def test_a_headerless_table_does_not_print_its_label_twice():
    """`Major Observations` is a label in the first column, not a column name above it. Passed
    as a header as well, it appeared in both and the table read as a mistake."""
    document = Document(io.BytesIO(_deliverable()))
    for table in document.tables:
        first_column = [row.cells[0].text.strip() for row in table.rows]
        assert first_column.count("Major Observations") <= 1
        assert first_column.count("Web Application Details") == 0


def test_no_column_is_too_narrow_for_its_own_heading():
    from crawler.adapters import docx_report as D

    for headers in (["S.No", "Promoted", "Link", "Kind", "Status", "Checked"],
                    ["S.No", "Contact Number", "Found Via", "Sites In The Same Message",
                     "Mentions"]):
        widths = D._column_widths(headers, len(headers), "data")
        assert sum(widths) == D.TABLE_WIDTH_DXA
        flexible = [w for h, w in zip(headers, widths)
                    if h.strip().lower() not in D.SERIAL_HEADS]
        assert min(flexible) >= D.MIN_COLUMN_DXA


def test_the_cover_lead_in_and_footer_placement_stay_where_they_were_measured():
    """The cover was aligned to the reference by rendering both and comparing coordinates: its
    title sits at y=333pt on A4 and its footer runs from x=117 to a page number ending at 516.
    Those positions come out of these four constants, and nothing else records why they hold
    the values they do — so if one is changed, this is what says the page moved."""
    from crawler.adapters import docx_report as D

    assert (D._COVER_LEAD_IN, D._COVER_LEAD_LINE) == (7, Pt(33.3))
    assert (D.FOOTER_WIDTH_DXA, D.FOOTER_INDENT_DXA) == (8180, 900)

    document = Document(io.BytesIO(_deliverable()))
    section = document.sections[0]
    # Within a twip, as with the page size: Word stores these in twips and they do not round
    # back to an exact EMU inch.
    assert abs(section.header_distance - Inches(0.5)) < Inches(0.01)
    assert abs(section.footer_distance - Inches(0.64)) < Inches(0.01)


def test_the_header_keeps_the_marks_and_the_word_in_separate_paragraphs():
    """Both in one paragraph put `Confidential` 14pt higher than the reference has it, on
    every page of the document."""
    header = _part(_deliverable(), r"word/header\d+\.xml")
    root = ET.fromstring(header)
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = root.findall(w + "p")
    assert len(paragraphs) >= 2, "the marks take a paragraph of their own"
    assert "Confidential" not in "".join(
        t.text or "" for t in paragraphs[0].iter(w + "t")), "first paragraph carries the marks"


def test_the_page_number_is_placed_by_a_table_not_a_tab_stop():
    """A right-aligned `w:tabs` entry is written correctly and then ignored — measured: the
    page number rendered immediately after the report id instead of at the right margin."""
    footer = _part(_deliverable(), r"word/footer\d+\.xml")
    assert "<w:tbl>" in footer and "w:tabs" not in footer
    assert "PAGE" in footer


def test_the_footer_identifier_fits_on_one_line():
    """The reference's identifier scheme is sixty characters with the prefix. Under auto
    layout the column sized itself to its content and wrapped it onto a second line on every
    page — the widths are only advisory without a fixed layout."""
    footer = _part(_deliverable(), r"word/footer\d+\.xml")
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ET.fromstring(footer)
    table = next(root.iter(w + "tbl"))
    assert table.find(w + "tblPr").find(w + "tblLayout").get(w + "type") == "fixed"
    columns = [int(c.get(w + "w")) for c in table.find(w + "tblGrid").findall(w + "gridCol")]
    from crawler.adapters import docx_report as D
    assert sum(columns) == D.FOOTER_WIDTH_DXA
    assert columns[0] >= 7300, "the identifier needs about 368pt at 11pt Cambria"


def test_the_footer_runs_match_the_reference_exactly():
    """Ours carried `color=666666` and an explicit `sz=22`; the reference carries neither —
    its footer is black and inherits the 11pt body, and only its page number is sized. Grey
    was the whole of what read as the wrong font."""
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ET.fromstring(_part(_deliverable(), r"word/footer\d+\.xml"))

    shapes = []
    for run in root.iter(w + "r"):
        text = "".join(t.text or "" for t in run.iter(w + "t"))
        field = [i.text for i in run.iter(w + "instrText")]
        if not text.strip() and not field:
            continue
        properties = run.find(w + "rPr")
        read = (lambda tag: None if properties is None or properties.find(w + tag) is None
                else properties.find(w + tag).get(w + "val"))
        shapes.append(("PAGE" if field else "ID", read("sz"), read("color")))

    assert shapes == [("ID", None, None), ("PAGE", "20", None)]


def test_a_table_inside_a_cell_stays_inside_it():
    """The reference nests a Website/IP grid inside "Network Endpoint Details". Two things had
    to be right: the reader keeps a table *stack* (flat state lost the outer table the moment
    the inner one closed), and a cell must still end with a paragraph — stripping every
    paragraph to remove the blank line left `<w:tc><w:tbl/></w:tc>`, which renders the row
    outside its own table."""
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ET.fromstring(_part(_deliverable(), r"word/document\.xml"))

    pairs = [(cell, inner) for cell in root.iter(w + "tc")
             for inner in cell if inner.tag == w + "tbl"]
    assert pairs, "section 1 nests the endpoint grid"
    for cell, inner in pairs:
        assert list(cell)[-1].tag == w + "p", "a cell must end with a paragraph"
        # And it fits: the inner table is no wider than the cell holding it.
        declared = int(cell.find(w + "tcPr").find(w + "tcW").get(w + "w"))
        inner_width = int(inner.find(w + "tblPr").find(w + "tblW").get(w + "w"))
        assert inner_width <= declared, "nested table overflows its cell"


def test_a_link_in_a_cell_becomes_a_real_clickable_hyperlink():
    """Blue and underlined, because that is the only signal a reader has that a link is one —
    and a real `w:hyperlink` with a relationship, not coloured text that does nothing."""
    data = _deliverable()
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    root = ET.fromstring(_part(data, r"word/document\.xml"))

    links = list(root.iter(w + "hyperlink"))
    assert links, "the endpoint grid links each website"
    for link in links:
        assert link.get(r + "id"), "a hyperlink needs its relationship"
        colour = next(link.iter(w + "color"), None)
        assert colour is not None and colour.get(w + "val") == "0563C1"
        assert next(link.iter(w + "u"), None) is not None, "underlined"

    rels = _part(data, r"word/_rels/document\.xml\.rels")
    assert "TargetMode=\"External\"" in rels
