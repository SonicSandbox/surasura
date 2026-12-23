"""Settings' store rows (W3.3 P6; `app/qt/settings_store.py`), and the Connect watermarks a write that
turns Connect on asks for (Michi's W-A7, the intent keeper's B2: `resume_connect`).

What a wrong answer would cost: *Soon starts after* or *Mine automatically* written into settings.json (they are the
library's own values: the store's meta, through the window's writer, never the file); a value shown that the library
doesn't hold, or a field that looks writable with no library behind it; a refused write left showing as if saved; a
repaint on every view (S19); Settings' automation row (or the wizard's *Make cards for me*) turning Connect on without
moving its watermarks — then everything placed while it was off would be mined at once (G1.1-2).

The page is the real `SettingsPage` over the settings recorder of `test_settings_page`; the library is a stand-in
reader (its options and a view) and a stand-in writer recording `set_options` — the writer's own store path is
`tests/test_services_moves.py`'s.
"""
import threading
from collections import namedtuple
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication

from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_page as sp
from app.qt import settings_store as store_rows
from app.qt import settings_strings as S
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, EVERYTHING, Recorder, change

Row = namedtuple("Row", "tier episodes")
View = namedtuple("View", "rows")


def _view(now=3, soon=2):
    return View(tuple([Row("now", ("e1", "e2"))] * now + [Row("soon", ("e3",))] * soon))


class Reader:
    def __init__(self, options=None, view=None):
        self._options = dict(options or {})
        self._view = view if view is not None else _view()

    def options(self):
        return dict(self._options)

    def view(self):
        return self._view


class Writer:
    def __init__(self, refuse=False, reason=None):
        self.calls = []
        self.refuse = refuse
        self._reason = reason

    def set_options(self, **kw):
        self.calls.append(kw)
        return None if self.refuse else len(self.calls)

    def reason(self):
        return self._reason


class Heard(QObject):
    library_changed = pyqtSignal(object)


class Switched(QObject):
    library_switched = pyqtSignal()               # the shell's: another language's library shown (its own bridge)


class Bar:
    def __init__(self):
        self.lines = []

    def set_full(self, text):
        self.lines.append(text)

    def isVisible(self):                                # a stand-in line is never on screen: nothing to repaint
        return False


def make(options=None, reader=True, writer=None, data=None, view=None):
    store = Recorder(dict({"target_language": "ja"}, **(data if data is not None else ALL_ON)))
    services = SimpleNamespace(settings=store, library=Reader(options, view) if reader else None,
                               writer=writer if writer is not None else (Writer() if reader else None))
    switcher = Switched()
    shell = SimpleNamespace(services=services, bar_line=Bar(), library_bridge=Heard(), switcher=switcher,
                            library_switched=switcher.library_switched)
    page = sp.SettingsPage(shell, "ja", found=EVERYTHING)
    rows = store_rows.attach(page)
    page.resize(1100, 700)
    page.show()
    assert wait_until(lambda: page.built, 20)
    QApplication.processEvents()
    return page, rows, shell, store


def _close(page):
    page.close()
    page.deleteLater()
    QApplication.processEvents()


def test_the_store_lines_show_the_librarys_values_and_a_soon_line_not_set_shows_nows_files(qapp):
    page, rows, _shell, store = make({"soon_line": None, "mine_line": 7, "arrivals_on": 1}, view=_view(now=3))
    try:
        assert rows.fields["mine_line"].value() == 7
        assert rows.fields["soon_line"].value() == 6                       # 3 NOW rows of 2 files: nothing written
        assert page.custom_row("soon_line").layout().indexOf(rows.fields["soon_line"]) >= 0
        assert store.calls == []
    finally:
        _close(page)


def test_a_mine_line_the_store_never_set_shows_its_default(qapp):
    page, rows, _shell, _store = make({"soon_line": 25, "mine_line": None, "arrivals_on": 1})
    try:
        assert rows.fields["mine_line"].value() == store_rows.MINE_LINE_DEFAULT == 20
        assert rows.fields["soon_line"].value() == 25
    finally:
        _close(page)


