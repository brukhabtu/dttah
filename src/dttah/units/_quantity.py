"""Quantities: a count on a fixed grid with its dimensions attached, checked when used.

This is the library. It knows nothing about source code: `dttah.units._codec` is the syntax,
and all it asks of this module is the unit names and `literal`.

A quantity is a count of grid units: nanometres, micrograms and nanoseconds, a thousand times
finer than a mill or lathe positions. What is written down is an exact `int` count, so `0.7cm
== 7mm`, equal quantities hash alike, and adding, subtracting, comparing and multiplying stay
exact. Dividing, or multiplying by a float (a sine, say), gives a quantity with a `float`
count, as `7 / 2` gives a float; `q.nearest(1um)` or `round(q)` puts it back on the grid,
exact again.

Multiplying and dividing combine dimensions; adding or comparing quantities whose dimensions
differ raises. A result with no dimensions left is a plain number: `3km / 1500m` is `2.0`,
which is also how to read a quantity in a unit of your choice.
"""

from dataclasses import dataclass
from typing import overload
lazy from decimal import Decimal
lazy from fractions import Fraction
lazy from functools import cache

type Dims = tuple[int, int, int]  # exponents of metre, kilogram, second

_BASE = ("m", "kg", "s")
_NONE: Dims = (0, 0, 0)
_SPELLED = (1, 0, 2)  # kilogram first, as in kg*m/s**2
_GRID = 9  # each base unit is 10**9 grid units: nm in a m, ug in a kg, ns in a s


class DimensionError(TypeError):
    """Two quantities were combined in a way their dimensions do not allow."""


def _unit(dims: Dims) -> str:
    def side(sign: int) -> str:
        return "*".join(
            name if sign * exp == 1 else f"{name}**{sign * exp}"
            for name, exp in ((_BASE[i], dims[i]) for i in _SPELLED)
            if sign * exp > 0
        )

    over, under = side(1), side(-1)
    return f"{over or '1'}/{under}" if under else over


@dataclass(frozen=True, slots=True)
class Quantity:
    """A count of grid units and the exponent of each base dimension.

    The count is an `int` while the quantity is exact and a `float` once it is not.
    """

    count: int | float
    dims: Dims

    @property
    def unit(self) -> str:
        """The dimensions spelled in base units, such as `m/s` or `kg*m/s**2`."""
        return _unit(self.dims)

    @property
    def value(self) -> int | float:
        """The size in base units (m, kg, s): an `int` when that is exact, else a `float`."""
        shift = _GRID * sum(self.dims)
        scale: int = 10 ** abs(shift)
        if isinstance(self.count, float):
            return self.count / scale if shift > 0 else self.count * scale
        if shift <= 0:
            return self.count * scale
        whole, rest = divmod(self.count, scale)
        return self.count / scale if rest else whole

    def __repr__(self) -> str:
        if isinstance(self.count, float):
            return f"{self.value!r} {self.unit}"
        # Exact, so print it exactly: 7_000_000 nm is "0.007 m", never 0.006999...
        exact = Decimal(self.count).scaleb(-_GRID * sum(self.dims))
        return f"{exact.normalize():f} {self.unit}"

    def __add__(self, other: Quantity) -> Quantity:
        return Quantity(self.count + _alike(self, other, "add").count, self.dims)

    def __sub__(self, other: Quantity) -> Quantity:
        return Quantity(self.count - _alike(self, other, "subtract").count, self.dims)

    def __lt__(self, other: Quantity) -> bool:
        return self.count < _alike(self, other, "compare").count

    def __le__(self, other: Quantity) -> bool:
        return self.count <= _alike(self, other, "compare").count

    def __gt__(self, other: Quantity) -> bool:
        return self.count > _alike(self, other, "compare").count

    def __ge__(self, other: Quantity) -> bool:
        return self.count >= _alike(self, other, "compare").count

    @overload
    def __mul__(self, other: Quantity) -> Quantity | float: ...
    @overload
    def __mul__(self, other: float) -> Quantity: ...
    def __mul__(self, other: Quantity | float) -> Quantity | float:
        if isinstance(other, Quantity):
            return _combine(self.count * other.count, self.dims, other.dims, 1)
        if isinstance(other, int | float):
            return Quantity(self.count * other, self.dims)
        return NotImplemented

    def __rmul__(self, other: float) -> Quantity:
        return self * other

    @overload
    def __truediv__(self, other: Quantity) -> Quantity | float: ...
    @overload
    def __truediv__(self, other: float) -> Quantity: ...
    def __truediv__(self, other: Quantity | float) -> Quantity | float:
        if isinstance(other, Quantity):
            return _combine(self.count / other.count, self.dims, other.dims, -1)
        if isinstance(other, int | float):
            return Quantity(self.count / other, self.dims)
        return NotImplemented

    def __rtruediv__(self, other: float) -> Quantity:
        if isinstance(other, int | float):
            return Quantity(other / self.count, (-self.dims[0], -self.dims[1], -self.dims[2]))
        return NotImplemented

    def __pow__(self, power: int) -> Quantity | float:
        if isinstance(power, int):
            d = self.dims
            return _collapse(self.count**power, (d[0] * power, d[1] * power, d[2] * power))
        return NotImplemented

    def __round__(self) -> Quantity:
        """Return the nearest quantity on the grid, exact again: `round(q)`."""
        return Quantity(round(self.count), self.dims)

    def nearest(self, step: Quantity) -> Quantity:
        """Return the nearest multiple of `step`, exact when `step` is: `q.nearest(1um)`.

        Halves go to the even multiple, as `round` does for numbers. This is a method and not
        `round(q, step)` because type checkers only accept an integer there.
        """
        by = _alike(self, step, "round").count
        if isinstance(self.count, int) and isinstance(by, int):
            return Quantity(round(Fraction(self.count, by)) * by, self.dims)
        return Quantity(round(self.count / by) * by, self.dims)

    def __bool__(self) -> bool:
        return bool(self.count)

    def __neg__(self) -> Quantity:
        return Quantity(-self.count, self.dims)

    def __abs__(self) -> Quantity:
        return Quantity(abs(self.count), self.dims)


