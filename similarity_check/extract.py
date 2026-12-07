"""
One crawl (crawl_capture + its rows and blobs) -> the website it belongs to + a set of (kind, value)
parameters. Read-only on the collector's data. Which kinds exist and how much each counts: score.KINDS.
"""
import csv
import hashlib
import io
import json
import os
import re
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import urlparse

from crawler_engine.collector.collector import CASHIER_URL, read_blob
from crawler_engine.collector.enrich import SHARED_HOSTING_SUFFIXES
from crawler_engine.collector.models import (
    CrawlBlob, CrawlCapture, CrawlHost, CrawlPage, CrawlRequest, DomainLookup
)

EXTRACTOR_VERSION = "6"

# --- domains -------------------------------------------------------------------------------------

# ponytail: short list of 2-level public suffixes instead of the full Public Suffix List
# (tldextract is not installed). Add a suffix here if a site under it is mis-grouped.
TWO_LEVEL_SUFFIXES = {
    "co.in", "net.in", "org.in", "firm.in", "gen.in", "ind.in", "co.uk", "org.uk", "com.au", "net.au",
    "co.nz", "com.br", "com.cn", "com.hk", "com.sg", "com.my", "com.ph", "com.pk", "com.bd", "com.np",
    "com.lk", "co.za", "co.id", "co.th", "com.vn", "com.tr", "com.mx", "com.ar", "co.jp", "co.kr",
    "on.aws", "com.co", "io.in", *SHARED_HOSTING_SUFFIXES,
}
# Generic second level under a 2-letter country TLD (x.com.in, x.gov.br, x.co.ke): never a website itself.
GENERIC_SLDS = {"com", "co", "net", "org", "gov", "edu", "ac"}


def reg_domain(host: str) -> str:
    host = (host or "").lower().strip(".").split(":")[0]
    if not host or re.fullmatch(r"[\d.]+|\[?[0-9a-f:]+\]?", host):
        return host
    parts = host.removeprefix("www.").split(".")  # www.cloudfront.net is Amazon's, not a customer's
    two_level = ".".join(parts[-2:]) in TWO_LEVEL_SUFFIXES or \
        (len(parts) > 2 and parts[-2] in GENERIC_SLDS and len(parts[-1]) == 2)
    n = 3 if two_level else 2
    return ".".join(parts[-n:])


def url_domain(url: str) -> str:
    return reg_domain(urlparse(url or "").hostname or "")


# Analytics / ads / fonts / public CDNs / chat and payment SaaS: never evidence as a *host*
# (their account IDs are still extracted below - those are what identify an operator).
VENDOR_DOMAINS = {
    "google.com", "google.co.in", "googletagmanager.com", "google-analytics.com", "googleapis.com",
    "gstatic.com", "doubleclick.net", "googleadservices.com", "googlesyndication.com", "youtube.com",
    "facebook.com", "facebook.net", "fbcdn.net", "instagram.com", "twitter.com", "x.com", "tiktok.com",
    "tiktokw.us", "clarity.ms", "bing.com", "hotjar.com", "yandex.ru", "cloudflare.com",
    "cloudflareinsights.com", "jsdelivr.net", "jquery.com", "unpkg.com", "fontawesome.com",
    "amplitude.com", "sentry.io", "intercom.io", "intercomcdn.com", "customer.io", "gist.build",
    "pusher.com", "ipify.org", "tawk.to", "livechatinc.com", "onesignal.com", "cloudfront.net",
    "amazonaws.com", "on.aws", "recaptcha.net", "hcaptcha.com", "telegram.org", "t.me", "wa.me",
    "whatsapp.com", "apple.com", "seondnsresolve.com", "adform.net",
    "akamaized.net", "akamaihd.net", "akamai.net", "fastly.net", "azureedge.net", "b-cdn.net",
    "w3.org", "github.com", "signal.me", "signal.org",
    # placeholders (RFC 2606) and reference links: in every developer's code, never an operator's site
    "example.com", "example.net", "example.org", "wikipedia.org",
}
# Loaded on deposit pages but not a payment service of the operator: a CMS, cloud storage, embeds,
# a public gateway every merchant uses. Never an ownership clue.
NOT_CASHIER = {"sanity.io", "aliyuncs.com", "yandex.com", "kick.com", "nfl.com", "contentabc.com", "ocms.cloud",
               "razorpay.com"}
