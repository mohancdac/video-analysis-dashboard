"""
Standalone collector check - no crawler, seed accounts, solvers or Postgres needed.

    .venv/bin/python crawler_engine/collector/test_collector.py

Serves local pages + a WebSocket and runs four browser sessions against SQLite in a temp dir:
  1. full crawl: popup tab, drawer opened by click, API polling, ... -> finish(extra=...)
  2. no task_id, context.close() WITHOUT finish()           -> plugin saves itself
  3. flood: a page whose DOM changes every 100 ms            -> page-change capture stays bounded
  4. failure: the page-change check always throws            -> crawl unaffected, error recorded
Then asserts every capture path, the shared (gzip) blob store, and that no secret leaked.
(Set COLLECTOR_DATABASE_URL beforehand to run it against a throwaway Postgres DB instead.)
"""
import asyncio
import base64
import gzip
import hashlib
import json
import logging
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TMP = tempfile.mkdtemp(prefix="collector_test_")
os.environ.setdefault("COLLECTOR_DATABASE_URL", f"sqlite:///{TMP}/test.db")
os.environ["SIMILARITY_DATA_DIR"] = TMP
os.environ["COLLECTOR_ENABLED"] = "1"
os.environ["COLLECTOR_EXTERNAL_LOOKUPS"] = "0"
os.environ["COLLECTOR_BODY_TIMEOUT_S"] = "2"
os.environ["COLLECTOR_HOME_CLEAN_DELAY_S"] = "1"
os.environ["COLLECTOR_FLUSH_INTERVAL_S"] = "1"
os.environ["COLLECTOR_MAX_IMAGE_MB"] = "0.01"   # 10 KB, so /big.png is "too_large"
os.environ["COLLECTOR_DOM_POLL_S"] = "0.5"
os.environ["COLLECTOR_DOM_MIN_GAP_S"] = "1"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from playwright.async_api import async_playwright  # noqa: E402
from websockets.asyncio.server import serve  # noqa: E402
import crawler_engine.collector.collector as collector_module  # noqa: E402
from crawler_engine.collector import attach, read_blob, Collector  # noqa: E402
from crawler_engine.collector.models import (  # noqa: E402
    CrawlCapture, CrawlBlob, CrawlHost, CrawlRequest, CrawlPage, CrawlWsFrame, CrawlExtra, SessionLocal
)

PASSWORD = "hunter2-seed-password"
COOKIE_SECRET = "SESSIONSECRET123"
TOKEN = "BEARERSECRET999"
SECRETS = (PASSWORD, COOKIE_SECRET, TOKEN)
APK = b"PK\x03\x04fake-apk-bytes" * 100
FLOOD_SECONDS = 7
INLINE_IMG = b"\x89PNG-inline-logo" + bytes(range(256)) * 24  # ~6 KB, inlined as base64 in every page
INLINE_B64 = base64.b64encode(INLINE_IMG).decode()

PAGE = """<!doctype html><html><head><title>{title}</title>
<link rel="stylesheet" href="/style.css"><link rel="manifest" href="/site.webmanifest">
<link rel="icon" href="/fav.png"><script src="/app.js"></script></head>
<body><h1>{title}</h1><img src="/logo.png"><img src="/big.png"><input id="pw" type="password">
<img alt="inline" src="data:image/png;base64,{inline}">
<a id="apk" href="/app.apk" download>Download</a>
<button id="drawer" onclick="openDrawer()">Support</button>
<p>Welcome to the Kit gaming platform, we will serve you wholeheartedly.</p>
<script>
function openDrawer() {{  // like a VIP/support drawer: big DOM change, URL unchanged
  const d = document.createElement('div');
  d.innerHTML = '<a href="https://t.me/kitsupport">Telegram</a><a href="https://wa.me/911234567890">WhatsApp</a>'
    + '<ul>' + '<li>Contact our 24x7 customer service team for deposits and withdrawals</li>'.repeat(60) + '</ul>';
  document.body.appendChild(d);
}}
</script></body></html>"""

FLOOD = """<!doctype html><html><head><title>Flood</title></head><body><div id="t"></div><script>
let on = false;  // a live-odds style ticker: 120 rows appear/disappear every 100 ms
setInterval(() => {{ on = !on; document.getElementById('t').innerHTML =
  on ? '<span>odds 1.5 / 2.1 / 3.4 for the next match today</span>'.repeat(120) : ''; }}, 100);
</script></body></html>"""

