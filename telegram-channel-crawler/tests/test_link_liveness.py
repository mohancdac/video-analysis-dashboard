"""Which website checks are re-run before a report goes out, and how "working" is read.

Plain function calls: the policy takes `now` as an argument and touches no clock and no
network, which is what lets the awkward cases -- never checked, checked without a timestamp,
a site that is both up now and was down last week -- be tested at all.
"""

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
