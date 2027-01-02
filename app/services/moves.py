"""The window's writer and the numbers at the drop (W3.1a row F; the window's spec 04 §4.5, 02 §2.3–2.4, 06 E4 / E5 / E6
/ E21): every store command the window gives runs here, on a plain thread of its own — never the window's thread.

- **`Writer`**, one per language: its own store handle (opened on its thread through an opener of
  `library_store.StoreOpener`'s shape, role "window"), commands queued in the order given — `move` (a Goal-well drop:
  `end=True`, Goal's end as it stands when the write lands), `nudge`, `set_tier` (Finished is the store's `graduated`),
  `set_finished` (the store's `finish`: the Finished toast's *Keep* / *Take its new cards out*; `follows=` the drop's
  change, so that drop's Undo takes the cards' choice back too), `set_watched`, `insert_at` (an Explorer drop: the
  content files copied into `Library/<name>/` at once on a copier thread of its own, then queued and placed), `undo`;
  W3.2's: `place` (New arrivals' icons and ⋯), `put_back` (Finished → the top of Current, its cards back in the
  order), `import_finished` (the Finished importer's store half), `relink` / `its_new` (Needs you's *Link these*, the
  rename asks), `link_video` (Connect's *Link…*: a video, never `relink`), `remove` / `restore` (the trash, 30 days),
  `pin`, `keep_cards` (a Finished item's cards out of / back in the order), `ask_mining`, `split` / `join`,
  `set_media_type`, `set_cover`, `forget_covers` (*Remove downloaded covers*, W3.2 Q7); W3.3 P6's `set_options`
  (Settings' *Soon starts after N files* and *Mine automatically: the top N files*: journalled, never on the Undo
  stack; the row is where it is changed back); T6's `stop_reading` (a gone folder's *Stop reading it*: the folder no
  longer read, nothing on disk moved, one Undo). Each
  returns at once (the window has already painted its
  own copy of the order); what happened comes back through callbacks, called on the writer's thread (the window's bridge
  queues them):
  - saved → the `Change` pushed on the Undo stack (`UNDO_DEPTH`, the oldest let go) and `on_saved(change, label)`;
  - `StoreBusy` → **queued, never dropped**: retried in order (later commands wait behind it), `on_saving(True)` once a
    command has waited `SAVING_AFTER_S`, `on_saving(False)` when it lands; and **journalled** to
    `window_pending_<lang>.json` in the local data folder (written atomically; an entry leaves it when the store
    confirms it), so after a crash `replay()` at the next start applies them by id — or, where an item changed
    meanwhile, lists them once (`on_note`: *2 moves from before the crash couldn't be applied*); a status, a title's
    fields, a join or an import (`GUARDED`) is checked against what it touched as queued: changed since → listed, what
    it writes there already (it landed, its entry left behind) → let go quietly. A journal write or remove another
    program refuses (a scanner holding the file) is tried again after growing pauses (`JOURNAL_RETRY_S`, between the
    thread's jobs; the quit's until its deadline), and the entries done with meanwhile are told to the journal's
    `.landed` note at once: a start whose journal's commands all landed clears it without replaying any (Kura-JR);
  - `None` (nothing to change: the items gone, or already there) → `on_reread()`;
  - a move the store put in its show's episode order instead (`Change.show_order`, Kura-EO) → the numbers follow the
    store's place and `on_reread()` (the window's drop order goes at once: the store's view stands);
  - `ValueError` (the anchor gone or out of the tier meanwhile) → placed again by id beside the nearest neighbour the
    window named (`near`) that is still in that tier, else at the top of the tier, with one note and `on_reread()`;
  - `StoreConflict` / a refused undo → *Can't undo — that item changed since* (E21), the change let go, nothing written;
  - read-only → refused before it is painted: `can_write()` answers from the opener's mode as the thread last asked it (E4); a
    command that meets read-only anyway says the store's reason (`on_note`) and is let go.
  Never a dialog; the thread never dies of an error (a raw error → a logged note, the queue goes on).
- **`hold()` / `release()`** (E6): while a drag runs nothing new is applied; the window's moves queue, in order, and land
  after `release()`.
- **`finish(deadline)`**: the quit waits for the queue (*Saving your moves…*); what is left at the deadline stays in the
  journal for the next start.
- **`Numbers`**: the reader's numbers provider (`numbers()` → (version, {item_id: (known, counted, n_new, ks)}), ks
  *Known sentences*' (sentences, clear, one word away) or None — COMPREHENSION-1) over the plan
  engine, built from the plan file on its own worker. *% known* is the plan's own per-file count (the tokens known before
  any file over the tokens counted: order-free, as the last Generate left it); *N new* is the engine's, kept live by
  `after_move` (the touched rows within RP-6's 50 ms) and `resync()` for everything else. With no plan, a plan that
  stands aside or one that no longer describes the library, `why()` says so and the moves answer nothing.
  Hover-W: `words(ids)` — a title's words as its *N new* counts them, from the engine whose figures the rows show (the
  last one, kept, while they are faded).
  Kotoba-K: `leave_out(words)` — the words marked Known or Ignore (`app/services/word_marks.py`) out of *N new*, Up
  next and the word card at once (`Engine.leave_out`), before the Generate that follows; each plan read leaves out
  the words marked then (`marked(language)`, read on the worker), so a restart before that Generate shows them out too.

- **`plan_check(language, settings)`**: `Numbers`' full staleness verdict (the replan host's `plan_engine.check`);
  **`open_library(language)`**: the reader and the numbers on one opener (the writer takes the same opener).

Its user-facing words are the window's (`app/qt/strings.py`'s `MOVE_WORDS`, handed to `words`): nothing here holds one.
Qt-free (the import guard): no Qt, Tk or pandas; the store, the plan engine and the paths are imported where used.
"""
import itertools
import json
import os
import re
import threading
import time
from collections import deque, namedtuple

from app.services.automation import Worker
from app.services import window_idle

UNDO_DEPTH = 40                 # A2: Ctrl+Z and every move toast's Undo reach this far back
SAVING_AFTER_S = 0.3            # a command waiting this long marks its rows *saving…* (04 §4.5)
RETRY_S = 0.25                  # a busy store is asked again this often (a write itself waits LOCK_TIMEOUT first)
WAIT_S = 0.5                    # the thread looks at its queue at least this often
MODE_RECHECK_S = 2.0            # idle, the thread asks the store's mode this often (`can_write` reads the answer)
DEFER_MAX_S = 0.25              # a press's command waits at most this long for the window's go (`Writer.defer`)
JOURNAL_VERSION = 1
JOURNAL_TRIES = 10              # a journal write Windows refuses (the file held a moment) is tried this many times
JOURNAL_RETRY_S = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0)
#   Kura-JR: a journal write or remove still refused after those tries (a scanner, a backup tool holding the file) is
#   tried again after each of these pauses in turn, on the writer's thread between its jobs (never a wait of the
#   window's, never one that holds a command back); the quit tries until its deadline. What landed meanwhile is told
#   to the journal's `.landed` note at once, so a start after a crash or a give-up never replays it
JOURNALLED = ("move", "nudge", "set_tier", "finish", "set_watched",
              "place", "put_back", "import_finished", "relink", "its_new", "audiobook_answer", "link_video", "remove",
              "skip_folder",
              "restore", "pin", "keep_cards", "ask_mining", "split", "join", "set_media_type", "set_cover",
              "set_options")
#   an undo needs its Change: never journalled; nor an Explorer drop (`insert_at`: no ids yet). Its files are copied into
#   the content folder at once, on the copier's thread — a busy store or a drag never holds the copy back, and the copy
#   never holds a move back (G1) — so a quit or a crash before it lands leaves them whole in the folder (AD-2; since SRC
#   K3 the disk sync never adds an untracked file there — B2 — so they wait for the same drop again, which takes the
#   identical copy as its file); nor a background cover (`auto`: the scan runs again)
GUARDED = ("pin", "keep_cards", "ask_mining", "set_cover", "set_media_type", "join", "import_finished")
#   a replay checks these against what they touch as queued (`_as_queued`): their writes move no `changed_in` (a
#   status, a title's fields) or they hold no ids (a join's pieces, an import's paths)
FOLLOW_EACH_MOST = 16   # Kura-EO: a block the store sorted is followed item by item up to this many (each one an
                        # engine move and a publish); a longer one is compared and worked out once after the write
ANALYSED = ("now", "soon", "goal")                          # the plan engine's tiers, in a Generate's order
PLAN_FILE = "plan.json.gz"      # `analyzer.PLAN_FILE` (not imported: the analyzer is heavy; a test holds them equal)
CHANGED_KEPT = 64               # `Numbers.changed` remembers this many versions back

WORDS = ("saving", "cant_undo", "nearest", "top", "crash_one", "crash_many", "read_only", "failed", "put_back_as")
#   the keys `words` must hold (`strings.MOVE_WORDS`); "not_content" ({names}: the files an Explorer drop left out) and
#   "already_in" ({titles}: the items whose bytes a dropped file holds, SRC K3) may be held too — without one, its note
#   is `failed`'s, with the names. "put_back_as" ({names}): files a Put back brought back under a new name (theirs was
#   taken)
PLACES = ("top", "after-show", "soon", "goal", "finished")  # `place`'s targets (`Store.place`)
KEPT = ("tier", "before_id", "after_id", "near", "direction", "on", "keep_cards", "end", "seen",
        "where", "paths", "copied", "path", "trash_ids", "piece_id", "piece_ids", "work_ids", "media_type",
        "work_id", "source", "ref", "locked", "before", "ahead", "yes", "key")
#   a journal entry's values beside its op and ids (`_entry`): each command's own; `before`: a GUARDED one's as queued
# --- W3.2 B: `register` (a producer's files into New arrivals): journalled, its records and rules kept
JOURNALLED += ("register",)
KEPT += ("records", "rules")
KEPT += ("soon_line", "mine_line")              # W3.3 P6: `set_options`'s values
KEPT += ("keep_watched",)                       # W-1 (K-W4): the library's *Keep studying watched episodes*
KEPT += ("side_by_side",)                       # Kyou-A: the library's *New cards come from* (Current's top two)
KEPT += ("unlock",)                             # Mado-CV: *Look for a cover again* (the cover's lock let go)
KEPT += ("at",)                                 # H7: when a Remove / Skip was queued (its replay takes no older copy)
KEPT += ("titles",)                             # P-LF-4: a join of two titles (a replay merges them too)
KEPT += ("replace",)                            # Kura-AB4: a pick that takes an audiobook from another book
KEPT += ("new_epub", "old_epub")                # Kura-AB5: a Remove that is a new version's *Replace* (`replace_book`)
JOURNALLED += ("rename_work",)                  # Kura-AB5: a book's own name (`Store.rename_work`; a replay: the same)
# --- LM11: user-made groups (Sonic's G1–G4) — the one piece rule's commands; a join's `how` ("titles": P-LF-4's
# `titles`, which a journal the window's first build wrote still replays as)
JOURNALLED += ("group", "add_to_group", "ungroup", "rename_piece")
GUARDED += ("group", "add_to_group", "ungroup", "rename_piece")
KEPT += ("how", "item_ids", "title")
# --- LM11b fix round: *Same show as…* is the titles alone — `merge_works` (`work_id` the kept, `work_ids` the
# others): nothing moves
JOURNALLED += ("merge_works",)
GUARDED += ("merge_works",)
# --- end LM11
# --- T6: *Stop reading it* (a gone folder's card): the root off, nothing on disk moves. (Settings' *Stop reading*
# still goes through `SourceLooks.stop` — no journal, no Undo — a follow-up: one path for both, `_work/leans-after-build7`)
JOURNALLED += ("stop_source",)
KEPT += ("root",)
# --- K3 / K1 (alpha 4): *Choose a folder…* on a folder's or the library's card — many relinks, one command
JOURNALLED += ("relink_many",)
KEPT += ("pairs",)
# --- a5-2 (Hon): an audiobook's *Find its book…* (its book's EPUB `path`) and *It has no book*
JOURNALLED += ("audiobook_pick", "audiobook_no_book")
# --- Michi-AB Stage B: a paired audiobook nothing of which lined up with its book — *Keep them together* (an answer)
# and *Separate them* (its own title again, one Undo)
JOURNALLED += ("audiobook_keep", "audiobook_separate")
# --- Mado-O (alpha 8): the sort screen's *Start sorting over* (`placed`: its placements' records)
JOURNALLED += ("start_over",)
KEPT += ("placed",)
KEPT += ("after",)                              # choice 1: a place after the sort screen's last Current pick
KEPT += ("exact",)                              # Kura-EO 3.0.16: an exact move replays exact (never the show's order)
KEPT += ("untouched",)                          # 鵜 Ukai's short watch: a replayed Remove asks `acted_on` again too
JOURNALLED += ("set_seen_before",)              # SPOILER-SAFE (Q4): ⋯ *Seen it before* (a replay: the same; idempotent)
# --- end W3.2 B
PART = ".part"                  # a dropped file is copied under its name + this (no content name: no sync takes it up),
#                                 then renamed whole


def journal_path(language):
    from app import path_utils
    return os.path.join(path_utils.get_local_data_path(), f"window_pending_{language}.json")


def store_opener(language):
    """The window's opener for `language`'s store (role "window"): a handle per thread, so one opener can serve the
    reader's thread and the writer's."""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    return library_store.StoreOpener(language, get_data_path(language), get_user_files_path(language), role="window")


def plan_check(language, settings):
    """`Numbers`' full staleness verdict (`check=`), built as the replan host's (`replan_preview.Host._parts` /
    `_verdict`): the run signature's parts for the library as it stands — every file stat'd, a missing item keeping its
    place — checked by `plan_engine.check`. `settings`: settings.json's values, or a function giving them (read at each
    check: a setting changed since is a Generate first). -> `check(plan, store)` (it runs on the numbers' worker): the
    reason when a Generate must come first, else None — current, re-plan now (only the known words or the lists moved:
    *N new* still follows the order), or stands aside (`Numbers` says so itself)."""
    def check(plan, store):
        from app import plan_engine
        values = settings() if callable(settings) else settings
        verdict = plan_engine.check(plan, language, *plan_inputs(language, values, store))
        return verdict[1] if verdict is not None and verdict[0] == "generate-first" else None
    return check


def plan_inputs(language, values, store):
    """What `plan_engine.check` reads of the library as it stands, after the plan: (engine, run stamp, the run
    signature's parts, the store's epoch) — every file stat'd, a missing item keeping its place, the set-aside files
    from the same read (the replan host's `_parts` / `_verdict`). One recipe: `plan_check`'s and the journey's
    `only_moved`. A worker's call."""
    from app import analyzer, run_args
    from app.path_utils import get_user_file
    schedule = store.schedule(with_aside=True)
    window_idle.step_aside()                             # HOLD-LANDING: a save first, between its steps (~50 ms at 2,000 files)
    found = analyzer.resolve_found_files(language, verbose=False, schedule=schedule, missing=True)
    args = analyzer.parse_analysis_args(run_args.analyzer_args(values, language)[1:])
    window_idle.step_aside()
    parts = analyzer.run_signature_parts(language, found, args, analyzer.aside_files(language, schedule))
    window_idle.step_aside()
    stamp = analyzer.read_run_stamp(get_user_file("results"))
    return analyzer.engine_id(), stamp, parts, store.versions().get("epoch")


def open_library(language, check=None, log=None, **reader_kw):
    """The window's library on one opener: the reader, and the numbers it shows — told of every move of
    the order (another program's, hato's drop, an undo elsewhere) and refreshing the reader when they change. Nothing
    started: the caller calls `numbers.load()` and `reader.start()`, and hands the same opener to the `Writer`.
    `check`: `Numbers`' verdict (`plan_check`); `log`: the numbers' (`Numbers`). The numbers hold the reader weakly (W3.2 P0, AD0-2): never a cycle
    reader → numbers → reader, so a reader a language switch let go is freed by its count alone. -> (opener, numbers,
    reader)."""
    import weakref
    from app.services.library_reader import LibraryReader
    opener = store_opener(language)
    held = []

    def refresh():
        reader = held[0]() if held else None
        if reader is not None:
            reader.refresh()
    numbers = Numbers(opener, language, check=check, on_change=refresh, log=log,
                      freeze_gc=reader_kw.get("freeze_gc", False))    # E-L2W: the window's, as its reader's
    reader = LibraryReader(opener, language, numbers=numbers, **reader_kw)
    held.append(weakref.ref(reader))
    reader.subscribe_moves(lambda _language, _versions: numbers.resync())
    return opener, numbers, reader


class Kept(dict):
    """The numbers' table while the plan can't be followed (stale): each row's *N new* is the last plan's, kept until a
    plan that can be is read — the rows paint it faded (Sonic, 2026-10-31: "only faded, that's all"). The table and its
    state travel as one object, so a reader never pairs a fresh table with a stale mark."""
    kept = True


BUSY = "no store: busy"         # `Numbers.why()` of a load that will be asked again (`Numbers.awaited`)


def _nothing(*_args):
    pass


def _ls():
    from app import library_store
    return library_store


