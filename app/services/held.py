"""The window held (FREEZE-MEASURE, 3.0.22, 2026-12-01): one line in the app's log each time the window's thread is held
1 s or more, and why. Qt-free; one per window (`ShellWindow.held`). **A measurement only:** nothing here changes what
the window does (a fix waits until a held window is caught with its cause).

Why: a freeze on a laptop (11-30, on battery) left gentle's lines — its own thread's — and nothing that said how long
the window's thread was held, or by what (TheForge `_work/inbox/reports-2026-12-01/f-hours.md` § f2).

**How.** The beat is the bar's poll (`shell.POLL_MS`, 500 ms: a timer the window runs anyway, so no new wake-up of
the window's thread): each poll calls `beat()`, and a beat that comes AT_LEAST_S or more past its time ends a hold.
The hold's length is that lateness — at most one beat under the real hold (the hold began somewhere in the beat
before it), so every hold of 1.5 s or more is caught, and one of 1.0–1.5 s when it began late in its beat. A watcher
thread (`held`) looks every LOOK_EVERY_S: while the beat is LOOK_AFTER_S or more overdue it reads the window's
thread's Python stack (`sys._current_frames`) and, at a hold's first look, the jobs running (the registry's list).
Its look needs Python's lock: while one C call holds it (a decode on a worker, ~160–270 ms) the watcher waits too,
and a hold no look reached says so (`no look`). Not `faulthandler.dump_traceback_later`, which runs without that lock:
on 3.11 it starts a new OS thread at every re-arm (one per beat), keeps one slot a process, and writes every thread's
stack raw to a file — no cap, no one line.

**The line** (`window (held): …`, written by the watcher, never a file on the window's thread): `held 1.3 s` · the
page (`page()`: Settings with its lit section) · `jobs` (kinds only: a job's label can carry a title) · gentle's state
(`machine()`: one job at a time and why, the CPU's share) · `where`: the place seen most (file names and functions
only: no folder, nothing to scrub), of how many looks and places. At most PER_MINUTE lines in a rolling minute; the
next line says how many holds were not logged.

**Off until `start()`** (the window's after its first frame, outside the tests' `SURASURA_NO_UI_TIMERS`): a beat before
it, or after `stop()`, counts nothing — a start-up's long first frame is not a hold.
"""
import collections
import os
import sys
import threading
import time

AT_LEAST_S = 1.0                # a hold this long or longer leaves a line
LOOK_EVERY_S = 0.25             # the watcher's look
LOOK_AFTER_S = 0.25             # the beat this much overdue: the watcher reads the window's thread's stack
DEPTH = 4                       # frames named in `where`, innermost first
PLACES = 8                      # different places kept for one hold (more are counted, not kept)
PER_MINUTE = 3                  # lines in a rolling minute at most
MINUTE_S = 60.0


def _log(line):
    try:
        from app.path_utils import write_app_log
        write_app_log(f"window (held): {line}")
    except Exception:
        pass


def where(frame, depth=DEPTH):
    """`file.py:line function ← …`, innermost first, `depth` frames; file names only."""
    parts = []
    while frame is not None and len(parts) < depth:
        code = frame.f_code
        parts.append(f"{os.path.basename(code.co_filename)}:{frame.f_lineno} {code.co_name}")
        frame = frame.f_back
    return " ← ".join(parts)


