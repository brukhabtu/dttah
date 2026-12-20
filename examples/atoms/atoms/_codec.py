"""The syntax: rewrites `:name` to `__suga__.atoms.name` before Python sees the file.

Python already uses `:` for slices, annotations, dict entries, lambdas and block headers, so a
colon is an atom only where all of these hold:

- a name follows it with no space;
- Python expects a value there: at the start of a statement, or after an opening bracket, a
  comma, an operator, another colon, or a keyword such as `return`, `in` or `is`;
- the nearest enclosing bracket is not a subscript. Directly inside `[]` a colon is always
  Python's slice; the atom is written `d[(:ok)]`.

Slices are hashable, so with a variable `ok` in scope `d[:ok] = 1` stores under a slice and
raises nothing. A slice that is exactly `:name`, alone or as one element of an index, is
therefore guarded: it becomes `x[:__suga__.atoms.__bound__(name, "name", ...)]`, which returns
the bound unchanged and warns, every time the process reaches it, if `:name` is an atom in this file or
anywhere in the process. Slices inside an f-string are left exactly as written, because
`f"{a[:n]=}"` prints its own source.

Everywhere else the colon keeps the meaning Python gives it, and the positions above are ones
where plain Python allows no colon at all, so legal Python is not rewritten. Python's own uses
of a colon in a value position are each ruled out below: a lambda's colon, `else:` and friends,
and the colon that ends a block header after a trailing comma (`for x in a,:`).

`match` and `case` are ordinary names to the tokenizer, but which lines are match statements
is known exactly: a line starting with `match` is one when it ends in a colon and the block
under it starts with `case`, and a line starting with `case` is a clause when it stands
directly in such a block. So `match :ok:`, `case :ok:` and `case [:ok, v]:` work, and a
variable named `match` or `case` is left alone however it is spaced.

One shape has two readings: a one-line block whose header ends in a comma, with another colon
later on the line. `for x in a,:y: int = 1` is legal Python (the body annotates `y`), and
`for x in a, :y: pass` can only be the atom. There the line is given to Python's parser, and
it is an atom only if the line is not legal Python as written.

The rewritten code reads atoms from `__suga__.atoms`, an attribute of the framework's builtin,
and not from a name `atoms`, so a variable, parameter or import called `atoms` cannot stand in
for it. `__suga__.atoms` is the module `atoms.__suga__`, imported the first time it is read.
A name starting with two underscores is never an atom.

Every import is lazy: this module is loaded only to rewrite a file, and most files it is
handed have no atom in them.
"""

lazy import ast
lazy import io
lazy import keyword
lazy import tokenize
lazy from collections.abc import Sequence

lazy from dttah.suga_suga._splice import splice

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
_GUARD = '__suga__.atoms.__bound__({0}, "{0}", {1})'


def _rewrite(name: str) -> str:
    return (
        f'getattr(__suga__.atoms, "{name}")'
        if keyword.iskeyword(name)
        else f"__suga__.atoms.{name}"
    )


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


_NOT_CODE = frozenset({tokenize.NL, tokenize.COMMENT})


def _is_match_statement(toks: Sequence[tokenize.TokenInfo], at: int) -> bool:
    """Say whether the line starting with the name `match` at `toks[at]` is a match statement.

    It is exactly when the line ends in a colon and the block under it starts with `case`:
    nothing else that starts with the name `match` can be followed by an indented block.
    """
    last = None
    for end in range(at, len(toks)):
        if toks[end].type == tokenize.NEWLINE:
            break
        if toks[end].type not in _NOT_CODE:
            last = toks[end]
    else:
        return False
    if last is None or last.type != tokenize.OP or last.string != ":":
        return False
    block = [tok for tok in toks[end + 1 : end + 64] if tok.type not in _NOT_CODE][:2]
    return (
        len(block) == 2
        and block[0].type == tokenize.INDENT
        and (block[1].type, block[1].string) == (tokenize.NAME, "case")
    )


_NEEDS_BEFORE_IT = {
    "elif": "if _: pass\n",
    "else": "if _: pass\n",
    "except": "try: pass\n",
    "finally": "try: pass\n",
}


