"""Comment-free mode: unit tests for the decisions, then the real thing in a subprocess.

The subprocess tests build a throwaway project on disk and run a fresh interpreter over it,
because the behaviour under test is what happens at import time in a process that has never
seen the files. None of the files written here carry a `# coding:` line.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from dttah._auto import codecs_for, codecs_under
from dttah._pytest_plugin import declared_codecs

DECLARED = {"atoms": frozenset({"demo", "ns.inner"})}


@pytest.mark.parametrize(
    ("module", "want"),
    [
        ("demo", ("atoms",)),
        ("demo.sub.mod", ("atoms",)),
        ("demolition", ()),
        ("ns", ()),
        ("ns.inner.mod", ("atoms",)),
        ("other", ()),
    ],
)
def test_codecs_for(module: str, want: tuple[str, ...]) -> None:
    assert codecs_for(module, DECLARED) == want


ROOTS = (("/proj/", ("atoms",)),)


@pytest.mark.parametrize(
    ("path", "want"),
    [
        ("/proj/tests/helper.py", ("atoms",)),
        ("/proj/.venv/lib/site-packages/dep.py", ()),
        ("/project/helper.py", ()),
        ("/elsewhere/helper.py", ()),
    ],
)
def test_codecs_under(path: str, want: tuple[str, ...]) -> None:
    assert codecs_under(path, ROOTS, "/proj/.venv/") == want


@pytest.mark.parametrize(
    ("pyproject", "want"),
    [
        ({"project": {"entry-points": {"dttah.atoms": {"demo": "demo"}}}}, ("atoms",)),
        ({"project": {"entry-points": {"dttah.nonesuch": {"demo": "demo"}}}}, ()),
        ({"project": {"name": "demo"}}, ()),
        ({}, ()),
    ],
)
def test_declared_codecs(pyproject: dict[str, object], want: tuple[str, ...]) -> None:
    assert declared_codecs(pyproject) == want


def _run(cwd: Path, *args: str, bytecode: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=cwd,
        env={"PYTHONPATH": str(cwd)} | ({} if bytecode else {"PYTHONDONTWRITEBYTECODE": "1"}),
        capture_output=True,
        text=True,
        check=False,
    )


def _package(root: Path, name: str, *, declared: bool) -> None:
    (root / name).mkdir()
    (root / name / "__init__.py").write_text("STATUS = :ok\n")
    (root / name / "__main__.py").write_text(
        f"from {name} import STATUS\nprint(STATUS is :ok, repr(:ok))\n"
    )
    if declared:
        meta = root / f"{name}-0.dist-info"
        meta.mkdir()
        (meta / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 0\n")
        (meta / "entry_points.txt").write_text(f"[dttah.atoms]\n{name} = {name}\n")


def test_declared_package_runs_without_a_coding_line(tmp_path: Path) -> None:
    _package(tmp_path, "demo", declared=True)
    result = _run(tmp_path, "-m", "demo")
    assert (result.returncode, result.stdout) == (0, "True :ok\n"), result.stderr


def test_undeclared_package_is_still_a_syntax_error(tmp_path: Path) -> None:
    _package(tmp_path, "demo", declared=True)
    _package(tmp_path, "other", declared=False)
    result = _run(tmp_path, "-c", "import other")
    assert result.returncode != 0
    assert "SyntaxError" in result.stderr


def test_atom_index_in_a_declared_package(tmp_path: Path) -> None:
    _package(tmp_path, "demo", declared=True)
    (tmp_path / "demo" / "counts.py").write_text(
        "counts = {:ok: 0}\n\ndef bump():\n    counts[(:ok)] += 1\n    return counts\n"
    )
    result = _run(tmp_path, "-c", "import demo.counts; print(demo.counts.bump())")
    assert (result.returncode, result.stdout) == (0, "{:ok: 1}\n"), result.stderr


def test_two_codecs_on_one_package(tmp_path: Path) -> None:
    (tmp_path / "lab").mkdir()
    (tmp_path / "lab" / "__init__.py").write_text("")
    (tmp_path / "lab" / "__main__.py").write_text(
        "laps = {:fast: 400m}\nprint(:pace, 3km / 1500m, 100m / 10s, laps[(:fast)])\n"
    )
    meta = tmp_path / "lab-0.dist-info"
    meta.mkdir()
    (meta / "METADATA").write_text("Metadata-Version: 2.1\nName: lab\nVersion: 0\n")
    (meta / "entry_points.txt").write_text("[dttah.atoms]\nlab = lab\n\n[dttah.units]\nlab = lab\n")
    result = _run(tmp_path, "-m", "lab")
    assert (result.returncode, result.stdout) == (0, ":pace 2.0 10.0 m/s 400 m\n"), result.stderr


def test_pytest_files_run_without_a_coding_line(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0"\n\n'
        '[project.entry-points."dttah.atoms"]\ndemo = "demo"\n'
    )
    (tmp_path / "conftest.py").write_text("FROM_CONFTEST = :conf\n")
    (tmp_path / "helper.py").write_text("FROM_HELPER = :helped\n")
    (tmp_path / "test_demo.py").write_text(
        "from conftest import FROM_CONFTEST\nfrom helper import FROM_HELPER\n\n"
        "def test_helper():\n    assert FROM_HELPER is :helped\n\n"
        "def test_same():\n    assert FROM_CONFTEST is :conf\n\n"
        "def test_count():\n    assert [:ok].count(:err) == 1\n"
    )
    # Twice with bytecode on: the first run makes pytest write its cache, the second reads it.
    for _ in range(2):
        result = _run(tmp_path, "-m", "pytest", "-q", "-p", "no:cacheprovider", bytecode=True)
        assert "1 failed, 2 passed" in result.stdout, result.stdout + result.stderr
    assert list(tmp_path.glob("__pycache__/test_demo*pytest*.pyc"))
    # pytest's assertion rewriting still ran: the failure shows the computed value, which a
    # plain `assert` could not.
    assert "assert 0 == 1" in result.stdout
