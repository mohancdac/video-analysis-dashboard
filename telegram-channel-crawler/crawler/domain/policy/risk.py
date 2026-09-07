"""Whose verdict wins when an analyst disagrees with the classifier.

The classifier is a triage aid. It is wrong in both directions: it labels real gambling
channels `Low Risk / Clean` when their evidence is thin, and it labels crypto channels
ambiguous when they cross-promote betting vocabulary. An analyst who has read the messages
knows better, and until now had nowhere to put that.

**A manual verdict does not overwrite the computed one — it sits beside it.** `reclassify_run`
and `rescore_channel` rewrite `risk_score` and `classifier_result` wholesale from stored
evidence, so a judgement written into those columns would be silently erased the next time
either ran. Both are pressed routinely. Storing the override separately and resolving at read
time is the only arrangement where "an analyst decided this" survives a reclassification.

**The distinction has to survive to the reader too.** A score a human set and a score a model
produced are different claims, and a report that presents them identically is misleading in a
way that matters — these documents get handed on. Everything here returns the provenance
alongside the value so a caller can say which it is.

**Why the classification matters more than the number.** The crawl frontier expands from
channels whose `classifier_result` is in the gambling set; the numeric score gates almost
nothing. So an analyst correcting a mislabelled channel is not adjusting a display value —
they are making that channel's entire reference network visible to the crawler, or hiding it.
See `frontier.expandable_classes` and the note on `effective_classification` below.

**Resolving at read time only works if the readers do it.** For a while they did not: this
module was imported by the Investigation page and by nothing else, so an escalation showed up
on the one page where it was entered and nowhere at all in the Dashboard, the CSV, the
reports, Reverse Lookup or the crawl. There are now two ways to resolve it and every reader
uses one of them — `applied` for code holding a channel dict, and the `effective_risk_score` /
`effective_classifier_result` generated columns for code holding a query. Both compute the
same COALESCE; the second is computed by Postgres, so no query can spell it differently.

Stdlib only, like everything under `domain/`.
"""

from dataclasses import dataclass

from crawler.domain.policy import bans

#: What an analyst may set a channel to. Deliberately the classifier's own vocabulary rather
#: than a parallel scale: two vocabularies for one field means every consumer has to know
#: both, and the frontier only recognises these.
CLASSIFICATIONS = (
    "High Risk (Gambling)",
    "Medium Risk",
    "Low Risk / Clean",
    "Crypto (non-gambling)",
)

#: Score attached to a classification when an analyst does not name one. Mid-band on purpose:
#: an override is a statement about *which class* a channel is in, and inventing a precise
#: number to go with it would dress a judgement up as a measurement.
DEFAULT_SCORES = {
    "High Risk (Gambling)": 85,
    "Medium Risk": 50,
    "Low Risk / Clean": 5,
    "Crypto (non-gambling)": 5,
}

#: A reason is mandatory and must say something. The point of the field is that a later reader
#: — or an auditor — can tell why the machine was overruled; "x" or "asdf" does not do that.
MIN_REASON_LENGTH = 10

#: Where a numeric score turns into "High" / "Medium" / "Low" for display. Was three
#: unsynchronised copies — the Dashboard, Control Center and Reverse Lookup at 60, the
#: channel report at 70 — so a channel scoring 65 was High Risk everywhere except its own
#: exported report. One home for the cutoff, so a copy can no longer drift from the others.
HIGH_RISK_THRESHOLD = 60
MEDIUM_RISK_THRESHOLD = 30


#: The bands a channel roster is grouped into. Not simply the score bands: `UNASSESSED` and
#: `BANNED_ONLY` are statements about whether the channel could be *read* at all, which is a
#: different question from what was found in it.
HIGH, MEDIUM, LOW, UNASSESSED = "high", "medium", "low", "unassessed"
BANDS = (HIGH, MEDIUM, LOW, UNASSESSED)

#: In no risk band at all -- only in the banned list. See `bucket`.
BANNED_ONLY = "banned_only"

#: What the classifier writes when there was nothing to score.
_UNREAD = ("Unassessed", "Unclassified")


def is_unassessed(channel):
    """Scored low because nobody could read it, rather than because it is clean.

    An image-only channel, or one Telegram geo-restricts so it returns an empty history,
    scores 0 for lack of evidence. Leaving those in "Low Risk" reads as a clean bill of health
    for exactly the channels that still need looking at.

    A banned channel is never unassessed: Telegram assessed it and acted.
    """
    if bans.is_banned(channel):
        return False
    return str(effective(channel).classification or "").startswith(_UNREAD)


