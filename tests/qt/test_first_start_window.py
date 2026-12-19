"""FIRST-START (3.0.29; every word PROVISIONAL): the first start after an update that reads every file again, the way a
learner meets it — the real window, the real scheduler and its watcher (`services.gentle.Gentle`, its look sped up),
the jobs asked as the window's own duties ask them, every wait a real event loop.

What a wrong answer costs a learner: a window that shows the old list as if it were fresh while every file is read
again (marks and moves on numbers the update threw out), a slab that never gives way (a list held forever), Settings
blocked during a minutes-long re-read, or Anki's look and Connect started on top of the re-read (lib20k: not fresh at
28 minutes as 3.0.28 shipped).
"""

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app.qt import getting_ready, shell, strings
from app.services import gentle as G
from app.services import jobs as J
from app.services.jobs import JobRegistry
from app.services.status import StatusService
from tests.qt.test_boot_first import _view, wait_until
from tests.qt.test_jobs_bar import FakeAutomation, FakeChores, FakeController, FakeUpdates, QuietReader, set_up



class _Quiet:
    def sample(self):
        return 0.05


class World:
    """The window over stand-in duties, with a real scheduler attached before it is built — as `open_services` does —
    and the update's check already said yes (`reread_check` → `Gentle.reread`)."""

    def __init__(self, qapp, language, tmp_path, reread=True, saved=None):
        self.log = []
        self.registry = JobRegistry()
        self.services = shell.Services(registry=self.registry,
                                       status=StatusService(self.registry, reader=QuietReader(),
                                                            logs_folder=str(tmp_path / "logs")),
                                       controller=FakeController(self.log), updates=FakeUpdates(self.log),
                                       automation=FakeAutomation(self.log), chores=FakeChores(self.log))
        set_up(self.services)
        self.gentle = G.Gentle(self.registry, machine=lambda: (False, None), load=_Quiet()).attach()
        self.services.gentle = self.gentle
        self.gentle.on_reread(self.services.reread_changed)
        if reread:
            self.gentle.reread(language)
        state = str(tmp_path / shell.STATE_FILE)
        if saved is not None:                             # the window's size, place and tab from the last session
            shell.write_state(state, saved)
        self.win = shell.open_window(qapp, self.services, state_file=state)
        self.win.show()
        QApplication.processEvents()

    def boot(self):
        """The window's own boot: its duties started, the list from disk drawn (the scheduler's `ready`)."""
        self.win.start_duties()
        self.win.show_library(_view(loading=False))
        assert wait_until(lambda: self.services.boot.is_set(), 10)

    def submit(self, kind, automatic=True):
        started = []
        job = self.registry.submit(kind, kind.title(), start=lambda j: started.append(j), automatic=automatic)
        return job, started

    def close(self):
        self.win.close()
        self.services.shutdown(0.5)
        self.gentle.close()


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(G, "TICK_S", 0.05)
    monkeypatch.setattr(G, "REREAD_GENERATE_ASK_S", 0.5)


