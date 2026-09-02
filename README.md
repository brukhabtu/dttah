# dttah — don't try this at home

Bruk's Python experiments: a package on PyPI and a Claude Code plugin in the same repo.
Things live here because they are fun to build and teach something, and because shipping
them anywhere else would be irresponsible.

| Experiment | What it is | Install |
|---|---|---|
| `atoms` | `$name` as an Elixir-style atom, via a source codec | `uv add dttah` |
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
        return $review
    return $approved

match classify(order, now):
    case $review:   ...
    case $approved: ...
```

Nothing needs importing. `dttah.pth` registers the codec at interpreter startup, so `python`,
`uv run`, `pytest`, and `import` all work; `$ok` rewrites to `atoms.ok` before Python sees the
file. `$ok` is a builtin `sentinel`: `$ok is $ok`, `repr($ok) == "$ok"`, `$ok.__name__ == "ok"`,
identity survives `copy`, `pickle`, and process boundaries, and because the rewrite is a dotted
name it is a value pattern in `match` and never captures. `$if` and other keywords rewrite to
`getattr(atoms, "if")`, usable as values but not as patterns.

Runtime cost is at parity with an `Enum` member (~10 ns lookup, ~14 ns compare, ~57 ns for a
three-arm `match`). The rewrite costs ~7 µs per line, once per file until it changes. Startup
overhead is under 1 ms; every import in the codec is lazy.

Tools that read the bytes without the codec (ruff, mypy, your editor) see a syntax error. That
is the point of the package name.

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
src/dttah/atoms/    the atoms experiment: _namespace.py (the builtin), _codec.py (the rewrite)
src/dttah/moji/     the moji experiment: _jit.py (the library), serializer.py
src/dttah/          shared: _codecs.py (registry), _register.py (startup), py.typed
examples/<exp>/     files written in an experiment's syntax
tests/<exp>/        one directory per experiment; shared tools tested at the top level
tools/              ratchet.py, ratchet.json
```

## Adding a codec experiment

1. `src/dttah/<name>/_codec.py` exposing `transform(text: str) -> str`. Keep every import lazy
   so registration stays cheap. Never insert or remove lines: the script tokenizer skips one
   decoded line after reading the coding cookie, and tracebacks should stay honest.
2. Add `"<name>": ("dttah.<name>._codec", {builtins the rewritten code needs})` to `CODECS` in `dttah/_codecs.py`.
3. Tests: unit tests for `transform` in plain Python, plus one file that uses the codec itself.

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
`tests/atoms/test_syntax.py` is a functional test written in the experiment's own syntax and is
excluded from ruff and mypy for that reason; `tests/moji/test_toolchain.py` is an adapter test
against the real Mojo toolchain and skips without it. moji's conformance suite lives with its
benchmarks outside this repo for now.

## License

Apache-2.0. See `LICENSE` and `NOTICE`.