def test_a_typed_line_goes_to_the_writer_never_to_settings_json(qapp):
    writer = Writer()
    page, rows, _shell, store = make({"soon_line": 25, "mine_line": 20, "arrivals_on": 1}, writer=writer)
    try:
        change(rows.fields["soon_line"], 12)
        change(rows.fields["mine_line"], 4)
        assert writer.calls == [{"soon_line": 12}, {"mine_line": 4}]
        assert store.calls == []                                           # the library's values, not the file's
    finally:
        _close(page)


def test_a_refused_line_goes_back_to_the_librarys_value_and_the_bar_says_why(qapp):
    writer = Writer(refuse=True, reason="damaged")
    page, rows, shell, _store = make({"soon_line": 25, "mine_line": 20, "arrivals_on": 1}, writer=writer)
    try:
        change(rows.fields["soon_line"], 3)
        assert writer.calls == [{"soon_line": 3}]
        assert rows.fields["soon_line"].value() == 25
        # review W-9: the store's reason in the words the greyed tips use
        assert shell.bar_line.lines == [S.STORE_NOT_SAVED.format(reason=strings.READ_ONLY_REASONS["damaged"])]
    finally:
        _close(page)


@pytest.mark.parametrize("case", ["no library", "not read yet"])
def test_with_no_library_to_write_to_the_fields_are_greyed_and_say_why(qapp, case):
    page, rows, _shell, _store = make({} if case == "not read yet" else None, reader=case != "no library")
    try:
        for field in rows.fields.values():
            assert not field.isEnabled() and field.toolTip() == S.STORE_NO_LIBRARY_TIP
            assert field.edit.text() == ""                      # never a number the library doesn't hold
        if case == "not read yet":                              # its first read lands: the values, writable
            page.services.library._options.update(soon_line=25, mine_line=20, arrivals_on=1)
            rows.follow()
            assert rows.fields["soon_line"].isEnabled() and rows.fields["soon_line"].edit.text() == "25"
            assert rows.fields["mine_line"].edit.text() == "20"
    finally:
        _close(page)


def test_a_new_view_repaints_only_a_line_that_moved(qapp):
    page, rows, shell, _store = make({"soon_line": 25, "mine_line": 20, "arrivals_on": 1})
    try:
        mine = rows.fields["mine_line"]
        sets = []
        real = mine.set_value
        mine.set_value = lambda v: (sets.append(v), real(v))
        shell.library_bridge.library_changed.emit(_view())                 # nothing moved: nothing repainted (S19)
        assert sets == []
        page.services.library._options["mine_line"] = 9                    # another window's write, read by the reader
        shell.library_bridge.library_changed.emit(_view())
        assert sets == [9] and mine.value() == 9
    finally:
        _close(page)


def test_walk_it_again_walks_the_page_and_never_opens_the_wizard(qapp, monkeypatch):
    # S4: *Set up again* (the wizard over the window) is retired — *Walk it again* walks the route on the page; the
    # first run keeps its own wizard (and Anki Miner's page and *Change folders…* still open it: `first_run.open_again`)
    from app.qt import first_run
    asked = []
    monkeypatch.setattr(first_run, "open_again", lambda shell, **kw: asked.append((shell, kw)) or "wizard")
    page, rows, _shell, _store = make({"soon_line": 25, "mine_line": 20, "arrivals_on": 1})
    try:
        assert "set_up_again" not in catalog.ROW and not hasattr(rows, "again")
        page.route.walk_button.click()
        assert page.walk.chapter == catalog.ROUTE[0] and asked == []
    finally:
        _close(page)


# --- resume_connect: a write that turns Connect on moves its watermarks ------------------------------------------------ #
@pytest.fixture
def turned(monkeypatch):
    from app.connect import resume
    calls = []
    done = threading.Event()

    def record(before, after):
        calls.append((before, after, threading.current_thread() is threading.main_thread()))
        done.set()
    monkeypatch.setattr(resume, "turned_on", record)
    return calls, done


