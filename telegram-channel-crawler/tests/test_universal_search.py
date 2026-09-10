"""One search across every selector kind, down to the message.

`test_reverse_lookup.py` covers the older single-kind lookup, which still exists. What is new
here, and what these tests are about:

* **Every reading is resolved, not just the best one.** A paste that is plausibly a handle and
  a URL and a domain used to become one lookup and two buttons.
* **Tiers are not merged.** An exact hit and a substring hit are different claims about
  evidence, and one of them ends up quoted in a report.
* **Nothing is capped silently**, because a truncated result and a complete one look identical.
* **Message text is opt-in**, and must not be read when it was not asked for.
* **The audit records that evidence was retrieved, never a copy of it.**

No database: the index and the sightings store are fakes.
"""

from datetime import datetime

import pytest

from crawler.application import universal_search_use_case as U
from crawler.application.lookup_selector_use_case import SelectorQueryError
from crawler.domain.entities.analyst import Analyst
from crawler.domain.policy import search as policy
from crawler.domain.policy.permissions import NotAuthorized, Role

ANALYST = Analyst(analyst_id=2, username="asha", role=Role.ANALYST)

SELECTORS = {
    1: ("domain", "yesspin1.com"),
    2: ("domain", "app.yesspin1.com"),
    3: ("url", "yesspin1.com/register?ref=AbC"),
    4: ("tg_handle", "yesspin"),
    5: ("wallet", "0x" + "a" * 40),
}


class FakeIndex:
    def __init__(self):
        self.calls = []
        self.sweep_rows = []
        self.sweep_count = 0

    def exact(self, pairs):
        self.calls.append(("exact", tuple(pairs)))
        out = []
        for kind, value in pairs:
            for sid, (k, v) in SELECTORS.items():
                if k == kind and v == value:
                    out.append((sid, k, v))
        return out

    def subdomains_of(self, host, limit=5000):
        self.calls.append(("subdomains", host))
        return [(2, "app.yesspin1.com")] if host == "yesspin1.com" else []

    def sweep(self, query, limit=5000, kinds=None):
        self.calls.append(("sweep", query, kinds))
        return list(self.sweep_rows)

    def sweep_total(self, query, kinds=None):
        return self.sweep_count or len(self.sweep_rows)

    def channels_by_selector(self, selector_ids, per_value=None):
        self.calls.append(("channels_by_selector", tuple(sorted(selector_ids))))
        return {sid: [{"channel_id": 101, "username": "yes", "title": "Yes",
                       "risk_score": 80, "mentions": 3}]
                for sid in selector_ids}

    def channel_counts(self, selector_ids):
        return {sid: 2 for sid in selector_ids}

    def channels_promoting(self, selector_ids):
        self.calls.append(("channels", tuple(sorted(selector_ids))))
        return [{"channel_id": 101, "risk_score": 80, "mentions": 5,
                 "matched_values": ("yesspin1.com",), "matched_kinds": ("domain",)}]

    def co_occurring(self, selector_ids, min_channels=2, limit=200):
        self.calls.append(("co_occurring", tuple(sorted(selector_ids))))
        return [{"kind": "domain", "value_norm": "sibling.com", "channels": 2,
                 "everywhere": 2, "exclusivity": 1.0, "mentions": 4, "channel_ids": (101,),
                 "first_at": None, "last_at": None}]

    def usage(self, selector_ids):
        rows = []
        for sid in selector_ids:
            kind, value = SELECTORS.get(sid, ("url", f"generated-{sid}"))
            rows.append({"selector_id": sid, "kind": kind, "value": value,
                         "mentions": 3, "channels": 2, "channel_ids": (101,),
                         "first_at": datetime(2026, 1, 1), "last_at": datetime(2026, 8, 1)})
        return rows

    def similar_values(self, kind, value, limit=12):
        return ["yesspin2.com"]

    def counts_by_kind(self):
        return {"domain": 10137, "url": 116023, "wallet": 10799}

    def probe_results(self, targets):
        return {"yesspin1.com": {"verdict": "live"}}


