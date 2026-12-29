"""InvoiceExtractor with fake runnables: mapping, metering and error handling."""

import logging
from decimal import Decimal
from typing import Any

import anthropic
import httpx2
import pytest
from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelRateLimitError,
    ModelRefusalError,
    ModelTimeoutError,
    OutputParserException,
)
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableLambda

from findora.invoice_extraction.errors import UnusableExtractionError
from findora.invoice_extraction.mapper import INVALID_DECIMAL, InvalidValue
from findora.invoice_extraction.prompts import PROMPT_VERSION
from findora.invoice_extraction.service import InvoiceExtractor
from findora.invoices.models import Invoice
from findora.text_extraction.errors import (
    InvalidProviderResponseError,
    ProviderUnavailableError,
)
from tests.invoice_extraction.helpers import extracted_from_gold, gold_record

INVOICE_TEXT = "CONFIDENTIAL-INVOICE-TEXT FKK-2026-00101"
USAGE = {"input_tokens": 2_000, "output_tokens": 1_000, "total_tokens": 3_000}


def _raw(content: str = "{}", stop_reason: str = "end_turn", usage: Any = USAGE):
    return AIMessage(
        content=content,
        usage_metadata=usage,
        response_metadata={"stop_reason": stop_reason},
    )


def _extractor(result: Any, sent: list[Any] | None = None) -> InvoiceExtractor:
    def fake(messages: Any) -> Any:
        if sent is not None:
            sent.append(messages)
        if isinstance(result, Exception):
            raise result
        return result

    return InvoiceExtractor(
        RunnableLambda(fake), provider="anthropic", model="claude-haiku-5-5"
    )


def _ok_result(document_id: str = "0001") -> dict[str, Any]:
    extracted = extracted_from_gold(document_id)
    return {
        "raw": _raw(extracted.model_dump_json()),
        "parsed": extracted,
        "parsing_error": None,
    }


def test_happy_path_returns_invoice_raw_output_and_metering() -> None:
    sent: list[Any] = []
    result = _ok_result()

    extraction = _extractor(result, sent).extract(INVOICE_TEXT)

    assert extraction.invoice == Invoice.model_validate(gold_record("0001")["gold"])
    assert extraction.missing_fields == ()
    assert extraction.invalid_values == ()
    assert extraction.raw_output == result["raw"].text
    metering = extraction.metering
    assert (metering.provider, metering.model) == ("anthropic", "claude-haiku-5-5")
    assert metering.prompt_version == PROMPT_VERSION
    assert (metering.input_tokens, metering.output_tokens) == (2_000, 1_000)
    assert metering.estimated_cost == Decimal("0.0007")
    assert metering.cost_currency == "USD"
    assert metering.latency_ms >= 0

    messages: list[BaseMessage] = sent[0]
    assert isinstance(messages[0], SystemMessage)
    assert isinstance(messages[1], HumanMessage)
    assert INVOICE_TEXT in str(messages[1].content)


def test_missing_and_invalid_values_are_reported_separately() -> None:
    result = _ok_result()
    result["parsed"].delivery_date = ""
    result["parsed"].net_total = "1.359,89"

    extraction = _extractor(result).extract(INVOICE_TEXT)

    assert extraction.missing_fields == ("delivery_date",)
    assert extraction.invalid_values == (
        InvalidValue("net_total", "1.359,89", INVALID_DECIMAL),
    )


def test_missing_usage_gives_no_tokens_and_no_estimate() -> None:
    result = _ok_result()
    result["raw"] = _raw(usage=None)

    metering = _extractor(result).extract(INVOICE_TEXT).metering

    assert metering.input_tokens is None
    assert metering.estimated_cost is None


@pytest.mark.parametrize(
    ("result", "reason"),
    [
        ({"raw": _raw("I can't help", "refusal"), "parsed": None, "parsing_error": None}, "refusal"),
        ({"raw": _raw('{"invoice_num', "max_tokens"), "parsed": None, "parsing_error": ValueError("x")}, "max_tokens"),
        ({"raw": _raw("not json"), "parsed": None, "parsing_error": OutputParserException("x")}, "parsing_error"),
        ({"raw": _raw(), "parsed": None, "parsing_error": None}, "no_output"),
        ({"raw": _raw(), "parsed": {"invoice_number": "x"}, "parsing_error": None}, "no_output"),
    ],
)  # fmt: skip
def test_unusable_output_raises_with_metering_and_raw_output(
    result: dict[str, Any], reason: str
) -> None:
    with pytest.raises(UnusableExtractionError) as exc_info:
        _extractor(result).extract(INVOICE_TEXT)

    error = exc_info.value
    assert isinstance(error, InvalidProviderResponseError)  # API maps it to 502
    assert error.reason == reason
    assert error.metering.output_tokens == 1_000  # the call was still billed
    assert error.raw_output == result["raw"].text


def test_refusal_wins_even_if_something_parsed() -> None:
    result = _ok_result()
    result["raw"] = _raw("partial", "refusal")

    with pytest.raises(UnusableExtractionError) as exc_info:
        _extractor(result).extract(INVOICE_TEXT)

    assert exc_info.value.reason == "refusal"


@pytest.mark.parametrize("bad", [None, "text", {"parsed": None}, {"raw": "str"}])
def test_result_without_raw_message_is_invalid(bad: Any) -> None:
    with pytest.raises(InvalidProviderResponseError):
        _extractor(bad).extract(INVOICE_TEXT)


