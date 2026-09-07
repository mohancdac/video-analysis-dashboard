"""What a queue row may honestly say about how far it has got.

Three claims this module exists to refuse, each of which the obvious implementation makes by
accident: a bar with no denominator, "claimed" read as "running", and a last-known count left
on screen looking current after the worker has gone quiet.
"""

from datetime import datetime, timedelta, timezone

from crawler.domain.policy import progress as p

NOW = datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc)


def row(**kwargs):
    """A `crawl_tasks` row as the repository returns it."""
    base = {"status": "PENDING", "progress": None, "progress_at": None, "last_error": None}
    base.update(kwargs)
    return base


# ----------------------------------------------------------------- a bar needs a denominator
def test_a_fetch_with_a_total_reports_a_fraction():
    state = p.of(row(status="CLAIMED", progress={"stage": p.FETCHING, "done": 750,
                                                 "total": 3000}), now=NOW)
    assert state.fraction == 0.25


def test_a_resolve_reports_no_fraction_because_it_has_no_total():
    """A bar that fills to an invented 100% and sits there says the work finished."""
    state = p.of(row(status="CLAIMED", progress={"stage": p.RESOLVING}), now=NOW)
    assert state.fraction is None
    assert state.done is None


def test_a_count_without_a_total_reports_no_fraction_but_keeps_the_count():
    state = p.of(row(status="CLAIMED", progress={"stage": p.FETCHING, "done": 40}), now=NOW)
    assert state.fraction is None
    assert "40" in state.describe()


def test_a_finished_task_reads_as_complete_whatever_it_counted():
    state = p.of(row(status="DONE", progress={"stage": p.FETCHING, "done": 12, "total": 3000}),
                 now=NOW)
    assert state.fraction == 1.0


def test_a_fraction_cannot_exceed_one():
    """A window bounded by a date can return more than the count that was reserved for it."""
    state = p.of(row(status="CLAIMED", progress={"stage": p.FETCHING, "done": 4000,
                                                 "total": 3000}), now=NOW)
    assert state.fraction == 1.0


# ------------------------------------------------------------------ claimed is not running
def test_claimed_with_nothing_written_is_reported_as_claimed():
    """A worker sets a task CLAIMED before doing anything. A process that dies between the two
    leaves a row that would otherwise look busy forever."""
    assert p.of(row(status="CLAIMED"), now=NOW).stage == p.CLAIMED


def test_pending_is_queued():
    assert p.of(row(), now=NOW).stage == p.QUEUED


def test_a_finished_status_overrides_a_stale_stage():
    """A worker that dies mid-fetch leaves stage='fetching' on a row another worker has since
    failed. Reporting that as still reading is a lie the page could not detect."""
    state = p.of(row(status="FAILED", progress={"stage": p.FETCHING, "done": 900},
                     last_error="FloodWait: 1800s"), now=NOW)
    assert state.stage == p.FAILED
    assert state.is_finished


def test_a_failed_row_borrows_the_reason_already_recorded():
    """One fact, one home: `last_error` is truncated centrally, so the blob does not copy it."""
    state = p.of(row(status="FAILED", last_error="ChannelPrivate: needs a join"), now=NOW)
    assert "ChannelPrivate" in state.note


def test_an_unknown_status_falls_back_to_queued_rather_than_guessing():
    assert p.of(row(status="SOMETHING_NEW"), now=NOW).stage == p.QUEUED


# ------------------------------------------------------------------ silence is not progress
def test_a_fresh_report_is_not_stalled():
    state = p.of(row(status="CLAIMED", progress={"stage": p.FETCHING, "done": 10},
                     progress_at=NOW - timedelta(seconds=20)), now=NOW)
    assert not p.is_stalled(state, now=NOW)


def test_a_quiet_task_is_stalled():
    state = p.of(row(status="CLAIMED", progress={"stage": p.FETCHING, "done": 10},
                     progress_at=NOW - timedelta(seconds=p.STALE_AFTER_SECONDS + 1)), now=NOW)
    assert p.is_stalled(state, now=NOW)
    assert state.age_seconds > p.STALE_AFTER_SECONDS


def test_a_claimed_task_that_has_never_reported_is_stalled():
    assert p.is_stalled(p.of(row(status="CLAIMED"), now=NOW), now=NOW)


def test_a_task_waiting_in_the_queue_is_not_stalled():
    """Sitting PENDING behind three thousand others is ordinary, not stuck."""
    assert not p.is_stalled(p.of(row(), now=NOW), now=NOW)


