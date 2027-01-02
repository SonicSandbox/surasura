"""Setup's load, as the wizard runs it (Mado-O, Sonic 2026-10-30; `SetupWizard._load_*`; ONB-2, 2026-11-26: behind
the pages): after page 3's *Next* with folders, setup goes straight on while its one read runs, in order, the first
look (its count), the covers from disk (their count: the shows' tiles want them), the words (the window's own indexer,
its count read from its log) and the wait for page 2's Anki sync — each passed when there is nothing for it. Its load
screen shows only inside a page that waits on it (*Watching now*, *Your list*); *Stop* keeps what each step did; the
sort screen comes from *What are you watching right now?*'s *Next* and its *Done* goes on to *Your list*. The steps
are the services that own them: the window's chores, its covers' scan, page 2's sync.

What a wrong answer would cost a learner:
  * a setup stuck on a cover forever — a sync that never ran, an indexer that never ends, no covers to find;
  * a Stop that throws away the shows already read, or that leaves him on the load screen;
  * a count that never moves while 20,000 episodes are read;
  * a folder with nothing in it that leaves a blank cover instead of saying so on the page.

The wizard over its stand-in window (test_wizard's `make`) with the real store in a temp library; real Japanese
subtitles from tests/Test Resources/; the window's chores and covers stand-ins that record what they were asked.
"""
import os
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import library_store as ls
from app.qt import covers as qcovers
from app.qt import sort_screen
from app.qt import wizard_strings as S
from app.services import view_rows
from tests.qt.conftest import wait_until
from tests.qt.test_wizard import go_to, make  # noqa: F401  (`make`: the wizard, a stand-in window)
from tests.qt.test_wizard_sources import (LOOSE, SHOWS, SourcesApi, _fresh_look_state, _folder,  # noqa: F401
                                          _items, _pick, empty_library)
from tests.test_sources_scan import _drive


class Chores:
    """The window's chores as the load screen asks them: `index(force=True)` (started: None), its log's path, and
    whether an index ask is under way (`running`: set by an ask unless `runs` is False — nothing to read, an update
    waiting, a run that couldn't start)."""

    def __init__(self, log, answer=None, runs=True):
        self.log, self.answer, self.asked, self.runs = log, answer, [], runs
        self.running = False

    def index(self, force=False):
        self.asked.append(force)
        self.running = self.runs
        return self.answer

    def index_log(self):
        return self.log

    def indexing(self):
        return self.running


def _covers(shell, counts=((1, 2), (2, 2)), hold=None):
    """The window's `scan_covers(progress, then)`: a thread that counts `counts`, then ends (after `hold`, if set)."""
    asked = []

    def scan_covers(progress=None, then=None):
        asked.append(1)

        def run():
            for done, total in counts:
                progress(done, total)
            if hold is not None:
                hold.wait(10)
            then(len(counts))
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return t
    shell.scan_covers = scan_covers
    return asked


def _start(make, tmp_path, chores=True, runs=True, folders=1):
    """The wizard on page 3, `folders` folders picked; the window's chores (its log in `tmp_path`) set."""
    wiz, shell, api, settings, _m = make(api=SourcesApi())
    log = str(tmp_path / "indexer-window.log")
    if chores:
        shell.services.chores = Chores(log, runs=runs)
    go_to(wiz, "shows")
    _pick(wiz, _folder("anime", SHOWS), *([_folder("dramas", LOOSE, start=100)] if folders > 1 else []))
    return wiz, shell, log


def _screen(wiz):
    """The load screen: kept for the page that waits on the read (ONB-2: `wiz.waiting`), or over the wizard."""
    for screen in (wiz.waiting, wiz.covered):
        if isinstance(screen, sort_screen.LoadScreen):
            return screen
    return None


def _task(wiz):
    screen = _screen(wiz)
    return screen.task.text() if screen is not None else None


