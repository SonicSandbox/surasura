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
from app.qt import stats_board, strings
from app.qt.stats_jlpt import SHOWN, WordGrid, word_heads
from app.services import jlpt_words, stats
from tests.qt.conftest import wait_until
from tests.qt.test_stats_page import _settle, main  # noqa: F401  (the main window fixture)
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
    painted = []
    grid.update = lambda *a: painted.append(a)                     # the fill repaints only what it added
    assert grid.ensure(first_h + 10) and grid.placed == SHOWN * 2 and grid.height() > first_h
    added = [r for r, i, _h in grid.items if i is not None and i >= SHOWN]
    (x, y, w, h), = painted
    assert y <= min(r.top() for r in added) and y + h >= max(r.bottom() for r in added) and w == grid.width()
    assert y > 0, "never the whole grid again"
    del grid.update
    grid.ensure(10 ** 6)
    assert grid.placed == SHOWN * 2 + 7 and not grid.more_left()
    rect, index, _h = grid.items[5]
    assert grid.cell_at(rect.center()) is grid.cells[index], "the hit test finds the cell under the pointer"
    assert grid.cell_at(type(rect.topLeft())(-5, -5)) is None, "off every cell: none"
    rect, index, _h = grid.items[-1]
    assert grid.cell_at(rect.center()) is grid.cells[index], "the last cell placed is found too (the bisect's end)"
    grid.set_cells(_cells(SHOWN * 2 + 7)[SHOWN:])                   # another level's words: a cell repainted alone
    keys = {grid.cells[i].key for _r, i, _h in grid.items if i is not None}   # is found by its key among these only
    assert set(grid._at) == keys and all(grid.cells[grid.items[k][1]].key == key for key, k in grid._at.items())
    grid.set_cells([])
    assert grid.height() == 0 and grid.items == [] and grid._at == {}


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


def test_a_level_switch_reads_each_level_once_a_read_and_keeps_its_chips(main, library, monkeypatch):
    # Why: the level switch went from 18 ms to 264 ms (STATS-BUILD s2's timing): every switch read the level's every
    # word again (`jlpt.cells`) on the window's thread and made the chips again. Now the read's worker makes every
    # level's cells (`_detail`), a switch makes none; a read without them makes each level once; the chips stay.
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    _settle(page)                                         # the page's reads landed: no later read replaces it
    monkeypatch.setattr(section, "load", lambda: None)
    assert set(section.detail["cells"]) == set(jlpt.LEVELS), "the worker made every level's cells"
    calls, real = [], jlpt.cells
    monkeypatch.setattr(jlpt, "cells", lambda level, *a, **k: calls.append(level) or real(level, *a, **k))
    first, chips = section.level, dict(section.chips.buttons)
    other = next(lv[0] for lv in section.levels if lv[0] != first)
    section.set_level(other)
    words = {k: b.text() for k, b in section.chips.buttons.items()}
    section.set_level(first)
    section.set_level(other)
    assert calls == [], "a switch makes no cells on the window's thread"
    assert section.chips.buttons == chips, "the same chips, their figures in place"
    assert {k: b.text() for k, b in section.chips.buttons.items()} == words
    read = section.detail["read"]
    want = real(other, read.counts, read.known, read.aside, section.detail.get("first"))[0]
    assert {c.key for c in section.grid.cells} == {c.key for c in want if section.filter is None
                                                   or c.state == section.filter}, "the level's own words"
    section.detail = {k: v for k, v in section.detail.items() if k != "cells"}    # a read without them
    section.set_level(first)
    section.set_level(other)
    section.set_level(first)
    assert calls == [first, other], "each level made once a read; a switch back makes none"


