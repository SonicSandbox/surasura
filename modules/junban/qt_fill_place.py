# SPDX-License-Identifier: GPL-3.0-or-later
"""Card look's fill, in place (the Settings revamp, S9): *Fill cards…* under *when* (while *When I press*
is chosen) swaps the chapter's options for the cards Backfill would fill — one row a card, per field your text struck (or
an empty slot) → what Surasura writes — then *Fill* → *✓ N cards filled* → *↺ Restore*.

Backfill's engine, reused whole (`backfill.preview` / `run` / `restore` through `backfill_view`'s `SessionKeeper`,
`fill_work`, `restore_plan`, `restore_work`, `submit_write`, exactly as Backfill's own window drives them): the preview is
the confirmation (the fill writes only what was previewed, each note re-read inside the Anki-write lock), a fill and a
restore are `backfill` jobs (one Anki writer in this process), Readings and Pitch are never written over (the planner's
rule, `backfill.MAKING`), and *Every field* is press-only (the chapter writes it so; the planner drops it for a run by
itself). Nothing here restates a fill rule.

The core page lazy-imports this file (`settings_ch_cards`): without 順 Junban there is no button. The chapter places
`FillPlace` under *when*, holds its three rows hidden while the list is open (`opened`), and draws the lit row's card
(`lit`: the note as Anki returns it, with what the fill writes in it; None: his card again).
"""
import bisect
import re
import threading
from collections import namedtuple

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PyQt6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
                             QWidget)

from app import anki_connect, scrub, theme
from app.qt import bridge, card_picture, confirm, press
from app.qt import settings_ch_cards_strings as CS
from app.qt import settings_controls as sc
from app.services import card_look
from modules.junban import backfill
from modules.junban import backfill_view as V
from modules.junban import qt_strings as S

COLOUR = "colour"                        # a line that only adds pitch colours: what is there stays (never struck)
GLYPHS = {key: glyph for key, (glyph, _name, _tip) in CS.CHIPS.items()}
GLYPHS[COLOUR] = GLYPHS["pitch"]
LIST_MAX = 330                           # the list's height at most (px at S): seven short rows, then it scrolls
ROW_PAD, LINE_H, WORD_W, WAS_W, GLYPH_W, ARROW_W = 9, 22, 78, 150, 20, 22
TEXT_PX, WORD_PX = 12.5, 15

# --- what the list shows (Qt-free) ---------------------------------------------------------------------------------- #
Card = namedtuple("Card", "note_id word lines")          # lines: [(fill key or COLOUR, before, after)], in the
#                                                           planner's order
Listing = namedtuple("Listing", "cards replace stay")    # the cards it fills; how many replace his text; how many stay

_RUBY = re.compile(r" ?([一-鿿々〆ヵヶ]+)\[([^\]]*)\]")   # Anki's furigana, 距離[きょり]


def listing(result):
    """The preview (`backfill.preview`) as the list shows it: every note with a write, its writes in order."""
    edits = result.get("edits") or {}
    order, lines = [], {}
    for note_id, word, field, action, _value, key in result.get("rows") or ():
        change = (edits.get(note_id) or {}).get(field)
        if action not in backfill.WRITES or change is None:
            continue
        if note_id not in lines:
            order.append((note_id, word))
            lines[note_id] = []
        lines[note_id].append((COLOUR if action == "colour" else key, change.get("before") or "", change.get("after") or ""))
    cards = [Card(note_id, word, lines[note_id]) for note_id, word in order]
    replace = sum(1 for card in cards if any(before.strip() for key, before, _a in card.lines if key != COLOUR))
    notes = (result.get("scope") or {}).get("notes") or ()
    return Listing(cards, replace, max(0, len(notes) - len(cards)))


def text(value):
    """A field's value as one line of the list: no markup, its lines joined, a reading in brackets after its kanji."""
    value = _RUBY.sub(lambda m: f"{m.group(1)}（{m.group(2)}）", str(value or ""))
    return " · ".join(line for line in card_look.text_of(value).split("\n") if line.strip())


