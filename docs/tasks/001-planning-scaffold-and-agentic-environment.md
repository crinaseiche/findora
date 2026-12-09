# T01: Planning scaffold and agentic development environment

- **Status:** done
- **Batch:** 1
- **Related ADRs:** [0001](../adr/0001-two-stage-scope-invoices-first.md), [0002](../adr/0002-llm-provider-and-cost-policy.md), [0003](../adr/0003-controlled-agentic-development.md)

## Problem

The approved plan, decisions and working methodology existed only in a conversation. The repository had:
- no roadmap, ADRs or task specifications
- no independent review or QA agents
- no repeatable task-execution procedure
- an untracked `CLAUDE.md`
- an incomplete `.gitignore`.

## Approach and why

Record the plan as versioned Markdown: ROADMAP, ADRs and numbered task specifications. Add a lightweight Claude Code setup:
- two read-only subagents (code reviewer and QA verifier)
- one task-execution skill
- two small hooks (a paid-call guard and Python formatting)
- extended permission rules.

All of it is plain files in the repo, so there's no agent infrastructure to operate and no MCP servers. Every file can be reviewed like code.

## Files and components affected

| File | Change |
|---|---|
| `ROADMAP.md` | New. Stage 1 batches and tasks with status; Stage 2 marked not active; budget summary |
| `docs/adr/README.md`, `0000-template.md`, `0001`–`0003` | New |
| `docs/tasks/000-template.md`, `001`–`006` | New. Specs for the whole of Batch 1 |
| `CLAUDE.md` | Tracked from now on. Adds the workflow, autonomy and escalation rules, and the paid-call policy |
| `.claude/agents/code-reviewer.md`, `.claude/agents/qa-verifier.md` | New read-only subagents |
| `.claude/skills/execute-task/SKILL.md` | New task-execution skill |
| `.claude/hooks/guard_paid_calls.py`, `.claude/hooks/format_python.py` | New hooks (standard library only) |
| `.claude/settings.json` | Existing rules kept; adds hooks and extra allow/ask/deny rules |
| `.gitignore` | Adds `.ruff_cache/`, IDE folders and the `.claude/` allowlist pattern; fixes the missing trailing newline |

## New concepts

- **ADRs:** short records of architectural decisions. Comparable to the RFC or "decision log" pages that Symfony and Laravel teams keep in a wiki, except these are versioned with the code.
- **Claude Code subagents:** separate agent contexts with a restricted tool list. A read-only reviewer can't "fix" its own findings, which keeps it independent.
- **Skills:** reusable, versioned instructions that load on demand. Think of a documented Artisan command, written for an agent.
- **Hooks:** shell commands the harness runs before or after a tool call. They work like middleware around the agent's actions.

## Testing strategy

