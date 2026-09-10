"""Folding image text back into a channel's score.

Two properties are worth protecting here.

**OCR text must never reach `message_evidence.raw_text`.** Storing it there would show an
analyst a message the channel never posted — the same separation `RawMessage.text_for_extraction`
keeps between what is stored as evidence and what is scanned. It is extra *input* to scoring,
not extra evidence.

**Rescoring is stale-driven, not eager.** Measured on this data: one widely reposted creative
belongs to up to 29 channels and a large channel costs 762ms to rescore, so rescoring on every
OCR result would spend seconds of CPU per image to reach the same answer a single pass at the
end reaches. The staleness join is what makes the batch cheap.

Runs against the test database and skips when it is absent.
"""


import psycopg2
import pytest


from tests.conftest import TEST_DB_DSN

from crawler.adapters.persistence.postgres.schema import ensure_media_tables
from crawler.adapters.persistence.postgres.schema import init_db
from crawler.adapters.persistence.postgres.channel_evidence_repository import ChannelEvidenceRepository
from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository

SHA = "b" * 64



@pytest.fixture(scope="module", autouse=True)
def _test_database(use_test_database):
    """This module's DSN, reverted on the way out. See tests/conftest.py -- it used to be
    assigned at import, which leaked to every test collected afterwards."""

@pytest.fixture
def conn():
    try:
        connection = psycopg2.connect(TEST_DB_DSN)
    except psycopg2.OperationalError:
        pytest.skip("Test database telegram_crawler_test not found or accessible.")
    connection.autocommit = True
    init_db(drop_first=False)
    ensure_media_tables(connection)
    with connection.cursor() as cur:
        cur.execute("TRUNCATE message_media, message_evidence, channels RESTART IDENTITY CASCADE")
        cur.execute("DELETE FROM media.objects WHERE sha256 = %s", (SHA,))
        cur.execute("INSERT INTO channels (channel_id, title) VALUES (55, 'Test Channel')")
        cur.execute("""INSERT INTO message_evidence (channel_id, message_id, raw_text, has_media)
                       VALUES (55, 1, 'a caption', TRUE), (55, 2, '', TRUE)""")
    yield connection
    with connection.cursor() as cur:
        cur.execute("DELETE FROM media.objects WHERE sha256 = %s", (SHA,))
    connection.close()


def _store_ocr(conn, text, state="DONE"):
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO media.objects (sha256, size_bytes, format, mime,
                                                  ocr_state, ocr_text, ocr_at)
                       VALUES (%s, 1000, 'jpeg', 'image/jpeg', %s, %s, NOW())
                       ON CONFLICT (sha256) DO UPDATE
                       SET ocr_state = EXCLUDED.ocr_state, ocr_text = EXCLUDED.ocr_text,
                           ocr_at = EXCLUDED.ocr_at""", (SHA, state, text))
        cur.execute("""INSERT INTO message_media (channel_id, message_id, sha256)
                       VALUES (55, 1, %s) ON CONFLICT DO NOTHING""", (SHA,))


# ============================================================== what scoring actually sees
def test_image_text_joins_the_evidence_a_channel_is_scored_on(conn):
    _store_ocr(conn, "MAHADEV BOOK CASINO")
    texts, _, _ = ChannelEvidenceRepository(conn).scoring_inputs(55)
    assert "MAHADEV BOOK CASINO" in texts
    assert "a caption" in texts


def test_image_text_is_never_written_into_the_stored_message(conn):
    """The invariant. An analyst reading message 1 must see what the channel posted."""
    _store_ocr(conn, "MAHADEV BOOK CASINO")
    ChannelEvidenceRepository(conn).scoring_inputs(55)
    with conn.cursor() as cur:
        cur.execute("SELECT raw_text FROM message_evidence WHERE channel_id = 55 ORDER BY message_id")
        stored = [r[0] for r in cur.fetchall()]
    assert stored == ["a caption", ""]


def test_ocr_can_be_excluded_for_a_comparison(conn):
    _store_ocr(conn, "MAHADEV BOOK CASINO")
    with_ocr, _, _ = ChannelEvidenceRepository(conn).scoring_inputs(55, include_ocr=True)
    without, _, _ = ChannelEvidenceRepository(conn).scoring_inputs(55, include_ocr=False)
    assert len(with_ocr) == len(without) + 1


def test_one_creative_posted_repeatedly_counts_once(conn):
    """DISTINCT on the hash. Counting it per message would inflate every keyword in it."""
    _store_ocr(conn, "JACKPOT")
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO message_media (channel_id, message_id, sha256)
                       VALUES (55, 2, %s) ON CONFLICT DO NOTHING""", (SHA,))
    texts, _, _ = ChannelEvidenceRepository(conn).scoring_inputs(55)
    assert texts.count("JACKPOT") == 1


@pytest.mark.parametrize("state", ["PENDING", "LEASED", "FAILED", "SKIPPED"])
def test_only_finished_reads_count(conn, state):
    _store_ocr(conn, "half a result", state=state)
    texts, _, _ = ChannelEvidenceRepository(conn).scoring_inputs(55)
    assert "half a result" not in texts


def test_an_empty_read_adds_nothing(conn):
    """An image with no text is a completed result, not a blank line in the evidence."""
    _store_ocr(conn, "")
    texts, _, _ = ChannelEvidenceRepository(conn).scoring_inputs(55)
    assert "" not in [t for t in texts[2:]]


# ==================================================================== the staleness join
def test_a_channel_with_newly_read_images_is_flagged(conn):
    _store_ocr(conn, "CASINO")
    assert ChannelRepository(conn).needing_ocr_rescore() == [55]


def test_marking_it_scored_clears_the_flag(conn):
    _store_ocr(conn, "CASINO")
    ChannelRepository(conn).mark_ocr_scored(55)
    assert ChannelRepository(conn).needing_ocr_rescore() == []


def test_a_later_read_flags_it_again(conn):
    """The point of a timestamp rather than a boolean: a second image read after scoring makes
    the channel stale again without anyone having to remember to reset a flag."""
    _store_ocr(conn, "CASINO")
    ChannelRepository(conn).mark_ocr_scored(55)
    assert ChannelRepository(conn).needing_ocr_rescore() == []
    _store_ocr(conn, "CASINO AND BETTING")     # ocr_at moves forward
    assert ChannelRepository(conn).needing_ocr_rescore() == [55]


def test_a_channel_with_no_images_is_never_flagged(conn):
    assert ChannelRepository(conn).needing_ocr_rescore() == []


def test_the_flag_survives_a_run_that_predates_media(conn):
    """Older runs have no message_media table; that is 'no image text', not an error."""
    with conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS message_media")
    assert ChannelRepository(conn).needing_ocr_rescore() == []
    texts, _, _ = ChannelEvidenceRepository(conn).scoring_inputs(55)
    assert texts == ["a caption", ""]