class FakeSightings:
    def __init__(self):
        self.selector_calls = []
        self.text_calls = []
        self.name_calls = []
        self.image_calls = []
        self.untraceable = []

    def for_selectors(self, wanted, patterns, channel_ids=()):
        self.selector_calls.append((wanted, tuple(patterns), tuple(channel_ids)))
        if not wanted:
            return [], []
        return [{"channel_id": 101, "message_id": 7, "kind": "domain",
                 "value": "yesspin1.com", "message_date": datetime(2026, 7, 1),
                 "text": "deposit at yesspin1.com now", "has_media": False,
                 "username": "x", "title": "X", "channel_link": None,
                 "message_link": "https://t.me/x/7", "source": "selector"}], \
            list(self.untraceable)

    def for_text(self, query, limit=None):
        self.text_calls.append(query)
        return [{"channel_id": 101, "message_id": 8, "kind": None, "value": None,
                 "message_date": datetime(2026, 7, 2), "text": "satta bazaar open",
                 "has_media": False, "username": "x", "title": "X", "channel_link": None,
                 "message_link": "https://t.me/x/8", "source": "message_text"}], 9

    def text_total(self, query):
        return 9

    def channels_named(self, query, limit=None):
        self.name_calls.append(query)
        if "spin" not in query.lower():
            return []
        return [{"channel_id": 101, "username": "yesspin_official", "title": "YesSpin",
                 "risk_score": 90, "classifier_result": "High Risk (Gambling)",
                 "member_count": 500, "status": "DONE", "targets_india": True,
                 "last_crawled": None, "restricted": False, "restriction_reason": None,
                 "matched_aliases": (), "evidence_count": 12, "matched_on": "handle, title",
                 "tme_link": "https://t.me/yesspin_official"}]

    def channels_named_total(self, query):
        # Counted without re-entering channels_named, so name_calls stays a faithful record
        # of how many times the search actually asked.
        return 1 if "spin" in query.lower() else 0

    def images_with_text(self, query, limit=None):
        self.image_calls.append(query)
        return [{"sha256": "a" * 64, "ocr_text": "DEPOSIT NOW yesspin1.com", "format": "jpeg",
                 "size_bytes": 1024, "channels": 2, "postings": 3,
                 "first_at": None, "last_at": None, "channel_ids": (101,),
                 "promoting": [{"channel_id": 101, "username": "x", "title": "X",
                                "risk_score": 80}]}], 7

    def images_with_text_total(self, query):
        return 7

    def ocr_coverage(self):
        return 50117, 68036


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append((action, kwargs))


def _search(text, **kwargs):
    index = kwargs.pop("index", None) or FakeIndex()
    sightings = kwargs.pop("sightings", FakeSightings())
    return U.search(ANALYST, "default", text, index=index, sightings=sightings, **kwargs), \
        index, sightings


# ------------------------------------------------------------------------------ the guard
def test_a_refusal_never_reaches_the_index():
    """A check that fires after the read is decoration."""
    index, sightings = FakeIndex(), FakeSightings()
    with pytest.raises(NotAuthorized):
        U.search(None, "default", "yesspin1.com", index=index, sightings=sightings)
    assert index.calls == []
    assert sightings.selector_calls == []


def test_the_guard_runs_before_the_query_is_even_parsed():
    """An unauthorised caller must get "not permitted", not a parse error implying it would
    otherwise have worked."""
    index = FakeIndex()
    with pytest.raises(NotAuthorized):
        U.search(None, "default", "", index=index)
    assert index.calls == []


def test_an_empty_query_is_refused_with_a_message():
    with pytest.raises(SelectorQueryError):
        _search("   ")


# ------------------------------------------------------------------------ every reading
def test_a_paste_is_resolved_as_every_kind_it_could_be():
    """The whole point. `t.me/yesspin` is a handle, a URL and a domain, and the index holds
    all three — the lookup that returns least should not be the one that runs."""
    result, index, _s = _search("t.me/yesspin")
    kinds = [g.kind for g in result.readings]
    assert "tg_handle" in kinds and "url" in kinds and "domain" in kinds
    exact_call = next(c for c in index.calls if c[0] == "exact")
    assert len(exact_call[1]) == len(kinds)


def test_a_plain_word_is_swept_even_though_it_reads_as_nothing():
    """`rummy` is not a valid anything, and it is exactly what an analyst holds after reading
    a complaint. Measured on the live index it matches 240 values in three kinds."""
    index = FakeIndex()
    index.sweep_rows = [(3, "url", "yesspin1.com/register?ref=AbC")]
    result, index, _s = _search("spin", index=index)
    assert result.readings == ()
    assert any(c[0] == "sweep" for c in index.calls)
    assert len(result.matches) == 1