def test_an_old_files_automation_off_reads_all_paused_and_its_resume_clears_it_and_asks_for_the_watermarks(
        qapp, turned):
    """FRICTION-SETTINGS C7 (2026-12-18): *Run things by themselves* is not shown — *Pause all* is the one switch. An
    old file's D29 off reads as all five circles paused; resuming at the strip (all, or one) writes the pause and D29
    back on in one write, and asks for Connect's watermarks on a worker, as the retired row's on did — nothing that
    came while it was off is mined. A pause with D29 already on writes the pause alone."""
    from types import SimpleNamespace
    from app import settings_manager
    from app.qt import shell
    calls, done = turned
    off = dict(ALL_ON, logic={"automation": False}, paused=["miner"])
    assert settings_manager.paused(off) == frozenset(settings_manager.PAUSABLE)
    assert settings_manager.paused(off, "arrivals") is True
    for resumed_to in (frozenset(), frozenset({"junban"})):
        written = []
        fake = SimpleNamespace(paused=settings_manager.paused(off),
                               settings=SimpleNamespace(get=lambda: off, set=written.append))
        done.clear()
        assert shell.Services.set_paused(fake, resumed_to) == frozenset(settings_manager.PAUSABLE) - resumed_to
        assert written == [{"paused": sorted(resumed_to), "logic.automation": True}]
        assert wait_until(done.is_set)
        before, after, on_main = calls[-1]
        assert before["logic"]["automation"] is False and after["logic"]["automation"] is True and not on_main
    on = dict(ALL_ON, logic={"automation": True})
    written, asked = [], len(calls)
    fake = SimpleNamespace(paused=frozenset(), settings=SimpleNamespace(get=lambda: on, set=written.append))
    shell.Services.set_paused(fake, frozenset({"miner"}))
    assert written == [{"paused": ["miner"]}] and len(calls) == asked, "a plain pause moves no watermark"


def test_a_write_of_no_connect_key_asks_for_no_watermark(qapp, turned):
    calls, done = turned
    assert store_rows.resume_connect({"connect_enabled": False}, {"split_length": 900}) is False
    assert store_rows.resume_connect(None, {"connect_enabled": True}) is True     # (no settings read: off before)
    assert wait_until(done.is_set)
    assert calls[0][0] == {} and calls[0][1] == {"connect_enabled": True}


# --- Trust my subtitles' timing turned on: Connect is started, so the episodes waiting on it mine now ----------------- #
class _Calls(list):
    """Each kick's (settings, on the main thread), and its keywords in `kw`."""

    def __init__(self):
        super().__init__()
        self.kw = []


@pytest.fixture
def kicked(monkeypatch):
    from app.connect import kick
    calls = _Calls()
    done = threading.Event()

    def record(settings, **kw):
        calls.append((settings, threading.current_thread() is threading.main_thread()))
        calls.kw.append(kw)
        done.set()
    monkeypatch.setattr(kick, "kick", record)
    return calls, done


def test_trust_turned_on_in_the_page_starts_connect_on_a_worker(qapp, kicked):
    # Laptop try row 9: the episodes already waiting as *Not timed* are picked again only when Connect next starts —
    # turning the switch on must start it, or they sit until something else does.
    calls, done = kicked
    data = dict(ALL_ON, connect_trust_timing=False)
    page, _rows, _shell, store = make({"soon_line": 25, "mine_line": 20, "arrivals_on": 1}, data=data)
    try:
        change(page.rows["connect_trust_timing"].controls[0], True)
        assert store.calls[-1][0] == {"connect_trust_timing": True}
        assert wait_until(done.is_set)
        settings, on_main = calls[0]
        assert settings["connect_trust_timing"] is True and on_main is False
    finally:
        _close(page)


def test_trust_turned_off_or_another_key_starts_nothing(qapp, kicked):
    calls, _done = kicked
    assert store_rows.kick_on_release({"connect_trust_timing": True}, {"connect_trust_timing": False}) is False
    assert store_rows.kick_on_release({"connect_trust_timing": True}, {"connect_trust_timing": True}) is False
    assert store_rows.kick_on_release({}, {"split_length": 900}) is False
    assert store_rows.kick_on_release(None, {"connect_trust_timing": True}) is True


def test_the_cap_changed_in_the_page_kicks_connect_on_a_worker(qapp, kicked):
    # Laptop round 7 #42: the cap raised to 500 never reached the Connect waiting at 300. The change kicks it (a
    # running one is woken and reads the cap at its next look), on a worker, after the per-language write.
    calls, done = kicked
    data = dict(ALL_ON, connect_backlog_cap={"ja": 300, "zh": 300})
    page, _rows, _shell, _store = make({"soon_line": 25, "mine_line": 20, "arrivals_on": 1}, data=data)
    try:
        change(page.rows["connect_backlog_cap"].controls[0], 500)
        assert wait_until(done.is_set)
        settings, on_main = calls[0]
        assert settings["connect_backlog_cap"]["ja"] == 500 and on_main is False
    finally:
        _close(page)


