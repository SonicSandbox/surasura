"""The Qt test harness (W2.1; the window's spec 07 §7.1, §7.3; the python-desktop stack pack's harness layer).

- **Offscreen:** `QT_QPA_PLATFORM=offscreen` is set before PyQt6 is imported: the window is built, wired and painted
  into images, and nothing opens on the developer's desktop. (Offscreen has no real fonts: assert properties, and read
  pixels for colours, never text widths.)
- **One QApplication** for the session, with the shell's look; after each test the look is put back (Blue, M) and any
  app-wide filter a test left is removed, so no test inherits another's state (the stack pack: anything held globally
  is per-test).
- **Per-test single instance:** each test gets its own pipe name (`SURASURA_INSTANCE_NAME`); its lock lives under the
  test's own root (the core conftest's `SURASURA_TEST_ROOT`), as does every file the window writes.
- **The freeze switch** (`SURASURA_FREEZE_MOTION=1`): tooltips and every timed look show at once.
- **Exceptions in slots** are caught and fail the test that raised them (PyQt6 would otherwise abort the process).
- The core conftest's network guard covers these tests too (loopback only).

Without PyQt6 (a 2.x checkout) the folder is skipped with its reason — **except on GitHub's runner**, where a missing
PyQt6 means the install step is wrong, and the run fails rather than going green with no window tested.
"""
import importlib.util
import os
import sys
import uuid

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_SCALE_FACTOR", "1")

HAVE_QT = importlib.util.find_spec("PyQt6") is not None
REASON = "PyQt6 is not installed: the 3.0 window's tests run on the 3.0 line (requirements.txt)"

if not HAVE_QT and os.environ.get("GITHUB_ACTIONS") == "true":
    raise RuntimeError("PyQt6 is missing on CI: the window's tests would be skipped and the run would pass untested")


def pytest_collection_modifyitems(config, items):
    if HAVE_QT:
        return
    here = os.path.dirname(os.path.abspath(__file__))
    skip = pytest.mark.skip(reason=REASON)
    for item in items:
        if str(item.fspath).startswith(here):
            item.add_marker(skip)


_errors = []
_POINTER = []


def _record(kind, value, tb):
    _errors.append((kind, value, tb))


@pytest.fixture(scope="session")
def qapp():
    from PyQt6.QtWidgets import QApplication
    from app.qt import style
    app = QApplication.instance() or QApplication(["surasura-tests"])
    from PyQt6.QtGui import QCursor
    _POINTER.append(QCursor.pos())                # where the session's pointer starts: each test starts there again
    sys.excepthook = _record
    style.apply(app, "night", "M", "ja")
    yield app


