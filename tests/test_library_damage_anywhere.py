"""REPAIR-4: whichever part of the library's file is damaged, it is found and marked, so the page's line can offer *Repair*.

What a wrong answer would cost: a page that says *Updating your library…* for ever with nothing to press (a damaged table
of titles did that); or a whole library locked because it was busy, or for one bad read. The files are really damaged,
one table or index at a time, every one the library has; ja and zh, names real words."""

import json
import os
import shutil
import sqlite3
import threading
import time

import pytest

from app import library_store as ls
from tests.test_library_repair import MALFORMED, _ahead, _aside, _marker, _order
from tests.test_library_store_support import LANGUAGES, corrupt_table, one_wrong_read, roots, write_manifest


def _objects(db):
    conn = sqlite3.connect(db)
    try:
        return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE rootpage > 0 ORDER BY type DESC, name")]
    finally:
        conn.close()


def _marked(db):
    return ls.doubt_settled(db)


@pytest.fixture(autouse=True)
def _no_doubt_left():
    ls._DOUBTS.clear()
    yield
    for db in list(ls._DOUBTS):
        ls.doubt_settled(db)
    ls._DOUBTS.clear()


# --- every table and index -------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_every_table_and_index_damaged_is_found_by_the_look_at_a_launch(language, tmp_path):
    db, dirs, _order_now = _ahead(language)
    names = _objects(db)
    assert {"items", "works", "pieces", "trash", "meta", "items_order", "works_feed"} <= set(names) and len(names) > 40
    assert ls.look_over(db) and not os.path.exists(ls.damaged_marker(db)), "a whole one is never marked"
    whole = tmp_path / "whole.db"
    shutil.copyfile(db, whole)
    missed = []
    for name in names:
        for left in (db + "-wal", db + "-shm", ls.damaged_marker(db)):
            if os.path.exists(left):
                os.remove(left)
        shutil.copyfile(whole, db)
        corrupt_table(db, name)
        if ls.look_over(db) or not os.path.exists(ls.damaged_marker(db)):
            missed.append(name)
    assert missed == []


READS = {"items": lambda s: s.read_feed(None, None), "works": lambda s: s.read_feed(None, None),
         "pieces": lambda s: s.read_feed(None, None), "items_order": lambda s: s.ids("now"),
         "items_watched": lambda s: s.watched_marks(), "exclusions": ls.sync_for_window}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("part", sorted(READS))
def test_a_read_that_meets_damage_marks_the_library_whatever_its_caller_does(language, part):
    db, dirs, order = _ahead(language)
    store = ls.open_store(language, *dirs)
    corrupt_table(db, part)
    with pytest.raises(sqlite3.DatabaseError):
        READS[part](store)
    assert _marked(db) and "again:" in _marker(db)
    with pytest.raises(ls.StoreReadOnly):
        store.move(order[:1], "now", after_id=order[-1])
    store.close()
    assert ls.check_mode(language, dirs[0]) == ("read-only", "damaged")


@pytest.mark.parametrize("read", ["iterated", "fetchall", "fetchone", "fetchmany", "next", "cursor"])
def test_damage_met_by_a_later_row_is_found_too(read):
    """The first row reads, a later page doesn't: the error comes from the fetch, not from the statement."""
    db, dirs, _order_now = _ahead("ja")
    store = ls.open_store("ja", *dirs)
    with store._writing():
        store.conn.execute("CREATE TABLE long_one (n INTEGER PRIMARY KEY, t TEXT)")
        store.conn.executemany("INSERT INTO long_one VALUES (?, ?)", ((n, "読" * 900) for n in range(40)))
    store.close()
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    size = conn.execute("PRAGMA page_size").fetchone()[0]
    conn.close()
    with open(db, "r+b") as f:                              # its last leaf, the file's last page
        f.seek(-size, os.SEEK_END)
        f.write(b"\x0d\xff\xff\xff" + b"\xa5" * (size - 4))
    store = ls.open_store("ja", *dirs)
    rows = store.conn.cursor().execute("SELECT * FROM long_one") if read == "cursor" else \
        store.conn.execute("SELECT * FROM long_one")
    assert not os.path.exists(ls.damaged_marker(db))
    with pytest.raises(sqlite3.DatabaseError, match=MALFORMED):
        if read in ("iterated", "cursor"):
            for _row in rows:
                pass
        elif read == "fetchall":
            rows.fetchall()
        else:
            while (rows.fetchone() if read == "fetchone" else rows.fetchmany(1) if read == "fetchmany" else next(rows)):
                pass
    assert _marked(db)
    store.close()


