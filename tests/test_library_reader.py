"""The window's library reader (W2.2; the window's spec 04 §4.1, 02 §2.1, §2.4): `app/services/library_reader.py` reads
the store on a thread of its own, follows the change feed, and builds the view there — the window's thread never reads.

Tested headless on the stand-in store: it publishes once per change and never when nothing moved; an outside commit (a
hato drop) shows within a fraction of a second; the first screen's cache is used only when its key matches; the
store's modes give their states; a failed read keeps the last view, marked busy, then recovers.
"""
import json
import os
import threading
import time

import pytest

from app.services import library_reader, view_rows
from tests.fixtures import window_seed


@pytest.fixture(autouse=True)
def _a_stop_waits_for_the_thread(monkeypatch):
    """FLAKES (row 119, Flake-F4): `stop()` joins the reader's thread 2 s at most (the window's close is never held
    longer), and the thread's last steps — the looks' worker closed, then the last view's cache written — can take
    longer under load. Every test here reads what the thread left (a next start's cache, its last write), so here a
    stop returns once the thread has ended: a write still to come never lands on the next reader's run."""
    real = library_reader.LibraryReader.stop

    def stop(self, timeout=2.0):
        real(self, timeout=30.0)
        thread = self._thread
        assert thread is None or not thread.is_alive(), "the reader's thread ended within 30 s of its stop"
    monkeypatch.setattr(library_reader.LibraryReader, "stop", stop)


def _collect(reader):
    views = []
    got = threading.Event()

    def cb(view):
        views.append((threading.get_ident(), view))
        got.set()
    reader.subscribe(cb)
    return views, got


def _wait(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.01)
    return pred()


def _read_running(cache, timeout=5.0):
    """The cache read while its reader still runs (FLAKES row 117): Windows refuses the open for the moment the
    reader's `os.replace` writes it again, so a refused open is tried again, as the reader's own read is
    (`_first_screen`). A reader that is stopped is read with a plain open."""
    end = time.monotonic() + timeout
    while True:
        try:
            with open(cache, encoding="utf-8") as f:
                return json.load(f)
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.01)


def _reader(seed, **kw):
    return library_reader.LibraryReader(seed.opener, language=seed.language, numbers=seed.numbers,
                                        mining=seed.mining, poll=0.02, **kw)


def test_the_reader_reads_on_its_own_thread_and_builds_the_view_there():
    seed = window_seed.build()
    reader = _reader(seed)
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        tid, view = views[-1]
        assert tid != threading.get_ident()
        assert view.rows and view.rows[0].work_id == seed.hero_work
    finally:
        reader.stop()


def test_nothing_moved_means_no_new_read_and_no_new_view():
    """The poll is one `data_version()` (~5 µs); the feed is read and the view built only when it moved (a window idle
    for hours costs nothing)."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: len(views) >= 1)
        time.sleep(0.1)
        reads, builds, n = reader.reads, reader.builds, len(views)
        time.sleep(0.5)                                   # ~25 polls
        assert (reader.reads, reader.builds, len(views)) == (reads, builds, n)
    finally:
        reader.stop()


def test_an_outside_commit_shows_within_a_fraction_of_a_second():
    """RD-G5's spirit for the window: a hato drop (another program's commit) reaches the view at the next poll."""
    seed = window_seed.build()
    reader = library_reader.LibraryReader(seed.opener, numbers=seed.numbers, poll=library_reader.POLL_S)
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views)
        new_id = max(r["id"] for r in seed.items) + 1
        hero = next(r for r in seed.items if r["tier"] == "now")
        t0 = time.monotonic()
        seed.library.commit(items=[dict(hero, id=new_id, ord=hero["ord"] - 512, rel_path="HighPriority/Hato/new.srt",
                                        title="new.srt", piece_id=9999)], order=True)
        assert _wait(lambda: any(r.key == "p9999" for r in views[-1][1].rows), timeout=2.0)
        # half a second is the promise; on a loaded machine (the suite's shards) only the timed run holds it tight
        assert time.monotonic() - t0 < (0.5 if os.environ.get("SURASURA_STORE_BENCH") == "1" else 2.0)
        assert views[-1][1].rows[0].key == "p9999"
    finally:
        reader.stop()


def test_the_feed_is_applied_by_id_and_a_tombstone_removes_the_row():
    seed = window_seed.build()
    reader = _reader(seed)
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views)
        drama = next(r for r in seed.items if r["tier"] == "now" and r["title"].endswith("01.srt") and
                     r["availability"] == "missing")
        ids = [r["id"] for r in seed.items if r["piece_id"] == drama["piece_id"]]
        seed.library.commit(gone=[("item", i) for i in ids], order=True)
        assert _wait(lambda: not any(r.key == f"p{drama['piece_id']}" for r in views[-1][1].rows))
    finally:
        reader.stop()


def test_the_cache_is_used_only_when_its_key_matches(tmp_path):
    seed = window_seed.build()
    cache = str(tmp_path / "window_cache_ja.json")
    reader = _reader(seed, cache_file=cache)
    views, _got = _collect(reader)
    reader.start()
    assert _wait(lambda: os.path.exists(cache))
    reader.stop()
    data = json.load(open(cache, encoding="utf-8"))
    assert data["version"] == library_reader.CACHE_VERSION and len(data["view"]["rows"]) <= view_rows.CACHE_ROWS
    # the same store: the cache is the first view, then the live one replaces it
    again = _reader(seed, cache_file=cache)
    views2, _ = _collect(again)
    again.start()
    try:
        assert _wait(lambda: len(views2) >= 2)
        assert views2[0][1].cached and not views2[-1][1].cached
    finally:
        again.stop()
    # the order moved meanwhile: the cache is not shown
    seed.library.commit(order=True)
    third = _reader(seed, cache_file=cache)
    views3, _ = _collect(third)
    third.start()
    try:
        assert _wait(lambda: views3)
        assert not views3[0][1].cached
    finally:
        third.stop()


class _PlanNumbers:
    """`moves.Numbers`' shape for the cache key: its version counted from 0 in each process (and still 0 at the start,
    before the plan is read), the plan file's stamp as last read (`plan_key`) and as on disk now (`plan_stamp`)."""

    def __init__(self, table, version, read, on_disk):
        self.table, self.version, self.read, self.on_disk = table, version, read, on_disk

    def __call__(self):
        return self.version, self.table

    def plan_key(self):
        return self.read

    def plan_stamp(self):
        return self.on_disk


def test_the_cache_survives_a_restart_whose_numbers_are_not_read_yet(tmp_path):
    """The window reads the plan's numbers only after its first frame, and their version starts at 0 in each process:
    the cache is keyed on the plan file's stamp instead, so the next start shows it — unless a Generate wrote another
    plan since."""
    seed = window_seed.build()
    cache = str(tmp_path / "window_cache_ja.json")
    _version, table = seed.numbers()
    first = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=_PlanNumbers(table, 3, (11, 500), (11, 500)))
    first.start()
    assert _wait(lambda: os.path.exists(cache))
    first.stop()
    # the next start: the numbers not read yet (version 0, no plan read), the same plan on disk
    again = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=_PlanNumbers({}, 0, None, (11, 500)))
    views, _ = _collect(again)
    again.start()
    try:
        assert _wait(lambda: views)
        assert views[0][1].cached
    finally:
        again.stop()
    # a Generate since: another plan on disk, so the cache's figures are not shown
    third = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=_PlanNumbers({}, 0, None, (12, 640)))
    views3, _ = _collect(third)
    third.start()
    try:
        assert _wait(lambda: views3)
        assert not views3[0][1].cached
    finally:
        third.stop()


def test_a_stand_in_without_a_plan_stamp_keys_the_cache_on_its_own_version(tmp_path):
    """A numbers provider with no plan file (a stand-in: no `plan_key` / `plan_stamp`) keeps the key it had: its own
    version — the same one matches, another doesn't."""
    seed = window_seed.build()
    cache = str(tmp_path / "window_cache_ja.json")
    _version, table = seed.numbers()
    first = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=lambda: (3, table))
    first.start()
    assert _wait(lambda: os.path.exists(cache))
    first.stop()
    for version, cached in ((3, True), (4, False)):
        again = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                             cache_file=cache, numbers=lambda v=version: (v, table))
        views, _ = _collect(again)
        again.start()
        try:
            assert _wait(lambda: views)
            assert views[0][1].cached is cached
        finally:
            again.stop()


class _ReloadedNumbers(_PlanNumbers):
    """A Generate's plan read on the numbers' worker just after a look took its figures: the figures it handed out are
    the old plan's, the plan it says it read is the new one from then on."""

    def __call__(self):
        out = super().__call__()
        self.read = self.on_disk = (12, 640)
        return out


def test_the_cache_is_keyed_on_the_plan_its_figures_came_from_not_one_read_during_the_build(tmp_path):
    """The look's figures are read before its build, the cache's key after it: a new plan read between the two (a
    Generate ending while the window looks) must not key the old plan's figures as the new one's — the next start would
    show them as current."""
    seed = window_seed.build()
    cache = str(tmp_path / "window_cache_ja.json")
    _version, table = seed.numbers()
    reader = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                          cache_file=cache, numbers=_ReloadedNumbers(table, 3, (11, 500), (11, 500)))
    reader.start()
    try:
        assert _wait(lambda: os.path.exists(cache))
    finally:
        reader.stop()
    with open(cache, encoding="utf-8") as f:
        assert json.load(f)["key"][3] == [11, 500]


