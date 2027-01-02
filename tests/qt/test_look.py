"""The look, live (W2.1 row 9; the window's spec 05 §5.5, 08 G1.2-13 / -21, 02 §2.1).

What a wrong answer would cost: a theme switch that leaves half the window in the old theme (the header, the bar, the
title bar); Large text that grows the type but not the bar it sits in; a switch that writes more of settings.json
than its two keys (S16, the services' rule), or loses a key another program wrote; a switch that moves the run
signature (a full Generate for a colour: tests/test_settings_signatures.py proves it doesn't).
"""
import json

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication, QComboBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from app import path_utils, theme
from app.qt import shell, strings, style
from tests.qt.pixels import count, rgb_array


@pytest.fixture
def opened(qapp):
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.resize(1280, 800)
    win.show()
    QApplication.processEvents()
    yield win, services
    win.close()
    services.shutdown(0.5)


def _regions(win):
    arr = rgb_array(win.grab())
    header = arr[: win.findChild(type(win.footer), "header").height() - 2, :, :]
    footer = arr[-win.footer.height() + 2:, :, :]
    return header, footer


@pytest.mark.parametrize("text_size", ["L", "S", "M"])
def test_a_switch_repaints_the_window_in_the_new_size_on_the_one_theme(opened, text_size):
    """One theme in 3.0 (RS-1): the frame is the night's frame colour at every size; the size reaches the bar."""
    win, _services = opened
    win.set_look("S" if text_size != "S" else "L")
    ms = win.set_look(text_size)
    assert ms is not None and ms < 300                         # P-text's bar for a live switch (G1.2-21)
    assert style.current()[:2] == ("night", text_size)
    QApplication.processEvents()
    header, footer = _regions(win)
    c = theme.colours()
    assert count(footer, c["frame"], 2) >= footer.shape[0] * footer.shape[1] // 2
    assert count(header, c["frame"], 2) >= header.shape[0] * header.shape[1] // 3
    assert win.footer.height() == round(theme.size("footer", text_size))
    expected_pt = theme.font("body", text_size)[0] * style.PT_PER_PX
    assert QApplication.font().pointSizeF() == pytest.approx(expected_pt, abs=0.01)


