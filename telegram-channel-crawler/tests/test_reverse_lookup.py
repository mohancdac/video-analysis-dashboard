"""The reverse lookup use case.

Three things are being pinned:

1. **The guard fires before the repository is touched.** Same standard as every other guarded
   operation here — the fake repository records its calls and an unauthorised attempt must
   leave `calls == []`. A check that runs after the read is decoration.
2. **The pure rule is the only thing that decides.** The adapter's SQL narrowing is a
   deliberate superset, so the use case must reject candidates the rule does not accept. A
   URL with the query host sitting in someone else's query string is the case that proves it.
3. **A miss is a result, not an error.** "We crawled 2031 channels and none of them mentioned
   this" is a finding an analyst needs to be able to report.

No database: the repository is a fake, which is the point of the port being narrow.
"""

import dataclasses

import pytest

from crawler.application import reverse_lookup_use_case as reverse_lookup
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.extraction.website_query import WebsiteQueryError
from crawler.domain.policy.permissions import Action, NotAuthorized

ANALYST = Analyst(analyst_id=1, username="a.sharma", role=Role.ANALYST)
ADMIN = Analyst(analyst_id=2, username="root", role=Role.ADMIN)
SUSPENDED = dataclasses.replace(ANALYST, is_active=False)


class FakeWebsites:
    """A WebsiteLookupRepository that records what it was asked."""

    def __init__(self, domains=None, urls=None, channels=None, usage=None, statuses=None):
        self._domains = domains if domains is not None else [
            (1, "fair247play.fun"), (2, "app.fair247play.fun"), (3, "unrelated.com")]
        self._urls = urls if urls is not None else []
        self._channels = channels if channels is not None else []
        self._usage = usage if usage is not None else []
        self._statuses = statuses or {}
        self.calls = []

    def all_domains(self):
        self.calls.append(("all_domains",))
        return list(self._domains)

    def candidate_urls(self, hosts, limit=5000):
        self.calls.append(("candidate_urls", tuple(hosts), limit))
        return list(self._urls)

    def channels_promoting(self, domain_ids):
        self.calls.append(("channels_promoting", tuple(domain_ids)))
        return list(self._channels)

    def url_usage(self, url_ids):
        self.calls.append(("url_usage", tuple(url_ids)))
        return [u for u in self._usage if u["id"] in set(url_ids)]

    def probe_results(self, targets):
        self.calls.append(("probe_results", tuple(targets)))
        return dict(self._statuses)


class ExplodingWebsites(FakeWebsites):
    """Any read at all is a failure. Used to prove the guard runs first."""

    def all_domains(self):
        raise AssertionError("the repository was read despite an unauthorised actor")

    def channels_promoting(self, domain_ids):
        raise AssertionError("the repository was read despite an unauthorised actor")


class RecordingAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append({"actor": actor, "action": action, **kwargs})


def _channel(channel_id=101, **overrides):
    row = {
        "channel_id": channel_id, "username": "betting_tips", "title": "Betting Tips",
        "risk_score": 72, "classifier_result": "High Risk", "classifier_reasons": [],
        "member_count": 4200, "status": "CRAWLED", "niche_match": 1, "language": "English",
        "description": "", "evidence_count": 300, "linked_domains": ("fair247play.fun",),
        "matched_domains": ("fair247play.fun",), "mentions": 12, "promoting_messages": 11,
        "targets_india": True, "tme_link": "https://t.me/betting_tips",
    }
    row.update(overrides)
    return row


# =============================================================================== the guard
def test_an_unauthenticated_caller_is_refused_before_any_read():
    repo = ExplodingWebsites()
    with pytest.raises(NotAuthorized):
        reverse_lookup.lookup_website(None, "default", "fair247play.fun", websites=repo)
    assert repo.calls == []


def test_a_deactivated_analyst_is_refused_before_any_read():
    """Revoking access has to take effect for someone already holding a session."""
    repo = ExplodingWebsites()
    with pytest.raises(NotAuthorized):
        reverse_lookup.lookup_website(SUSPENDED, "default", "fair247play.fun", websites=repo)
    assert repo.calls == []


