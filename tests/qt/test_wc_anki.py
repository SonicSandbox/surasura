"""Work counts on the Anki window and *Words it won't mine again* (COUNT-PAGES, 2026-12-22; the rules in
`tests/qt/work_counts.py` and the Qt guide's §3 *Work counts*): what one open, one press and one scroll notch cost, in
paints, widgets made and reads — counted, never timed. What a wrong answer would cost a learner: a list of decks that
flickers at every look at Anki, or Anki asked the same thing twice while its own window waits.

Anki is the suite's fake collection behind a patched `urlopen` (never a live Anki); the words' window stands on a real
store (`test_removed`'s).
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QToolButton

from app.connect import library
from app.qt import anki_window as QAW
from app.qt import unmined_words, windows
from tests.qt import work_counts as wc
from tests.qt.conftest import needs_in, wait_until
from tests.qt.test_anki_window import WORDS, _choose, _gates_closed, _no_anki_seen, _open, main   # noqa: F401
from tests.qt.test_removed import real   # noqa: F401
from tests.test_anki_window import FakeAnki

DECKS = ["TheBank"] + [f"冒険の本::第{n}章" for n in range(1, 25)]


@pytest.fixture
def anki(monkeypatch):
    fake = FakeAnki([{"word": w, "deck": d} for d in DECKS for w in WORDS[:2]], decks=["Grammar"])
    monkeypatch.setattr("urllib.request.urlopen", fake)
    return fake


def _notch(view):
    port = view.viewport()
    at = QPointF(port.width() / 2, port.height() / 2)
    QApplication.sendEvent(port, QWheelEvent(at, QPointF(port.mapToGlobal(at.toPoint())), QPoint(0, 0), QPoint(0, -120),
                                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                             Qt.ScrollPhase.NoScrollPhase, False))


def _scrolled(view, top):
    """One notch on `view`, counted."""
    bar = view.verticalScrollBar()
    assert bar.maximum() > 0, "nothing to scroll"
    wc.pointer_away(view)
    before = bar.value()
    with wc.measure(top) as w:
        _notch(view)
    assert bar.value() > before, w.report()
    return w


# --- the Anki window ------------------------------------------------------------------------------------------------ #
@wc.counts("app/qt/anki_window.py:AnkiWindow", "open")
def test_the_anki_window_opens_asking_anki_each_thing_once_and_opened_again_makes_and_asks_nothing(main, anki):
    _choose(main, decks=DECKS)
    with wc.measure() as w:
        win = _open(main)
    assert win.deck_list.count() == len(DECKS) and w.asked.counts["request"], w.report()
    # (each list drawn as it opens, then once more with what Anki said)
    assert max(win.deck_paints, win.add_paints, win.field_paints) <= 2, w.report()
    with wc.measure(win) as again:
        assert windows.show(main, QAW.NAME, QAW.AnkiWindow) is win
    assert again.created == 0 and again.painted == 0 and not again.asked.counts, again.report()


@wc.counts("app/qt/anki_window.py:AnkiWindow", "press")
def test_check_again_that_finds_the_same_paints_ankis_state_alone(main, anki):
    _choose(main, decks=DECKS)
    win = _open(main)
    wc.rest()
    with wc.measure(win) as w:
        QTest.mouseClick(win.btn_recheck, Qt.MouseButton.LeftButton)
        assert wait_until(lambda: not win._probing)
        wc.rest()
    line = wc.rect_in_window(win.state).united(wc.rect_in_window(win.btn_recheck))
    assert w.asked.counts["request"] and w.created == 0 and w.deleted == 0, w.report()
    assert w.paints_outside_rect(line) == [], (line, w.paints_outside_rect(line), w.report())


@wc.counts("app/qt/anki_window.py:AnkiWindow", "press")
def test_a_deck_taken_out_makes_no_other_row_again(main, anki):
    _choose(main, decks=DECKS)
    win = _open(main)
    wc.rest()
    rows = [win.deck_list.itemWidget(win.deck_list.item(i)) for i in range(len(DECKS))]
    button = rows[1].findChild(QToolButton)
    with wc.measure(win) as w:
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert wait_until(lambda: win._scope_press is None)
        wc.rest()
    left = [win.deck_list.itemWidget(win.deck_list.item(i)) for i in range(win.deck_list.count())]
    assert left == rows[:1] + rows[2:] and w.created == 0, w.report()


@wc.counts("app/qt/anki_window.py:AnkiWindow", "scroll")
def test_a_notch_in_the_decks_paints_inside_the_list_alone_and_makes_nothing(main, anki):
    _choose(main, decks=DECKS)
    win = _open(main)
    wc.rest()
    w = _scrolled(win.deck_list, win)
    # (its rounded ground is see-through at the corners: Qt paints the whole small list again, never past it)
    assert w.paints_outside(win.deck_list) == [] and w.created == 0 and w.hints == 0, w.report()


# --- Words it won't mine again -------------------------------------------------------------------------------------- #
MADE = [a + b for a in "冒険準備危有名素" for b in "価値求家族友学校"]


def _made(store):
    a = store.ids("now")[0]
    library.record_batch(store, a, {w: [1000 + n] for n, w in enumerate(MADE)}, "2026-12-01T10:00:00Z", batch="t-1")
    store.notes_gone([1000 + n for n in range(len(MADE))])


def alone(win):
    """The main window's own looks at the library ended, and Needs you worked out after them: one that comes round
    beside a measure would count in it (on a busy machine its gather landed in the words window's opening)."""
    win.looks.idle(10)
    win.looks.close()
    assert win.looks.idle(10) is not False
    wc.settle()                                                       # (their end told: it asks for a gather)
    assert needs_in(win)
    wc.quiet(win)


def _words(win):
    w = unmined_words.open_window(win)
    assert wait_until(lambda: not w._reading and w.reads, 10)
    return w


@wc.counts("app/qt/unmined_words.py:UnminedWindow", "open")
def test_the_words_window_opens_reading_each_thing_once_and_opened_again_makes_nothing(real):
    _store, win, _writer = real("ja", before=_made)
    alone(win)
    with wc.measure() as w:
        words = _words(win)
        wc.rest()
    assert len(words.lines) == len(MADE)
    assert w.most_moved()[0] < 10 < len(MADE), w.report()             # (its opening's few passes: never one a line)
    with wc.measure(words) as again:
        assert unmined_words.open_window(win) is words
    assert again.created == 0 and again.painted == 0, again.report()


@wc.counts("app/qt/unmined_words.py:UnminedWindow", "press")
def test_allow_again_takes_one_line_out_and_makes_no_other_again(real):
    _store, win, writer = real("ja", before=_made)
    alone(win)
    words = _words(win)
    wc.rest()
    reads, kept = words.reads, dict(words.lines)
    gone = words.order[2]
    with wc.measure(words, twice=wc.HANDLE) as w:
        words.lines[gone].allow.click()
        assert wait_until(lambda: not win.moves.tickets and not words._reading and words.reads > reads, 10)
        wc.rest()
    assert gone not in words.lines and all(words.lines[k] is kept[k] for k in words.order), w.report()
    assert words.reads == reads + 1, w.report()


@wc.counts("app/qt/unmined_words.py:UnminedWindow", "scroll")
def test_a_notch_in_the_words_paints_the_strip_it_exposes(real):
    _store, win, _writer = real("ja", before=_made)
    alone(win)
    words = _words(win)
    wc.rest()
    port, bar = words.body_scroll.viewport(), words.body_scroll.verticalScrollBar()
    w = _scrolled(words.body_scroll, words)
    moved = bar.value()                                               # (from the top)
    assert w.union_in(wc.rect_in_window(port)) <= (moved + wc.STRIP_SLACK_PX) * port.width(), (moved, w.report())
    assert w.paints_outside(port, bar) == [] and w.created == 0, w.report()
    shot = words.grab().toImage()                                     # its ground is the window's own, at the margin
    at = words.body_scroll.mapTo(words, QPoint(0, 0))
    ratio = shot.devicePixelRatio()
    inside, margin = [shot.pixelColor(round(x * ratio), round((at.y() + words.body_scroll.height() - 2) * ratio)).name()
                      for x in (at.x() + 1, 3)]
    assert inside == margin, (inside, margin)