def coloured(value):
    """`text(value)` and each of its characters' pitch pattern (None: plain)."""
    line, runs = card_look.unmarked(text(card_look.marked(value)))
    tones = [None] * len(line)
    for start, end, kind in runs:
        tones[start:end] = [kind if kind in theme.PITCH_TEXT else None] * (end - start)
    return line, tones


def _paint_line(p, fm, value, x, y, room, height, ink):
    """One field on one line, cut to `room`, each word in the pitch colour the field gives it."""
    line, tones = coloured(value)
    shown = scrub.shown(line)
    said = fm.elidedText(shown, Qt.TextElideMode.ElideRight, room)
    if shown != line:                                    # (picture mode: another text, no colours)
        tones = []
    tones = (tones + [None] * len(said))[:len(said)]
    if said != shown:
        tones[-1:] = [None] if said else []              # (its …)
    card_picture.paint_runs(p, fm, said, tones, x, y + (height - fm.height()) / 2, ink)


def card_note(result, note_id):
    """The note `note_id` as Anki returns it (`notesInfo`'s shape, for `card_look.place`), what the fill writes in it."""
    note = next((n for n in (result.get("scope") or {}).get("notes") or () if n.get("id") == note_id), None)
    if note is None:
        return None
    values = dict(note.get("fields") or {})
    for field, change in ((result.get("edits") or {}).get(note_id) or {}).items():
        values[field] = change.get("after") or ""
    return {"noteId": note_id, "modelName": note.get("model") or "", "tags": [],
            "fields": {name: {"value": value, "order": i} for i, (name, value) in enumerate(values.items())}}


def preview_work(settings, keeper):
    """(A worker.) The preview and its list -> (result, Listing); Anki unreachable -> {"problem": why}."""
    try:
        result = backfill.preview(settings, keeper.get(settings))
    except anki_connect.AnkiError as e:
        return {"problem": str(e)}
    return result, listing(result)


def noting_unfinished(work, language):
    """`work` (a fill), its report also saying whether a fill is left unfinished (`unfinished_fill`: Connect's, or a
    fill cut short — the engine refuses the next until Restore), read on the job's thread after the write."""
    def run():
        report = work()
        if isinstance(report, dict) and not report.get("ok"):
            try:
                from modules.junban import undo
                snapshot = undo.load(language, kind="backfill") or {}
                report["unfinished_fill"] = (undo.unfinished(language, "backfill") is not None
                                             or snapshot.get("complete") is False)
            except Exception:                   # (unreadable: Restore not offered; Backfill's window still has it)
                pass
        return report
    return run


def _font(language, px, bold=False):
    f = QFont(QApplication.font())
    f.setFamilies(list(theme.font_families(language)))
    f.setPixelSize(max(1, round(px * sc._f())))
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


