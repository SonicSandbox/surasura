"""The drag in the window, the wells, Undo, Done and the finish toast (W3.1a §2, `app/qt/drag.py`; A2 #9–#21, 06 E4–E6,
E21; the intent keeper's B1, S3, L4, L5, L7; the adversary's AD-5, AD-7, AD-14), on the window's seed (Japanese titles)
through the stand-in store — and, where the store's own answers matter (a busy store, an Undo after an outside change,
the numbers at the drop, the Finished toast's choice, files from Explorer, the quit), on a real migrated store with the
real writer and numbers.

What a wrong answer would cost a learner:
  * a drag begun on a stone marking that episode watched, or one begun on a row opening it (B1);
  * a row dropped somewhere else than where the hand left it, or flashing back to its old place before the store
    catches up (04 §4.5's optimistic move);
  * a drop on Finished that can't be undone, a Finished choice greyed out, a split's first part or hato's mix finished
    by accident (the well must stay unlit);
  * a drag on a library that can't be saved accepted, then lost (E4), a move lost while the store is busy (E5), a row
    jumping under the hand because a sync landed (E6), an Undo that erases work done since (E21);
  * the numbers on the moved rows lagging the drop (RP-6: 50 ms);
  * every row repainted on a drop or a hover (S19).
"""
import os
import threading
import time
from collections import namedtuple
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, QMimeData, QObject, QPoint, QPointF, Qt, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QKeyEvent, QMouseEvent, QRegion
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QToolButton

from app import theme
from app.qt import drag, frame, freeze, motion, rows, shell, stones, strings
from app.services import library_reader
from app.services import moves as moves_module
from tests.fixtures import window_seed
from tests.qt.conftest import wait_until

LEFT = Qt.MouseButton.LeftButton
NONE = Qt.MouseButton.NoButton


# --- a writer that records (the seed's stand-in store takes no writes) --------------------------------------------- #
class Change:
    def __init__(self, op, ids, **kw):
        self.op, self.ids, self.kw = op, list(ids), kw
        self.kind = op
        if op == "stop_source":                       # (as the store's: the folder it stopped, K9's Undo reads it)
            self.roots = [(kw["root"], "source", "source-off")]


class FakeWriter:
    """The writer's API as the window calls it (`moves.Writer`): every command recorded, saved at once (its callbacks on
    a thread of their own, as the real one's) — and, with `apply`, written into the stand-in library, so the reader's
    next view holds it."""

    def __init__(self, library=None, apply=True):
        self.library, self.apply = library, apply
        self.calls = []
        self.writable = True
        self.why = "busy"
        self.words = strings.MOVE_WORDS
        self.numbers = None
        self.held = 0
        self.undone = []
        self.saved = []
        self.stuck = False                            # a busy store: commands wait (pending) until `free()`
        self.nothing = set()                          # ops that land as nothing to change (the store's None)
        self._waiting = []
        self.on_saved = self.on_saving = self.on_reread = self.on_note = self.on_undone = None
        self.started = self.replayed = 0
        self.finished = []

    # the window's side
    def start(self):
        self.started += 1
        return self

    def replay(self):
        self.replayed += 1
        return self.writable

    def can_write(self):
        return self.writable

    def reason(self):
        return None if self.writable else self.why

    def hold(self):
        self.held += 1

    def release(self):
        self.held -= 1

    def pending(self):
        return len(self._waiting)

    def can_undo(self):
        return bool(self.saved)

    def finish(self, deadline):
        self.finished.append(deadline)
        return True

    def _put(self, op, ids, label, **kw):
        if not self.writable:
            return None
        self.calls.append((op, list(ids), kw))
        change = Change(op, ids, **kw)
        if self.stuck:
            self._waiting.append((change, label))
        else:
            self._land(change, label)
        return len(self.calls)

    def free(self):
        self.stuck = False
        waiting, self._waiting = self._waiting, []
        for change, label in waiting:
            self._land(change, label)

    def _land(self, change, label):
        if change.op in self.nothing:
            threading.Thread(target=self.on_reread, daemon=True).start()
            return
        if self.apply and self.library is not None:
            self._write(change)
        self.saved.append(change)
        threading.Thread(target=self.on_saved, args=(change, label), daemon=True).start()

    def move(self, ids, tier, before_id=None, after_id=None, near=(), label=None, end=False, exact=False):
        return self._put("move", ids, label, tier=tier, before_id=before_id, after_id=after_id, near=list(near),
                         end=end, **({"exact": True} if exact else {}))

    def nudge(self, ids, direction, label=None):
        return self._put("nudge", ids, label, direction=direction)

    def set_tier(self, ids, tier, label=None):
        return self._put("set_tier", ids, label, tier=tier)

    def set_finished(self, ids, keep_cards=True, label=None, **kw):
        return self._put("finish", ids, label, keep_cards=keep_cards, **kw)

    def set_watched(self, ids, on=True, label=None):
        return self._put("set_watched", ids, label, on=on)

    def join(self, piece_ids, label=None, ahead=False, how="parts", titles=False):      # L6.3: recorded, not applied
        return self._put("join", [], label, piece_ids=list(piece_ids), ahead=ahead, how=how)

    def insert_at(self, paths, tier, before_id=None, after_id=None, near=(), label=None):
        return self._put("insert_at", [], label, files=list(paths), tier=tier, before_id=before_id, after_id=after_id,
                         near=list(near))

    def stop_reading(self, root_id, label=None, language=None):
        return self._put("stop_source", [], label, root=root_id, language=language)

    def undo(self, change=None, label=None):
        self.calls.append(("undo", [], {"change": change}))
        self.undone.append(change)
        threading.Thread(target=self.on_undone, args=(change, label), daemon=True).start()
        return len(self.calls)

    # the stand-in library, written as the store would
    def _write(self, change):
        lib, kw = self.library, change.kw
        items = {r["id"]: r for r in lib.items()}
        if change.op == "move":
            tier = kw["tier"]
            rest = sorted((r for r in items.values() if r["tier"] == tier and r["id"] not in change.ids),
                          key=lambda r: (r["ord"], r["id"]))
            anchor = kw["after_id"] if kw.get("end") is False or kw.get("end") is None else None
            if kw.get("end"):
                lo, hi = (rest[-1]["ord"] if rest else 0.0), (rest[-1]["ord"] if rest else 0.0) + 1024
            elif kw["before_id"] is not None:
                a = next(i for i, r in enumerate(rest) if r["id"] == kw["before_id"])
                hi = rest[a]["ord"]
                lo = rest[a - 1]["ord"] if a > 0 else hi - 1024
            elif anchor is not None:
                a = next(i for i, r in enumerate(rest) if r["id"] == anchor)
                lo = rest[a]["ord"]
                hi = rest[a + 1]["ord"] if a + 1 < len(rest) else lo + 1024
            else:
                hi = rest[0]["ord"] if rest else 1024.0
                lo = hi - 1024
            step = (hi - lo) / (len(change.ids) + 1)
            lib.commit(items=[{"id": i, "tier": tier, "ord": lo + step * (k + 1)} for k, i in enumerate(change.ids)],
                       order=True)
        elif change.op == "set_tier":
            lib.commit(items=[{"id": i, "tier": kw["tier"], "graduated_at": "2026-10-15T10:00:00Z"}
                              for i in change.ids], order=True)
        elif change.op == "set_watched":
            lib.commit(items=[{"id": i, "watched": 1 if kw["on"] else 0} for i in change.ids])


def open_window(qapp, seed, writer, size=(1280, 900), hint_seen=True, coalesce=False):
    reader = library_reader.LibraryReader(seed.opener, language=seed.language, numbers=seed.numbers,
                                          mining=seed.mining, poll=0.02, coalesce=coalesce)
    services = shell.Services(library=reader, writer=writer)
    if hint_seen:           # W-1: the first mark's one-time hint already seen here — the Done's own toasts are tested
        services.settings.set({"hints_seen": [hint_of(seed)]})
    win = shell.open_window(qapp, services)
    win.resize(*size)
    win.move(40, 30)
    win.show()
    page = win.page_widgets["current"]
    assert wait_until(lambda: page.view_model is not None and not page.view_model.loading, 10)
    for _ in range(50):
        QApplication.processEvents()
    return win, services


@pytest.fixture(autouse=True)
def _stones_sheet(qapp):
    """The stones' sheet drawn before the window opens (as test_current's): stones are hit-tested only once it is
    there (L4)."""
    key = stones._key(1.0, "M")
    if key not in stones._SHEETS:
        stones._landed(key, stones.build(*key))


@pytest.fixture
def world(qapp):
    made = []

    def make(files=window_seed.SMALL, apply=True, size=(1280, 900), hint_seen=True, coalesce=False, writer=None, **kw):
        seed = window_seed.build(files=files, **kw)
        writer = (writer or FakeWriter)(seed.library, apply=apply)
        win, services = open_window(qapp, seed, writer, size, hint_seen, coalesce)
        made.append((win, services))
        return seed, win, writer
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


def lst_of(win):
    return win.page_widgets["current"].list


def hint_of(seed):
    """W-1: the first mark's hint id for the seed's library (its store id)."""
    return f"{drag.HINT_LEFT}:{seed.library._meta['store_id']}"


def rows_of(win):
    return win.page_widgets["current"].view_model.rows


def index_of(lst, key):
    return next(i for i, e in enumerate(lst.model().entries) if getattr(e[1], "key", None) == key)


def title_point(lst, i):
    """A point on row `i`'s title (a part that opens the row on a click, and lifts it on a drag)."""
    entry = lst.model().entries[i]
    rect = lst.visualRect(lst.model().index(i, 0))
    if entry[0] == rows.HERO:
        g = lst.delegate._hero_geometry(entry[1], rect, entry[2])
        return g["title"].center()
    g = lst.delegate.line_geometry(entry[1], lst.delegate.slab_of(rect))
    return QPoint(g["main"].left() + 20, g["main"].center().y())


def part_rect(lst, i, name):
    entry = lst.model().entries[i]
    return next(p for p in lst.delegate.parts(entry, lst.visualRect(lst.model().index(i, 0))) if p[0] == name)


def mouse(widget, kind, pos, button=LEFT, buttons=LEFT, modifiers=Qt.KeyboardModifier.NoModifier):
    pos = QPointF(pos)
    QApplication.sendEvent(widget, QMouseEvent(kind, pos, QPointF(widget.mapToGlobal(pos)), button, buttons,
                                               modifiers))


def press(lst, pos):
    mouse(lst.viewport(), QEvent.Type.MouseButtonPress, pos, LEFT, LEFT)


def move(lst, pos, buttons=LEFT):
    mouse(lst.viewport(), QEvent.Type.MouseMove, pos, NONE, buttons)


def release(lst, pos):
    mouse(lst.viewport(), QEvent.Type.MouseButtonRelease, pos, LEFT, NONE)


def move_global(win, gpos, buttons=LEFT):
    w = win.centralWidget()
    mouse(w, QEvent.Type.MouseMove, w.mapFromGlobal(gpos), NONE, buttons)


def release_global(win, gpos):
    w = win.centralWidget()
    mouse(w, QEvent.Type.MouseButtonRelease, w.mapFromGlobal(gpos), LEFT, NONE)


def lift(win, i):
    """Press on row `i`'s title and travel 6 px: the drag has it."""
    lst = lst_of(win)
    at = title_point(lst, i)
    press(lst, at)
    move(lst, at + QPoint(0, theme.MOTION["drag-start-px"]))
    assert win.moves.running is not None
    return at


def row_point(win, i, lower=False):
    """The global point over row `i`'s upper (or lower) half."""
    lst = lst_of(win)
    rect = lst.visualRect(lst.model().index(i, 0))
    y = rect.top() + rect.height() // 4 if not lower else rect.bottom() - rect.height() // 4
    return lst.viewport().mapToGlobal(QPoint(rect.center().x(), y))


def well_point(win, name):
    dock = win.dock
    r = dock.well_rects()[name]
    return dock.mapToGlobal(r.center().toPoint())


def swallow_over(win):
    """A press right after a drop is swallowed (`click-swallow-after-drag`): waited out, never a fixed pause
    (tests/FLAKES.md)."""
    assert wait_until(lambda: time.monotonic() >= win.moves._swallow_until and not win.moves._filtering, 5)


def settle(ms=60):
    QTest.qWait(ms)
    QApplication.processEvents()


def calls(writer, op=None):
    return [c for c in writer.calls if op is None or c[0] == op]


# --- B1: a press acts on its release, a drag never clicks --------------------------------------------------------- #
def test_B1_a_click_on_a_stone_is_a_done_on_release_and_a_drag_from_it_never_marks_it_watched(world):
    seed, win, writer = world()
    lst = lst_of(win)
    i = next(n for n, e in enumerate(lst.model().entries) if e[0] == rows.ROW and part_rect(lst, n, "stone"))
    stone = part_rect(lst, i, "stone")
    press(lst, stone[1].center())
    assert calls(writer, "set_watched") == []                        # a press alone acts on nothing
    release(lst, stone[1].center())
    assert calls(writer, "set_watched") and calls(writer, "set_watched")[0][1] == [stone[3].id]
    settle()
    writer.calls.clear()
    stone = part_rect(lst, i, "stone")
    press(lst, stone[1].center())
    move(lst, stone[1].center() + QPoint(theme.MOTION["drag-start-px"], 0))
    assert win.moves.running is not None                              # the press is the drag's now
    win.moves.cancel()
    release(lst, stone[1].center())
    assert calls(writer, "set_watched") == []                         # never marked watched


def test_B1_a_click_on_a_row_opens_it_on_release_and_a_drag_from_it_never_opens_it(world):
    seed, win, writer = world()
    lst = lst_of(win)
    i = next(n for n, e in enumerate(lst.model().entries) if e[0] == rows.ROW)
    at = title_point(lst, i)
    press(lst, at)
    assert lst.model().open_key is None
    release(lst, at)
    assert lst.model().open_key == lst.model().entries[i][1].key
    lst.toggle(lst.model().index(i, 0))
    assert lst.model().open_key is None
    press(lst, at)
    move(lst, at + QPoint(0, theme.MOTION["drag-start-px"] - 1))       # under the threshold: still a click
    assert win.moves.running is None
    move(lst, at + QPoint(0, theme.MOTION["drag-start-px"]))
    assert win.moves.running is not None
    win.moves.cancel()
    release(lst, at)
    assert lst.model().open_key is None and calls(writer) == []


def test_a_release_over_another_part_does_nothing(world):
    seed, win, writer = world()
    lst = lst_of(win)
    i = next(n for n, e in enumerate(lst.model().entries) if e[0] == rows.ROW and part_rect(lst, n, "stone"))
    press(lst, part_rect(lst, i, "stone")[1].center())
    release(lst, title_point(lst, i))
    assert calls(writer) == [] and lst.model().open_key is None


# --- the lift: ghost, slot, parting, wells, toasts hidden, the holds --------------------------------------------- #
def test_a_lift_shows_the_ghost_raises_the_wells_hides_the_toasts_and_holds_the_writer_and_reader(world):
    seed, win, writer = world()
    lst = lst_of(win)
    win.toasts.show("…")
    reader = win.services.library
    lift(win, 4)
    g = win.moves.ghost
    assert g.isVisible() and g.isWindow() and g.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert g.pix is not None and not g.pix.isNull() and g.alpha == theme.DRAG["ghost-alpha"]
    assert win.dock.wells == ("soon", "goal", "finished")
    assert win.toasts.dragging and not win.toasts.card.isVisible()
    assert writer.held == 1 and reader._hold.is_set()
    assert lst.parting is not None and lst.parting.src == 4 and lst.parting.slot == 4
    win.moves.cancel()
    assert writer.held == 0 and not reader._hold.is_set() and not win.toasts.dragging
    assert lst.parting is None and not g.isVisible()


def test_the_rows_between_part_by_the_slots_height_and_the_slot_travels(world):
    seed, win, writer = world()
    lst = lst_of(win)
    lift(win, 6)
    move_global(win, row_point(win, 3))                               # over row 3's upper half: before it
    p = lst.parting
    assert p.slot == 3
    h = p.h
    assert [p.offset(r) for r in range(2, 8)] == [0, h, h, h, 0, 0]   # 3, 4, 5 make room; 6 left its place
    move_global(win, row_point(win, 8, lower=True))                   # past its place: below row 8
    assert p.slot == 8
    assert [p.offset(r) for r in range(5, 10)] == [0, 0, -h, -h, 0]
    assert p.slot_y is not None
    win.moves.cancel()


def test_over_a_well_the_ghost_fades_and_the_well_lights(world):
    seed, win, writer = world()
    lift(win, 4)
    move_global(win, well_point(win, "goal"))
    assert win.dock.lit == "goal" and win.moves.ghost.alpha == theme.DRAG["ghost-alpha-well"]
    move_global(win, row_point(win, 2))
    assert win.dock.lit is None and win.moves.ghost.alpha == theme.DRAG["ghost-alpha"]
    win.moves.cancel()


# --- the drop in the list (A2 #9) -------------------------------------------------------------------------------- #
def test_A2_9_a_row_dropped_onto_row_2_is_second_at_once_and_the_writer_places_it_after_the_row_before(world):
    seed, win, writer = world()
    lst = lst_of(win)
    before = [r.key for r in rows_of(win)]
    moved = rows_of(win)[6]
    lift(win, 6)
    target = row_point(win, 1)                                        # row 2's upper half: between Up Next and it
    move_global(win, target)
    release_global(win, target)
    shown = [e[1].key for e in lst.model().entries]
    assert shown[1] == moved.key and shown == drag.order_after(before, moved.key, 1)   # at once, before any save
    hero = rows_of(win)[0]
    op = calls(writer, "move")[0]
    assert op[1] == drag.ids_of(moved) and op[2]["tier"] == hero.tier
    assert op[2]["after_id"] == hero.episodes[-1].id and op[2]["before_id"] is None
    assert op[2]["near"] and op[2]["near"][0][1] == "before"
    assert win.toasts.card.base == strings.DRAG_PLACED_MINES.format(title=moved.title, n=2)
    assert writer.held == 0
    assert wait_until(lambda: win.moves.expect is None, 3)            # the store caught up: its view stands
    assert [r.key for r in rows_of(win)][1] == moved.key


def test_a_drop_above_up_next_makes_it_up_next(world):
    seed, win, writer = world()
    moved = rows_of(win)[3]
    hero = rows_of(win)[0]
    lift(win, 3)
    target = row_point(win, 0)
    move_global(win, target)
    release_global(win, target)
    op = calls(writer, "move")[0]
    assert op[2]["before_id"] == hero.episodes[0].id and op[2]["after_id"] is None
    assert rows_of(win)[0].key == moved.key
    assert win.toasts.card.base == strings.DRAG_UP_NEXT.format(title=moved.title)


def test_currents_up_next_is_an_exact_move_and_a_drop_above_up_next_is_not(world):
    """(Kura-EO 3.0.16) Current's ⋯ *Up next* is *Top* of a row already in Current — the learner's own place, never the
    show's episode order (`Writer.move(exact=True)`); a drop above Up next is a drop (the store may keep its show in
    order)."""
    seed, win, writer = world()
    rs = rows_of(win)
    win.moves.menu_pick(rs[4], "up-next")
    op = calls(writer, "move")[-1]
    assert op[2]["before_id"] == rs[0].episodes[0].id and op[2].get("exact") is True
    lift(win, 3)
    target = row_point(win, 0)
    move_global(win, target)
    release_global(win, target)
    assert "exact" not in calls(writer, "move")[-1][2]


def test_a_drop_back_on_its_own_place_writes_nothing(world):
    seed, win, writer = world()
    lift(win, 5)
    target = row_point(win, 5)
    move_global(win, target)
    release_global(win, target)
    assert calls(writer) == [] and win.moves.running is None


def test_placement_maps_every_drop_in_the_list(world):
    """The drop → writer mapping (pure): after the row before (its tier), the very top before the first row, near =
    the painted neighbours in that tier, nearest first, never the anchor itself."""
    seed, win, writer = world()
    rs = rows_of(win)
    tier, before, after, near = drag.placement(rs, 6, 0)
    assert (tier, before, after) == (rs[0].tier, rs[0].episodes[0].id, None)
    assert near[0] == (rs[1].episodes[0].id, "before")
    tier, before, after, near = drag.placement(rs, 6, 3)              # without row 6: after rs[2]
    assert (tier, before, after) == (rs[2].tier, None, rs[2].episodes[-1].id)
    assert near[:2] == [(rs[3].episodes[0].id, "before"), (rs[1].episodes[-1].id, "after")]
    first_soon = next(i for i, r in enumerate(rs) if r.tier == "soon")
    tier, before, after, _near = drag.placement(rs, 2, first_soon - 1)   # just after NOW's last row (2 left above)
    assert tier == "now" and after == rs[first_soon - 1].episodes[-1].id
    tier, before, after, _near = drag.placement(rs, 2, first_soon)      # after Soon's first row
    assert tier == "soon" and after == rs[first_soon].episodes[-1].id
    tier, before, after, near = drag.placement(rs, None, len(rs))     # from outside, at the end
    assert after == rs[-1].episodes[-1].id and all(n[0] != after for n in near)


# --- the wells and the Finished tab (A2 #15–#21) --------------------------------------------------------------------- #
def test_A2_20_a_drop_on_soon_moves_it_to_the_top_of_soon(world):
    seed, win, writer = world()
    moved = rows_of(win)[4]
    lift(win, 4)
    at = well_point(win, "soon")
    move_global(win, at)
    release_global(win, at)
    op = calls(writer, "move")[0]
    assert op[2]["tier"] == "soon" and op[2]["before_id"] is None and op[2]["after_id"] is None and not op[2]["end"]
    rs = rows_of(win)
    place = next(i for i, r in enumerate(rs) if r.key == moved.key)
    assert rs[place].tier == "soon" and all(r.tier == "now" for r in rs[:place])
    files = sum(r.n_files for r in rs[:place])
    assert win.toasts.card.base == strings.DRAG_SOON.format(title=moved.title, n=place + 1, files=files)
    assert win.dock.wells == () or wait_until(lambda: win.dock.wells == (), 2)        # A2 #18: they fold back


@pytest.mark.parametrize("how", ["menu", "well"])
@pytest.mark.parametrize("joined", [True, False])
def test_a_soon_move_saved_in_its_shows_episode_order_says_so_never_its_number(world, how, joined, monkeypatch):
    """(Kura-SO; train 44's intent keeper, note 3) Current's ⋯ *Soon* and a drop on the Soon well say *{title} → Soon*
    as they go (FRICTION-WINDOW L11: no "#n" any more); the store may put the row in its show's episode order instead
    (`Change.show_order`) — once saved, the toast says it went to Soon with its show. Saved where asked, the words
    stay."""
    seed, win, writer = world()
    land = writer._land

    def landed(change, label):
        change.show_order = joined                   # (the store's answer, as `Store.move` gives it)
        land(change, label)
    monkeypatch.setattr(writer, "_land", landed)
    moved = rows_of(win)[4]
    if how == "menu":
        win.moves.menu_pick(moved, "soon")
    else:
        lift(win, 4)
        at = well_point(win, "soon")
        move_global(win, at)
        release_global(win, at)
    assert calls(writer, "move")[-1][2]["tier"] == "soon"
    shown = strings.DRAG_SOON_SHOW.format(title=moved.title)
    if joined:
        assert wait_until(lambda: win.toasts.card.base == shown, 3), win.toasts.card.base
    else:
        assert wait_until(lambda: win.moves.expect is None, 3)
        assert win.toasts.card.base == strings.DRAG_SOON.format(title=moved.title) != shown


