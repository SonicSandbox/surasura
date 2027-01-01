"""Goal's sheet (W3.2 Q2, `app/qt/goal_sheet.py`; the RUNBOOK §1 *Goal's sheet*; A2 #35–36, #117, G1, G2; n9, n11;
IK-11) and its tiles in the reader's view (`view_rows.goal_tiles`), on the window's seed (Japanese titles: a show in
Goal in two parts — Ep 1–12, then Ep 13–24 — a light novel and a book) through the stand-in store, and where the store's
own answers matter (a move landing, Remove and its Undo) on a real migrated store with the real writer.

What a wrong answer would cost a learner:
  * Goal's bar that opens nothing, or a sheet that stays over the list when they click elsewhere (n9), or that closes
    while they pick from its own ⋯ menu or answer its Remove question (G1);
  * *Move to the top* bringing up all 24 episodes of a show they meant to start, or none, or leaving them hunting the
    list for where it went (G2: the first piece only, the rest stays in Goal, the list scrolls to it);
  * a Goal title finished with no choice about its cards (IK-11), a Remove that can't be undone or that never said how
    many files it takes;
  * a sheet that re-animates or rebuilds its tiles on every view (N9, S19), or moves under Reduced motion.
"""
import os

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import theme
from app.qt import confirm, freeze, goal_sheet, motion, strings, windows
from app.services import view_rows as vr
from tests.fixtures import window_seed
from tests.qt.conftest import wait_until
from tests.qt.test_drag import FakeWriter, mouse, move_global, open_window, release_global, row_point, rows_of
from tests.qt.test_wiring import problems

LEFT = Qt.MouseButton.LeftButton
NONE = Qt.MouseButton.NoButton


class Writer(FakeWriter):
    """The recording writer, with the trash's command the sheet gives (`moves.Writer.remove`)."""

    def remove(self, ids, label=None):
        return self._put("remove", ids, label)


@pytest.fixture
def world(qapp):
    made = []

    def make(language="ja", size=(1280, 900)):
        seed = window_seed.build(language=language)
        writer = Writer(seed.library)
        win, services = open_window(qapp, seed, writer, size)
        made.append((win, services))
        return seed, win, writer
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


def bar_point(win):
    return win.dock.bar_rect().center().toPoint()


def open_sheet(win):
    QTest.mouseClick(win.dock, LEFT, pos=bar_point(win))
    sheet = win.goal_sheet
    assert wait_until(sheet.isVisible, 2)
    return sheet


def calls(writer, op=None):
    return [c for c in writer.calls if op is None or c[0] == op]


def tile_of(sheet, title):
    return next(t for t in sheet.order if t.work.title == title)


def goal_view(win):
    return win.page_widgets["current"].view_model.goal


def two_part(win):
    """The seed's Goal show in two parts (Ep 1–12, Ep 13–24)."""
    return next(w for w in goal_view(win).works if len(w.pieces) == 2)


def settle(ms=40):
    """A window (nothing may change in it) or a settle no state marks: the one fixed pause here."""
    QTest.qWait(ms)
    QApplication.processEvents()


# --- the tiles in the reader's view (pure) ------------------------------------------------------------------------ #
def _goal_items(seed):
    items = {r["id"]: r for r in seed.items}
    return items, {w["id"]: w for w in seed.works}


def test_goals_tiles_are_one_per_title_in_goals_order_and_a_title_in_two_parts_keeps_both_parts_in_order():
    """A title split in Goal is one tile (the mock: tiles grouped by work), its count over all its files, its pieces
    in Goal's order — the first is what *Move to the top* brings up."""
    seed = window_seed.build()
    items, works = _goal_items(seed)
    goal = vr.build(items, works, {}).goal
    titles = [w.title for w in goal.works]
    assert len(titles) == 3 == goal.titles
    show = goal.works[0]
    assert [p.line for p in show.pieces] == ["Ep 1–12", "Ep 13–24"]
    assert show.line == "24 episodes" and show.n_files == 24 and len(show.item_ids) == 24
    assert [w.line for w in goal.works[1:]] == ["4 parts", "6 parts"]
    goal_ids = [r["id"] for r in sorted((r for r in seed.items if r["tier"] == "goal"), key=lambda r: r["ord"])]
    assert show.pieces[0].item_ids == tuple(goal_ids[:12])           # Goal's first twelve: the show's first part
    assert show.folder.startswith("GoalContent/") and show.source == "disk"