# Link shorteners / link pages redirect to anyone's site: never an alias of the site they led to.
SHORTENERS = {"bit.ly", "t.co", "goo.gl", "tinyurl.com", "cutt.ly", "rb.gy", "is.gd", "linktr.ee", "shorturl.at",
              "ow.ly", "rebrand.ly", "s.id", "tiny.cc", "wa.link"}
# CDN networks whose IPs and name servers are shared by thousands of unrelated sites.
CDN_ASNS = {"13335", "20940", "16625", "16509", "54113", "15169", "8075", "209242", "396982"}

# --- identifier patterns (account IDs, contacts, payment handles) --------------------------------

ID_PATTERNS = {
    "gtm": re.compile(r"\bGTM-[A-Z0-9]{5,9}\b"),
    "ga": re.compile(r"\b(?:G-[A-Z0-9]{8,12}|UA-\d{4,10}-\d{1,4})\b"),
    "gads": re.compile(r"\bAW-\d{9,11}\b"),
    "adsense": re.compile(r"\bca-pub-\d{16}\b"),
    "fbpixel": re.compile(r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{12,17})|facebook\.com/tr/?\?id=(\d{12,17})"
                          r"|facebook\.net/signals/config/(\d{12,17})"),
    "tiktok": re.compile(r"[?&]sdkid=([A-Z0-9]{16,24})|ttq\.load\(\s*['\"]([A-Z0-9]{16,24})"),
    "clarity": re.compile(r"clarity\.ms/tag/([a-z0-9]{8,12})\b"),
    "hotjar": re.compile(r"hotjar-(\d{6,9})\.js|\bhjid\s*:\s*(\d{6,9})"),
    "tawk": re.compile(r"tawk\.to/(?:chat/)?([0-9a-f]{24})"),
    "intercom": re.compile(r"widget\.intercom\.io/widget/([a-z0-9]{8})|\bapp_id\s*[:=]\s*['\"]([a-z0-9]{8})['\"]"),
    "sentry": re.compile(r"\b(o\d{4,10})\.ingest\.(?:[a-z]{2}\.)?sentry\.io/(?:api/)?(\d{3,10})"),
    "firebase": re.compile(r"\b([a-z0-9-]{4,40})\.(?:firebaseapp\.com|firebaseio\.com)\b"),
    "onesignal": re.compile(r"\bappId\s*:\s*['\"]([0-9a-f-]{36})['\"]"),
    "telegram": re.compile(r"(?:\bt\.me|telegram\.me|telegram\.dog)/(?:joinchat/|\+|s/)?([A-Za-z0-9_]{5,32})\b"),
    "whatsapp": re.compile(r"(?:wa\.me/|whatsapp\.com/send/?\?phone=|whatsapp://send\?phone=)\+?(\d{8,15})"),
    # from the user's patterns.py (account-level IDs only; presence-only patterns name a tool, not an owner)
    "yandex": re.compile(r"mc\.yandex\.(?:ru|com)/(?:watch/|metrika/tag\.js\?id=)(\d{6,10})"
                         r"|\bym\(\s*(\d{6,10})\s*,\s*['\"]init"),
    "linkedin": re.compile(r"_linkedin_partner_id\s*=\s*['\"]?(\d{4,10})"),
    "segment": re.compile(r"analytics\.load\(\s*['\"]([A-Za-z0-9]{20,40})['\"]"),
    "mixpanel": re.compile(r"mixpanel\.init\(\s*['\"]([a-f0-9]{32})['\"]"),
    "heap": re.compile(r"heap\.load\(\s*['\"]?(\d{6,12})"),
    "amplitude": re.compile(r"amplitude\.getInstance\(\)\.init\(\s*['\"]([a-f0-9]{32})['\"]"),
    "hubspot": re.compile(r"js(?:-eu1)?\.hs-scripts\.com/(\d{5,10})\.js"),
    "drift": re.compile(r"drift\.load\(\s*['\"]([a-z0-9]{10,14})['\"]"),
    "clicky": re.compile(r"clicky_site_ids\.push\(\s*(\d{6,12})\s*\)"),
    "marketo": re.compile(r"Munchkin\.init\(\s*['\"](\d{3}-[A-Z]{3}-\d{3})['\"]"),
}
# Technology fingerprints (from the user's patterns.py): weak "same stack" evidence, scored by rarity.
TECH_PATTERNS = {name: re.compile(rx) for name, rx in {
    "wordpress": r"wp-content/|wp-includes/", "drupal": r"Drupal\.settings", "joomla": r"/media/jui/|Joomla!",
    "wix": r"static\.parastorage\.com|wixBiSession", "webflow": r"data-wf-site", "shopify": r"cdn\.shopify\.com",
    "react": r"React\.createElement|_reactRootContainer|__REACT_DEVTOOLS", "vue": r"__VUE__|data-v-[a-f0-9]{8}",
    "angular": r"ng-version=", "svelte": r"__svelte|svelte-[a-z0-9]{6}", "next_js": r"__NEXT_DATA__|/_next/static/",
    "nuxt": r"__NUXT__|/_nuxt/", "gatsby": r"___gatsby", "jquery": r"jquery[.-]\d[\d.]*(?:\.min)?\.js|jQuery v\d",
    "bootstrap": r"bootstrap[.-]\d[\d.]*(?:\.min)?\.(?:css|js)", "material_ui": r"MuiButton|@mui/material",
    "gsap": r"gsap\.min\.js|TweenMax", "socket_io": r"socket\.io(?:\.min)?\.js|/socket\.io/\?EIO=",
    "stomp": r"\bStomp\.(?:over|client)\(", "new_relic": r"NREUM|nr-data\.net", "datadog": r"DD_RUM|datadoghq",
    "asp_net": r"__VIEWSTATE",
}.items()}