def test_restricting_to_one_kind_restricts_the_sweep_too():
    """An image-hash upload should not also sweep every URL that happens to contain the hex."""
    _result, index, _s = _search("a" * 64, kind="image_sha256")
    sweep = next(c for c in index.calls if c[0] == "sweep")
    assert sweep[2] == ["image_sha256"]


def test_a_restriction_the_detector_did_not_offer_is_honoured_if_it_normalizes():
    """An analyst correcting a guess may know something the patterns do not. A bare `yesspin`
    is detected as nothing at all — no `@`, no dot — but it is a perfectly good handle."""
    result, _index, _s = _search("yesspin", kind="tg_handle")
    assert [g.kind for g in result.readings] == ["tg_handle"]
    assert result.readings[0].value == "yesspin"


def test_a_restriction_that_cannot_normalize_is_refused_rather_than_returning_nothing():
    """Returning an empty result would say "this hash was never seen", which is a claim about
    the corpus rather than about the paste."""
    with pytest.raises(SelectorQueryError):
        _search("not-a-hash", kind="image_sha256")


# ------------------------------------------------------------------------------- tiering
def test_an_exact_hit_outranks_a_substring_hit_of_the_same_query():
    index = FakeIndex()
    index.sweep_rows = [(3, "url", "yesspin1.com/register?ref=AbC")]
    result, _index, _s = _search("yesspin1.com", index=index, include_subdomains=False)
    assert result.matches[0]["tier"] == policy.EXACT
    assert result.matches[0]["value"] == "yesspin1.com"
    assert result.matches[-1]["tier"] == policy.CONTAINS


def test_a_selector_matched_twice_keeps_its_strongest_tier():
    """An exact hit is also, trivially, a substring hit. Reporting it as the weaker of the two
    would understate the evidence."""
    index = FakeIndex()
    index.sweep_rows = [(1, "domain", "yesspin1.com")]      # the same selector the exact found
    result, _index, _s = _search("yesspin1.com", index=index, include_subdomains=False)
    assert len(result.matches) == 1
    assert result.matches[0]["tier"] == policy.EXACT


def test_subdomains_expand_only_when_a_website_is_the_best_reading():
    """`t.me/payalearningtrick` reads as a handle first and a domain third, with `t.me` as the
    host. Expanding that returns 35 unrelated `*.t.me` subdomains belonging to other people's
    channels and buries the one exact handle that was pasted."""
    _result, index, _s = _search("t.me/yesspin", include_subdomains=True)
    assert not any(c[0] == "subdomains" for c in index.calls)

    _result, index, _s = _search("yesspin1.com", include_subdomains=True)
    assert ("subdomains", "yesspin1.com") in index.calls


def test_subdomain_expansion_can_be_turned_off():
    _result, index, _s = _search("yesspin1.com", include_subdomains=False)
    assert not any(c[0] == "subdomains" for c in index.calls)


# --------------------------------------------------------------------------- the caps
def test_a_query_below_the_floor_is_not_swept_and_says_so():
    _result, index, _s = _search("ab")
    assert not any(c[0] == "sweep" for c in index.calls)


def test_the_note_explains_a_skipped_sweep():
    result, _index, _s = _search("ab")
    assert any("3 characters" in note for note in result.notes)


def test_a_capped_sweep_reports_the_total_it_cut():
    index = FakeIndex()
    index.sweep_rows = [(900000 + n, "url", f"v{n}") for n in range(policy.SELECTOR_LIMIT)]
    index.sweep_count = 136247
    result, _index, _s = _search("spin", index=index)
    assert any("136,247" in note for note in result.notes)


def test_co_occurrence_gets_the_strongest_selectors_rather_than_a_blind_truncation():
    """It is the one query that degrades with breadth — 0.54s at 605 selectors, 1.49s at
    5,000 — and it is a supporting section. A blind cut would push the exact match out of its
    own co-occurrence."""
    index = FakeIndex()
    index.sweep_rows = [(900000 + n, "url", f"v{n}")
                        for n in range(policy.CO_OCCURRENCE_SELECTOR_LIMIT + 50)]
    _result, index, _s = _search("yesspin1.com", index=index, include_subdomains=False)
    call = next(c for c in index.calls if c[0] == "co_occurring")
    assert len(call[1]) == policy.CO_OCCURRENCE_SELECTOR_LIMIT
    assert 1 in call[1], "the exact match was cut out of its own co-occurrence"