class Writer:
    def __init__(self, opener, language="ja", journal_file=None, numbers=None, on_saved=None, on_saving=None,
                 on_reread=None, on_note=None, on_undone=None, depth=UNDO_DEPTH, retry=RETRY_S,
                 saving_after=SAVING_AFTER_S, words=None, after_commit=None, on_counted=None, on_stone=None):
        missing = [k for k in WORDS if k not in (words or {})]
        if missing:                                 # the window's words (`strings.MOVE_WORDS`): never a key shown
            raise ValueError(f"the writer's words lack {missing}")
        self.words = words
        self.opener = opener
        self.language = language
        self.journal_file = journal_file
        self.numbers = numbers
        self.on_saved = on_saved or _nothing
        self.on_saving = on_saving or _nothing
        self.on_reread = on_reread or _nothing
        self.on_note = on_note or _nothing
        self.on_undone = on_undone or _nothing
        self.after_commit = after_commit or _nothing    # (change, op) after every write the store committed, a replay's
        #                                                 too, on this thread (P4.1 hangs `window_link.Link.after_change`)
        self.on_counted = on_counted or _nothing    # W-1 (K-W4): () after a write that moved what counts (a watched mark,
        #                                             its undo, the option), on this thread: the window asks the indexer
        self.on_stone = on_stone or _nothing        # journey stones (JS-1): () after a watched mark, or its undo, that
        #                                             moved nothing that counts (Keep studying on), on this thread: the
        #                                             window's journey re-renders the report (no `order_version` moved)
        self.retry = retry
        self.saving_after = saving_after
        self._cond = threading.Condition()
        self._jlock = threading.Lock()              # one journal write at a time (the thread, the timer, the quit)
        self._pending = deque()                     # commands in the order given; the head is the one being written
        self._seq = itertools.count(1)
        self._undo = deque(maxlen=depth)            # the Changes saved, newest last
        self._replaced = {}                         # SO-1: an Ignore's change -> the one a Start over's Undo gave again
        self._journalled = set()                    # seqs the journal file holds now
        self._journal_dirty = False
        self._on_disk = (None, [])                  # Kura-JR: the journal file's token and its entries' seqs, in order
        #                                             (None: an entry no command of this run stands for — it landed)
        self._owed = None                           # Kura-JR: a refused journal write to try again: its `everything`
        self._owed_at = 0.0                         # … at this time (monotonic)
        self._owed_tries = 0
        self._head_waits = False                    # P-2-F: the head met a busy store (until it lands)
        self._held = False
        self._retry_at = 0.0
        self._saving = False
        self._replay_due = False
        self._replay_failed = 0
        self._replay_applied = 0
        self._stop = False
        self._abandoned = False
        self._mode_at = 0.0
        self._defer_until = 0.0                     # a press's command waits until then, or the window's `go()`
        self._thread = None
        self._copier = Worker(f"window-copier-{language}", tier=window_idle.T1)    # an Explorer drop's files, off the writer's thread
        self._copying = 0                           # drops whose files are being copied (not queued yet)
        self._let_go = []                           # W3.2: labels of commands that landed as nothing (`landed_empty`)
        self.attempts = 0                           # store writes tried (tests)

    @classmethod
    def for_language(cls, language, **kw):
        return cls(store_opener(language), language, journal_file=journal_path(language), **kw)

    # --- the window's side (any thread; each returns at once) ------------------------------------------------------ #
    def can_write(self):
        """Whether a drag may start (E4), from the opener's mode as last checked (the thread asks it every
        `MODE_RECHECK_S` and before each write): a store that is only busy takes moves (they queue). When that says no,
        the thread is told to ask again at once and the next press reads its answer (R3-L4: the opener's `check()`
        never runs on the caller's thread)."""
        if self._writable():
            return True
        with self._cond:
            self._mode_at = 0.0
            if not self._stop:
                self._start()
            self._cond.notify_all()
        return False

    def _writable(self):
        mode, reason = _state_of(self.opener)
        return mode == "store" or reason == "busy"

    def reason(self):
        """The store's reason when it can't be written (the read-only bar's words), else None — from one answer."""
        mode, reason = _state_of(self.opener)
        return None if mode == "store" or reason == "busy" else (reason or mode)

    def move(self, ids, tier, before_id=None, after_id=None, near=(), label=None, end=False, exact=False):
        """`Store.move`. `near`: [(item_id, "before" | "after"), …], the nearest first — where the window would place the
        block if its anchor is gone when the write lands (its neighbours as painted). `end`: the tier's end as it stands
        when the write lands (a drop on the Goal well: read from the store on this thread, again at a replay — never an
        id from the window's copy, which a queued write can outlive). `exact` (Kura-EO): exactly there, never the show's
        episode order (`Store.move(in_order=False)`: ↑ ↓ across the NOW / Soon edge, Current's ⋯ *Up next*). -> the
        command's number, or None when refused (read-only)."""
        cmd = {"op": "move", "ids": list(ids), "tier": tier, "before_id": before_id, "after_id": after_id,
               "near": [list(n) for n in near or ()], "label": label}
        if exact:
            cmd["exact"] = True
        if end:
            cmd.update(before_id=None, after_id=None, end=True)
        return self._put(cmd)

    def nudge(self, ids, direction, label=None):
        return self._put({"op": "nudge", "ids": list(ids), "direction": direction, "label": label})

    def set_tier(self, ids, tier, label=None):
        """`Store.set_tier` — "graduated" is Finished."""
        return self._put({"op": "set_tier", "ids": list(ids), "tier": tier, "label": label})

    def set_finished(self, ids, keep_cards=True, label=None, follows=None):
        """`Store.finish`: to Finished, dated now; `keep_cards=False` (the Finished toast's *Take its new cards out*)
        also takes the items' cards out of the learning order and ends their pin. An item already in Finished keeps its
        place and date (only its cards' choice is written). `follows`: the change this one follows (the drop on
        Finished: `set_tier`'s, as `on_saved` handed it on) — an `undo` of that change undoes this one first, so the
        toast's Undo puts the item back with its cards; Ctrl+Z still takes this one back first (it is the newer)."""
        return self._put({"op": "finish", "ids": list(ids), "keep_cards": bool(keep_cards), "label": label,
                          "follows": follows})

    def insert_at(self, paths, tier, before_id=None, after_id=None, near=(), label=None, into=None, origin=True):
        """An Explorer drop: `paths` (files from anywhere) copied at once, on the copier's own thread, into the data
        folder's `Library/<name>/` (SRC K3; never over a file: an identical one is already there, another comes in
        under a new name; a file already in a tier's folder or `Library` stays where it is; one whose bytes are an
        item's isn't added, its title in a note), then queued and placed by `Store.insert_at` before
        `before_id` / after `after_id`, or at the top of `tier` with neither. The anchor gone or out of the tier when
        the write lands → beside the nearest surviving `near` neighbour, else the top of the tier, with a note. Content
        files only (the disk sync's `is_content_name`): the rest are left out, with a note. The moves given meanwhile
        never wait for the copy (G1): the drop joins the queue once its files are in place, so it may land after them.
        Not journalled: a quit or a crash before it lands leaves the copies whole in the folder (AD-2), where the same
        drop again finds them (see JOURNALLED). Its Undo sends the files it copied to the trash and takes their rows
        out; a drop that copied nothing (its files were in the tiers' folders already) isn't put on the Undo stack.
        # --- W3.2 Q3: `into` (+ Add): the folder each file is copied into instead of the tier's own, relative to the
        # data folder and inside one of the folders the disk sync walks — one for every file, or a list beside `paths`
        # (a show's folder, so the file joins its show; a folder added, its own folders kept).
        # --- K21 (laptop fixes): each file copied in from outside the data folder gets an origin record on its new item,
        # in the same command (`Store._add_origins`: where it came from, the video beside it); `origin=False` (a pasted
        # text: its temporary file is removed once it lands) records none; a dict {a file: its video} (alpha 8, setup's
        # *Choose a file…* given a video: the one the user picked, paired by the library's rule) names the video."""
        if not self._writable():
            return None                             # E4
        cmd = {"op": "insert_at", "ids": [], "files": [os.fspath(p) for p in paths], "tier": tier,
               "before_id": before_id, "after_id": after_id, "near": [list(n) for n in near or ()], "label": label,
               "origin": bool(origin)}
        if isinstance(origin, dict) and origin:
            cmd["videos"] = {os.fspath(k): os.fspath(v) for k, v in origin.items()}
        if into is not None:                        # --- W3.2 Q3
            cmd["into"] = [into] * len(cmd["files"]) if isinstance(into, str) else list(into)
            if len(cmd["into"]) != len(cmd["files"]):
                raise ValueError("`into` names a folder for every file")
        with self._cond:
            if self._stop:
                return None
            cmd["seq"] = next(self._seq)
            self._copying += 1
        if not self._copier.put(self._copy_then_queue, cmd):
            with self._cond:                        # closed meanwhile (the quit)
                self._copying -= 1
                self._cond.notify_all()
            return None
        return cmd["seq"]

    def set_options(self, soon_line=None, mine_line=None, keep_watched=None, side_by_side=None):
        """Settings' two store lines (W3.3 P6): `soon_line` -> `Store.set_soon_line(n)`, `mine_line` ->
        `Store.set_library_options(mine_line=n)` (each an int >= 0, or None to leave it); W-1's `keep_watched` (True /
        False, None to leave it) -> `Store.set_library_options(keep_watched=)`; Kyou-A's `side_by_side` (True / False,
        None to leave it) the same way. -> the command's number, or None when refused (read-only) or there is nothing
        to set."""
        if soon_line is None and mine_line is None and keep_watched is None and side_by_side is None:
            return None
        cmd = {"op": "set_options", "ids": []}
        if soon_line is not None:
            cmd["soon_line"] = int(soon_line)
        if mine_line is not None:
            cmd["mine_line"] = int(mine_line)
        if keep_watched is not None:
            cmd["keep_watched"] = bool(keep_watched)
        if side_by_side is not None:
            cmd["side_by_side"] = bool(side_by_side)
        for value in (cmd.get("soon_line"), cmd.get("mine_line")):
            if value is not None and value < 0:
                raise ValueError("a line can't be negative")
        return self._put(cmd)

    def set_watched(self, ids, on=True, label=None):
        """`Store.set_watched` on files (an episode is one file, one item)."""
        return self._put({"op": "set_watched", "ids": list(ids), "on": bool(on), "label": label})

    # --- W3.2: New arrivals, Finished, Needs you, the trash, pins, pieces, titles -------------------------------- #
    def place(self, ids, where, label=None, after=None):
        """`Store.place`: New arrivals' icons and ⋯ — `where` in `PLACES` (`top` · `after-show` · `soon` · `goal` ·
        `finished`); `after-show` with no show to follow writes nothing (`on_reread`). `after` (an item id, with `top`:
        the sort screen's last Current pick — choice 1): right after it while it is in Current, else the top; the
        numbers then follow from where the store put it. Undone as a move (a finish)."""
        if where not in PLACES:
            raise ValueError(f"unknown place {where!r}")
        cmd = {"op": "place", "ids": list(ids), "where": where, "label": label}
        if after is not None:
            cmd["after"] = after
        return self._put(cmd)

    def start_over(self, changes, label=None):
        """Mado-O (alpha 8): the sort screen's *Start sorting over* — `Store.unsort` of the placements it made
        (`changes`, saved), one command: every title still where the screen put it back in New arrivals; undone as one
        move. SO-1: its Ignores too — their files back from the trash under the same write lock (`_start_over`), and
        ignored again by its Undo (`_undo_start_over`), after which each Ignore's own Undo takes back the new one. Journalled with the placements' records (`library_store.change_record`): a crash before it lands replays
        it; one that landed before the crash is let go quietly."""
        from app import library_store
        with self._cond:                            # SO-1: an Ignore given again by a reset's Undo: its new change
            changes = [self._latest(c) for c in changes if c is not None]
        placed = [library_store.change_record(c) for c in changes]
        ids = list(dict.fromkeys(it["id"] for rec in placed for it in rec["items"]))
        return self._put({"op": "start_over", "ids": ids, "placed": placed, "label": label, "changes": changes})

    def _latest(self, change):
        """(Under `_cond`.) `change`, or the change that took its place (`_replaced`, followed to the end)."""
        seen = set()
        while change in self._replaced and id(change) not in seen:
            seen.add(id(change))
            change = self._replaced[change]
        return change

    def put_back(self, ids, label=None):
        """`Store.put_back_finished`: Finished's *Put back* — the top of Current and its cards back in the order, one
        change (G1.6-10)."""
        return self._put({"op": "put_back", "ids": list(ids), "label": label})

    def import_finished(self, paths, copied=(), label=None, answer=None):
        """`Store.import_finished` (the importer's store half; its copying job is the caller's, done first): `paths`
        in the data folder land in Finished, dated *Earlier*. `copied`: those the job copied in — its Undo sends
        those to the trash with their rows; a file it didn't copy stays where it is, row and all; one the store
        refuses or fails sends them to the trash (Finished isn't walked: no sync would ever take them up). `answer`:
        called once with the command when it is done with (this thread): `saved` (and `changed`: a change on its way
        to `on_saved`, else nothing new), else `refused` (the store's reason) or `failed` (the error) — never for one
        left in the journal at the quit."""
        cmd = {"op": "import_finished", "ids": [], "paths": [os.fspath(p) for p in paths],
               "copied": [os.fspath(p) for p in copied], "label": label}
        if answer is not None:
            cmd["answer"] = answer
        return self._put(cmd)

    def relink(self, item_id, path, label=None):
        """`Store.relink`: a missing item pointed at its content file (`path`, in the data folder) — *Link these*,
        the rename ask's *This one*. Never a video (`link_video`)."""
        return self._put({"op": "relink", "ids": [item_id], "path": os.fspath(path), "label": label})

    def relink_many(self, pairs, label=None):
        """K3 / K1 (alpha 4): `Store.relink_many` — *Choose a folder…* on a folder's or the library's card: every missing
        item matched (`needs.match_tree`'s [(line or item_id, path)]) pointed at its file in ONE command, one Undo. The
        pairs it couldn't take are named in the change's `left`."""
        pairs = [(getattr(a, "item_id", a), os.fspath(p)) for a, p in pairs]
        return self._put({"op": "relink_many", "ids": [i for i, _p in pairs], "pairs": [list(p) for p in pairs],
                          "label": label})

    def its_new(self, path, label=None):
        """`Store.its_new`: the rename ask's *It's new* — the ask goes, the file joins as any new file. The store keeps
        no change for it: never on the Undo stack (`on_reread`)."""
        return self._put({"op": "its_new", "ids": [], "path": os.fspath(path), "label": label})

    def answer_audiobook(self, item_id, yes, key=None, label=None):
        """`Store.answer_audiobook` (Hon, H-8): *Yes, the same book* / *No* to the question the card showed (`key`, its
        answer key: one asked since is never answered by it) — an answer kept, never on the Undo stack (`on_reread`),
        as `its_new`; journalled with both (a replay answers the same question)."""
        return self._put({"op": "audiobook_answer", "ids": [item_id], "yes": bool(yes), "key": key, "label": label})

    def pick_audiobook(self, item_id, epub, label=None, replace=False):
        """`Store.pick_audiobook_book` (Hon, a5-2): *Find its book…*'s pick — the audiobook joins that book's title as
        a *Yes* joins it, one command with its Undo (the item, its records and the answer back as they were).
        `replace` (Kura-AB4): one paired with another book is taken from it (its Undo pairs it back)."""
        return self._put({"op": "audiobook_pick", "ids": [item_id], "path": os.fspath(epub), "label": label,
                          **({"replace": True} if replace else {})})

    def audiobook_no_book(self, item_id, label=None):
        """`Store.audiobook_no_book` (Hon, a5-2): *It has no book* — the audiobook stays alone, never asked about a
        book again; kept, as an answer is (never on the Undo stack, `on_reread`)."""
        return self._put({"op": "audiobook_no_book", "ids": [item_id], "label": label})

    def audiobook_keep(self, item_id, key, label=None):
        """`Store.audiobook_keep_together` (Michi-AB Stage B): *Keep them together* — the pair stays, its cards without
        sentence audio, never lined up again; an answer kept (never on the Undo stack, `on_reread`)."""
        return self._put({"op": "audiobook_keep", "ids": [item_id], "key": key, "label": label})

    def audiobook_separate(self, item_id, key, label=None):
        """`Store.audiobook_separate` (Michi-AB Stage B): *Separate them* — the audiobook its own title again, one
        command with its Undo (the pair, the answer and the title back as they were)."""
        return self._put({"op": "audiobook_separate", "ids": [item_id], "key": key, "label": label})

    def link_video(self, item_id, video_path, label=None):
        """Connect's *Link…* (`app/connect/link.link`): the episode's video, as a pairing on the existing item —
        anywhere on disk, never through `relink` (which repoints the content file). Refused (`link.Refused`, its
        words) → `failed`'s note, nothing written."""
        return self._put({"op": "link_video", "ids": [item_id], "path": os.fspath(video_path), "label": label})

    def remove(self, ids, label=None, untouched=None):
        """*Remove…*: under the store's write lock (a busy store moves no file), each item's file to the data folder's
        trash (`library_store.trash_file`: its 30-day clock restarted), then `Store.remove` in the same transaction —
        the files back if anything fails. Undo puts the files back (never over a
        file: a taken name comes back as `name_1.ext`, named in a note) and the rows where they stood.
        `untouched` (鵜 Ukai's short watch, a Remove nobody pressed): [(item id, `changed_in` it landed with, its
        record's key)] — under the lock, an item a person acted on since (`Store.acted_on`: a change queued ahead
        of this one too, a replay's as well) is left out; none left → nothing removed, quietly."""
        cmd = {"op": "remove", "ids": list(ids), "label": label, "at": _queued_at()}
        if untouched:
            cmd["untouched"] = [list(u) for u in untouched]
        return self._put(cmd)

    def replace_book(self, old_ids, new_epub, old_epub, label=None):
        """Kura-AB5 (Sonic's yes): a new version *Replace* — `Store.replace_book` under the store's write lock, the old
        version's files to the trash first as *Remove…* moves them (`_remove`): its parts join the old book's title
        and place, its audiobook follows, the old version goes to Removed. ONE change; Undo puts it all back."""
        return self._put({"op": "remove", "ids": list(old_ids), "label": label, "at": _queued_at(),
                          "new_epub": os.fspath(new_epub), "old_epub": os.fspath(old_epub)})

    def rename_work(self, work_id, title, label=None):
        """Kura-AB5 (Sonic's yes): a book's *Rename…* — `Store.rename_work` (the learner's name: no record or match
        renames it again; the old name stays searchable). Undo by the value check."""
        return self._put({"op": "rename_work", "ids": [], "work_id": int(work_id), "title": title, "label": label})

    def skip_folder(self, path, label=None):
        """*Never read this folder* (K6): `Store.skip_folder` — the folder's row, and the items whose every origin lies
        under it removed as *Remove…* removes them (their copies to the data folder's trash, under the store's write
        lock; nothing in the learner's own folders is touched), one change: Undo puts them back and reads the folder
        again. Refused (`NotASource`: outside every source, a source itself) → `failed`'s note, nothing written.
        Journalled as Remove is (its copies' trash moves): a crash before it lands replays it at the next start, one
        that landed before the crash is let go quietly (`_changed_since`)."""
        return self._put({"op": "skip_folder", "ids": [], "path": os.fspath(path), "label": label,
                          "at": _queued_at()})

    def stop_reading(self, root_id, label=None, language=None):
        """T6, *Stop reading it* (a gone folder's *Needs you* card): `Store.stop_source` — the folder no longer read,
        its row kept; every episode, its copy, its place and its records stay, nothing on disk moves (so nothing goes to
        the trash). One change: Undo (Ctrl+Z, the toast's) reads it again, by the value check. A folder not being read
        (stopped meanwhile) is no change. Journalled: a busy store keeps it in order, a crash replays it once.
        `language`: the library the folder was listed in — another's (root ids repeat across stores, B2) is refused
        before anything is queued (None)."""
        if language is not None and language != self.language:
            return None
        return self._put({"op": "stop_source", "ids": [], "root": int(root_id), "label": label})

    def restore(self, trash_ids, label=None):
        """Put back from the trash (`Store.restore` by trash ids, the files first, as Undo of a remove does). Undo sends
        them back to the trash."""
        return self._put({"op": "restore", "ids": [], "trash_ids": list(trash_ids), "label": label})

    def pin(self, ids, on=True, label=None, follows=None):
        """`Store.pin` / `Store.unpin`: *Study its cards first* ↔ *Done with its cards*. `follows`: the change this one
        follows (鵜 Ukai's finish: the watch mark's, UKAI-WATCH-FIRST) — an `undo` of that change undoes this one first,
        as a Finished choice rides its drop."""
        return self._put({"op": "pin", "ids": list(ids), "on": bool(on), "label": label, "follows": follows})

    def keep_cards(self, ids, on, label=None):
        """`Store.set_learning_order`: a Finished item's *Put them back in the order* (on) ↔ *Take its new cards out*
        (off — its pin ends too, as Finish's choice does)."""
        return self._put({"op": "keep_cards", "ids": list(ids), "on": bool(on), "label": label})

    def ask_mining(self, ids, asked=True, label=None):
        """`Store.ask_mining`: the finishing toast's *Mine it too*."""
        return self._put({"op": "ask_mining", "ids": list(ids), "on": bool(asked), "label": label})

    def allow_again(self, words, label=None):
        """`Store.allow_again` (Kantan-B2): words whose cards you deleted in Anki, free to be made again — one change,
        one Undo. Never journalled (a crash before it lands: the list still shows them)."""
        return self._put({"op": "allow_again", "ids": [], "words": list(words), "label": label})

    def split(self, piece_id, at_item_id, label=None):
        """`Store.split`: a new piece from `at_item_id` to the piece's end (*Split here*)."""
        return self._put({"op": "split", "ids": [at_item_id], "piece_id": piece_id, "label": label})

    def join(self, piece_ids, label=None, ahead=False, how="parts", titles=False):
        """`Store.join`, the one piece rule (LM11): `how` "parts" — one piece of several of one title (a drop on a seam;
        two titles' pieces → `failed`'s note); "titles" — *Same show as…* (P-LF-4: the others' titles become the first
        piece's in the same command; refused with the store's reason when the ids say two shows); "group" — a drop on
        another show (G1). `titles=True` is `how="titles"` (the window's first build). `ahead`: the others go just
        before the first piece (W3.2: the earlier episodes coming in, one command). Journalled and replayed as any
        join: its pieces checked as queued."""
        if how not in _ls().JOIN_HOW:
            raise ValueError(f"unknown join {how!r}")
        cmd = {"op": "join", "ids": [], "piece_ids": list(piece_ids), "label": label}
        if ahead:
            cmd["ahead"] = True
        if titles or how != "parts":
            cmd["how"] = "titles" if titles else how
        return self._put(cmd)

    # --- LM11: user-made groups (G1–G4) ---------------------------------------------------------------------- #
    def group(self, piece_ids=(), item_ids=(), label=None):
        """`Store.group`: *Group…* on selected episodes (`item_ids`, each taken out of its piece) and / or pieces, one
        group at the first one's place; the change's `piece_id` is the group."""
        return self._put({"op": "group", "ids": [], "piece_ids": list(piece_ids), "item_ids": list(item_ids),
                          "label": label})

    def add_to_group(self, piece_id, piece_ids=(), item_ids=(), label=None):
        """A drop onto a group (`piece_id`): the dropped pieces and episodes join it after its last row."""
        return self._put({"op": "add_to_group", "ids": [], "piece_ids": [piece_id] + list(piece_ids),
                          "item_ids": list(item_ids), "label": label})

    def ungroup(self, piece_id, label=None):
        """`Store.ungroup`: each title's runs back as pieces of their own, in place."""
        return self._put({"op": "ungroup", "ids": [], "piece_id": piece_id, "label": label})

    def rename_piece(self, piece_id, title, label=None):
        """`Store.rename_piece`: a group's own name; None or blank — back to "<first show> + N more"."""
        return self._put({"op": "rename_piece", "ids": [], "piece_id": piece_id, "title": title, "label": label})

    def merge_works(self, keep_id, other_ids, label=None):
        """`Store.merge_works`: *Same show as…* (LM11b fix round) — the others' files and ids become `keep_id`'s
        title (its name kept); no file moves, every piece stays where it is. Refused with the store's reason when the
        ids say two shows (`TITLES_APART`). Journalled and replayed: its titles checked as queued."""
        return self._put({"op": "merge_works", "ids": [], "work_id": keep_id, "work_ids": list(other_ids),
                          "label": label})

    def set_media_type(self, work_ids, media_type, label=None):
        """`Store.set_media_type`: *What is it?* for the titles (None: back to the guess)."""
        return self._put({"op": "set_media_type", "ids": [], "work_ids": list(work_ids), "media_type": media_type,
                          "label": label})

    def set_seen_before(self, work_ids, on, label=None):
        """`Store.set_seen_before`: ⋯ *Seen it before* on the titles (`on`), or off — their sentences count as watched
        under *Spoilers* (SPOILER-SAFE, Q4)."""
        return self._put({"op": "set_seen_before", "ids": [], "work_ids": list(work_ids), "on": bool(on),
                          "label": label})

    def set_cover(self, work_id, source, ref=None, path=None, locked=False, label=None, auto=False, unlock=False):
        """`Store.set_cover`: a title's cover record; a fetch (`locked=False`) never writes over the user's locked
        choice (nothing written, `on_reread`). `auto` (the disk scan's, a book's at its import): nobody's choice —
        never on the Undo stack, no `on_saved` (`on_reread` instead), not journalled (the scan runs again). `unlock`:
        the user's *Look for a cover again* (Mado-CV) — the lock let go, on the Undo stack."""
        cmd = {"op": "set_cover", "ids": [], "work_id": work_id, "source": source, "ref": ref, "path": path,
               "locked": bool(locked), "label": label}
        if auto:
            cmd["auto"] = True
        if unlock:
            cmd["unlock"] = True
        return self._put(cmd)

    # --- W3.2 B: a producer's files into New arrivals (RUNBOOK §1 *Routing*; Sonic's W3.2-2) ------------------- #
    def register(self, paths, pairing, rules=None, label=None, done=None, landed=None):
        """`Store.register` for each content file of `paths` (files in the data folder; a folder: the content files
        under it, sorted), each with its pairing record — `pairing(path)` -> the record, read on the copier's thread
        (never the caller's: it may read the file), or one dict for every file. Each waits in New arrivals unless
        `rules` (settings.json's `placing_rules` as the caller read them) place it in the same store command (D30): an
        arrival never places itself. One queued, journalled command (a replay registers again: `register` finds the
        item it made, and the same record writes nothing). Never on the Undo stack: a download is no move of the
        user's (the tray's placing is). `done(waiting, placed, missed)` (the writer's thread, once it lands; not after a
        replay): how many wait in New arrivals, how many a rule placed and how many weren't added (gone since, outside
        the data folder, a record refused; L1 S3). `landed(record, item_id, changed_in)` (the writer's thread; never
        after a replay; UKAI-YT-AUTO): told for each file that became a new item (never one whose record went on an
        item already in: a twin), with its `changed_in` then — what Undo reads to know an added item untouched since
        (`Store.undo_check`). -> the command's number, or None when refused (read-only, E4)."""
        if not self._writable():
            return None                             # E4: refused before anything is read
        cmd = {"op": "register", "ids": [], "paths": [os.fspath(p) for p in paths], "rules": dict(rules or {}),
               "label": label, "done": done, "landed": landed}
        with self._cond:
            if self._stop:
                return None
            cmd["seq"] = next(self._seq)
            self._copying += 1                      # the quit waits for its records as for a drop's copies
        if not self._copier.put(self._records_then_queue, cmd, pairing):
            with self._cond:
                self._copying -= 1
                self._cond.notify_all()
            return None
        return cmd["seq"]

    def _records_then_queue(self, cmd, pairing):
        """(The copier's thread.) Each content file's record, then the command into the queue — and, when the quit came
        meanwhile, into the journal (the files sit in a folder no sync walks: never left unregistered)."""
        lib = _ls()
        try:
            records, missed = [], 0
            for path in cmd["paths"]:
                files = [path]
                if os.path.isdir(path):
                    files = sorted(os.path.join(d, n) for d, _s, names in os.walk(path) for n in names
                                   if lib.is_content_name(n))
                for f in files:
                    if not lib.is_content_name(f):
                        continue
                    try:                            # W3.2 H: one file's record that can't be read is counted
                        records.append([f, dict(pairing(f) if callable(pairing) else pairing)])   # the rest go on
                    except Exception as e:
                        print(f"Window writer: {f}'s record couldn't be read: {e!r}")
                        missed += 1
            cmd["records"] = records
            if missed:
                cmd["missed"] = missed
        except Exception as e:
            print(f"Window writer: the files to register couldn't be read: {e!r}")
            with self._cond:
                self._copying -= 1
                self._cond.notify_all()
            self._call(self.on_note, self.words["failed"].format(error=e))
            return
        with self._cond:
            self._copying -= 1
            late = self._stop and not self._abandoned
            if not self._abandoned and records:
                self._pending.append(cmd)
                if (self._held or self._journalled or self._head_waits) and _journals(cmd):
                    self._journal_dirty = True      # stuck already (a drag, a write waiting): journalled now (L1 S4)
                if not late:
                    self._start()
            self._cond.notify_all()
        if late and records:
            self._sync_journal(everything=True)     # the next start replays it
        if not records and cmd.get("done") is not None:
            self._call(cmd["done"], 0, 0, missed)   # W3.2 H: nothing to register — nothing queued, said once

    def _register(self, store, cmd):
        """Each record registered (one store command each: a busy store's retry registers again, idempotent); the
        changes to `after_commit`, none to the Undo stack. A file gone since (deleted from Processed, or a stale
        journal entry's) is never registered: no row for a file that isn't there (L1 S2). A record that fails on its
        own (outside the data folder, a bad record) is counted and the rest go on (L1 S3); a busy or read-only store
        stops the command as any write's. -> None."""
        lib = _ls()
        waiting = placed = 0
        missed = cmd.get("missed") or 0             # the records that couldn't be read (`_records_then_queue`)
        for path, record in cmd.get("records") or ():
            if not os.path.exists(path):
                missed += 1
                continue
            try:
                change = store.register(path, record, rules=cmd.get("rules") or None)
            except (lib.StoreBusy, lib.StoreReadOnly):
                raise
            except Exception as e:                  # outside the data folder, a record it can't take: said once
                print(f"Window writer: {path} couldn't be registered: {e!r}")
                missed += 1
                continue
            if change is not None:
                self._call(self.after_commit, change, "register")
            item_id = store.item_id(lib.library_rel(store.data_dir, path))
            row = store.item(item_id) if item_id is not None else None
            if row is not None and cmd.get("landed") is not None and not cmd.get("replay") and \
                    item_id in (getattr(change, "added", None) or ()):
                self._call(cmd["landed"], record, item_id, row["changed_in"])
            if row is not None:
                if row["tier"] == "arrivals":
                    waiting += 1
                else:
                    placed += 1
        if cmd.get("done") is not None and not cmd.get("replay"):
            self._call(cmd["done"], waiting, placed, missed)
        return None
    # --- end W3.2 B
    # --- W3.2 Q7 ------------------------------------------------------------------------------------------------ #
    def forget_covers(self, label=None):
        """*Remove downloaded covers* (01 §1.3): `Store.forget_downloaded_covers` — the fetched, unlocked covers'
        records cleared — then the cache's files those records named deleted (`covers_online.drop_cached`; a file a
        locked record still names stays). The user's covers and the art beside their files stay; a book's cover comes
        back with the next scan (N5). Nobody's to undo (the cache is re-fetchable): `auto`, `on_reread`."""
        return self._put({"op": "forget_covers", "ids": [], "label": label, "auto": True})

    def undo(self, change=None, label=None):
        """Undo `change` (a toast's), or the newest saved change (Ctrl+Z) as it stands when the queue reaches it."""
        return self._put({"op": "undo", "ids": [], "change": change, "label": label}, check_mode=False)

    def can_undo(self):
        with self._cond:
            return bool(self._undo)

    def newest(self):
        """The change Ctrl+Z's undo takes back as the queue reaches it — the newest saved, when nothing queued before it
        can change the Undo stack (3.0.1 item 12: a background cover, a download's registration, Settings' store lines,
        a replay never do; a move, a Done or another Undo might) — else None: not known yet. Any thread."""
        with self._cond:
            if self._copying or any(_stacks(c) for c in self._pending):
                return None
            return self._undo[-1] if self._undo else None

    def pending(self):
        with self._cond:
            return len(self._pending) + self._copying

    def landed_empty(self):
        """W3.2 (S5): the labels of the commands that landed as nothing since the last ask (their tickets settle while
        others still wait)."""
        with self._cond:
            out, self._let_go = self._let_go, []
            return out

    def idle(self, timeout=None):
        """(A worker's call: the cover scan's pace, G1.) Wait up to `timeout` for nothing to be queued — a drag's hold
        and a busy store keep it waiting. -> True once idle, or the writer stopped (nothing more lands)."""
        end = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while (self._pending or self._copying) and not (self._stop or self._abandoned):
                left = None if end is None else end - time.monotonic()
                if left is not None and left <= 0:
                    return False
                self._cond.wait(WAIT_S if left is None else min(left, WAIT_S))
            return True

    def stopped(self):
        """W3.2 H (T2): True once the writer stopped (the quit, a language switch let it go) — what is still queued
        stays in the journal and lands at the next start; no answer comes for it here."""
        with self._cond:
            return bool(self._stop or self._abandoned)

    def hold(self):
        """A drag starts (E6): nothing new is applied until `release()`; the window's moves queue."""
        with self._cond:
            self._held = True
            if self._pending:
                self._journal_dirty = True
            self._cond.notify_all()

    def release(self):
        with self._cond:
            self._held = False
            self._cond.notify_all()

    def defer(self):
        """(The window's thread, at a press, before it gives its command.) What is queued waits for `go()` — the window
        calls it once it has painted the press — or `DEFER_MAX_S`: the writer's thread never takes Python's lock from
        the window's while it paints the press (Up next at 20,000 files: ~20 ms of the press's stretch was the two
        threads taking turns)."""
        with self._cond:
            self._defer_until = time.monotonic() + DEFER_MAX_S

    def go(self):
        """(Any thread.) The press is painted: what `defer` held back is written now."""
        with self._cond:
            if self._defer_until:
                self._defer_until = 0.0
                self._cond.notify_all()

    def replay(self):
        """At start: the journal's moves (a crash, or a quit that ran out of time) go first in the queue, applied by id;
        those whose items changed meanwhile are listed once. Nothing while the store can't be written (ask again: the
        mode is asked here when the kept one says no — once at the start, never per press)."""
        if not self._writable():
            try:
                self.opener.check()
            except Exception:
                return False
            if not self._writable():
                return False
        with self._cond:
            self._replay_due = True
            self._start()
            self._cond.notify_all()
        return True

    def start(self):
        """At open: the store's mode asked once here (`check()` never waits), then the thread."""
        try:
            self.opener.check()
        except Exception:
            pass
        with self._cond:
            self._start()
        return self

    def finish(self, deadline):
        """(The quit's worker.) Wait for the queue until `deadline` (monotonic), saying *Saving your moves…* while it
        waits; whatever is left stays in the journal. -> True when everything landed."""
        with self._cond:
            if self._stop:
                return not self._pending            # finished already: the journal is as that left it
            self._held = False
            self._defer_until = 0.0
            waiting = bool(self._pending or self._copying)
            self._cond.notify_all()
        if waiting:
            self._call(self.on_note, self.words["saving"])
        with self._cond:
            while (self._pending or self._copying) and time.monotonic() < deadline:
                self._cond.wait(min(0.05, max(0.0, deadline - time.monotonic())))
            left = bool(self._pending or self._copying)
            self._stop = True
            self._cond.notify_all()
        self._copier.close()                        # a copy still running finishes; its drop isn't queued (AD-2)
        if left:
            self._sync_journal(everything=True)
        thread = self._thread
        if thread is not None:
            thread.join(max(0.0, deadline - time.monotonic()))
        while True:                                 # Kura-JR: a refused journal write tried again until the deadline
            with self._cond:
                if self._owed is None or self._replay_due or time.monotonic() >= deadline:
                    break
                pause = max(0.0, min(self._owed_at, deadline) - time.monotonic())
            time.sleep(pause)                       # (the quit's worker: never the window's thread)
            if time.monotonic() < deadline:
                self._sync_journal(everything=False, again=True)     # (`_owed`: the write that was refused)
        return not left

    # --- queueing ------------------------------------------------------------------------------------------------- #
    def _put(self, cmd, check_mode=True):
        if check_mode and not self._writable():
            return None                             # E4: refused before it is painted
        with self._cond:
            if self._stop:
                return None
            cmd["seq"] = next(self._seq)
            self._pending.append(cmd)
            if (self._held or self._journalled or self._head_waits) and _journals(cmd):
                self._journal_dirty = True          # stuck already: the journal takes it at once — P-2-F: also when
                #                                     the head waiting on a busy store journals nothing (an Undo)
            self._start()
            self._cond.notify_all()
        return cmd["seq"]

    def _start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name=f"window-writer-{self.language}", daemon=True)
            self._thread.start()

    def _abandon(self):
        """(Tests: a crash.) The thread stops at its next look, leaving the queue and the journal as they are — and
        nothing writes the journal after this returns: a *saving…* timer still running (`_stuck`, on its own thread)
        finds the writer crashed (Kura-JR: a crash is every thread of it gone, as a real one)."""
        with self._cond:
            self._abandoned = True
            self._cond.notify_all()
        if self._thread is not None:
            self._thread.join(10)
        with self._jlock:                           # a journal write under way ends first
            pass

    # --- the thread ----------------------------------------------------------------------------------------------- #
    def _run(self):
        try:
            self._check()
            while True:
                job, cmd = self._next()
                if job == "exit":
                    break
                try:
                    if job == "replay":
                        self._load_journal()
                    elif job == "journal":
                        self._sync_journal(everything=True, fill=True)
                    elif job == "journal_again":
                        self._sync_journal(everything=False, again=True)     # (`_owed`: the refused write)
                    elif job == "check":
                        self._check()
                    else:
                        with window_idle.saving():      # HOLD-LANDING: the long background reads let it go first
                            window_idle.wait()          # Up next 2: a write starts while the window rests
                            self._attempt(cmd)
                except Exception as e:              # never dies: the command is let go with a note, the queue goes on
                    print(f"Window writer: {e!r}")
                    if cmd is not None:
                        cmd.setdefault("failed", f"{e}")
                        self._landed(cmd)
                        self._empty(cmd)
                        self._call(self.on_note, self.words["failed"].format(error=e))
                        self._call(self.on_reread)
        finally:
            try:
                self.opener.close()                 # this thread's handle (`StoreOpener.close`)
            except Exception:
                pass

    def _next(self):
        with self._cond:
            while True:
                if self._abandoned or self._stop:
                    return "exit", None
                if self._replay_due:
                    self._replay_due = False
                    return "replay", None
                now = time.monotonic()
                if self._owed is not None and now >= self._owed_at:
                    return "journal_again", None    # Kura-JR: a refused journal write, tried again (one write)
                blocked = self._held or now < self._retry_at or now < self._defer_until
                if self._pending and not blocked:
                    return "apply", self._pending[0]
                if self._journal_dirty and self._pending:
                    self._journal_dirty = False
                    return "journal", None
                if now - self._mode_at >= MODE_RECHECK_S:
                    return "check", None
                wait = WAIT_S
                if self._owed is not None:
                    wait = min(wait, self._owed_at - now)
                if not self._held and now < self._retry_at:
                    wait = min(wait, self._retry_at - now)
                if not self._held and now < self._defer_until:
                    wait = min(wait, self._defer_until - now)
                self._cond.wait(wait)

    def _check(self):
        self._mode_at = time.monotonic()
        try:
            self.opener.check()
        except Exception as e:
            print(f"Window writer: the store's mode couldn't be read: {e!r}")

    def _store(self):
        """(handle, busy): this thread's handle, or None with whether the store is only busy. The opener's answer read
        as one (`_state_of`); a store whose handle is gone by the time it is asked for (the opener's mode moved under
        it: another thread's look settling on the shared opener) is busy — asked again, never a refusal: a refusal lets
        the move go unwritten and unjournalled (LM11b, Up next 4)."""
        self._check()
        mode, reason = _state_of(self.opener)
        if mode == "store":
            h = self.opener.handle()
            return (h, False) if h is not None else (None, True)
        return None, reason == "busy"

    def _attempt(self, cmd):
        lib = _ls()
        cmd.setdefault("first_try", time.monotonic())
        store, busy = self._store()
        if store is None and not busy:
            mode, reason = _state_of(self.opener)
            reason = reason or mode
            cmd["refused"] = f"{reason}"
            self._landed(cmd)
            self._empty(cmd)
            self._call(self.on_note, self.words["read_only"].format(reason=reason))
            self._call(self.on_reread)
            self._numbers_resync()
            return
        self.attempts += 1
        written = _rows_written(store)
        timer = threading.Timer(self.saving_after, self._stuck, args=(cmd,))
        timer.daemon = True
        timer.start()
        try:
            if store is None:
                raise lib.StoreBusy("the library is busy")
            self._fill_seen(store)
            if cmd.get("end"):                      # the tier's end as it stands now (each attempt, a replay's too)
                cmd["after_id"] = self._tier_end(store, cmd)
            if cmd.get("replay"):
                verdict = self._changed_since(store, cmd)
                if verdict:
                    if verdict != "done":           # one that landed before the crash is let go quietly
                        self._replay_failed += 1
                    self._landed(cmd)
                    return
            elif cmd["op"] == "move" and not cmd.get("numbered"):
                cmd["numbered"] = (cmd["before_id"], cmd["after_id"])   # the numbers follow the drop once, before its
                self._numbers_move(cmd, store)                          # first write
            elif cmd["op"] == "place" and cmd["where"] in PLACED_TOP and not cmd.get("after") and \
                    not cmd.get("numbered"):
                cmd["numbered"] = (None, None)      # Up next · Goal's top: `Store.place` is a move to the tier's top —
                self._numbers_move(cmd, store, tier=PLACED_TOP[cmd["where"]])   # followed as one
            elif _follows_after(cmd) and not cmd.get("numbered") and self._numbers_expect(cmd):
                cmd["numbered"] = "after"           # a nudge, a place by its rule: followed from the store's own result
            self._apply(store, cmd)
            if cmd["op"] in ("undo", "start_over"):
                _drops_back(store)                  # Kura-NA: a skip undone here (inside this writer's own write)
        except lib.StoreBusy:
            self._busy(cmd)
        except lib.StoreReadOnly as e:
            cmd["refused"] = f"{e}"
            self._landed(cmd)
            self._empty(cmd)
            self._call(self.on_note, self.words["read_only"].format(reason=e))
            self._call(self.on_reread)
            self._numbers_resync()
            try:
                self.opener.close()                 # a store gone read-only: its handle let go, the mode asked again
            except Exception:
                pass
        except lib.sqlite3.DatabaseError as e:
            # REPAIR-4: a read met damage before anything was written: the press waits for the second look (this worker's
            # wait, ≤ 1 s) and is tried once more — one bad read loses nothing; a library marked by then refuses it as
            # any read-only one does, its row back as it was
            if cmd.get("doubted") or not lib.doubt(store.db_path, e) or                     _rows_written(store) != written:
                raise
            cmd["doubted"] = True
            lib.doubt_settled(store.db_path)
            self._busy(cmd)
        finally:
            timer.cancel()

    def _apply(self, store, cmd):
        lib = _ls()
        op = cmd["op"]
        if op == "undo":
            self._apply_undo(store, cmd, lib)
            return
        note = None
        try:
            if op == "move":
                change = store.move(cmd["ids"], cmd["tier"], before_id=cmd["before_id"], after_id=cmd["after_id"],
                                    in_order=not cmd.get("exact"))
            elif op == "nudge":
                change = store.nudge(cmd["ids"], cmd["direction"])
            elif op == "set_tier":
                change = store.set_tier(cmd["ids"], cmd["tier"])
            elif op == "finish":
                change = store.finish(cmd["ids"], keep_cards=cmd["keep_cards"])
            elif op == "set_watched":
                order = _order_version(store)       # W-1 (K-W4): a mark that moved what counts moved `order_version`
                change = store.set_watched(cmd["ids"], cmd["on"])
                cmd["counted"] = change is not None and _order_version(store) != order
            elif op == "set_options":
                self._set_options(store, cmd)
                return
            elif op == "insert_at":
                change, note = self._insert(store, cmd)
            elif op in ("remove", "restore"):
                change = self._remove(store, cmd) if op == "remove" else self._restore(store, cmd)
            elif op == "skip_folder":
                change = self._skip_folder(store, cmd)
            elif op == "register":                  # --- W3.2 B
                change = self._register(store, cmd)
            else:
                change = self._w32(store, cmd)
        except ValueError:
            if op != "move":
                raise
            change, note = self._nearest(store, cmd)
        if op == "insert_at":
            cmd["saved"] = True                     # its copies are the library's now (never sent to the trash)
            if change is not None:                  # what its Undo may send to the trash: the copies it made only
                change.copied = [_ls().library_rel(cmd["data_dir"], p) for p in cmd["copied"]]
                if not change.copied:               # nothing it copied (its files were in the tiers' folders, or rows
                    change = None                   # already): nothing its Undo could take back — never on the stack
        elif op in ("finish", "pin") and change is not None and cmd.get("follows") is not None:
            change.follows = cmd["follows"]         # the drop's Undo takes this one back first (AD-6)
            cmd["follows"].follow_up = change
        elif op == "import_finished":
            cmd["saved"] = True                     # its copies are the library's now (S2: else to the trash)
            cmd["changed"] = change is not None     # (the importer's answer: *Added N*, or nothing new — L1 S6)
            if change is not None:                  # what its Undo sends to the trash: the job's copies
                change.copied = [_ls().library_rel(store.data_dir, p) for p in cmd["copied"]]
        elif op == "restore" and change is not None:           # ... and a Put back's: every file it brought back
            change.copied = [r["rel_path"] for r in map(store.item, change.added) if r is not None]
        self._refresh_seen(store, cmd["ids"])
        self._refresh_before(store, cmd, change)
        shown = getattr(change, "show_order", False)   # Kura-EO: the store put it in its show's episode order (a place
        each = getattr(change, "show_sorted", False)    # or the block sorted), not as asked: the numbers follow the
        if cmd.get("numbered") == "after":          # store's place (they had the drop's) — a sorted block item by item
            cmd["followed"] = change is not None and note is None and self._numbers_follow(cmd, store, each=each)
        elif shown:                                 # — and the window's own order goes at once (`on_reread`): the
            cmd["followed"] = note is None and self._numbers_follow(cmd, store, each=each)   # store's view stands
        if shown:
            cmd["elsewhere"] = True
        stacked = not cmd.get("replay") and change is not None and not cmd.get("auto")   # B1: a background cover is
        if stacked:                                 # nobody's to undo. On the stack before it leaves the queue: while it
            with self._cond:                        # waits there `newest` says "not known" (review ITEM12 #3: never the
                self._undo.append(change)           # change before it, in the moment between)
        self._landed(cmd)
        if cmd.get("replay"):
            if change is not None:
                self._replay_applied += 1
        elif stacked:
            change.landed = _stamp(store)           # finish-pending: what its re-order must reach (the window waits)
            self._call(self.on_saved, change, cmd.get("label"))
        if note is not None:
            self._call(self.on_note, self.words[note])
        if cmd.get("left_out"):                     # (AD-4) never a silent drop
            names = ", ".join(cmd["left_out"])
            self._call(self.on_note, self.words["not_content"].format(names=names) if "not_content" in self.words
                       else self.words["failed"].format(error=names))
        if cmd.get("already"):                      # SRC K3: never a duplicate, and never a silent one
            titles = ", ".join(dict.fromkeys(cmd["already"]))
            self._call(self.on_note, self.words["already_in"].format(titles=titles) if "already_in" in self.words
                       else self.words["failed"].format(error=titles))
        if change is not None:
            self._call(self.after_commit, change, op)
        if cmd.get("renamed"):                      # a Put back that couldn't take its own name
            self._call(self.on_note, self.words["put_back_as"].format(names=", ".join(cmd["renamed"])))
        if change is None or note is not None or cmd.get("auto") or cmd.get("elsewhere"):
            if change is None:                  # W3.2 (S5): its ticket settles, others pending
                self._empty(cmd)
            self._call(self.on_reread)
        if op not in UNORDERED and not cmd.get("followed") and (
                op != "move" or change is None or note is not None or cmd.get("elsewhere") or
                cmd.get("numbered") not in (None, (cmd["before_id"], cmd["after_id"]))):
            self._numbers_resync()                  # (a tier's end that moved between the numbers and the write too)
        elif cmd.get("counted"):                    # W-1 (K-W4): a watched mark that moved what counts, only then
            self._counted()
        elif op == "set_watched" and change is not None:
            self._call(self.on_stone)               # JS-1: the report shows the stone though nothing counts anew

    def _w32(self, store, cmd):
        """W3.2's store commands, each one store call. -> the change, or None."""
        op, ids = cmd["op"], cmd["ids"]
        if op == "place":
            return store.place(ids, cmd["where"], after_id=cmd.get("after"))
        if op == "put_back":
            return store.put_back_finished(ids)
        if op == "start_over":                      # Mado-O (alpha 8)
            change = self._start_over(store, cmd)
            if change is not None:
                change.sources = list(cmd.get("changes") or ())     # SO-1: the Ignores its Undo gives a new change
            return change
        if op == "import_finished":
            return store.import_finished(cmd["paths"])
        if op == "relink":
            return store.relink(ids[0], cmd["path"])
        if op == "relink_many":
            left = []
            change = store.relink_many([tuple(p) for p in cmd["pairs"]], left_out=left)
            cmd["left"] = left if change is None else []   # alpha 5: why none was relinked (`_empty` hands it on);
            return change                                   # never set by a call that raised: a failure says no why
        if op == "its_new":
            store.its_new(cmd["path"])              # a sync's summary, no change: nothing to undo
            return None
        if op == "audiobook_answer":                # Hon (H-8): an answer kept, nothing to undo
            store.answer_audiobook(ids[0], cmd["yes"], key=cmd.get("key"))
            return None
        if op == "audiobook_pick":                  # a5-2: the pick, undone as one change
            return store.pick_audiobook_book(ids[0], cmd["path"], **({"replace": True} if cmd.get("replace") else {}))
        if op == "audiobook_no_book":               # a5-2: an answer kept, nothing to undo
            store.audiobook_no_book(ids[0])
            return None
        if op == "audiobook_keep":                  # Stage B: an answer kept, nothing to undo
            store.audiobook_keep_together(ids[0], cmd.get("key"))
            return None
        if op == "audiobook_separate":              # Stage B: undone as one change (a pick's Undo)
            return store.audiobook_separate(ids[0], key=cmd.get("key"))
        if op == "stop_source":                     # T6: None when it wasn't being read (a replay that landed)
            return store.stop_source(cmd["root"])
        if op == "link_video":
            from app.connect import link
            return link.link(store, ids[0], cmd["path"])
        if op == "pin":
            return store.pin(ids) if cmd["on"] else store.unpin(ids)
        if op == "keep_cards":
            return store.set_learning_order(ids, cmd["on"])
        if op == "ask_mining":
            return store.ask_mining(ids, cmd["on"])
        if op == "allow_again":                     # Kantan-B2
            return store.allow_again(cmd["words"])
        if op == "split":
            return store.split(cmd["piece_id"], ids[0])
        if op == "join":
            how = cmd.get("how") or ("titles" if cmd.get("titles") else "parts")     # LM11 (a P-LF-4 entry too)
            return store.join(cmd["piece_ids"], ahead=bool(cmd.get("ahead")), how=how)
        if op in ("group", "add_to_group"):                 # --- LM11
            return store.group(cmd["piece_ids"], cmd.get("item_ids") or ())
        if op == "ungroup":
            return store.ungroup(cmd["piece_id"])
        if op == "rename_piece":
            return store.rename_piece(cmd["piece_id"], cmd["title"])  # --- end LM11
        if op == "rename_work":                             # Kura-AB5: a book's own name
            return store.rename_work(cmd["work_id"], cmd["title"])
        if op == "merge_works":                             # LM11b fix round: the titles alone
            return store.merge_works(cmd["work_id"], cmd["work_ids"])
        if op == "set_media_type":
            return store.set_media_type(cmd["work_ids"], cmd["media_type"])
        if op == "set_seen_before":                         # SPOILER-SAFE (Q4)
            return store.set_seen_before(cmd["work_ids"], cmd["on"])
        if op == "set_cover":
            return store.set_cover(cmd["work_id"], cmd["source"], ref=cmd["ref"], path=cmd["path"],
                                   locked=cmd["locked"], unlock=bool(cmd.get("unlock")))
        if op == "forget_covers":                   # W3.2 Q7: the records first, then their files
            from app.services import covers_online
            sql = "SELECT cover_path FROM works WHERE cover_path LIKE 'cache:%'"
            named = {p for (p,) in store.conn.execute(sql + " AND cover_locked = 0")}
            store.forget_downloaded_covers()
            covers_online.drop_cached(named - {p for (p,) in store.conn.execute(sql)})
            return None
        raise ValueError(f"unknown command {op!r}")

    # --- the trash: Remove, Put back, their Undo ------------------------------------------------------------------ #
    def _remove(self, store, cmd, moved=None):
        """*Remove...*: under the store's write lock first (busy → StoreBusy before any file moves), each file to the
        trash (`trash_file`: its 30-day clock restarted; a missing item has none), then `Store.remove` in the same
        transaction; the files back where they were if anything fails. (The renames are quick: the lock is held for
        them, so nothing can change the rows between the look and the write.) `moved` (SO-1): a caller's list, inside
        its own write — the caller moves them back."""
        lib = _ls()
        own = moved is None
        moved = [] if own else moved
        try:
            with store._writing():
                trashed = {}
                # Kura-AB6: a *Replace* trashes only the parts the store replaces now (`replace_parts`, under this
                # lock) — never a part read since ⋯ opened (Finished or ✓ Done: kept, its copy where it is)
                ids = store.replace_parts(cmd["old_epub"])[0] if cmd.get("new_epub") else cmd["ids"]
                if cmd.get("untouched"):            # 鵜 Ukai's short watch: anything he did since wins
                    acted = {u[0] for u in cmd["untouched"] if store.acted_on(*u)}
                    ids = cmd["ids"] = [i for i in ids if i not in acted]
                    if not ids:
                        return None
                for item_id in ids:
                    row = store.item(item_id)
                    if row is None:
                        continue
                    to = _trash(lib, store, row["rel_path"], row if cmd.get("replay") else None,
                                taken=trashed.values(), since=cmd.get("at"))
                    if to:
                        trashed[item_id] = to
                        moved.append((_full(store, to), _full(store, row["rel_path"])))
                if cmd.get("new_epub"):                     # Kura-AB5: a new version's *Replace*
                    change = store.replace_book(cmd["new_epub"], cmd["old_epub"], trashed)
                    if change is None:
                        raise _ls().StoreConflict("the books changed since")     # (the files go back)
                    return change
                return store.remove(cmd["ids"], trashed)
        except BaseException:
            if own:
                _move_back(moved)
            raise

    def _skip_folder(self, store, cmd, moved=None):
        """K6: under the store's write lock, the refusal asked first (no file moves for a refused folder), then each
        item's copy under the folder to the trash, as `_remove` does, then `Store.skip_folder` in the same transaction;
        the files back where they were if anything fails. `moved`: as `_remove`'s."""
        lib = _ls()
        own = moved is None
        moved = [] if own else moved
        try:
            with store._writing():
                reason = store.skip_refused(cmd["path"])
                if reason:
                    raise lib.NotASource(reason)
                trashed = {}
                for item_id in store.items_under(cmd["path"]):
                    row = store.item(item_id)
                    to = (_trash(lib, store, row["rel_path"], row if cmd.get("replay") else None,
                                 taken=trashed.values(), since=cmd.get("at")) if row is not None else None)
                    if to:
                        trashed[item_id] = to
                        moved.append((_full(store, to), _full(store, row["rel_path"])))
                return store.skip_folder(cmd["path"], trashed)
        except BaseException:
            if own:
                _move_back(moved)
            raise

    # --- Mado-O (SO-1): *Start sorting over* brings the screen's Ignores back, and its Undo ignores them again ------ #
    def _start_over(self, store, cmd):
        """Under the store's write lock: the Ignores' files back from the trash first (`_from_trash`), then
        `Store.unsort` in the same transaction; a file whose row didn't come back (its folder read again meanwhile)
        goes back to the trash, and every file goes back if anything fails."""
        moved, mine = [], {}
        try:
            with store._writing():
                rel_paths = {}
                for rec in cmd["placed"]:
                    if rec.get("kind") == "remove":
                        ids = [t for t in rec.get("trash_ids") or () if isinstance(t, int)]
                        for row in store.trash_rows(ids):
                            mine[row["id"]] = []
                            rel_paths.update(self._from_trash(store, [row], cmd, mine[row["id"]]))
                            moved += mine[row["id"]]
                change = store.unsort(cmd["placed"], rel_paths=rel_paths)
                left = [r["id"] for r in store.trash_rows(list(mine)) if not r["restored_at"]]
                for trash_id in left:               # its row stayed in the trash: so does its file (and no note)
                    gone = {os.path.basename(back) for back, _was in mine[trash_id]}
                    if cmd.get("renamed"):
                        cmd["renamed"] = [n for n in cmd["renamed"] if n not in gone]
                    _move_back(mine[trash_id])
                return change
        except BaseException:
            cmd.pop("renamed", None)
            _move_back(moved)
            raise

    def _undo_start_over(self, store, change, cmd):
        """The Undo of a Start over that brought Ignores back: under the write lock, the placements back where the sort
        had them (`Store.undo`), then each Ignore given again as it was (its folder skipped / its titles removed, their
        files to the trash: `_skip_folder` / `_remove`) — one transaction; every file back if anything fails. Each
        Ignore's own change is then the new one (`_replaced`): the screen's Undo of it takes that back."""
        lib = _ls()
        moved, made = [], []
        try:
            with store._writing():
                out = store.undo(change) if change.items else None     # (per title: one moved since stays)
                for ign in change.ignored:
                    now = store.check(ign["ids"]).items
                    ids = [i for i in ign["ids"] if now.get(i) == change.version]   # untouched since the reset
                    new = None
                    if ids and ign.get("folder") and len(ids) == len(ign["ids"]) and \
                            set(store.items_under(ign["folder"])) == set(ids):
                        try:
                            new = self._skip_folder(store, {"path": ign["folder"]}, moved)
                        except lib.NotASource:      # (skipped above it, or no source now: its titles alone)
                            new = None
                    if ids and new is None:         # the folder holds more now (a new episode): its titles alone
                        new = self._remove(store, {"ids": ids}, moved)
                    made.append((ign.get("of"), new))
                if not any(new for _of, new in made) and not getattr(out, "items", None):
                    raise lib.UndoRefused("every title changed since")      # nothing put back: *Can't undo*
        except BaseException:
            cmd.pop("renamed", None)
            _move_back(moved)
            raise
        sources = getattr(change, "sources", None) or ()
        with self._cond:
            for of, new in made:
                old = next((c for c in sources if c.version == of), None)
                if old is not None and new is not None:
                    self._replaced[old] = new
                    for k, c in enumerate(self._undo):      # Ctrl+Z reaches the new one where the old one stood
                        if c is old:
                            self._undo[k] = new
        return out

    def _from_trash(self, store, rows, cmd, moved):
        """A Put back's file half (Undo of a remove, `restore`), under the caller's write lock: each row's file back
        from the trash (`put_back`: never over a file; a taken name comes back as `name_1.ext`, named in a note; one
        the trash purged brings its row back missing); each move added to `moved`, for `_move_back`. -> {trash_id:
        rel}."""
        lib = _ls()
        rel_paths = {}
        for row in rows:
            if row["restored_at"] or not row["trashed_path"]:
                continue
            back, _note = lib.put_back(store.data_dir, row["trashed_path"], row["rel_path"])
            if back:
                rel_paths[row["id"]] = back
                moved.append((_full(store, back), _full(store, row["trashed_path"])))
                if back != row["rel_path"]:
                    cmd.setdefault("renamed", []).append(back.rsplit("/", 1)[-1])
        return rel_paths

    def _restore(self, store, cmd):
        """Put back from the trash by trash ids: under the write lock, the files first, then `Store.restore`; the files
        back to the trash if it refuses (a row put back meanwhile, its name an item's again)."""
        moved = []
        try:
            with store._writing():
                rel_paths = self._from_trash(store, store.trash_rows(cmd["trash_ids"]), cmd, moved)
                return store.restore(cmd["trash_ids"], rel_paths)
        except BaseException:
            cmd.pop("renamed", None)
            _move_back(moved)
            raise

    def _undo_removed(self, store, change, cmd):
        """Undo a remove: its rows are in the trash, so what it checks is theirs (a row put back meanwhile is
        skipped). Under the write lock, the files back first, then the rows where they stood (`Store.undo`:
        `restore`); the files back to the trash if the store refuses."""
        lib = _ls()
        moved = []
        try:
            with store._writing():
                rel_paths = self._from_trash(store, store.trash_rows(change.trash_ids), cmd, moved)
                out = store.undo(change, rel_paths=rel_paths)
                if _refused(change, out):
                    raise lib.UndoRefused("every row was put back meanwhile")
                return out
        except BaseException:
            cmd.pop("renamed", None)
            _move_back(moved)
            raise
    def _set_options(self, store, cmd):
        """Settings' store lines, written (never on the Undo stack: the row is where it is changed back). Nothing to
        change (the line there already) or a write: the reader looks again, and the numbers when the Soon line moved
        rows between NOW and Soon."""
        moved = False
        changes = []                                # --- P4.1 L2 (row 4.1.14): what was written, for `after_commit`
        if cmd.get("soon_line") is not None:
            changes.append(store.set_soon_line(cmd["soon_line"]))
            moved = changes[-1] is not None
        counted = False
        if cmd.get("mine_line") is not None or cmd.get("keep_watched") is not None or \
                cmd.get("side_by_side") is not None:
            order = _order_version(store) if cmd.get("keep_watched") is not None or \
                cmd.get("side_by_side") is not None else None
            changes.append(store.set_library_options(mine_line=cmd.get("mine_line"),
                                                     keep_watched=cmd.get("keep_watched"),
                                                     side_by_side=cmd.get("side_by_side")))
            counted = order is not None and changes[-1] is not None and _order_version(store) != order   # W-1
            # Kyou-A: side by side can move rows across the Soon line (both titles stay above it)
            moved = moved or (counted and cmd.get("side_by_side") is not None)
        if moved:                                   # the rows it moved changed tier: the moves queued behind it
            with self._cond:                        # compare against what it left (a crash's replay keeps them)
                later = {i for c in itertools.islice(self._pending, 1, None) for i in c.get("ids") or ()}
            self._refresh_seen(store, later)
        self._landed(cmd)
        self._call(self.on_reread)
        # --- P4.1 L2 (row 4.1.14): a line moved logs the files that crossed it (`entered_mine_line` / `left_…`), as a
        # move does: Connect is told after it as after any write (the shell's `connect_after_commit` kicks it)
        for change in changes:
            if change is not None:
                self._call(self.after_commit, change, "set_options")
                break
        # --- end P4.1 L2
        if counted:                                 # W-1 (K-W4): the option moved what counts
            self._counted()
        elif moved:
            self._numbers_resync()

    def _nearest(self, store, cmd):
        """The anchor is gone or left the tier: the nearest neighbour the window named that is still in the tier, else
        the top of the tier. -> (change, the note's key)."""
        ids, tier = set(cmd["ids"]), cmd["tier"]
        if cmd.get("end"):                          # the end moved since it was read: its end again, no note
            cmd["after_id"] = self._tier_end(store, cmd)
            try:
                return store.move(cmd["ids"], tier, after_id=cmd["after_id"], in_order=not cmd.get("exact")), None
            except ValueError:
                pass
        for anchor, side in cmd.get("near") or ():
            if anchor in ids:
                continue
            try:                                    # one gone or out of the tier too: ValueError, nothing written
                if side == "before":
                    return store.move(cmd["ids"], tier, before_id=anchor, in_order=not cmd.get("exact")), "nearest"
                return store.move(cmd["ids"], tier, after_id=anchor, in_order=not cmd.get("exact")), "nearest"
            except ValueError:
                continue
        return store.move(cmd["ids"], tier, in_order=not cmd.get("exact")), "top"

    def _tier_end(self, store, cmd):
        """The last item of the command's tier that it doesn't move (`Store.ids`: one indexed read), or None — the top
        of an empty tier is its end."""
        moving = set(cmd["ids"])
        rest = [i for i in store.ids(cmd["tier"]) if i not in moving]
        return rest[-1] if rest else None

    # --- an Explorer drop ----------------------------------------------------------------------------------------- #
    def _copy_then_queue(self, cmd):
        """(The copier's thread.) The drop's files into the content folder, then the drop into the writer's queue — not
        once the writer has stopped (the quit): its copies stay whole in the folder (AD-2, see JOURNALLED). A copy that
        fails lets the drop go with a note, its copies to the trash."""
        try:
            data_dir = getattr(self.opener, "data_dir", None)
            if data_dir is None:
                raise ValueError("the library's folder isn't known")
            self._copy_in(data_dir, cmd)
        except Exception as e:
            print(f"Window writer: a dropped file couldn't be copied: {e!r}")
            self._trash_copies(cmd)
            with self._cond:
                self._copying -= 1
                self._cond.notify_all()
            self._call(self.on_note, self.words["failed"].format(error=e))
            self._call(self.on_reread)
            return
        with self._cond:
            self._copying -= 1
            if not self._stop and not self._abandoned:
                self._pending.append(cmd)
                self._start()
            self._cond.notify_all()

    def _copy_in(self, data_dir, cmd):
        """The dropped files into the content folder, `Library/<name>/` (SRC K3: a place is the store's alone; + Add's
        tier folder of a show becomes the same show's folder there), once, before the drop is queued: content files
        only (the disk sync's rule; a shortcut, a video, a folder are left out and named in a note); never over a file
        (an identical one is the file already there; another comes in as `name (2).ext`); one already in a
        tier's folder or the content folder left where it is (one elsewhere in the data folder — its trash — is copied
        in); one whose bytes are a live item's file's (size first, then sha256) not added, its title in `already` (K3,
        SRC-7: never a duplicate). `copied`: the files made here (the trash's, if the command is let go). `origins`
        (K21): {copy: where it came from} for each file from outside the data folder (`_origin_of`), unless the
        command's `origin` is off (a pasted text)."""
        import filecmp
        lib = _ls()
        folder = lib.FOLDER_OF_TIER.get(cmd["tier"])
        if folder is None:
            raise ValueError(f"files can't be dropped into {cmd['tier']!r}")
        cmd["data_dir"] = data_dir
        cmd["started_at"] = lib._now()              # a sync that meets a copy made: the command takes the row over
        walked = {lib.path_key(f) for f in lib.WALK_FOLDERS}               # the folders the disk sync walks
        out, made, left, already, origins, listings = [], [], [], [], {}, {}
        into = cmd.get("into") or [None] * len(cmd["files"])          # --- W3.2 Q3: + Add's folders
        rels = {p: lib.library_rel(data_dir, p) for p in cmd["files"]}
        inside = {p: r for p, r in rels.items() if r is not None and lib.path_key(r.split("/", 1)[0]) in walked}
        own = (_rows_held(self.language, data_dir, list(inside.values())) or {}) if inside else {}
        # K3: an outside file, or one under a walked folder that is no item's own (K3 fix N3: the kept-out hato file,
        # an unused copy) — its bytes checked; an item's own file (or any, when the store can't be read) is placed
        held = _held_bytes(self.language, data_dir, [p for p in rels if p not in inside or
                                                     not own.get(lib.path_key(inside[p]), True)])
        firsts, sizes = {}, {}                      # N4: one file of two with the same bytes in this drop
        for p in cmd["files"]:
            if p not in inside and p not in held and os.path.isfile(p):
                sizes.setdefault(os.path.getsize(p), []).append(p)
        try:
            for path, sub in zip(cmd["files"], into):
                if not os.path.isfile(path) or not lib.is_content_name(path):
                    left.append(os.path.basename(os.path.normpath(path)))       # (AD-4)
                    continue
                if path in held:                    # K3: already in the library, by its bytes
                    already.append(held[path][1] or os.path.basename(path))
                    continue
                rel = lib.library_rel(data_dir, path)
                if rel is not None and lib.path_key(rel.split("/", 1)[0]) in walked:   # (AD-11: not the trash)
                    out.append(path)
                    continue
                if len(sizes.get(os.path.getsize(path), ())) > 1:
                    first = firsts.setdefault(lib.sha256_of(path), path)
                    if first != path:
                        already.append(os.path.basename(first))
                        continue
                parts = _in_library(_into(sub, folder, walked, lib), path, lib)
                dest = os.path.join(data_dir, *parts, os.path.basename(path))
                try:                                # K21: before it is read
                    st = os.stat(path) if rel is None and cmd.get("origin", True) else None
                except OSError:                     # H16: no origin, the file still added
                    st = None
                if os.path.exists(dest) and filecmp.cmp(path, dest, shallow=False):
                    out.append(dest)
                else:
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    dest = _copy_whole(path, dest)
                    made.append(dest)
                    out.append(dest)
                if st is not None:
                    try:
                        origins[dest] = _origin_of(path, st, dest, parts, lib, listings,
                                                   video=(cmd.get("videos") or {}).get(path))
                    except OSError as e:            # H16: recording where it came from never stops the add
                        print(f"+ Add: where {os.path.basename(path)} came from isn't kept ({e!r})")
        finally:
            cmd["copied"] = made
        cmd["files"] = out
        cmd["origins"] = origins
        cmd["left_out"] = left
        cmd["already"] = already

    def _insert(self, store, cmd):
        """`Store.insert_at` beside the anchor; gone or out of the tier → beside the nearest surviving `near`
        neighbour, else the top of the tier (with neither anchor: the top, as asked). -> (change, the note's key)."""
        lib = _ls()
        if not cmd["files"]:
            return None, None
        anchor = cmd["before_id"] if cmd["before_id"] is not None else cmd["after_id"]
        if anchor is not None:
            tries = [(anchor, cmd["before_id"] is not None, None)]
            tries += [(a, side == "before", "nearest") for a, side in cmd.get("near") or () if a != anchor]
            for a, before, note in tries:
                item = store.item(a)
                if item is None or item["tier"] != cmd["tier"]:
                    continue
                try:
                    return store.insert_at(cmd["files"], a, before=before, started_at=cmd["started_at"],
                                           origins=cmd.get("origins")), note
                except lib.StoreConflict:           # gone between the look and the write
                    continue
        change = store.insert(cmd["files"], cmd["tier"], "top", started_at=cmd["started_at"], origins=cmd.get("origins"))
        return change, None if anchor is None else "top"

    def _trash_copies(self, cmd, unlisted=False):
        """A drop or an import let go (read-only, an error): the copies it made go to the trash, never left for a sync
        to place (a drop's) or invisible in Finished's folder (an import's: never walked). `unlisted` (a replayed
        import let go, W3.2 H): only the copies the store holds no row for — one that landed before the crash and
        was changed since is the user's listed file; a store that can't be read at all keeps them all (never a guess)."""
        lib = _ls()
        data_dir = cmd.get("data_dir") or getattr(self.opener, "data_dir", None)
        copied = list(cmd.get("copied") or ())
        if unlisted and copied:
            held = _rows_held(self.language, data_dir, [lib.library_rel(data_dir, p) for p in copied])
            if held is None:
                print("Window writer: a replayed import's copies were kept: the library couldn't be read")
                return
            copied = [p for p in copied if not held.get(lib.path_key(lib.library_rel(data_dir, p) or ""))]
        for path in copied:
            try:
                lib.trash_file(data_dir, lib.library_rel(data_dir, path))
            except OSError as e:
                print(f"Window writer: a dropped file's copy couldn't go to the trash: {e!r}")

    def _undo_added(self, store, change, ok):
        """Undo an Add: the files it brought in to the trash first, then the rows; the files put back if the store
        refuses. An Explorer drop: its own copies and their rows only (a file that was in the data folder already
        stays where it is, row and all: a sync would add it back, AD-10). The Finished importer's: its job's copies
        (`copied`) and their rows, its moved rows back; a file it listed where it was keeps its new row (Finished isn't
        walked: that row is all that lists it — W3.2 H C2). A Put back (`restore`): every file it brought back, back to
        the trash."""
        import copy
        lib = _ls()
        copied = {lib.path_key(r) for r in getattr(change, "copied", ()) if r}
        trashed, moved, mine = {}, [], []
        try:
            for item_id in ok:
                row = store.item(item_id)
                if row is None or lib.path_key(row["rel_path"]) not in copied:
                    continue                        # a file it didn't copy keeps its row: a sync would add it back
                mine.append(item_id)
                to = _trash(lib, store, row["rel_path"])
                if to:
                    trashed[item_id] = to
                    moved.append((_full(store, to), _full(store, row["rel_path"])))
            only = change
            if change.kind != "import_finished":
                if not mine:
                    raise lib.UndoRefused("none of its copies is left to undo")
                only = copy.copy(change)            # its own copies' rows only (AD-10)
                only.added = mine
            elif set(change.added or ()) - set(mine):
                if not mine and not change.items:   # W3.2 H (C2): a file it listed where it was keeps its row — never
                    raise lib.UndoRefused("nothing of it is left to undo")  # walked, its row is all that lists it
                only = copy.copy(change)
                only.added = [i for i in change.added if i in mine]
            out = store.undo(only, trashed_paths=trashed)
            if out is None or _refused(change, out):
                raise lib.UndoRefused("nothing was undone")
            return out
        except BaseException:
            _move_back(moved)
            raise

    def _undo_read_finished(self, store, change):
        return take_back_read(store, change)

    def _apply_undo(self, store, cmd, lib):
        change = cmd.get("change")
        if change is None:
            with self._cond:
                change = cmd["change"] = self._undo[-1] if self._undo else None
        asked = change
        with self._cond:                            # SO-1: an Ignore a Start over's Undo gave again: its new change
            if change is not None:
                change = cmd["change"] = self._latest(change)
        if change is None:
            self._landed(cmd)
            return
        refused = False
        order = _order_version(store) if change.kind in COUNTING else None    # W-1 (K-W4)
        then = getattr(change, "follow_up", None)   # the cards' choice made after this drop (AD-6): undone first
        tried = False                               # the choice's undo asked: it leaves the stack (else it stays there)
        try:
            if change.kind == "remove":             # its rows are in the trash: what it checks is theirs
                self._undo_removed(store, change, cmd)
                ok, changed = None, ()
            elif change.kind == "read_finished":    # FINISHED-VIDEOS E8: the read taken back whole, never by version
                self._undo_read_finished(store, change)
                ok, changed = None, ()
            elif getattr(change, "ignored", None):  # SO-1: a Start over that brought Ignores back
                self._undo_start_over(store, change, cmd)
                ok, changed = None, ()
            else:
                ok, changed = store.undo_check(change)
            if changed:
                refused = True
            elif ok is not None:
                if then is not None:                # nothing left of it to undo (its cards put back meanwhile) is no
                    tried = True                    # reason to leave the drop
                    self._undo_one(store, then)
                if change.kind in ("insert", "insert_at", "import_finished", "restore"):
                    self._undo_added(store, change, ok)
                else:
                    refused = self._undo_one(store, change)
        except (lib.StoreConflict, lib.UndoRefused):
            refused = True
            cmd.pop("renamed", None)
        with self._cond:
            for done in (change, then if tried else None, asked if asked is not change else None):
                if done is None:                    # (a drop refused first: its choice stays undoable)
                    continue
                try:
                    self._undo.remove(done)
                except ValueError:
                    pass
        first = getattr(change, "follows", None)
        if first is not None and getattr(first, "follow_up", None) is change:
            first.follow_up = None                  # undone on its own (Ctrl+Z): the drop's Undo is the drop's alone
        self._landed(cmd)
        if refused:
            self._empty(cmd)
            self._call(self.on_note, self.words["cant_undo"])
        else:
            change.landed = _stamp(store)           # finish-pending: now the undo's own (its re-order is owed in turn)
            self._call(self.on_undone, change, cmd.get("label"))
            self._call(self.after_commit, change, "undo")
            if cmd.get("renamed"):
                self._call(self.on_note, self.words["put_back_as"].format(names=", ".join(cmd["renamed"])))
            if order is None:
                self._numbers_resync()
            elif _order_version(store) != order:    # W-1 (K-W4): a watched mark's undo, only when it moved what counts
                self._counted()
            else:                                   # JS-1: ... else the report still drops its stone
                self._call(self.on_stone)
        self._call(self.on_reread)

    def _undo_one(self, store, change):
        """`Store.undo` of a change other than an Add. -> True when it was refused (nothing written)."""
        if change.kind in ("finish", "put_back_finished") and not change.items and \
                not _still_set(store, change.status):
            return True                             # only its cards' choice, and every value changed since: nothing
        if change.kind in ("set_cover", "set_media_type") and not _works_as_set(store, change.works["fields"]):
            return True                             # one of the title's values changed since: a cover's record is one
        return _refused(change, store.undo(change))

    def _busy(self, cmd):
        with self._cond:
            self._retry_at = time.monotonic() + self.retry
            self._head_waits = True                 # P-2-F: stuck whatever the head is (`_put`)
        if time.monotonic() - cmd["first_try"] >= self.saving_after:
            self._stuck(cmd)
        else:
            self._sync_journal(everything=True)

    def _stuck(self, cmd):
        """`cmd` has waited `saving_after`: its rows read *saving…* and everything queued is journalled. Called by the
        attempt's timer (its own thread) or after a busy answer; nothing once `cmd` has landed. `on_saving` is told under
        the queue's lock, so True and False reach the window in the order they happened — and after the journal is
        written: a row that reads *saving…* survives a crash."""
        with self._cond:
            if not any(c is cmd for c in self._pending):
                return
        self._sync_journal(everything=True)
        with self._cond:
            if not self._saving and any(c is cmd for c in self._pending):
                self._saving = True
                self._call(self.on_saving, True)

    def _empty(self, cmd):
        """`cmd` landed as nothing — nothing to change, refused, failed, an Undo refused: its label, if any, told
        through `landed_empty` (W3.2 S5: its ticket settles while others wait; finish-pending FP-A1: only such a
        command's press ends at a reread). Before the `on_reread` that follows it. A `relink_many` that relinked none
        hands its label (a window's ticket) the pairs it left out and why (`left`, alpha 5): its "ended" says why."""
        if cmd.get("left") and hasattr(cmd.get("label"), "left"):
            cmd["label"].left = cmd["left"]
        if cmd.get("label") is not None:
            with self._cond:
                self._let_go.append(cmd["label"])
                del self._let_go[:-64]

    def _landed(self, cmd):
        """The head is done with (saved, let go or refused): out of the queue and out of the journal; a move the numbers
        followed ahead of the store, landed for them too (`Numbers.landed`)."""
        if cmd.pop("numbers_ahead", False) and self.numbers is not None:
            try:
                self.numbers.landed()
            except Exception as e:
                print(f"Window writer: the numbers couldn't be told a move landed: {e!r}")
        with self._cond:
            if self._pending and self._pending[0] is cmd:
                self._pending.popleft()
                self._head_waits = False            # P-2-F: the next head hasn't met a busy store yet
            else:
                try:
                    self._pending.remove(cmd)
                except ValueError:
                    pass
            replay_done = cmd.get("replay") and not any(c.get("replay") for c in self._pending)
            if self._saving:
                self._saving = False
                self._call(self.on_saving, False)
            self._cond.notify_all()
        with self._jlock:                           # S1: a journal write under way (the timer's) has said what the
            with self._cond:                        # file holds — this command too, perhaps — before it is asked
                journalled = cmd["seq"] in self._journalled
        if cmd["op"] in ("insert_at", "import_finished") and not cmd.get("saved") and not cmd.get("replay"):
            self._trash_copies(cmd)                 # (a replay's may be rows already: the copies stay)
        elif cmd["op"] == "import_finished" and not cmd.get("saved"):
            self._trash_copies(cmd, unlisted=True)  # W3.2 H: a replay's — only the copies with no row
        if journalled:
            self._sync_journal(everything=False)
        if replay_done:
            self._replay_finished()
        answer = cmd.pop("answer", None)
        if answer is not None:
            self._call(answer, cmd)

    # --- the journal (04 §4.5: queued moves survive a crash) ------------------------------------------------------ #
    def _sync_journal(self, everything, fill=False, again=False):
        """Write the journal: every journalable command queued (`everything`), or only those it already holds (an entry
        leaving it); none left → the file goes. `again`: Kura-JR's retry of a refused one (else a new write: its own
        `JOURNAL_RETRY_S` tries if it is refused)."""
        if not self.journal_file or self._replay_due:
            return                                  # a crash's journal is read before anything is written over it
        with self._jlock:
            if self._abandoned:
                return                              # (tests: a crashed writer writes nothing more, `_abandon`)
            with self._cond:
                owed, self._owed = self._owed, None     # Kura-JR: this write is the refused one's too
                if not again:
                    self._owed_tries = 0
                everything = everything or bool(owed)
                if everything:
                    keep = [c for c in self._pending if _journals(c)]
                else:
                    keep = [c for c in self._pending if c["seq"] in self._journalled]
                if everything and not fill and owed is None and {c["seq"] for c in keep} == self._journalled:
                    return                          # the file holds these already (a busy store asked again)
            if fill and keep:
                store, _busy = self._store()
                if store is not None:
                    self._fill_seen(store)
            token = os.urandom(8).hex()
            try:
                if keep:
                    _write_json(self.journal_file, {"version": JOURNAL_VERSION, "language": self.language,
                                                    "token": token, "pending": [_entry(c) for c in keep]})
                elif os.path.exists(self.journal_file):
                    _patiently(os.remove, self.journal_file)
            except OSError as e:
                print(f"Window writer: the journal couldn't be written: {e!r}")
                self._refused(everything, keep)
                return
            self._on_disk = (token, [c["seq"] for c in keep]) if keep else (None, [])
            self._owed_tries = 0
            _drop(_landed_path(self.journal_file))  # its note on the file before (if any) no longer holds
            with self._cond:
                self._journalled = {c["seq"] for c in keep}
                if everything and any(_journals(c) and c["seq"] not in self._journalled for c in self._pending):
                    self._journal_dirty = True      # P-2 (M13): given while this write was under way (`_put` saw no
                    self._cond.notify_all()         # journal yet): journalled at once, never at the next ask

    def _refused(self, everything, keep):
        """Kura-JR: a journal write refused past `_patiently`'s tries. Tried again after the next pause of
        `JOURNAL_RETRY_S` (none left: given up, in the log); and the entries of the file as it stands whose commands are
        done with since (landed, let go) are told to its `.landed` note now — a new file beside it, which the hold on
        the journal doesn't touch — so a start after a crash, or after the give-up, never replays them."""
        with self._cond:
            if self._owed_tries < len(JOURNAL_RETRY_S):
                self._owed = everything
                self._owed_at = time.monotonic() + JOURNAL_RETRY_S[self._owed_tries]
                self._owed_tries += 1
                self._cond.notify_all()
            else:
                print(f"Window writer: the journal stayed refused after {self._owed_tries} more tries: left as it is "
                      f"(its .landed note says what of it landed)")
            waiting = {c["seq"] for c in self._pending}
        token, seqs = self._on_disk
        landed = [n for n, s in enumerate(seqs) if s is None or s not in waiting]
        if token and landed:
            try:
                _write_json(_landed_path(self.journal_file), {"version": JOURNAL_VERSION, "token": token,
                                                              "landed": landed})
            except OSError as e:
                print(f"Window writer: the journal's .landed note couldn't be written: {e!r}")

    def _load_journal(self):
        path = self.journal_file
        if not path or not os.path.exists(path):
            if path:
                _drop(_landed_path(path))           # a note whose journal went after all
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            entries = data["pending"] if data.get("version") == JOURNAL_VERSION else []
            cmds = [_from_entry(e) for e in entries]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"Window writer: the journal couldn't be read, set aside: {e!r}")
            try:
                os.replace(path, path + ".bad")
            except OSError:
                return                              # (still there: its note stays with it for the next start)
            _drop(_landed_path(path))
            return
        landed = _landed_of(path, data.get("token"))    # Kura-JR: those the run before saw land (its note)
        with self._jlock, self._cond:               # (`_on_disk` is the journal writes' own: under their lock)
            seqs = []
            for n, cmd in enumerate(cmds):
                cmd["seq"] = None if n in landed else next(self._seq)
                seqs.append(cmd["seq"])
            cmds = [c for c in cmds if c["seq"] is not None]
            self._on_disk = (data.get("token"), seqs)
            self._pending.extendleft(reversed(cmds))
            self._journalled |= {c["seq"] for c in cmds}
            self._replay_failed = self._replay_applied = 0
            self._cond.notify_all()
        if not cmds:
            self._sync_journal(everything=False)    # (all landed: the file and its note go, nothing replayed)

    def _replay_finished(self):
        failed, applied = self._replay_failed, self._replay_applied
        self._replay_failed = self._replay_applied = 0
        if failed:
            self._call(self.on_note, self.words["crash_one"] if failed == 1 else
                       self.words["crash_many"].format(n=failed))
        if failed or applied:
            self._call(self.on_reread)
            self._numbers_resync()

    def _fill_seen(self, store):
        """Each queued command's items as they stand (`Store.check`: their `changed_in`), read once, the first time the
        thread meets it: what a replay compares against. One the journal holds without them is written again."""
        with self._cond:
            todo = [c for c in self._pending if _journals(c) and c.get("seen") is None]
        for cmd in todo:
            items = store.check(cmd["ids"]).items
            cmd["seen"] = [[i, items.get(i)] for i in cmd["ids"]]
            if cmd["op"] in GUARDED and not cmd.get("replay"):
                cmd["before"] = _as_queued(store, cmd)
        with self._cond:
            if any(c["seq"] in self._journalled for c in todo):
                self._journal_dirty = True

    def _refresh_seen(self, store, ids):
        """A command landed: the commands queued behind it that touch its items compare against what it left (a move
        made twice before a crash is the user's own, never a change "meanwhile")."""
        ids = set(ids)
        with self._cond:
            later = [c for c in itertools.islice(self._pending, 1, None) if c.get("seen") and ids & set(c["ids"])]
        if not later:
            return
        try:
            now = store.check(list(ids)).items
        except Exception as e:                      # the command itself was saved: never reported as failed
            print(f"Window writer: what a saved command left couldn't be read: {e!r}")
            return
        for cmd in later:
            cmd["seen"] = [[i, now.get(i) if i in ids else v] for i, v in cmd["seen"]]

    def _refresh_before(self, store, cmd, change=None):
        """A command landed: the GUARDED commands queued behind it that touch its items, titles or pieces take what it
        left as their *as queued* (the user's own two clicks are never a change "meanwhile"); one the journal holds is
        written again. LM11 G6: the pieces its rows left and entered (`change.repieced`, the settling step's) are what
        it touched too — a move out of a group, then Rename group / Ungroup / a drop onto it, replay as his."""
        keys = _keys(cmd) | {("p", p) for _i, old, new in getattr(change, "repieced", None) or ()
                             for p in (old, new) if p is not None}
        with self._cond:
            later = [c for c in itertools.islice(self._pending, 1, None) if "before" in c and keys & _keys(c)]
        if not later:
            return
        try:
            for c in later:
                c["before"] = _as_queued(store, c)
        except Exception as e:                      # the command itself was saved: never reported as failed
            print(f"Window writer: what a saved command left couldn't be read: {e!r}")
            return
        with self._cond:
            if any(c["seq"] in self._journalled for c in later):
                self._journal_dirty = True

    def _changed_since(self, store, cmd):
        """A replayed command whose items changed since it was queued (or are gone); a Put back's, a trash row put back
        meanwhile (or purged from the table); a GUARDED one's titles, statuses, pieces or paths no longer as queued.
        -> True (listed once), "done" (it landed before the crash: what it writes is there — let go quietly), or
        False (applied)."""
        if cmd["op"] == "restore" and cmd.get("trash_ids"):
            rows = store.trash_rows(cmd["trash_ids"])
            if len(rows) != len(set(cmd["trash_ids"])):
                return True
            if all(r["restored_at"] for r in rows):
                return "done"                       # W3.2 H (C3): put back before the crash, as this command leaves it
            if any(r["restored_at"] for r in rows):
                return True
        if cmd["op"] == "remove" and _removed(store, _replace_ids(store, cmd)):
            return "done"                           # W3.2 H (C3): its rows in the trash already, as it leaves them
        if cmd["op"] == "start_over":               # Mado-O: none still where the screen put it (as it leaves them)
            now = store.check(cmd["ids"]).items
            waiting = [t for rec in cmd.get("placed") or () if rec.get("kind") == "remove" for t in rec.get("trash_ids")
                       or ()]                       # SO-1: an Ignore still in the trash is still to bring back
            if not any(now.get(it["id"]) == rec["version"] for rec in cmd.get("placed") or () for it in rec["items"]) \
                    and not any(not r["restored_at"] for r in store.trash_rows(waiting)):
                return "done"
        if cmd["op"] == "skip_folder" and store.skip_refused(cmd["path"]) == _ls().SKIP_ALREADY:
            return "done"                           # K6: the folder (or one holding it) skipped already, as it leaves
        seen = cmd.get("seen")
        if seen is not None:
            now = store.check([i for i, _v in seen]).items      # `changed_in` is never NULL: None is gone
            if any(now.get(i) != v for i, v in seen):
                return True
        if cmd["op"] in GUARDED and cmd.get("before") is not None:
            if _done(store, cmd):
                return "done"
            return _as_queued(store, cmd) != cmd["before"]
        return False

    # --- the numbers ---------------------------------------------------------------------------------------------- #
    def _numbers_move(self, cmd, store, tier=None):
        if self.numbers is None:
            return
        try:                                        # W-1: `order`, the tier's ids from this thread's handle (read only
            self.numbers.after_move(cmd["ids"], tier or cmd["tier"], before_id=cmd.get("before_id"),   # for an anchor
                                    after_id=cmd.get("after_id"), order=lambda tier: store.ids(tier),  # they don't hold)
                                    aside=lambda ids: _set_aside(store, ids), landing=cmd)
        except Exception as e:
            print(f"Window writer: the numbers couldn't follow the move: {e!r}")

    def _counted(self):
        """W-1 (K-W4): a write moved what counts (a watched mark, its undo, *Keep studying watched episodes*): the
        numbers asked again, as after a move that changes the order, and `on_counted` (the window asks the indexer,
        so the Rarity preview follows)."""
        self._numbers_resync()
        self._call(self.on_counted)

    def _numbers_expect(self, cmd):
        """A command whose result only the store knows (a nudge, a place by its rule): the numbers told before its
        write that the order is about to move without them (`Numbers.expect`: on its way until it lands). -> whether
        they were (a provider without `expect` asks again after the write, as before)."""
        expect = getattr(self.numbers, "expect", None)
        if expect is None:
            return False
        try:
            expect(cmd)
            return True
        except Exception as e:
            print(f"Window writer: the numbers couldn't be told a move is coming: {e!r}")
            return False

    def _numbers_follow(self, cmd, store, each=False):
        """(After the write, before it lands.) The numbers follow the block to where the store put it — its tier and
        the item just before it there (none: the tier's top), as a move: the one rule that every command moving the
        order is followed once, never worked out again whole (a nudge was a full re-plan of 20,000 files at each
        Alt+↑ / ↓). `each` (Kura-EO 3.0.16): one item at a time in the store's order, each after the one before — the
        engine keeps a block's own relative order, and the store may have sorted the block by episode. -> True when
        followed (else the numbers compare after the write, as before)."""
        try:
            at = _placed(store, cmd["ids"])
            if at is None:
                return False
            tier, block, prev = at
            if each and len(block) > FOLLOW_EACH_MOST:
                return False                        # a long sorted block: compared once after the write instead
            for part in ([[i] for i in block] if each and len(block) > 1 else [block]):
                self.numbers.after_move(part, tier, after_id=prev, order=lambda t: store.ids(t),
                                        aside=lambda ids: _set_aside(store, ids))
                prev = part[-1]
            return True
        except Exception as e:
            print(f"Window writer: the numbers couldn't follow the store's move: {e!r}")
            return False

    def _numbers_resync(self):
        if self.numbers is not None:
            try:
                self.numbers.resync()
            except Exception as e:
                print(f"Window writer: the numbers couldn't be asked again: {e!r}")

    def _call(self, callback, *args):
        try:
            callback(*args)
        except Exception as e:                      # a listener's fault never stops the writer
            print(f"Window writer: a listener failed: {e!r}")


