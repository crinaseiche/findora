## Summary

<!-- What changes and why. One or two sentences per task. -->

## Tasks

<!-- Task IDs with links to their specs, e.g. T07 — docs/tasks/007-*.md -->
- 

## Verification

- [ ] Every acceptance criterion in the task spec(s) passes (QA verdict: PASS)
- [ ] Independent code review: no unresolved important findings
- [ ] `ruff check`, `ruff format --check` and `pytest` pass locally; CI is green
- [ ] Docs consistent with the change (ROADMAP, spec completion report, ADRs, README, CLAUDE.md as needed)

## Safety

- [ ] No secrets, API keys or `.env` content in the diff, logs or test data
- [ ] No real, paid LLM calls in tests, CI or agents (ADR-0002); live tests stay opt-in
- [ ] API contract unchanged, or the change is approved and documented
- [ ] Scope stays within the approved batch (no Stage 2 work without approval)

## Notes for the reviewer

<!-- Open issues, skipped checks, follow-ups. -->
