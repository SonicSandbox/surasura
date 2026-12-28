"""The AnkiConnect wire — the one place in Surasura that speaks to Anki.

Standard library only (`urllib.request`, mirroring `app/update_checker.py`), loopback only, and it
never raises anything but `AnkiError`. Every function here is a thin, testable shell around one
JSON POST, so whatever sits above it stays pure data and the windows above that can degrade
politely when Anki is closed. Callers import it lazily; the Junban module borrows it through
`modules/junban/ankiconnect.py`, which re-exports these names and keeps its own writers.

**Tests reach this module by patching the global `urllib.request.urlopen`.** That only works
because `invoke` calls it through the module attribute. `from urllib.request import urlopen` would
bind the real function at import time and silently defeat every one of those patches.

Everything below was verified live against this user's AnkiConnect (121 actions) on 2026-09-17.
These are reproduced failure modes, not defensive style — each one costs real, silent data damage:

  * **`"version": 6` goes on the envelope AND on every `multi` sub-action.** Omitted, a sub-action
    quietly defaults to version 4 and comes back as a bare result with no `{"result","error"}`
    wrapper — so the caller's error check reads a value that was never there.
  * **`due` must be sent as an `int`.** A string raises *inside* AnkiConnect and surfaces as
    `[[False, "'str' object cannot be interpreted as an integer"]]` with `error: null`, **leaving
    the old value in place**. Measured, restored, confirmed.
  * **Success for `setSpecificValueOfCard` is `result == [True]`, appended once per CALL** — not
    once per key. The README's documented `[true, true]` is simply wrong.
  * **A validation failure returns a bare `false` (or `[[False, msg]]`) with `error: null`.** A
    client that checks only `error` reports success on every silent no-op, which is the worst
    possible outcome here: the user believes their queue was reordered and it was not.
  * **No `Origin` header** is sent (the stdlib default) — that is precisely what avoids the
    permission prompt and any CORS configuration on the Anki side.

Two actions are refused at the choke point rather than left to discipline: `sync` (this module must
never push anything to AnkiWeb on the user's behalf) and `setDueDate` (it converts new cards into
review cards — the exact opposite of what this feature is for, and it would destroy a schedule).
The check covers `multi` sub-actions too, so neither can be smuggled through a batch. A URL that is
not loopback is refused the same way: Surasura is offline-only, and this client may never become a
new network destination (CLAUDE.md §1).

**The one exception, named: `sync()`** (K59; E1.1 04 §3, the sync rule `app/anki_sync_rule.py`, Sonic's Q4-4). With
the fast re-plan's preview on, Surasura asks Anki to sync once at a session's first write (so reviews made on the
phone arrive before a position is written over them) and once about a minute after tomorrow's cards change. It is
Anki's own sync to the user's own AnkiWeb account, asked over the same loopback AnkiConnect, holding the Anki-write
lock — `invoke` still refuses `sync` from anywhere else, `multi` included.

**The second, named: `save_deck_config()`** (G1.2-5; K84). Deck options are the user's: `invoke` refuses every
deck-options write (`DECK_OPTION_ACTIONS`), `multi` included. Settings' *New cards a day* writes the one value the user
confirmed — `new.perDay`, the rest of the group as Anki sent it — through this door, holding the Anki-write lock.

**One writer at a time (E1.4).** Every function that writes Anki takes the Anki-write lock first
(`writer` / `take_writer`; `app/locks.py`, shared by every install of one Windows user), and an action
off `READ_ACTIONS` is sent only by a thread holding it — refused here, before a socket opens, like the
two above. Every caller reads one address, `address(settings)`.

**Reads through Torii** (`app/torii.py`, a local AnkiConnect-compatible service that answers with Anki shut): inside
`through(port)`, every request of the calling thread goes to that port of this computer instead of its `url`, and a write
is refused in `_send`, whoever asks and whatever lock it holds — `sync()` and `save_deck_config()` too. A write to an
address that is Torii's own (typed in by hand) is refused as well.

**Writes through Torii**: only inside `through(port, writes=True)`, which a writer opens for itself (`app/torii.writing`),
and only the actions of `SHUT_WRITES`, holding the write lock as ever. Each goes only into the profile Torii works on
(`ownProfile`: Anki may be opened in the middle of a run, on another one). Nothing is sent twice: a refusal, or an answer
that never came, is Anki closed (`_refused_by_torii`). Torii syncs around its writes itself; Surasura asks for none.
"""

import contextlib
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# Where AnkiConnect listens unless the user has moved it.
DEFAULT_URL = "http://127.0.0.1:8765"