PLACED_TOP = {"top": "now", "goal": "goal"}
#   `place` targets that are `Store.move` to the tier's very top (`Store._tier_top`; never Soon's: the slot below the
#   Soon line): the numbers follow them before the write, as a move (Up next at 20,000 files: else each was a full
#   re-plan after it, the reader's view of the save waiting on the numbers)
UNORDERED = ("set_watched", "pin", "keep_cards", "ask_mining", "set_cover", "set_media_type", "split",
             "forget_covers", "ungroup", "rename_piece", "merge_works", "stop_source", "allow_again", "rename_work",
             "set_seen_before")
#   commands that never change the order: the numbers aren't asked again after them — W-1 (K-W4): but a watched mark
#   that moved `order_version` (it changed what counts) is (`_counted`)
COUNTING = ("set_watched",)
#   W-1 (K-W4): the changes whose undo asks the numbers again only when it moved `order_version` (else a status write)


def _stamp(store):
    """finish-pending: the store's versions just after a change (or its undo) committed — {epoch, order_version,
    pins_version}, one meta read. Its Anki half has landed once the host's re-order records `planned_order_version` /
    `planned_pins_version` this far (`Store.record_planned`); the window's press waits for that. None: unreadable."""
    try:
        v = store.versions()
        return {k: v.get(k, 0) for k in ("epoch", "order_version", "pins_version")}
    except Exception:
        return None


