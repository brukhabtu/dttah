"""The syntax: rewrites `100m` to `__import__('quantities').literal('100', 'm')`.

What a quantity is and does belongs to the library, `quantities._quantity`; from it this
module takes only the set of unit names. The number is handed over as the text that was
written, never as a float, so the library can keep it exact.

The rewritten code imports the library itself. A plugin outside dttah cannot use a builtin:
builtins are bound at interpreter startup, and dttah does not know this plugin then.

A unit literal is a decimal number with a unit name directly after it. A number followed by
any other name is left alone, so Python reports its own error for `5parsecs`, and so do hex,
octal, binary and imaginary literals: in `0x1cm` the `c` is a hex digit, and guessing is worse
than refusing. No unit is spelled like a keyword, so no legal Python is ever rewritten.
"""

lazy import io
lazy import re
lazy import tokenize

lazy from dttah.suga_suga import Edit, splice

lazy from quantities import CODEC
lazy from quantities._quantity import UNITS

_DECIMAL = r"(?:[0-9][0-9_]*\.?[0-9_]*|\.[0-9][0-9_]*)(?:[eE][+-]?[0-9][0-9_]*)?"


def transform(text: str) -> str:
    if not re.search(CODEC.sniff.decode(), text):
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
                new = f"__import__('quantities').literal('{number.string}', '{tok.string}')"
                edits.append((number.start[0], number.start[1], tok.end[1], new))
            number = tok if tok.type == tokenize.NUMBER else None
    except tokenize.TokenError, SyntaxError:
        return text  # not tokenizable: hand it back untouched so Python reports the real error
    return splice(text, edits)
