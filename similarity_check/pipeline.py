"""
DB glue: finished crawls -> websites + values (features schema) -> every pair scored (site_link).
Only reads the collector's crawl_* tables.
"""
import logging
import os
import threading
from collections import Counter
from itertools import combinations

from sqlalchemy import func, or_, tuple_

from crawler_engine.collector.models import CrawlCapture
from similarity_check import extract as ex
from similarity_check.models import (
    Alias, SessionLocal, Site, SiteCapture, SiteLink, SiteValue, Value, ensure_tables, utcnow
)
from similarity_check.score import KINDS, TIER_ORDER, score_pair

logger = logging.getLogger("similarity_check")
# One pipeline run at a time per process (the dashboard can finish two crawls at once).
# ponytail: process-local; running `watch` next to the dashboard hook can still overlap - use one or the other.
RUN_LOCK = threading.Lock()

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


def enrich_pending(session) -> int:
    """Run the collector's enrich.py (RDAP / certificate transparency, network calls) for the hosts of
    finished crawls not processed yet, so their certificate history is there when they are extracted.
    Only `watch` and `run --enrich` call this; plain `run` and the tests stay offline."""
    from crawler_engine.collector.enrich import enrich
    ensure_tables()
    done = {c for (c,) in session.query(SiteCapture.capture_id)}
    pending = [c for (c,) in session.query(CrawlCapture.id).filter(CrawlCapture.finished_at.isnot(None))
               if c not in done]
    hosts = sorted(ex.own_domains(session, pending))
    return len(enrich(hosts)) if hosts else 0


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
        if result is None or result["domain"] in ex.VENDOR_DOMAINS:
            # a CDN / cloud domain (e.g. a crawl of x.cloudfront.net) is shared by thousands: never a website
            session.add(SiteCapture(capture_id=cap.id, status="empty" if result is None else "vendor",
                                    extractor_version=ex.EXTRACTOR_VERSION))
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


# "set" kinds (API paths, class names, hosts...) describe the site as it is NOW: after a redesign, old and
# new values would pile up and dilute every overlap. Owner clues (IDs, wallets, certs) keep their history.
LATEST_ONLY = {k for k, (_, _, _, mode) in KINDS.items() if mode == "set"}


def site_values(session) -> dict:
    """{site_id: {(kind, value): set(sources)}} - set kinds only from each site's latest crawl."""
    latest = dict(session.query(SiteCapture.site_id, func.max(SiteCapture.capture_id))
                  .filter(SiteCapture.status == "ok").group_by(SiteCapture.site_id))
    out = {}
    for site_id, kind, value, sources, last in session.query(
            SiteValue.site_id, Value.kind, Value.value, SiteValue.sources, SiteValue.last_capture_id) \
            .join(Value, Value.id == SiteValue.value_id):
        if (kind in LATEST_ONLY and last != latest.get(site_id)) or ex.rejected_value(kind, value):
            continue
        out.setdefault(site_id, {})[(kind, value)] = set(sources or ())
    return out


def rescore(session) -> int:
    """Score EVERY pair again (rarity changes as websites are added) and store all of them.
    ponytail: all pairs, O(n^2) - fine to a few thousand sites; past that, score only pairs that share
    a value (inverted index on site_value) plus LSH bands for the fuzzy hashes."""
    ensure_tables()
    sites = site_values(session)
    df = Counter(k for values in sites.values() for k in values)
    own = {site_id: {domain} for site_id, domain in session.query(Site.id, Site.domain)}
    for alias, site_id in session.query(Alias.domain, Alias.site_id):
        own.setdefault(site_id, set()).add(alias)
    session.query(SiteLink).delete()
    now = utcnow()
    for a, b in combinations(sorted(sites), 2):
        tpl, op, tier, evidence = score_pair(sites[a], sites[b], df, len(sites), own.get(a, set()), own.get(b, set()))
        session.add(SiteLink(site_a=a, site_b=b, template_score=tpl, operator_score=op, tier=tier,
                             evidence=evidence, scored_at=now))
    session.commit()
    return len(sites)


def run(session) -> list:
    new = process_new(session)
    if any(domain for _, domain in new) or not session.query(SiteLink).first():
        rescore(session)
    return new


def rebuild(session, manual=()):
    """Throw away everything derived and redo it from the collector's data (e.g. after rules change).
    Aliases confirmed by the user (reason "manual") survive; `manual` adds more: [(alias_domain, site_domain)]."""
    ensure_tables()
    keep = [(a.domain, session.get(Site, a.site_id).domain) for a in session.query(Alias).filter_by(reason="manual")]
    keep += [(ex.reg_domain(a), ex.reg_domain(d)) for a, d in manual]
    for table in (SiteLink, SiteValue, Value, SiteCapture, Alias, Site):
        session.query(table).delete()
    session.commit()
    for alias, domain in dict(keep).items():
        site = session.query(Site).filter_by(domain=domain).first() or Site(domain=domain)
        session.add(site)
        session.flush()
        session.add(Alias(domain=alias, site_id=site.id, reason="manual"))
    session.commit()
    return run(session)


def confirm_alias(session, alias_domain: str, site_domain: str):
    """The user confirmed a `mirror` pair: alias_domain IS site_domain. Rebuilds so both websites' crawls
    are merged into one. Undo: delete the alias row (reason "manual") and rebuild."""
    return rebuild(session, manual=[(alias_domain, site_domain)])


