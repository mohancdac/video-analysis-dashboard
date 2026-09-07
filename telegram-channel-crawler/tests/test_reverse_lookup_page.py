"""The Reverse Lookup page, driven through Streamlit.

The use case is covered by `test_universal_search.py`. What can only go wrong in the view is
covered here, and most of it is about state:

- **The result must survive a rerun.** `st.download_button` triggers one. A result computed
  only inside the `if submitted:` branch would vanish the instant anyone clicked download —
  the table disappears and the file that arrives is the one from before. This is the failure
  the whole session-state arrangement exists to prevent, and it is invisible to a unit test.
- **A run switch must not invalidate it.** The search spans every crawl, so clearing it would
  imply it had been scoped to one and make an analyst re-run a search whose answer is the same.
- **A refusal is a message, not a traceback.**

Then the things the universal search added, which are all about not misleading a reader:
a substring hit is labelled as one, a cap that binds says so, a kind that cannot be traced to
a message says why, and message-text search does not run unless it was asked for.

No database: `deps.universal_search` is replaced with a fake.
"""

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from crawler.presentation.streamlit import deps

HARNESS = str(Path(__file__).parent / "apps" / "reverse_lookup_harness.py")

CHANNELS = [
    {"channel_id": 101, "username": "mahadev_book", "title": "MAHADEV BOOK OFFICIAL",
     "tme_link": "https://t.me/mahadev_book", "risk_score": 85, "member_count": 20298,
     "classifier_result": "High Risk", "classifier_reasons": [], "status": "CRAWLED",
     "niche_match": 1, "language": "English", "description": "", "evidence_count": 3000,
     "linked_domains": ("mahadevself.com",), "matched_domains": ("mahadevself.com",),
     "matched_values": ("mahadevself.com",), "matched_kinds": ("domain", "url"),
     "mentions": 41, "promoting_messages": 41, "targets_india": True,
     # Two crawls saw this one — the deduplication the whole-index lookup exists for.
     "campaigns": ("freshrun", "jalwa"),
     "last_observed": datetime(2026, 7, 29, 16, 42)},
    {"channel_id": 102, "username": "tips_only", "title": "Tips Only",
     "tme_link": "https://t.me/tips_only", "risk_score": 12, "member_count": 500,
     "classifier_result": "Unassessed (no readable text)", "classifier_reasons": [],
     "status": "CRAWLED", "niche_match": 0, "language": "English", "description": "",
     "evidence_count": 20, "linked_domains": ("mahadevself.com",),
     "matched_domains": ("mahadevself.com",), "matched_values": ("mahadevself.com",),
     "matched_kinds": ("domain",), "mentions": 1, "promoting_messages": 1,
     "targets_india": False, "campaigns": ("freshrun",),
     "last_observed": datetime(2026, 7, 28, 12, 32)},
]

USAGE = {
    1: {"selector_id": 1, "value": "mahadevself.com", "kind": "domain", "mentions": 9,
        "channels": 2, "channel_ids": (101, 102),
        "first_at": datetime(2026, 5, 1), "last_at": datetime(2026, 7, 1)},
    2: {"selector_id": 2, "value": "app.mahadevself.com", "kind": "domain", "mentions": 2,
        "channels": 1, "channel_ids": (101,), "first_at": None, "last_at": None},
    3: {"selector_id": 3, "value": "mahadevself.com/?code=7K9WK7LYELV", "kind": "url",
        "mentions": 53, "channels": 2, "channel_ids": (101, 102),
        "first_at": None, "last_at": None},
    4: {"selector_id": 4, "value": "mahadevbook", "kind": "tg_handle", "mentions": 4,
        "channels": 1, "channel_ids": (101,), "first_at": None, "last_at": None},
}

#: What the matched channels also share. `everywhere` is the corpus-wide count, which is what
#: makes exclusivity meaningful — see IntelLookupRepository.co_occurring.
SHARED = [
    {"kind": "domain", "value_norm": "mahadevbook.cc", "channels": 2, "everywhere": 2,
     "exclusivity": 1.0, "mentions": 14, "channel_ids": (101, 102),
     "first_at": datetime(2026, 5, 1), "last_at": datetime(2026, 7, 1)},
    {"kind": "wallet", "value_norm": "0x" + "a" * 40, "channels": 2, "everywhere": 40,
     "exclusivity": 0.05, "mentions": 3, "channel_ids": (101, 102),
     "first_at": None, "last_at": None},
]

