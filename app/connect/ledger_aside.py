"""LEDGER-ASIDE: a damaged ledger is set aside, kept, and Connect starts again on a new one (`heal`, under Connect's
lock; before it, a damaged page stopped every start until the file was removed by hand).

- **Damage only** (`wrong`): SQLite's own check or its two damage codes, the token index's one rule
  (`token_index._damaged`). Busy, locked, a full disk, a disk error, a file held open: nothing is touched.
- **The damaged file is never deleted nor written over:** a byte-checked copy of it and its `-wal` / `-shm`
  (`path_utils.backup_to_trash`: `<connect>/.trash`, never purged), then the files themselves moved there too.
- **What can still be read is carried over**, a table at a time, whole or not at all (`PRAGMA integrity_check(<table>)`):
  a table with one bad page is lost, never half read.
- **Never a second card.** The new ledger looks as one does after a kill, so the runner's own rules hold: a job a batch
  of which may have reached Anki is read back by its tag before anything is sent (`runner._read_back`). With the jobs
  themselves lost nothing is queued from memory: the top 20's episodes with no cards go on a gap's card
  (`inbox.consume`, `Ledger.jobs_lost`), an ask made before the damage is used up (`asks_from`), and a word Connect
  carded is known by the store (`made_words`) and Anki. A swap makes a new card beside its old one by design, so an ask
  from before the damage first looks in Anki for the card it may have made (`swap._made_before`).
- **Whole or absent:** the new ledger is built under another name and renamed; a kill between the two renames is
  finished by the next start (`_finish_half`).
"""
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import time

from app.connect import ledger as book

log = logging.getLogger("surasura-cli")
KIND = "ledger-aside"                   # its *Needs you* line
NEW = ".new"                            # the new ledger, whole, until it takes the old one's place
CORE = ("meta", "jobs")                 # the jobs, and the name their tags in Anki carry (`uid`): both, or neither
HISTORY = ("batches", "outcomes")       # what each job sent and made: both, or neither
# The tables that name no job: kept even when the jobs are lost
ALONE = ("swaps", "chosen_lines", "homes", "shelf", "rewrites", "deleted", "tidies")
HELD_S = 5.0                            # a reader (the window's look) is waited out this long
# PROVISIONAL words
SAY = "Connect's own records were damaged, so it started new ones. Your cards and your library are safe."
SAY_UNDO = "Undo for cards made before today is gone."
SAY_SWAPS = "A swap that was still waiting has to be pressed again."
_VALUE = re.compile(r"\bvalue in\b|constraint failed")      # a row's content by the check's lights, never a damaged page


def damaged(error):
    from app.token_index import _damaged
    return isinstance(error, sqlite3.Error) and _damaged(error)


def _check(conn, pragma):
    return [r[0] for r in conn.execute(f"PRAGMA {pragma}") if r[0] != "ok" and not _VALUE.search(str(r[0]))]


def wrong(path=None, full=False):
    """What SQLite finds damaged in the ledger (text), or None: whole, none there, or it can't be told now. `full`: its
    indexes against their rows too."""
    path = path or book.path()
    if not os.path.isfile(path) or not os.path.getsize(path):
        return None
    from pathlib import Path
    conn = None
    try:
        conn = sqlite3.connect(Path(os.path.abspath(path)).as_uri() + "?mode=ro", uri=True, timeout=5.0)
        found = _check(conn, "integrity_check" if full else "quick_check")
    except sqlite3.Error as e:
        return str(e) if damaged(e) else None
    finally:
        if conn is not None:
            conn.close()
    return found[0] if found else None


def heal(languages, full=False, path=None):
    """The ledger looked at and, when it is damaged, set aside with a new one in its place -> {"why", "lost", "kept"},
    or None (nothing wrong, or it can't be told). Under Connect's lock, no connection of this process open. Raises
    TooNew (a newer Surasura's: left alone), OSError / sqlite3.Error when it can't be done now: the damaged file is then
    where it was."""
    path = path or book.path()
    _finish_half(path)
    why = wrong(path, full)
    if why is None:
        return None
    log.warning("Connect's ledger is damaged (%s): it is set aside", why)
    from app.path_utils import backup_to_trash
    written = max(os.path.getmtime(p) for p in _files(path))
    copies = []
    try:
        for p in _files(path):
            copies.append(backup_to_trash(p))
        with tempfile.TemporaryDirectory(prefix="aside-", dir=os.path.dirname(path)) as work:
            for p, kept in zip(_files(path), copies):
                if not p.endswith("-shm"):              # (SQLite makes it again from the -wal)
                    shutil.copyfile(kept, os.path.join(work, os.path.basename(p)))
            tables, seen = _read_out(os.path.join(work, os.path.basename(path)))
        lost = _build(path + NEW, tables, seen, languages, written)
        _put_in(path)
    except BaseException:
        if os.path.isfile(path) and wrong(path, full) is not None:      # not moved: the copies made for nothing go
            for kept in filter(None, copies):
                os.remove(kept)
        raise
    log.warning("Connect's ledger: a new one started; kept as %s; lost: %s", copies[0], ", ".join(lost) or "nothing")
    return {"why": why, "lost": lost, "kept": copies[0]}


