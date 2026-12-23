"""STATS-SMALL (2026-12-22, from a tester's pictures): a level pressed on the JLPT tile opens that level, the words you
needed most are words (no grammar, none dated only by the first Anki sync), and no words on the Stats page are cut
through a letter: the rail's entries, the five words' captions, a month that did many things.

What a wrong answer would cost a learner: a press that does nothing, た and ば offered as the words they needed most,
half a milestone's name. (Offscreen has no real fonts: these ask who fits whom by the widgets' own measures.)
"""
from datetime import date

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QWidget

from app.qt import settings_frame, stats_board, strings
from app.qt.stats_ach import Record
from app.qt.stats_parts import px
from app.services import stats
from tests.qt import work_counts
from tests.qt.test_stats_page import FIGURES, _answer, _settle, _show, main  # noqa: F401  (the main window fixture)

LEVELS = [["N5", 674, 610, 9, 2, 31, 19], ["N4", 630, 560, 30, 2, 31, 19], ["N3", 1659, 1500, 100, 2, 31, 19],
          ["N2", 1778, 1100, 543, 2, 90, 53], ["N1", 3070, 1500, 1200, 5, 300, 172]]


@pytest.fixture
def page(main, monkeypatch):  # noqa: F811
    _answer(monkeypatch)
    monkeypatch.setattr(stats, "jlpt_levels", lambda *a, **k: LEVELS)
    got = _show(main)
    assert got.board.c_levels.levels, "the tile has its five bars"
    return got


def _middle(bars, name):
    return next(row.center().toPoint() for level, _bar, row in bars._rows() if level[0] == name)


# --- 1: the tile's levels ---------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", ["N5", "N1"])
def test_a_level_pressed_on_the_tile_opens_the_section_at_it_and_the_tile_keeps_its_own(page, name):
    bars, section = page.board.c_levels, page.sections["jlpt"]
    lit = bars.lit
    QTest.mouseClick(bars, Qt.MouseButton.LeftButton, pos=_middle(bars, name))
    assert page.open_key == "jlpt" and section.isVisible()
    assert section.level == section.bars.lit == name and name in section.question.text()
    page.close_section()
    assert lit == "N2" == page.board.c_levels.lit, "the tile stays on the lowest level under the bar"


def test_a_level_pressed_after_grammar_was_open_shows_that_levels_words(page):
    # Why: the section keeps its last view, and Grammar shows no level: the press would open something else
    section = page.sections["jlpt"]
    page.open_section("jlpt")
    section.set_view("grammar")
    page.close_section()
    bars = page.board.c_levels
    QTest.mouseClick(bars, Qt.MouseButton.LeftButton, pos=_middle(bars, "N4"))
    assert section.view == "words" and section.words.isVisible() and section.level == "N4"
    assert section.view_buttons["words"].isChecked() and "N4" in section.question.text()


def test_a_press_beside_the_bars_or_let_go_on_another_level_opens_no_level(page):
    tile, bars = page.board.tiles["jlpt"], page.board.c_levels
    got = []
    bars.picked.connect(got.append)
    QTest.mousePress(bars, Qt.MouseButton.LeftButton, pos=_middle(bars, "N5"))
    QTest.mouseRelease(bars, Qt.MouseButton.LeftButton, pos=_middle(bars, "N1"))
    assert got == [] and page.open_key is None, "dragged off it: changed their mind"
    QTest.mouseClick(bars, Qt.MouseButton.RightButton, pos=_middle(bars, "N5"))
    assert got == [] and page.open_key is None
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(12, 8))
    assert got == [] and page.open_key == "jlpt", "the tile's own press still opens it"


