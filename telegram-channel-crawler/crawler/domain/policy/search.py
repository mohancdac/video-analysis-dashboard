"""How a free-text search over the index is bounded, tiered and ranked.

The Reverse Lookup page used to ask one question: does this exact normalized value exist, as
this one kind. That is precise and narrow. A universal search is broad, and breadth introduces
three failure modes that are all invisible in the result:

* **A substring match presented as an exact one.** `toprummy.cc` matching a search for `rummy`
  is a weaker claim than `toprummy.cc` matching a search for `toprummy.cc`. The evidence goes
  into reports, so the two are separate tiers and never merged into one ranking.
* **A truncated result presented as complete.** A one-character query matches 136,247 of the
  152,637 stored selectors. Something must cap it, and whatever caps it must say so — an
  analyst reading 5,000 rows has no way to know 131,000 were dropped.
* **A query whose punctuation is read as syntax.** `%` and `_` are LIKE wildcards, so pasting
  `100%` or `a_b` silently matches things it should not. The existing substring path is safe
  only because `normalize_host` strips both before the query is built; free text has no such
  guarantee.

Everything here is a pure function over arguments. The adapter runs the query, this decides
what the query is allowed to be and what order the answers come back in — the same division
`frontier.py` uses.
"""

from crawler.domain.policy import selectors as _sel

#: The tiers, strongest claim first. A tier is part of the finding, not a UI detail: an
#: analyst citing a match has to be able to say whether the stored value *was* the thing they
#: searched for or merely contained it.
EXACT = "exact"
SUBDOMAIN = "subdomain"
CONTAINS = "contains"
MESSAGE_TEXT = "message_text"

#: Ranking order. Lower sorts first.
TIER_RANK = {EXACT: 0, SUBDOMAIN: 1, CONTAINS: 2, MESSAGE_TEXT: 3}

TIER_LABELS = {
    EXACT: "exact match",
    SUBDOMAIN: "subdomain of the query",
    CONTAINS: "contains the query",
    MESSAGE_TEXT: "found in message text",
}

#: Below this, a substring sweep is not run at all. Measured on the live index: `a` matches
#: 136,247 selectors, `ab` still matches tens of thousands. Two characters cannot narrow
#: anything, and returning the first 5,000 of them would be noise wearing the shape of a
#: result. Exact matching still runs at any length — a 2-character value that genuinely exists
#: is still findable.
MIN_CONTAINS_LENGTH = 3

#: Ceiling on selectors carried into the channel queries. Matches the existing
#: `lookup.CANDIDATE_LIMIT` so a broad universal search costs no more than the widest lookup
#: the page could already run. Measured at this ceiling: 908 channels, 0.49s.
SELECTOR_LIMIT = 5000

#: Ceiling on co-occurrence. It is the one query that degrades with breadth — 0.54s at 605
#: selectors, 1.49s at 5,000 — and it is a supporting section rather than the answer, so it
#: gets its own smaller budget.
CO_OCCURRENCE_SELECTOR_LIMIT = 1500

#: Ceiling on the messages shown per search. Enough to establish a pattern and read a sample;
#: the CSV carries the same rows, and the channel-level counts above are complete regardless.
SIGHTING_LIMIT = 300

#: How much of a message body is carried back. A sighting is a pointer to evidence plus enough
#: context to judge it, not a copy of the message — the full text stays in `message_evidence`
#: and the Investigation page renders it.
SNIPPET_CHARS = 400

# ------------------------------------------------------------------- the section vocabulary
#: A universal search answers one question per *kind of thing*, not one merged list. An analyst
#: arriving with a fragment wants "which websites match, and who pushes them" — merging that
#: with wallets and phone numbers into a single ranked table buries every answer in the others.
#:
#: The six below share one query: they are all `intel.selectors` rows with observations, so the
#: only difference is which `kind` is selected. That is what `_SELECTOR_SECTIONS` in the adapter
#: parameterises — a table-driven spec, the same shape `intel/projection._SELECTOR_SOURCES` and
#: `sightings._MESSAGE_SOURCES` already use, rather than one query per kind.
SECTION_DOMAIN = "domain"
SECTION_URL = "url"
SECTION_WALLET = "wallet"
SECTION_PHONE = "phone"
SECTION_EMAIL = "email"
SECTION_UPI = "upi"

#: These three do **not** share that query, and pretending they do would make the page worse:
#:
#: * `channel` is not a selector at all. A channel whose *title* matches is the answer itself,
#:   not something a channel promotes — and titles are not in `intel` in any form, so this
#:   reads `channels` directly. Measured: `bet` matches 45 titles/usernames against 34 aliases,
#:   so an alias-only search silently misses a quarter of them.
#: * `message` is the evidence table, not an identifier.
#: * `image` has no text value to list; it needs a thumbnail and its OCR.
SECTION_CHANNEL = "channel"
SECTION_MESSAGE = "message"
SECTION_IMAGE = "image"

