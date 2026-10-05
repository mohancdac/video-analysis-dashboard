"""
Similarity collector - a passive plugin on a Playwright BrowserContext.

It knows nothing about the crawl: attach it to a browser session and it records whatever
happens there (every tab, request, response, WebSocket message, download, navigation) until
the session closes. Raw material only - parameters are derived later by the separate
similarity-check component.

It only listens and reads; it never clicks, navigates or changes the crawl's pages, and every
operation is best-effort - a failure is logged and the crawl carries on.
"""
import asyncio
import base64
import contextvars
import gzip
import hashlib
import json
import logging
import os
import re
import socket
import ssl
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import parse_qs, urljoin, urlparse

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from crawler_engine.collector import settings
from crawler_engine.collector.models import (
    CrawlCapture, CrawlBlob, CrawlHost, CrawlRequest, CrawlPage, CrawlWsFrame, CrawlExtra,
    SessionLocal, engine, ensure_tables
)

logger = logging.getLogger("crawler_engine.collector")

COLLECTOR_VERSION = "3.0"

DROP_RESPONSE_HEADERS = {"authorization", "proxy-authorization", "cookie"}
SECRET_HEADER = re.compile(r"auth|token|session|sign|key|secret|pass|otp|csrf|xsrf|cookie", re.I)
SKIP_BYTES_TYPES = {"media", "font", "websocket", "eventsource"}
SKIP_BYTES_CT = ("video/", "audio/", "font/", "application/font", "text/event-stream")
EXT_BY_CT = [("html", "html"), ("javascript", "js"), ("ecmascript", "js"), ("css", "css"),
             ("json", "json"), ("svg", "svg"), ("png", "png"), ("jpeg", "jpg"), ("gif", "gif"),
             ("webp", "webp"), ("avif", "avif"), ("icon", "ico"), ("xml", "xml"), ("text/", "txt")]
EXT_BY_TYPE = {"document": "html", "script": "js", "stylesheet": "css", "manifest": "json"}
IMAGE_EXTS = {"png", "jpg", "jpeg", "gif", "webp", "avif", "ico"}  # already compressed: stored as-is
# Pure analytics/ad SDKs and beacons: the IDs are in the request URL, the body is generic code.
# Tag managers (GTM container config) and pixel configs are NOT listed - their bodies hold the IDs.
VENDOR_NO_BODY = re.compile(r"(^|\.)(google-analytics\.com|analytics\.google\.com|doubleclick\.net|"
                            r"googleadservices\.com|googlesyndication\.com|cloudflareinsights\.com|"
                            r"clarity\.ms|hotjar\.com|hotjar\.io|mc\.yandex\.ru)$", re.I)
DOM_SIGNATURE_JS = "[document.getElementsByTagName('*').length, document.body ? document.body.textContent.length : 0]"
DOM_NAV_GRACE_S = 4  # ignore DOM growth right after a navigation - the navigation snapshot covers it

SITE_FILES = [("robots.txt", "/robots.txt"), ("sitemap.xml", "/sitemap.xml"),
              ("security.txt", "/.well-known/security.txt"),
              ("assetlinks.json", "/.well-known/assetlinks.json"),
              ("apple-app-site-association", "/.well-known/apple-app-site-association"),
              ("ads.txt", "/ads.txt"), ("app-ads.txt", "/app-ads.txt")]

CASHIER_URL = re.compile(r"deposit|recharge|cashier|wallet|payment|top-?up|add-?money|withdraw", re.I)
SOURCEMAP_REF = re.compile(rb"[#@]\s*sourceMappingURL=([^\s'\"*]+)")
# ponytail: URL keyword guard so a lost-body refetch never replays a state-changing GET
UNSAFE_REFETCH = re.compile(r"logout|log-out|signout|sign-out|delete|remove|cancel|claim|receive|"
                            r"withdraw|transfer|submit|create|order|pay", re.I)
DNS_TYPES = {"A": 1, "NS": 2, "CNAME": 5, "MX": 15, "TXT": 16, "AAAA": 28}

MAX_SOURCEMAPS = 30
MAX_REFETCHES = 200
WS_MAX_FRAMES = 200          # per socket
WS_MAX_PAYLOAD = 64 * 1024   # chars/bytes kept per received frame
FULLPAGE_MAX_HEIGHT = 8000   # px; infinite-scroll lobbies are clipped here
FINISH_WAIT_S = 5            # max wait for in-flight captures when the session ends

# Which collector (if any) owns the current crawl task - used to attribute warnings to it.
_current = contextvars.ContextVar("similarity_collector", default=None)
_baseline_globals = None     # window property names of a blank https page, per process


def _now():
    return datetime.now(timezone.utc)


def _safe_headers(headers: dict) -> dict:
    """Response headers with set-cookie reduced to cookie names; auth/cookie headers dropped."""
    out = {}
    for k, v in headers.items():
        k = k.lower()
        if k in DROP_RESPONSE_HEADERS:
            continue
        if k == "set-cookie":
            v = [line.split("=", 1)[0].strip() for line in v.split("\n") if "=" in line]
        out[k] = v
    return out


def _safe_request_headers(headers: dict) -> dict:
    """All request header names; values of anything secret-looking replaced by None."""
    return {k.lower(): (None if SECRET_HEADER.search(k) else v) for k, v in headers.items()}