# AnkiConnect's current API version. It must appear on the envelope *and* on every sub-action of a
# `multi`; see the module docstring.
API_VERSION = 6

# Never sent, from anywhere in Surasura. `sync` is the user's decision and nobody else's;
# `setDueDate` turns a new card into a review card, silently discarding a schedule. Blocking them
# here means no later work package can reach them by accident.
FORBIDDEN_ACTIONS = frozenset({"sync", "setDueDate"})

# Deck options are the user's (`modules/junban/reposition.py` never calls `saveDeckConfig`). `invoke` refuses these
# from everywhere, `multi` included; the one exception, named: G1.2-5 (K84) — Settings' *New cards a day*,
# `app/anki_deck_options.write_new_per_day`, on the user's click after a confirmation naming the deck — sends
# `saveDeckConfig` through `save_deck_config`, holding the Anki-write lock. The other three are never sent.
DECK_OPTION_ACTIONS = frozenset({"saveDeckConfig", "setDeckConfigId", "cloneDeckConfigId", "removeDeckConfigId"})

# The AnkiConnect ports this run treats as closed (comma-separated): a call to one is Anki closed, answered in `_send`
# before a socket opens. Dev only — set by with-lock.sh for every ticket but the anki lock's, and by the test
# harness for every child a test starts (a smoke window under a test ticket once reached a running Anki); never
# in settings.json, never a learner's.
CLOSED_ENV = "SURASURA_ANKI_CLOSED"

# The only hosts this client will talk to. Anything else is refused before a socket is opened.
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

# The one lock every Anki writer takes (`writer`, E1.4 §W): two writers never write Anki at once.
WRITER_LOCK = "anki-writer"

# The automatic step's verb (both halves): the dashboard's update wait tells it apart from a window's.
AUTOMATIC_STEP = "the automatic 順 step"

# The actions Surasura sends that change nothing in the collection, plus the two window calls a reorder
# ends with. Anything else — every write action, and any new one — is sent only by a thread holding
# `WRITER_LOCK`, so a writer that forgot the lock is refused in its first test instead of racing in use.
READ_ACTIONS = frozenset({
    "version", "requestPermission", "apiReflect", "deckNames", "modelNames", "modelFieldNames",
    "findCards", "findNotes", "cardsInfo", "notesInfo", "cardsToNotes", "getDeckConfig", "areSuspended",
    "cardsModTime", "notesModTime",         # the fast re-plan's warm card map (E1.1 03 §3.2): reads only
    "guiReviewActive", "getActiveProfile", "getProfiles",
    "guiCurrentCard",                       # OPEN 40: the card under review, for the one review check's idle rule
    "modelTemplates",                       # Piyo's translations: which field a card's front shows (card_translations)
    "getReviewsOfCards",                    # KNOWN-AGAIN: a swapped card's answers since its swap (Anki's review log)
    "retrieveMediaFile",                    # a media file's bytes (Anki's and Torii's own: its name alone, never a path)
    "getMediaFilesNames",                   # is a clip's name taken (`connect/media_names`): names alone
    "getDecks",                             # Michi-DK: which deck each of Connect's cards is in (connect/decks.py)
    "toriiStatus",                          # `app/torii.py`: may its collection be read now
    "reloadCollection", "guiDeckBrowser",
    "guiBrowse", "guiSelectCard",           # 順's *Try it* / *Show them in Anki*: Anki's browser opened (sorted by
                                            # due, which it remembers); no card or note changed
})


# What may be written with Anki closed, through Torii (`through`): each sets a value, so the same press again can't double
# it — but `addNote`, a swap's new card: looked for by its job's tag before it is sent again (`swap.add_new_card`), and
# Torii says no error of a note that landed — and each is tried on a real collection, Anki closed and open (tests/test_torii_writes.py; TORII-9B's register). An
# action comes in here with its writer and its test, never before.
SHUT_WRITES = frozenset({
    "changeDeck",                                                       # cards moved to a deck (`connect/decks`)
    "suspend", "unsuspend", "setSpecificValueOfCard",                   # a pair put away, a swap undone (`connect/swap`);
                                                                        # *Card order* and its Undo (`junban_view`)
    "updateNoteFields", "addTags", "removeTags", "storeMediaFile", "deleteMediaFile",       # ... one made in place
    "addNote",                                                          # ... its new card (`connect/runner._language`)
})
SHUT_CARD_KEYS = frozenset({"flags", "due"})        # of a card's values (`setSpecificValueOfCard` reaches its whole
                                            # schedule); `due` a new card's place alone: Torii refuses any other's
