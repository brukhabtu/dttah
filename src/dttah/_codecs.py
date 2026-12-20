"""The codec registry.

A codec is (transform_module, builtins, sniff): the module exposing `transform(text) -> str`,
the names its rewritten code expects to find as builtins, mapped to the modules that provide
them, and a bytes regex that matches every file using the syntax. Builtins are bound at
interpreter startup so cached bytecode that skips the codec still runs. The sniff is what keeps
comment-free mode cheap: a file it does not match is compiled untouched. It may match files
that do not use the syntax; those only cost one run of the transform.

This is a bare tuple rather than the usual frozen dataclass on purpose: this module is imported
by dttah.pth on every interpreter launch, and `import dataclasses` costs 4 ms there. The sniff
is regex source, not a compiled pattern, for the same reason: `re` loads on first use.
"""

type Codec = tuple[str, dict[str, str], bytes]

# Order is the order comment-free mode applies them in.
CODECS: dict[str, Codec] = {
    "units": (
        "dttah.units._codec",
        {"__units__": "dttah.units._namespace"},
        rb"[0-9.](?:km|cm|mm|um|ms|min|kg|m|s|h|g)\b",  # tests check this covers every unit
    ),
    "atoms": (
        "dttah.atoms._codec",
        {"__atoms__": "dttah.atoms._namespace"},
        rb":[A-Za-z_\x80-\xff]",
    ),
}
