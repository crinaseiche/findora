"""The LLM-facing schema: full R3 coverage, within Anthropic's schema limits."""

from typing import Any

from anthropic import transform_schema
from pydantic import BaseModel

from findora.invoice_extraction.schema import ExtractedInvoice
from findora.invoices.models import Invoice


def _field_paths(model: type[BaseModel], prefix: str = "") -> set[str]:
    paths: set[str] = set()
    for name, field in model.model_fields.items():
        path = f"{prefix}{name}"
        annotation = field.annotation
        item = getattr(annotation, "__args__", (None,))[0]
        nested = annotation if isinstance(annotation, type) else item
        if isinstance(nested, type) and issubclass(nested, BaseModel):
            paths |= _field_paths(nested, f"{path}.")
        else:
            paths.add(path)
    return paths


def _objects(node: Any) -> list[dict[str, Any]]:
    """Every JSON-schema object node, including those under $defs."""
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if node.get("type") == "object":
            found.append(node)
        for value in node.values():
            found.extend(_objects(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_objects(value))
    return found


def _contains_key(node: Any, key: str) -> bool:
    if isinstance(node, dict):
        return key in node or any(_contains_key(v, key) for v in node.values())
    if isinstance(node, list):
        return any(_contains_key(v, key) for v in node)
    return False


def test_schema_covers_every_domain_invoice_field() -> None:
    assert _field_paths(ExtractedInvoice) == _field_paths(Invoice)


def test_schema_has_no_optional_or_union_properties() -> None:
    # Anthropic structured outputs: at most 24 optional and 16 union-typed
    # properties per request. This schema uses none of either.
    schema = transform_schema(ExtractedInvoice)
    objects = _objects(schema)

    assert len(objects) == 4  # invoice, party, bank details, line item
    for obj in objects:
        assert set(obj["required"]) == set(obj["properties"])
        assert obj["additionalProperties"] is False
    assert not _contains_key(schema, "anyOf")
    assert not _contains_key(schema, "oneOf")


def test_every_field_is_described_for_the_model() -> None:
    schema = transform_schema(ExtractedInvoice)
    for obj in _objects(schema):
        for name, prop in obj["properties"].items():
            assert prop.get("description") or "$ref" in prop, name
