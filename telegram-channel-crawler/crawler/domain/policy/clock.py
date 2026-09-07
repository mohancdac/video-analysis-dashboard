"""What a naive timestamp from this system means, stated once.

Two conventions meet in the same database row and they are not the same:

- **Timestamp columns hold server-local time.** `started_at`, `progress_at`, `created_at`,
  `finished_at`, `status_checked_at` and the rest are `timestamp without time zone` written by
  Postgres `NOW()`. `NOW()` renders in the server's `TimeZone`, which on this box is
  `Asia/Kolkata`, so the value stored is IST. psycopg2 hands it back naive, with nothing to say
  which zone it belonged to.
- **JSON blobs hold UTC.** The `progress` payload's `at` is written by Python as
  `datetime.now(timezone.utc).isoformat()`, so it arrives as an aware UTC string.

Reading the first as UTC is off by the box's offset, and 5h30m is large enough to matter in
both directions. It made the queue panel report a task that had been running two and a half
hours as "running for 0 s" — the naive value, read as UTC, sat three hours in the *future*, and
the `max(0, …)` that exists to stop negative ages turned the whole thing into zero. Silent, and
exactly the wrong shape: the longer a job had run, the more confidently the page said it had
just started.

`bans`, `progress` and the Fetch page each grew their own answer to this. This is the one
answer, and `astimezone` is what encodes it: called on a naive datetime it interprets it as
local time, which is precisely what `NOW()` wrote; called on an aware one it converts properly,
which leaves the JSON blobs alone.

Stdlib only, no arguments beyond the value, and no `now()` of its own — a caller that needs the
current time passes it in, as everywhere else in `policy/`.
"""

from datetime import timezone


def as_utc(value):
    """A datetime as aware UTC, or None.

    A naive value is read as **server-local**, because that is what wrote it. An aware value is
    converted. Anything else returns None rather than raising: these come off database rows and
    JSON blobs that this code did not write, and a malformed timestamp must not take a page down.
    """
    if value is None:
        return None
    try:
        return value.astimezone(timezone.utc)
    except (AttributeError, ValueError, OSError):
        return None


def age_seconds(when, now):
    """Seconds between `when` and `now`, never negative, or None if either is missing.

    The clamp stays — a clock that has stepped backwards should read as "just now" rather than
    as a negative duration — but it now clamps a real disagreement rather than a unit error.
    """
    when, now = as_utc(when), as_utc(now)
    if when is None or now is None:
        return None
    return max(0.0, (now - when).total_seconds())


__all__ = ["age_seconds", "as_utc"]
