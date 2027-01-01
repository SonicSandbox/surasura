"""New arrivals in the window (W3.2 Q1; the RUNBOOK §1 *New arrivals inset*, *The tray*, *The arrival's number*; A2
#22–32, #89–97, #100, #118; IK-5, IK-10, IK-11): the header's inset, the tray under it and the arrivals' numbers.

- **The inset** (`ArrivalsInset`): a pill cut into the header band (the `cut` floor, its top wall in shadow and its
  lower wall lit, flat), up to three tiny covers of the newest arrivals, *New arrivals* and the count of files
  (R4b-12). **Absent when nothing has arrived.** Pressed it sinks (`SPRINGS["press"]`, ω 36 critical) and its lower
  wall lights; released it lifts (`release`, ω 26). An arrival: the covers part, the new one drops in from 10 px, the
  count lifts once (`drag-part`, ω 22 critical; Reduced motion jumps). It repaints only itself, only when what it shows
  changed (S19).
- **The tray** (`ArrivalsTray`, a `motion.Overlay` opened as "tray"): slate navy with its lit top edge and the tray's
  shadow, 452 · fz wide, as tall as its rows up to the dock. The reader's `View.arrival_groups` (S1: newest first by
  `added_at`, *New* then *Already watched*, whose head offers *✓ All to Finished*); each row: the cover (generated until
  Q6), the title, the one line (the source chip in its colour, then the line's parts in their tones), the big *N new /
  ep* in a fixed 56 · fz column (its tooltip: the episode count, "an estimate until analysed"), ONE icon square always
  shown (↑ *Top*, or ✓ *Finished* for a watched one) and ⋯ (*Top of Current* · *After its show* · *Soon* · *Goal* ·
  *Finished* · *Never read this folder* › its folder and each above it, once the looks' worker answers — a list row's
  own entry, `item_menu.offer_skip` / `skip_menu` / `give_skip` (Q7) · *Open its folder* · *Remove…*). Every placement
  goes through the window's writer (`moves.Writer.place`, S2) by the drag controller's tickets (its toast and Undo);
  *Finished* offers D14's choice as W3.1a's finish toast does (IK-11); *Remove…* asks first (`confirm.ask`, naming the
  count), then `Writer.remove` with Undo. A press and `drag-start-px` on a row drags it (`DragController.begin_by_id`:
  the list's gaps, the wells) while the tray fades (`tray-fade`), back once the drag ends. It stays open after a
  placement; ✕, Esc, Back and a click outside close it; Tab goes through the rows, Enter is the row's icon, the menu key
  its ⋯. A4 (20,000 arrivals): its rows are a model of keys painted by a list (`TrayModel`, `TrayList`) — an arrival in
  or out is one row inserted or removed, a new number repaints its row alone, and a closed tray does no row work (the
  view waits for `open`). Rows that share a title name their folder first on their line (K7: where the
  original sits, from the looks' answer — named by the reader on its thread, `view_rows._name_arrivals`, A4B-8).
  A search hit opens it at an arrival (`seek`, the shell's `show_arrival`; Mado-SH): that row made the list's current
  one (↓ goes on from it) and scrolled to as soon as it is on the list (a big tray's fill may bring it a step later),
  and handed back to be washed once the tray shows.
- **The numbers** (`ArrivalNumbers`): each arrival's files asked of the warm worker
  (`app/services/arrivals.ArrivalsWorker.estimate`) once each, when the arrival first shows, each with the piece's
  earlier files placed before it (IK-5) — the asks on a worker, never the window's thread; the answers kept by (item,
  the answer's plan signature, the known words' signature) (IK-10) and handed to the reader (`set_estimates`), whose
  next view fills the rows' numbers. A failed answer shows nothing (the dash stays).

Strings from `strings.py`, colours and sizes from `theme.py`; nothing here reads or writes the store.
"""
import bisect
import collections
import heapq
import itertools
import math
import operator
import os
import threading
import time

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import (QAction, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QStandardItem,
                         QStandardItemModel)
from PyQt6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QFrame, QHBoxLayout, QHeaderView,
                             QLabel, QSizePolicy, QStyledItemDelegate, QTableView, QToolButton, QToolTip,
                             QVBoxLayout, QWidget)

from app import theme
from app.arrival_figures import file_keys, kept_part, stamp
from app.qt import motion, rows, shadow, strings, style
from app.qt import covers as qcovers                 # --- W3.2 L3: the titles' own pictures (Q6's door)
from app.services import view_rows

COVERS = 3                                  # tiny covers in the inset


def _fz():
    return theme.text_factor(style.current()[1])


# --- the choices (pure: the tests' and a light mutant pass's targets) --------------------------------------------- #
def _stamp(a):
    return a.added_at or ""


def newest(arrivals, n=COVERS):
    """The newest `n` arrivals by `added_at`, newest first (equal stamps keep the tray's order) — never a sort of every
    arrival (A4: at 20,000, one a view). The reader's `View.arrivals` (a tuple) are *New* then *Already watched*, each
    newest first: the newest are among each group's first `n`, the second group found by halving."""
    if isinstance(arrivals, tuple) and len(arrivals) > 4 * n:
        cut = bisect.bisect_left(arrivals, True, key=lambda a: a.group != "new")
        arrivals = arrivals[:min(n, cut)] + arrivals[cut:cut + n]
    return heapq.nlargest(n, arrivals, key=_stamp)


def kept_out_words(n):
    """Alpha 4 (Mattias #8): the tray's foot — *N files you removed earlier were left out*."""
    return strings.ARRIVALS_KEPT_OUT_ONE if n == 1 else strings.ARRIVALS_KEPT_OUT.format(n=n)


def inset_titles(arrivals, n=COVERS):
    """The inset's covers: the newest `n` arrivals' cover titles, newest first (the tray's order puts *New* first;
    the covers follow `added_at` across both groups)."""
    return tuple((a.cover_title or a.title or "") for a in newest(arrivals, n))


def icon_of(arrival):
    """The row's one icon: ✓ *Finished* for an arrival whose every file is watched, else ↑ *Top*."""
    return "finished" if arrival.group == "watched" else "top"


def unit_of(arrival):
    return strings.TRAY_NUMBER_UNIT.format(
        unit=view_rows.STRINGS["per_unit"][view_rows._arrival_unit(arrival.media)])


def number_text(arrival):
    """(the big figure, its unit) of an arrival's number: the dash until every file's estimate came."""
    if arrival.per_ep is None:
        return strings.TRAY_NUMBER_NONE, unit_of(arrival)
    return f"{arrival.per_ep:,}", unit_of(arrival)


MENU = ("top", "soon", "goal", "finished", "folder", "remove")
# UXDEBT-WINDOW 1: no *After its show*: *Top* already joins an episode to its show in Current in episode order
#   (`Store._into_show`), and with none of its show there it placed nothing. It stays a placing rule's target.


def replace_tip(got):
    """*Replace 「…」*'s tip for `Store.new_version_of`'s answer `got` (Kura-AB6): how many of the old book's parts go to
    Removed (the unread ones) and how many stay (the read ones; that line only when there are some)."""
    gone, kept = len(got["old"]["replaced"]), len(got["old"]["kept"])
    return strings.TRAY_REPLACE[1].format(
        old=got["old"]["title"], gone=strings.TRAY_REPLACE_GONE[1 if gone == 1 else 0].format(n=gone),
        kept=strings.TRAY_REPLACE_KEPT[1 if kept == 1 else 0].format(n=kept) if kept else "")


def menu_entries(arrival, writable=True, reason=None):
    """⋯'s entries: [(name, label, tip, enabled)], in order; the moves disabled with the store's reason while it can't
    be written (E4) — *Open its folder* never."""
    out = []
    for name in MENU:
        label, tip = strings.TRAY_MENU[name]
        ok = writable or name == "folder"
        out.append((name, label, tip if ok else (reason or tip), ok))
    return out


def asks_for(arrival, data_path):
    """The estimate requests for an arrival's files: [(item_id, path, k, paths)] — each file with the piece's first `k`
    files (its earlier ones) placed before it (IK-5: a show counts what each episode brings after the ones before it);
    `paths`, the piece's, one tuple its files' asks share (A4: never a list of earlier paths per file)."""
    paths = tuple(os.path.join(data_path, *(rel or "").split("/")) for rel in arrival.rel_paths)
    return [(item_id, paths[k], k, paths) for k, item_id in enumerate(arrival.item_ids)]


def answer_number(answer, chained):
    """An estimate's *N new* for its file, or None (a failure, or no plan yet: nothing shown). A file asked after the
    piece's earlier ones reads the count after them (`n_new_after_show`: they are its show), the first the count at the
    top of Current (`n_new_top`)."""
    if not isinstance(answer, dict) or answer.get("error"):
        return None
    value = answer.get("n_new_after_show") if chained else None
    if value is None:
        value = answer.get("n_new_top")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def answer_share(answer):
    """An estimate's (known, counted, known sentences): the % known `arrivals.estimate` worked out with its N new
    (known tokens ÷ counted tokens, the plan's own figures for a file) — (None, None, None) when it has none."""
    known, counted, ks = answer.get("known"), answer.get("counted"), answer.get("ks")
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (known, counted)) or counted <= 0:     # (no %)
        return None, None, None
    ks = tuple(ks) if isinstance(ks, (list, tuple)) and len(ks) == 3 else None
    return known, counted, ks


# --- the numbers ---------------------------------------------------------------------------------------------------- #
FILL_FROM = 400              # IK-6: more rows than this to make at once and the tray fills in steps (a screen first)
FIRST_ROWS = 60             # ... the rows the press's own frame makes (a screen and more)
FILL_STEP_S = 0.0025        # ... each later step's budget on the window's thread (the rows made, then put on)
FIRST_STEP_MS = 16          # ... the first step a frame after the list's first paint (never in the paint's turn)
FIRST_WAIT_MS = 100         # ... or this long after the press, when no paint came (a tray that never painted)
FILL_CHUNK = 250            # ... items made between two looks at the clock
REPAINT_ROWS = 40            # picks moved on more rows than this: one repaint of the list's face (A4A-3)
HAND_EVERY = 0.25           # s: the numbers go to the reader at most four times a second (A4), the last never lost


def give_place(moves, text, ids, where, keys=(), toast=True, ticket=None, after=None):
    """An arrival's place, New arrivals' one call (the tray's icons and ⋯, its picks, the sort screen): `where` one of
    `moves.PLACES`, through the window's writer (`Writer.place`) by the drag controller's ticket — its toast with Undo
    unless `toast` is False (the sort screen says it itself; `ticket`: its own, kept for its Undo; `after`: the item it
    goes after, with `top` — `Writer.place`). -> the writer's number, or None (refused)."""
    from app.qt import drag
    ticket = ticket or drag.Ticket(text, tuple(keys), list(ids))
    if after is None:
        return moves._give(ticket, lambda t: moves.writer.place(list(ids), where, label=t), toast=toast)
    return moves._give(ticket, lambda t: moves.writer.place(list(ids), where, label=t, after=after), toast=toast)


def removed_door(win):
    """Kantan-B4: a Remove's toast's *Removed…* (`removed.door`; imported when asked, as the menus do)."""
    from app.qt import removed
    return removed.door(win)


def _stamps(paths):
    """Each file of a show as the disk has it now (`arrival_figures.stamp`); one that can't be looked at, its path."""
    out = []
    for path in paths:
        try:
            out.append(stamp(path))
        except OSError:
            out.append((path,))
    return out


class _Asked:
    """ASK-ONCE: one file's ask, not answered yet: the `key` it stands for (its file, its place, the files before it, the
    plan and the known words), whether a press asked, its request's id — and, once another stands in its place, `old`."""

    def __init__(self, key, pressed, client):
        self.key, self.pressed, self.client = key, pressed, client
        self.rid, self.old = None, False

    def drop(self):
        """Another ask takes its place: never sent, if the worker hasn't it yet."""
        if self.rid is not None:
            self.client.drop(self.rid)


def _later(seconds, fn):
    t = threading.Timer(seconds, fn)
    t.daemon = True
    t.start()


