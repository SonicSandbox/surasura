"""YARDSTICK: the JLPT tile and its section on the Stats board (SPEC § 2.1–2.2, look.html § A–C; the lead's rulings
2026-12-18: the original bars tile, KnownGrammar.json, JLPT first in the row) — walked as a learner walks it: the Stats
tab → the JLPT tile → N3 → 〜 Grammar → ✓ I know this → Undo, on a real token store.

What a wrong answer would cost a learner: a headline that names a level they already know (or one they don't), a
Chinese learner shown a JLPT tile, a ✓ that writes nothing or can't be taken back, grammar they know still ranked as
waiting, a mark under the wrong words of their own line.
"""
import json
import os

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from app import jlpt, path_utils
from app.qt import stats_board, stats_page
from app.qt.stats_jlpt import grammar_groups, mark_span
from app.services import grammar_marks
from tests.qt.conftest import wait_until
from tests.qt.test_stats_page import main  # noqa: F401  (the main window fixture)
from tests.qt.test_yardstick_loanwords import library  # noqa: F401  (a real episode in a real token store)

# name, total, known, waiting, aside, absent, apart — N5 at 95 %, N4 at 71 % of the words Surasura can count
LEVELS = [["N5", 700, 617, 20, 0, 10, 53], ["N4", 650, 448, 150, 2, 31, 19], ["N3", 1700, 600, 300, 0, 743, 57],
          ["N2", 1800, 200, 100, 0, 1447, 53], ["N1", 3000, 50, 40, 0, 2738, 172]]


def _point(pid):
    return next(p for p in jlpt.points() if p.id == pid)


def test_the_jlpt_tile_is_first_in_the_row_and_the_order_lives_in_one_place(qapp):
    # Why: Sonic's row is JLPT · Titles · Words & cards · Hours · Piyo; TITLES-COVERS finishes it in ROW alone
    assert stats_board.ROW[0] == "jlpt"
    assert stats_page.SECTIONS[2:] == stats_board.ROW, "the rail and the sections follow the board's row"
    board = stats_board.Board()
    board.resize(1400, 900)
    board._lay(1400)
    assert board.small.getItemPosition(board.small.indexOf(board.tiles["jlpt"]))[:2] == (0, 0)


def test_a_chinese_board_has_no_jlpt_tile_nor_rail_entry(qapp):
    # Why: OpenJLPT is Japanese; HSK is a later card — a zh learner must never see the tile or reach the section
    page = stats_page.StatsPage(None, "zh")
    assert "jlpt" not in page.board.row() and page.board.tiles["jlpt"].isHidden()
    assert page.rail.entries["jlpt"].isHidden()
    page.open_section("jlpt")
    assert page.open_key is None
    page.set_language("ja")
    assert page.board.row()[0] == "jlpt" and not page.rail.entries["jlpt"].isHidden()


def test_the_headline_is_the_lowest_level_known_under_ninety_percent(qapp):
    # Why: call 2 — N5 known at 95 % is done; N4 at 70 % (a hair under 71: a share shows rounded down, as every
    # figure) is the level the learner is on. Words Surasura can't count
    # (apart) never pull a share down
    level, share = stats_board.jlpt_headline(LEVELS)
    assert level[0] == "N4" and int(share * 100) == 70
    board = stats_board.Board()
    board._tile_jlpt({"jlpt": LEVELS})
    fig, bars, state = board.small_parts["jlpt"]
    assert fig.text() == "N4" and board.small_units["jlpt"].text() == "70 % you know"
    assert "150 N4 words coming up" in state.text() and "■" in state.text() and bars.lit == "N4"
    done = [[name, 100, 100, 0, 0, 0, 3] for name in jlpt.LEVELS]
    assert stats_board.jlpt_headline(done)[0][0] == "N1", "every level known: the last one, never none"
    assert stats_board.jlpt_headline([]) is None
    board._tile_jlpt({})
    assert fig.text() == "–" and state.text() == ""


def test_waiting_grammar_ranks_by_the_lines_it_unlocks_and_known_points_fold_into_met():
    # Why: i+1 for grammar — the point that clears the most of your lines first; a point you marked or met in
    # finished content is never ranked again; a basic (on > 5 % of lines) is folded, not ranked
    ids = [p.id for p in jlpt.points() if p.found][:6]
    table = {"points": [
        {"id": ids[0], "lines": 40, "clear": 3, "files": 2, "first": 5, "basic": False},
        {"id": ids[1], "lines": 90, "clear": 12, "files": 4, "first": 9, "basic": False},
        {"id": ids[2], "lines": 50, "clear": 12, "files": 3, "first": 1, "basic": False},
        {"id": ids[3], "lines": 9000, "clear": 400, "files": 9, "first": 0, "basic": True},
        {"id": ids[4], "lines": 10, "clear": 9, "files": 1, "first": 2, "basic": False}],
        "met": [ids[5]]}
    waiting, met, basics, absent = grammar_groups(table, {ids[4]})
    assert [p.id for p, _r in waiting] == [ids[2], ids[1], ids[0]], "clear lines, then the sooner met"
    assert {p.id for p in met} == {ids[4], ids[5]} and [p.id for p, _r in basics] == [ids[3]]
    assert absent == sum(1 for p in jlpt.points() if p.found) - 6
    assert grammar_groups({}, set())[0] == []


