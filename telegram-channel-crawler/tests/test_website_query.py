"""Turning a pasted website into something matchable.

This is the whole of the reverse lookup's correctness. The query itself is three joins; what
decides whether an analyst gets the right channels is whether `fair247play.fun` recognises
`http://Www.fair247play.fun/`, `local.adspower.com:50325` and `viviearn.com🌪` as the sites
they are — and, just as importantly, whether it refuses `notsharkroll.io` and
`sharkroll.io.evil.com`.

The values marked LIVE were taken from the `default` run's `domains` table. They are in here
because each one is a way a correct answer silently comes back empty, and none of them would
have been guessed.
"""

import pytest

from crawler.domain.extraction.website_query import (
    WebsiteQuery,
    WebsiteQueryError,
    normalize_host,
    parse_website_query,
    similar_hosts,
    split_host_and_path,
)


# ============================================================== normalising both sides
@pytest.mark.parametrize("stored,expected", [
    # LIVE: the extractor stores urlparse().netloc, which keeps the port.
    ("local.adspower.com:50325", "local.adspower.com"),
    ("212.83.43.111:8080", "212.83.43.111"),
    # LIVE: a word joiner (U+2060) rode in from the message text.
    ("docs.chartfidocs.xyz⁠", "docs.chartfidocs.xyz"),
    # LIVE: so did an emoji.
    ("viviearn.com\U0001f32a", "viviearn.com"),
    # LIVE: both IDN forms are present in storage, so neither may be mangled.
    ("xn--mdium-bsa.com", "xn--mdium-bsa.com"),
    ("дом.рф", "дом.рф"),
    # LIVE: a malformed URL stored as a domain. Must reduce to something that matches nothing.
    ("https:", "https"),
])
def test_stored_oddities_from_the_live_database_normalise(stored, expected):
    assert normalize_host(stored) == expected


@pytest.mark.parametrize("pasted,expected", [
    ("fair247play.fun", "fair247play.fun"),
    ("  fair247play.fun  ", "fair247play.fun"),
    ("FAIR247PLAY.FUN", "fair247play.fun"),
    ("www.fair247play.fun", "fair247play.fun"),
    ("http://www.fair247play.fun", "fair247play.fun"),
    ("https://fair247play.fun/register?ref=ABC12#top", "fair247play.fun"),
    ("fair247play.fun:8443", "fair247play.fun"),
    ("fair247play.fun.", "fair247play.fun"),
    ("//fair247play.fun/x", "fair247play.fun"),
    ("user:pw@fair247play.fun/x", "fair247play.fun"),
])
def test_the_forms_an_analyst_actually_pastes(pasted, expected):
    assert normalize_host(pasted) == expected


@pytest.mark.parametrize("defanged", [
    "fair247play[.]fun",
    "fair247play(.)fun",
    "fair247play{.}fun",
    "fair247play[dot]fun",
    "hxxps://fair247play.fun",
    "hxxp://www.fair247play.fun/promo",
    "hxxps://fair247play[.]fun/promo",
])
def test_defanged_pastes_are_refanged(defanged):
    """Threat-intel reports, ticketing systems and mail clients all neuter URLs before they
    will display them. An analyst copying from one has no reason to undo it by hand, and
    getting zero results for a site that is present is the worst possible failure here."""
    assert normalize_host(defanged) == "fair247play.fun"


def test_a_www_prefix_is_stripped_repeatedly():
    """`http://Www.mahadevself.com` is in the live URL table; `www.www.` shows up in pastes."""
    assert normalize_host("Www.mahadevself.com") == "mahadevself.com"
    assert normalize_host("www.www.mahadevself.com") == "mahadevself.com"


def test_fullwidth_and_mathematical_alphabets_fold():
    """Operators title channels in mathematical-bold to defeat keyword matching (see
    extractors.fold_text). The same trick reaches hosts, and NFKC is what undoes it."""
    assert normalize_host("ｆａｉｒ247ｐｌａｙ.fun") == "fair247play.fun"


def test_a_port_is_only_stripped_when_it_is_actually_a_port():
    """`:` followed by non-digits is not a port — and the character is dropped rather than
    joining the labels either side into one."""
    assert normalize_host("example.com:notaport") == "example.comnotaport"
    assert normalize_host("example.com:8080") == "example.com"


def test_nothing_usable_returns_empty_rather_than_raising():
    """`normalize_host` runs over stored rows too, where a malformed value is ordinary. It
    must not interrupt a lookup."""
    for junk in (None, "", "   ", "​⁠", "!!!", "🌪🌪"):
        assert normalize_host(junk) == ""


