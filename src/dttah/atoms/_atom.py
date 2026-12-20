"""How atoms are made, and the guard the codec puts on slices.

This is the code behind the `__atoms__` builtin. It lives here, not in the table module
`dttah.atoms._namespace`, so that it can import and name things like any other module: in the
table every global is an atom's value, and an atom called `:sentinel` or `:sys` would otherwise
replace the very thing this code calls.

Imported at interpreter startup, so everything that is not always loaded is imported lazily.
"""

import sys
lazy import ctypes
lazy import warnings
lazy from typing import Any

TABLE = "dttah.atoms._namespace"

_set_immortal: Any = None  # the interpreter's call, False if unavailable; found on first use


def _table() -> dict[str, Any]:
    return vars(sys.modules[TABLE])


def _immortal(atom: sentinel) -> sentinel:
    """Make `atom` immortal on a free-threaded interpreter, and return it.

    Without the GIL, every thread that stores a shared object updates its reference count
    atomically, and the threads queue on that one cache line: storing one atom from eight
    threads measured 170 times slower than from one. An immortal object's count is never
    written, which is what Python does for its own small ints and interned strings. Atoms are
    never freed anyway, so nothing else changes.

    The call is `_Py_SetImmortal`, internal to CPython and reached through ctypes, so it is
    used only on the one version it has been tested on; anywhere else atoms stay ordinary
    objects, correct and merely slower to share. Nothing here runs on a build with the GIL.
    """
    global _set_immortal
    if _set_immortal is None:
        found: Any = False
        if sys.version_info[:2] == (3, 15) and not sys._is_gil_enabled():
            call = getattr(ctypes.pythonapi, "_Py_SetImmortal", None)
            if call is not None:
                call.argtypes, call.restype = [ctypes.py_object], None
                found = call
        _set_immortal = found
    if _set_immortal:
        _set_immortal(atom)
    return atom


def make(name: str) -> sentinel:
    """Create the atom called `name` and bind it in the table; the table's `__getattr__`.

    First access to a name lands here. After that the atom is a plain global of the table
    module, so every later access is an ordinary, specialized attribute load.

    Raises:
        AttributeError: for names starting with two underscores, so introspection tools see a
            normal module and the table's own dunder names are never mistaken for atoms.
    """
    if name.startswith("__"):
        raise AttributeError(name)
    candidate = sentinel(name, repr=f":{name}")
    candidate.__module__ = TABLE  # where pickle looks the atom up again
    # setdefault, not assignment: `sentinel` makes a new object on every call, so two threads
    # creating one atom at the same moment must both end up holding the first to be stored.
    # The candidate is made immortal before it is published, while only this thread holds it.
    atom: sentinel = _table().setdefault(name, _immortal(candidate))
    return atom


def bound[T](value: T, name: str, atom_in_file: bool) -> T:
    """Return a slice bound unchanged, warning if the slice may have been meant as an atom.

    The codec wraps the bound of every slice that is exactly `:name`.
    """
    if atom_in_file or name in _table():
        from dttah.atoms import AmbiguousSliceWarning

        warnings.warn(
            f"[:{name}] is a slice up to the variable {name}, but :{name} is also an atom. "
            f"For a lookup by the atom write [(:{name})]; to keep the slice and silence this "
            f"warning write [None:{name}]",
            AmbiguousSliceWarning,
            stacklevel=2,
        )
    return value
