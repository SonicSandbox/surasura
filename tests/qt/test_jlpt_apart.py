"""JLPT-APART walked as a learner walks it: Stats › JLPT › *n words Surasura can't count yet* opens onto the same grid
and panel as the level's other words; ✓ marks that word, the bar follows, Undo takes it back; a new read keeps it.

What a wrong answer would cost a learner: a fold of dead text, a ✓ that marks another word known or is gone after a
Generate, a ⛏ that asks for a card nothing can make, a closed fold that costs the page its speed.
"""
import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from app import jlpt
from app.qt import strings
from app.qt.stats_jlpt import Beside
from app.services import grammar_marks
from tests.qt.conftest import wait_until
from tests.qt.test_stats_page import _settle, main  # noqa: F401  (the main window fixture)
from tests.qt.test_yardstick_loanwords import library  # noqa: F401  (a real episode in a real token store)


@pytest.fixture
def section(main, library, monkeypatch):
    monkeypatch.setattr(grammar_marks, "_UNDO", {})
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    section.set_level("N5")
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    _settle(page)
    return section


def _press(section, word):
    grid = section.apart.grid
    grid.ensure(10 ** 6)
    cell = next(c for c in grid.cells if c.word == word)
    rect = grid.items[grid._at[cell.key]][0]
    QTest.mouseClick(grid, Qt.MouseButton.LeftButton, pos=QPoint(int(rect.center().x()), int(rect.center().y())))
    return cell


def _level(section):
    return next(level for level in section.levels if level[0] == section.level)


def test_the_fold_opens_onto_the_same_grid_and_a_check_marks_that_word_alone(main, section, library, monkeypatch):
    toasts = []
    monkeypatch.setattr(main.toasts, "show", lambda message, undo=None, **_k: toasts.append((message, undo)))
    assert section.apart is None, "a shut fold makes nothing"
    apart = [w for w in jlpt.words() if w.level == "N5" and w.key is None]
    assert f"{len(apart)} words" in section.more_state.text()
    QTest.mouseClick(section.more, Qt.MouseButton.LeftButton)
    assert isinstance(section.apart, Beside) and isinstance(section.beside, Beside)
    assert wait_until(lambda: section.apart.isVisible() and section.apart.panel.x() > 0, 5)
    assert [c.word for c in section.apart.grid.cells] == [w.word for w in apart]
    cell = _press(section, "毎年")
    panel = section.apart.panel
    assert panel.cell == cell and section.panel.cell is None, "its own panel, beside it"
    assert wait_until(lambda: panel.look is not None, 15) and panel.look.meaning
    assert panel.know.isVisible() and not panel.card.isVisible(), "no ⛏ for a word with no key"
    assert panel.know.toolTip() == strings.JLPT_PANEL_KNOW_APART_TIP
    with open(library, "rb") as f:
        raw = f.read()
    was = _level(section)
    QTest.mouseClick(panel.know, Qt.MouseButton.LeftButton)
    now = _level(section)
    assert panel.known and (now[2], now[6], now[1]) == (was[2] + 1, was[6] - 1, was[1]), "at once, before the write"
    assert wait_until(lambda: toasts, 10) and "毎年" in toasts[0][0]
    assert grammar_marks.known("ja", grammar_marks.WORDS) == {"毎年|まいねん"}
    with open(library, "rb") as f:
        assert f.read() == raw, "KnownWord.json untouched: まいとし stays as it was"
    section.load()                                          # the next read (a Generate, a restart): still known
    stale = section.detail
    assert wait_until(lambda: section.detail is not stale, 10)
    assert "毎年" in [c.word for c in section.apart.grid.cells], "in its place while you go on"
    section._filtered("known")
    assert _level(section) == now and "毎年" not in [c.word for c in section.apart.grid.cells]
    section._filtered("known")
    assert ("毎年", "まいねん") in [(c.word, c.reading) for c in section.grid.cells]
    toasts[0][1]()                                          # Undo, after that read
    assert wait_until(lambda: _level(section) == was and "毎年" in [c.word for c in section.apart.grid.cells], 10)
    assert grammar_marks.known("ja", grammar_marks.WORDS) == set()


def test_undo_before_any_read_puts_the_cell_and_the_bar_back(main, section, monkeypatch):
    toasts = []
    monkeypatch.setattr(main.toasts, "show", lambda message, undo=None, **_k: toasts.append((message, undo)))
    section.toggle_fold()
    cell = _press(section, "五日")
    was = _level(section)
    section.apart.panel.know.click()
    assert wait_until(lambda: toasts, 10)
    toasts[0][1]()
    assert wait_until(lambda: not section.apart.panel.known, 10)
    assert _level(section) == was and cell.key not in section.grid.known_now
    assert section.apart.panel.know.isVisible(), "it can be marked again"


def test_undo_from_another_level_gives_the_word_back_to_its_own(main, section, monkeypatch):
    # Why: ✓ in N5, then N4 opened, then the toast's Undo: N4's bar lost a word it never got, N5 kept one it had not
    toasts = []
    monkeypatch.setattr(main.toasts, "show", lambda message, undo=None, **_k: toasts.append((message, undo)))
    section.toggle_fold()
    was = list(section.levels)
    _press(section, "五日")
    section.apart.panel.know.click()
    assert wait_until(lambda: toasts, 10)
    section.set_level("N4")
    toasts[0][1]()
    assert wait_until(lambda: section.levels == was, 10)


def test_a_read_begun_before_the_check_does_not_take_it_back(main, section, monkeypatch):
    # Why: a slow read lands between the press and its write: it doesn't hold the ✓, and the word stood unknown again
    section.toggle_fold()
    cell = _press(section, "五日")
    real, stale = grammar_marks.apply, section.detail

    def apply(*args):
        got = real(*args)
        section.grid.known_now.clear()                      # (what `_landed` of the older read did)
        return got
    monkeypatch.setattr(grammar_marks, "apply", apply)
    section.apart.panel.know.click()
    assert wait_until(lambda: section.detail is not stale and cell.word not in
                      [c.word for c in section.apart.grid.cells], 10)


def test_a_failed_write_says_not_known(main, section, monkeypatch):
    section.toggle_fold()
    monkeypatch.setattr(grammar_marks, "_write", lambda _l, _d, result, _k: setattr(result, "error", "full") or False)
    _press(section, "もう一度")
    was = _level(section)
    section.apart.panel.know.click()
    assert wait_until(lambda: not section.apart.panel.known, 10) and _level(section) == was


def test_the_open_fold_follows_the_level_and_shuts_with_grammar(section):
    section.toggle_fold()
    section.set_level("N4")
    want = [w.word for w in jlpt.words() if w.level == "N4" and w.key is None]
    assert [c.word for c in section.apart.grid.cells] == want
    section.set_view("grammar")
    assert not section.opened and section.fold.isHidden()
