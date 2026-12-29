"""The window's chores (W3.5 row 6), Qt-free: what the Tk dashboard does at start, on focus and at close besides the
sync and Generate — Koe's speech helper (`apply_koe_state`), the indexer (`_maybe_launch_indexer`, `_index_needed`),
the library store's helper (`_maybe_maintain`, `_schedule_maintain`, `maintain_at_close`), the Rarity tables' warm-up
(`_prepare_preview`), the install note (`_write_install_note`, K100), surasura.json (`_refresh_tools_entry`,
09-hato-layer §3) and Connect's notices (`_arrivals_notice`, `notice.at_close`).

- **The triggers are the window's calls** and return at once: `started()`, `activated()`, `language_changed(lang)`,
  `koe_changed()` (the switch moved), `index(force)` (the automation service's, when Anki brought words and no
  Generate started). Every file, store or module read runs on the service's one worker, in the order asked.
- **Each one as the Tk dashboard runs it**, the same switches turning it off: the indexer never under
  `SURASURA_NO_AUTOINDEX`, at most every 2 s unless forced, never two (a `indexer` job: never beside Generate, which
  writes the same store); its start 1.5 s on, the store's helper 1.5 s on and 2 s after the last focus or language
  switch, Connect's notice at 2.5 s and the warm-up at 3 s — none of them under `SURASURA_NO_UI_TIMERS` (testing.md §5.4).
- **Child processes** start with `subprocess` and `build_subprocess_env` (never QProcess) and are jobs: the indexer a
  gated `indexer` job (stopped when the window quits), the store's helper a recorded `library-maintain` job (detached:
  it outlives the window, Library_Store_Spec §6.7). Koe's helper is in-process and never ends: a server this service
  owns (not a job), started and stopped on the worker, stopped at `close()`.
- `state()` / `subscribe`: Connect's line (*N arrived while Surasura was closed*) and Koe's port, delivered when they
  change. `on_indexed(cb)`: `cb(language)` after each indexer run (the Rarity numbers' refresh).

`close()` is the window's close, after the window is gone (it waits: a worker's call or the process's last one): Koe
stopped, Connect's `at_close`, and the store's close trigger for each language (`close_store`, which the window's
quit runs apart: `close(store=False)` first, the trigger once the single-instance claim is let go).
"""
import importlib
import os
import subprocess
import sys
import threading
import time
from collections import namedtuple

from app.services import jobs as jobs_module
from app.services import window_idle
from app.services.automation import Worker, start_timer

INDEX_EVERY = 2.0           # _maybe_launch_indexer: FocusIn fires for every widget
START_INDEX = 1.5           # root.after(1500, lambda: self._maybe_launch_indexer(force=True))
START_MAINTAIN = 1.5        # root.after(1500, self._maybe_maintain)
MAINTAIN_SETTLE = 2.0       # _schedule_maintain: 2 s after the last trigger
ARRIVALS_AT = 2.5           # root.after(2500, self._arrivals_notice)
FROM_FOLDERS_EVERY = 60.0   # W3.2 P0: a fresh language's store built from its folders at most this often
MAINTAIN_AGAIN = 15.0       # Haya-LD: a helper's check that waited (its turn, or another one at work) asks again then
# The Rarity tables' warm-up (`_prepare_preview`): the Tk window starts it as it opens; here once the start's own work
# is done (the duties made and started, the indexer's and the helper's checks at 1.5 s, Connect's notice at 2.5 s). At
# once it ran beside that work and the first paint of the duties' controls: ~0.25 s of a worker's CPU on Python's one
# lock made the window's thread wait 45 + 130 ms on the desktop (the start-light fix, 2026-10-14).
WARM_AT = 3.0
# Hato-UP (3.0.18): hato's own daily update (`services.hato_update`), once the start's own work is done; its thread
# then waits its turn itself (the scheduler's, hato closed) and looks again until the window closes
HATO_AT = 20.0
# YTDLP-AUTO (3.0.29): the YouTube downloader's yt-dlp updated once a week (`modules.youtube_downloader.auto_update`,
# imported only then: no module, nothing), after hato's look; its thread waits its turn itself, as hato's does
YTDLP_AT = 25.0
# LINE-SOUND: the sounds of NOW's YouTube titles, for the journey's ▶ (`modules.youtube_downloader.line_sound`): once the
# start's own work is done; its thread waits its turn itself
SOUNDS_AT = 45.0
INDEX_LABEL = "Indexing"
MAINTAIN_LABEL = "Tidying your library"
# Why each started by itself (the help cards' *Why?*, §5.1): the job's `cause`
WHY_INDEX = "Files in your library changed since Surasura last read them"
WHY_MAINTAIN = "Your library changed: Surasura keeps its own record of it tidy"
REPAIR_LABEL = "Repairing your library"         # REPAIR-3, PROVISIONAL
REPAIR_ENDED = {"busy": "something still has your library open", "update": "an update is waiting",
                "newer": "your library was saved by a newer Surasura", "failed": "the repair didn't finish"}