def test_the_guard_runs_before_the_input_is_parsed():
    """An unauthorised caller must be told "not permitted", not handed a parse error that
    implies the lookup would otherwise have worked."""
    repo = ExplodingWebsites()
    with pytest.raises(NotAuthorized):
        reverse_lookup.lookup_website(None, "default", "@not-a-website", websites=repo)
    assert repo.calls == []


@pytest.mark.parametrize("actor", [ANALYST, ADMIN])
def test_both_roles_may_run_a_lookup(actor):
    """Working a domain lead backwards is the job, not an admin capability."""
    repo = FakeWebsites(channels=[_channel()])
    result = reverse_lookup.lookup_website(actor, "default", "fair247play.fun", websites=repo)
    assert result.found


def test_the_action_is_granted_to_analysts_explicitly():
    """A new Action is admin-only until it is listed, so this is the easy thing to forget."""
    from crawler.domain.policy.permissions import can
    assert can(Role.ANALYST, Action.WEBSITE_REVERSE_LOOKUP)


# ============================================================== only the rule may decide
def test_only_matching_domain_ids_reach_the_query():
    repo = FakeWebsites()
    reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun", websites=repo)
    promoting = next(c for c in repo.calls if c[0] == "channels_promoting")
    assert promoting[1] == (1, 2), "unrelated.com should not have been included"


def test_subdomains_are_excluded_when_the_caller_says_so():
    repo = FakeWebsites()
    reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun", websites=repo,
                                 include_subdomains=False)
    promoting = next(c for c in repo.calls if c[0] == "channels_promoting")
    assert promoting[1] == (1,)


def test_a_url_that_only_mentions_the_host_in_a_query_string_is_dropped():
    """`candidate_urls` is a substring match and is documented as a superset. This is the
    case that makes that safe: the host appears, but it is not the host."""
    urls = [(10, "https://fair247play.fun/register?ref=A"),
            (11, "https://redirector.example/go?to=fair247play.fun")]
    usage = [{"id": 10, "url": urls[0][1], "mentions": 5, "channels": 2},
             {"id": 11, "url": urls[1][1], "mentions": 1, "channels": 1}]
    repo = FakeWebsites(urls=urls, usage=usage, channels=[_channel()])

    result = reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                          websites=repo)
    confirmed = next(c for c in repo.calls if c[0] == "url_usage")
    assert confirmed[1] == (10,)
    assert [u["url"] for u in result.urls] == [urls[0][1]]


def test_both_idn_forms_are_offered_to_the_sql_narrowing():
    repo = FakeWebsites(domains=[(1, "дом.рф")])
    reverse_lookup.lookup_website(ANALYST, "default", "дом.рф", websites=repo)
    candidates = next(c for c in repo.calls if c[0] == "candidate_urls")
    assert "дом.рф" in candidates[1] and "xn--d1aqf.xn--p1ai" in candidates[1]


def test_the_url_breakdown_can_be_skipped():
    """The channel list is the answer; the URL pass costs a scan of a 100k-row table."""
    repo = FakeWebsites(channels=[_channel()])
    result = reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                          websites=repo, with_urls=False)
    assert result.urls == ()
    assert not any(c[0] == "candidate_urls" for c in repo.calls)


def test_a_truncated_url_candidate_list_is_reported():
    """Silently showing a partial link breakdown as if it were complete is the failure mode
    worth avoiding; the channel list is uncapped either way."""
    urls = [(i, f"https://fair247play.fun/{i}")
            for i in range(reverse_lookup.URL_CANDIDATE_LIMIT)]
    repo = FakeWebsites(urls=urls, channels=[_channel()])
    result = reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                          websites=repo)
    assert result.urls_truncated


# ================================================================================= results
def test_matched_domains_keep_the_spelling_the_database_holds():
    """The UI shows these as the scope of the answer, so they must be the stored rows rather
    than the normalised forms — a normalised list would hide a port or a stray character the
    analyst may need to see."""
    repo = FakeWebsites(domains=[(1, "local.fair247play.fun:8443")], channels=[_channel()])
    result = reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                          websites=repo)
    assert result.matched_domains == ("local.fair247play.fun:8443",)


