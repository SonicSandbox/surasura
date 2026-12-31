"""New arrivals paints ahead (HIER-P1, the interaction hierarchy's P1; `ArrivalsTray.leaves` / `undo_moved` in
`app/qt/arrivals.py`, the drag controller's undo hooks in `app/qt/drag.py`): every tray move — ✓ Finished, Up next,
Soon, Goal, Dismiss — takes its row out in the press's own turn, as Current's drop does, never after the store's
round trip; a refused or failed write puts it back; its Undo puts it back at its press, in its old place, until the
store's own view holds it again. On the window's seed (Japanese and Chinese titles, from tests/Test Resources/)
through a recording writer that lands each move and its Undo as the store does, and on a real migrated store.

What a wrong answer would cost a learner (Sonic felt it on his laptop: a finished video lagged moving to Finished):
  * a row that stays put after his press until the store saved, or that blinks back and leaves again as the store's
    view lands (two redraws for one press);
  * a row gone for good when nothing was written (a read-only store, a refused or failed write);
  * an Undo that brings nothing back until the store answers — or brings it back twice, or into the other library;
  * an Undo the store refused, its row shown as if it came back.
"""
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app.qt import strings
from tests.fixtures import window_seed
from tests.qt.conftest import wait_until
from tests.qt.test_arrivals import ArrivalsWriter, open_tray, open_window, tray_of, tray_rows
from tests.qt.test_drag import calls, settle

MOVES = [("finished", "ja"), ("top", "ja"), ("soon", "ja"), ("goal", "ja"), ("remove", "ja"), ("finished", "zh"),
         ("goal", "zh")]
OPS = {"remove": "remove"}                          # the writer's op for each move (else `place`)


class UndoWriter(ArrivalsWriter):
    """The arrivals' recording writer, its Undo landed as the store lands one: the files a place or a Remove moved
    back as they were (in New arrivals). `refuse_undo`: the store refuses the Undo (None, nothing undone);
    `refuse`: the next command is refused (None) though the store can be written; `newest()`: the newest saved change
    not undone, as Ctrl+Z names it (`Writer.newest`)."""

    def __init__(self, library):
        super().__init__(library)
        self.before = {}
        self.refuse_undo = False
        self.refuse = False

    def _put(self, op, ids, label, **kw):
        if self.refuse:
            self.refuse = False
            return None
        return super()._put(op, ids, label, **kw)

    def _write(self, change):
        if change.op in ("place", "remove"):           # (every field a place writes, back as it was)
            self.before[id(change)] = [dict(r, graduated_at=r.get("graduated_at"), ord=r.get("ord"))
                                       for r in self.library.items() if r["id"] in change.ids]
        super()._write(change)

    def undo(self, change=None, label=None):
        if self.refuse_undo:
            return None
        if change is None:
            change = self.newest()
        rows = self.before.pop(id(change), None)
        if rows:
            self.library.commit(items=rows, order=True)
        return super().undo(change, label)

    def newest(self):
        return next((c for c in reversed(self.saved) if not any(c is u for u in self.undone)), None)


class LateUndoneWriter(UndoWriter):
    """The Undo written at once but its `undone` held (`late`) until the test lets it go: the reader's view of the
    Undo reaching the window before the writer's word that it landed (the two come from different threads)."""

    def __init__(self, library):
        super().__init__(library)
        self.late = []

    def undo(self, change=None, label=None):
        real, self.on_undone = self.on_undone, lambda *a: self.late.append(a)
        try:
            return super().undo(change, label)
        finally:
            self.on_undone = real


@pytest.fixture
def world(qapp):
    made = []

    def make(language="ja", kind=UndoWriter):
        seed = window_seed.build(language=language)
        writer = kind(seed.library)
        win, services = open_window(qapp, seed, writer)
        made.append((win, services))
        open_tray(win)
        return seed, win, writer
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


