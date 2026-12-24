"""W4.1 (the intake stutter, option A): the window's numbers read the order as ids alone, once an update.

What a wrong answer would cost a learner: after a Generate, every new file that comes in makes the numbers worker read
the library's order again. Read through every item's entry (20,000 JSON decodes, three times over), it held the
window's interpreter for about 3 s, and Current stuttered while it scrolled (p95 17-19 ms against a 3.2 ms bar). Read
any other way, the order must still be the store's one rule: a watched episode while *Keep studying watched episodes*
is off, or a video still waiting for its subtitle, never counts, or *N new* would be wrong on every row below it.

Runs on a real `library_store` (a small migrated library; Japanese and Chinese show names from tests/Test Resources),
with a plan file shaped like a Generate's.
"""
import os
import time
import types

import pytest

from app import library_store as ls
from app.services import moves as M
from tests.services_helpers import until
from tests.test_library_store_support import LANGUAGES, migrated, names, roots
from tests.test_library_store_waiting import _video
from tests.test_library_store_sources import _source_root
from tests.test_services_moves import write_plan


def _old_order(store):
    """The order as the numbers read it before W4.1 (the referee): every analysed tier's items through their entries,
    kept when the schedule lists their path."""
    schedule = store.schedule()
    out = []
    for tier in M.ANALYSED:
        counted = {ls.path_key(e["physical_path"]) for e in schedule[ls.TIERS[tier][0]]}
        out += [(i, tier) for i, entry, _a in store.ordered(tier) if ls.path_key(entry["physical_path"]) in counted]
    return out


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_scheduled_ids_are_the_schedules_rows_with_watched_and_waiting_items_left_out(language):
    """`Store.scheduled_ids` lists what `schedule` lists, in its order, and nothing else: a watched episode drops out
    while `keep_watched` is off and comes back when it's on; a video waiting for its subtitle, moved into 6+ Months,
    never counts. `item_keys` holds every item (New arrivals and Finished too) under its path's key."""
    store = migrated(language)
    src = _source_root()
    with store:
        now, goal = store.ids("now"), store.ids("goal")
        store.set_watched([now[1]])
        root = store.add_source(src)
        waiting = store.take_in(root, [_video(src, names(language)[71], "ep1.mkv", "v1-a")]).added
        store.move(waiting, "goal", after_id=goal[-1])
        store.move([goal[0]], "graduated")
        ids = store.scheduled_ids()
        assert ids == _old_order(store)
        assert now[1] not in {i for i, _t in ids} and waiting[0] not in {i for i, _t in ids}
        assert [t for _i, t in ids] == sorted((t for _i, t in ids), key=M.ANALYSED.index)
        store.set_library_options(keep_watched=1)
        ids = store.scheduled_ids()
        assert ids == _old_order(store) and now[1] in {i for i, _t in ids}

        keys = store.item_keys()
        rows = store.conn.execute("SELECT id, rel_path FROM items").fetchall()
        assert keys == {ls.path_key(rel): i for i, rel in rows}
        assert keys[ls.path_key(store.item(goal[0])["rel_path"])] == goal[0]           # Finished is held too


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_numbers_read_no_entry_and_the_order_once_a_load_and_once_a_resync(language, monkeypatch):
    """A load (a new plan: an arrival's own Generate) and a resync (an arrival, a move) never parse an item's entry
    (`Store.ordered`), and read the order once each — the staleness check and the engine share it. The figures are
    what the old reading gave: *N new* on every row follows the order the referee reads."""
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    with store:
        store.set_watched([store.ids("now")[1]])               # W-1: out of the order (keep_watched off)
        order = _old_order(store)
        rel = {i: store.item(i)["rel_path"] for i, _t in order}
    plan_file = os.path.join(user_files_dir, "plan.json.gz")
    write_plan(plan_file, [rel[i] for i, _t in order], [t for _i, t in order], language=language)

    calls = {"ordered": 0, "scheduled_ids": 0, "item_keys": 0}

    def counting(name):
        real = getattr(ls.Store, name)

        def call(self, *a, **kw):
            calls[name] += 1
            return real(self, *a, **kw)
        return call
    for name in calls:
        monkeypatch.setattr(ls.Store, name, counting(name))

    opener = ls.StoreOpener(language, data_dir, user_files_dir, role="window")
    numbers = M.Numbers(opener, language, plan_file=plan_file)
    try:
        numbers.load()
        assert numbers.idle(60) and numbers.why() is None, numbers.why()
        assert calls == {"ordered": 0, "scheduled_ids": 1, "item_keys": 1}
        eng = numbers._engine
        assert [(eng._ids[f], M.ANALYSED[eng._tier[f]]) for f in eng._order] == order

        outside = ls.open_store(language, data_dir, user_files_dir)   # another program's move: the order differs
        try:
            goal = outside.ids("goal")
            outside.move([goal[-1]], "goal", before_id=goal[0])
            moved = _old_order(outside)
            assert moved != order
        finally:
            outside.close()
        calls.update(ordered=0, scheduled_ids=0, item_keys=0)
        v = numbers.version
        numbers.resync()
        assert numbers.idle(60) and numbers.version == v + 1
        assert calls == {"ordered": 0, "scheduled_ids": 1, "item_keys": 0}
        assert [(eng._ids[f], M.ANALYSED[eng._tier[f]]) for f in eng._order] == moved
    finally:
        numbers.close()


