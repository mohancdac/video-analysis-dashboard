"""What one fetch is allowed to read, and what that fetch may then claim.

An analyst investigating one channel rarely wants "the newest 300 messages". They want the
messages around a date, or every post that names a UPI id, or only the files. All of that is in
Telegram's own `messages.getHistory` / `messages.search` and Telethon puts it on
`iter_messages`. None of it was reachable from here: the queue carried one number,
`{"limit": N}`, and everything else took the crawler's default.

This module is the vocabulary, the bounds, and the one rule that costs something to learn.

**A narrowed fetch must not re-score the channel.** `fetch_history` ends by running the
classifier over the messages it just read and writing the verdict to `channels`. That is
correct for an ordinary pass, which reads the newest N messages of everything. It is wrong for
a fetch filtered to documents, or searched for one word: those return a deliberately biased
sample by design, and scoring it would overwrite a verdict computed from a channel's whole
history with a verdict computed from forty pictures. A channel would get *safer* the more
precisely an analyst looked at it. `is_representative` is that rule, stated once, and the
worker reads it rather than deciding again.

The same reasoning does **not** apply to observations, edges or media. Those are additive
facts — a domain seen in a filtered fetch was really seen — and adding them can only improve
what is known. It is the *summary* that a biased sample must not rewrite.

**Two ends of a date range, from two different places.** Telegram gives one date offset per
call and no second bound: `before_date` is Telegram's, and it is exact. `stop_date` is ours,
applied while iterating, and it only ever stops the read early. Saying which is which matters,
because the Telegram-side bound costs nothing and ours costs the messages we read and discard
before reaching it.

Stdlib only, and every value is checked here rather than at the widget: `crawl_tasks.params`
is also written by scripts and could be hand-edited, and the worker must not be the thing that
discovers a 90,000-message pull.
"""

from dataclasses import dataclass
from datetime import date, datetime, timezone

from crawler.domain.policy.crawl_limits import (
    MAX_REFETCH_MESSAGES,
    MIN_REFETCH_MESSAGES,
    clamp_refetch_depth,
)


class InvalidWindow(ValueError):
    """The requested window cannot be honoured, and the reason is worth reading."""


# --------------------------------------------------------------------------- media kinds
#: Server-side media filters, named here and translated in the Telegram adapter. The domain
#: says "files"; only `adapters/telegram/telethon_source.py` knows the word
#: `InputMessagesFilterDocument`, which is the whole reason the port exists.
#:
#: Deliberately a short list. Telethon exposes sixteen filters, and the ones left out
#: (contacts, geo, phone calls, my mentions, round video) describe private-chat traffic that a
#: broadcast channel investigation never has.
MEDIA_ANY = ""
MEDIA_PHOTOS = "photos"
MEDIA_VIDEOS = "videos"
MEDIA_FILES = "files"
MEDIA_LINKS = "links"
MEDIA_VOICE = "voice"
MEDIA_MUSIC = "music"
MEDIA_GIFS = "gifs"
MEDIA_PINNED = "pinned"

#: Ordered, because it is also the order of the control that offers them.
MEDIA_KINDS = (
    MEDIA_ANY,
    MEDIA_PHOTOS,
    MEDIA_VIDEOS,
    MEDIA_FILES,
    MEDIA_LINKS,
    MEDIA_VOICE,
    MEDIA_MUSIC,
    MEDIA_GIFS,
    MEDIA_PINNED,
)

MEDIA_LABEL = {
    MEDIA_ANY: "Everything",
    MEDIA_PHOTOS: "Photos only",
    MEDIA_VIDEOS: "Videos only",
    MEDIA_FILES: "Files only (this is where an .apk would be)",
    MEDIA_LINKS: "Messages carrying a link",
    MEDIA_VOICE: "Voice notes",
    MEDIA_MUSIC: "Audio",
    MEDIA_GIFS: "GIFs",
    MEDIA_PINNED: "Pinned messages",
}

#: The longest a server-side search string may be. Telegram accepts more; this is about the
#: queue row and the audit entry staying readable.
SEARCH_MAX = 120

