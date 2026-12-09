---
name: execute-task
description: Execute one approved Findora roadmap task (for example "T03") end to end using the controlled agentic workflow. The steps are spec → inspect → plan → implement → tests → quality gates → independent code review → fixes → QA verification → docs/status → completion report → local commit, if authorised. Use when the owner has approved a task or batch and asks to execute it.
---

# Execute a Findora task

Arguments: a task ID such as `T03`. The spec lives at `docs/tasks/0NN-*.md`.

## Preconditions (check first and stop if any fails)
- The task belongs to a batch the owner has explicitly approved (see `ROADMAP.md` and the conversation).
- The previous task in the batch is `done` or `done-pending-push`.
- You are on the batch branch (for example `feature/batch-1-foundation`).
- The working tree has no unexpected changes. Sandbox placeholder files (unreadable character devices such as `.bashrc` or `.mcp.json`) are ignored and never staged.

## Loop

1. **Read the spec.** Its problem, approach, files, acceptance criteria, out-of-scope items and escalation points. Set its status to `in progress` in the spec and in `ROADMAP.md`.
2. **Inspect** the existing code the task touches. Reuse what exists.
3. **Plan.** Write a short plan in the spec's *Implementation notes*.
4. **Implement** only what is in scope. Use type hints and meaningful names, keep deterministic logic separate from LLM calls, and add no dependencies beyond those approved for the task.
5. **Tests.** Write or update deterministic tests. The default suite must never call a real LLM or external API. Use fakes, dependency overrides and the `live` marker.
6. **Quality gates.** Run all three:
   - `uv run ruff check .`
   - `uv run ruff format --check .`
   - `uv run pytest -rs`

   Plus any task-specific checks from the spec, such as Docker commands or migrations.
7. **Code review.** Delegate to the `code-reviewer` subagent, passing *only* the task ID and the spec path. Do not pass your own reasoning, so the review stays independent.
   - **Fingerprint the work tree** around every delegation to `code-reviewer` or `qa-verifier`. This is a detective control (ADR-0003):
     - Before: `python3 .claude/hooks/worktree_fingerprint.py > $TMPDIR/fp.txt`.
     - After: `python3 .claude/hooks/worktree_fingerprint.py --check "$(cat $TMPDIR/fp.txt)"`.
   - A change means the agent modified the repository. Reject its result, inspect the change with `git diff`, and report it to the owner.
8. **Fix the confirmed findings.** Re-run the gates. If you disagree with a finding, write down why in the implementation notes and don't change the code for it.
9. **QA.** Delegate to the `qa-verifier` subagent, again passing only the task ID and the spec path. Use the same fingerprint check as in step 7.
10. **Resolve any FAILs**, then re-run the gates, the review if the code changed substantially, and QA.
11. **Docs and status.** Update CLAUDE.md, ADRs, README and ROADMAP where the task changed facts. Set the status to `done`, or to `done-pending-push` if only remote verification is missing.
12. **Completion report.** Fill in the spec's *Completion report*: changed files, key code paths, decisions, gate results, review findings and how they were resolved, QA table, open issues and skipped checks.
13. **Commit** if commits are authorised for the batch:
    - Stage files **explicitly by path**. Never use `git add -A` or `git add .`.
    - Check `git diff --staged` for secrets or unrelated files.
    - Commit message: `T0N: <summary>` with a short body, ending with the Co-Authored-By trailer required in this session.
    - Never push, merge, rebase, amend published commits, force-push or delete branches.

## Bounds
- At most **3 correction attempts per issue** across the gates, review and QA loops. If an issue persists after that, set the status to `blocked`, record the blocker in the spec, and stop to report it.
- Never mark a task `done` while any acceptance criterion is FAIL.
- Never weaken an acceptance criterion, a test, a lint rule or a permission to get a pass. Escalate instead.

## Escalate (stop and ask the owner) before
- architectural changes beyond the spec or ADRs, or changes to the functional scope
- destructive operations, such as deleting data or volumes, or `git reset`/`clean`
- accessing or exposing secrets (never read `.env`)
- **any real or paid LLM API call**, including `pytest -m live`, `FINDORA_ALLOW_PAID_CALLS=1` or `evals.run`
- unexpected dependencies or compatibility workarounds
- weakening security or quality gates
- git operations that the batch approval does not authorise (pushes always need approval).

## Completion report template (append to the spec)

```
## Completion report
- Status: done | done-pending-push | blocked
- Changed files: ...
- Key code paths: ...
- Decisions: ...
- Quality gates: ruff check ✔/✘ · ruff format ✔/✘ · pytest N passed, M skipped (reasons)
- Code review: verdict, findings → resolution
- QA: OVERALL, per-criterion summary
- Open issues / skipped checks: ...
- Commit: <sha> <subject>
```
