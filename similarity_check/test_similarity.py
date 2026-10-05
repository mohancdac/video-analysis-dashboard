"""
Offline check of the similarity-check - fake crawls in a temp SQLite DB, no browser, no Postgres.

    .venv/bin/python similarity_check/test_similarity.py

alpha.com and beta.org (reached through the mirror beta-mirror.org) share a GTM container, an account
backend, 5 code files, a multi-brand pixel file and a title pattern; gamma.net shares nothing. Asserts the
website identity rules, the tiers, the seed-account filter, the TRON checksum, idempotency and the CLI.
"""
import io
import os
import sys
import tempfile
import uuid
from datetime import datetime, timezone

TMP = tempfile.mkdtemp(prefix="similarity_test_")
os.environ["COLLECTOR_DATABASE_URL"] = f"sqlite:///{TMP}/test.db"
os.environ["SIMILARITY_DATA_DIR"] = TMP
os.environ["SIMILARITY_SEED_CSV"] = os.path.join(TMP, "seed.csv")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from PIL import Image  # noqa: E402

from crawler_engine.collector.collector import _write_blob  # noqa: E402
from crawler_engine.collector.models import (  # noqa: E402
    CrawlBlob, CrawlCapture, CrawlHost, CrawlPage, CrawlRequest, SessionLocal, ensure_tables
)
from similarity_check import pipeline  # noqa: E402
from similarity_check.__main__ import main as cli  # noqa: E402
from similarity_check.extract import is_tron_address  # noqa: E402
from similarity_check.models import Alias, Site, SiteCapture, SiteLink, SiteValue, Value  # noqa: E402

SEED_EMAIL = "seed.tester@gmail.com"
REAL_TRON = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"   # USDT contract: valid checksum
FAKE_TRON = "TMhEdGwKcJrabNxxGQCqRBoJsW2RqkY11T"   # random game-catalogue ID: invalid checksum
NOW = datetime.now(timezone.utc)

with open(os.environ["SIMILARITY_SEED_CSV"], "w") as f:
    f.write("Name,Url,E-mail ID,Mobile Number,Password,OTP (Y/N),Captcha (Y/N),Username,\n"
            f"Alpha,https://alpha.com,{SEED_EMAIL},,not-read,No,No,seeduser01,\n")

ensure_tables()
s = SessionLocal()


def blob(data: bytes, ext: str, ct: str) -> str:
    sha, path, ext, enc, stored = _write_blob(data, ext)
    if not s.get(CrawlBlob, sha):
        s.add(CrawlBlob(sha256=sha, size=len(data), content_type=ct, ext=ext, path=path, encoding=enc,
                        stored_size=stored, first_seen_at=NOW))
    return sha


def jpeg(color) -> bytes:
    out = io.BytesIO()
    img = Image.new("RGB", (320, 200), color)
    for x in range(0, 320, 40):
        img.paste((255, 255, 255), (x, 0, x + 10, 100))
    img.save(out, "JPEG")
    return out.getvalue()


SHARED_BUNDLES = [f"/* platform chunk {i} */ console.log({i});".encode() * 50 for i in range(5)]
PIXEL_FILE = b"fbq('init','111111111111111');fbq('init','222222222222222');fbq('init','333333333333333');"


def crawl(domain, title, html, *, platform, shot_color, mirror=None, pages=True):
    cap = CrawlCapture(capture_uid=str(uuid.uuid4()), source="test", first_url=f"https://{mirror or domain}/",
                       started_at=NOW, finished_at=NOW, end_reason="finished", collector_version="test")
    s.add(cap)
    s.flush()
    if not pages:
        return cap.id
    home = f"https://www.{domain}/"
    s.add(CrawlPage(capture_id=cap.id, page_seq=0, phase_label="01_home", page_kind="home", page_url=home,
                    title=title, rendered_sha256=blob(html.encode(), "html", "text/html"),
                    screenshot_sha256=blob(jpeg(shot_color), "jpg", "image/jpeg"), seen_at=NOW,
                    window_globals=["appConfig", "k8x2m9q4z", "__PLATFORM__"], cookies=[{"name": "sess_lang"}]))

    def req(url, rtype, **kw):
        s.add(CrawlRequest(capture_id=cap.id, page_seq=0, page_url=kw.pop("page_url", home), request_url=url,
                           host=url.split("/")[2], method=kw.pop("method", "GET"), resource_type=rtype,
                           status=200, seen_at=NOW, **kw))

    req(home, "document", redirect_chain=[f"https://{mirror}/"] if mirror else None)
    req("https://www.googletagmanager.com/gtm.js?id=GTM-ABC1234" if platform else
        "https://www.googletagmanager.com/gtm.js?id=GTM-ZZZ9876", "script")
    if platform:
        for i, b in enumerate(SHARED_BUNDLES):
            req(f"https://www.{domain}/static/chunk{i}.js", "script", body_sha256=blob(b, "js", "text/javascript"))
        req(f"https://www.{domain}/static/pixels.js", "script", body_sha256=blob(PIXEL_FILE, "js", "text/javascript"))
        req(f"https://api.platformz.net/account/v2/books/{domain}/banners", "xhr", content_type="application/json",
            request_headers={"authorization": None, "accept": "*/*"},
            body_sha256=blob(f'{{"wallet":"{REAL_TRON}","id":"{FAKE_TRON}"}}'.encode(), "json", "application/json"))
        req("https://pay.gatewayx.io/checkout", "document", page_url=f"https://www.{domain}/wallet/deposit")
    s.add(CrawlHost(capture_id=cap.id, host=f"www.{domain}", server_ip="104.16.1.1", asn={"asn": "13335"},
                    tls={"sha256": uuid.uuid4().hex, "san": [domain, f"*.{domain}"]},
                    dns={"NS": [f"ns1.{domain}."]}, seen_at=NOW))
    return cap.id


