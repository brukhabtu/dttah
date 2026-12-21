"""Unit tests for the framework's contract with its plugins."""

import builtins
import pathlib
import re
import sys
from collections.abc import Iterator
from types import ModuleType

import pytest

import dttah.suga_suga
from dttah.suga_suga import Codec, PluginError, bind
from dttah.suga_suga._auto import clashes, combined

NAMES: ModuleType = builtins.__suga__  # type: ignore[attr-defined]


def test_the_framework_names_no_plugin() -> None:
    # The boundary this package exists for: what it knows about a syntax comes from CODEC.
    for source in pathlib.Path(dttah.suga_suga.__file__).parent.glob("*.py"):
        code = "\n".join(
            line for line in source.read_text().splitlines() if not line.lstrip().startswith("#")
        )
        code = re.sub(r'"""(?s:.*?)"""', "", code)
        assert not re.findall(r"\b(atoms?|units?|quantit\w+)\b", code), source.name


def test_dttah_contains_no_plugin() -> None:
    package = pathlib.Path(dttah.suga_suga.__file__).parent.parent
    assert not [
        path for path in package.rglob("*.py") if re.search(r"^CODEC\b", path.read_text(), re.M)
    ]


def _codec(name: str, **more: object) -> Codec:
    return Codec(name, transform="pkg._codec", sniff=rb"x", **more)  # type: ignore[arg-type]


def test_combined_keeps_the_order_the_plugins_were_found_in() -> None:
    found = [("b_pkg", _codec("beta")), ("a_pkg", _codec("alpha"))]
    assert list(combined(found, {})) == ["beta", "alpha"]


@pytest.mark.parametrize(
    ("found", "message"),
    [
        ([("one", _codec("same")), ("two", _codec("same"))], "'same': one and two"),
        ([("pkg", _codec("plugins"))], "entry-point group plugins are found by"),
        (
            [("pkg", _codec("loud", builtins={"__loud__": "pkg.names"}))],
            "pkg declares the builtin '__loud__', but it is not bound to pkg.names",
        ),
        (
            [("pkg", _codec("quiet", builtins={"__quiet__": "pkg.names"}))],
            "pkg declares the builtin '__quiet__', but it is not bound to pkg.names",
        ),
        (
            [
                ("one", _codec("first", builtins={"__taken__": "one.names"})),
                ("two", _codec("second", builtins={"__taken__": "one.names"})),
            ],
            "one and two both declare the builtin '__taken__'",
        ),
    ],
)
def test_combined_refuses(found: list[tuple[str, Codec]], message: str) -> None:
    # As the interpreter stands: `__quiet__` belongs to another module, `__loud__` to nobody.
    bound = {"__quiet__": "elsewhere.names", "__taken__": "one.names"}
    with pytest.raises(PluginError, match=message):
        combined(found, bound)


def test_combined_accepts_a_builtin_that_is_bound_to_its_module() -> None:
    found = [("pkg", _codec("loud", builtins={"__loud__": "pkg.names"}))]
    assert list(combined(found, {"__loud__": "pkg.names"})) == ["loud"]


def test_clashes_names_each_spelling_two_codecs_claim() -> None:
    metres = _codec("metres", claims=("m", "km"))
    minutes = _codec("minutes", claims=("m", "h"))
    hours = _codec("hours", claims=("h",))
    assert clashes([metres, minutes, hours]) == (
        ("m", "metres", "minutes"),
        ("h", "minutes", "hours"),
    )
    assert clashes([metres, hours]) == ()
    assert clashes([_codec("plain"), metres]) == ()


@pytest.fixture
def plugin_names(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """Stand in for an installed `suga_test_plugin.__suga__`, and forget it afterwards."""
    package = ModuleType("suga_test_plugin")
    package.__path__ = []
    names = ModuleType("suga_test_plugin.__suga__")
    monkeypatch.setitem(sys.modules, "suga_test_plugin", package)
    monkeypatch.setitem(sys.modules, "suga_test_plugin.__suga__", names)
    monkeypatch.delattr(NAMES, "suga_test_plugin", raising=False)
    yield names
    vars(NAMES).pop("suga_test_plugin", None)


def test_the_builtin_is_a_module() -> None:
    # Not an instance of a class: see the note where it is made.
    assert type(NAMES) is ModuleType


def test_the_builtin_gives_a_plugins_names_module(plugin_names: ModuleType) -> None:
    assert NAMES.suga_test_plugin is plugin_names


def test_the_builtin_keeps_the_module_after_the_first_read(plugin_names: ModuleType) -> None:
    assert "suga_test_plugin" not in vars(NAMES)
    NAMES.suga_test_plugin  # noqa: B018
    assert vars(NAMES)["suga_test_plugin"] is plugin_names


def test_the_builtin_has_nothing_for_a_package_that_is_not_installed() -> None:
    assert not hasattr(NAMES, "suga_no_such_plugin")
    with pytest.raises(AttributeError, match=r"there is no module suga_no_such_plugin\.__suga__"):
        NAMES.suga_no_such_plugin  # noqa: B018


def test_the_builtin_has_nothing_for_a_package_without_the_module() -> None:
    with pytest.raises(AttributeError, match=r"there is no module json\.__suga__"):
        NAMES.json  # noqa: B018


@pytest.mark.parametrize("name", ["__wrapped__", "__path__", "__suga__"])
def test_the_builtin_imports_nothing_for_a_dunder_name(name: str) -> None:
    with pytest.raises(AttributeError):
        getattr(NAMES, name)


@pytest.fixture
def plugin_with_builtins(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[ModuleType, ModuleType]]:
    """Stand in for an installed plugin; give its package and the module it wants bound."""
    package = ModuleType("suga_test_binder")
    names = ModuleType("suga_test_binder.names")
    monkeypatch.setitem(sys.modules, "suga_test_binder", package)
    monkeypatch.setitem(sys.modules, "suga_test_binder.names", names)
    before = dict(vars(builtins))
    yield package, names
    for name in set(vars(builtins)) - set(before):
        delattr(builtins, name)


def test_bind_binds_each_builtin_a_plugin_declares(
    plugin_with_builtins: tuple[ModuleType, ModuleType],
) -> None:
    package, names = plugin_with_builtins
    vars(package)["CODEC"] = _codec(
        "binder", builtins={"__suga_test_binder__": "suga_test_binder.names"}
    )
    bind("suga_test_binder")
    assert builtins.__suga_test_binder__ is names  # type: ignore[attr-defined]
    bind("suga_test_binder")  # a second .pth line, or a second site directory, changes nothing


def test_bind_does_nothing_for_a_plugin_that_declares_no_builtins(
    plugin_with_builtins: tuple[ModuleType, ModuleType],
) -> None:
    package, _ = plugin_with_builtins
    vars(package)["CODEC"] = _codec("binder")
    before = set(vars(builtins))
    bind("suga_test_binder")
    assert set(vars(builtins)) == before


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("print", "is spelled __name__"),
        ("shout", "is spelled __name__"),
        ("__shout", "is spelled __name__"),
        ("____", "is spelled __name__"),
        ("__import__", "already bound to something else"),
        ("__suga__", "already bound to something else"),
    ],
)
def test_bind_refuses_a_name_it_should_not_take(
    plugin_with_builtins: tuple[ModuleType, ModuleType], name: str, message: str
) -> None:
    package, _ = plugin_with_builtins
    vars(package)["CODEC"] = _codec("binder", builtins={name: "suga_test_binder.names"})
    taken = getattr(builtins, name, None)
    with pytest.raises(ValueError, match=message):
        bind("suga_test_binder")
    assert getattr(builtins, name, None) is taken
