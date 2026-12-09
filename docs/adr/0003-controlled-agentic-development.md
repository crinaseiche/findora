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

These layers were revised in T06A. Each line notes whether it is preventive or detective and what verified it.

| Layer | What it does | Decision |
|---|---|---|
| `guard_paid_calls.py` (PreToolUse, project) | Paid-call triggers: a pytest `-m` expression selecting `live`; `FINDORA_ALLOW_PAID_CALLS` assigned a value other than 0/false/empty; `evals.run`; HTTP requests to `/api/v1/extractions` | **deny** in subagents, **ask** in the main session |
| `guard_secrets.py` (PreToolUse, project) | Real `.env*` files; `docker compose config` without both `FINDORA_ENV_FILE=.env.example` and `--env-file .env.example`; container environment dumps (`docker inspect`, `env`/`printenv` via `exec`/`run`, `/proc/*/environ`) | **deny** (environment dumps: ask in main, deny in subagents) |
| `guard_readonly_agent.py` (PreToolUse, in the `code-reviewer`/`qa-verifier` frontmatter) | File mutations outside `$TMPDIR`/`/tmp`; redirects outside `$TMPDIR`/`/tmp`/`/dev/null`; `sed -i`; Python file writes; mutating git, uv/pip and Docker commands | **deny** |
| `tools`/`disallowedTools` in agent frontmatter | The agents get Read, Grep, Glob and Bash only. Edit, Write and NotebookEdit are explicitly disallowed | tool not available |
| `worktree_fingerprint.py` (in the `execute-task` skill) | Fingerprints HEAD, refs, status and changed-file contents before and after each review or QA delegation | detective: the result is rejected |
| Permission rules (`.claude/settings.json`) | `allow` routine read-only and gate commands; `ask` for git history and destructive operations; `deny` reading `.env` and destructive git. A deny rule always wins over a hook's allow | per rule |
| Sandbox (`.claude/settings.local.json`) | OS-level filesystem and network limits. It blocks reading `./.env` and writing `.claude/settings.json`, `agents/`, `skills/` and `hooks/` | per session, not per agent |
| `format_python.py` (PostToolUse) | Runs `ruff format` on edited Python files. Lint autofixes are not applied | not a control |

**Verified runtime behaviour (T06A, 2026-12-09, Claude Code 2.1.340):**
- **Hooks reload mid-session.** Project hooks fired in the main session and in subagents minutes after `settings.json` changed, as the transcripts show. A newly registered hook denied a command in the same session.
- **Subagent hooks.** Agent-frontmatter hooks were active for newly started subagents. PreToolUse payloads inside subagents carry `agent_id`/`agent_type`.
- **Live probes.**
  - In subagents: `touch` and `sed -i` in the repo, a repo redirect, `-m live`, `FINDORA_ALLOW_PAID_CALLS=1` and `docker compose config` were all denied, while read-only commands ran. The work-tree fingerprint was unchanged afterwards.
  - In the main session: `docker compose config` was denied.
- **`ask` is not enforcement.** The session runs in auto mode. A hook `ask` goes to the human permission prompt, and a human can approve it without knowing which agent is asking. That is how the QA agent's `pytest -m live` ran during T02 (0 tests selected, so no cost).
- **A per-agent `permissionMode` is ignored** when the parent session runs in auto, acceptEdits or bypassPermissions mode (Claude Code docs). The agents therefore do not rely on it.

**Limits of command-based guardrails.** The PreToolUse guards read the Bash command *as text*. They are a backstop, not a guarantee:
- **Hidden behaviour.**
  - A guard cannot see inside scripts or programs: `uv run python script.py`, a Makefile target, or a test that reads `.env` itself.
  - It cannot follow variable indirection, `base64 -d | sh`, or files created earlier and executed later.
- **Interpreters.** Any interpreter can write files or open sockets in ways no pattern recognises. Only common Python write calls are detected.
- **False positives.** Text that merely *mentions* a trigger can be blocked: documentation heredocs containing `pytest -m live`, or any mention of `.env`. In the main session these are asks or denies to work around (use the Edit tool). In subagents they are denies, which is acceptable for read-only roles.
- **Other tools.** The Read tool is governed by permission rules and the sandbox, not by these hooks. `Read(./.env)` is denied in `settings.json`.
- **Fingerprint context.** Inside the sandbox, placeholder device files appear as untracked files in the repository root. Take the before and after fingerprints in the same context (both sandboxed), or the check reports a false change.
- **Sandbox scope.** The sandbox allows writes to the whole repository for every agent. Per-agent filesystem limits are not available, which is why the fingerprint check exists.
- **What actually stops a paid call:**
  - **Today:** no live tests exist yet. The pytest default `addopts = "-m 'not live'"` deselects them, and CI and agents never receive API keys. The guards are the final backstop; they also flag `-o addopts=` overrides.
  - **Not yet implemented:** the code-level gate in which live tests *also* require `FINDORA_ALLOW_PAID_CALLS=1` (for example, a conftest skip). It is due with the first live test (T09), as ADR-0002 requires.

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
- Hooks require `python3` (>= 3.10; a portability test parses them with 3.10 grammar) and `uv` on the developer machine. A hook that cannot run fails *open* (a non-blocking hook error), so the portability test matters. Their regression tests (`tests/hooks/`) run in the default suite, in CI and in the Docker dev image.
