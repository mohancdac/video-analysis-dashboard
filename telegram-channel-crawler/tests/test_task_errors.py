"""Why a task is not done.

`fail_task` used to record the status and nothing else, so all 338 FAILED rows in the live
queue said only that they had failed. The reason existed once, in the worker's stdout, and
`journalctl` rolls. Both sibling queues already carried one — `crawl.seeds.last_error` and
`media.objects.last_error` — and this is the same question the Seeds page answers under
"Why": most failures here are *ordinary outcomes* (a dead handle, an expired invite, an
identifier that was never a channel) and the crawl is right to abandon them. A list that
cannot separate those from a flood wait or a bug is a list nobody can act on.

The properties worth pinning are about the column never being silently empty and never
silently stale, which are the two ways a reason column stops being worth reading.

The database round trips need `TEST_DB_DSN`; the rest need nothing.
"""

import inspect
import re

import psycopg2
import pytest

from crawler.adapters.persistence.postgres.crawl_task_repository import TASK_ERROR_MAX
from crawler.adapters.persistence.postgres.schema import TASK_ERROR_DDL
from crawler.adapters.persistence.postgres.schema import ensure_task_error
from crawler.adapters.persistence.postgres.schema import MIGRATIONS
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.presentation.cli import crawl_worker as worker
from crawler.domain.errors import error_reason
from crawler.adapters.persistence.postgres.schema import init_db



# ================================================================ the reason itself
class Bare(Exception):
    """An exception whose message is empty — the case that would store a blank."""


def test_an_exception_with_no_message_still_produces_a_reason():
    """`ChannelInvalidError()` and friends stringify to nothing useful. Storing that puts a
    blank in the column whose entire purpose is not to be blank, and a blank is exactly what
    the old behaviour already gave."""
    assert error_reason(Bare()) == "Bare"


def test_the_class_is_named_alongside_the_message():
    """"Could not find the input entity" says what happened; `ChannelInvalidError` says which
    of several things it was, and is what a reader greps for."""
    reason = error_reason(ValueError("could not find the input entity"))
    assert reason == "ValueError: could not find the input entity"


def test_the_class_is_not_repeated_when_the_message_is_already_it():
    assert error_reason(Bare("Bare")) == "Bare"


def test_a_reason_is_one_line():
    """The queue is read in a table, where an embedded newline turns one row into something
    that renders as several. Telethon's RPC errors are routinely multi-line."""
    reason = error_reason(
        ValueError("Could not find the input entity for\n  PeerChannel(1234)\n\n(caused by "
                   "GetChannelsRequest)"))
    assert "\n" not in reason
    assert reason.startswith("ValueError: Could not find the input entity for PeerChannel")


def test_the_length_cap_lives_in_fail_task_not_at_the_call_sites():
    """A limit every caller has to remember is a limit that eventually gets forgotten by the
    one caller handling an unexpected exception — which is the caller most likely to be
    holding something enormous."""
    assert TASK_ERROR_MAX > 0
    assert "[:TASK_ERROR_MAX]" in inspect.getsource(CrawlTaskRepository.fail_task)


# ====================================================== every failure path records one
def test_no_failure_path_in_the_worker_drops_the_reason():
    """The regression, stated as the thing that must not come back. A new `except` block that
    calls `fail_task` without a reason reintroduces exactly the blank column this replaces,
    and nothing else in the system would notice."""
    source = inspect.getsource(worker)
    calls = re.findall(r"db\.fail_task\((?:[^()]|\([^()]*\))*\)", source)
    assert calls, "expected the worker to fail tasks somewhere"
    for call in calls:
        assert "reason=" in call, call


def test_both_dispositions_are_covered():
    """Retryable failures matter more than permanent ones here, not less: a task that keeps
    failing and going back to PENDING never reaches the FAILED count, so without a reason it
    sits in the pending total looking like ordinary work."""
    source = inspect.getsource(worker)
    for retry in ("retry=False", "retry=True"):
        assert re.search(rf"db\.fail_task\([^)]*{retry}[^)]*reason=", source, re.S), retry


# ============================================================ never stale, never a lie
def test_finishing_a_task_clears_the_reason():
    """`last_error` means "why this task is not done". A DONE row still carrying one reads as
    failed to anyone scanning the queue, and how many attempts it took is a different question
    that `retry_count` keeps answering."""
    source = inspect.getsource(CrawlTaskRepository.complete_task)
    assert "last_error = NULL" in source and "last_error_at = NULL" in source


def test_requeueing_everything_failed_clears_the_reason_with_the_attempt_count():
    """`TaskQueueRepository.retry_failed` resets `retry_count` to 0. Keeping the message would
    leave a PENDING task asserting both that it failed and that it has never been tried.

    Aimed at the repository, which is the only implementation. A second copy
    copy until 2026-08-10 — unguarded, and on a run-less connection — and this test used to
    check that copy and the repository separately, to catch them disagreeing. Deleting the
    copy removes the way they could disagree, so one assertion is now the whole property.
    """
    from crawler.adapters.persistence.postgres.task_queue_repository import TaskQueueRepository
    source = inspect.getsource(TaskQueueRepository.retry_failed)
    assert "retry_count = 0" in source and "last_error = NULL" in source