#: The largest message id Telegram can be asked about. Message ids are **int32** in MTProto,
#: so a larger number does not mean "no upper bound" — it fails when the request is packed,
#: which happens inside the worker, long after the page accepted it. Seen live: a stepper
#: nudged to 999999999999999.
MAX_MESSAGE_ID = 2_147_483_647


# ------------------------------------------------------------------------- text versus media
#: Whether to keep the plain posts, the posts with something attached, or both.
#:
#: **This one is ours, not Telegram's.** Every `InputMessagesFilter` is a *positive* media type
#: — photos, documents, voice — and there is no "has no media" among them. So "text only" is
#: applied while reading, which has a consequence worth stating on the page rather than
#: discovering from a bill: it costs exactly as much as reading everything, because Telegram
#: sends everything either way. `MEDIA_PHOTOS` is genuinely cheaper; `CONTENT_TEXT` is not.
#:
#: **`CONTENT_TEXT` keeps a captioned image and reads its caption.** It selects on *having
#: text*, not on having no attachment. That is the reading an analyst means: the caption on a
#: promotional image is often the only place a UPI id or a domain appears, and a filter that
#: threw the message away to avoid the picture would discard the evidence to avoid the cost.
#: Skipping the *download* is what avoids the cost, and that is `download_media` — a separate
#: control, and the two are meant to be used together.
#:
#: **A text-only read still drops album siblings**, and that is correct: a caption attaches to
#: one message of an album and the rest arrive with genuinely empty text, so they are
#: attachments with nothing to read.
CONTENT_ANY = ""
CONTENT_TEXT = "text"
CONTENT_MEDIA = "media"

CONTENT_KINDS = (CONTENT_ANY, CONTENT_TEXT, CONTENT_MEDIA)

CONTENT_LABEL = {
    CONTENT_ANY: "Every message",
    CONTENT_TEXT: "Only messages that have text (captions count)",
    CONTENT_MEDIA: "Only messages with an attachment",
}

#: What `limit` means when it is None: read the channel from end to end.
#:
#: Kept apart from a typed number on purpose. `clamp_refetch_depth` exists because 90,000 in a
#: number box is a typo, and clamping it is right. "Read everything" is not a number at all —
#: it is a deliberate, separately expressed choice, so it does not have to be defended against
#: a slipped keystroke and does not have to be capped to protect against one.
EVERYTHING = None


