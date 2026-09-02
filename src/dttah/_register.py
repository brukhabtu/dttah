"""Imported by dttah.pth at interpreter startup. Keep this cheap: only `codecs` loads here,
plus whatever tiny modules the codecs need as builtins."""

import builtins
import codecs
import importlib
from encodings import utf_8
lazy from collections.abc import Buffer  # annotations only; never resolved at runtime

from dttah._codecs import CODECS


def _codec_for(name: str, module_name: str) -> codecs.CodecInfo:
    transform = importlib.import_module(module_name).transform

    def decode(data: Buffer, errors: str = "strict", /) -> tuple[str, int]:
        text, consumed = utf_8.decode(data, errors)
        return transform(text), consumed

    class IncrementalDecoder(codecs.BufferedIncrementalDecoder):
        def _buffer_decode(self, input: Buffer, errors: str, final: bool) -> tuple[str, int]:
            return decode(input, errors) if final else ("", 0)

    class StreamReader(codecs.StreamReader):
        def decode(self, input: bytes, errors: str = "strict") -> tuple[str, int]:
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
    codec = CODECS.get(key)
    return _codec_for(key, codec[0]) if codec else None


codecs.register(search)
for _, _builtins in CODECS.values():
    for _name, _module in _builtins.items():
        setattr(builtins, _name, importlib.import_module(_module))