# --- the list ------------------------------------------------------------------------------------------------------- #
class FillList(QWidget):
    """The cards, painted: only the rows in view are drawn (a fill of thousands scrolls as one of seven). A click or
    ↑ / ↓ lights a row (`lit`: its index)."""
    lit = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards, self.language, self.at = [], "ja", 0
        self.tops = [0]                      # each row's top, then the list's bottom (px)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(S.FP_LIST_NAME)
        self.setToolTip(S.FP_LIST_TIP)
        self.setMouseTracking(True)

    def set_cards(self, cards, language):
        self.cards, self.language, self.at = list(cards), language, 0
        f = sc._f()
        tops = [0]
        for card in self.cards:
            tops.append(tops[-1] + round((2 * ROW_PAD + LINE_H * max(1, len(card.lines))) * f))
        self.tops = tops
        self.setFixedHeight(max(1, tops[-1]))
        self.update()

    def sizeHint(self):
        return QSize(round(480 * sc._f()), max(1, self.tops[-1]))

    def light(self, index):
        if not self.cards:
            return
        index = max(0, min(len(self.cards) - 1, index))
        if index == self.at:
            return
        self.at = index
        self.update()
        self.lit.emit(index)
        scroll = self.parent().parent() if self.parent() is not None else None
        if isinstance(scroll, QScrollArea):
            scroll.ensureVisible(0, (self.tops[index] + self.tops[index + 1]) // 2, 0,
                                 (self.tops[index + 1] - self.tops[index]) // 2 + 2)

    def row_at(self, y):
        index = bisect.bisect_right(self.tops, y) - 1
        return index if 0 <= index < len(self.cards) else None

    def mousePressEvent(self, event):
        index = self.row_at(event.position().y())
        if index is not None:
            self.light(index)
        self.setFocus(Qt.FocusReason.MouseFocusReason)

    def keyPressEvent(self, event):
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(event.key())
        if step is None:
            super().keyPressEvent(event)
            return
        self.light(self.at + step)

    def paintEvent(self, event):
        if not self.cards:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        f, w = sc._f(), self.width()
        ink, dim, faint, accent = sc._c("ink"), sc._c("ink-dim"), sc._c("ink-faint"), sc._c("accent")
        line = sc._c("line")
        word_font, body = _font(self.language, WORD_PX, bold=True), _font(self.language, TEXT_PX)
        struck = QFont(body)
        struck.setStrikeOut(True)
        first = max(0, bisect.bisect_right(self.tops, event.rect().top()) - 1)
        last = min(len(self.cards), bisect.bisect_right(self.tops, event.rect().bottom()))
        x_was = (ROW_PAD + WORD_W + GLYPH_W) * f
        x_arrow = x_was + WAS_W * f
        x_new = x_arrow + ARROW_W * f
        for i in range(first, last):
            card, top, bottom = self.cards[i], self.tops[i], self.tops[i + 1]
            if i == self.at:
                lit = QColor(accent)
                lit.setAlphaF(0.12)
                p.fillRect(QRectF(0, top, w, bottom - top), lit)
                p.fillRect(QRectF(0, top, 3 * f, bottom - top), accent)
            p.setPen(QPen(line, 1))
            p.drawLine(0, bottom - 1, w, bottom - 1)
            p.setFont(word_font)
            p.setPen(ink)
            fm = QFontMetricsF(word_font)
            p.drawText(QRectF(ROW_PAD * f + 4 * f, top, WORD_W * f - 8 * f, bottom - top),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       fm.elidedText(scrub.shown(card.word), Qt.TextElideMode.ElideRight, WORD_W * f - 8 * f))
            for n, (key, before, after) in enumerate(card.lines):
                y = top + (ROW_PAD + LINE_H * n) * f
                band = QRectF(0, y, w, LINE_H * f)
                p.setFont(body)
                p.setPen(dim)
                p.drawText(QRectF((ROW_PAD + WORD_W) * f, y, GLYPH_W * f, LINE_H * f), Qt.AlignmentFlag.AlignCenter,
                           GLYPHS.get(key, "·"))
                if key == COLOUR:                            # his text stays: once, across the row, in its colours
                    p.fillRect(QRectF(x_was, band.top() + 4 * f, 2 * f, LINE_H * f - 8 * f), accent)
                    _paint_line(p, QFontMetricsF(body), after, x_was + 7 * f, y, max(1.0, w - x_was - 10 * f),
                                LINE_H * f, ink)
                    continue
                was = text(before)
                if was:                                      # his own text, struck: Every field writes over it
                    p.setFont(struck)
                    p.setPen(dim)
                    fm = QFontMetricsF(struck)
                    p.drawText(QRectF(x_was, y, WAS_W * f - 6 * f, LINE_H * f), Qt.AlignmentFlag.AlignVCenter,
                               fm.elidedText(scrub.shown(was), Qt.TextElideMode.ElideRight, WAS_W * f - 6 * f))
                else:                                        # empty now: a dashed slot
                    pen = QPen(faint, 1, Qt.PenStyle.DashLine)
                    p.setPen(pen)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(QRectF(x_was, y + 6 * f, 28 * f, LINE_H * f - 12 * f), 3, 3)
                p.setFont(body)
                p.setPen(faint)
                p.drawText(QRectF(x_arrow, y, ARROW_W * f, LINE_H * f), Qt.AlignmentFlag.AlignCenter, "→")
                p.fillRect(QRectF(x_new, band.top() + 4 * f, 2 * f, LINE_H * f - 8 * f), accent)
                _paint_line(p, QFontMetricsF(body), after, x_new + 7 * f, y, max(1.0, w - x_new - 10 * f), LINE_H * f,
                            ink)
        p.end()


# --- the place: the bar, and the list in the options' place --------------------------------------------------------- #
class FillPlace(QWidget):
    """*Fill cards…* (or *✓ N cards filled* · *↺ Restore*) under *when*; pressed, the list with *‹ Back* · *Fill N cards*.
    `page`: the Settings page (its settings, language and the job registry)."""
    opened = pyqtSignal(bool)            # the list in the options' place (True), or the options back (False)
    lit = pyqtSignal(object)             # the lit row's note, with what the fill writes in it; None: his card again

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.language = page.language
        self.keeper = V.SessionKeeper()
        self.relay = bridge.Relay(self)
        self.relay.said.connect(self._said)
        self.result = self.listed = None     # the preview on screen and its list
        self.asked = None                    # the cards the last preview found (the button's N), while it holds
        self.filled = None                   # the last fill's report, while its ✓ and Restore show
        self.restorable = False              # a fill refused or cut short: Restore is offered (its question says what)
        self.writing = None                  # (job or None, its stop) while a Fill or a Restore is live
        self.asking = None                   # the Restore question while it is open
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        # the bar: a line (what happened) · ✓ N filled · ↺ Restore · Fill cards…
        self.bar = QWidget(self)
        line = QHBoxLayout(self.bar)
        line.setContentsMargins(0, 0, 0, 0)
        self.said = QLabel(self.bar)
        self.said.setObjectName("settingshelp")
        self.said.setWordWrap(True)
        line.addWidget(self.said, 1)
        line.addStretch(1)                   # (the buttons at their own size, on the right, with or without a line)
        self.done = QLabel(self.bar)
        self.done.setObjectName("settingshelp")
        line.addWidget(self.done)
        self.restore = self._button(S.FP_RESTORE, S.FP_RESTORE_TIP, self.on_restore, self.bar)
        line.addWidget(self.restore)
        self.ask = self._button(S.FP_ASK, S.FP_ASK_TIP, self.on_ask, self.bar)
        line.addWidget(self.ask)
        box.addWidget(self.bar)
        # the list, with its head and its foot
        self.sheet = QWidget(self)
        sheet = QVBoxLayout(self.sheet)
        sheet.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.title = QLabel(self.sheet)
        self.title.setObjectName("settingslabel")
        head.addWidget(self.title, 1)
        self.replacing = QLabel(self.sheet)
        self.replacing.setObjectName("settingshelp")
        self.replacing.setToolTip(S.FP_REPLACE_TIP)
        self.replacing.setStyleSheet(f"color: {sc._c('warn').name()};")
        head.addWidget(self.replacing)
        sheet.addLayout(head)
        self.list = FillList()
        self.list.lit.connect(self._lit)
        self.scroll = QScrollArea(self.sheet)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.list)
        sheet.addWidget(self.scroll)
        self.stay = QLabel(self.sheet)
        self.stay.setObjectName("settingshelp")
        self.stay.setToolTip(S.FP_STAY_TIP)
        sheet.addWidget(self.stay)
        foot = QHBoxLayout()
        self.back = self._button(S.FP_BACK, S.FP_BACK_TIP, self.close_list, self.sheet)
        foot.addWidget(self.back)
        self.wait = QLabel(self.sheet)       # a wait for another Anki writer, said where Fill was pressed
        self.wait.setObjectName("settingshelp")
        self.wait.setWordWrap(True)
        foot.addWidget(self.wait, 1)
        self.go = self._button(S.FP_GO.format(n=0), S.FP_GO_TIP, self.on_fill, self.sheet)
        self.go.setProperty("kind", "primary")
        foot.addWidget(self.go)
        sheet.addLayout(foot)
        box.addWidget(self.sheet)
        keeper = self.keeper
        self.destroyed.connect(lambda _o=None: bridge.run_in_worker(keeper.close))
        self._paint_bar()
        self.sheet.setVisible(False)

    def _button(self, label, tip, slot, parent):
        button = QPushButton(label, parent)
        button.setToolTip(tip)
        button.setAccessibleName(label.strip("‹↺ ").strip())
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _c=False: slot())
        press.room(button)
        return button

    @property
    def is_open(self):
        return not self.sheet.isHidden()

    def _settings(self):
        saved = self.page._settings()
        return V.engine_settings(saved, self.language, V.Choices.from_settings(saved))

    # --- the bar ------------------------------------------------------------------------------------------- #
    def _paint_bar(self, line=None):
        """The bar as things stand: *✓ N cards filled* and *↺ Restore* after a fill (Restore also after a fill that was
        refused or cut short), and *Fill cards…* always. `line`: what happened (None: the line kept)."""
        n = len((self.filled or {}).get("written") or ())
        self.done.setText(S.FP_FILLED_ONE if n == 1 else S.FP_FILLED.format(n=n))
        self.done.setVisible(n > 0)
        self.restore.setVisible(n > 0 or self.restorable)
        self.ask.setText(S.FP_ASK if self.asked is None else (S.FP_ASK_ONE if self.asked == 1
                                                               else S.FP_ASK_N.format(n=self.asked)))
        if line is not None:
            self._say(line)

    def _say(self, line):
        self.said.setText(line)
        self.said.setVisible(bool(line))
        self.wait.setText(line if self.is_open else "")

    def _key(self):
        """What a preview is made for: the language, Backfill's choices, *every word* under Pitch, and *When I press* (a
        list never opens under *By itself*)."""
        saved = self.page._settings()
        return (V.Choices.from_settings(saved).key(self.language), backfill._colours(saved),
                saved.get("junban_auto_backfill") is True)

    def stale(self):
        """The options changed: a preview on screen (or on its way) describes other cards — the options come back, a
        fill pressed but not yet writing is called off; the ✓ goes."""
        self.asked = self.filled = None
        self.restorable = False
        was_open = self.is_open
        self._call_off()
        if was_open:
            self.close_list()
        self._paint_bar(S.FP_PREVIEW_STALE if was_open else "")

    def set_language(self, language):
        """The window's language changed: its cards are other cards."""
        self.language = language
        self.asked = self.filled = None
        self.restorable = False
        self._call_off()
        if self.is_open:
            self.close_list()
        self._paint_bar("")

    def _call_off(self):
        """A Fill or Restore pressed but not yet writing stops there (a write under way finishes its batch)."""
        if self.writing is None:
            return
        job, stop = self.writing
        stop.set()
        registry = getattr(self.page.services, "registry", None)
        if job is not None and registry is not None:
            registry.cancel(job.id)

    # --- the preview ----------------------------------------------------------------------------------------- #
    def on_ask(self):
        if self.writing is not None:                          # one job at a time on the session (`SessionKeeper`)
            self._paint_bar(S.FP_BUSY)
            return
        language, key = self.language, self._key()
        self._paint_bar("")
        press.run(self.ask, f"card_fill:preview:{language}", preview_work, self._settings(), self.keeper,
                  then=lambda got: self._previewed(got, language, key),
                  failed=lambda info: self._paint_bar(S.FP_PREVIEW_FAILED.format(why=info[0])))

    def _previewed(self, got, language, key=None):
        if not _alive(self) or language != self.language:
            return
        if key is not None and key != self._key():            # the options moved while it read: other cards
            self._paint_bar(S.FP_PREVIEW_STALE)
            return
        if isinstance(got, dict):                             # Anki closed, or not answering: nothing written
            self._paint_bar(S.FP_PREVIEW_FAILED.format(why=got.get("problem") or ""))
            return
        result, listed = got
        self.result, self.listed = result, listed
        n = len(listed.cards)
        self.asked = n
        self.title.setText(S.FP_TITLE_NONE if not n else (S.FP_TITLE_ONE if n == 1 else S.FP_TITLE.format(n=n)))
        self.replacing.setText(S.FP_REPLACE.format(n=listed.replace) if listed.replace else "")
        self.replacing.setVisible(bool(listed.replace))
        self.stay.setText(S.FP_STAY.format(n=listed.stay) if listed.stay else "")
        self.stay.setVisible(bool(listed.stay))
        self.list.set_cards(listed.cards, language)
        self.scroll.setFixedHeight(min(self.list.tops[-1], round(LIST_MAX * sc._f())) + 2 if n else 0)
        self.scroll.setVisible(bool(n))
        self.go.setText(S.FP_GO_ONE if n == 1 else S.FP_GO.format(n=n))
        self.go.setVisible(bool(n))
        self.go.setAccessibleName(self.go.text())
        self._paint_bar("")
        self.bar.setVisible(False)
        self.sheet.setVisible(True)
        self.opened.emit(True)
        if n:
            self._lit(0)
            self.list.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.back.setFocus(Qt.FocusReason.OtherFocusReason)

    def _lit(self, index):
        cards = self.listed.cards if self.listed is not None else ()
        if 0 <= index < len(cards):
            self.lit.emit(card_note(self.result, cards[index].note_id))

    def close_list(self):
        """*‹ Back*: the options again; a fill pressed but not yet writing is called off (nothing written)."""
        if not self.is_open:
            return
        self._call_off()
        self.result = self.listed = None
        self.wait.setText("")
        self.sheet.setVisible(False)
        self.bar.setVisible(True)
        self.opened.emit(False)
        self.lit.emit(None)
        self.ask.setFocus(Qt.FocusReason.OtherFocusReason)
        self._let_session_go()

    def _let_session_go(self):
        """The session (its databases, the tagger) closed on a worker once no list or job needs it: the next preview
        opens it afresh — a パターン set rebuilt meanwhile, the known words and settings as they are then."""
        if self.writing is None and not self.is_open:
            bridge.run_in_worker(self.keeper.close)

    # --- Fill and Restore: `backfill` jobs ------------------------------------------------------------------- #
    def _write(self, control, key, label, make, then):
        """`make(stop)`'s work as a `backfill` job (one Anki writer in this process), its states on `control`'s press;
        `then(report)` on the window's thread (None: never started, nothing written). Each write has its own `stop`: a
        cancelled one never refuses the next."""
        p = press.begin(control, key)
        if p is None:
            return
        stop = threading.Event()
        work = make(stop)
        self.writing = (None, stop)

        def finish(report):
            ok = isinstance(report, dict) and (report.get("ok") or bool(report.get("written")))
            press.end(p, failed=not ok, why=None if ok else S.FP_NOTHING)
            self.writing = None
            then(report)
            if _alive(self):
                self._let_session_go()
        registry = getattr(self.page.services, "registry", None)
        if registry is None:                                  # (a page with no shell: the engine's lock still holds)
            bridge.run_in_worker(work, then=finish, failed=lambda info: finish(None))
            return
        job = V.submit_write(registry, label, work, lambda report: self.relay.call((finish, report)), stop)
        if job is None:
            finish(None)
        elif self.writing is not None and self.writing[1] is stop:
            self.writing = (job, stop)

    def _said(self, item):
        then, report = item
        then(report)

    def on_fill(self):
        planned, language = self.result, self.language
        if not planned or not planned.get("edits") or self.writing is not None:
            return
        settings = self._settings()
        self._write(self.go, f"card_fill:fill:{language}", S.BF_JOB_FILL,
                    lambda stop: noting_unfinished(V.fill_work(settings, self.keeper, planned, stop, self._waiting),
                                                   language),
                    lambda report: self._filled(report, language))

    def _filled(self, report, language):
        if not _alive(self) or language != self.language:     # (another language's bar since: not this one's)
            return
        self.close_list()
        self.asked = None
        if report is None:
            self._paint_bar(S.FP_NOTHING)
            return
        if report.get("written"):
            self.filled = report
        self.restorable = bool(report.get("failures") or report.get("unfinished_fill"))
        problems = [p for p in report.get("problems") or () if p]
        line = "" if report.get("ok") and not report.get("skipped") else " ".join(
            [report.get("message") or ""] + problems[:1]).strip()
        if report.get("skipped") and not report.get("written"):       # every field shown was changed since
            line = S.FP_SKIPPED.format(n=report["skipped"])
        self._paint_bar(line)

    def on_restore(self):
        """Restore, as Backfill's own window does it: what it would put back read first (`restore_plan`: one of
        Connect's unfinished fills before the fills' snapshot), then asked — the question says which, No by default."""
        language = self.language
        if self.writing is not None or self.asking is not None:
            return
        p = press.begin(self.restore, f"card_fill:restore:{language}")
        if p is None:
            return

        def planned(plan):
            press.end(p)
            if not _alive(self) or plan is None or plan.language != self.language:
                return
            if plan.kind == "nothing":
                self.filled, self.restorable = None, False
                self._paint_bar(S.BF_NOTHING_FILLED)
                return
            self.asking = confirm.ask(self, plan.title(), plan.line, S.BF_ASK_RESTORE_YES, S.BF_ASK_RESTORE_YES_TIP,
                                      default_no=True, on_answer=lambda yes: self._restore_answered(plan, yes))
        bridge.run_in_worker(V.restore_plan, language, then=planned,
                             failed=lambda info: (press.end(p, failed=True, why=info[0]),
                                                  self._paint_bar(S.FP_NOTHING)))

    def _restore_answered(self, plan, yes):
        self.asking = None
        if not yes or not _alive(self):
            return
        if plan.language != self.language or self.writing is not None:
            self._paint_bar(S.BF_LOOK_AGAIN)
            return
        settings = self._settings()
        self._write(self.restore, f"card_fill:restore:{plan.language}", S.BF_JOB_RESTORE,
                    lambda stop: V.restore_work(plan, settings, stop, self._waiting),
                    lambda report: self._restored(report, plan))

    def _restored(self, report, plan):
        if not _alive(self) or plan.language != self.language:
            return
        if report is None:
            self._paint_bar(S.FP_NOTHING)
            return
        if report.get("ok") and plan.kind == "snapshot":     # (Connect's run put back: his own fill still stands)
            self.filled, self.restorable = None, False
        elif report.get("ok"):
            self.restorable = False
        problems = [p for p in report.get("problems") or () if p]
        self._paint_bar(S.FP_RESTORED.format(message=" ".join([report.get("message") or ""] + problems[:1]).strip()))

    def _waiting(self, holder):
        """Another Anki writer holds the lock (a worker's call): said where the press was (the list's foot, or the bar)."""
        self.relay.call((self._say, anki_connect.waiting_line(holder)))


def _alive(widget):
    try:
        from PyQt6 import sip
        return widget is not None and not sip.isdeleted(widget)
    except ImportError:                     # (sip ships with PyQt6)
        return True
