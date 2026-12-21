"""What rewritten code reads as `__suga__.atoms`: a table of atoms, and nothing else.

`__suga__.atoms.ok is __suga__.atoms.ok`, `repr(__suga__.atoms.ok) == ":ok"`, and identity
survives copy, pickle, and process boundaries. Atoms are constants whose value is their own
name, like Elixir atoms, backed by the 3.15 `sentinel`.

The name of this module is the framework's: `__suga__.<package>` is `<package>.__suga__`,
imported the first time rewritten code reads it.

Every global of this module that does not start with two underscores is an atom, bound here on
first access. So nothing else may be bound here: an ordinary import or helper would become the
value of the atom with its name. The code is `atoms._atom`; only its two entry points are
brought in, under dunder names.
"""

from atoms._atom import bound as __bound__  # called by rewritten code
from atoms._atom import make as __getattr__  # called by Python for a name not yet here

__all__ = ["__bound__", "__getattr__"]