There is no application code to test. The checks are:
- **Quality gates:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest`. Pytest has collected no tests so far, so exit code 5 is the expected baseline.
- **Paid-call guard:** feed it sample hook JSON.
  - It returns an "ask" decision for `FINDORA_ALLOW_PAID_CALLS=1 …`, for `uv run pytest -m live` and for `uv run python -m evals.run`.
  - It stays silent for `uv run pytest` and for `uv run pytest -m "not live"`.
- **Format hook:** feed it a non-Python path; it does nothing and exits 0.
- `.claude/settings.json` parses as JSON.
- **Gitignore check** with `git check-ignore`:
  - `.claude/settings.local.json` and `.claude/loop.md` are ignored.
  - The agents, skill, hooks and `settings.json` are not ignored.
- **Smoke runs:** the code-reviewer and QA agents each run once against this task.

## Acceptance criteria

1. Every file in the table exists and is consistent with ADR-0001/0002/0003 and the Batch 1 specs.
2. Neither subagent has Edit or Write in its `tools` list. Both prompts forbid live tests, paid API calls, evaluation runs and reading `.env`.
3. The paid-call hook returns `permissionDecision: "ask"` for all three trigger patterns and produces no decision for the default pytest command or for `-m "not live"`.
4. Every rule in the original `.claude/settings.json` is still present.
5. `.gitignore` lets the shared `.claude/` configuration be versioned and ignores local and personal files.
6. The ROADMAP shows Batches 1–5 with task status, and Stage 2 is clearly marked not active.
7. No application code (`*.py` outside `.claude/hooks/`), dependency, Docker or CI file changes.
8. The quality gates show no regression from the baseline (ruff check passes, ruff format check passes, pytest collects no tests), and the QA agent reports PASS.
9. A single local commit for T01 on `feature/batch-1-foundation`, with only the T01 files staged.

## Out of scope

Application code, dependencies, Docker, CI, MCP servers.

## Escalation points

The sandbox write-protects `.claude/settings.json`, `.claude/skills/` and `.claude/hooks/`, so writing them may trigger permission prompts.

## Implementation notes

- **Baseline (before T01):** `ruff check` passes.
  - `ruff format --check` fails only because the sandbox puts unreadable placeholder files under `.claude/` (for example `loop.md`). Once `.gitignore` ignores `.claude/*`, ruff skips them, because ruff respects `.gitignore` by default.
  - `pytest` collects 0 tests (exit code 5).
- **Sandbox artefacts:** the sandbox also shows dotfiles at the repo root (`.bashrc`, `.mcp.json`, …) as untracked character devices. They aren't real project files and are not staged. Files are always staged by explicit name.

- **Original `.claude/settings.json` rules** (read before modifying; the file was never committed, so they are recorded here for AC4):
  - allow: `Bash(git status *)`, `Bash(git diff *)`, `Bash(uv run ruff check .)`
  - ask: `Bash(git commit *)`, `Bash(git push *)`, `Bash(uv add *)`
  - deny: `Read(./.env)`, `Edit(./.env)`, `Bash(git reset --hard *)`, `Bash(git clean *)`

  All of them are kept unchanged in the new file.
- **Custom subagents load only when a session starts.** The first T01 review therefore ran on the built-in read-only `Explore` agent, which has no Edit or Write tools, with instructions to follow `.claude/agents/code-reviewer.md` exactly. QA ran on the registered `qa-verifier`.
- **Review finding 6 (deny other `.env.*` variants):** not applied as `Read(./.env.*)`. In Claude Code, deny rules take precedence over allow rules, so that pattern would also block `.env.example`. The specific local variants (`.env.local`, `.env.*.local`) are denied instead, and `.gitignore` keeps every `.env.*` except `.env.example` out of git.

## Completion report

- **Status:** done
- **Changed files:**
  - `ROADMAP.md`, `CLAUDE.md` (now tracked)
  - `docs/adr/{README,0000,0001,0002,0003}`
  - `docs/tasks/{000..006}`
  - `.claude/agents/{code-reviewer,qa-verifier}.md`
  - `.claude/skills/execute-task/SKILL.md`
  - `.claude/hooks/{guard_paid_calls,format_python}.py`
  - `.claude/settings.json`
  - `.gitignore`
- **Key code paths:**
  - `guard_paid_calls.py` reads the PreToolUse JSON and matches three paid-call triggers. For `-m` it parses the marker expression, and only when the command contains `pytest`. It prints `permissionDecision: "ask"` or nothing.
  - `format_python.py` runs `ruff format` on edited `.py` files and never fails the hook.
- **Decisions:**
  - `.claude/` is versioned through a `.gitignore` allowlist.
  - The deny rules don't include `.env.*`, because that would also block `.env.example`.
  - The hooks use only the standard library and avoid Python-3.14-only syntax.
- **Quality gates:**
  - ruff check ✔
  - ruff format --check ✔ (23 files)
  - pytest: no tests collected (exit 5, the expected baseline)
- **Code review:** APPROVE. 2 minor findings and 4 nits.
  - Fixed:
    - QA's localhost requests are limited to non-LLM endpoints.
    - The `load_dotenv` caveat is added to T02 AC2.
    - The hook description in ADR-0002 and CLAUDE.md is made accurate.
    - The hook now catches `PYTEST_ADDOPTS="-m live"`.
    - The hook no longer raises a false positive on `git commit -m`.
    - Hook payloads are type-checked.
    - The reviewer's allowed commands are extended.
  - Not applied (with reason): deny `.env.*`. See the implementation notes.
- **QA:** OVERALL PASS. AC1–AC8 PASS. AC9 (the commit) was pending by design and is satisfied by this commit.
- **Open issues / skipped checks:**
  - Custom agents need a session restart to register, so the first review ran on the read-only Explore agent.
  - In this sandbox, `.idea` and `.vscode` are device placeholders, which the directory patterns don't match. On a real checkout they are directories and are ignored.
- **Commit:** see `git log` (subject `T01: ...`).