@pytest.mark.parametrize("line,pid,marked", [
    ("明日から毎朝走ることにした。", "koto-ni-suru", "ことにし"),   # conjugated: the longest leading part found
    ("だから誰も来なかったわけだ。", None, "わけだ"),
])
def test_the_grammar_mark_sits_on_its_own_words_in_the_line(line, pid, marked):
    # Why: the table keeps the line, not its token places — the mark is found at render; it must land on the grammar
    pattern = _point(pid).pattern if pid else "〜わけだ"
    start, end = mark_span(line, pattern)
    assert line[start:end] == marked
    assert mark_span("今日は晴れです。", pattern) is None, "not in the line: no mark, never a wrong one"


def _grammar_table(example):
    """The grammar table a Generate writes (`GrammarTally.table`'s shape), at the test root's results/."""
    results = path_utils.get_user_file("results")
    os.makedirs(results, exist_ok=True)
    table = {"version": jlpt.GRAMMAR_VERSION, "openjlpt": "0.3.0", "lines": 400, "files": 1, "unread": 0,
             "points": [{"id": "koto-ni-suru", "level": "N4", "lines": 4, "clear": 3, "files": 1, "first": 0,
                         "basic": False, "example": example}], "met": []}
    with open(os.path.join(results, jlpt.GRAMMAR_FILE), "w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False)


def test_a_learner_opens_jlpt_picks_n3_reads_grammar_and_takes_a_known_mark_back(main, library, monkeypatch):
    _grammar_table(["HighPriority/episode.srt", 3, "明日から毎朝走ることにした。"])
    toasts = []
    monkeypatch.setattr(main.toasts, "show", lambda message, undo=None, **k: toasts.append((message, undo)))
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and (page.figures.get("jlpt") or None) is not None, 15)
    tile = page.board.tiles["jlpt"]
    assert tile.isVisible() and page.board.row()[0] == "jlpt"
    assert len(page.figures["jlpt"]) == 5 and page.board.small_parts["jlpt"][0].text() in jlpt.LEVELS
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton)
    section = page.sections["jlpt"]
    assert page.open_key == "jlpt" and section.isVisible() and page.rail.entries["jlpt"].isChecked()
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    bars = section.bars
    n3 = next(row for level, _bar, row in bars._rows() if level[0] == "N3")
    QTest.mouseClick(bars, Qt.MouseButton.LeftButton, pos=QPoint(int(n3.center().x()), int(n3.center().y())))
    assert section.level == "N3" and "N3" in section.question.text()
    n3_words = {w.word for w in jlpt.words() if w.level == "N3"}
    assert section.grid.cells and all(c.word in n3_words for c in section.grid.cells)
    QTest.mouseClick(section.view_buttons["grammar"], Qt.MouseButton.LeftButton)
    assert section.grammar.isVisible() and not section.words.isVisible()
    lst = section.g_list
    assert wait_until(lambda: lst.rows_model.items, 5)
    point, row = lst.item(0)
    span = mark_span(row["example"][2], point.pattern)
    assert point.id == "koto-ni-suru" and row["example"][2][span[0]:span[1]].endswith("ことにし")
    lst.grab()                                                   # painted: its ✓'s place kept
    know = next(rect for rect, kind, _w in lst.delegate.hits[0] if kind == "know")
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=know.center().toPoint())
    assert wait_until(lambda: toasts, 5)
    assert grammar_marks.known("ja") == {"koto-ni-suru"}
    assert wait_until(lambda: not lst.rows_model.items)         # moved to Met: never ranked as waiting again
    assert section.g_folds["met"][1].text().startswith("✓ Met  1")
    toasts[-1][1]()                                              # the toast's Undo
    assert wait_until(lambda: "koto-ni-suru" not in grammar_marks.known("ja"), 5)
    assert wait_until(lambda: lst.rows_model.items and lst.item(0)[0].id == "koto-ni-suru", 5)
    page.close_section()
    assert page.open_key is None and tile.isVisible()
