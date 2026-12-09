"""Regression tests for `.claude/hooks/guard_paid_calls.py` (ADR-0002, T06A)."""

import json

import pytest

from tests.hooks.conftest import bash_payload, decision_of, load_hook, run_hook

guard = load_hook("guard_paid_calls")

PAID_CALL_COMMANDS = [
    "uv run pytest -o addopts= -q",
    "uv run pytest --override-ini=addopts= tests",
    "uv run pytest -o 'addopts=-q'",
    "uv run pytest -m live",
    "uv run pytest -m 'live'",
    'uv run pytest -m "live and not slow"',
    "uv run pytest -m=live -q",
    "uv run pytest -mlive",
    "uv run pytest --markexpr live",
    'PYTEST_ADDOPTS="-m live" uv run pytest',
    "uv run python -m pytest -q -m live",
    # The T02 incident, verbatim shape: a compound command ending in a live run.
    "uv run pytest --markers | grep -i live; uv run pytest -m live -q 2>&1 | tail -2",
    "FINDORA_ALLOW_PAID_CALLS=1 uv run pytest",
    "export FINDORA_ALLOW_PAID_CALLS=true",
    "export FINDORA_ALLOW_PAID_CALLS",
    "docker compose run -e FINDORA_ALLOW_PAID_CALLS=1 test",
    "uv run python -m evals.run --max-documents 5",
    "uv run python evals/run.py",
    "curl -X POST http://127.0.0.1:8000/api/v1/extractions -d '{}'",
    "python3 -c \"import httpx; httpx.post('http://localhost:8000/api/v1/extractions')\"",
]

SAFE_COMMANDS = [
    "uv run pytest",
    "uv run pytest -rs -q tests/test_health.py",
    'uv run pytest -m "not live"',
    "uv run pytest -m 'not live'",
    "uv run ruff check .",
    "git status",
    # Known false positives of the T01 version, now allowed:
    "FINDORA_ALLOW_PAID_CALLS=0 uv run pytest -rs",
    "env -u GEMINI_API_KEY FINDORA_ALLOW_PAID_CALLS=0 uv run pytest -q",
    'FINDORA_ALLOW_PAID_CALLS="" uv run pytest',
    "grep -rn FINDORA_ALLOW_PAID_CALLS .github/ docs/",
    "env -u FINDORA_ALLOW_PAID_CALLS uv run pytest",
    'git commit -m "T02: add live marker"',
    "git log --grep live",
    "grep -n live pyproject.toml",
    "uv run pytest tests/test_live_marker_config.py",
    "curl -s http://127.0.0.1:8000/health",
]


@pytest.mark.parametrize("command", PAID_CALL_COMMANDS)
def test_paid_call_commands_are_detected(command: str) -> None:
    assert guard.find_paid_call_reason(command) is not None


@pytest.mark.parametrize("command", SAFE_COMMANDS)
def test_safe_commands_are_not_flagged(command: str) -> None:
    assert guard.find_paid_call_reason(command) is None


@pytest.mark.parametrize(
    "command",
    [
        "uv run pytest -m live",
        "uv run pytest -o addopts= -q",
        "FINDORA_ALLOW_PAID_CALLS=1 uv run pytest",
        "uv run python -m evals.run --max-documents 5",
        "curl -X POST http://127.0.0.1:8000/api/v1/extractions -d '{}'",
    ],
)
def test_main_session_is_asked(command: str) -> None:
    code, output, _ = run_hook("guard_paid_calls", json.dumps(bash_payload(command)))

    assert code == 0
    assert decision_of(output) == "ask"


@pytest.mark.parametrize("command", PAID_CALL_COMMANDS)
def test_subagents_are_denied(command: str) -> None:
    payload = bash_payload(command, subagent=True)

    code, output, _ = run_hook("guard_paid_calls", json.dumps(payload))

    assert code == 0
    assert decision_of(output) == "deny"
    assert (
        "Subagents may never make paid LLM calls"
        in output["hookSpecificOutput"]["permissionDecisionReason"]
    )


def test_agent_type_alone_identifies_a_subagent() -> None:
    payload = {"tool_name": "Bash", "tool_input": {"command": "uv run pytest -m live"}}
    payload["agent_type"] = "code-reviewer"

    _, output, _ = run_hook("guard_paid_calls", json.dumps(payload))

    assert decision_of(output) == "deny"


@pytest.mark.parametrize("command", SAFE_COMMANDS)
@pytest.mark.parametrize("subagent", [False, True])
def test_safe_commands_produce_no_output(command: str, subagent: bool) -> None:
    code, output, _ = run_hook(
        "guard_paid_calls", json.dumps(bash_payload(command, subagent=subagent))
    )

    assert (code, output) == (0, None)


def test_malformed_payloads_are_ignored(malformed_payload: str) -> None:
    code, output, stderr = run_hook("guard_paid_calls", malformed_payload)

    assert (code, output) == (0, None)
    assert "Traceback" not in stderr