# --- a store that can't be read the moment the numbers ask (LANDING-HANG) ------------------------------------------------- #
# What it cost a learner: another program writing to the library in the half second Surasura starts in, and *N new* was
# gone from every row until something moved the order; the list itself came back by itself two seconds later.
class _Busy:
    """The store's look (`library_store._probe`) as a library another program is writing to answers it, while `on`."""

    def __init__(self, monkeypatch):
        self.on, self.looks, real = True, 0, ls._probe

        def probe(db_path, busy_wait):
            self.looks += 1
            return ("read-only", "busy") if self.on else real(db_path, busy_wait)
        monkeypatch.setattr(ls, "_probe", probe)


def _with_a_plan(language, monkeypatch):
    """A migrated library and a plan of its own order, where the window looks for them -> (its order, its data dir)."""
    store = migrated(language)
    with store:
        order = _old_order(store)
        rel = {i: store.item(i)["rel_path"] for i, _t in order}
    plan_file = os.path.join(roots(language)[1], "plan.json.gz")
    write_plan(plan_file, [rel[i] for i, _t in order], [t for _i, t in order], language=language)
    monkeypatch.setattr(M.Numbers, "_plan_path", lambda self: plan_file)
    monkeypatch.setattr(ls, "BUSY_AT_OPEN", 0.05)
    return order


@pytest.mark.parametrize("language", LANGUAGES)
def test_numbers_asked_while_the_store_is_busy_come_by_themselves_once_it_is_free(language, monkeypatch):
    """The window's own three on one opener, the store busy as they start: once it is free the rows get their *N new*
    with nothing moved, nothing generated and no press."""
    order, busy = _with_a_plan(language, monkeypatch), _Busy(monkeypatch)
    opener, numbers, reader = M.open_library(language, cache_file=None)
    try:
        numbers.load()
        reader.start()
        assert until(lambda: numbers.why() not in (None, "not read yet")) and numbers.why().startswith("no store: ")
        busy.on = False
        assert until(lambda: numbers.why() is None, 20), numbers.why()
        assert until(lambda: reader.view() is not None and any(e.n_new is not None for r in reader.view().rows
                                                               for e in r.episodes), 20)
        assert {i for i, v in numbers()[1].items() if v[2] is not None} == {i for i, _t in order}
        reads = numbers.renumbered
        for _ in range(3):
            reader.refresh()
        assert numbers.idle(10) and numbers.renumbered == reads      # answered: asked no more
    finally:
        reader.stop()
        numbers.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_order_moved_while_the_numbers_cannot_read_it_is_followed_once_they_can(language, monkeypatch):
    """Another program's move told while the store is busy for the numbers' thread: compared once it can be read."""
    _with_a_plan(language, monkeypatch)
    opener, numbers, reader = M.open_library(language, cache_file=None)
    held, missed, real = [False], [], M.Numbers._store
    monkeypatch.setattr(M.Numbers, "_store", lambda self: missed.append(1) if held[0] else real(self))
    try:
        numbers.load()
        assert numbers.idle(60) and numbers.why() is None
        reader.start()
        assert until(lambda: reader.view() is not None and reader.view().rows)
        held[0] = True
        outside = ls.open_store(language, *roots(language))
        try:
            goal = outside.ids("goal")
            outside.move([goal[-1]], "goal", before_id=goal[0])
            moved = _old_order(outside)
        finally:
            outside.close()
        assert until(lambda: missed, 20)                # told of the move, and no store to read it from
        held[0] = False
        eng = numbers._engine
        assert until(lambda: [(eng._ids[f], M.ANALYSED[eng._tier[f]]) for f in eng._order] == moved, 20)
    finally:
        reader.stop()
        numbers.close()


