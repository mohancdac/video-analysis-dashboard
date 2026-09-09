"""The machine's own logs, for somebody diagnosing a failure.

**Admin only, and checked here.** Not because the logs are secret, but because they carry
addresses, analyst usernames and channel identifiers together -- a different audience from an
analyst working a case file, who is granted none of it.

Reads only. Nothing in this module writes, starts, stops or retries anything, so the worst a
caller can do with it is look.
"""

from crawler.domain.policy.permissions import Action, require


class UnknownStream(Exception):
    """No such log. Raised rather than read, so a name can never become a path."""


def streams(actor, *, logs):
    """Which logs may be read, what each answers, and where it comes from."""
    require(actor, Action.VIEW_DIAGNOSTICS)
    return logs.streams()


def tail(actor, *, stream, offset=None, logs):
    """New output for one stream since `offset`.

    The stream is checked against the reader's own table before anything is opened: the API
    takes a **name from a fixed vocabulary**, never a file to read, which is what stops a
    caller addressing something outside it.
    """
    require(actor, Action.VIEW_DIAGNOSTICS)
    if stream not in {s["stream"] for s in logs.streams()}:
        raise UnknownStream(f"no such log stream: {stream!r}")
    return logs.tail(stream, offset)
