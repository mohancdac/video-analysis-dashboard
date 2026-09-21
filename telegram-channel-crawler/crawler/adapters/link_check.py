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

import functools
import hashlib
import re
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, urlunsplit

import requests
import urllib3
from requests.exceptions import (
    ConnectionError as ReqConnectionError, ReadTimeout, SSLError, TooManyRedirects,
)

# The unverified retry below is deliberate and reported in the result detail, so the
# per-request warning urllib3 prints for it is pure noise in the log.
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

#: Seconds for the certificate handshake. Separate from the page fetch and deliberately short:
#: the fingerprint is a bonus column, and a host that will not complete a handshake in this
#: long has already cost the probe its page-load budget.
CERT_TIMEOUT = 5


def _addresses(host):
    """Every address `host` resolves to, deduplicated, **IPv4 first**.

    The resolution already happens -- `check` does it to drop candidates with no DNS record
    and throws the answer away. An operator's hosts sharing one address is the cheapest link
    between two sites this system can draw, so it is worth the one line to keep.

    **IPv4 and nothing else.** `getaddrinfo` returns AAAA records as well, and ahead of the A
    records (RFC 6724 ordering), so a CDN-fronted host led the cell with
    `2606:4700:10::6814:179a` -- correct, and not an address an abuse desk, a hosting provider
    or a notice under the IT Rules is going to act on. This column exists to be acted on, so
    it carries the minimum a takedown authority needs and nothing beside it.

    An IPv6-only host therefore records no address at all. That is rare enough to accept and
    the document does not pretend otherwise -- the host is still listed everywhere else, with
    its verdict and the date it was checked.

    Several addresses is still normal: `link_check` asks about the apex and the `www` form,
    and a CDN answers the second with every edge it has. Measured on `allpanel.plus`: the apex
    is one EC2 instance, `www` is four CloudFront edges.
    """
    try:
        found = socket.getaddrinfo(host, None)
    except (socket.gaierror, OSError):
        return []
    # `getaddrinfo` yields one tuple per socket type, so each address arrives two or three
    # times; `dict.fromkeys` keeps the first of each and holds the order.
    unique = list(dict.fromkeys(item[4][0] for item in found if item[4]))
    return [address for address in unique if ":" not in address]


#: Second-level labels that are part of a suffix rather than a name, so `foo.co.uk` yields
#: `foo` and not `co`. Not a full public-suffix list: this names a hosting provider in one
#: word, and being wrong about an unusual suffix costs a slightly odd word, not a wrong fact.
_SUFFIX_LABELS = {"co", "com", "net", "org", "ac", "gov", "edu", "in"}


#: Where the registry lookup goes. ARIN redirects to whichever RIR actually holds the block,
#: so one URL covers RIPE and APNIC ranges too -- verified on a Cloudflare, an Amazon Jakarta
#: and a Microsoft address. Measured from this machine: ARIN 8-10s against `rdap.org`'s
#: 15-16s, which is why it is not the community bootstrapper.
RDAP_URL = "https://rdap.arin.net/registry/ip/{address}"

#: Short, because this is a bonus column on a document that has to be produced while somebody
#: waits. A registry that does not answer inside it leaves the provider unknown, which is the
#: honest outcome and costs the report nothing else.
RDAP_TIMEOUT = 6

#: Words that end an organisation's name without identifying it.
_ORG_NOISE = {"inc", "inc.", "llc", "ltd", "ltd.", "limited", "corp", "corp.", "corporation",
              "co", "co.", "company", "gmbh", "bv", "b.v.", "sa", "s.a.", "pvt", "private"}


def _provider(address):
    """One word for who holds `address`. `""` when nothing answers.

    **The registry first, reverse DNS second.** The word a takedown needs is the party a
    notice goes to, and that is what RDAP returns: `104.20.23.154` is `Cloudflare, Inc.`
    there and has no PTR record at all. Anycast CDN addresses usually have no reverse record,
    and those are most of this corpus -- so PTR alone left the column empty on exactly the
    hosts it exists for. It stays as the fallback for when the registry cannot be reached.

    **Never inferred.** An address that neither source answers for is reported as unknown; a
    provider guessed from an address range would be inventing the one fact this column
    supplies.

    Cached for the life of the process: several of an operator's sites sit behind one CDN, so
    the same address is asked about repeatedly within one report.
    """
    return _registry_provider(address) or _reverse_dns_provider(address)


@functools.lru_cache(maxsize=2048)
def _registry_provider(address):
    """The organisation RDAP names for this address, first word, or ""."""
    try:
        response = requests.get(RDAP_URL.format(address=address), timeout=RDAP_TIMEOUT,
                                headers={"Accept": "application/rdap+json"})
        if response.status_code != 200:
            return ""
        payload = response.json()
    except (requests.RequestException, ValueError):
        return ""

    for entity in payload.get("entities") or []:
        for item in (entity.get("vcardArray") or [None, []])[1]:
            if isinstance(item, list) and len(item) > 3 and item[0] == "fn":
                word = _first_word(item[3])
                if word:
                    return word
    # `name` is the network's label -- CLOUDFLARENET, MSFT -- and is a usable second best
    # when the block carries no organisation entity.
    return _first_word(payload.get("name"))