FILES = {
    "/": (404, "text/html", PAGE.format(title="Home", inline=INLINE_B64)),  # SPA home served as 404
    "/page2": (200, "text/html", PAGE.format(title="Page Two", inline=INLINE_B64)),
    "/wallet/recharge": (200, "text/html", PAGE.format(title="Cashier", inline=INLINE_B64)),
    "/flood": (200, "text/html", FLOOD.format()),
    "/app.js": (200, "application/javascript", "window.APP_BUILD = 'kit-v1';\n//# sourceMappingURL=app.js.map"),
    "/app.js.map": (200, "application/json", '{"version":3,"sources":["src/kit/App.vue"]}'),
    "/style.css": (200, "text/css", "h1 { color: #c00 }"),
    "/api/config": (200, "application/json", '{"tenant": "t-42"}'),
    "/api/noct": (200, "", '{"brandId": "b-7"}'),      # no content-type at all
    "/api/unread": (200, "application/json", '{"operatorId": "op-9"}'),
    "/robots.txt": (200, "text/plain", "User-agent: *\nDisallow: /admin"),
    "/sitemap.xml": (200, "text/html", "<html><body>SPA fallback page</body></html>"),  # soft 404
    "/.well-known/assetlinks.json": (200, "application/json", '[{"target":{"package_name":"com.kit.app"}}]'),
    "/site.webmanifest": (200, "application/manifest+json", '{"name": "Kit"}'),
    "/fav.png": (200, "image/png", b"\x89PNG-fake-favicon"),
    "/logo.png": (200, "image/png", b"\x89PNG-logo" * 10),
    "/big.png": (200, "image/png", b"\x89PNG" + b"x" * 20000),
    "/font.woff2": (200, "font/woff2", b"FONTBYTES"),
    "/app.apk": (200, "application/vnd.android.package-archive", APK),
}
RANK_CALLS = [0]  # /api/rank returns a different body on every call (like a polling endpoint)
FLUSH_FAILURES = []  # any "DB flush failed" warning fails the test (SQLite is lenient, Postgres is not)


class _FlushFailureWatch(logging.Handler):
    def emit(self, record):
        if "flush failed" in record.getMessage():
            FLUSH_FAILURES.append(record.getMessage()[:300])


logging.getLogger("crawler_engine.collector").addHandler(_FlushFailureWatch(level=logging.WARNING))


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "test-kit/1.0", ""

    def _send(self, status, ctype, body, extra=()):
        data = body.encode("latin-1") if isinstance(body, str) else body
        self.send_response(status)
        if ctype:
            self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'self' 'unsafe-inline' cdn.example.com; connect-src 'self' ws:")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/go":
            self.send_response(302)
            self.send_header("Location", "/page2")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif path == "/api/rank":
            RANK_CALLS[0] += 1
            self._send(200, "application/json", json.dumps({"rank": RANK_CALLS[0], "list": ["a", "b"]}))
        elif path in FILES:
            extra = [("Set-Cookie", f"session={COOKIE_SECRET}; Path=/")] if path == "/" else []
            if path == "/app.apk":
                extra = [("Content-Disposition", 'attachment; filename="kit.apk"')]
            self._send(*FILES[path], extra=extra)
        else:
            self._send(404, "text/plain", "nope")

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._send(200, "application/json", '{"ok": true}')

    def log_message(self, *a):
        pass


async def ws_handler(ws):
    await ws.send('{"tenantId": "t-42", "odds": [1.5, 2.1]}')
    async for _ in ws:
        pass


async def session_full(browser, base, ws_port):
    """A full crawl: attached BEFORE the first page; finish() is called."""
    context = await browser.new_context(viewport={"width": 1920, "height": 1080})
    c = await attach(context, task_id=1)
    assert c is not None
    page = await context.new_page()  # picked up automatically via context.on("page")

    await page.goto(base + "/", wait_until="load")
    await page.evaluate(f"fetch('/api/config', {{headers: {{Authorization: 'Bearer {TOKEN}', "
                        f"'X-Brand-Id': 'kit'}}}}).then(r => r.json())")
    await page.evaluate("fetch('/api/noct').then(r => r.text())")
    await page.evaluate("fetch('/api/unread')")  # never read -> body times out -> refetched
    for _ in range(5):                            # polling endpoint: 5 different bodies
        await page.evaluate("fetch('/api/rank').then(r => r.json())")
    await page.fill("#pw", PASSWORD)
    await page.evaluate("fetch('/login', {method: 'POST', body: JSON.stringify("
                        "{pw: document.querySelector('#pw').value, remember: true}), "
                        "headers: {'Content-Type': 'application/json'}})")
    await page.evaluate(f"""new Promise(done => {{
        const ws = new WebSocket('ws://127.0.0.1:{ws_port}/live');
        ws.onmessage = () => {{ ws.send(JSON.stringify({{token: '{TOKEN}', action: 'subscribe'}})); done(); }};
    }})""")
    await page.evaluate("fetch('/font.woff2')")
    async with page.expect_download():
        await page.click("#apk")
    async with context.expect_page() as popup_info:  # a popup tab, like a payment gateway
        await page.evaluate("window.open('/wallet/recharge')")
    popup = await popup_info.value
    await popup.wait_for_load_state("load")
    logging.warning("phase_x failed: simulated crawler warning")
    await page.wait_for_timeout(4500)  # snapshots + home_clean + host facts + refetch; past the nav grace

    await page.click("#drawer")         # drawer opens, URL does not change
    await page.wait_for_timeout(2000)   # page-change check picks it up

    await page.goto(base + "/go", wait_until="load")  # 302 -> /page2, same app.js again
    await page.wait_for_timeout(2500)

    store = {"payment_apis": [{"url": "x", "data": {"vpa": "a@upi"}}], "apks": [],
             "legal_intelligence": {"company": "Kit Ltd"}, "social_intelligence": {"telegrams": ["@kit"]}}
    await c.finish(extra=store)
    await context.close()


