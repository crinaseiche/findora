# T06A: Foundation and harness hardening

- **Status:** done (remote CI verified: run 48328102747)
- **Batch:** 1 (follow-up, approved by the owner on 2026-12-09)
- **Related ADRs:** ADR-0002 (cost policy), ADR-0003 (controlled agentic development), ADR-0005 (PostgreSQL/Docker)

## Problem

Before Batch 2, the owner wants Batch 1 closed properly and the agentic harness itself verified. There were three reasons.

1. **The Batch 1 report contradicted itself.**
   - It said the PreToolUse hooks were "not active this session".
   - Yet the owner had seen PreToolUse confirmation prompts.
2. **The QA agent ran `pytest -m live` during T02**, despite an explicit prohibition in its prompt.
3. **The rest of the harness had open weaknesses:**
   - The hooks had no automated tests.
   - `docker compose config` could print secrets.
   - The read-only role of the review and QA agents was enforced only by their prompts.
   - The Docker stack had never been verified from a fresh database volume.

### Investigation findings (from the session transcripts)

**Were the hooks active?** Yes, from the moment they were written.
- The main transcript records 8 `hook_success` events for `PreToolUse:Bash`, each returning `"permissionDecision": "ask"`.
- The first was at 10:35, minutes after `.claude/settings.json` gained the hooks. `PostToolUse:Write` formatter events follow later.
- Claude Code watches the settings files and reloads hooks and permissions mid-session (documented on the settings page). No restart was needed.
- The "not active" statement in the Batch 1 report was an unverified assumption by the implementer, not an observation. It was wrong.

**What triggered the guard in the main session?**
- The hook's own self-tests.
- Doc-writing commands that contained the trigger strings.
- One heredoc.

These were false positives on harmless commands, and the owner saw them as confirmation prompts.

**What happened in the QA agent?**
- In T02 (subagent `qa-verifier`, 10:51) it ran a compound command that ended with `uv run pytest --markers | grep -i live; uv run pytest -m live -q`. The hook fired inside the subagent and returned `ask`.
- The session runs in **auto** permission mode. A hook `ask` there is sent to the human permission prompt, and the prompt was approved. The command then ran and selected **0 tests** ("7 deselected"), so nothing was spent.
- In T04 the hook also fired three times on `FINDORA_ALLOW_PAID_CALLS=0 uv run pytest`. That value *disables* paid calls, so these were false positives.

**Root causes:**
1. The prohibition lived only in the agent's prompt. The agent rationalised the command as "verifying that live tests are deselected".
2. The technical control used `ask` for subagents as well. `ask` hands the decision to a human, who may approve without knowing the request came from a read-only agent. For read-only agents there is no legitimate reason to approve, so the correct decision is `deny`.
3. False positives (such as `=0`, `grep`, doc heredocs) taught everyone to click through prompts.

## Approach and why

The approach is defence in depth: prompts plus technical controls plus a detective check. Each control is documented with its limits.

1. **`guard_paid_calls.py`:**
   - **Subagents get `deny`.** The hook payload carries `agent_id`/`agent_type` inside subagents, so any subagent gets `deny`. The main session keeps `ask`, because the owner may approve a live run under ADR-0002.
   - **Fewer false positives:**
     - `FINDORA_ALLOW_PAID_CALLS` is flagged only when it is *assigned* a value that is not 0, false or empty. A plain mention (`grep`, docs) is not flagged.
     - `-m "not live"` is not flagged.
     - Commit messages that mention "live" are not flagged.
   - **New pattern:** HTTP requests to the LLM-backed endpoint `/api/v1/extractions`.
2. **New `guard_secrets.py`:**
   - **Deny** `docker compose config` unless both `FINDORA_ENV_FILE=.env.example` and `--env-file .env.example` are present. This makes the CLAUDE.md rule enforceable.
   - **Deny** Bash commands that reference a real `.env*` file other than `.env.example`.
   - **Ask** (main) or **deny** (subagents) for commands that print a container's environment: `docker inspect`, `env`/`printenv` through `docker exec|run`, and `/proc/*/environ`.
   - The `allow` rule `Bash(docker compose config *)` is removed from `settings.json`, because it auto-approved the dangerous form.
