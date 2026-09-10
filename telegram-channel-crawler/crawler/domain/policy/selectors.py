"""What counts as the same identifier, across every source that feeds the index.

The index joins a Telegram channel to a website to an APK **through the selector**, so this
module is the whole join. If two producers reduce the same value differently, the edge silently
does not exist — and a missing edge in a reverse lookup looks exactly like an honest "nothing
found". That failure is invisible, which is why normalization is centralised here rather than
left to each producer, and why `intel` ingest normalizes on receipt (see `docs/unified-index.md`).

**Normalizing is not the same as cleaning.** The normalized form is a join key and nothing
else; the raw spelling is kept alongside it because the raw spelling is evidence. A hostname
carrying a word joiner, a title in mathematical-bold, a defanged `hxxps://` — those are
deliberate acts, and an analyst needs to see what was actually posted.

Per-kind rules exist because the kinds genuinely differ. The two that bite:

* **Case is not always noise.** A Telegram handle is case-insensitive — the live data holds
  `ZAGREBIAN` in one run and `zagrebian` in another for the same channel — so it folds. A
  base58 crypto address is *not*: folding it produces a string that is no longer a usable
  address, and the export exists to be acted on.
* **A URL folds only down to its host.** Referral codes live in the path and query
  (`/register?ref=AbC123`) and are case-sensitive. Folding the whole URL merges two affiliates
  into one, which is precisely the distinction the URL selector exists to preserve.
"""

import re
import unicodedata

from crawler.domain.extraction.website_query import normalize_host

#: The selector vocabulary. Producers submitting a kind absent from here are rejected rather
#: than having the value dropped — a producer emitting something we do not model should find
#: out on the first batch, not discover months later that nothing it sent was searchable.
DOMAIN = "domain"
URL = "url"
UPI = "upi"
WALLET = "wallet"
PHONE = "phone"
EMAIL = "email"
TG_HANDLE = "tg_handle"
TG_INVITE = "tg_invite"
IMAGE_SHA256 = "image_sha256"

#: Reserved for the producers that do not exist yet. Listed now because the ingest contract
#: rejects unknown kinds, and a producer should not need a schema change to start sending the
#: signal that clusters operators best (see `docs/unified-index.md`).
ANALYTICS_ID = "analytics_id"
TLS_CERT_SHA256 = "tls_cert_sha256"
FAVICON_SHA256 = "favicon_sha256"
IP_ADDRESS = "ip_address"
ASN = "asn"
NAMESERVER = "nameserver"
WHOIS_EMAIL = "whois_email"
MERCHANT_ID = "merchant_id"
APK_CERT_SHA256 = "apk_cert_sha256"
APK_SHA256 = "apk_sha256"
PACKAGE_NAME = "package_name"

KINDS = frozenset({
    DOMAIN, URL, UPI, WALLET, PHONE, EMAIL, TG_HANDLE, TG_INVITE, IMAGE_SHA256,
    ANALYTICS_ID, TLS_CERT_SHA256, FAVICON_SHA256, IP_ADDRESS, ASN, NAMESERVER,
    WHOIS_EMAIL, MERCHANT_ID, APK_CERT_SHA256, APK_SHA256, PACKAGE_NAME,
})

#: Kinds whose value is a hex digest. Folded and length-checked, because a truncated or
#: prefixed hash that still looks plausible would join two unrelated things.
_HEX_KINDS = frozenset({IMAGE_SHA256, TLS_CERT_SHA256, FAVICON_SHA256, APK_CERT_SHA256,
                        APK_SHA256})

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_NON_DIGIT_RE = re.compile(r"\D")
_ETH_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
_INVITE_RE = re.compile(r"(?:joinchat/|\+)([A-Za-z0-9_-]{16,})")
_HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{4,32}$")

#: An E.164 number is at most 15 digits. Shorter than 7 and it is a short code, an amount or a
#: date that the phone regex swept up — neither identifies anybody.
_PHONE_MIN, _PHONE_MAX = 7, 15


class UnknownSelectorKind(ValueError):
    """A kind outside `KINDS`. Raised at the ingest boundary, never swallowed."""


def _fold(text):
    """NFKC, casefold, invisible characters removed.

    NFKC before casefold for the reason `extractors.fold_text` gives: operators write in
    fullwidth and mathematical alphabets, and casefold alone leaves those untouched.
    """
    folded = unicodedata.normalize("NFKC", text or "").casefold()
    return "".join(c for c in folded if unicodedata.category(c) not in ("Cf", "Cc")).strip()


