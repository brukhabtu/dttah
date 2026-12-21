"""What rewritten code reads as `__suga__.quantities`: the one function a unit literal calls.

The name of this module is the framework's: `__suga__.<package>` is `<package>.__suga__`,
imported the first time rewritten code reads it.
"""

from quantities._quantity import literal

__all__ = ["literal"]