def test_the_queue_admin_operations_go_through_the_guarded_use_case():
    """Both are destructive. `clear_pending` deletes 3,242 rows today, and the discovery that
    produced those targets is not replayed. The permission check lives in the use case, so a
    second entry point that reaches the repository directly is a way around it."""
    from crawler.application import queue_admin_use_case as queue_admin
    for name in ("retry_failed_tasks", "clear_pending_queue"):
        source = inspect.getsource(getattr(queue_admin, name))
        assert "require(" in source.split("\n")[3] or "require(" in source, name


def test_a_failure_with_no_reason_does_not_erase_the_one_already_there():
    """`fail_task(reason=None)` is still legal — the flat module has callers outside the
    worker. Overwriting a recorded reason with a blank would make the column *worse* than
    absent, because it would look like the task failed for no reason anybody wrote down."""
    assert "COALESCE(%s, last_error)" in inspect.getsource(CrawlTaskRepository.fail_task)


def test_the_timestamp_is_separate_from_finished_at():
    """A retryable failure puts the task back to PENDING and leaves `finished_at` NULL. With
    no clock of its own there is no way to tell a task that failed an hour ago from one that
    failed in July, which is the difference between "watch this" and "ignore this"."""
    assert "last_error_at" in TASK_ERROR_DDL
    assert "last_error_at = NOW()" in inspect.getsource(CrawlTaskRepository.fail_task)


def test_the_console_can_add_the_columns_without_waiting_for_a_worker():
    """Only a worker calls `init_db`, and the Control Center reads these every rerun."""
    assert "TASK_ERROR_DDL" in inspect.getsource(ensure_task_error)
    assert TASK_ERROR_DDL in MIGRATIONS


# ==================================================================== round trip, live

@pytest.fixture(scope="module", autouse=True)
def _test_database(use_test_database):
    """This module's DSN, reverted on the way out. See tests/conftest.py -- it used to be
    assigned at import, which leaked to every test collected afterwards."""

@pytest.fixture(scope="module", autouse=True)
def database():
    try:
        with run_connection(DEFAULT_RUN) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP TABLE IF EXISTS crawl_tasks CASCADE")
        init_db(drop_first=False)
    except psycopg2.OperationalError:
        pytest.skip("Test database not available.")


def _task(conn):
    CrawlTaskRepository(conn).create_task(None, "RESOLVE_ENTITY", target_identifier="somechannel")
    with conn.cursor() as cur:
        cur.execute("SELECT max(task_id) FROM crawl_tasks")
        return cur.fetchone()[0]


def _row(conn, task_id):
    with conn.cursor() as cur:
        cur.execute("""SELECT status, retry_count, last_error, last_error_at
                         FROM crawl_tasks WHERE task_id = %s""", (task_id,))
        return cur.fetchone()


def test_a_permanent_failure_keeps_its_reason_and_its_time():
    with run_connection(DEFAULT_RUN) as conn:
        task_id = _task(conn)
        CrawlTaskRepository(conn).fail_task(task_id, retry=False, reason="ChannelInvalidError")
        status, _tries, reason, at = _row(conn, task_id)
        assert status == "FAILED"
        assert reason == "ChannelInvalidError"
        assert at is not None


def test_a_retryable_failure_goes_back_to_pending_carrying_why():
    """The case the FAILED count cannot show. A task bouncing off a flood wait is in the
    pending total, indistinguishable from work that has never been tried."""
    with run_connection(DEFAULT_RUN) as conn:
        task_id = _task(conn)
        CrawlTaskRepository(conn).fail_task(task_id, retry=True, reason="FloodWait: 3600s")
        status, tries, reason, at = _row(conn, task_id)
        assert (status, tries) == ("PENDING", 1)
        assert reason == "FloodWait: 3600s"
        assert at is not None


def test_succeeding_afterwards_leaves_no_trace_of_the_failure():
    with run_connection(DEFAULT_RUN) as conn:
        task_id = _task(conn)
        CrawlTaskRepository(conn).fail_task(task_id, retry=True, reason="FloodWait: 30s")
        CrawlTaskRepository(conn).complete_task(task_id)
        status, tries, reason, at = _row(conn, task_id)
        assert status == "DONE"
        assert (reason, at) == (None, None)
        assert tries == 1, "how many attempts it took is a different question"


def test_an_overlong_reason_is_truncated_rather_than_refused():
    """An unexpected exception can carry anything. Refusing the write would lose the failure
    itself, which is worse than losing the tail of its message."""
    with run_connection(DEFAULT_RUN) as conn:
        task_id = _task(conn)
        CrawlTaskRepository(conn).fail_task(task_id, retry=False, reason="x" * 5000)
        _status, _tries, reason, _at = _row(conn, task_id)
        assert len(reason) == TASK_ERROR_MAX


def test_a_blank_reason_is_stored_as_absent_not_as_an_empty_string():
    """`""` in the column renders as a blank cell that looks identical to a recorded reason
    somebody left empty. NULL is the honest representation of "nobody wrote one"."""
    with run_connection(DEFAULT_RUN) as conn:
        task_id = _task(conn)
        CrawlTaskRepository(conn).fail_task(task_id, retry=False, reason="   ")
        assert _row(conn, task_id)[2] is None
