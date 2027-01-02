"""The journey's door's routes (journey v3 SPEC §3.2–§3.4): one registry, so each owner writes only its own function in
its own file and no two lanes edit one table. The transport is `app/door.py` (loopback, the token, Host / Origin);
the window hands this registry to it (`ShellWindow.door_routes`, started after the first frame).

**A route** is a row of `ROUTES`: its name (frozen in SPEC §3.3) -> (its owner's module, function), imported on the
first call, on the door's thread. The owner writes, in its own file:

    def door_route(body, app) -> dict         # body: the page's JSON, the token taken out; app: an `App`

It answers a dict (the door adds `ok: true`) or refuses with `door.RouteError(<plain words>, <kind>)`. It runs on the
door's handler thread: it opens what it needs there (the library store: its own connection on that thread), never
touches a widget, and the window hears of it the way it hears of its own presses (SPEC §3.2). A row whose module or
function isn't there yet answers `{ok: false, kind: "not_yet"}` (`NOT_YET`), and `hello` lists only the built ones,
so the page hides the rest.

**A reader** is a row of `READERS`, read by `state` ({since: render_stamp}) under its key:

    def door_state(lang, since_ns, app) -> a JSON value, or None (nothing changed since: left out)

`since_ns` is the page's render stamp in ns (None: the page sent none, so everything). A reader not built yet, or one
that raises (logged), is left out of the answer; `state` itself never fails for one reader.

**A waiting press never erases newer work** (Charter G4): a write sent from the page's queue carries `at`, its press
time in ms since the epoch (the page's `Date.now()`). Its owner asks `stale(at, <its record's last change, ns>)` and
skips a stale write, saying so (`door.RouteError(..., STALE)` for one record; a list of the skipped for a batch, as
`words/mark` does). The page then drops it and draws the app's value.

On since the journey v3 cut-over (`enabled()`; J-CUT turned `ON`): the window starts the door after its first frame and
*Your journey* opens the page through it; `SURASURA_DOOR=0` turns it off for one run (then nothing listens and the
journey is the page before the cut). Light to import: the window imports it after its first frame.
"""
import importlib
import math
import os
import sys
import time
from dataclasses import dataclass
from typing import Callable

ON = True                       # the journey v3 cut-over (J-CUT): the door, the v3 page and its Settings rows are on
ENV = "SURASURA_DOOR"           # "1" on, "0" off for one run (a test of the page before the cut), whatever ON says
LANGS = ("ja", "zh")
NOT_YET = "not_yet"             # a route whose owner isn't built yet: the page hides its control
STALE = "stale"                 # a waiting press older than its record's last change: skipped
LATE_MS = 24 * 60 * 60 * 1000   # a press that waited longer is late (the page's LATE_MS too): some do less then
CLOSED = "closed"               # Surasura is quitting: the page keeps the press in its queue

