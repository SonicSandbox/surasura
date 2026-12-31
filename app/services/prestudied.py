"""J-STORE (3.0.19; journey v3 SPEC §2, §3.3): pre-studied through the journey's door — its two routes and the reader
the door's `state` asks. Qt-free; nothing here before the journey's cut-over calls it (the door's registry,
`app/services/journey_door.py`, names these three; the door is off until then).

  door_route(body, app)            `episode/prestudied`: {id, on, why: "end" | "press", lang?, at?}
                                   -> {on, at, by, undo_id} (undo_id None: nothing changed)
  door_undo(body, app)             `episode/undo`: {undo_id} -> {done}
  door_seen(body, app)             `episode/seen`: {id, keys: [[Word, Reading], …], lang?} -> {seen, was_waiting}
  door_state(lang, since_ns, app)  the door's `state`, key "prestudied": {id: {"at", "by", "wait"?}}, every mark now

The library store owns the mark (`Store.set_prestudied`, `Store.prestudied_marks`): this file reads the page's body,
opens the store on the door's own handler thread (a handle of its own for each call: never the window's, never a
widget), keeps each write's Change for its Undo by id, and says a refusal in plain words. `app`: the door's
(`journey_door.App`; only its `language()` is read): a `lang` in the body is the page's own and wins over the window's
language now — an episode's id is its language's store's. The window hears of a press through the store's
`state_version` bump, which its rows already follow.

PRESTUDIED-MINE (3.0.20): with *Mine only episodes I've pre-studied* on, Connect mines only marked episodes — so a
write that marks one (a press, the end card, an Undo that puts a mark back) kicks Connect (`_kick`): it starts, or the
running one looks again within seconds, never at its 2-minute look. An un-mark kicks nothing (the episode waits at its
next try); the switch off, nothing either.

PRESTUDY-NEW (3.0.27): the words a marked episode's learner has gone through — the list the page showed him when he
marked it, then each word he steps onto — come through `episode/seen` (the store's `add_seen`, monotone: no stale rule,
no Undo); a word that was waiting for a look gets its top-up while the switch is on (`level.top_up_seen`, then the
kick). `door_state` adds each marked episode's words still waiting (`wait`), as the last Generate's draw wrote them.

`at` in the body (ms since 1970, the page's clock): when a press the page kept while Surasura was closed was made — the
store leaves an episode marked after it as it is, and the answer is `stale` (G4: a waiting press never erases newer
work). `door_state` answers every mark, not only those since the render (`since_ns` unread): an un-mark has no date, so
the page reads the whole set as the app's (an episode the render had marked and the set hasn't is un-marked).
"""
import itertools
import threading
import time
from collections import OrderedDict

LANGUAGES = ("ja", "zh")
UNDO_KEPT = 100                   # the last writes whose Undo the page can still ask for (a toast's, a press's)
BUSY_WAIT = 1.0                   # s: a store another writer holds is waited for this long, then "busy"
LATEST_MS = 4102444800000         # 2100-01-01 in ms: a press time past it is not one

_IDS = itertools.count(1)
_KEPT = OrderedDict()             # undo_id -> (language, Change), the newest last
_LOCK = threading.Lock()


class _Refused(Exception):
    """The door's `RouteError` shape (message, kind), until the door is in this build (J-DOOR)."""

    def __init__(self, message, kind="refused"):
        super().__init__(message)
        self.message, self.kind = message, kind


def _refuse(message, kind="refused"):
    try:
        from app.door import RouteError
    except ImportError:
        raise _Refused(message, kind) from None
    raise RouteError(message, kind)


def _language(body, app):
    lang = body.get("lang")
    if lang is None and app is not None:
        lang = app.language()
    if lang not in LANGUAGES:
        _refuse("Surasura couldn't tell which library that episode is in.")
    return lang


def _store(language):
    """The language's store, opened on this thread (None: no store ready — not built, JSON mode, read-only, busy)."""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    try:
        return library_store.open_store(language, get_data_path(language), get_user_files_path(language),
                                        role="window", busy_wait=BUSY_WAIT)
    except library_store.StoreBusy:
        return None


def _open(language):
    store = _store(language)
    if store is None:
        _refuse("Surasura's library isn't ready: try again in a moment.", "busy")
    return store


def _stamp(ms):
    """The page's ms since 1970 as the store's UTC stamp (`library_store._now`'s form), None when it isn't one (or
    isn't before 2100: Windows' clock functions stop at the year 3000)."""
    if isinstance(ms, bool) or not isinstance(ms, (int, float)) or not 0 < ms < LATEST_MS:
        return None
    secs, frac = divmod(int(ms * 1000), 10 ** 6)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(secs)) + ".%06dZ" % frac