def _to_the_sort(wiz, shell, titles=("小林さんちのメイドラゴン", "ぼっち・ざ・ろっく！")):
    """The read's end, then *What are you watching right now?*'s *Next* (ONB-3): the sort screen over the wizard, as
    setup opens it now (the window's New arrivals stood in for: `_shows`)."""
    assert wait_until(lambda: wiz._read_done, 30)
    groups = _shows(*titles)
    shell._arrivals_view = SimpleNamespace(arrivals=groups[0].rows, arrival_groups=groups)
    go_to(wiz, "watching")
    wiz.skip()                                     # (the stand-in services read no shows: *None of these*, the sort)
    assert isinstance(wiz.covered, sort_screen.SortScreen)


def test_the_steps_run_in_order_each_with_its_count_then_the_sort_screen(make, empty_library, tmp_path, monkeypatch):
    """The look, then the covers (their count: the tiles want them), then the words (the window's indexer asked once,
    forced; its count read from its log), then — no sync running — the read's end, all behind the pages (no cover);
    *Watching now*'s *Next* brings the sort screen, which *Done* leaves for *Your list*."""
    wiz, shell, log = _start(make, tmp_path)
    with open(log, "w", encoding="utf-8") as f:                                # an earlier run's log, finished
        f.write("Indexer: 5000 of 5000\n")
    os.utime(log, (time.time() - 120, time.time() - 120))
    hold = threading.Event()
    asked = _covers(shell, hold=hold)
    wiz.next()
    assert wiz.covered is None and wiz.page.id == "order" and isinstance(_screen(wiz), sort_screen.LoadScreen)
    assert wait_until(lambda: _task(wiz) == S.LOAD_COVERS.format(done=2, total=2), 30)     # the look ended: covers
    assert asked == [1] and shell.services.chores.asked == []
    hold.set()
    assert wait_until(lambda: _task(wiz) == S.LOAD_INDEX_START, 5)                         # then the words
    assert shell.services.chores.asked == [True]
    QTest.qWait(1200)        # a window, kept on purpose: the earlier run's count must never show
    assert _task(wiz) == S.LOAD_INDEX_START, "never the earlier run's count"
    with open(log, "w", encoding="utf-8") as f:
        f.write("Indexer: starting (ja)\nIndexer: 3 of 7\n")
    assert wait_until(lambda: _task(wiz) == S.LOAD_INDEX.format(done=3, total=7), 5)
    assert not wiz._read_done
    shell.services.chores.running = False                                               # the indexer's run ended
    _to_the_sort(wiz, shell)
    assert wiz.page.id == "watching"
    # Mado-P: the sort screen covers the wizard by geometry, outside its layout; the wizard's minimum holds its room,
    # so the window's (`first_run._Cover`) never lets it be cut off
    need, hint = wiz.covered.minimumSizeHint(), wiz.minimumSizeHint()
    assert hint.width() >= need.width() and hint.height() >= need.height()
    QTest.mouseClick(wiz.covered.btn_done, Qt.MouseButton.LeftButton)
    assert wiz.covered is None and wiz.page.id == "level"


def test_enter_on_the_last_page_is_generate_as_the_button_says(make, empty_library, tmp_path, monkeypatch):
    """SETUP-ENTER: the sort's *Done* pressed, *Generate* says *Enter* — and Enter generates. Before, the sort screen's
    hide gave the keyboard to *Finish later*, where Enter does nothing. Enter on another button stays that button's."""
    wiz, shell, _log = _start(make, tmp_path, chores=False)
    wiz.next()
    _to_the_sort(wiz, shell)
    top = wiz.window()
    top.activateWindow()
    assert wait_until(lambda: wiz.covered.isAncestorOf(QApplication.focusWidget() or wiz) or
                      QApplication.focusWidget() is wiz.covered, 5), QApplication.focusWidget()
    QTest.mouseClick(wiz.covered.btn_done, Qt.MouseButton.LeftButton)
    assert wiz.page.id == "level" and QApplication.focusWidget() is wiz
    asked = []
    monkeypatch.setattr(wiz, "next", lambda: asked.append("next"))
    assert wait_until(lambda: wiz.settled() and wiz.waits() is None and wiz.btn_next.isVisible(), 10)
    assert wiz.btn_next.key.text() == S.KEY_ENTER and not wiz.btn_next.key.isHidden()
    wiz.btn_later.setFocus()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert asked == [], "Enter on *Finish later* is never *Generate*"
    wiz.setFocus()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert asked == ["next"]


