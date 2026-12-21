# dttah — don't try this at home

Bruk's Python experiments: a package on PyPI and a Claude Code plugin in the same repo.
Things live here because they are fun to build and teach something, and because shipping
them anywhere else would be irresponsible.

| Experiment | What it is | Install |
|---|---|---|
| `suga_suga` | the framework for syntactic sugar: rewrites source before Python compiles it | `uv add dttah` |
| `atoms` | `:name` as an Elixir-style atom; a plugin from another project | see `examples/atoms` |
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
def classify(order, now):
    if order.total > LIMIT and not order.trusted:
        return :review
    return :approved

match classify(order, now):
    case :review:   ...
    case :approved: ...
```

dttah knows nothing about atoms either. The syntax, and the table the atoms live in, are
`examples/atoms`, a project of its own that supplies a suga suga plugin. Its README says where
a colon is an atom and where it stays Python's.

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
live in `examples/units`, a project of its own that supplies a suga suga plugin. Its README
says how the pieces fit.

## Plugins

dttah contains no syntax. A project supplies one by naming its plugin package in its
`pyproject.toml`:

```toml
[project.entry-points."dttah.plugins"]
units = "quantities"                  # quantities/__init__.py exposes CODEC

[project.entry-points."dttah.units"]  # and opts packages in to it
sprint = "sprint"
```

Wherever that project is installed, `# coding: units` works too.

- **Found late.** Plugins are looked for the first time a process compiles a module that has
  no cached bytecode, never at interpreter startup. That first compile costs about 12 ms. A
  script with a coding line is compiled on every run, so it pays that every run.
- **One builtin, shared.** Rewritten code is cached as bytecode and next runs in a process
  that rewrote nothing and looked for no plugin, so whatever it reads must be reachable without
  either. dttah binds one builtin at startup, `__suga__`, and `__suga__.<package>` is the
  module `<package>.__suga__`, imported the first time it is read. The atoms plugin rewrites
  `:ok` to `__suga__.atoms.ok` and keeps its table in `atoms/__suga__.py`; a unit literal calls
  `__suga__.quantities.literal`. A plugin costs nothing at startup and cannot take a builtin
  name another plugin wants. The price is one attribute read, about 3 ns, on every use.
- **A builtin of its own, if it pays for it.** A plugin can have that read back by binding
  its own builtin at startup from a `.pth` file. It is not the default, and neither example
  does it; see "A builtin of the plugin's own" below for the steps and the cost.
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
src/dttah.pth       sets suga suga up at interpreter startup
src/dttah/suga_suga/  the framework plugins plug into: __init__.py (the Codec a plugin
                    supplies), _register.py (the coding-line codec search, the loader patch
                    and the __suga__ builtin, at startup), _auto.py (finding plugins, and
                    comment-free mode), _pytest_plugin.py, _splice.py (token-position edits)
src/dttah/moji/     the moji experiment: _jit.py (the library), serializer.py
src/dttah/          py.typed
examples/atoms/     a project of its own: the atoms plugin (atoms/) and a package written
                    with it (orders/)
examples/units/     a project of its own: the units plugin and its quantity library
                    (quantities/) and a package written with them (sprint/)
tests/              the framework's tests, and tests/moji; each plugin's tests are in its example
tools/              ratchet.py, ratchet.json
```

## Without the coding line

A package can opt in to a plugin from its `pyproject.toml` instead of marking each file:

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
one, or upgrading to a plugin that rewrites differently, leaves the old bytecode in use until
the file changes; clear `__pycache__` to force it.

## Examples

Each directory under `examples/` is a small project of its own: a plugin, a package written in
its syntax, their tests, and a `pyproject.toml` that depends on dttah and holds the two entry
points. The packages have no `# coding:` line in any file, so the examples double as a working
copy of the setup described above.

```sh
cd examples/atoms && uv run python -m orders && uv run pytest
cd examples/units && uv run python -m sprint && uv run pytest
```

## Writing a suga suga plugin

`dttah.suga_suga` knows nothing about any one syntax. A plugin is a package in a project of
your own that tells it three things; `examples/atoms` and `examples/units` are two to copy.

1. `<package>/_codec.py` exposing `transform(text: str) -> str`. Tokenize to find the syntax,
   then rewrite those spans with `dttah.suga_suga.splice`. Never insert or remove lines: the
   script tokenizer skips one decoded line after reading the coding cookie, and tracebacks
   should stay honest.
