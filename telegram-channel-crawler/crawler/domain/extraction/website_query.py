"""Turning a pasted website into something that can be matched against stored domains.

An analyst pastes a site — from a report, an email, a browser bar, a colleague's message —
and wants every channel that promoted it. Between that paste and the `domains` table sit a
surprising number of ways for a correct answer to come back empty, so the whole comparison
is done here, as pure string work, and both sides go through the same normaliser.

**Why the matching is not SQL.** The `domains` table holds at most a few thousand rows per
run, so the adapter reads it and this module decides — the same division as
`domain/policy/frontier.py`. Doing it in SQL would mean `LIKE` patterns built from user
input, and a regex to cope with the mess described below; doing it here means the rule is
exhaustively unit-testable with plain function calls, which for a rule this fiddly is worth
more than the query.

**What the live data actually contains.** These are not hypotheticals — every one was found
in the current `default` run, and each would silently lose channels an analyst asked for:

- `local.adspower.com:50325`, `212.83.43.111:8080` — the extractor stores `urlparse().netloc`,
  which keeps the port. Pasting `adspower.com` must still find the first.
- `docs.chartfidocs.xyz⁠` (word joiner), `viviearn.com🌪` — invisible formatting
  characters and emoji ride along from message text into the stored host.
- `xn--mdium-bsa.com` *and* `дом.рф` — both IDN forms are present, because a link written
  with a scheme keeps whatever form was typed. Pasting either form finds either storage.
- `https:` — a malformed URL stored as a domain. Normalises to nothing and matches nothing,
  which is the right outcome.

**Subdomains are included by default.** `casino.sharkroll.io` is in the data with no
`sharkroll.io` alongside it: an analyst pasting the registrable domain wants the operator's
infrastructure, not one exact host. The caller can turn it off, and the UI always shows
which stored domains matched so a wide match is visible rather than assumed.
"""

import re
import unicodedata
from dataclasses import dataclass

#: Telegram's own hosts. `extract_entities` deliberately never stores these as domains — the
#: channel reference graph already models channel-to-channel links — so a reverse lookup for
#: one can only ever return nothing. Detected in order to say so.
_TELEGRAM_HOSTS = {"t.me", "telegram.me", "telegram.dog", "telegram.org", "tg.me"}

#: Defanging styles that arrive by paste. Threat-intel reports, ticketing systems and mail
#: clients all neuter URLs before they will display them, and an analyst copying from one has
#: no reason to un-neuter it by hand.
_REFANG = (
    ("[.]", "."), ("(.)", "."), ("{.}", "."), ("[dot]", "."), ("(dot)", "."),
    ("[:]", ":"), ("[://]", "://"),
    ("hxxps://", "https://"), ("hxxp://", "http://"),
    ("hxxps:", "https:"), ("hxxp:", "http:"),
)

_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.IGNORECASE)
#: Leading slashes left by a protocol-relative URL (`//host/path`, as copied out of page
#: source) or by a scheme this regex did not recognise. Without stripping them the host
#: splits off as empty, which reads as "not a website" for a perfectly good paste.
_LEADING_SLASHES_RE = re.compile(r"^/+")
_PORT_RE = re.compile(r":\d{1,5}$")
_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")

#: A last label that looks like a TLD: two or more letters, or a punycode suffix. Guards
#: against a trailing number making a version string look like a host.
#:
#: `[^\W\d_]` rather than `[a-z]` because the suffix need not be ASCII — `дом.рф` is in the
#: live data, and an ASCII-only rule refused it as "not a valid domain suffix" while happily
#: matching it everywhere else.
_TLD_RE = re.compile(r"^(?:[^\W\d_]{2,}|xn--[a-z0-9\-]{2,})$", re.UNICODE)


class WebsiteQueryError(ValueError):
    """The pasted text is not a website this lookup can use.

    A ValueError subclass so callers that only care that it failed can catch either, and the
    message is written to be shown to an analyst verbatim.
    """


