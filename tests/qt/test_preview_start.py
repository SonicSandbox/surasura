"""PREVIEW-FIRST's window half (`app/qt/preview_start.py`): the small window while a new preview goes in at the start,
over the real service, a signed stand-in feed and a temp install (`tests/test_preview_first.py`'s PC). What a wrong
answer would cost: a start that never opens, a *Not now* that doesn't, or words handed to the start lost in the swap."""
import pytest

from app import updater
from app.qt import preview_start, shell, single, start_gate, strings
from tests import update_kit as kit
from tests.test_preview_first import CONNECT, pc  # noqa: F401
from tests.test_services_updates import FakeSettings, TICK_ON


@pytest.fixture
def goes(qapp, pc, monkeypatch):  # noqa: F811
    shown = []
    real = preview_start.Going.__init__

    def made(self, app, version):
        real(self, app, version)
        shown.append(self.heading.text())
        assert not self.windowIcon().isNull()                                     # Surasura's own, on the taskbar too
    monkeypatch.setattr(preview_start.Going, "__init__", made)

    def go(**kw):
        return preview_start.goes_in(qapp, FakeSettings(TICK_ON), **kw)
    go.pc, go.shown = pc, shown
    yield go
    while preview_start._KEPT:
        pc.end(preview_start._KEPT.pop())


def test_the_window_shows_the_version_and_the_start_ends_once_it_is_armed(goes):
    assert goes() == (True, "")
    assert goes.shown[0] == strings.PREVIEW_FIRST.format(n=kit.NEW)
    assert len(goes.pc.launched) == 1 and updater.take_update_lock() is None      # (held until this process ends)
    assert goes() == (False, "") and len(goes.shown) == 1                         # armed: no window, no second try


def test_a_start_over_a_starts_own_swap_leaves_with_no_window(goes, monkeypatch):
    assert goes() == (True, "")
    goes.pc.end(preview_start._KEPT.pop())                                        # (that start's process ended)
    monkeypatch.setattr(updater, "_processes_in", lambda folder: {4321: folder} if folder == updater.swapper_dir() else {})
    assert goes() == (True, "") and len(goes.shown) == 1 and not preview_start._KEPT


def test_with_no_feed_there_is_no_window(goes, monkeypatch):
    monkeypatch.delenv("SURASURA_PREVIEW_FEED")
    assert goes() == (False, "") and not goes.shown


def test_not_now_opens_this_version_while_it_waits_for_cards(goes, monkeypatch):
    goes.pc.children = [CONNECT]
    real = preview_start.Going._said

    def said(self, what):
        real(self, what)
        if what[0] == "waits":
            assert self.line.text() == strings.PREVIEW_FIRST_WAITS.format(who="Cards made for you") or \
                self.not_now.is_set()
            self.close()                                                          # ✕ is *Not now*
    monkeypatch.setattr(preview_start.Going, "_said", said)
    assert goes() == (False, "") and not goes.pc.launched


def test_words_another_start_handed_over_are_never_lost_in_the_swap(goes):
    assert goes(asked=lambda: True) == (False, "") and not goes.pc.launched


def test_what_went_wrong_is_the_bars_line(goes, monkeypatch):
    def refused(_marker):
        raise OSError("blocked")
    monkeypatch.setattr(updater, "_launch_swapper", refused)
    went, line = goes()
    assert not went and line.startswith(f"Preview {kit.NEW} didn't go in: ") and "blocked" in line


@pytest.mark.parametrize("argv, restarted, asked", [(["surasura"], None, 1), (["surasura", "--report"], None, 0),
                                                    (["surasura"], "1", 0)])
def test_main_puts_it_in_before_the_library_opens_and_never_at_a_restart(qapp, monkeypatch, argv, restarted, asked):
    calls, opened = [], []

    class Claim:
        pending = []

        def claim(self, _args):
            return True

        def release(self):
            calls.append("released")
    monkeypatch.setattr(single, "SingleInstance", Claim)
    monkeypatch.setattr(shell, "prepare_process", lambda: None)
    monkeypatch.setattr(start_gate, "gate", lambda app, move=False: True)
    monkeypatch.setattr(preview_start, "goes_in", lambda app, asked=None: (calls.append("first"), (True, ""))[1])

    class Opened(Exception):
        pass

    def opens(**_kw):
        opened.append(1)
        raise Opened()
    monkeypatch.setattr(shell, "open_services", opens)
    monkeypatch.setattr(shell, "Services", opens)
    monkeypatch.setenv(shell.RESTARTED, restarted) if restarted else monkeypatch.delenv(shell.RESTARTED, raising=False)
    if asked:
        assert shell.main(argv) == 0 and calls == ["first", "released"] and not opened
    else:
        with pytest.raises(Opened):
            shell.main(argv)
        assert "first" not in calls and opened


def test_number_is_the_previews_own():
    assert preview_start.number("3.0.29.27") == ".27" and preview_start.number("3.0.30") == "3.0.30"