def _json_keys(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{prefix}{k}"
            yield from _json_keys(v, f"{prefix}{k}.")
    elif isinstance(obj, list):
        for item in obj[:50]:
            yield from _json_keys(item, f"{prefix}[].")


def _field_names(raw):
    """Field NAMES of a JSON / form / multipart body (or socket.io frame). Values are never kept."""
    if not raw:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="ignore")
    try:
        names = set(_json_keys(json.loads(raw.lstrip("0123456789"))))
    except ValueError:
        if "=" in raw and "\n" not in raw.strip():
            names = set(parse_qs(raw, keep_blank_values=True))
        else:
            names = set(re.findall(r'name="([^"]+)"', raw))
    return sorted(names) or None


def _is_image(rtype: str, ct: str) -> bool:
    return rtype == "image" or ct.lower().startswith("image/")


def _ext(ct: str, rtype: str = "", url: str = "") -> str:
    ct = ct.lower()
    for needle, ext in EXT_BY_CT:
        if needle in ct:
            return ext
    url_ext = os.path.splitext(urlparse(url).path)[1].lstrip(".").lower()
    if re.fullmatch(r"[a-z0-9]{1,5}", url_ext or ""):
        return url_ext
    return EXT_BY_TYPE.get(rtype, "bin")


# Language prefixes sites put before their home page: /en, /en-in, /hi, /pt-BR ...
LOCALE_PREFIX = re.compile(r"^/(?:en|hi|bn|ta|te|mr|gu|kn|ml|pa|ur|ne|si|zh|es|pt|fr|de|ru|ar|id|th|vi|ja|ko|tr|"
                           r"it|fa|ms|my|fil|bd|pk|in)(?:[-_][a-z]{2,4})?(?=/|$)", re.I)


def _is_home(url: str) -> bool:
    p = urlparse(url)
    path = LOCALE_PREFIX.sub("", p.path.rstrip("/"))
    return path in ("", "/index.html", "/home", "/index") and \
        p.fragment.strip("/").lower() in ("", "home", "index")


def _page_kind(url: str) -> str:
    return "home" if _is_home(url) else "cashier" if CASHIER_URL.search(url) else "other"


def _slug(url: str) -> str:
    p = urlparse(url)
    s = re.sub(r"[^A-Za-z0-9]+", "_", f"{p.path}_{p.fragment}").strip("_")[:40]
    return s or "home"


# Big base64 images inlined in HTML (data: URIs) are stored once as their own blobs and replaced by a
# reference; read_blob() puts them back, so the original bytes (and their sha256) are always recoverable.
INLINE_DATA_URI = re.compile(rb"data:([a-z0-9.+/-]+)((?:;[a-z0-9=.+-]+)*);base64,([A-Za-z0-9+/]{4096,}={0,2})", re.I)
INLINE_REF = re.compile(rb"data:([a-z0-9.+/-]+)((?:;[a-z0-9=.+-]+)*);collector-sha256=([0-9a-f]{64})", re.I)


def _split_inline_images(html: bytes):
    """(html with big data: URIs replaced by references, [(mime, decoded bytes)]). Runs in a worker thread.
    Only canonical base64 is replaced, so putting it back gives byte-identical HTML."""
    if INLINE_REF.search(html):
        return html, []  # the page already contains our reference syntax - leave it untouched
    parts = []

    def replace(m):
        raw = m.group(3)
        try:
            decoded = base64.b64decode(raw, validate=True)
        except ValueError:
            return m.group(0)
        if base64.b64encode(decoded) != raw:
            return m.group(0)
        parts.append((m.group(1).decode().lower(), decoded))
        return b"data:" + m.group(1) + m.group(2) + b";collector-sha256=" + hashlib.sha256(decoded).hexdigest().encode()

    return INLINE_DATA_URI.sub(replace, html), parts


def _blob_file(sha: str) -> str:
    """Path (relative to DATA_DIR) of the stored file for a sha256, whatever its extension."""
    folder = os.path.join("blobs", sha[:2], sha[2:4])
    name = next(f for f in os.listdir(os.path.join(settings.DATA_DIR, folder)) if f.startswith(sha + "."))
    return os.path.join(folder, name)


def _write_blob(data: bytes, ext: str, payload: bytes = None, marker: str = ""):
    """Content-addressed write: blobs/ab/cd/<sha256>.<ext>[.inl][.gz], once. Runs in a worker thread.
    The hash is ALWAYS of the original bytes. `payload` (HTML with inline images moved out, marked ".inl")
    is what gets written instead, if given. Text-like files are gzip-compressed when that saves >10%.
    Returns (sha256, path relative to DATA_DIR, ext, encoding, bytes on disk)."""
    sha = hashlib.sha256(data).hexdigest()
    folder = os.path.join(settings.DATA_DIR, "blobs", sha[:2], sha[2:4])
    os.makedirs(folder, exist_ok=True)
    name = next((f for f in os.listdir(folder) if f.startswith(sha + ".")), None)
    if name is None:  # new bytes (an existing file - maybe under another extension - is reused)
        body, name = (data if payload is None else payload), f"{sha}.{ext}{marker}"
        if ext not in IMAGE_EXTS:
            packed = gzip.compress(body, compresslevel=6)
            if len(packed) < len(body) * 0.9:
                body, name = packed, f"{name}.gz"
        tmp = os.path.join(folder, f".{name}.{uuid.uuid4().hex}.tmp")
        with open(tmp, "wb") as f:
            f.write(body)
        os.replace(tmp, os.path.join(folder, name))  # atomic: readers never see half a file
    encoding = "+".join(e for e, on in (("inline", ".inl" in name), ("gzip", name.endswith(".gz"))) if on) or None
    ext = name[len(sha) + 1:].removesuffix(".gz").removesuffix(".inl") or ext
    return (sha, os.path.join("blobs", sha[:2], sha[2:4], name), ext, encoding,
            os.path.getsize(os.path.join(folder, name)))


