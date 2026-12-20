"""STATS-BUILD: Sonic's STATS-R2 picks (2026-12-19) on the JLPT section — Coming up when it opens, the panel beside the
grid (1B) filled on a rest with the journey's meaning and the learner's own lines, the grid filled in as it scrolls
(3A) with Coming up's first two shows named (3B), the bars' three tones (4A) and the grammar card's six kept lines (2A).

What a wrong answer would cost a learner: a panel naming another word's meaning, a word marked in the wrong place of
their line, words that never arrive at the grid's end, a group that loses or repeats a word, a bar whose share is not
its figure.
"""
from collections import namedtuple

import pytest

pytest.importorskip("PyQt6")

from app import jlpt
from app.qt import stats_board
from app.qt.stats_jlpt import SHOWN, WordGrid, word_heads
from app.services import jlpt_words
from tests.qt.conftest import wait_until
from tests.qt.test_stats_page import main  # noqa: F401  (the main window fixture)
from tests.qt.test_yardstick_loanwords import library  # noqa: F401  (a real episode in a real token store)

Cell = namedtuple("Cell", "word reading key state uses first")


def _cells(n, state="waiting"):
    words = [w for w in jlpt.words() if w.key is not None][:n]          # real OpenJLPT words, never "test1"
    return [Cell(w.word, w.reading, w.key, state, 3, i) for i, w in enumerate(words)]


@pytest.mark.parametrize("line,lemma,spelling,marked", [
    ("週末にアルバイトのお金で買ったんだ。", "買う", "買う", "買っ"),      # a godan verb said in the past: its stem's kana
    ("いいなあ。", "良い", "いい", "いい"),                               # the list's spelling, not the lemma
    ("ねえ、新しいカメラ買ったの？", "カメラ", "カメラ", "カメラ"),
])
def test_the_panels_word_is_marked_on_its_own_letters_in_the_line(line, lemma, spelling, marked):
    span = jlpt_words.word_span(line, lemma, spelling)
    assert span is not None and line[span[0]:span[1]] == marked
    assert jlpt_words.word_span("今日は晴れです。", lemma, spelling) is None, "not in the line: no mark"


def test_coming_ups_first_two_shows_are_named_and_every_word_is_kept_once():
    # Why: 3B — "the first two places … then all the rest"; a word dropped or shown twice is a lie about the level
    cells = _cells(9)
    shows = {0: "夜市の味", 1: "夜市の味", 2: "こたつ日和", 3: "夜市の味", 4: "雨音のカフェ", 5: "こたつ日和"}
    groups = jlpt_words.groups(cells, shows)
    assert [g[0] for g in groups] == ["夜市の味", "こたつ日和", None]
    assert [c.first for c in groups[0][1]] == [0, 1, 3] and [c.first for c in groups[1][1]] == [2, 5]
    flat = [c for _s, members in groups for c in members]
    assert sorted(c.first for c in flat) == list(range(9)), "each word exactly once"
    ordered, heads = word_heads(cells, shows)
    assert list(heads) == [0, 3, 5] and heads[0].startswith("First in 夜市の味") and "3" in heads[0]
    assert word_heads(cells, {}) == (cells, {}), "no shows known: no heads"
    assert jlpt_words.groups([], shows) == []


def test_a_rows_show_is_read_from_its_file_and_its_folder():
    assert jlpt_words.show_of("HighPriority/Yoichi/Yoichi no Aji S01E03.ja.srt") == "Yoichi no Aji"
    assert jlpt_words.show_of("HighPriority/夜市の味/03.srt") == "夜市の味"


def test_the_grid_places_a_batch_and_fills_in_as_the_scroll_nears_its_end(qapp):
    # Why: 3A — no *more* to press: the next words are placed before the learner reaches the end, never all at once
    grid = WordGrid()
    grid.resize(600, 10)
    grid.set_cells(_cells(SHOWN * 2 + 7))
    assert grid.placed == SHOWN and grid.more_left()
    first_h = grid.height()
    assert grid.ensure(first_h + 10) and grid.placed == SHOWN * 2 and grid.height() > first_h
    grid.ensure(10 ** 6)
    assert grid.placed == SHOWN * 2 + 7 and not grid.more_left()
    rect, index, _h = grid.items[5]
    assert grid.cell_at(rect.center()) is grid.cells[index], "the hit test finds the cell under the pointer"
    assert grid.cell_at(type(rect.topLeft())(-5, -5)) is None, "off every cell: none"
    grid.set_cells([])
    assert grid.height() == 0 and grid.items == []


def test_a_bars_known_share_is_the_figure_at_its_end(qapp):
    # Why: 4A — *83 % · 506 of 611*: the share over the words Surasura can count, as the headline's
    level = ("N4", 650, 448, 150, 2, 31, 19)
    share, known, of = stats_board.LevelBars.figures(level)
    assert (known, of) == (448, 631) and int(share * 100) == 70
    assert int(stats_board.jlpt_headline([level])[1] * 100) == int(share * 100)


def test_the_section_opens_on_coming_up_and_a_rest_fills_the_panel(main, library):
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    if any(c.state == "waiting" for c in section.grid.cells):
        assert section.filter == "waiting" and all(c.state == "waiting" for c in section.grid.cells)
    cell = section.grid.cells[0]
    section.grid.rested.emit(cell)
    assert section.panel.cell is cell, "the word and its reading at once"
    assert wait_until(lambda: section.panel.look is not None, 10)
    look = section.panel.look
    assert isinstance(look.meaning, str) and look.meaning, "the journey's meaning of a JLPT word"
    assert all(line.text and (line.span is None or line.text[line.span[0]:line.span[1]]) for line in look.lines)
    assert section.looks[cell.key] is look, "kept: the next rest on it reads nothing"
    assert section.panel.know.isVisibleTo(section.panel) == (cell.state != "known")
