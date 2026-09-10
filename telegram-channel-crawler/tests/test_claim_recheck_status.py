"""A RECHECK_STATUS task has to be claimable, which it was not.

The "check it is still up" button on the Investigation page created the row, the worker had a
`recheck_status` handler wired at both dispatch sites, and `claim_next_task` had branches for
FETCH_HISTORY, JOIN_CHANNEL and RESOLVE_ENTITY and none for RECHECK_STATUS. So no account could
ever claim one. Three analysts pressed the button and their tasks sat PENDING for over a day
with no assignment, no error and no reason; queue-wide the count was 3 PENDING and 0 DONE,
ever.

Runs against a real Postgres in a rolled-back transaction, because the rule under test is the
claim query itself and a fake would only re-state it.
"""

import pytest

from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection

CHANNEL = -9101
OTHER = -9102
ACCOUNT = -9103


@pytest.fixture
def conn():
    """A rolled-back transaction holding everything these tests need, including the account.

    Self-contained on purpose. `tests/test_db.py` rebinds `config.DB_DSN` at module import, so
    once it has been imported every later test in the same process talks to
    `telegram_crawler_test` instead of the real database — and that one has its `accounts` table
    truncated between tests. A fixture that assumed "account 1 exists" therefore passed alone
    and failed in the suite, which is a property of the run order rather than of the code.
    """
    with run_connection(DEFAULT_RUN) as connection:
        connection.autocommit = False
        with connection.cursor() as cur:
            cur.execute("""
                INSERT INTO accounts (account_id, name, session_file, is_active)
                VALUES (%s, 'recheck-fixture', 'recheck_fixture.session', TRUE)
                ON CONFLICT (account_id) DO NOTHING""", (ACCOUNT,))
            cur.execute("""
                INSERT INTO channels (channel_id, username, title, status)
                VALUES (%s, 'recheck_fixture', 'Recheck Fixture', 'DONE'),
                       (%s, 'recheck_other',   'No Access Here',  'DONE')
                ON CONFLICT (channel_id) DO NOTHING""", (CHANNEL, OTHER))
            # The fixture account can read the first channel and not the second.
            cur.execute("""
                INSERT INTO channel_access (channel_id, account_id, capability)
                VALUES (%s, %s, 'READABLE')
                ON CONFLICT DO NOTHING""", (CHANNEL, ACCOUNT))
        yield connection
        connection.rollback()


def queue(conn, channel_id, target_identifier=None, origin=30):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO crawl_tasks (channel_id, target_identifier, task_type, status,
                                     priority, origin, created_at, params)
            VALUES (%s, %s, 'RECHECK_STATUS', 'PENDING', 0, %s, NOW(), '{}'::jsonb)
            RETURNING task_id""", (channel_id, target_identifier, origin))
        return cur.fetchone()[0]


def claim_ids(conn, account_id, **kwargs):
    """Claim repeatedly until the queue stops offering, returning the task ids seen."""
    seen = []
    for _ in range(4):
        got = CrawlTaskRepository(conn).claim_next_task(account_id, **kwargs)
        if not got:
            break
        seen.append(got[0])
    return seen


def test_a_status_check_can_be_claimed_by_an_account_that_can_read_the_channel(conn):
    """The bug, directly: before the clause existed this returned nothing, forever."""
    task_id = queue(conn, CHANNEL)
    assert task_id in claim_ids(conn, ACCOUNT, allow_resolve=True, allow_invite=True)


def test_a_status_check_on_a_channel_the_account_cannot_read_is_not_offered(conn):
    """`recheck_status` falls back to `get_entity(channel_id)`, which needs this account's own
    access_hash. Offering it would produce a task that fails on every attempt."""
    task_id = queue(conn, OTHER)
    assert task_id not in claim_ids(conn, ACCOUNT, allow_resolve=True, allow_invite=True)


def test_a_status_check_by_username_needs_the_resolve_budget(conn):
    """With a target_identifier the handler makes a ResolveUsername — the same call the resolve
    budget exists to pace — so it waits for that budget like any other."""
    task_id = queue(conn, OTHER, target_identifier="recheck_other")
    assert task_id not in claim_ids(conn, ACCOUNT, allow_resolve=False, allow_invite=False)
    assert task_id in claim_ids(conn, ACCOUNT, allow_resolve=True, allow_invite=True)


def test_a_status_check_outranks_the_resolve_backlog(conn):
    """One call against a channel already known, created only by a person pressing a button.
    Ranked with a discovered resolve it would queue behind thousands of them.

    Asserts the *type* that comes back rather than a specific id: this runs against the live
    dataset, which has its own analyst-requested status checks queued at the same origin and
    created earlier, so they legitimately win the `created_at ASC` tiebreak. Pinning an id here
    would be a test of what the queue happens to hold today.
    """
    queue(conn, CHANNEL)
    first = CrawlTaskRepository(conn).claim_next_task(ACCOUNT, allow_resolve=True, allow_invite=True)
    assert first is not None
    assert first[3] == "RECHECK_STATUS", (
        f"a discovered resolve outranked an analyst's status check: {first}")


# --------------------------------------------------- handing a claim back on shutdown
def test_release_claim_returns_a_claimed_task_to_the_queue(conn):
    """Stopping a worker used to strand its in-flight task for the whole six-hour lease.

    `release_abandoned_claims` cannot help sooner: it cannot tell a dead worker from one
    sitting in a flood wait, so it waits out the lease. A worker shutting down *can* tell, and
    hands the row back itself.
    """
    task_id = queue(conn, CHANNEL)
    assert CrawlTaskRepository(conn).claim_next_task(ACCOUNT, allow_resolve=True, allow_invite=True)
    with conn.cursor() as cur:
        cur.execute("UPDATE crawl_tasks SET status='CLAIMED', assigned_to=%s, started_at=NOW() "
                    "WHERE task_id=%s", (str(ACCOUNT), task_id))

    assert CrawlTaskRepository(conn).release_claim(task_id, reason="released on shutdown of fixture") is True
    with conn.cursor() as cur:
        cur.execute("""SELECT status, assigned_to, started_at, retry_count, last_error
                       FROM crawl_tasks WHERE task_id=%s""", (task_id,))
        status, assigned, started, retries, error = cur.fetchone()
    assert status == "PENDING"
    assert assigned is None and started is None
    # Not a failed attempt. Bumping it would make an operator restarting the console look like
    # a task that keeps killing its worker, which is what a real retry count has to mean.
    assert (retries or 0) == 0
    assert "shutdown" in (error or "")


def test_releasing_something_not_claimed_changes_nothing(conn):
    """Idempotent: a second shutdown, or a race with the lease sweeper, must be harmless."""
    task_id = queue(conn, CHANNEL)
    assert CrawlTaskRepository(conn).release_claim(task_id, reason="x") is False
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM crawl_tasks WHERE task_id=%s", (task_id,))
        assert cur.fetchone()[0] == "PENDING"
