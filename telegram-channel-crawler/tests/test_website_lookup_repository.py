"""The reverse lookup's SQL, against a real Postgres.

The pure rule is tested exhaustively without a database in `test_website_query.py`. What needs
a real server is the part that cannot be faked: the aggregation, and two decisions in the SQL
that are easy to get subtly wrong and impossible to notice from the UI.

1. **`LEFT JOIN channels`, not an inner join.** A `message_domains` row for a channel with no
   metadata row is still a channel that promoted the site. An inner join drops it, and the
   answer is quietly short by however many channels were never resolved.
2. **`candidate_urls` narrows, it does not decide.** It is a substring match, so it must
   over-select rather than under-select; the use case then applies the host rule. A test that
   only checked "the right URLs come back" would pass on a query that had quietly become
   authoritative.

Runs against the same `telegram_crawler_test` database as `test_db.py`, and skips when it is
not there.
"""


import psycopg2
import pytest


from tests.conftest import TEST_DB_DSN

from crawler.adapters.persistence.postgres.schema import init_db
from crawler.adapters.persistence.postgres.website_lookup_repository import (  # noqa: E402
    WebsiteLookupRepository,
)
from crawler.domain.extraction.website_query import (  # noqa: E402
    normalize_host,
    parse_website_query,
)

#: Hosts chosen for what each one breaks. The port and the emoji forms are transcriptions of
#: rows in the live `default` run.
DOMAINS = [
    "mahadevself.com",            # the plain case
    "casino.mahadevself.com",     # a subdomain, with no apex row of its own in some runs
    "local.mahadevself.com:8443", # LIVE-style: urlparse().netloc keeps the port
    "notmahadevself.com",         # ends with the same letters and is somebody else
    "mahadevself.com.evil.test",  # wears the name as a prefix
    "toprummy.cc",                # an unrelated site, to prove the filter bites
]



@pytest.fixture(scope="module", autouse=True)
def _test_database(use_test_database):
    """This module's DSN, reverted on the way out. See tests/conftest.py -- it used to be
    assigned at import, which leaked to every test collected afterwards."""

@pytest.fixture(scope="module")
def conn():
    try:
        connection = psycopg2.connect(TEST_DB_DSN)
    except psycopg2.OperationalError:
        pytest.skip("Test database telegram_crawler_test not found or accessible.")
    connection.autocommit = True
    with connection:
        yield connection
    connection.close()


