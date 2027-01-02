"""The shell: Surasura 3.0's main window (W2.1; the window's spec 01 §1.5 item 1, 05 §5.1–5.5, §5.9, §5.11–5.12).

The window, edge to edge under Windows' own title bar (n1); the header (the mark, the wordmark, the subline); the tabs
(Current · Finished · Needs you · Settings) over one page each; the bottom bar (what runs, the newest command-line
failure, Connect's line when it exists). W3.1a's frame (`frame.py`): the header + tabs one band with the vein under the
current tab and the jobs' hairline along its foot, the level ▾ and its pop (Generate) with *Journey ↗* beside it, the edges
baked onto the content, the footer's emerald (the AnkiWeb mark's words in its hover) and known corner, and Current's
Goal dock (its wells for the drag). Given a library (`Services(library=…)`: W2.2's reader),
Current, Finished and Needs you show it (`screens.py`, display only until W3.1 / W3.2); without one, and Settings until
W3.3, a page shows its waiting state. The header's controls arrive with their features: no control here does nothing
(the wiring check, tests/qt/test_wiring.py).

What it holds is a view (02 §2.1): settings come from the settings service, jobs from the registry, the bar from the
status service, all through `bridge.py`; the window's size, place and tab live in `window_state.json` in this
install's local data folder, never in settings.json (S16). The look — theme and text size — is set on the
QApplication before the first paint (`open_window`), and changes live (`set_look`, P-text: W2.1 row 9).

App-wide: **Esc and the mouse's Back button** close every open overlay at once, else a secondary window, and **never
the main window** (✅ G1.2-2); Forward does nothing. Tooltips are the bubble (`tooltip.py`). Both read the events
through one app-wide filter (`AppFilter`, a9.1).

Run it: `python app_entry.py` on the 3.0 line (or `main()` here).
"""
import functools
import importlib
import json
import math
import os
import sys
import threading
import time
import traceback
from types import SimpleNamespace

# Run as `python -m app.qt.shell`, the window is the ONE imported module's: this file's body run as `__main__` was a
# second copy beside the `app.qt.shell` that needs.py, settings_sources.py and the wizard import, with a Connect feed
# of its own (`_CONNECT_FEEDS`: the window's one feed) (ENTRY-ONCE, 3.0.21; analyzer.py's entry). Before the body.
if __name__ == "__main__":
    from app.qt import shell as _one
    sys.exit(_one.main())

from PyQt6 import sip
from PyQt6.QtCore import (QChildEvent, QDynamicPropertyChangeEvent, QEvent, QModelIndex, QObject, QPointF, QRect, QSize,
                          Qt, QTimer, QTimerEvent, pyqtSignal)
from PyQt6.QtGui import (QFontMetrics, QFontMetricsF, QGuiApplication, QHideEvent, QHoverEvent, QIcon,
                         QInputMethodQueryEvent, QKeySequence, QLinearGradient, QMoveEvent, QPainter, QPaintEvent,
                         QResizeEvent, QShortcut, QShowEvent)
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QDialog, QHBoxLayout, QLabel, QMainWindow, QPushButton,
                             QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from app import path_utils, scrub, theme
from app.qt import applog, bridge, frame, hud, motion, strings, style, titlebar, toast, tooltip
from app.services import hand_marks                       # MARKS-HOLD: a ✓ kept until it is written
from app.services import held as held_module             # FREEZE-MEASURE: the window held, logged
from app.services import jobs as jobs_module
from app.services import press as press_service
from app.services import settings as settings_service
from app.services import status as status_service
from app.services import view_rows                         # the journey's episode for a row (JO-3)
from app.qt import screens                                # W2.2: the pages a library fills
from app.qt import press as qpress                        # round 8 row 45: a press reacts at once
from app.qt import standing as standing_qt                # round 8 row 54: every standing line's ✕
from app.qt import phase_strip                            # the phase strip: five circles at the bar's bottom left
from app.qt import star_ask                               # Surasura's star ask (2026-10-31)
from app.qt import tool_icons                             # try a9 #5: the open windows beside Anki
from app.services import phase as phase_service
from app.services import standing as standing_service
from app.services import window_idle
from app.qt import covers as qcovers                      # --- W3.2 Q6: the titles' own pictures
from app.qt import first_covers

TABS = ("current", "finished", "stats", "needs", "settings")
STATE_FILE = "window_state.json"
STATE_VERSION = 1
DEFAULT_SIZE = (1280, 800)
POLL_MS = 500
LOOK_TICK_MS = 5 * 60 * 1000    # SRC W1b: the source folders' tick (`sources.due` says when it's an hour: FOCUS_S apart)
JOURNEY_FILE = "reading_list_static.html"   # the report's file in `results` (`static_html_generator.OUTPUT_FILE`)
JOURNEY_LACKS = "lacks"     # `Services.open_journey`: opened, but the asked episode isn't in the journey yet (JO-1)
JOURNEY_OLD_LOOK = "old-look"   # ... opened as drawn before a Journey setting changed: a Generate is due (a6 #5)
FIRST_CARDS_GO = phase_service.Go("needs", ("first-cards",))   # Kantan-B2b: 鉱 amber while D1's line waits for a yes
GONE_GO = phase_service.Go("needs", ("folder-gone",))   # a7: 届 amber for a gone folder opens its card (`needs.FOLDER_GONE`,
#                                                         the services' needs module: not imported by the shell at load)
# Kantan-G: the circles whose pause holds a step of Connect's own (鉱 its mining; ス its Generate, 順 its re-order and
# Backfill, Anki its syncs — `runner.CIRCLE_WAITS`): their resume kicks Connect, so what waited goes on from its step
CONNECT_HELD_BY = frozenset((phase_service.MINER, phase_service.SURASURA, phase_service.JUNBAN, phase_service.ANKI))
JOURNEY_DRAW_WAIT = 60.0    # a6 #5: how long *Journey ↗* waits for a re-render (seconds), then opens the journey as it is
JOURNEY_READ_WAIT = 600.0   # A: how long an export waits for the journey's catch-up (a big library's Generate), at most
# E20 (IK-22): at quit, what can't stop part-way — an Anki write the window started (finishing its batch: Anki
# finishes a request it received), Generate writing your list — is waited for up to this long ("≤ a few seconds"), with
# the window up and its bar saying so (`ShellWindow._finish_first`), then whatever is left of it at `shutdown`. Under
# the next start's `single.WAIT_FOR_FIRST_S` (10 s), so a start during the wait still finds the claim free in time.
QUIT_FINISH_WAIT = 8.0
# No unbounded wait at exit. The duties' close — Koe's stop (two 2 s joins at most), Connect's `at_close` (the
# store opened with its 1 s busy wait, one write) — goes on for at most this long before the single-instance claim is
# let go; then the store's close trigger (`maintain_at_close` for both languages, as the Tk `on_closing` runs it: an
# export of the copy measured 6.7–14.5 s at 100k items, L3.1) for at most QUIT_STORE_WAIT. Past a cap the process ends
# without it: the store stays the truth, the copy is exported at the next trigger (a temp file left is cleared, §6.7).
QUIT_CLOSE_WAIT = 6.0
QUIT_STORE_WAIT = 60.0
# W3.5 row 7: the re-order host is stopped this long before the duties' close cap, so `stop()` is sent before the quit
# gives the close up. Its `CLOSE_WAIT_S` (15 s, the Tk wait) is not waited here: a write running at the close is waited
# for with the window up (E20's `QUIT_FINISH_WAIT`: its `replan` job is a `wait` job), then what is left — a pending
# settle, the S3 sync — inside `QUIT_CLOSE_WAIT`: ≤ 14 s in all, under `CLOSE_WAIT_S` and the update's 20 s grace; past
# it the helper finishes a write in hand by itself.
REPLAN_MARGIN = 0.25
# W3.2 P0 (AD0-1): at a language switch, the old writer's thread is waited for up to the store's lock wait and this
WRITER_JOIN_MARGIN = 1.0
# P-text (W2.1 row 9): a theme or text-size switch with the shell's widgets alive measured well under ~300 ms, so a
# change applies at once (G1.2-21). W3.3 measures it again with its Settings page alive; False = *Restart to apply*.
LIVE_LOOK = True
ANKI_LOOK_EVERY = 10.0                 # Kantan-B1 (B3): s between two looks at Anki while 順's deck to pick waits for it
PATH_LABEL_ROWS = 64                  # Mado-EZP: the cards step's label names the first row to mine among these
BANK_AFTER_S = 30.0                   # the Stats bank waits for the numbers' read of a new plan, at most this long
REFRESH_CAP_S = 120.0                 # round 8 row 45: Refresh's press at most this long (a look that failed tells nothing)
# W3.4: at exit, how long the quit waits for the thread pool's workers (`bridge.wait_for_workers`) after the window
# closed and the duties stopped, and for each of the ported 順 windows' own threads (`junban-*`): a worker still running
# Python as the process ends can crash it (row 6's find).
QUIT_WORKERS_MS = 3000
COVERS_SETTLE_MS = 2000               # START-COVERS: the first screen's pictures are kept this long after the last change
QUIT_THREAD_JOIN_S = 2.0


# --- the services the window calls ------------------------------------------------------------------------------- #
def _redraw_coming(services):
    """(Any thread; at once.) F7: a reader's wish waits for the journey keeper's look (`Replan.journey_catching_up`) —
    a plain move's redraw from the plan is about to be asked for (seconds)."""
    replan = getattr(services, "replan", None)
    try:
        return bool(replan is not None and replan.journey_catching_up())
    except Exception:
        return False


class Services:
    """The window's services, made once per window (the settings file is read here, before the first paint).

    W3.5: the dashboard's duties — the Generate controller, the update service, automatic sync / Generate / 順
    (`automation`) and the start-up chores — are given (a test's stand-ins) or made by `make_duties()` on a worker
    after the first paint (`ShellWindow.start_duties`, which `main` connects; their imports stay off the first paint),
    then started there (`start`). Qt-free: everything here runs on a worker or after the window is gone."""

    def __init__(self, settings=None, registry=None, status=None, library=None, controller=None, updates=None,
                 automation=None, chores=None, replan=None, writer=None, library_for=None):
        self.settings = settings if settings is not None else settings_service.SettingsService()
        self.registry = registry if registry is not None else jobs_module.JobRegistry()
        self.status = status if status is not None else status_service.StatusService(self.registry)
        self.library = library            # W2.2: a library reader (app/services/library_reader.py), or None
        # W3.1a: the window's writer (`app/services/moves.Writer`, on the reader's opener; its `numbers` the reader's),
        # or None — then nothing in the window writes. The window starts it (and its replay) and wires its callbacks;
        # the quit waits for its queue (`finish_moves`). The real `main()`'s: `open_services` (W3.2 P0).
        self.writer = writer
        self._wire_writer(writer)
        # --- W3.2 P0: `library_for(language)` -> (reader, writer): another language's library at a switch
        # (`_switch_library`); None (a test's library, or none) — the window keeps the library it was given
        self.library_for = library_for
        self.library_after_frame = False        # True (`open_services`): the window starts the reader after the first frame
        self.library_failed = None              # main's words when `open_services` failed (the pages say them)
        self._library_lock = threading.Lock()   # one switch at a time; the quit waits for one under way
        self._asked = None                      # the language the window asked for last (`ask_language`, its thread)
        # --- W3.5: the duties
        self.controller, self.updates, self.automation, self.chores = controller, updates, automation, chores
        # row 7: the journey keeper and the re-order host of the language open (`replan_host.Replan`), made with the
        # duties (given: a test's); never one of `has_duties`' four
        self.replan = replan
        # Haya-LD: the one scheduler the background work asks for a turn (`services.gentle`): `open_services`' (the real
        # window's, attached before anything can ask), none under SURASURA_NO_UI_TIMERS or for a test's own Services
        self.gentle = None
        self.boot = threading.Event()     # Haya-LD: the window booted (`booted`): its list from disk drawn, idle once
        self._replan_wired = False
        self._generate_wired = False            # a6: the controller's end heard once (`_generate_ended`)
        self.replan_heard = []                  # finish-pending: told each line the host says (its worker) — the
        #                                         window's drag controller's: a press waiting for its re-order ends
        #                                         with some
        self.whole_words_heard = []             # told (language, words) by `_whole_words_known` (services.new_words)
        self.coverage_heard = []                # COVERAGE-SENT: told (language, words %, sentences %) by `_coverage_moved`
        self.lists_heard = []                   # told () once the window follows a list it didn't make (`_list_made`)
        self._list_key = None                   # ... the last list followed, its own runs' too (`library_reader.list_key`)
        self._list_owed = False                 # ... one came while a run of the window's was on its way: its end's
        self._list_over = None                  # ... the state of a run whose end was told: nothing waits for it
        self._list_lock = threading.Lock()      # ... the three together (the reader's thread, a run's)
        self.stats_heard = []                   # told (language, when their read began, its counts' version) once a
        #                                         Generate's or a sync's Stats figures are banked
        self.numbers_heard = []                 # STATS-WAITS: told (language) as the window's counts land or change
        self.words_heard = []                   # BRIDGE-2: told (language) each time a word list's write lands (any
        #                                         thread: `_words_marked`) — Settings' level numbers read again
        self.language = self.settings.get().get("target_language") or "ja"
        self.hand_marks = hand_marks.HandMarks(follow=self._words_marked, log=lambda line: applog.log("shell", line))
        #                                   MARKS-HOLD: a hand's mark kept from its press until it is written
        self.closing = threading.Event()  # set at quit: a Generate still waiting for `results` starts nothing
        self.quit_hook = None             # the window's: the update hands over (called on a worker)
        self.say = None                   # the window's: a line for its bottom bar (any thread; Q4-16's session look)
        self.ask_video = None             # the window's: where a line's video is, asked of the learner (VIDEO-FOUND)
        self.anki_look = None             # Q4-4 / Q4-16: the window's session look (default `anki_session.at_window`;
        #                                   a test's stand-in)
        self.anki_session_thread = None   # the look's thread at the window's start (`_look_at_anki`), once started
        self.restarted = False            # alpha 4 M6: this start is *Restart now*'s (`RESTARTED`): Anki isn't opened
        self._look_after_setup = False    # B-10: the start's look held while the setup wizard is up (AD-8)
        self._look_after_pause = False    # Kantan-G: the start's look held while Anki's circle is paused (its resume)
        self._look_after_reread = False   # FIRST-START: the start's look held while every file is read again
        self._sync_owed = False           # the start's forced known-words sync, owed to the start's look (IK-2)
        self._session_lock = threading.Lock()
        self._session_running = False     # a session look under way (one at a time)
        self._session_looked = float("-inf")    # when the last one began (`time.monotonic`; the focus's throttle)
        self.started = False
        self._quit_lock = threading.Lock()
        self._quit_began = None           # when the quit began (`_stop_starting`): E20's wait counts from it
        self._held = False                # row 35: gated jobs held while the close's sheet asks (`hold_starting`)
        # W3.5 part 3 (AD-8 / IK2-7): set while the setup wizard is up — no quiet Generate (the automatic one, the
        # journey keeper's) before its last page sets the level; an upgrader's library has no journey yet
        self.setup_open = threading.Event()
        # Mado-PZ: the circles paused at the bar (settings.json's `paused`: kept across a restart) — their automatic
        # jobs wait in the registry, *paused*, until a click resumes them (a job you asked for never waits for it)
        from app import settings_manager
        self.paused = settings_manager.paused(self.settings.get())
        self.registry.gate(self._pause_gate, automatic=True, pause=True)
        if self.has_duties():
            self._provide()

    # --- W3.5: the dashboard's duties --------------------------------------------------------------------------- #
    SESSION_LOOK_EVERY = 60.0     # seconds between two of the session's looks at a focus (the Tk CONNECT_LOOK_EVERY)

    def _known_moved(self, language):
        """(The indexer's or a Generate's thread.) Either normalizes KnownWord.json again when a sync moved it: the ✓
        chip's counter of the library open (its language's) reads the token store's known words again (CARD-LEFT)."""
        library = getattr(self, "library", None)
        chips = getattr(library, "chips", None)
        if chips is not None and getattr(chips, "language", None) == language:
            chips.known_moved()
        self._rebank_stats(language)

    _bank_lock = threading.Lock()
    _bank_running = False
    _bank_again = False
    _bank_language = None

    def _rebank_stats(self, language):
        """STATS-ADAPT round 3: the Stats tab's bank read again after a Generate or a sync (`stats.rebank`: only once
        the learner has opened Stats), on its own thread — one at a time; asked again meanwhile, it reads once more
        after. The numbers first (HOLD-LANDING): beside them it slowed a save, and banked the last plan's *N new*.
        Never on the window's thread, never at a quit."""
        if self.closing.is_set():
            return
        with self._bank_lock:
            self._bank_language = language                # asked again meanwhile: the newest language is read
            if self._bank_running:
                self._bank_again = True
                return
            self._bank_running = True

        def run():
            from app.services import stats
            while True:
                writer = getattr(self, "writer", None)      # (its language's figures, a switch while it waits or not)
                idle = getattr(getattr(writer, "numbers", None), "idle", None)
                if idle is not None:
                    idle(BANK_AFTER_S)
                with self._bank_lock:
                    language, self._bank_again = self._bank_language, False     # (asked while it waited: this read)
                try:
                    if not self.closing.is_set():
                        began = time.monotonic()
                        # STATS-WAITS: never banked without its counts: the page is told (None) and reads for itself
                        source = next((w for w in (writer, getattr(self, "writer", None))
                                       if stats.numbers_in(w, language)), None)
                        counts = stats.numbers_version(source)       # (before them: a change meanwhile is seen)
                        numbers = stats.live_numbers(source, language)
                        had = stats.counted(numbers)
                        if not had:
                            counts = None
                        if not had or stats.rebank(language, self.settings.get(), numbers):
                            for heard in list(getattr(self, "stats_heard", ())):
                                heard(language, began, counts)
                except Exception as e:
                    applog.log("shell", f"the Stats bank after a Generate or a sync: {e!r}")
                with self._bank_lock:
                    if not self._bank_again:
                        self._bank_running = False
                        return
                    self._bank_again = False

        threading.Thread(target=run, name="stats-bank", daemon=True).start()

    def has_duties(self):
        return None not in (self.controller, self.updates, self.automation, self.chores)

    def make_duties(self):
        """(A worker.) The duties not given, made as the Tk dashboard runs them (A.md's recipe). -> self."""
        from app.services import automation as automation_module
        from app.services import chores as chores_module
        from app.services import generate as generate_module
        from app.services import updates as updates_module
        if self.controller is None:
            self.controller = generate_module.GenerateController(self.registry, closing=self.closing, settle=0)
        if self.updates is None:
            self.updates = updates_module.UpdateService(self.settings, self.registry, on_quit=self._ask_quit)
        if self.chores is None:
            self.chores = chores_module.Chores(self.registry, self.settings, self.language)
        if self.automation is None:
            chores = self.chores
            self.automation = automation_module.Automation(self.registry, self.controller, self.settings,
                                                           self.language, index=lambda: chores.index(force=True))
            # IK-10: asked again after the indexer — and the known words counted again: it worked out the figure's
            # sentence words (KNOWN-COUNT)
            chores.on_indexed(lambda _language: self.automation.known_changed())
            chores.on_indexed(self._whole_words_known)
            chores.on_indexed(self._known_moved)                                 # CARD-LEFT: the ✓'s known words
            self.controller.on_end(chores.after_generate)       # YARDSTICK: the grammar step after a Japanese list
        if self.replan is None:
            from app.services import replan_host as replan_module
            self.replan = replan_module.Replan(self.registry, self.controller, self.settings, self.language,
                                               on_line=self._replan_line,
                                               keeper_options={"freeze_gc": getattr(self.library, "freeze_gc", False)})
        self._provide()
        return self

    def _provide(self):
        """The duties' failures to the bar and Needs you (E10, IK-7): `StatusService` providers; row 7's wiring."""
        providers = getattr(self.status, "providers", None)
        if providers is not None:
            controller, updates = self.controller, self.updates

            def generate_failure():
                failure = getattr(controller, "failure", None)
                if failure is not None:     # kept while another run starts at once (A12): never the state's `queued`
                    return failure(self.language)           # the language open's: never another's
                from app.services import generate as generate_module
                state = controller.state()
                return state.message if state.state == generate_module.FAILED else None
            providers.update(update=updates.failure, generate=generate_failure)
        on_end = getattr(self.controller, "on_end", None)
        if on_end is not None and not self._generate_wired:
            self._generate_wired = True
            on_end(self._generate_ended)
        self._wire_replan()

    def _generate_ended(self, _run, outcome):
        """(The run's thread.) a6: a Generate that finished wrote a new plan, and nothing else tells the numbers so —
        they re-read it only when the order moves (`moves.open_library`), and a Generate moves no order: Current's rows
        kept *not analysed yet* until the next move. Any Generate — the user's, the automatic one, the keeper's."""
        if self.closing.is_set():
            return
        if getattr(self.gentle, "gentle", False):
            self._wake_connect()          # Haya-LD: its next step waited for this Generate (GENERATE_FIRST)
        if self._list_owed_at(outcome):
            self._follow_list()           # another program's came meanwhile, and this run made none
            return
        numbers = getattr(self.writer, "numbers", None)
        steps = (getattr(numbers, "resync", None),) if outcome == "current" else ()
        # Kura-GS2: its snapshots are written after its plan (a move between read them early), by a run whose report
        # failed too: read again at every end
        for step in steps + (getattr(numbers, "read_growth", None),):
            if step is not None:
                try:
                    step()
                except Exception as e:
                    applog.log("shell", f"the numbers after a Generate: {e!r}")
        try:                              # CARD-LEFT: a Generate normalizes the known words: the ✓ reads them again
            self._known_moved(self.language)    # (its own step, after the numbers': never in their way)
        except Exception as e:
            applog.log("shell", f"the card chip after a Generate: {e!r}")
        try:                              # COVERAGE-SENT: a Generate that moved a word target over saved its sentence %
            self._coverage_moved(_run, outcome)
        except Exception as e:
            applog.log("shell", f"the moved Coverage % after a Generate: {e!r}")

    def _list_owed_at(self, outcome):
        """A run of the window's ended: its own list is kept as followed (never a second time). -> Whether another
        program's came while it went and this run made none of its own: followed now."""
        with self._list_lock:
            owed, self._list_owed = self._list_owed, False
            self._list_over = self.controller.state() if self.controller is not None else None
            if outcome != "current":
                return owed
            from app.services import library_reader
            self._list_key = library_reader.list_key()
            return False

    def _list_made(self, key):
        """(The library reader's thread.) A finished list is on disk. The window's own runs are followed at their end
        (`_generate_ended`); any other — Connect's, the command line's — here, once. While a run of the window's is
        under way the stamp may be its own: left to its end (one that only waits its turn hasn't begun: followed now)."""
        if self.closing.is_set():
            return
        with self._list_lock:
            if key == self._list_key:
                return
            now = self.controller.state() if self.controller is not None else None
            if now is not None and now.state in ("running", "cancelling") and now is not self._list_over:
                self._list_owed = True
                return
            self._list_key = key
        self._follow_list()

    def _follow_list(self):
        """(Any worker.) What a Generate of the window's own has read again at its end, for a list it didn't make: the
        numbers, the ✓'s known words and Stats, the known count and Generate's mark, a Coverage % moved, the grammar
        step; then the window (`lists_heard`). Never Anki's order: who made the list places its cards."""
        run = SimpleNamespace(language=self.language)
        numbers = getattr(self.writer, "numbers", None)
        steps = [getattr(numbers, "resync", None), getattr(numbers, "read_growth", None),
                 lambda: self._known_moved(self.language), lambda: self._coverage_moved(run, "current"),
                 getattr(self.automation, "known_changed", None),
                 lambda: self.chores is not None and self.chores.after_generate(run, "current"), *self.lists_heard]
        for step in steps:
            if step is not None:
                try:
                    step()
                except Exception as e:
                    applog.log("shell", f"following a list made elsewhere: {e!r}")

    def _whole_words_known(self, language):
        """(The indexer's thread; a worker, at the start.) The indexer marked the words made whole that were known by
        their pieces (`services.new_words`, once a language): settings.json is read again while memory holds the
        language open, and `whole_words_heard` told (the window's one-time note, its Undo). Settled already and the note
        never shown (the window closed first, or none was open): told now, with the words still marked."""
        from app.services import new_words, word_marks
        held = self.settings.get()
        if new_words.is_open(held, language):
            words = new_words.marked(self.settings.reload(), language)
            if words is not None:               # (the learner's own ✓s from the JLPT page are marked unsaid)
                self._words_marked(language)
        else:
            words, seen = new_words.marked(held, language), held.get("hints_seen")
            if words and not (isinstance(seen, (list, tuple)) and new_words.hint(language) in seen):
                marks = word_marks.marks(language)
                words = [word for word in words if marks.get(word) == "known"]
            else:
                words = None
        if words:
            for heard in list(self.whole_words_heard):
                heard(language, list(words))

    def _coverage_moved(self, run, outcome):
        """(A Generate's thread.) COVERAGE-SENT: the run that moved a learner's word target over saved the sentence %
        in settings.json itself (`analyzer.save_coverage_move`) — read again here, since every later Generate's args are
        built from the settings in memory, and `coverage_heard` told once the file says so (the window's one-time note).
        Only after a finished run of a language on Coverage % whose move is still open in memory: else nothing is read."""
        from app import settings_manager
        language = getattr(run, "language", None)
        held = self.settings.get()
        if (outcome != "current" or language is None or settings_manager.picks(held, language) != "coverage"
                or not settings_manager.coverage_move_open(held, language)):
            return
        moved = self.settings.reload().get("coverage_moved")
        found = moved.get(language) if isinstance(moved, dict) else None
        if isinstance(found, (list, tuple)) and len(found) == 2:
            for heard in list(self.coverage_heard):
                heard(language, found[0], found[1])

    @staticmethod
    def _wake_connect():
        """Haya-LD: a Connect that runs is woken (its wait ends at its next look, never 2 minutes on); none is started."""
        try:
            from app.connect import kick
            if kick.running():
                kick.wake()
        except Exception as e:
            applog.log("connect", f"not woken after a Generate: {e!r}")

    # --- W3.5 row 7: the re-order host and the journey keeper (`app/services/replan_host.py`) -------------------- #
    def _wire_replan(self):
        """Once: the bar's row-7 providers, the update's hold (its states) and the library reader's moves."""
        if self.replan is None or self._replan_wired:
            return
        self._replan_wired = True
        self._provide_lines(self.language)
        subscribe = getattr(self.updates, "subscribe", None)
        if subscribe is not None:
            subscribe(self._update_state)
        self._follow_library(self.library)

    def _follow_library(self, reader):
        """The library reader's moves and lists, heard by the duties."""
        for name, heard in (("subscribe_moves", self._store_moved), ("subscribe_lists", self._list_made)):
            subscribe = getattr(reader, name, None)
            if subscribe is not None:
                subscribe(heard)

    def _provide_lines(self, language):
        """Worker B's providers (W3.5 row 7): the host's line, Connect's line, the AnkiWeb mark, the journey dot — and
        (W31A-2) the cards waiting in Anki — again on a language switch (Connect's line, the dot and the backlog are
        the language's)."""
        providers = getattr(self.status, "providers", None)
        if providers is None:
            return
        replan, get = self.replan, self.settings.get
        providers.update(replan=replan.line,
                         connect=status_service.connect_line(language, get, feed=connect_feed(language, self.settings),
                                                             registry=self.registry),       # row 40: in the line
                         # P4.1 L2 (row 4.1.13): the feed the library's stones are built from — one stamp a tick
                         ankiweb=status_service.ankiweb_line(get), journey=status_service.journey_pending(language),
                         backlog=status_service.anki_backlog(language))

    def _replan_line(self, line):
        """The host said a new line (its worker): the bar asks for it alone; the presses waiting for its re-order hear
        it (`replan_heard`)."""
        refresh = getattr(self.status, "refresh_soon", None)
        if refresh is not None:
            refresh("replan")
        for heard in list(self.replan_heard):
            try:
                heard(line)
            except Exception as e:
                print(f"Re-order: a listener failed: {e!r}")

    def _wire_writer(self, writer):
        """W-1 (K-W4): a mark that moved what counts (`Writer.on_counted`) asks the indexer, so the Rarity preview
        follows; and a mark that moved nothing that counts (`Writer.on_stone`, Keep studying on) asks the journey keeper,
        so the report shows its stone (JS-1)."""
        if writer is not None:
            writer.on_counted = self._counted
            writer.on_stone = lambda: self._stone_marked(writer.language)
            numbers = getattr(writer, "numbers", None)
            if numbers is not None:
                language = getattr(numbers, "language", None)
                numbers.on_figures = lambda: self._numbers_moved(language)

    def _numbers_moved(self, language):
        """(The numbers' worker, the writer's thread, the window's at a drop.) STATS-WAITS: `language`'s counts landed
        or changed, or there are none to come (None: whichever language waits): Stats, opened before them or open under
        them, reads now."""
        if self.closing.is_set():
            return
        for heard in list(self.numbers_heard):
            heard(language)

    def switching(self):
        """STATS-WAITS: a language switch is under way: its writer, and its counts, are to come."""
        return self._library_lock.locked()

    def banking(self):
        """Stats' figures are being read again for the bank (`_rebank_stats`): the page hears of them."""
        return self._bank_running

    def _counted(self):
        """(The writer's thread.) The indexer asked, forced (`Chores.index`: one check and one indexer at a time, so a
        burst of marks is one run while it is under way); nothing before the duties are made or once the quit began."""
        chores = self.chores
        if chores is not None and not self.closing.is_set():
            chores.index(force=True)

    # --- Kotoba-K: Known / Ignore marked by hand (the word card, Settings' lists: app/services/word_marks.py) ---- #
    def mark_words(self, language, marks, known=None):
        """(A worker: it blocks on the files.) `marks` [(word, mark)] written
        (`word_marks.apply`), then the window follows (`_words_marked`). -> the `Marked`. None once the quit
        handed over, nor one still waiting for the known words then (`hand_marks.over`): the next start's may be later.
        `known`: the caller's `anki_sync.KnownFile` (the journey's door): the press's one parse of the known words."""
        from app import anki_sync
        from app.services import word_marks
        if self.hand_marks.over.is_set():
            return word_marks.Marked(error="Surasura closed.", busy=True)
        known = known if known is not None else anki_sync.KnownFile(language)
        result = word_marks.apply(language, marks, known=known, on_wait=lambda _holder: self.hand_marks.keep(),
                                  cancel=self.hand_marks.over)
        if result.done:
            self._words_marked(language, known)
        return result

    def mark_asked(self, asked, language, marks):
        """(A worker.) `mark_words` for a press the window painted at once: `asked`, its number from
        `hand_marks.asked` at the press — kept until this answers, through a close too (MARKS-HOLD)."""
        landed = False
        try:
            result = self.mark_words(language, marks)
            landed = result.error is None
            return result
        finally:
            self.hand_marks.answered(asked, landed)

    def undo_marks(self, language, undo_id=None):
        """(A worker.) The marks of one write put back (`word_marks.undo`: `undo_id`'s, else the last), followed as a
        mark is."""
        from app import anki_sync
        from app.services import word_marks
        known = anki_sync.KnownFile(language)
        result = word_marks.undo(language, undo_id, known=known)
        if result.done:
            self._words_marked(language, known)
        return result

    def words_marked(self, language):
        """(A worker.) Settings' word lists wrote a Known or Ignore word: followed as a mark is."""
        self._words_marked(language)

    def _words_marked(self, language, known=None):
        """A mark landed: the numbers leave every marked word out at once (*N new*, Up next, the word card: no
        Generate first), the known-words count is read again and the journey keeper's quiet time starts (one quiet
        Generate after a burst brings the journey and the lists along). Nothing once the quit began. `known`: the
        press's `anki_sync.KnownFile`: the numbers and the count read its parse, or the file again if it moved since."""
        if self.closing.is_set():
            return
        from app.services import word_marks
        numbers = getattr(self.writer, "numbers", None)
        if numbers is not None and getattr(numbers, "language", None) == language and hasattr(numbers, "leave_out"):
            try:
                numbers.leave_out(word_marks.left_out(language, known=known))
                numbers.idle(NUMBERS_WAIT_S)        # (a worker: the card asked again after this sees them out)
            except Exception as e:
                applog.log("shell", f"the numbers after a mark: {e!r}")
        if language == self.language:               # (another language's lists: its next Generate reads them)
            automation = self.automation
            if automation is not None and hasattr(automation, "known_changed"):
                if known is not None:
                    try:
                        from app import anki_sync
                        anki_sync.count_known(language, known=known)    # (kept: the count asked below finds it)
                    except Exception as e:
                        applog.log("shell", f"the count after a mark: {e!r}")
                automation.known_changed()
            words_marked = getattr(self.replan, "words_marked", None)
            if words_marked is not None:
                words_marked()
        for heard in list(self.words_heard):         # BRIDGE-2: Settings' level numbers (Known, Ignore, Still learning),
            heard(language)                          # told last: the known count asked again above lands beside this

    def _stone_marked(self, language):
        """(The writer's thread.) A watched mark, or its undo, that moved nothing that counts: the journey keeper's
        `marked("stone")` (it reads only the Generate's state; its timer asks whether the report is current, after any
        run in flight) — never once the quit began (the next start's look asks the report half). A mark that moved what
        counts moves `order_version`: `_store_moved` hears that one."""
        if self.closing.is_set() or self.replan is None:
            return
        stone_marked = getattr(self.replan, "stone_marked", None)
        if stone_marked is not None:
            stone_marked(language)

    def _store_moved(self, language, versions):
        """(The library reader's thread.) The order or the pins moved, whoever moved them: one poke, one `changed`;
        the journey dot asked again."""
        if self.closing.is_set() or self.replan is None:
            return
        self.replan.store_moved(language, versions)
        refresh = getattr(self.status, "refresh_soon", None)
        if refresh is not None:
            refresh("journey")

    def _update_state(self, state):
        """(The update service's worker.) *Update now* holds the children: the host goes; the hold's end makes it
        again (the map's G6) — never once the quit began (the quit's own cancel is no hold's end)."""
        if not self.closing.is_set() and self.replan is not None:
            self.replan.update_state(state.state)

    def _ask_quit(self):
        hook = self.quit_hook
        if hook is not None:
            hook()

    def start(self):
        """(A worker, once.) The duties started: the journey asked (the Generate button's mark), the update's outcome
        and check, the sync 2 s on, the chores. Each obeys its test switch. Nothing once the quit began — a close
        while the duties were being made: the last update's outcome stays unread, no timer is armed. Under the quit's
        lock (each call returns at once), so the quit sees the duties either started or never."""
        with self._quit_lock:
            if self.started or not self.has_duties() or self.closing.is_set():
                return False
            self.started = True
            self._hold_while_setup()
            self.hand_marks.start()                  # MARKS-HOLD: the last close's marks first, before the sync asks
            try:
                self.controller.check(settings_service.thaw(self.settings.get()), self.language)
            except Exception as e:
                applog.log("shell", f"the journey check at start: {e}")
            self.updates.begin()
            session = self._session_settings()        # Connect on: the session look first (Q4-4), then known words
            if session is not None:
                self.automation.started(session=True)
            else:
                self.automation.started()
            self._sync_owed = session is not None     # the start's one forced known-words sync waits for the look
            self.chores.started()
            if self.replan is not None:
                self.replan.start()       # the catch-up once; the journey when the store says it is pending
            if self.setup_open.is_set():
                # B-10 (AD-8): no look at Anki while the setup wizard is up — Anki opened, synced and Connect kicked
                # once it closes, on the settings it wrote, whatever Connect was at the start (review F-2)
                self._look_after_setup = True
            elif session is not None:
                self._opening_look_unless_paused(session)
        self._whole_words_known(self.language)      # settled while no window was there to say so
        return True

    def booted(self):
        """(Any thread; once.) Haya-LD: the window booted — Current's list from disk drawn, its loop idle once (or its
        limit passed): the scheduler lets background work go (`gentle.ready`). The window starts its duties after it."""
        if self.boot.is_set():
            return
        self.boot.set()
        if self.gentle is not None:
            self.gentle.ready()

    def _opening_look_unless_paused(self, session):
        """(Under the quit's lock.) The start's look — or, Anki's circle paused (Kantan-G, Sonic 2026-11-19: a pause
        stops all a circle runs by itself), none: no Anki opened, no AnkiWeb sync; it waits for the first focus look
        after the circle's resume (`_focus_look`). Connect is still kicked as the look's end would (Haya-CL): its own
        Anki steps read the pause. While an update reads every file again (FIRST-START), the look, its sync and Connect's
        kick are held whole and run at the re-read's end (`reread_changed`)."""
        from app.services import gentle as gentle_module
        if gentle_module.rereading() is not None:     # FIRST-START: the look, its sync and Connect's kick after the
            self._look_after_reread = True            # whole re-read (`reread_changed`)
            return
        if phase_service.ANKI in self.paused:
            self._look_after_pause = True
            threading.Thread(target=self._kick_connect, name="connect-kick", daemon=True).start()
            return
        self._opening_look(session)

    def reread_again(self, stage):
        """(The scheduler's watcher; NEEDS-TRUE.) ス's pause is over in the middle of the whole re-read and its job isn't
        there: asked for — every file's read, or the list. Returns at once."""
        from app.services import gentle as gentle_module
        if self.closing.is_set():
            return
        if stage == gentle_module.FILES:
            self.chores.index(force=True)
        elif self.replan is not None:
            self.replan.list_wanted()

    def reread_changed(self, stage):
        """(The scheduler's watcher; FIRST-START.) The whole re-read ended (`stage` None): the start's look it held —
        Anki's look and sync, Connect's kick (B-10's and Kantan-G's way, on the settings as they are now) — then
        everything a return to the window asks. Returns at once."""
        if stage is not None:
            return

        def go():
            with self._quit_lock:
                held, self._look_after_reread = self._look_after_reread, False
                if not held or not self.started or self.closing.is_set():
                    held = False
                if held and self.setup_open.is_set():
                    self._look_after_setup = True     # the wizard up: its close runs the look (B-10, `setup_ended`)
                    held = False
                session = self._session_settings() if held else None
                if session is not None:
                    self._opening_look_unless_paused(session)
                    held = False
            if held and self._sync_owed:              # Connect switched off meanwhile: no look, the owed sync goes
                self._sync_owed = False
                self.automation.session_began(True)
            if self.started and not self.closing.is_set():
                self.activated()
        threading.Thread(target=go, name="reread-ended", daemon=True).start()

    def _kick_connect(self):
        try:
            from app.connect import kick
            settings = self._session_settings()
            if settings is not None:
                kick.kick(settings)
        except Exception as e:
            applog.log("connect", f"not started at the window's start: {e!r}")

    def _opening_look(self, session):
        """The window's start look (`_look_at_anki`, opening): once a window. Alpha 4 M6: a start *Restart now* made
        never opens the Anki you closed (`restarted`: its look only, the setting left as it is)."""
        if self.restarted:
            session = dict(session, connect_open_anki=False)
        self.anki_session_thread = self._look_at_anki(session, opening=True)

    # --- Q4-4, Q4-16 (K102): a session's start, and *Open Anki for me* at the window's start only ------------------ #
    def _session_settings(self):
        """The settings when the window's session look may run — Connect on (`anki_session.on`: its switch, D29's
        automation, Anki not switched off for the run) — else None."""
        try:
            from app.connect import anki_session
            settings = settings_service.thaw(self.settings.get())
            return settings if anki_session.on(settings) else None
        except Exception as e:
            applog.log("shell", f"the session's look: {e!r}")
            return None

    def _look_at_anki(self, settings, opening):
        """The window's session look (P2.3 row 2.3.6; ✅ Q4-4: "sync once when a session starts (when Anki opens, or
        when Surasura starts with Anki open)") on its own thread — it may wait up to two minutes for an Anki it started:
        `anki_session.at_window`, at the window's start (`opening`, from `start`: once a window) and at a focus at most
        once every SESSION_LOOK_EVERY (`_focus_look`), one at a time. Anki closed is recorded (the next look starts a
        session); Anki open and a session starting: its one sync. Only at the window's start, with *Open Anki for me* on
        (`connect_open_anki`, off by default, ✅ Q4-16, P2.3-1 a), may a closed Anki be started for you — never at a
        focus, a language switch or after mining (BRIEF). -> the thread, or None (one already looking, or too soon)."""
        now = time.monotonic()
        with self._session_lock:
            if self._session_running or (not opening and now - self._session_looked < self.SESSION_LOOK_EVERY):
                return None
            self._session_running, self._session_looked = True, now
        thread = threading.Thread(target=self._session, args=(settings, opening), name="anki-session", daemon=True)
        thread.start()
        return thread

    def _focus_look(self):
        """(A worker.) A focus: the session look again, at most once every SESSION_LOOK_EVERY; it never opens Anki —
        nor looks at all while the setup wizard is up (review F-1: the wizard's close makes the window's look)."""
        if self.setup_open.is_set() or phase_service.ANKI in self.paused:     # (Kantan-G: Anki's circle paused)
            return
        settings = self._session_settings()
        with self._quit_lock:                         # Kantan-G: the start's look a pause held — now, once (B-10's way)
            held, self._look_after_pause = self._look_after_pause, False
            if held and settings is not None:
                if self.restarted:
                    settings = dict(settings, connect_open_anki=False)
                thread = self._look_at_anki(settings, opening=True)
                if thread is None:                    # another look still under way: the next focus runs it
                    self._look_after_pause = True
                else:
                    self.anki_session_thread = thread
                return
        if held and self._sync_owed:                  # Connect switched off meanwhile: the start's sync goes alone
            self._sync_owed = False
            self.automation.session_began(True)
            return
        if settings is not None:
            self._look_at_anki(settings, opening=False)

    def _session_job(self, opening):
        """IK-6 (alpha 3 intent keeper): the window's start look listed in the registry while it runs (it may start
        Anki and wait up to two minutes for it), on the Anki circle — a focus's quick look is none (it would flicker
        each minute). No Cancel: the quit ends it (`closing`), so the quit never waits for it. -> the job, or None."""
        if not opening:
            return None
        try:
            return self.registry.record(SESSION_JOB, strings.SESSION_JOB_LABEL, on_quit="detach")
        except Exception as e:
            applog.log("shell", f"the session look's job: {e!r}")
            return None

    def _session(self, settings, opening):
        """(Its own thread.) The look (`at_window`), its line to the bar (`anki_session.told`, the 2.x dashboard's
        words), then the known-words sync — at the window's start the one start sync, forced, after the session's sync
        whatever it found (`Automation.started(session=True)` armed none, IK-2); at a focus with Anki open, forced only
        when the session's sync brought your phone's reviews in — and, synced (or at the window's start, whatever the
        look found: Haya-CL), Connect kicked to see what waits, on the settings as they are now (IK-5; the Tk
        `_connect_session`'s order). A quit ends the wait for the Anki it
        started at its next look, never starts Anki or a sync after it (`cancel`), and nothing follows it."""
        job = self._session_job(opening)
        try:
            if self.closing.is_set():
                return
            from app.connect import anki_session
            look, done = self.anki_look or anki_session.at_window, None
            try:
                done = look(settings, opening=opening, say=self._say, sleep=self.closing.wait,     # a quit ends its wait
                            clock=lambda: float("inf") if self.closing.is_set() else time.time(), cancel=self.closing)
            except Exception as e:
                applog.log("shell", f"Connect's session look: {e!r}")
            if self.closing.is_set():
                return
            self._say(anki_session.told(done))
            sync = (done or {}).get("sync")
            if opening:     # the start's one forced sync — at its own pace when the start already made it (F-2)
                owed, self._sync_owed = self._sync_owed, False
                self.automation.session_began(owed)
            elif (done or {}).get("anki") == "open":
                self.automation.session_began(sync == "synced")
            if sync == "synced" or opening:
                # Haya-CL: at the window's start always — a Connect that ended with no window open (its waits kept in
                # the ledger: the cap, Anki closed, you reviewing) is started again whatever this look found; it
                # waits out its looks while this window is open. At a focus, only after a sync, as before
                now = self._session_settings()
                if now is not None:
                    from app.connect import kick
                    kick.kick(now)
        except Exception as e:
            applog.log("connect", f"after the session's look: {e!r}")
        finally:
            if job is not None:
                job.finish(ok=True)
            with self._session_lock:
                self._session_running = False

    def _say(self, line):
        say = self.say
        if line and say is not None:
            try:
                say(line)
            except Exception as e:
                applog.log("shell", f"a line for the bar: {e!r}")

    def _hold_while_setup(self):
        """The automatic Generate and the journey keeper hold while the setup wizard is up (`setup_open`)."""
        held = self.setup_open.is_set
        if hasattr(self.automation, "held"):
            self.automation.held = held
        if self.replan is not None and hasattr(self.replan, "held"):
            self.replan.held = held

    def setup_ended(self):
        """(A worker.) The setup wizard closed: what it held is asked again, as at a focus — first the start's look it
        held (B-10), once, on the settings the wizard wrote: Connect switched off there, no look, and the start's
        known-words sync it was waiting for goes now."""
        with self._quit_lock:                         # review F-4: never between `start`'s look and its hold
            self.setup_open.clear()
            held, self._look_after_setup = self._look_after_setup, False
            if held and self.started and not self.closing.is_set():
                session = self._session_settings()
                if session is not None:               # (under the lock: a resume never splits its pause check)
                    self._opening_look_unless_paused(session)
                    held = False
        if held and self.started and not self.closing.is_set() and self._sync_owed:
            self._sync_owed = False
            self.automation.session_began(True)
        self.activated()

    def activated(self):
        """(A worker.) The window came back into focus: the journey, the sync, 順, a waiting Generate, the indexer —
        nothing once the quit began (E20: the window may still be up while an Anki write ends)."""
        if self.started and not self.closing.is_set():
            self.automation.activated()
            self._focus_look()                        # Q4-4: a session's start seen at a focus too (never opens Anki)
            self.chores.activated()
            if self.replan is not None:
                self.replan.activated()               # the catch-up and the start's journey look (an outside placement)
                refresh = getattr(self.status, "refresh_soon", None)
                if refresh is not None:
                    refresh("journey")                # the dot, which that look may have found owed

    def ask_language(self, language):
        """(The window's thread, before it hands `language_changed` to a worker.) W3.2 P0 (AD0-4 / IK0-7): the language
        asked for last — two quick switches run on two workers in either order, and each follows the last one asked,
        never its own (ja → zh → ja ends on ja)."""
        self._asked = language or "ja"

    def language_changed(self, language):
        """(A worker.) Another language is open (D31: nothing assumes one) — the language the window asked for last
        (`ask_language`), else `language`. A step that fails is logged and the next runs: the library always follows
        (W3.2 P0, AD0-12). -> `_switch_library`'s answer."""
        self.language = self._asked or language or "ja"
        steps = [("the Generate failure", self._forget_failure)]
        if self.started and not self.closing.is_set():
            steps += [("automation", lambda: self.automation.language_changed(self.language)),
                      ("chores", lambda: self.chores.language_changed(self.language))]
        if self.replan is not None and not self.closing.is_set():
            steps.append(("the re-order host", self._replan_language))
        for name, step in steps:
            try:
                step()
            except Exception as e:
                applog.log("shell", f"{name} at the language switch: {e!r}")
        switched = self._switch_library(self.language)    # W3.2 P0: the window's library follows (the replan first)
        if switched == (None, None):
            self._numbers_moved(None)                     # STATS-WAITS: no counts to come: Stats waits no more
        return switched

    def _forget_failure(self):
        forget = getattr(self.controller, "forget_failure", None)
        if forget is not None:
            forget()                                      # the last language's Generate failure leaves the bar

    def _replan_language(self):
        self.replan.language_changed(self.language)       # the old keeper closed, the old host stopped, new ones
        self._provide_lines(self.language)
        refresh = getattr(self.status, "refresh_soon", None)
        if refresh is not None:
            # the new language's dot and line at once; and Connect's (P4.1 WF, review B1: the language's feed is kept
            # across switches, so one whose last look found Connect off ticks again only once it is asked by name)
            refresh("journey", "replan", "connect")

    def generate(self):
        """(A worker.) The header's Generate: the newest settings written first (the analyzer reads settings.json), the
        language's folders and word lists set up (the Tk `run_analyzer`'s `ensure_data_setup`, IK-21), the Anki backlog
        read beside it, then the controller's run — the user's, which an automatic one makes way for. Nothing once the
        quit began (E20)."""
        if self.closing.is_set():
            return None
        try:
            self.settings.flush(10.0)
        except Exception as e:
            applog.log("shell", f"settings before Generate: {e}")
        try:
            path_utils.ensure_data_setup(self.language)
        except Exception as e:
            applog.log("shell", f"folders before Generate: {e}")
        self.automation.before_generate()
        return self.controller.request(self.language, settings=settings_service.thaw(self.settings.get()))

    @staticmethod
    def open_guide():
        """(A worker.) ?: the online guide in the browser (IK-24; the Tk dashboard's Help › Tutorial opens the same)."""
        import webbrowser
        webbrowser.open(path_utils.GUIDE_URL)

    @staticmethod
    def level_moved(keys):
        """Whether a settings write of `keys` can move the level chip (`automation.moves_level`, IK-28)."""
        from app.services import automation as automation_module
        return automation_module.moves_level(keys)

    def journey_exists(self):
        """(A worker.) Whether a journey (the report) is on disk to open: `static_html_generator.OUTPUT_FILE`, named
        without importing the generator (its pandas → numpy cost ~0.6 s and OpenBLAS's buffers, a few hundred MB, at
        every start; the start-light fix)."""
        return os.path.exists(os.path.join(path_utils.get_user_file("results"), JOURNEY_FILE))

    def open_journey(self, file=None, item=None):
        """(A worker.) *Your journey ↗*: the report (`open_report`), drawn again first when only a setting it shows
        changed (`draw_journey`); `file` (the report's name for an episode's file; `item` its library item id, which tells
        two shows' 第01集 apart: E-NAMES): opened on it — or, when the journey
        doesn't list it yet (added since the last Generate), where it opens by itself, -> `JOURNEY_LACKS` (JO-1: the
        window says so); drawn before a Journey setting changed while a Generate is due, -> `JOURNEY_OLD_LOOK` (the
        window says its new look comes with that Generate). -> False with none."""
        from app import static_html_generator as generator
        later = self.draw_journey()
        if self.closing.is_set():
            return None                                  # the window is going: no browser opened behind it
        held = file is None or generator.report_holds(file, item)
        opened = generator.open_report(app_mode=bool(self.settings.get().get("open_app_mode")),
                                       file=file if held else None, item=item if held else None)
        if opened and not held:
            return JOURNEY_LACKS
        return JOURNEY_OLD_LOOK if opened and later else opened

    def draw_journey(self, wait=JOURNEY_DRAW_WAIT):
        """(A worker.) a6 #5: the journey drawn again before it opens when the report isn't current but its analysis
        is — a setting only the report reads changed (the theme, a Journey switch). A Generate already in flight (the
        keeper's re-render, the user's) is waited for first; then, still stale, the user's own Generate, which
        re-renders and re-analyses nothing (seconds) — asked once — until no Generate runs or waits. Never longer than
        `wait`, and never past the quit. A journey whose analysis is stale too is opened as it is: a full Generate is
        the user's to ask (the Generate button's mark says so) -> True then (its new look waits for that Generate); with
        the duties not made yet (the first moments) it opens as it is too, -> None.

        A2 (Sonic 2026-11-06): it never waits for a background Generate (`journey_brought`): one bringing the journey
        in opens it at once as it is (the ● dot says its sentences are catching up) -> None. F7: after a plain move the
        journey is redrawn from the plan in seconds — asked for now (`journey_brought`'s ask), and waited for like the
        keeper's re-render (`_redraw_coming`, then the run in flight)."""
        from app.services import generate as generate_module
        busy = (generate_module.QUEUED, generate_module.RUNNING, generate_module.CANCELLING)
        deadline = time.monotonic() + wait
        asked = False
        while not self.closing.is_set() and self.controller is not None and time.monotonic() < deadline:
            if self.journey_brought("journey"):
                return None
            if _redraw_coming(self) or self.controller.state().state in busy:
                self.closing.wait(0.1)                   # a run in flight or waiting: its end, then look again
                continue
            try:
                from app import analyzer, run_args
                args = run_args.analyzer_args(settings_service.thaw(self.settings.get()), self.language)
                if analyzer.report_is_current(args, self.language):
                    return
                if analyzer.journey_is_current(args, self.language) is not True:
                    return True
            except Exception as e:
                applog.log("shell", f"journey before opening: {e}")
                return
            if asked or self.generate() is None:         # asked once: a run that ended and left it stale opens as is
                return
            asked = True

    def journey_brought(self, reason):
        """(Any thread; returns at once.) Whether the journey is being brought in by itself (A + A2): a catch-up owed
        only to moves — asked for now, for `reason` (`Replan.journey_wanted`) — or a background Generate in flight that
        brings it (`Replan.journey_background`). The one rule a reader of the journey asks: *Journey ↗* then opens at
        once (`draw_journey`), an export waits for it (`journey_for_reading`). False before the duties are made."""
        replan = self.replan
        if replan is None:
            return False
        try:
            return bool(replan.journey_wanted(reason) or replan.journey_background())
        except Exception as e:
            applog.log("shell", f"the journey's catch-up: {e}")
            return False

    def journey_for_reading(self, reason, wait=JOURNEY_READ_WAIT):
        """(A worker.) A reader of the journey's lists that has no ● of its own (an export: the file it writes is the
        lists as they are): a catch-up owed to moves asked for now (`journey_brought`), then waited for while one is
        owed or any Generate runs or waits (the user's too: the lists it writes are the order's) — until it has landed,
        never longer than `wait` (a 20,000-file library's Generate takes minutes on a laptop), never past the quit.
        Nothing owed, nothing in flight: at once."""
        from app.services import generate as generate_module
        self.journey_brought(reason)
        busy = (generate_module.QUEUED, generate_module.RUNNING, generate_module.CANCELLING)
        deadline = time.monotonic() + wait
        while not self.closing.is_set() and time.monotonic() < deadline:
            replan, controller = self.replan, self.controller
            if replan is None or controller is None:
                return
            if not replan.journey_catching_up() and controller.state().state not in busy:
                return
            self.closing.wait(0.1)

    def level(self):
        """(A worker.) The level chip's (band, automatic, its list's words) (`automation.level`, Kantan-B1), then what
        picks the words and its number (`automation.choice`, WL-4: the language's own choice)."""
        from app.services import automation as automation_module
        settings = settings_service.thaw(self.settings.get())
        return (tuple(automation_module.level(settings, self.language, words=True))
                + automation_module.choice(settings, self.language))

    def _close_duties(self):
        """The duties' close but the store's trigger (`_close_store`): their timers and workers, Koe, Connect's
        `at_close` — then the re-order host's finish (row 7: its close was sent at the quit's start; `busy()` waited
        for until `REPLAN_MARGIN` before this thread's cap, then `stop()`: the helper finishes a write in hand by
        itself)."""
        began = time.monotonic()
        for name in ("automation", "chores"):
            duty = getattr(self, name)
            if duty is None or (name == "chores" and not self.started):
                continue                  # (the chores' close stops Koe and tells Connect: only once started)
            try:
                if name == "chores":
                    duty.close(store=False)
                else:
                    duty.close()
            except Exception as e:
                applog.log("shell", f"{name} at quit: {e}")
        if self.replan is not None:
            try:
                if not self.replan.finish(began + QUIT_CLOSE_WAIT - REPLAN_MARGIN):
                    applog.log("shell", "the re-order in Anki still ran at quit: its helper finishes it")
            except Exception as e:
                applog.log("shell", f"the re-order host at quit: {e}")

    def _close_store(self):
        try:
            self.chores.close_store()
        except Exception as e:
            applog.log("shell", f"the store's close at quit: {e}")

    # --- E20: the quit begins (the window may stay up while an Anki write ends) --------------------------------- #
    def begin_quit(self):
        """(A worker; the window's close while an Anki write runs, E20.) At once, nothing waited for: nothing new
        starts (`_stop_starting`), Generate and every `cancel` job are cancelled, a `wait` job not started yet is
        dropped, `detach` ones (Connect, the sync) go on. A running `wait` job (an Anki write finishing its batch,
        Generate writing your list) ends first: the window closes when it ends or at `QUIT_FINISH_WAIT`, and
        `shutdown` waits only what is left of that. -> False when the quit began already."""
        if not self._stop_starting():
            return False
        try:
            self.registry.quit(0.0, wait_timeout=0.0)
        except Exception as e:
            applog.log("shell", f"jobs at quit: {e}")
        return True

    def _stop_starting(self):
        """Once: `closing` set (a Generate waiting for `results` starts nothing), every gated job held from now on
        (the registry's gate), an update under way cancelled first — before the registry's quit (U.md): the jobs it
        held are dropped, not started — and the chores' timers taken back. -> False when it was done already."""
        with self._quit_lock:                 # (a worker's or the last call: never the window's thread)
            if self._quit_began is not None:
                return False
            self._quit_began = time.monotonic()
            self.closing.set()
            if not self._held:                    # (row 35's sheet held them already)
                self.registry.gate(self._closing_gate)
            if self.updates is not None:
                try:
                    self.updates.quit()
                except Exception as e:
                    applog.log("shell", f"update at quit: {e}")
            if self.gentle is not None:
                self.gentle.close()               # Haya-LD: its watcher ends (the closing gate holds every job now)
            if self.chores is not None:
                try:
                    self.chores.halt()            # its start-up timers taken back: nothing spawned for a closing one
                except Exception as e:
                    applog.log("shell", f"chores at quit: {e}")
            if self.replan is not None:
                try:
                    self.replan.closing()         # the keeper closed; the host's close sent (a pending settle runs now)
                except Exception as e:
                    applog.log("shell", f"the re-order host at quit: {e}")
        return True

    def hold_starting(self):
        """(Row 35: the close's sheet asks; every answer quits.) Once: every gated job held from now on (the registry's
        gate, the quit's own reason) and the chores' timers taken back — nothing is spawned that *Stop and quit* would
        miss. Not the quit's start (`_stop_starting`: E20's wait still counts from the answer). Returns at once."""
        with self._quit_lock:
            if self._held or self._quit_began is not None:
                return
            self._held = True
        self.registry.gate(self._closing_gate)
        if self.chores is not None:
            self.chores.halt()

    @staticmethod
    def _closing_gate(_kind):
        return strings.QUIT_HELD

    # --- Mado-PZ: a circle paused with one click at the bar's bottom left ------------------------------------------ #
    def _pause_gate(self, kind):
        """The registry's gate for automatic jobs: one of a paused circle's kinds waits (a flag read, under its lock)."""
        return strings.PAUSED_HELD if phase_service.KINDS.get(kind) in self.paused else None

    def set_paused(self, circles):
        """(The window's thread: its press, one at a time; returns at once.) The circles paused now: kept in settings.json (one queued write) and held at
        the registry's gate from this call — nothing new of theirs starts by itself; a resumed one's waiting jobs start
        once `resumed` runs. -> the circles resumed by this call."""
        circles = frozenset(circles)
        before, self.paused = self.paused, circles
        if circles != before:          # (C7: an old file's D29 off read as all five paused — a resume clears it too,
            from app import settings_manager    # and Connect's watermarks move as the retired row's on did: nothing
            now = self.settings.get()           # that came while it was off is mined, `resume.turned_on`)
            changes = settings_manager.pause_writes(now, circles)
            if "logic.automation" in changes:
                from app.qt import settings_store
                settings_store.resume_connect(now, changes)
            self.settings.set(changes)
        return before - circles

    def resumed(self, circles):
        """(A worker.) `circles` resumed: the change written first (Connect reads the file), then what waited at the
        gate started, hato's drops New arrivals kept placed by their rules (Kantan-G), Connect kicked when a circle
        that holds a step of its own resumed (`CONNECT_HELD_BY`), and the focus's look — the journey, the sync, 順, a
        waiting Generate, the indexer, and the start's look at Anki its pause held — asked as a return to the window
        asks it. Nothing once the quit began."""
        if not circles or self.closing.is_set():
            return
        if not self.settings.flush(5):              # (Connect would read the pause still: its next kick starts it)
            applog.log("shell", "a resume's settings weren't written in 5 s")
        self.registry.reschedule()
        if phase_service.ARRIVALS in circles:         # Kantan-G: hato's drops the pause kept waiting, placed by rule
            try:
                from app.connect import rules
                rules.place_held(settings_service.thaw(self.settings.get()))
            except Exception as e:
                applog.log("connect", f"hato's waiting drops after the resume: {e!r}")
        if circles & CONNECT_HELD_BY:                 # Kantan-G: Connect's own Generate, re-order, Backfill and syncs
            try:                                      # wait on ス / 順 / Anki too: its jobs go on from their step
                from app.connect import kick
                kick.kick(settings_service.thaw(self.settings.get()))
            except Exception as e:
                applog.log("connect", f"not started after its resume: {e!r}")
        self.activated()                              # (Anki resumed: the focus's look runs the start's look it held)

    def replan_settling(self):
        """(Any thread: no lock, no wait.) A move's re-order may still be settling: the close then waits like E20's."""
        settling = getattr(self.replan, "settling", None)
        try:
            return bool(settling()) if settling is not None else False
        except Exception:
            return False

    def replan_wait(self):
        """(A worker; E20.) While the re-order host still works — the settle its close ran at once, the AnkiWeb sync —
        wait, for what is left of `QUIT_FINISH_WAIT`. -> True when it ended."""
        busy = getattr(self.replan, "busy", None)
        if busy is None:
            return True
        from app.services.replan_host import BUSY_LOOK
        deadline = time.monotonic() + self._finish_wait_left()
        try:
            while busy() and time.monotonic() < deadline:
                time.sleep(BUSY_LOOK)
            return not busy()
        except Exception as e:
            applog.log("shell", f"the re-order host at the close: {e}")
            return True

    def _finish_wait_left(self):
        """What is left of `QUIT_FINISH_WAIT` since the quit began (the window's wait counts: never the cap twice)."""
        began = self._quit_began
        return QUIT_FINISH_WAIT if began is None else max(0.0, QUIT_FINISH_WAIT - (time.monotonic() - began))
    # --- end W3.5 ------------------------------------------------------------------------------------------------ #

    # --- W3.2 P0: the library main() opens, and a language switch ----------------------------------------------- #
    def load_numbers(self):
        """(After the first frame: main connects it.) The numbers' plan read and their engine built, on their own worker
        (*% known*, *N new*): never inside the first frame."""
        load = getattr(getattr(self.writer, "numbers", None), "load", None)
        if load is not None and not self.closing.is_set():
            load()

    def _switch_library(self, language):
        """(A worker: `language_changed`.) The old language's library let go — its moves still queued written first
        (`finish_moves`: up to `QUIT_FINISH_WAIT`; what is left stays in its own journal for its next open), its
        writer's thread waited for (AD0-1: a write still in hand when that wait ran out ends within the store's lock
        wait, so a switch straight back never puts a second writer on the same journal), its numbers closed, its reader
        stopped — then `language`'s opened and its numbers loaded; the window starts the reader and the writer
        (`ShellWindow._library_switched`, from this answer: never a read of `library` / `writer` on its thread while
        another switch runs). `language`: the one asked for last (`ask_language`), else the one given. Nothing without
        `library_for`, or once the quit began (the quit waits for a switch under way: never a library opened behind
        it). -> (reader, writer) as this switch leaves them (the language open already: the same; (None, None) when
        the new one couldn't be opened), or None."""
        if self.library_for is None:
            return None
        with self._library_lock:
            language = self._asked or language
            if self.closing.is_set():
                return None
            if getattr(self.library, "language", None) == language:
                return self.library, self.writer
            writer = self.writer
            if writer is not None:
                self.finish_moves(time.monotonic() + QUIT_FINISH_WAIT)
                self._join_writer(writer)
            if self.library is not None:
                try:
                    self.library.stop()
                except Exception as e:
                    applog.log("shell", f"library reader at the language switch: {e}")
            self.library, self.writer = None, None
            if self.closing.is_set():
                return None
            try:
                reader, writer = self.library_for(language)
            except Exception as e:                    # never a crash: the window keeps its last view, said in the log
                applog.log("shell", f"the {language} library couldn't be opened: {e!r}")
                return None, None
            if self._replan_wired:
                self._follow_library(reader)
            self._wire_writer(writer)
            self.library, self.writer = reader, writer
            self.load_numbers()
            return reader, writer

    @staticmethod
    def _join_writer(writer):
        """The writer's thread, ended: `finish` joins it only until its deadline, and a write already in hand waits up
        to the store's `LOCK_TIMEOUT` for the lock before it lands or is journalled (AD0-1)."""
        thread = getattr(writer, "_thread", None)
        if thread is None:
            return
        from app.library_store import LOCK_TIMEOUT
        thread.join(LOCK_TIMEOUT + WRITER_JOIN_MARGIN)
        if thread.is_alive():
            applog.log("shell", f"the {writer.language} writer still ran {LOCK_TIMEOUT + WRITER_JOIN_MARGIN} s after "
                                f"the language switch's wait")
    # --- end W3.2 P0 ------------------------------------------------------------------------------------------------ #

    def finish_moves(self, deadline):
        """(A worker, or the last call.) W3.1a, 04 §4.5: the window's moves still queued are written before the window
        goes, until `deadline` (monotonic; *Saving your moves…* meanwhile) — what is left stays in the writer's journal for
        the next start — then the numbers' worker closed. -> True when every move landed."""
        writer = self.writer
        if writer is None:
            return True
        try:
            done = writer.finish(deadline)
        except Exception as e:
            applog.log("shell", f"the window's moves at quit: {e}")
            done = False
        close = getattr(getattr(writer, "numbers", None), "close", None)
        if close is not None:
            try:
                close()
            except Exception as e:
                applog.log("shell", f"the numbers at quit: {e}")
        return done

    def shutdown(self, timeout=2.0, release=None, install=True):
        """At quit, after the window is gone: nothing new starts and an update under way is cancelled first (nothing it
        held starts), the duties closed on a thread of their own (Koe's stop may wait; at most `QUIT_CLOSE_WAIT`),
        the library's reader stopped, jobs told (their `on_quit`: an Anki write finishes its batch within what is left
        of `QUIT_FINISH_WAIT` — E20, IK-22), pending settings written. Then `release()` — the single-instance claim: a
        new start opens its window from now on — and only then the store's close trigger, as the Tk `on_closing` runs
        it (seconds at 100k items), for at most `QUIT_STORE_WAIT`: no hung chore keeps a windowless process holding
        the claim. Last, `install`, a 🔥 preview staged meanwhile goes in (`UpdateService.install_on_close`,
        BETA-AUTO) — never when the window restarts itself (the swap would wait on the new start)."""
        self._stop_starting()
        self.hand_marks.keep()                            # MARKS-HOLD: first — no mark waits for the steps below
        began = time.monotonic()
        closer = threading.Thread(target=self._close_duties, name="duties-close", daemon=True)
        closer.start()
        with self._library_lock:                          # W3.2 P0: after a language switch under way
            if self.writer is not None:                   # W3.1a: the moves still queued, then the numbers; the reader after
                self.finish_moves(time.monotonic() + self._finish_wait_left())
            if self.library is not None:
                try:
                    self.library.stop(timeout)
                except Exception as e:
                    applog.log("shell", f"library reader at quit: {e}")
        try:
            self.registry.quit(timeout, wait_timeout=self._finish_wait_left())
        except Exception as e:
            applog.log("shell", f"jobs at quit: {e}")
        closer.join(max(0.0, began + QUIT_CLOSE_WAIT - time.monotonic()))
        if closer.is_alive():
            applog.log("shell", f"the duties' close still runs after {QUIT_CLOSE_WAIT} s: quitting without it")
        try:
            if not self.settings.flush(timeout):           # a held settings lock: the change is lost, so say so
                applog.log("shell", f"settings at quit: not written within {timeout} s (pending: "
                                    f"{self.settings.pending()})")
        except Exception as e:
            applog.log("shell", f"settings at quit: {e}")
        self.hand_marks.close()                           # what hasn't landed by now is the next start's to write
        if release is not None:
            try:
                release()
            except Exception as e:
                applog.log("shell", f"the window's claim at quit: {e}")
        if self.chores is not None and self.started:
            store = threading.Thread(target=self._close_store, name="store-close", daemon=True)
            store.start()
            store.join(QUIT_STORE_WAIT)
            if store.is_alive():
                applog.log("shell", f"the store's close still runs after {QUIT_STORE_WAIT} s: quitting without it "
                                    f"(the store stays the truth; its copy is written at the next trigger)")
        if install and self.updates is not None:          # BETA-AUTO: a 🔥 preview staged meanwhile goes in now
            try:                                          # (anything short of it waits for the next close)
                self.updates.install_on_close()
            except Exception as e:
                applog.log("shell", f"the 🔥 install at quit: {e}")
        if install:                                       # CLOSED-1: never on a restart (the new window reads them);
            from app.services import chores               # a window closed before its duties began hands over too
            chores.hand_over(self.settings, getattr(self.chores, "left", ()))


def _junban_here():
    """Whether the Junban module is installed (a file look: a worker's call) — 順's circle has settings only then."""
    from app.qt import settings_catalog
    return "modules.junban" in settings_catalog.installed_modules()


def journey_file(episode):
    """The journey's name for an episode's file (`path_utils.report_name`, as the report names it), or None (no
    episode, or one with no file)."""
    return path_utils.report_name(getattr(episode, "rel_path", None)) or None


# --- window_state.json (02 §2.1) ---------------------------------------------------------------------------------- #
def state_path():
    return os.path.join(path_utils.get_local_data_path(), STATE_FILE)


def read_state(path):
    """The saved state, or {} when it's missing, unreadable or not ours."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("version") == STATE_VERSION else {}


def write_state(path, data):
    """Atomically (a crash mid-write leaves the old file, never half of one)."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())                            # on disk before it replaces the old one
    os.replace(tmp, path)


CAPTION = 32          # logical px above the client area Windows draws its title bar in: kept on screen to grab


def valid_geometry(geo):
    """A saved [x, y, w, h] as a QRect, or None when it isn't four sane integers (a hand-edited or damaged file: an
    out-of-range number once stopped the window from ever opening, review A5)."""
    if not (isinstance(geo, list) and len(geo) == 4 and all(type(v) is int for v in geo)):
        return None
    x, y, w, h = geo
    if abs(x) > 1_000_000 or abs(y) > 1_000_000 or not (1 <= w <= 100_000) or not (1 <= h <= 100_000):
        return None
    return QRect(x, y, w, h)


def fit_on_screens(rect, screens, default=DEFAULT_SIZE):
    """`rect` (a saved QRect, the client area) put where it can be used: on the screen most of its title strip is on
    — no larger than that screen, moved inside it, its title bar on it; with no title strip on any screen, the
    default size (never larger than the first screen) centred on the first screen."""
    strip = QRect(rect.left(), rect.top() - CAPTION, rect.width(), CAPTION)
    best, seen_w = None, 0
    for s in screens:
        seen = strip.intersected(s)
        if seen.width() >= 200 and seen.height() >= CAPTION // 2 and seen.width() > seen_w:
            best, seen_w = s, seen.width()
    if best is None:
        first = screens[0] if screens else QRect(0, 0, *default)
        w, h = min(default[0], first.width()), min(default[1], first.height() - CAPTION)
        # inside the screen to the pixel, its title strip too (Fresh-U row 21: `center()` is half a pixel short, so a
        # window as wide as the screen began at x -1, on the screen beside it)
        return QRect(first.left() + (first.width() - w) // 2, first.top() + CAPTION + (first.height() - CAPTION - h) // 2,
                     w, h)
    w, h = min(rect.width(), best.width()), min(rect.height(), best.height() - CAPTION)
    x = max(best.left(), min(rect.left(), best.right() - w + 1))
    y = max(best.top() + CAPTION, min(rect.top(), best.bottom() - h + 1))
    return QRect(x, y, w, h)


# --- small parts ---------------------------------------------------------------------------------------------------- #
def preview_number(version=None):
    """A preview's own number, after its red gem in the header (`3.0.29.1` -> "1": `<published>.<n>`, BETA-CHANNEL),
    else "" (a release, a beta, a source checkout's odd version)."""
    if version is None:
        from app import __version__ as version
    parts = str(version).split(".")
    return parts[3] if len(parts) == 4 and all(p.isdigit() for p in parts) else ""


class Wordmark(QWidget):
    """*Surasura*, the second half in the iris (painted: a stylesheet has no gradient text)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(strings.WORDMARK_NAME)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def _font(self):
        f = self.font()
        px, weight = theme.font("wordmark", style.current()[1])
        f.setPointSizeF(px * style.PT_PER_PX)
        f.setWeight(weight)
        return f

    def sizeHint(self):
        """As wide as the name, as tall as the mock's line (`line-height: 1.05`, not the font's own ~1.33: V-4)."""
        fm = QFontMetrics(self._font())
        px, _weight = theme.font("wordmark", style.current()[1])
        return QSize(fm.horizontalAdvance("".join(strings.WORDMARK)) + 2, math.ceil(px * 1.05))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.setFont(self._font())
        fm = p.fontMetrics()
        first, second = strings.WORDMARK
        base = (self.height() + fm.ascent() - fm.descent()) / 2
        p.setPen(style.qcolor(style.colours()["ink"]))
        p.drawText(QPointF(0, base), first)
        x = fm.horizontalAdvance(first)
        w = fm.horizontalAdvance(second)
        grad = QLinearGradient(QPointF(x, 0), QPointF(x + w, 0))
        for pos, colour in theme.IRIS.get(style.current()[0], theme.IRIS[theme.DEFAULT_THEME]):
            grad.setColorAt(pos, style.qcolor(colour))
        pen = p.pen()
        pen.setBrush(grad)
        p.setPen(pen)
        p.drawText(QPointF(x, base), second)
        p.end()


class Mark(QWidget):
    """The mark, 34 px, painted from the icon at the device-pixel ratio of the screen it is on now (a pixmap scaled
    once blurs when the window moves to a sharper monitor). Hidden when the icon isn't there."""

    SIDE = 34

    def __init__(self, icon_path, parent=None):
        super().__init__(parent)
        self.setObjectName("mark")
        self.setAccessibleName(strings.WORDMARK_NAME)
        self.setFixedSize(self.SIDE, self.SIDE)
        self._icon = QIcon(icon_path) if os.path.exists(icon_path) else None
        self.setVisible(self._icon is not None)

    def paintEvent(self, _event):
        if self._icon is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        dpr = self.devicePixelRatioF() or 1.0
        pix = self._icon.pixmap(QSize(self.SIDE, self.SIDE), dpr)
        p.drawPixmap(self.rect(), pix)
        p.end()


class ElidingLabel(QLabel):
    """One line, cut with … to the room it has (never wrapped, never pushing the layout); the whole text in its
    accessible description."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setTextFormat(Qt.TextFormat.PlainText)

    def set_full(self, text):
        self._full = text or ""
        self.setAccessibleDescription(self._full)
        self._fit()

    def full(self):
        return self._full

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        """(Report a problem's picture mode fits it again with the whole line scrubbed: `scrub.shown`.)"""
        shown = self.fontMetrics().elidedText(scrub.shown(self._full), Qt.TextElideMode.ElideRight, max(0, self.width()))
        if shown != self.text():
            self.setText(shown)

    shown_fit = _fit                # (Report a problem's picture mode: `report.PictureMode`)


class SubLine(QLabel):
    """The header's sub-line (the language · N in Current · M files), inside a holder of its own (`holder`, the item
    in the header's layout, with no layout of its own): Qt asks a label's parent to lay out again at each new text, so
    Goal's count at each move laid the header, the central widget and the window out again (6 ms at 20,000 files) and
    repainted it whole. The holder takes the label's size; new words at the same size ask the header nothing — a new
    size (a digit more, the text size, the look) asks it once.

    In a header without the room it drops whole parts from its end, never a part of a word (`HeaderFit`); `text()` is
    the whole line, `shown()` what is drawn, and the hover and screen readers have the whole line."""

    PART = " · "

    def __init__(self, parent):
        self._full, self.dropped = "", 0                  # the whole line; how many parts of it are left out
        self.holder = _LineHolder(parent)
        super().__init__(self.holder)
        self.holder.line = self

    def text(self):
        return self._full

    def shown(self):
        return super().text()

    def setText(self, text):
        if text == self._full:
            return
        before = self.sizeHint(), self.widths()
        self._full = text
        self._say()
        if (self.sizeHint(), self.widths()) != before:
            self.holder.updateGeometry()

    def widths(self):
        """The line's width whole, then with one part fewer each time, down to its first part."""
        parts, fm = self._full.split(self.PART), self.fontMetrics()
        return [fm.horizontalAdvance(self.PART.join(parts[:n])) + 1 for n in range(len(parts), 0, -1)]

    def drop(self, parts):
        if parts != self.dropped:
            self.dropped = parts
            self._say()
            self.holder.updateGeometry()

    def _say(self):
        parts = self._full.split(self.PART)
        super().setText(self.PART.join(parts[:max(1, len(parts) - self.dropped)]))
        whole = self._full if self.dropped else ""
        self.setToolTip(whole)
        self.setAccessibleName(whole)                     # ("": its text)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.holder.updateGeometry()


class _LineHolder(QWidget):
    """`SubLine`'s place in the header: its line's size, the line laid over it whole."""

    def __init__(self, parent):
        super().__init__(parent)
        self.line = None

    def sizeHint(self):
        return self.line.sizeHint() if self.line is not None else super().sizeHint()

    def minimumSizeHint(self):
        return self.line.minimumSizeHint() if self.line is not None else super().minimumSizeHint()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.line is not None:
            self.line.setGeometry(self.rect())


class HeaderFit(QObject):
    """The header in a window without room for all of it (New arrivals beside a long level, a large text size, 1000
    px): Qt cut the line under the name in the middle of a word and laid New arrivals over the search box. What gives
    way, in this order: the search box, to where its words still read; the last part of the line under the name; New
    arrivals' small covers; the line's other parts, whole, its first kept; the search box again, to its least. Looked
    at when the header is laid out, at nothing else."""

    def __init__(self, header, names, line, search):
        super().__init__(header)
        self.header, self.names, self.line, self.search = header, names, line, search
        self.arrivals = None                              # New arrivals (with a library)
        header.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):       # (Qt's layout has had it already)
            self.fit()
        return False

    def fit(self):
        search, inset = self.search, self.arrivals
        if search.isHidden():
            return
        row, now = self.header.layout(), self.names.sizeHint().width()
        room = self.header.width() - (row.sizeHint().width() - now - search.width())     # for the names and the search
        covers = inset.covers_room() if inset is not None and not inset.isHidden() else 0
        if covers and inset.bare:
            room -= covers                                # (as if they showed)
        beside = self.names.itemAt(0).sizeHint().width()                                 # the name (its gem)
        lines = [max(beside, w) for w in self.line.widths()]
        last = len(lines) - 1
        ways = [(0, False), (min(1, last), False)] + [(n, True) for n in range(min(1, last), last + 1)]
        full, reads, least = search.widths()
        left = {way: room + (covers if way[1] else 0) - lines[way[0]] for way in ways}   # ... for the search alone
        parts, bare = way = next((w for w in ways if left[w] >= reads), ways[-1])
        self.line.drop(parts)
        if covers:
            inset.set_bare(bare)
        search.give(max(least, min(full, left[way])))
        row.activate()                                    # at once (nothing to do when nothing moved): no cut frame


class TabButton(QToolButton):
    """A tab: its name, then its count drawn as a count — Finished's small and faint, Needs you's on a heads-up badge
    (G2.3 R4, R5; mock `.tab .n`, `.badge.warn`) — so the number never reads as part of the word. The stylesheet draws
    the ground and the underline; the name and the count are painted here. `text()` stays the whole line, for screen
    readers."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.name, self.count, self.badge = "", 0, False
        self.drop_lit = False                             # G3.2: a drag's hand over it (a drag swallows hover)

    def set_drop_lit(self, on):
        """Lit as on a hover while a drag's drop would land on it (`DragController._follow`; `underMouse` never reads
        a running drag's hand)."""
        if on != self.drop_lit:
            self.drop_lit = on
            self.update()

    def set_name(self, name, count=0, badge=False):
        self.name, self.count, self.badge = name, count, badge
        self.setText(strings.TAB_COUNT.format(name=name, count=count) if count else name)
        self.updateGeometry()
        self.update()

    def _pads(self):
        f = theme.text_factor(style.current()[1])
        return 10, 14, 9, f        # the stylesheet's padding (`QToolButton#tab`): the mock's, whatever the text size (V-4)

    def _count_font(self):
        font = self.font()
        px, weight = theme.font("needs-stone" if self.badge else "tab-count", style.current()[1])   # W3.2 Q5
        font.setPointSizeF(px * style.PT_PER_PX)
        font.setWeight(weight)
        return font

    def _count_w(self):
        if not self.count:
            return 0
        _t, _side, _b, f = self._pads()
        if self.badge:                                    # --- W3.2 Q5: Needs you's cracked amber stone
            from app.qt import needs as needs_ui
            return needs_ui.stone_size(f)
        w = QFontMetrics(self._count_font()).horizontalAdvance(str(self.count))
        return round(max(18 * f, w + 10)) if self.badge else w

    def sizeHint(self):
        top, side, bottom, f = self._pads()
        fm = QFontMetrics(self.font())
        w = side + fm.horizontalAdvance(self.name) + side + ((round(7 * f) + self._count_w()) if self.count else 0)
        return QSize(w, top + fm.height() + bottom + 2)

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        from PyQt6.QtWidgets import QStyle, QStyleOptionToolButton, QStylePainter
        opt = QStyleOptionToolButton()
        self.initStyleOption(opt)
        opt.text = ""
        p = QStylePainter(self)
        p.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, opt)
        top, side, bottom, f = self._pads()
        c = style.colours()
        lit = self.isChecked() or self.underMouse() or self.hasFocus() or self.drop_lit
        fm = QFontMetricsF(self.font())
        mid = (top + self.height() - bottom - 2) / 2
        dpr = self.devicePixelRatioF()
        base = round((mid + (fm.ascent() - fm.descent()) / 2) * dpr) / dpr     # baselines on whole device pixels
        p.setFont(self.font())
        p.setPen(style.qcolor(c["ink" if lit else "ink-dim"]))
        p.drawText(QPointF(side, base), self.name)
        if self.count:
            # The count is centred on the name's midline — half its capital height above its baseline — not on the
            # tab's box: digits are capital-high, so a box-centred count or badge sat taller than the word (G2.3 note,
            # 2026-10-09). The badge's figures are placed the same way, never by the badge box's own centre.
            line = base - fm.capHeight() / 2
            x = side + fm.horizontalAdvance(self.name) + round(7 * f)
            font = self._count_font()
            cm = QFontMetricsF(font)
            text = str(self.count)
            figures = round((line + cm.capHeight() / 2) * dpr) / dpr
            p.setFont(font)
            if self.badge:                                # --- W3.2 Q5: the cracked amber stone, its number on it
                from app.qt import needs as needs_ui
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                needs_ui.paint_stone(p, x, line, self._count_w(), self.count, font)
            else:
                p.setPen(style.qcolor(c["ink-faint"]))
                p.drawText(QPointF(x, figures), text)
        p.end()


def _repolish(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


# --- Esc and Back (✅ G1.2-2) ---------------------------------------------------------------------------------------- #
class EscapeRouter(QObject):
    """App-wide: Esc and the mouse's Back button close every open overlay of the window they happen in, at once; with
    none open, they close that window if it's a secondary one; the main window is never closed. Forward does nothing.
    A menu (a popup) closes itself on Esc; Back closes it too."""

    TYPES = frozenset({QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress})       # every event `eventFilter` reads

    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self.main = main_window
        self.overlays = []

    def register(self, overlay):
        if overlay not in self.overlays:
            self.overlays.append(overlay)
            overlay.destroyed.connect(lambda *_a, o=overlay: self._forget(o))

    def _forget(self, overlay):
        overlays = getattr(self, "overlays", None)      # the router may go first (its dict cleared by the collector)
        if overlays is not None:
            self.overlays = [o for o in overlays if o is not overlay]

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            return self.escape(obj, back=False)
        if et == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.BackButton:
                return self.escape(obj, back=True)
            if event.button() == Qt.MouseButton.ForwardButton:
                return True                               # does nothing, and nothing else sees it
        return False

    def escape(self, obj, back=False):
        """-> True when the press was used (and goes no further)."""
        win = obj.window() if isinstance(obj, QWidget) else QApplication.activeWindow()
        if win is None:
            return False
        if win.windowType() == Qt.WindowType.Popup:
            if back:
                win.close()
                return True
            return False                                  # a menu closes itself on Esc
        open_now = [o for o in self.overlays if (o.isVisible() or motion.opening_of(o) is not None)
                    and o.window() is win]                # an overlay still opening is open (M2.1 review A3)
        if open_now:
            for overlay in open_now:
                overlay.close()
            return True
        if win is self.main:
            return back                                   # never the main window: Esc goes on to the focused widget
        if isinstance(win, QDialog):
            win.reject()
        else:
            win.close()
        return True


SETTINGS_WARM_MS = 3            # a turn's share of Settings' icons drawn ahead (`ShellWindow._warm_icons`), at most


def _import_settings():
    """(A worker, once the window has booted.) What Settings' first open imports — the page, the packages that fill
    its slots (`settings_attaches`) — and what its rows read first (`settings_page._warm`), done ahead. No Qt enum is
    made here: `test_settings_open` imports them on a thread of a fresh process and fails on one."""
    from app.qt import settings_page
    settings_attaches()
    if not settings_page._WARMED:
        settings_page._warm()
        settings_page._warmed()


def _choice_keys():
    """The keys `automation.choice` reads (WL-4): a write of one reads the chip and the menu again."""
    from app.services.automation import CHOICE_KEYS
    return CHOICE_KEYS


def settings_attaches():
    """The packages that fill Settings' slots, each with the rows whose slots it fills (`SettingsPage.attach_later`:
    run just before the first row of those rows' sections is built) -> [(attach, rows)], in this order: Connect's three
    rows, the placing rules, the store's lines, *Library folders* (SRC W1b), *Your settings* (a6),
    the AI voice's beta row (Iro-AA, when its module is here). A test runs each on a page and holds it to its rows."""
    from app.qt import settings_connect, settings_io, settings_rules, settings_sources, settings_store
    from app.qt import settings_ch_cards, settings_ch_flags, settings_ch_sentences, settings_ch_shelf, settings_ch_words, settings_word_list
    attaches = [(settings_connect.attach, ("connect_enabled", "anki_miner", "new_cards_a_day")),
                (settings_rules.attach, (settings_rules.ROW_ID,)),
                (settings_store.attach, settings_store.LINES + ("keep_watched", "new_cards_from")),
                (settings_sources.attach, (settings_sources.ROW_ID, settings_sources.FRESH_ID)),
                (settings_io.attach, (settings_io.ROW_ID,)),
                (settings_word_list.attach, (settings_word_list.ROW_ID,)),      # WL-4: *Your word list*
                (settings_ch_shelf.attach, settings_ch_shelf.ROWS),             # S11: Your shelf's chapters
                (settings_ch_words.attach, settings_ch_words.ROWS),             # S5: *Your words*' chapters
                (settings_ch_sentences.attach, settings_ch_sentences.ROWS),     # S7: *Your sentences*' chapters
                (settings_ch_cards.attach, (settings_ch_cards.PICTURE,)),   # S8 + 66 a (*front*: under the card)
                (settings_ch_flags.attach, (settings_ch_flags.PICTURE, settings_ch_flags.SWAP_ROW))]   # S10: Ahead, Flags
    try:
        from modules.irodori import qt_settings
        attaches.append((qt_settings.attach, (qt_settings.ROW_ID,)))
    except ImportError:
        pass
    return attaches


class AppFilter(QObject):
    """The app's one event filter (a9.1): the tooltip bubble's (`tooltip.Tooltips`), then Esc and Back's
    (`EscapeRouter`) — the order they ran in as two filters (the one installed last runs first). Every event in the
    app passes an app-wide filter, each pass a call into Python: two were ~25 % of a Settings switch and of opening
    the Settings tab (250 %). An event neither reads goes on at once — most without being asked their type
    (PERF-FIX): `event.type()` makes a Python enum (~0.5 µs), and 13–16k events pass a tab switch. An event whose
    class carries no type either reads goes on (`_QUIET`), and so does a plain event or a hide (Leave, Hide,
    WindowDeactivate, a deferred delete) while no bubble waits or shows: only the bubble reads those, and only then
    (`_IDLE`)."""

    def __init__(self, tooltips, router, parent=None):
        super().__init__(parent)
        self.tooltips, self.router = tooltips, router

    def eventFilter(self, obj, event):
        kind = type(event)
        if kind in _QUIET or (kind in _IDLE and self.tooltips._target is None):
            return False
        if event.type() not in _FILTERED:
            return False
        try:
            if self.tooltips.eventFilter(obj, event):
                return True
        except Exception:                                 # the bubble's failure never takes Esc and Back with it
            _log_unhandled(*sys.exc_info())               # ... (as two filters: Qt called the router anyway)
        return self.router.eventFilter(obj, event)


_FILTERED = tooltip.Tooltips.TYPES | EscapeRouter.TYPES
# PERF-FIX: the event classes whose every type is one neither filter reads (a move, a paint, a resize, a show, a
# child's add or polish, a timer, a property, an input-method ask, a hover) — 9,720 of 19,766 events over five tab
# switches and a Settings search — and the two whose filtered types (Leave, Hide, WindowDeactivate, DeferredDelete)
# only the bubble reads, and only while it waits or shows (another 9,962). A class not named here is asked its type.
_QUIET = frozenset({QMoveEvent, QPaintEvent, QResizeEvent, QShowEvent, QChildEvent, QTimerEvent,
                    QDynamicPropertyChangeEvent, QInputMethodQueryEvent, QHoverEvent})
_IDLE = frozenset({QEvent, QHideEvent})


class Central(QWidget):
    """The window's content (the central widget) and where the focus rests (no ring: `ClickFocus`); the overlays' stage.

    - It paints nothing that follows the focus, so the focus coming or going repaints nothing: QWidget's own focus events
      repaint the whole widget — here the whole window, each time ⋯ closed and the focus came back to it (Up next at
      20,000 files: 15–20 ms of the press's stretch; S19).
    - **It has no layout of its own** (Up next 2): the content — header, tabs, pages, the bar — is laid out in `body`,
      which fills it, and the hand-placed overlays (the toast and its shadow, the Goal sheet, the tray, a confirmation…)
      are its children above that. Qt lays a widget's parent out again whenever a child shows, hides or changes its
      hints, and with the content's layout here every toast shown laid out the whole window (6 ms at 20,000 files) and
      repainted it. A request from a child now asks the window only when the body's own hints changed. `layout()` (from
      Python) answers the body's: the content's parts, as `first_run._hold` reads them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.body = QWidget(self)
        self.body.setObjectName("centralbody")
        self._hints = None

    def layout(self):
        return self.body.layout()

    def sizeHint(self):
        return self.body.sizeHint()

    def minimumSizeHint(self):
        return self.body.minimumSizeHint()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.body.setGeometry(self.rect())

    def event(self, event):
        if event.type() == QEvent.Type.LayoutRequest:
            hints = (self.body.sizeHint(), self.body.minimumSizeHint())
            if hints != self._hints:                 # (the content's own size moved: the window learns it)
                self._hints = hints
                self.updateGeometry()
            return True
        return super().event(event)

    def focusInEvent(self, event):
        event.accept()

    def focusOutEvent(self, event):
        event.accept()


class _Duties:
    """W3.5: the duties' controls, and the newest state each showed (the window's view of them)."""

    def __init__(self):
        self.module = None
        self.generate = self.help = self.known = self.anki = self.level = self.update_mark = None
        self.update_cross = None                                   # round 8 row 54: the chip's ✕
        self.journey_button = None                                 # the header's *Journey ↗*, beside the level ▾
        self.sheet = self.cards = self.journey_dot = self.pop = None
        self.guide = self.guide_panel = None                      # the feature guide: the ✦ and its panel
        self.next_card = None                                      # ... and the path's Next card on Current
        self.level_text = self.level_tip = strings.LEVEL_WAITING   # W3.1a: the ▾'s words and the level's tip
        self.previews_busy = self.previews_again = False           # W3.1b: the pop's numbers, one read at a time,
        self.previews_dirty = True                                 # and only when what they read moved
        self.level_asked = 0                                       # the newest level read (older answers dropped)
        self.update_state = self.generate_state = self.auto_state = None
        self.notice = self.junban_said = self.updated_said = None      # the lines toasted once (IK-23)
        self.payoff_said = None             # the review loop's last *From your phone* toasted (its sync, once)
        self.withdrawn_said = None          # the rows-follow-their-card pass toasted (once)
        self.update_unseen = ()             # the update's failures not looked at yet (the bar's line: HR-23)
        self.update_applies = False         # W31A-1: the update chip has something to say (it then holds the slot)
        self.paints = {}                    # control -> how many times it was repainted (S19)


# --- the window ------------------------------------------------------------------------------------------------------ #
def needs_asked(state, before):
    """Does the automation's new `state` ask *Needs you* again? A sync that just ended (laptop round 7 #43: Known from
    Anki's question may have come or gone), or the shows behind the backlog worked out anew (Michi-C: `State.shows`)."""
    if getattr(state, "sync", None) == "synced" and getattr(before, "sync", None) != "synced":
        return True
    return getattr(state, "shows", None) != getattr(before, "shows", None)


class ShellWindow(QMainWindow):
    first_frame = pyqtSignal()
    closing = pyqtSignal()                                # before the window hides (single instance stops listening)
    sources_seen = pyqtSignal(object)                     # SRC W1b: a look's summary (Settings' *Library folders*)
    library_switched = pyqtSignal()                       # W-1: another language's library shown (its own bridge)

    def __init__(self, services, state_file=None, parent=None):
        super().__init__(parent)
        self.services = services
        self.state_file = state_file or state_path()
        settings = services.settings.get()
        self.language = settings.get("target_language") or "ja"
        if getattr(services.settings, "started_unread", False) is True:      # (its library's: the file may have opened
            self.language = getattr(services, "language", None) or self.language     # since; `_follow_late_settings`)
        self._first_painted = False
        from app.qt import stones                             # W3.1a S1: no stones' sheet built before the first frame
        self._stones_hold = object()
        stones.hold(self._stones_hold)
        self.destroyed.connect(lambda _obj=None, token=self._stones_hold: stones.release(token))
        qcovers.hold(self._stones_hold)                       # --- W3.2 Q6: no cover decoded before the first frame
        self.destroyed.connect(lambda _obj=None, token=self._stones_hold: qcovers.release(token))
        self.setWindowTitle(strings.WINDOW_TITLE)
        icon = path_utils.get_icon_path()
        if os.path.exists(icon):
            self.setWindowIcon(QIcon(icon))
        self.setMinimumSize(*theme.WINDOW_MIN)

        central = Central(self)
        central.setObjectName("central")
        central.setFocusPolicy(Qt.FocusPolicy.ClickFocus)     # where focus rests at start: no ring until Tab is used
        self._rest = central
        root = QVBoxLayout(central.body)                      # (the content's layout: `Central`)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())                  # header and tabs: one frame band, no line between
        root.addWidget(self._build_tabs())
        self.edge_top = frame.EdgeStrip("top", central)       # W3.1a: the band's baked edge onto the content
        root.addWidget(self.edge_top)
        self.pages = QStackedWidget(central)
        self.pages.setObjectName("pages")
        self.page_widgets = {}
        self.standing = standing_service.Hidden()             # round 8 row 54: the run lines ✕ hid (this session)
        self.offline_hidden = set()                           # ... the offline line's (the seen file's, and ✕ since)
        self._failure_hidden = None                           # ... the bar's failure ✕ took off (until the service's
        for name in TABS:                                     # snapshot says so too)
            page = self._page(name)
            if isinstance(page, screens.Page):                # the read-only line's ✕ hides it on every page
                page.hidden = self.standing
                page.state_dismissed.connect(self._state_dismissed)
                page.repair_asked.connect(self._repair)
            self.page_widgets[name] = page
            self.pages.addWidget(page)
        root.addWidget(self.pages, 1)
        self.dock = self._build_bottom_band()                 # W3.1a: each page's bottom edge; Current's Goal dock
        # --- SRC W1b: the offline line, quiet, under the library: a source folder a look couldn't reach (SRC-3)
        # round 8 row 54: its ✕ and *Keep waiting* hide it until the folder is back and goes again (`_keep_waiting`)
        self.offline_line = standing_qt.StandingLine("sourcesline", central, margins=(16, 2, 16, 2))
        self.offline_line.label.setToolTip(strings.SOURCES_OFFLINE_TIP)
        # (a folder that is GONE, not away, is *Needs you*'s card instead — T6, `_show_offline` — never this line)
        self.offline_line.add_answer("keep", strings.SOURCES_KEEP_WAITING, strings.SOURCES_KEEP_WAITING_TIP)
        self.offline_line.dismissed.connect(self._keep_waiting)
        self.offline_line.answered.connect(self._offline_answered)
        root.addWidget(self.offline_line)
        # --- end SRC W1b
        root.addWidget(self._build_footer())
        self.setCentralWidget(central)
        self._apply_sizes()

        # the services, through the bridge
        self.bridge = bridge.Bridge(services.settings, services.registry, services.status, parent=self)
        self.bridge.status_changed.connect(self.show_status)
        words_heard = getattr(services, "words_heard", None)           # BRIDGE-2: a word list's write, as a signal
        if words_heard is not None:                                    # (a test's stand-in services may have none)
            words_heard.append(self.bridge.tell_words)
        stats_heard = getattr(services, "stats_heard", None)
        if stats_heard is not None:
            stats_heard.append(self.bridge.tell_stats)
        self._owed = ""                                   # what the bar says of the list a ✓ is owed (`_owed_line`)
        self._jobs = ()                                   # the registry's newest snapshot (E20: what the close waits for)
        self._lost = {}                                   # REPAIR-3: language -> what its Repair couldn't bring back
        self._quit = None                                 # None · "waiting" (E20: an Anki write ends first) · "ready"
        self.restart_asked = False                        # *Restart now* (text size): main starts the program again
        self.restart_move = False                         # … for a Start over / Put back (its start runs the move)
        self._quit_line = strings.QUIT_FINISHING          # the bar's one line while it waits
        self._quit_timer = None
        self._detached_card = None                        # row 35: the close's *Still finishing* sheet, while open
        self._detached_answered = False                   # ... answered (Quit or Stop and quit): asked once a close
        from app.qt import hints as hints_module          # WP6: one helper for every one-time hint (HC-3 too)
        self.hints = hints_module.Hints(self)
        self.bridge.jobs_changed.connect(self._jobs_changed)
        self.bridge.jobs_changed.connect(self.phase.set_jobs)
        self.bridge.jobs_changed.connect(self.hints.jobs)    # HC-3: the first card wait, the first background Generate
        numbers_heard = getattr(services, "numbers_heard", None)          # STATS-WAITS
        if numbers_heard is not None:
            numbers_heard.append(self.bridge.tell_numbers)
        lists_heard = getattr(services, "lists_heard", None)
        if lists_heard is not None:
            lists_heard.append(self.bridge.tell_list)
        coverage_heard = getattr(services, "coverage_heard", None)      # COVERAGE-SENT: the move's one-time note
        if coverage_heard is not None:
            self._coverage_relay = bridge.Relay(self)
            self._coverage_relay.said.connect(lambda value: self.hints.coverage_moved(*value))
            coverage_heard.append(lambda *value: self._coverage_relay.call(value))
        whole_words_heard = getattr(services, "whole_words_heard", None)    # words known by their pieces: the note
        if whole_words_heard is not None:
            self._whole_words_relay = bridge.Relay(self)
            self._whole_words_relay.said.connect(lambda value: self.hints.whole_words(*value))
            whole_words_heard.append(lambda *value: self._whole_words_relay.call(value))
        self.phase.on_states = self.hints.strip              # ... and the first amber circle
        self.phase.set_jobs(services.registry.snapshot())
        self._library_needs = 0
        self._status_snap = None
        self._anki_looking, self._anki_looked_at = False, float("-inf")    # Kantan-B1 (B3): `_look_for_anki`
        self._replan_waited = True                        # E20: the re-order host idle (or not waited for) at the close
        self._d29 = True                                  # D29 for the journey dot's tooltip, read on a worker
        self._d29_asked = 0                               # ... and the newest read asked (an older answer is dropped)
        self._refresh_press = None                        # round 8 row 45: Refresh's press, until a look's summary
        self.duties = None                                # W3.5: the duties' controls, once the duties are attached
        leave_out = getattr(services.status, "leave_out", None)     # (a test's stand-in service may have none)
        if leave_out is not None:
            leave_out(phase_service.placed)
        self.show_status(services.status.snapshot())
        self._epoch_shown = None                          # LM11b AD-5: the store's epoch of the view shown last
        # --- W2.2: the library (the reader's views, queued to this thread) ---------------------------------------- #
        if services.library is not None:
            self.library_bridge = bridge.Bridge(library=services.library, parent=self)
            self.library_bridge.library_changed.connect(self.show_library)
            for page in self.page_widgets.values():
                if hasattr(page, "message"):
                    page.message.connect(self.say)                     # a file ▶ couldn't open: said in the bar
                if hasattr(page, "not_found"):
                    page.not_found.connect(self._play_not_found)       # ... and its ▶ looked at again (row 55 A-7)
            current = self.page_widgets.get("current")
            if hasattr(current, "on_journey"):                         # W3.1a S5: Up Next's *N new words ↗*
                current.on_journey = lambda row, episode: self._open_journey(       # (its row's ↗ turns, IK-2)
                    asked=True, at=qpress.row_mark(current.list, [episode.id], "journey") if episode else None,
                    episode=view_rows.journey_episode(row) if episode else None)
            # --- P4.1 L2 (row 4.1.14): a click on the top-20 line opens its setting
            if hasattr(current, "on_line"):
                current.on_line = lambda kind: self.open_setting("mine_line") if kind == "top" else None
            # --- end P4.1 L2
            self.library_bridge.library_changed.connect(self.search.library_moved)     # --- W3.2 Q3
            if not getattr(services, "library_after_frame", False):
                services.library.start()                       # (W3.2 P0: main's starts after the first frame)
        self._reader_shown = services.library                 # W3.2 P0: the reader the pages follow (a switch: another)
        self._language_asked = self.language                   # W3.2 P0: the language asked for last (IK0-7)
        self._asks = 0                                         # ... how many switches were asked (the last one ends one)
        # --- end W2.2 ------------------------------------------------------------------------------------------------ #
        self.closing.connect(self.search.close_searcher)                             # --- W3.2 Q3
        # FREEZE-MEASURE: the window's thread held 1 s or more leaves a line in the log (the poll below is its beat; its
        # watcher starts after the first frame, `start_duties`). A measurement only
        self.held = held_module.Held(POLL_MS / 1000.0, page=self._held_page, machine=self._held_machine,
                                     jobs=self._held_jobs)
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._poll_status)
        self._poll.start(POLL_MS)

        # --- M2.1: the motion's mode (`app_motion`; Follow Windows hears its switch) and the toasts
        motion.clock().mode.set_setting(settings.get("app_motion"))
        motion.install_mode_filter(QApplication.instance())
        self.bridge.settings_written.connect(self._settings_written)
        self.bridge.settings_held.connect(self._settings_held)
        self.piyo_phone = None                        # Piyo on the phone (`start_phone`), once the window has painted
        self.toasts = toast.ToastHost(central)
        self.toasts.why_asked = self._why_asked           # help cards: a toast's *Why?* opens its card, the cause on top
        self.star_ask = star_ask.StarAsk(self)            # Surasura's star ask (once, when your own cards first land)
        self._reread_wire()                               # FIRST-START: the getting-ready slab while every file is read

        # app-wide behaviour
        app = QApplication.instance()
        self.router = EscapeRouter(self, parent=self)
        self.tooltips = tooltip.Tooltips(parent=self)
        self.app_filter = AppFilter(self.tooltips, self.router, parent=self)     # (one filter for both: a9.1)
        app.installEventFilter(self.app_filter)
        self.phase.tooltips = self.tooltips
        for page in self.page_widgets.values():           # W2.2: painted parts' tooltips go through the bubble
            if hasattr(page, "list"):
                page.list.tooltips = self.tooltips
        # --- Hover-W: the word card over a row's *N new* (`word_peek.py`; the words: `services/title_words.py`) ---- #
        self.words = None
        self._title_words = None                          # (the numbers it reads, its TitleWords)
        self._words_sync = None                           # the known-words sync's last state seen (a new sync: Anki read)
        current = self.page_widgets.get("current")
        if services.library is not None and hasattr(current, "list"):
            from app.qt import word_peek
            self.words = word_peek.PeekHost(central, self._words_provider, lambda: current.view_model,
                                            tooltips=self.tooltips, router=self.router,
                                            open_journey=self._words_journey, mark=self._card_mark,
                                            undo=self._card_undo, say=self.say, states=self._card_states,
                                            toast=self._card_toast)
            lst = current.list

            def _at(rect):
                return QRect(lst.viewport().mapTo(central, rect.topLeft()), rect.size())
            lst.words_hover.connect(lambda row, ep, rect: self.words.hover(word_peek.PeekHost.scope(row, ep), _at(rect)))
            lst.words_keep.connect(lambda row, ep, rect: self.words.keep(word_peek.PeekHost.scope(row, ep), _at(rect)))
            lst.words_left.connect(self.words.left)
            lst.delegate.growth = self._growth_of                # Kura-GS: Up next's % hover, its growth line
        try:                                                     # COMPREHENSION-1: the score each row paints
            self.score_changed(services.settings.get().get("known_score"))
        except Exception as e:                                   # (a settings read that fails: the words, as before)
            applog.log("window", f"Known sentences: the setting couldn't be read: {e!r}")
        try:                                                     # SPOILER-SAFE (B2): the dashed ✓ on the stones
            self.spoilers_changed(services.settings.get())
        except Exception as e:                                   # (a settings read that fails: none, as at Allowed)
            applog.log("window", f"Spoilers: the setting couldn't be read: {e!r}")
        # --- W3.1a: the drag, the moves, Done and Undo (`drag.py`), given a writer beside the library ---------------- #
        self.moves = None
        if services.library is not None and services.writer is not None:
            from app.qt import drag
            self.moves = drag.DragController(self, services.writer, services.library)
            if not getattr(services, "library_after_frame", False):
                self.moves.start()                             # (W3.2 P0: main's after the first frame, on a worker)
        # --- W3.2 Q5: Needs you's entries and their actions (`app/qt/needs.py`), given a library -------------------- #
        self.needs_you = None
        needs_page = self.page_widgets.get("needs")
        if services.library is not None and hasattr(needs_page, "cards"):
            from app.qt import needs as needs_ui
            self.needs_you = needs_ui.NeedsYou(self, needs_page, self.language)
            self.needs_you.changed.connect(self._paint_needs)
            # a7: a circle's *Needs you* place counts only while its card is on the page; looked at again as
            # the page's cards move (`changed`: a gather landed, a card put away)
            ny = self.needs_you
            self.phase.lands = lambda go: go.place != "needs" or ny.first_of(go.at) is not None
            self.needs_you.changed.connect(self.phase.refresh)
            self.needs_you.changed.connect(self._connect_fault)
            self.needs_you.changed.connect(self._first_cards_circle)
            needs_page.controller = self.needs_you
            snap = services.status.snapshot()
            self.needs_you.backlog = getattr(snap, "backlog", None)         # ONB-4, before a gather
            self.needs_you.failures_in(snap.needs_you)
            if needs_page.view_model is not None:
                self.needs_you.view_in(needs_page.view_model)
        # --- end W3.2 Q5
        # --- W3.2 Q2: Goal's sheet, opened (and closed) by a click on the dock's bar; Esc / Back close it ----------- #
        self.goal_sheet = None
        if self.dock is not None:
            from app.qt import goal_sheet
            self.goal_sheet = goal_sheet.GoalSheet(self, self.page_widgets["current"], self.dock)
            self.dock.sheet_requested.connect(self.goal_sheet.toggle)
            self.register_overlay(self.goal_sheet)
        # --- end W3.2 Q2
        # --- WL-5: *Best to mine next* — its link at the right end of Current's heading, shown only while *Word list*
        # is chosen (`_show_level`), and its sheet; the figures from `services/density.py` on its own worker
        self.best_next, self.best_link, self._best = None, None, None
        current = self.page_widgets.get("current")
        if self.moves is not None and hasattr(current, "head_row"):
            from app.qt import best_next, bridge as qbridge
            self.best_link = best_next.Link(current)
            self.best_link.setVisible(False)
            current.head_row.addWidget(self.best_link)
            self.best_next = best_next.BestSheet(self, current, self.best_link)
            self.best_link.clicked.connect(lambda _c=False: self.best_next.toggle())
            self.register_overlay(self.best_next)
            self._best_relay = qbridge.Relay(self.best_next)
            self._best_relay.said.connect(self.best_next.set_ranked)
        # --- end WL-5
        # --- W3.2 Q4: Finished's actions (`finished.py`): Put back, ⋯, *What if I added it back?*, the importer and
        # Explorer's files on the Finished tab — given a writer, as the moves are
        self.finished = None
        if self.moves is not None and hasattr(self.page_widgets.get("finished"), "on_put_back"):
            from app.qt import finished
            self.finished = finished.FinishedActions(self)
        # --- end W3.2 Q4
        # --- W3.2 Q8: the rest of Current's ⋯ (`item_menu.py`), the ✂ seam and drop-to-join
        self.items = None
        if self.moves is not None:
            from app.qt import item_menu
            self.items = item_menu.ItemActions(self)
        # --- end W3.2 Q8
        # --- SRC W1b: the source folders Surasura reads where they are, looked at on focus, Refresh (its key) and the tick
        # (`sources.due`) on the looks' own worker, a local one watched (`app/services/source_looks.py`); made after
        # the first frame (`_start_looks`: the store's module stays off the first paint)
        self.looks = None
        self.sources = ()                                 # the last look's sources ({id, path, on, items, reachable})
        self.sources_listed = False                       # ... once a listing of this library landed (none is news)
        self.looks_failed = False                         # ... the last look ended with none (`folders_looked`)
        self._arrivals_view = None
        self._sources_relay = bridge.Relay(self)
        self._sources_relay.said.connect(self._sources_looked)
        self._ended_relay = bridge.Relay(self)            # round 8 row 45: a look ended (told or not): Refresh's press
        self._ended_relay.said.connect(self._look_ended)
        self._progress_relay = bridge.Relay(self)
        self._progress_relay.said.connect(self._sources_progress)
        self.look_key = QShortcut(QKeySequence(QKeySequence.StandardKey.Refresh), self)
        self.look_key.setContext(Qt.ShortcutContext.WindowShortcut)
        self.look_key.activated.connect(self.refresh_sources)
        self._look_tick = QTimer(self)
        self._look_tick.timeout.connect(self.look_at_sources)
        self._look_tick.start(LOOK_TICK_MS)
        # --- end SRC W1b
        # --- W3.2 Q1: the tray under the inset, and the arrivals' numbers (the warm worker, asked once per file). The
        # worker's client is the services' `arrivals` (a test's), else made for a real library (P0's `library_for`)
        self.arrivals_tray = self.arrival_numbers = None
        if services.library is not None:
            from app import arrival_figures
            from app.qt import arrivals as arrivals_view
            self.arrivals_tray = arrivals_view.ArrivalsTray(central, self.arrivals_inset, self)
            self.register_overlay(self.arrivals_tray)
            if getattr(services, "arrivals", None) is not None or getattr(services, "library_for", None) is not None:
                # S2: asked again when the plan file moves (a Generate), never on a drop (`Numbers.version` does);
                # N3 / IK-L2-2: the client and the language read at each ask — the window's one warm worker. The
                # numbers go to the reader open as they come (W3.2 H: never the first reader's bound method — a
                # switch let that one go, and the new language's arrivals had no numbers)
                self.arrival_numbers = arrivals_view.ArrivalNumbers(
                    self.arrivals_worker, lambda: self.language, on_change=lambda estimates: _set_estimates(
                        services.library, estimates),
                    plan_token=lambda: _plan_key(getattr(services.library, "numbers", None)),
                    store_file=arrival_figures.path_of)      # CLOSED-2: the figures of the last open, kept on disk
        # --- end W3.2 Q1
        # --- W3.2 Q6: the covers' library — its data folder (the opener's), its writer (Change cover…, the disk scan)
        if services.library is not None:
            qcovers.use_library(self.language, getattr(getattr(services.library, "opener", None), "data_dir", None),
                                services.writer, self, self.moves)
            qcovers.follow(services.library, self.language, services.writer)     # Hon a7: what arrives from now on
            qcovers.notifier().ready.connect(self._covers_moved)
        # --- end W3.2 Q6
        # START-COVERS: the first screen's pictures kept for the next start, once they have settled
        self._covers_settle = QTimer(self)
        self._covers_settle.setSingleShot(True)
        self._covers_settle.setInterval(COVERS_SETTLE_MS)
        self._covers_settle.timeout.connect(self._keep_first_covers)
        # --- W3.2 L3: online covers — Q7's fetcher made with the library (`cover_fetcher`), asked for what shows
        self._fetcher = None
        self.cover_fetcher()
        # --- end W3.2 L3
        # --- P4.1 L2: Connect's actions — the stones' Mine now / Mine this / Link…, Finished's Mine and Mine
        # it too, the arrivals' Mine them too (`mine_actions.py`), given a writer
        self.mine = None
        if self.moves is not None:
            from app.qt import mine_actions
            self.mine = mine_actions.MineActions(self)
        # --- end P4.1 L2

        self._restore_state(read_state(self.state_file))

        # --- W3.5: the dashboard's duties: their controls arrive with them (given: now; else `start_duties`) ------- #
        self._duties_asked = False
        self._waits_for_settings = False              # settings.json closed since the start: the duties wait for it
        # Haya-LD: the boot's watch (`_arm_boot`): the duties start, and background work goes, only once it booted
        self.boot_gate = not os.environ.get("SURASURA_NO_UI_TIMERS")
        self._after_boot, self._boot_armed, self._boot_view_seen, self._framed = [], False, False, False
        self._cache_shown = self._open_said = False   # UPDATE-START: the first screen's cache shown; *booted* said
        self.bridge.quit_asked.connect(self._quit_for_update)
        services.quit_hook = self.bridge.ask_quit
        self._session_lines = bridge.Relay(self)          # Q4-16: the session's look's lines (*Opening Anki…*), the bar
        self._session_lines.said.connect(self._session_said)
        services.say = self._session_lines.call
        self._video_relay = bridge.Relay(self)            # VIDEO-FOUND: the journey's ▷ (`play.door_route`) asks here
        self._video_relay.said.connect(lambda asked: self.mine is not None and self.mine.show_video(asked))
        services.ask_video = self._video_relay.call
        if services.has_duties():
            self._attach_duties()

    # --- building ------------------------------------------------------------------------------------------- #
    def _build_header(self):
        header = style.styled(QWidget(), "header")
        self.header = header
        row = QHBoxLayout(header)
        top, side, bottom = theme.SPACING["header"]
        row.setContentsMargins(side, top, side, bottom)
        row.setSpacing(12)
        self.mark = Mark(path_utils.get_icon_path(), header)
        row.addWidget(self.mark)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.setContentsMargins(0, 0, 0, 0)
        self.wordmark = Wordmark(header)
        # --- BETA-CHANNEL (Sonic 2026-12-18, OPEN 62 d; CARD-BUILD 12-19, CARD-PICK 3 A): a preview's red gem and its
        # number on the name's line (*Surasura ◆ .N*, N its number past the release it builds on), so nothing else
        # moves; no widget at all in any other build
        self.preview_gem = None
        number = preview_number()
        if number:
            from app import __version__
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(round(8 * theme.text_factor(style.current()[1])))
            line.addWidget(self.wordmark)
            self.preview_gem = frame.PreviewGem(number, __version__, header)
            line.addWidget(self.preview_gem, 0, Qt.AlignmentFlag.AlignVCenter)
            line.addStretch(1)
            names.addLayout(line)
        else:
            names.addWidget(self.wordmark)
        # --- end BETA-CHANNEL
        self.subline = SubLine(header)
        self.subline.setObjectName("wordsub")
        self.subline.setText(strings.LANGUAGE_NAMES.get(self.language, ""))
        names.addWidget(self.subline.holder)
        row.addLayout(names)
        # --- W3.2 Q3: the search cut after the name (shown with a library); + Add at the right, before ? (the level ▾
        # goes before it: `_attach_duties`)
        from app.qt import add_menu, search as search_ui
        self.search = search_ui.SearchCut(self, header)
        self.search.setVisible(self.services.library is not None)
        row.addWidget(self.search)
        self.header_fit = HeaderFit(header, names, self.subline, self.search)
        # --- end W3.2 Q3
        row.addStretch(1)                                  # the header's controls arrive with their features (G-2):
        # --- W3.2 Q1: New arrivals, an inset in the band before the level ▾ (with a library; absent until something
        # arrives)
        self.arrivals_inset = None
        if self.services.library is not None:
            from app.qt import arrivals as arrivals_view
            self.arrivals_inset = arrivals_view.ArrivalsInset(header)
            self.arrivals_inset.clicked.connect(lambda _checked=False: self.open_arrivals())
            row.addWidget(self.arrivals_inset)
            self.header_fit.arrivals = self.arrivals_inset
        # --- end W3.2 Q1
        # --- W3.2 Q3
        self.adder = add_menu.Adder(self)
        self.add_stone = add_menu.AddStone(self.adder, header)
        self.add_stone.setVisible(bool(self.adder.entries()))
        row.addWidget(self.add_stone)
        # --- end W3.2 Q3
        from app.qt import report as report_ui                 # Report a problem: the bug, the header's rightmost control
        self.report_button = report_ui.BugButton(self, header)
        row.addWidget(self.report_button)
        self.progress = frame.Progress(header)             # W3.1a: the jobs' hairline along its foot (no pulsing dot)
        self._busy, self._share = False, None              # ... the bar's lines running, Generate's share
        self.presses = press_service.Presses()             # round 8 row 45: a live press runs the hairline too,
        self._holds = {}                                   # ... and a menu's press holds the bar's slot (`say`)
        self.presses.subscribe(self._presses_changed)
        return header                                      # W3.5's with the duties (`_attach_duties`)

    def _build_tabs(self):
        bar = style.styled(QWidget(), "tabbar")
        bar.setAccessibleName(strings.TABS_NAME)
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 0, 14, 0)
        row.setSpacing(2)
        self.tab_group = QButtonGroup(bar)
        self.tab_group.setExclusive(True)
        self.tab_buttons = {}
        for name in TABS:
            label, tip = strings.TABS[name]
            b = TabButton(bar)
            b.setObjectName("tab")
            b.set_name(label)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setAccessibleName(label)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _checked=False, n=name: self.show_tab(n))
            self.tab_group.addButton(b)
            self.tab_buttons[name] = b
            row.addWidget(b)
        self.tab_buttons["needs"].setVisible(False)       # shown while Needs you lists anything
        row.addStretch(1)
        self.tab_buttons["current"].setChecked(True)
        self.vein = frame.Vein(bar)                        # W3.1a: the iris vein under the current tab, on springs
        self.vein.track([self.tab_buttons[n] for n in TABS])
        self.vein.go(self.tab_buttons["current"], animate=False)
        return bar

    # --- W2.2: the pages a library fills ----------------------------------------------------------------------- #
    def _page(self, name):
        if name == "settings":
            return self._settings_holder()
        if name == "stats":
            return self._stats_holder()
        if self.services.library is None or name not in screens.PAGES:
            return self._waiting_page(name)
        return screens.make_page(name, language=self.language)

    # --- W3.3 P7: the Settings page, mounted the first time its tab shows (never on the first frame's path) ------- #
    def _settings_holder(self):
        page = QWidget()
        page.setObjectName("page-settings")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.settings_page = None
        return page

    # --- the Stats tab (the user's mock, 2026-12-17): mounted the first time its tab shows, as Settings ------------- #
    def _stats_holder(self):
        page = QWidget()
        page.setObjectName("page-stats")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.stats_page = None
        return page

    def mount_stats(self):
        """The Stats page in its tab (once), following the window's language from then on (`_show_switched` asks each
        page's `set_language`: the holder hands it on). -> the page."""
        if self.stats_page is not None:
            return self.stats_page
        from app.qt import stats_page
        holder = self.page_widgets["stats"]
        page = stats_page.StatsPage(self, self.language, parent=holder)
        holder.layout().insertWidget(0, page, 1)          # above the bottom edge every page carries
        holder.set_language = page.set_language
        self.stats_page = page
        return page

    def mount_settings(self):
        """The Settings page in its tab (once): the page, then the rows other packages fill — Connect's three, the
        placing rules, the store's two lines (`settings_store`), … (`settings_attaches`) — each
        attached just before the first row of its sections is built (`attach_later`). -> the page."""
        if self.settings_page is not None:
            return self.settings_page
        window_idle.slice_ran()                 # the sliced build begins here: its imports and frame are its first slice
        from app.qt import settings_connect, settings_page, settings_rules, settings_sources, settings_store
        from app.qt import settings_io
        holder = self.page_widgets["settings"]
        language = self.services.settings.get().get("target_language") or self.language
        page = settings_page.SettingsPage(self, language, parent=holder)
        holder.layout().insertWidget(0, page, 1)          # above the bottom edge every page carries
        self.settings_page = page
        for attach, rows in settings_attaches():          # each just before its sections' first row (SETTINGS-OPEN)
            page.attach_later(attach, rows)
        return page

    def open_setting(self, target):
        """The Settings tab, with `target` brought into view (`SettingsPage.reveal`: a row id or key, a section id,
        `known`, `mine_line`, `soon_line`). -> what `reveal` answered."""
        page = self.mount_settings()
        self.show_tab("settings")
        return page.reveal(target)
    # --- end W3.3 P7 --------------------------------------------------------------------------------------------- #

    def show_library(self, view):
        """The reader's newest view: the pages, the subline's counts, the tabs' counts. W3.1a: the drag's expectation
        asks first (`drag.DragController.view_in`) — held while a drag runs (E6), shown in the drop's order while the
        store catches up (no flash back)."""
        if getattr(view, "language", self.language) != self.language:
            return                                  # W3.2 P0: a view of the language left, queued before the switch
        self._guide_view = view                     # the feature guide's *for you* reads its kinds (on a worker)
        if self.duties is not None and self.duties.guide_panel is not None:
            self._guide_view_moved(view)            # ... and its path follows a Done, a title, an arrival
        moves = getattr(self, "moves", None)
        if moves is not None:
            tray = getattr(self, "arrivals_tray", None)
            if tray is not None:
                tray.view_came(view)                # (an Undo's rows wait for it, held by the drag or not)
            view = moves.view_in(view)
            if view is None:
                return
        epoch = getattr(view, "epoch", None)
        if epoch is not None:                       # LM11b AD-5: the library rebuilt or reset in this language
            if self._epoch_shown is not None and epoch != self._epoch_shown:
                self._forget_picks()
            self._epoch_shown = epoch
        if view.reason != "damaged" and not self._repairing():
            self._repair_line(None)                 # REPAIR-3: mended: nothing left to say of it
        if screens.state_key(view) is None:         # round 8 (A-9): the read-only line's trouble ended — its ✕
            self.standing.only(standing_service.READ_ONLY, ())     # answers go, once, here (the pages only read them)
        moved = False
        for name in screens.PAGES:
            page = self.page_widgets.get(name)
            if hasattr(page, "set_view"):
                moved = page.set_view(view) not in ("same", "later") or page.list.looks_changed or moved   # a4
        self._path_repaint()                        # the card's press names Up Next's episode (S19: only on a change),
        #                                             read once Current holds this view (Flake-F4: never the one before)
        self.subline.setText(view.subline)
        fin = self.tab_buttons["finished"]
        label = strings.TABS["finished"][0]
        if fin.count != view.counts.finished:      # repainted only when the count changed (S19)
            fin.set_name(label, view.counts.finished)
        if self._library_needs != len(view.needs):
            self._library_needs = len(view.needs)
            self.show_status(self.services.status.snapshot())
        if self.dock is not None:                   # W3.1a: Goal's bar (and the wells' covers) from the same view
            self._show_dock(view)
        if self.cover_fetcher() is not None:        # --- W3.2 L3: the arrivals' covers asked online as they arrive
            qcovers.ask([getattr(a, "cover", None) for a in getattr(view, "arrivals", ()) or ()])
        self._show_arrivals(view)                   # W3.2 Q1: the inset, the tray, the numbers asked
        sheet = getattr(self, "goal_sheet", None)   # --- W3.2 Q2: the sheet's tiles; a piece it moved, scrolled to
        if sheet is not None:
            if view.goal is not None:
                sheet.set_goal(view.goal)
            sheet.view_shown(view)                  # --- end W3.2 Q2
        self._best_ask(view)                        # --- WL-5: its figures, only while its link shows
        if moved:                                   # a view that changed no list paints nothing ahead
            self._warm_hidden_pages()
        star = getattr(self, "star_ask", None)      # Surasura's star ask: once, when your own cards first land
        if star is not None:
            star.view_shown(view, self.services.library)
        self._covers_moved()
        if not getattr(view, "loading", False) and not self.services.boot.is_set():
            self._boot_after_idle()                 # Haya-LD: Current's list from disk drawn: booted at the next idle
        elif getattr(view, "cached", False) and not self._open_said:
            self._cache_shown = True                # UPDATE-START: the first screen's cache shown: the window is open
            if self._framed:
                self._say_open()

    def _covers_moved(self, _work=None):
        if not self._covers_settle.isActive():              # (views that keep coming never put it off)
            self._covers_settle.start()

    def _keep_first_covers(self):
        """The pictures a start from here would show first, kept (`first_covers.keep`): Current's top rows, Goal's and
        New arrivals' small ones."""
        page = self.page_widgets.get("current")
        view = getattr(page, "view_model", None)
        if self.services.library is None or view is None or view.loading or view.language != self.language:
            return
        works = page.list.first_works()
        for refs in (getattr(view.goal, "cover_refs", ()), getattr(self.arrivals_inset, "refs", ())):
            works += [tuple(ref)[0] for ref in refs if ref]
        first_covers.keep(self.language, works, self.devicePixelRatioF() or 1.0)

    def _show_dock(self, view):
        """The Goal dock takes the reader's `view.goal`, repainted only when it changed; shown while there is a Goal and
        anything to show (Current only: it lives in the Current page)."""
        goal = view.goal
        if goal is not None:
            self.dock.set_goal(goal)
        self.dock.set_view(view)
        shown = goal is not None and (bool(view.rows) or bool(goal.files) or not view.loading)
        if self.dock.isHidden() == shown:
            self.dock.setVisible(shown)

    # --- W3.2 Q1: New arrivals (app/qt/arrivals.py) -------------------------------------------------------------- #
    def arrivals_worker(self):
        """IK-L2-2: the window's one warm arrivals worker (E2.2 D10), for its language as it stands — New arrivals'
        numbers and Finished's *What if* share it (`services.arrivals_worker`; a test's `services.arrivals` first).
        Made on first use; its process starts on its first ask."""
        services = self.services
        client = getattr(services, "arrivals", None)
        if client is not None:
            return client
        worker = getattr(services, "arrivals_worker", None)
        if worker is None or getattr(worker, "language", self.language) != self.language:
            if worker is not None and hasattr(worker, "stop"):
                worker.stop()                       # another language's: one warm worker at a time
            from app.services.arrivals import ArrivalsWorker
            worker = services.arrivals_worker = ArrivalsWorker(services.registry, self.language)
        return worker

    def _show_arrivals(self, view):
        """The view's arrivals: the inset (absent with none, unless files were kept out), the tray's rows (only what
        changed), each new file's estimate asked (on a worker); the tray closes once nothing is left in it (A2 #32)."""
        arrivals = getattr(view, "arrivals", ()) or ()
        if self.arrivals_inset is None:
            return
        self.arrivals_inset.set_arrivals(arrivals, (getattr(view, "badges", None) or {}).get("arrivals", 0))
        tray = getattr(self, "arrivals_tray", None)
        if tray is None:
            return
        self._arrivals_view = view                        # SRC W1b / A4B-8: each arrival names its folder — the
        tray.set_groups(getattr(view, "arrival_groups", ()) or ())     # reader's thread named it (`follow_folders`)
        sorting = self.__dict__.get("_sort_screen")       # --- Mado-O: the sort screen over the window follows them
        if sorting is not None and not sip.isdeleted(sorting):
            sorting.set_groups(getattr(view, "arrival_groups", ()) or ())
        if not arrivals and not tray.kept_out[0] and (tray.isVisible() or motion.opening_of(tray) is not None):
            tray.close()                                  # (alpha 4: its kept-out foot keeps it open)
        if self.arrival_numbers is not None and getattr(view, "language", self.language) == self.language:
            self.arrival_numbers.want(arrivals)

    def _show_kept_out(self):
        """Alpha 4 (Mattias #8, A4K-6): the files the looks kept out because they match files he removed (each source
        row's `kept_out` / `kept_out_ids`, `SourceLooks._notes`) — New arrivals' foot with *Bring back*, and the inset
        shown for it while no arrival waits. Nothing changed: nothing touched (S19)."""
        tray = getattr(self, "arrivals_tray", None)
        if self.arrivals_inset is None or tray is None:
            return
        rows = [r for r in self.sources if r.get("kept_out")]
        n = sum(int(r["kept_out"]) for r in rows)
        tray.kept_said(n, sorted({i for r in rows for i in r.get("kept_out_ids") or ()}), [r["id"] for r in rows])
        short = sum(int(r.get("short") or 0) for r in self.sources)       # Kantan-B2 (AUDIT A3): short texts left out
        line = strings.arrivals_short(short, self.language)
        tray.short_said(short, line)
        self.arrivals_inset.set_short(short, line)
        if not tray.kept_out[0] and not tray.short[0] and not self.arrivals_inset.count and \
                (tray.isVisible() or motion.opening_of(tray) is not None):
            tray.close()

    def open_arrivals(self):
        """The inset's click (A2 #89: from any tab, Current first, then the tray), again to close it."""
        tray = getattr(self, "arrivals_tray", None)
        if tray is None:
            return
        if tray.isVisible() or motion.opening_of(tray) is not None:
            tray.close()
            return
        if self.current_tab() != "current":
            self.show_tab("current")
        tray.open()
        if self.arrival_numbers is not None:
            self.arrival_numbers.recheck()

    def show_arrival(self, key, found=None):
        """(Mado-SH) A search hit on a New arrival: Current, the tray opened — never closed when it is open (the
        inset's click toggles; a hit only shows) — at the arrival `key` (`ArrivalsTray.seek`: `found(parent, rect_of)`
        once its row shows). -> False without a tray (Current alone)."""
        if self.current_tab() != "current":
            self.show_tab("current")
        tray = getattr(self, "arrivals_tray", None)
        if tray is None:
            return False
        tray.seek(key, found)
        if not tray.open_now():
            self.open_arrivals()
        return True
    # --- end W3.2 Q1

    # --- WL-5: *Best to mine next* ---------------------------------------------------------------------------------- #
    def _best_shown(self, on):
        """The link shown while *Word list* is chosen for this language; otherwise no link, no sheet and no provider
        (nothing is counted for a learner who never sees it)."""
        link = getattr(self, "best_link", None)
        if link is None:
            return
        if link.isHidden() == bool(on):
            link.setVisible(bool(on))
        if on:
            current = self.page_widgets.get("current")
            self._best_ask(getattr(current, "view_model", None))
            return
        if self.best_next.isVisible():
            self.best_next.close()
        held, self._best = self._best, None
        if held is not None:
            held[1].close()
        self.best_next.set_ranked(None)
        self.best_next.counted = False

    def _best_provider(self):
        """The sheet's `density.Density` over the numbers the rows show; a language switch's new numbers make a new
        one, the old one closed. None without numbers."""
        given = getattr(self.services, "density", None)          # (a test's provider)
        if given is not None:
            return given
        numbers = getattr(getattr(self.services, "writer", None), "numbers", None)
        if numbers is None or not hasattr(numbers, "held_new"):
            return None
        held = self._best
        if held is not None and held[0] is numbers:
            return held[1]
        from app.services.density import Density
        provider = Density(numbers, self.language, settings=self.services.settings.get)
        if held is not None:
            held[1].close()
        self._best = (numbers, provider)
        return provider

    def _best_ask(self, view):
        """A view while the link shows: the ranks asked again (a move or a Done is a lookup there; a Generate or a
        mark the one walk)."""
        link = getattr(self, "best_link", None)
        if view is None or link is None or link.isHidden():
            return
        provider = self._best_provider()
        if provider is not None:
            provider.ask(view, self._best_relay.call)
    # --- end WL-5

    # --- W3.2 Q2: Goal's sheet at a title (Mado-SH) ------------------------------------------------------------ #
    def show_goal(self, work_id, found=None):
        """(Mado-SH) A search hit on a Goal title: Current, Goal's sheet opened (left open when it is) at the title's
        tile (`GoalSheet.show_work`), `found(parent, rect_of)` with the tile's place. -> False without the sheet."""
        if self.current_tab() != "current":
            self.show_tab("current")
        sheet = getattr(self, "goal_sheet", None)
        if sheet is None:
            return False
        tile = sheet.show_work(work_id)
        if tile is not None and found is not None:
            found(sheet.body, lambda: tile.geometry() if not sip.isdeleted(tile) and tile.isVisible() else None)
        return True
    # --- end W3.2 Q2
    # --- W3.2 P0: a language switch: the pages follow that language's library ---------------------------------- #
    def _ask_language(self, language, then):
        """(This thread.) Settings › Language moved: the services follow on a worker (`Services.language_changed`),
        told first which language was asked last (two quick switches: each worker follows the last). From now until the
        last switch asked has answered, the drag refuses with *Switching to …* (AD0-5): no move is painted that the
        language left could no longer write."""
        if language == self._language_asked:
            return
        self._language_asked = language
        self._asks += 1
        asked = self._asks
        # round 8 row 45 (P5): *Switching to …* held in the bar with its arc until the last switch asked has answered
        words = strings.LANGUAGE_SWITCHING.format(name=strings.LANGUAGE_NAMES.get(language, language))
        if qpress.begin(None, "language", busy=words, win=self) is None:
            self.say(words, hold="language")             # a second switch while one goes: the newest named
        s = self.services
        ask = getattr(s, "ask_language", None)
        if ask is not None:
            ask(language)
        if getattr(s, "library_for", None) is not None and self.moves is not None:
            self.moves.switching(strings.SWITCHING.format(name=strings.LANGUAGE_NAMES.get(language, language)))
        bridge.run_in_worker(s.language_changed, language, then=lambda switched: then(switched, asked),
                             failed=lambda info: self._switch_failed(info, asked))

    def _switch_failed(self, info, asked):
        applog.log("shell", f"the language switch: {info[1]}")
        self._library_switched((None, None), asked)

    def _library_switched(self, switched=None, asked=None):
        """(This thread, after `Services.language_changed`.) `switched`: the switch's own answer (reader, writer) —
        never the services' attributes, which a later switch may be changing on its worker (AD0-4). A live reader of
        the language asked for last, not shown yet, is shown: the old reader's bridge let go (a view it queued is
        dropped: `show_library` asks its language), the drag let go and its Undo with it (an Undo of the language left
        can never reach the new language's writer), the list's *saving…* and landing marks cleared (AD0-6), the
        language's fonts (AD0-11), the new reader and writer started — a drag controller of their own whenever there
        is a writer. A reader a later switch stopped already is never started. The last switch asked ends the
        *Switching…* refusal. Nothing once the quit began."""
        if self._quit is not None:
            return
        last = asked is None or asked == self._asks
        if last:
            p = self.presses.find("language")
            if p is not None and p.live():
                qpress.end(p, self, failed=isinstance(switched, tuple) and switched[0] is None)
        reader, writer = switched if isinstance(switched, tuple) else (None, None)
        if reader is not None and reader is not self._reader_shown and not _stopped(reader) and \
                getattr(reader, "language", None) == self._language_asked:
            self._show_switched(reader, writer)
        if last and self.moves is not None:
            if isinstance(switched, tuple) and reader is None:      # the new language's library couldn't be opened
                self.moves.switching(strings.LIBRARY_NOT_OPENED)
                self.say(strings.LIBRARY_NOT_OPENED)
            else:
                self.moves.switching(None)

    def _forget_picks(self):
        """LM11b AD-5: the picks are keyed p<piece id> (an episode's by its item id), and a store numbers its pieces from
        1 — each language's, and one rebuilt or reset (a new epoch): none carried onto another library's rows. A4B-2:
        every list of this window that picks (Current, Finished, Goal's sheet, New arrivals' tray — `rows._PICKERS`)."""
        from PyQt6 import sip
        from app.qt import rows
        self._epoch_shown = None
        for picker in list(rows._PICKERS):
            if not sip.isdeleted(picker) and picker.window() is self:
                picker.clear_picks()
        for page in self.page_widgets.values():         # nor the keyboard's row: a key pressed next would be another title's
            lst = getattr(page, "list", None)
            if isinstance(lst, rows.RowsView):
                lst.setCurrentIndex(QModelIndex())

    def _show_switched(self, reader, writer):
        self._reader_shown = reader
        self.language = getattr(reader, "language", None) or self.services.language
        old = getattr(self, "library_bridge", None)
        if old is not None:
            old.stop()
            old.deleteLater()
        moves, self.moves = self.moves, None
        if moves is not None:
            moves.close()                           # a drag running is let go
            self.toasts.close()                     # a move's toast and its Undo: the language left's
            moves.undo_key.setEnabled(False)        # (the window's own Ctrl+Z goes to the new controller's)
            moves.undo_key.deleteLater()
            moves.unwire()                          # a write still in hand past the switch's wait tells no one
            qpress.let_go(moves)                    # (its `_Resting` filters the list until it goes: Qt-C2)
        lst = getattr(self.page_widgets.get("current"), "list", None)
        if lst is not None and (lst.saving or lst.landing is not None):
            lst.saving, lst.landing = frozenset(), None     # AD0-6: never a mark of the language left on a row
            lst.viewport().update()
        self.moves_saving(False)                    # PS-A4: nor 届's wait (the writer let go never says it ended)
        if getattr(self, "mine", None) is not None:  # round 8 row 45: nor a pressed Mine now (its presses end)
            self.mine.settle_all()
        self._forget_picks()
        self._repair_line((strings.REPAIRING, self) if self._repairing() else None)     # REPAIR-3: this language's own
        self._repair_lost()
        self._follow_language_look()
        for page in self.page_widgets.values():     # ▶ opens a file of this language's library
            set_language = getattr(page, "set_language", None)
            if set_language is not None:
                if getattr(page, "language", None) != self.language:
                    set_language(self.language)     # (Settings has followed already, through its own handler)
            elif hasattr(page, "language"):
                page.language = self.language
        self.library_bridge = bridge.Bridge(library=reader, parent=self)
        self.library_bridge.library_changed.connect(self.show_library)
        self.library_bridge.library_changed.connect(self.search.library_moved)     # (the old one's went with it)
        if writer is not None:
            from app.qt import drag
            self.moves = drag.DragController(self, writer, reader)
            self.moves.start(on_worker=True)        # its first look at the store and its replay off this thread
            if getattr(self, "mine", None) is None:     # P4.1 WF (adversary N7): a window opened with no writer gets
                from app.qt import mine_actions         # Connect's actions with its first; one made already follows
                self.mine = mine_actions.MineActions(self)     # `win.moves` and the language at each call
        self._follow_covers(reader, writer)
        reader.start()
        self._follow_looks(writer)                  # --- SRC W1b: that language's source folders
        self.library_switched.emit()                # W-1: Settings' store rows follow the new bridge (`settings_store`)

    def _follow_covers(self, reader, writer):
        """W3.2 L3: the covers follow the library shown — its data folder, its writer and its drag controller (never the
        language left's: held there, they kept its reader and writer alive past the switch), its own fetcher (the old
        one stopped), its disk scan (once the first frame is out: until then the frame's own scan runs) and the look
        at each title that arrives or changes from now on (Hon a7)."""
        qcovers.stop_scan()
        qcovers.use_library(self.language, getattr(getattr(reader, "opener", None), "data_dir", None), writer, self,
                            self.moves)
        qcovers.follow(reader, self.language, writer)                   # Hon a7: what arrives from now on
        first_covers.read(self.language)
        if self._fetcher_for(reader, writer) is None and self._fetcher is not None:
            self._fetcher.stop(timeout=0)           # (no writer: nothing to record with, so no fetcher)
            if qcovers.fetcher() is self._fetcher:
                qcovers.use_fetcher(None)
            self._fetcher = None
        _follow_airing(reader, self._fetcher)       # 3.0.1 item 5: the reader asks the library's own fetcher
        if self._first_painted and writer is not None:
            qcovers.start_scan(getattr(reader, "opener", None), self.language, writer)

    def _follow_language_look(self):
        """AD0-11: the application's font for the language open (the CJK face), the theme and size as they are."""
        theme_name, text_size, language = style.current()
        if language == self.language:
            return
        script = self.services.settings.get().get("zh_script") if self.language == "zh" else None
        try:
            style.apply(QApplication.instance(), theme_name, text_size, self.language, script)
        except Exception as e:
            applog.log("shell", f"the look at the language switch: {e!r}")

    def _language_followed(self, switched, asked=None):
        """`Services.language_changed`'s answer (the duties' path): the library, then the level read again."""
        self._library_switched(switched, asked)
        self._read_level()
        if self.duties is not None:
            self.duties.pop.set_previews(None)             # W3.1b: never the last language's numbers
            self._previews_moved()
    # --- end W3.2 P0 ------------------------------------------------------------------------------------------------ #

    # --- W3.2 L3: online covers ------------------------------------------------------------------------------------ #
    def cover_fetcher(self):
        """The library's online covers (Q7's `covers_online.Fetcher`) for the window's language and writer as they stand:
        made again when either moved (a library or language switch; the old one stopped), None without a library or a
        writer. It reads `covers_download` from the settings in memory before every request: off, nothing leaves."""
        return self._fetcher_for(self.services.library, getattr(self.services, "writer", None))

    def _fetcher_for(self, library, writer):
        if library is None or writer is None:
            return None
        services = self.services
        f = getattr(self, "_fetcher", None)
        if f is not None and f.language == self.language and f.writer is writer:
            return f
        if f is not None:
            f.stop(timeout=0)
        from app.services import covers_online
        make = getattr(services, "cover_fetcher_factory", None) or covers_online.Fetcher
        f = self._fetcher = make(self.language, writer, settings=services.settings.get)
        f.data_dir = getattr(getattr(library, "opener", None), "data_dir", None) or f.data_dir   # disk first
        qcovers.use_fetcher(f, qcovers.resolver(getattr(library, "opener", None)))
        _follow_airing(library, f)                     # 3.0.1 item 5
        return f

    def ask_shown_covers(self):
        """The titles on screen now (the rows in view of Current, Finished and Needs you — whichever page shows: the
        switch lives on Settings — New arrivals, Goal's hand) asked online — after the switch is turned on, since rows
        already painted aren't painted again by it. -> how many were asked."""
        if self.cover_fetcher() is None:
            return 0
        refs = []
        for name in ("current", "finished", "needs"):
            lst = getattr(self.page_widgets.get(name), "list", None)
            model = lst.model() if lst is not None else None
            entries = getattr(model, "entries", None)
            if entries:
                vp = lst.viewport().rect()
                top, bottom = lst.indexAt(vp.topLeft()).row(), lst.indexAt(vp.bottomLeft()).row()
                top = max(0, top)
                bottom = len(entries) - 1 if bottom < 0 else bottom
                refs += [getattr(entries[i][1], "cover", None) for i in range(top, bottom + 1)]
        view = getattr(self.page_widgets.get("current"), "view_model", None)
        if view is not None:
            refs += [getattr(a, "cover", None) for a in getattr(view, "arrivals", ()) or ()]
            refs += list(getattr(view.goal, "cover_refs", ()) or ()) if view.goal is not None else []
        return qcovers.ask(refs)
    # --- end W3.2 L3

    def _warm_hidden_pages(self):
        """The hidden tabs' lists paint their first screen ahead, laid out as the shown list (`RowsView.warm_like`)."""
        shown = self.pages.currentWidget()
        like = getattr(shown, "list", None)
        for page in self.page_widgets.values():
            lst = getattr(page, "list", None)
            if lst is not None and page is not shown:
                lst.warm_like = like
                lst._rest()
    # --- end W2.2 ---------------------------------------------------------------------------------------------- #

    def _waiting_page(self, name):
        page = QWidget()
        page.setObjectName(f"page-{name}")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)                     # (W3.1a: its bottom edge spans the window)
        box.addStretch(1)
        title = QLabel(strings.TABS[name][0], page)
        title.setObjectName("pagetitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        failed = getattr(self.services, "library_failed", None)    # W3.2 P0: main couldn't open the library
        line = QLabel(failed if failed and name in screens.PAGES else strings.PAGE_WAITING, page)
        line.setObjectName("pagewaiting")
        line.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(title)
        box.addWidget(line)
        box.addStretch(1)
        return page

    def _build_bottom_band(self):
        """W3.1a: the bottom band's edge onto the content, baked, at the foot of every page (in its layout: never over
        a list), and — given a library — the Goal dock under Current's (a page of its own: no tab switch lays the
        other pages out again). -> the dock, or None."""
        dock = None
        for name, page in self.page_widgets.items():
            page.layout().addWidget(frame.EdgeStrip("bottom", page))
            if name == "current" and self.services.library is not None:
                dock = frame.GoalDock(page)
                dock.setVisible(False)                         # until the reader's first view says Goal
                page.layout().addWidget(dock)
        return dock

    def _build_footer(self):
        footer = style.styled(QWidget(), "footer")
        self.footer = footer
        row = QHBoxLayout(footer)
        row.setContentsMargins(16, 0, 16, 0)
        row.setSpacing(10)
        # The phase strip (Sonic, 2026-10-23): five circles first at the bottom left, lit by the work each stands for;
        # the status line beside it keeps only what no circle shows (Q5: `StatusService.leave_out`)
        self.phase = phase_strip.PhaseStrip(footer)
        self.phase.follow_presses(self.presses)
        # Alpha 3 (Sonic 2026-10-24, PROVISIONAL): a circle's press opens its settings — 順's only while Junban is here
        self.phase.opened.connect(self._circle_pressed)
        self.phase.asked.connect(self._circle_asked)       # try a9.1: its right-click's Show · Stop · Settings
        self.phase.pause_all.connect(self._pause_all)      # Mado-PZ2: a Shift-click on a circle (no extra bubble)
        self.phase.stops = self._circle_stops
        self.phase.can_show = self._circle_shows
        self.phase.set_opens(set(phase_strip.SETTINGS) - {phase_service.JUNBAN})
        paused = getattr(self.services, "paused", frozenset())
        if paused:                                         # Mado-PZ: kept across a restart, and said at the start
            self.phase.set_paused(paused)
            names = " · ".join(strings.PHASE_NAMES[c] for c in phase_service.CIRCLES if c in paused)
            QTimer.singleShot(0, lambda: None if sip.isdeleted(self) else
                              self.say(strings.PAUSED_AT_START.format(names=names)))
        bridge.run_in_worker(_junban_here, then=self._junban_found)
        row.addWidget(self.phase)
        # help cards (HC-2): one ? after the five circles opens their card — every lit circle with its *Why*
        from app.qt import help_card
        self.phase_help = help_card.help_mark("circles", footer)
        self.phase.set_help(self.phase_help)              # inside the strip: the bar's line keeps its own edge
        # W3.1a: one slot at the left (W31A-1, `_paint_slot`) — the failure line (and its ✕) while it applies, else
        # the update chip while it applies (`_attach_duties` puts it here), else the status line (the pulsing dot gave
        # way to the header's hairline: light never pulses)
        self.bar_line = ElidingLabel(footer)
        self.bar_line.setObjectName("barline")
        self.bar_line.setAccessibleName(strings.BAR_NAME)
        row.addWidget(self.bar_line, 1)
        self.bar_failure = ElidingLabel(footer)
        self.bar_failure.setObjectName("barfailure")
        self.bar_failure.setToolTip(strings.BAR_FAILURE_TIP)
        self.bar_failure.setVisible(False)
        row.addWidget(self.bar_failure, 1)
        # (a9.1: the failure line's *Open the logs folder* went — Settings › App › *Folders* is the one way to the logs,
        # and Send report carries them)
        self.bar_failure_cross = standing_qt.Cross(footer)       # round 8 row 54: the failure off the bar (still listed)
        self.bar_failure_cross.clicked.connect(self._failure_dismissed)
        self.bar_failure_cross.setVisible(False)
        row.addWidget(self.bar_failure_cross)
        self.bar_arc = qpress.BarArc(footer)              # round 8 row 45 (IK-2): a menu's press with nothing of its own
        row.addWidget(self.bar_arc)                       # ... on screen turns here, no words (hidden at rest)
        row.addStretch(0)                                # the room left of the marks while the chip holds the slot
        # (W31A-1's quiet marks ⇅ ⇄ went in alpha 3: the re-order's and Connect's lines are 順's and Anki Miner's hovers)
        self.tool_icons = tool_icons.ToolIcons(self, footer)    # try a9 #5: the open windows, each one click from back
        row.addWidget(self.tool_icons)
        # W3.1a: the corner — the emerald and *Anki · N waiting* (the AnkiWeb mark's words in its hover), then known
        self.anki_mark = frame.AnkiMark(footer)
        row.addWidget(self.anki_mark)
        self.known = frame.KnownCorner(footer)
        self.known.clicked.connect(self._known_clicked)    # Q30: a click syncs now
        self._known_relay = None
        self._known_press, self._known_answered = None, False     # round 8 row 45: the click's press, until its sync ends
        row.addWidget(self.known)
        self._logs_folder = None
        self.status_paints = {}             # row 7's statuses (the bar's lines, the journey dot) -> repaints (S19)
        return footer

    def _apply_sizes(self):
        """The fixed heights (the stylesheet carries the rest): the footer at the taskbar's height at every text size."""
        size = style.current()[1]
        self.footer.setFixedHeight(round(theme.size("footer", size)))
        self.wordmark.updateGeometry()
        self.search.restyle()                                  # --- W3.2 Q3: the cut and the stone × the text size
        self.add_stone.restyle()
        if self.dock is not None:                              # W3.1a: the dock's bar × the text size
            self.dock.apply_size()
        if getattr(self, "stats_page", None) is not None:      # (made at its first open)
            self.stats_page.restyle()
        duties = getattr(self, "duties", None)                 # (none yet on the first call)
        for part in (self.anki_mark, self.known) + ((duties.level,) if duties is not None else ()):
            part.updateGeometry()

    # --- tabs ------------------------------------------------------------------------------------------------- #
    def show_tab(self, name):
        if name not in self.tab_buttons or self.tab_buttons[name].isHidden():
            name = "current"
        button = self.tab_buttons[name]
        if not button.isChecked():
            button.setChecked(True)
        if name == "settings":
            self.mount_settings()                              # W3.3 P7: made the first time it shows
        elif name == "stats":
            self.mount_stats()
        self.vein.go(button)                                   # W3.1a: the vein travels; the page is there at once
        self.pages.setCurrentWidget(self.page_widgets[name])
        if getattr(self, "ready_screen", None) is not None:   # FIRST-START: the slab on the list tabs meanwhile
            self._reread_show()
        if self.services.library is not None:                 # W2.2: the other tabs' first screens, ahead
            self._warm_hidden_pages()
        if name == "needs":                                    # looked at: its failures stop counting, stay listed
            bridge.run_in_worker(self.services.status.mark_seen)
            if getattr(self, "needs_you", None) is not None:  # W3.2 Q5: and its own entries (the seen file, Connect's)
                self.needs_you.opened()
            if self.duties is not None:                       # W3.5: the update's own
                bridge.run_in_worker(self.services.updates.mark_seen)

    # --- FIRST-START (3.0.29): the getting-ready slab while an update reads every file again ------------------------ #
    def _reread_wire(self):
        """The scheduler's re-read heard on this thread (`gentle.on_reread`); one already on (the check ran before the
        window was built) shown at once. Nothing without a scheduler (a test's services, timers off)."""
        self._reread = None
        self._reread_anyway = False                       # *Open my list anyway ›* pressed: the list for this start
        self._reread_began = None
        self.ready_screen = None
        gentle = getattr(self.services, "gentle", None)
        if gentle is None:
            return
        from app.qt import getting_ready
        self._reread_heard = getting_ready.Heard(self)
        self._reread_heard.stage.connect(self._reread_stage)
        gentle.on_reread(self._reread_heard.stage.emit)
        stage = gentle.reread_stage()
        if stage is not None:
            self._reread_stage(stage)

    def _reread_stage(self, stage):
        """(The window's thread.) The re-read's stage: the slab made the first time, shown on the list tabs; its end
        gives way to the list by itself, with a toast of how long it took."""
        was, self._reread = self._reread, stage
        if stage is not None and self.ready_screen is None:
            self._reread_began = time.monotonic()
            self._make_ready_screen()
        if self.ready_screen is not None:
            if stage is None:
                self.ready_screen.stop()
            else:
                self.ready_screen.show_stage(stage)
                self.ready_screen.start()
        self._reread_show()
        if stage is None and was is not None and self._reread_began is not None:
            from app.qt import getting_ready
            self.toasts.show(strings.READY_DONE.format(took=getting_ready.say_took(time.monotonic()
                                                                                    - self._reread_began)))

    def _make_ready_screen(self):
        from app.qt import getting_ready
        from app.services import setup_load
        from app import __version__
        chores = getattr(self.services, "chores", None)
        log = chores.index_log() if chores is not None and hasattr(chores, "index_log") else None
        since = time.time_ns()                            # an earlier run's log is never this one's count
        self.ready_screen = getting_ready.GettingReady(__version__, count=lambda: setup_load.read_count(log, since),
                                                       run=bridge.run_in_worker, parent=self.pages)
        self.ready_screen.settings.connect(lambda: self._reread_to_side("settings"))
        self.ready_screen.tools.connect(lambda: self._reread_to_side("tools"))
        self.ready_screen.anyway.connect(self._reread_open_anyway)
        self.ready_screen.resume.connect(lambda: self.set_paused(
            getattr(self.services, "paused", frozenset()) - {phase_service.SURASURA}))
        self.ready_screen.set_paused(getattr(self.services, "paused", frozenset()))
        self.pages.addWidget(self.ready_screen)

    def _reread_to_side(self, side):
        """*⚙ Settings* / *Tools* on the slab: the Settings page on that side (both work while the re-read runs)."""
        self.show_tab("settings")
        page = getattr(self, "settings_page", None)
        if page is not None and hasattr(page, "set_side"):
            page.set_side(side)

    def _reread_open_anyway(self):
        self._reread_anyway = True
        self._reread_show()

    def _reread_show(self):
        """The slab in the list tabs' place while the re-read runs (not after *Open my list anyway ›*); Settings is
        always Settings."""
        if self.ready_screen is None:
            return
        tab = self.current_tab()
        on = self._reread is not None and not self._reread_anyway and tab != "settings"
        target = self.ready_screen if on else self.page_widgets.get(tab)
        if target is not None and self.pages.currentWidget() is not target:
            self.pages.setCurrentWidget(target)

    def current_tab(self):
        for name, b in self.tab_buttons.items():
            if b.isChecked():
                return name
        return "current"

    # --- FREEZE-MEASURE: what a held line says (`app/services/held.py`) ------------------------------------------- #
    def _held_page(self):
        """The page showing (Settings with its lit section), and a modal window over it by its class."""
        tab = self.current_tab()
        page = self.settings_page if tab == "settings" else None
        if page is not None:
            lit = [section for section, b in page.nav.items() if b.isChecked()]
            if lit:
                tab = f"settings › {lit[0]}"
        modal = QApplication.activeModalWidget()
        return tab if modal is None else f"{tab} (under {type(modal).__name__})"

    def _held_machine(self):
        """gentle's state: one job at a time (and why) or side by side, and the CPU's busy share."""
        g = self.services.gentle
        if g is None:
            return None
        share = g.busy_share
        return (f"gentle: {f'one job at a time ({g.why})' if g.gentle else 'side by side'}"
                + (f", CPU {share:.0%}" if share is not None else ""))

    def _held_jobs(self):
        """The kinds of the registry's running jobs (the watcher's thread too: the registry's own lock)."""
        return tuple(v.kind for v in self.services.registry.live()
                     if v.state in (jobs_module.RUNNING, jobs_module.CANCELLING))

    # --- the bottom bar --------------------------------------------------------------------------------------- #
    def _poll_status(self):
        self.held.beat()                                   # FREEZE-MEASURE: a beat this late ends a hold (its line)
        try:
            self.services.status.poll()                    # a stat; a refresh, when due, runs on a worker
        except Exception as e:
            applog.log("shell", f"status poll: {e}")
        owed = self._owed_line()
        if owed != self._owed:                             # (the poll's beat: in memory, painted on a change only)
            self._owed = owed
            self.show_status(self.services.status.snapshot())
        if getattr(self, "needs_you", None) is not None:   # NEEDS-LATE: what Connect asks, its line standing still
            self.needs_you.feed_in()

    def _owed_line(self):
        """A word marked by hand owes a new list: in a few words when it comes, that it is being made, or that nothing
        will make it by itself (`JourneyKeeper.owed`); "" when none is owed."""
        owed = getattr(getattr(self.services, "replan", None), "list_owed", None)
        why, minutes = (owed() or (None, 0)) if owed is not None else (None, 0)
        return strings.LIST_OWED[why].format(n=minutes) if why else ""

    def show_status(self, snap):
        lines = (self._quit_line,) if self._quit == "waiting" else snap.lines     # E20: one line says so
        self._busy = bool(lines)
        self._paint_progress()
        bar = getattr(snap, "bar_lines", None)
        self._status_line = " · ".join(lines if self._quit == "waiting" else          # (first: a job's line never cuts it off)
                                       (*([self._owed] if self._owed else ()), *(lines if bar is None else bar)))
        if not (self._saying() or self._holds) or self._quit == "waiting":     # (a line said keeps the slot: `say`)
            self.bar_line.set_full(self._status_line)
        failure = snap.failure or ""
        if failure and self._failure_key(snap) == self._failure_hidden:
            failure = ""                                  # round 8 row 54: ✕ took it off (the service's next snapshot too)
        self.bar_failure.set_full(strings.BAR_FAILURE_PREFIX + failure if failure else "")
        self.bar_failure.setToolTip(strings.BAR_FAILURE_TIP + ("\n\n" + failure if failure else ""))
        logs_before, self._logs_folder = self._logs_folder, snap.logs
        self._status_snap = snap
        self.phase.set_status(snap)
        self._look_for_anki()                              # Kantan-B1 (B3): a deck to pick waits: does Anki answer?
        self._paint_slot()
        if self.anki_mark.set_ankiweb(snap.ankiweb):           # W3.1a: the AnkiWeb mark's words, in the emerald's hover
            self.status_paints[self.anki_mark] = self.status_paints.get(self.anki_mark, 0) + 1
        if self.anki_mark.set_waiting(getattr(snap, "backlog", None)):     # W31A-2: *Anki · N waiting*
            self.status_paints[self.anki_mark] = self.status_paints.get(self.anki_mark, 0) + 1
            if self.settings_page is not None:                             # S12: *Waiting at most*'s *N now*
                self.settings_page.waiting_seen.emit(self.anki_mark.waiting)
        if self.duties is not None:
            self._paint_journey_dot()
        needs_page = self.page_widgets.get("needs")
        if hasattr(needs_page, "set_failures"):
            needs_page.set_failures(snap.needs_you)
        if getattr(self, "needs_you", None) is not None:          # W3.2 Q5: Connect's line moved: its entries may have
            self.needs_you.connect_in(snap.connect)
            self.needs_you.backlog_in(getattr(snap, "backlog", None))     # ONB-4: *Ready for more?* reads it
        if self.duties is not None and bool(logs_before) != bool(snap.logs):
            self._show_update(self.duties.update_state, force_cards=True)     # the cards' *Open the logs folder*
        self._paint_needs()

    def _presses_changed(self, press):
        from PyQt6 import sip
        if sip.isdeleted(self.progress):                # (an answer coming in after the window closed paints nothing)
            return
        if self._paint_progress() and press.state == press_service.QUEUED:
            self.progress.repaint()                     # R-2: a press's hairline in the frame of the press, before its
                                                        # work is handed over (not at the next frame)

    def _paint_progress(self):
        """W3.1a: the header's hairline — Generate's share while it has one, else whole and quiet while any job runs.
        -> True when it changed."""
        return self.progress.set(self._busy or self.presses.any_live(), self._share)

    def say(self, text, hold=None):
        """A line for the bar that answers what the user just did (a file ▶ couldn't open, the journey's absence, a
        move the store placed elsewhere): it takes the footer's slot for `DRAG["message-ms"]`, over the update chip and
        the failure line, then the slot is as it was (AD-7: said into a hidden line, it was never seen). `hold`: a live
        press's key (round 8 row 45) — the line keeps the slot until `unsay(hold)`."""
        self.bar_line.set_full(text)
        if hold is not None:
            self._holds[hold] = text
            self._paint_slot()
            return
        self._message_until = time.monotonic() + theme.DRAG["message-ms"] / 1000.0
        if getattr(self, "_message_timer", None) is None:
            self._message_timer = QTimer(self)
            self._message_timer.setSingleShot(True)
            self._message_timer.timeout.connect(self._paint_slot)
        self._message_timer.start(theme.DRAG["message-ms"] + 1)
        self._paint_slot()

    def unsay(self, key):
        """A press's held line let go: the newest line still held, else a line said meanwhile, else the slot as it was."""
        if self._holds.pop(key, None) is None:
            return
        if not self._saying():
            self.bar_line.set_full(self._held_or_status())
        self._paint_slot()

    def _held_or_status(self):
        held = list(self._holds.values())
        return held[-1] if held else getattr(self, "_status_line", "")

    def _saying(self):
        until = getattr(self, "_message_until", None)
        return until is not None and time.monotonic() < until

    def _paint_slot(self):
        """W31A-1: the footer's one slot — the failure line (and its ✕) while it applies, else the update chip while it
        applies, else the status line (always the line while the close waits: E20's one line); each part shown or
        hidden only when that changed (S19). A line just said (`say`) holds the slot for a few seconds over both."""
        saying = self._saying()
        if not saying and getattr(self, "_message_until", None) is not None:
            self._message_until = None               # the line said has had its time: the status line is back (or a
            self.bar_line.set_full(self._held_or_status())       # live press's held line)
        saying = saying or bool(self._holds)
        failure = bool(self.bar_failure.full()) and self._quit != "waiting" and not saying
        d = self.duties
        update = d is not None and d.update_applies and not failure and self._quit != "waiting" and not saying
        parts = [(self.bar_failure, failure, self.status_paints), (self.bar_failure_cross, failure, self.status_paints),
                 (self.bar_line, not failure and not update, self.status_paints)]
        if d is not None:
            # Kantan-T (PROVISIONAL): the chip is the way back to a hidden sheet's *Cancel* / *Stop it* — its ✕ (*Later*
            # for this run) with an offer only, never while the update downloads or waits
            runs = d.update_state is not None and d.update_state.state in ("downloading", "waiting")
            parts += [(d.update_mark, update, d.paints), (d.update_cross, update and not runs, d.paints)]
        for part, shown, paints in parts:
            if part.isHidden() == shown:
                part.setVisible(shown)
                paints[part] = paints.get(part, 0) + 1

    # --- round 8 row 54: the standing lines' ✕ (app/services/standing.py) -------------------------------------- #
    @staticmethod
    def _failure_key(snap):
        failure = snap.failure if snap is not None else None
        if not failure:
            return None
        return getattr(snap, "failure_key", None) or standing_service.failure_key(None, failure)

    def _failure_dismissed(self):
        """✕ on the bar's failure line: off the bar now, for this session, still listed in Needs you; a newer failure
        shows again (the status service's `dismiss_failure`, on a worker)."""
        key = self._failure_key(self._status_snap)
        if key is None:
            return
        self._failure_hidden = key
        self.bar_failure.set_full("")
        self._paint_slot()
        bridge.run_in_worker(self.services.status.dismiss_failure, key,
                             failed=lambda info: applog.log("shell", f"the failure's ✕: {info[0]!r}"))

    def _update_dismissed(self):
        """✕ on the update chip: hidden for this session (*Later* for this run) until its version or state changes."""
        d = self.duties
        if d is None or d.update_state is None:
            return
        self.standing.hide(d.module.update_mark_key(d.update_state))
        d.update_applies = False
        self._paint_slot()

    def _state_dismissed(self, key):
        """✕ on a page's read-only line: hidden on every page for this session, until its reason changes."""
        self._repair_line(None)                         # REPAIR-3: (why the last one didn't finish goes with it)
        self._lost.pop(self.language, None)
        self._repair_lost()
        if key and self.standing.hide(key):
            for page in self.page_widgets.values():
                if isinstance(page, screens.Page):
                    page.paint_state()

    # --- REPAIR-3: *Repair* on the read-only line ---------------------------------------------------------------- #
    def _repair(self, button):
        """*Repair* pressed: every page's line says so in the frame of the press, the button's arc turns, and the
        store's helper mends the library in a process of its own (`chores.repair_library`, on the press's worker)."""
        language = self.language
        if self._repairing():
            return
        s = self.services                   # the workers that keep a handle while they wait: each lets it go (the reader's
        for one in (s.library, getattr(s.writer, "numbers", None), self.looks, self.search.searcher):  # and the writer's
            if hasattr(one, "let_handle_go"):                       # own threads ask the store every few seconds, and
                one.let_handle_go()                                 # let go as they do: `StoreOpener.check`)
        from app.services import chores

        going = threading.Event()
        self.closing.connect(going.set)                 # (the window closes: the helper goes on, the next start tells it)

        def not_yet(why):
            if language == self.language:
                self._repair_line((strings.REPAIR_NOT[why], None))
            else:
                self.toasts.show(self._of_language(language, strings.REPAIR_NOT[why]), long=True)

        def ended(answer):
            if answer is None:
                return
            if answer["why"]:
                not_yet(answer["why"])
            elif language == self.language:
                self._repair_line((strings.REPAIRING, None))        # (until the view of the mended library is here)
                self.services.library.refresh(mode=True)
            if answer["note"] is not None:              # (none: told already, or the next start tells it)
                self._say_repaired(language, answer["note"])

        def failed(info):
            applog.log("shell", f"Repair: {info[0]!r}")
            not_yet("failed")
        press = qpress.run(button, ("repair", language), chores.repair_library, language, self.services.registry,
                           going.is_set, then=ended, failed=failed, win=self)
        if press is not None:
            self._repair_line((strings.REPAIRING, button))

    def _repairing(self):
        press = self.presses.find(("repair", self.language))
        return press is not None and press.live()

    def _repair_line(self, said):
        """What every page's read-only line says of a Repair: (words, the button whose press runs or None),
        or None (the line as it is)."""
        for page in self.page_widgets.values():
            if isinstance(page, screens.Page) and page.repair_said != said:
                page.repair_said = said
                page.paint_state()

    def _say_repaired(self, language, note):
        """What a Repair did, in a toast (once: `library_store.take_repair_note`), its language named when another is
        open now. What it couldn't bring back stands on every page's line too, until its ✕."""
        words, lost = strings.repaired(note), note.get("lost") in ("since", "marks", "order")
        self.toasts.show(self._of_language(language, words), long=lost,
                         tip=strings.REPAIRED_TIP if note.get("aside") else None)
        self._lost.pop(language, None)
        if lost:
            self._lost[language] = words
        self._repair_lost()

    def _of_language(self, language, words):
        return words if language == self.language else f"{strings.LANGUAGE_NAMES.get(language, language)} · {words}"

    def _repair_lost(self):
        """What a Repair couldn't bring back in the language open now, on every page's line until its ✕."""
        words = self._lost.get(self.language)
        for page in self.page_widgets.values():
            if isinstance(page, screens.Page) and page.repair_lost != words:
                page.repair_lost = words
                page.paint_state()

    def show_needs_repair(self):
        """A move refused on a library that needs a repair: its line, hidden by ✕, stands again with *Repair*."""
        if self.standing.only(standing_service.READ_ONLY, ()):
            for page in self.page_widgets.values():
                if isinstance(page, screens.Page):
                    page.paint_state()
    # --- end REPAIR-3

    def _keep_waiting(self):
        """✕ or *Keep waiting* on the offline line: the folders it names hidden now, and kept in the seen file (a
        worker) — hidden across restarts until each is back, then asked again the next time it goes."""
        keys = tuple(k for k, _path, _n in self._offline_shown())
        if not keys:
            return
        self.offline_hidden.update(keys)
        self._show_offline()
        bridge.run_in_worker(standing_service.keep, self.language, keys,
                             failed=lambda info: applog.log("shell", f"the offline line's ✕: {info[0]!r}"))

    def _offline_answered(self, name):
        """The offline line's answers: *Keep waiting* (the ✕ in words) — its folders are only away (an unplugged
        drive, a NAS down). A folder that is GONE has *Needs you*'s card instead (T6: *Find its new folder…* · *Stop
        reading it* · *Keep waiting*; its episodes always stay, SRC-8), so this line offers no "they're gone"."""
        if name == "keep":
            self._keep_waiting()

    def keep_waiting_for(self, paths):
        """T6: *Keep waiting* on a gone folder's *Needs you* card — the offline line's own dismissal (its key in the
        seen file, on a worker): the card and 届's amber go now, until the folder is back; gone again later, it asks
        again."""
        keys = tuple(standing_service.offline_key(p) for p in paths or () if p)
        if not keys:
            return
        self.offline_hidden.update(keys)
        self._show_offline()
        bridge.run_in_worker(standing_service.keep, self.language, keys,
                             failed=lambda info: applog.log("shell", f"a gone folder's Keep waiting: {info[0]!r}"))

    def _circle_pressed(self, circle):
        """A phase circle pressed: what it runs by itself paused, or resumed (Mado-PZ, a tester's ask; it replaces alpha
        3's settings, now in its right-click with *Show*) — or, while it is amber, where its decision is, that row
        highlighted (a7, Sonic 2026-10-29: "If yellow i would expect it to let me go somewhere to make a decision that
        is highlighted"; `PhaseStrip.go`): *Needs you* at the first card of its kinds (a gone folder, Anki Miner's
        episodes waiting on you, Anki asking for you), or 順's window at its control (a deck to pick, an unfinished
        reorder's Undo). Each shows at once (the press rule's one-frame case: no pending mark)."""
        go = self.phase.go(circle)
        if go is not None and go.place == "needs" and getattr(self, "needs_you", None) is not None:
            self.show_tab("needs")
            self.needs_you.reveal_first(go.at)            # (at its card, not only the page)
            return
        if go is not None and go.place == "junban":
            if self._open_junban(go.at):
                return
        if go is None:                                     # (a decision's press never pauses, its place or not)
            self._toggle_pause(circle)

    # --- Mado-PZ: one click pauses what a circle runs by itself ----------------------------------------------------- #
    def _toggle_pause(self, circle):
        paused = getattr(self.services, "paused", frozenset())
        self.set_paused(paused - {circle} if circle in paused else paused | {circle})

    def _pause_all(self, circle):
        """Mado-PZ2 (Sonic 2026-11-19): a Shift-click on `circle`, or its right-click's *Pause all* / *Resume all* — what
        the click does to that circle, done to all five: `circle` paused, every circle resumed; else every one paused."""
        paused = getattr(self.services, "paused", frozenset())
        self.set_paused(frozenset() if circle in paused else frozenset(phase_service.CIRCLES))

    def set_paused(self, circles):
        """The circles paused now (the map's one model, `Services.set_paused`): painted on the press, before anything
        else; a circle paused now has what runs by itself stopped at its next safe point (its Stop: *Stopping…* while
        it ends, a job you asked for left running); a resumed one's waiting work asked again on a worker."""
        circles = frozenset(circles)
        before = getattr(self.services, "paused", frozenset())
        if circles == before:
            return
        self.phase.set_paused(circles)
        if getattr(self, "ready_screen", None) is not None:
            self.ready_screen.set_paused(circles)   # NEEDS-TRUE: *Getting your library ready* says it waits, or goes on
        resumed = self.services.set_paused(circles)
        for circle in phase_service.CIRCLES:
            if circle in circles - before:
                self._stop_circle(circle, automatic=True)
        needs_you = getattr(self, "needs_you", None)
        if needs_you is not None:
            needs_you.lining_moved()                # *Line it up*'s pressed line says it is paused, or goes on
        if resumed:
            bridge.run_in_worker(self.services.resumed, resumed,
                                 failed=lambda info: applog.log("shell", f"a resume's looks: {info[0]!r}"))

    def _open_junban(self, at=None):
        """順's window, opened or brought to the front — at its control `at` (a7), if any. -> whether it opened."""
        from app.qt import windows
        opener = next((op for op in windows.OPENERS if op.name == "junban"), None)
        if opener is None:
            return False
        win = windows.launch(self, opener)
        if win is not None and at is not None and hasattr(win, "highlight"):
            win.highlight(at)
        return True

    # --- try a9.1 (Sonic's report: "junban and anki miner are spinning but i don't know what they are doing") ------- #
    def _circle_asked(self, circle, what):
        """A circle's right-click menu: *Show* where its work is seen (else its settings), *Stop* it, its *Settings*."""
        if what == "pause":                                # Mado-PZ: *Pause* / *Resume*, as a click
            self._toggle_pause(circle)
            return
        if what == "pause_all":                            # Mado-PZ2: *Pause all* / *Resume all*, as a Shift-click
            self._pause_all(circle)
            return
        if what == "show" and self._show_circle(circle):
            return
        if what == "stop":
            self._stop_circle(circle)
            return
        if circle in self.phase.opens:
            self.open_setting(phase_strip.SETTINGS[circle])

    def _mining_now(self):
        """The episode Connect is making cards for, as its feed's last look has it (in memory, no read): (file id, its
        feed Item), or None."""
        try:
            items = connect_feed(self.language, self.services.settings).latest().items or {}
        except Exception:
            return None
        return next(((i, it) for i, it in items.items() if it.kind == "mining"), None)

    def _circle_shows(self, circle):
        """Whether `circle`'s work has a place to be seen now: an episode Connect is mining; 順's window (Junban here)."""
        if circle == phase_service.JUNBAN:
            return phase_service.JUNBAN in self.phase.opens
        return circle == phase_service.MINER and self._mining_now() is not None

    def _show_circle(self, circle):
        """Where `circle`'s running work is seen: Anki Miner — the title it makes cards for, in its list, washed (its
        Stop is on that row); 順 — its window. -> whether it showed something."""
        if circle == phase_service.JUNBAN:
            return self._open_junban()
        if circle != phase_service.MINER:
            return False
        got = self._mining_now()
        if got is None:
            return False
        for name in ("current", "finished"):
            lst = getattr(self.page_widgets.get(name), "list", None)
            key = lst.key_of(got[0]) if hasattr(lst, "key_of") else None
            if key is not None:
                self.search.show_row(name, key)
                return True
        self.show_tab("current")
        return True

    def _circle_stops(self, circle):
        """Whether `circle`'s work can be stopped now: Anki Miner's episode before its cards are named (its row's
        *Stop*, `actions.stoppable`), else a job of the circle's a Stop may cancel (`phase.stoppable`)."""
        if circle == phase_service.MINER:
            got = self._mining_now()
            if got is not None and got[1].stoppable and not got[1].stopping and getattr(self, "mine", None):
                return True
        live = [v for v in self.services.registry.live()          # (ARR-PAUSE: one its pause holds runs nothing to stop)
                if (v.state, v.reason) != (jobs_module.WAITING, strings.PAUSED_HELD)]
        return bool(phase_service.stoppable(live, circle))

    def _stop_circle(self, circle, automatic=False):
        """*Stop* from a circle's menu: Anki Miner's episode through its row's own Stop (*Stopping…* on the row and in
        the hover; refused once its cards are named, the bar says why); a cancellable job through its own cancel.
        `automatic` (a pause, Mado-PZ): only what started by itself; Connect's episode is cut by Connect at its watch's
        next look (`runner.Steps.paused`), kept to go on from its step — never the row's Stop, which waits for a new
        ask (train 45's intent keeper #1)."""
        if circle == phase_service.MINER:
            if automatic:                                  # a pause: Connect cuts the episode itself, resumably —
                return                                     # never the row's Stop (it would wait for a new ask)
            got = self._mining_now()
            if got is not None and got[1].stoppable and not got[1].stopping and getattr(self, "mine", None):
                from app.qt import rows as qrows
                self.mine.stop(qrows.Ask(got[0], (got[0],), None, got[1].job))
                return
        for job_id in phase_service.stoppable(self.services.registry.live(), circle, automatic=automatic):
            self.services.registry.cancel(job_id)

    def _junban_found(self, here):
        """Alpha 3: 順's circle opens Junban's settings once Junban is found (`_junban_here`, a worker's file look)."""
        from PyQt6 import sip
        if here and not sip.isdeleted(self.phase):
            self.phase.set_opens(self.phase.opens | {phase_service.JUNBAN})

    def _status_mark(self, label, text, tip):
        """One of row 7's statuses (the journey dot; the re-order's and Connect's lines are the phase strip's hovers
        since alpha 3): shown while it has a value, repainted only when its own value (or its tooltip) changed (S19) —
        another field's change leaves it as it is."""
        text = text or ""
        if label.text() == text and label.isHidden() != bool(text) and label.toolTip() == (tip if text else ""):
            return
        label.setText(text)
        label.setToolTip(tip if text else "")
        label.setVisible(bool(text))
        self.status_paints[label] = self.status_paints.get(label, 0) + 1

    def _connect_fault(self):
        """A7N-3 (Sonic 2026-10-30): Connect's own Generate failed — its *Needs you* card (`feed.FAULT_KINDS`) makes ス
        red with its words, as a Generate you start does: looked at, still said in the hover (no longer red); gone with
        the card (fixed at Connect's next run, dismissed, *Not now*). The part is the need's own, at its time: the
        same failure again (Connect reopens it, a new `at`) is news again, red, whatever its words."""
        from app.connect import feed as connect_feed
        fault = next((e for e in self.needs_you.shown_entries()
                      if (e.data or {}).get("connect") and e.kind in connect_feed.FAULT_KINDS), None)
        key = f"connect-fault:{fault.key}:{fault.data.get('at')}" if fault is not None else None
        before = getattr(self, "_connect_fault_key", None)
        if before is not None and before != key:
            self.phase.set_extra(phase_service.SURASURA, before)
        if key is not None:
            self.phase.set_extra(phase_service.SURASURA, key, "failed", fault.title)
        self._connect_fault_key = key

    def _first_cards_circle(self):
        """Kantan-B2b (Sonic 2026-11-19: nothing mines until the yes; PROVISIONAL): while setup's *Make cards for your
        first 20 episodes?* stands on *Needs you* — asked, or after its *Not now* — 鉱 is amber and its press opens that
        card (a7: a decision waiting). Gone with the card (the yes). `set_extra` repaints only on a change (S19)."""
        listed = any(e.kind == "first-cards" for e in self.needs_you.shown_entries())
        if listed:
            self.phase.set_extra(phase_service.MINER, "first-cards", "needs", strings.PHASE_FIRST_CARDS,
                                 FIRST_CARDS_GO)
        else:
            self.phase.set_extra(phase_service.MINER, "first-cards")

    def _paint_needs(self):
        """The Needs you tab: shown while anything is listed, its badge the unseen entries (the bar's failures, the
        library's, the update's cards)."""
        snap = self._status_snap
        entries = snap.needs_you if snap is not None else ()
        listed = len(entries) + self._library_needs          # W2.2: the library's entries count too
        unseen = sum(1 for e in entries if not e.seen) + self._library_needs
        if getattr(self, "needs_you", None) is not None:      # W3.2 Q5: the page's entries (the bar's failures among
            listed, unseen = self.needs_you.counts()          # them) are what it lists and counts
        if self.duties is not None:                           # W3.5: the update's cards
            more, more_unseen = self.duties.cards.counts()
            listed, unseen = listed + more, unseen + more_unseen
        needs = self.tab_buttons["needs"]
        name = strings.TABS["needs"][0]
        if needs.count != unseen:
            needs.set_name(name, unseen, badge=True)
        needs.setVisible(listed > 0)
        if listed == 0 and needs.isChecked():
            self.show_tab("current")

    def _settings_held(self, held):
        """The changes can't be written (as while another program holds settings.json): said until they are."""
        if held:
            unread = getattr(self.services.settings, "unread", False) is True
            self.say(strings.SETTINGS_UNREAD if unread else strings.SETTINGS_HELD, hold="settings")
        else:
            self.unsay("settings")

    def _settings_read_at_last(self):
        """settings.json, closed since the start, is read: what waited for it starts (`start_duties`)."""
        self._waits_for_settings = False
        self.start_duties()
        self._start_looks()

    def _follow_late_settings(self):
        """SETTINGS-KEEP: settings.json was closed as Surasura started and is read now: what the window and its services
        made from the defaults follows it — the circles paused, the text size, the score, *Spoilers*, the library."""
        from app import settings_manager
        s = self.services.settings.get()
        self.services.paused = settings_manager.paused(s)
        self.phase.set_paused(self.services.paused)
        if s.get("text_size") in theme.TEXT_SIZES and s.get("text_size") != style.current()[1]:
            self._apply_look(s.get("text_size"))
        self.score_changed(s.get("known_score"))
        self.spoilers_changed(s)
        self.services.language = s.get("target_language") or "ja"      # (the duties, made next, are for it)
        self._ask_language(self.services.language, self._library_switched)                 # (nothing when it is open)

    def _settings_written(self, keys):
        if "app_motion" in keys:
            motion.clock().mode.set_setting(self.services.settings.get().get("app_motion"))
        if "covers_download" in keys:                   # --- W3.2 L3: turned on, what is on screen now is asked
            qcovers.ask_again()                         # (titles dropped while it was off too: N1)
            self.ask_shown_covers()
            moved = getattr(self._reader_shown, "airing_moved", None)
            if moved is not None:                       # alpha 9 (L1): AniList's *Still asking* follows the switch
                moved()
        if "connect_enabled" in keys or "logic.automation" in keys:     # Connect's tick is skipped while off (its
            # switch or D29's automation, `connect_on`: P4.1 WF, review B1): its line asked now
            refresh = getattr(self.services.status, "refresh_soon", None)
            if refresh is not None:
                refresh("connect")
        if {"connect_enabled", "logic.automation", "connect_anki_miner_path"} & set(keys or ()):
            self._path_repaint()                        # the cards step's press follows its switches (Mado-EZP)
        if "connect_video_folders" in keys and self.looks is not None:      # VIDEO-FOUND: ▶ reads them, Connect on or off
            self.looks.look_for_videos()
        if {"youtube_risk_acknowledged", "bilibili_risk_acknowledged", "bilibili_cookies"} & set(keys or ()):
            from app.qt import settings_store           # ticked, wherever it was (`online._asks`): a card pressed on the
            #                                             journey that waited for it is made now
            settings_store.kick_on_tick(self.services.settings, self)
        if {"anki_sync_decks", "anki_sync_fields"} & set(keys or ()) and self.services.automation is not None:
            self.services.automation.decks_changed()    # *N waiting* read again for the decks now chosen (#SYQF6C)
        if self.duties is not None:
            self._duty_settings(keys)
            if "logic.automation" in keys:
                self._read_d29()                        # the dot's tooltip follows D29
        elif "target_language" in keys:                 # --- W3.2 P0: before the duties, the library follows alone
            self._ask_language(self.services.settings.get().get("target_language") or "ja", self._library_switched)
        if self._waits_for_settings and not self.services.settings.unread:
            self._settings_read_at_last()

    def _read_d29(self):
        """D29 for the dot, read on a worker (the settings service's lock and copy stay off this thread); the dot
        repaints from it when it comes."""
        self._d29_asked += 1
        asked = self._d29_asked
        settings = self.services.settings
        read = settings.automation if hasattr(settings, "automation") else (lambda: True)
        bridge.run_in_worker(lambda: (asked, read()), then=self._d29_read,       # (a slot: none once the window is gone)
                             failed=lambda info: applog.log("shell", f"the automation switch: {info[1]}"))

    def _d29_read(self, answer):
        asked, on = answer
        if asked != self._d29_asked:
            return                                      # a newer read is on its way
        self._d29 = bool(on)
        d = self.duties
        if d is not None and d.generate_state is not None:          # FRICTION-WINDOW L2: Generate's look and the ▾
            d.generate.show_state(d.generate_state, self._d29)      # follow the switch
            self._paint_level()
        if self.duties is not None and self._status_snap is not None:
            self._paint_journey_dot()

    def _journey_owed(self):
        """The journey's sentences catching up: the bar's last snapshot says a Generate is owed AND there is a journey
        to catch up (its *Journey ↗* shown). Fresh-U row 16: on a first start, behind setup, the store's order moved
        before any Generate, so an empty window said *Your journey's sentences are catching up* with no journey."""
        snap = self._status_snap
        return bool(snap is not None and snap.journey and self.duties.journey_button.isEnabled())

    def _paint_journey_dot(self):
        """The journey dot from the bar's last snapshot; its tooltip promises a Generate by itself only while D29 is on
        (the keeper runs one), else says to press Generate — D29 as last read on a worker (`_read_d29`)."""
        self._status_mark(self.duties.journey_dot, strings.JOURNEY_DOT if self._journey_owed() else "",
                          strings.JOURNEY_DOT_TIP if self._d29 else strings.JOURNEY_DOT_TIP_PRESS)
        self._paint_level()                                    # W3.1a: the dot is a mark on the ▾ too

    def open_logs(self, folder=None, control=None, key="open:logs"):
        """*Open the logs folder*: `folder`, else — while the bar's failure is an update's with a report — the report's
        folder (written beside the install, not in the logs folder), else the logs folder. Round 8 row 45: a press
        (`press.open`) — `control` turns its arc (none: the bar's), the folder opens on a worker (it can take a
        moment), a second press meanwhile does nothing (`key`: a card's own, so a card rebuilt meanwhile turns it
        again). -> the press, or None."""
        folder = folder or self._report_folder(getattr(self._status_snap, "failure", None)) or self._logs_folder
        if not folder:
            return None
        return qpress.open(self, folder, control=control, key=key)

    def _report_folder(self, text):
        """The folder of the update report behind the update failure reading `text`, or None."""
        d = self.duties
        if not text or d is None or d.update_state is None:
            return None
        report = next((f.report for f in d.update_state.needs_you if f.text == text), None)
        return os.path.dirname(report) if report else None

    # --- W3.5: the dashboard's duties (rows 2, 4, 5) ----------------------------------------------------------- #
    def start_duties(self):
        """After the first paint (`main` connects it to `first_frame`): the duties made on a worker unless given, their
        controls attached, then started on a worker. Once."""
        if self._duties_asked:
            return
        settings = self.services.settings
        if getattr(settings, "unread", False) is True:         # SETTINGS-KEEP: no setup over a finished profile, nothing
            self._waits_for_settings = True                    # by itself on the defaults: once the file is read
            self._settings_held(True)
            return
        self._duties_asked = True
        if getattr(settings, "started_unread", False) is True:
            self._follow_late_settings()
        if not os.environ.get("SURASURA_NO_UI_TIMERS"):
            self.held.start()                              # FREEZE-MEASURE: holds counted from the first frame on
        self._words_anki()                                 # Hover-W: Anki's standing read once, after the first paint
        if self.current_tab() == "settings":
            self.mount_settings()                             # W3.3 P7: the window came back on its Settings tab
        elif self.current_tab() == "stats":
            self.mount_stats()                                # ... or on its Stats tab
        from app.qt import first_run                          # W3.5 part 3: the setup wizard over the window, first run
        first_run.host(self)                                  # (never raises; nothing when setup is finished)

        self._arm_boot()                                      # Haya-LD: booted first, then the background

        def ready(_services=None):
            self._attach_duties()
            wiz = first_run.opened(self)
            if wiz is not None:
                wiz.raise_()                                  # above the update sheet the duties made
            build = getattr(self.services.chores, "build_store", None)
            if build is not None and self.boot_gate and not self.services.boot.is_set():
                build()                                       # Haya-LD: a store still to build is the opening's own
            self._when_booted(lambda: bridge.run_in_worker(
                self.services.start, then=lambda started: started and self._duties_started(),
                failed=lambda info: applog.log("shell", f"duties at start: {info[1]}")))
        if self.services.has_duties():
            ready()
        else:
            bridge.run_in_worker(self.services.make_duties, then=ready,
                                 failed=lambda info: applog.log("shell", f"duties not made: {info[1]}"))

    # --- Haya-LD: booted first, on every PC (2026-11-20): the window opens fully before the background starts ---- #
    def _arm_boot(self):
        """(The first frame's.) The boot's watch: a list from disk already shown (or no library to show) -> booted at
        the loop's next idle; else at the first such view (`show_library`); booted all the same BOOT_MAX_S on. The
        first screen's cache already shown: the window is open now (`_say_open`). Off
        under SURASURA_NO_UI_TIMERS (`boot_gate`): booted at once, as the duties started before."""
        self._framed = True
        if not self.boot_gate:
            self._booted_now()
            return
        from PyQt6.QtCore import QTimer
        from app.services import gentle as gentle_module
        QTimer.singleShot(int(gentle_module.BOOT_MAX_S * 1000), lambda: self._booted_now(late=True))
        if self._cache_shown and not self._boot_view_seen:
            self._say_open()
        if self._boot_view_seen or self.services.library is None:
            self._boot_after_idle()

    def _boot_after_idle(self):
        """Current's list from disk is drawn: booted once the event loop has nothing left to do (its paints flushed:
        the dispatcher's `aboutToBlock`). Before the first frame, only remembered (`_arm_boot` asks)."""
        if self._boot_armed or self.services.boot.is_set():
            return
        if not self._framed:
            self._boot_view_seen = True
            return
        from PyQt6.QtCore import QAbstractEventDispatcher
        d = QAbstractEventDispatcher.instance()
        if d is None:
            self._booted_now()
            return
        self._boot_armed = True
        d.aboutToBlock.connect(self._booted_at_idle)

    def _booted_at_idle(self):
        from PyQt6.QtCore import QAbstractEventDispatcher
        d = QAbstractEventDispatcher.instance()
        try:
            d.aboutToBlock.disconnect(self._booted_at_idle)
        except (TypeError, RuntimeError):
            pass
        self._booted_now()

    def _booted_now(self, late=False):
        """Booted: said in the log with the time since the process began (the time to a usable window), the scheduler
        told, and what waited for it started (`_when_booted`). Once."""
        services = self.services
        if services.boot.is_set():
            return
        if self.boot_gate:
            age = hud._process_age_ms()
            said = ("booted (its limit passed: the list from disk wasn't drawn)" if late else "booted")
            if self._open_said:                     # UPDATE-START: open since the cache; the background goes now
                said = ("the background goes: its limit passed (the list from disk wasn't drawn)" if late else
                        "the list from disk drawn, the background goes:")
            applog.log("shell", said + (f" {age / 1000:.2f} s after the process began" if age is not None else ""))
        services.booted()
        waiting, self._after_boot = self._after_boot, []
        for call in waiting:
            try:
                call()
            except Exception as e:
                applog.log("shell", f"after the boot: {e!r}")

    def _say_open(self):
        """UPDATE-START (3.0.21, PROVISIONAL): the first screen's cache is painted — the window is open (every press
        acts on it; a title's last Done waits for the list from disk itself, `DragMoves._from_cache`): said in the log
        as *booted*, with the time since the process began (what a start report reads). Nothing else starts: the
        background waits for the list from disk (`_booted_now`), so nothing races the first view with numbers
        (OPEN-RACE). Once."""
        if self._open_said or self.services.boot.is_set():
            return
        self._open_said = True
        if self.boot_gate:
            age = hud._process_age_ms()
            applog.log("shell", "booted at the first screen's cache"
                       + (f" {age / 1000:.2f} s after the process began" if age is not None else ""))

    def _when_booted(self, call):
        """`call()` now when the window booted, else as it boots (the window's thread)."""
        if self.services.boot.is_set():
            call()
        else:
            self._after_boot.append(call)

    def _attach_duties(self):
        """The duties' controls (the header's Generate and journey, the bar's marks, the update sheet, Needs you's
        update cards) and their signals. Imported here: none of it is on the first paint's path."""
        if self.duties is not None:
            return
        from app.qt import duties as duties_module
        s = self.services
        d = self.duties = _Duties()
        d.module = duties_module
        # the header (W3.1a): the level ▾ — its pop (W3.1b, the Level menu) holds the slider, Automatic, the
        # readout and Generate — and ? (a click: the online guide, until the tours, IK-15 / IK-24)
        d.level = frame.LevelButton(self.header)
        d.pop = frame.LevelPop(self.centralWidget(), d.level)
        d.level.clicked.connect(d.pop.toggle)
        d.pop.picked.connect(self._level_write)
        d.pop.automatic.connect(self._level_automatic)
        d.pop.settings_asked.connect(lambda: self.open_setting("level"))
        d.pop.shown.connect(self._read_previews)
        self.register_overlay(d.pop)
        d.generate = duties_module.GenerateControl(d.pop)
        d.generate.pressed.connect(self._generate_pressed)
        d.generate.log_asked.connect(self._open_generate_log)
        # (a9.1: the pop's *Open your journey ↗* went — the header's *Journey ↗* beside the ▾ is the one way in)
        # laptop fixes (Sonic: "the journey should never automatically pop up … a button by auto … to open the
        # journey"): *Journey ↗* beside the ▾, the header's own button look (as ?); shown while one is on disk
        d.journey_button = QToolButton(self.header)
        d.journey_button.setObjectName("headjourney")
        d.journey_button.setText(strings.HEADER_JOURNEY)
        d.journey_button.setToolTip(strings.by_itself(self, strings.JOURNEY_NONE_TIP, strings.JOURNEY_NONE_TIP_AUTO))
        d.journey_button.setAccessibleName(strings.HEADER_JOURNEY_NAME)
        d.journey_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        d.journey_button.setCursor(Qt.CursorShape.PointingHandCursor)
        d.journey_button.setEnabled(False)
        d.journey_button.setVisible(False)
        qpress.room(d.journey_button)
        d.journey_button.clicked.connect(lambda _c=False: self._open_journey(control=d.journey_button))
        d.help = QToolButton(self.header)
        d.help.setText(strings.HELP)
        d.help.setToolTip(strings.HELP_TIP)
        d.help.setAccessibleName(strings.HELP_NAME)
        d.help.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        d.help.setCursor(Qt.CursorShape.PointingHandCursor)
        # help cards (HC-4): a click opens the help card of the screen in view (its foot: All help · What runs by
        # itself · Online guide); no menu to read first. The card is a GUI-only overlay: no pending mark.
        d.help.clicked.connect(lambda _c=False: self.open_help())
        d.journey_dot = QLabel(self.header)               # row 7: the sentences catching up (02-state-model, G10)
        d.journey_dot.setObjectName("journeydot")
        d.journey_dot.setTextFormat(Qt.TextFormat.PlainText)
        d.journey_dot.setAccessibleName(strings.JOURNEY_DOT_NAME)
        d.journey_dot.setVisible(False)
        d.pop.add_action(d.generate)
        # --- W3.2 Q3: the level ▾ before + Add, ? after it
        header_row = self.header.layout()
        header_row.insertWidget(header_row.indexOf(self.add_stone), d.level)
        header_row.insertWidget(header_row.indexOf(self.add_stone), d.journey_button)    # right of the ▾ (laptop fixes)
        header_row.insertWidget(header_row.indexOf(self.add_stone), d.journey_dot)       # a9.1: its dot beside it
        header_row.insertWidget(header_row.indexOf(self.report_button), d.help)          # ? before the bug
        # --- end W3.2 Q3
        # --- the feature guide (Hoshi-S, 2026-11-12): the ✦ just left of the ?, shown once a look (a worker's, after
        # the start) finds something to show; its panel a pop under it (Esc, Back, a press elsewhere close it)
        from app.qt import guide as guide_ui
        d.guide = guide_ui.GuideButton(self.header)
        keep = d.guide.sizePolicy()
        keep.setRetainSizeWhenHidden(True)                 # (its room kept: the header never shifts as it appears)
        d.guide.setSizePolicy(keep)
        d.guide.setVisible(False)
        d.guide_panel = guide_ui.GuidePanel(self.centralWidget(), d.guide)
        d.guide.clicked.connect(lambda _c=False: d.guide_panel.toggle())
        d.guide_panel.opened.connect(self._guide_opened)
        d.guide_panel.show_me.connect(self.guide_show_me)
        d.guide_panel.act.connect(self.path_act)
        d.guide_panel.path_shown.connect(lambda: self._guide_answer(None))
        self.register_overlay(d.guide_panel)
        header_row.insertWidget(header_row.indexOf(d.help), d.guide)
        QWidget.setTabOrder(d.guide, d.help)                # Tab as the eye reads: ✦, then ?
        self._guide_asked = 0                               # each look numbered: an older answer is dropped
        self._path_later = set()                            # chapter 1's steps set aside this run (*Not now*)
        self._guide_key = None                              # the view's few numbers a path look follows
        self._guide_soon = QTimer(self)                     # ... a look a moment after they change (one per burst)
        self._guide_soon.setSingleShot(True)
        self._guide_soon.setInterval(guide_ui.RELOOK_MS)
        self._guide_soon.timeout.connect(lambda: self._guide_look(notes=False))
        self._guide_focus_at = 0.0                          # the last look on the window's activation
        self._guide_focus_s = guide_ui.FOCUS_RELOOK_S       # ... at most this often
        # the path's Next card (PR 2), above Up Next on Current: in the page's own strip, one place (Kantan-X §6)
        page = self.page_widgets.get("current")
        if page is not None and getattr(page, "state_bar", None) is not None:
            from app.qt import next_card as next_card_ui
            d.next_card = next_card_ui.NextCard(page)
            box = page.layout().itemAt(0).layout()
            box.insertWidget(box.indexOf(page.state_bar) + 1, d.next_card)
            d.next_card.act.connect(self.path_press)
            d.next_card.show_me.connect(self.path_show_me)
            d.next_card.not_now.connect(self._path_not_now)
            d.next_card.own_cards.connect(lambda: self._guide_answer("own_cards"))
            d.next_card.made_ok.connect(lambda: self._guide_answer("first_ack"))
            QWidget.setTabOrder(d.next_card.primary, d.next_card.primary2)
            QWidget.setTabOrder(d.next_card.primary2, d.next_card.show_button)
            QWidget.setTabOrder(d.next_card.show_button, d.next_card.secondary)
            QWidget.setTabOrder(d.next_card.secondary, d.next_card.later)
        # --- end the feature guide
        self._paint_level()
        # the bar (W3.1a): the known corner and the emerald are the footer's (statuses: W3.3 makes them open
        # Settings; the level chip gave way to the ▾); the update chip in the status line's slot while it applies
        # (W31A-1, `_paint_slot`)
        row = self.footer.layout()
        d.known, d.anki = self.known, self.anki_mark
        d.update_mark = QPushButton(strings.UPDATE_READY, self.footer)
        d.update_mark.setToolTip(strings.UPDATE_MARK_IDLE_TIP)
        d.update_mark.setAccessibleName(strings.UPDATE_READY)
        d.update_mark.setProperty("kind", "chip")
        d.update_mark.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        d.update_mark.clicked.connect(self.open_update_sheet)
        d.update_mark.setVisible(False)
        row.insertWidget(row.indexOf(self.bar_failure_cross) + 1, d.update_mark)
        d.update_cross = standing_qt.Cross(self.footer)      # round 8 row 54: the chip hidden for this session
        d.update_cross.clicked.connect(self._update_dismissed)
        d.update_cross.setVisible(False)
        row.insertWidget(row.indexOf(d.update_mark) + 1, d.update_cross)
        # the update sheet (an overlay: Esc and Back close it). Closing it only hides it (Kantan-T, Sonic 2026-11-18,
        # replacing IK-2): an update downloading or waiting goes on, the chip still shows it; *Cancel* cancels, and the
        # window's own close still does (`_stop_starting`: `updates.quit`)
        d.sheet = duties_module.UpdateSheet(self.centralWidget())
        d.sheet.action.connect(self._update_action)
        self.register_overlay(d.sheet)
        # Needs you: the update's cards, above the page's list
        page = self.page_widgets["needs"]
        d.cards = duties_module.UpdateCards(page)
        d.cards.action.connect(self._update_action)
        lst = getattr(page, "list", None)
        if lst is not None:
            box = page.layout().itemAt(0).layout()
            box.insertWidget(box.indexOf(lst), d.cards)
        else:
            page.layout().insertWidget(0, d.cards)
        # the services, through the bridge
        self.bridge.update_changed.connect(self._show_update)
        self.bridge.generate_changed.connect(self._show_generate)
        self.bridge.automation_changed.connect(self._show_automation)
        self.bridge.chores_changed.connect(self._show_chores)
        self.bridge.list_landed.connect(self._list_landed)
        self.bridge.list_landed.connect(lambda _made: self.services.status.refresh_soon())
        self.bridge.repaired.connect(lambda told: self._say_repaired(*told))
        self.bridge.indexed.connect(lambda _language: self._read_level())
        self.bridge.indexed.connect(lambda _language: self._previews_moved())
        self.bridge.attach(updates=s.updates, controller=s.controller, automation=s.automation, chores=s.chores)
        self._show_update(s.updates.state())
        self._show_generate(s.controller.state())
        self._show_automation(s.automation.state())
        if self._status_snap is not None:                   # the dot the bar's last snapshot asked for
            self._paint_journey_dot()
        self._read_d29()                                    # its tooltip's D29, read on a worker

    def setup_held(self, up):
        """(first_run.py) The setup wizard came up / went: while it is up the quiet Generates wait (AD-8); its close
        asks again, on a worker."""
        if up:
            self.services.setup_open.set()
            if self.duties is not None and self.duties.next_card is not None:
                self.duties.next_card.set_card(None)       # the path's card waits for setup to end
        elif self.services.setup_open.is_set():
            guided = self.duties is not None and self.duties.guide_panel is not None
            bridge.run_in_worker(self.services.setup_ended,       # the path's look once setup has truly ended
                                 then=(lambda _r: self._guide_look(notes=False)) if guided else None)

    def _session_said(self, line):
        from app.qt import windows
        windows.say_in_bar(self, line)

    def _duties_started(self):
        """Started: what the bar and the header read from disk, read on workers; a YouTube playlist's rest still to
        come goes on (alpha 8, `windows.resume_youtube`)."""
        self._check_journey()
        self._read_level()
        from app.qt import windows
        windows.resume_youtube(self)
        from app.qt import guide as guide_ui                # the feature guide: its first look, once the start settles
        QTimer.singleShot(guide_ui.FIRST_LOOK_MS, self._guide_look)

    # --- the feature guide (Hoshi-S, 2026-11-12; app/services/guide.py, app/qt/guide.py) ------------------------- #
    def _guide_look(self, seen=False, notes=True):
        """What the ✦'s panel shows and whether it glows, read on a worker (`guide.look`: the notes, this PC's state,
        each check a stat or one small read). `seen`: the panel opened — this version's notes are marked seen first.
        Setup running is a new PC: nothing to glow for (`fresh`). `notes` False: the path alone (its re-looks after a
        Done, an answer, the window's activation — the notes don't change while the window is open)."""
        d = self.duties
        if d is None or d.guide_panel is None or sip.isdeleted(d.guide_panel):
            return
        from app.services import guide as guide_service
        from app.services import path as path_service
        language, settings, view = self.language, self.services.settings, getattr(self, "_guide_view", None)
        fresh = self.services.setup_open.is_set()
        later = tuple(self._path_later)
        journey = d.journey_button is not None and not d.journey_button.isHidden()   # a journey on disk: step 1's place
        self._guide_asked += 1
        asked = self._guide_asked

        def job():
            lines = []
            if seen:
                guide_service.mark_seen()
            got = settings.get()
            look = guide_service.look(language, got, view, log=lines.append, fresh=fresh) if (notes or seen) else None
            way = path_service.look(language, got, view, fresh=fresh, later=later, seen=seen, journey_ready=journey)
            return asked, look, way, lines
        bridge.run_in_worker(job, then=self._guide_got,
                             failed=lambda info: applog.log("guide", f"look: {type(info[0]).__name__}"))

    def _guide_answer(self, what, step_id=None):
        """The learner answered the path (*I make my own cards*, *OK* on the first cards, *Not now* on a later step, or
        the path's tab seen: `what` None): written on a worker, then a fresh look."""
        from app.services import path as path_service
        d = self.duties
        if d is None:
            return
        if what in ("own_cards", "first_ack") and d.next_card is not None:
            d.next_card.set_card(None)                      # every press reacts at once: the card goes now
        useful = [st.step.id for st in (d.guide_panel.path.steps if d.guide_panel.path else ())
                  if st.step.chapter == path_service.READY and st.useful and not st.done]
        write = {"own_cards": path_service.own_cards, "first_ack": path_service.first_ack,
                 "not_now": lambda: path_service.not_now(step_id), None: lambda: path_service.seen_useful(useful)}[what]
        bridge.run_in_worker(write, then=lambda _w: self._guide_look(notes=False),
                             failed=lambda info: applog.log("guide", f"path: {type(info[0]).__name__}"))

    def _path_not_now(self, step_id):
        """*Not now* on the Next card: gone at once; chapter 1's step until the next start, a later one for good."""
        from app.services import path as path_service
        d = self.duties
        if d is not None and d.next_card is not None:
            d.next_card.set_card(None)
        if path_service.BY_ID[step_id].chapter == path_service.FIRST:
            self._path_later.add(step_id)
            self._guide_look(notes=False)
        else:
            self._path_later.add(path_service.READY)        # one later step's card a run: never a chain of them
            self._guide_answer("not_now", step_id)

    def _guide_moment(self, name):
        """A guide moment the app keeps no record of (the journey opened): kept on a worker, then a fresh look."""
        from app.services import path as path_service
        bridge.run_in_worker(path_service.note_moment, name, then=lambda _w: self._guide_look(notes=False),
                             failed=lambda info: applog.log("guide", f"moment: {type(info[0]).__name__}"))

    def _guide_view_moved(self, view):
        """(show_library) A view whose few path numbers moved — a Done, a title in or out, an arrival waiting — asks a
        path look a moment later (one per burst; S19: an unchanged view asks nothing)."""
        counts = getattr(view, "counts", None)
        key = (len(getattr(view, "rows", ()) or ()), getattr(counts, "finished", None),
               sum(getattr(r, "n_watched", 0) or 0 for r in (getattr(view, "rows", ()) or ())[:200]),
               len(getattr(view, "arrivals", ()) or ()))
        if key != self._guide_key:
            first = self._guide_key is None
            self._guide_key = key
            if not first and self.duties is not None and self.duties.guide_panel is not None:
                self._guide_soon.start()

    def _guide_got(self, answer):
        asked, look, way, lines = answer
        for line in lines:
            applog.log("guide", line)
        d = self.duties
        if d is None or d.guide_panel is None or sip.isdeleted(d.guide_panel) or asked != self._guide_asked:
            return                                          # (a newer look is on its way: this one says less)
        if look is None:                                    # the path alone: the notes as they were
            look = d.guide_panel.look
        else:
            d.guide_panel.set_look(look)
        d.guide_panel.set_path(way)
        self._path_way = way
        d.guide.setVisible(d.guide_panel.has_news() or way is not None)
        d.guide.setToolTip(strings.GUIDE_TIP_PATH if way is not None else strings.GUIDE_TIP)
        news = look is not None and look.glow
        d.guide.set_glow((news or (way is not None and way.glow)) and not d.guide_panel.isVisible())
        if d.next_card is not None and not sip.isdeleted(d.next_card):
            card = None if (way is None or self.services.setup_open.is_set()) else way.card
            if card != d.next_card.card and card is not None and self.hints.blocked(toast_ok=True):
                self._guide_soon.start()                    # never mid-drag or under a help card: the rows would jump
            else:                                           # (Kantan-X §7, the hints' wait rule)
                d.next_card.set_card(card, self._path_presses(card))

    def _guide_opened(self):
        """The panel opened: the glow ends at once; the seen mark and a fresh look go to a worker."""
        self.duties.guide.set_glow(False)
        self._guide_look(seen=True)

    def _guide_control(self, name):
        """The header's or the bar's control `name` (`guide.CONTROLS`), or None."""
        d = self.duties
        return {"search": getattr(self, "search", None), "add": getattr(self, "add_stone", None),
                "level": d and d.level, "journey": d and d.journey_button,
                "arrivals": getattr(self, "arrivals_inset", None), "known": getattr(self, "known", None),
                "circles": getattr(self, "phase", None), "report": getattr(self, "report_button", None),
                "help": d and d.help}.get(name)

    def guide_show_me(self, where):
        """*Show me* (the panel closed already): go to `where` and light it — a Settings row as Settings reveals one,
        a help card opened, a tab or a control washed as a decision's place is (`motion.wash`). A place not on screen
        now (a tab with nothing in it, a control not shown): the bar says so. A path step whose own press is elsewhere
        than the place (`…@audiobook`: the book's ⋯) has the bar say that press once it lands (Kantan-S2)."""
        where, _at, step = str(where).partition("@")
        kind, _sep, name = where.partition(":")
        if kind == "settings":
            if not self.mount_settings().shows(name):       # a row this learner's Settings doesn't show: never another
                self.say(strings.GUIDE_NOT_HERE)
                return
            self.open_setting(name)
            return
        if kind == "help":
            self.open_help(name)
            return
        widget = None
        if kind == "tab":
            widget = self.tab_buttons.get(name)
            if widget is not None and not widget.isHidden():
                self.show_tab(name)
        elif kind == "control":
            widget = self._guide_control(name)
        if widget is None or sip.isdeleted(widget) or not widget.isVisible():
            self.say(strings.GUIDE_NOT_HERE)
            return
        motion.wash(widget, theme.RADII["icon-button"])
        if step in strings.PATH_THEN:
            self.say(strings.PATH_THEN[step])

    # --- Your path: every step acts from its own card (Mado-EZP, SPEC-r2 §0.2; every word PROVISIONAL) ---------- #
    def _up_next(self):
        """(row, episode) of Up Next — Current's first row and its next episode — or None."""
        view = getattr(self.page_widgets.get("current"), "view_model", None)
        rows = getattr(view, "rows", None) or ()
        if not rows:
            return None
        row = rows[0]
        episodes, i = getattr(row, "episodes", None) or (), getattr(row, "next_index", None)
        if not episodes or not isinstance(i, int) or not 0 <= i < len(episodes):
            return None
        return row, episodes[i]

    def _step_presses(self, step_id):
        """Step `step_id`'s own presses, named by what they act on now -> ((key, words, hover), ...): GUI-only reads
        (Current's view, the settings, the path's last facts)."""
        words = strings.PATH_PRESS

        def one(key, **names):
            text, tip = words[key]
            return key, text.format(**names) if names else text, tip
        up = self._up_next()
        if step_id == "words":
            return (one("words", ep=up[1].label),) if up else (one("words-any"),)
        if step_id == "watch":
            return (("watch", words["watch"][0].format(ep=up[1].label if up else "").strip(), words["watch"][1]),
                    one("done"))
        if step_id == "cards":
            from app import settings_manager
            facts = getattr(getattr(self, "_path_way", None), "facts", None)
            settings = self.services.settings.get()
            if facts is not None and not facts.miner_found:
                return (one("miner"),)
            if not settings.get("connect_enabled"):
                return (one("cards-on"),)                # EZ2-5: the consent itself (Mine now needs it, D29)
            if not settings_manager.connect_on(settings):
                return (one("automation"),)              # D29 off (an old file): all five paused — C7's resume
            got = self._top_to_mine(first=PATH_LABEL_ROWS)
            return (one("mine", title=got[0].title) if got else one("mine-any"),)
        if step_id == "junban":
            way = getattr(self, "_path_way", None)
            done = any(st.done for st in (way.steps if way else ()) if st.step.id == "junban")
            return (one("junban-again" if done else "junban"),)
        return (one(step_id),) if step_id in words else ()

    def _path_presses(self, card):
        return self._step_presses(card[1]) if card is not None and card[0] == "step" else ()

    def _path_repaint(self):
        """The Next card's presses named again (Up Next's episode moved, a switch changed); repainted only when they
        changed (S19)."""
        d = self.duties
        card = getattr(getattr(d, "next_card", None), "card", None)
        if card is not None and card[0] == "step" and not sip.isdeleted(d.next_card):
            d.next_card.set_card(card, self._path_presses(card))

    def path_act(self, step_id):
        """A step's *Do it* in ✦'s panel (closed already): its first press, marked in the bar."""
        presses = self._step_presses(step_id)
        if presses:
            self.path_press(presses[0][0])

    def path_press(self, key, control=None):
        """A step's own press `key` (§0.2: it does the step, or opens what it acts on in place), from the Next card
        (`control`: its button turns) or ✦'s panel (None: the bar's arc). Each is the press the window already has —
        the same press key, so a click on either while one runs does nothing. -> the press, or None."""
        from app.qt import settings_connect
        up = self._up_next()
        if key in ("words", "words-any"):            # the journey on Up Next's episode; it ticks once it opened
            episode = view_rows.journey_episode(up[0]) if key == "words" and up else None
            return self._open_journey(control=control, asked=True, episode=episode)
        if key in ("watch", "done"):
            current = self.page_widgets.get("current")
            if up is None or current is None:
                self.say(strings.PATH_NO_EPISODE)
                return None
            row, ep = up
            if key == "watch":
                return current._play(ep, control=control)
            moves = getattr(self, "moves", None)
            if moves is not None and moves.marking(row.key):
                return None                              # Up Next's Done on its way: one press at a time
            current.done(row, None if ep.watched else ep)
            return None
        if key in ("mine", "mine-any"):
            got = self._top_to_mine()
            if got is None or getattr(self, "mine", None) is None:
                self.say(strings.HELP_TRY_MISSING["mine_top"])
                return None
            return self.mine.mine_row(*got)
        if key == "cards-on":                            # Connect's switch, as Settings' runs it (one run at a time)
            def done(answer):
                ok, why = answer
                if ok:
                    self.bridge.settings_written.emit(("connect_enabled",))
                else:
                    self.say(settings_connect.S.SWITCH_NOT_ON.format(why))
            return qpress.run(control, "settings:connect_switch", settings_connect._switch_on, self.services.settings,
                              lambda line: applog.log("path", line), then=done,
                              failed=lambda info: self.say(str(info[0])), win=self)
        if key == "miner":                               # setup at its Anki Miner page, in Surasura (W3.5 part 3)
            return settings_connect.install_anki_miner(self)
        if key in ("junban", "junban-again"):
            return self._open_junban()
        if key == "backfill":
            from app.qt import windows
            opener = next((op for op in windows.OPENERS if op.name == "backfill"), None)
            return windows.launch(self, opener) if opener is not None else self.say(strings.GUIDE_NOT_HERE)
        if key == "yours":
            return self.pick_your_cards(control)
        if key == "automation":                        # C7: an old file's D29 off reads as all five paused
            return self.set_paused(frozenset())
        places = {"loop": "settings:known_from_anki",
                  "audiobook": "tab:current@audiobook", "hato": "settings:hato", "piyo": "settings:practice_ai"}
        if key in places:
            return self.guide_show_me(places[key])
        return None

    def pick_your_cards(self, control=None):
        """Step ④'s press, *Pick your cards* — **the one entry point** the Essentials picker over Current fills
        (Mado-EZC, SPEC-r2 lane 3: §0.3's picker; its Done writes the `yours` moment through `path_moment`). Until
        it lands: Settings' *Level* — which words get cards since the mining model (Kantan-MO: *Words to make cards
        from* retired) — revealed, and ④ ticks once it is shown (NEEDS-FIX, PROVISIONAL: keeping *Automatic* is a
        pick too — a save there ticks it as well). The place is `path.YOURS_PRESS` (its row's press in ✦ follows it:
        `path.has_press`)."""
        from app.services import path as path_service
        where = path_service.YOURS_PRESS
        got = self.guide_show_me(where)
        kind, _sep, name = where.partition("@")[0].partition(":")
        if kind != "settings" or self.mount_settings().shows(name):
            self.path_moment("yours")                   # (never for a row this learner's Settings doesn't show)
        return got

    def path_show_me(self, where):
        """The Next card's *Show me*: only a look at where the same press lives, for next time — Up Next's part or a
        footer circle lit in place (`motion.wash` over it), a Settings place revealed as Settings does. It never
        presses anything and writes nothing."""
        kind, _sep, name = str(where).partition(":")
        rect, owner = None, None
        if kind == "hero":
            current = self.page_widgets.get("current")
            lst = getattr(current, "list", None)
            rect = lst.hero_part(name) if lst is not None else None
            owner = lst.viewport() if lst is not None else None
        elif kind == "circle":
            phase_strip = getattr(self, "phase", None)
            if phase_strip is not None and phase_strip.isVisible():
                rect, owner = phase_strip.rect_of(name).toAlignedRect(), phase_strip
        else:
            self.guide_show_me(where)
            return
        if rect is None or owner is None:
            self.say(strings.GUIDE_NOT_HERE)
            return
        spot = QWidget(owner)                        # the place's own rect, washed once, gone with its wash
        spot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        spot.setGeometry(rect.adjusted(-3, -3, 3, 3))
        spot.show()
        motion.wash(spot, theme.RADII["icon-button"]).destroyed.connect(spot.deleteLater)
        self.path_spot = spot

    def path_moment(self, name):
        """A path moment the window keeps no other record of (④: the learner picked which words get a card)."""
        if self.duties is not None and self.duties.guide_panel is not None:
            self._guide_moment(name)
    # --- end the feature guide -------------------------------------------------------------------------------- #

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.ActivationChange, QEvent.Type.WindowStateChange) and \
                getattr(self, "looks", None) is not None:                  # --- SRC W1b: a look on focus (throttled)
            if event.type() == QEvent.Type.ActivationChange and self.in_front():
                self.look_at_sources(focused=True)
                if self.duties is not None and self.duties.guide_panel is not None and \
                        time.monotonic() - self._guide_focus_at > self._guide_focus_s:
                    self._guide_focus_at = time.monotonic()  # the path on coming back (cards made meanwhile, Anki)
                    self._guide_look(notes=False)
            else:
                self.looks.set_shown(self.in_front())    # behind / minimized: nothing looked at, watches' reports held
        if (event.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and self.duties is not None
                and self.services.started):
            bridge.run_in_worker(self.services.activated)   # the Tk <FocusIn>: the services keep their throttles
            self._look_for_anki()                           # Kantan-B1 (B3): Anki opened meanwhile?
            self._words_anki()                              # Hover-W: Anki's standing for the word card (throttled)

    def score_changed(self, score):
        """COMPREHENSION-1: `known_score` painted from now on — every page's rows, the word card's head and the open
        journey repaint at once (both scores are on every row: no build, no Generate, no redraw)."""
        for page in self.page_widgets.values():
            lst = getattr(page, "list", None)
            delegate = getattr(lst, "delegate", None)
            if delegate is not None and hasattr(delegate, "set_score") and delegate.set_score(score):
                lst.viewport().update()
        card = getattr(self.words, "card", None)
        if card is not None:
            card.score = score if score in ("words", "sentences") else "words"
            if card.isVisible():
                card._relayout()
                card.update()

    def spoilers_changed(self, settings):
        """SPOILER-SAFE (B2): *Spoilers* as `settings` hold it — every page's rows paint the dashed ✓ while it filters
        (the stones counted as watched without their mark are on every row already: no build, no Generate)."""
        from app.connect.sentences import ALLOWED, spoilers_of
        on = spoilers_of(settings) != ALLOWED
        for page in self.page_widgets.values():
            lst = getattr(page, "list", None)
            delegate = getattr(lst, "delegate", None)
            if delegate is not None and hasattr(delegate, "set_spoilers") and delegate.set_spoilers(on):
                lst.viewport().update()

    def _growth_of(self, item_id):
        """Kura-GS: an item's growth snapshots from the numbers the rows show (a language switch's new ones), or
        None."""
        numbers = getattr(getattr(self.services, "writer", None), "numbers", None)
        growth = getattr(numbers, "growth", None)
        return growth(item_id) if growth is not None else None

    # --- Hover-W: the word card's provider and its moments -------------------------------------------------------- #
    def _words_provider(self):
        """The word card's `TitleWords` over the numbers the rows show (a test's `services.title_words` first); a
        language switch's new numbers make a new one, the old one closed. None without numbers."""
        given = getattr(self.services, "title_words", None)
        if given is not None:
            return given
        numbers = getattr(getattr(self.services, "writer", None), "numbers", None)
        if numbers is None or not hasattr(numbers, "words"):
            return None
        held = self._title_words
        if held is not None and held[0] is numbers:
            return held[1]
        from app.services.title_words import TitleWords
        settings = self.services.settings
        provider = TitleWords(numbers, self.language, settings=settings.get)
        provider.on_standing = lambda words, lang=self.language: self._studied_words(words, lang)   # Michi-CK2
        if held is not None:
            held[1].close()
        self._title_words = (numbers, provider)
        provider.refresh_anki()
        return provider

    def _studied_words(self, words, language=None):
        """(The word card's worker.) Anki's studied cards' words, just read for the word card, to the ✓ chip's counter
        of the library open — its language's only (Michi-CK2: never a second read of Anki)."""
        library = getattr(self.services, "library", None)
        chips = getattr(library, "chips", None)
        if chips is not None and getattr(chips, "language", None) == getattr(library, "language", None) == \
                (language or self.language):
            chips.studied(words)

    def _words_anki(self, force=False):
        """Anki's standing read again for the word card (never on a hover): as the window comes to the front, after a
        known-words sync (`force`) — the provider keeps its own once-a-minute throttle."""
        if getattr(self, "words", None) is None:
            return
        provider = self._words_provider()
        if provider is not None:
            provider.refresh_anki(force=force)

    def open_words(self, row):
        """⋯'s *Its words* (lean 13): `row`'s card kept open under its *N new* (the row's own rect when that part
        isn't on screen)."""
        current = self.page_widgets.get("current")
        if getattr(self, "words", None) is None or not hasattr(current, "list"):
            return
        lst = current.list
        rect = lst.words_rect(row.key)
        central = self.centralWidget()
        if rect is not None:
            at = QRect(lst.viewport().mapTo(central, rect.topLeft()), rect.size())
        else:
            at = QRect(central.width() // 2, central.height() // 3, 1, 1)
        self.words.keep(row, at)

    # --- J-DOOR: the journey's door (`start_door`, after the first frame) -------------------------------------------- #
    def door_routes(self):
        """The journey's door's routes: the registry (`app/services/journey_door.py`), each answered by its owner's
        function on the door's thread, with this window's services (a mark through `Services.mark_words`, followed as
        the card's are)."""
        from app.services import journey_door
        services = self.services
        return journey_door.routes(journey_door.App(
            services=services, language=lambda: self.language, closing=services.closing.is_set,
            log=lambda where, e: applog.log("door", f"{where}: {e!r}")))

    def ukai_extension(self):
        """(The door's starting thread, only while `door.EXTENSION_ON`.) 鵜 Ukai's caller class (UKAI-S1): its
        pairing (`app/services/ukai_pairing.py`, kept as `ukai_pairing` for Settings' row and *Forget Ukai*), whose
        Allow card opens in this window through the bridge (`_ukai_allow`), and Ukai's module's routes (UKAI-S2,
        `modules/ukai`: the subtitles in, through this window's writer as the YouTube downloader's transcripts go;
        UKAI-S3: YouTube links, run on this window's thread through the bridge, `_ukai_youtube`) —
        None without the module (nothing listens for Ukai: Surasura runs as before). No widget is touched here."""
        try:
            import modules.ukai as ukai
        except ImportError:
            return None
        from app.services import ukai_pairing
        services = self.services
        routes = ukai.routes(writer=lambda: getattr(services, "writer", None), settings=services.settings.get,
                             youtube=self.bridge.run_ukai_youtube,
                             arrivals=lambda: getattr(self, "arrival_numbers", None),    # (UKAI-YT-AUTO-5)
                             change=getattr(services.settings, "set_if", None),   # Ukai's changes (UKAI-SYNC-2WAY)
                             services=lambda: services,     # ✓ Known from Ukai's words (FRICTION-UKAI)
                             finished=self.bridge.run_ukai_finished)    # a video finished (UKAI-WATCH-FIRST)
        self.bridge.ukai_asked.connect(self._ukai_allow, Qt.ConnectionType.QueuedConnection)
        self.bridge.ukai_youtube.connect(self._ukai_youtube, Qt.ConnectionType.QueuedConnection)
        self.bridge.ukai_finished.connect(self._ukai_finished, Qt.ConnectionType.QueuedConnection)
        self.ukai_pairing = ukai_pairing.Pairing(ask=self.bridge.ask_ukai, changed=self.bridge.ukai_changed)
        return self.ukai_pairing.extension(routes)

    def ukai_chosen(self):
        """(The door's starting thread.) Did the learner choose Ukai: *Add Ukai to your browser* pressed
        (`ukai_chosen`), or a pairing on record (one made before that key)? Only then does the door listen for Ukai
        (UKAI-SETUP: nothing listens for a learner who never chose it)."""
        if self.services.settings.get().get("ukai_chosen"):
            return True
        pairing = getattr(self, "ukai_pairing", None)
        return pairing is not None and pairing.paired() is not None

    def want_ukai(self, on):
        """(A worker: *Add Ukai to your browser*'s presses, True; *Forget Ukai*, False.) The learner's choice kept
        (`ukai_chosen`, read at the next start) and said to the running door now (`door.want_ukai`: Ukai's listener
        opened or closed)."""
        from app import door
        self.services.settings.set({"ukai_chosen": bool(on)})
        door.want_ukai(on)

    def _ukai_allow(self, request):
        from app.qt import ukai_allow
        ukai_allow.ask(self, self.ukai_pairing, request)

    def _ukai_youtube(self, job):
        """Ukai's YouTube links (UKAI-S3), on this window's thread: the downloader runs them (`modules/ukai/qt_youtube`)."""
        from modules.ukai import qt_youtube
        qt_youtube.run(self, *job)

    def _ukai_finished(self, job):
        """Ukai saw a video finished (UKAI-WATCH-FIRST), on this window's thread: its commands, toast and Undo."""
        from modules.ukai import qt_youtube
        qt_youtube.finished(self, job)

    # --- Kotoba-K: Known / Ignore on the word card ----------------------------------------------------------------- #
    # Each is asked at the click, on the window's thread, and answers what the card's queue runs: the language is the
    # click's, whatever is open when its turn comes (MARKS-HOLD: a ✓ landed in the other language's known words).
    def _card_mark(self, marks):
        """The word card's ✓ / ⊘ and *I know all of these* -> their write (a worker's: it answers the `Marked`)."""
        services, language, marks = self.services, self.language, list(marks)
        return functools.partial(services.mark_asked, services.hand_marks.asked(language, marks), language, marks)

    def _card_undo(self, undo_id):
        """The Undo of *I know all of these* and of Still learning (that write's, `undo_id`) -> its write (a worker's)."""
        return functools.partial(self.services.undo_marks, self.language, undo_id)

    def _card_states(self, words):
        """Mado-LT: the kept word card's In Anki words -> the read (a worker's) of what each is now, {word: mark or
        None}."""
        from app.services import word_marks
        return functools.partial(word_marks.states, self.language, words)

    def _card_toast(self, message, undo):
        """Mado-LT: the word card's Still learning, said in the window's toast with its *Undo*."""
        self.toasts.show(message, undo=undo, tip=strings.WORDS_STILL_LEARNING_TIP)

    def _words_journey(self, control, episode):
        """*Open in the journey ↗* on the kept card: the journey's one press, on its button, at that title."""
        self._open_journey(control=control, episode=episode)

    # --- Kantan-B1 (B3, Sonic ✅ 2026-11-12): 順's deck to pick is amber only once Anki answers ------------------------ #
    def _look_for_anki(self):
        """While 順's deck to pick waits (`InJunban`, never the Undo) and Anki isn't known to answer: AnkiConnect asked
        once (`anki_connect.probe`, loopback, on a worker; one at a time, at most every ANKI_LOOK_EVERY s) — at a status
        change and as the window comes to the front. The automatic sync's own answers count too (`_show_automation`):
        the sync is off by default, so it alone would leave 順 grey for good."""
        from app import replan_preview
        line = getattr(self._status_snap, "replan", None)
        if os.environ.get("SURASURA_NO_ANKI_SYNC"):
            return                                        # (the test suites, a developer's run: Anki is never reached)
        if (self.phase.anki_answers or self._anki_looking or not isinstance(line, replan_preview.InJunban)
                or line == replan_preview.RESTORE_FIRST or time.monotonic() - self._anki_looked_at < ANKI_LOOK_EVERY):
            return
        self._anki_looking, self._anki_looked_at = True, time.monotonic()
        settings = settings_service.thaw(self.services.settings.get())

        def look():
            from app import anki_connect
            return bool(anki_connect.probe(anki_connect.address(settings), timeout=2).get("ok"))
        bridge.run_in_worker(look, then=self._anki_looked, failed=lambda _info: self._anki_looked(False))

    def _anki_looked(self, answers):
        self._anki_looking = False
        if not sip.isdeleted(self.phase):
            self.phase.set_anki(answers)

    def _duty_settings(self, keys):
        """A write landed: Koe's switch, a language switch, a change that makes the journey stale, the level."""
        s = self.services
        settings = s.settings.get()
        if any(k == "enable_koe" or k.startswith("koe") for k in keys):
            bridge.run_in_worker(s.chores.koe_changed)
        language = settings.get("target_language") or "ja"
        if "target_language" in keys and language != self._language_asked:
            self._ask_language(language, self._language_followed)                           # (W3.2 P0)
        elif s.level_moved(keys):                           # only what the level reads (IK-28, S19)
            self._read_level()
            if s.replan is not None:
                s.replan.level_changed()                    # W3.3 S3: the journey keeper hears a level key
        elif set(keys) & set(_choice_keys()):
            self._read_level()                              # W3.1b / WL-4: the pop greys its slider, the chip names it
        read = set(keys) - {"logic.selection.band", "logic.selection.auto", "logic.selection.auto_max_words"}
        if read and (s.level_moved(read) or "exclude_single" in read or "logic.phrase_rows" in read):
            self._previews_moved()                          # W3.1b: a key the bands' numbers read (Settings' set)
        if "anki_sync_auto" in keys:
            self._show_automation(s.automation.state())
        elif "anki_sync_decks" in keys or "target_language" in keys:
            self._known_road()                              # the count's click line follows the road (IK-7)
        try:
            stale = s.settings.stales(keys, language)
        except Exception:
            stale = False
        if stale:
            bridge.run_in_worker(s.automation.recheck)      # the Generate button's mark asked again
            if s.replan is not None and any(s.settings.kind(k, language) == "report" for k in keys):
                s.replan.report_changed()                   # a6 #5: the journey drawn again (its mark leaves it out)

    # Generate
    def _show_generate(self, state):
        d = self.duties
        before, d.generate_state = d.generate_state, state
        d.generate.show_state(state, getattr(self, "_d29", True))   # FRICTION-WINDOW L2: calm while D29 runs it
        gen = d.module.gen                                 # W3.1a: its share on the header's hairline, its mark on ▾
        self._share = gen.percent(state) if state.state == gen.RUNNING else None
        self._paint_progress()
        self._paint_level()
        busy = ("queued", "running", "cancelling")
        ended = before is not None and before.state in busy and state.state not in busy
        if (state.state == "failed") != (before is not None and before.state == "failed") or ended:
            self.services.status.refresh_soon()            # its failure on, or off, the bar and Needs you (E10, HR-23)
        if ended:
            self._list_landed()

    def _list_landed(self, _made=None):
        """A run of the window's ended, or a list another program made was followed: a journey on disk now, the level
        again."""
        self._check_journey()
        self._read_level()
        if self.needs_you is not None:
            self.needs_you.generated()                     # AUTO-SAY: Automatic may have moved it: said on Needs you

    def _generate_pressed(self):
        """A click runs Generate — or, while one the user asked for is asked for or running, cancels it (before
        *Writing your list*). On an automatic run the click is the user's own run, which takes its place (IK-20).
        Round 8 row 45: the button's arc turns from the frame of the click — before the settings are flushed (up to
        10 s) and the run is asked for — until the controller has it (its queued look), or its cancel was asked."""
        d = self.duties
        state = d.generate_state
        s = self.services
        b = d.generate.button
        if state is not None and state.state in ("queued", "running", "cancelling") and not state.quiet:
            if d.module.gen.can_cancel(state):
                qpress.run(b, "generate", s.controller.cancel, win=self)
            return
        qpress.run(b, "generate", s.generate, failed=lambda info: self.say(str(info[0])), win=self)

    def _open_generate_log(self):
        path = getattr(self.duties.generate_state, "log_path", None)
        if path:
            qpress.open(self, path, control=self.duties.generate.log_button, key="open:generate-log")

    # --- the help cards (Sonic 2026-11-06 "Ok do it"; spec tracks/window/work/help-cards) ------------------------- #
    def open_help(self, card_id=None, cause=None, done=None):
        """The help card `card_id` (None: the screen in view's, HC-4 — Settings' section in view where it has one, a
        screen with none *All help*), opened over this window. -> the card."""
        from app.qt import help_card
        from app.services import help_cards
        if card_id is None:
            tab = self.current_tab()
            card_id = help_cards.screen_card(tab, self._settings_section() if tab == "settings" else None)
        card = help_card.card_for(self)
        if card_id is None:
            return card.show_all(done=done)
        return card.show_card(card_id, cause=cause, done=done)

    def open_tour(self):
        """The tour of what runs by itself (item 11, HG-4): Settings' door and setup's last page."""
        from app.qt import help_card
        return help_card.card_for(self).show_tour()

    def _why_asked(self, cause, done):
        """A toast's *Why?*: its cause's card, the cause on top; `done()` (the toast's time runs on) when it closes."""
        self.open_help(getattr(cause, "card", None) or "automation", cause=cause, done=done)

    def _settings_section(self):
        """The Settings section in view (its lit nav button), or None."""
        page = getattr(self, "settings_page", None)
        for section_id, b in (getattr(page, "nav", None) or {}).items():
            if b.isChecked():
                return section_id
        return None

    def help_try_ready(self, key):
        """Whether *Try it* `key` can run now (§6.5): None, else what is missing (the card says it). GUI-only reads."""
        settings = self.services.settings.get()
        if key == "sync_known":
            decks = (settings.get("anki_sync_decks") or {}).get(self.language) or []
            return None if decks and self.services.automation is not None else strings.HELP_TRY_MISSING[key]
        if key == "mine_top":
            mine = getattr(self, "mine", None)
            ok = (mine is not None and not getattr(mine, "off", None) and settings.get("connect_enabled")
                  and self._top_to_mine() is not None)
            return None if ok else strings.HELP_TRY_MISSING[key]
        if key == "junban":
            return None if self.phase is not None and phase_service.JUNBAN in self.phase.opens \
                else strings.HELP_TRY_MISSING[key]
        if key == "update_journey":
            view = getattr(self.page_widgets.get("current"), "view_model", None)
            ok = self.duties is not None and view is not None and bool(getattr(view, "rows", None))
            gen = getattr(self.duties, "generate_state", None)
            if ok and getattr(gen, "state", None) in ("queued", "running", "cancelling") and not getattr(gen, "quiet",
                                                                                                         False):
                return strings.HELP_TRY_BUSY            # (a background one: the press is yours, taking its place)
            return None if ok else strings.HELP_TRY_MISSING[key]
        return strings.HELP_TRY_MISSING.get(key)

    def help_try(self, key, control=None):
        """*Try it* `key` (§6.5): the press the window already has, with its own pending mark and its own undo —
        the known-words sync (read-only on Anki), *Mine now* on the first episode above the line (*Undo this batch*),
        順's window (its *Try it on my cards*), the Generate button's own request (the learner's, never quiet)."""
        if self.help_try_ready(key) is not None:
            return
        if key == "sync_known":
            self._known_clicked()
        elif key == "mine_top":
            got = self._top_to_mine()
            if got is not None:
                self.mine.mine_row(*got)
        elif key == "junban":
            self._open_junban()
        elif key == "update_journey":
            if self.duties is not None:
                qpress.run(control, "generate", self.services.generate,
                           failed=lambda info: self.say(str(info[0])), win=self)

    def _top_to_mine(self, first=None):
        """(row, ids) of the first row above the top-cards line with an episode *Mine now* would ask for, or None.
        `first`: look only at the first rows (a label's guess on every view: never a 20,000-row walk)."""
        from app.qt import rows as rows_module
        view = getattr(self.page_widgets.get("current"), "view_model", None)
        for row in (getattr(view, "rows", None) or ())[:first]:
            episodes = getattr(row, "episodes", None) or ()
            if not any(getattr(e, "in_top", False) for e in episodes):
                continue
            ids = [e.id for e in rows_module.asked_files("waiting", episodes) if e.in_top][:1]
            if ids:
                return row, ids
        return None

    def _open_guide(self, _checked=False, control=None):
        """? (a9.1: a button, its one-item menu gone): `control`'s arc turns — else the bar's — until the browser was
        asked (a worker)."""
        qpress.run(control, "open:guide", self.services.open_guide, win=self)

    # Your journey
    def _check_journey(self):
        bridge.run_in_worker(self.services.journey_exists, then=self._show_journey,
                             failed=lambda info: self._show_journey(False))

    def _show_journey(self, exists):
        exists = bool(exists)
        for b in (self.duties.journey_button,):
            if b.isEnabled() != exists:
                b.setEnabled(exists)
                b.setVisible(exists)                       # W3.1a: shown only while there is one to open
                b.setToolTip(strings.JOURNEY_TIP if exists else
                             strings.by_itself(self, strings.JOURNEY_NONE_TIP, strings.JOURNEY_NONE_TIP_AUTO))
                if self._status_snap is not None:
                    self._paint_journey_dot()          # Fresh-U row 16: the dot only beside a journey
                if getattr(self, "_guide_asked", 0):   # (looked already: with no journey then)
                    self._guide_soon.start()           # the path's first step: there is a journey to open now
        if self.duties.pop.isVisible():
            self.duties.pop.place()

    def _journey_coming(self):
        """FRICTION-WINDOW L4: the journey keeper asked for its run now (`Services.journey_brought`: a look waiting for
        its quiet time is taken at once) -> whether one is on its way (that look, or a background Generate that brings
        it): only then does the bar promise *in a moment*. Never reopens the journey by itself (laptop fixes)."""
        s = self.services
        brought = getattr(s, "journey_brought", None)
        if brought is None:
            return False
        return bool(brought("journey")) or _redraw_coming(s)

    def _open_journey(self, *_checked, asked=False, control=None, at=None, episode=None):
        """*Journey ↗* in the header — and (`asked`, W3.1a S5) Up Next's *N new
        words ↗*: with none on disk the entries go, and a click from Up Next says why in the bar. The only ways the
        journey opens: a Generate writes it and never opens it (laptop fixes). Round 8 row 45: one press for all four
        (`press.run`): `control`'s arc turns (or `at`: the row's ↗, ⋯; neither: the bar's) until the browser was
        asked, and a click meanwhile, from any of them, does nothing. `episode` (Up Next's ↗, a row's ⋯ *See it in your
        journey*; Sonic 2026-10-24): the report opens ON it, its panel shown (`journey_file`); every other way in opens
        where the report opens by itself. -> the press, or None."""
        def done(opened):
            if opened and self.duties is not None and self.duties.guide_panel is not None:
                self._guide_moment("journey")       # the path's first step: the journey really opened
            if opened == JOURNEY_LACKS:             # JO-1: opened where it opens by itself; the bar says why
                joins = self._journey_coming() if getattr(self, "_d29", False) else False
                self.say((strings.JOURNEY_JOINS if joins else strings.JOURNEY_NOT_YET).format(ep=episode.label))
                return
            if opened == JOURNEY_OLD_LOOK:          # a6 #5 (A6W-2): its new look waits for the Generate that's due
                self.say(strings.by_itself(self, strings.JOURNEY_LOOK_LATER, strings.JOURNEY_LOOK_LATER_AUTO))
                return
            if opened:
                return
            if self.duties is not None:
                self._show_journey(False)
            if asked:
                self.say(strings.by_itself(self, strings.JOURNEY_NONE_TIP, strings.JOURNEY_NONE_TIP_AUTO))

        def failed(info):
            self.say(strings.JOURNEY_FAILED.format(why=info[0]))
        file = journey_file(episode)
        item = getattr(episode, "id", None) if file else None      # (E-NAMES: the item, two shows' 第01集 apart)
        return qpress.run(control, "journey:open", self.services.open_journey,
                          *((file,) if file else ()) + ((item,) if item is not None else ()), then=done,
                          failed=failed, win=self, at=at)

    # the bar's marks
    def _show_automation(self, state):
        d = self.duties
        if needs_asked(state, d.auto_state) and getattr(self, "needs_you", None) is not None:
            self.needs_you.synced()
        known = getattr(state, "known", None)
        if known is not None and known != getattr(d.auto_state, "known", None):
            self._previews_moved()                         # W3.1b: new known words move the bands' numbers
        d.auto_state = state
        junban = getattr(state, "junban", None)
        if junban and junban != d.junban_said:             # 順's line, once (the Tk `_on_junban_auto`: IK-23)
            d.junban_said = junban
            self.toasts.show(junban, why=self._job_cause("junban"))   # help cards: the job's own cause (one record)
        payoff = getattr(state, "payoff", None)
        if payoff and payoff != d.payoff_said:             # the review loop's *From your phone*, once a sync
            d.payoff_said = payoff
            self._show_payoff(payoff)
        withdrawn = getattr(state, "withdrawn", None)
        if withdrawn and withdrawn != d.withdrawn_said:     # the one-time pass's rows taken back, once
            d.withdrawn_said = withdrawn
            self._show_withdrawn(withdrawn)
        known = getattr(state, "known", None)
        self._known_road()
        if d.known.set_known(known, strings.BAR_KNOWN_TIP):     # W3.1a: the known corner (repainted on a change only)
            d.paints[d.known] = d.paints.get(d.known, 0) + 1
        if not self.services.settings.get().get("anki_sync_auto"):
            key = "off"
        else:
            key = state.sync if state.sync in strings.BAR_ANKI else None
        words = tip = ""
        if key is not None:
            words, tip = strings.BAR_ANKI[key], strings.BAR_ANKI_TIP[key]
            if key == "synced" and getattr(state, "moved", None):
                tip = strings.BAR_ANKI_TIP["synced-moved"].format(moved=strings.moved_words(state.moved))
            elif key == "failed":
                tip = tip.format(message=state.message or "")
        # W3.1a: the emerald, lit while Anki answers, dark when closed / failed / off — the words say which, in its
        # hover. *N waiting* (W31A-2) comes from the status service's `backlog`, in `show_status`.
        if d.anki.show_state(key, words, tip):
            d.paints[d.anki] = d.paints.get(d.anki, 0) + 1
        sync = getattr(state, "sync", None)                # Kantan-B1 (B3): 順's deck amber only once Anki answers —
        if sync in ("syncing", "synced", "anki-closed"):   # ... the sync's own answer (with the switch off too: a
            self.phase.set_anki(sync != "anki-closed")     # ... sync you asked), else `_look_for_anki`'s
        if sync != getattr(self, "_words_sync", None):     # Hover-W: a known-words sync just ended: Anki read again
            if sync == "synced":
                self._words_anki(force=True)
            self._words_sync = sync

    def _known_clicked(self):
        """Q30: a click on the known-words count syncs now, through the automation's one sync path (`sync_now`: the
        automatic sync's own job, forced, and with the automatic sync off too — the user asked; it ends as every sync
        does). A click while one runs adds nothing. With no decks chosen yet, or the first sync not made (always the
        user's own, in the Anki window), the Anki window opens instead. Round 8 row 45: the press shows on the count's
        hairline from the frame of the click (`KnownCorner.press_look`), before the sync is asked for, until that sync
        (or the one already running) ends or the answer says why not; a click meanwhile asks nothing. Every ask is
        answered (A-2: a sync that couldn't be asked for says "failed", a closed automation "closed"), so the press
        always ends. Its job is followed by hand (`_known_followed`) until P3's `press.follow`."""
        automation = self.services.automation
        if automation is None:
            return
        if self._known_relay is None:
            self._known_relay = bridge.Relay(self)
            self._known_relay.said.connect(self._known_answer)
        p = qpress.begin(self.known, "known:sync", win=self)
        if p is None:
            return
        self._known_press, self._known_answered = p, False
        automation.sync_now(then=self._known_relay.call)

    def _known_answer(self, why):
        """The click's answer (AutoSync's own): no decks or no first sync opens the Anki window; a refusal is said in
        the bar (AD-6: an update staged, a sync already running), never nothing. A sync started, or one already
        running: its hairline shows it until its job ends (`_known_followed`)."""
        self._known_answered = True
        if why not in (None, "running"):
            self._known_followed(ended=True, failed=why == "failed")
        else:
            self._known_followed()
        if why in ("no-decks", "never-synced"):
            from app.qt import windows
            op = next((op for op in windows.OPENERS if op.name == "anki"), None)
            if op is not None:
                windows.launch(self, op)
        elif why in strings.FOOT_KNOWN_REFUSED:
            self.say(strings.FOOT_KNOWN_REFUSED[why])

    def _known_followed(self, ended=False, failed=False):
        """Round 8 row 45: the click's press ends once it was answered and no sync runs (the registry's views), or at
        once (`ended`: nothing was started; `failed`: it couldn't be asked for)."""
        p = self._known_press
        if p is None or not p.live() or not self._known_answered:
            return
        if ended or not self.known.syncing:
            self._known_press = None
            qpress.end(p, self, failed=failed, why=strings.FOOT_KNOWN_REFUSED.get("failed") if failed else None)

    def _known_road(self):
        """IK-7: the count's hover names what a click does — the page's known-words road, one rule
        (`settings_catalog.known_road`): this language's Anki decks chosen, a sync; none, the Anki window."""
        d = self.duties
        if d is None:
            return
        from app.qt import settings_catalog as catalog
        settings = self.services.settings.get()
        d.known.set_road(catalog.known_road(settings, settings.get("target_language") or "ja"))

    def _read_level(self):
        d = self.duties
        if d is not None:
            d.level_asked += 1                             # W3.1b: an older answer never moves the pop's slider
            asked, level = d.level_asked, self.services.level
            # a bound method (`_level_answer`) as the answer: Qt drops it with the window
            bridge.run_in_worker(lambda: (asked, level()), then=self._level_answer)

    def _level_answer(self, answer):
        asked, level = answer
        if self.duties is not None and asked == self.duties.level_asked:
            self._show_level(level)

    def _show_level(self, level):
        from app import word_selection
        band, automatic, words, mode, n = (tuple(level) + (None,) * 3)[:5]
        name = word_selection.band_label(band) if band else ""
        if mode == "list":                                  # WL-4 (his 8): the chip names the list, its tip the count
            text = strings.BAR_LEVEL_LIST
            tip = (strings.BAR_LEVEL_LIST_TIP.format(n=n) if n is not None else strings.BAR_LEVEL_LIST_NONE_TIP)
        elif automatic and name and words is not None:     # Kantan-B1 (B1): its list's size, the band in the menu
            text = strings.BAR_LEVEL_AUTO_WORDS.format(words=words)
            tip = strings.BAR_LEVEL_AUTO_WORDS_TIP.format(words=words, band=name)
        elif automatic:
            text = strings.BAR_LEVEL_AUTO.format(band=name) if name else strings.BAR_LEVEL_AUTO_NONE
            tip = strings.BAR_LEVEL_AUTO_TIP.format(band=name) if name else \
                strings.by_itself(self, strings.BAR_LEVEL_AUTO_NONE_TIP, strings.BAR_LEVEL_AUTO_NONE_TIP_AUTO)
        else:
            text, tip = name, strings.BAR_LEVEL_TIP.format(band=name)
        d = self.duties
        d.level_tip = tip if text else strings.LEVEL_WAITING
        d.level_text = text or strings.LEVEL_WAITING
        settings = self.services.settings.get()
        waiting = bool(automatic and not band)             # Automatic with no numbers yet: no band to show (S16)
        if waiting:
            band = (((settings.get("logic") or {}).get("selection") or {}).get("band"))
        coverage = n if mode == "coverage" else None       # WL-4: the language's own choice, read on the worker
        word_list = (-1 if n is None else n) if mode == "list" else None
        d.pop.set_level(band, automatic, waiting=waiting, coverage=coverage, word_list=word_list)
        self._paint_level()
        self._best_shown(mode == "list")             # --- WL-5: the link only while *Word list* picks the words

    # W3.1b: the Level menu's slider, Automatic and readout
    def _level_write(self, value):
        """A band picked in the pop (its key: Automatic goes off with it, S2) or Automatic flipped
        ({"logic.selection.auto": bool}): written as Settings' level row writes it (`settings_catalog.change`, only what
        differs) through the settings service (queued: this thread never writes). The rest follows the write:
        `_duty_settings` reads the level again and the journey keeper hears it."""
        from app.qt import settings_catalog as catalog
        s = self.services
        try:
            changes, _update = catalog.change(catalog.ROW["level"], s.settings.get(), self.language, value)
        except (ValueError, TypeError) as e:
            applog.log("shell", f"level: {e}")
            return
        if changes:
            s.settings.set(changes)

    def _level_automatic(self, on):
        """Automatic flipped in the pop. Off, the band it was showing becomes yours, in the same write (2.x's D3: the
        list doesn't change the moment you switch it off) — only when that band was read (not while it waits)."""
        value = {"logic.selection.auto": bool(on)}
        pop = self.duties.pop
        if not on and pop.level is not None and pop.level[1] and not pop.waiting:
            value["logic.selection.band"] = pop.slider.value()
        self._level_write(value)

    def _previews_moved(self):
        """What the bands' numbers read moved (the library, the index, the known words, a key they read, the
        language): read again now while the pop is open, else at its next opening (S19: never on an opening alone)."""
        d = self.duties
        if d is None:
            return
        d.previews_dirty = True
        if d.pop.isVisible():
            self._read_previews()

    def _read_previews(self):
        """Every band's numbers for the pop's readout (`settings_live.read_previews`), on a worker — only when
        something they read moved since the last read, one at a time, once more if asked meanwhile."""
        d = self.duties
        if d is None or not d.previews_dirty or d.pop.coverage is not None:
            return                                         # nothing moved, or coverage mode: no numbers shown
        if d.previews_busy:
            d.previews_again = True
            return
        d.previews_busy, d.previews_again, d.previews_dirty = True, False, False
        language, settings = self.language, self.services.settings

        def read():
            from app.qt import settings_live
            return language, settings_live.read_previews(settings_service.thaw(settings.get()), language)
        # bound methods as the answers: Qt drops them with the window
        bridge.run_in_worker(read, then=self._previews_read, failed=self._previews_failed)

    def _previews_read(self, answer):
        language, previews = answer
        d = self.duties
        if d is None:
            return
        d.previews_busy = False
        if d.previews_again:
            self._read_previews()
            return
        if language == self.language:                      # a language left meanwhile: its numbers never shown
            d.pop.set_previews(previews)

    def _previews_failed(self, info):
        applog.log("shell", f"the level's numbers: {info[0]}")
        d = self.duties
        if d is not None:
            d.previews_dirty = True                        # asked again at the next opening
            self._previews_read((None, None))

    def _paint_level(self):
        """W3.1a: the level ▾ — its words, its tooltip (the level, then its mark's words) and its mark: Generate failed
        (amber), stale, or the journey's sentences catching up (`frame.level_mark`); repainted only on a change."""
        d = self.duties
        gen, state = d.module.gen, d.generate_state
        stale = state is not None and state.state == gen.STALE and not getattr(self, "_d29", True)   # L2: it comes
        mark = frame.level_mark(state is not None and state.state == gen.FAILED, stale,
                                self._journey_owed())
        tip = (strings.LEVEL_TIP_MARK.format(level=d.level_tip, mark=strings.LEVEL_MARKS[mark]) if mark
               else strings.LEVEL_TIP.format(level=d.level_tip))
        changed = d.level.set_level(d.level_text, tip)
        if d.level.set_mark(mark) or changed:
            d.paints[d.level] = d.paints.get(d.level, 0) + 1

    def _show_payoff(self, payoff):
        """The review loop's payoff (Kyou-LR, mock 03-payoff-toast): *From your phone: 3 known · 2 to swap · 1 ignored*
        with *Undo* — that sync's moves put back on the automation's worker (the word lists only; the cards stay as
        the learner left them), its answer said in a toast. Another language's sync: not shown here."""
        language, sync_id, known, swap, ignored = payoff
        automation = self.services.automation
        if language != self.language:
            return
        if getattr(self, "_payoff_relay", None) is None:
            self._payoff_relay = bridge.Relay(self)
            self._payoff_relay.said.connect(
                lambda answer: self.toasts.show(strings.LOOP_UNDONE if answer and answer.get("undone")
                                                else strings.LOOP_UNDO_FAILED))

        def undo():
            automation.undo_payoff(language, sync_id, then=self._payoff_relay.call)
        self.toasts.show(strings.LOOP_PAYOFF.format(known=known, swap=swap, ignored=ignored),
                         undo=undo if automation is not None else None, tip=strings.LOOP_PAYOFF_TIP)

    def _show_withdrawn(self, withdrawn):
        """The one-time pass of rows following their card (KNOWN-COUNT): *↩ N known rows taken back* with *Undo* —
        those rows put back and kept, on the automation's worker, its answer said in a toast. Whichever language's
        sync made it: the pass is made once, so its Undo is never kept from the learner."""
        language, at, n = withdrawn
        automation = self.services.automation
        if getattr(self, "_withdrawn_relay", None) is None:
            self._withdrawn_relay = bridge.Relay(self)
            self._withdrawn_relay.said.connect(
                lambda back: self.toasts.show(strings.WITHDRAWN_UNDONE if back is not None
                                              else strings.WITHDRAWN_UNDO_FAILED))

        def undo():
            automation.undo_withdrawn(language, at, then=self._withdrawn_relay.call)
        self.toasts.show(strings.WITHDRAWN_PASS.format(n=n), undo=undo if automation is not None else None,
                         tip=strings.WITHDRAWN_PASS_TIP)

    def _job_cause(self, kind):
        """The newest `kind` job's cause in the registry (help cards §5.2: a toast reads its job's record, never a copy
        of its own), or None."""
        try:
            views = [v for v in self.services.registry.snapshot() if v.kind == kind]
        except Exception:
            return None
        return getattr(views[-1], "cause", None) if views else None

    def _show_chores(self, state):
        notice = getattr(state, "notice", None)
        if notice and notice != self.duties.notice:        # Connect's line, once: a toast
            self.duties.notice = notice
            from app.connect import notice as notice_module    # help cards: the notice names what came, from where
            from app.services import causes
            why = causes.Cause(strings.WHY_NOTICE, None, "arrivals") if notice_module.names_arrivals(notice) else None
            self.toasts.show(notice, why=why)

    # the update
    def _show_update(self, state, force_cards=False):
        d = self.duties
        d.update_state = state
        look = d.module.update_mark_look(state)
        m = d.update_mark
        d.update_applies = look is not None and self.standing.shows(d.module.update_mark_key(state),  # nothing to
                                                                   standing_service.UPDATE)   # say, or ✕: hidden
        if look is not None and (m.text() != look[0] or m.toolTip() != look[1]):
            m.setText(look[0])
            m.setToolTip(look[1])
            m.setAccessibleName(look[0])
            d.paints[m] = d.paints.get(m, 0) + 1
        self._paint_slot()                                 # W31A-1: it holds the slot unless a failure does
        d.sheet.show_state(state)
        if state.state in ("none", "failed") and d.sheet.isVisible():
            d.sheet.hide()                                 # nothing on offer: the sheet goes (hidden: no cancel)
        if state.open_now:
            self.open_update_sheet()                       # a critical release, once (the service says when)
        if state.updated and state.updated != d.updated_said:
            d.updated_said = state.updated                 # *Updated to v… ✓*, once (the Tk reconcile: IK-23)
            number = preview_number(state.updated)
            panel = getattr(d, "guide_panel", None)
            if number and panel is not None:               # BETA-AUTO: a 🔥 preview went in at the last close —
                buttons = [(strings.PREVIEW_UPDATED_OPEN, strings.PREVIEW_UPDATED_TIP, panel.open)]   # its What's
                if state.back_to:                          # new one press away, and ↩ Back while there is one
                    buttons.append((strings.PREVIEW_UPDATED_BACK.format(version=state.back_to),
                                    strings.PREVIEW_UPDATED_BACK_TIP, self._go_back_from_toast))
                self.toasts.show(strings.PREVIEW_UPDATED.format(n=number), long=True, buttons=buttons)
            else:
                self.toasts.show(strings.UPDATED.format(version=state.updated))
        unseen = tuple(f.text for f in state.needs_you if not f.seen)
        if unseen != d.update_unseen:
            d.update_unseen = unseen
            self.services.status.refresh_soon()            # its newest unseen failure on, or off, the bar (HR-23)
        if d.cards.show_state(state, logs=bool(self._logs_folder)) or force_cards:
            self._paint_needs()

    def _go_back_from_toast(self):
        """The 🔥 toast's ↩ Back (BETA-AUTO): BETA-CHANNEL's `go_back` on a worker — the update's own path, its sheet's
        wait and hand-over states."""
        updates = self.services.updates
        if updates is not None:
            bridge.run_in_worker(updates.go_back)

    def open_update_sheet(self):
        d = self.duties
        if d is None or d.update_state is None or d.update_state.state in ("none", "failed"):
            return
        d.sheet.show_state(d.update_state)
        d.sheet.open()
        d.sheet.raise_()

    def _update_action(self, name, key):
        """A click on the sheet or a Needs you card, sent to the update service on a worker. Round 8 row 45: a press —
        the clicked button's arc turns (`_update_control`) from the frame of the click until the service answered."""
        u = self.services.updates
        control = self._update_control(name, key)
        if name == "start":
            qpress.run(control, "update:start", u.start, win=self)
        elif name in ("download", "notes"):
            qpress.run(control, f"update:{name}", u.open_download, win=self)
        elif name == "skip":
            self.duties.sheet.hide()
            bridge.run_in_worker(u.skip, key)              # `skipped_version` written, nothing else
        elif name == "stop":
            qpress.run(control, ("update:stop", key), u.stop, key, win=self)
        elif name == "stop-all":
            qpress.run(control, "update:stop-all", u.stop, win=self)
        elif name == "cancel":
            self.duties.sheet.hide()
            self._cancel_update()
        elif name == "logs":
            self.open_logs(key, control=control)           # a failure's card: its report's folder, when it has one

    def _update_control(self, name, key):
        """The sheet's or the update card's button that sent `name` (a program's *Stop* by its `key`), or None."""
        sender = self.sender()
        if sender is None or not hasattr(sender, "findChildren"):
            return None
        return next((b for b in sender.findChildren(QPushButton) if b.property("action") == name and b.isVisible()
                     and (name != "stop" or b.property("program") == key)), None)

    def _cancel_update(self):
        """The update cancelled (its sheet has closed: the bar's arc turns until the service answered)."""
        s = self.services
        qpress.run(None, "update:cancel", s.updates.cancel, win=self,
                   then=lambda cancelled: cancelled and bridge.run_in_worker(s.automation.update_cancelled))

    def _quit_for_update(self, _value=None):
        """The update hands over (its `on_quit`): the window closes, and the app with it — at once: the update waited
        for the Anki writers itself (its wait list), and the updater waits on this process."""
        self._quit = "ready"
        self.close()
        QApplication.quit()
    # --- end W3.5 ------------------------------------------------------------------------------------------------ #

    # --- the look ------------------------------------------------------------------------------------------- #
    def set_look(self, text_size=None):
        """Settings › App › Text size (W3.3 calls it): saved through the settings service, and applied at once
        (LIVE_LOOK) — else *Restart to apply* in the bar. One theme in 3.0 (RS-1): no theme to pick (themes, 3.1).
        -> the milliseconds the switch took, or None."""
        current_size = style.current()[1]
        text_size = text_size if text_size in theme.TEXT_SIZES else current_size
        self.services.settings.set({"text_size": text_size})
        if not LIVE_LOOK:
            self.say(strings.RESTART_TO_APPLY)
            return None
        return self._apply_look(text_size)

    def _apply_look(self, text_size):
        theme_name, _size, language = style.current()
        ms = style.apply(QApplication.instance(), theme_name, text_size, language)
        titlebar.apply(self, theme_name)
        self._apply_sizes()
        self.update()
        return ms

    def restart(self, move=False):
        """*Restart now* (Settings › Text size; laptop fixes row 15): the window closes the quit's way — what can't
        stop part-way ends first (E20), the window state is saved (size, place, this tab), the settings written — and
        `main` starts the same program again once the quit is over, the store's close included (`relaunch`). Offered
        only while no Generate runs (`generating`). `move` (Fresh library: *Start over*, a Started-over *Put back*,
        the request written first): that start's gate runs the move (`MOVE_START`, P16)."""
        self.restart_asked = True
        self.restart_move = self.restart_move or bool(move)
        self.close()

    def generating(self):
        """Whether a Generate waits or runs (the registry's newest snapshot): a quit now would stop it (B2-3)."""
        return jobs_module.generating(self._jobs)

    # --- overlays --------------------------------------------------------------------------------------------- #
    def register_overlay(self, overlay):
        """An in-window overlay (tray, sheet, panel, popover): Esc, Back and a click outside close it (05 §5.4)."""
        self.router.register(overlay)

    # --- SRC W1b: the source folders (app/services/source_looks.py; the RUNBOOK §1b S4, S10 / D5, S14 / D6) -------- #
    def _start_looks(self):
        """After the first frame: the looks made for the library open, and the first look after start (a full one).
        Their module (`app/services/source_looks.py`, with `app/sources.py`'s and `app/audiobooks.py`'s patterns) is
        read on a worker, never on this thread: read here, in the first frame's step, it took turns at Python's lock
        with the numbers' plan read and held this thread 250–310 ms at 2,000 files (E-L2W, level 2); the looks are made
        here once it is in (`_looks_module_in`)."""
        if self.looks is None and getattr(self.services, "source_looks", None) is None \
                and LOOKS_MODULE not in sys.modules:
            bridge.run_in_worker(importlib.import_module, LOOKS_MODULE, then=self._looks_module_in,
                                 failed=lambda _e: self._looks_module_in(None))
            return
        if self.looks is None:
            self._open_looks(self.services.writer)
        self.look_at_sources(focused=True)

    def _looks_module_in(self, _module):
        """(This thread.) The looks' module read on its worker: the looks made and the first look asked, as
        `_start_looks` does — none once the window closed or its quit began (a failed read: made here, as before)."""
        closing = getattr(self.services, "closing", None)
        if sip.isdeleted(self) or self._quit is not None or (closing is not None and closing.is_set()):
            return
        if self.looks is None:
            self._open_looks(self.services.writer)
        self.look_at_sources(focused=True)

    def _open_looks(self, writer):
        """The looks for `writer`'s library (its opener: a store handle of their own, on their own worker) — a test's
        `services.source_looks` first; the previous ones closed. None without an opener (no library)."""
        looks = getattr(self.services, "source_looks", None)
        if looks is None:
            opener = getattr(writer, "opener", None)
            if opener is not None:
                from app.services.source_looks import SourceLooks
                settings = self.services.settings
                language = getattr(writer, "language", None) or self.language     # (a switch on its way: the library's)
                looks = SourceLooks(opener, language, rules=lambda: settings.get().get("placing_rules"))
        old, self.looks = self.looks, looks
        if old is not None and old is not looks:
            old.close()
        if looks is not None:
            looks.on_result = self._looks_said
            looks.on_ended = lambda told, why: self._ended_relay.call((told, why))
            looks.on_progress = lambda path, found, shows: self._progress_relay.call((path, found, shows))
            looks.on_videos = self._videos_moved
        self._follow_folders(looks)
        return looks

    def _videos_moved(self):
        """(The looks' index worker.) VIDEO-FOUND: a video turned up or left: the ▶ of the episodes on screen follow."""
        moved = getattr(getattr(self.services.library, "play", None), "index_moved", None)
        if moved is not None:
            moved()

    def _follow_folders(self, looks):
        """SRC W1b / K7 / A4B-8: each arrival from a source folder names its folder (where its original sits, the
        looks' `folders(..., detail=True)`) — asked and named by the reader on its own thread, never this one's: a new
        view at 20,000 arrivals cost ~15 ms here. The reader shown asks these looks from now on (None: no looks)."""
        reader = self._reader_shown
        follow = getattr(reader, "follow_folders", None)
        if follow is None:
            return
        asks = getattr(looks, "folders", None)
        follow(None if asks is None else (lambda ids, then: asks(ids, then, detail=True)))

    def _looks_said(self, summary):
        """(The looks' worker.) A look's summary, with the offline lines hidden (round 8 row 54: the seen file, pruned
        by it first — `standing.looked`), to the window's thread."""
        self._sources_relay.call(standing_service.looked(self.language, summary))

    def _follow_looks(self, writer):
        """A language switch: that library's folders, looked at once (its own cadence); the last one's line goes."""
        self._open_looks(writer)
        self.sources = ()
        self.sources_listed = self.looks_failed = False
        self.offline_hidden = set()
        self._show_offline()
        self._show_kept_out()
        # Settings' lines: the language open's, its listing asked for (never "No folders yet" while it is on its way)
        self.sources_seen.emit({"language": self.language, "sources": [], "listing": self.looks is not None})
        if self.looks is not None:
            self.looks.listing()
        if self._first_painted:
            self.look_at_sources(focused=True)

    def in_front(self):
        """The window shown, not minimized and the active one (SRC-9: no look while it is behind or minimized)."""
        return self.isVisible() and self.isActiveWindow() and not self.isMinimized()

    def look_at_sources(self, focused=False, refreshed=False):
        """On focus (`focused`), Refresh (`refreshed`) or the tick: a look when `sources.due` says so, on the looks'
        worker (never this thread). -> True when one was asked."""
        if self.looks is None or self._quit is not None:
            return False
        return self.looks.asked(focused=bool(focused), refreshed=bool(refreshed), shown=self.in_front())

    def refresh_sources(self, control=None):
        """Refresh (the Refresh key; Settings' *Look again*): every folder looked at in full, now. Round 8 row 45: a
        press — `control`'s arc turns (none, the Refresh key's: the bar's) until the look ends (`_look_ended`: its
        summary, or a look that couldn't run, said in the bar; `REFRESH_CAP_S` at most, a backstop). Nothing to look
        with: nothing marked (it answers at once). A second press while one is live does nothing (A3)."""
        if self.looks is None or self._quit is not None:
            return False
        p = qpress.begin(control, "sources:refresh", win=self)
        if p is None:
            return False
        self._refresh_press = p
        QTimer.singleShot(int(REFRESH_CAP_S * 1000), lambda: self._refresh_ended(p))
        return self.look_at_sources(refreshed=True)

    def _refresh_ended(self, p=None, why=None):
        """Refresh's press ends: a look ended (`why`: it couldn't run — the press failed, said in the bar), or its
        cap passed (`p`, that press only)."""
        live = self._refresh_press
        if live is None or (p is not None and live is not p):
            return
        self._refresh_press = None
        if live.live():
            qpress.end(live, self, failed=why is not None, why=why)
            if why is not None:
                self.say(strings.REFRESH_FAILED.format(why=why))

    def _look_ended(self, answer):
        """A look ended (its summary, if any, came first: the same worker, the same order)."""
        told, why = answer
        self._refresh_ended(why=None if told else (why or strings.REFRESH_NOT_LOOKED))
        if not told:                                      # SUBS-ASK-2: a look that failed is one that is done
            self.looks_failed = True
            self._show_offline()

    def _sources_looked(self, summary):
        """A look's (an add's, a stop's) summary: the offline line, and Settings' row (`sources_seen`)."""
        if not isinstance(summary, dict) or summary.get("language", self.language) != self.language:
            return                                        # B2: a language left never paints over the one open
        self.sources = tuple(summary.get("sources") or ())
        self.sources_listed, self.looks_failed = True, False
        self._refresh_ended()                             # round 8 row 45: Refresh's press, ended by its look
        self.offline_hidden = (self.offline_hidden | set(summary.get("kept_lines") or ())) & \
            standing_service.not_back(self.sources)       # round 8 row 54: a folder back lets its ✕ go
        self._show_offline()
        if getattr(self, "needs_you", None) is not None:  # 06: the manga volumes with no text yet
            self.needs_you.manga_in([dict(v, root=r["id"]) for r in self.sources if r.get("on", True)
                                     for v in r.get("raw") or ()], self.language)
        self._show_kept_out()                             # alpha 4 (Mattias #8): New arrivals' kept-out foot
        looks = getattr(self.services.library, "play", None)
        if looks is not None and summary.get("moved"):   # row 55: a video come beside an original: ▶ looked again
            looks.again()                                 # (IK-1: a look that changed nothing looks at nothing)
        if summary.get("moved") or summary.get("books_paired"):     # MV-2: Connect's episodes waiting on a video go on
            self._kick_connect(summary.get("moved"), summary.get("books_paired"))    # — a *Find its folder…* answered
        if summary.get("unfinished_reset"):              # LF-11: a fresh library a kill stopped, once a run
            from app.qt import settings_strings, windows
            windows.say_in_bar(self, settings_strings.FRESH_UNFINISHED.format(folder=summary["unfinished_reset"]))
        self.sources_seen.emit(summary)

    def _kick_connect(self, videos, paired=0):
        """MV-2: Connect kicked on a worker (`kick.kick`: started, or the one running woken; nothing while it's off):
        a look recorded videos for known episodes, and a job of theirs waiting on *No video* waits only for its next
        start (`runner._wait`'s parking) — the next start is now, as a *Link…* is (`window_link`). Only while Connect's
        last look (the feed, in memory) has an episode on *No video*: a look that found a new episode's video starts
        nothing (S19). `paired` (NEEDS-LATE): audiobooks the look laid beside their book — Connect asks about a mined
        one's earlier cards (`runner._add_audio_offers`) in this sitting, not at its next start; never on top of an
        update's re-read (its end starts Connect itself: FIRST-START)."""
        from app.connect import feed as connect_feed_module
        from app.connect import kick
        from app.services import gentle as gentle_module
        try:
            latest = connect_feed(self.language, self.services.settings).latest()
            videos = bool(videos) and any(i.kind == connect_feed_module.NO_VIDEO for i in latest.items.values())
            if not videos and (not paired or gentle_module.rereading() is not None):
                return
            settings = settings_service.thaw(self.services.settings.get())
        except Exception as e:
            applog.log("connect", f"Connect wasn't started after a look: {e!r}")
            return
        bridge.run_in_worker(lambda: kick.kick(settings, videos=videos),
                             failed=lambda info: applog.log("connect", f"Connect's start: {info[0]}"))

    def _play_not_found(self, item_id):
        """A ▶ press found nothing to open (row 55 A-7): that episode's ▶ looked at again, on the looks' worker."""
        looks = getattr(self.services.library, "play", None)
        if looks is not None:
            looks.recheck([item_id])

    def _offline_shown(self):
        """[(key, path, items)] of the folders the offline line names: away, and not hidden by its ✕ — a GONE one is
        *Needs you*'s card (T6), on the line only in a window with no *Needs you* (no library)."""
        from app.services.source_looks import offline
        shown = ((standing_service.offline_key(path), path, n)
                 for path, n in offline(self.sources, gone=getattr(self, "needs_you", None) is None))
        return [s for s in shown if s[0] not in self.offline_hidden]

    def folders_looked(self):
        """SUBS-ASK-2: may *Needs you* ask what a folder's look settles by itself (a file gone, a video missing, an
        audiobook's book)? Once every folder being read had its look this run and none runs or waits — or the looks
        failed, hang, or there are none here (a library the window can't open)."""
        looks = self.looks
        if looks is None:                                 # not made yet (the first frame), or never
            return getattr(self.services.writer, "opener", None) is None
        reading = getattr(looks, "reading", None)
        if reading is None:
            return True
        if reading():                                     # (first: the look after one that failed is waited for too)
            return False
        return self.looks_failed or self.sources_listed and all(
            r.get("looked", r.get("reachable") is not None) for r in self.sources if r.get("on", True))

    def _gone_shown(self):
        """T6: the looks' rows of the folders that are GONE whose *Needs you* card stands (not hidden by *Keep
        waiting*); none in a window with no *Needs you*."""
        if getattr(self, "needs_you", None) is None:
            return []
        from app.services.source_looks import gone
        return [r for r in gone(self.sources) if standing_service.offline_key(r["path"]) not in self.offline_hidden]

    def offline_text(self):
        """The offline line's words for `sources` (empty: every folder reachable, not looked at yet, or hidden)."""
        lines = []
        for _key, path, n in self._offline_shown():
            if n == 1:
                lines.append(strings.SOURCES_OFFLINE_ONE.format(path=path))
            elif n:
                lines.append(strings.SOURCES_OFFLINE.format(path=path, n=n))
            else:
                lines.append(strings.SOURCES_OFFLINE_NONE.format(path=path))
        return " · ".join(lines)

    def _show_offline(self):
        """Repainted only when its words moved (S19); shown while there are any — and 届 amber while it is (the
        phase strip, Q1: a folder offline waits on you)."""
        text = self.offline_text() if self.sources else ""
        self.offline_line.show_line(text)
        # a7 (Sonic 2026-10-29: amber only with a decision): a folder offline waits for its drive — words in 届's hover
        self.phase.set_extra(phase_service.ARRIVALS, "offline", "info" if text else None, text)
        # T6: a folder that is GONE is a *Needs you* card — 届 amber while it stands, and its press opens it there
        gone = self._gone_shown()
        words = (strings.PHASE_FOLDER_GONE.format(name=os.path.basename(os.path.normpath(gone[0]["path"])))
                 if len(gone) == 1 else strings.PHASE_FOLDERS_GONE.format(n=len(gone)))
        if gone:
            self.phase.set_extra(phase_service.ARRIVALS, "gone", "needs", words, GONE_GO)
        else:
            self.phase.set_extra(phase_service.ARRIVALS, "gone")
        if getattr(self, "needs_you", None) is not None:      # (judged: every folder being read was looked at —
            judged = self.sources_listed and all(r.get("reachable") is not None   # none read, once listed: K1's
                                                 for r in self.sources if r.get("on", True))   # card waits on no look)
            self.needs_you.gone_in(gone, self.language, judged=judged)

    def moves_saving(self, on):
        """The drag's writer holds moves for a busy store (`moves.Writer.on_saving`): 届 waits while it does."""
        self.phase.set_extra(phase_service.ARRIVALS, "saving", "waiting" if on else None, strings.MOVE_WORDS["saving"])

    def _sources_progress(self, said):
        """A folder being read for the first time (+ Add): its count so far, in the bar."""
        path, found, shows = said
        name = os.path.basename(os.path.normpath(path)) or path
        self.say(strings.SOURCES_READING.format(name=name, found=found, shows=shows))

    # --- end SRC W1b

    # --- showing, closing, remembering -------------------------------------------------------------------- #
    def bring_to_front(self, args=None):
        """A second start handed over: show this window, un-minimised (still maximised if it was), in front. Piyo's
        *Send report* hands over its words this way (`practice.REPORT_ARG`, then the words and what was expected):
        Report a problem opens with them in its form — the learner sends it, never this."""
        state = self.windowState()
        if state & Qt.WindowState.WindowMinimized:
            self.setWindowState(state & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()
        from app.practice import REPORT_ARG
        if args and len(args) >= 2 and args[0] == REPORT_ARG:
            from app.qt import report as qreport
            qreport.open_from_piyo(self, args[1], args[2] if len(args) > 2 else "")

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._first_painted:
            self._first_painted = True
            hud.mark("painted")
            QTimer.singleShot(0, self._frame_flushed)         # after this frame is flushed

    def _frame_flushed(self):
        self.first_frame.emit()
        # W3.1a S1: the stones' sheet asked for now — after the first frame, never inside it (rows painted before it
        # are painted again once, with their stones, when it lands)
        from app.qt import stones
        stones.release(self._stones_hold)
        if self.services.library is not None:                 # (no library: no row, no stone to draw)
            stones.get(self.devicePixelRatioF() or 1.0, style.current()[1])
        if getattr(self.services, "library_after_frame", False) and self._reader_shown is not None:
            self._reader_shown.start()                         # W3.2 P0: the first screen's cache read off the frame
            if self.moves is not None:
                self.moves.start(on_worker=True)               # ... and the writer's first look at the store, its replay
        # --- W3.2 Q6: the covers asked for meanwhile decode now; the disk scan once per open — OPEN-RACE: once the
        # window has booted, as the duties (its own full read of the library and its folder walk took turns at Python's
        # lock with the numbers' first load and the list's first build: nothing the first view with numbers doesn't
        # need goes ahead of it). The boot's watch is armed by the duties' start (`start_duties`, main's first slot on
        # `first_frame`, emitted above); a window opened without it scans at once, as before
        qcovers.release(self._stones_hold)
        framed = self._framed or self._waits_for_settings       # (closed settings: both wait for the duties' start)
        if framed:
            self._when_booted(self.scan_covers)
            if self.boot_gate:
                self._when_booted(self._warm_settings)         # SETTINGS-OPEN 2: Settings' first open made lighter
        else:
            self.scan_covers()
        # YT-DOOR: the doors' modules looked for (+ Add's *YouTube or bilibili…* reads them). Only Settings, the Anki
        # window and setup asked before: a start on another tab left the entry out until one of them was opened.
        from app.qt import windows
        if framed:
            self._when_booted(windows.look)
        else:
            windows.look()
        if not self._waits_for_settings:                       # (closed settings: never by the defaults' placing rules)
            self._start_looks()                                # --- SRC W1b: the first look after start (full)

    def _warm_settings(self):
        """SETTINGS-OPEN 2: Settings' first open made lighter once the window has booted — its modules imported on a
        worker (`_import_settings`: 60–240 ms of the click's stretch), then the icons its frame draws, a few between
        the window's own turns (`settings_page.warm_icons`: ~100 ms of the frame). Nothing once Settings is made."""
        if self.settings_page is None:
            bridge.run_in_worker(_import_settings, then=lambda _none: self._warm_icons(None),
                                 failed=lambda info: applog.log("shell", f"Settings not warmed: {info[1]}"))

    def _warm_icons(self, steps):
        """Settings' icons drawn, at most SETTINGS_WARM_MS a turn (the GUI thread's step), until they are or the
        page is made (it draws what is left itself)."""
        if self.settings_page is not None:
            return
        try:
            if steps is None:
                from app.qt import settings_page
                steps = settings_page.warm_icons()
            t0 = time.perf_counter()
            while steps:                                      # (one a turn at least: always on its way)
                steps.pop(0)()
                if (time.perf_counter() - t0) * 1000 >= SETTINGS_WARM_MS:
                    break
        except Exception as e:                                # a warm-up never troubles the window: the page draws
            applog.log("shell", f"Settings' icons not warmed: {e!r}")
            return
        if steps:
            QTimer.singleShot(0, lambda: self._warm_icons(steps))

    def scan_covers(self, progress=None, then=None):
        """W3.2 Q6: the library's covers from disk (`covers.start_scan`), on a thread of its own — after the first
        frame, and again when another library opens (and from setup's load screen: `progress` / `then`, on the scan's
        thread). -> the scan's thread, or None (no library or no writer)."""
        library, writer = self.services.library, self.services.writer
        if library is None or writer is None:
            qcovers.recheck()                                 # (no scan to end in it: the kept pictures' files)
            return None
        listen = {k: v for k, v in (("progress", progress), ("then", then)) if v is not None}
        return qcovers.start_scan(getattr(library, "opener", None), self.language, writer, **listen)
        # --- end W3.2 Q6

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_bar_coloured", False):
            self._bar_coloured = True
            titlebar.apply(self, style.current()[0])
            self._rest.setFocus(Qt.FocusReason.OtherFocusReason)

    def _restore_state(self, state):
        """Size, place and tab, before the first paint, with the tabs' signals blocked (a restored tab is not a
        click)."""
        screens = [s.availableGeometry() for s in QGuiApplication.screens()]
        rect = valid_geometry(state.get("geometry"))
        if rect is None:
            rect = QRect(-100000, -100000, *DEFAULT_SIZE)  # nothing usable saved: off every screen, so the default
        rect = fit_on_screens(rect, screens)
        rect.setWidth(max(rect.width(), theme.WINDOW_MIN[0]))
        rect.setHeight(max(rect.height(), theme.WINDOW_MIN[1]))
        self.setGeometry(rect)
        self._start_maximized = bool(state.get("maximized"))
        tab = state.get("tab")
        if tab in TABS and tab != "needs":
            self.tab_group.blockSignals(True)
            for b in self.tab_buttons.values():
                b.blockSignals(True)
            try:
                self.tab_buttons[tab].setChecked(True)
                self.pages.setCurrentWidget(self.page_widgets[tab])
                self.vein.go(self.tab_buttons[tab], animate=False)     # W3.1a: there at once, not travelling
                if getattr(self, "ready_screen", None) is not None:   # FIRST-START: the slab over a list tab, as a
                    self._reread_show()                                # press of that tab would show it
            finally:
                for b in self.tab_buttons.values():
                    b.blockSignals(False)
                self.tab_group.blockSignals(False)

    def state_now(self):
        g = self.normalGeometry() if self.isMaximized() else self.geometry()
        return {"version": STATE_VERSION, "geometry": [g.x(), g.y(), g.width(), g.height()],
                "maximized": self.isMaximized(), "tab": self.current_tab()}

    def show_first(self):
        """Show the window as it was left (maximised or not)."""
        if getattr(self, "_start_maximized", False):
            self.showMaximized()
        else:
            self.show()

    # --- E20: closing while an Anki write runs -------------------------------------------------------------- #
    def _finish_first(self):
        """The close while a `wait` job runs (an Anki write mid-batch, the Tk `_replan_finishing`; Generate writing
        your list): the window stays, the bar's one line says why, Generate and the update sheet's actions are off
        (nothing new starts; a Generate before its cancel point is cancelled at once: `Services.begin_quit`, on a
        worker), and the window closes by itself when no such job runs any more — the registry's own signal
        (`_jobs_changed`) — or at `QUIT_FINISH_WAIT`. A second close, or Esc, changes nothing. Once."""
        if self._quit == "waiting":
            return
        self._quit = "waiting"
        waited = jobs_module.waits_at_quit(self._jobs)
        self._quit_line = (strings.QUIT_FINISHING_LIST if waited and all(j.kind == "generate" for j in waited)
                           else strings.QUIT_FINISHING)
        if self._moves_pending():                         # W3.1a, 04 §4.5: the moves still queued go first
            if not waited:
                self._quit_line = strings.MOVE_WORDS["saving"]
            self._moves_waited = False
            began = time.monotonic()
            bridge.run_in_worker(lambda: self.services.finish_moves(began + QUIT_FINISH_WAIT), then=self._moves_idle,
                                 failed=self._moves_idle)
        self.closing.emit()                               # a start from now on waits for the claim (single.py)
        if self.duties is not None:                       # no control that does nothing: nothing new starts now
            self.duties.generate.hold(strings.QUIT_CLOSING_TIP)
            self.duties.sheet.hold(strings.QUIT_CLOSING_TIP)
            self.duties.cards.hold(strings.QUIT_CLOSING_TIP)
        self._quit_timer = QTimer(self)
        self._quit_timer.setSingleShot(True)
        self._quit_timer.timeout.connect(self._close_now)
        self._quit_timer.start(int(QUIT_FINISH_WAIT * 1000))
        if self._status_snap is not None:
            self.show_status(self._status_snap)
        bridge.run_in_worker(self.services.begin_quit,
                             failed=lambda info: applog.log("shell", f"the quit's start: {info[1]}"))
        wait = getattr(self.services, "replan_wait", None)
        if wait is not None:                              # a move's settle, run at once by the host's close (row 7)
            self._replan_waited = False
            bridge.run_in_worker(wait, then=self._replan_idle, failed=self._replan_idle)

    def _replan_idle(self, _ended):
        self._replan_waited = True
        self._jobs_changed(self._jobs)

    def _moves_idle(self, _ended):
        self._moves_waited = True
        self._jobs_changed(self._jobs)

    def _replan_settling(self):
        settling = getattr(self.services, "replan_settling", None)
        return settling is not None and settling()

    def _jobs_changed(self, views):
        self._jobs = views
        # Q30: the count's hover says a sync is running — the automatic one, a click's or the Anki window's
        known = getattr(self, "known", None)
        if known is not None:
            sync = next((v for v in views if v.kind == "anki-sync" and v.state in jobs_module.LIVE), None)
            known.set_syncing(sync is not None)
            got = getattr(sync, "progress", None)           # round 8 row 45: the click's hairline fills as it goes
            if got is not None and got.total:
                known.set_work_share(100.0 * (got.done or 0) / got.total)
            self._known_followed()                          # ... until its sync ends
        card = self._detached_card                          # row 35: all it names ended while it asks (the store's
        if card is not None and not jobs_module.detached_at_quit(views):   # helper at the open runs ~1 s): the
            self._detached_card = None                      # question no longer stands — the close goes on as Quit,
            card.drop()                                     # its default, as E20's wait closes by itself (below)
            self._detached_answer(False)
        if self._quit == "waiting" and self._replan_waited and getattr(self, "_moves_waited", True) and \
                not jobs_module.waits_at_quit(views):
            self._close_now()

    def _close_now(self):
        if self._quit != "waiting":
            return
        self._quit = "ready"
        self._quit_timer.stop()
        self.close()

    # --- row 35: closing while helpers go on without the window ------------------------------------------------- #
    def _ask_detached(self):
        """The close with jobs that outlive the window (`jobs.detached_at_quit`: the library's upkeep, Connect making
        cards — each keeps the program's folder in use until it ends): the window's sheet names them — *Quit* (the
        default, and Esc, Back, a click outside: today's close, they go on) or *Stop and quit* (offered only when one
        is of a kind it may stop, `jobs.STOPPABLE_AT_QUIT`: Connect alone → Quit is the one button). Asked once a close,
        first in it (before E20's wait); never for the update's hand-over, *Restart now* or the session ending (a
        logoff never waits on a sheet). Any other card open in the window is dropped first: the sheet never stacks on
        one. While it asks nothing new starts (every answer quits). A close while it is open is Quit; so is everything
        it names ending while it asks (`_jobs_changed` drops it: the question no longer stands). None under way →
        nothing asked, the close as before. -> True when the close waits for the answer."""
        card = self._detached_card
        if self._quit is not None or self.restart_asked or _session_ending():
            if card is not None:                          # the question no longer stands
                self._detached_card = None
                card.drop()
            return False
        if card is not None:                              # a second close (✕ again) while it asks: Quit
            card.close()
            return True
        if self._detached_answered:
            return False
        detached = jobs_module.detached_at_quit(self._jobs)
        if not detached:
            return False
        from app.qt import confirm
        for other in self.findChildren(confirm.Confirm):  # R35-1: a card already open is dropped, as a close drops it
            if other.answer is None:
                other.drop()
        self._hold_for_sheet()
        labels = strings.QUIT_DETACHED_JOIN.join(dict.fromkeys(j.label for j in detached))
        stoppable = any(j.kind in jobs_module.STOPPABLE_AT_QUIT for j in detached)   # Connect alone: Quit alone
        body = strings.QUIT_DETACHED_BODY if stoppable else ""
        if any(j.kind == jobs_module.CONNECT_KIND for j in detached):       # Connect is never stopped from here
            body = f"{body} {strings.QUIT_DETACHED_CONNECT}".strip()
        self._detached_card = confirm.ask(
            self, strings.QUIT_DETACHED_TITLE.format(labels=labels), body,
            strings.QUIT_DETACHED_STOP if stoppable else None, strings.QUIT_DETACHED_STOP_TIP,
            no=strings.QUIT_DETACHED_QUIT, no_tip=strings.QUIT_DETACHED_QUIT_TIP, default_no=True, danger=True,
            on_answer=self._detached_answer)
        return True

    def _hold_for_sheet(self):
        """While the sheet asks: nothing new starts — gated jobs held, the chores' timers taken back (no new upkeep
        helper the stop wouldn't know), the duties' controls held. Not the quit's start: E20's wait counts from the
        answer."""
        try:
            self.services.hold_starting()
        except Exception as e:
            applog.log("shell", f"holding at the close: {e}")
        if self.duties is not None:
            self.duties.generate.hold(strings.QUIT_CLOSING_TIP)
            self.duties.sheet.hold(strings.QUIT_CLOSING_TIP)
            self.duties.cards.hold(strings.QUIT_CLOSING_TIP)

    def _detached_answer(self, stop):
        self._detached_card = None
        self._detached_answered = True
        if stop:
            # Stop and quit: the registry's live upkeep cancelled — its owner ends its own child through the Popen it
            # holds (at once: no worker, so no close can pass it). Connect is never stopped (`jobs.CONNECT_KIND`).
            try:
                asked = jobs_module.stop_at_quit(self.services.registry)
                if asked:
                    applog.log("shell", f"stopped at the close: {len(asked)} helper(s)")
            except Exception as e:
                applog.log("shell", f"stopping at the close: {e}")
        QTimer.singleShot(0, self.close)                  # the close as before (never inside the card's close)
    # --- end row 35

    def _moves_pending(self):
        """W3.1a: moves the window gave that the store hasn't taken yet (04 §4.5: closing waits for them)."""
        writer = getattr(self.services, "writer", None)
        try:
            return writer is not None and getattr(self, "moves", None) is not None and writer.pending() > 0
        except Exception:
            return False

    def closeEvent(self, event):
        if self._ask_detached():                          # row 35: what outlives the window, named — first
            event.ignore()
            return
        moves = getattr(self, "moves", None)
        if moves is not None:
            moves.close()                                 # a drag running at the close is let go
        held = getattr(self, "_title_words", None)        # --- Hover-W: the word card's worker and store reader go
        if held is not None:
            self._title_words = None
            held[1].close()
        held = getattr(self, "_best", None)               # --- WL-5: *Best to mine next*'s worker and store reader
        if getattr(self, "best_link", None) is not None:
            self.best_link.setVisible(False)              # (no view after this asks again: never a new worker)
        if held is not None:
            self._best = None
            held[1].close()
        qcovers.stop_scan()                               # --- W3.2 Q6: the disk scan stops between titles
        if self._covers_settle.isActive():                # START-COVERS: changed just now: kept before the quit
            self._covers_settle.stop()
            self._keep_first_covers()
        if getattr(self, "_fetcher", None) is not None:  # --- W3.2 L3: the online covers stop (between requests)
            self._fetcher.stop(timeout=0)
            if qcovers.fetcher() is self._fetcher:
                qcovers.use_fetcher(None)
        if self._quit == "waiting" or (self._quit is None and (jobs_module.waits_at_quit(self._jobs)
                                                               or self._replan_settling() or self._moves_pending())):
            event.ignore()                                # E20: what can't stop part-way ends first
            self._finish_first()
            return
        if moves is not None:                             # round 8: a write landing after the window is gone (the quit's
            moves.unwire()                                # last moves) tells no one — never a deleted relay
        self.services.hand_marks.window_gone()            # MARKS-HOLD: a ✓ refused from here on is kept, not put back
        self.closing.emit()                               # single instance stops listening before the window hides
        from app.qt import windows
        windows.close_all(self)                           # W3.4 AD4-4: the ported windows' own closes run (their clean-up)
        self._poll.stop()
        self._look_tick.stop()                            # --- SRC W1b: a look under way stops between files
        if self.looks is not None:
            self.looks.close()
        self.bridge.stop()                                # the quit's service callbacks reach no slot from here
        bridge.drop_answers()                             # ... nor a worker's answer still on its way (row 55)
        state = self.state_now()
        self.hide()
        self.held.stop()                                  # FREEZE-MEASURE: its watcher ends (joined: the window is
        #                                                   hidden), its last line written
        try:
            write_state(self.state_file, state)
        except OSError as e:
            applog.log("shell", f"window state not saved: {e}")
        if self.arrival_numbers is not None:
            self.arrival_numbers.save()                   # CLOSED-2: the next open shows them at once
        app = QApplication.instance()
        app.removeEventFilter(self.app_filter)
        self.tooltips.uninstall(app)
        super().closeEvent(event)


def _session_ending():
    """Row 35: Windows is logging off or shutting down (the session manager's close): no sheet waits on it."""
    app = QApplication.instance()
    try:
        return bool(app is not None and app.isSavingSession())
    except Exception:
        return False


def _follow_airing(reader, fetcher):
    """3.0.1 item 5: the reader asks AniList's airing status through the covers fetcher's own asker (its switch, its
    throttle), or nothing without one."""
    follow = getattr(reader, "follow_airing", None)
    if follow is not None:
        follow(getattr(fetcher, "airing", None))


# --- W3.2 B: how the window wakes (IK0-5, L3.1-4) ----------------------------------------------------------------- #
def _plan_key(numbers):
    """W3.2 S2: the plan file's key as the reader's numbers last read it (`moves.Numbers.plan_key`), else None."""
    key = getattr(numbers, "plan_key", None)
    try:
        return key() if callable(key) else None
    except Exception:
        return None


def library_lookout(store, wake):
    """The library reader's `watch` (`LibraryReader(watch=library_lookout)`, through `moves.open_library`'s reader
    keywords where the window builds its library): called on the reader's thread once the store can be used, never
    the window's. The tree watch on the language's tier folders (hato's drop folder is under NOW's) and the store's
    bell (any process's commit), both waking the reader's own `wake`; no copy watch (the helper keeps the copy) and
    no hourly round (the Content Manager's). Closed with the reader (its stop: the window's close, a library switch).
    -> an opened `library_watch.Lookout`."""
    from app import library_store, library_watch
    return library_watch.Lookout(store.data_dir, under=list(library_store.WALK_FOLDERS),   # + the content folder (SRC)
                                 db_path=store.db_path, wake=wake).open()
# --- end W3.2 B


# --- opening ------------------------------------------------------------------------------------------------------ #
def open_window(app, services, state_file=None):
    """The look from settings on the QApplication, then the window (not shown yet): theme before the first paint."""
    s = services.settings.get()
    language = s.get("target_language") or "ja"
    script = s.get("zh_script") if language == "zh" else None
    style.apply(app, s.get("app_theme"), s.get("text_size"), language, script)
    icon = path_utils.get_icon_path()
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    first_covers.read(language)                 # START-COVERS: before the window's making, so its rows find them
    hud.mark("look")
    window = ShellWindow(services, state_file=state_file)
    hud.mark("window")
    return window


# --- W3.2 P0: the library main() opens (W3.1a's R3-L7) -------------------------------------------------------------- #
def _set_estimates(reader, estimates):
    """New arrivals' numbers to the reader open now (any thread); none with no reader or one without them."""
    set_estimates = getattr(reader, "set_estimates", None)
    if set_estimates is not None:
        set_estimates(estimates)


def _stopped(reader):
    stopped = getattr(reader, "stopped", None)
    return bool(stopped()) if stopped is not None else False


def library_for(language, settings, freeze_gc=False):
    """`language`'s library as the window reads and writes it: the reader and its numbers on one opener
    (`moves.open_library`; the plan's staleness checked against the settings as they are at each check, the first
    screen from `window_cache_<lang>.json`), the writer on the same opener, its journal the language's. Nothing started
    and nothing read here — no store opened, no file read: the window starts the reader after its first frame
    (`library_after_frame`) and the writer with its drag (`start`, the journal's replay), main the numbers after the
    first frame too (`Services.load_numbers`).
    The opener's role is "window": it opens a store that is there and never builds, migrates or repairs one — no store
    yet (a fresh install, a 2.x library not migrated), one being migrated, read-only or damaged opens in the reader's
    mode for it, and the chores' helper (W3.5) builds or migrates it as 2.5 did. -> (reader, writer)."""
    from app.services import card_chip, library_reader, moves, play
    feed = connect_feed(language, settings)                 # --- P4.1 L2: Connect's feed (row 4.1.10)
    _opener, numbers, reader = moves.open_library(
        language, check=moves.plan_check(language, lambda: settings_service.thaw(settings.get())),
        log=lambda line: applog.log("numbers", line),       # row 36: why *N new* waits, in the app's log
        cache_file=library_reader.cache_path(language), freeze_gc=freeze_gc,
        watch=library_lookout,                              # W3.2 B: woken by the bell + the tree watch (IK0-5)
        connect=feed.latest,                                # P4.1 L2: the stones from the status line's last look
        play=play.Looks(language),                          # row 55: ▶ only where its file is found
        chips=card_chip.Chips(language),                    # Michi-CK2: the ✓ counts every word with a card
        coalesce=True)                                      # a4: a burst of commits is a few views a second
    _wake_on_feed(feed, reader)                             # P4.1 L2
    writer = moves.Writer(_opener, language, journal_file=moves.journal_path(language), numbers=numbers,
                          words=strings.MOVE_WORDS,
                          after_commit=connect_after_commit(language, settings))     # P4.1 L2 (W-A2)
    return reader, writer


# --- P4.1 L2: Connect in the window (W1: rows 4.1.10, 4.1.13; W-A1, W-A2, W-A5) ------------------------------------ #
_CONNECT_FEEDS = {}             # id(settings service) -> (a weak reference to it, {language: feed.Provider})
_CONNECT_FEEDS_LOCK = threading.Lock()      # P4.1 WF (adversary N5): two switch workers make one feed a language


def connect_feed(language, settings):
    """The window's one Connect feed for `language` (`app/connect/feed.Provider`): the status line's provider ticks it
    (`Services._provide_lines`: every 3 s while Connect is on, one stamp a look) and the library reader builds its
    stones from its last look (`latest`). One per settings service and language, so a language switch back finds the
    same one; it holds the settings service weakly (a test's windows let theirs go)."""
    import weakref
    from app.connect import feed as connect_feed_module
    with _CONNECT_FEEDS_LOCK:
        hit = _CONNECT_FEEDS.get(id(settings))
        if hit is None or hit[0]() is not settings:
            try:
                ref = weakref.ref(settings)
            except TypeError:                               # a stand-in that can't be held weakly: its own feed
                return connect_feed_module.Provider(language, settings.get)
            for k in [k for k, (r, _f) in _CONNECT_FEEDS.items() if r() is None]:
                del _CONNECT_FEEDS[k]                       # the windows gone
            hit = _CONNECT_FEEDS[id(settings)] = (ref, {})
        ref, feeds = hit
        if language not in feeds:
            def get():
                held = ref()
                return held.get() if held is not None else {}
            feeds[language] = connect_feed_module.Provider(language, get)
        return feeds[language]


def _wake_on_feed(feed, reader):
    """A new Feed wakes `reader` (the reader open now; held weakly: a reader a language switch let go is freed)."""
    import weakref
    ref = weakref.ref(reader)

    def wake():
        held = ref()
        if held is not None:
            held.refresh()
    feed.on_change = wake


def connect_after_commit(language, settings):
    """The window's writer's `after_commit(change, op)` (W-A2, row 4.1.6's rule): after every write the store
    committed — a move into the top 20, an ask (*Mine now*, *Mine this*, *Mine it too*), a line moved — one look on
    the writer's thread (`window_link.Link.after_change`: read-only), and Connect kicked when it has something unread
    — or, after a video linked (`op` `link_video`, Michi-VF), kicked for videos. One `Link` per writer: it remembers
    what it kicked for."""
    from app.connect import window_link
    link = window_link.Link(language, lambda: settings_service.thaw(settings.get()))

    def after_commit(_change, op):
        link.after_change(op=op)
    after_commit.link = link
    return after_commit
# --- end P4.1 L2


def open_services(settings=None, freeze_gc=False, **kw):
    """The window's services with settings.json's `target_language`'s library and writer (`library_for`), and the same
    for another language at a switch (`Services.library_for`). `freeze_gc`: the reader's (the window process's, never a
    test's). -> Services."""
    settings = settings if settings is not None else settings_service.SettingsService()
    language = settings.get().get("target_language") or "ja"
    reader, writer = library_for(language, settings, freeze_gc)
    services = Services(settings=settings, library=reader, writer=writer,
                        library_for=lambda other: library_for(other, settings, freeze_gc), **kw)
    services.language = language             # (its library's, though settings.json opened since: SETTINGS-KEEP)
    services.library_after_frame = True      # its first-screen cache read and first feed read never in the first frame
    if not os.environ.get("SURASURA_NO_UI_TIMERS"):
        try:                                 # Haya-LD: the scheduler's gate on before any job can be asked for
            from app.services import gentle as gentle_module
            services.gentle = gentle_module.Gentle(services.registry,
                                                   lambda: settings_service.thaw(settings.get())).attach()
            services.gentle.on_reread(services.reread_changed, services.reread_again)
            threading.Thread(target=reread_check, args=(services.gentle, language, settings), name="reread-check",
                             daemon=True).start()
        except Exception as e:
            applog.log("shell", f"the gentle scheduler: {e!r}")
    return services


def reread_check(gentle, language, settings):
    """(A thread, before the boot.) FIRST-START: the token store must be read whole (`token_index.whole_read_needed`:
    an update's schema, or another tokenizer identity) → the scheduler's re-read (`Gentle.reread`). A read-only PRAGMA
    and one meta row; the first writable open (the indexer's check, 1.5 s after the boot) drops an old schema's store,
    and a store so emptied still answers yes. Never raises."""
    try:
        from app import token_index
        from app.zh_script import effective
        while getattr(settings, "unread", False) is True:         # (never by the defaults: SETTINGS-KEEP)
            time.sleep(0.25)
        now = settings_service.thaw(settings.get())
        if getattr(settings, "started_unread", False) is True:
            language = now.get("target_language") or language
        script = effective(language, now.get("zh_script", "asis"))
        if token_index.whole_read_needed(language, token_index.build_signature(language, script=script, settings=now)):
            gentle.reread(language)
    except Exception as e:
        applog.log("shell", f"the re-read check: {e!r}")
# --- end W3.2 P0 ---------------------------------------------------------------------------------------------------- #


def _log_unhandled(kind, value, tb):
    # PyQt6 aborts the process on an exception escaping a slot unless a hook is set: the window logs it and goes on.
    text = "".join(traceback.format_exception(kind, value, tb))
    applog.log("unhandled", text)
    sys.__stderr__ and sys.__stderr__.write(text)


# E-L2W: the source-folder looks' module, read on a worker after the first frame (`ShellWindow._start_looks`)
LOOKS_MODULE = "app.services.source_looks"

# Python's lock is handed between threads every 5 ms by default: a busy worker (a service's thread, a pool task) could
# hold the GUI thread off for that long — over the 4 ms step. 1 ms keeps one wait under the budget (W2.1 review A3).
SWITCH_INTERVAL_S = 0.001
# While the window is awake, finer (Mado-SP, 2026-11-10): a stretch takes the lock again at every event (the app filter,
# each slot, each delegate paint), and beside the writer's numbers following a move (4–9 ms of Python) ⋯ → Goal's
# stretches waited up to 1 ms at many of those (17–23 ms; 11–14 at this). Under 1 ms Windows' Python waits 0 ms and
# asks at once, spinning: two busy workers alone took 3.5× as long (and 5.5× the CPU) — so only while the window is
# awake (`window_idle.busy`), 1 ms again the moment it rests (`window_idle.rest`) — or once its stretch outlasts
# `window_idle.LONG_S` while a page is built in slices (`window_idle.slice_ran`: Settings, the window never resting
# between them; beside the start's ten busy workers the spin left it ~1 % of the lock — Settings 21 s to build instead
# of 1.3 s). The start's own first stretch keeps the fine one (OPEN-GAP: at 1 ms the 20,000-file open's input waited
# 0.7 s, against 0.2 — a cost Windows now pays). **None of it on Windows** (PERF-LOCATE, 2026-12-19): there the spin is every waiting thread's — the idle ones too,
# each time a timed wait of theirs ends (gentle's, the held watcher's, the writer's, the door's) — and on a CPU that
# has no core to spare (a laptop on battery, a mining job: Sonic's 1–5.8 s holds) the spinners take the cores from the
# window's own thread, its stretch never ends, so it never rests and the fine hand-over stays: on a 2-core share a tab
# shown held the window 6–21 s (the process burning 28–200 CPU-s, ~80 % in the kernel), at 1 ms 0.1–0.2 s. A busy
# worker costs the window up to 1 ms a take there instead
AWAKE_SWITCH_INTERVAL_S = SWITCH_INTERVAL_S if sys.platform == "win32" else 0.00025


def prepare_process():
    """The window process's own settings: an exception escaping a slot is logged, never fatal (PyQt6 aborts
    otherwise); Python's lock changes hands every millisecond (`SWITCH_INTERVAL_S`; finer while the window is awake,
    off Windows: `wire_idle`)."""
    sys.excepthook = _log_unhandled
    sys.setswitchinterval(SWITCH_INTERVAL_S)
    wire_idle()


_IDLE_WIRED = []


def wire_idle():
    """The window's idle for its process's background threads (`services.window_idle`): woken → busy, back to wait →
    idle — the event dispatcher's own signals, wired once a process (the writer, the reader and the numbers start a
    step only while the window rests, so a press's stretch never takes turns at Python's lock with them), and while it
    is awake the lock comes back to it at once (`AWAKE_SWITCH_INTERVAL_S`; on Windows every millisecond still) — but
    for a stretch that has run a page's build slices (`window_idle.slice_ran`) and outlasted `window_idle.LONG_S`: that
    one hands it over as at rest."""
    from PyQt6.QtCore import QAbstractEventDispatcher
    d = QAbstractEventDispatcher.instance()
    if d is None or any(x is d for x in _IDLE_WIRED):
        return
    window_idle.set_switch(AWAKE_SWITCH_INTERVAL_S, SWITCH_INTERVAL_S)
    d.awake.connect(window_idle.busy)
    d.aboutToBlock.connect(window_idle.rest)
    _IDLE_WIRED.append(d)


def unwire_idle():
    """(Tests.) The window's idle no longer told: the background never waits again."""
    while _IDLE_WIRED:
        d = _IDLE_WIRED.pop()
        for signal, slot in ((d.awake, window_idle.busy), (d.aboutToBlock, window_idle.rest)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
    window_idle.rest()
    window_idle.set_switch(None, None)


def connect_instance(window, instance):
    """A later start brings this window forward; closing stops listening before the window hides (single.py)."""
    instance.activated.connect(window.bring_to_front)
    window.closing.connect(instance.stop_listening)
    replay = getattr(instance, "replay", None)        # the starts heard while setup or the gate showed: once it's up
    if replay is not None:
        window.first_frame.connect(replay)


def main(argv=None, after_gate=None):
    """The window's start: one per session (`single.py`), the look before the first paint, the HUD when asked.
    `after_gate()` (app_entry's telemetry start) runs once the start gate let the window open: nothing before the gate
    reads a place a Start over moves there (Fresh library, R2)."""
    argv = list(sys.argv if argv is None else argv)
    hud.mark("main")                                  # the probe's phases (M2.1 row D); nothing when it is off
    from app.qt import single as single_module
    app = QApplication.instance() or QApplication(argv[:1])
    hud.mark("qapp")
    prepare_process()
    instance = single_module.SingleInstance()
    if not instance.claim(argv[1:]):
        return 0
    hud.mark("claimed")
    from app.qt import start_gate
    restarted = restart_mark()                        # alpha 4 M6: *Restart now*'s start (`relaunch`) — read before
    moving = move_mark()                              # the gate: a Start over asked runs only on its own restart (P16)
    if not (start_gate.gate(app, move=True) if moving else start_gate.gate(app)):     # W3.5: the 2.x import, the
        #                                           refusals, the merge — before the store
        instance.release()
        return 0
    if after_gate is not None:
        after_gate()
    # W3.2 P0: the library and its writer (nothing read yet). A4 P-gil: the reader freezes Python's collector after each
    # view (a full collection walking the library held the window 40-75 ms at 20,000 files); its stop thaws it, so a
    # library a language switch let go is still freed (`library_reader`'s *Python's collector*)
    try:
        services = open_services(freeze_gc=True)
        services.restarted = restarted
        failed = None
    except Exception as e:                            # (AD0-12) the window opens without its library, and says so
        applog.log("shell", f"the library couldn't be opened: {e!r}\n{traceback.format_exc()}")
        services = Services()
        services.restarted = restarted
        failed = services.library_failed = strings.LIBRARY_NOT_OPENED
    hud.mark("services")
    window = open_window(app, services)
    if failed:
        window.say(failed)
    connect_instance(window, instance)
    probe_file = os.environ.get("SURASURA_SHELL_PROBE")
    # (measuring, the HUD keeps its overlay off: the overlay's own first show would be timed as the window's)
    meter = hud.Hud(window, overlay=not probe_file).start() if hud.wanted(argv) else None
    if probe_file:                                    # tests/qt/measure_shell.py: shown without taking the keyboard
        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        hud.Probe(window, probe_file, hud=meter)
    window.first_frame.connect(window.start_duties)  # W3.5: the duties after the first paint
    window.first_frame.connect(services.load_numbers)  # W3.2 P0: the plan's numbers after it too
    window.first_frame.connect(lambda: start_door(window))   # the journey's door (`app/door.py`), after it too
    window.first_frame.connect(lambda: start_phone(window))  # Piyo on the phone (`app/piyo_phone`), after it too
    window.show_first()
    hud.mark("shown")
    try:
        code = app.exec()
    finally:
        unwire_idle()                                     # (the loop has ended: the quit's saves never wait for it)
        stop_door()
        stop_phone(window)
        try:
            services.shutdown(release=instance.release,   # the claim goes before the store's close trigger
                              install=not window.restart_asked)   # (a 🔥 preview waits for a close, not a restart)
        finally:
            instance.release()                            # (once: done already unless the quit failed before it)
            if window.restart_asked:                      # *Restart now* (`ShellWindow.restart`): the new start only
                (relaunch(argv, move=True) if window.restart_move else relaunch(argv))   # once the store's close
                #                                           has ended (or its wait ran out, B2-4)
                #                                           (a move's start that failed: its request stays asked, and
                #                                           the next start asks about it — never run unasked, P16)
            if meter is not None:                         # the HUD's native filter taken off here, on the GUI thread:
                try:                                      # left to the collector, it can go on a worker, where Qt's
                    meter.stop()                          # removal misses and the next message crashes (0xC0000005)
                except Exception as e:
                    applog.log("shell", f"the HUD at quit: {e!r}")
            quiet_exit(gone=(window,))                    # W3.4: nothing of Qt's or a worker's left for the teardown
    return code


def start_door(window):
    """The journey's door (`app/door.py`): a loopback server the journey page asks only on a press, its routes the
    registry's (`ShellWindow.door_routes`, `app/services/journey_door.py`). Off until the journey v3 page ships
    (`journey_door.enabled()`): then nothing listens and *Your journey* opens the report as before. Opened on a thread
    of its own after the first frame (the GUI thread never waits on its imports or its socket). Never raises: no door,
    and the page says Surasura isn't open."""
    global _door_starting
    try:
        from app.services import journey_door
        if not journey_door.enabled():          # (Ukai's class too: one door, one switch to open it — UKAI-S2)
            return None
        routes = window.door_routes()
    except Exception as e:
        applog.log("shell", f"the journey's door: {e!r}")
        return None

    def run():
        try:
            from app import door
            from app.path_utils import get_user_file
            extension, listen = None, False
            if door.EXTENSION_ON:               # 鵜 Ukai's class (its listener only for a learner who chose Ukai)
                try:
                    extension = window.ukai_extension()
                    listen = extension is not None and window.ukai_chosen()
                except Exception as e:          # (the journey's door opens all the same)
                    applog.log("shell", f"Ukai's pairing: {e!r}")
            door.start(routes, get_user_file("results"), on_error=lambda path, e: applog.log("door", f"{path}: {e!r}"),
                       extension=extension, listen=listen, on_call=lambda line: applog.log("door", line))
            if extension is not None:           # a press (or Forget) while it started: followed now
                try:
                    if window.ukai_chosen() != listen:
                        door.want_ukai(not listen)
                except Exception as e:
                    applog.log("shell", f"Ukai's door: {e!r}")
            if door.ukai_on():                  # 鵜 Ukai's folder brought to this program's Ukai (UKAI-SETUP), after the door
                refresh_ukai()
            if _door_quit.is_set():             # (the quit came while it started, and waited past its join)
                door.stop()
        except Exception as e:
            applog.log("shell", f"the journey's door: {e!r}")

    _door_quit.clear()
    _door_starting = threading.Thread(target=run, name="journey-door-start", daemon=True)
    _door_starting.start()
    return _door_starting


def refresh_ukai():
    """(The door's starting thread.) The folder the learner's browser loads Ukai from, brought to the Ukai inside this
    Surasura (`ukai_setup.refresh`: only once set up; a checked swap, the old one kept whole on any failure). Never
    raises; logged when it changed something or failed."""
    try:
        from app.services import ukai_setup
        done = ukai_setup.refresh()
    except Exception as e:
        done = f"failed: {e!r}"
    if done not in ("absent", "same"):
        applog.log("shell", f"Ukai's folder: {done}")
    return done


def stop_door():
    """At quit: the door's start waited for (a quit right after the first frame), then the door closed (its running
    calls answered first, `door.Door.stop`)."""
    _door_quit.set()
    starting = _door_starting
    if starting is not None:
        starting.join(DOOR_START_WAIT_S)
    door = sys.modules.get("app.door")      # (not imported: no door was started, and none is imported to stop)
    if door is None:
        return
    try:
        door.stop()
    except Exception as e:
        applog.log("shell", f"the journey's door at quit: {e!r}")


def start_phone(window):
    """Piyo on the phone (`app/piyo_phone/service.py`), kept as `window.piyo_phone` for Settings' rows: listening only
    while its switch is on and a phone may call, followed as it changes. Nothing at all in a Surasura that hasn't it. Never raises."""
    try:
        from app import piyo_phone
        if not piyo_phone.available():
            return None
        from app.piyo_phone import service
        phone = window.piyo_phone = service.Phone(window.services.settings.get, changed=window.bridge.tell_phone,
                                                  on_call=lambda line: applog.log("phone", line))
        window.services.settings.subscribe(lambda keys: phone.follow_soon()
                                           if piyo_phone.SETTING in keys or "target_language" in keys else None)
        phone.follow_soon()
        return phone
    except Exception as e:
        applog.log("shell", f"Piyo on the phone: {e!r}")
        return None


def stop_phone(window):
    """At quit: the listener closed (a call inside answered first, `server.Server.stop`)."""
    phone = getattr(window, "piyo_phone", None)
    if phone is not None:
        try:
            phone.close()
        except Exception as e:
            applog.log("shell", f"Piyo on the phone at quit: {e!r}")


_door_starting = None               # J-DOOR: the door's start thread (`start_door`), joined at quit
_door_quit = threading.Event()      # J-DOOR: set at quit: a start still running stops its own door
DOOR_START_WAIT_S = 2.0             # J-DOOR: the quit waits this long at most for the door's start to end
NUMBERS_WAIT_S = 2.0                # Kotoba-K: a mark's write waits this long at most for the numbers to follow it
SESSION_JOB = "anki-session"        # IK-6: the window's start look at Anki, a registry job (`jobs.RESOURCES`)


# alpha 4 M6: the mark `relaunch` hands the new start (its environment, never its logged arguments): that window's
# look at Anki never opens it — *Open Anki for me* is for a start you made, not a restart (you may have closed Anki)
RESTARTED = "SURASURA_RESTARTED"


def restart_mark():
    """Was this start *Restart now*'s (`relaunch`'s mark)? Read once and taken out of the environment, so nothing this
    process starts inherits it (review F-5)."""
    return os.environ.pop(RESTARTED, None) == "1"


# Fresh library 3.0.1: a restart asked by *Start over* / a Started-over *Put back* (its request already written): only
# that start's gate runs the move; any other start that finds the request asks first (P16)
MOVE_START = "SURASURA_MOVE_START"


def move_mark():
    """Was this start a Start over's own restart (`relaunch(move=True)`)? Read once, taken out of the environment."""
    return os.environ.pop(MOVE_START, None) == "1"


def relaunch_refused(argv=None):
    """Why the program couldn't be started again now (the file it would run isn't there), or None — asked before a
    Start over closes the window, so a restart that can't come is said while the window is still up."""
    argv = list(sys.argv if argv is None else argv)
    exe = sys.executable
    if not exe or not os.path.isfile(exe):
        return f"{exe or 'the program'} isn't there"
    if not getattr(sys, "frozen", False) and argv and os.path.abspath(argv[0]) != os.path.abspath(__file__) and \
            not os.path.isfile(os.path.abspath(argv[0])):
        return f"{argv[0]} isn't there"
    return None


def relaunch(argv, move=False):
    """The same program started again, detached (laptop fixes row 15: *Restart now*): the frozen program with its own
    arguments, or this Python with the script `argv` names (app_entry.py from source), from the same folder, marked
    `RESTARTED` (alpha 4 M6), and `MOVE_START` too for a move's restart (`move`). -> the Popen, or None (logged: the
    window just doesn't come back)."""
    import subprocess
    if getattr(sys, "frozen", False):
        args = [sys.executable] + list(argv[1:])
    elif os.path.abspath(argv[0]) == os.path.abspath(__file__):        # `python -m app.qt.shell`
        args = [sys.executable, "-m", "app.qt.shell"] + list(argv[1:])
    else:
        args = [sys.executable, os.path.abspath(argv[0])] + list(argv[1:])
    # NO_WINDOW | NEW_PROCESS_GROUP, never DETACHED_PROCESS: from source the window is a console Python, and with no
    # console its worker pools opened a console window each (TERM-POPUPS). Frozen, a windowed program: no console.
    flags = 0x08000000 | 0x00000200 if sys.platform == "win32" else 0
    try:
        return subprocess.Popen(args, creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=(sys.platform != "win32"),
                                env=dict(os.environ, **{RESTARTED: "1"}, **({MOVE_START: "1"} if move else {})))
    except (OSError, ValueError) as e:
        applog.log("shell", f"restart: the new start failed: {e!r}")
        return None


def quiet_exit(workers_ms=QUIT_WORKERS_MS, join_s=QUIT_THREAD_JOIN_S, gone=()):
    """(The quit's last step, after the window closed and the services stopped.) The closed windows' deferred deletes
    run now — never during Python's teardown, the exit crash row 2 measured — then the thread pool's workers and the
    ported 順 windows' own threads (`junban-*`) are waited for, each a bounded wait. The windows in `gone` (the main
    window: its Settings page and the ported windows with it) are deleted once the workers ended, never left for
    Python's teardown: there, after the QApplication, the mounted Settings page crashed the exit (0xC0000005, about
    1 run in 80 under load; GitHub's #97). -> True when everything ended."""
    from PyQt6.QtCore import QCoreApplication
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    ended = bridge.wait_for_workers(workers_ms)
    if gone and ended:                                    # (a worker still running: nothing deleted under it)
        for win in gone:
            try:
                win.deleteLater()
            except RuntimeError:                          # deleted already
                pass
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        ended = bridge.wait_for_workers(workers_ms)       # what a deletion started (a quit before the first frame:
                                                          # the stones' release can start their build)
    for thread in threading.enumerate():
        if thread.name.startswith("junban-") and thread is not threading.current_thread():
            thread.join(join_s)
            ended = ended and not thread.is_alive()
    return ended
