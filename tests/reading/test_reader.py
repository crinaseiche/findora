"""The PDF reader (T08): text on dataset v1 and the domain errors."""

import json
import logging
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import pypdf
import pytest

from findora.reading import (
    MAX_PAGES,
    EncryptedPdfError,
    NotAPdfError,
    NoTextLayerError,
    ReadingError,
    TooManyPagesError,
    read_pdf,
)
from findora.reading.reader import squeeze_layout_text

DATASET_DIR = Path(__file__).resolve().parents[2] / "datasets" / "invoices" / "v1"
MANIFEST = json.loads((DATASET_DIR / "manifest.json").read_text(encoding="utf-8"))


def _grouped(iban: str) -> str:
    return " ".join(iban[i : i + 4] for i in range(0, len(iban), 4))


@pytest.mark.parametrize("entry", MANIFEST["documents"], ids=lambda e: e["document_id"])
def test_dataset_invoice_text_contains_the_key_values(entry: dict[str, Any]) -> None:
    gold = json.loads((DATASET_DIR / entry["gold"]).read_text(encoding="utf-8"))["gold"]

    document = read_pdf((DATASET_DIR / entry["pdf"]).read_bytes())

    assert document.page_count == 1
    assert gold["invoice_number"] in document.text
    assert gold["supplier"]["vat_id"] in document.text
    assert gold["customer"]["vat_id"] in document.text
    assert _grouped(gold["bank"]["iban"]) in document.text
    assert f"{Decimal(gold['gross_total']):,.2f}" in document.text


def test_line_items_stay_on_one_line_and_columns_stay_apart() -> None:
    text = read_pdf((DATASET_DIR / "0001.pdf").read_bytes()).text
    lines = text.splitlines()

    assert "1  Euro pallet 1200x800  3  22.58  19%  67.74" in lines
    assert "Nordvale Distribution GmbH  Invoice date:  10 Sep 2026" in lines


def test_result_records_reader_and_timing(one_page_pdf: bytes) -> None:
    document = read_pdf(one_page_pdf)

    assert document.text == "Invoice number: TEST-1"
    assert document.reader == "pypdf-layout"
    assert document.reader_version == pypdf.__version__
    assert document.elapsed_ms >= 0


@pytest.mark.parametrize(
    "data",
    [b"", b"hello, not a pdf", b"\x89PNG\r\n\x1a\n", b"%PDF-1.4\nnot really a pdf"],
)
def test_non_pdf_bytes_raise_not_a_pdf(data: bytes) -> None:
    with pytest.raises(NotAPdfError):
        read_pdf(data)


def test_truncated_pdf_raises_not_a_pdf() -> None:
    data = (DATASET_DIR / "0001.pdf").read_bytes()

    with pytest.raises(NotAPdfError):
        read_pdf(data[: len(data) // 3])


def test_parser_failure_logs_only_the_exception_type(
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = (DATASET_DIR / "0001.pdf").read_bytes()

    with (
        caplog.at_level(logging.DEBUG, logger="findora.reading"),
        pytest.raises(NotAPdfError),
    ):
        read_pdf(data[: len(data) // 3])

    messages = [
        r.getMessage() for r in caplog.records if r.name.startswith("findora.reading")
    ]
    assert any(m.startswith("PDF parsing failed: ") for m in messages)
    assert not any("Flantz" in m or "FKK-" in m for m in messages)


def test_encrypted_pdf_is_rejected(encrypted_pdf: bytes) -> None:
    with pytest.raises(EncryptedPdfError):
        read_pdf(encrypted_pdf)


def test_multi_page_pdf_is_rejected(two_page_pdf: bytes) -> None:
    assert MAX_PAGES == 1
    with pytest.raises(TooManyPagesError, match="2 pages"):
        read_pdf(two_page_pdf)


def test_pdf_without_text_is_rejected(blank_pdf: bytes) -> None:
    with pytest.raises(NoTextLayerError):
        read_pdf(blank_pdf)


def test_all_errors_share_a_base_class() -> None:
    for error in (NotAPdfError, EncryptedPdfError, TooManyPagesError, NoTextLayerError):
        assert issubclass(error, ReadingError)


def test_error_messages_do_not_contain_document_text(encrypted_pdf: bytes) -> None:
    with pytest.raises(EncryptedPdfError) as caught:
        read_pdf(encrypted_pdf)
    assert "Secret" not in str(caught.value)


def test_reading_never_loads_an_llm_client() -> None:
    # A fresh interpreter: other tests may already have imported LangChain.
    code = (
        "import sys, findora.reading;"
        "print(sorted(m for m in sys.modules if m.split('.')[0] in "
        "{'langchain', 'langchain_core', 'langchain_google_genai', 'google', 'anthropic'}))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"


def test_squeeze_layout_text() -> None:
    raw = "Bill to:          Invoice number:     X-1   \n\n\n\n1   Item     2\n   "

    assert squeeze_layout_text(raw) == "Bill to:  Invoice number:  X-1\n\n1  Item  2"
