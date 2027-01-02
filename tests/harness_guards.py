"""The guards every test suite runs under — the core suite (tests/conftest.py) and each module suite's own conftest
(modules/*/tests/conftest.py), which import them: a module suite is its own pytest process (`run_tests.py --all`, or
`python -m pytest modules/<name>/tests`) and never loads tests/conftest.py.

* the real Houseki roots are out of reach: the per-user bases (%LOCALAPPDATA%, %APPDATA%, XDG_DATA_HOME) point at a
  folder of the run's own from the moment a conftest imports this, for the whole process and every child it starts,
  removed at its exit (`_redirect_user_bases`) — in any pytest run, wrapped or plain;
* the data roots a run would reach without a test root: a test that writes this checkout's local data folder, or makes
  or writes the Houseki roots, fails (`_guard_real_local_data`);
* no moment of the run without a test's guard: PYTEST_CURRENT_TEST names the gap between two tests and the end of the
  run, so a worker thread that outlived its test is refused a real per-user path there too;
* Tk interpreters are freed on the main thread, never by a worker's collection (Windows fatal 0x80000003);
* a test's child process never outlives the run: one still running at the end is ended, named, and fails the run;
* no test reaches a real Anki: a connection to the AnkiConnect port is refused for the whole run, between tests and
  from a thread that outlived its test included, and fails the test (or the run) naming it (`_guard_anki_port`);
* every run is on the SQLite the program ships, never the older one Python carries (tests/open_guard_site/
  shipped_sqlite.py): this process and its Python children; the run stops when it can't be, and its header says which;
* no test opens a browser or a file viewer, in this process or a Python child it starts (tests/open_guard_site/): the
  open is refused and fails the test (or the run) naming it (`_guard_anki_port` claims them too);
* a test's own `monkeypatch.undo()` never takes its test root away: the root is put back, and the test fails naming
  it (claimed by `_guard_anki_port` too);
* a collection on a worker thread frees nothing: what it found is freed on the main thread at each test's teardown
  (a Qt object Python owns deleted there, never off its thread), as the Tk interpreters are;
* no Qt object is used from a thread other than its own: Qt's own cross-thread warning fails the test during which it
  came (claimed by `_guard_anki_port` too; tests/FLAKES.md). The lints that read the source for the same causes — a
  parentless Qt helper, a date written in the future, a bare sleep in a Qt test — are tests/flake_lints.py's.

A conftest takes them by importing these names at its top level and never binding them again (pytest registers a
conftest's hooks and fixtures by name): `EVERY_SUITE` below, plus `pytest_sessionfinish` and `pytest_configure` — a
module suite's conftest imports those hooks itself (tests/test_harness_guards.py checks every one); tests/conftest.py,
whose own hooks do more, calls `session_finish_guards()` and `configure_guards()` from them. Their own tests:
tests/test_harness_guards.py.
"""
import atexit
import gc
import json
import os
import re
import socket
import sys
import threading
import time
import traceback

import pytest

from tests import user_bases
from tests.open_guard_site import shipped_sqlite
from tests.user_bases import BASE_NAMES, ROOTS_PREFIX  # noqa: F401  (the harness's own names, as before)

try:                                    # (loaded by the top folder's conftest.py: a suite's package may import sqlite3)
    _SQLITE, _SQLITE_REFUSAL = shipped_sqlite.check(), None
except RuntimeError as _e:              # said by configure_guards, before any test
    _SQLITE, _SQLITE_REFUSAL = None, str(_e)

EVERY_SUITE = ("_guard_real_local_data", "_guard_anki_port", "pytest_collection", "pytest_runtest_protocol",
               "pytest_runtest_teardown", "pytest_runtestloop")


# --- The real per-user roots are out of reach --------------------------------------------------------------------- #
# path_utils refuses the real per-user folders while PYTEST_CURRENT_TEST is set, and every test runs under a test root
# — but code that reaches them where neither holds (a module imported before the run starts, a window's worker past the
# end of the run, a route that builds the path itself) made the real, empty %LOCALAPPDATA%\Houseki\Surasura\<key> from
# a plain `python -m pytest tests/qt/test_drag.py`, and only the other runs' guards saw it. So every pytest run moves
# the per-user bases themselves: nothing in it, or started by it, reaches the real Houseki roots through them. (A route
# past the variables — `expanduser` with one unset, the known-folder API, a path written out — still could: the guard
# below watches the true roots too.)
# The move itself is tests/user_bases.py's: the shared test data (tests/fixtures) makes it too, for a probe run by
# hand outside pytest.
ORIGINAL_BASES = {name: os.environ.get(name) for name in BASE_NAMES}     # as the run was started: None = unset
_redirect_user_bases = user_bases.redirect
# A run started by hand in a lane copy with the real bases is refused at configure_guards (TOOLS-1205), read here,
# before the move below hides them.
_REFUSAL = user_bases.lane_copy_refusal(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _real_local_data_folder():
    """This checkout's per-install local data folder as the run reaches it without a test root (under its own bases:
    path_utils.get_local_data_path()), computed once, here, before any test can mock path_utils."""
    from app import path_utils
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(path_utils._local_data_root(), path_utils._install_key(project_root))


def _real_houseki_roots():
    """The Houseki roots a source run uses: path_utils.local_data_root() and get_persistent_user_data_path() with no
    test root (%LOCALAPPDATA%\\Houseki\\Surasura and %APPDATA%\\Houseki\\Surasura), for the bases as they are now. Read
    through the bases' unchecked twins: in a lane copy started on the real bases (a with-lock.sh ticket) the app's
    refusal would stop this read before the move (TOOLS-1205); the roots are only watched, never opened."""
    from app import path_utils
    return tuple(os.path.join(base, path_utils.VENDOR, path_utils.DATA_NAME)
                 for base in (path_utils._local_base_unchecked(), path_utils._roaming_base_unchecked()))


_TRUE_HOUSEKI_ROOTS = _real_houseki_roots()     # the user's own, before the move
_redirect_user_bases()
_REAL_LOCAL_DATA = _real_local_data_folder()    # the run's own, after it: computed once, here, before any test can
_REAL_HOUSEKI_ROOTS = _real_houseki_roots()     # mock path_utils or point the environment elsewhere


def _root_state(root):
    """Whether `root` exists, the names at its top, and which of them are empty folders. Not deeper: other sessions'
    own source runs write inside it (their token stores, their per-install folders); a test reaching it makes it, or
    a name at its top."""
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return os.path.isdir(root), [], []
    return True, names, [n for n in names if _empty_folder(os.path.join(root, n))]


def _empty_folder(path):
    try:
        return os.path.isdir(path) and not os.listdir(path)
    except OSError:
        return False


def _folder_state(folder):
    """Every file under `folder` with its size and mtime; (False, []) when the folder doesn't exist."""
    files = []
    for dirpath, _dirs, names in os.walk(folder):
        for name in names:
            full = os.path.join(dirpath, name)
            try:
                st = os.stat(full)
            except OSError:
                continue
            files.append((os.path.relpath(full, folder), st.st_size, st.st_mtime_ns))
    return os.path.isdir(folder), sorted(files)


# The checkout's own library (`path_utils.get_user_data_path` with no test root: the source run's fallback) — its
# `User Files` are the user's (CLAUDE.md §4). A thread that outlived its test, or a child started without the root, read
# and made it (Minato-TS S3, 2026-11-21: a fresh copy's `User Files/ja`, made with a bundled list). Two levels: each
# language folder's file names, sizes and times (a user's lists, never a library's files).
_CHECKOUT_USER_FILES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "User Files")