def _slab_on(win):
    return win.ready_screen is not None and win.pages.currentWidget() is win.ready_screen


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_whole_post_update_start_shows_the_slab_reads_first_then_gives_way_to_the_list(
        qapp, tmp_path, fast, language):
    w = World(qapp, language, tmp_path)
    try:
        win = w.win
        assert _slab_on(win), "the list pages show the slab from the first frame, never the old list as fresh"
        assert strings.READY_TITLE in win.ready_screen.title.text()
        assert win.ready_screen.help.toolTip() == strings.READY_HELP, "its ? says why"
        w.boot()
        generate, gen_started = w.submit("generate")              # the keeper's quiet Generate
        sync, sync_started = w.submit("anki-sync")                # the start's known-words sync
        assert wait_until(lambda: generate.state == J.WAITING and generate.reason == G.REREAD_WAIT, 5)
        assert sync.reason == G.REREAD_WAIT
        indexer, _ = w.submit("indexer")
        assert indexer.state == J.RUNNING, "the indexer goes first"
        # the indexer's count, as its log says it (the slab reads it on a worker every half second)
        win.ready_screen._count = lambda: (500, 2000)
        assert wait_until(lambda: "500 / 2,000" in win.ready_screen.stones.text(), 5)
        assert win.ready_screen.bar.total == 2000 and win.ready_screen.bar.done == 500, "the well's gem a quarter in"
        # Settings and Tools stay open meanwhile: their tab is Settings, the list tabs the slab
        QTest.mouseClick(win.ready_screen.settings_button, Qt.MouseButton.LeftButton)
        assert wait_until(lambda: win.current_tab() == "settings" and not _slab_on(win), 5)
        win.show_tab("current")
        assert _slab_on(win)
        QTest.mouseClick(win.ready_screen.tools_button, Qt.MouseButton.LeftButton)
        assert wait_until(lambda: win.current_tab() == "settings" and win.settings_page.side == "tools", 5)
        win.show_tab("current")
        assert _slab_on(win)
        QTest.keyClick(win, Qt.Key.Key_Escape)                     # the Qt guide: Esc never closes the main window
        assert win.isVisible() and _slab_on(win)
        indexer.finish(ok=True)
        assert wait_until(lambda: generate.state == J.RUNNING and gen_started, 5), "then the one warm Generate"
        assert wait_until(lambda: win.ready_screen.words.text() == strings.READY_LIST, 5)
        assert sync.state == J.WAITING, "the rest still waits for the fresh list"
        generate.finish(ok=True)
        assert wait_until(lambda: not _slab_on(win), 5), "the slab gives way to the list by itself"
        assert win.pages.currentWidget() is win.page_widgets["current"]
        assert wait_until(lambda: sync.state == J.RUNNING and sync_started, 5), "the circles wake"
        assert G.rereading() is None
    finally:
        w.close()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_open_my_list_anyway_shows_the_list_and_the_hold_goes_on(qapp, tmp_path, fast, language):
    w = World(qapp, language, tmp_path)
    try:
        w.boot()
        generate, _ = w.submit("generate")
        QTest.mouseClick(w.win.ready_screen.anyway_button, Qt.MouseButton.LeftButton)
        assert w.win.pages.currentWidget() is w.win.page_widgets["current"], "the list as it was, at once"
        w.win.show_tab("finished")
        w.win.show_tab("current")
        assert not _slab_on(w.win), "for the rest of this start"
        assert generate.state == J.WAITING and G.rereading() == G.FILES, "the press never releases the hold"
    finally:
        w.close()


@pytest.mark.parametrize("tab", ["current", "finished"])
def test_the_slab_shows_over_the_tab_the_last_session_saved(qapp, tmp_path, fast, tab):
    # why: every learner's window restores its last tab after it is built; that restore put the old list back over
    # the slab (found by the shots: the flow test's window had no saved state)
    w = World(qapp, "ja", tmp_path, saved={"version": shell.STATE_VERSION, "geometry": [80, 80, 1280, 820], "tab": tab})
    try:
        assert w.win.current_tab() == tab
        assert _slab_on(w.win), "the slab, never the old list as fresh"
        w.boot()
        assert _slab_on(w.win)
    finally:
        w.close()


def test_a_normal_start_has_no_slab(qapp, tmp_path, fast):
    w = World(qapp, "ja", tmp_path, reread=False)
    try:
        assert w.win.ready_screen is None
        w.boot()
        generate, _ = w.submit("generate")
        assert generate.state == J.RUNNING
    finally:
        w.close()


def test_the_start_look_at_anki_and_connect_wait_for_the_reread(qapp, tmp_path, fast, monkeypatch):
    # why: Anki's look syncs AnkiWeb and kicks Connect, whose own Generate would race the re-read
    w = World(qapp, "ja", tmp_path)
    looks = []
    try:
        monkeypatch.setattr(w.services, "_opening_look", lambda session: looks.append(session))
        monkeypatch.setattr(w.services, "_session_settings", lambda: {"connect_enabled": True})
        w.services.started = True
        w.services._opening_look_unless_paused({"connect_enabled": True})
        assert looks == [] and w.services._look_after_reread, "held, never dropped"
        w.boot()
        indexer, _ = w.submit("indexer")
        indexer.finish(ok=True)
        assert wait_until(lambda: G.rereading() is None, 5)
        assert wait_until(lambda: len(looks) == 1, 5), "the start's look once the re-read ends, once"
    finally:
        w.close()


