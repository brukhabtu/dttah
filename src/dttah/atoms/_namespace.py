"""Constants whose value is their own name, like Elixir atoms, backed by the 3.15 `sentinel`.

`atoms.ok is atoms.ok`, `repr(atoms.ok) == "$ok"`, and identity survives copy, pickle, and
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
    atom = sentinel(name, repr=f"${name}")
    globals()[name] = atom
    return atom
