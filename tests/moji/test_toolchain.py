"""Adapter test: moji against the real Mojo toolchain. Skipped when `mojo` is not on PATH.

This is the one test that keeps the version canary honest and proves the compile path end to
end. It is deliberately small; conformance lives in the moji suite outside this repo.
"""

import shutil

import pytest

from dttah import moji

pytestmark = pytest.mark.skipif(shutil.which("mojo") is None, reason="Mojo toolchain not installed")


@moji.jit
def tri(n: int) -> int:
    s = 0
    for i in range(n):
        s += i
    return s


def test_kernel_compiles_and_agrees_with_python() -> None:
    assert tri(10) == 45
    assert moji.verify(tri, 12345) == (True, "ok")


def test_second_signature_specialises_without_recompiling_the_first() -> None:
    tri(5)
    assert "1 specialization" in moji.explain(tri)
