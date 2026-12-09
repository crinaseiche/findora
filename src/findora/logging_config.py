"""Logging setup for the `findora` logger namespace."""

import logging

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging(level: str) -> None:
    """Attach a stream handler to the `findora` logger (idempotent).

    Only the application's own namespace is configured, so uvicorn and library
    loggers keep their own settings.
    """
    logger = logging.getLogger("findora")
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        logger.addHandler(handler)
    logger.propagate = False