def _state_of(opener):
    """An opener's (mode, reason) read as one answer (`StoreOpener.state`; a stand-in without it: its two
    attributes)."""
    state = getattr(opener, "state", None)
    return state() if state is not None else (opener.mode, getattr(opener, "reason", None))


def _rows_written(store):
    """How many rows this thread's handle has written, ever (a stand-in's: 0): a command that wrote is never tried again."""
    return getattr(getattr(store, "conn", None), "total_changes", 0)


def _follows_after(cmd):
    """The commands whose place only the store's rule decides (`Store.nudge`'s group jumps, Soon's slot below its line,
    after-show, a place after an anchor — which falls back to the top when it left Current): the numbers follow them
    from the store's result, after the write (`Writer._numbers_follow`)."""
    return cmd["op"] == "nudge" or (cmd["op"] == "place" and (cmd.get("where") in ("soon", "after-show") or
                                                               cmd.get("after") is not None))


def _placed(store, ids):
    """(tier, the block in the store's order, the item just before it in that tier or None at its top): where `ids`
    stand now — two short reads. None: none of them is there."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return None
    q = ",".join("?" * len(ids))
    rows = store.conn.execute(f"SELECT id, tier, ord FROM items WHERE id IN ({q})", ids).fetchall()
    if not rows:
        return None
    tiers = [r[1] for r in rows]                    # the block's tier: where most of it is (each tier's `ord` is its
    tier = max(dict.fromkeys(tiers), key=tiers.count)  # own: never compared across tiers)
    block = [r[0] for r in sorted((r for r in rows if r[1] == tier), key=lambda r: (r[2], r[0]))]
    first = next(r for r in rows if r[0] == block[0])
    prev = store.conn.execute("SELECT id FROM items WHERE tier = ? AND (ord < ? OR (ord = ? AND id < ?)) "
                              "ORDER BY ord DESC, id DESC LIMIT 1", (tier, first[2], first[2], first[0])).fetchone()
    return tier, block, prev[0] if prev is not None else None


def _versions_of(store):
    """The store's versions (one meta read; `state_version` moves with every write), or None when unreadable: equal
    twice, nothing was written between the two reads."""
    try:
        return tuple(sorted(store.versions().items()))
    except Exception:
        return None


def _order_version(store):
    """The store's `order_version` (one meta read): a status write that moved it moved what counts (W-1)."""
    return store.versions().get("order_version")