def _changes(tray, monkeypatch):
    """The tray's rows from now on, one entry per look (`_rows_to`): whether it moved them (a row in or out, or moved:
    what the eye sees blink) — the store's own object for a row painted ahead is only that row repainted."""
    seen = []
    real = tray._rows_to

    def spy(*args, **kw):
        before = list(tray.model.keys)
        changed = real(*args, **kw)
        seen.append(list(tray.model.keys) != before)
        return changed
    monkeypatch.setattr(tray, "_rows_to", spy)
    return seen


def _undo_button(win):
    return next(b for b in win.toasts.card.buttons if b.text() == strings.TOAST_UNDO)


def _settled(win, writer, n=1):
    """The move saved and the store's view without its rows (the tray holds none of them out any more)."""
    tray = tray_of(win)
    return wait_until(lambda: len(writer.saved) >= n and not win.moves.tickets and not tray._skips, 5)


# --- the press: gone in its own turn --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name,language", MOVES)
def test_each_tray_move_takes_its_row_out_in_the_presss_own_turn_and_the_saves_view_puts_nothing_back(
        world, name, language, monkeypatch):
    # why: Sonic pressed ✓ on a finished video and it sat there until the store saved (a busy store: seconds). The
    # row leaves before the event loop turns once; the store's view, landing later, changes no row (one redraw).
    seed, win, writer = world(language)
    tray = tray_of(win)
    row = tray_rows(win)[1]
    ids = list(row.arrival.item_ids)
    writer.stuck = True                                  # the store busy: nothing saved yet
    seen = _changes(tray, monkeypatch)
    tray.act(row.arrival, name)
    assert row.key not in tray.keys()                    # in the press's own turn
    assert [c[1] for c in calls(writer, OPS.get(name, "place"))] == [ids]
    assert sum(1 for c in seen if c) == 1                # one change of the rows: the press's
    writer.free()
    assert _settled(win, writer)
    settle()
    assert row.key not in tray.keys()
    assert sum(1 for c in seen if c) == 1, seen          # the store's view changed nothing: no blink, no second draw
    assert not set(ids) & {i for g in tray.groups for a in g.rows for i in a.item_ids}


def test_two_picked_rows_leave_together_at_the_press_and_one_undo_brings_both_back(world):
    # why: A4's picks are one command — both rows go in one change, and the toast's one Undo brings both back.
    seed, win, writer = world()
    tray = tray_of(win)
    picked = [r.arrival for r in tray_rows(win)[:2]]
    keys = [a.key for a in picked]
    order = tray.keys()
    tray.act_many(picked, "goal")
    assert not any(k in tray.keys() for k in keys)
    assert _settled(win, writer)
    settle()
    _undo_button(win).click()
    assert tray.keys() == order                          # both back at the Undo's press, in their places
    assert wait_until(lambda: calls(writer, "undo"), 3)
    assert wait_until(lambda: not tray._back, 5)         # the store's view holds them: its rows from now on
    settle()
    assert tray.keys() == order


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_undo_whose_view_comes_before_its_landing_lets_its_rows_go_at_the_landing(world, language):
    # why: the reader's view of an Undo and the writer's word that it landed come on different threads — the view
    # first (a busy laptop), the painted-back rows were kept until BACK_S (the two-picked test red in company), and a
    # later view without them (moved from Current meanwhile) would paint the old rows back. At the landing the view
    # already holds them: let go there.
    seed, win, writer = world(language, kind=LateUndoneWriter)
    tray = tray_of(win)
    picked = [r.arrival for r in tray_rows(win)[:2]]
    ids = {i for a in picked for i in a.item_ids}
    order = tray.keys()
    tray.act_many(picked, "goal")
    assert _settled(win, writer)
    settle()
    _undo_button(win).click()
    assert tray.keys() == order and tray._back
    held = lambda: ids <= {i for g in tray._given for a in g.rows for i in a.item_ids}     # noqa: E731
    assert wait_until(lambda: writer.late and held(), 5)  # the store's view of the Undo, its landing not yet told
    settle()
    assert tray._back                                    # (not landed yet: kept)
    assert tray.keys() == order                          # the store's rows shown, never a second copy beside them
    writer.on_undone(*writer.late[0])
    assert wait_until(lambda: not tray._back, 1)         # let go at the landing, not BACK_S later
    settle()
    assert tray.keys() == order


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_every_row_picked_and_undone_comes_back_in_its_groups_and_places(world, language):
    # why: a mass Undo (every row of every group, so each group is gone with its rows) is put back one group at a
    # time (the vet's L2: one rebuild per group, never one per row) — the groups and their rows in their old order.
    seed, win, writer = world(language)
    tray = tray_of(win)
    shown = lambda: ([g.kind for g in tray.groups], [a.key for g in tray.groups for a in g.rows])   # noqa: E731
    before = shown()
    assert len(before[0]) >= 1 and len(before[1]) >= 3
    tray.act_many([a for g in tray.groups for a in g.rows], "goal")
    assert shown() == ([], [])
    assert _settled(win, writer)
    settle()
    _undo_button(win).click()
    assert shown() == before                             # at the Undo's press, before the store's view
    assert wait_until(lambda: calls(writer, "undo"), 3)
    assert wait_until(lambda: not tray._back, 5)
    settle()
    assert shown() == before


