# dttah — don't try this at home

Bruk's Python experiments: a package on PyPI and a Claude Code plugin in the same repo.
Things live here because they are fun to build and teach something, and because shipping
them anywhere else would be irresponsible.

| Experiment | What it is | Install |
|---|---|---|
| `suga_suga` | the framework for syntactic sugar: rewrites source before Python compiles it | `uv add dttah` |
| `atoms` | `:name` as an Elixir-style atom; a suga suga plugin | `uv add dttah` |
| `units` | `100m` and `9.58s` as quantities with dimensions; a suga suga plugin | `uv add dttah` |
| `moji` | compiled Python kernels through the Mojo toolchain | `uv add "dttah[moji]" --prerelease=allow` |

Requires Python 3.15. The plugin adds four skills for writing, tuning, verifying, and generating
moji kernels:

```
/plugin marketplace add brukhabtu/dttah
/plugin install dttah@dttah
```

## atoms

```python
# coding: atoms
def classify(order, now):
    if order.total > LIMIT and not order.trusted:
        return :review
    return :approved

match classify(order, now):
    case :review:   ...
    case :approved: ...
```

Nothing needs importing. `dttah.pth` registers the codec at interpreter startup, so `python`,
`uv run`, `pytest`, and `import` all work; `:ok` rewrites to `__atoms__.ok` before Python sees the
file. `:ok` is a builtin `sentinel`: `:ok is :ok`, `repr(:ok) == ":ok"`, `:ok.__name__ == "ok"`,
identity survives `copy`, `pickle`, and process boundaries, and because the rewrite is a dotted
name it is a value pattern in `match` and never captures. `:if` and other keywords rewrite to
`getattr(__atoms__, "if")`, usable as values but not as patterns.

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
and raises `dttah.atoms.AmbiguousSliceWarning`, each run and pointing at the line, if `:name`
is an atom in that file or has been created anywhere in the process:

```
counts.py:4: AmbiguousSliceWarning: [:ok] is a slice up to the variable ok, but :ok is also
an atom. For a lookup by the atom write [(:ok)]; to keep the slice and silence this warning
write [None:ok]
```

`[None:ok]` is the same slice, and `-W error::dttah.atoms.AmbiguousSliceWarning` turns the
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
`tests/atoms/test_codec.py` holds the list of legal Python the codec is checked to leave alone.

Atoms and names do not collide. `__atoms__` is a builtin with a name nobody else uses, so a
variable, parameter or import called `atoms` is unaffected and affects nothing; `ok = 1` and
`:ok` are unrelated. An atom can be made from a string with `getattr(__atoms__, "my-atom")`,
which is the same object as `:name` whenever the string is a name. Three limits: a name
starting with two underscores is never an atom, because Python mangles those inside a class;
`__atoms__` itself must not be rebound; and atoms are never freed, so do not make them from
untrusted input.

Atoms are safe to create from any number of threads, and on free-threaded Python they are made
immortal, as Python's own small ints and interned strings are. Without that, every thread that
stores a shared atom queues to update its reference count: eight threads storing one atom ran
170 times slower than one thread, against 2.8 times once immortal. This uses an internal
CPython call through `ctypes`, so it is switched on only for the free-threaded build of the
one version it was measured on (3.15); elsewhere atoms are ordinary objects.

Runtime cost is at parity with an `Enum` member (~10 ns lookup, ~14 ns compare, ~57 ns for a
three-arm `match`). The rewrite costs ~5 µs per line, once per file until it changes. Startup
overhead is under 1 ms; every import in the codec is lazy.

Tools that read the bytes without the codec (ruff, mypy, your editor) see a syntax error. That
is the point of the package name.

## units

```python
# coding: units
distance = 100m
time = 9.58s
speed = distance / time          # 10.438413361169102 m/s
speed / (1km / 1h)               # 37.578..., a plain number: the speed in km/h
distance + time                  # TypeError: cannot add m and s
```

A decimal number with a unit name directly after it is a quantity: `100m` rewrites to
`__units__.__literal__('100', 'm')`, a call, so `3m**2` and `-5m` mean what they look like.
Multiplying and dividing combine dimensions; adding or comparing mismatched ones raises. A
result with no dimensions left is a plain number, so dividing by a unit is how to read a
quantity in that unit.

