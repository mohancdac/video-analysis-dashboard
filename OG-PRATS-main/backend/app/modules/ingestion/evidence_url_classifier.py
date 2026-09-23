"""Decides what a URL discovered in Telegram evidence actually IS.

A channel's evidence mixes genuinely investigable gambling sites with
things that are not websites to investigate at all -- WhatsApp contact
links (wa.me, wa.link), Telegram links back to other channels, social
profiles, and URL shorteners. Sending those to the Web Scraper and Web
Investigator wastes real work on the external engines and clutters the
complaint with Work Items nobody wants to investigate.

Only CLASSIFICATION_WEBSITE is dispatchable. Everything else is still
RECORDED (see TelegramEvidenceUrl) so an analyst can see the full
picture of what a channel mentioned -- filtered out is not the same as
thrown away.

The Telegram check reuses bulk_entry_service's existing hostname set
rather than defining a second, drifting list.
"""

from __future__ import annotations

from urllib.parse import urlparse

from app.models.telegram_evidence_url import (
    CLASSIFICATION_OTHER,
    CLASSIFICATION_SHORTENER,
    CLASSIFICATION_SOCIAL,
    CLASSIFICATION_TELEGRAM,
    CLASSIFICATION_WEBSITE,
    CLASSIFICATION_WHATSAPP,
)

# Contact links, not sites to investigate. wa.link is a WhatsApp link
# shortener; both appeared in real evidence with very high mention
# counts, which is exactly why they must not become Work Items.
_WHATSAPP_HOSTS = frozenset({"wa.me", "wa.link", "api.whatsapp.com", "chat.whatsapp.com", "whatsapp.com"})

# Mainstream platforms -- a channel linking its own social presence is
# not a gambling site to scrape.
_SOCIAL_HOSTS = frozenset({
    "facebook.com", "fb.com", "m.facebook.com", "instagram.com", "twitter.com", "x.com",
    "youtube.com", "youtu.be", "m.youtube.com", "linkedin.com", "tiktok.com",
    "reddit.com", "pinterest.com", "threads.net", "snapchat.com", "discord.gg", "discord.com",
})

# Shorteners hide their destination, so the URL as given tells us nothing
# about what would actually be scraped. Recorded for an analyst to expand
# manually rather than dispatched blind.
_SHORTENER_HOSTS = frozenset({
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly",
    "cutt.ly", "rebrand.ly", "shorturl.at", "rb.gy", "linktr.ee",
})


def _hostname(url: str) -> str:
    """The bare hostname, lowercased, with any leading www. removed --
    so www.wa.me and wa.me classify identically."""

    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _matches(host: str, hosts: frozenset[str]) -> bool:
    """True for the host itself or any subdomain of it -- api.wa.me
    counts as wa.me, but notwa.me does not."""

    return any(host == known or host.endswith(f".{known}") for known in hosts)


def classify_url(url: str) -> tuple[str, bool, str | None]:
    """(classification, is_dispatchable, skip_reason).

    Only a genuine website is dispatchable. Everything else returns a
    human-readable skip_reason, which is what the UI shows so an analyst
    can see WHY something wasn't investigated rather than just noticing
    it's absent.
    """

    from app.modules.complaints.bulk_entry_service import _TELEGRAM_HOSTNAMES

    host = _hostname(url)
    if not host:
        return CLASSIFICATION_OTHER, False, "Not a valid URL."

    if _matches(host, _WHATSAPP_HOSTS):
        return CLASSIFICATION_WHATSAPP, False, "WhatsApp contact link, not a website to investigate."
    if _matches(host, frozenset(_TELEGRAM_HOSTNAMES)):
        return CLASSIFICATION_TELEGRAM, False, "Telegram link -- handled by the Telegram Scraper, not a website."
    if _matches(host, _SOCIAL_HOSTS):
        return CLASSIFICATION_SOCIAL, False, "Mainstream social platform, not a gambling site."
    if _matches(host, _SHORTENER_HOSTS):
        return CLASSIFICATION_SHORTENER, False, "URL shortener -- destination unknown, needs manual expansion."

    # A hostname with no dot is not a real public domain (localhost, a
    # bare word from a malformed entry, and so on).
    if "." not in host:
        return CLASSIFICATION_OTHER, False, "Not a resolvable public domain."

    return CLASSIFICATION_WEBSITE, True, None
