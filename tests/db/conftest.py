"""PostgreSQL test fixtures.

- FINDORA_TEST_DATABASE_URL points at a dedicated test database (never dev).
- Missing/unreachable database: tests are skipped with a reason, unless
  FINDORA_REQUIRE_DB_TESTS=1 (CI, Docker `test` service), where they fail.
- Each test runs in a transaction that is rolled back afterwards.
"""

import os
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

MIGRATIONS_LOCATION = "findora.persistence:migrations"


def _database_unavailable(reason: str) -> None:
    if os.environ.get("FINDORA_REQUIRE_DB_TESTS") == "1":
        pytest.fail(f"{reason} (FINDORA_REQUIRE_DB_TESTS=1: database tests must run)")
    pytest.skip(reason)


def is_test_database_name(name: str) -> bool:
    """Migration tests run `downgrade base`: only clearly-named test databases."""
    return name.endswith("_test") or name.startswith("test_")


def alembic_config(database_url: str) -> Config:
    """Alembic config for tests, mirroring `[tool.alembic]` in pyproject.toml."""
    config = Config()
    config.set_main_option("script_location", MIGRATIONS_LOCATION)
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def test_database_url() -> str:
    url = os.environ.get("FINDORA_TEST_DATABASE_URL")
    if not url:
        _database_unavailable("FINDORA_TEST_DATABASE_URL is not set")
        raise AssertionError("unreachable")

    database_name = make_url(url).database or ""
    if not is_test_database_name(database_name):
        pytest.fail(
            f"Refusing to run destructive tests on database {database_name!r}: "
            "the test database name must end with '_test' or start with 'test_'."
        )

    probe = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 3})
    try:
        with probe.connect():
            pass
    except OperationalError as exc:
        _database_unavailable(f"Test database unreachable ({type(exc).__name__})")
    finally:
        probe.dispose()
    return url


@pytest.fixture(scope="session")
def migrated_engine(test_database_url: str) -> Iterator[Engine]:
    """Engine for the test database, migrated to the latest revision."""
    command.upgrade(alembic_config(test_database_url), "head")
    engine = create_engine(test_database_url, poolclass=NullPool)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(migrated_engine: Engine) -> Iterator[Session]:
    """A session inside an outer transaction that is always rolled back."""
    connection = migrated_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
