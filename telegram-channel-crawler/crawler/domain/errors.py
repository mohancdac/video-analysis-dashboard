"""How a crawl attempt can fail, in terms the scheduler understands.

The distinction that matters is **retry or give up**, and it is not obvious from the
Telegram error alone:

- A flood wait is retryable, and carries the delay Telegram itself dictated. Ignoring that
  number and retrying sooner is how an account goes from limited to banned.
- A dead username, an expired invite, or a handle that turns out to be a bot is permanent.
  Retrying it forever is where most wasted API budget went before these were separated —
  and the worker records permanent failures on the identifier so a later pass does not
  rediscover and re-resolve them.

Kept in the domain so use cases can raise and catch them without importing the worker,
and so the Telethon adapter has domain vocabulary to translate MTProto exceptions into. The
adapter is the only place that should know what `FloodWaitError` is.
"""


class CrawlError(Exception):
    """Base class, so a caller can catch both kinds when the distinction does not matter."""


class RetryableCrawlError(CrawlError):
    """The attempt failed for a reason that may not recur. Try again after `delay_seconds`.

    `delay_seconds` is required rather than defaulted here: the caller applies
    `config.RETRY_DELAY_SECONDS` when Telegram gave no figure, and a domain module has no
    business reading config. A flood wait must pass through the delay Telegram supplied.
    """

    def __init__(self, message, delay_seconds=None):
        super().__init__(message)
        self.delay_seconds = delay_seconds


class PermanentCrawlError(CrawlError):
    """The attempt will never succeed. Do not retry, and remember the target as settled."""


class ChannelPrivate(PermanentCrawlError):
    """The channel cannot be read without joining it first.

    Its own type because the response is specific: queue a JOIN_CHANNEL task when a public
    username is known, rather than retrying a read that can only keep failing.
    """


class ChannelGone(PermanentCrawlError):
    """Telegram says there is nothing there — not that anything was violated.

    Its own type because "gone" and "banned" are different claims and only one is evidence of
    a takedown. A report calling a freed username a takedown would assert something nobody
    established, so the two must not collapse into one error on the way out of the adapter.

    `error_name` is the provider's own class name, which is what the status log line reports.
    """

    def __init__(self, reason, *, error_name=""):
        super().__init__(reason)
        self.error_name = error_name


class AlreadyJoined(CrawlError):
    """This account is a participant already, so the join was a no-op rather than a failure.

    Neither retryable nor permanent: the desired state is the current state. Its own type so
    the caller can queue the read it was going to queue anyway, instead of treating a
    successful outcome as a refusal and blocking the task.
    """


class FloodWait(RetryableCrawlError):
    """Telegram is rate-limiting this account. `delay_seconds` is Telegram's own figure."""

    def __init__(self, seconds, message=None):
        super().__init__(message or f"Telegram flood wait: {seconds}s", delay_seconds=seconds)
        self.seconds = seconds


def error_reason(exc):
    """One line saying why a task did not finish, for `crawl_tasks.last_error`.

    The exception class is always included. Several of the ones that matter here carry an
    empty message — a bare `ChannelInvalidError()` stringifies to nothing much, and storing
    that would put a blank in the column whose entire purpose is not to be blank. The class
    name alone ("ChannelPrivateError") is already a usable answer.

    Never a traceback, and collapsed to a single line: this is a queue row somebody reads in a
    table, and an embedded newline turns one row into something that renders as several.
    `journalctl` still has the stack for the cases where the class and the message are not
    enough.
    """
    message = " ".join(str(exc).split())
    name = type(exc).__name__
    return f"{name}: {message}" if message and message != name else name