def test_the_tray_emptied_by_a_press_closes_in_that_press(world):
    # why: A2 #32 — placing the last closes the tray; it no longer waits for the store's view to say so.
    seed, win, writer = world()
    tray = tray_of(win)
    every = [a for g in tray.groups for a in g.rows]
    writer.stuck = True
    tray.act_many(every, "soon")
    assert tray.keys() == [] and not tray.isVisible()
    writer.free()
    assert _settled(win, writer)


# --- nothing written: it comes back ----------------------------------------------------------------------------- #
def test_a_refused_move_puts_its_row_back_in_the_same_turn_and_says_why(world):
    # why: the store said no (a busy library let go at a switch): nothing was written, so nothing may look moved.
    seed, win, writer = world("zh")
    tray = tray_of(win)
    row = tray_rows(win)[0]
    order = tray.keys()
    writer.refuse = True
    tray.act(row.arrival, "finished")
    assert tray.keys() == order and tray.leaving == frozenset() and tray.isVisible()


def test_a_read_only_store_takes_nothing_out(world):
    # why: E4 — a store that can't be written refuses at the press; the row never leaves.
    seed, win, writer = world()
    tray = tray_of(win)
    order = tray.keys()
    writer.writable = False
    tray.act(tray_rows(win)[0].arrival, "top")
    assert tray.keys() == order and calls(writer, "place") == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_move_that_lands_as_nothing_puts_its_row_back(world, language):
    # why: the store found nothing to change (already there, a failed write): the row comes back once it settles.
    seed, win, writer = world(language)
    tray = tray_of(win)
    row = tray_rows(win)[1]
    order = tray.keys()
    writer.nothing = {"place"}
    tray.act(row.arrival, "soon")
    assert row.key not in tray.keys()
    assert wait_until(lambda: tray.keys() == order, 5)
    assert tray.leaving == frozenset() and not tray._skips


