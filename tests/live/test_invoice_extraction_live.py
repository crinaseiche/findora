"""Live smoke test: ONE real, paid extraction of dataset invoice 0001 (ADR-0002).

Runs only with `-m live` **and** FINDORA_ALLOW_PAID_CALLS=1, after the owner
has approved the run. Credentials and model come from the repository's env
file (`Settings` reads it), never from the test.
"""

import os
from decimal import Decimal
from pathlib import Path

import pytest

from findora.config import Settings
from findora.invoice_extraction.service import build_invoice_extractor
from findora.reading import read_pdf
from tests.invoice_extraction.helpers import DATASET_DIR, gold_record

REPO_ROOT = Path(__file__).resolve().parents[2]
# The smoke test must stay far below the $0.50 evaluation cap.
MAX_ESTIMATED_COST_USD = Decimal("0.05")

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.environ.get("FINDORA_ALLOW_PAID_CALLS") != "1",
        reason="paid call: needs -m live, FINDORA_ALLOW_PAID_CALLS=1 and owner approval",
    ),
]


def test_live_smoke_extracts_invoice_0001(capsys: pytest.CaptureFixture[str]) -> None:
    # The autouse fixture runs tests from an empty directory, so point Settings
    # at the repository's env file explicitly.
    settings = Settings(_env_file=REPO_ROOT / ".env")
    extractor = build_invoice_extractor(settings)
    document = read_pdf((DATASET_DIR / "0001.pdf").read_bytes())
    gold = gold_record("0001")["gold"]

    extraction = extractor.extract(document.text)

    metering = extraction.metering
    with capsys.disabled():
        print(
            f"\n[live] {metering.provider}/{metering.model} "
            f"prompt={metering.prompt_version} "
            f"effort={settings.findora_llm_effort or 'default'} "
            f"tokens in/out={metering.input_tokens}/{metering.output_tokens} "
            f"latency={metering.latency_ms:.0f} ms "
            f"estimated cost={metering.estimated_cost} {metering.cost_currency} "
            f"missing={list(extraction.missing_fields)} "
            f"invalid={[v.field for v in extraction.invalid_values]}"
        )

    assert extraction.invoice.invoice_number == gold["invoice_number"]
    assert extraction.invoice.gross_total == Decimal(gold["gross_total"])
    assert metering.estimated_cost is not None
    assert metering.estimated_cost < MAX_ESTIMATED_COST_USD
