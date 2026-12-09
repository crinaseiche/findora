#!/usr/bin/env python3
"""Claude Code PostToolUse hook: run `ruff format` on edited Python files.

Formatting only. Lint autofixes (`ruff check --fix`) are deliberately not
applied, so lint findings stay visible to the developer (see ADR-0003).
Standard library only. Failures never block the agent.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0

    file_path = payload.get("tool_input", {}).get("file_path")
    if not file_path or not str(file_path).endswith(".py"):
        return 0

    path = Path(file_path)
    if not path.is_file():
        return 0

    try:
        subprocess.run(
            ["uv", "run", "--quiet", "ruff", "format", str(path)],
            check=False,
            capture_output=True,
            timeout=60,
        )
    except OSError:
        pass  # uv not available: formatting is best effort; CI still checks it.
    except subprocess.TimeoutExpired:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