#: Reading order. Websites first because that is what most leads arrive as; the channel's own
#: name next because it is the cheapest possible hit; the heavy free-text sections last.
SECTION_ORDER = (
    SECTION_DOMAIN, SECTION_URL, SECTION_CHANNEL, SECTION_WALLET,
    SECTION_UPI, SECTION_PHONE, SECTION_EMAIL, SECTION_MESSAGE, SECTION_IMAGE,
)

SECTION_LABELS = {
    SECTION_DOMAIN: "Websites",
    SECTION_URL: "Links",
    SECTION_CHANNEL: "Channel names",
    SECTION_WALLET: "Crypto wallets",
    SECTION_UPI: "UPI IDs",
    SECTION_PHONE: "Phone numbers",
    SECTION_EMAIL: "Email addresses",
    SECTION_MESSAGE: "Messages",
    SECTION_IMAGE: "Text inside images",
}

#: What each section counts, for the "N of M" line. Written per kind because "12 of 10,137
#: websites" and "12 of 4 UPI IDs" carry very different information about a miss.
SECTION_NOUNS = {
    SECTION_DOMAIN: "websites", SECTION_URL: "links", SECTION_CHANNEL: "channels",
    SECTION_WALLET: "wallet addresses", SECTION_UPI: "UPI IDs",
    SECTION_PHONE: "phone numbers", SECTION_EMAIL: "email addresses",
    SECTION_MESSAGE: "messages", SECTION_IMAGE: "images",
}

#: The six that come from one parameterised query over `intel.selectors`.
SELECTOR_SECTIONS = (SECTION_DOMAIN, SECTION_URL, SECTION_WALLET,
                     SECTION_PHONE, SECTION_EMAIL, SECTION_UPI)

#: Sections that cost a scan rather than an index read, so they are opt-in. Measured: message
#: text is a 0.5 s sequential scan of 129 MB, OCR 0.1 s over 35 MB. Cheap alone, not cheap
#: multiplied by six or seven analysts searching at once.
OPTIONAL_SECTIONS = (SECTION_MESSAGE, SECTION_IMAGE)

#: Per-section row caps. Messages get the larger budget because a message list is skimmed for a
#: pattern, while a list of 500 domains is not read at all.
SECTION_LIMIT = 100
MESSAGE_SECTION_LIMIT = 500

#: How many promoting channels are carried per matched value. Beyond this the list stops being
#: read and starts being scrolled past; the full set is one click away on the value itself.
CHANNELS_PER_VALUE = 12


def section_limit(section):
    """Row cap for one section."""
    return MESSAGE_SECTION_LIMIT if section == SECTION_MESSAGE else SECTION_LIMIT


def section_label(section):
    return SECTION_LABELS.get(section, section)


def section_noun(section):
    return SECTION_NOUNS.get(section, f"{section} values")


#: What an empty section says when counting the corpus would cost more than the answer is
#: worth. A channel's name and a message body are searched directly rather than through the
#: index, so there is no cheap denominator to quote and inventing one would be worse than
#: saying plainly what was looked at.
_EMPTY_DIRECT = {
    SECTION_CHANNEL: "No channel's title, handle or former handle contains this.",
    SECTION_MESSAGE: "No stored message text contains this.",
}


def empty_note(section, total_in_corpus=None):
    """What an empty section should say.

    Never just "none". A kind with four values in the whole corpus and a kind with 116,023 are
    both capable of returning nothing, and only one of those is a statement about the query —
    the other is a collection gap. An analyst reading a blank panel cannot tell them apart.

    `total_in_corpus=None` means the denominator is not cheaply knowable; the note then says
    what was searched instead of quoting a number nobody counted.
    """
    if section in _EMPTY_DIRECT:
        return _EMPTY_DIRECT[section]
    noun = section_noun(section)
    if total_in_corpus is None:
        return f"No {noun} match."
    if not total_in_corpus:
        return (f"No {noun} have been collected yet, so this could not match. "
                f"That is a gap in collection, not a result.")
    return f"No {noun} match, out of {total_in_corpus:,} collected."


#: Kinds the index holds that no message can be attributed to, and why.
#:
#: This is a rule about what the evidence can support, not a storage detail, which is why it
#: lives here rather than with the queries. Both of these are recorded against the channel they
#: identify rather than against a post: an alias is a property of the channel over a period.
#: Rendering them as an empty message list would read as "never posted", a different and wrong
#: claim — the same reasoning that makes `channel_report` print an empty section rather than
#: drop it.
UNTRACEABLE_KINDS = {
    _sel.TG_HANDLE: "handles come from the channel's alias history, which records when a name "
                    "was in use rather than a message it appeared in",
    _sel.TG_INVITE: "invites are recorded against the channel they resolve to, not the post "
                    "that carried them",
}


class QueryTooShort(ValueError):
    """The query cannot be swept, and the caller must say so rather than return nothing."""


