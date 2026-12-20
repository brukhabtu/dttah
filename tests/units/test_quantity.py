"""Unit tests for the library: quantities used from plain Python, with no codec involved."""

import math

import pytest

from dttah.units import UNITS, DimensionError, Quantity, literal

M, S, KG, MM, UM = UNITS["m"], UNITS["s"], UNITS["kg"], UNITS["mm"], UNITS["um"]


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


@pytest.mark.parametrize(
    ("quantity", "want"),
    [
        (literal("0.7", "cm"), "0.007 m"),
        (100 * M, "100 m"),
        (2 * UNITS["km"], "2000 m"),
        (3 * M * M, "3 m**2"),
        (1 * UM, "0.000001 m"),
        (2.5 * M / S, "2.5 m/s"),
    ],
)
def test_repr_is_the_size_in_base_units_then_the_unit(quantity: Quantity, want: str) -> None:
    assert repr(quantity) == want


@pytest.mark.parametrize(
    ("quantity", "want"),
    [(100 * M, 100), (literal("0.5", "m"), 0.5), (2 * M * M, 2), (10 * M / (4 * S), 2.5)],
)
def test_value_is_the_size_in_base_units(quantity: Quantity, want: float) -> None:
    assert quantity.value == want


@pytest.mark.parametrize(
    ("number", "unit", "same_as"),
    [
        ("0.7", "cm", 7 * MM),
        ("1.1", "cm", 11 * MM),
        ("1.4", "cm", 14 * MM),
        ("1_000", "mm", M),
        ("1.5e3", "m", literal("1.5", "km")),
        (".5", "h", 30 * UNITS["min"]),
        ("0.001", "um", Quantity(1, (1, 0, 0))),
    ],
)
def test_a_literal_is_exact(number: str, unit: str, same_as: Quantity) -> None:
    made = literal(number, unit)
    assert (made, type(made.count), hash(made)) == (same_as, int, hash(same_as))


def test_a_literal_finer_than_the_grid_raises() -> None:
    with pytest.raises(ValueError, match=r"0\.0001um is finer than the grid"):
        literal("0.0001", "um")


def test_sums_and_products_of_exact_quantities_stay_exact() -> None:
    total = literal("0.1", "mm") + literal("0.2", "mm")
    assert (total, type(total.count)) == (literal("0.3", "mm"), int)
    area = 3 * M * (2 * M)
    assert isinstance(area, Quantity) and type(area.count) is int


def test_dividing_gives_a_float_count() -> None:
    assert type((10 * M / 4).count) is float
    assert literal("2.5", "m") == 10 * M / 4


def test_trig_works_and_nearest_puts_the_result_back_on_the_grid() -> None:
    reach = 10 * MM * math.sin(math.radians(30))
    assert type(reach.count) is float
    snapped = reach.nearest(UM)
    assert (snapped, type(snapped.count)) == (5 * MM, int)


def test_nearest_sends_halves_to_the_even_multiple() -> None:
    assert literal("2.5", "mm").nearest(MM) == 2 * MM
    assert literal("3.5", "mm").nearest(MM) == 4 * MM


def test_round_snaps_to_the_grid() -> None:
    snapped = round(M / 3)
    assert (snapped.count, type(snapped.count)) == (333_333_333, int)


def test_nearest_step_of_another_dimension_raises() -> None:
    with pytest.raises(DimensionError, match="cannot round m and s"):
        M.nearest(S)


def test_dimensionless_result_is_a_plain_number() -> None:
    assert (6 * M) / (3 * M) == 2.0


def test_adding_different_dimensions_raises() -> None:
    with pytest.raises(DimensionError, match="cannot add m and s"):
        M + S


def test_quantity_is_hashable_and_equal_by_value() -> None:
    assert {UNITS["km"], 1000 * M, 1000.0 * M} == {UNITS["km"]}


def test_zero_quantity_is_falsy() -> None:
    assert not 0 * M
    assert 2 * M


def test_power_zero_is_a_plain_number() -> None:
    assert M**0 == 1
    assert type(M**0) is int