def test_rows_read_the_same_through_the_store():
    # why: every read of the library goes through the cursor that looks for damage
    db, dirs, order = _ahead("ja")
    with ls.open_store("ja", *dirs) as store:
        sql = "SELECT id, rel_path FROM items ORDER BY tier, ord, id"
        every = store.conn.execute(sql).fetchall()
        assert [r for r in store.conn.execute(sql)] == list(store.conn.execute(sql)) == every and len(every) > 5
        rows = store.conn.execute(sql)
        assert next(rows) == every[0] and rows.fetchone() == every[1] and rows.fetchmany(2) == every[2:4]
        assert rows.fetchmany(size=1) == every[4:5]
        assert [r for r in rows] == every[5:] and rows.fetchone() is None
        assert next(store.conn.execute("SELECT 1 WHERE 0"), "none") == "none"
        assert dict(store.conn.execute("SELECT id, rel_path FROM items")) == dict(every)


# --- never for a busy file, one bad read or a value ------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_one_wrong_read_of_the_list_marks_nothing_and_the_next_read_is_whole(language, monkeypatch):
    db, dirs, order = _ahead(language)
    store = ls.open_store(language, *dirs)
    with one_wrong_read(monkeypatch, db, "items") as seen:
        with pytest.raises(sqlite3.DatabaseError):
            store.read_feed(None, None)
        assert not _marked(db)
    assert seen
    ls._forget_pages(store.conn)
    assert store.ids("now") == order and store.read_feed(None, None)["items"]
    store.close()


@pytest.mark.parametrize("error", [sqlite3.OperationalError("database is locked"), sqlite3.OperationalError("disk I/O error"),
                                   sqlite3.OperationalError("malformed JSON"), ValueError(MALFORMED)])
def test_a_busy_file_a_disk_error_or_a_bad_record_is_never_looked_at(monkeypatch, error):
    db, dirs, _order_now = _ahead("ja")
    monkeypatch.setattr(ls, "_look_again", lambda *a: pytest.fail("looked at"))
    assert ls.doubt(db, error) is False and not _marked(db)


def test_a_locked_library_is_busy_and_never_marked():
    db, dirs, _order_now = _ahead("ja")
    held = sqlite3.connect(db, isolation_level=None)
    held.execute("PRAGMA locking_mode=EXCLUSIVE")
    held.execute("BEGIN IMMEDIATE")
    held.execute("UPDATE meta SET value = value")
    try:
        assert ls.look_over(db) and ls.maintain("ja", *dirs) != ls.EXIT_DONE
        assert ls.open_store("ja", *dirs) is None or not _marked(db)
        assert not _marked(db)
    finally:
        held.execute("ROLLBACK")
        held.close()


def test_many_bad_reads_at_once_are_one_look(monkeypatch):
    db, dirs, _order_now = _ahead("ja")
    looks, go = [], threading.Event()
    monkeypatch.setattr(ls, "_look_again", lambda *a: (looks.append(a), go.wait(20), ("ok", ""))[-1])
    assert all(ls.doubt(db, sqlite3.DatabaseError(MALFORMED)) for _ in range(20))
    go.set()
    assert not _marked(db) and len(looks) == 1
    ls.doubt(db, sqlite3.DatabaseError(MALFORMED))
    assert not _marked(db) and len(looks) == 1, "just found whole: not again at once"
    monkeypatch.setattr(ls, "DOUBT_AGAIN", 0.0)
    ls.doubt(db, sqlite3.DatabaseError(MALFORMED))
    assert not _marked(db) and len(looks) == 2


@pytest.mark.parametrize("said,found", [
    (["CHECK constraint failed in works"], "ok"), (["NULL value in items.entry", "TEXT value in items.ord"], "ok"),
    (["ok"], "ok"), (["CHECK constraint failed in works", "row 3 missing from index items_key"], "damaged"),
    (["Tree 5 page 5: btreeInitPage() returns error code 11"], "damaged")])
def test_a_value_its_column_would_refuse_never_locks_a_library(said, found):
    # why: SQLite's check names those too; the file is whole, and nothing on the disk needs mending
    class Conn:
        def execute(self, _sql):
            return self

        def fetchall(self):
            return [(line,) for line in said]
    assert ls._check(Conn(), "quick_check")[0] == found


