"""The smoothness probe (2026-12-19): the gestures a learner makes, scripted, in the real window, and what
each costs the window's thread — so a change shows its dropped frames before a release does.

    python tests/qt/bench_gestures.py [--profile ROOT] [--scales 150] [--laptop] [--job none|mining|landing]
                                      [--mode timed|counted|profiled] [--only settings,stats,...] [--reps 3]
                                      [--tree REPO] [--json OUT.json] [--budgets [FILE]]

Not collected by pytest (no `test_` prefix; `tests/qt/test_bench_gestures.py` runs it small, offscreen, and holds the
count budgets). A timed run goes through `locks/with-lock.sh timed --book <N>m …` (testing.md § *The smoothness probe*).

**The gestures** (each a named moment, repeated `--reps` times):
- `tabs`: the main pages switched, Current → Finished → Stats → Needs you → Settings → Current;
- `settings-scroll`: Settings turned by the wheel from its top to its bottom, a notch every 40 ms;
- `settings-search`: a six-letter word typed into Settings' search key by key (150 ms apart), then taken back;
- `stats-open` / `stats-scroll` / `stats-switch`: each Stats section opened from the board, scrolled to its end by
  the wheel and back, then the rail's next section picked with one open; `jlpt-hover`: the pointer across JLPT's
  word grid at 60 Hz, then off it; `jlpt-level`: each level picked in turn; `jlpt-rest`: the pointer at rest on five of
  its words (the panel beside the grid reads each);
- `current-scroll` / `finished-scroll`: each list turned by the wheel to its end and back;
- `move`: a row of Current one place down by Alt+↓ and back up by Alt+↑, each saved in the library's own store.

**The conditions:** `--scales` (each its own child at true scale, `QT_SCALE_FACTOR` over this desktop's own); `--laptop`
(the window's process on two physical cores at below-normal priority: a laptop-class share of this desktop); `--job
mining` (a stand-in Connect / Anki Miner job: two CPU-bound children at below-normal priority — the app's children's
class — on the same cores, a recorded `mine` job whose progress ticks 10 times a second through the registry, as the
bottom bar hears a real one, and an in-process reader thread parsing twenty progress lines every 50 ms); `--job landing` (what follows a Generate
inside the window's own process, over and over: the numbers, the known words with the Stats bank, the counts, the
journey keeper's look at the plan and the lists, the window's own looks; `landing-journey` and the like: one of them).

**The profile:** `--profile ROOT` — a test root shaped like a learner's (a library store, a Generate's results/, known
words: a synthetic library of a few thousand files), used in place as `SURASURA_TEST_ROOT` with APPDATA / LOCALAPPDATA inside it.
Never a real data folder (refused: `%APPDATA%` / `%LOCALAPPDATA%`'s own Houseki folder). Without one: an empty fresh
root (Settings and the tabs only). AnkiConnect is pointed at a closed loopback port, and the child refuses every
non-loopback connection (the update check, covers).

**The modes** (one per child, so the meters never time each other):
- `timed` — a 1 ms precise timer's gaps on the window's thread: every gap is how long the loop was away; a gap over
  16.7 ms is a dropped frame (over 33 ms: two). Per gesture: gaps p95 / max, frames dropped, and each input's own
  handling (`input_ms`: the key's or the notch's `sendEvent`, p95 / max);
- `counted` — per gesture: paints by widget class, layout requests, polishes, style changes, widgets made and deleted,
  `setStyleSheet` / `polish` / `unpolish` / `setToolTip` calls (with their callers at file:line), and every file /
  folder / SQLite open on the window's thread (with its caller);
- `profiled` — cProfile of the window's thread for each gesture: the top functions by their own time and by
  cumulative time.

`--tree REPO` runs the window of another tree (a worktree at an older tag: the baselines, never only today). The
script itself is read from where it is, so the same gestures run on every build.

**Cells** (`--cells OUT.json --library NAME --size N`; HIER-MEASURE): the run keeps the evidence that says whether its
figures can be believed — the tree, settings and library it ran on, the cores, priority and hand-over read back inside
the child, Windows' CPU counters at both ends of every repetition (the measured cores', this run's own processes', the
load's, each of the window's threads by name), and per repetition one input timed to its right picture's paint and to its save — one cell a gesture, judged by
`bench_validity.py`. A cell another program disturbed is measured once more. `--no-ticker`: the baseline, with no 1 ms
timer and no forced Windows timer. `--lock-times`: who held a store while someone waited (`app/lock_times.py`).
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import weakref

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bench_validity                                                    # noqa: E402
JOBS = ("none", "mining", "landing") + tuple("landing-" + p for p in ("numbers", "known", "counts", "journey", "window"))
BUDGETS = os.path.join(HERE, "gesture_budgets.json")
FRAME_MS = 1000.0 / 60                          # a frame at 60 Hz
WORD = "videos"                                 # six letters a learner types (Settings' names are English)
GESTURES = ("tabs", "settings-scroll", "settings-search", "stats", "current-scroll", "finished-scroll",
            "move")
APP_DIRS = (os.sep + "app" + os.sep, os.sep + "modules" + os.sep)
MOMENTS_OF = {"tabs": ("tab-current", "tab-finished", "tab-stats", "tab-needs", "tab-settings"),
              "settings-scroll": ("settings-scroll",), "settings-search": ("settings-search-key", "settings-search-back"),
              "stats": ("stats-open", "stats-scroll", "stats-switch", "jlpt-hover", "jlpt-level", "jlpt-more",
                        "jlpt-hover-big", "jlpt-scroll-big", "jlpt-rest", "jlpt-grammar", "jlpt-words"),
              "current-scroll": ("current-scroll",), "finished-scroll": ("finished-scroll",),
              "move": ("move-key",)}
MOMENTS = ("idle", "idle-late") + tuple(m for g in GESTURES for m in MOMENTS_OF[g])   # every name a budget may hold
# A cell's repeat policy: (windows, timed inputs) a rep. Stats is left out: slow by itself, with nothing beside it
PER_REP = {"tab-current": (2, 1), "tab-finished": (1, 1), "tab-settings": (1, 1), "settings-scroll": (1, 1),
           "settings-search-key": (len(WORD), len(WORD)), "current-scroll": (1, 1), "finished-scroll": (1, 1),
           "move-key": (2, 2)}
ANSWER_S = 20                                   # an input's answer is waited for this long, then it never came
# what every measured tree holds: K0 (HIER-P1, train 159) and K1 (PERF-LOCATE, train 158)
BASES = {"K0": "a3fb87dd", "K1": "e8b6801b"}
BUDGET_SCALE = 150                              # the budgets' condition: 150 %, --laptop, no job (gesture_budgets.json)


def _p(values, q):
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, int(round(q * (len(s) - 1))))], 2)


# --- the child: the window, the gestures, the meters --------------------------------------------------------------- #
def caller(depth=2, n=2):
    """The app's own frames that called (file:line:function), nearest first."""
    out, f = [], sys._getframe(depth)
    while f is not None and len(out) < n:
        name = f.f_code.co_filename
        if any(d in name for d in APP_DIRS):
            out.append(f"{os.path.basename(name)}:{f.f_lineno}:{f.f_code.co_name}")
        f = f.f_back
    return " < ".join(out) or "?"


