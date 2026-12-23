"""LEDGER-ASIDE: a damaged ledger is set aside, kept, and Connect starts again on a new one (`heal`, under Connect's
lock; before it, a damaged page stopped every start until the file was removed by hand).

- **Damage only** (`wrong`): SQLite's own check or its two damage codes, the token index's one rule
  (`token_index._damaged`). Busy, locked, a full disk, a disk error, a file held open: nothing is touched. Nor a newer
  Surasura's ledger, also one whose tables this SQLite can't read (it calls that *malformed* too: `_newer`).
- **The damaged file is never deleted nor written over:** it is read from a copy, the new ledger is built whole beside
  it (`<ledger>.new`), and only then is it moved to `<connect>/.trash` (`path_utils.backup_to_trash`, never purged),
  its `-wal` / `-shm` after it. A kill before that move changes nothing; after it, whoever opens the ledger next
  (`Ledger`, the window's too) puts the new one in (`finish`): no empty ledger is ever made in between.
- **What can still be read is carried over**, a table at a time, whole or not at all (`PRAGMA integrity_check(<table>)`):
  a table with one bad page is lost, never half read; a bad page of an index loses nothing (made again).
- **Never a second card.** The new ledger looks as one does after a kill, so the runner's own rules hold: a job a batch
  of which may have reached Anki is read back by its tag before anything is sent (`runner._read_back`). With the jobs
  themselves lost nothing is queued from memory: the top 20's episodes with no cards go on a gap's card
  (`inbox.consume`, `Ledger.jobs_lost`), an ask made before the damage is used up (`asks_from`), and a word Connect
  carded is known by the store (`made_words`) and Anki. A swap makes a new card beside its old one by design, so an ask
  from before the damage first looks in Anki for the card it may have made (`swap._made_before`).
"""
import json
import logging
import os
import re
import shutil
import sqlite3
import time

from app.connect import ledger as book

log = logging.getLogger("surasura-cli")
KIND = "ledger-aside"                   # its *Needs you* line
NEW = ".new"                            # the new ledger, whole, until it takes the old one's place
READ = ".read"                          # the copy the damaged one is read from (this module's own, removed after)
CORE = ("meta", "jobs")                 # the jobs, and the name their tags in Anki carry (`uid`): both, or neither
HISTORY = ("batches", "outcomes")       # what each job sent and made: both, or neither
# The tables that name no job: kept even when the jobs are lost
ALONE = ("swaps", "chosen_lines", "homes", "shelf", "rewrites", "deleted", "tidies")
READ_AT = {}                            # {language: when this run's last look at the inbox began}: later asks are unread
HELD_S = 5.0                            # a reader (the window's look) is waited out this long
# PROVISIONAL words
SAY = "Connect's own records were damaged, so it started new ones. Your cards and your library are safe."
SAY_UNDO = "Undo for cards made before today is gone."
SAY_SWAPS = "A swap that was still waiting has to be pressed again."
_VALUE = re.compile(r"\bvalue in\b|constraint failed")      # a row's content by the check's lights, never a damaged page

_GARBLED = re.compile(r"no such table|decode to UTF-8", re.I)   # a table whose own line, or whose text, can't be read


def damaged(error):
    from app.token_index import _damaged
    return isinstance(error, sqlite3.Error) and _damaged(error)


def _check(conn, pragma):
    return [r[0] for r in conn.execute(f"PRAGMA {pragma}") if r[0] != "ok" and not _VALUE.search(str(r[0]))]


def _reader(path):
    from pathlib import Path
    return sqlite3.connect(Path(os.path.abspath(path)).as_uri() + "?mode=ro", uri=True, timeout=5.0)


def wrong(path=None, full=False):
    """What SQLite finds damaged in the ledger (text), or None: whole, none there, or it can't be told now. `full`: its
    indexes against their rows too."""
    path = path or book.path()
    if not os.path.isfile(path) or not os.path.getsize(path):
        return None
    conn = None
    try:
        conn = _reader(path)
        found = _check(conn, "integrity_check" if full else "quick_check")
    except sqlite3.Error as e:
        return str(e) if damaged(e) else None
    finally:
        if conn is not None:
            conn.close()
    return found[0] if found else None


def last_write(path=None):
    """When the ledger was last written (its file's or its `-wal`'s time; an empty `-wal` is only somebody's look), or
    None. An ask made later was never read by it. Taken before the ledger is opened: closing it may write it."""
    times = []
    for p in (path or book.path(),) + tuple((path or book.path()) + s for s in ("-wal", "-journal")):
        try:
            if os.path.getsize(p):
                times.append(os.path.getmtime(p))
        except OSError:
            pass
    return max(times, default=None)


