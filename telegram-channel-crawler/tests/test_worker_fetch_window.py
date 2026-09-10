"""`fetch_history` under an analyst's window.

The loop is the place the three levers actually take effect, and each one fails differently
if it is wired wrongly:

- a **content filter** that is applied before the read counter makes a text-only pass look
  stalled, because the counter would crawl at a fraction of the true rate;
- **skipping downloads** must skip only the transfer, never the message;
- a **narrowed** window must not reach `update_channel_classification`, and a window that is
  merely faster must still reach it.

`worker.fetch_history` is driven with a fake source and a recording `db`, so no Telegram and
no Postgres.
"""

import asyncio
from datetime import datetime


from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from crawler.domain.entities.message import RawMessage
from crawler.application.crawl.resolve_entity_use_case import followup_params
from tests.differential import install_over
from crawler.domain.policy import fetch_window as fw


def message(message_id, *, text="", has_media=False):
    return RawMessage(
        message_id=message_id, date=datetime(2026, 8, 1), text=text,
        link_urls=(), has_media=has_media, media_kind="photo" if has_media else "",
        media_size=1000 if has_media else None, media_mime="image/jpeg" if has_media else "",
        media_file_id=message_id if has_media else None, media_file_name="",
        grouped_id=None, forwarded_from_channel_id=None, raw={}, provider_handle=object())


class FakeSource:
    """Yields the messages it was given, recording the window it was asked for."""

    def __init__(self, messages):
        self._messages = messages
        self.window = None
        self.limit = "unset"

    async def iter_messages(self, ref, limit, *, window=None):
        self.limit, self.window = limit, window
        for msg in self._messages:
            yield msg


class RecordingDb:
    """Every `db.*` call `fetch_history` makes, recorded rather than performed."""

    def __init__(self, params):
        self.params = params
        self.calls = []
        self.progress = []
        self.stored_media = []

    def __getattr__(self, name):
        def record(*args, **kwargs):
            self.calls.append(name)
            return None
        return record

    def task_params(self, task_id):
        return self.params

    # The three reads that used to be answered by a fake cursor. They are repository methods
    # now, so they are stated here with the rest instead of by matching SQL text.
    def access_hash(self, channel_id, account_id):
        return 12345

    def metadata(self, channel_id):
        return ("Rummy King", "rummyking", "bio", True, False, None, None)

    def username(self, channel_id):
        return None

    def record_progress(self, task_id, payload):
        self.progress.append(payload)


    @property
    def kinds(self):
        return [c for c in self.calls]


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


def run_fetch(monkeypatch, messages, params, *, store=object()):
    """Drive `fetch_history` once. Returns (db, source, classified)."""
    db = RecordingDb(params)
    source = FakeSource(messages)
    classified = []
    stored = []

    # Installed over the repository the loop reaches the database through.
    install_over(monkeypatch, CrawlHistoryRepository, db)
    monkeypatch.setattr(worker, "TelethonMessageSource", lambda *a, **k: source)
    monkeypatch.setattr(worker, "open_media_store", lambda: store)
    monkeypatch.setattr(worker.extractors, "extract_refs", lambda text: [])

    async def fake_store_media(conn, src, msg, channel_id, media_store, run=None):
        stored.append(msg.message_id)

    monkeypatch.setattr(worker, "store_message_media", fake_store_media)
    monkeypatch.setattr(worker.extractors, "extract_entities",
                        lambda text, entities=(): {})
    monkeypatch.setattr(worker.extractors, "detect_promotion_context", lambda text: [])

    def fake_analyze(*args, **kwargs):
        classified.append(args)
        return ("en", 80, "High Risk (Gambling)", [], {})

    monkeypatch.setattr(worker.extractors, "analyze_channel", fake_analyze)
    asyncio.run(worker.fetch_history(object(), FakeConn(), 1, 555, 4))
    return db, source, classified, stored


