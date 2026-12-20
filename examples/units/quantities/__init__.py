"""Quantities with their dimensions attached, written as `100m` and `9.58s`.

Two separate parts. The library is `quantities._quantity`: the quantity type, the unit table
and exact literals. It needs no syntax, and is what this package exports. The syntax is
`quantities._codec`, a plugin for dttah's suga suga framework named `units`.

`CODEC` is everything the framework is told. This project's pyproject.toml names this package
in the entry-point group `dttah.plugins`, which is how the framework finds it.
"""

from dttah.suga_suga import Codec

from quantities._quantity import UNITS, DimensionError, Quantity, literal

__all__ = ["CODEC", "UNITS", "DimensionError", "Quantity", "literal"]

CODEC = Codec(
    "units",
    transform="quantities._codec",
    # Longest name first, so `ms` is not read as `m` followed by `s`.
    sniff=b"[0-9.](?:" + "|".join(sorted(UNITS, key=len, reverse=True)).encode() + rb")\b",
    claims=UNITS,  # each suffix; a second plugin claiming one cannot share a file with this one
)
