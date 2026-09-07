"""Reusable HTTP dependency providers without feature-specific behavior."""

from app.core.config import Settings, get_settings


def get_application_settings() -> Settings:
    """Expose immutable application settings through FastAPI dependency injection."""

    return get_settings()