class _Asleep:
    """The window's watch with nothing to tell: the reader sleeps until it is woken, as in a library nobody changes."""
    deaf, _last_full = False, 0.0

    def __init__(self, _handle, _wake):
        pass

    def clock(self):
        return 0.0

    def timeout(self):
        return 3600.0

    def jobs(self):
        return types.SimpleNamespace(full=False, folders=(), slow=False)

    def looked(self):
        pass

    def close(self):
        pass


def test_a_reader_asleep_until_the_next_change_still_asks_for_numbers_that_missed_the_store(monkeypatch):
    """The window's own reader looks when something rings, not every `poll`: a comparison that found no store wakes it,
    and one that still finds none is asked again without a ring."""
    _with_a_plan("ja", monkeypatch)
    opener, numbers, reader = M.open_library("ja", cache_file=None, watch=_Asleep)
    missed, real, misses = [], M.Numbers._store, 3
    try:
        numbers.load()
        reader.start()
        assert until(lambda: reader.view() is not None and reader.view().rows and reader._lookout is not None)
        assert numbers.idle(60) and numbers.why() is None
        looks = reader.looks
        time.sleep(0.5)
        assert reader.looks - looks <= 1                     # asleep
        monkeypatch.setattr(M.Numbers, "_store",
                            lambda self: missed.append(1) if len(missed) < misses else real(self))
        numbers.resync()
        assert until(lambda: len(missed) == misses and not numbers.owed(), 20), (missed, numbers.owed())
    finally:
        reader.stop()
        numbers.close()


def test_a_store_that_stays_busy_is_asked_again_every_so_often_never_in_a_spin_and_builds_no_list(monkeypatch):
    """Nothing to show yet: the store alone is asked for, 2 s apart, however often the reader looks (every `poll` without
    a watch), and the plan isn't read again."""
    _with_a_plan("ja", monkeypatch)
    opener, numbers, reader = M.open_library("ja", cache_file=None)
    tries, loads = [], []
    monkeypatch.setattr(M.Numbers, "_store", lambda self: tries.append(1))
    load = numbers._load_plan
    monkeypatch.setattr(numbers, "_load_plan", lambda: (loads.append(1), load()))
    try:
        numbers.load()
        reader.start()
        assert until(lambda: len(tries) >= 2, 20)
        n = len(tries)
        time.sleep(1.0)
        assert len(tries) - n <= 1 and loads == [1]
    finally:
        reader.stop()
        numbers.close()


def test_a_store_whose_mode_moves_under_the_numbers_is_said_busy_and_asked_again(monkeypatch):
    """Another thread's look settles between the numbers' own look and their handle: a store, and no handle to it."""
    _with_a_plan("ja", monkeypatch)
    opener, numbers, reader = M.open_library("ja", cache_file=None)
    try:
        with monkeypatch.context() as moved:
            moved.setattr(opener, "handle", lambda: None)
            numbers.load()
            assert numbers.idle(60) and numbers.why() == "no store: busy"
        numbers.ask_again()
        assert numbers.idle(60) and numbers.why() is None, numbers.why()
    finally:
        numbers.close()
