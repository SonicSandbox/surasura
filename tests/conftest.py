
import csv
import importlib
import json
import os
import shutil
import sys
import threading
import time
import pytest
from unittest.mock import patch

# Ensure the project root is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.quiet_windows import quiet_windows
from tests.tk_on_github import skip_tk_tests
from tests.network_guard import around_a_test
# The guards every suite shares (each module suite's conftest imports them too): the real data roots, the gap
# between tests, Tk interpreters freed on the main thread, no child left running, no real Anki reached.
from tests.harness_guards import (_guard_real_local_data, _guard_anki_port,  # noqa: F401
                                  _clear_destroyed_default_root, pytest_collection, pytest_runtest_protocol,
                                  pytest_runtest_teardown, pytest_runtestloop, session_finish_guards,
                                  configure_guards)
# A test of the path level 0 runs pins itself there (`pytest.mark.usefixtures("level_0")`): the tree is at 2.
from tests.sentence_level import level_0, module_level_0  # noqa: F401

quiet_windows()                             # test windows open on a desktop of their own: never seen, never typed into

# tests/stress/ (real concurrency, many iterations, invariants only) is opt-in: `python run_tests.py --stress` sets
# SURASURA_STRESS; every other run — the default, --all's shards, GitHub's — leaves it out (tests/FLAKES.md).
collect_ignore = [] if os.environ.get("SURASURA_STRESS") else ["stress"]


def pytest_collection_modifyitems(items):
    skip_tk_tests(items)                    # GitHub's runner only: the Tk window tests run in the local --all


@pytest.fixture(autouse=True)
def network_guard():
    """Every test stays on this machine (the window's spec 07 §7.3; tests/network_guard.py): a connection or a name
    lookup past loopback is refused as the app meets it offline, and the test fails at its end naming the address.
    The fixture's value is the guard: a test that provokes a refusal on purpose reads `attempts`, then `forgive()`s."""
    yield from around_a_test()

@pytest.fixture
def test_resources_dir():
    """Returns the path to the 'tests/Test Resources' directory."""
    return os.path.join(os.path.dirname(__file__), "Test Resources")

@pytest.fixture
def ja_resources_dir(test_resources_dir):
    return os.path.join(test_resources_dir, "ja")

@pytest.fixture
def zh_resources_dir(test_resources_dir):
    return os.path.join(test_resources_dir, "zh")

@pytest.fixture(scope="session", autouse=True)
def mock_messagebox():
    """Globally mock tkinter.messagebox for all tests to prevent blocking dialogs."""
    with patch("tkinter.messagebox.showinfo"), \
         patch("tkinter.messagebox.showwarning"), \
         patch("tkinter.messagebox.showerror"), \
         patch("tkinter.messagebox.askyesno", return_value=True), \
         patch("tkinter.messagebox.askokcancel", return_value=True):
        yield


# No browser opens during a test run: tests/harness_guards.py refuses every way to open one (this process and every
# Python child) and fails the test that tried, naming it (2026-10-21). It replaces the silent session-wide mock of
# webbrowser.open / open_as_app that stood here: that reached no child, no os.startfile and no Qt, and hid the tests that
# opened a page. A test that only inspects the report passes open_browser=False (an analyzer child: --no-open).

@pytest.fixture
def project_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(autouse=True)
def _never_the_machines_tsubasa(monkeypatch):
    """Michi-NT2 (found by Mattias, #364): a tsubasa on this machine's PATH (a developer's `pip install tsubasa-sync`)
    was found by `fit_check.find_tsubasa` and run on a test's files (`test_lineup`'s trust test went red). No test sees
    it: a test hands its own (`tsubasa=`, `run=`) or stands in for `shutil.which` itself (a later monkeypatch wins)."""
    import shutil
    real = shutil.which

    def which(name, *args, **kwargs):
        if os.path.splitext(os.path.basename(str(name)))[0].lower() == "tsubasa":
            return None
        return real(name, *args, **kwargs)
    monkeypatch.setattr(shutil, "which", which)


