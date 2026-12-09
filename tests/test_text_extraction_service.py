"""Unit tests for the real ExtractionService with a fake LLM runnable (no network)."""

import logging

import pytest
from langchain_core.exceptions import (
    ModelAuthenticationError,
    ModelRateLimitError,
    ModelRefusalError,
    OutputParserException,
)
from langchain_core.runnables import RunnableLambda
from langchain_google_genai.chat_models import GoogleAPIError

from findora.text_extraction.errors import (
    InvalidProviderResponseError,
    ProviderUnavailableError,
)
from findora.text_extraction.schemas import ExtractionResponse
from findora.text_extraction.service import ExtractionService

EXPECTED = ExtractionResponse(
    technologies=["Python"], locations=["Berlin"], summary="A Python job in Berlin."
)


def _service_returning(value: object) -> tuple[ExtractionService, list[str]]:
    prompts: list[str] = []

    def fake_llm(prompt: str) -> object:
        prompts.append(prompt)
        return value

    return ExtractionService(RunnableLambda(fake_llm)), prompts


def _service_raising(error: Exception) -> ExtractionService:
    def fake_llm(_prompt: str) -> object:
        raise error

    return ExtractionService(RunnableLambda(fake_llm))


def test_extract_returns_structured_output_and_sends_text_in_prompt() -> None:
    service, prompts = _service_returning(EXPECTED)

    result = service.extract("Python developer in Berlin")

    assert result == EXPECTED
    assert len(prompts) == 1
    assert prompts[0].endswith("Python developer in Berlin")
    assert "Only extract information supported by the text" in prompts[0]


def test_provider_error_is_translated_to_domain_error() -> None:
    provider_error = GoogleAPIError(
        503, {"error": {"code": 503, "message": "down", "status": "UNAVAILABLE"}}
    )
    service = _service_raising(provider_error)

    with pytest.raises(ProviderUnavailableError) as exc_info:
        service.extract("some text")

    assert exc_info.value.__cause__ is provider_error


@pytest.mark.parametrize("bad_output", [None, {"technologies": []}, "not an object"])
def test_missing_or_invalid_structured_output_raises(bad_output: object) -> None:
    service, _ = _service_returning(bad_output)

    with pytest.raises(InvalidProviderResponseError):
        service.extract("some text")


def test_logs_do_not_contain_input_text(caplog: pytest.LogCaptureFixture) -> None:
    secret_text = "CONFIDENTIAL-INPUT-1234"
    service, _ = _service_returning(EXPECTED)

    with caplog.at_level(logging.DEBUG, logger="findora"):
        service.extract(secret_text)

    assert caplog.records, "expected the service to log the request"
    assert all(secret_text not in record.getMessage() for record in caplog.records)


def test_output_parser_failure_is_invalid_response_and_not_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    leaked = "CONFIDENTIAL-MODEL-OUTPUT-5678"
    parser_error = OutputParserException(
        f"Failed to parse ExtractionResponse from completion {leaked}",
        llm_output=leaked,
    )
    service = _service_raising(parser_error)

    with (
        caplog.at_level(logging.DEBUG, logger="findora"),
        pytest.raises(InvalidProviderResponseError) as exc_info,
    ):
        service.extract("some text")

    assert exc_info.value.__cause__ is parser_error
    assert leaked not in str(exc_info.value)
    assert all(leaked not in record.getMessage() for record in caplog.records)


def test_model_refusal_is_invalid_response() -> None:
    service = _service_raising(ModelRefusalError("refused"))

    with pytest.raises(InvalidProviderResponseError):
        service.extract("some text")


def test_rate_limit_is_provider_unavailable() -> None:
    service = _service_raising(ModelRateLimitError("rate limited"))

    with pytest.raises(ProviderUnavailableError):
        service.extract("some text")


def test_non_transient_errors_are_not_mapped_to_unavailable() -> None:
    """Auth/config errors must not be reported as "temporarily unavailable"."""
    auth_error = ModelAuthenticationError("bad key")
    service = _service_raising(auth_error)

    with pytest.raises(ModelAuthenticationError):
        service.extract("some text")