# ================================================== the property the SQL narrowing relies on
@pytest.mark.parametrize("hostile", [
    "ex%ample.com", "ex_ample.com", "%.com", "_.com", "example.com%",
    "'; DROP TABLE domains; --", "a\\b.com", "ex%%ample.com",
])
def test_a_normalised_host_can_never_carry_a_like_metacharacter(hostile):
    """`WebsiteLookupRepository.candidate_urls` builds `'%' || host || '%'` in SQL. That is
    safe *only* because normalisation keeps letters, marks, digits, hyphen and dot and drops
    everything else — so `%` and `_` cannot survive to become wildcards. The safety argument
    lives in a test rather than a comment because it is load-bearing."""
    host = normalize_host(hostile)
    assert "%" not in host
    assert "_" not in host
    assert "'" not in host
    assert "\\" not in host


def test_normalisation_keeps_the_characters_a_real_host_needs():
    """The drop-everything-else rule must not eat legitimate international hosts."""
    assert normalize_host("дом.рф") == "дом.рф"
    assert normalize_host("बैंक.भारत") == "बैंक.भारत"
    assert normalize_host("my-site-1.co.in") == "my-site-1.co.in"


# ===================================================================== matching decisions
def test_an_exact_host_matches():
    query = parse_website_query("fair247play.fun")
    assert query.matches("fair247play.fun")
    assert query.matches("WWW.FAIR247PLAY.FUN")


def test_subdomains_match_by_default():
    """LIVE: `casino.sharkroll.io`, `mania.sharkroll.io` and `m.sharkroll.io` are all in the
    `default` run. Exact-only matching would have found one of four."""
    query = parse_website_query("sharkroll.io")
    for host in ("sharkroll.io", "casino.sharkroll.io", "mania.sharkroll.io",
                 "m.sharkroll.io", "www.casino.sharkroll.io"):
        assert query.matches(host), host


def test_a_suffix_that_is_not_a_subdomain_does_not_match():
    """The failure a `LIKE '%host%'` would have: `notsharkroll.io` merely ends with the same
    letters, and `sharkroll.io.evil.com` is somebody else's domain wearing the name."""
    query = parse_website_query("sharkroll.io")
    assert not query.matches("notsharkroll.io")
    assert not query.matches("sharkroll.io.evil.com")
    assert not query.matches("xsharkroll.io")
    assert not query.matches("sharkroll.iox")


def test_subdomain_matching_can_be_turned_off():
    query = parse_website_query("sharkroll.io", include_subdomains=False)
    assert query.matches("sharkroll.io")
    assert not query.matches("casino.sharkroll.io")


def test_a_port_bearing_stored_host_still_matches_its_domain():
    """LIVE: `local.adspower.com:50325`. Nothing else in the app strips that port, so a
    lookup for adspower.com would have missed the only row there is."""
    assert parse_website_query("adspower.com").matches("local.adspower.com:50325")


def test_an_ip_address_does_not_match_by_suffix():
    """`1.2.3.4` ends with `.2.3.4`, which would make `2.3.4` look like its parent domain and
    sweep in unrelated addresses. Subdomain logic is meaningless for an IP."""
    query = parse_website_query("212.83.43.111")
    assert query.is_ip
    assert query.matches("212.83.43.111")
    assert query.matches("212.83.43.111:8080")
    assert not query.matches("1.212.83.43.111")


def test_either_idn_form_finds_either_stored_form():
    """LIVE: storage holds `xn--mdium-bsa.com` and `дом.рф`, because a link keeps whatever
    form was typed. An analyst has only one of the two to paste."""
    # xn--mdium-bsa is the punycode of "médium" — the pair the live row actually represents.
    punycode = parse_website_query("xn--mdium-bsa.com")
    assert punycode.matches("xn--mdium-bsa.com")
    assert punycode.matches("médium.com")

    unicode_query = parse_website_query("médium.com")
    assert unicode_query.matches("xn--mdium-bsa.com")

    cyrillic = parse_website_query("дом.рф")
    assert cyrillic.matches("дом.рф")
    assert cyrillic.matches("xn--d1aqf.xn--p1ai")


def test_a_protocol_relative_url_still_yields_its_host():
    """`//host/path`, as copied out of page source. Splitting on the first slash without
    stripping the leading ones leaves an empty host, which reads as "not a website"."""
    assert normalize_host("//fair247play.fun/x") == "fair247play.fun"
    assert split_host_and_path("//toprummy.cc/?code=A") == ("toprummy.cc", "/?code=A")


def test_matches_rejects_unusable_stored_rows_without_raising():
    query = parse_website_query("fair247play.fun")
    for junk in (None, "", "https:", "🌪"):
        assert query.matches(junk) is False


def test_select_preserves_the_order_it_was_given():
    """The UI shows matched hosts in the order the adapter read them (alphabetical), so the
    filter must not reshuffle."""
    query = parse_website_query("sharkroll.io")
    stored = ["casino.sharkroll.io", "other.com", "m.sharkroll.io", "sharkroll.io"]
    assert query.select(stored) == ["casino.sharkroll.io", "m.sharkroll.io", "sharkroll.io"]


