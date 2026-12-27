"""REPAIR-3: one bad read never locks a library; a damaged one is found at once and mended by one Repair.

What a wrong answer would cost: a whole library read-only until somebody repairs it, over one read the disk got wrong;
or a damaged one written on; or a Repair killed half-way that starts again from the older copy and loses what the
damaged file still held. The wrong read is SQLite's own (`one_wrong_read`: a page wrong on the disk while it is read,
then put back); the damaged files are really damaged. Every library is synthetic, ja and zh, its names real words."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading

import pytest

from app import diagnose
from app import library_store as ls
from tests.test_library_store_support import (LANGUAGES, corrupt_table, library, migrated, one_wrong_read, roots,
                                              subprocess_env, write_manifest)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MALFORMED = "database disk image is malformed"


def _aside(db, kind=".corrupt."):
    return sorted(n for n in os.listdir(os.path.dirname(db)) if kind in n)


def _marker(db):
    with open(ls.damaged_marker(db), encoding="utf-8") as f:
        return f.read()


def _ahead(language):
    """A library whose store is newer than its copy (a move since), closed -> (db, dirs, the order now)."""
    store = migrated(language)
    dirs = roots(language)
    assert ls.maintain(language, *dirs) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
    ids = store.ids("now")
    store.move([ids[0]], "now", after_id=ids[-1])
    order, db = store.ids("now"), store.db_path
    store.close()
    return db, dirs, order


def _order(language):
    store = ls.open_store(language, *roots(language))
    assert store is not None, ls.check_mode(language, roots(language)[0])
    with store:
        return store.ids("now"), ls.repair_note(store)


# --- 1. a second look before the marker ------------------------------------------------------------------------------ #

@pytest.mark.parametrize("language", LANGUAGES)
def test_one_wrong_read_at_the_open_opens_the_library_all_the_same(language, monkeypatch):
    db, dirs, order = _ahead(language)
    with one_wrong_read(monkeypatch, db, "meta") as seen:
        store = ls.open_store(language, *dirs)
    assert len(seen) == 1 and MALFORMED in seen[0], "the wrong read happened"
    assert store is not None and store.ids("now") == order
    store.close()
    assert not os.path.exists(ls.damaged_marker(db))


@pytest.mark.parametrize("language", LANGUAGES)
def test_one_wrong_read_in_a_change_fails_that_change_alone_and_the_next_one_lands(language, monkeypatch):
    # why: the same handle goes on (a window's lives as long as it does): the page it read wrong must not be believed
    # from its cache either, or every later change on it would fail
    db, dirs, order = _ahead(language)
    store = ls.open_store(language, *dirs)
    version = store.meta()["state_version"]
    with one_wrong_read(monkeypatch, db, "items") as seen:
        with pytest.raises(sqlite3.DatabaseError):
            with store._writing():
                store._set_meta({"soon_line": 1})
                store.conn.execute("SELECT * FROM items").fetchall()
    assert seen and not os.path.exists(ls.damaged_marker(db))
    assert store.meta()["state_version"] == version and store.meta().get("soon_line") != 1, "rolled back whole"
    assert store.ids("now") == order
    store.move([order[0]], "now", after_id=order[-1])
    assert store.ids("now") == order[1:] + order[:1]
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_one_wrong_read_in_a_check_is_not_damage(language, monkeypatch):
    db, dirs, _order_now = _ahead(language)
    store = ls.open_store(language, *dirs)
    with one_wrong_read(monkeypatch, db, "items"):
        # (this check reports the page in its rows, no error raised: put back as the second look begins)
        real = ls._look_again
        monkeypatch.setattr(ls, "_look_again", lambda path, *a: (ls._is_malformed(sqlite3.DatabaseError(MALFORMED)),
                                                                 real(path, *a))[1])
        assert ls.quick_check(store.conn, db) == "ok"
    assert not os.path.exists(ls.damaged_marker(db))
    assert ls.quick_check(store.conn, db) == "ok", "nothing of the wrong page is kept"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("where", ["open", "check", "change"])
def test_a_really_damaged_library_is_still_found_at_once(language, where):
    db, dirs, _order_now = _ahead(language)
    store = ls.open_store(language, *dirs)
    if where == "open":
        store.close()
        corrupt_table(db, "meta")
        assert ls.check_mode(language, dirs[0]) == ("read-only", "damaged")
    else:
        corrupt_table(db, "trash")
        if where == "check":
            assert ls.quick_check(store.conn, db) == "damaged"
        else:
            with pytest.raises(sqlite3.DatabaseError):
                with store._writing():
                    store.conn.execute("SELECT * FROM trash").fetchall()
        with open(db, "rb") as f:
            before = f.read()
        with pytest.raises(ls.StoreReadOnly):
            store.move([store.ids("now")[0]], "now")
        store.close()
        with open(db, "rb") as f:
            assert f.read() == before, "never written on"
    said = _marker(db)
    assert "again:" in said, "both looks are in the marker"
    ls.mark_damaged(db, "a later one")
    assert _marker(db) == said, "the first record stays"


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_record_whose_json_is_malformed_says_nothing_of_the_file(language, monkeypatch):
    db, dirs, _order_now = _ahead(language)
    looks = []
    monkeypatch.setattr(ls, "_look_again", lambda *a: looks.append(a) or ("damaged", ""))
    with ls.open_store(language, *dirs) as store:
        with pytest.raises(sqlite3.OperationalError, match="malformed JSON"):
            with store._writing():
                store.conn.execute("SELECT json_extract('{', '$.a')").fetchall()
    assert not looks and not os.path.exists(ls.damaged_marker(db))


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_second_look_that_cannot_be_taken_marks_nothing(language, monkeypatch):
    db, dirs, _order_now = _ahead(language)

    asked = []

    def held(*_a):
        asked.append(1)
        raise sqlite3.OperationalError("disk I/O error")
    with ls.open_store(language, *dirs) as store:
        monkeypatch.setattr(ls, "_read_only", held)
        with pytest.raises(sqlite3.DatabaseError):
            with store._writing():
                raise sqlite3.DatabaseError(MALFORMED)
    assert asked and not os.path.exists(ls.damaged_marker(db))


# --- 2. a marker one bad read left ----------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_that_checks_whole_is_let_go_by_the_helper(language):
    db, dirs, order = _ahead(language)
    ls.mark_damaged(db, f"open: {MALFORMED}")                          # as 3.0.30 and before left it
    assert ls.check_mode(language, dirs[0]) == ("read-only", "damaged")
    assert ls.maintain(language, *dirs, export=False) == ls.EXIT_NEEDS_YOU, "never inside a Generate"
    assert ls.maintain(language, *dirs) == ls.EXIT_DONE
    assert not os.path.exists(ls.damaged_marker(db)) and not _aside(db)
    assert _order(language) == (order, None), "nothing to say: nobody pressed"
    with open(ls.manifest_path(dirs[1]), encoding="utf-8") as f:
        assert json.load(f)["surasura_library"]["version"] == int(ls.read_state(language, dirs[0])[2]), "the copy caught up"


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_damaged_library_is_never_let_go_and_its_copy_never_written(language):
    db, dirs, _order_now = _ahead(language)
    corrupt_table(db, "trash")                                         # its order still reads: only a whole check tells
    ls.mark_damaged(db, "a test")
    with open(ls.manifest_path(dirs[1]), "rb") as f:
        copy = f.read()
    assert ls.maintain(language, *dirs) == ls.EXIT_NEEDS_YOU
    assert os.path.exists(ls.damaged_marker(db)) and not _aside(db)
    with open(ls.manifest_path(dirs[1]), "rb") as f:
        assert f.read() == copy


# --- 3. Repair ------------------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_repair_on_a_whole_library_rebuilds_nothing_and_says_so_once(language):
    db, dirs, order = _ahead(language)
    epoch = ls.read_state(language, dirs[0])[1]
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    now, note = _order(language)
    assert now == order and note["lost"] == ls.WHOLE and not _aside(db)
    assert ls.read_state(language, dirs[0])[1] == epoch, "the same library, never a rebuilt one"
    with ls.open_store(language, *dirs) as store:
        assert ls.take_repair_note(store)["lost"] == ls.WHOLE
        assert ls.take_repair_note(store) is None, "told once"
        assert ls.repair_note(store)["lost"] == ls.WHOLE, "kept for a report"
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_NOTHING, "a second press finds nothing to do"


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("table,copied,lost", [("trash", False, ls.SINCE), ("trash", True, ls.NOTHING),
                                               ("items", False, ls.SINCE), ("items", True, ls.NOTHING),
                                               ("meta", True, ls.SINCE)])
def test_repair_says_what_was_lost(language, table, copied, lost):
    """`copied`: the copy holds all the store did. A damaged `meta` can't tell how new the store was: said as *maybe*."""
    db, dirs, order = _ahead(language)
    if copied:
        assert ls.maintain(language, *dirs) == ls.EXIT_DONE
    corrupt_table(db, table)
    ls.mark_damaged(db, "a test")
    with open(db, "rb") as f:
        damaged = f.read()
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    now, note = _order(language)
    assert note["lost"] == lost
    assert ("since" in note) == (lost == ls.SINCE)
    if table == "trash" or copied:
        assert now == order, "the order as it was"
    assert sorted(now) == sorted(order)
    kept = os.path.join(os.path.dirname(db), note["aside"])
    with open(kept, "rb") as f:
        assert f.read() == damaged, "the damaged file kept as it was"


