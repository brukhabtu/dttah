"""Unit tests for the framework's contract with its plugins."""

import importlib
import re

import pytest

from dttah.suga_suga import CODECS, PLUGINS, Codec, PluginError
from dttah.suga_suga._auto import clashes, combined


def test_every_plugin_supplies_one_codec_under_its_own_name() -> None:
    supplied = [importlib.import_module(plugin).CODEC for plugin in PLUGINS]
    assert all(type(codec) is Codec for codec in supplied)
    assert list(CODECS) == [codec.name for codec in supplied]
    assert len(CODECS) == len(PLUGINS)


@pytest.mark.parametrize("codec", CODECS.values(), ids=list(CODECS))
def test_codec_names_a_module_with_a_transform(codec: Codec) -> None:
    assert callable(importlib.import_module(codec.transform).transform)


@pytest.mark.parametrize("codec", CODECS.values(), ids=list(CODECS))
def test_transform_leaves_text_without_the_syntax_alone(codec: Codec) -> None:
    text = "x = 1\nprint('hello')\n"
    assert importlib.import_module(codec.transform).transform(text) == text


@pytest.mark.parametrize("codec", CODECS.values(), ids=list(CODECS))
def test_sniff_is_a_bytes_regex(codec: Codec) -> None:
    assert re.compile(codec.sniff).search(b"x = 1\n") is None


@pytest.mark.parametrize("codec", CODECS.values(), ids=list(CODECS))
def test_every_builtin_is_bound_to_its_module(codec: Codec) -> None:
    import builtins

    assert codec.builtins
    for name, module in codec.builtins.items():
        assert name.startswith("__") and name.endswith("__")
        assert getattr(builtins, name) is importlib.import_module(module)


def test_the_framework_names_no_plugin_outside_its_list() -> None:
    # The boundary this package exists for: what it knows about a syntax comes from CODEC.
    import pathlib

    import dttah.suga_suga

    for source in pathlib.Path(dttah.suga_suga.__file__).parent.glob("*.py"):
        code = "\n".join(
            line for line in source.read_text().splitlines() if not line.lstrip().startswith("#")
        )
        code = re.sub(r'"""(?s:.*?)"""', "", code)
        named = set(re.findall(r"dttah\.(atoms)\b", code))
        assert named <= ({"atoms"} if source.name == "_register.py" else set()), source.name


OWN = {"atoms": Codec("atoms", transform="dttah.atoms._codec", sniff=rb":")}


def _outside(name: str, **more: object) -> Codec:
    return Codec(name, transform="pkg._codec", sniff=rb"x", **more)  # type: ignore[arg-type]


def test_combined_keeps_dttahs_own_first_then_the_found_ones() -> None:
    found = [("b_pkg", _outside("beta")), ("a_pkg", _outside("alpha"))]
    assert list(combined(OWN, found)) == ["atoms", "beta", "alpha"]


@pytest.mark.parametrize(
    ("found", "message"),
    [
        ([("one", _outside("same")), ("two", _outside("same"))], "'same': one and two"),
        ([("imposter", _outside("atoms"))], "'atoms': dttah and imposter"),
        ([("pkg", _outside("plugins"))], "entry-point group plugins are found by"),
        ([("pkg", _outside("loud", builtins={"__loud__": "pkg"}))], "asks for the builtins"),
    ],
)
def test_combined_refuses(found: list[tuple[str, Codec]], message: str) -> None:
    with pytest.raises(PluginError, match=message):
        combined(OWN, found)


def test_clashes_names_each_spelling_two_codecs_claim() -> None:
    metres = _outside("metres", claims=("m", "km"))
    minutes = _outside("minutes", claims=("m", "h"))
    hours = _outside("hours", claims=("h",))
    assert clashes([metres, minutes, hours]) == (
        ("m", "metres", "minutes"),
        ("h", "minutes", "hours"),
    )
    assert clashes([metres, hours]) == ()
    assert clashes([OWN["atoms"], metres]) == ()
