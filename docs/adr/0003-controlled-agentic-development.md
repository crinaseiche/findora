# ADR-0003: Controlled agentic development methodology

- **Status:** Accepted
- **Date:** 2026-12-09
- **Task:** T01

## Context

Findora is a portfolio project and also a hands-on AI engineering learning project. The owner wants to stop coordinating every implementation step, test run, review and fix by hand. At the same time, the owner wants to stay in control of architecture, scope, cost, secrets and git history, and to understand the important concepts.

## Decision

Development follows a **controlled agentic** model in Claude Code.

### Roles
| Role | Implementation | Permissions |
|---|---|---|
| Orchestrator and implementer | The main Claude Code session | Project tools, limited by `.claude/settings.json` |
| Code reviewer | Subagent `.claude/agents/code-reviewer.md` | `Read, Grep, Glob, Bash` only. No Edit/Write. Bash is limited by its prompt to read-only git, ruff and the default pytest suite. |
| QA verifier | Subagent `.claude/agents/qa-verifier.md` | Same read-only tool set. Reports PASS/FAIL with evidence for each acceptance criterion. |

The reviewer and the QA verifier start with a clean context. They receive the task specification and the diff, not the implementer's reasoning, which keeps them independent. They cannot change files.

There is no separate developer subagent and there are no extra MCP servers. Browser-based QA is introduced with the review UI (T16).

### Task execution loop
The reusable skill `.claude/skills/execute-task/SKILL.md` defines the loop:
1. Read the task specification and acceptance criteria.
2. Inspect the code.
3. Plan.
4. Implement.
5. Write and run tests.
6. Run the quality gates.
7. Get an independent code review.
8. Fix the confirmed findings.
9. Get QA verification.
10. Resolve the issues and verify again.
11. Update the documentation and task status.
12. Write a completion report.

**Bounds:**
- At most three correction attempts per issue. After that, the task is marked `blocked` and the blocker is reported.
- A task is never marked `done` unless every acceptance criterion passes QA.
- Acceptance criteria are never weakened silently. An impossible criterion is escalated.

### Batches
- The roadmap is grouped into batches (see `ROADMAP.md`).
- Once a batch is explicitly approved, its tasks run one after another without approval at each step. Each task still gets its own specification, review, QA and report.
- Each batch ends with a learning checkpoint report.

### Escalation: stop and ask the owner before
- architectural changes beyond the approved plan or ADRs, or any change to the functional scope
- destructive operations
- accessing or exposing secrets
- any real, paid LLM API call
- unexpected dependency or compatibility decisions
- weakening security or quality gates
- git commits, pushes, merges or history rewrites not explicitly authorised for the current batch

### Guardrails
- **`PreToolUse` hook** (`.claude/hooks/guard_paid_calls.py`):
  - **Asks for confirmation** before Bash commands that could make paid LLM calls: `FINDORA_ALLOW_PAID_CALLS`, a pytest `-m live` selection, or `evals.run`.
  - It complements permission rules, which only match command prefixes.
- **`PostToolUse` hook** (`.claude/hooks/format_python.py`):
  - Runs `ruff format` on edited Python files.
  - Lint autofixes are **not** applied automatically, so that they stay visible.
- **Permission rules** in `.claude/settings.json`:
  - allow routine read-only and quality-gate commands
  - ask for git history and destructive operations
  - deny reading `.env`.
- **Versioning:**
  - Shared agent configuration (`.claude/settings.json`, `agents/`, `skills/`, `hooks/`) is versioned.
  - Personal and runtime files (`.claude/settings.local.json` and others) are gitignored.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Manual step-by-step approval | Maximum control | Slow; the owner becomes the bottleneck |
| Fully autonomous agents | Fast | Risk to scope, cost and secrets; less learning |
| A separate developer subagent | Isolation | Adds coordination overhead with no benefit at this size |
| **Main agent implements; read-only reviewer and QA agents; batch approvals** | Independent verification, bounded autonomy, low infrastructure | Depends on well-written specifications and acceptance criteria |

## Consequences

- Every task needs a specification with testable acceptance criteria before execution.
- Review and QA quality depends on the agent prompts, which are versioned and can be improved over time.
- Hooks require `python3` and `uv` on the developer machine.