# The routes (SPEC §3.3; names frozen): route -> (the owner's module, its function `fn(body, app) -> dict`)
ROUTES = {
    "words/mark": ("app.services.word_marks", "door_route"),             # the word lists (Kotoba-K, J-DOOR)
    "words/undo": ("app.services.word_marks", "door_undo"),
    "episode/prestudied": ("app.services.prestudied", "door_route"),     # the library store (J-STORE)
    "episode/undo": ("app.services.prestudied", "door_undo"),
    "episode/seen": ("app.services.prestudied", "door_seen"),           # the words gone through (PRESTUDY-NEW)
    "episode/cards": ("app.connect.door_routes", "episode_cards"),       # its cards: made, when, waiting (PRESTUDY-SHOW)
    "line/flag": ("app.services.flags", "door_route"),                   # Send report's list (J-FLAGS)
    "settings/set": ("app.services.journey_settings", "door_route"),     # the page's settings (J-SET)
    "swap/queue": ("app.connect.door_routes", "swap_route"),             # Swap, the loop's queue (J-SWAP)
    "card/make": ("app.connect.door_routes", "card_route"),              # Connect, an asked card (J-SWAP)
    "line/choose": ("app.connect.door_routes", "choose_route"),          # Swap, the sentence a word's card takes (ASK-MOVE-2)
    "lines/held": ("app.connect.door_routes", "held_route"),             # the sentences cards have, and whose (ASK-WHY 2)
    "clip/cut": ("app.connect.door_routes", "clip_route"),               # Connect's clip (`door.serve_file`)
    "line/sound": ("modules.youtube_downloader.line_sound", "door_route"),   # ▶ on a YouTube line (LINE-SOUND)
    "line/video": ("app.services.play", "door_route"),                   # ▷, a line whose video isn't found (VIDEO-FOUND)
    "word/audio": ("app.connect.door_routes", "audio_route"),            # a card's word audio, read-only
    "find/words": ("app.services.word_find", "words_route"),             # the search: known words (J-FIND)
    "find/lines": ("app.services.word_find", "lines_route"),             # the search: the library's sentences
    "study/cards": ("modules.ukai.study", "door_route"),                 # ▶ Study this now's 🃏 (UKAI-SCORE §8.4)
}

# A route `hello` lists only while its owner says so (its setting, its yes): route -> (module, `fn() -> bool`)
SHOWN_WHILE = {"line/sound": ("modules.youtube_downloader.line_sound", "allowed_now")}

# What `state` reads back (SPEC §3.4): key in its answer -> (the owner's module, `fn(lang, since_ns, app)`)
READERS = {
    "marks": ("app.services.word_marks", "door_state"),
    "prestudied": ("app.services.prestudied", "door_state"),
    "flags": ("app.services.flags", "door_state"),
    "settings": ("app.services.journey_settings", "door_state"),
    "swaps": ("app.connect.door_routes", "swaps_state"),
    "chosen": ("app.connect.door_routes", "chosen_state"),              # the sentences chosen (ASK-MOVE-2)
    "cards": ("app.connect.door_routes", "cards_state"),
    "helps": ("app.journey_render", "helps_door_state"),                # 順's unlocking words (JOURNEY-STUDY-ORDER s2)
}

# The stamp of the journey in place for `hello` (JOURNEY-NEWER): `fn(lang, library)` -> ms since the epoch, or None (no
# page, or another language's or library's): an open page older than it says so, and the learner brings it in
RENDER_STAMP = ("app.journey_render", "render_stamp")


@dataclass
class App:
    """What a route may use of the running app: the window's `Services` (None in a bare test), the window's language
    now, whether the quit has begun, and the door's log (`log(where, exception)`). Read on the door's thread."""
    services: object = None
    language: Callable = lambda: "ja"
    closing: Callable = lambda: False
    log: Callable = lambda where, e: None


def enabled():
    asked = os.environ.get(ENV)
    return asked == "1" if asked in ("0", "1") else ON


def stale(at, changed_ns):
    """True when a waiting press is older than its record's last change: `at` the press's time (ms since the epoch),
    `changed_ns` the record's last change (ns since the epoch; None: unknown or never). A press with no time (sent at
    once, not from the queue) is never stale, and neither is one in the very ms of the change."""
    if not _ms_time(at) or changed_ns is None:
        return False
    return changed_ns // 1_000_000 > at             # (whole ms: exact for an int or a float `at`)


def late(at):
    """True for a press made more than a day ago (`at`, ms since the epoch); one with no time is never late here."""
    return _ms_time(at) and time.time() * 1000 - at > LATE_MS