@pytest.fixture(autouse=True)
def _no_gui_autoindex(monkeypatch):
    """Stop the dashboard from spawning a real background-indexer subprocess during tests.

    Constructing MasterDashboardApp runs update_ui_for_language(), which calls
    _maybe_launch_indexer(); that guard-checks this env var and no-ops. The indexer's own logic
    is covered directly by test_indexer.py (it calls indexer.main()), not via the GUI auto-launch."""
    monkeypatch.setenv("SURASURA_NO_AUTOINDEX", "1")


@pytest.fixture(autouse=True)
def _no_gui_anki_sync(monkeypatch):
    """Stop the dashboard's background Anki known-words sync from reaching a live Anki (and the
    developer's real collection) during tests. The sync itself is covered by test_anki_sync.py."""
    monkeypatch.setenv("SURASURA_NO_ANKI_SYNC", "1")


@pytest.fixture(autouse=True)
def _no_gui_update_check(monkeypatch):
    """Stop the dashboard's startup update check from calling the real GitHub API during tests.

    Constructing MasterDashboardApp starts check_updates_thread, which asks api.github.com for the
    latest release. Nothing failed because of it (a daemon thread that gives up silently offline),
    so it went unnoticed: every test that built the window made a live request, spending the
    developer's anonymous GitHub quota (60/hour) that the real app's own check also needs. The
    update logic is covered directly by test_update_checker.py with the HTTP layer patched."""
    monkeypatch.setenv("SURASURA_NO_UPDATE_CHECK", "1")


@pytest.fixture(autouse=True)
def _fresh_anki_miner_calls(monkeypatch):
    """Each test starts with no Anki Miner call under way (CONNECT-RACE: `anki_miner._CALLS` keeps the programs
    `start` left running, so a settings write beside one is `busy`): an earlier test's started call — a fake `Popen`
    with no `poll`, or a fake Anki Miner it never waited for — would answer for the next test. Only when the module is
    already loaded: nothing is imported for the tests that never reach it."""
    anki_miner = sys.modules.get("app.connect.anki_miner")
    if anki_miner is not None:
        monkeypatch.setattr(anki_miner, "_CALLS", anki_miner._Calls())


@pytest.fixture(autouse=True)
def _switch_interval_put_back():
    """A re-order host in this process lowers Python's switch interval while it lives (`replan_preview`'s
    `_share_the_window`, a hold of `window_idle`'s); a test that never stops its host would leave the rest of the run at
    1 ms, timed bounds included. Each test ends with no hold left, and the interval a host it left behind lowered put
    back, as the host's own stop would (`_leave_the_window`). A test's own interval is its own: the harness guards' gap
    probe sets 1 µs for the 200 tests after it, and putting 5 ms back there let its busy watcher hold the lock 5 ms at
    every release (its nested run 8 s → past its 300 s timeout)."""
    yield
    let_go_of_holds_left()


def let_go_of_holds_left():
    """(`_switch_interval_put_back`, after each test.) A re-order host's hold left behind let go (`window_idle`, the
    hand-over's one owner); a save's is its own — a thread's save still running lets go of it itself."""
    idle = sys.modules.get("app.services.window_idle")
    preview = sys.modules.get("app.replan_preview")
    if idle is not None and preview is not None:
        with idle._SWITCH_LOCK:
            left = [i for i in idle._holds if i == preview.WINDOW_SWITCH_S]
        for interval in left:
            idle.let_go(interval)


# The interaction hierarchy's strict run (HIER-DECLARE, K3; TheForge 3.0 timing-inspector SPEC v4 § 1.1): every test
# of the core suite keeps the ledger (`app/services/window_idle.py`) and counts its own thread starts
# (`tests/tiers_reconcile.py`). A test ends failed for a violation kept while it ran, on any thread — a job kind with no
# tier, a tier that isn't one, a thread started at an app site neither declared nor listed, a T2 step past its CPU. Work
# a Worker or a declared thread was given and never ended is written down by the survey run (SURASURA_TIERS_SURVEY)
# and fails only with SURASURA_TIERS_OPEN=fail: the s2 survey (3.0-dev 229679ed) found 175, every one a queue's own
# shut step `close` puts last (the card chips', the source looks', the numbers', title words', density's) or a read
# still running as its test ends — teardown timing, no work stranded; failing them would be a flake (HIER-DECLARE
# s2). The registry's own jobs end with their test's registry: never listed.
# A test that breaks one on purpose takes it (`take_violations`).
os.environ.setdefault("SURASURA_TIERS_STRICT", str(os.getpid()))   # (this process only: `window_idle.strict`)
_TIERS_LATE = []        # violations a thread of an earlier test kept after its end: the run fails for them, at its end