async def session_closed(browser, base):
    """A crawler that never calls finish() and has no task id - the plugin must save itself."""
    context = await browser.new_context()
    await attach(context)
    page = await context.new_page()
    await page.goto(base + "/page2", wait_until="load")
    await page.wait_for_timeout(2500)
    await context.close()          # no finish()
    await asyncio.sleep(3)         # auto-finalize runs on the close event


async def session_flood(browser, base):
    """DOM changing every 100 ms: captures must stay within the gap/cap limits."""
    context = await browser.new_context()
    c = await attach(context, task_id=3)
    page = await context.new_page()
    await page.goto(base + "/flood", wait_until="load")
    await page.wait_for_timeout(FLOOD_SECONDS * 1000)
    await c.finish()
    await context.close()


async def session_failing_check(browser, base):
    """The page-change check throws every time: the crawl must finish normally."""
    original = collector_module.DOM_SIGNATURE_JS
    collector_module.DOM_SIGNATURE_JS = "(() => { throw new Error('simulated check failure') })()"
    try:
        context = await browser.new_context()
        c = await attach(context, task_id=4)
        page = await context.new_page()
        started = time.monotonic()
        await page.goto(base + "/page2", wait_until="load")
        await page.click("#drawer")
        await page.wait_for_timeout(2500)
        crawl_seconds = time.monotonic() - started
        await c.finish()
        await context.close()
        assert crawl_seconds < 4, f"crawl slowed down by failing check: {crawl_seconds:.1f}s"
    finally:
        collector_module.DOM_SIGNATURE_JS = original


async def run(base):
    async with serve(ws_handler, "127.0.0.1", 0) as ws_server:
        ws_port = ws_server.sockets[0].getsockname()[1]
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            await session_full(browser, base, ws_port)
            await session_closed(browser, base)
            await session_flood(browser, base)
            await session_failing_check(browser, base)
            await browser.close()