def normalize_query(text):
    """The searchable form of what was pasted: trimmed, with interior runs of whitespace kept.

    Deliberately *not* folded or stripped of punctuation. The query is matched against
    `value_norm`, which has already been through `selectors.normalize`, and case-insensitivity
    is applied by the comparison rather than by mangling the query — a wallet address is
    case-sensitive as stored, and lowercasing here would make the query and the value
    disagree about what they are.
    """
    return (text or "").strip()


def escape_like(text, escape="\\"):
    """`text` with LIKE metacharacters neutralised, for use with `ESCAPE`.

    `\\`, `%` and `_` in that order — the escape character first, or escaping the others
    would re-escape the escapes. Without this, `100%` matches every value beginning `100`
    and `a_b` matches `axb`, both silently and both wrong in a way no analyst would spot.
    """
    out = (text or "").replace(escape, escape + escape)
    return out.replace("%", escape + "%").replace("_", escape + "_")


def can_sweep(query):
    """Whether a substring sweep is worth running for `query`."""
    return len(normalize_query(query)) >= MIN_CONTAINS_LENGTH


def sweep_note(query):
    """Why a sweep was not run, or "" when it was.

    Returned rather than raised because an exact match may still have been found, and a
    lookup that found something must not be reported as a failure.
    """
    if can_sweep(query):
        return ""
    return (f"Only exact matches were searched — a partial-text sweep needs at least "
            f"{MIN_CONTAINS_LENGTH} characters.")


def truncation_note(shown, total, limit=SELECTOR_LIMIT):
    """A plain statement that results were cut, or "" when they were not.

    The whole reason this function exists: a capped result set and a complete one look
    identical, and the difference decides whether "nothing else matched" is a finding or an
    artefact of the cap.
    """
    if total is None or total <= shown or shown < limit:
        return ""
    return (f"Showing {shown:,} of {total:,} matching values — the rest were not searched. "
            f"Narrow the query to see them.")


def rank_matches(rows):
    """Matched selectors in the order an analyst should read them.

    Tier first, so an exact hit is never buried under substring noise; then how many channels
    share the value, because a value in twelve channels is a network and a value in one is a
    detail; then sightings; then the value itself so the order is stable between runs of the
    same query.

    `rows` are dicts with `tier`, `channels`, `mentions`, `kind`, `value`. Returns a new list.
    """
    return sorted(rows, key=lambda r: (
        TIER_RANK.get(r.get("tier"), len(TIER_RANK)),
        -int(r.get("channels") or 0),
        -int(r.get("mentions") or 0),
        str(r.get("kind") or ""),
        str(r.get("value") or ""),
    ))


def rank_sightings(rows):
    """Message sightings, most recent first.

    Recency rather than risk: the channel table above already ranks by risk, and what this
    section answers is "what does this look like in the wild, lately". A sighting with no date
    sorts last rather than first — an undated row is missing information, and putting it at the
    top would present the least-known evidence as the most current.
    """
    return sorted(rows, key=lambda r: (
        r.get("message_date") is None,
        _negated_date(r.get("message_date")),
        str(r.get("channel_id") or ""),
        int(r.get("message_id") or 0),
    ))


def _negated_date(value):
    """A sort key that puts later dates first without needing `reverse=`.

    `reverse=True` would also flip the tie-breakers, which have to stay ascending for the
    order to be stable.
    """
    return -value.timestamp() if value is not None else 0.0


def snippet(text, query, *, width=SNIPPET_CHARS):
    """`text` reduced to a window around the first case-insensitive hit on `query`.

    Centred on the match rather than taken from the start, because these messages open with
    the same block of emoji and marketing for hundreds of posts and a leading slice would show
    an analyst the identical opening every time while hiding the one line that matched.

    Returns `(snippet, offset)` — the offset of the match *within the snippet*, or -1 when the
    query does not occur literally in the text. It legitimately may not: the match was against
    a normalized selector value, and the message may spell it with a word joiner, in
    mathematical-bold, or defanged.
    """
    body = text or ""
    needle = normalize_query(query)
    where = body.casefold().find(needle.casefold()) if needle else -1

    if where < 0:
        return (body[:width] + ("…" if len(body) > width else ""), -1)

    start = max(0, where - width // 3)
    end = min(len(body), start + width)
    piece = body[start:end]
    if start > 0:
        piece = "…" + piece
    if end < len(body):
        piece = piece + "…"
    return (piece, where - start + (1 if start > 0 else 0))


__all__ = ["CONTAINS", "CO_OCCURRENCE_SELECTOR_LIMIT", "EXACT", "MESSAGE_TEXT",
           "MIN_CONTAINS_LENGTH", "QueryTooShort", "SELECTOR_LIMIT", "SIGHTING_LIMIT",
           "SNIPPET_CHARS", "SUBDOMAIN", "TIER_LABELS", "TIER_RANK", "UNTRACEABLE_KINDS",
           "can_sweep", "escape_like", "normalize_query", "rank_matches", "rank_sightings",
           "snippet", "sweep_note", "truncation_note"]
