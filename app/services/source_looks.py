"""The window's looks at its source folders (SRC W1b; the RUNBOOK §1b S4, S10 / D5, S14 / D6): when `sources.scan` runs,
on which thread, and what the window is told. Qt-free; the shell (`app/qt/shell.py`) calls it and paints the answers.

- **When** (SRC-9, `sources.due`): on the window's focus (at most once per `FOCUS_S`), on Refresh (always, a full
  look), on the window's tick (hourly) — never while the window is behind or minimized. The first look after start and
  every Refresh list everything (`full`, S4); the others list only the folders whose time moved.
- **A local folder is watched** (S10 / D5, `sources.local_or_network`): a `library_watch.TreeWatch` on it, whose
  reports ask for a look of that folder alone once it has been quiet past the scan's half-written wait
  (`sources.SETTLE_S` + `AGAIN_S`: a file younger than SETTLE_S is never taken; every later report pushes the look back,
  so a long download is one look at its end, never one per burst) — held while the window is behind, looked at when it
  comes back. A watch that ends (the drive went) asks for a look at once (the offline line).
  A network folder, or one whose watch can't start or ended, gets the cadence only (the watch is tried again at the
  next look that reaches it). One thread waits on every watch (blocked inside Windows: nothing while nothing happens).
- **One look at a time** (`sources.scan` never two at once): every look, add and stop runs on one worker thread of its
  own (`automation.Worker`) with its own store handle (the window's opener, `StoreOpener.handle`: one per thread);
  a look asked while one runs is folded into one more after it (a Refresh's full look kept), the rest dropped.
- **What the window is told** (`on_result(summary)`, on the worker): `{"sources": [{id, path, on, items, reachable}],
  "added", "waiting", "full", "moved"}` after each look, add and stop — `reachable` None until a look reached it this
  run; `moved`: the known files whose video or original the looks since the last summary recorded (`paired`,
  `attached`) — ▶'s looks are asked again only then (row 55 IK-1).
  `offline(sources)` is the offline line's list (SRC-3: nothing moved or marked, one quiet line).
- **Gone or away** (T6, Sonic 2026-10-24): a row the last look couldn't reach says `gone` — True when the folder is
  GONE (moved or deleted while the folder above it reads, `sources.reach`), False when it is AWAY (an unplugged drive,
  a share down, a parent unreadable) — and a gone one carries its card's data (`Store.source_detail`): `shows` (the
  titles it holds), `finished` (every episode Finished: *Stop reading it* first) and `found_in` (the folders being read
  that hold its episodes now). `gone(sources)` lists the *Needs you* card's folders; `offline(sources, gone=False)` the
  offline line's once the card is drawn (today's line, `gone=True`, still names both). The card's answers: *Find its
  new folder...* (`find_new_folder`: `Store.add_source` and its look — MV-1 / MV-2's one rule — then `Store.join_moved`:
  the old folder's episodes joined to the new place, never a second copy, also when it was read already; the answer
  says `stop`: give the window's writer `stop_reading` for the old folder, the toast's Undo), *Stop reading it* (the
  writer's `stop_reading`: `Store.stop_source`, one Undo, nothing on disk moves) and *Keep waiting* (the offline
  line's own dismissal). Each answer is followed by `listing()` (the card goes, or comes back after an Undo).
- **+ Add → A folder…** (`add`): `Store.add_source` then its first look — a later look's landing (D6: a show never
  shown waits in New arrivals; `first=True` is setup's own first scan only). A refused folder answers its reason
  (`NotASource.reason`). **Stop reading** (`stop`): `Store.stop_source` (its items stay), its watch closed.
- **Sort my library again** (`fresh`, K7; Fresh library 3.0.1, the spec §6.1): the watches let go (a folder inside the
  data folder then moves by rename, never by a copy: R4), `library_store.start_fresh` on the worker (the store's own
  locks and backup; known words always kept, Q3), *Change folders…*'s changes applied after its commit (P11), then
  every folder read again for sorting (`first=library_store.SORT`: New arrivals, quiet, for the sort screen), the
  window told three times — once the library is fresh (`then`), once the folders are read (`scanned`: the items taken
  in, the load screen's next step) and the looks' summary after. **Put back** (`put_back`): a Sorted-again backup
  through `library_store.put_back_library` (the watches let go first), then a full look of every folder.
- **Arrival rows name their folder** (`folders(item_ids)`): each item's origin record (`connect.library.pairing_of`)
  read back to its source folder's path.
- **What a look found to say** (alpha 4, Mattias's reports): each summary's source row carries `not_read`
  ([{path, why}]: a folder in it no look reads — a link to a folder that isn't there, a Windows shortcut, one Windows
  wouldn't open, a cloud folder not on this computer; a folder link is otherwise read, `sources._Look._link`),
  `kept_out` (how many new files a look left out because their bytes or video are an item's he removed: a copy in
  another folder) and `kept_out_ids` (those Removes' trash ids: *Bring back* is `Writer.restore(kept_out_ids)`) —
  from the look cache (`sources.notes`), so a quick look that lists nothing again keeps saying them.
  `look_at(root_id)`: one full look of that folder now (after a *Bring back*). Kantan-B2 (AUDIT A3): and `short`, how
  many loose texts its last look left out as too short (`sources.notes`; New arrivals says it).
- **A video's own subtitle track** (Michi-ST, `app/tracks.py`): after every look, the videos waiting for a subtitle
  (K5) are asked of Anki Miner on a worker of their own (`_ask_tracks`): one fill at a time, an ask meanwhile folded
  into one more after it; never on the looks' worker, so a long copy never holds a look or Refresh. The window closing
  cancels the copy under way. Michi-NS: then the ones still waiting are handed to hato (`no_subs.find`, once it takes
  them and you said yes), and the folders it wrote into are looked at again — on hato's own worker (`_ask_hato`,
  Minato-SM: a hato run waiting behind another's lock, up to 3 h, never holds the next fill), one run at a time, an ask
  meanwhile folded into one more after it; the window closing stops it.
- **Connect's video index follows the folders** (VIDEO-FOUND): ▶ reads that index as last saved, and only a Connect job
  that missed a video refreshed it. So whenever the window is told of a look (`_publish`), what it listed goes into the
  index on a worker of its own (`_ask_videos` → `connect.videos.Index.refresh`'s `seen`: no folder asked twice) — a
  cadence's look asks the other folders too (the paired videos', *Videos kept elsewhere*'s: one stat each), a watch's
  look only its own; `look_for_videos()` when *Videos kept elsewhere* changed. `on_videos()` (that worker) once the
  index changed: ▶'s looks ask again. Its worker may hang on a share that doesn't answer: no look waits for it.
- **Skipped folders** (K6): every summary carries `skipped` (`Store.skipped_folders`: Settings' list);
  `skippable(item_ids)` answers ⋯'s *Never read this folder* submenu (`Store.skip_choices`), `skip_refused(path)`
  Settings' *Skip a folder…* (`Store.skip_refused`, Q7); *Read again* (`read_again`) drops the skip
  (`Store.read_folder_again`) and looks at its source folder at once.
"""
import functools
import os
import threading
import time

from app import manga_pages, no_subs, settings_manager, sources, tracks
from app.services import window_idle
from app.services.automation import Worker


AGAIN_S = 1.0                   # a watch report's look: this long after the scan's half-written wait (SETTLE_S)


MEANT_S = 3600                                       # Kura-AB4: how long a book's word on a folder waits for its audio


