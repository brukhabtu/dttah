# coding: atoms
"""Runs under pytest; the file itself uses the codec, so this is an end-to-end test."""
"""Stress test. A ':ok' here in the docstring must stay a ':ok'."""
import re
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from atoms import AmbiguousSliceWarning

failures: list[str] = []
def check(label: str, got: object, want: object) -> None:
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")

# --- literals the codec must not touch -------------------------------------
check("plain string", ":ok", "\x3aok")
check("f-string literal part", f"at :noon", "at \x3anoon")
check("f-string expression part", f"{(:ok)!r} and {(:ok).__name__}", ":ok and ok")
check("f-string format spec", f"{7:d}|{'a':>3}", "7|  a")
check("raw string", r":\d+", "\x3a\\d+")
check("bytes", b":ok", bytes([0x3A]) + b"ok")
check("triple-quoted", """a
:b
c""", "a\n\x3ab\nc")
check("regex with :", re.match(r"(?:ok)", "ok") is not None, True)
x = 1  # a comment with :colon in it

# --- Python's own colons, next to atoms --------------------------------------
n, end = 2, 1
letters = ["a", "b", "c"]
def warned(run: Callable[[], object]) -> tuple[object, list[str]]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        return run(), [str(w.message).split(" is ")[0] for w in caught if w.category is AmbiguousSliceWarning]
ok = 1
getattr(__suga__.atoms, "made_elsewhere")  # as if another module had written this atom
made_elsewhere = 1
check("slice stays a slice, quietly", warned(lambda: letters[:n]), (["a", "b"], []))
check("slice named like an atom in this file warns", warned(lambda: letters[:ok]),
      (["a"], ["[:ok]"]))
check("slice named like an atom made elsewhere warns", warned(lambda: letters[:made_elsewhere])[1],
      ["[:made_elsewhere]"])
check("spelling the slice out is quiet", warned(lambda: letters[None:ok]), (["a"], []))
store = {}
store[:end] = "kept as a slice"
check("a slice key is still a slice key", list(store), [slice(None, 1)])
check("dict stays a dict", {"k":n}, {"k": 2})
check("lambda stays a lambda", (lambda:n)(), 2)
check("annotation stays an annotation", (lambda a:a)(3), 3)
check("atom as dict value", {"k": :v}["k"].__name__, "v")
check("parenthesised atom index", {:ok: 1}[(:ok)], 1)
tally = {:hit: 0}
tally[(:hit)] += 1
check("atom index as an assignment target", tally, {:hit: 1})
grid = {(1, :hit): "x"}
check("atom inside a tuple index", grid[1, (:hit)], "x")
check("conditional", (:a if n else :b).__name__, "a")

# --- odd shapes ------------------------------------------------------------
check("unicode name", :héllo.__name__, "héllo")
check("underscore name", :_private.__name__, "_private")
check("digits after first char", :v2.__name__, "v2")
check("adjacent atoms", (:a,:b), (:a, :b))
check("atom then dot", :ok.__name__.upper(), "OK")
check("atom in set", :ok in {:ok, :err}, True)
check("atom in comprehension", [a.__name__ for a in (:x, :y)], ["x", "y"])
check("atom in lambda", (lambda: :late)().__name__, "late")
check("keyword name", :if.__name__, "if")
def shadowed(atoms: object) -> object: return :ok
check("a variable named atoms does not capture atoms", shadowed("not the namespace"), :ok)
check("made by name at runtime", getattr(__suga__.atoms, "my-atom"), getattr(__suga__.atoms, "my-atom"))
check("made by name at runtime is the written atom", getattr(__suga__.atoms, "ok"), :ok)

# --- match -----------------------------------------------------------------
@dataclass(frozen=True)
class Result:
    status: object
    value: int = 0

def route(msg: object) -> str:
    match msg:
        case :ok:                          return "value"
        case [:ok, v]:                     return f"seq {v}"
        case {"status": :ok, "n": n}:      return f"map {n}"
        case Result(status=:ok, value=v):  return f"class {v}"
        case :retry | :again:              return "or"
        case :error if False:              return "guarded-out"
        case :error:                       return "error"
        case _:                            return "other"

check("value pattern", route(:ok), "value")
check("sequence pattern", route([:ok, 3]), "seq 3")
check("mapping pattern", route({"status": :ok, "n": 4}), "map 4")
check("class pattern", route(Result(:ok, 5)), "class 5")
check("or pattern 1", route(:retry), "or")
check("or pattern 2", route(:again), "or")
check("guard falls through", route(:error), "error")
check("no false positive", route(:unknown), "other")
check("string does not match atom", route("ok"), "other")

# --- identity / equality semantics ------------------------------------------
check("identity", :ok is :ok, True)
check("distinct", :ok is :err, False)
check("hash stable", hash(:ok) == hash(:ok), True)
check("repr", repr(:ok), "\x3aok")

# --- line numbers survive the rewrite -------------------------------------------
import inspect
LINENO_OF_THIS_CHECK = 110  # the codec must not insert or remove lines
check("lineno preserved", inspect.currentframe().f_lineno, LINENO_OF_THIS_CHECK)

def test_all() -> None:
    assert failures == []
