"""Builders for extraction test data, derived from the gold dataset."""

import json
from pathlib import Path
from typing import Any

from findora.invoice_extraction.schema import ExtractedInvoice

DATASET_DIR = Path(__file__).resolve().parents[2] / "datasets" / "invoices" / "v1"


def gold_record(document_id: str) -> dict[str, Any]:
    return json.loads((DATASET_DIR / f"{document_id}.json").read_text("utf-8"))


def extracted_from_gold(document_id: str) -> ExtractedInvoice:
    """What a perfect model would return for a dataset invoice: all strings."""

    def as_strings(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: as_strings(item) for key, item in value.items()}
        if isinstance(value, list):
            return [as_strings(item) for item in value]
        return "" if value is None else str(value)

    return ExtractedInvoice.model_validate(as_strings(gold_record(document_id)["gold"]))
