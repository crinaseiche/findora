"""Alembic migrations round-trip cleanly on the test database."""

from alembic import command
from sqlalchemy import Engine, inspect

from tests.db.conftest import alembic_config


def test_upgrade_downgrade_upgrade_round_trip(
    test_database_url: str, migrated_engine: Engine
) -> None:
    config = alembic_config(test_database_url)

    assert "documents" in inspect(migrated_engine).get_table_names()

    command.downgrade(config, "base")
    assert "documents" not in inspect(migrated_engine).get_table_names()

    command.upgrade(config, "head")
    assert "documents" in inspect(migrated_engine).get_table_names()


def test_models_match_latest_migration(migrated_engine: Engine) -> None:
    """The ORM model and the migration define the same columns."""
    from findora.persistence.models import Document

    columns = {c["name"] for c in inspect(migrated_engine).get_columns("documents")}

    assert columns == set(Document.__table__.columns.keys())
