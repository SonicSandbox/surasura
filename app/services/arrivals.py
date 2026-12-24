"""The arrivals worker's client (E2.2 D10, K9; the window's spec 04 §4.1): asks the warm worker process
(`app_entry.py arrivals-worker`, `app/arrivals_worker.py`) for an arrival's estimate and pick, from any thread, without
waiting on it.

    worker = ArrivalsWorker(registry, "ja")
    worker.estimate(path, placed=(), callback=lambda answer: …)     # returns the request's id at once
    worker.stop()                                                   # the window closing (the registry's quit does it too)

The process starts on first use, as a job in the registry (kind `arrivals-<language>`, automatic, `on_quit="cancel"`: it
shares nothing, so it never waits for another job — a Japanese and a Chinese worker run side by side — and the window's
quit ends it). What the worker prints (a crash's traceback) goes to `arrivals-worker-<language>.log` in the logs folder,
started again when it passes `LOG_CAP`. Requests are written and answers read on
the client's own threads; each answer goes to its request's callback (or `on_answer`) on the reader thread — a window
posts it to its own queue. Haya-LD: each request waits for its turn before it is sent (`gentle.hold`: you reviewing in
Anki, a busy computer, a heavier job on a gentle PC — the step between two estimates), and the worker's end is one
line in the app's log (how long it lived, its exit, how many it answered, and why the window ended it). The worker
ends by itself after its idle minutes: the next request starts it again, and a request the ending worker never
answered is sent once more to the new one. A worker that crashed answers each request it held with {"id", "error"}.
HIER-P1: while 鵜 Ukai is in use — its door asked anything (`keep_warm`), or a press asked an estimate — within
`WARM_S`, each request tells the worker to stay that long after it (`"idle"`), and a live worker whose stay runs short
is sent a `warm` request (never held for a turn): an arrival Ukai adds never waits for a cold start.
HIER-P1 (the request contract C0.5–C0.8, SPEC § 1.7): each worker is one attempt, owned from its launch to its settling
— whatever fails on the way (its launch, a request that can't be written, the child ending before it took one) ends in
`_ended` once; `BARREN_MAX` attempts in a row that answered nothing answer what is left with the error (never a loop of
starts); a stuck worker is found by its own watch, never by the writer a full pipe can block; a stop arms its kill
before it closes anything. A press goes first without moving the rest, a turn looks again at every answer, and a press
whose worker waits at a gate (a paused circle) is answered at once, nothing started for it (M7).
ARR-ONE: at most one automatic request is in the worker, the next written as its answer comes — so a press is the
worker's next request however many wait, and a file that ends the worker (a crash, or stuck) costs itself alone.
Nothing here imports Qt, Tk, pandas or the analyzer (the import guard).
"""
import collections
import itertools
import json
import os
import subprocess
import sys
import threading
import time

from app.services import jobs as jobs_module
from app.services import window_idle

KIND = "arrivals"               # the job's kind is this and the language: `kind_of`
LABEL = "Counting new arrivals"
GRACE = 2.0                     # s a worker asked to stop has to end before it is stopped
STUCK = 120.0                   # s a worker with a request may answer nothing before it is taken as stuck and ended
LOG_CAP = 1 << 20               # bytes: a worker's log past this starts again (the last one kept as .old)
WARM_S = 600.0                  # HIER-P1: s the worker stays after 鵜 Ukai's last ask (or a press's), never its 120 s
BARREN_MAX = 2                  # HIER-P1 C0.5: attempts in a row that answered nothing, then what is left gets the error
LOOK_S = 0.2                    # s between the writer's looks at its queue, and the watch's at the oldest unanswered


def kind_of(language):
    """The registry kind of `language`'s worker: one per language, never two of one (`jobs.RESOURCES`)."""
    return f"{KIND}-{language}"


def _log_file(language):
    """The worker's stderr: its log in the logs folder, opened to append (DEVNULL when it can't be)."""
    try:
        from app.path_utils import get_local_data_path
        folder = os.path.join(get_local_data_path(), "logs")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"arrivals-worker-{language}.log")
        try:
            if os.path.getsize(path) > LOG_CAP:
                os.replace(path, path + ".old")
        except OSError:
            pass
        return open(path, "ab")
    except Exception:
        return subprocess.DEVNULL


