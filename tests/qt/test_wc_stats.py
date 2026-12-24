"""Work counts on the Stats tab and its seven sections (COUNT-PAGES, 2026-12-23; the rules in `tests/qt/work_counts.py`):
what an open, a press and a notch cost — counted, never timed. What a wrong answer would cost a learner: a fold that
paints the whole page again and slides it sideways as the scroll bar comes, a list laid out once per row it gains, the
known words parsed twice each time the tab is looked at.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from app.services import stats
from tests.qt import work_counts as wc
from tests.qt.test_stats_page import _answer, _show, _settle, main, no_bank  # noqa: F401
from tests.qt.test_stats_small import LEVELS
from tests.qt.test_yardstick_loanwords import library  # noqa: F401  (a real episode in a real token store)

OPENED = ("overview", "achievements", "media", "hours", "words", "piyo", "jlpt")
FOLDS = ("achievements", "hours", "words", "piyo")       # (Media's fold is its table; JLPT's needs its own table: below)


@pytest.fixture
def page(main, monkeypatch):  # noqa: F811
    _answer(monkeypatch)
    monkeypatch.setattr(stats, "jlpt_levels", lambda *a, **k: LEVELS)
    main.resize(1000, 560)                                # (a small laptop's window: every section scrolls in it)
    got = _show(main)
    wc.rest(200)
    return got


@wc.counts("app/qt/stats_page.py:StatsPage", "open")
def test_the_tab_shown_again_and_the_same_figures_read_again_make_and_lay_out_nothing(page):
    win = page.window()
    win.show_tab("current")
    wc.rest(200)
    with wc.measure(win) as w:
        win.show_tab("stats")
        wc.rest(200)
    assert w.created == 0 and w.deleted == 0 and w.hints == 0 and w.geometry == 0, w.report()
    with wc.measure(win) as w:
        page.read()
        _settle(page)
    assert w.painted == 0 and w.hints == 0 and w.created == 0, w.report()


def test_the_tabs_first_open_lays_a_tile_out_once_a_step(main, monkeypatch):  # noqa: F811
    """It lands in three steps (empty, the figures, then the levels): each moves a tile by one pass, not once for every
    word, strip and row it writes."""
    _answer(monkeypatch)
    monkeypatch.setattr(stats, "jlpt_levels", lambda *a, **k: LEVELS)
    main.resize(1000, 768)
    wc.rest(200)
    with wc.measure(main) as w:
        page = _show(main)
        wc.rest(200)
    assert page.draws == 2, page.draws                    # (the empty board is drawn before any figures)
    most = max(w.moves[id(tile)] for tile in page.board.tiles.values())
    assert most <= 3 * wc.MOVES_PER_PASS, (most, w.report())


@wc.counts("app/qt/stats_page.py:OverviewSection", "open", "press")
@wc.counts("app/qt/stats_ach.py:AchievementsSection", "open", "press")
@wc.counts("app/qt/stats_media.py:MediaSection", "open", "press")
@wc.counts("app/qt/stats_figures.py:HoursSection", "open", "press")
@wc.counts("app/qt/stats_figures.py:WordsSection", "open", "press")
@wc.counts("app/qt/stats_piyo.py:PiyoSection", "open", "press")
@wc.counts("app/qt/stats_jlpt.py:JlptSection", "open", "press")
@wc.counts("app/qt/stats_page.py:StatsPage", "press")
def test_a_section_opens_from_its_tile_making_nothing_and_the_lit_rail_entry_paints_itself_alone(page):
    win, wrong = page.window(), []
    for key in OPENED:
        page.open_section(key)                            # (shown once: its fonts and its own read are in, unmeasured)
        wc.rest(200)
        page.close_section()
        wc.rest(60)
        with wc.measure(win) as w:
            tile = page.board.tiles[key]
            QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(12, 12))
            wc.rest(200)
        assert page.open_key == key, w.report()
        # (Hours' strip of covers makes its ＋N again as it takes its width: one label)
        if w.created > 1 or w.most_moved()[0] > wc.MOVES_PER_PASS:
            wrong.append((key, "open", w.report()))
        entry = page.rail.entries[key]
        with wc.measure(win) as w:
            QTest.mouseClick(entry, Qt.MouseButton.LeftButton)
        # (the page's own paints: the window's header may drop a hover meanwhile)
        if (w.union_in(wc.rect_in_window(page)) > entry.width() * entry.height() or w.hints or w.created
                or not entry.isChecked()):
            wrong.append((key, "again", (entry.width(), entry.height()), w.report()))
        page.close_section()
        wc.rest(60)
    assert not wrong, "\n".join(map(str, wrong))


@wc.counts("app/qt/stats_page.py:OverviewSection", "scroll")
@wc.counts("app/qt/stats_ach.py:AchievementsSection", "scroll")
@wc.counts("app/qt/stats_media.py:MediaSection", "scroll")
@wc.counts("app/qt/stats_figures.py:HoursSection", "scroll")
@wc.counts("app/qt/stats_figures.py:WordsSection", "scroll")
@wc.counts("app/qt/stats_piyo.py:PiyoSection", "scroll")
@wc.counts("app/qt/stats_jlpt.py:JlptSection", "scroll")
@wc.counts("app/qt/stats_page.py:StatsPage", "scroll")
def test_a_notch_paints_the_strip_it_uncovers_on_the_board_and_in_every_section(page):
    vp, bar, wrong = page.scroll.viewport(), page.scroll.verticalScrollBar(), []
    for key in (None, *OPENED):
        if key is not None:
            page.open_section(key)
            wc.rest(200)
        bar.setValue(0)
        wc.pointer_away(page.scroll)
        with wc.measure(page.window()) as w:
            wc.notch(page.scroll)
        moved = bar.value()
        if (not moved or w.union_in(wc.rect_in_window(vp)) > (moved + wc.STRIP_SLACK_PX) * vp.width()
                or w.paints_outside(vp, bar) or w.hints or w.created):
            wrong.append((key, moved, w.paints_outside(vp, bar)[:3], w.report()))
    assert not wrong, "\n".join(map(str, wrong))


def _fold(page, key, wrong):
    """`key`'s fold opened then shut: nothing above it painted, its page laid out once and never moved sideways."""
    section, win = page.sections[key], page.window()
    assert not section.more_row.isHidden(), key
    for move in ("open", "shut", "open", "shut"):
        page.scroll.ensureWidgetVisible(section.more, 0, 60)
        wc.pointer_away(page.scroll)
        bar, x = page.scroll.verticalScrollBar(), section.mapTo(win, QPoint(0, 0)).x()
        before = bar.value()
        with wc.measure(win) as w:
            section.more.click()
            wc.rest(100)
        assert section.fold.isHidden() == (move == "shut"), (key, move)
        handle = wc.rect_in_window(section.more_row)
        view = wc.rect_in_window(page.scroll)
        # (a page that scrolled moved what it shows)
        out = w.paints_outside_rect(view.adjusted(0, max(0, handle.top() - view.top()), 0, 0),
                                    wc.rect_in_window(bar)) if bar.value() == before else []
        if out or w.most_moved()[0] > wc.MOVES_PER_PASS or section.mapTo(win, QPoint(0, 0)).x() != x:
            wrong.append((key, move, out[:4], w.report()))


def test_a_fold_paints_nothing_above_its_handle_and_lays_the_page_out_once(page):
    wrong = []
    # (the page fits while the fold is shut, and not while open; wide enough for the harness's font, wider than a real
    # one: the milestones' names otherwise make the page itself wider)
    page.window().resize(1200, 860)
    for key in FOLDS:
        page.open_section(key)
        wc.rest(200)
        _fold(page, key, wrong)
    assert not wrong, "\n".join(map(str, wrong))


def test_a_look_at_the_tab_reads_the_known_words_and_the_librarys_counts_once(main, library):  # noqa: F811
    """The real reads over a real token store: the page's two steps hand on what the first of them read."""
    page = _show(main)
    wc.rest(300)
    with wc.measure(main, twice={"SELECT 1 FROM meta": "the token store, looked at by its open and by its check"}) as w:
        page.read()
        _settle(page)
    names = [key[1] for key in w.asked.places if key[0] == "file"]
    assert sum("knownword.json" in name for name in names) == 1, names
    asked = [key[2] for key in w.asked.places if key[0] == "question"]
    assert sum("lemma, reading, count FROM aggregate" in sql for sql in asked) == 1, asked
    assert page.figures["jlpt"], "the levels are read, from the same counts"
