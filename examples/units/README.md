# quantities

A project that supplies its own syntax to dttah. dttah knows nothing about units; everything
about them lives here.

- `quantities/_codec.py` is the syntax: a plugin for dttah's suga suga framework, named
  `units`, that rewrites `100m` and `9.58s` into calls to the library.
- `quantities/_quantity.py` is the library: quantities as exact integer counts on a grid of
  1 nm, 1 µg and 1 ns, with dimensions checked when they are used. It works with no syntax at
  all: `from quantities import UNITS, literal`.
- `quantities/__suga__.py` is what the rewritten code reads: `100m` becomes
  `__suga__.quantities.literal('100', 'm')`, and `__suga__.quantities` is that module.
- `sprint/` is a package written in that syntax, with no `# coding:` line in any file.
- `tests/` covers all three; `tests/test_syntax.py` uses the `# coding: units` line instead,
  which works wherever this project is installed.

`pyproject.toml` holds the two declarations: the plugin (`dttah.plugins`) and the opt-in
(`dttah.units`).

```sh
uv run python -m sprint
uv run pytest
```

Both declarations are entry points, read from the installed project. After changing them,
run `uv sync` again.
