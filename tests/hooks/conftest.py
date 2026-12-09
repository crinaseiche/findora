"""Helpers for testing the Claude Code hooks in `.claude/hooks/` (T06A).

The hooks are standalone scripts, not part of the `findora` package. Tests
load them as modules for unit tests, and run them as subprocesses with a JSON
payload on stdin for end-to-end tests (exactly how Claude Code calls them).
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

HOOKS_DIR = Path(__file__).resolve().parents[2] / ".claude" / "hooks"


def load_hook(name: str) -> ModuleType:
    if str(HOOKS_DIR) not in sys.path:
        sys.path.insert(0, str(HOOKS_DIR))
    spec = importlib.util.spec_from_file_location(name, HOOKS_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def bash_payload(command: str, *, subagent: bool = False) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    if subagent:
        payload["agent_id"] = "a123"
        payload["agent_type"] = "qa-verifier"
    return payload


def run_hook(name: str, stdin: str) -> tuple[int, dict[str, Any] | None, str]:
    """Run a hook script; return (exit code, parsed decision or None, stderr)."""
    result = subprocess.run(
        [sys.executable, str(HOOKS_DIR / f"{name}.py")],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    output = result.stdout.strip()
    return result.returncode, (json.loads(output) if output else None), result.stderr


def decision_of(output: dict[str, Any] | None) -> str | None:
    if output is None:
        return None
    return output["hookSpecificOutput"]["permissionDecision"]


MALFORMED_PAYLOADS = [
    "",
    "not json",
    "[]",
    "null",
    '"a string"',
    "{}",
    '{"tool_name": "Bash"}',
    '{"tool_name": "Bash", "tool_input": "uv run pytest -m live"}',
    '{"tool_name": "Bash", "tool_input": {"command": 42}}',
    '{"tool_name": "Read", "tool_input": {"file_path": ".env"}}',
]


@pytest.fixture(params=MALFORMED_PAYLOADS)
def malformed_payload(request: pytest.FixtureRequest) -> str:
    return request.param