class _LoadingNumbers(_PlanNumbers):
    """`moves.Numbers` at the start: nothing read yet (`why`), version 0 and no table, until `load` — the plan read on
    its worker, which the window asks for only after its first frame — hands the table over (the reader is told by
    its `refresh`, as `on_change` does)."""

    def __init__(self, table, read, on_disk):
        super().__init__({}, 0, None, on_disk)
        self._loaded = table, read
        self.said = "not read yet"

    def why(self):
        return self.said

    def load(self):
        self.table, self.read = self._loaded
        self.version, self.said = 1, None

    def changed(self, since):
        """`moves.Numbers.changed`: the ids whose figures changed after `since` — from version 0's empty table, the
        loaded table's own. The cached figures were never version 0's, so the reader mustn't ask from there."""
        return set() if since == self.version else set(self.table)


def _figures(view, keys):
    """The figures Current paints for the rows `keys`: each row's % known and *N new*, and each of its episodes'."""
    return {r.key: (r.pct, r.n_new, tuple((e.id, e.pct, e.n_new) for e in r.episodes))
            for r in view.rows if r.key in keys}


def test_the_first_screens_figures_never_blank_before_the_numbers_first_load(tmp_path):
    """The cached first screen shows last session's % known and *N new* at once; the first live look comes before the
    numbers have read the plan (their load starts after the first frame and takes a while on a big plan). Every view
    until the load answers keeps the cached rows' figures — never the rows without them and then back (a blink at
    every start) — and the load's own view shows the same figures."""
    for language in ("ja", "zh"):
        seed = window_seed.build(language=language)
        cache = str(tmp_path / f"window_cache_{language}.json")
        _version, table = seed.numbers()
        first = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                             cache_file=cache, numbers=_PlanNumbers(table, 3, (11, 500), (11, 500)))
        first.start()
        assert _wait(lambda: os.path.exists(cache))
        first.stop()
        numbers = _LoadingNumbers(table, (11, 500), (11, 500))
        again = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                             cache_file=cache, numbers=numbers)
        views, _ = _collect(again)
        again.start()
        try:
            assert _wait(lambda: any(not v.cached for _, v in views)), language     # the first live look, unloaded
            cached = views[0][1]
            assert cached.cached, language
            shown = _figures(cached, {r.key for r in cached.rows})
            assert any(n is not None for _pct, n, _eps in shown.values()), language   # the cache has figures to keep
            before = len(views)
            numbers.load()
            again.refresh()
            assert _wait(lambda: len(views) > before and again._numbers_version == 1), language
            for k, (_tid, view) in enumerate(views):
                assert _figures(view, shown) == shown, (language, k, view.cached)
        finally:
            again.stop()


def test_the_cached_figures_go_once_the_load_answers_and_a_cache_written_meanwhile_keeps_them(tmp_path):
    """The cached rows' figures last only until the numbers' first load answers: its own figures (another plan's
    stand-aside, faded; or none at all) replace them in the next view. A cache written while they last carries them,
    their fade and the plan they came from — never the key of a plan not read yet (None), which would match a start
    with no plan on disk and show figures for a plan that isn't there."""
    from app.services import moves
    seed = window_seed.build(language="zh")
    cache = str(tmp_path / "window_cache_zh.json")
    _version, table = seed.numbers()
    kept = moves.Kept(table)                                    # last session: the plan stood aside, figures faded
    first = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=_PlanNumbers(kept, 3, (11, 500), (11, 500)))
    first.start()
    assert _wait(lambda: os.path.exists(cache))
    first.stop()
    os.utime(cache, (0, 0))                                     # (a rewrite is seen by its mtime)
    numbers = _LoadingNumbers({}, (11, 500), (11, 500))         # the load will answer: no figures
    again = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=numbers)
    views, _ = _collect(again)
    again.start()
    try:
        assert _wait(lambda: any(not v.cached for _, v in views))
        live = [v for _, v in views if not v.cached][0]
        faded = [e.new_faded for r in live.rows for e in r.episodes if e.n_new is not None]
        assert faded and all(faded)                             # the cached figures, faded as they were shown
        assert _wait(lambda: os.path.getmtime(cache) > 0)       # written again while they last
        data = _read_running(cache)                             # (its reader runs on: it may write it again)
        assert data["key"][3] == [11, 500] and data["faded"] is True
        assert {r[0]: tuple(r[1:4]) for r in data["numbers"]}.items() <= dict(table).items()
        before = len(views)
        numbers.load()                                          # answers with no figures (no plan's numbers)
        again.refresh()
        assert _wait(lambda: len(views) > before and again._numbers_version == 1)
        assert all(r.n_new is None and r.pct is None for r in views[-1][1].rows)
    finally:
        again.stop()


def test_a_cache_owed_at_the_stop_while_the_cached_figures_last_keeps_them(tmp_path):
    """H-T2's stop (the window's command still waiting: the store's own view written under the key owed) while the
    numbers haven't read the plan yet — a quit in the first seconds: the view written is built with the cached figures
    the screen shows, never the numbers' empty table under that plan's key (the next start's rows without figures)."""
    seed = window_seed.build(language="ja")
    cache = str(tmp_path / "window_cache_ja.json")
    _version, table = seed.numbers()
    first = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=_PlanNumbers(table, 3, (11, 500), (11, 500)))
    first.start()
    assert _wait(lambda: os.path.exists(cache))
    first.stop()
    again = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=5.0,
                                         cache_file=cache, numbers=_LoadingNumbers(table, (11, 500), (11, 500)))
    views, _ = _collect(again)
    again._first_screen()
    again._look()                                        # the first live look, the numbers not read yet
    row = views[-1][1].rows[4]
    again.expect({e.id: "graduated" for e in row.episodes})
    again._look()                                        # the command's view: never cached, the key owed
    os.remove(cache)
    again.start()
    again.stop()                                         # the quit, the command still waiting
    with open(cache, encoding="utf-8") as f:
        data = json.load(f)
    assert data["key"][3] == [11, 500]
    written = {r[0]: tuple(r[1:4]) for r in data["numbers"]}
    assert written and written.items() <= dict(table).items()


def _cached_start(seed, cache, table, numbers):
    """A session that writes the first screen's cache (its figures `table`, the plan (11, 500)), then the next start's
    reader over `numbers` (its views collected), not started yet."""
    first = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=_PlanNumbers(table, 3, (11, 500), (11, 500)))
    first.start()
    assert _wait(lambda: os.path.exists(cache))
    first.stop()
    again = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                         cache_file=cache, numbers=numbers)
    views, _ = _collect(again)
    return again, views


def _shown_faded(view):
    """Every *N new* the view paints: whether each is faded (rows and episodes)."""
    return [r.new_faded for r in view.rows if r.n_new is not None] + \
        [e.new_faded for r in view.rows for e in r.episodes if e.n_new is not None]


def test_a_move_before_the_numbers_first_load_fades_the_cached_figures_and_the_next_start_shows_them_faded(tmp_path):
    """The cached rows' *N new* were worked out for the order as the cache was written. A move before the numbers'
    first load (a drop in the first seconds) changes *N new* on the moved row and every row after it, and the numbers
    can't follow it yet: the figures stay, faded — the rule for figures that can't follow the order — never shown as
    current. A cache written meanwhile keeps the fade (it is keyed on the new order), so the start after that, the
    load still not answered, shows them faded too (the intent keeper's probe, train 42)."""
    for language in ("ja", "zh"):
        seed = window_seed.build(language=language)
        cache = str(tmp_path / f"window_cache_{language}.json")
        _v, table = seed.numbers()
        again, views = _cached_start(seed, cache, table, _LoadingNumbers(table, (11, 500), (11, 500)))
        again.start()
        try:
            assert _wait(lambda: any(not v.cached for _, v in views)), language
            live = [v for _, v in views if not v.cached][-1]
            assert _shown_faded(live) and not any(_shown_faded(live)), language     # nothing moved yet: as cached
            now_ids = {r["id"] for r in seed.items if r["tier"] == "now"}
            mover = next(r for r in live.rows[2:]
                         if r.n_new is not None and all(e.id in now_ids for e in r.episodes))
            top = min(r["ord"] for r in seed.items if r["tier"] == "now")
            os.utime(cache, (0, 0))                                             # (a rewrite is seen by its mtime)
            seed.library.commit(items=[{"id": e.id, "ord": top - 1000 + k} for k, e in enumerate(mover.episodes)],
                                order=True)                                     # the learner drags it to the top
            assert _wait(lambda: views[-1][1].rows[0].key == mover.key), language
            moved = views[-1][1]
            assert moved.rows[0].n_new == mover.n_new, language                 # kept: never a blank ...
            assert all(_shown_faded(moved)), language                           # ... and faded, every row
            assert _wait(lambda: os.path.getmtime(cache) > 0), language         # the cache written again meanwhile
            again.stop()                                    # read once its writer is done (Flake-F4: never mid-replace)
            with open(cache, encoding="utf-8") as f:
                assert json.load(f)["faded"] is True, language
        finally:
            again.stop()
        third = library_reader.LibraryReader(seed.opener, language=seed.language, mining=seed.mining, poll=0.02,
                                             cache_file=cache, numbers=_LoadingNumbers(table, (11, 500), (11, 500)))
        views3, _ = _collect(third)
        third.start()
        try:
            assert _wait(lambda: any(not v.cached for _, v in views3)), language
            shown = views3[0][1]
            assert shown.cached and shown.rows[0].key == mover.key, language
            for _tid, view in views3:                                           # the cached screen and the looks
                assert _shown_faded(view) and all(_shown_faded(view)), (language, view.cached)
        finally:
            third.stop()