# IANA list of every top-level domain (similarity_check/tlds.txt): tells "beta2.vip" from "config.json".
with open(os.path.join(os.path.dirname(__file__), "tlds.txt")) as _f:
    TLDS = {line.strip().lower() for line in _f if line.strip() and not line.startswith("#")}
# A domain named inside code or a response: in a URL (//host) or as a whole quoted string ("host").
# Unquoted member access like this.data / e.next (DATA, NEXT are TLDs too) never matches.
NAMED_DOMAIN = re.compile(r"//([a-z0-9-]+(?:\.[a-z0-9-]+)+)|[\"'`]([a-z0-9-]+(?:\.[a-z0-9-]+)+)[\"'`]", re.I)
# TLDs that are also everyday property names ("user.name", "sdk.name", "lcp.id", "client.stream"): as a bare
# quoted string they are code; only a //host URL counts for them.
# ponytail: a real mirror like "x.name" quoted in a list is lost; add list-context detection if that shows up.
CODE_WORD_TLDS = {"name", "id", "email", "map", "stream", "data", "next"}
# Third-party library chunks (Sentry SDK, bundled node_modules, polyfills): their quoted strings are the
# library's own (attribute names, docs links), never the operator's mirror list. IDs are still read from them.
LIBRARY_FILE = re.compile(r"(?:^|[/._-])(?:vendors?|sentry|polyfills?|framework)(?:[._-]|$)", re.I)
LIVECHAT = re.compile(r"(?:__lc\.license|\blicense)\s*[:=]\s*['\"]?(\d{7,9})\b")
TELEGRAM_NOT_ACCOUNTS = {"share", "addstickers", "socks", "proxy", "joinchat", "iv", "setlanguage",
                         "addlist", "addemoji", "addtheme", "boost", "confirmphone", "login"}  # t.me/<word>/... links
VERIFY_META = re.compile(
    r"<meta[^>]+(?:name|property)=['\"](google-site-verification|facebook-domain-verification|"
    r"yandex-verification|msvalidate\.01|p:domain_verify|ahrefs-site-verification)['\"][^>]*>", re.I)