class Meter:
    """The gestures' moments and, by the mode, the gaps, the counts or the profiles of each."""

    def __init__(self, mode, cores=None, ticker=True):
        self.mode = mode
        self.cores = cores                       # `--cells`: Windows' counters at both ends of each repetition
        self.ticker = ticker
        self.moment = None
        self.data = {}                           # moment -> {"gaps": [], "inputs": [], "counts": {...}, ...}
        self.order = []
        self.profiler = None
        self._last = None
        self.main = threading.main_thread()

    def begin(self, name):
        if name not in MOMENTS:                  # a renamed moment would leave its budget unread: said, as a failure
            raise ValueError(f"not a moment: {name}")
        self.end()
        self.moment = name
        if name not in self.data:
            self.order.append(name)
            self.data[name] = {"gaps": [], "inputs": [], "counts": {}, "callers": {}, "io": {}, "reps": 0,
                               "wall_ms": 0.0}
        self.data[name]["reps"] += 1
        self._c0 = self.cores.read() if self.cores is not None else None
        self._t0 = time.perf_counter()
        self._last = self._t0
        if self.mode == "profiled":
            import cProfile
            self.profiler = self.profiler or {}
            prof = self.profiler.setdefault(name, cProfile.Profile())
            prof.enable()

    def end(self):
        if self.moment is None:
            return
        d = self.data[self.moment]
        d["wall_ms"] += (time.perf_counter() - self._t0) * 1000
        if self.cores is not None:
            d.setdefault("windows", []).append(self.cores.since(self._c0))
        if self.mode == "profiled":
            self.profiler[self.moment].disable()
        self.moment = None

    # timed: the 1 ms timer's ticks
    def tick(self):
        now = time.perf_counter()
        if self.moment is not None and self._last is not None:
            d = self.data[self.moment]
            gap = (now - self._last) * 1000
            d["gaps"].append(gap)
            if d.get("frames"):
                d["frames"][-1] = max(d["frames"][-1], gap)
        self._last = now

    def before_input(self):
        """The loop is back to send an input: the gap so far is the frame before it, never this input's."""
        if self.mode == "timed" and self.ticker and self.moment is not None:
            self.tick()

    def ask(self, item, saves=False, version=None):
        """(`--cells`.) The input about to be sent: its own clock, started now and never again."""
        d = self.data[self.moment]
        acts = d.setdefault("acts", [])
        act = {"id": f"{self.moment}:{item}:{len(d['windows']) if 'windows' in d else 0}", "asked": time.perf_counter(),
               "seen": None, "saves": saves, "saved": None, "refused": False, "version": version, "version_after": None,
               "until": None}
        acts.append(act)
        return act

    def input_took(self, ms):
        if self.moment is not None:
            d = self.data[self.moment]
            d["inputs"].append(ms)
            d.setdefault("frames", []).append(0.0)           # this input's frame: its longest gap until the next

    # counted
    def count(self, key, n=1, who=None):
        if self.moment is None:
            return
        d = self.data[self.moment]
        d["counts"][key] = d["counts"].get(key, 0) + n
        if who is not None:
            c = d["callers"].setdefault(key, {})
            c[who] = c.get(who, 0) + 1

    def io(self, event, path):
        if self.moment is None or threading.current_thread() is not self.main:
            return
        d = self.data[self.moment]["io"]
        key = f"{event} {os.path.basename(str(path))[:60]} ← {caller(3)}"
        d[key] = d.get(key, 0) + 1

    def summary(self):
        self.end()
        out = {}
        for name in self.order:
            d = self.data[name]
            m = {"reps": d["reps"], "wall_ms": round(d["wall_ms"], 1)}
            if self.cores is not None:
                m.update(windows=d.get("windows"), acts=d.get("acts"), threads=self.cores.shares(d.get("windows") or []))
            if self.mode == "timed":
                gaps = d["gaps"]
                m.update(ticks=len(gaps), gap_p95_ms=_p(gaps, 0.95), gap_max_ms=round(max(gaps), 1) if gaps else None,
                         dropped=sum(int(g // FRAME_MS) for g in gaps if g > FRAME_MS),
                         over_16=sum(1 for g in gaps if g > FRAME_MS), over_33=sum(1 for g in gaps if g > 2 * FRAME_MS),
                         busy_pct=round(100 * sum(g for g in gaps if g > 4) / max(1.0, d["wall_ms"]), 1),
                         inputs=len(d["inputs"]), input_p95_ms=_p(d["inputs"], 0.95),
                         frame_p50_ms=_p(d.get("frames"), 0.5), frame_p95_ms=_p(d.get("frames"), 0.95),
                         input_max_ms=round(max(d["inputs"]), 1) if d["inputs"] else None)
            elif self.mode == "counted":
                per = max(1, d["reps"])
                m["counts"] = dict(sorted(d["counts"].items(), key=lambda kv: -kv[1]))
                m["per_rep"] = {k: round(v / per, 1) for k, v in m["counts"].items()}
                m["callers"] = {k: dict(sorted(v.items(), key=lambda kv: -kv[1])[:6]) for k, v in d["callers"].items()}
                m["io"] = dict(sorted(d["io"].items(), key=lambda kv: -kv[1])[:25])
            elif self.mode == "profiled" and self.profiler and name in self.profiler:
                m["profile"] = profile_lines(self.profiler[name])
            out[name] = m
        return out


def profile_lines(prof, n=22):
    import pstats
    st = pstats.Stats(prof)
    rows = []
    for (fn, line, func), (_cc, nc, tt, ct, _callers) in st.stats.items():
        rows.append((tt, ct, nc, f"{os.path.basename(fn)}:{line}:{func}" if fn != "~" else func))
    own = sorted(rows, key=lambda r: -r[0])[:n]
    cum = sorted(rows, key=lambda r: -r[1])[:n]
    fmt = lambda r: f"{r[0] * 1000:9.1f} own {r[1] * 1000:9.1f} cum {r[2]:7d}×  {r[3]}"     # noqa: E731
    return {"own": [fmt(r) for r in own], "cumulative": [fmt(r) for r in cum]}


def wire_counts(app, meter):
    """`counted`: an application-wide event filter, the style calls wrapped, the audit hook on the window's thread."""
    from PyQt6.QtCore import QEvent, QObject
    from PyQt6.QtWidgets import QStyle, QProxyStyle, QWidget
    T = QEvent.Type
    named = {T.Paint: "paint", T.LayoutRequest: "layout-request", T.Polish: "polish-event",
             T.StyleChange: "style-change", T.DeferredDelete: "deleted", T.Show: "show", T.Hide: "hide",
             T.Resize: "resize", T.FontChange: "font-change", T.PaletteChange: "palette-change",
             T.ToolTip: "tooltip-event", T.UpdateRequest: "update-request"}

    class Counter(QObject):
        def eventFilter(self, obj, event):
            if meter.moment is not None:
                t = event.type()
                key = named.get(t)
                if key == "paint":
                    cls = type(obj).__name__
                    r = event.region().boundingRect()
                    kpx = r.width() * r.height() // 1000                 # (logical pixels, thousands)
                    meter.count("paint")
                    meter.count("paint:" + cls)
                    meter.count("kpx", kpx)
                    meter.count("kpx:" + cls, kpx)
                    if obj.isWidgetType() and obj.isWindow() and r.width() * r.height() >= 0.9 * obj.width() * obj.height():
                        meter.count("whole-window-paint")
                elif key is not None:
                    meter.count(key)
                elif t == T.ChildAdded:
                    child = event.child()
                    if child is not None and child.isWidgetType():
                        meter.count("widget-made")
            return False
    counter = Counter(app)
    app.installEventFilter(counter)

    def wrap(cls, name, key=None):
        real = getattr(cls, name)

        def wrapped(self, *a, **k):
            meter.count(key or name, who=caller(2))
            return real(self, *a, **k)
        setattr(cls, name, wrapped)
    for cls, name in ((QWidget, "setStyleSheet"), (QWidget, "setToolTip"), (QWidget, "updateGeometry"),
                      (QWidget, "setFont"), (QWidget, "setPalette"), (QWidget, "adjustSize")):
        wrap(cls, name)
    from app.qt import bridge
    ask = getattr(bridge, "run_in_worker", None)

    def asked(fn, *args, **kw):                          # a read asked of a worker, by its function's module and name
        module = (getattr(fn, "__module__", None) or "?").rsplit(".", 1)[-1]      # (two modules may both have a `look`)
        meter.count(f"worker:{module}.{getattr(fn, '__name__', '?')}")
        return ask(fn, *args, **kw)
    if ask is not None:                                  # (an older build's window may have none)
        bridge.run_in_worker = asked
    for cls in (QStyle, QProxyStyle):
        wrap(cls, "polish", "style.polish")
        wrap(cls, "unpolish", "style.unpolish")
    watched = {"open", "os.listdir", "os.scandir", "sqlite3.connect", "os.walk"}

    def audit(event, args):
        if event in watched and meter.moment is not None:
            meter.io(event, args[0] if args else "")
    sys.addaudithook(audit)
    return counter


def laptop_share():
    """Two physical cores (logical 0 and 2: on this desktop's SMT the odd ones are siblings) at below-normal priority:
    the window's process and every child it starts after this (they inherit the mask)."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32")                         # typed: an untyped pseudo-handle is cut and refused
    k.GetCurrentProcess.restype = wintypes.HANDLE
    k.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    h = k.GetCurrentProcess()
    ok_a = bool(k.SetProcessAffinityMask(h, 0b101))
    ok_p = bool(k.SetPriorityClass(h, 0x4000))           # BELOW_NORMAL_PRIORITY_CLASS
    if not (ok_a and ok_p):
        raise SystemExit(f"--laptop: the share was refused (affinity {ok_a}, priority {ok_p})")
    return {"affinity": "0b101", "below_normal": ok_p, "affinity_set": ok_a}


class Cores:
    """(`--cells`, Windows.) What ran on the measured cores between two reads: their busy time, this run's own (the
    window's process and every child it starts, in one job object, so one that came and went between the reads still
    counts), the load's, and the window's threads by name. No sampler runs beside them."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.c, self.k = ctypes, ctypes.WinDLL("kernel32")
        k, H, P = self.k, wintypes.HANDLE, ctypes.c_void_p
        for name, res, args in (("GetCurrentProcess", H, []), ("CreateJobObjectW", H, [P, P]),
                                ("AssignProcessToJobObject", wintypes.BOOL, [H, H]), ("CloseHandle", None, [H]),
                                ("QueryInformationJobObject", wintypes.BOOL, [H, ctypes.c_int, P, wintypes.DWORD, P]),
                                ("OpenProcess", H, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]),
                                ("OpenThread", H, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]),
                                ("GetProcessTimes", wintypes.BOOL, [H, P, P, P, P]),
                                ("GetProcessAffinityMask", wintypes.BOOL, [H, P, P]),
                                ("GetPriorityClass", wintypes.DWORD, [H]),
                                ("WaitForSingleObject", wintypes.DWORD, [H, wintypes.DWORD]),
                                ("QueryThreadCycleTime", wintypes.BOOL, [H, P])):
            fn = getattr(k, name)
            fn.restype, fn.argtypes = res, args
        self.me = k.GetCurrentProcess()
        self.job = k.CreateJobObjectW(None, None)
        if not k.AssignProcessToJobObject(self.job, self.me):
            raise SystemExit("--cells: this run's processes can't be counted (the job object was refused)")
        self.nt = ctypes.WinDLL("ntdll")
        self.mask = self.of(self.me)["mask"]
        self.load = {}                           # pid -> its handle, held: the number can't become another process's
        self.kind, self.born = None, {}
        self.inside = ()                         # a load of the window's own threads (`landing`): their names
        self.rounds = None                       # ... and its rounds, each with its start, its end, whether it was whole
        self.ended, self._gone, self._lock = {}, weakref.WeakSet(), threading.Lock()     # threads that ended: name -> cycles
        self.rate = self._rate()
        self._count_ends()

    def cycles(self, native=None):
        """A thread's CPU so far, in cycles (`native` None: this thread's); None once it is gone."""
        n = self.c.c_uint64()
        handle = self.k.OpenThread(0x800, False, native or threading.get_native_id())   # THREAD_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        ok = self.k.QueryThreadCycleTime(handle, self.c.byref(n))
        self.k.CloseHandle(handle)
        return n.value if ok else None

    def _rate(self):
        """Cycles a millisecond: the best of 20 short spins (a spin another program cut into reads low)."""
        best = 0
        for _ in range(20):
            a, t = self.cycles(), time.perf_counter()
            while time.perf_counter() - t < 0.002:
                pass
            b, t1 = self.cycles(), time.perf_counter()
            best = max(best, (b - a) / ((t1 - t) * 1000))
        return best

    def _spent(self, name, cycles):
        with self._lock:
            self.ended[name] = self.ended.get(name, 0) + (cycles or 0)

    def _count_ends(self):
        """A thread's whole CPU kept under its name as it ends (`journey-landed` lives for one plan: gone before the next
        read), and each of the pool's jobs under its function (Qt's own threads have no name)."""
        from app.qt import bridge
        job, cores = bridge._Job._run, self

        def counted(run):
            def ended(self):
                name = cores.name_of(self)               # (before it runs: a timer lets its function go)
                try:
                    run(self)
                finally:
                    spent = cores.cycles()
                    with cores._lock:
                        cores.ended[name] = cores.ended.get(name, 0) + (spent or 0)
                        cores._gone.add(self)
            return ended

        def did(self):
            a, name = cores.cycles(), "pool: " + getattr(self.fn, "__qualname__", type(self.fn).__name__)
            try:
                job(self)
            finally:
                cores._spent(name, (cores.cycles() or 0) - (a or 0))
        threading.Thread.run, bridge._Job._run = counted(threading.Thread.run), did
        threading.Timer.run = counted(threading.Timer.run)

    @staticmethod
    def name_of(t):
        """A thread's name; a timer's (`Thread-23`) is the function it is to call."""
        f = getattr(t, "function", None) if isinstance(t, threading.Timer) else None
        return t.name if f is None else "timer: " + getattr(f, "__qualname__", type(f).__name__)

    def of(self, handle):
        """{"mask", "priority", "born", "cpu"} of a process; born None once it has ended."""
        mask, system = self.c.c_size_t(), self.c.c_size_t()
        times = (self.c.c_uint64 * 4)()
        self.k.GetProcessAffinityMask(handle, self.c.byref(mask), self.c.byref(system))
        ok = self.k.GetProcessTimes(handle, *(self.c.byref(times, 8 * i) for i in range(4)))
        cls = self.k.GetPriorityClass(handle)
        return {"mask": mask.value, "priority": {0x20: "normal", 0x4000: "below", 0x40: "idle"}.get(cls, hex(cls)),
                "born": times[0] if ok and self.k.WaitForSingleObject(handle, 0) == 0x102 else None,
                "cpu": (times[2] + times[3]) / 1e4 if ok else None}

    def watch(self, kind, pids):
        """The load, by its processes (opened once, here)."""
        self.kind = kind
        for pid in pids:
            self.load[pid] = self.k.OpenProcess(0x101000, False, pid)      # QUERY_LIMITED_INFORMATION | SYNCHRONIZE
            self.born[pid] = self.of(self.load[pid])["born"]

    def loaded(self):
        """The load as it is now, for the cell; None with none."""
        if self.kind is None:
            return None
        procs = []
        for pid, handle in self.load.items():
            now = self.of(handle)
            procs.append({"pid": pid, "born": self.born[pid], "born_after": now["born"], "mask": now["mask"],
                          "priority": now["priority"]})
        return {"kind": self.kind, "priority": "below", "cpu_only": not self.inside, "inside": bool(self.inside),
                "rounds": self.rounds, "procs": procs}

    def read(self):
        n = os.cpu_count() or 1
        rows = (self.c.c_int64 * (6 * n))()                 # idle, kernel (idle in it), user, dpc, interrupt, a count
        busy = None
        if self.nt.NtQuerySystemInformation(8, self.c.byref(rows), self.c.sizeof(rows), None) == 0:
            busy = sum(rows[6 * i + 1] + rows[6 * i + 2] - rows[6 * i] for i in range(n) if self.mask >> i & 1) / 1e4
        job = (self.c.c_int64 * 6)()
        ours = (job[0] + job[1]) / 1e4 if self.k.QueryInformationJobObject(
            self.job, 1, self.c.byref(job), self.c.sizeof(job), None) else None
        cpu = [self.of(h)["cpu"] for h in self.load.values()]
        with self._lock:
            threads = dict(self.ended)
            live = [t for t in threading.enumerate() if t not in self._gone and not isinstance(t, threading._DummyThread)]
            for t in live:
                name = self.name_of(t)
                threads[name] = threads.get(name, 0) + (self.cycles(t.native_id) or 0 if t.native_id else 0)
        threads = {k: v / self.rate for k, v in threads.items()}
        load = None if None in cpu else sum(cpu)
        if self.inside:
            load = sum(threads.get(k, 0.0) for k in self.inside)
        return {"at": time.perf_counter(), "busy": busy, "ours": ours, "load_ms": load, "threads": threads}

    def since(self, a):
        b = self.read()
        out = {k: None if a[k] is None or b[k] is None else b[k] - a[k] for k in ("busy", "ours", "load_ms")}
        out["ms"] = (b["at"] - a["at"]) * 1000
        out["at"] = a["at"]
        out["work"] = out["load_ms"]                        # (its work is its CPU, inside this window)
        out["threads"] = {k: v - a["threads"].get(k, 0) for k, v in b["threads"].items()}
        return out

    @staticmethod
    def shares(windows):
        """The window's own threads, busiest first: {name: its CPU ms inside these windows}. A pool's job is counted
        whole where it ends."""
        total = {}
        for w in windows:
            for k, v in w.pop("threads").items():
                total[k] = total.get(k, 0) + v
        return {k: round(v, 1) for k, v in sorted(total.items(), key=lambda kv: -kv[1])[:12] if v >= 0.1}


