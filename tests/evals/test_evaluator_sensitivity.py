"""Can the evaluator be trusted when it reports 100%?

- Every field, corrupted alone, must produce exactly one error of the right kind.
  The starting point is a simulated perfect answer in the LLM schema's format, so
  the mapper is covered too.
- The extractor must receive the PDF text and nothing derived from the gold.
"""

from pathlib import Path
from typing import Any

import pytest

from findora.config import get_settings
from findora.evals import run
from findora.evals.dataset import load_dataset
from findora.evals.metrics import DocumentScore, Outcome, score_document
from findora.invoice_extraction.mapper import map_extracted_invoice
from findora.invoice_extraction.schema import ExtractedInvoice
from findora.invoices.models import Invoice
from findora.reading import read_pdf
from tests.invoice_extraction.helpers import (
    DATASET_DIR,
    extracted_from_gold,
    gold_record,
)

# A different but well-formed value for each kind of field.
OTHER_DATE = "2031-12-31"
OTHER_AMOUNT = "987654.32"
OTHER_TEXT = "Something else"


def _leaves(value: Any, keys: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    if isinstance(value, dict):
        return [leaf for k, v in value.items() for leaf in _leaves(v, (*keys, k))]
    if isinstance(value, list):
        return _leaves(value[0], (*keys, 0))  # the first line stands for all
    return [keys]


def _path(keys: tuple[Any, ...]) -> str:
    return "".join(f"[{k}]" if isinstance(k, int) else f".{k}" for k in keys)[1:]


def _set(value: Any, keys: tuple[Any, ...], new: Any) -> None:
    for key in keys[:-1]:
        value = value[key]
    value[keys[-1]] = new


def _other(keys: tuple[Any, ...]) -> str:
    name = str(keys[-1])
    if name.endswith("_date"):
        return OTHER_DATE
    if name.endswith(("_total", "_amount")) or name in {
        "quantity",
        "unit_price",
        "vat_rate",
    }:
        return OTHER_AMOUNT
    return OTHER_TEXT


FIELDS = _leaves(extracted_from_gold("0001").model_dump())


def _score(gold: dict[str, Any], answer: dict[str, Any]) -> DocumentScore:
    mapped = map_extracted_invoice(ExtractedInvoice.model_validate(answer))
    unusable = {value.field: value.value for value in mapped.invalid_values}
    return score_document(Invoice.model_validate(gold), mapped.invoice, unusable)


def test_the_fields_under_test_are_all_invoice_fields() -> None:
    assert len(FIELDS) == 23 + 5


@pytest.mark.parametrize("keys", FIELDS, ids=_path)
@pytest.mark.parametrize("outcome", ["wrong", "missing", "hallucinated"])
def test_one_corrupted_field_gives_exactly_one_error(
    keys: tuple[Any, ...], outcome: str
) -> None:
    gold = gold_record("0001")["gold"]
    answer = extracted_from_gold("0001").model_dump()
    assert _score(gold, answer).exact_match

    if outcome == "wrong":
        _set(answer, keys, _other(keys))
    elif outcome == "missing":
        _set(answer, keys, "")
    else:  # the document does not have the field, the model reports one anyway
        _set(gold, keys, None)

    score = _score(gold, answer)
    assert not score.exact_match
    assert [(e.path, e.outcome) for e in score.errors] == [
        (_path(keys), Outcome(outcome))
    ]


def test_invented_and_dropped_lines_are_detected() -> None:
    gold = gold_record("0001")["gold"]
    invented = extracted_from_gold("0001").model_dump()
    invented["line_items"].append(dict(invented["line_items"][0]))
    errors = _score(gold, invented).errors
    assert [e.outcome for e in errors] == [Outcome.HALLUCINATED] * 5

    dropped = extracted_from_gold("0001").model_dump()
    dropped["line_items"].pop()
    errors = _score(gold, dropped).errors
    assert [e.outcome for e in errors] == [Outcome.MISSING] * 5


def test_a_real_run_gives_the_extractor_only_the_pdf_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    received: list[tuple[Any, ...]] = []
    documents = load_dataset(DATASET_DIR, "smoke").documents

    class RecordingExtractor:
        def extract(self, *args: Any) -> Any:
            received.append(args)
            return run.fake_extract(documents[0], "")

    monkeypatch.setenv("FINDORA_ALLOW_PAID_CALLS", "1")
    monkeypatch.setenv("FINDORA_LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("FINDORA_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setattr(
        run, "build_invoice_extractor", lambda _settings: RecordingExtractor()
    )
    get_settings.cache_clear()
    try:
        assert run.main(["--dataset", str(DATASET_DIR), "--out", str(tmp_path)]) == 0
    finally:
        get_settings.cache_clear()
    assert received == [(read_pdf(document.pdf).text,) for document in documents]
