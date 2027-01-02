"""The journey kept current in the background (E3.2; research/17 §2.7, the debounce): one Generate after the moves stop.

A move re-plans in milliseconds (the plan engine), but the journey — the lists, the sentences, the report — needs a full
Generate. `JourneyKeeper` (one per window and language) runs that Generate by itself, quietly, once the moves stop:

- `changed(reason)` after every store command that moved the order or the pins (`Replan.store_moved`: the library
  reader, any writer), a placement from New arrivals (E2.2's provisional numbers), a level or band change, the start's
  and a focus's look (`changed("start")`, when the store or the report says pending) and the host's own Generate asks.
  The settle timer starts again — unless a Generate runs or waits its turn (any asker's): that run is never withdrawn
  (a7, S19: withdrawing threw away runs a minute or two from done, and on a library written all the time — a first
  scan, a book folder, an extract — Generate ran without end); the change marks it, and once the last one has ended
  the keeper looks once. A burst of changes during a run costs at most one more run, and none when the run already
  read them (the look's check: the run signature). A library changing all the time (a first scan, an extract) still
  never has Generate running without a break: after a run the next background one waits at least as long as that run
  took (`REST_MAX_S` at most; SRC-9), and a run the user stopped by hand owes no look (the next change or focus asks).
- `marked(reason)` after a change only the report shows (a stone or its undo with *Keep studying* on, JS-1:
  `Replan.stone_marked`): the same look (S19: the run signs the marks it drew).
- When nothing has changed for the settle time — `journey_settle_s` (3 s; before a whole Generate a press owes, a ✓, a
  setting, a new file, `WHOLE_S`, 6 s, or `WHOLE_NEXT_S`, 10 s, when that press followed another; a move's redraw, a
  look at a start and a time set by hand keep theirs), or `journey_settle_battery_s` (30 s) while
  the computer runs on its battery (Sonic, E3.2-1, 2026-10-08; both in advanced settings) — it asks, on the timer's
  thread, whether the journey is pending (`analyzer.journey_is_current` is not True, or the report isn't current —
  `analyzer.report_is_current`, JS-1: a burst that came back to the analysed order and the report as drawn asks for
  nothing, S19), and if so the Generate controller for one quiet run (`quiet=True`, `settle=0`). The
  controller's registry keeps it to one Generate at a time, and an automatic run yields to the user's own.
- After a Generate of its language finishes (any Generate, told by the run itself: `GenerateController.on_end`):
  shadow mode (E1.1 05 §3) — the engine built from the plan the run replaced, re-planned to the run's order, against
  the run's own lists: a difference writes one line to `replan_shadow.log` — then `on_done(plan_path)` when the plan is
  new, so the window re-baselines its engine from it.
- **A plain move is redrawn from the plan** (Sonic 2026-11-06, "into 3.0"; the generate-speed study's A + A2; F7:
  "build it with the new version only"): when the journey is owed only because the order or the pins moved — the
  last Generate's plan is the library's in all but its order (`only_moved`, the one rule: `plan_engine.only_order`) —
  the plan engine has already made the window's numbers, *Up next*, Anki's order and Connect current, and its
  example sentences no longer hang on the order (F7): after the quiet time the journey (its sentences, both lists,
  the report) is redrawn from that plan — the analyzer with `--from-plan` (`REDRAW_ARG`), its re-pick the
  Generate's own — with no file read, in seconds. Drawn for the order as it stands (`moved_state` "drawn": the
  results' redraw marker), nothing is asked. A reader (`want`: *Journey ↗*, an export, the YouTube preview) skips the
  quiet time. Everything else that can move a word across the list's cut-off Generates after the quiet time as
  before: the known words, the word lists, a setting or the level, a new file, a file that left the
  counted tiers or a finished one (`files-removed`, `reference`, `reference-removed`, a watched mark's or a finish's
  `reference-joined`, a finished title's ranks `finished` — Anki's order already re-planned, Haya-W / Haya-FN: the
  cut-off is a share of the library's tokens and the words under it are not in the plan; the set-aside files are the
  name tables' evidence — the engine can't tell whether a word crosses, so it never guesses), no plan or one the
  engine stands aside from.
- `close()` (the window closes, or its language changes) leaves nothing: no timer, its own run withdrawn, no listener.

Nothing here waits on the caller's thread: `changed`, `marked` and `close` only arm or cancel a timer (`changed` and
`marked` read the controller's state); the settings, the battery, the journey check, the request and the shadow compare
are read and run on the timer's thread or the controller's. The battery is read with the standard library only (unknown: plugged in).
"""
import os
import subprocess
import sys
import threading
import time

from app.services import window_idle

SETTLE_S = 3.0              # seconds after the last move (Sonic: "every 3 seconds unless it's on a laptop")
WHOLE_S = 6.0               # ... and after a press that owes a whole Generate (a ✓, a setting), not a move's redraw: one
                            # alone shows 3 s later than it did (GENERATE-OWES)
WHOLE_NEXT_S = 10.0         # ... and after one that followed another within CALM_S: a burst of marks makes one or two
CALM_S = 15.0
SAME_S = 1.0                # two tellings this close are one press (an episode finished: the store and its marks)
SETTLE_BATTERY_S = 30.0     # ... and on a laptop's battery, every 30 seconds
SETTLE_MAX_S = 3600.0       # a hand-edited setting is held to an hour (a Timer can't wait for ever)
REST_MAX_S = 300.0          # a7: after a Generate, the next background one waits as long as it took, at most 5 min
FIRST_LOOK_S = 0.5          # a burst's timer looks this soon at most, so a shorter setting is never a burst late
KNOWN_EVERY_S = 600.0       # REVIEW-LAG: a Generate owed only to new known words, at most once this long after the last
                            # Generate that finished (any asker's: each read the known words) — the automatic
                            # Generate's own limit (`automation.GENERATE_EVERY`); the words that came meanwhile, after it
