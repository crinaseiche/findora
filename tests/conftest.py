"""Shared pytest fixtures.

The default test suite never calls a real LLM API (ADR-0002): the extraction
service is replaced with a fake through FastAPI dependency overrides.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langchain_google_genai.chat_models import GoogleAPIError

from findora.api.extractions import get_extraction_service
from findora.config import get_settings
from findora.main import app
from findora.text_extraction.errors import ProviderUnavailableError
from findora.text_extraction.schemas import ExtractionResponse

SETTINGS_ENV_VARS = (
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "LOG_LEVEL",
    "DATABASE_URL",
    "FINDORA_LLM_PROVIDER",
    "FINDORA_LLM_MODEL",
    "FINDORA_LLM_TIMEOUT_S",
    "FINDORA_LLM_MAX_RETRIES",
    "FINDORA_LLM_MAX_OUTPUT_TOKENS",
    "FINDORA_LLM_EFFORT",
    "ANTHROPIC_API_KEY",
)


@pytest.fixture(autouse=True)
def isolated_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Isolate every test from the developer's environment and `.env` file.

    Tests run from an empty directory (no `.env` to find), without the
    Findora variables, and with a fresh `get_settings()` cache, so "works
    without configuration" is really tested, including the app lifespan.
    """
    for name in SETTINGS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class FakeExtractionService:
    """Stands in for ExtractionService: no API key, no network.

    It honours the real service's contract: provider exceptions are translated
    into domain errors (the real translation is unit-tested separately in
    tests/test_text_extraction_service.py).
    """

    def __init__(
        self,
        response: ExtractionResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self.response = response
        self.error = error
        self.received_texts: list[str] = []

    def extract(self, text: str) -> ExtractionResponse | None:
        self.received_texts.append(text)
        if isinstance(self.error, GoogleAPIError):
            raise ProviderUnavailableError(str(self.error)) from self.error
        if self.error is not None:
            raise self.error
        return self.response


@pytest.fixture
def fake_service() -> FakeExtractionService:
    return FakeExtractionService(
        response=ExtractionResponse(
            technologies=["Python", "FastAPI"],
            locations=["Cluj-Napoca"],
            summary="A Python backend role in Cluj-Napoca.",
        )
    )


@pytest.fixture
def client(fake_service: FakeExtractionService) -> Iterator[TestClient]:
    app.dependency_overrides[get_extraction_service] = lambda: fake_service
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
