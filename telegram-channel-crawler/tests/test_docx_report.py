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
import zipfile

import pytest
from docx import Document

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
    }
    case.update(over)
    return case


def _html(case=None, **meta_over):
    meta = {"run": "default", "generated_by": "asha", "generated_at": None,
            "format_version": CR.FORMAT_VERSION}
    meta.update(meta_over)
    return CR.build_report_html(case if case is not None else _case(), meta)


def _render(case=None):
    return DocxRenderer().render(_html(case))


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
    assert headings == list(CR.SECTIONS)


def test_an_empty_section_is_present_and_says_so_rather_than_vanishing():
    """A missing section and an empty one mean different things to someone working through a
    stack of these — the rule `channel_report` states and this must not undo."""
    doc = _document(_render(_case(iocs={}, images=[], messages=[])))
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 2"]
    assert headings == list(CR.SECTIONS)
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
    assert SCRIPTS["math_bold"] in doc.paragraphs[0].text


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
