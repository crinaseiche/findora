"""Engine, session and health helpers, wired into FastAPI as dependencies."""

import logging
from collections.abc import Iterator
from enum import StrEnum
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from findora.config import Settings, get_settings

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 3


class DatabaseStatus(StrEnum):
    OK = "ok"
    UNAVAILABLE = "unavailable"
    NOT_CONFIGURED = "not_configured"


@lru_cache(maxsize=4)
def create_db_engine(database_url: str) -> Engine:
    """One pooled engine per URL for the whole process."""
    return create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
    )


def get_engine(settings: Annotated[Settings, Depends(get_settings)]) -> Engine | None:
    """The application engine, or None when DATABASE_URL is not configured."""
    if settings.database_url is None:
        return None
    database_url = settings.database_url.get_secret_value()
    if make_url(database_url).get_backend_name() != "postgresql":
        # Only PostgreSQL is supported (ADR-0005); other drivers/options differ.
        raise ValueError("DATABASE_URL must point to a PostgreSQL database.")
    return create_db_engine(database_url)


def get_session(
    engine: Annotated[Engine | None, Depends(get_engine)],
) -> Iterator[Session]:
    """One session per request (unit of work), always closed afterwards."""
    if engine is None:
        raise RuntimeError("DATABASE_URL is not configured.")
    with _session_factory(engine)() as session:
        yield session


@lru_cache(maxsize=4)
def _session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def check_database(engine: Engine | None) -> DatabaseStatus:
    """Run `SELECT 1`; never raises."""
    if engine is None:
        return DatabaseStatus.NOT_CONFIGURED
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return DatabaseStatus.UNAVAILABLE
    return DatabaseStatus.OK


def get_database_status(
    settings: Annotated[Settings, Depends(get_settings)],
) -> DatabaseStatus:
    """Never raises: configuration and connection errors become a status.

    A malformed DATABASE_URL must not turn the liveness endpoint into a 500.
    """
    try:
        engine = get_engine(settings)
    except (SQLAlchemyError, ValueError) as exc:  # ArgumentError, bad port, ...
        logger.warning("Invalid DATABASE_URL: %s", type(exc).__name__)
        return DatabaseStatus.UNAVAILABLE
    return check_database(engine)