@pytest.fixture(scope="module")
def repo(conn):
    """A populated schema. Built once; every test here only reads."""
    init_db(drop_first=False)
    with conn.cursor() as cur:
        cur.execute("""
            TRUNCATE message_domains, message_urls, message_evidence, urls, domains,
                     observations, channels RESTART IDENTITY CASCADE""")

        domain_ids = {}
        for domain in DOMAINS:
            cur.execute("INSERT INTO domains (domain) VALUES (%s) RETURNING id", (domain,))
            domain_ids[domain] = cur.fetchone()[0]

        # 501 has metadata; 502 deliberately has none, which is the LEFT JOIN case.
        cur.execute("""
            INSERT INTO channels (channel_id, username, title, description, member_count,
                                  status, niche_match, language, risk_score,
                                  classifier_result, targets_india)
            VALUES (501, 'mahadev_book', 'MAHADEV BOOK', 'betting', 20298, 'CRAWLED', 1,
                    'English', 85, 'High Risk', TRUE)""")

        rows = [
            (501, 1, "mahadevself.com"),
            (501, 2, "mahadevself.com"),
            (501, 2, "casino.mahadevself.com"),
            (502, 7, "local.mahadevself.com:8443"),
            (503, 9, "notmahadevself.com"),
            (503, 9, "toprummy.cc"),
        ]
        for channel_id, message_id, domain in rows:
            cur.execute(
                "INSERT INTO message_domains (channel_id, message_id, domain_id) "
                "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (channel_id, message_id, domain_ids[domain]))

        for channel_id, message_id, date in ((501, 1, "2026-07-18"), (501, 2, "2026-07-29"),
                                             (502, 7, "2026-07-20"), (503, 9, "2026-07-01")):
            cur.execute(
                "INSERT INTO message_evidence (channel_id, message_id, message_date, raw_text) "
                "VALUES (%s, %s, %s, 'promo') ON CONFLICT DO NOTHING",
                (channel_id, message_id, date))

        # 502 is private: its only shareable link is the invite it was discovered through.
        cur.execute("""INSERT INTO observations (type, identifier, channel_id)
                       VALUES ('PRIVATE_INVITE', 'EoaK_UqQ1ZA5OGJl', 502)""")

        urls = [
            "https://www.mahadevself.com/?code=7K9WK7LYELV",
            "https://casino.mahadevself.com/lottery",
            "https://redirector.test/go?to=mahadevself.com",   # narrowing must return it
            "https://toprummy.cc/",                            # and never this
        ]
        url_ids = {}
        for url in urls:
            cur.execute("INSERT INTO urls (url) VALUES (%s) RETURNING id", (url,))
            url_ids[url] = cur.fetchone()[0]
        for channel_id, url in ((501, urls[0]), (502, urls[0]), (501, urls[1]),
                                (503, urls[2]), (503, urls[3])):
            cur.execute("INSERT INTO message_urls (channel_id, message_id, url_id) "
                        "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                        (channel_id, 1, url_ids[url]))

    return WebsiteLookupRepository(conn), domain_ids, url_ids


def _matching(repo_tuple, site, include_subdomains=True):
    repository, _, _ = repo_tuple
    query = parse_website_query(site, include_subdomains=include_subdomains)
    return query, [i for i, d in repository.all_domains() if query.matches(d)]


# =========================================================================== candidates
def test_all_domains_returns_the_rows_exactly_as_stored(repo):
    """Normalising here would hide the malformed values the domain rule exists to cope with,
    and the UI needs the stored spelling to show what it matched."""
    repository, _, _ = repo
    stored = [domain for _, domain in repository.all_domains()]
    assert set(stored) == set(DOMAINS)
    assert "local.mahadevself.com:8443" in stored


def test_candidate_urls_over_selects_rather_than_deciding(repo):
    """The redirector URL only mentions the host in its query string. It must come back — the
    pure rule rejects it — because a query that filtered it here would have become the
    authority on what matches."""
    repository, _, _ = repo
    query = parse_website_query("mahadevself.com")
    candidates = [url for _, url in repository.candidate_urls(query.hosts)]
    assert "https://redirector.test/go?to=mahadevself.com" in candidates
    assert "https://toprummy.cc/" not in candidates

    confirmed = [url for url in candidates if query.matches(normalize_host(url))]
    assert "https://redirector.test/go?to=mahadevself.com" not in confirmed
    assert len(confirmed) == 2


def test_candidate_urls_is_bounded(repo):
    repository, _, _ = repo
    assert len(repository.candidate_urls(["mahadevself.com"], limit=1)) == 1


def test_candidate_urls_with_no_hosts_asks_nothing(repo):
    repository, _, _ = repo
    assert repository.candidate_urls([]) == []
    assert repository.candidate_urls(None) == []


# ============================================================================== channels
def test_the_channels_that_promoted_the_site_are_returned(repo):
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    rows = repository.channels_promoting(ids)
    assert {r["channel_id"] for r in rows} == {501, 502}


def test_a_channel_with_no_metadata_row_is_not_dropped(repo):
    """The LEFT JOIN. 502 has `message_domains` rows and no `channels` row; an inner join
    would silently shorten the answer by every channel never resolved."""
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    row = next(r for r in repository.channels_promoting(ids) if r["channel_id"] == 502)
    assert row["title"] is None
    assert row["mentions"] == 1


def test_a_private_channel_gets_its_invite_link(repo):
    """`tme_link` never emits t.me/c/<id> — that form is a dead page in a browser. An invite
    is a private channel's one shareable link."""
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    row = next(r for r in repository.channels_promoting(ids) if r["channel_id"] == 502)
    assert row["tme_link"] == "https://t.me/+EoaK_UqQ1ZA5OGJl"


def test_mentions_count_rows_and_messages_count_distinct_messages(repo):
    """Channel 501 posted the apex in messages 1 and 2, and a subdomain in message 2 as well:
    three mentions across two messages. Conflating them would overstate the evidence."""
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    row = next(r for r in repository.channels_promoting(ids) if r["channel_id"] == 501)
    assert row["mentions"] == 3
    assert row["promoting_messages"] == 2


def test_the_matched_hosts_are_reported_per_channel(repo):
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    row = next(r for r in repository.channels_promoting(ids) if r["channel_id"] == 501)
    assert set(row["matched_domains"]) == {"mahadevself.com", "casino.mahadevself.com"}


def test_the_promotion_window_comes_from_the_message_dates(repo):
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    row = next(r for r in repository.channels_promoting(ids) if r["channel_id"] == 501)
    assert row["first_promoted_at"].strftime("%Y-%m-%d") == "2026-07-18"
    assert row["last_promoted_at"].strftime("%Y-%m-%d") == "2026-07-29"


def test_linked_domains_covers_the_whole_channel_not_just_the_query(repo):
    """The column means "everything this channel links to", same as the Dashboard export."""
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    row = next(r for r in repository.channels_promoting(ids) if r["channel_id"] == 501)
    assert set(row["linked_domains"]) == {"mahadevself.com", "casino.mahadevself.com"}


def test_a_lookalike_domain_brings_back_nothing(repo):
    """`notmahadevself.com` and `mahadevself.com.evil.test` are both in the table and both
    belong to channel 503, which must not appear."""
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    assert 503 not in {r["channel_id"] for r in repository.channels_promoting(ids)}


def test_a_port_bearing_host_is_reachable_through_its_domain(repo):
    """Nothing else in the app strips that port, so this row was unreachable before."""
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    row = next(r for r in repository.channels_promoting(ids) if r["channel_id"] == 502)
    assert row["matched_domains"] == ("local.mahadevself.com:8443",)


def test_exact_matching_excludes_the_subdomains(repo):
    _, ids = _matching(repo, "mahadevself.com", include_subdomains=False)
    repository, _, _ = repo
    rows = repository.channels_promoting(ids)
    assert {r["channel_id"] for r in rows} == {501}
    assert next(iter(rows))["matched_domains"] == ("mahadevself.com",)


def test_results_are_ordered_by_risk_then_mentions(repo):
    _, ids = _matching(repo, "mahadevself.com")
    repository, _, _ = repo
    rows = repository.channels_promoting(ids)
    assert [r["channel_id"] for r in rows] == [501, 502]


def test_no_domain_ids_means_no_query(repo):
    repository, _, _ = repo
    assert repository.channels_promoting([]) == []
    assert repository.channels_promoting(None) == []


# ================================================================================== URLs
def test_url_usage_counts_channels_and_mentions(repo):
    repository, _, url_ids = repo
    shared = url_ids["https://www.mahadevself.com/?code=7K9WK7LYELV"]
    usage = repository.url_usage([shared])
    assert len(usage) == 1
    assert usage[0]["channels"] == 2
    assert sorted(usage[0]["channel_ids"]) == [501, 502]


def test_url_usage_with_nothing_confirmed_returns_nothing(repo):
    repository, _, _ = repo
    assert repository.url_usage([]) == []


# ================================================================================ probes
def test_probe_results_are_looked_up_by_host(repo):
    """Shares the store the Investigation page's link checker writes to, so a site already
    checked there shows its verdict here without a second probe.

    Written through `save_probe_results` on the same repository, which is the point of that
    method existing: the reader and the writer for this table were once apart, so the repository
    could show a verdict it had no way to record.
    """
    repository, _, _ = repo
    repository.save_probe_results([{
        "target": "mahadevself.com", "probed_url": "https://mahadevself.com",
        "verdict": "live", "detail": "200 OK", "http_status": 200,
        "final_url": "https://mahadevself.com/", "page_title": "Mahadev Book",
        "elapsed_ms": 240,
    }])
    statuses = repository.probe_results(["mahadevself.com", "casino.mahadevself.com"])
    assert statuses["mahadevself.com"]["verdict"] == "live"
    assert "casino.mahadevself.com" not in statuses


def test_a_second_probe_of_the_same_host_replaces_the_first(repo):
    """`url_status` is keyed by target. A probe that appended would leave two verdicts for one
    host and no rule about which one a page shows."""
    repository, _, _ = repo
    for verdict, status in (("live", 200), ("dead", 404)):
        repository.save_probe_results([{"target": "mahadevself.com", "verdict": verdict,
                                        "http_status": status}])
    statuses = repository.probe_results(["mahadevself.com"])
    assert statuses["mahadevself.com"]["verdict"] == "dead"


def test_a_result_carrying_only_the_required_keys_is_stored():
    """`link_check` omits the optional fields when a host does not resolve at all, so the
    writer reads them with `.get`. A KeyError here would lose the whole batch, including the
    hosts that did answer."""
    import inspect
    import re
    from crawler.adapters.persistence.postgres.website_lookup_repository import WebsiteLookupRepository
    source = inspect.getsource(WebsiteLookupRepository.save_probe_results)

    # `target` and `verdict` are the two keys `link_check.check` always returns, so they may
    # be subscripted. Everything else must go through `.get`. Stated as a rule rather than as
    # a count of `.get(` calls: the count was 6, and adding a column made it 8 and failed a
    # test that had nothing to say about the column.
    subscripted = set(re.findall(r'r\["(\w+)"\]', source))
    assert subscripted == {"target", "verdict"}, (
        f"only the always-present keys may be subscripted; found {sorted(subscripted)}")
    assert 'r.get("ip_addresses")' in source and 'r.get("cert_sha256")' in source
