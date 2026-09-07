"""Unit tests for the database configuration foundation."""

import pytest

from app.core.config import get_settings
from app.database.session.factory import DatabaseConfigurationError, create_engine_factory


def test_database_engine_requires_explicit_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """Database access fails clearly until a PostgreSQL URL is configured."""

    monkeypatch.delenv("CMS_DATABASE_URL", raising=False)
    get_settings.cache_clear()
    create_engine_factory.cache_clear()

    with pytest.raises(DatabaseConfigurationError, match="CMS_DATABASE_URL"):
        create_engine_factory()

    get_settings.cache_clear()
    create_engine_factory.cache_clear()
