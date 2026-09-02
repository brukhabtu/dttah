"""`# coding: atoms` — rewrites `$name` to `atoms.name` before Python sees the file.

Only `builtins` loads at registration; everything else is lazy so interpreter startup stays
within a millisecond of a bare one.
"""
import builtins

lazy import io
lazy import keyword
lazy import tokenize
lazy import dttah.atoms as atoms

SIGIL, PLACEHOLDER = "$", "\u01c0"  # U+01C0 is XID_Start, so `ǀok` tokenizes as one NAME


def _rewrite(name: str) -> str:
    if keyword.iskeyword(name):
        return f'getattr(atoms, "{name}")'
    if name.isidentifier():
        return f"atoms.{name}"
    return SIGIL + name  # `$`, `$1`: hand the `$` back so Python reports the real error


def transform(text: str) -> str:
    if SIGIL not in text:
        return text
    builtins.atoms = atoms  # first real use: make the namespace a builtin
    # Tokenize a copy with `$` swapped for an identifier character, only to learn where the
    # atom tokens are. Splice the rewrites into the ORIGINAL text, so strings, comments and
    # everything else are left byte-for-byte alone.
    lines = text.splitlines(keepends=True)
    probe = io.StringIO(text.replace(SIGIL, PLACEHOLDER)).readline
    edits: dict[int, list[tuple[int, int, str]]] = {}
    for tok in tokenize.generate_tokens(probe):
        if tok.type == tokenize.NAME and tok.string.startswith(PLACEHOLDER):
            row, col = tok.start
            edits.setdefault(row - 1, []).append((col, tok.end[1], _rewrite(tok.string[1:])))
    for row, spans in edits.items():
        line = lines[row]
        for col, end, new in sorted(spans, reverse=True):
            line = line[:col] + new + line[end:]
        lines[row] = line
    return "".join(lines)
