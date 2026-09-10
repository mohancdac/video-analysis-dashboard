"""Channels Telegram has already taken down, and what it said when it did.

**A ban is a disposition, not a risk level.** The classifier answers "how likely is this
channel doing what we are looking for"; a ban answers "somebody has already acted on it".
Putting the second on the first's scale conflates an assessment with an outcome, and there is
nothing useful to say about the risk of a channel that is already gone.

So this is a separate axis, and it is **derived, never written**. `restricted` and
`restriction_reason` are already recorded by the crawl; nothing here overwrites
`classifier_result`. That is not tidiness — `frontier.GAMBLING_CLASSES` gates crawl expansion
on `classifier_result`, and one restricted channel in the live data (`@raddy_mobile`) is also
High Risk (Gambling) at 85. Relabelling it "banned" would drop it out of the expandable set
and silently stop the crawl following its references, from what looks like a display change.
The same reasoning `risk.effective` follows for manual overrides: leave the classifier's
columns alone and resolve the effective view at read time.

## Why every reason counts, not just the Indian ones

Telegram gives a reason and they are not equivalent — `all/law … (India)` is a jurisdiction
acting, `ios/appleterms` is a storefront policy. But the list is the **union**, because a
channel taken down for Telegram's terms or Apple's may be just as illegal under Indian law and
simply reached a different tripwire first. Which reason applied is kept on every entry, so a
report can say *"restricted by Telegram under local law (India)"* rather than the much weaker
*"restricted"* — those are different claims and only one of them is evidence of illegality.

## What a ban is not

`restricted` is **vantage-dependent**. The crawl worker records that the block follows the
*account's* region, so an India-restricted channel is visible as restricted precisely because
the crawl reads it with a +91 account — the right vantage for this mandate, and a fact about
how it was observed rather than a global property. An `ios/*` restriction is narrower still:
it says Apple would not display it, on a platform this crawler does not run on.

Neither is evidence that a channel is *gone*: `all/porn` is explicitly temporary, and a
restriction can be lifted. Nothing here claims a ban is permanent.
"""

import re

from crawler.domain.policy import clock

#: Telegram's own categories, as they appear before the colon in `restriction_reason`.
LAW = "law"
TERMS = "terms"
APPLE_TERMS = "appleterms"
COPYRIGHT = "copyright"
PORN = "porn"
UNKNOWN = "unknown"

#: How strongly each reason supports "this channel was doing something illegal in India",
#: strongest first. Ordering, not scoring: it decides what an analyst reads first and never
#: contributes to a risk number. `law` is a jurisdiction acting; `appleterms` is a storefront
#: declining to display something and says almost nothing about legality.
SEVERITY = (LAW, PORN, COPYRIGHT, TERMS, APPLE_TERMS, UNKNOWN)

#: Short human names. The long sentence Telegram supplies is kept verbatim as `text` — this is
#: what goes in a column heading or a tab.
LABELS = {
    LAW: "Local law",
    TERMS: "Telegram terms",
    APPLE_TERMS: "Apple terms",
    COPYRIGHT: "Copyright",
    PORN: "Pornographic content",
    UNKNOWN: "Restricted",
}

#: `<scope>/<category>: <sentence>` — the shape every observed reason takes. Anything that does
#: not match is still a ban; it simply lands in UNKNOWN rather than being discarded, because a
#: reason we cannot parse is not the same as no reason and must not silently drop a channel off
#: the list.
_REASON_RE = re.compile(r"^\s*(?P<scope>[a-z_]+)\s*/\s*(?P<category>[a-z_]+)\s*:\s*(?P<text>.*)$",
                        re.I | re.S)

#: A jurisdiction named in parentheses, as `local laws (India)`. Only read for `law`: the
#: sentence for `porn` says "in your country" without naming one, and inventing a jurisdiction
#: from that would attribute a takedown to a country nobody stated.
_JURISDICTION_RE = re.compile(r"local laws?\s*\((?P<where>[^)]+)\)", re.I)