REVIEW_LOOK_S = 20.0        # ... and while Anki's reviewer is open, looked at again this often (one Generate after it)
OFF_SAID_S = 10.0           # a mark no Generate will follow by itself is said this long (`owed`), never for good
WHOLE = ("marked", "level", "settings")     # `changed` reasons that owe a whole Generate for sure, or nothing
LOOKS = ("start", "settled")   # `changed` reasons that are looks, not changes (nor is a host's ask, "replan: …": it
                               # follows a change or a look already told)
REDRAW_ARG = "--from-plan"     # F7: the analyzer's redraw of the journey from the plan after a plain move
SHADOW_LOG = "replan_shadow.log"
IN_FLIGHT = ("queued", "running", "cancelling")   # the controller's states with a Generate on its way (generate.py)
BRINGING = ("queued", "running")                  # ... and those of a quiet run that will finish (A2: never stopping)


def on_battery():
    """Whether the computer runs on its battery now — False when plugged in, without a battery, or when it can't be
    told. Windows `GetSystemPowerStatus`, Linux `/sys/class/power_supply`, macOS `pmset -g batt`."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class _Status(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                            ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                            ("BatteryLifeTime", wintypes.DWORD), ("BatteryFullLifeTime", wintypes.DWORD)]
            status = _Status()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
                return False
            return status.ACLineStatus == 0         # 0 offline (the battery), 1 online, 255 unknown
        if sys.platform == "darwin":
            out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=2).stdout
            return "Battery Power" in out
        base = "/sys/class/power_supply"
        supplies = os.listdir(base)
        for name in supplies:
            try:
                with open(os.path.join(base, name, "type")) as f:
                    kind = f.read().strip()
                if kind == "Mains":
                    with open(os.path.join(base, name, "online")) as f:
                        if f.read().strip() == "1":
                            return False
            except OSError:
                continue
        for name in supplies:
            try:
                with open(os.path.join(base, name, "status")) as f:
                    if f.read().strip() == "Discharging":
                        return True
            except OSError:
                continue
    except Exception:
        pass
    return False


def settle_seconds(settings, battery):
    """The quiet time before the background Generate: the settings' own (advanced settings), else the defaults; held
    to [0, an hour] — a word, a negative number, infinity or NaN in a hand-edited file reads as the default."""
    key, default = ("journey_settle_battery_s", SETTLE_BATTERY_S) if battery else ("journey_settle_s", SETTLE_S)
    try:
        value = float((settings or {}).get(key, default))
    except (TypeError, ValueError):
        return default
    if not 0 <= value < float("inf"):
        return default
    return min(value, SETTLE_MAX_S)


def whole_seconds(settle, battery, follows=False):
    """The quiet time when a whole Generate is owed to a press (`WHOLE_S`, or `WHOLE_NEXT_S` when it `follows` another),
    `settle` being the settings' own: a time the learner set stands, and the battery's is the longer one already."""
    return max(settle, WHOLE_NEXT_S if follows else WHOLE_S) if not battery and settle == SETTLE_S else settle


# The background Generate's cause (the help cards' *Why?*, §5.1), by the newest reason the journey moved: a reader's
# want, then the change kinds the window tells (`changed` / `marked`); anything else is the library's own change
WHY_WANTED = "You asked for your journey: it catches up with your moves first"
WHY_MOVES = "Your journey catches up with your moves, in a moment"    # F7: the redraw (PROVISIONAL)
WHY_BY_REASON = {
    "store": "Something in your library changed: a finish, a new file or a removed one",
    "level": "Your level changed",
    "settings": "Your journey's settings changed",
    "stone": "You marked an episode watched",
    "known": "Anki brought in words you know",
    "start": "Your library changed since your journey was last made",
}
WHY_CHANGED = "Your library changed"


def why(reasons, wanted=False, deferred=False, at=None):
    """The `causes.Cause` of a background Generate asked for now: `reasons` the journey's since the last request (the
    newest last), `wanted` a reader asked for it (`want`), `deferred` it was owed only to moves (F7: the redraw from
    the plan), `at` the newest change's wall time. Its card: `generate`."""
    from app.services import causes
    named = [r for r in reasons if r not in ("journey", "export", "settled", "move")
             and not str(r).startswith("replan: ")]
    beyond = [r for r in named if r != "store"]             # a change the engine can't serve: never "your moves"
    if wanted:
        line = WHY_WANTED
    elif beyond:
        line = WHY_BY_REASON.get(beyond[-1], WHY_CHANGED)
    elif deferred:
        line = WHY_MOVES
    elif named:
        line = WHY_BY_REASON.get(named[-1], WHY_CHANGED)
    else:
        line = WHY_CHANGED
    return causes.Cause(line, at, "generate")


def plan_file():
    """The plan file the last Generate wrote (`results/plan.json.gz`)."""
    from app import analyzer
    from app.path_utils import get_user_file
    return os.path.join(get_user_file("results"), analyzer.PLAN_FILE)


def only_moved(settings, language, plan_path=None):
    """The one rule behind *no Generate after a plain move* (Sonic 2026-11-06, A): True when nothing but the order or
    the pins moved since the last Generate — its plan (`plan_path`, default `plan_file()`) is the library's in all but
    its order (`plan_engine.only_order`: `check` answers None — the same files unchanged, the same known words, lists,
    settings and set-aside files, the run stamp its own, a plan the engine doesn't stand aside from) and the order did
    move (the run signature now isn't the plan's: else what is owed is no move — a list file gone — unless the
    journey was redrawn for another order since, F7). Asked of a journey that isn't current (the keeper's `pending`,
    the controller's check): then it is owed only to moves — the engine already serves the numbers, Anki's order and
    Connect, and the journey is redrawn from the plan. False for anything else, and whenever it can't be told (no
    plan, no store, a read that fails): then a Generate, as before — never a guess. Stats every library file: a
    worker's call (the keeper's timer, the controller's check)."""
    return moved_state(settings, language, plan_path) is not None


