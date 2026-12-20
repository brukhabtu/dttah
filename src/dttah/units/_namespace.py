"""The `__units__` builtin: `__units__.km` is one kilometre.

Bound at interpreter startup, so this module stays tiny and the quantity type loads only when
a unit is first read. Each unit is then bound as a module global, so every later read is a
plain attribute load.
"""

lazy from dttah.units._quantity import UNITS, Quantity


def __getattr__(name: str) -> Quantity:
    """Look the unit up on first access and bind it as a module global.

    Raises:
        AttributeError: for dunder names, so introspection tools see a normal module, and for
            names that are not units.
    """
    if name.startswith("__") or name not in UNITS:
        raise AttributeError(name)
    unit = UNITS[name]
    globals()[name] = unit
    return unit
