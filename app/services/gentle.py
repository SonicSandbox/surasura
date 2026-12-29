"""Gentle on the machine (Haya-LD, 3.0.18, 2026-11-20: a laptop and its Anki slowed down when everything started at
once; New arrivals and the rest can wait, and which machines need it is told automatically). Qt-free. One per window
(`Gentle`), the one scheduler the window's background work asks for a turn — never one per feature.

**Booted first, on every PC** (2026-11-20: the window opens fully before anything else, the same on every machine):
the window is *booted* when Current's list, filled from what is on disk (the library reader's first view that isn't
the cached first screen), has been drawn and the window's event loop has gone idle once after it
(`ShellWindow._boot_after_idle`: the dispatcher's `aboutToBlock`) — or BOOT_MAX_S after its first frame, whichever
comes first. (UPDATE-START, 3.0.21: the window counts as open — its log's *booted* — at the first screen's cache,
painted at once; the background still waits for the list from disk, so nothing races the first view with numbers.)
Until then nothing in the background starts: the window holds `Services.start` itself (the Anki look and
Connect's kick, the known-words sync, the journey's Generate, the update check, the chores: the indexer, the store's
helper, Koe; 順's catch-up) and this scheduler holds every automatic job and step (WINDOW_FIRST: an automatic Generate,
New arrivals, covers…), from the moment the window's services are made (`shell.open_services`). `ready()` is the
window's word that it booted. The adaptive part below applies only after.

**The order.** The window first → Generate (only when it's needed) → Connect's mining → the rest last, and only while
the machine is quiet. *The rest* (`BACKGROUND`) is New arrivals' estimates, the indexer's catch-up, 順's re-order
catch-up (and the one after a Generate), covers from online, the library store's helper (`library-maintain`: the
window's start and focus checks; one at a time in every program, `library_store.spawn_maintain`). A press always goes
first: every rule here is asked of automatic work only (the registry's `gate(…, automatic=True)`; a re-order a move
asked for — `poke` — is never held), and nothing already running is stopped: a held kind waits **between its steps**
(a job's start, the next estimate the arrivals worker is sent, the next round of covers, the next re-order catch-up).

**Which machines** (`power.gentle`: logical CPUs, total memory, on battery — measured at the start, the battery read
again every BATTERY_EVERY_S): on a **gentle** PC (a laptop, a small or unplugged one) —
- every background kind waits SETTLE_S more after the boot (its first paints' follow-ups);
- and while another heavy job runs (`HEAVY`: a Generate, Connect making cards, the indexer, a re-order writing to
  Anki, the sentence dictionary, New arrivals' estimates — while one is in the worker, `working`: Send report G2HMMV,
  the indexer took 50.8 s beside them on a laptop) — one heavy job at a time;
- an automatic Generate waits while Connect makes cards (`mine`: one batch's
  episode) — Connect's next step in turn waits while a Generate runs (`runner.Steps.blocked`, GENERATE_FIRST), so
  the Generate goes in at Connect's next step boundary;
- and the one held so is marked for Connect (GEN-YIELD, Sonic's A 2026-12-04: before, it waited for Connect's whole
  queue — after a remake, hours): GENERATE_WAITS held while a Generate waits for Connect's turn or runs, so Connect
  lets it in between two episodes (`runner.Steps.generate_waits`; never mid-episode, never mid-write) and goes on
  once it is through;
- and the rest gets a turn too (REST-TURN: before, it waited for Connect's whole queue): a kind mining has held for
  HOLD_MAX_S asks for the same gap (the same mark, REST_VERB). Once Connect stopped between two episodes, the held kinds
  go one at a time, the one served longest ago first, never beside mining (a press aside); the gap ends when they are
  through, at REST_MAX_S (nothing new starts; the one at work may finish, until REST_END_S), or with the window.
On **every** PC (a strong desktop runs the rest side by side as before):
- the rest waits while the system's CPU is busy (`power.CpuLoad` over LOAD_WINDOW_S at or over `power.BUSY`, until it is under
  `power.QUIET`) — a hold for load alone lasts at most HOLD_MAX_S a kind (a PC always busy still gets its estimates).
A review in Anki holds nothing here (OPEN 30, Sonic 2026-11-21: measured on DevTest, none of these jobs slows a
review — Haya-LD's register §10): what does — Connect writing cards — is Connect's own rule (E2 + OPEN 40, its run
ended at Anki Miner's next card), and every writer into Anki keeps its own look (`anki_connect.reviewing`).

**Words** (the bar's *waiting* line, a job's `reason`; PROVISIONAL): WINDOW_FIRST, BUSY_NOW, TURN. Every
change of the machine's state is logged (`write_app_log`, *gentle: …*), so a Send report says what waited and why.

**The whole re-read** (FIRST-START, 3.0.29; Sonic's yes, 2026-12-18): the first start after an update that must read
every file again (`token_index.whole_read_needed`: the token store's schema or tokenizer identity moved), the window
says so before the boot (`reread`) and the order is a rule, on every PC: the indexer first (FILES: never held for a
busy computer or a turn, on every core — `chores`' child reads `rereading()`), then the one warm Generate (LIST), then
everything else. Meanwhile every other automatic kind (`REREAD_HOLDS`: 届 New arrivals and covers, 順, Anki's syncs,
the sentence dictionary) waits with REREAD_WAIT — never the learner's pause (`paused` is never written), never a
press. Before, the keeper's Generate could reach the emptied store first and read every file itself on one core (lib20k:
not fresh at 28 min; held: 4 min 34 s — the scoping study's measure). It ends by itself: no indexer asked within
REREAD_ASK_MAX_S of the boot (none will come: its switch off, an update staged) → LIST; no Generate asked within
REREAD_GENERATE_ASK_S of the indexer's end (D29 off) → over. `on_reread(cb)`: `cb(stage)` at each change (FILES · LIST
· None), on the watcher's thread — the window's getting-ready screen.

`hold(kind)` (module level) is what a step outside the registry asks: None (go on) when no window's scheduler is
attached — a test, the 2.x window, a command-line run — so nothing changes there.
"""
import collections
import threading
import time

