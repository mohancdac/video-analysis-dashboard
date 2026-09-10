"""One search across every selector kind, down to the message the string appeared in.

`lookup_selector` answers a precise question narrowly: does this exact normalized value exist,
as this one kind. It calls `selectors.detect`, takes the best guess, and offers the rest as
buttons the analyst has to press and re-search. That shape came from a page that only knew
about websites, and it has three costs an analyst pays every day:

* **One kind at a time.** A paste is a handle *or* a URL *or* a domain. `t.me/foo` is all
  three and the index holds all three, so the lookup that returns least is the one that runs.
* **Exact or nothing.** A fragment out of a complaint — a brand stem, half an affiliate code —
  cannot be asked about at all. Measured: `rummy` matches 240 stored values across three
  kinds, promoted by six channels. There was no way to see that.
* **No message.** The answer stops at "twelve channels, 340 mentions". The evidence that goes
  into a report is the post itself, and reaching it meant leaving for the Investigation page.

So: every reading resolved at once, a substring sweep across all kinds beside it, and the
messages underneath. What this does **not** do is blur the difference between those — an exact
hit and a substring hit are different claims about evidence and stay in separate tiers, ranked
and labelled, because these results are exported and handed on.

The message-text search is opt-in and deliberately so. It answers a different question (who
*said* this, not who *posted this identifier*), and it costs a ~0.5 s scan of 129 MB that six
or seven concurrent analysts would otherwise pay on every keystroke's worth of curiosity.

Audited like every lookup here: who asked what, when, and how much came back. **Never the
message bodies** — an audit row records that evidence was retrieved, not a second copy of it,
the same rule `channel_report` follows.
"""

from dataclasses import dataclass, field

from crawler.application.lookup_selector_use_case import LABELS, SelectorQueryError
from crawler.domain.extraction import extractors
from crawler.domain.policy import search as policy
from crawler.domain.policy import selectors as sel
from crawler.domain.policy.permissions import Action, require


@dataclass(frozen=True)
class Section:
    """One kind's answer: what matched, and who is behind each match.

    A section per kind rather than one merged ranking. An analyst arriving with a fragment
    wants "which websites match, and who pushes them"; merging that with wallets, phone numbers
    and message text into a single table buries every answer inside the others.

    `total` is what matched before the cap and `corpus` is how many of the kind exist at all.
    Both are carried because an empty section means two completely different things depending
    on them — no match against 10,137 websites is a statement about the query, and no match
    against 4 UPI IDs is a statement about collection.
    """

    kind: str
    rows: tuple = ()
    total: int = 0
    corpus: int = 0
    #: False when an opt-in section was not requested — distinct from requested-and-empty.
    searched: bool = True
    note: str = ""

    @property
    def label(self):
        return policy.section_label(self.kind)

    @property
    def found(self):
        return bool(self.rows)

    @property
    def truncated(self):
        return self.total > len(self.rows)

    @property
    def channels(self):
        """Distinct channels named anywhere in this section."""
        seen = {}
        for row in self.rows:
            for channel in row.get("promoting") or ():
                seen.setdefault(channel["channel_id"], channel)
            if row.get("channel_id") is not None:
                seen.setdefault(row["channel_id"], row)
        return tuple(seen.values())


