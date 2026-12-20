"""`# coding: atoms` — rewrites `:name` to `__atoms__.name` before Python sees the file.

Python already uses `:` for slices, annotations, dict entries, lambdas and block headers, so a
colon is an atom only where all of these hold:

- a name follows it with no space;
- Python expects a value there: at the start of a statement, or after an opening bracket, a
  comma, an operator, another colon, or a keyword such as `return`, `in` or `is`;
- the nearest enclosing bracket is not a subscript. Directly inside `[]` a colon is always
  Python's slice; the atom is written `d[(:ok)]`.

Slices are hashable, so with a variable `ok` in scope `d[:ok] = 1` stores under a slice and
raises nothing. A slice that is exactly `:name`, alone or as one element of an index, is
therefore guarded: it becomes `x[:__atoms__.__bound__(name, "name", ...)]`, which returns the bound
unchanged and warns, every time the process reaches it, if `:name` is an atom in this file or
anywhere in the process. Slices inside an f-string are left exactly as written, because
`f"{a[:n]=}"` prints its own source.

Everywhere else the colon keeps the meaning Python gives it, and the positions above are ones
where plain Python allows no colon at all, so legal Python is not rewritten. Python's own uses
of a colon in a value position are each ruled out below: a lambda's colon, `else:` and friends,
and the colon that ends a block header after a trailing comma (`for x in a,:`).

`match` and `case` are ordinary names to the tokenizer. A line that starts with either and a
space is read as a match statement, so `match :ok:`, `case :ok:` and `case [:ok, v]:` work;
`case:x` and `match[...]` are left as variables with those names. The known gaps: a variable
named `match` or `case` written with that space (`case [:n] = x`, `match :int = 1`), and a
one-line block whose body follows a trailing-comma header with no space and itself contains a
colon (`for x in a,:y: int = 1`).

The rewritten code reads atoms from a builtin named `__atoms__` rather than `atoms`, so a
variable, parameter or import called `atoms` cannot stand in for it. A name starting with two
underscores is never an atom.

Every import is lazy so interpreter startup stays within a millisecond of a bare one; the
`__atoms__` builtin itself is bound by the registry at startup.
"""

lazy import io
lazy import keyword
lazy import tokenize
lazy from collections.abc import Sequence

lazy from dttah._splice import splice

SIGIL = ":"

# Keywords a value can directly follow. `else` and `case` need the line's first token too.
_BEFORE_A_VALUE = frozenset({
    "return", "yield", "in", "is", "not", "and", "or", "if", "elif", "while", "assert"
})  # fmt: skip
_BLOCK_OPENERS = frozenset({
    "if", "elif", "else", "while", "for", "with", "try", "except", "finally", "def", "class",
    "async", "match", "case",
})  # fmt: skip
_OPEN, _CLOSE = frozenset("([{"), frozenset(")]}")
_CONSTANTS = frozenset({"None", "True", "False"})
_STRING_STARTS = frozenset({tokenize.FSTRING_START, tokenize.TSTRING_START})
_STRING_ENDS = frozenset({tokenize.FSTRING_END, tokenize.TSTRING_END})
_MATCH_WORDS = frozenset({"match", "case"})  # soft keywords: ordinary names to the tokenizer
_GUARD = '__atoms__.__bound__({0}, "{0}", {1})'


def _rewrite(name: str) -> str:
    return f'getattr(__atoms__, "{name}")' if keyword.iskeyword(name) else f"__atoms__.{name}"


def _can_be_an_atom(name: tokenize.TokenInfo, colon: tokenize.TokenInfo) -> bool:
    """Say whether `name` directly follows `colon` and is a name an atom may have.

    A name starting with two underscores may not: the namespace module has attributes of its
    own under such names, and inside a class Python mangles `__x` to `_Class__x`.
    """
    return (
        name.type == tokenize.NAME and name.start == colon.end and not name.string.startswith("__")
    )


def _ends_a_value(tok: tokenize.TokenInfo | None) -> bool:
    """Say whether `tok` can be the last token of an expression, so `[` after it subscripts."""
    if tok is None:
        return False
    if tok.type == tokenize.NAME:
        return not keyword.iskeyword(tok.string) or tok.string in _CONSTANTS
    if tok.type == tokenize.OP:
        return tok.string in _CLOSE or tok.string == "..."
    return tok.type in {
        tokenize.NUMBER,
        tokenize.STRING,
        tokenize.FSTRING_END,
        tokenize.TSTRING_END,
    }


def _opens_match_clause(
    tok: tokenize.TokenInfo | None, first: tokenize.TokenInfo | None, nxt: tokenize.TokenInfo
) -> bool:
    """Say whether `tok` is a line-leading `match` or `case` with a space before the next token."""
    return tok is not None and tok is first and tok.string in _MATCH_WORDS and tok.end != nxt.start


