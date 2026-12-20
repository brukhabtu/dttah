# atoms

A project that supplies its own syntax to dttah: `:name` as an Elixir-style atom. dttah knows
nothing about atoms; everything about them lives here.

- `atoms/_codec.py` is the syntax: a plugin for dttah's suga suga framework, named `atoms`,
  that rewrites `:ok` to `__suga__.atoms.ok`.
- `atoms/__suga__.py` is the table those names are read from, and holds nothing but atoms.
  `atoms/_atom.py` is how an atom is made.
- `orders/` is a package written in that syntax, with no `# coding:` line in any file. It
  classifies orders and names each outcome with an atom: `:review`, `:expired`, `:approved`.
- `tests/` covers all three; `tests/test_syntax.py` uses the `# coding: atoms` line instead,
  which works wherever this project is installed.

`pyproject.toml` holds the two declarations: the plugin (`dttah.plugins`) and the opt-in
(`dttah.atoms`).

```sh
uv run python -m orders
uv run pytest
```

Both declarations are entry points, read from the installed project. After changing them,
run `uv sync` again.

## The syntax

```python
def classify(order, now):
    if order.total > LIMIT and not order.trusted:
        return :review
    return :approved

match classify(order, now):
    case :review:   ...
    case :approved: ...
```

Nothing needs importing in a file that uses atoms: `:ok` is rewritten to `__suga__.atoms.ok`
before Python compiles the file. `__suga__` is the one builtin dttah binds, and
`__suga__.atoms` is this project's module `atoms/__suga__.py`, the table of atoms, imported the
first time an atom is read. `:ok` is a builtin `sentinel`: `:ok is :ok`, `repr(:ok) == ":ok"`, `:ok.__name__ == "ok"`,
identity survives `copy`, `pickle`, and process boundaries, and because the rewrite is a dotted
name it is a value pattern in `match` and never captures. `:if` and other keywords rewrite to
`getattr(__suga__.atoms, "if")`, usable as values but not as patterns.

Python already uses the colon, so `:name` is an atom only where Python expects a value and
would otherwise allow no colon: at the start of a statement, or after an opening bracket, a
comma, an operator, another colon, or a keyword such as `return`, `in` or `is`. The name must
follow with no space. Everywhere else the colon means what Python says it means:

| You write | It is |
|---|---|
| `(:ok, value)`, `[:a, :b]`, `f(x, :ok)`, `key=:ok` | atoms |
| `{"status": :ok}`, `{:ok: 1}` | atoms as a dict value and a dict key |
| `{"status":ok}` | the variable `ok`: no second colon, no atom |
| `d[:ok]`, `g[x, :ok]` | slices up to the variable `ok`, as in plain Python |
| `d[(:ok)]`, `g[x, (:ok)]` | lookups by atom |
| `f"{(:ok)}"` | an atom in an f-string; `f"{:ok}"` is a format spec and an error |
| `match :ok:`, `case :ok:`, `case [:ok, v]:` | atoms as a match subject and in patterns |
| `lambda: :ok`, `a if c else :ok` | atoms |
| `lambda:ok`, `else:ok` | Python's own colons, untouched |

Bare `:name` is the normal form. Two places need `(:name)`, each because Python already gives
a colon there another job: directly inside `[]`, where it is a slice, and at the top level of
an f-string's `{}`, where it starts a format spec.

The subscript is the one that can go wrong quietly. Slices are hashable, so with a variable
named `ok` in scope `d[:ok] = 1` stores under a slice and raises nothing. A slice that is
exactly `:name` is therefore guarded: its bound is wrapped in a call that returns it unchanged
and raises `atoms.AmbiguousSliceWarning`, each run and pointing at the line, if `:name`
is an atom in that file or has been created anywhere in the process:

```
counts.py:4: AmbiguousSliceWarning: [:ok] is a slice up to the variable ok, but :ok is also
an atom. For a lookup by the atom write [(:ok)]; to keep the slice and silence this warning
write [None:ok]
```

`[None:ok]` is the same slice, and `-W error::atoms.AmbiguousSliceWarning` turns the
warning into an error. With no variable `ok` at all, `d[:ok]` is Python's ordinary `NameError`.
The guard costs one function call per `:name` slice in a file that goes through the codec.

Which lines are match statements is known exactly: a line starting with `match` is one when
it ends in a colon and the block under it starts with `case`, and a `case` line is a clause
when it stands directly in that block. A variable named `match` or `case` is left alone.

No shape of legal Python is known to be misread. One shape has two readings: a one-line block
whose header ends in a comma, with another colon later on the line. That line goes to Python's
parser and is an atom only if it is not legal Python as written. So `for x in a, :ok: pass`
uses the atom, and `for x in a,:y: int = 1` keeps Python's meaning (the body annotates `y`).
The cost falls on atoms: `for x in a, :y: z = 1` is legal Python too, so there the atom needs
parentheses, `for x in a, (:y): z = 1`.
`tests/test_codec.py` holds the list of legal Python the codec is checked to leave alone.

Atoms and names do not collide. The rewritten code reads `__suga__.atoms`, an attribute of a
builtin whose name nobody else uses, so a variable, parameter or import called `atoms` is
unaffected and affects nothing; `ok = 1` and `:ok` are unrelated. An atom can be made from a
string with `getattr(__suga__.atoms, "my-atom")`,
which is the same object as `:name` whenever the string is a name. Three limits: a name
starting with two underscores is never an atom, because Python mangles those inside a class;
`__suga__` itself must not be rebound; and atoms are never freed, so do not make them from
untrusted input.

Atoms are safe to create from any number of threads, and on free-threaded Python they are made
immortal, as Python's own small ints and interned strings are. Without that, every thread that
stores a shared atom queues to update its reference count: eight threads storing one atom ran
170 times slower than one thread, against 2.8 times once immortal. This uses an internal
CPython call through `ctypes`, so it is switched on only for the free-threaded build of the
one version it was measured on (3.15); elsewhere atoms are ordinary objects.

Reading an atom is one attribute read more than reading an `Enum` member: about 6 ns against
3 ns. The rewrite costs ~5 µs per line, once per file until it changes. The plugin costs
nothing at interpreter startup: nothing of it is imported until a file needs rewriting or an
atom is read.

Tools that read the bytes without the codec (ruff, mypy, your editor) see a syntax error. That
is the point of dttah's name.
