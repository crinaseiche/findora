# T10: Evaluation harness v0 and baseline (budget limits, pre-flight estimate)

- **Status:** in progress (AC6, the paid baseline run, is pending)
- **Batch:** 2
- **Related ADRs:** [0002](../adr/0002-llm-provider-and-cost-policy.md)
- **Product requirements:** [R13, R14, R15](../PRODUCT_VISION.md)
- **Owner decisions (2026-12-29):**
  - The baseline covers all **20 clean invoices** (split `clean`), not only the 5 `smoke` ones. The CLI defaults stay at 5 documents and $0.50.
  - The total API budget for the T09 smoke test and T10 together is **$0.50**, so the baseline runs with `--max-cost 0.45`.
  - The 12 seeded invoices are kept for validation testing (T11, T17).
  - The report must state its limitations, including the single layout.

## Problem

Without measurement, prompt or model changes are guesswork. ADR-0002 requires budget-limited, reproducible evaluation runs with a pre-flight cost estimate. R14 asks for accuracy, completeness, time and cost. Validation effectiveness follows in T17, once T11 exists.

## Approach and why

`src/findora/evals/`:

**`dataset.py`**
- Loads `datasets/invoices/v1/manifest.json` and a split. The default split is `smoke`, 5 documents.
- Checks the file hashes.

**`metrics.py`: deterministic scoring of an extracted `Invoice` against the gold invoice.**
- **Normalisation before comparing:**
  - strings: case-folded, with whitespace collapsed
  - amounts: compared as `Decimal`
  - dates: compared as `date`
  - IBAN: compared without spaces, in upper case
- **Field accuracy:** per field and overall.
- **Line items:** compared by position, and line count mismatches are counted.
- **Document exact-match rate.**
- **Completeness:** the share of the gold's non-null fields that were extracted as non-null. Hallucinated values for fields that are null in the gold are counted separately.

**`budget.py`**
- **Pre-flight estimate:** input tokens are estimated from the length of the prompt, invoice text and schema, with a conservative characters-to-tokens ratio and a 1.5× safety factor. Output is priced at the configured output-token cap. Both use the T09 price table.
- **Caps:**
  - `--max-docs` (default 5)
  - `--max-calls` (default 5)
  - `--max-cost` (default $0.50)
- **Stop conditions:**
  - The run refuses to start if the estimate exceeds the cost cap.
  - It stops before the next document would exceed any cap, and marks the run `partial`.
  - A model with no price-table entry cannot run, because its cost can't be estimated.

**`run.py`: the CLI, `uv run python -m findora.evals.run`.**
- The existing paid-call hook already matches `evals.run`.
- **Real providers:** the CLI refuses to run unless `FINDORA_ALLOW_PAID_CALLS=1` is set. It prints the estimate and the caps first.
- **`--fake`:** uses a deterministic fake extractor that returns the gold with controlled mistakes. It costs nothing and is used in tests and CI.

**`report.py`**
- Writes `evals/results/<UTC timestamp>_<model>.json` and a Markdown summary.
- **Metadata:**
  - provider, model and prompt version
  - dataset version and split
  - reader name and version (T08)
  - git SHA, and whether the work tree was dirty
  - caps, and the `partial` flag
- **Per document:** the metrics, latency, tokens and estimated cost.
- **Totals:** p50 and max latency, total estimated cost and **estimated cost per 1,000 pages**.
- Costs are always labelled *estimated*.

**Baseline.**
- After the owner's approval, run one baseline: the `clean` split (20 invoices), the model chosen in T09, at most $0.50.
- The baseline report is committed under `evals/results/` and summarised in this spec. It is the reference for later changes.

## Files and components affected

| File | Change |
|---|---|
| `src/findora/evals/{__init__,dataset,metrics,budget,run,report}.py` | New |
| `evals/results/` | New: the baseline report (JSON and Markdown) |
| `tests/evals/` | New |
| `README.md`, `CLAUDE.md` | How to run an evaluation, and its cost rules |

No new dependencies.

## New concepts