def _grammar_table(n):
    """A Generate's grammar table of `n` real waiting points (N4 / N3), each with one of a learner's lines."""
    import json
    import os
    from app import path_utils
    results = path_utils.get_user_file("results")
    os.makedirs(results, exist_ok=True)
    line = ["HighPriority/episode.srt", 3, "明日から毎朝走ることにした。"]
    points = [p for p in jlpt.points() if p.level in ("N4", "N3")][:n]
    table = {"version": jlpt.GRAMMAR_VERSION, "openjlpt": "0.3.0", "lines": 4000, "files": 9, "unread": 0,
             "points": [{"id": p.id, "level": p.level, "lines": 4, "clear": n - i, "files": 1, "first": 0,
                         "basic": False, "example": line, "examples": [line]} for i, p in enumerate(points)],
             "met": []}
    with open(os.path.join(results, jlpt.GRAMMAR_FILE), "w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False)
    return points


def test_the_grammar_list_is_one_view_of_painted_rows_each_one_height(main, library):
    # Why: each grammar row was a widget of six, and a batch made near the list's end re-measured every row made
    # before it (scrolling to the end: 158 ms, 14 dropped frames on two cores, STATS-BUILD s3's timing). Now every
    # waiting point is a painted row of one height in one view as tall as its rows: no widget a row, none measured
    # again; ✓ is a click on the row's chip or Space on the current row (the keyboard: one Tab stop, arrows within).
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QWidget
    points = _grammar_table(90)
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    section.set_view("grammar")
    lst = section.g_list
    assert wait_until(lambda: len(lst.rows_model.items) == len(points), 5), "every waiting point a row at once"
    high = lst.delegate.row_height()
    assert lst.height() == len(points) * high, "as tall as its rows: the page scrolls, never the list"
    assert lst.row_rect(0).height() == lst.row_rect(89).height() == high and lst.row_rect(89).top() == 89 * high
    assert len(lst.findChildren(QWidget)) < 8, "no widget a row"
    assert [p.id for p, _r in lst.rows_model.items[:3]] == [p.id for p in points[:3]], "ranked by the lines unlocked"
    lst.grab()                                                       # painted: the ✓ chips' places kept
    know = next(rect for rect, kind, _w in lst.delegate.hits[1] if kind == "know")
    got = []
    lst.known.disconnect()
    lst.known.connect(got.append)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=know.center().toPoint())
    assert got == [points[1].id], "a click on a row's ✓"
    off = lst.row_rect(1)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(off.left() + 4, off.center().y()))
    assert got == [points[1].id], "a click off every ✓ marks nothing"
    unlocks = next(rect for rect, kind, words in lst.delegate.hits[1]
                   if kind == "tip" and words == strings.JLPT_UNLOCKS_TIP)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=unlocks.center().toPoint())
    assert got == [points[1].id], "a click on a part with a hover's words (what it unlocks) marks nothing"
    lst.setCurrentIndex(lst.rows_model.index(2))
    QTest.keyClick(lst, Qt.Key.Key_Space)
    assert got == [points[1].id, points[2].id], "Space on the current row"
    # the card: a rest on a row shows that row's, the pointer onto another row puts it away at once (never the old
    # row's card over the new one), off every row too
    lst.hovered.emit(0)
    section._grammar_rested()
    assert section.g_card.point is lst.item(0)[0]
    lst.hovered.emit(1)
    assert section.g_card.point is None, "a row change puts the card away before the new row's rest"
    section._grammar_rested()
    assert section.g_card.point is lst.item(1)[0]
    lst.hovered.emit(-1)
    assert section.g_card.point is None and not section.g_rest.isActive()


