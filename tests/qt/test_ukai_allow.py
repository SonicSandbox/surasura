"""鵜 Ukai's Allow card in the window (app/qt/ukai_allow.py, the shell's `ukai_extension` / `_ukai_allow`, the
bridge's `ukai_asked`; Ukai SPEC §0 U4: one Allow, nothing typed).

What a wrong answer would cost a learner: Ukai's ask never reaching the window (pairing impossible), or reaching it on
the door's thread (a crash); a card that pairs on Esc, a click beside it or *Not now*; a code left on the card
(UKAI-PAIR-1: only Ukai's pinned ids reach it, nothing to match); the unpacked id's caution missing (its key is
public); while the class is off, any card; and (UKAI-SETUP) a door listening for Ukai before the learner chose it.
"""
import http.client
import json
import socket
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtTest import QTest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton

from app import door
from app.services import ukai_pairing
from app.qt import confirm, shell, strings
from tests.qt.conftest import wait_until

ORIGIN = "chrome-extension://" + ukai_pairing.DEV_ID       # every unpacked Ukai's id (its manifest's "key")


@pytest.fixture
def main(qapp):
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.resize(1100, 700)
    win.show()
    yield win
    win.close()
    services.shutdown(0.5)


def _free_port():
    with socket.socket() as s:
        s.bind((door.HOST, 0))
        return s.getsockname()[1]


@pytest.fixture
def paired_door(main, tmp_path, monkeypatch):
    """The window's own Ukai class, built on a thread as the door's start builds it, on a real door."""
    from app.services import ukai_pairing
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    monkeypatch.setattr(ukai_pairing, "path", lambda: str(tmp_path / "roaming" / ukai_pairing.FILE))
    built = []
    t = threading.Thread(target=lambda: built.append(main.ukai_extension()))
    t.start()
    t.join(10)
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=built[0]).start()
    yield d
    d.stop()


def _call(d, method, path, body=None, token=None):
    """On a thread (the window's loop keeps running meanwhile) -> a box filled with (status, answer)."""
    box = []

    def run():
        conn = http.client.HTTPConnection(door.HOST, d.ext_port, timeout=10)
        headers = {"Host": f"{door.HOST}:{d.ext_port}", "Origin": ORIGIN} if method == "POST" else \
            {"Host": f"{door.HOST}:{d.ext_port}"}
        if token is not None:
            headers[door.EXT_TOKEN_HEADER] = token
        data = None if body is None else json.dumps(body).encode("utf-8")
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        box.append((r.status, json.loads(r.read().decode("utf-8"))))
        conn.close()

    threading.Thread(target=run, daemon=True).start()
    assert wait_until(lambda: box, 10)
    return box[0]


def _card(win):
    cards = [c for c in win.findChildren(confirm.Confirm) if c.isVisible()]
    return cards[0] if cards else None


def _texts(card):
    return " ".join(label.text() for label in card.findChildren(QLabel))


def _press(card, text):
    [button] = [b for b in card.findChildren(QPushButton) if b.text() == text]
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()


def test_ukais_ask_opens_the_allow_card_with_no_code_and_allow_pairs(main, paired_door):
    status, asked = _call(paired_door, "POST", "/v1/pair", {"version": "1.0.0"})
    assert status == 200
    assert wait_until(lambda: _card(main) is not None, 10), "the card opens on the window's thread"
    card = _card(main)
    words = _texts(card)
    assert set(asked) == {"ok", "pair", "wait_s"}, "no code in the answer"
    assert "Allow 鵜 Ukai to send to Surasura?" in words and "鵜飼" not in words, "U1: the one character"
    assert strings.UKAI_ALLOW_UNPACKED in words, "the unpacked id's key is public: the caution line"
    assert not any(ch.isdigit() for ch in words), "no code to match"
    assert _call(paired_door, "GET", "/v1/pair/" + asked["pair"])[1]["state"] == "waiting"
    _press(card, strings.UKAI_ALLOW_YES)
    status, got = _call(paired_door, "GET", "/v1/pair/" + asked["pair"])
    assert got["state"] == "allowed" and main.ukai_pairing.pairing() == (ORIGIN, got["token"])


@pytest.mark.parametrize("how", ["not now", "esc"])
def test_not_now_or_esc_pairs_nothing(main, paired_door, how):
    status, asked = _call(paired_door, "POST", "/v1/pair", {"version": "1.0.0"})
    assert wait_until(lambda: _card(main) is not None, 10)
    card = _card(main)
    if how == "esc":
        QTest.keyClick(QApplication.focusWidget() or card, Qt.Key.Key_Escape)
        QApplication.processEvents()
    else:
        _press(card, strings.UKAI_ALLOW_NO)
    assert _call(paired_door, "GET", "/v1/pair/" + asked["pair"])[1]["state"] == "denied"
    assert main.ukai_pairing.pairing() is None and main.isVisible()