def _task_captures(session, task_id: int) -> list:
    return [c for (c,) in session.query(CrawlCapture.id).filter(CrawlCapture.task_id == task_id)]


def on_crawl_finished(task_id: int):
    """Called by the dashboard (api.py) in a background thread right after a crawl: score the new crawl
    against every website in the DB, then look up its certificate history online (enrich.py) and, if
    anything new came back, process the crawl again with it. Never raises: the crawl's other
    processing must not depend on this."""
    s = SessionLocal()
    try:
        with RUN_LOCK:
            run(s)
        captures = _task_captures(s, task_id)
        hosts = sorted(ex.own_domains(s, captures))
        if not hosts:
            return
        from crawler_engine.collector.enrich import enrich
        if enrich(hosts):
            with RUN_LOCK:
                s.query(SiteCapture).filter(SiteCapture.capture_id.in_(captures)).delete()
                s.commit()
                run(s)
    except Exception:
        logger.exception(f"similarity check for task {task_id} failed")
    finally:
        s.close()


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


def task_report(task_id: int, max_values: int = 50) -> dict:
    """What the dashboard shows for one crawl task: its website, the similar websites (with both scores and
    the evidence) and its parameters. status: no_capture (collector off / crawl not started) / crawling /
    pending (similarity check still running) / empty (no page loaded) / ready."""
    s = SessionLocal()
    try:
        ensure_tables()
        cap = s.query(CrawlCapture).filter(CrawlCapture.task_id == task_id).order_by(CrawlCapture.id.desc()).first()
        if cap is None:
            return {"status": "no_capture"}
        if cap.finished_at is None:
            return {"status": "crawling"}
        sc = s.get(SiteCapture, cap.id)
        if sc is None:
            return {"status": "pending"}
        if sc.status != "ok":
            return {"status": "empty"}
        site = s.get(Site, sc.site_id)
        similar = []
        for link, a, b in links(s, site, "weak"):
            other = b if a.id == site.id else a
            similar.append({"domain": other.domain, "title": other.title, "tier": link.tier,
                            "operator_score": link.operator_score, "template_score": link.template_score,
                            "evidence": link.evidence})
        by_kind = {}
        for kind, value, sources in s.query(Value.kind, Value.value, SiteValue.sources) \
                .join(SiteValue, SiteValue.value_id == Value.id).filter(SiteValue.site_id == site.id):
            by_kind.setdefault(kind, []).append(
                {"value": value, "platform": any(str(x).startswith("multi:") for x in sources or ())})
        parameters = []
        for kind in sorted(by_kind, key=lambda k: list(KINDS).index(k) if k in KINDS else 99):
            weight, group, layer, _ = KINDS.get(kind, (0, "template", "other", "set"))
            values = sorted(by_kind[kind], key=lambda v: v["value"])
            parameters.append({"kind": kind, "group": group, "layer": layer, "weight": weight,
                               "count": len(values), "values": values[:max_values]})

        # Build neighborhood graph (target site + similar sites + cross links between them)
        neighborhood_sites = {site.id: site}
        for link, a, b in links(s, site, "weak"):
            other = b if a.id == site.id else a
            neighborhood_sites[other.id] = other

        graph_nodes = []
        for s_id, s_obj in neighborhood_sites.items():
            is_target = (s_id == site.id)
            node_tier = "target" if is_target else "weak"
            node_op = 0.0
            node_tmpl = 0.0
            if not is_target:
                for sim in similar:
                    if sim["domain"] == s_obj.domain:
                        node_tier = sim["tier"]
                        node_op = sim["operator_score"]
                        node_tmpl = sim["template_score"]
                        break
            graph_nodes.append({
                "id": s_obj.domain,
                "domain": s_obj.domain,
                "title": s_obj.title or "",
                "is_target": is_target,
                "tier": node_tier,
                "operator_score": node_op,
                "template_score": node_tmpl,
            })

        graph_edges = []
        if len(neighborhood_sites) > 1:
            site_ids = list(neighborhood_sites.keys())
            cross_links = s.query(SiteLink).filter(
                SiteLink.site_a.in_(site_ids),
                SiteLink.site_b.in_(site_ids),
                SiteLink.tier.in_(TIER_ORDER[:TIER_ORDER.index("weak") + 1])
            ).all()
            for cl in cross_links:
                sa = neighborhood_sites.get(cl.site_a)
                sb = neighborhood_sites.get(cl.site_b)
                if sa and sb:
                    graph_edges.append({
                        "source": sa.domain,
                        "target": sb.domain,
                        "tier": cl.tier,
                        "operator_score": cl.operator_score,
                        "template_score": cl.template_score,
                        "evidence": cl.evidence[:15] if cl.evidence else []
                    })

        return {"status": "ready",
                "site": {"domain": site.domain, "title": site.title,
                         "aliases": [a.domain for a in s.query(Alias).filter_by(site_id=site.id)]},
                "sites_in_db": s.query(Site).count(),
                "similar": similar,
                "parameters": parameters,
                "graph": {
                    "nodes": graph_nodes,
                    "edges": graph_edges
                }}
    finally:
        s.close()
