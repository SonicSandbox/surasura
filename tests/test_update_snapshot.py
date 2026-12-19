"""BETA-CHANNEL: what a 🧪 beta / 🔥 preview update keeps before it hands over (`app/update_snapshot.py`) and when
↩ Back is offered. Under the test root (conftest's `_isolate_user_data_root`): a library with real Japanese and
Chinese word lists and a WAL-mode library store holding committed rows the -wal file still carries — the case a plain
copy of the .db misses (K6)."""
import json
import os
import shutil
import sqlite3

import pytest

from app import library_store
from app import path_utils
from app import update_snapshot as snap
from app import updater

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources")
TITLES = {"ja": ["夏目漱石 坊っちゃん", "宮沢賢治 銀河鉄道の夜"], "zh": ["三体 第一章", "西游记 第一回"]}


def _store(language):
    """A WAL-mode store at the language's real place, its rows committed but still in the -wal (no checkpoint)."""
    db = library_store.library_db_path(language, path_utils.get_data_path(language))
    os.makedirs(os.path.dirname(db), exist_ok=True)
    conn = sqlite3.connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("CREATE TABLE items (title TEXT)")
    conn.executemany("INSERT INTO items VALUES (?)", [(t,) for t in TITLES[language]])
    conn.commit()
    return db, conn                                     # held open: the -wal stays, as the window's own connection


@pytest.fixture
def library():
    """settings.json, both languages' word lists (real ones) and stores — the stores' connections closed after."""
    with open(path_utils.get_settings_path(), "w", encoding="utf-8") as f:
        json.dump({"update_test_versions": True, "language": "ja"}, f, ensure_ascii=False)
    conns = []
    for language in ("ja", "zh"):
        user_files = path_utils.get_user_files_path(language)
        os.makedirs(user_files, exist_ok=True)
        src = os.path.join(RES, language, "KnownWord.json")
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(user_files, "KnownWord.json"))
        else:
            with open(os.path.join(user_files, "KnownWord.json"), "w", encoding="utf-8") as f:
                json.dump({"吃": 1, "我们": 1}, f, ensure_ascii=False)
        # The Ignore list in CRLF, as Notepad saves it: kept byte for byte, never re-encoded
        with open(os.path.join(user_files, "IgnoreList.txt"), "wb") as f:
            f.write("ぼっち\r\nですわ\r\n".encode("utf-8") if language == "ja" else "的\r\n了\r\n".encode("utf-8"))
        conns.append(_store(language)[1])
    yield
    for c in conns:
        c.close()


def test_keep_copies_every_part_byte_for_byte_and_the_stores_whole(library):
    folder = snap.keep("3.0.29", "3.0.30", "beta")
    assert os.path.basename(folder).startswith("before-3.0.30-") and os.path.dirname(folder) == snap.backups_dir()
    record = json.load(open(os.path.join(folder, snap.SNAPSHOT_NAME), encoding="utf-8"))
    names = {f["path"] for f in record["files"]}
    db = os.path.basename(library_store.library_db_path("ja", path_utils.get_data_path("ja")))
    assert {"settings.json", "ja/KnownWord.json", "ja/IgnoreList.txt", "zh/KnownWord.json", f"ja/{db}"} <= names
    # The word lists: the very bytes (CRLF kept)
    ignore = os.path.join(path_utils.get_user_files_path("ja"), "IgnoreList.txt")
    assert open(os.path.join(folder, "ja", "IgnoreList.txt"), "rb").read() == open(ignore, "rb").read()
    # The store: every committed row, though they were still in the -wal (a plain copy of the .db would miss them)
    for language in ("ja", "zh"):
        name = os.path.basename(library_store.library_db_path(language, path_utils.get_data_path(language)))
        copy = sqlite3.connect(os.path.join(folder, language, name))
        assert [r[0] for r in copy.execute("SELECT title FROM items")] == TITLES[language]
        copy.close()
    assert record["from"] == "3.0.29" and record["to"] == "3.0.30" and record["channel"] == "beta"
    assert not [n for n in os.listdir(snap.backups_dir()) if n.endswith(".part")]


def test_an_empty_library_keeps_an_empty_snapshot_and_never_fails():
    # A first install with nothing yet: the update still goes on, the record says so.
    folder = snap.keep("3.0.29", "3.0.30", "beta")
    record = json.load(open(os.path.join(folder, snap.SNAPSHOT_NAME), encoding="utf-8"))
    assert record["files"] == [] or {f["path"] for f in record["files"]} <= {"settings.json"}


