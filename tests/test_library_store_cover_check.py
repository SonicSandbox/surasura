"""BILIBILI-P7: `works.cover_source`'s CHECK widened to take 'bilibili' in place (`library_store._widen_covers`), on a
learner's store made before it — SQLite's documented CHECK edit (`writable_schema`), no schema version, no row
rewritten.

What a wrong answer costs a learner: SQLite warns that a wrong edit of the schema makes the file unreadable, so a
mistake here loses the whole library — its order, tiers, pins, watched marks and covers. The proof is on stores made
by 3.0.26's own code (`Test Resources/library_store/library_v2_3.0.26_<lang>.db`: a migrated library, an AniList, a
YouTube and a locked user cover, a pin, a watched mark, a move): every row and index the same after, the checks
clean, a second run doing nothing, a connection opened before the edit and an older reader (schema 2) still writing,
and a crash or a failed check mid-edit leaving the old SQL. The edit is an exact replace of the IN list: any other
text is left alone.
"""
import glob
import os
import shutil
import sqlite3
import subprocess
import sys

import pytest

from app import library_store as ls
from tests.test_library_store_support import LANGUAGES, migrated, roots, subprocess_env, touch

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources", "library_store")


def _fixture(language, data_dir=None):
    """A copy of the 3.0.26 store, at the language's store path for `data_dir` (default: the test root's) -> its
    path."""
    data_dir = data_dir or roots(language)[0]
    db = ls.library_db_path(language, data_dir)
    os.makedirs(os.path.dirname(db), exist_ok=True)
    shutil.copyfile(os.path.join(FIXTURES, f"library_v2_3.0.26_{language}.db"), db)
    return db


def _helper(language, db):
    data_dir, user_files_dir = roots(language)
    return ls.Store(db, language, data_dir, user_files_dir, role="helper")


def _everything(conn, but=()):
    """Every row of every table (by rowid; the meta keys `but` left out) and every schema entry but the works table's
    own SQL."""
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    rows = {t: conn.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall() for t in tables}
    rows["meta"] = [r for r in rows["meta"] if r[0] not in but]
    schema = conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master WHERE NOT (type = 'table' AND "
                          "name = 'works') ORDER BY type, name").fetchall()
    return rows, schema


def _baks(db):
    return sorted(glob.glob(glob.escape(db) + ".bak.*"))


def _uncovered(conn):
    """A title with no cover yet (a fetch never writes over another source's, B2)."""
    return conn.execute("SELECT MIN(id) FROM works WHERE cover_source IS NULL OR cover_source = 'generated'"
                        ).fetchone()[0]


def _takes(db, source):
    """Whether the store, read by a fresh plain connection, takes `source` as a cover source (rolled back)."""
    conn = sqlite3.connect(db, isolation_level=None)
    try:
        conn.execute("BEGIN")
        try:
            conn.execute("UPDATE works SET cover_source = ? WHERE id = (SELECT MIN(id) FROM works)", (source,))
            return True
        except sqlite3.IntegrityError:
            return False
        finally:
            conn.execute("ROLLBACK")
    finally:
        conn.close()


