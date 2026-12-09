"""/health reports "ok" against the real PostgreSQL test database."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from findora.config import Settings, get_settings
from findora.main import app


@pytest.fixture
def health_client() -> Iterator[TestClient]:
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def test_health_with_real_test_database(
    health_client: TestClient, test_database_url: str
) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, database_url=SecretStr(test_database_url)
    )

    response = health_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
