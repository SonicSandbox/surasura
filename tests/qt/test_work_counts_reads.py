"""The same thing read twice in one press fails its measure (R6, COUNT-PAGES 2026-12-22; `tests/qt/work_counts.py`): a
file, a database question, a request to AnkiConnect, each planted in code that stands in the app's own folder. And a
`counts` test's word is checked: it did open, press or scroll the screen it names."""
import json
import os
import sqlite3
import urllib.request

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import QApplication, QScrollArea, QWidget

from tests.qt import work_counts as wc

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def planted():
    """Functions that count as the app's: compiled under a file name of app/qt/ (nothing is written there)."""
    def make(source, **names):
        space = dict(names, json=json, os=os, sqlite3=sqlite3, urllib=urllib)
        exec(compile(source, os.path.join(ROOT, "app", "qt", "planted_fixture.py"), "exec"), space)
        return space["press"]
    return make


@pytest.fixture
def words(tmp_path):
    path = tmp_path / "既知.json"
    path.write_text('["毎日", "旅行"]', encoding="utf-8")
    return str(path)


@pytest.fixture
def store(tmp_path):
    path = str(tmp_path / "図書館.db")
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE items (id INTEGER, title TEXT)")
        conn.executemany("INSERT INTO items VALUES (?, ?)", [(1, "夜市の味"), (2, "こたつ日和")])
    conn.close()
    return path


READ = "def press():\n    with open(path, encoding='utf-8') as f:\n        return json.load(f)\n"


def test_one_file_read_twice_in_a_press_fails_naming_it_and_both_places(qapp, planted, words):
    press = planted(READ, path=words)
    with wc.measure() as w:
        press()
    assert w.asked.counts == {"file": 1}
    with pytest.raises(AssertionError, match="read twice in one press") as red:
        with wc.measure():
            press()
            press()
    assert "既知.json" in str(red.value) and str(red.value).count("app/qt/planted_fixture.py:2 press") == 2
    with wc.measure(twice={"既知.json": "the test plants it"}):
        press()
        press()


def test_a_file_read_again_after_it_was_written_is_no_double(qapp, planted, words):
    """A save lands beside the file and is moved over it (`os.replace`), or is written straight: read afresh then."""
    press = planted(READ + "def swap():\n    with open(path + '.part', 'w', encoding='utf-8') as f:\n"
                    "        f.write('[]')\n    os.replace(path + '.part', path)\n"
                    "first = press\ndef press():\n    first()\n    swap()\n    first()\n"
                    "    with open(path, 'w', encoding='utf-8') as f:\n        f.write('[]')\n    first()\n", path=words)
    with wc.measure() as w:
        press()
    assert w.asked.counts["file"] == 3


def test_what_the_test_itself_reads_is_never_counted(qapp, words):
    with wc.measure() as w:
        for _ in range(2):
            with open(words, encoding="utf-8") as f:
                f.read()
    assert not w.asked.counts


ASK = ("def ask(n):\n    conn = sqlite3.connect(path)\n    try:\n"
       "        return conn.execute('SELECT title FROM items WHERE id = ?', (n,)).fetchall()\n"
       "    finally:\n        conn.close()\n")


def test_one_question_asked_twice_fails_and_two_different_ones_dont(qapp, planted, store):
    """The question is its SQL with its values, whichever connection asked: a second connection hides nothing."""
    with wc.measure() as w:
        planted(ASK + "def press():\n    ask(1), ask(2)\n", path=store)()
    assert w.asked.counts["question"] == 2
    with pytest.raises(AssertionError, match="WHERE id = 1"):
        with wc.measure():
            planted(ASK + "def press():\n    ask(1), ask(2), ask(1)\n", path=store)()


def test_a_question_asked_again_after_a_write_is_no_double(qapp, planted, store):
    press = planted(ASK + "def press():\n    ask(1)\n    conn = sqlite3.connect('file:' + "
                    "urllib.request.pathname2url(path) + '?mode=rw', uri=True)\n    with conn:\n"
                    "        conn.execute('UPDATE items SET title = ? WHERE id = 1', ('夜市',))\n    conn.close()\n"
                    "    return ask(1)\n", path=store)
    with wc.measure() as w:
        assert press() == [("夜市",)]
    assert w.asked.counts["question"] == 2


def test_one_request_made_twice_fails_though_its_answer_is_a_stand_in(qapp, planted, monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: None)
    source = ("def press(*actions):\n    for a in actions:\n        urllib.request.urlopen(urllib.request.Request("
              "'http://127.0.0.1:8765', data=json.dumps({'action': a}).encode()))\n")
    with wc.measure() as w:
        planted(source)("deckNames", "modelNames")
    assert w.asked.counts["request"] == 2
    with pytest.raises(AssertionError, match="deckNames"):
        with wc.measure():
            planted(source)("deckNames", "deckNames")


# --- a counts test's word is checked -------------------------------------------------------------------------------- #
NAME = "app/qt/planted_page.py:Planted"
Planted = type("Planted", (QScrollArea,), {"__module__": "app.qt.planted_page"})


def _page(tall):
    page = Planted()
    page.resize(200, 100)
    inner = QWidget()
    inner.setFixedSize(150, 900 if tall else 50)
    page.setWidget(inner)
    return page


def _wheel(page):
    vp = page.viewport()
    at = QPointF(50, 50)
    QApplication.sendEvent(vp, QWheelEvent(at, QPointF(vp.mapToGlobal(at.toPoint())), QPoint(0, 0), QPoint(0, -120),
                                           Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                           Qt.ScrollPhase.NoScrollPhase, False))


def test_a_counts_test_passes_only_when_it_did_what_it_says(qapp):
    page = _page(tall=True)

    @wc.counts(NAME, "open", "press", "scroll")
    def honest():
        with wc.measure(page):
            page.show()
        with wc.measure(page):
            _wheel(page)

    @wc.counts(NAME, "open")
    def never_opened():
        with wc.measure(page):
            pass

    @wc.counts(NAME, "press", still="planted")
    def says_still():
        with wc.measure(page):
            pass

    honest()
    with pytest.raises(AssertionError, match="says it counts"):
        never_opened()
    with pytest.raises(AssertionError, match="nothing to scroll"):
        says_still()
    page.hide()
    with pytest.raises(AssertionError, match="press"):
        wc.counts(NAME, "press")(lambda: None)()