def test_the_schema_and_the_edit_write_the_same_check():
    # why: a new store's SQL and an edited one's must say the same thing, and the edit's "before" must be exactly what
    # 3.0.26 (and every 3.0.x before P7) wrote, or no learner's store is ever widened
    works = next(s for s in ls.SCHEMA_2_SQL if s.startswith("CREATE TABLE works"))
    assert works.count(ls.COVER_CHECK) == 1 and ls.COVER_CHECK_BEFORE not in works
    assert ls.COVER_CHECK == ls.COVER_CHECK_BEFORE.replace("'youtube', ", "'youtube', 'bilibili', ")
    assert ls.COVER_CHECK == "cover_source IN (" + ", ".join(f"'{s}'" for s in ls.COVER_SOURCES) + ")"
    for language in LANGUAGES:
        conn = sqlite3.connect(os.path.join(FIXTURES, f"library_v2_3.0.26_{language}.db"))
        try:
            assert ls._works_sql(conn).count(ls.COVER_CHECK_BEFORE) == 1
        finally:
            conn.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_3_0_26_store_is_widened_in_place_with_every_row_and_index_the_same(language):
    db = _fixture(language)
    store = _helper(language, db)                       # (its open adds `seen_before` first: 3.0.27's step)
    conn = store.conn
    before, schema = _everything(conn)
    order = ls._order_snapshot(conn)
    sql = ls._works_sql(conn)
    version = conn.execute("PRAGMA schema_version").fetchone()[0]
    assert not store._bilibili_covers() and not _takes(db, "bilibili")
    work = _uncovered(conn)
    assert store.set_cover(work, "bilibili", ref="BV1GJ411x7h7", path="cache:bilibili-BV1GJ411x7h7.jpg") is None, \
        "refused, never an error, before the edit"

    assert ls._widen_covers(store) is True
    assert len(_baks(db)) == 1, "its own .bak first"
    assert ls._works_sql(conn) == sql.replace(ls.COVER_CHECK_BEFORE, ls.COVER_CHECK)
    assert _everything(conn) == (before, schema), "no row, index, trigger or other table touched"
    assert ls._order_snapshot(conn) == order
    assert [r[0] for r in conn.execute("PRAGMA integrity_check")] == ["ok"]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA user_version").fetchone()[0] == ls.STORE_SCHEMA == 2, "no store version"
    assert conn.execute("PRAGMA schema_version").fetchone()[0] == version + 1
    assert ls.COVER_CHECK_REFUSED not in store.meta()
    assert _takes(db, "bilibili") and not _takes(db, "bilibili.tv") and not _takes(db, "Bilibili")

    assert ls._widen_covers(store) is False, "a second run does nothing"
    assert len(_baks(db)) == 1 and conn.execute("PRAGMA schema_version").fetchone()[0] == version + 1
    assert store.set_cover(work, "bilibili", ref="BV1GJ411x7h7", path="cache:bilibili-BV1GJ411x7h7.jpg") is not None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_connection_open_before_and_an_older_reader_still_write(language):
    # why: the window (or Connect) holds its store open while the helper edits; and a learner who goes back to 3.0.27
    # or older opens the edited store with schema 2's code — both must keep writing, never see it as damaged or newer
    db = _fixture(language)
    data_dir, user_files_dir = roots(language)
    window = ls.Store(db, language, data_dir, user_files_dir, role="window")
    work = _uncovered(window.conn)
    store = _helper(language, db)
    assert ls._widen_covers(store) is True
    store.close()
    assert window.set_cover(work, "bilibili", ref="BV1GJ411x7h7", path="cache:bilibili-x.jpg") is not None, \
        "the open connection reads the new schema (schema_version moved)"
    pinned = window.ids("now")[-1]
    window.pin([pinned])
    window.close()

    assert ls._db_state(db) == "ready"
    older = sqlite3.connect(db, isolation_level=None)   # schema 2's writes, as 3.0.26's code makes them
    try:
        assert older.execute("PRAGMA user_version").fetchone()[0] == 2
        older.execute("BEGIN IMMEDIATE")
        older.execute("UPDATE works SET cover_source = 'youtube', cover_ref = 'dQw4w9WgXcQ', cover_path = NULL "
                      "WHERE id = ?", (work,))
        older.execute("UPDATE items SET watched = 1 WHERE id = ?", (pinned,))
        older.execute("COMMIT")
        assert [r[0] for r in older.execute("PRAGMA integrity_check")] == ["ok"]
    finally:
        older.close()
    again = ls.open_store(language, data_dir, user_files_dir)
    assert again is not None and again.item(pinned)["watched"] == 1
    again.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_crash_mid_edit_leaves_the_old_sql(language):
    # why: a learner's PC can lose power between the schema row's write and the commit; the next open must find the
    # old SQL, the old CHECK and every row, and the next helper run must simply do it again
    db = _fixture(language)
    store = _helper(language, db)
    sql = ls._works_sql(store.conn)
    before = _everything(store.conn)
    store.close()
    code = ("import os, sys\n"
            "from app import library_store as ls\n"
            "db, language, data_dir, user_files_dir = sys.argv[1:5]\n"
            "store = ls.Store(db, language, data_dir, user_files_dir, role='helper')\n"
            "run = store.conn.execute\n"
            "def execute(sql, *a):\n"
            "    if sql.startswith('PRAGMA writable_schema = OFF'):\n"
            "        os._exit(17)\n"
            "    return run(sql, *a)\n"
            "store.conn.execute = execute\n"
            "ls._widen_covers(store)\n")
    data_dir, user_files_dir = roots(language)
    done = subprocess.run([sys.executable, "-c", code, db, language, data_dir, user_files_dir],
                          env=subprocess_env(), capture_output=True, text=True, timeout=120)
    assert done.returncode == 17, done.stderr
    conn = sqlite3.connect(db)
    try:
        assert ls._works_sql(conn) == sql and [r[0] for r in conn.execute("PRAGMA integrity_check")] == ["ok"]
    finally:
        conn.close()
    assert not _takes(db, "bilibili")
    store = _helper(language, db)
    assert _everything(store.conn) == before
    assert ls._widen_covers(store) is True, "the next run does it"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("failure", ["raises", "not ok"])