def read_blob(path: str) -> bytes:
    """Original bytes of a stored blob (crawl_blob.path): decompresses .gz and puts inline images back.
    For the similarity-check - the result always matches the blob's sha256."""
    with open(os.path.join(settings.DATA_DIR, path), "rb") as f:
        data = f.read()
    if path.endswith(".gz"):
        data = gzip.decompress(data)
    if ".inl" in os.path.basename(path):
        data = INLINE_REF.sub(lambda m: b"data:" + m.group(1) + m.group(2) + b";base64," +
                              base64.b64encode(read_blob(_blob_file(m.group(3).decode()))), data)
    return data


def _link(link_path: str, rel_blob: str):
    """captures/<uid>/pages/<label>.<ext> -> the blob, for browsing snapshots by eye."""
    os.makedirs(os.path.dirname(link_path), exist_ok=True)
    try:
        os.symlink(os.path.join(settings.DATA_DIR, rel_blob), link_path)
    except FileExistsError:
        pass


def _hash_file(path: str):
    sha, md5, size = hashlib.sha256(), hashlib.md5(), 0
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            sha.update(chunk)
            md5.update(chunk)
            size += len(chunk)
    return sha.hexdigest(), md5.hexdigest(), size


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


def _dns_stdlib(host: str) -> dict:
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
    def __init__(self, context, task_id=None, source=None):
        self.context = context
        self.uid = str(uuid.uuid4())
        self.captures_dir = os.path.join(settings.DATA_DIR, "captures", self.uid, "pages")
        self.rows = []             # pending (Model, dict) rows - capture_id is added on write
        self.pending_blobs = {}    # sha256 -> crawl_blob row, written before the rows that use it
        self.blob_seen = set()
        self.blob_paths = {}       # sha256 -> path relative to DATA_DIR
        self.errors = []
        self.tasks = set()
        self.page_seq = {}         # page -> 0, 1, 2 ... in order of appearance
        self.docs = {}             # page -> latest main-frame document {sha, headers}
        self.snap_count = 0
        self.snap_urls = set()
        self.home_clean = {}       # page -> "pending" / "done"
        self.hosts = set()
        self.sourcemap_urls = set()
        self.endpoint_bodies = {}  # (method, host, path) -> sha256s of stored API bodies (polling cap)
        self.dom_state = {}        # page -> {"base", "nav_at", "last_cap", "failed"} for page-change capture
        self.last_html_sha = {}    # page -> sha256 of the last HTML saved for it
        self.dom_captures = 0
        self.pollers = set()
        self.refetches = 0
        self.ws_counts = {}
        self.capture_id = None
        self.finished = False
        self.flusher = None
        self.lock = asyncio.Lock()
        self.capture = {
            "capture_uid": self.uid, "task_id": task_id, "source": source,
            "started_at": _now(), "collector_version": COLLECTOR_VERSION,
            "network_label": settings.NETWORK_LABEL or None,
        }

    # ---------- wiring ----------

    def start(self):
        _current.set(self)
        for page in self.context.pages:  # attached late? pick up tabs that already exist
            self._watch(page)
        self.context.on("page", lambda p: self._guarded(self._watch, p))
        self.context.on("close", lambda _: self._guarded(self._on_session_end, "context_closed"))
        if self.context.browser:
            self.context.browser.on("disconnected",
                                    lambda _: self._guarded(self._on_session_end, "browser_disconnected"))
        self.flusher = asyncio.create_task(self._flush_forever())

    def _watch(self, page):
        self.page_seq.setdefault(page, len(self.page_seq))
        page.on("response", lambda r: self._spawn(self._on_response(r, page)))
        page.on("websocket", lambda ws: self._guarded(self._on_websocket, ws, page))
        page.on("download", lambda d: self._spawn(self._on_download(d, page)))
        page.on("framenavigated", lambda f: self._guarded(self._on_nav, f, page))
        poller = asyncio.create_task(self._run(self._watch_dom(page)))
        self.pollers.add(poller)
        poller.add_done_callback(self.pollers.discard)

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

    def _base(self, page) -> dict:
        return {"page_seq": self.page_seq.get(page), "page_url": page.url, "seen_at": _now()}

    async def _store_blob(self, data: bytes, ct: str, ext: str) -> str:
        ext = re.sub(r"\W", "", ext)[:8] or "bin"
        payload, marker = None, ""
        if ext == "html" and b";base64," in data:
            rewritten, images = await asyncio.to_thread(_split_inline_images, data)
            if images:
                for mime, image in images:  # stored first, so the HTML's references always resolve
                    await self._store_blob(image, mime, _ext(mime))
                payload, marker = rewritten, ".inl"
        sha, rel, ext, encoding, stored_size = await asyncio.to_thread(_write_blob, data, ext, payload, marker)
        self.blob_paths[sha] = rel
        if sha not in self.blob_seen:
            self.blob_seen.add(sha)
            self.pending_blobs[sha] = {"sha256": sha, "size": len(data), "content_type": (ct or "")[:255] or None,
                                       "ext": ext, "path": rel, "encoding": encoding,
                                       "stored_size": stored_size, "first_seen_at": _now()}
        return sha

    # ---------- network ----------

    @staticmethod
    def _body_plan(rtype, ct, status, clen, host):
        """None = fetch the body, otherwise the reason it is not stored."""
        if 300 <= status < 400:
            return "redirect"
        if rtype in SKIP_BYTES_TYPES or ct.lower().startswith(SKIP_BYTES_CT):
            return "skipped_media"
        if host and VENDOR_NO_BODY.search(host):
            return "vendor_skipped"
        limit = settings.MAX_IMAGE_BYTES if _is_image(rtype, ct) else settings.MAX_BODY_BYTES
        if clen is not None and clen > limit:
            return "too_large"
        return None

    async def _on_response(self, resp, page):
        req = resp.request
        rtype = req.resource_type
        quick = resp.headers  # no round trip; full headers are fetched below
        ct = quick.get("content-type", "")
        clen = int(quick["content-length"]) if quick.get("content-length", "").isdigit() else None
        host = urlparse(resp.url).hostname
        note = self._body_plan(rtype, ct, resp.status, clen, host)
        # Ask for the body FIRST: Chrome drops a document's bodies as soon as the page navigates.
        body_task = None if note else asyncio.ensure_future(
            asyncio.wait_for(resp.body(), timeout=settings.BODY_TIMEOUT_S))
        if body_task:
            body_task.add_done_callback(lambda t: t.cancelled() or t.exception())  # no "never retrieved" noise
        row = {**self._base(page), "request_url": resp.url, "host": host,
               "method": req.method, "resource_type": rtype, "status": resp.status,
               "content_type": ct[:255], "size": clen}
        try:
            try:
                req_headers = await req.all_headers()
            except Exception:
                req_headers = req.headers
            headers = await resp.all_headers()
            ct = headers.get("content-type", ct)
            row.update(content_type=ct[:255], request_headers=_safe_request_headers(req_headers),
                       headers=_safe_headers(headers))
            if req.method not in ("GET", "HEAD", "OPTIONS"):
                try:
                    row["post_fields"] = _field_names(req.post_data)
                except Exception:
                    pass  # binary body
            if req.redirected_from:
                row["redirect_chain"] = await self._redirect_chain(req, resp)

            if body_task:
                body, note = await self._read_body(body_task, req, req_headers)
                if body is not None:
                    row["size"] = len(body)
                    limit = settings.MAX_IMAGE_BYTES if _is_image(rtype, ct) else settings.MAX_BODY_BYTES
                    if not body:
                        note = "empty"
                    elif len(body) > limit:
                        note = "too_large"
                    elif rtype in ("xhr", "fetch") and self._over_polling_cap(req.method, resp.url, body, row):
                        note = "polling_cap"
                    else:
                        row["body_sha256"] = await self._store_blob(body, ct, _ext(ct, rtype, resp.url))
                        if rtype in ("script", "stylesheet"):
                            self._find_sourcemap(body, headers, resp.url, page)
        finally:
            if body_task and not body_task.done():
                body_task.cancel()
            row["body_note"] = note
            self.rows.append((CrawlRequest, row))  # keep the request even if cancelled at session end

        try:
            is_main_doc = rtype == "document" and resp.frame == page.main_frame
        except Exception:
            is_main_doc = False  # e.g. service-worker responses have no frame
        if is_main_doc and not 300 <= resp.status < 400 and resp.url.startswith(("http://", "https://")):
            self.docs[page] = {"sha": row.get("body_sha256"), "headers": row.get("headers")}
            host = urlparse(resp.url).hostname
            if host not in self.hosts and len(self.hosts) < settings.MAX_HOSTS:
                self.hosts.add(host)  # any status: some SPAs serve their home page as 404
                self._spawn(self._collect_host(resp, page, row.get("redirect_chain")))

    def _over_polling_cap(self, method, url, body, row) -> bool:
        """True when this endpoint already has MAX_BODIES_PER_ENDPOINT different bodies stored and this
        one is new. The row then keeps the body's hash in details (no bytes stored)."""
        p = urlparse(url)
        stored = self.endpoint_bodies.setdefault((method, p.hostname, p.path), set())
        sha = hashlib.sha256(body).hexdigest()
        if sha in stored or len(stored) < settings.MAX_BODIES_PER_ENDPOINT:
            stored.add(sha)
            return False
        row["details"] = {"sha256": sha}
        return True

    async def _read_body(self, body_task, req, req_headers):
        """(bytes, "ok") or, if Chrome lost it, one replay of a safe GET via the browser session."""
        try:
            return await body_task, "ok"
        except Exception as e:
            reason = "timeout" if isinstance(e, asyncio.TimeoutError) else \
                f"unavailable: {str(e).splitlines()[0][-80:]}" if str(e) else "unavailable"
        if req.method == "GET" and self.refetches < MAX_REFETCHES and not UNSAFE_REFETCH.search(req.url):
            self.refetches += 1
            try:
                # original headers (incl. auth) are only reused in memory, never stored
                hdrs = {k: v for k, v in req_headers.items()
                        if not k.startswith(":") and k.lower() not in ("host", "cookie", "content-length")}
                r = await self.context.request.get(req.url, headers=hdrs, fail_on_status_code=False,
                                                   ignore_https_errors=True,  # read-only replay; browser accepted it
                                                   timeout=settings.BODY_TIMEOUT_S * 1000)
                if r.ok:
                    return await r.body(), "refetched"
                reason += f"; refetch http {r.status}"
            except Exception as e:
                reason += f"; refetch failed: {str(e).splitlines()[0][:60]}"
        return None, reason

    async def _redirect_chain(self, req, resp):
        hops = [{"url": resp.url, "status": resp.status}]
        r = req.redirected_from
        while r:
            prev = await r.response()
            hops.append({"url": r.url, "status": prev.status if prev else None})
            r = r.redirected_from
        return list(reversed(hops))

    def _find_sourcemap(self, body: bytes, headers: dict, url: str, page):
        ref = headers.get("sourcemap") or headers.get("x-sourcemap")
        if not ref:
            found = SOURCEMAP_REF.findall(body[-4096:])
            ref = found[-1].decode(errors="ignore") if found else None
        if not ref or ref.startswith("data:"):
            return  # inline maps are already inside the stored bundle
        map_url = urljoin(url, ref)
        if map_url.startswith(("http://", "https://")) and map_url not in self.sourcemap_urls \
                and len(self.sourcemap_urls) < MAX_SOURCEMAPS:
            self.sourcemap_urls.add(map_url)
            self._spawn(self._fetch_extra("sourcemap", map_url, page, {"referenced_by": url}))

    def _on_websocket(self, ws, page):
        self.rows.append((CrawlRequest, {**self._base(page), "request_url": ws.url,
                                         "host": urlparse(ws.url).hostname, "method": "GET",
                                         "resource_type": "websocket"}))
        seq = self.page_seq.get(page)
        ws.on("framereceived", lambda p: self._guarded(self._on_frame, ws.url, seq, "received", p))
        ws.on("framesent", lambda p: self._guarded(self._on_frame, ws.url, seq, "sent", p))

    def _on_frame(self, ws_url, page_seq, direction, payload):
        n = self.ws_counts.get(ws_url, 0)
        if n >= WS_MAX_FRAMES:
            return
        self.ws_counts[ws_url] = n + 1
        is_binary = isinstance(payload, bytes)
        row = {"page_seq": page_seq, "ws_url": ws_url, "direction": direction,
               "is_binary": is_binary, "size": len(payload), "seen_at": _now()}
        if direction == "received":
            row["payload"] = base64.b64encode(payload[:WS_MAX_PAYLOAD]).decode() if is_binary \
                else payload[:WS_MAX_PAYLOAD]
        else:
            row["payload_keys"] = _field_names(payload)  # sent frames can carry login tokens
        self.rows.append((CrawlWsFrame, row))

    async def _on_download(self, download, page):
        path = await download.path()  # waits for the download the crawler/browser started
        sha, md5, size = await asyncio.to_thread(_hash_file, path)
        self.rows.append((CrawlRequest, {
            **self._base(page), "request_url": download.url, "host": urlparse(download.url).hostname,
            "method": "GET", "resource_type": "download", "size": size, "body_note": "hash_only",
            "details": {"filename": download.suggested_filename, "sha256": sha, "md5": md5},
        }))

    async def _fetch_extra(self, rtype, url, page, details=None):
        """Fetch a file the page itself never loads (site files, source maps) via the browser session."""
        try:
            # ignore_https_errors: the browser accepted the site's certificate, but this separate HTTP client
            # (Node TLS store) rejects some chains the browser trusts - seen on a real crawl
            r = await self.context.request.get(url, timeout=5000, fail_on_status_code=False, max_redirects=5,
                                               ignore_https_errors=True)
            ct = r.headers.get("content-type", "")
            row = {**self._base(page), "request_url": r.url, "host": urlparse(r.url).hostname,
                   "method": "GET", "resource_type": rtype, "status": r.status,
                   "content_type": ct[:255], "headers": _safe_headers(r.headers), "details": details}
            if not r.ok:
                row["body_note"] = f"http_{r.status}"
            else:
                body = await r.body()
                row["size"] = len(body)
                if not body:
                    row["body_note"] = "empty"
                elif rtype.startswith("site:") and "html" in ct.lower():
                    # "soft 404": the site answered robots.txt / security.txt / ... with its HTML page
                    row["body_note"] = "soft_404_html"
                    row["details"] = {**(details or {}), "sha256": hashlib.sha256(body).hexdigest()}
                elif len(body) > settings.MAX_BODY_BYTES:
                    row["body_note"] = "too_large"
                else:
                    row["body_sha256"] = await self._store_blob(body, ct, _ext(ct, "", r.url))
                    row["body_note"] = "ok"
            self.rows.append((CrawlRequest, row))
        except Exception as e:
            self._fail(f"fetch {rtype}", e)

    # ---------- snapshots ----------

    def _prefix(self, page) -> str:
        seq = self.page_seq.get(page, 0)
        return f"tab{seq}_" if seq else ""

    def _on_nav(self, frame, page):
        if frame != page.main_frame or not frame.url.startswith(("http://", "https://")):
            return
        url = frame.url
        self.capture.setdefault("first_url", url)
        self.capture["last_url"] = url
        now = time.monotonic()  # a new page: page-change detection starts from a fresh baseline
        self.dom_state[page] = {**self.dom_state.get(page, {}), "base": None, "nav_at": now, "last_cap": now}
        if _is_home(url) and page not in self.home_clean:
            self.home_clean[page] = "pending"
            self._spawn(self._home_clean(page))
        if url not in self.snap_urls:
            self._spawn(self._snapshot_when_settled(page, url))

    async def _snapshot_when_settled(self, page, url):
        await asyncio.sleep(2)  # let the SPA render; a newer navigation will take its own snapshot
        if page.is_closed() or page.url != url or url in self.snap_urls:
            return
        await self.snapshot(page, self._prefix(page) + _slug(url))

    async def _home_clean(self, page):
        """A second home snapshot once splash screens and popups have been dismissed."""
        await asyncio.sleep(settings.HOME_CLEAN_DELAY_S)
        if not page.is_closed() and _is_home(page.url):
            await self.snapshot(page, self._prefix(page) + "home_clean", force=True)
            self.home_clean[page] = "done"
        else:
            self.home_clean.pop(page, None)  # left home too early - try again on the next visit

    async def _window_globals(self, page):
        """Non-standard window property names (framework markers, config objects) - names only."""
        global _baseline_globals
        names = set(await page.evaluate("Object.getOwnPropertyNames(window)"))
        if _baseline_globals is None and self.context.browser:
            blank = await self.context.browser.new_context()  # separate session: invisible to the crawl
            try:
                # an https page (served locally, no network) so secure-context APIs are in the baseline
                await blank.route("**/*", lambda r: r.fulfill(body="<html></html>", content_type="text/html"))
                bp = await blank.new_page()
                await bp.goto("https://collector-baseline.invalid/")
                _baseline_globals = set(await bp.evaluate("Object.getOwnPropertyNames(window)"))
            finally:
                await blank.close()
        return sorted(names - (_baseline_globals or set()))

    async def _snapshot_file(self, data: bytes, ct: str, ext: str, label_file: str) -> str:
        sha = await self._store_blob(data, ct, ext)
        rel = self.blob_paths[sha]
        link = label_file + (".gz" if rel.endswith(".gz") else "")
        await asyncio.to_thread(_link, os.path.join(self.captures_dir, link), rel)
        return sha

    # ---------- page changes without navigation (drawers, modals) ----------

    @staticmethod
    def _big_change(before, after) -> bool:
        """Element count or text length moved by >= 15% (and a minimum absolute amount)."""
        elements = abs(after[0] - before[0]) >= max(30, 0.15 * before[0])
        text = abs(after[1] - before[1]) >= max(200, 0.15 * before[1])
        return elements or text

    async def _watch_dom(self, page):
        """Every DOM_POLL_S: read two numbers from the page (read-only). On a big change that is not a
        navigation, save the HTML only - no screenshot, no clicking, nothing left in the page."""
        while not self.finished and not page.is_closed():
            await asyncio.sleep(settings.DOM_POLL_S)
            state = self.dom_state.setdefault(page, {"base": None, "nav_at": 0.0, "last_cap": 0.0})
            try:
                signature = await page.evaluate(DOM_SIGNATURE_JS)
            except Exception as e:  # usually "page is navigating" - just try again next round
                if not state.get("failed"):
                    state["failed"] = True
                    self._fail("dom poll", e)
                continue
            now = time.monotonic()
            if state["base"] is None or now - state["nav_at"] < DOM_NAV_GRACE_S:
                state["base"] = signature
                continue
            if self._big_change(state["base"], signature) and now - state["last_cap"] >= settings.DOM_MIN_GAP_S \
                    and self.dom_captures < settings.MAX_DOM_CAPTURES:
                state["base"], state["last_cap"] = signature, now
                try:
                    await self._dom_capture(page)
                except Exception as e:  # one failed capture must not stop watching this tab
                    self._fail("dom capture", e)

    async def _dom_capture(self, page):
        html = (await page.content()).encode("utf-8", errors="replace")
        if page.is_closed() or hashlib.sha256(html).hexdigest() == self.last_html_sha.get(page):
            return  # identical to what is already saved for this tab
        self.snap_count += 1
        self.dom_captures += 1
        label = f"{self.snap_count:02d}_{self._prefix(page)}domchange"
        row = {**self._base(page), "phase_label": label, "page_kind": _page_kind(page.url)}
        row["rendered_sha256"] = await self._snapshot_file(html, "text/html", "html", f"{label}.html")
        self.last_html_sha[page] = row["rendered_sha256"]
        try:
            row["title"] = await page.title()
        except Exception:
            pass
        doc = self.docs.get(page, {})
        row.update(raw_sha256=doc.get("sha"), response_headers=doc.get("headers"))
        self.rows.append((CrawlPage, row))

    async def snapshot(self, page, label: str, force: bool = False):
        """Rendered HTML + screenshot(s) + that page's document headers, cookie names, window globals."""
        if page.is_closed() or (self.snap_count >= settings.MAX_SNAPSHOTS and not force):
            return
        url = page.url
        kind = _page_kind(url)
        self.snap_urls.add(url)
        self.snap_count += 1
        label = f"{self.snap_count:02d}_{label}"
        row = {**self._base(page), "phase_label": label, "page_kind": kind}

        try:
            try:
                html = await page.content()
            except Exception:
                await asyncio.sleep(1)  # "page is navigating" - try once more
                html = await page.content()
            row["title"] = await page.title()
            row["rendered_sha256"] = await self._snapshot_file(
                html.encode("utf-8", errors="replace"), "text/html", "html", f"{label}.html")
            self.last_html_sha[page] = row["rendered_sha256"]
        except Exception as e:
            self._fail(f"snapshot html {label}", e)
        try:
            shot = await page.screenshot(type="jpeg", quality=80, timeout=5000)
            row["screenshot_sha256"] = await self._snapshot_file(shot, "image/jpeg", "jpg", f"{label}.jpg")
        except Exception as e:
            self._fail(f"snapshot screenshot {label}", e)
        if kind in ("home", "cashier"):
            try:
                height = await page.evaluate(
                    "Math.max(document.documentElement.scrollHeight, document.body ? document.body.scrollHeight : 0)")
                width = (page.viewport_size or {}).get("width", 1920)
                shot = await page.screenshot(type="jpeg", quality=80, full_page=True, timeout=8000, clip={
                    "x": 0, "y": 0, "width": width, "height": max(1, min(height, FULLPAGE_MAX_HEIGHT))})
                row["fullpage_sha256"] = await self._snapshot_file(shot, "image/jpeg", "jpg", f"{label}_full.jpg")
            except Exception as e:
                self._fail(f"snapshot fullpage {label}", e)
        try:
            row["cookies"] = [{"name": c["name"], "domain": c["domain"]}
                              for c in await self.context.cookies(url)]
        except Exception as e:
            self._fail(f"snapshot cookies {label}", e)
        try:
            row["window_globals"] = await self._window_globals(page)
        except Exception as e:
            self._fail(f"snapshot globals {label}", e)

        doc = self.docs.get(page, {})
        row.update(raw_sha256=doc.get("sha"), response_headers=doc.get("headers"))
        self.rows.append((CrawlPage, row))
        await self.flush()

    # ---------- once per host ----------

    async def _doh(self, name, rtype):
        """DNS-over-HTTPS (JSON API) through the browser session; stdlib has no NS/MX/TXT lookup."""
        r = await self.context.request.get(
            "https://cloudflare-dns.com/dns-query", params={"name": name, "type": rtype},
            headers={"accept": "application/dns-json"}, timeout=5000)
        data = await r.json()
        return [a["data"].strip('"') for a in data.get("Answer", []) if a.get("type") == DNS_TYPES[rtype]]

    async def _dns_and_asn(self, host, ip):
        # ponytail: NS/MX/TXT asked for the host minus "www." - no public-suffix list for sub-subdomains
        zone = host[4:] if host.startswith("www.") else host
        records = await asyncio.gather(
            *(self._doh(host, t) for t in ("A", "AAAA", "CNAME")),
            *(self._doh(zone, t) for t in ("NS", "MX", "TXT")),
            return_exceptions=True)
        dns = {t: (v if isinstance(v, list) else None)
               for t, v in zip(("A", "AAAA", "CNAME", "NS", "MX", "TXT"), records)}
        asn = None
        if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", ip or ""):
            # Team Cymru IP-to-ASN over DNS: "13335 | 104.16.0.0/12 | US | arin | 2014-03-28"
            origin = await self._doh(".".join(reversed(ip.split("."))) + ".origin.asn.cymru.com", "TXT")
            if origin:
                num, prefix, country, registry, allocated = [x.strip() for x in origin[0].split("|")][:5]
                num = num.split()[0]
                names = await self._doh(f"AS{num}.asn.cymru.com", "TXT")
                asn = {"asn": num, "prefix": prefix, "country": country, "registry": registry,
                       "allocated": allocated, "as_name": names[0].split("|")[-1].strip() if names else None}
        return dns, asn

    async def _collect_host(self, resp, page, redirect_chain):
        """TLS / IP / ASN / DNS + served site files for one host that delivered a page."""
        parsed = urlparse(resp.url)
        host, origin = parsed.hostname, f"{parsed.scheme}://{parsed.netloc}"
        row = {"host": host, "first_url": resp.url, "first_status": resp.status,
               "redirect_chain": redirect_chain, "seen_at": _now()}

        try:
            addr = await resp.server_addr()
            row["server_ip"] = addr["ipAddress"] if addr else None
        except Exception as e:
            self._fail("server_addr", e)
        if not self.capture.get("user_agent"):  # once per session
            try:
                self.capture["user_agent"] = await page.evaluate("navigator.userAgent")
                self.capture["viewport"] = page.viewport_size
            except Exception as e:
                self._fail("user_agent", e)

        tls = {}
        try:
            tls["browser"] = await resp.security_details()
        except Exception as e:
            self._fail("security_details", e)
        if parsed.scheme == "https":
            try:
                tls.update(await asyncio.to_thread(_tls_info, host, parsed.port or 443))
            except Exception as e:
                self._fail("tls", e)
        row["tls"] = tls or None

        if settings.EXTERNAL_LOOKUPS:
            try:
                row["dns"], row["asn"] = await self._dns_and_asn(host, row.get("server_ip"))
            except Exception as e:
                self._fail("dns/asn", e)
            if "exit_ip" not in self.capture:  # once per session
                self.capture["exit_ip"] = None
                try:
                    r = await self.context.request.get("https://api.ipify.org?format=json", timeout=5000)
                    self.capture["exit_ip"] = (await r.json()).get("ip")
                except Exception as e:
                    self._fail("exit_ip", e)
        else:
            try:
                row["dns"] = await asyncio.to_thread(_dns_stdlib, host)
            except Exception as e:
                self._fail("dns", e)
        self.rows.append((CrawlHost, row))

        # Give the SPA a moment so <link rel=manifest/icon> exist, then fetch served files.
        await asyncio.sleep(3)
        links = []
        if not page.is_closed() and urlparse(page.url).hostname == host:
            try:
                links = await page.eval_on_selector_all(
                    "link[rel]", "els => els.map(e => [e.rel.toLowerCase(), e.href])")
            except Exception as e:
                self._fail("site links", e)
        http = [(rel, h) for rel, h in links if h.startswith(("http://", "https://"))]  # skip blob:/data:
        manifest = next((h for rel, h in http if "manifest" in rel), None)
        favicon = next((h for rel, h in http if "icon" in rel.split()), None)
        files = SITE_FILES + [("manifest.json", manifest or "/manifest.json"),
                              ("favicon", favicon or "/favicon.ico")]
        await asyncio.gather(*(self._fetch_extra(f"site:{name}", urljoin(origin, p), page)
                               for name, p in files))
        await self.flush()

    # ---------- persistence ----------

    async def _flush_forever(self):
        while True:
            await asyncio.sleep(settings.FLUSH_INTERVAL_S)
            await self.flush()

    async def flush(self):
        """Write pending blobs + rows (one transaction) in a worker thread."""
        async with self.lock:
            rows, self.rows = self.rows, []
            blobs, self.pending_blobs = self.pending_blobs, {}
            cap = dict(self.capture, error_count=len(self.errors), errors=self.errors[-200:])
            try:
                await asyncio.to_thread(self._write_db, rows, list(blobs.values()), cap)
            except Exception as e:
                self.pending_blobs.update(blobs)  # later rows may point at these blobs - retry them
                # ponytail: failed rows are dropped, not retried; add a retry queue if the DB flaps mid-crawl
                logger.warning(f"[collector] DB flush failed ({len(rows)} rows dropped): {e}")

    def _write_db(self, rows, blobs, cap):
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
            if blobs:  # insert-if-absent: another capture may already have stored the same file
                insert = pg_insert if engine.name == "postgresql" else sqlite_insert
                db.execute(insert(CrawlBlob).values(
                    [b | {"first_capture_id": self.capture_id} for b in blobs]
                ).on_conflict_do_nothing(index_elements=["sha256"]))
            db.add_all(model(**row, capture_id=self.capture_id) for model, row in rows)
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _on_session_end(self, reason):
        """The browser session closed (or crashed) without finish(): save what we have."""
        if not self.finished:
            asyncio.ensure_future(self._finalize(reason, None, snapshot=False))

    async def finish(self, extra: dict = None):
        """Optional: final snapshot of every open tab, store `extra` (e.g. forensic_store) as-is, flush."""
        await self._finalize("finished", extra, snapshot=True)

    async def _finalize(self, reason, extra, snapshot):
        if self.finished:
            return
        self.finished = True
        for poller in list(self.pollers):
            poller.cancel()
        try:
            if snapshot:
                for page in list(self.context.pages):
                    if not page.is_closed() and page.url.startswith(("http://", "https://")):
                        await self.snapshot(page, self._prefix(page) + "final", force=True)
            pending = [t for t in self.tasks if t is not asyncio.current_task()]
            if pending:
                _, still = await asyncio.wait(pending, timeout=FINISH_WAIT_S)
                for t in still:
                    t.cancel()
                await asyncio.gather(*still, return_exceptions=True)
            if self.flusher:
                self.flusher.cancel()
            self.capture.update(finished_at=_now(), end_reason=reason)
            seen = _now()
            for kind, payload in (extra or {}).items():
                self.rows.append((CrawlExtra, {"kind": kind, "seen_at": seen,
                                               "payload": json.loads(json.dumps(payload, default=str))}))
            await self.flush()
            logger.info(f"[collector] Capture {self.uid} stored ({reason})")
        except Exception as e:
            logger.warning(f"[collector] finalize failed: {e}")
        finally:
            if _current.get() is self:
                _current.set(None)


async def attach(context, task_id: int = None, source: str = "runner"):
    """Start passive capture on a Playwright BrowserContext. Returns a Collector, or None when
    disabled / not possible. Call right after the context is created, before its first page."""
    if not settings.ENABLED:
        return None
    try:
        c = Collector(context, task_id=task_id, source=source)
        c.start()
        return c
    except Exception as e:
        logger.warning(f"[collector] attach failed, crawl continues without capture: {e}")
        return None
