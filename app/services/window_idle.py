"""The window's idle, for the background threads of the window's process (Up next 2, Mado-UN 2026-11-07).

Python's lock changes hands every millisecond (`shell.prepare_process`): a worker thread that works while the window's
thread has events to handle takes turns with it, and the window's stretch — the press's paint, the save's view, a clock
frame — runs twice as long (Alt+↑ at 20,000 files: 7 ms of the window's own work stretched to 26 ms by the writer's
and the reader's threads). So the heavy background steps of the window's process start only while the window is idle:
the window says when it wakes and when it goes back to wait (the event dispatcher's *awake* / *aboutToBlock*, wired
by `app/qt/shell.py`), and a worker waits at the start of a step (`wait()`) while the window is awake — at most
`CAP_S`, so a window that never rests never stops the work. Without a window (the command line, the tests' services)
the window is always idle: nothing waits. Qt-free.

The hand-over has one owner, here: the window's own (awake / at rest), and finer ones held while something runs
(`hold` / `let_go`) — the finest in force wins, and the last one let go puts back the window's own, else what was set
before the first (someone's own setting since stays theirs). A save holds `SAVE_SWITCH_S` while it holds the store's
write lock (F13's leftover, Kura-F13 2026-11-12: a save gives the lock up at each of its ~70 SQLite steps and the
commit's ring, and waited for it back a whole interval each time a busy thread ran Python — a look's pass over 20,000
origins made a ~3 ms move save in 0.1–0.5 s); a re-order host in the window's own process holds 1 ms while it lives
(`replan_preview`). Under 1 ms two busy threads take turns at every step (Mado-SP: 3.5× as long; on Windows every
waiting thread spins: PERF-LOCATE, the window's own never under 1 ms there), so a save holds it
only while it holds the write lock — never while it waits for it, nor for a whole look: a window's save lasts
milliseconds; the long writes under the lock (the store's reset, a migration's or Repair's rebuild, a checkpoint) run
in the helper or once, with no other busy thread to take turns with.

The interaction hierarchy's declarations (HIER-DECLARE, K3; TheForge 3.0 tracks/window/work/timing-inspector/SPEC.md
§ 1.1, § 1.8): every start says its tier — `T0` the press, `T1` what the learner looks at, `T2` behind the scenes. A
thread declares through `thread(target, name=, tier=)`, a pool call through `bridge.run_in_worker(…, tier=)`, a job kind
in `jobs.TIERS`, a child through `power`'s start, a timer by its row in `tests/tiers_pending.py`; the old sites not
moved onto one yet are listed there by identity, and `tests/test_tiers_declared.py` fails on a start that is in neither. Each declared piece of work runs as one **dispatch** (`dispatch`): an id from one
process-wide counter, its site, its tier, its thread, the registry job it serves. In strict runs only
(`SURASURA_TIERS_STRICT`, set by the tests) a small ledger keeps each dispatch's start, its checkpoints (`checkpoint`)
and end, and the most CPU (`time.thread_time`: blocked I/O and sleeps don't count) between two of them; a T2 dispatch
over `PIECE_MS × 10` there, an unknown tier or kind, a thread started outside every declaration, is a **violation**,
kept here (`violation`) and failed by the test that owns it at its end — never raised into a batch half started
(ARCH-ADVERSARY-3 M9). Production keeps no ledger and never fails: an unknown kind is T2.
"""
import contextlib
import contextvars
import itertools
import os
import sys
import threading
import time

CAP_S = 0.05                    # a worker waits for the window's idle this long at most, each step
SPAN_S = 0.02                   # inside a step (`pause`): a window stretch younger than this is waited out, no older
SAVE_SPAN_S = 0.25              # ... and a save (`saving`, `step_aside`): most take 10 ms; a long one (a file's copy) holds nothing longer
PACED_S = 2.0                   # a long job's pauses, all together (`pacer`)