def test_runs_that_keep_coming_end_the_step_after_three(make, empty_library, tmp_path):
    """The library changing all along keeps the indexer busy run after run: after three runs the step goes on
    whatever is left (the indexer finishes it behind the window) — never stuck."""
    wiz, shell, _log = _start(make, tmp_path)
    wiz.next()
    assert wait_until(lambda: _task(wiz) == S.LOAD_INDEX_START, 30)
    assert shell.services.chores.running
    wiz._indexed("zh")                                                         # another language's run: not this one
    wiz._indexed("ja")
    wiz._indexed("ja")
    QTest.qWait(200)        # a window, kept on purpose: two of three runs' ends must not end the read
    assert not wiz._read_done and wiz._load["step"] == "index"
    wiz._indexed("ja")
    assert wait_until(lambda: wiz._read_done, 5)


def test_no_indexer_no_covers_and_no_sync_pass_straight_to_the_sort_screen(make, empty_library, tmp_path):
    """Anki absent (page 2 never synced), no chores (indexing off), no covers to scan: each step is passed by."""
    wiz, shell, _log = _start(make, tmp_path, chores=False)
    assert not wiz._sync_running
    wiz.next()
    assert wait_until(lambda: wiz._read_done, 30)


def test_an_index_ask_that_brings_no_run_ends_the_step(make, empty_library, tmp_path):
    """The ask was taken but no run comes — nothing left to read, an update waiting to install, an indexer that
    couldn't start: no `indexed` ever arrives, and the step still ends by itself (the chores idle)."""
    wiz, shell, _log = _start(make, tmp_path, runs=False)
    wiz.next()
    assert wait_until(lambda: wiz._read_done, 30)
    assert shell.services.chores.asked == [True]


def test_the_last_step_waits_for_page_twos_sync_and_goes_on_when_it_ends(make, empty_library, tmp_path):
    wiz, shell, _log = _start(make, tmp_path, chores=False)
    wiz._sync_running = True                                                   # page 2's first sync, still running
    wiz.next()
    assert wait_until(lambda: _task(wiz) == S.LOAD_ANKI, 30)
    QTest.qWait(200)        # a window, kept on purpose: the read must not end while page two's sync runs
    assert not wiz._read_done
    wiz._synced_now()
    assert wiz._read_done and wiz.waiting is None


def test_stop_while_reading_keeps_what_came_in_and_goes_to_the_sorting(make, empty_library, tmp_path, monkeypatch):
    """*Stop* mid-look: the show already taken in stays, whole, in New arrivals, and the sort screen comes up at once
    after the look ends — no indexing or covers waited for."""
    reached, release = threading.Event(), threading.Event()
    taken = []
    real_take_in = ls.Store.take_in

    def take_in(self, root_id, found, *a, **kw):
        change = real_take_in(self, root_id, found, *a, **kw)
        taken.append(list(change.added) if change is not None else [])
        if len(taken) == 1:
            reached.set()
            release.wait(10)
        return change
    monkeypatch.setattr(ls.Store, "take_in", take_in)
    wiz, shell, _log = _start(make, tmp_path, folders=2)
    wiz.next()
    assert wait_until(reached.is_set, 30)
    go_to(wiz, "watching")                                                     # (it waits on the look: shown there)
    load = _screen(wiz)
    assert wiz.stack.currentWidget() is load
    QTest.mouseClick(load.btn_stop, Qt.MouseButton.LeftButton)
    assert not load.btn_stop.isEnabled() and wiz.reading.is_set()
    release.set()
    assert wait_until(lambda: wiz._read_done, 30)
    assert shell.services.chores.asked == []                                            # stopped: no indexing asked
    items = _items()
    assert taken[0] and sorted(i for i, *_r in items) == sorted(taken[0])
    assert {t for _i, t, _o, _r in items} == {"arrivals"}
    shows = wiz.by_id["shows"]
    assert len(shows.folders) == 1 and not shows.reading_line.isHidden(), \
        "page 3 keeps the folder never reached, listed for Back"


