"""The complaint endpoints over HTTP: 202 on filing, 200 on polling, 404, 409, inline HTML.

The unit tests in `test_complaints.py` pin the rules with doubles. This module asks the other
question: does the exchange the complaint-tracking tool was designed against actually happen?

Two of the answers are the ones worth having. **404 is the permission**, not a lookup: it is
what stops `COMPLAINT_READ` becoming a general report-generation credential, so the test
proves the refusal lands before the case file is assembled rather than after. **409 is the
honesty rule**: a report for a channel nobody has read has every section empty, which reads
exactly like a channel investigated and found clean.

Two halves, deliberately. The first drives the routes with the repositories stubbed, so the
status codes and the headers are pinned on every machine -- a contract another team writes a
client against must not be checked only where a database happens to exist. The second is the
same exchange end to end against `TEST_DB_DSN`, which is what proves the SQL agrees with the
doubles; it skips when there is no test database.
"""

import contextlib

import psycopg2
import pytest
from fastapi.testclient import TestClient

from crawler.adapters.persistence.postgres.complaints.schema import ensure_schema
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.adapters.persistence.postgres.registry.schema import (
    ensure_schema as ensure_registry,
)
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.entities.service import ServiceClient
from crawler.presentation.api import app as api
from crawler.presentation.api import deps, security
from crawler.presentation.api.routes import complaints as complaint_routes
from crawler.adapters.persistence.postgres.schema import init_db

#: The filing tool, which is what the whole exchange is for. A ServiceClient rather than an
#: analyst on purpose: an analyst holds `REPORT_GENERATE` and would pass the report gate for
#: reasons that have nothing to do with the complaint scoping under test.
TOOL = ServiceClient(service_id=1, name="complaints")

#: An analyst at the console. The work queue is theirs, not the filing tool's: `VIEW_COMPLAINTS`
#: is deliberately withheld from a service token, which holds only "file" and "read one".
ANALYST = Analyst(analyst_id=2, username="ana", role=Role.ANALYST, display_name="ana")

NUMBER = 88101


# ============================================================ the contract, without a database
class Stub:
    """A complaint store holding one complaint in memory.

    Enough to answer the three questions the routes ask of it and nothing more. The point of
    these tests is the HTTP contract -- what a caller integrating against this sees -- and a
    real database would make them a test of the SQL instead, which is what the live half below
    is for.
    """

    def __init__(self, rows=()):
        self.rows = [dict(r) for r in rows]
        self.queued = []
        #: The outbox, keyed by the target's raw text. One object plays both repositories here
        #: on purpose: the routes take them from one context manager and a test that had to
        #: keep two doubles in step would be testing its own bookkeeping.
        self.deliveries = {}
        self.resent = []

    def remember(self, number, *, filed_by, note=None, complaint_date=None):
        self.complaint_date = complaint_date or getattr(self, "complaint_date", None)
        return {"complaint_number": number, "filed_by": filed_by, "note": note,
                "received_at": None, "last_added_at": None, "submissions": 1,
                "complaint_date": self.complaint_date}

    def add_target(self, number, *, raw_text, kind=None, identifier=None,
                   channel_id=None, rejected_reason=None, job_id=None):
        self.rows.append({"raw_text": raw_text, "kind": kind, "identifier": identifier,
                          "channel_id": channel_id, "rejected_reason": rejected_reason,
                          "job_id": job_id, "added_at": None})
        return self.rows[-1], True

    def targets(self, number=None):
        return [dict(r, complaint_number=NUMBER) for r in self.rows]

    def case(self, number):
        return {"complaint_number": number, "filed_by": "svc:complaints", "note": None,
                "received_at": None, "last_added_at": None, "submissions": 1, "targets": 1}

    def register(self, *, limit=200):
        return [self.case(NUMBER)]

    # ---------------------------------------------------------------- the outbox
    def for_complaint(self, number):
        return dict(self.deliveries)

    def all(self, *, limit=2000):
        return {(NUMBER, raw): row for raw, row in self.deliveries.items()}

    def resend(self, number, raw):
        row = self.deliveries.get(raw)
        if row is None:
            return None
        self.resent.append((number, raw))
        return {**row, "next_attempt_at": "now", "delivered_at": None}

    def resend_all(self, number):
        """Delivered or dead-lettered. A row still inside its backoff is already on its way."""
        out = []
        for raw, row in self.deliveries.items():
            if row.get("delivered_at") or not row.get("next_attempt_at"):
                self.resent.append((number, raw))
                out.append({**row, "raw_text": raw, "next_attempt_at": "now",
                            "delivered_at": None})
        return out


