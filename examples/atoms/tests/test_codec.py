"""Unit tests for the transform itself: plain Python, no codec needed to read this file."""

import ast
import copy
import pickle
import re
import sys

import pytest

from atoms import CODEC
from atoms._codec import transform

ATOMS = [
    ("x = :ok\n", "x = __suga__.atoms.ok\n"),
    ("x = (:ok, v)\n", "x = (__suga__.atoms.ok, v)\n"),
    ("x = [:ok, :err]\n", "x = [__suga__.atoms.ok, __suga__.atoms.err]\n"),
    ("x = {:ok: 1, 'k': :v}\n", "x = {__suga__.atoms.ok: 1, 'k': __suga__.atoms.v}\n"),
    ("x = {:a,:b}\n", "x = {__suga__.atoms.a,__suga__.atoms.b}\n"),
    ("f(a, :ok, key=:v)\n", "f(a, __suga__.atoms.ok, key=__suga__.atoms.v)\n"),
    ("return :ok\n", "return __suga__.atoms.ok\n"),
    ("x = 1, :ok\n", "x = 1, __suga__.atoms.ok\n"),
    ("y = :a if c else :b\n", "y = __suga__.atoms.a if c else __suga__.atoms.b\n"),
    (
        "if x is :ok and y is not :err: pass\n",
        "if x is __suga__.atoms.ok and y is not __suga__.atoms.err: pass\n",
    ),
    ("x in [:a]\n", "x in [__suga__.atoms.a]\n"),
    ("x == :ok or x != :err\n", "x == __suga__.atoms.ok or x != __suga__.atoms.err\n"),
    ("for s in :a, :b: pass\n", "for s in __suga__.atoms.a, __suga__.atoms.b: pass\n"),
    ("f = lambda: :ok\n", "f = lambda: __suga__.atoms.ok\n"),
    ("f = lambda x=:a: x\n", "f = lambda x=__suga__.atoms.a: x\n"),
    ("d[(:ok)]\n", "d[(__suga__.atoms.ok)]\n"),
    ("d[f(:ok)]\n", "d[f(__suga__.atoms.ok)]\n"),
    ("x: object = :ok\n", "x: object = __suga__.atoms.ok\n"),
    (":ok.__name__\n", "__suga__.atoms.ok.__name__\n"),
    ("x = :if\n", 'x = getattr(__suga__.atoms, "if")\n'),
    ("x = (\n    :ok,\n)\n", "x = (\n    __suga__.atoms.ok,\n)\n"),
    ('f"{(:ok)!r} {x:>10}"\n', 'f"{(__suga__.atoms.ok)!r} {x:>10}"\n'),
    ("a = 1; :ok\n", "a = 1; __suga__.atoms.ok\n"),
    ("match :ok:\n    case _: pass\n", "match __suga__.atoms.ok:\n    case _: pass\n"),
    ("match :ok, v:\n    case _: pass\n", "match __suga__.atoms.ok, v:\n    case _: pass\n"),
    ("match v, :ok:\n    case _: pass\n", "match v, __suga__.atoms.ok:\n    case _: pass\n"),
    ("match [:ok, v]:\n    case _: pass\n", "match [__suga__.atoms.ok, v]:\n    case _: pass\n"),
    ("match v:\n    case :ok: pass\n", "match v:\n    case __suga__.atoms.ok: pass\n"),
    (
        "match v:\n    case :ok | :err: pass\n",
        "match v:\n    case __suga__.atoms.ok | __suga__.atoms.err: pass\n",
    ),
    ("match v:\n    case :ok, v: pass\n", "match v:\n    case __suga__.atoms.ok, v: pass\n"),
    ("match v:\n    case v, :ok: pass\n", "match v:\n    case v, __suga__.atoms.ok: pass\n"),
    ("match v:\n    case [:ok, v]: pass\n", "match v:\n    case [__suga__.atoms.ok, v]: pass\n"),
    ("match v:\n    case {'s': :ok}: pass\n", "match v:\n    case {'s': __suga__.atoms.ok}: pass\n"),
    (
        "match v:\n    case R(status=:ok): pass\n",
        "match v:\n    case R(status=__suga__.atoms.ok): pass\n",
    ),
    ("match v:\n    case [:ok]: x = 1\n", "match v:\n    case [__suga__.atoms.ok]: x = 1\n"),
    (
        "match v:\n    # why\n\n    case :ok:\n        pass\n    case v, :err: pass\n",
        "match v:\n    # why\n\n    case __suga__.atoms.ok:\n        pass\n    case v, __suga__.atoms.err: pass\n",
    ),
    ("for x in a, :ok: pass\n", "for x in a, __suga__.atoms.ok: pass\n"),
    ("if x:\n    pass\nelif a, :ok: pass\n", "if x:\n    pass\nelif a, __suga__.atoms.ok: pass\n"),
    ("for x in a, :ok:\n    pass\n", "for x in a, __suga__.atoms.ok:\n    pass\n"),
    ("match v:\n    case :err if g: pass\n", "match v:\n    case __suga__.atoms.err if g: pass\n"),
]

