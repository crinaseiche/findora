"""HTTP mapping of configuration and provider-response errors (T03)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableLambda

from findora.api.extractions import get_extraction_service
from findora.config import Settings, get_settings
from findora.main import app
from findora.text_extraction.service import ExtractionService


@pytest.fixture
def bare_client() -> Iterator[TestClient]:
    """A client without the default fake-service override."""
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def test_missing_provider_configuration_returns_503(bare_client: TestClient) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, gemini_api_key=None, gemini_model=None
    )

    response = bare_client.post("/api/v1/extractions", json={"text": "Some text"})

    assert response.status_code == 503
    assert response.json() == {"detail": "AI provider is not configured."}


def test_missing_model_returns_503(bare_client: TestClient) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, gemini_api_key="test-key-not-real", gemini_model=None
    )

    response = bare_client.post("/api/v1/extractions", json={"text": "Some text"})

    assert response.status_code == 503
    assert response.json() == {"detail": "AI provider is not configured."}


def test_empty_structured_output_returns_502(bare_client: TestClient) -> None:
    service = ExtractionService(RunnableLambda(lambda _prompt: None))
    app.dependency_overrides[get_extraction_service] = lambda: service

    response = bare_client.post("/api/v1/extractions", json={"text": "Some text"})

    assert response.status_code == 502
    assert response.json() == {"detail": "AI provider returned an invalid response."}


def test_health_works_without_provider_configuration(bare_client: TestClient) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)

    response = bare_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "not_configured"}
