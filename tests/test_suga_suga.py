"""Unit tests for the framework's contract with its plugins."""

import builtins
import pathlib
import re
import sys
from collections.abc import Iterator
from types import ModuleType

import pytest

import dttah.suga_suga
from dttah.suga_suga import Codec, PluginError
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
    assert list(combined(found)) == ["beta", "alpha"]


@pytest.mark.parametrize(
    ("found", "message"),
    [
        ([("one", _codec("same")), ("two", _codec("same"))], "'same': one and two"),
        ([("pkg", _codec("plugins"))], "entry-point group plugins are found by"),
    ],
)
def test_combined_refuses(found: list[tuple[str, Codec]], message: str) -> None:
    with pytest.raises(PluginError, match=message):
        combined(found)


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


def test_a_codec_cannot_ask_for_a_builtin_of_its_own() -> None:
    with pytest.raises(TypeError):
        _codec("loud", builtins={"__loud__": "pkg"})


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
