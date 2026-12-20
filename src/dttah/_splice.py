"""Splice replacements into source text at token positions.

Shared by the codecs: each one tokenizes to learn where its syntax is, then rewrites only those
spans of the original text, so strings, comments and layout are left byte-for-byte alone and
the line count never changes.
"""

lazy import io
lazy from collections.abc import Iterable

type Edit = tuple[int, int, int, str]  # row (1-based, as tokenize counts), start, end, new text


def splice(text: str, edits: Iterable[Edit]) -> str:
    """Return `text` with each edit's span replaced.

    Lines are split the way tokenize splits them, on `\\n` only, so its rows index them.
    """
    lines = io.StringIO(text).readlines()
    for row, start, end, new in sorted(edits, reverse=True):
        line = lines[row - 1]
        lines[row - 1] = line[:start] + new + line[end:]
    return "".join(lines)