MIXED = [
    message(1, text="join now"),                       # plain text
    message(2, has_media=True),                        # album sibling, no text
    message(3, text="see the odds", has_media=True),   # captioned image
    message(4, text="t.me/other"),                     # plain text
]


# ------------------------------------------------------------------------------ the window
def test_the_window_reaches_the_source(monkeypatch):
    _db, source, _c, _s = run_fetch(
        monkeypatch, MIXED, {"limit": 900, "oldest_first": True})
    assert source.limit == 900
    assert source.window.oldest_first is True


def test_the_whole_history_passes_no_limit_at_all(monkeypatch):
    """Telethon reads to the end of the channel when `limit` is None."""
    _db, source, _c, _s = run_fetch(monkeypatch, MIXED, {"all": True})
    assert source.limit is None
    assert source.window.is_everything


def test_a_task_with_no_params_still_runs_as_an_ordinary_pass(monkeypatch):
    _db, source, classified, _s = run_fetch(monkeypatch, MIXED, {})
    assert source.window.is_representative
    assert classified, "an ordinary pass must still re-score the channel"


# --------------------------------------------------------------------- text and attachments
def test_text_only_is_still_a_narrowed_read(monkeypatch):
    """It drops the messages with no text at all, so the sample is not the channel."""
    _db, _s, classified, _stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "content": fw.CONTENT_TEXT})
    assert not classified


def test_attachments_only_downloads_only_the_attachments(monkeypatch):
    _db, _s, _c, stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "content": fw.CONTENT_MEDIA})
    assert stored == [2, 3]


def test_text_only_keeps_the_captioned_image_and_still_downloads_it(monkeypatch):
    """Message 3 is a captioned photo. Text-only keeps it, because the caption is the text —
    and with downloads still on, the file is still fetched. Skipping the file is a separate
    control, and the next test is the pairing."""
    _db, _s, _c, stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "content": fw.CONTENT_TEXT})
    assert stored == [3]


def test_text_only_with_downloads_off_reads_the_caption_and_fetches_nothing(monkeypatch):
    """The combination the controls exist for: every message that carries readable text,
    including image captions, and no time spent transferring the images."""
    _db, _s, _c, stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "content": fw.CONTENT_TEXT,
                             "download_media": False})
    assert stored == []


# ------------------------------------------------------------------------ the speed lever
def test_skipping_downloads_skips_the_transfer(monkeypatch):
    _db, _s, _c, stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "download_media": False})
    assert stored == []


def test_skipping_downloads_still_reads_every_message(monkeypatch):
    """The whole point: the posts, the indicators and the edges are still collected."""
    _db, _s, classified, _stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "download_media": False})
    texts = classified[0][3]
    assert len(texts) == 4


def test_skipping_downloads_still_re_scores_the_channel(monkeypatch):
    """It changes which bytes are stored, not which messages are read, so the classifier's
    input is identical and suppressing the score would be wrong."""
    _db, _s, classified, _stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "download_media": False})
    assert classified


def test_skipping_downloads_still_counts_the_attachments(monkeypatch):
    """`media_count` is the classifier's signal that a channel is image-heavy. It comes from
    the message, not from the download, so it must survive."""
    _db, _s, classified, _stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "download_media": False})
    assert classified[0][4] == 2


def test_downloading_is_the_default(monkeypatch):
    _db, _s, _c, stored = run_fetch(monkeypatch, MIXED, {"limit": 500})
    assert stored == [2, 3]


# ------------------------------------------------------------------------------- re-scoring
def test_a_searched_read_does_not_re_score(monkeypatch):
    _db, _s, classified, _stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "search": "upi"})
    assert not classified


def test_a_media_filtered_read_does_not_re_score(monkeypatch):
    _db, _s, classified, _stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "media": fw.MEDIA_PHOTOS})
    assert not classified