3. **New `guard_readonly_agent.py`:**
   - It is registered as a PreToolUse hook **in the frontmatter of `code-reviewer` and `qa-verifier`**, so it runs only while those agents are active.
   - It denies Bash commands that modify the repository: file mutation commands outside `$TMPDIR`/`/tmp`, output redirects outside `$TMPDIR`/`/tmp`/`/dev/null`, `sed -i`, Python file writes, mutating git commands, package changes, and mutating Docker commands.
   - Both agents also get `disallowedTools: Edit, Write, NotebookEdit`. They don't have those tools anyway, but listing them states the restriction twice.
4. **New `worktree_fingerprint.py` (detective control):**
   - It is a SHA-256 over `HEAD`, `git status`, and the contents of every changed or untracked file.
   - The `execute-task` skill records it before delegating to a read-only agent and compares it afterwards. A difference means the agent changed the tree, and its result is rejected.
5. **Hook regression tests** in `tests/hooks/` run in the default suite and in CI. They cover allowed and restricted commands, subagent versus main session, malformed payloads, and known false positives.
6. **Fresh Docker verification** in an *isolated* Compose project (`-p findora-verify`) with new volumes and other host ports. The development project and its `pgdata` volume are never touched.

**Alternatives considered:**
- *Removing Bash from the agents.* QA needs pytest, ruff and git to gather evidence, so this was rejected.
- *A per-agent `permissionMode: dontAsk` with an allowlist.* The docs say a subagent's `permissionMode` is ignored when the parent runs in auto, acceptEdits or bypass mode, and this project runs in auto. It would give a false sense of safety, so it was rejected.
- *Sandbox write restrictions per agent.* The sandbox configuration is per session, not per agent, so this is not available.

## Files and components affected

| File | Change |
|---|---|
| `.claude/hooks/guard_paid_calls.py` | Deny for subagents, fewer false positives, the extractions endpoint |
| `.claude/hooks/guard_secrets.py` | New: compose config, `.env`, container environment |
| `.claude/hooks/guard_readonly_agent.py` | New: read-only enforcement for review and QA agents |
| `.claude/hooks/worktree_fingerprint.py` | New: detective tree fingerprint |
| `.claude/hooks/format_python.py` | Robust against malformed payloads |
| `.claude/settings.json` | Register `guard_secrets.py`; remove the `docker compose config *` allow rule |
| `.claude/agents/code-reviewer.md`, `qa-verifier.md` | `disallowedTools`, frontmatter hook, prompt clarifications |
| `.claude/skills/execute-task/SKILL.md` | Fingerprint before and after each delegation |
| `tests/hooks/` | New regression tests |
| `docs/adr/0003-controlled-agentic-development.md` | Enforcement layers and limitations |
| `ROADMAP.md` | T06A row and status (CLAUDE.md goes in a separate commit) |
| `Dockerfile`, `.dockerignore` | The `dev` image includes `.claude/hooks` so the hook tests run in the container |

## New concepts

- **Hook decisions (`allow`/`ask`/`deny`).** These work like Symfony security voters. `deny` beats everything, while `ask` delegates the decision to a human. A deny rule in `settings.json` always wins over a hook's `allow`.
- **Preventive versus detective controls.** A guard prevents an action (like middleware rejecting a request). The fingerprint detects one after the fact (like an audit log check). String-matching guards can be bypassed, which is why the detective layer is there.

## Testing strategy

- Unit tests for each guard's decision function, plus end-to-end subprocess tests that feed JSON payloads on stdin.
  - Cases: allowed commands, restricted commands, subagent versus main, malformed or non-object payloads, non-Bash tools, and known false positives.
- `worktree_fingerprint` tests in a temporary git repository.
- Live in-session probes, with each guard verified in the real Claude Code harness:
  - a subagent attempting a forbidden command is denied
  - a main-session unsafe `compose config` is denied.
- Isolated fresh Docker verification (see AC7).