from app.services import jobs as jobs_module

BACKGROUND = frozenset({"indexer", "replan", "arrivals-ja", "arrivals-zh", "covers", "library-maintain",
                        "hato-update",        # Hato-UP: hato's own daily update (`services.hato_update`)
                        "grammar",            # YARDSTICK: the grammar step after a Japanese Generate (`chores`)
                        "ytdlp-update",       # YTDLP-AUTO: yt-dlp's weekly update (`youtube_downloader.auto_update`)
                        "line-sound"})        # LINE-SOUND: NOW's YouTube sounds, for ▶ (`youtube_downloader.line_sound`)
HEAVY = frozenset({"generate", "mine", "indexer", "replan", "sentence-corpus", "library-maintain",
                   "arrivals-ja", "arrivals-zh", "grammar"})
STEPWISE = frozenset({"arrivals-ja", "arrivals-zh"})   # heavy only while a step is in them (`working`): the arrivals
#                                                       worker's job runs on through its idle minutes between estimates
GENERATE = "generate"
MINE = jobs_module.CONNECT_KIND

TICK_S = 1.0                    # the watcher's look: the CPU sampled, the holds asked again
LOAD_WINDOW_S = 5.0             # the CPU's busy share is the mean of this many seconds' samples
BATTERY_EVERY_S = 30.0          # plugged in or not, read again (a laptop unplugged becomes gentle)
SETTLE_S = 3.0                  # on a gentle PC, after the boot the rest waits this much more (its first paints)
START_HOLD_MAX_S = 60.0         # the boot never told (a window that never drew its list): the rest goes this long after
#                                 the services were made all the same (the window's own limit, BOOT_MAX_S, comes first)
HOLD_MAX_S = 300.0              # a kind held for load alone goes after this long (still below normal priority)
STEP_LOOK_S = 1.0               # how often a step held outside the registry asks again (`wait_turn`)
GENERATE_WAITS = "generate-waits"   # GEN-YIELD: the mark Connect reads between two episodes (an `app.locks` name:
#                                     the OS lets it go with the window, so a crash never leaves Connect held)
GENERATE_VERB, REST_VERB = "Generate waiting for Connect", "The rest waiting for Connect"    # whose gap (`runner.gap_line`)
# REST-TURN (PROVISIONAL): the gap mining gives the kinds it held for HOLD_MAX_S, counted from Connect's stop
REST_MAX_S = 120.0              # nothing new starts after this: at most 2 minutes in 7 of card making
REST_END_S = 300.0              # the one still at work then goes on beside mining (as one mining found running does)
REST_ASK_S = 20.0               # a step that last asked longer ago waits no more (the slowest asks every 15 s: the
#                                 store's helper)
REST_SLOW = frozenset({"hato-update", "ytdlp-update"})      # … but these two ask every 5 min: a turn would pass unused
REST_WAIT_MAX_S = 3600.0        # a gap asked this long ago ends whatever is seen (a mining job the window still shows
#                                 when Connect has long stopped): the mark never holds Connect for good
REST_GRACE_S = 5.0              # a turn is over this long after its last sign of work (between two estimates)
REST_BACK_S = 30.0              # after the gap, nothing starts until mining shows again, or this long (Connect looks
#                                 every 5 s, the window's look at it every 3 s)