def moved_state(settings, language, plan_path=None):
    """`only_moved`'s answer and more (F7): None — not only the order (a Generate); "owed" — only the order moved and
    the journey isn't drawn for it; "drawn" — only the order moved and the journey was redrawn for this very order
    (the results' redraw marker, `analyzer.redrawn_for`, names this plan and this run signature — and, at release 2,
    today: decision 6, a card's sentence weighs how well each episode is remembered, which fades by the day; and the
    young words it was drawn with, `analyzer.young_stamp`, still the card's: a sync since may have moved them):
    nothing to do."""
    try:
        from app import analyzer, library_store, plan_engine, plan_rules
        from app.path_utils import get_data_path, get_user_file, get_user_files_path
        from app.services import moves
        header = plan_engine.read_header(plan_path or plan_file())
        if header is None:
            return None
        store = library_store.open_store(language, get_data_path(language), get_user_files_path(language),
                                         role="window", busy_wait=1.0)
        if store is None:
            return None
        with store:
            inputs = moves.plan_inputs(language, settings, store)
        # More than the order moved (a ✓), or a plan the engine can't redraw from (format 4): a Generate. Asked first:
        # it knows after the first part that isn't the plan's, and every answer below but None needs its yes.
        if not plan_engine.only_order(header, language, *inputs):
            return None
        signature = plan_rules.signature_digest(inputs[2])
        marker = analyzer.redrawn_for(get_user_file("results"))
        if marker is not None and marker.get("plan") != header.get("run_signature"):
            marker = None                   # a redraw from another plan: not this one's (a Generate removes it)
        drawn = marker is not None and marker.get("run") == signature
        if drawn and plan_rules.SENTENCE_TABLE >= 2 and marker.get("day") != analyzer.drawn_day():
            drawn = False                   # release 2: drawn on another day — its remembered context has faded since
        if drawn and plan_rules.SENTENCE_TABLE >= 2:
            from app.connect import sentences as connect_sentences
            if marker.get("young") != analyzer.young_stamp(connect_sentences.young_weights(language)):
                drawn = False               # ... or an Anki sync since changed the young words a card weighs (E-JOURNEY)
            elif not analyzer.spoil_drawn(language, marker, settings):
                drawn = False               # ... or *Spoilers* lets other files in now (a watched mark or un-mark since)
        if signature == header.get("run_signature") and (marker is None if plan_rules.SENTENCE_TABLE < 2 else drawn):
            return None                     # nothing moved at all (a list file gone, the token store's run another's)
        # (release 2: the Generate writes its own marker, drawn for its order today — nothing moved since is no move
        # either; no marker is a journey Generated before that build — not today's, owed a redraw once)
        return "drawn" if drawn else "owed"
    except Exception as e:
        print(f"Journey: whether only the order moved couldn't be told ({e}); generating to be sure")
        return None


def known_only(settings, language, plan_path=None):
    """REVIEW-LAG: whether the journey is owed only to new known words — the last Generate's plan (`plan_path`, default
    `plan_file()`) is this run's (its run stamp, engine, language and store), and of the run signature's order-free
    parts (`plan_rules.part_digests`, the plan's `order_free_parts`) the known words alone moved. False for anything
    else and whenever it can't be told (then the Generate goes as before: never a guess). Stats every library file: a
    worker's call (the keeper's timer)."""
    try:
        from app import library_store, plan_engine, plan_rules
        from app.path_utils import get_data_path, get_user_files_path
        from app.services import moves
        header = plan_engine.read_header(plan_path or plan_file())
        kept = (header or {}).get("order_free_parts")
        if not isinstance(kept, dict) or header.get("language") != language:
            return False
        store = library_store.open_store(language, get_data_path(language), get_user_files_path(language),
                                         role="window", busy_wait=1.0)
        if store is None:
            return False
        with store:
            engine, stamp, parts, epoch = moves.plan_inputs(language, settings, store)
        if (parts is None or header.get("engine") != engine or not stamp or header.get("run_signature") != stamp
                or (epoch is not None and (header.get("store") or {}).get("epoch") != epoch)):
            return False
        now = plan_rules.part_digests(parts)
        return {name for name in set(kept) | set(now) if kept.get(name) != now.get(name)} == {"known"}
    except Exception as e:
        print(f"Journey: whether only the known words moved couldn't be told ({e}); generating as before")
        return False


def anki_reviewing(settings):
    """Is the learner reviewing in Anki now (`anki_connect.reviewing`: the one check, an idle reviewer is none)? False
    when Anki doesn't answer or can't say (fail open: the Generate goes)."""
    try:
        from app import anki_connect
        return bool(anki_connect.reviewing(anki_connect.address(settings)))
    except Exception:
        return False


def is_look(reason):
    """A `changed` reason that is a look, not a change the learner made: the start's and a focus's (`LOOKS`) and the
    re-order host's own Generate asks ("replan: …")."""
    return reason in LOOKS or str(reason).startswith("replan: ")


