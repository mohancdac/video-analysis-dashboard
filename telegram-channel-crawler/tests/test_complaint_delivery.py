"""Pushing a finished result to the complaint-tracking tool: what is said, and what is retried.

No database and no network. The rules live in `domain/policy/complaints` and
`application/complaint_delivery`; the store and the sender are doubles that record what they
were asked to do, which is what lets a refusal be proved to have reached neither.
"""

import pytest

from crawler.adapters.notify.complaint_callback import ComplaintCallback, ReportFile
from crawler.application import complaint_delivery_use_case as delivery
from crawler.domain.entities.service import ServiceClient
from crawler.domain.policy import complaints as policy
from crawler.domain.policy.permissions import NotAuthorized

SERVICE = ServiceClient(service_id=0, name="complaint-dispatch")
#: Nobody. The guard has to fire before the POST leaves the building.
NOBODY = None

READY = {"raw_text": "@ready_book", "kind": "PUBLIC_USERNAME", "identifier": "ready_book",
         "channel_id": 13, "title": "Ready", "last_crawled": "2026-09-01",
         "rejected_reason": None, "settled": None, "task_status": None}
CRAWLING = {**READY, "raw_text": "@slow_book", "last_crawled": None}
BOT = {"raw_text": "@somebot", "kind": "PUBLIC_USERNAME", "identifier": "somebot",
       "channel_id": None, "title": None, "last_crawled": None, "rejected_reason": None,
       "settled": "bot", "task_status": None}


class Complaints:
    def __init__(self, rows):
        self.rows = list(rows)

    def targets(self, number):
        return [dict(r) for r in self.rows]


class Deliveries:
    """The outbox, recording what was written rather than writing it."""

    def __init__(self, owed):
        self._owed = list(owed)
        self.writes = []

    def outstanding(self, *, limit=200):
        return [dict(o) for o in self._owed[:limit]]

    def delivered(self, number, raw, **kw):
        self.writes.append(("delivered", number, raw, kw))

    def failed(self, number, raw, **kw):
        self.writes.append(("failed", number, raw, kw))


class Sender:
    def __init__(self, answer=(True, 200, None)):
        self.answer = answer
        self.calls = []

    def send(self, **kw):
        self.calls.append(kw)
        return self.answer


def _owed(raw, attempts=0, job_id=None):
    return {"complaint_number": 4417, "raw_text": raw, "job_id": job_id, "attempts": attempts}


def _report(number, channel_id):
    return ReportFile(content=b"<html>report</html>",
                      filename=f"complaint-{number}-channel-{channel_id}.html",
                      mime="text/html")


def _run(complaints, deliveries, sender, actor=SERVICE, build=_report):
    return delivery.deliver_pending(actor, "default", complaints=complaints,
                                    deliveries=deliveries, sender=sender, build_report=build)


# --------------------------------------------------------------------------------- the guard
def test_an_unauthorised_caller_sends_nothing_and_writes_nothing():
    """A check that fires after the POST is decoration -- and this POST leaves the building."""
    complaints, deliveries, sender = Complaints([READY]), Deliveries([_owed("@ready_book")]), Sender()
    with pytest.raises(NotAuthorized):
        _run(complaints, deliveries, sender, actor=NOBODY)
    assert sender.calls == [] and deliveries.writes == []


# ------------------------------------------------------------------------------- what is said
def test_a_ready_target_is_sent_as_completed_with_the_report_attached():
    complaints, deliveries, sender = Complaints([READY]), Deliveries([_owed("@ready_book")]), Sender()
    summary = _run(complaints, deliveries, sender)
    call = sender.calls[0]
    assert call["status"] == policy.COMPLETED
    assert call["report"].content == b"<html>report</html>"
    assert call["error"] is None
    assert summary == {"sent": 1, "failed": 0, "skipped": 0}
    assert deliveries.writes[0][0] == "delivered"


def test_the_channel_is_sent_exactly_as_it_was_filed():
    """They match a result on the complaint number and the channel we were given, normalised at
    their end. Re-spelling it here would be a second normalisation, ours, that theirs never
    agreed to."""
    filed = {**READY, "raw_text": "https://t.me/Ready_Book"}
    complaints = Complaints([filed])
    sender = Sender()
    _run(complaints, Deliveries([_owed("https://t.me/Ready_Book")]), sender)
    assert sender.calls[0]["channel"] == "https://t.me/Ready_Book"


def test_a_target_still_being_worked_is_not_mentioned_at_all():
    """Their job stays open. Saying `failed` for a channel a worker is reading would close a
    complaint on work still in progress."""
    complaints, deliveries, sender = Complaints([CRAWLING]), Deliveries([_owed("@slow_book")]), Sender()
    summary = _run(complaints, deliveries, sender)
    assert sender.calls == [] and deliveries.writes == []
    assert summary["skipped"] == 1