def _refused(change, out):
    """An undo that wrote nothing: no answer, or a status undo that restored nothing. A finish: no row put back and
    every one of its values skipped — the store doesn't hand a finish's restored values back, but its notes count what
    it skipped, its rows' and its values' (AD-15). A tier change or a move that carries values (out of Finished: its
    cards back in the order, its stones cleared) is undone the same way, so it is read the same way."""
    if out is None:
        return True
    if change.kind in ("finish", "put_back_finished") or (change.kind in ("set_tier", "move") and change.status):
        return not out.items and _skips(out) - len(change.items) >= len(_values(change.status))
    if change.kind == "remove":                     # every row put back meanwhile (a skip's folder row: read again)
        return not out.restored and not getattr(out, "folder_dropped", False) \
            and not getattr(out, "replaced_back", False)    # Kura-AB7: a Replace's rest undone (its parts put back first)
    if change.kind == "restore":
        return not out.trash_ids                    # every row it put back changed since
    if change.kind == "stop_source":
        return not getattr(out, "roots", None)      # T6 (A4): read again meanwhile — the value check wrote nothing
    if change.kind == "allow_again":
        return not getattr(out, "made_rows", None)  # Kantan-B2: every word made again meanwhile
    if change.kind == "import_finished":
        return _skips(out) >= len(change.items) + len(change.added)
    if change.kind == "read_finished":              # FINISHED-VIDEOS E8: nothing of it left (taken out meanwhile)
        return not out.items and not getattr(out, "roots", None) and not getattr(out, "unlinked", 0)
    if change.kind in ("split", "join", "ungroup"):
        return _skips(out) >= len(change.pieces["items"])
    if change.kind == "rename_piece":               # LM11: renamed again since
        return _skips(out) > 0
    if change.kind == "relink":                     # every item it pointed (one, or `relink_many`'s) skipped
        return _skips(out) >= len(getattr(change, "relinks", None) or [change.relink])
    if change.kind == "register":                   # one item: its undo skipped it (`link_video`'s is a register)
        return _skips(out) > 0
    return bool(change.status and not out.status)


