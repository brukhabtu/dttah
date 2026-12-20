"""Unit tests for the transform and the quantity type: plain Python, no codec needed."""

import keyword
import re

import pytest

from dttah._codecs import CODECS
from dttah.units._codec import transform
from dttah.units._quantity import UNITS, DimensionError, Quantity


@pytest.mark.parametrize(
    ("src", "want"),
    [
        ("x = 100m\n", "x = (100*__units__.m)\n"),
        ("x = 9.58s\n", "x = (9.58*__units__.s)\n"),
        ("x = 1_000ms + .5s\n", "x = (1_000*__units__.ms) + (.5*__units__.s)\n"),
        ("x = 1.5e3m**2\n", "x = (1.5e3*__units__.m)**2\n"),
        ("x = 10m/2s\n", "x = (10*__units__.m)/(2*__units__.s)\n"),
        ('s = "100m"  # 100m\n', 's = "100m"  # 100m\n'),
        ('f"{5km} 5km {x:10d}"\n', 'f"{(5*__units__.km)} 5km {x:10d}"\n'),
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
    assert re.search(CODECS["units"][2], f"x = 1{name}\n".encode())
    assert re.search(CODECS["units"][2], f"x = 1.{name}\n".encode())


M, S, KG = UNITS["m"], UNITS["s"], UNITS["kg"]


@pytest.mark.parametrize(
    ("quantity", "want"),
    [
        (M, "m"),
        (M / S, "m/s"),
        (KG * M / S**2, "kg*m/s**2"),
        (1 / S, "1/s"),
        (M**2, "m**2"),
    ],
)
def test_unit_spelling(quantity: Quantity, want: str) -> None:
    assert quantity.unit == want


def test_repr_is_value_then_unit() -> None:
    assert repr(2.5 * M / S) == "2.5 m/s"


def test_dimensionless_result_is_a_plain_number() -> None:
    assert (6 * M) / (3 * M) == 2.0


def test_adding_different_dimensions_raises() -> None:
    with pytest.raises(DimensionError, match="cannot add m and s"):
        M + S


def test_quantity_is_hashable_and_equal_by_value() -> None:
    assert {UNITS["km"], 1000 * M} == {UNITS["km"]}


def test_zero_quantity_is_falsy() -> None:
    assert not 0 * M
    assert 2 * M


def test_power_zero_is_a_plain_number() -> None:
    assert M**0 == 1
    assert type(M**0) is int


def test_equality_is_float_equality() -> None:
    length = (1, 0, 0)
    seven_tenths_cm, seven_mm = Quantity(0.7 * 0.01, length), Quantity(7 * 0.001, length)
    assert seven_tenths_cm != seven_mm  # documented: compare within a tolerance
    assert abs(seven_tenths_cm - seven_mm) < Quantity(1e-9, length)
