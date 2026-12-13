"""BILIBILI-P7: the JSON copy keeps a shape every older 3.0.x can rebuild from (CLAUDE.md §4: older versions keep
working). An older reader inserts the copy's table rows as they are, under its own columns and CHECKs; so what it
can't take leaves the work rows for `surasura_library.works_beside`, a key it never reads, and this version's rebuild
puts it back: a bilibili cover's values (an older CHECK refuses the source). *Seen it before* (`seen_before`, 3.0.27)
stays in the rows, so v3.0.27's rebuild keeps every mark (the lead, 12-13).

What a wrong answer costs a learner: going back a version and rebuilding (a moved data folder, Repair) fails — the
older version can't build the library — or a rebuild here loses his covers or his *Seen it before* marks. The guard
test pins v3.0.27's own copy reader (`Test Resources/library_store/copy_reader_3.0.27.json`: the tables' SQL of a
store v3.0.27 built, and the tables it reads from a copy) and goes red the day a new column lands in any copy table's
rows: such a column goes in WORK_BESIDE (or its table's own side key) first.
"""
import json
import os
import shutil
import sqlite3

import pytest

from app import library_store as ls
from tests.test_library_store_support import LANGUAGES, migrated, roots

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources", "library_store")
BV = "BV1GJ411x7h7"
COVER_COLS = "id, seen_before, cover_source, cover_ref, cover_path, cover_fetched_at, cover_locked"


def _rich(language):
    """A store holding every kind of work value the store writes: each cover source (a bilibili one unlocked, one
    locked: his own pick of the thumbnail), *Seen it before* marks, a media type, a pin, a watched mark, a move."""
    store = migrated(language)
    works = [r[0] for r in store.conn.execute("SELECT id FROM works ORDER BY id")]
    assert len(works) >= 7, works
    store.set_cover(works[0], "bilibili", ref=BV, path=f"cache:bilibili-{BV}.jpg")
    store.set_cover(works[1], "bilibili", ref="BV1xx411c7mD", path="user:夜市.png", locked=True)
    store.set_cover(works[2], "youtube", ref="dQw4w9WgXcQ", path="cache:youtube-dQw4w9WgXcQ.jpg")
    store.set_cover(works[3], "anilist", ref="21", path="cache:anilist-21.jpg")
    store.set_cover(works[4], "file", ref="HighPriority/poster.jpg")
    store.set_cover(works[5], "user", path="user:mine.png", locked=True)
    store.set_cover(works[6], "generated")
    store.set_seen_before([works[0], works[2]], True)
    store.set_media_type([works[2]], "youtube")
    now = store.ids("now")
    store.pin([now[0]])
    store.set_watched([now[1]])
    store.move([now[-1]], "soon")
    return store, works


def _gone(db):
    """The store's files gone (its lock files stay: this process holds them), as after a moved data folder."""
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(db + suffix):
            os.remove(db + suffix)


