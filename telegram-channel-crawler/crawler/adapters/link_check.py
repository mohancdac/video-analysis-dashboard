"""Website liveness probing for the Investigation page.

Investigators need to know which of the sites a channel promotes are still *up*: a live
betting portal is an active harm and a takedown target, a dead one is history. This module
answers that with one ordinary HTTP GET per target and classifies the outcome into four
buckets an analyst can act on.

Two deliberate choices:
  • Probes are always explicit (button-driven), never automatic on page load — the request
    goes out from the analyst's own machine/IP and the operator can see it in their logs.
  • A failed TLS handshake is *not* treated as "dead". These sites routinely run expired or
    self-signed certs; we retry without verification and say so in the detail, because
    "reachable, bad cert" is a materially different finding from "gone".

Moved from the flat `link_check.py`, which predates the `crawler/` package layout. This is
the only module that knows what `requests`/HTTP is for website liveness, the same role
`adapters/telegram/telethon_source.py` plays for MTProto — so it belongs in `adapters/`
alongside it, not in `presentation/`, even though its one caller today is a view.
"""

import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, urlunsplit

import requests
import urllib3
from requests.exceptions import (
    ConnectionError as ReqConnectionError, ReadTimeout, SSLError, TooManyRedirects,
)

# The unverified retry below is deliberate and reported in the result detail, so the
# per-request warning urllib3 prints for it is pure noise in the Streamlit log.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# A stock browser UA. Many gambling/betting hosts return 403 to anything that looks
# automated, which would otherwise be misreported as "blocked" for every single domain.
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/125.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

CONNECT_TIMEOUT = 5    # seconds to get a socket — a parked/black-holed host burns this
READ_TIMEOUT = 8       # seconds to get the first bytes back
TIMEOUT = (CONNECT_TIMEOUT, READ_TIMEOUT)
MAX_BODY = 16384       # bytes read before we bail — enough for <title>, never a full download
MAX_WORKERS = 12

VERDICTS = ("live", "blocked", "dead", "unknown")

_TITLE_RE = re.compile(rb"<title[^>]*>(.*?)</title>", re.I | re.S)


def _page_title(resp):
    """First 16 KB of the body → <title>. Reveals parked/seized/for-sale pages at a glance."""
    try:
        chunk = next(resp.iter_content(MAX_BODY), b"") or b""
    except Exception:
        return None
    m = _TITLE_RE.search(chunk)
    if not m:
        return None
    enc = resp.encoding or resp.apparent_encoding or "utf-8"
    try:
        title = m.group(1).decode(enc, errors="replace")
    except (LookupError, TypeError):
        title = m.group(1).decode("utf-8", errors="replace")
    return re.sub(r"\s+", " ", title).strip()[:200] or None


def _classify(status):
    """HTTP status → (verdict, detail). 4xx/5xx mean different things to an investigator:
    403/451 is the site refusing *us* (still operating), 404/410 is the page being gone."""
    if status < 400:
        return "live", f"HTTP {status} — responding"
    if status in (401, 403, 429):
        return "blocked", f"HTTP {status} — site is up but refused this request"
    if status == 451:
        return "blocked", "HTTP 451 — blocked for legal reasons"
    if status in (404, 410):
        return "dead", f"HTTP {status} — page not found"
    if status >= 500:
        return "dead", f"HTTP {status} — server error"
    return "unknown", f"HTTP {status}"


def _host_variants(host):
    """The host as given, plus its www./apex counterpart.

    This is not a nicety — it is the single biggest source of false "dead" verdicts. These
    operators park the apex domain on a registrar IP that answers DNS but never answers
    HTTP, and serve the actual site only from www.<domain> (or the reverse). The apex is
    what gets extracted from message text, so probing it alone reports a live betting
    portal as unreachable.
    """
    h = (host or "").lower()
    if not h:
        return []
    return [h, h[4:]] if h.startswith("www.") else [h, "www." + h]


def _candidates(target):
    """Probe URLs to try in order: https before http (bare domains only), apex before www.

    Plenty of these hosts never got a certificate and only answer on port 80, so a bare
    domain is tried on both schemes. An explicit http:// or https:// URL is respected as
    written — only its host is varied.
    """
    t = (target or "").strip()
    if not t:
        return []
    sp = urlsplit(t)
    if sp.scheme in ("http", "https"):
        schemes, host = [sp.scheme], sp.netloc
        rest = urlunsplit(("", "", sp.path, sp.query, ""))
    else:
        schemes = ["https", "http"]
        host, _, tail = t.partition("/")
        rest = f"/{tail}" if tail else ""
    out = []
    for scheme in schemes:
        for h in _host_variants(host):
            url = f"{scheme}://{h}{rest}"
            if url not in out:
                out.append(url)
    return out