class JourneyKeeper:
    """One per window and language. `controller`: the window's `GenerateController`. `settings()`: the settings now
    (the window's settings service `get`; default `settings_manager.load_settings`). `pending()`: whether the journey
    needs a Generate (default: `analyzer.journey_is_current` is not True, or the report isn't current —
    `analyzer.report_is_current`, JS-1), asked on the timer's thread. `on_done(path)`:
    after a Generate of this language lands with a new plan, with the plan file's path. `battery()`: `on_battery` (a
    test's stand-in). `launcher`: how the controller starts the child (`GenerateController.request`'s; default its own).
    `enabled()`: whether the background Generate is on (D29's one switch, the window's; default always).
    `only_moved()`: whether the journey is owed only to moves — True, False, or `moved_state`'s "owed" / "drawn" /
    None (default `moved_state` on this keeper's plan file) —, asked on the timer's thread once `pending()` says yes:
    then the journey is redrawn from the plan (the redraw), unless it is drawn for this order already.
    REVIEW-LAG: a Generate owed only to new known words (`known_only()`, default `known_only` on this keeper's plan
    file), with no change of the learner's since the keeper last asked (only looks: `is_look`), waits until
    KNOWN_EVERY_S after the last Generate that finished, and while Anki's reviewer is open (`reviewing(settings)`,
    default `anki_reviewing`), looked at again every REVIEW_LOOK_S — so a sync's words, or a review's, make one Generate,
    and a steady trickle at most one every KNOWN_EVERY_S plus one after it stops. A move, a level, a mark, a reader's
    want or the user's own Generate go as before.
    `freeze_gc` (the window process's, as its reader's): the plan is read as the numbers read it (`_read_plan`)."""

    def __init__(self, controller, language, settings=None, pending=None, on_done=None, battery=None,
                 plan_path=None, launcher=None, enabled=None, only_moved=None, known_only=None, reviewing=None,
                 freeze_gc=False):
        self.controller = controller
        self.language = language
        self._settings = settings
        self._pending = pending
        self._on_done = on_done
        self._battery = battery or on_battery
        self._plan_path = plan_path
        self._launcher = launcher
        self._enabled = enabled
        self._only_moved = only_moved
        self._known_only = known_only
        self._reviewing = reviewing
        self._freeze_gc = freeze_gc
        self._lock = threading.Lock()
        self._full_at = None        # REVIEW-LAG: time.monotonic() the last full Generate finished (any asker's)
        self._changes = False       # ... a change of the learner's (not a look) since the last ask or nothing owed
        self._whole = False         # ... and one of them owes a whole Generate for sure (`WHOLE`)
        self._pressed_at = float("-inf")    # ... time.monotonic() of the newest change that is a press, not a look
        self._follows = False       # ... which came within CALM_S of the one before it
        self._retold = False        # ... the next `changed` is the look a run's end owes: told before, no new press
        self._held = None           # ... time.monotonic() a hold began (its one log line), None while none
        self._timer = None
        self._armed = 0             # which arming the timer is: a timer already firing as it was cancelled is stale
        self._last_change = 0.0     # time.monotonic() of the last `changed`
        self._settle = SETTLE_S     # the quiet time as the timer last read it (settings, battery)
        self._run = None            # the background run this keeper asked for (withdrawn only by `close`)
        self._redraw_run = None     # ... when it is a redraw from the plan (F7)
        self._previous = None       # the plan the run in flight will replace (shadow mode)
        self._closed = False
        self._last_plan = None      # the plan the last Generate wrote (shadow mode for a run the keeper didn't ask for)
        self._handed = None         # the run signature of the plan last handed to `on_done` (S19: never twice)
        self._again = None          # the look owed once the Generate in flight ends (a change, a stone, a timer)
        self._running_since = None  # when the Generate in flight began running (the controller's state)
        self._rest_until = 0.0      # a7: no background run before then — as long as the last run took (REST_MAX_S)
        self._wanted = False        # a reader wants it now (`want`): no quiet time, no rest
        self._looking = None        # the arming whose look is being worked out: no timer now, no run asked yet
        self._render_only = False   # the last look found the analysis current and only the report behind
        self._run_render_only = False   # ... and the run the keeper asked for is that re-render (`background_run`)
        self._asking_render = False     # ... and one being handed to the controller now (`_ask`), not yet `_run`
        self.reasons = []           # why the journey moved since the last request (the window's log; tests)
        self._changed_at = None     # the wall clock of the newest `changed` / `marked` (its *Why:* line's time)
        self._why_reasons = []      # every change and mark since the last request, newest last (help cards' *Why:*)
        self.asked = 0              # background runs asked for
        self._marks = False         # `owed`: a word marked by hand no run has read yet
        self._marked_at = 0.0       # ... when the newest was (a run begun after it reads it, whoever asked)
        self._marks_run = False     # ... and the keeper's run that reads them is on its way
        self._slow = False          # ... the quiet time is the battery's
        self._off = False           # ... the last look found the background Generate off
        controller.on_end(self._ended)
        subscribe = getattr(controller, "subscribe", None)
        if subscribe is not None:
            subscribe(self._state_changed)

    # --- the window's calls -------------------------------------------------------------------------------------- #
    def changed(self, reason="move"):
        """The order, the pins or the level moved (or an arrival was placed): the quiet time starts again. A Generate
        running or waiting its turn (any asker's) is never withdrawn for it (a7, S19): the change marks it, and once the
        last one has ended the keeper looks once (`_look_again`) — however many changes came meanwhile. Reads nothing
        but the controller's state (no settings, no battery, no journey check): the timer's thread does, and waits the
        rest of the quiet time they ask for."""
        with self._lock:
            if self._closed:
                return
            self.reasons.append(reason)
            self._why_reasons.append(reason)
            self._changes = self._changes or not is_look(reason)
            self._whole = self._whole or reason in WHOLE
            self._last_change = time.monotonic()
            since = self._last_change - self._pressed_at
            again, self._retold = self._retold, False
            if not again and not is_look(reason) and since > SAME_S:
                self._follows, self._pressed_at = since <= CALM_S, self._last_change
            if reason == "marked":
                self._marks, self._marked_at = True, self._last_change
            self._changed_at = time.time()
            self._again = reason            # set before the state is read: a run that ends meanwhile still looks
        if not self.generating():
            self._settle_now()              # nothing in flight (or it ended as we looked): the quiet time now

    def want(self, reason="journey"):
        """A reader wants the journey now (*Journey ↗*, an export, the YouTube preview; A + A2): a look still waiting for
        its quiet time (a move a moment ago) is taken at once — no quiet time, no rest — with every other gate the
        keeper's run has (D29's switch, one Generate at a time and never beside a user's, the registry's hold while an
        update waits, below-normal priority), so the reader's wish is never lost to the settle, nor to a look being
        worked out now (its timer has fired, its run isn't asked for yet: JOURNEY-OWED); until it has asked its
        run (a plain move's: the redraw from the plan, seconds — F7) the journey is `catching_up`. -> False: nothing is
        brought by itself that the reader should open without (a redraw is waited for: `background_run`). Returns at
        once: only the timer is armed."""
        if self._users_run():
            return False
        with self._lock:
            if self._closed or (self._timer is None and self._looking is None):
                return False                # nothing on its way
            self._wanted = True
            self.reasons.append(reason)
            if self._timer is not None:     # (none: the look under way answers it, `_fire`)
                self._arm(0.0)
        return False

    def _users_run(self):
        """A user's Generate runs or waits its turn (not a quiet one) — False when the controller can't say."""
        try:
            state = self.controller.state()
        except Exception:
            return False
        return state.state in IN_FLIGHT and not getattr(state, "quiet", False)

    def catching_up(self):
        """Whether a reader's wish waits for its look (`want` in the quiet time: until the look asks its run, or finds
        nothing owed). No lock wait, no read (the window's thread may ask)."""
        return self._wanted and not self._closed

    def background_run(self):
        """A2: whether a Generate in flight is a background one that brings the journey (quiet — the keeper's or the
        automation's — and not the keeper's own re-render of a report whose analysis is current, nor its redraw from
        the plan after a plain move, F7, which take seconds): *Journey ↗* then opens at once instead of waiting for it.
        Reads only the controller's state."""
        try:
            state = self.controller.state()
        except Exception:
            return False
        if state.state not in BRINGING or not getattr(state, "quiet", False):
            return False                    # (stopping: a user's press replaced it — that run is waited for)
        with self._lock:
            run = self._run
            renders = self._asking_render or (self._run_render_only and run is not None and not run.done)
        return not renders

    def marked(self, reason="stone"):
        """Only the report moved (a stone, or its undo, with *Keep studying* on: JS-1): one look, as `changed` — while a
        Generate runs or waits (any asker's), the look waits for the last to end, then looks once: that run signs the
        marks it drew, so a run that drew this one leaves the report current and the look asks nothing. Reads only the
        controller's state."""
        with self._lock:
            if self._closed:
                return
            self._again = reason
            self._why_reasons.append(reason)
            self._changes = True
            self._changed_at = time.time()
        if not self.generating():
            self._look_again()          # nothing in flight (or it ended as we looked): the look now

    def owed(self):
        """What the list changed by a hand's mark waits for (STATS-FOLLOW), for the window's line: (why, n) — "soon" ·
        "battery" (n seconds after the last mark) · "rest" (about n minutes: the rest after a run) · "running" · "off"
        (nothing makes it by itself: said OFF_SAID_S) — or None: none owed, or the bar's own job line says what its run
        waits for. Memory only (the window's poll asks)."""
        with self._lock:
            if self._closed or not (self._marks or self._marks_run):
                return None
            now = time.monotonic()
            since, slow, settle, off = now - self._last_change, self._slow, self._settle, self._off
            rest = self._rest_until - max(now, self._last_change + settle)
        try:
            state = self.controller.state().state
        except Exception:
            return None
        if state in IN_FLIGHT:
            return ("running", 0) if state == "running" else None      # (another's run too: this list comes after it)
        if off:
            return ("off", 0) if since < OFF_SAID_S else None
        if rest > 30.0:
            return "rest", max(1, round((self._rest_until - now) / 60.0))
        return ("battery", round(settle)) if slow else ("soon", 0)

    def coming(self):
        """Whether a look is on its way that may bring a Generate by itself: a quiet time, a rest or a hold runs, a look
        is being worked out, or one is owed once the run in flight ends. Memory only (the window's poll asks)."""
        with self._lock:
            return not self._closed and (self._timer is not None or self._looking is not None
                                         or self._again is not None)

    def generating(self):
        """Whether a Generate runs, stops or waits its turn (any asker's) — False when the controller can't say."""
        try:
            return self.controller.state().state in IN_FLIGHT
        except Exception:
            return False

    def close(self):
        """The window closes, or its language changes: no timer left, nothing asked from here on, the keeper's own run
        withdrawn (a user's is never the keeper's), no listener left on the controller, `on_done` never called again."""
        with self._lock:
            self._closed = True
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            run, self._run = self._run, None
        self.controller.unsubscribe(self._ended)
        self.controller.unsubscribe(self._state_changed)
        self._released("the window closed")
        if run is not None and not run.done:
            self.controller.withdraw(run)

    # --- inside --------------------------------------------------------------------------------------------------- #
    def _arm(self, delay):
        """(Inside `self._lock`.) The timer, started again. A cancelled timer may already be firing: its `_fire` sees
        that it is no longer the armed one and does nothing."""
        if self._timer is not None:
            self._timer.cancel()
        self._armed += 1
        self._timer = threading.Timer(max(0.0, delay), self._fire, args=(self._armed,))
        self._timer.daemon = True
        self._timer.start()

    def _look_again(self):
        """The look a run's end owes (or `marked`'s, now), once: whoever takes the reason first (`marked` itself, or the
        controller's state leaving a run) calls `changed` with it."""
        with self._lock:
            reason, self._again = self._again, None
            self._retold = reason is not None
        if reason is not None:
            self.changed(reason)

    def _settle_now(self):
        """(`changed`, nothing in flight.) The quiet time, from the last change — a change during a run that took
        longer than it looks at once — unless a run's end took the look first."""
        with self._lock:
            reason, self._again = self._again, None
            if reason is None or self._closed:
                return
            self._arm(min(self._settle, FIRST_LOOK_S))

    def _state_changed(self, snap):
        """(The controller's delivery.) A run's start and end timed (the rest after it); and once no Generate runs or
        waits any more, the look that waited for it (`changed`, `marked`, a timer that fired during it) — unless the
        user stopped it (`stale`: a stop by hand owes no look; the next change or focus asks again). Each sets its
        reason before it reads the state, and the state is set before it is delivered: never lost."""
        state = snap.state
        with self._lock:
            if state == "running" and self._running_since is None:
                self._running_since = time.monotonic()
            elif state not in IN_FLIGHT and self._running_since is not None:
                ended = time.monotonic()
                self._rest_until = ended + min(ended - self._running_since, REST_MAX_S)
                if state == "current" and self._running_since > self._marked_at:
                    self._marks = False     # (Generate pressed after the ✓: the list has it, nothing is owed)
                self._running_since = None
            if state not in IN_FLIGHT:
                self._marks_run = False
            if state == "stale":
                self._again, self._marks = None, False
                if self._timer is None:     # stopped by hand, nothing armed: no catch-up on its way (the next change
                    self._wanted = False    # or focus asks again); no reader waits on it
            if self._again is None or state in IN_FLIGHT:
                return
        self._look_again()

    def _read_settings(self):
        if self._settings is not None:
            return self._settings()
        from app import settings_manager
        return settings_manager.load_settings(strict=True)   # unreadable now: no run on the defaults' analysis

    def _is_pending(self):
        if self._pending is not None:
            return self._pending()
        from app import analyzer, run_args
        args = run_args.analyzer_args(self._read_settings(), self.language)
        # JS-1: the report half too — a stone with Keep studying on moves no run input, only what the report shows; the
        # quiet run then re-renders and re-analyses nothing (the analyzer's own reuse path)
        if analyzer.journey_is_current(args, self.language) is not True:
            return True
        if analyzer.report_is_current(args, self.language):
            return False
        with self._lock:
            self._render_only = True        # the analysis is current: its run only draws the report (seconds)
        return True

    def _moves_only(self, settings):
        """`moved_state`'s answer: None (a Generate), "owed" (a redraw from the plan) or "drawn" (nothing)."""
        try:
            if self._only_moved is not None:
                found = self._only_moved()
                return found if found in ("owed", "drawn") else ("owed" if found else None)
            return moved_state(settings, self.language, self._path())
        except Exception as e:              # the timer's thread: said; can't be told is a Generate (never a guess)
            print(f"Journey: whether only the order moved couldn't be told ({e}); generating to be sure")
            return None

    def _fire(self, armed):
        """The moves stopped (the timer's thread): one quiet Generate if the journey is pending — once the quiet time
        the settings and the battery ask for now has passed since the last move, and the rest since the last run —
        or, when it is owed only to moves (A, `moved_state`), the journey redrawn from the plan (F7: seconds, no file
        read), and nothing at all when it is drawn for this order already. A reader's `want` skips the quiet time and
        the rest; one made while the look is worked out (`_looking`) waits for its answer, and never past it."""
        try:
            self._look(armed)
        finally:
            with self._lock:
                if self._looking == armed:
                    self._looking = None
                    if self._timer is None and self._again is None:
                        self._wanted = False    # nothing on its way any more: no reader waits on it

    def _look(self, armed):
        """(`_fire`'s.) The look itself."""
        try:
            settings = self._read_settings()
            battery = self._battery()
            settle = settle_seconds(settings, battery)
            whole = (whole_seconds(settle, battery, self._follows) if os.path.exists(self._path())
                     else settle)           # (a first list: soon)
            off = self._enabled is not None and not self._enabled()     # (said now, not once the quiet time is over)
        except Exception as e:              # settings.json unreadable this moment: no run on guessed settings
            print(f"Journey: the settings can't be read now ({e}); the next move asks again")
            with self._lock:
                if armed == self._armed:
                    self._wanted = self._marks = False   # nothing on its way: no reader waits on it
            return
        with self._lock:
            if self._closed or armed != self._armed:
                return                      # closed, or a newer move armed another timer
            self._timer = None
            settle = whole if self._whole else settle
            self._settle, self._slow, self._off = settle, bool(battery) and settle > SETTLE_S, off
            wanted = self._wanted
            left = 0.0 if wanted else max(self._last_change + settle, self._rest_until) - time.monotonic()
            if left > 0.005:
                self._arm(left)             # on the battery, a longer quiet time set, or the rest after a run
                return
            self._looking = armed
        if off:
            with self._lock:
                if armed == self._armed:
                    self._wanted = False   # nothing will bring it: no reader waits on it
            self._released("the background Generate is off", armed)
            return                          # the background Generate is switched off (D29)
        with self._lock:
            self._again = self._again or "settled"   # a run that starts meanwhile: the look after it, not now
        if self.generating():
            return                          # one runs or waits (any asker's): its end looks again (`_state_changed`)
        with self._lock:
            if self._again == "settled":
                self._again = None
        with self._lock:
            self._render_only = False
        try:
            pending = self._is_pending()
        except Exception as e:
            print(f"Journey: the check failed ({e}); generating to be sure")
            pending = True
        if not pending:
            with self._lock:
                if armed == self._armed:
                    self.reasons = []
                    self._wanted = self._marks = False   # current after all: nothing to catch up
                    self._changes = self._whole = False
            self._released("nothing owed now", armed)
            return
        with self._lock:
            render_only = self._render_only
        moved = None if render_only else self._moves_only(settings)
        if moved == "drawn":
            # F7: only the order moved, and the journey is drawn for this very order already: nothing to do
            with self._lock:
                if armed == self._armed:
                    self.reasons = []
                    self._wanted = self._marks = False
                    self._changes = self._whole = False
            self._released("nothing owed now", armed)
            return
        if moved is None and not render_only and not wanted:
            wait, held = self._known_wait(settings, whole)
            if wait > 0:
                with self._lock:
                    if self._closed or armed != self._armed:
                        return
                    if self._wanted:        # a reader asked while this look was worked out: now, not held
                        self._arm(0.0)
                        return
                    self._arm(wait)         # REVIEW-LAG: new known words alone wait (a review, the 10-minute limit)
                    if held is None:        # ... or the rest of the longer quiet time: no hold
                        return
                    first, self._held = self._held is None, self._held or time.monotonic()
                if first:                   # one line a hold (its looks say nothing): the next Send report shows it
                    print(f"Journey ({self.language}): new known words held — {held}; one Generate after it")
                return
        try:
            # A + F7: only the order or the pins moved — the engine serves the numbers, Anki and Connect already, and
            # the journey is redrawn from the plan (its re-pick is the Generate's); anything else, a Generate
            self._ask(armed, redraw=moved == "owed")
        except Exception as e:              # the timer's thread: said, never silent; the next move tries again
            print(f"Journey: the background Generate couldn't be asked for: {e}")

    def _known_wait(self, settings, whole=0.0):
        """(The timer's thread, a Generate about to be asked.) After a change of the learner's: the rest of `whole`, its
        quiet time (GENERATE-OWES; a store change is only now known to owe more than a redraw). Else REVIEW-LAG:
        (seconds, why) a Generate owed only to new known words waits — the rest of KNOWN_EVERY_S after the last full Generate finished, else REVIEW_LOOK_S while
        Anki's reviewer is open — or (0, None): go now (a change of the learner's since the last ask, anything but the
        known words moved, or it can't be told)."""
        with self._lock:
            if self._changes:
                left = self._last_change + whole - time.monotonic()
                return (left if left > 0.005 else 0.0), None
            full_at = self._full_at
        try:
            only = self._known_only() if self._known_only is not None else known_only(settings, self.language,
                                                                                         self._path())
        except Exception:
            only = False
        if not only:
            return 0.0, None
        if full_at is not None:
            left = full_at + KNOWN_EVERY_S - time.monotonic()
            if left > 0.005:
                return left, (f"the last Generate finished {KNOWN_EVERY_S - left:.0f} s ago "
                              f"(at most one in {KNOWN_EVERY_S:.0f} s)")
        reviewing = self._reviewing or anki_reviewing
        try:
            return (REVIEW_LOOK_S, "you review in Anki") if reviewing(settings) else (0.0, None)
        except Exception:
            return 0.0, None                # can't be said: the Generate goes (fail open)

    def _released(self, how, armed=None):
        """REVIEW-LAG: a hold of new known words ends (`how`): its one line, once; nothing while none was held.
        `armed`: the timer's arming that found it — a stale timer's (a newer one armed since) ends nothing."""
        with self._lock:
            if armed is not None and armed != self._armed:
                return
            held, self._held = self._held, None
        if held is not None:
            print(f"Journey ({self.language}): known words released after {time.monotonic() - held:.0f} s — {how}")

    def _ask(self, armed, redraw=False):
        settings = self._read_settings()
        with self._lock:
            previous = self._last_plan
        if previous is None:
            previous = self._read_plan(self._path())
        with self._lock:
            if self._closed or armed != self._armed:
                return                      # closed, or a new move came while checking: its own timer asks
            self._previous = previous
            self.asked += 1
            cause = why(self._why_reasons, self._wanted, redraw, self._changed_at)   # F7: moves = the redraw
            self._why_reasons = []
            self.reasons = []
            self._changes = self._whole = False
            render_only = self._render_only
            self._asking_render = render_only or redraw
            self._marks, self._marks_run = False, self._marks
        try:
            argv = None
            if redraw:
                from app import run_args
                from app.services import generate as generate_module
                argv = run_args.analyzer_args(settings, self.language, opens=False) + [generate_module.PROGRESS_FLAG,
                                                                                      REDRAW_ARG]
            # Outside the lock: the controller tells its listeners from inside `request`.
            # (the window's controller labels the keeper's runs *Journey: updating sentences…* — a redraw's too: no
            # Generate in the bar's words)
            run = self.controller.request(self.language, settings=settings, argv=argv, quiet=True, settle=0,
                                          launcher=self._launcher, cause=cause)
        except Exception:
            with self._lock:
                self._asking_render = False
                self._marks_run = False         # (said no more: only the next move asks again)
            raise
        self._released("the redraw asked" if redraw else "a Generate asked")
        with self._lock:
            self._wanted = False            # asked (after: a reader waiting on `catching_up` sees no gap)
            self._asking_render = False
            mine = run.quiet                # a user's request still settling keeps its place (`request`): not ours
            late = mine and self._closed
            if mine and not late:
                self._run = run             # a move while it was asked for: kept (a7); that move's look comes after it
                self._redraw_run = run if redraw else None
                self._run_render_only = render_only or redraw   # (seconds: a reader waits for it, `background_run`)
        if late:
            self.controller.withdraw(run)   # the window closed while it was being asked for

    def _path(self):
        if self._plan_path is not None:
            return self._plan_path
        return plan_file()

    def _ended(self, run, outcome):
        """A run ended (`GenerateController.on_end`: told by the run itself, so one that ends while another request
        waits is told too). One that finished — any Generate, the user's too — gets shadow mode and `on_done`, on a
        thread of its own, so the controller never waits on a plan file's read."""
        if outcome != "current":
            return
        with self._lock:
            if self._closed:
                return
            previous, self._previous = self._previous or self._last_plan, None
            redraw = run is self._redraw_run
            if not redraw and not (run is self._run and self._run_render_only):
                self._full_at = time.monotonic()    # REVIEW-LAG: a full Generate read the known words (any asker's)
        threading.Thread(target=self._landed, args=(previous, redraw), name="journey-landed", daemon=True).start()

    def _read_plan(self, path):
        """KEEPER-GC: `_load_plan` with Python's collector paused through the window's one switch and what it read
        frozen after, as the numbers' load (`moves.Numbers._load`, which may share this very plan): the full collections
        the read set off walked the library under Python's lock, 21-65 ms at a time soon after a start."""
        if not self._freeze_gc:
            return _load_plan(path)
        from app.services import library_reader
        paused = library_reader.pause_gc(frozen=True)
        try:
            return _load_plan(path)
        finally:
            if paused:
                library_reader.resume_gc(frozen=True)

    def _landed(self, previous, redraw=False):
        path = self._path()
        plan = self._read_plan(path)
        if plan is None:
            print(f"Journey: a Generate finished but its plan file can't be read ({path})")
            return
        if plan.header.get("language") != self.language:
            return                          # another language's Generate: not this keeper's journey
        signature = plan.header.get("run_signature")
        with self._lock:
            self._last_plan = plan
            # (F7) the keeper's redraw from the plan writes none: the plan it started from is no new one for the window
            same = redraw and getattr(previous, "header", {}).get("run_signature") == signature
            new = signature != self._handed and not same
        try:
            difference = shadow(previous, plan, _lists, stamp=True)   # read only once the stamp says they're the run's
        except Exception as e:              # a list that can't be read (damaged): said
            difference = f"the comparison failed: {e}"
        if difference:
            _log_shadow(f"{self.language} · {difference}")
        with self._lock:
            if self._closed or not new:
                return                      # closed meanwhile, or the same plan as last time (S19)
            self._handed = signature
        if self._on_done is not None:
            try:
                self._on_done(path)
            except Exception as e:
                print(f"Journey: the window's re-baseline failed: {e}")