def _strip_invisible(text):
    """Drop characters that cannot legitimately be part of a hostname.

    Keeps letters, combining marks (Devanagari, Arabic and Cyrillic hosts all need them),
    digits, hyphen and dot; drops everything else. That single rule covers the emoji, word
    joiners, zero-width spaces, BOMs, smart quotes and stray punctuation seen in the stored
    data, without a list of specific offenders to keep up to date.

    Must run *after* the port and path have been split off, or `host:8080` would become
    `host8080`.
    """
    kept = []
    for char in text:
        if char in "-.":
            kept.append(char)
            continue
        # Nd rather than isdigit(): the latter accepts superscripts and other numerics that
        # are not valid host characters.
        if unicodedata.category(char) in ("Lu", "Ll", "Lt", "Lm", "Lo", "Mn", "Mc", "Nd"):
            kept.append(char)
    return "".join(kept)


def _idn_variants(host):
    """`host` plus its other IDN form, when it has one.

    Both forms occur in storage, so a query has to carry both. Conversion failures are
    ignored rather than raised: an un-convertible host is simply one without a counterpart,
    and refusing the whole lookup over it would be worse than matching a little less.
    """
    variants = [host]
    try:
        punycode = host.encode("idna").decode("ascii")
        if punycode != host:
            variants.append(punycode)
    except (UnicodeError, ValueError):
        pass
    if "xn--" in host:
        try:
            unicode_form = host.encode("ascii").decode("idna")
            if unicode_form != host:
                variants.append(unicode_form)
        except (UnicodeError, ValueError):
            pass
    return tuple(dict.fromkeys(variants))


def _strip_scheme(text):
    """`text` without its scheme and without the slashes that follow one."""
    return _LEADING_SLASHES_RE.sub("", _SCHEME_RE.sub("", text))


def normalize_host(text):
    """The comparable host in `text`, or `""` when there is not one.

    Applied to the analyst's paste *and* to every stored domain, which is the point: the two
    sides can only agree if they were reduced the same way. Returns `""` rather than raising
    because it runs over stored data too, where a malformed row is ordinary and must not
    interrupt a lookup.
    """
    host = (text or "").strip()
    if not host:
        return ""

    lowered = host.lower()
    for fanged, plain in _REFANG:
        if fanged in lowered:
            host = re.sub(re.escape(fanged), plain, host, flags=re.IGNORECASE)
            lowered = host.lower()

    host = _strip_scheme(host)
    host = host.split("@")[-1]              # drop any user:password@ prefix
    host = re.split(r"[/?#\\]", host, maxsplit=1)[0]
    host = _PORT_RE.sub("", host)

    # NFKC before casefold: operators title hosts in fullwidth and mathematical alphabets
    # for the same reason they do it to channel names, and casefold alone leaves those.
    host = unicodedata.normalize("NFKC", host).casefold()
    host = _strip_invisible(host).strip(".-")

    while host.startswith("www."):
        host = host[4:]
    return host


def split_host_and_path(text):
    """(host, path) for a paste, where path is whatever followed the host.

    The path is display-only — matching is per host, because `message_domains` stores hosts.
    Keeping it lets the UI say that a pasted deep link was matched on its host, and lets the
    URL list point at the exact promo links, which is where referral codes live.
    """
    raw = (text or "").strip()
    body = _strip_scheme(raw)
    parts = re.split(r"([/?#])", body, maxsplit=1)
    path = "".join(parts[1:]) if len(parts) > 1 else ""
    return normalize_host(raw), path.strip()


