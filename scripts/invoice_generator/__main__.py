"""CLI: `uv run python -m scripts.invoice_generator --seed 7 --out datasets/invoices/v1`."""

import argparse
from pathlib import Path

from scripts.invoice_generator import DEFAULT_SEED
from scripts.invoice_generator.dataset import write_dataset


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate the synthetic invoice dataset."
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=Path("datasets/invoices/v1"))
    args = parser.parse_args()

    manifest = write_dataset(args.seed, args.out)
    splits = manifest["splits"]
    print(
        f"Wrote {len(manifest['documents'])} invoices to {args.out} "
        f"({len(splits['clean'])} clean, {len(splits['seeded'])} seeded, seed {args.seed})."
    )


if __name__ == "__main__":
    main()
