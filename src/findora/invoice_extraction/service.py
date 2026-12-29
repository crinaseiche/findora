"""`InvoiceExtractor`: invoice text in, domain `Invoice` plus metering out.

The structured-output runnable is injected, so tests use a fake instead of a
real model. It must behave like
`with_structured_output(ExtractedInvoice, include_raw=True)`: it returns
`{"raw": AIMessage, "parsed": ExtractedInvoice | None, "parsing_error": ...}`.

Neither the invoice text nor the model output is ever logged: only sizes,
timings, token counts and exception types.
"""

import logging
import time
from dataclasses import dataclass
from typing import Any

from langchain_core.exceptions import (
    ModelAPIError,
    ModelConnectionError,
    ModelRateLimitError,
    ModelRefusalError,
    ModelTimeoutError,
    OutputParserException,
)
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable
from langchain_google_genai.chat_models import GoogleAPIError

from findora.config import Settings
from findora.invoice_extraction.errors import UnusableExtractionError, UnusableReason
from findora.invoice_extraction.mapper import InvalidValue, map_extracted_invoice
from findora.invoice_extraction.metering import Metering, meter
from findora.invoice_extraction.prompts import PROMPT_VERSION, build_messages
from findora.invoice_extraction.schema import ExtractedInvoice
from findora.invoices.models import Invoice
from findora.llm.factory import build_chat_model, configured_model
from findora.text_extraction.errors import (
    InvalidProviderResponseError,
    ProviderUnavailableError,
)

logger = logging.getLogger(__name__)

# Transient failures (after the SDK's own bounded retries): 429, 5xx including
# Anthropic's 529 "overloaded", connection errors and timeouts.
TRANSIENT_PROVIDER_ERRORS: tuple[type[Exception], ...] = (
    GoogleAPIError,
    ModelRateLimitError,
    ModelAPIError,
    ModelTimeoutError,
    ModelConnectionError,
)

# Stop reasons after which the output cannot be a complete invoice.
_UNUSABLE_STOP_REASONS: dict[str, UnusableReason] = {
    "refusal": "refusal",
    "max_tokens": "max_tokens",
}


@dataclass(frozen=True)
class InvoiceExtraction:
    invoice: Invoice
    # Fields the model reported as not on the document.
    missing_fields: tuple[str, ...]
    # Values in the wrong format, kept verbatim; they are None in `invoice`.
    invalid_values: tuple[InvalidValue, ...]
    # The model's text output, unmodified (R11).
    raw_output: str
    metering: Metering


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


class InvoiceExtractor:
    def __init__(
        self,
        runnable: Runnable[Any, Any],
        *,
        provider: str,
        model: str,
        prompt_version: str = PROMPT_VERSION,
    ) -> None:
        self._runnable = runnable
        self._provider = provider
        self._model = model
        self._prompt_version = prompt_version

    def extract(self, invoice_text: str) -> InvoiceExtraction:
        logger.info(
            "Starting invoice extraction (%d characters, %s/%s, prompt %s)",
            len(invoice_text),
            self._provider,
            self._model,
            self._prompt_version,
        )
        started = time.perf_counter()
        try:
            result = self._runnable.invoke(build_messages(invoice_text))
        except ModelRefusalError as exc:
            # With include_raw=True a refusal normally arrives as parsing_error
            # (handled below). If it is raised instead, the call was still
            # billed: meter it when the error carries the model's message.
            latency_ms = _elapsed_ms(started)
            logger.warning(
                "AI provider refused after %.0f ms: %s", latency_ms, type(exc).__name__
            )
            if isinstance(exc.raw_message, AIMessage):
                metering = meter(
                    exc.raw_message,
                    provider=self._provider,
                    model=self._model,
                    prompt_version=self._prompt_version,
                    latency_ms=latency_ms,
                )
                raise UnusableExtractionError(
                    "refusal", metering, exc.raw_message.text
                ) from exc
            raise InvalidProviderResponseError(
                "AI provider returned an invalid response."
            ) from exc
        except OutputParserException as exc:
            # No raw message is available here, so this path is not metered.
            logger.warning(
                "AI provider returned unusable output after %.0f ms: %s",
                _elapsed_ms(started),
                type(exc).__name__,
            )
            raise InvalidProviderResponseError(
                "AI provider returned an invalid response."
            ) from exc
        except TRANSIENT_PROVIDER_ERRORS as exc:
            logger.warning(
                "AI provider unavailable after %.0f ms: %s",
                _elapsed_ms(started),
                type(exc).__name__,
            )
            raise ProviderUnavailableError(
                "AI provider is temporarily unavailable."
            ) from exc
        # Other errors (authentication, unknown model, invalid request) are
        # configuration or code problems, not transient: they propagate.
        latency_ms = _elapsed_ms(started)

        if not isinstance(result, dict) or not isinstance(result.get("raw"), AIMessage):
            logger.warning(
                "AI provider returned no raw message after %.0f ms", latency_ms
            )
            raise InvalidProviderResponseError(
                "AI provider returned an invalid response."
            )

        raw: AIMessage = result["raw"]
        metering = meter(
            raw,
            provider=self._provider,
            model=self._model,
            prompt_version=self._prompt_version,
            latency_ms=latency_ms,
        )
        raw_output = raw.text
        parsed = result.get("parsed")

        reason = _UNUSABLE_STOP_REASONS.get(
            str(raw.response_metadata.get("stop_reason"))
        )
        if reason is None and result.get("parsing_error") is not None:
            reason = "parsing_error"
        if reason is not None or not isinstance(parsed, ExtractedInvoice):
            reason = reason or "no_output"
            logger.warning(
                "AI provider output unusable (%s) after %.0f ms, %s output tokens",
                reason,
                latency_ms,
                metering.output_tokens,
            )
            raise UnusableExtractionError(reason, metering, raw_output)

        mapped = map_extracted_invoice(parsed)
        logger.info(
            "Invoice extraction completed in %.0f ms: %s input / %s output tokens, "
            "%d missing and %d invalid fields",
            latency_ms,
            metering.input_tokens,
            metering.output_tokens,
            len(mapped.missing_fields),
            len(mapped.invalid_values),
        )
        return InvoiceExtraction(
            invoice=mapped.invoice,
            missing_fields=mapped.missing_fields,
            invalid_values=mapped.invalid_values,
            raw_output=raw_output,
            metering=metering,
        )


def build_invoice_extractor(settings: Settings) -> InvoiceExtractor:
    """The extractor for the configured provider and model.

    Uses native structured output (`method="json_schema"`): the response is
    constrained to the schema. LangChain's default, forced tool calling, is
    not supported together with thinking.
    """
    provider, model = configured_model(settings)
    chat_model = build_chat_model(settings)
    runnable = chat_model.with_structured_output(
        ExtractedInvoice, method="json_schema", include_raw=True
    )
    return InvoiceExtractor(runnable, provider=provider, model=model)
