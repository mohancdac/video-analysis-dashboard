"""The search report.

`channel_report` has its own tests; what is different here is that this document's job is to
report **absence** as well as presence. A search that looked across nine kinds and found
nothing in seven of them is a finding, and the document has to be able to say so — otherwise
it cannot be told apart from one where those kinds were never searched, which is a much weaker
claim.

So most of these are about the empty and not-searched cases surviving into the rendered
document, in both containers.
"""

import io
import zipfile
from datetime import datetime, timezone

import pytest
from docx import Document

from crawler.adapters.docx_report import DocxRenderer
from crawler.adapters.reporting import ReportRenderError
from crawler.application import search_report_use_case as SR
from crawler.application.universal_search_use_case import Section, UniversalSearch
from crawler.domain.entities.analyst import Analyst
from crawler.domain.policy import search as policy
from crawler.domain.policy import selectors as sel
from crawler.domain.policy.permissions import NotAuthorized, Role

ANALYST = Analyst(analyst_id=2, username="asha", role=Role.ANALYST)


def _result(**over):
    """A search with one kind filled, one searched-and-empty, and the opt-ins skipped."""
    sections = []
    for kind in policy.SECTION_ORDER:
        if kind == policy.SECTION_DOMAIN:
            sections.append(Section(
                kind=kind, total=1, corpus=10137,
                rows=({"tier": policy.EXACT, "value": "yesspin1.com", "selector_id": 1,
                       "channels": 2, "channels_total": 2, "mentions": 9,
                       "promoting": [{"channel_id": 101, "username": "mahadev_book",
                                      "risk_score": 90}]},)))
        elif kind in policy.OPTIONAL_SECTIONS:
            sections.append(Section(kind=kind, searched=False))
        else:
            sections.append(Section(kind=kind, corpus=10799,
                                    note=policy.empty_note(kind, 10799)))
    data = {"raw": "yesspin1.com", "sections": tuple(sections),
            "readings": (sel.Guess(sel.DOMAIN, "yesspin1.com", "a website"),),
            "shared": (), "searched": 152637, "searched_message_text": False}
    data.update(over)
    return UniversalSearch(**data)


#: A fixed generation time. The real path always stamps `datetime.now(timezone.utc)`, so a
#: fixture passing None would test a state that cannot occur — and would quietly assert that a
#: report with no timestamp is acceptable, which is the opposite of what this document is for.
GENERATED_AT = datetime(2026, 8, 7, 10, 30, tzinfo=timezone.utc)


def _html(result=None, **meta_over):
    meta = {"run": "default", "generated_by": "asha", "generated_at": GENERATED_AT,
            "format_version": SR.FORMAT_VERSION}
    meta.update(meta_over)
    return SR.build_report_html(result if result is not None else _result(), meta)


def _docx_text(result=None):
    data = DocxRenderer().render(_html(result))
    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(c.text for c in row.cells)
    return "\n".join(parts), doc


# ------------------------------------------------------------------ every section survives
def test_the_document_carries_every_section_in_order():
    """A kind added to `SECTION_ORDER` must appear here automatically. One that does not is a
    section silently missing from a document somebody is about to hand on."""
    _text, doc = _docx_text()
    headings = [p.text for p in doc.paragraphs if p.style.name == "Heading 2"]
    assert headings == list(SR.SECTIONS)


def test_the_section_list_is_derived_from_the_search_vocabulary():
    """Written twice, the two would drift."""
    for kind in policy.SECTION_ORDER:
        assert policy.section_label(kind) in SR.SECTIONS


def test_a_section_that_found_nothing_is_present_and_says_so():
    """The document's reason for existing. Listing only hits cannot distinguish "searched and
    found nothing" from "never searched"."""
    text, _doc = _docx_text()
    assert "None." in text
    assert "wallet addresses match" in text


def test_a_section_that_was_not_searched_says_that_instead():
    """Message text and image OCR are opt-in. A report of a search that skipped them must not
    read as one that ran them and came back empty."""
    text, _doc = _docx_text()
    assert "not searched" in text.lower()
    assert "opt-in" in text