@dataclass(frozen=True)
class UniversalSearch:
    """What one universal search found. Frozen, so a view cannot reshape the evidence."""

    raw: str
    #: One per kind, in `policy.SECTION_ORDER`. The page renders these and nothing else.
    sections: tuple = ()
    #: Every way the paste was read, best first, as `selectors.Guess` objects. Plural by
    #: design: the page reports all of them rather than picking one and hiding the rest.
    readings: tuple = ()
    #: Matched selectors, ranked. Dicts with kind, value, tier, channels, mentions, first/last.
    matches: tuple = ()
    #: One row per channel that emitted any match, highest risk first.
    channels: tuple = ()
    #: What else those channels share — the operator signal. Exclusivity-ranked.
    shared: tuple = ()
    #: Liveness verdicts for domain and URL matches.
    statuses: dict = field(default_factory=dict)
    #: Near-miss values, populated only on a total miss.
    suggestions: tuple = ()
    #: Plain statements about anything that was capped or skipped. Never silent.
    notes: tuple = ()
    #: Denominators: how much was searched, and how much matched before any cap.
    searched: int = 0
    sweep_total: int = 0
    message_total: int = 0
    searched_message_text: bool = False

    @property
    def found(self):
        return any(s.found for s in self.sections) or bool(self.channels)

    def section(self, kind):
        return next((s for s in self.sections if s.kind == kind), None)

    @property
    def filled_sections(self):
        return tuple(s for s in self.sections if s.found)

    @property
    def total_mentions(self):
        return sum(int(c.get("mentions") or 0) for c in self.channels)

    @property
    def channel_ids(self):
        return tuple(c["channel_id"] for c in self.channels)

    @property
    def kinds_matched(self):
        """`{kind: matched values}` — what the sweep actually reached, for the summary line."""
        counts = {}
        for row in self.matches:
            counts[row["kind"]] = counts.get(row["kind"], 0) + 1
        return counts

    @property
    def tiers_matched(self):
        counts = {}
        for row in self.matches:
            counts[row["tier"]] = counts.get(row["tier"], 0) + 1
        return counts


def search(actor, run, text, *, index, sightings=None, kind=None, include_subdomains=True,
           include_message_text=False, with_shared=True, audit=None):
    """Everything the corpus holds about `text`. Returns a `UniversalSearch`.

    `kind` restricts both the exact resolution and the sweep to one kind — for the image and
    APK upload boxes, where the analyst is not guessing, and for the "search as" corrections.
    `sightings` may be omitted, in which case the message level is skipped; the counts above it
    are unaffected.

    Raises `SelectorQueryError` when nothing can be searched at all, and `NotAuthorized` before
    reading anything.
    """
    require(actor, Action.WEBSITE_REVERSE_LOOKUP)

    raw = policy.normalize_query(text)
    if not raw:
        raise SelectorQueryError("Paste something to look up.")

    readings = _readings(raw, kind)
    notes = []

    # ---------------------------------------------------------------- what matched
    tiers = {}
    _absorb(tiers, index.exact([(g.kind, g.value) for g in readings]), policy.EXACT)

    # Only when a website is the *best* reading, which is what `lookup_selector` did and is
    # not merely conservatism. `t.me/payalearningtrick` reads as a handle first and a domain
    # third, with `t.me` as the host — expanding that returns 35 unrelated `*.t.me` subdomains
    # belonging to other people's channels, burying the one exact handle the analyst pasted.
    if readings and readings[0].kind == sel.DOMAIN and include_subdomains:
        # `host = q OR host LIKE '%.' || q`, never a substring: `notsharkroll.io` ends with the
        # same letters as `sharkroll.io` and `sharkroll.io.evil.com` starts with them.
        _absorb(tiers, [(i, sel.DOMAIN, v) for i, v in index.subdomains_of(readings[0].value)],
                policy.SUBDOMAIN)

    sweep_total = 0
    if policy.can_sweep(raw):
        swept = index.sweep(raw, limit=policy.SELECTOR_LIMIT,
                            kinds=[kind] if kind else None)
        _absorb(tiers, swept, policy.CONTAINS)
        sweep_total = index.sweep_total(raw, kinds=[kind] if kind else None)
        note = policy.truncation_note(len(swept), sweep_total)
        if note:
            notes.append(note)
    else:
        notes.append(policy.sweep_note(raw))

    selector_ids = list(tiers)

    # ---------------------------------------------------------------- who, and what else
    matches = _matches(index, selector_ids, tiers)
    channels = tuple(index.channels_promoting(selector_ids)) if selector_ids else ()
    shared = ()
    if with_shared and channels:
        # Co-occurrence is the one query that degrades with breadth — 0.54s at 605 selectors,
        # 1.49s at 5,000 — and it is a supporting section, not the answer. It gets the
        # strongest-tier selectors rather than a blind truncation, so a broad sweep does not
        # push the exact match out of its own co-occurrence.
        shared = tuple(index.co_occurring(
            [row["selector_id"] for row in matches[:policy.CO_OCCURRENCE_SELECTOR_LIMIT]]))

    values = tuple(row["value"] for row in matches)
    statuses = (index.probe_results(
        [row["value"] for row in matches if row["kind"] in (sel.DOMAIN, sel.URL)])
        if any(row["kind"] in (sel.DOMAIN, sel.URL) for row in matches) else {})

    # ---------------------------------------------------------------- the sections
    counts = index.counts_by_kind()
    built = _sections(index, sightings, raw, matches, counts, include_message_text)

    suggestions = ()
    if not selector_ids and readings:
        suggestions = tuple(index.similar_values(readings[0].kind, readings[0].value))

    result = UniversalSearch(
        raw=raw, sections=built,
        readings=tuple(readings), matches=tuple(matches), channels=channels,
        shared=shared, statuses=statuses,
        suggestions=suggestions, notes=tuple(n for n in notes if n),
        searched=(counts.get(kind, 0) if kind else sum(counts.values())),
        sweep_total=sweep_total,
        message_total=next((s.total for s in built
                            if s.kind == policy.SECTION_MESSAGE), 0),
        searched_message_text=bool(include_message_text and sightings is not None),
    )

    if audit is not None:
        audit.record(actor, Action.WEBSITE_REVERSE_LOOKUP, outcome="ok", run=run,
                     target_platform="telegram", target_key=raw,
                     detail={"query": raw, "universal": True,
                             "readings": [g.kind for g in readings],
                             "restricted_to": kind,
                             "tiers": result.tiers_matched, "kinds": result.kinds_matched,
                             "matched_values": len(values),
                             "channels": len(channels), "mentions": result.total_mentions,
                             "sections": {s.kind: len(s.rows) for s in built if s.rows},
                             "shared_selectors": len(shared),
                             "message_text": bool(include_message_text),
                             "searched": result.searched, "sweep_total": sweep_total})
    return result