def test_after_a_check_the_keyboard_stays_on_its_row_and_a_reset_or_hidden_list_forgets_its_pointer(qapp):
    # Why: ✓ moves its point to Met, so the list is set again — and a model's reset drops the current row: Space on
    # the fourth row left the ring gone and the next arrow at the top. The row the pointer was on is gone too: a card
    # resting there stayed up (a text-size change) or never came back on the same row (Grammar → Words → Grammar).
    from app.qt.stats_jlpt import GrammarList
    line = ["HighPriority/夜市の味/01.srt", 3, "明日から毎朝走ることにした。"]
    points = [p for p in jlpt.points() if p.level == "N4"][:5]
    items = [(p, {"id": p.id, "clear": 5 - i, "files": 1, "example": line, "examples": [line]})
             for i, p in enumerate(points)]
    lst = GrammarList()
    lst.resize(640, 10)
    lst.set_items(items)
    lst.setCurrentIndex(lst.rows_model.index(3))
    lst.set_items(items[:3] + items[4:])                             # the fourth point known: the list set again
    assert lst.currentIndex().row() == 3 and lst.item(3)[0].id == points[4].id, "the keyboard on the next point"
    lst.set_items(items[:2])
    assert lst.currentIndex().row() == 1, "the last row when the list got shorter"
    lst.set_items([])
    assert not lst.currentIndex().isValid()
    lst.set_items(items)
    assert not lst.currentIndex().isValid(), "no current row is made up"
    left = []
    lst.hovered.connect(left.append)
    lst.hover_row = 2                                                # the pointer on the third row
    lst.set_items(items)
    assert left == [-1] and lst.hover_row == -1, "a reset is the pointer off every row: its card put away"
    lst.show()
    lst.hover_row = 1
    lst.hide()
    assert lst.hover_row == -1, "a hidden list's row is forgotten: the same row rests again on return"
    assert "Space" in lst.accessibleDescription(), "the row's ✓ has a name: its key"


def test_a_redraw_paints_the_grid_once_never_between_two_layout_passes(main, library, monkeypatch):
    # Why: a level switch painted the section three times (61 ms on two cores against the base's 12): the layouts
    # climbed one level a turn (the grid, the Words view, the section, the page's body) and a paint came between
    # two of them. Now a redraw settles its layouts in its own turn (`settle`), so the grid paints once.
    from PyQt6.QtCore import QEvent, QObject
    from PyQt6.QtWidgets import QApplication
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    _settle(page)
    monkeypatch.setattr(section, "load", lambda: None)

    def drain(turns=10):                                    # the window's turns run out: a paint a turn later counts
        for _ in range(turns):
            QApplication.processEvents()
    drain()

    class Paints(QObject):
        n = 0

        def eventFilter(self, obj, event):
            if event.type() == QEvent.Type.Paint:
                Paints.n += 1
            return False
    paints = Paints()
    section.grid.installEventFilter(paints)
    seen = []
    for key in ("known", None, "absent", None):              # few cells, then every cell: the grid's height moves
        Paints.n = 0
        section._filtered(key)
        assert wait_until(lambda: Paints.n >= 1, 5), "the redraw painted"
        drain()
        seen.append(Paints.n)
    section.grid.removeEventFilter(paints)
    assert max(seen) == 1, f"one paint a redraw (paints: {seen})"


def test_a_rest_repaints_only_the_cells_it_lights(main, library, monkeypatch):
    # Why: a rest lit its cell by repainting the whole grid (5–10 ms a rest); a ✓ did too. Now the cell the panel
    # leaves and the one it shows are repainted, and a ✓ repaints its own cell.
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    assert wait_until(lambda: section.detail is not None and len(section.grid.items) > 3, 10)
    grid = section.grid
    asked, real = [], grid.update
    monkeypatch.setattr(grid, "update", lambda *a: asked.append(a) or real(*a))
    first, second = (grid.cells[grid.items[k][1]] for k in (1, 3))
    section._peek(first)
    section._peek(second)
    section._peek(second)                                    # the same word again: nothing to repaint
    assert asked and all(a for a in asked), "never the whole grid"
    assert [a[0] for a in asked] == [grid.items[k][0].adjusted(-1, -1, 1, 1).toAlignedRect() for k in (1, 1, 3)]
    assert grid.peeked == second.key


# --- the meaning follows the journey's *Meanings* (the lead's ruling, 2026-12-19: one source for a word's meaning) -- #
def _own(monkeypatch, held):
    """The learner's own dictionaries as Anki Miner's chain would answer: `held` {(lemma, reading): (title, text)}."""
    from app import own_dicts
    asked = []
    monkeypatch.setattr(own_dicts, "lookup", lambda words, root=None, memo=None:
                        asked.append((list(words), memo)) or {w: held[w] for w in words if w in held})
    return asked


