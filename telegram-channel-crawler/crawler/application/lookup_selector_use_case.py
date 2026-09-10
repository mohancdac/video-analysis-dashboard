"""Reverse lookup on any selector: paste a thing, get who was pushing it.

Generalises `reverse_lookup.lookup_website`, which answers the same question for domains only.
The index has held seven kinds since it was built; this makes six of them reachable. Measured
on the live data, counting only selectors seen in more than one channel — the ones that link
operators — that is 1,943 crypto wallets and 9,530 exact URLs that no page could ask about.

**The analyst does not declare the kind.** `selectors.detect` reads it from the paste and the
result says what it decided, with the alternatives. Silently guessing wrong would return
nothing, which is indistinguishable from a selector that genuinely is not in the index — the
same invisible miss the normalization rules exist to prevent.

Audited like the website lookup and for the same reason: the output is an evidence CSV that
gets handed on, so who asked what, when, and how much came back belongs in the record.
"""

from dataclasses import dataclass, field

from crawler.domain.extraction import extractors
from crawler.domain.policy import selectors as sel
from crawler.domain.policy.permissions import Action, require


class SelectorQueryError(ValueError):
    """The pasted text is not something that can be looked up."""


@dataclass(frozen=True)
class SelectorLookup:
    """What a reverse lookup found. Read-only, so a view cannot reshape the evidence."""

    raw: str
    kind: str
    value: str
    why: str = ""
    #: Other readings of the same paste, so a wrong guess is recoverable.
    alternatives: tuple = ()
    #: Stored selector values that matched, exactly as normalized.
    matched: tuple = ()
    #: One row per promoting channel, highest risk first.
    channels: tuple = ()
    #: Selectors the matched channels *also* share — the operator signal.
    shared: tuple = ()
    #: Per-value usage for the selectors that matched.
    usage: tuple = ()
    #: Liveness verdicts, for domain and URL lookups.
    statuses: dict = field(default_factory=dict)
    #: How many selectors of this kind exist — the denominator behind "nothing found".
    searched: int = 0
    #: Near-miss values, populated only on a miss.
    suggestions: tuple = ()

    @property
    def found(self):
        return bool(self.channels)

    @property
    def total_mentions(self):
        return sum(int(c.get("mentions") or 0) for c in self.channels)

    @property
    def channel_ids(self):
        return tuple(c["channel_id"] for c in self.channels)

    @property
    def shared_by_kind(self):
        """`{kind: [rows]}` for rendering the co-occurrence section in sections."""
        grouped = {}
        for row in self.shared:
            grouped.setdefault(row["kind"], []).append(row)
        return grouped


def lookup_selector(actor, run, text, *, index, kind=None, include_subdomains=True,
                    with_shared=True, audit=None):
    """Channels that emitted whatever `text` names. Returns a `SelectorLookup`.

    `kind` overrides detection, for when the analyst corrects a guess. Raises
    `SelectorQueryError` when the text cannot be read as any selector — an input problem worth
    a message, not an empty result. Raises `NotAuthorized` before reading anything.
    """
    require(actor, Action.WEBSITE_REVERSE_LOOKUP)

    raw = (text or "").strip()
    if not raw:
        raise SelectorQueryError("Paste something to look up.")

    guesses = sel.detect(raw, extractors)
    if kind:
        chosen = next((g for g in guesses if g.kind == kind), None)
        if chosen is None:
            # An explicit override for a reading detection did not offer. Honour it if the
            # value normalizes — the analyst may know something the patterns do not.
            value = sel.normalize(kind, raw)
            if not value:
                raise SelectorQueryError(
                    f"`{raw}` cannot be read as {_label(kind)}.")
            chosen = sel.Guess(kind, value, "you chose this")
    elif guesses:
        chosen = guesses[0]
    else:
        raise SelectorQueryError(
            f"`{raw}` is not a website, address, handle or identifier this can look up.")

    alternatives = tuple(g for g in guesses if g.kind != chosen.kind)

    matched = index.resolve(chosen.kind, chosen.value,
                            include_similar=(chosen.kind == sel.URL))
    if chosen.kind == sel.DOMAIN and include_subdomains:
        # Operators spread infrastructure across subdomains, so this is on by default. The
        # rule is `host == q or host endswith '.' + q`, never a substring — see the adapter.
        seen = {i for i, _ in matched}
        matched += [row for row in index.subdomains_of(chosen.value) if row[0] not in seen]

    selector_ids = [i for i, _ in matched]
    channels = tuple(index.channels_promoting(selector_ids))
    shared = tuple(index.co_occurring(selector_ids)) if (with_shared and channels) else ()
    usage = tuple(index.usage(selector_ids)) if matched else ()

    values = tuple(v for _, v in matched)
    statuses = (index.probe_results(values)
                if chosen.kind in (sel.DOMAIN, sel.URL) and values else {})
    # Only on a miss: on a hit it is noise, and it walks the selector table again.
    suggestions = () if matched else tuple(index.similar_values(chosen.kind, chosen.value))

    result = SelectorLookup(
        raw=raw, kind=chosen.kind, value=chosen.value, why=chosen.why,
        alternatives=alternatives, matched=values, channels=channels, shared=shared,
        usage=usage, statuses=statuses,
        searched=index.counts_by_kind().get(chosen.kind, 0),
        suggestions=suggestions,
    )

    if audit is not None:
        audit.record(actor, Action.WEBSITE_REVERSE_LOOKUP, outcome="ok", run=run,
                     target_platform="telegram", target_key=chosen.value,
                     detail={"query": raw, "kind": chosen.kind, "value": chosen.value,
                             "matched_values": list(values),
                             "channels": len(channels), "mentions": result.total_mentions,
                             "shared_selectors": len(shared),
                             "searched": result.searched})
    return result


#: Human names for the kinds an analyst can search. Presentation would normally own this, but
#: the use case raises errors naming a kind and those messages are read by a person.
LABELS = {
    sel.DOMAIN: "a website", sel.URL: "a URL", sel.WALLET: "a crypto address",
    sel.UPI: "a UPI ID", sel.EMAIL: "an email address", sel.PHONE: "a phone number",
    sel.TG_HANDLE: "a Telegram handle", sel.TG_INVITE: "a Telegram invite",
    sel.IMAGE_SHA256: "an image hash",
    sel.APK_SHA256: "an APK hash",
}


def _label(kind):
    return LABELS.get(kind, kind)


__all__ = ["LABELS", "SelectorLookup", "SelectorQueryError", "lookup_selector"]
