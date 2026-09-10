"""Where the test database is named, and the guard that keeps it out of the live one.

Five modules used to point `config.DB_DSN` at the test database by assigning it at **module
import**. That is process-wide and never undone, so every test collected afterwards inherited
it: 16 tests covering `claim_next_task` and `find_channel` reuse passed alone and errored in
the full suite, which meant the queue's claim gating was effectively untested.

`use_test_database` replaces that. It is module-scoped and reverts on the way out, so the
pollution cannot outlive the module that asked for it.
"""

import os

import pytest

import config

#: Captured before any test module is imported, so it is the real configured value rather
#: than whatever a previously-imported module left behind.
LIVE_DSN = config.DB_DSN

TEST_DB_DSN = os.getenv(
    "TEST_DB_DSN", "postgresql://crawler:crawler@localhost:5432/telegram_crawler_test")


def _refuse_if_live(dsn):
    """Fail loudly rather than run a destructive fixture against real evidence.

    `tests/test_db.py` opens with `DROP TABLE ... CASCADE` on nineteen tables. The only thing
    that has ever kept that off the live database is which string `config.DB_DSN` held, so
    that string is checked rather than trusted.
    """
    if dsn == LIVE_DSN:
        raise RuntimeError(
            "TEST_DB_DSN is the same as the configured DB_DSN. These tests drop tables; "
            "point TEST_DB_DSN at a throwaway database.")
    name = dsn.rsplit("/", 1)[-1].split("?")[0]
    if not name.endswith("_test"):
        raise RuntimeError(
            f"refusing to run destructive tests against {name!r}: the database name must "
            f"end in '_test'.")


@pytest.fixture(scope="module")
def use_test_database():
    """Point `config.DB_DSN` at the test database for one module, then put it back.

    Module-scoped because the fixtures that build a schema are, and reverting is the whole
    point: the connection module reads `config.DB_DSN` at call time, not at import, so nothing needs the
    value to persist beyond the module that set it.
    """
    _refuse_if_live(TEST_DB_DSN)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(config, "DB_DSN", TEST_DB_DSN)
        yield TEST_DB_DSN
