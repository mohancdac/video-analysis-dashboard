"""
Enrichment job - per-domain facts from public sources, written to the domain_lookup table.
Runs separately from crawls (never inside the crawl's time budget):

    .venv/bin/python -m crawler_engine.collector.enrich                     # every host seen in crawls, if stale
    .venv/bin/python -m crawler_engine.collector.enrich cricway.online x.cc  # specific domains

Sources (free, no API keys):
    rdap         rdap.org -> the registry's RDAP server: registrar, registrant (often masked), created/expiry dates
    crtsh        crt.sh certificate-transparency search: every certificate ever issued (history, incl. expired)
    certspotter  Cert Spotter (SSLMate): current certificates with issuer and key hashes (works when crt.sh is down)

Each answer is stored raw (JSON as received), like everything the collector keeps; the similarity-check
extracts fields from it. A lookup is repeated once the last successful one is older than
COLLECTOR_ENRICH_MAX_AGE_DAYS (default 30); failed ones are retried on the next run.
"""
import json
import logging
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from crawler_engine.collector import settings
from crawler_engine.collector.models import CrawlHost, DomainLookup, SessionLocal, ensure_tables

logger = logging.getLogger("crawler_engine.collector.enrich")

USER_AGENT = "similarity-collector-enrich/1.0"
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
RETRY_WAITS_S = (5, 15)  # crt.sh often answers 502/503 under load


def _get_json(url: str, accept: str = "application/json", timeout: float = 30):
    """(http_status, parsed JSON or None). 4xx/5xx come back as a status; network errors raise."""
    request = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ValueError("response larger than 20 MB")
            return response.status, json.loads(data or b"null")
    except urllib.error.HTTPError as e:
        return e.code, None


def lookup_rdap(domain: str):
    return _get_json(f"https://rdap.org/domain/{urllib.parse.quote(domain)}", accept="application/rdap+json")


def lookup_crtsh(domain: str):
    # crt.sh identity search: certificates naming the domain or any of its subdomains, expired ones included
    return _get_json(f"https://crt.sh/?q={urllib.parse.quote(domain)}&output=json", timeout=90)


def lookup_certspotter(domain: str, max_pages: int = 5):
    """Cert Spotter (SSLMate) issuances: current certificates for the domain + subdomains, with issuer and
    key hashes. Free without an API key (~100 queries/hour). Second CT source for when crt.sh is down."""
    results, after = [], None
    for _ in range(max_pages):
        query = {"domain": domain, "include_subdomains": "true", "expand": ["dns_names", "issuer"]}
        if after:
            query["after"] = after
        status, page = _get_json("https://api.certspotter.com/v1/issuances?" +
                                 urllib.parse.urlencode(query, doseq=True), timeout=60)
        if not 200 <= status < 300:
            return (status, None) if not results else (200, results)
        results += page or []
        if not page or len(page) < 100:  # last page
            break
        after = page[-1]["id"]
    return 200, results


SOURCES = {"rdap": lookup_rdap, "crtsh": lookup_crtsh, "certspotter": lookup_certspotter}


# Hosting platforms that give each customer its own subdomain (the public-suffix list's "private" part):
# qqwin's dkh4qpfpvxkb.cloudfront.net is ONE website, cloudfront.net itself is Amazon's. Never fall back
# to these, and their shared *.platform certificate is no evidence. similarity_check/extract.py reads it too.
SHARED_HOSTING_SUFFIXES = {
    "cloudfront.net", "github.io", "netlify.app", "vercel.app", "pages.dev", "workers.dev", "web.app",
    "firebaseapp.com", "herokuapp.com", "azurewebsites.net", "blogspot.com", "onrender.com", "amplifyapp.com",
    "radio.fm",  # <user>.radio.fm pages: au888.icu redirected through au88vn.radio.fm
}


def domain_candidates(host: str) -> list:
    """host -> domains to look up: minus "www.", then the last two labels if it is a deeper subdomain.
    ponytail: no public-suffix list, so e.g. "x.co.uk" falls back to "co.uk"; add tldextract if that matters."""
    host = (host or "").lower().rstrip(".")
    if not host or host == "localhost" or re.fullmatch(r"[\d.]+|[0-9a-f:]+", host):
        return []  # IP addresses and localhost have no RDAP / CT domain records
    host = host.removeprefix("www.")
    labels = host.split(".")
    parent = ".".join(labels[-2:])
    return [host] + ([parent] if len(labels) > 2 and parent not in SHARED_HOSTING_SUFFIXES else [])


def _fetch(source: str, domain: str):
    """(status, http_status, payload, error) with retries for temporary server errors."""
    for attempt, wait in enumerate((0,) + RETRY_WAITS_S):
        time.sleep(wait)
        try:
            http_status, payload = SOURCES[source](domain)
        except Exception as e:
            if attempt == len(RETRY_WAITS_S):
                return "error", None, None, str(e)[:500]
            continue
        if http_status == 404:
            return "not_found", http_status, payload, None
        if 200 <= http_status < 300:
            return "ok", http_status, payload, None
        if http_status < 500 and http_status != 429:
            return "error", http_status, payload, f"HTTP {http_status}"
    return "error", http_status, payload, f"HTTP {http_status} after {len(RETRY_WAITS_S) + 1} attempts"


def _fresh_status(db, domain: str, source: str, max_age_days: float):
    """Status ("ok" / "not_found") of a lookup newer than max_age_days, or None if one is needed."""
    since = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    row = db.query(DomainLookup.status).filter(
        DomainLookup.domain == domain, DomainLookup.source == source,
        DomainLookup.status.in_(("ok", "not_found")), DomainLookup.fetched_at >= since
    ).order_by(DomainLookup.fetched_at.desc()).first()
    return row[0] if row else None


def enrich(hosts=None, max_age_days: float = None) -> list:
    """Look up every given host (default: every distinct crawl_host.host) that has no fresh lookup.
    Returns [(domain, source, status)] for what was fetched now."""
    ensure_tables()
    max_age_days = settings.ENRICH_MAX_AGE_DAYS if max_age_days is None else max_age_days
    db = SessionLocal()
    done = []
    this_run = {}
    try:
        if hosts is None:
            hosts = sorted({h for (h,) in db.query(CrawlHost.host).distinct() if h})
        for host in hosts:
            candidates = domain_candidates(host)
            if not candidates:
                continue
            # RDAP decides which candidate is the registered domain; crt.sh then searches that one
            domain = candidates[0]
            for source in ("rdap", "crtsh", "certspotter"):
                for candidate in (candidates if source == "rdap" else [domain]):
                    status = this_run.get((candidate, source)) or _fresh_status(db, candidate, source, max_age_days)
                    if status is None:
                        status, http_status, payload, error = _fetch(source, candidate)
                        db.add(DomainLookup(domain=candidate, source=source, fetched_at=datetime.now(timezone.utc),
                                            status=status, http_status=http_status, payload=payload, error=error))
                        db.commit()
                        done.append((candidate, source, status))
                        this_run[(candidate, source)] = status  # www.x.cc and x.cc: one lookup per run
                        logger.info(f"[enrich] {source} {candidate}: {status}")
                    if status != "not_found":  # found (or failed): no need to try the parent domain
                        if source == "rdap":
                            domain = candidate
                        break
    finally:
        db.close()
    return done


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    results = enrich(sys.argv[1:] or None)
    print(f"{len(results)} lookups done:")
    for domain, source, status in results:
        print(f"  {source:6s} {domain:40s} {status}")