SHUT_WRITE_S = 60               # a write's time there, at least: Torii may wait 12 s for Anki and 20 s for a sync first


class AnkiError(Exception):
    """A failure worth showing the user, tagged so the caller can react differently per kind.

    kind: 'offline'  — nothing is listening, or it timed out (Anki closed, or no profile loaded)
          'protocol' — something answered, but not in AnkiConnect's shape
          'action'   — AnkiConnect answered and refused the request (`busy`: only because Anki is busy with a
                       collection operation — `BUSY_REPLIES`, `is_busy`)
          'refused'  — this module declined to send it (FORBIDDEN_ACTIONS, not loopback, or a write
                       action from a thread not holding the Anki-write lock)
    """

    def __init__(self, message, kind="action"):
        super().__init__(message)
        self.kind = kind
        self.busy = False


def is_loopback(url):
    """True only for a URL whose host is 127.0.0.1, localhost or ::1. Never raises."""
    try:
        host = urllib.parse.urlsplit(str(url)).hostname
    except ValueError:
        return False
    return (host or "").lower() in _LOOPBACK_HOSTS


# A pair of different custom addresses already named in the log (`address`): said once, not on every call.
_ADDRESS_NOTED = set()


def address(settings):
    """The one AnkiConnect address every Anki caller reads (E1.4 §A). Never empty.

    `anki_connect_url` when it is set and isn't the default; else `junban_url` when it is (2.x's
    second key, retired: a hand edit is read so nobody loses it, and the dashboard's next full save
    writes it as `anki_connect_url`); else `DEFAULT_URL`. Both custom and different: the first wins,
    and the log says so once.
    """
    settings = settings or {}

    def custom(key):
        value = str(settings.get(key) or "").strip()
        return value if value != DEFAULT_URL else ""

    main, junban = custom("anki_connect_url"), custom("junban_url")
    if main and junban and main != junban and (main, junban) not in _ADDRESS_NOTED:
        _ADDRESS_NOTED.add((main, junban))
        print(f"AnkiConnect: using anki_connect_url ({main}), not junban_url ({junban}).")
    return main or junban or DEFAULT_URL


def _forbidden_in(action, params):
    """The first forbidden action name in `action` or, for a `multi`, in any of its sub-actions
    (nested `multi`s included). Returns None when the request is clean."""
    if action in FORBIDDEN_ACTIONS or action in DECK_OPTION_ACTIONS:
        return action
    if action == "multi" and isinstance(params, dict):
        for sub in params.get("actions") or []:
            if isinstance(sub, dict):
                found = _forbidden_in(sub.get("action"), sub.get("params"))
                if found:
                    return found
    return None


def _write_in(action, params, but=frozenset()):
    """The first action in `action` (or a `multi`'s sub-actions, nested ones included) that isn't on
    READ_ACTIONS (nor in `but`: SHUT_WRITES, a card's values by SHUT_CARD_KEYS alone), or None when the request
    only reads."""
    if action == "multi" and isinstance(params, dict):
        for sub in params.get("actions") or []:
            found = _write_in(sub.get("action"), sub.get("params"), but) if isinstance(sub, dict) else "multi"
            if found:
                return found
        return None
    if action == "setSpecificValueOfCard" and action in but:
        keys = params.get("keys") if isinstance(params, dict) else None
        return None if isinstance(keys, list) and keys and set(keys) <= SHUT_CARD_KEYS else action
    return None if action in READ_ACTIONS or action in but else str(action)


# --------------------------------------------------------------------------- #
# The Anki-write lock (E1.4 §W)
# --------------------------------------------------------------------------- #
def _update_waits():
    """An update is waiting for Surasura's work to finish (S1.1): no Anki write may begin."""
    try:
        from app import updater
        return updater.children_held()
    except Exception:
        return False


def writer(verb, wait=0.0, cancel=None, on_wait=None):
    """Take the Anki-write lock for `verb` ("順 reorder", "Backfill") -> the held lock (a context
    manager), or raise `locks.Busy`. Every function that writes Anki holds it from the first read its
    writes are planned from to the last write, on the worker that writes (never the GUI thread).

    `wait` / `cancel` / `on_wait` are `locks.take`'s. Refused while an update waits (holder "an
    update"), both before the take and again right after it: a window that waited minutes must not
    start writing in the moment an update began waiting.
    """
    from app import locks
    if _update_waits():
        raise locks.Busy(WRITER_LOCK, {"verb": "an update"})
    held = locks.take(WRITER_LOCK, verb, wait=wait, cancel=cancel, on_wait=on_wait)
    if _update_waits():
        held.release()
        raise locks.Busy(WRITER_LOCK, {"verb": "an update"})
    return held


