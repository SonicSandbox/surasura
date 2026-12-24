"""The meeting of tests/test_connect_switch.py's failing test, many times: one small library built once, then a fresh
copy of it each round, on which the switch's own workers (the app's functions) run beside the test's opens and reads.

    python meet.py <copy> <scratch> <seconds> <shipped|own> <seed> [churn threads]

One line a finding (statement, SQLite's error name, the files, a second read's answer), then a summary.
Scratch only: every root, APPDATA and the token store lie under <scratch>/<seed>."""
import os, sys
COPY, SCRATCH, SECONDS, WHICH, SEED = sys.argv[1], os.path.abspath(sys.argv[2]), float(sys.argv[3]), sys.argv[4], int(sys.argv[5])
CHURN = int(sys.argv[6]) if len(sys.argv) > 6 else 0
HOME = os.path.join(SCRATCH, f"s{SEED}-{WHICH}")
for name in [n for n in os.environ if n.startswith(("SURASURA_", "HOUSEKI_"))]:
    del os.environ[name]
for name in ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME", "TEMP", "TMP"):
    os.environ[name] = os.path.join(HOME, name.lower()); os.makedirs(os.environ[name], exist_ok=True)
for name in ("NO_UI_TIMERS", "NO_AUTOINDEX", "NO_ANKI_SYNC", "NO_UPDATE_CHECK", "NO_IDLE_EXPORT"):
    os.environ["SURASURA_" + name] = "1"
os.environ["ANKI_MINER_HOME"] = os.path.join(HOME, "none")
TEMPLATE = os.path.join(HOME, "template"); os.makedirs(TEMPLATE, exist_ok=True)
os.environ["SURASURA_TEST_ROOT"] = TEMPLATE
if WHICH == "shipped":
    import _ctypes
    _ctypes.LoadLibrary(os.path.join(COPY, "packaging", "sqlite", "sqlite3.dll"), 0)
import collections, contextlib, io, logging, random, shutil, sqlite3, threading, time, traceback
os.chdir(HOME); sys.path.insert(0, COPY)
logging.disable(logging.CRITICAL)
from app import library_store, token_index
token_index.store_path_for = lambda language: os.path.join(os.environ["SURASURA_TEST_ROOT"], "index", f"token_store_{language}.db")
library_store.spawn_maintain = lambda language, *extra: None
from tests import connect_helpers as c
from app.connect import inbox, library, status, switch, window_link
from app.connect.ledger import Ledger
rnd, count, found = random.Random(SEED), collections.Counter(), []
real_print = print
def quiet(*a, **k): pass
import wrong_page
_run0, _busy = library_store._GuardedCursor._run, threading.local()
def _run1(self, run, sql, *args):
    try: return _run0(self, run, sql, *args)
    except Exception as e:
        if "malformed" in str(e) and not getattr(_busy, "on", False):
            _busy.on = True
            try: real_print("SQL", sql, "\n" + wrong_page.say(self.connection, self.connection.execute("PRAGMA database_list").fetchone()[2]), flush=True)
            finally: _busy.on = False
        raise
library_store._GuardedCursor._run = _run1

def look(where, exc):
    text = f"{type(exc).__name__}: {exc}"
    if "malformed" not in str(exc).lower() and "not a database" not in str(exc).lower():
        count[f"{where}: {text[:90]}"] += 1
        return
    root = os.environ["SURASURA_TEST_ROOT"]; idx = os.path.join(root, "index")
    sizes = {n: os.path.getsize(os.path.join(idx, n)) for n in sorted(os.listdir(idx)) if "library_ja" in n}
    found.append(text)
    real_print(f"FOUND {where} {getattr(exc, 'sqlite_errorname', None)} {text} {sizes}\n{traceback.format_exc()[-1500:]}", flush=True)

def go(where, work, *args):
    def run():
        try: work(*args)
        except BaseException as e: look(where, e)
    t = threading.Thread(target=run, name=where, daemon=True); t.start(); return t

def nap(ms):
    t = rnd.random() * ms / 1000
    if t > 0.0002: time.sleep(t)

def status_look():
    status.stamp(languages=["ja"]); status.read(["ja"]); window_link.unread("ja")

def churn(stop):
    while not stop.is_set():
        with c.store() as s: s._mine_ids(2); s.meta()
        window_link.unread("ja")

def one_round(root):
    with c.store() as s: s.bookkeeping({"mine_line": 2}, copy_carries=True)
    with c.store() as s, Ledger() as ledger: inbox.consume(s, "ja", ledger)
    stop = threading.Event(); extra = [go("churn", churn, stop) for _ in range(CHURN)]
    try:
        for _again in range(6):
            with c.store() as s: library.place(s, s.ids("now")[-1], "now", source="user")
            on = threading.Event(); saved = {"connect_enabled": True}
            def switched():
                try: switch._watermarks(("ja", "zh"))
                finally: on.set()
                switch.backfill(("ja", "zh"), saved, log=quiet)
            a = go("switch", switched); on.wait(20); nap(2)
            b = go("status", status_look); nap(2)
            with c.store() as s, Ledger() as ledger: inbox.consume(s, "ja", ledger)
            count["meetings"] += 1
            a.join(20); b.join(20)
    finally:
        stop.set(); [t.join(20) for t in extra]

with contextlib.redirect_stdout(io.StringIO()):
    c.library()
old = library_store.library_key(os.path.join(TEMPLATE, "data", "ja"))
began, n = time.monotonic(), 0
sys.stdout, out = io.StringIO(), sys.stdout
real_print = lambda *a, **k: print(*a, **dict(k, file=out))
while time.monotonic() - began < SECONDS and len(found) < 5:
    n += 1; root = os.path.join(HOME, f"r{n}")
    shutil.copytree(TEMPLATE, root)
    new = library_store.library_key(os.path.join(root, "data", "ja")); idx = os.path.join(root, "index")
    for name in os.listdir(idx):
        if old in name: os.rename(os.path.join(idx, name), os.path.join(idx, name.replace(old, new)))
    os.environ["SURASURA_TEST_ROOT"] = root
    before = len(found)
    try: one_round(root)
    except BaseException as e: look("test", e)
    if len(found) == before: shutil.rmtree(root, ignore_errors=True)
sys.stdout = out
print(f"sqlite {sqlite3.sqlite_version} seed {SEED} churn {CHURN}: {n} libraries, {len(found)} malformed, {dict(count)}, {time.monotonic()-began:.0f} s")
