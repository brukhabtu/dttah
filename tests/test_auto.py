"""Comment-free mode: unit tests for the decisions, then the real thing in a subprocess.

The subprocess tests build a throwaway project on disk and run a fresh interpreter over it,
because the behaviour under test is what happens at import time in a process that has never
seen the files. Unless a test says so, none of the files written here carry a `# coding:` line.

dttah contains no syntax, so each project gets a throwaway plugin too. Its syntax is
`<<name>>`, rewritten to `__suga__.<package>.NAME`, a string the plugin keeps in its
`__suga__` module.
"""

import os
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
        (
            {"project": {"entry-points": {"dttah.units": {"a": "a"}, "dttah.atoms": {"a": "a"}}}},
            ("atoms", "units"),
        ),
        ({"project": {"name": "demo"}}, ()),
        ({}, ()),
    ],
)
def test_declared_codecs(pyproject: dict[str, object], want: tuple[str, ...]) -> None:
    assert declared_codecs(pyproject, ("atoms", "units")) == want


def _run(cwd: Path, *args: str, bytecode: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=cwd,
        env={"PYTHONPATH": str(cwd)} | ({} if bytecode else {"PYTHONDONTWRITEBYTECODE": "1"}),
        capture_output=True,
        text=True,
        check=False,
    )


