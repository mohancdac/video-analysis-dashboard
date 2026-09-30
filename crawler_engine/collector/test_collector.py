"""
Standalone collector check - no crawler, seed accounts, solvers or Postgres needed.

    .venv/bin/python crawler_engine/collector/test_collector.py

Serves two local pages, runs attach -> (auto snapshots) -> finish against SQLite in a
temp dir, then asserts rows/files, sha256 dedup, redirect chain and that no secret leaked.
"""
import asyncio
import json
import logging
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TMP = tempfile.mkdtemp(prefix="collector_test_")
os.environ["COLLECTOR_DATABASE_URL"] = f"sqlite:///{TMP}/test.db"
os.environ["COLLECTOR_ENABLED"] = "1"
os.environ["COLLECTOR_OUTPUT_ROOT"] = os.path.join(TMP, "outputs")
os.environ["COLLECTOR_EXTERNAL_LOOKUPS"] = "0"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from playwright.async_api import async_playwright  # noqa: E402
from crawler_engine.collector import attach  # noqa: E402
from crawler_engine.collector.models import (  # noqa: E402
    CrawlCapture, CrawlRequest, CrawlPage, CrawlForensic, SessionLocal
)

PASSWORD = "hunter2-seed-password"
COOKIE_SECRET = "SESSIONSECRET123"

PAGE = """<!doctype html><html><head><title>{title}</title>
<link rel="stylesheet" href="/style.css"><link rel="manifest" href="/site.webmanifest">
<link rel="icon" href="/fav.png"><script src="/app.js"></script></head>
<body><h1>{title}</h1><input id="pw" type="password"></body></html>"""

FILES = {
    "/": ("text/html", PAGE.format(title="Home")),
    "/page2": ("text/html", PAGE.format(title="Page Two")),
    "/app.js": ("application/javascript", "window.APP_BUILD = 'kit-v1';"),
    "/style.css": ("text/css", "h1 { color: #c00 }"),
    "/api/config": ("application/json", '{"tenant": "t-42"}'),
    "/robots.txt": ("text/plain", "User-agent: *\nDisallow: /admin"),
    "/site.webmanifest": ("application/manifest+json", '{"name": "Kit"}'),
    "/fav.png": ("image/png", "\x89PNG-fake"),
    "/font.woff2": ("font/woff2", "FONTBYTES"),
}


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "test-kit/1.0", ""

    def _send(self, status, ctype, body, extra=()):
        data = body.encode("latin-1") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self' cdn.example.com; connect-src 'self' ws:")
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
        elif path in FILES:
            extra = [("Set-Cookie", f"session={COOKIE_SECRET}; Path=/")] if path == "/" else []
            self._send(200, *FILES[path], extra=extra)
        else:
            self._send(404, "text/plain", "nope")

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._send(200, "application/json", '{"ok": true}')

    def log_message(self, *a):
        pass


async def run(base):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1920, "height": 1080})
        page = await context.new_page()

        c = await attach(page, context, 1, "127.0.0.1", base + "/")
        assert c is not None

        await page.goto(base + "/", wait_until="load")
        await page.evaluate("fetch('/api/config').then(r => r.json())")
        await page.fill("#pw", PASSWORD)
        await page.evaluate("fetch('/login', {method: 'POST', body: JSON.stringify({pw: document.querySelector('#pw').value})})")
        await page.evaluate("try { new WebSocket('ws://127.0.0.1:1/live') } catch (e) {}")
        await page.evaluate("fetch('/font.woff2')")
        logging.warning("phase_x failed: simulated crawler warning")
        await page.wait_for_timeout(2500)

        await page.goto(base + "/go", wait_until="load")  # 302 -> /page2, same app.js again
        await page.wait_for_timeout(4000)                  # auto snapshot + site files

        store = {"payment_apis": [{"url": "x", "data": {"vpa": "a@upi"}}], "apks": [],
                 "legal_intelligence": {"company": "Kit Ltd"}, "social_intelligence": {"telegrams": ["@kit"]}}
        await c.finish(store)
        await browser.close()


def check():
    db = SessionLocal()
    caps = db.query(CrawlCapture).all()
    reqs = db.query(CrawlRequest).all()
    pages = db.query(CrawlPage).all()
    foren = db.query(CrawlForensic).all()

    assert len(caps) == 1 and caps[0].finished_at and caps[0].final_url.endswith("/page2"), caps
    assert caps[0].error_count >= 1 and any("phase_x" in e["message"] for e in caps[0].errors)
    assert caps[0].dns and "127.0.0.1" in caps[0].dns["A"]

    js = [r for r in reqs if r.request_url.endswith("/app.js")]
    assert len(js) >= 2 and len({r.body_sha256 for r in js}) == 1, "app.js should be seen twice, stored once"
    assert os.path.exists(js[0].body_path)
    bodies = os.listdir(os.path.join(os.environ["COLLECTOR_OUTPUT_ROOT"], "1", "collector", "bodies"))
    assert sum(b.endswith(".js") for b in bodies) == 1

    assert any(r.request_url.endswith("/api/config") and r.body_path for r in reqs), "xhr/fetch JSON body"
    login = [r for r in reqs if r.request_url.endswith("/login")]
    assert login and login[0].method == "POST", "unread response still recorded (body timed out / cancelled)"
    font = [r for r in reqs if r.request_url.endswith("/font.woff2")]
    assert font and not font[0].body_path, "font bytes must not be stored"
    assert any(r.resource_type == "websocket" for r in reqs), "websocket URL"
    redirected = [r for r in reqs if r.redirect_chain]
    assert redirected and redirected[0].redirect_chain[0]["url"].endswith("/go")
    assert redirected[0].redirect_chain[0]["status"] == 302
    site = {r.resource_type: r for r in reqs if r.resource_type.startswith("site:")}
    assert site["site:robots.txt"].body_path and site["site:manifest.json"].body_path and site["site:favicon"].body_path

    assert len(pages) >= 2 and any(pg.phase_label.endswith("final") for pg in pages)
    for pg in pages:
        assert os.path.exists(pg.rendered_html_path) and os.path.exists(pg.screenshot_path), pg.phase_label
        assert pg.raw_sha256 and pg.title
    home = next(pg for pg in pages if pg.page_url.endswith(":%d/" % PORT))
    assert home.response_headers["server"] == "test-kit/1.0"
    assert home.response_headers["set-cookie"] == ["session"]
    assert {"name": "session", "domain": "127.0.0.1"} in home.cookies

    assert sorted(f.kind for f in foren) == ["apks", "legal_intelligence", "payment_apis", "social_intelligence"]

    # Secrets: nothing in the DB or on disk may contain the cookie value or the POSTed password
    dump = json.dumps([[r.__dict__.get(k) for k in ("headers", "request_url", "redirect_chain")] for r in reqs]
                      + [[pg.response_headers, pg.cookies] for pg in pages] + [caps[0].errors], default=str)
    assert COOKIE_SECRET not in dump and PASSWORD not in dump
    for folder, _, files in os.walk(os.environ["COLLECTOR_OUTPUT_ROOT"]):
        for f in files:
            with open(os.path.join(folder, f), "rb") as fh:
                data = fh.read()
            assert COOKIE_SECRET.encode() not in data and PASSWORD.encode() not in data, f
    db.close()
    print(f"OK: {len(reqs)} requests, {len(pages)} snapshots, {len(foren)} forensic rows, "
          f"{len(bodies)} unique bodies  (temp: {TMP})")


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    asyncio.run(run(f"http://127.0.0.1:{PORT}"))
    server.shutdown()
    check()
