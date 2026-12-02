"""The window held (FREEZE-MEASURE, 3.0.22, 2026-12-01): one line in the app's log each time the window's thread is held
1 s or more, and why. Qt-free; one per window (`ShellWindow.held`). **A measurement only:** nothing here changes what
the window does (a fix waits until a held window is caught with its cause).

Why: a freeze on a laptop (11-30, on battery) left gentle's lines — its own thread's — and nothing that said how long
the window's thread was held, or by what (TheForge `_work/inbox/reports-2026-12-01/f-hours.md` § f2).

**How.** The beat is the bar's poll (`shell.POLL_MS`, 500 ms: a timer the window runs anyway, so no new wake-up of
the window's thread): each poll calls `beat()`, and a beat that comes AT_LEAST_S or more past its time ends a hold.
The hold's length is that lateness — at most one beat under the real hold (the hold began somewhere in the beat
before it), so every hold of 1.5 s or more is caught, and one of 1.0–1.5 s when it began late in its beat. A watcher
thread (`held`) looks once a beat (just after the beat was due) and, while the beat is LOOK_AFTER_S or more overdue,
every LOOK_EVERY_S (at most LOOKS_MAX a hold): then it reads the window's
thread's Python stack (`sys._current_frames`) and, at a hold's first look, the jobs running (the registry's list).
Its look needs Python's lock: while one C call holds it (a decode on a worker, ~160–270 ms) the watcher waits too.
A watcher that itself woke AT_LEAST_S or more late (every thread of the program waited: the PC asleep — the clock
counts a sleep — or one call held Python's lock) marks the hold with how long, and a hold no look reached says
`no look`. Not `faulthandler.dump_traceback_later`, which runs without that lock:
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
LOOK_EVERY_S = 0.25             # the watcher's look while the beat is overdue (on time: once a beat, after it was due)
LOOK_AFTER_S = 0.25             # the beat this much overdue: the watcher reads the window's thread's stack
LOOK_FLOOR_S = 0.05             # the watcher's shortest wait
LOOKS_MAX = 40                  # stacks read for one hold (its first 10 s): a long hang is named by its first looks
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
        self._paused = 0.0                     # the longest late wake of the watcher in the hold under way
        self._lines = collections.deque()      # when each of the rolling minute's lines was made
        self._dropped = 0
        self._pending = []                     # lines made, for the watcher to write
        self._stop = threading.Event()
        self._thread = None

    # --- the window's thread ------------------------------------------------------------------------------------- #
    def start(self):
        """On: the beat counts from now, and the watcher's thread starts. Once."""
        if self._thread is not None or self._stop.is_set():
            return self
        with self._lock:
            self._last = self._clock()
            self.on = True
        try:
            self._thread = threading.Thread(target=self._watch, name="held", daemon=True)
            self._thread.start()
        except Exception as e:          # (no thread to be had: the window goes on unmeasured)
            self.on, self._thread = False, None
            self._ask(lambda: self._log(f"the watcher didn't start: {e!r}"), None)
        return self

    def stop(self, timeout=1.0):
        """Off: the watcher ends (joined; its wait ends at once, so only a look or a write under way is waited for)
        and a line still to write is written. The window's: once it is hidden (its close)."""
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
            if late < AT_LEAST_S:
                if self._looks or self._kinds_read or self._paused:     # looks into a shorter hold go with it
                    self._places.clear()
                    self._kinds.clear()
                    self._looks, self._kinds_read, self._paused = 0, False, 0.0
                return
            places, looks, kinds, paused = self._places, self._looks, self._kinds, self._paused
            self._places, self._looks, self._kinds = collections.Counter(), 0, set()
            self._kinds_read, self._paused = False, 0.0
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
        parts.append(f"jobs {', '.join(sorted(map(str, kinds)))}" if kinds else "no job running")
        machine = self._ask(self._machine, None)
        if machine:
            parts.append(machine)
        if places:
            place, seen = places.most_common(1)[0]
            parts.append(f"where: {place} ({seen} of {looks} looks, {len(places)} "
                         f"{'place' if len(places) == 1 else 'places'})")
        else:
            parts.append("where: no look")
        if paused:
            parts.append(f"every thread of the program waited {paused:.1f} s of it (the PC asleep, or one call held "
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
        wait = LOOK_EVERY_S
        while True:
            asked = self._clock()
            if self._stop.wait(wait):
                break
            try:
                wait = self.look(woke_late=self._clock() - asked - wait)
            except Exception:           # the watcher never dies of a look
                wait = LOOK_EVERY_S
        self.flush()

    def look(self, woke_late=0.0):
        """One look (the watcher's; a test calls it): the lines made since written; while the beat is LOOK_AFTER_S
        overdue, the window's thread's place counted (and, at a hold's first look, the jobs running). -> seconds to
        the next look: LOOK_EVERY_S while overdue, else until the beat is (about twice a second on an idle window).
        `woke_late`: how late the watcher itself woke (AT_LEAST_S or more marks the hold: every thread waited)."""
        self.flush()
        with self._lock:
            last = self._last
            if woke_late >= AT_LEAST_S and self.on:
                self._paused = max(self._paused, woke_late)
        wait = last + self.every + LOOK_AFTER_S - self._clock()
        if not self.on or wait > 0:
            return max(LOOK_FLOOR_S, wait)
        if self._looks >= LOOKS_MAX:
            return LOOK_EVERY_S
        frame = self._frames().get(self.ident)
        place = where(frame) if frame is not None else None
        del frame
        with self._lock:
            if self._last != last:
                return LOOK_FLOOR_S     # the hold ended meanwhile: never counted into the next one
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
        return LOOK_EVERY_S

    def flush(self):
        """The lines made so far, written (the watcher's look, the stop)."""
        if not self._pending:
            return
        with self._lock:
            lines, self._pending = self._pending, []
        for line in lines:
            try:
                self._log(line)
            except Exception:
                pass