def _user_files_state(folder):
    """(exists, sorted (relative name, size, mtime_ns) of the files in `folder` and its folders one level down)."""
    try:
        top = sorted(os.listdir(folder))
    except OSError:
        return os.path.isdir(folder), []
    files = []
    for name in top:
        path = os.path.join(folder, name)
        inside = [os.path.join(name, n) for n in sorted(os.listdir(path))] if os.path.isdir(path) else [name]
        for rel in inside:
            try:
                st = os.stat(os.path.join(folder, rel))
            except OSError:
                continue
            files.append((rel, st.st_size, st.st_mtime_ns))
    return True, files


@pytest.fixture(autouse=True)
def _guard_real_local_data():
    """Fail any test that writes the real local data folder (the command line's logs, locks and events, P0.3
    02-contract §6). get_local_data_path() already refuses under pytest without SURASURA_TEST_ROOT; this catches a
    path built some other way, and a subprocess started without the test root. (Running this checkout's own app or
    `python -m app.cli` by hand during a test run writes that folder too, and fails whichever test is running.)
    The real Houseki local and roaming roots too (S3.1): a test that makes either, or a name at its top, fails — a
    read of the roaming root once made the real %APPDATA%\\Houseki\\Surasura. Since the run's bases moved, these are
    the run's own roots, and the user's true ones beside them (a route past the variables)."""
    watched = tuple(dict.fromkeys(_REAL_HOUSEKI_ROOTS + _TRUE_HOUSEKI_ROOTS))
    before = _folder_state(_REAL_LOCAL_DATA)
    roots = [_root_state(root) for root in watched]
    user_files = _user_files_state(_CHECKOUT_USER_FILES)
    yield
    assert _folder_state(_REAL_LOCAL_DATA) == before, \
        f"a test wrote the local data folder {_REAL_LOCAL_DATA} (reached without the test root): use the test root"
    assert _user_files_state(_CHECKOUT_USER_FILES) == user_files, (
        f"a test (or a thread or child that outlived one) changed the checkout's own {_CHECKOUT_USER_FILES} "
        "(reached without the test root): the user's files — use the test root")
    for root, was in zip(watched, roots):
        made, gone = _changed(was, _root_state(root))
        assert not made and not gone, (
            f"a test made {made} or removed {gone} at the top of the Houseki root {root} (reached without the test "
            f"root): use the test root" + _whose(root, made))


def _changed(was, now):
    """(what appeared, what went) between two `_root_state`s. Appeared: the root itself, or a name at its top. Went: a
    name that held something — an empty folder removed is no loss (the lead cleaning up two empty leaked folders by
    hand failed every run then live, 2026-10-31); a populated one, or the root with one, is."""
    made = (now[1] or ["(the root itself)"]) if now[0] and not was[0] else sorted(set(now[1]) - set(was[1]))
    return made, sorted(set(was[1]) - set(now[1]) - set(was[2]))


def _whose(root, made):
    """A hint for the reader of a failure: a per-install folder in the user's true local root that isn't this
    checkout's was made by another process on this machine (another copy's hand-run probe made one mid-run,
    2026-10-31), not by this run's code. Never for the run's own roots, which only this run reaches."""
    key = os.path.basename(_REAL_LOCAL_DATA)
    if (not made or root != _TRUE_HOUSEKI_ROOTS[0] or root in _REAL_HOUSEKI_ROOTS or key in made
            or not all(re.fullmatch(r"[0-9a-f]{16}", name) for name in made)):
        return ""
    return f" — {made} isn't this checkout's install folder ({key}): another copy's process made it, likely by hand"


def _clear_destroyed_default_root():
    try:
        import tkinter
    except ImportError:
        return
    root = getattr(tkinter, "_default_root", None)
    if root is not None:
        try:
            root.tk.call("winfo", "exists", ".")
        except tkinter.TclError:
            tkinter._default_root = None


# --- Tk interpreters are freed on the main thread ----------------------------------------------------------------- #
# A Tk root's interpreter must be deleted by the thread that made it: freed on another, Tcl aborts the whole process
# (Windows fatal 0x80000003, "Garbage-collecting" on a worker in the dump). The app keeps one root for its whole life;
# the tests make hundreds, and a destroyed one left in a reference cycle, or held last by a window's worker thread, was
# freed wherever the next collection or that thread's end happened — a worker of the next test (test_connect_window,
# then test_am_release_ui_gaps, test_connect_window_hato_gaps, test_library_store_switch: one file fixed at a time).
# Only the interpreter object (`root.tk`) deletes the interpreter when it is freed, and it points at nothing in Python:
# so the harness holds the interpreter of every root the main thread makes — the root, its widgets and their cycles
# are freed wherever they are, as before — and lets it go only on the main thread, after a test's teardown, once
# nothing else holds it: the last reference dropped there deletes the interpreter there.

_TK_INTERPS = []    # the interpreter of every Tk root the main thread made that something may still hold


def _refs_held_only_here():
    """What `sys.getrefcount` reads for an object a list alone holds (its own argument included), measured here, so a
    Python that counts references differently changes this number, never the meaning of the check."""
    held = [object()]
    return sys.getrefcount(held[0])


_ONLY_HERE = _refs_held_only_here()


def _hold_tk_interpreters():
    try:
        import tkinter
    except ImportError:
        return
    if getattr(tkinter.Tk.__init__, "_held_by_conftest", False):
        return
    made = tkinter.Tk.__init__

    def __init__(self, *args, **kwargs):
        made(self, *args, **kwargs)
        if threading.current_thread() is threading.main_thread():     # (one made on a worker is that thread's own)
            _TK_INTERPS.append(self.tk)
    __init__._held_by_conftest = True
    tkinter.Tk.__init__ = __init__


_hold_tk_interpreters()


