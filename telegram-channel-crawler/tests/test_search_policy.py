"""The rules a universal search is bounded by.

Pure functions, so these are plain calls with no database and no Streamlit. What they protect
is a class of failure that is invisible in the result: a search that quietly matched the wrong
thing, quietly stopped early, or quietly presented a weak match as a strong one.
"""

from datetime import datetime

from crawler.domain.policy import search as policy
from crawler.domain.policy import selectors as sel


# --------------------------------------------------------------------------- LIKE escaping
def test_a_percent_in_the_query_is_a_character_not_a_wildcard():
    """`100%` must match the literal string. Unescaped it matches everything starting `100`,
    silently, and an analyst reading 40,000 rows has no way to tell that is what happened."""
    assert policy.escape_like("100%") == r"100\%"


def test_an_underscore_is_escaped_too():
    """`a_b` unescaped matches `axb`. Rarer than `%` and exactly as wrong."""
    assert policy.escape_like("a_b") == r"a\_b"


def test_the_escape_character_is_escaped_first():
    r"""Escaping `%` before `\` would turn `\` into `\\%`-shaped nonsense and change what the
    pattern means. Order is the whole rule."""
    assert policy.escape_like(r"a\%b") == r"a\\\%b"


def test_ordinary_text_is_left_alone():
    assert policy.escape_like("mahadevself.com") == "mahadevself.com"
    assert policy.escape_like("") == ""


# ------------------------------------------------------------------------------ the floor
def test_a_query_of_three_characters_can_be_swept():
    assert policy.can_sweep("bet")


def test_a_shorter_query_cannot():
    """`a` matches 136,247 of 152,637 stored values. Returning the first 5,000 of those is
    noise wearing the shape of a result."""
    assert not policy.can_sweep("a")
    assert not policy.can_sweep("ab")
    assert not policy.can_sweep("")


def test_a_refused_sweep_explains_itself():
    """Silently skipping it would be indistinguishable from an honest miss."""
    assert "3 characters" in policy.sweep_note("ab")
    assert policy.sweep_note("bet") == ""


def test_whitespace_does_not_count_towards_the_floor():
    assert not policy.can_sweep("  a  ")


# ------------------------------------------------------------------------------ the caps
def test_a_result_that_hit_the_cap_says_what_it_cut():
    note = policy.truncation_note(5000, 136247, limit=5000)
    assert "5,000" in note and "136,247" in note


def test_a_complete_result_claims_nothing():
    assert policy.truncation_note(240, 240, limit=5000) == ""
    assert policy.truncation_note(12, 12, limit=5000) == ""


def test_a_result_short_of_the_cap_claims_nothing_even_if_the_total_is_larger():
    """Only the cap binding is worth reporting. A total that is larger for some other reason
    is not this function's business, and claiming truncation that did not happen would send an
    analyst narrowing a query that was already complete."""
    assert policy.truncation_note(3, 99, limit=5000) == ""


def test_an_unknown_total_claims_nothing():
    assert policy.truncation_note(5000, None) == ""


# ------------------------------------------------------------------------------ the tiers
def test_exact_outranks_a_subdomain_which_outranks_a_substring():
    """The ordering is the claim strength. A report quotes one of these."""
    assert (policy.TIER_RANK[policy.EXACT]
            < policy.TIER_RANK[policy.SUBDOMAIN]
            < policy.TIER_RANK[policy.CONTAINS]
            < policy.TIER_RANK[policy.MESSAGE_TEXT])


def test_every_tier_has_a_label_a_person_can_read():
    for tier in policy.TIER_RANK:
        assert policy.TIER_LABELS[tier]


def test_matches_are_ranked_by_tier_before_popularity():
    """An exact hit in one channel beats a substring hit in forty. Ranking on channel count
    alone buries the thing the analyst actually pasted."""
    rows = [
        {"tier": policy.CONTAINS, "kind": "url", "value": "b", "channels": 40, "mentions": 900},
        {"tier": policy.EXACT, "kind": "domain", "value": "a", "channels": 1, "mentions": 1},
    ]
    assert [r["value"] for r in policy.rank_matches(rows)] == ["a", "b"]


def test_within_a_tier_the_widest_spread_comes_first():
    """A value in twelve channels is a network; a value in one is that channel's detail."""
    rows = [
        {"tier": policy.CONTAINS, "kind": "domain", "value": "a", "channels": 1, "mentions": 99},
        {"tier": policy.CONTAINS, "kind": "domain", "value": "b", "channels": 12, "mentions": 2},
    ]
    assert [r["value"] for r in policy.rank_matches(rows)] == ["b", "a"]


