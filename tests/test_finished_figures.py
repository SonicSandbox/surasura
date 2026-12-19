"""FRICTION-WINDOW L1 (Sonic 2026-12-18, the friction hunt: "even if i finished it i want to see how it stacks"): a
Finished title keeps its *% known*. Generate never counts Finished (analyzer change 33), so the plan's numbers drop a
title at the first Generate after its finish; its figure from before the finish is the store's growth snapshot ('last',
else 'done': Kura-GS). One rule reads it, `view_rows.finished_figure` — the window's Finished rows and, next, 鵜 Ukai's
episode line (FRICTION-UKAI W1) — and the library reader keeps the Finished items' snapshots beside the view.

What a wrong answer costs a learner: the number that says "I got this far" gone the moment he finishes, a Finished %
that disagrees with Ukai's for the same title, or one made up for a file no Generate ever counted.

Japanese and Chinese libraries alike, real titles from tests/Test Resources/.
"""
import pytest

from app.services import library_reader
from app.services import view_rows as vr
from tests.test_library_store_support import LANGUAGES, migrated
from tests.test_view_rows import WORKS, eps, items_of, work  # noqa: F401  (its autouse works fixture)
from tests.test_view_rows import _works  # noqa: F401


# --- the one rule ------------------------------------------------------------------------------------------------- #
def test_the_plans_own_figures_come_first_then_the_snapshot_then_none():
    """While the plan still holds the file (no Generate since the finish) its row is the figure; after, the snapshot's
    (no *N new*: Finished is out of the order); a file no Generate counted has none — never a made-up 0 %."""
    table = {1: (90, 100, 4, (10, 8, 1))}
    kept = {1: (50, 100), 2: (83, 100)}
    assert vr.finished_figure(1, table, kept) == (90, 100, 4, (10, 8, 1))
    assert vr.finished_figure(2, table, kept) == (83, 100, None, None)
    assert vr.finished_figure(3, table, kept) is None
    assert vr.finished_figure(2, None, None) is None
    nums = vr.FinishedNumbers(table, kept)
    assert 2 in nums and 3 not in nums and nums[2] == (83, 100, None, None) and nums.get(3, "x") == "x"
    with pytest.raises(KeyError):
        nums[3]


@pytest.mark.parametrize("title, files", [("星降る街の小さな工房", eps("星降る街の小さな工房", 1, 3)),
                                          ("夜市的味道", ["夜市的味道 第01集.srt", "夜市的味道 第02集.srt",
                                                        "夜市的味道 第03集.srt"])])
def test_a_finished_rows_pct_is_its_files_last_generate_figures_summed(title, files):
    """A show's row sums its files' figures as Current's does (`pct_of`): 2 of 3 files have a snapshot, the third (an
    arrival finished straight away) adds nothing rather than pulling the % down."""
    work(7, title)
    items = items_of([("graduated", 7, 7, files, {0: {"graduated_at": "2026-12-01T00:00:00Z"}})])
    ids = sorted(items)
    view = vr.build(items, WORKS, {})
    assert view.finished[0].rows[0].pct is None, "no figures given: no % (as before)"
    view = vr.build(items, WORKS, {}, fin_figures=(1, {ids[0]: (90, 100), ids[1]: (70, 100)}))
    row = view.finished[0].rows[0]
    assert row.pct == pytest.approx(80.0)
    assert row.n_new is None, "Finished paints no *N new*"


def test_new_figures_build_the_finished_section_again_with_its_cache():
    """The row cache keeps an unchanged Finished section (IK-36); figures read later (a new reader version) are a
    change it sees — never a % stuck at none."""
    work(8, "雲の上の郵便屋さん")
    items = items_of([("graduated", 8, 8, eps("雲の上の郵便屋さん", 1, 2), {})])
    cache = vr.RowCache()
    ids = sorted(items)
    first = vr.build(items, WORKS, {}, numbers=(1, {}), cache=cache, changed=set(), changed_works=set(),
                     fin_figures=(1, {}))
    assert first.finished[0].rows[0].pct is None
    again = vr.build(items, WORKS, {}, numbers=(1, {}), cache=cache, changed=set(), changed_works=set(),
                     fin_figures=(2, {ids[0]: (9, 10)}))
    assert again.finished[0].rows[0].pct == pytest.approx(90.0)