def test_a_switch_writes_its_one_key_and_nothing_else(opened):
    win, services = opened
    path = path_utils.get_user_file("settings.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"target_language": "ja", "a_key_another_program_wrote": 7}, f)
    win.set_look("L")
    assert services.settings.flush(5)
    written = json.load(open(path, encoding="utf-8"))
    assert written == {"target_language": "ja", "a_key_another_program_wrote": 7, "text_size": "L"}


def test_an_unknown_size_keeps_the_current_one(opened):
    win, _services = opened
    win.set_look("L")
    win.set_look("XL")
    assert style.current()[:2] == ("night", "L")


def test_without_a_live_switch_it_asks_for_a_restart(opened, monkeypatch):
    win, services = opened
    monkeypatch.setattr(shell, "LIVE_LOOK", False)
    assert win.set_look("L") is None
    assert style.current()[:2] == (theme.DEFAULT_THEME, "M")  # unchanged until the next start
    assert win.bar_line.full() == strings.RESTART_TO_APPLY
    assert services.settings.get()["text_size"] == "L"       # saved for that start


# --- laptop fixes row 15: *Restart now* closes the quit's way, then the same program starts again ------------------ #
def test_restart_closes_the_window_saving_its_place_and_the_settings_tab(qapp):
    """What a wrong answer would cost: a restart that loses the new size (unsaved), or comes back at another size, place
    or tab than it left."""
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QGuiApplication
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    win.setGeometry(QRect(screen.left() + 30, screen.top() + 30, 1000, 700))     # (offscreen: test_shell's size)
    win.show_tab("settings")
    QApplication.processEvents()
    services.settings.set({"text_size": "L"})                  # the page's save, queued
    assert win.restart_asked is False
    win.restart()
    assert win.restart_asked is True and not win.isVisible()
    services.shutdown(0.5)                                     # main's quit: the settings written
    assert json.load(open(path_utils.get_user_file("settings.json"), encoding="utf-8"))["text_size"] == "L"
    saved = json.load(open(shell.state_path(), encoding="utf-8"))
    assert saved["tab"] == "settings" and saved["geometry"][2:] == [1000, 700]
    services = shell.Services()                                # the next start
    again = shell.open_window(qapp, services)
    assert again.current_tab() == "settings"
    assert (again.geometry().width(), again.geometry().height()) == (1000, 700)
    assert style.current()[1] == "L"                           # and at the new size
    again.close()
    services.shutdown(0.5)


class _OneInstance:
    """main()'s single-instance claim, recorded (never a real lock or pipe)."""

    def __init__(self, log):
        self.log = log

    def claim(self, _argv):
        return True

    def release(self):
        self.log.append("released")

    def stop_listening(self):
        pass

    class _Signal:
        def connect(self, _slot):
            pass
    activated = _Signal()


@pytest.mark.parametrize("restart", [True, False])
def test_main_starts_the_program_again_after_the_claim_goes_only_when_a_restart_was_asked(qapp, monkeypatch, restart):
    from app.qt import single as single_module, start_gate
    log, seen = [], {}
    real_window = shell.open_window

    def spy_window(app, services, state_file=None):
        win = seen["win"] = real_window(app, services, state_file)
        return win

    def fake_exec(*_a):
        win = seen["win"]
        win.first_frame.disconnect(win.start_duties)           # (the real duties stay unmade)
        if restart:
            win.restart()
        else:
            win.close()
        return 0

    class Chores:                                              # the store's close trigger, recorded (B2-4)
        def close(self, store=False):
            pass

        def close_store(self):
            log.append("store closed")

    def services(**_kw):
        made = shell.Services()
        made.chores, made.started = Chores(), True             # (as once the duties started: the close runs)
        return made
    monkeypatch.setattr(single_module, "SingleInstance", lambda: _OneInstance(log))
    monkeypatch.setattr(start_gate, "gate", lambda _app: True)
    monkeypatch.setattr(shell, "open_services", services)
    monkeypatch.setattr(shell, "open_window", spy_window)
    monkeypatch.setattr(QApplication, "exec", fake_exec)
    monkeypatch.setattr(shell, "prepare_process", lambda: None)
    monkeypatch.setattr(shell, "relaunch", lambda argv: log.append(("relaunch", list(argv))))   # never a real start
    from app.qt import hud
    meters, real_start = [], hud.Hud.start
    monkeypatch.setattr(hud.Hud, "start", lambda self: meters.append(self) or real_start(self))
    assert shell.main(["app_entry.py", "--hud"]) == 0
    # The HUD is stopped once main returns, its Windows-message filter off: left installed, the collector freed it on a
    # worker thread, where Qt's removal misses, and the next message crashed a later test (0xC0000005, row 35's runs)
    assert len(meters) == 1 and not meters[0].started and meters[0].messages.app is None
    assert log[0] == "released" and log[1] == "store closed"     # the claim goes before the store's close trigger
    if restart:
        # B2-4: the new start only once the store's close has ended — never beside the old process's 7–15 s close
        assert log[2:].count(("relaunch", ["app_entry.py", "--hud"])) == 1 and "relaunch" not in str(log[:2])
        assert log.index(("relaunch", ["app_entry.py", "--hud"])) > log.index("store closed")
    else:
        assert all(entry in ("released", "store closed") for entry in log)


def test_relaunch_starts_the_same_program_from_source_and_frozen(monkeypatch, tmp_path):
    import subprocess
    import sys
    started = []

    class FakePopen:
        def __init__(self, args, **kw):
            started.append((args, kw))
    monkeypatch.setattr(subprocess, "Popen", FakePopen)        # never a real start
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert isinstance(shell.relaunch(["app_entry.py", "--hud"]), FakePopen)
    import os
    assert started[-1][0] == [sys.executable, os.path.abspath("app_entry.py"), "--hud"]
    assert started[-1][1]["stdin"] == subprocess.DEVNULL
    shell.relaunch([shell.__file__])                           # `python -m app.qt.shell`
    assert started[-1][0] == [sys.executable, "-m", "app.qt.shell"]
    exe = str(tmp_path / "Surasura.exe")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", exe)
    shell.relaunch([exe])
    assert started[-1][0] == [exe]
    # alpha 4 M6: every new start carries the mark (in its environment, never its logged arguments)
    assert all(kw["env"][shell.RESTARTED] == "1" and shell.RESTARTED not in " ".join(args) for args, kw in started)


def test_the_restart_mark_is_read_once_and_taken_out_of_the_environment(monkeypatch):
    """Review F-5: the new start reads *Restart now*'s mark (`restart_mark`, on both of main's branches) and takes it
    out of its environment, so nothing it starts — and no later start of yours — inherits it."""
    import os
    monkeypatch.setenv(shell.RESTARTED, "1")
    assert shell.restart_mark() is True and shell.RESTARTED not in os.environ
    assert shell.restart_mark() is False, "read once"


def test_a_failed_relaunch_is_logged_never_raised(monkeypatch):
    import subprocess

    def refused(*_a, **_k):
        raise OSError("not found")
    monkeypatch.setattr(subprocess, "Popen", refused)
    assert shell.relaunch(["app_entry.py"]) is None


def test_in_the_window_the_settings_row_asks_esc_is_later_and_restart_now_closes_it(qapp):
    """The real page in the real window: the row's question is over the window (its router: Esc is *Later*), and
    *Restart now* reaches the shell's `restart`."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from app.qt import settings_strings as S
    from tests.qt.conftest import wait_until
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.resize(1280, 800)
    win.show()
    win.open_setting("text_size")
    page = win.settings_page
    assert wait_until(lambda: page.built, 20)
    control = page.row("text_size").controls[0]
    control.changed.emit("L")
    card = page.live.asking
    assert card is not None and card.title.text() == S.TEXT_SIZE_RESTART_ASK and card.window() is win
    QTest.keyClick(card, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert page.live.asking is None and win.isVisible() and win.restart_asked is False
    assert win.bar_line.full() == strings.RESTART_TO_APPLY
    control.changed.emit("S")
    page.live.asking.yes.click()
    QApplication.processEvents()
    assert win.restart_asked is True and not win.isVisible()
    services.shutdown(0.5)
    assert json.load(open(path_utils.get_user_file("settings.json"), encoding="utf-8"))["text_size"] == "S"
    assert json.load(open(shell.state_path(), encoding="utf-8"))["tab"] == "settings"


# --- the language's fonts, at the same size (LANG-SWITCH) ------------------------------------------------------------ #
def _families(*worn):
    return list(theme.font_families(*worn))


class _Sheets:
    """How often the stylesheet is put on while it stands."""

    def __init__(self, monkeypatch):
        self.asked = []
        monkeypatch.setattr(QApplication, "setStyleSheet", lambda _app, sheet: self.asked.append(sheet))


@pytest.mark.parametrize("script", [None, "t"])
def test_another_language_reaches_every_widget_and_the_stylesheet_is_never_put_on_again(opened, monkeypatch, script):
    """The sheet put on again worked out every widget of the window anew (~1.5 s with Settings built) for a change of
    font family. Qt hands a new family to no child under an application's sheet: each label, field, popup and second
    window must be reached, shown or not, polished or never shown — and nothing but its family may move."""
    from app.qt import settings_controls as controls
    win, _services = opened
    second = QWidget()                                         # a second window, never shown: nothing in it polished
    line = QVBoxLayout(second)
    name, field, box = QLabel("直すと骨の角"), QLineEdit("图书馆员"), QComboBox()
    name.setObjectName("pagetitle")
    number = controls.NumberField(1, 99, 7)                    # a font set by hand, in the language's families
    path, code = QLabel("E:\\Shows\\図書館"), QLabel("npm")
    font = path.font()
    font.setFamilies(list(theme.path_font_families("ja")))
    path.setFont(font)
    font = code.font()
    font.setFamilies(list(theme.MONO))                         # a face of its own: no language's
    code.setFont(font)
    for w in (name, field, box, number, path, code):
        line.addWidget(w)
    win.show_tab("settings")
    QApplication.processEvents()
    before = {w: (w.font().pointSizeF(), w.font().weight(), w.font().families()) for w in QApplication.allWidgets()}
    assert sum(f == _families("ja") for _pt, _w, f in before.values()) > 40
    sheets = _Sheets(monkeypatch)
    for language, worn in (("zh", ("zh", script)), ("ja", ("ja", None)), ("zh", ("zh", script)), ("ja", ("ja", None))):
        style.follow_language(QApplication.instance(), *worn)
        assert style.current() == ("night", "M", language)
        assert QApplication.font().families() == _families(*worn)
        for w, (size, weight, families) in before.items():
            kept = w.font()
            assert (kept.pointSizeF(), kept.weight()) == (size, weight), w
            assert kept.families() == (_families(*worn) if families == _families("ja") else families), w
        assert path.font().families() == list(theme.path_font_families(*worn))
        assert code.font().families() == list(theme.MONO)
    assert sheets.asked == []
    second.close()


def test_every_part_follows_the_language_whatever_order_qt_names_the_widgets_in(opened, monkeypatch):
    """Qt names the widgets in another order every run. A scroll area with a sheet of its own (the word card's) gives
    its viewport its own face each time the viewport's is set: reached before its scroll area, the viewport kept the
    face of the language left, in one run of three. Here the children are always named first."""
    from app.qt import word_peek
    win, _services = opened
    card = word_peek.WordPeek(win)                             # closed, as it stands in the window
    QApplication.processEvents()
    every = QApplication.allWidgets

    def depth(w):
        return 0 if w.parentWidget() is None else 1 + depth(w.parentWidget())
    monkeypatch.setattr(QApplication, "allWidgets", lambda *_app: sorted(every(), key=depth, reverse=True))
    assert card.scroll.viewport().font().families() == _families("ja")
    for left, came in (("ja", "zh"), ("zh", "ja"), ("ja", "zh")):
        style.follow_language(QApplication.instance(), came)
        QApplication.processEvents()
        assert card.scroll.viewport().font().families() == _families(came)
        assert [w for w in every() if w.font().families() == _families(left)] == []


def test_what_opens_after_a_language_follows_it_and_a_size_picked_then_still_reaches_every_part(opened):
    """A label made after the switch takes the new language's face; one that was there before it still follows a live
    text size, and keeps that face (its family is its own now: the sheet must still win on size and weight)."""
    win, _services = opened
    title = QLabel("骨", win)
    title.setObjectName("pagetitle")
    title.show()
    QApplication.processEvents()
    app = QApplication.instance()
    style.follow_language(app, "zh")
    late = QLabel("直", win)
    late.setObjectName("pagetitle")
    late.show()
    QApplication.processEvents()
    assert late.font().families() == title.font().families() == _families("zh")
    assert late.font().pointSizeF() == title.font().pointSizeF()
    win.set_look("L")
    QApplication.processEvents()
    for label in (title, late):
        assert label.font().pointSizeF() == pytest.approx(style.point_size("page-heading", "L"), abs=0.01)
        assert label.font().families() == _families("zh")
    style.follow_language(app, "ja")
    assert title.font().families() == late.font().families() == _families("ja")


def test_a_sentence_drawn_from_its_own_document_follows_another_language_and_is_laid_out_once_for_it(opened):
    """Settings' example sentences keep a document with a font of its own: no widget's font reaches it, so after a
    switch they were drawn, and measured, in the face of the language left (the page 37 px off at text size L)."""
    from app.qt.settings_ch_sentences import _Line
    win, _services = opened
    line = _Line(parent=win)
    line.set_line({"text": "やっと気がついた。", "word": [3, 6]})
    line.show()
    QApplication.processEvents()
    built = []
    build = line._build
    line._build = lambda: (built.append(1), build())
    for language in ("zh", "ja"):
        built.clear()
        style.follow_language(QApplication.instance(), language)
        assert line.doc.defaultFont().families() == _families(language)
        assert line.doc.toPlainText() == "やっと気がついた。"
        assert len(built) == 1
