"""Unit tests for the PostgreSQL database layer."""

import psycopg2
import pytest
from crawler.adapters.persistence.postgres.account_repository import AccountRepository
from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.observation_repository import ObservationRepository
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.adapters.persistence.postgres.schema import init_db


@pytest.fixture(scope="module", autouse=True)
def setup_test_db(use_test_database):
    try:
        with run_connection(DEFAULT_RUN) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    DROP TABLE IF EXISTS crawl_tasks, channel_access, accounts, channel_aliases, observations, channels, raw_messages, edges, message_evidence, message_urls, message_domains, message_crypto_wallets, message_emails, message_phone_numbers, urls, domains, crypto_wallets, emails, phone_numbers CASCADE;
                """)
        init_db(drop_first=False)
    except psycopg2.OperationalError:
        pytest.skip("Test database telegram_crawler_test not found or accessible.")


@pytest.fixture(autouse=True)
def cleanup_db():
    yield
    with run_connection(DEFAULT_RUN) as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE crawl_tasks, channel_access, accounts, channel_aliases, observations, channels CASCADE;")

def test_atomic_claim_no_race():
    with run_connection(DEFAULT_RUN) as conn:
        account_id = AccountRepository(conn).get_or_create("test_acc", "test.session")
        CrawlTaskRepository(conn).create_task(123, "RESOLVE_ENTITY", priority=10)
        CrawlTaskRepository(conn).create_task(124, "RESOLVE_ENTITY", priority=5)
        
        # Test basic claim
        task = CrawlTaskRepository(conn).claim_next_task(account_id)
        assert task is not None
        task_id, channel_id, target_identifier, task_type, origin = task
        assert channel_id == 123
        
        task2 = CrawlTaskRepository(conn).claim_next_task(account_id)
        assert task2 is not None
        assert task2[1] == 124
        
        # No more tasks
        assert CrawlTaskRepository(conn).claim_next_task(account_id) is None

def test_upsert_channel_visibility():
    with run_connection(DEFAULT_RUN) as conn:
        ChannelRepository(conn).upsert(1, username="testuser", title="Test Channel", status="DISCOVERED", visibility="UNKNOWN")
        
        with conn.cursor() as cur:
            cur.execute("SELECT visibility FROM channels WHERE channel_id = 1")
            assert cur.fetchone()[0] == "UNKNOWN"
            
        # Update visibility
        ChannelRepository(conn).upsert(1, username="testuser", title="Test Channel", status="DISCOVERED", visibility="PUBLIC")
        with conn.cursor() as cur:
            cur.execute("SELECT visibility FROM channels WHERE channel_id = 1")
            assert cur.fetchone()[0] == "PUBLIC"

def test_observation_type_enum():
    with run_connection(DEFAULT_RUN) as conn:
        ObservationRepository(conn).record("PUBLIC_USERNAME", "testuser")
        ObservationRepository(conn).record("PRIVATE_INVITE", "joinchat/abc")
        
        with conn.cursor() as cur:
            cur.execute("SELECT type, identifier FROM observations ORDER BY type")
            rows = cur.fetchall()
            assert len(rows) == 2
            assert ("PRIVATE_INVITE", "joinchat/abc") in rows
            assert ("PUBLIC_USERNAME", "testuser") in rows

def test_channel_access_membership():
    with run_connection(DEFAULT_RUN) as conn:
        acc1 = AccountRepository(conn).get_or_create("acc1", "1.session")
        acc2 = AccountRepository(conn).get_or_create("acc2", "2.session")
        
        ChannelRepository(conn).upsert_access(100, acc1, 9999, capability="MEMBER", join_method="joined")
        ChannelRepository(conn).upsert_access(100, acc2, join_blocked_reason="bot_verification")
        
        with conn.cursor() as cur:
            cur.execute("SELECT account_id, capability, join_blocked_reason FROM channel_access WHERE channel_id = 100 ORDER BY account_id")
            rows = cur.fetchall()
            assert rows[0] == (acc1, "MEMBER", None)
            assert rows[1] == (acc2, "UNKNOWN", "bot_verification")

def test_task_lifecycle():
    with run_connection(DEFAULT_RUN) as conn:
        acc1 = AccountRepository(conn).get_or_create("acc1", "1.session")
        CrawlTaskRepository(conn).create_task(200, "RESOLVE_ENTITY")
        
        task = CrawlTaskRepository(conn).claim_next_task(acc1)
        task_id = task[0]
        
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM crawl_tasks WHERE task_id = %s", (task_id,))
            assert cur.fetchone()[0] == "CLAIMED"
            
        CrawlTaskRepository(conn).fail_task(task_id, retry=True)
        with conn.cursor() as cur:
            cur.execute("SELECT status, retry_count FROM crawl_tasks WHERE task_id = %s", (task_id,))
            row = cur.fetchone()
            assert row[0] == "PENDING"
            assert row[1] == 1
            
        task = CrawlTaskRepository(conn).claim_next_task(acc1)
        CrawlTaskRepository(conn).complete_task(task_id)
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM crawl_tasks WHERE task_id = %s", (task_id,))
            assert cur.fetchone()[0] == "DONE"


# ---------------------------------------------------------------- the seed registry SQL
def test_the_seed_registry_records_campaigns_without_duplicating_them():
    """Pins a bug that reached the console: `crawl.seeds.campaigns || %(campaign)s` left the
    parameter untyped, so Postgres could not tell appending an element from concatenating an
    array. It guessed array and failed on `malformed array literal: "default"` — and the page
    reported the whole registry as unavailable for one missing ::text cast.

    Exercised against a real database because that is the only place the error existed. The
    SQL is valid Python and valid-looking SQL; nothing but execution catches it.
    """
    from crawler.adapters.persistence.postgres.crawl.schema import ensure_schema
    from crawler.adapters.persistence.postgres.crawl.seed_registry import SeedRegistry
    from crawler.domain.extraction.seeds import PUBLIC_USERNAME, SeedTarget

    target = SeedTarget(PUBLIC_USERNAME, "registry_sql_probe")
    with run_connection(DEFAULT_RUN) as conn:
        ensure_schema(conn)
        with conn.cursor() as cur:
            cur.execute("DELETE FROM crawl.seeds WHERE identifier = %s", (target.identifier,))
        registry = SeedRegistry(conn)

        record, was_new = registry.remember(target, campaign="default")
        assert was_new and record["campaigns"] == ["default"]

        # A repeat is counted, not refused, and does not duplicate the campaign.
        record, was_new = registry.remember(target, campaign="default")
        assert not was_new
        assert record["campaigns"] == ["default"]
        assert record["times_submitted"] == 2

        # A different campaign appends; no campaign at all leaves the list alone.
        record, _ = registry.remember(target, campaign="second_crawl")
        assert record["campaigns"] == ["default", "second_crawl"]
        record, _ = registry.remember(target, campaign=None)
        assert record["campaigns"] == ["default", "second_crawl"]

        with conn.cursor() as cur:
            cur.execute("DELETE FROM crawl.seeds WHERE identifier = %s", (target.identifier,))


def test_an_expired_flood_window_stops_claiming_the_account_is_flooded():
    """`report_flood_wait` sets both `flood_until` and `status`, but every claim gate reads
    only the timestamp — so an account resumed work the moment its window lapsed while
    `status` stayed 'flood' forever. Observed live: two of three accounts showed FLOOD in the
    Control Center 8 and 11 days after their windows expired, which reads as a throttled
    fleet and sends an admin hunting a throughput problem that does not exist.
    """
    
    with run_connection(DEFAULT_RUN) as conn:
        expired = AccountRepository(conn).get_or_create("flood_expired", "sess_flood_expired")
        active = AccountRepository(conn).get_or_create("flood_active", "sess_flood_active")

        AccountRepository(conn).report_flood_wait(expired, 60)
        AccountRepository(conn).report_flood_wait(active, 3600)
        with conn.cursor() as cur:
            # Push one window into the past, leaving the other genuinely flooded.
            cur.execute("UPDATE accounts SET flood_until = NOW() - INTERVAL '1 day' "
                        "WHERE account_id = %s", (expired,))
            cur.execute("SELECT status FROM accounts WHERE account_id = %s", (expired,))
            assert cur.fetchone()[0] == "flood"

        assert AccountRepository(conn).clear_expired_floods() >= 1

        with conn.cursor() as cur:
            cur.execute("SELECT status FROM accounts WHERE account_id = %s", (expired,))
            assert cur.fetchone()[0] == "healthy"
            # A live flood must survive: this heals stale state, it does not lift throttles.
            cur.execute("SELECT status FROM accounts WHERE account_id = %s", (active,))
            assert cur.fetchone()[0] == "flood"