def test_the_panels_meaning_follows_the_journeys_meanings_setting(monkeypatch):
    # Why: the panel and the journey's Meaning pane must say the same thing for a word — English, Yours then English,
    # or Yours only, as the learner set the journey; a second rule here would show him two meanings for one word
    english = jlpt_words.meaning("食べる", "タベル", "食べる", "ja", {"journey_meanings": "en"})
    assert english and "eat" in english.lower(), "English: the shipped JMdict's first sense"
    asked = _own(monkeypatch, {("食べる", "タベル"): ("大辞林", "たべる【食べる】\n 食物を口に入れ、かんで飲みこむ。")})
    assert jlpt_words.meaning("食べる", "タベル", "食べる", "ja", {"journey_meanings": "en"}) == english
    assert asked == [], "English never opens his dictionaries"
    yours = "たべる【食べる】 · 食物を口に入れ、かんで飲みこむ。"
    assert jlpt_words.meaning("食べる", "タベル", "食べる", "ja", {"journey_meanings": "yours_en"}) == yours
    assert jlpt_words.meaning("食べる", "タベル", "食べる", "ja", {"journey_meanings": "yours"}) == yours
    # a word his dictionaries don't hold: English after Yours; nothing under Yours only (as the page's pane)
    assert jlpt_words.meaning("飲む", "ノム", "飲む", "ja", {"journey_meanings": "yours_en"}) == \
        jlpt_words.meaning("飲む", "ノム", "飲む", "ja", {"journey_meanings": "en"}) != ""
    assert jlpt_words.meaning("飲む", "ノム", "飲む", "ja", {"journey_meanings": "yours"}) == ""
    # never the journey's own memo: its save keeps only the words its caller asked (one word here would drop the rest)
    assert asked and all(memo is None for _words, memo in asked)


def test_an_unchosen_meanings_reads_as_the_journey_does_and_a_broken_dictionary_is_english(monkeypatch):
    from app import own_dicts
    english = jlpt_words.meaning("食べる", "タベル", "食べる", "ja", {"journey_meanings": "en"})
    monkeypatch.setattr(own_dicts, "chain", lambda root=None: [])           # no Anki Miner: English
    _own(monkeypatch, {("食べる", "タベル"): ("大辞林", "たべる")})
    assert jlpt_words.meaning("食べる", "タベル", "食べる", "ja", {}) == english
    monkeypatch.setattr(own_dicts, "chain", lambda root=None: [("d1", "x.db")])     # found: Yours, then English
    assert jlpt_words.meaning("食べる", "タベル", "食べる", "ja", None) == "たべる"

    def broken(words, root=None, memo=None):
        raise ValueError("a private format")
    monkeypatch.setattr(own_dicts, "lookup", broken)
    assert jlpt_words.meaning("食べる", "タベル", "食べる", "ja", {"journey_meanings": "yours_en"}) == english


def test_a_chinese_word_reads_its_cc_cedict_meaning_and_marks_its_line():
    # Why: the service is Qt-free and language-blind (the JLPT section itself is Japanese only: next test)
    got = jlpt_words.meaning("学习", "xué xí", "学习", "zh", {"journey_meanings": "en"})
    assert got and "learn" in got.lower()
    line = "我每天晚上都学习中文。"
    span = jlpt_words.word_span(line, "学习")
    assert line[span[0]:span[1]] == "学习"


def test_a_chinese_library_never_reads_the_jlpt_section(main):
    # Why: JLPT is a Japanese yardstick; a Chinese learner's page has no JLPT tile and its section never reads
    main.show_tab("stats")
    page = main.stats_page
    section = page.sections["jlpt"]
    asked = section.asked
    real = page.language
    try:
        page.language = "zh"
        section.load()
        assert section.asked == asked and section.detail is None
        page.open_section("jlpt")
        assert page.open_key != "jlpt", "no JLPT section to open"
    finally:
        page.language = real


