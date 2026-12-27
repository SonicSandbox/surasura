"""Settings' live rows (W3.3 P4; `app/qt/settings_live.py`; the RUNBOOK's P4 row, the register's S2, S4, S6, N6).

What a wrong answer would cost: a read on the window's thread (a file, SQLite, Anki: the window freezes); a number in
Your setup that isn't true (a count from another language, a band from a stale read); the level written while only
*Automatic* moved it (a full Generate for nothing, S2); a readout that says *% known* (S4); a *Check* that refreshes
nothing; an *Offer again* for a version that is no newer; a credits card that traps the window (modal) or won't close
on Esc / Back / a click outside (N6); a text size written twice or never applied; an export that runs twice at once,
writes without a destination, or fails without saying why.

Every read is a fake (`Fakes`) that records the thread it ran on; the settings service is P3's `Recorder`.
"""
import os
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog

from app.qt.settings_tools import open_tool
from app import exports
from app.qt import motion, strings, style, windows
from app.qt import press as qpress
from app.qt import settings_controls as sc
from app.qt import settings_live as live
from app.qt import settings_page as sp
from app.qt import settings_strings as S
from app.services import automation as automation_module
from app.services import updates as updates_module
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, EVERYTHING, Recorder, _no_direct_save  # noqa: F401 (the autouse guard)

PREVIEWS = {
    "common": {"word_count": 1234, "coverage_percent": 91.26, "hours_between": 3.44},
    "rare": {"word_count": 850, "coverage_percent": 96.04, "hours_between": 0.4},
    "native": {"word_count": 40, "coverage_percent": 99.1, "hours_between": None},
}


class Fakes:
    """Every read `settings_live` makes, faked: each call kept with whether it ran on the GUI thread."""

    def __init__(self, monkeypatch):
        self.calls = []
        self.known = (2468, None)
        self.level = ("common", False, PREVIEWS)
        self.hato = "1.0.9"
        self.licence = "GNU General Public License, version 3 or later (GPL-3.0-or-later) · Copyright (C) 2026 SonicSandbox"
        self.credits = ("Data credits — what Surasura ships or is built from\nJMdict (EDRDG) · CC BY-SA 4.0", [],
                        self.licence)
        self.probe = {"ok": True, "version": 6, "missing": [], "error": ""}
        self.ready = None
        self.outcome = exports.Outcome("done", "D:\\out.json", 12, "List generated successfully!\n\nSaved to: D:\\out.json")
        self.export_gate = None                      # an Event the export waits on (a running export, held)
        self.logs = "C:\\logs"
        self.data = "C:\\data\\ja"
        self.piyo = None                             # Kantan-B2: Piyo's last round (None: none yet)
        self.profile = (None, None)                  # ANKI-PROFILE: (Connect's Anki profile, the one open)
        self.hato_update = (None, None)              # Hato-UP: hato's daily update, nothing to say yet
        for name in ("read_known", "read_level", "read_hato", "read_licence", "read_credits", "probe_anki",
                     "read_skipped", "read_status", "logs_folder", "data_folder", "ready_to_export", "run_export",
                     "read_piyo", "read_hato_update", "read_profile"):
            monkeypatch.setattr(live, name, self._fake(name))

    def _fake(self, name):
        def fake(*args):
            self.calls.append((name, threading.current_thread() is threading.main_thread(), args))
            if name == "read_known":
                if isinstance(self.known, Exception):
                    raise self.known
                return self.known
            if name == "read_level":
                return self.level
            if name == "read_hato":
                return self.hato
            if name == "read_licence":
                return self.licence
            if name == "read_credits":
                return self.credits
            if name == "probe_anki":
                return self.probe
            if name == "read_skipped":
                return args[0].skipped()
            if name == "read_status":
                return args[0].snapshot()
            if name == "logs_folder":
                return self.logs
            if name == "data_folder":
                return self.data
            if name == "read_hato_update":
                return self.hato_update
            if name == "read_piyo":
                return self.piyo
            if name == "read_profile":
                return self.profile
            if name == "ready_to_export":
                return self.ready
            if name == "run_export":
                if self.export_gate is not None:
                    self.export_gate.wait(5)
                if isinstance(self.outcome, Exception):
                    raise self.outcome
                return self.outcome
        fake.__name__ = name
        return fake

    def names(self):
        return [name for name, _gui, _args in self.calls]

    def on_gui(self):
        return [name for name, gui, _args in self.calls if gui]


@pytest.fixture
def fakes(monkeypatch):
    return Fakes(monkeypatch)


class Bar:
    def __init__(self):
        self.lines = []

    def set_full(self, text):
        self.lines.append(text)

    def isVisible(self):                                # a stand-in line is never on screen: nothing to repaint
        return False


class Status:
    def __init__(self, connect=None):
        self.refreshes = 0
        self.connect = connect

    def snapshot(self):
        return SimpleNamespace(connect=self.connect)

    def refresh_soon(self, *names):
        self.refreshes += 1


class Updates:
    """The update service's `skipped` (its own rule, run on this stand-in) and `offer_again`, recorded."""

    def __init__(self, store):
        self.settings = store
        self.offered = []

    def skipped(self):
        return updates_module.UpdateService.skipped(self)

    def offer_again(self):
        self.offered.append(threading.current_thread() is threading.main_thread())

    back = ""                                           # BETA-CHANNEL: the version ↩ Back goes to ("" = no door)
    went = None

    def back_version(self):
        return self.back

    goes = True                                         # go_back's answer (False: another update under way)

    def go_back(self):
        type(self).went = threading.current_thread() is threading.main_thread()
        return self.goes


class Shell:
    """The shell's parts the page reaches: its services, the bottom bar, and (when given) its text-size method."""

    def __init__(self, services, text_size=True):
        self.services = services
        self.bar_line = Bar()
        self.sizes = []
        if text_size:
            self.set_text_size = self.sizes.append

    def say(self, text, hold=None):
        """The shell's line, held for a live press (round 8 row 45: an export's *Exporting …*) — kept as said."""
        self.bar_line.set_full(text)

    def unsay(self, key):
        pass


def make(fakes, data=None, language="ja", connect=None, text_size=True, skipped=None, size=(1100, 700),
         found=EVERYTHING):
    initial = {"target_language": language, **(data or {})}
    if skipped is not None:
        initial["skipped_version"] = skipped
    store = Recorder(initial)
    services = SimpleNamespace(settings=store, status=Status(connect), automation=None)
    services.updates = Updates(store)
    shell = Shell(services, text_size)
    page = sp.SettingsPage(shell, language, found=found)
    page.resize(*size)
    page.show()
    assert wait_until(lambda: page.built, 20)
    assert wait_until(lambda: {"read_known", "read_level", "read_hato", "read_licence"} <= set(fakes.names()), 5)
    QApplication.processEvents()
    return page, store, shell


def help_of(page, row_id):
    return page.row(row_id).help.text()


def settle(predicate=lambda: False, timeout=0.3):
    wait_until(predicate, timeout)


# --- the workers ------------------------------------------------------------------------------------------------- #
def test_every_read_runs_on_a_worker_never_the_window_thread(qapp, fakes, monkeypatch):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("D:\\out.json", "")))
    monkeypatch.setattr(windows, "open_url", lambda url: True)
    monkeypatch.setattr(qpress, "open_now", lambda target: None)     # a folder opens through the press's opener
    page, store, shell = make(fakes, dict(ALL_ON), skipped="99.0.0")
    page.live.check()
    page.live.open_credits()
    page.live.open_logs()
    page.live.open_data_folder()
    page.live.offer_again()
    assert wait_until(lambda: {"probe_anki", "read_credits", "logs_folder", "data_folder"} <= set(fakes.names()))
    page.live.export("export_frequency_list")
    assert wait_until(lambda: page.live.pop is not None)
    page.live.pop.pick()
    assert wait_until(lambda: "run_export" in fakes.names())
    assert wait_until(lambda: shell.services.updates.offered)
    assert fakes.on_gui() == [] and shell.services.updates.offered == [False]
    assert {"read_known", "read_level", "read_hato", "read_licence", "read_skipped", "read_status", "probe_anki",
            "read_credits", "logs_folder", "data_folder", "ready_to_export", "run_export"} <= set(fakes.names())
    assert store.calls == []                              # nothing written by a read, a look or an export


# --- the route (S3: ★ Your setup's five lines retired; the route says what they said) ------------------------------- #
SEEDED = dict(ALL_ON, connect_mine_words="i1", junban_order="content", junban_backfill_fills=["patterns", "sentence"],
              junban_auto_backfill=True, junban_auto_actions=True, junban_replan_deck="日本語::コア2k",
              junban_replan_language="ja", anki_sync_decks={"ja": ["日本語::コア2k", "アニメ"], "zh": ["中文::HSK"]},
              logic={"selection": {"band": "common"}})


def _stones(page):
    return {chapter: stone.answer for chapter, stone in page.route.stones.items()}