def _audiobooks_read(store, folder, book=None):
    """Kura-AB4: what became of the audiobooks under `folder` once it was read -> {"joined": [item ids paired with
    `book`'s EPUB], "alone": [item ids with no book and no question open], "asks": [{item_id, key, book}: H-8's
    question open about `book` (its title) — a title alike, not sure], "elsewhere": [{item_id, book}: paired with
    another book of `book`'s very title: a copy], "other": [{item_id, book}: paired with another book still in the
    library, of another title — Kura-AB5: named, never said to be none]} — the window's words: *The audiobook joins
    「…」*; one already in alone, picked for the book (its pick, with Undo); the + Add's lead into the pairing
    (*「…」's audiobook? · Pair it*). One read; never a write."""
    from app import library_store as ls
    top = ls.path_key(os.path.normpath(folder)).rstrip("/") + "/"
    epub = ls.path_key(os.path.abspath(book["epub"])) if book and book.get("epub") else None
    from app import audiobooks

    def same_title(title):                               # a book of this very title (a copy), never another book
        return bool(book) and audiobooks.same_book_title(book.get("title"), title)      # (nor another volume)
    out = {"joined": [], "alone": [], "asks": [], "elsewhere": [], "other": []}   # joined: [{item_id, key}]
    for r in store.audiobooks():
        ab = r["audiobook"] or {}
        if not any(ls.path_key(os.path.abspath(f)).startswith(top) for f in ab.get("files") or ()):
            continue
        if book and book.get("file") and ls.path_key(os.path.abspath(book["file"])) not in {
                ls.path_key(os.path.abspath(f)) for f in ab.get("files") or ()}:
            continue                                     # Kura-AB5: the file picked — only the audiobook holding it
        paired, ask = ab.get("book"), ab.get("ask")
        if isinstance(paired, dict) and r.get("book_gone") and not (
                epub is not None and isinstance(paired.get("epub"), str) and
                ls.path_key(os.path.abspath(paired["epub"])) == epub):
            paired = None                                # Kura-AB5 (11-20 report): its book was removed — free
        if isinstance(paired, dict):
            if epub is not None and isinstance(paired.get("epub"), str) and \
                    ls.path_key(os.path.abspath(paired["epub"])) == epub:
                out["joined"].append({"item_id": r["item_id"], "key": paired.get("key")})
            elif epub is not None and same_title(paired.get("title")):   # (#419's diagnosis: paired with another
                out["elsewhere"].append({"item_id": r["item_id"], "book": paired.get("title") or "",   # copy of it)
                                         "how": paired.get("how")})
            elif epub is not None:
                out["other"].append({"item_id": r["item_id"], "book": paired.get("title") or ""})
        elif isinstance(ask, dict) and ask.get("key"):
            out["asks"].append({"item_id": r["item_id"], "key": ask["key"], "book": ask.get("title") or "",
                                "epub": ask.get("epub")})
        else:
            out["alone"].append(r["item_id"])
    return out


def _nothing(*_args):
    pass


def offline(rows, gone=True):
    """[(path, items)] of the sources being read that the last look couldn't reach (the offline line), in order.
    `gone=False` (T6): the AWAY ones only — a gone folder is *Needs you*'s card (`gone`)."""
    return [(r["path"], r.get("items") or 0) for r in rows or () if r.get("on", True) and r.get("reachable") is False
            and (gone or not r.get("gone"))]


def gone(rows):
    """T6: the summary's rows of the sources being read that are GONE (moved or deleted, `sources.reach`) — one
    *Needs you* card each: {id, path, items, shows, finished, found_in}."""
    return [r for r in rows or () if r.get("on", True) and r.get("reachable") is False and r.get("gone")]


def _make_watch(path, wake):
    from app import library_watch
    return library_watch.TreeWatch(path, wake=wake)


READ_FAILED = "read-failed"    # FINISHED-COPIES (Q6a, Sonic 12-17): a finished folder's read that failed: the
#                                 learner gets one plain line (`finished.finished_read_line`), the error goes to the log
FIND_NONE = "None of its episodes are in {folder}: that folder wasn't read."   # T6 option 2
FIND_LOOK_MAX = 20000           # files a Find's check looks at before it lets the look decide (a whole drive picked)


def _raise(error):
    raise error


def _holds_one(store, root_id, path):
    """T6 option 2 (alpha 4): does `path` hold one of the gone folder's originals — a file of one's name or of one's
    size (a moved file keeps both; a renamed one its size)? -> True at the first, or when FIND_LOOK_MAX files were
    looked at with no answer (the look and the join decide then). Names and sizes from the listing: nothing opened."""
    names, sizes = set(), set()
    for o in store.origins().values():
        if o.root == root_id and o.origin:
            names.add(os.path.basename(o.origin).casefold())
            if o.size:
                sizes.add(o.size)
    if not names:
        return True                                   # nothing known of it: the look and the join decide
    seen = 0
    try:
        for where, _dirs, files in os.walk(path, onerror=_raise):
            for name in files:
                seen += 1
                if name.casefold() in names:
                    return True
                try:
                    if os.path.getsize(os.path.join(where, name)) in sizes:
                        return True
                except OSError:
                    pass
                if seen >= FIND_LOOK_MAX:
                    return True
    except OSError:
        return True
    return False


def _where(root, origin):
    """K7: an original's place -> {"root", "folder", "rel"} (`folders(detail=True)`), or None without its source."""
    if not root:
        return None
    folder = os.path.dirname(origin) if isinstance(origin, str) and origin else root
    try:
        rel = os.path.relpath(folder, root)
    except ValueError:                                  # another drive than its source's (never, but never a crash)
        rel = ""
    rel = "" if rel in (".", "", "..") or rel.startswith(".." + os.sep) else rel.replace(os.sep, "/")
    return {"root": root, "folder": folder, "rel": rel}


def _reads(press):
    """(The worker.) SUBS-ASK-2: a press that reads folders holds what they may settle (`reading`) from its start to the
    summary it tells — or, when it tells none (no store, a failure), to its end, said as a look's that couldn't run."""
    @functools.wraps(press)
    def run(self, *args, **kw):
        self._alive()
        try:
            return press(self, *args, **kw)
        finally:
            with self._lock:
                untold, self._since = self._since is not None, None
            if untold:
                self.on_ended(False, None)
    return run


