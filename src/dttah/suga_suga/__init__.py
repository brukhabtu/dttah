"""suga suga: syntactic sugar for Python, added by rewriting source before it is compiled.

This is the framework. It knows nothing about any one syntax, and dttah contains none: every
plugin comes from another project. `examples/atoms` and `examples/units` each supply one. It
gives a plugin two ways for its syntax to reach a file, both running the same rewrite:

- `# coding: <name>` on the file's first two lines (`_register`, a source codec);
- an entry point in the project's pyproject.toml, with no line in any file (`_auto`, and
  `_pytest_plugin` for the files pytest compiles itself).

A plugin is a package that exposes `CODEC`, a `Codec`. A project supplies one by naming the
package in the entry-point group `dttah.plugins`. Plugins are found the first time a file is
about to be compiled, never at interpreter startup. A plugin's rewrite is a
`transform(text) -> str` that must keep every line on its own line number; the usual way is to
find token positions and hand them to `splice`. A plugin's own package is never rewritten, by
its own codec or any other found under the same project.

What rewritten code reads at runtime comes through one builtin, `__suga__`, bound at startup.
`__suga__.<package>` is the module `<package>.__suga__`, imported the first time it is read:
the atoms plugin, whose package is `atoms`, rewrites `:ok` to `__suga__.atoms.ok` and keeps its
table of atoms in `atoms/__suga__.py`. Rewritten code cannot rely on anything set up when it
was rewritten, because it is cached as bytecode and next runs in a process that rewrote
nothing and looked for no plugin. Reading through the builtin needs neither, costs a plugin
nothing at startup, and is one attribute read more than a builtin of the plugin's own.

`Codec` is defined here, in the one module startup has to load anyway, and is a plain class,
not the usual frozen dataclass, on purpose: this runs on every interpreter launch, and
`import dataclasses` costs 4 ms there. The sniff is regex source, not a compiled pattern, for
the same reason: `re` loads on first use.
"""

lazy from collections.abc import Iterable  # annotations only; never resolved at startup

lazy from dttah.suga_suga._auto import PluginError, codecs
lazy from dttah.suga_suga._splice import Edit, splice

__all__ = ["Codec", "Edit", "PluginError", "codecs", "splice"]


class Codec:
    """One syntax: its name, where its rewrite lives, and the spellings it takes for itself."""

    __slots__ = ("claims", "name", "sniff", "transform")

    name: str
    transform: str
    sniff: bytes
    claims: frozenset[str]

    def __init__(
        self, name: str, *, transform: str, sniff: bytes, claims: Iterable[str] = ()
    ) -> None:
        """Describe a syntax.

        `name` is what goes on a coding line and in an entry-point group. `transform` names
        the module exposing `transform(text) -> str`; it is imported only when a file needs
        rewriting. `sniff` is a bytes regex matching every file that uses the syntax; a file
        it does not match is compiled untouched, and a file it matches by accident only costs
        one run of the transform. `claims` are the spellings this syntax takes for itself, such as each suffix a number
        may carry. Two codecs that claim the same one cannot both be given to a file.
        """
        self.name = name
        self.transform = transform
        self.sniff = sniff
        self.claims = frozenset(claims)