def _dist(root: Path, name: str, entry_points: str) -> None:
    meta = root / f"{name}-0.dist-info"
    meta.mkdir()
    (meta / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 0\n")
    (meta / "entry_points.txt").write_text(entry_points)


def _plugin(
    root: Path,
    package: str,
    codec: str,
    *,
    claims: str = "()",
    names: bool = True,
    builtin: str | None = None,
) -> None:
    """Write a project that supplies a plugin: `<<codec>>` becomes `__suga__.<package>.CODEC`.

    With `builtin`, the plugin declares that builtin name and its rewritten code reads it
    instead: `<<codec>>` becomes `<builtin>.CODEC`. Binding it is the caller's to arrange.
    """
    root.mkdir(exist_ok=True)
    (root / package).mkdir()
    builtins = f'{{"{builtin}": "{package}.__suga__"}}' if builtin else "None"
    (root / package / "__init__.py").write_text(
        "from dttah.suga_suga import Codec\n\n"
        f'CODEC = Codec("{codec}", transform="{package}._codec", sniff=rb"<<", claims={claims}, '
        f"builtins={builtins})\n"
    )
    reads = builtin or f"__suga__.{package}"
    (root / package / "_codec.py").write_text(
        "def transform(text):\n"
        f'    return text.replace("<<" + "{codec}>>", "{reads}.{codec.upper()}")\n'
    )
    if names:
        (root / package / "__suga__.py").write_text(f'{codec.upper()} = "{codec.upper()}"\n')
    _dist(root, package, f"[dttah.plugins]\n{codec} = {package}\n")


def _written_in(root: Path, package: str, source: str, *codecs: str) -> None:
    """Write a package whose `__main__` is `source`, opted in to `codecs`."""
    (root / package).mkdir()
    (root / package / "__init__.py").write_text("")
    (root / package / "__main__.py").write_text(source)
    _dist(root, package, "".join(f"[dttah.{codec}]\n{package} = {package}\n\n" for codec in codecs))


def _package(root: Path, name: str, *, declared: bool) -> None:
    (root / name).mkdir()
    (root / name / "__init__.py").write_text("STATUS = <<shout>>\n")
    (root / name / "__main__.py").write_text(
        f"from {name} import STATUS\nprint(STATUS is <<shout>>, STATUS)\n"
    )
    if declared:
        _dist(root, name, f"[dttah.shout]\n{name} = {name}\n")


def test_declared_package_runs_without_a_coding_line(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _package(tmp_path, "demo", declared=True)
    result = _run(tmp_path, "-m", "demo")
    assert (result.returncode, result.stdout) == (0, "True SHOUT\n"), result.stderr


def test_undeclared_package_is_still_a_syntax_error(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _package(tmp_path, "demo", declared=True)
    _package(tmp_path, "other", declared=False)
    result = _run(tmp_path, "-c", "import other")
    assert result.returncode != 0
    assert "SyntaxError" in result.stderr


def test_plugin_by_entry_point(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _written_in(tmp_path, "lab", "print(<<shout>>)\n", "shout")
    result = _run(tmp_path, "-m", "lab")
    assert (result.returncode, result.stdout) == (0, "SHOUT\n"), result.stderr


def test_plugin_by_coding_line(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    (tmp_path / "script.py").write_text("# coding: shout\nprint(<<shout>>)\n")
    result = _run(tmp_path, "script.py")
    assert (result.returncode, result.stdout) == (0, "SHOUT\n"), result.stderr


def test_rewritten_code_runs_from_cached_bytecode(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _written_in(tmp_path, "lab", "import lab.words\n", "shout")
    (tmp_path / "lab" / "words.py").write_text("print(<<shout>>)\n")
    for _ in range(2):  # the second run loads lab.words from its .pyc, with no rewrite
        result = _run(tmp_path, "-m", "lab", bytecode=True)
        assert (result.returncode, result.stdout) == (0, "SHOUT\n"), result.stderr
    assert list((tmp_path / "lab" / "__pycache__").glob("words.*.pyc"))


def test_a_package_can_use_two_plugins(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _plugin(tmp_path, "yelling", "yell")
    _written_in(tmp_path, "lab", "print(<<shout>>, <<yell>>)\n", "shout", "yell")
    result = _run(tmp_path, "-m", "lab")
    assert (result.returncode, result.stdout) == (0, "SHOUT YELL\n"), result.stderr


def test_a_package_that_did_not_opt_in_does_not_get_a_plugin(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _written_in(tmp_path, "lab", "print(<<shout>>)\n")
    result = _run(tmp_path, "-m", "lab")
    assert result.returncode != 0
    assert "SyntaxError" in result.stderr


def test_a_plugin_is_never_rewritten_even_when_opted_in_to_itself(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _dist(tmp_path, "selfish", "[dttah.shout]\nshouting = shouting\n")
    _written_in(tmp_path, "lab", "print(<<shout>>)\n", "shout")
    result = _run(tmp_path, "-m", "lab")
    assert (result.returncode, result.stdout) == (0, "SHOUT\n"), result.stderr


def test_two_plugins_with_one_name_raise(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _plugin(tmp_path, "yelling", "shout")
    _written_in(tmp_path, "lab", "print(<<shout>>)\n", "shout")
    result = _run(tmp_path, "-m", "lab")
    assert result.returncode != 0
    assert "PluginError: two plugins are named 'shout': shouting and yelling" in result.stderr


def test_reading_a_plugin_that_keeps_no_names_says_what_is_missing(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout", names=False)
    _written_in(tmp_path, "lab", "print(<<shout>>)\n", "shout")
    result = _run(tmp_path, "-m", "lab")
    assert result.returncode != 0
    assert (
        "AttributeError: __suga__.shouting: there is no module shouting.__suga__" in result.stderr
    )


def test_a_plugin_whose_names_fail_to_import_reports_that_failure(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    (tmp_path / "shouting" / "__suga__.py").write_text("import nonesuch_dependency\n")
    _written_in(tmp_path, "lab", "print(<<shout>>)\n", "shout")
    result = _run(tmp_path, "-m", "lab")
    assert result.returncode != 0
    assert "ModuleNotFoundError: No module named 'nonesuch_dependency'" in result.stderr


def test_startup_looks_for_no_plugin_and_imports_none(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    loaded = (
        "import sys; print(sorted(m for m in sys.modules if m.startswith(('shouting', 'dttah'))))"
    )
    result = _run(tmp_path, "-c", loaded)
    assert result.stdout == "['dttah', 'dttah.suga_suga', 'dttah.suga_suga._register']\n", (
        result.stderr
    )


def test_cached_bytecode_runs_without_looking_for_plugins(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    _written_in(tmp_path, "lab", "", "shout")
    (tmp_path / "lab" / "words.py").write_text("WORD = <<shout>>\n")
    run = "import lab.words, sys; print(lab.words.WORD, 'dttah.suga_suga._auto' in sys.modules)"
    cold = _run(tmp_path, "-c", run, bytecode=True)
    assert (cold.returncode, cold.stdout) == (0, "SHOUT True\n"), cold.stderr
    warm = _run(tmp_path, "-c", run, bytecode=True)
    assert (warm.returncode, warm.stdout) == (0, "SHOUT False\n"), warm.stderr


def _environment_with(tmp_path: Path, pth: str | None) -> tuple[Path, str]:
    """Make an environment holding a plugin that declares the builtin `__shout__`.

    `pth` is the line of the plugin's own `.pth` file, or None to install none. Unlike a
    directory on PYTHONPATH, an environment's site-packages has its `.pth` files run at
    startup, which is what is under test. Return the site-packages directory and the python.
    """
    prefix = tmp_path / "env"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(prefix)], check=True)
    ours = sysconfig.get_paths()["purelib"]
    (site_packages,) = prefix.glob("lib/python*/site-packages")
    (site_packages / "_borrowed.pth").write_text(f"import site; site.addsitedir({ours!r})\n")
    _plugin(site_packages, "shouting", "shout", builtin="__shout__")
    if pth is not None:
        (site_packages / "shouting.pth").write_text(pth + "\n")
    return site_packages, str(prefix / "bin" / "python")


def _python(python: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([python, *args], capture_output=True, text=True, check=False, env={})


BIND = 'import dttah.suga_suga; dttah.suga_suga.bind("shouting")'


def test_a_plugin_can_bind_a_builtin_of_its_own_from_its_pth(tmp_path: Path) -> None:
    site_packages, python = _environment_with(tmp_path, BIND)
    _written_in(site_packages, "lab", "import lab.words\n", "shout")
    (site_packages / "lab" / "words.py").write_text("print(<<shout>>, __shout__.__name__)\n")
    for _ in range(2):  # the second run loads lab.words from its .pyc, with no rewrite
        result = _python(python, "-m", "lab")
        assert (result.returncode, result.stdout) == (0, "SHOUT shouting.__suga__\n"), result.stderr
    assert list((site_packages / "lab" / "__pycache__").glob("words.*.pyc"))


def test_a_plugin_that_declares_a_builtin_and_installs_no_pth_raises(tmp_path: Path) -> None:
    site_packages, python = _environment_with(tmp_path, None)
    _written_in(site_packages, "lab", "print(<<shout>>)\n", "shout")
    result = _python(python, "-m", "lab")
    assert result.returncode != 0
    assert (
        "PluginError: shouting declares the builtin '__shout__', but it is not bound to "
        "shouting.__suga__ in this interpreter" in result.stderr
    )


def test_a_plugin_that_binds_a_builtin_is_imported_at_startup(tmp_path: Path) -> None:
    # The price of this path, and why it is not the default: compare the test above that
    # finds no plugin imported at startup.
    _, python = _environment_with(tmp_path, BIND)
    loaded = "import sys; print(sorted(m for m in sys.modules if m.startswith('shouting')))"
    result = _python(python, "-c", loaded)
    assert result.stdout == "['shouting', 'shouting.__suga__']\n", result.stderr


def test_two_plugins_claiming_one_suffix_raise_in_a_file_given_both(tmp_path: Path) -> None:
    _plugin(tmp_path, "metric", "metres", claims='("m", "km")')
    _plugin(tmp_path, "clock", "minutes", claims='("m", "h")')
    _written_in(tmp_path, "lab", "print(<<metres>>, <<minutes>>)\n", "metres", "minutes")
    result = _run(tmp_path, "-m", "lab")
    assert result.returncode != 0
    # Named in the order they apply: by the name of the package that supplies each.
    assert "PluginError: the codecs 'minutes' and 'metres' both claim 'm'" in result.stderr


def test_two_plugins_claiming_one_suffix_can_serve_different_packages(tmp_path: Path) -> None:
    _plugin(tmp_path, "metric", "metres", claims='("m", "km")')
    _plugin(tmp_path, "clock", "minutes", claims='("m", "h")')
    _written_in(tmp_path, "track", "print(<<metres>>)\n", "metres")
    _written_in(tmp_path, "timer", "print(<<minutes>>)\n", "minutes")
    for package, want in (("track", "METRES\n"), ("timer", "MINUTES\n")):
        result = _run(tmp_path, "-m", package)
        assert (result.returncode, result.stdout) == (0, want), result.stderr


def test_pytest_files_run_without_a_coding_line(tmp_path: Path) -> None:
    _plugin(tmp_path, "shouting", "shout")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0"\n\n'
        '[project.entry-points."dttah.shout"]\ndemo = "demo"\n'
    )
    (tmp_path / "conftest.py").write_text("FROM_CONFTEST = <<shout>>\n")
    (tmp_path / "helper.py").write_text("FROM_HELPER = <<shout>>\n")
    (tmp_path / "test_demo.py").write_text(
        "from conftest import FROM_CONFTEST\nfrom helper import FROM_HELPER\n\n"
        "def test_helper():\n    assert FROM_HELPER is <<shout>>\n\n"
        "def test_same():\n    assert FROM_CONFTEST is <<shout>>\n\n"
        "def test_count():\n    assert [<<shout>>].count('whisper') == 1\n"
    )
    # Twice with bytecode on: the first run makes pytest write its cache, the second reads it.
    for _ in range(2):
        result = _run(tmp_path, "-m", "pytest", "-q", "-p", "no:cacheprovider", bytecode=True)
        assert "1 failed, 2 passed" in result.stdout, result.stdout + result.stderr
    assert list(tmp_path.glob("__pycache__/test_demo*pytest*.pyc"))
    # pytest's assertion rewriting still ran: the failure shows the computed value, which a
    # plain `assert` could not.
    assert "assert 0 == 1" in result.stdout


def _project_with_a_helper(root: Path) -> Path:
    """Write a project whose test imports `lib/helper.py`, a module of no declared package.

    Return the directory, outside the project, that holds the plugin its syntax comes from.
    """
    (root / "lib").mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\nversion = "0"\n\n'
        '[project.entry-points."dttah.shout"]\ndemo = "demo"\n'
    )
    (root / "lib" / "helper.py").write_text("FROM_HELPER = <<shout>>\n")
    (root / "test_demo.py").write_text(
        "from helper import FROM_HELPER\n\n"
        "def test_helper():\n    assert FROM_HELPER is <<shout>>\n"
    )
    installed = root.parent / f"installed-for-{root.name}"
    _plugin(installed, "shouting", "shout")
    return installed


def _pytest_with_helper_at(
    project: Path, lib: Path, installed: Path, python: str = sys.executable
) -> subprocess.CompletedProcess[str]:
    """Run pytest in `project`, importing the helper through the path `lib`."""
    return subprocess.run(
        [python, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=project,
        env={"PYTHONPATH": f"{lib}{os.pathsep}{installed}", "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_helper_reached_through_a_symlink_is_transformed(tmp_path: Path) -> None:
    project = tmp_path / "real"
    installed = _project_with_a_helper(project)
    (tmp_path / "link").symlink_to(project, target_is_directory=True)
    result = _pytest_with_helper_at(project, tmp_path / "link" / "lib", installed)
    assert "1 passed" in result.stdout, result.stdout + result.stderr


def test_helper_reached_by_another_letter_case_is_transformed(tmp_path: Path) -> None:
    project = tmp_path / "project"
    installed = _project_with_a_helper(project)
    shouted = tmp_path / "PROJECT" / "lib"
    if not shouted.exists():
        pytest.skip("this filesystem tells PROJECT from project")
    result = _pytest_with_helper_at(project, shouted, installed)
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
    installed = _project_with_a_helper(project)
    python = str(prefix / "bin" / "python")
    result = _pytest_with_helper_at(project, project / "lib", installed, python)
    assert "1 passed" in result.stdout, result.stdout + result.stderr


def test_installed_module_that_did_not_opt_in_is_not_transformed(tmp_path: Path) -> None:
    # The environment sits inside the project, as `.venv` does: its packages stay untouched.
    project = tmp_path / "app"
    installed = _project_with_a_helper(project)
    prefix = project / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(prefix)], check=True)
    ours = sysconfig.get_paths()["purelib"]
    (site_packages,) = prefix.glob("lib/python*/site-packages")
    (site_packages / "borrowed.pth").write_text(f"import site; site.addsitedir({ours!r})\n")
    (site_packages / "installed.py").write_text("NOT_OURS = <<shout>>\n")
    (project / "test_demo.py").write_text(
        "import pytest\n\ndef test_installed():\n"
        "    with pytest.raises(SyntaxError):\n        import installed\n"
    )
    python = str(prefix / "bin" / "python")
    result = _pytest_with_helper_at(project, project / "lib", installed, python)
    assert "1 passed" in result.stdout, result.stdout + result.stderr