def _since(holder):
    """" (since 15:40)" from the holder record's local start time, or "" when it has none."""
    started = str((holder or {}).get("started") or "")
    return f" (since {started[11:16]})" if len(started) >= 16 else ""


def busy_message(busy):
    """The line a writer's refusal shows when the lock is held: who is writing, since when."""
    holder = getattr(busy, "holder", None) or {}
    verb = str(holder.get("verb") or "")
    if verb == "an update":
        return "An update is waiting to install. Try again once it has finished."
    if not verb:
        return "Another Surasura is writing to Anki. Try again when it finishes."
    return f"{verb[:1].upper()}{verb[1:]} is writing to Anki{_since(holder)}. Try again when it finishes."


def waiting_line(holder):
    """The status line a window shows while its writer waits for the lock."""
    verb = str((holder or {}).get("verb") or "") or "another Surasura"
    return f"Waiting for {verb} to finish writing to Anki…"


# OPEN 40 (Sonic 2026-11-21: "a card left open overnight does not hold mining forever"): a reviewer left on one card
# this long is no review — every writer that waits for your review (Connect's cards, Tidy, the shelf, Junban's put-back
# …) goes on, and a card you answer after makes it a review again. Measured from the first look that saw that card, in
# this process (Connect's own loop looks every runner.LOOK_EVERY_S while it waits). PROVISIONAL: 10 min.
REVIEW_IDLE_S = 600.0
_review_card = {}               # url -> (the card under review, when a look first saw it, the last look: monotonic)


def reviewing(url, cancel=None, errors=False):
    """Is the user reviewing in Anki now (`guiReviewActive`)? False when Anki doesn't answer, or the
    address can't be used: the writer's own first read then says why it can't go on. Never raises — unless `errors`
    (a caller that tells Anki busy or gone apart itself: 順's automatic run, the command line's fill): then `patient`'s
    AnkiError as it came. Anki busy with a collection operation is waited out first (`patient`, until `cancel` is set):
    a card answered in the reviewer is one. **The one check** (OPEN 40, the dup audit 2026-11-22): every caller asks it,
    or `review_on` for an answer it read in a request of its own — no second "is a review on".
    False too once the reviewer has shown the same card for REVIEW_IDLE_S (`_idle`)."""
    try:
        active = patient("guiReviewActive", url, timeout=5, cancel=cancel)
    except Exception:
        _review_card.pop(url, None)     # Anki gone or unreadable: its next review starts a clock of its own
        if errors:
            raise
        return False
    return review_on(url, active, cancel)


def review_on(url, answer, cancel=None):
    """The one rule over an answer to `guiReviewActive` — `reviewing`'s own, or one a writer read in the same request
    as its cards (順's re-checks, `modules/junban`: the review and the read one answer): a review only for `True` from
    a reviewer that isn't idle (`_idle`)."""
    if answer is not True:
        _review_card.pop(url, None)
        return False
    return not _idle(url, cancel)


def _idle(url, cancel=None):
    """The reviewer on the card a look saw first REVIEW_IDLE_S ago or more (`guiCurrentCard`'s id)? A card Anki
    doesn't name (no answer, a reply without one) is never idle: the review holds, as before. A card no look saw for
    REVIEW_IDLE_S starts its clock again: nothing says it stayed on screen meanwhile (a review closed and opened again
    on the same card)."""
    try:
        card = patient("guiCurrentCard", url, timeout=5, cancel=cancel)
    except Exception:
        return False
    card_id = card.get("cardId") if isinstance(card, dict) else None
    if card_id is None:
        _review_card.pop(url, None)
        return False
    now = time.monotonic()
    seen = _review_card.get(url)
    if seen is None or seen[0] != card_id or now - seen[2] >= REVIEW_IDLE_S:
        _review_card[url] = (card_id, now, now)
        return False
    _review_card[url] = (card_id, seen[1], now)
    return now - seen[1] >= REVIEW_IDLE_S


REVIEWING = "You're reviewing in Anki. Press again when you're done."
CHANGED = "Your cards changed while this waited. Look at the preview again."
CLOSED = "Stopped before writing anything: the window was closed."


