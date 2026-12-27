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
from tests.test_library_store_support import LANGUAGES, corrupt_table, migrated, names, pieces_ok, roots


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


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("how", ["moved", "finished", "removed"])
def test_the_titles_between_two_rows_of_a_book_leave_and_the_two_are_one(language, how, tmp_path):
    """The titles between A and B dragged to the top, or finished: A and B stand side by side, one row. One Undo puts
    the titles back between them and the rows are two again."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book = a + b + c + d
    store.move(b, "now", after_id=others[3], in_order=False)            # one title between A and B, both in NOW
    assert _rows(store, book) == [a, b, c, d] and store.item(b[0])["tier"] == "now", "the setup"
    was = _state(store)
    now = _current(store)
    between = now[now.index(a[-1]) + 1:now.index(b[0])]
    assert between and not set(between) & set(book), "the setup: another title stands between them"
    change = {"moved": lambda: store.move(between, "now", before_id=others[0]),
              "finished": lambda: store.set_tier(between, "graduated"),
              "removed": lambda: store.remove(between)}[how]()
    assert _rows(store, book) == [a + b, c, d]
    assert pieces_ok(store) is None
    store.undo(change)
    now = _state(store)
    assert _rows(store, book) == [a, b, c, d] and [r[:2] for r in now] == [r[:2] for r in was]
    assert [r for r in now if r[0] in book] == [r for r in was if r[0] in book], "each part in its own piece again"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_split_stays_when_a_title_beside_it_or_its_own_middle_part_leaves(language, tmp_path):
    """C split in three by the learner: the title under it moved away, then its middle third dragged off: the first and
    the last third stay two rows."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book = a + b + c + d
    piece = store.item(c[0])["piece_id"]
    store.split(piece, c[4])
    store.split(piece, c[2])
    now = _current(store)
    beside = now[now.index(c[-1]) + 1]
    assert beside not in book, "the setup: another title under C"
    store.move([beside], "now", before_id=others[0])
    assert _rows(store, book) == [a, b, c[:2], c[2:4], c[4:], d]
    store.move(c[2:4], "now", before_id=others[0])
    assert _rows(store, book) == [c[2:4], a, b, c[:2], c[4:], d]
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_titles_picked_up_and_put_back_between_two_rows_of_a_book_leave_the_rows_two(language, tmp_path):
    """All that stands between A and B, picked with a title from further down and dropped in the same place: it stands
    between them still, so the rows stay two."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book = a + b + c + d
    now = _current(store)
    between = now[now.index(a[-1]) + 1:now.index(b[0])]
    assert between and not set(between) & set(book) and others[-1] not in between, "the setup"
    assert store.move(between + [others[-1]], "now", after_id=a[-1]) is not None
    now = _current(store)
    assert now[now.index(a[-1]) + 1:now.index(b[0])] == between + [others[-1]]
    assert _rows(store, book) == [a, b, c, d]
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("how", ["moved", "finished", "removed"])
def test_a_split_the_learner_pressed_stays_when_a_title_put_between_its_two_parts_leaves(language, how, tmp_path):
    """Split here, another title dropped in between, and it leaves again: the split is the learner's, so the two parts
    stay two, whichever of them stands above."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book = a + b + c + d
    store.split(store.item(c[0])["piece_id"], c[3])
    store.move([others[0]], "soon", after_id=c[2])
    assert _rows(store, book) == [a, b, c[:3], c[3:], d], "the setup: a title inside the split"
    {"moved": lambda: store.move([others[0]], "now", before_id=others[1]),
     "finished": lambda: store.set_tier([others[0]], "graduated"),
     "removed": lambda: store.remove([others[0]])}[how]()
    now = _current(store)
    assert now[now.index(c[2]) + 1] == c[3], "the setup: side by side again"
    assert _rows(store, book) == [a, b, c[:3], c[3:], d]
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_split_joined_again_by_the_learner_is_forgotten(language, tmp_path):
    """Split here, then the two parts joined: a title dropped at that very place later, and gone again, leaves one row.
    An Undo of the join gives the split back, and it holds as before."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book = a + b + c + d
    piece = store.item(c[0])["piece_id"]
    store.split(piece, c[3])
    joined = store.join([piece, store.item(c[3])["piece_id"]])
    store.undo(joined)
    store.move([others[0]], "soon", after_id=c[2])
    store.move([others[0]], "now", before_id=others[1])
    assert _rows(store, book) == [a, b, c[:3], c[3:], d], "the join undone: the split holds"
    store.join([piece, store.item(c[3])["piece_id"]])
    store.move([others[0]], "soon", after_id=c[2])
    assert _rows(store, book) == [a, b, c[:3], c[3:], d], "the setup: a title between them"
    store.move([others[0]], "now", before_id=others[1])
    assert _rows(store, book) == [a, b, c, d]
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_two_rows_an_older_version_left_side_by_side_stay_until_one_is_dropped_on_the_other(language, tmp_path):
    """Rows that already stood side by side carry no sign of whose split they are: nothing joins them by itself (a move
    elsewhere, a finish), one dropped on the other (the window's join) does, and one Undo makes them two again."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book = a + b + c + d
    store.split(store.item(c[0])["piece_id"], c[3])
    store.bookkeeping({ls.SPLIT_AT: "[]"})                      # as an older version's split: not remembered
    store.move([others[0]], "now", after_id=others[1])
    store.set_tier([others[-1]], "graduated")
    assert _rows(store, book) == [a, b, c[:3], c[3:], d]
    change = store.join([store.item(c[0])["piece_id"], store.item(c[3])["piece_id"]])
    assert _rows(store, book) == [a, b, c, d]
    store.undo(change)
    assert _rows(store, book) == [a, b, c[:3], c[3:], d]
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("table", ["items", "meta", "trash"])
def test_a_repair_keeps_the_learners_split_and_the_rows_still_meet(language, table, tmp_path):
    """The library damaged and repaired between the split and the title's leaving. *Repair* takes each part from the
    damaged file or from the copy: the split must come back with the rows it names, or two parts the learner parted are
    joined (or two rows of a book never meet again)."""
    store, a, b, c, d, others = _book(language, tmp_path)
    book = a + b + c + d
    store.split(store.item(c[0])["piece_id"], c[3])
    store.move([others[0]], "soon", after_id=c[2])
    between = [i for i in others if _current(store).index(c[-1]) < _current(store).index(i) < _current(store).index(d[0])]
    assert _rows(store, book) == [a, b, c[:3], c[3:], d] and between, "the setup"
    before, db = _state(store), store.db_path
    store.close()
    assert ls.maintain(language, *roots(language)) == ls.EXIT_DONE
    corrupt_table(db, table)
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, *roots(language), repair=True) == ls.EXIT_DONE
    store = ls.open_store(language, *roots(language))
    assert _state(store) == before, "the setup: the same rows after the repair"
    store.move([others[0]], "now", before_id=others[1])
    assert _rows(store, book) == [a, b, c[:3], c[3:], d], "the learner's split stands"
    store.move(between, "now", before_id=others[1])
    assert _rows(store, book) == [a, b, c[:3], c[3:] + d], "the rows no split parts are one"
    assert pieces_ok(store) is None
    store.close()
