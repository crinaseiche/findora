"""Loads a split of the gold dataset and checks its file hashes."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from findora.invoices.models import Invoice


class DatasetError(Exception):
    """The dataset is missing, inconsistent or does not have the requested split."""


@dataclass(frozen=True)
class EvalDocument:
    document_id: str
    pdf: bytes
    gold: Invoice


@dataclass(frozen=True)
class EvalDataset:
    version: str
    split: str
    layouts: tuple[str, ...]
    documents: tuple[EvalDocument, ...]


def _read_checked(path: Path, expected_sha256: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise DatasetError(f"{path.name} does not match its hash in the manifest.")
    return data


def load_dataset(root: Path, split: str) -> EvalDataset:
    """Load the documents of one split, in manifest order."""
    try:
        manifest: dict[str, Any] = json.loads(
            (root / "manifest.json").read_text(encoding="utf-8")
        )
    except FileNotFoundError as exc:
        raise DatasetError(f"No dataset manifest in {root}.") from exc
    if split not in manifest["splits"]:
        raise DatasetError(
            f"Unknown split {split!r}; available: {', '.join(manifest['splits'])}."
        )
    entries = {entry["document_id"]: entry for entry in manifest["documents"]}
    documents = []
    layouts = set()
    for document_id in manifest["splits"][split]:
        entry = entries[document_id]
        pdf = _read_checked(root / entry["pdf"], entry["pdf_sha256"])
        record = json.loads(_read_checked(root / entry["gold"], entry["gold_sha256"]))
        layouts.add(record["layout"])
        documents.append(
            EvalDocument(document_id, pdf, Invoice.model_validate(record["gold"]))
        )
    return EvalDataset(
        version=manifest["dataset_version"],
        split=split,
        layouts=tuple(sorted(layouts)),
        documents=tuple(documents),
    )