class SourceLooks:
    """`opener`: the window's store opener (its writer's); `rules()`: the placing rules a later look's arrivals obey
    (settings.json's `placing_rules`, read at each look); `on_result(summary)` / `on_progress(path, found, shows)`:
    the window's (any thread). `clock`, `watch(path, wake)`, `kind(path)`, `quiet` (seconds a watched folder stays quiet
    before its look): a test's."""

    def __init__(self, opener, language="ja", rules=None, on_result=None, on_progress=None, clock=time.monotonic,
                 watch=_make_watch, kind=sources.local_or_network, quiet=None):
        self.opener = opener
        self.language = language
        self._rules = rules
        self.on_result = on_result or _nothing
        self.on_progress = on_progress or _nothing
        self.on_videos = _nothing                     # VIDEO-FOUND: the video index changed (its worker): `on_videos()`
        self.on_ended = _nothing                      # round 8 row 45: `on_ended(told, why)` after every look (any
        #                                               thread): `told` False — no summary came (no store, a failure)
        self._clock = clock
        self._make_watch = watch
        self._kind = kind
        self._quiet = sources.SETTLE_S + AGAIN_S if quiet is None else quiet   # a watch's look, after its last report
        self._worker = Worker(f"window-sources-{language}", tier=window_idle.T2)
        self._tracks = Worker(f"window-tracks-{language}", tier=window_idle.T2)   # Michi-ST: the waiting videos' tracks (`_ask_tracks`)
        self._tracking = False                        # a fill queued or running
        self._tracks_again = False                    # asked meanwhile: one more after it
        self._hato = Worker(f"window-hato-{language}", tier=window_idle.T2)       # Minato-SM: hato's runs (`_ask_hato`), never the tracks'
        # Kura-NA: the asks that read the store alone (`skippable`, `skip_refused`, `folders`) — never in line behind a
        # look, which may hang on a share that doesn't answer (its own store handle: one per thread)
        self._asks = Worker(f"window-sources-asks-{language}", tier=window_idle.T2)
        self._videos = Worker(f"window-videos-{language}", tier=window_idle.T2)   # VIDEO-FOUND: the video index
        self._read_folders = {}                       # ... what the looks listed since it took them (`sources.scan`'s)
        self._videos_rest = False                     # ... the folders no look reads are owed a stat too
        self._videos_asked = False                    # ... a refresh is queued
        self._finding = False                         # a hato run queued or running
        self._find_again = False                      # asked meanwhile: one more after it
        self._find_later = False                      # SUBS-ASK: a run is owed: a fill's end hands over, or one that
        #                                               couldn't be (another library's, an Undo's stop: the next tick's)
        self._owed = False                            # SUBS-ASK: a scan took videos in (or may have): a fill is owed
        # SUBS-ASK-2, what `reading` answers from: written by the worker, read by the window — each under the lock
        self._adds = 0                                # + Adds waiting for the worker
        self._since = None                            # the last sign of life of the read under way (None: none is,
        #                                               or the window was told of its end)
        self._told = True                             # the look running (`_running`) told the window all it will
        self._looked = set()                          # root ids a look ended for this run, whatever came of it (the
        #                                               worker's alone, as `_reachable`: no lock)
        self._lock = threading.Lock()
        self._closing = threading.Event()             # the window closes: a look under way stops between files
        self._last = None                             # when the cadence's last look began (`sources.due`'s `last`)
        self._first = True                            # the first look after start lists everything (S4)
        self._running = False                         # a look queued or running (never two at once)
        self._again = None                            # asked meanwhile: (full, roots or None) — one more after it
        self._shown = True                            # the window in front (watch reports wait while it isn't)
        self._dirty = set()                           # roots a watch reported while the window was behind
        self._again_at = {}                           # root -> when its reports' look is due (B1 / S7: quiet, settled)
        self._stopping = set()                        # roots *Stop reading* was pressed on (a running look lets go: S6)
        self._halt_adds = set()                       # FINISHED-VIDEOS: folders whose first look *Stop adding* stops
        self._finds_held = threading.Event()          # FINISHED-VIDEOS E8: hato's run under way stops (an Undo)
        self._meant = {}                              # Kura-AB4: root -> (the book its folder's audiobook is, since):
                                                      # kept until a look finds an audiobook there (`MEANT_S` at most)
        self._watches = {}                            # root id -> TreeWatch (local folders being read)
        self._wake = threading.Event()                # every watch's reports wake the one watch thread
        self._watcher = None
        self._reachable = {}                          # root id -> the last look's answer (this run)
        self._gone = {}                               # T6: root id -> the last look found it GONE (not away)
        self._moved = 0                               # row 55 IK-1: files a look moved, since the last summary
        self._books_paired = 0                        # NEEDS-LATE: audiobooks a look laid beside their book, the same
        self._reset_told = False                      # a fresh library a kill left unfinished: said once a run (LF-11)
        self.looks = 0                                # looks run (tests)
        no_subs.open_round(language)                  # SUBS-ASK: what an earlier run didn't finish is looked for

    # --- the window's side (its thread; each returns at once) ---------------------------------------------------- #
    def asked(self, focused=False, refreshed=False, shown=True, now=None):
        """The window came to the front (`focused`), Refresh (`refreshed`) or its tick (neither): a look when
        `sources.due` says so; a look of the folders a watch reported while it was behind, on its focus. -> True when a
        look was queued."""
        now = self._clock() if now is None else now
        with self._lock:
            hung = self._hung()
        if hung:                                     # SUBS-ASK-2: nothing waits for its end: a press, a card
            self.on_ended(False, "a folder doesn't answer")
        if no_subs.overdue(self.language):            # SUBS-ASK: a finder stuck is never waited for (on the asks'
            self._asks.put(self._settle, True)        # ... worker: the stuck one may hold any other)
        elif self._find_later:
            self._ask_hato()
        with self._lock:
            if self._closing.is_set():
                return False
            self._shown = bool(shown)
            if not sources.due(now, focused, refreshed, self._last, shown):
                if focused and shown and self._dirty:
                    roots, self._dirty = set(self._dirty), set()
                    return self._queue(False, roots)
                return False
            if self._running and not refreshed:
                return False                          # one at a time: the cadence's look is the one running
            self._last = now
            full = bool(refreshed) or self._first
            self._first = False
            self._dirty.clear()
            return self._queue(full, None)

    def look_at(self, root_id, language=None, full=True):
        """Alpha 4 (Mado's ask, *Bring back*): one full look (`full` False: a quick one) of that folder now — folded
        into the one after the running look, as any look asked meanwhile. -> True when it will run (now, or after the running one)."""
        if language is not None and language != self.language:
            return False
        with self._lock:
            if self._closing.is_set():
                return False
            return self._queue(bool(full), {root_id}) or self._again is not None

    def look_for_videos(self):
        """VIDEO-FOUND: every folder Connect looks in for videos asked now (*Videos kept elsewhere* changed, an asked
        line's folder picked), on the index's worker; `on_videos` tells when it changed. -> False once closed."""
        with self._lock:
            self._videos_rest = True
        return self._ask_videos()

    def when_videos_looked(self, then):
        """VIDEO-FOUND: `then()` on the index's worker once what was asked of it so far is done. -> False once closed."""
        return self._videos.put(then) if not self._closing.is_set() else False

    def set_shown(self, shown):
        """The window went behind / was minimized (False) or came back (True): watch reports wait while it is behind."""
        with self._lock:
            self._shown = bool(shown)

    def add(self, path, then=None, first=False, book=None, placement=None):
        """*Read it where it is*: `then({"path", "root", "refused", "result", "audiobooks"})` on the worker. `book`
        (Kura-AB4: {epub, title}): `path` is that book's audiobook, the learner said (the book's *A folder on your
        computer…*) — the look pairs the one it finds there at its take-in (`sources.scan`'s `book`). `audiobooks`
        (`_audiobooks_read`): what became of the folder's audiobooks, for the window's words. `placement`
        (FINISHED-VIDEOS: `library_store.FINISHED_PLACEMENT`, Finished's *Add what you finished before…*): written with
        the root (`Store.add_source`), so every item its looks take in lands in Finished. -> False once closed."""
        if self._closing.is_set():
            return False
        with self._lock:
            self._adds += 1
        asked = self._worker.put(self._add, path, then or _nothing, first, book, placement)
        if not asked:
            with self._lock:
                self._adds -= 1
        return asked

    def stop_adding(self, path, on=True):
        """FINISHED-VIDEOS: Finished's *Stop adding* while a folder's first look (`add(placement=...)`) runs: the look
        stops between files, and its answer says `stopped` (the window takes the read back whole, its change's Undo).
        Asked before the look began: it takes nothing in. `on=False` (the window, once the answer landed): let go, so a
        press after the look ended never stops the folder's next read. Any thread."""
        with self._lock:
            (self._halt_adds.add if on else self._halt_adds.discard)(os.path.normpath(path))

    def hold_finds(self):
        """FINISHED-VIDEOS E8 (an Undo of a finished folder's read): hato's run under way stops (its next run, asked by
        the next fill, lists what still waits — never the items the Undo took out). Any thread."""
        self._finds_held.set()

    def find_new_folder(self, root_id, path, then=None, language=None):
        """T6, a gone folder's *Find its new folder...*: `then({"old", "path", "root", "refused", "result", "state",
        "joined", "stop", "language"})` on the worker — `path` read (`Store.add_source`, as + Add's *A folder...*; the
        same folder again is its row) and looked at in full, then, the old folder still GONE, its episodes found there
        joined (`Store.join_moved`; never a second copy) — `joined`: how many it held before and holds no more (its
        own look's joins too) — and, when one joined, `stop` True: the window gives its writer
        `stop_reading(root_id)` (the toast's Undo); none joined (the wrong folder picked) stops nothing. The old folder back, or only away (`state`), joins and stops
        nothing; so does a look that couldn't run now (`later`: the folder is read from now on, and the next look
        joins what it attaches — D5 — while the card stays). T6 option 2 (alpha 4): a folder not read yet that holds no
        file of the gone folder's names or sizes is refused before anything is read (`refused`: FIND_NONE); one that
        did but whose look joined none is stopped again (`dropped` True: its first look's arrivals stay in New
        arrivals, to place or remove). A refused folder answers its reason (`refused`), nothing
        written; a failure after the folder was added answers `failed` (the folder is read; nothing joined or
        stopped). `language`: as `stop`'s. -> False once closed."""
        if self._closing.is_set() or (language is not None and language != self.language):
            return False
        return self._worker.put(self._find, root_id, path, then or _nothing)

    def stop(self, root_id, then=None, language=None):
        """*Stop reading*: `then({"root", "stopped"})` on the worker. `language`: the language the root was listed in
        — another's (ids repeat across stores) is refused (B2)."""
        if self._closing.is_set() or (language is not None and language != self.language):
            return False
        with self._lock:
            self._stopping.add(root_id)               # a look reading it now stops between files (S6)
        return self._worker.put(self._stop, root_id, then or _nothing)

    def let_go(self, root_id, on=True, language=None):
        """Settings' *Stop reading* through the window's writer (alpha 4: journalled, with Undo — `Writer.stop_reading`
        does the store's half): `on` — a look reading the folder now stops between files and no look reads it until
        `let_go(root_id, False)` (its stop undone, or refused: it is read again from the next look). Nothing written
        here. `language`: as `stop`'s. -> False when refused (closed, another language)."""
        if self._closing.is_set() or (language is not None and language != self.language):
            return False
        with self._lock:
            if on:
                self._stopping.add(root_id)
            else:
                self._stopping.discard(root_id)
        return True

    def fresh(self, then=None, folders=None, progress=None, stop=None, scanned=None):
        """*Sort my library again* (K7; Fresh library 3.0.1): `then({"done", "refused", "failed", "backup", "known",
        "language", "folders"})` on the worker once the reset answered; `folders` ({"add": [path], "stop": [root id],
        "skip": [path]}, *Change folders…*'s) applied after its commit and before the re-read (P11: the backup's copy
        holds the folder list as it was; the answer's `folders`: what each change did). Then every folder being read
        is read again for sorting (`first=library_store.SORT`): `progress(found, shows)` all folders' so far, `stop()`
        asked between files (what came in is kept), and — the reset done — `scanned({"ids", "found", "shows",
        "stopped", "language"})` after it; then the summary. -> False once closed."""
        if self._closing.is_set():
            return False
        return self._worker.put(self._fresh, then or _nothing, folders, progress, stop, scanned)

    def put_back(self, folder, then=None):
        """*Put back…* a Sorted-again backup (`folder`; *Put it back* for one a kill stopped part way too):
        `then({"done", "refused", "failed", "backup", "put_back", "language"})` on the worker once
        `library_store.put_back_library` answered (`backup`: the library it replaced, set aside in a backup of its
        own); then a full look of every folder (never `first`: what is new since lands as any look's), then the
        summary. -> False once closed."""
        if self._closing.is_set():
            return False
        return self._worker.put(self._put_back, folder, then or _nothing)

    def fresh_counts(self, then):
        """What the fresh library's sheet names (`library_store.fresh_counts`), read on the worker: `then(counts)`, or
        `then(None)` when the store can't be read. -> False once closed."""
        if self._closing.is_set():
            return False
        return self._worker.put(self._fresh_counts, then)

    def busy(self):
        """A look is queued or running (Settings says *Stop reading* waits for the file it is on)."""
        with self._lock:
            return self._running

    def reading(self):
        """SUBS-ASK-2: may a folder's look still settle what *Needs you* would ask (a copy put back, a video found, an
        audiobook's book)? One is under way or waits its turn, and the window isn't told of its end yet; never one that
        hangs."""
        with self._lock:
            return not self._hung() and (self._since is not None or self._adds > 0 or self._again is not None or
                                         self._running and not self._told)

    def _hung(self):
        """(Under the lock.) The read under way gave no sign of life (a folder begun, a file passed) for `STUCK_S`."""
        return self._since is not None and self._clock() - self._since > no_subs.STUCK_S

    def _alive(self):
        with self._lock:
            self._since = self._clock()

    def listing(self):
        """The sources as they stand, to `on_result` (Settings' row as it opens): one read on the worker."""
        return self._worker.put(self._publish, None, {}) if not self._closing.is_set() else False

    def folders(self, item_ids, then, detail=False):
        """`then({item_id: source folder path or None})` on the worker (the arrival rows' folder names). K7 (alpha 4,
        Mattias's note 7: parts of one title in several folders looked the same in New arrivals): `detail=True` ->
        `{item_id: {"root": the source folder, "folder": the folder its original is in, "rel": that folder under the
        source, '/'-joined ('' at its top)} or None}` — the window tells two arrivals of one title apart by `rel`."""
        ids = list(item_ids)
        return self._asks.put(self._folders, ids, then, detail) if ids and not self._closing.is_set() else False

    def removed(self, then, language=None):
        """K2, the window's Removed list: `then([{"trash_ids", "title", "removed_at", "days_left", "count",
        "can_return", "roots"}])` on the worker, newest first (`Store.removed`), or `then(None)` when the store can't be
        read. Put back is the writer's `restore(trash_ids)` (its Undo sends them back). `language`: as `stop`'s."""
        if self._closing.is_set() or (language is not None and language != self.language):
            return False
        return self._worker.put(self._removed, None, then)

    def removed_under(self, root_id, then, language=None):
        """Settings' *Bring back N removed* on a folder's line (Mattias's note 6): `then([trash_id])` — the Removed
        list's files whose original lies in that folder (`Store.removed_under`), or `then(None)`; `len()` is the N, the
        writer's `restore(ids)` brings them back (one Undo), the folder's next look reads them again."""
        if self._closing.is_set() or (language is not None and language != self.language):
            return False
        return self._worker.put(self._removed, root_id, then)

    def skippable(self, item_ids, then, own=False):
        """`then([folder path])` on the worker: ⋯'s *Never read this folder* choices for these items, deepest first (K6;
        [] for items that came from no folder being read). `own`: only folders holding no other item's original (the
        sort screen's *Ignore*, `Store.skip_choices`)."""
        ids = list(item_ids)
        return self._asks.put(self._skippable, ids, then, own) if ids and not self._closing.is_set() else False

    def under(self, path, then):
        """Kura-NA: `then([item id])` on the asks worker — the items a skip of the folder `path` takes
        (`Store.items_under`: its files' and hato's from there), or `then(None)` when the store can't be read: New
        arrivals' rows leave at the skip's press. -> False once closed."""
        if self._closing.is_set():
            return False
        return self._asks.put(self._under, path, then)

    def skip_refused(self, path, then, language=None):
        """Settings' *Skip a folder…* (Q7): `then(why or None)` on the worker — the store's own rule
        (`Store.skip_refused`: a folder being read itself, one inside none, one holding one, one skipped already), asked
        before the writer is (which asks it again). `language`: as `read_again`'s. -> False once closed."""
        if self._closing.is_set() or (language is not None and language != self.language):
            return False
        return self._asks.put(self._skip_refused, path, then)

    def read_again(self, folder_id, then=None, language=None):
        """Settings' *Read again* (K6): `then({"folder", "read", "language"})` on the worker, then a look of the source
        holding it. `language`: the language it was listed in — another's (ids repeat across stores) is refused."""
        if self._closing.is_set() or (language is not None and language != self.language):
            return False
        return self._worker.put(self._read_again, folder_id, then or _nothing)

    def close(self):
        """The window closes (or another language opens): the look under way stops between files, every watch closes,
        the worker's store handle closes after what was queued — and nothing it still finds is told (B2: a language
        left never paints over the one open)."""
        self._closing.set()
        self.on_result = self.on_progress = self.on_ended = self.on_videos = _nothing
        no_subs.drop_round(self.language)
        with self._lock:
            watches, self._watches = list(self._watches.values()), {}
        self._wake.set()
        self._worker.put(self._let_go, watches)
        self._worker.close()
        self._tracks.put(self._let_go)
        self._tracks.close()
        self._hato.put(self._let_go)
        self._hato.close()
        self._asks.put(self._let_go)
        self._asks.close()
        self._videos.put(self._let_go)
        self._videos.close()

    def idle(self, timeout=None):
        """(Tests.) Everything queued has run (a look's track fill too: queued by the look, so waited for after it; and
        hato's run, queued by the fill)."""
        return (self._worker.idle(timeout) and self._tracks.idle(timeout) and self._hato.idle(timeout)
                and self._asks.idle(timeout) and self._videos.idle(timeout))

    # --- the worker -------------------------------------------------------------------------------------------- #
    def _queue(self, full, roots):
        """(Under the lock.) A look onto the worker, or folded into the one after the running one."""
        if self._running:
            held = self._again
            if held is None:
                self._again = (full, None if roots is None else set(roots))
            else:
                was_full, was = held
                self._again = (was_full or full, None if was is None or roots is None else was | set(roots))
            return False
        self._running, self._told = True, False
        if not self._worker.put(self._look, full, roots):
            self._running = False
            return False
        return True

    def _store(self):
        """(The worker.) This worker's store handle, or None (`_why_closed` says why). P-1: a store only busy this
        moment — another connection opening, closing or committing — is asked again until `BUSY_AT_OPEN` has passed,
        here on the looks' worker (never the window's thread): the opener's own retry of a busy look (`check()` hands
        it to its worker) is waited for and its answer read, never the mode it cached before — so a busy moment is
        never read as no library."""
        from app import library_store as ls
        deadline = time.monotonic() + ls.BUSY_AT_OPEN
        h = self.opener.handle()
        while h is None and not self._closing.is_set():
            check, wait = getattr(self.opener, "check", None), getattr(self.opener, "wait", None)
            if check is not None:
                check()
            if wait is not None:
                wait(max(0.0, deadline - time.monotonic()))
            h = self.opener.handle()
            if h is not None or self._why_closed() != "busy" or time.monotonic() >= deadline:
                break
            time.sleep(0.02)                          # "store", but busy at this thread's own open: again
        return h

    def _why_closed(self):
        """Why `_store()` gave no handle: "no-library" only for a library with no 3.0 store (+ Add copies the folder in,
        as 2.x did: S3); a read-only store's own reason (damaged, newer); else "busy" — said, never the copy-in."""
        settling = getattr(self.opener, "settling", None)
        if settling is not None and settling():
            return "busy"                             # its mode is the one cached before a busy look: no answer
        mode, reason = getattr(self.opener, "mode", None), getattr(self.opener, "reason", None)
        if mode == "json" and reason not in (None, "not checked"):
            return "no-library"
        if mode == "read-only" and reason:
            return reason
        return "busy"

    def _look(self, full, roots):
        """(The worker.) Each source being read (`roots`: those alone) looked at once, then the window told — its
        summary, and whatever happened, that the look ended (`on_ended`: a press waiting on it ends with it)."""
        told, why, asked = False, None, False
        try:
            store = self._store()
            if store is None:
                why = "the library isn't open"
                return
            self.looks += 1
            rows = store.sources(counts=False)        # the roots alone: the counts are `_publish`'s (H9)
            totals = {"added": 0, "waiting": 0, "full": full}
            for row in rows:
                if self._closing.is_set():
                    break
                if (roots is not None and row["id"] not in roots) or row["id"] in self._stopping:
                    continue
                result = self._scan(store, row, full=full)
                if result is not None:
                    totals["added"] += result.get("added", 0)
                    totals["waiting"] += result.get("waiting", 0)
            self._follow_watches(rows)
            if roots is None:                         # VIDEO-FOUND: the cadence's look: the other folders' turn too
                with self._lock:
                    self._videos_rest = True
            if not self._reset_told:                  # LF-11: a reset a kill left half done, named once a run
                self._reset_told = True
                from app import library_store as ls
                totals["unfinished_reset"] = ls.unfinished_reset(store.user_files_dir, told=True)
            with self._lock:
                self._told = True                     # (first: the window asks `reading` as it is told)
            told = self._publish(store, totals)
            asked = True
            self._ask_tracks()
        except Exception as e:                        # a look that failed waits for the next: never the window's fault
            print(f"Sources: the look stopped: {e!r}")
            why = str(e) or type(e).__name__
        finally:
            with self._lock:
                self._told, self._since = True, None
            if not self._closing.is_set():
                try:
                    self.on_ended(told, why)
                except Exception as e:
                    print(f"Sources: the look's end wasn't told: {e!r}")
            with self._lock:
                self._running = False
                again, self._again = self._again, None
                if again is not None and not self._closing.is_set():
                    self._queue(*again)
                if not asked:
                    self._owed = False                # (no fill comes of this look: what waits is asked about)
            if not asked:
                self._settle_soon()

    def _settle_soon(self):
        if not self._closing.is_set():
            self._asks.put(self._settle)

    def _settle(self, stuck=False):
        """SUBS-ASK: the finders' round ended (`no_subs.settle`) when nothing is left of it — no look, no fill, no hato
        run queued or running, no scan whose fill is owed: from then *Needs you* asks for what is still missing.
        `stuck`: ended whatever still runs. The videos are listed before the check: one taken in after is a later
        round's."""
        try:
            store = None if self._closing.is_set() or not stuck and self._finders_left() else self._store()
            if store is None:
                return
            number = None if stuck else no_subs.round_number(self.language)
            rels = [rel for _i, rel, _r in store.waiting_tracks()]
            if self._closing.is_set() or not stuck and self._finders_left():
                return
            no_subs.settle(store, self.language, rels, number, stuck)
        except Exception as e:                        # the next round's end, or `overdue`, says it
            print(f"Sources: the look for subtitles wasn't ended: {e!r}")

    def _finders_left(self):
        with self._lock:
            return self._owed or self._running or self._tracking or self._finding or self._find_later

    def looked_for_again(self):
        """SUBS-ASK: the yes to hato was just given: the waiting videos say they are looked for at once, and nothing asks
        about them until this round ends."""
        def again():
            store = self._store()
            if store is not None:
                no_subs.look_again(store, self.language)
        return self._asks.put(again) if not self._closing.is_set() else False

    def _ask_videos(self):
        """VIDEO-FOUND: the video index refreshed on its own worker, one at a time: asks before it starts are one."""
        with self._lock:
            if self._closing.is_set():
                return False
            if self._videos_asked:
                return True
            self._videos_asked = True
        return self._videos.put(self._index_videos)

    def _index_videos(self):
        """(The index's worker.) `Index.refresh` with what the looks read; a folder that didn't answer them isn't asked
        again. A failure is the next look's to make good."""
        with self._lock:
            self._videos_asked = False
        try:
            store = None if self._closing.is_set() else self._store()
            if store is None:
                return                                # (what the looks read is kept for the next ask)
            with self._lock:
                read, self._read_folders = self._read_folders, {}
                rest, self._videos_rest = self._videos_rest, False
            from app.connect import videos
            shallow, deep, folders = videos.places(store, settings_manager.load_settings())
            away = [r["path"] for r in store.sources(counts=False) if self._reachable.get(r["id"]) is False]
            if videos.Index(self.language).refresh(shallow, deep, sources=folders, seen=read, rest=rest, away=away,
                                                   step=window_idle.pacer()):
                self.on_videos()
        except Exception as e:                        # never the window's fault: the next look asks again
            print(f"Sources: Connect's video index waits for the next look: {e!r}")

    def _ask_tracks(self):
        """Michi-ST: the waiting videos' subtitle tracks filled (`tracks.fill`) on their own worker, one fill at a time."""
        with self._lock:
            if self._closing.is_set():
                return
            if self._tracking:
                self._tracks_again = True
                return
            self._tracking = True
            self._owed = False
        if not self._tracks.put(self._fill_tracks):
            with self._lock:
                self._tracking = False

    def _fill_tracks(self):
        """(The tracks' worker.) One fill with this thread's own store handle; whatever happens, the next look asks
        again. A fill that went through asks hato after it (`_ask_hato`)."""
        hato = False
        try:
            if self._closing.is_set():                # closed meanwhile: no handle opened after its let-go
                return
            store = self._store()
            if store is not None and not self._closing.is_set():
                away = {root for root, reached in dict(self._reachable).items() if reached is False}
                settings = settings_manager.load_settings()
                got = tracks.fill(store, self.language, settings, stop=self._closing.is_set, away=away)
                if got.get("filled") or got.get("failed"):
                    print(f"Sources: subtitle tracks inside videos: {got}")
                # Michi-NS: the rows' subtitle notes kept true (a row that waits no more, a video changed since);
                # then hato, for those still waiting, on its own worker (below)
                no_subs.tidy(store, self.language, away=away)
                hato = True
        except Exception as e:                        # never the window's fault: the next look asks again
            print(f"Sources: the videos' subtitle tracks wait for the next look: {e!r}")
        finally:
            with self._lock:
                self._tracking = False
                again, self._tracks_again = self._tracks_again, False
                self._owed = self._owed or again      # SUBS-ASK: no moment between a finder's end and the next one's
                self._find_later = self._find_later or hato       # ... start looks like the round's end
            if again:
                self._ask_tracks()
            if hato:
                self._ask_hato()                      # (after the flag: a fill asked meanwhile holds hato back)
            elif not again:
                self._settle_soon()                   # SUBS-ASK: a fill that failed: hato isn't asked, nothing waits

    def _ask_hato(self):
        """Minato-SM: hato's run for the videos still waiting (`no_subs.find`) on a worker of its own, one at a time —
        a run can sit behind another hato run's lock for hours (`--wait`), and never holds the next track fill or look
        meanwhile; an ask meanwhile is folded into one more after it. A run starts only while no fill is queued or
        running (that fill's end asks again): hato's list is fixed at its start, so it never holds a video whose own
        track a fill is about to copy out."""
        with self._lock:
            if self._closing.is_set():
                return
            self._find_later = False
            if self._finding:
                self._find_again = True
                return
            self._finding = True
        if not self._hato.put(self._find_subs):
            with self._lock:
                self._finding = False

    def _find_subs(self):
        """(hato's worker.) hato asked for the videos still waiting — only once it takes a list and you said yes;
        what it wrote beside their videos is taken in by those folders' next look (K5). Whatever happens, the next fill
        asks again."""
        try:
            store = None if self._fill_first() else self._store()
            if store is not None and not self._fill_first():  # looked at again after the open (it may wait)
                away = {root for root, reached in dict(self._reachable).items() if reached is False}
                settings = settings_manager.load_settings()
                self._finds_held.clear()          # (FINISHED-VIDEOS E8: a hold stops the run under way, not this one)
                found = no_subs.find(store, self.language, settings, away=away,
                                     stop=lambda: self._closing.is_set() or self._finds_held.is_set())
                # SUBS-ASK: another library's run, or an Undo's stop: asked again at the window's next tick
                self._find_later = bool(found.get("busy")) or self._finds_held.is_set()
                if found.get("asked") or found.get("failed"):
                    print(f"Sources: hato looked for subtitles: { {k: v for k, v in found.items() if k != 'roots'} }")
                for root in (found.get("roots") or {}) if not self._closing.is_set() else ():
                    self.look_at(root)
        except Exception as e:                        # never the window's fault: the next fill asks again
            print(f"Sources: hato's look for subtitles waits for the next look: {e!r}")
        finally:
            with self._lock:
                self._finding = False
                again, self._find_again = self._find_again, False
                self._find_later = self._find_later or again
            if again:
                self._ask_hato()
            else:
                self._settle()                        # SUBS-ASK: the round's end, unless a folder's look comes of it

    def _fill_first(self):
        """(hato's worker.) A fill is queued or running (its end asks hato again), or the window closes."""
        with self._lock:
            return self._tracking or self._closing.is_set()

    def _scan(self, store, row, full=False, first=False, progress=None, stop=None, book=None):
        path = row["path"]
        self._alive()
        with self._lock:
            self._owed = True                         # SUBS-ASK: first, so the round opened next can't end under it
        if not self._closing.is_set():
            no_subs.open_round(self.language)         # ... before the first video is taken in
        with self._lock:
            kept = self._meant.get(row["id"])
            if kept is not None and self._clock() - kept[1] > MEANT_S:
                self._meant.pop(row["id"], None)          # (never a later audiobook's, an hour on)
                kept = None
        book = book or (kept[0] if kept is not None else None)

        def halt():                                       # (asked between files: a sign of life too)
            self._alive()
            return self._closing.is_set() or row["id"] in self._stopping or (stop is not None and bool(stop()))
        read = {}
        try:
            result = sources.scan(store, self.language, row["id"], first=first, full=full, rules=self._rules_now(),
                                  progress=progress, stop=halt, book=book, folders=read)
        except Exception as e:                        # one folder's fault never stops the others
            print(f"Sources: {path} wasn't looked at: {e!r}")
            return None
        finally:
            self._looked.add(row["id"])
            with self._lock:
                self._read_folders.update(read)       # VIDEO-FOUND: the video index's (`_publish` hands them on)
        if book is not None and not result.get("busy") and not result.get("stopped") and result.get("reachable"):
            said = _audiobooks_read(store, book["folder"], book)
            if any(said.values()):                        # an audiobook there now: the book's word is spent
                with self._lock:
                    self._meant.pop(row["id"], None)
        if not result.get("busy"):
            self._reachable[row["id"]] = bool(result.get("reachable"))
            self._gone[row["id"]] = not result.get("reachable") and bool(result.get("gone"))
            self._moved += sum(result.get(k) or 0 for k in ("paired", "attached"))     # row 55 IK-1
            self._books_paired += result.get("books_paired") or 0
        return result

    def _rules_now(self):
        """The rules for this look, merged per key with their defaults (`settings_manager.placing_rules`) — the window's
        settings are frozen (a mapping, not a dict): a user's own rule, a folders' Wait too, reaches `take_in`."""
        if self._rules is None:
            return None
        try:
            rules = self._rules()
        except Exception:
            return None
        return settings_manager.placing_rules(rules)

    @_reads
    def _add(self, path, then, first, book=None, placement=None):
        answer = {"path": path, "root": None, "refused": None, "result": None, "arrivals": 0,
                  "language": self.language, "audiobooks": None, "placement": placement,
                  "waiting": 0, "change": None, "stopped": False, "taken_back": False}
        store = None
        with self._lock:
            self._adds -= 1
        try:
            store = self._store()
            if store is None:
                answer["refused"] = self._why_closed()   # P-1: "no-library" (copied in) only with no 3.0 store
            else:
                from app import library_store as ls
                since = ls._now()                         # FINISHED-VIDEOS E8: what the read takes in is its Undo's
                held = {r["id"]: r["on"] for r in store.sources(all=True, counts=False)} if placement else {}
                halt = os.path.normpath(path)
                try:
                    root = store.add_source(path, **({"placement": placement} if placement else {}))
                except ls.NotASource as e:
                    answer["refused"] = e.reason
                else:
                    answer["root"] = root
                    if placement:                         # its toast's Undo (and *Stop adding*): the read whole
                        was = None if root not in held else ("source" if held[root] else "source-off")
                        answer["change"] = store.finished_change(root, was, since)
                    row = next((r for r in store.sources(counts=False) if r["id"] == root), {"id": root, "path": path})
                    meant = dict(book, folder=path) if book and book.get("epub") else None
                    if meant is not None:                 # a look deferred, a file still arriving: the next look's too
                        with self._lock:
                            self._meant[root] = (meant, self._clock())
                    answer["result"] = self._scan(store, row, full=True, first=first, progress=lambda found, shows:
                                                  self.on_progress(row["path"], found, shows), book=meant,
                                                  stop=(lambda: halt in self._halt_adds) if placement else None)
                    with self._lock:
                        answer["stopped"] = halt in self._halt_adds
                        self._halt_adds.discard(halt)
                    if answer["stopped"] and answer["change"] is not None:
                        answer["taken_back"] = self._take_back(store, answer["change"])
                    if answer["result"] is None or answer["result"].get("busy"):
                        answer["later"] = True        # read from now on; its first look comes with the next one
                    for item_id in (answer["result"] or {}).get("ids") or ():
                        item = store.item(item_id)
                        if item is not None and item["tier"] == "arrivals":
                            answer["arrivals"] += 1      # D6: the shows never shown wait there
                        if item is not None and item["availability"] == "waiting":
                            answer["waiting"] += 1       # FINISHED-VIDEOS: the videos taken in with no subtitle yet
                    self._follow_watches(store.sources(counts=False))
                    if not answer.get("later"):
                        answer["audiobooks"] = _audiobooks_read(store, path, book)
        except Exception as e:
            answer["refused"] = READ_FAILED if placement else (str(e) or repr(e))
            if answer["change"] is not None and store is not None and not answer.get("taken_back"):
                answer["taken_back"] = self._take_back(store, answer["change"])   # F9: never left read unsaid
            try:                                          # (Q6a: the error for the log; its words never stop the rest)
                print(f"Source looks: {path} couldn't be read in: {e!r}")
            except Exception:
                pass
        finally:
            if placement:                                 # (a refusal or a failure: never left for the next read)
                with self._lock:
                    self._halt_adds.discard(os.path.normpath(path))
        then(answer)
        if store is not None:
            self._publish(store, {})
        if answer["waiting"] and not answer["stopped"]:
            self._ask_tracks()                           # FINISHED-VIDEOS: its waiting videos' fill, then hato, now
            #                                              (any add's: the same single-flight asker a look ends with)
        else:
            self._scanned(0)

    def _scanned(self, waiting):
        """SUBS-ASK: a press's scan ended: the videos it took in go to the finders now, or none is owed anything."""
        if waiting:
            self._ask_tracks()
            return
        with self._lock:
            self._owed = False
        self._settle_soon()

    def _take_back(self, store, change):
        """FINISHED-VIDEOS E8 / F9 / F11: a finished folder's read taken back by its own look, before it answers (its
        library's store, whatever library the window shows by then): hato's run under way stopped first, then the
        writer's same take-back (`moves.take_back_read`). -> True when nothing of it is left."""
        from app import library_store as ls
        from app.services import moves
        self.hold_finds()
        try:
            moves.take_back_read(store, change)
        except ls.UndoRefused:
            pass                                         # (nothing it took in: nothing to take back)
        except Exception as e:
            print(f"Source looks: a finished folder's read wasn't taken back: {e!r}")
            return False
        return True

    def _stop(self, root_id, then):
        answer = {"root": root_id, "stopped": False, "language": self.language}
        store = None
        try:
            store = self._store()
            if store is not None:
                answer["stopped"] = bool(store.stop_source(root_id))
                with self._lock:
                    self._again_at.pop(root_id, None)
                    w = self._watches.pop(root_id, None)
                if w is not None:
                    _close(w)
                self._reachable.pop(root_id, None)
                self._gone.pop(root_id, None)
        except Exception as e:
            answer["refused"] = str(e) or repr(e)
        with self._lock:
            self._stopping.discard(root_id)
        then(answer)
        if store is not None:
            self._publish(store, {})

    @_reads
    def _find(self, root_id, path, then):
        answer = {"old": root_id, "path": path, "root": None, "refused": None, "failed": None, "result": None,
                  "state": None, "joined": 0, "stop": False, "language": self.language}
        store = None
        try:
            store = self._store()
            if store is None:
                answer["refused"] = self._why_closed()
            else:
                from app import library_store as ls
                old = next((r for r in store.sources(all=True, counts=False) if r["id"] == root_id), None)
                if old is None:
                    answer["refused"] = "That folder isn't being read any more."
                else:
                    held = lambda: next((r["items"] for r in store.sources(all=True) if r["id"] == root_id), 0)  # noqa
                    before = held()                   # the episodes it holds: what Find joins is what leaves it
                    rows = store.sources(all=True, counts=False)
                    known = {ls.path_key(os.path.abspath(r["path"])) for r in rows if r["on"]}
                    new = ls.path_key(os.path.abspath(path)) not in known
                    had = {r["id"] for r in rows}             # a junction or another spelling of a read folder is its row
                    try:
                        if new and not _holds_one(store, root_id, path):
                            raise ls.NotASource(FIND_NONE.format(folder=path))   # T6 option 2: never read it
                        root = store.add_source(path)
                    except ls.NotASource as e:
                        answer["refused"] = e.reason
                    else:
                        answer["root"] = root
                        row = next((r for r in store.sources(counts=False) if r["id"] == root),
                                   {"id": root, "path": path})
                        answer["result"] = self._scan(store, row, full=True, progress=lambda found, shows:
                                                      self.on_progress(row["path"], found, shows))
                        if answer["result"] is None or answer["result"].get("busy"):
                            answer["later"] = True    # read from now on: the next look joins what it attaches (D5)
                        answer["state"] = sources.reach(old["path"], sources.volume_of(store, self.language, root_id,
                                                                                         old["path"]))
                        self._reachable[root_id] = answer["state"] == sources.REACHED     # A3: the card goes
                        self._gone[root_id] = answer["state"] == sources.GONE             # with what was found
                        if answer["state"] == sources.GONE and root != root_id and not answer.get("later"):
                            store.join_moved(root_id, row["path"])
                            answer["joined"] = max(0, before - held())   # its own look's joins (D5) counted too
                            answer["stop"] = old["on"] and answer["joined"] > 0     # A7: none there, nothing stops
                        if (root not in had and root != root_id and not answer["joined"] and not answer.get("later")
                                and answer["state"] == sources.GONE):
                            answer["dropped"] = bool(store.stop_source(root))   # T6 option 2: a folder this press
                            #                                                     added that held none of them
                        self._follow_watches(store.sources(counts=False))
        except Exception as e:
            if answer["root"] is None:
                answer["refused"] = str(e) or repr(e)
            else:                                     # the folder is read already: said as it stands, never refused
                answer["failed"] = str(e) or repr(e)
                answer["stop"] = False
        then(answer)
        if store is not None:
            self._publish(store, {})
        self._scanned((answer["result"] or {}).get("waiting"))

    @_reads
    def _fresh(self, then, folders, progress, stop, scanned):
        answer = {"done": False, "refused": None, "failed": None, "backup": None, "known": None,
                  "language": self.language, "folders": None}
        store = None
        try:
            store = self._store()
            if store is None:
                answer["refused"] = self._why_closed()   # P-1: "no-library" (copied in) only with no 3.0 store
            else:
                from app import library_store as ls
                self._drop_watches()                  # R4: no watch of the looks holds a folder the reset moves
                try:
                    out = ls.start_fresh(store)       # known words always kept (Q3)
                except ls.ResetRefused as e:
                    answer["refused"] = e.reason
                else:
                    answer.update(done=True, backup=out["backup"], known=out["known"])
                    if folders:                       # P11: after the commit, before the re-read
                        answer["folders"] = self._change_folders(store, folders)
        except Exception as e:                        # put back by the store itself (its status "undone")
            answer["failed"] = str(e) or repr(e)
            answer["aside"] = getattr(e, "folder", None)    # part of it left in the backup (`ResetNotAllBack`)
        try:
            then(answer)
        except Exception as e:                        # the window's fault never stops the folders' first look (H2)
            print(f"Sources: the fresh library's answer wasn't shown: {e!r}")
        if store is None:
            return
        totals = {"added": 0, "waiting": 0, "full": True}
        found = {"ids": [], "found": 0, "shows": 0, "stopped": False, "language": self.language}
        if answer["done"]:                            # committed: the folders are read again, whatever came after
            self._reachable.clear()
            with self._lock:
                self._again_at.clear()
            try:
                from app import library_store as ls
                for row in store.sources(counts=False):  # read again from scratch, for sorting (setup's first scan)
                    if self._closing.is_set():
                        break
                    if row["id"] in self._stopping:
                        continue
                    if stop is not None and stop():
                        found["stopped"] = True
                        break
                    told = None if progress is None else (
                        lambda f, n, before=(found["found"], found["shows"]): progress(before[0] + f, before[1] + n))
                    result = self._scan(store, row, full=True, first=ls.SORT, progress=told, stop=stop)
                    if result is None:
                        continue
                    totals["added"] += result.get("added", 0)
                    totals["waiting"] += result.get("waiting", 0)
                    found["ids"] += list(result.get("ids") or ())
                    found["found"] += int(result.get("found") or 0)
                    found["shows"] += int(result.get("shows") or 0)
                    if result.get("stopped"):
                        found["stopped"] = True
                        break
            except Exception as e:
                print(f"Sources: the fresh library's first look stopped: {e!r}")
            if scanned is not None:
                try:
                    scanned(found)
                except Exception as e:
                    print(f"Sources: the fresh library's read wasn't shown: {e!r}")
        self._watch_again(store)
        self._publish(store, totals)
        self._scanned(totals["waiting"])

    def _change_folders(self, store, folders):
        """*Change folders…*'s changes, in the store after the reset's commit: every folder added, then every skip (it
        lies inside a folder read), then every folder stopped -> {"added": [root id], "skipped": [path], "stopped":
        [root id], "refused": [(path or root id, why)]}. One change refused never stops the others."""
        from app import library_store as ls
        out = {"added": [], "skipped": [], "stopped": [], "refused": []}
        for kind, items in (("add", folders.get("add")), ("skip", folders.get("skip")), ("stop", folders.get("stop"))):
            for item in items or ():
                try:
                    if kind == "add":
                        out["added"].append(store.add_source(item))
                    elif kind == "skip":
                        store.skip_folder(item)
                        out["skipped"].append(item)
                    elif store.stop_source(item):
                        out["stopped"].append(item)
                        self._reachable.pop(item, None)
                        self._gone.pop(item, None)
                except ls.NotASource as e:
                    out["refused"].append((item, e.reason))
                except Exception as e:                # (a damaged store: said, the others still tried)
                    out["refused"].append((item, str(e) or repr(e)))
        return out

    @_reads
    def _put_back(self, folder, then):
        answer = {"done": False, "refused": None, "failed": None, "backup": None, "put_back": folder,
                  "language": self.language}
        store = None
        try:
            store = self._store()
            if store is None:
                answer["refused"] = self._why_closed()
            else:
                from app import library_store as ls
                self._drop_watches()                  # R4, as Sort again's
                try:
                    out = ls.put_back_library(store, folder)
                except ls.ResetRefused as e:
                    answer["refused"] = e.reason
                else:
                    answer.update(done=True, backup=out.get("backup"))
        except Exception as e:                        # an error before its commit: put back by the store itself
            answer["failed"] = str(e) or repr(e)
            answer["aside"] = getattr(e, "folder", None)
        try:
            then(answer)
        except Exception as e:
            print(f"Sources: the Put back's answer wasn't shown: {e!r}")
        if store is None:
            return
        totals = {"added": 0, "waiting": 0, "full": True}
        if answer["done"]:                            # the library from then: every folder looked at in full
            self._reachable.clear()
            with self._lock:
                self._again_at.clear()
            try:
                for row in store.sources(counts=False):
                    if self._closing.is_set():
                        break
                    if row["id"] in self._stopping:
                        continue
                    result = self._scan(store, row, full=True)
                    if result is not None:
                        totals["added"] += result.get("added", 0)
                        totals["waiting"] += result.get("waiting", 0)
            except Exception as e:
                print(f"Sources: the look after a Put back stopped: {e!r}")
        self._watch_again(store)
        self._publish(store, totals)
        self._scanned(totals["waiting"])

    def _watch_again(self, store):
        """After Sort again or Put back (done or not): the watches followed again (`_drop_watches` closed them)."""
        try:
            self._follow_watches(store.sources(counts=False))
        except Exception as e:
            print(f"Sources: the folders' watches didn't start again: {e!r}")

    def _fresh_counts(self, then):
        counts = None
        try:
            store = self._store()
            if store is not None:
                from app import library_store as ls
                counts = ls.fresh_counts(store)
        except Exception as e:                        # the sheet opens without them
            print(f"Sources: the fresh library's counts couldn't be read: {e!r}")
        then(counts)

    def _skippable(self, ids, then, own=False):
        out = []
        try:
            store = self._store()
            if store is not None:
                out = store.skip_choices(ids, own=True) if own else store.skip_choices(ids)
        except Exception as e:
            print(f"Sources: the folders to skip couldn't be read: {e!r}")
        then(out)

    def _under(self, path, then):
        out = None
        try:
            store = self._store()
            if store is not None:
                out = store.items_under(path)
        except Exception as e:
            print(f"Sources: the items under a folder to skip couldn't be read: {e!r}")
        then(out)

    def _skip_refused(self, path, then):
        why = None
        try:
            store = self._store()
            if store is not None:
                why = store.skip_refused(path)
        except Exception as e:                        # the writer asks it again: a refusal is its note then
            print(f"Sources: a folder to skip couldn't be checked: {e!r}")
        then(why)

    def _read_again(self, folder_id, then):
        answer = {"folder": folder_id, "read": False, "language": self.language}
        store, root = None, None
        try:
            store = self._store()
            if store is not None:
                root = next((f["root"] for f in store.skipped_folders() if f["id"] == folder_id), None)
                answer["read"] = bool(store.read_folder_again(folder_id))
        except Exception as e:
            answer["refused"] = str(e) or repr(e)
        then(answer)
        if answer["read"]:                            # Kura-NA: hato reads the skipped folders from surasura.json
            try:
                from app import tools_entry
                tools_entry.refresh()
            except Exception as e:
                print(f"Sources: surasura.json wasn't refreshed after a read again: {e!r}")
        if store is not None:
            self._publish(store, {})
        if answer["read"] and root is not None:
            with self._lock:                          # its files come back now, not at the next hour
                if not self._closing.is_set():
                    self._queue(False, {root})

    def _publish(self, store, totals):
        """The summary to `on_result`. -> True when it was told."""
        if self._read_folders or self._videos_rest:   # VIDEO-FOUND: after a look; never for a listing alone
            self._ask_videos()
        if store is None:
            store = self._store()
            if store is None:
                return False
        try:
            rows = store.sources()
        except Exception as e:
            print(f"Sources: the folders couldn't be read: {e!r}")
            return False
        summary = dict(totals, language=self.language)
        summary["moved"], self._moved = self._moved, 0
        summary["books_paired"], self._books_paired = self._books_paired, 0
        summary["sources"] = [dict(r, reachable=self._reachable.get(r["id"]),
                                   gone=self._reachable.get(r["id"]) is False and self._gone.get(r["id"], False),
                                   looked=r["id"] in self._looked)
                              for r in rows]
        lost = [r["id"] for r in summary["sources"] if r["gone"]]
        for r in summary["sources"]:
            if r["gone"]:                                         # T6: the card's keys, whatever the read below says
                r.update(shows=[], finished=False, found_in=[])
        if lost:                                                  # T6: a gone folder's card (read only while one is)
            try:
                detail = store.source_detail(lost)
                for r in summary["sources"]:
                    r.update(detail.get(r["id"]) or {})
            except Exception as e:
                print(f"Sources: a gone folder's shows couldn't be read: {e!r}")
        self._notes(store, summary["sources"])
        try:
            summary["skipped"] = store.skipped_folders()          # K6: Settings' *Skipped folders*
        except Exception as e:
            print(f"Sources: the skipped folders couldn't be read: {e!r}")
        with self._lock:
            self._since = None                        # (first: the window asks `reading` as it is told)
        self.on_result(summary)
        return True

    def _notes(self, store, rows):
        """Alpha 4: each source row's `not_read`, `kept_out` and `kept_out_ids` (see the module's note); a row the
        notes can't be read for says nothing (empty), never the summary's failure."""
        for r in rows:
            r.update(not_read=[], kept_out=0, kept_out_ids=[], short=0, raw=[])
        manga_pages.tidy(store, self.language)                    # 06: a read volume's row says its pages not read
        try:
            said = sources.notes(self.language, store)
            keys = {k for n in said.values() for ks in n["kept_out"].values() for k in ks}
            out = store.removed_for(keys) if keys else {}
            for r in rows:
                n = said.get(r["id"])
                if not n:
                    continue
                r["not_read"] = n["not_read"]
                r["short"] = n.get("short", 0)                    # Kantan-B2: short texts left out (AUDIT A3)
                r["raw"] = n.get("raw") or []                     # 06: manga volumes with no text yet
                files = [ks for ks in n["kept_out"].values() if any(k in out for k in ks)]
                r["kept_out"] = len(files)
                r["kept_out_ids"] = sorted({i for ks in files for k in ks for i in out.get(k, ())})
        except Exception as e:
            print(f"Sources: what the looks found to say couldn't be read: {e!r}")

    def _folders(self, ids, then, detail=False):
        out = dict.fromkeys(ids)
        try:
            store = self._store()
            if store is not None:
                import json
                from app import library_store as ls
                paths = {r["id"]: r["path"] for r in store.sources(all=True)}
                for item_id in ids:                   # its origin row (B1's key), never hato's record before it
                    row = store.conn.execute(f"SELECT p.pairing FROM pairings p WHERE p.item_id = ? AND "
                                             f"{ls._ORIGIN_ROW} AND NOT {ls._VERSION_ROW} ORDER BY p.rowid LIMIT 1",
                                             (item_id,)).fetchone()     # never another version's (LM1b)
                    try:
                        record = json.loads(row[0]) if row else None
                    except ValueError:
                        record = None
                    if isinstance(record, dict):
                        root = paths.get(record.get("root"))
                        out[item_id] = _where(root, record.get("origin")) if detail else root
        except Exception as e:
            print(f"Sources: the arrivals' folders couldn't be read: {e!r}")
        then(out)

    def _removed(self, root_id, then):
        out = None
        try:
            store = self._store()
            if store is not None:
                out = store.removed() if root_id is None else store.removed_under(root_id)
        except Exception as e:
            print(f"Sources: the Removed list couldn't be read: {e!r}")
        then(out)

    def _drop_watches(self):
        """(The worker.) Every watch on the folders closed before Sort again or Put back moves the library's files: a
        folder being read that lies inside the data folder then moves by rename, never by a copy (R4). The next
        `_follow_watches` starts them again."""
        with self._lock:
            held, self._watches = dict(self._watches), {}
        for w in held.values():
            _close(w)

    def let_handle_go(self):
        """(Any thread.) REPAIR-3: each worker's store handle closed once what it runs ends (Repair sets the file aside);
        its next look opens the library again."""
        for worker in (self._worker, self._tracks, self._hato, self._asks, self._videos):
            worker.put(self._let_go)

    def _let_go(self, watches=()):
        for w in watches:
            _close(w)
        close = getattr(self.opener, "close", None)   # this thread's handle (a store handle belongs to its thread)
        if close is not None:
            close()

    # --- the watches (S10 / D5) -------------------------------------------------------------------------------- #
    def _follow_watches(self, rows):
        """(The worker.) A watch on every local source being read and reached; a stopped one's closed; one that ended
        (the drive went) let go — tried again at the next look that reaches it."""
        if self._closing.is_set():
            return
        on = {r["id"]: r["path"] for r in rows if r.get("on", True)}
        with self._lock:
            held = dict(self._watches)
        for root, w in held.items():
            if root not in on or getattr(w, "state", "watching") != "watching":
                with self._lock:
                    self._watches.pop(root, None)
                _close(w)
        for root, path in on.items():
            with self._lock:
                if root in self._watches:
                    continue
            if self._reachable.get(root) is not True or self._kind(path) != "local":
                continue                              # a network folder, or one not reached: the cadence alone
            w = self._make_watch(path, self._wake)
            try:
                started = w.start()
            except Exception:
                started = False
            if not started:
                _close(w)
                continue
            with self._lock:
                closing = self._closing.is_set()
                if not closing:
                    self._watches[root] = w
                if not closing and self._watcher is None:
                    self._watcher = threading.Thread(target=self._watch_loop, name=f"window-sources-watch-"
                                                     f"{self.language}", daemon=True)
                    self._watcher.start()
            if closing:                               # (closed outside the lock: a close may wait on its thread)
                _close(w)
                return

    def _watch_loop(self):
        """The watch thread: blocked until a watch reports (or a pending folder settles), then a look of the folders
        that changed — or, while the window is behind, kept for its focus."""
        while not self._closing.is_set():
            try:
                self._watch_once()
            except Exception as e:                    # H10: one bad turn never ends the watches for the run
                print(f"Sources: a watch report wasn't handled: {e!r}")
                self._closing.wait(0.5)               # (never a busy loop on an error that repeats)

    def _watch_once(self):
        """One turn of the watch thread. `_again_at` is read and written under the lock only (H10: the worker clears
        it, a *Stop reading* pops it)."""
        with self._lock:
            watches = list(self._watches.items())
            again = list(self._again_at.values())
        dues = [d for d in (w.due() for _r, w in watches) if d is not None]
        now = time.monotonic()                        # (the watches' own time: real, never the cadence's clock)
        dues += [max(0.0, at - now) for at in again]
        self._wake.wait(min(dues) if dues else None)
        self._wake.clear()
        if self._closing.is_set():
            return
        now = time.monotonic()
        changed = set()
        for root, w in watches:
            if getattr(w, "state", "watching") != "watching":
                with self._lock:                      # ended (the drive went): looked at now, the cadence after
                    if self._watches.get(root) is w:
                        del self._watches[root]
                    self._again_at.pop(root, None)
                changed.add(root)
                continue
            folders, whole = w.take()
            if folders or whole:
                with self._lock:
                    self._again_at[root] = now + self._quiet        # pushed back by every later report
        with self._lock:
            for root, at in list(self._again_at.items()):
                if at <= now:
                    del self._again_at[root]
                    changed.add(root)
        if not changed:
            return
        with self._lock:
            if self._shown:
                self._queue(False, changed)
            else:
                self._dirty |= changed


def _close(watch):
    try:
        watch.close()
    except Exception:
        pass

