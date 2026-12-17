"""Booted first, on every PC (Haya-LD, 3.0.18, 2026-11-20): the window opens fully before the background starts,
the same on every machine.

The window is *booted* when Current's list, filled from what is on disk (a view that isn't the cached first screen),
has been drawn and its event loop has gone idle once after it — or `gentle.BOOT_MAX_S` after its first frame. Until
then `Services.start` — the Anki look and Connect's kick, the known-words sync, the journey check, the update check,
the chores (the indexer, the store's helper) — waits; then it starts once, and the scheduler hears it (`booted`).

What a wrong answer would cost: on a laptop (a 3.0.16 problem report) Current stayed blank 79 s while six background jobs
started beside it; held the other way, a window whose list never draws (a store that can't be read) would never sync,
mine or index at all. The duties are the bar's test's stand-ins (`tests/qt/test_jobs_bar.py`), the view a real
`view_rows` view; `boot_gate` is turned on here (the suites run with it off: SURASURA_NO_UI_TIMERS).
"""
import pytest
from PyQt6.QtWidgets import QApplication

from app.qt import applog
from app.services import gentle as gentle_module
from app.services import view_rows
from tests.qt.conftest import wait_until as _processed_until
from tests.qt.test_jobs_bar import World

STARTED = ("updates.begin", "automation.started", "chores.started")


class _Reader:
    """A library reader's shape for the boot: its newest view, nothing published by itself."""

    language = "ja"

    def __init__(self, view):
        self._view = view

    def view(self):
        return self._view

    def subscribe(self, cb):
        pass

    def subscribe_moves(self, cb):
        pass


def _view(loading):
    return view_rows.build({}, {}, {}, language="ja", mode="store", loading=loading)


@pytest.fixture
def lines(monkeypatch):
    said = []
    monkeypatch.setattr(applog, "log", lambda area, msg: said.append((area, msg)))
    return said


@pytest.fixture
def gated(qapp, tmp_path):
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    w.win.boot_gate = True
    yield w
    w.close()


def wait_until(predicate, timeout=5.0):
    """Run a real event loop (it blocks between events, so the dispatcher's `aboutToBlock` comes — the boot's idle;
    `processEvents` alone never blocks) until `predicate()` is true or the time is up."""
    import time
    from PyQt6.QtCore import QEventLoop, QTimer
    from PyQt6.QtWidgets import QApplication
    loop = QEventLoop(QApplication.instance())         # parented (FLAKES.md: never a bare Qt object), one per wait
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            QTimer.singleShot(20, loop.quit)
            loop.exec()
        return _processed_until(predicate, 0)
    finally:
        loop.deleteLater()


def _started(world):
    return [name for name in world.log if name in STARTED]


def _settle(ms=300):
    wait_until(lambda: False, ms / 1000)


def test_nothing_in_the_background_starts_before_the_list_from_disk_is_drawn(gated, lines):
    gated.services.library = _Reader(_view(loading=True))       # only the cached first screen so far
    gated.win.start_duties()
    _settle()
    assert _started(gated) == [] and not gated.services.boot.is_set()
    gated.win.show_library(_view(loading=True))
    _settle()
    assert _started(gated) == [], "the cached first screen is no boot: its list isn't from disk yet"
    gated.win.show_library(_view(loading=False))
    assert wait_until(lambda: set(_started(gated)) == set(STARTED))
    assert gated.services.boot.is_set()
    assert any(area == "shell" and msg.startswith("booted") and "after the process began" in msg
               for area, msg in lines), lines


def test_the_duties_start_once_however_many_views_come(gated, lines):
    gated.services.library = _Reader(_view(loading=True))
    gated.win.start_duties()
    for _ in range(3):
        gated.win.show_library(_view(loading=False))
        QApplication.processEvents()
    assert wait_until(lambda: "chores.started" in gated.log)
    _settle()
    assert [name for name in gated.log if name == "chores.started"] == ["chores.started"]
    assert len([m for a, m in lines if m.startswith("booted")]) == 1


def test_with_no_library_to_draw_it_boots_at_the_first_idle(gated, lines):
    gated.services.library = None                               # the library couldn't be opened (AD0-12)
    gated.win.start_duties()
    assert wait_until(lambda: "chores.started" in gated.log)