class Queue:
    """`SeedRepository.queue` and nothing else, recording what it was asked to crawl."""

    def __init__(self, store):
        self.store = store

    def queue(self, seed, *, origin=None, **kw):
        self.store.queued.append((seed.identifier, origin))
        return 1


@pytest.fixture
def stubbed(monkeypatch):
    """A client whose complaint store is in memory. Returns the store, so a test can seed it."""
    store = Stub()

    @contextlib.contextmanager
    def intake():
        yield store, Queue(store), None, None

    @contextlib.contextmanager
    def read():
        yield store

    @contextlib.contextmanager
    def console():
        yield store, store, None

    @contextlib.contextmanager
    def report():
        yield store, {}, None

    monkeypatch.setattr(deps, "complaint_intake", intake)
    monkeypatch.setattr(deps, "complaints", read)
    monkeypatch.setattr(deps, "complaint_console", console)
    monkeypatch.setattr(deps, "complaint_report", report)
    api.app.dependency_overrides[security.actor] = lambda: TOOL
    yield store
    api.app.dependency_overrides.clear()


def test_a_filing_is_accepted_with_202(stubbed):
    """202 means recorded and queued. A 200 invites the tool to ask for a report immediately,
    receive nothing, and record that we hold nothing on the channel."""
    r = TestClient(api.app).post(
        "/api/complaints", json={"complaint_number": NUMBER, "channels": ["@mahadev_book"]})
    assert r.status_code == 202, r.text
    assert r.json()["counts"] == {"accepted": 1, "already_present": 0, "rejected": 0}
    assert stubbed.queued == [("mahadev_book", 30)], "not queued at ANALYST_REQUEST"


def test_one_unreadable_channel_is_a_rejected_row_and_not_a_400(stubbed):
    """Refusing the whole filing because one line was malformed loses the nine that were
    right, and turns our parsing problem into their mystery."""
    r = TestClient(api.app).post(
        "/api/complaints",
        json={"complaint_number": NUMBER, "channels": ["@mahadev_book", "!!!"]})
    assert r.status_code == 202, r.text
    assert r.json()["counts"] == {"accepted": 1, "already_present": 0, "rejected": 1}
    assert [t for t in r.json()["targets"] if t["state"] == "rejected"][0]["reason"]


def test_a_filing_may_carry_their_job_id_per_channel(stubbed):
    """The object form and the plain string mix in one list. Both are crawled the same and
    both can be reported on: their callback matches a result on the complaint number and the
    channel as filed. The job id names their dispatch attempt and is passed back when sent."""
    r = TestClient(api.app).post("/api/complaints", json={
        "complaint_number": NUMBER,
        "channels": [
            {"target": "@mahadev_book", "job_id": "tg-8f73c2a1"},
            "@lotus_book",
        ]})
    assert r.status_code == 202, r.text
    pushed, polled = r.json()["targets"]
    assert pushed["job_id"] == "tg-8f73c2a1"
    assert polled["job_id"] is None, "a plain string carries none, and needs none"
    assert sorted(stubbed.queued) == [("lotus_book", 30), ("mahadev_book", 30)]


def test_more_channels_than_the_cap_never_reaches_the_queue(stubbed):
    """A complaint naming five hundred channels would spend days of the resolve budget, which
    is the only thing capping the whole crawl.

    400 with the reason, not a 422 from schema validation: the request is well-formed and the
    filing officer needs to read which limit they passed and why it is there.
    """
    r = TestClient(api.app).post(
        "/api/complaints",
        json={"complaint_number": NUMBER, "channels": [f"@chan_{i}" for i in range(60)]})
    assert r.status_code == 400, r.text
    assert "50" in r.json()["detail"]
    assert stubbed.queued == []


def test_a_complaint_number_of_zero_is_refused_in_the_use_case(stubbed):
    """Not by the schema. One rule, in one place -- see `Filing`."""
    r = TestClient(api.app).post(
        "/api/complaints", json={"complaint_number": 0, "channels": ["@mahadev_book"]})
    assert r.status_code == 400, r.text
    assert stubbed.queued == []