2. `<package>/__init__.py` exposing `CODEC`:

   ```python
   from dttah.suga_suga import Codec

   CODEC = Codec(
       "<name>",                       # the coding line and the entry-point group
       transform="<package>._codec",
       sniff=rb"<regex>",              # matches every file using the syntax
       claims=(),                      # spellings no other plugin may share a file over
   )
   ```
3. `<package>/__suga__.py` holding whatever the rewritten code reads at runtime, which the
   rewrite spells `__suga__.<package>.<name>`. Leave it out if the rewrite produces plain
   Python that needs nothing.

Then name the package under `dttah.plugins` in the project's `pyproject.toml`, as above. Test
the transform in plain Python, and keep one test file written in the syntax itself.

### A builtin of the plugin's own

Optional, and not the default. Reading through `__suga__` costs one attribute read more than
reading a builtin. A plugin whose rewritten code sits in hot loops can bind a builtin of its
own instead. Measured on the atoms plugin, changed this way in a scratch copy:

| | Through `__suga__` (default) | Own builtin |
|---|---|---|
| One atom read | 6.3 ns | 3.6 ns |
| Interpreter startup, every launch | nothing | 0.18 ms |
| Needs a `.pth` file installed | no | yes |

The startup time is paid by every interpreter in an environment that has the plugin
installed, whether or not the program uses the syntax, which is why this is opt-in. Three
steps, shown for a plugin whose package is `atoms`:

1. Declare the builtin, and have the rewrite read it (`__atoms__.ok` in place of
   `__suga__.atoms.ok`):

   ```python
   CODEC = Codec(
       "atoms",
       transform="atoms._codec",
       sniff=rb"...",
       builtins={"__atoms__": "atoms.__suga__"},   # the name, and the module bound to it
   )
   ```
2. Add `atoms.pth` at the root of the project, holding one line:

   ```
   import dttah.suga_suga; dttah.suga_suga.bind("atoms")
   ```
3. Install it at the root of site-packages. With hatchling:

   ```toml
   [tool.hatch.build.targets.wheel.force-include]
   "atoms.pth" = "atoms.pth"
   ```

What to know before choosing it:

- **The name.** It must be spelled `__name__`, and `bind` refuses one that is already a
  builtin. Two plugins that declare the same builtin raise `PluginError`.
- **A missing `.pth`.** Declaring a builtin binds nothing. If the `.pth` did not run, the
  plugin raises `PluginError` the first time a file is compiled, and code run from cached
  bytecode fails with `NameError`. A directory on `PYTHONPATH` does not run `.pth` files; only
  site-packages does.
- **What it imports.** `bind` imports the plugin's package and each module it binds, in every
  interpreter, so keep them small and their other imports lazy. Everything imported while
  binding is compiled as plain Python, never rewritten.
- **A failure at startup is quiet.** Python reports an error in a `.pth` line on stderr and
  carries on, so a broken line shows up later as the missing `.pth` case above.

## Developing

```bash
uv sync --group dev --extra moji --prerelease=allow
uv run ruff check src tests tools examples && uv run ruff format --check src tests tools examples
uv run mypy                        # the typecheck command: strict; covers the example plugins too
uv run tools/ratchet.py            # inherited findings may fall, never rise
uv run pytest                      # the framework and moji; each example runs its own tests
```

New code is held at zero under ruff and mypy strict. The moji library predates that
standard; its remaining findings are frozen in `tools/ratchet.json`, and the ratchet fails
on any increase. Lower a number by fixing findings, then `uv run tools/ratchet.py --update`.

Test layers: `tests/test_suga_suga.py` and `tests/test_ratchet.py` are unit tests.
`tests/test_auto.py` has unit tests for comment-free mode's decisions plus functional tests
that run a fresh interpreter over a throwaway project and a throwaway plugin.
`tests/moji/test_toolchain.py` is an adapter test against the real Mojo toolchain and skips
without it; moji's conformance suite lives with its benchmarks outside this repo for now. Each
plugin's tests are in its example and run from there: unit tests of its transform in plain
Python, and a functional test written in its own syntax. Files written in a plugin's syntax
are excluded from ruff and mypy; the plugins themselves are not.

## License

Apache-2.0. See `LICENSE` and `NOTICE`.