# =========================================================================== the path part
def test_a_pasted_deep_link_keeps_its_path_for_display():
    """Matching is per host because that is what `message_domains` stores, but the path is
    what the analyst was actually looking at, so it is not thrown away."""
    query = parse_website_query("https://toprummy.cc/?code=7K9WK7LYELV&t=1769755615")
    assert query.host == "toprummy.cc"
    assert query.path == "/?code=7K9WK7LYELV&t=1769755615"


def test_split_host_and_path_on_a_bare_domain_has_no_path():
    assert split_host_and_path("toprummy.cc") == ("toprummy.cc", "")


# =============================================================================== refusals
def test_an_empty_paste_asks_for_input():
    with pytest.raises(WebsiteQueryError, match="Paste a website"):
        parse_website_query("   ")


@pytest.mark.parametrize("telegram", [
    "t.me", "t.me/mahadevbook", "https://t.me/+AbCdEf", "telegram.me/x",
    "https://telegram.dog/y",
])
def test_a_telegram_link_is_refused_with_the_reason(telegram):
    """`extract_entities` deliberately never stores t.me as a domain — the channel reference
    graph already models those links — so this lookup can only ever return nothing for one.
    Saying so beats an empty table that reads as "nobody linked this channel"."""
    with pytest.raises(WebsiteQueryError, match="Telegram itself"):
        parse_website_query(telegram)


@pytest.mark.parametrize("handle", ["@mahadevbook", "user@example"])
def test_a_handle_or_email_is_named_as_such(handle):
    with pytest.raises(WebsiteQueryError, match="not a website"):
        parse_website_query(handle)


@pytest.mark.parametrize("bad", ["localhost", "co", "not a website", "12345"])
def test_something_without_a_domain_suffix_is_refused(bad):
    with pytest.raises(WebsiteQueryError):
        parse_website_query(bad)


def test_a_refusal_is_a_value_error_too():
    """So a caller that only cares that parsing failed can catch either."""
    assert issubclass(WebsiteQueryError, ValueError)


def test_refusals_are_specific_enough_to_show_verbatim():
    """A generic "invalid input" cannot be told apart from "no channel promoted this", and an
    analyst who cannot distinguish those concludes the data is missing."""
    for bad in ("t.me/x", "@handle", "localhost", ""):
        with pytest.raises(WebsiteQueryError) as caught:
            parse_website_query(bad)
        assert len(str(caught.value)) > 30


# ============================================================================ near misses
def test_similar_hosts_finds_the_same_brand_on_another_suffix():
    """The reason this exists: a zero-row table cannot distinguish "no channel promoted this"
    from "you typed the wrong TLD", and operators run the same brand across suffixes."""
    query = parse_website_query("toprummy.com")
    stored = ["toprummy.cc", "yonorummy006.com", "unrelated.io", "toprummy.net"]
    assert similar_hosts(query, stored) == ["toprummy.cc", "toprummy.net"]


def test_similar_hosts_never_suggests_something_that_already_matched():
    query = parse_website_query("sharkroll.io")
    assert "casino.sharkroll.io" not in similar_hosts(
        query, ["casino.sharkroll.io", "sharkrollx.io"])


def test_similar_hosts_ranks_an_exact_label_above_a_partial_one():
    query = parse_website_query("rummy.com")
    ranked = similar_hosts(query, ["toprummy.cc", "rummy.cc"])
    assert ranked[0] == "rummy.cc"


def test_similar_hosts_declines_to_guess_from_a_tiny_label():
    """A two-letter label would match half the table and suggest nothing useful."""
    assert similar_hosts(parse_website_query("ab.com"), ["abc.com", "abx.io"]) == []


def test_similar_hosts_is_capped():
    stored = [f"rummy{i}.com" for i in range(50)]
    assert len(similar_hosts(parse_website_query("rummy.in"), stored, limit=5)) == 5


# ================================================================================ the value
def test_a_query_is_frozen():
    """The lookup result is evidence; a view must not be able to reshape the question."""
    query = parse_website_query("fair247play.fun")
    with pytest.raises(Exception):
        query.host = "somewhere.else"


def test_the_raw_paste_is_kept_verbatim_for_the_audit_entry():
    query = parse_website_query("  HXXPS://WWW.Fair247Play.fun/promo  ")
    assert query.raw == "HXXPS://WWW.Fair247Play.fun/promo"
    assert query.host == "fair247play.fun"


def test_the_label_says_whether_subdomains_were_included():
    assert parse_website_query("x.com").label == "x.com (+subdomains)"
    assert parse_website_query("x.com", include_subdomains=False).label == "x.com"


def test_hosts_always_contains_at_least_the_host():
    """`WebsiteQuery` is constructed directly in tests and could be elsewhere; `matches`
    iterates `hosts`, so an empty one would match nothing at all."""
    assert WebsiteQuery(raw="x.com", host="x.com").hosts == ("x.com",)