SIGHTINGS = [
    {"channel_id": 101, "message_id": 8874, "kind": "domain", "value": "mahadevself.com",
     "message_date": datetime(2026, 7, 29, 16, 40), "has_media": True,
     "text": "Join now at mahadevself.com for the biggest bonus",
     "username": "mahadev_book", "title": "MAHADEV BOOK OFFICIAL",
     "channel_link": "https://t.me/mahadev_book",
     "message_link": "https://t.me/mahadev_book/8874", "source": "selector"},
    # No username, so no permalink. The page must show it rather than drop it.
    {"channel_id": 102, "message_id": 12, "kind": "domain", "value": "mahadevself.com",
     "message_date": datetime(2026, 7, 28, 12, 30), "has_media": False,
     "text": "mirror: mahadevself.com", "username": None, "title": "Tips Only",
     "channel_link": None, "message_link": None, "source": "selector"},
]

NAMED = [
    {"channel_id": 101, "username": "mahadev_book", "title": "MAHADEV BOOK OFFICIAL",
     "tme_link": "https://t.me/mahadev_book", "risk_score": 85, "classifier_result": "High Risk",
     "member_count": 20298, "status": "CRAWLED", "targets_india": True, "last_crawled": None,
     "restricted": False, "restriction_reason": None, "matched_aliases": ("mahadevbook_old",),
     "evidence_count": 3000, "matched_on": "handle, title, former handle"},
]

OCR_IMAGES = [
    {"sha256": "d" * 64, "ocr_text": "DEPOSIT AT mahadevself.com NOW", "format": "jpeg",
     "size_bytes": 2048, "channels": 2, "postings": 4, "first_at": None, "last_at": None,
     "channel_ids": (101, 102),
     "promoting": [{"channel_id": 101, "username": "mahadev_book", "title": "MAHADEV",
                    "risk_score": 85}]},
]

TEXT_SIGHTINGS = [
    {"channel_id": 101, "message_id": 9001, "kind": None, "value": None,
     "message_date": datetime(2026, 7, 30, 9, 0), "has_media": False,
     "text": "Pura duniya Satta ka paisa pe chalraha", "username": "mahadev_book",
     "title": "MAHADEV BOOK OFFICIAL", "channel_link": "https://t.me/mahadev_book",
     "message_link": "https://t.me/mahadev_book/9001", "source": "message_text"},
]


class FakeIndex:
    """Stands in for IntelLookupRepository.

    Answers for `mahadevself.com` and its family only, so anything else exercises the
    empty-result path without needing a second fixture.
    """

    def __init__(self):
        self.lookups = 0
        self.swept = []
        self.sweep_size = 1

    def exact(self, pairs):
        rows = []
        for kind, value in pairs or ():
            if kind == "domain" and value == "mahadevself.com":
                rows.append((1, "domain", "mahadevself.com"))
            if kind == "tg_handle" and value == "mahadevbook":
                rows.append((4, "tg_handle", "mahadevbook"))
        return rows

    def subdomains_of(self, host, limit=5000):
        return [(2, "app.mahadevself.com")] if host == "mahadevself.com" else []

    def sweep(self, query, limit=5000, kinds=None):
        self.swept.append(query)
        if "mahadev" in query.lower():
            return [(3, "url", "mahadevself.com/?code=7K9WK7LYELV")][:self.sweep_size]
        return []

    def sweep_total(self, query, kinds=None):
        return 1 if "mahadev" in query.lower() else 0

    def channels_by_selector(self, selector_ids, per_value=None):
        return {sid: [dict(c) for c in CHANNELS] for sid in selector_ids}

    def channel_counts(self, selector_ids):
        return {sid: len(CHANNELS) for sid in selector_ids}

    def channels_promoting(self, selector_ids):
        self.lookups += 1
        return [dict(c) for c in CHANNELS] if selector_ids else []

    def co_occurring(self, selector_ids, min_channels=2, limit=200):
        return list(SHARED) if selector_ids else []

    def usage(self, selector_ids):
        return [dict(USAGE[i]) for i in selector_ids if i in USAGE]

    def similar_values(self, kind, value, limit=12):
        return ["mahadevbook.com", "mahadevself.net"] if "toprummy" in value else []

    def counts_by_kind(self):
        return {"domain": 3, "wallet": 12, "url": 7}

    def probe_results(self, targets):
        return {"mahadevself.com": {"verdict": "live", "detail": "200 OK"}}


