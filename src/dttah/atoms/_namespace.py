"""The `__atoms__` builtin: a table of atoms, and nothing else.

`__atoms__.ok is __atoms__.ok`, `repr(__atoms__.ok) == ":ok"`, and identity survives copy,
pickle, and process boundaries. Atoms are constants whose value is their own name, like Elixir
atoms, backed by the 3.15 `sentinel`.

Every global of this module that does not start with two underscores is an atom, bound here on
first access. So nothing else may be bound here: an ordinary import or helper would become the
value of the atom with its name. The code is `dttah.atoms._atom`; only its two entry points are
brought in, under dunder names.
"""

from dttah.atoms._atom import bound as __bound__  # called by rewritten code
from dttah.atoms._atom import make as __getattr__  # called by Python for a name not yet here

__all__ = ["__bound__", "__getattr__"]
