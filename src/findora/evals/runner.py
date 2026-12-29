"""Runs an extractor over a dataset split within the caps, and scores it."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from findora.evals.budget import BudgetError, Caps
from findora.evals.dataset import EvalDocument
from findora.evals.metrics import DocumentScore, score_document
from findora.invoice_extraction.errors import UnusableExtractionError
from findora.invoice_extraction.mapper import InvalidValue
from findora.invoice_extraction.metering import Metering
from findora.invoice_extraction.service import InvoiceExtraction
from findora.invoices.models import Invoice
from findora.reading import ReadDocument
from findora.text_extraction.errors import (
    InvalidProviderResponseError,
    ProviderUnavailableError,
)

ExtractFn = Callable[[EvalDocument, str], InvoiceExtraction]


@dataclass(frozen=True)
class PreparedDocument:
    """A document that has been read and priced, before any LLM call."""

    document: EvalDocument
    read: ReadDocument
    estimate: Decimal


@dataclass(frozen=True)
class DocumentResult:
    document_id: str
    page_count: int
    read_ms: float
    score: DocumentScore
    extracted: Invoice
    invalid_values: tuple[InvalidValue, ...]
    latency_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    estimated_cost: Decimal
    failure: str | None


@dataclass(frozen=True)
class EvalResult:
    documents: tuple[DocumentResult, ...]
    preflight_estimate: Decimal
    # None when the whole split was evaluated.
    stop_reason: str | None

    @property
    def estimated_cost(self) -> Decimal:
        return sum((d.estimated_cost for d in self.documents), Decimal(0))


def preflight(prepared: list[PreparedDocument], caps: Caps) -> Decimal:
    """Total estimate for the documents the caps allow; refuses to exceed the cap."""
    selected = prepared[: min(caps.max_docs, caps.max_calls)]
    total = sum((item.estimate for item in selected), Decimal(0))
    if total > caps.max_cost:
        raise BudgetError(
            f"The pre-flight estimate ${total:.4f} exceeds the cap ${caps.max_cost}."
        )
    return total


def _run_one(item: PreparedDocument, extract: ExtractFn) -> DocumentResult:
    metering: Metering | None = None
    invoice, invalid, failure = Invoice(), (), None
    try:
        extraction = extract(item.document, item.read.text)
        metering, invoice = extraction.metering, extraction.invoice
        invalid = extraction.invalid_values
    except UnusableExtractionError as exc:
        metering, failure = exc.metering, f"unusable output: {exc.reason}"
    except (InvalidProviderResponseError, ProviderUnavailableError) as exc:
        failure = type(exc).__name__
    cost = metering.estimated_cost if metering else None
    return DocumentResult(
        document_id=item.document.document_id,
        page_count=item.read.page_count,
        read_ms=item.read.elapsed_ms,
        score=score_document(
            item.document.gold, invoice, {v.field: v.value for v in invalid}
        ),
        extracted=invoice,
        invalid_values=invalid,
        latency_ms=metering.latency_ms if metering else None,
        input_tokens=metering.input_tokens if metering else None,
        output_tokens=metering.output_tokens if metering else None,
        # Unknown usage may still have been billed: count the full estimate.
        estimated_cost=item.estimate if cost is None else cost,
        failure=failure,
    )


def run_evaluation(
    prepared: list[PreparedDocument], extract: ExtractFn, caps: Caps
) -> EvalResult:
    """Evaluate in order, stopping before a document would exceed a cap.

    A failed document counts as fully missing and the run continues. Any
    other error (for example a rejected API key) stops the run; the results so
    far are kept, unless there are none, in which case the error propagates.
    """
    estimate = preflight(prepared, caps)
    results: list[DocumentResult] = []
    spent = Decimal(0)
    stop_reason: str | None = None
    for item in prepared:
        if len(results) >= caps.max_docs:
            stop_reason = "max_docs"
        elif len(results) >= caps.max_calls:
            stop_reason = "max_calls"
        elif spent + item.estimate > caps.max_cost:
            stop_reason = "max_cost"
        if stop_reason is not None:
            break
        try:
            result = _run_one(item, extract)
        except (Exception, KeyboardInterrupt) as exc:
            # Ctrl-C too: the results so far have been paid for.
            if not results:
                raise
            stop_reason = f"error: {type(exc).__name__}"
            break
        results.append(result)
        spent += result.estimated_cost
    return EvalResult(tuple(results), estimate, stop_reason)