def _free_tk_interpreters():
    """On the main thread: let go of every held interpreter nothing else holds (no root, widget, variable or font), so
    it is deleted here. One still held — by a root in a cycle not yet collected, or a thread still running — stays
    held, for a later call."""
    if not _TK_INTERPS or threading.current_thread() is not threading.main_thread():
        return
    _clear_destroyed_default_root()
    i = 0
    while i < len(_TK_INTERPS):
        if sys.getrefcount(_TK_INTERPS[i]) <= _ONLY_HERE:
            del _TK_INTERPS[i]                  # the last reference: the interpreter is deleted here
        else:
            i += 1


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item, nextitem):
    yield
    _between_tests()
    _free_worker_garbage()                  # (first: a Tk root a worker found lets its interpreter go now)
    _free_tk_interpreters()
    _forget_ended_children(_CHILDREN)


# --- No moment of the run without a test's guard ------------------------------------------------------------------ #
# path_utils, the library store, the tools folder and the updater's RunOnce key refuse the real per-user folders while
# PYTEST_CURRENT_TEST is set — but pytest clears it after each test's teardown, and the test root (SURASURA_TEST_ROOT)
# is gone by then too. A window's worker thread that outlived its test (the re-plan host's loop, Connect's known-word
# mark) and reached a path in that gap, or after the last test, met neither: `store_path_for` made the real, empty
# %APPDATA%\Houseki\Surasura, and every test running then, in every shard, failed the real-root guard. So the variable
# names the gap itself: set from the start of the run, after every test's teardown, to the end of the process (pytest
# sets its own over it at each test's set-up).
BETWEEN_TESTS = "between tests (conftest: no test is running)"


def _between_tests():
    os.environ.setdefault("PYTEST_CURRENT_TEST", BETWEEN_TESTS)


# pytest's own end of a teardown pops the variable (`_pytest.runner._update_current_test_var(item, None)`) after the
# test's monkeypatch has removed its root, and only then does `pytest_runtest_teardown` below set BETWEEN_TESTS: a
# worker that outlived its test and read a path in those few statements met neither variable and got a per-user path
# (Mado's Needs-you flake, 2026-10-21: tracks/window/work/laptop-fixes/needs/FLAKE.md). So pytest's one function is
# replaced: the same value at set-up, call and teardown, and BETWEEN_TESTS written in the pop's place — one assignment,
# so the variable is never absent. A pytest that renamed the function stops the run here, never silently reopens it.
import _pytest.runner as _pytest_runner     # noqa: E402

if not callable(getattr(_pytest_runner, "_update_current_test_var", None)):
    raise RuntimeError("pytest no longer has _pytest.runner._update_current_test_var: tests/harness_guards.py's "
                       "PYTEST_CURRENT_TEST gap guard needs its new name")


def _update_current_test_var(item, when):
    """pytest's own (`_pytest/runner.py`), with BETWEEN_TESTS where it popped the variable; it also marks a test's call
    for the undo guard below (pytest calls it at the start of every phase)."""
    if when:
        os.environ["PYTEST_CURRENT_TEST"] = f"{item.nodeid} ({when})".replace("\x00", "(null)")
    else:
        os.environ["PYTEST_CURRENT_TEST"] = BETWEEN_TESTS
    patch = getattr(item, "funcargs", {}).get("monkeypatch") if when == "call" else None
    _CALL_PATCH[0] = (patch, os.environ.get("SURASURA_TEST_ROOT"), item.nodeid) if patch is not None else None


_pytest_runner._update_current_test_var = _update_current_test_var


# --- A test's own monkeypatch.undo() keeps its test root (2026-10-21) --------------------------------------------- #
# `monkeypatch.undo()` in a test undoes every patch of the test's one monkeypatch, the conftests' sandbox with them:
# SURASURA_TEST_ROOT gone, the rest of the test resolved its paths with no root (get_user_data_path: the checkout's own
# data folder; a per-user one by any route past path_utils' refusal), and an empty real %APPDATA%\Houseki\Surasura
# appeared twice in Kura's runs. So an undo() of the running test's own monkeypatch during its call puts back the root
# the call started with (through the same monkeypatch: its teardown still removes it), and the test fails at its end
# naming it (`_guard_anki_port`): its patches belong in `monkeypatch.context()`. pytest's own undo at the fixture's
# teardown, a `monkeypatch.context()` and a `pytest.MonkeyPatch()` of a test's own are other calls, never touched.
_CALL_PATCH = [None]    # (the running test's monkeypatch, SURASURA_TEST_ROOT as its call started, its node id)
_UNDONE = []            # the tests that undid their own monkeypatch mid-test, not yet claimed by their end
_REAL_UNDO = getattr(pytest.MonkeyPatch.undo, "_surasura_real", pytest.MonkeyPatch.undo)


def _undo_keeping_the_root(self):
    _REAL_UNDO(self)
    held = _CALL_PATCH[0]
    if held is not None and self is held[0]:
        if held[1] is not None:
            self.setenv("SURASURA_TEST_ROOT", held[1])
        _UNDONE.append(f"{held[2]} called monkeypatch.undo()")


_undo_keeping_the_root._surasura_real = _REAL_UNDO
pytest.MonkeyPatch.undo = _undo_keeping_the_root


def _claim_undone():
    """The undo() calls since the last claim -> one line each, naming the test."""
    undone, _UNDONE[:] = list(_UNDONE), []
    return undone


def pytest_collection(session):
    _between_tests()


# --- A test's child process never outlives the run ---------------------------------------------------------------- #
# A child a test starts (subprocess.Popen, directly or through the app's code) and never ends kept running after the
# run: `slow.py` of test_a_second_tool_of_its_kind ran for an hour after its pytest had gone. Windows: every child this
# process starts is watched through a handle of its own (never the Popen's pipes: holding those would change how the
# child ends); one still running when the session ends gets a few seconds, then is ended and named, and the run fails.

_CHILDREN = []      # [pid, handle, command, the test that started it] for every child still running
_CHILD_ACCESS = 0x00100000 | 0x1000 | 0x0001        # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION | TERMINATE


def _watch_children():
    if sys.platform != "win32":
        return
    import subprocess
    if getattr(subprocess.Popen.__init__, "_watched_by_conftest", False):
        return
    started = subprocess.Popen.__init__

    def __init__(self, *args, **kwargs):
        command = kwargs.get("args", args[0] if args else None)
        _check_python_child(command, kwargs.get("env"))
        started(self, *args, **kwargs)
        _watch_child(_CHILDREN, self.pid, command)
    __init__._watched_by_conftest = True
    subprocess.Popen.__init__ = __init__


def _watch_child(children, pid, command):
    import _winapi
    try:
        handle = _winapi.OpenProcess(_CHILD_ACCESS, False, pid)
    except OSError:                         # already gone
        return
    test = os.environ.get("PYTEST_CURRENT_TEST", "between tests").rsplit(" (", 1)[0]
    children.append([pid, handle, command, test])


def _forget_ended_children(children, wait_ms=0):
    """Drop (and close the handle of) every child that has ended, waiting up to `wait_ms` in all."""
    if not children:
        return
    import _winapi
    deadline = time.monotonic() + wait_ms / 1000
    for child in list(children):
        left = max(0, int((deadline - time.monotonic()) * 1000))
        if _winapi.WaitForSingleObject(child[1], left) == _winapi.WAIT_OBJECT_0:
            _winapi.CloseHandle(child[1])
            children.remove(child)


