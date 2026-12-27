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


@pytest.mark.parametrize("read", ["iterated", "fetchall", "fetchone", "fetchmany", "cursor"])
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
            while (rows.fetchone() if read == "fetchone" else rows.fetchmany(1)):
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
        assert rows.fetchmany(1) == every[:1] and rows.fetchone() == every[1] and rows.fetchmany(2) == every[2:4]
        assert rows.fetchmany(size=1) == every[4:5]
        assert [r for r in rows] == every[5:] and rows.fetchone() is None
        assert list(store.conn.execute("SELECT 1 WHERE 0")) == []
        many = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 1000) SELECT i FROM n"
        assert [i for (i,) in store.conn.execute(many)] == list(range(1, 1001)), "over every step of the reading"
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


# --- a drive that goes, a file somebody writes ------------------------------------------------------------------------- #

def _one_look(db):
    conn = sqlite3.connect(db)
    try:
        return ls._check(conn, "integrity_check")[0]
    finally:
        conn.close()


def _whole_file(db):
    """The library's file whole on the disk, nothing left beside it (its `-wal` taken in)."""
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    with open(db, "rb") as f:
        return f.read()


@pytest.mark.skipif(os.name != "nt", reason="Windows' own refusal of a read")
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_whose_drive_stops_answering_is_never_called_damaged(language):
    """Windows refuses every read of the file (as when its drive goes), under a handle already open and at a new one."""
    import msvcrt
    db, dirs, order = _ahead(language)
    whole = _whole_file(db)
    store = ls.open_store(language, *dirs)
    with open(db, "r+b") as f:
        f.seek(4096)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, len(whole) - 4096)
        try:
            ls._forget_pages(store.conn)
            with pytest.raises(sqlite3.Error) as met:
                store.read_feed(None, None)
            assert not ls._is_malformed(met.value) and ls.doubt(db, met.value) is False
            assert ls._look_again(db)[0] == "error" and ls.look_over(db)
            assert ls.check_mode(language, dirs[0])[1] != "damaged"
        finally:
            f.seek(4096)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, len(whole) - 4096)
    assert not _marked(db)
    assert store.ids("now") == order, "back again: the same library, nothing to repair"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_that_is_gone_is_never_called_damaged_and_nothing_is_made_in_its_place(language):
    db, dirs, _order_now = _ahead(language)
    _whole_file(db)
    os.rename(db, db + ".away")
    assert ls.look_over(db) and ls._look_again(db)[0] == "error"
    ls.doubt(db, sqlite3.DatabaseError(MALFORMED))          # (its last read, cut off half-way)
    assert not _marked(db) and not os.path.exists(db)
    os.rename(db + ".away", db)
    assert ls.check_mode(language, dirs[0]) == ("store", None)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_file_a_sync_is_still_writing_is_never_called_damaged(language):
    """Half of it is there and the rest comes: SQLite calls such a file damaged at every read."""
    db, dirs, order = _ahead(language)
    whole = _whole_file(db)
    page, stop = 4096, threading.Event()
    half = len(whole) // page // 2 * page
    with open(db, "r+b") as f:
        f.truncate(half)
    assert _one_look(db) == "damaged", "as one look alone would say"

    def arrive():
        with open(db, "r+b", buffering=0) as f:
            f.seek(half)
            while not stop.is_set():                        # (still coming for as long as anybody looks)
                f.write(b"\0" * page)
                time.sleep(0.002)
    coming = threading.Thread(target=arrive)
    coming.start()
    try:
        assert ls.doubt(db, sqlite3.DatabaseError(MALFORMED))
        assert not _marked(db) and ls.look_over(db) and not _marked(db)
    finally:
        stop.set()
        coming.join()
    with open(db, "wb") as f:
        f.write(whole)
    with ls.open_store(language, *dirs) as store:
        assert store.ids("now") == order
    with open(db, "r+b") as f:                              # (one that stays cut short is damaged, and says so)
        f.truncate(half)
    ls.doubt(db, sqlite3.DatabaseError(MALFORMED))
    assert _marked(db)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_copy_half_written_says_nothing_of_the_library(language):
    db, dirs, order = _ahead(language)
    copy = ls.manifest_path(dirs[1])
    with open(copy, "r+b") as f:
        f.truncate(os.path.getsize(copy) // 2)
    assert ls.look_over(db)
    ls.maintain(language, *dirs)
    assert not _marked(db)
    with ls.open_store(language, *dirs) as store:
        assert store.ids("now") == order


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


@pytest.mark.parametrize("kind", ["another library's", "one that can't be read"])
def test_a_backup_that_doesnt_fit_never_stops_a_repair_or_mixes_two_libraries(kind, monkeypatch):
    db, dirs, order = _ahead("ja")
    with ls.open_store("ja", *dirs) as store:
        store.set_watched(order[:1])
        works = store.conn.execute("SELECT COUNT(*) FROM works").fetchone()[0]
    assert ls.maintain("ja", *dirs) == ls.EXIT_DONE
    copy = ls.manifest_path(dirs[1])
    trash = os.path.join(os.path.dirname(copy), ".trash")
    shutil.rmtree(trash, ignore_errors=True)
    os.makedirs(trash)
    shutil.copyfile(copy, os.path.join(trash, "master_manifest.20261224-120000.json"))
    tried = []
    if kind == "another library's":                         # (its ids are its own: this one's tables aren't its rows')
        with open(copy, encoding="utf-8") as f:
            doc = json.load(f)
        doc["surasura_library"]["store_id"] = "f" * 32
        with open(os.path.join(trash, "master_manifest.20261224-120000.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        real = ls._repair_image
        monkeypatch.setattr(ls, "_repair_image", lambda tables, *a: (tried.append(tables), real(tables, *a))[1])
    else:
        shutil.copyfile(copy, os.path.join(trash, "master_manifest.20261225-120000.json"))
        real = ls.normalise
        monkeypatch.setattr(ls, "normalise", lambda *a: tried.append(a) or (real(*a) if len(tried) > 1 else {}["x"]))
    os.remove(copy)
    corrupt_table(db, "items")
    assert not ls.look_over(db)
    assert ls.maintain("ja", *dirs, repair=True) == ls.EXIT_DONE
    now, _note = _order("ja")
    assert now == order and tried
    if kind == "another library's":
        assert tried[0].get("works") is None and tried[0].get("anki_links") is None
    with ls.open_store("ja", *dirs) as store:
        assert store.item(order[0])["watched"]
        assert store.conn.execute("SELECT COUNT(*) FROM works").fetchone()[0] == works


def test_a_press_that_wrote_something_is_never_tried_again():
    # why: a nudge done twice moves twice; only a press that had written nothing waits for the look and goes again
    from app.services import moves
    from app.qt import strings
    db, dirs, _order_now = _ahead("ja")
    for wrote, tries in ((False, 2), (True, 1)):
        writer = moves.Writer(ls.StoreOpener("ja", *dirs), words=strings.MOVE_WORDS, retry=0.01)
        done = []

        def apply(store, cmd):
            done.append(cmd["op"])
            if wrote:
                with store._writing():
                    store.conn.execute("UPDATE meta SET value = value WHERE key = 'epoch'")
            if len(done) == 1:
                raise sqlite3.DatabaseError(MALFORMED)
            writer._landed(cmd)
        writer._apply = apply
        writer.start()
        writer.nudge([1], "down")
        assert writer.idle(20) and len(done) == tries, (wrote, done)
        writer.finish(time.monotonic() + 5)
        ls._DOUBTS.clear()
    assert not os.path.exists(ls.damaged_marker(db))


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


# --- the one-time step beside it --------------------------------------------------------------------------------------- #

def test_words_known_by_their_pieces_wait_for_a_damaged_library_and_are_marked_once_after_its_repair(monkeypatch):
    # why: at an update the step (`new_words.settle`) and the damage can meet at the same start. With the library's
    # lists unreadable the indexer leaves: nothing may be marked or said then, and the step may not be used up either
    from types import SimpleNamespace
    from app import anki_sync, indexer, settings_manager
    from app.qt import shell
    from app.services import chores, new_words
    db, dirs, _order_now = _ahead("ja")
    known = anki_sync._known_path("ja")
    os.makedirs(os.path.dirname(known), exist_ok=True)
    with open(known, "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in ("それ", "から", "食べる")]}, f)
    monkeypatch.setattr("sys.argv", ["indexer", "--language", "ja"])
    monkeypatch.setattr(chores, "_words_asked", set())
    held, told = settings_manager.load_settings(), []
    window = SimpleNamespace(settings=SimpleNamespace(get=lambda: held, reload=settings_manager.load_settings),
                             _words_marked=lambda _language: None, whole_words_heard=[lambda *a: told.append(a)])

    def bytes_now():
        with open(known, "rb") as f:
            return f.read()
    before = bytes_now()
    corrupt_table(db, "items")
    assert not ls.look_over(db)
    assert not chores.index_needed("ja", "asis") and not chores._words_asked, "its one ask a start isn't used up"
    indexer.main()
    shell.Services._whole_words_known(window, "ja")
    assert bytes_now() == before and new_words.is_open(settings_manager.load_settings(), "ja") and told == []

    assert ls.maintain("ja", *dirs, repair=True) == ls.EXIT_DONE
    assert chores.index_needed("ja", "asis")
    indexer.main()
    shell.Services._whole_words_known(window, "ja")
    marked = new_words.marked(settings_manager.load_settings(), "ja")
    assert marked == ["だから", "それから"] and told == [("ja", marked)]
    after = bytes_now()
    indexer.main()
    assert after != before and bytes_now() == after, "once"
