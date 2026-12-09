"""Shared helpers for Findora's Claude Code hooks. Standard library only.

The guards in this directory inspect Bash commands *as text*. That is a
best-effort preventive control: it cannot understand everything a shell or an
interpreter can do (see ADR-0003, "Limits of command-based guardrails").
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from typing import Any, Literal, TextIO

Decision = Literal["ask", "deny"]

TEMP_PREFIXES = ("$TMPDIR", "${TMPDIR}", "/tmp/", "/dev/null")


def read_payload(stream: TextIO = sys.stdin) -> dict[str, Any] | None:
    """Parse the hook payload; None for anything that is not a JSON object."""
    try:
        payload = json.load(stream)
    except ValueError:  # includes JSONDecodeError and UnicodeDecodeError
        return None
    return payload if isinstance(payload, dict) else None


def bash_command(payload: dict[str, Any]) -> str | None:
    """The Bash command of a PreToolUse payload, or None for other tools."""
    if payload.get("tool_name") != "Bash":
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    return command if isinstance(command, str) else None


def is_subagent(payload: dict[str, Any]) -> bool:
    """True when the tool call comes from a subagent (agent_id / agent_type)."""
    return bool(payload.get("agent_id") or payload.get("agent_type"))


def emit(decision: Decision, reason: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": decision,
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


_HEREDOC = re.compile(
    r"(<<-?[ \t]*(['\"]?)([A-Za-z_]\w*)\2)([^\n]*)\n.*?^[ \t]*\3[ \t]*$",
    re.DOTALL | re.MULTILINE,
)


def strip_heredoc_bodies(command: str) -> str:
    """Replace heredoc bodies with a marker, keeping the header line."""
    return _HEREDOC.sub(lambda m: f"<<HEREDOC{m.group(4)}", command)


def split_segments(command: str) -> list[str]:
    """Split on shell separators (; & | newline, `$(`, backticks, parentheses)
    outside quotes. Quotes are preserved inside each segment."""
    segments: list[str] = []
    current: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(command):
        char = command[i]
        if quote:
            current.append(char)
            if char == "\\" and quote == '"' and i + 1 < len(command):
                current.append(command[i + 1])
                i += 1
            elif char == quote:
                quote = None
        elif char in "'\"":
            quote = char
            current.append(char)
        elif char == "\\" and i + 1 < len(command):
            current.append(command[i : i + 2])
            i += 1
        elif char in ";&|\n`()" or command.startswith("$(", i):
            if char == "&" and current and current[-1].endswith(">"):
                current.append(char)  # `>&2` is a redirect, not a separator
            else:
                segments.append("".join(current))
                current = []
                if command.startswith("$(", i):
                    i += 1
        else:
            current.append(char)
        i += 1
    segments.append("".join(current))
    return [segment.strip() for segment in segments if segment.strip()]


def tokens_of(segment: str) -> list[str]:
    try:
        return shlex.split(segment, comments=False, posix=True)
    except ValueError:
        return segment.split()


_ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=")
_WRAPPERS_WITH_ARG = {
    "env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "nice": {"-n", "--adjustment"},
    "xargs": {"-I", "-n", "-d", "-P", "-L", "-s", "-E", "-a", "--max-args"},
    "stdbuf": {"-i", "-o", "-e"},
}
_SIMPLE_WRAPPERS = {"sudo", "command", "builtin", "time", "nohup", "exec", "noglob"}


def command_words(segment: str) -> list[str]:
    """Tokens of a segment with leading variable assignments and wrapper
    commands (env, sudo, timeout, xargs, ...) removed."""
    tokens = tokens_of(segment)
    changed = True
    while tokens and changed:
        changed = False
        while tokens and _ASSIGNMENT.match(tokens[0]):
            tokens = tokens[1:]
            changed = True
        if not tokens:
            break
        head = tokens[0].rsplit("/", 1)[-1]
        if head in _SIMPLE_WRAPPERS:
            tokens = tokens[1:]
            changed = True
        elif head in _WRAPPERS_WITH_ARG:
            options_with_arg = _WRAPPERS_WITH_ARG[head]
            rest = tokens[1:]
            while rest and (rest[0].startswith("-") or _ASSIGNMENT.match(rest[0])):
                option = rest.pop(0)
                if option in options_with_arg and rest:
                    rest.pop(0)
            if head == "timeout" and rest:
                rest = rest[1:]  # the duration
            tokens = rest
            changed = True
    return tokens


def is_temp_path(path: str) -> bool:
    """True for /dev/null and paths under $TMPDIR or /tmp (no `..` escapes)."""
    if ".." in path.replace("\\", "/").split("/"):
        return False
    return path == "/dev/null" or path.startswith(TEMP_PREFIXES) or path == "/tmp"