def command_line(language, args=()):
    """The worker's process command: the frozen app's own verb, or app_entry.py from source."""
    from app.path_utils import is_frozen
    verb = ["arrivals-worker", "--headless", "--language", language] + list(args)
    if is_frozen():
        return [sys.executable] + verb
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return [sys.executable, os.path.join(root, "app_entry.py")] + verb


class ArrivalsWorker:
    """One warm worker for one language. `args`: the analyzer's arguments of the Generate the window runs (default:
    the worker reads them from settings, as the window's Generate does); `on_answer(answer)`: for requests asked
    without a callback; `command`: the child's command line (a test's)."""

    def __init__(self, registry, language, args=(), on_answer=None, command=None):
        self.registry = registry
        self.language = language
        self.args = list(args)
        self.on_answer = on_answer
        self._command = command
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._pending = {}              # id -> [request, callback, times sent again, the attempt it was sent to]
        self._outbox = collections.deque()      # ids to write (`_take`: a press's first, the rest as `_sort_locked`)
        self._sorted = True             # ASK-ONCE: nothing asked or dropped since `_outbox` was put in order
        self._more = threading.Condition(self._lock)    # (an id put in the outbox)
        self._job = None                # the live job (True while it is being made)
        self._attempt = None            # HIER-P1: the live worker's `_Attempt` (its generation, what it was sent)
        self._attempts = itertools.count(1)
        self._barren = 0                # C0.5: attempts in a row that answered nothing
        self._pressed = set()           # Haya-LD: the ids a press asked (never held for a turn) not answered yet
        self._wake = threading.Event()  # UKAI-FAST: a press asked (or the worker ended) — the turn's nap ends at once
        self._proc = None
        self._closed = False            # `stop` alone sets it: a pause or a *Stop* ends the attempt, never the client
        self._dropped = set()           # ARR-PAUSE: the ids a plain *Stop* found waiting, answered as its worker ends
        self._warm_until = 0.0          # HIER-P1: Ukai (or a press) asked: each request keeps the worker until then
        self._stay_ends = 0.0           # ... the live worker's stay, as the last request told it
        self._owner = object()          # M6: this client, to the gate (a set of live press owners per kind)
        self._words = itertools.count(1)        # ... and each word's number: an older word never undoes a newer

    # --- asking ----------------------------------------------------------------------------------------------------- #
    def estimate(self, path, placed=(), callback=None, piece=None, pressed=False, show=None):
        """Ask for the estimate of the file at `path` (`placed`: the files placed since the plan, paths or
        {"path", "tier", "before", "after"}; or, with `piece` — a show's paths, one tuple its files' asks share — an
        index: the piece's first `placed` files, A4: held as the index and expanded only as it is written, so the
        worker reads the same request and keeps its answer under the same key). `pressed`: asked by a press (Finished's
        *What if*): never held for a turn (Haya-LD) — it goes before the estimates waiting for one. `show`: what its
        files' asks share however the piece grows between them (ASK-ONCE: `_sort_locked`). -> the request's id, at
        once."""
        if isinstance(placed, int) and not isinstance(placed, bool):
            return self._ask({"op": "estimate", "path": os.fspath(path), "placed": placed, "piece": piece or (),
                              "show": show}, callback, pressed)
        placed = [os.fspath(p) if not isinstance(p, dict) else dict(p, path=os.fspath(p["path"])) for p in placed]
        return self._ask({"op": "estimate", "path": os.fspath(path), "placed": placed}, callback, pressed)

    def drop(self, rid):
        """ASK-ONCE: the request `rid` is wanted no more (its file is asked anew): never sent, its callback never
        called. -> False when the worker has it already (its answer comes), or it was answered."""
        with self._lock:
            if rid not in self._pending or (self._attempt is not None and rid in self._attempt.sent):
                return False
            del self._pending[rid]
            self._sorted = False                    # (its id leaves the outbox there)
        self._unpress(rid)
        return True

    def study(self, path, title, scope, callback=None, facts=None):
        """鵜 Ukai's ▶ *Study this now* (UKAI-SCORE §8): the journey page's data for the file at `path` alone, as if
        first in NOW (`arrivals_worker.Worker.study`), asked as a press (never held for a turn). `facts`: the library
        item's own (`modules.ukai.study._item_facts`), or None for a title outside it. -> the request's id."""
        return self._ask({"op": "study", "path": os.fspath(path), "title": title, "scope": dict(scope),
                          "facts": facts}, callback, True)

    def reload(self, callback=None):
        """Build the view again (it does so by itself when the plan or the known words change)."""
        return self._ask({"op": "reload"}, callback)

    def stats(self, callback=None):
        """What the worker has worked out, and its memory."""
        return self._ask({"op": "stats"}, callback)

    def keep_warm(self, clock=time.monotonic):
        """HIER-P1: 鵜 Ukai's door asked something (its figures' poll, any thread): the worker stays `WARM_S` after now
        — a live one whose stay as last told ends sooner than half of that is sent a `warm` request (nothing worked
        out); none is started for it. -> True when one was sent."""
        now = clock()
        with self._lock:
            self._warm_until = max(self._warm_until, now + WARM_S)
            due = self._proc is not None and not self._closed and self._stay_ends < now + WARM_S / 2
            if due:
                self._stay_ends = now + WARM_S      # (one ping per half stay, however often the door is asked)
        if due:
            self._ask({"op": "warm"}, _nothing, start=False)
        return due

    def stop(self):
        """End the worker (and answer what it still held with an error); no request starts it again."""
        with self._lock:
            self._closed = True
            job = self._job
        if job is not None and job is not True:
            job.cancel()
        else:
            self._fail_all("the arrivals worker was stopped")

    @property
    def running(self):
        with self._lock:
            return self._proc is not None

    # --- inside ----------------------------------------------------------------------------------------------------- #
    def _ask(self, request, callback, pressed=False, start=True):
        with self._lock:
            rid = next(self._ids)
            closed = self._closed
            if not closed:
                self._pending[rid] = [dict(request, id=rid), callback, 0, None]
                if pressed:
                    self._pressed.add(rid)
                    self._warm_until = max(self._warm_until, time.monotonic() + WARM_S)   # HIER-P1
                self._outbox.append(rid)
                self._sorted = False
                self._more.notify()
                if pressed:
                    self._wake.set()        # (an estimate napping for its turn sees it now, not at the next look)
        if pressed and not closed:
            self._tell_gate()               # Haya-LD: the worker's job goes through the gate for it
        if closed:
            self._deliver(callback, {"id": rid, "op": request.get("op"), "error": "the arrivals worker was stopped"})
            return rid
        if start:
            self._ensure()                  # (`start` False, a `warm`: it rides with the next worker's start, if any)
        return rid

    def _ensure(self):
        """A live worker job: made when there is none (the registry starts it at once: it shares nothing). One a gate
        holds (a paused circle) answers the presses waiting on it (`_held`)."""
        with self._lock:
            if self._closed:
                return
            job = self._job
            if job is None:
                self._job = True
        if job is None:
            job = self.registry.submit(kind_of(self.language), LABEL, start=self._begin, cancel=self._cancel,
                                       automatic=True, on_quit="cancel")
            with self._lock:
                if self._job is True and job.state in jobs_module.LIVE:     # (cancelled meanwhile: the place is the
                    self._job = job                                         # next one's, `_cancel` — ARR-PAUSE)
                closed = self._closed
            if closed:                              # `stop` came while it was being made: no worker after it
                job.cancel()
                return
        if job is not True:
            self._held(job)

    def _held(self, job):
        """HIER-P1 M7: the worker's job waits at a gate a press doesn't open (the circle paused at the bar; the quit's
        hold) — each press waiting on it is answered now with the gate's reason, nothing started for it; what the rest
        asked waits for the gate as before. (The gentle scheduler's gate opens for a press: `_tell_gate` first.) So is a
        press asked while a paused worker still ends (ARR-PAUSE)."""
        if job.state == jobs_module.CANCELLING:
            reason = self.registry.paused(job.kind)
            if not reason:
                return                              # (a plain *Stop*: the next worker answers it)
        elif job.state == jobs_module.WAITING and self.registry.gate_holds(job):
            reason = job.reason or "it waits"
        else:
            return                                  # (one waiting for another job — an old client's — still goes)
        with self._lock:
            presses = sorted(rid for rid in self._pressed if rid in self._pending)
        for rid in presses:
            self._fail(rid, f"The arrivals worker waits: {reason}", held=bool(self.registry.paused(job.kind)))

    def _begin(self, job):
        with self._lock:
            self._job = job
        threading.Thread(target=self._run, args=(job,), name="arrivals-writer", daemon=True).start()

    def _run(self, job):
        """One attempt, owned from its launch to its settling (HIER-P1 C0.5–C0.8): start the child, write the requests
        as they come, and once it has ended settle what it left — `_ended` once, whatever failed on the way."""
        try:
            proc = self._launch()
        except Exception as e:                      # it can't start: each request waiting is answered, none re-sent
            self._ended(job, None, None, f"The arrivals worker couldn't start: {e}")
            return
        attempt = _Attempt(next(self._attempts), proc)
        with self._lock:
            self._proc, self._attempt = proc, attempt
            stop = self._closed or job.cancelled
        message, reading = None, False
        try:
            threading.Thread(target=self._read, args=(attempt,), name="arrivals-reader", daemon=True).start()
            reading = True
            window_idle.thread(self._watch, args=(attempt,), name="arrivals-watch", tier=window_idle.T2).start()
            job.started_process(getattr(proc, "pid", None))     # the update's wait list: this job's row alone
            if stop:
                _end_soon(proc)
            self._write(job, attempt)
        except Exception as e:                      # C0.6: anything unforeseen ends the child, never the settling
            message = f"The arrivals worker failed: {e}"
            _end_soon(proc)
            if not reading:                         # (no reader to see its end: reaped here)
                proc.wait()
                attempt.done.set()
        attempt.done.wait()
        _log_end(self.language, getattr(proc, "pid", None), time.monotonic() - attempt.began, proc.returncode,
                 attempt.answered, "stuck: stopped" if attempt.stuck else "the window ended it"
                 if job.cancelled or self._closed else message)
        self._ended(job, proc.returncode, attempt,
                    "The arrivals worker stopped answering." if attempt.stuck else message)

    def _launch(self):
        from app.path_utils import build_subprocess_env, is_frozen
        command = self._command or command_line(self.language, self.args)
        log = _log_file(self.language)
        try:
            from app.connect.power import popen_below_normal        # a7: below the window
            return popen_below_normal(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                      env=build_subprocess_env(is_frozen()),
                                      creationflags=0x08000000 if sys.platform == "win32" else 0)  # NO_WINDOW
        finally:
            if log is not subprocess.DEVNULL:
                log.close()                         # the child holds its own handle

    def _take(self, timeout):
        """HIER-P1 M7: the next id to write — a press's first (in the order asked), else `_sort_locked`'s — or None after
        `timeout`, or when woken with nothing to write. One taken and not sent goes back to the front (`_put_back`): the
        queue is never rotated. ARR-ONE: an automatic one stays in the queue while the worker holds another; its answer
        wakes this (`_read`)."""
        with self._more:
            rid = self._next_locked()
            if rid is None:
                self._more.wait(timeout)
                rid = self._next_locked()
            return rid

    def _next_locked(self):
        if self._pressed:
            for i, rid in enumerate(self._outbox):
                if rid in self._pressed:
                    del self._outbox[i]
                    return rid
        if not self._outbox:
            return None
        attempt = self._attempt
        if attempt is not None and attempt.automatic in self._pending:
            entry = self._pending.get(self._outbox[0])
            if entry is None or entry[0].get("op") != "warm":
                return None
        elif not self._sorted:                      # (only when one is to go: a show's asks come one by one)
            self._sort_locked()
        return self._outbox.popleft() if self._outbox else None

    def _sort_locked(self):
        """ASK-ONCE: what waits put in order, once for whatever was asked since the last time — each file taken leaves
        its show with fewer, so the order holds until something new is asked: what is no estimate first, then the show
        with the fewest files left, then the oldest, a show's own files in their order. A short show found while a long
        one is counted goes next; the long one goes on when no shorter one waits."""
        waits = [(rid, self._pending[rid][0]) for rid in self._outbox if rid in self._pending]
        shows, left, oldest = {}, collections.Counter(), {}
        for rid, request in waits:
            show = shows[rid] = request.get("show") or rid
            left[show] += request.get("op") == "estimate"
            oldest[show] = min(rid, oldest.get(show, rid))

        def place(waiting):
            rid, request = waiting
            if rid in self._pressed:
                return 0, rid, 0, rid
            at = request.get("placed")
            return left[shows[rid]], oldest[shows[rid]], at if isinstance(at, int) else 0, rid
        self._outbox = collections.deque(rid for rid, _request in sorted(waits, key=place))
        self._sorted = True

    def _put_back(self, rid):
        with self._more:
            self._outbox.appendleft(rid)
            self._more.notify()

    def _write(self, job, attempt):
        """The writer: each request, in its turn, to `attempt`'s child, until it ends."""
        proc, sent, done = attempt.proc, attempt.sent, attempt.done
        from app.services import gentle             # G2HMMV: an estimate in the worker is a heavy job on a gentle PC
        kind, marked = kind_of(self.language), [False]

        def answered():
            """Every estimate sent answered: the mark goes (asked with nothing to send and while the next waits its
            turn — a mark left on there would hold the rest, and a ja and a zh worker each other, for nothing; one that
            needn't wait is sent under the same mark: ARR-ONE)."""
            if marked[0]:
                with self._lock:
                    busy = any(r in self._pending for r in attempt.sent_at)
                if not busy:
                    marked[0] = False
                    gentle.working(kind, False)

        def nap(seconds):
            """The turn's wait between two looks: ended by the worker's end, a press asked meanwhile (UKAI-FAST:
            measured ~1 s beside Connect's mining, the scheduler's STEP_LOOK_S) or an answer (M7) — the look after it
            decides."""
            answered()
            self._wake.wait(seconds)
            self._wake.clear()
        taken = None                                # HIER-P1: taken from the queue, not sent yet — never in neither
        try:
            while not done.is_set():
                rid = taken = self._take(LOOK_S)
                if rid is None:
                    answered()
                    continue
                if done.is_set():
                    break                               # (ended as it was taken: back in the queue, below)
                with self._lock:
                    entry = self._pending.get(rid)
                if entry is None:
                    taken = None                        # (answered or failed already: nothing to send)
                    continue
                light = entry[0].get("op") == "warm"    # HIER-P1: a stay asked, nothing worked out: never held
                automatic = rid not in self._pressed and not light
                if automatic:                           # Haya-LD: the step between two estimates waits for its turn
                    # (a press's never does). It stops waiting only for a press still to send (sent first: this goes
                    # back to the front, behind it); a press already sent and waiting for its answer leaves it waiting
                    # its turn — never taken and put back again at once, which spun a core (found in train 53)
                    unsent = lambda: any(r not in sent for r in tuple(self._pressed))   # noqa: E731
                    gentle.wait_turn(kind, lambda: done.is_set() or job.cancelled or unsent(), nap)
                    if done.is_set() or unsent():
                        attempt.held = done.is_set()    # (C0.5: ended while it waited its turn — an idle end, no fault)
                        if done.is_set():
                            break
                        taken = None
                        self._put_back(rid)             # never sent: after the press that came
                        continue
                try:                                    # C0.6: a request that can't be written is answered with why;
                    line = (json.dumps(self._stay(_written(entry[0])), ensure_ascii=False) + "\n").encode("utf-8")
                except Exception as e:                  # the worker goes on with the rest
                    taken = None
                    self._fail(rid, f"The arrivals worker couldn't be asked: {e}")
                    continue
                with self._lock:
                    if rid not in self._pending:
                        taken = None                    # (ASK-ONCE: dropped while it waited its turn)
                        continue
                    sent.add(rid)                       # before writing: a worker that ends now is asked again after
                    attempt.sent_at[rid] = time.monotonic()     # (after its turn: a hold is no time it took to answer)
                    entry[3] = attempt.number
                    if automatic:
                        attempt.automatic = rid
                taken = None
                if not marked[0] and not light:
                    marked[0] = True
                    gentle.working(kind, True)
                try:                                    # (C0.7: a write into a full pipe blocks here; the watch's kill
                    proc.stdin.write(line)              # ends it)
                    proc.stdin.flush()
                except (OSError, ValueError):
                    break                               # it is ending: what it held is settled below
        finally:
            if taken is not None:                   # HIER-P1: taken as the worker ended (or an error): back in the
                self._put_back(taken)               # queue for the next worker (`_ended`), never lost
            if marked[0]:
                gentle.working(kind, False)         # ended (or ending, or an error): nothing in it holds the rest

    def _watch(self, attempt):
        """HIER-P1 C0.7: a worker alive but answering nothing for STUCK seconds is stopped — looked at on a thread of
        its own, so a write blocked on a child that stopped reading never keeps it from being found. ARR-LONG: counted
        from its last answer, or from the oldest request waiting when that was sent after it — a long show's requests
        are all sent together, and the worker is at work for as long as it answers them."""
        while not attempt.done.wait(LOOK_S):
            with self._lock:
                waiting = [t for r, t in attempt.sent_at.items() if r in self._pending]
                heard = attempt.heard
            if waiting and time.monotonic() - max(min(waiting), heard) > STUCK:
                attempt.stuck = True                # alive but answering nothing: ended, its requests answered
                _kill(attempt.proc)
                return

    def _stay(self, request, clock=time.monotonic):
        """HIER-P1: `request` as written — with `"idle"`, the seconds left of the warm stay, while Ukai (or a press)
        asked within `WARM_S`; the live worker's stay noted (`keep_warm` pings it before it runs out)."""
        now = clock()
        with self._lock:
            left = self._warm_until - now
            self._stay_ends = now + max(left, 0.0)
        return dict(request, idle=round(left, 1)) if left > 0 else request

    def _read(self, attempt):
        proc = attempt.proc
        try:
            for raw in proc.stdout:
                try:
                    answer = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue
                if not isinstance(answer, dict):
                    continue
                with self._lock:
                    entry = self._pending.get(answer.get("id"))
                    if entry is not None and entry[3] != attempt.number:
                        entry = None                # (M7: sent to another attempt — one id, its answer that one's)
                    if entry is not None:
                        self._pending.pop(answer.get("id"))
                        attempt.sent_at.pop(answer.get("id"), None)
                        self._more.notify()         # ARR-ONE: the next goes now, not at the writer's next look
                        attempt.answered += 1
                        attempt.heard = time.monotonic()
                        self._barren = 0            # (C0.5: an attempt that answers is no barren one)
                if entry is not None:
                    self._unpress(answer.get("id"))
                    self._deliver(entry[1], answer)
                    self._wake.set()                # M7: a turn waiting looks again at each answer (not its next look)
        except (OSError, ValueError):
            pass
        finally:
            proc.wait()
            attempt.done.set()
            self._wake.set()                # (a turn's nap ends with the worker)

    def _ended(self, job, returncode, attempt, message=None):
        """The child ended: its job finishes; a request it took and never answered is sent once more to a new worker
        after an ordinary end (idle, its input closed) — a press's after a crash too (HIER-P1; once: a second end
        answers it), never after a stuck end (it would wait as long again) — else answered with an error. ARR-ONE: the
        worker answers in the order it was asked, so what ended it is the oldest it had not answered; what was sent
        behind that goes to the next worker, and the piece's later files asked by themselves are answered with it (each
        is counted after it: it would be read, and end the worker, once for each of them). HIER-P1
        C0.5 / C0.8: what is answered is read with `_job`'s clearing (an ask after it is the next attempt's, never
        failed here), and `BARREN_MAX` attempts in a row that answered nothing answer all they left. ARR-PAUSE: one
        cancelled (`_cancel`) is no fault: what a plain *Stop* found waiting is answered, the rest — a pause's, or asked
        since — goes to the next worker, at once or with the resume."""
        sent = attempt.sent if attempt is not None else set()
        with self._lock:
            if self._attempt is attempt:
                self._attempt = None
            self._proc = None
            self._job = None
            self._stay_ends = 0.0
            stopping, cancelled = self._closed, job.cancelled
            dropped, self._dropped = self._dropped, set()
            warms = [rid for rid, e in self._pending.items() if e[0].get("op") == "warm"]
            for rid in warms:               # HIER-P1: a stay asked of the worker that ended — none started for it
                self._pending.pop(rid, None)
            idle = attempt is not None and attempt.held and returncode == 0 and not cancelled   # (ended as one waited)
            if attempt is None or attempt.answered or idle or cancelled or not self._pending:
                self._barren = 0
            else:
                self._barren += 1
            barren, self._barren = self._barren >= BARREN_MAX, 0 if self._barren >= BARREN_MAX else self._barren
            lost = [rid for rid in sorted(sent) if rid in self._pending]
            fault = next((rid for rid in attempt.sent_at if rid in self._pending), None) \
                if returncode and not cancelled and attempt is not None else None
            retry = []
            if stopping or returncode is None or barren:
                doomed = list(self._pending)        # every id this attempt leaves, none of the next one's
                gone = set(doomed)
                kept = [rid for rid in self._outbox if rid not in gone]
                self._outbox.clear()
                self._outbox.extend(kept)
            else:
                for rid in lost:
                    entry = self._pending[rid]
                    if cancelled and not attempt.stuck:
                        retry.append(rid)           # (its try isn't counted; a dropped one is answered below)
                        continue
                    if fault is not None and rid != fault:
                        retry.append(rid)           # (ARR-ONE: behind the one at fault, never begun: not counted)
                        continue
                    again = returncode == 0 or (rid in self._pressed and message is None)   # (a press: after a crash)
                    if again and entry[2] < 1:
                        entry[2] += 1
                        retry.append(rid)
                resent = set(retry)
                doomed = [rid for rid in self._pending if rid in dropped or (rid in sent and rid not in resent)]
                if fault in doomed:
                    doomed += [rid for rid in self._pending if rid not in self._pressed and rid not in sent
                               and _counted_after(self._pending[rid][0], self._pending[fault][0])]
                self._outbox.extendleft(reversed(retry))    # (first, in the order asked)
                if retry:
                    self._more.notify()
        ok = returncode == 0 or stopping or cancelled
        if message is None and not ok:
            message = f"The arrivals worker stopped (exit code {returncode})."
        job.finish(ok=ok, message=None if ok else message, cancelled=job.cancelled)
        why = ("the arrivals worker was stopped" if stopping or cancelled
               else message or "the arrivals worker ended before answering")
        for rid in doomed:
            self._fail(rid, why)
        if stopping or returncode is None or barren:
            return                                  # (never a loop of starts: the next request tries again)
        if idle:                                    # (C0.5: the next starts with that estimate's turn, or a press)
            window_idle.thread(self._after_turn, name="arrivals-turn", tier=window_idle.T2).start()
            return
        with self._lock:
            waiting = bool(self._pending)
        if waiting:
            self._ensure()

    def _after_turn(self):
        """HIER-P1 C0.5: the worker ended (its idle minutes, or at once) while the writer held an estimate for its turn
        — no fault, and no new worker for it until that turn comes (or a press, or a stop): never one start per end
        while a busy computer holds the turn."""
        from app.services import gentle

        def nap(seconds):
            self._wake.wait(seconds)
            self._wake.clear()
        gentle.wait_turn(kind_of(self.language), lambda: self._closed or self._job is not None or bool(self._pressed),
                         nap)
        with self._lock:
            waiting = bool(self._pending)
        if waiting:
            self._ensure()

    def _cancel(self, job):
        """The registry's cancel (the window quitting, `stop`, the circle paused, its *Stop*): close the worker's input
        — it ends — and stop it if it hasn't after GRACE seconds. Returns at once. ARR-PAUSE: it ends this worker,
        never the client. Under a pause what was asked by itself is kept, and waits at the gate for the resume; after a
        plain *Stop* it is answered as the worker ends (`_ended`). A press is answered now."""
        paused = self.registry.paused(job.kind)
        with self._lock:
            waiting = set(self._pending) if self._closed or not paused else set()
            now = {rid for rid in self._pressed if rid in self._pending}
            proc = self._proc if self._job is job else None     # (settled already: the worker now is the next one's)
            over = job.state == jobs_module.DONE        # ended before it started: nothing runs
            if over and self._job in (job, True):
                self._job = None
            if over or self._job is not job:            # (or `_ended` settled this one already)
                now |= waiting
            else:
                self._dropped = waiting - now
        for rid in sorted(now):
            self._fail(rid, "the arrivals worker was stopped", held=bool(paused) and not self._closed)
        if over:
            with self._lock:
                kept = bool(self._pending)
            if kept:
                self._ensure()                          # (a new job, at the pause's gate)
        elif proc is not None:                          # (None: starting — `_run` sees it and ends it the same way)
            _end_soon(proc)

    def _unpress(self, rid):
        """A press's request answered (or failed): the gate's way through closes with the last one."""
        with self._lock:
            if rid not in self._pressed:
                return
            self._pressed.discard(rid)
            last = not self._pressed
        if last:
            self._tell_gate()

    def _tell_gate(self):
        """HIER-P1: the gate told whether a press of this client waits, as it stands — the word numbered under the
        client's lock and told outside every lock of it (M6): the gate keeps each owner's newest word, so the last
        answer's off and the next press's on never land the wrong way round, an old client's late off never clears a
        new one's on, and a listener the gate's reschedule calls may press this client again."""
        from app.services import gentle
        with self._lock:
            on, word = bool(self._pressed), next(self._words)
        gentle.press(kind_of(self.language), on, owner=self._owner, word=word)

    def _fail(self, rid, message, held=False):
        """`held`: a press a pause turned away, nothing wrong with its file: `ArrivalNumbers` asks it again to wait."""
        self._unpress(rid)
        with self._lock:
            entry = self._pending.pop(rid, None)
        if entry is not None:
            answer = {"id": rid, "op": entry[0].get("op"), "error": message}
            self._deliver(entry[1], dict(answer, held=True) if held else answer)

    def _fail_all(self, message):
        with self._lock:
            ids = list(self._pending)
        for rid in ids:
            self._fail(rid, message)

    def _deliver(self, callback, answer):
        callback = callback or self.on_answer
        if callback is None:
            return
        try:
            callback(answer)
        except Exception as e:                          # a listener's fault never stops the reader
            print(f"Arrivals: a listener failed: {e}")


