"""Deterministic scoring of an extracted `Invoice` against the gold invoice.

Every field gets exactly one outcome:

| Gold | Extracted | Outcome |
|---|---|---|
| value | equal after normalisation | `correct` |
| value | a different value | `wrong` |
| value | nothing, or an unusable format | `missing` |
| nothing | nothing | `correct_absent` |
| nothing | a value, in any format | `hallucinated` |

Normalisation: strings are case-folded with whitespace collapsed, IBANs are
compared without spaces, amounts as `Decimal` and dates as `date`.

Line items are compared by position. All fields of an extra line are
`hallucinated`; all fields of a line that was not extracted are `missing`.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from findora.invoices.identifiers import normalise_iban
from findora.invoices.models import Invoice, LineItem

_LINE_INDEX = re.compile(r"\[\d+\]")


class Outcome(StrEnum):
    CORRECT = "correct"
    WRONG = "wrong"
    MISSING = "missing"
    CORRECT_ABSENT = "correct_absent"
    HALLUCINATED = "hallucinated"


@dataclass(frozen=True)
class FieldScore:
    path: str
    outcome: Outcome
    gold: str | None
    extracted: str | None

    @property
    def field(self) -> str:
        """The path without line indexes, e.g. `line_items[].quantity`."""
        return _LINE_INDEX.sub("[]", self.path)

    @property
    def is_error(self) -> bool:
        return self.outcome not in (Outcome.CORRECT, Outcome.CORRECT_ABSENT)


@dataclass(frozen=True)
class DocumentScore:
    fields: tuple[FieldScore, ...]
    gold_line_count: int
    extracted_line_count: int

    @property
    def errors(self) -> tuple[FieldScore, ...]:
        return tuple(score for score in self.fields if score.is_error)

    @property
    def exact_match(self) -> bool:
        return not self.errors and self.gold_line_count == self.extracted_line_count


@dataclass(frozen=True)
class FieldSummary:
    """Counts for one field, or for all fields together."""

    gold_values: int
    correct: int
    wrong: int
    missing: int
    hallucinated: int
    # Fields that are empty in the gold: the only existing fields in which a
    # value could be invented. With zero of them, "no hallucinations" says little.
    absent_in_gold: int

    @property
    def accuracy(self) -> float | None:
        """Share of the gold values that were extracted correctly."""
        return self.correct / self.gold_values if self.gold_values else None

    @property
    def completeness(self) -> float | None:
        """Share of the gold values for which any usable value was extracted."""
        if not self.gold_values:
            return None
        return (self.correct + self.wrong) / self.gold_values


def _flatten(value: Any, path: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        prefix = f"{path}." if path else ""
        return {
            leaf: item
            for key, child in value.items()
            for leaf, item in _flatten(child, f"{prefix}{key}").items()
        }
    if isinstance(value, list):
        return {
            leaf: item
            for index, child in enumerate(value)
            for leaf, item in _flatten(child, f"{path}[{index}]").items()
        }
    return {path: value}


def _normalise(path: str, value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if path == "bank.iban":
        return normalise_iban(value)
    return " ".join(value.split()).casefold()


def _outcome(path: str, gold: Any, extracted: Any) -> Outcome:
    if gold is None:
        return Outcome.CORRECT_ABSENT if extracted is None else Outcome.HALLUCINATED
    if extracted is None:
        return Outcome.MISSING
    if _normalise(path, gold) == _normalise(path, extracted):
        return Outcome.CORRECT
    return Outcome.WRONG


def score_document(
    gold: Invoice, extracted: Invoice, unusable: Mapping[str, str] | None = None
) -> DocumentScore:
    """Score every field. For a failed extraction, pass an empty `Invoice()`.

    `unusable` maps the paths of values in an invalid format, which are `None` in
    `extracted`, to the original text.
    """
    unusable = unusable or {}
    gold_count, extracted_count = len(gold.line_items), len(extracted.line_items)
    gold_values = _flatten(gold.model_dump())
    extracted_values = _flatten(extracted.model_dump())
    # An empty list flattens to nothing, so only real lines add paths.
    paths = list(dict.fromkeys([*gold_values, *extracted_values]))
    fields = []
    for path in paths:
        gold_value, value = gold_values.get(path), extracted_values.get(path)
        outcome = _outcome(path, gold_value, value)
        shown = None if value is None else str(value)
        if path in unusable:
            shown = f"{unusable[path]} (unusable format)"
            if gold_value is None:
                outcome = Outcome.HALLUCINATED
        fields.append(
            FieldScore(
                path=path,
                outcome=outcome,
                gold=None if gold_value is None else str(gold_value),
                extracted=shown,
            )
        )
    # An extra line with only empty fields has no field error, but it is still
    # caught by the line counts in `exact_match`.
    return DocumentScore(tuple(fields), gold_count, extracted_count)


def summarise(scores: Iterable[FieldScore]) -> FieldSummary:
    outcomes = [score.outcome for score in scores]
    correct = outcomes.count(Outcome.CORRECT)
    wrong = outcomes.count(Outcome.WRONG)
    missing = outcomes.count(Outcome.MISSING)
    hallucinated = outcomes.count(Outcome.HALLUCINATED)
    return FieldSummary(
        gold_values=correct + wrong + missing,
        correct=correct,
        wrong=wrong,
        missing=missing,
        hallucinated=hallucinated,
        absent_in_gold=outcomes.count(Outcome.CORRECT_ABSENT) + hallucinated,
    )


def summarise_by_field(documents: Iterable[DocumentScore]) -> dict[str, FieldSummary]:
    """One summary per field name, in the order of the `Invoice` model."""
    names = _flatten(Invoice(line_items=[LineItem()]).model_dump())
    grouped: dict[str, list[FieldScore]] = {
        _LINE_INDEX.sub("[]", name): [] for name in names
    }
    for document in documents:
        for score in document.fields:
            grouped[score.field].append(score)
    return {name: summarise(scores) for name, scores in grouped.items()}
