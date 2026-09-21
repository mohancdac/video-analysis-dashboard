"""Which website checks are re-run before a report goes out, and how "working" is read.

Plain function calls: the policy takes `now` as an argument and touches no clock and no
network, which is what lets the awkward cases -- never checked, checked without a timestamp,
a site that is both up now and was down last week -- be tested at all.
"""

import socket
from datetime import datetime, timedelta, timezone

from crawler.domain.policy import link_liveness as liveness

NOW = datetime(2026, 9, 16, 12, 0, tzinfo=timezone.utc)


def _site(value, mentions=1, mainstream=False):
    return {"value": value, "mentions": mentions, "mainstream": mainstream}


# --------------------------------------------------------------------------- staleness
def test_a_check_from_this_morning_is_not_re_run():
    row = {"checked_at": NOW - timedelta(hours=3)}
    assert liveness.is_stale(row, now=NOW) is False


def test_a_check_from_last_week_is_re_run():
    row = {"checked_at": NOW - timedelta(days=7)}
    assert liveness.is_stale(row, now=NOW) is True


def test_never_checked_is_stale_rather_than_fresh():
    """The whole failure this guards: absence read as "fine". A host nobody has probed has
    not been found to be up."""
    assert liveness.is_stale(None, now=NOW) is True
    assert liveness.is_stale({}, now=NOW) is True
    assert liveness.is_stale({"checked_at": None}, now=NOW) is True


def test_a_timestamp_that_cannot_be_compared_is_stale():
    """A serialised row carries a string. Unknown age is not proof of freshness."""
    assert liveness.is_stale({"checked_at": "2026-09-16T09:00:00"}, now=NOW) is True


# --------------------------------------------------------------------------- selection
def test_only_stale_hosts_are_probed():
    sites = [_site("fresh.com", mentions=9), _site("old.com", mentions=5),
             _site("never.com", mentions=2)]
    probes = {"fresh.com": {"checked_at": NOW - timedelta(hours=1)},
              "old.com": {"checked_at": NOW - timedelta(days=30)}}
    assert liveness.due_for_probe(sites, probes, now=NOW) == ["old.com", "never.com"]


def test_mainstream_platforms_are_never_probed():
    """Every channel links to youtube; they are up; and spending the cap on them is what
    would push the operator's own hosts out of the list the report exists to describe."""
    sites = [_site("youtube.com", mentions=99, mainstream=True), _site("yesspin1.com")]
    assert liveness.due_for_probe(sites, {}, now=NOW) == ["yesspin1.com"]


def test_the_cap_takes_the_most_mentioned_first():
    sites = [_site(f"a{n}.com", mentions=n) for n in range(10)]
    assert liveness.due_for_probe(sites, {}, now=NOW, limit=3) == ["a9.com", "a8.com", "a7.com"]


def test_the_cap_bounds_the_wait():
    """A probe is up to 13s of timeouts and the 99th-percentile channel carries 311 domains.
    Uncapped, a report would hold an HTTP request for minutes."""
    sites = [_site(f"a{n}.com") for n in range(500)]
    assert len(liveness.due_for_probe(sites, {}, now=NOW)) == liveness.PROBE_LIMIT


def test_nothing_stale_means_no_probes_at_all():
    sites = [_site("fresh.com")]
    probes = {"fresh.com": {"checked_at": NOW - timedelta(minutes=5)}}
    assert liveness.due_for_probe(sites, probes, now=NOW) == []


# --------------------------------------------------------------------------- what up means
def test_blocked_counts_as_responding():
    """401/403/429/451 is the site refusing THIS machine, which is a site that is up. Folding
    it into "dead" reports a live betting portal as gone."""
    assert liveness.BLOCKED in liveness.RESPONDING
    assert liveness.LIVE in liveness.RESPONDING


def test_unknown_is_not_evidence_either_way():
    """A probe that reached no verdict must move neither timestamp -- the same rule as
    `bans.status` answering `unchecked` rather than `live`."""
    assert liveness.UNKNOWN not in liveness.RESPONDING
    assert liveness.DEAD not in liveness.RESPONDING