class Held:
    """`every_s`: the beat's interval. Callables, each asked inside a try: `page()` -> words (the window's thread, at
    a hold's end); `machine()` -> words or None (gentle's state, the same); `jobs()` -> the kinds running (the
    watcher's first look of a hold, and the hold's end). Stand-ins (tests): `log(line)`, `clock` (monotonic),
    `frames()` (`sys._current_frames`), `ident` (the window's thread; default the caller's)."""

    def __init__(self, every_s, page=None, machine=None, jobs=None, log=None, clock=None, frames=None, ident=None):
        self.every = every_s
        self._page = page or (lambda: None)
        self._machine = machine or (lambda: None)
        self._jobs = jobs or (lambda: ())
        self._log = log or _log
        self._clock = clock or time.monotonic
        self._frames = frames or sys._current_frames
        self.ident = threading.get_ident() if ident is None else ident
        self.on = False
        self.beats = 0                  # beats counted while on (a test waits on it)
        self._lock = threading.Lock()   # (held for a few reads and writes, never for a stack's walk or a file)
        self._last = self._clock()      # the last beat
        self._places = collections.Counter()   # the hold under way: place -> looks
        self._looks = 0
        self._kinds = set()
        self._kinds_read = False
        self._lines = collections.deque()      # when each of the rolling minute's lines was made
        self._dropped = 0
        self._pending = []                     # lines made, for the watcher to write
        self._stop = threading.Event()
        self._thread = None

    # --- the window's thread ------------------------------------------------------------------------------------- #
    def start(self):
        """On: the beat counts from now, and the watcher's thread starts. Once."""
        if self._thread is not None:
            return self
        with self._lock:
            self._last = self._clock()
            self.on = True
        self._thread = threading.Thread(target=self._watch, name="held", daemon=True)
        self._thread.start()
        return self

    def stop(self, timeout=1.0):
        """Off: the watcher ends (joined) and a line still to write is written."""
        self.on = False
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        self.flush()

    def beat(self):
        """The bar's poll (every `every_s`). A beat AT_LEAST_S or more late ends a hold: its line is made (written by
        the watcher). Nothing while off."""
        if not self.on:
            return
        now = self._clock()
        with self._lock:
            late = now - self._last - self.every
            self._last = now
            self.beats += 1
            places, looks, self._places, self._looks = self._places, self._looks, collections.Counter(), 0
            kinds, self._kinds, self._kinds_read = self._kinds, set(), False
        if late < AT_LEAST_S:
            return
        while self._lines and now - self._lines[0] >= MINUTE_S:
            self._lines.popleft()
        if len(self._lines) >= PER_MINUTE:
            self._dropped += 1
            return
        self._lines.append(now)
        kinds |= set(self._ask(self._jobs, ()))
        parts = [f"held {late:.1f} s"]
        page = self._ask(self._page, None)
        if page:
            parts.append(f"page {page}")
        parts.append(f"jobs {', '.join(sorted(kinds))}" if kinds else "no job running")
        machine = self._ask(self._machine, None)
        if machine:
            parts.append(machine)
        if places:
            place, seen = places.most_common(1)[0]
            parts.append(f"where: {place} ({seen} of {looks} looks, {len(places)} "
                         f"{'place' if len(places) == 1 else 'places'})")
        else:
            parts.append("where: no look (every thread of the program waited: the PC asleep, or one call held "
                         "Python's lock)")
        if self._dropped:
            parts.append(f"{self._dropped} holds before it not logged ({PER_MINUTE} lines a minute at most)")
            self._dropped = 0
        with self._lock:
            self._pending.append(" · ".join(parts))

    @staticmethod
    def _ask(read, default):
        try:
            return read()
        except Exception:
            return default

    # --- the watcher's thread ------------------------------------------------------------------------------------ #
    def _watch(self):
        while not self._stop.wait(LOOK_EVERY_S):
            try:
                self.look()
            except Exception:           # the watcher never dies of a look
                pass
        self.flush()

    def look(self):
        """One look (the watcher's, every LOOK_EVERY_S; a test calls it): the lines made since written; while the beat
        is overdue, the window's thread's place counted (and, at a hold's first look, the jobs running)."""
        self.flush()
        with self._lock:
            last = self._last
        if not self.on or self._clock() - last < self.every + LOOK_AFTER_S:
            return
        frame = self._frames().get(self.ident)
        place = where(frame) if frame is not None else None
        del frame
        with self._lock:
            if self._last != last:
                return                  # the hold ended meanwhile: never counted into the next one
            if place is not None:
                if place in self._places or len(self._places) < PLACES:
                    self._places[place] += 1
                self._looks += 1
            first = not self._kinds_read
            self._kinds_read = True
        if first:
            kinds = set(self._ask(self._jobs, ()))     # (outside the lock: the registry's own lock is taken)
            with self._lock:
                if self._last == last:
                    self._kinds |= kinds

    def flush(self):
        """The lines made so far, written (the watcher's look, the stop)."""
        with self._lock:
            lines, self._pending = self._pending, []
        for line in lines:
            try:
                self._log(line)
            except Exception:
                pass