def make_eye(app):
    """(`--cells`.) Watches one input's answer: the first paint inside `target` made while `right()` holds; its time is
    the end of that frame (the first event after its paints, or the loop's rest). An older picture painted again, or
    another widget's, is no answer."""
    from PyQt6.QtCore import QAbstractEventDispatcher, QEvent, QObject
    PAINT = QEvent.Type.Paint

    class Eye(QObject):
        act = target = right = None
        due = False

        def look(self, act, target, right):
            self.close()
            self.act, self.target, self.right = act, target, right
            app.installEventFilter(self)

        def close(self):
            app.removeEventFilter(self)
            self.act, self.due = None, False

        def eventFilter(self, obj, event):
            if self.act is not None:
                if event.type() != PAINT:
                    self.rested()
                elif not self.due and (obj is self.target or obj.isWidgetType() and self.target.isAncestorOf(obj)):
                    self.due = bool(self.right())
            return False

        def rested(self):
            if self.due and self.act is not None:
                self.act["seen"] = time.perf_counter()
                self.close()
    eye = Eye(app)
    QAbstractEventDispatcher.instance().aboutToBlock.connect(eye.rested)
    return eye


def choose_row(view, at):
    """Row `at` chosen as a learner chooses it before Alt+↑ / ↓: on screen, the keyboard in its list. A key sent to a list
    without the focus is lost while a toast opens: `motion`'s filter hands it to the widget that has the focus."""
    index = view.model().index(at, 0)
    view.setCurrentIndex(index)
    view.scrollTo(index, view.ScrollHint.PositionAtCenter)
    view.window().activateWindow()
    view.setFocus()


