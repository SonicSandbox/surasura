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
    view = win.page_widgets["current"].view_model
    row = next(r for r in sheet.rows_ if not r.isHidden() and r.pick.row is not None and r.pick.row.tier == "now")
    stale = row.pick
    # (the seed's Up Next is hato's mix, never ranked: the list as it is at the press has this title first instead)
    now = next(r for r in view.rows if r.key == stale.row.key)
    win.moves.base = lambda: view._replace(rows=[now] + [r for r in view.rows if r.key != now.key])
    writer.calls.clear()
    sheet.to_top(stale)
    assert [c for c in writer.calls if c[0] == "move"] == []
    assert win.toasts.card.base == strings.BEST_AT_TOP.format(title=stale.title)


def test_only_currents_first_row_turns_its_up_off(world):
    # ↑ is off (and says why) only for the title at Current's very top; the second row, or a Soon title, can go up.
    # (the seed's Up Next is hato's mix, never ranked: a ranked row stands in at each place)
    _seed, win, _writer, _services = world()
    sheet = open_sheet(win)
    widget = next(r for r in sheet.rows_ if not r.isHidden() and r.pick.row is not None)
    pick = widget.pick
    for tier, index, off in (("now", 0, True), ("now", 1, False), ("soon", 0, False)):
        widget.set_pick(pick._replace(row=pick.row._replace(tier=tier, index=index)), widget.rank, widget.share)
        assert widget.up.isEnabled() is not off, (tier, index)
        assert widget.up.toolTip() == (strings.BEST_UP_HERE_TIP if off else strings.BEST_UP_TIP), (tier, index)


@pytest.fixture
def learner(qapp, monkeypatch):
    """The window a learner opens (lane rule: a flow walked whole): the seed's library in `language` with the recording
    writer, the bar's duties (their stand-ins), the Settings page over the test root's settings.json, and this
    language's last-Generate library map (the word list's numbers). Stood in for: the file picker, the bands' numbers
    (as WL-4's flow test) and the density's figures (the counting itself: `tests/test_best_next_density.py`)."""
    import json
    import os
    import shutil
    from app import path_utils
    from app import word_list
    from app.qt import settings_live, shell
    from app.services import library_reader
    from app.services.jobs import JobRegistry
    from app.services.status import StatusService
    from tests.qt.test_jobs_bar import FakeAutomation, FakeChores, FakeController, FakeUpdates, QuietReader, set_up
    from tests.qt.test_level_menu import PREVIEWS
    from tests.qt.test_word_list_settings import _resource
    monkeypatch.setattr(settings_live, "read_previews", lambda settings, language: PREVIEWS)
    made = []

    def make(language):
        settings_path = path_utils.get_settings_path()
        os.makedirs(os.path.dirname(settings_path), exist_ok=True)
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump({"target_language": language, "connect_enabled": True}, f, ensure_ascii=False)
        dest = word_list.library_path()
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(_resource(language, "library_frequency.json"), dest)
        seed = window_seed.build(language=language)
        writer = Writer(seed.library)
        log = []
        registry = JobRegistry()
        reader = library_reader.LibraryReader(seed.opener, language=language, numbers=seed.numbers,
                                              mining=seed.mining, poll=0.02)
        services = shell.Services(library=reader, writer=writer, registry=registry,
                                  status=StatusService(registry, reader=QuietReader()), controller=FakeController(log),
                                  updates=FakeUpdates(log), automation=FakeAutomation(log), chores=FakeChores(log))
        set_up(services)
        services.density = Provider()
        win = shell.open_window(qapp, services)
        made.append((win, services))
        win.resize(1280, 900)
        win.show()
        page = win.page_widgets["current"]
        assert wait_until(lambda: win.duties is not None and page.view_model is not None
                          and not page.view_model.loading, 10)
        return win, writer, services
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_learner_picks_their_word_list_then_mines_the_best_title_next_then_goes_back_to_the_level(learner, language):
    """The whole flow the way a learner walks it (Settings' clicks, the link, the sheet's presses), each step's wait:
    the link comes only with *Word list*, the sheet ranks, the switch is kept, ↑ on a Goal title moves its first part
    to the top of Current with the writer's toast and the list washes it, and the level again takes the link away."""
    from PyQt6.QtWidgets import QApplication
    from tests.qt.test_word_list_settings import LISTS, _click_choice, _resource
    win, writer, services = learner(language)
    assert win.language == language
    assert win.best_link.isHidden() and services.density.asked == 0          # the level picks: no link, nothing counted

    # Settings › Level › *Choose words by* › *Word list*: the picker answered with this language's list
    win.show_tab("settings")
    page = win.settings_page
    assert wait_until(lambda: page.built, 20) and wait_until(lambda: "looked" in page._ctx(), 10)
    page.reveal("strategy")
    QApplication.processEvents()
    page.takes["strategy"].__self__.open_file = lambda _title: _resource(language, LISTS[language])
    _click_choice(page, "list")
    assert wait_until(lambda: (services.settings.get().get("strategy_by_language") or {}).get(language) == "list", 10)

    # back on Current: the link at the heading's right end, the figures asked for
    win.show_tab("current")
    assert wait_until(lambda: win.best_link.isVisible(), 10)
    assert wait_until(lambda: services.density.asked > 0, 5)
    sheet = open_sheet(win)
    assert sheet.view == "whole" and [r.rank for r in sheet.rows_ if not r.isHidden()][:3] == [1, 2, 3]

    # the switch: *Next 2 hours*, kept for the next open
    QTest.mouseClick(sheet.views["next"], LEFT)
    assert sheet.view == "next" and services.settings.get().get("best_next_view") == "next"
    QTest.mouseClick(win.best_link, LEFT)
    assert not sheet.isVisible()
    sheet = open_sheet(win)
    assert sheet.views["next"].isChecked()

    # ↑ on a Goal title: the sheet closes, its first part goes before Up Next, the toast names it, the list washes it
    sheet.show_all()
    row = next(r for r in sheet.rows_ if not r.isHidden() and r.pick.goal is not None)
    work = row.pick.goal
    writer.calls.clear()
    QTest.mouseClick(row.up, LEFT)
    assert not sheet.isVisible()
    moves = [c for c in writer.calls if c[0] == "move"]
    assert moves and moves[0][1] == list(work.pieces[0].item_ids)
    assert work.title in win.toasts.card.base
    first = work.pieces[0].item_ids[0]
    current = win.page_widgets["current"]
    assert wait_until(lambda: win.goal_sheet.washed is not None, 5)
    assert wait_until(lambda: any(e.id == first for e in current.view_model.rows[0].episodes), 5)    # Up Next now

    # Settings again: Level (*Frequency*) — the link goes, and nothing is asked any more
    win.show_tab("settings")
    page.reveal("strategy")
    QApplication.processEvents()
    _click_choice(page, "freq")
    assert wait_until(lambda: (services.settings.get().get("strategy_by_language") or {}).get(language) == "freq", 10)
    win.show_tab("current")
    assert wait_until(lambda: win.best_link.isHidden(), 10)
    asked = services.density.asked
    win.show_tab("finished")
    win.show_tab("current")
    QApplication.processEvents()
    assert services.density.asked == asked and not win.best_next.isVisible()


