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
    CrawlBlob, CrawlCapture, CrawlHost, CrawlPage, CrawlRequest, DomainLookup, SessionLocal, ensure_tables
)
from similarity_check import pipeline  # noqa: E402
from similarity_check.__main__ import main as cli  # noqa: E402
from similarity_check.extract import is_tron_address  # noqa: E402
from similarity_check.models import PREFIX, Alias, Site, SiteCapture, SiteLink, SiteValue, Value  # noqa: E402
from sqlalchemy import text  # noqa: E402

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


def crawl(domain, title, html, *, platform, shot_color, mirror=None, pages=True, own_js=None, api_body=None,
          first_url=None, scripts=(), favicon=None, task_id=None, finished=True, vendor_js=None, tls=None):
    cap = CrawlCapture(capture_uid=str(uuid.uuid4()), source="test", task_id=task_id,
                       first_url=first_url or f"https://{mirror or domain}/", started_at=NOW,
                       finished_at=NOW if finished else None, end_reason="finished", collector_version="test")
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
    if own_js:
        req(f"https://www.{domain}/static/app.js", "script", body_sha256=blob(own_js, "js", "text/javascript"))
    if vendor_js:
        req(f"https://www.{domain}/assets/5.0.0-sentry.Bb1.js", "script",
            body_sha256=blob(vendor_js, "js", "text/javascript"))
    for i, b in enumerate(scripts):
        req(f"https://www.{domain}/js/{i}.js", "script", body_sha256=blob(b, "js", "text/javascript"))
    if favicon:
        req(f"https://www.{domain}/favicon.ico", "site:favicon", body_sha256=blob(favicon, "ico", "image/x-icon"))
    if api_body:
        req(f"https://www.{domain}/api/config", "xhr", content_type="application/json",
            body_sha256=blob(api_body, "json", "application/json"))
    s.add(CrawlHost(capture_id=cap.id, host=f"www.{domain}", server_ip="104.16.1.1", asn={"asn": "13335"},
                    tls=tls or {"sha256": uuid.uuid4().hex, "san": [domain, f"*.{domain}"]},
                    dns={"NS": [f"ns1.{domain}."]}, seen_at=NOW))
    return cap.id


PLATFORM_HTML = ('<html><body><div class="header-wrap"><a class="brand-logo" href="https://t.me/alphasupport">'
                 '</a><nav class="main-nav sport-tabs"></nav></div><p>mail ' + SEED_EMAIL + '</p>'
                 '<div class="game-grid casino-tile"></div></body></html>')
# alpha's own code names beta.org (a mirror list) + a backup domain; this.data / e.next are code, not domains
ALPHA_JS = (b'var mirrors=["beta.org","alpha-backup.vip"];ym(12345678,"init",{});x=this.data||e.next;'
            b'window.__NEXT_DATA__={};fetch("//cdn.alpha-assets.com/x.json");t["user.name"]=1;')
# a library chunk (Sentry SDK) naming gamma.net and its own docs: never a mention
ALPHA_VENDOR_JS = b'var docs="libdocs-site.org",k="sdk.name",h="gamma.net";'
# a platform config listing every brand on the platform (gamma.net among 35): platform-wide, not one owner
PLATFORM_LIST = ('{"brands":[' + ",".join(f'"brand{i}.com"' for i in range(34)) + ',"gamma.net"]}').encode()
alpha = crawl("alpha.com", "Alpha Official Site | Online Casino & Sports", PLATFORM_HTML,
              platform=True, shot_color=(10, 40, 90), own_js=ALPHA_JS, task_id=101, vendor_js=ALPHA_VENDOR_JS)
beta = crawl("beta.org", "Beta Official Site | Online Casino & Sports", PLATFORM_HTML.replace("alpha", "beta"),
             platform=True, shot_color=(10, 40, 90), mirror="beta-mirror.org", api_body=PLATFORM_LIST)
# gamma.net was reached through a JavaScript redirect from gamma-old.net (no HTTP redirect_chain)
gamma = crawl("gamma.net", "Gamma - Lottery results today",
              '<html><body><section class="lotto-board results-list"></section></body></html>',
              platform=False, shot_color=(200, 30, 30), first_url="https://gamma-old.net/")
empty = crawl("dead.example", "", "", platform=False, shot_color=(0, 0, 0), pages=False)
# reached through a link shortener: bit.ly must never become an alias of alpha.com
alpha_again = crawl("alpha.com", "Alpha Official Site | Online Casino & Sports", PLATFORM_HTML,
                    platform=True, shot_color=(10, 40, 90), first_url="https://bit.ly/abc")
