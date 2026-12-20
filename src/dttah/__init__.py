"""Don't try this at home.

Experiments that live here because they are fun to build and teach something, and would be
irresponsible anywhere else. Two kinds so far:

- **Source codecs.** `dttah.suga_suga` is the framework, `dttah.atoms` is a plugin of it,
  and other projects can supply their own. Put the codec's name on a file's first line (`# coding: atoms`) and the
  interpreter rewrites the file before it sees it. `dttah.pth` registers them at startup, so
  nothing is imported by hand. Tools that read the bytes without the codec see a syntax error.
- **moji.** `from dttah import moji`: a Numba-style `@jit` that transpiles a typed Python subset
  to Mojo, compiles it, and dispatches through ctypes. Needs the `moji` extra to author kernels.

PYTEST_DONT_REWRITE: dttah.pth imports this package before pytest starts, and dttah ships a
pytest plugin, so without this marker pytest warns on every run that it cannot rewrite it.
"""

lazy from dttah.suga_suga._register import CODECS

__all__ = ["CODECS"]