def test_a_look_held_by_the_reread_goes_to_the_wizard_when_setup_is_up_at_its_end(qapp, tmp_path, fast, monkeypatch):
    # why: the re-read ending while the setup wizard is up dropped the held look (and the start's owed sync) — the
    # wizard's close (B-10, `setup_ended`) now runs it, once
    w = World(qapp, "ja", tmp_path)
    looks = []
    try:
        monkeypatch.setattr(w.services, "_opening_look", lambda session: looks.append(session))
        monkeypatch.setattr(w.services, "_session_settings", lambda: {"connect_enabled": True})
        w.services.started = True
        w.services._opening_look_unless_paused({"connect_enabled": True})
        w.services.setup_open.set()                               # the wizard came up meanwhile
        w.boot()
        indexer, _ = w.submit("indexer")
        indexer.finish(ok=True)
        assert wait_until(lambda: G.rereading() is None, 5)
        assert wait_until(lambda: w.services._look_after_setup, 5), "handed to the wizard's close, never dropped"
        assert looks == [] and not w.services._look_after_reread
        w.services.setup_ended()
        assert looks and len(looks) == 1, "the wizard's close runs the start's look, once"
    finally:
        w.close()


def test_the_estimate_waits_for_a_rate_then_counts_the_list_too():
    assert getting_ready.estimate([], 2000, 100.0) == (0, None)
    early = [(100.0, 0), (105.0, 300)]
    assert getting_ready.estimate(early, 2000, 105.0) == (300, None), "no guess before the count is 15 s old"
    samples = [(100.0, 0), (110.0, 500), (120.0, 1000)]          # 50 files a second
    done, left = getting_ready.estimate(samples, 2000, 120.0)
    assert done == 1000 and left == pytest.approx(1000 / 50 + 0.5 * 2000 / 50)
    stalled = [(100.0, 1000), (120.0, 1000)]
    assert getting_ready.estimate(stalled, 2000, 120.0) == (1000, None), "no files read: no time told"
    assert getting_ready.say_took(274) == "4 min 34 s" and getting_ready.say_took(38) == "38 s"
    assert getting_ready.say_left(30) == "< 1 min" and getting_ready.say_left(185) == "≈ 3 min"


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("size", ["S", "L"])
def test_the_slab_shows_each_stage_as_the_mock_draws_it(qapp, language, size):
    """The mock's A: the stones move cut -> ring -> rock as the stages go, the well fills with the count, the two
    figures only once a time can be told (never a guess before READY_GUESS_AFTER_S), the list's stage in words; it
    paints at the smallest and largest text size in both languages' fonts."""
    from app.qt import style
    was = style.current()
    style.apply(qapp, was[0], size, language)
    now = [100.0]
    screen = getting_ready.GettingReady("3.0.29", clock=lambda: now[0])
    try:
        screen.resize(900, 700)
        assert screen.stones.marks == ("cut", "ring", "rock", "rock") and screen.bar.total == 0
        assert screen.words.text() == strings.READY_READING and screen.figures.isHidden()
        screen.counted((400, 2000))
        assert "400 / 2,000" in screen.stones.text() and screen.bar.share() == pytest.approx(0.2)
        assert screen.words.text() == strings.READY_READING_N.format(total=2000), "no guess before 15 s"
        for i in range(1, 21):                                   # the indexer's line every second: 50 files a second
            now[0] = 100.0 + i
            screen.counted((400 + 50 * i, 2000))
        assert not screen.figures.isHidden() and screen.words.isHidden()
        assert screen.percent.text() == "70 %" and screen.left.text() == getting_ready.say_left(600 / 50 + 1000 / 50)
        now[0] = 150.0                                           # a stall (one big file), then one more file
        screen.counted((1401, 2000))
        assert not screen.figures.isHidden(), "a stall never takes the figures back to *Reading N files*"
        assert screen.left.text() == getting_ready.say_left(600 / 50 + 1000 / 50), "the last time told is kept"
        screen.grab()                                            # paints: the stones, the well and its gem
        screen.show_stage(getting_ready.LIST)
        assert screen.stones.marks == ("cut", "cut", "ring", "rock") and screen.bar.share() == 1.0
        assert screen.words.text() == strings.READY_LIST and screen.figures.isHidden()
        screen.counted((2000, 2000))
        assert screen.stones.marks[2] == "ring", "a late count never takes the list's stage back"
        assert [c.toolTip() for c in screen.chips] == [strings.READY_WAITS_TIP] * 4
        screen.grab()
    finally:
        screen.deleteLater()
        style.apply(qapp, *was)
