"""Unit tests for the transform itself: plain Python, no codec needed to read this file."""

import ast
import copy
import pickle
import re
import sys

import pytest

from dttah.atoms._codec import transform

ATOMS = [
    ("x = :ok\n", "x = __atoms__.ok\n"),
    ("x = (:ok, v)\n", "x = (__atoms__.ok, v)\n"),
    ("x = [:ok, :err]\n", "x = [__atoms__.ok, __atoms__.err]\n"),
    ("x = {:ok: 1, 'k': :v}\n", "x = {__atoms__.ok: 1, 'k': __atoms__.v}\n"),
    ("x = {:a,:b}\n", "x = {__atoms__.a,__atoms__.b}\n"),
    ("f(a, :ok, key=:v)\n", "f(a, __atoms__.ok, key=__atoms__.v)\n"),
    ("return :ok\n", "return __atoms__.ok\n"),
    ("x = 1, :ok\n", "x = 1, __atoms__.ok\n"),
    ("y = :a if c else :b\n", "y = __atoms__.a if c else __atoms__.b\n"),
    (
        "if x is :ok and y is not :err: pass\n",
        "if x is __atoms__.ok and y is not __atoms__.err: pass\n",
    ),
    ("x in [:a]\n", "x in [__atoms__.a]\n"),
    ("x == :ok or x != :err\n", "x == __atoms__.ok or x != __atoms__.err\n"),
    ("for s in :a, :b: pass\n", "for s in __atoms__.a, __atoms__.b: pass\n"),
    ("f = lambda: :ok\n", "f = lambda: __atoms__.ok\n"),
    ("f = lambda x=:a: x\n", "f = lambda x=__atoms__.a: x\n"),
    ("d[(:ok)]\n", "d[(__atoms__.ok)]\n"),
    ("d[f(:ok)]\n", "d[f(__atoms__.ok)]\n"),
    ("x: object = :ok\n", "x: object = __atoms__.ok\n"),
    (":ok.__name__\n", "__atoms__.ok.__name__\n"),
    ("x = :if\n", 'x = getattr(__atoms__, "if")\n'),
    ("x = (\n    :ok,\n)\n", "x = (\n    __atoms__.ok,\n)\n"),
    ('f"{(:ok)!r} {x:>10}"\n', 'f"{(__atoms__.ok)!r} {x:>10}"\n'),
    ("a = 1; :ok\n", "a = 1; __atoms__.ok\n"),
    ("match :ok:\n    case _: pass\n", "match __atoms__.ok:\n    case _: pass\n"),
    ("match :ok, v:\n    case _: pass\n", "match __atoms__.ok, v:\n    case _: pass\n"),
    ("match v, :ok:\n    case _: pass\n", "match v, __atoms__.ok:\n    case _: pass\n"),
    ("match [:ok, v]:\n    case _: pass\n", "match [__atoms__.ok, v]:\n    case _: pass\n"),
    ("match v:\n    case :ok: pass\n", "match v:\n    case __atoms__.ok: pass\n"),
    (
        "match v:\n    case :ok | :err: pass\n",
        "match v:\n    case __atoms__.ok | __atoms__.err: pass\n",
    ),
    ("match v:\n    case :ok, v: pass\n", "match v:\n    case __atoms__.ok, v: pass\n"),
    ("match v:\n    case v, :ok: pass\n", "match v:\n    case v, __atoms__.ok: pass\n"),
    ("match v:\n    case [:ok, v]: pass\n", "match v:\n    case [__atoms__.ok, v]: pass\n"),
    ("match v:\n    case {'s': :ok}: pass\n", "match v:\n    case {'s': __atoms__.ok}: pass\n"),
    (
        "match v:\n    case R(status=:ok): pass\n",
        "match v:\n    case R(status=__atoms__.ok): pass\n",
    ),
    ("match v:\n    case [:ok]: x = 1\n", "match v:\n    case [__atoms__.ok]: x = 1\n"),
    (
        "match v:\n    # why\n\n    case :ok:\n        pass\n    case v, :err: pass\n",
        "match v:\n    # why\n\n    case __atoms__.ok:\n        pass\n    case v, __atoms__.err: pass\n",
    ),
    ("for x in a, :ok: pass\n", "for x in a, __atoms__.ok: pass\n"),
    ("if x:\n    pass\nelif a, :ok: pass\n", "if x:\n    pass\nelif a, __atoms__.ok: pass\n"),
    ("for x in a, :ok:\n    pass\n", "for x in a, __atoms__.ok:\n    pass\n"),
    ("match v:\n    case :err if g: pass\n", "match v:\n    case __atoms__.err if g: pass\n"),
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


GUARD = re.compile(r'__atoms__\.__bound__\((\w+), "\1", (?:True|False)\)')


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
        ("n = 2\na[:n]\n", 'n = 2\na[:__atoms__.__bound__(n, "n", False)]\n'),
        ("a[:n]\n", 'a[:__atoms__.__bound__(n, "n", False)]\n'),
        (
            "ok = 3\nx = :ok\nd[:ok] = 1\n",
            'ok = 3\nx = __atoms__.ok\nd[:__atoms__.__bound__(ok, "ok", True)] = 1\n',
        ),
        (
            "x = :done\nd[:ok] += 1\n",
            'x = __atoms__.done\nd[:__atoms__.__bound__(ok, "ok", False)] += 1\n',
        ),
        (
            "def f(d, ok):\n    return d[:ok]\n",
            'def f(d, ok):\n    return d[:__atoms__.__bound__(ok, "ok", False)]\n',
        ),
        ("g[x, :ok]\n", 'g[x, :__atoms__.__bound__(ok, "ok", False)]\n'),
        (
            "g[:a, :b]\n",
            'g[:__atoms__.__bound__(a, "a", False), :__atoms__.__bound__(b, "b", False)]\n',
        ),
        ("x = 5km\nd[:ok]\n", 'x = 5km\nd[:__atoms__.__bound__(ok, "ok", False)]\n'),
        ("d[:héllo]\n", 'd[:__atoms__.__bound__(héllo, "héllo", False)]\n'),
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


def test_transform_keeps_line_count() -> None:
    src = "# coding: atoms\n\n\ndef f():\n    return :x\n"
    assert transform(src).count("\n") == src.count("\n")


def test_identity_survives_copy_and_pickle() -> None:
    from dttah.atoms import _namespace

    a = _namespace.ok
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

    from dttah.atoms import _namespace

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
                return [id(getattr(_namespace, f"raced_{attempt}_{n}")) for n in range(names)]

            with ThreadPoolExecutor(threads) as pool:
                got = list(pool.map(grab, range(threads)))
            assert all(len({ids[n] for ids in got}) == 1 for n in range(names))
    finally:
        sys.setswitchinterval(interval)


@pytest.mark.skipif(sys._is_gil_enabled(), reason="atoms are only made immortal without the GIL")
def test_atoms_are_immortal_on_a_free_threaded_build() -> None:
    from dttah.atoms import _namespace

    assert sys._is_immortal(_namespace.made_for_the_immortality_test)


@pytest.mark.skipif(not sys._is_gil_enabled(), reason="with the GIL atoms are left as they are")
def test_atoms_are_ordinary_objects_with_the_gil() -> None:
    from dttah.atoms import _atom, _namespace

    assert not sys._is_immortal(_namespace.made_for_the_immortality_test)
    assert _atom._set_immortal is False


# Names the code that makes atoms itself relies on, plus this package's own.
SHADOWING = ["sentinel", "globals", "getattr", "callable", "vars", "sys", "warnings", "ctypes",
             "make", "bound", "TABLE", "AttributeError", "repr", "name", "builtins"]  # fmt: skip


@pytest.mark.parametrize("name", SHADOWING)
def test_an_atom_named_after_something_the_code_uses_is_just_an_atom(name: str) -> None:
    from dttah.atoms import _namespace

    atom = getattr(_namespace, name)
    assert (type(atom), repr(atom)) == (sentinel, f":{name}")
    assert pickle.loads(pickle.dumps(atom)) is atom
    later = getattr(_namespace, f"made_after_{name}")  # creation still works afterwards
    assert repr(later) == f":made_after_{name}"
    assert _namespace.__bound__(3, "never_an_atom_name", False) == 3