def _keep(language, change):
    with _LOCK:
        undo_id = next(_IDS)
        _KEPT[undo_id] = (language, change)
        while len(_KEPT) > UNDO_KEPT:
            _KEPT.popitem(last=False)
    return undo_id


def _drop(undo_id):
    with _LOCK:
        _KEPT.pop(undo_id, None)


def _kick():
    """PRESTUDIED-MINE: Connect kicked when *Mine only episodes I've pre-studied* is on (`kick.kick`: started, or the
    running one woken; it lets the episodes parked for a mark go, `runner._woken`). Never the route's failure."""
    try:
        from app import settings_manager
        settings = settings_manager.load_settings()
        if settings_manager.prestudied_only(settings):
            from app.connect import kick
            kick.kick(settings)
    except Exception:
        import logging
        logging.getLogger(__name__).info("Connect wasn't woken after a pre-studied mark", exc_info=True)


def door_route(body, app=None):
    """`episode/prestudied`: the end card reached (`why` "end", `on` true) or a press on the episode's stone or R
    (`why` "press", on or off) -> {on, at, by, undo_id}: the episode's mark now, and the id its Undo asks with (None
    when nothing changed: an end card on an episode touched before, a press on one already so)."""
    from app import library_store
    from app.services import journey_door
    lang = _language(body, app)
    item, on, why = body.get("id"), body.get("on"), body.get("why")
    if (isinstance(item, bool) or not isinstance(item, int) or not 0 < item < 2 ** 63 or not isinstance(on, bool)
            or why not in ("end", "press") or (why == "end" and not on)):
        _refuse("Surasura couldn't read that mark.")
    pressed = body.get("at")
    pressed_at = _stamp(pressed)
    if pressed is not None and pressed_at is None:
        _refuse("Surasura couldn't read that mark.")
    store = _open(lang)
    try:
        if on and journey_door.late(pressed) and (store.item(item) or {}).get("prestudied_by") == "off":
            _refuse("That episode was un-marked since.", "stale")   # (an un-mark has no date: a late mark never undoes one)
        try:
            change = store.set_prestudied([item], on, why, pressed_at=pressed_at)
        except library_store.StoreBusy:
            _refuse("Surasura's library is busy: try again in a moment.", "busy")
        undo_id = _keep(lang, change) if change is not None else None     # (kept before anything else can fail)
        now = store.item(item)                                  # (an un-mark too: 'off', no date)
    finally:
        store.close()
    if now is None:
        _refuse("That episode isn't in your library any more.", "gone")
    at, by = now.get("prestudied_at"), now.get("prestudied_by")
    if change is None and pressed_at is not None and at is not None and at > pressed_at:
        _refuse("That episode was marked since.", "stale")
    if change is not None and at is not None:
        _kick()                                                 # PRESTUDIED-MINE: marked now — Connect looks
    return {"on": at is not None, "at": at, "by": by, "undo_id": undo_id}


def door_undo(body, app=None):
    """`episode/undo`: the write `undo_id` taken back — each episode's mark as it was, and how it was set — where it
    still holds what that write left (the store's value check) -> {done}: whether anything went back. The id is let
    go of once its Undo ran, or can never run (the library rebuilt since); a busy library keeps it for the next ask."""
    from app import library_store
    undo_id = body.get("undo_id")
    with _LOCK:
        kept = _KEPT.get(undo_id) if isinstance(undo_id, int) and not isinstance(undo_id, bool) else None
    if kept is None:
        _refuse("Surasura can't undo that any more.", "gone")
    lang, change = kept
    store = _open(lang)
    try:
        out = store.undo(change)
    except library_store.UndoRefused as e:
        _drop(undo_id)
        _refuse(f"Surasura can't undo that: {e}.", "gone")
    except library_store.StoreBusy:
        _refuse("Surasura's library is busy: try again in a moment.", "busy")
    finally:
        store.close()
    _drop(undo_id)
    done = bool(out is not None and out.status)
    if done and any(column == "prestudied_at" and new is not None for _i, column, _old, new in out.status):
        _kick()                                                 # PRESTUDIED-MINE: an Undo that marks it again
    return {"done": done}


SEEN_MOST = 1000        # keys a call: a mark's list in pieces of this many (≈30 KB, under the door's 64 KB); a step's ≤150


