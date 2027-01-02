"""*Needs you* in the window (W3.2 Q5; the RUNBOOK's §1 *Needs you* row, §5 leans 4–6, §5a IK-2, IK-3, IK-8, N8–N10;
the window's spec A2 #69–70, G4–G7, 06 E8, E10, E11, P1.2-1).

- **The tab's stone** (`stone`, `paint_stone`): the cracked amber stone (ref-extract row 115, `rough3`; flat) with the
  number of unseen entries, drawn once per size × dpr; the shell's `TabButton` paints it in place of a badge. The tab
  is shown only while something waits; empty, it hides and the window goes back to Current (A2 #70).
- **The entries** are `app/services/needs.entries`' (S3), worked out on a worker (`NeedsYou.refresh`) from the reader's
  view, the bar's failures, Connect's record, the seen file, the offline roots and the store's rename questions —
  never on the window's thread; an answer equal to the last one repaints nothing (N9, S19), and a view whose rows
  hold the same things in another order (a move) works nothing out (C1).
- **The cards** (`NeedsCards`): one per entry in S3's order, a 3 px amber left edge, its words and its buttons. Each
  action name maps to one call (`NeedsYou.act`); a name with no callable (P4.1's *Mine the text only*, *Make their
  cards*; Connect's when Connect isn't installed; the writer's with no library) is hidden. Writes go through the
  window's writer (`moves.Writer`: `relink`, `its_new`, `link_video`, `remove`) by the drag controller's tickets, so a
  toast's Undo and Ctrl+Z take them back as they take back a move; Connect's (`actions.mine_anyway`,
  `hato.backfill`, `status.dismiss`) and the seen file's (*Keep its words*, *Leave them*) run on a worker.
- **Remove** asks first, naming the count (`confirm.ask`: Esc, Back, a click outside are No); an offline root never
  offers it and *Remove all* never counts its files (IK-8).
- **Setup's first cards** (SRC D1): *Make cards* turns Connect on if it's off — Settings › Anki's own switch on a
  worker (`settings_connect`: the watermarks, the save, hato's back-fill, the service's reload), the write told on the
  bridge — then logs the first 20 of Current as entering the mine line by your choice (`setup_wizard.first_cards`);
  *Not now* writes nothing but its answer. Either answer's line says where the switch lives.
- **Known from Anki's question** (laptop round 7 #43): *Mark them known* → `known_signal.accept_offer` on a worker (only
  the cards still suspended / marked), then the automation's `known_changed` (the bar's count, the journey asked
  again), as a known-words import ends; *Leave them* → `decline_offer`. Either is the answer: the card goes. Pressed, the
  button's arc turns at once, before the worker starts (round 8 row 45: `app/qt/press.py`). A sync's end refreshes the
  page (`synced`), so the question shows as soon as the first read made it.
- **The cards already green** (SWAP-GREEN b, PROVISIONAL words): *Swap them* → `review_loop.accept_offer` on a worker,
  then the automation's `sync_now` (the loop's one read swaps those still flagged: its toast, its Undo); *Leave them*
  → `decline_offer` (never asked again). Either is the answer: the card goes.
- **A source folder that is gone** (T6, Sonic 2026-10-24): the shell hands in the looks' gone rows (`gone_in`, those
  *Keep waiting* hid left out). *Find its new folder…*: the system's folder picker, opened where its episodes are read
  now if a look found them, then `SourceLooks.find_new_folder` on the looks' worker (MV-1's one rule: the folder read,
  the old folder's episodes joined there, never a second copy) — its arc turns until the answer; when an episode joined
  (`stop`), the old folder stops being read through the writer (`stop_reading`: the toast's Undo, Ctrl+Z), else the bar
  says why and the card stays. *Stop reading it*: the writer's `stop_reading` (one Undo; nothing on disk moves, every
  episode stays). Either's save, and its Undo, lists the folders again (`drag._sources_stopped`): the card goes, or comes
  back. *Keep waiting*: the shell's `keep_waiting_for` (the offline line's dismissal, kept in the seen file). B14: the
  looks let the folder go first, and read it again on the stop's Undo (`settings_sources.give_stop`, Settings' rule).
- **A folder's files, or the library's, mostly gone** (K3 / K1, Kura's cards): *Choose a folder…* matches each file at
  its place under the folder picked (`needs.match_tree`, a worker) and points them all back in ONE writer command
  (`relink_many`: one toast, one Undo; what the store couldn't take said in the bar). The library's card waits for
  every folder's look (`settled`: the shell's judged summary) and offers *Start fresh* — Settings' own sheet, then
  `SourceLooks.fresh` (the old library backed up in the trash, never deleted).
- **Anki closed, or AnkiConnect missing** (A3W-6; Mado-N, Sonic 2026-10-31 MA-1 / MA-2): the Anki line wears Mado-A's
  part (`addon_steps.AddonSteps`: *Copy code* + the three steps) where the one rule says AnkiConnect may be missing
  (`ankiconnect_addon.needs_addon`, the entry's `steps`), and its watch (`addon_steps.Watch`, on the shell's status
  poll while the card is on screen): once Anki answers it wakes Connect (`kick`), whose look takes the card away; an
  Anki opened or closed meanwhile reads the line again.
- **Opening the page** marks its entries seen (`needs.mark_all_seen`, on a worker): they stay listed and stop
  counting (P1.2-1).
"""
import collections
import os
import threading
import time

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QToolButton,
                             QVBoxLayout, QWidget)

from app import library_store, path_utils, settings_manager, theme
from app.qt import addon_steps, bridge, motion, strings, style, toast
from app.qt import press as qpress
from app.services import needs as service
from app.services import phase
from app.services.jobs import DONE
from app.services import settings_io
from app.services import view_rows
from app.services import window_idle

# --- the stone (ref-extract row 115: viewBox 24) ------------------------------------------------------------------- #
_OUTLINE = ((2.4, 10), (6.2, 3.4), (13, 1.4), (20.6, 5.2), (23, 13.2), (19.4, 20.6), (11, 23), (4, 19.6))
_TOP = ((6.2, 3.4), (13, 1.4), (20.6, 5.2), (14.6, 9), (8.2, 8.6))
_LEFT = ((2.4, 10), (8.2, 8.6), (14.6, 9), (12.4, 14), (5, 15.4))
_CRACK = ((13, 1.6), (11.6, 4.6), (13.4, 6.6))
_STONES = {}                                # (size, dpr) -> QPixmap: drawn once each
BOOKS_SHOWN = 20                            # a5-2 *Find its book…*: the library's books its menu lists, likeliest first
LINES_SHOWN = 12                            # a card's per-file lines shown (*and N more*: a 300-file show is no
#                                             1,000 widgets; the card's own answers still count every line — IK-L1-4)
FOLDER_LINES_SHOWN = 3                      # ... on a folder's or the library's card (K3 / K1): its own answers
#                                             stay in sight above them, and *and N more* says the rest
drawn = [0]                                 # stones drawn (tests)
BUILT_AT_ONCE = 30                          # alpha 4 B (Mattias: 3,000 cards opened in ~10 s, frozen): the cards built
#                                             as the page opens, and again each time it is scrolled near its end
SLICE_S = 0.004                             # ... those built a slice at a time, off idle time (one card a slice
#                                             at least: ~5 ms each under the style sheet, its layout ~20 ms more)
FIRST_FRAME = 2                             # the cards built in the press's own frame: the page is there at once, the
#                                             rest of the first ones follow on idle time
NEAR_END = 1.5                              # viewports from the end that ask for the next cards


def stone_size(factor):
    return round(theme.NEEDS_STONE_PX * factor)


def _poly(points):
    return QPolygonF([QPointF(x, y) for x, y in points])


def stone(size, dpr):
    """The stone without its number, `size` px square at `dpr` — drawn once per (size, dpr)."""
    key = (int(size), round(float(dpr), 3))
    pix = _STONES.get(key)
    if pix is not None:
        return pix
    k = theme.NEEDS_STONE
    pix = QPixmap(max(1, round(key[0] * key[1])), max(1, round(key[0] * key[1])))
    pix.setDevicePixelRatio(key[1])
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = key[0] / 24.0
    p.scale(s, s)
    p.setPen(QPen(style.qcolor(k["stroke"]), 1.0))
    p.setBrush(style.qcolor(k["fill"]))
    p.drawPolygon(_poly(_OUTLINE))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(style.qcolor(k["top"]))
    p.drawPolygon(_poly(_TOP))
    p.setOpacity(k["left-alpha"])
    p.setBrush(style.qcolor(k["left"]))
    p.drawPolygon(_poly(_LEFT))
    p.setOpacity(k["crack-alpha"])
    crack = QPainterPath(QPointF(*_CRACK[0]))
    for pt in _CRACK[1:]:
        crack.lineTo(QPointF(*pt))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(style.qcolor(k["crack"]), 0.8))
    p.drawPath(crack)
    p.end()
    _STONES[key] = pix
    drawn[0] += 1
    return pix


def paint_stone(p, x, line, size, number, font):
    """The stone at `x`, centred on the name's midline `line`, its number on it (warn, a dark shade 1 px under it:
    the reference's shadow, flat)."""
    from PyQt6.QtGui import QFontMetricsF
    dpr = p.device().devicePixelRatioF() if p.device() is not None else 1.0
    top = round((line - size / 2) * dpr) / dpr
    p.drawPixmap(QPointF(x, top), stone(size, dpr))
    text = str(number)
    p.setFont(font)
    fm = QFontMetricsF(font)
    tx = x + (size - fm.horizontalAdvance(text)) / 2
    ty = round((line + fm.capHeight() / 2) * dpr) / dpr
    p.setPen(style.qcolor(theme.NEEDS_STONE["number-shade"]))
    p.drawText(QPointF(tx, ty + 1), text)
    p.setPen(style.qcolor(style.colours()["warn"]))
    p.drawText(QPointF(tx, ty), text)


# --- the cards ----------------------------------------------------------------------------------------------------- #
class _Card(QWidget):
    """One entry's card: the stylesheet's `needscard` ground, a 3 px amber left edge painted over it."""

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        r = theme.RADII["r"]
        path.addRoundedRect(QRectF(self.rect()), r, r)
        p.setClipPath(path)
        p.fillRect(QRectF(0, 0, 3, self.height()), style.qcolor(style.colours()["warn"]))
        p.end()


class _Words(QLabel):
    """A card's words. Its height for a width is worked out once per width (alpha 4 B: under the app's style sheet a
    wrapping label measures its text again at every layout pass, and every pass asks every card — 3,000 cards made each
    pass ~0.6 ms a card, the page frozen while it grew); its words change through `setText` only."""

    def __init__(self, text, parent):
        super().__init__(text, parent)
        self._hfw = {}

    def heightForWidth(self, width):
        h = self._hfw.get(width)
        if h is None:
            if len(self._hfw) > 8:
                self._hfw.clear()
            h = self._hfw[width] = super().heightForWidth(width)
        return h

    def setText(self, text):
        self._hfw.clear()
        super().setText(text)

    def changeEvent(self, event):
        self._hfw.clear()                       # (a font or style change measures it again)
        super().changeEvent(event)


class _More(QToolButton):
    """A card's ⋯ (alpha 4 D2): the arrivals tray's ⋯ square, painted by the tray's own rule (`arrivals._paint_square`,
    one look for a ⋯ beside buttons)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        side = round(theme.size("icon-square", style.current()[1]))
        self.setFixedSize(side, side)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, _event):
        from app.qt.arrivals import _paint_square
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _paint_square(p, self.rect(), "more", self.underMouse() or self.isDown())
        p.end()


def _settings_folders(settings, language):
    """(A worker.) The imported video folders this PC lacks (`settings_io.missing_folders`); none when unreadable."""
    try:
        return settings_io.missing_folders(settings, language)
    except Exception as e:
        print(f"Needs you: the imported settings' folders weren't read: {e!r}")
        return []


def _small(parent, text, tip, glyph=False):
    """A card's button: small, its tip, reached by Tab, the hand over it (`glyph`: one glyph, `style.GlyphButton`)."""
    b = (style.GlyphButton if glyph else QPushButton)(text, parent)
    b.setProperty("size", "sm")
    b.setToolTip(tip)
    b.setAccessibleName(text)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def profile_words(label, tip, name):
    """ANKI-PROFILE: the button's words with the profile's name in them (a long one cut; an “&” is shown, never a
    mnemonic) -> (label, tip)."""
    return label.format(name=profile_short(name).replace("&", "&&")), tip.format(name=name)


def profile_short(name):
    return name if len(name) <= PROFILE_NAME else name[:PROFILE_NAME - 1].rstrip() + "…"


def profile_said(got):
    """`setup.use_profile`'s answer in words (*Needs you*'s press, Settings › Ahead's) -> (the line, [what this profile
    still needs before its cards are made])."""
    got = got or {}
    if not got.get("ok"):
        return got.get("say") or strings.PROFILE_NOT_USED, []
    name, decks, more = got["profile"], got.get("missing_decks") or [], []
    if decks:
        first = f"“{decks[0]}”"
        more.append(strings.PROFILE_NO_DECKS.format(decks=first if len(decks) == 1 else
                                                    strings.PROFILE_DECKS_MORE.format(first=first, n=len(decks) - 1)))
    if got.get("miner"):
        more.append((got["miner"].get("say") or "").rstrip("."))
    return strings.PROFILE_USED.format(name=name), more


def say_profile(win, got, say):
    """The answer said once, the same from both places (*Needs you*, Settings › Ahead): what the new profile still
    needs on a toast that stays, with *Anki known words* while a deck is missing; else `say`'s line in the bar."""
    said, more = profile_said(got)
    toasts = getattr(win, "toasts", None)
    if not more or toasts is None:
        return say(" · ".join([said] + more))
    from app.qt import anki_window
    toasts.show(" · ".join([said] + more), long=True, tip="\n".join([said] + more),
                buttons=[(strings.ANKI_DOOR, strings.ANKI_DOOR_TIP, lambda: anki_window.open_anki(win))]
                if got.get("missing_decks") else ())


def _label(text, name, parent, wrap=True):
    lab = _Words(text, parent)
    lab.setObjectName(name)
    lab.setTextFormat(Qt.TextFormat.PlainText)
    lab.setWordWrap(wrap)
    lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return lab


# round 8 row 45: the buttons whose press turns an arc (`app/qt/press.py`, `NeedsYou._press`) — a card's answers that
# take it away, one press per card (A-5: the other answer pressed meanwhile asks nothing), then its presses that leave
# it (a line's own answer, asking hato again, a folder, a program, the logs)
PROFILE_NAME = 24           # letters of an Anki profile's name a button shows (ANKI-PROFILE)
ANSWERS = ("mark_known", "leave_known", "keep_all", "leave_them", "mine_anyway", "check_again", "skip_words", "dismiss",
           "make_cards", "first_cards", "first_cards_on", "not_now", "not_now_on", "find_folder", "stop_reading",
           "keep_waiting", "start_fresh", "same_book", "not_book", "no_book", "add_shows", "leave_shows", "get_speech_model",
           "no_speech_model", "keep_together", "separate_them", "no_audiobook",
           "move_cards", "leave_cards",                                                  # Michi-DK
           "put_back_shelf", "leave_shelf",                                              # Kyou-SH
           "undo_tidy", "leave_tidy",                                                    # Kyou-SH2
           "swap_green", "leave_green",                                                  # SWAP-GREEN b
           "swap_spoilers", "leave_spoilers",                                            # SPOILER-SAFE D2
           "dw_all_known", "dw_all_ignore", "dw_all_bad", "dw_leave",  # Kyou-DW: the whole card (All parsing
           "dw_forget_all", "dw_keep_old",                             # mistakes only asks its follow-up: Kyou-DW 3)
           "dw_all_word_wrong", "dw_all_only_line",
           "undo_swap", "leave_swap", "leave_swap_wait",                                 # Kantan-SL
           "undo_swap_same", "leave_swap_same",                                          # FS-2
           "undo_swap_deleted",                                                          # FS-2 2
           "undo_swap_all", "leave_swap_all", "undo_swap_row",                           # RR-G2HMMV (2): a row's
           #                                     Undo is the card's answer too (A-5: never beside Undo all / Keep all)
           "swap_mend",                                                                  # SWAP-KEEP s4
           "more_cards", "keep_small",                                                   # ONB-4
           "voice_not_now",                                                              # VOICE-SETUP
           "sound_not_now",                                                              # AUDIO-FILL
           "auto_ok")                                                                    # AUTO-SAY
PRESSED = ANSWERS + ("voice_setup", "keep_words", "ask_hato", "choose_folder", "open_logs", "save_logs", "generate_again",
                     "pick_audiobook",
                     "open_anki", "find_book", "choose_video", "choose_file",      # a7: a picker's start looked for
                     "read_pages", "stop_pages",                                   # 06: a volume read by Anki Miner
                     "use_profile",                                                # ANKI-PROFILE: Anki, Anki Miner asked
                     "make_from_audio", "find_with_hato", "find_with_hato_zh",     # Michi-NS: each a long ask
                     "add_audio",                                                  # Kura-AB3 A2: a line-up asked
                     "add_sound",                                                  # AUDIO-FILL: Anki written
                     "change_video",                                               # Kantan-B5: a picker's start
                     "play_timing",                                                # NEEDS-PLAY: ▶'s press
                     "dw_known", "dw_ignore", "dw_bad", "dw_forget",    # Kyou-DW: a line's own answer (Parsing
                     "dw_word_wrong", "dw_only_line")                  # mistake only asks its follow-up: Kyou-DW 3)
# Kyou-DW: the cards whose line stands behind a ? beside the title (the Qt guide: no visible line under a title)
ABOUT_KINDS = frozenset((service.DELETED, service.OLD_DELETES, service.MORE_CARDS,      # (ONB-4's too,
                         service.VOICE_SETUP, service.AUTO_MOVED,                        # ... VOICE-SETUP's, AUTO-SAY's,
                         service.SWAP_MEND))                                             # ... SWAP-KEEP s4's)


