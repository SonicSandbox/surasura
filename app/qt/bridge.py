"""The bridge (W2.1; the window's spec 04 §4.1): the only place a service's callback becomes a Qt signal.

The services (`app/services/`) are Qt-free and run their callbacks on their own threads (the settings writer's worker,
the job registry's caller, the status service's refresher). The window may touch a widget only on its own thread, so
each callback is re-emitted here as a signal of an object that lives on the GUI thread: Qt queues it there, in the
order the service called it, one at a time. No widget ever hears a service directly.

`run_in_worker(fn, then=…, failed=…)` is the other direction: work the GUI thread must not wait for (a file, SQLite,
a lock) runs on `QThreadPool` with a frozen input, and its answer comes back to the GUI thread the same way. The
function never touches a widget.

`Gate(obj)` is the one road from a service's thread into a Qt object (the bridge's, a `Relay`'s, the drag's and
Finished's relays, the search's answer): a thread emitting on a QObject at the moment the GUI thread deletes it crashes
the process — an access violation, no Python error to catch (round 8's crash: the writer's late landing on a relay the
window's deletion took). The gate's emit and the object's deletion never overlap, and once it is closed nothing more is
emitted.
"""
import functools
import sys
import threading
import traceback

from PyQt6.QtCore import QObject, QRunnable, Qt, QThreadPool, pyqtSignal, pyqtSlot

from app.services import window_idle


class Gate:
    """(Any thread.) `obj`'s signals as a service's callbacks. `emit(name, *args)` emits `obj.<name>` unless the gate
    is closed, looking the signal up afresh each time (a bound signal kept past its object's deletion calls freed
    memory: round 8's crash); `caller(name)` is that emit as one callback (the same object each call: a service can let
    it go by identity). `close()` — the object's deletion (its `destroyed`, on the deleting thread) or a window letting
    go — waits for an emit under way on another thread, and from its return nothing more is emitted. On the object's
    own thread no deletion can overlap the emit, so it takes no lock there (its direct slots never run under it). Make
    it on the GUI thread, for an object with a parent (a parentless one would wait for the cycle collector)."""

    def __init__(self, obj):
        self._lock = threading.Lock()
        self._home = threading.get_ident()        # the object's own thread (the GUI thread)
        self._obj = obj
        self._callers = {}
        obj.destroyed.connect(self.close, Qt.ConnectionType.DirectConnection)

    def close(self, *_):
        with self._lock:                          # (a service's emit under way holds it: waited for)
            self._obj = None

    @property
    def open(self):
        return self._obj is not None

    def emit(self, name, *args):
        if threading.get_ident() == self._home:
            self._emit(name, args)
            return
        with self._lock:
            self._emit(name, args)

    def _emit(self, name, args):
        obj = self._obj
        if obj is None:                           # a service calling back after the window let go: dropped, never
            return                                # raised into the service (it would log a fault)
        try:
            getattr(obj, name).emit(*args)
        except RuntimeError:                      # the C++ object went without its `destroyed` reaching the gate
            self._obj = None

    def caller(self, name):
        if name not in self._callers:
            self._callers[name] = functools.partial(self.emit, name)
        return self._callers[name]


