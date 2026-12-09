"""/health database status: not_configured, unavailable, ok (T06)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from findora.config import Settings, get_settings
from findora.main import app
from findora.persistence import db
from findora.persistence.db import get_session

VALID_LOOKING_URL = "postgresql+psycopg://findora:x@db.invalid:5432/findora_test"


class FailingEngine:
    """Simulates a database that cannot be reached (no network involved)."""

    def connect(self) -> None:
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


@pytest.fixture
def health_client() -> Iterator[TestClient]:
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def _use_settings(**values: object) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, **values)


def test_health_without_database_configuration(health_client: TestClient) -> None:
    _use_settings()

    response = health_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "not_configured"}


def test_health_with_unreachable_database(
    health_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(db, "create_db_engine", lambda _url: FailingEngine())
    _use_settings(database_url=SecretStr(VALID_LOOKING_URL))

    response = health_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "unavailable"}


@pytest.mark.parametrize("url", ["", "   "])
def test_health_treats_empty_database_url_as_not_configured(
    health_client: TestClient, url: str
) -> None:
    _use_settings(database_url=url)

    response = health_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "not_configured"}


@pytest.mark.parametrize(
    "url",
    [
        "not-a-url",
        "postgresql+psycopg://findora:x@localhost:notaport/findora_test",
        "mysql://findora:x@localhost/findora_test",
        "sqlite:///findora_test.db",
    ],
)
def test_health_with_malformed_database_url(
    health_client: TestClient, url: str
) -> None:
    _use_settings(database_url=url)

    response = health_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "unavailable"}


def test_get_session_requires_configuration() -> None:
    sessions = get_session(engine=None)

    with pytest.raises(RuntimeError, match="DATABASE_URL is not configured"):
        next(sessions)
