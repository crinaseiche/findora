"""IBAN and German VAT ID checks (T07; reused by T11)."""

import pytest

from findora.invoices.identifiers import (
    de_vat_id_check_digit,
    iban_check_digits,
    is_valid_de_vat_id,
    is_valid_iban,
    normalise_iban,
)

# Documented example values (ECBS IBAN example; BZSt test VAT ID).
EXAMPLE_IBAN = "DE89370400440532013000"
EXAMPLE_VAT_ID = "DE136695976"


def test_normalise_iban_removes_spaces_and_uppercases() -> None:
    assert normalise_iban("de89 3704 0044 0532 0130 00") == EXAMPLE_IBAN


@pytest.mark.parametrize("iban", [EXAMPLE_IBAN, "DE89 3704 0044 0532 0130 00"])
def test_valid_iban(iban: str) -> None:
    assert is_valid_iban(iban)


@pytest.mark.parametrize(
    "iban",
    [
        "DE88370400440532013000",  # wrong check digits
        "DE89370400440532013001",  # one digit changed
        "DE89",  # too short
        "8937040044053201300000",  # no country code
        "DE89370400440532013ÄÄ0",  # non-ASCII
    ],
)
def test_invalid_iban(iban: str) -> None:
    assert not is_valid_iban(iban)


def test_iban_check_digits_match_the_example() -> None:
    assert iban_check_digits("DE", EXAMPLE_IBAN[4:]) == "89"


def test_valid_de_vat_id() -> None:
    assert is_valid_de_vat_id(EXAMPLE_VAT_ID)
    assert de_vat_id_check_digit(EXAMPLE_VAT_ID[2:10]) == EXAMPLE_VAT_ID[-1]


@pytest.mark.parametrize(
    "vat_id",
    [
        "DE136695975",  # wrong check digit
        "DE036695976",  # first digit 0
        "DE13669597",  # too short
        "AT136695976",  # other country
        "DE13669597X",
    ],
)
def test_invalid_de_vat_id(vat_id: str) -> None:
    assert not is_valid_de_vat_id(vat_id)


def test_check_digit_needs_eight_digits() -> None:
    with pytest.raises(ValueError):
        de_vat_id_check_digit("1234567")
