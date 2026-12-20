# coding: units
"""Runs under pytest; the file itself uses the codec, so this is an end-to-end test."""

import math

import pytest


def test_literal_carries_its_unit() -> None:
    assert ((100m).value, (100m).unit) == (100, "m")


def test_units_of_one_dimension_are_the_same_scale() -> None:
    assert 1km == 1000m
    assert 90min == 1.5h
    assert 1.5e3m == 1.5km
    assert 1_000g == 1kg


def test_what_is_written_is_exact() -> None:
    assert 0.7cm == 7mm
    assert 0.1mm + 0.2mm == 0.3mm
    assert {0.7cm, 7mm, 7_000um} == {7mm}
    assert repr(0.7cm) == "0.007 m"


def test_trig_then_round_back_to_the_grid() -> None:
    assert (10mm * math.sin(math.radians(30))).nearest(1um) == 5mm


def test_dividing_makes_a_derived_quantity() -> None:
    speed = 100m / 10s
    assert speed.unit == "m/s"
    assert speed * 2s == 20m


def test_a_ratio_is_a_plain_number() -> None:
    assert 3km / 1500m == 2
    assert type(3km / 1500m) is float


def test_precedence_follows_the_literal() -> None:
    assert 3m**2 == 3m * 3m
    assert -5m == 0m - 5m
    assert 2 * 3m == 6m


def test_mismatched_dimensions_raise() -> None:
    with pytest.raises(TypeError, match="cannot add m and s"):
        1m + 1s
    with pytest.raises(TypeError, match="plain number"):
        1m + 1
    with pytest.raises(TypeError, match="cannot compare"):
        1m < 1kg


def test_strings_and_format_specs_are_left_alone() -> None:
    assert "100m" == "100" + "m"
    assert f"{7:3d}|{2km}" == "  7|2000 m"  # a comment with 100m in it
