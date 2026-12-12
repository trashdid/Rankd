import pytest

from app.config import Settings, normalize_database_url


def test_normalize_database_url_rewrites_standard_postgres_schemes() -> None:
    assert (
        normalize_database_url("postgres://rankd:secret@db.example.com:5432/rankd")
        == "postgresql+asyncpg://rankd:secret@db.example.com:5432/rankd"
    )
    assert (
        normalize_database_url("postgresql://rankd:secret@db.example.com:5432/rankd")
        == "postgresql+asyncpg://rankd:secret@db.example.com:5432/rankd"
    )
    assert (
        normalize_database_url("postgresql+psycopg2://rankd:secret@db.example.com:5432/rankd")
        == "postgresql+asyncpg://rankd:secret@db.example.com:5432/rankd"
    )


def test_normalize_database_url_maps_sslmode_and_strips_channel_binding() -> None:
    normalized = normalize_database_url(
        "postgresql://rankd:secret@db.example.com:5432/rankd?sslmode=require&channel_binding=require"
    )
    assert normalized == "postgresql+asyncpg://rankd:secret@db.example.com:5432/rankd?ssl=require"


def test_normalize_database_url_preserves_explicit_ssl_param() -> None:
    normalized = normalize_database_url(
        "postgresql+asyncpg://rankd:secret@db.example.com:5432/rankd?ssl=verify-full&sslmode=require"
    )
    assert (
        normalized == "postgresql+asyncpg://rankd:secret@db.example.com:5432/rankd?ssl=verify-full"
    )


def test_normalize_database_url_rejects_empty_or_invalid_sslmode() -> None:
    with pytest.raises(ValueError, match="cannot be empty"):
        normalize_database_url("   ")

    with pytest.raises(ValueError, match="Unsupported PostgreSQL sslmode"):
        normalize_database_url("postgresql://rankd:secret@db.example.com:5432/rankd?sslmode=bogus")


def test_settings_validate_startup_safety_rejects_invalid_database_url() -> None:
    bad = Settings(
        app_env="development",
        dev_auth_bypass=True,
        auth_url="http://localhost:8000",
        database_url="postgresql://rankd:secret@db.example.com:5432/rankd?sslmode=invalid",
    )
    with pytest.raises(RuntimeError, match="Invalid DATABASE_URL"):
        bad.validate_startup_safety()
