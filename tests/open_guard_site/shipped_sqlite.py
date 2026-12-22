"""The tests run on the SQLite the program ships (2026-12-22): Python 3.11 carries its own, older one (3.45.1), and the
build swaps in packaging/sqlite/sqlite3.dll (package_app.swap_sqlite), so the suite tested a SQLite no learner runs.

Windows gives a module that asks for "sqlite3.dll" the one of that name already loaded in the process: so the shipped
one is loaded by its path before Python's `_sqlite3` is. Nothing is copied, and the Python the tests run on is never
written. Who loads it:
* the pytest process: the top folder's conftest.py, which pytest reads before it imports a suite's package (`load`);
  then tests/harness_guards.py (`check`: it stops the run when the SQLite in use isn't the shipped one, and its answer
  is the line in pytest's header);
* run_tests.py, for the line it prints (`check`);
* every Python child of either, a pool's workers too: this folder is first on their PYTHONPATH, and its
  `sitecustomize.py` calls `load`.
Not reached, so on their own SQLite: a Python started with -I, -E or -S; one that isn't Surasura's code given an
environment without this folder; and a script run by hand outside pytest (a bench).
Off Windows the tests run on Python's own, as a source run there does, and the header says so."""
import os
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DLL = os.path.join(PROJECT, "packaging", "sqlite", "sqlite3.dll")       # build_config.json's sqlite_dll


def load(dll=DLL):
    """The shipped sqlite3.dll loaded into this process, for its lifetime (OSError when it can't be). `_ctypes` alone:
    a child pays for no more of ctypes than the one call."""
    if sys.platform == "win32":
        import _ctypes
        _ctypes.LoadLibrary(dll, 0)


def check(dll=DLL):
    """`load`, then what `sqlite3` itself says it runs -> the line for a run's header. RuntimeError, with the reason,
    when that isn't the SQLite the program ships: a run never goes on quietly with another."""
    if sys.platform != "win32":
        import sqlite3
        return f"SQLite {sqlite3.sqlite_version}: this Python's own (the program ships its own on Windows only)"
    import ctypes
    import hashlib
    import json
    stop = "The tests run on the SQLite the program ships (tests/open_guard_site/shipped_sqlite.py), and "
    try:
        with open(os.path.join(PROJECT, "packaging", "build_config.json"), encoding="utf-8") as f:
            wanted = json.load(f)["sqlite_dll_sha256"]
        with open(dll, "rb") as f:
            found = hashlib.sha256(f.read()).hexdigest()
        if found != wanted:
            raise RuntimeError(f"{stop}{dll} is not the one packaging/build_config.json records.")
        load(dll)
        shipped = ctypes.CDLL(dll).sqlite3_libversion
    except OSError as e:
        raise RuntimeError(f"{stop}it can't be loaded: {e}") from e
    shipped.restype = ctypes.c_char_p
    shipped = shipped().decode("ascii")
    import sqlite3
    if sqlite3.sqlite_version != shipped:
        raise RuntimeError(f"{stop}this process already runs SQLite {sqlite3.sqlite_version}, not {shipped}: something "
                           "imported sqlite3 first.")
    return f"SQLite {sqlite3.sqlite_version}: the one the program ships (packaging/sqlite/sqlite3.dll)"
