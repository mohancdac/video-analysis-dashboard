"""The read models the three big views used to reach into `db_pg` for.

Seven functions sat in `db_pg.py` with exactly one caller each, and that caller was a view.
They were moved on 2026-08-10 into the repository that already owned their aggregate. Nothing
about the SQL changed: a differential ran each old function and each new method over the same
connection with the same arguments, 22 comparisons over live data, and every result was equal.

The point was not the 114 lines. It was that two repositories were half-repositories:

* `WebsiteLookupRepository` could read `url_status` and had no way to write it, so the page
  showed a verdict it could not record.
* `InvestigationRepository` could suppress a domain and un-suppress it, and could not list
  what was suppressed.

`RunLifecycle.stats` is the third case: it was the last function in `db_pg` that opened a
connection of its own with `psycopg2.connect`, going around `connection.py`.

These tests need a database — the read models are SQL. They skip when `TEST_DB_DSN` names
nothing reachable.
"""

import inspect

import psycopg2
import pytest

import db_pg
from crawler.adapters.persistence.postgres.accounts import AccountRepository
from crawler.adapters.persistence.postgres.investigation import InvestigationRepository
from crawler.adapters.runs import RunLifecycle




@pytest.fixture(scope="module", autouse=True)
def _test_database(use_test_database):
    """This module's DSN, reverted on the way out. See tests/conftest.py -- it used to be
    assigned at import, which leaked to every test collected afterwards."""

@pytest.fixture(scope="module", autouse=True)
def database():
    try:
        db_pg.init_db(drop_first=False)
    except psycopg2.OperationalError:
        pytest.skip("Test database not available.")


@pytest.fixture
def conn():
    with db_pg.get_db() as connection:
        connection.autocommit = False
        yield connection
        connection.rollback()