def _is_python(
    toks: Sequence[tokenize.TokenInfo],
    at: int,
    first: tokenize.TokenInfo,
    lines: Sequence[str],
    clause: bool,
) -> bool:
    """Say whether the logical line from `first` through `toks[at]` is legal Python as written.

    Asked only where the tokens allow two readings, and Python's own parser is the one
    authority on which lines are legal. The line is parsed alone, after the least that lets
    its first word stand: a `case` clause goes in a match block, an `else` after an `if`.
    """
    end = next((tok for tok in toks[at:] if tok.type == tokenize.NEWLINE), None)
    if end is None:
        return False
    (row, col), (end_row, end_col) = first.start, end.start
    if row == end_row:
        source = lines[row - 1][col:end_col]
    else:
        source = "".join((
            lines[row - 1][col:],
            *lines[row : end_row - 1],
            lines[end_row - 1][:end_col],
        ))
    before = "match _:\n " if clause else _NEEDS_BEFORE_IT.get(first.string, "")
    try:
        ast.parse(before + source)
    except SyntaxError, ValueError:
        return False
    return True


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
    clause: bool,
    lines: Sequence[str],
) -> bool:
    """Say whether Python expects a value where the colon `toks[at]` stands.

    `clause` says the line is a match statement or one of its case clauses.
    """
    if prev is None:
        return True
    if prev.type == tokenize.NAME:
        if prev.string == "else":
            return prev is not first  # `a if c else :ok`, not the statement `else:ok`
        if prev.string in _MATCH_WORDS:
            return clause and prev is first
        return prev.string in _BEFORE_A_VALUE
    if prev.type != tokenize.OP or prev.string in _CLOSE or prev.string in {"...", "."}:
        return False
    if prev.string == "," and top_level and first is not None and first.string in _BLOCK_OPENERS:
        # `for x in a,:pass` ends its header here; `case v, :ok:` has the header colon later.
        # With a later colon both can be meant (`for x in a,:y: int = 1` is an annotated
        # body), so the line is an atom only if it is not legal Python as it stands.
        return _header_colon_follows(toks, at + 2) and not _is_python(
            toks, at, first, lines, clause
        )
    return True


type _Atom = tuple[tokenize.TokenInfo, tokenize.TokenInfo]  # the colon and the name after it


def _scan(
    toks: Sequence[tokenize.TokenInfo], lines: Sequence[str]
) -> tuple[list[_Atom], list[_Atom]]:
    """Return the atoms, and the `:name` slices an atom lookup could be mistaken for."""
    atoms: list[_Atom] = []
    slices: list[_Atom] = []
    # One frame per open bracket, plus the top level: [is a subscript, lambdas awaiting their colon]
    frames: list[list[int]] = [[False, 0]]
    prev: tokenize.TokenInfo | None = None  # last significant token on this logical line
    in_string = 0  # f-strings and t-strings open, counting nested ones
    first: tokenize.TokenInfo | None = None  # first token of this logical line
    blocks: list[bool] = []  # one per indented block open: is it the body of a match?
    match_opens = False  # the line just read is a match statement; its block comes next
    statement_start = True  # the next token starts a line, not just what follows a `;`
    clause = False  # this line is a match statement or one of its case clauses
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
            if tok.type == tokenize.INDENT:
                blocks.append(match_opens)
                match_opens = False
            elif tok.type == tokenize.DEDENT and blocks:
                blocks.pop()
            statement_start = tok.type != tokenize.OP
            prev = first = None
            continue
        if first is None:
            first = tok
            # `match` and `case` are ordinary names to the tokenizer. What makes them a
            # statement is where they stand, and that is known exactly.
            match_opens = (
                statement_start and tok.string == "match" and _is_match_statement(toks, at)
            )
            clause = match_opens or (
                statement_start and tok.string == "case" and bool(blocks) and blocks[-1]
            )
        frame = frames[-1]
        if tok.type == tokenize.NAME and tok.string == "lambda":
            frame[1] += 1
        elif tok.type == tokenize.OP and tok.string in _OPEN:
            subscript = tok.string == "[" and _ends_a_value(prev) and not (clause and prev is first)
            frames.append([subscript, 0])
        elif tok.type == tokenize.OP and tok.string in _CLOSE:
            if len(frames) > 1:
                frames.pop()
        elif tok.type == tokenize.OP and tok.string == SIGIL:
            name = toks[at + 1]
            atom = (
                _can_be_an_atom(name, tok)
                and not frame[0]
                and _wants_a_value(toks, at, prev, first, len(frames) == 1, clause, lines)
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
        lines = io.StringIO(text).readlines()
        toks = tuple(tokenize.generate_tokens(iter(lines).__next__))
    except tokenize.TokenError, SyntaxError:
        return text  # not tokenizable: hand it back untouched so Python reports the real error
    atoms, slices = _scan(toks, lines)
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
