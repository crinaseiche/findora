"""Typed application settings, loaded from environment variables and `.env`.

Settings are created lazily through `get_settings()`, never at import time, so
importing the application never depends on local secrets.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Findora configuration. Field names map to upper-case environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Legacy free-text extraction (Gemini). Optional so the app starts without
    # them; the extraction endpoint answers 503 "not configured" instead.
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None

    log_level: LogLevel = "INFO"

    # PostgreSQL, e.g. postgresql+psycopg://user:pass@host:5432/findora.
    # Optional: without it the app starts and /health reports "not_configured".
    # SecretStr because the URL contains the password.
    database_url: SecretStr | None = None

    @field_validator("gemini_api_key", "gemini_model", "database_url", mode="before")
    @classmethod
    def _empty_means_not_configured(cls, value: object) -> object:
        """`DATABASE_URL=` (empty) in .env means "not configured", not ""."""
        if isinstance(value, str) and not value.strip():
            return None
        if isinstance(value, SecretStr) and not value.get_secret_value().strip():
            return None
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: object) -> object:
        """Accept `info` as well as `INFO`."""
        return value.upper() if isinstance(value, str) else value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings (created on first use)."""
    return Settings()
