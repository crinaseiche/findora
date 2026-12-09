"""Deterministic checks for invoice identifiers (no I/O, no LLM).

The generator (T07) uses them to create valid synthetic identifiers, and the
validation rules (T11) use them to check extracted ones.
"""

import string

_LETTER_VALUES = {
    letter: str(10 + i) for i, letter in enumerate(string.ascii_uppercase)
}


def normalise_iban(iban: str) -> str:
    """Remove spaces and use upper case: `de89 3704 ...` -> `DE893704...`."""
    return "".join(iban.split()).upper()


def _iban_to_number(rearranged: str) -> int:
    return int("".join(_LETTER_VALUES.get(ch, ch) for ch in rearranged))


def iban_check_digits(country_code: str, bban: str) -> str:
    """The two ISO 13616 check digits for a country code and a BBAN."""
    remainder = _iban_to_number(f"{bban}{country_code}00") % 97
    return f"{98 - remainder:02d}"


def is_valid_iban(iban: str) -> bool:
    """ISO 13616 mod-97 check. Checks the structure and checksum, not the bank."""
    value = normalise_iban(iban)
    if not (15 <= len(value) <= 34) or not value.isalnum() or not value.isascii():
        return False
    if not (value[:2].isalpha() and value[2:4].isdigit()):
        return False
    return _iban_to_number(value[4:] + value[:4]) % 97 == 1


def de_vat_id_check_digit(first_eight_digits: str) -> str:
    """The check digit of a German VAT ID (ISO 7064 MOD 11,10)."""
    if len(first_eight_digits) != 8 or not first_eight_digits.isdigit():
        raise ValueError("A German VAT ID check digit needs exactly 8 digits.")
    product = 10
    for digit in first_eight_digits:
        total = (int(digit) + product) % 10 or 10
        product = (2 * total) % 11
    check = 11 - product
    return "0" if check == 10 else str(check)


def is_valid_de_vat_id(vat_id: str) -> bool:
    """`DE` + 9 digits (first digit not 0) with a valid check digit."""
    value = "".join(vat_id.split()).upper()
    digits = value[2:]
    if not value.startswith("DE") or len(digits) != 9 or not digits.isdigit():
        return False
    if digits[0] == "0":
        return False
    return de_vat_id_check_digit(digits[:8]) == digits[8]