# gamma.net a month later, redesigned: its class names changed (set kinds: only the latest crawl counts)
gamma_again = crawl("gamma.net", "Gamma - Lottery results today",
                    '<html><body><section class="draw-panel winners-feed"></section></body></html>',
                    platform=False, shot_color=(200, 30, 30))
# one website on two domains, no redirect between them: same build, favicon, title + same GTM -> "mirror" tier
MIRROR_BUNDLES = [f"/* lucky build {i} */ run({i});".encode() * 40 for i in range(5)]
mirror1 = crawl("luckyone.com", "Luckyone Lucky Spins Casino Online", "<html><body></body></html>", platform=False,
                shot_color=(0, 120, 0), scripts=MIRROR_BUNDLES, favicon=b"ICO-lucky")
mirror2 = crawl("luckytwo.com", "Luckytwo Lucky Spins Casino Online", "<html><body></body></html>", platform=False,
                shot_color=(0, 120, 0), scripts=MIRROR_BUNDLES, favicon=b"ICO-lucky")
running = crawl("still.running", "", "", platform=False, shot_color=(0, 0, 0), pages=False, task_id=103,
                finished=False)
# a crawl of d123.cloudfront.net: a CDN shared by thousands, never a website (it named akamaized.net / beta-old.net)
cdn = crawl("cloudfront.net", "", "<html><body></body></html>", platform=False, shot_color=(0, 0, 0),
            own_js=b'var a="//x.akamaized.net/a.js",b="beta-old.net";')
# two casinos hosted ON CloudFront: two websites, and Amazon's shared *.cloudfront.net certificate links nothing
AMAZON_TLS = {"sha256": "aa" * 32, "san": ["*.cloudfront.net", "cloudfront.net"]}
qq1 = crawl("qq1.cloudfront.net", "QQ1 Slots", "<html><body></body></html>", platform=False,
            shot_color=(90, 0, 90), tls=AMAZON_TLS)
qq2 = crawl("qq2.cloudfront.net", "QQ2 Poker", "<html><body></body></html>", platform=False,
            shot_color=(0, 90, 90), tls=AMAZON_TLS)
# what enrich.py would have stored for beta.org: its certificate history (one shared-hosting cert to ignore)
PUBKEY = "ab" * 32
s.add(DomainLookup(domain="beta.org", source="certspotter", fetched_at=NOW, status="ok", payload=[
    {"dns_names": ["beta.org", "www.beta-old.net"], "cert_sha256": "cd" * 32, "pubkey_sha256": PUBKEY},
    {"dns_names": ["sni77.cloudflaressl.com", "beta.org", "gamma.net"], "cert_sha256": "ef" * 32}]))
s.add(DomainLookup(domain="beta.org", source="crtsh", fetched_at=NOW, status="ok", payload=[
    {"common_name": "beta.org", "name_value": "beta.org\n*.beta-promo.org"},
    {"common_name": "x.com", "name_value": "\n".join(f"site{i}.com" for i in range(25)) + "\ngamma.net"}]))
s.commit()

# --- run ---
new = pipeline.run(s)
assert [d for _, d in new] == ["alpha.com", "beta.org", "gamma.net", None, "alpha.com", "gamma.net",
                               "luckyone.com", "luckytwo.com", None, "qq1.cloudfront.net",
                               "qq2.cloudfront.net"], new
assert s.query(Site).count() == 7, "two crawls of alpha.com (and of gamma.net) must be ONE website each"
assert s.get(SiteCapture, cdn).status == "vendor" and pipeline.find_site(s, "cloudfront.net") is None
assert s.get(Alias, "gamma-old.net").site_id == pipeline.find_site(s, "gamma.net").id, "JavaScript redirect"
assert s.get(Alias, "bit.ly") is None, "a link shortener is never an alias"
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
# tlds.txt mentions, patterns.py IDs and tech, certificate history from enrich.py
assert {("mention", "beta.org"), ("mention", "alpha-backup.vip"), ("mention", "alpha-assets.com")} <= values
assert not any(k == "mention" and v.split(".")[0] in ("this", "e", "x") for k, v in values), "code is not a domain"
assert ("mention", "user.name") not in values, '"user.name" is a property name, not a domain'
assert ("mention", "libdocs-site.org") not in values and ("mention", "sdk.name") not in values, "library chunk"
assert ("yandex", "12345678") in values and ("tech", "next_js") in values
assert {("domain", "beta-old.net"), ("domain", "beta-promo.org"), ("pubkey", PUBKEY)} <= values
gamma_id = pipeline.find_site(s, "gamma.net").id
assert not s.query(SiteValue).join(Value, Value.id == SiteValue.value_id).filter(
    Value.kind == "domain", Value.value == "gamma.net", SiteValue.site_id != gamma_id).count(), "shared-hosting cert"