def heal(languages, full=False, path=None, written=None):
    """The ledger looked at and, when it is damaged, set aside with a new one in its place -> {"why", "lost", "kept"},
    or None (nothing wrong, or it can't be told). Under Connect's lock, no connection of this process open. `written`:
    its `last_write` before this start opened it. Raises TooNew (a newer Surasura's: left alone), OSError /
    sqlite3.Error when it can't be done now: the damaged file is then where it was, or in the trash with the new one
    ready beside its place."""
    path = path or book.path()
    finish(path)
    if os.path.exists(path):
        _remove(path + NEW)             # (built before a kill, the damaged one never moved: built again, or not needed)
    why = wrong(path, full)
    if why is None:
        return None
    log.warning("Connect's ledger is damaged (%s): it is set aside", why)
    written = written or last_write(path) or time.time()
    from app.path_utils import backup_to_trash
    copy, kept = path + READ, None

    def move():
        os.rename(path, path)           # refused while another program holds it open (Windows): waited out before the last look
        return backup_to_trash(path, move=True) if _stamp(path) == before else None
    try:
        for _try in range(3):
            before = _stamp(path)
            _remove(copy)                           # (a kill's leftover)
            for p in _files(path):
                shutil.copyfile(p, copy + p[len(path):])
            tables, seen = _read_out(copy)
            lost = _build(path + NEW, tables, seen, languages, written)
            _remove(copy)                           # (before the move: after it no later start would look for it)
            kept = _held(move)                      # held open elsewhere: raises, nothing moved
            if kept:
                break                               # (else the window wrote in it meanwhile, a press: read again)
        else:
            raise OSError("Connect's ledger is in use: it is set aside at the next start")
    finally:
        _remove(copy)
    finish(path)
    log.warning("Connect's ledger: a new one started; kept as %s; lost: %s", kept, ", ".join(lost) or "nothing")
    return {"why": why, "lost": lost, "kept": kept}


def finish(path):
    """The damaged ledger is in the trash and the new one, whole, waits beside its place: what is left of the old one
    moved after it (its `-wal` beside another ledger would be written into that one), the new one put in. By `heal`, or
    after a kill in between by whoever opens the ledger next; two at once: either one's."""
    from app.path_utils import backup_to_trash

    def put_in():
        while os.path.exists(path + NEW) and not os.path.exists(path):
            try:
                for p in _files(path):
                    if p != path:                   # (the other one put it in this moment: the new ledger)
                        backup_to_trash(p, move=True)
                os.rename(path + NEW, path)
            except (FileNotFoundError, FileExistsError):
                pass                                # the other one was quicker: looked at again
    _held(put_in)


def _files(path):
    return [p for p in (path, path + "-wal", path + "-journal", path + "-shm") if os.path.isfile(p)]


def _stamp(path):
    return [(p, os.stat(p).st_size, os.stat(p).st_mtime_ns) for p in _files(path)
            if not p.endswith("-shm") and os.path.getsize(p)]


def _remove(path):
    for p in _files(path):
        os.remove(p)


def _newer(conn):
    """A ledger's schema when a newer Surasura wrote it, else None. Read past a table this SQLite can't parse, which it
    calls a damaged schema too."""
    try:
        conn.execute("PRAGMA writable_schema=ON")
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
    except sqlite3.Error as e:
        if damaged(e) or "no such" in str(e):
            return None
        raise
    return row[0] if row and str(row[0]).isdigit() and int(row[0]) > book.SCHEMA else None


def _read_out(copy):
    """{table: (columns, rows, its sql)} of every table that is whole in `copy` (written here: this module's own), and
    the names of all of them (None: not even those can be read)."""
    conn = sqlite3.connect(copy)
    try:
        newer = _newer(conn)
        if newer:
            raise book.TooNew(newer)
        try:            # the indexes are made again: a bad page of one is no loss
            conn.execute("DELETE FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")
            conn.commit()
        except sqlite3.Error as e:
            if not damaged(e) and "may not be modified" not in str(e):     # (a SQLite built to refuse it: kept)
                raise                   # (the disk's trouble, not the file's: nothing is set aside)
    finally:
        conn.close()
    out, seen = {}, None
    conn = sqlite3.connect(copy)
    try:
        conn.execute("PRAGMA writable_schema=ON")       # one table's own line damaged: the others are read all the same
        names = conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite!_%' "
                             "ESCAPE '!'").fetchall()
        seen = {name for name, _sql in names}
        for name, sql in names:
            try:
                if not _check(conn, f"integrity_check(\"{name}\")"):
                    cur = conn.execute(f'SELECT * FROM "{name}"')
                    out[name] = ([d[0] for d in cur.description], cur.fetchall(), sql)
            except sqlite3.Error as e:
                if not damaged(e) and not _GARBLED.search(str(e)):
                    raise
    except sqlite3.Error as e:
        if not damaged(e):
            raise
    finally:
        conn.close()
    return out, seen


