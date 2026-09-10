"""`find_channel` reuses a resolution the database already holds, and refuses an ambiguous one.

An invite hash is neither a username nor an alias, so every invite looked unknown and queued a
`RESOLVE_ENTITY` — which is `CheckChatInvite`, the most ban-prone call this system makes and
the trigger of every multi-hour flood wait in the logs, capped at `INVITE_CHECKS_PER_HOUR` (5)
against a 50/hour resolve budget. But the worker records what an invite opened, in
`observations.channel_id`. Measured on the live queue: 77 pending resolves were answerable from
stored data, 17 of them invite checks — 3.4 hours of the scarcest budget in the system.

The ambiguity guard cannot be exercised by the live dataset (no non-username identifier there
maps to two channels), which is exactly why it is tested here: attaching a fetch to the wrong
channel is a far worse failure than spending a resolve.

Runs against a real Postgres in a transaction that is rolled back, so nothing is written.
"""

import pytest

from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.adapters.persistence.postgres.investigation_repository import InvestigationRepository


@pytest.fixture
def repo():
    """A repository on a rolled-back transaction, with fixture rows visible only inside it."""
    with run_connection(DEFAULT_RUN) as conn:
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO channels (channel_id, username, title, status)
                VALUES (-9001, 'fixture_one', 'Fixture One', 'DONE'),
                       (-9002, NULL,          'Fixture Two', 'DONE')
                ON CONFLICT (channel_id) DO NOTHING""")
            # An invite hash resolved once, unambiguously -> the shortcut should fire.
            cur.execute("""
                INSERT INTO observations (identifier, type, channel_id)
                VALUES ('FixtureInviteAAAA', 'PRIVATE_INVITE', -9001)""")
            # A hash the history disagrees about -> the shortcut must NOT fire.
            cur.execute("""
                INSERT INTO observations (identifier, type, channel_id)
                VALUES ('FixtureAmbiguousB', 'PRIVATE_INVITE', -9001),
                       ('FixtureAmbiguousB', 'PRIVATE_INVITE', -9002)""")
            # Seen but never resolved -> still unknown.
            cur.execute("""
                INSERT INTO observations (identifier, type, channel_id)
                VALUES ('FixtureUnresolved', 'PRIVATE_INVITE', NULL)""")
        yield InvestigationRepository(conn)
        conn.rollback()


def test_an_invite_that_already_resolved_is_reused(repo):
    """The saving. No API call, and no invite-budget slot spent."""
    found = repo.find_channel(handle="FixtureInviteAAAA")
    assert found is not None
    assert found["channel_id"] == -9001


def test_an_invite_that_resolved_two_ways_is_not_guessed_at(repo):
    """Picking one would attach a fetch to the wrong channel. Asking Telegram is correct here,
    and the resolve still happens."""
    assert repo.find_channel(handle="FixtureAmbiguousB") is None


def test_an_invite_seen_but_never_resolved_is_still_unknown(repo):
    """`channel_id IS NULL` means nobody has ever opened it — there is nothing to reuse."""
    assert repo.find_channel(handle="FixtureUnresolved") is None


def test_a_username_still_wins_over_an_observation(repo):
    """The existing paths are untouched and still take precedence."""
    found = repo.find_channel(handle="fixture_one")
    assert found["channel_id"] == -9001
    assert repo.find_channel(handle="@fixture_one")["channel_id"] == -9001


def test_something_nothing_has_ever_seen_stays_unknown(repo):
    assert repo.find_channel(handle="fixture_never_seen_at_all") is None


def test_is_invite_reads_the_recorded_kind_not_the_string(repo):
    """A 16-character invite hash is sixteen alphanumerics starting with a letter, which is
    also exactly what a username looks like. Guessing would explain the wrong budget."""
    assert repo.is_invite("FixtureInviteAAAA") is True
    assert repo.is_invite("fixture_one") is False
    assert repo.is_invite(None) is False


# ------------------------------------------- the same rule, in the scheduler's own gate
# `find_channel` stops the *launch* path re-resolving a known invite. This is the other half:
# `create_resolve_task_if_new` is what the crawl calls for every reference it finds, and it
# checked channels.username, channel_aliases, resolved_non_channels and open tasks — never
# observations. Five hashes settled from stored data were re-created by the workers within
# minutes, so the backlog refilled as fast as it was cleared.
def test_the_scheduler_does_not_requeue_an_invite_it_already_resolved(repo):
    conn = repo._conn
    assert CrawlTaskRepository(conn).create_resolve_task_if_new("FixtureInviteAAAA") is False


def test_the_scheduler_still_queues_an_ambiguous_one(repo):
    """Two channels claim this hash. A resolve is the right way to settle that, so it runs."""
    conn = repo._conn
    assert CrawlTaskRepository(conn).create_resolve_task_if_new("FixtureAmbiguousB") is True


def test_the_scheduler_still_queues_something_never_resolved(repo):
    conn = repo._conn
    assert CrawlTaskRepository(conn).create_resolve_task_if_new("FixtureUnresolved") is True


def test_the_scheduler_still_skips_a_known_username(repo):
    """The pre-existing checks are untouched."""
    conn = repo._conn
    assert CrawlTaskRepository(conn).create_resolve_task_if_new("fixture_one") is False
