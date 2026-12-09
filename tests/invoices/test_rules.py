"""The validation rule catalogue (T07; implemented in T11)."""

from findora.invoices.company import NORDVALE
from findora.invoices.identifiers import is_valid_de_vat_id
from findora.invoices.rules import RULE_SEVERITIES, RuleId, Severity


def test_every_rule_has_a_severity() -> None:
    assert set(RULE_SEVERITIES) == set(RuleId)
    assert len(RuleId) == 12


def test_owner_decided_duplicate_severities() -> None:
    assert RULE_SEVERITIES[RuleId.DUPLICATE_INVOICE_CONFIRMED] is Severity.ERROR
    assert RULE_SEVERITIES[RuleId.DUPLICATE_INVOICE_SUSPECTED] is Severity.WARNING


def test_only_proposed_rules_are_warnings() -> None:
    warnings = {
        rule
        for rule, severity in RULE_SEVERITIES.items()
        if severity is Severity.WARNING
    }
    assert warnings == {
        RuleId.VAT_ID_INVALID,
        RuleId.VAT_RATE_UNEXPECTED,
        RuleId.DUPLICATE_INVOICE_SUSPECTED,
    }


def test_nordvale_has_complete_valid_synthetic_details() -> None:
    assert NORDVALE.name == "Nordvale Distribution GmbH"
    assert NORDVALE.country_code == "DE"
    assert all(NORDVALE.model_dump().values())
    assert NORDVALE.vat_id is not None and is_valid_de_vat_id(NORDVALE.vat_id)
