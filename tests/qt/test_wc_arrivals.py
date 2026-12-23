"""Work counts on New arrivals (WC, 2026-11-06; the rules in `tests/qt/work_counts.py` and the Qt guide's §3 *Work
counts*): what an arrival landing, the tray opened again, its ↑ *Top* and its ✓ *Finished* cost the window — paints and
where they land, Current's rows drawn afresh, widgets made, views built — counted, never timed.

What a wrong answer would cost a learner: hato dropping an episode while he reads repainting the whole window (S19's
"update only what changed"), a tray that builds itself again on every open, a placement that redraws every row of
Current. The window is built once for the file (`work_counts.kept`); the arrivals placed stay placed (each test takes
one the seed still has, or lands its own).
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from app.qt import strings
from tests.qt import work_counts as wc
from tests.qt.conftest import wait_until
from tests.qt.test_arrivals import _arrive, open_tray, tray_of, tray_rows
from tests.qt.test_drag import calls, settle


@pytest.fixture(scope="module")
def screen(qapp, tmp_path_factory):
    """(seed, win, writer): the window on the synthetic library with its arrivals (a hato show in two evenings, a
    YouTube video, a watched hato show), placements written into the stand-in store; built once for the file."""
    with wc.window_screen(qapp, tmp_path_factory, "arrivals", writer="arrivals") as s:
        yield s


def _with_shadow(win, widget):
    """`widget`'s rectangle with its shadow (the follower painted under it, `app/qt/shadow.py`)."""
    r = wc.rect_in_window(widget)
    for f in win.findChildren(QWidget, "shadowFollower"):
        fr = wc.rect_in_window(f)
        if f.isVisible() and fr.contains(r):
            return fr
    return r


@pytest.fixture(autouse=True)
def _at_rest(screen, monkeypatch):
    """Each test from the same place: the file's own root, Current shown, the tray closed; at its end everything on its
    way landed (`wc.quiet`)."""
    wc.home(monkeypatch, "arrivals")
    seed, win, writer = screen
    win.show_tab("current")
    wc.pointer_away(win.page_widgets["current"].list)
    settle(200)
    yield
    if tray_of(win).isVisible():
        tray_of(win).close()
    settle(200)
    wc.quiet(win)


def test_an_arrival_landing_repaints_the_inset_alone(screen):
    """A file hato registers while the tray is closed: the header's inset repaints (its count, its covers) — nothing
    else in the window, no row of Current drawn, one view built."""
    seed, win, writer = screen
    inset = win.arrivals_inset
    lst = win.page_widgets["current"].list
    count = inset.count
    renders = lst.delegate.renders
    with wc.measure(win, readers=[win.services.library]) as w:
        _arrive(seed, title="葬送のフリーレン", added="2026-10-16T08:00:00Z")
        assert wait_until(lambda: inset.count == count + 1, 5)
        settle(200)
    assert w.painted > 0, w.report()
    assert w.paints_outside_rect(wc.rect_in_window(inset)) == [], w.report()
    assert lst.delegate.renders == renders, w.report()
    assert w.builds == 1 and w.created == 0, w.report()


@wc.counts("app/qt/arrivals.py:ArrivalsTray", "open")
def test_r5_the_tray_opened_again_makes_no_widget(screen):
    """The tray built at its first open; closed and opened again it makes no widget (R5) and lays nothing out."""
    seed, win, writer = screen
    open_tray(win)
    settle(200)
    tray_of(win).close()
    settle(200)
    with wc.measure(win, readers=[win.services.library]) as w:
        open_tray(win)
        settle(200)
    assert w.created == 0 and w.deleted == 0, w.report()
    assert w.builds == 0, w.report()
    assert w.hints <= len(tray_rows(win)) + 1, w.report()        # its list lays its rows out once as it shows


