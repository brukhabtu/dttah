"""`:name` as an Elixir-style atom: a plugin for dttah's suga suga framework, named `atoms`.

Three separate parts. The syntax is `atoms._codec`, which rewrites `:name` to
`__suga__.atoms.name`. The table those names are read from is `atoms.__suga__`, the module the
framework's `__suga__` builtin hands to rewritten code. How an atom is made is `atoms._atom`.
Nothing here is meant to be imported by hand: opt a package in, or put `# coding: atoms` on a
file, and write `:ok`.

`CODEC` is everything the framework is told. This project's pyproject.toml names this package
in the entry-point group `dttah.plugins`, which is how the framework finds it.
"""

from dttah.suga_suga import Codec

__all__ = ["CODEC", "AmbiguousSliceWarning"]

CODEC = Codec("atoms", transform="atoms._codec", sniff=rb":[A-Za-z_\x80-\xff]")


class AmbiguousSliceWarning(UserWarning):
    """`x[:name]` ran as a slice while `:name` is also an atom.

    Make it an error with `-W error::atoms.AmbiguousSliceWarning`.
    """