def why_no_move(view, moves):
    """What an Alt+↑ / ↓ that gave the window no move found: each way `keyPressEvent` and `nudge` end without one."""
    index, writer = view.currentIndex(), moves.writer
    row = getattr(view.model().entries[index.row()][1], "key", None) if index.isValid() else None
    return (f"row chosen: {row}, the list has the keyboard: {view.hasFocus()}, a drag: {moves.running is not None}, "
            f"refused: {moves.blocked or (None if writer.can_write() else writer.reason() or 'not writable')}")


def start_job(services):
    """`--job mining`: the stand-in job (see the module's text). -> its stop()."""
    # each burner stops when the window's process goes (crashed or not): never left burning, never holding its pipes
    burn = ("import ctypes, sys\nk = ctypes.windll.kernel32\nk.OpenProcess.restype = ctypes.c_void_p\n"
            "k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]\n"
            "h = k.OpenProcess(0x00100000, False, int(sys.argv[1]))\n"
            "while h and k.WaitForSingleObject(h, 0) == 0x102:\n    sum(i * i for i in range(20000))\n")
    flags = 0x4000 | 0x08000000                           # BELOW_NORMAL_PRIORITY_CLASS | CREATE_NO_WINDOW
    kids = [subprocess.Popen([sys.executable, "-c", burn, str(os.getpid())], creationflags=flags,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(2)]
    stop = threading.Event()
    job = None
    registry = getattr(services, "registry", None)
    if registry is not None:
        try:
            job = registry.record("mine", "Making cards", on_quit="detach")
        except Exception:
            job = None

    def ticks():
        n = 0
        while not stop.wait(0.1):
            n += 1
            if job is not None:
                try:
                    job.progress("Making cards", done=n % 200, total=200)
                except Exception:
                    pass

    def reader():
        line = json.dumps({"stage": "cards", "done": 1, "total": 200, "file": "第01話.mkv", "words": list(range(60))})
        while not stop.wait(0.05):
            for _ in range(20):
                json.loads(line)
    threads = [threading.Thread(target=ticks, daemon=True), threading.Thread(target=reader, daemon=True)]
    for t in threads:
        t.start()

    def end():
        stop.set()
        for p in kids:
            p.kill()
        if job is not None:
            try:
                job.finish(ok=True)
            except Exception:
                pass
    end.pids = [p.pid for p in kids]
    return end


def start_landing(window, only=None):
    """`--job landing`: what follows a Generate inside the window's own process, over and over — the same listeners the
    controller tells (`GenerateController._tell_end`) and the window's own end (`ShellWindow._show_generate`), on the
    library's own plan and lists, a new round as soon as the last is through. `only`: one piece of it
    (`landing-journey`), to say which one costs. Left out: the grammar step's child, another process. -> its stop(),
    with `threads` (whose CPU is the load's) and `rounds`: each round's start and end, and whether it was whole — a plan
    the numbers can't follow, or lists a new run took, are answered by a short path, and that is not this load."""
    import copy
    import types
    from PyQt6.QtCore import QObject, pyqtSignal
    from app import plan_engine
    from app.services import journey
    s = window.services
    numbers, keeper = s.writer.numbers, s.replan.keeper
    told = {type(getattr(c, "__self__", None)).__name__ for c in s.controller._end_listeners}
    if told != {"Services", "Automation", "Chores", "JourneyKeeper"}:
        raise RuntimeError(f"landing: a Generate's end is told to {sorted(told)}: its pieces here are out of date")
    plan = journey._load_plan(keeper._path())
    if plan is None or not journey._stamped(plan.header.get("run_signature")):
        raise RuntimeError("landing: the profile holds no finished Generate")
    from app.services import stats
    if only in (None, "known") and not os.path.isfile(stats.bank_path(s.language)):
        raise RuntimeError("landing: Stats was never opened on this profile: its bank is read again by nobody")
    before = copy.copy(plan)                         # the plan the run replaced: another run's, the same library
    before.header = dict(plan.header, run_signature="before")
    run = types.SimpleNamespace(language=s.language, quiet=True, job=types.SimpleNamespace(started_at=time.time()))

    class Bell(QObject):
        rung = pyqtSignal()

    def ended_here():
        window._check_journey()
        window._read_level()
        s.status.refresh_soon()
        if window.needs_you is not None:
            window.needs_you.generated()
    bell = Bell()
    bell.rung.connect(ended_here)

    def new_plan():
        with numbers._lock:
            numbers._plan_key = None                 # a plan file it hasn't read
        numbers.resync()
        numbers.read_growth()

    def landed():
        with keeper._lock:
            keeper._previous, keeper._handed = before, None
        keeper._ended(run, "current")
    chip = getattr(getattr(s.library, "chips", None), "_worker", None)
    pieces = {"numbers": (new_plan, (numbers.worker,)), "known": (lambda: s._known_moved(s.language), (chip,)),
              "counts": (lambda: s.automation._ended(run, "current"), (s.automation.worker,)),
              "journey": (landed, ()), "window": (bell.rung.emit, ())}
    # whose CPU is this load's: the workers', the two threads made for a round, the looks the window sends to the pool
    looks = ("status-refresh", "pool: ShellWindow._read_level.<locals>.<lambda>", "pool: " + s.journey_exists.__qualname__,
             "pool: NeedsYou.generated.<locals>.look")
    short = ("journey-landed", "stats-bank")
    if only is not None:
        pieces = {only: pieces[only]}
    stop, rounds = threading.Event(), []

    def whole():
        return numbers.why() is None and journey._stamped(plan.header.get("run_signature"))
    if not whole():
        raise RuntimeError(f"landing: the numbers don't follow this plan: {numbers.why()}")

    def go():
        while not stop.is_set():
            t, ok = time.perf_counter(), whole()
            plan_engine._shared_plan = None          # (a new file: this load's own `plan` would lend it, never read again)
            for piece, _workers in pieces.values():
                piece()
            while not stop.wait(0.02) and any(th.name in short for th in threading.enumerate()):
                pass
            for _piece, workers in pieces.values():
                for w in workers:
                    if w is not None:
                        ok = w.idle(60) is not False and ok
            rounds.append((t, time.perf_counter(), ok and whole()))
    # (named as the thread that tells a Generate's end, never the load's own CPU)
    thread = threading.Thread(target=go, name="bench-landing", daemon=True)

    def end():
        stop.set()
        thread.join(70)
    end.threads = tuple(w.name for _p, ws in pieces.values() for w in ws if w is not None) + (
        looks if only == "window" else short if only is not None else short + looks)
    end.rounds, end.bell = rounds, bell
    thread.start()
    return end


def refuse_network():
    import socket
    real = socket.socket.connect

    def connect(self, address):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise OSError(f"bench_gestures: no network ({host})")
        return real(self, address)
    socket.socket.connect = connect
    real_ex = socket.socket.connect_ex

    def connect_ex(self, address):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise OSError(f"bench_gestures: no network ({host})")
        return real_ex(self, address)
    socket.socket.connect_ex = connect_ex
    real_lookup = socket.getaddrinfo

    def lookup(host, *args, **kw):
        if host not in (None, "127.0.0.1", "::1", "localhost"):
            raise socket.gaierror(f"bench_gestures: no network ({host})")
        return real_lookup(host, *args, **kw)
    socket.getaddrinfo = lookup


def main_child(a):
    refuse_network()
    share = laptop_share() if a.laptop else None
    cores = Cores() if a.cells else None
    got = {"nonce": a.nonce, "settings": settings_hash(os.environ["SURASURA_TEST_ROOT"]), "awake_ms": None,
           "save_ms": None, "warm": False, "ticker": not a.no_ticker, "forced_resolution": not a.no_ticker}
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
    from PyQt6.QtGui import QKeyEvent, QMouseEvent, QWheelEvent
    from PyQt6.QtWidgets import QAbstractScrollArea, QApplication
    app = QApplication.instance() or QApplication([sys.argv[0]])
    from app.qt import shell
    meter = Meter(a.mode, cores, ticker=not a.no_ticker)
    eye = make_eye(app) if a.cells else None
    result = {"mode": a.mode, "laptop": share, "job": a.job, "skipped": [], "tree": os.getcwd()}
    if a.mode == "counted":
        wire_counts(app, meter)
    state = {"window": None, "stop_job": None}

    def window():
        if state["window"] is None:
            for w in QApplication.topLevelWidgets():
                if type(w).__name__ == "ShellWindow":
                    state["window"] = w
        return state["window"]

    # --- the inputs, each timed as its own handling -------------------------------------------------------------- #
    def send(obj, *events):
        """One input (a key is its press and its release): its handling timed whole, its frame opened after it."""
        meter.before_input()
        t = time.perf_counter()
        for event in events:
            QApplication.sendEvent(obj, event)
        meter.input_took((time.perf_counter() - t) * 1000)

    def wheel(area, dy=-120):
        vp = area.viewport()
        pos = QPointF(vp.width() / 2, vp.height() / 2)
        send(vp, QWheelEvent(pos, QPointF(vp.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, dy),
                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
                             False))

    def key(widget, ch, k, mod=Qt.KeyboardModifier.NoModifier):
        send(widget, *(QKeyEvent(kind, k, mod, ch or "")
                       for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease)))

    def move(widget, x, y):
        pos = QPointF(x, y)
        send(widget, QMouseEvent(QEvent.Type.MouseMove, pos, QPointF(widget.mapToGlobal(pos.toPoint())),
                                 Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))

    def ask(item, target, right, **kw):
        """(`--cells`.) The next input's clock starts and its answer is watched for -> it (None without `--cells`)."""
        if eye is None:
            return None
        from app.services import window_idle
        if not window_idle._holds:                       # (a save's own hold is read inside the save: `watch_saves`)
            got["awake_ms"] = max(got["awake_ms"] or 0.0, round(sys.getswitchinterval() * 1000, 3))
        act = meter.ask(item, **kw)
        eye.look(act, target, right)
        return act

    def answered(act):
        """Until the input's picture is painted (and its save landed), `ANSWER_S` at most: a late one pays it all."""
        if act is None:
            return
        while time.perf_counter() - act["asked"] < ANSWER_S and (
                act["seen"] is None or act["saves"] and act["saved"] is None and not act["refused"]):
            yield 25
        act["until"] = time.perf_counter()
        eye.close()

    def watch_saves(writer):
        """The writer's landings stamped on its own thread, and Python's hand-over read inside each save's hold."""
        from app.services import window_idle
        saves = {"act": None, "version": 0}
        saved, note, hold = writer.on_saved, writer.on_note, window_idle.hold
        seen = set()

        def on_saved(change, label):
            act, saves["version"] = saves["act"], change.version
            if act is not None:
                act["saved"], act["version_after"] = time.perf_counter(), change.version
            return saved(change, label)

        def on_note(*args):
            if saves["act"] is not None:
                saves["act"]["refused"] = True
            return note(*args)

        def held(interval):
            hold(interval)
            if interval == window_idle.SAVE_SWITCH_S:
                seen.add(round(sys.getswitchinterval() * 1000, 3))
                got["save_ms"] = sorted(seen)
        writer.on_saved, writer.on_note, window_idle.hold = on_saved, on_note, held
        return saves

    def biggest_scroll(widget):
        areas = [s for s in widget.findChildren(QAbstractScrollArea) if s.isVisible()]
        return max(areas, key=lambda s: s.viewport().height() * s.viewport().width(), default=None)

    def scroll_through(area, name, notch_ms=40, cap=400):
        """Down to the end and back up, a notch every `notch_ms`: a generator of waits."""
        if area is None:
            result["skipped"].append(f"{name}: no scroll area")
            return
        bar = area.verticalScrollBar()
        bar.setValue(0)
        yield 200
        meter.begin(name)
        total = 0
        act = None
        if bar.maximum() > bar.minimum():
            act = ask("first-notch", area, lambda: bar.value() > bar.minimum())
        for direction in (-120, 120):
            n = 0
            while n < cap and (bar.value() < bar.maximum() if direction < 0 else bar.value() > bar.minimum()):
                wheel(area, direction)
                n += 1
                yield notch_ms
            total += n
            if n >= cap:
                result["skipped"].append(f"{name}: stopped at {cap} notches, short of the end")
        yield from answered(act)
        meter.end()
        notches = result.setdefault("notches", {})
        notches[name] = notches.get(name, 0) + total
        yield 150

    # --- the gestures ---------------------------------------------------------------------------------------------- #
    def g_tabs():
        w = window()
        for _ in range(a.reps):
            for name in ("current", "finished", "stats", "needs", "settings", "current"):
                if name not in w.tab_buttons or w.tab_buttons[name].isHidden():
                    continue
                meter.begin(f"tab-{name}")
                page, act = w.page_widgets[name], None
                if w.pages.currentWidget() is not page:
                    act = ask(name, page, lambda page=page: w.pages.currentWidget() is page)
                w.show_tab(name)
                yield 600
                yield from answered(act)
                meter.end()
                yield 100

    def settings_page():
        w = window()
        w.show_tab("settings")
        return w.mount_settings()

    def g_settings_scroll():
        page = settings_page()
        deadline = time.perf_counter() + 30
        while not getattr(page, "built", True) and time.perf_counter() < deadline:
            yield 100
        yield 500
        for _ in range(a.reps):
            yield from scroll_through(page.scroll, "settings-scroll")

    def g_settings_search():
        page = settings_page()
        deadline = time.perf_counter() + 30
        while not getattr(page, "built", True) and time.perf_counter() < deadline:
            yield 100
        page.scroll.verticalScrollBar().setValue(0)
        edit = page.search.edit
        edit.setFocus()
        yield 300
        for _ in range(a.reps):
            for n, ch in enumerate(WORD):
                meter.begin("settings-search-key")
                act = ask(f"letter-{n + 1}", edit, lambda n=n: edit.text() == WORD[:n + 1])
                key(edit, ch, Qt.Key(ord(ch.upper())))
                yield 150
                yield from answered(act)
                meter.end()
            for _ch in WORD:
                meter.begin("settings-search-back")
                key(edit, None, Qt.Key.Key_Backspace)
                yield 120
                meter.end()
            yield 300

    def g_stats():
        w = window()
        if "stats" not in w.tab_buttons or w.tab_buttons["stats"].isHidden():
            result["skipped"].append("stats: no Stats tab in this build")
            return
        w.show_tab("stats")
        page = w.mount_stats()
        deadline = time.perf_counter() + 30
        while getattr(page, "figures", None) is None and time.perf_counter() < deadline:
            yield 100
        yield 1500                                       # W4, the words you needed, lands on its own
        from app.qt import stats_page
        keys = [k for k in stats_page.SECTIONS if k != "jlpt" or page.language == "ja"]
        for _ in range(a.reps):
            for k in keys:
                page.close_section()
                yield 300
                meter.begin("stats-open")
                page.open_section(k)
                yield 700
                meter.end()
                yield from scroll_through(page.scroll, "stats-scroll")
                if k == "jlpt":
                    yield from jlpt_hover(page)
                    yield from jlpt_redraws(page)
            page.close_section()
            yield 300
            page.open_section(keys[0])
            yield 500
            for k in keys[1:]:
                meter.begin("stats-switch")
                page.open_section(k)
                yield 600
                meter.end()
            page.close_section()
            yield 300

    def jlpt_hover(page, name="jlpt-hover"):
        from app.qt import stats_jlpt
        grids = [g for g in page.findChildren(stats_jlpt.WordGrid) if g.isVisible()]
        if not grids:
            result["skipped"].append("jlpt-hover: no word grid shown")
            return
        grid = grids[0]
        page.scroll.ensureWidgetVisible(grid, 0, 0)
        yield 200
        meter.begin(name)
        h = min(grid.height(), page.scroll.viewport().height())
        for i in range(120):                             # two seconds across the grid at 60 Hz, a zigzag
            x = (i * 37) % max(1, grid.width())
            y = (i * 11) % max(1, h)
            move(grid, x, y)
            yield 16
        meter.end()
        # off the words, as a learner's pointer is on its way to the bars: left there, the last word's rest fell due in
        # the first level press, and its read was written down as that press's stall
        QApplication.sendEvent(grid, QEvent(QEvent.Type.Leave))
        yield 200

    def jlpt_rest(page):
        """The pointer at rest on five words, 700 ms each: the rest timer, the panel's one read on a worker, its paint."""
        from app.qt import stats_jlpt
        grid = next((g for g in page.findChildren(stats_jlpt.WordGrid) if g.isVisible()), None)
        items = getattr(grid, "items", None)
        if not items:
            result["skipped"].append("jlpt-rest: no word shown")
            return
        page.scroll.ensureWidgetVisible(grid, 0, 0)
        yield 200
        for k in range(5):
            spot = items[min(len(items) - 1, k * 7)][0].center()
            meter.begin("jlpt-rest")
            move(grid, spot.x(), spot.y())
            yield 700
            meter.end()

    def jlpt_redraws(page):
        jl = page.sections.get("jlpt")
        levels = [lv[0] for lv in (getattr(jl, "levels", None) or ()) if lv] if jl is not None else []
        if jl is None or not hasattr(jl, "set_level") or not levels:
            result["skipped"].append("jlpt-level: no levels")
            return
        first = jl.level
        for lv in levels[:5]:
            meter.begin("jlpt-level")
            jl.set_level(lv)
            yield 400
            meter.end()
        jl.set_level(first)
        yield 300
        if hasattr(jl, "_more"):                         # *n more* pressed five times: the grid grows by SHOWN each
            for _ in range(5):
                meter.begin("jlpt-more")
                jl._more()
                yield 500
                meter.end()
            yield from jlpt_hover(page, "jlpt-hover-big")
            yield from scroll_through(page.scroll, "jlpt-scroll-big")
        yield from jlpt_rest(page)
        if hasattr(jl, "set_view"):
            for view in ("grammar", "words"):
                meter.begin(f"jlpt-{view}")
                jl.set_view(view)
                yield 600
                meter.end()

    def g_list(name):
        def go():
            w = window()
            w.show_tab(name)
            yield 600
            area = biggest_scroll(w.page_widgets[name])
            for _ in range(a.reps):
                yield from scroll_through(area, f"{name}-scroll", notch_ms=33)
        return go

    def g_move():
        from app.qt import rows
        w = window()
        w.show_tab("current")
        yield 600
        view, writer = w.page_widgets["current"].list, w.services.writer

        def order():
            return [e[1].key for e in view.model().entries if e[0] in (rows.HERO, rows.ROW)]
        before = order()
        tiers = [e[1].tier for e in view.model().entries if e[0] in (rows.HERO, rows.ROW)]
        # a plain row's move: two rows of its own tier on each side (at a tier's edge a show may split in two)
        place = next((n for n in range(2, len(tiers) - 2) if len(set(tiers[n - 2:n + 3])) == 1), None)
        if place is None or writer is None:
            result["skipped"].append("move: Current has no five rows of one tier")
            return
        row = before[place]
        saves = watch_saves(writer) if eye is not None else {"act": None, "version": None}
        for rep in range(a.reps + 1):                    # the first pair warms the path, and is no one's figure
            for name, k, want in (("down", Qt.Key.Key_Down, place + 1), ("up", Qt.Key.Key_Up, place)):
                at = next(n for n, e in enumerate(view.model().entries) if getattr(e[1], "key", None) == row)
                choose_row(view, at)
                yield 200
                if rep:
                    meter.begin("move-key")
                    saves["act"] = act = ask(name, view, lambda want=want: order().index(row) == want,
                                             saves=True, version=saves["version"])
                given = w.moves.drops
                key(view, None, k, Qt.KeyboardModifier.AltModifier)
                yield 300
                if w.moves.drops == given:               # (said now: an answer waited for would never come)
                    saves["act"] = None
                    if eye is not None:
                        eye.close()
                    raise RuntimeError(f"Alt+{name} gave no move ({why_no_move(view, w.moves)})")
                if rep:
                    yield from answered(act)
                    saves["act"] = None
                    meter.end()
                yield 500
        if order() != before:
            result["skipped"].append("move: Error: the row isn't back in its place")

    plan = {"move": g_move, "tabs": g_tabs, "settings-scroll": g_settings_scroll, "settings-search": g_settings_search,
            "stats": g_stats, "current-scroll": g_list("current"), "finished-scroll": g_list("finished")}
    wanted = [g for g in GESTURES if not a.only or g in a.only.split(",")]
    result["wanted"] = wanted

    def script():
        yield 2500                                       # the first frame, the reader's first view, the duties
        if a.cells:                                      # the library's first view in, whatever the start took
            deadline = time.perf_counter() + 60
            while window().page_widgets["current"].view_model is None and time.perf_counter() < deadline:
                yield 100
            got["warm"] = window().page_widgets["current"].view_model is not None
            yield 1500
        if a.job == "mining":
            state["stop_job"] = start_job(window().services)
            if cores is not None:
                cores.watch("mining", state["stop_job"].pids)
            yield 1000
        elif a.job != "none":
            deadline = time.perf_counter() + 30          # the start's own read of the plan, on its worker
            while (window().services.writer.numbers.why() or "no plan").partition(":")[0] != "no plan" and \
                    time.perf_counter() < deadline:
                yield 100
            state["stop_job"] = start_landing(window(), a.job.partition("-")[2] or None)
            if cores is not None:
                cores.watch(a.job, ())
                cores.inside, cores.rounds = state["stop_job"].threads, state["stop_job"].rounds
            yield 1000
        if not a.cells:
            meter.begin("idle")
            yield 2000
            meter.end()
        for g in wanted:
            try:
                yield from plan[g]()
            except Exception as e:                       # a gesture an older build can't make: said, never fatal
                meter.end()
                result["skipped"].append(f"{g}: {type(e).__name__}: {e}")
            window().show_tab("current")
            yield 400
        if not a.cells:
            yield 3000
            meter.begin("idle-late")                     # settled: every start-up chore done, nothing touched
            yield 5000
            meter.end()

    gen = script()

    def step():
        try:
            ms = next(gen)
        except StopIteration:
            finish()
            return
        except Exception as e:                           # the window's hook would log it and stand here until `--timeout`
            result["skipped"].append(f"script: {type(e).__name__}: {e}")
            finish()
            return
        QTimer.singleShot(int(ms), step)

    def finish(timed_out=False):
        if state.get("done"):
            return
        state["done"] = True
        result["timed_out"] = timed_out
        if cores is not None:
            import app as package
            if cores.inside:                             # (its last round to its end: it is judged by its rounds)
                state["stop_job"]()
            me = cores.of(cores.me)
            got.update(app=os.path.dirname(os.path.abspath(package.__file__)), size=library_size(), mask=me["mask"],
                       priority=me["priority"])
            result.update(got=got, load=cores.loaded())
        if a.lock_times:
            from app import lock_times
            lock_times.write()
        if state["stop_job"] is not None:
            state["stop_job"]()
        result["gestures"] = meter.summary()
        w = window()
        result["dpr"] = w.devicePixelRatioF() if w is not None else None
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
        QApplication.quit()

    if a.mode == "timed" and not a.no_ticker:
        ticker = QTimer()
        ticker.setTimerType(Qt.TimerType.PreciseTimer)
        ticker.setInterval(1)
        ticker.timeout.connect(meter.tick)
        QTimer.singleShot(0, ticker.start)
    QTimer.singleShot(0, step)
    QTimer.singleShot(a.timeout * 1000, lambda: finish(timed_out=True))
    real_show = shell.ShellWindow.show_first

    def show_first(self, *args, **kw):                   # on this desktop, never taking the keyboard
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        return real_show(self, *args, **kw)
    shell.ShellWindow.show_first = show_first
    if not a.no_ticker:
        try:
            import ctypes
            ctypes.windll.winmm.timeBeginPeriod(1)       # the 1 ms timer at 1 ms (Windows' default is 15.6)
        except Exception:
            pass
    sys.argv = [sys.argv[0]]
    shell.main([sys.argv[0]])