def test_a_cap_change_releases_and_the_same_cap_does_not():
    # the one rule `kick_on_release` reads: a changed cap (up, down or to 0, any language) lets Connect look again
    assert store_rows.releases({"connect_backlog_cap": 300}, {"connect_backlog_cap": {"ja": 500, "zh": 300}})
    assert store_rows.releases({"connect_backlog_cap": {"ja": 500}}, {"connect_backlog_cap": {"ja": 0}})
    assert not store_rows.releases({"connect_backlog_cap": {"ja": 500}}, {"connect_backlog_cap": {"ja": 500}})
    assert not store_rows.releases({"connect_backlog_cap": 300}, {"connect_backlog_cap": 300})


def test_a_video_folder_added_releases_for_videos_and_the_same_folders_do_not():
    # why (Michi-VF, Mattias 3.0.0): a folder added to *More video folders* must make a running Connect look for the
    # waiting episodes' videos again — a plain wake leaves a job parked on *No video* until its next start
    folders = {"connect_video_folders": {"ja": [r"\\hemma\data\Japanese\Anime\incoming"], "zh": []}}
    assert store_rows.releases({"connect_backlog_cap": 300}, folders)
    assert store_rows._finds_videos({}, folders)
    assert not store_rows.releases(folders, dict(folders)), "the same folders: nothing to look for"
    assert not store_rows._finds_videos({}, {"connect_backlog_cap": 500}), "the cap: a plain kick"
    taken_away = {"connect_video_folders": {"ja": [], "zh": []}}
    assert not store_rows.releases(folders, taken_away), "a folder taken away finds nothing: no start for it"
    assert store_rows.releases({"connect_video_folders": [r"D:\Anime"]}, folders), "a plain list (every language's)"
    shared = r"D:\Anime"
    assert store_rows.releases({"connect_video_folders": {"ja": [], "zh": [shared]}},
                               {"connect_video_folders": {"ja": [shared], "zh": [shared]}}),         "a folder new to Japanese though Chinese had it: Japanese's episodes look there now"


def test_a_video_folder_added_in_the_page_kicks_connect_for_videos_on_a_worker(qapp, kicked):
    calls, done = kicked
    data = dict(ALL_ON, connect_video_folders={"ja": [], "zh": []})
    page, _rows, _shell, _store = make({"soon_line": 25, "mine_line": 20, "arrivals_on": 1}, data=data)
    try:
        assert page.rows["connect_video_folders"].controls[0].add_item(r"H:\Anime\incoming")   # *Add a folder…*'s
        assert wait_until(done.is_set)
        settings, on_main = calls[0]
        assert on_main is False and calls.kw == [{"videos": True}], "kicked for videos, on a worker"
        assert settings["connect_video_folders"]["ja"] == [r"H:\Anime\incoming"]
    finally:
        _close(page)


def test_trust_waits_for_its_settings_write_before_starting_connect(qapp, kicked):
    # Review LF-9 #4: the started Connect reads settings.json from disk; the page's write is queued (0.25 s, retried
    # behind another program's lock), so the start waits for it to land, or Connect would read the switch still off.
    calls, done = kicked
    order = []

    class Store:
        def flush(self, timeout=None):
            order.append("flush")
            waited.append(timeout)
            return True

    waited = []

    from app.connect import kick
    kick.kick = lambda settings: (order.append("kick"), done.set())
    assert store_rows.kick_on_release({}, {"connect_trust_timing": True}, store=Store()) is True
    assert wait_until(done.is_set)
    assert order == ["flush", "kick"]
    # it gives the write time to land behind another program's lock (mutant LF9-B28: a zero wait starts Connect at once)
    assert waited == [store_rows.FLUSH_S] and store_rows.FLUSH_S >= 5


# --- W-1 (D-W1): *Keep studying watched episodes*, the library's own option ------------------------------------------ #
# What a wrong answer would cost: the option written into settings.json (it is the library's: the store's meta, through
# the writer), a toggle that waits for the store before it moves (every press reacts at once), a toggle showing a value
# the library doesn't hold, or one that looks writable with no library — or a read-only one — behind it.
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402