assert s.execute(text(f"SELECT count(*) FROM {PREFIX}site_parameters")).scalar() == s.query(SiteValue).count()
pixel_rows = s.query(SiteValue.sources).join(Value, Value.id == SiteValue.value_id).filter(Value.kind == "fbpixel")
assert all(any(x.startswith("multi:") for x in src) for (src,) in pixel_rows), "3 pixels in one file = platform"


# set kinds score only the latest crawl; the history stays in the DB
gamma_scored = {v for k, v in pipeline.site_values(s)[gamma_id] if k == "css_class"}
assert gamma_scored == {"draw-panel", "winners-feed"}, gamma_scored
assert ("css_class", "lotto-board") in values, "old values are kept, only not scored"


def link(a, b):
    a, b = sorted([pipeline.find_site(s, a).id, pipeline.find_site(s, b).id])
    return s.get(SiteLink, (a, b))


ab = link("alpha.com", "beta.org")
kinds = {e["kind"] for e in ab.evidence}
assert ab.tier == "likely_same_operator", (ab.tier, ab.evidence)
assert {"gtm", "wallet", "cashier_host", "auth_host", "bundle", "platform_id", "api", "title", "shot"} <= kinds, kinds
assert "fbpixel" not in kinds, "platform-file IDs must not count as operator evidence"
assert "mention" in kinds, "alpha's code names beta.org"
assert ab.operator_score > 0.9 and ab.template_score > 0.9
ag = link("alpha.com", "gamma.net")
assert ag.tier in ("none", "weak") and ag.operator_score == 0, (ag.tier, ag.evidence)
bg = link("beta.org", "gamma.net")  # beta's platform list names gamma.net: same software at most, never owner
assert bg.operator_score == 0 and any(e["kind"] == "platform_id" for e in bg.evidence), bg.evidence
assert s.query(SiteLink).count() == 21, "every pair is stored"
qq = link("qq1.cloudfront.net", "qq2.cloudfront.net")
assert not {e["kind"] for e in qq.evidence} & {"cert", "pubkey", "domain"}, ("Amazon's shared cert", qq.evidence)
from crawler_engine.collector.enrich import domain_candidates  # noqa: E402
assert domain_candidates("dkh4qpfpvxkb.cloudfront.net") == ["dkh4qpfpvxkb.cloudfront.net"], "never cloudfront.net"
# a public suffix or a shared host is never a website (com.in / io.in / radio.fm became sites and drew links)
from similarity_check.extract import reg_domain  # noqa: E402
for host, want in [("satsport247.com.in", "satsport247.com.in"), ("satsport247.io.in", "satsport247.io.in"),
                   ("au88vn.radio.fm", "au88vn.radio.fm"), ("www.x.gov.br", "x.gov.br"), ("a.b.co.ke", "b.co.ke"),
                   ("winadda.co.in", "winadda.co.in"), ("m.88funinr.com", "88funinr.com"), ("cdn.satsport.io", "satsport.io")]:
    assert reg_domain(host) == want, (host, reg_domain(host))
assert link("luckyone.com", "luckytwo.com").tier == "mirror", link("luckyone.com", "luckytwo.com").evidence
assert link("alpha.com", "beta.org").tier != "mirror", "no shared favicon: same owner, not one website"
# the same look with no owner clue is a white-label skin, not a mirror
from collections import Counter  # noqa: E402
from similarity_check.score import KINDS as KINDS_, score_pair as score_pair_  # noqa: E402
_vals, _ids = pipeline.site_values(s), [pipeline.find_site(s, d).id for d in ("luckyone.com", "luckytwo.com")]
_df = Counter(k for v in _vals.values() for k in v)
_look = [{kv: src for kv, src in _vals[i].items() if KINDS_[kv[0]][1] != "operator"} for i in _ids]
_skin = score_pair_(*_look, _df, len(_vals), {"luckyone.com"}, {"luckytwo.com"})
assert _skin[2] == "same_template" and _skin[1] == 0, _skin

# mention: only the other site's OWN domain/aliases count, and a mention alone is never "same owner"
from similarity_check.score import MENTION_ALONE_P, score_pair  # noqa: E402
cdn_named = score_pair({("mention", "akamaized.net"): {"x"}}, {("domain", "akamaized.net"): {"crtsh"}},
                       {}, 10, {"skyexch.biz"}, {"other.com"})
assert cdn_named[1] == 0, "a name from the other site's certificate history is not that site"
_, op, tier, _ = score_pair({("mention", "b.com"): {"x"}}, {}, {}, 10, {"a.com"}, {"b.com"})
assert op == MENTION_ALONE_P and tier == "possible_link", (op, tier)

