"""The synthetic invoice generator (T07): determinism and reproducibility."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from scripts.invoice_generator import DEFAULT_SEED
from scripts.invoice_generator.dataset import write_dataset
from scripts.invoice_generator.layout import format_amount, format_date, format_iban

DATASET_DIR = Path(__file__).resolve().parents[1] / "datasets" / "invoices" / "v1"


def _files(directory: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(directory.iterdir())}


def test_same_seed_gives_byte_identical_output(tmp_path: Path) -> None:
    write_dataset(DEFAULT_SEED, tmp_path / "a")
    write_dataset(DEFAULT_SEED, tmp_path / "b")

    assert _files(tmp_path / "a") == _files(tmp_path / "b")


def test_committed_dataset_is_reproducible_from_its_seed(tmp_path: Path) -> None:
    write_dataset(DEFAULT_SEED, tmp_path)

    assert _files(tmp_path) == _files(DATASET_DIR)


def test_a_different_seed_gives_different_invoices(tmp_path: Path) -> None:
    write_dataset(DEFAULT_SEED + 1, tmp_path)

    assert (tmp_path / "0001.json").read_bytes() != (
        DATASET_DIR / "0001.json"
    ).read_bytes()


def test_formatting_is_locale_independent() -> None:
    assert format_date(date(2026, 3, 9)) == "09 Mar 2026"
    assert format_amount(Decimal("1234.5")) == "1,234.50"
    assert format_iban("DE89370400440532013000") == "DE89 3704 0044 0532 0130 00"