def _values(status):
    """A change's status values as its undo counts them: a watched mark's date goes with its mark, never skipped on its
    own (Kura-WD: `Store._undo_status`)."""
    return [s for s in status if s[1] != "watched_at"]


def _skips(out):
    """How many an undo's notes say it skipped (the store's "N item(s) changed since …")."""
    n = 0
    for note in getattr(out, "notes", None) or ():
        head = str(note).split(" ", 1)[0]
        if head.isdigit() and "changed since" in str(note):
            n += int(head)
    return n


def _stacks(cmd):
    """Can `cmd`, queued, change the Undo stack as it lands (go on it, or take one off it)? Never a background write
    (`auto`), a replay, a download's registration or Settings' store lines (`_set_options`): what Ctrl+Z takes stays
    the newest saved behind them (`Writer.newest`)."""
    return not (cmd.get("auto") or cmd.get("replay")) and cmd["op"] not in ("register", "set_options")


def _journals(cmd):
    """Whether `cmd` goes in the journal: one the user gave (never an undo, a drop's copy, a background cover)."""
    return cmd["op"] in JOURNALLED and not cmd.get("auto")


def _keys(cmd):
    """What a command touches, for `_refresh_before`: its items, titles and pieces."""
    out = {("i", i) for i in list(cmd.get("ids") or ()) + list(cmd.get("item_ids") or ())}
    out |= {("w", w) for w in cmd.get("work_ids") or ()} | {("p", p) for p in cmd.get("piece_ids") or ()}
    if cmd.get("work_id") is not None:
        out.add(("w", cmd["work_id"]))
    if cmd.get("piece_id") is not None:
        out.add(("p", cmd["piece_id"]))
    return out


STATUS_OF = {"pin": "pinned", "keep_cards": "in_learning_order", "ask_mining": "mine_asked"}
COVER_FIELDS = ("cover_source", "cover_ref", "cover_path", "cover_locked")


def _as_queued(store, cmd):
    """What a GUARDED command touches as it stands (JSON's shapes: lists): each item's status and `feed_in` (a status
    write moves no `changed_in`; `feed_in` moves with every write the row's view sees — a pin undone since too), each
    title's fields and `feed_in`, each piece's items, each path's row and tier."""
    op = cmd["op"]
    with store._reading():
        if op in STATUS_OF:
            out = []
            for i in cmd["ids"]:
                row = store.item(i)
                out.append([i, row[STATUS_OF[op]], row["feed_in"]] if row is not None else [i, None, None])
            return out
        if op in ("set_cover", "set_media_type"):
            cols = COVER_FIELDS if op == "set_cover" else ("media_type", "media_type_by")
            out = []
            for w in ([cmd["work_id"]] if op == "set_cover" else cmd["work_ids"]):
                row = store._work_row(w)
                out.append([w] + ([row["feed_in"]] + [row[c] for c in cols] if row is not None else [None]))
            return out
        if op == "merge_works":                            # LM11b: each title's `feed_in` and name (gone: None)
            out = []
            for w in [cmd["work_id"]] + list(cmd["work_ids"]):
                row = store._work_row(w)
                out.append([w] + ([row["feed_in"], row["title"]] if row is not None else [None]))
            return out
        if op in ("join", "group", "add_to_group"):
            out = [[p, [i for (i,) in store.conn.execute("SELECT id FROM items WHERE piece_id = ? ORDER BY id",
                                                          (p,))]] for p in cmd["piece_ids"]]
            for i in cmd.get("item_ids") or ():             # LM11: each episode's piece
                row = store.item(i)
                out.append([i, row["piece_id"] if row is not None else None])
            return out
        if op in ("ungroup", "rename_piece"):              # LM11: the piece's kind, name and rows
            row = store.conn.execute("SELECT kind, title FROM pieces WHERE id = ?", (cmd["piece_id"],)).fetchone()
            return [cmd["piece_id"], list(row) if row else None,
                    [i for (i,) in store.conn.execute("SELECT id FROM items WHERE piece_id = ? ORDER BY id",
                                                      (cmd["piece_id"],))]]
        held = store.check(paths=cmd["paths"]).keys                 # import_finished
        out = []
        for key in sorted(held):
            row = store.item(held[key]) if held[key] is not None else None
            out.append([key, held[key], row["tier"] if row is not None else None])
        return out


def _replace_ids(store, cmd):
    """A Remove's ids as it leaves them — for a *Replace* (Kura-AB6) without the ones the store keeps now (read since
    ⋯ opened: `replace_parts`' kept, still live), so a landed Replace replays as landed."""
    if not cmd.get("new_epub"):
        return cmd["ids"]
    with store._reading():
        kept = set(store.replace_parts(cmd["old_epub"])[1])
    return [i for i in cmd["ids"] if i not in kept]


def _removed(store, ids):
    """Whether every item of a Remove is out of the items and in the trash table, not put back: it landed."""
    with store._reading():
        for i in ids:
            if store.item(i) is not None or not store.conn.execute(
                    "SELECT 1 FROM trash WHERE item_id = ? AND restored_at IS NULL LIMIT 1", (i,)).fetchone():
                return False
    return bool(ids)


def _done(store, cmd):
    """Whether what a GUARDED command writes is there already (it landed before the crash, its entry left behind)."""
    op = cmd["op"]
    with store._reading():
        if op in STATUS_OF:
            rows = [store.item(i) for i in cmd["ids"]]
            if op == "keep_cards":
                return all(r is not None and r["in_learning_order"] == (1 if cmd["on"] else 0) for r in rows)
            return all(r is not None and (r[STATUS_OF[op]] is not None) == bool(cmd["on"]) for r in rows)
        if op == "set_cover":
            row = store._work_row(cmd["work_id"])
            return row is not None and (row["cover_source"], row["cover_ref"], row["cover_path"],
                                        bool(row["cover_locked"])) == (cmd["source"], cmd["ref"], cmd["path"],
                                                                       bool(cmd["locked"]))
        if op == "set_media_type":
            rows = [store._work_row(w) for w in cmd["work_ids"]]
            return all(r is not None and r["media_type"] == cmd["media_type"] for r in rows)
        if op == "join":
            others = cmd["piece_ids"][1:]
            return bool(others) and not any(store.conn.execute("SELECT 1 FROM items WHERE piece_id = ? LIMIT 1",
                                                               (p,)).fetchone() for p in others)
        if op == "merge_works":                            # LM11b: no file left in any of the others
            others = [w for w in cmd["work_ids"] if w != cmd["work_id"]]
            return bool(others) and not any(store.conn.execute("SELECT 1 FROM items WHERE work_id = ? LIMIT 1",
                                                               (w,)).fetchone() for w in others)
        if op in ("group", "add_to_group"):                # LM11: everything it names in one piece, as it asks (G7):
            parts = [e[1] for e in cmd["before"] if isinstance(e[1], list)]     # side by side, part after part
            part = {i: n for n, ids in enumerate(parts) for i in ids}
            part.update((i, len(parts)) for i in cmd.get("item_ids") or () if i not in part)
            rows = [store.item(i) for i in part]
            if not rows or any(r is None for r in rows) or len({r["piece_id"] for r in rows}) != 1:
                return False
            order = [part.get(i) for (i,) in store.conn.execute("SELECT id FROM items WHERE piece_id = ? "
                                                                "ORDER BY tier, ord, id", (rows[0]["piece_id"],))]
            named = [n for n in order if n is not None]
            first = next(k for k, n in enumerate(order) if n is not None)
            return order[first:first + len(named)] == named and named == sorted(named)
        if op == "ungroup":
            return not store.conn.execute("SELECT 1 FROM pieces WHERE id = ? AND kind = 'group'",
                                          (cmd["piece_id"],)).fetchone()
        if op == "rename_piece":
            row = store.conn.execute("SELECT title FROM pieces WHERE id = ?", (cmd["piece_id"],)).fetchone()
            return row is not None and row[0] == ((cmd["title"] or "").strip() or None)
        held = store.check(paths=cmd["paths"]).keys                 # import_finished: every file in Finished
        rows = [store.item(i) if i is not None else None for i in held.values()]
        return all(r is not None and r["tier"] == "graduated" for r in rows)


def _rows_held(language, data_dir, rels):
    """W3.2 H: {path_key: whether the store holds a row for it} for each rel (None: not in the data folder),
    through a `mode=ro` look — a store gone read-only is read too, nothing written. -> None when it can't be read."""
    import pathlib
    import sqlite3
    lib = _ls()
    try:
        db_path = lib.library_db_path(language, data_dir)
        if not os.path.exists(db_path):
            return None
        conn = sqlite3.connect(pathlib.Path(db_path).as_uri() + "?mode=ro", uri=True, timeout=1.0)
    except (sqlite3.Error, OSError, ValueError):
        return None
    try:
        out = {}
        for rel in rels:
            if rel is not None:
                key = lib.path_key(rel)
                out[key] = conn.execute("SELECT 1 FROM items WHERE rel_key = ? LIMIT 1", (key,)).fetchone() is not None
        return out
    except sqlite3.Error as e:
        lib.doubt(db_path, e)
        return None
    finally:
        conn.close()


def _held_bytes(language, data_dir, paths):
    """K3 (SRC-7): {path: (item_id, title)} for each of `paths` whose bytes a live item's file holds — the sizes read
    through a `mode=ro` look (as `_rows_held`), the files hashed after it (`library_store.holding`). {} when the store
    can't be read: the drop goes on as before (a duplicate then is the user's to remove)."""
    import pathlib
    import sqlite3
    lib = _ls()
    files = []
    for p in paths:
        try:
            files.append((p, os.stat(p).st_size))
        except OSError:
            continue
    if not files:
        return {}
    try:
        db_path = lib.library_db_path(language, data_dir)
        if not os.path.exists(db_path):
            return {}
        conn = sqlite3.connect(pathlib.Path(db_path).as_uri() + "?mode=ro", uri=True, timeout=1.0)
    except (sqlite3.Error, OSError, ValueError):
        return {}
    try:
        rows = lib.same_size_items(conn, [s for _p, s in files])
    except sqlite3.Error as e:
        lib.doubt(db_path, e)
        return {}
    finally:
        conn.close()
    return lib.holding(data_dir, files, rows)


def _works_as_set(store, fields):
    """Whether every title value a change set still holds it. The store's value check (`_undo_works`) goes field by
    field, silently: a cover chosen again since would come back half (another's path, the old source) — so a title's
    change undoes whole or not at all (E21)."""
    for work_id, column, _old, new in fields:
        row = store._work_row(work_id)
        if row is None or row[column] != new:
            return False
    return True


def _still_set(store, status):
    """Whether any of a change's status values still holds what the change set (the store's value check, §6.11)."""
    for item_id, column, _old, new in status:
        row = store.item(item_id)
        if row is not None and row[column] == new:
            return True
    return False