class ArrivalNumbers:
    """The arrivals' estimates, asked of the warm worker (`client.estimate(path, placed, callback)`) once per file and
    kept by (item id, the answer's plan signature, the known words' signature) — IK-10. `want(arrivals)` (the window's
    thread, cheap) asks for the files not asked yet, on a worker; each answer lands in `kept` and the estimates under
    the newest signature go to `on_change({item_id: N new})` (the reader's `set_estimates`), on the answer's thread —
    each answer merged as it comes, handed on at most once every `every` seconds (the first at once, the rest at the
    end of the wait: never one view built per answer, the last answer never lost; `flush()` hands on now).
    `recheck()` (the tray opening): the known words' file and the plan's version read again; when either moved, every
    shown file is asked again (the worker keeps its own answers: an unchanged file is answered from its cache).
    `run(fn)`: how a task leaves the window's thread (a test's). `client` / `language` may be callables, read at each
    ask (N3: the window's own, as they stand). `figures(item_id)` (any thread; 鵜 Ukai's episode line,
    UKAI-YT-AUTO-5): the same answer's % known beside its N new — kept with it, never asked again; asked by Ukai after
    a Generate or a known-words change, it runs `recheck()` itself (the shown files asked again in the background, the
    tray's numbers refreshed with them, as its opening would). UKAI-FAST: an arrival Ukai's line asks for before its
    answer came is asked again once **as a press** (`hurried`): the learner is looking at it, so it never waits its turn
    behind Connect's mining or a busy computer (`gentle`), and it goes before the tray's own estimates. HIER-P1: an
    arrival Ukai added is asked as a press **as it lands** (`press`, the writer's `landed`), never at Ukai's first poll.
    ASK-ONCE: a show found in batches is looked at whole at each; the same ask still out (`_Asked.key`) is never made
    again, and one that stands for something else now (an episode found before it, a new plan, its file saved again) is
    dropped for the new one.
    CLOSED-2: each answer is kept with the worker's `key` for it (all it was counted from: `app/arrival_figures.py`),
    on disk too (`store_file(language)` -> its path; `save()`, the window's quit and a language switch); a file whose
    key now is one kept is answered from it (`_known_already`), nothing asked of the worker."""

    def __init__(self, client, language, on_change=None, data_path=None, known_file=None, plan_token=None,
                 run=None, every=HAND_EVERY, later=None, clock=None, store_file=None):
        self._client = client
        self._language = language
        self.on_change = on_change
        self._data_path = data_path
        self._known_file = known_file
        self.plan_token = plan_token or (lambda: None)
        self._run = run or (lambda fn: threading.Thread(target=fn, name="arrival-numbers", daemon=True).start())
        self._lock = threading.Lock()
        self._asked = set()                 # item ids asked under the current token
        self._out = {}                      # ASK-ONCE: item id -> its `_Asked`, until its answer comes
        self._asking = threading.RLock()    # ... one look at what to ask at a time (each batch has its own thread)
        self._token = None                  # (plan version, known words' signature) the asks were made under
        self._sig = None                    # (plan signature, known words' signature) of the newest answer
        self.kept = {}                      # (item_id, plan signature, known signature) -> N new
        self.shares = {}                    # ... -> (known, counted, known sentences): the same answer's % (`figures`)
        self._since = set()                 # item ids answered (or failed) under the asks' current token (`figures`)
        self._failed = set()                # ... whose answer failed: the tray's dash
        self.hurried = set()                # UKAI-FAST: item ids Ukai's line waits on, asked as a press, not answered
        self._arrivals = ()
        self.requests = 0                   # estimates asked (tests)
        self.answers = 0                    # ... and answered with a number
        self._handed = None                 # the estimates last handed on (S2: the same never handed again)
        self._current = {}                  # A4: item id -> N new under `_sig`, each answer merged as it comes
        self._moved = False                 # answers merged since the last hand-on
        self._due = False                   # a hand-on waits for its time
        self._handed_at = None
        self._every = every
        self._later = later or _later
        self._clock = clock or time.monotonic
        self.handed = 0                     # hand-ons (tests, the bench)
        self._lang = None                   # A4A-4: the language every kept ask, answer and hand-on is of
        self._store_file = store_file       # CLOSED-2: language -> the figures' file (None: none on disk)
        self._answered = {}                 # ... item id -> its last answer that has a key
        self._stored = None                 # ... what the language's file held: {key: answer} (None: not read yet)

    @property
    def client(self):
        return self._client() if callable(self._client) and not hasattr(self._client, "estimate") else self._client

    @property
    def language(self):
        return self._language() if callable(self._language) else self._language

    def data_path(self):
        if self._data_path is not None:
            return self._data_path
        from app import path_utils
        return path_utils.get_data_path(self.language)

    def known_file(self):
        if self._known_file is not None:
            return self._known_file
        from app import path_utils
        return os.path.join(path_utils.get_user_files_path(self.language), "KnownWord.json")

    def _language_locked(self, language):
        """(Under `_lock`.) `language` is the one kept: on a switch, everything of the other one goes — its asks, its
        answers, a hand-on waiting on its timer — since item ids repeat across libraries (A4A-4); the new language's
        first answer goes on at once, as any first does (A9)."""
        if language == self._lang:
            return
        write = self._to_save_locked()      # (CLOSED-2: the library left keeps its figures)
        if write is not None:
            self._run(write)                # (a file write: never the window's thread)
        self._answered = {}
        self._stored = None
        self._lang = language
        self._asked = set()
        self._out = {}
        self._token = None
        self._sig = None
        self.kept = {}
        self.shares = {}
        self._since = set()
        self._failed = set()
        self.hurried = set()
        self._current = {}
        self._handed = None
        self._handed_at = None
        self._moved = False

    def want(self, arrivals, force=False):
        """The window's newest arrivals (`View.arrivals`): a task for the files not asked yet (or all, `force`)."""
        arrivals = tuple(arrivals or ())
        language = self.language
        with self._lock:
            self._language_locked(language)
            if arrivals is self._arrivals and not force:
                return                      # A4 (S19): the same view's arrivals, nothing to look at
            self._arrivals = arrivals
            todo = force or any(i not in self._asked for a in arrivals for i in a.item_ids)
        if todo and arrivals:
            self._run(lambda: self._ask(force))

    def recheck(self):
        with self._lock:
            arrivals = self._arrivals
        if arrivals:
            self._run(lambda: self._ask(False, check=True))

    def _read_token(self):
        from app import token_index
        try:
            plan = self.plan_token()
        except Exception:
            plan = None
        return plan, token_index.known_signature(self.known_file())

    def _ask(self, force, check=False):
        """(A worker.) The token read; the asks made."""
        with self._asking:
            self._ask_alone(force, check)

    def _ask_alone(self, force, check):
        try:
            token = self._read_token()
        except Exception:
            token = None
        with self._lock:
            if token != self._token:
                if self._token is not None:
                    self._asked = set()          # the plan or the known words moved: every file asked again
                self._token = token
                self._since = set()              # (`figures`: nothing answered under it yet)
            elif check and not force:
                return
            if force:
                self._asked = set()
            arrivals = self._arrivals
            todo, shows = [], {}
            for a in arrivals:
                if all(i in self._asked for i in a.item_ids):
                    continue
                for item_id, path, k, paths in asks_for(a, self.data_path()):
                    self._asked.add(item_id)
                    shows[id(paths)] = a.key        # (a show's asks share its one tuple)
                    todo.append((item_id, path, k, paths))
        stamps, keys = self._looked(todo, token)
        todo = self._not_out(todo, keys)
        if not force:
            todo = self._known_already(todo, token, stamps)
        self._send(todo, token, keys, shows)

    @staticmethod
    def _looked(todo, token):
        """(A worker.) ASK-ONCE: `todo`'s shows looked at on disk, once each. -> ({id(paths): its files' stamps},
        {item id: the key its ask stands for})."""
        stamps, shows, keys = {}, {}, {}
        for item_id, _path, k, paths in todo:
            show = shows.get(id(paths))
            if show is None:
                stamps[id(paths)] = looked = _stamps(paths)
                show = shows[id(paths)] = list(file_keys(repr(token), looked))
            keys[item_id] = show[k]
        return stamps, keys

    def _not_out(self, todo, keys):
        """ASK-ONCE: `todo` without the asks still out, waiting or in the worker, that stand for the same; one that
        stands for something else now is dropped (one the worker has is answered to nobody)."""
        left, gone = [], []
        with self._lock:
            for ask in todo:
                out = self._out.get(ask[0])
                if out is not None and out.key == keys[ask[0]]:
                    continue
                if out is not None:
                    del self._out[ask[0]]
                    out.old = True
                    gone.append(out)
                left.append(ask)
        for out in gone:
            out.drop()
        return left

    def _known_already(self, todo, token, stamps):
        """(A worker.) CLOSED-2: each ask of `todo` whose figure is kept, from this open or the last one, under the key
        its file has now (`arrival_figures`; `stamps`: `_looked`'s) is answered with it, all handed on together. -> the
        asks left for the worker."""
        from app import arrival_figures as kept
        language = self.language
        with self._lock:
            if self._lang != language or not todo:
                return todo
            stored, answers = self._stored, {a["key"]: a for a in self._answered.values()}
        if stored is None:
            stored = kept.read(self._store_file(language)) if self._store_file is not None else {}
        answers = {**stored, **answers}
        left, found = todo, []
        try:
            fits = kept.fits(language) if answers else None
            if fits is not None:
                left, keys = [], {}
                for ask in todo:
                    item_id, _path, k, paths = ask
                    show = keys.get(id(paths))      # (a show's asks share its one tuple: never hashed for each)
                    if show is None:
                        there = itertools.takewhile(lambda s: len(s) > 1, stamps[id(paths)])   # (up to one not there)
                        show = keys[id(paths)] = list(kept.file_keys(fits, there))
                    answer = answers.get(show[k]) if k < len(show) else None
                    if answer is None:
                        left.append(ask)
                    else:
                        found.append((item_id, k, answer))
        except Exception as e:                      # (no figure kept is no error: the worker answers)
            print(f"New arrivals: the kept figures couldn't be matched: {e!r}")
            left, found = todo, []
        with self._lock:
            if self._lang != language:
                return left                         # (switched meanwhile: `_answer` drops the other library's)
            if found:
                self._due = True                    # (one hand-on for all of them)
        for item_id, k, answer in found:
            self._answer(item_id, k > 0, token[1] if token else None, answer, language)
        with self._lock:
            if self._lang == language:
                self._stored = stored               # (from here on `save` knows more than the file)
        if found:
            self.flush()
        return left

    def save(self):
        """CLOSED-2: the shown arrivals' figures written for the next open (the window's quit) — nothing when they are
        what the file holds, or before it was read."""
        with self._lock:
            write = self._to_save_locked()
        if write is not None:
            write()

    def _to_save_locked(self):
        """The write `save` owes, or None."""
        if self._store_file is None or self._stored is None or self._sig is None:
            return None
        from app import arrival_figures as kept
        shown = [self._answered[i] for a in self._arrivals for i in a.item_ids if i in self._answered]
        shown = {a["key"]: a for a in shown if a["plan"] == self._sig[0]}
        if set(shown) == set(self._stored):
            return None
        self._stored = shown
        path, plan = self._store_file(self._lang), self._sig[0]
        return lambda: kept.write(path, plan, shown.values())

    def _send(self, todo, token, keys, shows, language=None):
        """(A worker.) The estimates asked of the client — those of `hurried` as a press (UKAI-FAST), in the place of its
        own ask still waiting; `keys`: `_looked`'s; `shows`: {id(paths): its row's key}; `language` the one they were
        found in (default: the window's now)."""
        known = token[1] if token else None
        client = self.client if todo else None
        language = (language or self.language) if todo else None
        for item_id, path, k, paths in todo:
            with self._lock:
                before, pressed = self._out.get(item_id), item_id in self.hurried
                if before is not None and before.pressed:
                    continue                        # (a press asked it meanwhile)
                ask = self._out[item_id] = _Asked(keys[item_id], pressed, client)
            if before is not None:
                before.old = before.key != ask.key
                before.drop()
            self.requests += 1
            try:
                ask.rid = client.estimate(path, placed=k, piece=paths, show=shows[id(paths)],   # A4: its place in the
                                          callback=lambda ans, i=item_id, c=k > 0, kn=known, l=language, a=ask:
                                          self._answer(i, c, kn, ans, l, a),                    # piece, the piece shared
                                          **({"pressed": True} if pressed else {}))
            except Exception as e:                  # a client that can't take it: the dash stays
                print(f"New arrivals: an estimate couldn't be asked: {e!r}")
                with self._lock:
                    self._let_go(item_id, ask)

    def press(self, item_id, language=None):
        """(Any thread: the writer's, as an item 鵜 Ukai added lands — `windows.youtube_arrivals`' `landed`.) HIER-P1:
        its estimate asked at once as a press, as `figures` would at Ukai's first poll (`hurried`): now if the shown
        arrivals hold it, else by the view's own ask as the view lands (`want`). `language`: the writer's — another
        library's item is never asked. -> True when it was asked."""
        now = self.language
        if language is not None and language != now:
            return False
        with self._lock:
            self._language_locked(now)
            if item_id in self.hurried or item_id in self._since:
                return False                # (asked as a press already, or answered)
            self.hurried.add(item_id)
        self._run(lambda: self._hurry(item_id))
        return True

    def _hurry(self, item_id, pressed=True):
        """(A worker.) UKAI-FAST: `item_id`'s estimate asked again, alone, as a press — when the shown arrivals hold it
        (else the view's own ask, `want`, makes it one). ARR-ONE: not `pressed`, as the tray's own, to wait out the
        pause that turned its press away."""
        language = self.language
        with self._lock:
            if self._lang != language or (item_id in self.hurried) != pressed:
                return                      # (switched since: the shown arrivals are another library's; or answered)
            token = self._token
            asks, shows = [], {}
            for a in self._arrivals:
                if item_id in a.item_ids:
                    asks += [ask for ask in asks_for(a, self.data_path()) if ask[0] == item_id]
                    shows[id(asks[-1][3])] = a.key
                    self._asked.add(item_id)
        self._send(asks, token, self._looked(asks, token)[1], shows, language)

    def _let_go(self, item_id, ask):
        """(Under `_lock`.) `ask` is answered."""
        if ask is not None and self._out.get(item_id) is ask:
            del self._out[item_id]

    def _answer(self, item_id, chained, known, answer, language=None, ask=None):
        if ask is not None and ask.old:
            return                                  # (ASK-ONCE: another ask stands in its place)
        n = answer_number(answer, chained)
        now = self.language
        if language is not None and language != now:
            with self._lock:
                self._let_go(item_id, ask)
            return                                  # W3.2 H: asked before a switch — another library's item ids
        if n is None:                               # a failure shows nothing (never an error)
            with self._lock:
                self._language_locked(now)
                self._let_go(item_id, ask)
                if self._token is None or known == self._token[1]:
                    self._failed.add(item_id)       # (`figures`: answered, no figure — never "counting" for ever)
                    self._since.add(item_id)
                    self.hurried.discard(item_id)
            if isinstance(answer, dict) and answer.get("held"):
                self._run(lambda: self._hurry(item_id, pressed=False))      # (once: only a press is answered so)
            return
        sig = (answer.get("plan"), known)
        with self._lock:
            self._language_locked(now)
            self._let_go(item_id, ask)              # (with its number kept: `_not_out`, then `_known_already` read both)
            self.kept[(item_id, sig[0], sig[1])] = n
            self.shares[(item_id, sig[0], sig[1])] = answer_share(answer)
            if answer.get("key"):
                self._answered[item_id] = kept_part(answer)     # (CLOSED-2)
            else:
                self._answered.pop(item_id, None)
            self._failed.discard(item_id)
            if self._token is None or known == self._token[1]:
                self._since.add(item_id)            # (an answer to an ask made before the known words moved: not)
                self.hurried.discard(item_id)
            elif self._sig is not None and self._sig[1] == self._token[1]:
                return                              # (CLOSED-2: ... nor does it push out the ones shown under today's)
            if sig != self._sig:                   # a new plan or known words (rare): its answers gathered once
                self._sig = sig
                self._current = {i: v for (i, p, k), v in self.kept.items() if (p, k) == sig}
            else:
                self._current[item_id] = n          # A4: merged, never the whole dict made again per answer
            self.answers += 1
            self._moved = True
            if self._due:
                return                              # its hand-on is waiting already: this answer goes with it
            wait = 0.0 if self._handed_at is None else self._handed_at + self._every - self._clock()
            if wait > 0:
                self._due = True
        if wait > 0:
            self._later(wait, self.flush)
        else:
            self.flush()

    def flush(self):
        """Hand on what the answers moved since the last hand-on (any thread) — nothing when nothing moved (S19), or
        when it comes to the numbers last handed on (S2: no build), or when they are another language's: a switch
        while the hand-on waited on its timer (A4A-4)."""
        language = self.language
        with self._lock:
            self._due = False
            self._language_locked(language)
            if not self._moved:
                return
            self._moved = False
            self._handed_at = self._clock()
            out = dict(self._current)
            if out == self._handed:
                return                              # S2: nothing moved, nothing handed on (no build)
            self._handed = out
            self.handed += 1
        if self.on_change is not None:
            try:
                self.on_change(out)
            except Exception as e:
                print(f"New arrivals: the numbers couldn't be handed on: {e!r}")

    def estimates_locked(self):
        return dict(self._current)

    def estimates(self):
        with self._lock:
            return self.estimates_locked()

    def figures(self, item_id):
        """(Any thread.) An arrival's estimate as the numbers' table holds a row — (known, counted, N new, known
        sentences) — the N new the one the tray shows; (0, 0, N new, None) when it counted no token (no %), (0, 0,
        None, None) when its answer failed (the tray's dash); None while its answer hasn't come under the plan and the
        known words as they stand (another language's, or one asked before a Generate or a known-words change: then the
        shown files are asked again, `recheck` — as the tray does when it opens, the worker's cache answering what
        didn't move). Nothing counted here: the plan's key and the known words' file looked at (one stat). While None,
        `item_id` is asked again once as a press (UKAI-FAST: `hurried`, until its answer comes)."""
        with self._lock:
            if self._lang != self.language:
                return None                 # (switched: the new library's view asks its own first, `want`)
        try:
            token = self._read_token()
        except Exception:
            token = None
        hurry = False
        with self._lock:
            moved = token != self._token
            if moved or (self._lang == self.language and item_id not in self._since):
                hurry = item_id not in self.hurried     # UKAI-FAST: Ukai waits on it — asked again once, as a press
                self.hurried.add(item_id)
            waiting = not moved and (self._lang != self.language or item_id not in self._since)
            if not moved and not waiting:
                if item_id in self._failed:
                    return 0, 0, None, None
                n = self._current.get(item_id)
                share = self.shares.get((item_id,) + self._sig) if self._sig is not None else None
        if waiting:
            if hurry:
                self._run(lambda: self._hurry(item_id))
            return None
        if moved:
            self.recheck()                  # (the hurried ones asked as a press with the rest)
            return None
        if n is None or share is None:
            return None
        if share[1] is None:
            return 0, 0, n, None
        return share[0], share[1], n, share[2]