@pytest.fixture(autouse=True)
def _tiers_strict(request):
    from app.services import window_idle
    from tests import tiers_reconcile
    _TIERS_LATE.extend(window_idle.take_violations())      # (never the next test's: whose they were is unknown)
    window_idle.open_dispatches()
    with tiers_reconcile.counting():
        yield
    broke = window_idle.take_violations()
    left = [r for r in window_idle.open_dispatches() if r["queue"] != "registry"]
    if not os.environ.get("SURASURA_TIERS_SURVEY") and os.environ.get("SURASURA_TIERS_OPEN") != "fail":
        left = []
    survey = os.environ.get("SURASURA_TIERS_SURVEY")     # (a whole run's list, written down instead of failed: K6's)
    if not survey:
        window_idle.take_slow()                             # (kept for a survey only: never grown run-long)
    if survey:
        with open(survey, "a", encoding="utf-8") as f:
            f.writelines(f"violation\t{request.node.nodeid}\t{site}\t{what}\n" for what, site, _thread in broke)
            f.writelines(f"slow\t{request.node.nodeid}\t{site}\t{what}\n"
                         for what, site, _thread in window_idle.take_slow())
            f.writelines(f"open\t{request.node.nodeid}\t{r['site']}\t{r['queue']}\n" for r in left)
        broke, left = [], []
    if broke or left:
        pytest.fail("the interaction hierarchy's declarations broken (tests/test_tiers_declared.py):\n"
                    + "\n".join(f"  {what} - at {site} (thread {thread})" for what, site, thread in broke)
                    + "".join(f"\n  work left open: {r}" for r in left), pytrace=False)


@pytest.fixture(autouse=True)
def _replan_in_process(monkeypatch):
    """The fast re-plan preview's host in the test's own process (`replan_preview.open_host`), never a helper process:
    the suites' fake AnkiConnect is a patch of this process's `urlopen`, which a helper would never see. The helper
    itself is tested on its own (tests/test_replan_helper.py, against a fake Anki served on a loopback port)."""
    monkeypatch.setenv("SURASURA_REPLAN_IN_PROCESS", "1")


@pytest.fixture(autouse=True)
def _no_ui_timers(monkeypatch):
    """Stop GUI windows from leaving Tk `after` timers behind when a test destroys them.

    ContentImporterApp defers _initial_load by 100 ms and re-arms a 4 s _poll_word_stats. A test
    builds and destroys the window far inside that window, so the callbacks are still pending at
    destroy(): Tk drops the Tcl command with the interpreter, the timer fires anyway, and every
    construction leaves an "invalid command name ..._initial_load" firing into a dead interpreter
    for the rest of the session. Enough of them and the run dies mid-suite.

    A guard inside the callback cannot fix this — the callback is never invoked — so the window
    skips SCHEDULING them under this flag. Tests that want the deferred load call refresh_file_list()
    directly, which is what _initial_load does anyway."""
    monkeypatch.setenv("SURASURA_NO_UI_TIMERS", "1")


from app import library_store as _library_store_module
_REAL_SPAWN_MAINTAIN = _library_store_module.spawn_maintain


@pytest.fixture(autouse=True)
def _isolate_user_data_root(tmp_path_factory, monkeypatch):
    """Point every test at a throwaway data root.

    With SURASURA_TEST_ROOT unset, get_user_data_path() falls back to the PROJECT ROOT — so building
    a GUI in a test runs against the developer's REAL library: _sync_disk_to_manifest walks every
    content file, refresh_file_list inserts a Treeview row per file, and the real
    master_manifest.json is writable. On a large library that is a full disk walk plus thousands of
    row insertions per test, and it leaves real user data one bug away from being rewritten by a
    test run — which CLAUDE.md §4 forbids outright.

    8 of the 10 GUI test files never set this themselves. Setting it here makes that impossible
    instead of relying on each file remembering, for the same reason _isolate_token_store exists.
    Files that set it in their own setUp still win for the duration of the test; monkeypatch
    restores the original (unset) value afterwards either way.

    NOTE the env var is overloaded: it redirects bundled RESOURCES (get_base_path) as well as user
    data (get_user_data_path). So the sandbox has to carry the resources the app legitimately reads:
    without templates/ every report render fails with "Template file ... not found", and without
    samples/ seed_samples() copies nothing. Both are small (~270 KB total); anything larger should
    be symlinked or faulted in rather than copied per test."""
    root = tmp_path_factory.mktemp("user_root")
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for resource in ("templates", "samples"):
        src = os.path.join(project_root, resource)
        if os.path.isdir(src):
            shutil.copytree(src, str(root / resource))
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(root))


