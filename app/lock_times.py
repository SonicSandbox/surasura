"""Who held a store's write lock while someone waited (HIER-MEASURE, the interaction hierarchy's K2). A diagnostic, off
unless `SURASURA_LOCK_TIMES` names a folder: then each process keeps a record of every write at the library store
(`library_store._WriteLock`) and the token store (`token_index`, `connect`'s factory) in its own memory — asked, got,
begun, freed or gave up, on the machine's one clock — and writes them there as it ends, `<pid>.json`
(`tests/qt/bench_validity.py`'s `holders` reads them together). A process that is killed writes nothing: its waits read
"unknown". No path, title or word is kept: which store, the process, the thread's name and the function that asked.

Off, it costs the library store one look at `ON` a lock, and the token store one a connection.
"""
import atexit
import json
import os
import sqlite3
import sys
import threading
import time

FOLDER = os.environ.get("SURASURA_LOCK_TIMES") or None
ON = FOLDER is not None
_records = []                   # one dict a write, appended whole (one bytecode: no lock taken to keep it)
_SKIP = ("lock_times", "library_store", "token_index", "contextlib")


def _who():
    """The nearest function outside the stores: `module:function` (code's own names only)."""
    f, last = sys._getframe(2), "?"
    while f is not None:
        module = f.f_globals.get("__name__", "?").rsplit(".", 1)[-1]
        last = f"{module}:{f.f_code.co_name}"
        if module not in _SKIP:
            return last
        f = f.f_back
    return last


def ask(db):
    """A write asks for `db`'s lock now -> its record (kept once it got it or gave up: a write inside this thread's own
    asks again, and is no wait)."""
    return {"db": db, "pid": os.getpid(), "thread": threading.current_thread().name, "who": _who(),
         "asked": time.perf_counter(), "got": None, "begun": None, "freed": None, "gave_up": None}


def mark(record, what):
    """`got`, `begun`, `freed` or `gave_up`, now."""
    if record is not None:
        record[what] = time.perf_counter()
        if what in ("got", "gave_up"):
            _records.append(record)


def records():
    return [dict(r) for r in _records]


def write():
    """This process's records into the folder (at its end; the probe asks for the window's own)."""
    try:
        os.makedirs(FOLDER, exist_ok=True)
        path = os.path.join(FOLDER, f"{os.getpid()}.json")
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(records(), f)
        os.replace(path + ".part", path)            # whole or not there: read while a helper is still ending
    except OSError:
        pass


_WRITES = ("BEGIN IMMEDIATE", "INSERT", "UPDATE", "DELETE", "REPLACE")


class _Cursor(sqlite3.Cursor):
    def execute(self, sql, *args):
        return self.connection._timed(super().execute, sql, args)

    def executemany(self, sql, *args):
        return self.connection._timed(super().executemany, sql, args)


class Connection(sqlite3.Connection):
    """The token store's connection while this is on: SQLite's own lock is its write lock, so a write's record runs from
    BEGIN IMMEDIATE (or a first INSERT, UPDATE or DELETE, where Python begins one) to the end of its commit or rollback."""
    _open = None

    def _timed(self, execute, sql, args):
        if self.in_transaction or not sql.lstrip().upper().startswith(_WRITES):
            return execute(sql, *args)
        r = ask("tokens")
        try:
            done = execute(sql, *args)
        except sqlite3.Error:
            mark(r, "got" if self.in_transaction else "gave_up")
            self._open = r if self.in_transaction else None      # (refused, but the begin before it still holds)
            raise
        mark(r, "got")
        r["begun"] = r["got"]
        self._open = r
        return done

    def _freed(self):
        r, self._open = self._open, None
        mark(r, "freed")

    def cursor(self, factory=_Cursor):
        return super().cursor(factory)

    def execute(self, sql, *args):
        return self.cursor().execute(sql, *args)

    def executemany(self, sql, *args):
        return self.cursor().executemany(sql, *args)

    def close(self):
        super().close()
        self._freed()

    def commit(self):
        super().commit()
        self._freed()

    def rollback(self):
        super().rollback()
        self._freed()


CONNECT = {"factory": Connection} if ON else {}      # what the token store adds to its `sqlite3.connect`
if ON:
    atexit.register(write)
