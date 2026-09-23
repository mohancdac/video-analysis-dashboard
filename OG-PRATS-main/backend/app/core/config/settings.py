"""Typed, environment-driven configuration for the CMS backend."""

from functools import lru_cache
from pathlib import Path

from pydantic import AnyHttpUrl, Field, PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or a local `.env` file.

    Sensitive values are deliberately absent from the bootstrap configuration. Database,
    JWT, and storage-provider credentials are introduced only in their owning milestones.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="CMS_",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Complaint Management System API"
    environment: str = Field(default="development", pattern="^(development|test|production)$")
    api_v1_prefix: str = "/api/v1"
    #: IANA name used to decide what "a date" means for the Dashboard's
    #: daily activity view. Defaults to UTC, which is what every existing
    #: "today" calculation already uses -- so the default changes nothing.
    #: Set CMS_ACTIVITY_TIMEZONE=Asia/Kolkata to make a day run local
    #: midnight-to-midnight instead.
    activity_timezone: str = "UTC"
    log_level: str = Field(default="INFO", pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    cors_origins: list[AnyHttpUrl] = [AnyHttpUrl("http://localhost:5173")]
    storage_root: Path = Path("../storage")
    database_url: PostgresDsn | None = None
    public_api_base_url: AnyHttpUrl | None = Field(
        default=None,
        description="How the outside world reaches this app -- e.g. http://10.244.0.148:8000. "
                    "Used as the default base for callback URLs handed to external services "
                    "when CMS_EXTERNAL_CALLBACK_BASE_URL isn't set separately.",
    )
    report_intelligence_source_dir: Path | None = None
    report_intelligence_password_workbook: Path | None = None
    password_excel_owner_machine: str | None = None
    telegram_scraper_submit_url: AnyHttpUrl | None = Field(
        default=None, description="Legacy/unused for the poll-based crawler API; see telegram_scraper_base_url."
    )
    # The Telegram channel crawler is poll-based and owns its own URL
    # layout (/api/complaints, ...), so we hold its BASE url and build
    # paths against it -- unlike the web services, where we're given one
    # fixed submit endpoint.
    telegram_scraper_base_url: AnyHttpUrl | None = Field(
        default=None, description="Base URL of the Telegram channel crawler, e.g. https://10.244.0.203"
    )
    telegram_scraper_verify_tls: bool = Field(
        default=True,
        description="Set false ONLY if their self-signed cert can't be trusted properly via a CA bundle.",
    )
    telegram_scraper_ca_bundle: Path | None = Field(
        default=None, description="Path to their CA certificate -- the correct way to trust a self-signed cert."
    )
    web_scraper_submit_url: AnyHttpUrl | None = Field(
        default=None, description="Endpoint the Web Scraper accepts per-target submissions at."
    )
    web_investigator_submit_url: AnyHttpUrl | None = Field(
        default=None, description="Endpoint the Web Investigator accepts per-target submissions at."
    )
    # The base URL external services call BACK on. Must be an address they
    # can actually reach -- not localhost, unless they run on this same
    # host. Falls back to public_api_base_url, which is already the
    # "how the outside world reaches this app" setting.
    external_callback_base_url: AnyHttpUrl | None = Field(
        default=None,
        description="Base URL external services send their callbacks to. Defaults to CMS_PUBLIC_API_BASE_URL.",
    )
    external_service_timeout_seconds: float = Field(
        default=15.0, description="How long to wait for a service to return its 202 Accepted before treating dispatch as failed.",
    )
    # Auth tokens the external services issue us. Secrets -- these belong
    # in .env (which is gitignored), never in code or a committed file.
    telegram_scraper_auth_token: str | None = Field(default=None, description="Bearer token for the Telegram Scraper API.")
    web_scraper_auth_token: str | None = Field(default=None, description="Bearer token for the Web Scraper API.")
    web_investigator_auth_token: str | None = Field(default=None, description="Bearer token for the Web Investigator API.")
    # How the token is presented. Defaults to the standard
    # `Authorization: Bearer <token>`; override the header name (e.g.
    # X-API-Key) or blank the scheme if a service expects the raw token.
    external_service_auth_header: str = Field(default="Authorization")
    external_service_auth_scheme: str = Field(default="Bearer")
    # The Web Investigation Framework REQUIRES an `authorized` flag on
    # every job: an assertion that this organisation is authorised to
    # investigate the target. Exposed as configuration rather than
    # hardcoded true, because it is a compliance statement being made on
    # the organisation's behalf, not a technical detail. Defaults true
    # since OGAI's mandate is exactly these investigations -- set it false
    # to stop sending web investigation jobs entirely.
    external_investigation_authorized: bool = Field(default=True)
    telegram_scraper_webhook_secret: str | None = Field(
        default=None,
        description="Optional shared secret the scraper must send back on its report webhook. "
                    "Unset until the scraper side issues one -- the webhook accepts unauthenticated "
                    "requests while this is empty.",
    )

    jwt_secret_key: str = Field(default="", description="Required in any real deployment; see .env.example")
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30
    jwt_refresh_token_expire_days: int = 14

    reverification_poll_seconds: int = Field(
        default=60,
        description="How often the in-process Re-Resolution loop wakes up to check for indicators that "
                    "have become due -- NOT the per-indicator check interval itself (that stays the "
                    "Admin-configurable ReverificationSettings.default_interval_minutes DB row). This just "
                    "controls how promptly a due check is noticed once it's due; safe to run far more often "
                    "than the check interval since run_due_checks only ever processes indicators actually due.",
    )


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide immutable settings instance."""

    return Settings()