def test_a_meanings_change_drops_the_kept_reads(main, library, monkeypatch):
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    cell = section.grid.cells[0]
    section.grid.rested.emit(cell)
    assert wait_until(lambda: cell.key in section.looks, 10)
    from app.qt import stats_page
    held = dict(stats_page._settings(main))
    held["journey_meanings"] = "yours"
    monkeypatch.setattr(stats_page, "_settings", lambda _shell: held)
    _own(monkeypatch, {tuple(cell.key): ("大辞林", "ひとこと")})
    section.grid.rested.emit(cell)
    assert section.panel.look is None, "read again: the kept meaning was the old setting's"
    assert wait_until(lambda: section.panel.look is not None, 10)
    assert section.panel.look.meaning == "ひとこと"
    # a read asked under the old setting that lands after the change, or a failed read: shown, never kept
    other = next(c for c in section.grid.cells if c.key != cell.key)
    section._looked(other.key, jlpt_words.Look("old", []), False, meanings=None)
    assert other.key not in section.looks, "read under the old Meanings: the next rest reads again"
    section._looked(other.key, jlpt_words.Look("", []), False, meanings="yours", keep=False)
    assert other.key not in section.looks, "a failed read is tried again at the next rest"


# --- ✓ then Undo from the panel, ⛏ only while Connect may make cards ------------------------------------------- #
def _rest_on_a_waiting_word(main):
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    cell = next(c for c in section.grid.cells if c.state != "known" and c.uses > 0)
    section.grid.rested.emit(cell)
    assert wait_until(lambda: section.panel.look is not None, 10)
    return section, cell


def test_the_panels_check_writes_the_word_known_and_the_toasts_undo_takes_it_back(main, library, monkeypatch):
    # Why: ✓ must dim the word at once, write it known on a worker (the shell's mark_words, the one writer), and the
    # toast's Undo must put it back — the word not known in his file and not dimmed on the grid
    from tests.qt.test_yardstick_loanwords import _known
    toasts = []
    monkeypatch.setattr(main.toasts, "show", lambda message, undo=None, **_k: toasts.append((message, undo)))
    section, cell = _rest_on_a_waiting_word(main)
    word = cell.key[0]
    assert section.panel.know.isVisibleTo(section.panel)
    section.panel.know.click()
    assert cell.key in section.grid.known_now and section.panel.known, "dimmed at once, before the write"
    assert not section.panel.know.isVisibleTo(section.panel), "a known word has no buttons"
    assert wait_until(lambda: toasts, 10) and word in toasts[0][0]
    assert wait_until(lambda: word in _known(library), 10), "written known in his file"
    toasts[0][1]()
    assert wait_until(lambda: word not in _known(library), 10), "Undo: not known again"
    assert wait_until(lambda: cell.key not in section.grid.known_now, 10)


def test_the_pick_is_hidden_while_connect_may_not_make_cards_and_shown_when_it_may(main, library, monkeypatch):
    # Why: ⛏ asks Connect for a card; with Connect off it would ask for something that never comes
    from app.qt import stats_page
    held = dict(stats_page._settings(main))
    held.update(connect_enabled=False)
    monkeypatch.setattr(stats_page, "_settings", lambda _shell: held)
    section, cell = _rest_on_a_waiting_word(main)
    assert not section.panel.mine and not section.panel.card.isVisibleTo(section.panel)
    held.update(connect_enabled=True, automation=True)
    section.grid.rested.emit(cell)
    if section.panel.look.lines:                    # (⛏ needs a line of his for the card)
        assert section.panel.mine and section.panel.card.isVisibleTo(section.panel)


