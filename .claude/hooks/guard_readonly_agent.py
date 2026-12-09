#!/usr/bin/env python3
"""Claude Code PreToolUse hook for read-only agents (code-reviewer, qa-verifier).

Registered in those agents' frontmatter, so it runs only while they are
active. It **denies** Bash commands that would modify the repository:

- file mutation commands (rm, mv, cp, touch, mkdir, tee, ...) unless every
  target is under $TMPDIR or /tmp;
- output redirects to anything but $TMPDIR, /tmp or /dev/null;
- in-place editors (`sed -i`, `perl -i`) and Python file writes;
- mutating git, package-manager and Docker commands.

It is a best-effort, text-based control (see ADR-0003): an interpreter can do
things no command parser can see. The `execute-task` skill therefore also
compares a work-tree fingerprint before and after each delegation.
Standard library only.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _hooklib import (
    bash_command,
    command_words,
    emit,
    is_temp_path,
    read_payload,
    split_segments,
    strip_heredoc_bodies,
)

FILE_MUTATORS_ALL_ARGS = {
    "rm",
    "rmdir",
    "touch",
    "truncate",
    "chmod",
    "chown",
    "chgrp",
    "mkdir",
    "shred",
    "unlink",
    "tee",
    "dd",
}
FILE_MUTATORS_ALL_ARGS |= {"mv"}  # `mv` also deletes its source
FILE_MUTATORS_LAST_ARG = {"cp", "ln", "install", "rsync"}
IN_PLACE_EDITORS = {"sed", "perl", "ruby"}

GIT_READ_ONLY = {
    "status",
    "diff",
    "log",
    "show",
    "ls-files",
    "check-ignore",
    "rev-parse",
    "blame",
    "grep",
    "cat-file",
    "ls-tree",
    "describe",
    "shortlog",
    "for-each-ref",
    "merge-base",
    "rev-list",
    "name-rev",
    "show-ref",
    "count-objects",
    "version",
    "help",
}
GIT_OPTIONS_WITH_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}

UV_MUTATING = {
    "add",
    "remove",
    "pip",
    "tool",
    "init",
    "version",
    "python",
    "publish",
    "build",
}
UV_RUN_OPTIONS_WITH_ARG = {
    "--with",
    "--with-requirements",
    "--python",
    "-p",
    "--directory",
    "--project",
    "--env-file",
    "--extra",
    "--group",
    "--package",
    "--from",
}
DOCKER_COMPOSE_ALLOWED = {
    "config",
    "ps",
    "logs",
    "images",
    "ls",
    "version",
    "run",
    "top",
}
DOCKER_ALLOWED = {"ps", "images", "logs", "version", "info", "compose"}
COMPOSE_OPTIONS_WITH_ARG = {
    "-f",
    "--file",
    "-p",
    "--project-name",
    "--profile",
    "--env-file",
    "--project-directory",
}

PYTHON_FILE_WRITE = re.compile(
    r"\b(?:write_text|write_bytes|os\.remove|os\.unlink|os\.rename|os\.replace|"
    r"os\.makedirs|os\.rmdir|shutil\.(?:rmtree|move|copy\w*))\b"
    r"|\.(?:unlink|rename|rmdir|mkdir|touch)\("
    r"|\bopen\([^)]*,\s*(?:mode\s*=\s*)?['\"](?:w|a|x|r\+|wb|ab|xb)"
)


def redirect_targets(segment: str) -> list[str]:
    """Targets of `>`/`>>` redirects outside quotes (`&1`/`&2` excluded)."""
    targets: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(segment):
        char = segment[i]
        if quote:
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == ">" and (i == 0 or segment[i - 1] not in "-="):
            j = i + 1
            if j < len(segment) and segment[j] in ">|":
                j += 1
            if j < len(segment) and segment[j] == "&":
                i = j + 1
                continue  # `>&2`, `2>&1`: duplicating a descriptor
            while j < len(segment) and segment[j] in " \t":
                j += 1
            start = j
            word_quote: str | None = None
            while j < len(segment) and (word_quote or segment[j] not in " \t<>"):
                if word_quote and segment[j] == word_quote:
                    word_quote = None
                elif not word_quote and segment[j] in "'\"":
                    word_quote = segment[j]
                j += 1
            targets.append(segment[start:j].strip("'\""))
            i = j
            continue
        i += 1
    return targets


def _operands(words: list[str]) -> list[str]:
    return [word for word in words[1:] if not word.startswith("-")]


def _git_subcommand(words: list[str]) -> tuple[str | None, list[str]]:
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option in GIT_OPTIONS_WITH_ARG and rest:
            rest.pop(0)
    return (rest[0], rest[1:]) if rest else (None, [])


def check_words(words: list[str]) -> str | None:
    """Reason to deny one simple command, or None."""
    if not words:
        return None
    head = words[0].rsplit("/", 1)[-1]

    if head in {"bash", "sh", "zsh", "dash"} and "-c" in words:
        index = words.index("-c")
        if index + 1 < len(words):
            return check_command(words[index + 1])
    if head == "eval":
        return check_command(" ".join(words[1:]))
    if head == "uvx" or (head == "uv" and words[1:2] in (["run"], ["tool"])):
        inner = words[1:] if head == "uvx" else words[2:]
        if head == "uv" and words[1] == "tool":
            inner = inner[1:] if inner[:1] == ["run"] else ["uv-tool", *inner]
        while inner and inner[0].startswith("-"):
            option = inner.pop(0)
            if option in UV_RUN_OPTIONS_WITH_ARG and inner:
                inner.pop(0)
        if inner[:1] == ["uv-tool"]:
            return "`uv tool` installs or removes tools"
        return check_words(inner)

    if head in {"patch", "make"}:
        return f"`{head}` can modify files"
    if head == "ruff":
        if "format" in words and not any(w in {"--check", "--diff"} for w in words):
            return "`ruff format` without --check rewrites files"
        if any(
            w in {"--fix", "--unsafe-fixes"} or w.startswith("--fix=") for w in words
        ):
            return "`ruff check --fix` rewrites files"

    if head in FILE_MUTATORS_ALL_ARGS:
        operands = _operands(words)
        if head == "dd":
            operands = [w[3:] for w in words[1:] if w.startswith("of=")]
        if not operands or not all(is_temp_path(op) for op in operands):
            return f"`{head}` outside $TMPDIR//tmp would modify files"
    if head in FILE_MUTATORS_LAST_ARG:
        operands = _operands(words)
        if not operands or not is_temp_path(operands[-1]):
            return (
                f"`{head}` with a destination outside $TMPDIR//tmp would modify files"
            )
    if head in IN_PLACE_EDITORS and any(
        w == "-i"
        or w.startswith(("-i.", "--in-place"))
        or (head != "sed" and w.startswith("-pi"))
        for w in words[1:]
    ):
        return f"`{head}` in-place editing modifies files"
    if head == "find" and any(
        w in {"-delete", "-exec", "-execdir", "-ok"} for w in words
    ):
        return "`find -delete/-exec` can modify files"

    if head == "git":
        subcommand, rest = _git_subcommand(words)
        if any(w == "--output" or w.startswith("--output=") for w in rest):
            return "`git … --output` writes a file"
        if subcommand == "branch" and not any(
            w in {"-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy"}
            or not w.startswith("-")
            for w in rest
        ):
            return None
        if subcommand == "remote":
            # Listing remotes only. `-v` is an option of `git remote` itself, so
            # skip it before looking at the sub-subcommand (T06B QA: `git remote
            # -v add …` must stay denied).
            remote_args = [w for w in rest if w not in {"-v", "--verbose"}]
            if not remote_args or remote_args[0] in {"get-url", "show"}:
                return None
            return f"`git remote {remote_args[0]}` changes the repository configuration"
        if subcommand == "stash" and rest[:1] in (["list"], ["show"]):
            return None
        if subcommand == "config" and any(w in {"--get", "--list", "-l"} for w in rest):
            return None
        if subcommand is not None and subcommand not in GIT_READ_ONLY:
            return f"`git {subcommand}` is not a read-only git command"
    if head == "uv" and len(words) > 1:
        if words[1] in UV_MUTATING:
            return f"`uv {words[1]}` changes dependencies or the environment"
        if words[1] == "lock" and not any(
            w in {"--check", "--locked", "--dry-run"} for w in words
        ):
            return "`uv lock` rewrites uv.lock"
        if words[1] == "sync" and (
            any(w in {"--upgrade", "-U", "--upgrade-package", "-P"} for w in words)
            or not any(w in {"--frozen", "--locked"} for w in words)
        ):
            return "`uv sync` without --frozen/--locked (or with --upgrade) can rewrite uv.lock"
    if head in {"pip", "pip3", "npm", "pnpm", "yarn"} and any(
        w in {"install", "uninstall", "add", "remove"} for w in words[1:]
    ):
        return f"`{head}` installs or removes packages"
    if head.startswith("python") and "-m" in words:
        module_index = words.index("-m") + 1
        if module_index < len(words) and words[module_index] == "pip":
            return "`python -m pip` installs or removes packages"

    if head == "docker-compose" or (head == "docker" and words[1:2] == ["compose"]):
        rest = words[1:] if head == "docker-compose" else words[2:]
        while rest and rest[0].startswith("-"):
            option = rest.pop(0)
            if option in COMPOSE_OPTIONS_WITH_ARG and rest:
                rest.pop(0)
        if rest and rest[0] not in DOCKER_COMPOSE_ALLOWED:
            return f"`docker compose {rest[0]}` changes containers or volumes"
        if rest and rest[0] == "run" and "--rm" not in rest:
            return "`docker compose run` without --rm leaves containers behind"
    elif head == "docker" and len(words) > 1 and words[1] not in DOCKER_ALLOWED:
        return f"`docker {words[1]}` changes containers, images or volumes"
    return None


def check_command(command: str) -> str | None:
    """Reason to deny a Bash command for a read-only agent, or None."""
    if PYTHON_FILE_WRITE.search(command):
        return "the command writes, moves or deletes files from Python"
    for segment in split_segments(strip_heredoc_bodies(command)):
        for target in redirect_targets(segment):
            if not is_temp_path(target):
                return f"output redirect to `{target}` would write outside $TMPDIR//tmp"
        reason = check_words(command_words(segment))
        if reason:
            return reason
    return None


def main() -> int:
    payload = read_payload()
    if payload is None:
        return 0
    command = bash_command(payload)
    if command is None:
        return 0
    reason = check_command(command)
    if reason:
        emit(
            "deny",
            f"Read-only agent policy (ADR-0003, T06A): {reason}. Review and QA agents "
            "must not modify the repository; write scratch files only under $TMPDIR.",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