def _end_leaked_children(children, grace_ms=10000):
    """The children still running after `grace_ms`, each ended -> [(pid, command, the test that started it)]."""
    if not children:
        return []
    import _winapi
    _forget_ended_children(children, grace_ms)
    leaked = []
    for child in list(children):
        pid, handle, command, test = child
        try:
            _winapi.TerminateProcess(handle, 1)
        except OSError:
            pass
        _winapi.CloseHandle(handle)
        children.remove(child)
        leaked.append((pid, command, test))
    return leaked


@pytest.hookimpl(wrapper=True)
def pytest_runtestloop(session):
    """Once every test has run (not on Ctrl-C): a child still running after the grace (SURASURA_TEST_CHILD_GRACE_MS,
    10 s) is ended and named, and fails the run — counted in the closing line too ("1 leaked child"). A try at the
    AnkiConnect port no test's end claimed (after the last test's) fails the run the same way ("1 anki port")."""
    result = yield
    leaked = _end_leaked_children(_CHILDREN, int(os.environ.get("SURASURA_TEST_CHILD_GRACE_MS", "10000")))
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    session.testsfailed += _report_late_anki_tries(reporter)       # (defined below, with the Anki-port guard)
    if leaked:
        for pid, command, test in leaked:
            line = (f"LEAKED CHILD PROCESS {pid}, still running after every test had ended (ended now): {command!r} "
                    f"from {test}")
            if reporter:
                reporter.write_sep("!", line, red=True)
                reporter.stats.setdefault("leaked child", []).append(line)
            else:
                print(line)
        session.testsfailed += len(leaked)
    return result


_watch_children()


# --- No child opens a console window ------------------------------------------------------------------------------- #
# A pytest with no console of its own (a plain `python -m pytest` from an AI app's shell or a scheduled task; under
# run_tests.py it always has one, `_quiet`) started each console child on a NEW console, whose window took the focus:
# a test's `python -c`, git, ffmpeg, each worker of a pool (Python's multiprocessing starts those with no flags). In
# such a process every child now starts with CREATE_NO_WINDOW unless it names a console of its own: it gets a console
# with no window, and what it starts shares that one. subprocess and multiprocessing both start through
# `_winapi.CreateProcess`. A pytest on a console (a terminal, run_tests.py's) changes nothing (TERM-POPUPS, 3.0.21).
CREATE_NO_WINDOW = 0x08000000
_OWN_CONSOLE = 0x00000008 | 0x00000010 | CREATE_NO_WINDOW   # DETACHED_PROCESS | CREATE_NEW_CONSOLE | CREATE_NO_WINDOW


def _no_window_children():
    if sys.platform != "win32":
        return
    import _winapi
    import ctypes
    if ctypes.windll.kernel32.GetConsoleCP() or getattr(_winapi.CreateProcess, "_no_window", False):
        return                                  # a console: its children share it, as they always did
    create = _winapi.CreateProcess

    def CreateProcess(name, command, process_attrs, thread_attrs, inherit, flags, *rest):
        return create(name, command, process_attrs, thread_attrs, inherit,
                      flags if flags & _OWN_CONSOLE else flags | CREATE_NO_WINDOW, *rest)
    CreateProcess._no_window = True
    _winapi.CreateProcess = CreateProcess


_no_window_children()


# --- No test reaches a real Anki ---------------------------------------------------------------------------------- #
# Every suite's AnkiConnect is a stand-in (a patched `urlopen`, Junban's helpers patched, an adapter's methods faked),
# so nothing listens on the AnkiConnect port while the tests run — unless Anki is open on this machine, with the user's
# own profile. A test whose patch closed before its thread's last request, or that faked all but one call, sent that
# request to a real Anki and stayed green (refused, it reads as "Anki is closed"): six such tries, 2026-10-20. So for
# the whole process a connection to the port is refused before it leaves — any host, through socket.connect /
# connect_ex (urllib, http.client, requests, a raw socket) and asyncio's Windows proactor — and remembered with the
# test running then, the thread and the test that started it, and where in the code. At each test's end every try
# not yet claimed fails that test (an error at its teardown naming each); one after the last test fails the run. The
# ports: AnkiConnect's own and the stand-in addresses the suites give it (nothing listens there: a try there is a patch
# that didn't hold). A test that must reach a real Anki (the live drills, DevTest only) carries the mark ANKI_PORT_MARK;
# the port is open only while that test runs, to its own code and the threads it started, never to a thread it leaves
# behind. A child process is its own interpreter, out of the guard's reach: every child starts with
# SURASURA_NO_ANKI_SYNC=1 (set for the run below; the app's Anki callers stay off under it), and a Python child of
# Surasura's code an unmarked test starts without it, whose settings give Anki's own port, is flagged as a try
# (Windows: the child watch's Popen wrapper; a test meeting "Anki closed" points its child at port 9). NO_PROXY=* for
# the run: a loopback proxy would carry a request to the port past the check. Not covered: code calling the C socket
# type's methods directly, and a child (not Python, or not caught by the check above) that reaches Anki anyway.
# Since TOOLS-322 (2026-11-27: train 98's smoke window reached a running Anki) every child a test starts but a marked
# test's own (subprocess and multiprocessing both start through _winapi.CreateProcess) also gets ANKI_CLOSED, the
# guarded ports: app/anki_connect answers a call to one "Anki closed" before a socket opens, whatever its switch or
# its settings. This process keeps it out (a with-lock ticket sets it): here the guard above refuses the port and
# names the try, which a quiet "closed" would hide. Not covered: a child started past _winapi (QProcess, os.spawn*).
# TORII_PORT is never opened, to a marked test neither: the local AnkiConnect-compatible service that listens there
# answers from the user's own collection with Anki shut, so no profile check of a drill's stands between. A marked
# test's child meets it closed too, and one that names its own closed ports keeps them and gets this one. The service's
# program is never started as a child (open_guard.py) but a stand-in inside the run's own temp folder.
ANKI_PORT_MARK = "anki_port"
TORII_PORT = 8770
ANKI_PORTS = frozenset({8765, TORII_PORT,      # AnkiConnect's (app/anki_connect.DEFAULT_URL), and the service's own
                        8766, 18765, 28765})   # the suites' stand-in anki_connect_url / junban_url addresses
_CONNREFUSED = 10061 if sys.platform == "win32" else 111            # what connect_ex answers for a closed port
_ANKI_TRIES = []          # [address, the test running then, thread, the test that started it, where, claimed]
_ANKI_OPEN = [None]       # the node id of the test carrying ANKI_PORT_MARK while it runs, else None
_STARTED_IN = "_surasura_started_in"                                # a thread's attribute: the test that started it
_PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AnkiPortRefused(ConnectionRefusedError):
    """A test tried the AnkiConnect port (refused by the test harness: a real Anki may be listening there)."""