WHY_REPAIR = "You pressed Repair"
LOG_NAME = "indexer-window.log"
INDEX_YIELD = "indexer-window.yield"        # beside it while a Generate waits for the run (`_yield_index`)
# YARDSTICK (option D, the lead's ruling 2026-12-18): the grammar step after a Japanese Generate — the one-time grammar
# fill, then the Stats page's grammar table folded from the Generate's clear lines (`jlpt.refresh`) — a `grammar` job
# (below normal priority; never beside a Generate: a Generate asked stops it, and it goes on from its last batch next
# time). The start looks once more GRAMMAR_AT on (a step a quit cut short, a fill an update left).
GRAMMAR_AT = 30.0
GRAMMAR_LABEL = "Finding the grammar in your library"      # PROVISIONAL (the bar's words)
WHY_GRAMMAR = "A new list: Surasura finds its JLPT grammar for the Stats page"
GRAMMAR_LOG = "grammar-window.log"

State = namedtuple("State", "notice koe_port seq")


def index_needed(language, script):
    """Would the indexer have anything to do for `language` (the Tk `_index_needed`)? Stat-only, no tokenizer; False
    when it can't tell. A worker's call: a library store busy for a moment is waited out (up to `BUSY_AT_OPEN` at its
    look and again at its open)."""
    try:
        from app import token_index
        from app.indexer import _content_files, token_store_lists
        from app.library_store import BUSY_AT_OPEN
        from app.path_utils import get_data_path, get_user_files_path
        data_dir = get_data_path(language)
        # START-INDEX: a store busy for a moment is waited out (the worker's, never the window's thread): the start's
        # check runs as the store's helper starts writing, and a "can't read" there was a start with no indexer
        files, more = token_store_lists(language, data_dir, _content_files(data_dir, language),
                                        busy_wait=BUSY_AT_OPEN)
        if files is None:
            return False                # the library's lists can't be read now (busy for longer): the next check tells
        store = token_index.open_store(language)
        try:
            known_file = os.path.join(get_user_files_path(language), "KnownWord.json")
            # needs_reconcile is stat-only, so a tokenizer change (the Chinese script) alone would never re-index:
            # the identity the store was built with is compared too.
            return bool(store.needs_reconcile(files, **more)
                        or store.get_meta("build_sig") != token_index.build_signature(language, script=script)
                        or store.get_cached_known(token_index.known_signature(known_file, script)) is None
                        or _figure_stale(store, known_file)     # KNOWN-COUNT: the figure's sentence words
                        or store.lengths_missing()      # HOURS-REAL: a store from before: the indexer's back-fill
                        or store.sieves_missing()       # PICK-SLOW: likewise
                        or _words_open(language))
        finally:
            store.close()
    except Exception:
        return False


_words_asked = set()            # the languages `_words_open` answered for in this window: once, settled or not


def _words_open(language):
    """The words known by their pieces not marked yet (`new_words`: its file was held, or couldn't be written): the
    indexer tries again — once a start, never at each focus while the file stays shut."""
    from app import settings_manager
    from app.services import new_words
    if language in _words_asked:
        return False
    _words_asked.add(language)
    return new_words.is_open(settings_manager.load_settings(), language)


def _end(proc):
    """A detached helper ended through its own Popen (`Chores._watch`'s rule), if it still runs."""
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass                                    # (it ended by itself meanwhile)


def repair_library(language, registry, going=None):
    """REPAIR-3: *Repair* pressed (its press's worker: it waits for the helper's end). The helper (`maintain --repair`)
    listed as a job: closing the window leaves it running; *Stop and quit* ends it (killed at any step, the next press
    goes on from the same files: `library_store._cut_short`) -> {"why": None — done —, "busy" (something still has the
    library open), "update" (one waits: nothing starts), "newer" (its copy is a newer Surasura's) or "failed", "note":
    what it did (`library_store.take_repair_note`), None once told}. `going()`: the window closes: None at once, the
    helper left running and its note untold, for the next start to say."""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    from app.services import causes
    proc = library_store.spawn_maintain(language, "--repair")
    if proc is None:
        return {"why": "update", "note": None}
    job = registry.record("library-maintain", REPAIR_LABEL, cancel=lambda _job: _end(proc), on_quit="detach",
                          cause=causes.Cause(WHY_REPAIR, time.time(), "arrivals"))
    job.started_process(getattr(proc, "pid", None))
    while True:
        try:
            code = proc.wait(0.5)
            break
        except subprocess.TimeoutExpired:
            if going is not None and going():
                return None
    data_dir = get_data_path(language)
    done = library_store.check_mode(language, data_dir)[1] != "damaged"       # (the library's word, never the code's: a
    why = None if done else {library_store.EXIT_BUSY: "busy",                 # question waiting on a mended one is 4 too)
                             library_store.EXIT_NEEDS_YOU: "newer"}.get(code, "failed")
    job.finish(ok=done, message=REPAIR_ENDED.get(why))
    if not done or (going is not None and going()):
        return {"why": why, "note": None}
    store = library_store.open_store(language, data_dir, get_user_files_path(language), role="window")
    if store is None:
        return {"why": None, "note": None}
    with store:
        return {"why": None, "note": library_store.take_repair_note(store)}


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _figure_stale(store, known_file):
    """No figure record (`Store.cached_figure`) for KnownWord.json as it is now, while the file is there: the indexer
    works it out (`analyzer._figure_missing`'s rule, read without the analyzer: this check is stat-only)."""
    from app import token_index
    if not os.path.exists(known_file):
        return False
    found = store.cached_figure(token_index.known_signature(known_file))
    return found is None or not found[1]


