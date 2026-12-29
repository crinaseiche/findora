"""Writes an evaluation result as JSON (complete) and Markdown (summary)."""

import json
from dataclasses import asdict
from pathlib import Path
from statistics import median
from typing import Any

from findora.evals.metrics import FieldSummary, summarise, summarise_by_field
from findora.evals.runner import EvalResult


def _summary(summary: FieldSummary) -> dict[str, Any]:
    return {
        **asdict(summary),
        "accuracy": summary.accuracy,
        "completeness": summary.completeness,
    }


def build_report(result: EvalResult, metadata: dict[str, Any]) -> dict[str, Any]:
    documents = result.documents
    scores = [document.score for document in documents]
    latencies = [d.latency_ms for d in documents if d.latency_ms is not None]
    pages = sum(document.page_count for document in documents)
    return {
        "metadata": {
            **metadata,
            "partial": result.stop_reason is not None,
            "stop_reason": result.stop_reason,
        },
        "totals": {
            "documents": len(documents),
            "failed_documents": sum(d.failure is not None for d in documents),
            "exact_match_documents": sum(score.exact_match for score in scores),
            "line_count_mismatches": sum(
                s.gold_line_count != s.extracted_line_count for s in scores
            ),
            "fields": _summary(summarise(f for s in scores for f in s.fields)),
            "latency_ms_p50": median(latencies) if latencies else None,
            "latency_ms_max": max(latencies, default=None),
            "read_ms_p50": median(d.read_ms for d in documents) if documents else None,
            "input_tokens": sum(d.input_tokens or 0 for d in documents),
            "output_tokens": sum(d.output_tokens or 0 for d in documents),
            "preflight_estimate_usd": str(result.preflight_estimate),
            "estimated_cost_usd": str(result.estimated_cost),
            "estimated_cost_per_1000_pages_usd": (
                str(result.estimated_cost / pages * 1000) if pages else None
            ),
        },
        "fields": {
            name: _summary(summary)
            for name, summary in summarise_by_field(scores).items()
        },
        "documents": [
            {
                "document_id": d.document_id,
                "failure": d.failure,
                "exact_match": d.score.exact_match,
                "gold_line_count": d.score.gold_line_count,
                "extracted_line_count": d.score.extracted_line_count,
                "fields": _summary(summarise(d.score.fields)),
                "errors": [asdict(error) for error in d.score.errors],
                "invalid_values": [asdict(value) for value in d.invalid_values],
                "read_ms": d.read_ms,
                "latency_ms": d.latency_ms,
                "input_tokens": d.input_tokens,
                "output_tokens": d.output_tokens,
                "estimated_cost_usd": str(d.estimated_cost),
                # Kept so a changed metric can re-score the run without new calls.
                "extracted": d.extracted.model_dump(mode="json"),
            }
            for d in documents
        ],
    }


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _milliseconds(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.0f} ms"


def _cell(value: str | None) -> str:
    return "(none)" if value is None else value.replace("|", "\\|").replace("\n", " ")


def _limitations(report: dict[str, Any]) -> list[str]:
    meta, fields = report["metadata"], report["totals"]["fields"]
    notes = [
        (
            f"- The invoices are synthetic, with these layouts only: {meta['layouts']}. "
            "The results do not carry over to other layouts or to real invoices."
        ),
        (
            f"- The sample is small: {report['totals']['documents']} documents, "
            "one run each."
        ),
        (
            "- Latency includes the SDK's transport retries. Their tokens and cost are "
            "not visible, so they are not counted."
        ),
    ]
    if fields["absent_in_gold"] == 0:
        notes.append(
            "- No field is empty in the gold, so this run hardly tests hallucination: "
            "only an extra line item could count. An invented value for an existing "
            "field counts as `wrong`."
        )
    return notes


def render_markdown(report: dict[str, Any]) -> str:
    meta, totals = report["metadata"], report["totals"]
    fields = totals["fields"]
    cost_per_1000 = totals["estimated_cost_per_1000_pages_usd"]
    results = {
        "Documents (failed)": f"{totals['documents']} ({totals['failed_documents']})",
        "Field accuracy": f"{_percent(fields['accuracy'])} "
        f"({fields['correct']}/{fields['gold_values']})",
        "Completeness": _percent(fields["completeness"]),
        "Exact-match documents": f"{totals['exact_match_documents']}"
        f"/{totals['documents']}",
        "Hallucinated values": f"{fields['hallucinated']} "
        f"(fields empty in the gold: {fields['absent_in_gold']})",
        "Line count mismatches": totals["line_count_mismatches"],
        "LLM latency p50 / max": f"{_milliseconds(totals['latency_ms_p50'])} / "
        f"{_milliseconds(totals['latency_ms_max'])}",
        "Tokens in / out": f"{totals['input_tokens']:,} / {totals['output_tokens']:,}",
        "Estimated cost": f"${float(totals['estimated_cost_usd']):.5f} "
        f"(pre-flight: ${float(totals['preflight_estimate_usd']):.5f})",
        "Estimated cost per 1,000 pages": (
            "n/a" if cost_per_1000 is None else f"${float(cost_per_1000):.3f}"
        ),
    }
    lines = [
        f"# Evaluation: {meta['provider']}/{meta['model']}",
        "",
        "Costs are **estimated** from the price table, not billed amounts.",
        "",
        "| Run | |",
        "|---|---|",
        *(f"| {key} | {value} |" for key, value in meta.items()),
        "",
        "| Metric | Result |",
        "|---|---|",
        *(f"| {key} | {value} |" for key, value in results.items()),
        "",
        "## Fields",
        "",
        "| Field | Gold values | Accuracy | Completeness | Wrong | Missing | Halluc. |",
        "|---|---|---|---|---|---|---|",
        *(
            f"| `{name}` | {f['gold_values']} | {_percent(f['accuracy'])} "
            f"| {_percent(f['completeness'])} | {f['wrong']} | {f['missing']} "
            f"| {f['hallucinated']} |"
            for name, f in report["fields"].items()
        ),
        "",
        "## Errors",
        "",
    ]
    errors = [
        f"| {d['document_id']} | `{e['path']}` | {e['outcome']} "
        f"| {_cell(e['gold'])} | {_cell(e['extracted'])} |"
        for d in report["documents"]
        for e in d["errors"]
    ]
    if errors:
        lines += [
            "| Document | Field | Outcome | Gold | Extracted |",
            "|---|---|---|---|---|",
            *errors,
        ]
    else:
        lines.append("None.")
    failures = [
        f"- {d['document_id']}: {d['failure']}"
        for d in report["documents"]
        if d["failure"]
    ]
    if failures:
        lines += ["", "## Failed documents", "", *failures]
    lines += ["", "## Limitations", "", *_limitations(report)]
    return "\n".join(lines) + "\n"


def write_report(report: dict[str, Any], directory: Path, name: str) -> Path:
    """Write `<name>.json` and `<name>.md`; return the Markdown path."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{name}.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    markdown = directory / f"{name}.md"
    markdown.write_text(render_markdown(report), encoding="utf-8")
    return markdown
