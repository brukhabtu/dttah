"""pytest plugin: comment-free mode for the project under test.

The codecs come from the project's own pyproject.toml at pytest's rootdir: whatever
`dttah.<codec>` entry-point groups it declares. Two routes need them.

pytest compiles test files and conftest.py itself, in its assertion rewriter, and never asks
the import system's loader, so the loader patch in `dttah._register` cannot reach them. This
wraps the one function where pytest parses such a file and runs the codecs first; pytest still
rewrites the asserts.

Everything else a test imports does go through the loader, but a helper module next to the
tests belongs to no declared package. So the rootdir is registered with `dttah._auto` before
the first conftest.py loads.

`_rewrite_test` is private to pytest. If a release moves it, this warns and steps aside rather
than breaking pytest for every environment that has dttah installed.
"""

import ast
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

from dttah import _auto
from dttah._codecs import CODECS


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


type _RewriteTest = Callable[[Path, pytest.Config], tuple[bytes, CodeType]]

_original: _RewriteTest | None = getattr(_pytest_rewrite, "_rewrite_test", None)


def _rewrite_test(fn: Path, config: pytest.Config) -> tuple[bytes, CodeType]:
    assert _original is not None
    source = fn.read_bytes()
    codecs = tuple(c for c in _codecs_at(config.rootpath) if re.search(CODECS[c][2], source))
    if not codecs:
        return _original(fn, config)
    text = _auto.apply(codecs, source)
    tree = ast.parse(text, filename=str(fn))
    _pytest_rewrite.rewrite_asserts(tree, text.encode(), str(fn), config)
    code = compile(tree, str(fn), "exec", dont_inherit=True)
    return importlib.util.source_hash(source), code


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