# ------------------------------------------------------------------------- sections
def test_every_kind_gets_its_own_section_in_reading_order():
    """One merged ranking buried each kind inside the others. A section per kind is the whole
    point of the rewrite."""
    result, _index, _s = _search("yesspin1.com")
    assert [s.kind for s in result.sections] == list(policy.SECTION_ORDER)


def test_a_matched_value_carries_the_channels_that_posted_it():
    """"Top websites, and who pushes each" — not one merged channel list for the whole search,
    which cannot say which channel goes with which website."""
    result, _index, _s = _search("yesspin1.com", include_subdomains=False)
    websites = result.section(policy.SECTION_DOMAIN)
    assert websites.rows
    assert websites.rows[0]["promoting"]
    assert websites.rows[0]["promoting"][0]["channel_id"] == 101


def test_the_capped_channel_list_still_reports_the_true_count():
    """Showing twelve channels and calling it twelve when there are sixty is the same silent
    truncation the rest of the page avoids."""
    result, _index, _s = _search("yesspin1.com", include_subdomains=False)
    row = result.section(policy.SECTION_DOMAIN).rows[0]
    assert row["channels_total"] == 2
    assert len(row["promoting"]) == 1


def test_the_channels_for_every_value_come_from_one_round_trip():
    """Forty domains must not become forty queries — the section would be slower than the
    search that produced it."""
    index = FakeIndex()
    index.sweep_rows = [(3, "url", "yesspin1.com/register?ref=AbC")]
    _result, index, _s = _search("yesspin", index=index)
    calls = [c for c in index.calls if c[0] == "channels_by_selector"]
    assert len(calls) == 1


def test_an_empty_section_says_whether_it_is_the_query_or_the_collection():
    """No match against 10,799 wallets is a statement about the query; no match against 4 UPI
    IDs is a statement about collection. A blank panel cannot tell them apart."""
    result, _index, _s = _search("yesspin1.com")
    wallets = result.section(policy.SECTION_WALLET)
    assert not wallets.rows
    assert "10,799" in wallets.note


def test_a_kind_with_nothing_collected_says_so_rather_than_reporting_a_miss():
    index = FakeIndex()
    index.counts_by_kind = lambda: {"domain": 10137, "upi": 0}
    result, _index, _s = _search("yesspin1.com", index=index)
    assert "collected yet" in result.section(policy.SECTION_UPI).note


# ---------------------------------------------------------------- channels by their name
def test_a_channel_whose_own_name_matches_is_its_own_section():
    """`intel` holds handles but has no notion of a channel *title*, so this cannot come from
    the index — and a channel calling itself "BET WINNER" with a neutral handle is exactly the
    one worth finding."""
    result, _index, sightings = _search("yesspin")
    section = result.section(policy.SECTION_CHANNEL)
    assert sightings.name_calls == ["yesspin"]
    assert section.rows[0]["username"] == "yesspin_official"
    assert section.rows[0]["matched_on"] == "handle, title"


def test_the_channel_section_is_not_gated_behind_the_checkbox():
    """It is an indexed read on 4,287 rows, measured at 0.01s. Hiding it would cost nothing
    and find nothing."""
    _result, _index, sightings = _search("yesspin", include_message_text=False)
    assert sightings.name_calls == ["yesspin"]


# -------------------------------------------------------------- messages and image text
def test_neither_heavy_section_runs_unless_it_was_asked_for():
    """Both are sequential scans. Six or seven analysts should not pay them by default."""
    _result, _index, sightings = _search("yesspin1.com")
    assert sightings.text_calls == []
    assert sightings.image_calls == []


def test_an_unrequested_section_is_marked_not_searched_rather_than_empty():
    """"Nothing found" and "not looked for" are different claims, and only one of them is
    about the corpus."""
    result, _index, _s = _search("yesspin1.com")
    for kind in policy.OPTIONAL_SECTIONS:
        section = result.section(kind)
        assert section.searched is False
        assert not section.rows


