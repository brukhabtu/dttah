"""pytest plugin: comment-free mode for the project under test.

The codecs come from the project's own pyproject.toml at pytest's rootdir: whatever
`dttah.<codec>` entry-point groups it declares. Two routes need them.

pytest compiles test files and conftest.py itself, in its assertion rewriter, and never asks
the import system's loader, so the loader patch in `dttah.suga_suga._register` cannot reach them. This
wraps the one function where pytest parses such a file and runs the codecs first; pytest still
rewrites the asserts.

Everything else a test imports does go through the loader, but a helper module next to the
tests belongs to no declared package. So the rootdir is registered with `dttah.suga_suga._auto` before
the first conftest.py loads.

`_rewrite_test` is private to pytest. If a release moves it, this warns and steps aside rather
than breaking pytest for every environment that has dttah installed.
"""

import functools
import importlib.util
import re
import tomllib
import warnings
from collections.abc import Callable
from pathlib import Path
from types import CodeType
from typing import Any

import pytest
from _pytest.assertion import rewrite as _pytest_rewrite

from dttah.suga_suga import _auto
from dttah.suga_suga._register import CODECS


def declared_codecs(pyproject: dict[str, Any]) -> tuple[str, ...]:
    """Return the codecs a parsed pyproject.toml declares entry points for."""
    groups = pyproject.get("project", {}).get("entry-points", {})
    return tuple(codec for codec in CODECS if _auto.GROUP_PREFIX + codec in groups)


@functools.cache
def _codecs_at(rootpath: Path) -> tuple[str, ...]:
    pyproject = rootpath / "pyproject.toml"
    if not pyproject.is_file():
        return ()
    return declared_codecs(tomllib.loads(pyproject.read_text(encoding="utf-8")))


type _RewriteTest = Callable[[Path, pytest.Config], tuple[Any, CodeType]]

_original: _RewriteTest | None = getattr(_pytest_rewrite, "_rewrite_test", None)


class _Transformed:
    """A test file's path, except that reading it gives the codecs' output.

    pytest's own `_rewrite_test` is handed this in place of the path, so the parsing, assert
    rewriting, compiling and return value are pytest's, in whatever release is installed.
    """

    def __init__(self, path: Path, data: bytes) -> None:
        self._path, self._data = path, data

    def read_bytes(self) -> bytes:
        return self._data

    def __fspath__(self) -> str:
        return str(self._path)

    def __str__(self) -> str:
        return str(self._path)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._path, name)


def _rewrite_test(fn: Path, config: pytest.Config) -> tuple[Any, CodeType]:
    assert _original is not None
    source = fn.read_bytes()
    # Only files of the project under test. pytest also compiles here the modules of every
    # installed plugin, dttah's own among them, and those are not the project's to rewrite.
    codecs = tuple(c for c in _auto.under(str(fn)) if re.search(CODECS[c].sniff, source))
    if not codecs:
        return _original(fn, config)
    text = _auto.apply(codecs, source)
    stamp, code = _original(_Transformed(fn, text.encode()), config)  # type: ignore[arg-type]
    # pytest caches on this stamp. Where it is a hash of the source, it must be the hash of the
    # file as it is on disk, or the cached bytecode would never be found valid again.
    return (importlib.util.source_hash(source) if isinstance(stamp, bytes) else stamp), code


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests(early_config: pytest.Config) -> None:
    """Register the project under test before any conftest.py can import a helper."""
    _auto.add_root(str(early_config.rootpath), _codecs_at(early_config.rootpath))


if _original is None:
    warnings.warn(
        "dttah: pytest no longer has _pytest.assertion.rewrite._rewrite_test, so test files "
        "cannot use dttah syntax without a `# coding:` line. Add the line, or pin pytest.",
        stacklevel=1,
    )
else:
    _pytest_rewrite._rewrite_test = _rewrite_test