@dataclass(frozen=True)
class WebsiteQuery:
    """A website to look up, reduced to something comparable.

    `hosts` holds the normalised host and its IDN counterpart; `matches` tests against all
    of them. `raw` is kept verbatim so the UI and the audit entry can show what was actually
    typed rather than what it became.
    """

    raw: str
    host: str
    hosts: tuple = ()
    path: str = ""
    include_subdomains: bool = True

    def __post_init__(self):
        if not self.hosts:
            object.__setattr__(self, "hosts", (self.host,))

    @property
    def is_ip(self):
        return bool(_IPV4_RE.match(self.host))

    def matches(self, stored_domain):
        """Whether a row from the `domains` table is this website.

        Subdomain matching is suppressed for an IP address: `1.2.3.4` ending in `.2.3.4`
        makes `2.3.4` look like its parent, which would sweep in unrelated addresses.
        """
        host = normalize_host(stored_domain)
        if not host:
            return False
        if host in self.hosts:
            return True
        if not self.include_subdomains or self.is_ip:
            return False
        return any(host.endswith("." + h) for h in self.hosts)

    def select(self, stored_domains):
        """The subset of `stored_domains` that is this website, order preserved."""
        return [d for d in stored_domains if self.matches(d)]

    @property
    def label(self):
        """How to describe this query in a heading, filename or audit entry."""
        return self.host + (" (+subdomains)" if self.include_subdomains else "")


def similar_hosts(query, stored_domains, limit=12):
    """Stored hosts that look like `query` but did not match, nearest first.

    Only ever shown when the lookup found nothing, and the reason it exists is that a table
    of zero rows cannot distinguish "no channel promoted this site" from "you typed the wrong
    TLD". The first is a finding; the second wastes an afternoon. Gambling operators run
    near-identical names across suffixes on purpose — `toprummy.cc` alongside `yonorummy006.com`
    in the same run — so the near-miss list is often the actual answer.

    Ranked by how much of the name is shared: same second-level label first (a different
    suffix on the same brand), then hosts containing the label, then hosts whose label is
    contained in the query's.
    """
    label = query.host.split(".")[0]
    if len(label) < 3:
        return []

    exact_label, contains, contained = [], [], []
    for domain in stored_domains:
        host = normalize_host(domain)
        if not host or query.matches(domain):
            continue
        other = host.split(".")[0]
        if other == label:
            exact_label.append(host)
        elif label in other:
            contains.append(host)
        elif len(other) >= 4 and other in label:
            contained.append(host)

    ordered = dict.fromkeys(sorted(exact_label) + sorted(contains) + sorted(contained))
    return list(ordered)[:limit]


def parse_website_query(text, include_subdomains=True):
    """A `WebsiteQuery` for pasted text, or `WebsiteQueryError` explaining the refusal.

    Refusals are specific on purpose. "No results" and "that is not a website" look
    identical in a table of zero rows, and an analyst who cannot tell them apart concludes
    the data is missing when the input was wrong.
    """
    raw = (text or "").strip()
    if not raw:
        raise WebsiteQueryError("Paste a website to look up, e.g. fair247play.fun.")

    host, path = split_host_and_path(raw)
    if not host:
        raise WebsiteQueryError(
            f"Could not read a website from '{raw}'. Paste a domain or a full URL.")

    if "@" in raw and not _SCHEME_RE.match(raw) and "/" not in raw:
        raise WebsiteQueryError(
            f"'{raw}' looks like an email address or a Telegram handle, not a website. "
            f"Search handles on the Investigation page.")

    if host in _TELEGRAM_HOSTS or any(host.endswith("." + h) for h in _TELEGRAM_HOSTS):
        raise WebsiteQueryError(
            f"'{host}' is Telegram itself. Channel-to-channel links are not stored as "
            f"websites — use the Investigation page to trace a channel.")

    if "." not in host:
        raise WebsiteQueryError(
            f"'{host}' has no domain suffix. Paste something like fair247play.fun.")

    if not _TLD_RE.match(host.rsplit(".", 1)[-1]) and not _IPV4_RE.match(host):
        raise WebsiteQueryError(
            f"'{host}' does not end in a valid domain suffix.")

    return WebsiteQuery(raw=raw, host=host, hosts=_idn_variants(host), path=path,
                        include_subdomains=bool(include_subdomains))
