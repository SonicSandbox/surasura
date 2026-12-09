"""WL-5: *Best to mine next* in the window (`app/qt/best_next.py`; WHITELIST SPEC § 5.3 B + Part 2), on the window's seed
(Japanese titles in Current, Soon and Goal) with the recording writer; the figures from a provider made to measure (the
counting itself: `tests/test_best_next_density.py`).
What a wrong answer would cost a learner:
  * a link with Level or Coverage % chosen (Sonic: only while *Word list* is), or none with it;
  * a sheet that can't be closed by ✕, Esc, Back or a click elsewhere, or that stays when Current is left;
  * ↑ that moves the wrong part, or nothing, or a title already at the top;
  * the switch forgotten at the next open.
"""
import types

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from app.qt import best_next, strings
from app.services import density as D
from tests.qt.conftest import wait_until
from tests.qt.test_drag import open_window
from tests.qt.test_goal_sheet import Writer
from tests.qt.test_wiring import problems
from tests.fixtures import window_seed

LEFT = Qt.MouseButton.LeftButton


class Provider:
    """Each title's figures made to measure: its k-th title (in the view's order) 30 - k words an hour over 2 hours whole,
    and the reverse over its next 2 hours — so the two views rank differently."""

    def __init__(self):
        self.asked, self.closed = 0, False

    def ask(self, view, done):
        self.asked += 1
        titles = D.titles_of(view)
        counted = [[(i, 0) for i in t.item_ids] for t in titles]
        for k, files in enumerate(counted):
            files[0] = (files[0][0], 60 - 2 * k)
        hours = {i: 2.0 / len(t.item_ids) for t in titles for i in t.item_ids}
        r = D.ranked(titles, counted, hours)
        done(D.Ranked(r.whole, tuple(reversed(r.next))))

    def close(self):
        self.closed = True


def choose(win, mode):
    """The language's choice read (`Services.level` -> `_show_level`, as the real window gets it): the test window has
    no level pop, so a stand-in takes its part for the call."""
    held = win.duties
    win.duties = types.SimpleNamespace(pop=types.SimpleNamespace(set_level=lambda *a, **k: None))
    win._paint_level = lambda: None
    try:
        win._show_level(("common", False, None, mode, 120 if mode == "list" else 95))
    finally:
        win.duties = held
        del win._paint_level


@pytest.fixture
def world(qapp):
    made = []

    def make(mode="list"):
        seed = window_seed.build(language="ja")
        writer = Writer(seed.library)
        win, services = open_window(qapp, seed, writer)
        services.density = Provider()
        made.append((win, services))
        choose(win, mode)
        return seed, win, writer, services
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


def open_sheet(win):
    QTest.mouseClick(win.best_link, LEFT)
    assert wait_until(win.best_next.isVisible, 2)
    return win.best_next


@pytest.mark.parametrize("mode", ["freq", "coverage"])
def test_the_link_shows_only_while_word_list_picks_the_words(world, mode):
    _seed, win, _writer, services = world(mode)
    assert win.best_link.isHidden() and services.density.asked == 0      # nothing counted for a learner who never sees it
    choose(win, "list")
    assert not win.best_link.isHidden() and wait_until(lambda: services.density.asked > 0, 2)
    head = win.page_widgets["current"].head_row
    assert head.indexOf(win.best_link) == head.count() - 1               # the right end of Current's heading
    sheet = open_sheet(win)
    choose(win, mode)                   # Level or Coverage % chosen again
    assert win.best_link.isHidden() and not sheet.isVisible()


def test_the_link_opens_the_ranked_titles_and_a_second_click_closes_it(world):
    _seed, win, _writer, _services = world()
    sheet = open_sheet(win)
    shown = [r for r in sheet.rows_ if not r.isHidden()]
    assert shown and [r.rank for r in shown] == list(range(1, len(shown) + 1))
    assert [r.pick.work_id for r in shown] == [p.work_id for p in sheet.ranked.whole[:20]]
    assert shown[0].share == 1.0 and all(r.share <= 1.0 for r in shown)
    assert sheet.view == "whole" and sheet.views["whole"].isChecked()
    assert shown[0].toolTip().startswith(shown[0].pick.title)
    QTest.mouseClick(win.best_link, LEFT)
    assert not sheet.isVisible()


@pytest.mark.parametrize("how", ["esc", "back", "close", "leave"])
def test_esc_back_its_close_button_and_leaving_current_close_it(world, how):
    _seed, win, _writer, _services = world()
    sheet = open_sheet(win)
    if how == "esc":
        QTest.keyClick(sheet, Qt.Key.Key_Escape)
    elif how == "back":
        QTest.mouseClick(sheet, Qt.MouseButton.BackButton, pos=QPoint(20, 20))
    elif how == "close":
        sheet.close_button.click()
    else:
        win.show_tab("finished")
        win.show_tab("current")
    assert not sheet.isVisible() and win.isVisible()


