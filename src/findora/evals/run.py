"""Evaluation CLI: `uv run python -m findora.evals.run`.

A real run makes paid LLM calls. It needs the owner's approval and
FINDORA_ALLOW_PAID_CALLS=1 (ADR-0002). `--fake` costs nothing: it returns the
gold with fixed mistakes, to exercise the harness itself.
"""

import argparse
import os
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from findora.config import get_settings
from findora.evals.budget import BudgetError, Caps, estimate_call_cost
from findora.evals.dataset import DatasetError, EvalDocument, load_dataset
from findora.evals.report import build_report, render_markdown, write_report
from findora.evals.runner import ExtractFn, PreparedDocument, preflight, run_evaluation
from findora.invoice_extraction.metering import Metering
from findora.invoice_extraction.pricing import PRICE_TABLE_VERSION
from findora.invoice_extraction.prompts import PROMPT_VERSION
from findora.invoice_extraction.service import (
    InvoiceExtraction,
    build_invoice_extractor,
)
from findora.llm.factory import configured_model
from findora.reading import read_pdf
from findora.text_extraction.errors import ProviderNotConfiguredError

# Paths that can change a result; a report file alone does not make a run dirty.
_RESULT_PATHS = ("src", "datasets", "pyproject.toml", "uv.lock")


def _git(*args: str) -> str | None:
    try:
        completed = subprocess.run(
            ["git", *args], capture_output=True, text=True, check=True
        )
    except OSError, subprocess.CalledProcessError:
        return None
    return completed.stdout.strip()


def fake_extract(document: EvalDocument, _text: str) -> InvoiceExtraction:
    """The gold with one wrong and one missing value."""
    invoice = document.gold.model_copy(deep=True)
    invoice.invoice_number = f"{invoice.invoice_number}-X"
    invoice.bank.bic = None
    metering = Metering(
        provider="fake",
        model="fake",
        prompt_version=PROMPT_VERSION,
        latency_ms=0.0,
        input_tokens=0,
        output_tokens=0,
        estimated_cost=Decimal(0),
        cost_currency="USD",
        price_table_version=PRICE_TABLE_VERSION,
    )
    return InvoiceExtraction(invoice, ("bank.bic",), (), "", metering)


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _positive_amount(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not amount.is_finite() or amount <= 0:
        raise argparse.ArgumentTypeError("must be a positive amount")
    return amount


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    defaults = Caps()
    parser = argparse.ArgumentParser(prog="findora.evals.run")
    parser.add_argument("--dataset", type=Path, default=Path("datasets/invoices/v1"))
    parser.add_argument("--split", default="smoke")
    parser.add_argument("--out", type=Path, default=Path("evals/results"))
    parser.add_argument("--max-docs", type=_positive_int, default=defaults.max_docs)
    parser.add_argument("--max-calls", type=_positive_int, default=defaults.max_calls)
    parser.add_argument("--max-cost", type=_positive_amount, default=defaults.max_cost)
    parser.add_argument("--fake", action="store_true", help="no LLM, no cost")
    return parser.parse_args(argv)


def _run(args: argparse.Namespace) -> None:
    caps = Caps(args.max_docs, args.max_calls, args.max_cost)
    extract: ExtractFn
    if args.fake:
        provider, model, effort, max_output = "fake", "fake", None, None
        extract = fake_extract
    else:
        if os.environ.get("FINDORA_ALLOW_PAID_CALLS") != "1":
            raise BudgetError(
                "A real run makes paid LLM calls: it needs the owner's approval and "
                "FINDORA_ALLOW_PAID_CALLS=1. Use --fake for a free run."
            )
        settings = get_settings()
        provider, model = configured_model(settings)
        effort = settings.findora_llm_effort
        max_output = settings.findora_llm_max_output_tokens
        extractor = build_invoice_extractor(settings)

        def extract(_document: EvalDocument, text: str) -> InvoiceExtraction:
            return extractor.extract(text)

    dataset = load_dataset(args.dataset, args.split)
    prepared = []
    for document in dataset.documents:
        read = read_pdf(document.pdf)
        estimate = (
            Decimal(0)
            if max_output is None
            else estimate_call_cost(
                read.text,
                provider=provider,
                model=model,
                max_output_tokens=max_output,
            )
        )
        prepared.append(PreparedDocument(document, read, estimate))

    print(
        f"{provider}/{model}, split {dataset.split}: "
        f"up to {min(len(prepared), caps.max_docs, caps.max_calls)} documents, "
        f"pre-flight estimate ${preflight(prepared, caps):.4f}, cap ${caps.max_cost}",
        flush=True,
    )
    started = datetime.now(UTC)
    status = _git("status", "--porcelain", "--", *_RESULT_PATHS)
    metadata = {
        "started_at": started.isoformat(timespec="seconds"),
        "provider": provider,
        "model": model,
        "effort": effort,
        "max_output_tokens": max_output,
        "prompt_version": PROMPT_VERSION,
        "price_table_version": PRICE_TABLE_VERSION,
        "dataset_version": dataset.version,
        "split": dataset.split,
        "layouts": ", ".join(dataset.layouts),
        "reader": f"{prepared[0].read.reader} {prepared[0].read.reader_version}",
        "git_sha": _git("rev-parse", "HEAD"),
        "git_dirty": None if status is None else bool(status),
        "max_docs": caps.max_docs,
        "max_calls": caps.max_calls,
        "max_cost_usd": str(caps.max_cost),
    }
    result = run_evaluation(prepared, extract, caps)
    report = build_report(result, metadata)
    name = f"{started:%Y%m%dT%H%M%SZ}_{model}"
    path = write_report(report, args.out, name)
    print(render_markdown(report))
    print(f"Report: {path}")


def main(argv: Sequence[str] | None = None) -> int:
    try:
        _run(_parse_args(argv))
    except (BudgetError, DatasetError, ProviderNotConfiguredError) as exc:
        print(f"Not started: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