# --- Undo: back at its press ------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("name,language", [("finished", "ja"), ("remove", "ja"), ("top", "zh")])
def test_the_toasts_undo_after_the_save_puts_the_row_back_at_its_press_in_its_old_place(world, name, language,
                                                                                        monkeypatch):
    # why: by the time he presses Undo the store's view no longer holds the row: it is painted back from what the
    # press took, never only after the undo's round trip — and the store's view after it adds no second copy.
    seed, win, writer = world(language)
    tray = tray_of(win)
    row = tray_rows(win)[1]
    order = tray.keys()
    tray.act(row.arrival, name)
    assert _settled(win, writer)
    settle()
    assert row.key not in tray.keys() and row.key not in {a.key for g in tray._given for a in g.rows}
    writer.stuck = True                                  # (the undo's view can't come before the check below)
    seen = _changes(tray, monkeypatch)
    _undo_button(win).click()
    assert tray.keys() == order                          # back at the press, where it was
    assert sum(1 for c in seen if c) == 1
    assert wait_until(lambda: calls(writer, "undo"), 3)
    assert wait_until(lambda: not tray._back, 5)
    settle()
    assert tray.keys() == order and len(set(tray.keys())) == len(tray.keys())
    assert sum(1 for c in seen if c) == 1, seen          # the undo's view: no second change


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_first_row_of_a_group_undone_comes_back_first_not_after_the_others(world, language):
    # why: a row comes back in its old place inside a group that kept other rows — at the top it was at, never added
    # after them (the rows' order is the learner's order of what to watch).
    seed, win, writer = world(language)
    tray = tray_of(win)
    group = next(g for g in tray.groups if len(g.rows) >= 2)
    row = group.rows[0]
    order = tray.keys()
    tray.act(row, "goal")
    assert _settled(win, writer)
    settle()
    writer.stuck = True                                  # (the undo's view can't come before the check below)
    _undo_button(win).click()
    assert tray.keys() == order
    writer.free()


def test_an_undo_asked_before_the_save_keeps_the_row_and_never_takes_it_out_again(world, monkeypatch):
    # why: Undo pressed while the store is still busy with the move: back at once; the save, then its undo, land
    # later — the row must not leave again for the save's view in between.
    seed, win, writer = world()
    tray = tray_of(win)
    row = tray_rows(win)[2]
    order = tray.keys()
    writer.stuck = True
    tray.act(row.arrival, "goal")
    assert row.key not in tray.keys()
    _undo_button(win).click()
    assert tray.keys() == order
    seen = _changes(tray, monkeypatch)
    writer.free()
    assert wait_until(lambda: calls(writer, "undo"), 5)
    assert wait_until(lambda: not tray._back and not tray._skips and not win.moves.tickets, 5)
    settle()
    assert tray.keys() == order and not any(seen), seen


def _save_view_held(win, ids, monkeypatch):
    """The reader's view of a move of `ids` held while it is built (its rows read, not shown yet: a big library, a slow
    PC) until `go` is set; `built` is set once the reader is there. Every view before and after it comes as ever."""
    reader = win.moves.reader
    built, go, real = threading.Event(), threading.Event(), reader._build

    def build(*args, **kw):
        if not go.is_set() and any((reader._items.get(i) or {}).get("tier") != "arrivals" for i in ids):
            built.set()
            assert go.wait(20)
        return real(*args, **kw)
    monkeypatch.setattr(reader, "_build", build)
    return built, go


def _landed(tray, monkeypatch):
    """The undos the tray was told landed, from now on."""
    told, real = [], tray.undo_moved

    def undo_moved(change, how):
        out = real(change, how)
        if how == "landed":
            told.append(change)
        return out
    monkeypatch.setattr(tray, "undo_moved", undo_moved)
    return told


def _undone_past_the_saves_view(win, writer, tray, row, pressed, monkeypatch, name="goal"):
    """The move of `row` undone, the undo landed, and only then the view of the move itself (the order that made the
    row leave and come back). `pressed`: the Undo before the save, after it, or Ctrl+Z after it. -> the looks' changes
    from the Undo's press on."""
    order, ids = tray.keys(), list(row.arrival.item_ids)
    built, go = _save_view_held(win, ids, monkeypatch)
    landed = _landed(tray, monkeypatch)
    try:
        if pressed == "before":
            writer.stuck = True
        tray.act(row.arrival, name)
        assert row.key not in tray.keys()
        if pressed == "before":
            _undo_button(win).click()
            seen = _changes(tray, monkeypatch)
            writer.free()                                # (saved here, the window's turn not run: the reader reads it)
            assert built.wait(10)
        else:
            assert built.wait(10)                        # (the move is in the store; the window holds the view before it)
            assert wait_until(lambda: not win.moves.tickets, 5)
            win.moves.undo_last() if pressed == "ctrl+z" else _undo_button(win).click()
            seen = _changes(tray, monkeypatch)
        assert tray.keys() == order
        assert wait_until(lambda: landed, 5)
        assert any(row.key == a.key for g in tray._given for a in g.rows)     # (that view is from before the move)
    finally:
        go.set()
    assert wait_until(lambda: not tray._back and not tray._skips and not win.moves.tickets, 5)
    settle()
    assert tray.keys() == order
    return seen


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("pressed", ["before", "after", "ctrl+z"])
def test_an_undo_that_lands_before_the_saves_view_never_lets_that_view_take_the_row_out(world, pressed, language,
                                                                                       monkeypatch):
    # why: the undo landed while the reader still built the view of the move. The view the window held was from before
    # the move, its row still in it, and passed for the store's word: the row was let go, left with the move's view and
    # came back with the next.
    seed, win, writer = world(language)
    tray = tray_of(win)
    seen = _undone_past_the_saves_view(win, writer, tray, tray_rows(win)[1], pressed, monkeypatch)
    assert not any(seen), seen


