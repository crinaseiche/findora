"""Settings load from the environment, work without `.env`, and hide secrets."""

import pytest
from pydantic import ValidationError

from findora.config import Settings


def test_settings_have_safe_defaults_without_env_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("GEMINI_API_KEY", "GEMINI_MODEL", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)

    settings = Settings(_env_file=None)

    assert settings.gemini_api_key is None
    assert settings.gemini_model is None
    assert settings.log_level == "INFO"


def test_settings_read_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")

    settings = Settings(_env_file=None)

    assert settings.gemini_api_key is not None
    assert settings.gemini_api_key.get_secret_value() == "test-key-not-real"
    assert settings.gemini_model == "test-model"
    assert settings.log_level == "DEBUG"


def test_api_key_is_hidden_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")

    settings = Settings(_env_file=None)

    assert "test-key-not-real" not in repr(settings)
    assert "test-key-not-real" not in str(settings.model_dump())


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "LOUD")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_log_level_is_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "debug")

    assert Settings(_env_file=None).log_level == "DEBUG"


@pytest.mark.parametrize("name", ["GEMINI_API_KEY", "GEMINI_MODEL", "DATABASE_URL"])
def test_empty_optional_values_mean_not_configured(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv(name, "  ")

    settings = Settings(_env_file=None)

    assert getattr(settings, name.lower()) is None