def test_a_failed_check_mid_edit_rolls_back_and_is_never_tried_again(language, failure):
    db = _fixture(language)
    store = _helper(language, db)
    sql = ls._works_sql(store.conn)
    before = _everything(store.conn)
    version = store.conn.execute("PRAGMA schema_version").fetchone()[0]
    run = store.conn.execute

    def execute(text, *a):
        if text == "PRAGMA integrity_check":
            if failure == "raises":
                raise sqlite3.DatabaseError("disk I/O error")
            return iter([("row 3 missing from index works_folder",)])
        return run(text, *a)

    store.conn.execute = execute
    assert ls._widen_covers(store) is False
    del store.conn.execute
    assert ls._works_sql(store.conn) == sql and _everything(store.conn, but=(ls.COVER_CHECK_REFUSED,)) == before
    assert store.conn.execute("PRAGMA schema_version").fetchone()[0] == version
    assert not _takes(db, "bilibili") and not store._bilibili_covers()
    assert ls.COVER_CHECK_REFUSED in store.meta(), "why it was refused, kept"
    baks = _baks(db)
    assert ls._widen_covers(store) is False and _baks(db) == baks, "never tried again: no .bak a run"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("tail", ["spaced", "twice"])
def test_an_in_list_not_as_written_is_left_alone(language, tail):
    # why: the edit is a text replace inside the file's own schema; anything but the one list as 3.0.x wrote it
    # (another tool's edit, a hand-made store) is never touched, and costs nothing
    db = _fixture(language)
    conn = sqlite3.connect(db, isolation_level=None)
    sql = ls._works_sql(conn)
    odd = (sql.replace(ls.COVER_CHECK_BEFORE, ls.COVER_CHECK_BEFORE.replace(", ", ",")) if tail == "spaced"
           else sql + " /* " + ls.COVER_CHECK_BEFORE + " */")
    version = conn.execute("PRAGMA schema_version").fetchone()[0]
    conn.execute("BEGIN")
    conn.execute("PRAGMA writable_schema = ON")
    conn.execute("UPDATE sqlite_master SET sql = ? WHERE type = 'table' AND name = 'works'", (odd,))
    conn.execute(f"PRAGMA schema_version = {version + 1}")
    conn.execute("PRAGMA writable_schema = OFF")
    conn.execute("COMMIT")
    conn.close()
    store = _helper(language, db)
    odd = ls._works_sql(store.conn)                    # (as the store's open left it: `seen_before` added)
    assert ls._widen_covers(store) is False
    assert ls._works_sql(store.conn) == odd and _baks(db) == [] and ls.COVER_CHECK_REFUSED not in store.meta()
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_helper_widens_a_3_0_26_store_once(language):
    # why: the helper is where it happens for a learner — the first run after the update widens it (its .bak first),
    # every later run only reads the schema once
    data_dir, user_files_dir = roots(language)
    db = _fixture(language, data_dir)
    conn = sqlite3.connect(db)
    for (rel,) in conn.execute("SELECT rel_path FROM items"):
        touch(data_dir, rel)
    order = ls._order_snapshot(conn)
    conn.close()
    assert ls.maintain(language, data_dir, user_files_dir) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
    baks = _baks(db)
    assert len(baks) == 1 and _takes(db, "bilibili")
    conn = sqlite3.connect(db)
    try:
        assert ls._order_snapshot(conn) == order and ls.COVER_CHECK in ls._works_sql(conn)
        version = conn.execute("PRAGMA schema_version").fetchone()[0]
    finally:
        conn.close()
    assert ls.maintain(language, data_dir, user_files_dir) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
    conn = sqlite3.connect(db)
    try:
        assert _baks(db) == baks and conn.execute("PRAGMA schema_version").fetchone()[0] == version
    finally:
        conn.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_new_store_needs_no_edit(language):
    store = migrated(language)
    assert ls.COVER_CHECK in ls._works_sql(store.conn) and store._bilibili_covers()
    assert ls._widen_covers(store) is False and _baks(store.db_path) == []
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("wrong", ["syntax", "a column", "too wide"])
def test_a_wrong_new_check_never_reaches_the_store(language, wrong, monkeypatch):
    # why: the guards before the write — the new SQL made in a blank database with the same columns, and the probe
    # after it — are what stand between a mistake in COVER_CHECK and a learner's unreadable file
    db = _fixture(language)
    store = _helper(language, db)
    before = _everything(store.conn)
    sql = ls._works_sql(store.conn)
    bad = {"syntax": ls.COVER_CHECK[:-1],
           "a column": ls.COVER_CHECK + "), cover_extra TEXT CHECK (1 = 1",
           "too wide": ls.COVER_CHECK.replace("'bilibili', ", "'bilibili', 'bilibili.tv', ")}[wrong]
    monkeypatch.setattr(ls, "COVER_CHECK", bad)
    if wrong == "syntax":
        with pytest.raises(sqlite3.DatabaseError):
            ls._widen_covers(store)
    else:
        assert ls._widen_covers(store) is False
    assert ls._works_sql(store.conn) == sql
    assert _everything(store.conn, but=(ls.COVER_CHECK_REFUSED,)) == before
    assert (_baks(db) == []) == (wrong != "too wide"), "the probe runs after the .bak; the others before it"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_busy_store_takes_no_bak_and_is_tried_at_the_next_run(language, monkeypatch):
    # why: the store keeps its newest BAK_KEEP .bak files; one taken at every busy helper run would push the older
    # ones (the pre-upgrade backup among them) out
    db = _fixture(language)
    store = _helper(language, db)

    def busy(*_a, **_k):
        raise ls.StoreBusy("the library is busy; try again")

    with monkeypatch.context() as patched:
        patched.setattr(store._wlock, "acquire", busy)
        for _run in range(3):
            assert ls._widen_covers(store) is False
    assert _baks(db) == [] and ls.COVER_CHECK_REFUSED not in store.meta()
    assert ls._widen_covers(store) is True and len(_baks(db)) == 1
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_never_inside_another_write(language):
    # why: inside an outer write, the edit's own rollback can't happen — the outer COMMIT would keep a failed edit
    db = _fixture(language)
    store = _helper(language, db)
    sql = ls._works_sql(store.conn)
    with store._writing():
        assert ls._widen_covers(store) is False
    assert ls._works_sql(store.conn) == sql and _baks(db) == []
    store.close()