def test_a_terminal_failure_is_reported_and_carries_a_reason_but_no_report():
    """A complaint that resolved to a bot is finished with. Leaving their job open for ever is
    worse than telling them it failed -- but there is nothing honest to attach."""
    complaints, deliveries, sender = Complaints([BOT]), Deliveries([_owed("@somebot")]), Sender()
    _run(complaints, deliveries, sender)
    call = sender.calls[0]
    assert call["status"] == policy.FAILED_OUT
    assert call["report"] is None
    assert "bot" in call["error"]


def test_a_target_set_aside_for_review_says_a_person_has_to_look():
    """A filing dropped by our own name gate is a request quietly ignored. It must not close
    their job looking like a settled fact about the world."""
    skipped = {**BOT, "raw_text": "@private_book", "settled": "invite_skipped"}
    sender = Sender()
    _run(Complaints([skipped]), Deliveries([_owed("@private_book")]), sender)
    assert "person" in sender.calls[0]["error"]


def test_a_rendered_report_is_never_built_for_a_target_we_are_only_reporting_failed():
    """A case file is a dozen queries and a contact sheet. A target we are telling them failed
    must not pay for one."""
    def never(*a, **k):
        raise AssertionError("a case file was assembled for a failed target")

    _run(Complaints([BOT]), Deliveries([_owed("@somebot")]), Sender(), build=never)


def test_their_job_id_rides_along_when_the_filing_carried_one():
    sender = Sender()
    _run(Complaints([READY]), Deliveries([_owed("@ready_book", job_id="tg-8f73c2a1")]), sender)
    assert sender.calls[0]["job_id"] == "tg-8f73c2a1"


def test_a_target_that_vanished_between_the_two_reads_is_skipped_not_sent():
    complaints, deliveries, sender = Complaints([]), Deliveries([_owed("@gone")]), Sender()
    assert _run(complaints, deliveries, sender)["skipped"] == 1
    assert sender.calls == []


# ------------------------------------------------------------------------------ what is retried
def test_a_5xx_is_retried_and_the_wait_widens():
    """Their service having a bad minute and their service being down for an afternoon are the
    same event at two scales."""
    deliveries = Deliveries([_owed("@ready_book", attempts=2)])
    _run(Complaints([READY]), deliveries, Sender((False, 503, "upstream")))
    kind, _n, _raw, kw = deliveries.writes[0]
    assert kind == "failed"
    # Three attempts made, so the third wait. Their words are kept: "upstream" is the only
    # thing anybody will have to go on when they ask why this never arrived.
    assert kw["delay_minutes"] == policy.DELIVERY_BACKOFF_MINUTES[2]
    assert kw["http_status"] == 503 and kw["error"] == "upstream"


def test_a_422_is_a_dead_letter_immediately():
    """Their validator will refuse the same body identically for ever. Five more attempts only
    delay the moment somebody looks at it."""
    deliveries = Deliveries([_owed("@ready_book")])
    _run(Complaints([READY]), deliveries, Sender((False, 422, "field required")))
    assert deliveries.writes[0][3]["delay_minutes"] is None


def test_a_429_is_retried_even_though_it_is_a_4xx():
    deliveries = Deliveries([_owed("@ready_book")])
    _run(Complaints([READY]), deliveries, Sender((False, 429, "slow down")))
    assert deliveries.writes[0][3]["delay_minutes"] is not None


def test_the_last_attempt_dead_letters_rather_than_scheduling_one_more():
    deliveries = Deliveries([_owed("@ready_book", attempts=policy.MAX_DELIVERY_ATTEMPTS - 1)])
    _run(Complaints([READY]), deliveries, Sender((False, 500, "boom")))
    kw = deliveries.writes[0][3]
    assert kw["delay_minutes"] is None, "a sixth attempt was scheduled"
    assert kw["error"], "a dead letter with no reason is data loss with extra steps"


def test_the_state_we_sent_is_recorded_beside_their_binary_outcome():
    """`failed` alone loses whether it was unreachable, not_a_channel or rejected -- the first
    question anybody asks when a result is disputed."""
    deliveries = Deliveries([_owed("@somebot")])
    _run(Complaints([BOT]), deliveries, Sender())
    kw = deliveries.writes[0][3]
    assert kw["outcome"] == policy.FAILED_OUT
    assert kw["state_sent"] == policy.NOT_A_CHANNEL


# ---------------------------------------------------------------------------------- the sender
class _Response:
    def __init__(self, status, text=""):
        self.status_code = status
        self.text = text