def test_an_ordinary_deep_read_does_re_score(monkeypatch):
    _db, _s, classified, _stored = run_fetch(
        monkeypatch, MIXED, {"limit": 3000, "oldest_first": True})
    assert classified


# -------------------------------------------------------------------------------- progress
def test_progress_counts_what_telegram_sent_not_what_survived_the_filter(monkeypatch):
    """A counter that advanced only on kept messages would crawl at a fraction of the true
    rate on a text-only pass and read as a stall.

    Sized to cross the reporting throttle: 40 messages of which only 10 are plain text, so a
    kept-count implementation never reaches 25 and never reports a second time at all.
    """
    mixed = []
    for n in range(1, 41):
        mixed.append(message(n, text="post") if n % 4 == 0
                     else message(n, has_media=True))
    db, _s, _c, _stored = run_fetch(
        monkeypatch, mixed, {"limit": 500, "content": fw.CONTENT_TEXT})
    fetching = [p for p in db.progress if p["stage"] == "fetching" and "done" in p]
    assert max(p["done"] for p in fetching) == 25       # read, not the 10 that were kept


def test_progress_reports_the_kept_count_too_on_a_narrowed_read(monkeypatch):
    db, _s, _c, _stored = run_fetch(
        monkeypatch, MIXED, {"limit": 500, "content": fw.CONTENT_TEXT})
    assert any("kept" in (p.get("note") or "") for p in db.progress)


def test_the_first_message_reports_immediately(monkeypatch):
    db, _s, _c, _stored = run_fetch(monkeypatch, MIXED, {"limit": 500})
    assert any(p.get("done") == 1 for p in db.progress)


def test_the_whole_history_reports_a_count_with_no_total(monkeypatch):
    """No denominator exists, so none is invented — see `progress.fraction`."""
    db, _s, _c, _stored = run_fetch(monkeypatch, MIXED, {"all": True})
    fetching = [p for p in db.progress if p["stage"] == "fetching"]
    assert fetching and all("total" not in p for p in fetching)


# ================================== the window has to survive the hop from resolve to fetch
#
# `followup_params` is now `crawler.application.crawl.resolve_entity_use_case.followup_params` and takes
# a repository, so these call it directly. They used to patch `worker.db` and pass `conn=None`,
# which only worked while the function reached the database through the worker's own reference
# — the thing the extraction removed. A use case that takes what it needs is testable without
# patching anything, which is the whole reason the seam is there.
class Params:
    """A repository that answers with one params dict and nothing else."""

    def __init__(self, params):
        self._params = params

    def task_params(self, task_id):
        return self._params


def test_a_whole_history_window_survives_the_hop():
    """The bug that made an analyst's "every message" arrive as 300.

    `followup_params` guarded on `"limit" in params`, and a whole-history window serialises to
    `{"all": True}` with no `limit` key — so the guard was false, the window was dropped, and
    the fetch the resolve created ran at the config default with nothing to say it had changed.
    """
    carried = followup_params(Params({
        "all": True, "content": "text", "download_media": False, "launch": "abc",
        "requested_by": "vedant", "account_id": "1",
        "requested_at": "2026-08-11T14:00:00"}), 1)

    assert carried["all"] is True
    assert carried["content"] == "text"
    assert carried["download_media"] is False
    assert carried["launch"] == "abc"
    assert carried["account_id"] == "1"
    # Stamped fresh by the fetch, not inherited.
    assert "requested_at" not in carried


def test_a_numbered_window_still_survives_the_hop():
    carried = followup_params(Params({"limit": 1200, "oldest_first": True, "launch": "abc"}), 1)
    assert carried["limit"] == 1200
    assert carried["oldest_first"] is True


def test_a_crawl_discovered_task_carries_no_window_at_all():
    """A resolve the crawl queued for itself must not have a window invented for it — a
    default `from_params({})` would impose MAX_REFETCH_MESSAGES on every discovered channel."""
    assert followup_params(Params({}), 1) is None