def _covers(conn):
    return conn.execute(f"SELECT {COVER_COLS} FROM works ORDER BY id").fetchall()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_bilibili_cover_goes_beside_the_rows_and_a_rebuild_puts_it_back_exactly(language):
    store, works = _rich(language)
    want = _covers(store.conn)
    doc, _version, _dirty = store.export_snapshot()
    lib = doc["surasura_library"]
    table = lib["tables"]["works"]
    rows = [dict(zip(table["fields"], r)) for r in table["rows"]]
    assert "seen_before" in table["fields"], "the marks stay in the rows: v3.0.27 reads them only there"
    assert "bilibili" not in {r["cover_source"] for r in rows}
    assert [r["cover_locked"] for r in rows if r["id"] in works[:2]] == [0, 0]
    assert set(lib[ls.WORKS_BESIDE]) == {str(works[0]), str(works[1])}
    assert lib[ls.WORKS_BESIDE][str(works[1])] == {"cover_source": "bilibili", "cover_ref": "BV1xx411c7mD",
                                                   "cover_path": "user:夜市.png", "cover_fetched_at": None,
                                                   "cover_locked": 1}
    db = store.db_path
    store.close()
    data_dir, user_files_dir = roots(language)
    assert ls.maintain(language, data_dir, user_files_dir) in (ls.EXIT_DONE, ls.EXIT_NOTHING)   # the copy written
    _gone(db)                                           # the test's own store: rebuilt from its copy
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    again = ls.open_store(language, data_dir, user_files_dir)
    assert _covers(again.conn) == want, "every cover and mark exactly as before"
    again.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_store_without_bilibili_covers_writes_no_side_key(language):
    # why: a library with nothing to carry beside writes the copy as before, byte for byte
    store = migrated(language)
    doc, _v, _d = store.export_snapshot()
    assert ls.WORKS_BESIDE not in doc["surasura_library"]
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_copy_table_is_one_v3_0_27_can_rebuild_from(language):
    # the guard: v3.0.27's reader (`_write_image`) inserts every copy table's fields as they are; a column it lacks,
    # or a value its CHECK refuses, fails his rebuild there. Red here first: move the new column beside (WORK_BESIDE)
    with open(os.path.join(FIXTURES, "copy_reader_3.0.27.json"), encoding="utf-8") as f:
        reader = json.load(f)
    store, _works = _rich(language)
    doc, _v, _d = store.export_snapshot()
    store.close()
    tables = doc["surasura_library"]["tables"]
    old = sqlite3.connect(":memory:")
    try:
        for sql in reader["tables"].values():
            old.execute(sql)
        for name in reader["copy_tables"]:
            if name not in tables:
                continue
            fields = [f for f in tables[name]["fields"] if not (name == "works" and f in reader["work_not_copied"])]
            columns = {r[1] for r in old.execute(f"PRAGMA table_info({name})")}
            assert set(fields) <= columns, (f"{name}: {sorted(set(fields) - columns)} — v3.0.27 has no such column; "
                                            "keep it out of the copy's rows (works: WORK_BESIDE)")
            cols = [tables[name]["fields"].index(f) for f in fields]
            extra = ["search_key"] if name == "works" else []
            old.executemany(f"INSERT INTO {name} ({', '.join(fields + extra)}) VALUES "
                            f"({', '.join('?' * (len(fields) + len(extra)))})",
                            [[r[c] for c in cols] + [""] * len(extra) for r in tables[name]["rows"]])
        assert old.execute("SELECT COUNT(*) FROM works").fetchone()[0] == len(tables["works"]["rows"]) >= 7
    finally:
        old.close()