def indexer_command(language):
    """The indexer's process command: the frozen app's `index` verb (headless: never a Critical Error box from an
    unseen child, Haya-CL 3.0.17), or the script (`run_command_async`'s map)."""
    from app.path_utils import is_frozen
    if is_frozen():
        return [sys.executable, "index", "--headless", "--language", language]
    app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [sys.executable, os.path.join(app_dir, "indexer.py"), "--language", language]


def hand_over(settings, left=()):
    """CLOSED-1: (the quit's last step, the window's claim let go) the indexing the quit cut (`left`: `Chores.left`),
    and what a drop asked for or a windowless run left as the window opened, go on in a windowless run that leaves when
    done (`indexer.wake`). Not while the settings couldn't be read (SETTINGS-KEEP: which circles are paused isn't
    known): the next window's. Never raises."""
    if getattr(settings, "unread", False) is True:
        return
    try:
        from app import indexer
        for language in ("ja", "zh"):
            if language in left or indexer.owed(language):
                indexer.wake(language, settings.get())
    except Exception as e:
        print(f"Indexing handed over at the close: {e}")


class Chores:
    """One per window. `registry`: the window's job registry; `settings`: the settings service (`get()`, `set(changes)`,
    `flush(timeout)`); `language`: the one open. `update_staged()`: an update waits (default `updater.children_held`):
    no indexer starts. `clock`, `timer(delay, call)`, `popen`, `needed(language, script)`: a test's stand-ins (defaults
    `time.monotonic`, `automation.start_timer`, `subprocess.Popen`, `index_needed`)."""

    def __init__(self, registry, settings, language, update_staged=None, clock=None, timer=None, popen=None,
                 needed=None, log_folder=None):
        self.registry = registry
        self._settings = settings
        self.language = language or "ja"
        self._clock = clock or time.monotonic
        self._timer = timer if timer is not None else start_timer
        self._popen = popen if popen is not None else subprocess.Popen
        self._needed = needed or index_needed
        if update_staged is None:
            from app import updater
            update_staged = updater.children_held
        self._update_staged = update_staged
        if log_folder is None:
            try:
                from app.path_utils import get_local_data_path
                log_folder = os.path.join(get_local_data_path(), "logs")
            except Exception:
                log_folder = None
        self._log_folder = log_folder
        self._lock = threading.RLock()
        self._deliver = threading.RLock()
        self.worker = Worker("chores", tier=window_idle.T2)
        self._closed = False
        self._timers = []
        self._maintain_timer = None
        self._again_maintain = False        # Haya-LD: a check waiting MAINTAIN_AGAIN (`_maintain_again`)
        self._last_index = float("-inf")
        self._indexing = False          # from the check until the indexer's end: never two
        self._again = False             # a forced ask came while it ran: one more run at its end, never lost
        self._index_language = None     # the language of the check or run under way
        self.left = set()               # CLOSED-1: the languages whose indexing the quit cuts (`hand_over`)
        self._hato_stop = threading.Event()     # Hato-UP: set at the quit: hato's daily look ends (and yt-dlp's weekly)
        # set once the Rarity tables' warm-up (the start's last timer, WARM_AT) has run: the start probe's wait
        # (`hud.Probe`, SURASURA_SHELL_PROBE_WARM: tests/qt/test_entry.py's start guard, FLAKES row 140)
        self.warmed = threading.Event()
        self._hato_thread = None
        self._ytdlp_thread = None
        self._sounds_on = False
        self._proc = None
        self._index_yield = None        # the file that asks the running indexer to end soon (`_yield_index`)
        self._index_cut = False         # a Generate asked it: its end asks the indexer again
        self._handed = {}               # the store copy's stat last handed to a helper, per language
        self._doubted = {}              # REPAIR-3: the damage marker a helper was last asked to look at, per language
        self._looked_over = set()       # REPAIR-4: the languages whose library was checked since the launch
        self._repaired = []             # ... `callback(language, note)`: a Repair no window has said yet
        self._from_folders = {}         # when a fresh language's build from its folders was last asked, per language
        self._state = State(None, None, 0)
        self._subscribers = []
        self._indexed = []
        self._grammar_job = None        # the grammar step's job while it is live (`grammar`)
        self._grammar_proc = None
        self._grammar_again = False     # asked while one was live: once more at its end
        self._grammar_asking = False    # a job being asked (outside the lock: `grammar`)
        self._grammar_cut = False       # a Generate stopped one: its end asks again, whatever its outcome
        subscribe = getattr(registry, "subscribe", None)
        if subscribe is not None:
            subscribe(self._yield_grammar)
            subscribe(self._yield_index)

    # --- reading ------------------------------------------------------------------------------------------------ #
    def index_log(self):
        """The indexer's log of its newest run (setup's load screen reads its count there), or None (no log kept)."""
        return os.path.join(self._log_folder, LOG_NAME) if self._log_folder else None

    def indexing(self):
        """Whether an index ask is under way — its check, its run, or a forced ask waiting for the next (setup's load
        screen: idle, its words step is over, whatever the reason no run came)."""
        with self._lock:
            return self._indexing or self._again

    def state(self):
        with self._lock:
            return self._state

    def subscribe(self, callback):
        """`callback(State)` when Connect's line or Koe's port changed, on the worker's thread."""
        with self._lock:
            self._subscribers.append(callback)

    def on_repaired(self, callback):
        """`callback(language, note)`: what a Repair did that no window has said yet (the window closed during it), on
        the worker's thread."""
        with self._lock:
            self._repaired.append(callback)

    def on_indexed(self, callback):
        """`callback(language)` after each indexer run, on its thread."""
        with self._lock:
            self._indexed.append(callback)

    # --- the window's triggers (each returns at once) ------------------------------------------------------------ #
    def started(self):
        """The window opened: the install note, surasura.json, Koe as the settings say, and — unless timers are off —
        the indexer and the store's helper 1.5 s on, Connect's notice 2.5 s on, the Rarity tables' warm-up 3 s on,
        hato's daily update 20 s on (Hato-UP), yt-dlp's weekly update 25 s on (YTDLP-AUTO), the YouTube lines' sounds 45 s
        on (LINE-SOUND)."""
        self.worker.put(self._install_note)
        self.worker.put(self._tools_entry)
        self.worker.put(self._koe)
        if os.environ.get("SURASURA_NO_UI_TIMERS"):
            return
        self._later(START_INDEX, lambda: self.index(force=True))
        self._later(START_MAINTAIN, lambda: self.worker.put(self._maintain))
        self._later(ARRIVALS_AT, lambda: self.worker.put(self._arrivals))
        self._later(WARM_AT, lambda: self.worker.put(self._prepare_preview))
        self._later(HATO_AT, self._hato_update)
        self._later(GRAMMAR_AT, lambda: self.worker.put(self._grammar_check))
        self._later(YTDLP_AT, self._ytdlp_update)
        self._later(SOUNDS_AT, self._line_sounds)

    def activated(self):
        """The window came back into focus: the indexer (2 s throttle), the store's helper (2 s after the last)."""
        self.index()
        self._schedule_maintain()

    def language_changed(self, language):
        """A switch points at another store: re-index that language, and its store's helper."""
        with self._lock:
            self.language = language or "ja"
        self.index(force=True)
        self._schedule_maintain()

    def koe_changed(self):
        """The speech switch moved (or its settings): start or stop the helper to match."""
        self.worker.put(self._koe)

    def index(self, force=False):
        """Keep the token store fresh (`_maybe_launch_indexer`): a stat-only check on the worker, then the indexer as
        an `indexer` job when there is work. None when asked, else why not. A forced ask while one runs (from its
        check to its end) is *busy* but remembered: the check runs once more when that one ends, however many came."""
        if os.environ.get("SURASURA_NO_AUTOINDEX"):
            return "off"
        with self._lock:
            if self._closed or self._indexing:
                if force and not self._closed:
                    self._again = True
                return "busy"
            now = self._clock()
            if not force and now - self._last_index < INDEX_EVERY:
                return "throttled"
            self._last_index = now
            self._indexing = True
            language = self._index_language = self.language
        if not self.worker.put(self._index_check, language):
            with self._lock:
                self._indexing = False
            return "closed"
        return None

    def halt(self):
        """The quit began (the window may stay up a while for a write to end): the start-up timers taken back and
        nothing more started from here — no store helper, no Connect notice, no indexer. `close()` still runs the rest
        at the end."""
        with self._lock:
            self._closed = True
            if self._indexing:
                self.left.add(self._index_language)
            if self._again:
                self.left.add(self.language)
            timers, self._timers = self._timers, []
            maintain, self._maintain_timer = self._maintain_timer, None
        for timer in timers + ([maintain] if maintain is not None else []):
            timer.cancel()
        self._hato_stop.set()

    def close(self, store=True):
        """The window closed (after it is gone: this waits). No timer left, Koe stopped, Connect's `at_close`, then —
        unless `store=False` (the window's quit runs it apart, after the single-instance claim is let go) — the store's
        close trigger (`close_store`)."""
        with self._lock:
            self._closed = True
            timers, self._timers = self._timers, []
            maintain, self._maintain_timer = self._maintain_timer, None
        for timer in timers + ([maintain] if maintain is not None else []):
            timer.cancel()
        self._hato_stop.set()
        sounds = sys.modules.get("modules.youtube_downloader.line_sound")    # (a ▶ may have loaded it with no chore)
        if sounds is not None:
            sounds.close()
        self.worker.close()
        self._koe_stop()
        try:
            settings = self._settings.get()
            if settings.get("connect_enabled"):
                from app.connect import notice
                notice.at_close(self.language)
        except Exception as e:
            print(f"Arrivals notice at close: {e}")
        if store:
            self.close_store()

    def close_store(self):
        """The store's close trigger for each language (`maintain_at_close`: in-process, never waits for a helper; an
        export of the copy takes seconds at 100k items: Library_Store_Spec's L3.1 figures, 6.7–14.5 s)."""
        try:
            from app import library_store
            for language in ("ja", "zh"):
                try:
                    library_store.maintain_at_close(language)
                except Exception as e:
                    print(f"Library store ({language}) at close: {e}")
        except Exception:
            pass

    # --- inside: timers ----------------------------------------------------------------------------------------- #
    def _hato_update(self):
        """Hato-UP: hato's daily update looked after on its own thread (`hato_update.start`), once a window; never for
        a closing one."""
        with self._lock:
            if self._closed or self._hato_thread is not None:
                return
            try:
                from app.services import hato_update
                self._hato_thread = hato_update.start(self._settings.get, self._hato_stop)
            except Exception as e:
                print(f"hato's update: {e}")

    def _ytdlp_update(self):
        """YTDLP-AUTO: the YouTube downloader's weekly yt-dlp update looked after on its own thread
        (`auto_update.start`), once a window; never for a closing one; nothing without the module."""
        with self._lock:
            if self._closed or self._ytdlp_thread is not None:
                return
            try:
                from modules.youtube_downloader import auto_update
            except Exception:
                return                              # the module absent (or broken): the app goes on
            try:
                self._ytdlp_thread = auto_update.start(self._settings.get, self.registry, self._hato_stop)
            except Exception as e:
                print(f"yt-dlp's weekly update: {e}")

    def _line_sounds(self):
        """LINE-SOUND: the sounds of NOW's YouTube titles brought in in the background (`line_sound.start`), once a
        window; never for a closing one; nothing without the module."""
        with self._lock:
            if self._closed or self._sounds_on:
                return
            try:
                from modules.youtube_downloader import line_sound
            except Exception:
                return                              # the module absent (or broken): the app goes on
            try:
                line_sound.start(self._settings.get, self.registry)
                self._sounds_on = True
            except Exception as e:
                print(f"YouTube lines' sounds: {e}")

    def _later(self, delay, call):
        with self._lock:
            if self._closed:
                return
            self._timers.append(self._timer(delay, call))

    def _schedule_maintain(self):
        """The store's helper 2 s after the last trigger: one check for a burst (Library_Store_Spec §6.7)."""
        if os.environ.get("SURASURA_NO_UI_TIMERS"):
            return
        with self._lock:
            if self._closed:
                return
            if self._maintain_timer is not None:
                self._maintain_timer.cancel()
            self._maintain_timer = self._timer(MAINTAIN_SETTLE, lambda: self.worker.put(self._maintain))

    # --- inside: the indexer ------------------------------------------------------------------------------------ #
    def _index_check(self, language):
        """(The worker.) The stat-only check, then the job. Whatever fails before the job is made (the script, the
        settings, the update's flag) leaves nothing busy: the next trigger asks again (HR-11)."""
        submitted = False
        try:
            from app.zh_script import effective
            script = effective(language, self._settings.get().get("zh_script", "asis"))
            try:
                need = self._needed(language, script)
            except Exception:
                need = False
            if need and not self._update_staged() and not self._closed:
                from app.services import causes
                self.registry.submit("indexer", INDEX_LABEL, automatic=True, on_quit="cancel",
                                     start=lambda job: threading.Thread(target=self._run_indexer, args=(job, language),
                                                                        name="chores-indexer", daemon=True).start(),
                                     cancel=self._cancel_indexer,
                                     cause=causes.Cause(WHY_INDEX, time.time(), "generate"))
                submitted = True
        finally:
            if not submitted and self._not_busy():
                self.index(force=True)

    def _run_indexer(self, job, language):
        """(The job's thread.) The indexer as a child process, to its end."""
        returncode, message, log, asks = None, None, None, None
        try:
            from app.path_utils import build_subprocess_env, is_frozen
            env = build_subprocess_env(is_frozen())
            from app.services import gentle
            if gentle.rereading() is not None:      # FIRST-START: the whole re-read alone, on every core
                from app.token_index import EVERY_CORE_ENV
                env[EVERY_CORE_ENV] = "1"
            if self._log_folder:
                os.makedirs(self._log_folder, exist_ok=True)
                log = open(os.path.join(self._log_folder, LOG_NAME), "w", encoding="utf-8")
                from app.indexer import YIELD_ENV
                asks = os.path.join(self._log_folder, INDEX_YIELD)
                _remove(asks)
                env[YIELD_ENV] = asks
                with self._lock:
                    self._index_yield = asks
                self._yield_index(self.registry.snapshot())     # a Generate asked before the file had a name
            flags = 0x08000000 if sys.platform == "win32" else 0          # CREATE_NO_WINDOW
            from app.connect.power import popen_below_normal            # a7: below the window, its pools too
            proc = popen_below_normal(indexer_command(language), popen=self._popen, stdin=subprocess.DEVNULL,
                                      stdout=log if log is not None else subprocess.DEVNULL,
                                      stderr=subprocess.STDOUT, env=env, creationflags=flags)
            from app.connect.anki_miner import _bind
            _bind(proc)     # POOL-ORPHAN: ends with the window however it ends (a crash too), its pool with it
            with self._lock:
                self._proc = proc
                stop = job.cancelled
            job.started_process(getattr(proc, "pid", None))     # the update's wait list: this job's row alone
            if stop:
                proc.terminate()
            returncode = proc.wait()
        except Exception as e:
            message = f"The indexer couldn't be started: {e}"
            print(message)
        finally:
            if log is not None:
                log.close()
            with self._lock:
                self._proc = self._index_yield = None
            if asks is not None:
                _remove(asks)
            again = self._not_busy()
            if returncode not in (0, None) and message is None:
                message = f"Indexing ended (exit code {returncode})"
            job.finish(ok=returncode == 0, message=message, cancelled=job.cancelled)
        if returncode is not None:
            with self._lock:
                listeners = list(self._indexed)
            for callback in listeners:
                try:
                    callback(language)
                except Exception as e:
                    print(f"Chores: an indexer listener failed: {e}")
        if again:
            self.index(force=True)

    def _yield_index(self, snapshot):
        """(The registry's listener, under its delivery lock: never this service's lock.) A Generate asked while the
        indexer runs: the indexer is told, once, and ends at its next batch if all it has left is work that can wait
        (`indexer.yielding`); `after_generate` asks it again."""
        path = self._index_yield
        if path is None or not any(view.kind == "generate" and view.state in jobs_module.LIVE for view in snapshot):
            return
        self._index_yield, self._index_cut = None, True
        try:
            open(path, "w").close()
        except OSError as e:
            print(f"Chores: the indexer couldn't be told a Generate waits: {e}")

    def _not_busy(self):
        """The check found nothing, or the indexer ended: nothing busy. -> whether a forced ask came meanwhile (taken:
        the caller asks once more)."""
        with self._lock:
            self._indexing = False
            again, self._again = self._again and not self._closed, False
        return again

    def _cancel_indexer(self, job):
        """The registry's cancel (a quit, or a cancel before it started): the child stopped; nothing left busy, and no
        follow-up run (a forced ask remembered before the cancel goes with it)."""
        with self._lock:
            proc = self._proc
            self._again = False
            if job.state == jobs_module.DONE:
                self._indexing = False      # ended before it started: its thread never runs
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception as e:
                print(f"Chores: the indexer couldn't be stopped: {e}")

    # --- the grammar step (YARDSTICK, option D) --------------------------------------------------------------------- #
    def after_generate(self, run, outcome):
        """The Generate controller's `on_end`: a Japanese Generate that wrote its list → the grammar step; one that
        didn't, after a step it stopped (`_yield_grammar`) → the step again (it goes on from its last batch). After an
        indexer run it cut short (`_yield_index`), either language: the indexer's check again."""
        cut, self._index_cut = self._index_cut, False
        if cut:
            self.index(force=True)
        if getattr(run, "language", None) != "ja":
            return
        with self._lock:
            cut, self._grammar_cut = self._grammar_cut, False
        if outcome == "current" or cut:
            self.grammar("ja")

    def grammar(self, language=None):
        """The grammar step as an automatic `grammar` job (`jlpt.refresh` in a child: `indexer_command` + `--grammar`).
        None when asked, else why not ("off": not Japanese or no automatic children; "busy": one is live — it runs
        once more at its end). The job is asked outside this service's lock: the registry tells its listeners
        (`_yield_grammar`) on the asking thread, under its own delivery lock."""
        language = language or self.language
        if language != "ja" or os.environ.get("SURASURA_NO_AUTOINDEX"):
            return "off"
        from app.services import causes
        with self._lock:
            if self._closed:
                return "closed"
            job = self._grammar_job
            if self._grammar_asking or job is not None and job.state in jobs_module.LIVE:
                self._grammar_again = True
                return "busy"
            self._grammar_asking, self._grammar_again = True, False
        job = None
        try:
            job = self.registry.submit(
                "grammar", GRAMMAR_LABEL, automatic=True, on_quit="cancel",
                start=lambda job: threading.Thread(target=self._run_grammar, args=(job, language),
                                                   name="chores-grammar", daemon=True).start(),
                cancel=self._cancel_grammar, cause=causes.Cause(WHY_GRAMMAR, time.time(), "generate"))
        finally:
            with self._lock:            # kept as the ask ends, in one hold: a second ask never sees none live
                self._grammar_asking = False
                if job is not None and (self._grammar_job is None or self._grammar_job.state not in jobs_module.LIVE):
                    self._grammar_job = job     # (one that started and ended at once is kept too: never a second)
        self._yield_grammar(self.registry.snapshot())   # a Generate already asked: it waits for none of this
        return None

    def _yield_grammar(self, snapshot):
        """(The registry's listener, under its delivery lock: never this service's lock.) A Generate asked: the
        grammar step stops (`after_generate` asks it again; it goes on from its last batch)."""
        job = self._grammar_job
        if job is None or job.state not in jobs_module.LIVE or job.cancelled:
            return
        if any(view.kind == "generate" and view.state in jobs_module.LIVE for view in snapshot):
            self._grammar_cut = True
            job.cancel()

    def _grammar_check(self):
        """(The worker, GRAMMAR_AT after the start.) A Japanese store with a file's grammar not found yet, or a table
        older than the last Generate's clear lines (a step a quit or a Generate cut short) → the step."""
        if self.language != "ja" or self._closed:
            return
        try:
            from app import jlpt, settings_manager, token_index
            from app.path_utils import get_user_file
            results = get_user_file("results")
            clear = jlpt.read_clear(results)
            if clear is None:
                return                          # no Japanese list yet: its Generate asks
            table = jlpt.read_grammar(results)
            need = not jlpt.current(table, clear, settings_manager.load_settings()) or bool(table.get("unread"))
            if not need:
                store = token_index.open_reader("ja")
                if store is not None:
                    try:
                        need = store.grammar_missing()
                    finally:
                        store.close()
        except Exception as e:
            print(f"Chores: the grammar check failed: {e}")
            return
        if need:
            self.grammar("ja")

    def _run_grammar(self, job, language):
        """(The job's thread.) The grammar step as a child process, below normal priority, to its end."""
        returncode, message, log = None, None, None
        try:
            from app.path_utils import build_subprocess_env, is_frozen
            env = build_subprocess_env(is_frozen())
            if self._log_folder:
                os.makedirs(self._log_folder, exist_ok=True)
                log = open(os.path.join(self._log_folder, GRAMMAR_LOG), "w", encoding="utf-8")
            flags = 0x08000000 if sys.platform == "win32" else 0          # CREATE_NO_WINDOW
            from app.connect.power import popen_below_normal
            proc = popen_below_normal(indexer_command(language) + ["--grammar"], popen=self._popen,
                                      stdin=subprocess.DEVNULL, stdout=log if log is not None else subprocess.DEVNULL,
                                      stderr=subprocess.STDOUT, env=env, creationflags=flags)
            from app.connect.anki_miner import _bind
            _bind(proc)                     # ends with the window however it ends
            with self._lock:
                self._grammar_proc = proc
                stop = job.cancelled
            job.started_process(getattr(proc, "pid", None))
            if stop:
                proc.terminate()
            returncode = proc.wait()
        except Exception as e:
            message = f"The grammar step couldn't be started: {e}"
            print(message)
        finally:
            if log is not None:
                log.close()
            with self._lock:
                self._grammar_proc = None
            if returncode not in (0, None) and message is None and not job.cancelled:
                message = f"The grammar step ended (exit code {returncode})"
            job.finish(ok=returncode == 0 or job.cancelled, message=message, cancelled=job.cancelled)
        with self._lock:                    # read after the end: an ask from here on starts its own
            again = self._grammar_again and not self._closed
            self._grammar_again = False
        if again:
            self.grammar(language)

    def _cancel_grammar(self, job):
        """The registry's cancel (a Generate asked, a quit): the child stopped; its batches found so far are kept. An
        ask before the cancel goes with it; one after it (the Generate's end) runs the step once more at its end."""
        with self._lock:
            proc = self._grammar_proc
            self._grammar_again = False
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception as e:
                print(f"Chores: the grammar step couldn't be stopped: {e}")

    # --- inside: the other chores (the worker) ------------------------------------------------------------------- #
    def _install_note(self):
        try:
            from app import path_utils
            path_utils.write_install_note()
        except Exception as e:
            print(f"Install note: {e}")

    def _tools_entry(self):
        """surasura.json in the shared tools folder (09-hato-layer §3): how hato finds Surasura, Connect on or off. A
        failure is only printed (a source checkout writes it only with SURASURA_TOOLS_CLI)."""
        try:
            from app import tools_entry
            tools_entry.refresh()
        except Exception as e:
            print(f"surasura.json: {e}")

    def _prepare_preview(self):
        try:
            from app import token_index
            from app.path_utils import get_user_files_path
            token_index.prepare_preview(self.language, get_user_files_path(self.language))
        except Exception:
            pass
        finally:
            self.warmed.set()

    def build_store(self):
        """Haya-LD: a language with no store yet (JSON mode: a manifest to build from, or a fresh install's folders) —
        its build is part of the window's opening, its list comes from it: asked at once, before the boot (the JSON
        half of `_maintain`; the rest waits for the boot). Returns at once."""
        self.worker.put(self._maintain, True)

    def _maintain(self, build_only=False):
        """The store's helper when it has something to do (`_maybe_maintain`): no store yet but a manifest to build
        from, a change since the last export, or a copy someone else rewrote (once per new stat). `build_only`: the
        first part alone (`build_store`)."""
        language = self.language
        if self._closed:
            return                              # a timer that rang as the quit began: no helper for a closing window
        try:
            from app import library_store
            from app.path_utils import get_data_path, get_user_files_path
            data_dir, user_files_dir = get_data_path(language), get_user_files_path(language)
            if build_only and os.path.exists(library_store.library_db_path(language, data_dir)):
                return                              # a store file is there: no build, its upkeep waits for the boot
            mode, reason = library_store.check_mode(language, data_dir, busy_wait=0.0)
            if reason == "damaged" and not build_only:
                self._look_again(library_store, language, data_dir)
                return
            if mode == "json":
                proc = library_store.spawn_build_if_waiting(language, data_dir, user_files_dir)
                if proc is None and self._fresh(library_store, language, data_dir, user_files_dir):
                    proc = library_store.spawn_maintain(language, "--from-folders")
                self._watch(proc)
                return
            if mode != "store" or build_only:
                return
            from app.services import gentle       # Haya-LD: never before the boot; on a gentle PC its turn
            if gentle.hold("library-maintain"):
                self._maintain_again()
                return
            if language not in self._looked_over:   # REPAIR-4: damage no read has met yet, looked for once per launch
                self._looked_over.add(language)     # (this worker's, after the boot: ≤ 150 ms at 100,000 files)
                if not library_store.look_over(library_store.library_db_path(language, data_dir)):
                    return                          # marked: every page's line says so, with *Repair*
            store = library_store.open_store(language, data_dir, user_files_dir, role="window", busy_wait=0.0)
            if store is None:
                return
            with store:
                note = library_store.take_repair_note(store) if self._repaired else None    # (somebody to say it)
                if note is not None:                    # (said before anything else can fail: it is marked told)
                    for callback in list(self._repaired):
                        callback(language, note)
                due, seen = library_store.maintain_due(store, self._handed.get(language, ""))
            if due:
                proc = library_store.spawn_maintain(language)
                if proc is not None:              # None while an update is staged: not handed on, asked again (HR-24)
                    self._handed[language] = seen
                elif library_store.take_owed(language):
                    self._maintain_again()        # one at work already (another program's): looked at once it's done
                self._watch(proc, language)
        except Exception as e:
            print(f"Library store helper check: {e}")

    def _look_again(self, library_store, language, data_dir):
        """REPAIR-3: a library marked damaged: the helper looks at the whole of it once for each marker, and lets the
        marker go when nothing is wrong with it (`library_store._let_go`). A damaged one waits for *Repair*."""
        try:
            stamp = os.stat(library_store.damaged_marker(library_store.library_db_path(language, data_dir))).st_mtime_ns
        except OSError:
            return
        if self._doubted.get(language) == stamp:
            return
        from app.services import gentle
        if gentle.hold("library-maintain"):
            self._maintain_again()
            return
        proc = library_store.spawn_maintain(language)
        if proc is not None:
            self._doubted[language] = stamp
        elif library_store.take_owed(language):
            self._maintain_again()
        self._watch(proc, language)

    def _fresh(self, library_store, language, data_dir, user_files_dir):
        """(W3.2 P0, IK0-2) A language with no store and no manifest at all — a fresh install, or a language never
        opened: the helper builds its store from the tiers' folders (`--from-folders`, as the Content Manager's open
        does), so the window reaches its empty state and takes a drop. Never over a manifest (that one is built from,
        `spawn_build_if_waiting`) nor a store file (being migrated, or failed: its own path); at most once a minute
        per language (the build trigger's rule)."""
        if os.path.exists(library_store.manifest_path(user_files_dir)) or \
                os.path.exists(library_store.library_db_path(language, data_dir)):
            return False
        now = self._clock()
        if now - self._from_folders.get(language, -FROM_FOLDERS_EVERY) < FROM_FOLDERS_EVERY:
            return False
        self._from_folders[language] = now
        return True

    def _maintain_again(self):
        """Haya-LD: the helper's check once more in MAINTAIN_AGAIN s — one waiting at a time."""
        with self._lock:
            if self._again_maintain:
                return
            self._again_maintain = True

        def again():
            with self._lock:
                self._again_maintain = False
            self.worker.put(self._maintain)
        self._later(MAINTAIN_AGAIN, again)

    def _watch(self, proc, language=None):
        """A detached helper (`spawn_maintain`'s Popen) listed as a job until it ends; quitting leaves it running —
        unless the close's *Stop and quit* cancels it (row 35, `jobs.STOPPABLE_AT_QUIT`): ended through this Popen,
        whose open handle keeps its pid from being reused, and alone (`maintain` starts no child; a kill mid-way
        rolls its transaction back)."""
        if proc is None:
            return
        lock = threading.Lock()

        def stop(_job):
            with lock:
                if proc.poll() is None:
                    proc.kill()
        from app.services import causes
        job = self.registry.record("library-maintain", MAINTAIN_LABEL, cancel=stop, on_quit="detach",
                                   cause=causes.Cause(WHY_MAINTAIN, time.time(), "arrivals"))
        job.started_process(getattr(proc, "pid", None))     # the update's wait list: this job's row alone

        def wait():
            try:
                returncode = proc.wait()
            except Exception:
                returncode = None
            job.finish(ok=True, message=None if returncode == 0 else f"exit code {returncode}")
            if language is not None and not self._closed:
                from app import library_store
                if library_store.take_owed(language):     # Haya-LD: asked while it ran: the check once more
                    self.worker.put(self._maintain)
        threading.Thread(target=wait, name="chores-maintain", daemon=True).start()

    def _arrivals(self):
        """With Connect's preview on: what another program registered while Surasura was closed, named once."""
        if self._closed or not self._settings.get().get("connect_enabled"):
            return
        try:
            from app.connect import notice
            line = notice.at_open(self.language)
        except Exception as e:
            print(f"Arrivals notice: {e}")
            return
        if line:
            self._publish(notice=line)

    def _koe(self):
        """(The worker: `stop` may wait 2 s.) Koe's helper to match the switch (`apply_koe_state`): started when
        revealed and on, stopped when off; the module absent: nothing. A server this service owns, never a job (it
        never ends: the bar's line would never stop), and nothing written to settings.json (the Tk load's promotion of
        `source_display` is not ported: nothing automatic writes settings)."""
        try:
            koe = importlib.import_module("modules.koe")
        except Exception:
            return
        try:
            on = bool(koe.is_revealed()) and bool(self._settings.get().get("enable_koe"))
        except Exception:
            on = False
        if not on or self._closed:
            self._koe_stop(koe)
            return
        try:
            self._settings.flush(10.0)        # the helper reads settings.json itself
        except Exception:
            pass
        try:
            port = koe.start_server(None)     # idempotent: a running helper answers its port
        except Exception as e:
            print(f"Warning: could not change the speech helper state: {e}")
            port = None
        self._publish(koe_port=port)

    def _koe_stop(self, koe=None):
        """The helper stopped, its port let go (idempotent; a worker's call or the close's)."""
        if koe is None:
            try:
                koe = importlib.import_module("modules.koe")
            except Exception:
                return
        try:
            koe.stop_server()
        except Exception as e:
            print(f"Koe: the helper couldn't be stopped: {e}")
        self._publish(koe_port=None)

    def _publish(self, **changes):
        with self._lock:
            fresh = self._state._replace(**changes)
            if fresh._replace(seq=self._state.seq) == self._state:
                return
            self._state = fresh._replace(seq=self._state.seq + 1)
            snap = self._state
        with self._deliver:
            with self._lock:
                if snap is not self._state:
                    return
                subscribers = list(self._subscribers)
            for callback in subscribers:
                try:
                    callback(snap)
                except Exception as e:
                    print(f"Chores: a listener failed: {e}")
