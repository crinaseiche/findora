"""Pre-flight cost estimate and run caps (ADR-0002).

The estimate is a deliberate over-estimate, so the cap holds in practice:

- **Input:** prompt, invoice text and JSON schema, at 2 characters per token
  (real text has more characters per token), times a 1.5 safety factor.
- **Output:** the configured output-token cap. The provider cannot exceed it,
  thinking tokens included, so no guess about the answer length is needed.

Transport retries inside the provider SDK are not visible here. A failed call
that reports no usage is charged at its full estimate.
"""

import json
import math
from dataclasses import dataclass
from decimal import Decimal

from findora.invoice_extraction.pricing import estimate_cost
from findora.invoice_extraction.prompts import build_messages
from findora.invoice_extraction.schema import ExtractedInvoice

CHARS_PER_TOKEN = 2
SAFETY_FACTOR = 1.5


class BudgetError(Exception):
    """The run may not start: over the cap, or its cost cannot be estimated."""


@dataclass(frozen=True)
class Caps:
    max_docs: int = 5
    max_calls: int = 5
    max_cost: Decimal = Decimal("0.50")


def estimate_call_cost(
    invoice_text: str, *, provider: str, model: str, max_output_tokens: int
) -> Decimal:
    """Upper estimate for one extraction, in the currency of the price table (USD)."""
    characters = sum(len(str(m.content)) for m in build_messages(invoice_text))
    characters += len(json.dumps(ExtractedInvoice.model_json_schema()))
    input_tokens = math.ceil(characters / CHARS_PER_TOKEN * SAFETY_FACTOR)
    estimate = estimate_cost(provider, model, input_tokens, max_output_tokens)
    if estimate is None:
        raise BudgetError(
            f"No price is known for {provider}/{model}, so its cost cannot be capped."
        )
    return estimate.amount