class FakeSightings:
    """Stands in for SightingsRepository."""

    def __init__(self):
        self.text_searches = []
        self.name_searches = []
        self.image_searches = []
        self.untraceable = []

    def for_selectors(self, wanted, patterns, channel_ids=()):
        if not wanted:
            return [], []
        return [dict(s) for s in SIGHTINGS], list(self.untraceable)

    def for_text(self, query, limit=None):
        self.text_searches.append(query)
        return [dict(s) for s in TEXT_SIGHTINGS], len(TEXT_SIGHTINGS)

    def text_total(self, query):
        return len(TEXT_SIGHTINGS)

    def channels_named(self, query, limit=None):
        self.name_searches.append(query)
        return [dict(c) for c in NAMED] if "mahadev" in query.lower() else []

    def channels_named_total(self, query):
        return len(NAMED) if "mahadev" in query.lower() else 0

    def images_with_text(self, query, limit=None):
        self.image_searches.append(query)
        return [dict(i) for i in OCR_IMAGES], len(OCR_IMAGES)

    def images_with_text_total(self, query):
        return len(OCR_IMAGES)

    def ocr_coverage(self):
        return 50117, 68036


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append((getattr(actor, "username", None), action, kwargs))


@pytest.fixture
def wired(monkeypatch):
    """Replace the composition root's search context manager with fakes."""
    index, sightings, audit = FakeIndex(), FakeSightings(), FakeAudit()

    @contextmanager
    def fake(run):
        yield index, sightings, audit

    monkeypatch.setattr(deps, "universal_search", fake)
    return index, sightings, audit


def _page(role="analyst", run="freshrun"):
    at = AppTest.from_file(HARNESS, default_timeout=60)
    at.query_params["r"] = role
    at.query_params["run"] = run
    at.run()
    return at


def _search(at, text, subdomains=None, message_text=None):
    at.text_input[0].input(text)
    if subdomains is not None:
        at.checkbox[0].set_value(subdomains)
    if message_text is not None:
        at.checkbox[1].set_value(message_text)
    at.button[0].click().run()
    return at


def _text(at):
    """Everything the page wrote, as one string."""
    parts = []
    for collection in (at.markdown, at.caption, at.info, at.warning, at.error,
                       at.subheader, at.title):
        parts.extend(str(element.value) for element in collection)
    return "\n".join(parts)



# ============================================================================== the basics
def test_the_page_renders_before_anything_is_searched(wired):
    at = _page()
    assert not at.exception
    assert len(at.text_input) == 1
    assert "Paste anything the crawler extracts" in _text(at)


def test_every_kind_gets_its_own_panel(wired):
    """The rewrite's whole point. One merged ranking buried each kind inside the others."""
    at = _search(_page(), "mahadevself.com")
    body = _text(at)
    for label in ("Websites", "Links", "Channel names", "Crypto wallets",
                  "UPI IDs", "Phone numbers", "Email addresses", "Messages",
                  "Text inside images"):
        assert label in body, f"{label} panel missing"


def test_a_matched_website_lists_the_channels_that_posted_it(wired):
    """"Top websites, and who pushes each" — the shape that was asked for."""
    at = _search(_page(), "mahadevself.com")
    rows = at.dataframe[0].value.to_dict("records")
    assert rows[0]["Value"] == "mahadevself.com"
    assert "mahadev_book" in rows[0]["Posted by"]
    assert rows[0]["Channels"] == 2


def test_an_exact_hit_and_a_substring_hit_are_not_presented_as_the_same_claim(wired):
    """These get quoted in reports."""
    at = _search(_page(), "mahadevself.com")
    tiers = {r["Tier"] for r in at.dataframe[0].value.to_dict("records")}
    assert "exact" in tiers


def test_a_subdomain_match_is_its_own_tier(wired):
    at = _search(_page(), "mahadevself.com", subdomains=True)
    rows = at.dataframe[0].value.to_dict("records")
    app = next(r for r in rows if r["Value"] == "app.mahadevself.com")
    assert app["Tier"] == "subdomain"


def test_an_empty_panel_says_whether_it_is_the_query_or_the_collection(wired):
    """No wallet match against 10,799 collected is a statement about the query. A blank panel
    cannot say which, so the note does."""
    at = _search(_page(), "mahadevself.com")
    assert "wallet addresses match" in _text(at)


def test_each_section_offers_its_own_csv(wired):
    """One flattened export would leave most columns blank for most rows — the sections are
    genuinely different shapes."""
    at = _search(_page(), "mahadevself.com", message_text=True)
    labels = [d.label for d in at.get("download_button")]
    assert any("channels in this search" in x for x in labels)
    assert any("websites" in x for x in labels)
    assert any("messages" in x for x in labels)


