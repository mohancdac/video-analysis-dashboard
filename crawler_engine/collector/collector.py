"""
Passive capture of what the crawler sees but discards: every network response, raw and
rendered HTML, screenshots, served site files, TLS / IP / DNS facts and run metadata.

It only listens and reads; it never clicks, navigates or changes the page, and every
operation is best-effort - a failure is logged and the crawl carries on.
"""
import asyncio
import contextvars
import hashlib
import json
import logging
import os
import re
import socket
import ssl
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

from crawler_engine.collector import settings
from crawler_engine.collector.models import (
    CrawlCapture, CrawlRequest, CrawlPage, CrawlForensic, SessionLocal, ensure_tables
)

logger = logging.getLogger("crawler_engine.collector")

COLLECTOR_VERSION = "1.0"
BODY_TYPES = {"document": "html", "script": "js", "stylesheet": "css"}
BODY_TIMEOUT_S = 10
DROP_HEADERS = {"authorization", "proxy-authorization", "cookie"}
SITE_FILES = [("robots.txt", "/robots.txt"), ("sitemap.xml", "/sitemap.xml"),
              ("security.txt", "/.well-known/security.txt")]

# Which collector (if any) owns the current crawl task - used to attribute warnings to it.
_current = contextvars.ContextVar("similarity_collector", default=None)


def _now():
    return datetime.now(timezone.utc)


def _safe_headers(headers: dict) -> dict:
    """Response headers with set-cookie reduced to cookie names; auth/cookie headers dropped."""
    out = {}
    for k, v in headers.items():
        k = k.lower()
        if k in DROP_HEADERS:
            continue
        if k == "set-cookie":
            v = [line.split("=", 1)[0].strip() for line in v.split("\n") if "=" in line]
        out[k] = v
    return out


def _slug(url: str) -> str:
    p = urlparse(url)
    s = re.sub(r"[^A-Za-z0-9]+", "_", f"{p.path}_{p.fragment}").strip("_")[:40]
    return s or "home"