- **Field-level evaluation:** scoring each field separately shows *what* fails (for example, BIC or due dates), not just *that* something failed.
- **Completeness and hallucination:** a model can be accurate on what it extracts and still miss fields, or invent values. These are measured separately.
- **Pre-flight estimate and budget caps:** comparable to a dry run before a billable batch job.

## Testing strategy

- **Metrics:** hand-built pairs of gold and prediction check:
  - normalisation
  - per-field accuracy
  - line-item mismatches
  - completeness
  - hallucination counting
- **Budget:**
  - The estimate is computed from a fixed price table.
  - A run refuses to start above the cap.
  - It stops mid-run and is marked `partial`.
  - An unknown model is refused.
- **Runner:**
  - `--fake` runs end to end on the `smoke` split, writes a report to `tmp_path` and makes no network calls.
  - Without `FINDORA_ALLOW_PAID_CALLS=1`, a real-provider run exits with a clear message before building any model.
- **The default suite never runs a real evaluation.**

## Acceptance criteria

1. Metrics report per-field and overall accuracy, document exact match, completeness and hallucinations, with documented normalisation.
2. Every run records provider, model, prompt version, dataset version and split, reader, git SHA, caps and `partial`.
3. The pre-flight estimate is printed before any call, and the run refuses to start above `--max-cost`. During the run, the caps stop it cleanly and the partial result is kept.
4. Defaults are 5 documents and $0.50. Real providers need `FINDORA_ALLOW_PAID_CALLS=1`, and costs are labelled *estimated*, including cost per 1,000 pages.
5. `--fake` runs end to end in the default suite and in CI without network access.
6. **After owner approval,** a baseline report for the `clean` split (20 invoices) exists in `evals/results/` and is summarised in the completion report. Without approval, this criterion is *pending approval* and the task is not marked `done`.
7. Ruff and pytest pass. Review has no unresolved confirmed findings, and QA reports PASS.

## Out of scope

Validation effectiveness and graph-level evaluation (T17). Model comparison (T27). Text-similarity metrics (T28). DVC (T29).

## Escalation points

- **Any real evaluation run** (AC6).
- The pre-flight estimate for the `clean` split exceeds $0.45.

## Implementation notes

**Plan (2026-12-29):** dataset loader → metrics → budget → runner → report → CLI → offline tests → review and QA → paid baseline, run by the owner.

**Decisions.**
- **`runner.py` is an extra file:** it holds the loop (caps, failures), so `run.py` is only the CLI.
- **Output estimate = the output-token cap,** not the gold length. Thinking tokens are billed as output and cannot be predicted from the gold; the cap is a true upper bound per attempt, and the estimate stays far below the budget.
- **One outcome per field:** `correct`, `wrong`, `missing`, `correct_absent` or `hallucinated` (table in `metrics.py`). A value in an unusable format counts as `missing` (or `hallucinated`, if the field is empty in the gold) and is shown verbatim in the report.
- **Hallucinations are reported with their opportunities** (`absent_in_gold`). In the clean split, **no gold field is empty**, so only an extra line item can count as hallucinated. An invented value for an existing field counts as `wrong` and is listed in the report.
- **Failures:** an unusable answer or an unavailable provider counts as fully missing, and the run continues. If the call reported no usage, its full estimate is charged to the budget. Any other error stops the run and keeps the partial result.
- **`git_dirty`** covers the paths that can change a result: `src`, `datasets`, `pyproject.toml` and `uv.lock`.
- **The report keeps every extracted invoice,** so a changed metric can re-score a run without paying again.

- **Review findings (2026-12-29):** verdict APPROVE, with 5 minor findings and 2 nits. All are fixed:
  - the report has a *Limitations* section
  - Ctrl-C keeps the results that were already paid for
  - an unusable value for a field that is empty in the gold counts as `hallucinated`
  - unusable values are visible in the Markdown report
  - the real-provider branch of the CLI has offline tests
  - `--max-cost` accepts only positive, finite amounts
  - the CLI uses `get_settings()`

**Known limits.**
- `max_calls` counts extractions. Transport retries inside the SDK (at most 2) are not visible to the runner, so they are not counted or metered.
- Latency includes those retries.

## Completion report