def _first_word(text):
    """"Cloudflare, Inc." -> "Cloudflare". "" for nothing usable."""
    for part in str(text or "").replace(",", " ").split():
        if part.strip(".").lower() not in _ORG_NOISE:
            return part.strip(".,")
    return ""


@functools.lru_cache(maxsize=2048)
def _reverse_dns(address):
    """The address's PTR name, or "". Cached: an operator's sites share a CDN's addresses.

    `gethostbyaddr` takes no timeout and `socket.setdefaulttimeout` does not apply to name
    resolution, so this is bounded by the system resolver's own retry policy.
    """
    try:
        return socket.gethostbyaddr(address)[0] or ""
    except (OSError, socket.herror, socket.gaierror):
        return ""


def _reverse_dns_provider(address):
    """The second-level label of the address's PTR name, or "".

    `ec2-3-171-76-67.compute-1.amazonaws.com` -> `amazonaws`.
    """
    labels = [part for part in _reverse_dns(address).lower().strip(".").split(".") if part]
    if len(labels) < 2:
        return ""
    word = labels[-2]
    if word in _SUFFIX_LABELS and len(labels) >= 3:
        word = labels[-3]
    return word


def _ptrs(addresses):
    """The reverse-DNS name of each address, index for index with `ip_addresses`.

    Collected in its own right, not only as a provider fallback: the name is what separates a
    shared delivery edge from the operator's own host, and it carries the CDN's point of
    presence with it -- `server-18-172-64-3.bom78.r.cloudfront.net` is Mumbai.
    """
    return [_reverse_dns(address) for address in addresses] if addresses else None


def _providers(addresses):
    """`_provider` for each address, **index for index** with `ip_addresses`.

    Parallel arrays rather than one structure, because the addresses are also what a "which
    other channels use this host" query reads, and a plain `TEXT[]` is what that query wants.
    They are built here, together, from one list -- the only place any of them is made.
    """
    return [_provider(address) for address in addresses] if addresses else None


def _certificate_sha256(host, port=443):
    """The SHA-256 of the host's TLS certificate in DER form, or None. Never raises.

    **The certificate is fetched without verification.** These hosts routinely serve expired
    and self-signed certificates, and `check` already retries the page that way for the same
    reason -- refusing to fingerprint one because it does not validate would drop the column
    on exactly the sites the report is about. The fingerprint identifies the certificate; it
    is not a statement that the certificate is trusted.
    """
    context = ssl._create_unverified_context()   # noqa: S323 - see the docstring
    try:
        with socket.create_connection((host, port), timeout=CERT_TIMEOUT) as raw:
            with context.wrap_socket(raw, server_hostname=host) as secure:
                der = secure.getpeercert(binary_form=True)
    except (OSError, ssl.SSLError, ValueError):
        return None
    return hashlib.sha256(der).hexdigest() if der else None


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
    final_url, page_title, elapsed_ms, ip_addresses, ip_providers, ip_ptr, cert_sha256.
    """
    base = {"target": target, "probed_url": None, "verdict": "unknown", "detail": "",
            "http_status": None, "final_url": None, "page_title": None, "elapsed_ms": None,
            "ip_addresses": None, "ip_providers": None, "ip_ptr": None,
            "cert_sha256": None}
    urls = _candidates(target)
    if not urls:
        return {**base, "detail": "empty target"}

    # Resolve up front and drop candidates whose host has no DNS record: NXDOMAIN is the
    # most common outcome here, and answering it from DNS avoids doomed connection attempts.
    # A host is only declared dead when *every* candidate host fails to resolve — the www.
    # form frequently exists where the apex does not.
    resolvable, unresolved, addresses = [], 0, []
    for url in urls:
        host = urlsplit(url).hostname
        if not host:
            continue
        found = _addresses(host)
        if not found:
            unresolved += 1
            continue
        addresses += [a for a in found if a not in addresses]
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
            # Only for a host that answered. A handshake with a dead host is a second timeout
            # for a column that would be empty anyway.
            fingerprint = (_certificate_sha256(answered or asked_host)
                           if last.get("verdict") in ("live", "blocked") else None)
            return {**base, **last, "ip_addresses": addresses or None,
                    "ip_providers": _providers(addresses), "ip_ptr": _ptrs(addresses),
                    "cert_sha256": fingerprint}
    return {**base, "probed_url": urls[0], "verdict": "dead", "detail": "host unreachable",
            "ip_addresses": addresses or None, "ip_providers": _providers(addresses),
            "ip_ptr": _ptrs(addresses)}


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
