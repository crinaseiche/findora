#!/usr/bin/env python3
"""Claude Code PreToolUse hook: require human confirmation for paid LLM calls.

Reads the hook payload (JSON) from stdin. If a Bash command could trigger real,
paid LLM API calls, it prints a PreToolUse decision of "ask" so a human must
confirm. Otherwise it prints nothing and the normal permission rules apply.

See ADR-0002 (cost policy) and ADR-0003 (agentic development).
Standard library only.
"""

from __future__ import annotations

import json
import re
import sys

PAID_CALL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"FINDORA_ALLOW_PAID_CALLS"),
        "sets or references FINDORA_ALLOW_PAID_CALLS",
    ),
    (
        re.compile(r"\bevals\.run\b|\bevals/run\.py\b"),
        "runs the evaluation harness",
    ),
)

# A pytest marker expression: `-m live`, `-m 'a and live'`, `-m="live"`,
# including inside `PYTEST_ADDOPTS="-m live"`.
MARKER_EXPRESSION = re.compile(r"(?:^|[\s\"'=])-m\s*=?\s*(\"[^\"]*\"|'[^']*'|\S+)")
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


def find_paid_call_reason(command: str) -> str | None:
    """Return why a command may make paid LLM calls, or None if it looks safe."""
    for pattern, reason in PAID_CALL_PATTERNS:
        if pattern.search(command):
            return reason
    if selects_live_tests(command):
        return "selects pytest 'live' tests"
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0  # Not our concern; let normal permissions decide.

    if not isinstance(payload, dict) or payload.get("tool_name") != "Bash":
        return 0

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    command = str(tool_input.get("command", ""))
    reason = find_paid_call_reason(command)
    if reason is None:
        return 0

    decision = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": (
                f"Findora cost policy (ADR-0002): this command {reason} and may "
                "make real, paid LLM API calls. Explicit human approval required."
            ),
        }
    }
    print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    sys.exit(main())