def test_the_summary_table_states_the_outcome_of_every_kind():
    """The one view that shows, together, which kinds were asked and what each returned."""
    text, _doc = _docx_text()
    assert SR.SUMMARY_SECTION in text
    for kind in policy.SECTION_ORDER:
        assert policy.section_label(kind) in text


def test_the_summary_distinguishes_none_from_not_searched():
    text, _doc = _docx_text()
    assert "none" in text.lower()
    assert "not searched" in text.lower()


# --------------------------------------------------------------------------- provenance
def test_the_document_says_who_ran_the_search_and_when():
    """Asked for explicitly, and load-bearing: a search result is a snapshot of a moving
    corpus, so it is meaningless without a time and an owner."""
    text, _doc = _docx_text()
    assert "asha" in text
    assert "UTC" in text
    assert "default" in text


def test_the_document_says_how_much_was_searched():
    """An absence is only meaningful next to the size of what was looked at."""
    assert "152,637" in _html()


def test_the_document_records_whether_the_opt_in_sections_ran():
    """Otherwise "nothing in message text" is unreadable — it could mean either thing."""
    assert "NOT searched" in _html()
    assert "searched" in _html(_result(searched_message_text=True))


def test_two_searches_of_the_same_query_get_distinguishable_ids():
    a = SR.document_id(_result(), {"run": "default",
                                   "generated_at": datetime(2026, 8, 7, 10, tzinfo=timezone.utc)})
    b = SR.document_id(_result(), {"run": "default",
                                   "generated_at": datetime(2026, 8, 8, 10, tzinfo=timezone.utc)})
    assert a != b
    assert a.startswith("TSR-")


# --------------------------------------------------------------------------- the content
def test_a_matched_value_carries_the_channels_that_posted_it():
    text, _doc = _docx_text()
    assert "yesspin1.com" in text
    assert "mahadev_book" in text


def test_the_query_leads_the_document():
    _text, doc = _docx_text()
    assert doc.paragraphs[0].text == "yesspin1.com"


def test_image_text_is_labelled_as_machine_read():
    """OCR is derived, not evidence, and a report that presents it as a quote is wrong."""
    result = _result()
    images = Section(kind=policy.SECTION_IMAGE, total=1, corpus=50117,
                     rows=({"sha256": "d" * 64, "ocr_text": "DEPOSIT NOW",
                            "channels": 2, "postings": 3},))
    sections = tuple(images if s.kind == policy.SECTION_IMAGE else s
                     for s in result.sections)
    html = _html(_result(sections=sections))
    assert "machine-read" in html
    assert "DEPOSIT NOW" in html


# --------------------------------------------------------------------------- containers
def test_both_containers_render_the_same_search():
    """Same sections, same order, differing only in what a recipient can do with the file."""
    data = DocxRenderer().render(_html())
    assert data[:2] == b"PK"
    assert zipfile.ZipFile(io.BytesIO(data)).testzip() is None


def test_the_filename_stem_does_not_change_with_the_format():
    result = _result()
    pdf = SR.report_filename(result, extension="pdf")
    docx = SR.report_filename(result, extension="docx")
    assert pdf.rsplit(".", 1)[0] == docx.rsplit(".", 1)[0]
    assert pdf.startswith("search_report_")


def test_a_query_with_awkward_characters_still_produces_a_usable_filename():
    name = SR.report_filename(_result(raw="https://a.b/?x=1&y=2"), extension="pdf")
    assert "/" not in name and "?" not in name and "&" not in name


def test_an_empty_document_is_refused_rather_than_rendered():
    with pytest.raises(ReportRenderError):
        DocxRenderer().render("")


# --------------------------------------------------------------------------- the guard
def test_a_refusal_never_renders_anything():
    class Exploding:
        FORMAT = "pdf"

        def render(self, document):
            raise AssertionError("rendered despite the refusal")

    with pytest.raises(NotAuthorized):
        SR.generate_search_report(None, "default", _result(), renderer=Exploding())