from app.qt import strings  # noqa: E402

LINES = {"soon_line": 25, "mine_line": 20, "arrivals_on": 1}


class PendingWriter(Writer):
    """A writer whose commands wait (a busy store): `pending()` counts them until `land()`."""

    def __init__(self):
        super().__init__()
        self.waiting = 0

    def set_options(self, **kw):
        self.waiting += 1
        return super().set_options(**kw)

    def pending(self):
        return self.waiting


def test_W1_the_row_shows_the_librarys_keep_watched_and_a_library_without_it_reads_off(qapp):
    for options, on in ((dict(LINES, keep_watched=1), True), (dict(LINES), False), (dict(LINES, keep_watched=0), False)):
        page, rows, _shell, store = make(options)
        try:
            assert rows.keep.value() is on and rows.keep.isEnabled()
            assert page.custom_row("keep_watched").layout().indexOf(rows.keep) >= 0
            assert rows.keep.toolTip() == S.ROWS["keep_watched"][2]
            assert store.calls == []                                   # nothing written by showing it
        finally:
            _close(page)


def test_W1_a_press_flips_the_toggle_at_once_and_writes_one_command_never_settings_json(qapp):
    writer = Writer()
    page, rows, _shell, store = make(dict(LINES), writer=writer)
    try:
        QTest.mouseClick(rows.keep, Qt.MouseButton.LeftButton)
        assert rows.keep.value() is True                               # in the frame of the press
        assert writer.calls == [{"keep_watched": True}]                # one command, the option alone
        assert store.calls == []                                       # the library's value, not the file's
    finally:
        _close(page)


def test_W1_a_press_on_its_way_to_the_store_is_never_painted_back_and_the_landed_value_stands(qapp):
    writer = PendingWriter()
    page, rows, shell, _store = make(dict(LINES), writer=writer)
    try:
        QTest.mouseClick(rows.keep, Qt.MouseButton.LeftButton)
        shell.library_bridge.library_changed.emit(_view())             # an unrelated view, the store not written yet
        assert rows.keep.value() is True
        writer.waiting = 0                                             # landed: the library holds it
        page.services.library._options["keep_watched"] = 1
        shell.library_bridge.library_changed.emit(_view())
        assert rows.keep.value() is True and rows._keep_asked is None
        page.services.library._options["keep_watched"] = 0             # another window turned it off
        shell.library_bridge.library_changed.emit(_view())
        assert rows.keep.value() is False
    finally:
        _close(page)


def test_W1_a_refused_press_flips_back_and_the_bar_says_why(qapp):
    writer = Writer(refuse=True)
    page, rows, shell, _store = make(dict(LINES), writer=writer)
    try:
        writer._reason = "damaged"                                     # the store turned read-only since it was shown
        QTest.mouseClick(rows.keep, Qt.MouseButton.LeftButton)
        assert writer.calls == [{"keep_watched": True}]
        assert rows.keep.value() is False
        assert shell.bar_line.lines == [S.STORE_NOT_SAVED.format(reason=strings.READ_ONLY_REASONS["damaged"])]
    finally:
        _close(page)


def test_W1_after_a_language_switch_all_three_fields_follow_the_new_library_and_its_bridge(qapp):
    """Review W-1: a language switch makes a new bridge (the old one goes silent) and new services. The store rows
    follow the library shown now — the toggle and the two lines alike — and a press writes the new library from its
    own value."""
    writer = Writer()
    page, rows, shell, _store = make(dict(LINES), writer=writer)
    try:
        zh = Reader(dict(LINES, soon_line=7, mine_line=3, keep_watched=1))
        zh_writer = Writer()
        old = shell.library_bridge
        shell.library_bridge = Heard()                                 # `_show_switched`: the new language's bridge
        page.services.library, page.services.writer = zh, zh_writer
        shell.library_switched.emit()
        assert rows.keep.value() is True
        assert rows.fields["soon_line"].value() == 7 and rows.fields["mine_line"].value() == 3
        zh._options["keep_watched"] = 0                                # the new library's next view is heard
        shell.library_bridge.library_changed.emit(_view())
        assert rows.keep.value() is False
        zh._options["keep_watched"] = 1
        old.library_changed.emit(_view())                              # the old bridge is no longer heard
        assert rows.keep.value() is False
        QTest.mouseClick(rows.keep, Qt.MouseButton.LeftButton)
        assert zh_writer.calls == [{"keep_watched": True}] and writer.calls == []
    finally:
        _close(page)