def test_the_side_key_is_read_checked():
    # why: the copy is a file in his User Files — hand-edited, half-synced or from another tool; only its own columns
    # with plain values come back, a cover only whole and of a known source (and a column name never comes from it)
    lib = {ls.WORKS_BESIDE: {
        "1": {"cover_source": "bilibili", "cover_ref": BV, "cover_path": "cache:b.jpg", "cover_fetched_at": None,
              "cover_locked": 0},
        "2": {"cover_source": "bilibili", "cover_ref": BV},                                 # not whole
        "8": {"cover_source": "bilibili", "cover_locked": 0},                             # not whole either
        "3": {"cover_source": "nicovideo", "cover_ref": "sm9", "cover_path": None, "cover_fetched_at": None,
              "cover_locked": 0},                                                          # unknown source
        "4": {"title = 'x', cover_ref": "y", "title": "台北夜市一日游"},                     # never a column
        "x5": {"cover_source": "bilibili", "cover_ref": BV, "cover_path": None, "cover_fetched_at": None,
               "cover_locked": 0},                                                         # not an id
        "6": {"cover_source": "bilibili", "cover_ref": BV, "cover_path": None, "cover_fetched_at": None,
              "cover_locked": 2},                                                          # not a lock
        "7": "bilibili",
        "²": {"cover_source": "bilibili", "cover_ref": BV, "cover_path": None, "cover_fetched_at": None,
              "cover_locked": 0}}}                                                         # a digit int() refuses
    assert ls._works_beside(lib) == {1: lib[ls.WORKS_BESIDE]["1"]}
    assert ls._works_beside({}) == {} and ls._works_beside({ls.WORKS_BESIDE: ["1"]}) == {}


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_older_versions_failed_build_is_widened_before_the_covers_go_back(language):
    # why: v3.0.26 can't rebuild from a 3.0.27+ copy (`seen_before` in its rows): it leaves a store file with its own
    # tables (its CHECK) and a failure record. Back on this version the build goes into those tables: the CHECK is
    # widened first, or his bilibili covers would be dropped
    store, _works = _rich(language)
    want = _covers(store.conn)
    db = store.db_path
    store.close()
    data_dir, user_files_dir = roots(language)
    assert ls.maintain(language, data_dir, user_files_dir) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
    _gone(db)
    shutil.copyfile(os.path.join(FIXTURES, f"library_v2_3.0.26_{language}.db"), db)
    conn = sqlite3.connect(db, isolation_level=None)       # 3.0.26's tables, as its failed build leaves them
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name != 'sqlite_sequence'"
                                ).fetchall():
        conn.execute(f'DELETE FROM "{name}"')
    conn.execute("INSERT INTO meta (key, value) VALUES ('migration_failed', ?)",
                 (json.dumps({"at": "2026-12-12T00:00:00Z", "app_version": "3.0.26", "error": "OperationalError"}),))
    conn.close()
    assert ls._db_state(db) == "failed"
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    again = ls.open_store(language, data_dir, user_files_dir)
    assert ls.COVER_CHECK in ls._works_sql(again.conn) and _covers(again.conn) == want
    again.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_store_whose_check_was_never_widened_still_rebuilds_without_its_bilibili_covers(language):
    # why: an edit refused once (`cover_check_refused`) is never tried again; a rebuild into that store's tables must
    # still build — every other cover and every *Seen it before* mark — only the bilibili covers left out
    store, works = _rich(language)
    want = [r for r in _covers(store.conn)]
    db = store.db_path
    store.close()
    data_dir, user_files_dir = roots(language)
    assert ls.maintain(language, data_dir, user_files_dir) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
    _gone(db)
    shutil.copyfile(os.path.join(FIXTURES, f"library_v2_3.0.26_{language}.db"), db)
    conn = sqlite3.connect(db, isolation_level=None)
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name != 'sqlite_sequence'"
                                ).fetchall():
        conn.execute(f'DELETE FROM "{name}"')
    conn.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", [
        ("migration_failed", json.dumps({"at": "2026-12-12T00:00:00Z", "app_version": "3.0.26", "error": "x"})),
        (ls.COVER_CHECK_REFUSED, json.dumps({"at": "2026-12-12T00:00:00Z", "error": "refused"}))])
    conn.close()
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    again = ls.open_store(language, data_dir, user_files_dir)
    got = _covers(again.conn)
    assert ls.COVER_CHECK not in ls._works_sql(again.conn)
    assert [g[1] for g in got] == [w[1] for w in want], "every mark"
    assert [g for g in got if g[0] not in works[:2]] == [w for w in want if w[0] not in works[:2]]
    assert [g[2:] for g in got if g[0] in works[:2]] == [(None, None, None, None, 0)] * 2
    again.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_repair_from_the_copy_puts_the_bilibili_covers_back(language):
    # why: Repair builds the works from the copy when the damaged file can't give them: what came beside the rows
    # comes back with them
    store, _works = _rich(language)
    want = _covers(store.conn)
    db = store.db_path
    store.close()
    data_dir, user_files_dir = roots(language)
    assert ls.maintain(language, data_dir, user_files_dir) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
    _gone(db)
    assert ls.maintain(language, data_dir, user_files_dir, repair=True) == ls.EXIT_DONE
    again = ls.open_store(language, data_dir, user_files_dir)
    assert _covers(again.conn) == want
    again.close()