WINDOW_FIRST = "Waits for the window to finish opening"
BOOT_MAX_S = 30.0               # the window's limit after its first frame: booted all the same (`ShellWindow`)
BUSY_NOW = "Waits for a quieter moment: this computer is busy"
TURN = "Waits its turn: {label} first"

# FIRST-START: the whole re-read's stages and what waits for them (automatic work only; `indexer` goes first)
FILES, LIST = "files", "list"
REREAD_HOLDS = frozenset({"replan", "junban", "backfill", "anki-sync", "anki-backlog", "arrivals-ja", "arrivals-zh",
                          "covers", "sentence-corpus", "grammar", MINE})
REREAD_WAIT = "Waits until your library is ready"   # PROVISIONAL (the learner's words)
REREAD_ASK_MAX_S = 60.0         # after the boot, no indexer asked this long: none will come (its switch, an update)
REREAD_GENERATE_ASK_S = 10.0    # after the indexer's end, no Generate asked this long: none will come (D29 off)

_current = [None]               # the window's scheduler (one window a process: `single.py`)


def rereading():
    """FIRST-START: the whole re-read's stage now (FILES · LIST) or None — None too with no scheduler attached."""
    gentle = _current[0]
    return gentle.reread_stage() if gentle is not None else None


def hold(kind):
    """Why a step of `kind` outside the registry waits now (plain words), or None — None too with no scheduler
    attached. Never raises."""
    gentle = _current[0]
    if gentle is None:
        return None
    try:
        return gentle.hold(kind)
    except Exception:
        return None


def busy_line(share, was_busy):
    """The one busy line every process asks (the window's scheduler at each look; Connect's Card sound before the AI
    voice starts — the lead on A5, 2026-11-26: one rule, never a copy): the CPU's busy share over LOAD_WINDOW_S at or
    over `power.BUSY` is busy, and a busy computer is quiet again only under `power.QUIET` (no flapping at the line).
    `share` None (no reading) keeps `was_busy`."""
    if share is None:
        return bool(was_busy)
    from app.connect import power
    return share >= power.BUSY or (bool(was_busy) and share >= power.QUIET)


def press(kind, on, owner=None, word=None):
    """A press asks for work of `kind` (Finished's *What if* through the arrivals worker): while `on`, nothing holds
    that kind — its job starts at once. Off when the press's last answer came. `owner`: who presses (one arrivals
    client), `word`: its word's number (HIER-P1 M6: `Gentle.pressed`). Nothing with no scheduler attached."""
    gentle = _current[0]
    if gentle is not None:
        gentle.pressed(kind, on, owner, word)


def working(kind, on):
    """A STEPWISE job says a step is in it (an estimate sent to the arrivals worker, until its answer): only then does
    it hold the rest on a gentle PC. Nothing with no scheduler attached. Never raises."""
    gentle = _current[0]
    if gentle is not None:
        try:
            gentle.stepping(kind, on)
        except Exception:
            pass


def wait_turn(kind, stopped, sleep=None):
    """Wait while `hold(kind)` names a reason and `stopped()` says no; `sleep(s)`: the caller's own (ended at its stop),
    default `time.sleep`. -> True when it waited."""
    sleep = sleep or time.sleep
    waited = False
    while not stopped() and hold(kind):
        waited = True
        sleep(STEP_LOOK_S)
    return waited