def _alike(left: Quantity, right: object, verb: str) -> Quantity:
    """Return `right` if it can be added to or compared with `left`.

    Raises:
        DimensionError: `right` is not a quantity, or its dimensions differ from `left`'s.
    """
    if not isinstance(right, Quantity):
        raise DimensionError(
            f"cannot {verb} {left.unit} and a plain number ({right!r}): give the number a unit, "
            f"or divide the quantity by one to get a plain number first"
        )
    if left.dims != right.dims:
        raise DimensionError(
            f"cannot {verb} {left.unit} and {right.unit}: only quantities with the same "
            f"dimensions add, subtract or compare"
        )
    return right


def _collapse(count: float, dims: Dims) -> Quantity | float:
    """Return a quantity, or the bare number when no dimension is left."""
    return count if dims == _NONE else Quantity(count, dims)


def _combine(count: float, left: Dims, right: Dims, sign: int) -> Quantity | float:
    return _collapse(
        count, (left[0] + sign * right[0], left[1] + sign * right[1], left[2] + sign * right[2])
    )


_LENGTH, _MASS, _TIME = (1, 0, 0), (0, 1, 0), (0, 0, 1)

# Every name here becomes a literal suffix. None may be a Python keyword: `1if x else 2` and
# `0in y` are legal Python today, and a suffix spelled like one would change what they mean.
UNITS = frozendict({
    "m": Quantity(10**9, _LENGTH),
    "km": Quantity(10**12, _LENGTH),
    "cm": Quantity(10**7, _LENGTH),
    "mm": Quantity(10**6, _LENGTH),
    "um": Quantity(10**3, _LENGTH),
    "kg": Quantity(10**9, _MASS),
    "g": Quantity(10**6, _MASS),
    "s": Quantity(10**9, _TIME),
    "ms": Quantity(10**6, _TIME),
    "min": Quantity(60 * 10**9, _TIME),
    "h": Quantity(3600 * 10**9, _TIME),
})


@cache
def literal(number: str, unit: str) -> Quantity:
    """Return the quantity written as the decimal `number` in `unit`, exactly.

    The number is text so that `0.7` means seven tenths and not the nearest float to it.
    Quantities are immutable and a program writes only so many literals, so each is made once.

    Raises:
        ValueError: the number is finer than the grid. Rounding it silently would make the
            quantity differ from what was written, which is the thing the grid exists to stop.
    """
    one = UNITS[unit]
    count = Fraction(number.replace("_", "")) * Fraction(one.count)
    if count.denominator != 1:
        raise ValueError(
            f"{number}{unit} is finer than the grid quantities are kept on (1 nm, 1 ug, 1 ns), "
            f"so it cannot be stored exactly; write a coarser value"
        )
    return Quantity(count.numerator, one.dims)
