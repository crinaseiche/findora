"""Versioned price table for **estimated** extraction cost (ADR-0002).

Each entry records where the price comes from and when it was checked. A model
without an entry gets no estimate (`None`), never a guess. Estimates are always
labelled as estimates; billed cost comes only from the provider's console.

The estimate assumes no prompt caching (Findora does not enable it). If cached
tokens ever appear, they are priced as normal input, which over-estimates.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

PRICE_TABLE_VERSION = "2026-12-10"

ANTHROPIC_PRICING_URL = "https://platform.claude.com/docs/en/about-claude/pricing"
_ANTHROPIC_CHECKED_ON = date(2026, 12, 10)
_PER_MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class ModelPrice:
    """Prices per million tokens. Some models charge more for long prompts."""

    currency: str
    input_per_mtok: Decimal
    output_per_mtok: Decimal
    source_url: str
    checked_on: date
    # Above this many input tokens, the whole request is billed at the long
    # prices (for example Claude Haiku 5.5 above 100,000 tokens).
    long_prompt_threshold: int | None = None
    long_input_per_mtok: Decimal | None = None
    long_output_per_mtok: Decimal | None = None


PRICES: dict[tuple[str, str], ModelPrice] = {
    ("anthropic", "claude-haiku-5-5"): ModelPrice(
        currency="USD",
        input_per_mtok=Decimal("0.10"),
        output_per_mtok=Decimal("0.50"),
        source_url=ANTHROPIC_PRICING_URL,
        checked_on=_ANTHROPIC_CHECKED_ON,
        long_prompt_threshold=100_000,
        long_input_per_mtok=Decimal("0.50"),
        long_output_per_mtok=Decimal("2.50"),
    ),
    ("anthropic", "claude-sonnet-5-5"): ModelPrice(
        currency="USD",
        input_per_mtok=Decimal(2),
        output_per_mtok=Decimal(10),
        source_url=ANTHROPIC_PRICING_URL,
        checked_on=_ANTHROPIC_CHECKED_ON,
    ),
    ("anthropic", "claude-opus-5-5"): ModelPrice(
        currency="USD",
        input_per_mtok=Decimal(4),
        output_per_mtok=Decimal(20),
        source_url=ANTHROPIC_PRICING_URL,
        checked_on=_ANTHROPIC_CHECKED_ON,
    ),
}


@dataclass(frozen=True)
class CostEstimate:
    amount: Decimal
    currency: str
    price_table_version: str


def estimate_cost(
    provider: str, model: str, input_tokens: int, output_tokens: int
) -> CostEstimate | None:
    """Estimated cost of one call, or `None` if the model has no price entry."""
    price = PRICES.get((provider, model))
    if price is None:
        return None
    input_rate, output_rate = price.input_per_mtok, price.output_per_mtok
    if (
        price.long_prompt_threshold is not None
        and input_tokens > price.long_prompt_threshold
    ):
        if price.long_input_per_mtok is None or price.long_output_per_mtok is None:
            return None
        input_rate, output_rate = price.long_input_per_mtok, price.long_output_per_mtok
    amount = (input_tokens * input_rate + output_tokens * output_rate) / _PER_MILLION
    return CostEstimate(amount, price.currency, PRICE_TABLE_VERSION)