def test_stop_while_the_words_are_read_ends_the_wait_at_once(make, empty_library, tmp_path):
    """*Your list* waits on the words: its *Stop* ends the read there and then (the indexer goes on in the window),
    and the run ending later changes nothing."""
    wiz, shell, _log = _start(make, tmp_path)
    wiz.next()
    assert wait_until(lambda: _task(wiz) == S.LOAD_INDEX_START, 30)
    wiz._go(wiz.pages.index(wiz.by_id["level"]))
    assert wiz.stack.currentWidget() is _screen(wiz)
    QTest.mouseClick(_screen(wiz).btn_stop, Qt.MouseButton.LeftButton)
    assert wiz._read_done and wiz.waiting is None and wiz.stack.currentWidget() is wiz.stack.widget(wiz.index)
    wiz._indexed("ja")                                                         # the run ending later changes nothing
    shell.services.chores.running = False
    QTest.qWait(100)        # a window, kept on purpose: the run ending later must change nothing
    assert wiz._read_done and wiz.waiting is None and wiz.covered is None and wiz.page.id == "level"


def test_a_folder_with_nothing_to_read_ends_the_read_and_page_three_says_so(make, empty_library):
    """Nothing in the folder: the read ends with nothing waited for, no cover ever, and *Your shows* says why."""
    wiz, shell, _api, _settings, _m = make(api=SourcesApi())
    go_to(wiz, "shows")
    _pick(wiz, _drive("nothing-here"))
    wiz.next()
    assert wiz.covered is None and wiz.page.id == "order"
    assert wait_until(lambda: wiz.reading is None and wiz._read_done, 30)
    assert wiz.covered is None and wiz.waiting is None
    assert not wiz.by_id["shows"].reading_line.isHidden()
    assert _items() == []


def test_the_wizard_takes_no_press_while_it_is_covered(make, empty_library, tmp_path):
    """Next, Back, Skip and Enter do nothing under the cover: only its own Stop, and the sort screen's own keys."""
    wiz, shell, _log = _start(make, tmp_path, chores=False)
    wiz.next()
    _to_the_sort(wiz, shell)
    for act in (wiz.next, wiz.back, wiz.skip, wiz.enter):
        act()
        assert wiz.page.id == "watching" and isinstance(wiz.covered, sort_screen.SortScreen)
    assert wiz.covered.geometry() == wiz.rect()
    wiz.resize(wiz.width() - 40, wiz.height() - 30)
    assert wiz.covered.geometry() == wiz.rect()                                # it follows the wizard's size


class _Writer:
    """The window's writer, as `_load_sorted` reads it: `pending()` commands not yet saved."""

    def __init__(self, n):
        self.n = n

    def pending(self):
        return self.n


def test_the_cards_line_is_checked_only_once_the_sorts_places_are_saved(make, empty_library, tmp_path):
    """*Done* straight after the last key: D1's check (`sorted_offer`) waits until the writer has saved every place
    the sorting gave — never a check of the store before they landed, which would miss the line."""
    wiz, shell, _log = _start(make, tmp_path, chores=False)
    writer = shell.services.writer = _Writer(2)
    seen = []
    api = wiz.api
    real = api.sorted_offer
    api.sorted_offer = lambda language, ids: (seen.append(writer.n), real(language, ids))[1]
    wiz.next()
    _to_the_sort(wiz, shell)
    QTest.mouseClick(wiz.covered.btn_done, Qt.MouseButton.LeftButton)
    assert wiz.page.id == "level"
    QTest.qWait(300)        # a window, kept on purpose: nothing offered while two places are still being saved
    assert seen == []                                                          # two places still being saved
    writer.n = 0
    assert wait_until(lambda: seen == [0], 5)


