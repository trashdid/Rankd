import secrets
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

_DEV_EPHEMERAL_SECRET = secrets.token_urlsafe(32)

_PG_DRIVER_ALIASES = frozenset(
    {
        "postgres",
        "postgresql",
        "postgresql+psycopg",
        "postgresql+psycopg2",
    }
)
_VALID_ASYNCPG_SSL_MODES = frozenset(
    {
        "disable",
        "allow",
        "prefer",
        "require",
        "verify-ca",
        "verify-full",
    }
)


def normalize_database_url(raw_url: str) -> str:
    """Normalize standard PostgreSQL URIs (including libpq sslmode) for SQLAlchemy + asyncpg."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("DATABASE_URL cannot be empty.")

    url = make_url(cleaned)
    if url.drivername in _PG_DRIVER_ALIASES:
        url = url.set(drivername="postgresql+asyncpg")

    if url.drivername == "postgresql+asyncpg" and url.query:
        query = dict(url.query)
        raw_sslmode = query.pop("sslmode", None)
        query.pop("channel_binding", None)

        if raw_sslmode is not None:
            mode = (raw_sslmode[0] if isinstance(raw_sslmode, tuple) else raw_sslmode).lower()
            if mode not in _VALID_ASYNCPG_SSL_MODES:
                raise ValueError(f"Unsupported PostgreSQL sslmode: {mode!r}")
            if "ssl" not in query:
                query["ssl"] = mode

        url = url.set(query=query)

    return url.render_as_string(hide_password=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["production", "development", "test"] = "production"
    dev_auth_bypass: bool = False
    seed_demo_data: bool = False

    database_url: str = "postgresql+asyncpg://rankd:rankd@postgres:5432/rankd"
    test_database_url: str | None = None

    auth_issuer: str = ""
    auth_client_id: str = ""
    auth_client_secret: str = ""
    auth_secret: str = ""
    auth_url: str = "http://localhost:8000"
    auth_admin_group: str = Field(
        default="leaderboard-admins",
        validation_alias=AliasChoices("AUTH_ADMIN_GROUP", "AUTHENTIK_ADMIN_GROUP"),
    )
    auth_scopes: str = "openid profile email groups"
    auth_groups_claim: str = "groups"

    app_timezone: str = "UTC"
    session_max_age_seconds: int = 60 * 60 * 24 * 14

    max_request_body_bytes: int = 65_536
    submission_rate_limit_per_minute: int = 10
    leaderboard_max_submissions: int = 10_000
    leaderboard_max_inline_submissions: int = 25
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout: int = 10
    health_cache_ttl_seconds: float = 2.0

    @property
    def effective_database_url(self) -> str:
        return normalize_database_url(self.database_url)

    @property
    def is_https(self) -> bool:
        return urlparse(self.auth_url).scheme == "https"

    @property
    def cookie_secure(self) -> bool:
        return self.is_https

    @property
    def effective_auth_secret(self) -> str:
        if self.auth_secret:
            return self.auth_secret
        if self.app_env in ("development", "test"):
            return _DEV_EPHEMERAL_SECRET
        return ""

    def validate_startup_safety(self) -> None:
        """Fail-closed startup checks to prevent unsafe production misconfiguration."""
        try:
            ZoneInfo(self.app_timezone)
        except ZoneInfoNotFoundError as exc:
            raise RuntimeError(f"Invalid APP_TIMEZONE: {self.app_timezone!r}") from exc

        try:
            _ = self.effective_database_url
        except Exception as exc:
            raise RuntimeError(f"Invalid DATABASE_URL: {exc}") from exc

        parsed_url = urlparse(self.auth_url)
        host = (parsed_url.hostname or "").lower()
        allowed_dev_hosts = {"localhost", "127.0.0.1", "::1"}
        if self.app_env == "test":
            allowed_dev_hosts.add("testserver")

        if self.dev_auth_bypass:
            if self.app_env == "production":
                raise RuntimeError(
                    "FATAL: DEV_AUTH_BYPASS=true is forbidden when APP_ENV=production."
                )
            if host not in allowed_dev_hosts:
                raise RuntimeError(
                    "FATAL: DEV_AUTH_BYPASS=true is forbidden when AUTH_URL is not localhost."
                )

        if self.app_env == "production":
            if len(self.auth_secret) < 32:
                raise RuntimeError(
                    "FATAL: AUTH_SECRET must be set to at least 32 characters in production."
                )
            if not (self.auth_issuer and self.auth_client_id and self.auth_client_secret):
                raise RuntimeError(
                    "FATAL: AUTH_ISSUER, AUTH_CLIENT_ID, and AUTH_CLIENT_SECRET are required "
                    "in production."
                )


@lru_cache
def get_settings() -> Settings:
    return Settings()