@pytest.mark.parametrize(
    "error",
    [OutputParserException("bad"), ModelRefusalError("no")],
)
def test_raised_parse_errors_and_refusals_are_invalid_responses(
    error: Exception,
) -> None:
    with pytest.raises(InvalidProviderResponseError) as exc_info:
        _extractor(error).extract(INVOICE_TEXT)

    assert exc_info.value.__cause__ is error


def test_raised_refusal_with_raw_message_is_metered() -> None:
    error = ModelRefusalError("no", raw_message=_raw("I can't help", "refusal"))

    with pytest.raises(UnusableExtractionError) as exc_info:
        _extractor(error).extract(INVOICE_TEXT)

    assert exc_info.value.reason == "refusal"
    assert exc_info.value.metering.output_tokens == 1_000
    assert exc_info.value.raw_output == "I can't help"
    assert exc_info.value.__cause__ is error


@pytest.mark.parametrize(
    "error",
    [
        ModelRateLimitError("429"),
        ModelAPIError("529 overloaded"),
        ModelTimeoutError("timeout"),
        ModelConnectionError("unreachable"),
    ],
)
def test_transient_errors_mean_unavailable(error: Exception) -> None:
    with pytest.raises(ProviderUnavailableError) as exc_info:
        _extractor(error).extract(INVOICE_TEXT)

    assert exc_info.value.__cause__ is error


def test_authentication_errors_are_not_disguised_as_transient() -> None:
    with pytest.raises(ModelAuthenticationError):
        _extractor(ModelAuthenticationError("bad key")).extract(INVOICE_TEXT)


@pytest.mark.parametrize("outcome", ["ok", "unusable", "transient"])
def test_logs_contain_neither_invoice_text_nor_output(
    caplog: pytest.LogCaptureFixture, outcome: str
) -> None:
    secret_output = "SECRET-MODEL-OUTPUT"
    if outcome == "ok":
        result: Any = _ok_result()
        result["raw"] = _raw(secret_output)
    elif outcome == "unusable":
        result = {
            "raw": _raw(secret_output),
            "parsed": None,
            "parsing_error": OutputParserException(secret_output),
        }
    else:
        result = ModelTimeoutError(secret_output)

    with caplog.at_level(logging.DEBUG, logger="findora"):
        try:
            _extractor(result).extract(INVOICE_TEXT)
        except InvalidProviderResponseError, ProviderUnavailableError:
            pass

    assert caplog.records
    assert "CONFIDENTIAL-INVOICE-TEXT" not in caplog.text
    assert secret_output not in caplog.text


# --- The real ChatAnthropic, offline: a mocked HTTP transport, no network. ---


def _anthropic_response(text: str, stop_reason: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [
            {"type": "thinking", "thinking": "Reading the invoice.", "signature": "s"},
            {"type": "text", "text": text},
        ],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1_800, "output_tokens": 900},
    }


@pytest.fixture
def mocked_anthropic(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Route the real ChatAnthropic through an in-memory HTTP transport."""
    state: dict[str, Any] = {"requests": [], "response": None}

    def handler(request: httpx2.Request) -> httpx2.Response:
        state["requests"].append(request)
        return httpx2.Response(200, json=state["response"])

    from findora.llm import factory

    real_init = factory.init_chat_model

    def init_with_mock(model: str, **kwargs: Any) -> Any:
        client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
        return real_init(model, http_client=client, **kwargs)

    monkeypatch.setattr(factory, "init_chat_model", init_with_mock)
    return state


def _anthropic_settings() -> Any:
    from findora.config import Settings

    return Settings(
        _env_file=None,
        findora_llm_provider="anthropic",
        findora_llm_model="claude-haiku-5-5",
        anthropic_api_key="test-key-not-real",
        findora_llm_effort="low",
    )


def test_offline_end_to_end_with_the_real_anthropic_client(
    mocked_anthropic: dict[str, Any],
) -> None:
    import json

    from findora.invoice_extraction.service import build_invoice_extractor

    extracted = extracted_from_gold("0004")
    mocked_anthropic["response"] = _anthropic_response(extracted.model_dump_json())

    extraction = build_invoice_extractor(_anthropic_settings()).extract(INVOICE_TEXT)

    assert extraction.invoice == Invoice.model_validate(gold_record("0004")["gold"])
    assert (extraction.metering.input_tokens, extraction.metering.output_tokens) == (
        1_800,
        900,
    )
    assert extraction.raw_output == extracted.model_dump_json()  # no thinking text

    (request,) = mocked_anthropic["requests"]
    body = json.loads(request.content)
    assert body["model"] == "claude-haiku-5-5"
    assert body["max_tokens"] == 4096
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert "tool_choice" not in body and "tools" not in body
    assert not {"temperature", "top_p", "top_k"} & body.keys()
    assert INVOICE_TEXT in json.dumps(body["messages"])


def test_offline_refusal_with_the_real_anthropic_client(
    mocked_anthropic: dict[str, Any],
) -> None:
    from findora.invoice_extraction.service import build_invoice_extractor

    mocked_anthropic["response"] = _anthropic_response("I can't help.", "refusal")

    with pytest.raises(UnusableExtractionError) as exc_info:
        build_invoice_extractor(_anthropic_settings()).extract(INVOICE_TEXT)

    assert exc_info.value.reason == "refusal"
    assert exc_info.value.metering.output_tokens == 900