def test_the_words_are_read_again_once_the_sorts_places_are_saved_before_the_cards_line(make, empty_library,
                                                                                        tmp_path):
    """ONB-FIX (the 3.0.20 cut's C14: *Your list* said *Counting your shows…* for good): the read's words step comes
    before the sort, while a plain folder's shows all wait in New arrivals, which the indexer doesn't count — so the
    sort's *Done*, once its places are saved, asks the window's indexer (forced) for the shows it put in Current, and
    only then looks for D1's line: never before the places landed (the indexer would read the store without them)."""
    wiz, shell, _log = _start(make, tmp_path, runs=False)
    chores = shell.services.chores
    writer = shell.services.writer = _Writer(2)
    order = []
    asked = chores.index
    chores.index = lambda force=False: (order.append(("index", force, writer.n)), asked(force))[1]
    real = wiz.api.sorted_offer
    wiz.api.sorted_offer = lambda language, ids: (order.append(("line", writer.n)), real(language, ids))[1]
    wiz.next()
    _to_the_sort(wiz, shell)
    order.clear()                                                              # (the read's own asks, before the sort)
    polled = []
    writer.pending = lambda: (polled.append(writer.n), writer.n)[1]
    QTest.mouseClick(wiz.covered.btn_done, Qt.MouseButton.LeftButton)
    assert wait_until(lambda: len(polled) >= 3, 5)                            # the worker waiting on the writer …
    assert order == []                                                         # … two places still being saved
    writer.n = 0
    assert wait_until(lambda: len(order) == 2, 5)
    assert order == [("index", True, 0), ("line", 0)]


# --- Mado-SB: *Show covers* in force before the sort pad ---------------------------------------------------------- #
class _Fetcher:
    """The window's online covers fetcher as `covers.ask` uses it: `on()` reads the switch from the settings as they
    stand (as `covers_online.Fetcher.on` does, before every request), `want` records what was handed on."""

    def __init__(self, settings):
        self.settings, self.wanted = settings, []

    def on(self):
        return self.settings.get().get("covers_download") is True

    def want(self, wants):
        self.wanted.extend(wants)
        return len(wants)


@pytest.fixture
def fetcher():
    made = []

    def install(settings):
        f = _Fetcher(settings)
        qcovers.use_fetcher(f, lambda ids: list(ids))          # (the store read stood in for: the ids handed on)
        made.append(f)
        return f
    yield install
    qcovers.use_fetcher(None)


def _shows(*titles):
    """Two titles as New arrivals hands them to the pad: generated covers (no picture yet), each its own work."""
    rows = []
    for i, title in enumerate(titles, start=1):
        fields = {f: None for f in view_rows.Arrival._fields}
        fields.update(key=f"w{i}", work_id=900 + i, item_ids=(i * 10, i * 10 + 1), rel_paths=(), title=title,
                      media="anime", media_word="video", group="new", cover_title=title, line="Ep 1–2", parts=(),
                      episodes=(), cover=(900 + i, "generated", None, None, False))
        rows.append(view_rows.Arrival(**fields))
    return (view_rows.ArrivalGroup("new", "New", tuple(rows), tuple(a.key for a in rows)),)


def _to_the_pad(wiz, shell):
    _covers(shell, counts=())
    wiz.next()
    _to_the_sort(wiz, shell)
    wiz.covered.set_groups(_shows("小林さんちのメイドラゴン", "ぼっち・ざ・ろっく！"))