class _Http:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def test_the_report_travels_as_a_file_part():
    """A file part carries its own filename and content type, so sending a PDF tomorrow is a
    different ReportFile and nothing else -- not a different body, not a change at their end."""
    http = _Http(_Response(200))
    ComplaintCallback("http://x/callback", session=http).send(
        complaint_number=4417, channel="@ready_book", status="completed",
        report=ReportFile(b"<html/>", "r.html", "text/html"))
    _url, kw = http.calls[0]
    assert kw["files"]["file"] == ("r.html", b"<html/>", "text/html")
    assert kw["data"]["complaint_number"] == "4417"
    assert kw["data"]["status"] == "completed"


def test_the_field_names_are_the_ones_their_service_accepts():
    """Settled against their running service, not read from a schema: their handler parses the
    request itself, so its OpenAPI entry declares no body at all. `complaint_number` alone is
    refused; `complaint_number` + `channel` passes validation and reaches the lookup."""
    http = _Http(_Response(200))
    ComplaintCallback("http://x/callback", session=http).send(
        complaint_number=4417, channel="@ready_book", status="failed", error="a bot")
    assert set(http.calls[0][1]["data"]) == {"complaint_number", "channel", "status", "error"}


def test_nothing_is_attached_when_there_is_no_report():
    """Their handler answers 422 for a completed callback with no file, which is correct. A
    failed one has nothing to attach and must not send an empty part."""
    http = _Http(_Response(200))
    ComplaintCallback("http://x/callback", session=http).send(
        complaint_number=4417, channel="@somebot", status="failed", error="a bot")
    assert http.calls[0][1]["files"] is None


def test_a_connection_error_is_an_outcome_and_not_an_exception():
    """One unreachable box must not abandon the rest of the run."""
    import requests
    ok, status, error = ComplaintCallback(
        "http://x/callback",
        session=_Http(requests.ConnectionError("refused"))).send(
            complaint_number=1, channel="@x", status="failed")
    assert ok is False and status is None and "refused" in error


def test_no_credential_is_sent_when_none_is_configured():
    """Their callback enforces nothing today. An Authorization header appears the day a token
    is set in .env, and not before."""
    http = _Http(_Response(200))
    ComplaintCallback("http://x/callback", session=http).send(
        complaint_number=1, channel="@x", status="failed")
    assert http.calls[0][1]["headers"] == {}

    http = _Http(_Response(200))
    ComplaintCallback("http://x/callback", token="s3cret", session=http).send(
        complaint_number=1, channel="@x", status="failed")
    assert http.calls[0][1]["headers"]["Authorization"] == "Bearer s3cret"


def test_their_error_text_is_kept_but_bounded():
    """A validation error names the field it refused, which is the whole value of keeping it.
    An HTML error page is not an error message and must not fill the column."""
    ok, status, error = ComplaintCallback(
        "http://x/callback", session=_Http(_Response(422, "x" * 5000))).send(
            complaint_number=1, channel="@x", status="failed")
    assert ok is False and status == 422 and len(error) == 500


# ================================================ what actually leaves for the sister project
def _dispatcher():
    """The dispatch script, loaded by path. `scripts/` is not a package."""
    import importlib.util
    import pathlib

    path = (pathlib.Path(__file__).resolve().parents[1] / "scripts"
            / "dispatch_complaint_results.py")
    spec = importlib.util.spec_from_file_location("dispatch_complaint_results", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_report_they_receive_is_a_word_document():
    """The format the sister project is sent, pinned where the choice is made.

    Their analysts open the attachment, annotate it and attach it to their own filing, which
    an HTML page does not support. Nothing else in the delivery path names a format — the file
    part carries whatever the renderer declares — so a revert to `"html"` would change what
    they receive with nothing failing.
    """
    from crawler.presentation.api.routes import reports

    renderer = reports.renderer_for(_dispatcher().FORMAT)
    assert renderer.EXTENSION == "docx"
    assert renderer.MIME == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def test_the_word_file_is_a_real_openxml_document():
    """Rendered, not asserted: a renderer that returned the HTML unchanged would still carry
    the right filename and MIME, and their handler would accept a file Word cannot open."""
    import io
    import zipfile

    from crawler.presentation.api.routes import reports

    body = reports.renderer_for(_dispatcher().FORMAT).render(
        "<html><body><h1>Channel report</h1><p>Risk 85</p></body></html>")
    assert isinstance(body, bytes) and body[:4] == b"PK\x03\x04"
    assert "word/document.xml" in zipfile.ZipFile(io.BytesIO(body)).namelist()


def test_the_document_is_rendered_from_the_reports_own_html():
    """The Word file and the console's PDF are the same document in different containers.

    A writer walking the case file on its own would be a second definition of the format, and
    the drift would be invisible — two reports on one channel that no longer match.
    """
    import ast
    import inspect

    from crawler.application import complaint_intake_use_case as intake

    source = inspect.getsource(intake.complaint_report)
    tree = ast.parse(source)
    calls = {n.func.attr for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "build_report_html" in calls, (
        "complaint_report must render from build_report_html, not build its own document")
    assert "render" in calls, "the renderer turns that HTML into the container"
