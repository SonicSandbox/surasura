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


def _old_copy(backups, to_version, at, newer=(), from_version="3.0.29", name=None):
    """A whole copy as `keep` leaves one (its snapshot.json in the module's shape), dated `at`."""
    folder = backups / (name or f"before-{to_version}-{at}")
    (folder / "ja").mkdir(parents=True)
    (folder / "ja" / "IgnoreList.txt").write_bytes("ぼっち\r\nですわ\r\n".encode("utf-8"))
    (folder / snap.SNAPSHOT_NAME).write_text(json.dumps(
        {"from": from_version, "to": to_version, "channel": "beta", "at": at, "newer": [list(m) for m in newer],
         "files": [{"path": "ja/IgnoreList.txt", "kind": "file", "size": 20, "sha256": "x"}]}), encoding="utf-8")
    return folder


def test_the_newest_ten_copies_stay_and_the_one_before_a_format_change_is_never_removed(tmp_path, monkeypatch):
    """OPEN 63 (4), Sonic 2026-12-18: the newest 10 copies + the one kept before an update that moved a data format
    (the only copy in the older format: never removed); older ones go. A folder that isn't one of keep's own whole
    copies (the learner's, even one holding a copied snapshot.json; one without a readable snapshot.json) is never
    counted or touched."""
    backups = tmp_path / "Backups"
    monkeypatch.setattr(snap, "backups_dir", lambda: str(backups))
    monkeypatch.setattr(snap, "_sources", lambda languages=snap.LANGUAGES: [])
    old = [_old_copy(backups, f"3.0.{30 + i}", f"202611{10 + i:02d}-120000") for i in range(11)]   # (before today's)
    before_format = _old_copy(backups, "3.0.20", "20261101-120000", newer=[("library_store", 2, 3)])
    learners = backups / "before-the move (mine)"
    learners.mkdir()
    (learners / "notes.txt").write_text("宮沢賢治の本", encoding="utf-8")
    copied = _old_copy(backups, "3.0.25", "20261001-120000", name="my copy of 3.0.25")  # keep's shape, theirs
    unreadable = backups / "before-3.0.10-20261001-120000"
    unreadable.mkdir()
    (unreadable / snap.SNAPSHOT_NAME).write_text("{half", encoding="utf-8")
    made = snap.keep("3.0.40", "3.0.41", "beta")            # the 12th of keep's copies counted: two old ones go
    kept = sorted(os.listdir(backups))
    assert os.path.basename(made) in kept and len([n for n in kept if n.startswith("before-3.0.")]) == 12
    assert not old[0].exists() and not old[1].exists() and all(c.exists() for c in old[2:])
    assert before_format.exists() and learners.exists() and unreadable.exists() and copied.exists()
    assert not [n for n in kept if n.endswith(".part")]


def test_fewer_than_ten_copies_are_all_kept_and_a_copy_that_cant_be_moved_stays(tmp_path, monkeypatch):
    """Ten or fewer: nothing removed. A copy Windows won't rename (a file in it held open) stays as it is, whole, and
    the update goes on: prune never raises."""
    backups = tmp_path / "Backups"
    monkeypatch.setattr(snap, "backups_dir", lambda: str(backups))
    copies = [_old_copy(backups, f"3.0.{30 + i}", f"202612{10 + i:02d}-120000") for i in range(10)]
    assert snap.prune() == [] and all(c.exists() for c in copies)
    newest = _old_copy(backups, "3.0.41", "20261221-120000")
    rename = os.rename

    def held_open(src, dest):
        if os.path.basename(src) == copies[0].name:
            raise PermissionError(32, "The process cannot access the file because it is being used by another process")
        return rename(src, dest)
    monkeypatch.setattr(snap.os, "rename", held_open)
    assert snap.prune() == [] and copies[0].exists() and newest.exists()
    assert snap.prune(keep=9) == [copies[1].name] and copies[0].exists() and not copies[1].exists()


def test_only_the_newest_copy_before_each_format_move_is_held_and_the_one_just_made_never_goes(tmp_path, monkeypatch):
    """Review s3: three failed tries of one format-moving update (3.0.29 → 3.0.31, the store 2 → 3) each left a copy:
    only the newest of them is held past the ten; the others count as any copy. Another move (3.0.20's) keeps its own.
    A copy stamped in the future (a clock set back since) never makes `keep` remove the copy it just made; a copy
    whose stamp isn't keep's, or whose snapshot.json is a list, is never counted or touched."""
    backups = tmp_path / "Backups"
    monkeypatch.setattr(snap, "backups_dir", lambda: str(backups))
    monkeypatch.setattr(snap, "_sources", lambda languages=snap.LANGUAGES: [])
    move = [("library_store", 2, 3)]
    tries = [_old_copy(backups, "3.0.31", f"202610{10 + i:02d}-120000", newer=move) for i in range(3)]
    other_move = _old_copy(backups, "3.0.21", "20260901-120000", newer=move, from_version="3.0.20")
    future = [_old_copy(backups, f"3.1.{i}", f"209901{10 + i:02d}-120000") for i in range(10)]
    odd = _old_copy(backups, "3.0.5", "2026-12-18 09:00:00", name="before-3.0.5-odd")
    listed = backups / "before-3.0.6-20200101-000000"
    listed.mkdir()
    (listed / snap.SNAPSHOT_NAME).write_text("[]", encoding="utf-8")
    made = snap.keep("3.0.40", "3.0.41", "beta")
    assert os.path.isdir(made) and all(c.exists() for c in future)
    assert tries[2].exists() and not tries[1].exists() and not tries[0].exists()
    assert other_move.exists() and odd.exists() and listed.exists()


def test_a_record_that_cant_be_written_leaves_no_older_one_standing(tmp_path, monkeypatch):
    """Review s3: back.json for an earlier beta, then a record that fails (the disk full): no record at all — never the
    earlier one standing for this update — and no .tmp left beside it."""
    monkeypatch.setattr(snap, "back_path", lambda: str(tmp_path / "back.json"))
    assert snap.record("3.0.28", "3.0.29", "beta", "x")
    real_dump = json.dump

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(snap.json, "dump", full)
    assert snap.record("3.0.29", "3.0.30", "beta", "y") is False
    monkeypatch.setattr(snap.json, "dump", real_dump)
    assert snap.read_record() == {} and os.listdir(tmp_path) == []
