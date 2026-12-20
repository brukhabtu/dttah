"""`# coding: units` — rewrites `100m` to `(100*__units__.m)` before Python sees the file.

A unit literal is a decimal number with a unit name directly after it. A number followed by
any other name is left alone, so Python reports its own error for `5parsecs`, and so do hex,
octal, binary and imaginary literals: in `0x1cm` the `c` is a hex digit, and guessing is worse
than refusing. No unit is spelled like a keyword, so no legal Python is ever rewritten.
"""

lazy import io
lazy import re
lazy import tokenize

lazy from dttah._codecs import CODECS
lazy from dttah._splice import Edit, splice
lazy from dttah.units._quantity import UNITS

_DECIMAL = r"(?:[0-9][0-9_]*\.?[0-9_]*|\.[0-9][0-9_]*)(?:[eE][+-]?[0-9][0-9_]*)?"


def transform(text: str) -> str:
    if not re.search(CODECS["units"][2].decode(), text):
        return text
    edits: list[Edit] = []
    number = None
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if (
                number is not None
                and tok.type == tokenize.NAME
                and tok.start == number.end
                and tok.string in UNITS
                and re.fullmatch(_DECIMAL, number.string)
            ):
                new = f"({number.string}*__units__.{tok.string})"
                edits.append((number.start[0], number.start[1], tok.end[1], new))
            number = tok if tok.type == tokenize.NUMBER else None
    except tokenize.TokenError, SyntaxError:
        return text  # not tokenizable: hand it back untouched so Python reports the real error
    return splice(text, edits)
