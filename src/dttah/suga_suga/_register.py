"""Imported by dttah.pth at interpreter startup. Keep this cheap: only `codecs` loads here.

Three things are set up, and no plugin is looked for or imported by any of them.

Two ways in for a syntax, same transforms. `# coding: <name>` goes through the codec search
registered here and works for any file. Comment-free mode goes through the loader patch at the
bottom and works for modules of packages that opted in (see `dttah.suga_suga._auto`).

One way out for rewritten code, by default: the builtin `__suga__`. Code that has been rewritten runs later
from cached bytecode, in a process where nothing has looked for plugins, so whatever it reads
must already be there. `__suga__.<package>` is the module `<package>.__suga__`, imported the
first time it is read. A plugin that wants a builtin of its own instead has to be imported at
startup, from a `.pth` file of its own that calls `bind`.
"""

import builtins
import codecs
import importlib
import sys
from encodings import utf_8
from importlib import _bootstrap_external
lazy from collections.abc import Buffer  # annotations only; never resolved at runtime
lazy from types import CodeType, ModuleType
lazy from typing import Any

lazy from dttah.suga_suga import _auto

NAMES = "__suga__"  # the builtin, and the module a plugin keeps what its rewritten code reads in


def _codec_for(name: str, module_name: str) -> codecs.CodecInfo:
    transform = importlib.import_module(module_name).transform

    def decode(data: Buffer, errors: str = "strict", /) -> tuple[str, int]:
        text, consumed = utf_8.decode(data, errors)
        return transform(text), consumed

    class IncrementalDecoder(codecs.BufferedIncrementalDecoder):
        def _buffer_decode(self, input: Buffer, errors: str, final: bool) -> tuple[str, int]:
            return decode(input, errors) if final else ("", 0)

    class StreamReader(codecs.StreamReader):
        def decode(self, input: Buffer, errors: str = "strict") -> tuple[str, int]:
            return decode(input, errors)

    return codecs.CodecInfo(
        name=name,
        encode=utf_8.encode,
        decode=decode,
        incrementaldecoder=IncrementalDecoder,
        incrementalencoder=utf_8.IncrementalEncoder,
        streamreader=StreamReader,
        streamwriter=utf_8.StreamWriter,
    )


def search(name: str) -> codecs.CodecInfo | None:
    key = name.lower().replace("-", "_")
    # Python asks here only for a name none of its own encodings has, so looking for plugins
    # costs nothing on any ordinary lookup.
    codec = _auto.codecs().get(key)
    return _codec_for(key, codec.transform) if codec else None


codecs.register(search)


def _names_of(package: str) -> ModuleType:
    """Import `<package>.__suga__` and keep it on the builtin; the builtin's `__getattr__`.

    Only the first read of `__suga__.<package>` in a process lands here. After it the module
    is an ordinary attribute of the builtin.

    Raises:
        AttributeError: `package` starts with two underscores, or has no `__suga__` module.
        ModuleNotFoundError: the module is there, and something it imports is not.
    """
    if package.startswith("__"):
        raise AttributeError(package)
    wanted = f"{package}.{NAMES}"
    try:
        module = importlib.import_module(wanted)
    except ModuleNotFoundError as error:
        if error.name not in {package, wanted}:
            raise  # the module is there; something it imports is not
        raise AttributeError(
            f"{NAMES}.{package}: there is no module {wanted}. Code rewritten by a suga suga "
            f"plugin reads what it needs from that module of the plugin's package, so the "
            f"project that supplies the plugin is not installed here, or the plugin has not "
            f"got the module",
            name=package,
        ) from error
    setattr(_names, package, module)
    return module


def bind(package: str) -> None:
    """Bind the builtins the plugin `package` declares; for that plugin's own `.pth` file.

    The line in the `.pth` is `import dttah.suga_suga; dttah.suga_suga.bind("<package>")`.
    It runs in every interpreter of the environment, before anything looks for plugins, and
    imports the plugin's package and each module it binds, so keep those small.

    Whatever those imports compile is compiled as plain Python. Rewriting it would mean
    looking for plugins, and that imports this very plugin while it is half-imported.

    Raises:
        ValueError: a name is not spelled `__name__`, or is already a builtin.
    """
    global _binding
    _binding += 1
    try:
        declared = importlib.import_module(package).CODEC.builtins
        modules = {name: importlib.import_module(module) for name, module in declared.items()}
    finally:
        _binding -= 1
    for name, module in modules.items():
        if not (name.startswith("__") and name.endswith("__") and name.strip("_")):
            raise ValueError(
                f"{package} asks for the builtin {name!r}. A plugin's builtin is spelled "
                f"__name__, so that it cannot stand in for anything a program names itself"
            )
        if getattr(builtins, name, module) is not module:
            raise ValueError(
                f"{package} asks for the builtin {name!r}, which is already bound to "
                f"something else; binding it again would replace that for every program"
            )
        setattr(builtins, name, module)


# A module, not an instance of a class written here. On a free-threaded build every read of
# an ordinary object updates its reference count, and threads reading one shared object queue
# on it: eight threads each ran 170 times slower than one. Python does not count references
# to a module that way.
_names = type(sys)(NAMES, "What code rewritten by suga suga plugins reads: one module per plugin.")
_names.__getattr__ = _names_of  # type: ignore[method-assign]
setattr(builtins, NAMES, _names)


# Comment-free mode. The import system calls source_to_code only when a module's bytecode is
# missing or stale, so this never runs on a warm cache, and that first cold compile is also
# when plugins are looked for. The stdlib and dttah itself are never rewritten, and
# are ruled out before anything else: deciding whether to rewrite imports both, and rewriting
# them while they are half-imported would recurse.
_SKIP = sys.stdlib_module_names | {"dttah"}
_binding = 0  # how many calls to `bind` are importing a plugin right now
_compile = _bootstrap_external.SourceFileLoader.source_to_code


def _source_to_code(
    self: _bootstrap_external.SourceFileLoader, data: Any, path: Any, *args: Any, **kwargs: Any
) -> CodeType:
    if type(data) is bytes and not _binding and self.name.partition(".")[0] not in _SKIP:
        data = _auto.rewrite(self.name, str(path), data)
    return _compile(self, data, path, *args, **kwargs)


_bootstrap_external.SourceFileLoader.source_to_code = _source_to_code  # type: ignore[method-assign, assignment]
