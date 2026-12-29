"""Synthetic invoice generator v1 and gold dataset builder (T07).

Run: `uv run python -m scripts.invoice_generator --seed 7 --out datasets/invoices/v1`

Uses dev-only dependencies (Faker, ReportLab), so it is not part of the
runtime package.
"""

GENERATOR_VERSION = "1.0.0"
DATASET_VERSION = "v1"
DEFAULT_SEED = 7
