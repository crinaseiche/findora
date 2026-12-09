"""The destructive-test guard only accepts clearly-named test databases."""

import pytest

from tests.db.conftest import is_test_database_name


@pytest.mark.parametrize("name", ["findora_test", "test_findora"])
def test_accepts_test_database_names(name: str) -> None:
    assert is_test_database_name(name)


@pytest.mark.parametrize(
    "name", ["findora", "findora_latest", "contest", "testing", ""]
)
def test_rejects_other_database_names(name: str) -> None:
    assert not is_test_database_name(name)
