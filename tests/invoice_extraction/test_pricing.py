"""The price table: sourced, dated, and no estimate for unknown models."""

from datetime import date
from decimal import Decimal

import pytest

from findora.invoice_extraction.pricing import (
    PRICE_TABLE_VERSION,
    PRICES,
    estimate_cost,
)


def test_every_price_records_its_source_and_check_date() -> None:
    assert PRICES
    for price in PRICES.values():
        assert price.source_url.startswith("https://")
        assert price.checked_on <= date.fromisoformat(PRICE_TABLE_VERSION)
        assert price.currency == "USD"


def test_known_model_cost() -> None:
    estimate = estimate_cost("anthropic", "claude-haiku-5-5", 2_000, 1_000)

    assert estimate is not None
    # 2,000 x $0.10/M + 1,000 x $0.50/M
    assert estimate.amount == Decimal("0.0007")
    assert estimate.currency == "USD"
    assert estimate.price_table_version == PRICE_TABLE_VERSION


def test_long_prompt_price_applies_to_the_whole_request() -> None:
    at_threshold = estimate_cost("anthropic", "claude-haiku-5-5", 100_000, 0)
    above = estimate_cost("anthropic", "claude-haiku-5-5", 100_001, 1_000)

    assert at_threshold is not None and above is not None
    assert at_threshold.amount == Decimal("0.01")
    assert above.amount == (
        Decimal(100_001) * Decimal("0.50") + Decimal(1_000) * Decimal("2.50")
    ) / Decimal(1_000_000)


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("anthropic", "claude-unknown-9"),
        ("google_genai", "gemini-3.8-flash"),  # not verified: no estimate
        ("google_genai", "claude-haiku-5-5"),  # the provider is part of the key
    ],
)
def test_unknown_model_gets_no_estimate(provider: str, model: str) -> None:
    assert estimate_cost(provider, model, 1_000, 1_000) is None