def test_the_top_icon_draws_afresh_only_the_rows_its_arrival_changes_on_current(screen):
    """↑ *Top* on an arrival: it leaves the tray and lands at Current's top — S19's written skip (rows came: Qt lays
    the list out again, its viewport repainted from kept pictures), so the rule is the pictures: the new row, the
    hero that hands Up Next on and the row it becomes at most; one view; the toast its one new widget at most."""
    seed, win, writer = screen
    open_tray(win)
    settle(200)
    lst = win.page_widgets["current"].list
    row = next(r for r in tray_rows(win) if r.icon_kind == "top")
    n = len(tray_rows(win))
    renders = lst.delegate.renders
    tray = _with_shadow(win, tray_of(win))
    with wc.measure(win, readers=[win.services.library]) as w:
        row.click("icon")
        assert wait_until(lambda: len(tray_rows(win)) == n - 1, 5)
        settle(200)
    toast = wc.rect_in_window(win.toasts.card).adjusted(-48, -48, 48, 48)
    bar = QRect(0, wc.rect_in_window(win.dock).top() - 24, win.width(), win.height())
    tabs = wc.rect_in_window(win.findChild(QWidget, "tabbar"))    # Current's count: one more
    counts = wc.rect_in_window(win.findChild(QWidget, "wordsub"))  # the header's line: Current's count
    assert w.paints_outside_rect(tray, wc.rect_in_window(lst), wc.rect_in_window(win.arrivals_inset), toast, bar,
                                 tabs, counts) == [], w.report()
    assert lst.delegate.renders - renders <= 3, w.report()
    assert w.builds == 1, w.report()
    assert w.created <= 1, w.report()


def test_finished_on_a_watched_arrival_repaints_the_tray_and_its_toast_never_current(screen):
    """✓ *Finished* on the watched arrival: it leaves the tray for Finished (a page not shown) — the tray repaints
    (where it stood: it grew shorter), the inset's count, the toast with D14's choice and the bar's line; no row of
    Current drawn afresh, nothing of Current outside the tray repainted, one view built."""
    seed, win, writer = screen
    open_tray(win)
    settle(200)
    lst = win.page_widgets["current"].list
    fin = win.page_widgets["finished"]
    row = next(r for r in tray_rows(win) if r.icon_kind == "finished")
    n = len(tray_rows(win))
    renders = lst.delegate.renders
    tray = _with_shadow(win, tray_of(win))
    with wc.measure(win, readers=[win.services.library]) as w:
        row.click("icon")
        assert wait_until(lambda: len(tray_rows(win)) == n - 1, 5)
        settle(200)
    toast = wc.rect_in_window(win.toasts.card).adjusted(-48, -48, 48, 48)
    bar = QRect(0, wc.rect_in_window(win.dock).top() - 24, win.width(), win.height())
    assert lst.delegate.renders == renders, w.report()
    assert w.painted_in(fin) == 0, w.report()
    tabs = wc.rect_in_window(win.findChild(QWidget, "tabbar"))   # Finished's count: one more
    assert w.paints_outside_rect(tray, wc.rect_in_window(win.arrivals_inset), toast, bar, tabs) == [], w.report()
    assert w.builds == 1, w.report()


def test_goal_from_the_row_menu_takes_the_arrival_off_the_tray_and_draws_no_row_of_current_afresh(screen):
    """⋯ › *Goal* on a tray row: the row leaves the tray for Goal (someday, in no order) — the tray repaints where it
    stood, the inset's count, the toast and the bar's line; no row of Current drawn afresh, nothing else of the window
    repainted, one view built."""
    seed, win, writer = screen
    open_tray(win)
    settle(200)
    lst = win.page_widgets["current"].list
    row = tray_rows(win)[0]
    n = len(tray_rows(win))
    renders = lst.delegate.renders
    menu = tray_of(win).menu(row.key)
    act = next(a for a in menu.actions() if a.text() == strings.TRAY_MENU["goal"][0])
    tray = _with_shadow(win, tray_of(win))
    before = len(calls(writer, "place"))
    b0 = win.services.library.builds
    try:
        with wc.measure(win, readers=[win.services.library]) as w:
            act.trigger()
            assert wait_until(lambda: len(tray_rows(win)) == n - 1 and win.services.library.builds > b0
                              and win.moves.tickets == [], 5)
            settle(200)
    finally:
        menu.close()
    toast = wc.rect_in_window(win.toasts.card).adjusted(-48, -48, 48, 48)
    bar = QRect(0, wc.rect_in_window(win.dock).top() - 24, win.width(), win.height())
    assert calls(writer, "place")[before:] == [("place", list(row.arrival.item_ids), {"where": "goal"})], w.report()
    assert lst.delegate.renders == renders, w.report()
    assert w.paints_outside_rect(tray, wc.rect_in_window(win.arrivals_inset), toast, bar) == [], w.report()
    assert w.builds == 1, w.report()