class NeedsCards(QWidget):
    """The page's cards, in the entries' order; a card is rebuilt only when its own entry (or its find results, or its
    look running) changed (S19), and only while the page shows (C1: entries given while it is hidden are built when it
    shows, or when a card is asked for). `action(name, entry, line)`: a button pressed (`line` None for the card's own).

    Alpha 4 B: one long page, built as it is read — the first `BUILT_AT_ONCE` cards at once, the next ones each time
    the page is scrolled near its end (`scrolled`), a slice of `SLICE_S` at a time off idle time (`_grow`), never one
    long step; a card asked for (`card`, `reveal`) is built with those before it. The cards built are always the
    entries' first ones, each built once."""
    action = pyqtSignal(str, object, object)
    more = pyqtSignal(object, object)           # alpha 4 D2: a card's ⋯ pressed (entry, the ⋯)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("needscards")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(theme.SPACING["settings-card-gap"])
        self.cards = {}                         # key -> (signature, widget): the entries' first `len(order)`
        self.order = []
        self.builds = 0                         # cards built (tests: S19)
        self.epoch = 0                          # bumped when the callables change (`NeedsYou.rewire`): every card again
        self.shown = lambda name, entry, line=None: True
        self.adopt = lambda button, name, entry: None   # a button made again while its press is live: it shows it
        self.has_more = lambda entry: False     # alpha 4 D2: whether a card shows a ⋯ (`NeedsYou.more_entries`)
        self.addon = lambda card, box, entry: None  # Mado-N: the Anki line's *Copy code* + steps (`NeedsYou._addon`)
        self.running = lambda line_key: None    # 06: what a line's row says while its work runs (`NeedsYou.reading`)
        self.stoppable = lambda line_key: True  # ... and whether it still runs: its *Stop* is there
        self._owed = None                       # C1: the entries given while the page is hidden, built when it shows
        self._want = ()                         # alpha 4 B: every entry, in order (built or not)
        self._found, self._looking = {}, ()
        self.limit = BUILT_AT_ONCE              # ... how many of them are to be built
        self._growing = False                   # ... a slice is due on idle time
        self.box.addStretch(1)

    def show_entries(self, entries, found=None, looking=()):
        if not self.isVisible():
            self._owed = (entries, found, looking)
            return                              # C1: no card is made under the style sheet for a page nobody sees
        self._owed = None
        self._build(entries, found, looking)

    def showEvent(self, event):
        super().showEvent(event)
        self.flush(now=FIRST_FRAME)             # alpha 4 B: the page in the press's frame, its cards right after

    def flush(self, now=BUILT_AT_ONCE):
        """The cards the entries given while hidden owe, built now (the page shown, or a card asked for) — at most
        `now` of them at once, the rest on idle time."""
        owed, self._owed = self._owed, None
        if owed is not None:
            self._build(*owed, now=now)

    def _sig(self, e):
        # seen or not is the tab's count only (no card shows it): opening the page builds no card again (S19)
        return e._replace(unseen=False), self._found.get(e.key), e.key in self._looking, self.epoch

    def _build(self, entries, found, looking, now=BUILT_AT_ONCE):
        self._want, self._found, self._looking = tuple(entries), found or {}, looking
        keep, order, built = {}, [], self.builds
        for e in self._want[:self.limit]:       # alpha 4 B: the first ones; the rest as the page is scrolled
            sig = self._sig(e)
            old = self.cards.get(e.key)
            if old is not None and old[0] == sig:
                keep[e.key] = old
            else:
                if self.builds - built >= now:
                    break                       # (many to build: the rest in slices, `_grow` — a rewire, an open)
                if old is not None:
                    old[1].setParent(None)
                    old[1].deleteLater()
                keep[e.key] = (sig, self._card(e, self._found.get(e.key), e.key in self._looking))
                self.builds += 1
            order.append(e.key)
        for key, (_sig, w) in self.cards.items():
            if key not in keep:
                w.setParent(None)
                w.deleteLater()
        self.cards = keep
        if self.builds != built or order != self.order:
            for i, key in enumerate(order):     # a rebuilt card is a new widget: it takes its place in the layout even
                w = self.cards[key][1]          # when the order is the same (else it sits at 0,0 at 100x30, unlaid —
                if self.box.indexOf(w) != i:    # the laptop's "unviewable" page); a kept card in place isn't touched
                    self.box.removeWidget(w)
                    self.box.insertWidget(i, w)
            self.order = order
        for key in order:
            w = self.cards[key][1]
            if w.isHidden():
                w.show()
        if len(self.order) < min(self.limit, len(self._want)) and not self._growing:
            self._growing = True                # cut short above: the rest of what was built, in slices
            QTimer.singleShot(0, self._grow)
        elif len(self._want) > len(self.order):
            QTimer.singleShot(0, self.scrolled)     # (a page shorter than its view asks for the next ones by itself)

    def _area(self):
        area = self.parentWidget().parentWidget() if self.parentWidget() is not None else None
        return area if isinstance(area, QScrollArea) else None

    def scrolled(self, *_args):
        """Alpha 4 B: the page scrolled (or its length changed) — near its end with cards still to build, the next
        `BUILT_AT_ONCE` are built, a slice at a time on idle time."""
        if self._growing or len(self.order) >= len(self._want) or not self.isVisible():
            return
        area = self._area()
        if area is not None:
            bar = area.verticalScrollBar()
            if bar.maximum() - bar.value() > NEAR_END * area.viewport().height():
                return
        self.limit = max(self.limit, len(self.order) + BUILT_AT_ONCE)
        self._growing = True
        QTimer.singleShot(0, self._grow)

    def _grow(self, upto=None):
        """The next cards built in order, until `self.limit` (or `upto`, all at once: a card asked for) — on idle time,
        `SLICE_S` at a time."""
        from PyQt6 import sip
        if sip.isdeleted(self):
            return
        self._growing = False
        start = time.perf_counter()
        target = min(len(self._want), upto if upto is not None else self.limit)
        while len(self.order) < target:
            e = self._want[len(self.order)]
            w = self._card(e, self._found.get(e.key), e.key in self._looking)
            self.cards[e.key] = (self._sig(e), w)
            self.box.insertWidget(len(self.order), w)
            self.order.append(e.key)
            self.builds += 1
            w.show()
            if upto is None and time.perf_counter() - start > SLICE_S and len(self.order) < target:
                self._growing = True
                QTimer.singleShot(0, self._grow)
                return
        self.limit = max(self.limit, len(self.order))

    def settled(self):
        """Whether every card due is built (none waiting on idle time)."""
        return self._owed is None and not self._growing and len(self.order) >= min(self.limit, len(self._want))

    def card(self, key):
        self.flush()
        got = self.cards.get(key)
        if got is None:                         # alpha 4 B: not built yet — built now, with those before it
            at = next((i for i, e in enumerate(self._want) if e.key == key), None)
            if at is None:
                return None
            self._grow(upto=at + 1)
            got = self.cards.get(key)
        return got[1] if got is not None else None

    def reveal(self, key, wash=False):
        """Card `key` scrolled into view in the page's scroll area (built first if it was owed) — and, `wash`, washed
        once (a7: a phase circle's decision opened highlighted, `motion.wash`). -> the card, or None."""
        card = self.card(key)
        area = self._area()
        if card is not None and area is not None:
            area.ensureWidgetVisible(card, 0, round(theme.SPACING["settings-card-gap"]))
            if wash:
                motion.wash(card, theme.RADII["r"])
        return card

    def say_line(self, line_key):
        """06: line `line_key`'s row as its work stands: what runs in place of its own words, its *Stop* beside it."""
        for _sig, card in self.cards.values():
            if line_key in card.lines:
                self._say_line(card, line_key)

    def _say_line(self, card, line_key):
        label, text, stop, drop = card.lines[line_key]
        now = self.running(line_key)
        label.setText(text if now is None else now)
        stop.setVisible(now is not None and self.stoppable(line_key))
        drop.setVisible(now is None)                # its ✕: never while it is read

    def buttons(self, key=None):
        """The buttons (of one card, or of every card built) -> [QPushButton]."""
        self.flush()
        cards = [self.card(key)] if key is not None else [w for _s, w in self.cards.values()]
        return [b for c in cards if c is not None for b in c.findChildren(QPushButton)]

    def _button(self, parent, name, entry, line=None, label=None):
        text, tip = strings.NEEDS_ACTIONS[name]
        if name == "use_profile":               # ANKI-PROFILE: the profile open in Anki, named
            text, tip = profile_words(text, tip, entry.data["use_profile"])
        icon = strings.NEEDS_ICONS.get(name) if label is None else None
        b = _small(parent, icon[0] if icon else label or text, icon[1] if icon else tip, glyph=bool(icon))
        if icon:                                # NEEDS-PLAY (Sonic, 12-08): ⟳ · ▶ · ✕, its words its name
            b.setAccessibleName(text)
        b.setProperty("action", name)
        if name == "use_profile":
            b.setAccessibleName(strings.NEEDS_ACTIONS[name][0].format(name=entry.data["use_profile"]))
        if line is not None:
            b.setProperty("line", line.key)     # round 8 row 45: a line's own answer (its arc on that line's button)
        b.clicked.connect(lambda _c=False, n=name, e=entry, ln=line: self.action.emit(n, e, ln))
        if name in PRESSED:
            qpress.room(b)                      # round 8 row 45: its arc's room kept at rest, so nothing moves
        self.adopt(b, name, entry)
        return b

    def _card(self, e, results, looking):
        card = style.styled(_Card(self), "needscard")
        card.setProperty("kind", e.kind)
        card.setAccessibleName(e.title)
        card.lines = {}                             # 06: a line whose row says what runs -> (its label, its words, *Stop*, its ✕)
        f = theme.text_factor(style.current()[1])
        pad = [round(v * f) for v in toast.PAD]
        pad[0] += 3                                 # clear of the amber edge
        box = QVBoxLayout(card)
        box.setContentsMargins(*pad)
        box.setSpacing(round(6 * f))
        if e.kind in ABOUT_KINDS and e.say:         # Kyou-DW: its line behind a ? beside the title, never shown below
            from app.qt.tooltip import AboutMark, FitTitle
            head = QHBoxLayout()
            head.setSpacing(round(6 * f))
            title = FitTitle(e.title, card)
            title.setObjectName("needstitle")
            title.setTextFormat(Qt.TextFormat.PlainText)
            title.setWordWrap(True)
            title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
            head.addWidget(title, 1000)
            card.about = AboutMark(strings.HELP_MARK, card)
            card.about.set_about(strings.NEEDS_ABOUT_NAME.format(title=e.title), e.say)
            head.addWidget(card.about, 0, Qt.AlignmentFlag.AlignTop)
            head.addStretch(1)
            box.addLayout(head)
        else:
            title = _label(e.title, "needstitle", card)
            if e.kind == service.FAILURE and (e.data or {}).get("log"):
                title.setToolTip(strings.NEEDS_FAILURE_LOG_TIP.format(path=e.data["log"]))   # Kantan-B1: never the line
            box.addWidget(title)
            if e.say:
                box.addWidget(_label(e.say, "sheetline", card))
        self.addon(card, box, e)
        by_line = dict(zip((ln.key for ln in e.lines), results or ())) if results else {}
        shown = FOLDER_LINES_SHOWN if e.kind in (service.FILES_FOLDER, service.LIBRARY_GONE) else LINES_SHOWN
        if e.kind == service.DELETED:               # Kyou-DW 3: a follow-up line never pushes a card's line out
            shown += sum(1 for ln in e.lines if ln.key.startswith(service.DELETED_HOW))
        for ln in e.lines[:shown]:
            row = QHBoxLayout()
            row.setSpacing(round(8 * f))
            words = QVBoxLayout()
            words.setSpacing(0)
            said = _label(ln.text, "sheetline", card)
            words.addWidget(said)
            hit = by_line.get(ln.key)
            if hit is not None:
                why = _label(hit[2], "needswhy", card)
                why.setProperty("found", hit[1] is not None)
                words.addWidget(why)
            row.addLayout(words, 1)
            names = list(ln.actions)
            if e.kind == service.NO_VIDEO and hit is not None and hit[1] is None:
                names.append("remove_episode")       # G7: a line that found nothing can leave the library
            for name in names:
                if name == "choose_video" and hit is not None and hit[1] is not None:
                    continue                          # found: *Link these* takes it
                if name == "read_pages":              # 06: beside the press, which stays where it is
                    stop = self._button(card, "stop_pages", e, ln)
                    row.addWidget(stop)
                if self.shown(name, e, ln):
                    row.addWidget(self._button(card, name, e, ln))
                if name == "not_manga" and "read_pages" in names:    # vet: ok (a line's two names)
                    card.lines[ln.key] = said, ln.text, stop, row.itemAt(row.count() - 1).widget()
                    self._say_line(card, ln.key)
            box.addLayout(row)
        if len(e.lines) > shown:
            box.addWidget(_label(strings.NEEDS_MORE_LINES.format(n=f"{len(e.lines) - shown:,}"), "sheetline",
                                 card))
        acts = QHBoxLayout()
        acts.setSpacing(round(8 * f))
        labels = (e.data or {}).get("labels") or {}
        for name in e.actions:
            if not self.shown(name, e):
                continue
            label = labels.get(name)
            if name == "link_these":
                n = sum(1 for _l, path, _w in results or () if path is not None)
                if not n:
                    continue                          # nothing found yet: nothing to link
                label = strings.NEEDS_ACTIONS["link_these"][0].format(n=n)
            if name == "find_videos" and looking:
                label = strings.NEEDS_LOOKING
            b = self._button(card, name, e, None, label)
            if name in ("find_videos", "find_all") and looking:
                b.setEnabled(False)
            acts.addWidget(b)
        acts.addStretch(1)
        if self.has_more(e):                        # alpha 4 D2: *Not now* · *Stop asking*, tucked in its ⋯
            more = _More(card)
            more.setProperty("action", "more")
            more.setAccessibleName(strings.NEEDS_MORE_NAME.format(title=e.title))
            more.setToolTip(strings.NEEDS_MORE_TIP)
            more.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            more.clicked.connect(lambda _c=False, en=e, m=more: self.more.emit(en, m))
            card.more = more
            acts.addWidget(more)
        box.addLayout(acts)
        return card


def deleted_said(why, got, same_card=False):
    """Kyou-DW (PROVISIONAL): an answer's line — what it did, and what it skipped and why. FS-2 (decision 11): *Bad
    card* done while Swap gives the same card (`same_card`) says that a flag would have kept the reviews."""
    done, skipped = list(got.get("done") or ()), list(got.get("skipped") or ())
    words = list(dict.fromkeys(w for _n, w in done))
    if words:
        text = (strings.NEEDS_DELETED_DONE_ONE[why].format(word=words[0]) if len(words) == 1 else
                strings.NEEDS_DELETED_DONE[why].format(n=f"{len(words):,}"))
    elif got.get("error"):
        text = strings.NEEDS_DELETED_NOT.format(why=got["error"])
    else:
        text = strings.NEEDS_DELETED_NONE
    if skipped:
        text += (strings.NEEDS_DELETED_SKIPPED_ONE.format(word=skipped[0][1], why=skipped[0][2]) if len(skipped) == 1
                 else strings.NEEDS_DELETED_SKIPPED.format(n=f"{len(skipped):,}"))
    if got.get("unflagged"):
        text += strings.NEEDS_DELETED_UNFLAGGED
    if why == "bad" and words and same_card:
        text += strings.NEEDS_BAD_CARD_FLAG
    return text


def deleted_undone_said(out):
    """Kyou-DW (PROVISIONAL): an Undo's line."""
    out = out or {}
    if out.get("done"):
        return strings.NEEDS_DELETED_UNDONE
    skipped = list(out.get("skipped") or ())
    return strings.NEEDS_DELETED_NOT_UNDONE.format(why=skipped[0][2] if skipped else strings.NEEDS_DELETED_NONE)


# --- the page's controller ---------------------------------------------------------------------------------------- #
def audio_added(win, got, say, undo, lang, read_settings, failed=None):
    """The book's line-up line's answer (`actions.add_audio`): not lined up yet (`line_up`: its first part) → that
    part's *Mine now* through the window's own path (`MineActions.ask_items`: its row turns, its job lines the book up,
    seen and stoppable there); lined up already → Card sound's *Add sound* answer (`sound`: its toast and Undo,
    `sound_added`); else its plain words in the bar."""
    got = got or {}
    mine = getattr(getattr(win, "mine", None), "ask_items", None)
    if got.get("line_up") is not None and mine is not None:
        mine(got.get("say") or "", [got["line_up"]])
    elif got.get("sound"):
        sound_added(win, got, say, undo, lang, read_settings, failed)
    else:
        say(got.get("say") or strings.NEEDS_AUDIO_GONE)


LINING_MS = 15_000              # how often a line saying how a line-up goes looks at the feed's words (in memory)


def runner_unread_s():
    from app.connect import runner
    return runner.ADD_AUDIO_UNREAD_S


def sound_added(win, got, say, undo, lang, read_settings, failed=None, back=None):
    """AUDIO-FILL: *Add sound*'s answer (`card_sound.press`, from *Needs you* or Settings' *Card sound*) shown — a toast
    with its *Undo* (`undo`: `card_sound.press_undo`, on a worker) whenever something was written (a press stopped
    part-way too), else its plain words in the bar (`say`). `back`: the Undo's own two lines ({n}; {n}, {k}) — Settings'
    *Remove all AI audio* puts clips back rather than taking them off."""
    got = got or {}
    if not got.get("id"):
        say(got.get("say") or strings.NEEDS_SOUND_NONE)
        return
    n, m = int(got.get("real") or 0), int(got.get("not_cut") or 0)
    text = (got.get("say") or strings.NEEDS_SOUND_NONE) if not got.get("ok") else \
        strings.NEEDS_SOUND_SOME.format(n=n, m=m) if m else \
        strings.NEEDS_SOUND_ADDED_ONE if n == 1 else strings.NEEDS_SOUND_ADDED.format(n=n)

    words = back or (strings.NEEDS_SOUND_UNDONE, strings.NEEDS_SOUND_UNDONE_KEPT)

    def undone(answer):
        answer = answer or {}
        if answer.get("again"):                 # Anki didn't change a card (open in its editor): the same Undo again
            offer(answer["say"])
        elif not answer.get("ok"):
            say(answer.get("say") or strings.NEEDS_AUDIO_GONE)
        elif answer.get("kept"):
            say(words[1].format(n=answer["emptied"], k=answer["kept"]))
        else:
            say(words[0].format(n=answer["emptied"]))
    rid = got["id"]

    def offer(message):
        win.toasts.show(message, undo=lambda: bridge.run_in_worker(lambda: undo(lang, rid, read_settings() or {}),
                                                                   then=undone, failed=failed,
                                                                   tier=window_idle.T1))
    offer(text)


def _connect_callable(module, name):
    """Connect's call for an action, or None (Connect not installed: its button hidden)."""
    try:
        mod = __import__(f"app.connect.{module}", fromlist=[name])
        return getattr(mod, name, None)
    except Exception:
        return None


def _manga_offered(language, volumes, settings):
    """(A worker.) 06: `manga_pages.offered`; a failure is no card, never the gather's."""
    from app import manga_pages
    try:
        return manga_pages.offered(language, volumes, settings)
    except Exception as e:
        print(f"Needs you: the manga volumes with no text couldn't be read: {e!r}")
        return None


def _read_sound(counted, language):
    """(A worker.) AUDIO-FILL: Card sound's count, as Connect last kept it (`card_sound.counted`: one ledger row), or
    None (none kept, Connect absent, a read that failed)."""
    if counted is None:
        return None
    try:
        return counted(language)
    except Exception:
        return None


def _ai_waiting(handed, sound, language):
    """(A worker.) VOICE-SETUP's count: the one handed in (`ai_waiting_in`), else Card sound's own "ai" — only while
    the voice may be offered (`_voice_offered`)."""
    n = handed if handed else (sound or {}).get("ai")
    return n if n and _voice_offered(language) else None


def _voice_offered(language):
    """(A worker.) VOICE-SETUP: whether *Some cards need the AI voice* may show — the module here, a Japanese library,
    the voice not installed (`modules.irodori.installed`: a file look). The module absent or failing: never."""
    try:
        from modules import irodori
        return language in irodori.LANGUAGES and not irodori.installed()
    except Exception:
        return False


def _auto_move(language, data_dir):
    """(A worker.) AUTO-SAY: Automatic's last move as Generate recorded it (`library_store.read_auto_move`), or None —
    none, no store, a read that failed. `data_dir` None: the language's data folder."""
    try:
        return library_store.read_auto_move(language, data_dir or path_utils.get_data_path(language))
    except Exception:
        return None


def _auto_on(settings):
    """AUTO-SAY: Automatic is on — read as the analyzer reads it (`logic.selection.auto` is True)."""
    return ((settings.get("logic") or {}).get("selection") or {}).get("auto") is True


def _cap(settings, language):
    """(A worker.) AUTO-SAY: Connect's *Keep up to* for `language`, read as Connect reads it (`settings_values.cap_of`)."""
    try:
        from app.connect.settings_values import cap_of
        return cap_of(settings.get("connect_backlog_cap", 300), language)
    except Exception:                       # (a hand-edited Infinity: int() overflows) — the line without the number
        return None


def _voice_run():
    """NEEDS-FIX: the AI voice's setup run as it is now ({"phase", "step", "of", …}) while it installs or tests, else
    None (none running, the module absent or failing) — a dict's copy, no file read."""
    try:
        from modules.irodori import setup
        state = dict(setup.JOB.state)
        return state if state.get("phase") in (setup.INSTALLING, setup.TESTING) else None
    except Exception:
        return None


def _with_voice(entries, running):
    """`entries` with VOICE-SETUP's card as the voice's setup run is now (`running`: `_voice_run`'s) -> a tuple."""
    return tuple(service.voice_running(e, running) if e.kind == service.VOICE_SETUP else e for e in entries)


def _find_miner(settings):
    """(A worker.) Row 13: whether setup's *Make cards* can be offered — Anki Miner as the one look finds it
    (`services.tools_found`, B2-7)."""
    from app.services import tools_found
    return tools_found.make_cards_shown(tools_found.tools_found(settings).miner)


def _subs_ready(language, settings):
    """(A worker.) Michi-NS: can Anki Miner make subtitles from the audio now -> "ready" · "no_model" (its speech
    model isn't there: the window asks) · "no_miner" (none here that can) · "busy" (it can't be asked now)."""
    from app import no_subs
    from app.services.settings import thaw
    miner = no_subs.can_make(thaw(settings))
    if miner is None:
        return "no_miner"
    ready = no_subs.speech_ready(miner, language)
    return "ready" if ready else "no_model" if ready is False else "busy"


