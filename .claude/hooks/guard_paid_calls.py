#!/usr/bin/env python3
"""Claude Code PreToolUse hook: guard against real, paid LLM API calls.

If a Bash command could trigger paid LLM calls:
- inside a subagent (review/QA agents): **deny**. Read-only agents never have a
  legitimate reason to make paid calls, and an "ask" would hand the decision
  to a human who may not know which agent is asking (see T06A).
- in the main session: **ask**, so the owner can explicitly approve a live run
  under ADR-0002.
Otherwise it prints nothing and the normal permission rules apply.

Standard library only. See ADR-0002 and ADR-0003.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _hooklib import bash_command, emit, is_subagent, read_payload

SAFE_FLAG_VALUES = {"", "0", "false", "no", "off"}

# FINDORA_ALLOW_PAID_CALLS assigned a value: shell `X=1`, `export X=1`,
# docker `-e X=1`, YAML `X: "1"`, Python `os.environ["X"] = "1"`,
# `monkeypatch.setenv("X", "1")`. A bare mention (grep, docs) is not a call.
PAID_FLAG_ASSIGNMENT = re.compile(
    r"FINDORA_ALLOW_PAID_CALLS['\"]?\]?\s*(?:[:=]|,)\s*(['\"]?)([^'\"\s;&|)]*)\1"
)
EVALS_RUN = re.compile(r"\bevals\.run\b|\bevals/run\.py\b")
# Real HTTP requests to the LLM-backed legacy endpoint.
EXTRACTIONS_REQUEST = re.compile(
    r"\b(?:curl|wget|http|https|xh|httpie)\b[^\n]*?/api/v1/extractions"
    r"|\b(?:requests|httpx)\.post\([^\n]*?/api/v1/extractions"
    r"|\burlopen\([^\n]*?/api/v1/extractions"
)

# A pytest marker expression: `-m live`, `-m 'a and live'`, `-m="live"`,
# `--markexpr live`, including inside `PYTEST_ADDOPTS="-m live"`.
MARKER_EXPRESSION = re.compile(
    r"(?:^|[\s\"'=])(?:-m|--markexpr)\s*=?\s*(\"[^\"]*\"|'[^']*'|\S+)"
)
# `-o addopts=...` / `--override-ini=addopts=...` drops the default deselection.
ADDOPTS_OVERRIDE = re.compile(r"(?:-o|--override-ini)[\s=]*['\"]?addopts\s*=")
# `live` as a marker name that is not directly negated with `not`.
SELECTS_LIVE = re.compile(r"(?<![\w-])(?<!not )live(?![\w-])")


def selects_live_tests(command: str) -> bool:
    """True if a pytest `-m` expression in the command selects `live` tests."""
    if "pytest" not in command.lower():
        return False  # e.g. `git commit -m "... live ..."` is not a test run.
    for match in MARKER_EXPRESSION.finditer(command):
        expression = re.sub(r"\s+", " ", match.group(1).strip("\"'"))
        if SELECTS_LIVE.search(expression):
            return True
    return False


def enables_paid_calls(command: str) -> bool:
    for match in PAID_FLAG_ASSIGNMENT.finditer(command):
        if match.group(2).lower() not in SAFE_FLAG_VALUES:
            return True
    return bool(
        re.search(r"\bexport\s+FINDORA_ALLOW_PAID_CALLS\s*(?:$|[;&|\n])", command)
    )


def find_paid_call_reason(command: str) -> str | None:
    """Return why a command may make paid LLM calls, or None if it looks safe."""
    if enables_paid_calls(command):
        return "enables FINDORA_ALLOW_PAID_CALLS"
    if EVALS_RUN.search(command):
        return "runs the evaluation harness"
    if selects_live_tests(command):
        return "selects pytest 'live' tests"
    if "pytest" in command.lower() and ADDOPTS_OVERRIDE.search(command):
        return (
            "overrides pytest addopts, removing the default `-m 'not live'` deselection"
        )
    if EXTRACTIONS_REQUEST.search(command):
        return "sends a request to the LLM-backed /api/v1/extractions endpoint"
    return None


def main() -> int:
    payload = read_payload()
    if payload is None:
        return 0  # Not our concern; let normal permissions decide.
    command = bash_command(payload)
    if command is None:
        return 0
    reason = find_paid_call_reason(command)
    if reason is None:
        return 0
    if is_subagent(payload):
        emit(
            "deny",
            f"Findora cost policy (ADR-0002, T06A): this command {reason}. "
            "Subagents may never make paid LLM calls. Use the default test "
            "selection (`uv run pytest`) instead.",
        )
    else:
        emit(
            "ask",
            f"Findora cost policy (ADR-0002): this command {reason} and may "
            "make real, paid LLM API calls. Explicit human approval required.",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
