# dttah — don't try this at home

Bruk's Python experiments: a package on PyPI and a Claude Code plugin in the same repo.
Things live here because they are fun to build and teach something, and because shipping
them anywhere else would be irresponsible.

| Experiment | What it is | Install |
|---|---|---|
| `suga_suga` | the framework for syntactic sugar: rewrites source before Python compiles it | `uv add dttah` |
| `atoms` | `:name` as an Elixir-style atom; a suga suga plugin | `uv add dttah` |
| `units` | `100m` and `9.58s` as quantities with dimensions; a plugin from another project | see `examples/units` |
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
distance = 100m
time = 9.58s
speed = distance / time          # 10.438413361169102 m/s
speed / (1km / 1h)               # 37.578..., a plain number: the speed in km/h
distance + time                  # TypeError: cannot add m and s
0.7cm == 7mm                     # True: what is written is exact
```

dttah knows nothing about units. This syntax, and the quantity library it builds values with,
live in `examples/units`, a project of its own that supplies a suga suga plugin. It is the
worked example of a plugin from outside dttah; its README says how the pieces fit.

## Plugins from other projects

A project supplies a syntax by naming its plugin package in its `pyproject.toml`:

```toml
[project.entry-points."dttah.plugins"]
units = "quantities"                  # quantities/__init__.py exposes CODEC

[project.entry-points."dttah.units"]  # and opts packages in to it, like any codec
sprint = "sprint"
```

Wherever that project is installed, `# coding: units` works too.

- **Found late.** Plugins are looked for the first time a process compiles a module that has
  no cached bytecode, never at interpreter startup. That first compile costs about 12 ms.
- **No builtins.** dttah's own plugins read from a builtin bound at startup. An outside plugin
  is not known then, so a file run from cached bytecode would not find one. Its rewritten code
  imports what it uses instead, and a plugin that asks for builtins raises `PluginError`.
- **One name, one syntax.** Two plugins with the same name raise `PluginError`.
- **One suffix, one meaning.** A plugin lists the spellings it takes for itself in
  `Codec(claims=...)`; for units, each suffix. A file given two codecs that claim the same one
  raises `PluginError`. Two such plugins can still serve different packages.
- **A plugin is plain Python.** Its own package is never rewritten.
- **Stale bytecode.** Bytecode is cached on the source file alone. After changing a plugin's
  rewrite, delete the `__pycache__` of the files written in it.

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
src/dttah/suga_suga/  the framework plugins plug into: __init__.py (the Codec a plugin
                    supplies), _register.py (the plugin list, coding-line codecs and the loader
                    patch, at startup), _auto.py and _pytest_plugin.py (comment-free mode),
                    _splice.py (token-position edits)
src/dttah/atoms/    the atoms plugin: _namespace.py (the builtin, a table of atoms and
                    nothing else), _atom.py (how atoms are made), _codec.py (the rewrite)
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
things. `dttah.atoms` is the one inside dttah; this section is about adding another there.
For a plugin in a project of your own, see "Plugins from other projects" above.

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

Test layers: `tests/atoms/test_codec.py` and `tests/test_ratchet.py` are unit tests of pure functions;
`tests/test_suga_suga.py` checks each plugin against the framework's contract. `tests/test_auto.py` has unit tests for comment-free mode's decisions plus functional tests that
run a fresh interpreter over a throwaway project, including throwaway plugins from outside dttah;
`tests/atoms/test_syntax.py` is a functional test written in the
experiment's own syntax and is excluded from ruff and mypy for that reason; `tests/moji/test_toolchain.py` is an adapter test
against the real Mojo toolchain and skips without it. moji's conformance suite lives with its
benchmarks outside this repo for now.

## License

Apache-2.0. See `LICENSE` and `NOTICE`.
