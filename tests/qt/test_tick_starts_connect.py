"""YouTube's or bilibili's box ticked while a card pressed on the journey waits for it (KNOWN-STALE, 2026-12-22).

The mark under the pressed line asked for the tick; the tick given, Connect came only at its next start. What is held:
the YouTube window's own boxes, through the real window and settings, start Connect as a press does — the write landed,
off the window's thread — only when a press waits for that very tick, and the mark stops asking. What a wrong answer
costs: a card that never comes, or a tick that starts downloads nobody asked for.
"""
import threading

import pytest

pytest.importorskip("PyQt6")
pytest.importorskip("modules.youtube_downloader.qt_window")
from PyQt6.QtWidgets import QApplication

from app import settings_manager
from app.connect import door_routes, kick, online, swap
from app.connect import ledger as ledger_mod
from app.qt import shell, windows
from modules.youtube_downloader import qt_window
from tests.qt.conftest import wait_until


@pytest.fixture
def main(qapp):
    services = shell.Services()
    services.settings.set({"connect_enabled": True}, now=True)
    win = shell.open_window(qapp, services)
    win.show()
    yield win
    win.close()
    services.shutdown(0.5)
    assert services.settings.flush(10)


@pytest.fixture
def kicked(monkeypatch):
    calls = []
    keys = ("youtube_risk_acknowledged", "bilibili_risk_acknowledged", "bilibili_cookies")

    def record(settings, videos=False):
        on_disk = settings_manager.load_settings()
        calls.append((threading.current_thread() is threading.main_thread(), {k: on_disk.get(k) for k in keys}))
    monkeypatch.setattr(kick, "kick", record)
    return calls


def _press(why):
    """A card pressed on a Japanese line, waiting for `why`."""
    with ledger_mod.Ledger() as ledger:
        swap.ensure(ledger)
        got = swap.make_card("ja", "借りる", line_id="5:3000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                             state_of=lambda w, r: None, line="本を借りる")
        swap.say_why(ledger, got["id"], why)


def _mark():
    return door_routes.swaps_state("ja", None, None)[0]["why"]


def _looked(main, monkeypatch):
    """Each tick's look, as it ends (a tick that starts nothing leaves nothing else to wait for)."""
    from app.qt import settings_store
    ended, real = [], settings_store._kick_ticked
    monkeypatch.setattr(settings_store, "_kick_ticked", lambda service: (real(service), ended.append(1))[0])
    return ended


def test_youtubes_box_ticked_starts_connect_for_the_card_that_waits(main, kicked, monkeypatch):
    _press(online.NOT_TICKED)
    assert online.NOT_TICKED in _mark()
    w, ended = windows.show(main, qt_window.NAME, qt_window.DownloaderWindow), _looked(main, monkeypatch)
    w.risk.setChecked(True)
    assert wait_until(lambda: ended)
    assert len(kicked) == 1 and kicked[0][0] is False and kicked[0][1]["youtube_risk_acknowledged"] is True
    assert _mark() == door_routes.ASK_NEXT_START
    monkeypatch.setattr(door_routes, "_connect_running", lambda: True)       # (as the started one holds its lock)
    assert _mark() == door_routes.ASK_SOON
    w.risk.setChecked(False)                                                 # taken back: nothing starts
    assert wait_until(lambda: len(ended) == 2) and len(kicked) == 1


def test_bilibilis_tick_and_sign_in_start_it_once_both_are_given(main, kicked, monkeypatch):
    _press(online.BILIBILI_NOT_TICKED)
    w, ended = windows.show(main, qt_window.NAME, qt_window.DownloaderWindow), _looked(main, monkeypatch)
    w.bilibili_risk.trigger()
    assert wait_until(lambda: ended) and kicked == [] and online.BILIBILI_NO_LOGIN in _mark()
    w.bilibili_firefox.trigger()
    assert wait_until(lambda: len(ended) == 2)
    assert [seen["bilibili_cookies"] for _main, seen in kicked] == ["firefox"]


def test_the_sign_in_chosen_while_the_ticks_look_still_runs_is_looked_at_after_it(main, kicked, monkeypatch):
    # why: a press's work already running takes no second one: the sign-in that completed it was never looked at
    _press(online.BILIBILI_NOT_TICKED)
    from app.qt import settings_store
    real, first, go, ended = settings_store._kick_ticked, threading.Event(), threading.Event(), []

    def look(service):
        real(service)
        if not first.is_set():
            first.set()
            go.wait(10)
        ended.append(1)
    monkeypatch.setattr(settings_store, "_kick_ticked", look)
    w = windows.show(main, qt_window.NAME, qt_window.DownloaderWindow)
    w.bilibili_risk.trigger()
    assert wait_until(first.is_set)
    written = []
    main.bridge.settings_written.connect(written.extend)
    w.bilibili_firefox.trigger()
    assert wait_until(lambda: "bilibili_cookies" in written)
    go.set()
    assert wait_until(lambda: len(ended) == 2)
    assert [seen["bilibili_cookies"] for _main, seen in kicked] == ["firefox"]


def test_a_tick_with_no_card_waiting_for_it_starts_nothing(main, kicked, monkeypatch):
    _press(online.BILIBILI_NOT_TICKED)                                       # (another site's)
    w, ended = windows.show(main, qt_window.NAME, qt_window.DownloaderWindow), _looked(main, monkeypatch)
    w.risk.setChecked(True)
    assert wait_until(lambda: ended)
    for _ in range(20):
        QApplication.processEvents()
    assert kicked == []