@pytest.mark.parametrize("case", ["no library", "not read yet", "read-only"])
def test_W1_with_no_library_or_one_that_cant_be_saved_the_toggle_is_greyed_and_says_why(qapp, case):
    writer = Writer(reason="damaged") if case == "read-only" else None
    page, rows, _shell, _store = make({} if case == "not read yet" else dict(LINES, keep_watched=1),
                                      reader=case != "no library", writer=writer)
    try:
        assert not rows.keep.isEnabled()
        if case == "read-only":                                        # the store's reason, in the menus' words
            assert rows.keep.toolTip() == strings.MENU_REFUSED_TIP.format(reason=strings.READ_ONLY_REASONS["damaged"])
            assert rows.keep.value() is True                           # the library's value, shown greyed
        else:
            assert rows.keep.toolTip() == S.STORE_NO_LIBRARY_TIP
        QTest.mouseClick(rows.keep, Qt.MouseButton.LeftButton)
        assert (page.services.writer.calls if page.services.writer else []) == []
    finally:
        _close(page)


def test_W1_a_new_view_repaints_the_toggle_only_when_its_value_moved(qapp):
    page, rows, shell, _store = make(dict(LINES))
    try:
        sets = []
        real = rows.keep.set_value
        rows.keep.set_value = lambda v: (sets.append(v), real(v))
        shell.library_bridge.library_changed.emit(_view())             # nothing moved (S19)
        assert sets == []
        page.services.library._options["keep_watched"] = 1
        shell.library_bridge.library_changed.emit(_view())
        assert sets == [True]
    finally:
        _close(page)


def test_W1_the_toggle_through_the_real_writer_is_one_command_and_its_undo_restores_the_option(qapp, lib,
                                                                                              make_writer):
    """The window's writer on a real store (Japanese and Chinese): the press is one `set_options` command, logged once;
    the store's undo of that change puts the option back as it was (absent: off)."""
    from tests import services_helpers as h
    changes = []
    w, _heard = make_writer(after_commit=lambda change, op: changes.append((change, op)))
    page, rows, _shell, _store = make(dict(LINES), writer=w)
    try:
        QTest.mouseClick(rows.keep, Qt.MouseButton.LeftButton)
        assert h.until(lambda: lib.store.meta().get("keep_watched") == 1)
        # the writer tells `after_commit` after the command leaves its queue: idle alone can come first (FLAKES.md)
        assert h.until(lambda: changes) and w.idle(5) and [op for _c, op in changes] == ["set_options"]
        lib.store.undo(changes[0][0])
        assert not lib.store.meta().get("keep_watched")
    finally:
        _close(page)


from tests.test_services_moves import lib, make_writer  # noqa: E402,F401  (the real store's fixtures)


# --- Kyou-A: the library's `side_by_side` — Mado-PZ2 (Sonic, 2026-11-19): one switch, *Learn two shows at once* ---- #
def _turn_on(rows):
    """The switch, by the keyboard as a learner would: Space on it."""
    rows.side.setFocus()
    QTest.keyClick(rows.side, Qt.Key.Key_Space)


