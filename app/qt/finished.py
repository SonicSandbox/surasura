"""Finished's actions (W3.2 Q4; RUNBOOK §1 *Finished* and *What if I added it back?*, §5 leans 1 and 8, §5a IK-1, IK-5,
IK-11, N3, N15; Sonic's W3.2-1: the card with the numbers and the first 20 new words with their readings).

Finished keeps today's layout (`screens.FinishedPage`, `rows.py`'s FINISHED rows); this file is what its rows ask for:
- **Put back** (the hover's button, and ⋯): `Writer.put_back` — to the top of Current and its cards back in the learning
  order, one store command, one Undo (IK-1); its toast with Undo. Past Graduates (2.x's) are rows like any.
- **⋯** (a click, or Enter / Space / the menu key on a row the keyboard is on): *What if I added it back?* · *Put back* ·
  *Study its cards first* ↔ *Done with its cards* (`Writer.pin`; E23: a pin kept through finishing shows as *Done with
  its cards*) · *Its N cards in Anki* › *Leave its new cards out of your order* ↔ *Put them back in the order*
  (`Writer.keep_cards`, the row's `cards_out` the state shown; the Anki half is P4.1's: these words say what the store
  does, never that Anki changed) · *Open its folder* (`windows.open_url`, N3). *Mine* (no cards) and *Mine it too* show
  once P4.1 sets `on_mine` / `on_mine_too`. The writes greyed with the store's reason while it can't be written (E4).
- **What if I added it back?**: a small slate card under the row, at once — a dash while the arrivals worker
  (`app/services/arrivals.ArrivalsWorker`, E2.2 D10) answers for its files, each asked with the earlier ones `placed`
  at the top of NOW, in order (IK-5): *At the top of Current it would bring N new words · M % known* and the first 20
  new words with their readings, in the order he'd meet them; *Put back* · *Open your journey*. Nothing moves. Esc,
  Back, ✕ and a click outside close it. N = the distinct words over its files (each file's `words`: its list words, none
  known): a word in every episode is one new word. M = known ÷ counted over its files (G1.2-4's one definition).
- **The picks (A4):** Ctrl / Shift+click and Ctrl+A pick Finished's rows as Current's; ⋯ or a right-click on a
  picked row while 2+ are picked offers *Up next* (*Put back*'s command) · *Soon* · *Goal* · *Remove…* for all of them,
  each one store command (`item_menu.fill_picks_menu`, `drag.DragController.send_picks`).
- **Add what you finished before…** (the heading's button): files or a folder → `finished_import.ImportJob` (a registry
  job: its progress on the hairline and the bar's line; the button says *Stop adding* while it runs), then the toast
  *Added N to Finished* with Undo (only the job's copies go to the trash). **Files dropped from Explorer** on the
  Finished tab or the Finished list go through the same job (lean 8).

Nothing here reads or writes the store on the window's thread: the writes are the window's writer's (queued, journalled;
their toasts and Undo through W3.1a's `drag.DragController`), the folder check and the estimates run on workers.
"""
import os
import time

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton,
                             QVBoxLayout)

from app import path_utils, theme
from app.qt import bridge, drag, motion, rows, shadow, strings, style, windows
from app.qt import press as qpress
from app.services import window_idle

WORDS_SHOWN = 20                                     # Sonic's W3.2-1: the first 20 new words
LAND_MS = 50                                         # how often the import toast looks for the writer's answer
LAND_DEADLINE_S = 300                                # ... and for how long (W3.2 H T2): then a line, never for ever


def open_folder_of(win, language, row, lst, say):
    """*Open its folder* (Current's ⋯ and Finished's), one press (`press.open`, round 8 row 45): the row's ⋯ turns in
    `lst` (IK-2) from the frame of the press; the folder — the content's own (`own_folder`, a7: its originals', else the
    nearest one above, else its stored copy's) — is looked for (a drive may be slow or gone, N4) and opened on a worker;
    none there — or it couldn't open — `say` says so, as it says when the folder that opened isn't its own (choice 24).
    A second press meanwhile does nothing."""
    from app.services import own_folder
    every = [e.id for e in row.episodes]
    rels = [e.rel_path for e in row.episodes if e.rel_path]
    ids = every[:1]
    data, opener = path_utils.get_data_path(language), own_folder.opener_of(win)

    how = []

    def there():
        path, way = own_folder.read_how(opener, data, every, rels)
        how.append(way)
        return path if path and os.path.isdir(path) else None

    def opened(found):
        if not found:
            say(strings.FIN_NO_FOLDER.format(title=row.title))
        elif how and how[-1] in strings.FOLDER_GONE:            # choice 24: its own folder gone, one line says so
            say(strings.FOLDER_GONE[how[-1]])
    return qpress.open(win, there, key=("open-folder", row.key), at=qpress.row_mark(lst, ids) if ids else None,
                       then=opened, failed=lambda _info: say(strings.FIN_NO_FOLDER.format(title=row.title)))


def file_paths(language, row):
    """(absolute path, data-folder-relative id) of each of a row's files, in its order."""
    data = path_utils.get_data_path(language)
    return [(os.path.join(data, *e.rel_path.split("/")), e.rel_path) for e in row.episodes if e.rel_path]


def placed_before(files, k):
    """IK-5: the files before file `k` as the worker's `placed` — the first at the top of NOW, each next one after the
    one before it (anchors are data-folder-relative ids, as the plan names its files)."""
    return [{"path": files[j][0], "tier": "now", "before": None, "after": files[j - 1][1] if j else None}
            for j in range(k)]


