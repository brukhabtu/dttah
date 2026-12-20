"""Comment-free mode: a package opts in from its pyproject.toml, with no `# coding:` line.

    [project.entry-points."dttah.atoms"]
    mypkg = "mypkg"

The group names the codec and each value names a package whose modules get it. Entry points are
copied into the installed distribution's metadata, so the declaration travels with a wheel and
nothing has to find a pyproject.toml at runtime.

A directory can also be given codecs for the life of the process (`add_root`). The pytest
plugin does that for the project under test, so test helpers that belong to no declared
package are covered too.

This module is imported only when a file that is about to be compiled matches a codec's sniff,
so nothing here costs anything at interpreter startup or on a warm bytecode cache.
"""

lazy import importlib
lazy import importlib.metadata
lazy import importlib.util
lazy import os
lazy import sys
lazy from collections.abc import Collection, Iterable, Mapping

from dttah._codecs import CODECS

GROUP_PREFIX = "dttah."

type Root = tuple[str, tuple[str, ...]]

_declared: dict[str, frozenset[str]] | None = None
_roots: list[Root] = []  # grows: the pytest plugin adds the project under test


def codecs_for(module: str, declared: Mapping[str, Iterable[str]]) -> tuple[str, ...]:
    """Return the codecs whose declared packages contain `module`."""
    return tuple(
        codec
        for codec, packages in declared.items()
        if any(module == package or module.startswith(package + ".") for package in packages)
    )


def codecs_under(path: str, roots: Iterable[Root], excluded: str) -> tuple[str, ...]:
    """Return the codecs of every root directory that holds `path`, unless `excluded` does.

    Directories are compared as string prefixes, so each must end with the path separator.
    """
    if path.startswith(excluded):
        return ()
    return tuple(codec for root, codecs in roots if path.startswith(root) for codec in codecs)


def add_root(directory: str, codecs: Collection[str]) -> None:
    """Give every module under `directory` these codecs, apart from the environment's own."""
    if codecs:
        _roots.append((os.path.join(directory, ""), tuple(codecs)))


def apply(codecs: Iterable[str], data: bytes) -> str:
    """Decode source bytes and run each codec's transform over the text."""
    text = importlib.util.decode_source(data)
    for codec in codecs:
        text = importlib.import_module(CODECS[codec][0]).transform(text)
    return text


def rewrite(module: str, path: str, data: bytes) -> bytes | str:
    """Return the source to compile for `module`: transformed if it was opted in."""
    global _declared  # the environment's entry points, read once per process
    if _declared is None:
        entry_points = importlib.metadata.entry_points()
        _declared = {
            codec: frozenset(ep.value for ep in entry_points.select(group=GROUP_PREFIX + codec))
            for codec in CODECS
        }
    wanted = {
        *codecs_for(module, _declared),
        *codecs_under(path, _roots, os.path.join(sys.prefix, "")),
    }
    return apply((codec for codec in CODECS if codec in wanted), data) if wanted else data