@pytest.mark.parametrize("language", LANGUAGES)
def test_repair_with_a_plain_list_or_none_says_what_went(language):
    db, dirs, order = _ahead(language)
    with open(ls.manifest_path(dirs[1]), encoding="utf-8") as f:
        doc = json.load(f)
    del doc["surasura_library"]
    write_manifest(dirs[1], doc)
    corrupt_table(db, "items")
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    now, note = _order(language)
    assert note["lost"] == ls.MARKS and len(now) == len(order)
    os.remove(ls.manifest_path(dirs[1]))                    # (REPAIR-4: its dated backups gone too, or they give the list)
    shutil.rmtree(os.path.join(dirs[1], ".trash"))
    corrupt_table(db, "items")
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    assert _order(language)[1]["lost"] == ls.ORDER


@pytest.mark.parametrize("language", LANGUAGES)
def test_text_scribbled_on_a_page_that_still_reads_never_stops_a_repair(language):
    # why: SQLite reads a page whose text is garbage without a word; one unreadable record would fail every Repair
    db, dirs, order = _ahead(language)
    corrupt_table(db, "trash")
    conn = sqlite3.connect(db)
    conn.execute("UPDATE items SET entry = '{scribbled' WHERE id = ?", (order[0],))
    conn.commit()
    conn.close()
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    now, note = _order(language)
    assert sorted(now) == sorted(order) and note["lost"] == ls.SINCE