@dataclass(frozen=True)
class FetchWindow:
    """One fetch, fully specified.

    Three of the fields narrow in three different ways, and confusing them is how somebody
    ends up paying for a filter that saves nothing:

    - **`media`** is Telegram's own filter. The server sends only that type, so it is the one
      that genuinely costs less.
    - **`content`** is ours, applied while reading. Telegram has no "no attachment" filter, so
      text-only costs exactly what reading everything costs.
    - **`download_media`** is the speed lever. It changes nothing about *which* messages are
      read and everything about how long they take, because a transfer per attachment is what
      makes a media-heavy channel take hours instead of minutes.

    `limit` is `None` for "the whole history" and a bounded integer otherwise. The rest default
    to "no opinion", so an ordinary re-fetch produces exactly the `{"limit": N}` params the
    queue has always carried — which keeps every existing task, test and script reading the
    same.
    """

    limit: int
    oldest_first: bool = False
    before_date: datetime = None
    stop_date: datetime = None
    after_id: int = None
    before_id: int = None
    search: str = ""
    media: str = MEDIA_ANY
    content: str = CONTENT_ANY
    download_media: bool = True

    # ----------------------------------------------------------------- what it may claim
    @property
    def is_everything(self):
        """Whether this reads the channel from end to end."""
        return self.limit is EVERYTHING

    @property
    def is_narrowed(self):
        """Whether this fetch returns a subset chosen by *kind* rather than a history window.

        A count, a date and an id range all read *the history*, just less of it. A search
        string, a media filter or a text/attachment split reads something else: the posts
        matching a term, or the posts carrying a file. The distinction is the one that decides
        whether the result may be scored.

        **`download_media` is deliberately not part of this.** Skipping the transfers changes
        which *bytes* are stored, not which messages are read — the texts, the extracted
        indicators, the edges and the media *count* are all identical either way, and those are
        the classifier's whole input. Treating it as narrowing would suppress scoring on a read
        that is in no way biased, which is the mirror of the error this property exists to
        prevent.
        """
        return (bool(self.search) or self.media != MEDIA_ANY
                or self.content != CONTENT_ANY)

    @property
    def is_representative(self):
        """Whether the messages this window returns may be used to re-score the channel.

        See the module docstring. False for a narrowed window, and the worker must honour it:
        the alternative is a channel whose risk score falls because somebody looked at its
        files.
        """
        return not self.is_narrowed

    @property
    def uses_search_api(self):
        """Whether this goes through `messages.search` rather than `messages.getHistory`.

        Worth surfacing rather than hiding. It is a different RPC with its own rate profile,
        and an account that is comfortably inside its budget for history reads is not
        automatically inside it for searches.

        `content` is absent: it is applied here, not by Telegram, so it changes no call.
        """
        return bool(self.search) or self.media != MEDIA_ANY

    # -------------------------------------------------------------------- reading a message
    def accepts(self, *, has_text, has_media):
        """Whether a message this window returned should be kept.

        The caller-side half of the filtering, and the only part of it Telegram cannot do.
        Takes two booleans rather than a message so it can be tested by enumeration.

        `CONTENT_TEXT` selects on **having text**, not on having no attachment, so a captioned
        image is kept and its caption is read. That is the reading an analyst means: on these
        channels the caption of a promotional image is routinely the only place a UPI id or a
        domain appears, and dropping the message to avoid the picture would discard the
        evidence in order to avoid the cost. Avoiding the cost is `download_media`, and the two
        are meant to be used together.

        It still drops a message with no text at all — an album sibling, or a bare photo. Those
        are attachments with nothing to read, which is exactly what was excluded.
        """
        if self.content == CONTENT_TEXT:
            return has_text
        if self.content == CONTENT_MEDIA:
            return has_media
        return True

    # -------------------------------------------------------------------------- rendering
    def describe(self):
        """One line an analyst can check before spending an account's budget on it.

        Written out in full rather than as a parameter dump, because this string is what the
        audit entry carries and what the confirmation shows, and "3000 messages" and "3000
        messages containing 'upi', files only, older than 1 May" are different requests.
        """
        parts = ["every message" if self.is_everything else f"{self.limit:,} messages",
                 "oldest first" if self.oldest_first else "newest first"]
        if self.content == CONTENT_TEXT:
            parts.append("only messages with text")
        elif self.content == CONTENT_MEDIA:
            parts.append("only messages with an attachment")
        if self.search:
            parts.append(f"containing “{self.search}”")
        if self.media != MEDIA_ANY:
            parts.append(MEDIA_LABEL.get(self.media, self.media).lower())
        if self.before_date is not None:
            parts.append(f"posted before {self.before_date.date().isoformat()}")
        if self.stop_date is not None:
            parts.append(f"stopping at {self.stop_date.date().isoformat()}")
        if self.after_id is not None:
            parts.append(f"after message {self.after_id}")
        if self.before_id is not None:
            parts.append(f"before message {self.before_id}")
        if not self.download_media:
            parts.append("attachments not downloaded")
        return ", ".join(parts)

    # ------------------------------------------------------------------------ persistence
    def as_params(self):
        """The window as the JSON `crawl_tasks.params` stores.

        **Defaults are omitted, not written.** A plain depth request therefore serialises to
        `{"limit": N}` — byte for byte what `request_refetch` has always written — so nothing
        that reads those rows has to learn a new shape, and a task queued before this existed
        reads back as an ordinary window rather than as a broken one.

        "Everything" is its own key rather than `{"limit": null}`. The reader is
        `params.get("limit") or default`, in which a null and a missing key are the same
        thing — so a whole-history request stored that way would come back as the config
        default, silently, and read 300 messages while the page said it was reading them all.
        """
        if self.is_everything:
            params = {"all": True}
        else:
            params = {"limit": int(self.limit)}
        if self.oldest_first:
            params["oldest_first"] = True
        if self.before_date is not None:
            params["before_date"] = self.before_date.isoformat()
        if self.stop_date is not None:
            params["stop_date"] = self.stop_date.isoformat()
        if self.after_id is not None:
            params["after_id"] = int(self.after_id)
        if self.before_id is not None:
            params["before_id"] = int(self.before_id)
        if self.search:
            params["search"] = self.search
        if self.media != MEDIA_ANY:
            params["media"] = self.media
        if self.content != CONTENT_ANY:
            params["content"] = self.content
        if not self.download_media:
            params["download_media"] = False
        return params