def what_if_numbers(answers, score="words"):
    """The card's numbers from the worker's answers (one per file, in order; None or {"error"} for one that failed) ->
    {"n": distinct new words or None, "pct": % known (rounded) or None, "words": the first `WORDS_SHOWN` [Word, Reading]
    in the order met, "state": "ok" · "no-plan" (no Generate yet: % only) · "none" (no answer at all), "score": what
    "pct" is — COMPREHENSION-1: *Known sentences* while `score` says so and every answer counted them, else the words'}."""
    good = [a for a in answers if isinstance(a, dict) and "error" not in a]
    if not good:
        return {"n": None, "pct": None, "words": [], "state": "none", "score": "words"}
    known = sum(a.get("known") or 0 for a in good)
    counted = sum(a.get("counted") or 0 for a in good)
    pct = round(known / counted * 100) if counted else None
    shown = "words"
    if score == "sentences" and all(a.get("ks") for a in good):
        from app.services.view_rows import ks_pct, ks_sum
        spct = ks_pct(ks_sum(a["ks"] for a in good))
        if spct is not None:
            pct, shown = round(spct), "sentences"
    if any(a.get("reason") == "no-plan" or a.get("n_new_top") is None for a in good):
        return {"n": None, "pct": pct, "words": [], "state": "no-plan", "score": shown}
    seen, words = set(), []
    for a in good:
        for w in a.get("words") or ():
            key = (w[0], w[1] if len(w) > 1 else "")
            if key not in seen:
                seen.add(key)
                words.append(list(key))
    return {"n": len(words), "pct": pct, "words": words[:WORDS_SHOWN], "state": "ok", "score": shown}


def word_text(word, reading):
    """A word with its reading (none when the reading is the word as written)."""
    return word if not reading or reading == word else f"{word}（{reading}）"


def library_picks(view, rels):
    """FRICTION-WINDOW L9: what the picked library paths are in the window's view (`rels`: data-folder-relative, '/',
    a file's or a folder's: a folder takes every file under it) -> ([(title, item ids, row keys)] to finish — a whole
    row by its title, part of one by its first file's label; Current's rows and New arrivals', as the view holds them),
    whether any of them is in Finished already). Compared case-blind (Windows' paths)."""
    wanted = [r.casefold().rstrip("/") for r in rels if r]

    def hit(rel):
        rel = (rel or "").casefold()
        return bool(rel) and any(rel == w or rel.startswith(w + "/") for w in wanted)
    out, already = [], False
    for month in getattr(view, "finished", None) or ():
        if any(hit(e.rel_path) for r in month.rows for e in r.episodes):
            already = True
    for row in getattr(view, "rows", None) or ():
        eps = [e for e in row.episodes if hit(e.rel_path)]
        if eps:
            whole = len(eps) == len(row.episodes)
            out.append((row.title if whole or len(eps) > 1 else strings.FIN_MINE_PART.format(title=row.title, ep=eps[0].label),
                        [e.id for e in eps], (row.key,)))
    for a in getattr(view, "arrivals", None) or ():
        ids = [i for i, rel in zip(a.item_ids, a.rel_paths) if hit(rel)]
        if ids:
            out.append((a.title, ids, (a.key,)))
    return out, already


def _videos_apart(paths):
    """FINISHED-VIDEOS: the picks apart -> (folders that hold a video at any depth: read where they are; videos picked
    alone: Q3, a line; the rest: today's copy). One walk per picked folder, stopping at its first video."""
    from app.connect.runner import VIDEO_EXTENSIONS
    folders, alone, rest = [], [], []
    for p in paths:
        if os.path.isdir(p):
            (folders if _holds_video(p, VIDEO_EXTENSIONS) else rest).append(p)
        elif os.path.splitext(p)[1].lower() in VIDEO_EXTENSIONS:
            alone.append(p)
        else:
            rest.append(p)
    return folders, alone, rest


VIDEO_DEPTH = 4                                  # how deep a picked folder is looked into for a video (F8)


def _holds_video(folder, exts):
    """A video at most `VIDEO_DEPTH` folders below `folder` (Show/Season/Disc/ep: + Add's look is bounded the same way,
    `add_menu.AUDIO_DEPTH`) — the walk on the window thread stops at the first one."""
    top = folder.rstrip("\\/").count(os.sep)
    for where, dirs, files in os.walk(folder):
        if any(os.path.splitext(f)[1].lower() in exts for f in files):
            return True
        if where.rstrip("\\/").count(os.sep) - top >= VIDEO_DEPTH:
            dirs[:] = []
    return False


def finished_read_line(name, answer):
    """FINISHED-VIDEOS: the bar's line for a folder read into Finished (`SourceLooks.add`'s answer) — what it added and
    how many of those wait for subtitles, nothing found there, everything in already, or why it couldn't be read.
    FINISHED-COPIES: how many Finished rows copied in before found their videos there (`paired`); a read that failed
    is one plain line (Q6a: its error is in the log, `SourceLooks._add`)."""
    from app.services.source_looks import READ_FAILED
    refused = answer.get("refused")
    result = answer.get("result") or {}
    if refused == READ_FAILED:
        return (strings.FIN_IMPORT_UNREADABLE if answer.get("taken_back") or answer.get("change") is None else
                strings.FIN_IMPORT_UNREADABLE_LEFT).format(name=name)
    if refused:
        return strings.FIN_IMPORT_FAILED.format(why=strings.SOURCES_NO_LIBRARY if refused == "no-library" else
                                                strings.store_reason(refused))
    if answer.get("later"):
        return strings.SOURCES_READ_LATER.format(name=name)
    if not result.get("reachable", True):
        return strings.SOURCES_UNREACHABLE.format(name=name)
    added, waiting, paired = result.get("added") or 0, answer.get("waiting") or 0, result.get("paired") or 0
    if added and waiting:
        line = strings.FIN_IMPORTED_WAITING.format(n=f"{added:,}", w=f"{waiting:,}")
    elif added:
        line = strings.FIN_IMPORTED.format(n=f"{added:,}")
    elif paired:
        return strings.FIN_IMPORT_PAIRED.format(n=f"{paired:,}")
    else:
        return strings.FIN_IMPORT_NOTHING if result.get("found") else strings.FIN_IMPORT_NONE_FOUND.format(name=name)
    return strings.FIN_IMPORT_PAIRED_TOO.format(line=line, n=f"{paired:,}") if paired else line


