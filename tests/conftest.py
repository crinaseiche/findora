"""Shared pytest fixtures.

The default test suite never calls a real LLM API (ADR-0002): the extraction
service is replaced with a fake through FastAPI dependency overrides.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from main import app, get_extraction_service
from schemas import ExtractionResponse


class FakeExtractionService:
    """Stands in for ExtractionService: no API key, no network."""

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
