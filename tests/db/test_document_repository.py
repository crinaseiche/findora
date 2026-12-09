"""DocumentRepository against a real PostgreSQL test database."""

import uuid
from datetime import datetime

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from findora.persistence.models import Document
from findora.persistence.repositories import DocumentRepository


def _document(sha256: str = "a" * 64) -> Document:
    return Document(
        original_filename="invoice-0001.pdf",
        sha256=sha256,
        storage_path=f"documents/{sha256}.pdf",
        content_type="application/pdf",
        size_bytes=12_345,
    )


def test_add_and_get_document(db_session: Session) -> None:
    repository = DocumentRepository(db_session)

    saved = repository.add(_document())
    db_session.expire_all()  # force a real reload from the database
    loaded = repository.get(saved.id)

    assert loaded is not None
    assert isinstance(loaded.id, uuid.UUID)
    assert loaded.original_filename == "invoice-0001.pdf"
    assert loaded.size_bytes == 12_345
    assert loaded.page_count is None
    assert isinstance(loaded.uploaded_at, datetime)
    assert loaded.uploaded_at.tzinfo is not None


def test_get_by_sha256(db_session: Session) -> None:
    repository = DocumentRepository(db_session)
    saved = repository.add(_document(sha256="b" * 64))

    assert repository.get_by_sha256("b" * 64) == saved
    assert repository.get_by_sha256("c" * 64) is None


def test_get_unknown_id_returns_none(db_session: Session) -> None:
    assert DocumentRepository(db_session).get(uuid.uuid4()) is None


def test_duplicate_sha256_violates_unique_constraint(db_session: Session) -> None:
    repository = DocumentRepository(db_session)
    repository.add(_document(sha256="d" * 64))

    with pytest.raises(IntegrityError, match="uq_documents_sha256"):
        repository.add(_document(sha256="d" * 64))