# --- shadow mode (E1.1 05 §3; the comparison as 2.x's replan_preview makes it) --------------------------------------- #
PRIORITY_COLUMNS = ("Word", "Reading", "Kana", "Score", "Occurrences", "Count (High)", "Count (Low)", "Count (Goal)", "Orth",
                    "Forms", "Tier")
PROGRESSIVE_COLUMNS = ("Sequence", "Source File", "Source Path", "Word", "Reading", "Kana", "Score",
                       "Occurrences (Global)", "Occurrences (File)", "Count (High)", "Count (Low)", "Count (Goal)", "Known Count",
                       "Total Count", "Baseline %", "Current %", "New %", "Orth", "Forms", "Tier")


def _load_plan(path):
    try:
        from app import plan_engine
        if not path or not os.path.exists(path):
            return None
        return plan_engine.load(path, pools=False, shared=True, pause=window_idle.pacer(window_idle.SAVE_SPAN_S))   # (the numbers may wait for it)
    except Exception:
        return None


def shadow(previous, plan, lists, stamp=False):
    """The first difference between the engine — built from `previous`, re-planned to `plan`'s order — and the lists a
    Generate wrote for that order (`lists`: {"priority": rows, "progressive": rows}, or a call that reads them — read
    only when the comparison is due), or "". Only when the two plans share the order-free signature (the same library
    and settings: a re-plan could have served it) and differ in the run's. `stamp`: the lists are `results/`'s now —
    read only while the run stamp names `plan`'s run, and compared only if it still does once they are read (a7: a
    Generate started since drops the stamp before it writes: nothing read, nothing compared, nothing logged)."""
    if previous is None or plan is None or previous is plan:
        return ""
    h0, h1 = previous.header, plan.header
    if h0.get("order_free_signature") != h1.get("order_free_signature") or \
            h0.get("run_signature") == h1.get("run_signature") or h0.get("language") != h1.get("language"):
        return ""
    try:
        from app import plan_engine
        if plan_engine.stands_aside(previous):
            return ""
        engine = plan_engine.Engine(previous, [entry[0] for entry in previous.files])
        result = engine.replan([(entry[0], entry[1]) for entry in plan.files])
        if stamp and not _stamped(h1.get("run_signature")):
            return ""
        if callable(lists):
            lists = lists()
        if stamp and not _stamped(h1.get("run_signature")):
            return ""                       # a Generate started while they were read: they may be its
        return _differs(result, lists)
    except Exception as e:
        if stamp and not _stamped(h1.get("run_signature")):
            return ""
        return f"the comparison failed: {e}"


