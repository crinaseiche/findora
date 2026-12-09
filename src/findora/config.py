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

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalise_log_level(cls, value: object) -> object:
        """Accept `info` as well as `INFO`."""
        return value.upper() if isinstance(value, str) else value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings (created on first use)."""
    return Settings()
