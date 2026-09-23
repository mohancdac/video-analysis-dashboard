"""Canonical identity for a parsed report IOC.

There is exactly ONE normalization implementation in this project --
`normalize_indicator`, the same function `find_or_create_indicator` uses
to build Work Item Indicator identity. This module does not reimplement
it; it maps the report parser's IOC type names onto it so that a domain
found inside a PDF and a domain typed into a Work Item collapse to the
same canonical string, and cross-complaint correlation therefore works
across both.

    domain_url   "https://www.Example.com/login"  -> "example.com"
    telegram     "https://t.me/FairplayOfficial"  -> "telegram:fairplayofficial"
    sha256       "ABC123..."                       -> "abc123..."

The raw `ioc_value` is never modified -- it stays exactly as parsed, so a
full URL is still recoverable. `normalized_value` is the grouping key
alongside it, which is what makes §4's "domain vs full URL" distinction
possible: one normalized domain, many raw URLs beneath it.

Phone numbers are the one type with no existing normalizer anywhere in
the project, so a minimal one is defined here rather than left unnormalized
-- see _normalize_phone.
"""

from __future__ import annotations

import re

from app.modules.historical_migration.normalization import normalize_indicator

IOC_TYPE_SHA256 = "sha256"
IOC_TYPE_SHA1 = "sha1"
IOC_TYPE_MD5 = "md5"
IOC_TYPE_PACKAGE_NAME = "package_name"
IOC_TYPE_TELEGRAM = "telegram"
IOC_TYPE_DOMAIN_URL = "domain_url"
IOC_TYPE_PHONE_NUMBER = "phone_number"
IOC_TYPE_EMAIL = "email"
IOC_TYPE_IP_ADDRESS = "ip_address"

#: Every IOC type the parser actually produces. Nothing outside this set
#: exists in the data -- notably NOT UPI IDs and NOT crypto wallets.
ALL_IOC_TYPES = (
    IOC_TYPE_DOMAIN_URL, IOC_TYPE_TELEGRAM, IOC_TYPE_SHA256, IOC_TYPE_SHA1,
    IOC_TYPE_MD5, IOC_TYPE_PACKAGE_NAME, IOC_TYPE_PHONE_NUMBER,
    IOC_TYPE_EMAIL, IOC_TYPE_IP_ADDRESS,
)

#: Human labels, so the API and UI never render a bare internal value.
IOC_TYPE_LABELS = {
    IOC_TYPE_DOMAIN_URL: "Website / Domain",
    IOC_TYPE_TELEGRAM: "Telegram Channel",
    IOC_TYPE_SHA256: "SHA-256",
    IOC_TYPE_SHA1: "SHA-1",
    IOC_TYPE_MD5: "MD5",
    IOC_TYPE_PACKAGE_NAME: "Android Package",
    IOC_TYPE_PHONE_NUMBER: "Phone Number",
    IOC_TYPE_EMAIL: "Email Address",
    IOC_TYPE_IP_ADDRESS: "IP Address",
}

_NON_DIGIT_RE = re.compile(r"\D+")


def normalize_ioc(ioc_type: str, raw_value: str) -> str | None:
    """The canonical grouping key for one parsed IOC.

    Returns None for a value that carries no usable identity, so the
    caller can drop it rather than store an empty indicator -- §21's rule
    that NULL/unknown is never counted as an entity.
    """

    value = (raw_value or "").strip()
    if not value:
        return None

    if ioc_type == IOC_TYPE_DOMAIN_URL:
        # The existing website normalizer: strips protocol, `www.`, path
        # and query, leaving the registrable domain. This is exactly what
        # collapses example.com/login and https://www.example.com/ onto
        # one entity, and it is the SAME function Work Item indicator
        # identity uses -- so a domain parsed out of a PDF matches a
        # domain typed into a Work Item.
        normalized = normalize_indicator("website", value)
        return normalized or None

    if ioc_type == IOC_TYPE_TELEGRAM:
        normalized = normalize_indicator("telegram", value)
        # A bare "telegram:" prefix with nothing after it is not a channel.
        return normalized if normalized and normalized != "telegram:" else None

    if ioc_type == IOC_TYPE_PHONE_NUMBER:
        return _normalize_phone(value)

    # Hashes, package names, emails and IPs are already canonical strings;
    # case is the only variation, and lowercasing is what makes a hash
    # written in upper case match the same hash written in lower case.
    return value.lower()


def _normalize_phone(value: str) -> str | None:
    """Digits only, keeping the last 10 for numbers carrying a country or
    trunk prefix.

    Deliberately minimal, and deliberately NOT a general phone library:
    the project has no existing phone normalization to reuse, and the
    parser's own candidate filter already accepts 8-13 digits. Keeping the
    last 10 is what makes +91 98765 43210, 09876543210 and 9876543210 the
    same number, which is the only variation that actually appears in
    these reports. Anything shorter than 8 digits is not treated as a
    phone number at all.
    """

    digits = _NON_DIGIT_RE.sub("", value)
    if len(digits) < 8:
        return None
    return digits[-10:] if len(digits) > 10 else digits
