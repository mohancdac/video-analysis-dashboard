"""
Offline check of the enrichment job - no network: RDAP / crt.sh answers are faked.

    .venv/bin/python crawler_engine/collector/test_enrich.py
"""
import os
import sys
import tempfile
from datetime import datetime, timezone

TMP = tempfile.mkdtemp(prefix="enrich_test_")
os.environ.setdefault("COLLECTOR_DATABASE_URL", f"sqlite:///{TMP}/test.db")
os.environ["SIMILARITY_DATA_DIR"] = TMP
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from crawler_engine.collector import enrich  # noqa: E402
from crawler_engine.collector.models import (  # noqa: E402
    CrawlCapture, CrawlHost, DomainLookup, SessionLocal, ensure_tables
)

CALLS = []
CRTSH_FAILS = {"flaky.cc": 1}  # first crt.sh call answers 502, the retry succeeds


def fake_rdap(domain):
    CALLS.append(("rdap", domain))
    if domain == "pay.gateway.xyz":
        return 404, None  # subdomains are not registered domains
    return 200, {"ldhName": domain.upper(), "events": [{"eventAction": "registration", "eventDate": "2025-01-02"}]}


def fake_crtsh(domain):
    CALLS.append(("crtsh", domain))
    if CRTSH_FAILS.get(domain):
        CRTSH_FAILS[domain] -= 1
        return 502, None
    return 200, [{"id": 1, "name_value": f"{domain}\nwww.{domain}", "not_before": "2025-01-02T00:00:00"}]


def fake_certspotter(domain):
    CALLS.append(("certspotter", domain))
    return 200, [{"id": "9", "dns_names": [domain], "issuer": {"name": "CN=WE1"}}]


enrich.SOURCES.update(rdap=fake_rdap, crtsh=fake_crtsh, certspotter=fake_certspotter)
enrich.RETRY_WAITS_S = (0, 0)


def main():
    ensure_tables()
    db = SessionLocal()
    cap = CrawlCapture(capture_uid="t", started_at=datetime.now(timezone.utc), collector_version="t")
    db.add(cap)
    db.flush()
    for host in ("www.site-a.cc", "site-a.cc", "pay.gateway.xyz", "flaky.cc", "127.0.0.1"):
        db.add(CrawlHost(capture_id=cap.id, host=host, seen_at=datetime.now(timezone.utc)))
    db.commit()

    first = enrich.enrich()
    assert ("rdap", "site-a.cc") in CALLS and ("rdap", "www.site-a.cc") not in CALLS, "www. stripped"
    assert CALLS.count(("rdap", "site-a.cc")) == 1, "same domain looked up once"
    assert ("rdap", "pay.gateway.xyz") in CALLS and ("rdap", "gateway.xyz") in CALLS, "falls back to parent"
    assert ("crtsh", "gateway.xyz") in CALLS and ("crtsh", "pay.gateway.xyz") not in CALLS
    assert not [c for c in CALLS if c[1] == "127.0.0.1"], "IP hosts skipped"
    assert CALLS.count(("crtsh", "flaky.cc")) == 2, "502 retried"

    rows = {(r.domain, r.source): r for r in db.query(DomainLookup)}
    assert rows[("pay.gateway.xyz", "rdap")].status == "not_found"
    assert rows[("gateway.xyz", "rdap")].status == "ok"
    assert rows[("site-a.cc", "rdap")].payload["ldhName"] == "SITE-A.CC", "raw answer stored as-is"
    assert rows[("flaky.cc", "crtsh")].status == "ok" and rows[("flaky.cc", "crtsh")].payload[0]["id"] == 1
    assert rows[("gateway.xyz", "certspotter")].payload[0]["issuer"]["name"] == "CN=WE1", "second CT source"

    CALLS.clear()
    second = enrich.enrich()
    assert second == [] and CALLS == [], "fresh lookups are not repeated"

    enrich.enrich(max_age_days=0)  # everything is stale now: refreshed, history kept
    assert db.query(DomainLookup).filter_by(domain="site-a.cc", source="rdap").count() == 2
    db.close()
    print(f"OK: {len(first)} lookups, fresh ones skipped, refresh keeps history  (temp: {TMP})")


if __name__ == "__main__":
    main()