# --- 2A: the grammar card's six kept lines ------------------------------------------------------------------------ #
def test_the_grammar_card_paints_the_tables_kept_lines_and_an_old_table_reads_as_none(qapp, tmp_path):
    # Why: 2A — the card shows his lines from the table itself (no read at the hover); a table from before
    # GRAMMAR_VERSION 3 holds one line a point, so it reads as none and is folded again
    import json
    from PyQt6.QtWidgets import QWidget
    from PyQt6.QtCore import QRect
    from app.qt.stats_jlpt import CARD_LINES, GrammarCard, grammar_lines
    point = next(p for p in jlpt.points() if p.pattern.startswith("〜ことにする"))
    lines = [["HighPriority/夜市の味/01.srt", 3, "明日から毎朝走ることにした。"],
             ["HighPriority/夜市の味/02.srt", 9, "もう彼には会わないことにする。"],
             ["HighPriority/こたつ日和/01.srt", 1, "今年は日本へ行くことにしたんだ。"]]
    row = {"id": point.id, "clear": 3, "files": 3, "lines": 3, "first": 1, "example": lines[0], "examples": lines}
    host = QWidget()
    host.resize(800, 600)
    at = QRect(0, 0, 800, 60)                                        # the list row's place
    assert [ex[2] for ex in grammar_lines(row)] == [ex[2] for ex in lines]
    card = GrammarCard(host)
    card.show_for(point, row, at)
    assert card.y() >= at.bottom(), "under its row"
    assert card.isVisibleTo(host) and card.height() > 3 * card.line_h
    card.grab()                                                      # paints without a read
    card.put_away()                                                  # out of sight by its size, never hidden
    assert card.row is None and card.size().isEmpty() and not card.isHidden()
    card.show_for(point, row, QRect(0, 560, 800, 60))               # near the end: above its row
    assert card.row is row and card.height() > 3 * card.line_h and card.y() + card.height() <= 560
    for text in (ex[2] for ex in lines):
        assert jlpt_words.mark_span(text, point.pattern) is not None, "the grammar marked in each line"
    many = dict(row, examples=lines * 3)
    assert len(grammar_lines(many)) == CARD_LINES
    old = {k: v for k, v in row.items() if k != "examples"}
    assert [ex[2] for ex in grammar_lines(old)] == [lines[0][2]], "a row with one example: that one"
    (tmp_path / jlpt.GRAMMAR_FILE).write_text(json.dumps({"version": 2, "points": [row]}), encoding="utf-8")
    assert jlpt.read_grammar(str(tmp_path)) is None
    (tmp_path / jlpt.GRAMMAR_FILE).write_text(json.dumps({"version": jlpt.GRAMMAR_VERSION, "points": [row]}),
                                              encoding="utf-8")
    assert jlpt.read_grammar(str(tmp_path))["points"][0]["examples"] == lines


# --- 5A: the picked title's cover; 6A: a channel a milestone ahead ------------------------------------------------ #
def test_the_picked_titles_cover_sits_beside_its_name_and_is_never_asked_online(qapp, monkeypatch):
    # Why: 5A — the cover beside the name, from what is on this computer only (the Stats tab never downloads)
    from app.qt import covers as qcovers
    from app.qt.stats_media import TitleCover
    asked = []
    real = qcovers.decoded
    monkeypatch.setattr(qcovers, "decoded", lambda *a, **k: asked.append(k.get("online")) or real(*a, **k))
    cover = TitleCover()
    cover.set_cover("こたつ日和", ["w1", "anilist", "123", None, False])     # a work's cover record (CoverRef)
    cover.grab()
    assert asked == [False]
    cover.set_cover("夜市の味", None)
    cover.grab()                                                   # no record: the generated cover, no decode
    assert asked == [False] and cover.title == "夜市の味"
    cover.set_cover("こたつ日和", ("broken",))                     # a bad record: the generated cover, never an error
    cover.grab()