# One day for the whole run (`analyzer.drawn_day`, the redraw marker's day): a Generate's child and the test's own look
# read it from here, so a run crossing midnight never reads two days (tests/FLAKES.md, the midnight tests). Set once, in
# the environment, so every child a test starts inherits it.
os.environ.setdefault("SURASURA_TEST_DAY", time.strftime("%Y-%m-%d"))


@pytest.fixture(autouse=True)
def _no_tools_entry_from_the_shell(monkeypatch):
    """surasura.json (app/tools_entry.py) is written by a source checkout only when SURASURA_TOOLS_CLI is set, into
    HOUSEKI_TOOLS_DIR when that is set: a developer's shell carrying either would have every window and CLI test write
    it, possibly into the real shared tools folder. A test that wants them sets them itself; with SURASURA_TEST_ROOT
    the entry lands in <test root>/houseki-tools, and with neither tools_dir() raises under pytest."""
    monkeypatch.delenv("SURASURA_TOOLS_CLI", raising=False)
    monkeypatch.delenv("HOUSEKI_TOOLS_DIR", raising=False)


@pytest.fixture(autouse=True)
def _no_preview_feed_from_the_shell(monkeypatch):
    """🔥 Previews' switch (`update_checker.PREVIEW_FEED_ENV`) is set once per PC by the feed's own *Turn previews on
    here.cmd* (`setx`): a developer's shell carrying it would have every update check in a test read the real feed. A
    test that wants a feed sets it itself."""
    monkeypatch.delenv("SURASURA_PREVIEW_FEED", raising=False)


@pytest.fixture(autouse=True)
def _gentle_mark_let_go():
    """GEN-YIELD: a window's scheduler a test left behind (its `_current` reset by hand, a window never closed) would
    keep holding its Generate mark (`gentle.GENERATE_WAITS`, a lock this process holds), and every later Connect loop
    in the process would read it and wait for a Generate that never ends — a test that passes alone and fails in a
    shard's company. Let go after each test (only the mark: a window kept for several tests marks again if it must)."""
    yield
    locks = sys.modules.get("app.locks")
    gentle = sys.modules.get("app.services.gentle")
    if locks is None or gentle is None:
        return
    owner = (locks._registry.get(gentle.GENERATE_WAITS) or (None,))[0]
    mark = getattr(owner, "_mark", None)
    if mark is not None:
        owner._mark = None
        mark.release()


@pytest.fixture(autouse=True)
def _no_learners_anki_miner(tmp_path_factory, monkeypatch):
    """Never the learner's own Anki Miner folder (~/.anki_miner): since the journey v3 cut-over (J-CUT) every Generate's
    render and the render signature read its dictionaries and Kanjium copy (`own_dicts`), so a test would read this
    PC's — and sign with it. An Anki Miner home that doesn't exist, for this test and every process it starts; a test
    that needs one sets its own (`monkeypatch.setenv("ANKI_MINER_HOME", …)`)."""
    monkeypatch.setenv("ANKI_MINER_HOME", str(tmp_path_factory.getbasetemp() / "no-anki-miner"))


@pytest.fixture(autouse=True)
def _isolate_token_store(tmp_path_factory, monkeypatch):
    """Point the SQLite token store at a fresh temp dir per test, so analyzer runs never write to
    the real %APPDATA% store (and tests never couple through a shared DB)."""
    d = tmp_path_factory.mktemp("token_store")
    monkeypatch.setattr(
        "app.token_index.store_path_for",
        lambda language: str(d / f"token_store_{language}.db"),
        raising=False,
    )