META_CONTENT = re.compile(r"content=['\"]([^'\"]{6,120})['\"]", re.I)
VERIFY_TXT = re.compile(r"^((?:google|facebook-domain|yandex|apple-domain|ms)[\w-]*verification[=:].+)$", re.I)
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]{2,64}@(?:[A-Za-z0-9-]*[A-Za-z][A-Za-z0-9-]*\.)+[A-Za-z]{2,10}\b")
EMAIL_NOISE = re.compile(r"example\.|sentry|wixpress|domain\.com|email\.com|\.(png|jpe?g|gif|svg|webp)$", re.I)
UPI = re.compile(r"\b[A-Za-z0-9._-]{3,64}@(?:ybl|ibl|axl|paytm|ptyes|ptsbi|pthdfc|ptaxis|okaxis|okhdfcbank|"
                 r"okicici|oksbi|upi|apl|yapl|axisbank|icici|sbi|hdfcbank|kotak|idfcbank|freecharge|"
                 r"jupiteraxis|fam|slice|naviaxis|superyes|airtel|ikwik|indus|federal|aubank|pnb|"
                 r"barodampay|unionbank|cnrb|yesbank|rbl|dbs|abfspay|waicici|wahdfcbank|wasbi|waaxis)\b(?![.\w])")
TRON = re.compile(r"(?<![\w])T[1-9A-HJ-NP-Za-km-z]{33}(?![\w])")
EVM = re.compile(r"(?<![\w])0x[a-fA-F0-9]{40}(?![\w])")

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def is_tron_address(addr: str) -> bool:
    """Base58Check: 0x41 prefix + 4-byte double-SHA256 checksum (random 34-char IDs fail this)."""
    n = 0
    for ch in addr:
        n = n * 58 + B58.index(ch)
    raw = n.to_bytes(25, "big") if n.bit_length() <= 200 else b""
    return len(raw) == 25 and raw[0] == 0x41 and \
        hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()[:4] == raw[21:]


# Random-looking window globals (obfuscators, per-build names) say nothing about the software.
RANDOM_NAME = re.compile(r"^(?=.*\d)[a-z0-9]{6,}$|^[0-9a-f]{16,}$|^\d+$|^.{40,}$")
DOMAIN_PART = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.(?!json$|gz$|js$|css$|html?$|php$|xml$|txt$|png$|svg$)[a-z]{2,10}$", re.I)
CSS_CLASS = re.compile(r'\sclass="([^"]{1,2000})"')
GENERATED_CLASS = re.compile(r"^(?:css|sc|jsx|svelte|emotion|tw)-|\d.*[a-z].*\d|^[a-z]{1,2}$|__[\w-]{5,}$|^_", re.I)
API_ID_PART = re.compile(r"^(?:\d+|[0-9a-f]{8,}|[0-9a-f-]{32,36}|[A-Za-z0-9_-]{20,})$")
COMMON_HEADERS = {
    "date", "content-type", "content-length", "content-encoding", "vary", "server", "etag", "age", "via",
    "cache-control", "expires", "pragma", "last-modified", "accept-ranges", "alt-svc", "connection",
    "strict-transport-security", "x-content-type-options", "x-frame-options", "x-xss-protection",
    "set-cookie", "content-security-policy", "referrer-policy", "permissions-policy", "nel",
    "report-to", "access-control-allow-origin", "access-control-allow-credentials", "x-cache",
    "transfer-encoding", "keep-alive", "location", "priority",
}
MAX_SCAN_BYTES = 8 * 1024 * 1024


# --- seed-account filter -------------------------------------------------------------------------

def load_seed_tokens(path: str) -> set:
    """E-mails, phone numbers and usernames of the crawl's own seed accounts (never evidence).
    Only these three columns are read; passwords in the same file are never touched."""
    tokens = set()
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                for col in ("E-mail ID", "Mobile Number", "Username"):
                    v = (row.get(col) or "").strip().lower()
                    if len(v) >= 4 and v not in ("n/a", "na", "none"):
                        tokens.add(v)
                        if col == "Mobile Number":
                            tokens.add(re.sub(r"\D", "", v)[-10:])
    except FileNotFoundError:
        pass
    return tokens


