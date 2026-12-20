"""Comment-free mode: unit tests for the decisions, then the real thing in a subprocess.

The subprocess tests build a throwaway project on disk and run a fresh interpreter over it,
because the behaviour under test is what happens at import time in a process that has never
seen the files. None of the files written here carry a `# coding:` line.
"""

import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from dttah.suga_suga._auto import codecs_for, codecs_under
from dttah.suga_suga._pytest_plugin import declared_codecs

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


# Directories stand in as (device, inode) pairs; each case lists a file's from nearest up.
FILESYSTEM, HOME, PROJECT, TESTS, VENV, SITE, USR = (
    (0, 1),
    (0, 2),
    (0, 3),
    (0, 4),
    (0, 5),
    (0, 6),
    (1, 1),
)
ROOTS = {PROJECT: ("atoms",)}
INSTALLED = frozenset({VENV, SITE, USR})


@pytest.mark.parametrize(
    ("ancestors", "want"),
    [
        ((PROJECT, HOME, FILESYSTEM), ("atoms",)),
        ((TESTS, PROJECT, HOME, FILESYSTEM), ("atoms",)),
        ((HOME, FILESYSTEM), ()),
        ((SITE, VENV, PROJECT, HOME, FILESYSTEM), ()),  # the environment sits in the project
        ((VENV, PROJECT, HOME, FILESYSTEM), ()),
        ((PROJECT, USR, FILESYSTEM), ("atoms",)),  # the project sits in the prefix
        ((), ()),
    ],
)
def test_codecs_under(ancestors: tuple[tuple[int, int], ...], want: tuple[str, ...]) -> None:
    assert codecs_under(ancestors, ROOTS, INSTALLED) == want


def test_codecs_under_a_root_that_is_also_the_prefix() -> None:
    # An environment made at the project's root: the root still counts, its packages do not.
    assert codecs_under((PROJECT, HOME), ROOTS, frozenset({PROJECT, SITE})) == ("atoms",)
    assert codecs_under((SITE, PROJECT, HOME), ROOTS, frozenset({PROJECT, SITE})) == ()


def test_codecs_under_nested_roots_gives_each_codec_once() -> None:
    roots = {PROJECT: ("atoms",), TESTS: ("units", "atoms")}
    assert codecs_under((TESTS, PROJECT, HOME), roots, INSTALLED) == ("units", "atoms")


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


def _project_with_a_helper(root: Path) -> None:
    """Write a project whose test imports `lib/helper.py`, a module of no declared package."""
    (root / "lib").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0"\n\n'
        '[project.entry-points."dttah.atoms"]\ndemo = "demo"\n'
    )
    (root / "lib" / "helper.py").write_text("FROM_HELPER = :helped\n")
    (root / "test_demo.py").write_text(
        "from helper import FROM_HELPER\n\ndef test_helper():\n    assert FROM_HELPER is :helped\n"
    )


def _pytest_with_helper_at(
    project: Path, lib: Path, python: str = sys.executable
) -> subprocess.CompletedProcess[str]:
    """Run pytest in `project`, importing the helper through the path `lib`."""
    return subprocess.run(
        [python, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=project,
        env={"PYTHONPATH": str(lib), "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_helper_reached_through_a_symlink_is_transformed(tmp_path: Path) -> None:
    project = tmp_path / "real"
    _project_with_a_helper(project)
    (tmp_path / "link").symlink_to(project, target_is_directory=True)
    result = _pytest_with_helper_at(project, tmp_path / "link" / "lib")
    assert "1 passed" in result.stdout, result.stdout + result.stderr


def test_helper_reached_by_another_letter_case_is_transformed(tmp_path: Path) -> None:
    project = tmp_path / "project"
    _project_with_a_helper(project)
    shouted = tmp_path / "PROJECT" / "lib"
    if not shouted.exists():
        pytest.skip("this filesystem tells PROJECT from project")
    result = _pytest_with_helper_at(project, shouted)
    assert "1 passed" in result.stdout, result.stdout + result.stderr


def test_helper_in_a_project_under_the_interpreter_prefix_is_transformed(tmp_path: Path) -> None:
    # An interpreter whose prefix holds the project: a fresh environment that borrows this
    # one's packages, with the project inside it.
    prefix = tmp_path / "env"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(prefix)], check=True)
    ours = sysconfig.get_paths()["purelib"]
    (site_packages,) = prefix.glob("lib/python*/site-packages")
    (site_packages / "borrowed.pth").write_text(f"import site; site.addsitedir({ours!r})\n")
    project = prefix / "src" / "app"
    _project_with_a_helper(project)
    result = _pytest_with_helper_at(project, project / "lib", str(prefix / "bin" / "python"))
    assert "1 passed" in result.stdout, result.stdout + result.stderr


def test_installed_module_that_did_not_opt_in_is_not_transformed(tmp_path: Path) -> None:
    # The environment sits inside the project, as `.venv` does: its packages stay untouched.
    project = tmp_path / "app"
    _project_with_a_helper(project)
    prefix = project / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(prefix)], check=True)
    ours = sysconfig.get_paths()["purelib"]
    (site_packages,) = prefix.glob("lib/python*/site-packages")
    (site_packages / "borrowed.pth").write_text(f"import site; site.addsitedir({ours!r})\n")
    (site_packages / "installed.py").write_text("NOT_OURS = :nope\n")
    (project / "test_demo.py").write_text(
        "import pytest\n\ndef test_installed():\n"
        "    with pytest.raises(SyntaxError):\n        import installed\n"
    )
    result = _pytest_with_helper_at(project, project / "lib", str(prefix / "bin" / "python"))
    assert "1 passed" in result.stdout, result.stdout + result.stderr