@pytest.fixture(autouse=True)
def _no_destroyed_default_root():
    """A test that makes its root tkinter's default with `monkeypatch.setattr(tk, "_default_root", root)` right after
    `tk.Tk()` has it put back at teardown as `root` itself (Tk() had just made it the default), destroyed by then —
    nine files do. A later file's Font() or Variable() with no master then fails "application has been destroyed",
    but only when no other Tk was made in between: the core suite in shards met it (test_undo_logic after
    test_ignore_names). Before each test, a destroyed default root is cleared (before, not after: monkeypatch's own
    teardown, which puts it back, can run after any other fixture's)."""
    _clear_destroyed_default_root()


@pytest.fixture(autouse=True, scope="class")
def _no_destroyed_default_root_for_a_class():
    """The same before a test class's own set-up: a class that makes its root in `setUpClass` / `setup_class` (the
    Content Manager's layer-A tests) builds before any test's fixtures run, so a destroyed default root left by the
    file before it (test_connect_switch_gaps, in shards) failed all 23 of its tests "application has been destroyed"."""
    _clear_destroyed_default_root()




@pytest.fixture(autouse=True)
def store_helper_spawns(monkeypatch):
    """The library store's helper (`library_store.spawn_maintain`) is a DETACHED process: started by a test's
    Generate, Content Manager or dashboard, it would outlive the test and write into a test root being torn
    down. Each spawn is recorded here instead (the list is this fixture's value); a test that wants the real
    helper asks for `real_store_helper`."""
    from app import library_store
    calls = []
    monkeypatch.setattr(library_store, "spawn_maintain", lambda language, *extra: calls.append((language,) + extra))
    return calls


@pytest.fixture
def real_store_helper(store_helper_spawns, monkeypatch):
    """Undo `store_helper_spawns` for one test: `spawn_maintain` starts the real helper."""
    from app import library_store
    monkeypatch.setattr(library_store, "spawn_maintain", _REAL_SPAWN_MAINTAIN)


@pytest.fixture(scope="session", autouse=True)
def _guards_for_shared_windows():
    """The guards above — no UI timers, indexer, Anki sync or update check, no store helper (nor the store's idle
    trigger after Connect's or the command line's writes, in this process or one a test starts) — held for the whole
    session as well: a window a test class builds once (setUpClass) or a module fixture builds is made before any
    function fixture runs, so it had none of them. The Content Manager of test_content_manager_layer_a.py started
    the real store helper and its own worker thread: the helper built a store mid-test (sooner on a loaded machine),
    and from then on the samples flow's sync went to the worker while the test read NOW at once — it failed one run
    in two beside other test runs."""
    mp = pytest.MonkeyPatch()
    for name in ("SURASURA_NO_UI_TIMERS", "SURASURA_NO_AUTOINDEX", "SURASURA_NO_ANKI_SYNC",
                 "SURASURA_NO_UPDATE_CHECK", "SURASURA_REPLAN_IN_PROCESS", "SURASURA_NO_IDLE_EXPORT"):
        mp.setenv(name, "1")
    from app import library_store
    mp.setattr(library_store, "spawn_maintain", lambda language, *extra: None)
    yield
    mp.undo()


@pytest.fixture(autouse=True)
def _forget_names_tables():
    """The library's name tables a process applies (app/names.py) are read from the token store once and kept for a
    while — and every test has a store of its own (above). Forget them around every test, so one test's library never
    names another's words."""
    try:
        from app import names
    except Exception:
        yield
        return
    names.forget_library_tables()
    try:
        yield
    finally:
        names.forget_library_tables()


# Analyzer module state that a test (or analyzer.main()) can reassign, and which therefore has to
# be restored afterwards. Kept as a module constant so the guard test can assert it stays complete.
ANALYZER_MUTABLE_GLOBALS = (
    # rebound by tests that redirect the analyzer at a temp library
    "get_data_path", "get_user_files_path", "get_user_file",
    "RESULTS_DIR", "OUTPUT_CSV", "OUTPUT_STATS", "OUTPUT_PROGRESSIVE",
    # assigned by analyzer.main() from CLI flags
    "SANITIZE_JA", "SKIP_SINGLE_CHARS", "MIN_FREQ", "ONLY_I_PLUS_ONE", "ENSURE_AUDIO_EXAMPLE",
)


