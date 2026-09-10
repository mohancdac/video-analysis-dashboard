"""The id of the request being served, readable from anywhere below the handler.

One `X-Request-Id` per call, minted by the API's middleware, so a line in the nginx log, a
traceback in the journal and a row in the audit log can be tied together. Reconstructing that
after the fact is the thing no amount of log volume makes possible.

**A ContextVar, not a global.** One process serves every analyst at once, and a module global
would hand one request's id to another's audit row -- the same failure `context.py` exists to
prevent in a long-running server process.

It lives in `adapters` rather than in `presentation` because the audit log reads it and an
adapter may not import a layer outside itself. The middleware that sets it is presentation,
which may.
"""

from contextvars import ContextVar

_current = ContextVar("request_id", default=None)


def set_request_id(value):
    """Name the request being served. Returns the token `reset` needs."""
    return _current.set(value)


def request_id():
    """The current request's id, or None outside one -- a worker, a script, a test."""
    return _current.get()


def reset(token):
    """Put back what was there. Without this a task that outlives the request inherits its id."""
    _current.reset(token)