# ------------------------------------------------------------------------------ internals
def _readings(raw, kind):
    """Every way `raw` can be read, or just the one the caller insisted on."""
    guesses = sel.detect(raw, extractors)
    if not kind:
        return guesses

    chosen = next((g for g in guesses if g.kind == kind), None)
    if chosen is not None:
        return [chosen]
    # An override for a reading detection did not offer. Honour it if the value normalizes —
    # an analyst correcting a guess may know something the patterns do not.
    value = sel.normalize(kind, raw)
    if not value:
        raise SelectorQueryError(f"`{raw}` cannot be read as {LABELS.get(kind, kind)}.")
    return [sel.Guess(kind, value, "you chose this")]


def _absorb(tiers, rows, tier):
    """Record `rows` at `tier`, never demoting a selector already matched more strongly.

    The whole point of tiering: a value can be both an exact hit and a substring hit of the
    same query, and reporting it as a substring hit would understate the evidence.
    """
    for selector_id, kind, value in rows:
        current = tiers.get(selector_id)
        if current is None or policy.TIER_RANK[tier] < policy.TIER_RANK[current[2]]:
            tiers[selector_id] = (kind, value, tier)


def _matches(index, selector_ids, tiers):
    """Matched selectors with their counts and tier, in reading order."""
    if not selector_ids:
        return []
    rows = []
    for row in index.usage(selector_ids):
        entry = tiers.get(row.get("selector_id"))
        rows.append({**row, "tier": entry[2] if entry else policy.CONTAINS})
    return policy.rank_matches(rows)