def bucket(channel):
    """Which risk band this channel belongs in, or `BANNED_ONLY` for none of them.

    **Below the medium cutoff a ban takes the row out of both low and unassessed.** "Low Risk"
    would read as a clean bill of health for a channel Telegram removed, and "Unassessed" as
    one nobody has looked at -- the two ways of being wrong that the split exists to keep
    apart. At or above the cutoff the assessment stands on its own evidence and the channel
    appears in both places: it is genuinely high risk *and* banned.

    Reads the effective verdict, so an analyst's override moves the channel between bands.
    That is the whole point -- escalating a channel and watching it stay in Low Risk is the
    bug this module exists to prevent.
    """
    score = effective(channel).score
    if score >= HIGH_RISK_THRESHOLD:
        return HIGH
    if score >= MEDIUM_RISK_THRESHOLD:
        return MEDIUM
    if bans.is_banned(channel):
        return BANNED_ONLY
    return UNASSESSED if is_unassessed(channel) else LOW


def tally(channels):
    """How many channels sit in each band, plus `banned`, which overlaps the bands above 30."""
    counts = {band: 0 for band in BANDS}
    counts["banned"] = 0
    for channel in channels:
        found = bucket(channel)
        if found in counts:
            counts[found] += 1
        if bans.is_banned(channel):
            counts["banned"] += 1
    return counts


#: The one selectable name that is not a band. `banned` OVERLAPS the bands above the medium
#: cutoff rather than replacing them, so it is asked for by name and `bucket` never returns it.
BANNED = "banned"

#: Every name a caller may select on. `BANDS` plus `banned`.
SELECTABLE = BANDS + (BANNED,)


def select_band(channels, band, *, targets_india=False):
    """The channels in one selectable band, in the order that band is read in.

    **One definition, because two readers of a band must never disagree about who is in it.**
    The console's tab and the CSV export of the same tab are the obvious pair: a CSV that
    approximated "high risk" as a score threshold would quietly differ from the table above
    the download button, and the difference would be exactly the rows the split exists to keep
    apart -- an analyst's override, and a channel banned below the cutoff.

    `banned` is sorted by `bans.sort_key`, which groups by what Telegram acted on; a risk band
    is sorted by score and then by audience, because the question a person is asking of it is
    "what is worst, and how many people saw it".

    Raises ValueError for a name that is not selectable. A silently empty result would read as
    a band with nothing in it.
    """
    wanted = (band or "").strip().lower()
    if wanted not in SELECTABLE:
        raise ValueError(f"unknown band {band!r}; expected one of {', '.join(SELECTABLE)}")

    if wanted == BANNED:
        rows = [c for c in channels if bans.is_banned(c)]
        rows.sort(key=bans.sort_key)
    else:
        rows = [c for c in channels if bucket(c) == wanted]
        rows.sort(key=lambda c: (_int(_get(c, "risk_score"), 0),
                                 _int(_get(c, "member_count"), 0)),
                  reverse=True)

    if targets_india:
        rows = [c for c in rows if _get(c, "targets_india")]
    return rows


class InvalidOverride(ValueError):
    """The override cannot be applied as stated."""


@dataclass(frozen=True)
class Risk:
    """A channel's effective risk, and where it came from."""

    score: int
    classification: str
    source: str          # "analyst" | "classifier"
    reason: str = ""
    set_by: str = ""
    set_at: object = None

    @property
    def is_manual(self):
        return self.source == "analyst"

    @property
    def label(self):
        """One line for a UI or a report. Never presents a human verdict as a computed one."""
        if not self.is_manual:
            return self.classification
        who = f" by {self.set_by}" if self.set_by else ""
        return f"{self.classification} (set{who})"


def effective(row):
    """The risk to act on, from a channel row (anything supporting `[]` or `.get`).

    Falls back to the classifier whenever no override is present, so every caller can use this
    unconditionally rather than remembering which channels have one.
    """
    manual_class = _get(row, "manual_classifier_result")
    if manual_class:
        score = _get(row, "manual_risk_score")
        return Risk(
            score=_int(score, DEFAULT_SCORES.get(manual_class, 50)),
            classification=manual_class,
            source="analyst",
            reason=_get(row, "manual_risk_reason") or "",
            set_by=_get(row, "manual_risk_by") or "",
            set_at=_get(row, "manual_risk_at"),
        )
    return Risk(
        score=_int(_get(row, "risk_score"), 0),
        classification=_get(row, "classifier_result") or "Unclassified",
        source="classifier",
    )