def _header_colon_follows(toks: Sequence[tokenize.TokenInfo], start: int) -> bool:
    """Say whether the logical line has another colon outside brackets from `start` on."""
    depth = 0
    for tok in toks[start:]:
        if tok.type == tokenize.NEWLINE:
            return False
        if tok.type == tokenize.OP:
            if tok.string in _OPEN:
                depth += 1
            elif tok.string in _CLOSE:
                depth -= 1
            elif tok.string == ":" and depth == 0:
                return True
    return False


def _wants_a_value(
    toks: Sequence[tokenize.TokenInfo],
    at: int,
    prev: tokenize.TokenInfo | None,
    first: tokenize.TokenInfo | None,
    top_level: bool,
) -> bool:
    """Say whether Python expects a value where the colon `toks[at]` stands."""
    if prev is None:
        return True
    if prev.type == tokenize.NAME:
        if prev.string == "else":
            return prev is not first  # `a if c else :ok`, not the statement `else:ok`
        if prev.string in _MATCH_WORDS:
            return _opens_match_clause(prev, first, toks[at])
        return prev.string in _BEFORE_A_VALUE
    if prev.type != tokenize.OP or prev.string in _CLOSE or prev.string in {"...", "."}:
        return False
    if prev.string == "," and top_level and first is not None and first.string in _BLOCK_OPENERS:
        # `for x in a,:pass` ends its header here; `case v, :ok:` has the header colon later.
        return _header_colon_follows(toks, at + 2)
    return True


type _Atom = tuple[tokenize.TokenInfo, tokenize.TokenInfo]  # the colon and the name after it


def _scan(toks: Sequence[tokenize.TokenInfo]) -> tuple[list[_Atom], list[_Atom]]:
    """Return the atoms, and the `:name` slices an atom lookup could be mistaken for."""
    atoms: list[_Atom] = []
    slices: list[_Atom] = []
    # One frame per open bracket, plus the top level: [is a subscript, lambdas awaiting their colon]
    frames: list[list[int]] = [[False, 0]]
    prev: tokenize.TokenInfo | None = None  # last significant token on this logical line
    in_string = 0  # f-strings and t-strings open, counting nested ones
    first: tokenize.TokenInfo | None = None  # first token of this logical line
    for at, tok in enumerate(toks):
        if tok.type in {tokenize.NL, tokenize.COMMENT}:
            continue
        if tok.type in _STRING_STARTS:
            in_string += 1
        elif tok.type in _STRING_ENDS:
            in_string -= 1
        if tok.type in {tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT} or (
            tok.type == tokenize.OP and tok.string == ";"
        ):
            prev = first = None
            continue
        first = first or tok
        frame = frames[-1]
        if tok.type == tokenize.NAME and tok.string == "lambda":
            frame[1] += 1
        elif tok.type == tokenize.OP and tok.string in _OPEN:
            subscript = (
                tok.string == "["
                and _ends_a_value(prev)
                and not _opens_match_clause(prev, first, tok)
            )
            frames.append([subscript, 0])
        elif tok.type == tokenize.OP and tok.string in _CLOSE:
            if len(frames) > 1:
                frames.pop()
        elif tok.type == tokenize.OP and tok.string == SIGIL:
            name = toks[at + 1]
            atom = (
                _can_be_an_atom(name, tok)
                and not frame[0]
                and _wants_a_value(toks, at, prev, first, top_level=len(frames) == 1)
            )
            if frame[1] and not (atom and prev is not None and prev.string != ","):
                frame[1] -= 1  # this colon is the lambda's own: `lambda:x`, `lambda a,:a`
            elif atom:
                atoms.append((tok, name))
            elif (
                frame[0]
                and not in_string  # `f"{a[:n]=}"` echoes its source: leave it as written
                and prev is not None
                and prev.string in {"[", ","}
                and _can_be_an_atom(name, tok)
                and toks[at + 2].string in {"]", ","}
                and not keyword.iskeyword(name.string)
            ):
                slices.append((tok, name))
        prev = tok
    return atoms, slices


def transform(text: str) -> str:
    """Rewrite every atom in `text`, and guard every slice that could be read as one."""
    if SIGIL not in text:
        return text
    try:
        toks = tuple(tokenize.generate_tokens(io.StringIO(text).readline))
    except tokenize.TokenError, SyntaxError:
        return text  # not tokenizable: hand it back untouched so Python reports the real error
    atoms, slices = _scan(toks)
    as_atom = {name.string for _, name in atoms}
    return splice(
        text,
        (
            *(
                (colon.start[0], colon.start[1], name.end[1], _rewrite(name.string))
                for colon, name in atoms
            ),
            *(
                (
                    name.start[0],
                    name.start[1],
                    name.end[1],
                    _GUARD.format(name.string, name.string in as_atom),
                )
                for _, name in slices
            ),
        ),
    )
