"""Typed application settings, loaded from environment variables and `.env`.

Settings are created lazily through `get_settings()`, never at import time, so
importing the application never depends on local secrets.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
# LangChain `init_chat_model` provider names supported for invoice extraction.
LlmProvider = Literal["anthropic", "google_genai"]
# Anthropic `output_config.effort` levels.
LlmEffort = Literal["low", "medium", "high", "xhigh", "max"]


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

    # Invoice extraction (T09, ADR-0002). Provider and model come only from here:
    # there is no default model and no fallback. Optional so the app starts
    # without them; building the extractor then raises ProviderNotConfiguredError.
    findora_llm_provider: LlmProvider | None = None
    findora_llm_model: str | None = None
    findora_llm_timeout_s: float = Field(default=30, gt=0)
    # Transport retries (429, 5xx, timeouts), done by the provider SDK with backoff.
    findora_llm_max_retries: int = Field(default=2, ge=0, le=5)
    # Bounds the worst-case output (and so cost) of one call, thinking included.
    findora_llm_max_output_tokens: int = Field(default=4096, gt=0)
    # Anthropic only. None means the model's default effort.
    findora_llm_effort: LlmEffort | None = None
    anthropic_api_key: SecretStr | None = None

    @field_validator(
        "gemini_api_key",
        "gemini_model",
        "database_url",
        "findora_llm_provider",
        "findora_llm_model",
        "findora_llm_effort",
        "anthropic_api_key",
        mode="before",
    )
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