def test_the_route_says_the_known_count_a_worker_read_and_the_settings_answers(qapp, fakes):
    # S3: ★ Your setup's five lines are retired; the route on top says what they said. The known count is the one
    # fact it takes from a read (a worker's, never the window's thread); the rest are the settings' own answers
    fakes.known = (2468, "synced")
    page, store, shell = make(fakes, SEEDED, connect="Mining 3 words from ひとり・で・ぽっぷ！")
    assert wait_until(lambda: page.route.stones["know"].answer == "2,468")
    assert _stones(page) == dict(sp.catalog.route_answers(store.get(), "ja", {"known": 2468}))
    # WL-4: the fixture's *Choose words by* is Coverage %, so Level names that, never the band
    assert page.route.stones["level"].answer == "Coverage %"
    # Level chosen (another window's write): its stone says the band at once
    store.outside({"strategy": "freq"})
    assert wait_until(lambda: page.route.stones["level"].answer == "Common")
    assert "read_known" not in fakes.on_gui() and store.calls == []


def test_a_count_told_meanwhile_is_never_taken_back_by_an_older_read(qapp, fakes, monkeypatch):
    # why: Settings opened while a sync ended: its own read, begun before, landed last and the count stayed the old one
    held, landed = threading.Event(), []
    monkeypatch.setattr(live, "read_known", lambda *_a: (held.wait(10), fakes.calls.append(("read_known", False, ())),
                                                         (2468, None))[2])
    real = live.Live._known
    monkeypatch.setattr(live.Live, "_known", lambda self, *a: (real(self, *a), landed.append(1))[0])
    try:
        fakes.calls.append(("read_known", False, ()))                        # (`make` waits for it: here it is held)
        page, _store, _shell = make(fakes, SEEDED)
        page.live._automation(automation_module.State("synced", "ja", 3, 2471, None, None, 7))
        assert page.route.stones["know"].answer == "2,471"
    finally:
        held.set()
    assert wait_until(lambda: landed)
    assert page.live.facts["known"] == 2471 and page.route.stones["know"].answer == "2,471"


def test_the_route_says_no_count_when_the_known_words_cant_be_read(qapp, fakes):
    # never a wrong number: a known-words read that fails leaves Known words' stone unsaid (its screen reader's
    # words say so), not a 0 or a stale count
    fakes.known = OSError("KnownWord.json is locked")
    page, store, shell = make(fakes, SEEDED)
    settle(lambda: page.route.stones["know"].answer != "")
    stone = page.route.stones["know"]
    assert stone.answer == "" and stone.accessibleDescription() == S.ROUTE_UNSAID


def test_the_routes_count_is_left_out_while_unread_and_a_zero_is_a_count():
    # unread (None): nothing said; 0 known words is a true count and is said (a Chinese library just begun)
    settings = {"anki_sync_decks": {"zh": ["中文::HSK"]}, "connect_enabled": True}
    assert dict(sp.catalog.route_answers(settings, "ja", {"known": None}))["know"] == ""
    assert dict(sp.catalog.route_answers(settings, "ja", {}))["know"] == ""
    assert dict(sp.catalog.route_answers(settings, "ja", {"known": 30}))["know"] == "30"
    assert dict(sp.catalog.route_answers(settings, "zh", {"known": 0}))["know"] == "0"


def test_a_count_for_another_language_never_shows(qapp, fakes):
    page, store, shell = make(fakes, SEEDED)
    assert wait_until(lambda: page.route.stones["know"].answer == "2,468")
    state = automation_module.State("synced", "zh", 0, 999, None, None, 1)
    page.bridge.automation_changed.emit(state)
    settle()
    assert page.route.stones["know"].answer == "2,468"
    page.bridge.automation_changed.emit(state._replace(language="ja", known=2500, seq=2))
    assert wait_until(lambda: page.route.stones["know"].answer == "2,500")


# --- the level (S2, S4) ------------------------------------------------------------------------------------------ #
def test_automatic_shows_the_levels_band_and_writes_nothing(qapp, fakes):
    fakes.level = ("rare", True, PREVIEWS)
    page, store, shell = make(fakes, {"logic": {"selection": {"auto": True, "band": "common"}}})
    slider = page.row("level").controls[0]
    assert wait_until(lambda: slider.value() == "rare")
    assert store.calls == []
    assert help_of(page, "level") == "≈850 words · 96.0% of your content · about every 24 minutes"
    # another level key written: the page puts the saved band back, the automatic one is shown again at once
    store.outside({"logic.selection.auto_max_words": 900})
    assert slider.value() == "rare" and store.calls == []


def test_reading_speed_waits_under_levels_more_options_its_how_to_behind_its_question_mark(qapp, fakes):
    """HOURS-REAL (PROVISIONAL words): *Reading speed* is Level's, under More options, beside *Episode length when a
    file has no times*; its ? holds how to measure your own; a change reads the level's numbers again."""
    page, store, shell = make(fakes)
    assert page.reveal("logic.selection.chars_per_minute") is True
    view, row = page.rows["chars_per_minute"], sp.catalog.ROW["chars_per_minute"]
    assert row.section == "level" and row.adv and row.bounds == (30, 3000) and view.isVisibleTo(page)
    assert row.label == "Reading speed" and len(row.tip.split()) <= 12
    assert not view.help.isVisibleTo(page) and view.mark.toolTip() == row.help
    assert "5 minutes" in row.help and "lines × characters in a line ÷ 5" in row.help and "\n" not in row.help
    assert sp.catalog.ROW["minutes_per_file"].label == "Episode length when a file has no times"
    reads = fakes.names().count("read_level")
    store.outside({"logic.selection.chars_per_minute": 180})
    assert wait_until(lambda: fakes.names().count("read_level") > reads)
    assert "reading speed" in strings.HELP_ALSO["level"]          # the level's help card says what the hours are


def test_a_hand_pick_writes_the_band_and_automatic_off_in_one_set(qapp, fakes):
    fakes.level = ("rare", True, PREVIEWS)
    page, store, shell = make(fakes, {"logic": {"selection": {"auto": True, "band": "common"}}})
    slider = page.row("level").controls[0]
    assert wait_until(lambda: slider.value() == "rare")
    slider.changed.emit("native")
    assert store.calls == [({"logic.selection.band": "native", "logic.selection.auto": False}, None)]
    fakes.level = ("native", False, PREVIEWS)
    store.land()
    assert wait_until(lambda: help_of(page, "level") == "≈40 words · 99.1% of your content")
    assert slider.value() == "native"


def test_turning_automatic_off_keeps_the_band_it_was_showing(qapp, fakes):
    # W3.1b B1 (2.x's D3): Automatic showed Rare over a written Common; switched off, Rare becomes the hand pick in the
    # same write — the list doesn't change the moment it goes off
    fakes.level = ("rare", True, PREVIEWS)
    page, store, shell = make(fakes, {"logic": {"selection": {"auto": True, "band": "common"}}})
    slider, auto = page.row("level").controls[:2]
    assert wait_until(lambda: slider.value() == "rare")
    auto.changed.emit(False)
    assert store.calls == [({"logic.selection.auto": False, "logic.selection.band": "rare"}, None)]


def test_the_readout_says_of_your_content_never_known():
    assert live.readout(PREVIEWS["common"]) == "≈1,234 words · 91.3% of your content · about every 3.4 hours"
    assert live.readout(dict(PREVIEWS["common"], hours_between=26.6)).endswith("about every 27 hours")
    assert live.readout(dict(PREVIEWS["common"], hours_between=2.0)).endswith("about every 2 hours")
    assert live.readout(PREVIEWS["rare"]).endswith("about every 24 minutes")
    assert live.readout(None) == ""
    for text in (S.READOUT_HOURS, S.READOUT_MINUTES, S.READOUT_NO_TIME):
        assert "of your content" in text and "known" not in text


def test_the_readout_is_read_again_when_a_level_key_or_the_library_changes(qapp, fakes):
    page, store, shell = make(fakes)
    reads = lambda: fakes.names().count("read_level")      # noqa: E731
    assert wait_until(lambda: reads() == 1)
    store.outside({"logic.selection.min_count": 3})
    assert wait_until(lambda: reads() == 2)
    store.outside({"telemetry_enabled": False})              # not a level key: no read
    settle()
    assert reads() == 2
    page.bridge.indexed.emit("ja")                           # new files in the token store
    assert wait_until(lambda: reads() == 3)
    page.bridge.words_marked.emit("ja")                      # BRIDGE-2: a word list's write
    assert wait_until(lambda: reads() == 4)
    page.hide()                                              # out of sight: only marked stale
    page.bridge.indexed.emit("ja")
    page.bridge.words_marked.emit("ja")
    page.bridge.automation_changed.emit(automation_module.State("synced", "ja", 0, 2470, None, None, 9))  # new known
    settle(lambda: reads() != 4, 1.0)                        # (past the read's wait: still nothing)
    assert reads() == 4 and page.live._level["stale"]
    page.show()                                              # shown again: read once
    assert wait_until(lambda: reads() == 5)
    settle()
    assert reads() == 5