def test_a_copy_that_fails_leaves_nothing_half_made_and_raises(library, monkeypatch):
    calls = []

    def broken(src, dest):
        calls.append(src)
        if len(calls) == 2:
            raise OSError("the disk is full")
        shutil.copyfile(src, dest)
    monkeypatch.setattr(snap, "_copy_checked", broken)
    with pytest.raises(OSError, match="disk is full"):
        snap.keep("3.0.29", "3.0.30", "beta")
    assert not os.path.isdir(snap.backups_dir()) or os.listdir(snap.backups_dir()) == []


def test_a_damaged_store_copy_is_refused(library, monkeypatch):
    # The copy's integrity_check says anything but "ok": refused, nothing kept half made.
    monkeypatch.setattr(snap, "_integrity", lambda conn: ["row 3 missing from index items_title"])
    with pytest.raises(OSError, match="isn't whole"):
        snap.keep("3.0.29", "3.0.30", "beta")
    assert os.listdir(snap.backups_dir()) == []


def test_two_snapshots_in_one_second_never_share_a_folder(library):
    a = snap.keep("3.0.29", "3.0.30", "beta")
    b = snap.keep("3.0.29", "3.0.30", "beta")
    assert a != b and os.path.isdir(a) and os.path.isdir(b)


def _kept(version):
    """The updater's kept version (update\\previous\\<version>\\Surasura.exe)."""
    folder = os.path.join(updater.previous_root(), version)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, updater.EXE_NAME), "wb").write(b"MZ")


def test_back_is_offered_only_by_the_version_the_record_brought_and_to_the_one_kept():
    assert snap.back_version("3.0.30", "3.0.29") == ""                  # no record: a stable update, or none
    assert snap.record("3.0.29", "3.0.30", "beta", "x")
    assert snap.back_version("3.0.30", "3.0.29") == "3.0.29"
    assert snap.back_version("3.0.31", "3.0.29") == ""                  # a later update since: its own record
    assert snap.back_version("3.0.30", "3.0.28") == ""                  # the kept one isn't the one before
    assert snap.back_version("3.0.30", None) == ""                      # nothing kept to go back to
    snap.record("3.0.29", "3.0.30", "stable", "x")
    assert snap.back_version("3.0.30", "3.0.29") == ""                  # a stable update: no ↩ door (testers' only)
    snap.record("3.0.29.1", "3.0.29.2", "preview", "x")
    assert snap.back_version("3.0.29.2", "3.0.29.1") == "3.0.29.1"


def test_back_is_not_offered_after_an_update_that_moved_a_data_format():
    snap.record("3.0.30", "3.0.31", "beta", "x", newer=[("library_store", 2, 3)])
    assert snap.back_version("3.0.31", "3.0.30") == ""


def test_a_damaged_record_is_no_record():
    os.makedirs(os.path.dirname(snap.back_path()), exist_ok=True)
    open(snap.back_path(), "w", encoding="utf-8").write("{half")
    assert snap.read_record() == {} and snap.back_version("3.0.30", "3.0.29") == ""


def test_a_half_made_copy_left_by_a_killed_keep_is_cleared_and_forget_drops_the_record(tmp_path, monkeypatch):
    """A `.part` copy from a keep that never finished (the PC lost power) is removed by the next keep, never left in
    Backups for good; `forget` (a stable update, ↩ Back) removes the way back's record and never raises."""
    from app import update_snapshot as snap
    monkeypatch.setattr(snap, "backups_dir", lambda: str(tmp_path / "Backups"))
    monkeypatch.setattr(snap, "_sources", lambda languages=snap.LANGUAGES: [])
    left = tmp_path / "Backups" / "before-3.0.30-20261218-010101.part"
    left.mkdir(parents=True)
    (left / "settings.json").write_text("{}", encoding="utf-8")
    keep_mine = tmp_path / "Backups" / "my own.part"
    keep_mine.mkdir()
    made = snap.keep("3.0.29", "3.0.31", "beta")
    assert os.path.isdir(made) and not left.exists() and keep_mine.exists()
    monkeypatch.setattr(snap, "back_path", lambda: str(tmp_path / "back.json"))
    assert snap.record("3.0.29", "3.0.31", "beta", made)
    snap.forget()
    snap.forget()
    assert snap.read_record() == {}