def test_chinese_goal_tiles_read_the_same_way():
    seed = window_seed.build(language="zh")
    items, works = _goal_items(seed)
    goal = vr.build(items, works, {}, language="zh").goal
    assert [len(w.pieces) for w in goal.works] == [2, 1, 1]
    assert all(any("一" <= ch <= "鿿" for ch in w.title) for w in goal.works)


def test_an_empty_goal_has_no_tiles():
    seed = window_seed.build()
    items, works = _goal_items(seed)
    items = {k: v for k, v in items.items() if v["tier"] != "goal"}
    goal = vr.build(items, works, {}).goal
    assert goal.works == () and goal.line == "Goal is empty"


def test_an_unchanged_goal_gives_back_the_same_tiles_and_a_renamed_title_only_its_own():
    """S19: the reader's cache hands back the same Goal (nothing repaints); a title renamed rebuilds its own tile and
    hands back the others as the same objects — equal to a build with no cache."""
    seed = window_seed.build()
    items, works = _goal_items(seed)
    tiers = vr._by_tier(items)
    cache = vr.RowCache()

    def view(changed_works=()):
        return vr.build(items, works, {}, numbers=(1, {}), cards={1: 0}, cache=cache, tiers=tiers, changed=[],
                        changed_works=list(changed_works))
    view()
    first = view()
    assert view().goal is first.goal
    renamed = first.goal.works[1]
    works[renamed.work_id] = dict(works[renamed.work_id], title="微睡みの魔導書と最後の弟子 新装版")
    again = view(changed_works=[renamed.work_id])
    assert again.goal is not first.goal
    assert again.goal.works[1].title == "微睡みの魔導書と最後の弟子 新装版"
    assert again.goal.works[0] is first.goal.works[0] and again.goal.works[2] is first.goal.works[2]
    assert again.goal == vr.build(items, works, {}, numbers=(1, {}), cards={1: 0}, tiers=tiers).goal


def test_the_first_screens_cache_keeps_the_strip_but_never_the_tiles():
    seed = window_seed.build()
    items, works = _goal_items(seed)
    view = vr.build(items, works, {})
    cached = vr.from_cache(vr.to_cache(view))
    assert cached.goal.works == () and len(vr.to_cache(view)["goal"]) == 5
    strip = (cached.goal.titles, cached.goal.files, tuple(cached.goal.covers), cached.goal.line)
    assert strip == (view.goal.titles, view.goal.files, view.goal.covers, view.goal.line)


def test_menu_entries_leave_finished_out_for_hatos_mix_and_disable_the_moves_on_a_store_that_cant_be_saved():
    """Current's ⋯ rules (W3.1a): hato's mix never finishes; E4: the moves greyed with the reason, the folder kept."""
    piece = vr.GoalPiece((1, 2), "Ep 1–2")
    work = vr.GoalWork("w1", 1, "星降る街の小さな工房", "星降る街の小さな工房", "anime", "hato", 2, "2 episodes",
                       (piece,), (1, 2), "HighPriority/Hato/星降る街の小さな工房", "", "")
    names = [e[0] for e in goal_sheet.menu_entries(work, True)]
    assert names == ["top", "soon", "folder", "remove"]
    shut = goal_sheet.menu_entries(work._replace(source="disk"), False, "why")
    assert [(n, ok) for n, _l, _t, ok in shut] == [("top", False), ("soon", False), ("finished", False),
                                                    ("folder", True), ("remove", False)]
    assert all(t == "why" for n, _l, t, ok in shut if not ok)


# --- opening and closing ------------------------------------------------------------------------------------------ #
def test_a_click_on_goals_bar_opens_the_sheet_over_the_bottom_62_percent_of_the_column_with_its_tiles(world):
    seed, win, writer = world()
    sheet = win.goal_sheet
    assert not sheet.isVisible() and sheet.order == []                  # nothing made before the hand asks
    open_sheet(win)
    lst = win.page_widgets["current"].list
    g = sheet.geometry()
    assert g.bottom() + 1 == win.dock.geometry().top()
    assert abs(g.height() - 0.62 * (win.dock.geometry().top() - lst.geometry().top())) <= 1
    assert g.left() == lst.geometry().left() and g.width() == lst.geometry().width()
    assert [t.work.title for t in sheet.order] == [w.title for w in goal_view(win).works]
    assert all(t.isVisible() and t.toolTip() for t in sheet.order)
    assert sheet.opens == 1 and calls(writer) == []


