# T10: Evaluation harness v0 and baseline (budget limits, pre-flight estimate)

- **Status:** done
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

## Baseline analysis (2026-12-29)

Report: [`evals/results/20261229T161729Z_claude-haiku-5-5.md`](../../evals/results/20261229T161729Z_claude-haiku-5-5.md). Run by the owner at `02a55d9`, with a clean work tree.

| Metric | Result |
|---|---|
| Documents | 20 of 20, none failed, 20 exact matches |
| Field accuracy and completeness | 850/850 values |
| Hallucinated values | 0, but with 0 fields empty in the gold: **not measured** |
| LLM latency | p50 2,815 ms, max 4,714 ms (PDF reading: about 4 ms) |
| Tokens | 64,662 in, 13,123 out |
| Estimated cost | $0.01303 for the run, $0.65 per 1,000 pages |
| Total for T09 and T10 | $0.01373 estimated, of the $0.50 budget |

**Is the result genuine?** Checked offline, without new calls:
- **No gold data reaches the model.** The 20 API requests were rebuilt with the real client and an in-memory transport. Each holds the PDF text and a system prompt and schema that are identical for all documents. A test checks that a real run passes only the PDF text to the extractor.
- **The score is right.** An independent comparison of the saved extractions, without any normalisation, also gives 850/850. The cost recomputed from the tokens matches.
- **The evaluator detects errors.** Each of the 28 fields was corrupted alone as wrong, missing and hallucinated (84 cases). The starting point is a simulated perfect answer for invoice 0001, in the format of the LLM schema; its first line item stands for all lines. Every case gives exactly one error, of the right kind. Invented and dropped lines are detected too (`tests/evals/test_evaluator_sensitivity.py`).
- **One small contamination:** the schema's example amount, `1404.84`, is also a gold value (invoice 0004, `line_items[3].net_amount`). The examples `EUR`, `DE` and `19` match values that never vary in the dataset. The effect on the score is at most 1 varied value. Changing the example needs a new prompt version and so a new paid run; do it with the next prompt change.

The request rebuild and the regex parser below were one-off checks. Their scripts are not in the repository.

**What the result does not show:**
- **The dataset is too easy.** A throwaway regex parser written for this layout also scores 850/850. The baseline does not show that an LLM is needed, or how it copes with an unseen layout.
- **238 of the 850 values (28%) never vary:** the customer block, currency, supplier country and VAT rate.
- **The baseline is saturated.** It can reveal a regression, but not an improvement.
- **The sample is small.** With 0 failures in 20 documents, the 95% upper bound for the document error rate is still about 14%, and that holds only for this layout.
- **One run per document.** Run-to-run variation was not measured. One hint: for invoice 0001, the smoke test took 7.2 s and 767 output tokens, and the baseline 3.4 s and 787. The baseline maximum of 4.7 s is therefore not an upper bound for latency.

**Recommendation: add a small split with absent fields** (approved by the owner on 2026-12-29 as the first step of Batch 3; not implemented).
- **Why:** an invented delivery date or VAT ID would pass the required-field check in T11 unnoticed. The only case today is seeded invoice 0025, with one absent field.
- **What:** about 10 invoices with 3 absent fields each, so about 30 opportunities. With 0 hallucinations in 30, the 95% upper bound is about 10%.
- **Fields:** delivery date, due date, BIC, bank name, supplier VAT ID and customer VAT ID. Include tempting cases, such as an absent delivery date next to an invoice date, or "payment within 14 days" instead of a due date.
- **How:** a separate dataset version, so v1 stays byte-identical. The generator already leaves out fields that are `None`; the payment-terms text needs a small layout change.
- **Cost:** about $0.01 per run.
- **When:** before T11. New layouts (T22) remain the next priority for accuracy.

## Completion report
- **Status:** done
- **Changed files:** `src/findora/evals/`, `tests/evals/`, `evals/results/` (the baseline), `src/findora/invoice_extraction/pricing.py` (price check date), ADR-0002, README.md, CLAUDE.md, ROADMAP.md, this spec
- **Key code path:** `run.main` → `load_dataset` → `read_pdf` and `estimate_call_cost` → `preflight` → `run_evaluation` → `score_document` → `build_report` → `write_report`
- **Decisions:** see *Implementation notes*
- **Quality gates:** ruff check ✔ · ruff format ✔ · pytest 703 passed, 7 skipped (database tests; CI runs them), 1 deselected (live)
- **Code review:** harness: APPROVE; 5 minor findings and 2 nits, all fixed.
- **Second review (tests and analysis added after the baseline):** APPROVE; 4 minor findings and 1 nit, all about documentation. All are fixed: the simulated answer is described as such, the one-off checks are labelled, the README matches the status of T09, the recommendation is consistent, and this verdict is recorded.
- **QA, first round:** no defect found. Two claims had no test: that the estimate is printed before the first call, and the default caps. Both now have one.
- **QA, final:** OVERALL PASS at `8d9e5f8`, all seven criteria
- **Remote CI:** both jobs green on `8d9e5f8`
- **Commits:** `02a55d9` (harness), `8d9e5f8` (baseline and analysis)