def test_views_from_before_the_undo_never_let_its_row_go_however_many_come(world, monkeypatch):
    # why: views wait in the window's queue while it is busy, so more than one from before the undo can come after it
    # landed. Counting them let the row go; only the view the reader read after the landing may.
    seed, win, writer = world()
    tray = tray_of(win)
    row = tray_rows(win)[1]
    order, ids = tray.keys(), list(row.arrival.item_ids)
    built, go = _save_view_held(win, ids, monkeypatch)
    landed = _landed(tray, monkeypatch)
    try:
        tray.act(row.arrival, "goal")
        assert built.wait(10) and wait_until(lambda: not win.moves.tickets, 5)
        _undo_button(win).click()
        assert wait_until(lambda: landed, 5)
        view = win.page_widgets["current"].view_model
        without = lambda: tuple(g._replace(rows=tuple(a for a in g.rows if a.key != row.key),      # noqa: E731
                                           keys=tuple(a.key for a in g.rows if a.key != row.key))
                                for g in view.arrival_groups)
        reader, (entry,) = win.moves.reader, tray._back.values()
        for _ in range(3):
            stale = view._replace(arrival_groups=without())
            reader._answered = (entry[6] - 1, stale)     # (an older ask's answer among them: no word on this undo)
            win.show_library(stale)
            assert tray.keys() == order
    finally:
        go.set()
    assert wait_until(lambda: not tray._back, 5)
    settle()
    assert tray.keys() == order


def test_an_undo_that_leaves_the_row_elsewhere_lets_it_go_at_the_stores_answer(world, monkeypatch):
    # why: undone, but New arrivals doesn't hold the row (its place changed meanwhile): the reader's answer is the view
    # already given, nothing changed in it. The row painted back leaves then, never only after BACK_S.
    seed, win, writer = world()
    tray = tray_of(win)
    row = tray_rows(win)[1]
    tray.act(row.arrival, "goal")
    assert _settled(win, writer)
    settle()
    writer.before.clear()                                # (the undo lands, the store's rows as they are)
    _undo_button(win).click()
    assert row.key in tray.keys()
    assert wait_until(lambda: not tray._back and row.key not in tray.keys(), 5)


def test_an_undo_asked_before_the_save_and_refused_at_it_takes_the_row_out_again(world):
    # why: the Undo pressed while the move waited puts the row back at once; the move then saves and the store
    # refuses its undo (`_saved`'s deferred undo) — the move stands, so the row leaves again at once, never only
    # after BACK_S (the review's finding: that refusal told the tray nothing).
    seed, win, writer = world("zh")
    tray = tray_of(win)
    row = tray_rows(win)[1]
    order = tray.keys()
    writer.stuck = True
    tray.act(row.arrival, "soon")
    _undo_button(win).click()
    assert tray.keys() == order
    writer.refuse_undo = True
    writer.free()
    assert wait_until(lambda: len(writer.saved) == 1, 5)
    assert wait_until(lambda: not tray._back and row.key not in tray.keys(), 3)