def test_total_mentions_sums_across_channels():
    repo = FakeWebsites(channels=[_channel(101, mentions=12), _channel(102, mentions=3)])
    result = reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                          websites=repo)
    assert result.total_mentions == 15
    assert result.channel_ids == (101, 102)


def test_the_result_is_frozen():
    """It is evidence by the time a view has it."""
    repo = FakeWebsites(channels=[_channel()])
    result = reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                          websites=repo)
    with pytest.raises(Exception):
        result.channels = ()


def test_liveness_is_only_asked_for_when_something_matched():
    repo = FakeWebsites(domains=[(1, "unrelated.com")])
    reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun", websites=repo)
    assert not any(c[0] == "probe_results" for c in repo.calls)


# ============================================================================== a miss
def test_a_site_absent_from_the_run_is_a_result_not_an_error():
    repo = FakeWebsites(domains=[(1, "unrelated.com")])
    result = reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                          websites=repo)
    assert not result.found
    assert result.channels == ()
    assert result.domains_searched == 1


def test_a_miss_carries_near_misses_so_a_typo_is_distinguishable():
    repo = FakeWebsites(domains=[(1, "toprummy.cc"), (2, "unrelated.com")])
    result = reverse_lookup.lookup_website(ANALYST, "default", "toprummy.com", websites=repo)
    assert not result.found
    assert result.suggestions == ("toprummy.cc",)


def test_a_hit_does_not_carry_suggestions():
    repo = FakeWebsites(channels=[_channel()])
    result = reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                          websites=repo)
    assert result.suggestions == ()


def test_unusable_input_raises_rather_than_returning_an_empty_result():
    """Zero rows and "that is not a website" look identical in a table, and an analyst who
    cannot tell them apart concludes the data is missing."""
    repo = FakeWebsites()
    with pytest.raises(WebsiteQueryError):
        reverse_lookup.lookup_website(ANALYST, "default", "@handle", websites=repo)
    assert not any(c[0] == "channels_promoting" for c in repo.calls)


# =============================================================================== the audit
def test_a_lookup_is_recorded_with_the_scope_it_actually_covered():
    """The CSV is handed on as evidence, so the entry has to answer what was searched — and
    `matched_domains` rather than only the typed host, because a subdomain match can widen a
    query a long way past what someone reading the file would assume."""
    audit = RecordingAudit()
    repo = FakeWebsites(channels=[_channel(mentions=12)])
    reverse_lookup.lookup_website(ANALYST, "freshrun", "  Fair247Play.FUN  ",
                                 websites=repo, audit=audit)

    assert len(audit.entries) == 1
    entry = audit.entries[0]
    assert entry["action"] is Action.WEBSITE_REVERSE_LOOKUP
    assert entry["outcome"] == "ok"
    assert entry["run"] == "freshrun"
    assert entry["target_key"] == "fair247play.fun"
    assert entry["detail"]["query"] == "Fair247Play.FUN"
    assert entry["detail"]["matched_domains"] == ["fair247play.fun", "app.fair247play.fun"]
    assert entry["detail"]["channels"] == 1
    assert entry["detail"]["mentions"] == 12
    assert entry["detail"]["include_subdomains"] is True


def test_a_lookup_that_found_nothing_is_still_recorded():
    audit = RecordingAudit()
    repo = FakeWebsites(domains=[(1, "unrelated.com")])
    reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                 websites=repo, audit=audit)
    assert audit.entries[0]["detail"]["channels"] == 0


def test_a_refused_lookup_writes_nothing():
    """`require` raises before the audit log is reached, which is the established pattern
    here — the view reports the refusal. Stated so the absence is deliberate."""
    audit = RecordingAudit()
    with pytest.raises(NotAuthorized):
        reverse_lookup.lookup_website(None, "default", "fair247play.fun",
                                     websites=ExplodingWebsites(), audit=audit)
    assert audit.entries == []


def test_the_lookup_works_without_an_audit_log():
    """Every use case here takes `audit=None`, so a CLI or a backfill can call it."""
    repo = FakeWebsites(channels=[_channel()])
    assert reverse_lookup.lookup_website(ANALYST, "default", "fair247play.fun",
                                        websites=repo).found
