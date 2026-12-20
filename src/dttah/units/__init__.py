"""`# coding: units` — `100m` and `9.58s` as quantities with their dimensions attached.

Two separate parts. The library is `dttah.units._quantity`: the quantity type, the unit table
and exact literals. It needs no codec, and is what this package exports. The syntax is
`dttah.units._codec`, which rewrites `100m` to `__units__.__literal__('100', 'm')`;
`dttah.units._namespace` is the `__units__` builtin that rewritten code reaches the library
through.
"""

lazy from dttah.units._quantity import UNITS, DimensionError, Quantity, literal

__all__ = ["UNITS", "DimensionError", "Quantity", "literal"]