def test_the_milestone_channels_light_the_nearest_and_end_a_goal_in_its_cover(qapp):
    # Why: 6A — you see at once how far along each is; the nearest on top and bright, a Goal title last
    from app.qt import stats_board
    from app.qt.stats_road import Channels
    figures = {"known": {"2026-10": 2100, "2026-11": 2200, "2026-12": 2234}, "month": "2026-12",
               "reach": [["雨音の町", "2027-05", "w9", None]], "titles": [{"key": "w9", "pct": 82.4}]}
    from app.services.achievements import _one          # (the shape `achievements.read` makes)
    ach = [_one("hours-100", "watching", "hours", 100, 88, False, None),
           _one("cards-500", "cards", "cards", 500, 120, False, None)]
    got = stats_board.channel_rows(figures, ach)
    assert got and got[-1][6] == "雨音の町" and got[-1][1] == strings.ACH_CHANNEL_GOAL.format(pct=82)
    assert abs(got[-1][5] - 82.4 / stats.REACH_PCT) < 1e-9
    plain = [r for r in got if r[6] is None]
    assert [r[5] for r in plain] == sorted((r[5] for r in plain), reverse=True)
    assert all(0.0 <= r[5] <= 1.0 for r in got)
    w = Channels()
    w.resize(700, 300)
    w.show_channels(got)
    assert len(w.cells) == len(got) and w.cells[0][1].lit and not any(c[1].lit for c in w.cells[1:])
    cells = w.cells
    w.show_channels(got)
    assert w.cells is cells, "the same rows: nothing remade"
    w.grab()
    assert stats_board.channel_rows({}, []) == []


