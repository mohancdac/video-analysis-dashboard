"""
DB glue: finished crawls -> websites + values (features schema) -> every pair scored (site_link).
Only reads the collector's crawl_* tables.
"""
import os
from collections import Counter
from itertools import combinations

from sqlalchemy import or_, tuple_

from crawler_engine.collector.models import CrawlCapture
from similarity_check import extract as ex
from similarity_check.models import Alias, Site, SiteCapture, SiteLink, SiteValue, Value, ensure_tables, utcnow
from similarity_check.score import TIER_ORDER, score_pair

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED_CSV = os.environ.get("SIMILARITY_SEED_CSV", os.path.join(REPO_DIR, "rules", "seed_accounts.csv"))


def _site_for(session, domain: str, aliases) -> Site:
    """Website identity: an alias or the registrable domain - never fuzzy URL matching."""
    alias = session.get(Alias, domain)
    site = session.get(Site, alias.site_id) if alias else session.query(Site).filter_by(domain=domain).first()
    if site is None:
        site = Site(domain=domain)
        session.add(site)
        session.flush()
    for a in aliases:  # domains that redirected into this site (skipped if already a website of its own)
        if session.get(Alias, a) is None and session.query(Site).filter_by(domain=a).first() is None:
            session.add(Alias(domain=a, site_id=site.id, reason="redirect"))
    return site


def _store_values(session, site: Site, capture_id: int, values: dict):
    keys = list(values)
    ids = {}
    for i in range(0, len(keys), 500):
        chunk = keys[i:i + 500]
        ids.update({(v.kind, v.value): v.id for v in
                    session.query(Value).filter(tuple_(Value.kind, Value.value).in_(chunk))})
    for k in keys:
        if k not in ids:
            v = Value(kind=k[0], value=k[1])
            session.add(v)
            session.flush()
            ids[k] = v.id
    existing = {sv.value_id: sv for sv in session.query(SiteValue).filter_by(site_id=site.id)}
    now = utcnow()
    for k, sources in values.items():
        sv = existing.get(ids[k])
        if sv is None:
            session.add(SiteValue(site_id=site.id, value_id=ids[k], first_seen_at=now, last_seen_at=now,
                                  last_capture_id=capture_id, sources=sorted(sources) or None))
        else:
            sv.last_seen_at, sv.last_capture_id = now, capture_id
            if sources:
                sv.sources = sorted(set(sv.sources or []) | sources)[:5]


def process_new(session) -> list:
    """Fold every finished, not yet processed crawl into its website. -> [(capture_id, domain or None)]"""
    ensure_tables()
    seed = ex.load_seed_tokens(SEED_CSV)
    done = {c for (c,) in session.query(SiteCapture.capture_id)}
    out = []
    for cap in session.query(CrawlCapture).filter(CrawlCapture.finished_at.isnot(None)).order_by(CrawlCapture.id):
        if cap.id in done:
            continue
        result = ex.extract(session, cap.id, seed)
        if result is None:
            session.add(SiteCapture(capture_id=cap.id, status="empty", extractor_version=ex.EXTRACTOR_VERSION))
            session.commit()
            out.append((cap.id, None))
            continue
        site = _site_for(session, result["domain"], result["aliases"])
        site.title = result["title"] or site.title
        site.last_seen_at = utcnow()
        _store_values(session, site, cap.id, result["values"])
        session.add(SiteCapture(capture_id=cap.id, site_id=site.id, status="ok",
                                extractor_version=ex.EXTRACTOR_VERSION))
        session.commit()
        out.append((cap.id, site.domain))
    return out


def site_values(session) -> dict:
    """{site_id: {(kind, value): set(sources)}}"""
    out = {}
    for site_id, kind, value, sources in session.query(SiteValue.site_id, Value.kind, Value.value, SiteValue.sources) \
            .join(Value, Value.id == SiteValue.value_id):
        out.setdefault(site_id, {})[(kind, value)] = set(sources or ())
    return out


def rescore(session) -> int:
    """Score EVERY pair again (rarity changes as websites are added) and store all of them.
    ponytail: all pairs, O(n^2) - fine to a few thousand sites; past that, score only pairs that share
    a value (inverted index on site_value) plus LSH bands for the fuzzy hashes."""
    ensure_tables()
    sites = site_values(session)
    df = Counter(k for values in sites.values() for k in values)
    session.query(SiteLink).delete()
    now = utcnow()
    for a, b in combinations(sorted(sites), 2):
        tpl, op, tier, evidence = score_pair(sites[a], sites[b], df, len(sites))
        session.add(SiteLink(site_a=a, site_b=b, template_score=tpl, operator_score=op, tier=tier,
                             evidence=evidence, scored_at=now))
    session.commit()
    return len(sites)


def run(session) -> list:
    new = process_new(session)
    if any(domain for _, domain in new) or not session.query(SiteLink).first():
        rescore(session)
    return new


def rebuild(session):
    """Throw away everything derived and redo it from the collector's data (e.g. after rules change)."""
    ensure_tables()
    for table in (SiteLink, SiteValue, Value, SiteCapture, Alias, Site):
        session.query(table).delete()
    session.commit()
    return run(session)


def find_site(session, domain: str):
    domain = ex.reg_domain(domain.split("//")[-1].split("/")[0])
    alias = session.get(Alias, domain)
    return session.get(Site, alias.site_id) if alias else session.query(Site).filter_by(domain=domain).first()


def links(session, site: Site = None, min_tier: str = "same_template"):
    """Scored pairs at or above min_tier, strongest first. -> [(SiteLink, other/site_a Site, site_b Site)]"""
    q = session.query(SiteLink).filter(SiteLink.tier.in_(TIER_ORDER[:TIER_ORDER.index(min_tier) + 1]))
    if site:
        q = q.filter(or_(SiteLink.site_a == site.id, SiteLink.site_b == site.id))
    rows = sorted(q, key=lambda l: (TIER_ORDER.index(l.tier), -max(l.operator_score, l.template_score)))
    return [(l, session.get(Site, l.site_a), session.get(Site, l.site_b)) for l in rows]