@pytest.mark.parametrize("language", LANGUAGES)
def test_tables_that_do_not_fit_together_give_way_to_the_copy(language, tmp_path):
    """A folder added since the copy, and the table of folders lost: its files name a folder nobody has any more. One
    press still mends it: from the copy whole."""
    db, dirs, order = _ahead(language)
    folder = tmp_path / "アニメ"
    folder.mkdir()
    with ls.open_store(language, *dirs) as store:
        with store._writing():
            root = store.conn.execute("INSERT INTO roots (kind, path, created_at) VALUES ('source', ?, ?)",
                                      (str(folder), ls._now())).lastrowid
            store.conn.execute("UPDATE items SET root_id = ? WHERE id = ?", (root, order[0]))
    corrupt_table(db, "roots")
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    now, note = _order(language)
    assert sorted(now) == sorted(order) and note["lost"] == ls.SINCE


@pytest.mark.parametrize("language", LANGUAGES)
def test_with_no_copy_the_list_alone_is_brought_back_and_never_called_nothing_lost(language, tmp_path):
    """The library's copy is gone too and a table is lost. The rest that reads stands; what doesn't fit is let go of,
    the list before anything else — and it never says *nothing lost*, whatever still reads."""
    db, dirs, order = _ahead(language)
    os.remove(ls.manifest_path(dirs[1]))
    corrupt_table(db, "trash")
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    now, note = _order(language)
    assert now == order and note["lost"] == ls.MARKS
    folder = tmp_path / "动画"
    folder.mkdir()
    with ls.open_store(language, *dirs) as store:
        with store._writing():
            root = store.conn.execute("INSERT INTO roots (kind, path, created_at) VALUES ('source', ?, ?)",
                                      (str(folder), ls._now())).lastrowid
            store.conn.execute("UPDATE items SET root_id = ? WHERE id = ?", (root, order[0]))
    os.remove(ls.manifest_path(dirs[1]))
    corrupt_table(db, "roots")                              # its file names a folder nobody has any more: no fit at all
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE, "never a Repair that fails for ever"
    assert _order(language)[1]["lost"] in (ls.MARKS, ls.ORDER)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_no_look_can_open_again_never_says_nothing_lost(language):
    norm = None
    unread = {"meta": None, "items": None}
    assert ls._repair_image(unread, norm, "")[2] == ls.ORDER
    meta_gone = {"meta": None, "items": {"fields": [], "rows": []}, "trash": None}
    assert ls._repair_image(meta_gone, norm, "")[2] == ls.MARKS


