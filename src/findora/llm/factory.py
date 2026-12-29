"""Build the configured chat model, and nothing else (ADR-0002).

- Provider and model come only from `Settings`. There is no default model and
  no fallback: a missing provider, model or key raises
  `ProviderNotConfiguredError`, it is never replaced by another model.
- Every model gets the configured timeout, a bounded number of transport
  retries (the provider SDK retries 429, 5xx and timeouts with backoff) and an
  output-token cap, which bounds the worst-case cost of one call.
- The API key is passed explicitly, so the SDK never picks up a key from
  somewhere else in the environment.
"""

from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from pydantic import SecretStr

from findora.config import LlmProvider, Settings
from findora.text_extraction.errors import ProviderNotConfiguredError

# Providers that support `output_config.effort`.
_EFFORT_PROVIDERS: frozenset[LlmProvider] = frozenset({"anthropic"})


def _api_key(settings: Settings, provider: LlmProvider) -> SecretStr | None:
    if provider == "anthropic":
        return settings.anthropic_api_key
    return settings.gemini_api_key


def configured_model(settings: Settings) -> tuple[LlmProvider, str]:
    """The configured provider and model, or raise if either is missing."""
    provider = settings.findora_llm_provider
    model = settings.findora_llm_model
    if provider is None or model is None:
        raise ProviderNotConfiguredError(
            "LLM provider and model are not configured "
            "(FINDORA_LLM_PROVIDER, FINDORA_LLM_MODEL)."
        )
    return provider, model


def build_chat_model(settings: Settings) -> BaseChatModel:
    """Return the chat model named by the settings, or raise if it is not configured."""
    provider, model = configured_model(settings)

    api_key = _api_key(settings, provider)
    if api_key is None:
        raise ProviderNotConfiguredError(
            f"No API key is configured for the {provider} provider."
        )

    kwargs: dict[str, Any] = {
        "model_provider": provider,
        "api_key": api_key.get_secret_value(),
        "timeout": settings.findora_llm_timeout_s,
        "max_retries": settings.findora_llm_max_retries,
        "max_tokens": settings.findora_llm_max_output_tokens,
    }
    if settings.findora_llm_effort is not None:
        if provider not in _EFFORT_PROVIDERS:
            # Ignoring the setting would silently change the experiment.
            raise ProviderNotConfiguredError(
                f"FINDORA_LLM_EFFORT is not supported for the {provider} provider."
            )
        kwargs["effort"] = settings.findora_llm_effort

    return init_chat_model(model, **kwargs)
