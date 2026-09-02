"""Unit tests for the ratchet's pure core."""

from ratchet import compare, lowered


def test_pass_when_at_or_below_baseline() -> None:
    assert compare({"a.py": {"ruff": 3}}, {"a.py": {"ruff": 3}}) == ()
    assert compare({"a.py": {"ruff": 2}}, {"a.py": {"ruff": 3}}) == ()


def test_unlisted_files_are_held_at_zero() -> None:
    assert compare({"new.py": {"mypy": 1}}, {}) == ("new.py: mypy 1 > baseline 0",)


def test_lowered_never_raises_a_baseline() -> None:
    base = {"a.py": {"ruff": 5, "mypy": 2}}
    assert lowered({"a.py": {"ruff": 9, "mypy": 1}}, base) == {"a.py": {"ruff": 5, "mypy": 1}}


def test_lowered_drops_files_that_reach_zero() -> None:
    assert lowered({}, {"a.py": {"ruff": 1}}) == {}
