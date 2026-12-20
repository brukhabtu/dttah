"""Constants whose value is their own name, like Elixir atoms, backed by the 3.15 `sentinel`.

`__atoms__.ok is __atoms__.ok`, `repr(__atoms__.ok) == ":ok"`, and identity survives copy, pickle, and
process boundaries. First access to a name creates it and binds it as a module global, so
every later access is a plain, specialized attribute load.
"""


def __getattr__(name: str) -> sentinel:
    """Create the atom on first access and bind it as a module global.

    Raises:
        AttributeError: for dunder names, so introspection tools see a normal module.
    """
    if name.startswith("__"):
        raise AttributeError(name)
    # setdefault, not assignment: `sentinel` makes a new object on every call, so two threads
    # creating one atom at the same moment must both end up holding the first to be stored.
    # The candidate is made immortal before it is published, while only this thread holds it.
    candidate = __immortal__(sentinel(name, repr=f":{name}"))
    atom: sentinel = globals().setdefault(name, candidate)
    return atom


__set_immortal__: object = None  # the interpreter's call, False if unavailable; found on first use


def __immortal__(atom: sentinel) -> sentinel:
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
    global __set_immortal__
    if __set_immortal__ is None:
        import sys  # here, not at the top: a global named `sys` would shadow the atom `:sys`

        found: object = False
        if sys.version_info[:2] == (3, 15) and not sys._is_gil_enabled():
            import ctypes

            call = getattr(ctypes.pythonapi, "_Py_SetImmortal", None)
            if call is not None:
                call.argtypes, call.restype = [ctypes.py_object], None
                found = call
        __set_immortal__ = found
    if callable(__set_immortal__):
        __set_immortal__(atom)
    return atom


def __bound__[T](value: T, name: str, atom_in_file: bool) -> T:
    """Return a slice bound unchanged, warning if the slice may have been meant as an atom.

    The codec wraps the bound of every `x[:name]`. Nothing may be imported or defined at this
    module's top level except dunder names: any other global here would shadow an atom.
    """
    if atom_in_file or name in globals():
        import warnings

        from dttah.atoms import AmbiguousSliceWarning

        warnings.warn(
            f"[:{name}] is a slice up to the variable {name}, but :{name} is also an atom. "
            f"For a lookup by the atom write [(:{name})]; to keep the slice and silence this "
            f"warning write [None:{name}]",
            AmbiguousSliceWarning,
            stacklevel=2,
        )
    return value