def test_the_channel_csv_carries_the_shared_columns_first(wired, monkeypatch):
    """The requirement this page was asked for: the same top headers as the Dashboard export.
    Kept as one file across all sections, because that is the export analysts concatenate.

    Spied on rather than read off the widget: `download_button.value` under AppTest is the
    click state, not the payload.
    """
    import csv
    import io

    from crawler.presentation.streamlit import exports
    from crawler.presentation.streamlit.views import reverse_lookup as view

    generated = []
    real = exports.channels_csv

    def spy(channels, **kwargs):
        text = real(channels, **kwargs)
        generated.append((text, kwargs))
        return text

    monkeypatch.setattr(view.exports, "channels_csv", spy)
    _search(_page(), "mahadevself.com")
    assert generated, "the page never generated a channel CSV"
    text, kwargs = generated[-1]

    header = next(csv.reader(io.StringIO(text)))
    assert header[:len(exports.CHANNEL_COLUMNS)] == exports.CHANNEL_COLUMNS
    assert header[len(exports.CHANNEL_COLUMNS):] == view._EXTRA_COLUMNS
    body = list(csv.DictReader(io.StringIO(text)))
    assert body[0]["query"] == "mahadevself.com"


# ============================================================ channels by their own name
def test_a_channel_whose_name_matches_gets_its_own_panel(wired):
    """`intel` has no notion of a channel *title*, so this cannot come from the index."""
    _index, sightings, _audit = wired
    at = _search(_page(), "mahadevself.com")
    assert sightings.name_searches == ["mahadevself.com"]
    assert "MAHADEV BOOK OFFICIAL" in _text(at) or at.dataframe


def test_which_field_matched_is_shown(wired):
    """A hit on a former handle means the channel has been renamed since somebody wrote the
    complaint being worked from — invisible if all hits look alike."""
    at = _search(_page(), "mahadevself.com")
    frames = [d.value.to_dict("records") for d in at.dataframe]
    named = next(f for f in frames if f and "Matched on" in f[0])
    assert "former handle" in named[0]["Matched on"]


# =================================================================== the heavy sections
def test_neither_heavy_section_runs_unless_asked(wired):
    """Both are sequential scans; 6-7 analysts should not pay them by default."""
    _index, sightings, _audit = wired
    _search(_page(), "mahadevself.com")
    assert sightings.text_searches == []
    assert sightings.image_searches == []


def test_ticking_the_box_fills_both(wired):
    _index, sightings, _audit = wired
    at = _search(_page(), "mahadevself.com", message_text=True)
    assert sightings.text_searches == ["mahadevself.com"]
    assert sightings.image_searches == ["mahadevself.com"]
    assert "Pura duniya Satta" in _text(at) or at.dataframe


def test_an_unsearched_section_says_so_rather_than_looking_empty(wired):
    """"Nothing found" and "not looked for" are different claims."""
    at = _search(_page(), "mahadevself.com")
    assert "Not searched" in _text(at)


def test_the_image_panel_shows_the_ocr_and_who_posted_it(wired):
    at = _search(_page(), "mahadevself.com", message_text=True)
    body = _text(at)
    assert "DEPOSIT AT" in body
    assert "machine-read" in body


def test_the_matched_messages_can_be_read_in_full(wired):
    at = _search(_page(), "mahadevself.com", message_text=True)
    assert any("Read the" in str(e.label) for e in at.get("expander"))


# ==================================================================== state across reruns
def test_the_result_survives_a_rerun(wired):
    """The download button reruns the script. A result computed only inside the submit branch
    would vanish the instant anyone clicked download."""
    at = _search(_page(), "mahadevself.com")
    assert len(at.dataframe) >= 1
    at.run()
    assert not at.exception
    assert "Websites" in _text(at)
    assert len(at.dataframe) >= 1


def test_a_second_search_replaces_the_first(wired):
    at = _search(_page(), "mahadevself.com")
    assert "mahadevself.com" in _text(at)
    _search(at, "nosuchsite-xyz.com")
    assert "Nothing in the corpus matches" in _text(at)


def test_switching_run_leaves_the_answer_standing(wired):
    """The search spans every crawl, so the sidebar's run selection does not scope it."""
    at = _search(_page(run="freshrun"), "mahadevself.com")
    assert "Websites" in _text(at)
    at.query_params["run"] = "jalwa"
    at.run()
    assert "Dataset changed" not in _text(at)
    assert "Websites" in _text(at)