def test_a_skips_undo_lets_go_of_saved_skips_only_never_a_tray_moves_rows(world):
    # why: `skips_undone` (a skip's Ctrl+Z, which tells no skip's own ticket) hands every saved skip's rows to the
    # store's view; a tray move's saved rows are its own ticket's (`leaves`) and stay out until the store's view
    # drops them — else they blink back while that view lags.
    seed, win, writer = world()
    tray = tray_of(win)
    row = tray_rows(win)[0]
    writer.stuck = True
    tray.act(row.arrival, "goal")
    (entry,) = tray._skips.values()
    entry[1] = True                                      # (saved, the store's view still holding it)
    skip = object()
    tray._skips[skip] = [frozenset({"(a skip's file)"}), True, 0]      # (a saved skip beside it: Kura-NA's 3 fields)
    tray.skips_undone()
    assert row.key not in tray.keys() and list(tray._skips.values()) == [entry]
    writer.free()


def test_an_undo_after_a_library_switch_never_paints_the_old_librarys_row(world):
    # why: the rows an Undo puts back are stamped with the library they were taken from at the press — an Undo
    # that comes once the window shows another library paints nothing in it (item ids repeat across libraries).
    seed, win, writer = world()
    tray = tray_of(win)
    row = tray_rows(win)[1]
    tray.act(row.arrival, "goal")
    assert _settled(win, writer)
    settle()
    win.language = "zh"                                   # (the window shows the Chinese library now)
    try:
        tray.set_groups(tuple(g._replace(rows=g.rows[:1], keys=g.keys[:1]) for g in tray._given))
        writer.stuck = True                              # (its undo never lands in the check)
        _undo_button(win).click()
        assert row.key not in tray.keys() and row.key not in {a.key for g in tray.groups for a in g.rows}
    finally:
        win.language = "ja"
        writer.free()


def test_a_newer_undo_never_pushes_an_older_undos_let_go_back(world, monkeypatch):
    # why: one timer serves every Undo waiting — armed for the soonest one's BACK_S, so an older Undo whose undo
    # never landed lets go on time even after a newer Undo was pressed.
    from app.qt import arrivals
    monkeypatch.setattr(arrivals, "BACK_S", 1.0)
    seed, win, writer = world()
    tray = tray_of(win)
    a, b = tray_rows(win)[0], tray_rows(win)[1]
    tray.act(a.arrival, "soon")
    assert _settled(win, writer)
    settle()
    tray.act(b.arrival, "soon")
    assert _settled(win, writer, 2)
    settle()
    tray.undo_moved(writer.saved[0], "asked")           # (Ctrl+Z's ask; its undo never lands)
    import time
    (older,) = tray._back.values()
    older[4] -= 0.6                                      # (asked 0.6 s before the next: its clock, not a wait)
    tray._arm_back()
    tray.undo_moved(writer.saved[1], "asked")
    assert a.key in tray.keys() and b.key in tray.keys()
    began = time.monotonic()
    assert wait_until(lambda: a.key not in tray.keys(), 3)
    assert time.monotonic() - began < 0.9 and b.key in tray.keys()       # (a's own second, not b's)
    assert wait_until(lambda: b.key not in tray.keys(), 3)


def test_ctrl_z_after_the_save_puts_the_row_back_at_its_press(world):
    # why: Ctrl+Z is the same Undo (`undo_last`, the writer naming its newest change): back at the key's press.
    seed, win, writer = world("zh")
    tray = tray_of(win)
    row = tray_rows(win)[0]
    order = tray.keys()
    tray.act(row.arrival, "finished")
    assert _settled(win, writer)
    settle()
    writer.stuck = True
    win.moves.undo_last()
    assert tray.keys() == order
    assert wait_until(lambda: not tray._back, 5)
    settle()
    assert tray.keys() == order