# Arrivals the two-row tests land when the file's earlier tests have taken the seed's off the kept window's tray.
_MORE = (("薬屋のひとりごと", "2026-10-17T08:00:00Z"), ("ダンジョン飯", "2026-10-17T09:00:00Z"))
# Watched arrivals *All to Finished* lands for itself (titles of their own: none of _MORE's).
_WATCHED = (("チェンソーマン", "2026-10-18T08:00:00Z"), ("ヴィンランド・サガ", "2026-10-18T09:00:00Z"))


def _tray_with_two_rows(seed, win):
    """The tray opened with two rows or more, landing our own arrivals first (unmeasured) when fewer are left. A
    setup that can't be met fails the test (`pytest.fail`, not an AssertionError: a strict xfail's reason must be its
    waste, never its setup)."""
    for title, added in _MORE:
        open_tray(win)
        settle(200)
        if len(tray_rows(win)) >= 2:
            return tray_rows(win)
        tray_of(win).close()
        settle(100)
        count = win.arrivals_inset.count
        _arrive(seed, title=title, added=added)
        if not wait_until(lambda: win.arrivals_inset.count == count + 1, 5):
            pytest.fail(f"the arrival {title} never landed")
        settle(200)
    open_tray(win)
    settle(200)
    rs = tray_rows(win)
    if len(rs) < 2:
        pytest.fail(f"the tray shows {len(rs)} rows, two needed")
    return rs


@wc.counts("app/qt/arrivals.py:ArrivalsTray", "press")
def test_down_in_the_tray_repaints_only_the_two_rows_the_focus_moves_between(screen):
    """Down in the open tray moves the focus from one row to the next: only those two rows are painted afresh (each
    row's own section: the row and the spacing under it), nothing of the window outside them, and no view is built
    again. (found-B B1 was the rows' places read through `part_rect`, whose `doItemsLayout` repainted the whole tray
    inside the count — the menu key's ⋯ did it too.)"""
    seed, win, writer = screen
    rs = _tray_with_two_rows(seed, win)
    view = tray_of(win).view
    view.setFocus(Qt.FocusReason.TabFocusReason)                      # Tab into the list: its first row
    QApplication.processEvents()
    if view.currentIndex().row() != view.row_of(rs[0].key):
        pytest.fail("Tab didn't put the focus on the tray's first row")
    at = wc.rect_in_window(view.viewport()).topLeft()
    rs[0].rect()                                                      # (scrolled to and laid out: unmeasured)
    moved = [view.visualRect(view.model().index(view.row_of(r.key), 0)).translated(at) for r in rs[:2]]
    with wc.measure(win, readers=[win.services.library]) as w:
        QTest.keyClick(view, Qt.Key.Key_Down)
        stepped = wait_until(lambda: view.currentIndex().row() == view.row_of(rs[1].key), 3)
        settle(200)
    if not stepped or not w.painted:
        pytest.fail(f"Down didn't step to the next row and paint it: {w.report()}")
    assert w.paints_outside_rect(*moved) == [], w.report()
    assert w.builds == 0, w.report()


def test_the_tray_row_menu_opened_again_makes_no_widget(screen):
    """⋯ on a tray row, closed, then ⋯ on another row: the second open makes no widget."""
    seed, win, writer = screen
    rs = _tray_with_two_rows(seed, win)
    tray = tray_of(win)
    first = tray.menu(rs[0].key)
    settle(50)
    first.close()
    settle(50)
    with wc.measure(win, readers=[win.services.library]) as w:
        m = tray.menu(rs[1].key)
        settle(50)
    try:
        assert w.created == 0, w.report()
    finally:
        m.close()
        settle(50)