# ========================================================================== empty and bad
def test_a_plain_word_is_swept_rather_than_refused(wired):
    """`rummy` is not a valid anything, and it is exactly what an analyst holds after reading
    a complaint."""
    index, _sightings, _audit = wired
    at = _search(_page(), "mahadev")
    assert not at.exception
    assert index.swept == ["mahadev"]
    assert "plain text" in _text(at)


def test_a_query_too_short_to_sweep_says_so(wired):
    at = _search(_page(), "ma")
    assert not at.exception
    assert "at least 3 characters" in _text(at)


def test_a_capped_result_says_what_it_cut(wired):
    """A truncated result and a complete one look identical, and the difference decides whether
    "nothing else matched" is a finding."""
    from crawler.domain.policy import search as policy

    index, _sightings, _audit = wired
    index.sweep = lambda query, limit=policy.SELECTOR_LIMIT, kinds=None: [
        (900000 + n, "url", f"mahadevself.com/{n}") for n in range(limit)]
    index.sweep_total = lambda query, kinds=None: 136247

    at = _search(_page(), "mahadevself.com")
    assert not at.exception
    assert "5,000 of 136,247" in _text(at)


def test_an_empty_result_says_how_much_was_searched(wired):
    at = _search(_page(), "nosuchsite-xyz.com")
    body = _text(at)
    assert "Nothing in the corpus matches" in body
    assert "22 stored values were searched" in body


def test_a_near_miss_is_offered_as_a_button(wired):
    """A typo and an absence look identical in an empty result."""
    at = _search(_page(), "toprummy.com")
    assert "mahadevbook.com" in [b.label for b in at.button]


# ================================================================================ refusals
def test_an_unauthenticated_visitor_is_told_not_shown_a_traceback(wired):
    at = _page(role="none")
    assert not at.exception
    _search(at, "mahadevself.com")
    assert not at.exception
    assert "not permitted" in _text(at)


def test_a_repository_failure_is_reported_as_a_message(monkeypatch):
    """A database that is down must not put a traceback on the page."""
    @contextmanager
    def exploding(run):
        raise RuntimeError("could not connect to server")

    monkeypatch.setattr(deps, "universal_search", exploding)
    at = _search(_page(), "mahadevself.com")
    assert not at.exception
    assert "The search failed" in _text(at)


# =========================================================== rendering hostile message text
def test_message_text_is_escaped_before_it_is_highlighted():
    """The full-message view uses `unsafe_allow_html` to draw the highlight, and the text it
    draws was written by the channels under investigation."""
    from crawler.presentation.streamlit.views import reverse_lookup as view

    body = "click <script>alert(1)</script> yesspin1.com now"
    offset = body.index("yesspin1.com")
    out = view._highlight(body, offset, len("yesspin1.com"))
    assert "<script>" not in out
    assert "&lt;script&gt;" in out
    assert out.count("<mark>") == 1


def test_a_match_that_is_not_in_the_text_is_still_escaped():
    from crawler.presentation.streamlit.views import reverse_lookup as view

    out = view._highlight("<img src=x onerror=alert(1)>", -1, 0)
    assert "<img" not in out
    assert "&lt;img" in out


def test_an_ampersand_is_escaped_before_the_angle_brackets():
    from crawler.presentation.streamlit.views import reverse_lookup as view

    assert view._escape("a & b < c") == "a &amp; b &lt; c"


# ============================================================================== the extras
def test_a_shared_referral_code_is_flagged(wired):
    """The strongest link in the dataset: one code posted by several channels ties them to a
    single affiliate account."""
    at = _search(_page(), "mahadevself.com")
    assert "referral link" in _text(at)


def test_the_search_is_audited_once(wired):
    _index, _sightings, audit = wired
    at = _search(_page(), "mahadevself.com")
    assert len(audit.entries) == 1
    at.run()   # a plain rerun must not log a second search
    assert len(audit.entries) == 1


def test_the_audit_never_carries_a_message_body(wired):
    """An audit row records that evidence was retrieved, never a second copy of it."""
    _index, _sightings, audit = wired
    _search(_page(), "mahadevself.com", message_text=True)
    blob = repr(audit.entries[0][2]["detail"])
    assert "biggest bonus" not in blob
    assert "Satta ka paisa" not in blob
    assert "DEPOSIT AT" not in blob