# --- the parent ----------------------------------------------------------------------------------------------------- #
def system_scale():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return ctypes.windll.user32.GetDpiForSystem() / 96.0
    except Exception:
        return 1.0


def refuse_real(root):
    # the user's own folders too: a hand run under a throwaway APPDATA still never writes into the real one
    home = os.path.expanduser("~")
    real = [os.path.join(os.environ.get(v, ""), "Houseki") for v in ("APPDATA", "LOCALAPPDATA") if os.environ.get(v)]
    real += [os.path.join(home, "AppData", "Roaming", "Houseki"), os.path.join(home, "AppData", "Local", "Houseki")]
    r = os.path.normcase(os.path.realpath(root))
    for p in real:
        if r.startswith(os.path.normcase(os.path.realpath(p))):
            raise SystemExit(f"refused: {root} is a real data folder")


def prepare_profile(root):
    """The profile's own settings: past setup, Connect on, the AI voice off, AnkiConnect on a closed loopback port."""
    path = os.path.join(root, "settings.json")
    data = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    data.update(setup_seen="3.0", onboarding_completed=True, connect_enabled=True, enable_irodori=False,
                anki_connect_url="http://127.0.0.1:9")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    with open(os.path.join(root, "local", "window_state.json") if os.path.isdir(os.path.join(root, "local"))
              else os.path.join(root, "window_state.json"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "geometry": [0, 32, 1280, 720], "maximized": False, "tab": "current"}, f)


