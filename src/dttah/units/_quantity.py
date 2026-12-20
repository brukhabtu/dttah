"""A number with its dimensions attached, checked when it is used.

A quantity is stored in SI base units, so `1km == 1000m` and `90min == 1.5h` with no
conversion step. Multiplying and dividing combine dimensions; adding or comparing quantities
whose dimensions differ raises. A result with no dimensions left is a plain number: `3km /
1500m` is `2.0`, which is also how to read a quantity in a unit of your choice.

Values are ordinary floats, so equality is float equality: `0.7cm == 7mm` is False for the same
reason `0.1 + 0.2 == 0.3` is. Compare within a tolerance, `abs(a - b) < 1mm`.
"""

from dataclasses import dataclass

type Dims = tuple[int, int, int]  # exponents of metre, kilogram, second

_BASE = ("m", "kg", "s")
_NONE: Dims = (0, 0, 0)
_SPELLED = (1, 0, 2)  # kilogram first, as in kg*m/s**2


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
    """A value in SI base units and the exponent of each base dimension."""

    value: float
    dims: Dims

    @property
    def unit(self) -> str:
        """The dimensions spelled in base units, such as `m/s` or `kg*m/s**2`."""
        return _unit(self.dims)

    def __repr__(self) -> str:
        return f"{self.value!r} {self.unit}"

    def __add__(self, other: Quantity) -> Quantity:
        return Quantity(self.value + _alike(self, other, "add").value, self.dims)

    def __sub__(self, other: Quantity) -> Quantity:
        return Quantity(self.value - _alike(self, other, "subtract").value, self.dims)

    def __lt__(self, other: Quantity) -> bool:
        return self.value < _alike(self, other, "compare").value

    def __le__(self, other: Quantity) -> bool:
        return self.value <= _alike(self, other, "compare").value

    def __gt__(self, other: Quantity) -> bool:
        return self.value > _alike(self, other, "compare").value

    def __ge__(self, other: Quantity) -> bool:
        return self.value >= _alike(self, other, "compare").value

    def __mul__(self, other: Quantity | float) -> Quantity | float:
        if isinstance(other, Quantity):
            return _combine(self.value * other.value, self.dims, other.dims, 1)
        if isinstance(other, int | float):
            return Quantity(self.value * other, self.dims)
        return NotImplemented

    __rmul__ = __mul__

    def __truediv__(self, other: Quantity | float) -> Quantity | float:
        if isinstance(other, Quantity):
            return _combine(self.value / other.value, self.dims, other.dims, -1)
        if isinstance(other, int | float):
            return Quantity(self.value / other, self.dims)
        return NotImplemented

    def __rtruediv__(self, other: float) -> Quantity:
        if isinstance(other, int | float):
            return Quantity(other / self.value, (-self.dims[0], -self.dims[1], -self.dims[2]))
        return NotImplemented

    def __pow__(self, power: int) -> Quantity | float:
        if isinstance(power, int):
            d = self.dims
            return _collapse(self.value**power, (d[0] * power, d[1] * power, d[2] * power))
        return NotImplemented

    def __bool__(self) -> bool:
        return bool(self.value)

    def __neg__(self) -> Quantity:
        return Quantity(-self.value, self.dims)

    def __abs__(self) -> Quantity:
        return Quantity(abs(self.value), self.dims)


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


def _collapse(value: float, dims: Dims) -> Quantity | float:
    """Return a quantity, or the bare number when no dimension is left."""
    return value if dims == _NONE else Quantity(value, dims)


def _combine(value: float, left: Dims, right: Dims, sign: int) -> Quantity | float:
    return _collapse(
        value, (left[0] + sign * right[0], left[1] + sign * right[1], left[2] + sign * right[2])
    )


_LENGTH, _MASS, _TIME = (1, 0, 0), (0, 1, 0), (0, 0, 1)

# Every name here becomes a literal suffix. None may be a Python keyword: `1if x else 2` and
# `0in y` are legal Python today, and a suffix spelled like one would change what they mean.
UNITS = frozendict({
    "m": Quantity(1, _LENGTH),
    "km": Quantity(1000, _LENGTH),
    "cm": Quantity(0.01, _LENGTH),
    "mm": Quantity(0.001, _LENGTH),
    "kg": Quantity(1, _MASS),
    "g": Quantity(0.001, _MASS),
    "s": Quantity(1, _TIME),
    "ms": Quantity(0.001, _TIME),
    "min": Quantity(60, _TIME),
    "h": Quantity(3600, _TIME),
})