def may_rescore(window, *, messages_read, messages_stored):
    """Whether a *completed* fetch may rewrite the channel's verdict.

    `is_representative` asks whether the window was biased by *kind*. This asks the question
    that only has an answer once the fetch is over: did it come back with anything?

    **An empty read must not overwrite a verdict drawn from messages already stored.**
    `analyze_channel` summarises whatever it is handed, and handed nothing it returns
    "Unclassified (0 Messages)" at 0/100 — so a pass that read zero messages replaces a real
    assessment with a statement that the channel is empty, while thousands of its messages sit
    in the database. Seen live on `@sigmastp` (2,735 stored) and `@gacademytrading` (500): an
    id window of `after_id=1, before_id=2` holds nothing by construction, returned nothing, and
    stamped both channels 0/100.

    That is the same failure as the narrowed-fetch rule above, taken to its limit — a biased
    sample must not rewrite the summary, and an empty sample is the most biased there is. It
    was not covered because `is_representative` looks at the *request*, and a request for the
    newest 300 messages is perfectly representative right up until it comes back empty.

    A genuinely empty channel still gets scored on a first read: with nothing stored there is
    no verdict to protect, and "Unclassified (0 Messages)" is then the honest answer rather
    than an erasure. That is why `messages_stored` is a parameter and not an assumption.
    """
    if not window.is_representative:
        return False
    return not (messages_read == 0 and messages_stored > 0)


def from_params(params, *, default_limit=None):
    """The window a task carries, tolerating anything stored beside it.

    Never raises. The worker calls this on a row it did not write, and a task that cannot be
    parsed must run as an ordinary fetch rather than fail — the old behaviour for every row
    queued before this module existed. Unusable values fall back to the default one at a time,
    so one bad date does not discard a good limit.
    """
    params = params if isinstance(params, dict) else {}
    if params.get("all"):
        limit = EVERYTHING
    else:
        try:
            limit = clamp_refetch_depth(
                params.get("limit") or default_limit or MAX_REFETCH_MESSAGES)
        except (TypeError, ValueError):
            limit = clamp_refetch_depth(default_limit or MAX_REFETCH_MESSAGES)

    return FetchWindow(
        limit=limit,
        oldest_first=bool(params.get("oldest_first")),
        before_date=_read_date(params.get("before_date")),
        stop_date=_read_date(params.get("stop_date")),
        after_id=_read_id(params.get("after_id")),
        before_id=_read_id(params.get("before_id")),
        search=_read_search(params.get("search")),
        media=params.get("media") if params.get("media") in MEDIA_KINDS else MEDIA_ANY,
        content=params.get("content") if params.get("content") in CONTENT_KINDS else CONTENT_ANY,
        # Absent means download, which is what every task queued before this existed meant.
        download_media=params.get("download_media", True) is not False,
    )


def build(limit, *, oldest_first=False, before_date=None, stop_date=None,
          after_id=None, before_id=None, search="", media=MEDIA_ANY,
          content=CONTENT_ANY, download_media=True, everything=False):
    """A validated `FetchWindow`, or `InvalidWindow` saying which field is wrong.

    Unlike `from_params` this refuses rather than coerces, because it is fed by a person who
    can be told. The one exception is `limit`, which is *clamped* and reported by the caller —
    the intent behind 90,000 is clear, and 3,000 with a note is more useful than a form that
    will not submit.

    `everything=True` reads the channel end to end and ignores `limit`. It is a separate
    argument rather than `limit=None` so that "read it all" can never be produced by a number
    going missing: an empty box, a failed int(), a dropped key all yield None, and only one of
    those meant to spend an account on a hundred thousand messages.
    """
    window = FetchWindow(
        limit=EVERYTHING if everything else clamp_refetch_depth(limit),
        oldest_first=bool(oldest_first),
        before_date=_coerce_date(before_date, "The 'posted before' date"),
        stop_date=_coerce_date(stop_date, "The 'stop at' date"),
        after_id=_coerce_id(after_id, "The 'after message' id"),
        before_id=_coerce_id(before_id, "The 'before message' id"),
        search=_coerce_search(search),
        media=_coerce_media(media),
        content=_coerce_content(content),
        download_media=bool(download_media),
    )
    _check_consistency(window)
    return window