def test_ignore_names_turned_on_reads_the_level_again(qapp, fakes):
    # review (BRIDGE-2): the band previews' ignore set holds the library's names while Ignore names is on
    # (`token_index.ignored_names`), so the readout moves with it — though the header's chip key list leaves it out
    page, store, shell = make(fakes)
    reads = lambda: fakes.names().count("read_level")      # noqa: E731
    assert wait_until(lambda: reads() == 1)
    store.outside({"logic.ignore_names": True})
    assert wait_until(lambda: reads() == 2)

def test_a_word_marked_and_its_new_known_count_together_read_the_level_once(qapp, fakes):
    # BRIDGE-2: a Still learning mark is two news — the write's own, then the known count the automation reads after
    # it — one read for both
    page, store, shell = make(fakes, SEEDED)
    reads = lambda: fakes.names().count("read_level")      # noqa: E731
    settle(lambda: reads() > 1)
    before = reads()
    page.bridge.words_marked.emit("ja")
    page.bridge.automation_changed.emit(automation_module.State("synced", "ja", 0, 2467, None, None, 5))
    assert wait_until(lambda: reads() == before + 1)
    settle(lambda: reads() != before + 1, 1.0)
    assert reads() == before + 1



def test_a_stream_of_news_reads_the_level_once_per_wait_never_held_off_while_it_lasts(qapp, fakes):
    # review (time): an import indexes batch after batch; a wait restarted at every one would never end while it
    # lasts — the numbers frozen for the whole import
    page, store, shell = make(fakes)
    reads = lambda: fakes.names().count("read_level")      # noqa: E731
    assert wait_until(lambda: reads() == 1)
    for _ in range(8):                                       # 8 news 0.3 s apart: 2.4 s of a stream
        page.bridge.indexed.emit("ja")
        settle(timeout=0.3)
    assert 2 <= reads() - 1 <= 5                             # one read per `LEVEL_AFTER_MS` (never 0, never 8)

# --- Connection (S6), the Connections rows ------------------------------------------------------------------------ #
def test_check_refreshes_the_status_and_shows_ankis_word_beside_the_emerald(qapp, fakes):
    page, store, shell = make(fakes)
    mark = page.live.parts["anki_connection"]["mark"]
    assert not mark.value() and mark.words() == S.ANKI_WORDS["unknown"]
    fakes.probe = {"ok": False, "version": None, "missing": [], "error": "Anki is not running"}
    page.live.parts["anki_connection"]["check"].click()
    assert shell.services.status.refreshes == 1
    assert wait_until(lambda: mark.words() == S.ANKI_WORDS["closed"]) and not mark.value()
    fakes.probe = {"ok": True, "version": 6, "missing": [], "error": ""}
    page.live.check()
    assert wait_until(lambda: mark.value()) and mark.words() == "connected"
    # the automation's newer sync wins over the last look
    page.bridge.automation_changed.emit(automation_module.State("anki-closed", "ja", 0, None, "Anki is closed", None, 3))
    assert wait_until(lambda: not mark.value()) and mark.words() == S.ANKI_WORDS["closed"]


def test_ankiconnect_missing_shows_copy_code_and_the_steps_and_a_closed_anki_shows_neither(qapp, fakes):
    # Mado-A: an Anki seen without AnkiConnect answering (or a look that can't tell) says so in the wizard's words,
    # with *Copy code* and the three steps under the row; a plainly closed Anki keeps its one line
    from app import ankiconnect_addon as A
    page, store, shell = make(fakes)
    parts = page.live.parts["anki_connection"]
    mark, steps = parts["mark"], parts["steps"]
    assert steps.isHidden() and steps.copy.toolTip() and isinstance(steps.copy, sc.Door)
    fakes.probe = {"ok": False, "version": None, "missing": [], "error": "refused", "running": True}
    page.live.check()
    assert wait_until(lambda: mark.words() == A.NO_CONNECT) and not mark.value()
    assert not steps.isHidden() and steps.line.text() == A.steps_line()
    fakes.probe = dict(fakes.probe, running=None)
    page.live.check()
    assert wait_until(lambda: mark.words() == A.UNSURE)
    assert not steps.isHidden() and steps.line.text() == A.steps_line(unsure=True)
    QApplication.clipboard().setText("")
    steps.copy.click()
    assert QApplication.clipboard().text() == A.CODE and steps.copy.text() == A.COPIED
    assert shell.bar_line.lines[-1] == A.COPIED_LINE
    page.live._checking = True                            # A8A-2: while a Check runs the steps stay (no jump)
    page.live._paint_anki()
    assert mark.words() == S.ANKI_WORDS["checking"] and not steps.isHidden()
    page.live._checking = False
    fakes.probe = dict(fakes.probe, running=False)
    page.live.check()
    assert wait_until(lambda: mark.words() == S.ANKI_WORDS["closed"]) and steps.isHidden()


def test_check_runs_by_itself_once_anki_answers_while_the_row_is_on_screen(qapp, fakes, monkeypatch, qt_timer):
    # Mado-A: the row's watch rides the shell's poll; armed while Anki is closed or AnkiConnect missing, it takes the
    # light look on a worker and, once AnkiConnect answers, runs *Check* itself; connected, it asks nothing more
    from app import ankiconnect_addon as A
    from app.qt import addon_steps
    tick = qt_timer()
    monkeypatch.setattr(addon_steps, "ticker", lambda _shell: tick)
    monkeypatch.setattr(A, "EVERY", 0.0)
    asked = []
    monkeypatch.setattr(A, "answers", lambda url, seen=None: asked.append(url) or fakes.probe.get("ok"))
    fakes.probe = {"ok": False, "version": None, "missing": [], "error": "refused", "running": True}
    page, store, shell = make(fakes)
    mark = page.live.parts["anki_connection"]["mark"]
    tick.timeout.emit()
    QApplication.processEvents()
    assert asked == []                                    # not checked yet: nothing armed
    watch = page.live.parts["anki_connection"]["watch"]
    page.bridge.automation_changed.emit(automation_module.State("anki-closed", "ja", 0, None, "Anki is closed", None, 3))
    assert wait_until(lambda: watch.armed) and watch.seen is False    # a sync's "closed": no process looked for yet
    page.live.check()
    assert wait_until(lambda: mark.words() == A.NO_CONNECT) and watch.seen is True
    checks = fakes.names().count("probe_anki")
    tick.timeout.emit()
    assert wait_until(lambda: asked == ["http://127.0.0.1:8765"])
    assert wait_until(lambda: not page.live.parts["anki_connection"]["watch"].looking)
    assert fakes.names().count("probe_anki") == checks    # still no answer: no Check
    fakes.probe = {"ok": True, "version": 6, "missing": [], "error": ""}
    tick.timeout.emit()
    assert wait_until(lambda: mark.value()) and mark.words() == "connected"
    assert fakes.names().count("probe_anki") == checks + 1
    assert page.live.parts["anki_connection"]["steps"].isHidden()
    n = len(asked)
    tick.timeout.emit()
    QApplication.processEvents()
    assert len(asked) == n


def test_ankis_words_from_a_look():
    assert live.connection({"ok": False, "error": "refused", "running": True}) == (False, "no_addon")
    assert live.connection({"ok": False, "error": "refused", "running": None}) == (False, "unsure")
    assert live.connection({"ok": False, "error": "refused", "running": False}) == (False, "closed")
    assert live.connection({"ok": False, "error": "refused"}) == (False, "closed")      # an older look: no process seen
    assert live.connection({"ok": False, "timed_out": True}) == (False, "busy")
    assert live.connection({"ok": False, "version": 6, "error": "Anki did not grant access"}) == (False, "denied")
    assert live.connection(None, "synced") == (True, "connected")
    assert live.connection(None, "idle") == (False, "unknown")


def test_connections_say_hato_installed_and_the_rest_coming_without_buttons(qapp, fakes):
    page, store, shell = make(fakes)
    hato = page.live.parts["hato"]["mark"]
    assert wait_until(lambda: hato.words() == "installed · 1.0.9") and hato.value()
    assert page.live.parts["jimaku"]["hint"].text() == S.COMING_WITH_HATO
    assert page.live.parts["anilist"]["hint"].text() == S.COMING_LATER
    assert page.live.parts["more_from_houseki"]["hint"].text() == S.COMING_LATER
    for row_id in ("jimaku", "anilist", "more_from_houseki"):
        assert page.custom_row(row_id).findChildren(sc.Door) == []
    assert page.custom_row("hato").findChildren(sc.Door) == [page.live.parts["hato"]["find"]]
    assert page.live.parts["hato"]["find"].isHidden()               # hato found: nothing to find
    fakes.hato = None
    page2, _store, _shell = make(fakes)
    assert wait_until(lambda: page2.live.parts["hato"]["mark"].words() == S.HATO_NOT_FOUND)
    assert not page2.live.parts["hato"]["mark"].value()
    assert wait_until(lambda: not page2.live.parts["hato"]["find"].isHidden())     # Michi-HD: *Find hato…*