def test_A2_19_a_drop_on_goal_sends_it_to_goals_end_and_leaves_current_at_once(world):
    seed, win, writer = world()
    moved = rows_of(win)[5]
    goal_files = win.page_widgets["current"].view_model.goal.files
    lift(win, 5)
    at = well_point(win, "goal")
    move_global(win, at)
    release_global(win, at)
    op = calls(writer, "move")[0]
    assert op[2]["tier"] == "goal" and op[2]["end"] is True and op[2]["after_id"] is None
    view = win.page_widgets["current"].view_model
    assert moved.key not in [r.key for r in view.rows]
    assert view.goal.files == goal_files + moved.n_files
    assert win.toasts.card.base == strings.DRAG_GOAL.format(title=moved.title)


def test_A2_17_a_drop_on_finished_finishes_it_keeping_its_cards_and_leave_out_live(world):
    """FRICTION-WINDOW L5 (54 b): *✓ {title} finished*, its cards kept; one button, *⏸ Leave its cards out*, live."""
    seed, win, writer = world()
    moved = rows_of(win)[5]
    fin = win.page_widgets["current"].view_model.counts.finished
    lift(win, 5)
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)
    op = calls(writer, "set_tier")[0]
    assert op[1] == drag.ids_of(moved) and op[2]["tier"] == "graduated"
    view = win.page_widgets["current"].view_model
    assert moved.key not in [r.key for r in view.rows] and view.counts.finished == fin + 1
    card = win.toasts.card
    assert card.base == strings.DRAG_FINISHED.format(title=moved.title)
    labels = [b.text() for b in card.buttons if not b.isHidden()]
    assert labels == [strings.TOAST_UNDO, strings.DRAG_TAKE_OUT]                     # no *Keep*: it is what happens
    assert all(b.isEnabled() for b in card.buttons if not b.isHidden())          # live, never greyed
    settle()
    assert calls(writer, "finish") == []                                            # kept: nothing written of cards
    card.buttons[1].click()                                                         # ⏸ Leave its cards out
    op = calls(writer, "finish")[0]
    assert op[1] == drag.ids_of(moved) and op[2]["keep_cards"] is False
    assert op[2]["follows"] is writer.saved[0] and writer.saved[0].op == "set_tier"     # the drop's Undo takes both


def test_a_choice_made_while_the_drop_waits_for_a_busy_store_follows_it_once_it_lands(world):
    """(AD-6) *Take its new cards out* pressed before the drop is saved: never given unlinked (its Undo would leave the
    cards out) — it waits for the drop's change and is linked to it."""
    seed, win, writer = world()
    writer.stuck = True
    lift(win, 5)
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)
    settle()
    win.toasts.card.buttons[1].click()
    assert calls(writer, "finish") == []                              # waits for the drop's change
    writer.free()
    assert wait_until(lambda: calls(writer, "finish"), 3)
    op = calls(writer, "finish")[0]
    assert op[2]["keep_cards"] is False and op[2]["follows"] is calls_change(writer, "set_tier")


def test_a_drop_undone_before_it_lands_takes_its_waiting_choice_with_it(world):
    seed, win, writer = world()
    writer.stuck = True
    lift(win, 5)
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)
    settle()
    drop = win.moves.toasted
    win.toasts.card.buttons[1].click()                                # the choice waits for the drop …
    win.moves.undo(drop)                                              # … and the drop is taken back first
    writer.free()
    assert wait_until(lambda: writer.undone, 3)
    settle(150)
    assert calls(writer, "finish") == [] and writer.undone[0].op == "set_tier"
    assert not win.moves.tickets or all(t.change is not None for t in win.moves.tickets)


def test_a_choice_waiting_for_a_drop_that_lands_as_nothing_is_given_on_its_own(world):
    """The drop had nothing to change (the item was in Finished already, an outside program moved it): the cards'
    choice the learner made still lands, unlinked."""
    seed, win, writer = world()
    writer.stuck = True
    lift(win, 5)
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)
    settle()
    win.toasts.card.buttons[1].click()
    writer.nothing = {"set_tier"}
    writer.free()
    assert wait_until(lambda: calls(writer, "finish"), 3)
    op = calls(writer, "finish")[0]
    assert op[2]["keep_cards"] is False and op[2]["follows"] is None


def calls_change(writer, op):
    return next(c for c in writer.saved if c.op == op)


def test_an_older_ask_each_time_reads_as_keep_its_cards_and_asks_nothing(world):
    """FRICTION-WINDOW L5 (54 b retired *Ask each time* and *Keep*): a settings.json still holding "ask" finishes as
    *Keep its cards* — the drop alone written, the one *Leave its cards out* button, never a *Keep* to press."""
    seed, win, writer = world()
    _finish_set(win, "ask")
    lift(win, 5)
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)
    settle()
    assert [b.text() for b in win.toasts.card.buttons if not b.isHidden()] == [strings.TOAST_UNDO,
                                                                                strings.DRAG_TAKE_OUT]
    assert [op[0] for op in calls(writer)] == ["set_tier"] and calls(writer, "finish") == []


def _finish_set(win, how):
    """Settings' *When you finish something* (Sonic 2026-11-05), written before the test ends."""
    win.services.settings.set({"finish_cards": how})
    assert win.services.settings.flush(5)


def _drop_on_finished(win, i=5):
    lift(win, i)
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)


def test_finish_set_to_keep_writes_only_the_drop_and_offers_leave_out(world):
    seed, win, writer = world()
    _finish_set(win, "keep")
    moved = rows_of(win)[5]
    _drop_on_finished(win)
    card = win.toasts.card
    assert card.base == strings.DRAG_FINISHED.format(title=moved.title)
    assert [b.text() for b in card.buttons if not b.isHidden()] == [strings.TOAST_UNDO, strings.DRAG_TAKE_OUT]
    settle()
    assert [op[0] for op in calls(writer)] == ["set_tier"] and calls(writer, "finish") == []


def test_finish_set_to_out_leaves_the_cards_out_with_the_drop_and_one_undo_takes_both(world):
    """*Leave them out*: the toast says so, no button; the choice is the store's `finish(keep_cards=False)`,
    linked to the drop (`follows`), so the toast's one Undo takes both back (AD-6)."""
    seed, win, writer = world()
    _finish_set(win, "out")
    moved = rows_of(win)[5]
    _drop_on_finished(win)
    card = win.toasts.card
    assert card.base == strings.FINISHED_OUT.format(title=moved.title)
    assert [b.text() for b in card.buttons if not b.isHidden()] == [strings.TOAST_UNDO]
    assert wait_until(lambda: calls(writer, "finish"), 3)
    op = calls(writer, "finish")[0]
    assert op[1] == drag.ids_of(moved) and op[2]["keep_cards"] is False
    assert op[2]["follows"] is calls_change(writer, "set_tier")
    settle()
    card.buttons[0].click()                                         # Undo: the drop's (its choice goes first)
    assert wait_until(lambda: writer.undone, 3)
    assert writer.undone[0].op == "set_tier"


def test_finish_set_to_out_ctrl_z_takes_the_whole_finish_back_not_only_its_cards(world):
    """(The adversary's R1) One finish to the learner, one Ctrl+Z: the newest saved change is the setting's choice,
    and Ctrl+Z takes the drop back — which takes the choice first (AD-6) — never the cards alone (the item would stay
    in Finished under a toast saying its cards are out)."""
    seed, win, writer = world()
    writer.newest = lambda: writer.saved[-1] if writer.saved else None      # (the real writer's: its newest saved)
    _finish_set(win, "out")
    _drop_on_finished(win)
    assert wait_until(lambda: calls(writer, "finish") and writer.saved[-1].op == "finish", 3)
    settle()
    win.moves.undo_last()
    assert wait_until(lambda: writer.undone, 3)
    assert [c.op for c in writer.undone] == ["set_tier"]


def test_finish_set_to_out_ctrl_z_before_the_drop_lands_takes_the_drop(world):
    seed, win, writer = world()
    _finish_set(win, "out")
    writer.stuck = True
    _drop_on_finished(win)
    settle()
    win.moves.undo_last()                                           # the choice waits: its drop is what is undone
    writer.free()
    assert wait_until(lambda: writer.undone, 3)
    settle(150)
    assert calls(writer, "finish") == [] and writer.undone[0].op == "set_tier"


def test_finish_set_to_out_waits_for_a_busy_stores_drop_then_follows_it(world):
    seed, win, writer = world()
    _finish_set(win, "out")
    writer.stuck = True
    _drop_on_finished(win)
    settle()
    assert calls(writer, "finish") == []                            # never given unlinked
    writer.free()
    assert wait_until(lambda: calls(writer, "finish"), 3)
    assert calls(writer, "finish")[0][2]["follows"] is calls_change(writer, "set_tier")


def test_a_title_finished_by_itself_says_out_in_its_own_words_and_its_why_says_so_too(world):
    """L6.3's finish by itself keeps its ✓ words, in their *out* twin when that is the setting — and its *Why?* says
    the same (UXDEBT-WINDOW row 4: it said "Its cards stay" under a toast saying they are out)."""
    seed, win, writer = world()
    _finish_set(win, "out")
    row = rows_of(win)[5]
    win.moves.to_finished(row, done=True)
    assert win.toasts.card.base == strings.FINISHED_OUT.format(title=row.title)
    assert win.moves.toasted.why.line == strings.WHY_DONE["finish_out"]
    assert "stay" not in win.moves.toasted.why.line
    assert wait_until(lambda: calls(writer, "finish"), 3)


def test_a_title_with_braces_finishes_by_itself_without_breaking_its_toast(world):
    """The ✓ words are a template formatted once (they were formatted twice: a title holding "{…}" raised)."""
    seed, win, writer = world()
    row = rows_of(win)[5]._replace(title="Re:ゼロ {Director's Cut}")
    win.moves.to_finished(row, done=True)
    assert win.toasts.card.base == strings.DONE_FINISHED.format(title=row.title)
    assert win.moves.toasted.why.line == strings.WHY_DONE["finish"]                # kept: "Its cards stay"


def test_A2_21_the_finished_tab_takes_a_drop_too(world):
    seed, win, writer = world()
    moved = rows_of(win)[5]
    lift(win, 5)
    tab = win.tab_buttons["finished"]
    at = tab.mapToGlobal(tab.rect().center())
    move_global(win, at)
    assert win.moves.running.target == ("tab", "finished")
    release_global(win, at)
    assert calls(writer, "set_tier")[0][1] == drag.ids_of(moved)


def tab_point(win):
    tab = win.tab_buttons["finished"]
    return tab.mapToGlobal(tab.rect().center())


def test_G3_2_the_finished_tab_lights_under_a_drag_and_its_drop_lands_in_finished(world):
    """A running drag swallows hover, so the tab's own hover look never showed: he had no sign the tab takes a drop.
    It lights while the drop would land on it (reduced motion too: the light is a state, not an animation), goes out
    when the hand leaves and when the drop lands, and the drop finishes the item through the writer."""
    seed, win, writer = world()
    tab = win.tab_buttons["finished"]
    moved = rows_of(win)[5]
    fin = win.page_widgets["current"].view_model.counts.finished
    lift(win, 5)
    assert not tab.drop_lit
    move_global(win, tab_point(win))
    assert tab.drop_lit
    move_global(win, row_point(win, 2))
    assert not tab.drop_lit                                           # the hand left: out
    move_global(win, tab_point(win))
    assert tab.drop_lit
    release_global(win, tab_point(win))
    assert not tab.drop_lit                                           # the drop landed: out
    op = calls(writer, "set_tier")[0]
    assert op[1] == drag.ids_of(moved) and op[2]["tier"] == "graduated"
    view = win.page_widgets["current"].view_model
    assert moved.key not in [r.key for r in view.rows] and view.counts.finished == fin + 1


def test_G3_2_the_finished_tab_goes_out_on_esc_and_never_lights_for_hatos_mix(world):
    """Esc puts everything back, the tab's light too; hato's mix never finishes, so the tab stays dark as the well does
    (a light would promise a drop that goes back)."""
    seed, win, writer = world()
    tab = win.tab_buttons["finished"]
    lift(win, 5)
    move_global(win, tab_point(win))
    assert tab.drop_lit
    QApplication.sendEvent(lst_of(win), QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                                                  Qt.KeyboardModifier.NoModifier))
    assert win.moves.running is None and not tab.drop_lit and calls(writer) == []
    swallow_over(win)
    assert drag.is_mix(rows_of(win)[0])
    lift(win, 0)
    move_global(win, tab_point(win))
    assert win.moves.running.target == ("tab", "finished") and not tab.drop_lit
    win.moves.cancel()


def test_a_splits_first_part_leaves_the_finished_well_unlit_and_its_drop_goes_back(world):
    seed, win, writer = world()
    rs = rows_of(win)
    i = next(n for n, r in enumerate(rs) if drag.split_first(rs, r))
    lift(win, i)
    assert win.dock.unlit_tip("finished") == strings.WELL_UNLIT_SPLIT
    at = well_point(win, "finished")
    move_global(win, at)
    assert win.dock.lit is None                                       # it never lights
    release_global(win, at)
    assert calls(writer) == [] and [r.key for r in rows_of(win)] == [r.key for r in rs]
    assert win.bar_line.full() == strings.WELL_UNLIT_SPLIT


def test_hatos_mix_leaves_the_finished_well_unlit(world):
    seed, win, writer = world()
    rs = rows_of(win)
    assert drag.is_mix(rs[0])                                         # the seed's Up Next comes from hato
    lift(win, 0)
    assert win.dock.unlit_tip("finished") == strings.WELL_UNLIT_MIX
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)
    assert calls(writer) == []