def _write_blob(folder: str, data: bytes, ext: str):
    """Hash + write once (dedup by sha256). Runs in a worker thread."""
    sha = hashlib.sha256(data).hexdigest()
    path = os.path.join(folder, f"{sha}.{ext}")
    if not os.path.exists(path):
        os.makedirs(folder, exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    return sha, path


def _write_file(path: str, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return hashlib.sha256(data).hexdigest()


def _tls_info(host: str, port: int = 443) -> dict:
    """Leaf certificate facts. Connects unverified so bad certs are still recorded."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=5) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as s:
            der = s.getpeercert(binary_form=True)
    info = {"sha256": hashlib.sha256(der).hexdigest()}
    try:
        # cryptography is present in the venv (transitive) but not declared in requirements.txt
        from cryptography import x509
        cert = x509.load_der_x509_certificate(der)
        info.update(
            issuer=cert.issuer.rfc4514_string(),
            subject=cert.subject.rfc4514_string(),
            serial=format(cert.serial_number, "x"),
            not_before=cert.not_valid_before_utc.isoformat(),
            not_after=cert.not_valid_after_utc.isoformat(),
        )
        try:
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
            info["san"] = san.value.get_values_for_type(x509.DNSName)
        except x509.ExtensionNotFound:
            info["san"] = []
    except ImportError:
        pass  # fingerprint + Playwright security_details still recorded
    return info


def _asn_info(ip: str) -> dict:
    """ASN via Team Cymru whois (plain TCP/43, stdlib only)."""
    with socket.create_connection(("whois.cymru.com", 43), timeout=5) as s:
        s.sendall(f" -v {ip}\n".encode())
        data = b""
        while chunk := s.recv(4096):
            data += chunk
    last = data.decode(errors="replace").strip().splitlines()[-1]
    keys = ["asn", "ip", "prefix", "country", "registry", "allocated", "as_name"]
    return dict(zip(keys, (x.strip() for x in last.split("|"))))


def _dns_info(host: str) -> dict:
    # ponytail: A/AAAA only via stdlib; NS/MX/TXT need dnspython (not installed)
    a, aaaa = set(), set()
    for fam, _, _, _, addr in socket.getaddrinfo(host, None):
        (a if fam == socket.AF_INET else aaaa).add(addr[0])
    return {"A": sorted(a), "AAAA": sorted(aaaa)}


class _WarningCapture(logging.Handler):
    """Records WARNING+ log lines emitted inside a collector-owned crawl (= failed phases)."""

    def emit(self, record):
        try:
            c = _current.get()
            if c is not None and not record.name.startswith("crawler_engine.collector"):
                c.errors.append({"time": _now().isoformat(), "level": record.levelname,
                                 "source": record.name, "message": record.getMessage()[:500]})
        except Exception:
            pass


_warning_handler = _WarningCapture(level=logging.WARNING)
logging.getLogger().addHandler(_warning_handler)


class Collector:
    def __init__(self, page, context, task_id: int, clean_domain: str, url: str):
        self.page, self.context = page, context
        self.task_id, self.clean_domain = task_id, clean_domain
        self.root = os.path.join(settings.OUTPUT_ROOT, str(task_id), "collector")
        self.rows = []            # pending (Model, dict) rows, written on flush
        self.errors = []
        self.tasks = set()
        self.docs = {}            # page -> latest main-frame document {sha, path, headers}
        self.snap_count = 0
        self.snap_urls = set()
        self.site_started = False
        self.capture_id = None
        self.lock = asyncio.Lock()
        self.capture = {
            "task_id": task_id, "clean_domain": clean_domain, "input_url": url,
            "started_at": _now(), "collector_version": COLLECTOR_VERSION,
            "network_label": settings.NETWORK_LABEL or None,
            "viewport": page.viewport_size,
        }

    # ---------- wiring ----------

    def start(self):
        _current.set(self)
        self._watch(self.page, "")
        self.context.on("page", lambda p: self._guarded(self._watch, p, "tab_"))

    def _watch(self, page, prefix: str):
        page.on("response", lambda r: self._spawn(self._on_response(r, page)))
        page.on("websocket", lambda ws: self._guarded(self._on_websocket, ws, page))
        page.on("framenavigated", lambda f: self._guarded(self._on_nav, f, page, prefix))

    def _spawn(self, coro):
        t = asyncio.create_task(self._run(coro))
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def _run(self, coro):
        try:
            await coro
        except Exception as e:
            self._fail("task", e)

    def _guarded(self, fn, *args):
        try:
            fn(*args)
        except Exception as e:
            self._fail(getattr(fn, "__name__", "handler"), e)

    def _fail(self, where: str, e: Exception):
        self.errors.append({"time": _now().isoformat(), "level": "COLLECTOR",
                            "source": where, "message": str(e)[:500]})
        logger.debug(f"[collector] {where}: {e}")

    # ---------- network ----------

    async def _on_response(self, resp, page):
        req = resp.request
        rtype = req.resource_type
        headers = await resp.all_headers()
        ct = headers.get("content-type", "")
        row = {
            "task_id": self.task_id, "page_url": page.url, "request_url": resp.url,
            "method": req.method, "resource_type": rtype, "status": resp.status,
            "content_type": ct[:255], "headers": _safe_headers(headers), "seen_at": _now(),
        }
        if req.redirected_from:
            row["redirect_chain"] = await self._redirect_chain(req, resp)
        if headers.get("content-length", "").isdigit():
            row["size"] = int(headers["content-length"])

        ext = BODY_TYPES.get(rtype)
        if rtype in ("xhr", "fetch") and ("json" in ct or "text" in ct):
            ext = "json" if "json" in ct else "txt"
        try:
            if ext and not 300 <= resp.status < 400 and row.get("size", 0) <= settings.MAX_BODY_BYTES:
                try:
                    # body() waits for the full download; streaming / unread responses never finish
                    body = await asyncio.wait_for(resp.body(), timeout=BODY_TIMEOUT_S)
                    row["size"] = len(body)
                    if len(body) <= settings.MAX_BODY_BYTES:
                        sha, path = await asyncio.to_thread(_write_blob, os.path.join(self.root, "bodies"), body, ext)
                        row.update(body_sha256=sha, body_path=path)
                except Exception as e:
                    logger.debug(f"[collector] no body for {resp.url[:120]}: {e}")
        finally:
            self.rows.append((CrawlRequest, row))  # keep the request even if cancelled at crawl end

        if rtype == "document" and resp.frame == page.main_frame:
            self.docs[page] = {"sha": row.get("body_sha256"), "path": row.get("body_path"),
                               "headers": row["headers"]}
            if page is self.page and not self.site_started and resp.status < 300 \
                    and resp.url.startswith(("http://", "https://")):
                self.site_started = True
                self.capture["redirect_chain"] = row.get("redirect_chain")
                self._spawn(self._collect_site(resp))

    async def _redirect_chain(self, req, resp):
        hops = [{"url": resp.url, "status": resp.status}]
        r = req.redirected_from
        while r:
            prev = await r.response()
            hops.append({"url": r.url, "status": prev.status if prev else None})
            r = r.redirected_from
        return list(reversed(hops))

    def _on_websocket(self, ws, page):
        self.rows.append((CrawlRequest, {
            "task_id": self.task_id, "page_url": page.url, "request_url": ws.url,
            "method": "GET", "resource_type": "websocket", "seen_at": _now(),
        }))

    # ---------- snapshots ----------

    def _on_nav(self, frame, page, prefix):
        if frame == page.main_frame and frame.url.startswith(("http://", "https://")) \
                and frame.url not in self.snap_urls:
            self._spawn(self._snapshot_when_settled(page, frame.url, prefix))

    async def _snapshot_when_settled(self, page, url, prefix):
        await asyncio.sleep(2)  # let the SPA render; a newer navigation will take its own snapshot
        if page.is_closed() or page.url != url or url in self.snap_urls:
            return
        await self.snapshot(page, prefix + _slug(url))

    async def snapshot(self, page, label: str, force: bool = False):
        """Rendered HTML + viewport screenshot + that page's document headers and cookie names."""
        if page.is_closed() or (self.snap_count >= settings.MAX_SNAPSHOTS and not force):
            return
        url = page.url
        self.snap_urls.add(url)
        self.snap_count += 1
        label = f"{self.snap_count:02d}_{label}"
        pages_dir = os.path.join(self.root, "pages")
        row = {"task_id": self.task_id, "phase_label": label, "page_url": url, "seen_at": _now()}

        try:
            row["title"] = await page.title()
            html = (await page.content()).encode("utf-8", errors="replace")
            path = os.path.join(pages_dir, f"{label}.html")
            row["rendered_sha256"] = await asyncio.to_thread(_write_file, path, html)
            row["rendered_html_path"] = path
        except Exception as e:
            self._fail(f"snapshot html {label}", e)
        try:
            png = await page.screenshot(type="png", timeout=5000)
            path = os.path.join(pages_dir, f"{label}.png")
            await asyncio.to_thread(_write_file, path, png)
            row["screenshot_path"] = path
        except Exception as e:
            self._fail(f"snapshot screenshot {label}", e)
        try:
            row["cookies"] = [{"name": c["name"], "domain": c["domain"]}
                              for c in await self.context.cookies(url)]
        except Exception as e:
            self._fail(f"snapshot cookies {label}", e)

        doc = self.docs.get(page, {})
        row.update(raw_html_path=doc.get("path"), raw_sha256=doc.get("sha"),
                   response_headers=doc.get("headers"))
        self.rows.append((CrawlPage, row))
        await self.flush()

    # ---------- once per site ----------

    async def _collect_site(self, resp):
        host = urlparse(resp.url).hostname
        origin = f"{urlparse(resp.url).scheme}://{urlparse(resp.url).netloc}"

        try:
            addr = await resp.server_addr()
            self.capture["server_ip"] = addr["ipAddress"] if addr else None
        except Exception as e:
            self._fail("server_addr", e)
        try:
            self.capture["user_agent"] = await self.page.evaluate("navigator.userAgent")
        except Exception as e:
            self._fail("user_agent", e)

        tls = {}
        try:
            tls["browser"] = await resp.security_details()
        except Exception as e:
            self._fail("security_details", e)
        if resp.url.startswith("https://"):
            try:
                tls.update(await asyncio.to_thread(_tls_info, host))
            except Exception as e:
                self._fail("tls", e)
        self.capture["tls"] = tls or None

        try:
            self.capture["dns"] = await asyncio.to_thread(_dns_info, host)
        except Exception as e:
            self._fail("dns", e)

        if settings.EXTERNAL_LOOKUPS:
            if self.capture.get("server_ip"):
                try:
                    self.capture["asn"] = await asyncio.to_thread(_asn_info, self.capture["server_ip"])
                except Exception as e:
                    self._fail("asn", e)
            try:
                r = await self.context.request.get("https://api.ipify.org?format=json", timeout=5000)
                self.capture["exit_ip"] = (await r.json()).get("ip")
            except Exception as e:
                self._fail("exit_ip", e)

        # Give the SPA a moment so <link rel=manifest/icon> exist, then fetch served files.
        await asyncio.sleep(3)
        files = list(SITE_FILES)
        links = []
        try:
            links = await self.page.eval_on_selector_all(
                "link[rel]", "els => els.map(e => [e.rel.toLowerCase(), e.href])")
        except Exception as e:
            self._fail("site links", e)
        manifest = next((h for rel, h in links if "manifest" in rel), None)
        favicon = next((h for rel, h in links if "icon" in rel.split()), None)
        files.append(("manifest.json", manifest or "/manifest.json"))
        files.append(("favicon", favicon or "/favicon.ico"))
        await asyncio.gather(*(self._fetch_site_file(name, urljoin(origin, p)) for name, p in files))
        await self.flush()

    async def _fetch_site_file(self, name, url):
        try:
            r = await self.context.request.get(url, timeout=5000, fail_on_status_code=False,
                                               max_redirects=5)
            headers = r.headers
            row = {"task_id": self.task_id, "page_url": self.page.url, "request_url": r.url,
                   "method": "GET", "resource_type": f"site:{name}", "status": r.status,
                   "content_type": headers.get("content-type", "")[:255],
                   "headers": _safe_headers(headers), "seen_at": _now()}
            if r.ok:
                body = await r.body()
                row["size"] = len(body)
                if len(body) <= settings.MAX_BODY_BYTES:
                    ext = os.path.splitext(urlparse(r.url).path)[1].lstrip(".") or "bin"
                    sha, path = await asyncio.to_thread(
                        _write_blob, os.path.join(self.root, "special"), body, re.sub(r"\W", "", ext)[:8] or "bin")
                    row.update(body_sha256=sha, body_path=path)
            self.rows.append((CrawlRequest, row))
        except Exception as e:
            self._fail(f"site file {name}", e)

    # ---------- persistence ----------

    async def flush(self):
        """Write pending rows (one transaction) in a worker thread."""
        async with self.lock:
            rows, self.rows = self.rows, []
            cap = dict(self.capture, error_count=len(self.errors), errors=self.errors[-200:])
            try:
                await asyncio.to_thread(self._write_db, rows, cap)
            except Exception as e:
                # ponytail: failed batch is dropped, not retried; add a retry queue if DB flaps mid-crawl
                logger.warning(f"[collector] DB flush failed ({len(rows)} rows dropped): {e}")

    def _write_db(self, rows, cap):
        ensure_tables()
        db = SessionLocal()
        try:
            cap = json.loads(json.dumps(cap, default=str)) | {
                "started_at": cap["started_at"], "finished_at": cap.get("finished_at")}
            if self.capture_id is None:
                obj = CrawlCapture(**cap)
                db.add(obj)
                db.flush()
                self.capture_id = obj.id
            else:
                db.query(CrawlCapture).filter(CrawlCapture.id == self.capture_id).update(cap)
            db.add_all(model(**row) for model, row in rows)
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    async def finish(self, forensic_store: dict):
        """Final snapshot, wait briefly for in-flight captures, persist forensic_store as-is, flush."""
        try:
            await self.snapshot(self.page, "final", force=True)
            pending = [t for t in self.tasks if t is not asyncio.current_task()]
            if pending:
                _, still = await asyncio.wait(pending, timeout=5)
                for t in still:
                    t.cancel()
                await asyncio.gather(*still, return_exceptions=True)
            self.capture["final_url"] = self.page.url
            self.capture["finished_at"] = _now()
            seen = _now()
            for kind, payload in forensic_store.items():
                self.rows.append((CrawlForensic, {
                    "task_id": self.task_id, "kind": kind, "seen_at": seen,
                    "payload": json.loads(json.dumps(payload, default=str)),
                }))
            await self.flush()
            logger.info(f"[collector] Capture stored under {self.root}")
        except Exception as e:
            logger.warning(f"[collector] finish failed: {e}")
        finally:
            _current.set(None)


async def attach(page, context, task_id, clean_domain, url):
    """Start passive capture. Returns a Collector, or None when disabled / not possible."""
    if not settings.ENABLED or task_id is None:
        return None
    try:
        c = Collector(page, context, task_id, clean_domain, url)
        c.start()
        return c
    except Exception as e:
        logger.warning(f"[collector] attach failed, crawl continues without capture: {e}")
        return None