class Ban:
    """One channel's ban: which authority, which category, and exactly what was said."""

    __slots__ = ("scope", "category", "jurisdiction", "text", "raw")

    def __init__(self, scope="", category=UNKNOWN, jurisdiction="", text="", raw=""):
        self.scope = scope
        self.category = category if category in LABELS else UNKNOWN
        self.jurisdiction = jurisdiction
        self.text = text
        self.raw = raw

    @property
    def label(self):
        """A short name, naming the jurisdiction when one was stated.

        "Local law (India)" and "Local law" are different claims — the second is what the data
        supports when Telegram did not say which country — so the jurisdiction is only ever
        printed when it was actually given.
        """
        name = LABELS.get(self.category, LABELS[UNKNOWN])
        return f"{name} ({self.jurisdiction})" if self.jurisdiction else name

    @property
    def is_legal(self):
        """Whether a jurisdiction acted, as opposed to a platform enforcing its own rules."""
        return self.category == LAW

    @property
    def targets_india(self):
        """Whether the stated jurisdiction is India. False when none was stated — never
        inferred from the crawling account's region, which would turn a fact about our vantage
        into a claim about the channel."""
        return self.jurisdiction.strip().lower() == "india"

    @property
    def platform_only(self):
        """A storefront or client restriction rather than a takedown. `ios/*` means Apple
        would not display it on a platform this crawler does not run on."""
        return self.scope.lower() == "ios" or self.category == APPLE_TERMS

    @property
    def rank(self):
        """Position in `SEVERITY`, for ordering a list. Not a score."""
        return SEVERITY.index(self.category) if self.category in SEVERITY else len(SEVERITY)

    def __repr__(self):
        return f"Ban({self.category!r}, jurisdiction={self.jurisdiction!r})"

    def __eq__(self, other):
        return (isinstance(other, Ban) and self.scope == other.scope
                and self.category == other.category
                and self.jurisdiction == other.jurisdiction)


def parse(reason):
    """A `Ban` for a `restriction_reason` string, or None when there is nothing to parse.

    Returns a Ban even for an unrecognised shape: the channel *is* restricted, and dropping it
    because Telegram changed its wording would quietly shrink the list.
    """
    text = (reason or "").strip()
    if not text:
        return None

    match = _REASON_RE.match(text)
    if not match:
        return Ban(category=UNKNOWN, text=text, raw=text)

    category = match.group("category").lower()
    body = (match.group("text") or "").strip()
    jurisdiction = ""
    if category == LAW:
        found = _JURISDICTION_RE.search(body)
        jurisdiction = found.group("where").strip() if found else ""
    return Ban(scope=match.group("scope").lower(), category=category,
               jurisdiction=jurisdiction, text=body, raw=text)


def of(channel):
    """The `Ban` for a channel row, or None if it is not banned.

    A channel counts as banned when the crawl recorded either the flag or the status — the two
    disagree on a handful of rows in the live data, and treating that disagreement as "not
    banned" would drop real takedowns off the list. The reason may be absent even so, which is
    why `parse` is not the gate.
    """
    if not channel:
        return None
    flagged = bool(channel.get("restricted")) or channel.get("status") == "RESTRICTED"
    if not flagged:
        return None
    return parse(channel.get("restriction_reason")) or Ban(category=UNKNOWN)


def is_banned(channel):
    """Whether this channel has been restricted by Telegram."""
    return of(channel) is not None


# --------------------------------------------------------------------------- liveness
#: What we believe about a channel's availability *as of the last time anybody looked*.
LIVE = "live"          # resolved and not restricted
BANNED = "banned"      # Telegram restricted it
GONE = "gone"          # the resolve failed outright — deleted, or the handle no longer exists
#: Deliberately not named UNKNOWN: that is already a *ban category* above, and two constants
#: sharing a value in one module is how a later edit silently swaps one for the other.
UNCHECKED = "unchecked"   # never checked, or the answer was not conclusive

STATE_LABELS = {LIVE: "Live", BANNED: "Banned", GONE: "Gone", UNCHECKED: "Not checked"}

#: After this, a status is reported as stale rather than current. Not a threshold anything
#: acts on automatically — it decides what a page *says*, because "live" with no date is a
#: claim the data cannot support. Two weeks is the observed span of this corpus, so anything
#: older has outlived the window the crawl actually covers.
#: What performed a liveness check, when it was not a person.
#:
#: `status_checked_by` holds an analyst's username when somebody pressed the button, and this
#: when the crawl resolved the channel and read its restriction data on the way past. Both are
#: real evidence and they are not the same claim: one is somebody deciding to look, the other
#: is a by-product of work queued for another reason. A page that cannot tell them apart
#: cannot say how much the answer is worth.
#:
#: It was NULL on all 406 rows that carried a state until 2026-08-11, because the two resolve
#: paths in the crawl worker passed nothing.
CHECKED_BY_CRAWL = "crawl"

