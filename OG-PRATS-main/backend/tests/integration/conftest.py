"""Fixtures for tests that need a real, running Postgres database.

Kept separate from the plain unit suite (`tests/unit/`) so those never
require a database at all -- only tests under `tests/integration/` pull
this in.
"""

from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.database.session.factory import DatabaseConfigurationError, create_engine_factory


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """One Session per test, bound to a connection whose outer transaction
    is always rolled back at teardown.

    This lets a test freely insert real rows (Complaints, Investigation
    Targets, ...) to exercise real query logic, without leaving any trace
    in the database afterwards and without needing a dedicated test schema
    or truncation step.

    Skips (never fails) when there's no real Postgres to talk to -- either
    `CMS_DATABASE_URL` isn't configured at all, or it's configured but
    nothing is actually listening there (e.g. this suite running somewhere
    without the dev database up). Either way, these are integration tests
    that need an actual database; a unit-test environment without one
    should see a skip, not a red failure.
    """

    try:
        engine = create_engine_factory()
        connection = engine.connect()
    except DatabaseConfigurationError:
        pytest.skip("CMS_DATABASE_URL is not configured -- this test needs a real database.")
    except OperationalError as exc:
        pytest.skip(f"Could not connect to the configured database -- this test needs a real, "
                    f"running Postgres instance: {exc}")

    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