def settings_hash(root):
    try:
        with open(os.path.join(root, "settings.json"), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def library_size(language="ja"):
    """(The child.) The items its library's store holds."""
    import sqlite3
    from app import library_store, path_utils
    path = library_store.library_db_path(language, path_utils.get_data_path(language))
    conn = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)
    try:
        return conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def pins(a, tree, root):
    """What this child must turn out to have run (`bench_validity._pins` holds it to that)."""
    def git(*args, private=False):
        where = ["--git-dir", tree + ".priv.git", "--work-tree", tree] if private else ["-C", tree]
        return subprocess.run(["git", *where, *args], capture_output=True, text=True)
    private = os.path.isdir(tree + ".priv.git")
    changed = [git("status", "--porcelain", "--", "app", "modules", "templates")]
    changed += [git("status", "--porcelain", "--untracked-files=no", private=True)] if private else []
    built = subprocess.run([sys.executable, "-m", "compileall", "-q", "app", "modules"], cwd=tree, capture_output=True)
    n = os.cpu_count() or 1
    mask = 0b101 if a.laptop else (1 << n) - 1
    return {"nonce": uuid.uuid4().hex, "tree": tree, "commit": git("rev-parse", "HEAD").stdout.strip(),
            "private": git("rev-parse", "HEAD", private=True).stdout.strip() if private else None,
            "dirty": any(c.returncode or c.stdout.strip() for c in changed), "compiled": built.returncode == 0,
            "missing_base": [k for k, c in BASES.items() if git("merge-base", "--is-ancestor", c, "HEAD").returncode],
            "settings": settings_hash(root), "library": a.library, "size": a.size, "mask": mask,
            "cores": bin(mask).count("1"), "priority": "below" if a.laptop else "normal",
            "share": "2 cores" if a.laptop else "all cores", "job": a.job, "ticker": not a.no_ticker}


