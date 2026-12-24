"""The harness's own word on a malformed database (`tests/conftest.py`, `damaged_databases`; tests/FLAKES.md): once a
library's store read as malformed on GitHub and its file went with the runner, so nobody could say whether the file was
damaged or one read of it. What a wrong answer here would cost: the next sighting explained by nothing again."""
import sqlite3

from tests import conftest


def _store(path):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, title TEXT)")
    conn.executemany("INSERT INTO items (title) VALUES (?)", [("第%d話 文化祭" % n,) for n in range(2000)])
    conn.commit()
    conn.close()


def test_a_damaged_database_is_told_from_a_whole_one_and_neither_is_touched(tmp_path):
    whole, damaged = tmp_path / "index" / "library_ja.db", tmp_path / "index" / "library_zh.db"
    whole.parent.mkdir()
    _store(whole)
    _store(damaged)
    data = bytearray(damaged.read_bytes())
    data[2 * 4096:2 * 4096 + 64] = bytes(64)                    # one page of its rows gone
    damaged.write_bytes(data)
    before = whole.read_bytes(), damaged.read_bytes()
    said = conftest.damaged_databases(str(tmp_path))
    first, second = said.split("library_ja.db")[1].split("library_zh.db")
    assert "integrity_check ['ok']" in first, said
    assert "integrity_check" in second and "['ok']" not in second, said
    assert (whole.read_bytes(), damaged.read_bytes()) == before
    assert conftest.damaged_databases(str(tmp_path / "nothing")).startswith("threads")


def test_words_written_into_a_databases_log_are_shown_though_a_copy_reads_as_whole(tmp_path):
    """The sightings' own damage: Tcl's words over a frame of the -wal (tests/quiet_windows.py). A copy's check says ok."""
    path = tmp_path / "library_ja.db"
    _store(path)
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        for title in ("夏祭り", "修学旅行", "卒業式"):
            conn.execute("INSERT INTO items (title) VALUES (?)", (title,))
        assert "each this log's" in conftest.damaged_databases(str(tmp_path))
        with open(str(path) + "-wal", "r+b") as f:
            f.seek(32 + 4120)                                   # the second frame
            f.write(b'invalid command name "1220591132736check_queue"')
        said = conftest.damaged_databases(str(tmp_path))
    finally:
        conn.close()
    assert "integrity_check ['ok']" in said, said
    assert "frame 2 isn't this log's" in said and "check_queue" in said, said
