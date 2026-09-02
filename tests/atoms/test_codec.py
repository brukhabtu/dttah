"""Unit tests for the transform itself: plain Python, no codec needed to read this file."""

import copy
import pickle

import pytest

from dttah.atoms._codec import transform


@pytest.mark.parametrize(
    ("src", "want"),
    [
        ("x = $ok\n", "x = atoms.ok\n"),
        ("s = '$ok'\n", "s = '$ok'\n"),
        ("# $ok\n", "# $ok\n"),
        ('f"{$ok} $5"\n', 'f"{atoms.ok} $5"\n'),
        ("$if\n", 'getattr(atoms, "if")\n'),
        ("$1\n", "$1\n"),
        ("x = 1\n", "x = 1\n"),
    ],
)
def test_transform(src: str, want: str) -> None:
    assert transform(src) == want


def test_transform_keeps_line_count() -> None:
    src = "# coding: atoms\n\n\ndef f():\n    return $x\n"
    assert transform(src).count("\n") == src.count("\n")


def test_identity_survives_copy_and_pickle() -> None:
    from dttah.atoms import _namespace as atoms

    a = atoms.ok
    assert copy.deepcopy(a) is a
    assert pickle.loads(pickle.dumps(a)) is a
    assert a.__name__ == "ok" and repr(a) == "$ok"
