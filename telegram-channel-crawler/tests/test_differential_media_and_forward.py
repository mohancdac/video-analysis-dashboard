"""Recorded shapes of `store_message_media` and `handle_forward_source`.

The two steps `fetch_history` injects as bound callables, pinned before they move into
`crawler.application` for the same reason the loop was: each is a branch table whose paths
write different sequences, and neither had a pin.

`media.identify` runs for real, so the recorded content hash is the domain's own answer
rather than a fixture's guess. Recorded at the repository boundary — see
`differential.recording_class`.

    UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_differential_media_and_forward.py
"""

import asyncio
import json
import os
import zlib
from datetime import datetime

import pytest
from telethon.tl.types import Channel as TelethonChannel

import config
from crawler.adapters.llm import name_gate
from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from crawler.domain.entities.message import RawMessage
from crawler.domain.errors import FloodWait
from crawler.domain.policy import media as media_policy
from tests.differential import CallLog, RecordingConn, recording_class

GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden")


def _png(width=64, height=64):
    """A real 1-colour PNG, so `media.identify` sniffs a real format and a stable hash."""
    def chunk(tag, payload):
        body = tag + payload
        return (len(payload).to_bytes(4, "big") + body
                + zlib.crc32(body).to_bytes(4, "big"))

    ihdr = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 2, 0, 0, 0])
    raw = b"".join(b"\x00" + b"\x7f\x7f\x7f" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


IMAGE = _png()


def message(*, file_id=9001, size=None, mime="image/jpeg", name="", kind="photo", grouped=None):
    return RawMessage(
        message_id=2028, date=datetime(2026, 8, 1), text="", link_urls=(),
        has_media=True, media_kind=kind, media_size=size if size is not None else len(IMAGE),
        media_mime=mime, media_file_id=file_id, media_file_name=name,
        grouped_id=grouped, raw={}, provider_handle=object())


# ------------------------------------------------------------------------------- the fakes
class Source:
    """A MessageSource that answers `download_media` with whatever it was given."""

    def __init__(self, answer):
        self._answer = answer

    async def download_media(self, msg, *, max_bytes=None):
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self._answer


class Store:
    """The real domain identification, none of the filesystem."""

    def put(self, data):
        return media_policy.identify(data)


# ----------------------------------------------------------------- store_message_media
#: (name, message, what the transfer answers, the hash already known for this file id)
MEDIA_BRANCHES = [
    ("stored", message(), IMAGE, None),
    ("reused_known_file_id", message(), IMAGE, "a" * 64),
    ("refused_by_policy", message(kind="document", mime="video/mp4", size=90_000_000),
     IMAGE, None),
    ("transfer_returned_nothing", message(), None, None),
    ("transfer_failed", message(), RuntimeError("connection reset"), None),
    ("album_sibling", message(grouped=5150), IMAGE, None),
]


def record_media(monkeypatch, msg, answer, known):
    log = CallLog()
    monkeypatch.setattr(config, "DOWNLOAD_VIDEO", False)
    monkeypatch.setattr(config, "DOWNLOAD_APK", False)
    returns = {"CrawlHistoryRepository.sha_for_file_id": lambda *a, **k: known}
    with recording_class(log, CrawlHistoryRepository, returns=returns):
        asyncio.run(worker.store_message_media(
            RecordingConn(log), Source(answer), msg, 555, Store(), run="default"))
    return log


@pytest.mark.parametrize("name,msg,answer,known", MEDIA_BRANCHES,
                         ids=[b[0] for b in MEDIA_BRANCHES])
def test_each_media_branch_matches_its_golden(monkeypatch, name, msg, answer, known):
    log = record_media(monkeypatch, msg, answer, known)
    path = os.path.join(GOLDEN_DIR, f"store_media.{name}.json")
    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return
    diff = log.diff(CallLog.load(path))
    assert not diff, f"store_message_media/{name} changed:\n\n" + "\n".join(diff[:20])


def test_a_flood_wait_during_a_transfer_is_not_swallowed(monkeypatch):
    """The one failure worth abandoning the channel for.

    Everything else here is best-effort — a history is worth more than any one image — but
    pressing on through a flood wait spends the account's remaining budget earning a longer
    one. It has to leave, not become a None the loop reads as an empty attachment.
    """
    log = CallLog()
    monkeypatch.setattr(config, "DOWNLOAD_VIDEO", False)
    monkeypatch.setattr(config, "DOWNLOAD_APK", False)
    with recording_class(log, CrawlHistoryRepository, returns={
            "CrawlHistoryRepository.sha_for_file_id": lambda *a, **k: None}):
        with pytest.raises(FloodWait):
            asyncio.run(worker.store_message_media(
                RecordingConn(log), Source(FloodWait(42)), message(), 555, Store(),
                run="default"))


# ---------------------------------------------------------------- handle_forward_source
def source_channel(*, channel_id=777001, username="vipbook", title="VIP Book",
                   access_hash=555444333):
    """What `message.forward.get_chat()` answers with.

    A **real** `telethon.tl.types.Channel`, not a stand-in: `handle_forward_source` gates on
    `isinstance(source, (Channel, Chat))`, so a duck-typed fake is rejected before any branch
    is reached and every scenario collapses to the same early return. That is what the
    partition assertion caught here.
    """
    return TelethonChannel(id=channel_id, title=title, photo=None, date=None,
                           broadcast=True, username=username, access_hash=access_hash,
                           restricted=False, restriction_reason=[])


class Forward:
    def __init__(self, answer):
        self._answer = answer

    async def get_chat(self):
        if isinstance(self._answer, BaseException):
            raise self._answer
        return self._answer


class Handle:
    def __init__(self, answer):
        self.forward = Forward(answer)


#: (name, what get_chat answers, whether the channel still needs a fetch, name-gate verdict)
FORWARD_BRANCHES = [
    ("queued_with_access_hash", source_channel(), True, True),
    ("resolve_queued_without_hash", source_channel(access_hash=None), True, True),
    ("skipped_off_niche", source_channel(), True, False),
    ("already_has_what_it_needs", source_channel(), False, True),
    ("get_chat_failed", RuntimeError("CHANNEL_PRIVATE"), True, True),
    ("not_a_channel", object(), True, True),
]


def record_forward(monkeypatch, answer, needs_fetch, niche):
    log = CallLog()
    monkeypatch.setattr(name_gate, "matches_niche", lambda title, description: niche)
    msg = RawMessage(message_id=7, date=datetime(2026, 8, 1), raw={},
                     provider_handle=Handle(answer))
    returns = {"CrawlHistoryRepository.channel_needs_fetch": lambda *a, **k: needs_fetch}
    with recording_class(log, CrawlHistoryRepository, returns=returns):
        asyncio.run(worker.handle_forward_source(
            object(), RecordingConn(log), msg, 777001, 4))
    return log


@pytest.mark.parametrize("name,answer,needs,niche", FORWARD_BRANCHES,
                         ids=[b[0] for b in FORWARD_BRANCHES])
def test_each_forward_branch_matches_its_golden(monkeypatch, name, answer, needs, niche):
    log = record_forward(monkeypatch, answer, needs, niche)
    path = os.path.join(GOLDEN_DIR, f"forward_source.{name}.json")
    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(path)
        return
    diff = log.diff(CallLog.load(path))
    assert not diff, f"handle_forward_source/{name} changed:\n\n" + "\n".join(diff[:20])


#: Branches that write **identical** database sequences, grouped. Pinned as a partition
#: rather than asserted all-distinct, because one collision here is real and worth stating:
#: a transfer that failed and a transfer that returned nothing record exactly the same thing,
#: differing only in a printed line. Whether that is right is a separate question from whether
#: it changed — a failed download and an empty one are arguably different findings, and the
#: database cannot currently tell them apart. Recording it as an expected group keeps the fact
#: visible instead of quietly excluded, and fails if a future change splits or merges a group.
EXPECTED_GROUPS = {
    "store_media": [
        {"stored"}, {"album_sibling"}, {"reused_known_file_id"}, {"refused_by_policy"},
        {"transfer_failed", "transfer_returned_nothing"},
    ],
    "forward_source": [
        {"queued_with_access_hash"}, {"resolve_queued_without_hash"}, {"skipped_off_niche"},
        {"already_has_what_it_needs", "get_chat_failed", "not_a_channel"},
    ],
}


def test_the_branches_partition_the_way_they_are_expected_to(monkeypatch):
    """Which branches are database-indistinguishable, pinned exactly.

    Compared on arguments, not names — two branches can call the same functions and differ
    only in what they pass, which is the distinction the whole harness exists to keep.
    """
    for label, recorder, branches in (
            ("store_media", record_media, MEDIA_BRANCHES),
            ("forward_source", record_forward, FORWARD_BRANCHES)):
        groups = {}
        for name, *args in branches:
            recorded = json.dumps(recorder(monkeypatch, *args).calls, sort_keys=True)
            groups.setdefault(recorded, set()).add(name)
        found = sorted(groups.values(), key=lambda g: sorted(g))
        expected = sorted(EXPECTED_GROUPS[label], key=lambda g: sorted(g))
        assert found == expected, (
            f"{label} branches no longer group as expected.\n"
            f"  expected: {expected}\n  got:      {found}")