def test_a_command_on_its_way_before_the_numbers_first_load_fades_the_cached_figures(tmp_path):
    """The window's own command (*Move to Finished*, read in its new place before the store has it) moves the order as
    much as a drop the store holds: the cached figures fade at once, never at their old values in the new order while
    the write is on its way."""
    seed = window_seed.build(language="ja")
    cache = str(tmp_path / "window_cache_ja.json")
    _v, table = seed.numbers()
    again, views = _cached_start(seed, cache, table, _LoadingNumbers(table, (11, 500), (11, 500)))
    again._first_screen()
    again._look()                                        # the first live look: as cached
    assert not any(_shown_faded(views[-1][1]))
    row = views[-1][1].rows[1]
    again.expect({e.id: "graduated" for e in row.episodes})
    again._look()                                        # the command's view, the store not written yet
    view = views[-1][1]
    assert all(r.key != row.key for r in view.rows[:3])
    assert _shown_faded(view) and all(_shown_faded(view))


def test_a_cache_written_by_another_app_version_shows_its_figures_faded(tmp_path, monkeypatch):
    """An update since the cache was written: the plan is the old version's, and the numbers' load will find it out of
    date (a Generate first) — the cached figures are never the new engine's, so they show faded from the first screen
    on, as the load will keep them (`moves.Numbers.seed`), never as current and then gone."""
    seed = window_seed.build(language="zh")
    cache = str(tmp_path / "window_cache_zh.json")
    _v, table = seed.numbers()
    monkeypatch.setattr(library_reader, "APP_VERSION", "3.0.15", raising=False)
    again, views = _cached_start(seed, cache, table, _LoadingNumbers(table, (11, 500), (11, 500)))
    monkeypatch.setattr(library_reader, "APP_VERSION", "3.0.16")                # the update
    again.start()
    try:
        assert _wait(lambda: any(not v.cached for _, v in views))
        assert views[0][1].cached
        for _tid, view in views:                         # the first screen itself, and the looks after it
            assert _shown_faded(view) and all(_shown_faded(view)), view.cached
    finally:
        again.stop()


class _SeededNumbers(_LoadingNumbers):
    """`_LoadingNumbers` with `moves.Numbers.seed`: the figures the reader hands it before its first load (the ones a
    load that finds the plan out of date keeps, faded)."""

    def __init__(self, table, read, on_disk):
        super().__init__(table, read, on_disk)
        self.seeded = None

    def seed(self, table):
        if self.said == "not read yet":
            self.seeded = dict(table)


def test_a_cache_the_store_wrote_past_still_keeps_its_figures_faded_until_the_numbers_follow(tmp_path):
    """The store written since the cache (Kura-CC, 3.0.18, a tester's restart: Connect's record of a card made, a move
    by another program) — its rows aren't shown as the first screen (the order may have moved), but its *N new* are
    still the last ones shown: handed to the numbers, so a first load that finds the plan out of date (an update, a
    Generate running) keeps them faded, and the live rows paint them faded until the load answers — never every row's
    *N new* gone until the journey's Generate ends."""
    for language in ("ja", "zh"):
        seed = window_seed.build(language=language)
        cache = str(tmp_path / f"window_cache_{language}.json")
        _v, table = seed.numbers()
        numbers = _SeededNumbers(table, (11, 500), (11, 500))
        again, views = _cached_start(seed, cache, table, numbers)
        seed.library.commit()                            # a status write since: the state version moved
        again._first_screen()
        assert views == [], language                     # no first screen: the order may have moved
        assert numbers.seeded and {i: v[:3] for i, v in numbers.seeded.items()}.items() <= table.items(), language
        again._look()                                    # the first live look, the numbers' load not answered yet
        live = views[-1][1]
        assert not live.cached and _shown_faded(live) and all(_shown_faded(live)), language


def test_a_cache_of_a_library_built_again_hands_no_figures_on(tmp_path):
    """Another library (a new store id or epoch: its item ids aren't these) — its figures are never handed on."""
    seed = window_seed.build(language="ja")
    cache = str(tmp_path / "window_cache_ja.json")
    _v, table = seed.numbers()
    numbers = _SeededNumbers(table, (11, 500), (11, 500))
    again, views = _cached_start(seed, cache, table, numbers)
    with open(cache, encoding="utf-8") as f:
        data = json.load(f)
    data["key"][1] += 1                                  # the epoch it was written at: not this one
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(data, f)
    again._first_screen()
    assert views == [] and numbers.seeded is None
    again._look()
    assert all(r.n_new is None for r in views[-1][1].rows)


def test_a_damaged_cache_is_no_cache(tmp_path):
    seed = window_seed.build()
    cache = tmp_path / "window_cache_ja.json"
    cache.write_text("{not json", encoding="utf-8")
    reader = _reader(seed, cache_file=str(cache))
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views)
        assert not views[0][1].cached
    finally:
        reader.stop()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_first_screen_read_while_another_reader_replaces_the_cache_still_shows_it(tmp_path, monkeypatch, language):
    """FLAKES (TEST-FLAKES): Windows refuses an open while another reader's `os.replace` swaps the file in — the
    language switched away and back while the old reader's thread outlives its 2 s stop, or a virus scan holding it.
    The read was refused once and the start showed no cached first screen (the list waited for its first build). A
    probe replacing the cache in a loop: 53 of 300 first screens refused. Played here by one refused open."""
    seed = window_seed.build(language=language)
    cache = str(tmp_path / f"window_cache_{language}.json")
    first = _reader(seed, cache_file=cache)
    first.start()
    try:
        assert _wait(lambda: os.path.exists(cache))
    finally:
        first.stop()
    refused = []
    real_open = open

    def opening(path, *args, **kw):
        if path == cache and not refused:
            refused.append(path)                        # the moment the other reader's replace holds the name
            raise PermissionError(13, "Access is denied", path)
        return real_open(path, *args, **kw)
    monkeypatch.setattr(library_reader, "open", opening, raising=False)
    again = _reader(seed, cache_file=cache)
    views, _ = _collect(again)
    again.start()
    try:
        assert _wait(lambda: views)
        assert refused and views[0][1].cached
    finally:
        again.stop()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_cache_write_while_another_program_holds_the_file_a_moment_still_lands(tmp_path, monkeypatch, language):
    """FLAKES (TEST-FLAKES): the other side of the race above. While anything holds the cache open (a reader, a virus
    scan), Windows refuses the `os.replace` that writes it; the write was dropped at once — at the window's close, the
    next start got an older cache. Here a real open handle holds it and lets go at the first refusal: the write lands."""
    seed = window_seed.build(language=language)
    cache = str(tmp_path / f"window_cache_{language}.json")
    reader = _reader(seed, cache_file=cache)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: os.path.exists(cache))
    finally:
        reader.stop()
    with open(cache, encoding="utf-8") as f:
        before = json.load(f)
    held = [open(cache, "rb")]                          # shares read and write, never delete: a replace is refused
    refused = []
    real_replace = os.replace

    def replacing(src, dst):
        try:
            return real_replace(src, dst)
        except PermissionError:
            if dst == cache and not held[0].closed:
                refused.append(dst)
                held[0].close()                         # the other program lets go: the next try lands
            raise
    monkeypatch.setattr(os, "replace", replacing)
    time.sleep(0.002)                                   # (a clock tick: the new `written_at` differs)
    try:
        reader._write_cache(views[-1][1], before["key"])
    finally:
        held[0].close()
    with open(cache, encoding="utf-8") as f:
        after = json.load(f)
    assert after["written_at"] > before["written_at"]
    assert bool(refused) == (os.name == "nt")           # Windows refused the held file once; elsewhere it never does


def test_getting_ready_and_read_only_give_their_states_with_rows():
    seed = window_seed.build(mode="json", reason="not ready")
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "getting-ready")
        assert views[-1][1].rows                           # read-only, from the last copy
        seed.library.set_mode("read-only", "damaged")
        assert _wait(lambda: views[-1][1].state == "read-only" and views[-1][1].reason == "damaged")
        seed.library.set_mode("store")
        assert _wait(lambda: views[-1][1].state == "full")
    finally:
        reader.stop()


def test_a_read_that_fails_keeps_the_last_view_busy_then_recovers():
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        good = views[-1][1]
        real = seed.opener.handle

        class Locked:
            def data_version(self):
                raise RuntimeError("database is locked")
        seed.opener.handle = lambda: Locked()
        assert _wait(lambda: views[-1][1].busy)
        assert views[-1][1].rows == good.rows
        seed.opener.handle = real
        seed.library.commit(items=[{"id": seed.items[0]["id"], "watched": 1}])
        assert _wait(lambda: not views[-1][1].busy)
    finally:
        reader.stop()


def test_a_listener_that_raises_never_stops_the_reader():
    seed = window_seed.build()
    reader = _reader(seed)
    reader.subscribe(lambda v: 1 / 0)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views)
        seed.library.commit(items=[{"id": seed.items[0]["id"], "watched": 1}])
        n = len(views)
        assert _wait(lambda: len(views) > n)
    finally:
        reader.stop()



def test_a_data_version_move_that_changes_nothing_builds_nothing():
    """A-7: SQLite moves `data_version` on a checkpoint too; a read that brings nothing the window shows publishes no
    new view."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        time.sleep(0.1)
        n, builds = len(views), reader.builds
        with seed.library._lock:
            seed.library._data_version += 1               # another connection's checkpoint: no row changed
        assert _wait(lambda: reader.skipped >= 1)
        assert len(views) == n and reader.builds == builds
    finally:
        reader.stop()


def test_cards_made_without_a_feed_row_still_show():
    """A-8: L3.1's `record_made` doesn't put the item in the feed; the reader asks every change for the cards."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        row = next(r for r in views[-1][1].rows if r.status.kind == "waiting")
        item = row.episodes[0].id
        with seed.library._lock:
            seed.library._cards[item] = [1, 2, 3]
            seed.library._data_version += 1
        assert _wait(lambda: any(e.cards == 3 for r in views[-1][1].rows for e in r.episodes if e.id == item))
    finally:
        reader.stop()