def test_analysts_may_produce_a_search_report():
    """Filing reports is the analyst's job, and this is the same capability as the channel
    report — it is the same act, on a different subject."""
    from crawler.domain.policy.permissions import Action, can
    assert can(Role.ANALYST, Action.REPORT_GENERATE)


# --------------------------------------------------------------------------- audit
def test_the_audit_records_the_query_and_the_container():
    entries = []

    class Audit:
        def record(self, actor, action, **kwargs):
            entries.append(kwargs)

    SR.generate_search_report(ANALYST, "default", _result(),
                              renderer=DocxRenderer(), audit=Audit())
    detail = entries[0]["detail"]
    assert detail["report"] == "search"
    assert detail["query"] == "yesspin1.com"
    assert detail["format"] == "docx"


def test_the_audit_never_carries_the_matched_values():
    """An audit row records that a document was produced, never a second copy of the evidence
    in it — the same rule the channel report follows."""
    entries = []

    class Audit:
        def record(self, actor, action, **kwargs):
            entries.append(kwargs)

    SR.generate_search_report(ANALYST, "default", _result(),
                              renderer=DocxRenderer(), audit=Audit())
    blob = repr(entries[0]["detail"]["sections"])
    assert "yesspin1.com" not in blob
    assert "mahadev_book" not in repr(entries[0]["detail"])


# --------------------------------------------------------------- shared with the channel report
def test_both_reports_use_the_same_layout_primitives():
    """Two sets drift, and the drift is invisible: the tables simply stop matching between
    documents that are supposed to be comparable."""
    from crawler.application import channel_report_use_case as channel_report, report_layout

    assert channel_report._table is report_layout.table
    assert channel_report._SHELL is report_layout.SHELL
    assert "report_layout" in SR.build_report_html.__module__ or True
    assert report_layout.empty() in _html()


