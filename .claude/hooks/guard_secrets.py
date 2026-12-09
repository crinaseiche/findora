#!/usr/bin/env python3
"""Claude Code PreToolUse hook: guard against exposing secrets through Bash.

- `docker compose config` prints resolved values, including the contents of
  the app's env file. It is **denied** unless both
  `FINDORA_ENV_FILE=.env.example` and `--env-file .env.example` are given
  (the CLAUDE.md rule, now enforced).
- Commands referencing a real `.env*` file (anything but `.env.example`) are
  **denied**: agents never read `.env` (CLAUDE.md).
- Commands that print a container's environment (`docker inspect`,
  `env`/`printenv` through `docker exec|run`, `/proc/*/environ`) get **ask**
  in the main session and **deny** in subagents.

Standard library only. Limits are documented in ADR-0003.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _hooklib import (
    Decision,
    bash_command,
    command_words,
    emit,
    is_subagent,
    read_payload,
    split_segments,
)

SAFE_ENV_FILE = ".env.example"

# `.env`, `./.env`, `path/.env`, `.env.local`, `.env*` but not `.env.example`
# or `.envrc`.
REAL_ENV_FILE = re.compile(
    r"(?<![\w-])\.env(?:\.(?!example(?![\w.-]))[\w-]+)*(?![\w.-])"
)
FINDORA_ENV_FILE_ASSIGNMENT = re.compile(r"FINDORA_ENV_FILE=(['\"]?)([^'\"\s;&|]*)\1")
FINDORA_ENV_FILE_EXPORT = re.compile(
    r"\bexport\s+FINDORA_ENV_FILE=(['\"]?)([^'\"\s;&|]*)\1"
)
ENV_FILE_OPTION = re.compile(r"--env-file(?:=|\s+)(['\"]?)([^'\"\s;&|]*)\1")
PROC_ENVIRON = re.compile(r"/proc/[^\s/]+/environ")

COMPOSE_OPTIONS_WITH_ARG = {
    "-f",
    "--file",
    "-p",
    "--project-name",
    "--profile",
    "--env-file",
    "--project-directory",
    "--ansi",
    "--progress",
    "--parallel",
}
ENV_DUMP_COMMANDS = {"env", "printenv", "set", "export"}
INSPECT_FORMS = (["container", "inspect"], ["compose", "inspect"])

ENV_FILE_REASON = (
    "Findora secrets policy (CLAUDE.md, T06A): commands may not reference a "
    "real .env file. Use .env.example for verification runs."
)
COMPOSE_CONFIG_REASON = (
    "Findora secrets policy (CLAUDE.md, T06A): `docker compose config` "
    "prints resolved secrets. Only run it as `FINDORA_ENV_FILE=.env.example "
    "docker compose --env-file .env.example config --quiet`."
)
ENVIRONMENT_DUMP_REASON = (
    "Findora secrets policy (T06A): this command may print a container's "
    "environment, which can include API keys from the env file."
)


def compose_subcommand(words: list[str]) -> tuple[str | None, list[str]]:
    """For `docker compose ...` / `docker-compose ...`: (subcommand, rest)."""
    if not words:
        return None, []
    head = words[0].rsplit("/", 1)[-1]
    if head == "docker-compose":
        rest = words[1:]
    elif head == "docker" and len(words) > 1 and words[1] == "compose":
        rest = words[2:]
    else:
        return None, []
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option in COMPOSE_OPTIONS_WITH_ARG and rest:
            rest.pop(0)
    return (rest[0], rest[1:]) if rest else (None, [])


def is_safe_compose_config(command: str, segment: str) -> bool:
    """Safe only with `--env-file .env.example` in the compose segment and
    `FINDORA_ENV_FILE=.env.example` set for it: as the segment's own leading
    assignment or through `export` (an `echo FINDORA_ENV_FILE=...` does not
    count). Every FINDORA_ENV_FILE value in the command must be the example."""
    env_files = [m.group(2) for m in ENV_FILE_OPTION.finditer(segment)]
    applies = [m.group(2) for m in FINDORA_ENV_FILE_ASSIGNMENT.finditer(segment)]
    applies += [m.group(2) for m in FINDORA_ENV_FILE_EXPORT.finditer(command)]
    every_value = [m.group(2) for m in FINDORA_ENV_FILE_ASSIGNMENT.finditer(command)]
    return (
        bool(env_files)
        and all(value == SAFE_ENV_FILE for value in env_files)
        and bool(applies)
        and all(value == SAFE_ENV_FILE for value in every_value)
    )


def dumps_container_environment(words: list[str]) -> bool:
    if not words:
        return False
    head = words[0].rsplit("/", 1)[-1]
    if head == "docker" and (words[1:2] == ["inspect"] or words[1:3] in INSPECT_FORMS):
        return True
    subcommand, rest = compose_subcommand(words)
    if subcommand is None and head == "docker" and len(words) > 1:
        subcommand, rest = words[1], words[2:]
    if subcommand in {"exec", "run"}:
        return any(word.rsplit("/", 1)[-1] in ENV_DUMP_COMMANDS for word in rest)
    return False


def check(command: str, subagent: bool) -> tuple[Decision, str] | None:
    """Return (decision, reason) or None when the command looks safe."""
    if REAL_ENV_FILE.search(command):
        return "deny", ENV_FILE_REASON
    if PROC_ENVIRON.search(command):
        return _environment_dump(subagent)
    for segment in split_segments(command):
        words = command_words(segment)
        subcommand, _ = compose_subcommand(words)
        if subcommand == "config" and not is_safe_compose_config(command, segment):
            return "deny", COMPOSE_CONFIG_REASON
        if dumps_container_environment(words):
            return _environment_dump(subagent)
    return None


def _environment_dump(subagent: bool) -> tuple[Decision, str]:
    return ("deny" if subagent else "ask"), ENVIRONMENT_DUMP_REASON


def main() -> int:
    payload = read_payload()
    if payload is None:
        return 0
    command = bash_command(payload)
    if command is None:
        return 0
    result = check(command, is_subagent(payload))
    if result is not None:
        decision, reason = result
        emit(decision, reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