PLATFORM_HTML = ('<html><body><div class="header-wrap"><a class="brand-logo" href="https://t.me/alphasupport">'
                 '</a><nav class="main-nav sport-tabs"></nav></div><p>mail ' + SEED_EMAIL + '</p>'
                 '<div class="game-grid casino-tile"></div></body></html>')
alpha = crawl("alpha.com", "Alpha Official Site | Online Casino & Sports", PLATFORM_HTML,
              platform=True, shot_color=(10, 40, 90))
beta = crawl("beta.org", "Beta Official Site | Online Casino & Sports", PLATFORM_HTML.replace("alpha", "beta"),
             platform=True, shot_color=(10, 40, 90), mirror="beta-mirror.org")
gamma = crawl("gamma.net", "Gamma - Lottery results today",
              '<html><body><section class="lotto-board results-list"></section></body></html>',
              platform=False, shot_color=(200, 30, 30))
empty = crawl("dead.example", "", "", platform=False, shot_color=(0, 0, 0), pages=False)
alpha_again = crawl("alpha.com", "Alpha Official Site | Online Casino & Sports", PLATFORM_HTML,
                    platform=True, shot_color=(10, 40, 90))
s.commit()

# --- run ---
new = pipeline.run(s)
assert [d for _, d in new] == ["alpha.com", "beta.org", "gamma.net", None, "alpha.com"], new
assert s.query(Site).count() == 3, "two crawls of alpha.com must be ONE website"
assert s.get(Alias, "beta-mirror.org").site_id == pipeline.find_site(s, "beta.org").id
assert pipeline.find_site(s, "https://beta-mirror.org/some/path").domain == "beta.org"
assert s.get(SiteCapture, empty).status == "empty"
assert pipeline.run(s) == [], "already processed crawls must not be processed again"

values = {(k, v) for k, v in s.query(Value.kind, Value.value)}
assert not any(SEED_EMAIL in v or "seeduser01" in v for _, v in values), "seed account leaked into values"
assert ("wallet", REAL_TRON) in values and ("wallet", FAKE_TRON) not in values
assert is_tron_address(REAL_TRON) and not is_tron_address(FAKE_TRON)
assert ("api", "GET /account/v2/books/{domain}/banners") in values
assert ("title", "official site | online casino & sports") in values
assert ("global", "k8x2m9q4z") not in values and ("global", "appConfig") in values
assert ("telegram", "alphasupport") in values
assert ("cashier_host", "gatewayx.io") in values
assert not any(k == "ip" for k, _ in values), "Cloudflare IPs are never evidence"
pixel_rows = s.query(SiteValue.sources).join(Value, Value.id == SiteValue.value_id).filter(Value.kind == "fbpixel")
assert all(any(x.startswith("multi:") for x in src) for (src,) in pixel_rows), "3 pixels in one file = platform"


def link(a, b):
    a, b = sorted([pipeline.find_site(s, a).id, pipeline.find_site(s, b).id])
    return s.get(SiteLink, (a, b))


ab = link("alpha.com", "beta.org")
kinds = {e["kind"] for e in ab.evidence}
assert ab.tier == "likely_same_operator", (ab.tier, ab.evidence)
assert {"gtm", "wallet", "cashier_host", "auth_host", "bundle", "platform_id", "api", "title", "shot"} <= kinds, kinds
assert "fbpixel" not in kinds, "platform-file IDs must not count as operator evidence"
assert ab.operator_score > 0.9 and ab.template_score > 0.9
for other in ("alpha.com", "beta.org"):
    ag = link(other, "gamma.net")
    assert ag.tier in ("none", "weak") and ag.operator_score == 0, (ag.tier, ag.evidence)
assert s.query(SiteLink).count() == 3, "every pair is stored"

# --- rebuild gives the same result; CLI runs ---
pipeline.rebuild(s)
assert link("alpha.com", "beta.org").tier == "likely_same_operator"
cli(["compare", "alpha.com"])
cli(["show", "beta-mirror.org"])
print(f"\nOK - similarity-check test passed ({TMP})")