# Legal Python with a colon directly before a name. None of it may change.
PYTHON = [
    "x:int = 1\n",
    "def f(a:int, b:str='x') -> None:pass\n",
    "d = {k:v, 'a':b, 1:c, (1, 2):e, None:g}\n",
    "n = 1\na[:n]; a[1:n]; a[i:j:k]; a[::s]; a[:, :n]; a[x, :n]; a[f(x):n]\n",
    "n = 1\na[0][:n]; f()[:n]; 'abc'[:n]; {}[:n]; None[:n]\n",
    "f = lambda:x\n",
    "f = lambda a:a\n",
    "f = lambda a,:a\n",
    "f = lambda *a, **k:a\n",
    "f = lambda a=None:a\n",
    "g(lambda:x, lambda a,:a)\n",
    "if x:pass\nelse:pass\n",
    "if x:pass\nelif y:pass\n",
    "try:f()\nexcept:pass\nfinally:g()\n",
    "try:f()\nexcept E:pass\nelse:g()\n",
    "while True:break\n",
    "for x in a,:pass\n",
    "for x in y:pass\nelse:pass\n",
    "with a as b:pass\n",
    "class A:x = 1\n",
    "class A[T:int]:pass\n",
    "def f[T:int](a:T) -> T:return a\n",
    "match p:\n    case _:pass\n",
    "match p:\n    case [a, b]:pass\n",
    "match p:\n    case a,:pass\n",
    "match p:\n    case None:pass\n",
    "case:int = 1\n",
    "n = 1\ncase [:n] = x\n",
    "match :int = 1\n",
    "match :int\n",
    "n = 1\ncase [:n]: x = 1\n",
    "for x in a,:y: int = 1\n",
    "for x in a,:f = lambda: 1\n",
    "for x in a,:f = 1; y: int = 2\n",
    "for x in a,:f = (lambda: 1,\n    2)\n",
    "match p:\n    case a,:f = lambda: 1\n",
    "match p:\n    case a,:y: int = 1\n",
    "for x in a,:f = {1: 2}\n",
    "if p:\n    case = [0]\n    case [:n] = x\n",
    "n = 1\ncase[:n] = x\n",
    "match:int = 1\n",
    "n = 1\nmatch[:n] = x\n",
    "match = re.match(p, s)\nif match:pass\n",
    "x = {match:n}\n",
    "y = (x:=a)\n",
    'n = 1\nf"{x:d} {x:>{w}} {x!r:s} {d[:n]}"\n',
    "s = ':ok'  # :ok\n",
    'n = 1\nprint(f"{a[:n]=} {a[:n]}")\n',
    'for x in f";",:pass\n',
    "x = {\n    'a'\n    :b\n}\n",
    "x = y if c else lambda:z\n",
    "print(a, sep=':')\n",
]


GUARD = re.compile(r'__suga__\.atoms\.__bound__\((\w+), "\1", (?:True|False)\)')


@pytest.mark.parametrize(("src", "want"), ATOMS)
def test_atom_is_rewritten(src: str, want: str) -> None:
    assert transform(src) == want


@pytest.mark.parametrize("src", PYTHON)
def test_legal_python_keeps_its_meaning(src: str) -> None:
    ast.parse(src)  # the claim is about legal Python: the fixture has to be some
    out = transform(src)
    ast.parse(out)
    # The only change allowed is the guard around a slice bound, which returns it unchanged.
    assert GUARD.sub(r"\1", out) == src


@pytest.mark.parametrize(
    ("src", "want"),
    [
        ("n = 2\na[:n]\n", 'n = 2\na[:__suga__.atoms.__bound__(n, "n", False)]\n'),
        ("a[:n]\n", 'a[:__suga__.atoms.__bound__(n, "n", False)]\n'),
        (
            "ok = 3\nx = :ok\nd[:ok] = 1\n",
            'ok = 3\nx = __suga__.atoms.ok\nd[:__suga__.atoms.__bound__(ok, "ok", True)] = 1\n',
        ),
        (
            "x = :done\nd[:ok] += 1\n",
            'x = __suga__.atoms.done\nd[:__suga__.atoms.__bound__(ok, "ok", False)] += 1\n',
        ),
        (
            "def f(d, ok):\n    return d[:ok]\n",
            'def f(d, ok):\n    return d[:__suga__.atoms.__bound__(ok, "ok", False)]\n',
        ),
        ("g[x, :ok]\n", 'g[x, :__suga__.atoms.__bound__(ok, "ok", False)]\n'),
        (
            "g[:a, :b]\n",
            'g[:__suga__.atoms.__bound__(a, "a", False), :__suga__.atoms.__bound__(b, "b", False)]\n',
        ),
        ("x = 5km\nd[:ok]\n", 'x = 5km\nd[:__suga__.atoms.__bound__(ok, "ok", False)]\n'),
        ("d[:héllo]\n", 'd[:__suga__.atoms.__bound__(héllo, "héllo", False)]\n'),
    ],
)
def test_slice_that_reads_like_an_atom_stays_a_slice_and_is_guarded(src: str, want: str) -> None:
    assert transform(src) == want