def test_show_covers_on_is_written_before_the_read_so_the_sort_pad_asks_its_covers(make, empty_library, tmp_path,
                                                                                   fetcher):
    """Mado-SB (the release shots, F2): a first run, *Show covers* on (its default) — the page saved it only after
    the sort pad's *Done*, so the pad's titles were never asked online and showed plain tiles. *Next* with folders
    writes it before the read: the pad's titles are asked as they paint, never waiting on the pad (asked on a
    worker); *Done* writes nothing again (a second write would ask every title on screen once more)."""
    wiz, shell, _log = _start(make, tmp_path, chores=False)
    settings = shell.services.settings
    assert "covers_download" not in settings.data                       # a first run: nothing saved yet
    f = fetcher(settings)
    wiz.next()
    assert settings.data.get("covers_download") is True, "written as Next leaves the page, before the load"
    _to_the_sort(wiz, shell)
    wiz.covered.set_groups(_shows("小林さんちのメイドラゴン", "ぼっち・ざ・ろっく！"))
    assert wait_until(lambda: {w for w in f.wanted} >= {901}, 5), "the pad's top title asked online as it painted"
    QTest.mouseClick(wiz.covered.btn_done, Qt.MouseButton.LeftButton)
    assert wiz.covered is None and wiz.page.id == "level"
    assert [c for c in settings.calls if "covers_download" in c] == [{"covers_download": True}]
    assert [s for s in wiz.saves if s[0] == "shows"] == [("shows", {"covers": True})]


def test_show_covers_off_asks_nothing_online_on_the_sort_pad(make, empty_library, tmp_path, fetcher):
    """The network rule (CLAUDE.md §1): *Show covers* turned off on page 3 — written off before the read, and the
    pad's titles paint their generated covers with nothing handed to the fetcher."""
    wiz, shell, _log = _start(make, tmp_path, chores=False)
    settings = shell.services.settings
    f = fetcher(settings)
    page = wiz.page
    QTest.mouseClick(page.covers.switch, Qt.MouseButton.LeftButton)
    assert page.covers.switch.isChecked() is False
    assert "covers_download" not in settings.data, "the click alone writes nothing (Skip's contract: nothing written)"
    _to_the_pad(wiz, shell)
    assert settings.data.get("covers_download") is False
    wiz.covered.repaint()
    QTest.qWait(300)        # a window, kept on purpose: covers off, nothing may be asked online as the pad paints
    assert f.wanted == [] and qcovers._online["asked"] == set()
    QTest.mouseClick(wiz.covered.btn_done, Qt.MouseButton.LeftButton)
    assert [c for c in settings.calls if "covers_download" in c] == [{"covers_download": False}]


def test_show_covers_changed_after_an_early_write_is_written_again_by_next(make, empty_library, tmp_path):
    """Page 3 written once (as a read's *Next* writes it), then the switch turned off on the page: the next *Next*
    writes the off — the skip of a repeat never keeps a later choice from being saved."""
    wiz, shell, _log = _start(make, tmp_path, chores=False)
    settings = shell.services.settings
    wiz._save_shows(wiz.page)
    assert settings.calls[-1] == {"covers_download": True}
    page = wiz.page
    page.folders.clear()
    QTest.mouseClick(page.covers.switch, Qt.MouseButton.LeftButton)
    wiz.next()
    assert settings.calls[-1] == {"covers_download": False} and wiz.index == 3


def test_a_next_refused_while_the_last_links_still_come_writes_no_covers(make, empty_library):
    """Review (Mado-SB R1): *Next* refused — the last YouTube links still coming — writes nothing: a Skip after it
    (Skip writes nothing) never leaves `covers_download` on that the learner may yet turn off."""
    wiz, shell, _api, settings, _m = make(api=SourcesApi())
    go_to(wiz, "shows")
    page = wiz.page
    page.links_part.setVisible(True)
    page.links.setPlainText("https://www.youtube.com/watch?v=eFwn9e8IYsI")
    page.yt_risk.switch.set_quiet(True)
    wiz.fetching = {"links": 1}                                          # (the last fetch still running)
    try:
        wiz.next()
        assert page.refused_line.text() == S.YOUTUBE_BUSY
        assert "covers_download" not in settings.data and not [s for s in wiz.saves if s[0] == "shows"]
    finally:
        wiz.fetching = None


