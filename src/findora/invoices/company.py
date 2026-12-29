"""Nordvale Distribution GmbH: the fictional company that receives every invoice.

All values are synthetic. They are defined once here, because the generator
(T07) prints them and the `customer_mismatch` rule (T11) compares against them.
"""

from findora.invoices.models import Party

NORDVALE = Party(
    name="Nordvale Distribution GmbH",
    street="Speicherweg 14",
    postal_code="28197",
    city="Bremen",
    country_code="DE",
    vat_id="DE318402567",
)