_idle = threading.Event()
_idle.set()
_saves = {}                     # the saves under way (`saving`): their thread -> when each began (perf_counter)
_saved = threading.Event()      # set while there is none
_saved.set()
_SAVES_LOCK = threading.Lock()  # held for a dict's change alone
_woke = [0.0]                   # when the window last woke from rest (perf_counter)
_switch = [None, None]          # Python's lock hand-over while the window is awake, and at rest (`set_switch`)
# While a save holds the store's write lock: the lock comes back to it at once — on Windows too, where under 1 ms
# Python waits 0 ms and every waiting thread spins (PERF-LOCATE, 2026-12-19: the window's awake hand-over is never
# finer than 1 ms there, `shell.AWAKE_SWITCH_INTERVAL_S`). A save's spin lasts only the milliseconds it holds the write
# lock, and it is what brings the lock back: at 1 ms each of its SQLite steps beside a busy Python pass waited a whole
# timed wait again, and the move took 0.98 s against F13's 0.2 s
# (`test_a_window_move_made_while_a_look_runs_python_saves_at_once_however_long_the_pass`, GitHub's Windows runner).
# But a spin needs a core of its own. On a PC of two (`FEW_CPUS`) a new plan's reads beside a move took both, and the thread
# that owned the lock got none, the window's own among them: a save of 1-6 s, the window frozen with it (HOLD-REST,
# 2026-12-23). There a save hands over at 1 ms too: the longest 0.2 s, and beside one busy pass 20-40 ms, not 2-6
FEW_CPUS = 2