def _test_now():
    return os.environ.get("PYTEST_CURRENT_TEST") or BETWEEN_TESTS


def _opted_in_now():
    """Whether a marked test is running and this is its own code: the main thread, or a thread it started."""
    node = _ANKI_OPEN[0]
    if node is None or _test_now().rsplit(" (", 1)[0] != node:
        return False
    thread = threading.current_thread()
    started_in = getattr(thread, _STARTED_IN, None)
    return thread is threading.main_thread() or (started_in is not None and started_in.rsplit(" (", 1)[0] == node)


def _anki_port_refuses(family, address):
    """Whether a connection to `address` goes to the AnkiConnect port, from anything but an opted-in test's own code;
    to TORII_PORT, from anything at all."""
    if family not in (socket.AF_INET, socket.AF_INET6) or not isinstance(address, tuple) or len(address) < 2:
        return False
    return address[1] == TORII_PORT or (address[1] in ANKI_PORTS and not _opted_in_now())




def _child_reaches_anki(env):
    """Whether a child's settings (its test root's settings.json, else this checkout's) give Anki's own port."""
    from urllib.parse import urlsplit
    path = os.path.join(env.get("SURASURA_TEST_ROOT") or _PROJECT, "settings.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        settings = {}
    try:
        from app import anki_connect
        return urlsplit(anki_connect.address(settings if isinstance(settings, dict) else {})).port == 8765
    except Exception:
        return True


def _check_python_child(command, env):
    """A Python child running Surasura's code, started by anything but an opted-in test without SURASURA_NO_ANKI_SYNC,
    whose settings point at Anki's own port: recorded as a try (the guard can't follow it into its process). A child
    of a test that turned the switch off on purpose to meet "Anki closed" reads a closed or stand-in port: not one."""
    parts = list(command) if isinstance(command, (list, tuple)) else [command]
    if not parts or not all(isinstance(x, (str, bytes, os.PathLike)) for x in parts):
        return
    parts = [os.fsdecode(x) for x in parts]
    first = parts[0] if len(parts) > 1 else (parts[0].split() or [""])[0]
    name = os.path.basename(first.strip('"')).lower()
    if not name.startswith("python") and os.path.normcase(first) != os.path.normcase(sys.executable):
        return
    env = env if env is not None else os.environ
    if env.get(NO_ANKI) or _opted_in_now() or not _SURASURA_CODE.search(" ".join(parts)):
        return
    if not _child_reaches_anki(env):
        return
    thread = threading.current_thread()
    _ANKI_TRIES.append([f"a child of Surasura's code with Anki's own port and no {NO_ANKI} (out of the guard's "
                        f"reach): {command!r}", _test_now(), thread.name, getattr(thread, _STARTED_IN, None),
                        _where(), False])


def _where():
    """The project's own frames nearest the try (innermost first): which code sent it."""
    frames = [f for f in traceback.extract_stack()[:-3]
              if f.filename.startswith(_PROJECT)
              and os.path.basename(f.filename) not in ("harness_guards.py", "network_guard.py")]
    return " <- ".join(f"{os.path.relpath(f.filename, _PROJECT)}:{f.lineno} {f.name}" for f in reversed(frames[-4:]))


def _anki_refused(address):
    thread = threading.current_thread()
    _ANKI_TRIES.append([address, _test_now(), thread.name, getattr(thread, _STARTED_IN, None), _where(), False])
    return AnkiPortRefused(f"the test harness refused a connection to the AnkiConnect port {address!r}: a test never "
                           f"reaches a real Anki (tests/harness_guards.py; mark {ANKI_PORT_MARK} if it must)")


def _guard_the_anki_port():
    if getattr(socket.socket.__dict__.get("connect"), "_anki_port_guard", False):
        return
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def connect(sock, address):
        if _anki_port_refuses(sock.family, address):
            raise _anki_refused(address)
        return real_connect(sock, address)

    def connect_ex(sock, address):
        if _anki_port_refuses(sock.family, address):
            _anki_refused(address)
            return _CONNREFUSED
        return real_connect_ex(sock, address)

    connect._anki_port_guard = connect_ex._anki_port_guard = True
    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    try:
        from asyncio.windows_events import IocpProactor        # asyncio's Windows loop connects past socket.connect
    except ImportError:
        return
    real_proactor_connect = IocpProactor.connect

    def proactor_connect(self, conn, address):
        if _anki_port_refuses(conn.family, address):
            raise _anki_refused(address)
        return real_proactor_connect(self, conn, address)
    IocpProactor.connect = proactor_connect


def _close_the_port_for_children():
    """Every child started while no marked test's own code runs gets ANKI_CLOSED (unless its environment names one);
    every child at all, TORII_PORT in it. Windows only, like the child watch: the suites run there (on GitHub too)."""
    if sys.platform != "win32":
        return
    import _winapi
    if getattr(_winapi.CreateProcess, "_anki_closed", False):
        return
    create, ports = _winapi.CreateProcess, ",".join(str(p) for p in sorted(ANKI_PORTS))

    def CreateProcess(name, command, process_attrs, thread_attrs, inherit, flags, env, *rest):
        env = dict(os.environ if env is None else env)
        if not _opted_in_now():
            env.setdefault(ANKI_CLOSED, ports)
        named = [p for p in (env.get(ANKI_CLOSED) or "").split(",") if p.strip()]
        if str(TORII_PORT) not in (p.strip() for p in named):
            env[ANKI_CLOSED] = ",".join(named + [str(TORII_PORT)])
        return create(name, command, process_attrs, thread_attrs, inherit, flags, env, *rest)
    CreateProcess._anki_closed = True
    _winapi.CreateProcess = CreateProcess


def _tag_threads():
    """Every thread remembers the test that started it, for the message when it tries the port after that test."""
    if getattr(threading.Thread.start, "_tagged_by_conftest", False):
        return
    start = threading.Thread.start

    def started(self):
        starter = threading.current_thread()
        inherited = None if starter is threading.main_thread() else getattr(starter, _STARTED_IN, None)
        try:
            setattr(self, _STARTED_IN, inherited or _test_now())
        except AttributeError:
            pass
        return start(self)
    started._tagged_by_conftest = True
    threading.Thread.start = started


NO_ANKI = "SURASURA_NO_ANKI_SYNC"
os.environ.setdefault(NO_ANKI, "1")      # the app's Anki callers stay off, in this process and every child it starts
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "*"       # no proxy carries a request to the port past the check
ANKI_CLOSED = "SURASURA_ANKI_CLOSED"                        # app/anki_connect.CLOSED_ENV (the harness loads first)
os.environ.pop(ANKI_CLOSED, None)                           # this process: the socket guard's, never a quiet "closed"
_guard_the_anki_port()
_close_the_port_for_children()
_tag_threads()


def _claim_anki_tries():
    """Every try not yet claimed, marked claimed -> one line each."""
    lines = []
    for attempt in list(_ANKI_TRIES):
        if attempt[5]:
            continue
        attempt[5] = True
        address, during, thread, started_in, where = attempt[:5]
        line = f"{address!r} during {during}, thread {thread!r}"
        if started_in and started_in.rsplit(" (", 1)[0] != during.rsplit(" (", 1)[0]:
            line += f" started in {started_in}"
        lines.append(line + (f", from {where}" if where else ""))
    return lines


# --- No Qt object used from another thread (Flake-P, 2026-11-10; tests/FLAKES.md) ----------------------------------- #
# A Qt object belongs to the thread that made it; used, stopped or deleted from another, Qt warns once — and the
# process may crash later, in whatever test runs then (the 3.0.0 cut's shard 1/8: Windows fatal 0xC0000005 one run in
# thirty, a parentless test timer deleted by a worker's collection). Qt's own message handler is the harness's: a
# cross-thread warning fails the test during which it came, naming it and the thread, at once and every time. Every
# message is still printed as Qt prints it. (The parentless objects themselves: tests/flake_lints.py.)
# Its price: a Python handler needs the interpreter's lock on whichever thread warns, a thread of Windows' pool inside
# Qt too, one of Qt's own locks held. So a test never drops a local socket (QLocalSocket) whose write can still fail:
# the drop holds the interpreter's lock as it waits for Qt's, and neither moves again (PIPE-HANG, tests/FLAKES.md).
# The app has no Python handler, and must have none: tests/qt/test_single_instance.py.
_QT_CROSS_THREAD = re.compile(r"another thread|different thread|outside the GUI thread|not the object's thread|"
                              r"event dispatcher has already been destroyed|threads started with QThread")
_QT_WARNINGS = []         # [message, the test running then, thread, claimed]
_QT_PREVIOUS = [None]


def _qt_message(kind, context, message):
    # never raises: an exception out of a Qt callback is PyQt6's qFatal, an abort (the shard-death class)
    try:
        if message and _QT_CROSS_THREAD.search(message):
            _QT_WARNINGS.append([message, _test_now(), threading.current_thread().name, False])
        previous = _QT_PREVIOUS[0]
        if previous is not None:
            previous(kind, context, message)
        else:                                   # Qt's own default: the message's text on stderr
            sys.stderr.write(f"{message}\n")
    except BaseException:
        pass


def _guard_qt_threads():
    """Qt's message handler, once per process (a checkout without PyQt6: nothing to guard)."""
    if getattr(_guard_qt_threads, "installed", False):
        return
    try:
        from PyQt6.QtCore import qInstallMessageHandler
    except ImportError:
        return
    _QT_PREVIOUS[0] = qInstallMessageHandler(_qt_message)
    _guard_qt_threads.installed = True


_guard_qt_threads()


# A Qt object Python owns (no parent) freed by the cycle collector is deleted on whichever thread's collection ran — a
# worker's too, and Qt says nothing (Qt 6.11: no warning, active timer or not); the process crashes later, natively,
# in whatever test runs then. The app parents its objects or keeps them until the GUI thread deletes them (bridge's
# `_pending`); a test's helpers needn't. So, as the Tk interpreters above: a collection on any thread but the main one
# deletes nothing: what it found is kept (gc.DEBUG_SAVEALL for that collection alone; CPython still runs its
# finalizers and weakref callbacks there, but frees no object's memory, a Qt object's included) until the main thread
# frees it — its next full collection (a test's own gc.collect()), or each test's teardown: the kept finds let go,
# then one collection on the main thread (what is garbage still is freed there; what a Qt registry handed back lives).
# The same hold for a collection of the main thread's that starts inside a paint (FLAKE-GEM, train 148's --all): a
# test's page left shown in a reference cycle (a stand-in page its row points back to) is garbage Qt still paints, and
# one freed by a collection an allocation started in its own paint (the Toggle's stone) is deleted mid-paint: the
# process died in the next draw (0xC0000005 in `paint_gem`). Kept, it goes at the next collection outside a paint.
# Not only a paint (FLAKE-GEM s2, train 149): any Python Qt virtual Qt is inside — an event filter (the tooltips' sees
# every event of the app), an `event()`, any `…Event` handler. One freeing the window of the event's own receiver
# (a test's guide left shown in its shell's cycle) leaves Qt to deliver that event to freed memory once the filter
# returns: an access violation, or 0xC0000409 when the freed memory gives a guarded call a bad target.
_WORKER_GARBAGE = []      # what workers' collections found, kept for the main thread
_GC_ON_WORKER = {}        # thread id -> (the debug flags before, gc.garbage's length) while its collection runs
_VIRTUALS = frozenset(("paint", "event", "eventFilter"))     # + every `…Event` handler (paintEvent, changeEvent, …)


def _in_a_qt_call():
    """Whether a Python Qt virtual is on this thread's stack (the collection's caller, one frame up from the callback):
    a paint or any `…Event` handler, an `event()`, an event filter, a delegate's or a scene item's `paint`."""
    try:
        f = sys._getframe(2)
    except ValueError:                          # (a collection started from the stack's top: no virtual under it)
        return False
    while f is not None:
        name = f.f_code.co_name
        if name in _VIRTUALS or name.endswith("Event"):
            return True
        f = f.f_back
    return False


def _worker_gc(phase, info):
    try:
        me = threading.get_ident()
        if phase == "start" and threading.current_thread() is threading.main_thread() and not _in_a_qt_call():
            if _WORKER_GARBAGE and info.get("generation") == 2:
                del _WORKER_GARBAGE[:]          # a full collection of the main thread's frees them, here (a test's
            return                              # gc.collect() frees what a worker found before it); a young one
            #                                     can't reach them (kept: the teardown's collection does)
        if phase == "start":
            _GC_ON_WORKER[me] = (gc.get_debug(), len(gc.garbage))
            gc.set_debug(_GC_ON_WORKER[me][0] | gc.DEBUG_SAVEALL)
            return
        if me not in _GC_ON_WORKER:
            return
        flags, start = _GC_ON_WORKER.pop(me)
        gc.set_debug(flags)
        found = gc.garbage[start:]
        del gc.garbage[start:]
        if found:
            _WORKER_GARBAGE.append(found)
    except BaseException:       # a callback's raise would surface in the collecting thread: never
        pass


def _free_worker_garbage():
    """On the main thread: what workers' collections found is let go and one collection frees it here — never a Qt
    object deleted by hand (one a Qt registry handed back to Python meanwhile is reachable again, and lives).
    -> how many objects were kept."""
    if not _WORKER_GARBAGE or threading.current_thread() is not threading.main_thread():
        return 0
    count = sum(len(batch) for batch in _WORKER_GARBAGE)
    del _WORKER_GARBAGE[:]
    gc.collect()
    return count


if _worker_gc not in gc.callbacks:
    gc.callbacks.append(_worker_gc)


def _claim_qt_warnings():
    lines = []
    for warning in _QT_WARNINGS:
        if not warning[3]:
            warning[3] = True
            lines.append(f"{warning[0]!r} during {warning[1]}, thread {warning[2]!r}")
    return lines


# --- No test writes this checkout's own settings.json (Flake-F3, 2026-11-15) ---------------------------------------- #
# With no test root, settings.json is the checkout's own (`path_utils.get_settings_path`: beside the user data, the
# project root in a source checkout) — run from Sonic's tree, his settings. In Kura-PR2's --all one was written there
# (`setup_seen`). So every write of it through `settings_manager._write_atomically` (save_settings, save_keys, the 2.x
# import: each writer of the file) is refused, and the file's stamp is read again after every test for any other
# route; either fails the test it happened in, naming the thread and the code — or, past the last test, the run.
# The leak itself: a window's settings service queues its writes (`SettingsWriter`, 0.25 s after the last), and the
# tests' `services.shutdown(0.5)` gives them half a second — under load a queued write (the setup wizard's
# `setup_seen`) landed after the test's root was gone. So every writer is known here, and each test's queued writes
# land in its own root before the root goes (`land_settings_writes`, at the start of `_guard_anki_port`'s end: it asks
# for the test's monkeypatch, so it ends before that undoes the root — in every suite, each suite's own root fixture).
_TREE_SETTINGS = os.path.join(_PROJECT, "settings.json")
_SETTINGS_WRITES = []     # [what, the test running then, thread, the test that started it, where, claimed]
_SETTINGS_REFUSED = None      # the threads already named (a WeakSet: a refused write is retried every 0.25 s, named
#                               once; never by ident, which Windows gives again to a later thread)
_WRITERS = None               # every SettingsWriter made (a WeakSet, filled by `_guard_tree_settings`)
LAND_WAIT_S = 10.0            # how long a test's end waits for its queued settings writes to land


def _settings_stamp():
    try:
        st = os.stat(_TREE_SETTINGS)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


_SETTINGS_STAMP = [_settings_stamp()]


def _changed_keys(path, to_save):
    """The keys `to_save` changes in the file at `path` (what a refused write would have written)."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            now = json.load(f)
    except (OSError, ValueError):
        now = {}
    now = now if isinstance(now, dict) else {}
    return sorted(k for k in to_save if now.get(k, object()) != to_save[k])


def _guard_tree_settings():
    from app import settings_manager
    real = settings_manager._write_atomically
    if getattr(real, "_tree_settings_guard", False):
        return

    def write(path, to_save, *args, **kw):
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(_TREE_SETTINGS):
            thread = threading.current_thread()
            if thread not in _SETTINGS_REFUSED:
                _SETTINGS_REFUSED.add(thread)
                _SETTINGS_WRITES.append([f"a write of {_changed_keys(path, to_save)}", _test_now(), thread.name,
                                         getattr(thread, _STARTED_IN, None), _where(), False])
            raise PermissionError(f"the test harness refused a write of this checkout's own settings.json "
                                  f"({_TREE_SETTINGS}): a test writes only its test root's (tests/harness_guards.py)")
        return real(path, to_save, *args, **kw)
    write._tree_settings_guard = True
    settings_manager._write_atomically = write
    global _WRITERS, _SETTINGS_REFUSED
    import weakref
    _WRITERS, _SETTINGS_REFUSED = weakref.WeakSet(), weakref.WeakSet()
    made = settings_manager.SettingsWriter.__init__

    def init(self, *args, **kwargs):
        made(self, *args, **kwargs)
        _WRITERS.add(self)
    settings_manager.SettingsWriter.__init__ = init


_guard_tree_settings()


def land_settings_writes(timeout=LAND_WAIT_S):
    """A test's end, before its root goes: every settings write still queued lands (in that root), up to `timeout`
    in all. -> the writers that didn't (a held lock past it): no longer waited for at a later test's end (one stuck
    writer would cost every test after it the wait); the guard names their write if it comes."""
    deadline = time.monotonic() + timeout
    late = []
    for writer in list(_WRITERS or ()):
        if writer.pending() and not writer.flush(max(0.0, deadline - time.monotonic())):
            late.append(writer)
            _WRITERS.discard(writer)
    return late


def _claim_settings_writes():
    """The refused writes not yet claimed, and a change of the file's stamp since the last look -> one line each."""
    stamp = _settings_stamp()
    if stamp != _SETTINGS_STAMP[0]:
        _SETTINGS_STAMP[0] = stamp
        _SETTINGS_WRITES.append([f"the file changed by another route (now {stamp})", _test_now(),
                                 threading.current_thread().name, None, "", False])
    lines = []
    for write in _SETTINGS_WRITES:
        if write[5]:
            continue
        write[5] = True
        what, during, thread, started_in, where = write[:5]
        line = f"{what} during {during}, thread {thread!r}"
        if started_in and started_in.rsplit(" (", 1)[0] != during.rsplit(" (", 1)[0]:
            line += f" started in {started_in}"
        lines.append(line + (f", from {where}" if where else ""))
    return lines


def _report_late_settings_writes(reporter):
    """The writes no test's end claimed (after the last test, a stopped run's teardown) -> how many."""
    late = _claim_settings_writes()
    for line in late:
        line = f"THIS CHECKOUT'S settings.json WRITTEN after its test had ended (refused): {line}"
        if reporter:
            reporter.write_sep("!", line, red=True)
            reporter.stats.setdefault("settings.json", []).append(line)
        else:
            print(line)
    return len(late)


@pytest.fixture(autouse=True)
def _guard_anki_port(monkeypatch):
    """Fail a test during which anything tried the AnkiConnect port (refused: a real Anki may be listening there) —
    its own code, a thread left by an earlier test, or a try in the gap before it — naming each try. And one during
    which anything opened a browser or a viewer (refused), a child of it included. And one that undid its own
    monkeypatch mid-test (its root put back). And one during which Qt warned of a Qt object used from another
    thread. And one during which this checkout's own settings.json was written. First, while the test's root is still
    set (`monkeypatch` ends after this), its queued settings writes land there."""
    yield
    land_settings_writes()
    undone, tries, opened = _claim_undone(), _claim_anki_tries(), _claim_opens()    # all claimed: none left to the next
    crossed, written = _claim_qt_warnings(), _claim_settings_writes()
    problems = []
    if written:
        problems.append("this checkout's own settings.json was written, or tried (refused): a test writes only its "
                        "test root's — a write queued on a settings service lands after the test's root is gone "
                        "unless the test waits for it (`flush`): " + "; ".join(written))
    if crossed:
        problems.append("Qt warned of a Qt object used from a thread other than its own (it can crash the process "
                        "later, in another test): give it a parent, delete it on its own thread, or hand the work to "
                        "the window's thread (bridge.Relay): " + "; ".join(crossed))
    if undone:
        problems.append("monkeypatch.undo() in a test undoes the harness's sandbox too (its SURASURA_TEST_ROOT was put "
                        "back; the conftests' other patches stay undone): scope the test's own patches with "
                        "`with monkeypatch.context() as patched:` instead: " + "; ".join(undone))
    if tries:
        problems.append("the AnkiConnect port was tried, or a child that could was started unguarded (refused or "
                        "flagged; a real Anki could have answered): " + "; ".join(tries))
    if opened:
        problems.append("a browser or a file viewer was opened (refused: a test never opens one on this desktop; "
                        "pass --no-open, or hand the code its own opener): " + "; ".join(opened))
    assert not problems, " | ".join(problems)


# --- No test opens a browser or a file viewer (2026-10-21) ---------------------------------------------------------- #
# Tests opened Journey and report pages — one under a test root — in Sonic's own Chrome and left them open. The guard
# (tests/open_guard_site/open_guard.py) refuses webbrowser's opens, os.startfile, QDesktopServices.openUrl and a browser
# or viewer started as a child, here and, through the Popen watch, in every Python child a test starts; each refused
# open is a line in the run's own log, read at each test's end. Only the log is shared: one rule, in one file.
def _load_open_guard():
    import importlib.util
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "open_guard_site")
    spec = importlib.util.spec_from_file_location("open_guard", os.path.join(folder, "open_guard.py"))
    module = sys.modules.get("open_guard")
    if module is None or getattr(module, "HERE", None) != folder:
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules["open_guard"] = module
    return module