def _copy_whole(src, dest):
    """`src` copied to `dest`, or `name (2).ext`, `name (3).ext`, … — the first free (the importer's `_unique_path`) —
    never over a file: written into `<name>.part`, created exclusively, then renamed without overwriting; a name taken
    meanwhile (another program writing into the folder) steps to the next (AD-12). A sync never meets half a file (a
    `.part` isn't a content name), and a copy that fails removes its part (AD-3). -> the path made."""
    import shutil
    base, ext = os.path.splitext(dest)
    n = 1
    while True:
        name = dest if n == 1 else f"{base} ({n}){ext}"
        n += 1
        if os.path.exists(name):
            continue
        part = name + PART
        try:
            f = open(part, "xb")
        except FileExistsError:
            continue
        try:
            with f, open(src, "rb") as s:
                shutil.copyfileobj(s, f)
            shutil.copystat(src, part)
            _ls()._rename_no_overwrite(part, name)
        except FileExistsError:
            _remove_part(part)
            continue
        except BaseException:
            _remove_part(part)
            raise
        return name


def _into(sub, folder, walked, lib):
    """(W3.2 Q3) The parts of the folder a file is copied into: `sub` (relative to the data folder, inside a folder the
    disk sync walks, never above it, never under hato's drop folder — its files read as hato's), else the tier's own
    `folder`."""
    if not sub:
        return [folder]
    parts = [p for p in sub.replace("\\", "/").split("/") if p and p != "."]
    if not parts or ".." in parts or any(":" in p for p in parts) or lib.path_key(parts[0]) not in walked or \
            lib.path_key("/".join(parts) + "/").startswith(lib.path_key(lib.HATO_FOLDER + "/")):
        raise ValueError(f"files can't be copied into {sub!r}")
    return parts


def _origin_of(path, st, copy, parts, lib, listings=None, video=None):
    """(K21) Where a file + Add or a drop copied in came from, for its origin record (`Store._add_origins`): the
    original's absolute path, its size and time (`st`, taken before it was read), the sha256 of the bytes copied (the
    copy's), the show its `Library` folder names, and the video beside the original with its name, found as Connect's
    `runner.beside` finds it (a listing and a stat: the video is never opened; `listings`: the add's own, so each
    folder is listed once per add, H6). `video`: the one the user picked for it (alpha 8), when it is still there.
    An OSError is the caller's: no origin, the add goes on (H16)."""
    from app.connect import runner
    f = {"origin": os.path.abspath(path), "size": st.st_size, "mtime_ns": st.st_mtime_ns,
         "sha256": lib.sha256_of(copy), "show": "/".join(parts[1:])}
    video = video if video and os.path.isfile(video) else runner.beside(path, listings=listings)
    if video:
        f.update(video_path=os.path.abspath(video), video_size=os.path.getsize(video))
    return f


def _in_library(parts, path, lib):
    """(SRC K3) Where a new copy goes: the content folder, never a tier's — `parts` from `_into` with its tier folder
    swapped for `Library` (a show's folder there is the same show: the store groups `Library/<show>` with its tier
    twin); a tier folder alone (loose files) gives the file's show (`show_of_name`), else the content folder itself —
    never the name of the folder it was dragged from (K3 fix R5: `01.srt` from Downloads is no show "Downloads"); the
    store's rule (K4) makes such a loose file a title of its own."""
    if lib.path_key(parts[0]) == lib.path_key(lib.CONTENT_FOLDER):
        return parts
    if len(parts) > 1:
        return [lib.CONTENT_FOLDER] + parts[1:]
    from app.extract import clean_name
    show = clean_name(lib.show_of_name(os.path.basename(os.path.normpath(path))) or "")
    return [lib.CONTENT_FOLDER, show] if show else [lib.CONTENT_FOLDER]


def _full(store, rel):
    return os.path.join(store.data_dir, *rel.split("/"))


def _trash(lib, store, rel, row=None, taken=(), since=None):
    """A row's file to the trash before its row goes (`trash_file`), or StoreConflict when the file is there but isn't
    Surasura's to move (SRC K1a.6: a copy a folder link leads out of the data folder) — never a row dropped with its
    file left for the next sync to add again. `row` (a REPLAYED Remove's or Skip's, never a live one: a file deleted
    by hand is no file of the trash's): no file where the store has it available is a crash between the renames and
    the commit — its copy is in the trash already (H7; `taken`: the copies this command holds already; `since`: when
    the command was queued, `_queued_at()`)."""
    to = lib.trash_file(store.data_dir, rel)
    if to is None and lib.trash_refused(store.data_dir, rel):
        raise lib.StoreConflict(f"that file isn't Surasura's to move: {rel}")
    if to is None and row is not None and row.get("availability") != "missing":
        to = _trashed_before(store, row, set(taken), since)
    return to


def _drops_back(store):
    """Kura-NA: the hato files a skip kept out, let in once that skip is gone (an Undo, a Start over: `Store.undo` runs
    inside this writer's own write, so the store's own call waits for this one) — after the command's write, each in
    its own (`Store.let_drops_back`). Never the command's failure: a file not let in now is tried at the next call."""
    let = getattr(store, "let_drops_back", None)
    if let is None:
        return
    try:
        let()
    except Exception as e:
        print(f"Window writer: a skip's kept-out hato files weren't let in yet: {e!r}")


def _queued_at():
    """The time as `trash_file` stamps a trashed file's name (local, to the second): a Remove's or a Skip's, when it is
    queued (H7: its replay takes no older copy)."""
    return time.strftime("%Y%m%d%H%M%S")


def _trashed_before(store, row, taken, since=None):
    """H7: a Remove or a Skip moves each file to the trash, then the store commits. Killed between the two, the
    journal replays the command and finds no file: its copy is in `.trash/` with no row naming it, so no Undo could
    reach it. -> that copy (".trash/<name>"): the oldest named as `trash_file` names this file
    (`<base>_<stamp>[_n]<ext>`) with the row's size — and the bytes its record holds, when it has one — that no trash
    row and no other file of this command holds, and never stamped before the command was queued (`since`: a file of
    its name that another path left in the trash is older); None when there is none. ⭐ PROVISIONAL: its name, its
    time, its size, its bytes and no row of its own make it this file (the trash keeps no time of the file's own).
    Oldest first, in the order `trash_file` made them (`_1` before `_10`): a command's items replay in the order they
    were renamed, so two of one name and size each get their own. Its purge clock restarted (a kill may have come
    between the rename and the stamp)."""
    trash = os.path.join(store.data_dir, ".trash")
    base, ext = os.path.splitext(os.path.basename(row["rel_path"]))
    named = re.compile(re.escape(base) + r"_\d{14}(?:_\d{1,4})?" + re.escape(ext) + r"\Z", re.IGNORECASE)
    try:
        names = [n for n in os.listdir(trash) if named.match(n)]
    except OSError:
        return None
    if not names:
        return None
    held = {r["trashed_path"] for r in store.trash_rows() if r.get("trashed_path")} | taken
    shas = {o.sha256 for o in store.origins(items=[row["id"]]).values() if o.sha256 and not o.version}
    def made(n):                                         # (stamp, its _n): the order trash_file made them
        tail = n[len(base) + 1:len(n) - len(ext)]
        return tail[:14], int(tail[15:] or 0)
    for name in sorted(names, key=made):
        rel, full = f".trash/{name}", os.path.join(trash, name)
        if rel in held or (since and made(name)[0] < since):
            continue
        try:
            if row.get("size") is not None and os.path.getsize(full) != row["size"]:
                continue
            if shas and _ls().sha256_of(full) not in shas:
                continue
        except OSError:
            continue
        _ls().restart_trash_clock(full)
        return rel
    return None


def take_back_read(store, change):
    """FINISHED-VIDEOS E8: a finished folder's read taken back — the writer's (its toast's Undo) and the look's own
    (*Stop adding*, a look failing after the add: `SourceLooks._add`, in its own library): what it took in
    (`Store.finished_items`) — each copy in the data folder to the trash first (a waiting video's row has none; the
    videos in the folder are never touched), then the store's one command on exactly those (`change.ids`, F3: one a
    look took in meanwhile stays, its copy with it); the files put back if it refuses."""
    lib = _ls()
    trashed, moved = {}, []
    try:
        items = store.finished_items(change)
        change.ids = list(items)
        for item_id, rel in items.items():
            to = _trash(lib, store, rel)
            if to:
                trashed[item_id] = to
                moved.append((_full(store, to), _full(store, rel)))
        out = store.undo(change, trashed_paths=trashed)
        if _refused(change, out):
            raise lib.UndoRefused("nothing was undone")
        return out
    except BaseException:
        _move_back(moved)
        raise
    finally:
        change.ids = None                            # (asked again: read again)


def _move_back(moved):
    """The file moves of a command the store refused, undone newest first: [(where it is now, where it was)]."""
    for src, dst in reversed(moved):
        try:
            os.rename(src, dst)
        except OSError as e:
            print(f"Window writer: a file couldn't go back where it was: {e!r}")


def _remove_part(path):
    try:
        os.remove(path)
    except OSError as e:
        print(f"Window writer: a half-made copy couldn't be removed: {e!r}")


def _entry(cmd):
    out = {k: cmd[k] for k in ("op", "ids") if k in cmd}
    for k in KEPT:
        if k in cmd:
            out[k] = cmd[k]
    return out


def _from_entry(entry):
    if entry.get("op") not in JOURNALLED or not isinstance(entry.get("ids"), list):
        raise ValueError(f"not a journal entry: {entry!r}")
    cmd = dict(entry, replay=True, label=None)
    cmd.setdefault("before_id", None)
    cmd.setdefault("after_id", None)
    cmd.setdefault("near", [])
    return cmd


def _write_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    try:
        _patiently(os.replace, tmp, path)
    except OSError:
        try:                                        # Kura-JR: the file refused (held): no half-step left beside it
            os.remove(tmp)
        except OSError:
            pass
        raise


def _landed_path(journal_file):
    """Kura-JR: the journal's `.landed` note (`window_pending_<lang>.landed.json`: it moves with its journal, the
    install's `window_pending_*.json` row): {"version", "token": the journal's, "landed": its entries' indexes}."""
    base, ext = os.path.splitext(journal_file)
    return f"{base}.landed{ext or '.json'}"


def _landed_of(journal_file, token):
    """The indexes of the journal's entries its note says landed — none when there is no note, it is damaged, or it
    speaks of another journal (another token: a file written since)."""
    try:
        with _patiently(open, _landed_path(journal_file), "r", -1, "utf-8") as f:
            note = json.load(f)
        if not token or note.get("version") != JOURNAL_VERSION or note.get("token") != token:
            return set()
        return {n for n in note["landed"] if type(n) is int}       # (never a bool: a damaged note's `true`)
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"Window writer: the journal's .landed note couldn't be read, so it counts for nothing: {e!r}")
        return set()


def _drop(path):
    """A file let go if it is there; a refusal only logged (the next write, or the next start, tries again)."""
    try:
        if os.path.exists(path):
            _patiently(os.remove, path)
    except OSError as e:
        print(f"Window writer: {os.path.basename(path)} couldn't be removed: {e!r}")


def _patiently(call, *args):
    """A file call Windows refuses while another program (a virus scanner, an indexer) holds the file a moment: tried
    again for up to ~0.1 s."""
    for _ in range(JOURNAL_TRIES - 1):
        try:
            return call(*args)
        except PermissionError:
            time.sleep(0.01)
    return call(*args)


# ------------------------------------------------------------------------------------------------------------------ #
# The numbers at the drop (RP-6)
# ------------------------------------------------------------------------------------------------------------------ #

TitleAnswer = namedtuple("TitleAnswer", "new before kept plan key data_dir rel")     # Hover-W: `Numbers.words`