def take_writer(verb, url, wait=0.0, cancel=None, on_wait=None, changed=None):
    """`writer`, as each Anki writer starts: -> `(held, None)`, or `(None, problem)` with the line its
    refusal shows. Held elsewhere (or an update waiting) is refused; after an actual wait it is checked
    again — the user reviewing now refuses (a delayed write never lands mid-review), and so does
    `changed()` (a Restore whose snapshot the writer it waited for replaced). `cancel` set by then (the
    window closed as the lock came free) refuses too. Whatever goes wrong here, the lock is let go."""
    from app import locks
    try:
        held = writer(verb, wait=wait, cancel=cancel, on_wait=on_wait)
    except locks.Busy as e:
        return None, busy_message(e)
    try:
        problem = None
        if held.waited:
            problem = REVIEWING if reviewing(url, cancel) else (CHANGED if changed is not None and changed() else None)
        if problem is None and cancel is not None and cancel.is_set():
            problem = CLOSED
    except BaseException:
        held.release()
        raise
    if problem:
        held.release()
        return None, problem
    return held, None


# --------------------------------------------------------------------------- #
# Anki busy with a collection operation (#370, a 3.0.2 field report)
# --------------------------------------------------------------------------- #
# The newer AnkiConnect (its rewrite) refuses a request with one of these while Anki runs a collection operation: an
# AnkiWeb sync (Surasura's own S1 / S3 too), Check Database, an import, a card answered in the reviewer, AnkiConnect's
# own reads for another program. Anki is open and the request was fine: it clears by itself. The older AnkiConnect
# never says so — it answers late (`timed_out`).
BUSY_REPLIES = ("a collection operation is active", "collection lifecycle operation is active",
                "anki has an active collection operation")
BUSY_WAIT_S = 20.0              # how long `patient` waits for one to finish
BUSY_POLL_S = 2.0               # how often it asks again meanwhile


def refusal(action, error):
    """The AnkiError for AnkiConnect refusing `action` with `error` (a reply's, or a `multi` slot's): kind "action",
    marked `busy` when the refusal is only Anki busy with a collection operation (`BUSY_REPLIES`)."""
    refused = AnkiError(f"Anki refused '{action}': {error}", kind="action")
    refused.busy = any(reply in str(error).casefold() for reply in BUSY_REPLIES)
    return refused


def is_busy(error):
    """Is `error` Anki open but busy — a collection operation under way (`busy`), or no answer in time
    (`timed_out`)? A wait that clears by itself: not now, never a failure to show."""
    return bool(getattr(error, "busy", False) or getattr(error, "timed_out", False))


def patient(action, url, timeout=5, cancel=None, **params):
    """`invoke` for a read, asked again every BUSY_POLL_S while Anki is busy with a collection operation, for about
    BUSY_WAIT_S (never once the next ask would pass it, nor once `cancel` is set) -> its result. Still busy after that:
    that AnkiError (`is_busy`); any other at once. A write is refused before anything is sent: asked again, it could
    land twice."""
    write = _write_in(action, params)
    if write:
        raise AnkiError(f"'{write}' changes Anki, so it is never asked again.", kind="refused")
    deadline = time.monotonic() + BUSY_WAIT_S
    while True:
        try:
            return invoke(action, url, timeout=timeout, **params)
        except AnkiError as e:
            if not e.busy or time.monotonic() + BUSY_POLL_S >= deadline or (cancel is not None and cancel.is_set()):
                raise
        time.sleep(BUSY_POLL_S)


# --------------------------------------------------------------------------- #
# One request
# --------------------------------------------------------------------------- #
def invoke(action, url, timeout=30, **params):
    """POST one action and return its `result`, raising `AnkiError` on anything else.

    The `error` field is checked *and* the envelope shape is checked: at version 6 a well-formed
    reply is always `{"result": ..., "error": ...}`, so a reply missing those keys means we are
    talking to something that is not AnkiConnect (a proxy, a dev server on the same port) and the
    caller must not read a `result` out of it.
    """
    forbidden = _forbidden_in(action, params)
    if forbidden:
        # A programming error, not a user one — but it must never become a network call.
        raise AnkiError(f"'{forbidden}' is not allowed from this module.", kind="refused")
    _loopback_only(url)
    write = _write_in(action, params)
    if write:
        _writer_held(write)
    return _send(action, url, timeout, params)


def closed_for_run(url):
    """Whether `url`'s port is one CLOSED_ENV names. Never raises."""
    ports = os.environ.get(CLOSED_ENV)
    if not ports:
        return False
    try:
        port = urllib.parse.urlsplit(str(url)).port
    except ValueError:
        return False
    return port is not None and port in {int(p) for p in ports.split(",") if p.strip().isdigit()}