def cells_of(a, r):
    """One child's result -> a cell for each gesture asked for that has a repeat policy, measured or not."""
    plan = r.pop("plan")
    got = dict(r.get("got") or {}, exit=r.get("exit"), timed_out=r.get("timed_out"),
               errors=[r["error"][:300]] if r.get("error") else
               [s for s in r.get("skipped") or () if "Error" in s or "Exception" in s])
    out = []
    for g in a.only.split(",") if a.only else GESTURES:
        for name in MOMENTS_OF[g]:
            if name not in PER_REP:
                continue
            m = (r.get("gestures") or {}).get(name) or {}
            windows, acts = (n * a.reps for n in PER_REP[name])
            out.append({"plan": dict(plan, gesture=name, windows=windows, acts=acts, saves=name == "move-key",
                                     motion=name == "move-key" or name.endswith("-scroll")),
                        "got": got, "load": r.get("load"), "windows": m.get("windows"), "acts": m.get("acts"),
                        "gap_ms": m.get("gap_max_ms"), "threads": m.get("threads")})
    return out


def one_child(a, scale, mode):
    tree = os.path.abspath(a.tree or ROOT)
    if a.profile:
        root = os.path.abspath(a.profile)
        refuse_real(root)
        prepare_profile(root)
    else:
        root = tempfile.mkdtemp(prefix="gestures-")
        prepare_profile(root)                            # past setup: the window itself, never the first-run wizard
    scratch = tempfile.mkdtemp(prefix="gestures-out-")
    try:
        a.plan = pins(a, tree, root) if a.cells else None
        r = _run_child(a, scale, mode, tree, root, os.path.join(scratch, "result.json"))
        if a.cells:
            r["plan"] = a.plan
        if a.lock_times:
            records = []
            for path in glob.glob(os.path.join(scratch, "locks", "*.json")):
                with open(path, encoding="utf-8") as f:
                    records += json.load(f)
            r["locks"] = {"writes": len(records), "waits": bench_validity.holders(records)[:40]}
        return r
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        if not a.profile:
            shutil.rmtree(root, ignore_errors=True)