# --- screenshot hash (in-house, Pillow only) ------------------------------------------------------

def dhash(image_bytes: bytes) -> int:
    """64-bit difference hash of a screenshot: same layout/colours -> few differing bits."""
    from PIL import Image
    img = Image.open(io.BytesIO(image_bytes)).convert("L").resize((9, 8), Image.LANCZOS)
    px = list(img.getdata())
    return sum(1 << i for i, (r, c) in enumerate((r, c) for r in range(8) for c in range(8))
               if px[r * 9 + c] > px[r * 9 + c + 1])


# --- extraction ----------------------------------------------------------------------------------

def _text(data: bytes) -> str:
    return data[:MAX_SCAN_BYTES].decode("utf-8", "ignore")


def _api_path(method: str, url: str, brand: str) -> str:
    """'GET /account/v2/books/reddy888.com/banners' -> 'GET /account/v2/books/{domain}/banners'"""
    path = urlparse(url).path
    # '/dkh/api/webapi/Login' -> '/api/webapi/Login': operators put their own proxy name in front of
    # the shared webapi backend. ponytail: only /api/webapi/; extend if other platforms do the same.
    i = path.find("/api/webapi/")
    if i > 0:
        path = path[i:]
    parts = []
    for p in path.split("/"):
        if not p:
            continue
        if API_ID_PART.match(p):
            p = "{id}"
        elif DOMAIN_PART.match(p) or (brand and brand in p.lower()):
            p = "{domain}"
        parts.append(p)
    return f"{method or 'GET'} /" + "/".join(parts)


def _title_pattern(title: str, brand: str) -> str:
    """'Reddy888 Official Site | Online Casino' -> 'official site | online casino' (brand removed)."""
    def is_brand(word):
        w = re.sub(r"\W", "", word)
        return brand in w or (len(w) >= 4 and w in brand)
    words = [w for w in (title or "").lower().split() if not is_brand(w)]
    return " ".join(words) if len(words) >= 3 else ""


# A file holding this many IDs of one kind is a multi-brand platform config, not one operator's setup.
MULTI_TENANT_IDS = 3


def _ids_from(text: str, add, src: str, contacts=False, emails=False, financial=False):
    """Identifiers in one text. src = where it came from (a blob sha, or "url"); IDs from a file
    that lists >= MULTI_TENANT_IDS IDs of one kind get src "multi:<sha>" (platform-wide, see score.py)."""
    found = []
    for kind, rx in ID_PATTERNS.items():
        if kind in ("telegram", "whatsapp") and not contacts:
            continue
        for m in rx.finditer(text):
            groups = [g for g in m.groups() if g] if m.groups() else []
            v = "/".join(groups) if kind == "sentry" else (groups[0] if groups else m.group(0))
            if kind in ("gtm", "ga") and not (re.search(r"\d", v[2:]) and re.search(r"[A-Z]", v[2:])) \
                    and not v.startswith("UA-"):
                continue  # e.g. "G-TRANSFORMS": a word, not an ID
            if kind == "telegram" and v.lower() in TELEGRAM_NOT_ACCOUNTS:
                continue
            found.append((kind, v.lower() if kind in ("telegram", "firebase") else v))
    if "livechat" in text.lower():
        found += [("livechat", m.group(1)) for m in LIVECHAT.finditer(text)]
    if emails:
        for m in EMAIL.finditer(text):
            email = m.group(0).lower()
            if not EMAIL_NOISE.search(email) and url_domain("http://" + email.split("@")[1]) not in VENDOR_DOMAINS:
                found.append(("email", email))
    if financial:
        found += [("upi", m.group(0).lower()) for m in UPI.finditer(text)]
        found += [("wallet", m.group(0)) for m in TRON.finditer(text) if is_tron_address(m.group(0))]
        found += [("wallet", m.group(0).lower()) for m in EVM.finditer(text)]
    per_kind = Counter(k for k, _ in set(found))
    for kind, v in found:
        add(kind, v, f"multi:{src}" if src != "url" and per_kind[kind] >= MULTI_TENANT_IDS else src)


