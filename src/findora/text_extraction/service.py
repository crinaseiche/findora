import logging
import time
from typing import Any

from langchain_core.exceptions import (
    ModelConnectionError,
    ModelRateLimitError,
    ModelRefusalError,
    ModelTimeoutError,
    OutputParserException,
)
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import GoogleAPIError

from findora.text_extraction.errors import (
    InvalidProviderResponseError,
    ProviderUnavailableError,
)
from findora.text_extraction.schemas import ExtractionResponse

logger = logging.getLogger(__name__)

EXTRACTION_INSTRUCTIONS = (
    "Extract technologies, locations, and a short summary "
    "from the following text. "
    "Only extract information supported by the text:\n\n"
)


# Transient provider failures, answered with 503 "temporarily unavailable".
# GoogleAPIError is Gemini's 5xx server error (the original mapping); the
# LangChain types cover rate limits, timeouts and connection errors from
# providers that raise them.
TRANSIENT_PROVIDER_ERRORS: tuple[type[Exception], ...] = (
    GoogleAPIError,
    ModelRateLimitError,
    ModelTimeoutError,
    ModelConnectionError,
)


def _elapsed_ms(started: float) -> float:
    return (time.perf_counter() - started) * 1000


class ExtractionService:
    """Extracts technologies, locations and a summary from free text.

    The structured-output runnable is injected, so tests can pass a fake
    instead of a real LLM client.
    """

    def __init__(self, extractor: Runnable[str, Any]) -> None:
        self._extractor = extractor

    def extract(self, text: str) -> ExtractionResponse:
        logger.info("Starting extraction request (%d characters)", len(text))
        started = time.perf_counter()

        # Exception messages may echo the model output (and so the input text):
        # only the exception type is ever logged.
        try:
            result = self._extractor.invoke(f"{EXTRACTION_INSTRUCTIONS}{text}")
        except (OutputParserException, ModelRefusalError) as exc:
            # Structured output was malformed, did not match the schema, or the
            # model refused: the provider answered, but not usefully.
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
        # Other errors (authentication, unknown model, invalid request, context
        # overflow) are not transient and are intentionally not mapped here.

        elapsed_ms = _elapsed_ms(started)
        if not isinstance(result, ExtractionResponse):
            logger.warning(
                "AI provider returned no structured output after %.0f ms",
                elapsed_ms,
            )
            raise InvalidProviderResponseError(
                "AI provider returned an invalid response."
            )

        logger.info("Extraction completed in %.0f ms", elapsed_ms)
        return result


def build_gemini_extraction_service(api_key: str, model: str) -> ExtractionService:
    """Create the service backed by Gemini structured output."""
    llm = ChatGoogleGenerativeAI(
        model=model,
        google_api_key=api_key,
        timeout=30,
        max_retries=0,
    )
    return ExtractionService(llm.with_structured_output(ExtractionResponse))