@pytest.mark.parametrize(
    "src",
    [
        "a[:n:2]; a[1:n]; a[: n]; a[None:n]; a[::n]; a[:n + 1]; a[:n.x]\n",  # plainly slices
        "a[:None]\n",
        "d[:if]\n",
    ],
)
def test_other_slices_are_not_touched(src: str) -> None:
    assert transform(src) == src


@pytest.mark.parametrize(
    "src",
    [
        'f"{:ok}"\n',  # an empty expression with format spec `ok`
        "x = : ok\n",
        "x = :1\n",
        "x = :__name__\n",  # the namespace module's own attribute
        "class A:\n    x = :__private\n",  # Python would mangle it to _A__private
        "d[:__x]\n",
        "x = ':ok\n",
    ],
)
def test_not_an_atom(src: str) -> None:
    assert transform(src) == src


def test_sniff_finds_every_atom_and_passes_code_without_a_colon() -> None:
    assert all(re.search(CODEC.sniff, src.encode()) for src, _ in ATOMS)
    assert re.search(CODEC.sniff, b"x = 1\nprint('hello')\n") is None


def test_rewritten_code_reads_the_table_through_the_builtin() -> None:
    from atoms import __suga__ as table

    assert eval(transform("(:ok, :if)")) == (table.ok, getattr(table, "if"))


def test_transform_keeps_line_count() -> None:
    src = "# coding: atoms\n\n\ndef f():\n    return :x\n"
    assert transform(src).count("\n") == src.count("\n")


def test_identity_survives_copy_and_pickle() -> None:
    from atoms import __suga__ as table

    a = table.ok
    assert copy.deepcopy(a) is a
    assert pickle.loads(pickle.dumps(a)) is a
    assert a.__name__ == "ok" and repr(a) == ":ok"


def test_creating_one_atom_from_many_threads_gives_one_object() -> None:
    """Race sixteen threads to create the same atoms.

    A check-then-assign namespace fails this dozens of times per run on a GIL build: the
    switch interval is shortened and the threads released together to make the window wide.
    """
    import sys
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from atoms import __suga__ as table

    threads, names = 16, 200
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        for attempt in range(20):
            barrier = threading.Barrier(threads)

            def grab(
                _: int, attempt: int = attempt, barrier: threading.Barrier = barrier
            ) -> list[int]:
                barrier.wait()
                return [id(getattr(table, f"raced_{attempt}_{n}")) for n in range(names)]

            with ThreadPoolExecutor(threads) as pool:
                got = list(pool.map(grab, range(threads)))
            assert all(len({ids[n] for ids in got}) == 1 for n in range(names))
    finally:
        sys.setswitchinterval(interval)


@pytest.mark.skipif(sys._is_gil_enabled(), reason="atoms are only made immortal without the GIL")
def test_atoms_are_immortal_on_a_free_threaded_build() -> None:
    from atoms import __suga__ as table

    assert sys._is_immortal(table.made_for_the_immortality_test)


@pytest.mark.skipif(not sys._is_gil_enabled(), reason="with the GIL atoms are left as they are")
def test_atoms_are_ordinary_objects_with_the_gil() -> None:
    from atoms import __suga__ as table
    from atoms import _atom

    assert not sys._is_immortal(table.made_for_the_immortality_test)
    assert _atom._set_immortal is False


# Names the code that makes atoms itself relies on, plus this package's own.
SHADOWING = ["sentinel", "globals", "getattr", "callable", "vars", "sys", "warnings", "ctypes",
             "make", "bound", "TABLE", "AttributeError", "repr", "name", "builtins"]  # fmt: skip


@pytest.mark.parametrize("name", SHADOWING)
def test_an_atom_named_after_something_the_code_uses_is_just_an_atom(name: str) -> None:
    from atoms import __suga__ as table

    atom = getattr(table, name)
    assert (type(atom), repr(atom)) == (sentinel, f":{name}")
    assert pickle.loads(pickle.dumps(atom)) is atom
    later = getattr(table, f"made_after_{name}")  # creation still works afterwards
    assert repr(later) == f":made_after_{name}"
    assert table.__bound__(3, "never_an_atom_name", False) == 3
