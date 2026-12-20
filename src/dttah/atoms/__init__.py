"""`# coding: atoms` — `:name` as an Elixir-style atom.

The namespace is `dttah.atoms._namespace`, bound as the `__atoms__` builtin at interpreter startup;
the codec that rewrites `:name` to `__atoms__.name` is `dttah.atoms._codec`. Nothing here is meant
to be imported by hand: put the coding line on a file and write `:ok`.

A plugin of `dttah.suga_suga`: `CODEC` below is everything the framework is told about it.
"""

from dttah.suga_suga import Codec

CODEC = Codec(
    "atoms",
    transform="dttah.atoms._codec",
    sniff=rb":[A-Za-z_\x80-\xff]",
    builtins={"__atoms__": "dttah.atoms._namespace"},
)


class AmbiguousSliceWarning(UserWarning):
    """`x[:name]` ran as a slice while `:name` is also an atom.

    Make it an error with `-W error::dttah.atoms.AmbiguousSliceWarning`.
    """