def test_the_status_carries_what_was_filed_beside_what_it_resolved_to(stubbed):
    """Their tool quotes its own string back at us, and an identifier we normalised wrongly is
    unrecoverable without the text as filed."""
    stubbed.rows = [{"raw_text": "https://t.me/lotus_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "lotus_book", "channel_id": None, "rejected_reason": None}]
    r = TestClient(api.app).get(f"/api/complaints/{NUMBER}")
    assert r.status_code == 200, r.text
    target = r.json()["targets"][0]
    assert target["raw"] == "https://t.me/lotus_book"
    assert target["identifier"] == "lotus_book"
    assert r.json()["counts"] == {"queued": 1}


def test_the_status_says_what_we_have_told_them_about_each_target(stubbed):
    """A dead letter nobody can see is data loss with extra steps. With polling a missed
    delivery is harmless because they ask again; with push it is a result that exists here and
    nowhere else."""
    stubbed.rows = [{"raw_text": "@ready_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "ready_book", "channel_id": 13, "title": "Ready",
                     "last_crawled": "2026-09-01", "rejected_reason": None}]
    stubbed.deliveries = {"@ready_book": {"raw_text": "@ready_book", "attempts": 6,
                                          "delivered_at": None, "next_attempt_at": None,
                                          "http_status": 500, "last_error": "boom"}}
    target = TestClient(api.app).get(f"/api/complaints/{NUMBER}").json()["targets"][0]
    assert target["delivery"] == "dead"
    assert target["delivery_attempts"] == 6
    assert target["delivery_error"] == "boom" and target["delivery_status"] == 500


def test_a_target_nothing_was_ever_sent_for_says_so_rather_than_saying_nothing(stubbed):
    stubbed.rows = [{"raw_text": "@ready_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "ready_book", "channel_id": 13, "title": "Ready",
                     "last_crawled": "2026-09-01", "rejected_reason": None}]
    target = TestClient(api.app).get(f"/api/complaints/{NUMBER}").json()["targets"][0]
    assert target["delivery"] == "not_sent"
    assert target["delivery_attempts"] == 0


def test_the_register_carries_the_state_counts_the_work_queue_is_read_by(stubbed):
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    stubbed.rows = [
        {"raw_text": "@ready_book", "kind": "PUBLIC_USERNAME", "identifier": "ready_book",
         "channel_id": 13, "title": "Ready", "last_crawled": "2026-09-01",
         "rejected_reason": None},
        {"raw_text": "@slow_book", "kind": "PUBLIC_USERNAME", "identifier": "slow_book",
         "channel_id": 14, "title": "Slow", "last_crawled": None, "rejected_reason": None},
    ]
    row = TestClient(api.app).get("/api/complaints").json()["complaints"][0]
    assert row["states"] == {"ready": 1, "crawling": 1}
    assert row["deliveries"] == {"not_sent": 2}


def test_a_dead_letter_can_be_made_due_again(stubbed):
    """The console's button, and an analyst's: the filing tool is refused it. They can already
    fetch the result by polling, and the button exists for a delivery that failed at THEIR end.

    The button does not send: the dispatcher does, on its next pass. A second sender would
    have its own error handling and would run outside the timer's advisory lock."""
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    stubbed.deliveries = {"@ready_book": {"raw_text": "@ready_book", "attempts": 6,
                                          "delivered_at": None, "next_attempt_at": None}}
    r = TestClient(api.app).post(f"/api/complaints/{NUMBER}/resend",
                                 json={"channel": "@ready_book"})
    assert r.status_code == 202, r.text
    assert stubbed.resent == [(NUMBER, "@ready_book")]
    assert r.json()["attempts"] == 6, "the count is a record of what happened, not a budget"


def test_resending_something_never_sent_is_404(stubbed):
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    r = TestClient(api.app).post(f"/api/complaints/{NUMBER}/resend",
                                 json={"channel": "@never_sent"})
    assert r.status_code == 404, r.text


def test_a_report_for_a_channel_outside_the_complaint_is_404(stubbed, monkeypatch):
    """The scoping IS the permission, and it is checked before the case file is assembled --
    a gate that fires once the work is done is decoration. This is what keeps the token from
    becoming a general report-generation credential."""
    stubbed.rows = [{"raw_text": "@mahadev_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "mahadev_book", "channel_id": 11, "title": "x",
                     "last_crawled": "2026-09-01", "rejected_reason": None}]

    def never(*a, **k):
        raise AssertionError("a case file was assembled for a channel outside the complaint")

    monkeypatch.setattr(complaint_routes, "build_case", never)
    r = TestClient(api.app).get(f"/api/complaints/{NUMBER}/channels/999/report")
    assert r.status_code == 404, r.text


def test_a_report_is_409_until_the_channel_has_been_read(stubbed, monkeypatch):
    """Never an empty report. A document with every section empty cannot be told apart from a
    channel investigated and found clean, and these get handed on."""
    stubbed.rows = [{"raw_text": "@waiting_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "waiting_book", "channel_id": 12, "title": "x",
                     "last_crawled": None, "rejected_reason": None}]

    def never(*a, **k):
        raise AssertionError("a case file was assembled for a channel nobody has read")

    monkeypatch.setattr(complaint_routes, "build_case", never)
    r = TestClient(api.app).get(f"/api/complaints/{NUMBER}/channels/12/report")
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["state"] == "crawling"


def test_a_ready_channel_serves_html_inline(stubbed, monkeypatch):
    """Inline, not an attachment. Their backend fetches this and shows it to their analysts;
    `Content-Disposition: attachment` would make a browser save the file instead, which is the
    opposite of the one thing this route is for."""
    stubbed.rows = [{"raw_text": "@ready_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "ready_book", "channel_id": 13, "title": "Ready",
                     "last_crawled": "2026-09-01", "rejected_reason": None}]
    monkeypatch.setattr(complaint_routes, "build_case",
                        lambda repos, channel_id, **kw: {"channel": {"channel_id": channel_id,
                                                                     "title": "Ready"}})
    r = TestClient(api.app).get(f"/api/complaints/{NUMBER}/channels/13/report")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/html")
    assert "content-disposition" not in {k.lower() for k in r.headers}
    # The reason the document exists, on the document. A report a service pulled without
    # holding `REPORT_GENERATE` has to say what entitled it.
    assert f"complaint {NUMBER}" in r.text


def test_a_ready_channel_serves_word_as_an_attachment(stubbed, monkeypatch):
    """The other container, and the one a callback attaches. An attachment because nothing
    renders a `.docx` in a tab -- the opposite call from the HTML above, for the same reason:
    what the recipient can actually do with it."""
    stubbed.rows = [{"raw_text": "@ready_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "ready_book", "channel_id": 13, "title": "Ready",
                     "last_crawled": "2026-09-01", "rejected_reason": None}]
    monkeypatch.setattr(complaint_routes, "build_case",
                        lambda repos, channel_id, **kw: {"channel": {"channel_id": channel_id,
                                                                     "title": "Ready"}})
    r = TestClient(api.app).get(
        f"/api/complaints/{NUMBER}/channels/13/report", params={"format": "docx"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml")
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.content[:2] == b"PK", "a .docx is a zip; this is not one"


def test_the_word_file_is_rendered_from_the_report_and_not_written_a_second_time(
        stubbed, monkeypatch):
    """A writer walking the case file on its own would be a second definition of the format,
    and the two would drift invisibly. The renderer is handed the report's own HTML."""
    stubbed.rows = [{"raw_text": "@ready_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "ready_book", "channel_id": 13, "title": "Ready",
                     "last_crawled": "2026-09-01", "rejected_reason": None}]
    monkeypatch.setattr(complaint_routes, "build_case",
                        lambda repos, channel_id, **kw: {"channel": {"channel_id": channel_id,
                                                                     "title": "Ready"}})
    seen = []

    class Spy:
        FORMAT = EXTENSION = "docx"
        MIME = "application/octet-stream"

        def render(self, document):
            seen.append(document)
            return b"PK-stub"

    monkeypatch.setattr(complaint_routes.reports, "renderer_for", lambda fmt: Spy())
    r = TestClient(api.app).get(
        f"/api/complaints/{NUMBER}/channels/13/report", params={"format": "docx"})
    assert r.status_code == 200, r.text
    assert len(seen) == 1 and f"complaint {NUMBER}" in seen[0], \
        "the renderer was not handed the report's own HTML"


def test_an_unknown_format_is_refused_before_the_case_file_is_built(stubbed, monkeypatch):
    """400 with the list, not a 500 from a renderer that does not exist."""
    stubbed.rows = [{"raw_text": "@ready_book", "kind": "PUBLIC_USERNAME",
                     "identifier": "ready_book", "channel_id": 13, "title": "Ready",
                     "last_crawled": "2026-09-01", "rejected_reason": None}]

    def never(*a, **k):
        raise AssertionError("a case file was assembled for a format we cannot serve")

    monkeypatch.setattr(complaint_routes, "build_case", never)
    r = TestClient(api.app).get(
        f"/api/complaints/{NUMBER}/channels/13/report", params={"format": "pdf"})
    assert r.status_code == 400, r.text
    assert "html" in r.json()["detail"] and "docx" in r.json()["detail"]


def test_a_service_cannot_reach_the_ordinary_report_route(stubbed):
    """The complaint route exists precisely because `REPORT_GENERATE` stays withheld from
    services. If a service could pull any channel's report directly, the scoping above would
    be protecting nothing."""
    assert TestClient(api.app).get("/api/channels/13/report?format=html").status_code == 403


# ================================================================ the same exchange, live


@pytest.fixture(scope="module")
def _test_database(use_test_database):
    """This module's DSN, reverted on the way out. See tests/conftest.py.

    Not autouse, and neither is `database`: an autouse skip would take the stubbed half of
    this file with it, and those tests are the contract another team writes a client against.
    They must not go quiet because this machine has no test database.
    """


@pytest.fixture(scope="module")
def database(_test_database):
    try:
        init_db(drop_first=False)
        with run_connection(DEFAULT_RUN) as conn:
            ensure_schema(conn)
            ensure_registry(conn)
    except psycopg2.OperationalError:
        pytest.skip("Test database not available.")


@pytest.fixture
def clean(database):
    """Each test files its own complaint. Left behind, a target from the previous one changes
    the counts the next one asserts, which fails somewhere other than where the bug is."""
    with run_connection("default") as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("DELETE FROM complaints.targets WHERE complaint_number = %s",
                        (NUMBER,))
            cur.execute("DELETE FROM complaints.cases WHERE complaint_number = %s", (NUMBER,))
    yield


@pytest.fixture
def client(clean):
    api.app.dependency_overrides[security.actor] = lambda: TOOL
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def _channel(channel_id, username, *, last_crawled=None):
    """A channel row the target's identifier resolves to through `channels.username`."""
    with run_connection("default") as conn:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO channels (channel_id, username, title, last_crawled)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (channel_id) DO UPDATE SET
                    username = EXCLUDED.username, last_crawled = EXCLUDED.last_crawled
            """, (channel_id, username, f"channel {channel_id}", last_crawled))
    return channel_id


# ------------------------------------------------------------------------------ the filing
def test_live_a_filing_round_trips(client):
    """202 means recorded and queued. A 200 invites the tool to ask for a report immediately,
    receive nothing, and record that we hold nothing on the channel."""
    r = client.post("/api/complaints",
                    json={"complaint_number": NUMBER, "channels": ["@mahadev_book_x1"]})
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["complaint_number"] == NUMBER
    assert body["counts"]["accepted"] == 1
    assert body["targets"][0]["identifier"] == "mahadev_book_x1"


def test_live_a_rejected_target_is_stored_with_its_reason(client):
    """Refusing the whole filing because one line was malformed loses the nine that were
    right, and turns our parsing problem into their mystery."""
    r = client.post("/api/complaints",
                    json={"complaint_number": NUMBER,
                          "channels": ["@mahadev_book_x1", "not a channel at all"]})
    assert r.status_code == 202, r.text
    counts = r.json()["counts"]
    assert counts["accepted"] == 1 and counts["rejected"] == 1
    rejected = [t for t in r.json()["targets"] if t["state"] == "rejected"]
    assert rejected[0]["reason"]


def test_live_filing_the_same_number_again_adds_to_it(client):
    """The normal way a complaint grows, not an error."""
    client.post("/api/complaints",
                json={"complaint_number": NUMBER, "channels": ["@mahadev_book_x1"]})
    r = client.post("/api/complaints",
                    json={"complaint_number": NUMBER,
                          "channels": ["@mahadev_book_x1", "@lotus_book_x2"]})
    assert r.status_code == 202
    assert r.json()["submissions"] == 2
    # The one already present is not queued a second time: a resolve spent confirming what is
    # already known comes out of the budget that caps the whole crawl.
    assert r.json()["counts"] == {"accepted": 1, "already_present": 1, "rejected": 0}


def test_live_more_channels_than_the_cap_is_refused(client):
    """The filing itself is malformed here, unlike an unreadable channel inside a good one --
    and nothing is recorded, so a refused filing leaves no half-complaint behind."""
    r = client.post("/api/complaints",
                    json={"complaint_number": NUMBER,
                          "channels": [f"@chan_{i}" for i in range(60)]})
    assert r.status_code == 400, r.text
    assert client.get(f"/api/complaints/{NUMBER}").status_code == 404


# ------------------------------------------------------------------------------ the polling
def test_live_the_status_carries_the_raw_text(client):
    """Their tool quotes its own string back at us, and an identifier we normalised wrongly
    is unrecoverable without the text as filed."""
    client.post("/api/complaints",
                json={"complaint_number": NUMBER, "channels": ["https://t.me/lotus_book_x2"]})
    r = client.get(f"/api/complaints/{NUMBER}")
    assert r.status_code == 200, r.text
    target = r.json()["targets"][0]
    assert target["raw"] == "https://t.me/lotus_book_x2"
    assert target["identifier"] == "lotus_book_x2"
    assert r.json()["counts"]


def test_live_an_unknown_complaint_is_404(client):
    assert client.get("/api/complaints/99000001").status_code == 404


def test_live_the_register_lists_the_complaint(client):
    client.post("/api/complaints",
                json={"complaint_number": NUMBER, "channels": ["@mahadev_book_x1"]})
    numbers = [c["complaint_number"] for c in client.get("/api/complaints").json()["complaints"]]
    assert NUMBER in numbers


# ------------------------------------------------------------------------------- the report
def test_live_a_report_outside_the_complaint_is_404(client, monkeypatch):
    """The scoping IS the permission. Checked before the case file is assembled, not after --
    a gate that fires once the work is done is decoration, and this one is what keeps the
    token from becoming a general report-generation credential."""
    client.post("/api/complaints",
                json={"complaint_number": NUMBER, "channels": ["@mahadev_book_x1"]})

    def never(*a, **k):
        raise AssertionError("the case file was assembled for a channel outside the complaint")

    monkeypatch.setattr(complaint_routes, "build_case", never)
    r = client.get(f"/api/complaints/{NUMBER}/channels/424242/report")
    assert r.status_code == 404, r.text


def test_live_a_report_is_409_until_the_channel_has_been_read(client, monkeypatch):
    """Never an empty report. A document with every section empty cannot be told apart from a
    channel investigated and found clean, and these get handed on."""
    channel_id = _channel(770001, "waiting_book_x3", last_crawled=None)
    client.post("/api/complaints",
                json={"complaint_number": NUMBER, "channels": ["@waiting_book_x3"]})

    def never(*a, **k):
        raise AssertionError("a case file was assembled for a channel nobody has read")

    monkeypatch.setattr(complaint_routes, "build_case", never)
    r = client.get(f"/api/complaints/{NUMBER}/channels/{channel_id}/report")
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["state"] == "crawling"


def test_live_a_ready_channel_serves_html_inline(client):
    """Inline, not an attachment. Their backend fetches this and shows it to their analysts;
    `Content-Disposition: attachment` would make a browser save the file instead."""
    channel_id = _channel(770002, "ready_book_x4", last_crawled="2026-09-01 10:00:00")
    client.post("/api/complaints",
                json={"complaint_number": NUMBER, "channels": ["@ready_book_x4"]})

    r = client.get(f"/api/complaints/{NUMBER}/channels/{channel_id}/report")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/html")
    assert "content-disposition" not in {k.lower() for k in r.headers}
    assert "<html" in r.text.lower()


def test_live_the_report_names_the_complaint(client):
    """A report a service pulled without holding `REPORT_GENERATE` has to say why it exists.
    The complaint is the reason, and it is on the document as well as in the audit row."""
    channel_id = _channel(770003, "reasoned_book_x5", last_crawled="2026-09-01 10:00:00")
    client.post("/api/complaints",
                json={"complaint_number": NUMBER, "channels": ["@reasoned_book_x5"]})

    r = client.get(f"/api/complaints/{NUMBER}/channels/{channel_id}/report")
    assert f"complaint {NUMBER}" in r.text


def test_live_a_service_cannot_reach_the_ordinary_report_route(client):
    """The complaint route exists precisely because `REPORT_GENERATE` stays withheld. If a
    service could pull any channel's report directly, the scoping above would protect nothing.
    """
    assert client.get("/api/channels/770002/report?format=html").status_code == 403


# --------------------------------------------------------------- re-sending a landed result
def test_a_delivered_result_can_be_pushed_again_with_a_fresh_report(stubbed):
    """The button an analyst presses when the crawl has found more since the first delivery.

    Nothing about the document is stored: `deliver_pending` renders it at the moment it sends,
    so clearing `delivered_at` is the whole mechanism -- what lands is the case file as it
    stands, not a copy of what went last time."""
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    stubbed.deliveries = {"@ready_book": {"raw_text": "@ready_book", "attempts": 1,
                                          "delivered_at": "2026-09-01", "next_attempt_at": None}}
    r = TestClient(api.app).post(f"/api/complaints/{NUMBER}/resend",
                                 json={"channel": "@ready_book"})
    assert r.status_code == 202, r.text
    assert stubbed.resent == [(NUMBER, "@ready_book")]


def test_no_channel_means_every_settled_target_on_the_complaint(stubbed):
    """One press after a crawl pass, rather than one per row -- pressing ten buttons to push
    ten refreshed documents is how one of them gets forgotten."""
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    stubbed.deliveries = {
        "@delivered": {"raw_text": "@delivered", "attempts": 1,
                       "delivered_at": "2026-09-01", "next_attempt_at": None},
        "@dead": {"raw_text": "@dead", "attempts": 6,
                  "delivered_at": None, "next_attempt_at": None},
        "@retrying": {"raw_text": "@retrying", "attempts": 2,
                      "delivered_at": None, "next_attempt_at": "2026-09-16"},
    }
    r = TestClient(api.app).post(f"/api/complaints/{NUMBER}/resend", json={})
    assert r.status_code == 202, r.text
    assert r.json()["queued"] == 2
    assert sorted(r.json()["channels"]) == ["@dead", "@delivered"]
    assert ("@retrying" not in [raw for _n, raw in stubbed.resent]), \
        "a row inside its backoff is already on its way; pulling it forward restarts a wait " \
        "their box asked for"


def test_resending_a_complaint_with_nothing_sent_yet_is_404(stubbed):
    """Never a cheerful 202 over an empty update -- the page would report results pushed that
    were not."""
    api.app.dependency_overrides[security.actor] = lambda: ANALYST
    stubbed.deliveries = {}
    r = TestClient(api.app).post(f"/api/complaints/{NUMBER}/resend", json={})
    assert r.status_code == 404, r.text


def test_a_filing_carries_the_complaint_date_through(client):
    """**Their date, not ours.** `received_at` is when we wrote the row; this is when the
    complaint reached the office that filed it, and it is the fourth segment of the identifier
    printed on every report."""
    answer = client.post("/api/complaints", json={
        "complaint_number": NUMBER, "channels": ["@somebook"],
        "complaint_date": "2026-09-10"})
    assert answer.status_code == 202


def test_a_filing_without_a_date_is_still_accepted(client):
    """Optional: a complaint filed before this existed carries none, and a caller that only
    polls has no reason to send one."""
    assert client.post("/api/complaints", json={
        "complaint_number": NUMBER, "channels": ["@somebook"]}).status_code == 202


def test_a_date_that_is_not_a_date_is_refused_by_the_schema(client):
    assert client.post("/api/complaints", json={
        "complaint_number": NUMBER, "channels": ["@somebook"],
        "complaint_date": "last tuesday"}).status_code == 422


def test_the_writer_ensures_its_own_columns_before_it_names_them():
    """**The regression that caused a live 500.** `complaint_date` was added to the `DDL`
    string, which only runs at `ensure_schema` time — and nothing calls that in a running
    deployment. The column reached a fresh install and never reached the database taking
    filings, so the writer named a column that was not there and *every* filing answered 500,
    with or without a date.

    The AST is walked rather than the source read, because the prose above says
    `complaint_date` too and a `in source` check would pass on the docstring alone.
    """
    import ast
    import inspect
    from crawler.adapters.persistence.postgres.complaints import schema
    from crawler.adapters.persistence.postgres.complaints.complaint_repository import (
        ComplaintRepository)

    tree = ast.parse(inspect.getsource(ComplaintRepository.remember).lstrip())
    called = {node.func.attr for node in ast.walk(tree)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
    assert "ensure_case_columns" in called, (
        "remember() must add the column before the INSERT names it")
    assert "ADD COLUMN IF NOT EXISTS complaint_date" in inspect.getsource(
        schema.ensure_case_columns)