@pytest.fixture(scope="session", autouse=True)
def _real_analyzer_imported_first():
    """Import the REAL analyzer, anki_sync and token_index once, before any test class can mock
    `app.path_utils`.

    The dashboard-wiring tests patch `sys.modules['app.path_utils']` with a MagicMock for a whole
    class. If `_isolate_analyzer_module_state` below then imported the analyzer for the FIRST time
    under that mock, the analyzer's module-level `os.makedirs(get_user_file("results"))` ran on a
    MagicMock and created a real "MagicMock/" folder in the repo root. Invisible in a full run (the
    analyzer is already cached), it happened whenever such a file was run on its own. A session
    fixture runs before every class-level setUp, so the analyzer is always cached first.

    The same for the modules the wiring harness imports under that mock. The patch drops them from
    sys.modules when the class ends, but the `app` package keeps each as an attribute, and every
    later `from app import …` gets that one:
      * `app.anki_sync` binds `get_user_files_path` at import. The report's backlog labels then read
        nothing, and a backlog read (`sync_backlog`) wrote "MagicMock/…/anki_backlog.json" into the
        working folder — test_anki_sync_wiring.py, then test_anki_backlog_label.py.
      * `app.token_index`: `_isolate_token_store` patches the attribute, so a leftover one took the
        patch while a fresh import (`from app.token_index import …`) kept the real `store_path_for`.
    """
    for name in ("app.analyzer", "app.anki_sync", "app.token_index"):
        try:
            importlib.import_module(name)
        except Exception:
            pass
    yield


@pytest.fixture(autouse=True)
def _isolate_analyzer_module_state():
    """Keep the analyzer's module-level state from leaking between tests.

    Many analyzer tests reassign module attributes (get_data_path, RESULTS_DIR, OUTPUT_CSV, ...)
    and analyzer.main() mutates config globals (LOGIC via --context-min/max, SANITIZE_JA,
    SKIP_SINGLE_CHARS, MIN_FREQ, ONLY_I_PLUS_ONE, ENSURE_AUDIO_EXAMPLE) without restoring them.
    Snapshot and restore all of that around every test so the suite is order-independent.

    ADD ANY NEW `global` THAT main() ASSIGNS TO THE LIST BELOW. A missing one doesn't fail
    locally — it leaks into every later test in the session, which shows up as unrelated tests
    failing and the run getting slower and heavier the longer it goes.
    `test_analyzer_globals_are_isolated` guards this so the next one can't be forgotten.
    """
    import copy
    try:
        from app import analyzer
    except Exception:
        yield
        return

    attrs = list(ANALYZER_MUTABLE_GLOBALS)
    saved = {a: getattr(analyzer, a) for a in attrs if hasattr(analyzer, a)}
    saved_logic = copy.deepcopy(analyzer.LOGIC) if hasattr(analyzer, "LOGIC") else None
    try:
        yield
    finally:
        for a, v in saved.items():
            setattr(analyzer, a, v)
        if saved_logic is not None:
            analyzer.LOGIC.clear()
            analyzer.LOGIC.update(saved_logic)


# ==============================================================================================
# Diagnostic profiler — per-test cost, opt-in via SURASURA_TEST_PROFILE=<csv path>.
#
# Records duration, resident memory, thread count and OS handle count for EVERY test, and both
# flushes AND fsyncs each row before the next test starts. That matters: when the process dies of
# MemoryError, pytest dies while FORMATTING the failure, so its own output never names the test it
# reached. This file does.
#
# SURASURA_TEST_MEM_CEILING_MB (default 2048) ends the session cleanly once resident memory crosses
# the ceiling, so the diagnostic cannot itself reach the point of exhausting the machine.
#
# Reading the result: a genuine LEAK shows rss_mb climbing monotonically and never recovering,
# roughly independent of which tests run. A few heavy files show spikes that fall back afterwards.
# threads/handles climbing without bound points at GUI or subprocess objects being retained rather
# than at allocation size.
# ==============================================================================================

_PROF = {"file": None, "writer": None, "t0": None, "prev_rss": 0.0, "n": 0, "outcome": {}}

