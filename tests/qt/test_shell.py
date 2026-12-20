"""The shell (W2.1 row 5; the window's spec 01 §1.5 item 1, 02 §2.1, 05 §5.2, §5.4, §5.9, 08 §8.4 G1.2-2 / -17).

What a wrong answer would cost:
  * Esc or the mouse's Back button closing the main window — Sonic's rule is the opposite (✅ G1.2-2: they close the
    topmost overlays, then a secondary window, never the main one);
  * a failure from the command line raising a dialog (✅ G0.3-1: the bar, never a box), or not showing at all;
  * Needs you vanishing after he has looked at it (P1.2-1: seen entries stop counting, and stay listed);
  * the window's place or tab written into settings.json (S16: nothing automatic writes it), lost, or restored off
    every screen;
  * a Blue frame before Sapphire (the look must be on the QApplication before the first paint);
  * tabs a keyboard can't reach, or a focus ring that isn't the accent (05 §5.9).
"""
import json
import os

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PyQt6.QtGui import QGuiApplication, QHelpEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QWidget

from app import path_utils, theme
from app.cli import contract
from app.qt import frame, shell, strings, style
from app.services import status as status_service
from tests.qt.conftest import wait_until
from tests.qt.pixels import count, rgb_array


@pytest.fixture
def services(qapp):
    s = shell.Services()
    yield s
    s.shutdown(0.5)


@pytest.fixture
def window(qapp, services):
    win = shell.open_window(qapp, services)
    win.show()
    QApplication.processEvents()
    yield win
    win.close()


def _snap(**kw):
    base = status_service.Snapshot((), None, (), None, None, None, 0.0)
    return base._replace(**kw)


# --- the window ---------------------------------------------------------------------------------------------------- #
def test_the_window_opens_with_its_title_edge_to_edge(window):
    assert window.windowTitle() == "Surasura — The Immersion Architect"
    assert window.minimumSize().width() == theme.WINDOW_MIN[0]
    assert window.centralWidget().layout().contentsMargins().left() == 0
    assert window.isVisible()


def test_the_header_holds_the_mark_the_wordmark_and_the_language_and_no_dead_buttons(window):
    from PyQt6.QtWidgets import QAbstractButton
    header = window.findChild(QWidget, "header")
    # its controls arrive with their features (G-2): + Add (W3.2 Q3: Extract's door is always there) and Report a
    # problem's bug (alpha 3 on: every version) are the only ones
    assert [b.objectName() for b in header.findChildren(QAbstractButton)] == ["addstone", "reportbug"]
    assert window.subline.text() == "日本語"
    assert window.wordmark.sizeHint().width() > 0


def _opened(qapp, services):
    win = shell.open_window(qapp, services)
    win.show()
    QApplication.processEvents()
    return win


def test_a_preview_build_carries_its_red_gem_on_the_names_line_and_no_other_build_does(qapp, services, monkeypatch):
    """BETA-CHANNEL (Sonic 2026-12-18, OPEN 62 d; CARD-BUILD 12-19, CARD-PICK 3 A): a preview (`<published>.<n>`)
    says so on the name's line, *Surasura ◆ .N* (the ruby, `frame.PreviewGem`), its version in the hover; a release,
    a beta or an odd version makes no widget at all. It sits in the name's own column — after the name, level with
    it, above the language line — so with the line as wide as a library makes it, nothing else in the header moves."""
    assert [shell.preview_number(v) for v in ("3.0.29.1", "3.0.29.12", "3.0.29", "3.0.30", "alpha7", "3.0.x.1",
                                              "3.0.29.1.2", "")] == ["1", "12", "", "", "", "", "", ""]
    beside = {}
    for version, text in (("3.0.29", None), ("3.0.29.2", ".2")):
        monkeypatch.setattr("app.__version__", version)
        win = _opened(qapp, services)
        try:
            gem = win.findChild(frame.PreviewGem, "previewgem")
            win.subline.setText("日本語 · 13 in Current · 66 files")       # the line a library gives it
            QApplication.processEvents()
            header = win.header
            beside[version] = win.subline.mapTo(header, win.subline.rect().topRight()).x()
            if text is None:
                assert win.preview_gem is None and gem is None
                continue
            assert gem is win.preview_gem and gem.text() == text and gem.isVisible()
            assert version in gem.toolTip() and "🔥" not in gem.toolTip()
            name = win.wordmark.mapTo(header, win.wordmark.rect().topLeft())
            at = gem.mapTo(header, gem.rect().topLeft())
            assert at.x() >= name.x() + win.wordmark.width()                  # after the name, never over it
            middle = at.y() + gem.height() / 2                                 # on its line, above the language
            assert name.y() <= middle <= name.y() + win.wordmark.height()
            assert at.y() + gem.height() <= win.subline.mapTo(header, win.subline.rect().topLeft()).y() + 2
            assert at.x() + gem.width() <= beside[version]                      # inside the column the line sets
        finally:
            win.close()
    assert beside["3.0.29"] == beside["3.0.29.2"]                              # the column as a release has it


def test_the_tabs_switch_pages_and_needs_you_is_hidden_while_nothing_waits(window):
    assert window.current_tab() == "current"
    assert window.tab_buttons["needs"].isHidden()
    window.tab_buttons["finished"].click()
    assert window.current_tab() == "finished"
    assert window.pages.currentWidget() is window.page_widgets["finished"]