def effective_classification(row):
    """Just the class — what the crawl frontier gates on.

    Split out because this is the consequential half. `frontier.expandable_classes` decides
    whether a channel's references may become crawl work from its *classification*, not its
    score, so this is the value that decides whether an analyst's correction reaches the crawl
    at all.
    """
    return effective(row).classification


#: Keys `applied` writes. Named here so a reader can be checked for carrying provenance
#: without importing the function that produced it.
SOURCE_KEY = "risk_source"
SET_BY_KEY = "risk_set_by"


def applied(row):
    """A channel row with the override resolved into `risk_score` / `classifier_result`.

    The read-path counterpart to the `effective_*` columns, for the many places that already
    hold a channel dict rather than a query they can change. Everything a caller was already
    reading keeps its name and its meaning; what changes is that the value is now the one the
    team acts on rather than the one the model last computed.

    **`risk_source` and `risk_set_by` come with it, always.** A score a human set and a score
    a model produced are different claims, and silently swapping one for the other would trade
    this module's bug for a worse one: a document that presents an analyst's judgement as a
    measurement. Callers that show the value are expected to show where it came from; the keys
    are present (blank for `classifier`) so a table cannot half-adopt this.

    Returns a new dict. The input is left alone, because `manual_*` and the classifier's own
    columns both remain readable — the Investigation page still says what the classifier
    thought, which is the one place that question is worth asking.
    """
    value = effective(row)
    out = dict(row)
    out["risk_score"] = value.score
    out["classifier_result"] = value.classification
    out[SOURCE_KEY] = value.source
    out[SET_BY_KEY] = value.set_by if value.is_manual else ""
    return out


def validate(classification, score, reason):
    """Check an override before anything is written. Returns the (score, reason) to store.

    Raises `InvalidOverride` with a message meant for the analyst, not a stack trace.
    """
    if classification not in CLASSIFICATIONS:
        raise InvalidOverride(
            f"{classification!r} is not one of: {', '.join(CLASSIFICATIONS)}.")

    cleaned = (reason or "").strip()
    if len(cleaned) < MIN_REASON_LENGTH:
        raise InvalidOverride(
            "Give a reason of at least "
            f"{MIN_REASON_LENGTH} characters. It is stored with the change and is what "
            "tells a later reader why the classifier was overruled.")

    if score is None:
        score = DEFAULT_SCORES.get(classification, 50)
    try:
        score = int(score)
    except (TypeError, ValueError):
        raise InvalidOverride("The score must be a whole number between 0 and 100.") from None
    if not 0 <= score <= 100:
        raise InvalidOverride("The score must be between 0 and 100.")

    return score, cleaned


def expands_the_crawl(previous, new, expandable):
    """Whether this change turns a channel into an expansion source, or stops it being one.

    Returns "opened", "closed", or "" — the caller uses it to warn about the queue. A change
    from Low Risk to High Risk does not merely relabel: it makes every reference that channel
    ever posted eligible to become crawl work, and the reverse makes its pending references
    prunable. Neither is obvious from the act of picking a label from a list, so the caller has
    to be able to say so before it happens.
    """
    was = previous in expandable
    now = new in expandable
    if now and not was:
        return "opened"
    if was and not now:
        return "closed"
    return ""


def band(score):
    """"high" / "medium" / "low", and the label a table or report prints for it.

    The single definition of the cutoffs above. A caller wanting just the class name can
    do `band(score)["cls"]`.
    """
    try:
        value = int(score or 0)
    except (TypeError, ValueError):
        value = 0
    if value >= HIGH_RISK_THRESHOLD:
        return {"cls": "high", "label": "HIGH"}
    if value >= MEDIUM_RISK_THRESHOLD:
        return {"cls": "medium", "label": "MEDIUM"}
    return {"cls": "low", "label": "LOW"}


def _get(row, key):
    if row is None:
        return None
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return getattr(row, key, None)


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


__all__ = ["BANDS", "BANNED", "BANNED_ONLY", "CLASSIFICATIONS", "DEFAULT_SCORES", "HIGH",
           "HIGH_RISK_THRESHOLD", "InvalidOverride", "LOW", "MEDIUM",
           "MEDIUM_RISK_THRESHOLD", "MIN_REASON_LENGTH", "SELECTABLE", "SET_BY_KEY",
           "SOURCE_KEY", "Risk", "UNASSESSED", "applied", "band", "bucket", "effective",
           "effective_classification", "expands_the_crawl", "is_unassessed", "select_band",
           "tally", "validate"]