def test_the_stores_mode_is_asked_at_the_start_not_every_poll():
    """A-5: the real opener's `check()` probes the file; while the store is in use it's asked once."""
    seed = window_seed.build()
    calls = []
    real = seed.opener.check
    seed.opener.check = lambda: (calls.append(1), real())[1]
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views)
        time.sleep(0.5)                                  # ~25 polls
        assert len(calls) <= 2
    finally:
        reader.stop()


def test_a_store_that_turns_busy_keeps_its_rows_under_the_bar():
    """A-6: with no handle to read (busy, damaged, newer) the last rows stay, the bar says why."""
    from tests.fixtures import standin_store

    class NoCopy(standin_store.StandinOpener):
        fallback_handle = None
    seed = window_seed.build()
    opener = NoCopy(seed.library)
    reader = library_reader.LibraryReader(opener, numbers=seed.numbers, poll=0.02)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        rows = views[-1][1].rows
        seed.library.set_mode("read-only", "busy")
        assert _wait(lambda: views[-1][1].state == "read-only", timeout=6.0)
        assert views[-1][1].rows == rows and views[-1][1].reason == "busy"
    finally:
        reader.stop()


def test_a_view_and_the_cached_first_screen_carry_the_stores_epoch(tmp_path):
    """The window lets its picks go when the library is rebuilt or reset in the same language (picks are keyed by
    piece id, and a new store numbers its pieces from 1), so every view names the epoch it was read at — the cached
    first screen too (its key matched the store's). Wrong, a view carried none: a pick outlived its library."""
    seed = window_seed.build()
    epoch = seed.library._meta["epoch"]
    cache = str(tmp_path / "window_cache_ja.json")
    first = _reader(seed, cache_file=cache)
    views, _ = _collect(first)
    first.start()
    try:
        assert _wait(lambda: os.path.exists(cache))
        assert views[-1][1].epoch == epoch and not views[-1][1].cached
    finally:
        first.stop()
    again = _reader(seed, cache_file=cache)
    views, _ = _collect(again)
    again.start()
    try:
        assert _wait(lambda: views)
        assert views[0][1].cached and views[0][1].epoch == epoch
        seed.library.commit(new_epoch=True)                                  # rebuilt: the next view names it
        assert _wait(lambda: views[-1][1].epoch == epoch + 1)
    finally:
        again.stop()


def test_a_status_write_keeps_a_stale_cache_out(tmp_path):
    """A-9: the cache key is the store's (id, epoch, state version): a watched tick since it was written keeps it out."""
    seed = window_seed.build()
    cache = str(tmp_path / "window_cache_ja.json")
    first = _reader(seed, cache_file=cache)
    first.start()
    assert _wait(lambda: os.path.exists(cache))
    first.stop()
    seed.library.commit(items=[{"id": seed.items[0]["id"], "watched": 1}])
    again = _reader(seed, cache_file=cache)
    views, _ = _collect(again)
    again.start()
    try:
        assert _wait(lambda: views)
        assert not views[0][1].cached
    finally:
        again.stop()


def test_the_tiers_stay_in_order_through_moves_and_status_writes():
    """The reader keeps each tier sorted between changes: a status write swaps a row in place; a move (a new `ord`)
    sorts its tier again — the view's order is always the store's."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        keys = [r.key for r in views[-1][1].rows]
        third = views[-1][1].rows[2]
        seed.library.commit(items=[{"id": third.episodes[0].id, "watched": 1}])     # a status write
        assert _wait(lambda: views[-1][1].rows[2].episodes[0].watched)
        assert [r.key for r in views[-1][1].rows] == keys
        moved = [e.id for e in third.episodes]                                       # the third row to the top
        top = min(r["ord"] for r in seed.items if r["tier"] == "now")
        seed.library.commit(items=[{"id": i, "ord": top - 1000 + k} for k, i in enumerate(moved)], order=True)
        assert _wait(lambda: views[-1][1].rows[0].key == third.key)
        assert [r.key for r in views[-1][1].rows][1:3] == keys[:2]
    finally:
        reader.stop()


def test_a_card_deleted_in_anki_takes_its_mark_away(monkeypatch):
    """Sonic (2026-10-07): a card the learner deleted shows nothing. When the store records the deletion (`data_version`
    moves, no feed row), the reader asks every item's cards again within CARDS_ALL_S and the ✓ goes."""
    monkeypatch.setattr(library_reader, "CARDS_ALL_S", 0.2)
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        item = next(e.id for r in views[-1][1].rows for e in r.episodes if e.cards > 0)
        with seed.library._lock:
            seed.library._cards.pop(item, None)
            seed.library._data_version += 1             # one move: the cards go stale, all re-asked past CARDS_ALL_S
        assert _wait(lambda: all(e.cards == 0 and e.status.kind != "in_anki"
                                 for r in views[-1][1].rows for e in r.episodes if e.id == item))
    finally:
        reader.stop()


def test_with_no_handle_a_new_numbers_version_builds_and_the_same_version_builds_nothing():
    """W12: with no store handle (read-only, no copy to fall back on) the last rows stay, but the plan's numbers still
    belong to the view: a new numbers version publishes a new view; the same version builds nothing more."""
    from tests.fixtures import standin_store

    class NoCopy(standin_store.StandinOpener):
        fallback_handle = None
    seed = window_seed.build()
    seed.library.set_mode("read-only", "busy")
    reader = library_reader.LibraryReader(NoCopy(seed.library), language=seed.language, numbers=seed.numbers,
                                          poll=0.02)
    views, _ = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "read-only", timeout=6.0)
        builds = reader.builds
        time.sleep(0.5)                                  # ~25 polls with the same numbers version: no build
        assert reader.builds == builds
        item = next(iter(seed.numbers.table))
        n = len(views)
        seed.numbers.set(item, (1, 2, 3))                # a new numbers version, no handle to read
        assert _wait(lambda: len(views) > n)
        assert reader.builds > builds
    finally:
        reader.stop()


def test_the_first_screens_cache_is_written_at_the_next_quiet_look_not_in_the_look_that_built_it(tmp_path, monkeypatch):
    """Speed round 5: the cache's JSON used to be written in the same look that published the view, holding Python's
    lock while the window took that view in. Now the view's cache waits for the next look that finds the store
    unchanged, and a reader stopped after one view still leaves its cache written (the stop's flush)."""
    seed = window_seed.build()
    cache = tmp_path / "window_cache_ja.json"
    reader = _reader(seed, cache_file=str(cache))
    writes = []
    real_write = reader._write_cache

    def spy(view, key, numbers=None):
        writes.append(key)
        real_write(view, key, numbers)
    monkeypatch.setattr(reader, "_write_cache", spy)
    views, _ = _collect(reader)
    reader._look()                                       # the look that builds the view
    assert len(views) == 1 and writes == [] and not cache.exists()
    reader._look()                                       # a quiet look: the store is unchanged
    assert len(writes) == 1 and cache.exists()
    reader._look()                                       # nothing due any more
    assert len(writes) == 1

    # the stop's flush, isolated: a long poll means no quiet look runs before the reader is stopped
    stopper_cache = tmp_path / "window_cache_stop_ja.json"
    stopper = library_reader.LibraryReader(seed.opener, language=seed.language, numbers=seed.numbers,
                                           poll=5.0, cache_file=str(stopper_cache))
    views2, _ = _collect(stopper)
    stopper.start()
    try:
        assert _wait(lambda: views2)
        time.sleep(0.5)                                  # the poll is 5 s: no second look has run yet
        assert not stopper_cache.exists()
    finally:
        stopper.stop()
    assert stopper_cache.exists()


def test_a_tier_re_sorted_from_its_own_items_stays_in_the_stores_order_through_every_change():
    """Speed round 5: a tier that moved is sorted again from its own items and the items that came into it, never from
    every item. Whatever the change — an arrival in Now, an item moved from Soon into Now, a new place inside Goal, an
    item removed — every tier must still list its items in the store's order, or the learner sees the wrong next word.
    No thread here: the reader's look is run by hand, so each change is checked the moment it lands."""
    seed = window_seed.build()
    reader = _reader(seed)
    reader._look()

    def assert_store_order(why):
        tiers = reader._sorted_tiers()
        ref = view_rows._by_tier(reader._items)
        for t in set(tiers) | set(ref):
            got = [r["id"] for r in tiers.get(t, [])]
            want = [r["id"] for r in ref.get(t, [])]
            assert got == want, f"{why}: tier {t} is out of the store's order"

    assert_store_order("the first view")
    now = [r for r in seed.items if r["tier"] == "now"]
    top = min(r["ord"] for r in now)

    newcomer = dict(now[0], id=10 ** 6, piece_id=10 ** 6, ord=now[0]["ord"] - 0.5,
                    rel_path="HighPriority/新着/新着 - 01.srt", title="新着 - 01.srt")
    seed.library.commit(items=[newcomer], order=True)                 # an arrival in Now
    reader._look()
    assert 10 ** 6 in [r["id"] for r in reader._sorted_tiers()["now"]]
    assert_store_order("an arrival in Now")

    mover = next(r["id"] for r in seed.items if r["tier"] == "soon")
    seed.library.commit(items=[{"id": mover, "tier": "now", "ord": top - 100}], order=True)   # Soon -> Now
    reader._look()
    assert mover in [r["id"] for r in reader._sorted_tiers()["now"]]
    assert_store_order("an item moved from Soon into Now")

    goal = [r for r in seed.items if r["tier"] == "goal"]
    last = max(r["ord"] for r in goal)
    first_goal = min(goal, key=lambda r: r["ord"])
    seed.library.commit(items=[{"id": first_goal["id"], "ord": last + 1}], order=True)       # to the end of Goal
    reader._look()
    assert_store_order("an ord change within Goal")

    seed.library.commit(gone=[("item", now[-1]["id"])], order=True)  # a removal from Now
    reader._look()
    assert now[-1]["id"] not in [r["id"] for r in reader._sorted_tiers()["now"]]
    assert_store_order("a removal from Now")