def _files(path):
    return [p for p in (path, path + "-wal", path + "-shm") if os.path.isfile(p)]


def _read_out(copy):
    """{table: (columns, rows, its sql)} of every table that is whole in `copy` (a copy of the kept copy), and the names of all
    of them (None: not even those can be read)."""
    out, seen = {}, None
    conn = sqlite3.connect(copy)
    try:
        names = conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite!_%' "
                             "ESCAPE '!'").fetchall()
        seen = {name for name, _sql in names}
        for name, sql in names:
            try:
                if not _check(conn, f"integrity_check(\"{name}\")"):
                    cur = conn.execute(f'SELECT * FROM "{name}"')
                    out[name] = ([d[0] for d in cur.description], cur.fetchall(), sql)
            except sqlite3.Error as e:
                if not damaged(e):
                    raise
    except sqlite3.Error as e:
        if not damaged(e):
            raise                       # (the disk's trouble, not the file's: nothing is set aside)
    finally:
        conn.close()
    schema = dict((r[0], r[1]) for r in out["meta"][1]).get("schema") if "meta" in out else None
    if schema and str(schema).isdigit() and int(schema) > book.SCHEMA:
        raise book.TooNew(schema)
    return out, seen


def _build(new, tables, seen, languages, written):
    """The new ledger at `new`, whole (built as `<new>.part`, then renamed) -> the tables lost."""
    from app.connect import deleted, shelf, swap, tidy
    part = new + ".part"
    for p in _files(part):
        os.remove(p)                    # (a build a kill cut short: this module's own)
    core = all(t in tables for t in CORE)
    history = core and all(t in tables for t in HISTORY)
    carry = [t for t in tables if (core or t in ALONE) and (history or t not in HISTORY)]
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
                conn.executemany('INSERT INTO "{}" ({}) VALUES ({})'.format(
                    name, ", ".join(f'"{columns[n]}"' for n in at), ", ".join("?" * len(at))),
                    [[row[n] for n in at] for row in rows])
            for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE "
                                        "'%AUTOINCREMENT%'").fetchall():
                if name not in carry:       # an id is never used twice: the window keeps its answers by them (`gap:<id>`)
                    conn.execute("DELETE FROM sqlite_sequence WHERE name = ?", (name,))
                    conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, int(time.time())))
            if core and not history:
                _read_back_all(conn)
            if core and "swaps" not in carry:
                conn.execute(f"UPDATE jobs SET state = 'dropped', resume = NULL, reason = 'its swap was lost' WHERE kind = ? "
                             f"AND state IN ({','.join('?' * len(book.OPEN))})", (book.SWAP,) + book.OPEN)
            if not core:
                conn.execute("UPDATE swaps SET state = CASE state WHEN ? THEN ? ELSE state END, job_id = NULL",
                             (swap.QUEUED, swap.ASKED))
                at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(written)) + ".%06dZ" % int((written % 1) * 1e6)
                for lang in languages:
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


def _put_in(path):
    """The damaged files moved to the trash, the new ledger in their place."""
    from app.path_utils import backup_to_trash
    _held(lambda: backup_to_trash(path, move=True))     # (held open elsewhere: raises, nothing moved)
    for p in _files(path):
        _held(lambda p=p: backup_to_trash(p, move=True))
    _held(lambda: os.replace(path + NEW, path))


def _held(do):
    until = time.monotonic() + HELD_S
    while True:
        try:
            return do()
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.05)


def _finish_half(path):
    """A kill between the damaged file's move and the new one's: the new one, whole, goes in now — also over the empty
    ledger another program's look made meanwhile."""
    if os.path.isfile(path + NEW) and (not os.path.isfile(path) or _empty(path)):
        _put_in(path)


def _empty(path):
    from pathlib import Path
    try:
        conn = sqlite3.connect(Path(os.path.abspath(path)).as_uri() + "?mode=ro", uri=True, timeout=5.0)
        try:
            return conn.execute("SELECT 1 FROM jobs LIMIT 1").fetchone() is None
        finally:
            conn.close()
    except sqlite3.Error as e:
        return "no such table" in str(e)
