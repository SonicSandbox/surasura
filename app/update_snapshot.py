"""What a 🧪 beta or 🔥 preview update keeps first, and the way back (BETA-CHANNEL).

The program side of ↩ Back is the updater's (`updater.previous_version` / `prepare_go_back`: the version before is kept
whole in `update\\previous\\`, W12-5). This module keeps the data side, which the updater never touches (its own rule):

- `keep(...)`, at the hand-over (`services.updates._hand_over`, the library's maintenance locks held, every child
  held, so nothing writes the stores): a snapshot in the library folder's `Backups\\before-<to>-<stamp>\\` (the
  PARTS table's `library` Backups: the app's purges never reach it; `prune` below keeps its own copies in bound) —
  settings.json, each language's word lists (KnownWord.json,
  GraduatedList.txt, IgnoreList.txt) and the library's copy (master_manifest.json), each copied, flushed and checked
  byte for byte (`backup_to_trash`'s way), each language's library store by SQLite's backup (`_backup_db`'s way: a
  plain copy of a .db can miss committed rows) then `PRAGMA integrity_check`; `snapshot.json` last, naming every file
  with its size and sha256. Made under a `.part` name and renamed once whole; any failure removes it and raises
  OSError, and the update stops (nothing changed). Then `prune`: the newest `KEEP` copies stay, and the newest copy
  kept before each update that moved a data format (its `from` + `newer`: the only way back to the older format; a
  failed try of the same update made more of them: those count as any other); older ones go (Sonic, 2026-12-18,
  OPEN 63 (4)). Only this module's own whole copies are counted or removed, and never the one just made.
- `record(...)` / `back_version(...)`: `update\\back.json` (the update folder: per install) — {from, to, channel,
  snapshot, newer, at}. ↩ Back is offered by the version that record brought (`to` is this version), while the
  version kept is its `from` and the update moved no **data** format (`newer`: `data_formats.moved`; ↩ Back would
  leave an older Surasura before a library it can only read — PROVISIONAL, the spec's open question 3).

↩ Back puts back the program only: what was done on the beta (words, cards, moves) stays. The snapshot is a safety
copy, never put back by itself (PROVISIONAL, the spec's open question 2). Anki is never copied: its cards are the learner's."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time

from app import path_utils

BACK_NAME = "back.json"
SNAPSHOT_NAME = "snapshot.json"
WORD_FILES = ("KnownWord.json", "GraduatedList.txt", "IgnoreList.txt", "master_manifest.json")
LANGUAGES = ("ja", "zh")
TEST_CHANNELS = ("beta", "preview")
KEEP = 10                  # the newest copies kept (+ the newest one before each data format move): OPEN 63 (4)
STAMP_RE = re.compile(r"\d{8}-\d{6}")      # `keep`'s own `at`: a copy with any other is never counted


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_checked(src, dest):
    """`src` to `dest`, flushed, then read back: the same bytes as `src` read again, else OSError."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copyfile(src, dest)
    with open(dest, "rb+") as f:
        os.fsync(f.fileno())
    if _sha256(src) != _sha256(dest):
        raise OSError(f"the copy of {os.path.basename(src)} did not match it")


