"""The machine's own logs, and the two things about them that are not "show a file".

**Who may read them**, which is admins and nobody else: these carry addresses, analyst
usernames and channel identifiers together, which is a different audience from an analyst
working a case file.

**What may be read**, which is a name from a fixed table and never a path. The check runs
before anything is opened, so a name outside the vocabulary cannot reach the filesystem or a
command line.
"""

import pytest

from crawler.adapters import diagnostics as reader
from crawler.adapters import request_context
from crawler.application import diagnostics_use_case as uc
from crawler.application.diagnostics_use_case import UnknownStream
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.entities.service import ServiceClient
from crawler.domain.policy.permissions import Action, NotAuthorized, can

ADMIN = Analyst(analyst_id=1, username="root", role=Role.ADMIN, display_name="root")
ANALYST = Analyst(analyst_id=2, username="ana", role=Role.ANALYST, display_name="ana")
SERVICE = ServiceClient(service_id=1, name="complaint-tracker")


class Logs:
    """A reader that records what it was asked for instead of opening anything."""

    def __init__(self):
        self.calls = []

    def streams(self):
        return [{"stream": "api", "label": "API traffic", "asks": "", "note": "",
                 "source": "/var/log/nginx/access.log"}]

    def tail(self, stream, offset=None):
        self.calls.append((stream, offset))
        return {"lines": [], "offset": 0, "rotated": False, "skipped": False, "missing": False}


# ------------------------------------------------------------------------------- the guard
@pytest.mark.parametrize("actor", [None, ANALYST, SERVICE])
def test_only_an_admin_reaches_a_log(actor):
    """An analyst is refused in the use case, not hidden in the navigation -- and the refusal
    lands before the reader is touched, because a check after the read is decoration."""
    logs = Logs()
    with pytest.raises(NotAuthorized):
        uc.tail(actor, stream="api", logs=logs)
    with pytest.raises(NotAuthorized):
        uc.streams(actor, logs=logs)
    assert logs.calls == []


def test_reading_the_logs_is_withheld_from_analysts_and_services():
    assert can(Role.ADMIN, Action.VIEW_DIAGNOSTICS)
    assert not can(Role.ANALYST, Action.VIEW_DIAGNOSTICS)
    assert not can(Role.SERVICE, Action.VIEW_DIAGNOSTICS)


# ------------------------------------------------------------------------- the vocabulary
def test_a_stream_outside_the_table_never_reaches_the_reader():
    """The name is checked against the table first, so nothing a caller sends becomes a path
    or a command-line argument."""
    logs = Logs()
    for attempt in ("../../etc/passwd", "/etc/shadow", "api; rm -rf /", "faults"):
        with pytest.raises(UnknownStream):
            uc.tail(ADMIN, stream=attempt, logs=logs)
    assert logs.calls == [], "a refused name still reached the reader"


def test_a_known_stream_is_passed_through_with_its_offset():
    logs = Logs()
    uc.tail(ADMIN, stream="api", offset="4096", logs=logs)
    assert logs.calls == [("api", "4096")]


def test_every_declared_stream_says_which_question_it_answers():
    """Four panes of scrolling text with no captions is decoration, not diagnosis."""
    for stream in reader.streams():
        assert stream["asks"], stream["stream"]
        assert stream["note"], stream["stream"]
        assert stream["source"], stream["stream"]


def test_no_stream_reads_a_path_a_caller_could_choose():
    """Every source is a constant in this module. A stream whose path came from the request
    would be the one hole this design exists to close."""
    for spec in reader.STREAMS.values():
        assert spec["kind"] in ("file", "journal")
        assert (spec.get("path") or spec.get("unit")), spec


# ------------------------------------------------------------------------- the request id
def test_a_request_id_is_absent_outside_a_request():
    """A worker and a script write audit rows too, and filing those under some previous HTTP
    call would be worse than leaving the field out."""
    assert request_context.request_id() is None


def test_a_request_id_is_put_back_after_it_is_used():
    token = request_context.set_request_id("abc123")
    assert request_context.request_id() == "abc123"
    request_context.reset(token)
    assert request_context.request_id() is None