def test_a_finished_task_is_never_stalled():
    old = NOW - timedelta(days=3)
    state = p.of(row(status="DONE", progress={"stage": p.DONE}, progress_at=old), now=NOW)
    assert not p.is_stalled(state, now=NOW)


# ------------------------------------------------------------------------- clocks and shapes
def test_a_naive_timestamp_is_read_as_server_local_time():
    """`progress_at` is a `timestamp without time zone` written by Postgres `NOW()`, which
    renders in the server's zone — IST on this box, not UTC.

    This test previously asserted the opposite, with the reasoning "everything that writes one
    writes UTC". That is false for every timestamp *column*: only the JSON blob's `at` is UTC,
    written by Python. Relabelling a naive column value as UTC moved it 5h30m into the future,
    and `age_seconds` clamps a negative age to zero — so a task whose last report was hours old
    read as having reported this instant and `is_stalled` could never fire. Two live fetches sat
    that way, showing "running for 0 s" while frozen for 155 minutes.

    Built from the local wall clock, which is what the database would have stored.
    """
    local_30s_ago = (NOW - timedelta(seconds=30)).astimezone().replace(tzinfo=None)
    state = p.of(row(status="CLAIMED", progress={"stage": p.FETCHING},
                     progress_at=local_30s_ago), now=NOW)
    assert 29 <= state.age_seconds <= 31


def test_the_blobs_own_timestamp_is_still_read_as_utc():
    """The other half of the convention: `at` inside the payload is an aware UTC ISO string a
    worker wrote, and must not be shifted by the server's zone."""
    state = p.of(row(status="CLAIMED",
                     progress={"stage": p.FETCHING,
                               "at": (NOW - timedelta(seconds=45)).isoformat()}), now=NOW)
    assert 44 <= state.age_seconds <= 46


def test_the_database_timestamp_wins_over_the_workers_own():
    """Staleness must not be measured by the machine that may have stopped."""
    state = p.of(row(status="CLAIMED",
                     progress={"stage": p.FETCHING, "at": "2020-01-01T00:00:00+00:00"},
                     progress_at=NOW - timedelta(seconds=5)), now=NOW)
    assert state.age_seconds < 10


def test_a_missing_progress_blob_is_not_an_error():
    assert p.of(row(status="CLAIMED", progress="not a dict"), now=NOW).stage == p.CLAIMED


def test_of_tolerates_no_row_at_all():
    assert p.of(None, now=NOW).stage == p.QUEUED


# ------------------------------------------------------------------------------- reporting
def test_report_produces_the_stored_shape():
    payload = p.report(p.FETCHING, done=25, total=500, note="4 with an attachment", now=NOW)
    assert payload["stage"] == p.FETCHING
    assert payload["done"] == 25 and payload["total"] == 500
    assert payload["at"].startswith("2026-08-11T12:00:00")


def test_report_refuses_a_stage_nobody_defined():
    assert p.report("inventing_things", now=NOW)["stage"] == p.QUEUED


def test_a_note_is_bounded_because_the_queue_is_not_a_log():
    assert len(p.report(p.FETCHING, note="x" * 5000, now=NOW)["note"]) == 200


def test_the_first_message_reports_immediately():
    """The opening batch pays for the connection and is the stretch somebody is watching."""
    assert p.should_report(1)


def test_reporting_is_throttled_after_that():
    assert not p.should_report(2)
    assert p.should_report(p.REPORT_EVERY_MESSAGES)
    assert p.should_report(p.REPORT_EVERY_MESSAGES * 2)


def test_a_three_thousand_message_fetch_writes_about_a_hundred_rows_not_three_thousand():
    writes = sum(1 for n in range(1, 3001) if p.should_report(n))
    assert writes < 200


# ------------------------------------------------------------------------------ the stages
def test_the_stage_order_puts_reading_after_resolving_and_joining():
    assert p.STAGES.index(p.RESOLVING) < p.STAGES.index(p.JOINING) < p.STAGES.index(p.FETCHING)


def test_every_stage_has_a_label_a_person_can_read():
    for stage in p.STAGES:
        assert p.STAGE_LABEL[stage] and not p.STAGE_LABEL[stage].islower()


def test_a_stage_outside_the_happy_path_has_no_index():
    assert p.of(row(status="FAILED"), now=NOW).index is None