def test_the_pointer_lights_one_levels_name_and_paints_only_the_rows_it_changed(page):
    # Why: R0 / R4: a move inside one row paints nothing; to the next row, those two rows and nothing else
    bars = page.board.c_levels

    def move(at):
        QMouse = QMouseEvent(QEvent.Type.MouseMove, QPointF(at), QPointF(bars.mapToGlobal(at)), Qt.MouseButton.NoButton,
                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        bars.mouseMoveEvent(QMouse)
    move(_middle(bars, "N5"))
    assert bars.hover == "N5"
    work_counts.settle()
    with work_counts.measure(page.window()) as w:
        move(_middle(bars, "N5") + QPoint(3, 0))
    assert not [p for p in w.paints if p.widget is bars], w.report()
    with work_counts.measure(page.window()) as w:
        move(_middle(bars, "N4"))
    painted = [p for p in w.paints if p.widget is bars]
    assert painted and sum(p.area for p in painted) <= bars.width() * (bars.height() * 2 / 5 + 4), w.report()


# --- 2: the words you needed ------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language,grammar,word", [
    ("ja", [("た", "タ"), ("れる", "レル"), ("ば", "バ"), ("達", "タチ")], ("気持ち", "キモチ")),
    ("zh", [("了", "le5"), ("的", "de5"), ("因为", "yin1wei4")], ("觉得", "jue2de5")),
])
def test_grammar_is_never_a_word_you_needed(language, grammar, word):
    entries = [{"dictForm": w, "knownStatus": "KNOWN", "created": "2026-12-02T10:00:00"} for w, _r in grammar + [word]]
    counts = {key: 309087 - i for i, key in enumerate(grammar)}
    counts[word] = 42
    got = stats.needed(entries, counts, date(2026, 12, 22), language=language)
    assert got == [[word[0], 42, "2026-12"]]


def test_a_word_only_the_first_sync_dates_is_left_out_and_every_later_one_kept():
    # Why: the first sync stamps every word already known with the moment it ran: "known since Dec" is not when
    first, later = "2026-11-03T21:14:05", "2026-11-03T22:00:00"
    row = {"knownStatus": "KNOWN", "source": "AnkiConnect"}
    entries = [dict(row, dictForm="来る", created=first), dict(row, dictForm="食べる", created=first),
               dict(row, dictForm="気持ち", created=later),
               dict(row, dictForm="大丈夫", created=first),                       # its own earlier date, from an import
               {"dictForm": "大丈夫", "knownStatus": "KNOWN", "created": "2026-05-02T08:00:00"},
               dict(row, dictForm="相変わらず", created=first), dict(row, dictForm="相変わらず", created="2026-12-01T08:00:00")]
    counts = {(e["dictForm"], "x"): 100 + i for i, e in enumerate(entries)}
    got = {w: month for w, _uses, month in stats.needed(entries, counts, date(2026, 12, 22))}
    assert got == {"気持ち": "2026-11", "大丈夫": "2026-05"}, "known by the first sync: a later card is no later date"
    assert stats.needed(entries[:2], counts, date(2026, 12, 22)) == [], "one sync so far: nothing to say yet"


# --- 3: no words cut through a letter ---------------------------------------------------------------------------- #
def _texts(rail):
    return {k: b.text().replace("&&", "&").strip() for k, b in rail.entries.items()}


def test_the_rail_says_names_and_figures_while_they_fit_then_names_then_names_with_an_ellipsis(qapp):
    figures = {k: "15,003 known" for k in stats_board.ROW + ("overview", "achievements")}
    rail = stats_board.Rail(list(figures))
    rail.set_figures(figures.get)
    rail.show()
    qapp.processEvents()
    fm = rail.back.fontMetrics()
    names = sum(fm.horizontalAdvance(strings.STATS_TILES[k]) for k in figures)
    pads = rail.back.sizeHint().width() * 2 + len(figures) * 2 * (px(rail.PAD) + 1) + px(40)
    for width, wanted in ((2400, "all"), (names + pads + 60, "names"), (round(names * 0.7) + pads, "cut")):
        rail.resize(width, rail.height())
        rail.show()
        qapp.processEvents()
        texts = _texts(rail)
        for key, b in rail.entries.items():
            assert b.fontMetrics().horizontalAdvance(b.text().replace("&&", "&")) <= b.width() - 2 * px(rail.PAD), (width, key)
            assert figures[key] in b.toolTip() and strings.STATS_TILES[key] in b.toolTip(), "whole in the hover"
        if wanted == "all":
            assert all(texts[k] == f"{strings.STATS_TILES[k]}  {figures[k]}" for k in texts)
        elif wanted == "names":
            assert all(texts[k] == strings.STATS_TILES[k] for k in texts)
        else:
            assert any(t.endswith("…") for t in texts.values())
    rail.resize(2400, rail.height())
    qapp.processEvents()
    assert "15,003" in _texts(rail)["overview"], "wide again: the figures are back"
    rail.close()