def test_the_three_times_are_read_as_one_answer():
    row = {"checked_at": NOW, "last_live_at": NOW - timedelta(days=30),
           "last_dead_at": NOW}
    assert liveness.times(row) == (NOW, NOW - timedelta(days=30), NOW)
    assert liveness.times(None) == (None, None, None)


# ----------------------------------------------------------------- what a probe records
def _fake_getaddrinfo(addresses):
    """`getaddrinfo`'s real shape: one tuple per socket type, so each address repeats."""
    def fake(host, port, *args, **kwargs):
        out = []
        for address in addresses:
            family = socket.AF_INET6 if ":" in address else socket.AF_INET
            for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM, socket.SOCK_RAW):
                out.append((family, kind, 0, "", (address, 0)))
        return out
    return fake


def test_only_the_addresses_a_takedown_can_act_on_are_recorded(monkeypatch):
    """IPv6 is dropped. `getaddrinfo` returns AAAA records ahead of A records, so a
    CDN-fronted host led the report's cell with `2606:4700:10::6814:179a` — correct, and not
    an address an abuse desk or a notice under the IT Rules will act on."""
    import socket as socket_module
    from crawler.adapters import link_check

    monkeypatch.setattr(socket_module, "getaddrinfo", _fake_getaddrinfo(
        ["2606:4700:10::6814:179a", "2606:4700:10::ac42:93f3",
         "104.20.23.154", "172.66.147.243"]))
    assert link_check._addresses("x.test") == ["104.20.23.154", "172.66.147.243"]


def test_an_ipv6_only_host_records_no_address_at_all(monkeypatch):
    """The column carries the minimum a takedown authority needs and nothing beside it. An
    IPv6-only host is rare enough to accept losing here; it is still listed everywhere else in
    the report, with its verdict and the date it was checked."""
    import socket as socket_module
    from crawler.adapters import link_check

    monkeypatch.setattr(socket_module, "getaddrinfo",
                        _fake_getaddrinfo(["2404:6800:4013:813::66"]))
    assert link_check._addresses("v6.test") == []


def test_a_host_that_does_not_resolve_records_no_address(monkeypatch):
    import socket as socket_module
    from crawler.adapters import link_check

    def refuse(*args, **kwargs):
        raise socket_module.gaierror("no such host")

    monkeypatch.setattr(socket_module, "getaddrinfo", refuse)
    assert link_check._addresses("gone.test") == []


def test_a_certificate_is_never_fetched_from_a_host_that_did_not_answer(monkeypatch):
    """A handshake with a dead host is a second timeout for a column that would be empty."""
    from crawler.adapters import link_check

    calls = []
    monkeypatch.setattr(link_check, "_certificate_sha256",
                        lambda host, port=443: calls.append(host))
    monkeypatch.setattr(link_check, "_candidates", lambda target: [])
    link_check.check("nowhere.test")
    assert calls == []


def test_a_provider_is_never_guessed_when_neither_source_answers(monkeypatch):
    """Unknown, not inferred. A provider guessed from an address range would be inventing the
    one fact the column exists to supply."""
    from crawler.adapters import link_check

    link_check._registry_provider.cache_clear()
    link_check._reverse_dns.cache_clear()
    monkeypatch.setattr(link_check, "_registry_provider", lambda address: "")
    monkeypatch.setattr(link_check, "_reverse_dns", lambda address: "")
    assert link_check._provider("203.0.113.9") == ""


def test_the_registry_answer_wins_over_reverse_dns(monkeypatch):
    """Anycast CDN addresses usually have no PTR at all, and those are most of this corpus —
    reverse DNS alone left the column empty on exactly the hosts it exists for."""
    from crawler.adapters import link_check

    monkeypatch.setattr(link_check, "_registry_provider", lambda address: "Cloudflare")
    monkeypatch.setattr(link_check, "_reverse_dns_provider", lambda address: "amazonaws")
    assert link_check._provider("104.20.23.154") == "Cloudflare"


def test_an_organisation_name_reduces_to_one_usable_word():
    from crawler.adapters import link_check

    assert link_check._first_word("Cloudflare, Inc.") == "Cloudflare"
    assert link_check._first_word("Amazon Data Services Jakarta") == "Amazon"
    assert link_check._first_word("Inc.") == ""
    assert link_check._first_word(None) == ""
