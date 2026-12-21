"""Don't try this at home.

Experiments that live here because they are fun to build and teach something, and would be
irresponsible anywhere else. Two kinds so far:

- **Source codecs.** `dttah.suga_suga` is a framework for syntactic sugar. It contains no
  syntax itself: a project supplies one as a plugin, as `examples/atoms` and `examples/units`
  do. Put a plugin's name on a file's first line (`# coding: atoms`), or opt a package in from
  its pyproject.toml, and the file is rewritten before Python compiles it. `dttah.pth` sets
  this up at startup, so nothing is imported by hand. Tools that read the bytes without the
  codec see a syntax error.
- **moji.** `from dttah import moji`: a Numba-style `@jit` that transpiles a typed Python subset
  to Mojo, compiles it, and dispatches through ctypes. Needs the `moji` extra to author kernels.

PYTEST_DONT_REWRITE: dttah.pth imports this package before pytest starts, and dttah ships a
pytest plugin, so without this marker pytest warns on every run that it cannot rewrite it.
"""
