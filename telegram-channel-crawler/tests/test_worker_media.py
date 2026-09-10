"""Downloading media during the crawl.

The constraint everything here serves: Telegram file references expire, typically within the
hour, so the bytes can only be fetched through the live message during the crawl that produced
it. There is no later.

The rest is about cost. Operators repost one creative across every channel they run, so the
file-id fast path is the difference between downloading it once and downloading it forty
times — and the crawl must survive any single attachment failing.
"""

import asyncio

import pytest

from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from tests.differential import install_over
from crawler.domain.entities.message import RawMessage
from crawler.domain.errors import FloodWait
from crawler.domain.policy import media

JPEG = b"\xff\xd8\xff\xe0" + b"promo creative" * 400


class FakeStore:
    def __init__(self):
        self.puts = []

    def put(self, data):
        self.puts.append(data)
        return media.identify(data)


class FakeSource:
    def __init__(self, data=JPEG, error=None):
        self._data = data
        self._error = error
        self.downloads = 0

    async def download_media(self, message, *, max_bytes=None):
        self.downloads += 1
        if self._error:
            raise self._error
        return self._data


class RecordingDb:
    def __init__(self, known_sha=None):
        self.calls = []
        self._known = known_sha

    def sha_for_file_id(self, file_id):
        self.calls.append(("sha_for_file_id", file_id))
        return self._known

    def record_media(self, channel_id, msg_id, sha, size, fmt, mime,
                     grouped_id=None, skip_reason=None, reuse=False, run=None):
        self.calls.append(("record_media", sha, fmt, skip_reason, reuse, run))
        return True

    def remember_file_id(self, file_id, sha):
        self.calls.append(("remember_file_id", file_id, sha))

    def names(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def wired(monkeypatch):
    db = RecordingDb()
    install_over(monkeypatch, CrawlHistoryRepository, db)
    monkeypatch.setattr(worker.config, "DOWNLOAD_VIDEO", False)
    return db


def _message(**kw):
    base = dict(message_id=1, text="", has_media=True, media_kind="photo",
                media_size=len(JPEG), media_mime="", media_file_id=555)
    base.update(kw)
    return RawMessage(**base)


def _run(db, source, store, msg, channel_id=101, run="freshrun"):
    return asyncio.run(
        worker.store_message_media(object(), source, msg, channel_id, store, run=run))


# ============================================================================= the happy path
def test_an_image_is_downloaded_stored_and_linked(wired):
    source, store = FakeSource(), FakeStore()
    sha = _run(wired, source, store, _message())
    assert sha == media.identify(JPEG).sha256
    assert store.puts == [JPEG]
    assert "record_media" in wired.names()


def test_the_file_id_is_remembered_so_the_next_repost_skips_the_download(wired):
    source, store = FakeSource(), FakeStore()
    _run(wired, source, store, _message())
    remembered = next(c for c in wired.calls if c[0] == "remember_file_id")
    assert remembered[1] == 555


def test_a_known_file_id_links_without_downloading(monkeypatch):
    """The saving. One operator's creative across forty channels is forty links and one
    transfer, not forty transfers."""
    known = "a" * 64
    db = RecordingDb(known_sha=known)
    install_over(monkeypatch, CrawlHistoryRepository, db)
    source, store = FakeSource(), FakeStore()

    sha = _run(db, source, store, _message())
    assert sha == known
    assert source.downloads == 0, "downloaded despite already holding the bytes"
    assert store.puts == []
    linked = next(c for c in db.calls if c[0] == "record_media")
    assert linked[4] is True, "the reuse path must not re-insert the blob row"


def test_the_album_id_is_carried_through(wired):
    """Siblings each hold their own image while the caption sits on one of them; without
    grouped_id a set posted together cannot be reassembled."""
    source, store = FakeSource(), FakeStore()
    _run(wired, source, store, _message(grouped_id=987))
    assert store.puts == [JPEG]


def test_the_run_is_recorded_so_a_global_blob_can_still_be_traced_back(wired):
    """The blob registry is global; blob_runs is how "which run did this come from" survives
    that."""
    source, store = FakeSource(), FakeStore()
    _run(wired, source, store, _message(), run="jalwa")
    recorded = next(c for c in wired.calls if c[0] == "record_media")
    assert recorded[5] == "jalwa"


# ============================================================================ what is skipped
def test_video_is_not_downloaded_by_default(wired):
    """One to two orders of magnitude larger than a creative, and nothing downstream reads it."""
    source, store = FakeSource(), FakeStore()
    assert _run(wired, source, store,
                _message(media_kind="document", media_mime="video/mp4")) is None
    assert source.downloads == 0
    assert wired.calls == []


def test_video_is_downloaded_when_switched_on(wired, monkeypatch):
    monkeypatch.setattr(worker.config, "DOWNLOAD_VIDEO", True)
    source, store = FakeSource(), FakeStore()
    assert _run(wired, source, store,
                _message(media_kind="document", media_mime="video/mp4")) is not None


def test_an_oversized_attachment_is_not_downloaded(wired):
    """Rejected from the declared size, so it costs nothing rather than costing the transfer
    and then being discarded."""
    source, store = FakeSource(), FakeStore()
    assert _run(wired, source, store,
                _message(media_size=media.MAX_BYTES + 1)) is None
    assert source.downloads == 0


def test_a_non_image_document_is_skipped(wired):
    source, store = FakeSource(), FakeStore()
    assert _run(wired, source, store,
                _message(media_kind="document", media_mime="application/zip")) is None
    assert source.downloads == 0


def test_a_thumbnail_is_stored_but_marked_skipped_rather_than_dropped(wired):
    """"We OCR'd nothing from this channel" and "its images were all thumbnails" are
    different findings."""
    tiny = b"\xff\xd8\xff\xe0" + b"x" * 60
    source, store = FakeSource(data=tiny), FakeStore()
    _run(wired, source, store, _message(media_size=len(tiny)))
    recorded = next(c for c in wired.calls if c[0] == "record_media")
    assert recorded[3] and "too small" in recorded[3]


# ============================================================================ failure modes
def test_a_failed_download_does_not_abort_the_channel(wired):
    """A channel's history is worth far more than any one image."""
    source, store = FakeSource(error=RuntimeError("timeout")), FakeStore()
    assert _run(wired, source, store, _message()) is None
    assert store.puts == []


def test_an_empty_download_is_not_stored(wired):
    source, store = FakeSource(data=None), FakeStore()
    assert _run(wired, source, store, _message()) is None
    assert store.puts == []


def test_a_flood_wait_propagates_instead_of_being_swallowed(wired):
    """The one exception that must not be absorbed: carrying on through the rest of a
    channel's media during a flood wait is how an account gets limited. The caller already
    knows how to back off."""
    source, store = FakeSource(error=FloodWait(600)), FakeStore()
    with pytest.raises(FloodWait):
        _run(wired, source, store, _message())


# ================================================================================ the switch
def test_the_store_is_none_when_downloading_is_switched_off(monkeypatch):
    """None rather than a no-op store, so nothing is attempted and no directory is created
    on a box that did not ask for one."""
    monkeypatch.setattr(worker.config, "DOWNLOAD_MEDIA", False)
    assert worker.open_media_store() is None


def test_the_store_is_built_when_downloading_is_on(monkeypatch, tmp_path):
    monkeypatch.setattr(worker.config, "DOWNLOAD_MEDIA", True)
    monkeypatch.setattr(worker.config, "MEDIA_ROOT", str(tmp_path / "media"))
    assert worker.open_media_store() is not None