What you write is exact. A quantity is an integer count on a fixed grid of 1 nm, 1 µg and
1 ns, a thousand times finer than a mill or lathe positions, and the number in a literal is
read as the text you typed, never as a float:

```python
0.7cm == 7mm                     # True; as floats it would be False
0.1mm + 0.2mm == 0.3mm           # True
repr(0.7cm)                      # '0.007 m'
reach = 10mm * math.sin(angle)   # trig works: the count is now a float
reach.nearest(1um)               # back on the grid, exact again; round(reach) snaps to 1 nm
```

Adding, subtracting, comparing and multiplying exact quantities stays exact. Dividing, or
multiplying by a float, gives a quantity with a float count, as `7 / 2` gives a float. A
literal finer than the grid, such as `0.0001um`, raises `ValueError` when its line runs.

Units so far: `m km cm mm um`, `kg g`, `s ms min h`. A number followed by any other name is
left alone and Python reports its own error. Hex, octal, binary and imaginary literals never
take a unit: in `0x1cm` the `c` is a hex digit. No unit is spelled like a keyword, so legal
Python such as `1if x else 2` is never rewritten; that rules out `in` for inches. Compound
units are arithmetic, not syntax: write `10m / 1s`, not `10m/s`.

The syntax and the library are separate modules. `dttah.units._codec` only rewrites text and
knows the unit names. `dttah.units._quantity` is the quantity type, and works from plain
Python with no codec: `from dttah.units import UNITS, literal`.

Dimensions are checked when the code runs, not by mypy.

## moji

```python
from dttah import moji

@moji.jit
def dot(a, b, n: int) -> float:
    s = 0.0
    for i in range(n):
        s += a[i] * b[i]
    return s
```

On first call with a new argument-type signature, moji transpiles the function's AST to Mojo,
compiles it with `mojo build`, and dispatches through ctypes; later calls hit the cached native
function. The subset is the Numba sweet spot: scalars, flat typed memory (bytes, bytearray, str,
numpy arrays), loops, branches, `math.*`, and calls to other `@moji.jit` functions.
`moji.verify` and `moji.fuzz` check a kernel against its Python original; `moji.bundle` ships
compiled kernels to machines with no toolchain. `dttah.moji.serializer` is the reference
generator: a schema in, a byte-exact serializer kernel out.

Pinned toolchain: Mojo 1.0.0b2; a version canary warns on mismatch. The skills in `skills/`
cover the subset and its teaching errors, dispatch economics and SIMD, verify/fuzz and the
contracts, and the config-to-source-to-native generator pattern.

## Layout

```
.claude-plugin/     plugin manifest and the marketplace catalog (source ".")
skills/             the moji skills
src/dttah.pth       registers the codecs at interpreter startup
src/dttah/suga_suga/  the framework atoms and units plug into: __init__.py (the Codec a plugin
                    supplies), _register.py (the plugin list, coding-line codecs and the loader
                    patch, at startup), _auto.py and _pytest_plugin.py (comment-free mode),
                    _splice.py (token-position edits)
src/dttah/atoms/    the atoms plugin: _namespace.py (the builtin, a table of atoms and
                    nothing else), _atom.py (how atoms are made), _codec.py (the rewrite)
src/dttah/units/    the units plugin: _quantity.py (the library: the type, the unit table,
                    exact literals), _codec.py (the syntax: the rewrite), _namespace.py (the
                    builtin the rewritten code reaches the library through)
src/dttah/moji/     the moji experiment: _jit.py (the library), serializer.py
src/dttah/          py.typed
examples/<exp>/     a small project of its own per experiment, opted in from its pyproject.toml
tests/<exp>/        one directory per experiment; shared tools tested at the top level
tools/              ratchet.py, ratchet.json
```

## Without the coding line

A package can opt in from its `pyproject.toml` instead of marking each file:

```toml
[project.entry-points."dttah.atoms"]
mypkg = "mypkg"
```

The group names the codec; each value names a package whose modules get it, `__init__.py` and
`python -m mypkg` included. The declaration is installed with the package's metadata, so it
works from a wheel as well as from an editable checkout, and it needs the project to be
installed in its own environment (uv does this for any project with a `[build-system]`;
re-sync after changing the entry points). Under pytest, test files and `conftest.py` get the
codecs the project at pytest's rootdir declares, and assertion rewriting still applies.