# --- *Find hato…* (Michi-HD; Mattias 2026-11-11: hato unpacked on his D: drive, never seen) ---------------------------- #
class Hato:
    """`open_hato` and `hato_seen` faked: each call kept with whether it ran on the GUI thread. `opened`: open_hato's
    answer (an Exception raised); `looks`: hato_seen's answers in turn (the last one repeats); `gate`: open_hato held."""

    def __init__(self, monkeypatch, opened, looks=(None,), wait=10.0):
        from app.services import tools_found
        self.opens, self.seen, self.opened, self.looks, self.gate = [], [], opened, list(looks), None
        monkeypatch.setattr(live, "open_hato", self.open_hato)
        monkeypatch.setattr(live, "hato_seen", self.hato_seen)
        monkeypatch.setattr(tools_found, "CONNECT_EVERY_S", 0.01)
        monkeypatch.setattr(tools_found, "CONNECT_WAIT_S", wait)   # short only where the time running out is tested

    def open_hato(self, folder, settings):
        self.opens.append((folder, threading.current_thread() is threading.main_thread()))
        if self.gate is not None:
            self.gate.wait(5)
        if isinstance(self.opened, Exception):
            raise self.opened
        return self.opened

    def hato_seen(self, place):
        self.seen.append((place, threading.current_thread() is threading.main_thread()))
        return self.looks.pop(0) if len(self.looks) > 1 else self.looks[0]


@pytest.mark.parametrize("word, latest, words", [
    ("up-to-date", None, "1.4.2 · up to date"),
    ("updating", "1.5.0", "1.4.2 · updating…"),
    ("ready", "1.5.0", "1.4.2 · 1.5.0 ready in hato"),             # HATO-UPDATING: waiting for a press in hato
    ("couldnt-check", None, "1.4.2 · couldn't check"),
    ("out", "1.5.0", "1.4.2 · 1.5.0 is out"),
])
def test_hatos_row_says_its_daily_update_beside_its_version(qapp, fakes, word, latest, words):
    """Hato-UP: the row's words say hato's version and its daily update's state; the line behind it is the mark's
    hover (no subtitle). The state is read on a worker, for the version shown, and nothing is written."""
    fakes.hato, fakes.hato_update = "1.4.2", (word, latest)
    page, store, _shell = make(fakes)
    mark = page.live.parts["hato"]["mark"]
    assert wait_until(lambda: mark.words() == words) and mark.value()
    assert mark.toolTip() == S.HATO_UPDATE_TIPS[word].format(latest=latest)
    assert len(mark.toolTip().split()) <= 12                       # the settings criteria's tooltip rule
    assert {args for name, _gui, args in fakes.calls if name == "read_hato_update"} == {("1.4.2",)}
    assert fakes.on_gui() == [] and store.calls == []


def test_a_hato_word_read_for_another_version_is_dropped_and_settings_shown_again_reads_it_anew(qapp, fakes):
    """A read that lands after the row moved to another hato (Find hato…, an update) is never painted beside it; and
    Settings shown again reads the day's word again (a window left open while hato updated)."""
    fakes.hato, fakes.hato_update = "1.4.2", ("updating", "1.5.0")
    page, _store, _shell = make(fakes)
    mark = page.live.parts["hato"]["mark"]
    assert wait_until(lambda: mark.words() == "1.4.2 · updating…")
    page.live._hato_update("1.4.0", ("out", "9.9.9"))               # an old read, for a version no longer shown
    assert mark.words() == "1.4.2 · updating…"
    fakes.hato_update = ("up-to-date", None)
    page.hide()
    page.show()
    assert wait_until(lambda: mark.words() == "1.4.2 · up to date")


def test_hatos_row_with_nothing_to_say_keeps_installed_and_its_tip_and_asks_nothing_without_hato(qapp, fakes):
    fakes.hato = "1.4.2"
    page, _store, _shell = make(fakes)
    mark = page.live.parts["hato"]["mark"]
    assert wait_until(lambda: "read_hato_update" in fakes.names())
    settle()
    assert mark.words() == "installed · 1.4.2" and mark.toolTip() == page.live.parts["hato"]["tip"]
    fakes.calls.clear()
    fakes.hato = None
    page2, _s, _sh = make(fakes)
    assert wait_until(lambda: page2.live.parts["hato"]["mark"].words() == S.HATO_NOT_FOUND)
    settle()
    assert "read_hato_update" not in fakes.names()                 # no hato: nothing to read


def _not_found(fakes, **kw):
    fakes.hato = None
    page, store, shell = make(fakes, **kw)
    find = page.live.parts["hato"]["find"]
    assert wait_until(lambda: not find.isHidden())
    return page, store, shell, find


def test_find_hato_opens_hato_then_follows_its_entry_on_workers_and_the_row_says_its_version(qapp, fakes, monkeypatch):
    from app.services import tools_found
    hato = Hato(monkeypatch, ("D:\\hato\\hato", None), looks=[None, None, tools_found.Connected("1.2.0", None)])
    hato.gate = threading.Event()
    page, store, shell, find = _not_found(fakes, found=EVERYTHING - {"hato_found"})
    page.live.pick_hato_folder = lambda: "D:/hato"
    find.click()
    assert qpress.live(shell, "settings:hato")                      # the arc turns at the press, before the worker
    assert wait_until(lambda: hato.opens)
    assert hato.opens == [(os.path.normpath("D:/hato"), False)]
    hato.gate.set()
    mark = page.live.parts["hato"]["mark"]
    assert wait_until(lambda: mark.words() == "installed · 1.2.0") and mark.value()
    assert len(hato.seen) == 3 and all(place == "D:\\hato\\hato" and not gui for place, gui in hato.seen)
    assert find.isHidden() and not qpress.live(shell, "settings:hato")
    assert shell.bar_line.lines[-1] == S.HATO_CONNECTED.format(version="1.2.0")
    assert "hato_found" in page._ctx()                              # hato's rules line shows now (row 13)
    assert store.calls == []                                        # nothing written to settings.json


def test_a_second_find_hato_press_while_it_goes_opens_no_dialog(qapp, fakes, monkeypatch):
    from app.services import tools_found
    hato = Hato(monkeypatch, ("D:\\hato\\hato", None), looks=[tools_found.Connected("1.2.0", None)])
    hato.gate = threading.Event()
    page, store, shell, find = _not_found(fakes)
    picks = []
    page.live.pick_hato_folder = lambda: picks.append(1) or "D:/hato"
    find.click()
    assert wait_until(lambda: hato.opens)
    page.live.find_hato()                                           # the press still live: no dialog, nothing more
    assert picks == [1] and len(hato.opens) == 1
    hato.gate.set()
    assert wait_until(lambda: not qpress.live(shell, "settings:hato"))


def test_find_hato_cancelled_starts_nothing(qapp, fakes, monkeypatch):
    from app.services import tools_found
    hato = Hato(monkeypatch, ("D:\\hato\\hato", tools_found.Connected("1.2.0", None)))
    page, store, shell, find = _not_found(fakes)
    page.live.pick_hato_folder = lambda: ""
    find.click()
    settle()
    assert hato.opens == [] and not qpress.live(shell, "settings:hato")


@pytest.mark.parametrize("why", ["not-hato", "not-installed", "not-started"])
def test_find_hato_answered_at_once_says_why_and_the_row_stays_not_found(qapp, fakes, monkeypatch, why):
    from app.services import tools_found
    hato = Hato(monkeypatch, (None, tools_found.Connected(None, why)))
    page, store, shell, find = _not_found(fakes)
    page.live.pick_hato_folder = lambda: "D:/動画"
    find.click()
    assert wait_until(lambda: shell.bar_line.lines and shell.bar_line.lines[-1] == S.HATO_NOT_CONNECTED[why])
    assert page.live.parts["hato"]["mark"].words() == S.HATO_NOT_FOUND and not find.isHidden()
    assert hato.seen == []                                          # nothing started: nothing followed
    assert wait_until(lambda: not qpress.live(shell, "settings:hato"))      # pressable again


def test_a_hato_that_never_connects_is_followed_for_its_time_then_said(qapp, fakes, monkeypatch):
    hato = Hato(monkeypatch, ("D:\\hato\\hato", None), looks=[None], wait=0.3)
    page, store, shell, find = _not_found(fakes)
    page.live.pick_hato_folder = lambda: "D:/hato"
    find.click()
    assert wait_until(lambda: shell.bar_line.lines and shell.bar_line.lines[-1] == S.HATO_NOT_CONNECTED["no-answer"],
                      5)
    assert len(hato.seen) >= 2 and not find.isHidden() and not qpress.live(shell, "settings:hato")