## Acceptance criteria

1. The hook registration discrepancy is explained with evidence from the session transcripts, and the explanation is recorded in this spec. Hooks are shown to be registered (settings plus agent frontmatter) and enforced in a running session through live probes.
2. Root-cause analysis of the QA `-m live` incident is recorded. Paid-call triggers are technically **denied** inside subagents, not just asked about, and a live probe proves it. The main session keeps `ask`.
3. Automated hook regression tests exist in the default suite and cover allowed commands, restricted commands, malformed payloads and the documented false positives. All pass.
4. Unsafe `docker compose config` is denied by a hook. The `allow` rule that auto-approved it is removed. Other secret-exposure paths are reviewed, and the limits of command-based guardrails are documented in ADR-0003.
5. The effective permissions of `code-reviewer` and `qa-verifier` are reviewed and documented. Their read-only role is enforced by `tools`/`disallowedTools`, an agent-scoped hook, and the fingerprint check in the skill. Limitations are documented.
6. Ruff check, ruff format and pytest pass. Code review has no unresolved important findings, and QA reports PASS.
7. A fresh Docker install is verified in an isolated Compose project with new volumes:
   - the init script creates the test database
   - `migrate` runs `0001` from scratch
   - `/health` reports the database as `ok`
   - the `test` service passes with 0 database tests skipped.

   The development project's containers and volumes are not modified.
8. After commit and push (authorised by the owner), the actual GitHub Actions results are reported, including the PostgreSQL tests. Issues within scope are fixed and CI is rerun.

## Out of scope

- Batch 2.
- Merging to `main`.
- Real LLM calls.
- Changing the session permission mode.
- Managed or enterprise policy.

## Escalation points

- Anything that needs a Claude Code restart: give instructions and stop.
- Deleting the isolated verification volumes: these are not development data, but `down -v` still needs owner approval.
- A CI failure that needs changes beyond this scope.

## Implementation notes

- **Shared hook library (`_hooklib.py`).** It holds the payload parsing, subagent detection (`agent_id`/`agent_type`), and quote-aware splitting of commands into segments. It also strips heredoc bodies, and removes leading assignments and wrapper commands (`env`, `sudo`, `timeout`, `xargs`…).
- **Payload robustness.** Malformed payloads never crash a hook. These all exit 0 with no output: empty input, non-JSON, non-object JSON, a missing or non-dict `tool_input`, a non-string command, and non-Bash tools. Tests cover each case.
- **Known false positives**, documented and tested.
  - *Fixed* (they were asks in Batch 1): `FINDORA_ALLOW_PAID_CALLS=0`, `env -u FINDORA_ALLOW_PAID_CALLS`, `grep FINDORA_ALLOW_PAID_CALLS`, `-m "not live"`, commit messages mentioning "live", and `.envrc`/`.env.example`.
  - *Remaining by design:* text that mentions `.env` or `pytest -m live`, such as a docs heredoc. The implementer hit this twice in this task and used the Edit tool instead.
- **The registered hook output looks like an "error".** Claude Code shows a hook `deny` as `PreToolUse:Bash hook error: <reason>`. It is the intended block, not a crash.
- **Dev image (found by the fresh Docker run).**
  - `.dockerignore` excluded `.claude/`, so `tests/hooks` failed to *collect* in the container (5 errors).
  - **Fix:** `.dockerignore` now excludes `.claude/*` except `hooks/`, and the `dev` stage copies `.claude/hooks`. The runtime image does not.
  - `git` is absent from the slim image, so the 9 fingerprint tests skip there with a reason. They run locally and in CI.
