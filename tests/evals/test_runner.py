"""Caps, failures, the dataset loader and the CLI. No LLM is ever called."""

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from findora.config import get_settings
from findora.evals import run
from findora.evals.budget import BudgetError, Caps, estimate_call_cost
from findora.evals.dataset import DatasetError, EvalDocument, load_dataset
from findora.evals.runner import EvalResult, PreparedDocument, run_evaluation
from findora.invoice_extraction.errors import UnusableExtractionError
from findora.invoice_extraction.service import InvoiceExtraction
from findora.reading import read_pdf
from findora.text_extraction.errors import ProviderUnavailableError
from tests.invoice_extraction.helpers import DATASET_DIR


@pytest.fixture(scope="module")
def prepared() -> list[PreparedDocument]:
    """The smoke split, each document estimated at 10 cents."""
    return [
        PreparedDocument(document, read_pdf(document.pdf), Decimal("0.10"))
        for document in load_dataset(DATASET_DIR, "smoke").documents
    ]


def _evaluate(
    prepared: list[PreparedDocument], error: Exception | None = None, **caps: object
) -> EvalResult:
    """Run the fake extractor; the second document raises `error`, if given."""

    def extract(document: EvalDocument, text: str) -> InvoiceExtraction:
        if error is not None and document.document_id == "0002":
            raise error
        return run.fake_extract(document, text)

    return run_evaluation(prepared, extract, Caps(**caps))  # type: ignore[arg-type]


def test_a_complete_run_is_not_partial(prepared: list[PreparedDocument]) -> None:
    result = _evaluate(prepared)
    assert len(result.documents) == 5
    assert result.stop_reason is None
    assert result.preflight_estimate == Decimal("0.50")


@pytest.mark.parametrize("cap", ["max_docs", "max_calls"])
def test_count_caps_stop_the_run(prepared: list[PreparedDocument], cap: str) -> None:
    result = _evaluate(prepared, **{cap: 2})
    assert len(result.documents) == 2
    assert result.stop_reason == cap
    assert result.preflight_estimate == Decimal("0.20")


def test_a_run_over_the_cost_cap_does_not_start(
    prepared: list[PreparedDocument],
) -> None:
    with pytest.raises(BudgetError, match="exceeds the cap"):
        _evaluate(prepared, max_cost=Decimal("0.49"))


def test_the_cost_cap_stops_a_run_that_costs_more_than_estimated(
    prepared: list[PreparedDocument],
) -> None:
    def expensive(document: EvalDocument, text: str) -> InvoiceExtraction:
        extraction = run.fake_extract(document, text)
        metering = extraction.metering
        object.__setattr__(metering, "estimated_cost", Decimal("0.25"))
        return extraction

    result = run_evaluation(prepared, expensive, Caps())
    assert result.stop_reason == "max_cost"
    assert len(result.documents) == 2


def test_an_unusable_answer_counts_as_missing_and_is_still_paid_for(
    prepared: list[PreparedDocument],
) -> None:
    metering = run.fake_extract(prepared[0].document, "").metering
    result = _evaluate(prepared, UnusableExtractionError("refusal", metering, ""))
    failed = result.documents[1]
    assert failed.failure == "unusable output: refusal"
    assert failed.estimated_cost == metering.estimated_cost
    assert len(failed.score.errors) == len(failed.score.fields)
    assert len(result.documents) == 5


def test_a_failure_without_usage_is_charged_at_its_estimate(
    prepared: list[PreparedDocument],
) -> None:
    result = _evaluate(prepared, ProviderUnavailableError("down"))
    assert result.documents[1].failure == "ProviderUnavailableError"
    assert result.estimated_cost == Decimal("0.10")
    assert result.stop_reason is None


def test_an_unexpected_error_keeps_the_partial_result(
    prepared: list[PreparedDocument],
) -> None:
    result = _evaluate(prepared, RuntimeError("secret detail"))
    assert len(result.documents) == 1
    assert result.stop_reason == "error: RuntimeError"
    with pytest.raises(RuntimeError):
        _evaluate(prepared[1:], RuntimeError("first document"))


def test_an_interrupted_run_keeps_the_paid_results(
    prepared: list[PreparedDocument],
) -> None:
    def interrupted(document: EvalDocument, text: str) -> InvoiceExtraction:
        if document.document_id == "0003":
            raise KeyboardInterrupt
        return run.fake_extract(document, text)

    result = run_evaluation(prepared, interrupted, Caps())
    assert len(result.documents) == 2
    assert result.stop_reason == "error: KeyboardInterrupt"


def test_the_estimate_uses_the_output_cap_and_refuses_unknown_models() -> None:
    def estimate(tokens: int, model: str = "claude-haiku-5-5") -> Decimal:
        return estimate_call_cost(
            "text", provider="anthropic", model=model, max_output_tokens=tokens
        )

    assert estimate(2_000_000) - estimate(1_000_000) == Decimal("0.50")
    with pytest.raises(BudgetError, match="No price"):
        estimate(1, model="unknown")


