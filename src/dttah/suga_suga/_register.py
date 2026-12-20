"""Imported by dttah.pth at interpreter startup. Keep this cheap: only `codecs` loads here,
plus whatever tiny modules the codecs need as builtins.

Two ways in, same transforms. `# coding: <name>` goes through the codec registered here and
works for any file. Comment-free mode goes through the loader patch at the bottom and works
for modules of packages that opted in (see `dttah.suga_suga._auto`).
"""

import builtins
import codecs
import importlib
import sys
from encodings import utf_8
from importlib import _bootstrap_external
lazy from collections.abc import Buffer  # annotations only; never resolved at runtime
lazy from types import CodeType
lazy from typing import Any

lazy from dttah.suga_suga import Codec, _auto

# The plugins inside dttah. A plugin is a package with a `CODEC` attribute. This list is static: finding
# plugins by scanning installed packages would cost milliseconds on every interpreter launch.
# It lives in this module, not one of its own, because each module loaded at startup costs
# about a tenth of the millisecond all of this is allowed. Order is the order comment-free
# mode applies the codecs in.
PLUGINS = ("dttah.atoms",)
CODECS: dict[str, Codec] = {
    codec.name: codec for codec in (importlib.import_module(name).CODEC for name in PLUGINS)
}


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
    # Python asks here only for a name none of its own encodings has, so looking for outside
    # plugins costs nothing on any ordinary lookup.
    codec = CODECS.get(key) or _auto.codecs().get(key)
    return _codec_for(key, codec.transform) if codec else None


codecs.register(search)
for _codec in CODECS.values():
    for _name, _module in _codec.builtins.items():
        setattr(builtins, _name, importlib.import_module(_module))


# Comment-free mode. The import system calls source_to_code only when a module's bytecode is
# missing or stale, so this never runs on a warm cache, and that first cold compile is also
# when outside plugins are looked for. The stdlib and dttah itself are never rewritten, and
# are ruled out before anything else: deciding whether to rewrite imports both, and rewriting
# them while they are half-imported would recurse.
_SKIP = sys.stdlib_module_names | {"dttah"}
_compile = _bootstrap_external.SourceFileLoader.source_to_code


def _source_to_code(
    self: _bootstrap_external.SourceFileLoader, data: Any, path: Any, *args: Any, **kwargs: Any
) -> CodeType:
    if type(data) is bytes and self.name.partition(".")[0] not in _SKIP:
        data = _auto.rewrite(self.name, str(path), data)
    return _compile(self, data, path, *args, **kwargs)


_bootstrap_external.SourceFileLoader.source_to_code = _source_to_code  # type: ignore[method-assign, assignment]