def test_a_full_cards_re_ask_that_finds_the_same_counts_builds_and_publishes_nothing(monkeypatch):
    """The ✓ counts on Current and Finished rows are asked again for every item every CARDS_ALL_S, because a card can
    be made in Anki without moving its row. When the store answers with the same counts, the reader must keep the same
    dict and build and publish nothing: a re-ask that changes nothing costs the learner no redraw."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader._look()                                       # the first look: the full read and the first view
    assert len(views) == 1
    before, builds = reader._cards, reader.builds

    handle = seed.opener.handle()                        # the reader's own handle (this thread's), so the spy sees its asks
    asked = []
    real_cards_of = handle.cards_of

    def spy(item_ids):
        asked.append(list(item_ids))
        return real_cards_of(item_ids)
    monkeypatch.setattr(handle, "cards_of", spy)
    monkeypatch.setattr(library_reader, "CARDS_ALL_S", 0.0)  # every item is due again at once
    reader._cards_stale = True

    reader._look()                                       # the forced full re-ask, with the same answers

    assert asked, "the full re-ask must really run, or the test proves nothing"
    assert reader.builds == builds and len(views) == 1
    assert reader._cards is before



def test_M41_B2_the_cards_full_pass_asks_only_current_and_finished_and_never_while_a_drag_holds(monkeypatch):
    """The cards' full pass every CARDS_ALL_S (12-23 ms of Python's lock at 20,000 files) fell inside a drag's slide.
    It waits for the drop, asks only the items whose rows show cards (Current and Finished, from the reader's sorted
    tiers), and a card made in Anki meanwhile for a Finished file still shows once the drag is over."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader._look()                                       # the first look: the full read and the first view
    handle = seed.opener.handle()                        # the reader's own handle (this thread's)
    asked = []
    real_cards_of = handle.cards_of

    def spy(item_ids):
        asked.append(list(item_ids))
        return real_cards_of(item_ids)
    monkeypatch.setattr(handle, "cards_of", spy)
    monkeypatch.setattr(library_reader, "CARDS_ALL_S", 0.0)  # every item is due again at once
    fin = next(r["id"] for r in seed.items if r["tier"] == "graduated" and not seed.library._cards.get(r["id"]))
    reader.hold()                                        # a drag
    with seed.library._lock:
        seed.library._cards[fin] = [7, 8]                # made in Anki: no feed row, data_version moves
        seed.library._data_version += 1
    reader._look()
    assert asked == [] and reader._cards.get(fin) is None    # read under the hand, no full pass
    reader.release()                                     # the drop
    reader._look()
    want = sorted(r["id"] for r in seed.items if r["tier"] in ("now", "soon", "graduated"))
    assert len(asked) == 1 and sorted(asked[0]) == want
    assert reader._cards[fin] == 2
    assert any(e.cards == 2 for m in views[-1][1].finished for r in m.rows for e in r.episodes if e.id == fin)


def _busy_commit(seed, n):
    """One more episode for the store to report: another program writing to the library all the time."""
    hero = next(r for r in seed.items if r["tier"] == "now")
    new_id = max(r["id"] for r in seed.items) + 1 + n
    seed.library.commit(items=[dict(hero, id=new_id, piece_id=9000 + n, ord=hero["ord"] - 512 - n,
                                    rel_path="HighPriority/Busy/busy - %d.srt" % n, title="busy - %d.srt" % n)],
                        order=True)


def test_a_store_that_never_rests_still_gets_its_first_screen_cache_written_within_cache_latest_s(tmp_path, monkeypatch):
    """A window keeps its first screen for the next start. A store that another program writes to all the time never
    gives a quiet look, so without the time limit the cache would never be written; past CACHE_LATEST_S it is written
    in a busy look too, and a restart still opens on the last screen."""
    seed = window_seed.build()
    cache = tmp_path / "window_cache_ja.json"
    monkeypatch.setattr(library_reader, "CACHE_LATEST_S", 0.0)     # the time is already up at the first look
    reader = _reader(seed, cache_file=str(cache))
    views, _ = _collect(reader)
    reader._look()                                       # the look that builds the view: nothing quiet has run
    assert len(views) == 1 and cache.exists()
    with open(cache, encoding="utf-8") as f:
        assert json.load(f)["version"] == library_reader.CACHE_VERSION
    for n in range(3):
        _busy_commit(seed, n)
        reader._look()                                   # every look finds a change: no quiet look ever runs
        assert len(views) == n + 2                       # each look really was busy (a view was published)


def test_busy_looks_inside_cache_latest_s_write_no_cache_while_the_window_takes_views_in(tmp_path, monkeypatch):
    """The other side of the same rule: a store busy for less than CACHE_LATEST_S still waits for a quiet look, so no
    cache JSON is written while the window is taking views in (speed round 5's hold on the window)."""
    seed = window_seed.build()
    cache = tmp_path / "window_cache_ja.json"
    monkeypatch.setattr(library_reader, "CACHE_LATEST_S", 3600.0)
    reader = _reader(seed, cache_file=str(cache))
    views, _ = _collect(reader)
    reader._look()
    for n in range(3):
        _busy_commit(seed, n)
        reader._look()
    assert len(views) == 4 and not cache.exists()


def test_an_order_or_pins_move_by_any_writer_is_told_once_and_new_files_alone_tell_nothing():
    """W3.5 row 7 (the map's §3 fix 4): the re-order host and the journey keeper hear of a move through the reader —
    whoever made it (the window, hato, the command line, the Tk Content Manager) — once per change of the order or the
    pins. The first look only learns the versions (the start's catch-up covers what was owed before), a look that
    finds nothing new tells nothing, and new files alone (availability) or a checkpoint start nothing (2.5's button)."""
    seed = window_seed.build()
    reader = _reader(seed)
    moves = []
    reader.subscribe_moves(lambda language, versions: moves.append((language, versions["order_version"],
                                                                    versions["pins_version"])))
    reader._look()
    assert moves == []                                   # the first look: nothing moved since the window opened
    seed.library.commit(order=True)                      # another program's move (a hato drop into NOW)
    reader._look()
    reader._look()                                       # the same versions again: not told twice
    assert len(moves) == 1 and moves[0][0] == "ja"
    seed.library.commit(pins=True)                       # a pin
    reader._look()
    assert len(moves) == 2 and moves[1][2] == moves[0][2] + 1
    hero = next(r for r in seed.items if r["tier"] == "now")
    new_id = max(r["id"] for r in seed.items) + 1
    seed.library.commit(items=[dict(hero, id=new_id, tier="arrivals", rel_path="HighPriority/Hato/新しい話.srt",
                                    title="新しい話.srt", piece_id=9998)], availability=True)
    with seed.library._lock:
        seed.library._data_version += 1                  # a checkpoint: no row, no version
    reader._look()
    reader._look()
    assert len(moves) == 2


def test_a_move_listener_that_raises_never_stops_the_reader():
    seed = window_seed.build()
    reader = _reader(seed)
    heard = []

    def broken(language, versions):
        raise RuntimeError("a listener's fault")
    reader.subscribe_moves(broken)
    reader.subscribe_moves(lambda language, versions: heard.append(versions["order_version"]))
    views, _ = _collect(reader)
    reader._look()
    seed.library.commit(order=True)
    reader._look()
    assert len(heard) == 1 and not views[-1][1].busy


# --- W3.2 L1 fix round: B1, the hour ------------------------------------------------------------------------------ #
def test_B1_an_hour_after_the_open_the_watched_reader_owes_one_full_sync_and_sleeps_again_never_spins(tmp_path,
                                                                                                    monkeypatch):
    """The window's watch has no hourly round of its own: an hour after its last full look the Lookout's round falls
    due, and only `looked()` moves it. The reader owes one full sync then and calls it; it waits the next hour, never
    0 s for the rest of the session (a core at 100 % from the second hour on)."""
    from app import library_store, library_watch
    import pytest
    if not library_watch.watchable():
        pytest.skip("the tree watch is Windows'")
    os.makedirs(tmp_path / "HighPriority" / "葬送のフリーレン")
    clock = [1000.0]
    synced = []
    monkeypatch.setattr(library_store, "sync_for_window", lambda store, folders=None: synced.append(folders))
    seed = window_seed.build()
    reader = _reader(seed, watch=lambda store, wake: library_watch.Lookout(
        str(tmp_path), under=["HighPriority"], wake=wake, clock=lambda: clock[0]).open())
    seed.opener.check()                                      # the store can be used (the reader's own first look)
    h = seed.opener.handle()
    try:
        reader._watching(h)                                  # the open: its full sync
        assert _wait(lambda: synced == [None] and not reader._syncing)
        assert reader._timeout() > library_watch.ROUND_S - 1
        clock[0] += library_watch.ROUND_S + 1                # the hour went by
        assert reader._lookout.timeout() == 0.0              # the round is due: what made the reader spin
        reader._watching(h)
        assert _wait(lambda: synced == [None, None] and not reader._syncing)
        assert reader._timeout() > library_watch.ROUND_S - 1  # asleep until the next hour
        reader._watching(h)
        assert synced == [None, None]                        # owed once, not every look
    finally:
        reader._unwatch()