def test_the_switch_ranks_by_the_next_two_hours_and_is_remembered(world):
    _seed, win, _writer, services = world()
    sheet = open_sheet(win)
    whole = [r.pick.work_id for r in sheet.rows_ if not r.isHidden()]
    sheet.views["next"].click()
    assert sheet.view == "next" and services.settings.get().get("best_next_view") == "next"
    nxt = [r.pick.work_id for r in sheet.rows_ if not r.isHidden()]
    assert nxt != whole and nxt == [p.work_id for p in sheet.ranked.next[:20]]
    sheet.close()
    sheet = open_sheet(win)
    assert sheet.view == "next" and sheet.views["next"].isChecked() and not sheet.views["whole"].isChecked()


def test_up_on_a_goal_title_moves_its_first_piece_to_the_top_and_closes_the_sheet(world):
    _seed, win, writer, _services = world()
    sheet = open_sheet(win)
    row = next(r for r in sheet.rows_ if not r.isHidden() and r.pick.goal is not None)
    work = row.pick.goal
    writer.calls.clear()
    row.up.click()
    assert not sheet.isVisible()
    moves = [c for c in writer.calls if c[0] == "move"]
    assert moves and moves[0][1] == list(work.pieces[0].item_ids)


def test_up_on_a_soon_title_moves_its_row_before_up_next_and_the_top_rows_up_is_off(world):
    _seed, win, writer, _services = world()
    sheet = open_sheet(win)
    sheet.show_all()
    top = next((r for r in sheet.rows_ if not r.isHidden() and best_next.at_top(r.pick)), None)
    if top is not None:
        assert not top.up.isEnabled() and top.up.toolTip() == strings.BEST_UP_HERE_TIP
    row = next(r for r in sheet.rows_ if not r.isHidden() and r.pick.row is not None and r.pick.row.tier == "soon")
    hero = win.page_widgets["current"].view_model.rows[0]
    writer.calls.clear()
    row.up.click()
    moves = [c for c in writer.calls if c[0] == "move"]
    assert moves and moves[0][1] == [e.id for e in row.pick.row.episodes]
    assert moves[0][2]["before_id"] == hero.episodes[0].id and not sheet.isVisible()
    assert win.goal_sheet.seeking is not None                            # the list scrolls to it and washes it


@pytest.mark.parametrize("where", ["goal", "soon"])
def test_up_on_a_title_that_moved_since_it_was_counted_says_why_and_moves_nothing(world, where):
    # the ranks are worked out on a worker: a title can leave Current / Soon / Goal between the count and the press
    # (another move, a Done). ↑ then must not move stale ids, nor close the sheet silently: a toast says why
    _seed, win, writer, _services = world()
    sheet = open_sheet(win)
    sheet.show_all()
    row = next(r for r in sheet.rows_ if not r.isHidden() and (r.pick.goal is not None if where == "goal"
                                                               else r.pick.row is not None and r.pick.row.tier == "soon"))
    pick = row.pick
    gone = pick._replace(goal=pick.goal._replace(key="gone")) if where == "goal" else \
        pick._replace(row=pick.row._replace(key="gone"))
    writer.calls.clear()
    sheet.to_top(gone)
    assert not sheet.isVisible()
    assert [c for c in writer.calls if c[0] == "move"] == []
    assert win.toasts.card.base == strings.BEST_GONE.format(title=pick.title)


def test_up_on_a_title_that_reached_the_top_since_it_was_counted_moves_nothing(world):
    # counted at the second place of Current, it is Up Next by the press: ↑ says so instead of moving it before itself
    _seed, win, writer, _services = world()
    sheet = open_sheet(win)
    sheet.show_all()
    hero = win.page_widgets["current"].view_model.rows[0]
    row = next(r for r in sheet.rows_ if not r.isHidden() and r.pick.row is not None and r.pick.row.key == hero.key)
    stale = row.pick._replace(row=row.pick.row._replace(index=1))
    writer.calls.clear()
    sheet.to_top(stale)
    assert [c for c in writer.calls if c[0] == "move"] == []
    assert win.toasts.card.base == strings.BEST_AT_TOP.format(title=stale.title)


def test_every_control_on_the_sheet_is_wired_tipped_and_named(world):
    _seed, win, _writer, _services = world()
    open_sheet(win)
    found, n = problems(win)
    assert found == [] and n > 0