class _Attempt:
    """HIER-P1: one worker's life, from its launch to its settling — its number (the generation an id was last sent
    to), its process, the ids written to it and when, the answers it gave, and how it ended."""

    def __init__(self, number, proc):
        self.number, self.proc = number, proc
        self.sent, self.sent_at = set(), {}     # (`sent_at`: those not answered yet, in the order written)
        self.automatic = None           # ARR-ONE: the last id sent that no press asked: one at a time in the worker
        self.done = threading.Event()
        self.began, self.answered = time.monotonic(), 0
        self.heard = self.began         # when its last answer came (`_watch`)
        self.stuck = False              # its watch stopped it: answering nothing for STUCK seconds
        self.held = False               # it ended while the writer held an estimate for its turn (an idle end)


def _nothing(_answer):
    """A `warm` request's answer: nothing to hand on (never the client's `on_answer`)."""


def _log_end(language, pid, lived, code, answered, why):
    """Haya-LD: the worker's end in the app's log — the startup's timeline had its start and no end."""
    try:
        from app.path_utils import write_app_log
        write_app_log(f"arrivals worker ({language}, pid {pid}): ended after {lived:.1f} s (exit {code}), "
                      f"{answered} answered" + (f": {why}" if why else ""))
    except Exception:
        pass


def _written(request):
    """A request as the worker reads it: an index into its piece (`estimate(..., placed=k, piece=)`) becomes the
    piece's first k paths — the same request the list form writes."""
    placed = request.get("placed")
    if not isinstance(placed, int) or isinstance(placed, bool):
        return request
    out = {k: v for k, v in request.items() if k not in ("piece", "show")}
    out["placed"] = [os.fspath(p) for p in tuple(request.get("piece") or ())[:placed]]
    return out