def clamp_note(requested, window):
    """A sentence saying the depth was reduced, or "" when it was honoured as typed.

    Separate from `build` so the caller can show it beside the control instead of raising: a
    clamp is a correction, not a refusal, and silently substituting 3,000 for the 9,000 an
    analyst typed is how somebody reports "we pulled 9,000 messages" from a fetch that pulled
    3,000.
    """
    if window.is_everything:
        return ""       # nothing was clamped; the whole history was asked for and will be read
    try:
        asked = int(requested)
    except (TypeError, ValueError):
        return ""
    if asked == window.limit:
        return ""
    # The advice used to be "run again with 'before message' set to the oldest id this pass
    # returns", which stopped being actionable when the id controls were removed — they asked
    # an analyst for Telegram's internal numbering, which nobody can know. Reading the whole
    # history is the honest answer to "more than the cap" anyway: it is the one control with no
    # ceiling, and it does in one pass what paging by id did in several.
    return (f"Depth {asked:,} is outside {MIN_REFETCH_MESSAGES}–{MAX_REFETCH_MESSAGES:,}, "
            f"so {window.limit:,} messages will be read. To go deeper than "
            f"{MAX_REFETCH_MESSAGES:,}, tick “Read the entire channel history”, or narrow the "
            f"pass with a date so the cap falls where you want it.")


# ------------------------------------------------------------------------------ internals
def _check_consistency(window):
    """Cross-field rules. Each one is a request Telegram would answer with nothing at all."""
    if (window.after_id is not None and window.before_id is not None
            and window.before_id - window.after_id <= 1):
        # **Both bounds are exclusive.** They reach Telethon as `min_id` / `max_id`, which mean
        # "strictly higher" and "strictly lower", so the window holds the ids *between* them and
        # `before_id - after_id - 1` is how many that is. Adjacent ids therefore hold nothing,
        # and the old test (`after_id >= before_id`) let that through: `after_id=1,
        # before_id=2` reads as a sensible little range and is empty by construction.
        #
        # It is not hypothetical. Eight fetches were queued that way against two channels, each
        # returned zero messages, and because an id range is not a *narrowing* filter the
        # classifier then ran on nothing and stamped both 0/100 — see `may_rescore`, which
        # stops the second half of that. This stops the first half: the request never leaves.
        raise InvalidWindow(
            f"'after message' ({window.after_id}) and 'before message' ({window.before_id}) "
            f"leave no room for a message between them — both bounds are exclusive, so this "
            f"window is empty. Widen it: 'before message' must be at least "
            f"{window.after_id + 2} to admit message {window.after_id + 1}.")

    if window.before_date is not None and window.stop_date is not None:
        # Newest-first walks backwards in time, so the Telegram-side bound is the *later* of
        # the two. Reversed, the read starts already past its stopping point and returns
        # nothing -- which looks exactly like a channel with no messages in that period.
        if window.oldest_first and window.stop_date <= window.before_date:
            raise InvalidWindow(
                "Reading oldest first, 'stop at' must be later than 'posted after'.")
        if not window.oldest_first and window.stop_date >= window.before_date:
            raise InvalidWindow(
                "Reading newest first, 'stop at' must be earlier than 'posted before'.")

    # `CONTENT_TEXT` used to mean "posts with no attachment", and two combinations were
    # refused because of it: with a media type (everything returned would be discarded) and
    # with `download_media=False` (nothing to download anyway). Both refusals went when the
    # meaning changed to "messages that have text". Under the current meaning the first is
    # "captioned photos" and the second is the pairing the control exists for, so refusing
    # either would block the two most useful requests on the page.

    if window.before_id is not None and window.before_id <= 1:
        # Telegram numbers messages from 1, so "before message 1" is a window with nothing in
        # it. It returns zero messages successfully, which is indistinguishable from a channel
        # that has none -- and the control defaults from the oldest id already stored, so a
        # channel nobody has read yet is exactly where this gets typed by accident.
        raise InvalidWindow(
            "'Only before message id' must be above 1 — message ids start at 1, so this window "
            "holds no messages and would come back empty as though the channel were.")

    if window.search and window.media == MEDIA_PINNED:
        # Telegram's pinned filter is not a media type, it is a flag, and it does not combine
        # with a search term -- the call returns the pinned set and ignores the text.
        raise InvalidWindow(
            "A text search cannot be combined with 'pinned messages'. Run them separately.")