def test_B1_while_the_store_cant_be_used_a_due_watch_timer_waits_the_poll_never_zero(tmp_path):
    """Read-only or busy, the reader never reaches `_watching` (which takes what the watch says is due): a timer due
    meanwhile (the hour, a settled folder) floors the wait at `poll` — never a loop of looks back to back."""
    from app import library_watch
    import pytest
    if not library_watch.watchable():
        pytest.skip("the tree watch is Windows'")
    clock = [1000.0]
    seed = window_seed.build()
    reader = _reader(seed)
    reader._lookout = library_watch.Lookout(str(tmp_path), wake=reader._wake, clock=lambda: clock[0]).open()
    try:
        clock[0] += library_watch.ROUND_S + 1
        assert reader._lookout.timeout() == 0.0
        reader._mode = ("read_only", "葬送のフリーレン is being moved")
        assert reader._timeout() >= reader.poll
        reader._cards_stale, reader._cards_all_at = True, 0.0
        assert reader._timeout() >= reader.poll
    finally:
        reader._lookout.close()


def test_B_a_deaf_bell_looks_every_poll_and_a_sync_owed_by_a_busy_store_is_tried_again_within_it():
    """A live bell sleeps the reader until something rings; with no bell (deaf) it looks every `poll`, as before. A
    sync the store was too busy for is owed, and the reader's own retry hands it back within `poll` — a hand copy
    never waits for some later commit to show."""
    seed = window_seed.build()
    reader = _reader(seed)

    class Listening:                                     # a live bell with nothing due for an hour
        deaf = False

        def timeout(self):
            return 3600.0
    reader._lookout = Listening()
    assert reader._timeout() == 3600.0
    reader._lookout.deaf = True                          # no bell to hear other programs by: every poll
    assert reader._timeout() == reader.poll
    reader._lookout.deaf = False
    reader._owed = ({"HighPriority/葬送のフリーレン"}, False, False)
    assert reader._timeout() <= reader.poll


def test_B_stop_closes_the_sync_workers_own_store_handle_on_that_worker():
    """The sync worker opened its own handle (a connection per thread): the reader's stop has that worker close it,
    so no handle is left holding the library file after the window closes."""
    from app.services.automation import Worker
    seed = window_seed.build()
    reader = _reader(seed)
    closed, where = threading.Event(), []

    class Opener:
        def close(self):
            where.append(threading.current_thread().name)
            closed.set()
    reader.opener = Opener()
    reader._syncer = Worker("library-sync-ja")
    reader._syncer.put(lambda: None)                     # its thread running, as after a sync
    reader._unwatch()
    assert closed.wait(30) and where == ["library-sync-ja"]


# --- W3.2 L1 fix round: S1, a large library's sync in its own process --------------------------------------------- #
def test_S1_a_large_librarys_sync_helper_that_finds_the_store_busy_or_fails_raises_busy_so_the_reader_keeps_it_owed(
        monkeypatch):
    """From `SYNC_IN_PROCESS_AT` items the sync runs in a helper process. Its exit code was ignored: busy (Connect
    holding the lock), failed or out of time all read as done, and a hand copy or hato drop made meanwhile waited
    for some later report. Now each raises `StoreBusy`, as the in-process sync does, and the reader keeps it owed."""
    import subprocess
    import pytest
    from app import library_store as ls
    from tests.test_library_store_support import migrated
    store = migrated("ja", shows=1, episodes=2)
    try:
        monkeypatch.setattr(ls, "SYNC_IN_PROCESS_AT", 0)
        asked = []

        def helper(code):
            def run(args, **kw):
                asked.append(args)
                if code == "timeout":
                    raise subprocess.TimeoutExpired(args, kw.get("timeout"))
                return subprocess.CompletedProcess(args, code)
            return run
        for code in (ls.EXIT_BUSY, ls.EXIT_FAILED, "timeout"):
            monkeypatch.setattr(subprocess, "run", helper(code))
            with pytest.raises(ls.StoreBusy):
                ls.sync_for_window(store, folders=["HighPriority"])
        for code in (ls.EXIT_DONE, ls.EXIT_NOTHING, ls.EXIT_NEEDS_YOU):
            monkeypatch.setattr(subprocess, "run", helper(code))
            assert ls.sync_for_window(store) is None
        assert asked[0][-2:] == ["--folder", "HighPriority"]
    finally:
        store.close()


def test_S1_the_sync_helper_answers_a_busy_store_with_its_own_code_never_failed(monkeypatch):
    """`sync_process` (the helper's `sync`): a store busy under another program's lock is EXIT_BUSY (try again), a
    real failure EXIT_FAILED — both owed again by the window, told apart in the helper's log."""
    from app import library_store as ls

    class Busy:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def sync_disk(self, folders=None):
            raise ls.StoreBusy("ぼっち・ざ・ろっく！ is being saved by another program")
    monkeypatch.setattr(ls, "update_staged", lambda: False)
    monkeypatch.setattr(ls, "open_store", lambda *a, **kw: Busy())
    assert ls.sync_process("ja") == ls.EXIT_BUSY
    monkeypatch.setattr(Busy, "sync_disk", lambda self, folders=None: 1 / 0)
    assert ls.sync_process("ja") == ls.EXIT_FAILED


# --- P4.1 L2 (row 4.1.10, W-A1): Connect's feed through the reader ------------------------------------------------ #
def test_connects_feed_reaches_the_view_and_an_unchanged_feed_builds_nothing():
    """The window's Connect feed (`feed.Provider`, ticked by the status line) hands the reader its last Feed
    (`latest`, no stamp of its own) and wakes it when the Feed changed (`on_change` → `refresh`): the stones show
    Connect's wait at once, and a tick that found Connect unchanged — the same Feed object — builds and publishes
    nothing (S19). Connect's stand-in record names the seed's own top episode; its reason is the runner's."""
    from app.connect import feed, runner
    seed = window_seed.build()
    first = view_rows.build({r["id"]: r for r in seed.items}, {w["id"]: w for w in seed.works}, {"mine_line": 20},
                            mining=seed.mining())
    top = {"id": next(e.id for r in first.rows for e in r.episodes if e.status.kind == "waiting")}   # waits its turn
    stamps, reads = [["a"]], []

    def read(languages=None):
        reads.append(1)
        jobs = [{"item": top["id"], "job": 1, "state": "waiting", "reason": runner.ANKI_CLOSED, "kind": "mine"}]
        return {"stamp": list(stamps[-1]), "running": False,
                "languages": {seed.language: {"line": runner.ANKI_CLOSED, "jobs": jobs}}}
    provider = feed.Provider(seed.language, lambda: {"connect_enabled": True},
                             stamp=lambda languages=None: list(stamps[-1]), read=read)
    reader = _reader(seed, connect=provider.latest)
    provider.on_change = reader.refresh
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")

        def status_of_top():
            return next(e.status for r in views[-1][1].rows for e in r.episodes if e.id == top["id"])
        assert runner.ANKI_CLOSED not in status_of_top().tip, "no look yet: the view as without Connect"
        provider.feed()                                       # the status line's tick
        # M-3 A (Sonic 2026-10-22): a wait on Anki takes *Mine now*; its hover says what the press does
        assert _wait(lambda: status_of_top().tip == view_rows.STRINGS["tip_ask_anki"].format(tip=runner.ANKI_CLOSED))
        assert views[-1][1].connect is provider.latest()
        time.sleep(0.1)
        builds, n = reader.builds, len(views)
        for _ in range(3):                                    # ticks with Connect unchanged
            provider.feed()
        stamps.append(["b"])                                  # a stamp moved by nothing the window shows
        provider.feed()
        time.sleep(0.3)
        assert (reader.builds, len(views)) == (builds, n) and reads == [1, 1]
    finally:
        reader.stop()


# --- LM11b G1: the feed's pieces (a group's kind and name) ---------------------------------------------------------- #
import pytest                                                                         # noqa: E402


def test_LM11b_G1_the_reader_keeps_the_feeds_pieces_replaced_on_a_full_read_and_merged_on_a_delta():
    """The feed carries each piece's kind and name (Kura's LM11: every piece on a full read, a delta only the pieces
    of the rows it changed). Wrong, a rename would never reach the row, or a delta would forget every other group."""
    reader = library_reader.LibraryReader(None, language="ja")
    group = {"id": 10, "title": None, "kind": "group"}
    run = {"id": 3, "title": "白銀の書庫番", "kind": "run"}
    reader._merge({"full": True, "items": [], "works": [], "gone": [], "version": 1, "epoch": "e",
                   "pieces": [group, run]})
    assert reader._pieces == {10: group, 3: run}
    reader._merge({"full": False, "items": [], "works": [], "gone": [], "version": 2, "epoch": "e",
                   "pieces": [{"id": 10, "title": "日曜の夜に見るもの", "kind": "group"}, dict(run)]})
    assert reader._pieces[10]["title"] == "日曜の夜に見るもの"
    assert reader._pieces[3] is run                   # an equal piece keeps its object: its row stays cached
    reader._merge({"full": False, "items": [], "works": [], "gone": [], "version": 3, "epoch": "e"})  # no pieces
    assert set(reader._pieces) == {10, 3}
    reader._merge({"full": True, "items": [], "works": [], "gone": [], "version": 4, "epoch": "e2", "pieces": [run]})
    assert reader._pieces == {3: run}                 # a full read replaces them


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_LM11b_G1_on_a_real_store_two_shows_grouped_reach_the_view_as_one_row_and_a_rename_follows(language):
    """End to end on a migrated store: another handle groups two Current shows (`Store.group`), the reader's delta read
    brings one row "<first show> + 1 more" holding both shows' files; *Rename…*'s write (`rename_piece`) shows the name.
    Wrong, the window would keep two rows, or a stale name, until a restart."""
    from app.services import moves
    from tests.test_library_store_support import migrated
    store = migrated(language)
    reader = library_reader.LibraryReader(moves.store_opener(language), language=language, poll=0.02)
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        shows = [r for r in views[-1][1].rows if r.tier == "now" and r.n_files > 1 and r.piece_id is not None][:2]
        assert len(shows) == 2
        a, b = shows
        before = len(views[-1][1].rows)
        store.group(piece_ids=[a.piece_id, b.piece_id])
        name = f"{a.title} + 1 more"
        assert _wait(lambda: any(r.group and r.title == name for r in views[-1][1].rows))
        row = next(r for r in views[-1][1].rows if r.group)
        assert row.work_id == a.work_id and row.n_files == a.n_files + b.n_files
        assert row.line == f"{row.n_files} files · 2 shows" and len(views[-1][1].rows) == before - 1
        store.rename_piece(row.piece_id, "日曜の夜に見るもの")
        assert _wait(lambda: any(r.group and r.title == "日曜の夜に見るもの" for r in views[-1][1].rows))
    finally:
        reader.stop()
        store.close()


