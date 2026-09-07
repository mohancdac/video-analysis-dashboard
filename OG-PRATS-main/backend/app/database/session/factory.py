"""SQLAlchemy session factory configuration without schema ownership."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


class DatabaseConfigurationError(RuntimeError):
    """Raised when database infrastructure is used without a configured PostgreSQL URL."""


@lru_cache
def create_engine_factory() -> Engine:
    """Create the process-wide SQLAlchemy engine when database access is requested.

    The bootstrap does not connect at startup. Later persistence milestones use this
    factory through repositories and explicit readiness checks.
    """

    database_url = get_settings().database_url
    if database_url is None:
        raise DatabaseConfigurationError("CMS_DATABASE_URL must be configured before database access.")
    return create_engine(str(database_url), pool_pre_ping=True)


@lru_cache
def create_session_factory() -> sessionmaker[Session]:
    """Return a reusable SQLAlchemy session factory without opening a session."""

    return sessionmaker(bind=create_engine_factory(), autocommit=False, autoflush=False)


def get_database_session() -> Generator[Session, None, None]:
    """Yield one transaction-scoped session for future dependency-injected routes."""

    session = create_session_factory()()
    try:
        yield session
    finally:
        session.close()