# --- a Repair killed in the middle ----------------------------------------------------------------------------------- #

KILLED = """
import os, sys
language, data, uf, at = sys.argv[1:5]
from app import library_store as ls
n = [0]
real_rename, real_remove = os.rename, os.remove
def rename(a, b):
    real_rename(a, b)
    n[0] += 1
    if at == f"rename{n[0]}":
        os._exit(9)
os.rename = rename
def die(name, after):
    real = getattr(ls, name)
    def wrapped(*a, **k):
        if not after:
            os._exit(9)
        real(*a, **k)
        os._exit(9)
    setattr(ls, name, wrapped)
if at == "salvage": die("_image_from_db", False)
if at == "schema": die("_ensure_schema", True)
if at == "write": die("_line_after_build", True)
if at == "marker":
    def remove(p):
        if p.endswith(".damaged"):
            os._exit(9)
        real_remove(p)
    os.remove = remove
if at == "export": die("export_copy", False)
sys.exit(ls.maintain(language, data, uf, repair=True))
"""


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("at", ["rename1", "rename2", "salvage", "schema", "write", "marker", "export"])
def test_a_repair_killed_at_any_step_ends_well_at_the_next_press(language, at):
    """The store is newer than its copy, so a second Repair that went by the copy alone would lose the last move."""
    db, dirs, order = _ahead(language)
    corrupt_table(db, "trash")
    ls.mark_damaged(db, "a test")
    for suffix in ("-wal", "-shm"):                         # (left by a program that was killed too)
        if not os.path.exists(db + suffix):
            open(db + suffix, "wb").close()
    out = subprocess.run([sys.executable, "-c", KILLED, language, *dirs, at], cwd=REPO, env=subprocess_env(),
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 9, out.stderr
    if at != "export":
        assert ls.check_mode(language, dirs[0]) == ("read-only", "damaged"), "never *getting ready*, never half made"
        assert ls.open_store(language, *dirs) is None
    if at not in ("marker", "export"):
        assert ls.maintain(language, *dirs) == ls.EXIT_NEEDS_YOU, "the helper alone never takes the half-made one"
    assert ls.maintain(language, *dirs, repair=True) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
    now, note = _order(language)
    assert now == order, "the move made since the copy is still there"
    assert note["lost"] == ls.SINCE and not os.path.exists(ls.damaged_marker(db))
    assert len([n for n in _aside(db) if not n.endswith(("-wal", "-shm"))]) == 1, "one set of damaged files, kept"


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_repair_an_older_version_left_half_done_goes_on_from_its_files(language):
    db, dirs, order = _ahead(language)
    corrupt_table(db, "trash")
    ls.mark_damaged(db, "a test")                                       # (its marker names no files)
    os.rename(db, f"{db}.corrupt.20261220-101010")
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    assert _order(language)[0] == order


# --- two at once ----------------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_two_repairs_at_once_mend_it_once(language):
    db, dirs, order = _ahead(language)
    corrupt_table(db, "trash")
    ls.mark_damaged(db, "a test")
    code = "import sys\nfrom app import library_store as ls\nsys.exit(ls.maintain(*sys.argv[1:4], repair=True))"
    both = [subprocess.Popen([sys.executable, "-c", code, language, *dirs], cwd=REPO, env=subprocess_env())
            for _ in range(2)]
    assert sorted(p.wait(60) for p in both) == [ls.EXIT_DONE, ls.EXIT_NOTHING]
    assert _order(language)[0] == order
    assert len([n for n in _aside(db) if not n.endswith(("-wal", "-shm"))]) == 1


@pytest.mark.parametrize("language", LANGUAGES)
def test_repair_waits_out_a_handle_still_open_and_moves_nothing_if_it_stays(language, monkeypatch):
    # why: Windows refuses to rename an open file; Connect or another window may hold one for a moment
    if sys.platform != "win32":
        pytest.skip("only Windows refuses it")
    db, dirs, order = _ahead(language)
    corrupt_table(db, "trash")
    ls.mark_damaged(db, "a test")
    held = sqlite3.connect(db, check_same_thread=False)
    held.execute("SELECT COUNT(*) FROM items").fetchone()
    monkeypatch.setattr(ls._move_aside, "__defaults__", (0.3,))
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_BUSY
    assert os.path.exists(db) and not _aside(db) and ls.check_mode(language, dirs[0])[1] == "damaged"
    monkeypatch.setattr(ls._move_aside, "__defaults__", (10.0,))
    timer = threading.Timer(0.5, held.close)
    timer.start()
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    timer.join()
    assert _order(language)[0] == order


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_window_lets_its_handle_go_once_the_library_is_marked(language):
    db, dirs, _order_now = _ahead(language)
    opener = ls.StoreOpener(language, *dirs)
    assert opener.check() == "store" and opener.handle() is not None
    ls.mark_damaged(db, "a test")
    assert opener.handle() is None and opener.state() == ("read-only", "damaged")
    os.rename(db, db + ".free")                                         # (Windows: nothing holds it)
    os.rename(db + ".free", db)


# --- 4. diagnose ----------------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_diagnose_says_what_is_so(language, monkeypatch):
    db, dirs, _order_now = _ahead(language)
    from app import path_utils
    monkeypatch.setattr(path_utils, "get_data_path", lambda _l: dirs[0])
    corrupt_table(db, "trash")
    ls.mark_damaged(db, "a test")
    said = diagnose._library(language, {}, False, None)["store"]
    assert "until Repair" in said and "next start" not in said
    os.rename(db, db + ".corrupt.20261226-150000")          # a Repair cut short: no file stands in its place
    assert diagnose._library(language, {}, False, None)["store"] == said
    os.rename(db + ".corrupt.20261226-150000", db)
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    assert diagnose._library(language, {}, False, None)["last_repair"]["lost"] == ls.SINCE