STALE_AFTER_DAYS = 14


class Status:
    """A channel's availability, and when that was established.

    **Both halves or neither.** "Live" on its own is not a finding; "live, checked 3 days ago"
    is, and "live, last checked six weeks ago" is a prompt to look again. This is the same
    argument `docs/unified-index.md` makes for keeping observation time beside event time —
    without it, "nothing has changed" and "nobody has looked" are indistinguishable, and they
    are opposite conclusions.
    """

    __slots__ = ("state", "checked_at", "ban", "age_days", "detail")

    def __init__(self, state=UNCHECKED, checked_at=None, ban=None, age_days=None, detail=""):
        self.state = state
        self.checked_at = checked_at
        self.ban = ban
        self.age_days = age_days
        self.detail = detail

    @property
    def label(self):
        return self.ban.label if (self.state == BANNED and self.ban) else \
            STATE_LABELS.get(self.state, STATE_LABELS[UNCHECKED])

    @property
    def is_stale(self):
        """Whether the answer is too old to be quoted as current."""
        if self.checked_at is None:
            return True
        return self.age_days is not None and self.age_days >= STALE_AFTER_DAYS

    @property
    def is_known(self):
        return self.state != UNCHECKED and self.checked_at is not None

    def __repr__(self):
        return f"Status({self.state!r}, checked_at={self.checked_at!r})"


def status(channel, *, now=None):
    """What we believe about `channel`, and how old that belief is.

    `now` is passed in rather than read, so this stays a pure function and a test can place a
    check at any point in the past — the same rule every other policy module here follows.

    A recorded state wins over an inferred one: `status_state` is written by a deliberate
    check, while `restricted` may be a side effect of a resolve months ago. When neither is
    present the channel is UNCHECKED, never LIVE — claiming a channel is up because nothing says
    otherwise is exactly the confident wrong answer this whole module exists to avoid.
    """
    channel = channel or {}
    ban = of(channel)
    checked_at = channel.get("status_checked_at")
    age = _age_days(checked_at, now)

    recorded = (channel.get("status_state") or "").strip().lower()
    if recorded in STATE_LABELS:
        state = recorded
    elif ban is not None:
        state = BANNED
    else:
        # `last_crawled` is evidence somebody reached it, but it is not a status check: a
        # restricted channel serves an empty history without an error, so a successful-looking
        # crawl proves less than it appears to.
        state = UNCHECKED

    if state == BANNED and checked_at is None:
        # The ban came from a resolve that did not stamp a check time. The disposition is
        # real; its age is not known, and saying so is better than implying it is current.
        checked_at, age = channel.get("last_crawled"), _age_days(channel.get("last_crawled"), now)

    return Status(state=state, checked_at=checked_at, ban=ban, age_days=age,
                  detail=(channel.get("restriction_reason") or "") if state != LIVE else "")


def _age_days(when, now):
    """Whole days between a stored check and `now`.

    Both sides go through `clock.as_utc`, which reads a naive value as **server-local** — see
    that module. `status_checked_at` is written by Postgres `NOW()` on a box running IST, so
    reading it as UTC put every age 5h30m out and, near a boundary, changed what the page said
    about how stale a check was.
    """
    seconds = clock.age_seconds(when, now)
    return None if seconds is None else int(seconds // 86400)


def sort_key(channel):
    """Order a banned list: a jurisdiction acting first, then by how much we hold.

    Within a category, channels with more collected evidence come first — a takedown we have
    messages for is one a report can actually describe.
    """
    ban = of(channel) or Ban()
    return (ban.rank, 0 if ban.targets_india else 1,
            -int(channel.get("evidence_count") or 0),
            str(channel.get("username") or ""))


def summary(channels):
    """`{category: count}` over a collection of channel rows, banned ones only."""
    counts = {}
    for channel in channels or ():
        ban = of(channel)
        if ban is not None:
            counts[ban.category] = counts.get(ban.category, 0) + 1
    return counts


__all__ = ["APPLE_TERMS", "BANNED", "CHECKED_BY_CRAWL", "COPYRIGHT", "GONE", "LABELS", "LAW", "LIVE", "PORN",
           "SEVERITY", "STALE_AFTER_DAYS", "STATE_LABELS", "TERMS", "UNCHECKED", "UNKNOWN",
           "Ban", "Status", "is_banned", "of", "parse", "sort_key", "status", "summary"]
