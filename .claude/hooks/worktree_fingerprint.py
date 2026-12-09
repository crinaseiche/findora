#!/usr/bin/env python3
"""Fingerprint the git work tree, to detect changes made by read-only agents.

A detective control (ADR-0003, T06A): the `execute-task` skill records the
fingerprint before delegating to `code-reviewer` / `qa-verifier` and checks it
afterwards. Any difference means the agent changed the repository.

The fingerprint covers HEAD, every ref (branches, tags, stash), `git status`,
and the contents of every modified or untracked (non-ignored) file.

Usage:
    python3 .claude/hooks/worktree_fingerprint.py              # print it
    python3 .claude/hooks/worktree_fingerprint.py --check HEX  # exit 1 on change
Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path


def _git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, check=False, timeout=60
    )
    return result.stdout


def changed_paths(status: bytes) -> list[str]:
    """Paths from `git status --porcelain=v1 -z` (renames give both paths)."""
    paths: list[str] = []
    entries = status.split(b"\0")
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:].decode("utf-8", "surrogateescape"))
        if entry[:1] in (b"R", b"C"):
            if index < len(entries):
                paths.append(entries[index].decode("utf-8", "surrogateescape"))
            index += 1
    return paths


def fingerprint(repo: Path) -> str:
    digest = hashlib.sha256()
    digest.update(b"HEAD:" + _git(repo, "rev-parse", "HEAD"))
    digest.update(
        b"REFS:" + _git(repo, "for-each-ref", "--format=%(refname) %(objectname)")
    )
    status = _git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    digest.update(b"STATUS:" + status)
    for relative in sorted(set(changed_paths(status))):
        path = repo / relative
        digest.update(b"FILE:" + relative.encode("utf-8", "surrogateescape") + b"\0")
        if path.is_file() and not path.is_symlink():
            digest.update(hashlib.sha256(path.read_bytes()).digest())
        else:
            digest.update(b"<not a regular file>")
    return digest.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--check", metavar="EXPECTED", help="exit 1 if it differs")
    args = parser.parse_args(argv)
    current = fingerprint(args.repo)
    if args.check is None:
        print(current)
        return 0
    if current == args.check:
        print("work tree unchanged")
        return 0
    print(f"WORK TREE CHANGED: expected {args.check}, got {current}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
