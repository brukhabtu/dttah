"""Imported by dttah.pth at interpreter startup. Keep this cheap: only `codecs` loads here."""
import codecs
from encodings import utf_8

from dttah._codecs import CODECS

lazy import importlib


def _codec_for(module_name: str) -> codecs.CodecInfo:
    transform = importlib.import_module(module_name).transform

    def decode(data: bytes, errors: str = "strict") -> tuple[str, int]:
        text, consumed = utf_8.decode(data, errors)
        return transform(text), consumed

    class IncrementalDecoder(codecs.BufferedIncrementalDecoder):
        def _buffer_decode(self, input, errors, final):
            return decode(input, errors) if final else ("", 0)

    class StreamReader(utf_8.StreamReader):
        pass

    StreamReader.decode = staticmethod(decode)
    return codecs.CodecInfo(
        name=module_name.rsplit(".", 1)[-1],
        encode=utf_8.encode,
        decode=decode,
        incrementaldecoder=IncrementalDecoder,
        incrementalencoder=utf_8.IncrementalEncoder,
        streamreader=StreamReader,
        streamwriter=utf_8.StreamWriter,
    )


def search(name: str):
    module = CODECS.get(name.lower().replace("-", "_"))
    return _codec_for(module) if module else None


codecs.register(search)