# --- cancel: Esc, a pointer lost, the window let go; the click after ------------------------------------------- #
@pytest.mark.parametrize("how", ["esc", "lost", "deactivate"])
def test_a_cancelled_drag_puts_everything_back_and_writes_nothing(world, how):
    seed, win, writer = world()
    lst = lst_of(win)
    before = [e[1].key for e in lst.model().entries]
    lift(win, 6)
    move_global(win, row_point(win, 2))
    if how == "esc":
        QApplication.sendEvent(lst, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    elif how == "lost":
        move_global(win, row_point(win, 2), buttons=NONE)            # the button came up outside the window
    else:
        QApplication.sendEvent(win, QEvent(QEvent.Type.WindowDeactivate))
    assert win.moves.running is None and lst.parting is None
    assert [e[1].key for e in lst.model().entries] == before
    assert calls(writer) == [] and writer.held == 0 and win.dock.wells in ((), ("soon", "goal", "finished"))
    assert not win.moves.ghost.isVisible()


def test_the_click_right_after_a_drag_is_swallowed(world):
    seed, win, writer = world()
    lst = lst_of(win)
    lift(win, 6)
    target = row_point(win, 2)
    move_global(win, target)
    release_global(win, target)
    i = 3
    at = title_point(lst, i)
    press(lst, at)                                                    # within click-swallow-after-drag
    release(lst, at)
    assert lst.model().open_key is None
    swallow_over(win)
    press(lst, at)
    release(lst, at)
    assert lst.model().open_key == lst.model().entries[i][1].key


# --- E4: a store that can't be written refuses at the press ------------------------------------------------------ #
def test_E4_a_read_only_store_refuses_the_drag_and_says_why(world):
    seed, win, writer = world()
    writer.writable, writer.why = False, "damaged"
    lst = lst_of(win)
    at = title_point(lst, 4)
    press(lst, at)
    move(lst, at + QPoint(0, 10))
    assert win.moves.running is None and writer.held == 0
    assert win.bar_line.full() == strings.DRAG_REFUSED.format(reason=strings.READ_ONLY_REASONS["damaged"])
    release(lst, at)
    assert lst.model().open_key is None                               # the attempt was no click either
    win.moves.done(rows_of(win)[2], rows_of(win)[2].episodes[0])      # a Done refused too
    assert calls(writer) == []
    entries = win.moves.menu_entries(rows_of(win)[4])
    assert [e[3] for e in entries if e[0] != "journey"] == [False] * (len(entries) - 1)
    assert all(e[2] == strings.MENU_REFUSED_TIP.format(reason=strings.READ_ONLY_REASONS["damaged"])
               for e in entries if e[0] != "journey")


# --- E6: an outside change during a drag waits for the drop ------------------------------------------------------- #
def test_E6_an_outside_change_during_a_drag_waits_for_the_drop(world):
    seed, win, writer = world()
    lst = lst_of(win)
    row = rows_of(win)[3]
    lift(win, 6)
    seed.library.commit(items=[{"id": row.episodes[0].id, "watched": 1}])        # a sync lands mid-drag
    assert wait_until(lambda: win.services.library._held_dirty, 3)                 # read, held (waited for: FLAKES.md)
    assert not rows_of(win)[3].episodes[0].watched                                 # never under the hand
    win.moves.cancel()
    assert wait_until(lambda: rows_of(win)[3].episodes[0].watched, 3)              # applied at the drop


def test_E6_the_dragged_item_removed_lets_the_drag_go(world):
    seed, win, writer = world()
    row = rows_of(win)[6]
    lift(win, 6)
    seed.library.commit(gone=[("item", e.id) for e in row.episodes])
    assert wait_until(lambda: win.moves.running is None, 3)
    assert win.bar_line.full() == strings.DRAG_GONE and calls(writer) == []


# --- the expectation: no flash back ------------------------------------------------------------------------------- #
def test_a_view_of_the_old_order_after_a_drop_is_shown_in_the_drops_order(world):
    seed, win, writer = world(apply=False)                            # the store never moves: only the window did
    lst = lst_of(win)
    old = win.page_widgets["current"].view_model
    moved = old.rows[6]
    lift(win, 6)
    target = row_point(win, 1)
    move_global(win, target)
    release_global(win, target)
    win.show_library(old)                                             # the reader's view, before the write landed
    assert [r.key for r in rows_of(win)][1] == moved.key              # no flash back
    numbers = old._replace(rows=tuple(r._replace(n_new=777) if r.key == moved.key else r for r in old.rows))
    win.show_library(numbers)                                         # fresh numbers flow in, in the drop's order
    assert rows_of(win)[1].n_new == 777
    assert wait_until(lambda: win.moves.expect is None, 3)            # settled: the reader's view stands
    win.show_library(old)
    assert [r.key for r in rows_of(win)] == [r.key for r in old.rows]


# --- Undo (A2 #12): the toast's, Ctrl+Z, depth on the writer -------------------------------------------------------- #
def test_the_toasts_undo_undoes_its_own_change(world):
    seed, win, writer = world()
    lift(win, 6)
    target = row_point(win, 2)
    move_global(win, target)
    release_global(win, target)
    assert wait_until(lambda: writer.saved and win.moves.tickets == [], 3)
    change = writer.saved[0]
    win.toasts.card.buttons[0].click()
    assert writer.undone == [change]


def test_an_undo_asked_before_the_save_runs_when_it_lands(world):
    seed, win, writer = world()
    writer.stuck = True
    lift(win, 6)
    target = row_point(win, 2)
    move_global(win, target)
    release_global(win, target)
    win.toasts.card.buttons[0].click()
    assert writer.undone == []
    writer.free()
    assert wait_until(lambda: writer.undone == [writer.saved[0]], 3)


def test_ctrl_z_undoes_the_newest_change(world):
    seed, win, writer = world()
    lift(win, 6)
    target = row_point(win, 2)
    move_global(win, target)
    release_global(win, target)
    assert wait_until(lambda: writer.saved, 3)
    settle(80)
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert writer.undone == [None]                                    # None: the newest, as the writer reaches it


class UndoingWriter(FakeWriter):
    """The recording writer whose Undo is written back into the stand-in library, as the store's undo puts a move's
    rows back where they were."""

    def _write(self, change):
        items = {r["id"]: r for r in self.library.items()}
        change.before = [{"id": i, "tier": items[i]["tier"], "ord": items[i]["ord"]} for i in change.ids]
        super()._write(change)

    def undo(self, change=None, label=None):
        done = change if change is not None else (self.saved[-1] if self.saved else None)
        if done is not None and getattr(done, "before", None):
            self.library.commit(items=done.before, order=True)
        return super().undo(change, label)


@pytest.mark.parametrize("how", ["toast", "ctrl_z"])
def test_an_undo_while_an_import_lands_shows_at_once_not_behind_the_imports_next_view(world, how, monkeypatch):
    """A4A-6 / IK-4: with the window's reader (a burst of commits is a few views a second), a learner's Undo pressed
    just after an import's view waited for the burst's next view — up to a quarter second for their own command, the
    one thing that must feel instant. The Undo hands its write over as urgent, as every other command does: its view
    comes at once (the toast's Undo and Ctrl+Z alike).

    Told apart by that wait, not by a quarter second's clock: a loaded PC stops for up to a second (tests/FLAKES.md).
    Once the import's view stands, the burst's wait is made ten seconds: an Undo left behind it comes ten seconds late,
    one handed over in milliseconds, a stop well between. The look the window asks for once an Undo has settled
    (`_settled`) is put off: it builds at once, and would show an Undo left behind too. What an Undo costs in
    milliseconds is not held here."""
    from tests.test_library_reader_storm import _arrival
    seed, win, writer = world(coalesce=True, writer=UndoingWriter)
    reader = win.services.library
    before = [r.key for r in reader.view().rows]
    lift(win, 6)
    target = row_point(win, 2)
    move_global(win, target)
    release_global(win, target)
    assert wait_until(lambda: writer.saved and win.moves.tickets == [], 3)
    assert wait_until(lambda: [r.key for r in reader.view().rows] != before, 3)
    settle(int(library_reader.URGENT_S * 1000) + 100)                   # the move's own urgency long over
    views = []
    reader.subscribe(lambda view: views.append((time.monotonic(), view)))
    rows_, works = _arrival(seed, 2, "星空キャンプ部 外伝")
    seed.library.commit(items=rows_, works=works, order=True)        # an import's batch: its view built now ...
    assert wait_until(lambda: any(rows_[0]["id"] in a.item_ids for _t, v in views for a in v.arrivals), 3)
    monkeypatch.setattr(library_reader, "COALESCE_S", 10.0)          # ... so anything else now is held back, this long
    monkeypatch.setattr(library_reader, "URGENT_S", 10.0)            # (its urgency as long: a stop never outlasts it)
    win.moves._settle.setInterval(30_000)                            # (the window's second look never stands in for it)
    t0 = time.monotonic()
    if how == "toast":
        win.toasts.card.buttons[0].click()
    else:
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert writer.undone
    assert wait_until(lambda: any([r.key for r in v.rows] == before for _t, v in views), 20)
    shown = next(t for t, v in views if [r.key for r in v.rows] == before)
    assert shown - t0 < library_reader.COALESCE_S / 2, shown - t0


# --- Reduced motion -------------------------------------------------------------------------------------------------- #
def test_reduced_motion_jumps_the_parting_and_the_ghost_never_glides(world):
    seed, win, writer = world()
    freeze.set_frozen(False)
    mode = motion.clock().mode
    was = mode.setting
    mode.set_setting("reduced")
    try:
        lst = lst_of(win)
        lift(win, 6)
        move_global(win, row_point(win, 3))
        p = lst.parting
        assert p.springs == {} and p.offset(4) == p.h                 # at rest at once
        target = row_point(win, 3)
        release_global(win, target)
        assert not win.moves.ghost.isVisible() and lst.landing is None
    finally:
        mode.set_setting(was)


def _full_motion():
    """Motion on whatever Windows says (GitHub's runners turn Windows' animations off: *Follow* reads as reduced)."""
    mode = motion.clock().mode
    was = mode.setting
    mode.set_setting("full")
    return lambda: mode.set_setting(was)


def test_with_motion_the_ghost_glides_onto_the_rows_place_and_its_slot_shows_meanwhile(world):
    seed, win, writer = world()
    freeze.set_frozen(False)
    restore = _full_motion()
    clock = motion.clock()
    try:
        lst = lst_of(win)
        moved = rows_of(win)[6]
        lift(win, 6)
        target = row_point(win, 2)
        move_global(win, target)
        clock.use_test_time()                     # the glide moves only when the test says so (a slow runner's
        release_global(win, target)               # event waits can outlast its 160 ms)
        assert lst.landing == moved.key and win.moves.ghost.isVisible()
        clock.advance(theme.MOTION["ghost-glide"] + 50)
        assert lst.landing is None and not win.moves.ghost.isVisible()
    finally:
        clock.use_real_time()
        restore()


def test_a_lift_during_the_last_drops_glide_keeps_its_ghost_shown_for_the_whole_drag(world):
    """Round 2 (the Haiku time lens): the last drop's glide (or a well's fade) ends by hiding the ghost — a row lifted
    before it ended must not lose its ghost mid-drag."""
    seed, win, writer = world()
    freeze.set_frozen(False)
    restore = _full_motion()
    clock = motion.clock()
    try:
        lift(win, 6)
        target = row_point(win, 2)
        move_global(win, target)
        clock.use_test_time()                                         # the glide moves only when the test says so
        release_global(win, target)
        swallow_over(win)                                             # past the click swallowed after a drag,
        assert win.moves.ghost.isVisible()                            # still inside the glide
        lift(win, 4)
        clock.advance(theme.MOTION["ghost-glide"] + 100)              # the old glide's end has passed
        assert win.moves.running is not None and win.moves.ghost.isVisible()
        win.moves.cancel()
    finally:
        clock.use_real_time()
        restore()


# --- speed: a drop repaints the rows it moved; S3 at 2,000 files -------------------------------------------------- #
def _paint_spy(lst, monkeypatch):
    painted = []
    real = lst.delegate.paint

    def spy(p, option, index):
        painted.append(index.row())
        return real(p, option, index)
    monkeypatch.setattr(lst.delegate, "paint", spy)
    return painted


def _under_toast(win, lst):
    """The rows the drop's toast (and its shadow) rises over: a translucent card repaints what lies beneath it — the
    toast's cost, not the drop's."""
    host = win.toasts
    under = set()
    for w in (host.card, host.shadow):
        if not w.isVisible():
            continue
        box = w.geometry()
        box.moveTopLeft(lst.viewport().mapFrom(w.parentWidget(), box.topLeft()))
        model = lst.model()
        under |= {i for i in range(model.rowCount()) if lst.visualRect(model.index(i, 0)).intersects(box)}
    return under


def test_a_drop_repaints_only_the_rows_it_moved(world, monkeypatch):
    seed, win, writer = world(apply=False, size=(1280, 1200))
    lst = lst_of(win)
    lift(win, 8)
    target = row_point(win, 6)
    move_global(win, target)
    QApplication.processEvents()
    lst.viewport().repaint()
    resets = []
    lst.model().modelReset.connect(lambda: resets.append(1))
    painted = _paint_spy(lst, monkeypatch)
    release_global(win, target)
    QApplication.processEvents()
    QApplication.processEvents()
    assert resets == []                                               # the "moved" path: no reset, no relayout
    assert painted and set(painted) - _under_toast(win, lst) <= {6, 7, 8}, sorted(set(painted))


def test_S3_a_drop_at_2000_files_moves_the_rows_in_place(world, monkeypatch):
    seed, win, writer = world(files=2000, current_share=0.6, apply=False, size=(1280, 1200))
    lst = lst_of(win)
    rs = rows_of(win)
    first_soon = next(i for i, r in enumerate(rs) if r.tier == "soon")
    src = first_soon + 6                                              # inside Soon, crossing no line
    to = first_soon + 2
    lst.scrollTo(lst.model().index(src, 0), lst.ScrollHint.PositionAtCenter)
    QApplication.processEvents()
    lift(win, src)
    target = row_point(win, to)
    move_global(win, target)
    QApplication.processEvents()
    lst.viewport().repaint()
    layouts = []
    lst.model().modelReset.connect(lambda: layouts.append("reset"))
    lst.model().layoutChanged.connect(lambda: layouts.append("layout"))
    painted = _paint_spy(lst, monkeypatch)
    t0 = time.perf_counter()
    release_global(win, target)
    took = (time.perf_counter() - t0) * 1000
    QApplication.processEvents()
    assert layouts == [] and set(painted) - _under_toast(win, lst) <= set(range(to, src + 1)), sorted(set(painted))
    print(f"a drop at {len(rs)} Current rows took {took:.1f} ms on the window's thread")


# --- Gap 2 (M4.1 P3): a frame repaints only what moved; the numbers at the drop, never after ------------------- #
class _PaintRects(QObject):
    """The rects of the paint events a widget gets (Qt hands one paint the union of every update asked since the
    last)."""

    def __init__(self, widget):
        super().__init__()
        self.seen = []
        widget.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Paint:
            self.seen.append(event.rect())
        return False


def _on_test_time():
    """Motion unfrozen and Full, the clock on test time (a frame moves only when the test says): -> its undo."""
    freeze.set_frozen(False)
    restore = _full_motion()
    clock = motion.clock()
    clock.use_test_time()

    def undo():
        clock.use_real_time()
        restore()
    return clock, undo


def _flushed(lst):
    """Every paint owed so far painted (the hand's own move asks for some): what is painted next is the frame's."""
    QApplication.processEvents()
    lst.viewport().repaint()


def test_gap2_a_gap_slide_frame_repaints_only_the_rows_that_moved_never_the_whole_list(world, monkeypatch):
    """R3-S5: each frame of the slide repainted the whole list (every row on screen, ~20 at this size) for the two
    rows making room. Now a frame repaints the band those rows were and are painted in, and the slot's."""
    seed, win, writer = world(apply=False, size=(1280, 1200))
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        lift(win, 8)
        move_global(win, row_point(win, 6))                           # before row 6: rows 6 and 7 make room
        p = lst.parting
        assert set(p.springs) == {6, 7}
        _flushed(lst)
        painted = _paint_spy(lst, monkeypatch)
        rects = _PaintRects(lst.viewport())
        clock.advance(motion.FRAME_MS)                                # one frame of the slide
        QApplication.processEvents()
        assert 0 < p.offset(6) < p.h                                  # mid-slide
        assert painted and set(painted) <= {5, 6, 7, 8, 9}, sorted(set(painted))
        assert rects.seen and all(r.height() < lst.viewport().height() // 2 for r in rects.seen), rects.seen
        clock.advance(1000)                                           # at rest: the rows made room, as before
        assert p.springs == {} and [p.offset(r) for r in range(5, 10)] == [0, p.h, p.h, 0, 0]
        win.moves.cancel()
    finally:
        undo()


def _on_screen_vs_whole(win, lst):
    """The list as the screen shows it (the window's painted pixels: what the partial repaints left) and as one whole
    repaint draws it, the ghost's box blanked in both (it floats over the list). -> (shown, whole) RGB arrays."""
    from tests.qt.pixels import rgb_array
    vp = lst.viewport()
    at = vp.mapTo(win, QPoint(0, 0))
    shown = rgb_array(win.screen().grabWindow(win.winId(), at.x(), at.y(), vp.width(), vp.height()))
    whole = rgb_array(vp.grab())
    ghost = win.moves.ghost
    if ghost is not None and ghost.isVisible():
        box = ghost.geometry()
        box.moveTopLeft(vp.mapFrom(win, box.topLeft()))
        r = box.adjusted(-2, -2, 2, 2).intersected(vp.rect())
        for arr in (shown, whole):
            arr[max(0, r.top()):r.bottom() + 1, max(0, r.left()):r.right() + 1] = 0
    return shown, whole


def test_gap2_the_slides_partial_repaints_leave_the_list_as_a_whole_repaint_draws_it(world):
    """What the partial repaints could break: a row left half-drawn where it was, or a slot's ghost of itself. Frame
    by frame through a slide, a slide turned back mid-way and a slide past the row's own place, the screen's pixels
    over the list are a whole repaint's."""
    seed, win, writer = world(apply=False, size=(1280, 1200))
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)

        def same(where):
            shown, whole = _on_screen_vs_whole(win, lst)
            bad = (abs(shown.astype(int) - whole.astype(int)) > 2).any(axis=2)
            assert not bad.any(), (where, int(bad.sum()), [int(v) for v in bad.nonzero()[0][[0, -1]]])
        _flushed(lst)
        lift(win, 8)                                                  # the lift: the row leaves its place for the slot
        QApplication.processEvents()
        same("lift")
        for to, lower, frames in ((5, False, 6), (7, True, 40), (11, True, 40)):
            move_global(win, row_point(win, to, lower))
            for i in range(frames):
                clock.advance(motion.FRAME_MS)
                QApplication.processEvents()
                same((to, i))
        win.moves.cancel()
    finally:
        undo()


def test_gap2_a_slot_glide_frame_repaints_only_the_slots_old_and_new_place(world, monkeypatch):
    """The slot's glide repainted the whole list each frame too. Now a frame of it repaints where the slot was and
    is — nothing else (the rows at rest here)."""
    seed, win, writer = world(apply=False, size=(1280, 1200))
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        lift(win, 8)
        move_global(win, row_point(win, 6))
        clock.advance(1000)                                           # the rows and the slot at rest
        p = lst.parting
        assert p.springs == {} and not p._slot_spring.alive
        _flushed(lst)
        rects = _PaintRects(lst.viewport())
        was = p._slot_box()
        p._slot_spring.retarget(p.slot_y + 30, **motion.preset("drag-part"))   # the slot alone glides, its own spring
        clock.advance(motion.FRAME_MS)
        QApplication.processEvents()
        now = p._slot_box()
        assert now.top() > was.top()
        band = was.united(now).adjusted(0, -2, 0, 2)
        assert rects.seen and all(band.contains(r) for r in rects.seen), (band, rects.seen)
        win.moves.cancel()
    finally:
        undo()


def test_gap2_an_auto_scroll_tick_repaints_what_scrolled_in_never_the_whole_list_and_runs_under_reduced(
        world, monkeypatch):
    """Each auto-scroll tick asked the whole list to repaint on top of the scroll (Qt moves what was painted and asks
    only for what scrolled in). The hand's, not motion (IK-4): it keeps running under Reduced motion."""
    seed, win, writer = world(apply=False)
    freeze.set_frozen(False)
    mode = motion.clock().mode
    was = mode.setting
    mode.set_setting("reduced")
    try:
        lst = lst_of(win)
        bar = lst.verticalScrollBar()
        assert bar.maximum() > 400
        bar.setValue(bar.maximum() // 2)
        QApplication.processEvents()
        vp = lst.viewport()
        first = lst.indexAt(QPoint(4, vp.height() // 2)).row()
        lift(win, first)
        move_global(win, vp.mapToGlobal(QPoint(vp.width() // 2, 10)))     # the hand at the list's top edge
        _flushed(lst)
        win.moves._scroll.stop()                                      # the test steps the ticks itself
        painted = _paint_spy(lst, monkeypatch)
        rects = _PaintRects(vp)
        before = bar.value()
        for _ in range(3):
            win.moves._auto_scroll()
            QApplication.processEvents()
        assert bar.value() < before                                   # it scrolled, under Reduced motion
        model = lst.model()
        assert painted and all(lst.visualRect(model.index(r, 0)).top() < vp.height() // 3 for r in set(painted)),             sorted(set(painted))
        assert rects.seen and all(r.height() < vp.height() // 2 for r in rects.seen), rects.seen
        win.moves.cancel()
    finally:
        mode.set_setting(was)


def test_gap2_auto_scroll_through_a_parted_list_leaves_it_as_a_whole_repaint_draws_it(world):
    """What a scroll's partial repaint could break: Qt paints only the strip that scrolled in, and only the rows whose
    places lie in it — a parted row standing in that strip from a place outside it was left unpainted. Tick by tick,
    the slide still moving, both ways, the screen's pixels over the list are a whole repaint's."""
    seed, win, writer = world(apply=False)
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        vp = lst.viewport()
        bar = lst.verticalScrollBar()
        assert bar.maximum() > 400
        bar.setValue(bar.maximum() // 2)
        QApplication.processEvents()

        def same(where):
            shown, whole = _on_screen_vs_whole(win, lst)
            bad = (abs(shown.astype(int) - whole.astype(int)) > 2).any(axis=2)
            assert not bad.any(), (where, int(bad.sum()), [int(v) for v in bad.nonzero()[0][[0, -1]]])
        first = lst.indexAt(QPoint(4, vp.height() // 2)).row()
        lift(win, first)
        win.moves._scroll.stop()                                      # the test steps the ticks itself
        for edge, name in ((10, "up"), (vp.height() - 10, "down")):
            move_global(win, vp.mapToGlobal(QPoint(vp.width() // 2, edge)))
            win.moves._scroll.stop()
            _flushed(lst)
            before = bar.value()
            for i in range(8):
                win.moves._auto_scroll()
                clock.advance(motion.FRAME_MS)                        # the rows still sliding as the list scrolls
                QApplication.processEvents()
                same((name, i))
            assert bar.value() != before, name
        win.moves.cancel()
    finally:
        undo()


def test_gap2_auto_scroll_while_rows_spring_back_into_the_strip_leaves_no_row_unpainted(world):
    """The hand from below to the top edge: rows just under the strip that scrolls in still spring back up into it
    from places outside it — Qt alone would paint only the rows whose places lie in the strip."""
    seed, win, writer = world(apply=False)
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        vp = lst.viewport()
        bar = lst.verticalScrollBar()
        bar.setValue(bar.maximum() // 2)
        QApplication.processEvents()

        def same(where):
            shown, whole = _on_screen_vs_whole(win, lst)
            bad = (abs(shown.astype(int) - whole.astype(int)) > 2).any(axis=2)
            assert not bad.any(), (where, int(bad.sum()), [int(v) for v in bad.nonzero()[0][[0, -1]]])
        top = lst.indexAt(QPoint(4, vp.height() // 6)).row()
        lift(win, top)
        win.moves._scroll.stop()
        move_global(win, row_point(win, top + 4))
        clock.advance(1000)                                           # the rows under it parted up, at rest
        move_global(win, vp.mapToGlobal(QPoint(vp.width() // 2, 10)))
        win.moves._scroll.stop()
        _flushed(lst)
        for i in range(8):
            win.moves._auto_scroll()
            clock.advance(motion.FRAME_MS)
            QApplication.processEvents()
            same(("jump", i))
        win.moves.cancel()
    finally:
        undo()


def _strip_shown_as_whole(win, lst, where):
    shown, whole = _on_screen_vs_whole(win, lst)
    bad = (abs(shown.astype(int) - whole.astype(int)) > 2).any(axis=2)
    assert not bad.any(), (where, int(bad.sum()), [int(v) for v in bad.nonzero()[0][[0, -1]]])


def _edge_row(win, lst, band, upper):
    """A scroll place and a point in the edge band (`band`: its viewport rows, tried in order — its inner end scrolls
    1 px a tick, so the slot stays put for a few ticks) on a row's upper (or lower) half, the row's place clear of the
    viewport's edge by more than a few pixels: -> (scroll value, y), the list scrolled there."""
    bar, h = lst.verticalScrollBar(), lst.viewport().height()
    for v in range(bar.maximum() // 2, bar.maximum() // 2 + 200):
        bar.setValue(v)
        QApplication.processEvents()
        for y in band:
            idx = lst.indexAt(QPoint(4, y))
            if not idx.isValid():
                continue
            r = lst.visualRect(idx)
            if upper and y < r.center().y() and r.bottom() < h - 6:
                return v, y
            if not upper and y >= r.center().y() + 4 and r.top() > 2:     # (the list comes down under the hand)
                return v, y
    raise AssertionError("no such geometry in the seed")


def test_S1_auto_scroll_down_paints_the_strip_under_rows_parted_down_from_places_outside_it(world):
    """M4.1 adversary S1: a drag from outside the list (the Goal sheet, the tray) pushes every row past the slot down.
    The hand in the bottom band on a row's upper half leaves the slot's box short of the edge, so the strip each tick
    scrolls in shows the slot's row, pushed down into it from a place outside it — Qt alone paints only the rows whose
    places lie in the strip, and a background band grew a pixel row a tick. The scroll asks for that strip, widened
    to the parted rows whose pictures reach into it."""
    seed, win, writer = world(apply=False)
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        vp = lst.viewport()
        bar = lst.verticalScrollBar()
        h, edge = vp.height(), theme.MOTION["auto-scroll-edge"]
        v, y = _edge_row(win, lst, range(h - edge + 1, h - 1), upper=True)
        goal_ids = [r["id"] for r in seed.items if r["tier"] == "goal"][:3]
        first = lst.indexAt(QPoint(4, h // 2)).row()
        assert win.moves.begin_by_id(goal_ids, "goal", "海辺の図書室", row_point(win, first))
        win.moves._scroll.stop()                                      # the test steps the ticks itself
        move_global(win, vp.mapToGlobal(QPoint(vp.width() // 2, y)))
        win.moves._scroll.stop()
        clock.advance(1000)                                           # parted, at rest
        _flushed(lst)
        _strip_shown_as_whole(win, lst, "at rest")
        for i in range(6):
            win.moves._auto_scroll()
            clock.advance(motion.FRAME_MS)
            QApplication.processEvents()
            _strip_shown_as_whole(win, lst, ("down", i, bar.value(), lst.parting.slot))
        assert bar.value() > v
        win.moves.cancel()
    finally:
        undo()


def test_S1_auto_scroll_up_paints_the_strip_under_rows_parted_up_from_places_outside_it(world):
    """S1's mirror: a row lifted from above the screen pulls the rows up to its slot; the hand in the top band on a
    row's lower half leaves the slot's box short of the top edge, so the slot's row, pulled up, stands in the strip
    each tick scrolls in from a place below it. (A shorter window: the lifted row a screen above the scroll place.)"""
    seed, win, writer = world(apply=False, size=(1280, 560))
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        vp = lst.viewport()
        bar = lst.verticalScrollBar()
        h, edge = vp.height(), theme.MOTION["auto-scroll-edge"]
        v, y = _edge_row(win, lst, range(edge - 1, 0, -1), upper=False)     # the band's inner end: 1 px a tick
        assert v >= h
        bar.setValue(v - h)                                           # the row to lift: half a screen above v's top
        QApplication.processEvents()
        lift(win, lst.indexAt(QPoint(4, h // 2)).row())
        win.moves._scroll.stop()
        bar.setValue(v)
        QApplication.processEvents()
        move_global(win, vp.mapToGlobal(QPoint(vp.width() // 2, y)))
        win.moves._scroll.stop()
        clock.advance(1000)                                           # parted up, at rest
        p = lst.parting
        assert p.slot > p.src and p._slot_box().top() > 2             # the slot's box short of the top edge
        _flushed(lst)
        _strip_shown_as_whole(win, lst, "at rest")
        for i in range(6):
            win.moves._auto_scroll()
            clock.advance(motion.FRAME_MS)
            QApplication.processEvents()
            _strip_shown_as_whole(win, lst, ("up", i, bar.value(), p.slot))
        assert bar.value() < v
        win.moves.cancel()
    finally:
        undo()


def test_gap2_a_drop_on_goal_shows_goals_new_count_and_its_name_at_the_drop_while_the_wells_fall(world):
    """The bar's new count (and the dock's accessible name) waited for the wells' 260 ms fall; now they come at the
    drop, the bar shown under the wells falling away from it."""
    seed, win, writer = world()
    clock, undo = _on_test_time()
    try:
        lift(win, 5)
        clock.advance(theme.MOTION["buckets"] + 16)                   # the wells have risen
        at = well_point(win, "goal")
        move_global(win, at)
        release_global(win, at)
        dock = win.dock
        goal = win.page_widgets["current"].view_model.goal
        assert dock.wells                                             # the clock hasn't moved: the fall not begun
        assert dock.accessibleName() == strings.GOAL_ACCESSIBLE.format(name=strings.GOAL_NAME, line=goal.line)
        clock.advance(theme.MOTION["buckets"] / 2)
        dock.repaint()
        assert dock.wells and dock._key is not None and dock._key[0] == frame._bar_of(goal)   # drawn mid-fall
        clock.advance(theme.MOTION["buckets"])
        assert dock.wells == ()
    finally:
        undo()


# --- M4.1 row 4, package C: the window's own work at a move and a pickup ---------------------------------------- #
def test_C2_a_moves_next_view_of_the_same_rows_walks_nothing_in_the_dock(world):
    """C2: each of a move's views walked every Current and Finished row in the dock for the wells' cover records
    (3–5 ms a view at 20,000 files). A view holding the same rows, Finished and Goal walks nothing; new rows walk
    once, their records the same."""
    seed, win, writer = world(apply=True)
    dock = win.dock
    rs = rows_of(win)
    win.moves.menu_pick(rs[4], "up-next")                             # a reorder: the window's view, the store's
    assert wait_until(lambda: win.moves.expect is None and not win.moves.tickets
                      and win.services.library.view().rows[0].key == rs[4].key, 10)
    view = win.services.library.view()
    win.show_library(view)
    walks, refs = dock.walks, dict(dock._refs)
    for _ in range(3):                                                # the move's next views: the same rows
        win.show_library(view._replace(subline=view.subline + " "))
    assert dock.walks == walks and dock._refs == refs
    keys = [r.key for r in view.rows]
    keys[1], keys[2] = keys[2], keys[1]
    win.show_library(drag.reordered(view, keys))                      # other rows: walked once, the same titles
    assert dock.walks == walks + 1 and dock._refs == refs


def test_C2_a_moves_settle_view_its_rows_the_same_objects_in_a_new_tuple_walks_nothing_again(world):
    """C2's shell half, as measured (C2.md): none of a move's views is the view shown before or holds its rows' tuple,
    so a skip on those in `show_library` would never fire. The view that walked unchanged data again is the last: the
    same rows (and Finished) in a new tuple, which the dock walked once more. Now it walks nothing; a row changed (a new
    object: its numbers) walks once."""
    seed, win, writer = world(apply=True)
    dock = win.dock
    rs = rows_of(win)
    win.moves.menu_pick(rs[4], "up-next")                             # a reorder: the window's view, the store's
    assert wait_until(lambda: win.moves.expect is None and not win.moves.tickets
                      and win.services.library.view().rows[0].key == rs[4].key, 10)
    view = win.services.library.view()
    win.show_library(view)
    walks, refs = dock.walks, dict(dock._refs)
    win.show_library(view._replace(rows=tuple(list(view.rows)), finished=tuple(list(view.finished))))
    assert dock.walks == walks and dock._refs == refs
    other = list(view.rows)
    other[2] = other[2]._replace(n_new=other[2].n_new + 1)
    win.show_library(view._replace(rows=tuple(other)))
    assert dock.walks == walks + 1 and dock._refs == refs


def test_C5_a_lift_right_after_the_pointer_rested_on_a_row_bakes_no_ghost_and_shows_that_rows_picture(world):
    """C5: the pickup baked the ghost (its shadow, ring, turn: 9 pictures drawn) and showed its window for the first
    time on the press's frame. The pointer resting on the row bakes it ahead; the lift only shows it. What it could
    break: a stale ghost — the row's picture changed since is baked again."""
    seed, win, writer = world(apply=False)
    lst, moves = lst_of(win), win.moves
    assert moves.ghost is not None and not moves.ghost.isVisible()     # made once, at the window's open, hidden
    i = 4
    at = title_point(lst, i)
    baked = moves.ghost_bakes
    move(lst, at, buttons=NONE)                                       # the pointer comes to rest on row 4
    assert wait_until(lambda: moves.ghost_bakes == baked + 1, 3)
    lift(win, i)
    assert moves.ghost_bakes == baked + 1, "the lift baked its ghost again"
    kind, row, lines = lst.model().entries[i]
    rect = lst.visualRect(lst.model().index(i, 0))
    slot = lst.delegate.slot_rect(kind, rect, lines)
    dpr = lst.viewport().devicePixelRatioF() or 1.0
    fresh = drag.ghost_picture(moves._row_picture(kind, row, lines, rect, slot), slot.width(), slot.height(), dpr)[0]
    assert moves.ghost.isVisible() and moves.ghost.pix.toImage() == fresh.toImage()     # the row's own picture
    moves.cancel()
    assert wait_until(lambda: time.monotonic() >= moves._swallow_until, 3)      # (a press right after is swallowed)
    k = next(iter(moves._ghosts))
    moves._ghosts[k] = (-1,) + moves._ghosts[k][1:]                   # as if the row were painted anew since
    lift(win, i)
    assert moves.ghost_bakes == baked + 2
    moves.cancel()


def test_C6_a_slide_frame_asks_one_repaint_its_rows_rects_worked_out_once(world, monkeypatch):
    """C6: each moving row's spring frame worked the screen out again (two `indexAt`) and walked the parted rows'
    `visualRect`s while its band widened — ~220 calls a frame with six rows moving. Now a frame's bands are asked
    for once, at its end, every rect worked out once (the gap2 tests above hold what repaints)."""
    seed, win, writer = world(apply=False, size=(1280, 1200))
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        lift(win, 8)
        move_global(win, row_point(win, 2))                           # rows 2–7 make room: six springs
        p = lst.parting
        assert len(p.springs) == 6
        _flushed(lst)
        lo, hi = p._screen()
        rects, updates = [0], [0]
        real_rect, real_update = lst.visualRect, lst.viewport().update

        def visual_rect(index):
            rects[0] += 1
            return real_rect(index)

        def update(*args):
            updates[0] += 1
            return real_update(*args)
        monkeypatch.setattr(lst, "visualRect", visual_rect)
        monkeypatch.setattr(lst.viewport(), "update", update)
        painted = _paint_spy(lst, monkeypatch)
        clock.advance(motion.FRAME_MS)                                # one frame of the slide
        assert 0 < p.offset(2) < p.h
        assert updates[0] == 1, updates[0]
        assert rects[0] <= hi - lo + 1, (rects[0], hi - lo + 1)
        QApplication.processEvents()
        assert painted and set(painted) <= set(range(1, 10)), sorted(set(painted))
        clock.advance(1000)
        assert p.springs == {}
        win.moves.cancel()
    finally:
        undo()


def test_gap2_a_hover_letting_go_during_a_drag_repaints_its_rows_never_the_whole_list(world, monkeypatch):
    """Gap 2 item 4: the row under the hand lets its hover look go as it is lifted (it and its neighbours on their
    springs), and each of those frames repainted the whole list while the rows parted. Now a frame repaints the rows
    the hover moved, each where the parting paints it."""
    seed, win, writer = world(apply=False, size=(1280, 1200))
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        move(lst, title_point(lst, 8), buttons=NONE)                  # the hand rests on row 8: it lifts
        clock.advance(1000)
        key = lst.model().entries[8][1].key
        assert lst._touch[key].lift == theme.SPRINGS["lift-px"]
        lift(win, 8)                                                  # its hover look lets go, on its springs
        move_global(win, row_point(win, 6))                           # rows 6 and 7 make room
        p = lst.parting
        assert lst._touch[key].s_lift.alive and set(p.springs) == {6, 7}
        _flushed(lst)
        painted = _paint_spy(lst, monkeypatch)
        rects = _PaintRects(lst.viewport())
        clock.advance(motion.FRAME_MS)
        QApplication.processEvents()
        assert key in lst._touch and 0 < p.offset(6) < p.h            # both mid-way
        assert painted and set(painted) <= set(range(5, 11)), sorted(set(painted))
        assert rects.seen and all(r.height() < lst.viewport().height() // 2 for r in rects.seen), rects.seen
        win.moves.cancel()
    finally:
        undo()


def test_gap2_a_hover_spring_on_a_parted_row_repaints_where_it_is_painted_now(world, monkeypatch):
    """What item 4's partial repaint could break: a parted row's hover moving where the parting paints it (its place
    moved by the slot's height) while only its own place repaints — its old picture left on the screen. Frame by
    frame, the screen's pixels over the list are a whole repaint's."""
    seed, win, writer = world(apply=False, size=(1280, 1200))
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        lift(win, 8)
        move_global(win, row_point(win, 6))
        clock.advance(1000)                                           # rows 6 and 7 at rest, a slot's height down
        p = lst.parting
        assert p.springs == {} and p.offset(7) == p.h
        _flushed(lst)
        asked = []
        vp = lst.viewport()
        with monkeypatch.context() as m:
            m.setattr(vp, "update", lambda *a, real=vp.update: asked.append(a[0]) or real(*a))
            p.repaint_rows([7])                                       # (outside a frame: asked at once)
        place = lst.visualRect(lst.model().index(7, 0))
        painted_at = QRegion(place.translated(0, round(p.h)))           # where row 7 is painted now (its place moved)
        assert asked and painted_at.subtracted(QRegion(asked[0])).isEmpty(), asked
        key = lst.model().entries[7][1].key
        for on in (True, False):                                      # its hover look lifts, then lets go
            lst._touch_to(key, on)
            for i in range(30):
                clock.advance(motion.FRAME_MS)
                QApplication.processEvents()
                shown, whole = _on_screen_vs_whole(win, lst)
                bad = (abs(shown.astype(int) - whole.astype(int)) > 2).any(axis=2)
                assert not bad.any(), (on, i, int(bad.sum()))
        win.moves.cancel()
    finally:
        undo()


@pytest.mark.parametrize("line", ["top", "soon"])
def test_C3_a_drop_across_a_line_relays_the_rows_out_never_resets_and_keeps_the_keyboards_row(world, line):
    """C3 (R3-S6): a drop across the top-20 or the Soon line moves that line to another place, so places change height
    and the list was reset — Qt's whole relayout, the keyboard's row and the hand's let go, the scroll put back from
    its anchor. Now the same rows in their new places are relaid out: no reset, the keyboard's row (the press made it
    the dragged row's) still on its title, every row painted from its kept picture."""
    seed, win, writer = world(apply=False, size=(1280, 1200))
    lst = lst_of(win)
    model = lst.model()

    def line_at():
        return next(i for i, e in enumerate(model.entries) if any(ln.kind == line for ln in e[2]))
    at = line_at()
    view = win.page_widgets["current"].view_model
    keys = [r.key for r in view.rows]
    by = {r.key: r for r in view.rows}

    def after(order):
        return next(ln.after for ln in drag.lines_for(view, [by[k] for k in order]) if ln.kind == line)
    to = at - 1                                                       # from under the line to above it: the line moves
    src = next(s for s in range(at + 1, at + 6) if after(drag.order_after(keys, keys[s], to)) != at)
    lst.scrollTo(model.index(src, 0), lst.ScrollHint.PositionAtCenter)
    moved_key = model.entries[src][1].key
    QApplication.processEvents()
    lst.viewport().repaint()
    hows, real = [], model.set_entries
    model.set_entries = lambda entries: hows.append(real(entries)) or hows[-1]
    resets = []
    model.modelReset.connect(lambda: resets.append(1))
    lift(win, src)
    target = row_point(win, to)
    move_global(win, target)
    QApplication.processEvents()
    renders = lst.delegate.renders                                    # (the lift draws the ghost's picture)
    release_global(win, target)
    QApplication.processEvents()
    assert model.entries[to][1].key == moved_key and line_at() != at  # the drop crossed the line: it moved
    assert "relayout" in hows and "reset" not in hows and resets == [], hows
    assert lst.currentIndex().row() == to                             # the keyboard's row (the press's) on its title
    lst.viewport().repaint()
    QApplication.processEvents()
    drawn = lst.delegate.renders - renders
    # none drawn afresh but the row now in NOW — and, across the top line, the rows whose files moved in or out of the
    # top (their *Waiting* and stones read again at once, `drag.topped`: 3.0.1 item 12), each once
    retopped = drag.topped(view, [by[k] for k in (e[1].key for e in model.entries if e[1] is not None)])[1]
    assert bool(retopped) == (line == "top")
    assert drawn == (1 if line == "soon" else len(retopped)), drawn
    assert calls(writer, "move")


def test_IKB8_a_drop_across_a_line_above_the_screen_moves_no_row_on_screen(world):
    """IKB-8: a drop across the Soon line relays the rows out (C3) and keeps the scroll value, where a reset put the top
    row back from its anchor. With the line's old place above the screen, no row on screen may shift by the line's
    height at the drop: each sits where the parting painted it just before. (An anchor kept by the top row's key, as
    the reset's, would be wrong here: that row moved up a place with the drop, so the list would jump by a row.)"""
    seed, win, writer = world(files=2000, apply=False, size=(1280, 900))
    clock, undo = _on_test_time()
    try:
        lst = lst_of(win)
        model = lst.model()
        bar = lst.verticalScrollBar()

        def line_at():
            return next(i for i, e in enumerate(model.entries) if any(ln.kind == "soon" for ln in e[2]))
        at = line_at()
        src = 2
        assert model.entries[src][1].tier == "now" and src < at
        moved_key = model.entries[src][1].key
        hows, real = [], model.set_entries
        model.set_entries = lambda entries: hows.append(real(entries)) or hows[-1]
        lift(win, src)                                                # a NOW row above both lines
        top = at + 3
        bar.setValue(lst.visualRect(model.index(top, 0)).top() + bar.value() + 20)   # scrolled past the Soon line
        QApplication.processEvents()
        to = top + 4
        target = row_point(win, to)
        move_global(win, target)
        clock.advance(1000)                                           # the rows have parted and rest
        QApplication.processEvents()
        p = lst.parting
        assert lst.visualRect(model.index(at, 0)).bottom() < 0        # the line's old place is above the screen
        vh = lst.viewport().height()
        before = {}
        for i in range(model.rowCount()):
            r = lst.visualRect(model.index(i, 0))
            if i != p.src and r.bottom() >= 0 and r.top() < vh:
                before[model.entries[i][1].key] = r.top() + int(round(p.offset(i)))
        assert len(before) >= 6
        release_global(win, target)
        clock.advance(1000)                                           # the ghost home, the rows at rest
        QApplication.processEvents()
        assert "relayout" in hows and "reset" not in hows, hows       # C3's branch, not the reset
        assert line_at() == at - 1                                    # the drop crossed the Soon line: it moved
        after = {model.entries[i][1].key: lst.visualRect(model.index(i, 0)).top() for i in range(model.rowCount())}
        moved = {k: (y, after[k]) for k, y in before.items() if k != moved_key and after[k] != y}
        assert moved == {}, moved                                     # no row on screen shifted at the drop
    finally:
        undo()


def test_C6_no_row_is_painted_ahead_while_a_drag_parts_the_rows_and_it_resumes_after(world, monkeypatch):
    """C6: the list's painting ahead (`_warm_one`, a row a turn) ran under a drag, 51 rows in one 15 ms chain during
    auto-scroll. While the rows part it waits — the shown list and a hidden one laid out like it — and starts again
    once the drag is over."""
    seed, win, writer = world(apply=False)
    lst = lst_of(win)
    fin = win.page_widgets["finished"].list
    warmed = []
    for view in (lst, fin):
        real = view.delegate.warm
        monkeypatch.setattr(view.delegate, "warm", lambda *a, real=real, v=view, **k: warmed.append(v) or real(*a, **k))
    lift(win, 4)
    lst._warm.stop()
    lst._moved = 0.0                                                  # the shown list at rest: only the drag holds
    fin.warm_like = lst
    fin._warm_one()                                                   # a hidden list laid out like the dragged one
    lst._warm_one()
    assert warmed == [] and lst._warm.isActive() and fin._warm.isActive()     # each asked again once it rests
    QTest.qWait(rows.WARM_IDLE_MS + 150)        # a window, kept on purpose: while the drag holds, nothing is warmed
    assert warmed == []
    win.moves.cancel()
    assert wait_until(lambda: lst in warmed, 3)


# --- hover springs rest when what they draw stops changing (L5) -------------------------------------------------- #
def test_L5_a_hover_spring_rests_once_its_drawn_value_stops_changing(world):
    seed, win, writer = world()
    freeze.set_frozen(False)
    lst = lst_of(win)
    clock = motion.clock()
    clock.use_test_time()
    try:
        key = lst.model().entries[3][1].key
        lst._hover = 3
        lst._retouch()
        t = lst._touch[key]
        took = 0
        while t.s_lift.alive and took < 1000:
            clock.advance(motion.FRAME_MS)
            took += motion.FRAME_MS
        assert not t.s_lift.alive and t.lift == theme.SPRINGS["lift-px"]
        # 2 px, critically damped at ω 13.5: within 0.05 px by ≈ 0.43 s; rest-x alone (0.005 px) would run ≈ 0.62 s
        assert took < 500, took
    finally:
        clock.use_real_time()


# --- AD-5: a reorder keeps the keyboard on its row --------------------------------------------------------------- #
def test_AD5_after_a_nudge_the_focus_stays_on_the_same_title(world):
    seed, win, writer = world(apply=False)
    lst = lst_of(win)
    lst.setFocus(Qt.FocusReason.TabFocusReason)
    lst.setCurrentIndex(lst.model().index(5, 0))
    row = rows_of(win)[5]
    QTest.keyClick(lst, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)        # L7: Alt+↓
    assert lst.model().entries[6][1].key == row.key
    assert lst.currentIndex().row() == 6
    assert calls(writer, "nudge")[0][1] == drag.ids_of(row) and calls(writer, "nudge")[0][2]["direction"] == "down"


def _reordered_and_added(seed, win):
    """From outside, in one view: rows 2 and 3 change places and a new show comes last — the list is reset."""
    items = {r["id"]: r for r in seed.library.items()}
    ids = drag.ids_of(rows_of(win)[3]) + drag.ids_of(rows_of(win)[2])
    top = min(items[i]["ord"] for i in ids)
    last = max(r["ord"] for r in items.values() if r["tier"] == "soon")
    resets = []
    lst_of(win).model().modelReset.connect(lambda: resets.append(1))
    new = dict(seed.items[0], id=10 ** 6, tier="soon", ord=last + 512, piece_id=10 ** 6,
               rel_path="LowPriority/Hato/雲の上 - 01.srt", title="雲の上 - 01.srt")
    seed.library.commit(items=[{"id": i, "ord": top + n / 1000} for n, i in enumerate(ids)] + [new], order=True)
    assert wait_until(lambda: f"p{10 ** 6}" in [r.key for r in rows_of(win)], 5) and resets


def test_AD5_after_a_reset_the_next_alt_up_still_moves_the_chosen_row(world):
    """Rows reordered and added in one view reset the list, and Qt lets its current row go with it: the row was still
    there, the list still had the keyboard, and Alt+↑ did nothing and said nothing."""
    seed, win, writer = world(apply=False)
    lst = lst_of(win)
    lst.setFocus(Qt.FocusReason.TabFocusReason)
    lst.setCurrentIndex(lst.model().index(5, 0))
    row = rows_of(win)[5]
    _reordered_and_added(seed, win)
    at = index_of(lst, row.key)
    assert lst.currentIndex().row() == at
    QTest.keyClick(lst, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert index_of(lst, row.key) == at - 1 and lst.currentIndex().row() == at - 1
    assert [c[1] for c in calls(writer, "nudge")] == [drag.ids_of(row)]             # this row's, once


def test_AD5_a_reset_whose_chosen_row_is_gone_chooses_no_other(world):
    seed, win, writer = world(apply=False)
    lst = lst_of(win)
    lst.setFocus(Qt.FocusReason.TabFocusReason)
    lst.setCurrentIndex(lst.model().index(5, 0))
    before = next(r["ord"] for r in seed.library.items() if r["id"] == rows_of(win)[2].episodes[0].id)
    resets = []
    lst.model().modelReset.connect(lambda: resets.append(1))
    seed.library.commit(items=[{"id": i, "tier": "graduated"} for i in drag.ids_of(rows_of(win)[5])] +
                        [{"id": i, "ord": before - 1 + n / 1000} for n, i in enumerate(drag.ids_of(rows_of(win)[3]))],
                        order=True)
    assert wait_until(lambda: resets, 5) and not lst.currentIndex().isValid()
    QTest.keyClick(lst, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert calls(writer) == []


def test_AD5_another_librarys_rows_never_take_the_chosen_row_over(world):
    """Rows are keyed by the library's own piece numbers, each language's from 1: a switch, or a library rebuilt, lets
    the chosen row go before its rows show (`_forget_picks`), as it does the picks."""
    seed, win, writer = world(apply=False)
    lst = lst_of(win)
    lst.setFocus(Qt.FocusReason.TabFocusReason)
    lst.setCurrentIndex(lst.model().index(5, 0))
    win._forget_picks()
    _reordered_and_added(seed, win)
    assert not lst.currentIndex().isValid()
    QTest.keyClick(lst, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert calls(writer) == []


@pytest.mark.parametrize("focused", [True, False])
def test_a_press_while_a_toast_opens_moves_the_row_once_when_its_list_has_the_keyboard(world, focused):
    """The probe's lost press: it sent Alt+↑ to a list without the focus as a toast opened, and `motion`'s filter gave
    the key to the widget that had it. A learner's list has the focus; the probe's now too (`choose_row`), and a press
    that gives no move says what it found."""
    from app.qt import motion
    from tests.qt import bench_gestures
    seed, win, writer = world(apply=False)
    lst = lst_of(win)
    row = rows_of(win)[5]
    bench_gestures.choose_row(lst, 5)
    if not focused:
        win.centralWidget().setFocus()
    assert lst.hasFocus() is focused
    _clock, undo = _on_test_time()
    try:
        win.toasts.show("雲の上")
        assert motion.opening_of(win.toasts.card) is not None
        QApplication.sendEvent(lst, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier))
        QApplication.processEvents()
    finally:
        undo()
    assert [c[1] for c in calls(writer, "nudge")] == ([drag.ids_of(row)] if focused else [])
    if not focused:
        why = bench_gestures.why_no_move(lst, win.moves)
        assert f"row chosen: {row.key}" in why and "keyboard: False" in why and "refused: None" in why


def test_AD5_the_hovered_place_follows_its_row_too(world):
    seed, win, writer = world(apply=False)
    lst = lst_of(win)
    lst._hover = 5
    row = rows_of(win)[5]
    win.moves.nudge(rows_of(win)[4], 1)                              # row 4 swaps with the hovered row 5
    assert lst.model().entries[4][1].key == row.key and lst._hover == 4


# --- ↑ ↓ across the NOW / Soon edge; ⋯ ---------------------------------------------------------------------------- #
def test_a_nudge_across_the_now_soon_edge_moves_it_beside_the_neighbour(world):
    seed, win, writer = world(apply=False)
    rs = rows_of(win)
    first_soon = next(i for i, r in enumerate(rs) if r.tier == "soon")
    win.moves.nudge(rs[first_soon], -1)
    op = calls(writer, "move")[0]
    assert op[2]["tier"] == "now" and op[2]["before_id"] == rs[first_soon - 1].episodes[0].id
    assert op[2].get("exact") is True, "one exact step (Kura-EO 3.0.16): never the show's episode order"
    win.moves._let_go(now=True)
    win.show_library(win.services.library.view() or win.page_widgets["current"].view_model)
    writer.calls.clear()
    rs = rows_of(win)
    last_now = first_soon - 1
    win.moves.nudge(rs[last_now], 1)
    op = calls(writer)[-1]
    assert op[0] == "move" and op[2]["tier"] == "soon" and op[2]["after_id"] == rs[last_now + 1].episodes[-1].id
    assert op[2].get("exact") is True


def _soon_line_through_a_show(world, apply=True):
    """The seed with the store's Soon line inside NOW's last show (P-LF-16): the podcast (#1–4, 6) keeps #1–4 in NOW and
    its #6 is Soon's first file, as the store's line, a count of files, leaves a show it falls inside. -> (seed, win,
    writer, the podcast's place)."""
    seed, win, writer = world(apply=apply)
    rs = rows_of(win)
    at = next(i for i, r in enumerate(rs) if r.tier == "soon") - 1
    show = rs[at]
    top_of_soon = min(r["ord"] for r in seed.library.items() if r["tier"] == "soon")
    seed.library.commit(items=[{"id": show.episodes[-1].id, "tier": "soon", "ord": top_of_soon - 1024}], order=True)
    assert wait_until(lambda: rows_of(win)[at].soon_from is not None, 5)
    for _ in range(20):
        QApplication.processEvents()
    return seed, win, writer, at


def test_P_LF_16_a_show_the_soon_line_runs_through_is_one_row_and_a_drag_moves_all_its_files(world):
    """The show stays one row above the line (its tiers per file unchanged), the line drawn after it; a drag of that
    row moves every file of it — both sides of the line — as one, and a drop after it lands after its last file, in
    Soon (Sonic, 2026-10-21: "a soon show should be added after that series")."""
    seed, win, writer, at = _soon_line_through_a_show(world)
    rs = rows_of(win)
    show = rs[at]
    assert show.tier == "now" and show.n_files == 5 and show.soon_from == 4
    assert [r.key for r in rs].count(show.key) == 1 and rs[at + 1].work_id != show.work_id
    view = win.page_widgets["current"].view_model
    assert [ln.after for ln in view.lines if ln.kind == "soon"] == [at]
    tier, before, after, _near = drag.placement(rs, 2, at)             # without row 2: just after the show
    assert tier == "soon" and after == show.episodes[-1].id
    lst = lst_of(win)
    lst.scrollTo(lst.model().index(at, 0))
    settle()
    lift(win, at)
    lst.scrollToTop()
    settle()
    target = row_point(win, 1)
    move_global(win, target)
    release_global(win, target)
    op = calls(writer, "move")[0]
    assert op[1] == [e.id for e in show.episodes] and len(op[1]) == 5 and op[2]["tier"] == rs[0].tier
    assert rows_of(win)[1].key == show.key and rows_of(win)[1].soon_from is None     # at once, whole in one tier
    assert wait_until(lambda: win.moves.expect is None, 3)


def test_P_LF_16_nudges_around_a_show_the_soon_line_runs_through_move_beside_it_never_a_one_tier_nudge(world):
    """The store's nudge stays in one tier, and this show's files are in both: ↑ on it is a move before the row above,
    and ↓ on the row above it a move after its last file (in Soon) — never a nudge that moves half of it."""
    seed, win, writer, at = _soon_line_through_a_show(world, apply=False)
    rs = rows_of(win)
    show = rs[at]
    win.moves.nudge(show, -1)
    op = calls(writer)[-1]
    assert op[0] == "move" and op[1] == drag.ids_of(show) and len(op[1]) == 5
    assert op[2]["tier"] == "now" and op[2]["before_id"] == rs[at - 1].episodes[0].id
    win.moves._let_go(now=True)
    win.show_library(win.services.library.view() or win.page_widgets["current"].view_model)
    writer.calls.clear()
    rs = rows_of(win)
    win.moves.nudge(rs[at - 1], 1)
    op = calls(writer)[-1]
    assert op[0] == "move" and op[2]["tier"] == "soon" and op[2]["after_id"] == show.episodes[-1].id


def _sent_to_soon_lands_after_the_show(win, writer, show, moved):
    """B2-1: what is sent to Soon with the line inside a show lands after that show's last file — never at Soon's very
    top, between its NOW and Soon files (the show split again) — and the toast counts only NOW's files above it."""
    op = calls(writer, "move")[-1]
    assert op[1] == drag.ids_of(moved) and op[2]["tier"] == "soon"
    assert op[2]["before_id"] is None and op[2]["after_id"] == show.episodes[-1].id
    rs = rows_of(win)
    place = next(i for i, r in enumerate(rs) if r.key == moved.key)
    assert rs[place - 1].key == show.key                              # just below the show the line runs through
    now_files = sum(r.n_files for r in rs[:place]) - (show.n_files - show.soon_from)      # its Soon file isn't NOW's
    assert win.toasts.card.base == strings.DRAG_SOON.format(title=moved.title, n=place + 1, files=now_files)
    assert wait_until(lambda: win.moves.expect is None, 3)
    rs = rows_of(win)                                                 # the store's view, once the move landed
    show_now = next(r for r in rs if r.key == show.key)
    assert [r.key for r in rs].count(show.key) == 1 and show_now.soon_from == 4      # still one row, never split
    assert rs[rs.index(show_now) + 1].key == moved.key


def test_B2_1_a_drop_on_the_soon_well_lands_after_a_show_the_soon_line_runs_through(world):
    seed, win, writer, at = _soon_line_through_a_show(world)
    rs = rows_of(win)
    show, moved = rs[at], rs[1]
    lift(win, 1)
    point = well_point(win, "soon")
    move_global(win, point)
    release_global(win, point)
    _sent_to_soon_lands_after_the_show(win, writer, show, moved)


def test_B2_1_the_menus_soon_lands_after_a_show_the_soon_line_runs_through(world):
    seed, win, writer, at = _soon_line_through_a_show(world)
    rs = rows_of(win)
    show, moved = rs[at], rs[1]
    win.moves.menu_pick(moved, "soon")
    _sent_to_soon_lands_after_the_show(win, writer, show, moved)


def test_B2_1_soon_slot_is_the_one_rule_and_counts_only_now_files():
    """The pure rule the three callers share: with no show cut by the line, Soon's top (no anchor) and every file above
    it; with one, after its last file and its Soon files left out of the count."""
    Ep = namedtuple("Ep", "id")
    R = namedtuple("R", "key tier n_files episodes soon_from")

    def row(key, tier, ids, cut=None):
        return R(key, tier, len(ids), tuple(Ep(i) for i in ids), cut)
    plain = [row("a", "now", [1, 2]), row("b", "now", [3]), row("c", "soon", [4, 5])]
    assert drag.soon_slot(plain, 0) == (1, 1, None)
    cut = [row("a", "now", [1, 2]), row("b", "now", [3, 4, 5], cut=1), row("c", "soon", [6])]
    assert drag.soon_slot(cut, 0) == (1, 1, 5)                        # after the show's #5; its two Soon files out
    assert drag.soon_slot(cut, None) == (2, 3, 5)
    whole = cut[:2]                                                   # the show holds the whole of Soon
    assert drag.soon_slot(whole, 0) == (1, 1, 5)
    assert drag.soon_slot(cut, 1) == (1, 2, None)                     # the show itself sent: Soon's top, whole


def test_UX5_UX8_the_menu_never_offers_soon_on_a_soon_row_nor_a_journey_that_isnt_there(world):
    """UXDEBT-WINDOW 5: *Soon* on a row already in Soon moved nothing and still toasted (the picks' menu already left
    it out). 8: *See it in your journey* with no journey on disk — the header's *Journey ↗* hidden — opened nothing."""
    seed, win, writer = world()
    rs = rows_of(win)
    soon = next(r for r in rs if r.tier == "soon" and getattr(r, "soon_from", None) is None)
    names = [e[0] for e in win.moves.menu_entries(soon)]
    assert "soon" not in names and "up-next" in names
    now = next(r for r in rs[1:] if r.tier == "now" and getattr(r, "soon_from", None) is None)
    assert "soon" in [e[0] for e in win.moves.menu_entries(now)], "a Current row still goes to Soon"
    assert "journey" in [e[0] for e in win.moves.menu_entries(now)], "a window with no header: the door stays"
    door = QToolButton()                                              # the header's *Journey ↗*, as `_show_journey` sets it
    win.duties = SimpleNamespace(journey_button=door)
    try:
        door.setEnabled(False)                                        # no journey on disk
        assert "journey" not in [e[0] for e in win.moves.menu_entries(now)]
        door.setEnabled(True)                                         # one written: the door back, in both places
        assert "journey" in [e[0] for e in win.moves.menu_entries(now)]
    finally:
        win.duties = None


def test_the_menu_leaves_out_up_next_for_up_next_and_finished_for_splits_and_hatos_mix(world):
    seed, win, writer = world()
    rs = rows_of(win)
    names = [e[0] for e in win.moves.menu_entries(rs[4])]
    assert names == ["up-next", "soon", "goal", "finished", "journey"]
    assert [e[0] for e in win.moves.menu_entries(rs[0])] == ["soon", "goal", "journey"]       # Up Next, hato's mix
    split = next(r for r in rs if drag.split_first(rs, r))
    assert "finished" not in [e[0] for e in win.moves.menu_entries(split)]
    m = win.moves.menu(rs[4], win.mapToGlobal(QPoint(300, 300)))
    assert m.toolTipsVisible() and all(a.toolTip() for a in m.actions())
    assert [a.text() for a in m.actions()][-1] == strings.MENU_ITEMS["journey"][0]
    m.close()


def test_see_it_in_your_journey_opens_the_report_on_the_rows_next_episode(world, monkeypatch):
    # why (Sonic 2026-10-24, the stones' choice 1): "if you use the option on an episode to 'see in journey' it should
    # open up that one" — the ⋯ hands the opener the row's next episode, whose file the report opens on
    from app.qt import shell
    seed, win, writer = world()
    asked = []
    monkeypatch.setattr(win, "_open_journey", lambda *a, **kw: asked.append(kw))
    row = rows_of(win)[4]
    win.moves.menu_pick(row, "journey")
    ep = row.episodes[row.next_index]
    assert asked[-1]["episode"] == ep and asked[-1]["asked"] is True
    name = shell.journey_file(ep)
    assert name and name == ep.rel_path.replace("\\", "/").rsplit("/", 1)[-1]
    assert shell.journey_file(None) is None and shell.journey_file(ep._replace(rel_path=None)) is None


def test_a_show_with_every_episode_watched_opens_the_journey_on_its_first(world, monkeypatch):
    # why (Sonic 2026-10-24, JO-3): "a show with every episode watched opens on its FIRST episode" — never its last,
    # the row's own next (`next_index` falls back to the last); one rule for the ⋯ and Up Next's ↗
    from app.services import view_rows
    seed, win, writer = world()
    asked = []
    monkeypatch.setattr(win, "_open_journey", lambda *a, **kw: asked.append(kw))
    row = next(r for r in rows_of(win) if len(r.episodes) > 1)
    done = row._replace(episodes=tuple(e._replace(watched=True) for e in row.episodes),
                        next_index=len(row.episodes) - 1)
    win.moves.menu_pick(done, "journey")
    assert asked[-1]["episode"] == done.episodes[0] != done.episodes[done.next_index]
    assert view_rows.journey_episode(row) == row.episodes[row.next_index], "not all watched: its next one"
    assert view_rows.journey_episode(row._replace(episodes=())) is None


def test_the_menus_moves_reach_the_writer(world):
    seed, win, writer = world(apply=False)
    rs = rows_of(win)
    win.moves.menu_pick(rs[5], "up-next")
    op = calls(writer, "move")[-1]
    assert op[2]["before_id"] == rs[0].episodes[0].id and rows_of(win)[0].key == rs[5].key
    win.moves._let_go(now=True)
    win.show_library(win.services.library.view())
    rs = rows_of(win)
    win.moves.menu_pick(rs[4], "goal")
    assert calls(writer, "move")[-1][2]["end"] is True
    win.moves._let_go(now=True)
    win.show_library(win.services.library.view())
    rs = rows_of(win)
    win.moves.menu_pick(rs[4], "soon")
    assert calls(writer, "move")[-1][2]["tier"] == "soon"
    win.moves._let_go(now=True)
    win.show_library(win.services.library.view())
    rs = rows_of(win)
    win.moves.menu_pick(rs[4], "finished")
    assert calls(writer, "set_tier")[-1][1] == drag.ids_of(rs[4])


# --- a Done and the finish toast (A2 #1, #2) ------------------------------------------------------------------------- #
def test_a_done_marks_it_watched_and_names_the_next(world):
    seed, win, writer = world()
    rs = rows_of(win)
    row = rs[4]
    ep = row.episodes[0]
    win.moves.done(row, ep)
    assert calls(writer, "set_watched")[0] == ("set_watched", [ep.id], {"on": True})
    assert win.toasts.card.base == strings.DONE_NEXT.format(title=row.title, ep=ep.label,
                                                                next=row.episodes[1].label)


def test_a_watched_stone_turns_back(world):
    seed, win, writer = world()
    row = rows_of(win)[0]
    ep = next(e for e in row.episodes if e.watched)
    win.moves.done(row, ep)
    assert calls(writer, "set_watched")[0][2] == {"on": False}


# --- a8 (Sonic's alpha 7 try, 2026-10-31: "it lagged by at least a second before registering", more while a Generate
# ran): a stone's Done paints at once, ahead of the store, as a drop's order does — never after the write and the
# reader's next build. What a wrong answer would cost a learner: a click that seems to do nothing (they click again and
# turn it back), a stone that lights then goes dark as an older view comes in, an Undo that waits as the mark did, a
# stone left lit that the store never marked.
class MarkWriter(FakeWriter):
    """The recording writer whose Undo of a mark is written back into the stand-in library (as the store's undo does)
    and waits while the store is busy, as every command does; `refuse_undo` (E21) and `nothing` say so as the store's
    writer does (`landed_empty`, then a reread)."""

    def __init__(self, library=None, apply=True):
        super().__init__(library, apply)
        self.refuse_undo = False
        self.halted = False
        self._empty = []

    def newest(self):
        """`Writer.newest`: the newest saved — None while a command waiting before Ctrl+Z's could change the Undo
        stack (a move, a Done, an Undo); a background write (`auto`) never does (3.0.1 item 12)."""
        if any(not (isinstance(c, Change) and c.kw.get("auto")) for c, _label in self._waiting):
            return None
        return self.saved[-1] if self.saved else None

    def background(self):
        """A background write queued, as the cover scan's (`auto`): nobody's to undo, never among `saved`."""
        self.calls.append(("set_cover", [], {"auto": True}))
        self._waiting.append((Change("set_cover", [], auto=True), None))

    def stopped(self):
        return self.halted

    def landed_empty(self):
        out, self._empty = self._empty, []
        return out

    def free_one(self):
        """The store lets the oldest waiting command through; the rest (and what comes after) still wait."""
        change, label = self._waiting.pop(0)
        self._land(change, label)

    def undo(self, change=None, label=None):
        if not self.writable:                                         # E4: refused as it is handed over
            return None
        self.calls.append(("undo", [], {"change": change}))
        if self.stuck:
            self._waiting.append((("undo", change), label))
        else:
            self._undo_now(change, label)
        return len(self.calls)

    def _undo_now(self, change, label):
        done = change if change is not None else self.newest()
        if self.refuse_undo or done is None:
            self._empty.append(label)
            threading.Thread(target=self.on_note, args=(strings.MOVE_WORDS["cant_undo"],), daemon=True).start()
            threading.Thread(target=self.on_reread, daemon=True).start()
            return
        if done.op == "set_watched":
            self.library.commit(items=[{"id": i, "watched": 0 if done.kw["on"] else 1} for i in done.ids])
        self.saved.remove(done)
        self.undone.append(done)
        threading.Thread(target=self.on_undone, args=(done, label), daemon=True).start()

    def _land(self, change, label):
        if isinstance(change, tuple):
            self._undo_now(change[1], label)
            return
        if change.kw.get("auto"):                                     # (the store's `on_reread`, no `on_saved`)
            threading.Thread(target=self.on_reread, daemon=True).start()
            return
        if change.op in self.nothing:
            self._empty.append(label)
        super()._land(change, label)


def _lit(win, i, k=0):
    return rows_of(win)[i].episodes[k].watched


def _stored(seed, ep):
    return next(r for r in seed.library.items() if r["id"] == ep.id)["watched"]


def _gone_quiet(win):
    """The marks ahead let go, the store's own view on screen."""
    return wait_until(lambda: win.moves.expect_marks == {} and win.moves.tickets == [], 3)


def test_a8_a_done_lights_its_stone_at_once_while_the_store_is_busy_and_an_older_view_never_darkens_it(world):
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True                                               # another program holds the store
    old = win.page_widgets["current"].view_model
    row = old.rows[4]
    ep = row.episodes[0]
    win.moves.done(row, ep)                                           # no event loop turn: painted in the click itself
    now = rows_of(win)[4]
    assert now.episodes[0].watched and now.n_watched == row.n_watched + 1
    assert now.next_index == 1 and now.title_ep == row.episodes[1].label
    assert now.chips[0].watched and now.chips[1].next and now.string != row.string
    win.show_library(old)                                             # the reader's view from before the click
    assert _lit(win, 4)
    writer.free()
    assert _gone_quiet(win)
    stored = rows_of(win)[4]
    assert stored.episodes[0].watched
    for f in type(stored)._fields:                                    # one rule, both sides: every field
        assert getattr(stored, f) == getattr(now, f), f


def test_a8_a_view_begun_before_the_write_landed_and_shown_after_it_never_darkens_the_stone(world):
    """The reader builds one view at a time (0.7 s at 20,000 files): one it began before the write landed comes after
    it — the stone stays lit through it, and the store's next view takes over."""
    seed, win, writer = world(writer=MarkWriter)
    reader = win.services.library
    old = win.page_widgets["current"].view_model
    row = old.rows[4]
    writer.stuck = True
    win.moves.done(row, row.episodes[0])
    reader.hold()                                                     # the reader's next view waits
    writer.free()
    assert wait_until(lambda: win.moves.tickets == [], 3)             # saved
    win.show_library(old)                                             # that look's view, built before the write
    assert _lit(win, 4) and win.moves.expect_marks
    reader.release()
    assert _gone_quiet(win) and _lit(win, 4)
    assert _stored(seed, row.episodes[0]) == 1


def test_a8_the_undo_of_a_waiting_done_darkens_the_stone_at_once_and_stays_dark(world):
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert _lit(win, 4)
    win.toasts.card.buttons[0].click()                                # Undo, before the mark is saved
    assert not _lit(win, 4) and rows_of(win)[4].next_index == row.next_index
    writer.free()
    assert wait_until(lambda: writer.undone, 3) and _gone_quiet(win)
    assert not _lit(win, 4) and _stored(seed, row.episodes[0]) == 0


def test_a8_an_undo_asked_before_the_done_was_saved_stays_dark_while_it_waits_behind_the_saved_done(world):
    """The Done lands while its Undo still waits for the store: every view meanwhile shows the Done (the store has it),
    and the stone stays dark — the Undo's — until the Undo lands."""
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    win.toasts.card.buttons[0].click()                                # Undo, before the mark is saved
    writer.free_one()                                                 # the Done lands; its Undo waits behind it
    assert wait_until(lambda: _stored(seed, row.episodes[0]) == 1 and writer.pending() == 1, 3)
    other = rows_of(win)[2].episodes[0].id
    for on in (1, 0):                                                 # another program's changes: the store's views
        seed.library.commit(items=[{"id": other, "watched": on}])     # of the Done come, one after another
        assert wait_until(lambda: _lit(win, 2) == bool(on), 3)
    assert not _lit(win, 4) and win.moves.expect_marks
    writer.free()
    assert wait_until(lambda: writer.undone, 3) and _gone_quiet(win)
    assert not _lit(win, 4) and _stored(seed, row.episodes[0]) == 0


def test_a8_a_done_landing_as_nothing_with_its_undo_asked_stays_as_the_store_has_it(world):
    """Undo pressed before the Done was saved, then the Done lands as nothing: nothing to undo, the stone as it was
    before the Done (dark), never the Done's."""
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck, writer.nothing = True, {"set_watched"}
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    win.toasts.card.buttons[0].click()
    writer.free()
    assert wait_until(lambda: win.moves.expect_marks == {}, 3)
    settle(100)
    assert not _lit(win, 4) and _stored(seed, row.episodes[0]) == 0


def test_a8_up_nexts_own_done_paints_the_row_the_store_builds_and_reads_as_up_next(world):
    """Current's first row (Up next) reads its next file aloud: painted ahead, it reads the next one at once, as the
    store's own row then does — every field."""
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True
    row = rows_of(win)[0]
    ep = next(e for e in row.episodes if not e.watched)
    win.moves.done(row, ep)
    now = rows_of(win)[0]
    assert now.accessible != row.accessible and now.title_ep in now.accessible
    writer.free()
    assert _gone_quiet(win)
    stored = rows_of(win)[0]
    for f in type(stored)._fields:
        assert getattr(stored, f) == getattr(now, f), f


@pytest.mark.parametrize("how", ["toast", "ctrl_z"])
def test_a8_the_undo_of_a_saved_done_darkens_at_once_while_the_store_is_busy(world, how):
    """The toast's Undo and Ctrl+Z of a Done already saved: dark in the press, while the Undo waits for the store."""
    seed, win, writer = world(writer=MarkWriter)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert wait_until(lambda: writer.saved, 3) and _gone_quiet(win) and _lit(win, 4)
    writer.stuck = True
    if how == "toast":
        win.toasts.card.buttons[0].click()
    else:
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert not _lit(win, 4) and writer.pending() == 1                 # the Undo waits; its stone doesn't
    writer.free()
    assert wait_until(lambda: writer.undone, 3) and _gone_quiet(win)
    assert not _lit(win, 4) and _stored(seed, row.episodes[0]) == 0


def test_a8_ctrl_z_of_a_saved_done_darkens_at_once_behind_a_background_write(world):
    """3.0.1 item 12 (seen 2026-10-31): Ctrl+Z of a saved Done while a background write waits ahead of it (the cover
    scan's) — nothing queued can change what Ctrl+Z takes, so its stone goes dark in the press and the Undo the writer
    lands is that Done's (named, never the newest at landing). Before: lit until the store reached the Undo."""
    seed, win, writer = world(writer=MarkWriter)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert wait_until(lambda: writer.saved, 3) and _gone_quiet(win) and _lit(win, 4)
    done = writer.saved[-1]
    writer.stuck = True
    writer.background()
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert not _lit(win, 4) and writer.pending() == 2                 # behind the cover; its stone doesn't wait
    assert calls(writer, "undo")[-1][2] == {"change": done}
    writer.free()
    assert wait_until(lambda: writer.undone == [done], 3) and _gone_quiet(win)
    assert not _lit(win, 4) and _stored(seed, row.episodes[0]) == 0


def test_a8_ctrl_z_behind_a_write_that_goes_on_the_undo_stack_waits_and_takes_that_write(world):
    """What Ctrl+Z takes isn't known while a write that goes on the Undo stack waits before it (another Done, given
    without a ticket of the window's): nothing is painted ahead, and the Undo takes that newer write as it lands —
    never the saved Done before it (round 2, AD2-6's rule)."""
    seed, win, writer = world(writer=MarkWriter)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert wait_until(lambda: writer.saved, 3) and _gone_quiet(win)
    writer.stuck = True
    other = rows_of(win)[5].episodes[0]
    writer.set_watched([other.id], True)
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert _lit(win, 4) and calls(writer, "undo")[-1][2] == {"change": None}
    writer.free()
    assert wait_until(lambda: len(writer.undone) == 1, 3) and _gone_quiet(win)
    assert writer.undone[0].ids == [other.id] and _lit(win, 4) and _stored(seed, row.episodes[0]) == 1


def test_a8_an_undo_the_store_refuses_lights_the_stone_again(world):
    """E21: the Undo refused (the file changed since): the stone goes back as the store has it — lit — and the toast
    says why."""
    seed, win, writer = world(writer=MarkWriter)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert wait_until(lambda: writer.saved, 3) and _gone_quiet(win)
    writer.stuck, writer.refuse_undo = True, True
    win.toasts.card.buttons[0].click()
    assert not _lit(win, 4)
    writer.free()
    assert wait_until(lambda: _lit(win, 4) and win.moves.expect_marks == {}, 3)
    assert wait_until(lambda: win.toasts.card.base == strings.MOVE_WORDS["cant_undo"], 3)


def test_a8_a_done_that_lands_as_nothing_turns_its_stone_back(world):
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck, writer.nothing = True, {"set_watched"}
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert _lit(win, 4)
    writer.free()
    assert wait_until(lambda: not _lit(win, 4) and win.moves.expect_marks == {}, 3)


def test_a8_a_watched_stone_turned_back_goes_dark_at_once(world):
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True
    row = rows_of(win)[0]
    i = next(k for k, e in enumerate(row.episodes) if e.watched)
    win.moves.done(row, row.episodes[i])
    assert not _lit(win, 0, i) and rows_of(win)[0].n_watched == row.n_watched - 1
    writer.free()
    assert _gone_quiet(win) and not _lit(win, 0, i)


def test_a8_mark_many_lights_every_stone_at_once(world):
    """⋯'s *…and everything before it*: one command, every stone it marks lit in the press."""
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True
    i = next(k for k, r in enumerate(rows_of(win)) if len(r.episodes) > 4 and not any(e.watched for e in r.episodes))
    row = rows_of(win)[i]
    win.moves.done_many(row, list(row.episodes[:3]))
    assert [e.watched for e in rows_of(win)[i].episodes[:4]] == [True] * 3 + [False]
    assert rows_of(win)[i].next_index == 3
    writer.free()
    assert _gone_quiet(win) and [e.watched for e in rows_of(win)[i].episodes[:4]] == [True] * 3 + [False]


def test_a8_a_refused_done_paints_nothing(world):
    seed, win, writer = world(writer=MarkWriter)
    writer.writable = False                                           # a read-only store (E4): nothing is given
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert win.moves.expect_marks == {} and not _lit(win, 4)


def test_a8_a_writer_stopped_with_marks_waiting_lets_them_go(world):
    """A language switch or the quit stops the writer: what waits stays in its journal (it lands at the next start), and
    the marks ahead go with the window's order — nothing kept for a view that won't come."""
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    writer.halted = True
    assert wait_until(lambda: win.moves.expect_marks == {}, 3)


def test_a8_the_top_20_line_moves_with_the_mark_as_the_store_then_draws_it(world):
    """*Keep studying watched episodes* off (the default): a watched file stops counting, so a Done above the top-20
    line moves the line one file down — at the click, where the store's own view then draws it."""
    seed, win, writer = world(writer=MarkWriter)
    page = win.page_widgets["current"]
    top = next(ln for ln in page.view_model.lines if ln.kind == "top")
    assert not page.view_model.keep_watched and top.split is not None and top.after > 3
    writer.stuck = True
    row = rows_of(win)[3]
    win.moves.done(row, row.episodes[0])
    painted = next(ln for ln in page.view_model.lines if ln.kind == "top")
    assert (painted.after, painted.split) == (top.after, top.split + 1)
    writer.free()
    assert _gone_quiet(win)
    assert next(ln for ln in page.view_model.lines if ln.kind == "top") == painted


def test_a8_a_busy_stores_last_view_again_is_no_view_of_the_mark(world):
    """A read that fails publishes the last view again, marked busy (the reader's `_busy`): it was built before the
    write landed, so it never counts as the store's word — the stone stays lit through it."""
    seed, win, writer = world(writer=MarkWriter)
    reader = win.services.library
    old = win.page_widgets["current"].view_model
    row = old.rows[4]
    writer.stuck = True
    win.moves.done(row, row.episodes[0])
    reader.hold()
    writer.free()
    assert wait_until(lambda: win.moves.tickets == [], 3)
    win.show_library(old)                                             # the look begun before the write
    win.show_library(old._replace(busy=True))                         # then the store's read fails: the last again
    assert _lit(win, 4) and win.moves.expect_marks
    reader.release()
    assert _gone_quiet(win) and _lit(win, 4)


def test_a8_a_mark_lets_go_at_its_own_view_while_another_write_still_waits(world):
    """Each mark goes once the store's view has it — never kept until every write has landed (a mark kept on views that
    already show it costs a walk on every view)."""
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True
    a, b, c = rows_of(win)[2], rows_of(win)[3], rows_of(win)[4]
    win.moves.done(a, a.episodes[0])
    first = writer._waiting[0][1]                                     # a's ticket
    win.moves.done(b, b.episodes[0])
    writer.free_one()                                                 # a's Done lands; b's still waits
    assert wait_until(lambda: a.episodes[0].id not in win.moves.expect_marks, 3)
    assert b.episodes[0].id in win.moves.expect_marks and _lit(win, 2) and _lit(win, 3)
    win.moves.undo(first)                                             # a's Undo (saved: its own word), queued after b
    assert not _lit(win, 2)
    win.moves.done(c, c.episodes[0])                                  # and c's Done after that
    writer.free_one()                                                 # b lands
    writer.free_one()                                                 # a's Undo lands; c's Done still waits
    assert wait_until(lambda: a.episodes[0].id not in win.moves.expect_marks and _stored(seed, a.episodes[0]) == 0, 3)
    assert not _lit(win, 2) and c.episodes[0].id in win.moves.expect_marks
    writer.free()
    assert _gone_quiet(win) and not _lit(win, 2) and _lit(win, 3) and _lit(win, 4)


def test_a8_a_done_landed_as_nothing_lets_go_while_another_write_still_waits(world):
    """A Done that lands as nothing (another program marked the file meanwhile) goes at the next view — and one comes
    though another write still waits: the reader is asked for it at the word (flakes-2026-11-05 #4, its adversary's
    B1). The other program's own view came before the word, so no view would come by itself while b's Done waits."""
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck, writer.nothing = True, {"set_watched"}
    a, b = rows_of(win)[2], rows_of(win)[3]
    win.moves.done(a, a.episodes[0])
    win.moves.done(b, b.episodes[0])                                  # b's Done waits behind a's
    seed.library.commit(items=[{"id": a.episodes[0].id, "watched": 1}])   # another program, meanwhile
    settle(100)                                                       # its view is in before the writer's word
    writer.free_one()                                                 # a's lands as nothing; b's still waits
    assert wait_until(lambda: a.episodes[0].id not in win.moves.expect_marks, 3)
    assert _lit(win, 2) and b.episodes[0].id in win.moves.expect_marks and _lit(win, 3)
    writer.free()
    assert wait_until(lambda: win.moves.expect_marks == {}, 3)


def test_a8_a_done_another_program_already_made_lands_as_nothing_and_stays_lit(world):
    """The store's writer lands a Done as nothing when the file is already watched (another program marked it
    meanwhile): the stone stays lit — the store has it — never turned back on a guess."""
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck, writer.nothing = True, {"set_watched"}
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    seed.library.commit(items=[{"id": row.episodes[0].id, "watched": 1}])   # another program, meanwhile
    writer.free()
    assert wait_until(lambda: win.moves.expect_marks == {}, 3)
    settle(100)
    assert _lit(win, 4)


def test_a8_an_undo_refused_after_another_program_changed_the_file_shows_the_stores_own(world):
    """E21 with the file changed since by another program (un-watched): the Undo is refused and the stone shows what the
    store has (dark), never the Done's mark painted again."""
    seed, win, writer = world(writer=MarkWriter)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert wait_until(lambda: writer.saved, 3) and _gone_quiet(win) and _lit(win, 4)
    writer.stuck, writer.refuse_undo = True, True
    seed.library.commit(items=[{"id": row.episodes[0].id, "watched": 0}])   # another program un-watches it
    win.toasts.card.buttons[0].click()
    writer.free()
    assert wait_until(lambda: win.moves.expect_marks == {}, 3)
    settle(100)
    assert not _lit(win, 4) and _stored(seed, row.episodes[0]) == 0


@pytest.mark.parametrize("what", ["done", "undo"])
def test_a8_the_writer_idle_before_its_word_comes_lands_no_mark_early(world, what):
    """The writer is idle (nothing queued) a moment before its word reaches this thread: the settle's catch-all then
    lands no mark whose word is still to come — else two views built before the write, still on their way, would let
    the stone go dark and light again."""
    seed, win, writer = world(writer=MarkWriter)
    reader = win.services.library
    old = win.page_widgets["current"].view_model
    row = old.rows[4]
    if what == "undo":
        win.moves.done(row, row.episodes[0])
        assert wait_until(lambda: writer.saved, 3) and _gone_quiet(win)
        old = win.page_widgets["current"].view_model
        writer.stuck = True
        win.toasts.card.buttons[0].click()                            # the saved Done's Undo, waiting
    else:
        writer.stuck = True
        win.moves.done(row, row.episodes[0])
    painted = _lit(win, 4)
    reader.hold()
    writer.free()                                                     # landed; its word queued, not yet here
    win.moves._settled()                                              # the settle runs first
    win.show_library(old)                                             # two views built before the write
    win.show_library(old)
    assert _lit(win, 4) == painted
    reader.release()
    assert _gone_quiet(win) and _lit(win, 4) == painted


def test_a8_the_title_width_is_asked_again_for_the_painted_rows(world):
    """The one title width every row shares is worked out from the rows' strings: a mark below Up Next changes its
    row's string, so the painted view's width is that of the painted rows."""
    from app.services import view_rows
    seed, win, writer = world(writer=MarkWriter)
    writer.stuck = True
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    view = win.page_widgets["current"].view_model
    assert view.worst == view_rows.worst_needs(view.rows[1:])


def test_a8_a_mark_stays_on_its_file_when_the_row_holding_it_is_built_under_another_key(world):
    """The last Done joins a title's next part (L6.3) and a view comes with the row under its new key before the store
    has the mark: the stone stays lit — the marks follow their files, not the row they were painted on."""
    seed, win, writer = world(writer=MarkWriter)
    old = win.page_widgets["current"].view_model
    row = old.rows[4]
    writer.stuck = True
    win.moves.done(row, row.episodes[0])
    joined = old._replace(rows=tuple(r._replace(key="p-joined") if r.key == row.key else r for r in old.rows))
    win.show_library(joined)
    assert rows_of(win)[4].key == "p-joined" and _lit(win, 4)


def test_a8_an_undo_the_writer_refuses_at_once_shows_the_stores_own_again(world):
    """The store turned read-only after the Done was saved (E4): the toast's Undo is refused as it is handed over — the
    stone goes back to what the store has (lit) with the next view."""
    seed, win, writer = world(writer=MarkWriter)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert wait_until(lambda: writer.saved, 3) and _gone_quiet(win)
    writer.writable = False
    win.toasts.card.buttons[0].click()
    assert wait_until(lambda: _lit(win, 4) and win.moves.expect_marks == {}, 3)


def test_a8_the_title_width_is_asked_again_when_a_mark_moves_the_widest_need(world):
    """The one title width every row shares comes from the rows' strings: a Done whose row's string changes the
    widest need below Up Next is painted with the width the store's view then has."""
    from app.services import view_rows
    seed, win, writer = world(writer=MarkWriter)
    view = win.page_widgets["current"].view_model
    pick = None
    for k, r in enumerate(view.rows[1:], 1):
        ep = next((e for e in r.episodes if not e.watched), None)
        if ep is None or sum(not e.watched for e in r.episodes) < 2:
            continue
        rows_ = list(view.rows)
        rows_[k] = view_rows.marked(r, {ep.id: True})
        if view_rows.worst_needs(rows_[1:]) != view.worst:
            pick = (k, r, ep)
            break
    if pick is None:
        pytest.skip("no Done in the seed moves the widest need")
    k, r, ep = pick
    writer.stuck = True
    win.moves.done(r, ep)
    shown = win.page_widgets["current"].view_model
    assert shown.worst != view.worst and shown.worst == view_rows.worst_needs(shown.rows[1:])


def _all_but_one(seed, win, i):
    row = rows_of(win)[i]
    seed.library.commit(items=[{"id": e.id, "watched": 1} for e in row.episodes[:-1]])
    assert wait_until(lambda: sum(e.watched for e in rows_of(win)[i].episodes) == len(row.episodes) - 1, 3)
    return rows_of(win)[i]


def test_the_last_files_done_finishes_the_title_by_itself_through_the_finish_path(world):
    """L6.3 R3 (was: the offer, *finished with it?*): the seed's titles came in together, nothing of this one waits
    anywhere — the last file's Done marks it watched, then finishes it through the Finish path: the row leaves at
    once, one toast with Undo and *⏸ Leave its cards out* (FRICTION-WINDOW L5: no *Keep*)."""
    seed, win, writer = world()
    row = _all_but_one(seed, win, 4)
    win.moves.done(row, row.episodes[-1])
    assert [c[0] for c in calls(writer)] == ["set_watched", "set_tier"]
    assert calls(writer, "set_watched")[0][1] == [row.episodes[-1].id]
    assert calls(writer, "set_tier")[0][1] == drag.ids_of(row) and calls(writer, "set_tier")[0][2]["tier"] == drag.FINISHED
    assert row.key not in [r.key for r in rows_of(win)]
    card = win.toasts.card
    assert card.base == strings.DONE_FINISHED.format(n=len(row.episodes), title=row.title)
    # FRICTION-WINDOW L5 (54 b): *⏸ Leave its cards out* only for a title with cards (the seed's own record)
    carded = any(seed.library._cards.get(i) for i in drag.ids_of(row))
    assert [b.text() for b in card.buttons if not b.isHidden()] == [strings.TOAST_UNDO] + (
        [strings.DRAG_TAKE_OUT] if carded else [])


def test_the_last_files_done_on_a_splits_first_part_joins_it_forward_and_hatos_mix_only_marks(world):
    """L6.3 R1 (was: a plain *watched* toast, the row left behind every file watched): a split's first part joins
    the title's next part in Current, just before it (`ahead`), in one join after the mark. hato's mix only marks."""
    seed, win, writer = world()
    rs = rows_of(win)
    i = next(n for n, r in enumerate(rs) if drag.split_first(rs, r))
    target = next(r for r in rs if r.key != rs[i].key and r.work_id == rs[i].work_id)
    row = _all_but_one(seed, win, i)
    win.moves.done(row, row.episodes[-1])
    assert [c[0] for c in calls(writer)] == ["set_watched", "join"]
    join = calls(writer, "join")[0][2]
    assert join["piece_ids"] == [target.piece_id] + drag.pieces_of(row) and join["ahead"] is True
    assert win.toasts.card.base.startswith(strings.DONE_JOINED.split("{line}")[0])
    writer.calls.clear()
    row = _all_but_one(seed, win, 0)
    win.moves.done(row, row.episodes[-1])
    assert win.toasts.card.base == strings.DONE_ONE.format(title=row.title, ep=row.episodes[-1].label)


def click_hero_done(win):
    lst = lst_of(win)
    done = part_rect(lst, 0, "done")
    press(lst, done[1].center())
    release(lst, done[1].center())
    return done


def test_G3_2_up_next_done_with_every_file_watched_finishes_it_by_itself_and_undo_takes_it_back(world):
    """Up Next's ✓ Done did nothing once every file was watched (the click was swallowed). Since L6.3 it finishes the
    title by itself, as the last file's Done does (R3): nothing is marked (every file is watched already), the Finish
    path writes it, and the Finished toast's Undo takes it back."""
    seed, win, writer = world()
    moved = rows_of(win)[3]
    assert not drag.is_mix(moved) and not drag.split_first(rows_of(win), moved)
    lift(win, 3)
    move_global(win, row_point(win, 0))
    release_global(win, row_point(win, 0))                            # it is Up Next now
    assert rows_of(win)[0].key == moved.key
    seed.library.commit(items=[{"id": e.id, "watched": 1} for e in moved.episodes])
    assert wait_until(lambda: all(e.watched for e in rows_of(win)[0].episodes), 3)
    swallow_over(win)
    writer.calls.clear()
    done = click_hero_done(win)
    assert done[2] == strings.ROWS_DONE_ALL_TIP
    assert [c[0] for c in calls(writer)] == ["set_tier"]             # nothing marked: the finish alone
    op = calls(writer, "set_tier")[0]
    assert op[1] == drag.ids_of(moved) and op[2]["tier"] == "graduated"
    assert moved.key not in [r.key for r in rows_of(win)]
    assert win.toasts.card.base == strings.DONE_FINISHED.format(n=len(moved.episodes), title=moved.title)
    assert wait_until(lambda: any(c.op == "set_tier" for c in writer.saved) and win.moves.tickets == [], 3)
    change = next(c for c in writer.saved if c.op == "set_tier")
    win.toasts.card.buttons[0].click()                                # the Finished toast's Undo
    assert writer.undone == [change]


def test_G3_2_up_next_done_with_a_file_left_still_marks_it_watched_and_hatos_mix_all_watched_says_why(world):
    """The fix touches only the all-watched Done: with a file left, Done marks Up Next's next file watched as before.
    hato's mix never finishes, so its all-watched Done offers nothing and the bar says why."""
    seed, win, writer = world()
    hero = rows_of(win)[0]
    nxt = hero.episodes[hero.next_index]
    assert not nxt.watched
    click_hero_done(win)
    assert calls(writer, "set_watched")[0] == ("set_watched", [nxt.id], {"on": True})
    settle()
    seed.library.commit(items=[{"id": e.id, "watched": 1} for e in hero.episodes])
    assert wait_until(lambda: all(e.watched for e in rows_of(win)[0].episodes), 3)
    writer.calls.clear()
    done = click_hero_done(win)
    assert done[2] == strings.ROWS_DONE_ALL_MIX_TIP                   # its tip never promises Finished
    assert calls(writer) == []
    assert win.bar_line.full() == strings.WELL_UNLIT_MIX


def test_G3_2_up_next_done_on_a_splits_first_part_all_watched_joins_it_forward_never_to_finished(world):
    """A split's first part never finishes while a later part is in Current (its parts stay together): with every
    file watched, Up Next's Done joins it to that part (L6.3 R1) — one join, no mark, never a finish."""
    seed, win, writer = world()
    rs = rows_of(win)
    i = next(n for n, r in enumerate(rs) if drag.split_first(rs, r))
    moved = rs[i]
    lift(win, i)
    move_global(win, row_point(win, 0))
    release_global(win, row_point(win, 0))                            # the first part is Up Next now
    assert rows_of(win)[0].key == moved.key and drag.split_first(rows_of(win), rows_of(win)[0])
    seed.library.commit(items=[{"id": e.id, "watched": 1} for e in moved.episodes])
    assert wait_until(lambda: all(e.watched for e in rows_of(win)[0].episodes), 3)
    swallow_over(win)
    settle()
    writer.calls.clear()
    click_hero_done(win)
    assert [c[0] for c in calls(writer)] == ["join"]
    join = calls(writer, "join")[0][2]
    assert join["ahead"] is True and join["piece_ids"][1:] == drag.pieces_of(moved)
    shown = win.toasts.card.base if win.toasts.card is not None else None
    assert shown != strings.DONE_ALL.format(n=len(moved.episodes))   # no finish offered


def test_split_first_is_a_part_with_a_later_part_in_current(world):
    seed, win, writer = world()
    rs = rows_of(win)
    parts = [r for r in rs if sum(1 for o in rs if o.work_id == r.work_id) > 1]
    first, second = parts[0], parts[1]
    assert drag.split_first(rs, first) and not drag.split_first(rs, second)


# --- W-1 (D-W2): the stone while *Keep studying watched episodes* is off --------------------------------------------- #
# What a wrong answer would cost a learner: marking an episode watched takes its words off the list with nothing saying
# so (or saying so on every mark, or in every window of the same library again); the toast's button leading nowhere; an
# un-mark that doesn't say the words are back; the wording shown while the option is on, when nothing leaves the list.
def _keep_on(seed, win):
    """The library's option turned on (another window's write): the reader's next view carries it."""
    seed.library.commit(meta={"keep_watched": 1})
    assert wait_until(lambda: win.page_widgets["current"].view_model.keep_watched, 3)


def test_W1_the_first_mark_says_its_words_left_the_list_once_per_library_with_keep_studying_and_ok(world):
    seed, win, writer = world(hint_seen=False)
    row = rows_of(win)[4]
    ep = row.episodes[0]
    assert not win.services.settings.get().get("hints_seen")
    win.moves.done(row, ep)                                            # the first mark, the option off
    assert calls(writer, "set_watched") == [("set_watched", [ep.id], {"on": True})]
    card = win.toasts.card
    assert card.base == strings.DONE_LEFT.format(ep=ep.label)
    shown = [b for b in card.buttons if not b.isHidden()]
    assert [b.text() for b in shown] == [strings.TOAST_UNDO, strings.DONE_KEEP]      # UXDEBT-WINDOW 11: no *OK*
    assert [b.toolTip() for b in shown[1:]] == [strings.DONE_KEEP_TIP]
    assert list(win.services.settings.get()["hints_seen"]) == [hint_of(seed)]   # written once, with the library's id
    win.moves.done(row, row.episodes[1])                               # the next mark: today's toast, nothing written
    assert win.toasts.card.base == strings.DONE_NEXT.format(title=row.title, ep=row.episodes[1].label,
                                                                next=row.episodes[2].label)
    assert list(win.services.settings.get()["hints_seen"]) == [hint_of(seed)]


def test_W1_the_hint_seen_in_one_library_is_never_shown_there_again_but_another_library_shows_it(world):
    seed, win, _writer = world(hint_seen=False)
    win.services.settings.set({"hints_seen": ["keep_watched:another-library", hint_of(seed)]})
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert win.toasts.card.base == strings.DONE_NEXT.format(title=row.title, ep=row.episodes[0].label,
                                                                next=row.episodes[1].label)
    # *Start a fresh library* (review W-5): a new store id at a new epoch — the reader follows it, its own once
    seed.library.commit(meta={"store_id": "a-fresh-library"}, new_epoch=True)
    assert wait_until(lambda: win.services.library.store_id() == "a-fresh-library", 3)
    row = rows_of(win)[4]
    ep = next(e for e in row.episodes if not e.watched)
    win.moves.done(row, ep)
    assert win.toasts.card.base == strings.DONE_LEFT.format(ep=ep.label)
    assert list(win.services.settings.get()["hints_seen"])[-1] == "keep_watched:a-fresh-library"


@pytest.mark.parametrize("odd", [1, True, "keep_watched:standin-0001", {"x": 1}])
def test_W1_a_hand_edited_hints_seen_never_blocks_a_mark_and_is_written_back_clean(world, odd):
    """Review W-2: settings.json's `hints_seen` as a number, true, a text or a dict reads as none seen — the mark is
    written, the hint shown, and the value replaced by a clean list (never a text split into characters)."""
    seed, win, writer = world(hint_seen=False)
    win.services.settings.set({"hints_seen": odd})
    row = rows_of(win)[4]
    ep = row.episodes[0]
    win.moves.done(row, ep)
    assert calls(writer, "set_watched") == [("set_watched", [ep.id], {"on": True})]
    assert win.toasts.card.base == strings.DONE_LEFT.format(ep=ep.label)
    assert list(win.services.settings.get()["hints_seen"]) == [hint_of(seed)]


def test_W1_before_the_library_is_known_no_hint_is_shown_or_spent(world, monkeypatch):
    """Review W-3: until a read has found the library's id (the cached first screen), the hint waits — never keyed by
    the language, so it is never shown twice in one library."""
    _seed, win, writer = world(hint_seen=False)
    monkeypatch.setattr(win.services.library, "store_id", lambda: None)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert calls(writer, "set_watched")
    assert win.toasts.card.base == strings.DONE_NEXT.format(title=row.title, ep=row.episodes[0].label,
                                                                next=row.episodes[1].label)
    assert not win.services.settings.get().get("hints_seen")


def test_W1_a_video_waiting_for_its_subtitle_says_nothing_left_or_came_back_and_spends_no_hint(world):
    """Review W-6: a video still waiting for its subtitle is in no list, watched or not (`Store.schedule`): its mark
    and its un-mark say today's words and the once-per-library hint is kept for a mark that moves the list."""
    _seed, win, writer = world(hint_seen=False)
    row = rows_of(win)[4]
    ep = row.episodes[0]._replace(waiting=True)
    win.moves.done(row, ep)
    assert calls(writer, "set_watched")[-1] == ("set_watched", [ep.id], {"on": True})
    assert win.toasts.card.base == strings.DONE_NEXT.format(title=row.title, ep=ep.label,
                                                                next=row.episodes[1].label)
    assert not win.services.settings.get().get("hints_seen")
    win.moves.done(row, ep._replace(watched=True))
    assert win.toasts.card.base == strings.DONE_UNDONE.format(title=row.title, ep=ep.label)


def test_UX11_keep_studying_them_turns_the_option_on_at_once_and_its_undo_turns_it_off(world, monkeypatch):
    """UXDEBT-WINDOW 11: the hint's *Keep studying them* is the setting itself — Settings' one command
    (`Writer.set_options(keep_watched=)`), never a trip to Settings — and its toast's Undo turns it off again."""
    _seed, win, writer = world(hint_seen=False)
    options = []
    writer.set_options = lambda **kw: options.append(kw) or len(options)
    opened = []
    monkeypatch.setattr(win, "open_setting", lambda target: opened.append(target) or True)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    next(b for b in win.toasts.card.buttons if b.text() == strings.DONE_KEEP).click()
    assert options == [{"keep_watched": True}] and opened == [] and win.current_tab() != "settings"
    assert wait_until(lambda: win.toasts.card.base == strings.DONE_KEPT, 3)
    win.toasts.card.buttons[0].click()                                 # its Undo
    assert options == [{"keep_watched": True}, {"keep_watched": False}]


def test_UX11_a_refused_keep_says_why_and_never_says_it_is_on(world):
    """A store that can't be written refuses the option: the bar says so, no *on* toast."""
    _seed, win, writer = world(hint_seen=False)
    writer.set_options = lambda **kw: None
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    next(b for b in win.toasts.card.buttons if b.text() == strings.DONE_KEEP).click()
    assert win.bar_line.full() == strings.MOVE_NOT_SAVED and win.toasts.card.base != strings.DONE_KEPT


def test_W1_with_the_option_on_no_hint_and_the_un_mark_keeps_todays_words(world):
    seed, win, _writer = world(hint_seen=False)
    _keep_on(seed, win)
    row = rows_of(win)[4]
    win.moves.done(row, row.episodes[0])
    assert win.toasts.card.base == strings.DONE_NEXT.format(title=row.title, ep=row.episodes[0].label,
                                                                next=row.episodes[1].label)
    assert not win.services.settings.get().get("hints_seen")          # never shown: nothing written
    hero = rows_of(win)[0]
    ep = next(e for e in hero.episodes if e.watched)
    win.moves.done(hero, ep)
    assert win.toasts.card.base == strings.DONE_UNDONE.format(title=hero.title, ep=ep.label)


def test_W1_an_un_mark_while_off_says_its_words_are_back(world):
    _seed, win, writer = world()
    hero = rows_of(win)[0]
    ep = next(e for e in hero.episodes if e.watched)
    win.moves.done(hero, ep)
    assert calls(writer, "set_watched")[0][2] == {"on": False}
    assert win.toasts.card.base == strings.DONE_UNDONE_BACK.format(ep=ep.label)


def test_W1_the_stones_tip_says_a_mark_takes_the_words_off_only_while_the_option_is_off(world):
    seed, win, _writer = world()
    lst = lst_of(win)

    def tips():
        out = []
        for n, e in enumerate(lst.model().entries):
            if e[0] in (rows.HERO, rows.ROW):
                out += [p[2] for p in lst.delegate.parts(e, lst.visualRect(lst.model().index(n, 0)))
                        if p[0] == "stone"]
        return out
    line = strings.ROWS_STONE_LEAVES.strip()
    assert tips() and all(line in t.splitlines() for t in tips())
    assert all(t.splitlines()[-1].startswith("• Click to mark it") for t in tips())   # the click's words stay last
    _keep_on(seed, win)
    assert tips() and not any(line in t for t in tips())


def test_W1_the_drops_top_line_counts_by_the_stores_rule_as_the_reader_draws_it(world):
    """The hero's two watched episodes don't count while the option is off: the drop's own top line (`lines_for`)
    falls where the reader's falls, never two files lower (a row repainted twice at the drop)."""
    seed, win, _writer = world(apply=False)
    view = win.page_widgets["current"].view_model
    assert drag.lines_for(view, view.rows) == tuple(ln for ln in view.lines if ln.kind in ("top", "soon"))
    _keep_on(seed, win)
    view = win.page_widgets["current"].view_model
    assert drag.lines_for(view, view.rows) == tuple(ln for ln in view.lines if ln.kind in ("top", "soon"))


# --- files from Explorer and drags by item id ---------------------------------------------------------------------- #
_MIMES = []                                                            # (a drop event doesn't own its data)


def _drop_files(lst, paths, pos):
    """Files from Explorer, as Qt hands them: enter, move, then the drop."""
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    _MIMES.append(mime)
    copy, mods = Qt.DropAction.CopyAction, Qt.KeyboardModifier.NoModifier
    QApplication.sendEvent(lst.viewport(), QDragEnterEvent(pos, copy, mime, LEFT, mods))
    QApplication.sendEvent(lst.viewport(), QDragMoveEvent(pos, copy, mime, LEFT, mods))
    event = QDropEvent(QPointF(pos), copy, mime, LEFT, mods)
    QApplication.sendEvent(lst.viewport(), event)
    return event


def test_files_dropped_from_explorer_go_beside_the_row_under_the_hand(world, tmp_path):
    seed, win, writer = world(apply=False)
    lst = lst_of(win)
    path = tmp_path / "海辺の図書室 - 01.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,000\nこんにちは\n", encoding="utf-8")
    rs = rows_of(win)
    rect = lst.visualRect(lst.model().index(3, 0))
    _drop_files(lst, [str(path)], QPoint(rect.center().x(), rect.top() + 3))      # over row 3's upper half
    op = calls(writer, "insert_at")[0]
    assert op[2]["files"] == [str(path)] and op[2]["tier"] == rs[2].tier
    assert op[2]["after_id"] == rs[2].episodes[-1].id and op[2]["near"]
    assert win.toasts.card.base == strings.DRAG_ADDED.format(name=path.name, n=4)
    writer.writable = False
    _drop_files(lst, [str(path)], QPoint(rect.center().x(), rect.top() + 3))
    assert len(calls(writer, "insert_at")) == 1                        # E4: refused


def test_a_drag_by_item_id_from_goal_leaves_the_goal_well_out_and_lands_where_dropped(world):
    seed, win, writer = world(apply=False)
    goal_ids = [r["id"] for r in seed.items if r["tier"] == "goal"][:3]
    rs = rows_of(win)
    assert win.moves.begin_by_id(goal_ids, "goal", "海辺の図書室", row_point(win, 2))
    assert win.dock.wells == ("soon", "finished")
    assert win.moves.lst.parting.src is None
    target = row_point(win, 2)
    move_global(win, target)
    release_global(win, target)
    op = calls(writer, "move")[0]
    assert op[1] == goal_ids and op[2]["after_id"] == rs[1].episodes[-1].id


# --- AD-7 and AD-14: the footer's slot and the quiet marks -------------------------------------------------------- #
def test_AD7_a_line_said_takes_the_slot_over_the_failure_line_then_gives_it_back(world):
    seed, win, writer = world()
    win.bar_failure.set_full(strings.BAR_FAILURE_PREFIX + "analyzer: exit 2")
    win._paint_slot()
    assert win.bar_line.isHidden() and not win.bar_failure.isHidden()
    win.say(strings.JOURNEY_NONE_TIP)
    assert not win.bar_line.isHidden() and win.bar_failure.isHidden()
    assert win.bar_line.full() == strings.JOURNEY_NONE_TIP
    win._message_until = time.monotonic() - 1                          # its time is up
    win._paint_slot()
    assert win.bar_line.isHidden() and not win.bar_failure.isHidden()


def test_AD14_a_circles_hover_never_reads_a_providers_line_as_markup(world):
    # (alpha 3: Connect's line moved from its quiet mark ⇄ into Anki Miner's hover)
    from app.services import phase as P
    seed, win, writer = world()
    line = "Connect: <b>error</b> page"
    win.show_status(win.services.status.snapshot()._replace(connect=line))
    tip = win.phase.hover_text(P.MINER)
    assert "<b>error" not in tip and "&lt;b&gt;error" in tip


# --- L4: no stone hit before the sheet ---------------------------------------------------------------------------- #
def test_L4_without_the_stones_sheet_a_click_on_the_string_opens_the_row(world, monkeypatch):
    seed, win, writer = world()
    lst = lst_of(win)
    i = next(n for n, e in enumerate(lst.model().entries) if e[0] == rows.ROW and part_rect(lst, n, "stone"))
    at = part_rect(lst, i, "stone")[1].center()
    monkeypatch.setattr(stones, "get", lambda *a, **k: None)
    assert not [p for p in lst.delegate.parts(lst.model().entries[i], lst.visualRect(lst.model().index(i, 0)))
                if p[0] == "stone"]
    press(lst, at)
    release(lst, at)
    assert calls(writer) == [] and lst.model().open_key == lst.model().entries[i][1].key


# ================================================================================================================== #
# The real store: the writer, the numbers and the reader on one opener
# ================================================================================================================== #
from app import library_store as ls                                                  # noqa: E402
from app import settings_manager                                                     # noqa: E402
from tests.test_library_store_support import migrated                               # noqa: E402
from tests.test_services_moves import LockHolder, short_lock_wait, write_plan       # noqa: E402,F401


@pytest.fixture
def real(qapp):
    made = []

    def make(language="ja", plan=False):
        store = migrated(language)                                     # the outside writer's handle (another program)
        settings_manager.save_keys({"target_language": language})      # the window's language is its library's (P0)
        opener = moves_module.store_opener(language)
        plan_file = None
        if plan:
            plan_file = os.path.join(os.environ["SURASURA_TEST_ROOT"], "plan.json.gz")
            rels = [store.item(i)["rel_path"] for t in ("now", "soon", "goal") for i in store.ids(t)]
            tiers = [t for t in ("now", "soon", "goal") for _i in store.ids(t)]
            write_plan(plan_file, rels, tiers, language=language, n_words=400)
        held = []
        numbers = moves_module.Numbers(opener, language, plan_file=plan_file,
                                       on_change=lambda: held and held[0].refresh())
        reader = library_reader.LibraryReader(opener, language, numbers=numbers, poll=0.02)
        held.append(reader)
        reader.subscribe_moves(lambda _l, _v: numbers.resync())
        writer = moves_module.Writer(opener, language, journal_file=moves_module.journal_path(language),
                                     numbers=numbers, words=strings.MOVE_WORDS, retry=0.05)
        numbers.load()
        if plan:
            assert numbers.idle(60) and numbers.why() is None, numbers.why()
        services = shell.Services(library=reader, writer=writer)
        win = shell.open_window(qapp, services)
        win.resize(1280, 900)
        win.show()
        page = win.page_widgets["current"]
        assert wait_until(lambda: page.view_model is not None and page.view_model.state == "full", 15)
        made.append((win, services, store))
        return store, win, writer
    yield make
    for win, services, store in made:
        win.close()
        services.shutdown(2.0)
        store.close()


def _drop_in_list(win, src, to):
    lift(win, src)
    target = row_point(win, to)
    move_global(win, target)
    release_global(win, target)


def test_real_store_a_drop_lands_in_the_store_and_its_numbers_come_at_the_drop(real):
    store, win, writer = real(plan=True)
    rs = rows_of(win)
    moved = rs[3]
    numbers = writer.numbers
    v = numbers.version
    times = []
    t0 = time.perf_counter()
    _drop_in_list(win, 3, 1)
    assert wait_until(lambda: numbers.version > v, 5)
    table = numbers()[1]
    want = sum(table[e.id][2] for e in moved.episodes)

    def shown():
        row = next(r for r in rows_of(win) if r.key == moved.key)
        return row.n_new == want
    assert wait_until(shown, 5)
    times.append((time.perf_counter() - t0) * 1000)
    print(f"drop → its numbers on screen: {times[0]:.1f} ms")
    assert times[0] <= 250, times                                     # functional (a shared machine); RP-6 is 50 ms
    assert wait_until(lambda: writer.pending() == 0, 5)
    ids_now = store.ids(moved.tier)
    first = ids_now.index(moved.episodes[0].id)
    assert ids_now[first - 1] == rs[0].episodes[-1].id                # after Up Next's last file, as dropped


def test_real_store_E5_a_busy_store_queues_the_drop_says_saving_and_lands_it_when_freed(real, short_lock_wait):
    store, win, writer = real()
    rs = rows_of(win)
    moved = rs[3]
    holder = LockHolder(store.db_path)
    try:
        _drop_in_list(win, 3, 1)
        assert rows_of(win)[1].key == moved.key                       # kept where the hand left it
        assert wait_until(lambda: moved.key in lst_of(win).saving, 5)   # *saving…* after 300 ms
        assert writer.pending() == 1
        # journalled: a crash keeps it (the *saving* mark is told just before the journal is written)
        assert wait_until(lambda: os.path.exists(moves_module.journal_path("ja")), 5)
        assert rows_of(win)[1].key == moved.key
    finally:
        holder.release()
    assert wait_until(lambda: writer.pending() == 0 and not lst_of(win).saving, 10)
    ids_now = store.ids(moved.tier)
    assert ids_now[ids_now.index(moved.episodes[0].id) - 1] == rs[0].episodes[-1].id
    assert wait_until(lambda: win.moves.expect is None and rows_of(win)[1].key == moved.key, 5)


def test_real_store_E21_undo_after_an_outside_change_says_cant_undo(real):
    store, win, writer = real()
    rs = rows_of(win)
    moved = rs[3]
    _drop_in_list(win, 3, 1)
    assert wait_until(lambda: writer.can_undo() and not win.moves.tickets, 5)
    store.move(drag.ids_of(moved), "goal")                            # another program moves the same item since
    win.toasts.card.buttons[0].click()                                # the drop's Undo
    assert wait_until(lambda: win.toasts.card.base == strings.MOVE_WORDS["cant_undo"], 5)
    assert store.item(moved.episodes[0].id)["tier"] == "goal"         # nothing written over the change


def test_real_store_ctrl_z_puts_the_order_back(real):
    store, win, writer = real()
    rs = rows_of(win)
    before = store.ids(rs[3].tier)
    _drop_in_list(win, 3, 1)
    assert wait_until(lambda: writer.can_undo() and not win.moves.tickets, 5)
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert wait_until(lambda: store.ids(rs[3].tier) == before, 5)
    assert wait_until(lambda: [r.key for r in rows_of(win)] == [r.key for r in rs], 5)


def _with_cards(store, win, ids):
    """FRICTION-WINDOW L5: a card Connect made for the first of `ids` (`record_made`, the store's own record), read
    by the window's reader — its finish toast then offers *⏸ Leave its cards out*."""
    store.record_made(ids[0], [("海辺", [987_654_321])])
    reader = win.services.library
    assert wait_until(lambda: reader.has_cards(ids) and ids[0] in reader._cards, 10)


def test_real_store_finished_with_its_new_cards_taken_out(real):
    store, win, writer = real()
    moved = rows_of(win)[2]
    _with_cards(store, win, drag.ids_of(moved))
    lift(win, 2)
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)
    assert wait_until(lambda: all(store.item(i)["tier"] == "graduated" for i in drag.ids_of(moved)), 5)
    settle()
    win.toasts.card.buttons[1].click()                                # Take its new cards out
    assert wait_until(lambda: all(store.item(i)["in_learning_order"] == 0 for i in drag.ids_of(moved)), 5)


@pytest.mark.parametrize("how", ["keep", "out"])
def test_real_store_L5_a_title_with_no_cards_finishes_with_no_cards_line_or_button_whatever_the_setting(real, how):
    """FRICTION-WINDOW L5 (54 b, Sonic: "if the cards are in new arrivals, they have no cards anyway … just
    confusing"): a title the reader counted with no card finishes as *✓ {title} finished* with its Undo alone — even
    set to *Leave them out*, nothing is said or written of cards — and its finish by itself's *Why?* says nothing of
    cards either (UXDEBT-WINDOW row 4)."""
    store, win, writer = real()
    _finish_set(win, how)
    assert win.moves.finish_how() == how
    moved = rows_of(win)[2]
    reader = win.services.library
    assert not reader.has_cards(drag.ids_of(moved)), "the real store's seed: no card made"
    win.moves.to_finished(moved, done=True)
    card = win.toasts.card
    assert card.base == strings.DRAG_FINISHED.format(title=moved.title)
    assert [b.text() for b in card.buttons if not b.isHidden()] == [strings.TOAST_UNDO]
    assert win.moves.toasted.why.line == strings.WHY_DONE["finish_bare"]
    assert wait_until(lambda: all(store.item(i)["tier"] == "graduated" for i in drag.ids_of(moved)), 5)
    settle(150)
    assert all(store.item(i)["in_learning_order"] == 1 for i in drag.ids_of(moved)), "no cards write"


def test_real_store_files_dropped_from_explorer_are_copied_and_placed(real, tmp_path):
    store, win, writer = real()
    lst = lst_of(win)
    src = tmp_path / "海辺の図書室 第01話.srt"
    src.write_text("1\n00:00:01,000 --> 00:00:02,000\n海辺で本を読む\n", encoding="utf-8")
    rs = rows_of(win)
    rect = lst.visualRect(lst.model().index(2, 0))
    _drop_files(lst, [str(src)], QPoint(rect.center().x(), rect.top() + 3))
    copy = os.path.join(store.data_dir, ls.CONTENT_FOLDER, ls.show_of_name(src.name), src.name)   # (SRC K3)
    assert wait_until(lambda: os.path.exists(copy) and writer.pending() == 0, 10)
    ids_now = store.ids(rs[1].tier)
    after = ids_now[ids_now.index(rs[1].episodes[-1].id) + 1]
    assert store.item(after)["rel_path"].endswith(src.name)
    assert os.path.exists(src)                                         # the user's own file stays where it was


def test_real_store_a8_a_done_while_another_save_holds_the_store_lights_at_once_and_never_goes_dark(real,
                                                                                                    short_lock_wait):
    """a8 with the real writer and reader: another window's save holds the store (as the maintain step and the indexer
    do through a Generate) — the stone lights in the click, every view the page shows after it keeps it lit, and the
    row the store then builds is the painted one, field for field."""
    store, win, writer = real()
    page = win.page_widgets["current"]
    i, row = next((k, r) for k, r in enumerate(rows_of(win)) if k and sum(not e.watched for e in r.episodes) > 1)
    ep = next(e for e in row.episodes if not e.watched)
    shown, set_view = [], page.set_view

    def recorded(view):
        mine = next((r for r in view.rows if r.key == row.key), None)
        shown.append(None if mine is None else next(e.watched for e in mine.episodes if e.id == ep.id))
        return set_view(view)
    page.set_view = recorded
    holder = LockHolder(store.db_path)
    try:
        win.moves.done(row, ep)
        painted = rows_of(win)[i]
        assert next(e.watched for e in painted.episodes if e.id == ep.id) and writer.pending() == 1
    finally:
        holder.release()
    assert wait_until(lambda: store.item(ep.id)["watched"] == 1, 10)
    assert wait_until(lambda: win.moves.expect_marks == {} and writer.pending() == 0, 10)
    assert shown and all(shown), shown
    built = next(r for r in win.services.library.view().rows if r.key == row.key)
    for f in type(built)._fields:
        assert getattr(built, f) == getattr(painted, f), f


def test_real_store_the_quit_waits_for_a_queued_move(real, short_lock_wait):
    store, win, writer = real()
    rs = rows_of(win)
    moved = rs[3]
    holder = LockHolder(store.db_path)
    _drop_in_list(win, 3, 1)
    assert writer.pending() == 1
    win.close()                                                        # the window stays while the move waits
    assert win.isVisible() and win._quit == "waiting"
    assert win.bar_line.full() == strings.MOVE_WORDS["saving"]
    holder.release()
    assert wait_until(lambda: not win.isVisible(), 10)
    ids_now = store.ids(moved.tier)
    assert ids_now[ids_now.index(moved.episodes[0].id) - 1] == rs[0].episodes[-1].id


# --- round 2 (the adversary, the intent keeper, the mutants) ------------------------------------------------------- #
def test_AD2_1_letting_go_outside_the_window_gives_the_drag_up_and_writes_nothing(world):
    seed, win, writer = world()
    lst = lst_of(win)
    before = [e[1].key for e in lst.model().entries]
    lift(win, 3)
    move_global(win, row_point(win, 6))
    below = win.mapToGlobal(QPoint(win.width() // 2, win.height() + 120))       # off the window's bottom edge
    move_global(win, below)
    release_global(win, below)
    assert win.moves.running is None and calls(writer) == [] and writer.held == 0
    assert [e[1].key for e in lst.model().entries] == before


def test_AD2_2_a_view_landing_between_the_press_and_the_lift_lifts_nothing(world):
    seed, win, writer = world()
    lst = lst_of(win)
    at = title_point(lst, 4)
    press(lst, at)
    view = win.page_widgets["current"].view_model
    keys = [r.key for r in view.rows]
    keys[3], keys[4] = keys[4], keys[3]                                         # another row now stands there
    win.moves._show(drag.reordered(view, keys))
    move(lst, at + QPoint(0, theme.MOTION["drag-start-px"]))
    assert win.moves.running is None and writer.held == 0
    release(lst, at)
    assert calls(writer) == []


@pytest.mark.parametrize("which", ["split", "mix"])
def test_the_finished_tab_never_finishes_a_splits_first_part_or_hatos_mix(world, which):
    """(Mutants D09 / D10) The tab keeps the well's rule: a split's first part and hato's mix go back, with its tip."""
    seed, win, writer = world()
    rs = rows_of(win)
    i = next(n for n, r in enumerate(rs) if drag.split_first(rs, r)) if which == "split" else 0
    if which == "mix":
        assert drag.is_mix(rs[0])
    lift(win, i)
    tab = win.tab_buttons["finished"]
    at = tab.mapToGlobal(tab.rect().center())
    move_global(win, at)
    release_global(win, at)
    assert calls(writer) == [] and [r.key for r in rows_of(win)] == [r.key for r in rs]
    assert win.bar_line.full() == (strings.WELL_UNLIT_SPLIT if which == "split" else strings.WELL_UNLIT_MIX)


def test_a_release_on_another_rows_stone_marks_nothing(world):
    """(Mutant B02) A press on one stone let go on another row's stone: no click at all."""
    seed, win, writer = world()
    lst = lst_of(win)
    with_stone = [n for n, e in enumerate(lst.model().entries) if e[0] == rows.ROW and part_rect(lst, n, "stone")]
    i, j = with_stone[0], with_stone[1]
    press(lst, part_rect(lst, i, "stone")[1].center())
    release(lst, part_rect(lst, j, "stone")[1].center())
    assert calls(writer) == []


def test_a_press_on_a_button_never_starts_a_drag(world):
    """(Mutant B03) ✓ Done on Up Next pressed and moved 6 px: no lift, and no Done on a release elsewhere."""
    seed, win, writer = world()
    lst = lst_of(win)
    at = part_rect(lst, 0, "done")[1].center()
    press(lst, at)
    move(lst, at + QPoint(0, theme.MOTION["drag-start-px"] + 4))
    assert win.moves.running is None and writer.held == 0
    release(lst, at + QPoint(0, 200))
    assert calls(writer) == []


def test_E4_files_dropped_on_a_read_only_store_are_refused_with_the_reason(world, tmp_path):
    """(Mutant E02) The window refuses before the writer is asked, and says why."""
    seed, win, writer = world(apply=False)
    writer.writable, writer.why = False, "damaged"
    lst = lst_of(win)
    path = tmp_path / "海辺の図書室 - 01.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,000\nこんにちは\n", encoding="utf-8")
    rect = lst.visualRect(lst.model().index(3, 0))
    _drop_files(lst, [str(path)], QPoint(rect.center().x(), rect.top() + 3))
    assert calls(writer) == []
    assert win.bar_line.full() == strings.DRAG_REFUSED.format(reason=strings.READ_ONLY_REASONS["damaged"])


def test_AD2_5_ctrl_z_while_a_finished_choice_waits_takes_the_choice_back_never_given(world):
    seed, win, writer = world()
    writer.stuck = True
    lift(win, 5)
    at = well_point(win, "finished")
    move_global(win, at)
    release_global(win, at)
    settle()
    win.toasts.card.buttons[1].click()                                # *Take its new cards out*, waiting on the drop
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    writer.free()
    settle(150)
    assert calls(writer, "finish") == []                              # the newest — the choice — never given
    assert calls(writer, "set_tier") and None not in writer.undone    # the drop stands; nothing older undone


def test_AD2_6_ctrl_z_while_a_drop_waits_undoes_that_drop_as_it_lands_never_the_one_before(world):
    seed, win, writer = world()
    lift(win, 6)
    target = row_point(win, 2)
    move_global(win, target)
    release_global(win, target)
    assert wait_until(lambda: writer.saved, 3)
    settle(80)
    writer.stuck = True                                               # a busy store (or an Explorer copy running)
    lift(win, 5)
    target = row_point(win, 1)
    move_global(win, target)
    release_global(win, target)
    settle(80)
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert writer.undone == []                                        # asked: undone as it lands
    writer.free()
    assert wait_until(lambda: writer.undone, 3)
    assert writer.undone == [writer.saved[-1]] and writer.undone[0] is not writer.saved[0]


def test_R3_S2_a_lift_that_fails_lets_the_drag_go_and_holds_nothing(world, monkeypatch):
    seed, win, writer = world()
    lst = lst_of(win)

    def broken(*_a, **_k):
        raise RuntimeError("no picture")
    monkeypatch.setattr(drag.Ghost, "set_picture", broken)
    at = title_point(lst, 4)
    press(lst, at)
    move(lst, at + QPoint(0, theme.MOTION["drag-start-px"]))
    assert win.moves.running is None and writer.held == 0 and lst.parting is None
    seed.library.commit(items=[{"id": rows_of(win)[3].episodes[0].id, "watched": 1}])   # views still come in
    assert wait_until(lambda: rows_of(win)[3].episodes[0].watched, 3)


# ================================================================================================================== #
# LM11b G5: one show inside a group, all watched (GW-2 ⭐ A: the toast offers *Move {show} to Finished*)
# ================================================================================================================== #
from app.services import view_rows as vr                                            # noqa: E402
from tests import test_view_rows as tvr                                             # noqa: E402

SHOW_A, SHOW_B = "星降る街の小さな工房", "雲の上の郵便屋さん"


def _group_view(a_watched=2, b_watched=0, source=None):
    """A group (piece 10): SHOW_A Ep 1–3 (its first `a_watched` watched), SHOW_B Ep 7–8 (its first `b_watched`
    watched); under it 白銀の書庫番 Part 1 as a run of its own. `source` "hato": the group's first show under hato's
    folder (hato's mix)."""
    tvr.WORKS.clear()
    tvr.work(1, SHOW_A)
    tvr.work(2, SHOW_B)
    tvr.work(3, "白銀の書庫番", media="lightnovel")
    folder = "HighPriority/Hato/" if source == "hato" else "HighPriority/"
    a = {k: {"watched": int(k < a_watched), "rel_path": folder + n} for k, n in enumerate(tvr.eps(SHOW_A, 1, 3))}
    b = {k: {"watched": 1} for k in range(b_watched)}
    items = tvr.items_of([("now", 1, 10, tvr.eps(SHOW_A, 1, 3), a), ("now", 2, 10, tvr.eps(SHOW_B, 7, 8), b),
                          ("now", 3, 11, ["白銀の書庫番 01 章.epub"], {0: {"source_type": "epub"}})])
    pieces = {10: {"id": 10, "title": None, "kind": "group"}, 11: {"id": 11, "title": None, "kind": "run"}}
    return vr.build(items, dict(tvr.WORKS), {"mine_line": 20}, pieces=pieces)


def test_item12_the_drops_top_line_never_counts_a_video_waiting_for_its_subtitle():
    """3.0.1 item 12: the drop's own top line (`lines_for`) and *in the top* (`topped`) count a file as the store does
    (`view_rows.counts_toward_top`): a video waiting for its subtitle (SRC W1b) is never one of the top 20, so the line
    falls where the reader's falls and the painted rows are the reader's."""
    tvr.WORKS.clear()
    tvr.work(1, SHOW_A)
    waiting = {k: {"availability": "waiting", "rel_path": f"HighPriority/{SHOW_A} - {k + 1:02d}.mkv"} for k in (2, 5)}
    items = tvr.items_of([("now", 1, 10, tvr.eps(SHOW_A, 1, 30), waiting)])
    view = vr.build(items, dict(tvr.WORKS), {"mine_line": 20})
    top = next(ln for ln in view.lines if ln.kind == "top")
    assert top.split == 22                              # 20 files that count, and the two waiting among them
    assert drag.lines_for(view, view.rows) == tuple(ln for ln in view.lines if ln.kind in ("top", "soon"))
    assert drag.topped(view, list(view.rows)) == (list(view.rows), [])


def test_item12_a_done_painted_ahead_reads_the_top_and_draws_its_line_as_the_store_will():
    """A Done that takes a file out of the top (keep-watched off) — the 21st comes in at once (*in the top*, as the
    store's next build has it: `_with_marks` → `topped`); and with only 20 files that count after an un-watch, the line
    the store draws (19 before: none) is drawn at once too (`lines_for` at the view's `mine_line`)."""
    tvr.WORKS.clear()
    tvr.work(1, SHOW_A)
    items = tvr.items_of([("now", 1, 10, tvr.eps(SHOW_A, 1, 25), {})])
    view = vr.build(items, dict(tvr.WORKS), {"mine_line": 20})
    first = view.rows[0].episodes[0]
    ctl = type("C", (), {"expect_marks": {first.id: [True, None, None, view.rows[0].key]}})()
    ctl._holding = lambda v: drag.DragController._holding(ctl, v)
    shown = drag.DragController._with_marks(ctl, view)
    stored = vr.build({**items, first.id: dict(items[first.id], watched=1)}, dict(tvr.WORKS), {"mine_line": 20})
    assert [e.in_top for e in shown.rows[0].episodes] == [e.in_top for e in stored.rows[0].episodes]
    assert shown.rows[0].episodes[20].in_top and shown.lines == tuple(
        ln for ln in stored.lines if ln.kind in ("top", "soon"))
    # 19 that count (one watched of 20): no line; the un-watch brings the 20th — the line at once
    few = tvr.items_of([("now", 1, 10, tvr.eps(SHOW_A, 1, 20), {0: {"watched": 1}})])
    view = vr.build(few, dict(tvr.WORKS), {"mine_line": 20})
    assert not any(ln.kind == "top" for ln in view.lines)
    first = view.rows[0].episodes[0]
    ctl.expect_marks = {first.id: [False, None, None, view.rows[0].key]}
    shown = drag.DragController._with_marks(ctl, view)
    stored = vr.build({**few, first.id: dict(few[first.id], watched=0)}, dict(tvr.WORKS), {"mine_line": 20})
    assert any(ln.kind == "top" for ln in stored.lines)
    assert shown.lines == tuple(ln for ln in stored.lines if ln.kind in ("top", "soon"))


def _show_group(win, **kw):
    """The group's view shown in the window (the fake writer writes nothing back: no reader view replaces it)."""
    win.moves._show(_group_view(**kw))
    for _ in range(5):
        QApplication.processEvents()
    return rows_of(win)[0]


def _shown_buttons(card):
    return [b.text() for b in card.buttons if not b.isHidden()]


def test_LM11b_G5_the_whole_group_watched_offers_the_rows_own_finish(world):
    """Every show of the group watched by this Done: the row's own toast (*All 5 watched*), its *Move to Finished*
    taking the whole row — never the one show's offer."""
    seed, win, writer = world(apply=False)
    row = _show_group(win, a_watched=3, b_watched=1)
    win.moves.done(row, row.episodes[-1])
    card = win.toasts.card
    assert card.base == strings.DONE_ALL.format(n=5)
    assert _shown_buttons(card) == [strings.TOAST_UNDO, strings.DONE_MOVE_FINISHED]
    settle()
    card.buttons[1].click()
    assert calls(writer, "set_tier")[0][1] == drag.ids_of(row)
    assert row.key not in [r.key for r in rows_of(win)]


def test_LM11b_G5_a_show_with_a_file_left_hatos_mix_a_run_and_a_cache_from_before_offer_no_show_finish():
    """`drag.show_finished` (pure): offered only for a group's show whose every other episode is watched while another
    show still waits; never for hato's mix (it never finishes), a run (the store makes a group of one show a run: its
    last Done is the row's own finish), or episodes from a cache from before (no show to name)."""
    row = _group_view(a_watched=2).rows[0]
    a = [e for e in row.episodes if e.work_id == 1]
    assert drag.show_finished(row, a[-1]) == (SHOW_A, [e.id for e in a])
    assert drag.show_finished(_group_view(a_watched=1).rows[0], a[-1]) is None           # SHOW_A's Ep 2 still waits
    mix = _group_view(a_watched=2, source="hato").rows[0]
    assert mix.source == "hato" and drag.show_finished(mix, mix.episodes[2]) is None
    assert drag.show_finished(row._replace(group=False), a[-1]) is None
    old = row._replace(episodes=tuple(e._replace(work_id=None, show=None) for e in row.episodes))
    assert drag.show_finished(old, old.episodes[2]) is None
    every = _group_view(a_watched=3, b_watched=1).rows[0]
    assert drag.show_finished(every, every.episodes[-1]) is None                         # all of it: the row's own


def _real_group(real):
    """The real store: Current's first two shows grouped into one row, the first's Ep 1–3 watched; its Ep 4 marked
    (the Done). -> (store, win, writer, the first show's row, the second's, the group row before the Done)."""
    store, win, writer = real()
    rs = rows_of(win)
    first, second = rs[0], rs[1]
    store.group(piece_ids=[first.piece_id, second.piece_id])
    assert wait_until(lambda: rows_of(win)[0].group, 5)
    store.set_watched(drag.ids_of(first)[:-1])
    assert wait_until(lambda: rows_of(win)[0].n_watched == 3, 5)
    row = rows_of(win)[0]
    last = next(e for e in row.episodes if e.id == drag.ids_of(first)[-1])
    win.moves.done(row, last)
    return store, win, writer, first, second, row


def _holding(win, ids):
    return next((r for r in rows_of(win) if [e.id for e in r.episodes] == ids), None)


def test_real_store_LM11b_G5_a_show_finished_inside_a_group_lands_in_finished_under_its_own_name(real, monkeypatch):
    """GW-2 ⭐ A on the real store: the first show's last episode marked while the second's wait — its watched written
    as any Done and the toast offers *Move <show> to Finished*. Pressed: only its four ids go, in one call, with the
    Finished toast's *⏸ Leave its cards out* (D14, L5); they land in Finished as a run of their own show, and
    Current's row holds the second show's four, built by the view's own rule (its cover and work the second show's).
    Wrong, a finished show would sit in Current until the whole group is done — or the press would finish the second
    show unwatched too."""
    store, win, writer, first, second, row = _real_group(real)
    a, b = drag.ids_of(first), drag.ids_of(second)
    _with_cards(store, win, a)
    show = row.episodes[3].show
    card = win.toasts.card
    assert card.base == strings.DONE_SHOW_IN_GROUP.format(show=show, n=4)
    assert _shown_buttons(card) == [strings.TOAST_UNDO, strings.DONE_MOVE_SHOW_FINISHED.format(show=show)]
    assert card.buttons[1].toolTip() == strings.DONE_MOVE_SHOW_FINISHED_TIP.format(show=show, n=4)
    assert wait_until(lambda: store.item(a[-1])["watched"] == 1, 5)
    tiers = []
    monkeypatch.setattr(writer, "set_tier", lambda ids, tier, label=None, real=writer.set_tier:
                        tiers.append((list(ids), tier)) or real(ids, tier, label=label))
    settle()
    card.buttons[1].click()
    assert tiers == [(a, drag.FINISHED)]
    assert wait_until(lambda: all(store.item(i)["tier"] == "graduated" for i in a), 5)
    assert {store.item(i)["work_id"] for i in a} == {first.work_id}
    assert len({store.item(i)["piece_id"] for i in a}) == 1                  # one run, its own show's
    assert all(store.item(i)["tier"] == "now" for i in b)
    assert wait_until(lambda: win.moves.expect is None and _holding(win, b) is not None, 5)
    kept = _holding(win, b)
    assert (kept.work_id, kept.cover.work_id, kept.group) == (second.work_id, second.work_id, False)
    assert not any(set(a) & {e.id for e in r.episodes} for r in rows_of(win))
    assert win.toasts.card.base == strings.DRAG_FINISHED.format(title=show)
    win.toasts.card.buttons[1].click()                                # Leave its new cards out
    assert wait_until(lambda: all(store.item(i)["in_learning_order"] == 0 for i in a), 5)
    assert all(store.item(i)["in_learning_order"] == 1 for i in b)


def test_real_store_LM11b_G5_while_the_store_is_busy_the_row_is_the_readers_own_and_a_stale_view_is_held(
        real, short_lock_wait):
    """The press while another program holds the store: the finish waits in the writer's queue (*saving…*), but the
    row on screen is already the second show's alone — built by the reader by the view's own rule (`expect`): its
    work, cover and status the second show's, never the group's old ones for as long as the store stays busy. A view
    still holding the first show's episodes is held. Released: the finish lands and the same row stands."""
    store, win, writer, first, second, row = _real_group(real)
    a, b = drag.ids_of(first), drag.ids_of(second)
    assert wait_until(lambda: store.item(a[-1])["watched"] == 1 and writer.pending() == 0, 5)
    settle()
    before = win.page_widgets["current"].view_model
    holder = LockHolder(store.db_path)
    try:
        win.toasts.card.buttons[1].click()
        assert win.moves.view_in(before) is None                       # still holding the first show: held
        assert wait_until(lambda: _holding(win, b) is not None, 5)
        kept = _holding(win, b)
        assert (kept.work_id, kept.cover.work_id, kept.title) == (second.work_id, second.work_id, second.title)
        assert kept.status == second.status
        settle(400)
        assert writer.pending() == 1 and all(store.item(i)["tier"] == "now" for i in a)
        assert _holding(win, b) is not None                            # past the settle: still the reader's own row
    finally:
        holder.release()
    assert wait_until(lambda: all(store.item(i)["tier"] == "graduated" for i in a), 10)
    assert wait_until(lambda: win.moves.expect is None and not win.moves.reader._expected, 5)
    assert _holding(win, b) is not None and not any(set(a) & {e.id for e in r.episodes} for r in rows_of(win))


# --- LM11b review fix round (package B): the settle and the reader's build of a show taken off ------------------- #
def _finish_show_stuck(world, monkeypatch):
    """A group shown, the store busy (the fake writer's commands wait), *Move SHOW_A to Finished* given -> (win, writer,
    the reader's `expect` calls)."""
    _seed, win, writer = world(apply=False)
    row = _show_group(win, a_watched=2)
    told = []
    monkeypatch.setattr(win.moves.reader, "expect", lambda tiers: told.append(tiers))
    writer.stuck = True
    a = [e.id for e in row.episodes if e.work_id == 1]
    win.moves.finish_show(row, SHOW_A, a)
    assert writer.pending() == 1 and told == [{i: drag.FINISHED for i in a}]
    return win, writer, told


def test_LM11b_H_T1_a_writer_stopped_with_moves_left_ends_the_settle_and_lets_the_readers_build_go(world, monkeypatch):
    """H-T1: the settle waits while the writer has moves pending — unbounded by design (a busy store's moves are queued,
    never dropped) — but a writer stopped (a language switch, the quit) lands nothing more here: the settle ends, the
    window's order is let go and the reader's build of the show taken off goes with it. Wrong, the timer ticked for
    good and the reader kept building the show in Finished."""
    win, writer, told = _finish_show_stuck(world, monkeypatch)
    moves = win.moves
    settle(drag.D["settle-ms"] * 2)
    assert moves._settle.isActive() and told[-1] is not None          # waiting on the busy store, as designed
    writer.stopped = lambda: True                                    # let go: its move stays in its journal
    settle(drag.D["settle-ms"] * 3)
    assert not moves._settle.isActive() and moves.expect is None and told[-1] is None


def test_LM11b_H_T1_a_closed_controller_stops_its_settle_and_a_late_tick_shows_nothing(world, monkeypatch):
    """H-T1: the window lets its controller go (its close, a language switch): the settle stops at once, and a tick
    already queued past it shows nothing of that controller's."""
    win, writer, told = _finish_show_stuck(world, monkeypatch)
    moves = win.moves
    shown = []
    monkeypatch.setattr(moves, "_show", lambda view: shown.append(view))
    moves.close()
    assert not moves._settle.isActive()
    moves._settled()
    assert shown == [] and not moves._settle.isActive()


def test_LM11b_H_C3_another_command_landing_as_nothing_never_lets_the_readers_build_go_before_its_own_lands(
        world, monkeypatch):
    """H-C3: a command that landed as nothing (`on_reread`) while the show's finish still waits for the busy store lets
    the window's order go, never the reader's build of the show in Finished: the show stays off the group row until its
    own command lands — then it goes. Wrong, the show came back into the group before its finish landed."""
    win, writer, told = _finish_show_stuck(world, monkeypatch)
    moves = win.moves
    moves._reread()                                                   # the other command's answer: nothing to change
    assert writer.pending() == 1 and told[-1] is not None
    writer.free()                                                     # the finish lands
    assert wait_until(lambda: told[-1] is None and not moves.tickets, 3)


def test_LM11b_H_C3_the_finish_landing_as_nothing_lets_the_readers_build_go_though_another_command_still_waits(
        world, monkeypatch):
    """H-C3, the other side: the show's own finish lands as nothing (the store had nothing to change) while another
    command still waits for the busy store — the reader's build of the show in Finished goes now, never only once the
    queue is empty. Wrong, the show stayed off its group row for as long as the other command waited."""
    win, writer, told = _finish_show_stuck(world, monkeypatch)
    moves = win.moves
    writer.move([987001], "goal")                                     # another command, waiting behind it
    change, ticket = writer._waiting.pop(0)                           # the finish's own answer: nothing to change
    writer.nothing.add(change.op)
    monkeypatch.setattr(writer, "landed_empty", lambda: [ticket], raising=False)
    writer._land(change, ticket)
    assert wait_until(lambda: told[-1] is None, 3)
    assert writer.pending() == 1 and ticket not in moves.tickets


def test_LM11b_two_shows_finished_in_a_row_inside_one_group_both_stay_off_its_row_while_the_store_is_busy(
        world, monkeypatch):
    """A group of three shows, two of them watched through: *Move {show} to Finished* on each while the store is busy —
    the window takes both off the group's row and the reader is told both are going to Finished. Wrong, the second
    press replaced the first's: the first show came back onto the group's row while its finish still waited."""
    _seed, win, writer = world(apply=False)
    third = "風待ちの灯台守"
    tvr.WORKS.clear()
    tvr.work(1, SHOW_A)
    tvr.work(2, SHOW_B)
    tvr.work(5, third)
    done = {0: {"watched": 1}, 1: {"watched": 1}}
    items = tvr.items_of([("now", 1, 10, tvr.eps(SHOW_A, 1, 2), done), ("now", 5, 10, tvr.eps(third, 1, 2), done),
                          ("now", 2, 10, tvr.eps(SHOW_B, 7, 8), {})])
    view = vr.build(items, dict(tvr.WORKS), {"mine_line": 20}, pieces={10: {"id": 10, "title": None, "kind": "group"}})
    win.moves._show(view)
    for _ in range(5):
        QApplication.processEvents()
    row = rows_of(win)[0]
    assert row.group
    a = [e.id for e in row.episodes if e.work_id == 1]
    c = [e.id for e in row.episodes if e.work_id == 5]
    told = []
    monkeypatch.setattr(win.moves.reader, "expect", lambda tiers: told.append(tiers))
    writer.stuck = True
    win.moves.finish_show(row, SHOW_A, a)
    win.moves.finish_show(row, third, c)
    assert writer.pending() == 2
    assert win.moves.expect_off[row.key] == frozenset(a + c)
    assert told[-1] == {i: drag.FINISHED for i in a + c}


def test_LM11b_a_landed_show_finish_leaves_nothing_behind_for_the_next_move(world, monkeypatch):
    """The show taken off its row is the window's order while its finish waits, and goes with it: once it landed, the
    next move the window makes ahead of the store shows a view that holds that show's episodes again (an Undo of the
    finish), never holding it back for a show it no longer takes off. Wrong, every view was held until that move
    settled."""
    win, writer, told = _finish_show_stuck(world, monkeypatch)
    moves = win.moves
    writer.free()
    assert wait_until(lambda: told[-1] is None and moves.expect is None and not moves.tickets, 3)
    view = _group_view(a_watched=2)                                   # the group holding SHOW_A's episodes again
    moves._ahead(view)                                                # the next move, ahead of the store
    assert moves.view_in(view) is not None


def test_LM11b_a_settle_reached_while_a_drag_runs_keeps_the_held_view_under_the_hand(world):
    """E6: the settle of an earlier move can come while the next drag runs — the reader's view it held stays held (the
    rows under the hand never change), shown at the drop. Wrong, the held view was shown mid-drag."""
    _seed, win, _writer = world()
    lift(win, 3)
    moves = win.moves
    shown = win.page_widgets["current"].view_model
    view = shown._replace(rows=shown.rows[::-1])
    moves.held = view
    moves._let_go()
    assert moves.held is view and win.page_widgets["current"].view_model is shown
    moves.cancel()


def test_LM11b_every_write_landed_asks_the_reader_for_the_stores_own_view_again(world, monkeypatch):
    """AD2-4: once every write landed the settle asks the reader to publish the store's view again — changed or not —
    so a row the store placed otherwise than the window drew it comes back to where it is. Wrong, the window kept its
    own drawing."""
    _seed, win, writer = world()
    asked = []
    monkeypatch.setattr(win.moves.reader, "republish", lambda: asked.append(1))
    rs = rows_of(win)
    win.moves.nudge(rs[3], 1)
    assert calls(writer)
    assert wait_until(lambda: asked and win.moves.expect is None, 5)


LANDING_ARGS = {"on_saved": (None, None), "on_undone": (None, None), "on_saving": (False,), "on_reread": (),
                "on_note": ("Saved",)}                  # each writer callback as `moves.Writer` calls it


def test_round8_a_write_landing_after_the_window_closed_and_was_deleted_tells_no_one_and_never_a_deleted_relay(qapp):
    """Round 8's native crash (`--all` at 46e9dc1, in test_finished): the window's close never let the writer's callbacks
    go, so a write landing after the window was deleted (the quit's last moves, on the writer's thread) emitted on a
    relay deleted with it — an access violation when the deletion met the emit. The close now lets go of every writer
    callback and the reader's `subscribe_gone` (`MovesController.unwire`, as a language switch does). Red first: the
    landing called the deleted relay (RuntimeError here, deterministically; a crash under load)."""
    from PyQt6.QtCore import QCoreApplication
    seed = window_seed.build()
    writer = FakeWriter(seed.library)
    win, services = open_window(qapp, seed, writer)
    reader = services.library
    assert writer.on_saving is not None and reader._gone_subscribers           # wired while the window is open
    win.close()
    win.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QApplication.processEvents()
    told = []
    errors = []

    def land():                                                     # the writer's own thread, as `_landed` calls them
        for name in drag.WRITER_CALLBACKS:
            try:
                getattr(writer, name)(*LANDING_ARGS[name])
                told.append(name)
            except Exception as e:
                errors.append((name, e))
        try:
            reader._tell_gone(["gone-item"])
        except Exception as e:
            errors.append(("gone", e))
    t = threading.Thread(target=land)
    t.start()
    t.join(5)
    QApplication.processEvents()
    assert errors == [] and len(told) == len(drag.WRITER_CALLBACKS)
    assert all(getattr(writer, name) is drag._no_callback for name in drag.WRITER_CALLBACKS)
    assert reader._gone_subscribers == []                            # the reader tells it no more
    services.shutdown(0.5)


def test_round8_a_write_landing_after_the_window_was_deleted_without_its_close_is_dropped_at_the_gate(qapp):
    """The same crash by the other road (12 runs of test_finished under load, 2 crashed after the close fix): a close
    the quit's wait ignored (E20: a move still pending) never reached `unwire`, then the window was deleted and the
    writer's thread — still retrying that move — emitted on the relay deleted with it. The writer reaches the relay
    only through its gate (`bridge.Gate`), closed as the relay goes: a landing after the window is gone tells no one.
    Red first: the deleted relay (RuntimeError here; an access violation under load — raced in test_bridge)."""
    from PyQt6.QtCore import QCoreApplication
    seed = window_seed.build()
    writer = FakeWriter(seed.library)
    win, services = open_window(qapp, seed, writer)
    win.hide()                                                      # no close: the controller never let go
    gate = win.moves._gate
    assert gate.open
    win.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QApplication.processEvents()
    errors = []

    def land():
        for name in drag.WRITER_CALLBACKS:
            try:
                getattr(writer, name)(*LANDING_ARGS[name])
            except Exception as e:
                errors.append((name, e))
        try:
            for cb in list(services.library._gone_subscribers):
                cb(["gone-item"])
        except Exception as e:
            errors.append(("gone", e))
    t = threading.Thread(target=land)
    t.start()
    t.join(5)
    QApplication.processEvents()
    assert errors == []
    assert not gate.open                                            # closed as the relay went: nothing was told
    services.shutdown(0.5)