def _sections(index, store, raw, matches, corpus, include_optional):
    """Every section, in reading order.

    The six selector kinds share one path — they differ only in which `kind` is selected out of
    a sweep that has already happened, so there is no second query and no per-kind branch. The
    other three cannot: a channel *title* is not in the index at all, a message is not an
    identifier, and an image has no text value to list. Forcing those into the same shape would
    mean either losing titles or inventing a fake selector for every message.
    """
    built = []
    by_kind = {}
    for row in matches:
        by_kind.setdefault(row["kind"], []).append(row)

    # One round trip for the promoting channels of every matched value, across every kind.
    ranked = [r for kind in policy.SELECTOR_SECTIONS for r in by_kind.get(kind, ())]
    shown_ids = [r["selector_id"] for r in ranked[:policy.SECTION_LIMIT * 6]]
    promoting = index.channels_by_selector(shown_ids) if shown_ids else {}
    totals = index.channel_counts(shown_ids) if shown_ids else {}

    for kind in policy.SECTION_ORDER:
        if kind in policy.SELECTOR_SECTIONS:
            built.append(_selector_section(kind, by_kind.get(kind, ()), promoting, totals,
                                           corpus.get(kind, 0)))
        elif kind == policy.SECTION_CHANNEL:
            built.append(_channel_section(store, raw))
        elif kind == policy.SECTION_MESSAGE:
            built.append(_message_section(store, raw, include_optional))
        elif kind == policy.SECTION_IMAGE:
            built.append(_image_section(store, raw, include_optional))
    return tuple(built)


def _selector_section(kind, rows, promoting, totals, corpus):
    """One selector kind. The generic half — identical for all six."""
    limit = policy.section_limit(kind)
    shown = list(rows)[:limit]
    for row in shown:
        row["promoting"] = tuple(promoting.get(row["selector_id"], ()))
        # The capped list versus the true count. Showing twelve and calling it twelve when
        # there are sixty is the silent truncation this page is careful to avoid.
        row["channels_total"] = totals.get(row["selector_id"], row.get("channels") or 0)
    return Section(kind=kind, rows=tuple(shown), total=len(rows), corpus=corpus,
                   note="" if shown else policy.empty_note(kind, corpus))


def _channel_section(store, raw):
    """Channels whose own name matches. Not a selector lookup — see `channels_named`."""
    if store is None:
        return Section(kind=policy.SECTION_CHANNEL, searched=False)
    rows = store.channels_named(raw, limit=policy.SECTION_LIMIT)
    total = store.channels_named_total(raw)
    return Section(kind=policy.SECTION_CHANNEL, rows=tuple(rows), total=total,
                   corpus=total,
                   note="" if rows else policy.empty_note(policy.SECTION_CHANNEL))


def _message_section(store, raw, include_optional):
    if store is None or not include_optional:
        return Section(kind=policy.SECTION_MESSAGE, searched=False)
    rows, total = store.for_text(raw, limit=policy.MESSAGE_SECTION_LIMIT)
    return Section(kind=policy.SECTION_MESSAGE, rows=tuple(rows), total=total, corpus=total,
                   note="" if rows else policy.empty_note(policy.SECTION_MESSAGE))


def _image_section(store, raw, include_optional):
    """Text read out of pictures. The reach nothing else in this page has."""
    if store is None or not include_optional:
        return Section(kind=policy.SECTION_IMAGE, searched=False)
    rows, total = store.images_with_text(raw, limit=policy.SECTION_LIMIT)
    with_text, _stored = store.ocr_coverage()
    return Section(kind=policy.SECTION_IMAGE, rows=tuple(rows), total=total, corpus=with_text,
                   note="" if rows else policy.empty_note(policy.SECTION_IMAGE, with_text))


__all__ = ["SelectorQueryError", "UniversalSearch", "search"]