# --- the inset ------------------------------------------------------------------------------------------------------- #
class ArrivalsInset(QToolButton):
    """The header's New arrivals: a cut pill with its covers, words and count; a click opens the tray (the shell)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("arrivals")
        self.setText(strings.ARRIVALS)
        self.setToolTip(strings.ARRIVALS_TIP.format(n=0))
        self.setAccessibleName(strings.ARRIVALS_NAME.format(n=0))
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.count = 0
        self.titles = ()
        self.refs = ()                       # --- W3.2 L3: the covers' records, beside `titles`
        self.keys = ()                       # the newest arrivals' keys (its covers')
        self._rows = 0                       # A4: how many arrivals it last showed
        self._shown = None                   # A4: the view's arrivals last given (the same tuple: nothing to look at)
        self.bare = False                    # no room for its covers (`set_bare`)
        self.lit = False                     # its tray is open
        self.press = 0.0                     # 0 at rest, 1 sunk
        self.arrive = 1.0                    # an arrival's motion, 0 → 1 (1 at rest)
        self.fresh = 0                       # covers that are new in this arrival (they drop in)
        self._press_spring = None
        self._arrive_spring = None
        self._had = False                    # it has shown arrivals before (the first fill never moves)
        self.paints = 0                      # repaints asked (S19)
        self.arrivals_played = 0             # arrival motions started (tests)
        self.kept = 0                        # alpha 4 (Mattias #8): files a look kept out (the tray's foot says so)
        self.short = (0, "")                 # Kantan-B2 (AUDIT A3): short texts left out, and their line
        self.short_seen = 0                  # ... the count the tray last showed (it lights the inset only above it)
        self.setVisible(False)
        qcovers.notifier().ready.connect(self._cover_ready)        # --- W3.2 L3

    # --- W3.2 L3: a picture landing repaints the inset only when it shows that title
    def _cover_ready(self, work_id):
        if any(r is not None and r[0] == work_id for r in self.refs):
            self.update()
    # --- end W3.2 L3

    # --- what it shows ----------------------------------------------------------------------------------------- #
    def set_arrivals(self, arrivals, count):
        """The reader's arrivals and their file count. -> True when anything it shows changed (repainted only then)."""
        if arrivals is self._shown and count == self.count:
            return False                     # A4 (S19): the reader's same rows, nothing looked at again
        self._shown = arrivals
        top = newest(arrivals)               # A4: one pass for the three newest, never a sort of every arrival
        titles = tuple((a.cover_title or a.title or "") for a in top)
        keys = tuple(a.key for a in top)
        refs = tuple(getattr(a, "cover", None) for a in top)          # --- W3.2 L3: the newest's records, in order
        rows, before = len(arrivals), self._rows
        self._rows = rows
        if count == self.count and titles == self.titles and refs == self.refs:
            self.keys = keys
            return False                     # nothing it shows moved: nothing repainted
        self.refs = refs                                                # --- end W3.2 L3
        # A4: something came when there are more rows than before — never a set of every arrival's key (at 60,000,
        # 19 ms an arrival); the covers that drop in are the newest not among the newest before
        grew = rows - before
        moved = self._had and count > 0 and grew > 0 and self.window().isVisible()
        fresh = min(grew, sum(1 for k in keys if k not in self.keys))
        self.count, self.titles, self.keys = count, titles, keys
        self._describe()
        self._had = self._had or count > 0
        self.updateGeometry()
        if moved:
            self.fresh = fresh
            self._play_arrival()
        self.paints += 1
        self.update()
        return True

    def _describe(self):
        """Its tooltip, its name and whether it shows: with an arrival, or with files a look kept out (alpha 4: the
        tray's foot says so and brings them back — no arrival waiting, the inset is the way to it)."""
        count = self.count
        short = self.short[1] if self.short[0] else ""          # Kantan-B2: short texts left out, one line more
        if count == 0 and (self.kept or self._short_new()):
            lines = ([kept_out_words(self.kept)] if self.kept else []) + ([short] if short else [])
            if self.kept:
                tip = strings.ARRIVALS_KEPT_OUT_INSET_TIP.format(line=lines[0]) + ("\n" + short if short else "")
            else:
                tip = strings.ARRIVALS_SHORT_INSET_TIP.format(line=short)
            self.setToolTip(tip)
            self.setAccessibleName(strings.ARRIVALS_KEPT_OUT_NAME.format(arrivals=strings.ARRIVALS,
                                                                         line=" · ".join(lines)))
        else:
            one = count == 1
            tip = strings.ARRIVALS_TIP_ONE if one else strings.ARRIVALS_TIP.format(n=count)
            self.setToolTip(tip + ("\n" + short if short else ""))
            self.setAccessibleName(strings.ARRIVALS_NAME_ONE if one else strings.ARRIVALS_NAME.format(n=count))
        shown = count > 0 or self.kept > 0 or self._short_new()
        if self.isHidden() == shown:
            self.setVisible(shown)

    def set_kept_out(self, n):
        """Alpha 4 (Mattias #8, A4K-6): how many new files the looks kept out because they match removed ones. -> True
        when it changed (only then is anything set or repainted, S19)."""
        n = max(0, int(n or 0))
        if n == self.kept:
            return False
        self.kept = n
        self._describe()
        if not self.count:                   # it paints the kept-out files only with no arrival (S19, review)
            self.paints += 1
            self.updateGeometry()
            self.update()
        return True

    def _short_new(self):
        """Short texts left out that the tray hasn't shown yet: only they light the inset on their own."""
        return self.short[0] > self.short_seen

    def short_shown(self):
        """The tray showed the short texts' line: their count no longer lights the inset by itself (a readme never
        holds it lit for good); a later look leaving more out lights it again."""
        if self.short[0] <= self.short_seen:
            return
        self.short_seen = self.short[0]
        self._describe()
        if not self.count:
            self.paints += 1
            self.updateGeometry()
            self.update()

    def set_short(self, n, line):
        """Kantan-B2 (AUDIT A3, finding 9): how many loose texts the looks left out as too short, and their line. -> True
        when it changed (only then is anything set or repainted, S19)."""
        held = (max(0, int(n or 0)), line if n else "")
        if held == self.short:
            return False
        self.short = held
        self.short_seen = min(self.short_seen, held[0])         # fewer now: a later rise is news again
        self._describe()
        if not self.count:
            self.paints += 1
            self.updateGeometry()
            self.update()
        return True

    def set_lit(self, on):
        if bool(on) != self.lit:
            self.lit = bool(on)
            self.update()

    # --- motion -------------------------------------------------------------------------------------------------- #
    def _set_press(self, v):
        self.press = v
        self.update()

    def _set_arrive(self, v):
        self.arrive = max(0.0, min(1.0, v))
        self.update()

    def _play_arrival(self):
        """The covers part, the new one drops in from 10 px, the count lifts once (Reduced motion: at rest at once)."""
        self.arrivals_played += 1
        if self._arrive_spring is not None:
            self._arrive_spring.stop()
        self.arrive = 0.0
        self._arrive_spring = motion.clock().spring(self._set_arrive, 0.0, 1.0, owner=self,
                                                    **motion.preset("drag-part"))

    def _sink(self, down):
        name = "press" if down else "release"
        target = 1.0 if down else 0.0
        s = self._press_spring
        if s is not None and s.alive:
            s.retarget(target, **motion.preset(name))
        else:
            self._press_spring = motion.clock().spring(self._set_press, self.press, target, owner=self,
                                                       **motion.preset(name))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._sink(True)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._sink(False)
        super().mouseReleaseEvent(event)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    # --- size and paint ------------------------------------------------------------------------------------------- #
    def _metrics(self):
        f = _fz()
        return {"h": round(32 * f), "left": round(8 * f), "right": round(12 * f), "gap": round(9 * f),
                "cw": round(14 * f), "ch": round(20 * f), "over": round(6 * f)}

    def covers_room(self):
        """What its covers take of the header, shown or not (`shell.HeaderFit`)."""
        m, n = self._metrics(), len(self.titles)
        return self._covers_w(m, n) + m["gap"] if n else 0

    def set_bare(self, bare):
        """Without its covers, in a header with no room for them: its words and its count stay."""
        if bare != self.bare:
            self.bare = bare
            self.updateGeometry()
            self.update()

    def _covers_w(self, m, n=None):
        n = (0 if self.bare else len(self.titles)) if n is None else n
        return 0 if not n else m["cw"] + (n - 1) * (m["cw"] - m["over"])

    def _counted(self):
        """Its count is drawn — never a 0 when it shows only for the files kept out (alpha 4, review) or the short
        texts left out (Kantan-B2)."""
        return bool(self.count) or not (self.kept or self._short_new())

    def sizeHint(self):
        m = self._metrics()
        words = rows.TEXT.metrics("level", 600).horizontalAdvance(strings.ARRIVALS)
        count = rows.TEXT.metrics("level", 700).horizontalAdvance(f"{self.count:,}") if self._counted() else 0
        covers = self._covers_w(m)
        w = m["left"] + covers + (m["gap"] if covers else 0) + words + (m["gap"] + count if count else 0) + m["right"]
        return QSize(w, m["h"])

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        m = self._metrics()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        dpr = self.devicePixelRatioF() or 1.0
        h = min(self.height(), m["h"])
        top = (self.height() - h) / 2
        r = QRectF(0.5, top + 0.5, self.width() - 1, h - 1)
        radius = r.height() / 2
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        p.fillPath(path, rows.c("cut"))
        p.save()                                       # the walls, inside the cut: the top in shadow, the lower lit
        p.setClipPath(path)
        sink = 1.5 * self.press
        p.fillRect(QRectF(r.left(), r.top(), r.width(), 2 + sink), rows.c("cut-wall-top"))
        p.fillRect(QRectF(r.left(), r.bottom() - 1, r.width(), 1), rows.c("cut-wall-low"))
        if self.press > 0.01 or self.lit:              # pressed (or its tray open) the lower wall lights: the iris
            p.setOpacity(max(self.press, 0.6 if self.lit else 0.0))
            lg = QLinearGradient(QPointF(r.left() + radius, 0), QPointF(r.right() - radius, 0))
            for pos, colour in theme.IRIS.get(style.current()[0], theme.IRIS[theme.DEFAULT_THEME]):
                lg.setColorAt(pos, style.qcolor(colour))
            pen = QPen(lg, 1.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            y = r.bottom() - 1.2
            p.drawLine(QPointF(r.left() + radius * 0.8, y), QPointF(r.right() - radius * 0.8, y))
            p.setOpacity(1.0)
        p.restore()
        p.setPen(QPen(rows.c("cut-wall-top"), 1))      # its rim
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        mid = top + h / 2 + sink
        x = m["left"]
        t = self.arrive
        n = 0 if self.bare else len(self.titles)
        step = m["cw"] - m["over"]
        for i in range(n - 1, -1, -1):                 # the oldest under, the newest on top
            title = self.titles[i]
            cx = x + i * step
            cy = mid - m["ch"] / 2
            alpha = 1.0
            if t < 1.0:
                if i < self.fresh:                     # the new one drops in from 10 px above
                    cy -= 10 * (1 - t)
                    alpha = t
                else:                                  # the others part: from a step to the left of where they rest
                    cx -= self.fresh * step * (1 - t)
            ref = self.refs[i] if i < len(self.refs) else None     # --- W3.2 L3: its own picture once decoded
            pix = qcovers.pixmap_for(ref, title, m["cw"], m["ch"], dpr, "stack")
            ring = QRectF(cx - 1.5, cy - 1.5, m["cw"] + 3, m["ch"] + 3)
            p.setOpacity(alpha)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rows.c("surface"))
            p.drawRoundedRect(ring, theme.RADII["cover-stack"] + 1, theme.RADII["cover-stack"] + 1)
            p.drawPixmap(QPointF(cx, cy), pix)
            p.setOpacity(1.0)
        if n:
            x += self._covers_w(m) + m["gap"]
        ink = rows.c("ink")
        w, _cut = rows.TEXT.draw(p, x, mid, strings.ARRIVALS, "level", self.width(), ink, weight=600, elide=False)
        x += w + m["gap"]
        lift = -2.0 * math.sin(math.pi * t) if t < 1.0 else 0.0     # the count lifts once
        if self._counted():
            rows.TEXT.draw(p, x, mid + lift, f"{self.count:,}", "level", self.width(), rows.c("accent"), weight=700,
                           elide=False)
        if self.hasFocus():
            p.setPen(QPen(rows.c("accent"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), radius - 1, radius - 1)
        p.end()


# --- the tray's rows: a model of keys and a painted list (A4) ------------------------------------------------------- #
# The tray is a list view over a model of keys — a group's head ("head:<kind>", its widget on the row: the eyebrow and
# its buttons) then its arrivals (`Arrival.key`) — painted by `TrayDelegate` as the rows always looked (cover, title,
# the one line, the number, the icon square, ⋯). An arrival that comes or goes is a row inserted or removed
# (`TrayModel.apply`), never the list made again; the model is only brought up to date while the tray is open (a
# view that comes while it is closed waits for `open`), and the list lays itself out in batches (no step of it holds
# the window's thread at 20,000 rows).
HEAD = "head:"
_KEY = operator.attrgetter("key")
BACK_S = 10.0              # HIER-P1: s an Undo's rows painted back wait for its undo to land (then the store's views)
MOVED_KEPT = 16            # HIER-P1: the newest saved tray moves whose rows Ctrl+Z puts back at its press
SETTLE_VIEWS = 2           # Kura-NA: the reader's views after a skip is saved before its pressed rows are the store's
PARTS = ("more", "icon", "number")          # a row's controls, hit-tested in this order (anything else: the row)


def row_metrics():
    f = _fz()
    size = style.current()[1]
    vpad, hpad = theme.SPACING["tray-row"]
    return {"v": round(vpad * f), "h": round(hpad * f), "cw": round(theme.size("row-cover-w", size)),
            "ch": round(theme.size("row-cover-h", size)), "gap": round(12 * f),
            "to_number": round(theme.size("title-to-number", size)), "sq_gap": round(6 * f),
            "side": round(theme.size("icon-square", size)), "number": round(theme.size("arrival-number", size)),
            "space": round(2 * f)}


def row_height(m=None):
    """A row's height on the list: the cover and its padding, and the 2 · fz between rows."""
    m = m or row_metrics()
    return m["ch"] + 2 * m["v"] + m["space"]


def row_parts(rect, m=None):
    """A row's parts in `rect` (its slot on the list, the space below it included): {"row", "cover", "number", "icon",
    "more"} as QRects, and "text_right", where the title and its line stop — 28 · fz short of the number (A2 #96)."""
    m = m or row_metrics()
    r = QRect(rect.left(), rect.top(), rect.width(), rect.height() - m["space"])
    h, top, side = r.height(), r.top(), m["side"]
    x = r.left() + r.width() - m["h"] - side
    more = QRect(x, top + (h - side) // 2, side, side)
    x -= m["sq_gap"] // 2 + side
    icon = QRect(x, top + (h - side) // 2, side, side)
    x -= m["sq_gap"] + m["number"]
    number = QRect(x, top, m["number"], h)
    cover = QRect(r.left() + m["h"], top + (h - m["ch"]) // 2, m["cw"], m["ch"])
    return {"row": r, "cover": cover, "number": number, "icon": icon, "more": more,
            "text_right": number.left() - m["to_number"]}


def part_tip(arrival, part):
    """A part's tooltip: the icon named first (A2 behaviour 118), ⋯'s, the number's (its episodes, "an estimate")."""
    if part == "icon":
        return strings.TRAY_ICON[icon_of(arrival)][1]
    if part == "more":
        return strings.TRAY_MORE_TIP
    if part == "number":
        return arrival.tip
    if part == "row":                # a6 #3: the full title (the painted one is cut), as Current's; a5-2: then the 🎧's
        return rows.heard_tip(arrival)
    return None


def _paint_square(p, rect, kind, hot):
    """An icon square (↑ Top, ✓ Finished, ⋯): one size on every row; ⋯ only grounded under the hand."""
    r = QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5)
    if kind != "more":
        p.setPen(QPen(rows.c("line-hi"), 1))
        p.setBrush(rows.c("overlay-hover") if hot else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, theme.RADII["icon-button"], theme.RADII["icon-button"])
    elif hot:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c("overlay-hover"))
        p.drawRoundedRect(r, theme.RADII["icon-button"], theme.RADII["icon-button"])
    s = min(r.width(), r.height()) * 0.52
    box = QRectF(r.center().x() - s / 2, r.center().y() - s / 2, s, s)
    colour = rows.c("ok") if kind == "finished" else rows.c("ink") if hot else rows.c("overlay-ink-dim")
    rows.icon(p, {"top": "up", "finished": "check", "more": "more"}[kind], box, colour)


def _paint_number(p, rect, text):
    """The big *N new / ep* in its fixed column, right-aligned; the dash dimmer."""
    big, unit = text
    fb = rows.TEXT.metrics("arrival-number")
    fu = rows.TEXT.metrics("new-per-episode")
    total = fb.height() + fu.height() - 4
    y0 = rect.top() + (rect.height() - total) / 2
    dash = big == strings.TRAY_NUMBER_NONE
    rows.TEXT.draw(p, rect.left(), y0 + fb.height() / 2, big, "arrival-number", rect.width(),
                   rows.c("overlay-ink-faint" if dash else "ink"), align="right", elide=False)
    rows.TEXT.draw(p, rect.left(), y0 + fb.height() - 4 + fu.height() / 2, unit, "new-per-episode", rect.width(),
                   rows.c("overlay-ink-dim"), align="right")


def paint_row(p, rect, a, hot=None, focused=False, picked=False, dpr=1.0, m=None):
    """One arrival's face in `rect` (its slot): cover · title · its one line · the number · the icon · ⋯ — `hot`, the
    part under the hand ("row" or a control: the row lit), `focused` its keyboard ring, `picked` the picks' wash."""
    m = m or row_metrics()
    parts = row_parts(rect, m)
    row = parts["row"]
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    r = QRectF(row).adjusted(2, 1, -2, -1)
    if picked:                                       # Current's picked row: the wash ringed in the accent (LM11b G4)
        p.setPen(QPen(rows.c("accent"), 1.5))
        p.setBrush(rows.c("row-picked"))
        radius = theme.DRAG["placeholder-radius"]
        p.drawRoundedRect(r.adjusted(0.75, 0.75, -0.75, -0.75), radius, radius)
    elif hot is not None or focused:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c("overlay-hover"))
        p.drawRoundedRect(r, theme.RADII["r-sm"], theme.RADII["r-sm"])
    if focused:
        p.setPen(QPen(rows.c("accent"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), theme.RADII["r-sm"], theme.RADII["r-sm"])
    cover = parts["cover"]
    p.drawPixmap(QPointF(cover.left(), row.top() + (row.height() - m["ch"]) / 2),
                 qcovers.pixmap_for(getattr(a, "cover", None), a.cover_title or a.title, m["cw"], m["ch"], dpr,
                                    "row"))                                     # W3.2 L3
    x = cover.left() + m["cw"] + m["gap"]
    right = parts["text_right"]
    width = max(0, right - x)
    fm_t = rows.TEXT.metrics("row-title")
    fm_l = rows.TEXT.metrics("row-sub")
    block = fm_t.height() + 2 + fm_l.height()
    y_title = row.top() + (row.height() - block) / 2 + fm_t.height() / 2
    y_line = y_title + fm_t.height() / 2 + 2 + fm_l.height() / 2
    rows.TEXT.draw(p, x, y_title, rows.heard_title(a), "row-title", width, rows.c("ink"))     # a5-2: 🎧 before
    lx = x
    chip_ink = theme.SOURCE_INK.get(a.source)
    chip = style.qcolor(chip_ink) if chip_ink else rows.c("overlay-ink-dim")
    fm_c = rows.TEXT.metrics("source-chip")
    cw = fm_c.horizontalAdvance(a.chip) + 10
    ch = fm_c.height() + 2
    if cw < width:
        box = QRectF(lx, y_line - ch / 2, cw, ch)
        border = style.qcolor(chip_ink) if chip_ink else rows.c("overlay-ink-faint")
        border.setAlphaF(0.55)
        p.setPen(QPen(border, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box, theme.RADII["source-chip"], theme.RADII["source-chip"])
        rows.TEXT.draw(p, lx, y_line, a.chip, "source-chip", cw, chip, align="centre", elide=False)
        lx += cw + 8
    tones = {"dim": "overlay-ink-dim", "ok": "ok", "warn": "warn"}
    for k, (text, tone) in enumerate(a.parts):
        if lx >= right:
            break
        if k:
            w, _c = rows.TEXT.draw(p, lx, y_line, " · ", "row-sub", right - lx, rows.c("overlay-ink-faint"))
            lx += w
        w, _c = rows.TEXT.draw(p, lx, y_line, text, "row-sub", right - lx, rows.c(tones.get(tone, "overlay-ink-dim")))
        lx += w
    _paint_number(p, parts["number"], number_text(a))
    _paint_square(p, parts["icon"], icon_of(a), hot == "icon")
    _paint_square(p, parts["more"], "more", hot == "more")
    p.restore()


class TrayModel(QStandardItemModel):
    """The tray's rows as keys (C++ rows: laying out 20,000 calls no Python per row). `keys` / `objs` mirror its rows
    (a head's group, or an arrival); `paints[key]` counts each row's repaints asked (S19's tests)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.keys = []
        self.objs = []
        self.keyset = set()                     # `keys` as a set, kept as rows come and go
        self._rows = None                       # {key: row}, made when asked after rows came or went (A4A-3)
        self.paints = collections.Counter()
        self.heads = {}                         # a head's key -> its row height
        self.size_of = lambda key: QSize(0, row_height())
        self.changed = 0                        # rows inserted, removed or repainted by the last `apply`
        self.gone_heads = []                    # heads' keys removed (their widgets go with their rows)
        self.gone_keys = []                     # every key removed since the tray last looked (its picks let go)

    def obj(self, row):
        return self.objs[row] if 0 <= row < len(self.objs) else None

    def row_of(self, key):
        """`key`'s row, or -1 — one lookup (the map made once after rows came or went, never a search per key)."""
        rows_ = self._rows
        if rows_ is None:
            rows_ = self._rows = {k: i for i, k in enumerate(self.keys)}
        return rows_.get(key, -1)

    def content_height(self, row_h):
        return (len(self.keys) - len(self.heads)) * row_h + sum(self.heads.values())

    def make(self, keys, objs):
        """The rows' items, not yet on the list -> (items, {head key: its row height}): an arrival's a copy of one
        made once (its size and flags), named for the screen reader."""
        size = self.size_of("")
        proto = QStandardItem()
        proto.setSizeHint(size)
        proto.setFlags(Qt.ItemFlag.ItemIsEnabled)
        out, heads = [], {}
        for key, obj in zip(keys, objs):
            if key.startswith(HEAD):
                it = QStandardItem(obj.label)
                head = self.size_of(key)
                it.setSizeHint(head)
                it.setFlags(Qt.ItemFlag.NoItemFlags)    # the keyboard walks the arrivals only: a head's buttons Tab
                heads[key] = head.height()
            else:
                it = proto.clone()
                it.setText(obj.accessible)
            out.append(it)
        return out, heads

    def _insert(self, at, keys, objs, made=None):
        if not keys:
            return
        items, heads, part = made if made is not None else self.make(keys, objs) + (None,)
        self.invisibleRootItem().insertRows(at, items)
        self.heads.update(heads)
        self.keys[at:at] = keys
        if part is not None and len(part) >= len(self.keyset):
            part |= self.keyset                    # (a fill's: its keys' set made with its items, the few joined in)
            self.keyset = part
        else:
            self.keyset.update(keys)
        self._rows = None
        self.objs[at:at] = objs
        self.paints.update(keys)
        self.changed += len(keys)

    def _remove(self, at, n):
        if n <= 0:
            return
        self.removeRows(at, n)
        for k in self.keys[at:at + n]:
            self.keyset.discard(k)
            if self.heads.pop(k, None) is not None:
                self.gone_heads.append(k)
        self.gone_keys += self.keys[at:at + n]
        del self.keys[at:at + n]
        del self.objs[at:at + n]
        self._rows = None
        self.changed += n

    def _remove_where(self, gone):
        """Remove the rows whose index is in `gone` (a set), in runs, from the bottom."""
        i = len(self.keys) - 1
        while i >= 0:
            if i not in gone:
                i -= 1
                continue
            j = i
            while j - 1 >= 0 and (j - 1) in gone:
                j -= 1
            self._remove(j, i - j + 1)
            i = j - 1

    def _refresh(self, rows_):
        """Rows whose object changed: their text and their repaint (that row alone)."""
        for i in rows_:
            key, obj = self.keys[i], self.objs[i]
            it = self.item(i)
            if it is not None:
                it.setText(obj.accessible if not key.startswith(HEAD) else obj.label)
            idx = self.index(i, 0)
            self.dataChanged.emit(idx, idx)
            self.paints[key] = self.paints.get(key, 0) + 1
            self.changed += 1

    def append(self, keys, objs, made=None):
        """`keys` (with their objects; `made`: their items and heads from `make`, and `keys` as a set) added under
        the last row, in one insert — a fill's last step. -> the rows added."""
        self.changed = 0
        self._insert(len(self.keys), keys, objs, made)
        return self.changed

    def apply(self, new_keys, new_objs):
        """The rows become `new_keys` (each with its object in `new_objs`) by inserts, removes and repaints of the
        rows that changed — never a reset. -> the number of rows changed (0: nothing touched)."""
        self.changed = 0
        keys = self.keys
        if new_keys == keys:
            self._take(new_objs)
            return self.changed
        n_old, n_new = len(keys), len(new_keys)
        top = min(n_old, n_new)
        p = next(itertools.compress(itertools.count(), map(operator.ne, keys, new_keys)), top)   # the first that differs
        d = n_new - n_old
        came = new_keys[p:p + d] if d > 0 else ()
        if d > 0 and keys[p:] == new_keys[p + d:] and len(set(came)) == d and self.keyset.isdisjoint(came):
            self._insert(p, came, new_objs[p:p + d])                # rows came in at one place (an arrival)
        elif d < 0 and keys[p - d:] == new_keys[p:]:                # rows went from one place (a placement)
            self._remove(p, -d)
        else:
            if len(set(new_keys)) != len(new_keys):                # never two rows on one key (the model's identity)
                new_keys = _unique(new_keys)
            self._reorder(new_keys, new_objs)
        self._take(new_objs)
        return self.changed

    def _take(self, new_objs):
        """The rows' keys are the wanted ones: the objects that changed taken in, those rows alone repainted."""
        moved = list(itertools.compress(range(len(new_objs)), map(operator.is_not, new_objs, self.objs)))
        self.objs = list(new_objs)
        self._refresh(moved)

    def _reorder(self, new_keys, new_objs):
        """The general case: the rows gone removed, those that moved out of order taken out (all but the longest run
        already in order), then every missing row inserted where it goes."""
        where = {k: n for n, k in enumerate(new_keys)}
        self._remove_where({i for i, k in enumerate(self.keys) if k not in where})
        pos = [where[k] for k in self.keys]
        keep = _longest_rising(pos)
        self._remove_where(set(range(len(pos))) - keep)
        held = set(self.keys)
        i = 0
        while i < len(new_keys):
            if i < len(self.keys) and self.keys[i] == new_keys[i]:
                i += 1
                continue
            j = i
            while j < len(new_keys) and new_keys[j] not in held:
                j += 1
            self._insert(i, new_keys[i:j], new_objs[i:j])
            i = j


def _unique(keys):
    seen, out = set(), []
    for k in keys:
        while k in seen:
            k = f"{k}+"
        seen.add(k)
        out.append(k)
    return out


def _longest_rising(seq):
    """The indices of a longest strictly rising run (not contiguous) of `seq` — the rows left where they are."""
    tails, tails_at, prev = [], [], [-1] * len(seq)
    for i, v in enumerate(seq):
        k = bisect.bisect_left(tails, v)
        if k == len(tails):
            tails.append(v)
            tails_at.append(i)
        else:
            tails[k] = v
            tails_at[k] = i
        prev[i] = tails_at[k - 1] if k else -1
    out, i = set(), tails_at[-1] if tails_at else -1
    while i >= 0:
        out.add(i)
        i = prev[i]
    return out


class TrayDelegate(QStyledItemDelegate):
    """Paints an arrival's row (`paint_row`); a head's row is its widget's. No size hint of its own: each row's is the
    model's (laid out without Python)."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def paint(self, p, option, index):
        view = self.view
        model = view.model()
        key = model.keys[index.row()] if index.row() < len(model.keys) else None
        if key is None or key.startswith(HEAD):
            return
        a = model.objs[index.row()]
        hot = view.hot[1] if view.hot is not None and view.hot[0] == key else None
        focused = view.focus_visible and view.hasFocus() and view.currentIndex().row() == index.row()
        paint_row(p, option.rect, a, hot=hot, focused=focused, picked=view.picked(key),
                  dpr=view.viewport().devicePixelRatioF() or 1.0)


class TrayList(QTableView):
    """The tray's list: hover, tooltips and presses by a row's parts — the icon square acts, ⋯ opens its menu, a press
    on the row that travels `drag-start-px` drags it; Tab and ↑ ↓ walk the arrivals, Enter is the row's icon, the
    menu key its ⋯. One column, no headers, no grid: a table only for its rows' heights (fix3, the verifier's finding
    6) — a list lays every row out again on each insert (~3 ms at 20,000, 10 at 60,000, and an arrival or a fill's
    insert is one), a table's rows are its row header's sections (each an arrival's height, a head's set alone), so an
    insert costs the rows inserted, never the tray's size."""

    def __init__(self, tray):
        super().__init__(tray)
        self.tray = tray
        self.setObjectName("traylist")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setShowGrid(False)
        self.setCornerButtonEnabled(False)
        corner = self.findChild(QAbstractButton)                 # the table's own corner button, never shown (no
        if corner is not None:                                   # headers): named as the list, as every control is
            corner.setAccessibleName(strings.TRAY_NAME)
            corner.setToolTip(strings.TRAY_NAME)
        self.setWordWrap(False)
        self.horizontalHeader().hide()
        self.horizontalHeader().setStretchLastSection(True)      # the one column as wide as the list
        sections = self.verticalHeader()
        sections.hide()
        sections.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        sections.setMinimumSectionSize(1)
        sections.setDefaultSectionSize(row_height())             # an arrival's row; a head's is set on its row
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setTabKeyNavigation(True)                            # Tab walks the rows (then on past the last)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setAutoFillBackground(False)
        self.setAccessibleName(strings.TRAY_NAME)
        self.hot = None                  # (key, part) under the hand
        self.focus_visible = False       # the keyboard moved last: the current row shows its ring
        self._press = None               # (key, part, pos) of a left press
        self.setItemDelegate(TrayDelegate(self))

    def picked(self, key):
        return key in self.tray.picks

    def paintEvent(self, event):
        super().paintEvent(event)
        self.tray.painted()

    # --- S19: rows put on under what shows repaint nothing ------------------------------------------------------ #
    def quietly_under(self, at, insert):
        """`insert()` (rows put on from row `at`), laid out at once; when `at` is under the last row that shows, the
        layout's repaint of the whole list is dropped (fix3: nothing on screen moved — the scroll bar, its own widget,
        shows the new length). -> True when it was quiet."""
        vp = self.viewport()
        last = self.rowAt(vp.height() - 1) if self.isVisible() else -1
        if not 0 <= last < at:
            insert()
            return False
        vp.setAttribute(Qt.WidgetAttribute.WA_UpdatesDisabled, True)     # (the attribute alone: setUpdatesEnabled
        try:                                                               # would repaint it all when turned back)
            insert()
            self.executeDelayedItemsLayout()
        finally:
            vp.setAttribute(Qt.WidgetAttribute.WA_UpdatesDisabled, False)
        return True

    # --- where things are ------------------------------------------------------------------------------------------- #
    def at(self, pos):
        """(key, part) at a viewport point: part one of PARTS or "row"; (None, None) off the arrivals."""
        idx = self.indexAt(pos)
        model = self.model()
        if not idx.isValid() or idx.row() >= len(model.keys):
            return None, None
        key = model.keys[idx.row()]
        if key.startswith(HEAD):
            return None, None
        parts = row_parts(self.visualRect(idx))
        for name in PARTS:
            if parts[name].contains(pos):
                return key, name
        return key, "row"

    def row_of(self, key):
        return self.model().row_of(key)

    def update_key(self, key):
        """That row alone repainted (when it is on the list)."""
        row = self.row_of(key)
        if row >= 0:
            self.update(self.model().index(row, 0))

    def _set_hot(self, hot):
        if hot != self.hot:
            old, self.hot = self.hot, hot
            for h in (old, hot):
                if h is not None:
                    self.update_key(h[0])

    # --- the hand --------------------------------------------------------------------------------------------------- #
    def mousePressEvent(self, event):
        self.focus_visible = False
        self._press = None
        if event.button() == Qt.MouseButton.LeftButton:
            key, part = self.at(event.position().toPoint())
            plain = not event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            if plain and part != "more" and key not in self.tray.picks:
                self.tray.clear_picks()              # A4: a plain press lets the picks go (⋯ keeps them; a picked
            if key is not None:                      # row's press keeps them for its drag, its release lets them go)
                self._press = (key, part, event.position())
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            key, part, at = self._press
            d = event.position() - at
            if part in ("row", "number") and math.hypot(d.x(), d.y()) >= theme.MOTION["drag-start-px"]:
                self._press = None
                self.tray.start_drag(key, event.globalPosition().toPoint())
            return
        key, part = self.at(pos)
        self._set_hot((key, part) if key is not None else None)
        bubble = getattr(self.tray.win, "tooltips", None)
        if bubble is not None:
            bubble.hide_part_unless(self.viewport(), pos)          # a part's bubble goes when the hand leaves it
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        press, self._press = self._press, None
        if press is None or event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        event.accept()
        key, part = self.at(event.position().toPoint())
        if key != press[0] or part != press[1]:
            return                                   # let go somewhere else: nothing happens
        self.tray.released(key, part, event.modifiers())

    def mouseDoubleClickEvent(self, event):
        key, part = self.at(event.position().toPoint())
        if key is not None:
            event.accept()                           # never a second act (the press acts once, on its release)
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        """A4: a right-click on a row is its ⋯ (the picks' menu on a picked row), where the hand is."""
        key, _part = self.at(event.pos())
        if key is None:
            super().contextMenuEvent(event)
            return
        event.accept()
        self.tray.menu(key, at=event.globalPos())

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._set_hot(None)

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip:
            key, part = self.at(event.pos())
            a = self.tray.arrival(key) if key is not None else None
            tip = part_tip(a, part) if a is not None else None
            bubble = getattr(self.tray.win, "tooltips", None)   # a6 #3: the window's bubble, as Current's rows (it wraps
            rect = None                                           # a long title); Qt's own on a tray with no window
            if tip:
                parts = row_parts(self.visualRect(self.model().index(self.row_of(key), 0)))
                rect = parts[part]
                if part == "row":                                 # the title's words: up to the number, as Current's;
                    rect = QRect(rect.left(), rect.top(), parts["text_right"] - rect.left(), rect.height())
                    if not rect.contains(event.pos()):            # the gaps around it say nothing (no bubble that
                        tip = None                                # blinks as the hand passes)
            if tip:
                if bubble is not None:
                    bubble.request(self.viewport(), rect, tip)
                else:
                    QToolTip.showText(event.globalPos(), tip, self.viewport(), rect)
            else:
                if bubble is not None:
                    bubble.hide()
                else:
                    QToolTip.hideText()
                event.ignore()
            return True
        return super().viewportEvent(event)

    # --- the keys --------------------------------------------------------------------------------------------------- #
    def _step(self, forward):
        """The next (or previous) arrival's row from the current one, or -1 past the end."""
        keys = self.model().keys
        i = self.currentIndex().row() if self.currentIndex().isValid() else (-1 if forward else len(keys))
        i += 1 if forward else -1
        while 0 <= i < len(keys) and keys[i].startswith(HEAD):
            i += 1 if forward else -1
        return i if 0 <= i < len(keys) else -1

    def keyPressEvent(self, event):
        key = event.key()
        cur = self.currentIndex()
        keys = self.model().keys
        here = keys[cur.row()] if cur.isValid() and cur.row() < len(keys) else None
        if here is not None and here.startswith(HEAD):
            here = None
        if event.matches(QKeySequence.StandardKey.SelectAll):         # A4: Ctrl+A picks every row
            self.tray.pick_all()
            event.accept()
            return
        if key == Qt.Key.Key_Space and event.modifiers() & Qt.KeyboardModifier.ControlModifier and here is not None:
            self.tray.pick(here)                                        # Ctrl+Space: the keyboard's row, as Current's
            event.accept()
            return
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            forward = key == Qt.Key.Key_Tab and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            i = self._step(forward)
            if i < 0:
                self.focus_visible = False
                QWidget.focusNextPrevChild(self, forward)        # past the last row: on to the next control
            else:
                self._go(i)
            event.accept()
            return
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            i = self._step(key == Qt.Key.Key_Down)
            if i >= 0:
                self._go(i)
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and here is not None:
            a = self.tray.arrival(here)
            self.tray.act(a, icon_of(a))
            event.accept()
            return
        if (key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and event.modifiers() & Qt.KeyboardModifier.ShiftModifier)) \
                and here is not None:
            self.tray.menu(here)
            event.accept()
            return
        super().keyPressEvent(event)

    def _go(self, row):
        self.focus_visible = True
        old = self.currentIndex()
        self.setCurrentIndex(self.model().index(row, 0))
        self.scrollTo(self.currentIndex())
        if old.isValid():
            self.update(old)
        self.update(self.currentIndex())

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self.focus_visible = True
            if not self.currentIndex().isValid() or self.model().keys[self.currentIndex().row()].startswith(HEAD):
                i = self._step(event.reason() == Qt.FocusReason.TabFocusReason)
                if i >= 0:
                    self.setCurrentIndex(self.model().index(i, 0))
        if self.currentIndex().isValid():
            self.update(self.currentIndex())

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if self.currentIndex().isValid():
            self.update(self.currentIndex())


class _MoreMark:
    """A row's ⋯ marked while *Open its folder* is live (the press's arc on its raised ground, `press.widget_mark`'s
    look), over the row's ⋯ on the list."""

    def __init__(self, view, key):
        self.view, self.key, self.spinner = view, key, None

    def on(self):
        from app.qt import press as qpress
        if sip.isdeleted(self.view):
            return
        row = self.view.row_of(self.key)
        if row < 0:
            return
        more = row_parts(self.view.visualRect(self.view.model().index(row, 0)))["more"]
        s = self.spinner = qpress._Grounded(self.view.viewport())
        s.move(more.center().x() - s.width() // 2, more.center().y() - s.height() // 2)
        s.raise_()
        s.show()
        s.set_running(True)

    def off(self):
        from app.qt import press as qpress
        s, self.spinner = self.spinner, None
        if s is not None and not sip.isdeleted(s):
            qpress._let_go(s)                       # (its Python half kept until it goes: the press's one rule)


class _Fade(QWidget):
    """The tray's picture fading while a drag from it runs (painted opacity: no effect on a widget, 05 §5.3)."""

    def __init__(self, parent, pix, geometry):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.pix = pix
        self.alpha = 1.0
        self.setGeometry(geometry)

    def set_alpha(self, a):
        self.alpha = a
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setOpacity(self.alpha)
        p.drawPixmap(0, 0, self.pix)
        p.end()


class _Away(QObject):
    """A press outside the tray and its inset closes it, as Esc does — never one on an overlay over it (a toast's Undo,
    a confirmation), on its scrim or in a menu; the press goes on to what it was on."""

    def __init__(self, tray):
        super().__init__(tray)
        self.tray = tray

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape and self.tray.isVisible() \
                and self.tray.picks and isinstance(obj, QWidget) and self.tray.isAncestorOf(obj):
            self.tray.clear_picks()                  # A4: Esc lets the picks go first (as in Current); again, it closes
            return True
        if event.type() != QEvent.Type.MouseButtonPress or not self.tray.isVisible():
            return False
        if not isinstance(obj, QWidget):
            # a6 #4: a real press reaches a window (QWidgetWindow) first, then the widget under it; the widget's copy
            # is judged below. Judged here by its place alone, a pick in the ⋯ menu outside the tray closed it
            return False
        win = obj.window()
        if win is not None and win.windowType() == Qt.WindowType.Popup:
            return False                             # the ⋯ menu (it closes itself)
        w = obj
        while w is not None:
            if w is self.tray or w is self.tray.inset:
                return False
            if (isinstance(w, motion.Overlay) and w is not self.tray) or w.objectName() == "confirmscrim":
                return False
            w = w.parentWidget()
        at = event.globalPosition().toPoint()
        for w in (self.tray, self.tray.inset):
            if w.rect().contains(w.mapFromGlobal(at)):
                return False
        self.tray.close()
        return False


# --- the tray ------------------------------------------------------------------------------------------------------- #
class ArrivalsTray(motion.Overlay):
    """The overlay under the inset (see the module's doc). `win`: the shell (its `moves`, `toasts`, `dock`, `say`)."""
    how = "tray"
    shadow_name = "tray"
    focus = True

    def __init__(self, parent, inset, win):
        super().__init__(parent)
        self.inset = inset
        self.win = win
        self.setObjectName("arrivalstray")
        self.setAccessibleName(strings.TRAY_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        f = _fz()
        box = QVBoxLayout(self)
        box.setContentsMargins(round(10 * f), round(10 * f), round(10 * f), round(10 * f))
        box.setSpacing(round(4 * f))
        head = QHBoxLayout()
        head.setContentsMargins(round(6 * f), 0, 0, 0)
        self.heading = QLabel(strings.ARRIVALS, self)
        self.heading.setObjectName("trayheading")
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        head.addWidget(self.heading)
        self.loading = QLabel(strings.TRAY_LOADING, self)     # IK-6: a big tray's rows still coming in
        self.loading.setObjectName("trayloading")
        self.loading.setTextFormat(Qt.TextFormat.PlainText)
        self.loading.setToolTip(strings.TRAY_LOADING_TIP)
        self.loading.hide()
        head.addWidget(self.loading)
        head.addStretch(1)
        self.sort_button = QToolButton(self)                  # --- Mado-O: the sort screen, New arrivals' full view
        self.sort_button.setText(strings.TRAY_SORT_ALL)
        self.sort_button.setAccessibleName(strings.TRAY_SORT_ALL)
        self.sort_button.setToolTip(strings.TRAY_SORT_ALL_TIP)
        self.sort_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.sort_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sort_button.clicked.connect(lambda _c=False: self.sort_all())
        head.addWidget(self.sort_button)
        self.close_button = QToolButton(self)
        self.close_button.setText(strings.TRAY_CLOSE)
        self.close_button.setAccessibleName(strings.TRAY_CLOSE_NAME)
        self.close_button.setToolTip(strings.TRAY_CLOSE_TIP)
        self.close_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.clicked.connect(lambda _c=False: self.close())
        head.addWidget(self.close_button)
        box.addLayout(head)
        self.model = TrayModel(self)                # A4: the rows as a model, painted by a list
        self.model.size_of = self._size_of
        self.view = TrayList(self)
        self.view.setModel(self.model)
        box.addWidget(self.view, 1)
        # alpha 4 (Mattias #8, A4K-6): the foot — new files the looks kept out because they match files he removed, and
        # *Bring back* (the 🗑 list's Put back: the writer's `restore`, one Undo); hidden with none
        self.kept_box = QWidget(self)
        foot = QHBoxLayout(self.kept_box)
        foot.setContentsMargins(round(6 * f), round(4 * f), 0, 0)
        foot.setSpacing(round(6 * f))
        self.kept_line = QLabel(self.kept_box)
        self.kept_line.setObjectName("traykeptout")
        self.kept_line.setTextFormat(Qt.TextFormat.PlainText)
        self.kept_line.setToolTip(strings.ARRIVALS_KEPT_OUT_TIP)
        self.kept_line.setWordWrap(True)
        foot.addWidget(self.kept_line, 1)
        self.bring_back = QToolButton(self.kept_box)
        self.bring_back.setText(strings.ARRIVALS_BRING_BACK)
        self.bring_back.setAccessibleName(strings.ARRIVALS_BRING_BACK_NAME)
        self.bring_back.setToolTip(strings.ARRIVALS_BRING_BACK_TIP)
        self.bring_back.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.bring_back.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bring_back.clicked.connect(lambda _c=False: self.bring_back_kept())
        foot.addWidget(self.bring_back, 0, Qt.AlignmentFlag.AlignVCenter)
        self.kept_box.hide()
        box.addWidget(self.kept_box)
        # Kantan-B2 (AUDIT A3, finding 9): under it, the short texts the looks left out — words only, nothing to press
        self.short_line = QLabel(self)
        self.short_line.setObjectName("traykeptout")
        self.short_line.setTextFormat(Qt.TextFormat.PlainText)
        self.short_line.setToolTip(strings.ARRIVALS_SHORT_TIP)
        self.short_line.setWordWrap(True)
        self.short_line.setContentsMargins(round(6 * f), 0, 0, 0)
        self.short_line.hide()
        box.addWidget(self.short_line)
        self.short = (0, "")
        self.kept_out = (0, (), ())         # (how many, the Removes' trash ids, the folders they were kept out of)
        self.giving = None                  # a Bring back saving: the looks' last word on them, held meanwhile
        self.groups = ()                    # the view's arrival_groups last given (shown, or waiting for `open`)
        self._given = ()                    # Kura-NA: ... as the reader gave them (`groups` holds them without
        self.leaving = frozenset()          # the rows of `leaving`: item ids a skip takes, gone from its press —
        self._skips = {}                    # the union of each skip's own: {its token: [ids, saved]})
        self._back = {}                     # HIER-P1: an Undo's rows painted back ahead of the store's view — {its
        #                                     token: [rows, its change, its undo landed, views since, at, language,
        #                                     the reader's ask made at the landing (0: its answer came; None: none)]}
        self._moved_rows = collections.OrderedDict()    # ... the rows of the newest saved moves, by change (Ctrl+Z's, `undo_moved`)
        self._back_timer = QTimer(self)
        self._back_timer.setSingleShot(True)
        self._back_timer.timeout.connect(self._back_expired)
        self._applied = ()                  # ... and those the rows show (the model is brought up to date open only)
        self._target = ((), [], [], {})     # IK-6: (groups, the rows' keys, their objects, {head kind: its row})
        self._filling = False               # ... the rows coming in in steps (a first open at 20,000)
        self._filled_of = None              # ... the groups the rows on the list are the first rows of
        self._fill_timer = QTimer(self)
        self._fill_timer.setSingleShot(True)
        self._fill_timer.timeout.connect(self._fill_step)
        self._fill_after_paint = False      # ... the first step waits for the list's first paint (fix3)
        self._by_key = None                 # (groups, {key: arrival}) — `arrival(key)`, made when asked
        self._seeking = None                # Mado-SH: (key, found) — a search hit's row, until it is shown (`seek`)
        self.heads = {}                     # group kind -> (its head widget, its label, its button or None)
        self._head_objs = {}                # group kind -> its head's (kind, label) object (the same while unchanged)
        self._row_h = row_height()
        self.last_menu = None
        self.mine_too = None                # P4.1: *Mine them too* (A2 behaviour 101), `mine_too(item_ids)`; None: hidden
        self.question = None                # Remove's confirmation, while it asks
        self.fade = None
        self._dragging = False
        self._drag_watch = QTimer(self)
        self._drag_watch.setInterval(30)
        self._drag_watch.timeout.connect(self._drag_ended)
        self.paints = 0
        self.picks = set()                  # A4: the picked rows' keys (Ctrl / Shift+click, Ctrl+A)
        self._pick_anchor = None            # the row Ctrl picked last: a Shift range starts there
        rows.picks_join(self)               # A4 (picks): picks in one list at a time
        self.shadow = shadow.Follower(self, self.shadow_name)
        self._away = _Away(self)
        parent.installEventFilter(self)
        qcovers.notifier().ready.connect(self._cover_ready)        # --- W3.2 L3
        self.hide()

    # --- W3.2 L3: a picture landing repaints only the rows of that title on screen (none while it is closed)
    def _cover_ready(self, work_id):
        if not self.open_now():
            return
        view = self.view
        first = view.indexAt(QPoint(0, 0))
        last = view.indexAt(QPoint(0, view.viewport().height() - 1))
        start = first.row() if first.isValid() else 0
        end = last.row() if last.isValid() else len(self.model.keys) - 1
        for i in range(start, min(end, len(self.model.keys) - 1) + 1):
            a = self.model.objs[i]
            if getattr(a, "work_id", None) == work_id and not self.model.keys[i].startswith(HEAD):
                self.repaint_row(self.model.keys[i])

    def repaint_row(self, key):
        self.view.update_key(key)
    # --- end W3.2 L3

    # --- what it shows ------------------------------------------------------------------------------------------- #
    def open_now(self):
        """Open, opening, or faded under a drag from it (it comes back): its rows are kept up to date."""
        return self.isVisible() or motion.opening_of(self) is not None or self._dragging

    def set_groups(self, groups):
        """The reader's `View.arrival_groups`. -> True when anything changed: only the rows whose arrival is a new
        object are repainted; an unchanged view (the same tuple, S1's cache) touches nothing (S19). While the tray is
        closed the groups are only kept (no row work): `open` brings the rows up to date."""
        if groups is self._given:
            n = len(self._back)
            if n:
                self._settle_back(groups)                # (the answer an Undo waited for, nothing changed in it)
            return len(self._back) != n and self._leaving(force=True)
        self._given = groups
        if any(s[1] for s in self._skips.values()):
            self._settled(groups, view=True)             # (a saved skip's ids the store's view no longer holds)
        if self._back:
            self._settle_back(groups, view=True)         # HIER-P1: (an Undo's rows the store's view holds again)
        self.groups = self._without_leaving(groups)
        if self.open_now():
            self._apply()
        return True

    # --- Kura-NA: a skip's rows leave at its press, the store following ------------------------------------------ #
    def _without_leaving(self, groups):
        """`groups` without the rows every item of which a skip under way takes (`leaving`); the same tuple when none
        does (nothing looked at again while nothing leaves) — and (HIER-P1) with the rows an Undo puts back ahead of
        the store's view (`_back`) in their old places, those it doesn't hold yet."""
        gone = self.leaving
        back = self._coming_back(groups, gone) if self._back else ()
        if not gone and not back:
            return groups
        out, changed = [], False
        for g in groups:
            rows = tuple(a for a in g.rows if not (a.item_ids and gone.issuperset(a.item_ids))) if gone else g.rows
            if len(rows) == len(g.rows):
                out.append(g)
                continue
            changed = True
            if rows:
                out.append(g._replace(rows=rows, keys=tuple(map(_KEY, rows))))
        if back:
            changed = True
            kinds = {x.kind: n for n, x in enumerate(out)}
            into, lost = {}, {}
            for r in sorted(back, key=lambda r: (r[0], r[2])):      # (old places, ascending: each lands where it was)
                (into.setdefault(kinds[r[1]], []) if r[1] in kinds else lost.setdefault(r[1], [])).append(r)
            for k, rs in into.items():           # (one rebuild per group, however many rows come back: a mass Undo)
                rows = list(out[k].rows)
                for _pos, _kind, at, a, _g in rs:
                    rows.insert(min(at, len(rows)), a)
                out[k] = out[k]._replace(rows=tuple(rows), keys=tuple(map(_KEY, rows)))
            for rs in lost.values():             # (its group gone with it: back in its old place)
                pos, g = rs[0][0], rs[0][4]
                rows = tuple(r[3] for r in rs)
                out.insert(min(pos, len(out)), g._replace(rows=rows, keys=tuple(map(_KEY, rows))))
        return tuple(out) if changed else groups

    def _coming_back(self, groups, gone):
        """HIER-P1: the rows of `_back` to paint — [(group's place, kind, row's place, arrival, group)] — each one
        `groups` doesn't hold (by its files: the store's new row of them is its own) and no move under way takes."""
        held = {i for g in groups for a in g.rows for i in a.item_ids}
        keys = {a.key for g in groups for a in g.rows}
        out, seen, language = [], set(), getattr(self.win, "language", None)
        for e in self._back.values():
            if e[5] != language:
                continue                         # (taken from another library: `_settle_back` lets it go)
            for r in e[0]:
                a = r[3]
                ids = a.item_ids
                if a.key in keys or a.key in seen or held.issuperset(ids) or (gone and gone.issuperset(ids)):
                    continue
                seen.add(a.key)
                out.append(r)
        return out

    def _rows_of(self, ids):
        """HIER-P1: the rows shown that every one of whose files `ids` holds, where they are — [(group's place, kind,
        row's place, arrival, group)]: what an Undo puts back."""
        out = []
        for pos, g in enumerate(self.groups):
            for at, a in enumerate(g.rows):
                if a.item_ids and ids.issuperset(a.item_ids):
                    out.append((pos, g.kind, at, a, g))
        return out

    def leaves(self, ids, ticket):
        """HIER-P1 (every press first): a tray move — ✓ Finished, Up next, Soon, Goal, Dismiss (`act`, `act_many`,
        `finish`, `ask_remove`) — given for `ticket`: its rows leave in the press's own turn (Kura-NA's `leaving`, as
        Current's drop paints ahead), never after the store's round trip; nothing written (refused, ended unsaved):
        they come back; saved, the store's own view follows. Its Undo (the toast's, or Ctrl+Z) puts them back at its
        press, in their old places, until the store's view holds them again (`_back`). The tray emptied by it closes
        at once (A2 #32, as the view would). -> the ticket's `told(event)`."""
        ids = frozenset(ids)
        token = object()
        rows = self._rows_of(ids)
        language = getattr(self.win, "language", None)     # (its rows are this library's, whenever its Undo comes)
        self._skips[token] = [ids, False, 0, ticket]   # [its ids, saved, the store's views since, its ticket]
        self._leaving()
        if self.open_now() and not any(g.rows for g in self.groups) and not self.kept_out[0]:
            self.close()                                # (nothing left in it: the toast says what happened)

        def told(event):
            if sip.isdeleted(self):
                return
            if event in ("refused", "ended"):
                self._skips.pop(token, None)
                if self._back.pop(token, None) is not None:
                    self._leaving(force=True)          # (an Undo asked of what was never saved: the store's view)
                else:
                    self._leaving()
            elif event == "undone":
                self._skips.pop(token, None)
                if rows:
                    self._back_now(token, rows, ticket.change, language)
                self._leaving(force=True)
            elif event == "saved":
                change = ticket.change
                if change is not None and rows:
                    self._moved_rows[change] = (rows, language)
                    while len(self._moved_rows) > MOVED_KEPT:
                        self._moved_rows.popitem(last=False)
                if token in self._back:
                    self._back[token][1] = change      # (its Undo asked before the save: it waits for that undo)
                if token in self._skips:
                    self._skips[token][1] = True
                    self._settled(self._given)         # (the store's view may hold it already)
                    self.groups = self._without_leaving(self._given)
        return told

    def _back_now(self, token, rows, change, language):
        """HIER-P1: `rows` painted back now, for the undo of `change` (None: not saved yet — the save names it);
        `language`: the library they were taken from (another's view never shows them)."""
        self._back[token] = [rows, change, False, 0, time.monotonic(), language, None]
        self._arm_back()

    def _arm_back(self):
        """HIER-P1: the timer set for the soonest of `_back`'s own `BACK_S` (a newer Undo never pushes an older's back)."""
        if self._back:
            left = min(e[4] for e in self._back.values()) + BACK_S - time.monotonic()
            self._back_timer.start(max(int(left * 1000), 0) + 50)

    def undo_moved(self, change, how):
        """HIER-P1 (the drag controller): the undo of `change` — "asked" (Ctrl+Z naming it: a saved tray move's rows
        back at its press), "landed" (undone: its rows are the store's once its views hold them; a move's rows still
        kept out are let go — Ctrl+Z tells no move's own ticket) or "refused" (nothing undone: they leave again)."""
        if change is None:
            return False
        changed = False
        if how == "asked":
            kept = self._moved_rows.pop(change, None)
            if kept and not any(e[1] is change for e in self._back.values()):
                self._back_now(object(), kept[0], change, kept[1])
                changed = True
            for token, s in list(self._skips.items()):
                if len(s) > 3 and s[3].change is change:
                    del self._skips[token]
                    changed = True
        elif how == "landed":
            for token, s in list(self._skips.items()):
                if len(s) > 3 and s[3].change is change:
                    del self._skips[token]
                    changed = True
            mine = [e for e in self._back.values() if e[1] is change]
            ask = self._ask_view() if mine else None
            for e in mine:
                e[2], e[4], e[6] = True, time.monotonic(), ask      # (its BACK_S runs again from the landing)
            if self._back:                       # (no answer to wait for: let go of what the view given holds)
                n = len(self._back)
                self._settle_back(self._given)
                changed = changed or len(self._back) != n
            self._arm_back()
        elif how == "refused":
            for token in [t for t, e in self._back.items() if e[1] is change]:
                del self._back[token]
                changed = True
        if changed:
            self._leaving(force=True)
        return changed

    def _ask_view(self):
        """The reader asked, as an undo lands, for a view read after it (`republish`). -> the ask's number, or None (a
        reader that can't answer). The view given may be from before the move, its row still in it, and the one of the
        move still being built: rows let go for it left again with that one and came back with the next."""
        reader = getattr(self._moves(), "reader", None)
        if getattr(reader, "answered", None) is None or getattr(reader, "republish", None) is None:
            return None
        return reader.republish()

    def view_came(self, view):
        """(`shell.show_library`, every view of the reader's, a held one too.) The answer to an undo's ask came: its rows
        are the store's to show from the next groups given."""
        waiting = [e for e in self._back.values() if e[6]]
        if waiting:
            n, answer = self._moves().reader.answered()
            for e in waiting:
                if answer is view and n >= e[6]:
                    e[6] = 0

    def _settle_back(self, groups, view=False):
        """HIER-P1: an Undo's rows let go — once its undo landed and the reader's view read after it came (`_ask_view`; a
        reader that can't be asked: a view that holds them, or SETTLE_VIEWS of its views), or `BACK_S` after its press
        (or its landing) without it, or on another language's view."""
        held = {i for g in groups for a in g.rows for i in a.item_ids}
        language, now = getattr(self.win, "language", None), time.monotonic()
        for token, e in list(self._back.items()):
            rows, _change, landed, _views, at, lang, ask = e
            if lang != language:
                del self._back[token]
            elif landed and (ask == 0 if ask is not None else all(held.issuperset(r[3].item_ids) for r in rows)
                             or e[3] + bool(view) >= SETTLE_VIEWS):
                del self._back[token]
            elif now - at > BACK_S:
                del self._back[token]
            elif landed:
                e[3] += bool(view)

    def _back_expired(self):
        """HIER-P1: an Undo's rows whose undo never landed in `BACK_S`: the store's view as it stands."""
        if not self._back:
            return
        self._settle_back(self._given)
        self._arm_back()
        self._leaving(force=True)

    def _leaving(self, force=False):
        """The rows every skip under way takes leave now (`leaving`: the union of each skip's ids); `force` (HIER-P1):
        the rows an Undo puts back moved — looked at again whatever `leaving` is."""
        ids = frozenset().union(*(s[0] for s in self._skips.values()))
        if ids == self.leaving and not force:
            return False
        self.leaving = ids
        self.groups = self._without_leaving(self._given)
        if self.open_now():
            self._apply()
        return True

    def skips_undone(self):
        """A skip undone (its toast's Undo or Ctrl+Z, whose own ticket is no skip's — `drag._skips_moved`): every saved
        skip's rows are the store's to show now; a skip still on its way keeps its own out."""
        if any(s[1] and len(s) < 4 for s in self._skips.values()):     # (HIER-P1: a tray move's are its own)
            self._skips = {t: s for t, s in self._skips.items() if not s[1] or len(s) > 3}
            self._leaving()

    def _settled(self, groups, view=False):
        """A saved skip's ids leave `leaving` once the store's view (`groups`) no longer holds them: from then on the
        store's own view keeps them out, and the same items back later (*Put back* from the Removed list, under their
        old ids) show again. Train 43's keeper (finding 4): the store's answer was read before the skip was saved, so it
        may name an item the save kept — `view`: a new view of the reader's; SETTLE_VIEWS of them after the save, the
        skip lets go of all it still holds (those rows are the store's to show)."""
        held = {i for g in groups for a in g.rows for i in a.item_ids}
        for token, s in list(self._skips.items()):
            if s[1]:
                s[0] = frozenset(i for i in s[0] if i in held)
                s[2] += bool(view)
                if not s[0] or s[2] >= SETTLE_VIEWS:
                    del self._skips[token]
        self.leaving = frozenset().union(*(s[0] for s in self._skips.values()))

    def _apply(self):
        """The rows brought up to the groups last given: the model's inserts, removes and repaints of what changed. A
        big change (a first open at 20,000) makes a screen's rows in this frame and the rest in steps of
        `FILL_STEP_S` on the next ticks, *Loading…* beside the heading meanwhile (IK-6)."""
        groups = self.groups
        if groups is self._applied:
            return False
        groups, keys, objs, _heads = self._target_for(groups)
        if self._filling or len(keys) - len(self.model.keys) > FILL_FROM:
            changed = 0                        # a fill under way for these groups: its steps go on
            if self._filled_of is not groups:  # a fill starts (or a view landed mid-fill): a screen's rows now
                if not self._filling:
                    self._filling = True
                    self.loading.show()
                changed = self._rows_to(keys[:FIRST_ROWS], objs[:FIRST_ROWS])
                self._filled_of = groups
                self._fill_after_paint = True          # (fix3) the screen's rows painted first, in a turn of their
                self._fill_timer.start(FIRST_WAIT_MS)  # own: the steps start a frame after the list's paint (`painted`)
            elif not self._fill_timer.isActive():
                self._fill_timer.start(0)
            return bool(changed)
        return bool(self._rows_to(keys, objs, whole=True))

    def _target_for(self, groups):
        """The rows `groups` want: (groups, keys, objects, {head kind: its row}) — made once per groups."""
        if self._target[0] is not groups:
            keys, objs, heads = [], [], {}
            for g in groups:
                heads[g.kind] = len(keys)
                keys.append(HEAD + g.kind)
                objs.append(self._head_obj(g))
                made = g.keys                                  # the reader's (fix3): no row read here, only copied
                keys += made if len(made) == len(g.rows) else map(_KEY, g.rows)
                objs += g.rows
            self._target = (groups, keys, objs, heads)
        return self._target

    def _let_go_gone(self):
        """A pick whose row went lets go — by the rows removed (`TrayModel.gone_keys`), never a set of every row: a
        row removed and put back elsewhere (a reorder) keeps its pick. Mid-fill the rows wait for the fill's end (the
        rows past a screen are off the list until then)."""
        model = self.model
        if self._filling or not model.gone_keys:
            return
        gone, model.gone_keys = model.gone_keys, []
        if self.picks:
            self.picks.difference_update([k for k in gone if k not in model.keyset])

    def _rows_to(self, keys, objs, whole=False, append=False):
        """The model's rows made `keys` (all the groups' when `whole`; `append`: `keys` are the next rows under the
        last, their items made — `TrayModel.make`), each group's head widget on its row, the tray placed again when
        rows changed. -> the rows changed."""
        self._heights()
        model = self.model
        if append:                                             # a fill's next rows: under what shows, nothing repainted
            out = []
            self.view.quietly_under(len(model.keys), lambda: out.append(model.append(keys, objs, append)))
            changed = out[0]
        else:
            changed = model.apply(keys, objs)
        for key in model.gone_heads:                           # a head's row removed: the list let its widget go
            self.heads.pop(key[len(HEAD):], None)
        model.gone_heads = []
        self._let_go_gone()
        groups, _keys, _objs, at = self._target
        sections = self.view.verticalHeader()
        for g in groups:                                       # each head's widget on its row; its words, *Mine…*
            row = at[g.kind]
            if row >= len(model.keys) or model.keys[row] != HEAD + g.kind:
                row = model.row_of(HEAD + g.kind)              # (rows made so far that aren't the groups' yet)
                if row < 0:
                    continue                                   # (its row not made yet: a fill's later step)
            idx = model.index(row, 0)
            head = self._head(g)
            if self.view.indexWidget(idx) is not head:
                self.view.setIndexWidget(idx, head)
                model.item(row).setSizeHint(self._size_of(HEAD + g.kind))
                model.heads[HEAD + g.kind] = self._size_of(HEAD + g.kind).height()
            if sections.sectionSize(row) != model.heads[HEAD + g.kind]:
                sections.resizeSection(row, model.heads[HEAD + g.kind])     # the head's row its own height
        if whole:
            self._applied = groups
        if changed:
            self.paints += 1
            if self.isVisible():
                self.place()
            self._seek()                                       # (a search hit's row may have just come on)
        return changed

    def _fill_step(self):
        """(IK-6) The next rows made within `FILL_STEP_S` and put on under the last (fix3: a table's insert costs the
        rows inserted, and rows put on under what shows repaint nothing — `TrayList.doItemsLayout`), step after step
        until every row is on; then *Loading…* goes. A closed tray waits (no row work): its `open` goes on from where
        the fill stood."""
        self._fill_after_paint = False
        if not self._filling or not self.open_now():
            return
        groups, keys, objs, _heads = self._target_for(self.groups)
        if self._filled_of is not groups:
            self._apply()                                      # (new groups while it was closed: from a screen's rows)
            return
        base = i = len(self.model.keys)                        # (mid-fill the rows on are the groups' first rows)
        if i < len(keys):
            t0 = time.perf_counter()
            items, heads, made_keys = [], {}, set()
            while i < len(keys) and time.perf_counter() - t0 < FILL_STEP_S:
                j = min(len(keys), i + FILL_CHUNK)
                more, hs = self.model.make(keys[i:j], objs[i:j])
                items += more
                heads.update(hs)
                made_keys.update(keys[i:j])
                i = j
            self._rows_to(keys[base:i], objs[base:i], append=(items, heads, made_keys))
            if i < len(keys):
                self._fill_timer.start(0)                      # more to come: on the next tick
                return
        if self.model.keys != keys:
            self._rows_to(keys, objs)                          # (never left otherwise: the groups' rows, whole)
        self._filling = False
        self._filled_of = None
        self._applied = groups
        self._let_go_gone()
        self.loading.hide()
        if self.isVisible():
            self.place()
        self._seek()                                           # (filled: a hit's row never on it is let go)

    def _heights(self):
        """The text size moved: an arrival's row height (the row header's default: every arrival's row with it, in
        one call) and each head's row."""
        if row_height() == self._row_h:
            return
        self._row_h = row_height()
        sections = self.view.verticalHeader()
        sections.setDefaultSectionSize(self._row_h)
        for key in list(self.model.heads):
            row = self.model.row_of(key)
            if row >= 0:
                size = self._size_of(key)
                self.model.heads[key] = size.height()
                self.model.item(row).setSizeHint(size)
                sections.resizeSection(row, size.height())

    def painted(self):
        """The list painted (`TrayList.paintEvent`): a fill's first step, waiting for it, comes a frame later."""
        if self._fill_after_paint:
            self._fill_after_paint = False
            self._fill_timer.start(FIRST_STEP_MS)

    def filling(self):
        """A big tray's rows are still coming in (IK-6; tests, the bench)."""
        return self._filling

    # --- Mado-SH: a search hit's arrival ------------------------------------------------------------------------- #
    def seek(self, key, found=None):
        """A search hit on the arrival `key` (the shell's `show_arrival`): its row made the list's current one and
        scrolled to as soon as it is on the list; once the tray shows it, `found(the list's viewport, rect_of)` — the
        row's place, asked again each time (a scroll, a view moving it; None once it is gone). The last hit wins."""
        self._seeking = (key, found)
        self._seek()

    def _seek(self):
        if self._seeking is None:
            return
        key, found = self._seeking
        view = self.view
        row = view.row_of(key)
        if row < 0:
            if self.isVisible() and not self._filling:
                self._seeking = None                     # shown, filled, and not there (gone meanwhile): let it go
            return
        index = self.model.index(row, 0)
        if view.currentIndex() != index:
            view.setCurrentIndex(index)
        view.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
        if not self.isVisible():
            return                                       # (still opening: shown and handed back at its show)
        self._seeking = None
        if found is None:
            return

        def rect_of():
            if sip.isdeleted(view) or not view.isVisible():
                return None
            at = view.row_of(key)
            return view.visualRect(view.model().index(at, 0)) if at >= 0 else None
        found(view.viewport(), rect_of)
    # --- end Mado-SH

    def _size_of(self, key):
        if key.startswith(HEAD):
            held = self.heads.get(key[len(HEAD):])
            h = held[0].sizeHint().height() if held is not None else round(32 * _fz())
            return QSize(0, h + row_metrics()["space"])
        return QSize(0, self._row_h)

    def _head_obj(self, group):
        held = self._head_objs.get(group.kind)
        if held is None or held.label != group.label:
            held = self._head_objs[group.kind] = _HeadObj(group.kind, group.label)
        return held

    def arrival(self, key):
        """The arrival shown (or about to be) on `key`, from the groups last given."""
        held = self._by_key
        if held is None or held[0] is not self.groups:
            held = self._by_key = (self.groups, {a.key: a for g in self.groups for a in g.rows})
        return held[1].get(key)

    def keys(self):
        """The arrivals' keys as the rows show them, top to bottom (while a fill is under way, every row it is making:
        Ctrl+A and a Shift range reach the rows still to come)."""
        return [k for k in (self._target[1] if self._filling else self.model.keys) if not k.startswith(HEAD)]

    def part_rect(self, key, part="row"):
        """Where a row's part is on the list's viewport (scrolled to first), or None off the list. A layout still to come
        is done first; a laid-out list is never laid out again (`doItemsLayout` repainted the whole tray: the menu
        key's ⋯, WC found-B B1)."""
        row = self.view.row_of(key)
        if row < 0:
            return None
        idx = self.model.index(row, 0)
        self.view.scrollTo(idx)
        self.view.executeDelayedItemsLayout()
        return row_parts(self.view.visualRect(idx))[part]

    def tip(self, key, part):
        a = self.arrival(key)
        return part_tip(a, part) if a is not None else None

    def _head(self, group):
        held = self.heads.get(group.kind)
        if held is None or sip.isdeleted(held[0]):
            head = QWidget(self.view.viewport())
            head.setAutoFillBackground(False)
            outer = QVBoxLayout(head)
            f = _fz()
            outer.setContentsMargins(round(8 * f), round(6 * f), round(4 * f), round(2 * f))
            outer.setSpacing(0)
            row = QHBoxLayout()
            outer.addLayout(row)
            label = QLabel(group.label.upper(), head)
            label.setObjectName("popeyebrow")
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)   # never wider than the tray
            row.addWidget(label, 1)
            if group.kind == "watched":                  # A4: four buttons — they go on a line of their own, under
                row = QHBoxLayout()                      # its name, never squeezing it out
                row.addStretch(1)
                outer.addLayout(row)
            kind = group.kind
            for where, text, tip in (("soon", strings.TRAY_ALL_SOON, strings.TRAY_ALL_SOON_TIP),
                                     ("goal", strings.TRAY_ALL_GOAL, strings.TRAY_ALL_GOAL_TIP)):
                b = QToolButton(head)                    # A4: every group's All to Soon / All to Goal, as ✓ All to
                b.setObjectName(f"trayall{where}")       # Finished looks
                b.setText(text)
                b.setAccessibleName(text)
                b.setToolTip(tip)
                b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _c=False, w=where, k=kind: self.all_to(k, w))
                row.addWidget(b)
                setattr(head, where, b)
            button = None
            if group.kind == "watched":
                button = QToolButton(head)
                button.setText(strings.TRAY_ALL_FINISHED)
                button.setAccessibleName(strings.TRAY_ALL_FINISHED)
                button.setToolTip(strings.TRAY_ALL_FINISHED_TIP)
                button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda _c=False: self.all_to_finished())
                row.addWidget(button)
                mine = QToolButton(head)                 # A2 behaviour 101, P4.1: hidden until `mine_too` is set
                mine.setObjectName("trayminetoo")
                mine.setText(strings.TRAY_MINE_TOO)
                mine.setAccessibleName(strings.TRAY_MINE_TOO)
                mine.setToolTip(strings.TRAY_MINE_TOO_TIP)
                mine.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                mine.setCursor(Qt.CursorShape.PointingHandCursor)
                mine.clicked.connect(lambda _c=False: self.mine_them_too())
                row.addWidget(mine)
                head.mine = mine
            held = self.heads[group.kind] = (head, label, button)
        if held[1].text() != group.label.upper():
            held[1].setText(group.label.upper())
        mine = getattr(held[0], "mine", None)
        if mine is not None and mine.isHidden() == (self.mine_too is not None):
            mine.setVisible(self.mine_too is not None)
        return held[0]

    def watched(self):
        return next((g.rows for g in self.groups if g.kind == "watched"), ())

    # --- placing it -------------------------------------------------------------------------------------------------- #
    def place(self):
        """Under the inset, its right edge on the inset's, kept inside the window; as tall as its rows, to the dock."""
        p = self.parentWidget()
        self.ensurePolished()
        width = min(round(theme.size("tray", style.current()[1])), p.width() - 16)
        lay = self.layout()
        empty = not self.model.keys and not self._filling      # alpha 4: no arrival, only the kept-out foot — no
        if self.view.isHidden() != empty:                     # empty list squeezing it
            if empty and self.view.hasFocus():
                self.setFocus(Qt.FocusReason.OtherFocusReason)    # (never handed on to Bring back by itself)
            self.view.setVisible(not empty)
        self._heights()
        content = self.model.content_height(self._row_h)
        margins = lay.contentsMargins()
        head = lay.itemAt(0).sizeHint().height()
        want = margins.top() + head + lay.spacing() + content + margins.bottom() + 2
        if not self.kept_box.isHidden():                   # alpha 4: the kept-out foot under the rows
            want += lay.spacing() + self.kept_box.sizeHint().height()
        if not self.short_line.isHidden():                 # Kantan-B2: the short texts' line under it
            m = lay.contentsMargins()
            want += lay.spacing() + self.short_line.heightForWidth(max(1, width - m.left() - m.right()))
        b = self.inset
        at = b.mapTo(p, QPoint(b.width(), b.height()))
        y = at.y() + 6
        bottom = p.height() - 8
        dock = getattr(self.win, "dock", None)
        if dock is not None and dock.isVisible():
            bottom = min(bottom, dock.mapTo(p, QPoint(0, 0)).y() - 8)
        height = max(round(80 * _fz()), min(want, bottom - y))
        x = max(8, min(at.x() - width, p.width() - width - 8))
        self.setGeometry(x, y, width, height)

    def open(self):
        self._apply()                    # A4: the rows brought up to date as it opens (closed, they waited)
        if self.kept_out[0]:
            self._turn_bring_back()
        self.place()
        if self.short[0]:
            self.inset.short_shown()     # Kantan-B2: seen once, the short texts no longer light the inset alone
        return super().open()

    # --- alpha 4 (Mattias #8, A4K-6): files the looks kept out, and *Bring back* -------------------------------- #
    def set_kept_out(self, n, trash_ids=(), roots=()):
        """The looks' summary: `n` new files kept out because their bytes or video are a file he removed, the Removes'
        trash ids, the folders they were in. -> True when it changed (only then is the foot touched, S19)."""
        n = max(0, int(n or 0))
        held = (n, tuple(trash_ids) if n else (), tuple(roots) if n else ())
        if held == self.kept_out:
            return False
        self.kept_out = held
        if n:
            self.kept_line.setText(kept_out_words(n))
            self._turn_bring_back()
        if self.kept_box.isHidden() == bool(n):
            self.kept_box.setVisible(bool(n))
            if self.isVisible():
                self.place()
        return True

    def short_said(self, n, line):
        """Kantan-B2 (AUDIT A3, finding 9): the looks' short texts left out, and their line, for the foot. -> True when it
        changed (only then is the foot touched, S19)."""
        held = (max(0, int(n or 0)), line if n else "")
        if held == self.short:
            return False
        self.short = held
        if held[0]:
            self.short_line.setText(held[1])
        if self.short_line.isHidden() == bool(held[0]):
            self.short_line.setVisible(bool(held[0]))
            if self.isVisible():
                self.place()
        return True

    def kept_said(self, n, trash_ids=(), roots=()):
        """The looks' summary (the shell's `_show_kept_out`): the foot and the inset. While a Bring back is saving
        (`giving`) a summary is held, never shown: one taken before the save would offer the ids being put back again,
        and a second press be refused over the first's toast (review). Saved, the looks say again (its folders looked
        at); refused or ended unsaved, the last one held shows. -> True when anything changed."""
        if self.giving is not None:
            self.giving = (max(0, int(n or 0)), tuple(trash_ids), tuple(roots))
            return False
        changed = self.set_kept_out(n, trash_ids, roots)
        return self.inset.set_kept_out(n) or changed

    def _turn_bring_back(self):
        """*Bring back* greyed with the store's reason while it can't be written (as the 🗑 list's Put back, IK2-10)."""
        from app.qt import removed, settings_sources
        why = removed.why_not(self.win)
        settings_sources._turn(self.bring_back, why is None, why or strings.ARRIVALS_BRING_BACK_TIP)

    def bring_back_kept(self):
        """*Bring back*: the Removes the kept-out files match put back (`removed.give_back`: the writer's `restore`, one
        change, its toast's one Undo); the foot goes at once, and comes back if nothing was saved. Once saved, the
        folders they were kept out of are looked at, so their copies come in now. -> True when given."""
        from app.qt import removed, windows
        held = self.kept_out
        n, ids, roots = held
        if not ids or self.giving is not None:
            return False
        why = removed.why_not(self.win)
        if why is not None:                                 # the store went read-only since it was drawn: greyed now,
            self._turn_bring_back()                         # and the press answered in the bar
            windows.say_in_bar(self.win, why)
            return False
        shell = self.win
        language = getattr(shell, "language", None)

        def show(h):
            self.set_kept_out(*h)
            self.inset.set_kept_out(h[0])

        def told(event):
            looks = getattr(shell, "looks", None)
            same = language == getattr(shell, "language", None)
            if event == "saved":
                self.giving = None                          # (what was held predates the save: the looks say again)
                look_at = getattr(looks, "look_at", None)
                if look_at is not None and same:
                    for root in roots:
                        look_at(root, language=language)
            elif event in ("refused", "ended") and self.giving is not None:
                h, self.giving = self.giving, None
                if same:
                    show(h)                                 # nothing written: the foot as the looks last said
            elif event == "undone" and looks is not None and same:
                looks.listing()                             # removed again: the foot as the looks say now
        self.giving = held
        show((0, (), ()))                                   # the press's answer, in the frame
        if removed.give_back(shell, ids, strings.ARRIVALS_BROUGHT_BACK, told=told) is None:
            self.giving = None
            show(held)
            return False
        if not self.inset.count:
            self.close()                                    # nothing left in it: the toast says what happened
        return True

    def toggle(self):
        if self.isVisible() or motion.opening_of(self) is not None:
            self.close()
        else:
            self.open()

    def showEvent(self, event):
        self._apply()
        super().showEvent(event)
        QApplication.instance().installEventFilter(self._away)
        self.inset.set_lit(True)
        if self._seeking is not None:
            QTimer.singleShot(0, lambda: None if sip.isdeleted(self) else self._seek())   # Mado-SH: once laid out

    def hideEvent(self, event):
        self._seeking = None                             # (a hit's row not shown yet goes with it)
        super().hideEvent(event)
        QApplication.instance().removeEventFilter(self._away)
        if not self._dragging:
            self.inset.set_lit(False)

    def closeEvent(self, event):
        self.clear_picks()
        self._seeking = None                             # (closed while opening: never shown, nothing to wash)
        self._dragging = False
        self._drag_watch.stop()
        if self.fade is not None:
            self.fade.hide()
        super().closeEvent(event)

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize and self.isVisible():
            self.place()
        return False

    def paintEvent(self, _event):
        p = QPainter(self)
        style.paint_overlay(p, self.rect(), theme.RADII["tray"])
        p.end()

    # --- the actions ----------------------------------------------------------------------------------------------- #
    def _moves(self):
        return getattr(self.win, "moves", None)

    def released(self, key, part, modifiers):
        """A press let go where it was pressed: Ctrl / Shift+click picks (never acts); else the icon square acts, ⋯
        opens its menu, and a plain click anywhere else lets the picks go."""
        a = self.arrival(key)
        if a is None:
            return
        ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if shift:
            self.pick_range(key, add=ctrl)
            return
        if ctrl:
            self.pick(key)
            return
        if part != "more":
            self.clear_picks()
        if part == "icon":
            self.act(a, icon_of(a))
        elif part == "more":
            self.menu(key)

    # --- A4: the picks ----------------------------------------------------------------------------------------------- #
    def _repaint_picks(self, keys):
        """The rows whose pick moved repainted: a few by their rows, many (Ctrl+A, letting them go; None: many, not
        counted) as one repaint of what the list shows — never a row looked up per key at 20,000 (A4A-3)."""
        if keys is None or len(keys) > REPAINT_ROWS:
            self.view.viewport().update()
        else:
            for k in keys:
                self.repaint_row(k)
        if self.picks:
            rows.picks_here(self)           # A4 (picks): the window's other lists let theirs go

    def pick(self, key):
        """Ctrl+click (Ctrl+Space): the row picked, or let go."""
        self.picks ^= {key}
        self._pick_anchor = key
        self._repaint_picks((key,))

    def pick_range(self, key, add=False):
        """Shift+click: the picks become every row from the anchor (the row Ctrl picked last; with none, this one) to
        this one, as Explorer's; Ctrl+Shift+click adds them."""
        if self._filling:                                # (rows still coming in: the rows the fill is making)
            keys = self._target[1]
            where = {k: i for i, k in enumerate(keys)}
            row = lambda k: where.get(k, -1)             # noqa: E731
        else:
            keys, row = self.model.keys, self.model.row_of    # each row found at once (A4A-3), never a search
        at = row(key)
        if at < 0 or key.startswith(HEAD):
            return
        there = row(self._pick_anchor)
        if there < 0:
            self._pick_anchor, there = key, at
        a, b = sorted((there, at))
        span = {k for k in keys[a:b + 1] if not k.startswith(HEAD)}
        before = self.picks
        self.picks = (before | span) if add else span
        self._repaint_picks(before ^ self.picks)

    def pick_all(self):
        """Ctrl+A: every row of the tray picked — the model's own set of keys copied, its heads taken out (fix3: never
        a walk of every row; mid-fill, the rows the fill is making)."""
        before = self.picks
        if self._filling:
            self.picks = set(self.keys())
        else:
            self.picks = self.model.keyset.copy()
            self.picks.difference_update(self.model.heads)
        many = len(self.picks) - len(before) > REPAINT_ROWS    # (the picks only grow: more than a few came)
        self._repaint_picks(None if many else before ^ self.picks)

    def clear_picks(self):
        if self.picks:
            before, self.picks = self.picks, set()
            self._pick_anchor = None
            self._repaint_picks(before)

    def picked(self):
        """The picked arrivals in the tray's order."""
        if not self.picks:
            return []
        keys, objs = (self._target[1], self._target[2]) if self._filling else (self.model.keys, self.model.objs)
        return [objs[i] for i, k in enumerate(keys) if k in self.picks]

    def _many(self, rows_):
        """(title, ids) of several arrivals as one command names them, in the tray's order."""
        ids = [i for a in rows_ for i in a.item_ids]
        title = rows_[0].title if len(rows_) == 1 else strings.TRAY_TITLES.format(n=len(rows_))
        return title, ids

    def act_many(self, rows_, name):
        """*Up next* · *Soon* · *Goal* · *Finished* · *Remove…* on several arrivals: ONE writer command (one ticket, one
        toast, one Undo), their files in the tray's order; *Finished* with D14's choice, *Remove…* asked first."""
        moves = self._moves()
        if not rows_ or moves is None or moves.refused() is not None:
            return
        title, ids = self._many(rows_)
        if name == "finished":
            self.finish(title, ids)
        elif name == "remove":
            self.ask_remove_many(title, ids)
        else:
            self._give_place(moves, self._placed_words(rows_, name, title), ids, name)
        self.clear_picks()

    def _placed_words(self, rows_, name, title):
        """A place's toast. Kura-EO: *Top* of one title with part of its show in Current already says it went in with
        its show — the store puts it there in episode order (`Store._into_show`), not at the top."""
        if name == "top" and len({a.work_id for a in rows_}) == 1 and self._has_show(rows_[0]):
            return strings.TRAY_PLACED_WITH_SHOW.format(title=title)
        return strings.TRAY_PLACED[name].format(title=title)

    def sort_all(self):
        """*Sort them all…* (Mado-O, Sonic 2026-10-30): the tray closes and setup's sort screen opens over the window —
        every arrival large, one at a time from the top, by New arrivals' own placing."""
        from app.qt import sort_screen
        self.close()
        return sort_screen.open_over(self.win)

    def all_to(self, kind, where):
        """A group head's *All to Soon* / *All to Goal*: every arrival of the group in one command."""
        rows_ = next((g.rows for g in self.groups if g.kind == kind), ())
        self.act_many(list(rows_), where)

    def ask_remove_many(self, title, ids):
        from app.qt import confirm, drag
        moves = self._moves()
        n = len(ids)

        def answered(yes):
            self.question = None
            if not yes or moves.refused() is not None:
                return
            ticket = drag.Ticket(strings.TRAY_REMOVED.format(title=title), ids=ids)
            ticket.buttons = removed_door(self.win)             # Kantan-B4: the way to Put back, at the Remove
            self._ahead(moves, ticket, lambda t: moves.writer.remove(ids, label=t))
        self.question = confirm.ask(
            self.win, strings.TRAY_REMOVE_TITLE.format(title=title),
            strings.TRAY_REMOVE_BODY_ONE if n == 1 else strings.TRAY_REMOVE_BODY.format(n=n),
            strings.TRAY_REMOVE_YES_ONE if n == 1 else strings.TRAY_REMOVE_YES.format(n=n), strings.TRAY_REMOVE_YES_TIP,
            default_no=True, danger=True, on_answer=answered)

    def picks_menu(self, key, at=None):
        """⋯ / right-click on a picked row while two or more are picked: the tray's moves for all of them."""
        rows_ = self.picked()
        n = len(rows_)
        moves = self._moves()
        writable, reason = True, None
        if moves is None or not moves.writer.can_write():
            writable = False
            raw = (moves.writer.reason() if moves is not None else None) or ""
            reason = strings.MENU_REFUSED_TIP.format(reason=strings.READ_ONLY_REASONS.get(raw) or raw)
        from app.qt import drag
        m = drag.list_menu(self.view, "")                     # R5: the tray's one menu, emptied as it hides
        m.setAccessibleName(strings.TRAY_PICKS_MENU_NAME.format(n=n))
        for name, (label, tip) in strings.TRAY_PICKS_MENU.items():
            if name == "remove":
                m.addSeparator()
            act = QAction(label, m)
            act.setToolTip(tip.format(n=n) if writable else reason)
            act.setEnabled(writable)
            act.triggered.connect(lambda _c=False, nm=name: self.act_many(self.picked(), nm))
            m.addAction(act)
        self.last_menu = m
        m.popup(at if at is not None else self._menu_at(key))
        return m

    def act(self, arrival, name):
        """An icon's or ⋯'s action on `arrival` (its items): a place through the writer (its toast and Undo), D14's
        choice for *Finished*, the folder, or *Remove…* (asked first)."""
        if arrival is None:
            return
        if name == "folder":
            self.open_folder(arrival)
            return
        moves = self._moves()
        if moves is None or moves.refused() is not None:
            return
        ids = list(arrival.item_ids)
        if name == "finished":
            self.finish(arrival.title, ids)
        elif name == "remove":
            self.ask_remove(arrival)
        else:
            self._give_place(moves, self._placed_words([arrival], name, arrival.title), ids, name)

    def _ahead(self, moves, ticket, command, toast=True):
        """HIER-P1: a tray move handed to the writer (`moves._give`) with its rows leaving at the press (`leaves`):
        a store that can't be written (E4) takes nothing out (the writer's note says why). -> the writer's number, or
        None (refused)."""
        if moves.writer.can_write():
            mine, earlier = self.leaves(ticket.ids, ticket), ticket.told

            def tell(event):
                mine(event)
                if earlier is not None:
                    earlier(event)
            ticket.told = tell
        try:
            return moves._give(ticket, command, toast=toast)
        except BaseException:
            if ticket.told is not None:
                ticket.told("ended")                 # (the hand-over broke: the rows it took come back)
            raise

    def _give_place(self, moves, text, ids, where):
        """`give_place` from the tray: its rows leave at the press (`_ahead`)."""
        from app.qt import drag
        ticket = drag.Ticket(text, (), list(ids))
        return self._ahead(moves, ticket, lambda t: moves.writer.place(list(ids), where, label=t))

    def finish(self, title, ids):
        """To Finished (`place(…, "finished")`) and the finish toast, *✓ {title} finished* with its Undo —
        FRICTION-WINDOW L5 (54 b): an arrival has no cards, so no cards line and no button (`finish_choice`'s None).
        HIER-P1: its rows leave at the press (`_ahead`)."""
        from app.qt import drag
        moves = self._moves()
        ticket = drag.Ticket(drag.finish_words(None).format(title=title), (), ids)
        if self._ahead(moves, ticket, lambda t: moves.writer.place(list(ids), "finished", label=t),
                       toast=False) is None:
            return
        moves.finish_choice(ticket, ids, title, how=None, anki=False)

    def all_to_finished(self):
        """*Already watched › ✓ All to Finished* (A2 behaviour 100): every watched arrival recorded, in one command, with D14's
        choice; nothing mined."""
        rows_ = self.watched()
        moves = self._moves()
        if not rows_ or moves is None or moves.refused() is not None:
            return
        ids = [i for a in rows_ for i in a.item_ids]
        title = rows_[0].title if len(rows_) == 1 else strings.TRAY_ALL_TITLES.format(n=len(rows_))
        self.finish(title, ids)

    def mine_them_too(self):
        """*Mine them too* (A2 behaviour 101): the watched arrivals' files handed to P4.1's callable (hidden until it is set)."""
        ids = [i for a in self.watched() for i in a.item_ids]
        if ids and self.mine_too is not None:
            self.mine_too(ids)

    def ask_remove(self, arrival):
        from app.qt import drag
        moves = self._moves()
        ids = list(arrival.item_ids)
        self.question = None                     # FRICTION-WINDOW L8: one title, no question — the trash for 30 days,
        if moves is None or moves.refused() is not None:     # the toast's Undo and its way to Put back
            return None
        ticket = drag.Ticket(strings.TRAY_REMOVED.format(title=arrival.title), ids=ids)
        ticket.buttons = removed_door(self.win)                 # Kantan-B4: the way to Put back, at the Remove
        return self._ahead(moves, ticket, lambda t: moves.writer.remove(ids, label=t))

    def folder_of(self, arrival):
        """(A worker.) The folder *Open its folder* opens: the content's own (`own_folder`, a7) -> (folder, how)."""
        from app import path_utils
        from app.services import own_folder
        language = getattr(self.win, "language", "ja")
        return own_folder.read_how(own_folder.opener_of(self.win), path_utils.get_data_path(language),
                                   tuple(arrival.item_ids or ()), tuple(arrival.rel_paths or ()))

    def open_folder(self, arrival):
        """*Open its folder*: a press (`press.open`, round 8 row 45) — the row's ⋯ turns (IK-2) from the frame of the
        press; the content's own folder looked for (a drive may be slow or gone, N4) and opened on a worker — or
        said."""
        from app.qt import press as qpress
        looked = []

        def there():
            path, how = self.folder_of(arrival)
            looked.append((path, how))
            return path if path and os.path.isdir(path) else None

        def nothing(_info=None):
            say = getattr(self.win, "say", None)
            if say is not None:
                say(strings.TRAY_NO_FOLDER.format(path=looked[-1][0] if looked else arrival.title))

        def opened(found):
            say = getattr(self.win, "say", None)
            if not found:
                nothing()
            elif say is not None and looked and looked[-1][1] in strings.FOLDER_GONE:    # choice 24: one line
                say(strings.FOLDER_GONE[looked[-1][1]])
        shown = self.view.row_of(arrival.key) >= 0 and self.open_now()
        return qpress.open(self.win, there, key=("open-folder", arrival.key),
                           at=_MoreMark(self.view, arrival.key) if shown else None,
                           then=opened, failed=nothing)

    def _has_show(self, arrival):
        """Whether a part of the arrival's title is in Current (the view's rows), N1 — inside a group too (a row names
        every show it holds: `Row.works`, LM11b IK-3)."""
        page = getattr(self.win, "page_widgets", {}).get("current")
        view = getattr(page, "view_model", None)
        return arrival.work_id is not None and view is not None and any(
            arrival.work_id in (getattr(r, "works", None) or (r.work_id,)) and r.tier in ("now", "soon")
            for r in view.rows)

    def _menu_at(self, key):
        rect = self.part_rect(key, "more")
        return self.view.viewport().mapToGlobal(rect.bottomLeft() + QPoint(0, 1)) if rect is not None else \
            self.mapToGlobal(QPoint(0, 0))

    def menu(self, key, at=None):
        """⋯ (or the menu key) on the row of `key` (an arrival is taken too): a plain menu in the theme's style (Esc
        closes it), its entries' tips shown; under the row's ⋯, or at `at`."""
        if not isinstance(key, str):
            key = key.key
        a = self.arrival(key)
        if a is None:
            return None
        if key in self.picks and len(self.picks) > 1:
            return self.picks_menu(key, at)                     # A4: the picks' moves, for all of them
        moves = self._moves()
        writable, reason = True, None
        if moves is None or not moves.writer.can_write():
            writable = False
            raw = (moves.writer.reason() if moves is not None else None) or ""
            reason = strings.MENU_REFUSED_TIP.format(reason=strings.READ_ONLY_REASONS.get(raw) or raw)
        from app.qt import drag
        m = drag.list_menu(self.view, a.title)         # R5: the tray's one menu, kept and emptied as it hides (N4)
        m.setAccessibleName(strings.TRAY_MENU_NAME.format(title=a.title))
        for name, label, tip, ok in menu_entries(a, writable, reason):
            if name == "folder":                                    # --- W3.2 L3: Change cover… after the moves
                qcovers.add_cover_menu(m, a, writable, reason)
            if name in ("folder", "remove"):
                m.addSeparator()
            act = QAction(label, m)
            act.setToolTip(tip)
            act.setEnabled(ok)
            act.triggered.connect(lambda _c=False, n=name, arr=a: self.act(arr, n))
            m.addAction(act)
        self.last_menu = m
        from app.qt import item_menu                                # --- Q7: *Never read this folder*, a list row's
        item_menu.offer_skip(self, list(a.item_ids), m, lambda folders: item_menu.skip_menu(
            m, folders, reason, lambda path: self.skip_folder(a, path)))     # own entry, once the looks' worker answers
        if writable:
            self.offer_replace(a, m)
        m.popup(at if at is not None else self._menu_at(key))
        return m

    # --- Kura-AB5 (Sonic's yes, 11-20 report: a new version keeps the old one's name and audiobook; PROVISIONAL) - #
    def offer_replace(self, arrival, m):
        """A book that is a new version of one in the library (`Store.new_version_of`: the look's mark — the same
        folder, the same `dc:title`) — read on a plain thread as ⋯ opens, through *Needs you*'s reader — gets ⋯'s first
        entry *Replace 「…」* while this menu is still open. -> True when it was asked."""
        read = getattr(getattr(self.win, "needs_you", None), "read_new_version", None)
        ids = list(arrival.item_ids)
        if read is None or not ids:
            return False
        from app.qt import bridge
        self._replace_ask = getattr(self, "_replace_ask", 0) + 1
        ask, relay, fill = self._replace_ask, bridge.Relay(self), getattr(m, "fills", None)

        def found(got):
            relay.deleteLater()
            if (got and ask == self._replace_ask and self.last_menu is m and not sip.isdeleted(m) and m.isVisible()
                    and getattr(m, "fills", None) == fill):
                self.replace_entry(m, arrival, got)
        relay.said.connect(found)

        def ask_store():
            try:
                relay.call(read(ids[0]))
            except Exception:
                relay.call(None)
        threading.Thread(target=ask_store, name="new-version", daemon=True).start()
        return True

    def replace_entry(self, m, arrival, got):
        """*Replace 「…」* first in `m`. -> the action."""
        from app.qt import drag
        words = strings.TRAY_REPLACE[0]
        act = drag.menu_action(m, words.format(old=got["old"]["title"]), lambda: self.replace(arrival, got))
        act.setToolTip(replace_tip(got))
        first = next(iter(m.actions()), None)
        if first is not None:
            m.insertAction(first, act)
            m.insertSeparator(first)
        else:
            m.addAction(act)
        return act

    def replace(self, arrival, got):
        """`Writer.replace_book`: the new version takes the old one's name, place and audiobook; the old one's unread
        parts go to Removed (Kura-AB6: its read ones stay; the writer takes the store's own answer under its lock) —
        one change, its toast's Undo puts it all back."""
        from app.qt import drag, removed
        moves = self._moves()
        if moves is None or moves.refused() is not None:
            return None
        ticket = drag.Ticket(strings.TRAY_REPLACED.format(old=got["old"]["title"]), (arrival.key,),
                             list(arrival.item_ids))
        ticket.buttons = removed.door(self.win)
        return moves._give(ticket, lambda t: moves.writer.replace_book(got["old"]["replaced"], got["new"]["epub"],
                                                                       got["old"]["epub"], label=t))

    def skip_folder(self, arrival, path):
        """Q7 *Never read this folder*: `Writer.skip_folder` through the window's writer (`item_menu.give_skip`, a list
        row's one rule): one change — every file under the folder leaves, the tray's rows and the list's with it, as
        *Remove…* takes them — its toast with one Undo, which brings them back; a refusal is the writer's note. Its
        rows leave at the press (`skip_leaves`, Kura-NA)."""
        from app.qt import item_menu
        moves = self._moves()
        if moves is None or moves.refused() is not None:
            return None
        return item_menu.give_skip(moves, path, list(arrival.item_ids))

    def skip_leaves(self, path, ids=()):
        """Kura-NA: a skip of the folder `path` given (⋯'s, the tray's, Settings' *Skip a folder…* — `give_skip`, the
        one rule): its rows leave the tray at the press — the rows of `ids` (the row it was asked from) at once, then
        every row the store says lies under the folder (`SourceLooks.under`, its asks worker: a read, never in line
        behind a look) in their place — and come back if nothing was skipped (refused, ended unsaved) or it is undone;
        saved, the store's own view follows (the rows are gone from it). -> `told(event)` for the skip's ticket."""
        from app.qt import bridge
        token = object()
        self._skips[token] = [frozenset(ids), False, 0]          # [its ids, saved, the store's views since]
        self._leaving()
        looks = getattr(self.win, "looks", None)
        if looks is not None and hasattr(looks, "under"):
            relay = bridge.Relay(self)

            def found(got):
                relay.deleteLater()
                if sip.isdeleted(self):
                    return
                s = self._skips.get(token)
                if s is not None and got is not None:    # (undone or refused meanwhile: nothing leaves)
                    s[0] = frozenset(got)
                    if s[1]:
                        self._settled(self._given)
                    self._leaving()
            relay.said.connect(found)
            if not looks.under(path, relay.call):
                relay.deleteLater()

        def told(event):
            if sip.isdeleted(self):
                return
            if event in ("refused", "undone", "ended"):
                self._skips.pop(token, None)
                self._leaving()
            elif event == "saved" and token in self._skips:
                self._skips[token][1] = True
                self._settled(self._given)               # (the store's view may hold it already)
                self.groups = self._without_leaving(self._given)
        return told

    # --- a drag from it ---------------------------------------------------------------------------------------------- #
    def start_drag(self, key, global_pos):
        """A press travelled `drag-start-px` on the row of `key`: the drag controller lifts its items (`begin_by_id`,
        source "arrivals": every well lit) and the tray fades while it runs (`tray-fade`), back once it ends."""
        moves = self._moves()
        a = self.arrival(key)
        if moves is None or a is None:
            return False
        row = self.view.row_of(key)
        size = row_parts(self.view.visualRect(self.model.index(row, 0)))["row"].size() if row >= 0 else None
        title, ids = a.title, list(a.item_ids)
        if key in self.picks and len(self.picks) > 1:       # A4: a picked row carries every pick, in the tray's order
            title, ids = self._many(self.picked())
        if not moves.begin_by_id(ids, "arrivals", title, global_pos, size):
            return False
        self.clear_picks()
        self._dragging = True
        pix = self.grab()
        if self.fade is None:
            self.fade = _Fade(self.parentWidget(), pix, self.geometry())
        else:
            self.fade.pix = pix
            self.fade.setGeometry(self.geometry())
        self.fade.set_alpha(1.0)
        self.fade.show()
        self.fade.raise_()
        self.hide()
        fade = self.fade
        motion.clock().animate(theme.MOTION["tray-fade"], lambda k: fade.set_alpha(1.0 - k), on_done=fade.hide,
                               kind="fade", owner=fade, on_end=fade.hide)
        self._drag_watch.start()
        return True

    def _drag_ended(self):
        moves = self._moves()
        if moves is not None and moves.running is not None:
            return
        self._drag_watch.stop()
        if self.fade is not None:
            self.fade.hide()
        if not self._dragging:
            return
        self._dragging = False
        if self.groups and self.inset.count:        # back where it was, still open (A2 #27), never animated again
            self._apply()
            self.place()
            QWidget.setVisible(self, True)
            self.raise_()
        else:
            self.inset.set_lit(False)


class _HeadObj:
    """A group head's row in the model: the same object while its words are (its row never repainted for nothing)."""
    __slots__ = ("kind", "label")

    def __init__(self, kind, label):
        self.kind, self.label = kind, label