def normalize(kind, value):
    """The join key for `value` as a `kind`, or `""` when it is not usable as one.

    Returns `""` rather than raising for a malformed *value*, because this runs over stored
    data where malformed rows are ordinary and must not interrupt a projection. An unknown
    *kind* does raise — that is a producer sending something we cannot index, which is a
    different problem and must not pass silently.
    """
    if kind not in KINDS:
        raise UnknownSelectorKind(kind)

    text = (value or "").strip()
    if not text:
        return ""

    if kind in (DOMAIN, NAMESERVER):
        return normalize_host(text)

    if kind == URL:
        return _normalize_url(text)

    if kind == WALLET:
        return _normalize_wallet(text)

    if kind == PHONE:
        digits = _NON_DIGIT_RE.sub("", text)
        digits = digits.lstrip("0")
        return digits if _PHONE_MIN <= len(digits) <= _PHONE_MAX else ""

    if kind == TG_HANDLE:
        handle = _fold(text).lstrip("@")
        handle = handle.rsplit("/", 1)[-1]
        return handle if _HANDLE_RE.match(handle) else ""

    if kind == TG_INVITE:
        match = _INVITE_RE.search(text)
        # Case is preserved: an invite hash is an opaque token and folding it makes it
        # unusable, exactly as for a base58 address.
        return match.group(1) if match else ""

    if kind in _HEX_KINDS:
        digest = _fold(text).replace(":", "").replace(" ", "")
        return digest if _HEX64_RE.match(digest) else ""

    if kind == IP_ADDRESS:
        return _fold(text).strip("[]")

    # upi, email, analytics_id, asn, whois_email, merchant_id, package_name — case-insensitive
    # identifiers with no internal structure worth parsing here.
    return _fold(text)


def _normalize_url(text):
    """Scheme and host folded, path and query left exactly as posted.

    The asymmetry is the point: `HTTPS://YesSpin1.com/Register?ref=AbC` and
    `https://yesspin1.com/Register?ref=AbC` are one link, but `?ref=AbC` and `?ref=abc` are
    two affiliates. Folding the whole URL would merge them and destroy the single most useful
    thing the URL selector carries.
    """
    host = normalize_host(text)
    if not host:
        return ""
    stripped = re.sub(r"^\s*[A-Za-z][A-Za-z0-9+.\-]*:", "", text).lstrip("/")
    stripped = stripped.split("@")[-1] if "@" in stripped.split("/")[0] else stripped
    remainder = ""
    for sep in ("/", "?", "#"):
        index = stripped.find(sep)
        if index != -1:
            remainder = stripped[index:]
            break
    remainder = remainder.rstrip("/") if remainder in ("/",) else remainder
    return host + remainder


def _normalize_wallet(text):
    """Whitespace stripped; case preserved except for Ethereum-style hex.

    Base58 (BTC, LTC, TRX) is case-sensitive and folding produces a string that is no longer a
    valid address — the export is meant to be acted on, so the stored form has to stay usable.
    Ethereum's mixed case is a checksum over an address that is itself case-insensitive, so
    folding is safe there and prevents the same address appearing twice.
    """
    address = "".join((text or "").split())
    return address.lower() if _ETH_RE.match(address) else address


def is_known(kind):
    """Whether `kind` is in the vocabulary. For callers that want to filter, not fail."""
    return kind in KINDS


# ------------------------------------------------------------------------ what did they paste?
#: Kinds an analyst can reasonably paste into one box, most specific first. Order is the
#: whole rule: `0x` + 40 hex is only ever an Ethereum address, while almost anything survives
#: `normalize_host`, so domain must be tried last or it would swallow every other kind.
# IMAGE_SHA256 before APK_SHA256 only to fix an order: a bare 64-hex string is equally a
# creative hash and an installer hash, and nothing in the string can say which. Both are
# offered, images first because there are two orders of magnitude more of them.
_DETECTION_ORDER = (IMAGE_SHA256, APK_SHA256, TG_INVITE, WALLET, UPI, EMAIL, TG_HANDLE,
                    PHONE, URL, DOMAIN)

_TME_RE = re.compile(r"(?:t\.me|telegram\.me|telegram\.dog)/", re.I)
_HAS_PATH_RE = re.compile(r"[^/]/[^/]|[?#]")
_MOSTLY_DIGITS_RE = re.compile(r"^[+\d][\d\s()\-]{5,}$")


class Guess:
    """One interpretation of a pasted string: which kind, reduced to what, and why.

    `why` is shown to the analyst rather than kept for debugging. A lookup that guesses wrong
    and silently returns nothing is indistinguishable from a selector that genuinely is not in
    the index — the same invisible miss the normalization rules exist to prevent — so the
    interface has to say what it decided and offer the alternatives.
    """

    __slots__ = ("kind", "value", "why")

    def __init__(self, kind, value, why):
        self.kind, self.value, self.why = kind, value, why

    def __repr__(self):
        return f"Guess({self.kind!r}, {self.value!r})"

    def __eq__(self, other):
        return (isinstance(other, Guess) and self.kind == other.kind
                and self.value == other.value)


