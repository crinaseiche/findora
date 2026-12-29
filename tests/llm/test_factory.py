"""The chat model factory: settings only, no fallback, limits passed through."""

from typing import Any

import pytest
from langchain_anthropic import ChatAnthropic
from langchain_google_genai import ChatGoogleGenerativeAI

from findora.config import Settings
from findora.llm import factory
from findora.llm.factory import build_chat_model
from findora.text_extraction.errors import ProviderNotConfiguredError

FAKE_KEY = "test-key-not-real"


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "findora_llm_provider": "anthropic",
        "findora_llm_model": "claude-haiku-5-5",
        "anthropic_api_key": FAKE_KEY,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {}

    def fake_init_chat_model(model: str, **kwargs: Any) -> str:
        calls["model"] = model
        calls["kwargs"] = kwargs
        return "chat-model"

    monkeypatch.setattr(factory, "init_chat_model", fake_init_chat_model)
    return calls


@pytest.mark.parametrize(
    "overrides",
    [
        {"findora_llm_provider": None},
        {"findora_llm_model": None},
        {"anthropic_api_key": None},
        {"findora_llm_provider": "google_genai", "gemini_api_key": None},
    ],
)
def test_missing_configuration_raises_and_builds_nothing(
    overrides: dict[str, Any], captured: dict[str, Any]
) -> None:
    with pytest.raises(ProviderNotConfiguredError):
        build_chat_model(_settings(**overrides))

    assert captured == {}


def test_configured_model_and_limits_are_passed_through(
    captured: dict[str, Any],
) -> None:
    settings = _settings(
        findora_llm_timeout_s=12.5,
        findora_llm_max_retries=1,
        findora_llm_max_output_tokens=2048,
        findora_llm_effort="low",
    )

    assert build_chat_model(settings) == "chat-model"

    assert captured["model"] == "claude-haiku-5-5"
    assert captured["kwargs"] == {
        "model_provider": "anthropic",
        "api_key": FAKE_KEY,
        "timeout": 12.5,
        "max_retries": 1,
        "max_tokens": 2048,
        "effort": "low",
    }


def test_defaults_bound_every_call(captured: dict[str, Any]) -> None:
    build_chat_model(_settings())

    kwargs = captured["kwargs"]
    assert (kwargs["timeout"], kwargs["max_retries"], kwargs["max_tokens"]) == (
        30,
        2,
        4096,
    )
    assert "effort" not in kwargs  # unset means the model's own default


def test_gemini_uses_the_gemini_key(captured: dict[str, Any]) -> None:
    build_chat_model(
        _settings(
            findora_llm_provider="google_genai",
            findora_llm_model="gemini-test",
            anthropic_api_key=None,
            gemini_api_key="gemini-key-not-real",
        )
    )

    assert captured["kwargs"]["model_provider"] == "google_genai"
    assert captured["kwargs"]["api_key"] == "gemini-key-not-real"


def test_effort_for_a_provider_without_effort_is_rejected(
    captured: dict[str, Any],
) -> None:
    settings = _settings(
        findora_llm_provider="google_genai",
        findora_llm_model="gemini-test",
        gemini_api_key="gemini-key-not-real",
        findora_llm_effort="low",
    )

    with pytest.raises(ProviderNotConfiguredError, match="FINDORA_LLM_EFFORT"):
        build_chat_model(settings)
    assert captured == {}


def test_real_anthropic_model_is_built_offline_with_the_limits() -> None:
    model = build_chat_model(_settings(findora_llm_effort="low"))

    assert isinstance(model, ChatAnthropic)
    assert model.model == "claude-haiku-5-5"
    assert model.default_request_timeout == 30
    assert model.max_retries == 2
    assert model.max_tokens == 4096
    assert model.reasoning_effort == "low"
    assert model.temperature is None  # Haiku 5.5 rejects sampling parameters


def test_real_gemini_model_is_built_offline_with_the_limits() -> None:
    model = build_chat_model(
        _settings(
            findora_llm_provider="google_genai",
            findora_llm_model="gemini-test",
            gemini_api_key="gemini-key-not-real",
        )
    )

    assert isinstance(model, ChatGoogleGenerativeAI)
    assert (model.timeout, model.max_retries, model.max_output_tokens) == (
        30,
        2,
        4096,
    )


def test_key_is_not_in_the_error_message() -> None:
    with pytest.raises(ProviderNotConfiguredError) as exc_info:
        build_chat_model(_settings(findora_llm_model=None))

    assert FAKE_KEY not in str(exc_info.value)