def _default_make(opener, registry, language, item_ids, settings, title, install, cancel):
    """(A worker.) Michi-NS: one show's subtitles made from the audio (`no_subs.make`) through a store handle of this
    worker's own (closed after), as ONE `transcribe` job in `registry` (its Cancel sets `cancel`; quitting cancels it)
    — `install` first Anki Miner's speech model (`no_subs.install_speech`). -> `make`'s counts, or {"model_failed":
    why}."""
    from app import no_subs
    from app.services.settings import thaw
    settings = thaw(settings)
    job = None
    if registry is not None:
        job = registry.record(no_subs.JOB_KIND, strings.NEEDS_SUBS_JOB.format(title=title),
                              cancel=lambda _job: cancel.set(), on_quit="cancel")
    got, ok = {}, False
    try:
        if install:
            if job is not None:
                job.progress(strings.NEEDS_SUBS_JOB_MODEL)
            miner = no_subs.can_make(settings)
            why = no_subs.install_speech(miner, language, cancel=cancel.is_set) if miner else None
            if why == no_subs.STOPPED:
                return got                          # its Cancel: the bar says *Stopped* (its setup goes on alone)
            if why:
                got = {"model_failed": why}
                return got
        if opener is None or getattr(opener, "mode", None) != "store" or not hasattr(opener, "handle"):
            return got
        store = opener.handle()
        if store is None:
            return got

        def progress(n, total, pct):
            if job is not None:
                job.progress(strings.NEEDS_SUBS_JOB_STEP.format(title=title, n=min(n + 1, total), total=total),
                             pct, 100)
        try:
            got = no_subs.make(store, language, item_ids, settings, stop=cancel.is_set, on_progress=progress)
        finally:
            close = getattr(opener, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:
                    pass
        ok = bool(got.get("made")) or not any(got.get(k) for k in ("failed", "no_miner", "no_model"))
        return got
    finally:
        if job is not None:
            job.finish(ok=ok or cancel.is_set(), cancelled=cancel.is_set(),
                       message=None if ok else strings.NEEDS_SUBS_FAILED)


def _pages_pressed(language, settings):
    """(A worker.) 06: what a press on *Read its pages* meets (`manga_pages.pressed`)."""
    from app import manga_pages
    from app.services.settings import thaw
    return manga_pages.pressed(language, thaw(settings))


def _default_read_pages(registry, language, volume, settings, title, yes, cancel, on_row=lambda _what, _pct: None):
    """(A worker.) 06: one volume's pages read (`manga_pages.read`) as ONE `read-pages` job in `registry` — *Reading
    its pages*, its percent, its Cancel (quitting cancels it) — with the download the learner said `yes` to (`read`'s)
    first. `on_row(what runs, its percent or None)`: the same for its volume's row. -> `read`'s answer."""
    from app import manga_pages
    from app.services.settings import thaw
    settings, job, got = thaw(settings), None, {}
    label = strings.NEEDS_PAGES_JOB.format(title=title)
    if registry is not None:
        job = registry.record(manga_pages.JOB_KIND, label, cancel=lambda _job: cancel.set(), on_quit="cancel")

    def step(words, row):
        def said(pct):
            if job is not None:
                job.progress(words, *(() if pct is None else (pct, 100)))
            on_row(row, pct)
        return said
    reads = step(label, strings.NEEDS_PAGES_ROW_READ)
    try:
        reads(None)
        got = manga_pages.read(language, volume, settings, stop=cancel.is_set, on_progress=reads, yes=yes,
                               on_install=step(strings.NEEDS_PAGES_JOB_INSTALL, strings.NEEDS_PAGES_ROW_INSTALL),
                               on_copy=step(strings.NEEDS_PAGES_JOB_COPY.format(title=title),
                                            strings.NEEDS_PAGES_ROW_COPY))
        return got
    finally:
        if job is not None:
            ok = bool(got.get("done") or got.get("has_text"))
            why = got.get("failed") or got.get("not_installed")
            job.finish(ok=ok or cancel.is_set(), cancelled=cancel.is_set() and not ok, message=why)


def _default_asks(opener):
    """9a's questions through a store handle of this worker's own (closed after: a pool thread keeps none)."""
    if opener is None or getattr(opener, "mode", None) != "store" or not hasattr(opener, "handle"):
        return ()
    try:
        store = opener.handle()
        if store is None or not hasattr(store, "rename_asks"):
            return ()
        return service.asks_of(store)
    except Exception:
        return ()
    finally:
        close = getattr(opener, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass


def _default_found(opener, connect, view):
    """SUBS-ASK-2, what a folder's look settled that neither Connect's record nor the view says yet -> (the record less
    the waits whose video it found: `service.less_found`; the gone files that are back: `service.back_here`), through a
    store handle of this worker's own; as they are when it can't be asked."""
    gone = view.mode == "store" and any(e.missing for r in view.rows for e in r.episodes)
    if not (gone or service.video_waits(connect)) or opener is None or not hasattr(opener, "handle"):
        return connect, frozenset()
    try:
        store = opener.handle()
        return (connect, frozenset()) if store is None else (
            service.less_found(connect, store), service.back_here(view, store))
    except Exception:
        return connect, frozenset()
    finally:
        close = getattr(opener, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass


def _default_books(opener, item_id):
    """a5-2 *Find its book…*: the library's books, likeliest first for `item_id`'s audiobook (`Store.library_books`),
    through a store handle of this worker's own (closed after)."""
    if opener is None or getattr(opener, "mode", None) != "store" or not hasattr(opener, "handle"):
        return []
    try:
        store = opener.handle()
        if store is None or not hasattr(store, "library_books"):
            return []
        return store.library_books(item_id)
    finally:
        close = getattr(opener, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass


def _default_read(opener, name, *args):
    """Kura-AB5: `Store.<name>(*args)` through a store handle of this worker's own (closed after), or None."""
    if opener is None or getattr(opener, "mode", None) != "store" or not hasattr(opener, "handle"):
        return None
    try:
        store = opener.handle()
        if store is None or not hasattr(store, name):
            return None
        return getattr(store, name)(*args)
    finally:
        close = getattr(opener, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass


def _default_audiobooks(opener, item_id):
    """Kura-AB2 *Pick its audiobook…*: the book part `item_id`'s book and the library's audiobooks with no book,
    likeliest first (`Store.book_audiobooks`), through a store handle of this worker's own (closed after)."""
    if opener is None or getattr(opener, "mode", None) != "store" or not hasattr(opener, "handle"):
        return None
    try:
        store = opener.handle()
        if store is None or not hasattr(store, "book_audiobooks"):
            return None
        return store.book_audiobooks(item_id)
    finally:
        close = getattr(opener, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass


def _held_book(books, path):
    """(A worker.) *An EPUB on your computer…*: the library's book that IS this file — its path, else its bytes (sha256)
    — or None."""
    from app.library_store import path_key, sha256_of
    want = path_key(os.path.abspath(path))
    for b in books or ():
        if path_key(os.path.abspath(b["epub"])) == want:
            return b
    try:
        sha = sha256_of(path)
    except OSError:
        return None
    return next((b for b in books or () if b.get("sha256") == sha), None)


def match_folder(folder, lines):
    """*Choose a folder…* (a worker): each gone line's file in `folder` by its own name, else the one file there with
    its extension and its episode number -> [(line, path)]."""
    try:
        with os.scandir(folder) as found:
            names = sorted(e.name for e in found if e.is_file())
    except OSError:
        return []
    folded = {n.casefold(): n for n in names}
    out = []
    for ln in lines:
        base = (ln.rel_path or "").replace("\\", "/").rsplit("/", 1)[-1]
        hit = folded.get(base.casefold())
        if hit is None and ln.number is not None:
            ext = os.path.splitext(base)[1].casefold()
            same = [n for n in names if os.path.splitext(n)[1].casefold() == ext
                    and view_rows.episode_number(n) == ln.number]
            hit = same[0] if len(same) == 1 else None
        if hit is not None:
            out.append((ln, os.path.join(folder, hit)))
    return out


def _matched_inside(folder, base, lines, tree, data):
    """(A worker.) *Choose a folder…*'s match — `needs.match_tree` for a folder's or the library's card, `match_folder`
    for a show's — split by the library folder (`data`): (the pairs inside it, how many matched outside it). The store
    points an item only at a file in the library folder (`library_store.library_rel`): one outside is never handed to
    the writer (A4B-4)."""
    from app import library_store
    pairs = service.match_tree(folder, base, lines) if tree else match_folder(folder, lines)
    inside = [(ln, path) for ln, path in pairs if library_store.library_rel(data, path) is not None]
    return inside, len(pairs) - len(inside)

def _find_none(answer):
    """Is *Find its new folder…*'s refusal T6 option 2's (a folder holding none of the gone folder's files, never read:
    `source_looks.FIND_NONE`)? It is said as the looks wrote it, never wrapped in *can't be read*. The looks' flag
    (`none`) when they give one; until then the refusal's shape — FIND_NONE's words around whatever folder the looks
    wrote (their spelling of the path may differ from the picker's: A4B-9), never the sentence formatted here."""
    if answer.get("none") is not None:
        return bool(answer["none"]) and bool(answer.get("refused"))
    from app.services import source_looks
    refused = answer.get("refused")
    head, _folder, tail = source_looks.FIND_NONE.partition("{folder}")
    return isinstance(refused, str) and len(refused) > len(head) + len(tail) and refused.startswith(head) and \
        refused.endswith(tail)

def audiobook_line(ab):
    """*Pick its audiobook…*'s line for one audiobook: its title and files — and, one now with another book of this
    title (Kura-AB4, #419's diagnosis), *· now with 「…」*: picking it takes it from that book."""
    line = strings.NEEDS_AUDIOBOOK_LINE.format(title=ab["title"], n=ab["n"])
    return line + strings.NEEDS_AUDIOBOOK_ELSEWHERE.format(book=ab["elsewhere"]) if ab.get("elsewhere") else line


def taken(ab):
    """The pick's own argument for that line: `replace` only for one with another book (older callers keep their
    shape)."""
    return {"replace": True} if ab.get("elsewhere") else {}


def _tidy_undo(read_settings, language, tidy_id):
    """A tidy's Undo (*Needs you*'s card, a toast's): `tidy.act_undo`, its refusal as `{"why": …}` (a worker's), `again`
    where a second try can work (Anki closed or in use, as `swap.act_undo` says it)."""
    from app.cli.contract import CliError
    from app.connect import tidy
    try:
        return tidy.act_undo(read_settings() or {}, language, tidy_id)
    except CliError as e:
        return {"why": e.message, "again": e.code in ("anki-busy", "anki-closed", "busy")}


def _swaps_undo(read_settings, language, ids):
    """RR-G2HMMV (2): *Undo all* — each swap undone its own way, one after another (`swap.act_undo` each; one that can't
    be undone is said, the rest still go; an error — a disk's, the ledger's — stops the rest). -> (undone, why, error,
    {id: why} of those a second try can undo)."""
    from app.connect import swap
    settings, undone, why, error, left = read_settings() or {}, 0, None, None, {}
    for k, i in enumerate(ids):
        try:
            got = swap.act_undo(settings, language, i) or {}
        except Exception as e:      # (the rest would say the same)
            error = e
            left.update(dict.fromkeys(ids[k:], str(e)))
            break
        undone += not got.get("why")
        if got.get("again"):
            left[i] = got["why"]
        else:
            why = why or got.get("why")
    return undone, why, error, left


def _swaps_said(got, total):
    undone, why, error, left = got
    why = next(iter(left.values()), None) or why        # (the one the Undo beside it is for)
    if error is not None:
        from app.qt import applog
        applog.log("needs", f"{type(error).__name__}: {error}")
        why = why or str(error)
    return (strings.NEEDS_SWAPS_PART_UNDONE.format(n=undone, total=total, why=why) if undone < total else
            strings.NEEDS_SWAPS_UNDONE.format(n=total))


def tidy_back_said(got):
    """A tidy's Undo, said (*Needs you*'s *Undo* and Settings' *Put back…* alike): how many came back and how many were
    left out (Kyou-SH3 F5: their words have cards again), or why none did."""
    got = got or {}
    if got.get("why") or got.get("say"):
        return strings.NEEDS_TIDY_NOT_BACK.format(why=got.get("why") or got.get("say"))
    n = int(got.get("back") or 0)
    said = strings.NEEDS_TIDY_BACK_ONE if n == 1 else strings.NEEDS_TIDY_BACK.format(n=n)
    k = len(got.get("skipped") or ())
    if k:
        said += (strings.NEEDS_TIDY_SKIPPED_ONE if k == 1 else strings.NEEDS_TIDY_SKIPPED.format(k=k))
    return said


class NeedsYou(QObject):
    """The page's entries and their actions, for one window (`win`: the shell)."""
    changed = pyqtSignal()                       # new entries painted (the tab's count follows)

    def __init__(self, win, page, language):
        super().__init__(win)
        self.win = win
        self.page = page
        self.language = language
        switched = getattr(win, "library_switched", None)
        if switched is not None:                 # fix2: the library shown — it kept the one it opened with, so after a
            switched.connect(self._switched)     # switch its cards came from the language left's folder and seen file
        self.entries = ()
        self._toasted = set()                    # C5 / UXC 1 / UXC 7: the news keys toasted (`_news`), once each
        self._undo_up = None                     # UNDO-AGAIN: the words of the swap's (or mend's) toast shown last ...
        self._undoing = 0                        # ... how many swaps' Undos are at work, a toast's or a card's
        self._undo_asked = set()                 # UNDO-FROM-CARD: the swaps whose Undo was pressed on their card
        self._news_next = QTimer(self)           # the news that waited for that toast: looked at again once it is gone
        self._news_next.setSingleShot(True)
        self._news_next.timeout.connect(self.refresh)
        self.revealed = None                     # a7: the card a phase circle's press opened, washed (`reveal_first`)
        self.found = {}                          # entry key -> find_videos' results
        self.looking = set()
        self.failures = ()
        self.view = None
        self.data_dir = None                     # None: the language's data folder (looked up on the worker)
        self.connect_line = None
        self._fed = None                         # NEEDS-LATE: the feed's look the page last read (`feed_in`)
        self.backlog = None                      # ONB-4: the bar's *Anki · N waiting* (the status service's count)
        self.more_open = False                   # ... and whether its card may show (offered, unanswered: the gather's)
        self.ai_waiting = None                   # VOICE-SETUP: Card sound's count of cards waiting for the AI voice
        self._ai_gathered = None                 # ... and the count the last gather was given (what the page shows)
        self._auto_at = None                     # AUTO-SAY: the Automatic move the last gather read (its time; None)
        self._miner = None                       # Michi-U: the Anki Miner the last gather knew of (the feed's `miner`)
        self.gathers = 0                         # entries worked out (tests: N9)
        self.gone_folders = None                 # T6: the looks' gone rows (None: no look has said yet)
        self.manga = ()                          # 06: the looks' manga volumes with no text ({"path", "pages", "root", …})
        self._waited = False                     # SUBS-ASK-2: the last gather held what a folder's look may settle
        self._gone_judged = False                # ... and whether every folder was looked at (else no key is pruned)
        self._stopping = set()                   # T6: the gone folders whose *Stop reading it* was given (one each)
        self._asked = 0
        self._running = False
        self._gathering = None                   # the view the gather under way reads
        self._again = False
        self._lined = ()                         # `_lining`'s last words, looked at while a line here lines a book up
        self._line_timer = QTimer(self)
        self._line_timer.timeout.connect(self.lining_moved)
        self._hidden_now = {}                    # alpha 4 D2: key -> the day *Not now* hid it (None: *Stop asking*) —
        #                                          off the page at the press, before its write lands
        self._landed = {}                        # A4A-11: key -> the first gather that reads its write (from it on
        #                                          the seen file alone says whether it is hidden)
        self._seen_jobs = collections.deque()    # A4A-8: the page's seen-file writes, one after another as pressed
        self._dw_asking = set()                  # Kyou-DW 3: the deleted cards whose Parsing mistake asks its follow-up
        #                                          (note ids; a card's own key: the whole card), kept while
        #                                          the window is open: no time-out, never answered for the learner
        self.last_menu = None
        reader = getattr(win.services, "library", None)
        opener = getattr(reader, "opener", None)
        # what the entries are read from, each on a worker (tests replace them)
        self.read_connect = service.read_connect
        self.read_asks = lambda: _default_asks(opener)
        self.read_found = lambda connect, view: _default_found(opener, connect, view)
        self.read_books = lambda item_id: _default_books(opener, item_id)      # a5-2 (Hon)
        self.read_audiobooks = lambda item_id: _default_audiobooks(opener, item_id)   # Kura-AB2
        # Kura-AB5: a book's every part (a list row's whole-book Remove) and the book a new version may replace (New
        # arrivals' *Replace 「…」*), each on a worker
        self.read_book = lambda item_id: _default_read(opener, "book_items", item_id)
        self.read_new_version = lambda item_id: _default_read(opener, "new_version_of", item_id)
        # Michi-NS: *Make them from the audio*'s two steps, each on a worker (tests replace them)
        self.subs_ready = _subs_ready
        self.make_subs = lambda *args: _default_make(opener, *args)
        self.pages_pressed, self.read_pages = _pages_pressed, _default_read_pages   # 06 (tests replace them)
        self.open_extract = None                 # a5-2: + Add's EPUB door for a book from disk (tests replace it)
        self.find_offline = service.find_offline
        self.read_settings = win.services.settings.get
        # the pickers (the system's own dialogs; tests replace them)
        self.pick_file = lambda title, folder: QFileDialog.getOpenFileName(self.win, title, folder)[0]
        self.pick_folder = lambda title, folder: QFileDialog.getExistingDirectory(self.win, title, folder)
        self.pick_save = lambda title, name: QFileDialog.getSaveFileName(self.win, title, name, "Zip (*.zip)")[0]
        # P4.1's hook (`make_cards(entry)`): hidden until set
        self.hooks = {}
        # D1's *Make cards* (each on a worker; tests replace them): Settings › Anki's switch, then the store's log
        self.switch_on = _settings_switch_on
        self.first_cards = _first_cards
        self.first_run_aside = _first_run_aside        # Kantan-B2b: *Not now* sets the log's queued jobs aside
        self.find_miner = _find_miner                   # row 13: Anki Miner looked for in the gather (a worker)
        self.accept_known, self.decline_known = _accept_known, _decline_known     # #43 (each on a worker)
        self.accept_green, self.decline_green = _accept_green, _decline_green     # SWAP-GREEN b (each on a worker)
        self.mend, self.mend_back, self.mend_answer = _mend, _mend_back, _mend_answer     # SWAP-KEEP s4 (workers)
        self.accept_spoilers, self.decline_spoilers = _accept_spoilers, _decline_spoilers    # SPOILER-SAFE D2
        self.connect_calls = {"mine_anyway": _connect_callable("actions", "mine_anyway"),
                              "check_again": _connect_callable("actions", "check_again"),     # Kantan-B2 (B4)
                              "ask_hato": _connect_callable("hato", "backfill"),
                              "dismiss": _connect_callable("status", "dismiss"),
                              "save_logs": _connect_callable("status", "save_logs"),
                              "kick": _connect_callable("kick", "kick"),
                              "open_anki": _connect_callable("open_anki", "for_you"),     # A3W-6
                              "use_profile": _connect_callable("setup", "use_profile"),   # ANKI-PROFILE
                              "speech_model": _connect_callable("actions", "speech_model"),   # Michi-AB Stage B
                              "book_audiobook": _connect_callable("actions", "book_audiobook"),     # Kura-AB2
                              "skip_words": _connect_callable("actions", "skip_refused"),     # Michi-RM3
                              "swap_again": _connect_callable("swap", "send_again"),          # NEEDS-TRUE
                              "add_audio": _connect_callable("actions", "add_audio"),               # Kura-AB3 A2
                              "add_sound": _connect_callable("card_sound", "press"),               # AUDIO-FILL
                              "add_sound_undo": _connect_callable("card_sound", "press_undo"),
                              "sound_count": _connect_callable("card_sound", "counted")}
        self.cards = page.cards
        self.cards.shown = self.available
        self.cards.has_more = service.later_offered
        self.cards.addon = self._addon
        # 06: a line's key -> {"says", "cancel", "stop", "read"}: its volume is read now; "read", once it was: the
        # gather that leaves its line out (`_asked`) — the row says so until then, never *No text yet* again
        self.reading = {}
        self.cards.running = lambda key: (self.reading.get(key) or {}).get("says")
        self.cards.stoppable = lambda key: (self.reading.get(key) or {}).get("read") is None
        self.cards.more.connect(self.more_menu)
        self.cards.adopt = lambda b, name, entry: qpress.adopt(b, self._press_key(name, entry, b.property("line")),
                                                               win=self.win)
        self.cards.action.connect(self.act)
        heard = getattr(win, "bridge", None)
        if heard is not None and hasattr(heard, "settings_written"):
            heard.settings_written.connect(self._settings_written)
        self._day = QTimer(self)                 # alpha 4 D2: *Not now*'s cards come back the next day
        self._day.setSingleShot(True)
        self._day.timeout.connect(self._new_day)
        self._arm_day()
        self._watch_voice()

    def _watch_voice(self):
        """NEEDS-FIX: the AI voice's setup run heard (the private module's one run, `setup.JOB`, when it is here) — each
        step repaints *Some cards need the AI voice* alone (one card, no gather); its end gathers again (installed: the
        card goes; failed or stopped: *Set it up* again)."""
        try:
            from modules.irodori import setup
        except Exception:
            return
        relay = bridge.Relay(self)
        relay.said.connect(self._voice_heard)
        setup.JOB.watch(relay.call)
        self.destroyed.connect(lambda *_a, job=setup.JOB, call=relay.call: job.unwatch(call))

    def _voice_heard(self, _state):
        if not self._alive():
            return
        running = _voice_run()                      # (the run as it is now: a relayed step may be behind it)
        if running is None:                         # the run's end — installed, failed, stopped — gathers again
            if any(e.kind == service.VOICE_SETUP for e in self.entries):
                self.refresh()
            return
        entries = _with_voice(self.entries, running)
        if entries != self.entries:
            self.entries = entries
            self._paint()

    def _arm_day(self):
        now = time.localtime()
        left = 86400 - (now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec)
        self._day.start((left + 2) * 1000)

    def _new_day(self):
        """Midnight: what *Not now* hid yesterday is asked again (the next gather finds it, if it still needs you)."""
        today = service._today()
        self._hidden_now = {k: d for k, d in self._hidden_now.items() if d is None or d >= today}
        self._arm_day()
        if self._alive():
            self.refresh()

    # --- what comes in ------------------------------------------------------------------------------------------- #
    def _settings_written(self, keys):
        """Connect's switch written (setup's page 5, Settings › Anki): D1's line asks again in its words. Connect's video
        folders written (a6: an imported folder found or taken out): its card goes."""
        if {"connect_enabled", settings_io.FOLDERS} & set(keys or ()) and self._alive():
            self.refresh()
        elif "logic.selection.auto" in set(keys or ()) and self._alive():
            self.refresh()                       # AUTO-SAY: Automatic switched (a rare press): its move's card follows

    def generated(self):
        """AUTO-SAY: a Generate ended (the shell's own rule, `_show_generate`) — Automatic may have moved the level. One
        look at the move it recorded (`library_store.read_auto_move`, one `mode=ro` row, on a worker); the page is
        gathered again only when that move isn't the one the last gather read."""
        if not self._alive():
            return
        lang, data_dir, read_settings = self.language, self.data_dir, self.read_settings

        def look():
            return (_auto_move(lang, data_dir) or {}).get("at") if _auto_on(read_settings() or {}) else None

        def then(at):
            if at != self._auto_at and self._alive():
                self.refresh()
        bridge.run_in_worker(look, then=then, failed=lambda _info: None)    # (a failed look: the next gather says it)

    def _switched(self):
        """The shell showed another language's library (`library_switched`): its cards are that library's from here."""
        self.language = getattr(self.win, "language", None) or self.language
        self.backlog = None                      # ONB-4: the left language's count; the bar's next tick says this one's
        self.ai_waiting = None                   # VOICE-SETUP: the same (Card sound counts this library's again)
        self.manga = ()                          # 06: the same (this library's looks name its volumes)

    def view_in(self, view):
        old, self.view = self.view, view
        if view is None:
            return
        miner, self._miner = self._miner, self._miner_now()
        if old is not None and old.mode == view.mode and old.loading == view.loading and miner == self._miner and \
                getattr(old, "mine_line", None) == getattr(view, "mine_line", None):    # (ONB-4: a line moved)
            beside = _waits_moved(old, view)         # SUBS-ASK: the no-subtitles card reads the other tabs' rows too
            if not beside and _same(old.rows, view.rows):
                return                               # another tab's change: these entries can't have moved
            if not beside and not self._running and _reads_same(old.rows, view.rows) and self._in_order(view.rows):
                return                               # C1: a reorder (a move's four views) — nothing they read moved
            now = self._gathering                    # COUNT-PAGES: a press's own view, then the store's: the gather
            if not beside and self._running and [r.key for r in now.rows] == [r.key for r in view.rows] and \
                    _reads_same(now.rows, view.rows):    # under way already reads these very rows, in this order
                return
        self.refresh()

    def _in_order(self, rows):
        """Whether the cards that follow Current's order (a show's *file gone*, *no video*) stand in `rows`' order."""
        shown = list(dict.fromkeys((e.data or {}).get("group") for e in self.entries
                                   if e.kind in (service.GONE, service.NO_VIDEO)))
        if len(shown) < 2:
            return True
        wanted = set(shown)
        return [g for g in dict.fromkeys(service._group(r) for r in rows) if g in wanted] == shown

    def failures_in(self, failures):
        failures = tuple(failures or ())
        if failures == self.failures:
            return                                   # an empty tick: nothing to work out, nothing repainted (N9)
        self.failures = failures
        self.refresh()

    def connect_in(self, line):
        """Connect's line moved — or its episodes waiting on Anki for you did (A3W-6's line: the first job's reason, the
        line's words, can stay put while Anki closes or opens; review A-2) — or what it asks did (NEEDS-LATE): read from
        the feed's last look, in memory."""
        self._fed = self._feed()
        key = (line, self._anki_waiting(), self._lining(), getattr(self._fed, "asks", None))
        if key == self.connect_line:
            return
        self.connect_line = key
        self.refresh()

    def feed_in(self):
        """NEEDS-LATE: the shell's half-second beat. The status line's words can stand still while Connect asks something
        new (its line says nothing of it: *Up to date*), and only a line that moves calls `connect_in`; so another look of
        the feed's (it is the same object while nothing Connect keeps moved: S19) is taken in here. In memory."""
        if self.connect_line is not None and self._feed() is not self._fed:
            self.connect_in(self.connect_line[0])

    def _feed(self):
        """Connect's feed as its last look found it (`Provider.latest`: no read), or None."""
        try:
            from app.qt.shell import connect_feed
            return connect_feed(self.language, self.win.services.settings).latest()
        except Exception:
            return None

    def backlog_in(self, n):
        """ONB-4: the bar's *Anki · N waiting* (the status service's count, kept by its file's stamp: nothing read
        here) — gathered again only when it crosses *Ready for more?*'s MORE_AT, or comes or goes, and only while
        that card may show (`more_open`: offered and unanswered, as the last gather read them), never at every count."""
        was, self.backlog = self.backlog, n if isinstance(n, int) else None
        if self.more_open and _low(was) != _low(self.backlog):
            self.refresh()

    def ai_waiting_in(self, n):
        """VOICE-SETUP: Card sound's count of this library's cards that wait for the AI voice (no real sound to cut
        from: `sound_source.tally`'s "ai", AUDIO-FILL's gather) — gathered again only when it comes, goes or changes,
        judged against the count the page was last gathered with (a library switch forgets the count, not the card)."""
        self.ai_waiting = n if isinstance(n, int) else None
        was = self._ai_gathered
        if bool(was) != bool(self.ai_waiting) or (was != self.ai_waiting and self.ai_waiting):
            self.refresh()

    def _miner_now(self):
        """Michi-U: the Anki Miner Connect's feed last saw (`feed.Feed.miner`: the setup record's stat, the installer's
        version) — no read. When it moves (an update by hand, followed), the view's rows read alike yet the Anki Miner
        line may go: the entries are gathered again."""
        return getattr(self._feed(), "miner", None)

    def lining_moved(self):
        """A line-up's words moved (or Connect's circle was paused or resumed: `shell.set_paused`) while Connect's own line stood still (another job stands before it): gathered again."""
        now = self._lining() if self._alive() else ()
        if not now:
            self._line_timer.stop()
        elif now != self._lined:
            self._lined = now
            self.refresh()

    def _lining(self):
        """The feed's words for each part whose book is being lined up for a line here (*Line it up* pressed) — no read:
        they move, the page is gathered again and the line says how far."""
        parts = [e.data["part"] for e in self.entries if (e.data or {}).get("part") is not None]
        if not parts:
            return ()
        try:
            from app.qt.shell import connect_feed
            items = connect_feed(self.language, self.win.services.settings).latest().items
            held = "miner" in getattr(self.win.services, "paused", ())       # (its circle paused: the line says so)
            return tuple((held, i, items[i].kind, items[i].tip) if i in items else (held, i) for i in parts)
        except Exception:
            return self._lined                              # (as last seen: the look goes on)

    def _anki_waiting(self):
        """The feed's episodes waiting on Anki for you, as (item, reason)s — no read (`Provider.latest`)."""
        try:
            from app.connect import feed
            from app.qt.shell import connect_feed
            latest = connect_feed(self.language, self.win.services.settings).latest()
            return frozenset((i, it.tip) for i, it in latest.items.items() if it.kind == feed.ANKI)
        except Exception:
            return frozenset()

    def gone_in(self, rows, language=None, judged=True):
        """T6: the source folders that are gone, as the looks' last summary says (the shell's: *Keep waiting*'s left
        out) — worked out again only when they moved (S19). `judged`: every folder was looked at — a summary with one
        not looked at yet (a listing before the first look, a language switch) prunes no gone folder's seen key (as
        `standing.not_back` keeps the offline line's: no look is no evidence the folder is back)."""
        rows = tuple(dict(r, language=language or self.language) for r in rows or ())
        judged = bool(judged)
        looked = self._waited and self._looked()
        if rows == self.gone_folders and judged == self._gone_judged and not looked:
            return
        self.gone_folders, self._gone_judged = rows, judged
        self._stopping &= {r["id"] for r in rows}
        self.refresh()

    def manga_in(self, volumes, language=None):
        """06: the manga volumes with no text, as the looks' last summary says, each once (`manga_pages.one_each`) —
        gathered again only when they moved (S19)."""
        from app import manga_pages
        volumes = manga_pages.one_each(volumes) if (language or self.language) == self.language else ()
        if volumes != self.manga:
            self.manga = volumes
            self.refresh()

    def _looked(self):
        looked = getattr(self.win, "folders_looked", None)
        return looked is None or looked()

    def reveal_gone(self):
        """T6 (finding 4): the first gone folder's card scrolled into view — 届's press opens the page at it."""
        return self.reveal_first((service.FOLDER_GONE,))

    def first_of(self, kinds):
        """The first card on the page of one of `kinds` (`phase.CONNECT_CARDS`: any card of Connect's record) — never
        one *Not now* / *Stop asking* hid (`shown_entries`) — or None."""
        return next((e for e in self.shown_entries() if e.kind in kinds
                     or (phase.CONNECT_CARDS in kinds and (e.data or {}).get("connect"))), None)

    def reveal_first(self, kinds):
        """a7 (Sonic 2026-10-29: an amber circle opens its decision, highlighted): the first card shown of one of
        `kinds` (`first_of`) scrolled into view and washed once. -> its entry's key, or None (none on the page: the
        circle isn't amber then, `PhaseStrip.lands`)."""
        first = self.first_of(kinds)
        if first is None:
            return None
        if self.cards.reveal(first.key, wash=True) is not None:
            self.revealed = first.key
        return first.key

    def shown_entries(self):
        """The entries on the page: the gather's, less those *Not now* / *Stop asking* hid since (alpha 4 D2: off at
        once, before the write lands and the next gather leaves them out by itself) — a line for many whose cards are
        all hidden goes with them."""
        if not self._hidden_now:
            return self.entries
        hid = self._hidden_now
        shown = (service.manga_without(e, hid) if e.kind == service.MANGA_RAW else e for e in self.entries)
        return tuple(e for e in shown if e is not None and e.key not in hid and not (
            e.kind == service.BULK and (e.data or {}).get("keys") and all(k in hid for k in e.data["keys"])))

    def counts(self):
        """(listed, unseen) for the tab: the entries but the bulk answer, and the unseen ones (P1.2-1)."""
        shown = self.shown_entries()
        return sum(1 for e in shown if e.kind != service.BULK), service.badge(shown)

    def opened(self):
        """The page was shown: its unseen entries stop counting (still listed): the seen file and Connect's
        `seen_at`, on a worker; read again only when something was marked."""
        unseen = [e for e in self.shown_entries() if e.unseen and e.kind != service.FAILURE]
        if not unseen:
            return
        lang = self.language
        bridge.run_in_worker(service.mark_all_seen, lang, tuple(unseen),
                             then=lambda n: (n[0] or n[1]) and self.refresh(), failed=self._failed)

    # --- working the entries out (a worker) ----------------------------------------------------------------------- #
    def refresh(self):
        if self._running:
            self._again = True
            return
        if self.view is None:
            return
        self._running = True
        self._asked += 1
        asked = self._asked
        self._gathering = self.view
        view, failures, lang, data_dir = self.view, self.failures, self.language, self.data_dir
        read_connect, read_asks, find_offline, read_settings = (self.read_connect, self.read_asks,
                                                                 self.find_offline, self.read_settings)
        find_miner = self.find_miner
        gone_folders = self.gone_folders
        manga = self.manga
        library = self._library()
        emptied = self._emptied()
        gone_judged = gone_folders if self._gone_judged else None     # never pruned by a summary that judged none
        asking = frozenset(self._dw_asking)
        wait = self._waited = not self._looked()                 # SUBS-ASK-2: a folder's look may settle it by itself
        standing = frozenset(e.key for e in self.entries)        # ... (a card already here stays)
        read_found = self.read_found
        waiting = self.backlog
        ai_waiting = self._ai_gathered = self.ai_waiting
        log_path = getattr(getattr(self.win.services, "controller", None), "log_path", None)
        generate_log = log_path() if callable(log_path) else None      # Kantan-B1: a failed Generate's hover

        sound_count = self.connect_calls.get("sound_count")

        def gather():
            settings = read_settings() or {}
            connect = read_connect(lang) if settings.get("connect_enabled") else None
            if connect is not None and settings_manager.paused(settings, "miner"):
                connect = dict(connect, paused=True)
            sound = _read_sound(sound_count, lang) if connect is not None else None   # AUDIO-FILL: Connect's count
            rels = [e.rel_path for r in view.rows for e in r.episodes if e.rel_path] if view.mode == "store" else []
            roots = find_offline(lang, rels, data_dir) if rels else []
            asks = read_asks()
            try:                                    # IK-10: the answers are this library's (a new one asks again)
                service.keep_to_library(lang, library)
            except Exception as e:
                print(f"Needs you: the seen file wasn't tied to its library: {e!r}")
            try:                                    # W3.2 H (W5): the keys whose trouble is gone leave the seen file,
                service.prune(lang, view, offline_roots=roots, connect=connect,   # judged by what was read (no ask
                              asks=asks or None, gone_folders=gone_judged)       # read: a failed read looks the same)
            except Exception as e:                  # (a file that can't be read is left as it is: the gather goes on)
                print(f"Needs you: the seen file wasn't pruned: {e!r}")
            answered, offers = service.read_answered(lang), service.read_offers(lang)
            self.more_open = service.MORE_CARDS in offers and service.MORE_CARDS not in answered   # ONB-4 (a bool)
            move = _auto_move(lang, data_dir) if _auto_on(settings) else None   # AUTO-SAY: only while Automatic is on
            self._auto_at = (move or {}).get("at")
            connect_now, back = read_found(connect, view)
            out = service.entries(view, failures, connect_now, service.read_seen(lang), roots, asks,
                                  answered, offers=offers,
                                  cards_on=settings_manager.connect_on(settings),    # B2-8: the one rule
                                  miner_found=bool(find_miner(settings)),     # row 13: D1's line waits for it
                                  gone_folders=gone_folders or (),
                                  hidden=service.read_hidden(lang),           # alpha 4 D2: Not now, Stop asking
                                  settled=gone_judged is not None,            # K1: every folder had its look
                                  wait=wait, standing=standing, back=back,
                                  emptied=emptied,                            # A5K-2: the folder emptied
                                  settings_folders=_settings_folders(settings, lang),     # a6: imported, not here
                                  backlog=service.backlog_offer(lang, settings),   # Michi-C: the backlog's shows
                                  miner_update=service.miner_update(view),    # Michi-U: Anki Miner out of date
                                  no_subs=service.no_subs_offer(view, settings),   # Michi-NS: videos, no subtitle
                                  manga=_manga_offered(lang, manga, settings) if manga else None,   # 06
                                  strays=service.deck_strays(lang, settings),      # Michi-DK: outside its deck
                                  generate_log=generate_log,                  # Kantan-B1: its path, in the hover
                                  asking=asking,                              # Kyou-DW 3: Parsing mistake's ask
                                  waiting=waiting,                            # ONB-4: Ready for more?
                                  ai_waiting=_ai_waiting(ai_waiting, sound, lang),
                                  sound=sound,
                                  voice_running=_voice_run(),                 # NEEDS-FIX: its step meanwhile
                                  auto_move=move,                             # AUTO-SAY: Automatic moved, said
                                  cap=_cap(settings, lang) if move else None)     # ... and its Keep up to
            return asked, tuple(out)
        bridge.run_in_worker(gather, then=self._got, failed=self._gather_failed)

    def _library(self):
        """The library's own id (`LibraryReader.store_id`: its store's, new with a reinstall or *Start fresh*), or
        None while it isn't known (no read yet, a reader without one)."""
        store_id = getattr(getattr(self.win.services, "library", None), "store_id", None)
        try:
            return store_id() if callable(store_id) else None
        except Exception:
            return None

    def _gather_failed(self, info):
        self._running = False
        self._failed(info)
        if self._again:
            self._again = False
            self.refresh()

    def _got(self, answer):
        asked, entries = answer
        self._running = False
        if not self._alive():
            return
        self.gathers += 1
        if self._again:
            self._again = False
            self.refresh()
        if asked != self._asked:
            return
        for key in [k for k, held in self.reading.items() if held["read"] is not None and asked >= held["read"]]:
            del self.reading[key]                   # 06: read, and this gather looked for its text: its line is gone,
            self.cards.say_line(key)                # or says as it stands
        running = _voice_run()
        if running is not None:                     # a step heard since this gather read the run: the run as it is
            entries = _with_voice(entries, running)  # now (the trial says no more steps: an older one would stay)
        entries = self._news(entries)                # C5 / UXC 1 / UXC 7: what ran by itself, toasted
        before = self.shown_entries() if self._landed else None
        moved = self._let_go(asked) and self.shown_entries() != before    # A4A-11: a card only the window still hid
        if entries == self.entries and not moved:
            return                                   # the same entries: nothing repainted (N9)
        self.entries = entries
        if self._lining() and not self._line_timer.isActive():
            self._line_timer.start(LINING_MS)
        keys = {e.key for e in entries}
        self.found = {k: v for k, v in self.found.items() if k in keys}
        self._paint()
        if self.win.current_tab() == "needs" and self.win.isActiveWindow():
            self.opened()                            # looked at as it came

    def _news(self, entries):
        """FRICTION-SETTINGS C5 / UXC 1 / UXC 7 (PROVISIONAL): news of what ran by itself (`service.toasted`) is a toast,
        once each (its key: this run of the window; the answer written after, on a worker) — an automatic Tidy, a swap
        and Automatic's level move leave *Needs you* (answered). A toast waits for a window the learner can see (shown,
        not minimised): until then it is its card, as before. A swap's card seen before and never toasted stays (its
        Undo has no other home; a Tidy's has *Put back…*). While a swap's toast stands, or its Undo is at work, all
        news waits as its card too (UNDO-AGAIN). One whose Undo was pressed on its card is no news: a refused one keeps
        its card (UNDO-FROM-CARD). -> the entries to paint."""
        fresh = [e for e in entries if service.toasted(e) is not None and e.unseen and e.key not in self._toasted
                 and self._undo_asked.isdisjoint(service.answer_keys(e))]
        if fresh and self._undo_stands():
            if not self._undoing:                                  # (an Undo at work looks again once it answers)
                self._news_next.start(max(0, self.win.toasts.life.remainingTime()) + 50)
        elif fresh and self._seen_window():
            fresh.sort(key=lambda e: e.kind == service.SWAPPED)    # a swap's toast last: its Undo has no other home
            told = [e for e in fresh if self._toast_news(e)]       # (answered only once it was said)
            self._toasted.update(e.key for e in told)
            keys = [k for e in told for k in service.answer_keys(e)]
            if keys:                                                 # (one write for them all)
                bridge.run_in_worker(service.answer, self.language, keys, failed=self._failed)
        return tuple(e for e in entries if service.toasted(e) is None
                     or (e.key not in self._toasted and (e.unseen or e.kind == service.SWAPPED)))

    def _undo_stands(self):
        """UNDO-AGAIN: a swap's toast (or the mend's, its *Undo all*) is up, or an Undo pressed on one, or on a swap's
        card, is at work (refused, it is offered again): another toast now would put another card's *Undo* under the
        hand, and take this one's only home."""
        toasts = getattr(self.win, "toasts", None)
        return self._undoing > 0 or (self._undo_up is not None and toasts is not None and toasts.alive
                                 and toasts.text == self._undo_up)

    def _seen_window(self):
        """(C5) Whether a toast shown now is seen: the window shown and not minimised (a toast's Undo said to no one is
        lost)."""
        try:
            return self.win.isVisible() and not self.win.isMinimized()
        except (AttributeError, RuntimeError):
            return False

    def _toast_news(self, entry):
        toasts = getattr(self.win, "toasts", None)
        if toasts is None or not self._alive():
            return False
        about = entry.say or None                    # (the card's line behind its ?: the toast's own tip)
        if entry.kind == service.AUTO_MOVED:
            label, tip = strings.NEEDS_ACTIONS["auto_level"]
            toasts.show(entry.title, buttons=[(label, tip, lambda: self._do_auto_level(entry, None))], tip=about)
        else:
            lang = self.language                     # (its *Undo* may be pressed in another language's window)
            self._offer_undo(entry, entry.title, lambda: self._undo_news(entry, lang), about)
        return True

    def _offer_undo(self, entry, text, undo, tip):
        """A Tidy's or a swap's toast with its *Undo* (a swap's: the longer time, its Undo's one home)."""
        mine = entry.kind == service.SWAPPED
        self.win.toasts.show(text, undo=undo, tip=tip, long=mine)
        self._undo_up = text if mine else None

    def _undo_news(self, entry, lang, ids=None, undone=0, kept=None):
        """A toasted Tidy's or swap's *Undo*: the card's own work (`tidy.act_undo`, `swap.act_undo`) on a worker, said
        in the bar as its card says it. One refused, or stopped by an error, where a second try can work (`again`): said
        in a toast with the same *Undo* again (UNDO-AGAIN, as `sound_added`) — for several swaps, of those still to undo
        (`ids`), counted with the ones `undone` and the reason `kept` of one that can't be. `lang`: the library it is of,
        whichever language the window shows by now (UNDO-OTHER-LANGUAGE)."""
        from app.connect import swap
        read_settings, data = self.read_settings, entry.data or {}
        again = lambda: self._undo_news(entry, lang, ids, undone, kept)     # noqa: E731
        if entry.kind == service.TIDIED:
            work, said = (lambda: _tidy_undo(read_settings, lang, data.get("id"))), tidy_back_said
        elif data.get("ids"):
            ids = ids or list(data["ids"])
            work = lambda: _swaps_undo(read_settings, lang, ids)      # noqa: E731
            said = lambda got: _swaps_said(got, len(data["ids"]))     # noqa: E731
        else:
            undone = {"undo_swap_same": strings.NEEDS_SWAP_SAME_UNDONE,
                      "undo_swap_deleted": strings.NEEDS_SWAP_DELETED_UNDONE}.get(
                          entry.actions[0] if entry.actions else None, strings.NEEDS_SWAP_UNDONE)
            work = lambda: swap.act_undo(read_settings() or {}, lang, data.get("id"))     # noqa: E731
            said = lambda got: (strings.NEEDS_SWAP_NOT_UNDONE.format(why=got["why"])     # noqa: E731
                                if (got or {}).get("why") else undone)

        def told(got):
            self._undoing, offer = self._undoing - 1, again
            if entry.kind == service.SWAPPED and data.get("ids"):
                n, why, error, left = got
                got = (n + undone, why or kept, error, left)
                offer = (lambda: self._undo_news(entry, lang, list(left), got[0], got[1])) if left else None
            elif not (got or {}).get("again"):
                offer = None
            if offer is None:
                self._say(said(got))
            elif self._alive():
                self._offer_undo(entry, said(got), offer, entry.title)
            self.refresh()

        def failed(info):
            self._undoing -= 1
            self._failed(info, lambda text: self._alive() and self._offer_undo(entry, text, again, entry.title))
            self.refresh()
        self._undoing += 1
        bridge.run_in_worker(work, then=told, failed=failed)

    def _let_go(self, asked):
        """(A4A-11) The keys whose write this gather read: the seen file says from now on whether they are hidden (a
        *Stop asking* goes with its trouble, N5, and its card asks again when the trouble comes back, this session
        too). -> whether any went."""
        done = [k for k, n in self._landed.items() if asked >= n]
        for k in done:
            del self._landed[k]
            self._hidden_now.pop(k, None)
        return bool(done)

    def _paint(self):
        if not self._alive():
            return
        self.page.show_entries(self.shown_entries(), self.found, self.looking)
        self.changed.emit()

    def rewire(self):
        """The callables changed (P4.1 set a hook, Connect came or went): every card built again with its buttons."""
        self.cards.epoch += 1
        self._paint()

    def _alive(self):
        from PyQt6 import sip
        return not sip.isdeleted(self.win) and not sip.isdeleted(self.cards)

    # --- the actions ------------------------------------------------------------------------------------------- #
    WRITES = frozenset(("choose_file", "choose_folder", "choose_video", "link_these", "remove", "remove_episode",
                        "remove_all", "this_one", "its_new", "same_book", "not_book", "find_book", "no_book",
                        "keep_together", "separate_them"))

    def available(self, name, entry=None, line=None):
        """Whether `name` has a callable here (its button shown)."""
        if name in service.WIRED_LATER:
            return name in self.hooks
        if name in self.WRITES:
            return getattr(self.win, "moves", None) is not None
        if name in ("mine_anyway", "check_again", "ask_hato", "dismiss", "save_logs", "open_anki", "use_profile",
                    "skip_words"):
            return self.connect_calls.get(name) is not None
        if name in ("get_speech_model", "no_speech_model"):
            return self.connect_calls.get("speech_model") is not None
        if name == "no_audiobook":                   # Kura-AB2: the book's answer is Connect's
            return self.connect_calls.get("book_audiobook") is not None
        if name == "add_audio":                      # Kura-AB3 A2: Connect's, Card sound's Undo too (AUDIO-FILL)
            return self.connect_calls.get("add_audio") is not None and \
                self.connect_calls.get("add_sound_undo") is not None
        if name == "pick_audiobook":                 # ... its pick the store's (the writer's Undo)
            return getattr(self.win, "moves", None) is not None
        if name == "stop_reading":                   # T6: through the window's writer (its Undo)
            return getattr(self.win, "moves", None) is not None
        if name == "find_folder":                    # ... and the looks read the folder picked
            return getattr(self.win, "moves", None) is not None and getattr(self.win, "looks", None) is not None
        if name in ("find_settings_folder", "drop_settings_folder"):     # a6: through the settings service
            return getattr(getattr(self.win, "services", None), "settings", None) is not None
        if name == "start_fresh":                    # K1: the looks start the fresh library (`SourceLooks.fresh`)
            return callable(getattr(getattr(self.win, "looks", None), "fresh", None))
        if name == "generate_again":                 # Kantan-B1: the window's own Generate (the header's)
            return callable(getattr(getattr(self.win, "services", None), "generate", None))
        if name == "play_timing":                    # NEEDS-PLAY: a line about one episode (Connect's pick of it)
            return entry is None or (entry.data or {}).get("item_id") is not None
        if name == "auto_level":                     # AUTO-SAY: Settings › Level, the window's own route
            return callable(getattr(self.win, "open_setting", None))
        return True

    def act(self, name, entry, line=None):
        try:
            getattr(self, "_do_" + name)(entry, line)
        except Exception as e:                       # a slot's escape never takes the window down
            self._failed((type(e), e, None))

    def _say(self, text):
        if self._alive():                            # (an answer coming in as the window closes says nothing)
            self.win.say(text)

    def _failed(self, info, say=None):
        from app.qt import applog
        # `act`'s (type, exception, None) or a worker's (exception, its traceback's text: `bridge.run_in_worker`)
        error = info[0] if info and isinstance(info[0], BaseException) else (info[1] if info else "")
        name = type(error).__name__ if isinstance(error, BaseException) else ""
        applog.log("needs", f"{name}: {error}")
        (say or self._say)(strings.NEEDS_FAILED.format(why=error))

    def _press_key(self, name, entry, line_key=None):
        """A card's answers are one press (A-5: one card, one answer at a time — the other answer pressed meanwhile
        asks nothing), of this language's card (A-11); a line's own button its line's (`line_key`: each line its own
        press, P3-A1); the arc on the button pressed (`qpress.adopt`). Every press of a card's button is under this
        key, so a card rebuilt meanwhile turns it again (P3-A10)."""
        key = f"needs:{self.language}:{'answer' if name in ANSWERS else name}:{entry.key}"
        return key if line_key is None or name in ANSWERS else f"{key}:{line_key}"

    def _control(self, name, entry, line=None):
        """The card's button for `name` (a line's: that line's), or None."""
        key = line.key if line is not None else None
        return next((b for b in self.cards.buttons(entry.key) if b.property("action") == name and
                     b.property("line") == key), None)

    def _press(self, name, entry, fn, *args, then, line=None, goes=True, failed=None, busy=None):
        """Round 8 row 45: an answer whose work waits — the arc turns on its button, painted before `fn` goes to the
        worker; the card goes when it's done (`goes`; a line's answer may leave its card), and a failure says why in
        the bar (`failed`: the caller's own). `busy`: the bar's words while it waits (*Undoing…*, after the toast's
        300 ms). NEEDS-OK-LAG: a card's own answer (`ANSWERS`) takes its card off the page the moment its work
        answers — never after the next gather (seconds on a busy computer) — unless the answer kept it (`_stays`).
        -> the press, or None: one is live (nothing asked)."""
        key = self._press_key(name, entry, line and line.key)
        if goes and line is None and name in ANSWERS:
            then = self._goes_when_done(entry.key, key, then)
        return qpress.run(self._control(name, entry, line), key, fn, *args, busy=busy, then=then,
                          failed=failed or self._failed, win=self.win, goes=goes)

    def _goes_when_done(self, card, key, then):
        """(NEEDS-OK-LAG) `then`, and the card off the page with it while its press ended done (not released by
        `_stays`): hidden until the first gather asked after its answer, which reads it (`_hide`'s `_landed`)."""
        def done(value):
            asked = self._asked
            then(value)
            p = qpress.presses_of(self.win).find(key)
            if p is None or p.state != DONE or not self._alive():
                return                                  # kept (a "couldn't" line): the card stays as it is
            if self._asked == asked:
                self.refresh()                          # (`then` asked for none: one that reads the answer)
            self._hidden_now[card] = None
            self._landed[card] = asked + 1
            self._paint()
        return done

    def _clear(self, name, entry, fn, *args, said=None):
        """NEEDS-OK-LAG: an answer that only clears its card (*OK*, *Leave them*, *Not now*, *Dismiss*): the card off
        the page and `said` in the bar in the press's own frame — nothing waited for, no arc — and `fn(*args)` (the
        seen file, Connect's record: a lock a Connect run may hold) on a worker behind it, the next gather reading
        it (`_hide`'s way). A write that fails puts the card back and says why. Another answer of the card still
        going (its Undo): nothing (A-5)."""
        p = qpress.presses_of(self.win).find(self._press_key(name, entry))
        if p is not None and p.live():
            return
        key = entry.key
        self._hidden_now[key] = None
        self._landed.pop(key, None)                     # (its write still to land)
        self._paint()
        if said:
            self._say(said)

        def landed(_value):
            if key in self._hidden_now:
                self._landed[key] = self._asked + 1     # the next gather reads it (one running now: its again)
            if self._alive():
                self.refresh()

        def failed(info):
            self._hidden_now.pop(key, None)
            if self._alive():
                self._paint()
            self._failed(info)
        bridge.run_in_worker(fn, *args, then=landed, failed=failed)

    def _stays(self, name, entry):
        """An answer that ended with its card still here (a "couldn't" line): pressed again at once, it asks again
        (P3-A6 — `goes` holds a press only while its card is going)."""
        p = qpress.presses_of(self.win).find(self._press_key(name, entry))
        if p is not None:
            p.release()

    def _data(self):
        return self.data_dir or path_utils.get_data_path(self.language)

    def _give(self, text, ids, command, toast_it=True, told=None):
        """A write through the drag controller's tickets (its toast's Undo, Ctrl+Z) -> its number, or None.
        `told(ticket, event)`: the ticket's events ("saved", "refused", "undone", "ended": `drag.Ticket`)."""
        from app.qt import drag
        moves = self.win.moves
        if moves is None or moves.refused() is not None:
            return None
        ticket = drag.Ticket(text, (), ids)
        if told is not None:
            ticket.told = lambda event: told(ticket, event)
        return moves._give(ticket, command, toast=toast_it)

    def _give_card(self, entry, text, ids, command, toast_it=False):
        """NEEDS-TRUE: `_give` for an answer that settles its whole card (*It has no book*, *Separate them*, *It's new* …):
        the card off the page at the press, as `_clear`'s. Most of these keep no change (nothing to undo), so no new view
        of the library follows and the card stood until something else asked for a gather. Once the write is done with
        (saved, or landed as nothing: the ticket can't tell that from one that failed, its why in the bar) the next gather
        decides: an answer that wasn't kept is asked again, its card back. Refused at once: back at once. -> its number,
        or None. (A card of several files keeps the rest, *Pick its audiobook…*'s waits for Connect's look: `_give`.)"""
        key = entry.key
        self._hidden_now[key] = None
        self._landed.pop(key, None)                     # (its write still to land)
        self._paint()

        def told(_ticket, event):
            if event != "refused" and key in self._hidden_now:
                self._landed[key] = self._asked + 1     # the next gather reads it (one running now: its again)
            if self._alive():
                self.refresh()
        number = self._give(text, ids, command, toast_it=toast_it, told=told)
        if number is None:
            self._hidden_now.pop(key, None)
            self._paint()
        return number

    def _offline_ids(self):
        return {i for e in self.entries if e.kind == service.OFFLINE for i in (e.data or {}).get("item_ids") or ()}

    # find / link (IK-2: a video never goes through relink)
    def _do_find_videos(self, entry, _line):
        self._look({entry.key}, lambda lang, settings, data: {entry.key: service.find_videos(lang, entry, settings,
                                                                                              data)})

    def _do_find_all(self, _entry, _line):
        cards = tuple(e for e in self.entries if e.kind == service.NO_VIDEO)
        self._look({e.key for e in cards}, lambda lang, settings, data: service.find_all(lang, cards, settings, data))

    def _look(self, keys, fn):
        self.looking |= keys
        self._paint()
        lang, data, read_settings = self.language, self.data_dir, self.read_settings

        def look():
            return fn(lang, read_settings() or {}, data or path_utils.get_data_path(lang))

        def done(results):
            if not self._alive():
                return
            self.looking -= keys
            self.found.update(results)
            self._paint()

        def failed(info):
            self.looking -= keys
            self._paint()
            self._say(strings.NEEDS_LOOK_FAILED.format(why=info[1]))
        bridge.run_in_worker(look, then=done, failed=failed)

    def _do_link_these(self, entry, _line):
        results = self.found.get(entry.key) or ()
        pairs = [(ln, path) for ln, (_label, path, _why) in zip(entry.lines, results) if path is not None]
        if not pairs:
            return
        writer = self.win.services.writer
        for ln, path in pairs:
            self._give(ln.label, (ln.item_id,), lambda t, i=ln.item_id, p=path: writer.link_video(i, p, label=t),
                       toast_it=False)
        self.win.toasts.show(strings.NEEDS_LINKING_ONE.format(label=pairs[0][0].label) if len(pairs) == 1 else
                             strings.NEEDS_LINKING.format(n=len(pairs)))
        self.found.pop(entry.key, None)
        self._paint()

    def _start_then(self, name, entry, find, pick, line=None):
        """a7 (DIAGNOSIS 7): where a picker starts, worked out on a worker (`find()`: a drive may be slow or gone) under
        one press — `name`'s arc turns from the click, a second click meanwhile does nothing (A7S-3) — then
        `pick(folder)` here, only on the window and language it was pressed in (ids repeat across stores: A4B-5)."""
        language = getattr(self.win, "language", None)
        p = qpress.begin(self._control(name, entry, line), self._press_key(name, entry, line and line.key),
                         win=self.win)
        if p is None:
            return

        def then(folder):
            if p.live():
                qpress.end(p, self.win)
            if self._alive() and getattr(self.win, "language", None) == language:
                pick(folder)
        bridge.run_in_worker(find, then=then, failed=lambda _info: then(self._data()))

    def _do_choose_video(self, entry, line):
        """*Choose file…* for a video: the picker starts in the content's own folder (`own_folder`, a7: where its
        subtitles are read from — a video is linked wherever it is), else the nearest one above, else the copy's."""
        from app.services import own_folder
        data, opener = self._data(), own_folder.opener_of(self.win)
        ids = (line.item_id,) + tuple(ln.item_id for ln in entry.lines if ln.item_id != line.item_id)
        folders = ((entry.data or {}).get("folder", ""),)

        def pick(folder):
            path = self.pick_file(strings.NEEDS_CHOOSE_VIDEO_TITLE.format(label=line.label), folder)
            if not path:
                return
            writer = self.win.services.writer
            self._give(line.label, (line.item_id,), lambda t: writer.link_video(line.item_id, path, label=t),
                       toast_it=False)
            self.win.toasts.show(strings.NEEDS_LINKING_ONE.format(label=line.label))
        self._start_then("choose_video", entry, lambda: own_folder.read(opener, data, ids, (line.rel_path,), folders),
                         pick, line)

    # a file gone: point it at its file (relink), keep its words, or remove it
    def _do_choose_file(self, entry, line):
        """*Choose file…* for a file gone: the picker starts at its copy's folder, else the nearest one above it in the
        library (`own_folder.library_side`: the store takes only a file inside the library, `Store.relink`)."""
        from app.services import own_folder
        data = self._data()
        folders = ((entry.data or {}).get("folder", ""),)

        def pick(folder):
            path = self.pick_file(strings.NEEDS_CHOOSE_FILE_TITLE.format(label=line.label), folder)
            if not path:
                return
            writer = self.win.services.writer
            self._give(strings.NEEDS_RELINKED.format(label=line.label), (line.item_id,),
                       lambda t: writer.relink(line.item_id, path, label=t))
        self._start_then("choose_file", entry, lambda: own_folder.library_side(data, (line.rel_path,), folders), pick,
                         line)

    def _do_choose_folder(self, entry, _line):
        """*Choose a folder…*: one press from the click to the toast (round 8 row 45) — its arc turns while the folder
        is looked for (a drive may be offline: its stat can take a while), and again once one is chosen, while its
        files are matched; a second click meanwhile does nothing. A folder's or the library's card (K3 / K1) matches
        each file at its place under the folder picked, then by its name, in the folders inside it too
        (`needs.match_tree`); a show's card, by name or episode number in that folder (`match_folder`). Either way
        they are pointed at all at once (`_relink_many`: one change, one Undo — IK2-2). The match lands on the window
        it was pressed in: closed, or another library shown since (ids repeat across stores), nothing is given
        (A4B-5)."""
        data = self._data()
        lines = tuple(entry.lines)
        tree = entry.kind in (service.FILES_FOLDER, service.LIBRARY_GONE)
        language = getattr(self.win, "language", None)
        p = qpress.begin(self._control("choose_folder", entry), self._press_key("choose_folder", entry), win=self.win)
        if p is None:
            return

        def ended(why=None):
            if p.live():
                qpress.end(p, self.win, failed=why is not None, why=why)

        def here():
            return self._alive() and getattr(self.win, "language", None) == language

        def pick(there):                            # looked for on a worker: a drive may be offline (IK-L1-5)
            if not here():
                ended()
                return
            folder = self.pick_folder(strings.NEEDS_CHOOSE_FOLDER_TITLE, there or data)
            if not folder:
                ended()
                return

            def matched(found):
                if not self._alive():
                    return                          # (the window closed: nothing to say it in)
                ended()
                if here():
                    self._relink_many(found, len(lines), folder, tree)

            def broke(info):
                ended(info[0] if info else None)
                self._failed(info)
            bridge.run_in_worker(_matched_inside, folder, (entry.data or {}).get("folder", ""), lines, tree, data,
                                 then=matched, failed=broke)
        # a7: the copy's folder, else the nearest one above it in the library (only a file inside it is taken)
        from app.services import own_folder
        bridge.run_in_worker(own_folder.library_side, data, (), ((entry.data or {}).get("folder", ""),),
                             then=pick, failed=lambda _info: pick(None))

    def _relink_many(self, found, n, folder, tree):
        """`found` = (the pairs matched inside the library folder, how many more were matched outside it): every one
        inside pointed at in ONE writer command (`Writer.relink_many`: one ticket, one toast with Undo, one Ctrl+Z —
        never one per file; K3 / K1, a show's card too: IK2-2). Once saved, what the store couldn't take (`change.left`:
        another item's file, no file there…) is said in the bar, how many and why, with those outside the library
        folder; all of them outside, nothing is given and the bar says why (A4B-4: the store can only point at a file
        in the library folder); none taken, the bar says why (the writer's `ticket.left`, alpha 5) — or, with no
        why, that none was."""
        pairs, outside = found
        if not pairs and not outside:
            self._say(strings.NEEDS_RELINKED_NONE_TREE if tree else strings.NEEDS_RELINKED_NONE)
            return
        if not pairs:
            self._say(strings.NEEDS_RELINK_OUTSIDE.format(n=outside, folder=folder))
            return
        from app.qt import settings_sources
        writer = self.win.services.writer
        pairs = [(ln.item_id, path) for ln, path in pairs]
        language = getattr(self.win, "language", None)

        def told(ticket, event):
            here = event == "ended" and self._alive() and getattr(self.win, "language", None) == language
            if here and not ticket.left and settings_sources.cant_write(getattr(self.win, "services", None)) is None:
                self._say(strings.NEEDS_RELINK_NONE_TAKEN)           # (can't be written: the store's note says why)
            if event != "saved" and not (here and ticket.left):     # (none relinked: the writer's why, alpha 5)
                return
            whys = {}
            for _item, why in getattr(ticket.change, "left", None) or ticket.left or ():
                whys[why] = whys.get(why, 0) + 1
            if outside:
                whys[strings.NEEDS_RELINK_WHY_OUTSIDE] = outside
            if whys:
                self._say(strings.NEEDS_RELINK_LEFT.format(n=sum(whys.values()), why=" · ".join(
                    strings.NEEDS_RELINK_WHY.format(why=why, n=k) for why, k in whys.items())))
        self._give(strings.NEEDS_RELINKED_N.format(k=len(pairs), n=n), [i for i, _p in pairs],
                   lambda t: writer.relink_many(pairs, label=t), told=told)

    def _do_keep_words(self, entry, line):
        self._answer("keep_words", entry, service.answer_keys(line if line is not None else entry), line=line)

    def _do_keep_all(self, entry, _line):
        self._answer("keep_all", entry, service.answer_keys(entry))

    def _do_leave_them(self, entry, _line):
        self._answer("leave_them", entry, service.answer_keys(entry))

    def _answer(self, name, entry, keys, line=None):
        """The card's answer kept (a worker): a whole card's off the page at the press (`_clear`, NEEDS-OK-LAG); a
        line's answer turns its button's arc until then (its card may stay, so a press on another line after it asks
        again)."""
        lang = self.language
        if line is None:
            self._clear(name, entry, service.answer, lang, list(keys))
            if self._alive():
                self.win.toasts.show(strings.NEEDS_KEPT)
            return

        def done(_n):
            if self._alive():
                self.win.toasts.show(strings.NEEDS_KEPT)
                self.refresh()
        self._press(name, entry, service.answer, lang, list(keys), then=done, line=line, goes=line is None)

    def _do_remove(self, entry, line):
        if line is not None:
            self._remove([line.item_id], line.label)
        else:
            ids = list((entry.data or {}).get("item_ids") or ())
            self._remove(ids, entry.lines[0].label if len(ids) == 1 and entry.lines else None)

    def _do_remove_episode(self, entry, line):
        self._remove([line.item_id], line.label)

    def _do_remove_all(self, entry, _line):
        """*Forget every missing file* (alpha 4 B): every gone file below in ONE writer command — one ticket, one
        toast, one Undo."""
        self._remove(list((entry.data or {}).get("item_ids") or ()), None, forget=True)

    def _remove(self, ids, name, forget=False):
        """*Remove…*: asked first, naming the count (Esc, Back, a click outside: No); never a file under an offline
        root (IK-8); the trash (30 days) with Undo. `forget`: the line for every missing file, in its words."""
        offline = self._offline_ids()
        ids = [i for i in dict.fromkeys(ids) if i not in offline]
        if not ids:
            return
        from app.qt import confirm
        one = len(ids) == 1 and name
        title = strings.NEEDS_REMOVE_TITLE_ONE.format(name=name) if one else \
            strings.NEEDS_FORGET_TITLE.format(n=len(ids)) if forget else strings.NEEDS_REMOVE_TITLE.format(n=len(ids))
        yes = strings.NEEDS_REMOVE_YES_ONE if one else strings.NEEDS_FORGET_YES.format(n=len(ids)) if forget else \
            strings.NEEDS_REMOVE_YES.format(n=len(ids))
        writer = self.win.services.writer
        done = strings.NEEDS_REMOVED_ONE.format(name=name) if one else strings.NEEDS_FORGOT_FILES.format(n=len(ids)) \
            if forget else strings.NEEDS_REMOVED.format(n=len(ids))

        def answered(go):
            if go:
                self._give(done, ids, lambda t: writer.remove(ids, label=t))
        self.confirming = confirm.ask(self.win, title, strings.NEEDS_REMOVE_BODY, yes, strings.NEEDS_REMOVE_YES_TIP,
                                      default_no=True, danger=True, on_answer=answered)

    # 9a's questions (IK-3)
    def _do_this_one(self, entry, line):
        path = os.path.join(self._data(), *entry.data["rel"].split("/"))
        writer = self.win.services.writer
        self._give_card(entry, strings.NEEDS_RELINKED.format(label=line.label), (line.item_id,),
                        lambda t: writer.relink(line.item_id, path, label=t), toast_it=True)

    def _do_its_new(self, entry, _line):
        path = os.path.join(self._data(), *entry.data["rel"].split("/"))
        writer = self.win.services.writer
        if self._give_card(entry, entry.data["rel"], (), lambda t: writer.its_new(path, label=t)) is not None:
            self._say(strings.NEEDS_ITS_NEW.format(name=entry.data["rel"].rsplit("/", 1)[-1]))

    # Hon (H-8): is this audiobook that book? Kept, never asked again (`Store.answer_audiobook`, no Undo: an answer)
    def _do_same_book(self, entry, _line):
        self._audiobook(entry, True)

    def _do_not_book(self, entry, _line):
        self._audiobook(entry, False)

    def _audiobook(self, entry, yes):
        writer = self.win.services.writer
        item_id, key = entry.data["item_id"], entry.data["key"]
        if self._give_card(entry, entry.title, (item_id,),
                           lambda t: writer.answer_audiobook(item_id, yes, key=key, label=t)) is not None:
            self._say(strings.NEEDS_SAME_BOOK if yes else strings.NEEDS_NOT_BOOK)

    # Hon (a5-2): after a *No* — find its book (the library's, else an EPUB on disk, as + Add's door adds it), or none
    def _do_find_book(self, entry, _line):
        """*Find its book…*: the library's books read on a worker (its arc turns meanwhile), then a menu under the
        button — the likeliest first (`BOOKS_SHOWN`), then *A file on your computer…*. A pick pairs as a *Yes* does
        (`pick_audiobook`, its toast's Undo)."""
        item_id = entry.data["item_id"]
        self._press("find_book", entry, self.read_books, item_id, then=lambda books: self._books_menu(entry, books),
                    goes=False)

    def _books_menu(self, entry, books):
        from PyQt6.QtCore import QPoint
        from PyQt6.QtGui import QAction
        from app.qt import drag
        if not self._alive():
            return
        self._stays("find_book", entry)
        m = drag.list_menu(self.cards, entry.title)
        for b in (books or [])[:BOOKS_SHOWN]:
            act = QAction(strings.NEEDS_FIND_BOOK_LINE.format(title=b["title"], n=b["parts"]), m)
            act.setToolTip(b["epub"])
            act.triggered.connect(lambda _c=False, b=b: self._pick_book(entry, b["epub"], b["title"]))
            m.addAction(act)
        if books:
            m.addSeparator()
        act = QAction(strings.NEEDS_FIND_FILE, m)
        act.setToolTip(strings.NEEDS_FIND_FILE_TIP)
        act.triggered.connect(lambda _c=False: self._book_from_disk(entry))
        m.addAction(act)
        self.last_menu = m
        control = self._control("find_book", entry)
        if control is not None and control.isVisible():
            m.popup(control.mapToGlobal(QPoint(0, control.height())))
        return m

    def _pick_book(self, entry, epub, title):
        writer = self.win.services.writer
        item_id = entry.data["item_id"]
        self._give_card(entry, strings.NEEDS_PICKED.format(book=title), (item_id,),
                        lambda t: writer.pick_audiobook(item_id, epub, label=t), toast_it=True)

    def _book_from_disk(self, entry):
        """An EPUB from the computer. One the library holds already — that file, or its bytes under another name — is
        picked at once (looked up on a worker: its sha256 against the library's books). Any other opens + Add's own
        door (Extract) with it, and the audiobook joins it once Extract has added THAT file (`on_added`, keyed by its
        path: another job's book never). Closed before it ends: the book is in the library and the card's list holds
        it. The picker starts in the audiobook's own folder (`own_folder`, a7: a book often sits beside it)."""
        from app.services import own_folder
        item_id = entry.data["item_id"]
        data, opener = self._data(), own_folder.opener_of(self.win)

        def pick(folder):
            path = self.pick_file(strings.NEEDS_FIND_FILE_TITLE.format(audio=entry.data.get("title") or ""), folder)
            if not path or not path.lower().endswith(".epub"):
                if path:
                    self._say(strings.NEEDS_FIND_NOT_EPUB)
                return
            read = self.read_books
            self._press("find_book", entry, lambda: _held_book(read(item_id), path),
                        then=lambda held: self._held_or_extract(entry, path, held), goes=False)
        self._start_then("find_book", entry, lambda: own_folder.read(opener, data, (item_id,)), pick)

    def _held_or_extract(self, entry, path, held):
        if not self._alive():
            return
        self._stays("find_book", entry)
        if held is not None:                             # in the library already: picked as from the menu
            self._pick_book(entry, held["epub"], held["title"])
            return
        opener = self.open_extract
        if opener is None:
            from app.qt import importers
            opener = importers.open_extract
        win = opener(self.win)
        if win is None:
            return
        name = os.path.splitext(os.path.basename(path))[0]
        win.on_added = (os.path.abspath(path), lambda added: self._pick_book(entry, added, name))
        win.path.setText(path)
        win.choose(path)
        self._say(strings.NEEDS_FIND_EXTRACT.format(name=name))

    def _do_no_book(self, entry, _line):
        writer = self.win.services.writer
        item_id = entry.data["item_id"]
        if self._give_card(entry, entry.title, (item_id,),
                           lambda t: writer.audiobook_no_book(item_id, label=t)) is not None:
            self._say(strings.NEEDS_NO_BOOK)

    # Michi-AB Stage B (PROVISIONAL): nothing of an audiobook lined up with its book — keep them together (an answer)
    # or separate them (its own title again: the toast's Undo)
    def _do_keep_together(self, entry, _line):
        writer = self.win.services.writer
        item_id, key = entry.data["item_id"], entry.data["key"]
        if self._give_card(entry, entry.title, (item_id,),
                           lambda t: writer.audiobook_keep(item_id, key, label=t)) is not None:
            self._say(strings.NEEDS_KEPT_TOGETHER)

    def _do_separate_them(self, entry, _line):
        writer = self.win.services.writer
        item_id, key = entry.data["item_id"], entry.data["key"]
        if self._give_card(entry, entry.title, (item_id,),
                           lambda t: writer.audiobook_separate(item_id, key, label=t), toast_it=True) is not None:
            self._say(strings.NEEDS_SEPARATED)

    # Kura-AB2 (PROVISIONAL): a book about to be mined with no audiobook paired — pick it, or mine without audio
    def _do_pick_audiobook(self, entry, _line):
        """*Pick its audiobook…*: the library's audiobooks with no book, read on a worker (its arc turns meanwhile),
        then a menu under the button — the likeliest first (`BOOKS_SHOWN`), then *A folder on your computer…*. A pick
        pairs them as *Find its book…* does (`pick_audiobook`, its toast's Undo); Connect, kicked, lines them up and
        the card goes by itself at its next look."""
        item_id = entry.data.get("item_id")
        self._press("pick_audiobook", entry, self.read_audiobooks, item_id,
                    then=lambda got: self._audiobooks_menu(entry, got), goes=False)

    def _audiobooks_menu(self, entry, got):
        from PyQt6.QtCore import QPoint
        from PyQt6.QtGui import QAction
        from app.qt import drag
        if not self._alive():
            return
        self._stays("pick_audiobook", entry)
        if not got:                                  # the book left the library meanwhile: nothing to pair it with
            self._say(strings.NEEDS_AUDIOBOOK_GONE)
            return
        m = drag.list_menu(self.cards, entry.title)
        for ab in (got.get("audiobooks") or [])[:BOOKS_SHOWN]:
            act = QAction(audiobook_line(ab), m)
            act.triggered.connect(lambda _c=False, ab=ab: self._pick_audiobook(entry, ab["item_id"], got["epub"],
                                                                               got["title"], **taken(ab)))
            m.addAction(act)
        if got.get("audiobooks"):
            m.addSeparator()
        act = QAction(strings.NEEDS_AUDIOBOOK_FOLDER, m)
        act.setToolTip(strings.NEEDS_AUDIOBOOK_FOLDER_TIP)
        act.triggered.connect(lambda _c=False: self._audiobook_folder(got["title"], got["epub"]))
        m.addAction(act)
        act = QAction(strings.NEEDS_AUDIOBOOK_FILE, m)               # Kura-AB5: by one of its files (Sonic's yes)
        act.setToolTip(strings.NEEDS_AUDIOBOOK_FILE_TIP)
        act.triggered.connect(lambda _c=False: self._audiobook_file(got["title"], got["epub"]))
        m.addAction(act)
        self.last_menu = m
        control = self._control("pick_audiobook", entry)
        if control is not None and control.isVisible():
            m.popup(control.mapToGlobal(QPoint(0, control.height())))
        return m

    def _pick_audiobook(self, entry, audio_id, epub, title, replace=False):
        writer, kick, read_settings = self.win.services.writer, self.connect_calls.get("kick"), self.read_settings

        def told(_ticket, event):                    # saved: Connect lines them up at once, not at its next look
            if event == "saved" and kick is not None:
                bridge.run_in_worker(lambda: kick(read_settings() or {}))
        self._give(strings.NEEDS_PICKED.format(book=title), (audio_id,),
                   lambda t: writer.pick_audiobook(audio_id, epub, label=t, **({"replace": True} if replace else {})),
                   told=told)

    def _audiobook_folder(self, title, epub=None):
        """*A folder on your computer…*: the folder picked becomes a library folder (+ Add's *read it where it is*,
        `Adder.read_folder`) and the audiobook in it is this book's (Kura-AB4, Mattias 3.0.6: its look paired it only
        when its names said so — else it sat in New arrivals): its look pairs the one it finds there with `epub`'s book
        at its take-in, whatever its names (`sources.scan`'s `book`); one already in your library is picked for it
        (`_pick_audiobook`, its toast's Undo) — the read's answer says which (`Adder._audiobooks_said`)."""
        adder = getattr(self.win, "adder", None)
        if adder is None:
            return
        from app.qt import windows                       # (Fresh-U row 11: never the program's own folder)
        folder = self.pick_folder(strings.NEEDS_AUDIOBOOK_FOLDER_TITLE.format(book=title), windows.content_folder())
        book = {"epub": epub, "title": title} if epub else None
        if folder and adder.read_folder(folder, book=book):
            self._say(strings.NEEDS_AUDIOBOOK_READING.format(name=os.path.basename(os.path.normpath(folder)),
                                                             book=title))

    def _audiobook_file(self, title, epub=None):
        """Kura-AB5 *An audio file on your computer…* (Sonic's yes, 11-20 report: a folder of several audiobooks' loose
        files gave none): the audiobook the picked file belongs to is this book's — its folder read as *A folder…*
        reads it (`Adder.read_folder`, the book's word with the file: `sources.scan`'s `book["file"]`), and only the
        audiobook holding that file joins, whatever its names; one already in your library — alone, or with another
        book — is picked for it (`_pick_audiobook`, its toast's Undo; `Adder._audiobooks_said`)."""
        adder = getattr(self.win, "adder", None)
        if adder is None or not epub:
            return
        from app.qt import windows                       # (Fresh-U row 11: never the program's own folder)
        path = self.pick_file(strings.NEEDS_AUDIOBOOK_FILE_TITLE.format(book=title), windows.content_folder())
        if not path:
            return
        path = os.path.abspath(path)
        if adder.read_folder(os.path.dirname(path), book={"epub": epub, "title": title, "file": path}):
            self._say(strings.NEEDS_AUDIOBOOK_READING.format(name=os.path.basename(path), book=title))

    def _do_no_audiobook(self, entry, _line):
        answer, kick, lang, read_settings = (self.connect_calls["book_audiobook"], self.connect_calls.get("kick"),
                                             self.language, self.read_settings)
        need_id = entry.data["need_id"]

        def run():
            ok = answer(lang, need_id)
            if ok and kick is not None:
                kick(read_settings() or {})
            return ok

        def done(ok):
            if not ok:
                self._stays("no_audiobook", entry)
            self._connect_done(strings.NEEDS_NO_AUDIOBOOK if ok else strings.NEEDS_MINE_ANYWAY_NOT)
        self._press("no_audiobook", entry, run, then=done)

    # Kura-AB3 A2, cut down by AUDIO-FILL (PROVISIONAL): a book paired after some of its cards were made — its line-up
    def _do_add_audio(self, entry, _line):
        """*Line it up*: `actions.add_audio` on a worker — its first part's *Mine now* (the job lines the book up), or,
        lined up already, Card sound's *Add sound* (`card_sound.press`: it kicks Connect itself) and its toast's Undo
        (`card_sound.press_undo`, on a worker too). A "couldn't" leaves the line, pressed again it asks again."""
        add = self.connect_calls["add_audio"]
        lang, read_settings, need_id = self.language, self.read_settings, entry.data["need_id"]

        def run():
            return add(lang, need_id, read_settings() or {})

        def done(got):
            if not (got or {}).get("ok"):
                self._stays("add_audio", entry)
            self.refresh()
            if (got or {}).get("line_up") is not None:  # ... and once more should nobody read the ask (its Undo)
                QTimer.singleShot((runner_unread_s() + 5) * 1000, lambda: self._alive() and self.refresh())
            audio_added(self.win, got, self._say, self.connect_calls["add_sound_undo"], lang,
                        read_settings, self._failed)
        self._press("add_audio", entry, run, then=done)

    # Michi-AB Stage B (AB-Q2): the speech model's one question, Connect's (on a worker; Connect kicked after)
    def _do_get_speech_model(self, entry, _line):
        self._speech_model(entry, True)

    def _do_no_speech_model(self, entry, _line):
        self._speech_model(entry, False)

    def _speech_model(self, entry, yes):
        answer, kick, lang, read_settings = (self.connect_calls["speech_model"], self.connect_calls.get("kick"),
                                             self.language, self.read_settings)
        need_id = entry.data["need_id"]
        name = "get_speech_model" if yes else "no_speech_model"

        def run():
            ok = answer(lang, need_id, yes)
            if ok and kick is not None:
                kick(read_settings() or {})
            return ok

        def done(ok):
            if not ok:
                self._stays(name, entry)
            self._connect_done((strings.NEEDS_SPEECH_YES if yes else strings.NEEDS_SPEECH_NO) if ok else
                               strings.NEEDS_MINE_ANYWAY_NOT)
        self._press(name, entry, run, then=done)

    # T6: a source folder that is gone
    def _do_find_folder(self, entry, _line):
        """*Find its new folder…*: the picker (where its episodes are read now, else the folder above where it was),
        then the looks read the folder picked and join the old folder's episodes there (MV-1's one rule) — its arc
        turns until they answer. An episode joined: the old folder stops being read, through the writer (the toast's
        Undo). Nothing joined, refused, failed or put off: the bar says why, nothing stops, the card stays."""
        data = entry.data
        if qpress.live(self.win, self._press_key("find_folder", entry)):
            return                                   # P5-A1: its Find (or Stop) is under way — no second picker
        looks = getattr(self.win, "looks", None)
        found = data.get("found_in") or ()
        start = found[0] if found else os.path.dirname(os.path.normpath(data["path"]))
        folder = self.pick_folder(strings.NEEDS_FIND_TITLE.format(name=data["name"]), start)
        if not folder:
            return
        folder = os.path.normpath(folder)
        if looks is None:
            self._say(strings.NEEDS_FIND_CLOSED)
            return
        key = self._press_key("find_folder", entry)
        p = qpress.begin(self._control("find_folder", entry), key, win=self.win, goes=True)
        if p is None:
            return
        relay = bridge.Relay(self.win)

        def answered(answer):
            relay.deleteLater()
            stops = self._found(entry, folder, answer or {})
            if p.live():
                qpress.end(p, self.win, failed=bool((answer or {}).get("refused")))
            if not stops:
                self._stays("find_folder", entry)    # the card stays: pressed again, it asks again
        relay.said.connect(answered)
        if not looks.find_new_folder(data["root"], folder, relay.call, language=data.get("language")):
            relay.deleteLater()
            qpress.end(p, self.win, failed=True)
            self._stays("find_folder", entry)
            self._say(strings.NEEDS_FIND_CLOSED)

    def _found(self, entry, folder, answer):
        """The looks' answer to *Find its new folder…* (the window's thread) -> True when the old folder is stopped."""
        from app import sources
        name = entry.data["name"]
        left = answer.get("language") not in (None, getattr(self.win, "language", None))   # a library left since
        if _find_none(answer):
            self._say(answer["refused"])             # T6 option 2: none of its files there — the folder isn't read
        elif answer.get("refused"):
            self._say(strings.NEEDS_FIND_REFUSED.format(folder=folder, why=answer["refused"]))
        elif answer.get("failed"):
            self._say(strings.NEEDS_FIND_FAILED.format(folder=folder, why=answer["failed"]))
        elif answer.get("later"):
            self._say(strings.NEEDS_FIND_LATER.format(folder=folder))
        elif answer.get("state") == sources.REACHED:     # (each answer that joined nothing says the folder picked
            self._say(strings.NEEDS_FIND_BACK.format(folder=folder, name=name))     # is read now: Sonic, 2026-10-25)
        elif answer.get("state") == sources.AWAY:
            self._say(strings.NEEDS_FIND_AWAY.format(folder=folder, name=name))
        elif answer.get("stop"):
            n = int(answer.get("joined") or 0)
            text = strings.NEEDS_FIND_JOINED_ONE.format(name=name, folder=folder) if n == 1 else \
                strings.NEEDS_FIND_JOINED.format(name=name, folder=folder, n=n)
            if left:                                 # that library's writer is gone — its card asks again there
                self._say(strings.NEEDS_FIND_JOINED_LEFT.format(name=name, folder=folder))
                return False
            return self._stop(entry, text)
        elif answer.get("dropped"):                  # T6 option 2: read, none of them there: not read any more —
            show = (entry.data.get("shows") or (name,))[0]     # what its look took in waits in New arrivals (IK2-9)
            n = int((answer.get("result") or {}).get("added") or 0)
            self._say(strings.NEEDS_FIND_DROPPED_ARRIVALS.format(folder=folder, show=show, n=n) if n > 1 else
                      strings.NEEDS_FIND_DROPPED_ARRIVAL.format(folder=folder, show=show) if n == 1 else
                      strings.NEEDS_FIND_DROPPED.format(folder=folder, show=show))
        else:
            show = (entry.data.get("shows") or (name,))[0]
            self._say(strings.NEEDS_FIND_NONE.format(folder=folder, show=show))
        return False

    def _do_stop_reading(self, entry, _line):
        """*Stop reading it*: the writer's `stop_reading` — its toast (*· saving…* until it lands) with Undo; the card
        goes with the folders' next listing (`drag._sources_stopped`). Nothing while its Find is under way (A-5)."""
        if qpress.live(self.win, self._press_key("stop_reading", entry)):
            return
        n, name = entry.data["items"], entry.data["name"]
        text = strings.NEEDS_STOPPED_READING_ONE.format(name=name) if n == 1 else \
            strings.NEEDS_STOPPED_READING.format(name=name, n=n) if n else \
            strings.NEEDS_STOPPED_READING_NONE.format(name=name)
        self._stop(entry, text)

    def _stop(self, entry, text):
        """The gone folder `entry` no longer read, through the window's writer (one Undo), once per card -> True when
        it was given. B14 (alpha 4): Settings' one rule (`settings_sources.give_stop`) — the looks let it go first (a
        look reading it stops between files), and read it again on its Undo, or when it is refused."""
        from app.qt import settings_sources
        root, language = entry.data["root"], entry.data.get("language") or self.language
        if root in self._stopping:
            return True                              # given already: the card goes with its listing

        def told(_ticket, event):                    # undone, refused or let go unsaved — it can be asked again
            if event in ("undone", "refused", "ended"):
                self._stopping.discard(root)
        self._stopping.add(root)
        if settings_sources.give_stop(self.win, root, text, language, told=told) is None:
            self._stopping.discard(root)
            return False
        return True

    # a6 settings import (SI-3): a video folder the imported settings name isn't on this PC
    def _do_find_settings_folder(self, entry, _line):
        """*Find it…*: the folder picked takes the missing one's place in Connect's video folders (every language
        naming it); the card goes at once (the service's `get` holds the change before it is written)."""
        old = entry.data["path"]
        folder = self.pick_folder(strings.NEEDS_SETTINGS_FOLDER_TITLE, os.path.dirname(os.path.normpath(old)))
        if folder:
            self._settings_folder(old, os.path.normpath(folder), strings.NEEDS_SETTINGS_FOLDER_FOUND)

    def _do_drop_settings_folder(self, entry, _line):
        """*Stop looking there*: the missing folder out of Connect's video folders; nothing on disk is touched."""
        self._settings_folder(entry.data["path"], None, strings.NEEDS_SETTINGS_FOLDER_DROPPED)

    def _settings_folder(self, old, new, said):
        from app.services.settings import thaw
        settings = self.win.services.settings
        settings.set(settings_io.folder_change(thaw(settings.get()), old, new))
        self._say(said.format(folder=new or old))
        self.refresh()

    def _do_keep_waiting(self, entry, _line):
        """*Keep waiting*: hidden until the folder is back (the offline line's dismissal, the shell's)."""
        keep = getattr(self.win, "keep_waiting_for", None)
        if qpress.live(self.win, self._press_key("keep_waiting", entry)):
            return                                   # A-5: its Find is under way
        if keep is not None:
            keep([entry.data["path"]])
            self._say(strings.NEEDS_KEEP_WAITING.format(name=entry.data["name"]))

    # alpha 4 D2: every card's ⋯ — *Not now* (until tomorrow) and *Stop asking* (with Undo); a line for many's "for all"
    def _emptied(self):
        """A5K-2: the reader's note that the library folder held none of the record's files (`LibraryReader.emptied`),
        or None."""
        emptied = getattr(getattr(self.win.services, "library", None), "emptied", None)
        try:
            return emptied() if callable(emptied) else None
        except Exception:
            return None

    def more_entries(self, entry):
        """The ⋯'s entries for `entry` -> [name]: a card's *Not now* · *Stop asking*; a line for many's *Not now for
        all* (when it isn't one of its buttons) · *Stop asking for all*."""
        if not service.later_offered(entry):
            return []
        if entry.kind == service.BULK:
            return [n for n in ("later_all", "stop_all") if n not in entry.actions]
        return ["later", "stop_asking"]

    def more_menu(self, entry, control=None):
        """The ⋯ pressed: a plain menu in the theme's style (Esc closes it), each entry's tip shown -> the menu."""
        from PyQt6.QtCore import QPoint
        from PyQt6.QtGui import QAction
        from app.qt import drag
        m = drag.list_menu(self.cards, entry.title)
        for name in self.more_entries(entry):
            label, tip = strings.NEEDS_ACTIONS[name]
            act = QAction(label, m)
            act.setToolTip(tip)
            act.setProperty("action", name)
            act.triggered.connect(lambda _c=False, n=name, e=entry: self.act(n, e))
            m.addAction(act)
        self.last_menu = m
        if control is not None and control.isVisible():      # under the ⋯, its right edge on the ⋯'s
            m.popup(control.mapToGlobal(QPoint(control.width() - m.sizeHint().width(), control.height())))
        return m

    def _covered(self, entry):
        """The cards a line for many answers (its `keys`), and the line itself."""
        return tuple((entry.data or {}).get("keys") or ()) + (entry.key,)

    def _do_later(self, entry, _line):
        self._hide(service.own_keys(entry), service.put_off, strings.NEEDS_LATER_ONE, later=True)

    def _do_stop_asking(self, entry, _line):
        self._hide(service.own_keys(entry), service.stop_asking, strings.NEEDS_STOPPED_ONE)

    def _do_keep_old(self, entry, _line):
        """A5K-2 *Keep my old library*: the card off for good (*Stop asking*'s write, its toast with Undo)."""
        self._hide((entry.key,), service.stop_asking, strings.NEEDS_KEPT_OLD)

    def _do_later_all(self, entry, _line):
        keys = self._covered(entry)
        self._hide(keys, service.put_off, strings.NEEDS_LATER_N.format(n=len(keys) - 1), later=True)

    def _do_stop_all(self, entry, _line):
        keys = self._covered(entry)
        self._hide(keys, service.stop_asking, strings.NEEDS_STOPPED_N.format(n=len(keys) - 1))

    def _hide(self, keys, write, said, later=False):
        """*Not now* / *Stop asking*: the cards off the page at the press (one frame — no pending mark), the seen file
        written on a worker (its one writer), a toast with Undo. A write that fails puts them back and says why."""
        day = service._today() if later else None
        for k in keys:
            self._hidden_now[k] = day
            self._landed.pop(k, None)               # (its write still to land)
        self._paint()

        def landed(_n):
            for k in keys:
                if k in self._hidden_now:
                    self._landed[k] = self._asked + 1     # the next gather reads it (one running now: its again)
            if self._alive():
                self.refresh()

        def failed(info):
            for k in keys:
                self._hidden_now.pop(k, None)
            if self._alive():
                self._paint()
            self._failed(info)
        self._seen_write(write, keys, landed, failed)
        self.win.toasts.show(said, undo=lambda: self._ask_again(keys))

    def _ask_again(self, keys):
        """Undo: the cards asked again — back at once while the page still holds them, and in the seen file (after
        the write it undoes: A4A-8)."""
        for k in keys:
            self._hidden_now.pop(k, None)
            self._landed.pop(k, None)
        self._paint()
        self._seen_write(service.ask_again, keys, lambda _n: self._alive() and self.refresh(), self._failed)

    def _seen_write(self, write, keys, then, failed):
        """(A4A-8) `write(language, keys)` on a worker after every seen-file write pressed before it — *Not now*,
        *Stop asking* and their Undo, one queue in the order pressed (the pool runs jobs side by side: an Undo that
        ran first found nothing to undo, then its write hid the card); `then(n)` / `failed(info)` on this thread."""
        self._seen_jobs.append((write, self.language, list(keys), then, failed))
        if len(self._seen_jobs) == 1:
            self._seen_next()

    def _seen_next(self):
        if not self._seen_jobs:
            return
        write, lang, keys, then, failed = self._seen_jobs[0]

        def finish(callback, value):
            self._seen_jobs.popleft()
            try:
                callback(value)
            finally:
                self._seen_next()
        bridge.run_in_worker(write, lang, keys, then=lambda n: finish(then, n),
                             failed=lambda info: finish(failed, info))

    # K1: the library mostly gone — *Start fresh* (Settings' own sheet: Sort again first; Fresh library 3.0.1)
    def _do_start_fresh(self, entry, _line):
        """*Start fresh*: Settings' one sheet (`settings_sources.open_fresh`, *Sort my library again* first, no
        known-words box: Q3), open at once; its press acts over the window (`settings_sources.act`: the load screen
        and the sort screen, or Start over's restart) — the old library in one dated backup, never deleted. Esc, Back
        or a click outside closes it, nothing done; the card goes with the fresh library's view."""
        from PyQt6 import sip
        from app.qt import settings_sources
        if getattr(self.win, "looks", None) is None:
            self._say(strings.NEEDS_FIND_CLOSED)
            return
        sheet = getattr(self, "confirming", None)
        if sheet is not None and not sip.isdeleted(sheet) and sheet.answer is None:
            return                                   # one sheet: the press that opened it is still up

        def closed():
            self.confirming = None
        self.confirming = settings_sources.open_fresh(self.win, self.win, first="sort", done=closed)

    # Connect's entries (each on a worker; the window never makes Connect's ledger)
    def _do_mine_anyway(self, entry, _line):
        mine, kick, lang, read_settings = (self.connect_calls["mine_anyway"], self.connect_calls.get("kick"),
                                           self.language, self.read_settings)
        need_id = entry.data["need_id"]

        def run():
            ok = mine(lang, need_id)
            if ok and kick is not None:
                kick(read_settings() or {})
            return ok
        def done(ok):
            if not ok:
                self._stays("mine_anyway", entry)
            self._connect_done(strings.NEEDS_MINE_ANYWAY if ok else strings.NEEDS_MINE_ANYWAY_NOT)
        self._press("mine_anyway", entry, run, then=done)

    def _do_check_again(self, entry, _line):
        """Kantan-B2 (AUDIT B4): *Not timed*'s *Check again* — the row's own (`actions.check_again`: the subtitle beside
        its video read first, the job queued) for its episode, on a worker, then Connect kicked; the card goes. Nothing
        to check again any more: said, the card stays."""
        check, kick, lang, read_settings = (self.connect_calls["check_again"], self.connect_calls.get("kick"),
                                            self.language, self.read_settings)
        item_id = entry.data.get("item_id")

        def run():
            ok = item_id is not None and check(lang, item_id)
            if ok and kick is not None:
                kick(read_settings() or {})
            return ok

        def done(ok):
            if not ok:
                self._stays("check_again", entry)
            self._connect_done(strings.NEEDS_CHECK_AGAIN if ok else strings.CHECK_AGAIN_NOTHING)
        self._press("check_again", entry, run, then=done)

    def _do_skip_words(self, entry, _line):
        """Michi-RM3: *Skip this word* — those words left out for good (`actions.skip_refused`), the part's other cards
        filled at Connect's next look (kicked); the card goes. Nothing to skip any more: said, the card stays."""
        skip, kick, lang, read_settings = (self.connect_calls["skip_words"], self.connect_calls.get("kick"),
                                           self.language, self.read_settings)
        need_id, wait = entry.data["need_id"], entry.data.get("wait")

        def run():
            ok = skip(lang, need_id)
            if ok and wait:                     # NEEDS-LATE: a refused ⇄'s word: nothing of it waits any more
                service.answer(lang, [wait])
            if ok and kick is not None:
                kick(read_settings() or {})
            return ok

        def done(ok):
            if not ok:
                self._stays("skip_words", entry)
            self._connect_done(strings.NEEDS_SKIPPED if ok == "on" else strings.NEEDS_SKIPPED_OWES if ok
                               else strings.NEEDS_SKIPPED_NOT)       # (review r2 N1: never "made next" untrue)
        self._press("skip_words", entry, run, then=done)

    def _do_ask_hato(self, entry, _line):
        backfill, lang, read_settings = self.connect_calls["ask_hato"], self.language, self.read_settings
        self._press("ask_hato", entry, lambda: backfill(lang, read_settings() or {}),
                    then=lambda _s: self._connect_done(strings.NEEDS_ASKED_HATO), goes=False)

    def _do_update_miner(self, entry, _line):
        """Michi-U: *Update* on Anki Miner's line — asked first in the window (the wizard's words: nothing is
        downloaded before the yes), then `_update_miner`."""
        from app.qt import confirm
        from app.qt import wizard_strings as W
        version = (entry.data or {}).get("version") or ""
        self.confirming = confirm.ask(
            self.win, strings.NEEDS_UPDATE_MINER_ASK.format(version=version),
            W.install_body((entry.data or {}).get("reimport"), (entry.data or {}).get("again")), W.INSTALL_ASK_YES,
            W.install_yes_tip((entry.data or {}).get("reimport")), no=W.INSTALL_ASK_NO, no_tip=W.INSTALL_ASK_NO_TIP,
            on_answer=lambda yes: yes and self._update_miner(entry))

    def _update_miner(self, entry):
        """Surasura's own install route on a worker (`anki_miner_setup.install_as_job`: the approved release, checked
        by its sha256, its installer opened and waited for; the bar lists it with its Cancel), then the update followed
        (`setup.follow_install`, forced: the checks run again and Connect is kicked — it starts on the waiting titles).
        The arc turns until the route ends; the line goes once Anki Miner is updated (the page gathers again); the bar
        says how it ended."""
        registry = getattr(getattr(self.win, "services", None), "registry", None)
        lang, read_settings, cancel = self.language, self.read_settings, threading.Event()
        said = bridge.Relay(self.win)
        said.said.connect(self.win.say)

        def run():
            from app.connect import am_release, setup
            from app.qt import first_run
            from app.services import anki_miner_setup as route
            from app.services.settings import thaw
            settings = thaw(read_settings() or {})
            result = route.install_as_job(registry, lambda _done, _total: None, cancel, lambda _r: None,
                                          confirm=lambda: True)          # (asked above, before any byte)
            rebuilds = False
            if result == route.INSTALLER_CLOSED:
                rebuilds = route.begin_rebuild(settings)
                setup.follow_install(settings, lang, force=True, kick=not rebuilds)
            if rebuilds:                # the recommended ones made ready in this press; Connect goes on at its end
                first_run.rebuild_dictionaries(said.call, registry, settings, lang)
                return None                             # (said there, and how it ends)
            version = am_release.installed()
            updated = am_release.known(version) and am_release._key(version) >= am_release._key(am_release.APPROVED)
            # AM-DICT: what is still the learner's to press, read once it's updated
            left = None if not updated else strings.NEEDS_MINER_UPDATED_REIMPORT if am_release.reimports() else \
                strings.NEEDS_MINER_UPDATED_SETUP if am_release.reimports(own=False) else strings.NEEDS_MINER_UPDATED
            return result, left

        def done(answer):
            from app.qt import wizard_strings as W
            if answer is not None:
                result, updated = answer
                self._say(updated or {
                    "busy": strings.NEEDS_MINER_BUSY, "opened-releases": W.INSTALL_OPENED,
                    "cancelled": W.INSTALL_STOPPED}.get(
                    result, strings.NEEDS_MINER_NOT_UPDATED))
            self.refresh()
        self._press("update_miner", entry, run, then=done, goes=False)

    def _do_finish_miner_setup(self, entry, _line):
        """AM-DICT: *Finish its setup* where the cards wait: the setup page's own press
        (`anki_miner_setup.finish_setup_as_job`: the bar lists it, its words how it ended), on a thread of its own as
        there (it may outlive the window). The episodes that waited go on by themselves. A deck or note type to
        choose: the setup page opens at its choice."""
        from app.qt import wizard_strings as W
        from app.services import anki_miner_setup as route
        from app.services.settings import thaw
        settings = thaw(self.read_settings() or {})
        p = qpress.begin(self._control("finish_miner_setup", entry), self._press_key("finish_miner_setup", entry),
                         win=self.win)
        if p is None:
            return                                      # one is live
        services, language = getattr(self.win, "services", None), self.language
        registry, save = getattr(services, "registry", None), getattr(getattr(services, "settings", None), "set", None)

        def ended(answer):
            result, detail = answer
            qpress.end(p, self.win, failed=result in (route.SETUP_FAILED, route.BUSY, "missing"))
            if not self._alive():
                return
            if result == route.ASK:
                from app.qt import first_run
                wiz = first_run.open_again(self.win, page="cards") if language == self.language else None
                if wiz is not None:
                    wiz.pages[4].show_ask(detail)
                detail = (detail or {}).get("said") or ""
            detail = detail or ""
            if detail and result in (route.SET_UP, route.ASK, route.BUSY):
                detail = " " + detail
            self._say(W.SETUP_SAID.get(result, "").format(detail=detail))
            self.refresh()
        relay = bridge.Relay(self)
        relay.said.connect(ended)

        def run():
            try:
                relay.call(route.finish_setup_as_job(registry, settings, language, save=save))
            except Exception as e:
                relay.call((route.SETUP_FAILED, str(e)))
        window_idle.thread(run, name="anki-miner-setup", tier=window_idle.T1).start()

    def _do_open_miner(self, entry, _line):
        """AM-DICT: *Open Anki Miner* for the learner's own dictionaries — its window started on a worker, never a
        second one beside an open one (Disc-T1). The card goes by itself once they are re-imported."""
        read_settings, found = self.read_settings, {}

        def target():
            from app.connect import anki_miner
            found["open"] = anki_miner.window_open()
            return None if found["open"] else anki_miner.find(read_settings() or {})

        def then(opened):
            self._say(strings.NEEDS_MINER_OPENED if opened else strings.NEEDS_MINER_IS_OPEN if found.get("open")
                      else strings.NEEDS_MINER_NOT_OPENED.format(why=strings.NEEDS_MINER_NOT_FOUND))
        qpress.open(self.win, target, control=self._control("open_miner", entry),
                    key=self._press_key("open_miner", entry), then=then,
                    failed=lambda info: self._say(strings.NEEDS_MINER_NOT_OPENED.format(why=info[0])))

    # Michi-NS (3.0.1, SPEC no-subs §3, §7.3): videos with no subtitle
    def _do_make_from_audio(self, entry, line):
        """*Make them from the audio* on a show's line: Anki Miner asked on a worker whether it can listen now
        (`_subs_ready`); its speech model missing, asked once in the window (nothing downloaded before the yes); then
        `_make_subs`. The arc turns from the press to the end."""
        from app.qt import confirm
        ids = tuple(((entry.data or {}).get("shows") or {}).get(line.key) or ()) if line is not None else ()
        if not ids:
            return
        lang, read_settings = self.language, self.read_settings

        def ready(answer):
            if answer == "ready":
                self._make_subs(entry, line, ids, install=False)
            elif answer == "no_model":
                self.confirming = confirm.ask(
                    self.win, strings.NEEDS_SUBS_MODEL_ASK, strings.NEEDS_SUBS_MODEL_BODY, strings.NEEDS_SUBS_MODEL_YES,
                    strings.NEEDS_SUBS_MODEL_YES_TIP, no=strings.NEEDS_SUBS_MODEL_NO,
                    no_tip=strings.NEEDS_SUBS_MODEL_NO_TIP,
                    on_answer=lambda yes: yes and self._make_subs(entry, line, ids, install=True))
            else:
                self._say(strings.NEEDS_SUBS_NO_MINER if answer == "no_miner" else strings.NEEDS_SUBS_BUSY)
        self._press("make_from_audio", entry, lambda: self.subs_ready(lang, read_settings() or {}), line=line,
                    then=ready, goes=False)

    def _make_subs(self, entry, line, ids, install):
        """The show's subtitles made on a worker as ONE job in the bottom bar (its Cancel stops the episode under way:
        Anki Miner keeps nothing of it; the ones done stay) — the speech model first after the yes (`install`). Each
        episode's row lights up as it's filled (the store's feed); the bar says how it ended."""
        registry = getattr(getattr(self.win, "services", None), "registry", None)
        lang, read_settings, cancel = self.language, self.read_settings, threading.Event()
        title = line.label or ""
        make = self.make_subs

        def done(got):
            got = got or {}
            if got.get("model_failed"):
                self._say(strings.NEEDS_SUBS_MODEL_FAILED.format(why=got["model_failed"]))
            elif got.get("made"):
                self._say(strings.NEEDS_SUBS_MADE_ONE if got["made"] == 1 else
                          strings.NEEDS_SUBS_MADE.format(n=got["made"]))
            elif cancel.is_set():
                self._say(strings.NEEDS_SUBS_STOPPED)
            elif got.get("no_miner"):
                self._say(strings.NEEDS_SUBS_NO_MINER)
            elif got.get("busy") or got.get("no_model"):
                self._say(strings.NEEDS_SUBS_BUSY)
            elif got.get("no_speech") or got.get("unreadable"):
                self._say(strings.NEEDS_SUBS_NONE.format(why=strings.NEEDS_SUBS_NO_SPEECH))
            else:
                self._say(strings.NEEDS_SUBS_FAILED)
            if got.get("beside_refused"):
                self._say(strings.NEEDS_SUBS_BESIDE)
            self.refresh()
        self._press("make_from_audio", entry, lambda: make(registry, lang, ids, read_settings() or {}, title, install,
                                                           cancel), line=line, then=done, goes=False)

    # 06 (manga): a volume that is only its page images
    def _do_read_pages(self, entry, line):
        """*Read its pages* on a volume's line: asked on a worker what it meets (`_pages_pressed`). Anki Miner's page
        reader or its reading models missing: asked once in the window (nothing downloaded before the yes); then
        `_read_pages`. The library is the press's to the end, whatever is shown meanwhile."""
        from app import manga_pages
        from app.qt import confirm
        volume = ((entry.data or {}).get("paths") or {}).get(line.key) if line is not None else None
        held = next((v for v in self.manga if v["path"] == volume), None)
        if held is None or line.key in self.reading:     # a card of the library left, on screen until the next gather;
            return                                       # or read now, its card made again since (another press's key)
        lang, read_settings, root = self.language, self.read_settings, held.get("root")
        asks = {manga_pages.NO_READER: (strings.NEEDS_PAGES_ASK, strings.NEEDS_PAGES_BODY, strings.NEEDS_PAGES_YES,
                                        strings.NEEDS_PAGES_YES_TIP),
                manga_pages.NO_MODELS: (strings.NEEDS_PAGES_MODELS_ASK, strings.NEEDS_PAGES_MODELS_BODY,
                                        strings.NEEDS_PAGES_MODELS_YES, strings.NEEDS_PAGES_MODELS_YES_TIP)}

        def met(answer):
            if line.key in self._hidden_now:                 # its ✕ pressed meanwhile
                return
            if answer == manga_pages.READY:
                self._read_pages(entry, line, volume, lang, root)
            elif answer in asks:
                self.confirming = confirm.ask(
                    self.win, *asks[answer], no=strings.NEEDS_PAGES_NO, no_tip=strings.NEEDS_PAGES_NO_TIP,
                    on_answer=lambda yes: yes and self._read_pages(entry, line, volume, lang, root, yes=answer))
            else:
                self._say({manga_pages.BUSY: strings.NEEDS_PAGES_BUSY,
                           manga_pages.BY_HAND: strings.NEEDS_PAGES_BY_HAND}.get(answer, strings.NEEDS_PAGES_NO_READER))
        self._press("read_pages", entry, lambda: self.pages_pressed(lang, read_settings() or {}), line=line, then=met,
                    goes=False)

    def _read_pages(self, entry, line, volume, lang, root, yes=None):
        """The volume (of the library `lang`, its source `root`) read on a worker as ONE job in the bottom bar (its
        Cancel stops it), with the download said `yes` to first. Done: its source folder looked at once its `.mokuro` has settled (`sources.SETTLE_S`: a
        file just written waits), so it comes in with nothing pressed; the bar says how it ended."""
        registry = getattr(getattr(self.win, "services", None), "registry", None)
        read_settings, cancel = self.read_settings, threading.Event()
        title, run, relay = line.label or "", self.read_pages, bridge.Relay(self)
        last = [None]

        def says(now):
            """The volume's row says what runs — nothing more once it stops, or is over."""
            if self.reading.get(line.key) is held and held["read"] is None and not cancel.is_set() and self._alive():
                what, pct = now
                held["says"] = (strings.NEEDS_PAGES_ROW if pct is None else strings.NEEDS_PAGES_ROW_PCT).format(
                    title=title, what=what, pct=pct)
                self.cards.say_line(line.key)

        def on_row(what, pct):                       # (the worker's: each step told once)
            if last[0] != (what, pct):
                last[0] = (what, pct)
                relay.call(last[0])

        def over(read=False):
            if read:                                 # its text is there: said so until the next gather finds it
                held["says"] = strings.NEEDS_PAGES_ROW.format(title=title, what=strings.NEEDS_PAGES_ROW_IN)
                held["read"] = self._asked + 1
            else:
                self.reading.pop(line.key, None)
            relay.deleteLater()
            if held["stop"] is not None:
                qpress.end(held["stop"], self.win)
            if self._alive():
                self.cards.say_line(line.key)

        def broke(info):
            over()
            self._failed(info)

        def done(got):
            from app.services import view_rows
            got = got or {}
            over(read=bool(got.get("done") or got.get("has_text")))
            lost = view_rows.pages_said(got.get("pages_failed"))
            if got.get("done"):
                self._say(strings.NEEDS_PAGES_DONE_LOST.format(title=title, lost=lost) if lost else
                          strings.NEEDS_PAGES_DONE.format(title=title))
            elif got.get("not_installed") or got.get("failed"):
                self._say(strings.NEEDS_PAGES_NOT_INSTALLED.format(why=got["not_installed"]) if got.get("not_installed")
                          else strings.NEEDS_PAGES_FAILED.format(title=title, why=got["failed"]))
            else:
                self._say(next((words for said, words in (
                    ("stopped", strings.NEEDS_PAGES_STOPPED), ("busy", strings.NEEDS_PAGES_BUSY),
                    ("has_text", strings.NEEDS_PAGES_HAS_TEXT), ("gone", strings.NEEDS_PAGES_GONE),
                    ("no_miner", strings.NEEDS_PAGES_NO_MINER)) if got.get(said)),
                    strings.NEEDS_PAGES_NO_READER).format(title=title))
            if got.get("done") or got.get("has_text") or got.get("gone"):
                self._look_soon(root, lang)
            self.refresh()
        from app import manga_pages
        held = {"says": None, "cancel": cancel, "stop": None, "read": None}
        relay.said.connect(says)
        if self._press("read_pages", entry, lambda: run(registry, lang, volume, read_settings() or {}, title, yes, cancel,
                                                        on_row), line=line, then=done, goes=False, failed=broke) is None:
            relay.deleteLater()
            return                                   # one is live
        self.reading[line.key] = held
        says((strings.NEEDS_PAGES_ROW_INSTALL if yes == manga_pages.NO_READER else strings.NEEDS_PAGES_ROW_READ, None))

    def _do_not_manga(self, _entry, line):
        """A row's ✕: this folder is no manga — never asked about again, its row off at the press (Undo on the toast)."""
        if line.key not in self.reading:
            self._hide((line.key,), service.stop_asking, strings.NEEDS_NOT_MANGA.format(title=line.label or ""))

    def _do_stop_pages(self, entry, line):
        """06: *Stop* on the row of a volume being read: the row says so at once, and its job is asked to end as from the
        bar's own *Stop*."""
        from app import manga_pages
        held = self.reading.get(line.key)
        if held is None or held["read"] is not None or held["cancel"].is_set():
            return
        held["cancel"].set()
        held["says"] = strings.NEEDS_PAGES_ROW.format(title=line.label or "", what=strings.NEEDS_PAGES_ROW_STOPS)
        self.cards.say_line(line.key)
        held["stop"] = qpress.begin(self._control("stop_pages", entry, line), self._press_key("stop_pages", entry, line.key),
                                    win=self.win)
        registry = getattr(getattr(self.win, "services", None), "registry", None)
        for job in registry.live(manga_pages.JOB_KIND) if registry is not None else ():
            registry.cancel(job.id)                  # (one volume at a time: this one's)

    def _look_soon(self, root, language):
        """One quick look of the source `root`, once a file written just now is old enough to be taken in."""
        from app import sources
        looks = getattr(self.win, "looks", None)
        if root is not None and hasattr(looks, "look_at"):
            QTimer.singleShot(int((sources.SETTLE_S + 1) * 1000), lambda: looks.look_at(root, language, full=False))

    def _do_find_with_hato(self, entry, _line, press="find_with_hato", language="ja"):
        """*Find them with hato* (NS-2: the one press, the first time): its card's library's yes kept
        (`no_subs.setting`: the action names the library — Zh-H — never the page's library of the moment, which a switch
        changes before the old cards go), through the settings service; Surasura's tools entry written again (hato's
        `register` listed: Q3), then a look — after it the waiting videos go to hato on its own worker, after
        the look's track fill (`SourceLooks._ask_hato`)."""
        from app import no_subs
        settings = self.win.services.settings
        settings.set({no_subs.setting(language): True})
        looks = getattr(self.win, "looks", None)
        read_settings = self.read_settings

        def run():
            from app import tools_entry
            from app.services.settings import thaw
            settings.flush(10.0)                    # SUBS-ASK: hato's run reads the yes from the file
            try:
                tools_entry.refresh(thaw(read_settings() or {}))
            except Exception as e:
                print(f"Needs you: Surasura's tools entry wasn't written again: {e!r}")
            return True

        def done(_ok):
            if "arrivals" in getattr(self.win.services, "paused", ()):     # Mado-PZ2: 届 paused holds hato's look
                self._say(strings.PAUSED_WAITS.format(what=strings.NEEDS_HATO_WAITS,
                                                      circle=strings.PAUSED_CIRCLE["arrivals"]))
            else:
                self._say(strings.NEEDS_HATO_ON)
                if hasattr(looks, "looked_for_again"):
                    looks.looked_for_again()        # SUBS-ASK: its rows say so now, the card waits for its answer
            if looks is not None and hasattr(looks, "asked"):
                looks.asked(refreshed=True)
            self.refresh()
        self._press(press, entry, run, then=done, goes=False)

    def _do_find_with_hato_zh(self, entry, line):
        """Zh-H: the Chinese library's *Find them with hato* (its own words; the same press)."""
        self._do_find_with_hato(entry, line, press="find_with_hato_zh", language="zh")

    def _do_open_anki(self, entry, _line):
        """A3W-6: *Open Anki* on the Anki line — Anki started on Connect's profile, on a worker; the line stays until
        Connect's next look finds it open (it goes by itself)."""
        def done(started):
            self._say(strings.NEEDS_ANKI_RUNNING if started == "running" else
                      strings.NEEDS_OPENING_ANKI if started else strings.NEEDS_ANKI_NOT_STARTED)
        self._press("open_anki", entry, self.connect_calls["open_anki"], self.read_settings() or {}, then=done,
                    goes=False)

    def _do_use_profile(self, entry, _line):
        """ANKI-PROFILE: *Use “B” from now on* — Connect works in the Anki profile the button names from now on
        (`setup.use_profile`, a worker: only while it is still the one open), Connect woken; the card goes with the
        gather after it, and what the new profile lacks is said."""
        name = entry.data["use_profile"]

        def done(got):
            say_profile(self.win, got, self._say)
            self.refresh()
        self._press("use_profile", entry, self.connect_calls["use_profile"], self.read_settings() or {},
                    self.language, name, then=done, goes=False)

    def _addon(self, card, box, entry):
        """Mado-N (Sonic 2026-10-31, MA-1 / MA-2): the Anki line while Anki is closed — or AnkiConnect missing — wears
        Mado-A's part: *Copy code* + the three steps where the one rule says (the entry's `steps`: `needs_addon`), and
        its watch, which takes the light look every few seconds while the card is on screen; its news (Anki answering,
        an Anki opened or closed) is `_anki_answered`'s."""
        data = entry.data or {}
        if entry.kind != service.ANKI_WAIT or not data.get("closed"):
            return
        if data.get("steps") or addon_steps.holding():   # 3.0.1: an install under way stays on its line (Anki closed)
            steps = addon_steps.AddonSteps(lambda text, tip: _small(card, text, tip), "sheetline", self._say, card,
                                           url=self._anki_url, checked=lambda: self._anki_answered(None),
                                           timer=addon_steps.ticker(self.win))
            steps.copy.setProperty("action", "copy_code")
            steps.set_unsure(data.get("steps") == "unsure")
            steps.want(bool(data.get("steps")))
            box.addWidget(steps)
            card.steps = steps
        watch = card.watch = addon_steps.Watch(card, addon_steps.ticker(self.win), self._anki_url, None)
        watch.answered = lambda w=watch: self._anki_answered(w.news)
        watch.arm(True, data.get("running"))

    def _anki_url(self):
        from app import anki_connect
        from app.services.settings import thaw
        return anki_connect.address(thaw(self.read_settings() or {}))

    def _anki_answered(self, news):
        """The watch's news: the entries read again (an Anki opened without AnkiConnect: the steps show; closed: they
        go). AnkiConnect answering (`news` True) also wakes Connect to look now (`kick`, as *Open Anki*'s own wait does:
        `open_anki.kick_when_open`) — its waiting episodes go, and the card with them, within seconds, never at its
        2-minute look."""
        kick, read_settings = self.connect_calls.get("kick"), self.read_settings
        if news is True:
            addon_steps.answered()                      # an install's done line goes: AnkiConnect is in
            if addon_steps.quiet_open():                # AC-4 A: Anki opened from that done line wakes nothing
                kick = None
        if news is True and kick is not None:
            from app.qt import applog
            bridge.run_in_worker(lambda: kick(read_settings() or {}), then=lambda _p: None,
                                 failed=lambda info: applog.log("needs", f"Connect wasn't woken: {info[0]!r}"))
        self.refresh()

    def _do_dismiss(self, entry, _line):
        dismiss, lang, wait = self.connect_calls["dismiss"], self.language, entry.data.get("wait")

        def run(need_ids):
            gone = dismiss(need_ids)
            if wait:                            # NEEDS-LATE: a failed ⇄'s card spoke for its waiting word: both put away
                service.answer(lang, [wait])
            return gone
        self._clear("dismiss", entry, run, entry.data.get("need_ids") or entry.data["need_id"],   # (several swaps': each)
                    said=strings.NEEDS_DISMISSED)

    def _connect_done(self, text):
        self._say(text)
        self.refresh()

    # P4.1's (hidden until hooked)
    def _do_make_cards(self, entry, _line):
        self.hooks["make_cards"](entry)

    def _do_try_again(self, entry, _line):             # Mattias #5: the rows' own ask (`mine_actions`)
        if entry.data.get("swap"):
            self._swap_again(entry)
            return
        self.hooks["try_again"](entry)

    def _swap_again(self, entry):
        """NEEDS-TRUE: *Try again* on a ⇄ whose new sentence couldn't be made — that one ⇄ sent again
        (`swap.send_again`), never a *Mine* of its whole episode; Connect kicked. The line stays until that try ends.
        Connect off: said, nothing asked."""
        off = getattr(getattr(self.win, "mine", None), "off", None)
        if off:
            self._say(off)
            return
        again, kick, lang, read_settings = (self.connect_calls["swap_again"], self.connect_calls.get("kick"),
                                            self.language, self.read_settings)

        def run():
            ok = again(lang, entry.data["need_id"])
            if ok and kick is not None:
                kick(read_settings() or {})
            return ok

        def done(ok):
            paused = "miner" in getattr(self.win.services, "paused", ())
            self._say(strings.MINE_NOTHING if not ok else strings.NEEDS_SWAP_AGAIN if not paused else
                      strings.PAUSED_WAITS.format(what=strings.MINE_WAITS, circle=strings.PAUSED_CIRCLE["miner"]))
        self._press("try_again", entry, run, then=done, goes=False)

    def _do_play_timing(self, entry, _line):
        """NEEDS-PLAY (Sonic, 12-04: to see a refused timing in his own player): *Play* — ▶'s press (`qpress.open`:
        its arc turns at once, the look and the open on a worker, a second press meanwhile does nothing) and ▶'s one
        opener (`screens.play_file`): the video Connect checked, with the subtitle it checked, from the first stretch
        tsubasa flagged (`play.timing_open`: the line's own words). A player that can't be told them opens it plainly
        and the bar says what to load and where to look; nothing to open: the bar says why (▶'s words). The card stays
        (look, then decide)."""
        from app.qt import screens
        from app.services import play
        services = getattr(self.win, "services", None)
        settings = services.settings.get() if services is not None else {}   # (frozen: read on the worker as it is)
        lang, item_id, say, found = self.language, entry.data.get("item_id"), entry.title, []

        def look():
            found.append(play.timing_open(lang, item_id, say))
            return found[0].video

        def opener(path):
            timing = found[0]
            found.append(screens.play_file(settings, path, "video", timing.subtitle, timing.start))

        def opened(path):
            timing = found[0] if found else None
            if path is None:
                self._say(strings.PLAY_FAILED.format(name=entry.data.get("label") or entry.title,
                                                     why=timing.why if timing else ""))
            elif timing.subtitle is None:                    # (told the start, or none named: nothing to add)
                self._say(strings.NEEDS_PLAY_NO_SUBTITLE if found[-1] or timing.start is None else
                          strings.NEEDS_PLAY_NO_SUBTITLE_AT.format(at=play.clock(timing.start)))
            elif not found[-1]:
                name = os.path.basename(timing.subtitle)
                self._say(strings.NEEDS_PLAY_PLAIN.format(subtitle=name) if timing.start is None else
                          strings.NEEDS_PLAY_PLAIN_AT.format(subtitle=name, at=play.clock(timing.start)))

        def failed(info):
            self._say(strings.PLAY_FAILED.format(name=entry.data.get("label") or entry.title, why=str(info[0])))
        qpress.open(self.win, look, control=self._control("play_timing", entry),
                    key=self._press_key("play_timing", entry), then=opened, failed=failed, opener=opener)

    def _do_change_video(self, entry, _line):          # Kantan-B5 (PR 421): the episode's own (`mine_actions`)
        self.hooks["change_video"](entry)

    # setup's first cards (SRC D1)
    def _do_first_cards(self, entry, _line):
        """*Make cards*: Connect on if it's off (as Settings › Anki's switch turns it on), then the first 20 of Current
        logged as entering the mine line by your choice, then the answer kept — all on a worker. D29's automatic
        actions off: nothing written and said why (Connect couldn't read them, and turning automation on later moves
        its watermark past them). That, or Connect not turned on: the reason said, and the line stays. Round 8 row
        45: a press (its arc turns until it is done); a second click — or *Not now* — while it goes does nothing (the
        card's one answer at a time)."""
        name = "first_cards_on" if self._control("first_cards_on", entry) is not None else "first_cards"
        if qpress.presses_of(self.win).get(self._press_key(name, entry)).live():
            return
        services_settings = self.win.services.settings
        now = services_settings.get() or {}
        if not settings_manager.automation(now):
            self._say(strings.NEEDS_FIRST_CARDS_NOT_ON.format(why=strings.NEEDS_FIRST_CARDS_AUTOMATION_OFF))
            return
        lang, data = self.language, self.data_dir
        switch_on, first_cards = self.switch_on, self.first_cards
        was_on = bool(now.get("connect_enabled"))
        switched = []                                # Connect saved on here: told on the bridge, whatever comes next

        def run():
            if not was_on:
                ok, why = switch_on(services_settings, lambda _text: None)
                if not ok:
                    return False, why
                switched.append(True)
            from app.services.settings import thaw
            first_cards(lang, thaw(services_settings.get()), data)
            service.answer(lang, [entry.key])
            return True, None

        def told():
            heard = getattr(self.win, "bridge", None)
            if switched and heard is not None and hasattr(heard, "settings_written"):
                heard.settings_written.emit(("connect_enabled",))           # the shell's Connect line, Settings' row

        def failed(info):
            told()
            self._failed(info)

        def done(answer):
            ok, why = answer
            if not ok:
                self._stays(name, entry)                 # (the reason said, the line stays)
            told()
            made = strings.NEEDS_FIRST_CARDS_MADE_ON if was_on else strings.NEEDS_FIRST_CARDS_MADE
            if settings_manager.paused(services_settings.get() or {}, "miner"):
                made = strings.NEEDS_FIRST_CARDS_MADE_PAUSED    # Kantan-B2b: nothing starts while paused (kick)
            self._say(made if ok else strings.NEEDS_FIRST_CARDS_NOT_ON.format(why=why))
            self.refresh()
        self._press(name, entry, run, then=done, failed=failed)

    def _do_first_cards_on(self, entry, line):
        """*Make cards* with Connect already on (setup's page 5): the same, only the first 20 logged."""
        self._do_first_cards(entry, line)

    def _do_not_now(self, entry, _line):
        """*Not now* (Kantan-B2b; Sonic 2026-11-19: Not now is no yes): the jobs the placement log queued that haven't
        started set aside (an older version's: `actions.first_run_aside`), then its own answer kept
        (`FIRST_CARDS_NOT_NOW`) — the line itself stays unanswered, so nothing mines by itself and it stays on the
        page with *Make cards* alone; never while *Make cards* runs. Connect left as it is. Its line as Connect is."""
        name = "not_now_on" if self._control("not_now_on", entry) is not None else "not_now"
        lang = self.language
        on = settings_manager.connect_on(self.win.services.settings.get() or {})     # B2-8: the one rule
        aside = self.first_run_aside

        def run():
            aside(lang)
            return service.answer(lang, [service.FIRST_CARDS_NOT_NOW])

        def done(_n):
            self._say(strings.NEEDS_FIRST_CARDS_LATER_ON if on else strings.NEEDS_FIRST_CARDS_LATER)
            self.refresh()
        self._press(name, entry, run, then=done)    # (one press per card)

    def _do_not_now_on(self, entry, line):
        self._do_not_now(entry, line)

    # ONB-4 (PROVISIONAL): a small start's one-time *Ready for more?*
    def _do_more_cards(self, entry, _line):
        """*Next 20 episodes*: the full start's *Keep up to* and line through their owners (`setup_wizard.more_cards`),
        then the answer kept — on a worker, its arc turning until then. The store not writable now: said, the card
        stays (pressed again, it asks again)."""
        from app.services import setup_wizard
        lang, settings_service, writer = self.language, self.win.services.settings, self.win.services.writer

        def run():
            if setup_wizard.more_cards(settings_service, writer, lang) is None:
                return False
            service.answer(lang, [service.MORE_CARDS])
            return True

        def done(ok):
            if not ok:
                self._stays("more_cards", entry)
            paused = settings_manager.paused(settings_service.get() or {}, "miner")
            self._say(strings.NEEDS_MORE_NOT_NOW if not ok else
                      strings.NEEDS_MORE_MADE_PAUSED if paused else strings.NEEDS_MORE_MADE)
            self.refresh()
        self._press("more_cards", entry, run, then=done)

    def _do_keep_small(self, entry, _line):
        """*Keep it small*: answered for good (the line and *Keep up to* stay as they are)."""
        self._clear("keep_small", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_KEPT_SMALL)

    # VOICE-SETUP (PROVISIONAL): *Some cards need the AI voice: set it up*
    def _do_voice_setup(self, entry, _line):
        """*Set it up*: the AI voice's own guide (the private module's `qt_setup.open_guide`), its *Not now* this
        card's. The card stays until the voice is installed (then the gather leaves it out) or *Not now*. While the
        setup runs the same press is *Show it* (NEEDS-FIX): the guide opens at the run's step by itself."""
        try:
            from modules.irodori import qt_setup
        except ImportError:
            return
        lang = self.language

        def not_now():
            service.answer(lang, [service.VOICE_SETUP])
            self.refresh()
        qt_setup.open_guide(self.win, waiting=(entry.data or {}).get("n"), not_now=not_now)

    def _do_voice_not_now(self, entry, _line):
        """*Not now*: answered for good (Settings › Anki & mining › *Card sound* has the voice any time)."""
        self._clear("voice_not_now", entry, service.answer, self.language, [service.VOICE_SETUP],
                    said=strings.NEEDS_VOICE_NOT_NOW)

    # AUTO-SAY (PROVISIONAL): *Automatic moved to Rare: …*
    def _do_auto_ok(self, entry, _line):
        """*OK*: this move answered for good (the next move asks again); Automatic stays on."""
        self._clear("auto_ok", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_AUTO_OK)

    def _do_auto_level(self, entry, _line):
        """*Level…*: Settings › Level (`open_setting`), where Automatic and the levels are; the card stays."""
        self.win.open_setting("level")

    # Known from Anki's question (#43)
    def _do_mark_known(self, entry, _line):
        lang, settings = self.language, self.win.services.settings.get() or {}
        accept = self.accept_known

        def done(added):
            n = len(added or ())
            self._say(strings.NEEDS_KNOWN_MARKED.format(n=n) if n else strings.NEEDS_KNOWN_MARKED_NONE)
            automation = getattr(self.win.services, "automation", None)
            if n and automation is not None:
                automation.known_changed()      # as a known-words import ends: the count, the journey asked again
            self.refresh()
        self._press("mark_known", entry, accept, lang, settings, then=done)

    def _do_leave_known(self, entry, _line):
        self._clear("leave_known", entry, self.decline_known, self.language, said=strings.NEEDS_KNOWN_LEFT)

    # SWAP-GREEN b: the cards already green when a flag alone came to mean Swap
    def _do_swap_green(self, entry, _line):
        def done(n):
            self._say(strings.NEEDS_GREEN_SWAPPED_ONE if n == 1 else strings.NEEDS_GREEN_SWAPPED.format(n=n) if n
                      else strings.NEEDS_GREEN_SWAPPED_NONE)
            automation = getattr(self.win.services, "automation", None)
            if n and automation is not None:
                automation.sync_now()           # the one read path swaps them now: its toast, its Undo
            self.refresh()
        self._press("swap_green", entry, self.accept_green, self.language, then=done)

    def _do_leave_green(self, entry, _line):
        self._clear("leave_green", entry, self.decline_green, self.language, said=strings.NEEDS_GREEN_LEFT)

    # SPOILER-SAFE D2: *Spoilers* switched on — the never-studied cards with a sentence from what you haven't watched
    def _do_swap_spoilers(self, entry, _line):
        def done(got):
            n, studied = got
            said = (strings.NEEDS_SPOILERS_SWAPPED_ONE if n == 1 else strings.NEEDS_SPOILERS_SWAPPED.format(n=n)
                    if n else strings.NEEDS_GREEN_SWAPPED_NONE)
            if studied:                     # CONNECT-SWEEP 1: studied since the offer — left as they are
                k = len(studied)
                said += strings.NEEDS_SPOILERS_STUDIED_ONE if k == 1 else strings.NEEDS_SPOILERS_STUDIED.format(k=k)
            self._say(said)
            self.refresh()
        self._press("swap_spoilers", entry, self.accept_spoilers, self.language, then=done)

    def _do_leave_spoilers(self, entry, _line):
        self._clear("leave_spoilers", entry, self.decline_spoilers, self.language, said=strings.NEEDS_SPOILERS_LEFT)

    # the shows behind the backlog (Michi-C, A7B-2): New arrivals' own *Soon*, through the window's writer
    def _do_add_shows(self, entry, _line):
        if give_shows(self.win, (entry.data or {}).get("ids"), (entry.data or {}).get("shows"), self.language) is None:
            self._say(strings.NEEDS_SHOWS_NOT_ADDED)

    def _do_leave_shows(self, entry, _line):
        self._clear("leave_shows", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_SHOWS_LEFT)

    # AUDIO-FILL (PROVISIONAL): *Add sound* — real sound on every card that can get it now (`card_sound.press`, on a
    # worker; the AI voice's cards are Connect's, as they come due), then a toast with its Undo (`press_undo`)
    def _do_add_sound(self, entry, _line):
        add, undo = self.connect_calls["add_sound"], self.connect_calls["add_sound_undo"]
        lang, read_settings = self.language, self.read_settings

        def done(got):
            got = got or {}
            if not got.get("ok"):
                self._stays("add_sound", entry)
            self.refresh()
            sound_added(self.win, got, self._say, undo, lang, read_settings, self._failed)
        self._press("add_sound", entry, lambda: add(lang, read_settings() or {}), then=done)

    def _do_sound_not_now(self, entry, _line):
        self._clear("sound_not_now", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_SOUND_NOT_NOW)

    # Michi-DK: Connect's cards outside the deck Surasura shows — moved on the press (`connect/decks.move`: under the
    # one Anki writer, a snapshot first), then a toast with its Undo (`decks.move_back`, on a worker too)
    def _do_move_cards(self, entry, _line):
        from app.connect import decks
        lang, read_settings = self.language, self.read_settings

        def undone(back):
            self._say((back or {}).get("say") or "")
            self.refresh()

        def done(got):
            got = got or {}
            if not got.get("ok"):
                self._stays("move_cards", entry)
            self.refresh()
            snapshot = got.get("id")            # whenever anything may have moved (Anki stopping mid-way too)
            if not snapshot:
                self._say(got.get("say") or "")
                return
            if self._alive():
                self.win.toasts.show(got["say"], undo=lambda: bridge.run_in_worker(
                    lambda: decks.move_back(read_settings() or {}, snapshot), then=undone, failed=self._failed))
        deck = (entry.data or {}).get("deck")       # the deck its button names: never another one chosen since
        self._press("move_cards", entry, lambda: decks.move(read_settings() or {}, lang, deck), then=done)

    def _do_leave_cards(self, entry, _line):
        self._clear("leave_cards", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_CARDS_LEFT)

    # Kyou-SH (PROVISIONAL): Connect's shelf, said — *Put back* is the put-back Connect's switch uses (`switch.put_back`:
    # each restore point through `undo.act`, waiting for Anki's write lock; on a worker)
    def _do_put_back_shelf(self, entry, _line):
        from app.connect import switch
        data = entry.data or {}

        def done(failed):
            if failed:
                self._stays("put_back_shelf", entry)
                self._say(strings.NEEDS_SHELF_NOT_BACK.format(why=failed[0]))
            else:
                self._say(strings.NEEDS_SHELF_BACK)
            self.refresh()
        shelved = {self.language: (data.get("cards") or 0, list(data.get("runs") or ()))}
        self._press("put_back_shelf", entry, switch.put_back, shelved, then=done)

    def _do_leave_shelf(self, entry, _line):
        self._clear("leave_shelf", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_SHELF_LEFT)

    # Kyou-SH2 (PROVISIONAL): Tidy, said — *Undo* puts the tidy's backup back (`tidy.act_undo`: Anki's write lock,
    # waiting up to its 10 s; on a worker)
    def _do_undo_tidy(self, entry, _line):
        lang, read_settings = self.language, self.read_settings
        tidy_id = (entry.data or {}).get("id")

        def undo_it():
            return _tidy_undo(read_settings, lang, tidy_id)

        def done(got):
            got = got or {}
            if got.get("why") or got.get("say"):
                self._stays("undo_tidy", entry)
            self._say(tidy_back_said(got))
            self.refresh()
        self._press("undo_tidy", entry, undo_it, then=done, busy=strings.UNDOING)

    def _do_leave_tidy(self, entry, _line):
        unsaved = bool((entry.data or {}).get("unsaved"))       # Kyou-SH3: a tidy that deleted nothing
        self._clear("leave_tidy", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_TIDY_UNSAVED_LEFT if unsaved else strings.NEEDS_TIDY_LEFT)

    # Kyou-DW (PROVISIONAL): a deleted card asks why — each answer on a worker (`connect.deleted.answer`: the word
    # lists' one writer, Send report's list, Swap's maker), said in a toast with its Undo (`deleted.undo`); a line's
    # answer turns its own button, *Same for all* the card's
    def _deleted_answer(self, name, entry, line, why):
        from app.connect import deleted
        lang, read_settings, kick = self.language, self.read_settings, self.connect_calls.get("kick")
        whole = line is None or line.number is None     # Same for all (its follow-up's line has no card of its own)
        notes = list((entry.data or {}).get("notes") or ()) if whole else [line.number]

        def answer_it():
            got = deleted.answer(lang, notes, why)
            if got["done"]:
                service.answer(lang, [service.deleted_line_key(n) for n, _w in got["done"]])
                if why in (deleted.BAD, deleted.LINE) and kick is not None:
                    try:        # SWAP-WHEN: Swap's ask made now (its maker only wakes a running Connect)
                        kick(read_settings() or {})
                    except Exception:           # the answer stands: Connect's next start makes the card
                        pass
            return got

        def done(got):
            got = got or {}
            if not got.get("done"):
                self._stays(name, entry)
            self.refresh()
            from app.connect import swap
            said = deleted_said(why, got, same_card=why == "bad" and swap.in_place_on(read_settings() or {}))
            if not got.get("done") or not self._alive():
                self._say(said)
                return
            back = [n for n, _w in got["done"]]
            self._dw_asking.difference_update(back)
            if whole:
                self._dw_asking.discard(entry.key)

            def undo_it():
                out = deleted.undo(lang, back, settings=read_settings() or {})
                service.unanswer(lang, [service.deleted_line_key(n) for n, _w in out["done"]])
                return out

            def undone(out):
                self._say(deleted_undone_said(out))
                self.refresh()
            self.win.toasts.show(said, undo=lambda: bridge.run_in_worker(undo_it, then=undone, failed=self._failed))
        self._press(name, entry, answer_it, then=done, line=line, goes=whole)

    def _do_dw_known(self, entry, line):
        self._deleted_answer("dw_known", entry, line, "known")

    def _do_dw_ignore(self, entry, line):
        self._deleted_answer("dw_ignore", entry, line, "ignore")

    # Kyou-DW 3 (PROVISIONAL): Parsing mistake answers nothing yet — it asks one more thing, in one more line under
    # its card's line (*All parsing mistakes*: once, first on the card): The word is wrong · Only in this sentence
    def _ask_how(self, what):
        self._dw_asking.add(what)
        self.refresh()

    def _do_dw_parsing(self, entry, line):
        self._ask_how(line.number)

    def _do_dw_word_wrong(self, entry, line):
        self._deleted_answer("dw_word_wrong", entry, line, "parsing")

    def _do_dw_only_line(self, entry, line):
        self._deleted_answer("dw_only_line", entry, line, "line")

    def _do_dw_all_word_wrong(self, entry, line):
        self._deleted_answer("dw_all_word_wrong", entry, line, "parsing")

    def _do_dw_all_only_line(self, entry, line):
        self._deleted_answer("dw_all_only_line", entry, line, "line")

    def _do_dw_bad(self, entry, line):
        self._deleted_answer("dw_bad", entry, line, "bad")

    def _do_dw_all_known(self, entry, _line):
        self._deleted_answer("dw_all_known", entry, None, "known")

    def _do_dw_all_ignore(self, entry, _line):
        self._deleted_answer("dw_all_ignore", entry, None, "ignore")

    def _do_dw_all_parsing(self, entry, _line):
        self._ask_how(entry.key)                    # this card's set of cards: one that changes since asks again

    def _do_dw_all_bad(self, entry, _line):
        self._deleted_answer("dw_all_bad", entry, None, "bad")

    def _do_dw_leave(self, entry, _line):
        self._clear("dw_leave", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_DELETED_LEFT)

    # the old deletes, once: *Forget* is the store's `allow_again` through the window's writer (one toast, one Undo:
    # Undo keeps the word deleted and puts its line back on the card)
    def _forget(self, name, entry, line, words, keys):
        lang = self.language

        def told(_ticket, event):
            if event == "undone":
                bridge.run_in_worker(lambda: service.unanswer(lang, keys), then=lambda _n: self.refresh(),
                                     failed=self._failed)
            elif event == "refused":
                self.refresh()
        said = (strings.NEEDS_FORGOT_ONE.format(word=words[0]) if len(words) == 1 else
                strings.NEEDS_FORGOT.format(n=f"{len(words):,}"))
        writer = self.win.services.writer
        number = self._give(said, (), lambda t, w=list(words): writer.allow_again(w, label=t), told=told)
        if number is None:
            self._say(strings.NEEDS_FORGET_REFUSED)
            return
        self._press(name, entry, service.answer, lang, keys, then=lambda _n: self.refresh(), line=line,
                    goes=line is None)

    def _do_dw_forget(self, entry, line):
        self._forget("dw_forget", entry, line, [line.label], [line.key])

    def _do_dw_forget_all(self, entry, _line):
        words = list((entry.data or {}).get("words") or ())
        self._forget("dw_forget_all", entry, None, words, [service.old_line_key(w) for w in words] + [entry.key])

    def _do_dw_keep_old(self, entry, _line):
        self._clear("dw_keep_old", entry, service.answer, self.language, [entry.key], said=strings.NEEDS_OLD_KEPT)

    # Kantan-SL (PROVISIONAL): Swap, said — *Undo* deletes the new card with a backup and puts the old one back to study
    # (`swap.act_undo`: Anki's write lock, waiting up to its 10 s; on a worker)
    def _press_undo(self, name, entry, fn, then, line=None, goes=True):
        """UNDO-FROM-CARD: a swap's *Undo* pressed on its card: until it has answered no news is toasted (`_news`: the
        very swap being undone was, with an *Undo* that did nothing), and one refused stays the card it is."""
        def done(got):
            self._undoing -= 1
            then(got)

        def failed(info):
            self._undoing -= 1
            self._failed(info)
            self.refresh()                           # (the news that waited)
        if self._press(name, entry, fn, then=done, line=line, goes=goes, failed=failed, busy=strings.UNDOING) is not None:
            self._undoing += 1
            self._undo_asked.update(service.answer_keys(entry))

    def _do_undo_swap(self, entry, _line, name="undo_swap", undone=strings.NEEDS_SWAP_UNDONE):
        from app.connect import swap
        lang, read_settings = self.language, self.read_settings
        swap_id = (entry.data or {}).get("id")
        if (entry.data or {}).get("why") == "swapped_why_put_away":     # PRESS-POWER: nothing comes back to reviews
            undone = strings.NEEDS_SWAP_ROW_UNDONE.format(word=entry.data.get("word") or "")

        def done(got):
            got = got or {}
            if got.get("why"):
                self._stays(name, entry)
                self._say(strings.NEEDS_SWAP_NOT_UNDONE.format(why=got["why"]))
            else:
                self._say(undone)
            self.refresh()
        self._press_undo(name, entry, lambda: swap.act_undo(read_settings() or {}, lang, swap_id), done)

    def _do_undo_swap_row(self, entry, line):
        """RR-G2HMMV (2): one row of the many-swaps card — its own swap undone its own way (`swap.act_undo`: the
        same card's old sentence back, or the new card out); the card stays for the rest (the next gather)."""
        from app.connect import swap
        lang, read_settings, swap_id, word = self.language, self.read_settings, line.number, line.label

        def done(got):
            got = got or {}
            self._say(strings.NEEDS_SWAP_NOT_UNDONE.format(why=got["why"]) if got.get("why") else
                      strings.NEEDS_SWAP_ROW_UNDONE.format(word=word))
            self.refresh()
        self._press_undo("undo_swap_row", entry, lambda: swap.act_undo(read_settings() or {}, lang, swap_id), done,
                         line=line, goes=False)

    def _do_undo_swap_all(self, entry, _line):
        """RR-G2HMMV (2): *Undo all* — each swap of the card undone its own way, one after another on the worker
        (`swap.act_undo` each; one that can't be undone is said, the rest still go; an error — a disk's, the
        ledger's — stops the rest, and what went is still said)."""
        lang, read_settings, ids = self.language, self.read_settings, list((entry.data or {}).get("ids") or ())

        def done(got):
            if got[0] < len(ids):
                self._stays("undo_swap_all", entry)
            self._say(_swaps_said(got, len(ids)))
            self.refresh()
        self._press_undo("undo_swap_all", entry, lambda: _swaps_undo(read_settings, lang, ids), done)

    def _do_leave_swap_all(self, entry, _line):
        """RR-G2HMMV (2): *Keep all* — each row's own key answered (`answer_keys`), so none comes back alone."""
        self._clear("leave_swap_all", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_SWAPS_LEFT)

    def _do_leave_swap(self, entry, _line, left=strings.NEEDS_SWAP_LEFT):
        self._clear("leave_swap", entry, service.answer, self.language, service.answer_keys(entry), said=left)

    # FS-2 (PROVISIONAL): an in-place swap — the same `swap.act_undo` (it reads the swap's own kind), its own words
    def _do_undo_swap_same(self, entry, line):
        self._do_undo_swap(entry, line, "undo_swap_same", strings.NEEDS_SWAP_SAME_UNDONE)

    def _do_leave_swap_same(self, entry, line):
        self._do_leave_swap(entry, line, strings.NEEDS_SWAP_SAME_LEFT)

    # SWAP-KEEP s4 (PROVISIONAL; Sonic 2026-12-17): earlier swaps' pairs — *Suspend* on a worker (each older card
    # suspended, kept first), then a toast whose *Undo all* gives them back; a refusal (Anki closed, reviewing) keeps
    # the card and says why
    def _do_swap_mend(self, entry, _line):
        lang, read_settings, ids = self.language, self.read_settings, list((entry.data or {}).get("ids") or ())

        def done(got):
            got = got or {}
            if got.get("why"):
                self._stays("swap_mend", entry)
                self._say(got["why"])
                return
            self.refresh()
            if not got.get("cards"):
                self._say(strings.NEEDS_SWAP_MEND_NONE)     # (out of reviews already: nothing to undo)
                return
            offer(strings.NEEDS_SWAP_MEND_DONE.format(n=got.get("cards") or 0))

        def offer(text):                    # (its *Undo all* has no other home: news waits for it, `_undo_stands`)
            if self._alive():
                self.win.toasts.show(text, long=True, buttons=[(*strings.NEEDS_SWAP_MEND_UNDO, undo)])
                self._undo_up = text

        def undo():
            self._undoing += 1
            bridge.run_in_worker(lambda: self.mend_back(read_settings() or {}, lang), then=back, failed=failed,
                                 tier=window_idle.T1)

        def back(got):
            self._undoing, got = self._undoing - 1, got or {}
            if got.get("again"):            # (you're reviewing, Anki is in use or closed: the same Undo again)
                offer(got["why"])
            else:
                self._say(got["why"] if got.get("why") else strings.NEEDS_SWAP_MEND_BACK.format(n=got.get("back") or 0))
            self.refresh()

        def failed(info):
            self._undoing -= 1
            self._failed(info, offer)
            self.refresh()
        self._press("swap_mend", entry, lambda: self.mend(read_settings() or {}, lang, ids), then=done,
                    busy=strings.NEEDS_SWAP_MEND_BUSY)

    # its ✕: never asked again (nothing in Anki) — off the page at the press, the ledger written on a worker, a toast
    # whose Undo asks again; a write that fails puts the card back and says why
    def _do_swap_mend_drop(self, entry, _line):
        lang, key = self.language, entry.key
        self._hidden_now[key] = None
        self._landed.pop(key, None)
        self._paint()

        def back(_changed=None):
            self._hidden_now.pop(key, None)
            self._landed.pop(key, None)
            if self._alive():
                self.refresh()

        def done(changed):
            if not changed:
                back()
                return
            self._landed[key] = self._asked + 1      # the next gather reads it gone
            if self._alive():
                self.refresh()
            self.win.toasts.show(strings.NEEDS_SWAP_MEND_NO, undo=lambda: bridge.run_in_worker(
                lambda: self.mend_answer(lang, None), then=back, failed=self._failed))

        def failed(info):
            back()
            self._failed(info)
        bridge.run_in_worker(lambda: self.mend_answer(lang, "dismissed"), then=done, failed=failed)

    # FS-2 2 (PROVISIONAL): a *Bad card*'s swap — the same `swap.act_undo`; its old card was deleted and stays so
    def _do_undo_swap_deleted(self, entry, line):
        self._do_undo_swap(entry, line, "undo_swap_deleted", strings.NEEDS_SWAP_DELETED_UNDONE)

    def _do_leave_swap_wait(self, entry, _line):
        self._clear("leave_swap_wait", entry, service.answer, self.language, service.answer_keys(entry),
                    said=strings.NEEDS_SWAP_WAIT_LEFT)

    def synced(self):
        """A known-words sync ended (the automation's): Known from Anki's question may have come or gone."""
        if self._alive():
            self.refresh()

    # the failures (W3.5's)
    def _do_open_logs(self, entry, _line):
        self.win.open_logs(control=self._control("open_logs", entry), key=self._press_key("open_logs", entry))

    def _do_save_logs(self, entry, _line):
        dest = self.pick_save(strings.NEEDS_SAVE_LOGS_TITLE, "surasura-logs.zip")
        if not dest:
            return
        save = self.connect_calls["save_logs"]
        self._press("save_logs", entry, save, dest, then=lambda _n: self._say(strings.NEEDS_SAVED_LOGS.format(path=dest)),
                    goes=False)

    def _do_generate_again(self, entry, _line):
        """Kantan-B1 (A1): *Generate again* — the header's Generate (`Services.generate`, on a worker: the settings
        flushed, then the run asked), its arc on this button until the run is asked; the card stays, as every
        failure's (the bar shows the run)."""
        self._press("generate_again", entry, self.win.services.generate, then=lambda _r: None, goes=False,
                    failed=lambda info: self._say(str(info[0])))

    def _do_report(self, entry, _line):
        """Kantan-B1 (A1): *Report a problem* — the bug's window, opened at once with the failure's line written in
        (after any draft) for the learner to add to and send; nothing saved or sent here."""
        from app.qt import report as qreport
        qreport.open_report(self.win).fill(entry.data.get("text") or entry.title)


def give_shows(win, ids, shows, language):
    """*Add them* (Michi-C, A7B-2) — *Needs you*'s card and setup's *Card order* line: the backlog's shows from New
    arrivals into Current at Soon (New arrivals' own ⋯ *Soon*, `Writer.place`), by the drag controller's tickets (its
    toast's Undo, Ctrl+Z) -> the ticket's number, or None (nothing to add, no writer, the library refuses writes, or
    the window's library is another language's: its ids aren't these)."""
    from app.qt import drag
    ids = [i for i in ids or () if isinstance(i, int)]
    moves = getattr(win, "moves", None)
    writer = getattr(getattr(win, "services", None), "writer", None)
    if not ids or moves is None or writer is None or moves.refused() is not None:
        return None
    if getattr(win, "language", language) != language:
        return None
    n = int(shows or 0)
    text = strings.NEEDS_SHOWS_ADDED_ONE if n == 1 else strings.NEEDS_SHOWS_ADDED.format(n=n)
    return moves._give(drag.Ticket(text, (), tuple(ids)), lambda t: writer.place(ids, "soon", label=t), toast=True)


def _accept_known(language, settings):
    """(A worker.) Known from Anki's question, accepted -> the words newly known."""
    from app import anki_connect
    from app.connect import known_signal
    return known_signal.accept_offer(language, anki_connect.address(settings))


def _decline_known(language):
    from app.connect import known_signal
    return known_signal.decline_offer(language)


def _mend(settings, language, ids):
    """SWAP-KEEP s4: the mend's press (`swap.act_mend`) -> {"words", "cards"} or {"why"}."""
    from app.connect import swap
    return swap.act_mend(settings, language, ids)


def _mend_back(settings, language):
    """The mend's *Undo all* (`swap.act_mend_undo`) -> {"back"} or {"why"}."""
    from app.connect import swap
    return swap.act_mend_undo(settings, language)


def _mend_answer(language, answer):
    """The mend's ✕ ("dismissed") or its Undo (None) (`swap.act_mend_answer`) -> True when it changed."""
    from app.connect import swap
    return swap.act_mend_answer(language, answer)


def _accept_green(language):
    """(A worker.) SWAP-GREEN b, *Swap them* -> how many cards were asked for (the sync that follows swaps them)."""
    from app.connect import review_loop
    return review_loop.accept_offer(language)


def _decline_green(language):
    from app.connect import review_loop
    return review_loop.decline_offer(language)


def _accept_spoilers(language):
    """(A worker.) SPOILER-SAFE D2, *Swap them* -> (how many cards were asked for — Connect, woken, swaps them —, the
    words of the cards studied since the offer, left as they are: CONNECT-SWEEP 1)."""
    from app.connect import spoiler_offer
    studied = []
    return spoiler_offer.accept(language, studied=studied), studied


def _decline_spoilers(language):
    from app.connect import spoiler_offer
    return spoiler_offer.decline(language)


def _settings_switch_on(settings, log):
    """(A worker.) Connect's switch turned on as Settings › Anki turns it on -> (ok, why)."""
    from app.qt import settings_connect
    return settings_connect._switch_on(settings, log)


def _first_run_aside(language):
    """(A worker; Kantan-B2b.) *Not now*: the log's jobs not started set aside -> how many."""
    from app.connect import actions
    return actions.first_run_aside(language)


def _first_cards(language, settings, data_dir=None):
    """(A worker.) The first 20 of Current logged as entering the mine line by your choice -> the ids logged."""
    from app.services import setup_wizard
    return setup_wizard.first_cards(language, settings, data_dir)


def _same(a, b):
    return a is b or (len(a) == len(b) and all(x is y for x, y in zip(a, b)))


def _low(n):
    """ONB-4: the bar's count as *Ready for more?* reads it — None (no backlog saved), or whether it is nearly
    studied."""
    return None if n is None else n <= service.MORE_AT


def _reads_same(a, b):
    """Whether rows `b` hold what the entries read of rows `a` (`service.entries`: a row's group, title and kind, each
    episode's id, label, number, file and whether it is missing), in any order (C1). A row kept by the reader's cache
    is the same object, or its copy with a new place number and the same episodes: no episode is read then."""
    if len(a) != len(b):
        return False
    was = {r.key: r for r in a}
    for r in b:
        o = was.get(r.key)
        if o is r:
            continue
        if o is None or (o.work_id, o.title, o.media) != (r.work_id, r.title, r.media):
            return False
        if o.episodes is not r.episodes and [_read(e) for e in o.episodes] != [_read(e) for e in r.episodes]:
            return False
    return True


def _read(e):
    return e.id, e.label, e.number, e.rel_path, e.missing, getattr(e, "waiting", False), getattr(e, "subs", None)


def _waits_moved(old, view):
    """Did a waiting video of New arrivals or Finished come, go or say something else? The sections kept whole by the
    reader's cache are the same objects: nothing of theirs is read; else only the rows that are new or gone."""
    if getattr(old, "arrivals", None) is getattr(view, "arrivals", None) and \
            getattr(old, "finished", None) is getattr(view, "finished", None):
        return False
    a, b = service._beside_rows(old), service._beside_rows(view)
    was, now = {id(r) for r in a}, {id(r) for r in b}
    return service.waits_read(r for r in a if id(r) not in now) != service.waits_read(r for r in b if id(r) not in was)


def make_area(parent):
    """The cards in a scroll area (the page's list's place)."""
    area = QScrollArea(parent)
    area.setObjectName("needsarea")
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    cards = NeedsCards(area)
    area.setWidget(cards)
    bar = area.verticalScrollBar()                  # alpha 4 B: the next cards as the page nears its end
    bar.valueChanged.connect(cards.scrolled)
    bar.rangeChanged.connect(cards.scrolled)
    area.viewport().setAutoFillBackground(False)
    cards.setAutoFillBackground(False)
    return area, cards