def alone(small=None, load=None, clock=None, sleep=None):
    """CLOSED-1: a turn for background work of a process with no window, so no scheduler: waits while this computer is
    busy (`busy_line`, over LOAD_WINDOW_S as the window's watcher reads it) and, on a gentle PC (`small`: a stand-in for
    `power.gentle()`'s answer), while Connect makes cards or a Generate runs — at most HOLD_MAX_S, as a hold here."""
    from app import locks
    from app.connect import power
    load = load if load is not None else power.CpuLoad()
    clock, sleep = clock or time.monotonic, sleep or time.sleep
    small = power.gentle()[0] if small is None else small
    began, busy = clock(), False
    load.sample()
    while True:
        sleep(LOAD_WINDOW_S)
        busy = busy_line(load.sample(), busy)
        if clock() - began >= HOLD_MAX_S:
            return
        if not busy and not (small and (locks.in_use("connect-mining") or locks.in_use("results"))):
            return


def _log(line):
    try:
        from app.path_utils import write_app_log
        write_app_log(f"gentle: {line}")
    except Exception:
        pass


class Gentle:
    """`registry`: the window's job registry; `settings()`: the settings now (for Anki's address). Stand-ins (tests):
    `machine()` -> `power.gentle`'s (gentle, why); `load` -> a `power.CpuLoad`; `clock`
    (monotonic); `log(line)`."""

    def __init__(self, registry, settings=None, machine=None, load=None, clock=None, log=None):
        from app.connect import power
        self.registry = registry
        self._settings = settings or (lambda: {})
        self._machine = machine or power.gentle
        self._load = load if load is not None else power.CpuLoad()
        self._clock = clock or time.monotonic
        self._log = log or _log
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self.gentle, self.why = False, None
        self._samples = collections.deque()
        self.busy = False               # the CPU over power.BUSY (until under power.QUIET)
        self.busy_share = None
        self._started_at = None
        self._ready_at = None           # when the window's list was up (or START_HOLD_MAX_S passed)
        self._held_since = {}           # kind -> when load alone began holding it
        self._overdue = set()           # the kinds past HOLD_MAX_S already let go (told once)
        self._battery_looked = float("-inf")
        self._open = None               # the last state the rules read (a change reschedules)
        self._late = False              # the boot never told by START_HOLD_MAX_S (the watcher says so once)
        self._pressing = {}             # kind -> the owners a press of theirs waits on now (`press`): never held
        self._words = {}                # (kind, owner) -> the number of its newest word
        self._stepping = set()          # the STEPWISE kinds with a step in them now (`working`)
        self._mark = None               # GEN-YIELD: GENERATE_WAITS while a Generate waits for Connect or runs
        self._mark_failed = False       # its take failed (said once, until one goes through)
        self._asked = {}                # REST-TURN: kind -> when a step of it was last held (`hold`)
        self._mined = {}                # kind -> since when it waits while Connect mines
        self._gap = False               # a gap asked of Connect, or under way
        self._gap_since = 0.0           # when it was asked
        self._gap_spent = 0.0           # how much of it the rest had (never while Connect or a Generate worked)
        self._at_turn = None            # the kind let go in it, until `_turn_until` without a sign of work
        self._turn_until = 0.0
        self._served = {}               # kind -> when it last had a turn
        self._back_until = None         # the gap over: nothing starts until mining shows again, or then
        self._rest_looked = None
        self._reread = None             # FIRST-START: FILES · LIST · None (`reread`)
        self._reread_language = None
        self._reread_seen = False       # the stage's own job (the indexer, then a Generate) seen live
        self._reread_since = None       # when LIST began (its REREAD_GENERATE_ASK_S), or a pause was last seen
        self._reread_began = None
        self._reread_wall = None        # the stage's start on the registry's clock (a job's `started_at` / `ended_at`)
        self._on_reread = []
        self._reread_held = False       # NEEDS-TRUE: ス's pause was met in this re-read (its jobs stopped or taken back)
        self._reread_ask = False        # ... and the stage's job isn't asked again yet since (`on_reread`'s `again`)
        self._reread_again = []

    # --- the window's calls ---------------------------------------------------------------------------------------- #
    def attach(self, watch=True):
        """The registry's gate, the machine read and (`watch`) the watcher's thread; this window's from here on
        (`hold`). -> self."""
        self._started_at = self._clock()
        self._read_machine(first=True)
        self.registry.gate(self.check, automatic=True)
        _current[0] = self
        if watch:
            self._thread = threading.Thread(target=self._watch, name="gentle", daemon=True)
            self._thread.start()
        return self

    def ready(self):
        """The window booted (its list from disk drawn, its loop idle once): the rest may go — on a gentle PC after
        SETTLE_S. Once."""
        with self._lock:
            if self._ready_at is not None:
                return
            self._ready_at = self._clock()
            began = self._started_at
        if began is not None:
            self._log(f"the window booted {self._ready_at - began:.1f} s after its services were made")
        self._reconsider()

    def reread(self, language):
        """FIRST-START: this start must read every file of `language` again (the window's check, before its boot):
        the indexer first, then the one Generate, the rest waiting. Once; nothing after `close`."""
        with self._lock:
            if self._reread is not None or self._stop.is_set():
                return
            self._reread, self._reread_language, self._reread_seen, self._reread_since = FILES, language, False, None
            self._reread_began, self._reread_wall = self._clock(), time.time()
            self._reread_held = self._reread_ask = False
        self._log(f"every file of {language} is read again first (an update): the rest waits")
        self._told(FILES)
        self.registry.reschedule()

    def reread_stage(self):
        with self._lock:
            return self._reread

    def reread_language(self):
        with self._lock:
            return self._reread_language

    def on_reread(self, callback, again=None):
        """`callback(stage)` at each change of the re-read's stage (FILES · LIST · None), on the caller's thread of the
        change (the watcher's, `reread`'s, `close`'s). Never raises into the scheduler. `again(stage)`: the pause that
        stopped the stage's job is over and none is there: asked for now, by whoever asks for that kind (NEEDS-TRUE: the
        resume's own ask came while the stopped one still ended, or rests after it, and the list wasn't made)."""
        with self._lock:
            self._on_reread.append(callback)
            if again is not None:
                self._reread_again.append(again)

    def _told(self, stage, again=False):
        with self._lock:
            listeners = list(self._reread_again if again else self._on_reread)
        for callback in listeners:
            try:
                callback(stage)
            except Exception as e:
                self._log(f"a re-read listener failed: {e!r}")

    def pressed(self, kind, on, owner=None, word=None):
        """`press`'s: `kind` let through while a press of any owner waits on it (the registry asked again at once).
        HIER-P1 M6: changed under this short lock alone — the registry asked after it, the caller holding none of its
        own — per owner: an old client's late off never clears a new one's on; a word numbered older than its owner's
        last is dropped (two words that crossed on their way keep their order)."""
        with self._lock:
            if word is not None:
                if word <= self._words.get((kind, owner), 0):
                    return
                self._words[(kind, owner)] = word
            owners = self._pressing.setdefault(kind, set())
            (owners.add if on else owners.discard)(owner)
            if not owners:
                del self._pressing[kind]
        if on:
            self.registry.reschedule()

    def stepping(self, kind, on):
        """`working`'s: a step in `kind` or none; its end lets what it held go at once."""
        with self._lock:
            (self._stepping.add if on else self._stepping.discard)(kind)
        if not on:
            self.registry.reschedule()

    def close(self):
        self._stop.set()
        if _current[0] is self:
            _current[0] = None
        with self._lock:
            mark, self._mark = self._mark, None
            rereading, self._reread = self._reread, None
            self._gap, self._back_until = False, None
        if mark is not None:
            mark.release()              # GEN-YIELD: a closed window never holds Connect
        if rereading is not None:
            self._told(None)

    # --- the rules ---------------------------------------------------------------------------------------------- #
    def check(self, kind):
        """The registry's gate for automatic jobs (under its lock: flags and the live jobs read, nothing slower)."""
        return self._reason(kind, self.registry.live())

    def hold(self, kind):
        """`check` for a step outside the registry (REST-TURN: which asks again while it waits, a job is in the list)."""
        reason = self._reason(kind, self.registry.live())
        with self._lock:
            if reason is None:
                self._asked.pop(kind, None)
            elif kind in BACKGROUND - REST_SLOW:
                self._asked[kind] = self._clock()
        return reason

    def _reason(self, kind, live):
        now = self._clock()
        with self._lock:
            if kind in self._pressing:
                return None                             # a press goes first
            if self._reread is not None:                # FIRST-START: the indexer, then the Generate, then the rest
                if not self._window_up(now, settle=False):
                    return WINDOW_FIRST
                if kind == "indexer":
                    return None
                if kind == GENERATE:
                    return REREAD_WAIT if self._reread == FILES else None
                if kind in REREAD_HOLDS:
                    return REREAD_WAIT
            if kind == GENERATE:
                if not self._window_up(now, settle=False):
                    return WINDOW_FIRST                 # booted first, on every PC
                return self._turn(kind, live, (MINE,)) if self.gentle else None
            if kind not in BACKGROUND:
                return None
            if not self._window_up(now, settle=False):
                return WINDOW_FIRST                     # booted first, on every PC
            turn = self.gentle and self._gap and self._at_turn == kind     # (its turn: it waited minutes already)
            if self.busy and not turn:
                since = self._held_since.setdefault(kind, now)
                if now - since < HOLD_MAX_S:
                    return BUSY_NOW
            else:
                self._held_since.pop(kind, None)
            if not self.gentle:
                return None
            if not self._window_up(now, settle=True):
                return WINDOW_FIRST                     # its settle (a gentle PC's)
            held = self._turn(kind, live, HEAVY, idle=STEPWISE - self._stepping)
            if held is None and (self._back_until is not None or self._gap
                                 and (not turn or self._gap_spent >= REST_MAX_S)):
                held = TURN.format(label=next((job.label for job in live if job.kind == self._at_turn != kind),
                                              "Making cards"))
            if held is None and turn:
                self._turn_until = now + REST_GRACE_S
            return held

    @staticmethod
    def _turn(kind, live, heavy, idle=()):
        for job in live:
            if job.kind != kind and job.kind in heavy and job.kind not in idle \
                    and job.state in (jobs_module.RUNNING, jobs_module.CANCELLING):
                return TURN.format(label=job.label)
        return None

    def _window_up(self, now, settle):
        if self._ready_at is None:
            if self._started_at is None or now - self._started_at < START_HOLD_MAX_S:
                return False
            self._ready_at = now                    # never told: the rest goes all the same (said by the watcher:
            self._late = True                       # never a file written under the registry's lock)
        return not settle or now - self._ready_at >= SETTLE_S

    # --- the watcher ---------------------------------------------------------------------------------------------- #
    def _watch(self):
        while not self._stop.wait(TICK_S):
            try:
                self.tick()
            except Exception as e:          # the watcher never dies of a reading
                self._log(f"a look failed: {e!r}")

    def tick(self):
        """One look (the watcher's, every TICK_S; a test calls it): the CPU sampled, the battery asked when due, and
        the registry rescheduled when the rest may go now where it couldn't."""
        now = self._clock()
        share = self._load.sample()
        with self._lock:
            if share is not None:
                self._samples.append((now, share))
            while self._samples and now - self._samples[0][0] > LOAD_WINDOW_S:
                self._samples.popleft()
            mean = (sum(s for _t, s in self._samples) / len(self._samples)) if self._samples else None
            self.busy_share = mean
        if mean is not None:
            busy = busy_line(mean, self.busy)
            if busy != self.busy:
                self.busy = busy
                if not busy:
                    with self._lock:
                        self._held_since.clear()        # the next busy spell holds from its own start
                self._log(f"this computer is busy ({mean:.0%} CPU): background work waits" if busy
                          else f"quiet again ({mean:.0%} CPU)")
        if self._late:
            self._late = False
            self._log(f"the window's boot wasn't told in {START_HOLD_MAX_S:.0f} s: background work goes on")
        if now - self._battery_looked >= BATTERY_EVERY_S:
            self._read_machine()
        self._reconsider()
        self._rest_step(now)
        self._mark_generate()
        self._reread_step(now)

    def _reread_step(self, now):
        """FIRST-START (the watcher's look): FILES ends when the indexer it saw ends (or one that ran and ended between two
        looks) — or none was asked within
        REREAD_ASK_MAX_S of the boot; LIST ends when the Generate it saw ends — or none was asked within
        REREAD_GENERATE_ASK_S. NEEDS-TRUE: a job ス's pause stopped (`by_pause`) didn't end its stage: that stands
        while paused, then asks for its job once (`again`) and waits up to REREAD_ASK_MAX_S for it from the resume. Each
        change told, logged and the registry asked again (what waited starts)."""
        jobs = self.registry.snapshot()
        paused = {kind for kind in ("indexer", GENERATE) if self.registry.paused(kind)}    # (never under this lock)
        with self._lock:
            stage = self._reread
            if stage is None:
                return
            own = "indexer" if stage == FILES else GENERATE
            if any(job.kind == own and job.state in jobs_module.LIVE for job in jobs):
                self._reread_seen = True
                return
            # one that ran and ended between two looks (a small library's indexer: under a second) counts too
            ended = [job for job in jobs if job.kind == own and job.started_at is not None and job.ended_at is not None
                     and job.ended_at >= self._reread_wall]
            if any(not (job.cancelled and job.by_pause) for job in ended):
                self._reread_seen = True
            elif ended or own in paused:
                self._reread_seen, self._reread_since = False, now
                self._reread_held = self._reread_ask = True
                self._reread_wall = max([time.time()] + [job.ended_at + 1e-6 for job in ended])    # (each looked at once)
                return
            ask = self._reread_ask and not self._reread_seen
            self._reread_ask = False
        if ask:
            self._told(stage, again=True)               # (never under this lock)
            return
        with self._lock:
            if self._reread != stage:
                return                                  # (closed meanwhile)
            if stage == FILES:
                if not self._reread_seen and (self._ready_at is None or now - max(
                        self._ready_at, self._reread_since or 0.0) < REREAD_ASK_MAX_S):
                    return
                self._reread, self._reread_seen, self._reread_since = LIST, False, now
                self._reread_ask = self._reread_held    # (the pause took the waiting Generate back too)
                self._reread_wall = time.time()
            else:
                wait = REREAD_ASK_MAX_S if self._reread_held else REREAD_GENERATE_ASK_S
                if not self._reread_seen and now - self._reread_since < wait:
                    return
                self._reread = None
                began = self._reread_began
            new = self._reread
        if new == LIST:
            self._log("the files are read again: the list next")
        else:
            self._log(f"the re-read is done ({now - began:.0f} s): the rest goes on")
        self._told(new)
        self.registry.reschedule()

    def _rest_step(self, now):
        """REST-TURN (the watcher's look): since when mining holds each kind that still asks; the gap asked for once one
        waited HOLD_MAX_S; in it (Connect stopped, no Generate at work) the next kind let go once the one before is
        through; its end. A kind another gate holds too (a paused circle) can't use a turn: it counts for nothing."""
        live = self.registry.live()
        running = {job.kind for job in live if job.state in (jobs_module.RUNNING, jobs_module.CANCELLING)}
        waiting = {job.kind for job in live if job.kind in BACKGROUND and job.automatic and job.kind not in running
                   and not self.registry.held_elsewhere(job, self.check)}
        line = None
        with self._lock:
            since, self._rest_looked = now - (self._rest_looked or now), now
            before = (self._gap, self._at_turn, self._back_until)
            if not self.gentle or self._reread is not None or self._stop.is_set():
                self._gap, self._at_turn, self._back_until = False, None, None
                self._mined.clear()
            else:
                here = waiting | {kind for kind, at in self._asked.items() if now - at <= REST_ASK_S}
                if MINE in running:
                    self._mined = {kind: self._mined.get(kind, now) for kind in here}
                    self._back_until = None
                elif not self._gap:
                    self._mined.clear()
                if self._back_until is not None and now >= self._back_until:
                    self._back_until = None
                if self._gap:
                    line = self._gap_step(now, since, running, here)
                elif any(now - at >= HOLD_MAX_S for at in self._mined.values()) \
                        and self._turn(None, live, HEAVY - {MINE}, idle=STEPWISE - self._stepping) is None:
                    # (another heavy job at work holds them too: Connect's stop would give them nothing)
                    self._gap, self._gap_since, self._gap_spent = True, now, 0.0
                    line = f"held {HOLD_MAX_S:.0f} s by card making, a turn asked of Connect: {', '.join(sorted(here))}"
            changed = before != (self._gap, self._at_turn, self._back_until)
        if line:
            self._log(line)
        if changed:
            self.registry.reschedule()

    def _gap_step(self, now, since, running, here):
        """(Under the lock.) One look of the gap: whose turn it is, or its end -> the log's line then, else None."""
        at = self._at_turn
        working = at is not None and (at in self._stepping or (at in running and at not in STEPWISE))
        if working:
            self._turn_until = now + REST_GRACE_S
        elif at is not None and now >= self._turn_until:
            at = self._at_turn = None
        free = not running & {MINE, GENERATE}
        if free:
            self._gap_spent += since
        if self._gap_spent >= (REST_END_S if working else REST_MAX_S) or not (working or at or here) \
                or now - self._gap_since >= REST_WAIT_MAX_S:
            self._gap, self._at_turn, self._back_until = False, None, now + REST_BACK_S
            self._mined.clear()
            return f"the rest had its turn ({self._gap_spent:.0f} s): Connect goes on"
        if at is None and here and free:
            at = min(here, key=lambda kind: (self._served.get(kind, float("-inf")), self._mined.get(kind, now), kind))
            self._at_turn, self._turn_until, self._served[at] = at, now + REST_ASK_S, now
        return None

    def _mark_generate(self):
        """GEN-YIELD (RR-48HWFH cause 2; Sonic's A, 2026-12-04): on a gentle PC, a Generate held for Connect's turn
        (`_turn` against its mining job: the hold `_reason` gives) or one running is marked for Connect —
        GENERATE_WAITS held — so Connect lets it in at its next episode boundary; the mark goes when none waits for
        Connect or runs. The watcher's (never under the registry's lock: the jobs read first, then the lock taken or
        let go, only when the answer changed); a mark that can't be taken is logged once and asked again at the next
        look (Connect then mines on as before: the Generate waits for its queue). REST-TURN: held for the rest's gap too."""
        live = self.registry.live()
        with self._lock:
            gentle, gap = self.gentle and not self._stop.is_set(), self._gap
        turn = self._turn(GENERATE, live, (MINE,)) if gentle else None
        generate = gentle and any(job.kind == GENERATE and (job.state in (jobs_module.RUNNING, jobs_module.CANCELLING)
                                                            or (turn is not None and job.reason == turn))
                                  for job in live)
        want = generate or gentle and gap
        with self._lock:
            if want == (self._mark is not None) or (want and self._stop.is_set()):
                return
            try:
                if want:
                    from app import locks
                    self._mark = locks.take(GENERATE_WAITS, GENERATE_VERB if generate else REST_VERB, owner=self)
                else:
                    mark, self._mark = self._mark, None
                    mark.release()
            except Exception as e:
                said, self._mark_failed = self._mark_failed, True
                if not said:
                    self._log(f"the Generate's mark for Connect couldn't be set: {e!r}")
                return
            self._mark_failed = False
        self._log("nothing waits for Connect: it goes on" if not want else
                  f"{'a Generate waits or runs' if generate else 'the rest waits'}: Connect lets it in between two episodes")

    def _read_machine(self, first=False):
        self._battery_looked = self._clock()
        try:
            gentle, why = self._machine()
        except Exception:
            gentle, why = False, None
        if first or gentle != self.gentle:
            self.gentle, self.why = gentle, why
            self._log(f"this computer runs its background work one job at a time ({why})" if gentle
                      else "this computer runs its background work side by side")

    def _reconsider(self):
        """The scheduler's state now against the last: any change (the window up, the load, the machine) →
        the registry asked again — what may go starts, and what still waits shows its reason now, never an old one."""
        now = self._clock()
        with self._lock:
            state = (self.busy, self.gentle, self._window_up(now, settle=False),
                     not self.gentle or self._window_up(now, settle=True))
            changed, self._open = state != self._open, state
            # a kind held for load alone past HOLD_MAX_S goes now (told once, until the CPU is quiet again)
            overdue = [k for k, since in self._held_since.items()
                       if now - since >= HOLD_MAX_S and k not in self._overdue]
            self._overdue.update(overdue)
            if not self.busy:
                self._overdue.clear()
        if overdue:
            self._log(f"held {HOLD_MAX_S:.0f} s by a busy computer, goes on: {', '.join(sorted(overdue))}")
        if changed or overdue:
            self.registry.reschedule()