class Numbers:
    """The reader's numbers provider over the plan engine. `opener`: `StoreOpener`'s shape (its handle is opened on this
    provider's own worker); `plan_file`: the plan (default: the results folder's); `check(plan, store)`: the caller's
    full staleness verdict — None when current, else the reason (the replan host's `plan_engine.check` with the run
    signature's parts; it stats every file, so it runs here, on the worker); `on_change()`: a new version (the reader's
    `refresh`); `log(line)`: why *N new* stops or starts following the order, each time that changes (the app's log).
    `freeze_gc` (the window process's, as its reader's; E-L2W): a load runs with Python's collector paused through the
    reader's one switch (`library_reader.pause_gc`) and freezes what it built after — at 20,000 files the plan read
    and the engine set off full collections that held the window's thread 50-100 ms.
    """

    def __init__(self, opener, language="ja", plan_file=None, check=None, on_change=None, log=None, marked=None,
                 freeze_gc=False):
        self.opener = opener
        self._marked = marked                       # Kotoba-K: language -> the marked words (word_marks.left_out)
        self._gc_switch = None                      # E-L2W: the reader's one switch, when a load is paused + frozen
        if freeze_gc:                               # (`_load`; imported here, never at the load's start: a load
            from app.services import library_reader  # allocates nothing before its pause)
            self._gc_switch = library_reader
        self._log = log or _nothing
        self.language = language
        self.plan_file = plan_file
        self._check = check
        self._on_change = on_change or _nothing
        self.on_figures = _nothing                  # STATS-WAITS: () after `on_change` (`Services._numbers_moved`)
        self._lock = threading.Lock()
        self.version = 0
        self._table = {}
        self._engine = None
        self._plan_key = None
        self._why = "not read yet"
        self._seeded = None                         # the start's cached figures, the last shown until the first load
        #                                             (`seed`): a plan read out of date keeps them (`_kept`)
        self._shown = None                          # Hover-W: (engine, plan key) whose *N new* the rows show — the
        #                                             live one, or the last one while its figures are kept (faded)
        self._data_dir = None                       # the library's data folder, as the store last said (`words`)
        self._changed = {}                          # version -> the item ids it changed (None: all)
        self._ahead = 0                             # moves the engine followed (`after_move`) not landed in the store
        #                                             yet (`landed`): the store's order is behind the engine's meanwhile
        self._moves = 0                             # moves followed, ever (a resync's read of the order outlived by one)
        self._put_off = False                       # a resync came while one was on its way: run once none is
        self._owed = self._asking = False           # a read found no store to read (`ask_again`); it is asked again now
        self._again_at = 0.0                        # ... and not before this (`MODE_RECHECK_S` apart)
        self._at = None                             # the store's versions the engine was last found to follow
        self._growth = {}                           # Kura-GS: {item_id: {kind: snapshot}} — the % hover's line
        self._asked = False                         # OPEN-RACE: a load was asked (`load`) ...
        self._first = threading.Event()             # ... and has answered (`wait_first`)
        self.worker = Worker(f"window-numbers-{language}", tier=window_idle.T1)
        self.renumbered = 0                         # full passes (tests)

    def __call__(self):
        with self._lock:
            return self.version, self._table

    numbers = __call__

    def plan_key(self):
        """W3.2 (S2): the plan file as last read ((mtime, size), None without one) — moves with a Generate, never with a
        drop (the version does): New arrivals asks its numbers again on this."""
        with self._lock:
            return self._plan_key

    def plan_stamp(self):
        """The plan file's key as `plan_key` keeps it — (mtime, size), None without one — read from the disk now (one
        stat, any thread): the first screen's cache is matched with it at the start, before the plan is read."""
        try:
            st = os.stat(self._plan_path())
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size

    def seed(self, table):
        """(Any thread.) The figures the start's cached rows show ({item_id: (known, counted, n_new)}), before the first
        load: the last ones shown, as a table this provider published would be — a first load that finds the plan out
        of date (an update, a setting, an edited file) keeps their *N new*, faded, never shown and then gone. Once a
        load has answered: ignored."""
        with self._lock:
            if self._why == "not read yet":
                self._seeded = dict(table)

    def growth(self, item_id):
        """Kura-GS (any thread): an item's growth snapshots as the store last gave them ({kind: snapshot}, the 'added'
        one: `Store.growth_of`), read on this worker after each plan read — a Generate writes them — or None. A dict
        lookup the % hover asks as the pointer moves: never the lock (a renumber holds it); the dict is replaced
        whole."""
        return self._growth.get(item_id)

    def read_growth(self):
        """(Any thread.) Kura-GS2: the snapshots read again on the worker — at a Generate's end: it writes them after
        its plan, so a move between the two read them before they were there."""
        self.worker.put(self._read_growth)

    def _read_growth(self):
        """(The worker.) The 'added' snapshots, after a plan read: queued behind it, so the rows' figures never wait."""
        try:
            store = self._store()
            if store is None or not hasattr(store, "growth_of"):
                return
            self._growth = store.growth_of(kinds=("added",))
        except Exception:
            return                                  # (a busy or older store: the hover goes without its line)

    def why(self):
        """None while *N new* follows the order; else why not (no plan, it stands aside, it's stale, not read yet)."""
        with self._lock:
            return self._why

    def words(self, ids):
        """Hover-W (any thread): a title's words as the rows' *N new* count them — `TitleAnswer` (`new`, `before`:
        `plan_engine.TitleWord`s; `kept`: the last plan's, while the rows' figures are faded; `plan`, `key`: the plan file
        and its key when read; `data_dir`; `rel`: {plan file: rel_path} of the title's files the plan holds) — or None when the rows
        show no *N new* (no plan, one standing aside, not read yet). Read under the lock: a few ms (Hover-W §2)."""
        with self._lock:
            shown = self._shown
            if shown is None:
                return None
            eng, key = shown
            new, before = eng.words_of(ids)
            files, f_of = eng.plan.files, eng._f_of
            rel = {f_of[i]: files[f_of[i]][0] for i in ids if i in f_of}
            return TitleAnswer(new, before, eng is not self._engine, self._plan_path(), key, self._data_dir, rel)

    def new_words(self, item_id):
        """CARDS-SAY (any thread): the words this item's *N new* counts (`Engine.new_words`), or None when its row shows
        none or the last plan's, kept (faded)."""
        with self._lock:
            shown = self._shown
            return None if shown is None or shown[0] is not self._engine else shown[0].new_words(item_id)

    def held_new(self, titles):
        """WL-5 (any thread): *Best to mine next*'s count, the rows' rule (`Engine.held_new`: as if at the top of
        Current) — `titles`: each a list of item ids, a title's unwatched files in its order. -> (stamp, data_dir,
        [[(item id, its plan path, the words not known yet first met in it)] per title, the files the plan holds]) —
        `stamp` the engine, its plan and its marked words (another stamp: every count may differ) — or None while the rows show
        no *N new*. The lock is taken a title at a time (a walk of every title is ~0.1 s at 20,000 files: the window's
        thread asks these numbers in between); a stamp that changed meanwhile ends the walk with the new stamp, and the
        caller asks again."""
        with self._lock:
            shown = self._shown
            if shown is None:
                return None
            eng = shown[0]
            stamp = (id(eng), self._plan_key, eng._gone)     # (the plan's key: never an id reused)
            data_dir = self._data_dir
        out = []
        for asked in titles:
            with self._lock:
                shown = self._shown
                if shown is None:
                    return None
                if shown[0] is not eng or self._plan_key != stamp[1] or eng._gone is not stamp[2]:
                    eng = shown[0]
                    return (id(eng), self._plan_key, eng._gone), self._data_dir, out
                f_of, files, ids, pos = eng._f_of, eng.plan.files, eng._ids, eng._pos
                fs = [f for f in (f_of.get(i) for i in asked) if f is not None and pos[f] is not None]
                n = {}
                for f in eng.held_new(fs).values():
                    n[f] = n.get(f, 0) + 1
                out.append([(ids[f], files[f][0], n.get(f, 0)) for f in fs])
        return stamp, data_dir, out

    def changed(self, since):
        """The item ids whose figures changed after version `since` — None when unknown (too far back, or a whole new
        table): the reader then rebuilds every row."""
        with self._lock:
            if since == self.version:
                return set()
            if since is None or since < self.version - CHANGED_KEPT:
                return None
            out = set()
            for v in range(since + 1, self.version + 1):
                ids = self._changed.get(v)
                if ids is None:
                    return None
                out |= ids
            return out

    def load(self):
        """(Any thread.) Read the plan and build the engine on the worker."""
        self._asked = True
        self.worker.put(self._load)

    def wait_first(self, timeout):
        """(Any thread.) OPEN-RACE: until the first load asked (`load`) has answered — figures, or why there are none
        (no plan, stale, standing aside, a failed read) — `timeout` seconds at most. -> True once it has, or when no
        load was asked (nothing to wait for); False while it is still on its way. The window's reader waits on it before
        its first look, so the list is built once, with its numbers."""
        return not self._asked or self._first.wait(timeout)

    def awaited(self):
        """(Any thread, never the lock: a renumber holds it.) STATS-WAITS: no load has answered yet (asked or not), or
        the last one found the store only busy (`ask_again` asks again): figures are still to come. False once there
        are figures, or a reason why there are none."""
        return not self._first.is_set() or self._why == BUSY

    def resync(self):
        """(Any thread.) The store's order may differ from the engine's (a nudge, Finished, an undo, another program):
        compared on the worker, worked out again only when it does; a new plan file is read again."""
        self.worker.put(self._resync)

    def owed(self):
        """(Any thread.) A load or a resync found no store it could read: still to be done (`ask_again`)."""
        return self._owed

    def ask_again(self):
        """(The reader's thread, at each look that can read the store.) What no store answered, asked again: a store busy
        for a moment as the window starts left every row without its *N new* until something moved."""
        if self._owed and not self._asking and time.monotonic() >= self._again_at:
            self._asking, self._again_at = True, time.monotonic() + MODE_RECHECK_S
            self.worker.put(self._again)

    def _again(self):
        self._asking = False
        if self._store() is None:
            return                                  # still owed: a later look asks (no plan read, no wake)
        self._owed = False
        self._resync()

    def idle(self, timeout=None):
        return self.worker.idle(timeout)

    def leave_out(self, words):
        """Kotoba-K (any thread): `words` — every word marked Known or Ignore now, the whole set — left out of the
        engine's numbers on the worker; the rows whose *N new* moved are published (a new version)."""
        self.worker.put(self._leave_out, frozenset(words or ()))

    def _leave_out(self, words):
        with self._lock:
            eng = self._engine
            if eng is None:
                return                              # no numbers shown: the next plan read leaves them out
            counts = self._table
            if not eng.leave_out(words):
                return
            table = self._figures(eng, counts)
            changed = {i for i, v in table.items() if counts.get(i) != v}
            self._publish(table, changed)
        self._call_change()

    def _marks_since(self, run_signature, plan_ns):
        """FIRST-START: the time the plan's Generate read the marks (`analyzer.MARKS_READ_META`, kept beside its run's
        signature), or the plan's own time (`plan_ns`) when that isn't this plan's run — before, a mark made while the
        Generate ran was older than its plan, so the word showed as new again until the follow-up Generate."""
        try:
            from app import analyzer, token_index
            kept = token_index.read_meta_text(self.language, analyzer.MARKS_READ_META) or ""
            signature, _, ns = kept.rpartition("|")
            if run_signature and signature == run_signature:
                return min(int(ns), plan_ns)
        except Exception as e:
            print(f"Window numbers: when the marks were read couldn't be read: {e!r}")
        return plan_ns

    def _marked_now(self, since_ns=None):
        """The words marked Known or Ignore since the plan (`since_ns`, its time; an empty set when they can't be
        read)."""
        try:
            if self._marked is not None:
                return frozenset(self._marked(self.language) or ())
            from app.services import word_marks
            return frozenset(word_marks.left_out(self.language, since_ns))
        except Exception as e:
            print(f"Window numbers: the marked words couldn't be read: {e!r}")
            return frozenset()

    def close(self):
        self.let_handle_go()
        self.worker.close()

    def let_handle_go(self):
        """REPAIR-3: the worker's store handle closed (Repair sets the file aside); its next read opens it again."""
        self.worker.put(self._close_handle)

    def expect(self, landing):
        """(The writer's thread, before a write whose result only the store knows: a nudge, a place by its rule.) The
        store's order is about to move ahead of the engine: on its way until `landed()` (`landing["numbers_ahead"]`), as
        a followed move — a resync meanwhile waits for it; the writer then follows the store's result (`after_move`)."""
        with self._lock:
            self._ahead += 1
            self._at = None
        landing["numbers_ahead"] = True

    def landed(self):
        """(The writer's thread.) A move `after_move(landing=…)` followed is in the store now, or was let go: once none
        is on its way, a resync put off meanwhile runs."""
        with self._lock:
            self._ahead = max(0, self._ahead - 1)
            again = self._put_off and not self._ahead
            if again:
                self._put_off = False
        if again:
            self.worker.put(self._resync)

    def after_move(self, ids, tier, before_id=None, after_id=None, order=None, aside=None, landing=None):
        """The window's drop, as `Store.move` places it: the touched rows' new figures {item_id: (known, counted,
        n_new)} — the moved items and every item whose *N new* changed — and a new version; {} when the engine can't
        follow (see `why()`), the rows keeping their figures.
        W-1 (K-W4): an item the engine doesn't hold that the store sets aside (`aside(ids)`: a watched episode of a
        studied tier while *Keep studying watched episodes* is off — out of a Generate's order) moves no number: it
        leaves the block. Any other item the engine doesn't hold (a Finished or New arrivals item, a file added since
        the last Generate) will count, so the numbers are worked out again, as before. An anchor the engine doesn't
        hold gives way to the nearest neighbour it does, in the tier's order as the store holds it (`order(tier)`: the
        store's ids in order, read only when the drop will be followed, before the lock) — so a drag of a show holding
        watched episodes keeps its numbers at the drop instead of a resync.
        `landing` (the writer's command): the engine followed the move before the store has it — marked
        (`landing["numbers_ahead"]`, never journalled) and on its way until the writer calls `landed()`; a resync meanwhile waits for it (it would
        find the store a move behind and work the old order out again, then the new one once more)."""
        from app import plan_engine
        ids = list(dict.fromkeys(ids))
        anchor = before_id if before_id is not None else after_id
        eng = self._engine
        studied = eng is not None and tier in ANALYSED
        unheld = [i for i in ids if not _holds(eng, i)] if studied else []
        dropped = set()
        if unheld and aside is not None:
            try:
                dropped = set(aside(unheld)) & set(unheld)
            except Exception as e:                  # none dropped: the drop is followed by a resync (as before)
                print(f"Window numbers: what is set aside couldn't be read: {e!r}")
        follows = studied and len(dropped) == len(unheld) and len(ids) > len(dropped)
        seq = None
        if follows and order is not None and anchor is not None and anchor not in ids and not _holds(eng, anchor):
            try:
                seq = list(order(tier))
            except Exception as e:                  # the drop is followed by a resync instead (as before)
                print(f"Window numbers: the tier's order couldn't be read: {e!r}")
        with self._lock:
            eng = self._engine
            if eng is None:
                return {}
            if tier not in ANALYSED:
                self.worker.put(self._resync)       # Finished / New arrivals: out of the order
                return {}
            block = [i for i in ids if i not in dropped]
            if not block:
                return {}                           # nothing that counts moved: every row keeps its figures
            if not all(_holds(eng, i) for i in block):
                self.worker.put(self._resync)       # an item the plan never counted (New arrivals, Finished, a file
                return {}                           # added since): it will count, so worked out again — never a move
            if seq is not None and not _holds(eng, anchor):
                at = _nearest_held(eng, seq, anchor, before_id is not None, set(ids), tier)
                if at is not None:
                    before_id, after_id = at
            was = {}                                # DSA-START: {file: N new before} the engine touched
            try:
                _words, moved = eng.move(block, tier, before_id=before_id, after_id=after_id, n_new_was=was)
            except plan_engine.PlanError as e:      # the engine's own refusal (an anchor gone meanwhile)
                self.worker.put(self._resync)
                print(f"Window numbers: the move couldn't be followed: {e}")
                return {}
            self._moves += 1
            self._at = None                         # (the engine is past what the store said)
            if landing is not None:
                landing["numbers_ahead"] = True     # (never "ahead": a join's own word, journalled)
                self._ahead += 1
            after = eng._n_new
            files = {eng._f_of[i] for i in moved}
            files.update(f for f, n in was.items() if after[f] != n)   # the files whose N new moved, never all
            touched = {}
            table = dict(self._table)
            for f in files:
                item = eng._ids[f]
                if item is None:
                    continue
                got = table.get(item) or (0, 0, None)
                touched[item] = table[item] = (got[0], got[1], after[f]) + tuple(got[3:4])
            if not touched:
                return {}
            self._publish(table, set(touched))
        self._call_change()
        return touched

    # --- the worker ----------------------------------------------------------------------------------------------- #
    def _plan_path(self):
        if self.plan_file:
            return self.plan_file
        from app.path_utils import get_user_file
        return os.path.join(get_user_file("results"), PLAN_FILE)

    def _store(self):
        self.opener.check()
        return self.opener.handle() if _state_of(self.opener)[0] == "store" else None

    def _load(self):
        switch = self._gc_switch
        paused = switch is not None and switch.pause_gc(frozen=True)   # E-L2W: no collection while it builds
        try:
            self._load_plan()
        finally:
            if paused:
                switch.resume_gc(frozen=True)       # (what it built out of the collector's sight, then on again)
            if not self._first.is_set():            # OPEN-RACE: a load that raised before its answer still ends the
                self._first.set()                   # wait (the reader then builds without the figures, as before)
                self._call_change()

    def _load_plan(self):
        from app import library_store, plan_engine
        path = self._plan_path()
        try:
            st = os.stat(path)
        except OSError:
            self._set(None, {}, "no plan: Generate first", None)
            return
        key = (st.st_mtime_ns, st.st_size)
        if self._check is not None and self._stale_from_header(path, key):
            return                                  # UPDATE-START: an update's plan, answered from its first line
        pause = window_idle.pacer()                 # HOLD-LANDING: a save, a press first (never under this lock)
        try:
            plan = plan_engine.load(path, pools=False, shared=True, pause=pause)
        except plan_engine.PlanError as e:
            self._set(None, {}, f"plan: {e}", key)
            return
        if plan.header.get("language") not in (None, self.language):
            self._set(None, {}, "plan: another language", key)
            return
        store = self._store()
        if store is None:                           # asked again by the reader (`ask_again`) or a resync (no key kept);
            with self._lock:                        # the start's figures kept meanwhile, faded, for the load that
                seeded = self._seeded               # follows (`seed`)
            mode, reason = _state_of(self.opener)
            self._owed = True                       # (before the reader is woken)
            self._set(None, Kept(seeded) if seeded else {},   # (a store by now, or one with no handle: only busy)
                      BUSY if mode == "store" else f"no store: {reason or mode}", None)
            return
        self._data_dir = getattr(store, "data_dir", None)
        self.worker.put(self._read_growth)          # Kura-GS: after this load, never before its figures
        by_key = store.item_keys()
        ids = [by_key.get(library_store.path_key(entry[0])) for entry in plan.files]
        counts = {}
        for f, item in enumerate(ids):
            if item is not None:
                line = plan.per_file[f]
                total, baseline = line["prog"][0], line["prog"][1]
                ks = line.get("ks")                 # COMPREHENSION-1: *Known sentences*' figures (None: not counted)
                counts[item] = (baseline, total, None, tuple(ks) if ks else None)
        moved = _order_version(store)               # (read before the order: the order read is at least this far)
        order = self._order(store)                  # read once a load: the staleness check and the engine share it
        why = self._stale(plan, store, ids, order)
        if why is not None:
            self._set(None, self._kept(counts), why, key)
            return
        run_signature = plan.header.get("run_signature")
        try:
            eng = plan_engine.Engine(plan, ids, numbers_only=True, pause=pause)  # an i+1 plan: its numbers (row 36)
            del plan                                # the per-file lines go: the engine keeps its own tables
            eng._numbers(order, pause=pause)
            marked = self._marked_now(self._marks_since(run_signature, key[0]))   # Kotoba-K: words marked since the
            #                                         plan's Generate read them (FIRST-START), out of it at once
            if marked:
                eng.leave_out(marked)
            if _order_version(store) != moved:      # a row moved and saved meanwhile: its order, never the one before it
                eng._numbers(self._order(store), pause=pause)
        except plan_engine.PlanError as e:
            self._set(None, self._kept(counts), f"stale: {e}", key)
            return
        self.renumbered += 1
        self._set(eng, self._figures(eng, counts), None, key)

    def _stale_from_header(self, path, key):
        """UPDATE-START (3.0.21): a plan another engine or plan format wrote — every update's, at the first start after
        it — answered from the plan's first line and the counts table beside it (`plan_engine.read_header`,
        `read_counts`): the whole read's verdict and figures (% known from the plan's counts, *N new* the last shown,
        faded), never the whole plan read nor the check's inputs worked out (`plan_inputs`: every file of the library
        stat'd) for what the header says (at 20,000 files ~1.3 s of the start's numbers, and the first list waits for
        them). `_stale`'s reasons before the check keep their order. -> True when it answered; False (a plan this
        engine follows, an unreadable header, no counts table or another run's, no store): the whole read, as before."""
        from app import analyzer, library_store, plan_engine
        header = plan_engine.read_header(path, formats=plan_engine.FORMATS, whole=False)   # (its first line alone)
        if header is None or header.get("language") != self.language:
            return False
        light = plan_engine.Plan(header, [], [], [], [], None)
        verdict = plan_engine.check(light, self.language, analyzer.engine_id(), None, None)
        if verdict is None or verdict[0] != "generate-first" or verdict[1] not in ("format", "engine"):
            return False                            # (header-only: nothing past the engine's line is asked)
        table = plan_engine.read_counts(os.path.join(os.path.dirname(path), plan_engine.COUNTS_FILE),
                                        header.get("run_signature"))
        store = self._store() if table is not None else None
        if store is None:
            return False
        self._data_dir = getattr(store, "data_dir", None)
        self.worker.put(self._read_growth)          # (as the whole read: after this load, never before its figures)
        by_key = store.item_keys()
        ids = [by_key.get(library_store.path_key(table.files[f][0])) for f in range(len(table.files))]
        counts = {}
        for f, item in enumerate(ids):
            if item is not None:
                total, baseline = table.per_file.prog(f)
                counts[item] = (baseline, total, None, table.per_file.ks(f))
        why = self._stale(light, store, ids, self._order(store), check=lambda _plan, _store: verdict[1])
        self._set(None, self._kept(counts), why, key)
        return True

    def _stale(self, plan, store, ids, order, check=None):
        aside = _plan_engine().stands_aside(plan)
        if aside and not all(r in _plan_engine().NUMBERS_EXACT for r in _plan_engine().aside_reasons(plan)):
            return f"stands aside: {aside}"                               # (i+1 alone: *N new* follows it, row 36)
        epoch = (plan.header.get("store") or {}).get("epoch")
        if epoch is not None and epoch != store.versions().get("epoch"):
            return "stale: the library was rebuilt since the last Generate"
        held = {i for i in ids if i is not None}
        if any(item not in held for item, _tier in order):
            return "stale: files came in since the last Generate"
        check = self._check if check is None else check
        if check is not None:
            try:
                why = check(plan, store)
            except Exception as e:
                why = f"the check failed: {e!r}"
            if why:
                return f"stale: {why}"
        return None

    def _order(self, store):
        """The analysed tiers' items as a Generate counts them — the store's one rule, read through `Store.schedule`:
        a video waiting for its subtitle (K5) is in none, so it never makes the numbers stale (round 7 review A-3);
        nor (W-1) an item that doesn't count, a watched episode while *Keep studying watched episodes* is off. Its ids
        alone (`Store.scheduled_ids`), no entry read: this runs after every arrival and move (W4.1)."""
        return store.scheduled_ids()

    def _resync(self):
        window_idle.wait()                          # Up next 2: the order read and compared while the window rests
        path = self._plan_path()
        try:
            st = os.stat(path)
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        with self._lock:
            eng, plan_key = self._engine, self._plan_key
        if key != plan_key:
            self._load()                            # a new plan file (a Generate), or the first that can be read
            return
        if eng is None:
            return                                  # the same plan still can't be followed: only a Generate changes that
        store = self._store()
        if store is None:
            self._owed = True
            self._call_change()                     # (the reader may be asleep until the next change)
            return
        at = _versions_of(store)                    # read before the order: the order read is at least this far
        with self._lock:
            if self._ahead:                         # a move the engine followed isn't in the store yet: compared once
                self._put_off = True                # it is (`landed`), never against the order a move behind
                return
            if at is not None and at == self._at and self._engine is eng:
                return                              # nothing written since the engine was found to follow the store
            moves = self._moves
        order = self._order(store)
        plan_engine = _plan_engine()
        said = None
        with self._lock:
            if self._engine is not eng:
                return
            if self._moves != moves:                # a move followed while the order was read: read it again
                self.worker.put(self._resync)
                return
            if self._ahead:                         # one began meanwhile (the store may hold it, the engine not yet)
                self._put_off = True
                return
            if [(eng._ids[f], ANALYSED[eng._tier[f]]) for f in eng._order] == order:
                self._at = at
                return                              # the window's own moves, already followed
            counts = self._table
            try:
                eng._numbers(order)
            except plan_engine.PlanError as e:      # an item the plan doesn't hold came in: Generate first
                self._engine, self._why = None, f"stale: {e}"
                said = self._why                    # logged after the lock (a file write: never while a read waits)
                # The rows keep the last plan's *N new* until the next one is read (the Generate it waits for): never
                # a blank between the drop and that Generate — faded (`Kept`), only the rows that show one rebuilt.
                kept = Kept(counts)
                self._publish(kept, _faded_ids(counts, kept))
            else:
                self.renumbered += 1
                self._at = at
                table = self._figures(eng, counts)
                changed = {i for i, v in table.items() if counts.get(i) != v}
                if not changed:
                    return
                self._publish(table, changed)
        if said is not None:
            self._say(said)
        self._call_change()

    def _kept(self, counts):
        """A plan that can't be followed (stale): each row's last *N new* kept until a plan that can be is read — a
        Generate that ends while the library moved on (known words from cards that landed meanwhile) is followed by
        the next one, and the rows never blink blank between the two; faded (`Kept`). A row the last table never
        numbered has none."""
        with self._lock:
            last = self._table if self._seeded is None else self._seeded
        return Kept({item: (known, counted, (last.get(item) or (0, 0, None))[2], ks)
                     for item, (known, counted, _n, ks) in counts.items()})

    def _figures(self, eng, counts):
        n_new = eng._n_new
        table = {}
        for item, (known, counted, _n, ks) in counts.items():
            f = eng._f_of.get(item)
            table[item] = (known, counted, n_new[f] if f is not None and eng._pos[f] is not None else None, ks)
        return table

    def _set(self, eng, table, why, key):
        with self._lock:
            last = self._table
        # The fade coming or going (either table kept): what changed, worked out before the lock (a read of the numbers
        # never waits on it: U-A6), so only those rows rebuild (U-1, U-A1); a move published meanwhile: unknown. Any
        # other load replaces every figure: unknown, as ever (M47)
        changed = _faded_ids(last, table) if isinstance(last, Kept) or isinstance(table, Kept) else None
        with self._lock:
            said = self._why
            self._engine, self._why, self._plan_key = eng, why, key
            self._seeded = None                     # (the start's figures: the first load's only)
            if eng is not None:
                self._shown = (eng, key)
            elif not isinstance(table, Kept):
                self._shown = None                  # no figure shown: no words (a kept table keeps the last engine's)
            self._at = None
            self._publish(table, changed if self._table is last else None)
        if why != said:
            self._say(why)
        self._first.set()                           # OPEN-RACE: answered (before the reader is woken: `wait_first`)
        self._call_change()

    def _say(self, why):
        try:
            self._log(f"N new ({self.language}): {why or 'follows the order'}")
        except Exception:
            pass

    def _publish(self, table, changed):
        """(Under the lock.) A new table — a new dict: the reader may still hold the old one — and its version."""
        self._table = table
        self.version += 1
        self._changed[self.version] = changed
        self._changed.pop(self.version - CHANGED_KEPT - 1, None)

    def _call_change(self):
        for tell in (self._on_change, self.on_figures):
            try:
                tell()
            except Exception as e:
                print(f"Window numbers: a listener failed: {e!r}")

    def _close_handle(self):
        try:
            self.opener.close()
        except Exception:
            pass


def _plan_engine():
    from app import plan_engine
    return plan_engine


def _faded_ids(old, new):
    """The items whose figures look different from `old` to `new`: another value, gone, or a figure shown whose fade
    changed (one table kept, the other not)."""
    flip = isinstance(old, Kept) != isinstance(new, Kept)
    out = {i for i, v in new.items() if old.get(i) != v or (flip and v[2] is not None)}
    out.update(i for i in old if i not in new)
    return out


def _set_aside(store, ids):
    """W-1: those of `ids` the store's one rule sets aside — a studied tier's item that would count but for its watched
    mark (`library_store.counts`, the library's `keep_watched` read once); one item read each (a drop's few)."""
    from app.library_store import counts
    try:
        keep = int((store.meta() or {}).get("keep_watched") or 0)
    except (TypeError, ValueError):
        keep = 0
    out = set()
    for item in ids:
        row = store.item(item)
        if row is not None and counts(row["tier"], 0, keep) and not counts(row["tier"], row["watched"], keep):
            out.add(item)
    return out


def _holds(eng, item):
    """W-1: does the engine hold `item` in its order (an item that counts, as the last order it read)?"""
    if eng is None:
        return False
    f = eng._f_of.get(item)
    return f is not None and eng._pos[f] is not None


def _nearest_held(eng, seq, anchor, before, moving, tier):
    """W-1: for an `anchor` the engine doesn't hold, the nearest item of `tier` that it holds and the block doesn't
    move, in the store's order `seq`: the block lands where the store puts it among what counts. Before `anchor`: before
    the first such item after it, else after the last before it; after `anchor`: the other way round. -> (before_id,
    after_id) — (None, None) is the top of the tier (none held there) — or None (`anchor` not in `seq`)."""
    try:
        k = seq.index(anchor)
    except ValueError:
        return None
    slot = ANALYSED.index(tier)

    def held(i):
        f = eng._f_of.get(i)
        return i not in moving and f is not None and eng._pos[f] is not None and eng._tier[f] == slot
    after = next((i for i in seq[k + 1:] if held(i)), None)
    if before and after is not None:
        return after, None
    ahead = next((i for i in reversed(seq[:k]) if held(i)), None)
    if ahead is not None:
        return None, ahead
    return (after, None) if after is not None else (None, None)