# Each test file's time (setup + call + teardown), written at the end of the session to SURASURA_TEST_TIMES when
# `run_tests.py --all` runs the core suite in shards: it packs the next run's shards by them.
_TIMES = {"path": os.environ.get("SURASURA_TEST_TIMES"), "files": {}}


def pytest_sessionfinish(session, exitstatus):
    session_finish_guards(session)
    if _TIERS_LATE:                 # (the interaction hierarchy: a violation kept after its test ended — the run fails)
        print("\nthe interaction hierarchy's declarations broken after their test ended (tests/conftest.py):\n"
              + "\n".join(f"  {what} - at {site} (thread {thread})" for what, site, thread in _TIERS_LATE),
              file=sys.stderr)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
    lints = sys.modules.get("tests.flake_lints")
    if lints is not None:           # (the sources the guards parsed, let go: pytest ends with five full collections, and
        lints._TREE.clear()         #  each walked every tree still kept: ~10 s a --guards process after its last test)
    if not _TIMES["path"]:
        return
    try:
        with open(_TIMES["path"], "w", encoding="utf-8") as f:
            json.dump(_TIMES["files"], f)
    except OSError:
        pass


def _init_proc_stats():
    """Bind the psapi/kernel32 calls once. Returns a callable, or None where unavailable.

    argtypes/restype are declared explicitly and NOT optional: with ctypes' defaults
    GetCurrentProcess returns c_int, which truncates the 64-bit pseudo-handle, and
    GetProcessMemoryInfo then fails and reports 0 MB for everything — a silently blind
    instrument, which is worse than none."""
    try:
        import ctypes
        from ctypes import wintypes

        class _PMC(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetProcessHandleCount.restype = wintypes.BOOL
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL

        handle = kernel32.GetCurrentProcess()

        def _stats():
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return (0.0, 0.0, 0)
            count = wintypes.DWORD(0)
            kernel32.GetProcessHandleCount(handle, ctypes.byref(count))
            return (pmc.WorkingSetSize / 1048576.0,
                    pmc.PeakWorkingSetSize / 1048576.0,
                    count.value)

        # Prove it works now rather than emitting a column of zeros for the whole run.
        if _stats()[0] <= 0:
            return None
        return _stats
    except Exception:
        return None


_PROC_STATS = _init_proc_stats()


def _proc_stats():
    """(rss_mb, peak_rss_mb, handle_count); zeros where the platform call isn't available.

    Deliberately NOT psutil — that would be a new dependency (CLAUDE.md §4)."""
    return _PROC_STATS() if _PROC_STATS else (0.0, 0.0, 0)


def pytest_configure(config):
    configure_guards(config)
    path = os.environ.get("SURASURA_TEST_PROFILE")
    if not path:
        return
    f = open(path, "w", newline="", encoding="utf-8")
    w = csv.writer(f)
    w.writerow(["n", "nodeid", "outcome", "secs", "rss_mb", "delta_mb", "peak_mb",
                "threads", "handles"])
    f.flush()
    _PROF["file"], _PROF["writer"] = f, w


def pytest_unconfigure(config):
    if _PROF["file"]:
        try:
            _PROF["file"].close()
        finally:
            _PROF["file"] = _PROF["writer"] = None


def pytest_runtest_logstart(nodeid, location):
    _PROF["t0"] = time.perf_counter()


def pytest_runtest_logreport(report):
    if _TIMES["path"]:
        path = report.nodeid.split("::")[0]
        _TIMES["files"][path] = _TIMES["files"].get(path, 0.0) + report.duration
    # Worst outcome across setup/call/teardown wins.
    if report.failed:
        _PROF["outcome"][report.nodeid] = "FAILED"
        if os.environ.get("GITHUB_ACTIONS") == "true":
            _say_now(report)
    elif report.skipped:
        _PROF["outcome"].setdefault(report.nodeid, "skipped")


def _wal_said(path):
    """Is the -wal at `path` whole: its frames, and what stands where the first that isn't this log's should -> text. A
    copy's `integrity_check` can't tell: SQLite reads a log up to such a frame and says ok, the commits after it gone."""
    with open(path, "rb") as f:
        data = f.read()
    size = 24 + int.from_bytes(data[8:12], "big")               # a frame: its head, then a page
    frames = range(32, len(data) - size + 1, size) if len(data) > 32 else ()
    for n, at in enumerate(frames, 1):
        if data[at + 8:at + 16] != data[16:24]:                 # the log's salts, in every frame of it
            return f"{len(frames)} frames; frame {n} isn't this log's: {data[at:at + 160]!r}"
    return f"{len(frames)} frames, each this log's"


def damaged_databases(folder):
    """What SQLite says of every database under `folder`, read from copies: its size and header beside its -wal and -shm,
    `integrity_check`, its -wal (`_wal_said`), the threads alive -> text. For a test that met "malformed"
    (tests/FLAKES.md): the file is gone with its runner, so the failure itself has to say what was wrong with it."""
    import sqlite3
    import tempfile
    said = [f"threads: {sorted(t.name for t in threading.enumerate())}", f"sqlite {sqlite3.sqlite_version}"]
    for where, _folders, names in os.walk(folder):
        for name in sorted(n for n in names if n.endswith((".db", ".sqlite"))):
            path = os.path.join(where, name)
            try:
                sizes = {s or "db": os.path.getsize(path + s) for s in ("", "-wal", "-shm") if os.path.exists(path + s)}
                with tempfile.TemporaryDirectory() as aside:
                    copy = os.path.join(aside, "copy.db")
                    for suffix in ("", "-wal"):
                        if os.path.exists(path + suffix):
                            shutil.copyfile(path + suffix, copy + suffix)
                    with open(copy, "rb") as f:
                        header = f.read(100).hex()
                    conn = sqlite3.connect(copy)
                    try:
                        check = [r[0] for r in conn.execute("PRAGMA integrity_check(20)")]
                    except sqlite3.DatabaseError as e:
                        check = repr(e)
                    finally:
                        conn.close()
                said.append(f"{path}\n  {sizes}\n  header {header}\n  integrity_check {check}")
                if sizes.get("-wal"):
                    said.append(f"  -wal: {_wal_said(path + '-wal')}")
            except OSError as e:
                said.append(f"{path}: {e!r}")
    return "\n".join(said)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """A failure on a malformed database says what its files were (`damaged_databases`), before the test's folder goes."""
    outcome = yield
    report = outcome.get_result()
    root = os.environ.get("SURASURA_TEST_ROOT")
    if report.failed and root and call.excinfo is not None and "disk image is malformed" in str(call.excinfo.value):
        report.sections.append(("the databases of a malformed read", damaged_databases(root)))


def _say_now(report):
    """(GitHub only.) A failed report printed as it happens, not only in pytest's closing summary: a shard whose
    process dies a moment later (twice after test_settings_store's teardown ERROR, flakes-2026-11-05 #5) never reaches
    that summary, and the error was lost both times."""
    try:
        text = report.longreprtext[-6000:]
        sys.__stderr__.write(f"\n--- {report.nodeid} ({report.when}) failed; said at once:\n{text}\n---\n")
        sys.__stderr__.flush()
    except Exception:                   # never in the way of the run
        pass


def pytest_runtest_logfinish(nodeid, location):
    writer = _PROF["writer"]
    if not writer:
        return
    secs = time.perf_counter() - (_PROF["t0"] or time.perf_counter())
    rss, peak, handles = _proc_stats()
    _PROF["n"] += 1
    writer.writerow([
        _PROF["n"], nodeid, _PROF["outcome"].pop(nodeid, "passed"),
        f"{secs:.3f}", f"{rss:.1f}", f"{rss - _PROF['prev_rss']:+.1f}", f"{peak:.1f}",
        threading.active_count(), handles,
    ])
    _PROF["file"].flush()
    try:
        # fsync, not just flush: a hard crash must not lose the row that names where we stopped.
        os.fsync(_PROF["file"].fileno())
    except OSError:
        pass
    _PROF["prev_rss"] = rss

    ceiling = float(os.environ.get("SURASURA_TEST_MEM_CEILING_MB", "2048"))
    if ceiling and rss > ceiling:
        pytest.exit(f"Memory ceiling reached: {rss:.0f} MB > {ceiling:.0f} MB "
                    f"(last test: {nodeid})", returncode=1)