def _grouped_store(language):
    """A migrated store whose first two NOW shows (four episodes each) are grouped -> (store, group piece id)."""
    from tests.test_library_store_support import migrated
    store = migrated(language)
    shows = []
    for i in store.ids("now"):
        it = store.item(i)
        if it["parent_folder"] and it["piece_id"] not in shows:
            shows.append(it["piece_id"])
    return store, store.group(piece_ids=shows[:2]).piece_id


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_LM11b_G1_on_a_real_store_a_group_the_soon_line_cuts_between_its_shows_is_one_row_with_one_key(language):
    """IK-1 end to end: the store keeps the group one piece in NOW and Soon when the line falls inside it — here
    between its two shows, so no show runs through the line. The view holds it once, above the line, its Soon files
    from `soon_from` on. Wrong, two rows would share its key."""
    from app.services import moves
    store, group = _grouped_store(language)
    store.set_soon_line(4)                            # after the first show's four episodes, inside the group
    reader = library_reader.LibraryReader(moves.store_opener(language), language=language, poll=0.02)
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        view = views[-1][1]
        keys = [r.key for r in view.rows]
        assert len(keys) == len(set(keys)) and keys.count(f"p{group}") == 1
        row = next(r for r in view.rows if r.key == f"p{group}")
        assert row.group and row.n_files == 8 and (row.soon_from, row.soon_piece) == (4, group)
        assert [ln.after for ln in view.lines if ln.kind == "soon"] == [view.rows.index(row)]
    finally:
        reader.stop()
        store.close()


def test_LM11b_G1_after_a_restart_the_first_screen_shows_the_group_and_the_full_read_after_it_gives_it_again(
        tmp_path):
    """IK-10: the first screen's cache keeps a group a group (its name, `group` True), and the live full read that
    replaces it gives the same group row. Wrong, a restart would flash the group as its first show, or lose it."""
    from app.services import moves
    store, group = _grouped_store("ja")
    cache = str(tmp_path / "window_cache_ja.json")
    at = view_rows.Row._fields.index("group")

    def cached_group():
        try:
            rows = json.load(open(cache, encoding="utf-8"))["view"]["rows"]
        except (OSError, ValueError, KeyError):
            return False
        return any(r[at] for r in rows)
    reader = library_reader.LibraryReader(moves.store_opener("ja"), language="ja", poll=0.02, cache_file=cache)
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        live = next(r for r in views[-1][1].rows if r.group)
        assert _wait(cached_group)
    finally:
        reader.stop()
    again = library_reader.LibraryReader(moves.store_opener("ja"), language="ja", poll=0.02, cache_file=cache)
    views2, _ = _collect(again)
    again.start()
    try:
        assert _wait(lambda: len(views2) >= 2 and not views2[-1][1].cached)
        first = views2[0][1]
        assert first.cached and [(r.key, r.title, r.group) for r in first.rows if r.group] == \
            [(live.key, live.title, True)]
        assert [(r.key, r.title, r.works) for r in views2[-1][1].rows if r.group] == [(live.key, live.title, live.works)]
        assert live.key == f"p{group}" and len(live.works) == 2
    finally:
        again.stop()
        store.close()