def _attempt(session, url, verify=True):
    """One GET.

    A result carrying `_retry` is a *provisional* failure: this particular host/scheme did
    not answer, but another candidate still might. Only when every candidate has been tried
    does the last provisional result become the verdict — with its own reason, so the
    analyst sees "connection timed out" rather than a generic failure.
    """
    started = time.monotonic()
    try:
        resp = session.get(url, headers=HEADERS, timeout=TIMEOUT, allow_redirects=True,
                           stream=True, verify=verify)
    except SSLError:
        if verify:
            out = _attempt(session, url, verify=False)
            if out and out.get("verdict") == "live":
                out["detail"] = f"{out['detail']} (invalid/expired TLS certificate)"
            return out
        return {"verdict": "dead", "detail": "TLS handshake failed", "probed_url": url,
                "_retry": True}
    except ReadTimeout:
        return {"verdict": "dead", "detail": f"no response within {READ_TIMEOUT}s",
                "probed_url": url, "_retry": True}
    except TooManyRedirects:
        return {"verdict": "unknown", "detail": "redirect loop", "probed_url": url}
    except ReqConnectionError as exc:
        msg = str(exc).lower()
        if any(s in msg for s in ("name or service not known", "nodename nor servname",
                                  "getaddrinfo failed", "temporary failure in name resolution",
                                  "no address associated")):
            detail = "domain does not resolve (no DNS record)"
        elif "connection refused" in msg:
            detail = "nothing listening on that port (connection refused)"
        elif "timed out" in msg or "timeout" in msg:
            detail = f"host accepted no connection within {CONNECT_TIMEOUT}s (parked or firewalled)"
        elif "connection reset" in msg:
            detail = "connection reset by the server"
        else:
            detail = "could not connect"
        return {"verdict": "dead", "detail": detail, "probed_url": url, "_retry": True}
    except Exception as exc:
        return {"verdict": "unknown", "detail": f"{type(exc).__name__}: {exc}"[:200],
                "probed_url": url, "_retry": True}

    verdict, detail = _classify(resp.status_code)
    title = _page_title(resp) if verdict in ("live", "blocked") else None
    resp.close()
    return {
        "verdict": verdict,
        "detail": detail,
        "probed_url": url,
        "http_status": resp.status_code,
        "final_url": resp.url if resp.url != url else None,
        "page_title": title,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
    }


def check(target):
    """Probes one website. Always returns a dict; never raises.

    Keys: target, probed_url, verdict (live/blocked/dead/unknown), detail, http_status,
    final_url, page_title, elapsed_ms.
    """
    base = {"target": target, "probed_url": None, "verdict": "unknown", "detail": "",
            "http_status": None, "final_url": None, "page_title": None, "elapsed_ms": None}
    urls = _candidates(target)
    if not urls:
        return {**base, "detail": "empty target"}

    # Resolve up front and drop candidates whose host has no DNS record: NXDOMAIN is the
    # most common outcome here, and answering it from DNS avoids doomed connection attempts.
    # A host is only declared dead when *every* candidate host fails to resolve — the www.
    # form frequently exists where the apex does not.
    resolvable, unresolved = [], 0
    for url in urls:
        host = urlsplit(url).hostname
        if not host:
            continue
        try:
            socket.getaddrinfo(host, None)
        except socket.gaierror:
            unresolved += 1
            continue
        except Exception:
            pass
        resolvable.append(url)
    if not resolvable:
        return {**base, "probed_url": urls[0], "verdict": "dead",
                "detail": "domain does not resolve (no DNS record)"}

    asked_host = (urlsplit(urls[0]).hostname or "").lower()
    with requests.Session() as session:
        session.max_redirects = 5
        last = None
        for url in resolvable:
            out = _attempt(session, url)
            if not out:
                continue
            last = out
            if not out.pop("_retry", False):
                break
        if last:
            # Say so when the site answered on a different host than the one in the message:
            # "works, but only on www." is a finding, not a footnote.
            answered = (urlsplit(last.get("probed_url") or "").hostname or "").lower()
            if last.get("verdict") in ("live", "blocked") and answered and answered != asked_host:
                last["detail"] = f"{last['detail']} — answers on {answered}"
            return {**base, **last}
    return {**base, "probed_url": urls[0], "verdict": "dead", "detail": "host unreachable"}


def check_many(targets, on_result=None):
    """Probes targets concurrently. Calls on_result(done, total, result) as each lands."""
    targets = list(dict.fromkeys(t for t in targets if t))
    results = []
    if not targets:
        return results
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(targets))) as pool:
        for done, res in enumerate(pool.map(check, targets), start=1):
            results.append(res)
            if on_result:
                on_result(done, len(targets), res)
    return results