class Bridge(QObject):
    """Make one per window, on the GUI thread, with the window's services. Connect widgets to its signals."""

    settings_written = pyqtSignal(object)        # tuple of the keys a landed write carried
    settings_held = pyqtSignal(object)           # True: the changes can't be written just now; False: they are
    jobs_changed = pyqtSignal(object)            # tuple of job views (the registry's snapshot)
    status_changed = pyqtSignal(object)          # the status service's Snapshot
    library_changed = pyqtSignal(object)         # the library reader's View (W2.2)
    # --- W3.5: the dashboard's duties
    update_changed = pyqtSignal(object)          # the update service's State
    generate_changed = pyqtSignal(object)        # the Generate controller's State
    automation_changed = pyqtSignal(object)      # automatic sync / Generate / 順's State
    chores_changed = pyqtSignal(object)          # the chores' State (Connect's line, Koe's port)
    indexed = pyqtSignal(object)                 # the indexer ran (its language)
    repaired = pyqtSignal(object)                # REPAIR-3: (language, what a Repair did), told at the next open
    words_marked = pyqtSignal(object)            # a word list's write landed (its language: `Services.words_heard`)
    stats_banked = pyqtSignal(object)            # a Generate's or a sync's Stats figures are banked (`tell_stats`)
    numbers_moved = pyqtSignal(object)           # the window's counts landed or changed (`Services.numbers_heard`)
    list_landed = pyqtSignal(object)             # a list the window didn't make is followed (`Services.lists_heard`)
    quit_asked = pyqtSignal(object)              # the update hands over: the window closes
    ukai_asked = pyqtSignal(object)              # 鵜 Ukai asks to pair (`ukai_pairing.Request`): the Allow card
    ukai_paired = pyqtSignal(object)             # 鵜 Ukai paired or forgotten: Settings' Ukai row (UKAI-S2)
    ukai_youtube = pyqtSignal(object)            # 鵜 Ukai's YouTube links (urls, release): the downloader's run (U-S3)
    ukai_finished = pyqtSignal(object)           # 鵜 Ukai saw a video finished: ✓ Done + its cards first (WATCH-FIRST)
    phone_changed = pyqtSignal(object)           # Piyo on the phone: a phone linked, unlinked, or the listener moved

    def __init__(self, settings=None, registry=None, status=None, library=None, parent=None):
        super().__init__(parent)
        self._gate = Gate(self)
        if settings is not None:
            settings.subscribe(lambda keys: self._emit("settings_written", tuple(keys)))
            on_held = getattr(settings, "on_held", None)             # (a test's stand-in may have none)
            if on_held is not None:
                on_held(lambda held: self._emit("settings_held", held))
        if registry is not None:
            registry.subscribe(lambda views: self._emit("jobs_changed", tuple(views)))
        if status is not None:
            status.subscribe(lambda snap: self._emit("status_changed", snap))
        if library is not None:
            library.subscribe(lambda view: self._emit("library_changed", view))

    def attach(self, updates=None, controller=None, automation=None, chores=None):
        """W3.5: the duties' callbacks as signals (each service calls back on its own workers)."""
        if updates is not None:
            updates.subscribe(lambda state: self._emit("update_changed", state))
        if controller is not None:
            controller.subscribe(lambda state: self._emit("generate_changed", state))
        if automation is not None:
            automation.subscribe(lambda state: self._emit("automation_changed", state))
        if chores is not None:
            chores.subscribe(lambda state: self._emit("chores_changed", state))
            chores.on_indexed(lambda language: self._emit("indexed", language))
            told = getattr(chores, "on_repaired", None)              # (a test's stand-in may have none)
            if told is not None:
                told(lambda language, note: self._emit("repaired", (language, note)))

    def tell_words(self, language):
        """(Any thread.) `Services.words_heard`'s: a Known, Ignore or Still learning write landed (BRIDGE-2)."""
        self._emit("words_marked", language)

    def tell_stats(self, language, began, counts=None):
        """(Any thread.) `Services.stats_heard`'s: the Stats figures read after a Generate or a sync are banked; that
        read `began` then (`time.monotonic`), with the counts of that version."""
        self._emit("stats_banked", (language, began, counts))

    def tell_numbers(self, language):
        """(Any thread.) `Services.numbers_heard`'s: the window's counts for `language` landed or changed."""
        self._emit("numbers_moved", language)

    def tell_list(self):
        """(Any thread.) `Services.lists_heard`'s: a list another program made is in, its numbers asked."""
        self._emit("list_landed", None)

    def ask_quit(self):
        """(Any thread.) The update service's `on_quit`: the window closes on its own thread."""
        self._emit("quit_asked", None)

    def ask_ukai(self, request):
        """(Any thread: the door's.) Ukai's pairing's `ask` (`app/services/ukai_pairing.py`, only while
        `door.EXTENSION_ON`): the Allow card opens on the window's thread."""
        self._emit("ukai_asked", request)

    def ukai_changed(self):
        """(Any thread: the door's at a claim, the window's at *Forget Ukai*.) Ukai's pairing's `changed`: Settings' Ukai
        row paints again on the window's thread (UKAI-S2)."""
        self._emit("ukai_paired", None)

    def tell_phone(self):
        """(Any thread: the listener's.) Piyo on the phone's `changed` (`app/piyo_phone/service.py`)."""
        self._emit("phone_changed", None)

    def run_ukai_youtube(self, urls, release, auto=False, captions=None):
        """(Any thread: the door's.) Ukai's `POST /v1/youtube` (`modules/ukai/youtube.py`, UKAI-S3): the links run on
        the window's thread, as if pasted in the downloader's window; `release()` once that run ends; `auto`: Ukai's
        automatic add of the video a tab opened (UKAI-YT-AUTO); `captions`: the video's own page captions, written with
        no download (UKAI-CAPTIONS)."""
        self._emit("ukai_youtube", (urls, release, auto, captions))

    def run_ukai_finished(self, job):
        """(Any thread: the door's.) Ukai's `POST /v1/study/…/finished` (`modules/ukai/study.py`, UKAI-WATCH-FIRST): its
        commands given on the window's thread, with their toast and Undo (`qt_youtube.finished`)."""
        self._emit("ukai_finished", job)

    def stop(self):
        """The window closed: no service's callback reaches a slot from here on. The quit runs on the window's thread
        after its loop ended, where a signal would reach its slot at once (a Generate dropped at quit would start a
        journey look and a token-store read as the process exits)."""
        self._gate.close()

    def _emit(self, signal, value):
        # A service may call back after the window closed (its thread outlives the bridge): dropped (`Gate`).
        self._gate.emit(signal, value)