def test_another_copy_of_hato_connected_counts_as_found_and_says_so(qapp, fakes, monkeypatch):
    from app.services import tools_found
    Hato(monkeypatch, ("D:\\hato\\hato", None), looks=[tools_found.Connected("1.1.0", tools_found.ANOTHER)], wait=0.3)
    page, store, shell, find = _not_found(fakes, found=EVERYTHING - {"hato_found"})
    page.live.pick_hato_folder = lambda: "D:/hato"
    find.click()
    assert wait_until(lambda: shell.bar_line.lines and shell.bar_line.lines[-1] == S.HATO_NOT_CONNECTED["another-hato"],
                      5)
    assert page.live.parts["hato"]["mark"].words() == "installed · 1.1.0" and find.isHidden()
    assert "hato_found" in page._ctx()


def test_find_hato_that_fails_says_so_in_the_bar(qapp, fakes, monkeypatch):
    Hato(monkeypatch, OSError("surasura.json couldn't be written in the shared tools folder"))
    page, store, shell, find = _not_found(fakes)
    page.live.pick_hato_folder = lambda: "D:/hato"
    find.click()
    assert wait_until(lambda: shell.bar_line.lines and shell.bar_line.lines[-1] == S.HATO_FIND_FAILED)
    assert not find.isHidden() and wait_until(lambda: not qpress.live(shell, "settings:hato"))


def test_find_hato_press_ends_when_the_page_goes_mid_follow(qapp, fakes, monkeypatch):
    # the page torn down while hato is followed (the quit): the press never stays live on the shell
    hato = Hato(monkeypatch, ("D:\\hato\\hato", None), looks=[None])
    page, store, shell, find = _not_found(fakes)
    page.live.pick_hato_folder = lambda: "D:/hato"
    find.click()
    assert wait_until(lambda: hato.seen)
    monkeypatch.setattr(page.live, "_alive", lambda: False)
    assert wait_until(lambda: not qpress.live(shell, "settings:hato"))


def test_find_hato_press_ends_when_the_page_goes_before_a_look(qapp, fakes, monkeypatch):
    # gone between hato's start and the first look (the timer's tick): no look starts, and the press ends
    hato = Hato(monkeypatch, ("D:\\hato\\hato", None), looks=[None])
    page, store, shell, find = _not_found(fakes)
    page.live.pick_hato_folder = lambda: "D:/hato"
    follow = page.live._hato_next

    def gone_then_follow():
        monkeypatch.setattr(page.live, "_alive", lambda: False)
        follow()
    monkeypatch.setattr(page.live, "_hato_next", gone_then_follow)
    find.click()
    assert wait_until(lambda: hato.opens) and wait_until(lambda: not qpress.live(shell, "settings:hato"))
    assert hato.seen == []


def test_every_why_find_hato_answers_has_words():
    from app.services import tools_found
    assert set(S.HATO_NOT_CONNECTED) == {tools_found.NOT_HATO, tools_found.NOT_INSTALLED, tools_found.NOT_STARTED,
                                         tools_found.NO_ANSWER, tools_found.ANOTHER}


# --- App: the update offer, the folders, the version ---------------------------------------------------------------- #
def test_offer_again_shows_only_for_a_newer_skipped_version_and_calls_offer_again(qapp, fakes):
    page, store, shell = make(fakes, skipped="99.0.0")
    offer = page.live.parts["updates"]["offer"]
    assert wait_until(lambda: offer.isVisibleTo(page))
    assert offer.text() == "Offer 99.0.0 again"
    offer.click()
    assert wait_until(lambda: shell.services.updates.offered == [False])
    assert not offer.isVisibleTo(page)
    saved = {"skipped_version": "99.0.0"}
    for old in ("0.1.0", ""):
        busy = set(live.bridge._pending)
        other, store, shell = make(fakes, saved, skipped=old)
        assert saved["skipped_version"] == "99.0.0"
        assert store.get()["skipped_version"] == old
        pending = live.bridge._pending - busy
        assert wait_until(lambda: not pending & live.bridge._pending, 5)  # hidden before the answer, too
        assert ("read_skipped", False, (shell.services.updates,)) in fakes.calls
        assert not other.live.parts["updates"]["offer"].isVisibleTo(other), old


def test_back_shows_on_the_test_versions_row_only_after_a_test_update_and_goes_back_on_a_worker(qapp, fakes,
                                                                                             monkeypatch):
    """BETA-CHANNEL: *↩ Back to <version>* is on the 🧪 row while the update service names a way back (after a test or
    preview update), its press the service's `go_back` on a worker; no way back, no door; *Updates* Off, no 🧪 row."""
    monkeypatch.setattr(Updates, "back", "3.0.29")
    monkeypatch.setattr(Updates, "went", None)
    page, store, shell = make(fakes)
    back = page.live.parts["update_test_versions"]["back"]
    assert wait_until(lambda: back.isVisibleTo(page))
    assert back.text() == "↩ Back to 3.0.29" and "3.0.29" in back.toolTip()
    back.click()
    assert wait_until(lambda: Updates.went is False)            # the press's worker, never the window's thread
    monkeypatch.setattr(Updates, "back", "")
    other, store, shell = make(fakes)
    settle()
    assert not other.live.parts["update_test_versions"]["back"].isVisibleTo(other)
    off, store, shell = make(fakes, {"update_check_enabled": False})
    assert wait_until(lambda: off.row("updates") is not None and off.row("update_test_versions") is not None)
    assert off.row("updates").isVisibleTo(off) and off.row("update_test_versions").isHidden()   # built, not shown


def test_a_back_press_the_service_refuses_says_why_in_the_bar_and_nothing_else_happens(qapp, fakes, monkeypatch):
    """↩ Back pressed while another update is under way (or the kept version went): the service says no, the bar says
    so plainly (BACK_NOT_NOW), and the door stays for later."""
    monkeypatch.setattr(Updates, "back", "3.0.29")
    monkeypatch.setattr(Updates, "goes", False)
    monkeypatch.setattr(Updates, "went", None)
    page, store, shell = make(fakes)
    back = page.live.parts["update_test_versions"]["back"]
    assert wait_until(lambda: back.isVisibleTo(page))
    back.click()
    assert wait_until(lambda: S.BACK_NOT_NOW in shell.bar_line.lines)
    assert Updates.went is False and back.isVisibleTo(page)


def test_logs_and_the_data_folder_open_their_folders(qapp, fakes, monkeypatch):
    opened, threads = [], []

    def open_now(target):                                   # round 8 row 45: the press's one opener, on a worker
        threads.append(threading.current_thread() is threading.main_thread())
        opened.append(target)
    monkeypatch.setattr(qpress, "open_now", open_now)
    page, store, shell = make(fakes)
    page.live.parts["logs"]["open"].click()
    assert wait_until(lambda: opened == ["C:\\logs"])
    page.live.parts["logs"]["data"].click()                 # a9.1: beside the logs, *Folders*' (Version copies)
    assert wait_until(lambda: opened == ["C:\\logs", "C:\\data\\ja"])
    assert threads == [False, False]                        # never the window's thread
    from app import __version__
    assert page.row("version").label.text() == f"Version {__version__}"


# --- Data credits (N6) --------------------------------------------------------------------------------------------- #
def test_the_credits_card_holds_the_credits_and_the_licence_and_closes_on_esc_back_and_outside(qapp, fakes):
    page, store, shell = make(fakes)
    page.fold("app")                                       # (S2: the credits are App's fold's)
    licence = page.live.parts["data_credits"]["licence"]
    assert wait_until(lambda: licence.text() == fakes.licence) and licence.isVisibleTo(page)

    def opened():
        page.live.parts["data_credits"]["open"].click()
        assert wait_until(lambda: page.live.card is not None and page.live.card.isVisible())
        return page.live.card

    card = opened()
    assert "JMdict (EDRDG)" in card.text.toPlainText() and card.text.isReadOnly()
    assert card.licence.text() == fakes.licence
    assert page.isEnabled() and not QApplication.activeModalWidget()        # never modal
    QTest.keyClick(card, Qt.Key.Key_Escape)
    assert wait_until(lambda: page.live.card is None)
    card = opened()
    QTest.mouseClick(card.room, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(3, 3))
    assert wait_until(lambda: page.live.card is None)                       # a click outside
    card = opened()
    QTest.mousePress(card, Qt.MouseButton.BackButton)
    assert wait_until(lambda: page.live.card is None)                       # the mouse's Back
    QTest.mouseRelease(page, Qt.MouseButton.BackButton)                     # QTest's pressed state never outlives the test
    card = opened()
    card.done.click()
    assert wait_until(lambda: page.live.card is None)


def test_the_credits_card_names_what_readme_lists_and_the_credits_lack(qapp, fakes):
    fakes.credits = ("JMdict", ["TMDB"], "")
    page, store, shell = make(fakes)
    page.live.open_credits()
    assert wait_until(lambda: page.live.card is not None)
    text = page.live.card.text.toPlainText()
    assert "README's Data Credits also names: TMDB" in text and S.README_POINTER in text
    assert not page.live.card.licence.isVisibleTo(page.live.card)           # no licence line: nothing said
    page.live.card.close()


