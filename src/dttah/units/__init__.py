"""`# coding: units` — `100m` and `9.58s` as quantities with their dimensions attached.

Two separate parts. The library is `dttah.units._quantity`: the quantity type, the unit table
and exact literals. It needs no codec, and is what this package exports. The syntax is
`dttah.units._codec`, which rewrites `100m` to `__units__.__literal__('100', 'm')`;
`dttah.units._namespace` is the `__units__` builtin that rewritten code reaches the library
through.
"""

from dttah.suga_suga import Codec
lazy from dttah.units._quantity import UNITS, DimensionError, Quantity, literal

__all__ = ["CODEC", "UNITS", "DimensionError", "Quantity", "literal"]

# A plugin of `dttah.suga_suga`: this is everything the framework is told about units. The
# sniff spells the unit names out, because reading them from the library would import it at
# interpreter startup; a test checks it covers every unit.
CODEC = Codec(
    "units",
    transform="dttah.units._codec",
    sniff=rb"[0-9.](?:km|cm|mm|um|ms|min|kg|m|s|h|g)\b",
    builtins={"__units__": "dttah.units._namespace"},
)