def test_the_order_is_stable_for_identical_rows():
    """Two runs of the same query must produce the same file, or a diff of two exports shows
    movement that is not a change in the evidence."""
    rows = [{"tier": policy.EXACT, "kind": "domain", "value": v, "channels": 2, "mentions": 2}
            for v in ("c", "a", "b")]
    assert [r["value"] for r in policy.rank_matches(rows)] == ["a", "b", "c"]


# --------------------------------------------------------------------------- sightings order
def test_sightings_are_most_recent_first():
    rows = [{"message_date": datetime(2026, 1, 1), "channel_id": 1, "message_id": 1},
            {"message_date": datetime(2026, 8, 1), "channel_id": 1, "message_id": 2}]
    assert [r["message_id"] for r in policy.rank_sightings(rows)] == [2, 1]


def test_an_undated_sighting_sorts_last_not_first():
    """An undated row is missing information. Putting it at the top of a list ordered by
    recency presents the least-known evidence as the most current."""
    rows = [{"message_date": None, "channel_id": 1, "message_id": 1},
            {"message_date": datetime(2026, 1, 1), "channel_id": 1, "message_id": 2}]
    assert [r["message_id"] for r in policy.rank_sightings(rows)] == [2, 1]


def test_ties_break_ascending_so_the_order_is_reproducible():
    when = datetime(2026, 5, 5)
    rows = [{"message_date": when, "channel_id": 9, "message_id": 2},
            {"message_date": when, "channel_id": 9, "message_id": 1}]
    assert [r["message_id"] for r in policy.rank_sightings(rows)] == [1, 2]


# ------------------------------------------------------------------------------- snippets
def test_a_snippet_is_centred_on_the_match_not_taken_from_the_start():
    """These messages open with the same block of emoji and marketing for hundreds of posts.
    A leading slice shows an analyst the identical opening every time and hides the one line
    that matched."""
    body = "x" * 500 + " PAYOUT AT yesspin1.com " + "y" * 500
    piece, offset = policy.snippet(body, "yesspin1.com", width=120)
    assert "yesspin1.com" in piece
    assert piece[offset:offset + len("yesspin1.com")] == "yesspin1.com"


def test_a_snippet_matches_case_insensitively():
    piece, offset = policy.snippet("Visit YesSpin1.COM today", "yesspin1.com")
    assert offset >= 0
    assert piece[offset:offset + 12] == "YesSpin1.COM"


def test_a_match_that_is_not_in_the_text_verbatim_still_returns_a_readable_opening():
    """It legitimately may not be: the match was against a *normalized* selector, and the post
    may spell it with a word joiner, defanged, or in a mathematical-bold alphabet."""
    piece, offset = policy.snippet("𝐌𝐀𝐇𝐀𝐃𝐄𝐕 book, join now", "mahadev")
    assert offset == -1
    assert piece.startswith("𝐌")


def test_a_short_message_is_returned_whole_with_no_ellipsis():
    piece, _offset = policy.snippet("join yesspin1.com", "yesspin1.com", width=400)
    assert piece == "join yesspin1.com"


def test_an_empty_message_does_not_raise():
    assert policy.snippet("", "anything") == ("", -1)
    assert policy.snippet(None, "anything") == ("", -1)


# ------------------------------------------------------------------ what cannot be traced
def test_a_handle_is_declared_untraceable_with_a_reason():
    """Rendering an empty message list would read as "never posted", which is a different and
    wrong claim. The reason is shown, so the gap is legible."""
    assert sel.TG_HANDLE in policy.UNTRACEABLE_KINDS
    assert "alias history" in policy.UNTRACEABLE_KINDS[sel.TG_HANDLE]


def test_a_domain_is_traceable():
    """Everything with a `(channel_id, message_id, value_id)` link table must not be in here,
    or its messages would silently stop being shown."""
    for kind in (sel.DOMAIN, sel.URL, sel.WALLET, sel.PHONE, sel.EMAIL, sel.UPI):
        assert kind not in policy.UNTRACEABLE_KINDS


# ------------------------------------------------------------------------------ the query
def test_a_query_is_trimmed_but_not_folded():
    """Lowercasing here would make the query and the stored value disagree: a base58 wallet
    keeps its case, and so does a URL's path and query where referral codes live."""
    assert policy.normalize_query("  0xAbC  ") == "0xAbC"