def _run_child(a, scale, mode, tree, root, out):
    env = dict(os.environ)
    for k in ("QT_QPA_PLATFORM", "SURASURA_FREEZE_MOTION", "QT_SCALE_FACTOR", "SURASURA_HUD"):
        env.pop(k, None)
    if a.offscreen:
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["QT_SCALE_FACTOR"] = repr(scale / 100)
    elif scale:
        env["QT_SCALE_FACTOR"] = repr(scale / 100 / system_scale())
    env.update(SURASURA_TEST_ROOT=root, APPDATA=os.path.join(root, "appdata"),
               LOCALAPPDATA=os.path.join(root, "localappdata"), PYTHONPATH=tree, PYTHONIOENCODING="utf-8",
               SURASURA_INSTANCE_NAME=f"surasura-gestures-{os.getpid()}-{scale}-{mode}",
               PYTHONUSERBASE=os.environ.get("PYTHONUSERBASE") or os.path.join(os.environ.get("APPDATA", ""), "Python"))
    env.pop("SURASURA_LOCK_TIMES", None)
    if a.lock_times:
        env["SURASURA_LOCK_TIMES"] = os.path.join(os.path.dirname(out), "locks")
    cmd = [sys.executable, os.path.abspath(__file__), "--child", "--mode", mode, "--out", out, "--reps", str(a.reps),
           "--job", a.job, "--timeout", str(a.timeout)] + (["--laptop"] if a.laptop else []) + \
          (["--only", a.only] if a.only else []) + (["--no-ticker"] if a.no_ticker else []) + \
          (["--lock-times"] if a.lock_times else []) + \
          (["--cells", a.cells, "--nonce", a.plan["nonce"]] if a.cells else [])
    t = time.perf_counter()
    try:
        proc = subprocess.run(cmd, env=env, cwd=tree, timeout=a.timeout + 120, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return {"error": "the child hung past --timeout + 120 s", "scale": scale, "mode": mode}
    if not os.path.exists(out):
        return {"error": f"no result (exit {proc.returncode}): {proc.stderr[-2000:]}", "scale": scale, "mode": mode}
    try:
        with open(out, encoding="utf-8") as f:
            r = json.load(f)
    except ValueError as e:
        return {"error": f"a broken result (exit {proc.returncode}): {e}", "scale": scale, "mode": mode}
    r.update(scale=scale, wall_s=round(time.perf_counter() - t, 1), exit=proc.returncode)
    return r


def table(out):
    lines = [f"# bench_gestures · {out['meta']}", ""]
    for r in out["results"]:
        head = f"## {r.get('mode')} · {r.get('scale')} % · dpr {r.get('dpr')} · job {r.get('job')} · laptop {bool(r.get('laptop'))}"
        lines += [head + (f" · ERROR {r['error'][:300]}" if r.get("error") else ""), ""]
        if r.get("mode") == "timed":
            lines += ["| gesture | reps | ticks | gap p95 | gap max | >16.7 | >33 | dropped | busy % | input p95 | input max "
                      "| frame/input p50 | frame/input p95 |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
            for name, m in (r.get("gestures") or {}).items():
                lines.append(f"| {name} | {m['reps']} | {m['ticks']} | {m['gap_p95_ms']} | {m['gap_max_ms']} | "
                             f"{m['over_16']} | {m['over_33']} | {m['dropped']} | {m['busy_pct']} | "
                             f"{m['input_p95_ms']} | {m['input_max_ms']} | {m.get('frame_p50_ms')} | "
                             f"{m.get('frame_p95_ms')} |")
        elif r.get("mode") == "counted":
            for name, m in (r.get("gestures") or {}).items():
                top = ", ".join(f"{k} {v}" for k, v in list(m.get("per_rep", {}).items())[:14])
                lines.append(f"- **{name}** (per rep): {top}")
        if r.get("skipped"):
            lines.append(f"\nskipped: {r['skipped']}")
        lines.append("")
    return "\n".join(lines)


def read_budgets(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["timed"]


def check_budgets(out, path):
    """Each budgeted moment of the gestures a timed child was asked for, at the budgets' condition (150 %, --laptop, no
    job): -> the lines over (empty: within every one). Other scales and a job's run are figures to read, never judged.
    A run that measured nothing never passes: a child with no result, one stopped by its timeout, a gesture that
    raised, a budgeted figure not measured (its moment never began, or no input reached it), no child judged at all."""
    budgets = read_budgets(path)
    over, judged = [], 0
    for r in out["results"]:
        if r.get("error"):
            over.append(f"{r.get('scale')} % {r.get('mode')}: {r['error'][:200]}")
            continue
        if r.get("mode") != "timed" or r.get("scale") != BUDGET_SCALE or not r.get("laptop") or r.get("job") != "none":
            continue
        judged += 1
        scale = r["scale"]
        if r.get("timed_out"):
            over.append(f"{scale} %: stopped by --timeout before its last gesture")
        over += [f"{scale} % {s}" for s in r.get("skipped") or () if "Error" in s or "Exception" in s]
        gestures = r.get("gestures") or {}
        due = {"idle-late"} | {m for g in r.get("wanted") or GESTURES for m in MOMENTS_OF.get(g, ())}
        for name, limits in budgets.items():
            if name not in due:
                continue
            m = gestures.get(name) or {}
            for k, limit in limits.items():
                if m.get(k) is None:
                    over.append(f"{scale} % {name}: {k} not measured")
                elif m[k] > limit:
                    over.append(f"{scale} % {name}: {k} {m[k]} > {limit}")
    if not judged:
        over.append(f"no timed child at {BUDGET_SCALE} % --laptop with no job: nothing judged")
    return over


def main_parent(a):
    scales = [int(s) for s in a.scales.split(",") if s.strip()]
    modes = a.mode.split(",")
    results, cells = [], []
    for scale in scales:
        for mode in modes:
            r = one_child(a, scale, mode)
            if a.cells:
                cells += cells_of(a, r)
                if not a.offscreen and any(bench_validity.judge(c)["outcome"] == bench_validity.SUSPECT for c in cells):
                    r = one_child(a, scale, mode)            # another program was in the way: measured once more
                    cells += cells_of(a, r)
            results.append(r)
            print(f"{mode} {scale} %: {len(r.get('gestures') or {})} gestures · {r.get('wall_s')} s"
                  + (f" · ERROR {r['error'][:400]}" if r.get("error") else ""), flush=True)
    out = {"meta": {"tree": os.path.abspath(a.tree or ROOT), "profile": a.profile, "laptop": a.laptop, "job": a.job,
                    "reps": a.reps, "offscreen": a.offscreen, "system_scale": system_scale()}, "results": results}
    md = table(out)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        with open(os.path.splitext(a.json)[0] + ".md", "w", encoding="utf-8") as f:
            f.write(md)
    print(md)
    if a.cells:
        with open(a.cells, "w", encoding="utf-8") as f:
            json.dump({"cells": cells, "locks": [r.get("locks") for r in results]}, f, ensure_ascii=False)
        print(bench_validity.table(cells))
    if a.budgets:
        over = check_budgets(out, a.budgets)
        for line in over:
            print("OVER BUDGET:", line)
        return 1 if over else 0
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", help="a learner-shaped test root, used in place (never a real data folder)")
    ap.add_argument("--tree", help="the repo whose window runs (default: this one)")
    ap.add_argument("--scales", default="150")
    ap.add_argument("--mode", default="timed", help="timed, counted, profiled (comma-separated: one child each)")
    ap.add_argument("--laptop", action="store_true", help="two physical cores, below-normal priority")
    ap.add_argument("--job", default="none", choices=JOBS)
    ap.add_argument("--only", help="these gestures only: " + ",".join(GESTURES))
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--offscreen", action="store_true", help="Qt's offscreen platform (no window on this desktop)")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--json", help="the JSON (a .md table beside it)")
    ap.add_argument("--budgets", nargs="?", const=BUDGETS, help="exit 1 when a timed gesture is over its budget")
    ap.add_argument("--cells", help="keep the evidence and write one judged cell a gesture here (Windows)")
    ap.add_argument("--library", help="--cells: the library's name in the table (lib2k, lib20k)")
    ap.add_argument("--size", type=int, help="--cells: the items the profile's library must hold")
    ap.add_argument("--no-ticker", action="store_true", help="the baseline: no 1 ms timer, no forced Windows timer")
    ap.add_argument("--lock-times", action="store_true", help="who held a store while someone waited")
    ap.add_argument("--nonce", help=argparse.SUPPRESS)
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--out", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    unknown = [g for g in (a.only or "").split(",") if g and g not in GESTURES]
    if unknown:
        ap.error(f"--only: not a gesture: {', '.join(unknown)} (the gestures: {', '.join(GESTURES)})")
    if a.child:
        return main_child(a)
    if a.cells and (a.mode != "timed" or "," in a.scales or not a.library or a.size is None):
        ap.error("--cells: --mode timed, one --scales, --library and --size")
    return main_parent(a)


if __name__ == "__main__":
    sys.exit(main())