def _cant_line(job):
    """HELP-1213: the bar's line for what an import couldn't take (`ImportJob.left`: a file of another kind, a book
    locked or without the library's language, a folder with nothing to take), by its name — or None."""
    left = getattr(job, "left", None) or []
    if not left:
        return None
    name, why = left[0]
    why = strings.FIN_IMPORT_CANT_WHY.get(why, why)
    if len(left) == 1:
        return strings.FIN_IMPORT_CANT.format(name=name, why=why)
    return strings.FIN_IMPORT_CANT_N.format(n=f"{len(left):,}", name=name, why=why)


class _ImportTicket(drag.Ticket):
    """The importer's ticket, kept in the drag controller's `tickets` while it copies and lands, so Ctrl+Z then takes
    the import back as it lands (AD2-5; L1 N6). `taken_back`: its Undo was asked before it landed (the controller
    clears `undo_asked` as it takes the change back) — no *Added N* toast then."""
    __slots__ = ("taken_back",)

    def __init__(self, text):
        self.taken_back = False
        super().__init__(text)

    @property
    def undo_asked(self):
        return drag.Ticket.undo_asked.__get__(self)

    @undo_asked.setter
    def undo_asked(self, on):
        if on:
            self.taken_back = True
        drag.Ticket.undo_asked.__set__(self, on)


class _TicketWriter:
    """The importer's writer: the window's own, its command labelled with the toast's ticket (so the toast's Undo is
    that change's, through W3.1a's `DragController`). `answer`: the writer's own answer for this import (its thread
    sets it) — `saved` / `changed`, or `refused` / `failed` — which the toast is decided from (L1 S6)."""

    def __init__(self, writer, ticket):
        self.writer, self.ticket = writer, ticket
        self.answer = None

    def can_write(self):
        return self.writer.can_write()

    def reason(self):
        return self.writer.reason()

    def stopped(self):
        stopped = getattr(self.writer, "stopped", None)
        return bool(stopped()) if stopped is not None else False

    def import_finished(self, paths, copied=(), label=None, answer=None):
        def answered(cmd):
            self.answer = {k: cmd[k] for k in ("saved", "changed", "refused", "failed") if k in cmd}
            if answer is not None:
                answer(cmd)
        return self.writer.import_finished(paths, copied=copied, label=self.ticket, answer=answered)


class _Relay(QObject):
    answer = pyqtSignal(object, object)             # (the card's token, (file index, answer))
    imported = pyqtSignal(object)                   # the ImportJob, ended


class _Away(QObject):
    """A press outside the card closes it, as Esc does; the press goes on to what it was on."""

    def __init__(self, card):
        super().__init__(card)
        self.card = card

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonPress and self.card.isVisible():
            at = event.globalPosition().toPoint()
            if not self.card.rect().translated(self.card.mapToGlobal(QPoint(0, 0))).contains(at):
                self.card.close()
        return False


class WhatIfCard(motion.Overlay):
    """*What if I added it back?*: the numbers, the first new words with their readings, *Put back* and *Open your
    journey*, in slate navy with its lit top edge (`style.paint_overlay`)."""
    how = "pop"
    shadow_name = "menu"
    focus = True

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("whatif")
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        f = theme.text_factor(style.current()[1])
        box = QVBoxLayout(self)
        box.setContentsMargins(round(16 * f), round(12 * f), round(12 * f), round(14 * f))
        box.setSpacing(round(6 * f))
        top = QHBoxLayout()
        self.heading = QLabel(strings.WHATIF_HEADING, self)
        self.heading.setObjectName("popeyebrow")
        top.addWidget(self.heading, 1)
        self.close_button = QToolButton(self)
        self.close_button.setText("✕")
        self.close_button.setToolTip(strings.WHATIF_CLOSE_TIP)
        self.close_button.setAccessibleName(strings.WHATIF_CLOSE_NAME)
        self.close_button.setAutoRaise(True)
        self.close_button.clicked.connect(self.close)
        top.addWidget(self.close_button)
        box.addLayout(top)
        self.line = QLabel(self)
        self.line.setObjectName("popband")
        self.line.setTextFormat(Qt.TextFormat.PlainText)
        self.line.setWordWrap(True)
        box.addWidget(self.line)
        self.words = QLabel(self)
        self.words.setObjectName("popline")
        self.words.setTextFormat(Qt.TextFormat.PlainText)
        self.words.setWordWrap(True)
        box.addWidget(self.words)
        buttons = QHBoxLayout()
        buttons.setSpacing(round(8 * f))
        self.put_back = QPushButton(strings.FIN_PUT_BACK, self)
        self.put_back.setToolTip(strings.WHATIF_PUT_BACK_TIP)
        self.journey = QPushButton(strings.WHATIF_JOURNEY, self)
        self.journey.setToolTip(strings.WHATIF_JOURNEY_TIP)
        buttons.addWidget(self.put_back)
        buttons.addWidget(self.journey)
        buttons.addStretch(1)
        box.addLayout(buttons)
        self.row = None
        self.anchor = None                          # the row's rect, in the parent's coordinates
        self.shadow = shadow.Follower(self, self.shadow_name)
        self._away = _Away(self)
        parent.installEventFilter(self)
        self.hide()

    def open_now(self):
        """Open or opening (hidden until its motion ends): an answer is shown."""
        return self.isVisible() or motion.opening_of(self) is not None

    def show_for(self, row, anchor):
        """Open under `anchor` (the row's rect in the parent) for `row`, its numbers a dash until they come."""
        self.row, self.anchor = row, anchor
        self.setAccessibleName(strings.WHATIF_NAME.format(title=row.title))
        self.show_numbers(None)
        if not self.open_now():
            self.place()
            self.open()
        else:
            self.place()

    def show_numbers(self, numbers):
        dash = strings.WHATIF_DASH
        if numbers is None:                         # still counting
            self.line.setText(strings.WHATIF_LINE.format(n=dash, pct=dash))
            self.words.setText("")
            self.words.setVisible(False)
        else:
            pct = dash if numbers["pct"] is None else strings.WHATIF_PCT.format(pct=numbers["pct"])
            n = dash if numbers["n"] is None else f"{numbers['n']:,}"
            line = strings.WHATIF_LINE_SENTENCES if numbers.get("score") == "sentences" else strings.WHATIF_LINE
            self.line.setText(line.format(n=n, pct=pct))
            if numbers["state"] == "none":
                text = strings.WHATIF_NONE
            elif numbers["state"] == "no-plan":
                text = strings.by_itself(self.window(), strings.WHATIF_NO_PLAN, strings.WHATIF_NO_PLAN_AUTO)
            elif not numbers["words"]:
                text = strings.WHATIF_NO_WORDS
            else:
                text = strings.WHATIF_WORDS.format(words=" · ".join(word_text(*w) for w in numbers["words"]))
            self.words.setText(text)
            self.words.setVisible(True)
        if self.open_now():
            self.place()

    def place(self):
        """Under its row, its left on the row's text, kept inside the window."""
        p = self.parentWidget()
        self.ensurePolished()
        width = min(round(theme.size("tray", style.current()[1])), p.width() - 16)
        lay = self.layout()
        lay.activate()
        height = lay.totalHeightForWidth(width) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        a = self.anchor
        x = max(8, min(a.left() + 40, p.width() - width - 8)) if a is not None else 8
        y = a.bottom() + 2 if a is not None else 8
        if y + height > p.height() - 8 and a is not None:       # no room under it: above it
            y = max(8, a.top() - height - 2)
        self.setGeometry(x, y, width, height)

    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self._away)

    def hideEvent(self, event):
        super().hideEvent(event)
        QApplication.instance().removeEventFilter(self._away)

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize and self.isVisible():
            self.place()
        return False

    def paintEvent(self, _event):
        p = QPainter(self)
        style.paint_overlay(p, self.rect(), theme.RADII["menu"])
        p.end()