def test_no_licence_file_leaves_the_row_saying_nothing(qapp, fakes):
    fakes.licence = ""
    page, store, shell = make(fakes)
    settle()
    assert not page.live.parts["data_credits"]["licence"].isVisibleTo(page)


# --- text size, motion --------------------------------------------------------------------------------------------- #
def test_text_size_goes_through_the_shell_once_then_the_page_restyles(qapp, fakes, monkeypatch):
    monkeypatch.setattr(live, "LIVE_TEXT_SIZE", True)     # the live path, kept for M4.1 (off by the ruling: FXP S5)
    page, store, shell = make(fakes)
    restyled = []
    monkeypatch.setattr(page, "restyle", lambda: restyled.append(True))
    page.row("text_size").controls[0].changed.emit("L")
    assert shell.sizes == ["L"] and restyled == [True]
    assert store.calls == []                              # the shell's method saved it, not the page


def test_a_shell_with_set_look_is_called_with_the_size(qapp, fakes, monkeypatch):
    monkeypatch.setattr(live, "LIVE_TEXT_SIZE", True)
    page, store, shell = make(fakes, text_size=False)
    looks = []
    shell.set_look = lambda text_size=None: looks.append(text_size)
    monkeypatch.setattr(page, "restyle", lambda: None)
    page.row("text_size").controls[0].changed.emit("S")
    assert looks == ["S"] and store.calls == []


def test_without_a_shell_method_the_page_saves_and_says_restart(qapp, fakes):
    page, store, shell = make(fakes, text_size=False)
    page.row("text_size").controls[0].changed.emit("L")
    assert store.calls == [({"text_size": "L"}, None)]
    assert shell.bar_line.lines == [strings.RESTART_TO_APPLY]


# --- laptop fixes row 15: *Restart now to apply?* ------------------------------------------------------------------ #
def _with_restart(shell):
    shell.restarts = []
    shell.restart = lambda: shell.restarts.append(True)
    return shell


def test_text_size_asks_restart_now_and_yes_restarts_once_after_the_page_saved(qapp, fakes):
    # Sonic: "having it ask and then if they select yes to restart it would auto restart". Before: only the bar's
    # *Restart Surasura to apply*, and the user had to quit and start Surasura again by hand.
    page, store, shell = make(fakes)
    _with_restart(shell)
    page.row("text_size").controls[0].changed.emit("L")
    assert store.calls == [({"text_size": "L"}, None)]          # saved first: the quit writes it before the new start
    card = page.live.asking
    assert card is not None and card.isVisible()
    assert card.title.text() == S.TEXT_SIZE_RESTART_ASK
    assert "Large" in card.body.text()
    assert card.yes.text() == S.TEXT_SIZE_RESTART_YES and card.no.text() == S.TEXT_SIZE_RESTART_NO
    assert card.yes.toolTip() and card.no.toolTip()
    assert shell.restarts == []                                 # nothing before the answer
    card.yes.click()
    assert shell.restarts == [True] and page.live.asking is None
    assert shell.bar_line.lines == []                           # no *Restart to apply*: it is restarting
    assert store.calls == [({"text_size": "L"}, None)]          # written once


@pytest.mark.parametrize("how", ["later", "esc"])
def test_later_or_esc_keeps_working_and_says_restart_to_apply(qapp, fakes, how):
    page, store, shell = make(fakes)
    _with_restart(shell)
    page.row("text_size").controls[0].changed.emit("S")
    card = page.live.asking
    if how == "later":
        card.no.click()
    else:
        card.close()                                            # Esc / Back / a click outside close the card: No
    QApplication.processEvents()
    assert shell.restarts == [] and page.live.asking is None
    assert shell.bar_line.lines == [strings.RESTART_TO_APPLY]
    assert store.calls == [({"text_size": "S"}, None)]          # still saved for the next start


def test_choosing_the_size_already_shown_asks_nothing(qapp, fakes):
    page, store, shell = make(fakes)
    _with_restart(shell)
    shown = style.current()[1]
    other = "L" if shown != "L" else "S"
    page.row("text_size").controls[0].changed.emit(other)
    page.live.asking.no.click()
    shell.bar_line.lines.clear()
    page.row("text_size").controls[0].changed.emit(shown)      # back to the size on screen: nothing to apply
    assert page.live.asking is None and shell.restarts == [] and shell.bar_line.lines == []
    assert store.calls[-1] == ({"text_size": shown}, None)


def test_B2_3_while_a_generate_runs_nothing_restarts_and_the_bar_says_after_it_finishes(qapp, fakes):
    """B2-3: a quit cancels a Generate that can still stop, and nothing starts it again — so *Restart now* is never
    offered while one waits or runs (the bar says to restart once it ends), and one starting before the answer keeps
    *Restart now* from restarting. The size is saved either way. The ask's words promise nothing the quit won't do."""
    page, store, shell = make(fakes)
    _with_restart(shell)
    running = [True]
    shell.generating = lambda: running[0]
    page.row("text_size").controls[0].changed.emit("L")
    assert page.live.asking is None and shell.restarts == []
    assert shell.bar_line.lines == [S.TEXT_SIZE_AFTER_GENERATE] and store.calls == [({"text_size": "L"}, None)]
    running[0] = False
    shell.bar_line.lines.clear()
    page.row("text_size").controls[0].changed.emit("S")
    card = page.live.asking
    assert card is not None and "finishes first" not in card.body.text()
    running[0] = True                                            # a Generate started while the card was open
    card.yes.click()
    assert shell.restarts == [] and shell.bar_line.lines == [S.TEXT_SIZE_AFTER_GENERATE]


def test_B2_3_the_window_says_whether_a_generate_waits_or_runs_by_the_registrys_snapshot(qapp):
    from app.services import jobs
    view = jobs.JobView

    def job(kind, state):
        return view(1, kind, "", state, None, None, None, None, None, False, "cancel", False, False)
    assert not jobs.generating(()) and not jobs.generating([job("generate", jobs.DONE), job("mine", jobs.RUNNING)])
    for state in (jobs.QUEUED, jobs.WAITING, jobs.RUNNING, jobs.CANCELLING):
        assert jobs.generating([job("generate", state)])


def test_motion_is_saved_and_set_on_the_clock(qapp, fakes, monkeypatch):
    page, store, shell = make(fakes)
    mode = motion.clock().mode
    set_to = []
    monkeypatch.setattr(mode, "set_setting", set_to.append)
    page.row("app_motion").controls[0].changed.emit("reduced")
    assert set_to == ["reduced"] and store.calls == [({"app_motion": "reduced"}, None)]


# --- Export -------------------------------------------------------------------------------------------------------- #
@pytest.fixture
def save_as(monkeypatch):
    asked = []

    def dialog(parent, title, name, filters):
        asked.append((title, name, filters))
        return (asked.answer, "") if hasattr(asked, "answer") else ("D:\\書き出し\\list", "")
    asked = type("Asked", (list,), {})()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(dialog))
    return asked


@pytest.mark.parametrize("row_id, fmt, ext", [("export_frequency_list", "yomitan", ".zip"),
                                              ("export_reading_words", "txt", ".txt")])
def test_a_format_export_asks_the_format_then_the_file_then_runs_and_says_so(qapp, fakes, save_as, row_id, fmt, ext):
    page, store, shell = make(fakes)
    page.live.parts[row_id]["export"].click()
    assert wait_until(lambda: page.live.pop is not None and page.live.pop.isVisible())
    pop = page.live.pop
    assert pop.choice.values() == list(exports.FORMATS)
    assert page.row(row_id).isEnabled() and page.live._exporting == row_id   # under way from the click on, never
    #                                                                         greyed (round 8 row 45)
    pop.choice.set_value(fmt)
    pop.pick()
    title, name, filters = save_as[0]
    assert name == exports.save_as(fmt, exports.INITIAL_NAMES[live.EXPORTS[row_id]])[2] and ext in filters
    assert wait_until(lambda: shell.bar_line.lines[-1:] == [live.flat(fakes.outcome.message)])
    export_call = next(args for name_, _gui, args in fakes.calls if name_ == "run_export")
    # (A: the window's services go with it: the export waits for the journey's catch-up)
    assert export_call == (live.EXPORTS[row_id], "ja", fmt, "D:\\書き出し\\list" + ext, page.services)
    # (IK-1, Sonic decided: *Exporting …* is said only once the export has run 300 ms — this one is quicker)
    assert page.row(row_id).isEnabled()