def _named_domains(text: str, own: set) -> set:
    """Registrable domains named in a text (mirror lists, hard-coded API/backup hosts), real TLDs only,
    minus the site's own domains and vendors. score.py links two sites when one names the other."""
    out = set()
    for m in NAMED_DOMAIN.finditer(text):
        host = (m.group(1) or m.group(2)).lower()
        tld = host.rsplit(".", 1)[-1]
        if tld in TLDS and (m.group(1) or tld not in CODE_WORD_TLDS):
            d = reg_domain(host)
            if len(d.split(".")[0]) >= 2 and d not in own and d not in VENDOR_DOMAINS:
                out.add(d)
    return out


# ponytail: a file naming this many domains is treated as a platform-wide list (every brand of a white-label
# platform), like MULTI_TENANT_IDS; a real mirror list in a big bundle can cross it. Tune on real data.
MULTI_MENTIONS = 30


def _mentions(text: str, own: set, add, src: str):
    named = _named_domains(text, own)
    for d in named:
        add("mention", d, f"multi:{src}" if len(named) >= MULTI_MENTIONS else src)


def _tech(text: str, add):
    for name, rx in TECH_PATTERNS.items():
        if rx.search(text):
            add("tech", name)


# A certificate naming this many registrable domains is a shared hosting certificate (e.g. the old
# Cloudflare "sni*.cloudflaressl.com" ones): unrelated customers, never owner evidence.
SHARED_CERT_DOMAINS = 20


def _platform_cert(names) -> bool:
    """A certificate the host shares with all its customers: Cloudflare's sni*.cloudflaressl.com, or a
    hosting platform's wildcard (*.cloudfront.net) - same cert and key on every site there."""
    return any("cloudflaressl.com" in n or n.lstrip("*.") in SHARED_HOSTING_SUFFIXES for n in names)


def _cert_history(session, own: set, add):
    """Certificate-transparency answers stored by the collector's enrich.py (latest per domain and source):
    every domain that ever shared a certificate with this site -> "domain"; certspotter also gives the
    certificate and public-key hashes -> "cert", "pubkey" (the same private key on two sites)."""
    latest = {}
    for lk in session.query(DomainLookup).filter(DomainLookup.domain.in_(own), DomainLookup.status == "ok",
                                                 DomainLookup.source.in_(("crtsh", "certspotter"))) \
            .order_by(DomainLookup.fetched_at):
        latest[(lk.domain, lk.source)] = lk
    for (_, source), lk in latest.items():
        for cert in lk.payload if isinstance(lk.payload, list) else []:
            if source == "crtsh":
                names = f"{cert.get('common_name') or ''}\n{cert.get('name_value') or ''}".split()
            else:
                names = cert.get("dns_names") or []
            domains = {reg_domain(n.lstrip("*.")) for n in names} - {""}
            if len(domains) >= SHARED_CERT_DOMAINS or _platform_cert(names):
                continue
            for d in domains:
                add("domain", d, source)
            if source == "certspotter":
                if cert.get("cert_sha256"):
                    add("cert", cert["cert_sha256"], source)
                if cert.get("pubkey_sha256"):
                    add("pubkey", cert["pubkey_sha256"], source)


def rejected_value(kind: str, value: str) -> bool:
    """A value an older extractor stored that today's rules reject: kept in the database, skipped by scoring
    (re-extracting needs the crawl files, which are not on every machine)."""
    return (kind == "upi" and not UPI.fullmatch(value)) or (kind == "cashier_host" and value in NOT_CASHIER) or \
        (kind == "telegram" and value in TELEGRAM_NOT_ACCOUNTS)


