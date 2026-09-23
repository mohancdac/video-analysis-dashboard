"""Indicator normalization for the Historical Complaint Migration engine.

Deliberately self-contained: this does NOT import from
`app.modules.complaints.intelligence_search_service` (Complaint
Intelligence is off-limits to modify, and keeping this fully isolated
means this migration engine can never accidentally destabilize it).
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urlparse

_WWW_PREFIX_RE = re.compile(r"^www\.", re.IGNORECASE)
_PROTOCOL_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)
# t.me, telegram.me, and telegram.dog all use the exact same URL shape
# (domain/channel-or-invite-code) -- telegram.dog is a real, commonly-used
# alternate domain for Telegram links, not a typo or unrelated site.
# `www.` is optional on every one of these -- a pasted www.t.me link is the
# same channel, and without this it kept the whole host in its identity
# ("telegram:www.t.me/+abc") and could never match the same channel pasted
# any other way.
_TELEGRAM_PREFIX_RE = re.compile(r"^(?:www\.)?(?:t(?:elegram)?\.me/|telegram\.dog/|@)", re.IGNORECASE)
_WEB_CLIENT_RE = re.compile(r"^web\.telegram\.(?:org|com)/[kaz]/?#(.*)$", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_IOS_APP_ID_RE = re.compile(r"/id(\d+)")


def normalize_indicator(indicator_type: str, raw_value: str) -> str:
    """Collapse every way the same real-world target gets typed into one
    canonical string.

        https://t.me/FairplayOfficial, telegram.me/FairplayOfficial,
        telegram.dog/FairplayOfficial, web.telegram.org/k/#@FairplayOfficial
                                        -> telegram:fairplayofficial

        https://www.faithbet.com, faithbet.com -> faithbet.com

        https://play.google.com/store/apps/details?id=com.example.app&hl=en_IN,
        https://play.google.com/store/apps/details?id=com.example.app&hl=en_US
                                        -> android:com.example.app
    """

    value = (raw_value or "").strip()

    if indicator_type == "telegram":
        value = _PROTOCOL_RE.sub("", value)
        # The web client (web.telegram.org, and its less common
        # web.telegram.com variant) is a completely different URL shape
        # from the other three domains: the actual channel/user identity
        # lives in a URL FRAGMENT after /k/, /a/, or /z/ (the client's
        # different UI modes -- irrelevant to identity, whichever one was
        # used to grab the link), e.g. web.telegram.org/k/#@FairplayOfficial
        # or .../a/#-1001234567890 for a numeric channel ID. Everything
        # else (t.me, telegram.me, telegram.dog, bare @handle) puts the
        # identity directly in the path, handled by _TELEGRAM_PREFIX_RE.
        web_client_match = _WEB_CLIENT_RE.match(value)
        if web_client_match:
            value = web_client_match.group(1)
        else:
            value = _TELEGRAM_PREFIX_RE.sub("", value)
        value = value.strip("/").lower()
        # A percent-encoded '+' (%2B, from a copy-pasted/URL-escaped
        # invite link) and a literal '+' identify the EXACT SAME invite
        # -- decoded here purely for comparison/deduplication identity,
        # never changing what's displayed or stored as the Work Item's
        # own target_url/target_name.
        value = unquote(value)
        # The web client's fragment form always includes a leading '@'
        # for a username (web.telegram.org/k/#@name) where the path-based
        # domains never do (t.me/name, no '@') -- stripped here so both
        # forms of the exact same channel converge on one identity.
        value = value.lstrip("@")
        return f"telegram:{value}"

    if indicator_type == "website":
        value = _PROTOCOL_RE.sub("", value)
        value = _WWW_PREFIX_RE.sub("", value)
        value = value.split("/")[0].split("?")[0].strip().lower()
        return value

    if indicator_type == "android":
        # A Play Store link's real identity is its `id` query parameter
        # (the app's package name) -- every OTHER query parameter (hl=,
        # gl=, referrer=, etc.) is locale/tracking noise that changes
        # depending on who copied the link and from where, never which
        # app it actually points to. Keeping the whole URL as the
        # identity (as this used to) meant two links to the EXACT SAME
        # app with different hl= values registered as different apps,
        # silently defeating duplicate detection.
        candidate = value if "://" in value else f"https://{value}"
        try:
            package_id = parse_qs(urlparse(candidate).query).get("id", [None])[0]
        except ValueError:
            package_id = None
        if package_id:
            return f"android:{package_id.strip().lower()}"
        return f"android:{value.strip().lower()}"  # not a recognizable Play Store URL shape -- fall back rather than fail

    if indicator_type == "ios":
        # An App Store link's real identity is its numeric app ID
        # (.../id123456789) -- the locale segment (/us/, /in/) and any
        # trailing display-name slug vary by how the link was copied and
        # never change which app it is.
        match = _IOS_APP_ID_RE.search(value)
        if match:
            return f"ios:{match.group(1)}"
        return f"ios:{value.strip().lower()}"  # not a recognizable App Store URL shape -- fall back rather than fail

    if indicator_type == "game_name":
        collapsed = _NON_ALNUM_RE.sub("", value.lower())
        return f"game:{collapsed}"

    return value.strip().lower()
