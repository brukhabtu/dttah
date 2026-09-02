# coding: atoms
"""Runs under pytest; the file itself uses the codec, so this is an end-to-end test."""
"""Stress test. A '$' here in the docstring must stay a '$'."""
import re
from dataclasses import dataclass

failures = []
def check(label, got, want):
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")

# --- literals the codec must not touch -------------------------------------
check("plain string", "$ok", "\x24ok")
check("f-string literal part", f"cost: $5", "cost: \x245")
check("f-string expression part", f"{$ok!r} and {$ok.__name__}", "$ok and ok")
check("raw string", r"$\d+", "\x24\\d+")
check("bytes", b"$ok", bytes([0x24]) + b"ok")
check("triple-quoted", """a
$b
c""", "a\n\x24b\nc")
check("regex with $", re.match(r"ok$", "ok") is not None, True)  # $ is end-of-line here
x = 1  # a comment with $dollar in it

# --- odd shapes ------------------------------------------------------------
check("unicode name", $héllo.__name__, "héllo")
check("underscore name", $_private.__name__, "_private")
check("digits after first char", $v2.__name__, "v2")
check("adjacent atoms", ($a,$b), ($a, $b))
check("atom then dot", $ok.__name__.upper(), "OK")
check("atom in dict key", {$ok: 1}[$ok], 1)
check("atom in set", $ok in {$ok, $err}, True)
check("atom in comprehension", [a.__name__ for a in ($x, $y)], ["x", "y"])
check("atom in lambda", (lambda: $late)().__name__, "late")
check("keyword name", $if.__name__, "if")

# --- match -----------------------------------------------------------------
@dataclass(frozen=True)
class Result:
    status: object
    value: int = 0

def route(msg):
    match msg:
        case $ok:                          return "value"
        case [$ok, v]:                     return f"seq {v}"
        case {"status": $ok, "n": n}:      return f"map {n}"
        case Result(status=$ok, value=v):  return f"class {v}"
        case $retry | $again:              return "or"
        case $error if False:              return "guarded-out"
        case $error:                       return "error"
        case _:                            return "other"

check("value pattern", route($ok), "value")
check("sequence pattern", route([$ok, 3]), "seq 3")
check("mapping pattern", route({"status": $ok, "n": 4}), "map 4")
check("class pattern", route(Result($ok, 5)), "class 5")
check("or pattern 1", route($retry), "or")
check("or pattern 2", route($again), "or")
check("guard falls through", route($error), "error")
check("no false positive", route($unknown), "other")
check("string does not match atom", route("ok"), "other")

# --- identity / equality semantics ------------------------------------------
check("identity", $ok is $ok, True)
check("distinct", $ok is $err, False)
check("hash stable", hash($ok) == hash($ok), True)
check("repr", repr($ok), "\x24ok")

# --- line numbers survive the rewrite -------------------------------------------
import inspect
LINENO_OF_THIS_CHECK = 72  # the codec must not insert or remove lines
check("lineno preserved", inspect.currentframe().f_lineno, LINENO_OF_THIS_CHECK)

def test_all():
    assert failures == []
