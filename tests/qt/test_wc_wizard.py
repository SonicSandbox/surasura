"""Work counts on the setup wizard and its eight pages (COUNT-PAGES, 2026-12-22; the rules in
`tests/qt/work_counts.py`): what each page's opening, a press in it and a notch cost — counted, never timed. What a
wrong answer would cost a new learner: setup, the first thing they see, redrawn whole at each choice, or their Anki and
library asked the same thing twice for one page.

The presses and the scroll stand on `test_wizard`'s stand-in window; the openings are counted on the real services too
(a real store, the suite's fake Anki).
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app.qt import first_run
from tests.qt import work_counts as wc
from tests.qt.conftest import wait_until
from tests.qt.test_anki_window import WORDS, _no_anki_seen   # noqa: F401
from tests.qt.test_onb_start_page import Reader, StartApi, view
from tests.qt.test_removed import real   # noqa: F401
from tests.qt.test_wizard import FakeMiner, make, miner_look, rest   # noqa: F401
from tests.test_anki_window import FakeAnki


PASSES = {"order": 2}             # how often a page is drawn as it shows: Card order again as its new cards are counted


def _landed(wiz):
    assert wait_until(lambda: not wiz._anki_looking and not wiz._start_reading, 10)
    wc.rest(200)


def _presses(wiz):
    """Each page's own first press: a way, a switch, a pick that is not the one shown."""
    p = wiz.by_id
    return {"language": p["language"].channel.choice("zh"), "known": p["known"].channel.choice("fresh"),
            "shows": p["shows"].covers.switch, "order": p["order"].later.choice("mark"),
            "cards": p["cards"].make, "watching": p["watching"].channel.choice(p["watching"].NONE),
            "level": p["level"].auto, "start": p["start"].channel.choice("small")}


@wc.counts("app/qt/wizard.py:SetupWizard", "open", "press", "scroll")
@wc.counts("app/qt/wizard.py:LanguagePage", "open", "press", "scroll")
@wc.counts("app/qt/wizard.py:KnownPage", "open", "press", "scroll")
@wc.counts("app/qt/wizard.py:ShowsPage", "open", "press", "scroll")
@wc.counts("app/qt/wizard.py:OrderPage", "open", "press", "scroll")
@wc.counts("app/qt/wizard.py:CardsPage", "open", "press", "scroll")
@wc.counts("app/qt/wizard.py:WatchingPage", "open", "press", "scroll")
@wc.counts("app/qt/wizard.py:LevelPage", "open", "press", "scroll")
@wc.counts("app/qt/wizard.py:StartPage", "open", "press", "scroll")
def test_each_setup_page_opens_once_a_press_stays_in_it_and_a_notch_paints_the_strip(make):
    with wc.measure():
        wiz, shell, _api, _settings, _m = make(api=StartApi(), miner=FakeMiner(miner_look("ready", "3.9")),
                                               data={"connect_enabled": True, "words_per_day": 5})
    shell.services.library = Reader(view(True))
    wiz._start_offered = True
    wrong = []
    for page_id, page in wiz.by_id.items():
        at = wiz.pages.index(page)
        wiz._go(at)
        _landed(wiz)
        wiz._go(at - 1 if at else 1)                              # away and back: the page shown again
        _landed(wiz)
        wc.pointer_away()
        with wc.measure(shell) as w:
            wiz._go(at)
            _landed(wiz)
        drawn = sum(p.area for p in w.paints if p.widget is page) / (page.width() * page.height())
        print("WOPEN", page_id, drawn, w.report()[:330])
        if w.created or w.deleted or drawn > PASSES.get(page_id, 1) + .1:
            wrong.append((page_id, "open", drawn, w.report()))
        press = _presses(wiz)[page_id]
        area = wiz.stack.currentWidget()
        if press is None or not press.isVisible():
            wrong.append((page_id, "its press isn't on the page"))
            continue
        area.ensureWidgetVisible(press)
        wc.settle()
        unit = wc.one_pass(wiz, shell)
        with wc.measure(shell) as w:
            QTest.mouseClick(press, Qt.MouseButton.LeftButton)
            wc.rest(100)
        out = w.paints_outside(area, wiz.footer)
        print("WPRESS", page_id, unit, out[:3], w.report()[:330])
        if not w.painted or out or w.created or w.hints > unit * wc.PASS_SLACK:
            wrong.append((page_id, "press", unit, out[:3], w.report()))
        size = shell.size()
        for height in (520, 420, 340):                            # short enough that this page scrolls
            shell.resize(size.width(), height)
            wc.settle()
            if area.verticalScrollBar().maximum() > 0:
                break
        bar, port = area.verticalScrollBar(), area.viewport()
        bar.setValue(0)
        wc.pointer_away()
        at_mid = QPointF(port.width() - 4, port.height() / 2)     # (beside the choices: a combo takes no wheel)
        with wc.measure(shell) as w:
            QApplication.sendEvent(port, QWheelEvent(at_mid, QPointF(port.mapToGlobal(at_mid.toPoint())), QPoint(0, 0),
                                                     QPoint(0, -120), Qt.MouseButton.NoButton,
                                                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
        moved, seen = bar.value(), w.union_in(wc.rect_in_window(port))
        print("WSCROLL", page_id, shell.height(), moved, seen, port.width(), w.report()[:250])
        if not moved or seen > (moved + wc.STRIP_SLACK_PX) * port.width() or w.created:
            wrong.append((page_id, "scroll", moved, seen, port.width(), w.report()))
        shell.resize(size)
        wc.settle()
    assert not wrong, "\n".join(map(str, wrong))


def test_each_setup_page_asks_the_real_library_and_anki_each_thing_once(real, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen",
                        FakeAnki([{"word": w, "deck": "冒険"} for w in WORDS], decks=["準備"]))
    _store, win, _writer = real("ja")
    win.looks.idle(10)                                                # (the main window's own first looks are in)
    wc.quiet(win)
    wrong = []
    try:
        with wc.measure(win, twice=wc.HANDLE):
            wiz = first_run.open_again(win, miner=FakeMiner(miner_look("ready", "3.9")))
            _landed(wiz)
    except AssertionError as e:
        wrong.append(("the opening", str(e)))
        wiz = first_run.opened(win)
    wiz._start_offered = True
    for page_id, page in wiz.by_id.items():
        try:
            with wc.measure(win, twice=wc.HANDLE):
                wiz._go(wiz.pages.index(page))
                _landed(wiz)
        except AssertionError as e:
            wrong.append((page_id, str(e)))
    assert not wrong, "\n\n".join(f"{a}: {b}" for a, b in wrong)
