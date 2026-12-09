"""Regression tests for `.claude/hooks/format_python.py` (T06A)."""

import json
import subprocess
from pathlib import Path

import pytest

from tests.hooks.conftest import load_hook, run_hook

hook = load_hook("format_python")


def test_formats_only_existing_python_files(tmp_path: Path) -> None:
    source = tmp_path / "module.py"
    source.write_text("x=1\n")
    other = tmp_path / "notes.md"
    other.write_text("x=1\n")

    assert hook.python_file_from({"tool_input": {"file_path": str(source)}}) == source
    assert hook.python_file_from({"tool_input": {"file_path": str(other)}}) is None
    assert (
        hook.python_file_from({"tool_input": {"file_path": str(tmp_path / "gone.py")}})
        is None
    )


@pytest.mark.parametrize(
    "payload",
    [[], None, "x", {}, {"tool_input": "a.py"}, {"tool_input": {"file_path": 3}}],
)
def test_unexpected_payload_shapes_are_ignored(payload: object) -> None:
    assert hook.python_file_from(payload) is None


def test_runs_ruff_format_on_the_edited_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "module.py"
    source.write_text("x=1\n")
    calls: list[list[str]] = []

    def fake_run(
        args: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[bytes]:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(hook.subprocess, "run", fake_run)
    monkeypatch.setattr(
        hook.sys,
        "stdin",
        _Stdin(json.dumps({"tool_input": {"file_path": str(source)}})),
    )

    assert hook.main() == 0
    assert calls == [["uv", "run", "--quiet", "ruff", "format", str(source)]]


def test_missing_uv_never_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "module.py"
    source.write_text("x=1\n")

    def no_uv(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("uv")

    monkeypatch.setattr(hook.subprocess, "run", no_uv)
    monkeypatch.setattr(
        hook.sys,
        "stdin",
        _Stdin(json.dumps({"tool_input": {"file_path": str(source)}})),
    )

    assert hook.main() == 0


def test_malformed_payloads_are_ignored(malformed_payload: str) -> None:
    code, output, stderr = run_hook("format_python", malformed_payload)

    assert (code, output) == (0, None)
    assert "Traceback" not in stderr


class _Stdin:
    def __init__(self, text: str) -> None:
        self._text = text

    def read(self, *args: object) -> str:
        return self._text