@pytest.fixture(autouse=True)
def _per_test_window_state(request, monkeypatch):
    """Every window test: its own instance name, the freeze switch on, no slot exception left unread; afterwards
    the windows closed, the look back to the defaults, stray app filters gone."""
    if not HAVE_QT:
        yield
        return
    monkeypatch.setenv("SURASURA_INSTANCE_NAME", f"surasura-test-{uuid.uuid4().hex[:12]}")
    monkeypatch.setenv("SURASURA_FREEZE_MOTION", "1")
    app = request.getfixturevalue("qapp")
    from PyQt6.QtCore import QCoreApplication, QEvent
    from app.qt import freeze, style
    freeze.set_frozen(None)
    _errors.clear()
    from app.qt import settings_page    # S5: a chapter's `attach` registers its controls; each test starts from none
    monkeypatch.setattr(settings_page, "CONTROLS", dict(settings_page.CONTROLS))
    from app.services import source_looks
    looks, made = source_looks.SourceLooks.__init__, []

    def made_looks(self, *a, **k):                # each window's source-folder looks (SRC W1b), waited for after
        looks(self, *a, **k)
        made.append(self)
    monkeypatch.setattr(source_looks.SourceLooks, "__init__", made_looks)
    from app.qt import star_ask                   # Surasura's star ask taken as seen (as the first mark's hint is in
    monkeypatch.setattr(star_ask.StarAsk, "_seen", lambda self: True)   # `test_drag.open_window`): a test's landed
    #                                               cards show no toast it didn't ask for; test_star_ask.py asks for it
    before = list(app.children())                 # (some children aren't hashable: compared by identity)
    switch = sys.getswitchinterval()
    yield
    from app.qt import shell as shell_module      # a test that ran `shell.main` / `prepare_process`: the window's idle
    if shell_module._IDLE_WIRED:                  # no longer told (a test loop wakes without resting: every later
        shell_module.unwire_idle()                # worker's step would wait `window_idle.CAP_S`)
    sys.excepthook = _record                      # ... and the process's hook and lock hand-over put back: the window's
    sys.setswitchinterval(switch)                 # own hook left in place hid every later test's slot exception from
    #                                               `qt_errors` and this teardown's check (tests/FLAKES.md, FLAKE-147)
    qt_bridge = sys.modules.get("app.qt.bridge")
    if qt_bridge is not None and hasattr(qt_bridge, "drop_answers"):
        qt_bridge.drop_answers()                  # before any window goes: an answer on its way lands on nothing (a
        #   window whose close was put off — a move or a job still pending — never ran its own drop)
    for w in app.topLevelWidgets():
        if _kept(w):                              # a screen a file builds once (`tests/qt/work_counts.py`'s `kept`)
            continue                              # and its popups: closed by its own module fixture at the file's end
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    # A question card whose window was destroyed without a close (the app's quit, as test_importers_window's Jiten test
    # does) never answered, so it stayed in `confirm._OPEN`: a later test reading that list met a deleted card
    # (tests/FLAKES.md, FLAKE-147). In the app that happens only as the process ends.
    confirm = sys.modules.get("app.qt.confirm")
    if confirm is not None:
        from PyQt6 import sip
        confirm._OPEN[:] = [card for card in confirm._OPEN if not sip.isdeleted(card)]
    # A closed window's looks end on their own thread once the look under way lets go: one still opening its store
    # after the test's root was gone wrote the run's own local data folder (a later test's guard failed). Waited for
    # here, while the root is still set; an idle one returns at once.
    for one in made:
        one.idle(10)
    # The same for the window's thread-pool workers (`bridge.run_in_worker`): a closed window's Needs you gather still
    # reading its seen file (`needs.seen_path` -> get_local_data_path) in the instant between pytest clearing
    # PYTEST_CURRENT_TEST and the harness setting it again met neither guard and made the run's own local data folder
    # (the next test's guard failed, about one run in four). Waited for as the app's quit waits (its answers dropped:
    # the window is gone), while the root is still set.
    qt_bridge = sys.modules.get("app.qt.bridge")
    if qt_bridge is not None:
        qt_bridge.wait_for_workers(10000)
    # A stones sheet whose build was under way when the answers were dropped never lands: forgotten, or every later
    # test's ask for it joined that build and started none (a loaded pool past the wait above: test_shell's S1 test;
    # tests/FLAKES.md). The app drops its answers only at its main window's close, as the process ends.
    stones = sys.modules.get("app.qt.stones")
    if stones is not None:
        for key in [k for k in stones._BUILDING if k not in stones._DEFERRED]:
            stones._BUILDING.pop(key, None)
    # A test's own filters and helpers parented to the app: only objects of classes written in Python (a test's or the
    # window's). Qt parents its own objects to the app as it goes (an input device on the first click, …); deleting
    # one of those corrupts Qt and crashes a later test (seen: a window made 80 tests on died in its constructor).
    for child in [c for c in app.children() if not any(c is b for b in before)]:
        if type(child).__module__.startswith("PyQt6"):
            continue
        try:
            app.removeEventFilter(child)
            child.deleteLater()
        except RuntimeError:
            pass
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if _POINTER:                                  # the one cursor put back where the session began: `QTest.mouseMove`
        from PyQt6.QtGui import QCursor           # moves it for good, and a test after one that left it over a list
        QCursor.setPos(_POINTER[0])               # met a hover it never made (train 18: r47 → the wheel's count)
    stones = sys.modules.get("app.qt.stones")
    if stones is not None:                        # (AD-13) a window that never painted nor went: its hold let go
        for token in list(stones._HELD):
            stones.release(token)
    if style.current()[:2] != ("night", "M"):
        style.apply(app, "night", "M", "ja")
    freeze.set_frozen(None)
    errors = list(_errors)
    _errors.clear()
    if errors and not getattr(request.node, "_qt_errors_expected", False):
        import traceback
        pytest.fail("an exception escaped a Qt slot:\n" + "".join(traceback.format_exception(*errors[0])))


@pytest.fixture(autouse=True)
def _space_not_measured(request, monkeypatch):
    """A Settings page a test builds never measures the disk for Tools' *Space* (S15) unless its file says
    `MEASURES_SPACE = True` (`test_settings_tools_space.py`): the real measure is a worker's answer that lands whenever
    its walk ends, and Space growing mid-test relaid the page under another file's assertions (L5f: a door row's
    height, red in the private copy's company only). The page's ask is held: Space stays at its *…*."""
    if not HAVE_QT or getattr(request.module, "MEASURES_SPACE", False):
        return
    from app.qt import bridge
    from app.services import tools_space
    tools_space.forget()                          # (a kept measure would paint without asking a worker)
    real = bridge.run_in_worker

    def held(fn, *args, **kwargs):
        if getattr(fn, "__module__", None) == "app.qt.settings_tools" and getattr(fn, "__name__", "") == "measure_space":
            return None
        return real(fn, *args, **kwargs)
    monkeypatch.setattr(bridge, "run_in_worker", held)


@pytest.fixture(autouse=True)
def _speech_not_read(monkeypatch):
    """YT3-ROW: a Settings page a test builds never asks Anki Miner about its speech model (`settings_live.read_speech`:
    YT3's gate, the computer's own Anki Miner found by `anki_miner.find`) — its answer lands whenever that check ends
    and greys *Hear auto-captions* under another file's assertions (a toggle pressed, Tab's chain), as Space's did.
    The row stays lit; `test_settings_hear_row.py` hands the page its own answers."""
    if not HAVE_QT:
        return
    from app.qt import settings_live
    monkeypatch.setattr(settings_live, "read_speech", lambda settings, language: None)


