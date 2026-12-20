"""suga suga: syntactic sugar for Python, added by rewriting source before it is compiled.

This is the framework. It knows nothing about any one syntax; `dttah.atoms` and `dttah.units`
are plugins. It gives a plugin two ways for its syntax to reach a file, both running the same
rewrite:

- `# coding: <name>` on the file's first two lines (`_register`, a source codec);
- an entry point in the project's pyproject.toml, with no line in any file (`_auto`, and
  `_pytest_plugin` for the files pytest compiles itself).

A plugin is a package that exposes `CODEC`, a `Codec`, and is listed in `_register.PLUGINS`. Its
rewrite is a `transform(text) -> str` that must keep every line on its own line number; the
usual way is to find token positions and hand them to `splice`. Everything a plugin's package
imports at the top level runs at interpreter startup, so keep that to nothing.

`Codec` is defined here, in the one module every plugin has to load anyway, and is a plain
class, not the usual frozen dataclass, on purpose: this runs on every interpreter launch, and
`import dataclasses` costs 4 ms there. The sniff is regex source, not a compiled pattern, for
the same reason: `re` loads on first use.
"""

lazy from collections.abc import Mapping  # annotations only; never resolved at startup

lazy from dttah.suga_suga._register import CODECS, PLUGINS
lazy from dttah.suga_suga._splice import Edit, splice

__all__ = ["CODECS", "PLUGINS", "Codec", "Edit", "splice"]


class Codec:
    """One syntax: its name, where its rewrite lives, and what the rewritten code needs."""

    __slots__ = ("builtins", "name", "sniff", "transform")

    name: str
    transform: str
    sniff: bytes
    builtins: Mapping[str, str]

    def __init__(
        self, name: str, *, transform: str, sniff: bytes, builtins: Mapping[str, str]
    ) -> None:
        """Describe a syntax.

        `name` is what goes on a coding line and in an entry-point group. `transform` names
        the module exposing `transform(text) -> str`; it is imported only when a file needs
        rewriting. `sniff` is a bytes regex matching every file that uses the syntax; a file
        it does not match is compiled untouched, and a file it matches by accident only costs
        one run of the transform. `builtins` maps each name the rewritten code reads to the
        module bound to it at interpreter startup, so cached bytecode that skips the rewrite
        still runs; keep those modules tiny.
        """
        self.name = name
        self.transform = transform
        self.sniff = sniff
        self.builtins = builtins
