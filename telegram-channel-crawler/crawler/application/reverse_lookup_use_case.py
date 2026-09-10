"""Reverse lookup: from a website to the channels that promoted it.

Every other view in the app runs forwards — pick a channel, see what it links to. This runs
backwards, which is the direction an analyst is usually handed a lead in: a domain arrives
from a complaint, a seizure notice or another agency, and the question is who was pushing it.

Guarded, and **analyst-permitted** — this is the job. The guard is here rather than only on
the navigation entry for the usual reason: `WebsiteLookupRepository` stays importable, and a
future export script or notebook that calls it would otherwise never be asked.

It is also *audited*, which is unusual for a read and deliberate. The output is an evidence
CSV that gets handed on, so "who asked which site, when, and how many channels came back" is
part of the record. `matched_domains` is included in the entry because a subdomain match can
widen a query considerably, and a reviewer looking at an old export needs to see what the
lookup actually covered rather than only what was typed.
"""

from dataclasses import dataclass

from crawler.domain.extraction.website_query import (
    WebsiteQueryError,
    normalize_host,
    parse_website_query,
    similar_hosts,
)
from crawler.domain.policy.permissions import Action, require

#: How many candidate URLs to pull before the pure rule filters them. `default` holds ~100k
#: URLs, so the SQL narrowing needs a ceiling; a site with more than this many distinct URLs
#: in one run is a redirector or a CDN, and the channel list — which is not capped — is the
#: answer being asked for either way.
URL_CANDIDATE_LIMIT = 5000


@dataclass(frozen=True)
class WebsiteLookup:
    """What a reverse lookup found. Read-only, so a view cannot reshape the evidence."""

    query: object
    #: Stored hosts that matched, exactly as spelled in the database.
    matched_domains: tuple = ()
    #: One row per promoting channel, highest risk first.
    channels: tuple = ()
    #: Distinct full URLs seen for those hosts, most-mentioned first.
    urls: tuple = ()
    #: Stored liveness verdicts, keyed by host.
    statuses: dict = None
    #: How many stored hosts were considered — the denominator behind "no matches".
    domains_searched: int = 0
    #: True when the URL candidate ceiling was reached and the URL list is partial.
    urls_truncated: bool = False
    #: Near-miss hosts, populated only when nothing matched. See `similar_hosts`.
    suggestions: tuple = ()

    @property
    def found(self):
        return bool(self.channels)

    @property
    def total_mentions(self):
        return sum(int(c.get("mentions") or 0) for c in self.channels)

    @property
    def channel_ids(self):
        return tuple(c["channel_id"] for c in self.channels)


def lookup_website(actor, run, text, *, websites, include_subdomains=True,
                   with_urls=True, audit=None):
    """Channels in `run` that promoted the website in `text`.

    Raises `WebsiteQueryError` when the text is not a usable website — that is an input
    problem with a message worth showing, not an empty result. Raises `NotAuthorized` before
    reading anything.

    A website that is absent from the run returns a `WebsiteLookup` with no channels rather
    than an error: "we crawled 2031 channels and none of them mentioned this" is a finding.
    """
    require(actor, Action.WEBSITE_REVERSE_LOOKUP)

    query = parse_website_query(text, include_subdomains=include_subdomains)

    stored = websites.all_domains()
    matched = [(domain_id, domain) for domain_id, domain in stored if query.matches(domain)]

    channels = websites.channels_promoting([domain_id for domain_id, _ in matched])

    urls, truncated = (), False
    if with_urls and matched:
        candidates = websites.candidate_urls(query.hosts, limit=URL_CANDIDATE_LIMIT)
        truncated = len(candidates) >= URL_CANDIDATE_LIMIT
        # The SQL narrowing is a substring match, so it also catches the query host sitting
        # in someone else's path (`redirect?to=…`). Confirm each candidate against the host
        # rule, which is the only thing allowed to decide.
        confirmed = [url_id for url_id, url in candidates
                     if query.matches(normalize_host(url))]
        urls = tuple(websites.url_usage(confirmed))

    matched_domains = tuple(domain for _, domain in matched)
    statuses = websites.probe_results(matched_domains) if matched_domains else {}
    # Only computed on a miss: on a hit it is noise, and it walks the domain list again.
    suggestions = () if matched else tuple(
        similar_hosts(query, [domain for _, domain in stored]))

    result = WebsiteLookup(
        query=query,
        matched_domains=matched_domains,
        channels=tuple(channels),
        urls=urls,
        statuses=statuses,
        domains_searched=len(stored),
        urls_truncated=truncated,
        suggestions=suggestions,
    )

    if audit is not None:
        audit.record(actor, Action.WEBSITE_REVERSE_LOOKUP, outcome="ok", run=run,
                     target_platform="website", target_key=query.host,
                     detail={"query": query.raw,
                             "host": query.host,
                             "include_subdomains": query.include_subdomains,
                             "matched_domains": list(matched_domains),
                             "channels": len(result.channels),
                             "mentions": result.total_mentions,
                             "urls": len(result.urls),
                             "domains_searched": result.domains_searched})
    return result


__all__ = ["URL_CANDIDATE_LIMIT", "WebsiteLookup", "WebsiteQueryError", "lookup_website"]