class Relay(QObject):
    """(W3.4) One service callback as a signal, for a window that hands a Qt-free runner a callback (a tool's lines and
    its end, `app/services/tools.py`): `relay.call` is the callback (any thread), `said` arrives on the GUI thread, in
    order. Made on the GUI thread with a parent: once the parent is gone, a call is dropped — one queued already too
    (alpha 4 fix2: a worker's call is queued to the relay's own slot, which says it on the GUI thread; Qt drops an
    event queued to an object as it is deleted, never a plain function's: a slot ran after its window was gone)."""
    said = pyqtSignal(object)
    _heard = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._heard.connect(self._say)
        self._gate = Gate(self)

    def call(self, value=None):
        self._gate.emit("_heard", value)

    @pyqtSlot(object)
    def _say(self, value):
        self.said.emit(value)


class _Relay(QObject):
    done = pyqtSignal(object)
    failed = pyqtSignal(object)


class _Job(QRunnable):
    def __init__(self, fn, args, gate, pressed=False, extra=None, queued=None):
        super().__init__()
        self.fn, self.args, self.gate, self.pressed, self.extra = fn, args, gate, pressed, extra
        self.queued = queued                       # (a press queued past BURST_MAX: its pool)
        self.setAutoDelete(True)

    def run(self):
        if self.queued is not None:
            self.extra = _take_kept(self.queued)   # (a lent thread kept for it: given back at its end)
        try:
            self._run()
        finally:
            if self.extra is not None:
                _one_more(self.extra, -1)          # (the pool's thread it was given back: its count as it was)

    def _run(self):
        if not self.pressed:                       # HIER-P1: a press's own work is what he waits for — never held
            window_idle.wait()                     # Up next 2: a job starts while the window rests (never taking turns
        try:                                       # at Python's lock with the window's stretch: Needs you's gather at
            value = self.fn(*self.args)            # each Goal move)
        except BaseException as e:                 # the answer is the failure; the worker thread never dies of it
            self.gate.emit("failed", (e, traceback.format_exc()))
            return
        self.gate.emit("done", value)


PRESSED = 100                                      # a pressed job's place in the pool's queue: before every other
BEHIND = -1                                        # a T2 job's: after every T1 job waiting (0, Qt's own default)
BURST_MAX = 2                                      # HIER-P1 (M10): threads a pool is lent at once for presses, at most
_counts = threading.Lock()                         # (the pool's count raised and lowered from two threads)
_lent = {}                                         # pool -> the threads it is lent now (`_lend`)
_queued = {}                                       # pool -> presses queued past BURST_MAX, not started yet
_kept = {}                                         # pool -> lent threads kept for them (`_one_more`)


def _lend(pool):
    """HIER-P1 M10: a thread lent to `pool` for a pressed job that found every thread taken — at most `BURST_MAX` at
    once (a burst of presses never grows the pool without end; past it a press waits first in the queue, for a lent
    thread kept for it). -> True when lent (`_one_more(+1)` raises the count once the job is queued)."""
    with _counts:
        lent = _lent.get(pool, 0)
        if lent >= BURST_MAX:
            _queued[pool] = _queued.get(pool, 0) + 1
            return False
        _lent[pool] = lent + 1
        return True


def _take_kept(pool):
    """(A press queued past BURST_MAX starts.) -> `pool` when a lent thread was kept for it (it gives it back)."""
    with _counts:
        _drop(_queued, pool)
        if _kept.get(pool, 0):
            _drop(_kept, pool)
            return pool
        return None


def _one_more(pool, step):
    """HIER-P1: the pool's thread count raised (+1) for a pressed job lent one (`_lend`), or lowered (-1) as it ends —
    one count changed at a time; while a press queued past BURST_MAX waits, the thread stays lent for it instead."""
    with _counts:
        if step < 0:
            if _kept.get(pool, 0) < _queued.get(pool, 0):
                _kept[pool] = _kept.get(pool, 0) + 1
                return
            _drop(_lent, pool)
        pool.setMaxThreadCount(pool.maxThreadCount() + step)


def _drop(counts, pool):
    left = counts.get(pool, 0) - 1
    if left > 0:
        counts[pool] = left
    else:
        counts.pop(pool, None)


_pending = set()                                   # relays waiting for their answer (kept alive until it arrives)