def _counted_after(request, other):
    """ARR-ONE: whether `request` reads `other`'s file: a later one of its piece (`estimate(..., placed=k, piece=)`) —
    which may have grown since `other` was asked (ASK-ONCE)."""
    k = request.get("placed")
    return isinstance(k, int) and other.get("path") in tuple(request.get("piece") or ())[:k]


def _end_soon(proc):
    """Close the worker's input (it ends), and stop it if it hasn't after GRACE seconds. Returns at once. HIER-P1 C0.7:
    the kill is armed before the close — a close blocks while a write is under way into a full pipe (a child not
    reading), and the kill is what ends that write — and the close runs on a thread of its own; the reader reaps."""
    killer = threading.Timer(GRACE, _kill, args=(proc,))
    killer.daemon = True
    killer.start()

    def close():
        _close(proc.stdin)
        try:
            proc.wait(timeout=GRACE)
        except subprocess.TimeoutExpired:
            pass                                    # (the killer ends it)
        else:
            killer.cancel()
    window_idle.thread(close, name="arrivals-stop", tier=window_idle.T2).start()


def _kill(proc):
    """The worker stopped now, if it still runs (a stop's GRACE passed, or its watch found it stuck)."""
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass


def _close(stream):
    try:
        stream.close()
    except (OSError, ValueError):
        pass