_THROUGH = threading.local()       # .port: this thread's requests go there; .writes: SHUT_WRITES too (`through`)


@contextlib.contextmanager
def through(port, writes=False):
    """Every request this thread makes in the block goes to `port` of this computer — Torii's (`app/torii.ready`) —
    whatever `url` it was given: the callers' `url` stays the learner's own address (the known-words sync keeps it in
    its state, and another one makes the next sync a full one). Reads only: a write is refused (`_send`) — but, with
    `writes`, SHUT_WRITES go (`app/torii.writing`). `port` None: nothing changes."""
    before = getattr(_THROUGH, "port", None), getattr(_THROUGH, "writes", False)
    if port is not None:
        _THROUGH.port, _THROUGH.writes = port, writes
    try:
        yield
    finally:
        _THROUGH.port, _THROUGH.writes = before


def writes_shut():
    """Is this thread on a writer's route to Torii (Anki closed)? For work that Torii can only do half of."""
    return getattr(_THROUGH, "port", None) is not None and getattr(_THROUGH, "writes", False)


def _reads_only(action, params, port, url):
    """Raise when `action` is a write that would reach Torii: this thread reads through it (`port`; a writer's own route
    takes SHUT_WRITES), or `url` is its."""
    opened = port is not None and getattr(_THROUGH, "writes", False)
    write = _write_in(action, params, SHUT_WRITES if opened else frozenset())
    if write is None:
        return
    from app import torii
    if port is not None or torii.at(url):
        raise AnkiError(torii.ONLY_READS if port is None else
                        f"'{write}' changes Anki, and Surasura doesn't do that while Anki is closed.", kind="refused")


def _refused_by_torii(told, error):
    """The AnkiError for what Torii didn't do (`told`: its reply's `torii`, with the reason's `code`): Anki closed to
    every caller, whatever is in the way — they wait and look again, and send nothing twice, as after an answer that
    never came (`uncertain` is that) — with Torii's own words. An Anki that is open and says nothing is a busy one."""
    code = told.get("code") if isinstance(told, dict) else None
    refused = AnkiError(str(error), kind="offline")
    refused.timed_out = code == "anki_busy"
    return refused


def _loopback_only(url):
    if not is_loopback(url):
        raise AnkiError(f"Refusing to contact {url}: AnkiConnect must be on this computer "
                        "(127.0.0.1 or localhost).", kind="refused")


def _writer_held(what):
    from app import locks
    if not locks.held_here(WRITER_LOCK):
        # Failing closed: a write sent without the lock could interleave with another writer's.
        raise AnkiError(f"'{what}' changes Anki, so it is sent only while holding the "
                        "Anki-write lock.", kind="refused")


# What `sync` answers (AnkiConnect's own words): no AnkiWeb login on the profile, and a sync that needs the user's
# choice (a full sync up or down) — both refused by AnkiConnect without a dialog.
SYNC_NOT_SIGNED_IN = "auth not configured"
SYNC_NEEDS_FULL = "Sync status"


def sync(url, timeout=120, errors=False):
    """Ask Anki to sync the open profile with AnkiWeb (the module docstring's one exception; the caller is the
    sync rule, `app/anki_sync_rule.py`) -> "synced", "not-signed-in" (the profile has no AnkiWeb login),
    "full-sync" (AnkiWeb wants a full sync: the user's choice, never waited on), "busy" (Anki busy with a collection
    operation — its own sync, Check Database: asked again later, never a failure) or "failed: <why>". Sent only
    while holding the Anki-write lock; raises AnkiError only for that refusal and a URL that isn't loopback — and,
    with `errors` (a caller that tells Anki gone apart itself, as `reviewing`'s: *Make my new cards again…*), Anki
    closed as it came (`offline`), never as AnkiWeb's "failed" (one past the timeout is Anki open but busy,
    `timed_out`: still "failed: …")."""
    _loopback_only(url)
    _writer_held("sync")
    try:
        _send("sync", url, timeout, {})
    except AnkiError as e:
        text = str(e)
        if e.kind == "action" and SYNC_NOT_SIGNED_IN in text:
            return "not-signed-in"
        if e.kind == "action" and SYNC_NEEDS_FULL in text:
            return "full-sync"
        if e.busy:
            return "busy"
        if e.kind == "refused" or (errors and e.kind == "offline" and not getattr(e, "timed_out", False)):
            raise
        return f"failed: {text}"
    return "synced"


