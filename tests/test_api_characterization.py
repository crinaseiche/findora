"""Characterization tests: pin the current public API behaviour (T02).

These tests describe what Findora does today, so that refactorings (T03 and
later) can prove the API contract did not change. Assertions here must not be
modified to make a refactoring pass.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from langchain_google_genai.chat_models import GoogleAPIError

from findora.main import app
from tests.conftest import FakeExtractionService

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OPENAPI_SNAPSHOT = Path(__file__).parent / "snapshots" / "openapi.json"


def test_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    # T06 added the "database" field (additive, approved in the T06 spec);
    # "status": "ok" keeps its original meaning. No DATABASE_URL in tests.
    assert response.json() == {"status": "ok", "database": "not_configured"}


def test_extraction_returns_structured_result(
    client: TestClient, fake_service: FakeExtractionService
) -> None:
    response = client.post(
        "/api/v1/extractions",
        json={"text": "We need a Python and FastAPI developer in Cluj-Napoca."},
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"technologies", "locations", "summary"}
    assert body == {
        "technologies": ["Python", "FastAPI"],
        "locations": ["Cluj-Napoca"],
        "summary": "A Python backend role in Cluj-Napoca.",
    }
    assert fake_service.received_texts == [
        "We need a Python and FastAPI developer in Cluj-Napoca."
    ]


def test_extraction_rejects_empty_text(
    client: TestClient, fake_service: FakeExtractionService
) -> None:
    response = client.post("/api/v1/extractions", json={"text": ""})

    assert response.status_code == 422
    assert fake_service.received_texts == []


def test_extraction_rejects_missing_text(
    client: TestClient, fake_service: FakeExtractionService
) -> None:
    response = client.post("/api/v1/extractions", json={})

    assert response.status_code == 422
    assert fake_service.received_texts == []


def test_extraction_maps_provider_error_to_503(
    client: TestClient, fake_service: FakeExtractionService
) -> None:
    fake_service.error = GoogleAPIError(
        503, {"error": {"code": 503, "message": "down", "status": "UNAVAILABLE"}}
    )

    response = client.post("/api/v1/extractions", json={"text": "Some text"})

    assert response.status_code == 503
    assert response.json() == {"detail": "AI provider is temporarily unavailable."}


def test_openapi_contract_is_unchanged() -> None:
    """Paths, methods, schemas and status codes match the pre-refactor snapshot."""
    expected = json.loads(OPENAPI_SNAPSHOT.read_text())
    actual = json.loads(json.dumps(app.openapi(), sort_keys=True))

    assert actual == expected


def test_app_imports_without_llm_configuration(tmp_path: Path) -> None:
    """Importing the app must not require API keys or a local .env file.

    Runs in a fresh interpreter, from an empty directory (no .env to find),
    with the Gemini variables removed from the environment.
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in {"GEMINI_API_KEY", "GEMINI_MODEL"}
    }
    env["PYTHONPATH"] = str(PROJECT_ROOT)

    result = subprocess.run(
        [sys.executable, "-c", "import findora.main as main; print(main.app.title)"],
        check=False,
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "Findora API"
