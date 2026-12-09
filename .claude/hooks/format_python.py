#!/usr/bin/env python3
"""Claude Code PostToolUse hook: run `ruff format` on edited Python files.

Formatting only. Lint autofixes (`ruff check --fix`) are deliberately not
applied, so lint findings stay visible to the developer (see ADR-0003).
Standard library only. Failures never block the agent: malformed payloads,
missing files and a missing `uv` are all ignored (exit 0).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def python_file_from(payload: object) -> Path | None:
    """The edited `.py` file named in the payload, if it exists."""
    if not isinstance(payload, dict):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    file_path = tool_input.get("file_path")
    if not isinstance(file_path, str) or not file_path.endswith(".py"):
        return None
    path = Path(file_path)
    return path if path.is_file() else None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:  # includes JSONDecodeError and UnicodeDecodeError
        return 0

    path = python_file_from(payload)
    if path is None:
        return 0

    try:
        subprocess.run(
            ["uv", "run", "--quiet", "ruff", "format", str(path)],
            check=False,
            capture_output=True,
            timeout=60,
        )
    # Separate clauses, not `except A, B:` (3.14-only syntax): hooks run under
    # the host's python3, which may be older (T06A).
    except OSError:
        pass  # uv not available: formatting is best effort; CI still checks it.
    except subprocess.TimeoutExpired:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