def _stamped(run_signature):
    """Whether `results/`'s run stamp still names this run (`analyzer.read_run_stamp`)."""
    from app import analyzer
    from app.path_utils import get_user_file
    return analyzer.read_run_stamp(get_user_file("results")) == run_signature


def _lists():
    from app.path_utils import get_user_file, list_reader
    out = {}
    for name, key in (("priority_learning_list.csv", "priority"), ("progressive_learning_list.csv", "progressive")):
        try:
            with open(os.path.join(get_user_file("results"), name), encoding="utf-8-sig", newline="") as f:
                out[key] = list(list_reader(f))
        except OSError:
            out[key] = []
    return out


def _same_value(want, got):
    if isinstance(got, bool) or isinstance(got, str) or got is None:
        return (want or "") == (got or "")
    if isinstance(got, int):
        try:
            return int(want) == got
        except (TypeError, ValueError):
            return False
    if isinstance(got, float):
        try:
            return abs(float(want) - got) <= 1e-9
        except (TypeError, ValueError):
            return False
    return (want or "") == (got or "")


def _differs(result, lists):
    """The first difference between the engine's columns and a Generate's lists (05 §1's plan columns), or ""."""
    for name, rows, columns in (("priority", result.priority, PRIORITY_COLUMNS),
                                ("progressive", result.progressive, PROGRESSIVE_COLUMNS)):
        want = lists.get(name) or []
        if len(want) != len(rows):
            return f"{name}: {len(rows)} rows, the Generate wrote {len(want)}"
        for i, (w, r) in enumerate(zip(want, rows)):
            for column in columns:
                if not _same_value(w.get(column), r.get(column)):
                    return (f"{name} row {i + 1} ({w.get('Word')}): {column} {r.get(column)!r}, "
                            f"the Generate wrote {w.get(column)!r}")
    return ""


def _log_shadow(line):
    """One line to `replan_shadow.log` in the local data folder's logs. Never raises."""
    try:
        from app.path_utils import get_local_data_path
        folder = os.path.join(get_local_data_path(), "logs")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, SHADOW_LOG), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " · " + line + "\n")
    except Exception:
        pass
