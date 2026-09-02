"""The codec registry.

A codec is (transform_module, builtins): the module exposing `transform(text) -> str`, and the
names its rewritten code expects to find as builtins, mapped to the modules that provide them.
Builtins are bound at interpreter startup so cached bytecode that skips the codec still runs.

This is a bare tuple rather than the usual frozen dataclass on purpose: this module is imported
by dttah.pth on every interpreter launch, and `import dataclasses` costs 4 ms there.
"""

type Codec = tuple[str, dict[str, str]]

CODECS: dict[str, Codec] = {
    "atoms": ("dttah.atoms._codec", {"atoms": "dttah.atoms._namespace"}),
}