def test_a_list_that_never_draws_still_boots_at_its_limit(gated, lines, monkeypatch):
    monkeypatch.setattr(gentle_module, "BOOT_MAX_S", 0.3)
    gated.services.library = _Reader(_view(loading=True))
    gated.win.start_duties()
    assert wait_until(lambda: "chores.started" in gated.log)
    assert any("its limit passed" in msg for _a, msg in lines)


def test_the_scheduler_hears_the_boot_and_lets_background_work_go(gated, lines):
    from app.services import jobs
    g = gentle_module.Gentle(gated.registry, machine=lambda: (False, None), log=lambda line: None,
                             ).attach(watch=False)
    gated.services.gentle = g
    try:
        job = gated.registry.submit("arrivals-ja", "Counting new arrivals", start=lambda j: None, automatic=True)
        assert job.reason == gentle_module.WINDOW_FIRST, "booted first on a strong PC too"
        gated.services.library = _Reader(_view(loading=False))
        gated.win.show_library(_view(loading=False))          # a list from disk drawn before the first frame's call
        assert job.state == jobs.WAITING
        gated.win.start_duties()
        assert wait_until(lambda: job.state == jobs.RUNNING)
    finally:
        g.close()


def test_under_the_suites_switch_the_duties_start_as_before(qapp, tmp_path):
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    try:
        assert w.win.boot_gate is False
        w.start()
        assert wait_until(lambda: "chores.started" in w.log)
    finally:
        w.close()


def test_a_store_still_to_build_is_asked_for_before_the_boot(gated, lines):
    # why (the bench): the store's build is what the list from disk comes from — never held behind the boot
    asked = []
    gated.chores.build_store = lambda: asked.append("build_store")
    gated.services.library = _Reader(_view(loading=True))
    gated.win.start_duties()
    assert wait_until(lambda: asked == ["build_store"])
    assert _started(gated) == [], "only the build: the rest waits for the boot"


def _first_frame_flushed(world, monkeypatch):
    """The window's first frame flushed as main wires it (`first_frame` -> `start_duties`), its list from disk drawn,
    until it booted -> the calls `_warm_settings` had."""
    calls = []
    monkeypatch.setattr(world.win, "_warm_settings", lambda: calls.append(1))
    world.services.library = _Reader(_view(loading=False))
    world.win.first_frame.connect(world.win.start_duties)
    world.win.show_library(_view(loading=False))
    world.win._frame_flushed()                          # (the window is painted already: its flush, as paintEvent asks)
    assert wait_until(lambda: world.services.boot.is_set() and "chores.started" in world.log)
    _settle()
    return calls


def test_settings_is_warmed_once_the_window_has_booted(gated, lines, monkeypatch):
    # SETTINGS-OPEN 2: Settings' first open is lighter only if the booted window asks for the warm at all
    assert _first_frame_flushed(gated, monkeypatch) == [1]


def test_under_the_suites_switch_settings_is_not_warmed(qapp, tmp_path, monkeypatch):
    # The warm is the boot gate's: a window without it (the suites) imports nothing on a worker it didn't ask for
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    try:
        assert w.win.boot_gate is False
        assert _first_frame_flushed(w, monkeypatch) == []
    finally:
        w.close()


def test_the_warm_does_nothing_once_settings_is_made(gated, monkeypatch):
    # Settings made already: its modules are in and its icons drawn, so a warm would only spend a worker
    from app.qt import bridge
    ran = []
    monkeypatch.setattr(bridge, "run_in_worker", lambda *args, **kwargs: ran.append(args))
    gated.win.settings_page = object()                  # a stand-in: made
    gated.win._warm_settings()
    assert ran == []



def test_the_doors_modules_are_looked_for_once_the_window_booted(gated, monkeypatch):
    # YT-DOOR: + Add's *YouTube or bilibili…* shows only once the window looked for its module; the window asks after
    # its first frame, and in the app (a window with its duties) only once it booted, never beside the first view.
    from app.qt import windows
    asked = []
    monkeypatch.setattr(windows, "look", lambda: asked.append(gated.services.boot.is_set()))
    gated.services.library = _Reader(_view(loading=True))
    gated.win.start_duties()
    asked.clear()                                               # (a paint before the duties looked at once: no gate yet)
    gated.win._frame_flushed()                                  # the first frame, as `main`'s window gets it
    _settle()
    assert asked == [], "looked for before the window booted"
    gated.win.show_library(_view(loading=False))
    assert wait_until(lambda: asked), "the window never looked for the doors' modules"
    assert all(asked)