def test_side_the_row_sits_in_aheads_fold_after_keep_up_to_and_shows_the_librarys_choice(qapp):
    """In Anki & mining (Sonic: reuse what exists, sorted where it belongs) — since SETTINGS-PASS (3.0.22, PROVISIONAL)
    in *How mining runs*, after *When Anki is closed* (which shows are mined from is how mining runs; it stood under
    *New cards a day*); one switch named *Learn two shows at once* (on: Current's first two titles side by side; off:
    Current in order) — its explainer is the row's ?, never a visible line under it; a library without the option
    reads off. (S2: Ahead's fold, after the pace — how mining runs; *Unmined words* went to Flags. FRICTION-SETTINGS:
    the pace is not shown, so it follows *Keep up to*.)"""
    from app.qt import settings_catalog as catalog
    ahead = [row.id for row in catalog.ROWS if row.section == "ahead"]
    assert ahead.index("new_cards_from") == ahead.index("connect_backlog_cap") + 1
    assert "connect_card_pace" not in ahead
    assert ahead.index("connect_open_anki") < ahead.index("mine_line") < ahead.index("new_cards_from")   # S10: the fold
    assert catalog.ROW["new_cards_from"].adv and not catalog.ROW["connect_open_anki"].adv
    assert catalog.ROW["new_cards_from"].label == "Learn two shows at once"
    for options, value in ((dict(LINES, side_by_side=1), True), (dict(LINES), False),
                           (dict(LINES, side_by_side=0), False)):
        page, rows, _shell, store = make(options)
        try:
            assert isinstance(rows.side, sc.Toggle)
            assert rows.side.value() is value and rows.side.isEnabled()
            assert rows.side.accessibleName() == "Learn two shows at once"
            assert page.custom_row("new_cards_from").layout().indexOf(rows.side) >= 0
            assert rows.side.toolTip() == S.ROWS["new_cards_from"][2]
            assert store.calls == []                                   # nothing written by showing it
        finally:
            _close(page)


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("query", ["parallel", "Parallel", "side by side", "two shows", "learn two"])
def test_settings_search_finds_the_switch_by_parallel_never_with_parallel_in_its_name(query, language):
    """Sonic thought "parallel" and searched for it — but doesn't want the word in its name."""
    from app.qt import settings_catalog as catalog
    settings = dict(ALL_ON, target_language=language)
    ctx = frozenset(catalog.MODULES)
    assert "new_cards_from" in catalog.find(query, settings, language, ctx)
    row = catalog.ROW["new_cards_from"]
    assert "parallel" not in row.label.casefold() and "parallel" not in S.ROWS["new_cards_from"][2].casefold()


def test_side_the_switch_is_the_one_choice_the_old_two_options_are_gone():
    """No second state: the stored value is the library's `side_by_side` 0 / 1 as before (no settings migration)."""
    assert "new_cards_from" not in S.OPTIONS
    from app.qt import settings_store
    assert not hasattr(settings_store, "SIDE_VALUES")


def test_side_a_choice_shows_at_once_and_writes_one_command_never_settings_json(qapp):
    writer = Writer()
    page, rows, _shell, store = make(dict(LINES), writer=writer)
    try:
        _turn_on(rows)
        assert rows.side.value() is True                               # in the frame of the press
        assert writer.calls == [{"side_by_side": True}]                # one command, the option alone
        assert store.calls == []                                       # the library's value, not the file's
    finally:
        _close(page)


def test_side_turned_off_writes_side_by_side_false(qapp):
    writer = Writer()
    page, rows, _shell, store = make(dict(LINES, side_by_side=1), writer=writer)
    try:
        _turn_on(rows)                                                 # (Space flips it: on → off)
        assert rows.side.value() is False
        assert writer.calls == [{"side_by_side": False}]
    finally:
        _close(page)


def test_side_a_refused_choice_goes_back_and_the_bar_says_why(qapp):
    writer = Writer(refuse=True)
    page, rows, shell, _store = make(dict(LINES), writer=writer)
    try:
        writer._reason = "damaged"
        _turn_on(rows)
        assert writer.calls == [{"side_by_side": True}]
        assert rows.side.value() is False
        assert shell.bar_line.lines == [S.STORE_NOT_SAVED.format(reason=strings.READ_ONLY_REASONS["damaged"])]
    finally:
        _close(page)


def test_side_through_the_real_writer_the_store_weaves_and_its_undo_puts_it_back(qapp, lib, make_writer):
    from tests import services_helpers as h
    changes = []
    w, _heard = make_writer(after_commit=lambda change, op: changes.append((change, op)))
    page, rows, _shell, _store = make(dict(LINES), writer=w)
    try:
        _turn_on(rows)
        assert h.until(lambda: lib.store.meta().get("side_by_side") == 1)
        # the writer tells `after_commit` after the command leaves its queue: idle alone can come first (FLAKES.md)
        assert h.until(lambda: changes) and w.idle(5) and [op for _c, op in changes] == ["set_options"]
        lib.store.undo(changes[0][0])
        assert not lib.store.meta().get("side_by_side")
    finally:
        _close(page)