def test_the_bar_clicked_again_closes_it_and_a_press_dragged_off_the_bar_opens_nothing(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    QTest.mouseClick(win.dock, LEFT, pos=bar_point(win))
    assert not sheet.isVisible()
    at = bar_point(win)
    mouse(win.dock, QEvent.Type.MouseButtonPress, at)
    mouse(win.dock, QEvent.Type.MouseButtonRelease, at + QPoint(30, 0), LEFT, NONE)
    assert not sheet.isVisible()


def test_G1_a_click_outside_closes_it_but_the_sheet_its_menu_and_the_remove_question_dont(world, monkeypatch):
    seed, win, writer = world()
    sheet = open_sheet(win)
    QTest.mouseClick(sheet, LEFT, pos=QPoint(sheet.width() - 80, sheet.height() - 10))      # the sheet itself
    assert sheet.isVisible()
    opened = []
    from app.qt import screens
    monkeypatch.setattr(screens, "open_with_system", opened.append)    # (a folder: the system's opener, a worker)
    tile = sheet.order[0]
    menu = sheet.menu(tile)
    assert wait_until(menu.isVisible, 2)
    act = next(a for a in menu.actions() if a.text() == strings.GOAL_MENU_ITEMS["folder"][0])
    QTest.mouseClick(menu, LEFT, pos=menu.actionGeometry(act).center())                      # its ⋯ menu
    assert wait_until(lambda: opened, 5) and sheet.isVisible()                    # (opened on a worker, round 8)
    sheet.picks = set(list(sheet.tiles)[:2])          # (FRICTION-WINDOW L8: one tile asks nothing; many picks still ask)
    card = sheet.send_picks("remove")
    QTest.mouseClick(card.scrim, LEFT, pos=QPoint(5, 5))                                       # the question's room: No
    assert card.answer is False and sheet.isVisible() and calls(writer, "remove") == []
    QTest.mouseClick(win.header, LEFT, pos=QPoint(win.header.width() // 2, 10))               # elsewhere: closed
    assert not sheet.isVisible()


@pytest.mark.parametrize("how", ["esc", "back", "close", "tab"])
def test_esc_back_its_close_button_and_leaving_current_close_it(world, how):
    seed, win, writer = world()
    sheet = open_sheet(win)
    if how == "esc":
        QTest.keyClick(sheet, Qt.Key.Key_Escape)
    elif how == "back":
        QTest.mouseClick(sheet, Qt.MouseButton.BackButton, pos=QPoint(20, 20))
    elif how == "close":
        sheet.close_button.click()
    else:
        win.show_tab("finished")
        win.show_tab("current")                                       # back on Current: it stays closed
    assert not sheet.isVisible()
    assert win.isVisible()                                            # the main window is never closed


def test_every_control_on_the_sheet_and_its_menu_is_wired_tipped_and_named(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    sheet.menu(sheet.order[0]).close()
    found, n = problems(win)
    assert found == [] and n > 0
    for t in sheet.order:
        assert t.more.toolTip().startswith(t.more.accessibleName())


def test_tab_goes_round_the_tiles_and_close_and_enter_opens_a_tiles_menu(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    seen = []
    for _ in range(len(sheet.order) + 1):
        sheet.focusNextPrevChild(True)
        seen.append(QApplication.focusWidget())
    assert seen == list(sheet.order) + [sheet.close_button]
    sheet.focusNextPrevChild(True)
    assert QApplication.focusWidget() is sheet.order[0]                # round, never out of the sheet
    QTest.keyClick(sheet.order[0], Qt.Key.Key_Return)
    assert sheet.last_menu is not None and wait_until(sheet.last_menu.isVisible, 2)
    assert [a.text() for a in sheet.last_menu.actions() if a.text()] == \
        [strings.GOAL_MENU_ITEMS[k][0] for k in ("top", "soon", "finished")] + [strings.ITEM_MENU["cover"][0]] +         [strings.GOAL_MENU_ITEMS[k][0] for k in ("folder", "remove")]          # W3.2 L3: *Change cover…* (a submenu)
    sheet.last_menu.close()


# --- G2: the first piece up, the rest stays ----------------------------------------------------------------------- #
@pytest.mark.parametrize("where", ["top", "soon"])
def test_G2_move_up_closes_the_sheet_moves_the_first_piece_keeps_the_rest_in_goal_and_scrolls_to_it(world, where):
    seed, win, writer = world()
    sheet = open_sheet(win)
    show = two_part(win)
    hero = rows_of(win)[0]
    sheet.pick(show, where)
    assert not sheet.isVisible()
    op = calls(writer, "move")[0]
    assert op[1] == list(show.pieces[0].item_ids)                     # Ep 1–12 only
    if where == "top":
        assert op[2]["tier"] == hero.tier and op[2]["before_id"] == hero.episodes[0].id
        assert win.toasts.card.base == strings.GOAL_UP.format(title=show.title, first="Ep 1–12", n=1)
    else:
        assert op[2]["tier"] == "soon" and op[2]["before_id"] is None and op[2]["after_id"] is None
        assert "→ Soon" in win.toasts.card.base and "the rest stays in Goal" in win.toasts.card.base
    first = show.pieces[0].item_ids[0]
    assert wait_until(lambda: sheet.washed is not None, 5)
    row = next(r for r in rows_of(win) if any(e.id == first for e in r.episodes))
    assert sheet.washed == row.key and row.tier == ("now" if where == "top" else "soon")
    if where == "top":
        assert rows_of(win)[0].key == row.key
    lst = win.page_widgets["current"].list
    at = next(i for i, e in enumerate(lst.model().entries) if getattr(e[1], "key", None) == row.key)
    assert lst.viewport().rect().intersects(lst.visualRect(lst.model().index(at, 0)))     # scrolled into view
    rest = next(w for w in goal_view(win).works if w.key == show.key)
    assert [p.line for p in rest.pieces] == ["Ep 13–24"]              # the rest stays in Goal


def test_B2_1_move_to_soon_lands_after_a_show_the_soon_line_runs_through(world):
    """IK2-1: Goal's *Move to Soon* takes Current's ⋯ *Soon* rule (`drag.soon_slot`): with the store's Soon line inside
    NOW's last show (P-LF-16), the piece lands after that show's last file — never at Soon's very top, between the
    show's NOW and Soon files (the show split again)."""
    seed, win, writer = world()
    rs = rows_of(win)
    at = next(i for i, r in enumerate(rs) if r.tier == "soon") - 1
    show = rs[at]
    top_of_soon = min(r["ord"] for r in seed.library.items() if r["tier"] == "soon")
    seed.library.commit(items=[{"id": show.episodes[-1].id, "tier": "soon", "ord": top_of_soon - 1024}], order=True)
    assert wait_until(lambda: rows_of(win)[at].soon_from is not None, 5)
    settle()                                                           # settle: the new rows laid out before the click
    sheet = open_sheet(win)
    work = two_part(win)
    sheet.pick(work, "soon")
    op = calls(writer, "move")[0]
    assert op[1] == list(work.pieces[0].item_ids) and op[2]["tier"] == "soon"
    assert op[2]["before_id"] is None and op[2]["after_id"] == show.episodes[-1].id
    first = work.pieces[0].item_ids[0]
    assert wait_until(lambda: any(e.id == first for r in rows_of(win) for e in r.episodes), 5)
    rs = rows_of(win)
    place = next(i for i, r in enumerate(rs) if any(e.id == first for e in r.episodes))
    assert rs[place - 1].key == show.key and rs[place - 1].soon_from is not None     # the show still one row


@pytest.mark.parametrize("joined", [True, False])
def test_up_next_saved_in_its_shows_episode_order_says_so_never_number_one(world, joined, monkeypatch):
    """(Kura-EO 3.0.16; train 40's intent keeper) *Up next* of a title whose show is in Current: the store may put it in
    the show's episode order (`Change.show_order`), not first — once saved its toast says it is in Current with its
    show, never "#1". Saved where asked, "#1" as before."""
    seed, win, writer = world()
    land = writer._land

    def landed(change, label):
        change.show_order = joined                   # (the store's answer, as `Store.move` gives it)
        land(change, label)
    monkeypatch.setattr(writer, "_land", landed)
    sheet = open_sheet(win)
    show = two_part(win)
    sheet.pick(show, "top")
    want = strings.GOAL_UP_SHOW.format(title=show.title, first="Ep 1–12") if joined else \
        strings.GOAL_UP.format(title=show.title, first="Ep 1–12", n=1)
    assert wait_until(lambda: win.toasts.card.base == want, 3), win.toasts.card.base


@pytest.mark.parametrize("joined", [True, False])
def test_move_to_soon_saved_in_its_shows_episode_order_says_so_never_its_number(world, joined, monkeypatch):
    """(Kura-SO; train 44's intent keeper, note 3) Goal's *Move to Soon* says "#n" as it goes; the store may put it in
    its show's episode order in Soon instead (`Change.show_order`) — once saved, its toast says it went to Soon with
    its show. Saved where asked, "#n" as before."""
    seed, win, writer = world()
    land = writer._land

    def landed(change, label):
        change.show_order = joined                   # (the store's answer, as `Store.move` gives it)
        land(change, label)
    monkeypatch.setattr(writer, "_land", landed)
    sheet = open_sheet(win)
    show = two_part(win)
    sheet.pick(show, "soon")
    shown = strings.GOAL_SOON_SHOW.format(title=show.title, first="Ep 1–12")
    if joined:
        assert wait_until(lambda: win.toasts.card.base == shown, 3), win.toasts.card.base
    else:
        settle(300)                                                    # window: no show's toast
        assert win.toasts.card.base != shown and "#" in win.toasts.card.base


def test_up_next_saved_in_its_shows_order_keeps_the_new_words_on_its_ticket(world, monkeypatch):
    """(Kura-EO 3.0.16, mutants) The words that follow the save stay with the press itself (its ticket), not only on
    the toast showing now: the toast shown again and the Undo's own ticket read them there."""
    seed, win, writer = world()
    land = writer._land

    def landed(change, label):
        change.show_order = True                     # (the store's answer, as `Store.move` gives it)
        land(change, label)
    monkeypatch.setattr(writer, "_land", landed)
    sheet = open_sheet(win)
    show = two_part(win)
    sheet.pick(show, "top")
    want = strings.GOAL_UP_SHOW.format(title=show.title, first="Ep 1–12")
    assert wait_until(lambda: win.toasts.card.base == want, 3), win.toasts.card.base
    assert win.moves.toasted.text == want


def test_a_one_part_title_moves_whole_and_its_toast_says_so(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    novel = goal_view(win).works[1]
    sheet.pick(novel, "top")
    assert calls(writer, "move")[0][1] == list(novel.item_ids)
    assert win.toasts.card.base == strings.GOAL_UP_ALL.format(title=novel.title, n=1)


def test_IK11_move_to_finished_takes_the_whole_title_and_offers_leave_its_cards_out(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    show = two_part(win)
    sheet.pick(show, "finished")
    op = calls(writer, "set_tier")[0]
    assert op[1] == list(show.item_ids) and op[2]["tier"] == "graduated"

    def labels():
        return [b.text() for b in win.toasts.card.buttons if b.isVisible()]
    assert wait_until(lambda: labels() == [strings.TOAST_UNDO, strings.DRAG_TAKE_OUT], 5), labels()   # L5: no Keep
    next(b for b in win.toasts.card.buttons if b.text() == strings.DRAG_TAKE_OUT).click()
    assert wait_until(lambda: calls(writer, "finish"), 5)
    assert calls(writer, "finish")[0][2]["keep_cards"] is False


def test_open_its_folder_opens_the_titles_folder_in_the_data_folder(world, monkeypatch):
    seed, win, writer = world()
    sheet = open_sheet(win)
    opened = []
    from app.qt import screens
    monkeypatch.setattr(screens, "open_with_system", opened.append)
    show = two_part(win)
    from app import path_utils
    from app.services import own_folder
    base = path_utils.get_data_path("ja")
    os.makedirs(os.path.join(base, *show.folder.split("/")), exist_ok=True)
    sheet.pick(show, "folder")
    assert wait_until(lambda: opened, 5)                                           # (on a worker, round 8 row 45)
    assert opened[0].endswith(os.path.join("GoalContent", show.title))   # no original (a stand-in's): its copy's
    assert opened[0] == own_folder.library_side(base, (), (show.folder,))
    def refused(path):
        raise OSError("The system cannot find the file specified")
    monkeypatch.setattr(screens, "open_with_system", refused)
    assert wait_until(lambda: not win.presses.any_live(), 5)                      # (the first press ended)
    sheet.pick(show, "folder")
    assert wait_until(lambda: win.bar_line.full() == strings.GOAL_FOLDER_FAILED.format(title=show.title), 5)
    assert calls(writer) == []


def test_L8_one_tiles_remove_asks_nothing_then_trashes_every_file_and_its_toast_undoes_it(world):
    """FRICTION-WINDOW L8 (as Current's one title): *Remove…* on one tile is one press — every file of it to the trash,
    the toast naming the count, its Undo."""
    seed, win, writer = world()
    sheet = open_sheet(win)
    book = goal_view(win).works[2]
    sheet.pick(book, "remove")
    assert sheet.question is None and not win.findChildren(confirm.Confirm)
    op = calls(writer, "remove")[0]
    assert op[1] == list(book.item_ids)
    assert win.toasts.card.base == strings.GOAL_REMOVED.format(title=book.title, n=6)
    assert wait_until(lambda: writer.saved, 5)
    undo = win.toasts.card.buttons[0]
    assert wait_until(lambda: undo.isVisible() and undo.isEnabled(), 5)
    undo.click()                                                       # Undo
    assert wait_until(lambda: calls(writer, "undo"), 5)
    assert calls(writer, "undo")[0][2]["change"].op == "remove"


def test_a_store_that_cant_be_saved_refuses_every_move_and_says_why(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    writer.writable = False
    show = two_part(win)
    menu = sheet.menu(sheet.order[0])
    assert [a.isEnabled() for a in menu.actions() if a.text()] == [False, False, False, False, True, False]   # L3: cover
    menu.close()
    for name in ("top", "soon", "finished", "remove"):
        sheet.pick(show, name)
    assert calls(writer) == [] and win.bar_line.full().startswith(strings.DRAG_REFUSED.split("{")[0])


# --- A2 #35–36, #117: a tile dragged into Current ----------------------------------------------------------------- #
def test_a_tile_dragged_up_lifts_its_first_piece_closes_the_sheet_and_lands_where_dropped(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    show = two_part(win)
    tile = tile_of(sheet, show.title)
    at = QPoint(30, 30)
    mouse(tile, QEvent.Type.MouseButtonPress, at)
    mouse(tile, QEvent.Type.MouseMove, at + QPoint(0, theme.MOTION["drag-start-px"]), NONE, LEFT)
    assert not sheet.isVisible()
    assert win.moves.running is not None and win.moves.running.ids == list(show.pieces[0].item_ids)
    assert win.dock.wells == ("soon", "finished")                     # from Goal: no Goal well
    rs = rows_of(win)
    target = row_point(win, 2)
    move_global(win, target)
    release_global(win, target)
    op = calls(writer, "move")[0]
    assert op[1] == list(show.pieces[0].item_ids) and op[2]["after_id"] == rs[1].episodes[-1].id


def test_a_press_that_travels_less_than_6_px_lifts_nothing(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    tile = sheet.order[0]
    mouse(tile, QEvent.Type.MouseButtonPress, QPoint(30, 30))
    mouse(tile, QEvent.Type.MouseMove, QPoint(32, 32), NONE, LEFT)
    mouse(tile, QEvent.Type.MouseButtonRelease, QPoint(32, 32), LEFT, NONE)
    assert sheet.isVisible() and win.moves.running is None and calls(writer) == []


# --- N9 / S19 and the motion ------------------------------------------------------------------------------------ #
def test_N9_a_view_with_goal_unchanged_changes_no_tile_and_never_reanimates_the_sheet(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    goal = sheet.goal
    builds, sets = sheet.builds, [t.sets for t in sheet.order]
    hero = rows_of(win)[0]
    page = win.page_widgets["current"]
    before = page.view_model
    seed.library.commit(items=[{"id": hero.episodes[-1].id, "watched": 1}])           # an outside change in Current
    assert wait_until(lambda: page.view_model is not before, 5)
    settle()                                                           # window: no tile changes, no rise
    assert sheet.goal is goal and sheet.builds == builds and [t.sets for t in sheet.order] == sets
    assert sheet.opens == 1 and not sheet.rising() and sheet.isVisible()
    assert sheet.set_goal(page.view_model.goal) is False


def test_a_goal_change_while_open_updates_its_tiles_in_place_without_rising_again(world):
    seed, win, writer = world()
    sheet = open_sheet(win)
    keep = sheet.order[0]
    book = goal_view(win).works[2]
    seed.library.commit(items=[{"id": i, "tier": "graduated", "graduated_at": "2026-10-15T10:00:00Z"}
                               for i in book.item_ids], order=True)
    assert wait_until(lambda: len(sheet.order) == 2, 5)
    assert sheet.order[0] is keep and sheet.opens == 1 and sheet.offset == 0


@pytest.mark.parametrize("title", ["風の便り", "风中的信"])
def test_a_refresh_looks_each_tile_up_once_and_drops_only_the_titles_gone(world, title):
    # SOONER-START-2: the set of titles was made again for every tile (90 ms at 2,000 titles). Counted: each title's
    # key is hashed a fixed number of times a refresh, however many tiles there are
    class Key(str):
        hashed = 0

        def __hash__(self):
            Key.hashed += 1
            return super().__hash__()
    _seed, win, _writer = world()
    sheet = open_sheet(win)
    goal, work = sheet.goal, goal_view(win).works[0]
    works = tuple(work._replace(key=Key(f"{work.key}-{n}"), title=f"{title} {n}") for n in range(60))
    sheet.set_goal(goal._replace(works=works))
    sheet.picks = {works[0].key, works[5].key}
    Key.hashed = 0
    sheet.set_goal(goal._replace(works=works[:5] + works[:4:-1][:-1]))           # one gone, the rest turned round
    assert [t.work.key for t in sheet.order] == [w.key for w in works[:5] + works[:4:-1][:-1]]
    assert sheet.picks == {works[0].key} and len(sheet.tiles) == 59
    assert Key.hashed < 60 * 12, Key.hashed                                      # (a set a tile: over 3,600)
    sheet.set_goal(goal._replace(works=()))
    assert sheet.order == [] and not sheet.tiles and not sheet.picks


def test_reduced_motion_puts_the_sheet_in_place_at_once(world):
    seed, win, writer = world()
    freeze.set_frozen(False)
    mode = motion.clock().mode
    was = mode.setting
    mode.set_setting("reduced")
    try:
        sheet = open_sheet(win)
        assert sheet.offset == 0 and not sheet.rising() and sheet.geometry() == sheet.rest_rect()
    finally:
        mode.set_setting(was)


def test_with_motion_it_rises_on_its_spring_from_below_and_never_past_its_place(world):
    seed, win, writer = world()
    freeze.set_frozen(False)
    mode = motion.clock().mode
    was = mode.setting
    mode.set_setting("full")
    clock = motion.clock()
    clock.use_test_time()
    try:
        sheet = win.goal_sheet
        sheet.open()
        assert sheet.isVisible() and sheet.offset == theme.MOTION["buckets-rise"]
        seen = []
        for _ in range(40):
            clock.advance(16)
            seen.append(sheet.offset)
        assert seen[0] < theme.MOTION["buckets-rise"] and min(seen) >= 0 and seen[-1] == 0
        assert sheet.geometry() == sheet.rest_rect()
        sheet.set_goal(goal_view(win)._replace(line="3 titles · 34 files"))            # a refresh: never again
        assert not sheet.rising() and sheet.opens == 1
    finally:
        clock.use_real_time()
        mode.set_setting(was)


# ================================================================================================================== #
# The real store: the writer and the reader on one opener
# ================================================================================================================== #
from tests.qt.test_drag import real  # noqa: E402,F401,F811  (the fixture)


def _open_real(win):
    assert wait_until(lambda: goal_view(win) is not None and goal_view(win).works, 10)
    return open_sheet(win)


def test_real_store_move_to_the_top_lands_its_first_piece_at_the_top_and_leaves_the_rest_in_goal(real):
    store, win, writer = real()
    sheet = _open_real(win)
    tile = goal_view(win).works[0]
    others = [i for w in goal_view(win).works[1:] for i in w.item_ids]
    sheet.pick(tile, "top")
    ids = list(tile.pieces[0].item_ids)
    assert wait_until(lambda: writer.pending() == 0 and all(store.item(i)["tier"] == "now" for i in ids), 10)
    assert store.ids("now")[:len(ids)] == ids
    assert all(store.item(i)["tier"] == "goal" for i in others)
    assert wait_until(lambda: sheet.washed is not None, 5)


def test_real_store_remove_sends_the_files_to_the_trash_and_undo_brings_them_back(real):
    store, win, writer = real()
    sheet = _open_real(win)
    tile = goal_view(win).works[-1]
    ids = list(tile.item_ids)
    paths = [os.path.join(store.data_dir, *store.item(i)["rel_path"].split("/")) for i in ids]
    assert all(os.path.exists(p) for p in paths)
    sheet.pick(tile, "remove")                                          # one press (L8)
    assert wait_until(lambda: writer.pending() == 0 and not any(os.path.exists(p) for p in paths), 10)
    assert not [i for i in store.ids("goal") if i in ids]
    assert wait_until(lambda: writer.can_undo() and not win.moves.tickets, 5)
    win.toasts.card.buttons[0].click()                                  # Undo
    assert wait_until(lambda: all(os.path.exists(p) for p in paths), 10)
    rels = {store_rel(store, p) for p in paths}
    assert wait_until(lambda: len([i for i in store.ids("goal") if store.item(i)["rel_path"] in rels]) == len(ids), 10)


def store_rel(store, path):
    return os.path.relpath(path, store.data_dir).replace(os.sep, "/")


from tests.qt.conftest import own_folder_answers as _own_folder_answers  # noqa: E402 (a7)


def test_open_its_folder_opens_the_titles_own_folder(world, monkeypatch, tmp_path):
    """a7 (DIAGNOSIS 7): a Goal tile's *Open folder* opens where the title is kept (`own_folder`: its items, its
    folder in the library as the last resort)."""
    seed, win, writer = world()
    sheet = open_sheet(win)
    opened = []
    from app.qt import screens
    monkeypatch.setattr(screens, "open_with_system", opened.append)
    show = two_part(win)
    there, asked = _own_folder_answers(monkeypatch, tmp_path, show.title)
    sheet.pick(show, "folder")
    assert wait_until(lambda: opened == [there], 5)
    assert asked == [(tuple(show.item_ids), (), (show.folder,))] and calls(writer) == []


def test_open_folder_says_when_the_titles_own_folder_is_gone(world, monkeypatch, tmp_path):
    """Choice 24 (Sonic, 2026-11-09): the drive the title came from unplugged, Surasura's copy opens — and one line
    says so."""
    seed, win, writer = world()
    sheet = open_sheet(win)
    opened = []
    from app.qt import screens
    monkeypatch.setattr(screens, "open_with_system", opened.append)
    show = two_part(win)
    there, _asked = _own_folder_answers(monkeypatch, tmp_path, show.title, how="copy")
    sheet.pick(show, "folder")
    assert wait_until(lambda: opened == [there], 5)
    assert wait_until(lambda: win.bar_line.full() == strings.FOLDER_GONE["copy"], 3) and calls(writer) == []


def test_B4_a_goal_removes_toast_carries_the_removed_door(world):
    """Kantan-B4: the Goal sheet's Remove toast names Removed and carries its door too."""
    from app.qt import removed, windows
    seed, win, writer = world()
    sheet = open_sheet(win)
    book = goal_view(win).works[2]
    sheet.pick(book, "remove")                                          # one press (L8)
    card = win.toasts.card
    assert card.base == strings.GOAL_REMOVED.format(title=book.title, n=6) and "in Removed" in card.base
    door = next(b for b in card.buttons if b.isVisibleTo(card) and b.text() == strings.REMOVED_TOAST_OPEN)
    door.click()
    assert wait_until(lambda: windows.opened(win, removed.WINDOW) is not None, 5)
    windows.opened(win, removed.WINDOW).close()