# --- the helper, and the readers with a connection of their own ------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_the_helper_never_writes_the_copy_from_a_damaged_list(language):
    """The store is ahead of its copy, so the helper is about to write it: the one good list must stay."""
    db, dirs, _order_now = _ahead(language)
    corrupt_table(db, "items")
    with open(ls.manifest_path(dirs[1]), "rb") as f:
        copy = f.read()
    assert ls.maintain(language, *dirs) == ls.EXIT_NEEDS_YOU
    assert os.path.exists(ls.damaged_marker(db)) and not _aside(db), "marked; nothing rebuilt without a press"
    with open(ls.manifest_path(dirs[1]), "rb") as f:
        assert f.read() == copy


def test_readers_of_their_own_hand_the_damage_on():
    db, dirs, _order_now = _ahead("ja")
    from app.services import moves
    for part, read in (("items", lambda: ls.read_only_view("ja", dirs[0], dirs[1])),
                       ("items_watched", lambda: ls.read_watched_marks("ja", dirs[0])),
                       ("works", lambda: ls.read_downloaded_covers("ja", dirs[0])),
                       ("items_key", lambda: moves._rows_held("ja", dirs[0], ["x/y.srt"]))):
        keep = db + ".keep"
        shutil.copyfile(db, keep)
        corrupt_table(db, part)
        read()
        assert _marked(db), part
        os.remove(ls.damaged_marker(db))
        shutil.copyfile(keep, db)


# --- Repair, the list itself damaged ---------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_damaged_list_comes_back_with_its_order_and_what_was_watched(language):
    db, dirs, order = _ahead(language)
    with ls.open_store(language, *dirs) as store:
        store.set_watched(order[:2])
    assert ls.maintain(language, *dirs) == ls.EXIT_DONE
    corrupt_table(db, "items")
    assert not ls.look_over(db)
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    now, note = _order(language)
    assert now == order and note["lost"] == ls.NOTHING
    with ls.open_store(language, *dirs) as store:
        assert [i for i in now if store.item(i)["watched"]] == order[:2]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("kind", ["the copy's backup", "the store's own"])
def test_with_the_copy_gone_too_the_newest_backup_gives_the_list(language, kind):
    db, dirs, order = _ahead(language)
    with ls.open_store(language, *dirs) as store:
        store.set_watched(order[:1])
        epoch = store.meta()["epoch"]
    assert ls.maintain(language, *dirs) == ls.EXIT_DONE
    copy = ls.manifest_path(dirs[1])
    trash = os.path.join(os.path.dirname(copy), ".trash")
    shutil.rmtree(trash, ignore_errors=True)
    os.makedirs(trash)
    for n in os.listdir(os.path.dirname(db)):
        if ".bak." in n:
            os.remove(os.path.join(os.path.dirname(db), n))
    with open(os.path.join(trash, "master_manifest.20261226-120000.json"), "w", encoding="utf-8") as f:
        f.write("{cut short")                               # the newest one can't be read: the one before it
    if kind == "the copy's backup":
        shutil.copyfile(copy, os.path.join(trash, "master_manifest.20261224-120000.json"))
    else:
        with ls.open_store(language, *dirs) as store:
            made = ls._backup_db(store.conn, db)
        os.rename(made, db + ".bak.20261224-120000")
    write_manifest(dirs[1], {"schedule": {}})               # (an older backup, empty: never chosen over a full one)
    shutil.move(copy, os.path.join(trash, "master_manifest.20261223-120000.json"))
    corrupt_table(db, "items")
    with open(db, "rb") as f:
        damaged = f.read()
    assert not ls.look_over(db)
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    now, note = _order(language)
    assert now == order, "never a library quietly emptied"
    with ls.open_store(language, *dirs) as store:
        assert store.item(order[0])["watched"] and store.meta()["epoch"] > epoch
        assert ls.quick_check(store.conn, db) == "ok"
    if kind == "the store's own":
        assert note["lost"] == ls.SINCE
        assert note["since"] == int(time.mktime((2026, 12, 24, 12, 0, 0, 0, 0, -1)))
    with open(os.path.join(os.path.dirname(db), note["aside"]), "rb") as f:
        assert f.read() == damaged
    with open(copy, encoding="utf-8") as f:
        assert json.load(f)["surasura_library"], "the copy is there again"


@pytest.mark.parametrize("language", LANGUAGES)
def test_with_nothing_to_read_the_list_from_it_says_the_order_is_lost(language):
    db, dirs, _order_now = _ahead(language)
    os.remove(ls.manifest_path(dirs[1]))
    shutil.rmtree(os.path.join(dirs[1], ".trash"), ignore_errors=True)
    corrupt_table(db, "items")
    assert not ls.look_over(db)
    assert ls._newest_backup(db, ls.manifest_path(dirs[1])) is None
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    assert _order(language)[1]["lost"] == ls.ORDER and _aside(db)