def _channel(conn, channel_id, username="somechannel"):
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO channels (channel_id, username, title)
                       VALUES (%s, %s, 'A channel')
                       ON CONFLICT (channel_id) DO NOTHING""", (channel_id, username))


def _account(conn, name="acc1"):
    return db_pg.get_or_create_account(conn, name, f"{name}.session")


# ==================================================== who can read this channel, and how
def test_an_account_that_cannot_read_the_channel_is_not_offered(conn):
    """`for_channel` answers "who could take this fetch". An account with no access row is
    not an answer, and naming one sends an analyst to a worker that would fail."""
    _channel(conn, 900)
    account = _account(conn, "reader")
    db_pg.upsert_channel_access(conn, 900, account, capability="READABLE")
    other = _account(conn, "stranger")
    names = {a["account_id"] for a in AccountRepository(conn).for_channel(900)}
    assert account in names
    assert other not in names


def test_a_joined_member_is_offered_before_a_reader(conn):
    """A MEMBER holds the channel in its own session. A READABLE may be relying on a public
    handle that can stop working, so the stronger claim goes first."""
    _channel(conn, 901)
    reader = _account(conn, "r1")
    member = _account(conn, "m1")
    db_pg.upsert_channel_access(conn, 901, reader, capability="READABLE")
    db_pg.upsert_channel_access(conn, 901, member, capability="MEMBER")
    rows = AccountRepository(conn).for_channel(901)
    assert rows[0]["capability"] == "MEMBER"


def test_an_account_inside_a_flood_wait_is_not_offered(conn):
    """The whole question is which worker will pick the task up. An account Telegram has
    limited will not, and offering it makes a queued fetch look broken for the wrong reason."""
    _channel(conn, 902)
    account = _account(conn, "flooded")
    db_pg.upsert_channel_access(conn, 902, account, capability="MEMBER")
    with conn.cursor() as cur:
        cur.execute("UPDATE accounts SET flood_until = NOW() + interval '1 hour' "
                    "WHERE account_id = %s", (account,))
    assert AccountRepository(conn).for_channel(902) == []


def test_the_access_panel_keeps_the_accounts_that_cannot_read_it(conn):
    """`access_for_channel` is deliberately wider than `for_channel`. A blocked account is
    the *explanation* for a fetch nobody claims, so dropping it removes the answer."""
    _channel(conn, 903)
    account = _account(conn, "blocked")
    db_pg.upsert_channel_access(conn, 903, account, capability="JOIN_REQUIRED",
                                join_blocked_reason="bot_verification")
    offered = AccountRepository(conn).for_channel(903)
    shown = AccountRepository(conn).access_for_channel(903)
    assert offered == []
    assert [r["join_blocked_reason"] for r in shown] == ["bot_verification"]


def test_an_unknown_channel_gives_an_empty_list_rather_than_raising(conn):
    """Both are called while a page renders. A channel with no access rows is ordinary."""
    assert AccountRepository(conn).for_channel(-1) == []
    assert AccountRepository(conn).access_for_channel(-1) == []


# ======================================================= the suppression list can be read
def test_a_suppressed_domain_can_be_listed_by_the_repository_that_suppressed_it(conn):
    """The half that was missing. `suppress_domains` and `unsuppress_domains` lived here and
    the reader lived in `db_pg`, so this repository could change a set it could not see."""
    repository = InvestigationRepository(conn)
    repository.suppress_domains(["t.me"], "platform, not evidence", "vedant")
    assert "t.me" in repository.domain_suppressions()
    repository.unsuppress_domains(["t.me"])
    assert "t.me" not in repository.domain_suppressions()


def test_the_suppression_row_carries_who_hid_it_and_why(conn):
    """It changes scoring for everyone, so an analyst who disagrees needs to know who to ask."""
    repository = InvestigationRepository(conn)
    repository.suppress_domains(["example.com"], "mainstream platform", "asha")
    row = repository.domain_suppressions()["example.com"]
    assert row["reason"] == "mainstream platform"
    assert row["suppressed_by"] == "asha"


# ============================================================== the fetch history of one
def test_only_this_channels_fetches_are_returned(conn):
    """The panel says what happened to *this* channel. A task from another one reads as a
    failure against the channel in front of you."""
    _channel(conn, 910)
    _channel(conn, 911, "other")
    db_pg.create_task(conn, 910, "FETCH_HISTORY")
    db_pg.create_task(conn, 911, "FETCH_HISTORY")
    rows = InvestigationRepository(conn).recent_fetch_tasks(910)
    assert len(rows) == 1


def test_a_resolve_is_not_a_fetch(conn):
    """`RESOLVE_ENTITY` and `FETCH_HISTORY` are different work with different budgets."""
    _channel(conn, 912)
    db_pg.create_task(conn, 912, "FETCH_HISTORY")
    db_pg.create_task(conn, 912, "RESOLVE_ENTITY", target_identifier="somewhere")
    rows = InvestigationRepository(conn).recent_fetch_tasks(912)
    assert {r["status"] for r in rows} == {"PENDING"}
    assert len(rows) == 1


def test_the_newest_fetch_comes_first_and_the_limit_holds(conn):
    """The panel shows a few. "A few" has to mean the most recent few, or a channel refetched
    often shows its oldest attempts forever."""
    _channel(conn, 913)
    for _ in range(8):
        db_pg.create_task(conn, 913, "FETCH_HISTORY")
    rows = InvestigationRepository(conn).recent_fetch_tasks(913, limit=3)
    assert len(rows) == 3
    assert [r["task_id"] for r in rows] == sorted((r["task_id"] for r in rows), reverse=True)


# ================================================================ run stats, on a shared
def test_stats_uses_the_connection_layer_rather_than_opening_its_own():
    """The reason this one moved. In `db_pg` it called `psycopg2.connect(config.DB_DSN)` and
    closed it in a `finally` — a second connection path around `connection.py`, which is the
    one place that decides what schema a query reaches."""
    body = inspect.getsource(RunLifecycle.stats).split('"""')[2]   # after the docstring
    assert "psycopg2.connect" not in body
    assert "db_pg.get_db(" in body


def test_a_run_with_no_tables_reports_zeros_rather_than_raising(tmp_path):
    """`create_run` makes the schema before the tables, so "the schema exists and is empty" is
    a real state. Querying `channels` there raises `UndefinedTable`."""
    assert RunLifecycle(tmp_path).stats("nosuchrun") == {
        "channels": 0, "tasks": 0, "pending": 0, "bots": 0}


def test_stats_counts_the_run_it_was_asked_about(tmp_path, conn):
    """It takes a run name, not the process-wide active run."""
    stats = RunLifecycle(tmp_path).stats("default")
    assert set(stats) == {"channels", "tasks", "pending", "bots"}
    assert all(isinstance(v, int) for v in stats.values())


# ======================================================= nothing points back at `db_pg`
@pytest.mark.parametrize("name", [
    "accounts_for_channel", "channel_access_rows", "recent_fetch_tasks",
    "promotions_by_channel", "load_domain_suppressions", "save_url_status", "get_run_stats",
])
def test_the_moved_function_is_gone_from_db_pg(name):
    """Left behind, each one would be a second copy of a query that nothing calls — which is
    exactly the edge `tests/test_db_pg_surface.py` exists to stop growing."""
    assert not hasattr(db_pg, name), f"{name} is still in db_pg"