def _ach(kind, need, what=None, group="known"):
    return {"key": f"{kind}-{need}", "group": group, "kind": kind, "need": need, "have": need, "earned": True,
            "month": "2026-12", "rare": False, "what": what}


LONG = "【小説2巻】夜市の味～路地裏の屋台と消えたレシピ帳をめぐる長い長い一夜の物語～"


@pytest.mark.parametrize("width", [1100, 760, 520, 320])
def test_a_month_that_did_many_things_goes_on_under_itself_with_every_entry_whole(qapp, width):
    ones = [_ach("words", 15000), _ach("hours", 50), _ach("finished-hours", 50), _ach("finished", 5, LONG),
            _ach("cards", 500), _ach("piyo-answers", 50, group="piyo"), _ach("piyo-week", 7, group="piyo")]
    record = Record()
    record.show_record({"months": [["2026-12", ones], ["2026-08", [_ach("words", 10000)]]], "earlier": [], "count": 8},
                       "words-15000")
    record.resize(width, record.heightForWidth(width))
    record.show()
    qapp.processEvents()
    line, after = record.lines
    boxes = []
    for join, name, what, did in line.entries:
        assert name.width() >= name.sizeHint().width(), f"{name.text()} is cut at {width}"
        assert did is None or did.width() >= did.sizeHint().width() or width < 400
        if what is not None and what.width() < what.sizeHint().width():
            assert isinstance(what, settings_frame.Elided) and what.toolTip() == LONG, "a cut title is whole in its hover"
        boxes += [w.geometry() for w in (join, name, what, did) if w is not None and not w.isHidden()]
    assert not [1 for i, a in enumerate(boxes) for b in boxes[i + 1:] if a.intersects(b)], "nothing over anything"
    assert max(b.bottom() for b in boxes) < line.height() <= after.y() + 1, "the next month stands under all of it"
    assert (line.height() > after.height()) == (max(b.top() for b in boxes) > boxes[0].top() + px(13))
    record.close()


def test_the_milestone_page_ends_where_its_record_ends(page):
    # Why: a line that guessed its height at a width it never had left half a screen of nothing under the record
    page.open_section("achievements")
    section = page.sections["achievements"]
    section.record.show_record({"months": [["2026-12", [_ach("finished", k, LONG) for k in range(2, 9)]]], "earlier": [],
                                "count": 7}, None)
    work_counts.settle()
    line = section.record.lines[0]
    assert line.height() == line.heightForWidth(line.width()) and section.record.height() == line.height()
    assert page.column.height() - section.geometry().bottom() <= px(20) or \
        page.scroll.verticalScrollBar().maximum() == 0


def test_the_five_words_captions_are_never_cut(page):
    page.open_section("words")
    words = page.sections["words"]
    figures = dict(FIGURES, needed=[["来る", 309087, "2026-12"], ["あっという間", 56083, "2026-11"]] * 2 +
                   [["相変わらず", 23787, "2026-10"]])
    words.show_figures(figures)
    work_counts.settle()
    lefts = [cell.x() for cell, _w, _u in words.needed_cells]
    for _cell, word, uses in words.needed_cells:
        assert uses.wordWrap() and uses.height() >= uses.heightForWidth(uses.width()), "whole, on two lines if need be"
        assert isinstance(word, settings_frame.Elided)
    words.show_figures(dict(FIGURES))                       # two words: each where the first two of five stood
    work_counts.settle()
    assert [abs(cell.x() - x) <= px(28) for (cell, _w, _u), x in zip(words.needed_cells[:2], lefts)] == [True, True]


def test_the_record_drawn_again_with_nothing_new_makes_nothing(qapp):
    record = Record()
    rec = {"months": [["2026-12", [_ach("words", 15000)]]], "earlier": [], "count": 1}
    record.show_record(rec, None)
    before = record.findChildren(QWidget)
    record.show_record(rec, None)
    assert record.findChildren(QWidget) == before