def usable_cpus():
    """The logical CPUs this process may run on (Windows: its affinity mask — a PC's cores held to a few, a VM's share),
    else `os.cpu_count()`; at least 1."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32")
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.GetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t),
                                                 ctypes.POINTER(ctypes.c_size_t)]
            mine, system = ctypes.c_size_t(), ctypes.c_size_t()
            if k.GetProcessAffinityMask(k.GetCurrentProcess(), ctypes.byref(mine), ctypes.byref(system)) and mine.value:
                return bin(mine.value).count("1")
        elif hasattr(os, "sched_getaffinity"):
            return len(os.sched_getaffinity(0)) or 1
    except Exception:
        pass
    return os.cpu_count() or 1


def save_switch(platform, cpus):
    return 0.001 if platform == "win32" and cpus <= FEW_CPUS else 0.00025


SAVE_SWITCH_S = save_switch(sys.platform, usable_cpus())
_holds = []                     # finer hand-overs held while something runs (`hold`): a save's, a re-order host's
_handed = {"before": None, "set": None}   # (no window wired) the hand-over under the holds, and the last one set here
_SWITCH_LOCK = threading.Lock() # the hand-over is set by one at a time: the window's busy / rest, a hold, a let-go
# The awake hand-over is for a stretch's few milliseconds (a press, a save's view: Mado-SP's 7–26 ms). A stretch that
# goes on while a page is built in slices with no rest between them (`slice_ran`: Settings, ~135 turns of the loop) keeps
# the at-rest one from LONG_S on until the window rests: under 1 ms every waiting thread spins on Windows, and with the
# start's ten busy workers Settings took 21 s to build instead of 1.3 s (a 2,500-file library; the window's own share of
# Python's lock fell to about 1 %). Only then (OPEN-GAP, 2026-11-25): the start's own first stretch (20,000 files: ~0.9 s
# of the rows' first paint, Goal's dock, the level's pop-up) handed over as at rest from 0.1 s on kept the window's
# input 0.6–0.7 s late instead of 0.2 s (each of its events waited for a busy worker's whole millisecond). On Windows
# the window's awake and at-rest hand-overs are one 1 ms (`shell.AWAKE_SWITCH_INTERVAL_S`), so this changes nothing
# there; kept for the other platforms
LONG_S = 0.1
_long = [False]                 # this stretch outlasted LONG_S and ran a slice: at rest till the window rests
_sliced = [None]                # when a page built in slices last ran one (`slice_ran`; perf_counter)


def set_switch(awake, at_rest):
    """(The window's process, `shell.wire_idle`.) While the window is awake Python's lock changes hands every `awake`
    seconds — a stretch that runs a page's slices (`slice_ran`) for `LONG_S` at most, any other till it rests —, and
    every `at_rest` once it goes back to wait or that stretch goes on; (None, None): never changed here (Mado-SP)."""
    _switch[0], _switch[1] = awake, at_rest


def busy():
    """(The window's thread, at every turn of its loop: the dispatcher's *awake*.) It woke: it has events to handle —
    and, in the window's process, the lock comes back to it at once from a busy worker (`set_switch`); a stretch older
    than `LONG_S` that has run a page's slices since it woke (`slice_ran`) hands the lock over as at rest again (one
    clock read a turn, only then)."""
    if _idle.is_set():
        _woke[0] = time.perf_counter()
        with _SWITCH_LOCK:
            _idle.clear()
            _long[0] = False
            if _switch[0] is not None:
                _hand_over()
    elif (not _long[0] and _sliced[0] is not None and _sliced[0] >= _woke[0] and _switch[0] is not None
          and time.perf_counter() - _woke[0] > LONG_S):
        with _SWITCH_LOCK:
            if not _idle.is_set():
                _long[0] = True
                _hand_over()


def slice_ran():
    """(The window's thread, at each slice of a page built in slices with no rest between them: Settings' build, B4.)
    A stretch that has run one since it woke hands the lock over as at rest once it is older than `LONG_S` (`busy`);
    one without keeps the fine hand-over till it rests (the start's own first stretch). Nothing to end: a build that
    stops, however it stops, runs no more slices, and the next stretch is a press's again."""
    _sliced[0] = time.perf_counter()


def rest():
    """(The window's thread.) It goes back to wait: the background may work, the lock handed over as before (a hold
    still in force keeps its finer one, `hold`)."""
    with _SWITCH_LOCK:
        was = _idle.is_set()
        _idle.set()
        _long[0] = False
        if not was and _switch[1] is not None:
            _hand_over()


def hold(interval):
    """(Any thread, while something runs: a save under the store's write lock, `Store._writing`.) Python's lock changes
    hands every `interval` at most until it is let go (`let_go`, once per hold); a finer one in force stays."""
    with _SWITCH_LOCK:
        _holds.append(interval)
        _hand_over()


def let_go(interval):
    """(The holder.) Its hold ends; the last one's end puts back the window's own hand-over (awake or at rest, as its
    busy / rest would), else the one before the first hold, or someone's own set since."""
    with _SWITCH_LOCK:
        if interval in _holds:
            _holds.remove(interval)
            _hand_over()


def _hand_over():
    """(Under `_SWITCH_LOCK`.) The finest of the window's own (else the one in force before the holds) and the holds."""
    now = sys.getswitchinterval()
    own = _switch[1] if _idle.is_set() or _long[0] else _switch[0]
    if own is not None:
        _handed["before"] = own                     # (the window unwired under a hold falls back to its last own)
    else:
        if _handed["before"] is None or _handed["set"] is None or now != _handed["set"]:
            _handed["before"] = now                 # (none of ours in force, or someone set their own since: theirs)
        own = _handed["before"]
    want = min([own, *_holds])
    if want != now:
        sys.setswitchinterval(want)
    _handed["set"] = want if _holds else None


def wait(cap=None):
    """(A worker, at the start of a step.) Until the window is idle, `cap` seconds (`CAP_S`) at most. -> whether it
    is."""
    return _idle.wait(CAP_S if cap is None else cap)


def pause():
    """(A worker, between two short pieces of a long step: a view's rows, Goal's tiles.) While the window's stretch is
    young, wait for it to rest — `SPAN_S` after it woke at most, so a window that stays awake never holds the step back
    longer than one stretch; a window at rest costs one look (Up next 3: the reader's 20,000-file build took turns at
    Python's lock with the clock frames and the save's view)."""
    if _idle.is_set() or threading.current_thread() is threading.main_thread():
        return                                      # (the window's own thread never waits for itself)
    left = _woke[0] + SPAN_S - time.perf_counter()
    if left > 0:
        _idle.wait(left)


def step_aside():
    """`pause` for a read behind the scenes (a new plan's, the Stats figures'): a save under way (`saving`) goes first
    too, `SAVE_SPAN_S` from its start at most (HOLD-LANDING: a row moved just after a Generate saved in seconds beside
    those reads). Never under a lock a save takes; never in the list's own build (`pause`): row after row moved would
    hold back the very list the learner watches."""
    if _saves and threading.current_thread() is not threading.main_thread():
        with _SAVES_LOCK:                           # (a saving thread never waits for itself)
            began = None if threading.get_ident() in _saves else max(_saves.values(), default=None)
        left = began + SAVE_SPAN_S - time.perf_counter() if began is not None else 0
        if left > 0:
            _saved.wait(left)
    pause()


@contextlib.contextmanager
def saving():
    """(The window's writer, round one command.) A save is under way: the background's long steps let it go first
    (`step_aside`)."""
    me = threading.get_ident()
    with _SAVES_LOCK:
        _saves[me] = time.perf_counter()
        _saved.clear()
    try:
        yield
    finally:
        with _SAVES_LOCK:
            _saves.pop(me, None)
            if not _saves:
                _saved.set()


def pacer(most=PACED_S):
    """`step_aside` for one long job that calls it at every short piece (a plan's read): once it has waited `most` seconds
    in all it waits no more: its answer comes about that much later at the very most, whatever the learner does."""
    left = [most]

    def step():
        if left[0] > 0 and (_saves or not _idle.is_set()):
            t = time.perf_counter()
            step_aside()
            left[0] -= time.perf_counter() - t
    return step


def paced(items, every):
    """`items`, one `step_aside` before each `every`-th of them (a long loop behind the scenes)."""
    for i, item in enumerate(items):
        if not i % every:
            step_aside()
        yield item


def idle():
    return _idle.is_set()


# --- the interaction hierarchy's declarations (HIER-DECLARE, K3) ------------------------------------------------- #
T0, T1, T2 = 0, 1, 2
TIERS = (T0, T1, T2)
STRICT_ENV = "SURASURA_TIERS_STRICT"    # set by tests/conftest.py: the ledger kept, violations failed; never in production
PIECE_MS = 4                            # a T2 step's CPU (ms); strict fails one past × 10 (SPEC § 1.11)
# The sites (a dispatch's `site`) whose T2 steps may still run past PIECE_MS × 10 of CPU, each split by K6
# (HIER-DECLARE-ALL, a split adds no wait): filled from the strict runs, emptied by K6. (`thread_time` ticks 15.6 ms on
# Windows: a step reads in thirds of 47 ms.)
RUNTIME_PENDING = frozenset({
    "app.services.automation:AutoSync.maybe",           # 47 ms in tests/test_services_automation.py (HIER-DECLARE s1)
    "app.services.automation:AutoJunban.maybe",         # 62 ms, the same
    "app.services.automation:Automation._read_known",   # 47 ms, the same
    # the strict --all survey (HIER-DECLARE s2, 3.0-dev 229679ed): the source looks' steps, 47-78 ms in the window's
    # source tests (tests/qt/test_resort.py, test_window_sources*.py, test_source_looks_busy.py and others)
    "app.services.source_looks:SourceLooks._add",       # 47-78 ms
    "app.services.source_looks:SourceLooks._fresh",     # 47-78 ms
    "app.services.source_looks:SourceLooks._put_back",  # 47-62 ms
    "app.services.source_looks:SourceLooks._look",      # 47 ms
    "app.services.source_looks:SourceLooks._find_subs", # 47 ms
})
# One dispatch's record in the strict ledger — the schema K2 (HIER-MEASURE) reads too (SPEC v4 § 1.1, K3-DELTA D6):
# its id; where it was declared; its effective tier; the launch class of the process it runs in (`power`'s, else
# None); whether the learner pressed for it; the queue it waited in; when it could first run (monotonic s); what it
# waited on before that (a dispatch id or a job's); how long it was held on purpose (s, K4); its start and end
# (monotonic s); its outcome (done · failed · cancelled · superseded · closed · rejected); how late past its 20 s
# (s, K4); its CPU in ms per stretch (start → end of each step: one step a dispatch today).
EVENT_FIELDS = ("id", "site", "tier", "launch", "pressed", "queue", "eligible_at", "prerequisite", "hold", "start",
                "end", "outcome", "late", "cpu", "job", "parent", "thread")
OUTCOMES = ("done", "failed", "cancelled", "superseded", "closed", "rejected")


class TierError(RuntimeError):
    """A start with a tier that isn't T0 / T1 / T2, or a job kind with none (strict runs only: production goes on
    as T2)."""


def strict():
    """The tests' process (STRICT_ENV holds its pid): a child it starts inherits the variable and runs as in
    production — its ledger would be lost with it, and its starts are its own run's."""
    return os.environ.get(STRICT_ENV) == _PID


_PID = str(os.getpid())


class Dispatch:
    """One declared piece of work: `id` (process-wide, never reused), `site` (where it was declared:
    `module:function`, or `job:<kind>`), `tier` (None: a start still listed in tests/tiers_pending.py, not declared
    yet), `job` (the registry job's id it serves — its parent's when it names none —, else None), `parent` (the id of
    the dispatch that made it, else None: an id, never the object, so a queue call that puts the next keeps no chain
    of the ones before alive)."""
    __slots__ = ("id", "site", "tier", "job", "parent", "record", "cpu")

    def __init__(self, site, tier, job=None, parent=None):
        self.id, self.site, self.tier, self.job, self.parent = next(_ids), site, tier, job, parent
        self.record, self.cpu = None, None


_ids = itertools.count(1)
_current = contextvars.ContextVar("surasura_dispatch", default=None)
_LEDGER_LOCK = threading.Lock()
_ledger = {}            # strict only: dispatch id -> its record ({EVENT_FIELDS})
_violations = []        # strict only: (what, the site, the thread)


def current():
    """The dispatch running on this thread (a `Dispatch`), or None outside every declared one."""
    return _current.get()


def violation(what, site=None):
    """(Strict runs.) A declaration broken, kept where it happens for the test that owns it (its end fails it:
    `take_violations`), on whatever thread it happened — never raised into a batch half started (M9). Production:
    nothing."""
    if strict():
        with _LEDGER_LOCK:
            _violations.append((what, site, threading.current_thread().name))


_slow = []              # strict only: T2 steps past their CPU, kept for the survey until they fail a run (s2)


def slow(what, site=None):
    if strict():
        with _LEDGER_LOCK:
            _slow.append((what, site, threading.current_thread().name))


def take_slow():
    with _LEDGER_LOCK:
        out = list(_slow)
        del _slow[:]
    return out


def take_violations():
    """(The tests.) Every violation kept since the last call, and none kept after. -> a list of (what, site, thread)."""
    with _LEDGER_LOCK:
        out = list(_violations)
        del _violations[:]
    return out


def ledger():
    """(The tests.) {dispatch id: a copy of its record}."""
    with _LEDGER_LOCK:
        return {k: dict(v) for k, v in _ledger.items()}


def open_dispatches(forget=True):
    """(The tests, at a test's end.) The records enqueued or started with no outcome — work left open — and, with
    `forget`, the ledger emptied for the next test. -> a list of records."""
    with _LEDGER_LOCK:
        out = [dict(r) for r in _ledger.values() if r["outcome"] is None]
        if forget:
            _ledger.clear()
    return out


def check_tier(tier, site):
    """`tier` if it is T0 / T1 / T2 (or None: a start not declared yet, still listed); else a violation, and
    TierError in strict runs (T2 in production)."""
    if tier is None or tier in TIERS:
        return tier
    violation(f"tier {tier!r} is not T0 / T1 / T2", site)
    if strict():
        raise TierError(f"{site}: tier {tier!r} is not T0 / T1 / T2")
    return T2


def enqueue(site, tier, queue, job=None, pressed=None):
    """A piece of work asked for at `site` (a `module:function` string, or the callable itself: named only in strict
    runs, so production never formats one a call) and put in `queue` (a `Worker`'s name, the registry): its Dispatch,
    and in strict runs its record (`eligible_at` now). It is then run (`dispatch(…, queued=d)`) or settled
    (`settle`)."""
    keep = strict()
    if not isinstance(site, str):
        site = site_of(site) if keep or tier not in (None, *TIERS) else None
    made_in = _current.get()
    d = Dispatch(site, check_tier(tier, site), job if job is not None or made_in is None else made_in.job,
                 made_in.id if made_in is not None else None)
    if keep:
        d.record = {f: None for f in EVENT_FIELDS}
        d.record.update(id=d.id, site=site, tier=d.tier, pressed=pressed, queue=queue, eligible_at=time.monotonic(),
                        job=d.job, parent=d.parent, cpu=[])
        with _LEDGER_LOCK:
            _ledger[d.id] = d.record
    return d


def settle(d, outcome):
    """`d` ended without running, or its run's outcome is known: cancelled · superseded · closed · rejected (a closed
    queue's `put`) · done · failed. Once: a second is a violation (strict)."""
    if outcome not in OUTCOMES:
        raise ValueError(f"outcome must be one of {OUTCOMES}")
    r = d.record
    if r is None:
        return
    with _LEDGER_LOCK:
        if r["outcome"] is not None:
            again = True
        else:
            again = False
            r["outcome"] = outcome
            if r["end"] is None:
                r["end"] = time.monotonic()
    if again:
        violation(f"dispatch {d.id} settled twice ({r['outcome']}, then {outcome})", d.site)


@contextlib.contextmanager
def dispatch(site=None, tier=None, job=None, queued=None, queue=None):
    """Run the block as one dispatch — `queued` (from `enqueue`), else a new one of `tier`, declared at `site`,
    serving registry job `job` — this thread's `current()` until it ends, however it ends (restored in `finally`).
    Strict runs: its start, end, CPU (`time.thread_time`: blocked I/O and sleeps don't count) and outcome (failed on
    an exception, else done) recorded; a T2 step past PIECE_MS × 10 of CPU is a violation unless its site is in
    RUNTIME_PENDING. -> the Dispatch."""
    d = queued if queued is not None else enqueue(site, tier, queue, job)
    if d.record is None and strict():
        violation(f"dispatch {d.id} ran with no enqueue in the ledger (put around its queue)", d.site)
    token = _current.set(d)
    r = d.record
    if r is not None:
        r["start"], r["thread"] = time.monotonic(), threading.current_thread().name
        d.cpu = time.thread_time()
    outcome = "failed"
    try:
        yield d
        outcome = "done"
    finally:
        _current.reset(token)
        if r is not None:
            spent = (time.thread_time() - d.cpu) * 1000.0
            r["cpu"].append(spent)
            settle(d, outcome)
            if d.tier == T2 and spent > PIECE_MS * 10 and d.site not in RUNTIME_PENDING:
                # (a violation only where the run asks — SURASURA_TIERS_CPU=fail; the survey writes it down: on a
                # loaded PC a 15.6 ms tick turns 40 into 47, so the budget reads ±1 tick and a default fail would
                # be a flake. The s2 survey's steps are listed above; K6 splits them and decides the default)
                kept = violation if os.environ.get("SURASURA_TIERS_CPU") == "fail" else slow
                kept(f"a T2 step ran {spent:.0f} ms of CPU (budget {PIECE_MS * 10} ms): split it, or list its site in "
                     f"window_idle.RUNTIME_PENDING", d.site)


@contextlib.contextmanager
def serving(d):
    """The block runs as part of `d` (a registry job's start callback): `current()` is `d`, so a thread it makes
    (`thread`) serves the same job; restored in `finally`. Records no step of its own."""
    token = _current.set(d)
    try:
        yield d
    finally:
        _current.reset(token)


def site_of(target):
    """A callable's site: `module:qualname`."""
    return f"{getattr(target, '__module__', None) or '?'}:{getattr(target, '__qualname__', None) or repr(target)}"


def thread(target, *, name, tier, args=(), kwargs=None, daemon=True):
    """A thread whose work declares `tier` (an unstarted `threading.Thread`; its caller starts it): `target(*args,
    **kwargs)` runs as one dispatch, its site the target's `module:qualname`, its parent (and the registry job it
    serves) the dispatch that made it — a job's start (`jobs`). The guard (`tests/test_tiers_declared.py`) takes it
    as declared when its call names `tier=`."""
    d = enqueue(site_of(target), tier, "thread:" + name)
    kwargs = kwargs or {}

    def run():
        with dispatch(queued=d):
            target(*args, **kwargs)

    made = threading.Thread(target=run, name=name, daemon=daemon)
    made.surasura_dispatch = d.id                   # (the tests' reconciler: a declared start)
    return made