def test_asking_for_them_fills_both_sections():
    result, _index, sightings = _search("yesspin1.com", include_message_text=True)
    assert sightings.text_calls and sightings.image_calls
    assert result.section(policy.SECTION_MESSAGE).rows
    assert result.section(policy.SECTION_IMAGE).rows
    assert result.section(policy.SECTION_MESSAGE).searched is True


def test_the_image_section_reports_how_much_ocr_exists():
    """An image search that finds nothing is indistinguishable from OCR never having run, and
    those call for opposite next steps."""
    result, _index, _s = _search("yesspin1.com", include_message_text=True)
    assert result.section(policy.SECTION_IMAGE).corpus == 50117


def test_an_image_row_carries_its_ocr_and_the_channels_that_posted_it():
    result, _index, _s = _search("yesspin1.com", include_message_text=True)
    row = result.section(policy.SECTION_IMAGE).rows[0]
    assert "DEPOSIT NOW" in row["ocr_text"]
    assert row["promoting"][0]["channel_id"] == 101
    assert row["sha256"]


def test_omitting_the_store_skips_every_direct_section_without_failing():
    """The index half does not depend on it, so a caller that only wants selector counts
    should not have to construct one."""
    result, _index, _s = _search("yesspin1.com", sightings=None)
    for kind in (policy.SECTION_CHANNEL, policy.SECTION_MESSAGE, policy.SECTION_IMAGE):
        assert result.section(kind).searched is False
    assert result.section(policy.SECTION_DOMAIN).rows


# ------------------------------------------------------------------------------- misses
def test_a_total_miss_offers_near_values():
    index = FakeIndex()
    index.sweep_rows = []
    result, _index, _s = _search("nosuchthing.example", index=index)
    assert result.found is False
    assert result.suggestions == ("yesspin2.com",)


def test_the_denominator_is_the_whole_index_when_no_kind_was_forced():
    """"Nothing found" is only legible next to how much was looked at."""
    result, _index, _s = _search("nosuchthing.example")
    assert result.searched == 10137 + 116023 + 10799


def test_forcing_a_kind_narrows_the_denominator_to_that_kind():
    result, _index, _s = _search("yesspin1.com", kind="domain")
    assert result.searched == 10137


# -------------------------------------------------------------------------------- audit
def test_the_search_is_audited_with_what_came_back():
    audit = FakeAudit()
    index, sightings = FakeIndex(), FakeSightings()
    U.search(ANALYST, "default", "yesspin1.com", index=index, sightings=sightings, audit=audit)
    _action, kwargs = audit.entries[0]
    detail = kwargs["detail"]
    assert detail["query"] == "yesspin1.com"
    assert detail["universal"] is True
    assert detail["channels"] == 1
    assert detail["sections"]["domain"] == 2   # the exact hit and its subdomain
    assert detail["tiers"]


def test_the_audit_never_carries_a_message_body():
    """An audit row records that a document was produced, never a second copy of the evidence
    in it — the same rule `channel_report` follows."""
    audit = FakeAudit()
    U.search(ANALYST, "default", "yesspin1.com", index=FakeIndex(),
             sightings=FakeSightings(), include_message_text=True, audit=audit)
    blob = repr(audit.entries[0][1])
    assert "deposit at yesspin1.com now" not in blob
    assert "satta bazaar open" not in blob


def test_the_audit_records_that_message_text_was_read():
    """It is a materially wider read of stored evidence than a selector lookup, so whether it
    happened belongs in the record."""
    audit = FakeAudit()
    U.search(ANALYST, "default", "yesspin1.com", index=FakeIndex(),
             sightings=FakeSightings(), include_message_text=True, audit=audit)
    assert audit.entries[0][1]["detail"]["message_text"] is True


# --------------------------------------------------------------------------- the shape
def test_the_result_is_frozen_so_a_view_cannot_reshape_the_evidence():
    result, _index, _s = _search("yesspin1.com")
    with pytest.raises(Exception):
        result.channels = ()


def test_the_summary_counts_come_from_the_matches_themselves():
    index = FakeIndex()
    index.sweep_rows = [(3, "url", "yesspin1.com/register?ref=AbC")]
    result, _index, _s = _search("yesspin1.com", index=index, include_subdomains=True)
    assert result.kinds_matched == {"domain": 2, "url": 1}
    assert result.tiers_matched[policy.EXACT] == 1
    assert result.tiers_matched[policy.SUBDOMAIN] == 1
