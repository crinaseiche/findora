"""Alembic environment.

Configuration lives in pyproject.toml (`[tool.alembic]`), so there is no
alembic.ini: never read ini options here. The database URL comes from
`config.attributes["database_url"]` when set programmatically (tests),
otherwise from Findora settings (`DATABASE_URL`).
"""

import logging

from alembic import context
from sqlalchemy import Connection, create_engine, pool

from findora.config import get_settings
from findora.persistence.models import Base

config = context.config
target_metadata = Base.metadata

# No alembic.ini means no fileConfig(): set up basic logging so the CLI (and
# the `migrate` container) reports which migrations ran.
if not logging.getLogger().handlers:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s"
    )


def _database_url() -> str:
    configured = config.attributes.get("database_url")
    if configured:
        return str(configured)
    settings_url = get_settings().database_url
    if settings_url is None:
        raise RuntimeError("DATABASE_URL is not configured; cannot run migrations.")
    return settings_url.get_secret_value()


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    engine = create_engine(_database_url(), poolclass=pool.NullPool)
    with engine.connect() as new_connection:
        _run(new_connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
