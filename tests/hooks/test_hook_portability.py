"""The hooks run under the host's `python3`, not the project's 3.14 venv.

Hooks that fail to parse would crash on every call. Claude Code treats that as
a non-blocking error, so the guards would silently allow everything. Keep them
parseable with older Python grammar (QA observation, T06A).
"""

import ast
from pathlib import Path

import pytest

from tests.hooks.conftest import HOOKS_DIR

OLDEST_SUPPORTED_HOST_PYTHON = (3, 10)


@pytest.mark.parametrize("path", sorted(HOOKS_DIR.glob("*.py")), ids=lambda p: p.name)
def test_hook_parses_with_older_python_grammar(path: Path) -> None:
    source = path.read_text()

    ast.parse(source, filename=str(path), feature_version=OLDEST_SUPPORTED_HOST_PYTHON)
