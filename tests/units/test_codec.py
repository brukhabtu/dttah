"""Unit tests for the syntax: what the transform rewrites, and what it leaves alone."""

import keyword
import re

import pytest

from dttah.suga_suga import CODECS
from dttah.units._codec import transform
from dttah.units._quantity import UNITS


@pytest.mark.parametrize(
    ("src", "want"),
    [
        ("x = 100m\n", "x = __units__.__literal__('100', 'm')\n"),
        ("x = 9.58s\n", "x = __units__.__literal__('9.58', 's')\n"),
        (
            "x = 1_000ms + .5s\n",
            "x = __units__.__literal__('1_000', 'ms') + __units__.__literal__('.5', 's')\n",
        ),
        ("x = 1.5e3m**2\n", "x = __units__.__literal__('1.5e3', 'm')**2\n"),
        ("x = 10m/2s\n", "x = __units__.__literal__('10', 'm')/__units__.__literal__('2', 's')\n"),
        ('s = "100m"  # 100m\n', 's = "100m"  # 100m\n'),
        ("x = 0.7cm\n", "x = __units__.__literal__('0.7', 'cm')\n"),
        ('f"{5km} 5km {x:10d}"\n', """f"{__units__.__literal__('5', 'km')} 5km {x:10d}"\n"""),
        ("x = 100 m\n", "x = 100 m\n"),
        ("x = 5parsecs\n", "x = 5parsecs\n"),
        ("x = 0x1cm\n", "x = 0x1cm\n"),
        ("x = 0b1m\n", "x = 0b1m\n"),
        ("x = 1if y else 2\n", "x = 1if y else 2\n"),
        ("x = sha1sum(y)\n", "x = sha1sum(y)\n"),
        ("x = '1m\n", "x = '1m\n"),
    ],
)
def test_transform(src: str, want: str) -> None:
    assert transform(src) == want


def test_transform_keeps_line_count() -> None:
    src = "# coding: units\n\n\ndef f():\n    return (1km,\n            2s)\n"
    assert transform(src).count("\n") == src.count("\n")


@pytest.mark.parametrize("name", UNITS)
def test_no_unit_is_a_keyword(name: str) -> None:
    assert not keyword.iskeyword(name) and not keyword.issoftkeyword(name)


@pytest.mark.parametrize("name", UNITS)
def test_sniff_matches_every_unit(name: str) -> None:
    assert re.search(CODECS["units"].sniff, f"x = 1{name}\n".encode())
    assert re.search(CODECS["units"].sniff, f"x = 1.{name}\n".encode())
