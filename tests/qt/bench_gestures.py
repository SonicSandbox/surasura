"""The smoothness probe (2026-12-19): the gestures a learner makes, scripted, in the real window, and what
each costs the window's thread — so a change shows its dropped frames before a release does.

    python tests/qt/bench_gestures.py [--profile ROOT] [--scales 150] [--laptop] [--job none|mining]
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
  word grid at 60 Hz;
- `current-scroll` / `finished-scroll`: each list turned by the wheel to its end and back.

**The conditions:** `--scales` (each its own child at true scale, `QT_SCALE_FACTOR` over this desktop's own); `--laptop`
(the window's process on two physical cores at below-normal priority: a laptop-class share of this desktop); `--job
mining` (a stand-in Connect / Anki Miner job: two CPU-bound children at below-normal priority — the app's children's
class — on the same cores, a recorded `mine` job whose progress ticks 10 times a second through the registry, as the
bottom bar hears a real one, and an in-process reader thread parsing a progress line every 50 ms).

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
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
BUDGETS = os.path.join(HERE, "gesture_budgets.json")
FRAME_MS = 1000.0 / 60                          # a frame at 60 Hz
WORD = "videos"                                 # six letters a learner types (Settings' names are English)
GESTURES = ("tabs", "settings-scroll", "settings-search", "stats", "current-scroll", "finished-scroll")
APP_DIRS = (os.sep + "app" + os.sep, os.sep + "modules" + os.sep)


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
            rel = name.split(os.sep + "app" + os.sep, 1)[-1] if os.sep + "app" + os.sep in name else name
            out.append(f"{os.path.basename(name)}:{f.f_lineno}:{f.f_code.co_name}")
        f = f.f_back
    return " < ".join(out) or "?"


class Meter:
    """The gestures' moments and, by the mode, the gaps, the counts or the profiles of each."""

    def __init__(self, mode):
        self.mode = mode
        self.moment = None
        self.data = {}                           # moment -> {"gaps": [], "inputs": [], "counts": {...}, ...}
        self.order = []
        self.profiler = None
        self._last = None
        self.main = threading.main_thread()

    def begin(self, name):
        self.end()
        self.moment = name
        if name not in self.data:
            self.order.append(name)
            self.data[name] = {"gaps": [], "inputs": [], "counts": {}, "callers": {}, "io": {}, "reps": 0,
                               "wall_ms": 0.0}
        self.data[name]["reps"] += 1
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

    def input_took(self, ms):
        if self.moment is not None:
            d = self.data[self.moment]
            d["inputs"].append(ms)
            self._close_frame()
            d.setdefault("frames", []).append(0.0)           # this input's frame: its longest gap until the next

    def _close_frame(self):
        pass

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
    cum = sorted((r for r in rows if any(d in r[3] or True for d in APP_DIRS)), key=lambda r: -r[1])[:n]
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


def start_job(services):
    """`--job mining`: the stand-in job (see the module's text). -> its stop()."""
    burn = "import time\nwhile True:\n    sum(i * i for i in range(20000))\n"
    flags = 0x4000 | 0x08000000                           # BELOW_NORMAL_PRIORITY_CLASS | CREATE_NO_WINDOW
    kids = [subprocess.Popen([sys.executable, "-c", burn], creationflags=flags) for _ in range(2)]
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
    real_lookup = socket.getaddrinfo

    def lookup(host, *args, **kw):
        if host not in (None, "127.0.0.1", "::1", "localhost"):
            raise socket.gaierror(f"bench_gestures: no network ({host})")
        return real_lookup(host, *args, **kw)
    socket.getaddrinfo = lookup


