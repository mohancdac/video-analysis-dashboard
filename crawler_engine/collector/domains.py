"""
Website identity rules shared by the crawler (endpoints_capture.py) and the similarity check
(similarity-check/service): which registrable domain a host belongs to, and which domains are vendors.
One copy here, so the dashboard and the similarity check always agree on what "the same website" is.
"""
import re
from urllib.parse import urlparse

from crawler_engine.collector.enrich import SHARED_HOSTING_SUFFIXES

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