Under pytest the same goes for anything else in the project a test imports, such as a helper
module next to the tests, whether or not the project is installed. "In the project" means
under pytest's rootdir, however the path is spelled: through a symlink, in another letter case,
or with the project inside the interpreter's prefix. Installed code is never rewritten this
way, including an environment such as `.venv` that sits inside the project and the modules of
pytest plugins.

Both routes run the same transform and can be mixed. The coding line is still the only way for
a file run as `python file.py`, and for a standalone script that belongs to no project.

How it works: `dttah.suga_suga._register` wraps `SourceFileLoader.source_to_code`, which Python calls
only when a module's bytecode is missing or stale. A file the codec's sniff pattern does not
match costs one regex scan; the entry points are read once, the first time a matching file is
compiled.

Bytecode is cached on the source's mtime, not on the declaration or the dttah version. Adding
an entry point needs nothing, because a file that did not compile has no bytecode. Removing
one, or upgrading to a dttah whose codec rewrites differently, leaves the old bytecode in use
until the file changes; clear `__pycache__` to force it.

## Examples

Each directory under `examples/` is a small project of its own: a package, its tests and a
`pyproject.toml` that depends on dttah and opts in with one entry point. No file in them has a
`# coding:` line, so they double as a working copy of the setup described above.

```sh
cd examples/atoms && uv run python -m orders && uv run pytest
cd examples/units && uv run python -m sprint && uv run pytest
```

## Adding a suga suga plugin

`dttah.suga_suga` knows nothing about any one syntax. A plugin is a package that tells it four
things, and `dttah.atoms` and `dttah.units` are the two there are.

1. `src/dttah/<name>/_codec.py` exposing `transform(text: str) -> str`. Tokenize to find the
   syntax, then rewrite those spans with `dttah.suga_suga.splice`. Never insert or remove
   lines: the script tokenizer skips one decoded line after reading the coding cookie, and
   tracebacks should stay honest. The transform may import only the stdlib and dttah, because
   those are the modules comment-free mode never rewrites.
2. `src/dttah/<name>/__init__.py` exposing `CODEC`:

   ```python
   from dttah.suga_suga import Codec

   CODEC = Codec(
       "<name>",                       # the coding line and the entry-point group
       transform="dttah.<name>._codec",
       sniff=rb"<regex>",              # matches every file using the syntax
       builtins={"__<name>__": "dttah.<name>._namespace"},  # what rewritten code reads
   )
   ```

   This file and the builtin modules load at every interpreter startup, so keep every other
   import in them lazy.
3. Add `"dttah.<name>"` to `PLUGINS` in `dttah/suga_suga/_register.py`. The list is static
   because finding plugins by scanning installed packages would cost milliseconds at startup.
4. Tests: unit tests for `transform` in plain Python, plus one file that uses the syntax
   itself. `tests/test_suga_suga.py` checks every plugin against the contract above.

## Developing

```bash
uv sync --group dev --extra moji --prerelease=allow
uv run ruff check src tests tools && uv run ruff format --check src tests tools
uv run mypy                        # the typecheck command: strict, whole project, run in CI
uv run tools/ratchet.py            # inherited findings may fall, never rise
uv run pytest
```

New code is held at zero under ruff and mypy strict. The moji library predates that
standard; its remaining findings are frozen in `tools/ratchet.json`, and the ratchet fails
on any increase. Lower a number by fixing findings, then `uv run tools/ratchet.py --update`.

Test layers: `tests/atoms/test_codec.py`, `tests/units/test_codec.py` (the syntax), `tests/units/test_quantity.py` (the library) and `tests/test_ratchet.py` are unit tests of pure functions;
`tests/test_suga_suga.py` checks each plugin against the framework's contract. `tests/test_auto.py` has unit tests for comment-free mode's decisions plus functional tests that
run a fresh interpreter over a throwaway project;
`tests/atoms/test_syntax.py` and `tests/units/test_syntax.py` are functional tests written in the
experiment's own syntax and are excluded from ruff and mypy for that reason; `tests/moji/test_toolchain.py` is an adapter test
against the real Mojo toolchain and skips without it. moji's conformance suite lives with its
benchmarks outside this repo for now.

## License

Apache-2.0. See `LICENSE` and `NOTICE`.