def test_the_loader_checks_hashes_and_split_names(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="Unknown split"):
        load_dataset(DATASET_DIR, "nope")
    copy = shutil.copytree(DATASET_DIR, tmp_path / "v1")
    (copy / "0001.json").write_text("{}", encoding="utf-8")
    with pytest.raises(DatasetError, match="hash"):
        load_dataset(copy, "smoke")


def test_fake_run_writes_a_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--fake", "--dataset", str(DATASET_DIR), "--out", str(tmp_path)]
    assert run.main(args) == 0

    (json_path,) = tmp_path.glob("*_fake.json")
    report = json.loads(json_path.read_text(encoding="utf-8"))
    metadata, totals = report["metadata"], report["totals"]
    assert metadata["split"] == "smoke"
    assert metadata["layouts"] == "standard-v1"
    assert metadata["partial"] is False
    # The defaults of ADR-0002.
    assert (metadata["max_docs"], metadata["max_calls"]) == (5, 5)
    assert metadata["max_cost_usd"] == "0.50"
    assert {"git_sha", "git_dirty", "reader", "prompt_version"} <= metadata.keys()
    assert totals["documents"] == 5
    assert totals["exact_match_documents"] == 0
    assert (totals["fields"]["wrong"], totals["fields"]["missing"]) == (5, 5)
    assert report["fields"]["invoice_number"]["accuracy"] == 0
    assert report["fields"]["bank.bic"]["completeness"] == 0
    assert report["fields"]["gross_total"]["accuracy"] == 1

    markdown = json_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "## Limitations" in markdown
    assert "hardly tests hallucination" in markdown
    assert "Costs are **estimated**" in markdown
    assert "pre-flight estimate $0.0000" in capsys.readouterr().out


def test_the_estimate_is_printed_before_the_first_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    printed_before_call: list[str] = []
    fake = run.fake_extract

    def recording(document: EvalDocument, text: str) -> InvoiceExtraction:
        printed_before_call.append(capsys.readouterr().out)
        return fake(document, text)

    monkeypatch.setattr(run, "fake_extract", recording)
    args = ["--fake", "--dataset", str(DATASET_DIR), "--out", str(tmp_path)]
    assert run.main(args) == 0
    assert "pre-flight estimate" in printed_before_call[0]
    assert "cap $0.50" in printed_before_call[0]


def test_a_real_run_needs_the_opt_in(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*_: object) -> None:
        raise AssertionError("no model may be built")

    monkeypatch.delenv("FINDORA_ALLOW_PAID_CALLS", raising=False)
    monkeypatch.setattr(run, "build_invoice_extractor", fail)
    assert run.main(["--dataset", str(DATASET_DIR)]) == 2
    assert "FINDORA_ALLOW_PAID_CALLS=1" in capsys.readouterr().err


class _FakeExtractor:
    """Stands in for `InvoiceExtractor`: no model, a fixed answer."""

    def __init__(self, extraction: InvoiceExtraction) -> None:
        self._extraction = extraction

    def extract(self, _text: str) -> InvoiceExtraction:
        return self._extraction


@pytest.mark.parametrize(("max_cost", "exit_code"), [("0.50", 0), ("0.0001", 2)])
def test_the_real_provider_branch_with_a_fake_extractor(
    prepared: list[PreparedDocument],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    max_cost: str,
    exit_code: int,
) -> None:
    monkeypatch.setenv("FINDORA_ALLOW_PAID_CALLS", "1")
    monkeypatch.setenv("FINDORA_LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("FINDORA_LLM_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("FINDORA_LLM_EFFORT", "low")
    get_settings.cache_clear()
    extraction = run.fake_extract(prepared[0].document, "")
    monkeypatch.setattr(
        run, "build_invoice_extractor", lambda _settings: _FakeExtractor(extraction)
    )
    args = ["--dataset", str(DATASET_DIR), "--out", str(tmp_path)]
    try:
        assert run.main([*args, "--max-cost", max_cost]) == exit_code
    finally:
        get_settings.cache_clear()

    reports = list(tmp_path.glob("*_claude-haiku-5-5.json"))
    assert len(reports) == (1 if exit_code == 0 else 0)
    for path in reports:
        report = json.loads(path.read_text(encoding="utf-8"))
        assert report["metadata"]["provider"] == "anthropic"
        assert report["metadata"]["effort"] == "low"
        assert report["metadata"]["max_output_tokens"] == 4096
        assert Decimal(report["totals"]["preflight_estimate_usd"]) > 0


@pytest.mark.parametrize("value", ["abc", "0", "-1", "Infinity", "NaN"])
def test_max_cost_must_be_a_positive_finite_amount(value: str) -> None:
    with pytest.raises(SystemExit):
        run.main(["--fake", "--max-cost", value])