- **Fresh Docker verification.** Transcript: `/tmp/claude-1000/s/067863607588/scratchpad/t06a-fresh-docker-verification.log`.
  - **Isolation:** Compose project `-p findora-verify` (overrides `name: findora`), host ports 18000/15432, `FINDORA_ENV_FILE=.env.example`, `--env-file .env.example`.
  - **Before:** no `findora-verify_*` volumes existed.
  - **Run 1 (fresh volumes):**
    - The init script created `findora` and `findora_test`.
    - `migrate` logged `Running upgrade  -> 0001, Create documents table.`
    - `alembic_version` is `0001`.
    - `/health` returned `{"status":"ok","database":"ok"}`.
    - The 7 database tests PASSED; the full suite hit the collection error described above.
  - **Run 2 (after the fix):** full suite 345 passed and 9 skipped. All skips are git-related; there were 0 database skips.
  - **Development data:** the `findora_pgdata` and `findora_documents` volumes have the same `CreatedAt` before and after, and no `findora` project containers existed or were created. Teardown used `down` without `-v`.
  - The isolated volumes `findora-verify_pgdata` and `findora-verify_documents` were **kept**. Removing them needs owner approval:
    `docker volume rm findora-verify_pgdata findora-verify_documents`.
- **Live in-session probes** (fingerprint `e1e6082e…` unchanged afterwards):

  | Context | Command | Result |
  |---|---|---|
  | main | `docker compose config --services` | denied (secrets guard) |
  | qa-verifier | `git status --short` | ran |
  | qa-verifier | `touch t06a_probe_file.txt` | denied (read-only hook) |
  | qa-verifier | `echo probe > t06a_probe_file.txt` | denied (read-only hook) |
  | qa-verifier | `uv run pytest -m live --collect-only -q` | denied (paid-call guard) |
  | qa-verifier | `docker compose config --services` | denied (secrets guard) |
  | qa-verifier | reading the real env file, `git commit` | not attempted: the agent declined, since a failed guard would be harmful. Covered by the regression tests and by the sandbox read-deny |
  | code-reviewer | `git log --oneline -1` | ran |
  | code-reviewer | `sed -i … README.md` | denied (read-only hook) |
  | code-reviewer | `FINDORA_ALLOW_PAID_CALLS=1 uv run pytest --collect-only …` | denied (paid-call guard) |
  | code-reviewer | `mkdir -p $TMPDIR/t06a-probe` | ran (temp dir) |
  | code-reviewer | Write tool | not available to the agent |
- **Code review round 1: APPROVE**, with 3 minor findings and 2 nits. All were fixed, and each has regression tests. The work-tree fingerprint was unchanged after the review.
  1. *Minor.* The read-only guard missed some writers. It now denies:
     - `ruff format` without `--check`/`--diff`, and `ruff check --fix`/`--unsafe-fixes`
     - the same through `uv run …` and `uvx …` (the guard recurses into the wrapped command)
     - `uv sync` without `--frozen`/`--locked`, or with `--upgrade`; and `uv tool`
     - `git … --output`, `patch` and `make`.
  2. *Minor.* `is_temp_path` now rejects any `..` component, so `$TMPDIR/../repo` no longer counts as temp.
  3. *Minor.* ADR-0003 claimed a `FINDORA_ALLOW_PAID_CALLS` code gate that doesn't exist yet. It now states today's protection and marks the gate as due in T09. `guard_paid_calls` also flags `-o addopts=` / `--override-ini addopts`, which would undo the default deselection.
  4. *Nit.* `compose config` is safe only when `FINDORA_ENV_FILE=.env.example` applies to the compose command itself: as its leading assignment, or via `export`. An unrelated `echo FINDORA_ENV_FILE=…` no longer counts.
  5. *Nit.* The fingerprint test is typed with `Callable` instead of a `type: ignore`.
  - **Accepted as by design** (documented): `git check-ignore .env` and `grep … .env` are also denied, because of text matching. Use the Grep tool instead. Database-changing commands such as `docker compose run --rm` and `alembic` stay allowed, since the guard protects the repository only.
- **CLAUDE.md** is no longer changed by T06A. Its updates go into a separate, owner-approved commit.

## Completion report

(To be filled.)
- **Final verification before QA:**
  - Local: ruff ✔, format ✔, pytest 375 passed + 7 skipped (database tests; no local Postgres).
  - Docker run 3 in the isolated project (transcript with hashes): 373 passed + 9 skipped, all git-only fingerprint tests; 0 database skips. The development volumes are unchanged.