# PyQt6 (6.11, sip 6.17) makes a Qt class's enums the first time anything looks one up, and two threads looking at
# once can each make their own: the loser's `QImage.Format` or `QPainter.CompositionMode` is then "unexpected type
# 'Format'" to every call that takes one — a cover decoded on the pool while the window's first paint used the same
# enum (Mado-SP: the bench window gone at its first frame; 7 of 150 fresh processes in a two-thread probe, 0 of 150
# warmed). The classes a worker draws or decodes with are looked at once on the GUI thread, before the pool's first job
WORKER_QT = (("PyQt6.QtCore", ("Qt", "QIODevice")),
             ("PyQt6.QtGui", ("QPainter", "QImage", "QImageReader", "QPainterPath", "QGradient", "QColor")))
_warmed = []


def warm_worker_types():
    """(The GUI thread, once.) Every enum of `WORKER_QT`'s classes made now — a type's `__dict__` makes all its lazy
    attributes at once. -> the classes warmed (the first call; then ())."""
    if _warmed:
        return ()
    import importlib
    out = []
    for module, names in WORKER_QT:
        mod = importlib.import_module(module)
        for name in names:
            cls = getattr(mod, name)
            cls.__dict__                            # (sip: all of the type's lazy attributes, its enums among them)
            out.append(cls)
    _warmed.append(True)
    return tuple(out)


def run_in_worker(fn, *args, then=None, failed=None, pool=None, pressed=False, tier=None):
    """Run `fn(*args)` on the thread pool; `then(value)` or `failed((exception, traceback))` runs on the GUI thread
    afterwards. Call it on the GUI thread. A failure with no `failed` handler is printed (never raised in the pool).
    A job waits for the window's rest before it starts (`window_idle.wait`) — unless `pressed` (HIER-P1: `press.run`,
    the work a press waits on, starts at once: on a thread of its own when every one of the pool's is taken, so it
    never queues behind background jobs already running).
    `tier`: a new call names it (`tests/test_tiers_declared.py`) — `window_idle.T1`, what the learner looks at, or
    `T2`, behind the scenes: it waits in the pool's queue behind every T1 job. A press's work is `press.run`'s."""
    if tier not in (None, *window_idle.TIERS):
        tier = window_idle.check_tier(tier, window_idle.site_of(fn))
    if not _warmed:
        warm_worker_types()                         # (before the pool's first job can look at a Qt enum)
    relay = _Relay()                               # made here, so it lives on the caller's (the GUI) thread
    gate = Gate(relay)                             # (the pool's emit and the relay's deletion never overlap)

    def finish(_):
        _pending.discard(relay)
        gate.close()
        relay.deleteLater()

    relay.dropped = False                          # `drop_answers`: an answer already queued is dropped as it lands

    def unless_dropped(callback):
        return lambda value: None if relay.dropped else callback(value)

    if then is not None:
        relay.done.connect(unless_dropped(then))
    if failed is not None:
        relay.failed.connect(unless_dropped(failed))
    else:
        relay.failed.connect(lambda info: print(f"A background task failed: {info[1]}", file=sys.stderr))
    relay.done.connect(finish)
    relay.failed.connect(finish)
    _pending.add(relay)
    pool = pool or QThreadPool.globalInstance()
    if not pressed:
        pool.start(_Job(fn, args, gate), BEHIND if tier == window_idle.T2 else 0)
        return relay
    full = pool.activeThreadCount() >= pool.maxThreadCount()
    lent = full and _lend(pool)
    pool.start(_Job(fn, args, gate, True, pool if lent else None, pool if full and not lent else None), PRESSED)
    if lent:                                        # skipping the rest's wait frees no thread a running job holds:
        _one_more(pool, +1)                         # one more, whose first job is this one (first in the queue)
    return relay


def drop_answers():
    """The window closed (its `closeEvent`, row 55's follow-up): every answer still to come is dropped where it comes
    back — never handed to a callback writing into a widget deleted by the time it lands (round 8: the journey's
    answer said into a bar already gone; a callback into a deleted widget raises at best, and can crash natively).
    One guard for every `run_in_worker` caller, never a check in each callback."""
    for relay in list(_pending):                    # (kept in `_pending`: a parentless relay let go here would be
        relay.dropped = True                        # deleted by whichever thread drops it last — the pool's; and an
        try:                                        # answer already on the window's queue is past blockSignals)
            relay.blockSignals(True)
        except RuntimeError:
            pass


def wait_for_workers(timeout_ms):
    """At the app's quit (W3.4; row 6's find): every answer still to come is dropped (the window is going), then the
    global pool is waited for, up to `timeout_ms` — a worker still running Python as the process ends can crash it.
    Called after the window closed, never while it shows. -> True when every worker ended in time."""
    drop_answers()
    return QThreadPool.globalInstance().waitForDone(int(timeout_ms))