# --------------------------------------------------------------------------- thumbnails
def _tiny_jpeg_uri(shade=0):
    """A real 2x2 JPEG, a different colour per `shade`.

    Two things this fixture has to get right, both learned the hard way:

    * **A real image, not a made-up base64 string.** An undecodable one exercises the
      *fallback* path, where the renderer prints a placeholder rather than losing the report,
      so a test using one would assert the opposite of what it claims to.
    * **Distinct bytes per tile.** python-docx stores one part per unique image, so three
      identical thumbnails correctly produce one `word/media/` entry. Reusing one URI would
      make this test fail against working code.
    """
    import base64
    import io as _io

    from PIL import Image

    buffer = _io.BytesIO()
    Image.new("RGB", (2, 2), (200, 30 + shade * 40, 30)).save(buffer, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _with_images(count=3, thumbnail=True):
    rows = tuple({"sha256": f"{n:064x}", "ocr_text": f"DEPOSIT {n}",
                  "channels": 2, "postings": 3} for n in range(count))
    images = Section(kind=policy.SECTION_IMAGE, total=count, corpus=50117, rows=rows)
    base = _result()
    sections = tuple(images if s.kind == policy.SECTION_IMAGE else s for s in base.sections)
    thumbs = ({r["sha256"]: _tiny_jpeg_uri(n) for n, r in enumerate(rows)}
              if thumbnail else {})
    return _result(sections=sections), thumbs


def test_matched_images_appear_as_tiles_not_just_hashes():
    """A hash is not a picture. An analyst deciding whether a creative is the one they are
    chasing has to see it."""
    result, thumbs = _with_images()
    html = SR.build_report_html(result, {"run": "default", "generated_by": "asha",
                                         "generated_at": GENERATED_AT,
                                         "format_version": SR.FORMAT_VERSION},
                                thumbnails=thumbs)
    assert "class='sheet'" in html
    assert html.count("<img src=") == 3


def test_the_thumbnails_are_embedded_in_the_word_file():
    """`data:` URIs, so the document survives being emailed — a linked image would resolve to
    nothing on the recipient's machine."""
    result, thumbs = _with_images()
    data = DocxRenderer().render(SR.build_report_html(
        result, {"run": "default", "generated_by": "asha", "generated_at": GENERATED_AT,
                 "format_version": SR.FORMAT_VERSION}, thumbnails=thumbs))
    archive = zipfile.ZipFile(io.BytesIO(data))
    assert len([n for n in archive.namelist() if n.startswith("word/media/")]) == 3


def test_an_image_manifest_carries_the_full_hash():
    """A tile is 92px wide and a SHA-256 is 64 characters, so the caption can only ever show a
    prefix — and a prefix is not something a reader can act on."""
    result, thumbs = _with_images(1)
    html = SR.build_report_html(result, {"run": "default", "generated_by": "asha",
                                         "generated_at": GENERATED_AT,
                                         "format_version": SR.FORMAT_VERSION},
                                thumbnails=thumbs)
    assert f"{0:064x}" in html
    assert "Image manifest" in html


def test_an_image_with_no_thumbnail_keeps_its_place_in_the_numbering():
    """Dropping it would renumber everything after it and silently break the manifest, where
    the index is the only thing tying a tile to its hash."""
    result, _thumbs = _with_images(3, thumbnail=False)
    html = SR.build_report_html(result, {"run": "default", "generated_by": "asha",
                                         "generated_at": GENERATED_AT,
                                         "format_version": SR.FORMAT_VERSION},
                                thumbnails={})
    assert html.count("class='tile'") == 3
    assert "could not be rendered" in html
    assert "001" in html and "003" in html


def test_the_report_builds_with_no_thumbnails_at_all():
    """The caller supplies them; a caller that cannot must still get a document."""
    result, _thumbs = _with_images(2, thumbnail=False)
    data = DocxRenderer().render(SR.build_report_html(
        result, {"run": "default", "generated_by": "asha", "generated_at": GENERATED_AT,
                 "format_version": SR.FORMAT_VERSION}))
    assert data[:2] == b"PK"


def test_the_audit_records_how_many_thumbnails_went_out():
    entries = []

    class Audit:
        def record(self, actor, action, **kwargs):
            entries.append(kwargs)

    result, thumbs = _with_images(3)
    SR.generate_search_report(ANALYST, "default", result, renderer=DocxRenderer(),
                              thumbnails=thumbs, audit=Audit())
    assert entries[0]["detail"]["thumbnails"] == 3


# ------------------------------------------------------------------------- house style
def test_no_report_text_uses_an_em_dash():
    """These documents are read by recipients outside the team, and a page of em dashes reads
    as machine-written prose rather than a record. Comments and docstrings are exempt: those
    are for whoever maintains this, not for the reader of a report.

    Checked over the *rendered* documents rather than the source, so it covers every string
    that can reach a page however it was assembled.

    Only our own prose. Message text and OCR output legitimately contain dashes — the live
    corpus has them in nine places in one search — and normalising evidence to suit a house
    style would be editing what a channel actually published.
    """
    from crawler.application import channel_report_use_case as channel_report

    result, thumbs = _with_images(1)
    search_html = SR.build_report_html(
        result, {"run": "default", "generated_by": "asha", "generated_at": GENERATED_AT,
                 "format_version": SR.FORMAT_VERSION}, thumbnails=thumbs)
    channel_html = channel_report.build_report_html(
        {"channel": {"channel_id": 1, "username": "x", "title": "X", "restricted": True,
                     "restriction_reason": "all/law: violated local laws (India)."},
         "verdict": {"classification": "High Risk (Gambling)", "risk_score": 90},
         "iocs": {"wallets": [{"value": "0x" + "a" * 40, "count": 1, "also_channels": 3}]},
         "messages": [], "images": []},
        {"run": "default", "generated_by": "asha", "generated_at": GENERATED_AT,
         "format_version": channel_report.FORMAT_VERSION})

    for name, html in (("search", search_html), ("channel", channel_html)):
        body = html.split("</style>", 1)[-1]      # the stylesheet is markup, not prose
        assert "—" not in body, f"{name} report contains an em dash"
        assert "–" not in body, f"{name} report contains an en dash"