def test_the_keyboard_reaches_every_tab_and_space_opens_its_page(window):
    # A tab bar is one stop for Tab (the selected tab, as a web tablist); the arrows move between tabs and Space opens
    # one (05 §5.9: every action reachable without a mouse).
    window.activateWindow()
    window._rest.setFocus()
    QTest.keyClick(window._rest, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is window.add_stone                # the header's + Add first (W3.2 Q3)
    QTest.keyClick(window.add_stone, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is window.report_button            # then Report a problem's bug (top right)
    QTest.keyClick(window.report_button, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is window.tab_buttons["current"]
    reached = [QApplication.focusWidget()]
    for _ in range(3):
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Right)
        reached.append(QApplication.focusWidget())
    assert reached == [window.tab_buttons["current"], window.tab_buttons["finished"], window.tab_buttons["stats"],
                       window.tab_buttons["settings"]]
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
    assert window.current_tab() == "settings"
    assert window.pages.currentWidget() is window.page_widgets["settings"]


def test_the_focus_ring_is_the_accent(window):
    b = window.tab_buttons["finished"]
    accent = style.colours()["accent"]                      # the window's own theme (Sapphire by default since G2.3)
    before = count(rgb_array(b.grab()), accent, 3)
    b.setFocus(Qt.FocusReason.TabFocusReason)
    QApplication.processEvents()
    after = count(rgb_array(b.grab()), accent, 3)
    assert before == 0 and after >= 2 * (b.width() + b.height())


# --- Needs you and the bar ------------------------------------------------------------------------------------------ #
def test_needs_you_shows_while_anything_is_listed_and_counts_only_unseen(window):
    unseen = status_service.Entry("Command line (status): it failed", "t", False)
    window.show_status(_snap(needs_you=(unseen,)))
    assert not window.tab_buttons["needs"].isHidden()
    assert window.tab_buttons["needs"].text() == strings.TAB_COUNT.format(name="Needs you", count=1)
    window.show_tab("needs")
    window.show_status(_snap(needs_you=(unseen._replace(seen=True),)))
    assert not window.tab_buttons["needs"].isHidden()          # looked at: still listed (P1.2-1)
    assert window.tab_buttons["needs"].text() == "Needs you"   # and no longer counted
    window.show_status(_snap())
    assert window.tab_buttons["needs"].isHidden()
    assert window.current_tab() == "current"                   # its page closed with it


def test_running_jobs_light_the_bar(window):
    window.show_status(_snap(lines=("Updating known words from Anki", "Generating · Reading your files 3 / 12")))
    assert window.bar_line.full() == "Updating known words from Anki · Generating · Reading your files 3 / 12"
    assert window.progress.busy and window.progress.share is None     # W3.1a: the header's hairline, whole and quiet
    window.show_status(_snap())
    assert window.bar_line.full() == "" and not window.progress.busy


def test_a_command_line_failure_shows_in_the_bar_within_a_poll_and_never_as_a_dialog(window, services, monkeypatch):
    opened = []
    monkeypatch.setattr(QDialog, "exec", lambda self: opened.append(self))
    # the reader starts at the file's end once the window first looks (a failure from before isn't news)
    assert wait_until(lambda: services.status._reader is not None, 5)
    contract._record_event({"type": "error", "contract": 1, "ok": False, "code": "bad-data", "exit": 1,
                            "message": "Surasura's settings (settings.json) can't be read.", "verb": "status",
                            "time": "2026-10-06T19:00:00"})
    assert wait_until(lambda: window.bar_failure.isVisibleTo(window), 5)
    assert window.bar_failure.full().startswith("⚠ Command line (status): Surasura's settings")
    assert not window.tab_buttons["needs"].isHidden()
    assert opened == [] and [w for w in QApplication.topLevelWidgets() if isinstance(w, QDialog)] == []


def test_the_ankiweb_mark_and_connects_line_show_only_when_they_exist(window):
    from app.services import phase as P
    window.show_status(_snap())
    assert window.anki_mark.isHidden() and "Connect: 3 waiting" not in window.phase.hover_text(P.MINER)
    window.show_status(_snap(ankiweb="AnkiWeb synced", connect="Connect: 3 waiting"))
    # W3.1a: the AnkiWeb mark's words live in the emerald's hover; alpha 3: Connect's line in Anki Miner's
    assert "AnkiWeb synced" in window.anki_mark.toolTip() and "Connect: 3 waiting" in window.phase.hover_text(P.MINER)


def test_open_the_logs_folder_goes_to_a_worker(window, monkeypatch):
    # (a Needs-you card's *Open the logs folder* asks the window: a9.1 took the bar's own chip away)
    calls = []
    monkeypatch.setattr(shell.bridge, "run_in_worker", lambda fn, *a, **k: calls.append((fn, a)))
    monkeypatch.setattr(shell.sys, "platform", "win32")
    window.show_status(_snap(failure="Command line (x): it failed", logs="C:/logs"))
    window.open_logs()
    assert len(calls) == 1                                     # one hand-over (round 8 row 45: `press.open`) …
    from app.qt import screens
    opened = []
    monkeypatch.setattr(screens, "open_with_system", opened.append)
    calls[0][0]()                                              # … which opens the logs folder, on that worker
    assert opened == ["C:/logs"]


# --- the look before the first paint ---------------------------------------------------------------------------------- #
class _FirstPaint(QObject):
    def __init__(self):
        super().__init__()
        self.window_colour = None

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Paint and self.window_colour is None:
            self.window_colour = QApplication.palette().window().color().name()
        return False


def test_with_a_retired_theme_saved_the_first_paint_is_the_night_at_the_saved_size(qapp):
    # 2.x-era 3.0 builds saved Sapphire (the default since G2.3); one theme now (RS-1): the night, never a failure
    services = shell.Services()
    services.settings.set({"app_theme": "sapphire", "text_size": "L"}, now=True)
    services = shell.Services()                                    # a fresh start reads it
    win = shell.open_window(qapp, services)
    spy = _FirstPaint()
    win.installEventFilter(spy)
    win.show()
    assert wait_until(lambda: spy.window_colour is not None)
    assert spy.window_colour == theme.colours("night")["bg"]
    assert style.current()[:2] == ("night", "L")
    win.close()
    services.shutdown(0.5)


# --- window_state.json ------------------------------------------------------------------------------------------------ #
def test_the_windows_place_and_tab_round_trip_and_never_touch_settings(qapp):
    settings_file = path_utils.get_user_file("settings.json")
    before = os.path.exists(settings_file) and open(settings_file, "rb").read()
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    win.setGeometry(QRect(screen.left() + 40, screen.top() + 40, 1000, 700))     # (offscreen's screen: 800 × 800)
    win.show_tab("finished")
    win.close()
    services.shutdown(0.5)
    saved = json.load(open(shell.state_path(), encoding="utf-8"))
    assert saved["tab"] == "finished" and saved["geometry"][2:] == [1000, 700]
    assert (os.path.exists(settings_file) and open(settings_file, "rb").read()) == before
    services = shell.Services()
    again = shell.open_window(qapp, services)
    assert again.current_tab() == "finished"
    assert (again.geometry().width(), again.geometry().height()) == (1000, 700)
    again.close()
    services.shutdown(0.5)


def test_a_place_off_every_screen_comes_back_on_one(qapp):
    with open(shell.state_path(), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "geometry": [-30000, -30000, 1200, 760], "maximized": False, "tab": "current"}, f)
    services = shell.Services()
    win = shell.open_window(qapp, services)
    screens = [s.availableGeometry() for s in QGuiApplication.screens()]
    assert any(win.geometry().intersected(s).width() >= 200 for s in screens)
    win.close()
    services.shutdown(0.5)


def test_a_corrupt_state_file_gives_the_defaults(qapp):
    with open(shell.state_path(), "w", encoding="utf-8") as f:
        f.write("{not json")
    services = shell.Services()
    win = shell.open_window(qapp, services)
    assert win.current_tab() == "current"
    assert win.geometry().width() >= theme.WINDOW_MIN[0]
    win.close()
    services.shutdown(0.5)


def test_fit_on_screens_keeps_a_visible_place_and_centres_a_lost_one():
    screens = [QRect(0, 0, 1920, 1040)]
    assert shell.fit_on_screens(QRect(100, 100, 1280, 800), screens) == QRect(100, 100, 1280, 800)
    lost = shell.fit_on_screens(QRect(5000, 100, 1280, 800), screens)
    assert abs(lost.center().x() - 960) <= 2 and abs(lost.center().y() - (520 + shell.CAPTION // 2)) <= 2


@pytest.mark.parametrize("screen", [QRect(0, 0, 1280, 720), QRect(0, 0, 1281, 721), QRect(-1280, -200, 1280, 1032)])
def test_fresh_u_a_first_window_lies_inside_its_screen_to_the_pixel_title_strip_too(screen):
    """Fresh-U row 21: on a two-monitor desk the first window opened across both. A window with no place saved, on a
    screen exactly as wide as the default (a 1920 px screen at 150 %), began at x -1 — on the screen to its left —
    with its title strip 1 px above (`QRect.center()` is half a pixel short). It now lies inside, to the pixel."""
    beside = QRect(screen.left() - 617, screen.top() - 574, 617, 1097)          # the other monitor, to its left
    placed = shell.fit_on_screens(QRect(-100000, -100000, *shell.DEFAULT_SIZE), [screen, beside])
    strip = QRect(placed.left(), placed.top() - shell.CAPTION, placed.width(), shell.CAPTION)
    assert screen.contains(placed) and screen.contains(strip)
    assert not beside.intersects(placed) and not beside.intersects(strip)
    assert abs(placed.center().x() - screen.center().x()) <= 1


def test_a_saved_place_is_made_usable_on_its_screen():
    # Review A5: too big for the screen → shrunk to it; hanging off an edge → moved in; the title bar above the
    # screen → brought down so it can be grabbed; a second screen keeps its own place.
    screens = [QRect(0, 0, 1920, 1040), QRect(1920, 0, 1280, 1024)]
    big = shell.fit_on_screens(QRect(0, 40, 3000, 2000), screens)
    assert big.width() <= 1920 and big.height() <= 1040 - shell.CAPTION and QRect(0, 0, 1920, 1040).contains(big)
    edge = shell.fit_on_screens(QRect(1500, 300, 1000, 700), screens[:1])
    assert edge.right() <= 1919 and edge.width() == 1000
    above = shell.fit_on_screens(QRect(300, 10, 1000, 700), screens)
    assert above.top() >= shell.CAPTION
    second = shell.fit_on_screens(QRect(2000, 100, 1000, 700), screens)
    assert second == QRect(2000, 100, 1000, 700)


@pytest.mark.parametrize("geometry", [[0, 0, 99999999999, 800], [0, 0, -5, 800], [0, 0, 1000.5, 700], "x",
                                      [1, 2, 3], [True, 0, 1000, 700]])
def test_a_damaged_saved_place_opens_the_window_at_the_default(qapp, geometry):
    # Review A5: an out-of-range number used to raise in open_window, so the window never opened at all.
    with open(shell.state_path(), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "geometry": geometry, "tab": "current"}, f)
    services = shell.Services()
    win = shell.open_window(qapp, services)
    assert win.geometry().width() >= theme.WINDOW_MIN[0]
    win.close()
    services.shutdown(0.5)


def test_a_state_file_from_another_version_is_not_read(qapp):
    with open(shell.state_path(), "w", encoding="utf-8") as f:
        json.dump({"version": 2, "geometry": [10, 40, 1000, 700], "tab": "settings"}, f)
    assert shell.read_state(shell.state_path()) == {}


def test_the_state_file_is_replaced_whole_or_not_at_all(qapp, monkeypatch):
    # Atomic (review A10: S6): a write that fails before its replace leaves the old file as it was.
    path = shell.state_path()
    shell.write_state(path, {"version": 1, "tab": "finished"})

    def broken_replace(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(shell.os, "replace", broken_replace)
    with pytest.raises(OSError):
        shell.write_state(path, {"version": 1, "tab": "settings"})
    assert json.load(open(path, encoding="utf-8"))["tab"] == "finished"


def test_a_maximised_window_opens_maximised_and_comes_forward_maximised(qapp):
    with open(shell.state_path(), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "geometry": [10, 40, 1000, 700], "maximized": True, "tab": "current"}, f)
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show_first()
    assert win.isMaximized()
    win.setWindowState(win.windowState() | Qt.WindowState.WindowMinimized)
    win.bring_to_front()
    assert win.isMaximized() and not win.isMinimized()          # review A6: never un-maximised
    win.close()
    services.shutdown(0.5)


def test_closing_says_so_before_the_window_hides(qapp):
    # Single instance stops listening on `closing` (review A10: S1, S2): the signal fires while still visible, and
    # main()'s wiring connects it.
    from app.qt import single
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    instance = single.SingleInstance()
    assert instance.claim([])
    shell.connect_instance(win, instance)
    seen = []
    win.closing.connect(lambda: seen.append((win.isVisible(), instance.server is None)))
    win.close()
    assert seen == [(True, True)] or seen == [(True, False)]
    assert instance.server is None                             # stopped listening by the time close returned
    assert seen[0][0] is True                                   # and closing came while the window was still shown
    instance.release()
    services.shutdown(0.5)


def test_the_window_process_hands_pythons_lock_on_every_millisecond(monkeypatch):
    import sys
    before_hook, before_interval = sys.excepthook, sys.getswitchinterval()
    try:
        shell.prepare_process()
        assert sys.getswitchinterval() == pytest.approx(0.001) == shell.SWITCH_INTERVAL_S
        assert sys.excepthook is shell._log_unhandled
    finally:
        sys.excepthook, _ = before_hook, sys.setswitchinterval(before_interval)
        shell.unwire_idle()                                     # (the rest of the session: no worker waits)


def test_the_window_process_tells_its_background_when_the_window_rests(qapp):
    """(Up next 2) The event dispatcher's own signals, wired once a process: inside a stretch of the window's thread
    (a slot running) the window is busy — a worker's step waits — and once the loop goes back to wait it is idle."""
    from PyQt6.QtCore import QTimer
    import sys
    from app.services import window_idle
    seen = []
    before = sys.getswitchinterval()
    try:
        shell.wire_idle()
        shell.wire_idle()                                       # (once a process)
        assert len(shell._IDLE_WIRED) == 1
        QTimer.singleShot(0, lambda: seen.append((window_idle.idle(), sys.getswitchinterval())))
        assert wait_until(lambda: seen, 5)                      # the slot ran (waited for: tests/FLAKES.md)
        # Mado-SP: inside the stretch Python's lock comes back to the window at once (on Windows every millisecond
        # still: PERF-LOCATE, the next test); at rest, every millisecond
        assert seen == [(False, pytest.approx(shell.AWAKE_SWITCH_INTERVAL_S))]
        assert shell.AWAKE_SWITCH_INTERVAL_S <= shell.SWITCH_INTERVAL_S
    finally:
        shell.unwire_idle()                                     # (its rest: every millisecond again)
        rested = sys.getswitchinterval()
        sys.setswitchinterval(before)
    assert rested == pytest.approx(shell.SWITCH_INTERVAL_S)
    assert window_idle.idle() and shell._IDLE_WIRED == []
    window_idle.busy()                                          # unwired: the window's process changes it no more
    window_idle.rest()
    assert sys.getswitchinterval() == pytest.approx(before)


def test_on_windows_the_awake_window_never_hands_pythons_lock_over_finer_than_a_millisecond(qapp):
    """PERF-LOCATE (2026-12-19, PERF-PROBE's row 0; Sonic's laptop #6GX059, 1–5.8 s holds): Windows' Python rounds a
    wait under 1 ms down to 0 ms, so at the window's old awake hand-over (0.25 ms) every thread waiting for the lock —
    the idle ones too, each time a timed wait of theirs ends — asked for it at every turn. On a 2-core share they took
    the cores from the window's thread, its stretch never ended, it never rested, and the fine hand-over stayed: a tab
    shown held the window 6–21 s, at 1 ms 0.1–0.2 s. So inside a stretch on Windows it is never finer than at rest
    (elsewhere a sub-millisecond wait is a real one: the fine hand-over stays)."""
    from PyQt6.QtCore import QTimer
    import sys
    from app.services import window_idle
    seen = []
    before = sys.getswitchinterval()
    try:
        sys.setswitchinterval(0.005)                            # (Python's own: the wiring must set it, not find it)
        shell.wire_idle()
        assert len(shell._IDLE_WIRED) == 1
        QTimer.singleShot(0, lambda: seen.append((window_idle.idle(), sys.getswitchinterval())))
        assert wait_until(lambda: seen, 5)                      # inside the slot's stretch (waited for: tests/FLAKES.md)
    finally:
        shell.unwire_idle()
        sys.setswitchinterval(before)
    awake, interval = seen[0]
    assert awake is False                                       # the window was told it woke: this is the awake one
    if sys.platform == "win32":
        assert interval == pytest.approx(0.001) == shell.SWITCH_INTERVAL_S
    else:
        assert interval == pytest.approx(0.00025)


def test_quitting_flushes_settings_and_tells_the_jobs(qapp, monkeypatch):
    services = shell.Services()
    calls = []
    monkeypatch.setattr(services.registry, "quit", lambda timeout=None, **kw: calls.append("jobs"))
    monkeypatch.setattr(services.settings, "flush", lambda timeout=None: calls.append("settings") or False)
    services.shutdown(0.1)
    assert calls == ["jobs", "settings"]
    log = os.path.join(path_utils.get_local_data_path(), "logs", "app_debug_log.txt")
    assert "not written" in open(log, encoding="utf-8").read()     # review A11: a lost change is logged


def test_after_the_window_closes_none_of_its_app_wide_filters_act(qapp):
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    win.close()
    services.shutdown(0.5)
    other = QWidget()
    other.show()
    QTest.keyClick(other, Qt.Key.Key_Escape)                    # no router left to close it
    assert other.isVisible()
    other.close()


def test_a_failure_line_stands_alone_in_the_bar_the_logs_are_one_place_in_settings(window):
    # a9.1 (Sonic: "Anything redundant we don't want"): the bar's *Open the logs folder* chip went — Settings › App ›
    # *Folders* › *Logs* is the one way to them (Send report carries them too)
    window.show_status(_snap(failure="Command line (x): it failed", logs="C:/logs"))
    assert window.bar_failure.isVisibleTo(window) and window.bar_failure_cross.isVisibleTo(window)
    footer = window.bar_failure.parentWidget()
    from PyQt6.QtWidgets import QAbstractButton
    texts = [b.text() for b in footer.findChildren(QAbstractButton) if b.isVisibleTo(window)]
    assert "Open the logs folder" not in texts and not hasattr(window, "logs_button")


def test_the_bars_lines_are_plain_text(window):
    window.show_status(_snap(ankiweb="<b>AnkiWeb</b> synced"))
    # W3.1a: in the emerald's hover — a provider's words are never markup there either (escaped, shown as written)
    assert "&lt;b&gt;AnkiWeb&lt;/b&gt; synced" in window.anki_mark.toolTip()
    assert "<b>" not in window.anki_mark.toolTip()


# --- Esc and Back (✅ G1.2-2) ---------------------------------------------------------------------------------------- #
def _overlay(window):
    o = QWidget(window.centralWidget())
    o.setGeometry(100, 100, 300, 200)
    window.register_overlay(o)
    o.show()
    return o


def test_esc_closes_every_open_overlay_at_once_and_never_the_main_window(window):
    a, b = _overlay(window), _overlay(window)
    QTest.keyClick(window, Qt.Key.Key_Escape)
    assert not a.isVisible() and not b.isVisible()
    assert window.isVisible()
    QTest.keyClick(window, Qt.Key.Key_Escape)                  # nothing open: Esc again leaves the window alone
    assert window.isVisible()


def test_the_mouse_back_button_does_what_esc_does(window):
    a = _overlay(window)
    QTest.mouseClick(window.centralWidget(), Qt.MouseButton.BackButton)
    assert not a.isVisible() and window.isVisible()
    QTest.mouseClick(window.centralWidget(), Qt.MouseButton.BackButton)
    assert window.isVisible()


def test_an_overlay_gone_after_its_router_raises_nothing(qapp):
    """At teardown the collector may clear the router's dict before an overlay's `destroyed` reaches `_forget` (seen
    once in a loaded --all: AttributeError 'overlays' escaped a slot)."""
    router = shell.EscapeRouter(None)
    overlay = QWidget()
    router.register(overlay)
    router._forget(QWidget())                                  # another overlay: this one stays
    assert router.overlays == [overlay]
    router.__dict__.clear()                                    # as the collector leaves a cyclic router
    router._forget(overlay)                                    # no AttributeError


def test_forward_does_nothing(window):
    a = _overlay(window)
    QTest.mouseClick(window.centralWidget(), Qt.MouseButton.ForwardButton)
    assert a.isVisible() and window.isVisible()


def test_esc_and_back_close_a_secondary_window(window):
    second = QWidget()
    second.setWindowTitle("a module window")
    second.show()
    QTest.keyClick(second, Qt.Key.Key_Escape)
    assert not second.isVisible() and window.isVisible()
    dialog = QDialog(window)
    dialog.show()
    QTest.mouseClick(dialog, Qt.MouseButton.BackButton)
    assert not dialog.isVisible() and dialog.result() == QDialog.DialogCode.Rejected and window.isVisible()


def test_esc_in_the_main_window_still_reaches_the_focused_field(window):
    from PyQt6.QtWidgets import QLineEdit
    seen = []

    class Field(QLineEdit):
        def keyPressEvent(self, e):
            seen.append(e.key())
            super().keyPressEvent(e)
    field = Field(window.centralWidget())
    field.show()
    field.setFocus()
    QTest.keyClick(field, Qt.Key.Key_Escape)
    assert seen == [Qt.Key.Key_Escape] and window.isVisible()


# --- the tooltip bubble -------------------------------------------------------------------------------------------- #
def _hover(widget):
    pos = QPoint(widget.width() // 2, widget.height() // 2)
    QApplication.sendEvent(widget, QHelpEvent(QEvent.Type.ToolTip, pos, widget.mapToGlobal(pos)))


def test_the_bubble_shows_the_tooltip_above_its_control_and_hides_on_a_press(window):
    tab = window.tab_buttons["finished"]
    _hover(tab)
    assert wait_until(lambda: window.tooltips.showing() is not None)
    assert window.tooltips.showing() == strings.TABS["finished"][1]
    bubble = window.tooltips.bubble.geometry()
    top = tab.mapToGlobal(QPoint(0, 0)).y()
    assert bubble.bottom() < top or bubble.top() > top + tab.height()        # beside it, never over it
    QTest.mouseClick(window.centralWidget(), Qt.MouseButton.LeftButton)
    assert window.tooltips.showing() is None


def test_keyboard_focus_shows_the_bubble(window):
    tab = window.tab_buttons["settings"]
    tab.setFocus(Qt.FocusReason.TabFocusReason)
    assert wait_until(lambda: window.tooltips.showing() == strings.TABS["settings"][1])


def test_the_bubble_waits_380_ms_then_60_within_half_a_second(window):
    from app.qt import freeze
    freeze.set_frozen(False)
    t = window.tooltips
    assert t.delay() == 380
    t._last_hidden = __import__("time").monotonic()
    assert t.delay() == 60


def test_a_real_hover_shows_the_bubble_after_380_ms_not_twice_that(window):
    # The mouse, not a hand-made tooltip event (review A2: Qt's own wait plus the bubble's was ~780 ms). Two clocks, so
    # a loaded machine can't fail it: Qt must hand the hover over at once (well under its old 380 ms), and the bubble
    # then waits its own 380 ms.
    import time
    from app.qt import freeze
    freeze.set_frozen(False)
    window.activateWindow()
    tab = window.tab_buttons["settings"]
    asked = []
    real_request = window.tooltips.request
    window.tooltips.request = lambda w: (asked.append(time.monotonic()), real_request(w))
    t0 = time.monotonic()
    QTest.mouseMove(tab, QPoint(tab.width() // 2, tab.height() // 2))
    assert wait_until(lambda: window.tooltips.showing() is not None, 5)
    shown = time.monotonic()
    assert asked, "the hover never reached the bubble"
    assert (asked[0] - t0) * 1000 < 250, (asked[0] - t0) * 1000       # Qt adds no wait of its own
    assert (shown - asked[0]) * 1000 >= 300                            # the bubble's 380 ms (a timer can't fire early)


def test_a_key_press_hides_the_bubble(window):
    _hover(window.tab_buttons["finished"])
    assert wait_until(lambda: window.tooltips.showing() is not None)
    QTest.keyClick(window.centralWidget(), Qt.Key.Key_A)
    assert window.tooltips.showing() is None


def test_back_closes_an_open_menu(window):
    from PyQt6.QtWidgets import QMenu
    menu = QMenu(window)
    menu.addAction("Move to top").triggered.connect(lambda: None)
    menu.popup(window.mapToGlobal(QPoint(100, 100)))
    assert wait_until(menu.isVisible)
    QTest.mouseClick(menu, Qt.MouseButton.BackButton)
    assert not menu.isVisible() and window.isVisible()


def test_the_bubble_is_placed_inside_the_screen():
    from PyQt6.QtCore import QSize
    from app.qt.tooltip import place
    screen = QRect(0, 0, 1000, 800)
    p = place(QSize(200, 40), QRect(900, 400, 80, 30), screen)          # near the right edge: pulled in
    assert p.x() + 200 <= 1000 and p.y() + 40 <= 400
    p = place(QSize(200, 40), QRect(100, 5, 80, 30), screen)            # at the top: flipped below
    assert p.y() >= 35


def test_coming_forward_raises_and_activates_the_window(window):
    # Offscreen has one active window whatever is asked (review S5 survived there): the calls themselves are checked.
    calls = []
    window.raise_ = lambda: calls.append("raise")
    window.activateWindow = lambda: calls.append("activate")
    window.showMinimized()
    window.bring_to_front(["--from", "a second start"])
    assert calls == ["raise", "activate"] and not window.isMinimized()


# --- a9.1: one app-wide filter for the bubble and Esc / Back ------------------------------------------------------- #
# Every event in the app passes an app-wide filter, each pass a call into Python: the bubble's and the router's were
# two (~25 % of a Settings switch and of opening the Settings tab, 250 %). Now one (`shell.AppFilter`): the cases each
# handled, through it, as before.
class _Spy:
    """Counts the calls into `cls.eventFilter` (the bubble's or the router's) while it lives."""

    def __init__(self, monkeypatch, cls):
        self.calls = []
        real = cls.eventFilter

        def counted(this, obj, event):
            self.calls.append(event.type())
            return real(this, obj, event)
        monkeypatch.setattr(cls, "eventFilter", counted)


def test_one_python_filter_sees_the_apps_events_and_only_the_ones_it_reads_go_further(window, monkeypatch):
    from app.qt import tooltip
    tips, router = _Spy(monkeypatch, tooltip.Tooltips), _Spy(monkeypatch, shell.EscapeRouter)
    target = window.tab_buttons["finished"]
    for kind in (QEvent.Type.User, QEvent.Type.UpdateRequest, QEvent.Type.LayoutRequest, QEvent.Type.Polish):
        QApplication.sendEvent(target, QEvent(kind))
    assert tips.calls == [] and router.calls == []            # an event neither reads goes on at once
    delivered = []

    class Count(QObject):
        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.KeyPress:
                delivered.append(obj)
            return False
    count_ = Count()
    QApplication.instance().installEventFilter(count_)
    try:
        QTest.keyClick(window.centralWidget(), Qt.Key.Key_A)  # (a key no one takes goes on to the parents: each a pass)
    finally:
        QApplication.instance().removeEventFilter(count_)
    assert delivered                                           # each read every pass once: one filter, never two
    assert tips.calls.count(QEvent.Type.KeyPress) == router.calls.count(QEvent.Type.KeyPress) == len(delivered)
    assert isinstance(window.app_filter, shell.AppFilter)


def test_a_control_without_a_tooltip_lets_qts_own_tooltip_event_go_on(window):
    plain = QWidget(window.centralWidget())
    plain.show()
    pos = QPoint(2, 2)
    ev = QHelpEvent(QEvent.Type.ToolTip, pos, plain.mapToGlobal(pos))
    assert window.app_filter.eventFilter(plain, ev) is False and window.tooltips.showing() is None


def test_a_control_with_a_tooltip_takes_qts_tooltip_event_so_only_the_bubble_shows(window):
    # Mutant M2: the bubble's filter answering True is what keeps Qt's own QToolTip from showing beside it.
    from app.qt import freeze
    freeze.set_frozen(True)
    tab = window.tab_buttons["finished"]
    pos = QPoint(2, 2)
    ev = QHelpEvent(QEvent.Type.ToolTip, pos, tab.mapToGlobal(pos))
    assert window.app_filter.eventFilter(tab, ev) is True and window.tooltips.showing() == tab.toolTip()


def test_focus_by_the_mouse_shows_no_bubble(window):
    from app.qt import freeze
    freeze.set_frozen(True)
    tab = window.tab_buttons["settings"]
    tab.setFocus(Qt.FocusReason.MouseFocusReason)
    QApplication.processEvents()
    assert window.tooltips.showing() is None


def _bubble_on(window, name="finished"):
    from app.qt import freeze
    freeze.set_frozen(True)
    tab = window.tab_buttons[name]
    _hover(tab)
    assert wait_until(lambda: window.tooltips.showing() is not None)
    return tab


@pytest.mark.parametrize("kind", ["wheel", "double-click", "deactivate", "drag-enter"])
def test_the_bubble_hides_on_each_of_its_events_anywhere(window, kind):
    from PyQt6.QtCore import QMimeData, QPointF
    from PyQt6.QtGui import QDragEnterEvent, QMouseEvent, QWheelEvent
    _bubble_on(window)
    elsewhere = window.centralWidget()
    at = QPointF(10, 10)
    event = {
        "wheel": lambda: QWheelEvent(at, at, QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
                                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False),
        "double-click": lambda: QMouseEvent(QEvent.Type.MouseButtonDblClick, at, at, Qt.MouseButton.LeftButton,
                                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier),
        "deactivate": lambda: QEvent(QEvent.Type.WindowDeactivate),
        "drag-enter": lambda: QDragEnterEvent(QPoint(10, 10), Qt.DropAction.CopyAction, QMimeData(),
                                              Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier),
    }[kind]()
    QApplication.sendEvent(elsewhere, event)
    assert window.tooltips.showing() is None


@pytest.mark.parametrize("kind", [QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.FocusOut])
def test_the_bubble_goes_when_its_own_control_is_left_hidden_or_unfocused_and_not_for_another(window, kind):
    from PyQt6.QtGui import QFocusEvent
    tab = _bubble_on(window)
    other = window.tab_buttons["settings"]

    def ev():
        return QFocusEvent(kind) if kind == QEvent.Type.FocusOut else QEvent(kind)
    QApplication.sendEvent(other, ev())
    assert window.tooltips.showing() is not None              # another control's: the bubble stays
    QApplication.sendEvent(tab, ev())
    assert window.tooltips.showing() is None


def test_the_bubble_goes_when_its_control_is_deleted(window):
    from PyQt6.QtWidgets import QPushButton
    b = QPushButton("Generate", window.centralWidget())
    b.setToolTip("Make the list again")
    b.show()
    from app.qt import freeze
    freeze.set_frozen(True)
    _hover(b)
    assert wait_until(lambda: window.tooltips.showing() == "Make the list again")
    b.deleteLater()
    from PyQt6.QtCore import QCoreApplication
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert window.tooltips.showing() is None


def test_esc_with_the_bubble_up_hides_it_and_still_closes_the_overlay(window):
    _bubble_on(window)
    o = _overlay(window)
    QTest.keyClick(window.centralWidget(), Qt.Key.Key_Escape)
    assert window.tooltips.showing() is None and not o.isVisible() and window.isVisible()


def test_esc_in_an_open_menu_is_the_menus_own(window):
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QMenu
    menu = QMenu(window)
    menu.addAction("Move to top").triggered.connect(lambda: None)
    menu.popup(window.mapToGlobal(QPoint(100, 100)))
    assert wait_until(menu.isVisible)
    esc = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert window.app_filter.eventFilter(menu, esc) is False   # the router leaves it to the menu
    menu.close()


def test_a_failure_in_the_bubbles_filter_never_takes_esc_with_it(window, monkeypatch):
    # The adversary's S3: as two filters, Qt called the router even when the bubble's raised; one filter must too.
    from app.qt import tooltip
    logged = []
    monkeypatch.setattr(shell, "_log_unhandled", lambda *info: logged.append(info[0]))

    def broken(self, obj, event):
        raise RuntimeError("wrapped C/C++ object has been deleted")
    monkeypatch.setattr(tooltip.Tooltips, "eventFilter", broken)
    o = _overlay(window)
    QTest.keyClick(window.centralWidget(), Qt.Key.Key_Escape)
    assert not o.isVisible() and window.isVisible() and RuntimeError in logged


def test_the_app_filter_goes_when_the_window_closes(qapp, services, monkeypatch):
    from app.qt import tooltip
    win = shell.open_window(qapp, services)
    win.show()
    QApplication.processEvents()
    win.close()
    tips, router = _Spy(monkeypatch, tooltip.Tooltips), _Spy(monkeypatch, shell.EscapeRouter)
    probe = QWidget()
    QTest.keyClick(probe, Qt.Key.Key_A)
    assert tips.calls == [] and router.calls == []


# --- W3.1a: the stones' sheet after the first frame (S1), Up Next's ↗ opens the journey (S5) ---------------------- #
def _seeded_window(qapp):
    from app.services import library_reader
    from tests.fixtures import window_seed
    seed = window_seed.build(files=window_seed.SMALL, language="ja")
    reader = library_reader.LibraryReader(seed.opener, language=seed.language, numbers=seed.numbers,
                                          mining=seed.mining, poll=0.02)
    services = shell.Services(library=reader)
    win = shell.open_window(qapp, services)
    win.resize(1280, 800)
    return win, services


def test_no_stones_sheet_build_starts_before_the_first_frame_and_one_is_asked_right_after(qapp, monkeypatch):
    """S1 (C-scope §5: no stone or art work before the first frame): a row asking for the sheet inside the first paint
    gets None — it paints stoneless — and no build starts; the first frame flushed, the shell asks for the sheet and its
    build starts on a worker, and lands."""
    from app.qt import stones
    started, framed = [], []
    real = stones._start
    monkeypatch.setattr(stones, "_start", lambda key: (started.append((key, bool(framed))), real(key)))
    win, services = _seeded_window(qapp)
    win.first_frame.connect(lambda: framed.append(1))
    key = stones._key(win.devicePixelRatioF() or 1.0, style.current()[1])
    kept = stones._SHEETS.pop(key, None)
    try:
        assert stones.get(win.devicePixelRatioF() or 1.0, style.current()[1]) is None    # a row's ask: stoneless
        assert started == [] and key in stones._BUILDING                                  # ... and nothing built yet
        win.show()
        assert wait_until(lambda: framed, 10)
        assert wait_until(lambda: started, 5)
        assert started[0] == (key, True), started                       # asked once the first frame came, not before
        assert all(after for _key, after in started)
        assert wait_until(lambda: key in stones._SHEETS, 20)             # it lands
    finally:
        win.close()
        services.shutdown(0.5)
        wait_until(lambda: key not in stones._BUILDING, 20)
        if key not in stones._SHEETS and kept is not None:
            stones._landed(key, kept)


def test_a_window_without_a_library_asks_for_no_sheet(qapp, monkeypatch):
    """No library, no row: the first frame lets other windows' builds go, and asks for nothing itself."""
    from app.qt import stones
    started = []
    monkeypatch.setattr(stones, "_start", lambda key: started.append(key))
    services = shell.Services()
    win = shell.open_window(qapp, services)
    framed = []
    win.first_frame.connect(lambda: framed.append(1))
    try:
        win.show()
        assert wait_until(lambda: framed, 10)
        QTest.qWait(30)        # a window, kept on purpose: after the first frame, no sheet may be asked for
        assert started == []
    finally:
        win.close()
        services.shutdown(0.5)


def test_up_nexts_new_words_link_opens_the_journey_on_a_worker_and_says_why_when_there_is_none(qapp, monkeypatch):
    """S5: *N new words ↗* on Up Next is wired to the journey opener (never a click that does nothing); with no journey
    on disk yet, the bar says it appears after the first Generate."""
    import threading
    win, services = _seeded_window(qapp)
    opened = []
    answer = [True]
    asked = []
    monkeypatch.setattr(services, "open_journey", lambda *file: asked.append(file) or opened.append(
        threading.current_thread() is threading.main_thread()) or answer[0])
    try:
        win.show()
        page = win.page_widgets["current"]
        assert wait_until(lambda: page.view_model is not None and not page.view_model.loading, 10)
        assert page.on_journey is not None
        row = page.view_model.rows[0]
        page.list.journey_requested.emit(row, row.episodes[0])
        assert wait_until(lambda: opened == [False])                    # opened, off the window's thread
        # Sonic 2026-10-24: ON that episode — the report's name for its file (its basename), never where it opens itself
        ep = shell.view_rows.journey_episode(row)                        # its next (all watched: its first, JO-3)
        assert asked == [(os.path.basename(ep.rel_path.replace("\\", "/")), ep.id)] and asked[0][0]   # + its item (E-NAMES)
        assert win.bar_line.full() not in (strings.JOURNEY_NONE_TIP, strings.JOURNEY_NONE_TIP_AUTO)
        assert wait_until(lambda: not win.presses.find("journey:open").live())   # (a click meanwhile does nothing)
        # JO-1 (Sonic 2026-10-24): an episode the journey doesn't list yet: opened where it opens by itself, and the
        # bar says why
        answer[0] = shell.JOURNEY_LACKS
        page.list.journey_requested.emit(row, row.episodes[0])
        assert wait_until(lambda: win.bar_line.full() == strings.JOURNEY_NOT_YET.format(ep=ep.label))
        assert wait_until(lambda: not win.presses.find("journey:open").live())
        answer[0] = False
        page.list.journey_requested.emit(row, None)
        assert wait_until(lambda: win.bar_line.full() ==
                          strings.by_itself(win, strings.JOURNEY_NONE_TIP, strings.JOURNEY_NONE_TIP_AUTO))
        assert asked[-1] == (), "no episode: the report opens where it opens by itself"
    finally:
        win.close()
        services.shutdown(0.5)


def test_a_stones_sheet_that_fails_to_draw_is_written_to_the_apps_log(monkeypatch):
    """L4: the frozen app has no stderr — a failed sheet build goes through `applog`, and is not tried again."""
    from app.qt import applog, stones
    logged = []
    monkeypatch.setattr(applog, "log", lambda area, msg: logged.append((area, msg)))
    key = (3.0, "M")                                    # a ratio no other test holds
    stones._BUILDING[key] = []
    try:
        stones._broke(key, (RuntimeError("out of memory"), "RuntimeError: out of memory"))
        assert logged and logged[0][0] == "stones" and "out of memory" in logged[0][1]
        assert key in stones._FAILED and key not in stones._BUILDING
    finally:
        stones._FAILED.discard(key)


def test_the_filter_asks_no_type_of_a_move_paint_resize_or_plain_event_while_no_bubble_waits(window, monkeypatch):
    """PERF-FIX: `event.type()` makes a Python enum (~0.5 µs) and 13–16k events pass a tab switch. An event whose
    class carries no type either filter reads is never asked; a plain event or a hide only while the bubble waits or
    shows (the only time Leave, Hide, a deferred delete or the window let go matter) — and a key is asked as before."""
    from PyQt6.QtCore import QSize, QTimerEvent
    from PyQt6.QtGui import QHideEvent, QMoveEvent, QPaintEvent, QResizeEvent, QShowEvent
    asked = []

    class Counting(frozenset):
        def __contains__(self, item):
            asked.append(item)
            return frozenset.__contains__(self, item)
    monkeypatch.setattr(shell, "_FILTERED", Counting(shell._FILTERED))
    plain = QWidget(window.centralWidget())
    for event in (QMoveEvent(QPoint(1, 1), QPoint(0, 0)), QPaintEvent(QRect(0, 0, 4, 4)),
                  QResizeEvent(QSize(4, 4), QSize(2, 2)), QShowEvent(), QHideEvent(), QTimerEvent(0),
                  QEvent(QEvent.Type.LayoutRequest), QEvent(QEvent.Type.Leave)):
        assert window.app_filter.eventFilter(plain, event) is False
    assert asked == []
    tab = _bubble_on(window)
    QApplication.sendEvent(tab, QEvent(QEvent.Type.Leave))     # the bubble up: its control's leave is read
    assert asked and window.tooltips.showing() is None
    asked.clear()
    tab = _bubble_on(window)
    QApplication.sendEvent(tab, QHideEvent())                   # ... and its control's hide (a real QHideEvent)
    assert QEvent.Type.Hide in asked and window.tooltips.showing() is None
    asked.clear()
    QTest.keyClick(window.centralWidget(), Qt.Key.Key_A)
    assert QEvent.Type.KeyPress in asked                        # a key: asked, as before