def test_a_squeezed_bar_or_channel_paints_nothing_and_never_divides_by_zero(qapp):
    # Why: a narrow window squeezes a milestone's channel to no width; a paint that raises takes the window down
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QImage, QPainter
    from app.qt.stats_road import Channel
    img = QImage(60, 20, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    stats_board.paint_bar(p, QRectF(0, 0, 0, 8), 0.5, 0, 1)
    stats_board.paint_bar(p, QRectF(0, 0, 50, 0), 0.5, 0, 1)
    stats_board.paint_bar(p, QRectF(0, 0, 50, 8), 3, 2, 0)          # (no total: never a share past the bar)
    p.end()
    chan = Channel()
    chan.set_channel(0.7, True, 71, "雨音の町", None)
    chan.resize(8, chan.height())
    chan.grab()


# --- STATS-LAG: the section's background reads never hold the window's thread ------------------------------------- #
def _open_jlpt(main):
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    section = page.sections["jlpt"]
    assert wait_until(lambda: section.detail is not None and section.grid.cells, 10)
    _settle(page)
    return section


@pytest.mark.parametrize("window_process", [True, False])
def test_the_sections_reads_run_with_the_collector_paused_in_the_windows_process(main, library, monkeypatch,
                                                                                 window_process):
    # Why: the panel's first read, begun by a pointer left on the grid, set off a full collection that held Python's
    # lock through the level switch beside it (43 ms on two cores, 9 frames dropped): the window's process reads with
    # the collector paused, as its library does; a test's or a tool's window leaves the collector alone
    import gc
    from app.connect import sentences
    from app.qt import stats_jlpt
    from app.services import library_reader
    section = _open_jlpt(main)
    monkeypatch.setattr(library_reader, "_THAWED", [False])
    monkeypatch.setattr(library_reader, "_PAUSES", [0])
    monkeypatch.setattr(main.services, "library", type("Library", (), {"freeze_gc": window_process})())
    seen, frozen = {}, []
    real_look, real_detail = jlpt_words.look, stats_jlpt._detail
    monkeypatch.setattr(gc, "freeze", lambda: frozen.append(True))      # (this process's own cycles stay collectable)
    monkeypatch.setattr(jlpt_words, "look", lambda *a: seen.setdefault("look", gc.isenabled()) and None
                        or real_look(*a))
    monkeypatch.setattr(stats_jlpt, "_detail", lambda *a: seen.setdefault("detail", gc.isenabled()) and None
                        or real_detail(*a))
    cell = section.grid.cells[0]
    section.grid.rested.emit(cell)
    assert wait_until(lambda: cell.key in section.looks, 10), "the panel's word is read all the same"
    before, asked = section.detail, []
    monkeypatch.setattr(sentences, "known_since", lambda language: asked.append(language) or set())
    section.load()
    assert wait_until(lambda: section.detail is not before, 10)
    assert asked == ["ja"], "the marks the picker asks at every word are read with the section, never at a rest"
    assert seen == {"look": not window_process, "detail": not window_process}
    assert len(frozen) == (2 if window_process else 0), "what each read kept is out of the collector's sight"
    assert gc.isenabled() and library_reader._PAUSES[0] == 0, "the collector on again after"


def test_a_read_the_section_moved_on_from_is_never_made(main, library, monkeypatch):
    # Why: a pointer resting along a row, or two reads of the page landing together, queued every read behind the
    # last one's: each took its turns at Python's lock while the learner picked another level
    from app.qt import bridge, stats_jlpt
    section = _open_jlpt(main)
    queued, looked, read = [], [], []
    monkeypatch.setattr(bridge, "run_in_worker", lambda fn, *args, then=None, failed=None: queued.append(
        lambda: then(fn(*args))))
    monkeypatch.setattr(jlpt_words, "look", lambda _language, key, *_a: looked.append(key)
                        or jlpt_words.Look("meaning of " + key[0], []))
    monkeypatch.setattr(jlpt, "read", lambda *a, **k: read.append(a))
    first, second = section.grid.cells[:2]
    section.grid.rested.emit(first)
    section.grid.rested.emit(second)                      # (the pool busy: neither has begun)
    while queued:
        queued.pop(0)()
    assert looked == [second.key] and section.panel.look.meaning == "meaning of " + second.key[0]
    assert first.key not in section.looks, "never read, so never kept"
    section.grid.rested.emit(first)                       # back on it: read then, as any word
    while queued:
        queued.pop(0)()
    assert looked == [second.key, first.key] and section.panel.look.meaning == "meaning of " + first.key[0]
    section.load()
    section.load()
    while queued:
        queued.pop(0)()
    assert len(read) == 1, "two reads asked together: the newest alone reads"


def test_the_last_generates_map_and_file_names_are_read_once_a_generate(tmp_path, monkeypatch):
    # Why: each open of the section, and each read of the page under it, parsed the whole library map again (3 MB at
    # 2,000 files, in one call that holds Python's lock) and named every file's show again
    import json
    import os
    from app import anki_match, word_list
    results = tmp_path / "results"
    results.mkdir()
    path = results / "library_frequency.json"

    def generate(place, language="ja"):
        words = {"買う|カウ": [3, 0, 0, 3, place, 9, "買う"], "カメラ|カメラ": [2, 0, 0, 2, 0, 4, "カメラ"]}
        path.write_text(json.dumps({"settings": {"language": language}, "words": words}, ensure_ascii=False),
                        encoding="utf-8")
        clear = jlpt.ClearLines()
        clear.file("", f"HighPriority/夜市の味/{place:02d}.srt", place, 4, [0, 1], [1])
        clear.write(str(results / jlpt.CLEAR_FILE))
        os.utime(path, ns=(place * 10 ** 9, place * 10 ** 9))
        os.utime(results / jlpt.CLEAR_FILE, ns=(place * 10 ** 9, place * 10 ** 9))
    monkeypatch.setattr(word_list, "library_path", lambda: str(path))
    monkeypatch.setattr(jlpt, "_FIRST", {}, raising=False)
    monkeypatch.setattr(jlpt_words, "_SHOWS", {}, raising=False)
    parsed, real = [], anki_match._library_words
    monkeypatch.setattr(anki_match, "_library_words", lambda *a: parsed.append(a) or real(*a))
    assert jlpt.first_files("ja") == {} and jlpt_words.place_shows(str(results)) == {}, "before a Generate"
    generate(7)
    for _ in range(3):
        assert jlpt.first_files("ja") == {("買う", "カウ"): 7, ("カメラ", "カメラ"): 0}
        assert jlpt_words.place_shows(str(results)) == {7: "夜市の味"}
    assert len(parsed) == 2, "once before the Generate (nothing kept), once after it"
    generate(8)
    assert jlpt.first_files("ja")[("買う", "カウ")] == 8 and jlpt_words.place_shows(str(results)) == {8: "夜市の味"}
    generate(9, "zh")
    assert jlpt.first_files("ja") == {}, "another language's map holds none of its words"
