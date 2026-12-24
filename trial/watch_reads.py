"""pytest -p watch_reads: any sqlite3 statement of this process that meets "malformed" says at once, its connection open:
its handles' real files, its pages beside a fresh connection's, the files themselves, every thread. WATCH_LOG.
TRIAL_REPEAT: the failing test that many times."""
import base64, os, sys, threading, time, traceback, zlib
LOG = os.environ["WATCH_LOG"]; _in = threading.local(); HOT = "test_switching_on_sets_the_watermark_so_an_item_placed_before_is_never_queued"
def say(line):
    with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")
def heard(conn, sql, e):
    if "disk image is malformed" not in str(e) or getattr(_in, "on", False): return
    _in.on = True
    try:
        import handles, wrong_page
        names = sys._current_frames(); by = {t.ident: t.name for t in threading.enumerate()}
        say(f"MALFORMED {time.time()} {os.environ.get('PYTEST_CURRENT_TEST')} {getattr(e, 'sqlite_errorname', None)} on {threading.current_thread().name}\nsql {str(sql)[:300]!r}")
        for what, (h, name) in handles.of(conn).items(): say(f"  its {what} handle {h if h is None else hex(h)}: {name}")
        try: path = conn.execute("PRAGMA database_list").fetchone()[2]
        except Exception as x: path = handles.of(conn)["db"][1]; say(f"  no database_list: {x!r}")
        say(f"  its path {path}")
        for s in ("", "-wal", "-shm"):
            try: data = open(path + s, "rb").read()
            except OSError as x: say(f"  {s or 'db'}: {x!r}"); continue
            say(f"  {s or 'db'}: {len(data)} bytes, begins {data[:136].hex()}")
            packed = base64.b64encode(zlib.compress(data, 9)).decode()
            if len(packed) < 300000: say(f"  FILE{s or 'db'} {packed}")
        say(wrong_page.say(conn, path))
        for i, f in names.items(): say(f"-- {by.get(i, i)}\n" + "".join(traceback.format_stack(f)[-8:]))
    except Exception as x: say(f"the capture failed: {x!r}\n{traceback.format_exc()}")
    finally: _in.on = False
def install():
    import sqlite3                      # late: the shipped SQLite has to be the one it finds
    class Cursor(sqlite3.Cursor):
        def execute(self, sql, *a):
            try: return super().execute(sql, *a)
            except sqlite3.DatabaseError as e: heard(self.connection, sql, e); raise
    class Watched(sqlite3.Connection):
        def cursor(self, factory=Cursor): return super().cursor(factory)
        def execute(self, sql, *a): return Cursor(self).execute(sql, *a)
    real = sqlite3.connect
    def connect(*a, **kw):
        kw.setdefault("factory", Watched); return real(*a, **kw)
    sqlite3.connect = connect
    from app import library_store
    run = library_store._GuardedCursor._run
    def _run(self, r, sql, *args):
        try: return run(self, r, sql, *args)
        except sqlite3.DatabaseError as e: heard(self.connection, sql, e); raise
    library_store._GuardedCursor._run = _run
def pytest_sessionstart(session): install()
def pytest_generate_tests(metafunc):
    n = int(os.environ.get("TRIAL_REPEAT") or 1)
    if n > 1 and metafunc.function.__name__ == HOT:
        metafunc.fixturenames.append("trial_n"); metafunc.parametrize("trial_n", range(n))
def pytest_runtest_logstart(nodeid, location):
    if HOT in nodeid and nodeid.endswith("[0]"): say(f"BEGIN {time.time()} threads {[t.name for t in threading.enumerate()]}")