def _ms_time(value):
    """A time the page can send: a finite number of ms since the epoch, not before it (JSON's NaN / Infinity, a bool,
    a string: no time)."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            and 0 <= value < 2 ** 53)


def resolve(spec):
    """(module, function) -> the function, or None when that module or function doesn't exist yet. A module that is
    there but fails to import raises (a bug, said as one; never hidden as *not yet*)."""
    module, name = spec
    try:
        found = importlib.import_module(module)
    except ModuleNotFoundError as e:
        if e.name is not None and (e.name == module or module.startswith(e.name + ".")):
            return None
        raise
    fn = getattr(found, name, None)
    return fn if callable(fn) else None


def routes(app):
    """The door's route table (`door.start(routes, …)`): every row of `ROUTES`, then `hello` and `state`."""
    table = {name: _route(spec, app) for name, spec in ROUTES.items()}
    table["hello"] = lambda body: hello(body, app)
    table["state"] = lambda body: state(body, app)
    return table


def _route(spec, app):
    def call(body):
        from app import door
        if app.closing():
            raise door.RouteError("Surasura is closing.", CLOSED)
        fn = resolve(spec)
        if fn is None:
            raise door.RouteError("This isn't in your Surasura yet.", NOT_YET)
        if not (isinstance(body, dict) and body.get("ahead")):
            _stop_clips_ahead()                 # a press on the page: the journey's clips cut ahead of it stop (J-CLIP)
        return fn(body, app)
    return call


def _stop_clips_ahead():
    """`clips.stop_ahead`, only once something asked for clips ahead (the module is never imported for it)."""
    clips = sys.modules.get("app.connect.clips")
    if clips is not None:
        try:
            clips.stop_ahead()
        except Exception:
            pass


def _lang(body):
    from app import door
    lang = body.get("lang")
    if lang not in LANGS:
        raise door.RouteError("Surasura couldn't read that.", "refused")
    return lang


def _built(spec, app):
    """Whether `hello` lists the route: built, or there but broken (logged; its press then answers *crashed*, so a
    broken owner is seen, never hidden as not yet)."""
    try:
        return resolve(spec) is not None
    except Exception as e:
        app.log("journey_door.resolve", e)
        return True


def hello(body, app):
    """Once, after the page's first word is drawn: the door's version, the window's language, the page's library (its
    name, as the render wrote it in the page's head: the page sends only to its own library, D31), the stamp of that
    library's journey in place now, and the routes that are built (the page hides the others)."""
    from app import door
    lang = _lang(body)
    stamp, library = None, library_id(lang)
    try:
        fn = resolve(RENDER_STAMP)
        stamp = fn(lang, library) if fn is not None else None
    except Exception as e:
        app.log("journey_door.hello", e)
    return {"version": door.VERSION, "lang": app.language(), "library": library, "render_stamp": stamp,
            "routes": sorted(name for name, spec in ROUTES.items() if _built(spec, app) and _shown(name, app))}


def _shown(name, app):
    """Whether the page shows the route's control now (`SHOWN_WHILE`; any other: always)."""
    if name not in SHOWN_WHILE:
        return True
    try:
        return bool(resolve(SHOWN_WHILE[name])())
    except Exception as e:
        app.log("journey_door.shown", e)
        return False


def library_id(lang):
    """The name of `lang`'s library (`library_store.library_name`), or None when it can't be told."""
    try:
        from app import library_store, path_utils
        return library_store.library_name(lang, path_utils.get_data_path(lang))
    except Exception:
        return None


def state(body, app):
    """What changed since the page's render (`since`, its render stamp in ms): each reader's answer under its key,
    readers not built or failing left out, and `at`, the time it was read (ms). `only` (a list of keys): just those
    readers (the page's pending card marks read `swaps` alone while one waits: JOURNEY-PENDING)."""
    lang = _lang(body)
    since = body.get("since")
    since_ns = int(since * 1_000_000) if _ms_time(since) else None
    only = body.get("only")
    only = set(k for k in only if isinstance(k, str)) if isinstance(only, list) else None
    out = {"at": time.time_ns() // 1_000_000}
    for key, spec in READERS.items():
        if only is not None and key not in only:
            continue
        try:
            fn = resolve(spec)
            value = fn(lang, since_ns, app) if fn is not None else None
        except Exception as e:
            app.log(f"journey_door.state {key}", e)
            continue
        if value is not None:
            out[key] = value
    return out
