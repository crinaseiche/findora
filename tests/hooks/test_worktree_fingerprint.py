"""Tests for `.claude/hooks/worktree_fingerprint.py` (detective control, T06A)."""

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.hooks.conftest import load_hook

fingerprint_module = load_hook("worktree_fingerprint")

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None,
    reason="git is not installed (e.g. the slim Docker dev image); runs locally and in CI",
)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "test@example.invalid")
    _git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "tracked.py").write_text("x = 1\n")
    (tmp_path / ".gitignore").write_text("ignored/\n")
    _git(tmp_path, "add", "tracked.py", ".gitignore")
    _git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def fp(repo: Path) -> str:
    return fingerprint_module.fingerprint(repo)


def test_stable_when_nothing_changes(repo: Path) -> None:
    assert fp(repo) == fp(repo)


def test_detects_content_change_of_an_already_modified_file(repo: Path) -> None:
    (repo / "tracked.py").write_text("x = 2\n")
    before = fp(repo)

    (repo / "tracked.py").write_text("x = 3\n")  # same `git status`, new content

    assert fp(repo) != before


@pytest.mark.parametrize(
    "change",
    [
        lambda r: (r / "tracked.py").write_text("x = 2\n"),
        lambda r: (r / "new.py").write_text(""),
        lambda r: (r / "tracked.py").unlink(),
        lambda r: _git(r, "commit", "-q", "--allow-empty", "-m", "x"),
        lambda r: _git(r, "branch", "other"),
    ],
    ids=["modify", "untracked", "delete", "commit", "branch"],
)
def test_detects_changes(repo: Path, change: Callable[[Path], object]) -> None:
    before = fp(repo)

    change(repo)

    assert fp(repo) != before


def test_ignored_files_do_not_count(repo: Path) -> None:
    before = fp(repo)
    (repo / "ignored").mkdir()
    (repo / "ignored" / "cache.bin").write_text("x")

    assert fp(repo) == before


def test_check_mode_exit_codes(repo: Path) -> None:
    expected = fp(repo)

    assert fingerprint_module.main(["--repo", str(repo), "--check", expected]) == 0
    (repo / "tracked.py").write_text("changed\n")
    assert fingerprint_module.main(["--repo", str(repo), "--check", expected]) == 1