def save_deck_config(url, config, timeout=30):
    """Write one options group (`saveDeckConfig`): the one door for it (`DECK_OPTION_ACTIONS`; G1.2-5's one caller,
    `app/anki_deck_options.write_new_per_day`). Sent only while holding the Anki-write lock -> True when Anki says it
    saved; False when it answered anything else (a bare `false`: no group with that id). Raises AnkiError."""
    _loopback_only(url)
    _writer_held("saveDeckConfig")
    return _send("saveDeckConfig", url, timeout, {"config": config}) is True


def _send(action, url, timeout, params):
    """One POST, after the checks (`invoke`'s, or `sync`'s): the envelope, the reply's shape. A port this run treats as
    closed (CLOSED_ENV) is Anki closed, as a refused connection would be, and nothing is sent. No write reaches Torii
    (`_reads_only`): this is the one way out, so the one place it is asked."""
    _loopback_only(url)
    port = getattr(_THROUGH, "port", None)
    _reads_only(action, params, port, url)
    if port is not None:
        url = f"http://127.0.0.1:{port}"
    if closed_for_run(url):
        error = AnkiError(f"Could not reach Anki at {url} (its port is closed for this run: {CLOSED_ENV}). "
                          "Is Anki running?", kind="offline")
        error.timed_out = False
        raise error
    payload = {"action": action, "version": API_VERSION, "params": params}
    if port is not None and getattr(_THROUGH, "writes", False):
        payload["torii"] = {"client": "Surasura", "ownProfile": True}
        if _write_in(action, params):
            timeout = max(timeout, SHUT_WRITE_S)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    # Content-Type only. No Origin header, deliberately: its absence is what keeps AnkiConnect from
    # showing the user a permission prompt on every run.
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})

    try:
        # Through the module attribute, never a from-import — see the module docstring.
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as e:
        raise AnkiError(f"AnkiConnect returned HTTP {e.code} for '{action}'.", kind="protocol")
    except (urllib.error.URLError, socket.timeout, OSError) as e:
        # ConnectionRefusedError is an OSError, and it is by far the common case: Anki is shut.
        error = AnkiError(f"Could not reach Anki at {url} ({e}). Is Anki running?", kind="offline")
        # A timeout is Anki open but busy (its own sync, Check Database, a big read), not Anki closed (E3.1 review 3
        # R6: the sync rule's "Anki closed since" must not come from it).
        error.timed_out = isinstance(getattr(e, "reason", e), (socket.timeout, TimeoutError))
        raise error

    try:
        reply = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise AnkiError(f"Anki sent a reply that isn't JSON (action '{action}').", kind="protocol")

    if not isinstance(reply, dict) or "result" not in reply or "error" not in reply:
        raise AnkiError(f"Unexpected reply shape from '{action}' — is this really AnkiConnect?",
                        kind="protocol")
    if reply["error"] is not None:
        raise _refused_by_torii(reply["torii"], reply["error"]) if "torii" in reply else refusal(action, reply["error"])
    return reply["result"]


def multi(actions, url, timeout=60):
    """Send several actions in one request; return the raw per-action replies, unexamined.

    Each sub-action is stamped with the API version here so no caller can forget (forgetting is the
    version-4 trap in the module docstring). The replies are returned *raw* —
    `[{"result": [True], "error": None}, ...]` — because what counts as success differs per action,
    and only the caller knows which item each slot belongs to. A forbidden sub-action refuses the
    whole batch before anything is sent (`invoke` checks it).
    """
    stamped = []
    for action in actions:
        entry = dict(action)
        entry["version"] = API_VERSION
        stamped.append(entry)
    if not stamped:
        return []                       # nothing to send; don't wake Anki up for an empty list

    result = invoke("multi", url, timeout=timeout, actions=stamped)
    if not isinstance(result, list):
        raise AnkiError("'multi' did not return a list of results.", kind="protocol")
    return result


