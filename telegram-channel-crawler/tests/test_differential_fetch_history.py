"""The recorded shape of one `fetch_history` pass, pinned to a golden file.

**This is the instrument, not a unit test.** It exists so the extraction of `fetch_history`
into a use case can be proved behaviour-preserving rather than asserted to be. Today it runs
against `worker.fetch_history`; when the loop moves to `crawler.application`, the same
scenario runs against the new entry point and the recorded sequence must be identical, call
for call and argument for argument.

CLAUDE.md's precedents are the model: 1542/1542 frontier decisions, a 45-call `fetch_history`
sequence, 251,019 messages across the run merge. A refactor of live crawl logic is not merged
here on a passing test suite alone.

**The extraction is real.** `extract_refs`, `extract_entities` and `detect_promotion_context`
run unpatched, so the golden captures what the domain actually produces flowing into the
writes — a change in an extractor that silently alters what gets stored shows up here. Only
the things that need a network, a disk or a live account are faked.

Regenerate deliberately, never reflexively:

    UPDATE_GOLDEN=1 .venv/bin/pytest tests/test_differential_fetch_history.py

A regenerated golden with an unexplained diff is the failure this file exists to prevent, so
the diff is printed in full on mismatch and belongs in the commit message that changes it.
"""

import asyncio
import json
import os
from datetime import datetime, timezone

import config
from crawler.presentation.cli import crawl_worker as worker
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from crawler.domain.policy import progress as progress_policy
from crawler.domain.entities.message import RawMessage
from tests.differential import CallLog, RecordingConn, recording_class

GOLDEN = os.path.join(os.path.dirname(__file__), "golden", "fetch_history.json")

#: Wall-clock time is the one genuinely volatile input to the pass: `progress.report` stamps
#: `at` from the clock, so two runs a second apart record differently and the golden would be
#: measuring the time of day. It is frozen through the `now` argument the policy already
#: exposes — the reason `domain/policy/` takes `now` as a parameter rather than reading it.
FROZEN_NOW = datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)


def message(message_id, *, text="", has_media=False, forward=None, grouped=None):
    return RawMessage(
        message_id=message_id, date=datetime(2026, 8, 1, 12, message_id), text=text,
        link_urls=("https://hidden-payout.example/ref=AbC",) if message_id == 1 else (),
        has_media=has_media, media_kind="photo" if has_media else "",
        media_size=2048 if has_media else None,
        media_mime="image/jpeg" if has_media else "",
        media_file_id=900 + message_id if has_media else None, media_file_name="",
        grouped_id=grouped, forwarded_from_channel_id=forward,
        raw={"id": message_id, "entities": []}, provider_handle=object())


#: One message per branch the loop can take. Every `db` call in `fetch_history` is reachable
#: from this list, which is what makes the golden a coverage statement and not just a sample.
SCENARIO = [
    message(1, text="Join t.me/mahadevbook now for the best odds"),        # link ref
    message(2, text="Withdraw via @rummypayoutbot instantly"),            # bot ref
    message(3, text="Pay to 9876543210@paytm on kingexch.com", has_media=True),
    message(4, text="forwarded promo", forward=777001),                   # forward edge
    message(5, text="This channel may be banned, backup channel @kingexch2"),
]

class FakeSource:
    def __init__(self, messages):
        self._messages = messages

    async def iter_messages(self, ref, limit, *, window=None):
        for msg in self._messages:
            yield msg


#: Answers for the reads the pass makes. Everything not named here records and returns None,
#: which is what the write path expects.
def _returns(params):
    """The reads the pass makes. Everything not named records and returns None.

    `access_hash`, `metadata` and `username` were raw `conn.cursor()` queries answered through
    `RecordingConn`; they are repository methods now, so they are stated here with the rest and
    the fixture no longer needs a SQL-matching fake.
    """
    return {
        "CrawlHistoryRepository.task_params": lambda *a, **k: params,
        "CrawlHistoryRepository.stop_requested": lambda *a, **k: False,
        "CrawlHistoryRepository.count_messages": lambda *a, **k: len(SCENARIO),
        "CrawlHistoryRepository.access_hash": lambda *a, **k: 123456789,
        "CrawlHistoryRepository.username": lambda *a, **k: None,
        # `is_broadcast` False so the pass reaches the admin fetch, which is gated on it.
        "CrawlHistoryRepository.metadata": lambda *a, **k: (
            "Mahadev Book Official", "mahadevbook", "India's #1 betting book",
            False, False, None, None),
    }


