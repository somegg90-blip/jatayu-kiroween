"""Tests for application settings."""

from src.config import Settings, get_settings


def test_default_settings_are_sqlite() -> None:
    """Defaults use aiosqlite and a local database file."""
    settings = Settings()
    assert settings.is_sqlite
    assert "aiosqlite" in settings.database_url


def test_cached_settings() -> None:
    """get_settings returns a stable instance."""
    assert get_settings() is get_settings()