def main_child(a):
    refuse_network()
    share = laptop_share() if a.laptop else None
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
    from PyQt6.QtGui import QKeyEvent, QMouseEvent, QWheelEvent
    from PyQt6.QtWidgets import QAbstractScrollArea, QApplication
    app = QApplication.instance() or QApplication([sys.argv[0]])
    from app.qt import shell
    meter = Meter(a.mode)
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
    def send(obj, event):
        t = time.perf_counter()
        QApplication.sendEvent(obj, event)
        meter.input_took((time.perf_counter() - t) * 1000)

    def wheel(area, dy=-120):
        vp = area.viewport()
        pos = QPointF(vp.width() / 2, vp.height() / 2)
        send(vp, QWheelEvent(pos, QPointF(vp.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, dy),
                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
                             False))

    def key(widget, ch, k):
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            send(widget, QKeyEvent(kind, k, Qt.KeyboardModifier.NoModifier, ch or ""))

    def move(widget, x, y):
        pos = QPointF(x, y)
        send(widget, QMouseEvent(QEvent.Type.MouseMove, pos, QPointF(widget.mapToGlobal(pos.toPoint())),
                                 Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))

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
        for direction in (-120, 120):
            n = 0
            while n < cap and (bar.value() < bar.maximum() if direction < 0 else bar.value() > bar.minimum()):
                wheel(area, direction)
                n += 1
                yield notch_ms
        meter.end()
        result.setdefault("notches", {})[name] = n
        yield 150

    # --- the gestures ---------------------------------------------------------------------------------------------- #
    def g_tabs():
        w = window()
        for _ in range(a.reps):
            for name in ("current", "finished", "stats", "needs", "settings", "current"):
                if name not in w.tab_buttons or w.tab_buttons[name].isHidden():
                    continue
                meter.begin(f"tab-{name}")
                w.show_tab(name)
                yield 600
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
        while not getattr(page, "built", True):
            yield 100
        page.scroll.verticalScrollBar().setValue(0)
        edit = page.search.edit
        edit.setFocus()
        yield 300
        for _ in range(a.reps):
            for ch in WORD:
                meter.begin("settings-search-key")
                key(edit, ch, Qt.Key(ord(ch.upper())))
                yield 150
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
        yield 200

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

    plan = {"tabs": g_tabs, "settings-scroll": g_settings_scroll, "settings-search": g_settings_search,
            "stats": g_stats, "current-scroll": g_list("current"), "finished-scroll": g_list("finished")}
    wanted = [g for g in GESTURES if not a.only or g in a.only.split(",")]

    def script():
        yield 2500                                       # the first frame, the reader's first view, the duties
        if a.job == "mining":
            state["stop_job"] = start_job(window().services)
            yield 1000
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
        yield 3000
        meter.begin("idle-late")                         # settled: every start-up chore done, nothing touched
        yield 5000
        meter.end()

    gen = script()

    def step():
        try:
            ms = next(gen)
        except StopIteration:
            finish()
            return
        QTimer.singleShot(int(ms), step)

    def finish():
        if state["stop_job"] is not None:
            state["stop_job"]()
        result["gestures"] = meter.summary()
        w = window()
        result["dpr"] = w.devicePixelRatioF() if w is not None else None
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
        QApplication.quit()

    if a.mode == "timed":
        ticker = QTimer()
        ticker.setTimerType(Qt.TimerType.PreciseTimer)
        ticker.setInterval(1)
        ticker.timeout.connect(meter.tick)
        QTimer.singleShot(0, ticker.start)
    QTimer.singleShot(0, step)
    QTimer.singleShot(a.timeout * 1000, finish)
    real_show = shell.ShellWindow.show_first

    def show_first(self, *args, **kw):                   # on this desktop, never taking the keyboard
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        return real_show(self, *args, **kw)
    shell.ShellWindow.show_first = show_first
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)           # the 1 ms timer at 1 ms (Windows' default is 15.6)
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
    real = [os.path.join(os.environ.get(v, ""), "Houseki") for v in ("APPDATA", "LOCALAPPDATA") if os.environ.get(v)]
    r = os.path.normcase(os.path.abspath(root))
    for p in real:
        if r.startswith(os.path.normcase(os.path.abspath(p))):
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


def one_child(a, scale, mode):
    tree = os.path.abspath(a.tree or ROOT)
    if a.profile:
        root = os.path.abspath(a.profile)
        refuse_real(root)
        prepare_profile(root)
    else:
        root = tempfile.mkdtemp(prefix="gestures-")
        prepare_profile(root)                            # past setup: the window itself, never the first-run wizard
    out = os.path.join(tempfile.mkdtemp(prefix="gestures-out-"), "result.json")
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
    cmd = [sys.executable, os.path.abspath(__file__), "--child", "--mode", mode, "--out", out, "--reps", str(a.reps),
           "--job", a.job, "--timeout", str(a.timeout)] + (["--laptop"] if a.laptop else []) + \
          (["--only", a.only] if a.only else [])
    t = time.perf_counter()
    proc = subprocess.run(cmd, env=env, cwd=tree, timeout=a.timeout + 120, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if not os.path.exists(out):
        return {"error": f"no result (exit {proc.returncode}): {proc.stderr[-2000:]}", "scale": scale, "mode": mode}
    with open(out, encoding="utf-8") as f:
        r = json.load(f)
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


def check_budgets(out, path):
    """Each timed gesture against its budget: -> the lines over it (empty: within every one)."""
    with open(path, encoding="utf-8") as f:
        budgets = json.load(f)["timed"]
    over = []
    for r in out["results"]:
        if r.get("mode") != "timed":
            continue
        for name, m in (r.get("gestures") or {}).items():
            b = budgets.get(name) or budgets.get(name.split("-")[0] + "-*")
            if not b:
                continue
            for k, limit in b.items():
                if m.get(k) is not None and m[k] > limit:
                    over.append(f"{r['scale']} % {name}: {k} {m[k]} > {limit}")
    return over


def main_parent(a):
    scales = [int(s) for s in a.scales.split(",") if s.strip()]
    modes = a.mode.split(",")
    results = []
    for scale in scales:
        for mode in modes:
            r = one_child(a, scale, mode)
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
    ap.add_argument("--job", default="none", choices=("none", "mining"))
    ap.add_argument("--only", help="these gestures only: " + ",".join(GESTURES))
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--offscreen", action="store_true", help="Qt's offscreen platform (no window on this desktop)")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--json", help="the JSON (a .md table beside it)")
    ap.add_argument("--budgets", nargs="?", const=BUDGETS, help="exit 1 when a timed gesture is over its budget")
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--out", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.child:
        return main_child(a)
    return main_parent(a)


if __name__ == "__main__":
    sys.exit(main())