def detect(text, extractors=None):
    """Every kind `text` could plausibly be, best first, as `Guess` objects.

    Returns a list rather than one answer because several readings are genuinely valid:
    `merchant@okaxis` is a UPI handle, but `ops@example.com` is an email, and the two differ
    only by whether the part after `@` is a known payment handle or carries a TLD. Handing the
    caller the ranking — and letting the analyst pick another — makes a wrong first guess
    recoverable instead of a silent empty result.

    `extractors` is injected so the domain layer keeps its stdlib-only contract while still
    using the crawler's own patterns; the caller passes
    `crawler.domain.extraction.extractors`. Absent, the structural rules below still work and
    only the crypto-address and UPI-handle checks are skipped.
    """
    raw = (text or "").strip()
    if not raw:
        return []

    guesses = []
    for kind in _DETECTION_ORDER:
        why = _matches_kind(kind, raw, extractors)
        if not why:
            continue
        value = normalize(kind, raw)
        if value:
            guesses.append(Guess(kind, value, why))
    return guesses


def _matches_kind(kind, raw, extractors):
    """Why `raw` could be a `kind`, or "" if it could not."""
    lowered = raw.lower()

    if kind in (IMAGE_SHA256, APK_SHA256):
        if not _HEX64_RE.match(lowered.replace(":", "")):
            return ""
        return ("64 hex characters" if kind == IMAGE_SHA256
                else "64 hex characters — could equally be an APK")

    if kind == TG_INVITE:
        return "a Telegram invite link" if _INVITE_RE.search(raw) else ""

    if kind == WALLET:
        if extractors is None:
            return ""
        for article, name, pattern in (("an", "Ethereum", "ETH_RE"), ("a", "Bitcoin", "BTC_RE"),
                                       ("a", "Tron", "TRX_RE"), ("a", "Litecoin", "LTC_RE")):
            regex = getattr(extractors, pattern, None)
            if regex is not None and regex.fullmatch(raw):
                return f"{article} {name} address"
        return ""

    if kind == UPI:
        # Restricted to the known payment-handle list, which is what separates a VPA from a
        # truncated email. A bare word@word rule would claim both.
        if extractors is None or "@" not in raw:
            return ""
        handle = lowered.rsplit("@", 1)[-1]
        known = getattr(extractors, "UPI_PSP_HANDLES", set())
        return f"@{handle} is a UPI payment handle" if handle in known else ""

    if kind == EMAIL:
        if extractors is None:
            return "contains @ and a domain" if "@" in raw and "." in raw else ""
        regex = getattr(extractors, "EMAIL_RE", None)
        return "an email address" if regex is not None and regex.fullmatch(raw) else ""

    if kind == TG_HANDLE:
        if _TME_RE.search(raw) and not _INVITE_RE.search(raw):
            return "a t.me link"
        return "an @username" if raw.startswith("@") else ""

    if kind == PHONE:
        return "digits in phone-number form" if _MOSTLY_DIGITS_RE.match(raw) else ""

    if kind == URL:
        # Only when a path or query is present. Without one it is the host alone, and
        # searching that as a URL would miss every stored link that carries a path.
        return "a URL with a path" if _HAS_PATH_RE.search(raw) else ""

    if kind == DOMAIN:
        # Last, and deliberately permissive: normalize_host copes with ports, defanging,
        # invisible characters and both IDN forms, so this is the catch-all reading.
        return "a website" if "." in raw else ""

    return ""


__all__ = ["ANALYTICS_ID", "APK_CERT_SHA256", "APK_SHA256", "ASN", "DOMAIN", "EMAIL",
           "FAVICON_SHA256", "Guess", "IMAGE_SHA256", "IP_ADDRESS", "KINDS", "MERCHANT_ID",
           "NAMESERVER", "PACKAGE_NAME", "PHONE", "TG_HANDLE", "TG_INVITE", "TLS_CERT_SHA256",
           "UPI", "URL", "UnknownSelectorKind", "WALLET", "WHOIS_EMAIL", "detect", "is_known",
           "normalize"]


def tme_link(username=None, invite_hash=None):
    """Best working t.me link for a channel, or "" when we have none.

    Deliberately never emits https://t.me/c/<id>. That form is an in-app deep link for
    private channels: it needs a message id (t.me/c/<id>/<msg>), only opens in the Telegram
    client, and only works for existing members — in a browser it is always a dead page.
    A private channel's one shareable link is the invite we discovered it through.
    """
    if username:
        return f"https://t.me/{str(username).lstrip('@')}"
    if invite_hash:
        return f"https://t.me/+{invite_hash}"
    return ""