def test_an_undo_the_store_refuses_takes_the_row_out_again(world):
    # why: nothing was undone, so the row it painted back must leave again — never shown as if it came back.
    seed, win, writer = world()
    tray = tray_of(win)
    row = tray_rows(win)[1]
    tray.act(row.arrival, "top")
    assert _settled(win, writer)
    settle()
    writer.refuse_undo = True
    _undo_button(win).click()
    assert row.key not in tray.keys() and not tray._back


def test_an_undo_that_never_lands_lets_its_row_go_to_the_stores_view(world, monkeypatch):
    # why: a writer gone quiet (its undo never answered): the painted row is the store's to show after BACK_S.
    from app.qt import arrivals
    monkeypatch.setattr(arrivals, "BACK_S", 0.2)
    seed, win, writer = world()
    tray = tray_of(win)
    row = tray_rows(win)[1]
    tray.act(row.arrival, "soon")
    assert _settled(win, writer)
    settle()
    monkeypatch.setattr(writer, "undo", lambda change=None, label=None: 99)    # asked, never answered
    _undo_button(win).click()
    assert row.key in tray.keys()
    assert wait_until(lambda: not tray._back and row.key not in tray.keys(), 3)


def test_an_undos_rows_never_reach_another_librarys_view(world):
    # why: item ids repeat across libraries — rows painted back for the Japanese library are let go on a view of
    # another language, never shown in it.
    seed, win, writer = world()
    tray = tray_of(win)
    row = tray_rows(win)[1]
    tray.act(row.arrival, "goal")
    assert _settled(win, writer)
    settle()
    writer.stuck = True
    _undo_button(win).click()
    assert row.key in tray.keys()
    win.language = "zh"                                   # (the window switched as the undo waited)
    tray.set_groups(tuple(g._replace(rows=g.rows[:1], keys=g.keys[:1]) for g in tray._given))
    assert not tray._back and row.key not in tray.keys()
    win.language = "ja"


# --- the real store --------------------------------------------------------------------------------------------- #
from tests.qt.test_drag import real  # noqa: E402,F401


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_real_store_finished_leaves_at_the_press_and_its_undo_comes_back_at_its_press(real, language):
    # why: the real writer, the real store and its reader's whole view build: the press's row and its Undo's never
    # wait for any of them.
    store, win, writer = real(language)
    ids = store.ids("soon")[-2:]
    store.set_tier(ids, "arrivals")
    assert wait_until(lambda: win.arrivals_tray.groups, 10)
    tray = open_tray(win)
    row = next(r for r in tray_rows(win) if ids[0] in r.arrival.item_ids)
    order = tray.keys()
    tray.act(row.arrival, "finished")
    assert row.key not in tray.keys()                    # the press's own turn
    assert wait_until(lambda: all(store.item(i)["tier"] == "graduated" for i in row.arrival.item_ids), 5)
    assert wait_until(lambda: not win.moves.tickets and not tray._skips, 5)
    settle()
    assert row.key not in tray.keys()
    _undo_button(win).click()
    assert tray.keys() == order                          # back at the Undo's press
    assert wait_until(lambda: all(store.item(i)["tier"] == "arrivals" for i in row.arrival.item_ids), 5)
    assert wait_until(lambda: not tray._back, 5)
    settle()
    QApplication.processEvents()
    assert tray.keys() == order


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_real_store_an_undo_landed_before_the_saves_view_keeps_the_row_in(real, language, monkeypatch):
    # why: the same order with the real writer and store: the writer needs a moment for an undo, the reader longer for a
    # big library's view.
    store, win, writer = real(language)
    ids = store.ids("soon")[-2:]
    store.set_tier(ids, "arrivals")
    assert wait_until(lambda: win.arrivals_tray.groups, 10)
    tray = open_tray(win)
    row = next(r for r in tray_rows(win) if ids[0] in r.arrival.item_ids)
    seen = _undone_past_the_saves_view(win, writer, tray, row, "after", monkeypatch, "finished")
    assert not any(seen), seen
    assert all(store.item(i)["tier"] == "arrivals" for i in row.arrival.item_ids)