def site_identity(cap, pages, requests):
    """-> (domain, aliases): the crawl's website and the other domains that redirected into it."""
    domain = url_domain(pages[0].page_url)
    aliases = set()
    for r in requests:  # a page-0 document that redirected into the site: those domains are aliases
        if r.resource_type == "document" and r.page_seq == 0 and r.redirect_chain and url_domain(r.request_url) == domain:
            for hop in r.redirect_chain:
                hop_url = hop.get("url") if isinstance(hop, dict) else hop
                aliases.add(url_domain(hop_url))
    # JavaScript / meta-refresh redirect: the crawl's first navigation was another domain, yet the first
    # snapshot (taken 2 s later) is already on this one. HTTP redirect_chain never shows these.
    aliases.add(url_domain(cap.first_url))
    return domain, aliases - ({"", domain} | VENDOR_DOMAINS | SHORTENERS)


def own_domains(session, capture_ids) -> set:
    """The crawls' own domains + aliases (what _cert_history looks up), CDN / vendor sites excluded:
    what enrich.py should look up - never every third-party host the browser touched."""
    out = set()
    for cap in session.query(CrawlCapture).filter(CrawlCapture.id.in_(list(capture_ids))):
        pages = session.query(CrawlPage).filter_by(capture_id=cap.id).order_by(CrawlPage.id).limit(1).all()
        if not pages:
            continue
        docs = session.query(CrawlRequest).filter_by(capture_id=cap.id, resource_type="document", page_seq=0).all()
        domain, aliases = site_identity(cap, pages, docs)
        if domain not in VENDOR_DOMAINS:
            out |= {domain} | aliases
    return out