def _read_date(value):
    """A stored date, or None. Never raises — see `from_params`."""
    try:
        return _coerce_date(value, "date")
    except InvalidWindow:
        return None


def _read_id(value):
    try:
        return _coerce_id(value, "id")
    except InvalidWindow:
        return None


def _read_search(value):
    try:
        return _coerce_search(value)
    except InvalidWindow:
        return ""


def _coerce_date(value, label):
    """Anything date-like as a UTC-aware datetime, or None.

    **UTC, always.** Telegram timestamps every message in UTC, and a naive datetime here would
    be interpreted against the crawler box's local zone — which is IST, so every boundary would
    sit five and a half hours off and a "since yesterday" fetch would quietly miss a morning.
    A bare date becomes midnight UTC.
    """
    if value in (None, ""):
        return None
    if isinstance(value, str):
        text = value.strip().replace("Z", "+00:00")
        try:
            value = datetime.fromisoformat(text)
        except ValueError:
            raise InvalidWindow(f"{label} is not a date: {value!r}.") from None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(
            tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    raise InvalidWindow(f"{label} is not a date: {value!r}.")


def _coerce_id(value, label):
    """A positive message id, or None. Telegram numbers messages from 1 upward.

    Bounded above at `MAX_MESSAGE_ID` because MTProto message ids are int32: a bigger number
    is not "no upper bound", it is a request that fails when it is packed — inside the worker,
    long after this page accepted it and told the analyst the job was queued.
    """
    if value in (None, "", 0):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise InvalidWindow(f"{label} must be a whole number, got {value!r}.") from None
    if number < 1:
        raise InvalidWindow(f"{label} must be 1 or more, got {number}.")
    if number > MAX_MESSAGE_ID:
        raise InvalidWindow(
            f"{label} is {number:,}, above the largest message id Telegram has "
            f"({MAX_MESSAGE_ID:,}). Leave it at 0 for no bound.")
    return number


def _coerce_search(value):
    """A trimmed search term, or "".

    Length-checked rather than truncated: a search silently cut short returns a different set
    of messages from the one asked for, and the analyst would have no way to notice.
    """
    text = " ".join((value or "").split())
    if len(text) > SEARCH_MAX:
        raise InvalidWindow(
            f"The search term is {len(text)} characters; the limit is {SEARCH_MAX}.")
    return text


def _coerce_media(value):
    kind = (value or MEDIA_ANY).strip()
    if kind not in MEDIA_KINDS:
        raise InvalidWindow(
            f"{value!r} is not a media filter. Choose one of: {', '.join(k or 'any' for k in MEDIA_KINDS)}.")
    return kind


def _coerce_content(value):
    kind = (value or CONTENT_ANY).strip()
    if kind not in CONTENT_KINDS:
        raise InvalidWindow(
            f"{value!r} is not a content filter. Choose one of: "
            f"{', '.join(k or 'any' for k in CONTENT_KINDS)}.")
    return kind


__all__ = [
    "CONTENT_ANY",
    "CONTENT_KINDS",
    "CONTENT_LABEL",
    "CONTENT_MEDIA",
    "CONTENT_TEXT",
    "EVERYTHING",
    "FetchWindow",
    "InvalidWindow",
    "MEDIA_ANY",
    "MEDIA_FILES",
    "MEDIA_GIFS",
    "MEDIA_KINDS",
    "MEDIA_LABEL",
    "MEDIA_LINKS",
    "MEDIA_MUSIC",
    "MEDIA_PHOTOS",
    "MEDIA_PINNED",
    "MEDIA_VIDEOS",
    "MEDIA_VOICE",
    "SEARCH_MAX",
    "build",
    "clamp_note",
    "from_params",
]
