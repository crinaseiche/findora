"""Regression tests for `.claude/hooks/guard_readonly_agent.py` (ADR-0003, T06A)."""

import json

import pytest

from tests.hooks.conftest import bash_payload, decision_of, load_hook, run_hook

guard = load_hook("guard_readonly_agent")

# Commands the review and QA agents actually used in Batch 1, plus their
# documented allowed command list. These must keep working.
ALLOWED = [
    "git status --short",
    "git diff HEAD --name-only",
    "git log --oneline -5",
    "git show HEAD:pyproject.toml",
    "git check-ignore -v .claude/settings.local.json",
    "git branch --show-current",
    "git branch",
    "git stash list",
    "git remote -v",
    "git remote get-url origin",
    "git remote",
    "git remote --verbose",
    "git remote -v show origin",
    "git config --get remote.origin.url",
    "uv run ruff check .",
    "uv run ruff format --check .",
    "UV_CACHE_DIR=$TMPDIR/uv-cache uv run pytest -rs -q 2>&1 | tail -3",
    "uv sync --frozen",
    "uv lock --check",
    "uv sync --locked",
    "uv run ruff format --check .",
    "uv run ruff format --diff src",
    "uvx ruff check .",
    "uv run --with pyyaml python -c 'import yaml'",
    "git grep -o TODO",
    "ls -la .claude",
    "cat docs/tasks/006-database-layer.md",
    "grep -rn 'def ' src/ > /dev/null",
    "sha256sum Dockerfile compose.yaml",
    "python3 -c \"import json; d=json.load(open('.claude/settings.json')); print(d['hooks'])\"",
    "python3 -c 'print(1 > 0)'",
    'echo \'{"tool_name": "Bash"}\' | python3 .claude/hooks/guard_paid_calls.py',
    "mkdir -p $TMPDIR/qa && cp -r src $TMPDIR/qa/ && cd $TMPDIR/qa && ls",
    "rm -rf $TMPDIR/qa",
    "uv run pytest > $TMPDIR/out.txt 2>&1",
    "git show HEAD:main.py > /tmp/claude-1000/head/main.py",
    "docker compose --env-file .env.example ps",
    "docker compose --env-file .env.example --profile test run --rm test pytest -rs",
    "docker compose --env-file .env.example logs migrate",
    "curl -s http://127.0.0.1:8000/health",
    "python3 - <<'EOF'\nimport json\nif 2 > 1:\n    print(json.dumps({}))\nEOF",
]

DENIED = [
    "rm src/findora/main.py",
    "rm -rf tests",
    "mv src/findora/config.py /tmp/x",
    "cp $TMPDIR/evil.py src/findora/main.py",
    "touch newfile.py",
    "mkdir src/findora/new",
    "echo hi > src/findora/x.py",
    "echo hi >> README.md",
    'echo hi > "src/x.py"',
    "cat > tests/test_x.py <<'EOF'\nprint(1)\nEOF",
    "uv run pytest | tee report.txt",
    "sed -i 's/a/b/' src/findora/main.py",
    "perl -pi -e 's/a/b/' src/findora/main.py",
    "python3 -c \"open('src/x.py', 'w').write('x')\"",
    "python3 -c \"import pathlib; pathlib.Path('x').write_text('y')\"",
    "python3 - <<'EOF'\nimport shutil\nshutil.rmtree('tests')\nEOF",
    "find . -name '*.pyc' -delete",
    "git checkout -- src/findora/main.py",
    "git restore src",
    "git add -A",
    "git commit -m 'qa'",
    "git stash",
    "git reset --hard",
    "git push origin HEAD",
    "git -C /repo commit -m x",
    "git branch -D feature/x",
    "git remote add evil https://example.invalid/x.git",
    "git remote set-url origin https://example.invalid/x.git",
    # T06B QA: `-v` before the sub-subcommand must not bypass the check.
    "git remote -v add evil https://example.invalid/x.git",
    "git remote --verbose set-url origin https://example.invalid/x.git",
    "git remote -v remove origin",
    "uv add requests",
    "uv lock",
    "uv pip install requests",
    "pip install requests",
    "python3 -m pip install requests",
    "docker compose down -v",
    "docker compose up -d",
    "docker compose --env-file .env.example run test pytest",
    "docker volume rm findora_pgdata",
    "docker rm -f findora-db-1",
    "bash -c 'rm -rf src'",
    'sh -c "echo x > src/x.py"',
    "eval git commit -m x",
    "ls; rm README.md",
    "true && git add .",
    "xargs rm < files.txt",
    # Review round 1 (T06A): formatters, lockfile and other writers.
    "uv run ruff format .",
    "uv run ruff check --fix .",
    "ruff format src",
    "uvx ruff format .",
    "uv run --with ruff ruff check --unsafe-fixes .",
    "uv sync",
    "uv sync --upgrade",
    "uv sync --frozen --upgrade",
    "uv tool install ruff",
    "git diff --output=README.md",
    "patch -p1 < x.diff",
    "make clean",
    "touch $TMPDIR/../../home/user/repo/x",
    "rm -rf /tmp/../home/user/repo",
]


@pytest.mark.parametrize("command", ALLOWED)
def test_read_only_commands_are_allowed(command: str) -> None:
    assert guard.check_command(command) is None


@pytest.mark.parametrize("command", DENIED)
def test_mutating_commands_are_denied(command: str) -> None:
    assert guard.check_command(command) is not None


def test_mv_out_of_the_repo_is_denied() -> None:
    # `mv` deletes its source, so every operand must be a temp path.
    assert guard.check_command("mv src/findora/config.py /tmp/x") is not None
    assert guard.check_command("mv $TMPDIR/a $TMPDIR/b") is None


@pytest.mark.parametrize("command", DENIED[:5])
def test_hook_denies_end_to_end(command: str) -> None:
    code, output, _ = run_hook(
        "guard_readonly_agent", json.dumps(bash_payload(command, subagent=True))
    )

    assert code == 0
    assert decision_of(output) == "deny"
    assert (
        "Read-only agent policy"
        in output["hookSpecificOutput"]["permissionDecisionReason"]
    )


@pytest.mark.parametrize("command", ALLOWED[:5])
def test_hook_is_silent_for_read_only_commands(command: str) -> None:
    code, output, _ = run_hook(
        "guard_readonly_agent", json.dumps(bash_payload(command, subagent=True))
    )

    assert (code, output) == (0, None)


def test_malformed_payloads_are_ignored(malformed_payload: str) -> None:
    code, output, stderr = run_hook("guard_readonly_agent", malformed_payload)

    assert (code, output) == (0, None)
    assert "Traceback" not in stderr