def _build(new, tables, seen, languages, written):
    """The new ledger at `new`, whole (built as `<new>.part`, then renamed) -> the tables lost."""
    from app.connect import deleted, shelf, swap, tidy
    part = new + ".part"
    _remove(part)                       # (a build a kill cut short)
    core = all(t in tables for t in CORE)
    history = core and all(t in tables for t in HISTORY)
    carry = {t: None for t in tables if (core or t in ALONE) and (history or t not in HISTORY)}
    with book.Ledger(part) as ledger:
        for made in (swap, shelf, tidy, deleted):
            made.ensure(ledger)
        conn = ledger.conn
        with ledger.transaction():
            conn.execute("DROP TRIGGER reason_since_new")       # each wait keeps its *since*; made again at the next open
            have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            for name in carry:
                columns, rows, sql = tables[name]
                if name not in have:
                    conn.execute(sql)
                now = {r[1] for r in conn.execute(f'PRAGMA table_info("{name}")')}
                at = [n for n, c in enumerate(columns) if c in now]
                conn.execute(f'DELETE FROM "{name}"')
                conn.executemany('INSERT OR IGNORE INTO "{}" ({}) VALUES ({})'.format(
                    name, ", ".join(f'"{columns[n]}"' for n in at), ", ".join("?" * len(at))),
                    [[row[n] for n in at] for row in rows])
            for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE "
                                        "'%AUTOINCREMENT%'").fetchall():
                if name not in carry:       # an id is never used twice: the window keeps its answers by them (`gap:<id>`)
                    conn.execute("DELETE FROM sqlite_sequence WHERE name = ?", (name,))
                    conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, int(time.time())))
            if core and not history:
                _read_back_all(conn)
            if "listed" not in carry:   # no list looked at yet: the next look records it (else every word would be new)
                conn.execute("DELETE FROM meta WHERE key LIKE 'listed:%'")
            if core and "swaps" not in carry:       # (one that may have reached Anki runs on: its card is found by its tag)
                conn.execute(f"UPDATE jobs SET state = 'dropped', resume = NULL, reason = 'its swap was lost' WHERE kind = ? "
                             f"AND attempt = 0 AND state IN ({','.join('?' * len(book.OPEN))})", (book.SWAP,) + book.OPEN)
            if not core:
                conn.execute("UPDATE swaps SET state = CASE state WHEN ? THEN ? ELSE state END, job_id = NULL",
                             (swap.QUEUED, swap.ASKED))
                for lang in languages:
                    last = READ_AT.get(lang, written)
                    at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(last)) + ".%06dZ" % int((last % 1) * 1e6)
                    ledger.set_asks_from(lang, at)      # an ask made since can't have been read; an older one may be used up
                    conn.execute("INSERT INTO meta (key, value) VALUES (?, '1')", (book.JOBS_LOST + lang,))
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (book.ASIDE_AT, json.dumps(book._now())))
            lost = sorted(t for t in seen if t not in carry) if seen is not None else ["everything"]
            if seen is None or lost:
                say = [SAY]
                if not history or {"undos", "tidies"} & set(lost):
                    say.append(SAY_UNDO)
                if seen is None or "swaps" in lost:
                    say.append(SAY_SWAPS)
                for lang in languages:
                    ledger.need(lang, KIND, " ".join(say))
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")     # all of it in the one file that is renamed (a full disk: raised)
    os.replace(part, new)
    return lost


def _read_back_all(conn):
    """What each job sent and made is lost: a job a batch of which may have reached Anki is left as a kill leaves it —
    its batch `running`, so its cards are found by its tag before anything is sent (`runner._read_back`). The open ones,
    and a swap's ended one its swap hasn't recorded yet (`swap._finish` would read it as *no card* and make another)."""
    marks = ",".join("?" * len(book.OPEN))
    for job, attempt, state in conn.execute(
            f"SELECT id, attempt, state FROM jobs WHERE attempt > 0 AND picked IS NOT NULL AND (state IN ({marks}) OR id IN "
            "(SELECT job_id FROM swaps WHERE state = 'queued'))", book.OPEN).fetchall():
        conn.execute("INSERT INTO batches (job_id, attempt, run_dir, state, started_at) VALUES (?, ?, '', 'running', ?)",
                     (job, attempt, book._now()))
        if state == "waiting":
            conn.execute("UPDATE jobs SET resume = 'mining' WHERE id = ?", (job,))
        else:
            conn.execute("UPDATE jobs SET state = 'mining', resume = NULL, reason = NULL, progress = NULL WHERE id = ?",
                         (job,))


def _held(do):
    until = time.monotonic() + HELD_S
    while True:
        try:
            return do()
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.05)