def test_the_sentence_list_asks_through_the_warning_first(qapp, fakes, save_as, monkeypatch):
    asked = []

    def ask(window, title, body, yes, yes_tip, **kw):
        asked.append((title, body, yes, kw.get("default_no")))
        kw["on_answer"](asked.answer)
    asked = type("Asked", (list,), {"answer": False})()
    monkeypatch.setattr(live.confirm, "ask", ask)
    page, store, shell = make(fakes)
    page.live.export("export_sentence_list")
    assert wait_until(lambda: asked)
    assert asked[0] == (exports.SENTENCE_WARNING_TITLE, exports.SENTENCE_WARNING, exports.SENTENCE_CONFIRM, True)
    assert save_as == [] and "run_export" not in fakes.names()          # No: nothing asked, nothing written
    assert page.row("export_sentence_list").isEnabled()
    asked.answer = True
    page.live.export("export_sentence_list")
    assert wait_until(lambda: "run_export" in fakes.names())
    assert save_as[0][1] == "Anki_Sentence_List.csv"
    assert next(args for n, _g, args in fakes.calls if n == "run_export")[2] == "anki"


def test_a_failing_export_says_why(qapp, fakes, save_as):
    fakes.outcome = exports.Outcome("failed", None, 0, "Failed to export:\n[Errno 13] Permission denied: 'D:\\x.zip'")
    page, store, shell = make(fakes)
    page.live.export("export_frequency_list")
    assert wait_until(lambda: page.live.pop is not None)
    page.live.pop.pick()
    assert wait_until(lambda: shell.bar_line.lines[-1:] == ["Failed to export: [Errno 13] Permission denied: 'D:\\x.zip'"])
    fakes.outcome = OSError("the disk is full")             # a fault in the worker: said too
    page.live.export("export_frequency_list")
    assert wait_until(lambda: page.live.pop is not None)
    page.live.pop.pick()
    assert wait_until(lambda: shell.bar_line.lines[-1:] == ["Failed to export: the disk is full"])
    assert page.row("export_frequency_list").isEnabled()


def test_no_data_says_generate_first_and_asks_nothing(qapp, fakes, save_as):
    fakes.ready = exports.Outcome("no data", None, 0, exports.EMPTY["frequency_list"])
    page, store, shell = make(fakes)
    page.live.export("export_frequency_list")
    assert wait_until(lambda: shell.bar_line.lines[-1:] == [exports.EMPTY["frequency_list"]])
    assert page.live.pop is None and save_as == [] and page.row("export_frequency_list").isEnabled()


def test_one_export_at_a_time_its_arc_turning_while_it_runs(qapp, fakes, save_as):
    fakes.export_gate = threading.Event()
    page, store, shell = make(fakes)
    page.live.export("export_reading_words")
    assert wait_until(lambda: page.live.pop is not None)
    page.live.pop.pick()
    assert wait_until(lambda: "run_export" in fakes.names())
    # round 8 row 45: never greyed — the pressed row's arc turns while it writes, and no other row's
    arcs = {r: qpress.arc(page.live.parts[r]["export"]) is not None for r in live.EXPORTS}
    assert all(page.row(r).isEnabled() for r in live.EXPORTS) and arcs == {r: r == "export_reading_words"
                                                                          for r in live.EXPORTS}
    page.live.export("export_frequency_list")
    assert shell.bar_line.lines[-1] == S.EXPORT_BUSY and fakes.names().count("ready_to_export") == 1
    fakes.export_gate.set()
    assert wait_until(lambda: page.live._exporting is None and qpress.arc(page.live.parts["export_reading_words"]
                                                                          ["export"]) is None)


def test_closing_the_format_pop_or_the_file_dialog_writes_nothing(qapp, fakes, save_as):
    page, store, shell = make(fakes)
    page.live.export("export_frequency_list")
    assert wait_until(lambda: page.live.pop is not None and page.live.pop.isVisible())
    QTest.keyClick(page.live.pop, Qt.Key.Key_Escape)
    assert wait_until(lambda: page.live.pop is None) and page.row("export_frequency_list").isEnabled()
    page.live.export("export_frequency_list")
    assert wait_until(lambda: page.live.pop is not None and page.live.pop.isVisible())
    QTest.mouseClick(page.live.pop.room, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(2, 2))
    assert wait_until(lambda: page.live.pop is None)                        # a click outside
    save_as.answer = ""                                                      # the file dialog cancelled
    page.live.export("export_frequency_list")
    assert wait_until(lambda: page.live.pop is not None)
    page.live.pop.pick()
    settle()
    assert "run_export" not in fakes.names() and page.row("export_frequency_list").isEnabled()


# --- every new button tipped and wired ---------------------------------------------------------------------------- #
def test_every_new_button_has_a_tooltip_and_the_page_is_wired(qapp, fakes):
    from tests.qt.test_wiring import problems
    page, store, shell = make(fakes, dict(ALL_ON), skipped="99.0.0")
    found, n = problems(page)
    assert found == [] and n > 25
    buttons = [w for parts in page.live.parts.values() for w in parts.values() if isinstance(w, sc.Door)]
    assert len(buttons) >= 12 and all(b.toolTip() for b in buttons)
    page.live.export("export_frequency_list")
    assert wait_until(lambda: page.live.pop is not None)
    found, _n = problems(page.live.pop)
    assert found == []
    page.live.pop.close()
    page.live.open_credits()
    assert wait_until(lambda: page.live.card is not None)
    found, _n = problems(page.live.card)
    assert found == []
    page.live.card.close()


# --- the real reads (no window) -------------------------------------------------------------------------------------- #
def test_the_real_credits_read_holds_the_credits_and_finds_readmes_sources_in_them():
    from app import credits
    text, missing, licence = live.read_credits()
    assert credits.data_credits() in text and "JMdict" in text
    assert missing == []                                   # README's Data Credits are all named (S11)
    assert licence == credits.licence_line()


def test_no_token_store_yet_reads_no_numbers_and_makes_no_store():
    from app import token_index
    path = token_index.store_path_for("zh")
    assert not live.os.path.exists(path)
    assert live.read_previews({"logic": {}}, "zh") is None
    assert not live.os.path.exists(path)                   # a look never makes one


# --- round 8 row 45: every press reacts at once ------------------------------------------------------------------- #
def test_export_paints_its_arc_before_its_readiness_is_read_and_greys_no_row(qapp, fakes, save_as, monkeypatch):
    # Export greyed every Export row with no words while its readiness was read (a worker): now only the pressed
    # row's arc turns, painted before the read is handed over.
    from tests.qt.press_handover import HandOver, arc_turning
    page, store, shell = make(fakes)
    page.fold("app")                                       # (S2: Export is App's fold's)
    door = page.live.parts["export_frequency_list"]["export"]
    page.scroll.ensureWidgetVisible(door)                  # (a press is on a button in view)
    assert wait_until(lambda: not door.visibleRegion().isEmpty())
    handed = HandOver(monkeypatch, door, lambda: arc_turning(door))
    door.click()
    read = handed.at("ready_to_export")
    assert read.shown and read.painted >= 1
    assert all(page.row(r).isEnabled() for r in live.EXPORTS)
    assert wait_until(lambda: page.live.pop is not None) and not arc_turning(door)    # the pop is the next reaction
    page.live.pop.close()


# --- A6: Practise with your AI — one Copy per AI app ------------------------------------------------------------- #
@pytest.mark.parametrize("app", ["claude-code", "codex", "claude-desktop"])
def test_practise_with_your_ai_copies_the_whole_setup_and_says_copied_at_once(qapp, fakes, monkeypatch, app):
    """One press: the app's whole setup on the clipboard (the sentence for the AI and the exact line, this install's
    path in it), *Copied* on the button at once and the line in the bar; nothing written anywhere else."""
    from app.cli import mcp_server
    monkeypatch.setattr(mcp_server, "server_command",
                        lambda: (r"C:\Program Files\Surasura\surasura-cli.exe", ["mcp"], {}))
    page, store, shell = make(fakes)
    doors = page.live.parts["practice_ai"]
    assert list(doors) == ["claude-code", "codex", "claude-desktop"]
    assert all(door.toolTip() for door in doors.values())                # a tooltip on every button
    assert "AI's company" in help_of(page, "practice_ai")                # what leaves, beside the buttons
    assert "Nothing else leaves" in page.live.parts["practice_then"]["then"].toolTip()   # in full behind its ?
    doors[app].click()
    copied = QApplication.clipboard().text()
    assert copied == mcp_server.setup_text(app)
    assert r"C:\Program Files\Surasura\surasura-cli.exe" in copied.replace("\\\\", "\\")
    assert copied.startswith("Add Piyo ぴよ, Surasura's practice chat, to ")
    assert " surasura -- " in copied or '"surasura"' in copied                # the server's id stays Surasura's
    assert doors[app].text() == S.PRACTICE_COPIED                        # at once, before any event loop turn
    assert any(S.PRACTICE_APPS[app] in line for line in shell.bar_line.lines)
    assert store.calls == []                                             # no setting written
    assert wait_until(lambda: doors[app].text() == S.PRACTICE_APPS[app], 4)