def record_pass(monkeypatch, params):
    """Drive one `fetch_history` and return the CallLog it produced.

    Recorded at the repository boundary — see `differential.recording_class`. What the use
    case asks its repositories to do is the durable contract; where the query lives is not.
    """
    log = CallLog()

    # Module-global: it dedups forward sources for the life of the process, so a second run in
    # the same session would record fewer calls than the first. Cleared, or the golden depends
    # on test ordering.
    worker._FWD_SOURCES_SEEN.clear()

    monkeypatch.setattr(worker, "TelethonMessageSource", lambda *a, **k: FakeSource(SCENARIO))
    monkeypatch.setattr(worker, "open_media_store", lambda: "<store>")
    report = progress_policy.report
    monkeypatch.setattr(progress_policy, "report",
                        lambda *a, **k: report(*a, **{**k, "now": FROZEN_NOW}))

    monkeypatch.setattr(config, "MESSAGES_PER_CHANNEL", 300)
    monkeypatch.setattr(config, "FETCH_FULL_CHANNEL", True)
    monkeypatch.setattr(config, "FETCH_ADMINS", True)

    # Faked because each needs a network, a disk or a live account. Recorded by name and
    # position, so the extraction still has to call them in the same order.
    async def media(conn, src, msg, channel_id, store, run=None):
        log.record("store_message_media", (channel_id, msg.message_id), {"run": run})

    async def forward_source(client, conn, msg, src_id, account_id):
        log.record("handle_forward_source", (src_id, account_id), {})

    async def full(client, conn, entity, channel_id, already):
        log.record("fetch_channel_full", (channel_id, already), {})
        return "India's #1 betting book"

    async def admins(client, conn, entity, channel_id):
        log.record("fetch_channel_admins", (channel_id,), {})

    monkeypatch.setattr(worker, "store_message_media", media)
    monkeypatch.setattr(worker, "handle_forward_source", forward_source)
    monkeypatch.setattr(worker, "fetch_channel_full", full)
    monkeypatch.setattr(worker, "fetch_channel_admins", admins)

    with recording_class(log, CrawlHistoryRepository, returns=_returns(params)):
        asyncio.run(worker.fetch_history(
            object(), RecordingConn(log), task_id=42, channel_id=555, account_id=4))
    return log


# ------------------------------------------------------------------------------- the pin
def test_the_recorded_pass_matches_the_golden_file(monkeypatch):
    log = record_pass(monkeypatch, {"limit": 300})

    if os.environ.get("UPDATE_GOLDEN"):
        log.dump(GOLDEN)
        return

    expected = CallLog.load(GOLDEN)
    diff = log.diff(expected)
    assert not diff, (
        f"fetch_history's database sequence changed ({len(diff)} of "
        f"{max(len(log.calls), len(expected))} positions):\n\n" + "\n".join(diff[:25]))


def test_the_recording_is_stable_across_runs(monkeypatch):
    """Two identical passes must record identically, or the golden is measuring noise.

    This passed by luck before the clock was frozen — both runs landed inside the same second,
    so the `at` stamp agreed and the volatility only appeared against a golden written earlier.
    A stability check that can pass by being fast is worth less than no check, so the frozen
    clock is what makes this assertion mean anything.
    """
    first = record_pass(monkeypatch, {"limit": 300})
    second = record_pass(monkeypatch, {"limit": 300})
    assert first.diff(second.calls) == []


def test_the_golden_holds_no_wall_clock_time(monkeypatch):
    """No recorded value may be a real timestamp from the machine that captured it.

    The guard on the failure above: a new volatile field would otherwise be frozen into the
    golden by whoever regenerated it, and would fail for everybody else.
    """
    stamps = {v for call in CallLog.load(GOLDEN)
              for v in json.dumps(call).split('"') if v.startswith("2026-")}
    for stamp in stamps:
        assert stamp.startswith(("2026-09-09T12:00", "2026-08-01T12:")), (
            f"{stamp} is neither the frozen clock nor a fixture message date")


def test_the_scenario_reaches_every_branch(monkeypatch):
    """The golden is only a proof of preservation for the paths it actually walks.

    Asserted rather than assumed: a scenario that quietly stopped covering the bot branch
    would keep passing while proving less, which is the way an approval test rots.
    """
    names = {n.split(".")[-1] for n in record_pass(monkeypatch, {"limit": 300}).names}
    for required in ("record_crawl_origin", "record_message", "record_raw",
                     "record_entities", "record_promotion", "record_bot",
                     "record_observation", "add_edge", "store_message_media",
                     "handle_forward_source", "fetch_channel_full", "fetch_channel_admins",
                     "set_status", "count_messages",
                     "record_classification", "record_progress", "access_hash"):
        assert required in names, f"the scenario no longer reaches {required}"