def test_the_switch_shows_which_side_is_chosen_and_the_rows_sit_on_the_sheets_face(world):
    # the screenshots (WL-5 s2): no checked look left both sides alike, and the scroll area painted the window's ground
    from PyQt6.QtWidgets import QApplication
    _seed, win, _writer, _services = world()
    sheet = open_sheet(win)
    rules = QApplication.instance().styleSheet() + win.styleSheet()
    for name in ("bestnextview-whole:checked", "bestnextview-next:checked", "bestnextscroll", "bestnextbody"):
        assert name in rules, name
    assert sheet.views["whole"].isChecked() and not sheet.views["next"].isChecked()


def test_show_all_makes_its_rows_a_turn_at_a_time_so_the_press_answers_at_once(world):
    # lib20k's 1,667 titles made in one go held the window 516 ms (WL-5 s3 timings): at most ROWS_AT_ONCE new rows
    # a turn of the event loop, the first at once and the rest after, every one in its rank
    _seed, win, _writer, _services = world()
    sheet = open_sheet(win)
    n = 2 * best_next.ROWS_AT_ONCE + 30
    titles = [D.Title(f"w{i}", f"ぼっち・ざ・ろっく！ 第{i}話", "goal", [f"w{i}/0"], None, None) for i in range(n)]
    counted = [[(t.item_ids[0], 10 + i % 7)] for i, t in enumerate(titles)]
    sheet.set_ranked(D.ranked(titles, counted, {t.item_ids[0]: 1.0 for t in titles}))
    made = len(sheet.rows_)
    sheet.show_all()
    assert 0 < len(sheet.rows_) - made <= best_next.ROWS_AT_ONCE
    assert wait_until(lambda: sum(1 for r in sheet.rows_ if not r.isHidden()) == n, 5)
    assert [r.rank for r in sheet.rows_[:n]] == list(range(1, n + 1))
    assert [r.pick for r in sheet.rows_[:n]] == list(sheet.picks())


def test_every_control_on_the_sheet_is_wired_tipped_and_named(world):
    _seed, win, _writer, _services = world()
    # before its first open too: the window-wide wiring checks (Goal's sheet, search, arrivals) walk the closed sheet
    found, n = problems(win)
    assert found == [] and n > 0
    open_sheet(win)
    found, n = problems(win)
    assert found == [] and n > 0
