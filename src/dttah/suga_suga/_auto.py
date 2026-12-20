"""Comment-free mode: a package opts in from its pyproject.toml, with no `# coding:` line.

    [project.entry-points."dttah.atoms"]
    mypkg = "mypkg"

The group names the codec and each value names a package whose modules get it. Entry points are
copied into the installed distribution's metadata, so the declaration travels with a wheel and
nothing has to find a pyproject.toml at runtime.

A directory can also be given codecs for the life of the process (`add_root`). The pytest
plugin does that for the project under test, so test files and helpers that belong to no
declared package are covered too. Directories are told apart by what they are on disk, not by
how their path is spelled, so a symlink or a different letter case reaches the same project.

This module is imported only when a file that is about to be compiled matches a codec's sniff,
so nothing here costs anything at interpreter startup or on a warm bytecode cache.
"""

lazy import importlib
lazy import importlib.metadata
lazy import importlib.util
lazy import os
lazy import site
lazy import sys
lazy import sysconfig
lazy from collections.abc import Collection, Iterable, Iterator, Mapping

from dttah.suga_suga._register import CODECS

GROUP_PREFIX = "dttah."

type Place = tuple[int, int]  # a directory's device and inode: one value however it is spelled

_declared: dict[str, frozenset[str]] | None = None
_roots: dict[Place, tuple[str, ...]] = {}  # grows: the pytest plugin adds the project under test
_environment: frozenset[Place] | None = None
_under: dict[str, tuple[str, ...]] = {}  # the answer for each directory already asked about


def codecs_for(module: str, declared: Mapping[str, Iterable[str]]) -> tuple[str, ...]:
    """Return the codecs whose declared packages contain `module`."""
    return tuple(
        codec
        for codec, packages in declared.items()
        if any(module == package or module.startswith(package + ".") for package in packages)
    )


def codecs_under(
    ancestors: Iterable[Place], roots: Mapping[Place, Iterable[str]], excluded: Collection[Place]
) -> tuple[str, ...]:
    """Return the codecs of the roots among `ancestors`, a file's directories from nearest up.

    The walk stops at the first excluded directory. So a module installed in an environment
    that sits inside a project gets nothing, and a project that sits inside an environment's
    prefix is still found, because its own root is met first.
    """
    found: list[str] = []
    for place in ancestors:
        found.extend(roots.get(place, ()))
        if place in excluded:
            break
    return tuple(dict.fromkeys(found))


def _place(directory: str) -> Place | None:
    try:
        status = os.stat(directory)
    except OSError:
        return None
    return status.st_dev, status.st_ino


def _ancestors(path: str) -> Iterator[Place]:
    directory = os.path.dirname(os.path.abspath(path))
    while True:
        place = _place(directory)
        if place is not None:
            yield place
        parent = os.path.dirname(directory)
        if parent == directory:
            return
        directory = parent


def _environment_places() -> frozenset[Place]:
    """Return the directories whose contents are never a project's own: installed code.

    The prefix covers what an environment keeps outside its library directories, such as
    checkouts under `src`. The library directories are listed too, for an environment made at
    the project's root, where the prefix and the root are one directory.
    """
    global _environment
    if _environment is None:
        paths = sysconfig.get_paths()
        directories = {
            sys.prefix,
            sys.exec_prefix,
            sys.base_prefix,
            *(paths[key] for key in ("stdlib", "platstdlib", "purelib", "platlib")),
            *site.getsitepackages(),
            site.getusersitepackages(),
            os.path.dirname(os.path.dirname(__file__)),  # dttah's own, wherever installed
        }
        _environment = frozenset(filter(None, map(_place, directories)))
    return _environment


def under(path: str) -> tuple[str, ...]:
    """Return the codecs the file at `path` gets from the roots given to `add_root`."""
    if not _roots:
        return ()
    directory = os.path.dirname(path)
    if directory not in _under:
        _under[directory] = codecs_under(_ancestors(path), _roots, _environment_places())
    return _under[directory]


def add_root(directory: str, codecs: Collection[str]) -> None:
    """Give every module under `directory` these codecs, apart from installed code."""
    place = _place(directory)
    if codecs and place is not None:
        _roots[place] = tuple(dict.fromkeys((*_roots.get(place, ()), *codecs)))
        _under.clear()


def apply(codecs: Iterable[str], data: bytes) -> str:
    """Decode source bytes and run each codec's transform over the text."""
    text = importlib.util.decode_source(data)
    for codec in codecs:
        text = importlib.import_module(CODECS[codec].transform).transform(text)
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
    wanted = {*codecs_for(module, _declared), *under(path)}
    return apply((codec for codec in CODECS if codec in wanted), data) if wanted else data
