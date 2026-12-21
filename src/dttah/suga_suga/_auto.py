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

Plugins are found here too. A project names its plugin package in the entry-point group
`dttah.plugins`:

    [project.entry-points."dttah.plugins"]
    units = "quantities"

This module is imported only when a file is about to be compiled, so nothing here costs
anything at interpreter startup or on a warm bytecode cache.
"""

lazy import builtins
lazy import importlib
lazy import importlib.metadata
lazy import importlib.util
lazy import os
lazy import re
lazy import site
lazy import sys
lazy import sysconfig
lazy import threading
lazy from collections.abc import Collection, Iterable, Iterator, Mapping

lazy from dttah.suga_suga import Codec

GROUP_PREFIX = "dttah."
PLUGIN_GROUP = GROUP_PREFIX + "plugins"

type Place = tuple[int, int]  # a directory's device and inode: one value however it is spelled

_codecs: dict[str, Codec] | None = None  # every plugin's codec, once they have been found
_declared: dict[str, frozenset[str]] = {}  # codec -> the packages that opted in to it
_plugin_directories: list[str] = []
_finding = False
_lock: threading.RLock | None = None


class PluginError(Exception):
    """A plugin cannot be used, or two of them cannot be used together."""


def combined(found: Iterable[tuple[str, Codec]], bound: Mapping[str, str]) -> dict[str, Codec]:
    """Return the codecs `found`, by name; each comes with the package that supplied it.

    `bound` says which module each builtin name is bound to in this interpreter.

    Raises:
        PluginError: a codec takes a name already in use, or the name that is this mechanism's
            own entry-point group; or it declares a builtin another plugin declares, or one
            that is not bound to its module.
    """
    registry: dict[str, Codec] = {}
    owner: dict[str, str] = {}
    builtin_owner: dict[str, str] = {}
    for package, codec in found:
        if codec.name in registry:
            raise PluginError(
                f"two plugins are named {codec.name!r}: {owner[codec.name]} and {package}. A "
                f"name is what a coding line and an entry-point group ask for, so it can mean "
                f"only one syntax; uninstall one or rename it"
            )
        if GROUP_PREFIX + codec.name == PLUGIN_GROUP:
            raise PluginError(
                f"{package} names its codec {codec.name!r}, but {PLUGIN_GROUP!r} is the "
                f"entry-point group plugins are found by; choose another name"
            )
        for name, module in codec.builtins.items():
            if name in builtin_owner:
                raise PluginError(
                    f"{builtin_owner[name]} and {package} both declare the builtin {name!r}. A "
                    f"builtin is one name for every program in the interpreter, so it can "
                    f"belong to only one plugin; uninstall one of them"
                )
            if bound.get(name) != module:
                raise PluginError(
                    f"{package} declares the builtin {name!r}, but it is not bound to {module} "
                    f"in this interpreter. A plugin's builtins are bound at startup by a .pth "
                    f"file its project installs, holding the line "
                    f'`import dttah.suga_suga; dttah.suga_suga.bind("{package}")`. Without it, '
                    f"code rewritten to read {name!r} would fail when run from cached bytecode"
                )
            builtin_owner[name] = package
        registry[codec.name] = codec
        owner[codec.name] = package
    return registry


def clashes(codecs: Iterable[Codec]) -> tuple[tuple[str, str, str], ...]:
    """Return (claim, codec, codec) for every spelling two of `codecs` both claim."""
    seen: dict[str, str] = {}
    found: list[tuple[str, str, str]] = []
    for codec in codecs:
        for claim in sorted(codec.claims):
            if claim in seen:
                found.append((claim, seen[claim], codec.name))
            else:
                seen[claim] = codec.name
    return tuple(found)


def _already_found() -> dict[str, Codec] | None:
    return _codecs


def codecs() -> Mapping[str, Codec]:
    """Return every codec, looking for plugins the first time.

    A plugin's modules are compiled while it is being imported here, which asks this function
    again; that inner call gets no codecs, since a plugin cannot be written in a syntax that
    is not found yet.
    """
    global _codecs, _finding, _lock
    if _codecs is not None:
        return _codecs
    if _lock is None:
        _lock = threading.RLock()  # two threads may both make one; both then find the same
    with _lock:
        if _finding:
            return {}
        found = _already_found()  # another thread may have finished while this one waited
        if found is not None:
            return found
        _finding = True
        try:
            entry_points = importlib.metadata.entry_points()
            packages = sorted({ep.value for ep in entry_points.select(group=PLUGIN_GROUP)})
            plugins = [(package, importlib.import_module(package)) for package in packages]
            bound = {
                name: value.__name__
                for name, value in vars(builtins).items()
                if isinstance(value, type(sys))
            }
            registry = combined(((package, module.CODEC) for package, module in plugins), bound)
            _plugin_directories.extend(
                os.path.dirname(module.__file__) for _, module in plugins if module.__file__
            )
            _declared.update({
                name: frozenset(ep.value for ep in entry_points.select(group=GROUP_PREFIX + name))
                for name in registry
            })
            _codecs = registry
        finally:
            _finding = False
    return _codecs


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
            *_plugin_directories,  # a plugin is never rewritten, even inside the project
        }
        _environment = frozenset(filter(None, map(_place, directories)))
    return _environment


def under(path: str) -> tuple[str, ...]:
    """Return the codecs the file at `path` gets from the roots given to `add_root`."""
    if not _roots:
        return ()
    codecs()  # the plugins' own directories must be known before any answer is kept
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


def apply(names: Iterable[str], data: bytes) -> str:
    """Decode source bytes and run the transform of each named codec over the text.

    Raises:
        PluginError: two of the codecs claim the same spelling, so the file has two meanings.
    """
    registry = codecs()
    chosen = [registry[name] for name in names]
    for claim, first, second in clashes(chosen):
        raise PluginError(
            f"the codecs {first!r} and {second!r} both claim {claim!r}, and this file is given "
            f"both, so {claim!r} would have two meanings. Opt the package in to only one of them"
        )
    text = importlib.util.decode_source(data)
    for codec in chosen:
        text = importlib.import_module(codec.transform).transform(text)
    return text


def matching(names: Iterable[str], data: bytes) -> tuple[str, ...]:
    """Return those of the named codecs whose sniff finds its syntax in `data`, in order."""
    registry = codecs()
    wanted = frozenset(names)
    return tuple(
        name for name, codec in registry.items() if name in wanted and re.search(codec.sniff, data)
    )


def rewrite(module: str, path: str, data: bytes) -> bytes | str:
    """Return the source to compile for `module`: transformed if it was opted in."""
    registry = codecs()
    package = module.partition(".")[0]
    wanted = {
        name
        for name in (*codecs_for(module, _declared), *under(path))
        # A plugin is plain Python: rewriting it would import its transform while it loads.
        if registry[name].transform.partition(".")[0] != package
    }
    names = matching(wanted, data) if wanted else ()
    return apply(names, data) if names else data
