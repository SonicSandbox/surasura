"""A long book standing in Current as several rows becomes one row again where its rows meet, and a dropped row stays
where it was dropped.

Why these matter: an audiobook of a few hundred chapters stood in three rows: its finished chapters at the top, the rest
in two rows further down. The rest dropped under the finished part went back down at once, because its place in the
order was read over every row of the book in Current (before the first later chapter, which stood where the row came
from). And the two rows at the bottom, side by side, stayed two: a row the Soon line runs through is two pieces, and
moved together they only changed names with each other. What must not change: a drop away from the book, a part the
learner split off, a show with episode numbers, and one Undo. Every test runs for Japanese and Chinese, with real words
from tests/Test Resources/."""

import os

import pytest

from app import library_store as ls
from tests.test_library_store_sources import _found
from tests.test_library_store_support import LANGUAGES, migrated, names, pieces_ok, roots


def _book(language, tmp_path):
    """Four rows of one book of 30 parts read from a folder, other titles between them: A (1-5), B (6-16, the Soon
    line inside it), C (17-22) and D (23-30). -> (store, A, B, C, D, the other titles' ids in order)."""
    store = migrated(language, shows=4, episodes=3)
    data_dir, _u = roots(language)
    src = str(tmp_path / "src")
    os.makedirs(src)
    root = store.add_source(src)
    book = names(language)[150]
    ids = store.take_in(root, [_found(language, data_dir, src, book, f"{book}_{n:02d} ({n}).txt", n)
                               for n in range(1, 31)], first=True).added
    others = [i for i in _current(store) if i not in ids]
    a, b, c, d = ids[:5], ids[5:16], ids[16:22], ids[22:]
    for part, at in ((d, others[-1]), (a, others[2]), (b, others[5]), (c, others[8])):
        store.move(part, store.item(at)["tier"], after_id=at, in_order=False)
    assert {store.item(i)["tier"] for i in b} == {"now", "soon"}, "the setup: the Soon line runs through B"
    assert len(_rows(store, ids)) == 4, "the setup: four rows"
    return store, a, b, c, d, others


def _current(store):
    return store.ids("now") + store.ids("soon")


def _rows(store, ids):
    """The book's rows as the window draws them: runs of one piece, a run over the Soon line one row."""
    rows, last = [], None
    for i in _current(store):
        r = store.item(i)
        if i in ids:
            same = last is not None and last["id"] in ids and (last["piece_id"] == r["piece_id"] or
                                                               last["tier"] != r["tier"])
            rows[-1].append(i) if same else rows.append([i])
        last = {"id": i, "piece_id": r["piece_id"], "tier": r["tier"]}
    return rows


def _state(store):
    return [(i, store.item(i)["tier"], store.item(i)["piece_id"]) for i in _current(store)]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("where", ["below", "above", "under the title above"])
def test_the_rest_of_a_book_dropped_beside_its_finished_part_stays_there_as_one_row(language, where, tmp_path):
    """The next part dropped at either edge of the finished one: 1-16 in one row there, never back where it stood;
    no other title moves; one Undo puts the four rows back, each as it was."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book, was = a + b + c + d, _state(store)
    spot = {"below": {"after_id": a[-1]}, "above": {"before_id": a[0]}, "under the title above": {"after_id": others[2]}}
    drag = store.move(b, "now", **spot[where])
    assert drag is not None, "never a drop that moves nothing"
    assert _rows(store, book) == [a + b, c, d]
    assert [i for i in _current(store) if i not in book] == others, "no other title moved"
    assert pieces_ok(store) is None
    store.undo(drag)
    assert _state(store) == was, "one Undo: every row, tier and piece as before"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_row_dropped_beside_another_row_of_its_book_joins_that_one(language, tmp_path):
    """B dropped on C's edge is one row with C where C stands, though A (an earlier part) stands higher up; and the
    Soon line inside B leaves no third row behind."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book = a + b + c + d
    drag = store.move(b, store.item(c[0])["tier"], before_id=c[0])
    assert _rows(store, book) == [a, b + c, d]
    assert len({store.item(i)["piece_id"] for i in b + c}) == 1, "one row is one piece (all in one tier here)"
    store.undo(drag)
    assert _rows(store, book) == [a, b, c, d]
    store.move(c, store.item(b[-1])["tier"], after_id=b[-1])
    assert _rows(store, book) == [a, b + c, d], "and C under B the same"
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_row_dropped_away_from_its_book_stays_where_it_was_dropped(language, tmp_path):
    """The very top, above another title: the learner's own place, a row of its own there."""
    store, a, b, c, d, others = _book(language, tmp_path)
    store.move(b, "now", before_id=others[0])
    assert _current(store)[:len(b)] == b
    assert _rows(store, a + b + c + d) == [b, a, c, d]
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_two_parts_the_learner_split_stay_two_when_picked_and_moved_together(language, tmp_path):
    """*Split here* on C, then both halves picked and dropped away from the book: still two rows (the split is the
    learner's; only a row the Soon line cut is one)."""
    store, a, b, c, d, others = _book(language, tmp_path)
    store.split(store.item(c[0])["piece_id"], c[3])
    store.move(c, "now", before_id=others[0])
    assert _rows(store, a + b + c + d) == [c[:3], c[3:], a, b, d]
    assert pieces_ok(store) is None
    store.close()