_OPEN_GUARD = _load_open_guard()
_SURASURA_CODE = _OPEN_GUARD.SURASURA_CODE      # one rule for both guards: a child running Surasura's code
os.environ[_OPEN_GUARD.LOG] = os.path.join(os.path.dirname(os.environ["LOCALAPPDATA"]), "opened.jsonl")
_OPEN_GUARD.install(qt=True)
# The same folder in this process's own environment: a pool's workers start past the Popen watch, and take it from here.
os.environ["PYTHONPATH"] = _OPEN_GUARD.child_env(None)["PYTHONPATH"]
_OPENS_READ = [0]           # how far the log has been read


def _claim_opens():
    """The log's lines since the last claim -> one line each, naming the test, the route, what and where."""
    try:
        with open(os.environ[_OPEN_GUARD.LOG], "rb") as f:
            f.seek(_OPENS_READ[0])
            data = f.read()
    except OSError:
        return []
    complete = data[:data.rfind(b"\n") + 1]
    _OPENS_READ[0] += len(complete)
    out = []
    for raw in complete.decode("utf-8", "replace").splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            out.append(raw)
            continue
        out.append(f"{line.get('route')} {line.get('target')!r} during {line.get('test')} (pid {line.get('pid')}, "
                   f"thread {line.get('thread')!r}{', at ' + line['where'] if line.get('where') else ''})")
    return out


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    """The port open to a test carrying ANKI_PORT_MARK, from its set-up to its teardown (decided on the item itself, so
    a suite whose conftest loads mid-collection — `pytest modules` — reads it too)."""
    _ANKI_OPEN[0] = item.nodeid if item.get_closest_marker(ANKI_PORT_MARK) else None
    try:
        return (yield)
    finally:
        _ANKI_OPEN[0] = None