class FinishedActions(QObject):
    """Finished's rows' actions, the card, the importer and Explorer's drops, on the window's thread. Made by the shell
    when it has a writer (W3.1a's `DragController` holds the toasts and Undo). `estimator(path, placed, callback)`: the
    arrivals worker's `estimate` (default: the window's worker, made on first use). The controller, the writer and the
    language are the window's as they are at each call (L1 S5): a library or language switch (P0's, which rebuilds
    `win.moves`) needs nothing rebuilt here, and never sends a write to the library left."""

    def __init__(self, win, estimator=None):
        super().__init__(win)
        self.win = win
        self.page = win.page_widgets["finished"]
        self.lst = self.page.list
        self.estimator = estimator
        self.on_mine = None                         # P4.1: (row) — *Mine* on a row with no cards (hidden until set)
        self.on_mine_too = None                     # P4.1: (row) — *Mine it too* (hidden until set)
        self.running = None                         # (the list's drag API: no drag of Finished's rows)
        self.relay = _Relay(self)
        self._gate = bridge.Gate(self.relay)         # the estimator's and the import's threads reach it only so
        q = Qt.ConnectionType.QueuedConnection
        self.relay.answer.connect(self._answered, q)
        self.relay.imported.connect(self._imported, q)
        self.page.on_put_back = self.put_back
        self.page.on_menu = self.menu
        self.page.on_import = self.pick
        self._figures_of = None                     # FIN-WALL: (language, the view's Finished) its figures are read for
        self.page.on_figures = self.figures
        banked = getattr(getattr(win, "bridge", None), "stats_banked", None)
        if banked is not None:                      # a Generate's or a sync's counts are in: read again when next shown
            banked.connect(self._figures_old)
        self.page.importer.setVisible(True)
        qpress.room(self.page.importer)              # round 8 row 45: *Stop adding*'s arc has its room at rest
        self.lst.drag = self                        # Explorer's files on the list come here (`files_dropped`)
        self.lst.pickable = lambda row: row.piece_id is not None     # --- A4: Finished's rows are picked too
        register = getattr(win, "register_overlay", None)
        if register is not None:                    # ... Esc / Back let them go (the shell's router)
            register(self.lst.picks)
        self.lst.setAcceptDrops(True)
        self.tab = win.tab_buttons.get("finished")
        if self.tab is not None:                    # ... and on the Finished tab (lean 8)
            self.tab.setAcceptDrops(True)
            self.tab.installEventFilter(self)
        self.card = WhatIfCard(win.centralWidget())
        self.card.put_back.clicked.connect(self._card_put_back)
        self.card.journey.clicked.connect(self._card_journey)
        win.register_overlay(self.card)
        self._asking = None                         # (token, row, answers) of the card's estimates
        self.import_job = None
        self.reading = {}                           # FINISHED-VIDEOS: folders read into Finished, until their look answers
        self._landing = None                        # (the import handed to the writer, idle looks) until it lands
        self._land_until = 0.0                      # ... and the monotonic time `_land` stops looking (T2)
        self._land_timer = QTimer(self)
        self._land_timer.setSingleShot(True)
        self._land_timer.setInterval(LAND_MS)
        self._land_timer.timeout.connect(self._land)
        self.last_menu = None

    # --- FIN-WALL: the page's hours and each title's *then → now* ------------------------------------------------------ #
    def figures(self):
        """Read on a worker when Finished isn't what they were last read for; the last banked hours meanwhile."""
        from app.services import stats
        view = self.page.view_model
        if view is None or view.loading or not self.page.isVisible():
            return
        was, now = self._figures_of, (view.language, view.finished)
        if was is not None and was[0] == now[0] and was[1] is now[1]:
            return
        self._figures_of = now
        if was is None or was[0] != now[0]:
            self.page.set_figures((stats.banked(now[0]) or {}).get("hours_finished"), {})

        def landed(got):
            if self._figures_of is not now:
                return
            if got is None:                         # (the store was busy, or isn't ready: read again when next shown)
                self._figures_of = (now[0], None)
            else:
                self.page.set_figures(got["total"], got)
        services = getattr(self.win, "services", None)
        settings = services.settings.get() if getattr(services, "settings", None) is not None else None
        bridge.run_in_worker(stats.finished_page, now[0], None, None, settings, then=landed, tier=window_idle.T1)

    def _figures_old(self, _told=None):
        if self._figures_of is not None:
            self._figures_of = (self._figures_of[0], None)
        self.figures()

    @property
    def moves(self):
        return self.win.moves

    @property
    def writer(self):
        return self.win.services.writer

    @property
    def language(self):
        return self.win.language

    def _refused(self):
        """No controller (no library open now), or the store can't be written (said in the bar): True."""
        moves = self.moves
        return moves is None or self.writer is None or moves.refused() is not None

    # --- the writes ----------------------------------------------------------------------------------------------- #
    def put_back(self, row):
        """*Put back*: to the top of Current and its cards back in the order (IK-1), its toast with Undo — a press until
        the host's re-order for it lands (finish-pending: after the Generate it starts), the bar's arc (the row leaves
        this list)."""
        if self._refused():
            return None
        if self.card.isVisible() and self.card.row is not None and self.card.row.key == row.key:
            self.card.close()
        ids = drag.ids_of(row)
        return self.moves._give(drag.Ticket(strings.FIN_PUT_BACK_DONE.format(title=row.title), (row.key,), ids),
                                lambda t: self.writer.put_back(ids, label=t), anki=drag.on_bar)

    def pin(self, row, on):
        """*Study its cards first* (on) ↔ *Done with its cards* (off)."""
        if self._refused():
            return None
        ids = drag.ids_of(row)
        text = (strings.FIN_PINNED if on else strings.FIN_UNPINNED).format(title=row.title)
        return self.moves._give(drag.Ticket(text, (row.key,), ids), lambda t: self.writer.pin(ids, on, label=t))

    def keep_cards(self, row, on):
        """*Put them back in the order* (on) ↔ *Leave its new cards out of your order* (off): the store's flag — a press
        until the host's re-order for it lands (finish-pending), the row's ⋯ turning (it stays in this list)."""
        if self._refused():
            return None
        ids = drag.ids_of(row)
        text = (strings.FIN_CARDS_IN if on else strings.FIN_CARDS_OUT).format(title=row.title)
        lst, marked = self.lst, [row.episodes[0].id] if row.episodes else []
        return self.moves._give(drag.Ticket(text, (row.key,), ids), lambda t: self.writer.keep_cards(ids, on, label=t),
                                anki=lambda: qpress.row_mark(lst, marked) if marked else None)

    def open_folder(self, row):
        """*Open its folder* (`open_folder_of`: its ⋯ turns, looked for and opened on a worker)."""
        return open_folder_of(self.win, self.language, row, self.lst, self._say)

    # --- ⋯ ------------------------------------------------------------------------------------------------------------ #
    def menu_entries(self, row):
        """⋯'s entries for a Finished row, in order: [(name, label, tip, enabled, children)] — `children` the
        submenu's entries in the same shape (or None)."""
        writer = self.writer
        writable = writer is not None and self.moves is not None and writer.can_write()
        reason = None
        if not writable:
            raw = (writer.reason() if writer is not None else None) or ""
            reason = strings.FIN_REFUSED_TIP.format(reason=strings.READ_ONLY_REASONS.get(raw) or raw)

        def entry(name, key=None, label=None, writes=True, children=None):
            words, tip = strings.FIN_MENU[key or name]
            ok = writable or not writes
            return (name, label or words, tip if ok else reason, ok, children)
        out = [entry("what-if", writes=False), entry("put-back"),
               entry("unpin") if row.studying else entry("pin")]
        cards = sum(e.cards or 0 for e in row.episodes)
        if cards:
            label = strings.FIN_MENU["cards"][0].format(n=f"{cards:,}")
            out.append(entry("cards", label=label, writes=False,
                             children=[entry("cards-in") if row.cards_out else entry("cards-out")]))
            if self.on_mine_too is not None:
                out.append(entry("mine-too"))
        else:
            out.append(entry("cards", key="cards-none", writes=False,
                             children=[entry("cards-in") if row.cards_out else entry("cards-out")]))
            if self.on_mine is not None:
                out.append(entry("mine"))
        out.append(entry("folder", writes=False))
        return out

    # --- A4: the picks ------------------------------------------------------------------------------------------- #
    def picked_rows(self):
        """Finished's picked rows in the list's order."""
        keys = self.lst.picked_rows
        return [e[1] for e in self.lst.model().entries if e[0] == rows.FINISHED and e[1].key in keys] if keys else []

    def picks_menu(self, row, at):
        """⋯ / right-click on a picked row while 2+ are picked: *Up next* · *Soon* · *Goal* · *Remove…* for all of
        them. -> the menu."""
        from app.qt import item_menu                # (item_menu imports this module)
        n = len(self.picked_rows())
        m = drag.list_menu(self.lst, strings.PICKS_TITLES.format(n=f"{n:,}"))
        item_menu.fill_picks_menu(m, n, "finished", self.writer, self.send_picks)
        self.last_menu = m
        m.popup(at)
        return m

    def send_picks(self, name):
        """A picks' ⋯ entry: ONE store command for every picked row (`DragController.send_picks`, their cards back in
        the order as they leave Finished), the picks let go; *Remove…* asks first."""
        from app.qt import item_menu
        rows_ = self.picked_rows()
        if not rows_ or self.moves is None:
            return None
        ids = [i for r in rows_ for i in drag.ids_of(r)]
        keys = [r.key for r in rows_]
        if name == "remove":
            return item_menu.ask_remove_picks(self.win, self.moves, len(rows_), ids, keys, then=self.lst.clear_picks)
        seq = self.moves.send_picks(name, ids, len(rows_), keys, "finished")
        if seq is not None:
            self.lst.clear_picks()
        return seq

    def menu(self, row, at):
        """⋯: a plain menu in the theme's style (Esc closes it), its entries' tips shown. A4: on a picked row while 2+
        are picked, the picks' own (`picks_menu`)."""
        if row.key in self.lst.picked_rows and len(self.lst.picked_rows) > 1:
            return self.picks_menu(row, at)
        m = drag.list_menu(self.lst, row.title)         # R5: the list's one menu, emptied as it hides (L1 N7)
        m.setAccessibleName(strings.FIN_MENU_NAME.format(title=row.title))
        for name, label, tip, ok, children in self.menu_entries(row):
            if name == "folder":                                    # --- W3.2 L3: Change cover… before Open its folder
                from app.qt import covers as qcovers
                writable = self.writer.can_write()
                raw = "" if writable else (self.writer.reason() or "")
                qcovers.add_cover_menu(m, row, writable, None if writable else strings.FIN_REFUSED_TIP.format(
                    reason=strings.READ_ONLY_REASONS.get(raw) or raw))
            if children is not None:
                sub = drag.sub_menu(m, label)
                sub.setObjectName("rowmenu")
                sub.setToolTipsVisible(True)
                sub.menuAction().setToolTip(tip)
                for c_name, c_label, c_tip, c_ok, _c in children:
                    self._action(sub, row, c_name, c_label, c_tip, c_ok)
                continue
            self._action(m, row, name, label, tip, ok)
        self.last_menu = m
        m.popup(at)
        return m

    def _action(self, menu, row, name, label, tip, ok):
        act = drag.menu_action(menu, label, lambda n=name: self.menu_pick(row, n))
        act.setToolTip(tip)
        act.setEnabled(ok)
        menu.addAction(act)
        return act

    def menu_pick(self, row, name):
        if name == "what-if":
            self.what_if(row)
        elif name == "put-back":
            self.put_back(row)
        elif name in ("pin", "unpin"):
            self.pin(row, name == "pin")
        elif name in ("cards-in", "cards-out"):
            self.keep_cards(row, name == "cards-in")
        elif name == "folder":
            self.open_folder(row)
        elif name == "mine" and self.on_mine is not None:
            self.on_mine(row)
        elif name == "mine-too" and self.on_mine_too is not None:
            self.on_mine_too(row)

    # --- What if I added it back? --------------------------------------------------------------------------------- #
    def what_if(self, row):
        """The card under the row at once (a dash), then the worker's answers for its files (IK-5)."""
        model = self.lst.model()
        i = next((n for n, e in enumerate(model.entries) if getattr(e[1], "key", None) == row.key), None)
        parent = self.card.parentWidget()
        anchor = None
        if i is not None:
            r = self.lst.visualRect(model.index(i, 0))
            top_left = self.lst.viewport().mapTo(parent, r.topLeft())
            anchor = r.translated(top_left - r.topLeft())
        self.card.show_for(row, anchor)
        files = file_paths(self.language, row)
        token = object()
        self._asking = (token, row, [None] * len(files), set())
        if not files:
            self.card.show_numbers(what_if_numbers([]))
            return
        ask = self.estimator or self._worker_estimate
        for k, (path, _rel) in enumerate(files):
            try:
                ask(path, placed_before(files, k),
                    lambda answer, k=k, token=token: self._gate.emit("answer", token, (k, answer)))
            except Exception as e:                   # no worker: that file counts as no answer
                self._gate.emit("answer", token, (k, {"error": str(e)}))

    def _score(self):
        """COMPREHENSION-1: `known_score` as the window's rows paint it (the Current list's), else the words."""
        current = getattr(self.win, "page_widgets", {}).get("current")
        return getattr(getattr(getattr(current, "list", None), "delegate", None), "score", "words")

    def _worker_estimate(self, path, placed, callback):
        """The window's arrivals worker (one per language, shared with New arrivals: `services.arrivals_worker`)."""
        return self.win.arrivals_worker().estimate(path, placed=placed, callback=callback,    # IK-L2-2: one slot
                                                   pressed=True)        # Haya-LD: your *What if*: never held

    def _answered(self, token, answer):
        asking = self._asking
        if asking is None or asking[0] is not token:
            return                                  # an older card's answer
        k, value = answer
        _token, _row, answers, got = asking
        answers[k] = value
        got.add(k)
        if len(got) == len(answers) and self.card.open_now():
            self.card.show_numbers(what_if_numbers(answers, self._score()))

    def _card_put_back(self):
        row = self.card.row
        self.card.close()
        if row is not None:
            self.put_back(row)

    def _card_journey(self):
        self.card.close()
        self.win._open_journey(asked=True)          # (the card has closed: the bar's arc while it opens)

    # --- Add what you finished before… --------------------------------------------------------------------------- #
    def pick(self):
        """The heading's button: its menu (*Files…* · *A folder…*) — or, while an import runs, *Stop adding*."""
        if self.import_job is not None:              # round 8 row 45: the arc and *Stopping…* from the press, until the
            if qpress.begin(self.page.importer, self._stop_key(self.import_job),                # job ends
                            busy=strings.FIN_IMPORT_STOPPING, win=self.win) is not None:
                self.import_job.cancel()
                self._stop_reading()
            return None
        if self.reading:                             # FINISHED-VIDEOS: a folder's look runs — *Stop adding* stops it
            if qpress.begin(self.page.importer, ("finished-stop-read",), busy=strings.FIN_IMPORT_STOPPING,
                            win=self.win) is not None:
                self._stop_reading()
            return None
        m = QMenu(self.page.importer)
        m.aboutToHide.connect(m.deleteLater)            # (L1 N7)
        m.setObjectName("rowmenu")
        m.setToolTipsVisible(True)
        for (label, tip), how in ((strings.FIN_IMPORT_FILES, "files"), (strings.FIN_IMPORT_FOLDER, "folder")):
            act = drag.menu_action(m, label, lambda h=how: self._choose(h))
            act.setToolTip(tip)
            m.addAction(act)
        self.last_menu = m
        b = self.page.importer
        m.popup(b.mapToGlobal(b.rect().bottomLeft()))
        return m

    def _choose(self, how):
        if how == "files":
            patterns = " ".join("*" + ext for ext in path_utils.CONTENT_EXTENSIONS + path_utils.BOOK_EXTENSIONS)
            paths, _f = QFileDialog.getOpenFileNames(self.page, strings.FIN_IMPORT_PICK, windows.content_folder(),
                                                     strings.FIN_IMPORT_FILTER.format(patterns=patterns))
        else:
            folder = QFileDialog.getExistingDirectory(self.page, strings.FIN_IMPORT_PICK, windows.content_folder())
            paths = [folder] if folder else []
        if paths:
            self.import_paths(paths)

    def import_paths(self, paths):
        """Files or folders from anywhere into Finished, dated *Earlier* (`ImportJob`). -> the job, or None. A file or
        folder already in the library (its data folder) is never an import dated *Earlier* (L1 N5): it is finished
        from where it stands, as its row's drag would (`_finish_mine`, FRICTION-WINDOW L9)."""
        paths = [os.path.normpath(p) for p in paths if p]
        if not paths or self._refused():
            return None
        if self.import_job is not None:                  # SUBS-ASK-2: said, never a drop that does nothing
            more = f" +{len(paths) - 1}" if len(paths) > 1 else ""
            self._say(strings.FIN_IMPORT_BUSY.format(name=(os.path.basename(paths[0]) or paths[0]) + more))
            return None
        from app.library_store import library_rel
        data = path_utils.get_data_path(self.language)
        mine = [p for p in paths if library_rel(data, p) is not None]
        if mine:
            self._finish_mine(mine, data)                # FRICTION-WINDOW L9: he said it's finished: it is
            paths = [p for p in paths if p not in mine]
            if not paths:
                return None
        folders, alone, paths = _videos_apart(paths)     # FINISHED-VIDEOS: videos are read where they are
        if alone:
            self._say(strings.FIN_IMPORT_VIDEO_FILE)     # Q3: a video picked alone adds nothing (its folder does)
        looks = getattr(self.win, "looks", None)
        for folder in folders:
            if looks is None:
                paths.append(folder)                     # (no looks — a 2.x library: copied as before)
            else:
                self.read_finished(folder)
        if not paths:
            return None
        from app.services import finished_import
        ticket = _ImportTicket("")
        job = finished_import.ImportJob(self.language, paths, _TicketWriter(self.writer, ticket),
                                        self.win.services.registry, on_done=self._gate.caller("imported"))
        job.ticket = ticket
        if job.start() is None:
            self.moves.refused()
            return None
        self.moves.tickets.append(ticket)           # Ctrl+Z meanwhile takes this import back as it lands (L1 N6)
        self.import_job = job
        self._show_importing(True)
        return job

    def _finish_mine(self, mine, data):
        """FRICTION-WINDOW L9: library files or folders picked or dropped for Finished — finished from where they stand
        (`DragController._finish`: its toast, its Undo and *When you finish something*'s choice for its cards, as a
        drag to Finished), one finish for all of them; what is in Finished already says so; a file the view doesn't
        hold (Goal, a waiting look) keeps today's line, to finish it from its row."""
        from app.library_store import library_rel
        groups, already = library_picks(self.moves.base(), [library_rel(data, p) for p in mine])
        if groups:
            ids = [i for _t, g, _k in groups for i in g]
            keys = tuple(k for _t, _g, ks in groups for k in ks)
            if len(groups) == 1:
                self.moves._finish(groups[0][0], ids, keys)
            else:
                self.moves._finish(strings.PICKS_TITLES.format(n=len(groups)), ids, keys, many=True)
        elif already:
            self._say(strings.FIN_IMPORT_NOTHING)
        else:
            self._say(strings.FIN_IMPORT_IN_LIBRARY.format(name=os.path.basename(mine[0]))
                      if len(mine) == 1 else strings.FIN_IMPORT_IN_LIBRARY_N.format(n=f"{len(mine):,}"))

    def read_finished(self, folder):
        """FINISHED-VIDEOS: a picked folder that holds videos, read where it is as a source whose items land in Finished
        (`SourceLooks.add(placement=FINISHED_PLACEMENT)`: the root and its placement in one write, then its first look on
        the looks' worker; its waiting videos are filled in place by their tracks, hato and the audio, as any source's).
        What it found said in the bar once the look answers. Without the looks (a 2.x library), copied as text is.
        -> True when it was asked."""
        looks = getattr(self.win, "looks", None)
        if looks is None:
            return False
        from app.library_store import FINISHED_PLACEMENT
        name = os.path.basename(os.path.normpath(folder)) or folder
        p = qpress.begin(None, ("finished-folder", os.path.normpath(folder)), win=self.win)
        if p is None:
            return True                                  # its look asked already, still running: asked once
        relay = None
        try:
            relay = bridge.Relay(self.page)
            relay.said.connect(lambda answer: self._finished_read(name, answer, relay, p))
            asked = bool(looks.add(os.path.normpath(folder), relay.call, placement=FINISHED_PLACEMENT))
        except Exception:
            qpress.end(p, self.win, failed=True)
            if relay is not None:
                relay.deleteLater()
            raise
        if not asked:                                    # (the looks closing: the window is going)
            qpress.end(p, self.win, failed=True)
            relay.deleteLater()
            return asked
        self.reading[os.path.normpath(folder)] = looks
        self._show_importing(True)                       # *Stop adding* while its look runs
        if len(self.reading) > 1:                        # SUBS-ASK-2: taken, and said: its turn comes after
            self._say(strings.FIN_IMPORT_NEXT.format(name=name))
        elif looks.busy() if hasattr(looks, "busy") else False:
            self._say(strings.FIN_IMPORT_READING.format(name=name))
        return asked

    def _stop_reading(self):
        for folder, looks in self.reading.items():
            looks.stop_adding(folder)

    def _finished_read(self, name, answer, relay, p=None):
        """A finished folder's look answered: its line, in a toast with *Undo* when it added something (the read's
        `read_finished` change: everything it took in out again, the folder no longer read — E8). *Stop adding* pressed
        meanwhile: the read taken back whole at once, as the import's Stop does. Another library's answer (a language
        switch mid-look, E9) says nothing here: its folder is read in its own library."""
        relay.deleteLater()
        looks = self.reading.pop(os.path.normpath(answer.get("path") or ""), None)
        if looks is not None:
            looks.stop_adding(answer.get("path") or "", on=False)    # (a press after its look ended stops nothing)
        refused = answer.get("refused")
        if p is not None and p.live():
            qpress.end(p, self.win, failed=bool(refused))
        if not self.reading:
            stopping = qpress.presses_of(self.win).find(("finished-stop-read",))
            if stopping is not None and stopping.live():
                qpress.end(stopping, self.win)
            if self.import_job is None:
                self._show_importing(False)
        if answer.get("language") not in (None, self.language):
            return
        change, moves = answer.get("change"), self.moves
        if answer.get("stopped") and answer.get("taken_back"):
            self._say(strings.FIN_IMPORT_STOPPED)        # (taken back by its look: `SourceLooks._take_back`)
            return
        line = finished_read_line(name, answer)
        result = answer.get("result") or {}
        if change is None or moves is None or refused or answer.get("later") or \
                not (result.get("added") or result.get("paired")):     # (FINISHED-COPIES: its links' Undo too)
            self._say(line)
            return
        ticket = drag.Ticket(line)
        ticket.change = change
        ticket.told = lambda event: looks.hold_finds() if event == "undone" and looks is not None else None
        moves._toast(ticket)

    def _show_importing(self, on):
        b = self.page.importer
        b.setText(strings.FIN_IMPORT_STOP if on else strings.FIN_IMPORT)
        b.setToolTip(strings.FIN_IMPORT_STOP_TIP if on else strings.FIN_IMPORT_TIP)
        b.setAccessibleName(b.text())

    @staticmethod
    def _stop_key(job):
        """*Stop adding*'s press: the import's own (never the window's language, which a switch changes meanwhile)."""
        return ("finished-stop", id(job))

    def _imported(self, job):
        stopping = qpress.presses_of(self.win).find(self._stop_key(job))
        if stopping is not None and stopping.live():
            qpress.end(stopping, self.win)
        if job is self.import_job:
            self.import_job = None
            self._show_importing(bool(self.reading))     # (a folder's look still runs: *Stop adding* stays its)
        outcome = job.outcome
        if outcome in ("imported", "pending"):      # (pending: Stop pressed as the store saved it — the writer's)
            self._landing = job                     # its toast once the writer answers (`_land`)
            self._land_until = time.monotonic() + LAND_DEADLINE_S
            self._land()
            return
        self._settle(job.ticket)
        if outcome == "nothing":
            self._say(_cant_line(job) or strings.FIN_IMPORT_NOTHING)
        elif outcome == "cancelled":
            self._say(strings.FIN_IMPORT_STOPPED)
        elif outcome == "stopped":                  # T2: the writer stopped first — its journal lands it next start
            self._say(strings.FIN_IMPORT_LATER)
        else:
            writer = self.writer
            why = (job.job.message if job.job is not None else None) or \
                (writer.reason() if writer is not None else None) or outcome
            self._say(strings.FIN_IMPORT_FAILED.format(why=why))

    def _land(self):
        """The import handed to the writer, decided from the writer's own answer for it (L1 S6) — never from how long
        it took (a busy store, a slow journal): *Added N to Finished* with Undo once its change reaches the toast (N
        what the store added or moved in), *Nothing new to add* when it saved nothing (everything was in Finished
        already), the store's reason when it refused or failed; nothing when Ctrl+Z took it back as it landed."""
        job = self._landing
        if job is None:
            return
        ticket, got = job.ticket, job.writer.answer
        if got is None or (got.get("saved") and got.get("changed") and ticket.change is None):
            if (got is None and job.writer.stopped()) or time.monotonic() > self._land_until:
                self._landing = None                # T2: no answer will come (the writer stopped), or none in time:
                self._settle(ticket)                # a line, never a poll for ever
                self._say(strings.FIN_IMPORT_LATER)
                return
            self._land_timer.start()                # not answered yet, or its change on its way to the controller
            return
        self._landing = None
        self._settle(ticket)
        if not got.get("saved"):
            why = got.get("refused") or got.get("failed") or (self.writer.reason() if self.writer else None) or ""
            self._say(strings.FIN_IMPORT_FAILED.format(why=why))
            return
        if not got.get("changed"):
            self._say(_cant_line(job) or strings.FIN_IMPORT_NOTHING)    # (HELP-1213: what it couldn't take, named)
            return
        if ticket.taken_back or self.moves is None:
            return
        change = ticket.change
        n = len(getattr(change, "added", None) or ()) + len(getattr(change, "items", None) or ()) or len(job.paths)
        ticket.text = strings.FIN_IMPORTED_ONE.format(name=os.path.basename(job.paths[0])) \
            if n == 1 and len(job.paths) == 1 else strings.FIN_IMPORTED.format(n=f"{n:,}")
        self.moves._toast(ticket)
        cant = _cant_line(job)
        if cant:                                    # HELP-1213: what it couldn't take, in the bar beside the toast
            self._say(cant)

    def _say(self, text):
        moves = self.moves
        if moves is not None:
            moves.say(text)
        else:
            windows.say_in_bar(self.win, text)

    def _settle(self, ticket):
        moves = self.moves
        if moves is not None:
            moves._settle_ticket(ticket)            # out of the controller's waiting tickets (a no-op once saved)

    # --- Explorer's files: on the list (its drag API) and on the tab (a filter) ----------------------------------- #
    @staticmethod
    def _files(event):
        mime = event.mimeData()
        if mime is None or not mime.hasUrls():
            return []
        return [os.path.normpath(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and u.toLocalFile()]

    def files_wanted(self, event):
        return bool(self._files(event))                  # (SUBS-ASK-2: a folder being read: the next one waits its
        #                                                  turn on the looks' worker; an import running: said)

    def files_dropped(self, event):
        reading = len(self.reading)
        return self.import_paths(self._files(event)) is not None or len(self.reading) > reading   # (F6: read, taken)

    def eventFilter(self, obj, event):
        if obj is self.tab:
            et = event.type()
            if et in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
                if self.files_wanted(event):
                    event.acceptProposedAction()
                else:
                    event.ignore()
                return True
            if et == QEvent.Type.Drop:
                if self.files_dropped(event):
                    event.acceptProposedAction()
                else:
                    event.ignore()
                return True
        return False