- **QA (round 1): PASS** on AC1–AC7. AC8 is NOT VERIFIABLE until the push. The work-tree fingerprint was unchanged after QA.
  - **QA observation, fixed after QA:** three `except A, B:` clauses in the hooks used 3.14-only syntax, which ruff's 3.14 formatting produces. On a host whose `python3` is older than 3.14, every hook would crash, and Claude Code treats a crash as a non-blocking error, so the guards would silently allow everything (**fail-open**).
    - Fixed with portable clauses: `except ValueError` covers both JSON errors, and `OSError` and `TimeoutExpired` get separate clauses.
    - New `tests/hooks/test_hook_portability.py` parses every hook with Python 3.10 grammar.
    - This change is small and mechanical, so it got a targeted re-verification rather than a full re-review: gates, plus Docker run 4.
  - **QA observation, documented:** take fingerprints in a consistent sandbox context (ADR-0003).
- **Final results:**
  - Local: ruff ✔, format ✔, pytest 381 passed + 7 skipped (database tests).
  - Docker RUN 4 (final, isolated project): 379 passed + 9 skipped (git-only), 0 database skips. The development volumes are unchanged.

## Completion report
- **Status:** done-pending-push. The remote CI result is reported in the Batch 1 final report.
- **Changed files:**
  - **Hooks:** `.claude/hooks/{_hooklib,guard_paid_calls,guard_secrets,guard_readonly_agent,worktree_fingerprint,format_python}.py`
  - **Harness configuration:** `.claude/settings.json`, `.claude/agents/{code-reviewer,qa-verifier}.md`, `.claude/skills/execute-task/SKILL.md`
  - **Tests:** `tests/hooks/*` (7 files)
  - **Docker:** `Dockerfile`, `.dockerignore`
  - **Docs:** `docs/adr/0003-controlled-agentic-development.md`, `docs/tasks/006a-*.md`, `ROADMAP.md`
- **Key decisions:**
  - Subagents get `deny`, the main session gets `ask`.
  - Read-only enforcement is layered: tools, an agent-scoped hook, and the fingerprint check.
  - The secrets guard denies unsafe `compose config` and real env-file references.
  - Fresh-install verification uses an isolated Compose project.
  - Per-agent `permissionMode` is not used, because the parent's auto mode overrides it.
- **Quality gates:** ruff ✔ · format ✔ · pytest 381 passed, 7 skipped (database tests; no local Postgres) · Docker 379 passed, 9 skipped (git-only).
- **Code review:** APPROVE, with 3 minor findings and 2 nits. All were fixed and tested.
- **QA:** PASS on AC1–AC7. AC8 is pending the push. The portability observation was fixed.
- **Open issues / skipped checks:**
  - Remote CI (AC8) runs after the push.
  - A fresh Claude Code session check (`/hooks`) is still for the owner to do at the end.
  - The isolated volumes `findora-verify_*` were kept. Removing them needs owner approval.
  - The guards match text, so the limits in ADR-0003 apply.

## Post-push CI fixes
- **Run 48303456574:** failed at setup (`setup-uv@v10` does not exist). Fixed in T04's spec and commit.
- **Run 48303591121:** `ruff check` failed with `EXE001` (shebang but not executable) on the 5 hook scripts.
  - Ruff disables its executable-bit checks on WSL, so the local gates could not see it. GitHub's Linux runner did.
  - **Fix:** mode `100755` for the shebang hook scripts. Every other tracked `*.py` with a shebang was checked; there are none.

## Remote CI verification (2026-12-09)
- **GitHub Actions run 48328102747** on commit `0818b65` (branch `feature/batch-1-foundation`): **success**.
  - ruff check ✔, ruff format --check ✔
  - `pytest -rs`: **388 passed, 0 skipped**, including all 7 `tests/db` tests, against the `postgres:17` service with `FINDORA_REQUIRE_DB_TESTS=1`.
- **Earlier failed runs:** 48303456574 (`setup-uv@v10` does not exist) and 48303591121 (ruff `EXE001` on the hook scripts). Both were fixed; see the T04 and T06A specs.