def check():
    assert not FLUSH_FAILURES, FLUSH_FAILURES
    db = SessionLocal()
    caps = {c.task_id: c for c in db.query(CrawlCapture)}
    cap, cap2, cap_flood, cap_fail = caps[1], caps[None], caps[3], caps[4]
    reqs = db.query(CrawlRequest).filter_by(capture_id=cap.id).all()
    pages = db.query(CrawlPage).filter_by(capture_id=cap.id).all()
    frames = db.query(CrawlWsFrame).filter_by(capture_id=cap.id).all()
    hosts = db.query(CrawlHost).filter_by(capture_id=cap.id).all()
    extra = db.query(CrawlExtra).filter_by(capture_id=cap.id).all()
    blobs = {b.sha256: b for b in db.query(CrawlBlob)}
    by_url = lambda suffix: [r for r in reqs if r.request_url.endswith(suffix)]  # noqa: E731
    text_of = lambda sha: read_blob(blobs[sha].path).decode(errors="replace")  # noqa: E731

    # sessions end correctly
    assert cap.end_reason == "finished" and cap.finished_at and cap.last_url.endswith("/page2"), cap.last_url
    assert cap.user_agent and cap.viewport == {"width": 1920, "height": 1080}
    assert any("phase_x" in e["message"] for e in cap.errors)
    assert cap2.end_reason == "context_closed" and cap2.finished_at
    assert db.query(CrawlRequest).filter_by(capture_id=cap2.id).count() > 0, "session 2 rows saved"

    # per-host facts, even though the home page was a 404
    assert len(hosts) == 1 and hosts[0].host == "127.0.0.1" and "127.0.0.1" in hosts[0].dns["A"]

    # blob store: content-addressed, gzip for text, original bytes come back via read_blob
    js = by_url("/app.js")
    assert len(js) >= 2 and len({r.body_sha256 for r in js}) == 1, "app.js seen twice, one blob"
    all_shas = [r.body_sha256 for r in db.query(CrawlRequest) if r.body_sha256] + \
               [s for pg in db.query(CrawlPage) for s in (pg.rendered_sha256, pg.raw_sha256,
                                                          pg.screenshot_sha256, pg.fullpage_sha256) if s]
    for sha in all_shas:
        b = blobs[sha]
        assert os.path.exists(os.path.join(TMP, b.path)) and b.path.startswith(f"blobs/{sha[:2]}/{sha[2:4]}/{sha}")
        assert hashlib.sha256(read_blob(b.path)).hexdigest() == sha, "stored bytes = original bytes"
        assert ("gzip" in (b.encoding or "")) == b.path.endswith(".gz")
    # inline base64 images: moved out once, HTML keeps a reference, read_blob rebuilds the exact HTML
    inline_sha = hashlib.sha256(INLINE_IMG).hexdigest()
    assert inline_sha in blobs and blobs[inline_sha].ext == "png", "inline image stored as its own blob"
    inl = [b for b in blobs.values() if "inline" in (b.encoding or "")]
    assert inl and all(b.stored_size < b.size for b in inl)
    with open(os.path.join(TMP, inl[0].path), "rb") as f:
        on_disk = f.read()
    assert INLINE_B64.encode() not in (gzip.decompress(on_disk) if inl[0].path.endswith(".gz") else on_disk)
    assert INLINE_B64 in read_blob(inl[0].path).decode(), "read_blob puts the image back"
    gz = [b for b in blobs.values() if b.encoding == "gzip"]
    assert gz and all(b.stored_size < b.size for b in gz), "text blobs are gzip-compressed"
    js2 = [r for r in db.query(CrawlRequest).filter_by(capture_id=cap2.id) if r.request_url.endswith("/app.js")]
    assert js2 and js2[0].body_sha256 == js[0].body_sha256, "second capture reuses the same blob"

    # bodies: all xhr/fetch, images capped, media skipped, polling capped, reasons recorded
    assert by_url("/api/config")[0].body_sha256
    assert by_url("/api/noct")[0].body_sha256, "xhr body stored even without content-type"
    unread = by_url("/api/unread")[0]
    assert unread.body_note == "refetched" and unread.body_sha256, unread.body_note
    rank = by_url("/api/rank")
    stored = [r for r in rank if r.body_sha256]
    capped = [r for r in rank if r.body_note == "polling_cap"]
    assert len(rank) == 5 and len(stored) == 3 and len(capped) == 2, [(r.body_note) for r in rank]
    assert all(r.details["sha256"] and not r.body_sha256 for r in capped), "capped rows keep the hash only"
    assert by_url("/logo.png")[0].body_sha256, "small image stored"
    assert by_url("/big.png")[0].body_note == "too_large"
    assert by_url("/font.woff2")[0].body_note == "skipped_media"
    is_home = collector_module._is_home
    assert is_home("https://x.cc/en-in") and is_home("https://x.cc/hi/") and is_home("https://x.cc/#/home")
    assert not is_home("https://x.cc/go") and not is_home("https://x.cc/en-in/login")
    plan = Collector._body_plan
    assert plan("script", "application/javascript", 200, None, "www.google-analytics.com") == "vendor_skipped"
    assert plan("script", "application/javascript", 200, None, "www.googletagmanager.com") is None, "GTM kept"

    # request side: header names kept, secret values dropped, POST field names only
    cfg = by_url("/api/config")[0]
    assert cfg.host == "127.0.0.1"
    assert "authorization" in cfg.request_headers and cfg.request_headers["authorization"] is None
    assert cfg.request_headers["x-brand-id"] == "kit"
    login = by_url("/login")[0]
    assert login.method == "POST" and login.post_fields == ["pw", "remember"], login.post_fields

    # websocket, redirects, downloads, source maps, site files
    recv = [f for f in frames if f.direction == "received"]
    sent = [f for f in frames if f.direction == "sent"]
    assert recv and "tenantId" in recv[0].payload
    assert sent and sent[0].payload is None and sent[0].payload_keys == ["action", "token"]
    redirected = [r for r in reqs if r.redirect_chain]
    assert redirected and redirected[0].redirect_chain[0]["status"] == 302
    dl = [r for r in reqs if r.resource_type == "download"]
    assert dl and dl[0].details["sha256"] == hashlib.sha256(APK).hexdigest() and dl[0].details["filename"] == "kit.apk"
    smap = [r for r in reqs if r.resource_type == "sourcemap"]
    assert smap and smap[0].body_sha256 and smap[0].details["referenced_by"].endswith("/app.js")
    site = {r.resource_type: r for r in reqs if r.resource_type.startswith("site:")}
    for name in ("robots.txt", "manifest.json", "favicon", "assetlinks.json"):
        assert site[f"site:{name}"].body_sha256, name
    assert site["site:ads.txt"].body_note == "http_404"
    soft = site["site:sitemap.xml"]
    assert soft.body_note == "soft_404_html" and not soft.body_sha256 and soft.details["sha256"]

    # snapshots: every tab, home_clean, JPEG screenshots, cashier full page, browsing links
    labels = [pg.phase_label for pg in pages]
    assert any(lb.endswith("_home_clean") for lb in labels) and any(lb.endswith("_final") for lb in labels), labels
    home = next(pg for pg in pages if pg.phase_label.endswith("_home_clean"))
    assert home.page_kind == "home" and home.fullpage_sha256 and home.raw_sha256 and home.title
    assert blobs[home.screenshot_sha256].ext == "jpg" and blobs[home.fullpage_sha256].ext == "jpg"
    assert "APP_BUILD" in home.window_globals and "document" not in home.window_globals
    assert home.response_headers["server"] == "test-kit/1.0" and home.response_headers["set-cookie"] == ["session"]
    assert {"name": "session", "domain": "127.0.0.1"} in home.cookies
    popup = [pg for pg in pages if pg.page_seq == 1]
    assert popup and popup[0].page_kind == "cashier" and popup[0].fullpage_sha256, "popup tab captured"
    link_dir = os.path.join(TMP, "captures", cap.capture_uid, "pages")
    assert os.path.exists(os.path.join(link_dir, f"{home.phase_label}.jpg"))
    assert os.path.exists(os.path.join(link_dir, f"{home.phase_label}.html.gz"))

    # page change without navigation: the drawer's links are in a saved HTML
    drawer = [pg for pg in pages if pg.phase_label.endswith("_domchange")]
    assert drawer, labels
    assert any("t.me/kitsupport" in text_of(pg.rendered_sha256) and "wa.me/911234567890" in text_of(pg.rendered_sha256)
               for pg in drawer), "drawer links captured"
    assert all(pg.screenshot_sha256 is None for pg in drawer), "page-change capture is HTML only"

    # flood: bounded by the per-tab gap (1 s in this test) and the global cap
    flood = db.query(CrawlPage).filter_by(capture_id=cap_flood.id).all()
    flood_dom = [pg for pg in flood if pg.phase_label.endswith("_domchange")]
    assert len(flood_dom) <= FLOOD_SECONDS, f"{len(flood_dom)} page-change captures in {FLOOD_SECONDS}s"
    assert len({pg.rendered_sha256 for pg in flood_dom}) == len(flood_dom) or len(flood_dom) <= 2

    # failing check: crawl finished normally, error recorded once, nothing captured by it
    assert cap_fail.end_reason == "finished"
    poll_errors = [e for e in cap_fail.errors if e["source"] == "dom poll"]
    assert len(poll_errors) == 1 and "simulated check failure" in poll_errors[0]["message"], cap_fail.errors
    assert not [pg for pg in db.query(CrawlPage).filter_by(capture_id=cap_fail.id) if "domchange" in pg.phase_label]

    assert sorted(e.kind for e in extra) == ["apks", "legal_intelligence", "payment_apis", "social_intelligence"]

    # secrets: nowhere in the DB or in any stored file (gzip files are decompressed first)
    rows = [r.__dict__ for r in db.query(CrawlRequest).all() + db.query(CrawlPage).all() + frames + list(caps.values())]
    dump = json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows], default=str)
    for secret in SECRETS:
        assert secret not in dump, secret
    for b in blobs.values():
        data = read_blob(b.path)
        for secret in SECRETS:
            assert secret.encode() not in data, (b.path, secret)

    saved = sum(b.size - (b.stored_size or b.size) for b in blobs.values())
    print(f"OK: {len(reqs)} requests, {len(pages)} snapshots ({len(drawer)} page-change), {len(frames)} ws frames, "
          f"{len(blobs)} blobs ({len(gz)} gzip, {saved} bytes saved), flood captures={len(flood_dom)}, "
          f"4 captures  (temp: {TMP})")
    db.close()


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    asyncio.run(run(f"http://127.0.0.1:{PORT}"))
    server.shutdown()
    check()