def extract(session, capture_id: int, seed_tokens=frozenset()):
    """-> None if the crawl never loaded a page, else
    {"domain", "aliases", "title", "values": {(kind, value): {sources}}}."""
    cap = session.get(CrawlCapture, capture_id)
    pages = session.query(CrawlPage).filter_by(capture_id=capture_id).order_by(CrawlPage.id).all()
    if cap is None or not pages:
        return None
    requests = session.query(CrawlRequest).filter_by(capture_id=capture_id).order_by(CrawlRequest.id).all()
    hosts = session.query(CrawlHost).filter_by(capture_id=capture_id).order_by(CrawlHost.id).all()
    shas = {r.body_sha256 for r in requests} | {p.rendered_sha256 for p in pages} | \
           {p.screenshot_sha256 for p in pages}
    blob_path = dict(session.query(CrawlBlob.sha256, CrawlBlob.path).filter(CrawlBlob.sha256.in_(shas - {None})))

    def body(sha):
        try:
            return read_blob(blob_path[sha]) if sha in blob_path else None
        except OSError:
            return None

    domain, aliases = site_identity(cap, pages, requests)
    own = {domain} | aliases
    brand = domain.split(".")[0].lower()
    home = next((p for p in pages if p.phase_label.endswith("home_clean")), None) or \
        next((p for p in pages if p.page_kind == "home"), None) or pages[0]

    values = {}  # (kind, value) -> sources: blob sha / "url" / "multi:<sha>" (identifiers only)

    def add(kind, value, src=None):
        value = str(value).strip()
        low = value.lower()
        if value and not any(t in low for t in seed_tokens):
            sources = values.setdefault((kind, value), set())
            if src and len(sources) < 5:
                sources.add(src)

    # Infrastructure: TLS certificate, names in it, non-CDN IP, DNS - only the site's own hosts.
    for d in own:
        add("domain", d)
    for h in hosts:
        if reg_domain(h.host) not in own:
            continue
        tls, asn, dns = h.tls or {}, h.asn or {}, h.dns or {}
        if not _platform_cert(tls.get("san") or []):
            if tls.get("sha256"):
                add("cert", tls["sha256"])
            for name in tls.get("san") or []:
                add("domain", reg_domain(name.lstrip("*.")))
        if h.server_ip and asn.get("asn") and str(asn["asn"]) not in CDN_ASNS:
            add("ip", h.server_ip)
        if dns.get("NS"):
            add("ns", ",".join(sorted(n.rstrip(".").lower() for n in dns["NS"])))
        for mx in dns.get("MX") or []:
            mx_domain = reg_domain(str(mx).split()[-1].rstrip("."))
            if mx_domain not in ("google.com", "googlemail.com", "outlook.com", "zoho.com", "zoho.in"):
                add("mx", mx_domain)
        for txt in dns.get("TXT") or []:
            m = VERIFY_TXT.match(str(txt).strip('"'))
            if m:
                add("verify", m.group(1))
    _cert_history(session, own, add)

    # Network: hosts, API shape, bundles, favicon, identifiers in URLs and bodies.
    url_text, cashier_hosts, other_hosts = [], set(), set()
    for r in requests:
        rd = reg_domain(r.host or urlparse(r.request_url).hostname or "")
        url_text.append(r.request_url)
        third_party = rd not in own and rd not in VENDOR_DOMAINS
        if third_party and rd:
            add("host", rd)
            (cashier_hosts if CASHIER_URL.search(r.page_url or "") else other_hosts).add(rd)
            if any(v is None and not k.startswith(":") and "cookie" not in k for k, v in (r.request_headers or {}).items()):
                add("auth_host", rd)  # got the logged-in user's token (value redacted): the account backend
        if r.resource_type in ("xhr", "fetch") and rd not in VENDOR_DOMAINS and r.status and r.status < 400:
            add("api", _api_path(r.method, r.request_url, brand))
        for name in (r.headers or {}) if r.resource_type == "document" and rd in own else ():
            if name not in COMMON_HEADERS and not name.startswith(("cf-", "x-amz", "x-goog")):
                add("header", name)
        if not r.body_sha256:
            continue
        if r.resource_type in ("script", "stylesheet") and rd not in VENDOR_DOMAINS and \
                not r.request_url.startswith(("blob:", "data:")):
            add("bundle", r.body_sha256)
        if r.resource_type == "site:favicon":
            add("favicon", r.body_sha256)
        ct = (r.content_type or "").lower()
        is_gtm = "googletagmanager.com/gtm.js" in r.request_url
        if (r.resource_type == "script" and (rd not in VENDOR_DOMAINS or is_gtm)) or "json" in ct or \
                r.resource_type in ("document", "xhr", "fetch"):
            data = body(r.body_sha256)
            if data:
                text = _text(data)
                is_data = "json" in ct or r.resource_type in ("document", "xhr", "fetch")
                _ids_from(text, add, r.body_sha256, contacts=True, emails=is_data,
                          financial=is_data and not is_gtm)
                if not LIBRARY_FILE.search(urlparse(r.request_url).path):
                    _mentions(text, own, add, r.body_sha256)
                if r.resource_type == "script":
                    _tech(text, add)
    _ids_from("\n".join(url_text), add, "url")
    for rd in cashier_hosts - other_hosts - NOT_CASHIER:  # loaded only on deposit/wallet pages: payment gateways
        add("cashier_host", rd)

    # Pages: rendered HTML (identifiers, verification tags, DOM skeleton), screenshot, globals, cookies.
    for p in pages:
        for g in p.window_globals or []:
            if not RANDOM_NAME.match(g):
                add("global", g)
        for c in p.cookies or []:
            if c.get("name") and not RANDOM_NAME.match(c["name"]):
                add("cookie", c["name"])
    seen = set()
    for p in pages:
        if not p.rendered_sha256 or p.rendered_sha256 in seen:
            continue
        seen.add(p.rendered_sha256)
        html = body(p.rendered_sha256)
        if not html:
            continue
        html = _text(html)
        _ids_from(html, add, p.rendered_sha256, contacts=True, emails=True, financial=True)
        _mentions(html, own, add, p.rendered_sha256)
        _tech(html, add)
        for m in VERIFY_META.finditer(html):
            c = META_CONTENT.search(m.group(0))
            if c:
                add("verify", f"{m.group(1).lower()}={c.group(1)}")
        for m in CSS_CLASS.finditer(html):  # the DOM's design vocabulary (template fingerprint)
            for c in m.group(1).split():
                if not GENERATED_CLASS.search(c) and not RANDOM_NAME.match(c):
                    add("css_class", c)
    if _title_pattern(home.title, brand):
        add("title", _title_pattern(home.title, brand))
    shot = body(home.screenshot_sha256) if home.screenshot_sha256 else None
    if shot:
        add("shot", f"{dhash(shot):016x}")

    return {"domain": domain, "aliases": sorted(aliases), "title": home.title, "values": values}

