"""Stopping a running fetch mid-read, from the "Stop reading" button on the fetch page.

`fetch_history`'s loop checks `db.stop_requested` at the same cadence it already reports
progress (`progress_policy.should_report`, every REPORT_EVERY_MESSAGES messages plus the
first) -- one more thing read on a round trip that already happens, not a new one.

**A stop must not touch the scoring gate.** An unnarrowed window read short is the same shape
as any other count-capped fetch -- see `fetch_window.is_representative`, which cares about
*kind* of bias (search/media/content filters), never about how much was read. Only whether the
loop keeps reading is new here; `may_rescore` is exercised unmodified.

Driven the same way as test_worker_fetch_window.py: a fake source and a recording `db`.
"""

import asyncio
from datetime import datetime

from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from crawler.domain.entities.message import RawMessage
from tests.differential import install_over


def message(message_id, *, text=""):
    return RawMessage(
        message_id=message_id, date=datetime(2026, 8, 1), text=text,
        link_urls=(), has_media=False, media_kind="", media_size=None, media_mime="",
        media_file_id=None, media_file_name="", grouped_id=None,
        forwarded_from_channel_id=None, raw={}, provider_handle=object())


class FakeSource:
    """Yields the messages it was given, oblivious to whether the loop keeps reading them."""

    def __init__(self, messages):
        self._messages = messages

    async def iter_messages(self, ref, limit, *, window=None):
        for msg in self._messages:
            yield msg


class FakeCursor:
    """Enough of a cursor for the two metadata reads at the end of `fetch_history`."""

    def __init__(self):
        self._row = None

    def execute(self, sql, args=None):
        if "access_hash" in sql:
            self._row = (12345,)
        elif "SELECT title" in sql:
            self._row = ("Rummy King", "rummyking", "bio", True, False, None, None)
        else:
            self._row = None

    def fetchone(self):
        return self._row

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConn:
    def cursor(self, **kwargs):
        return FakeCursor()


class StoppableDb:
    """Like the recording `db` in test_worker_fetch_window.py, but `stop_requested` can flip
    true on a chosen check -- the Nth time the loop asks, not the Nth message."""

    def __init__(self, params, *, stop_on_check=None):
        self.params = params
        self._stop_on_check = stop_on_check
        self._checks = 0
        self.calls = []
        self.progress = []

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append(name)
            return None
        return record

    def task_params(self, task_id):
        return self.params

    def record_progress(self, task_id, payload):
        self.progress.append(payload)


    # The three reads that used to be answered by a fake cursor. They are repository methods
    # now, so they are stated here with the rest instead of by matching SQL text.
    def access_hash(self, channel_id, account_id):
        return 12345

    def metadata(self, channel_id):
        return ("Rummy King", "rummyking", "bio", True, False, None, None)

    def username(self, channel_id):
        return None

    def stop_requested(self, task_id):
        self._checks += 1
        return self._stop_on_check is not None and self._checks >= self._stop_on_check


def run_fetch(monkeypatch, messages, params, *, stop_on_check=None):
    """Drive `fetch_history` once. Returns (db, classified)."""
    db = StoppableDb(params, stop_on_check=stop_on_check)
    source = FakeSource(messages)
    classified = []

    # Installed over the repository the loop reaches the database through.
    install_over(monkeypatch, CrawlHistoryRepository, db)
    monkeypatch.setattr(worker, "TelethonMessageSource", lambda *a, **k: source)
    monkeypatch.setattr(worker, "open_media_store", lambda: object())
    monkeypatch.setattr(worker.extractors, "extract_refs", lambda text: [])

    async def fake_store_media(conn, src, msg, channel_id, media_store, run=None):
        pass

    monkeypatch.setattr(worker, "store_message_media", fake_store_media)
    monkeypatch.setattr(worker.extractors, "extract_entities", lambda text, entities=(): {})
    monkeypatch.setattr(worker.extractors, "detect_promotion_context", lambda text: [])

    def fake_analyze(*args, **kwargs):
        classified.append(args)
        return ("en", 80, "High Risk (Gambling)", [], {})

    monkeypatch.setattr(worker.extractors, "analyze_channel", fake_analyze)
    asyncio.run(worker.fetch_history(object(), FakeConn(), 1, 555, 4))
    return db, classified


ALL_TEXT = [message(n, text=f"post {n}") for n in range(1, 101)]


# ------------------------------------------------------------------------------- the break
def test_no_stop_requested_reads_to_the_end(monkeypatch):
    db, classified = run_fetch(monkeypatch, ALL_TEXT, {"all": True})
    assert db.calls.count("record_message") == 100
    assert classified


def test_a_stop_flag_breaks_the_loop_before_the_end(monkeypatch):
    """Stopping on the second progress check -- read_count 25 -- must leave most of the
    channel unread. It must not silently finish the whole thing anyway."""
    db, _classified = run_fetch(monkeypatch, ALL_TEXT, {"all": True}, stop_on_check=2)
    stored = db.calls.count("record_message")
    assert 0 < stored < 100


def test_what_was_read_before_the_stop_is_kept(monkeypatch):
    """A stop is an early finish, not a discard -- the messages already stored stay stored."""
    db, _classified = run_fetch(monkeypatch, ALL_TEXT, {"all": True}, stop_on_check=2)
    assert db.calls.count("record_message") > 0
    assert db.calls.count("record_raw") == db.calls.count("record_message")


def test_the_stop_note_names_how_many_were_read(monkeypatch):
    """The stop report itself, not the scoring report that follows it -- the loop appends one
    more progress entry after breaking, for the score it goes on to compute."""
    db, _c = run_fetch(monkeypatch, ALL_TEXT, {"all": True}, stop_on_check=2)
    stop_reports = [p for p in db.progress if (p.get("note") or "").startswith("stopped after")]
    assert len(stop_reports) == 1
    assert stop_reports[0]["note"] == f"stopped after {stop_reports[0]['done']} messages"


# ------------------------------------------------------------------------------- re-scoring
def test_a_stopped_unnarrowed_read_is_still_scored(monkeypatch):
    """The whole point: a shorter read of a window with no search/media/content filter is not
    a biased sample, so it must reach the classifier exactly as any other capped fetch would."""
    _db, classified = run_fetch(monkeypatch, ALL_TEXT, {"all": True}, stop_on_check=2)
    assert classified, "an unbiased partial read must still be scored"


def test_a_stopped_narrowed_read_still_does_not_score(monkeypatch):
    """The stop changes nothing about the narrowing rule -- a searched window stopped early is
    still a searched window, and still must not overwrite the verdict."""
    _db, classified = run_fetch(
        monkeypatch, ALL_TEXT, {"all": True, "search": "upi"}, stop_on_check=2)
    assert not classified


def test_an_unstopped_narrowed_read_is_the_control(monkeypatch):
    """Confirms the fixture reproduces the existing narrowing rule unmodified, so the test
    above is showing the stop's effect and not a fixture quirk."""
    _db, classified = run_fetch(monkeypatch, ALL_TEXT, {"all": True, "search": "upi"})
    assert not classified
