"""The tests run on the SQLite the program ships, never the older one Python carries (tests/open_guard_site/
shipped_sqlite.py): this process, every Python child a test starts and a pool's workers, and a run that can't stops
before its first test. Windows only: elsewhere the program ships none."""
import json
import multiprocessing
import os
import shutil
import sqlite3
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import pytest

import package_app
import run_tests
from tests.open_guard_site import shipped_sqlite

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the program ships its own SQLite on Windows only")

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAYS = "import sqlite3; print(sqlite3.connect(':memory:').execute('SELECT sqlite_version()').fetchone()[0])"


@pytest.fixture(scope="module")
def shipped():
    """The version the vendored file itself reports, asked in a Python of its own (the build's check)."""
    version = package_app.sqlite_version_of(shipped_sqlite.DLL)
    assert version, "the vendored sqlite3.dll loads"
    return version


@pytest.fixture(scope="module")
def pythons_own():
    """The version of the Python the tests run on, with nothing of ours loaded (-I)."""
    out = subprocess.run([sys.executable, "-I", "-c", SAYS], capture_output=True, text=True, timeout=60)
    return out.stdout.strip()


def _env(**changes):
    """This run's environment for a nested pytest run, which starts as one typed by hand does: no PYTHONPATH, so nothing
    has loaded the file for it (with this run's own, the module suites' gap went unseen: GitHub found it)."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_CURRENT_TEST", "PYTEST_ADDOPTS",
                                                            "SURASURA_TEST_ROOT", "PYTHONPATH")}
    return dict(env, PYTHONIOENCODING="utf-8", **changes)


def test_this_process_runs_the_file_the_build_ships(shipped):
    with open(os.path.join(PROJECT, "packaging", "build_config.json"), encoding="utf-8") as f:
        config = json.load(f)
    assert os.path.samefile(shipped_sqlite.DLL, os.path.join(PROJECT, *config["sqlite_dll"].split("/"))), \
        "the file the tests load is the one the build swaps in"
    in_use = sqlite3.connect(":memory:").execute("SELECT sqlite_version()").fetchone()[0]
    assert in_use == sqlite3.sqlite_version == shipped


def test_every_python_child_and_a_pools_worker_run_it_too(shipped):
    # Why each: a child of Surasura's code gets the folder from the Popen watch, even with a PYTHONPATH of its own (what
    # most tests give theirs); any other Python child from the environment it inherits; a child's own child from its
    # parent; a pool's worker starts past the watch (multiprocessing calls Windows itself). A wrong answer: that process
    # tested on another SQLite, with nobody told.
    surasura = "import app; " + SAYS
    grandchild = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {SAYS!r}], check=True)"
    children = {"Surasura's code, its own PYTHONPATH": (surasura, dict(os.environ, PYTHONPATH=PROJECT)),
                "Surasura's code, no PYTHONPATH": (surasura, {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}),
                "any Python": (SAYS, None),
                "a child's own child": (grandchild, None)}
    said = {}
    for name, (code, env) in children.items():
        out = subprocess.run([sys.executable, "-c", code], env=env, cwd=PROJECT, capture_output=True, text=True,
                             timeout=60)
        said[name] = out.stdout.strip() or out.stderr
    with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
        said["a pool's worker"] = pool.submit(eval, "__import__('sqlite3').sqlite_version").result(timeout=60)
    assert said == dict.fromkeys(said, shipped)


@pytest.mark.parametrize("suite", ["tests/test_shipped_sqlite.py", *run_tests._suites(PROJECT)[1:]])
def test_a_run_started_by_hand_is_on_it_and_its_header_says_so(shipped, suite):
    # Every module suite here, by its folder: a suite that is a package has its module's __init__ imported before its own
    # conftest (one of them imports sqlite3 there), so the file must be loaded before that: the top folder's conftest.
    # Its folder is named in the environment, not in the command: the Popen watch gives a command naming modules/ the guard's
    # folder, and the file with it, which a run typed by hand never has.
    plain = "import os, sys, pytest; sys.exit(pytest.main(['-p', 'no:cacheprovider', '--collect-only', os.environ['SUITE']]))"
    out = subprocess.run([sys.executable, "-c", plain], env=_env(SUITE=suite), cwd=PROJECT,
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
    header = out.stdout.split("collected ")[0]
    assert header.count(f"SQLite {shipped}: the one the program ships") == 1, out.stdout[-2000:] + out.stderr[-2000:]


def test_a_run_where_something_loaded_pythons_own_first_stops_before_any_test(shipped, pythons_own, tmp_path):
    # A plugin (or a conftest line above the guards) importing sqlite3 first would put the whole run back on Python's.
    if pythons_own == shipped:
        pytest.skip("this Python carries the shipped version itself")
    (tmp_path / "early_sqlite.py").write_text("import sqlite3\n", encoding="utf-8")
    # --collect-only: with the check broken, a run of this file would start itself again and again.
    out = subprocess.run([sys.executable, "-m", "pytest", "-p", "early_sqlite", "-p", "no:cacheprovider",
                          "--collect-only", "tests/test_shipped_sqlite.py"], env=_env(PYTHONPATH=str(tmp_path)), cwd=PROJECT,
                         capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert out.returncode == 4, out.stdout[-2000:]
    assert f"already runs SQLite {pythons_own}, not {shipped}" in out.stderr and "collected" not in out.stdout


def test_a_file_that_is_missing_or_not_the_recorded_one_is_refused(tmp_path):
    with pytest.raises(RuntimeError, match="can't be loaded"):
        shipped_sqlite.check(str(tmp_path / "sqlite3.dll"))
    other = tmp_path / "other.dll"
    with open(shipped_sqlite.DLL, "rb") as f:
        other.write_bytes(f.read()[:-1] + b"!")
    with pytest.raises(RuntimeError, match="not the one packaging/build_config.json records"):
        shipped_sqlite.check(str(other))


def test_a_child_that_cant_load_it_stops_instead_of_going_on_with_pythons_own(tmp_path):
    folder = tmp_path / "tests" / "open_guard_site"                 # a checkout without the vendored file
    shutil.copytree(os.path.dirname(shipped_sqlite.__file__), folder, ignore=shutil.ignore_patterns("__pycache__"))
    out = subprocess.run([sys.executable, "-c", "print('went on')"], env=dict(os.environ, PYTHONPATH=str(folder)),
                         capture_output=True, text=True, timeout=60)
    assert out.returncode != 0 and "went on" not in out.stdout
    assert "the SQLite the program ships couldn't be loaded" in out.stderr



def test_a_child_whose_python_imported_sqlite3_at_its_start_stops_too(tmp_path):
    # A .pth file runs before sitecustomize: a package's that imports sqlite3 would leave the child on Python's own.
    site = subprocess.run([sys.executable, "-c", "import site; print(site.getusersitepackages())"], capture_output=True,
                          text=True, timeout=60, env=dict(os.environ, PYTHONUSERBASE=str(tmp_path))).stdout.strip()
    os.makedirs(site)
    with open(os.path.join(site, "early.pth"), "w", encoding="utf-8") as f:
        f.write("import sqlite3\n")
    out = subprocess.run([sys.executable, "-c", "print('went on')"], env=dict(os.environ, PYTHONUSERBASE=str(tmp_path)),
                         capture_output=True, text=True, timeout=60)
    assert out.returncode != 0 and "went on" not in out.stdout
    assert "something imported sqlite3 first" in out.stderr


def test_the_runner_says_the_version_first_and_starts_nothing_when_it_cant(shipped, monkeypatch, capsys):
    monkeypatch.setenv("PYTHONUSERBASE", os.environ.get("PYTHONUSERBASE", ""))       # (main() sets it: put back after)
    monkeypatch.setattr(run_tests, "run_shard", lambda *a: pytest.fail("a run was started"))
    monkeypatch.setattr(sys, "argv", ["run_tests.py", "--shard", "1/8"])

    def refused():
        raise RuntimeError("the reason")
    with monkeypatch.context() as patched:
        patched.setattr(shipped_sqlite, "check", refused)
        with pytest.raises(SystemExit) as stopped:
            run_tests.main()
    assert stopped.value.code == 4 and "the reason" in capsys.readouterr().out
    monkeypatch.setattr(run_tests, "run_shard", lambda *a: 0)
    with pytest.raises(SystemExit) as ended:
        run_tests.main()
    assert ended.value.code == 0
    assert capsys.readouterr().out.startswith(f"SQLite {shipped}: the one the program ships")
