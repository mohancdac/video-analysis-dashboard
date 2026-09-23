"""Investigation indicators, extracted with context -- not every string counted.

WHY THIS EXISTS. ioc_extraction_service answers "what strings are in this
PDF": every URL, every domain, every hash. That is the right question for
full-text search, and the wrong one for intelligence. It is why
drive.google.com (where the report itself is stored), telegram.me (the
link domain, not the channel) and fonts.googleapis.com rose to the top of
"most repeated" -- they genuinely are the most repeated strings, and they
tell an analyst nothing.

This module answers a different question: which entities in this report
are INVESTIGATION indicators, and what kind. It runs alongside the IOC
extractor, writes to its own table, and changes nothing about search.

WHAT IT ADDS OVER RAW EXTRACTION:

  * UPI IDs, which the IOC extractor drops entirely -- "1248064646@ybl"
    matches neither the email pattern (no dot-TLD after @) nor the
    Telegram username pattern (@ybl is too short). Detected here by PSP
    handle, so it can never collide with an email address.
  * A role on every entity: TARGET (an investigation subject) or
    INFRASTRUCTURE (where the report lives, how it was delivered, what
    rendered it). Infrastructure is stored, not discarded -- it is simply
    never ranked as intelligence.
  * Hash classification by report context: an APK hash and a website
    fingerprint are different indicators and are never pooled.
  * An occurrence count, which the IOC table cannot express (it is UNIQUE
    per document/type/value, so a value appearing 40 times is one row).
  * The section heading a value appeared under, so "Merchant Details" is
    recorded as CONTEXT for a UPI ID rather than becoming an indicator
    itself.

Extraction runs over the document's stored `extracted_text`, so the whole
archive can be reprocessed without re-reading a single PDF.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.modules.historical_migration.normalization import normalize_indicator

# --------------------------------------------------------------------- #
# Entity types and roles
# --------------------------------------------------------------------- #

ENTITY_UPI = "upi_id"
ENTITY_BANK_ACCOUNT = "bank_account"
ENTITY_IFSC = "ifsc"
ENTITY_WEBSITE = "website"
ENTITY_WEBSITE_SHA256 = "website_sha256"
ENTITY_APK_SHA256 = "apk_sha256"
ENTITY_SHA256 = "sha256"
ENTITY_PACKAGE_NAME = "package_name"
ENTITY_TELEGRAM_CHANNEL = "telegram_channel"
ENTITY_WHATSAPP_NUMBER = "whatsapp_number"
ENTITY_WHATSAPP_LINK = "whatsapp_link"
ENTITY_PHONE = "phone"
ENTITY_EMAIL = "email"

#: An investigation subject: rank it, correlate it, show it.
ROLE_TARGET = "target"
#: Real, but not intelligence: report storage, delivery links, CDNs,
#: fonts. Kept for provenance and deliberately never ranked.
ROLE_INFRASTRUCTURE = "infrastructure"

ENTITY_LABELS = {
    ENTITY_UPI: "UPI ID",
    ENTITY_BANK_ACCOUNT: "Bank Account",
    ENTITY_IFSC: "IFSC Code",
    ENTITY_WEBSITE: "Website",
    ENTITY_WEBSITE_SHA256: "Website Fingerprint (SHA-256)",
    ENTITY_APK_SHA256: "APK SHA-256",
    ENTITY_SHA256: "SHA-256 (unclassified)",
    ENTITY_PACKAGE_NAME: "Android Package",
    ENTITY_TELEGRAM_CHANNEL: "Telegram Channel",
    ENTITY_WHATSAPP_NUMBER: "WhatsApp Number",
    ENTITY_WHATSAPP_LINK: "WhatsApp Link",
    ENTITY_PHONE: "Phone Number",
    ENTITY_EMAIL: "Email Address",
}

#: The analysis categories the UI is organised around.
CATEGORIES = {
    "payment": (ENTITY_UPI, ENTITY_BANK_ACCOUNT, ENTITY_IFSC),
    "website": (ENTITY_WEBSITE, ENTITY_WEBSITE_SHA256),
    "telegram": (ENTITY_TELEGRAM_CHANNEL,),
    "whatsapp": (ENTITY_WHATSAPP_NUMBER, ENTITY_WHATSAPP_LINK),
    "android": (ENTITY_APK_SHA256, ENTITY_PACKAGE_NAME),
    "contact": (ENTITY_PHONE, ENTITY_EMAIL),
}


# --------------------------------------------------------------------- #
# UPI
# --------------------------------------------------------------------- #

#: Real UPI PSP handles. A suffix allowlist, NOT a generic "@something"
#: rule -- that is precisely what keeps ordinary email addresses out.
#: "name@paytm" is a UPI ID; "name@paytm.com" is an email, and the dot in
#: the suffix alone rules it out before this set is even consulted.
UPI_HANDLES = frozenset({
    "ybl", "okaxis", "oksbi", "okhdfcbank", "okicici", "paytm", "apl", "ibl",
    "axl", "upi", "airtel", "airtelpaymentsbank", "abfspay", "axisbank", "axisb",
    "barodampay", "cnrb", "cboi", "dbs", "dlb", "fbl", "federal", "freecharge",
    "hdfcbank", "hsbc", "icici", "idbi", "idfcbank", "indus", "jio", "jkb",
    "kbl", "kmb", "kotak", "kvb", "lvb", "mahb", "obc", "payzapp", "pingpay",
    "pnb", "psb", "rbl", "sbi", "sib", "tjsb", "tmb", "uboi", "uco", "unionbank",
    "united", "utbi", "ubi", "vijb", "yesbank", "yesbankltd", "yapl",
    "naviaxis", "ptaxis", "ptsbi", "ptyes", "ptybl", "slc", "timecosmos",
    "waaxis", "wahdfcbank", "waicici", "wasbi", "seyes", "superyes", "goaxb",
})

_UPI_CANDIDATE = re.compile(r"\b([A-Za-z0-9][A-Za-z0-9.\-_]{1,64})@([A-Za-z][A-Za-z0-9]{1,24})\b")

# --------------------------------------------------------------------- #
# Payment, messaging, hashes
# --------------------------------------------------------------------- #

_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
#: Account numbers only with an explicit label -- a bare 11-digit run is
#: far more likely to be a phone number, an order id or a page artefact.
_BANK_ACCOUNT = re.compile(
    r"(?:a/?c|acct|account)\s*(?:no\.?|number|#)?\s*[:\-]?\s*(\d{9,18})\b", re.IGNORECASE
)

_WA_LINK = re.compile(
    r"(?:https?://)?(?:wa\.me/|wa\.link/|api\.whatsapp\.com/send\?phone=|chat\.whatsapp\.com/)([A-Za-z0-9+_-]+)",
    re.IGNORECASE,
)
#: A phone number stated near the word WhatsApp. The window is what makes
#: it a WhatsApp number rather than just a number.
_WA_CONTEXT = re.compile(
    r"whatsapp[^\n]{0,60}?(\+?\d[\d\s\-()]{7,17}\d)", re.IGNORECASE
)

_TG_LINK = re.compile(
    r"(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/(\+?[A-Za-z0-9_]{3,64})", re.IGNORECASE
)
_TG_USERNAME = re.compile(r"(?<![\w@])@([A-Za-z][A-Za-z0-9_]{4,31})\b")

_SHA256 = re.compile(r"\b[a-fA-F0-9]{64}\b")
_PACKAGE = re.compile(r"\b(?:[a-z][a-z0-9_]*\.){2,}[a-z][a-z0-9_]*\b")
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_URL = re.compile(r"https?://[^\s\"'<>)\]]+", re.IGNORECASE)
_BARE_DOMAIN = re.compile(
    r"\b(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,24}\b"
)

#: Context words that identify what a 64-hex hash actually hashes.
_APK_CONTEXT = re.compile(r"(apk|android|package|application\s+hash|app\s+hash|dex)", re.IGNORECASE)
_SITE_CONTEXT = re.compile(r"(ssl|tls|certificate|fingerprint|website|domain|page\s+hash|content\s+hash)", re.IGNORECASE)

# --------------------------------------------------------------------- #
# Infrastructure classification
# --------------------------------------------------------------------- #

#: Not a blacklist of five domains -- a set of INFRASTRUCTURE ROLES, each
#: matched as a suffix so every subdomain is covered. These are domains
#: that appear in a report because of how the report was produced, stored,
#: delivered or rendered, never because they are under investigation.
_INFRA_SUFFIXES = (
    # report storage and document hosting
    "google.com", "googleusercontent.com", "gstatic.com", "googleapis.com",
    "gg.gg", "dropbox.com", "onedrive.live.com", "sharepoint.com", "box.com",
    # the messaging platforms themselves (the CHANNEL is the indicator,
    # never the link domain -- see _telegram / _whatsapp below)
    "t.me", "telegram.me", "telegram.org", "telegram.dog",
    "wa.me", "wa.link", "whatsapp.com", "api.whatsapp.com",
    # link shorteners: the destination matters, the shortener never does
    "bit.ly", "tinyurl.com", "goo.gl", "t.co", "rb.gy", "cutt.ly", "shorturl.at",
    # CDNs, fonts, libraries
    "cloudflare.com", "cdnjs.cloudflare.com", "jsdelivr.net", "unpkg.com",
    "bootstrapcdn.com", "jquery.com", "fontawesome.com", "typekit.net",
    "akamaihd.net", "akamai.net", "fastly.net", "cloudfront.net",
    "amazonaws.com", "azureedge.net",
    # standards, schemas and other boilerplate that appears in every PDF
    "w3.org", "schema.org", "iana.org", "ietf.org", "unicode.org",
    "adobe.com", "mozilla.org", "microsoft.com", "apple.com",
    # mainstream platforms -- referenced, not investigated
    "facebook.com", "fb.com", "instagram.com", "twitter.com", "x.com",
    "youtube.com", "youtu.be", "linkedin.com", "github.com", "gitlab.com",
    "wikipedia.org", "gravatar.com", "play.google.com", "apps.apple.com",
    # mainstream commerce/payment brands, quoted in reports as reference
    # (a "buy on Amazon" link, a Paytm logo) -- never the betting operator
    "amazon.com", "amazon.in", "flipkart.com", "paytm.com", "phonepe.com",
    "razorpay.com", "paypal.com", "visa.com", "mastercard.com",
    # local / internal
    "localhost", "example.com", "example.org",
)

#: TLDs that are themselves strong evidence of an investigation target.
#: A domain on one of these is treated as a target even if it would
#: otherwise look unremarkable.
_TARGET_TLDS = ("bet", "casino", "win", "poker", "game", "games", "vip", "club", "live")


#: Infrastructure a known-target Work Item can NEVER promote back to
#: "target". These domains only ever appear because of HOW a report was
#: stored or delivered -- a Work Item pointing at one is a data-entry
#: artefact (a report's Drive link pasted as a target), not evidence the
#: domain is under investigation. Without this, a single such Work Item
#: made drive.google.com the most "repeated website" in the repository.
_HARD_INFRA_SUFFIXES = (
    "google.com", "googleusercontent.com", "gstatic.com", "googleapis.com",
    "dropbox.com", "onedrive.live.com", "sharepoint.com", "box.com",
    "t.me", "telegram.me", "telegram.org", "telegram.dog",
    "wa.me", "wa.link", "whatsapp.com",
    "bit.ly", "tinyurl.com", "goo.gl", "t.co", "rb.gy", "cutt.ly", "shorturl.at",
    "cloudflare.com", "jsdelivr.net", "unpkg.com", "cloudfront.net", "amazonaws.com",
    "w3.org", "schema.org",
    # Mainstream commerce/payment brands: quoted as reference ("buy on
    # Amazon", a Paytm logo), never the betting operator. A lookalike
    # (amaz0n-offers.com) is a different domain and is unaffected.
    "amazon.com", "amazon.in", "flipkart.com", "paytm.com", "phonepe.com",
    "razorpay.com", "paypal.com", "visa.com", "mastercard.com",
)
# Social platforms (facebook.com, youtube.com, ...) are deliberately NOT
# hard infrastructure: a case can genuinely target a specific page on
# one, so an existing Work Item may still promote them.


def _matches_suffix(domain: str, suffixes) -> bool:
    return any(domain == s or domain.endswith("." + s) for s in suffixes)


def is_infrastructure_domain(domain: str) -> bool:
    """Whether a domain is present because of how the report was made,
    stored or delivered -- rather than because it is under investigation."""

    value = (domain or "").strip().lower().rstrip(".")
    if not value:
        return True
    if value.replace(".", "").isdigit():
        return False  # a bare IP is a real finding, not infrastructure
    for suffix in _INFRA_SUFFIXES:
        if value == suffix or value.endswith("." + suffix):
            return True
    return False


@dataclass
class ExtractedEntity:
    entity_type: str
    raw_value: str
    normalized_value: str
    role: str = ROLE_TARGET
    occurrences: int = 1
    source_section: str | None = None


@dataclass
class ExtractionContext:
    """What the surrounding report tells us about the text being read."""

    #: The document's platform column ("Website" / "Telegram" / "Android" / ...).
    platform: str | None = None
    #: Canonical domains that are known Work Item targets on this system.
    #: A domain matching one of these is a target no matter what else it
    #: looks like -- someone already opened an investigation into it.
    known_target_domains: frozenset[str] = field(default_factory=frozenset)


_HEADING = re.compile(r"^\s*([A-Z][A-Za-z /&-]{3,60})\s*:?\s*$")


def _section_index(text: str) -> list[tuple[int, str]]:
    """Offsets of heading-ish lines, so each entity can record the section
    it appeared under.

    This is what keeps "Merchant Details" / "Banking Details" as CONTEXT
    rather than as indicators: the heading names the section, the values
    inside it are the intelligence.
    """

    index: list[tuple[int, str]] = []
    offset = 0
    for line in text.splitlines(keepends=True):
        match = _HEADING.match(line)
        if match:
            index.append((offset, match.group(1).strip()))
        offset += len(line)
    return index


def _section_for(index: list[tuple[int, str]], position: int) -> str | None:
    found = None
    for offset, heading in index:
        if offset > position:
            break
        found = heading
    return found


def extract_entities(text: str, context: ExtractionContext | None = None) -> list[ExtractedEntity]:
    """Every investigation indicator in one report's text.

    Order matters: the most distinctive patterns claim their matches
    first, and each claimed span is masked out so a later, looser pattern
    cannot re-read it. Without masking, "1248064646@ybl" would also be
    read as a bare domain, and "t.me/somechannel" as a website.
    """

    context = context or ExtractionContext()
    text = text or ""
    if not text.strip():
        return []

    sections = _section_index(text)
    working = list(text)  # mutable mask
    found: dict[tuple[str, str], ExtractedEntity] = {}

    def claim(start: int, end: int) -> None:
        for position in range(start, end):
            working[position] = " "

    def add(entity_type: str, raw: str, normalized: str | None, position: int,
            role: str = ROLE_TARGET) -> None:
        if not normalized:
            return
        key = (entity_type, normalized)
        existing = found.get(key)
        if existing is None:
            found[key] = ExtractedEntity(
                entity_type=entity_type, raw_value=raw.strip(), normalized_value=normalized,
                role=role, occurrences=1, source_section=_section_for(sections, position),
            )
        else:
            # §16: occurrences is a real count, not "1 because the row exists".
            existing.occurrences += 1

    def scan(pattern: re.Pattern, handler) -> None:
        current = "".join(working)
        for match in pattern.finditer(current):
            if handler(match) is not False:
                claim(match.start(), match.end())

    # --- 1. UPI: before email, so a PSP handle is never read as a domain ---
    def _upi(match: re.Match) -> bool:
        local, handle = match.group(1), match.group(2).lower()
        if handle not in UPI_HANDLES:
            return False
        if "." in match.group(2):
            return False  # a dotted suffix is an email domain, never a PSP handle
        normalized = f"{local.lower()}@{handle}"
        add(ENTITY_UPI, match.group(0), normalized, match.start())
        return True

    scan(_UPI_CANDIDATE, _upi)

    # --- 2. Messaging links, before generic URLs claim them ---
    def _wa_link(match: re.Match) -> bool:
        handle = match.group(1)
        full = match.group(0)
        if "chat.whatsapp.com" in full.lower():
            add(ENTITY_WHATSAPP_LINK, full, f"chat.whatsapp.com/{handle}", match.start())
        elif "wa.link" in full.lower():
            # A wa.link short code: the CODE is the indicator (it resolves
            # to one specific chat), never the wa.link domain itself.
            add(ENTITY_WHATSAPP_LINK, full, f"wa.link/{handle.lower()}", match.start())
        else:
            digits = re.sub(r"\D", "", handle)
            if len(digits) < 8:
                return False
            add(ENTITY_WHATSAPP_NUMBER, full, _normalize_phone(digits), match.start())
            add(ENTITY_WHATSAPP_LINK, full, f"wa.me/{_normalize_phone(digits)}", match.start())
        return True

    scan(_WA_LINK, _wa_link)

    def _wa_context(match: re.Match) -> bool:
        normalized = _normalize_phone(match.group(1))
        if not normalized:
            return False
        add(ENTITY_WHATSAPP_NUMBER, match.group(1), normalized, match.start())
        # Only the number is claimed -- the word "WhatsApp" stays readable.
        claim(match.start(1), match.end(1))
        return False

    scan(_WA_CONTEXT, _wa_context)

    def _tg_link(match: re.Match) -> bool:
        handle = match.group(1)
        if handle.lower() in ("joinchat", "s", "share", "proxy"):
            return False
        normalized = normalize_indicator("telegram", f"t.me/{handle}")
        add(ENTITY_TELEGRAM_CHANNEL, match.group(0), normalized, match.start())
        return True

    scan(_TG_LINK, _tg_link)

    def _tg_username(match: re.Match) -> bool:
        normalized = normalize_indicator("telegram", "@" + match.group(1))
        add(ENTITY_TELEGRAM_CHANNEL, match.group(0), normalized, match.start())
        return True

    scan(_TG_USERNAME, _tg_username)

    # --- 3. Hashes, classified by what the report says they hash ---
    def _sha(match: re.Match) -> bool:
        window = "".join(working)[max(0, match.start() - 200): match.end() + 80]
        value = match.group(0).lower()
        if _APK_CONTEXT.search(window) or (context.platform or "").lower() == "android":
            entity_type = ENTITY_APK_SHA256
        elif _SITE_CONTEXT.search(window) or (context.platform or "").lower() == "website":
            entity_type = ENTITY_WEBSITE_SHA256
        else:
            # Never guessed into one bucket or the other -- §4 requires
            # APK and website hashes stay separate, so an unlabelled hash
            # is reported honestly as unclassified.
            entity_type = ENTITY_SHA256
        add(entity_type, match.group(0), value, match.start())
        return True

    scan(_SHA256, _sha)

    # --- 4. IFSC, then labelled account numbers ---
    scan(_IFSC, lambda m: add(ENTITY_IFSC, m.group(0), m.group(0).upper(), m.start()))

    def _account(match: re.Match) -> bool:
        add(ENTITY_BANK_ACCOUNT, match.group(1), match.group(1), match.start())
        claim(match.start(1), match.end(1))
        return False

    scan(_BANK_ACCOUNT, _account)

    # --- 5. Emails, before any domain pattern sees their host ---
    scan(_EMAIL, lambda m: add(ENTITY_EMAIL, m.group(0), m.group(0).lower(), m.start()))

    # --- 6. Android packages, before the domain pattern claims them ---
    def _package(match: re.Match) -> bool:
        value = match.group(0).lower()
        parts = value.split(".")
        if parts[-1] in ("com", "org", "net", "in", "io", "co", "me", "bet", "win"):
            return False  # that is a domain, not a package name
        add(ENTITY_PACKAGE_NAME, match.group(0), value, match.start())
        return True

    scan(_PACKAGE, _package)

    # --- 7. Websites last: everything meaningful has been claimed ---
    def _website(match: re.Match, *, bare: bool = False) -> bool:
        raw = match.group(0)
        domain = normalize_indicator("website", raw)
        if not domain or "." not in domain:
            return False
        if bare and _looks_like_label(raw, domain):
            # "S.No", "e.g", "i.e" -- table headers and abbreviations the
            # bare-domain pattern reads as domains. Only applied to BARE
            # matches: an explicit https:// URL is always a real URL.
            return False
        role = _domain_role(domain, context)
        add(ENTITY_WEBSITE, raw, domain, match.start(), role=role)
        return True

    scan(_URL, _website)
    scan(_BARE_DOMAIN, lambda m: _website(m, bare=True))

    return list(found.values())


def _domain_role(domain: str, context: ExtractionContext) -> str:
    """Target or infrastructure.

    Three signals, in order of authority:
      1. Someone already opened a Work Item on this domain -- that settles
         it, whatever the domain looks like.
      2. A betting/gaming TLD.
      3. The infrastructure suffix set.
    """

    # Hard infrastructure first: a Work Item that happens to point at a
    # Drive/t.me/CDN URL must not turn that platform into a "target".
    if _matches_suffix(domain, _HARD_INFRA_SUFFIXES):
        return ROLE_INFRASTRUCTURE
    if domain in context.known_target_domains:
        return ROLE_TARGET
    if domain.rsplit(".", 1)[-1] in _TARGET_TLDS:
        return ROLE_TARGET
    return ROLE_INFRASTRUCTURE if is_infrastructure_domain(domain) else ROLE_TARGET


#: Report-text tokens that match the domain pattern but are never domains.
_LABEL_TOKENS = frozenset({
    "s.no", "sr.no", "e.g", "i.e", "etc.", "no.", "a.m", "p.m", "fig.", "vs.",
})


def _looks_like_label(raw: str, domain: str) -> bool:
    """A bare "domain" that is really report text, not a website.

    Two tests, both deliberately narrow:
      * an explicit stoplist of abbreviations and table headers, and
      * a second-level label of one or two letters ("s" in s.no). Real
        investigation domains essentially never have a 1-2 character
        name, while abbreviations always do -- and a real short domain
        written as a full https:// URL is unaffected, because this only
        runs on bare matches.
    """

    if raw.strip().lower().rstrip(".") in _LABEL_TOKENS or domain in _LABEL_TOKENS:
        return True
    labels = domain.split(".")
    return len(labels) == 2 and len(labels[0]) <= 2


def _normalize_phone(value: str) -> str | None:
    """Digits only, last 10 kept, so +91 98765 43210 / 09876543210 /
    9876543210 are one number."""

    digits = re.sub(r"\D", "", value or "")
    if len(digits) < 8:
        return None
    return digits[-10:] if len(digits) > 10 else digits