def test_piyo_says_both_ways_to_start_a_round_and_copies_a_starter_message(qapp, fakes):
    """A7 (Sonic's first try, 2026-10-30: "I connected it with the prompt but now what"): the row's ? gives both ways
    to start — Claude Code's /surasura:practice with its four words, every choice the round tool takes and one example;
    or just saying it — and *Copy a starter message* puts that message on the clipboard, *Copied* at once, the bar
    saying where to paste it. A story is a good first try (the tooltips). Nothing written. The row's own words stay
    no longer than *Download covers*' (Sonic: "far too long"); what leaves, in full, is behind the ? too."""
    from app import practice
    from app.cli import mcp_server
    page, store, shell = make(fakes)
    parts = page.live.parts["practice_then"]
    assert len(S.ROWS["practice_ai"][1]) <= len(S.ROWS["covers_download"][1])
    assert parts["then"].text() == "?" and parts["then"].objectName() == "helpmark"
    lines = parts["then"].toolTip().split("<br>")
    assert lines[0].startswith("<b>What leaves:</b>") and lines[0].endswith("Nothing else leaves.")
    assert lines[2] == "Then, to start a round:"
    assert lines[3].startswith("• In Claude Code, type /surasura:practice and four words")
    assert "/surasura:practice (MCP)" in lines[3] and lines[4] == f"• For example: {mcp_server.SLASH_EXAMPLE}"
    for choice in tuple(mcp_server.ROLES) + tuple(mcp_server.KINDS) + mcp_server.SOURCES:
        assert choice in lines[3], choice
    assert lines[5] == f"• Or, in Claude Code, Codex or Claude Desktop, just say it: “{practice.STARTER}”"
    assert page.row("practice_ai").isAncestorOf(parts["then"])          # the row's own words, beside the starter
    starter = parts["starter"]
    assert "a short story" in starter.toolTip()                # (EZ-12)
    assert "Try a short story" in S.ROWS["practice_ai"][2]                # the row's own tooltip (EZ-12)
    starter.click()
    assert QApplication.clipboard().text() == practice.STARTER
    assert starter.text() == S.PRACTICE_COPIED                           # at once, before any event loop turn
    assert S.PRACTICE_STARTER_COPIED_LINE in shell.bar_line.lines
    assert store.calls == []                                             # no setting written
    assert wait_until(lambda: starter.text() == S.PRACTICE_STARTER, 4)


def test_piyo_names_the_row_and_keep_practice_rounds_is_its_switch_on_by_default(qapp, fakes):
    """The practice chat is Piyo ぴよ (Sonic, "for now"); under it the saved rounds' switch, on by default, writes only
    its own key; its help says nothing is kept when it is off."""
    from app import practice, settings_manager
    page, store, _shell = make(fakes)
    assert page.row("practice_ai").tag.text() == practice.NAME          # S1: beside its plain name, small
    assert settings_manager.DEFAULT_SETTINGS["practice_keep_rounds"] is True
    toggle = page.rows["practice_keep_rounds"].controls[0]
    assert toggle.value() is True and toggle.toolTip()
    assert "Off: nothing is kept" in help_of(page, "practice_keep_rounds")
    from tests.qt.test_settings_page import change
    change(toggle, False)
    assert store.calls == [({"practice_keep_rounds": False}, None)]


# --- a9.1: App's *Version* copies; *Folders* holds the data folder and the logs ------------------------------------ #
def test_version_copies_the_version_and_folders_opens_the_data_folder_and_the_logs_each_on_a_worker(
        qapp, fakes, monkeypatch):
    """Sonic (a9.1): *Version* showed the version but its button opened the data folder; the bar and App both opened
    the logs. Now *Version*'s *Copy* puts the version on the clipboard (*Copied*, then its name again), and App's
    *Folders* row holds *Data folder* and *Logs*, the one way to each — opened on a worker, nothing written."""
    from app import __version__
    monkeypatch.setattr(qpress, "open_now", lambda target: None)
    page, store, shell = make(fakes, dict(ALL_ON))
    copy = page.live.parts["version"]["copy"]
    assert copy.text() == S.VERSION_COPY and copy.toolTip() and copy.accessibleName().endswith(__version__)
    assert __version__ in page.row("version").label.text()
    QApplication.clipboard().setText("")
    copy.click()
    assert QApplication.clipboard().text() == __version__ and copy.text() == S.VERSION_COPIED
    assert shell.bar_line.lines[-1] == S.VERSION_COPIED_LINE.format(version=__version__)
    assert wait_until(lambda: copy.text() == S.VERSION_COPY, 4)          # its name back two seconds later
    folders = page.live.parts["logs"]
    assert [folders["data"].text(), folders["open"].text()] == [S.DATA_FOLDER, S.LOGS_OPEN]
    assert folders["data"].toolTip() and folders["open"].toolTip()
    folders["data"].click()
    assert wait_until(lambda: "data_folder" in fakes.names())
    folders["open"].click()
    assert wait_until(lambda: "logs_folder" in fakes.names())
    assert fakes.on_gui() == [] and store.calls == []


def test_ankiconnect_missing_offers_install_ankiconnect_for_me_above_copy_code(qapp, fakes, monkeypatch):
    # 3.0.1 (AC-5): where the install can (its look: `can-install`), the row's part leads with *Install AnkiConnect
    # for me* in the row's own look (a door), *Or add it in Anki yourself:* and Copy code under it; a closed Anki with
    # nothing under way shows none of it
    from app import ankiconnect_addon as A
    from app.connect import ankiconnect_install as I
    from app.qt import addon_steps
    monkeypatch.setattr(addon_steps, "_STATE", None)
    monkeypatch.setattr(I, "look", lambda: {"state": I.CAN_INSTALL, "disabled": False, "base": "B", "point": 1})
    page, store, shell = make(fakes)
    steps = page.live.parts["anki_connection"]["steps"]
    fakes.probe = {"ok": False, "version": None, "missing": [], "error": "refused", "running": True}
    page.live.check()
    assert wait_until(lambda: steps.install is not None and steps.install.isVisible())
    assert isinstance(steps.install, sc.Door) and steps.install.toolTip() == I.BUTTON_TIP
    assert steps.heading.isVisible() and steps.copy.isVisible() and steps.line.text() == A.steps_line()
    fakes.probe = dict(fakes.probe, running=False)
    page.live.check()
    assert wait_until(lambda: steps.isHidden())


# --- Kantan-B2 (AUDIT A4, finding 10): Piyo's row says its last round ------------------------------------------------- #
# What a wrong answer would cost: the only sign Piyo worked is *Copied* for 2 s, so a learner who played a round can't
# tell it connected; a read on the window's thread (a folder listing and a JSON file) would stall the page.
def test_piyo_says_no_round_yet_then_the_last_rounds_date_and_words_read_on_a_worker(qapp, fakes):
    from datetime import datetime, timedelta
    from app.services import causes
    page, store, shell = make(fakes)
    line = page.live.parts["practice_then"]["round"]
    assert wait_until(lambda: "read_piyo" in fakes.names() and line.text() == S.PIYO_NO_ROUND)
    open_tool(page, "piyo")                               # (S13: its rows in its tool's panel, opened)
    assert line.isVisibleTo(page) and line.toolTip()
    assert {args for name, _gui, args in fakes.calls if name == "read_piyo"} == {("ja",)}
    played = datetime.now() - timedelta(days=9)
    fakes.piyo = (played, 5)
    page.set_language("zh")                                              # a language switch reads it again
    assert wait_until(lambda: line.text() == S.PIYO_LAST_ROUND.format(date=causes.when(played.timestamp()), n=5))
    fakes.piyo = (datetime.now(), 1)
    page.set_language("ja")
    assert wait_until(lambda: line.text() == S.PIYO_LAST_ROUND_ONE.format(date=causes.when(fakes.piyo[0].timestamp())))
    assert "read_piyo" not in fakes.on_gui() and store.calls == []       # never the window's thread; nothing written


def test_piyo_reads_its_last_round_again_when_settings_shows_again_and_says_when_rounds_arent_kept(qapp, fakes):
    # review (BLOCKING 2): he copies the setup, plays a round in his AI, comes back to Settings — the row says it then,
    # never only after a restart. With *Keep practice rounds* off, no round is kept: never "No round yet".
    from datetime import datetime
    page, store, shell = make(fakes, {"practice_keep_rounds": False})
    line = page.live.parts["practice_then"]["round"]
    assert wait_until(lambda: line.text() == S.PIYO_NOT_KEPT)
    store.file["practice_keep_rounds"] = True
    fakes.piyo = (datetime.now(), 3)
    reads = fakes.names().count("read_piyo")
    page.hide()
    page.show()                                                           # Settings in view again
    assert wait_until(lambda: fakes.names().count("read_piyo") > reads and line.text().endswith("3 words"))


def test_read_piyo_is_practice_rounds_own_read():
    from app import practice_rounds
    assert live.read_piyo("ja") == practice_rounds.last_round("ja")