def test_ctrl_a_in_the_tray_repaints_every_row_and_nothing_outside_the_tray(screen):
    """Ctrl+A in the open tray: every row is picked — each row of the tray is painted afresh over its whole area (its
    pick mark), nothing outside the tray and its shadow, no row of Current drawn, no view built, no widget made."""
    seed, win, writer = screen
    rs = _tray_with_two_rows(seed, win)
    tray = tray_of(win)
    view = tray.view
    lst = win.page_widgets["current"].list
    renders = lst.delegate.renders
    try:
        view.setFocus(Qt.FocusReason.TabFocusReason)
        QApplication.processEvents()
        at = wc.rect_in_window(view.viewport()).topLeft()
        vis = wc.rect_in_window(view.viewport())
        rows = [r.rect().translated(at).intersected(vis) for r in rs]
        with wc.measure(win, readers=[win.services.library]) as w:
            QTest.keyClick(view, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
            wait_until(lambda: len(tray.picks) >= len(rs), 3)
            settle(200)
        assert len(tray.picks) >= len(rs), w.report()
        for rect in rows:
            assert rect.width() * rect.height() > 0, w.report()
            assert w.union_in(rect) == rect.width() * rect.height(), (rect, w.report())
        assert w.paints_outside_rect(_with_shadow(win, tray)) == [], w.report()
        assert lst.delegate.renders == renders, w.report()
        assert w.builds == 0 and w.created == 0, w.report()
    finally:
        tray.clear_picks()
        settle(50)


def test_all_to_finished_takes_every_watched_arrival_off_the_tray_and_draws_no_row_of_current_afresh(screen):
    """*Already watched › ✓ All to Finished*: every watched arrival leaves the tray for Finished (a page not shown) in
    one command — the tray repaints where it stood, the inset's count, the toast and the bar's line; no row of Current
    drawn afresh, nothing of Finished or the rest of the window repainted, one view built. The watched arrivals are
    landed here (two, `_WATCHED`), never taken from what the seed still has."""
    seed, win, writer = screen
    count = win.arrivals_inset.count
    for title, added in _WATCHED:
        item = _arrive(seed, title=title, added=added)
        seed.library.commit(items=[{"id": item, "watched": 1}])
        count += 1
        assert wait_until(lambda: win.arrivals_inset.count == count, 5)
    settle(200)
    open_tray(win)
    settle(200)
    tray = tray_of(win)
    lst = win.page_widgets["current"].list
    fin = win.page_widgets["finished"]
    watched = len(tray.watched())
    assert watched >= 2, watched
    n = len(tray_rows(win))
    ids = sorted(i for a in tray.watched() for i in a.item_ids)
    keys_before = [r.key for r in tray_rows(win)]
    renders = lst.delegate.renders
    area = _with_shadow(win, tray)
    before = len(calls(writer, "place"))
    b0 = win.services.library.builds
    with wc.measure(win, readers=[win.services.library]) as w:
        tray.heads["watched"][2].click()
        assert wait_until(lambda: len(tray_rows(win)) == n - watched and win.services.library.builds > b0
                          and win.moves.tickets == [], 5)
        settle(200)
    toast = wc.rect_in_window(win.toasts.card).adjusted(-48, -48, 48, 48)
    bar = QRect(0, wc.rect_in_window(win.dock).top() - 24, win.width(), win.height())
    tabs = wc.rect_in_window(win.findChild(QWidget, "tabbar"))   # Finished's count: more
    placed = calls(writer, "place")[before:]
    assert len(placed) == 1, w.report()   # one command for all of them
    assert sorted(placed[0][1]) == ids and placed[0][2] == {"where": "finished"}, placed
    assert len(tray_of(win).watched()) == 0, w.report()
    left = [r.key for r in tray_rows(win)]
    assert len(left) == n - watched and set(left) <= set(keys_before), w.report()   # the unwatched rows stay
    assert lst.delegate.renders == renders, w.report()
    assert w.painted_in(fin) == 0, w.report()
    assert w.paints_outside_rect(area, wc.rect_in_window(win.arrivals_inset), toast, bar, tabs) == [], w.report()
    assert w.builds == 1, w.report()