def _copy_store(db_path, dest):
    """A library store by SQLite's backup, then its integrity checked: anything but "ok" is an OSError."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    source = sqlite3.connect(db_path, timeout=30)
    try:
        target = sqlite3.connect(dest)
        try:
            source.backup(target)
            rows = _integrity(target)
        finally:
            target.close()
    finally:
        source.close()
    if rows != ["ok"]:
        raise OSError(f"the copy of {os.path.basename(db_path)} isn't whole: {rows[:3]}")


def _integrity(conn):
    return [r[0] for r in conn.execute("PRAGMA integrity_check").fetchall()]


def _sources(languages=LANGUAGES):
    """(name inside the snapshot, the file now, kind) for what is kept: kind "file" or "store"; only what exists."""
    out = []
    settings = path_utils.get_settings_path()
    if os.path.isfile(settings):
        out.append(("settings.json", settings, "file"))
    for language in languages:
        user_files = path_utils.get_user_files_path(language)
        for name in WORD_FILES:
            path = os.path.join(user_files, name)
            if os.path.isfile(path):
                out.append((f"{language}/{name}", path, "file"))
        try:
            from app import library_store
            db = library_store.library_db_path(language, path_utils.get_data_path(language))
        except Exception:
            continue                                   # no store in this build: nothing of it to keep
        if os.path.isfile(db):
            out.append((f"{language}/{os.path.basename(db)}", db, "store"))
            watch = library_store.watch_log_path(language, path_utils.get_data_path(language))
            if os.path.isfile(watch):
                out.append((f"{language}/{os.path.basename(watch)}", watch, "store"))
    return out


def backups_dir():
    return os.path.join(path_utils.get_user_data_path(), path_utils.BACKUPS)


def keep(from_version, to_version, channel, newer=(), languages=LANGUAGES):
    """The snapshot before `from_version` → `to_version` (a `channel` update) -> its folder. OSError when any part of
    it can't be made whole (nothing is left behind, half made)."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"before-{to_version}-{stamp}"
    final = os.path.join(backups_dir(), name)
    n = 1
    while os.path.exists(final):
        final = os.path.join(backups_dir(), f"{name}-{n}")
        n += 1
    part = final + ".part"
    _clear_parts()
    try:
        os.makedirs(part)
        files = []
        for rel, src, kind in _sources(languages):
            dest = os.path.join(part, *rel.split("/"))
            if kind == "store":
                _copy_store(src, dest)
            else:
                _copy_checked(src, dest)
            files.append({"path": rel, "kind": kind, "size": os.path.getsize(dest), "sha256": _sha256(dest)})
        record = {"from": from_version, "to": to_version, "channel": channel, "at": stamp,
                  "newer": [list(m) for m in newer], "files": files}
        with open(os.path.join(part, SNAPSHOT_NAME), "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.rename(part, final)
    except BaseException as e:
        shutil.rmtree(part, ignore_errors=True)
        if isinstance(e, OSError):
            raise
        if isinstance(e, Exception):
            raise OSError(f"{type(e).__name__}: {e}") from e
        raise
    path_utils.write_app_log(f"update: kept a copy of your library before v{to_version} ({len(files)} files): {final}")
    prune(made=os.path.basename(final))
    return final


def _whole_copies():
    """[(at, name, before_format)] for this module's own whole copies in Backups (a `before-*` folder whose
    snapshot.json reads as one `keep` wrote, its `at` keep's stamp); anything else there is never counted.
    `before_format`: the format move it was kept before (its `from` and `newer`), else None."""
    out = []
    try:
        names = os.listdir(backups_dir())
    except OSError:
        return out
    for name in names:
        if not name.startswith("before-") or name.endswith(".part"):
            continue
        try:
            with open(os.path.join(backups_dir(), name, SNAPSHOT_NAME), "r", encoding="utf-8") as f:
                rec = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or not isinstance(rec.get("files"), list) or not isinstance(rec.get("at"), str) \
                or not STAMP_RE.fullmatch(rec["at"]):
            continue
        move = json.dumps([rec.get("from"), rec.get("newer")], sort_keys=True) if rec.get("newer") else None
        out.append((rec["at"], name, move))
    return out


def prune(keep=KEEP, made=None):
    """The copies past the newest `keep` removed, except the newest one kept before each data format move (never
    that one) and `made` (the copy just made: a clock set back never takes it). A copy is renamed to a `.part`
    first, so one half removed is never taken for whole (`_clear_parts` finishes it at the next keep). Never raises:
    -> the names removed whole."""
    gone = []
    try:
        copies = sorted(_whole_copies(), key=lambda c: (c[0], c[1]), reverse=True)   # the newest first (stamp, name)
        moves = set()
        for n, (_at, name, move) in enumerate(copies):
            first_of_move = move is not None and move not in moves
            if move is not None:
                moves.add(move)
            if n < keep or first_of_move or name == made:
                continue
            path = os.path.join(backups_dir(), name)
            try:
                os.rename(path, path + ".part")
            except OSError:
                continue
            shutil.rmtree(path + ".part", ignore_errors=True)
            if not os.path.exists(path + ".part"):
                gone.append(name)
        if gone:
            path_utils.write_app_log(f"update: older copies of your library removed (the newest {keep} kept): "
                                     f"{', '.join(sorted(gone))}")
    except Exception as e:
        path_utils.write_app_log(f"update: older copies couldn't be tidied ({type(e).__name__}: {e})")
    return gone


def _clear_parts():
    """A copy a killed or powered-off `keep` left half made (`before-*.part`): only ever this module's, removed."""
    try:
        names = os.listdir(backups_dir())
    except OSError:
        return
    for name in names:
        if name.startswith("before-") and name.endswith(".part"):
            shutil.rmtree(os.path.join(backups_dir(), name), ignore_errors=True)


def forget():
    """The way back's record removed (a stable update or ↩ Back hands over: the record names another update). Never
    raises."""
    try:
        os.remove(back_path())
    except OSError:
        pass


def back_path():
    from app import updater
    return os.path.join(updater.update_dir(), BACK_NAME)


def record(from_version, to_version, channel, snapshot, newer=()):
    """`update\\back.json` for the version `to_version` will be (written atomically). Never raises: -> True / False."""
    try:
        path = back_path()
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"from": from_version, "to": to_version, "channel": channel, "snapshot": snapshot,
                       "newer": [list(m) for m in newer], "at": time.strftime("%Y-%m-%d %H:%M:%S")},
                      f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception as e:
        path_utils.write_app_log(f"update: couldn't keep the way back's record ({type(e).__name__}: {e})")
        try:
            os.remove(tmp)
        except (OSError, NameError):
            pass
        forget()                                      # (an older record never stands for this update's)
        return False


def read_record():
    try:
        with open(back_path(), "r", encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def back_version(current, previous):
    """The version ↩ Back goes to, or "": the record names `current` as the version it brought and `previous` (the
    updater's kept version) as the one before, and its update moved no data format."""
    rec = read_record()
    if not previous or rec.get("to") != current or rec.get("from") != previous or rec.get("newer"):
        return ""
    if rec.get("channel") not in TEST_CHANNELS:
        return ""
    return previous