def test_a_covers_write_that_failed_is_tried_again_at_the_next_next(make, empty_library, tmp_path, monkeypatch):
    """Review (Mado-SB R2): the write raised (said in the bar) — the page's next *Next* writes it again, never skipped
    as a repeat of a write that never landed."""
    wiz = _start(make, tmp_path, chores=False)[0]
    settings = wiz.shell.services.settings
    real = wiz.api.save
    failed = []

    def save(service, page, answers, language):
        if page == "shows" and not failed:
            failed.append(page)
            raise OSError("settings.json is held by another program")
        return real(service, page, answers, language)
    monkeypatch.setattr(wiz.api, "save", save)
    wiz._save_shows(wiz.page)
    assert failed and "covers_download" not in settings.data
    wiz.page.folders.clear()
    wiz.next()
    assert settings.data.get("covers_download") is True and wiz.index == 3


def test_the_load_asks_the_real_windows_chores_never_an_attribute_the_window_lacks(qapp, tmp_path):
    """Kantan-B1 (its adversary's find, 2026-11-12): the load read `shell.chores`, which the real window doesn't have
    (its chores are its services'), so in the app the words step was passed by and setup never said *Reading the
    words*; the stand-in shells here had one. The load built on the real window finds the window's own chores."""
    from tests.qt.test_jobs_bar import World
    world = World(qapp, logs_folder=str(tmp_path / "logs"))
    try:
        assert not hasattr(world.win, "chores")
        run = sort_screen.LoadRun(world.win, lambda widget: None)
        assert run._chores() is world.services.chores and run._chores() is not None
    finally:
        world.close()


# --- Mado-FU2: *Use every core* asked at the load screen's first long read (Fresh-U 19a, Sonic 2026-11-13 yes) ----- #
def _core(wiz):
    screen = _screen(wiz)
    row = getattr(screen, "offer", None) if screen is not None else None
    return row if row is not None and not row.isHidden() else None


def test_fresh_u_use_every_core_is_asked_on_the_load_screen_once_a_read_is_long_and_saved_at_once(make, empty_library,
                                                                                                 tmp_path):
    """Why (Fresh-U 19a): page 3 asked a reading speed before anything was added. It is asked where reading happens:
    on the load screen, once the scan's count is long enough for every core to matter (`token_index.POOL_MIN_FILES`
    files: fewer are read by one process whatever it says), shown as saved, saved the moment it flips (the copy's and
    the indexer's pools after the scan read the key as they open), and kept on screen to the load's end; no visible
    line under it (its words in the hover)."""
    from app import token_index
    wiz, shell, log = _start(make, tmp_path)
    assert not hasattr(wiz.page, "every_core"), "page 3 no longer asks it"
    settings = shell.services.settings
    hold = threading.Event()
    asked = _covers(shell, hold=hold)
    wiz.next()
    assert wiz._load["step"] == "scan" and _core(wiz) is None
    wiz._load_said((token_index.POOL_MIN_FILES - 1, 3))
    assert _core(wiz) is None, "a short read never asks it"
    wiz._load_said((token_index.POOL_MIN_FILES, 3))                          # the look's count, as page 3 hears it
    row = _core(wiz)
    assert row is not None
    assert row.name.text() == S.EVERY_CORE and row.line.isHidden(), "no visible explainer line"
    assert row.switch.toolTip().endswith(S.EVERY_CORE_TIP) and not row.switch.isChecked()
    cores = lambda: [c for c in settings.calls if "use_every_core" in c]
    assert cores() == [], "shown as saved: nothing written by showing it"
    row.switch.click()
    assert cores() == [{"use_every_core": True}]
    assert wait_until(lambda: _task(wiz) == S.LOAD_COVERS.format(done=2, total=2), 30)   # the scan ended: still there
    assert _core(wiz) is row and asked == [1]
    hold.set()                                                                # on to the words: still there
    assert wait_until(lambda: _task(wiz) == S.LOAD_INDEX_START, 5)
    assert _core(wiz) is row and row.switch.isChecked()