# --------------------------------------------------------------------------- #
# Liveness and capability
# --------------------------------------------------------------------------- #
def probe(url, required=(), timeout=5):
    """Is Anki up, and can it do what the caller needs? Returns a dict; never raises.

    `{"ok": bool, "version": int|None, "missing": [action, ...], "error": str}` (+ `"timed_out": True` when Anki
    is open but didn't answer in time, `"closed": True` when nothing answered at all)

    Windows call this on open and show the answer in their connection row, so every failure has to
    come back as data. `required` is the caller's capability gate: an AnkiConnect too old to expose
    an action the feature depends on cannot be worked around, and the feature must say so up front
    rather than at the moment of use. With no `required` actions, `apiReflect` is not asked at all.
    """
    required = tuple(required or ())
    report = {"ok": False, "version": None, "missing": [], "error": ""}
    try:
        # requestPermission doubles as the liveness check: it is the one action AnkiConnect answers
        # before any API-key check, and its reply carries the version.
        permission = invoke("requestPermission", url, timeout=timeout)
        if isinstance(permission, dict):
            if isinstance(permission.get("version"), int):
                report["version"] = permission["version"]
            granted = permission.get("permission")
            if granted is not None and granted != "granted":
                report["error"] = ("Anki did not grant access (it may be showing a permission "
                                   "prompt — accept it and try again).")
                return report
        if report["version"] is None:
            report["version"] = invoke("version", url, timeout=timeout)

        if required:
            present = invoke("apiReflect", url, timeout=timeout,
                             scopes=["actions"], actions=list(required))
            available = present.get("actions") if isinstance(present, dict) else None
            available = available if isinstance(available, list) else []
            report["missing"] = [name for name in required if name not in available]
    except AnkiError as e:
        report["error"] = str(e)
        report["timed_out"] = bool(getattr(e, "timed_out", False))     # open but busy, not closed
        report["closed"] = e.kind == "offline" and not report["timed_out"]
        return report

    if report["missing"]:
        report["error"] = ("This AnkiConnect is missing " + ", ".join(report["missing"]) +
                           " — update the add-on to use this feature.")
        return report
    report["ok"] = True
    return report


# --------------------------------------------------------------------------- #
# Reading the collection
# --------------------------------------------------------------------------- #
def escape_query(value):
    """Escape a value (usually a deck name) for a quoted Anki search term. Real deck names contain
    both of these."""
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def _int_ids(values):
    """Ids as ints, junk dropped: a malformed id is not worth failing a whole run over, but it must
    never be passed along as a string either."""
    ids = []
    for value in values:
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    return ids


def find_cards(url, query):
    """Card ids for a search. **The order is meaningless** — AnkiConnect calls `find_cards` with
    `SortOrder.NoOrder`, so callers sort by what they care about, never by position in this list."""
    found = invoke("findCards", url, query=query)
    return _int_ids(found) if isinstance(found, list) else []


def find_notes(url, query):
    """Note ids for a search, as ints. Same caveat on order as `find_cards`."""
    found = invoke("findNotes", url, query=query)
    return _int_ids(found) if isinstance(found, list) else []


def deck_names(url):
    """Every deck name, in Anki's own order."""
    names = invoke("deckNames", url)
    return [str(name) for name in names] if isinstance(names, list) else []


def _chunks(items, size):
    """Fixed-size slices. `size` is clamped to at least 1 so a bad setting cannot loop forever."""
    size = max(1, int(size or 1))
    for start in range(0, len(items), size):
        yield items[start:start + size]


def _info(action, url, ids, chunk, timeout=30):
    """Shared body of cards_info/notes_info: chunk, request, keep the dicts, preserve order."""
    ids = _int_ids(ids)                 # nothing here may raise past AnkiError
    if not ids:
        return []                       # no ids means no request at all
    out = []
    for batch in _chunks(ids, chunk):
        result = invoke(action, url, timeout=timeout, cards=batch) if action == "cardsInfo" \
            else invoke(action, url, timeout=timeout, notes=batch)
        if not isinstance(result, list):
            raise AnkiError(f"'{action}' did not return a list.", kind="protocol")
        # AnkiConnect returns an empty dict for an id that no longer exists; dropping those here
        # means no caller ever has to guard a missing `cardId`/`noteId`.
        out.extend(entry for entry in result if isinstance(entry, dict) and entry)
    return out


def cards_info(url, ids, chunk=250):
    """`due`, `type`, `queue`, `note` and `deckName` per card. Chunked: one 5,000-card request
    blocks Anki's GUI thread with no progress and no cancel."""
    return _info("cardsInfo", url, ids, chunk)


def notes_info(url, ids, chunk=250, timeout=30):
    """`modelName` and `fields` (`{name: {"value", "order"}}`) per note. Chunked like `cards_info`."""
    return _info("notesInfo", url, ids, chunk, timeout)


def gui_browse(url, note_id):
    """Anki's own browser on one note (`nid:<id>`; the Settings revamp's 🃏 *In Anki*, S8). Opens a window and changes
    no card or note (`READ_ACTIONS`); raises `AnkiError` when Anki can't be reached. The module's `browse` (順's
    sorted *Try it*) stays the module's."""
    return invoke("guiBrowse", url, timeout=5, query=f"nid:{int(note_id)}")