def pytest_configure(config):
    """Registers the opt-in mark (a historic hook: a conftest that loads late gets it too). tests/conftest.py, which
    has its own, calls configure_guards()."""
    configure_guards(config)


class _Header:
    """The SQLite in use, in pytest's header (a -q run prints none: run_tests.py says it for its own)."""
    def pytest_report_header(self):
        return _SQLITE


def configure_guards(config):
    if _REFUSAL:                                            # before any test: pytest prints it, exit 4
        raise pytest.UsageError(_REFUSAL)
    if _SQLITE_REFUSAL:
        raise pytest.UsageError(_SQLITE_REFUSAL)
    if not config.pluginmanager.has_plugin("surasura-header"):      # (two suites in one run: said once)
        config.pluginmanager.register(_Header(), "surasura-header")
    config.addinivalue_line("markers", f"{ANKI_PORT_MARK}: the test may reach the AnkiConnect port (a real Anki: the "
                            "live drills only); refused, and the test failed, for every other test")


def _report_late_anki_tries(reporter):
    """The tries no test's end claimed, each named -> how many."""
    late = _claim_anki_tries()
    for line in late:
        line = f"ANKI PORT TRIED after its test had ended (refused): {line}"
        if reporter:
            reporter.write_sep("!", line, red=True)
            reporter.stats.setdefault("anki port", []).append(line)
        else:
            print(line)
    return len(late)