def test_fresh_u_the_indexers_count_never_asks_it_too_late_to_help(make, empty_library, tmp_path):
    """Why (the adversary's F3): the indexer sizes its pool before its first count, so a switch offered then would
    speed nothing on screen; a short scan followed by a long index asks nothing."""
    from app import token_index
    wiz, shell, log = _start(make, tmp_path)
    _covers(shell, counts=())                                                 # (ONB-2: the covers come first)
    wiz.next()
    assert wait_until(lambda: _task(wiz) == S.LOAD_INDEX_START, 30)
    total = token_index.POOL_MIN_FILES * 10
    with open(log, "w", encoding="utf-8") as f:
        f.write(f"Indexer: starting (ja)\nIndexer: 3 of {total}\n")
    # Flake-F3 (#461's and train 36's red): written in the step's own clock tick, as it was there — the log's time is
    # the step's `since` to the nanosecond, every run (a float compare read it as an earlier run's log)
    at = wiz._load["since"]
    os.utime(log, ns=(at, at))
    assert wait_until(lambda: _task(wiz) == S.LOAD_INDEX.format(done=3, total=total), 5), \
        f"the screen says {_task(wiz)!r}; the log written {os.path.getmtime(log)!r}, " \
        f"now {time.time()!r}"
    assert _core(wiz) is None                     # (an offer would come in the very call that painted this count)


def test_fresh_u_the_scans_count_asks_it_too_and_only_once_shown_as_saved(qapp):
    """Why: a big library's first look (or its copy) is the first long read — the indexer comes after it, so a flip
    then counts for every file the words are read from; the switch is made once, whatever counts come after."""
    from app import token_index
    from app.qt import wizard
    made, covered = [], []
    run = sort_screen.LoadRun(None, covered.append, door="setup", long_read=made.append)
    screen = run.begin()
    try:
        run.said((token_index.POOL_MIN_FILES - 1, 2))
        assert made == []
        run.said(("copy", 10, token_index.POOL_MIN_FILES))
        run.said((token_index.POOL_MIN_FILES + 5, 3))
        assert made == [screen]
        outside = sort_screen.LoadRun(None, covered.append, door="again", long_read=made.append)
        outside.begin()
        outside.said((token_index.POOL_MIN_FILES * 10, 9))
        assert made == [screen], "Sort my library again never asks it (setup's own, as before)"
        row = wizard.SwitchRow(S.EVERY_CORE, "", S.EVERY_CORE_TIP)
        screen.add_offer(row)
        assert screen.offer is row and row.parent() is screen and not row.isHidden()
        items = screen.layout().count()
        again = wizard.SwitchRow(S.EVERY_CORE, "", S.EVERY_CORE_TIP)
        screen.add_offer(again)                                   # (F9) it takes the first one's place, no second gap
        assert screen.offer is again and screen.layout().count() == items and screen.layout().indexOf(row) == -1
    finally:
        run.ended = True
        outside.ended = True


def test_fresh_u_use_every_core_on_the_load_screen_shows_the_key_as_saved(make, empty_library):
    """Why (mutant M20): Settings › Content's row is the same key; on there, on here."""
    wiz, _shell, _api, settings, _m = make(api=SourcesApi(), data={"use_every_core": True})
    screen = sort_screen.LoadScreen()
    try:
        wiz._load_long(screen)
        assert screen.offer.switch.isChecked()
        assert not [c for c in settings.calls if "use_every_core" in c], "showing it writes nothing"
    finally:
        screen.deleteLater()
