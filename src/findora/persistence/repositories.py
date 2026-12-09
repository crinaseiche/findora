"""Repositories: the only place that builds queries for a given aggregate."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from findora.persistence.models import Document


class DocumentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, document: Document) -> Document:
        """Stage a new document and flush, so DB defaults and constraints apply.

        Committing is the caller's decision (unit of work).
        """
        self._session.add(document)
        self._session.flush()
        return document

    def get(self, document_id: uuid.UUID) -> Document | None:
        return self._session.get(Document, document_id)

    def get_by_sha256(self, sha256: str) -> Document | None:
        return self._session.scalars(
            select(Document).where(Document.sha256 == sha256)
        ).one_or_none()