def _say_tries_at_exit():
    """A try after the session's end (a daemon thread at interpreter exit): refused, and said on stderr."""
    for line in _claim_anki_tries():
        sys.stderr.write(f"ANKI PORT TRIED at interpreter exit (refused): {line}\n")


atexit.register(_say_tries_at_exit)


def _report_late_opens(reporter):
    """The opens no test's end claimed (after the last test, or by a child still running then) -> how many."""
    late = _claim_opens()
    for line in late:
        line = f"A BROWSER OR VIEWER OPENED after its test had ended (refused): {line}"
        if reporter:
            reporter.write_sep("!", line, red=True)
            reporter.stats.setdefault("opened", []).append(line)
        else:
            print(line)
    return len(late)


def _report_late_qt_warnings(reporter):
    """The cross-thread Qt warnings no test's end claimed (after the last test) -> how many."""
    late = _claim_qt_warnings()
    for line in late:
        line = f"A QT OBJECT WAS USED FROM ANOTHER THREAD after its test had ended: {line}"
        if reporter:
            reporter.write_sep("!", line, red=True)
            reporter.stats.setdefault("qt threads", []).append(line)
        else:
            print(line)
    return len(late)


def session_finish_guards(session=None):
    _free_worker_garbage()
    _free_tk_interpreters()     # what a still-running thread holds stays held, deleted at exit on this thread
    _end_leaked_children(_CHILDREN, grace_ms=0)     # an interrupted run's children: ended, nothing waited for
    reporter = session.config.pluginmanager.get_plugin("terminalreporter") if session is not None else None
    late = (_report_late_anki_tries(reporter) + _report_late_opens(reporter) + _report_late_qt_warnings(reporter)
            + _report_late_settings_writes(reporter))
    if late and session is not None and session.exitstatus == 0:
        session.exitstatus = 1  # a try or an open after the test loop (an interrupted run's, or at the session's end)


def pytest_sessionfinish(session, exitstatus):
    session_finish_guards(session)