# --- the reader: the snapshots of the Finished items, read once ---------------------------------------------------- #
class _Reader:
    """The reader's own state `_read_finished` reads and writes (its tiers, its items, what the feed changed)."""
    _read_finished = library_reader.LibraryReader._read_finished
    finished_figures = library_reader.LibraryReader.finished_figures

    def __init__(self, store):
        self.store = store
        self._fin_figures, self._fin_version, self._fin_read_at, self._fin_asked = {}, 0, None, set()
        self._changed_ids = set()
        self.reload()

    def reload(self):
        rows = [{"id": i, "tier": t} for i, t in self.store.conn.execute("SELECT id, tier FROM items")]
        self._items = {r["id"]: r for r in rows}
        self._tiers = {"graduated": [r for r in rows if r["tier"] == "graduated"]}

    def _sorted_tiers(self):
        return self._tiers


class _Counting:
    """The store, its growth reads counted (S19: asked once, not at every look)."""

    def __init__(self, store):
        self.store, self.asked = store, []

    def growth_of(self, ids=None, kinds=("added", "done")):
        self.asked.append(list(ids))
        return self.store.growth_of(ids, kinds=kinds)


def _figures(store, ids):
    rel = dict(store.conn.execute("SELECT id, rel_path FROM items"))
    return {rel[i]: (60 + n, 100, 10) for n, i in enumerate(ids)}


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_reader_keeps_each_finished_items_figure_from_before_its_finish(language):
    store = migrated(language)
    try:
        ids = [r[0] for r in store.conn.execute("SELECT id FROM items ORDER BY id")][:3]
        store.record_growth(_figures(store, ids[:2]))           # a Generate counted the first two only
        store.set_tier(ids, "graduated")
        reader = _Reader(store)
        h = _Counting(store)
        reader._read_finished(h, "v1")
        assert reader.finished_figures() == {ids[0]: (60, 100), ids[1]: (61, 100)}, \
            "the third was never counted: no figure"
        version = reader._fin_version
        reader._read_finished(h, "v1")
        assert len(h.asked) == 1 and reader._fin_version == version, "nothing came in: nothing asked, same dict"
        store.set_tier([ids[0]], "now")                         # Put back: it leaves Finished
        reader.reload()
        reader._read_finished(h, "v1")
        assert len(h.asked) == 1, "a leaver needs no read"
        assert reader.finished_figures() == {ids[1]: (61, 100)} and reader._fin_version == version + 1
        reader._read_finished(h, "v2")                          # a Generate: read whole once
        assert len(h.asked) == 2 and sorted(h.asked[-1]) == sorted(ids[1:])
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_newest_generates_figure_wins_over_the_one_kept_at_the_finish(language):
    """'last' (the newest Generate's) before 'done' (kept at the finish): a show re-watched and counted again after
    its first finish shows its newer %."""
    store = migrated(language)
    try:
        ids = [r[0] for r in store.conn.execute("SELECT id FROM items ORDER BY id")][:1]
        reader, h = _Reader(store), _Counting(store)
        h.growth_of = lambda ids=None, kinds=("added", "done"): {ids[0]: {"done": {"known": 50, "counted": 100},
                                                                         "last": {"known": 70, "counted": 100}}}
        store.set_tier(ids, "graduated")
        reader.reload()
        reader._read_finished(h, "v1")
        assert reader.finished_figures() == {ids[0]: (70, 100)}
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_store_without_the_growth_read_or_a_busy_one_keeps_what_was_read(language):
    """An older store (no `growth_of`): nothing read, nothing shown; a read that fails keeps the last figures and asks
    again at the next look (never a crash in the reader's thread)."""
    store = migrated(language)
    try:
        ids = [r[0] for r in store.conn.execute("SELECT id FROM items ORDER BY id")][:2]
        store.record_growth(_figures(store, ids))
        store.set_tier(ids, "graduated")
        reader = _Reader(store)
        reader._read_finished(object(), "v1")
        assert reader.finished_figures() == {}

        class Busy:
            def growth_of(self, ids=None, kinds=()):
                raise RuntimeError("database is locked")
        reader._read_finished(Busy(), "v1")
        assert reader.finished_figures() == {}
        reader._read_finished(_Counting(store), "v1")
        assert set(reader.finished_figures()) == set(ids)
    finally:
        store.close()