# big family: 3 different owner IDs, each on 5 sites (rarity 0.6) -> still the same operator; 2 IDs are not enough
fam = {("ga", "G-1"): {"x"}, ("gtm", "GTM-1"): {"x"}, ("sentry", "s1"): {"x"}}
fam_df = {k: 5 for k in fam}
assert score_pair(fam, fam, fam_df, 50, {"a.com"}, {"b.com"})[2] == "likely_same_operator"
two = dict(list(fam.items())[:2])
assert score_pair(two, two, fam_df, 50, {"a.com"}, {"b.com"})[2] == "possible_link"

# one layer counts once (GTM + GA + Ads = one account holder); different layers add up
ids = {("gtm", "GTM-9"): {"x"}, ("ga", "G-9"): {"x"}, ("gads", "AW-9"): {"x"}}
assert score_pair(ids, ids, {k: 2 for k in ids}, 50, {"a.com"}, {"b.com"})[1] == 0.9
mixed = {("gtm", "GTM-9"): {"x"}, ("telegram", "t9"): {"x"}}
assert score_pair(mixed, mixed, {k: 2 for k in mixed}, 50, {"a.com"}, {"b.com"})[1] == 0.98  # 1 - 0.1 x 0.2
# owner IDs (UPI, wallet, contacts) keep full strength up to 20 sites; others fade after 3
upi = {("upi", "x@ybl"): {"x"}}
assert score_pair(upi, upi, {("upi", "x@ybl"): 10}, 50, {"a.com"}, {"b.com"})[1] == 1.0
gtm = {("gtm", "GTM-9"): {"x"}}
assert score_pair(gtm, gtm, {("gtm", "GTM-9"): 10}, 50, {"a.com"}, {"b.com"})[1] == 0.27  # 0.9 x 3/10

# --- the dashboard: report per crawl task, hook after a crawl ---
report = pipeline.task_report(101)
assert report["status"] == "ready" and report["site"]["domain"] == "alpha.com", report
top = report["similar"][0]
assert top["domain"] == "beta.org" and top["tier"] == "likely_same_operator" and top["evidence"], top
assert any(p["kind"] == "gtm" and p["group"] == "operator" for p in report["parameters"])
assert pipeline.task_report(102) == {"status": "no_capture"}
assert pipeline.task_report(103) == {"status": "crawling"}
import crawler_engine.collector.enrich as enrich_module  # noqa: E402
asked = []  # offline: pretend new lookups came back, and record what was asked
enrich_module.enrich = lambda hosts: asked.extend(hosts) or [("alpha.com", "crtsh", "ok")]
pipeline.on_crawl_finished(101)  # re-processes alpha's crawl with the (fake) new data
assert asked == ["alpha.com"], f"only the site's own domains, never GTM / platformz.net / gatewayx.io: {asked}"
from similarity_check.extract import own_domains, rejected_value  # noqa: E402
assert rejected_value("upi", "e7c8@y") and not rejected_value("upi", "shop.pay@ybl")
assert rejected_value("cashier_host", "sanity.io") and not rejected_value("cashier_host", "arbpay.vip")
assert rejected_value("telegram", "addlist") and not rejected_value("telegram", "stakecasino")
assert own_domains(s, [beta, gamma, cdn]) == {"beta.org", "beta-mirror.org", "gamma.net", "gamma-old.net"}
assert pipeline.task_report(101)["similar"][0]["domain"] == "beta.org"
enrich_module.enrich = lambda hosts: 1 / 0
pipeline.on_crawl_finished(101)  # must log, never raise

# --- user confirms the mirror: merged into one website; survives a rebuild ---
pipeline.confirm_alias(s, "luckytwo.com", "luckyone.com")
assert s.query(Site).count() == 6 and s.get(Alias, "luckytwo.com").reason == "manual"
pipeline.rebuild(s)
assert s.get(Alias, "luckytwo.com").reason == "manual", "manual aliases survive a rebuild"
assert pipeline.find_site(s, "luckytwo.com").domain == "luckyone.com"

# --- rebuild gives the same result; CLI runs ---
assert link("alpha.com", "beta.org").tier == "likely_same_operator"
cli(["compare", "alpha.com"])
cli(["show", "beta-mirror.org"])
print(f"\nOK - similarity-check test passed ({TMP})")


from similarity_check.extract import _api_path  # noqa: E402


def test_api_path_drops_proxy_prefix_before_webapi():
    assert _api_path("POST", "https://x.bingo/dkh/api/webapi/Login", "x") == "POST /api/webapi/Login"
    assert _api_path("POST", "https://y.com/api/webapi/Login", "y") == "POST /api/webapi/Login"
    assert _api_path("GET", "https://z.com/hall/api/active/category", "z") == "GET /hall/api/active/category"