def _started(main, monkeypatch, tmp_path):
    """The real window's door start, door.start recorded -> [(the extension it was handed, listen)]."""
    started = []
    from app.services import journey_door
    monkeypatch.setattr(journey_door, "enabled", lambda: True)
    monkeypatch.setattr(shell, "refresh_ukai", lambda: None)
    monkeypatch.setattr(ukai_pairing, "path", lambda: str(tmp_path / "roaming" / ukai_pairing.FILE))
    monkeypatch.setattr(door, "start", lambda routes, folder, on_error=None, extension=None, listen=True, on_call=None:
                        started.append((extension, listen)))
    shell.start_door(main).join(10)
    QApplication.processEvents()
    return started


def test_as_shipped_the_window_builds_ukais_class_but_listens_only_once_chosen(main, monkeypatch, tmp_path):
    """3.0.28 (the switch on): the window's door gets Ukai's class (its pairing read from a file, no card), told not
    to listen on a fresh profile; once *Add Ukai to your browser* was pressed (`ukai_chosen`), told to listen."""
    assert door.EXTENSION_ON is True
    [(extension, listen)] = _started(main, monkeypatch, tmp_path)
    assert extension is not None and listen is False and main.ukai_pairing.pairing() is None and _card(main) is None
    main.services.settings.set({"ukai_chosen": True})
    [(extension, listen)] = _started(main, monkeypatch, tmp_path)
    assert extension is not None and listen is True and _card(main) is None


def test_while_off_the_window_starts_its_door_with_no_pairing_and_no_card(main, monkeypatch, tmp_path):
    """The switch off (a build without Ukai): no class, no pairing, no card — whatever the learner chose."""
    monkeypatch.setattr(door, "EXTENSION_ON", False)
    main.services.settings.set({"ukai_chosen": True})
    assert _started(main, monkeypatch, tmp_path) == [(None, False)]
    assert not hasattr(main, "ukai_pairing") and _card(main) is None


def test_a_newer_ask_drops_the_card_whose_pairing_was_let_go(main):
    """Review S-2: a card left open past its pairing's wait, then Ukai asks again: one card on screen, the newer one;
    the old one answers nothing."""
    from app.qt import ukai_allow
    from app.services import ukai_pairing

    class Pairing:
        answers = []

        def answer(self, pair_id, yes):
            self.answers.append((pair_id, yes))

    pairing = Pairing()
    old = ukai_pairing.Request("a" * 22, ORIGIN, ORIGIN.split("//")[1], None, "1.0.0", False)
    other = "aapbdbdomjkkjkaonfhkkikfgjllcleb"          # a store's Ukai: told apart by its store line
    new = ukai_pairing.Request("b" * 22, "chrome-extension://" + other, other, "Edge Add-ons", "1.0.0", False)
    ukai_allow.ask(main, pairing, old)
    assert wait_until(lambda: _card(main) is not None, 5)
    ukai_allow.ask(main, pairing, new)
    assert wait_until(lambda: len([c for c in main.findChildren(confirm.Confirm) if c.isVisible()]) == 1, 5)
    assert "Edge Add-ons" in _texts(_card(main)) and pairing.answers == []
    _press(_card(main), strings.UKAI_ALLOW_YES)
    assert pairing.answers == [("b" * 22, True)]


def test_ukais_youtube_links_run_on_the_windows_thread_once_paired(main, paired_door, monkeypatch):
    """U-S3 (鵜 Ukai's `POST /v1/youtube`): the paired extension's links reach the window's own thread (the
    downloader's run touches its widgets: never on the door's), as #474's relay did; unpaired, nothing runs."""
    from types import SimpleNamespace
    from modules.ukai import qt_youtube, youtube
    ran = []
    monkeypatch.setattr(youtube, "refused", lambda values, hold=True: None)     # (the downloader on, its tick given)
    monkeypatch.setattr(qt_youtube, "run", lambda win, urls, release, auto=False, captions=None: ran.append(   # (auto: his own Send's)
        (win, urls, threading.current_thread() is threading.main_thread(), auto)))
    monkeypatch.setattr(main.services, "writer", SimpleNamespace(language="ja"))
    links = {"schema": 1, "urls": ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]}
    assert _call(paired_door, "POST", "/v1/youtube", links, token="U" * 32)[0] == 401
    status, asked = _call(paired_door, "POST", "/v1/pair", {"version": "1.0.0"})
    assert wait_until(lambda: _card(main) is not None, 10)
    _press(_card(main), strings.UKAI_ALLOW_YES)
    token = _call(paired_door, "GET", "/v1/pair/" + asked["pair"])[1]["token"]
    assert _call(paired_door, "POST", "/v1/youtube", links, token=token) == (200, {"ok": True, "queued": 1})
    assert wait_until(lambda: ran, 10)
    assert ran == [(main, links["urls"], True, False)]