def test_LM11b_G5_expect_builds_the_windows_command_in_until_the_feed_holds_it():
    """`expect({id: tier})`: a command the window gave but the store hasn't written (a busy store) is in every view the
    reader builds — the row by the view's own rule, Finished's count with it — until the feed holds it (then the
    expectation is spent); `expect(None)` forgets it and the row comes back. Never written as the first screen's cache.
    Wrong, the window would show the old row — or one it made up — for as long as the store stays busy."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _got = _collect(reader)
    reader.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        view = views[-1][1]
        row = view.rows[4]
        ids = [e.id for e in row.episodes]
        keys = [r.key for r in view.rows]
        reader.expect({i: "graduated" for i in ids})
        assert _wait(lambda: row.key not in [r.key for r in views[-1][1].rows])
        assert views[-1][1].counts.finished == view.counts.finished + 1
        reader.expect(None)
        assert _wait(lambda: [r.key for r in views[-1][1].rows] == keys)
        reader.expect({i: "graduated" for i in ids})
        assert _wait(lambda: row.key not in [r.key for r in views[-1][1].rows])
        seed.library.commit(items=[{"id": i, "tier": "graduated", "graduated_at": "2026-10-21T20:00:00Z"} for i in ids],
                            order=True)                    # the store writes it: the feed holds it, the expectation spent
        assert _wait(lambda: reader.builds and not reader._expected)
        assert row.key not in [r.key for r in views[-1][1].rows]
    finally:
        reader.stop()


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_LM11b_a_group_in_goal_renamed_through_the_writer_takes_its_new_name_on_its_goal_tile(language):
    """Settled on the real store (a review asked whether Goal keeps a group's old name): a group sitting in Goal
    renamed through the window's writer (`Writer.rename_piece`); the reader's delta read brings the name to its Goal
    tile and line (the rename feeds the group's rows: one changed-set, Goal's kept section rebuilt). Wrong, Goal would
    keep the old name until a restart."""
    from app.qt.strings import MOVE_WORDS
    from app.services import moves
    store, group = _grouped_store(language)
    ids = [i for i in store.ids("now") if store.item(i)["piece_id"] == group]
    store.move(ids, "goal")
    reader = library_reader.LibraryReader(moves.store_opener(language), language=language, poll=0.02)
    writer = moves.Writer(moves.store_opener(language), language, words=MOVE_WORDS, retry=0.05)
    views, _got = _collect(reader)
    reader.start()
    writer.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full" and
                     any(t.key == f"p{group}" for t in views[-1][1].goal.works))
        tile = next(t for t in views[-1][1].goal.works if t.key == f"p{group}")
        assert tile.group and tile.title.endswith("+ 1 more")
        assert writer.rename_piece(group, "日曜の夜に見るもの") is not None
        assert _wait(lambda: any(t.key == f"p{group}" and t.title == "日曜の夜に見るもの"
                                 for t in views[-1][1].goal.works))
        tile = next(t for t in views[-1][1].goal.works if t.key == f"p{group}")
        assert "日曜の夜に見るもの" in tile.accessible and "日曜の夜に見るもの" in tile.tip
    finally:
        writer.finish(time.monotonic() + 2)
        reader.stop()
        store.close()


def test_LM11b_H_W1_while_expect_holds_a_build_with_nothing_new_reuses_the_overlaid_rows_and_sorts_no_tier_again(
        monkeypatch):
    """H-W1 (S19): while the window's command waits for a busy store (`expect`), a build with nothing new for the rows
    (here only New arrivals' numbers move) keeps the overlaid feed rows, Current's rows and the Finished section the
    same objects (Finished's from the next such build) and sorts nothing in full — only the tiers the command moves
    rows between are made again, and only when it changes. Wrong, every build copied all items, sorted every tier and
    rebuilt the overlaid rows (new dicts)."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader._look()
    row = views[-1][1].rows[4]
    ids = [e.id for e in row.episodes]
    reader.expect({i: "graduated" for i in ids})
    reader._look()
    first = views[-1][1]
    assert row.key not in [r.key for r in first.rows]
    sorts = []
    by_tier = library_reader.view_rows._by_tier
    monkeypatch.setattr(library_reader.view_rows, "_by_tier", lambda items: (sorts.append(1), by_tier(items))[1])
    reader.set_estimates({seed.items[0]["id"]: 3})       # something to build for, nothing for the rows
    reader._look()
    second = views[-1][1]
    assert second is not first and sorts == []
    assert all(a is b for a, b in zip(first.rows, second.rows)) and len(first.rows) == len(second.rows)
    assert second.goal is first.goal
    reader.set_estimates({seed.items[0]["id"]: 4})       # again: Finished's section is kept too (the build that took
    reader._look()                                       # the command in moved the top: Finished's own rule, once)
    third = views[-1][1]
    assert sorts == [] and third.finished is second.finished and third.rows[0] is first.rows[0]
    fin = [r for m in second.finished for r in m.rows if r.key == row.key]
    assert len(fin) == 1 and [e.id for e in fin[0].episodes] == ids


def test_LM11b_H_T2_the_first_screens_cache_is_never_skipped_for_good_while_a_command_waits_on_a_busy_store(tmp_path):
    """H-T2: while the window's command waits (`expect`, a busy store: the wait is unbounded by design) no view holding
    it is cached — but the cache is never left behind for good: the reader stopped meanwhile (a quit, a language switch)
    writes the store's own view under the store's key now, without the waiting command's rows; and once the command
    settles the next quiet look writes it. Wrong, a restart after a long busy spell found an old cache (or none) and
    the first screen came up empty."""
    seed = window_seed.build()
    cache = tmp_path / "window_cache_ja.json"
    def make():
        return library_reader.LibraryReader(seed.opener, language=seed.language, numbers=seed.numbers,
                                            mining=seed.mining, poll=5.0, cache_file=str(cache))
    reader = make()
    views, _ = _collect(reader)
    reader._look()
    reader._look()                                       # a quiet look: the cache written
    row = views[-1][1].rows[4]
    ids = [e.id for e in row.episodes]
    reader.expect({i: "graduated" for i in ids})
    reader._look()
    assert row.key not in [r.key for r in views[-1][1].rows]
    other = views[-1][1].rows[1].episodes[0].id
    seed.library.commit(items=[{"id": other, "watched": 1}])        # another program writes meanwhile
    reader._look()
    reader._look()
    h = seed.opener.handle()
    key_now = reader._key_now(h)
    reader.start()
    reader.stop()                                        # the stop, the command still waiting
    data = json.load(open(cache, encoding="utf-8"))
    assert data["key"] == key_now
    back = view_rows.from_cache(data["view"])
    assert row.key in [r.key for r in back.rows]         # the store's own view: the waiting command not in it
    hit = next(r for r in back.rows if any(e.id == other for e in r.episodes))
    assert next(e for e in hit.episodes if e.id == other).watched

    again = make()
    views2, _ = _collect(again)
    again._look()
    again.expect({i: "graduated" for i in ids})
    again._look()
    seed.library.commit(items=[{"id": i, "tier": "graduated", "graduated_at": "2026-10-21T20:00:00Z"} for i in ids],
                        order=True)                      # the command lands: the overlay settles
    again._look()
    again._look()                                        # the quiet look after it writes the cache
    data = json.load(open(cache, encoding="utf-8"))
    assert data["key"] == again._key_now(seed.opener.handle())
    assert row.key not in [r.key for r in view_rows.from_cache(data["view"]).rows]


# --- LM11b mutant pass: the gaps it found ----------------------------------------------------------------------- #
def _expecting(seed):
    """A reader that took in the window's expectation for Current's fifth row (a busy store: never written) -> (reader,
    its views, that row, its ids)."""
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader._look()
    row = views[-1][1].rows[4]
    ids = [e.id for e in row.episodes]
    reader.expect({i: "graduated" for i in ids})
    reader._look()
    assert row.key not in [r.key for r in views[-1][1].rows]
    return reader, views, row, ids


def _finished_row(view, key):
    return next((r for m in view.finished for r in m.rows if r.key == key), None)


def test_LM11b_the_same_expectation_asked_again_builds_nothing():
    """S19: the window's settle asks for the expectation it already gave (or none, again): nothing is built or
    published for it. Wrong, every settle tick built the whole view again."""
    seed = window_seed.build()
    reader, views, _row, ids = _expecting(seed)
    n = len(views)
    reader.expect({i: "graduated" for i in ids})
    reader._look()
    assert len(views) == n


def test_LM11b_a_watched_mark_another_program_writes_on_an_expected_episode_shows_while_it_waits():
    """H-W1 keeps an overlaid row only while its feed row is the same: another program marks one of the waiting show's
    episodes watched — its Finished row shows it. Wrong, the overlaid row (and the tier list) were the old ones."""
    seed = window_seed.build()
    reader, views, row, ids = _expecting(seed)
    unwatched = next(e.id for e in row.episodes if not e.watched)
    seed.library.commit(items=[{"id": unwatched, "watched": 1}])
    reader._look()
    fin = _finished_row(views[-1][1], row.key)
    assert fin is not None and next(e for e in fin.episodes if e.id == unwatched).watched


def test_LM11b_a_show_another_program_finishes_while_one_is_expected_comes_into_finished_too():
    """The overlaid Finished list is kept only while the reader's own is the same list: another program finishes a show
    meanwhile — it is in Finished beside the expected one. Wrong, Finished kept its old list."""
    seed = window_seed.build()
    reader, views, row, _ids = _expecting(seed)
    other = next(r for r in views[-1][1].rows if r.key != row.key and r.work_id != row.work_id)
    seed.library.commit(items=[{"id": e.id, "tier": "graduated", "graduated_at": "2026-10-21T20:00:00Z"}
                               for e in other.episodes], order=True)
    reader._look()
    view = views[-1][1]
    assert _finished_row(view, other.key) is not None and _finished_row(view, row.key) is not None


def test_LM11b_an_expected_finish_is_finished_now_this_months_row():
    """A finish the store hasn't written reads as finished now: the show's Finished row stands under this month, as the
    store will put it. Wrong, it had no date and fell under *Earlier*."""
    seed = window_seed.build()
    _reader_, views, row, _ids = _expecting(seed)
    month = next(m for m in views[-1][1].finished if any(r.key == row.key for r in m.rows))
    assert month.label == view_rows.month_label(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))


def test_LM11b_two_finishes_waiting_on_a_busy_store_take_both_shows_off_current():
    """Two *Move show to Finished* while the store is busy: the window's expectation grows to both shows (`expect_off`
    holds each) — both leave Current and stand in Finished. Wrong (red on ff60b35): the second show stayed in Current
    AND stood in Finished — `_overlay` reused Current's list as filtered for the first expectation (H-W1's reuse check
    compares the tier lists and the rows built in, never the expected set itself)."""
    seed = window_seed.build()
    reader = _reader(seed)
    views, _ = _collect(reader)
    reader._look()
    a, b = views[-1][1].rows[4], views[-1][1].rows[6]
    first = {e.id: "graduated" for e in a.episodes}
    reader.expect(first)
    reader._look()
    reader.expect({**first, **{e.id: "graduated" for e in b.episodes}})
    reader._look()
    view = views[-1][1]
    keys = [r.key for r in view.rows]
    assert a.key not in keys and b.key not in keys
    assert _finished_row(view, a.key) is not None and _finished_row(view, b.key) is not None


class _Left:
    """A library object in a reference cycle (as the numbers' are), freed only by a collection."""


def test_A4_the_collector_freeze_never_keeps_a_library_a_switch_left_while_it_was_still_held(monkeypatch):
    """A4 P-gil: the window process freezes Python's collector after each view (a full collection walking the library
    held the window 40-75 ms at 20,000 files). A reader's stop thaws it; the next reader never freezes its first view
    (the switch still holds the library it left then) and collects once before its first freeze — so a cycle of the
    left library, let go after the new reader's first view, is freed without anyone else collecting."""
    import gc
    import weakref
    monkeypatch.setattr(library_reader, "_THAWED", [False], raising=False)     # this process: no reader stopped yet
    seed, other = window_seed.build(), window_seed.build(language="zh")
    left = _Left()
    left.me = left                                        # a cycle: refcounting alone never frees it
    gone = weakref.ref(left)
    held = [left]                                         # the switch still holds the left library
    del left
    first = _reader(seed, freeze_gc=True)
    views, _got = _collect(first)
    first.start()
    try:
        assert _wait(lambda: views and views[-1][1].state == "full")
        assert _wait(lambda: gc.get_freeze_count() > 0), "the first view frozen (no reader stopped before it)"
        first.stop()
        assert gc.get_freeze_count() == 0, "the stop gives everything back to the collector"
        second = _reader(other, freeze_gc=True)
        views2, _got2 = _collect(second)
        second.start()
        assert _wait(lambda: views2 and views2[-1][1].state == "full")
        assert gc.get_freeze_count() == 0, "never frozen at the first view after a switch"
        held.clear()                                      # the switch lets go of the old library
        hero = next(r for r in other.items if r["tier"] == "now")
        other.library.commit(items=[dict(hero, ord=hero["ord"] - 0.5)], order=True)
        assert _wait(lambda: second.builds >= 2 and gc.get_freeze_count() > 0)
        assert gone() is None, "the first freeze after the switch collected the left library first"
        second.stop()
    finally:
        first.stop()
        gc.unfreeze()


def test_A4_a_build_that_will_be_frozen_runs_with_the_collector_paused_and_gives_it_back(monkeypatch):
    """A4 P-gil: the read and build of a view that will be frozen never set off a full collection (each walked the whole
    library under Python's lock: 34-43 ms at 20,000 files, two or three in a first view) — the collector is paused for
    that look and on again after it, the freeze having taken the new objects out of its sight; a reader that doesn't
    freeze (the tests', any other process's) never touches it."""
    import gc
    seen = []
    real = view_rows.build
    monkeypatch.setattr(library_reader, "_THAWED", [False], raising=False)

    def build(*a, **k):
        seen.append(gc.isenabled())
        return real(*a, **k)
    monkeypatch.setattr(view_rows, "build", build)
    for freeze in (False, True):
        seen.clear()
        seed = window_seed.build()
        reader = _reader(seed, freeze_gc=freeze)
        views, _got = _collect(reader)
        reader.start()
        try:
            assert _wait(lambda: views and views[-1][1].state == "full")
            assert _wait(lambda: gc.isenabled()), "on again after the look"
            assert seen and seen[-1] is (not freeze), "paused only for a build that will be frozen"
        finally:
            reader.stop()
            gc.unfreeze()
            library_reader._THAWED[0] = False             # (the next reader here is a first one again)
    assert gc.isenabled()