def door_seen(body, app=None):
    """`episode/seen` (PRESTUDY-NEW): the learner has gone through `keys` of episode `id` — the words the page showed
    him when he marked it, or the words he stepped onto (batched by the page's queue) -> {seen, was_waiting}: how
    many were read, and how many were waiting for a look. Those (and any still owed), while *Mine only episodes I've
    pre-studied* is on, get their top-up now (`level.top_up_seen`: an episode already mined; never one watched or out
    of the learning order) and Connect is kicked. Adding to the set is monotone, so a call the page sends twice (a queue retried after
    a closed app) changes nothing."""
    from app import library_store
    lang = _language(body, app)
    item, keys = body.get("id"), body.get("keys")
    if (isinstance(item, bool) or not isinstance(item, int) or not 0 < item < 2 ** 63 or not isinstance(keys, list)
            or len(keys) > SEEN_MOST or not all(isinstance(k, list) and len(k) == 2 and all(isinstance(p, str)
                                                                                         for p in k) for k in keys)):
        _refuse("Surasura couldn't read those words.")
    store = _open(lang)
    try:
        try:
            was = store.add_seen(item, [tuple(k) for k in keys])
        except library_store.StoreBusy:
            _refuse("Surasura's library is busy: try again in a moment.", "busy")
        _top_up(store, lang, item)
    finally:
        store.close()
    return {"seen": len(keys), "was_waiting": len(was)}


def _top_up(store, lang, item):
    """PRESTUDY-NEW: words that waited for a look, stepped onto (this step's and any still owed) — with the switch on,
    Connect's top-up of them and a kick (`_kick`). Never the route's failure: a ledger that can't be written now, or
    another open job of the episode, leaves them owed (the store's) for Connect's next look (`level.top_up_seen`).
    Nothing owed (nearly every step: a mark sends its whole list, and most steps land on words with no dot): one
    indexed read, no settings read, no ledger opened."""
    try:
        if not store.prestudy_owed([item]):
            return
        from app import settings_manager
        if not settings_manager.prestudied_only(settings_manager.load_settings()):
            return
        from app.connect import level
        queued = level.top_up_seen(store, None, lang, [item])     # its own ledger, opened only when something is owed
        if queued:
            _kick()
    except Exception:
        import logging
        logging.getLogger(__name__).info("Connect's top-up of the words stepped onto wasn't queued", exc_info=True)


def mine_new(language, item_id):
    """FIX-PRESTUDY (Sonic's 68 b): *⛏ Mine these N* on a pre-studied part's ⋯ — the words new since its mark, all at
    once, as if he had stepped onto each in the journey (`door_seen`'s own path: `add_seen`, then the top-up), and
    Connect kicked. An ask, so the *Mine only episodes I've pre-studied* switch doesn't gate it (as ⧗ *Mine now* isn't
    held). The lead's ruling (one entry, 12-19): on a mined part it is *Mine the new words* too (the window hides that
    entry while the stone is lit) — Connect's own press (`actions.top_up`) is asked after, so its job joins the one
    just queued (`Ledger.queue_level`: one job, the press's time and source). Called on a worker thread (the window's
    ⋯), never the GUI's. -> (the words sent, was a Connect job queued for them) — (0, False): none waits any more,
    and nothing is asked; raises `_Refused` /
    `RouteError` (kind "busy") while the library is busy."""
    from app import library_store
    if language not in LANGUAGES:
        _refuse("Surasura couldn't tell which library that episode is in.")
    store = _open(language)
    try:
        try:
            keys = (store.prestudy_waiting([int(item_id)]) or {}).get(int(item_id)) or []
            if not keys:
                return 0, False
            store.add_seen(int(item_id), keys)
        except library_store.StoreBusy:
            _refuse("Surasura's library is busy: try again in a moment.", "busy")
        try:
            from app.connect import level
            queued = level.top_up_seen(store, None, language, [int(item_id)])
        except Exception:
            import logging
            logging.getLogger(__name__).info("Connect's top-up of the new words wasn't queued", exc_info=True)
            queued = []
    finally:
        store.close()
    try:
        from app.connect import actions
        queued = actions.top_up(language, [int(item_id)]) or queued     # *Mine the new words*: an unmined part: []
    except Exception:
        import logging
        logging.getLogger(__name__).info("Mine the new words wasn't asked with Mine these N", exc_info=True)
    if queued:
        try:
            from app import settings_manager
            from app.connect import kick
            kick.kick(settings_manager.load_settings())
        except Exception:
            import logging
            logging.getLogger(__name__).info("Connect wasn't woken after Mine these N", exc_info=True)
    return len(keys), bool(queued)


def door_state(language, since_ns=None, app=None):
    """The door's `state` reader (its key "prestudied"): {id: {"at", "by"}} — every episode marked now (by "end" or
    "press"), whatever `since_ns`; None (nothing to say: the page keeps what it has) while the library isn't ready. A
    failure is the door's to leave out (its registry leaves a raising reader out of the answer)."""
    if language not in LANGUAGES:
        return None
    store = _store(language)
    if store is None:
        return None
    try:
        marks = store.prestudied_marks(by=True)
        waiting = store.prestudy_waiting() if marks else {}      # PRESTUDY-NEW: one read through the partial index
    finally:
        store.close()
    out = {i: {"at": at, "by": by} for i, (at, by) in marks.items()}
    for i, keys in waiting.items():
        if i in out:
            out[i]["wait"] = [list(k) for k in keys]
    return out
