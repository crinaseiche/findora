"""Per-extraction metering: tokens, latency and estimated cost (ADR-0002)."""

from dataclasses import dataclass
from decimal import Decimal

from langchain_core.messages import AIMessage

from findora.invoice_extraction.pricing import estimate_cost


@dataclass(frozen=True)
class Metering:
    provider: str
    model: str
    prompt_version: str
    latency_ms: float
    # None when the provider reported no usage.
    input_tokens: int | None
    # Includes thinking tokens, which are billed as output.
    output_tokens: int | None
    # Estimated, never billed. None for an unknown model or missing usage.
    estimated_cost: Decimal | None
    cost_currency: str | None
    price_table_version: str | None


def meter(
    message: AIMessage | None,
    *,
    provider: str,
    model: str,
    prompt_version: str,
    latency_ms: float,
) -> Metering:
    """Build the metering record from the raw model message."""
    usage = message.usage_metadata if message is not None else None
    input_tokens = usage["input_tokens"] if usage else None
    output_tokens = usage["output_tokens"] if usage else None
    estimate = (
        estimate_cost(provider, model, input_tokens, output_tokens)
        if input_tokens is not None and output_tokens is not None
        else None
    )
    return Metering(
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        latency_ms=latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost=estimate.amount if estimate else None,
        cost_currency=estimate.currency if estimate else None,
        price_table_version=estimate.price_table_version if estimate else None,
    )
