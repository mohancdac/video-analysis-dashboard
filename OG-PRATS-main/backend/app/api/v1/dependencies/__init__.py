"""Dependency-injection providers for versioned HTTP endpoints."""

from app.api.v1.dependencies.common import get_application_settings

__all__ = ["get_application_settings"]