@pytest.fixture(autouse=True)
def _card_type_not_read(monkeypatch):
    """66 a: a Settings page a test builds with Connect on never asks this computer's Anki Miner for its card type
    (`settings_ch_cards`' read after the first build: `anki_miner_setup.card_type`) — its answer would land whenever
    that export ends and show Card's *front* under another file's assertions, as the speech read's did. No answer:
    the row stays hidden; `test_settings_ch_cards.py` hands the page its own."""
    if not HAVE_QT:
        return
    from app.services import anki_miner_setup
    monkeypatch.setattr(anki_miner_setup, "card_type", lambda settings, language: None)


def _kept(w):
    """A top-level a file keeps for its next test (`wc_keep`), or a popup / bubble parented to one."""
    while w is not None:
        if w.property("wc_keep"):
            return True
        w = w.parentWidget()
    return False


@pytest.fixture
def qt_errors(request):
    """A test that expects a slot to raise reads the errors here (and the harness doesn't fail it for them)."""
    request.node._qt_errors_expected = True
    return _errors


def logos_in(strip, timeout=60.0):
    """The phase strip's logos decoded and painted (`PhaseStrip._load_logos` draws them on a worker): every test that
    reads what the strip paints — its rings' pixels, its `paints` counts, a window's paint events — waits here first.
    On a busy machine (the full run, GitHub's runners) they land late, and their one paint is the strip still opening,
    not the change under test (alpha 3's cut: a setting-paint test and an at-rest ring test both read it). The ceiling
    is generous: it is only ever reached when they never come. -> True once they are in."""
    from PyQt6.QtWidgets import QApplication
    ok = wait_until(lambda: set(strip._pix) >= set(strip.logos), timeout)
    for _ in range(20):                                  # their repaint, done before the caller watches
        QApplication.processEvents()
    return ok


def needs_in(win, timeout=60.0):
    """Needs you's entries worked out for the view the window shows (`NeedsYou` gathers them on a worker): every test
    that watches a window's paint events waits here first. On a busy machine the first answer lands after the window
    opened, and its one paint — the *Needs you* tab shown with its count, the tab bar laid out again under it — is the
    window still opening, not the change under test (alpha 3's cut: two S19 tests saw the tab bar repaint, a4's
    `flake-probe.log`). A window without the controller (no library) has nothing to wait for. -> True once it is in."""
    from PyQt6.QtWidgets import QApplication
    ny = getattr(win, "needs_you", None)
    page = getattr(win, "page_widgets", {}).get("needs")
    if ny is None or page is None:
        return True
    ok = wait_until(lambda: ny.view is not None and ny.view is page.view_model and ny.gathers > 0
                    and not ny._running and not ny._again, timeout)
    for _ in range(20):                                  # its repaint, done before the caller watches
        QApplication.processEvents()
    return ok


@pytest.fixture
def qt_timer(qapp):
    """A QTimer of the test's own: `qt_timer()` makes one, stopped and deleted on the main thread at the test's end. A
    stand-in tick is never a bare `QTimer()` left to Python: a parentless Qt object in a reference cycle is destroyed
    by whichever thread's collection frees it — a worker's too, and a Qt object deleted off its own thread crashed the
    3.0.0 cut's shard 1/8 (Windows fatal 0xC0000005 in tests/qt/test_ankiconnect_install_part.py; tests/FLAKES.md)."""
    from PyQt6 import sip
    from PyQt6.QtCore import QTimer
    made = []

    def make():
        made.append(QTimer())
        return made[-1]
    yield make
    for timer in made:
        if not sip.isdeleted(timer):
            timer.stop()
            sip.delete(timer)


def wait_until(predicate, timeout=5.0):
    """Run the event loop until `predicate()` is true (or the time is up). -> its last answer."""
    import time
    from PyQt6.QtWidgets import QApplication
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.005)
    QApplication.processEvents()
    return predicate()


def own_folder_answers(monkeypatch, tmp_path, name, how=None):
    """a7: `own_folder.read` (and `read_how`, *Open its folder*'s, saying `how` it was reached: choice 24) answering
    with a real folder (a non-ASCII path, as the user keeps shows) and recording what each press asked it."""
    from app.services import own_folder
    there = tmp_path / "ユーザーの棚" / name
    there.mkdir(parents=True)
    asked = []
    monkeypatch.setattr(own_folder, "read", lambda opener, data, ids=(), rels=(), folders=():
                        asked.append((tuple(ids), tuple(rels), tuple(folders))) or str(there))
    monkeypatch.setattr(own_folder, "read_how", lambda opener, data, ids=(), rels=(), folders=():
                        (asked.append((tuple(ids), tuple(rels), tuple(folders))) or str(there), how))
    return str(there), asked
