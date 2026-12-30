"""The Stats page's JLPT section (YARDSTICK, 3.0.30; TheForge tracks/window/work/yardstick/SPEC.md § 2.1–2.2, look.html
§ B–C; STATS-BUILD, Sonic's STATS-R2 picks of 2026-12-19, tracks/window/work/stats-r2/): the tile's five bars again as
the level switch (4A: three tones, each bar's figure at its end, the chips their legend), then two views —

- **Words**, the level's word grid, **Coming up** pressed when it opens (a level with nothing coming up opens on every
  word): known quiet, coming up lit (the study order's first meeting first), not in your library faint. Coming up's
  first two groups are named by the show you'll meet them in (3B), then the rest; the grid places its words a batch
  at a time and the next batch as the scroll nears its end (3A: no *more* to press). **The panel beside the grid**
  (1B): resting on a word (the bubble's 380 ms) fills it — the word, its reading, the journey's meaning
  (`journey_render.Meanings`) and a few of your lines (the one picker), read for that word on a worker once and kept
  — with ✓ (known; the toast's Undo) and ⛏ (a card asked of Connect, as the journey's *Add now*), glyphs whose words
  are in the hover. A known word's panel has no buttons; a word not in your library has its meaning and ✓ only.
  **The words Surasura can't count yet are in the fold** (JLPT-APART): the same grid and panel (`Beside`), made when
  the fold is first opened; ✓ marks that one word (`grammar_marks.WORDS`, never KnownWord.json: 年 とし is not ねん), and
  it is one of the level's known words from then on. No ⛏ there: Connect and Swap make a card by a word's key.
- **〜 Grammar**, the grammar points the last Generate found in your content (`results/grammar_ja.json`,
  `jlpt.grammar_now`): waiting ones ranked by the lines each unlocks, each with a line of your own and the grammar
  marked in it, filled in as you scroll (3A); resting on a row shows its card (2A): how it is formed and up to six of
  your lines, all kept in the table (no read at the hover). Met and the rest folded. ✓ *I know this* writes through
  `grammar_marks` (the toast's Undo takes it back).

The tile's figures come with the page's read (`stats.jlpt_levels`); the grid and the grammar are read when the section
opens, on a worker (`_detail`). Speed (PERF-PROBE's leads, STATS-R2 README): no graphics effect, no per-widget
stylesheet; the grid is one painted widget that paints only its exposed part and repaints the two cells a hover
changes; a tooltip is asked only on a rest; grammar rows are made once per change of the list, never per draw.
Japanese only: the page never shows this section for another language."""
import functools
import os
from bisect import bisect_right
from collections import Counter

from PyQt6 import sip
from PyQt6.QtCore import QAbstractListModel, QEvent, QModelIndex, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, \
    pyqtSignal
from PyQt6.QtGui import QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QAbstractItemView, QApplication, QButtonGroup, QFrame, QHBoxLayout, QListView, \
    QPushButton, QScrollArea, QSizePolicy, QStyledItemDelegate, QVBoxLayout, QWidget

from app import jlpt, scrub, theme
from app.qt import bridge, press, rows, strings
from app.qt import stats_parts as parts
from app.qt.rows import TEXT
from app.qt.stats_board import LevelBars, jlpt_headline
from app.qt.windows import say_in_bar
from app.qt.word_lists_strings import WORD_LISTS_UNCHANGED
from app.services import window_idle
from app.services.jlpt_words import mark_span  # noqa: F401  (the grammar's mark; tests read it here)

SHOWN = 120                     # grid cells placed a batch: the first at open, the next as the scroll nears the end
AHEAD = 1.0                     # ... the next batch once the placed end is this many views below the view's bottom
PEEK_LINES = 3                  # the panel's lines (the picker's best first)
CARD_LINES = 6                  # the grammar card's lines (the table keeps `jlpt.EXAMPLES`)
SETTLE_PASSES = 10              # `settle`'s layout passes: one a level a size climbs, the grid's to the page's body
GRAMMAR_ROW = Qt.ItemDataRole.UserRole + 1      # a grammar list row's (Point, its table row)


def settle():
    """The layouts a redraw asked for done now, in this turn, so its paint is the only one: each pass climbs one level
    (the grid, its row, the Words view, the section, the page's body), and a paint between two passes painted the
    section again at a size it only passed through (a level switch painted it three times, STATS-BUILD s4). As
    Settings' `_settle`."""
    for _ in range(SETTLE_PASSES):
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)


def _detail(language, settings, wanted=None):
    """(A worker.) What the open section draws: the library's JLPT read (`jlpt.read`: counts and the known tests), the
    study order's first files and the show each place is in (3B's names), the last Generate's grammar table and the
    grammar points marked known. None, nothing read, when `wanted()` says a newer read was asked before this began."""
    if wanted is not None and not wanted():
        return None
    from app.services import library_reader
    return library_reader.run_paused(_read_detail, language, settings)


def _read_detail(language, settings):
    """(`_detail`'s read itself: the collector paused through it.)"""
    from app.path_utils import get_user_file
    from app.services import grammar_marks, jlpt_words
    got = jlpt.read(language, settings)
    first = jlpt.first_files(language) if got is not None else {}
    results = get_user_file("results")
    shows = jlpt_words.place_shows(results) if got is not None else {}
    # the table, folded here at once when the last Generate's lines are newer than it (option D: its background
    # step hasn't run yet) — read only, on this worker
    grammar = jlpt.grammar_now(settings or {}, results) if language == "ja" else None
    # every level's cells here, once a read: a level switch on the window's thread makes none
    cells = {level: jlpt.cells(level, got.counts, got.known, got.aside, first, got.marked) for level in jlpt.LEVELS} \
        if got is not None else {}
    jlpt.places()                                     # (what a ✓ looks up: worked out here, not under the first one)
    jlpt_words.warm(language)                         # the panel's first rest finds its modules imported
    return {"read": got, "first": first, "shows": shows, "grammar": grammar, "cells": cells,
            "known_points": set(grammar_marks.known(language))}


def _scroll_area(w):
    while w is not None and not isinstance(w, QScrollArea):
        w = w.parentWidget()
    return w


def paint_line(p, x, y_mid, width, text, span, role, ink, mark):
    """One of the learner's lines on one row, elided at `width` (the whole line in the hover), the word or grammar at
    `span` marked — `mark` "new": the dotted amber underline (a new thing, ruled 12-15), "known": the accent's ink, None:
    plain. -> whether it was cut."""
    fm = TEXT.metrics(role)
    full = scrub.shown(text)                              # (a picture: its names scrubbed before the cut; a line the
    if full != text:                                      #  scrub changed keeps no mark, its span no longer fits)
        span = None
    shown = fm.elidedText(scrub.shown(text), Qt.TextElideMode.ElideRight, max(0, int(width)))
    TEXT.draw(p, x, y_mid, shown, role, width + 2, ink, elide=False)
    cut = shown != full
    if span is not None and mark:
        start, end = span
        room = len(shown) - (1 if cut else 0)
        end = min(end, room)
        if start < end:
            x0 = x + fm.horizontalAdvance(shown[:start])
            x1 = x + fm.horizontalAdvance(shown[:end])
            if mark == "known":
                TEXT.draw(p, x0, y_mid, shown[start:end], role, x1 - x0 + 2, rows.c("accent"), elide=False)
            else:
                pen = QPen(rows.c("warn"), max(1.5, parts.px(2)))
                pen.setStyle(Qt.PenStyle.DotLine)
                p.save()
                p.setPen(pen)
                y = y_mid + fm.height() / 2 + parts.px(1)
                p.drawLine(QPointF(x0, y), QPointF(x1, y))
                p.restore()
    return cut


class WordGrid(QWidget):
    """A level's words as cells in rows (stats-r2 4A): coming up lit (the tablet, the mid tone's edge), known quiet (its
    ink, a hairline), not in your library faint (a dashed edge); a group's head over its cells (3B). One painted widget:
    `place_more` places the next batch of cells after the last (3A), `paintEvent` paints the exposed part only, a hover
    repaints the two cells it changed; resting on a cell (the bubble's delay) says `rested(cell)`, a press says it at
    once. No tooltip on a cell: the panel beside is its card."""

    rested = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cells = []                 # every cell shown (the chip's), in order
        self.heads = {}                 # {index of a group's first cell: its words} (3B)
        self.items = []                 # placed: [(rect, cell index or None, head words or None)], top to bottom
        self._tops = []                 # ... each item's top (the hit test's bisect)
        self.placed = 0                 # cells placed so far
        self.hover = None               # the item under the pointer
        self.known_now = set()          # keys marked ✓ here: painted known in place until the next read
        self.peeked = None              # the key the panel shows (its cell keeps the hover's ring)
        self._at = {}                   # a placed cell's key -> its item (a cell repainted alone)
        self._x = self._y = 0.0
        self._rest = QTimer(self)
        self._rest.setSingleShot(True)
        self._rest.setInterval(theme.MOTION["tooltip-delay"])
        self._rest.timeout.connect(self._rested)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(0)

    # --- placing ---------------------------------------------------------------------------------------------- #
    def set_cells(self, cells, heads=None, keep=False):
        """The cells to show and their groups' heads ({first cell's index: words}); the first batch placed (`keep`: as
        many as were, so the page keeps its place). The same cells under new head words: those heads alone."""
        cells, heads = list(cells), dict(heads or {})
        if (cells, heads) == (self.cells, self.heads):
            return
        if cells == self.cells and heads.keys() == self.heads.keys():
            self.heads = heads
            for k, (rect, index, head) in enumerate(self.items):
                if head is not None and k + 1 < len(self.items) and heads[self.items[k + 1][1]] != head:
                    self.items[k] = (rect, index, heads[self.items[k + 1][1]])
                    self.update(rect.toAlignedRect())
            return
        self.cells, self.heads = cells, heads
        self._replace(max(SHOWN, self.placed) if keep else SHOWN)

    def _replace(self, count):
        self.items, self._tops, self.placed, self.hover, self._at = [], [], 0, None, {}
        self._x = self._y = 0.0
        self.place_more(count)
        self.update()

    def _metrics(self):
        fm = QFontMetrics(self.font())
        return fm, parts.px(10), parts.px(6), fm.height() + parts.px(10)

    def place_more(self, count=SHOWN):
        """The next `count` cells placed after the last (one text measure each); the height grows to hold them.
        -> how many were placed."""
        start = self.placed
        stop = min(len(self.cells), start + count)
        if stop <= start and self.items:
            return 0
        fm, pad, gap, high = self._metrics()
        width = max(1, self.width())
        head_h = TEXT.metrics("eyebrow").height() + parts.px(10)
        x, y = self._x, self._y
        for i in range(start, stop):
            if i in self.heads:
                if x or i:
                    y += (high + gap if x else 0) + (parts.px(12) if i else 0)
                self.items.append((QRectF(0, y, width, head_h), None, self.heads[i]))
                self._tops.append(y)
                x, y = 0, y + head_h
            w = fm.horizontalAdvance(scrub.shown(self.cells[i].word)) + 2 * pad
            if x and x + w > width:
                x, y = 0, y + high + gap
            self._at[self.cells[i].key] = len(self.items)
            self.items.append((QRectF(x, y, w, high), i, None))
            self._tops.append(y)
            x += w + gap
        self._x, self._y = x, y
        self.placed = stop
        self.setFixedHeight(int(y + high) + 1 if self.items else 0)
        return stop - start

    def more_left(self):
        return self.placed < len(self.cells)

    def ensure(self, bottom):
        """3A: batches placed until the placed end is past `bottom` (in this widget's coordinates) or none are left."""
        grew, was = False, self.height()
        while self.more_left() and self.height() < bottom:
            if not self.place_more(SHOWN):
                break
            grew = True
        if grew:                                          # only the part added (often below the view: no paint)
            self.update(0, max(0, was - self._metrics()[3] - parts.px(6)), self.width(), self.height())
        return grew

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width() and self.cells:
            self._replace(max(SHOWN, self.placed))

    def restyle(self):
        if self.cells:
            self._replace(max(SHOWN, self.placed))

    # --- the pointer ------------------------------------------------------------------------------------------ #
    def item_at(self, pos):
        """The placed cell item under `pos` (its index in `items`), None off every cell: a bisect to its row, then that
        row's few cells."""
        pos = QPointF(pos)
        k = bisect_right(self._tops, pos.y()) - 1
        while k >= 0:                                     # this row's items share its top; rows above end above
            rect, index, _head = self.items[k]
            if rect.bottom() < pos.y():
                break
            if index is not None and rect.contains(pos):
                return k
            k -= 1
        return None

    def cell_at(self, pos):
        k = self.item_at(pos)
        return self.cells[self.items[k][1]] if k is not None else None

    def update_key(self, key):
        """The cell of `key` repainted alone (a ✓, the panel's word): never the whole grid."""
        k = self._at.get(key)
        if k is not None and k < len(self.items):
            self.update(self.items[k][0].adjusted(-1, -1, 1, 1).toAlignedRect())

    def set_peeked(self, key):
        """The word the panel shows: its cell lit, the cell it moves from back (those two repainted)."""
        if key != self.peeked:
            old, self.peeked = self.peeked, key
            self.update_key(old)
            self.update_key(key)

    def _set_hover(self, k):
        if k == self.hover:
            return
        for old in (self.hover, k):
            if old is not None and old < len(self.items):
                self.update(self.items[old][0].adjusted(-1, -1, 1, 1).toAlignedRect())
        self.hover = k

    def mouseMoveEvent(self, event):
        k = self.item_at(event.position())
        if k != self.hover:
            self._set_hover(k)
            if k is None:
                self._rest.stop()
            else:
                self._rest.start()           # (a restart, never a tooltip: the rest is what reads)
        tips = getattr(self.window(), "tooltips", None)
        if tips is not None:
            tips.hide_part_unless(self, event.position().toPoint())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._rest.stop()
        self._set_hover(None)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        k = self.item_at(event.position())
        if k is not None:
            self._rest.stop()
            self.rested.emit(self.cells[self.items[k][1]])
        super().mousePressEvent(event)

    def _rested(self):
        if self.hover is not None and self.hover < len(self.items):
            self.rested.emit(self.cells[self.items[self.hover][1]])

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:          # only a cut group head says its whole name
            pos = QPointF(e.pos())
            for rect, index, head in self.items:
                if head is not None and rect.contains(pos):
                    if TEXT.metrics("eyebrow").horizontalAdvance(head) > rect.width():
                        tips = getattr(self.window(), "tooltips", None)
                        if tips is not None:
                            tips.request(self, rect.toAlignedRect(), head)
                        return True
                    break
            e.ignore()
            return True
        return super().event(e)

    # --- the picture ------------------------------------------------------------------------------------------ #
    def paintEvent(self, event):
        exposed = QRectF(event.rect())
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = parts.px(6)
        fm = QFontMetrics(self.font())
        k = max(0, bisect_right(self._tops, exposed.top() - fm.height() * 3) - 1)
        dashed = QPen(rows.c("line-hi"), 1)
        dashed.setStyle(Qt.PenStyle.DashLine)
        none = Qt.BrushStyle.NoBrush                      # each look's pen, fill and ink: once a paint, not a cell
        looks = {"lit": (QPen(rows.c("accent"), 1), rows.c("accent-wash"), rows.c("ink")),
                 "waiting": (QPen(rows.c("jlpt-coming"), 1), rows.c("raised"), rows.c("ink")),
                 "known": (QPen(rows.c("line"), 1), none, rows.c("jlpt-known-ink")),
                 "apart": (QPen(rows.c("line-hi"), 1), none, rows.c("ink")),
                 None: (dashed, none, rows.c("ink-faint"))}
        head_ink = rows.c("ink-faint")
        for k in range(k, len(self.items)):
            rect, index, head = self.items[k]
            if rect.top() > exposed.bottom():
                break
            if not rect.intersects(exposed):
                continue
            if head is not None:
                TEXT.draw(p, rect.x(), rect.center().y(), head, "eyebrow", rect.width(), head_ink)
                continue
            cell = self.cells[index]
            r = rect.adjusted(0.5, 0.5, -0.5, -0.5)
            state = "known" if cell.key in self.known_now else cell.state
            lit = k == self.hover or cell.key == self.peeked
            pen, brush, ink = looks["lit" if lit else state if state in looks else None]
            p.setPen(pen)
            p.setBrush(brush)
            p.drawRoundedRect(r, radius, radius)
            p.setPen(ink)
            p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), scrub.shown(cell.word))
        p.end()


class WordPanel(QWidget):
    """1B: the panel beside the grid — the word the pointer rested on, its reading and where it is (*In your library
    34×* · *✓ You know it*), the journey's meaning, a few of your lines (the word marked, each line's source under it;
    a long one cut, whole in the hover), then ✓ and ⛏ (glyphs; their words in the hover). Its height is held for the
    lines before they land, so nothing jumps. Painted, its two buttons real (Tab, the wiring walk)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cell = None
        self.look = None                    # jlpt_words.Look, None while it is being read
        self.known = False                  # the word is known (✓ here, or the Known chip's): no buttons
        self.asked = False                  # ⛏ pressed: its card is on its way
        self.mine = False                   # ⛏ is drawn (Connect may make cards; the word has a line)
        self.cut = []                       # [(rect, whole text)] of what was cut: the hover says it whole
        self.setAccessibleName(strings.JLPT_PANEL_NAME)
        self.know = QPushButton(strings.JLPT_PANEL_KNOW, self)
        self.card = QPushButton(strings.JLPT_PANEL_CARD, self)
        for b, tip in ((self.know, strings.JLPT_PANEL_KNOW_TIP), (self.card, strings.JLPT_PANEL_CARD_TIP)):
            b.setProperty("kind", "statschip")
            b.setToolTip(tip)
            b.setAccessibleName(tip.split("\n")[0])
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            press.room(b)
            b.setVisible(False)
        self.restyle()

    def restyle(self):
        self.pad = parts.px(16)
        self.line_h = TEXT.metrics("stats-peek-line").height() + TEXT.metrics("stats-peek-source").height() + parts.px(8)
        self.setFixedWidth(parts.size("stats-word-panel-w"))
        high = (self.pad * 2 + TEXT.metrics("stats-peek-word").height() + TEXT.metrics("stats-peek-meaning").height()
                + parts.px(12) + PEEK_LINES * self.line_h + parts.px(12) + parts.px(32))
        self.setFixedHeight(high)
        self._lay()

    def show_word(self, cell, known, look=None, mine=False, asked=False):
        """The word (at once: the cell holds it and its reading) and, once read, `look`."""
        self.cell, self.known, self.look, self.mine, self.asked = cell, known, look, mine, asked
        self._lay()

    def show_look(self, look, mine=False):
        self.look, self.mine = look, mine
        self._lay()

    def _lay(self):
        cell = self.cell
        on = cell is not None and not self.known
        self.know.setVisible(on)
        self.know.setToolTip(strings.JLPT_PANEL_KNOW_APART_TIP if on and jlpt.is_apart(cell.key)
                             else strings.JLPT_PANEL_KNOW_TIP)
        self.card.setVisible(on and self.mine and self.look is not None and bool(self.look.lines))
        if self.asked:
            self.card.setText(strings.JLPT_PANEL_ON_WAY)
            self.card.setToolTip(strings.JLPT_PANEL_ON_WAY_TIP)
        else:
            self.card.setText(strings.JLPT_PANEL_CARD)
            self.card.setToolTip(strings.JLPT_PANEL_CARD_TIP)
        size = parts.px(32)
        x = self.pad
        for b in (self.know, self.card):
            if b.isVisibleTo(self):
                b.setGeometry(x, self.height() - self.pad - size, size + parts.px(6), size)
                x += size + parts.px(14)
        self.cut = []
        self.update()

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:
            pos = QPointF(e.pos())
            for rect, whole in self.cut:
                if rect.contains(pos):
                    tips = getattr(self.window(), "tooltips", None)
                    if tips is not None:
                        tips.request(self, rect.toAlignedRect(), whole)
                    return True
            e.ignore()
            return True
        return super().event(e)

    def mouseMoveEvent(self, event):
        tips = getattr(self.window(), "tooltips", None)
        if tips is not None:
            tips.hide_part_unless(self, event.position().toPoint())
        super().mouseMoveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c("cut"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), parts.px(10), parts.px(10))
        pad, width = self.pad, self.width() - 2 * self.pad
        cell, cut = self.cell, []
        if cell is None:
            fm = TEXT.metrics("stats-peek-meaning")
            TEXT.draw(p, pad, pad + fm.height() / 2, strings.JLPT_PANEL_EMPTY, "stats-peek-meaning", width,
                      rows.c("ink-faint"))
            p.end()
            return
        word_h = TEXT.metrics("stats-peek-word").height()
        y = pad + word_h / 2
        w, _c = TEXT.draw(p, pad, y, cell.word, "stats-peek-word", width * 0.6, rows.c(
            "jlpt-known-ink" if self.known else "ink"))
        state = strings.JLPT_CELL_STATE.get("known" if self.known else cell.state, "")
        if isinstance(state, tuple):
            state = parts.plural(state, cell.uses).format(n=parts.n(cell.uses))
        r_x = pad + w + parts.px(10)
        rw, _c = TEXT.draw(p, r_x, y + parts.px(2), cell.reading if cell.reading != cell.word else "",
                           "stats-peek-meaning", max(0, width * 0.4), rows.c("ink-dim"))
        TEXT.draw(p, r_x + rw + parts.px(10), y + parts.px(2), state, "stats-peek-source",
                  max(0, pad + width - (r_x + rw + parts.px(10))), rows.c("ink-faint"), align="right")
        y = pad + word_h + parts.px(4)
        m_fm = TEXT.metrics("stats-peek-meaning")
        look = self.look
        if look is None:                                  # being read: its room held (mocks 1A's moments)
            p.setBrush(rows.c("line-hi"))
            p.drawRoundedRect(QRectF(pad, y + m_fm.height() * 0.25, width * 0.8, m_fm.height() * 0.5), 3, 3)
            ly = y + m_fm.height() + parts.px(12)
            for share in (0.86, 0.62)[:PEEK_LINES]:
                p.drawRoundedRect(QRectF(pad, ly + parts.px(4), width * share, parts.px(10)), 3, 3)
                ly += self.line_h
        else:
            if look.meaning:
                _w, was_cut = TEXT.draw(p, pad, y + m_fm.height() / 2, look.meaning, "stats-peek-meaning", width,
                                        rows.c("ink"))
                if was_cut:
                    cut.append((QRectF(pad, y, width, m_fm.height()), look.meaning))
            ly = y + m_fm.height() + parts.px(12)
            p.fillRect(QRectF(pad, ly - parts.px(6), width, 1), rows.c("line"))
            l_fm, s_fm = TEXT.metrics("stats-peek-line"), TEXT.metrics("stats-peek-source")
            if not look.lines and (cell.uses > 0 or jlpt.is_apart(cell.key)):
                TEXT.draw(p, pad, ly + l_fm.height() / 2, strings.JLPT_PANEL_NO_LINES, "stats-peek-source", width,
                          rows.c("ink-faint"))
            for line in look.lines[:PEEK_LINES]:
                if paint_line(p, pad, ly + l_fm.height() / 2, width, line.text, line.span, "stats-peek-line",
                              rows.c("ink"), "known" if self.known else "new"):
                    cut.append((QRectF(pad, ly, width, l_fm.height()), line.text))
                sy = ly + l_fm.height() + s_fm.height() / 2
                _w, was_cut = TEXT.draw(p, pad, sy, line.source, "stats-peek-source", width, rows.c("ink-faint"))
                if was_cut:
                    cut.append((QRectF(pad, ly + l_fm.height(), width, s_fm.height()), line.source))
                ly += self.line_h
        self.cut = cut
        p.end()


class Beside(QWidget):
    """A word grid with its panel at its right (1B): the level's words, and the fold's (JLPT-APART). `rested(cell)`,
    `know()` and `card()` say which of the two was used."""

    def __init__(self, owner, parent=None):
        super().__init__(parent)
        self.box = QHBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.grid = WordGrid(self)
        self.grid.rested.connect(lambda cell: owner._peek(cell, self))
        self.box.addWidget(self.grid, 1, Qt.AlignmentFlag.AlignTop)
        self.box.addSpacing(0)
        self.panel = WordPanel(self)                      # placed by hand: it keeps in sight as the grid scrolls
        self.panel.know.clicked.connect(lambda _c=False: owner._know_word(self))
        self.panel.card.clicked.connect(lambda _c=False: owner._card_word())
        self.lay_room()

    def lay_room(self):
        item = self.box.itemAt(1)
        if item is not None and item.spacerItem() is not None:
            item.spacerItem().changeSize(self.panel.width() + parts.px(20), 0)
            self.box.invalidate()
        self.setMinimumHeight(self.panel.height())

    def restyle(self):
        self.panel.restyle()
        self.grid.restyle()
        self.lay_room()

    def fill(self, view):
        """3A: the grid filled past `view`'s bottom (the page's viewport), then the panel in its place."""
        bottom = self.grid.mapFrom(view, QPoint(0, view.height())).y()
        if self.grid.ensure(bottom + AHEAD * view.height()):
            self.updateGeometry()
        self.place(view)

    def place(self, view):
        """1B: the panel at the grid's right, kept in sight while the grid scrolls past (never above the grid's top,
        never below its end)."""
        seen = self.mapFrom(view, QPoint(0, 0)).y() + parts.px(12)
        top = max(0, min(seen, max(self.grid.height(), self.panel.height()) - self.panel.height()))
        at = QPoint(self.grid.width() + parts.px(20), top)
        if self.panel.pos() != at:
            self.panel.move(at)


def grammar_lines(row):
    """A grammar point's card lines: the table's kept ones (`examples`, its example first), else its one example —
    each [path, line number, text] with its text."""
    got = row.get("examples") or ([row["example"]] if row.get("example") else [])
    return [ex for ex in got if isinstance(ex, (list, tuple)) and len(ex) > 2 and ex[2]][:CARD_LINES]


class GrammarModel(QAbstractListModel):
    """〜 Grammar's waiting points, ranked (`grammar_groups`): [(Point, its table row)], a list row each."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []

    def set_items(self, items):
        self.beginResetModel()
        self.items = list(items)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.items):
            return None
        point, row = self.items[index.row()]
        if role == GRAMMAR_ROW:
            return point, row
        if role == Qt.ItemDataRole.DisplayRole:
            return point.pattern
        if role == Qt.ItemDataRole.AccessibleTextRole:
            ex = row.get("example")
            return " · ".join(part for part in (point.pattern, point.level, point.meaning, _unlocks(row),
                                                ex[2] if ex and len(ex) > 2 else "") if part)
        return None


def _unlocks(row):
    return parts.plural(strings.JLPT_UNLOCKS, row.get("clear") or 0).format(
        clear=parts.n(row.get("clear") or 0), files=parts.n(row.get("files") or 0))


class GrammarDelegate(QStyledItemDelegate):
    """One waiting grammar point's row, painted (look.html § C): its pattern (≈: also an ordinary word), level and
    meaning, *unlocks n lines · m titles* at the right, a line of your own under them with the grammar marked (the
    dotted amber of a new thing) and the title it is from, and ✓ *I know this* at the row's end. Every row the same
    height. What it painted where is kept (`hits`: the ✓, a part with a hover's words) for the list's pointer."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.hits = {}                                    # row -> [(QRectF, "know" | "tip", its words)]

    def row_height(self):
        return (parts.px(8) * 2 + TEXT.metrics("settings-question").height() + parts.px(4)
                + TEXT.metrics("settings-state").height())

    def sizeHint(self, option, index):
        return QSize(max(1, option.rect.width()), self.row_height())

    def paint(self, p, option, index):
        item = index.data(GRAMMAR_ROW)
        if item is None:
            return
        point, row = item
        view = option.widget
        r = QRectF(option.rect)
        pad = parts.px(8)
        q_fm, s_fm = TEXT.metrics("settings-question"), TEXT.metrics("settings-state")
        hits = []
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # ✓ at the row's end, drawn as the page's chips are (`statschip`: its edge lit under the pointer)
        lit = getattr(view, "pointer", None) == (index.row(), "know")
        chip_w = s_fm.horizontalAdvance(strings.JLPT_KNOW) + 2 * parts.px(10)
        know = QRectF(r.right() - chip_w, r.top() + pad, chip_w, parts.px(theme.SIZES["settings-chip-h"]))
        radius = theme.RADII["settings-chip"]
        p.setPen(QPen(rows.c("accent" if lit else "line-hi"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(know.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        TEXT.draw(p, know.left(), know.center().y(), strings.JLPT_KNOW, "settings-state", know.width(),
                  rows.c("ink" if lit else "ink-dim"), align="centre")
        hits.append((know, "know", strings.JLPT_KNOW_TIP))
        right = know.left() - parts.px(12)
        # its pattern, level, meaning; what it unlocks at the right
        mid = r.top() + pad + q_fm.height() / 2
        x = r.left()
        w, _cut = TEXT.draw(p, x, mid, point.pattern + (" ≈" if point.plain else ""), "settings-question",
                            max(0.0, (right - x) / 2), rows.c(theme.SETTINGS_TEXT["label"]))
        if point.plain:
            hits.append((QRectF(x, mid - q_fm.height() / 2, w, q_fm.height()), "tip", strings.JLPT_PLAIN_TIP))
        x += w + parts.px(10)
        w, _cut = TEXT.draw(p, x, mid, point.level, "settings-row-body", max(0.0, right - x), rows.c("ink-dim"))
        x += w + parts.px(10)
        unlocks = _unlocks(row)
        uw = s_fm.horizontalAdvance(unlocks)
        TEXT.draw(p, right - uw, mid, unlocks, "settings-state", uw + 2, rows.c(theme.SETTINGS_TEXT["help"]),
                  elide=False)
        hits.append((QRectF(right - uw, mid - s_fm.height() / 2, uw, s_fm.height()), "tip", strings.JLPT_UNLOCKS_TIP))
        room = right - uw - parts.px(10) - x
        w, cut = TEXT.draw(p, x, mid, point.meaning, "settings-state", max(0.0, room), rows.c("ink-dim"))
        if cut:
            hits.append((QRectF(x, mid - s_fm.height() / 2, w, s_fm.height()), "tip", point.meaning))
        # a line of your own, the grammar marked, then the title it is from (quieter)
        ex = row.get("example")
        if ex and len(ex) > 2 and ex[2]:
            text = ex[2]
            y = r.top() + pad + q_fm.height() + parts.px(4) + s_fm.height() / 2
            title = os.path.splitext(os.path.basename(ex[0] or ""))[0]
            tw = min(s_fm.horizontalAdvance(title), (right - r.left()) * 0.3) if title else 0
            room = max(0.0, right - r.left() - (tw + parts.px(12) if title else 0))
            if paint_line(p, r.left(), y, room, text, mark_span(text, point.pattern), "settings-state",
                          rows.c("ink-dim"), "new"):
                hits.append((QRectF(r.left(), y - s_fm.height() / 2, room, s_fm.height()), "tip", text))
            if title:
                TEXT.draw(p, r.left() + min(room, s_fm.horizontalAdvance(text)) + parts.px(12), y, title,
                          "settings-state", tw, rows.c("ink-faint"))
        # the keyboard's current row: its ring (after a key only)
        if view is not None and getattr(view, "focus_visible", False) and view.hasFocus() \
                and view.currentIndex().row() == index.row():
            p.setPen(QPen(rows.c("accent"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), parts.px(6), parts.px(6))
        p.restore()
        self.hits[index.row()] = hits


class GrammarList(QListView):
    """〜 Grammar's waiting points: one view, a painted row each (`GrammarDelegate`), as tall as its rows — the page
    scrolls, never the list. Every row is the same height, so a row is never measured again and the view paints only
    the rows the page shows (a widget a row made each new batch re-measure every row made before it: the grammar
    scroll, STATS-BUILD s4). The pointer moving onto a row says `hovered(row)` (−1 off every row: the card's rest); ✓
    — a click on it, or Space on the current row (one Tab stop, arrows within) — says `known(point id)`."""

    known = pyqtSignal(str)
    hovered = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("statsgrammar")
        self.setAccessibleName(strings.JLPT_WAITING_HEAD)
        self.setAccessibleDescription(strings.JLPT_KNOW_KEY)
        self.rows_model = GrammarModel(self)
        self.setModel(self.rows_model)
        self.delegate = GrammarDelegate(self)
        self.setItemDelegate(self.delegate)
        self.setUniformItemSizes(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.pointer = None                               # (row, "know") while the pointer is on a row's ✓
        self.hover_row = -1
        self.focus_visible = False                        # the current row's ring: after a key, never a click
        self.setFixedHeight(0)

    def set_items(self, items):
        """The list set again (a reset drops the current row: the keyboard's row is kept, on the point that took its
        place after a ✓, and the pointer's row is left: `hovered(-1)`)."""
        current = self.currentIndex().row()
        self.rows_model.set_items(items)
        self.delegate.hits = {}
        self._left()
        if current >= 0 and self.rows_model.items:
            self.setCurrentIndex(self.rows_model.index(min(current, len(self.rows_model.items) - 1)))
        self.fit()

    def _left(self):
        self.pointer = None
        if self.hover_row != -1:
            self.hover_row = -1
            self.hovered.emit(-1)

    def fit(self):
        """As tall as its rows (one height a row: no row measured)."""
        self.setFixedHeight(len(self.rows_model.items) * self.delegate.row_height())

    def item(self, row):
        items = self.rows_model.items
        return items[row] if row is not None and 0 <= row < len(items) else None

    def row_rect(self, row):
        return self.visualRect(self.rows_model.index(row))

    def hit(self, pos):
        """(the row under `pos` or −1, the painted part there: (QRectF, kind, words) or None)."""
        index = self.indexAt(pos)
        if not index.isValid():
            return -1, None
        at = QPointF(pos)
        return index.row(), next((h for h in self.delegate.hits.get(index.row(), ()) if h[0].contains(at)), None)

    def _point(self, pointer):
        if pointer != self.pointer:
            old, self.pointer = self.pointer, pointer
            for one in (old, pointer):
                if one is not None:
                    self.viewport().update(self.row_rect(one[0]))

    def mouseMoveEvent(self, event):
        row, part = self.hit(event.position().toPoint())
        self._point((row, "know") if part is not None and part[1] == "know" else None)
        if row != self.hover_row:
            self.hover_row = row
            self.hovered.emit(row)
        tips = getattr(self.window(), "tooltips", None)
        if tips is not None:
            tips.hide_part_unless(self.viewport(), event.position().toPoint())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._point(None)
        self._left()
        super().leaveEvent(event)

    def hideEvent(self, event):       # hidden (Grammar → Words; the section puts its card away): no leave comes, so
        self.pointer, self.hover_row = None, -1     # its row is forgotten and the same row rests again on return
        super().hideEvent(event)

    def mousePressEvent(self, event):
        if self.focus_visible:                            # a click: the ring goes (its row repainted alone)
            self.focus_visible = False
            self.viewport().update(self.visualRect(self.currentIndex()))
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            row, part = self.hit(event.position().toPoint())
            if part is not None and part[1] == "know" and self.item(row) is not None:
                self.known.emit(self.item(row)[0].id)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        current = self.currentIndex()
        if event.key() == Qt.Key.Key_Space and current.isValid() and self.item(current.row()) is not None:
            self.known.emit(self.item(current.row())[0].id)
            return
        if not self.focus_visible:
            self.focus_visible = True
            self.viewport().update(self.visualRect(current))
        super().keyPressEvent(event)

    def viewportEvent(self, e):
        if e.type() == QEvent.Type.ToolTip:               # a part's words, asked on a rest only
            _row, part = self.hit(e.pos())
            tips = getattr(self.window(), "tooltips", None)
            if part is not None and tips is not None:
                tips.request(self.viewport(), part[0].toAlignedRect(), part[2])
            e.ignore()
            return True
        return super().viewportEvent(e)


class GrammarCard(QWidget):
    """2A: a grammar row's card, under it (above it near the list's end) — how the point is formed and up to six of
    your lines with the grammar marked, each with its source. Painted from the table (no read); the pointer passes
    through it to the rows below."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.point = self.row = None                      # the point shown and its table row (None: put away)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setVisible(False)

    def show_for(self, point, row, rect):
        """The card of `point` (its table `row`) for the list row at `rect` (in this card's parent)."""
        self.point, self.row = point, row
        lines = grammar_lines(row)
        pad = parts.px(14)
        l_fm, f_fm = TEXT.metrics("stats-peek-line"), TEXT.metrics("stats-peek-meaning")
        self.line_h = l_fm.height() + parts.px(6)
        high = pad * 2 + f_fm.height() + (parts.px(10) + len(lines) * self.line_h if lines else 0)
        width = min(max(parts.size("stats-grammar-card-w"), rect.width() // 2), rect.width())
        y = rect.y() + rect.height() + parts.px(4)
        if y + high > self.parentWidget().height():
            y = rect.y() - high - parts.px(4)
        self.setGeometry(rect.x(), max(0, y), width, high)
        self.raise_()
        if self.isHidden():                               # once: after it, put away by its size (`put_away`)
            self.show()
        self.update()

    def put_away(self):
        """Out of sight without a hide (each show costs ~10 ms on the window's thread): no row, no size."""
        self.point = self.row = None
        if not self.size().isEmpty():
            self.setGeometry(0, 0, 0, 0)

    def paintEvent(self, _event):
        point, row = self.point, self.row
        if row is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(rows.c("overlay-edge-side"), 1))
        p.setBrush(rows.c("overlay"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), parts.px(10), parts.px(10))
        pad = parts.px(14)
        width = self.width() - 2 * pad
        f_fm, l_fm = TEXT.metrics("stats-peek-meaning"), TEXT.metrics("stats-peek-line")
        y = pad + f_fm.height() / 2
        TEXT.draw(p, pad, y, point.formation or point.meaning, "stats-peek-meaning", width,
                  rows.c("overlay-ink-dim"))
        y = pad + f_fm.height() + parts.px(10)
        source_w = width * 0.3
        for path, _no, text in grammar_lines(row):
            source = os.path.splitext(os.path.basename(path or ""))[0]
            sw, _c = TEXT.draw(p, pad + width - source_w, y + l_fm.height() / 2, source, "stats-peek-source",
                               source_w, rows.c("overlay-ink-faint"), align="right")
            paint_line(p, pad, y + l_fm.height() / 2, max(0, width - sw - parts.px(10)), text,
                       mark_span(text, point.pattern), "stats-peek-line", rows.c("ink"), "new")
            y += self.line_h
        p.end()


def grammar_groups(table, known_points):
    """(waiting [(Point, row)], met [Point], basics [(Point, row)], absent count) from the grammar table: waiting =
    a point with a line in the counted files, not met nor marked, not a basic — ranked by its clear lines (the lines it
    unlocks), then the study order's first meeting (sooner first); met = met in set-aside content or marked known;
    absent = a point found at build with no line here and not met. Pure."""
    every = {point.id: point for point in jlpt.points()}
    met_ids = set(table.get("met") or ()) | set(known_points or ())
    waiting, basics, seen = [], [], set()
    for row in table.get("points") or ():
        point = every.get(row.get("id"))
        if point is None:
            continue
        seen.add(point.id)
        if point.id in met_ids:
            continue
        (basics if row.get("basic") else waiting).append((point, row))
    waiting.sort(key=lambda pr: (-(pr[1].get("clear") or 0), pr[1].get("first") if pr[1].get("first") is not None
                                 else 1 << 30, pr[0].index))
    met = [every[i] for i in sorted(met_ids) if i in every]
    absent = sum(1 for point in every.values() if point.found and point.id not in seen and point.id not in met_ids)
    return waiting, met, basics, absent


def word_heads(cells, shows, known=()):
    """3B's heads for Coming up's cells: (the cells in group order, {first cell's index: words}) — the first two shows
    by name (*First in …* · *Then in …*, each with its count, less the `known` keys ✓ just marked), then *Later* for the
    rest; no heads when no show is named (before a Generate's clear lines, a place with no file)."""
    from app.services import jlpt_words
    groups = jlpt_words.groups(cells, shows)
    if not any(show for show, _c in groups):
        return list(cells), {}
    out, heads = [], {}
    for n, (show, members) in enumerate(groups):
        words = (strings.JLPT_GROUP_REST if show is None else
                 (strings.JLPT_GROUP_FIRST if n == 0 else strings.JLPT_GROUP_THEN).format(show=show))
        heads[len(out)] = words + strings.JLPT_GROUP_COUNT.format(
            n=parts.n(sum(c.key not in known for c in members)))
        out.extend(members)
    return out, heads


def _say_why(shell, result, name=""):
    """Why a ✓ or its Undo wrote nothing, in the bar (MARKS-HOLD): the write's answer (`Marked`) or what broke; `name`,
    the word or pattern pressed, when it was already so."""
    why = str(result) if isinstance(result, Exception) else getattr(result, "error", None)
    say_in_bar(shell, strings.WORDS_MARK_FAILED.format(why=why or WORD_LISTS_UNCHANGED.format(word=name)))


class JlptSection(parts.Slab):
    """*How much of N3 do you know?* — the level switch, Words | 〜 Grammar (see the module's docstring)."""

    def __init__(self, tint, parent=None):
        super().__init__("jlpt", tint, parent)
        self.page = None                                  # the Stats page (set by it: the language, the shell)
        self.figures = {}
        self.levels = []
        self.level = None
        self.view = "words"
        self.pick = "waiting"                             # the chip asked for (Coming up when it opens; None: every)
        self.filter = None                                # ... and the chip lit now (`_draw_words`)
        self.detail = None
        self.level_made = (None, {})                      # (the read, {level: (cells, apart, {chip: (shown, heads)})})
        # ✓ and its Undo, over whatever the last read says until one begun after their writes agrees (`_landed`)
        self.marks = {}                                   # key -> (its cell as it was, known now)
        self.pinned = set()                               # ... those that keep their place: until another view is asked
        self.point_marks = {}                             # a grammar point's id -> known now
        self.writes = 0                                   # presses and writes landed (a read knows what it missed)
        self.asked = 0
        self.looks = {}                                   # key -> jlpt_words.Look: the panel's reads, kept
        self.looks_meanings = None                        # the journey's *Meanings* the kept reads followed
        self.carded = set()                               # keys whose card ⛏ asked for
        self.area = None                                  # the page's scroll area (3A's fill, the panel's place)
        self.views = QButtonGroup(self)
        self.view_buttons = {}
        for key, words in strings.JLPT_VIEWS:
            b = QPushButton(words, self.head)
            b.setProperty("kind", "statschip")
            b.setCheckable(True)
            b.setToolTip(strings.JLPT_VIEW_TIP[key])
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=key: self.set_view(k))
            self.views.addButton(b)
            self.aside.addWidget(b)
            self.view_buttons[key] = b
        self.view_buttons["words"].setChecked(True)
        # Words
        self.words = QWidget(self.inner)
        wbox = QVBoxLayout(self.words)
        wbox.setContentsMargins(0, 0, 0, 0)
        wbox.setSpacing(parts.px(14))
        self.bars = LevelBars(self.words, pressable=True)
        self.bars.picked.connect(self.set_level)
        wbox.addWidget(self.bars)
        self.chips = parts.Chips(self.words)
        self.chips.picked.connect(self._filtered)
        wbox.addWidget(self.chips)
        self.state = parts.label("", "settingsstate", self.words, wrap=True)
        wbox.addWidget(self.state)
        self.beside = Beside(self, self.words)            # the grid and the panel at its right (1B)
        self.grid, self.panel = self.beside.grid, self.beside.panel
        wbox.addWidget(self.beside)
        self.body.addWidget(self.words)
        # 〜 Grammar
        self.grammar = QWidget(self.inner)
        gbox = QVBoxLayout(self.grammar)
        gbox.setContentsMargins(0, 0, 0, 0)
        gbox.setSpacing(parts.px(14))
        self.g_state = parts.label("", "settingsstate", self.grammar, wrap=True)
        gbox.addWidget(self.g_state)
        self.g_head = parts.label("", "statsdim", self.grammar)
        gbox.addWidget(self.g_head)
        self.g_list = GrammarList(self.grammar)
        self.g_list.known.connect(self._know)
        self.g_list.hovered.connect(self._grammar_hovered)
        self.g_list.selectionModel().currentChanged.connect(  # the keyboard's row: its card, as a rest shows it
            lambda current, _old: self._grammar_hovered(current.row()) if self.g_list.focus_visible else None)
        gbox.addWidget(self.g_list)
        self.g_folds = {}
        for key, words, tip in (("met", strings.JLPT_MET, strings.JLPT_MET_TIP),
                                ("basics", strings.JLPT_BASICS, strings.JLPT_BASICS_TIP),
                                ("absent", strings.JLPT_ABSENT_GRAMMAR, "")):
            link = parts.Link("", "settingsstate", self.grammar)
            link.setToolTip(tip)
            body = parts.label("", "statsfig", self.grammar, wrap=True)
            body.setVisible(False)
            link.pressed.connect(lambda body=body: body.setVisible(not body.isVisible()))
            gbox.addWidget(link)
            gbox.addWidget(body)
            self.g_folds[key] = (words, link, body)
        self.body.addWidget(self.grammar)
        self.grammar.setVisible(False)
        self.g_card = GrammarCard(self.grammar)
        self.g_rest = QTimer(self)
        self.g_rest.setSingleShot(True)
        self.g_rest.setInterval(theme.MOTION["tooltip-delay"])
        self.g_rest.timeout.connect(self._grammar_rested)
        self.g_hover = None
        self.g_made = None                                # the waiting list's signature the list was set for
        self.apart = None                                 # the fold's grid and panel, made at its first opening
        self.more_state.setToolTip(strings.JLPT_APART_TIP)
        self.folded.connect(self._fold_moved)
        self._question()                                  # its title and spoken name, the level filled, from the start

    def restyle(self):
        super().restyle()
        if hasattr(self, "panel"):
            for beside in self._besides():
                beside.restyle()
            self.g_list.set_items(self.g_list.rows_model.items)     # (its row height follows the text size)

    def _besides(self):
        """The level's grid and panel, and the fold's once it was opened."""
        return [self.beside] if self.apart is None else [self.beside, self.apart]

    # --- the figures ------------------------------------------------------------------------------------------ #
    def answer(self):
        return self.answer_from({"jlpt": self.levels})

    @staticmethod
    def answer_from(figures):
        head = jlpt_headline(figures.get("jlpt") or [])
        return strings.STATS_ANSWER["jlpt"].format(level=head[0][0], pct=int(head[1] * 100)) if head else ""

    def show_figures(self, figures):
        if figures != self.figures:
            self.looks.clear()                            # a new read (a Generate, a sync): the panel reads again
        self.figures = figures
        levels = [tuple(level) for level in (figures.get("jlpt") or [])]
        same = bool(levels) and levels == self.levels and self.detail is not None    # (its own read drew them already)
        self.levels = levels
        head = jlpt_headline(self.levels)
        if self.level is None and head:
            self.level = head[0][0]
        self.bars.set_levels(self.levels, self.level)
        self._question()
        if self.isVisible() and not same:
            self.load()

    def showEvent(self, event):
        super().showEvent(event)
        self._unpin()
        if self.area is None:
            self.area = _scroll_area(self.parentWidget())
            if self.area is not None:
                self.area.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.load()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._scrolled)

    def load(self):
        """The grid's and the grammar's read, on a worker (each open, and each read of the page while open)."""
        if self.page is None or self.page.language != "ja":
            return
        from app.qt.stats_page import _settings
        self.asked += 1
        asked, language = self.asked, self.page.language
        if self.detail is not None and self.detail.get("language") != language:
            self.detail = None                            # never another language's grid under this one's read
            self.marks, self.point_marks = {}, {}
            self.grid.known_now.clear()
            self._unpin()
        if self.detail is None:
            parts.set_text(self.state, strings.JLPT_READING)
        writes = self.writes
        bridge.run_in_worker(_detail, language, _settings(self.page.shell), lambda: asked == self.asked,
                             then=lambda got: self._landed(asked, language, got, writes),
                             failed=lambda info: self._landed(asked, language, None))

    def _landed(self, asked, language, got, writes=None):
        if sip.isdeleted(self) or asked != self.asked or self.page is None or language != self.page.language:
            return
        if got is None:                                   # a failed read keeps what is drawn (or shows nothing)
            got = self.detail if self.detail is not None else {"read": None, "grammar": None}
        got["language"] = language
        self.detail = got
        read = got.get("read")
        if writes == self.writes:                         # (it holds every ✓ and Undo: only a kept place needs its mark)
            self.point_marks = {}
            self.marks = {key: (cell, known) for key, (cell, known) in self.marks.items()
                          if key in self.pinned and read is not None and known == (
                              jlpt.mark_id(cell) in read.marked if jlpt.is_apart(key) else read.known(key))}
            self._known_again()
        if read is not None:                              # the bars say what this read's grid does
            self.levels = [tuple(level) for level in read.levels]
            for name in {name for key in self.marks for name in self._levels_of(key)}:
                self._count_level(name)
            self.bars.set_levels(self.levels, self.level)
        self._draw(keep=True)

    def set_level(self, level):
        """`level`'s words (a level is Words' own: from Grammar, Words again)."""
        moved, self.level = level != self.level, level
        self.bars.set_levels(self.levels, level)
        if self.view != "words":
            self.set_view("words")
        elif moved:                                       # (the lit level again: the grid keeps its place)
            self._unpin()
            self._question()
            self._draw()

    def set_view(self, view):
        self.view = view
        self._unpin()
        self.view_buttons[view].setChecked(True)
        self.g_card.put_away()
        parts.show(self.words, view == "words")
        parts.show(self.grammar, view == "grammar")
        self._question()
        self._draw()

    def _question(self):
        words = strings.JLPT_GRAMMAR_QUESTION if self.view == "grammar" else \
            strings.STATS_QUESTIONS["jlpt"].format(level=self.level or "N5")
        parts.set_text(self.question, words)
        self.setAccessibleName(words)                     # (NEEDS-TRUE: its spoken name is what the title says)

    def _filtered(self, key):
        self.pick = key
        self._unpin()
        self._draw_words()
        self._settled()

    def _draw(self, keep=False):
        if self.view == "words":
            self._draw_words(keep)
        else:
            self._draw_grammar()
        self._settled()

    def _settled(self):
        """A redraw's layouts done in this turn, then the fill (3A) and the panel's place for that settled geometry,
        and their layouts: the redraw is one paint (`settle`)."""
        settle()
        self._scrolled()
        settle()

    # --- 3A: the fill as you scroll, and the panel kept in sight ----------------------------------------------- #
    def _scrolled(self, _value=None):
        if sip.isdeleted(self) or self.area is None or not self.isVisible():
            return
        if self.view == "words":
            self.beside.fill(self.area.viewport())
            if self.opened and self.apart is not None:
                self.apart.fill(self.area.viewport())
        else:
            self.g_card.put_away()
            self.g_rest.stop()

    # --- Words -------------------------------------------------------------------------------------------------- #
    def _made(self, level):
        """`level`'s (cells, words counted apart, {chip: (shown, heads)}) as the read and the marks since have them,
        made once a read: a mark in its kept place stands as it was, one whose place is let go is what it is now."""
        if self.level_made[0] is not self.detail:         # a new read: every level made again
            self.level_made = (self.detail, {})
        made = self.level_made[1]
        if level not in made:
            got = self.detail["read"]
            cells, apart = (self.detail.get("cells") or {}).get(level) or \
                jlpt.cells(level, got.counts, got.known, got.aside, self.detail.get("first"), got.marked)
            if self.marks:
                own = {key: known and key not in self.pinned for key, (_c, known) in self.marks.items()
                       if jlpt.is_apart(key) and level in self._levels_of(key)}
                out = [self._as_marked(c) for c in cells if c.key not in own]
                out += [self.marks[key][0]._replace(state="known") for key, joined in own.items() if joined]
                cells = jlpt.in_order(out)
                if own:
                    was = {jlpt.apart_key(w) for w in apart}
                    apart = [w for w in jlpt.words() if w.level == level
                             and not own.get(jlpt.apart_key(w), jlpt.apart_key(w) not in was)]
            made[level] = (cells, apart, {})
        return made[level]

    def _as_marked(self, cell):
        """A read's `cell` under its mark, if it has one (each level's own spelling: 後 in one, あと in the other)."""
        if cell.key not in self.marks:
            return cell
        was, known = self.marks[cell.key]
        return cell._replace(state="known" if known and cell.key not in self.pinned else was.state, uses=was.uses,
                             first=was.first)

    def _counts(self, level):
        """{state: how many} of `level` as it stands now, `apart` too: the one sum its chips, bar and tile read."""
        cells, apart, _shown = self._made(level)
        known = self.grid.known_now
        counts = Counter("known" if c.key in known else c.state for c in cells)
        joined = sum(jlpt.apart_key(w) in known for w in apart) if known else 0
        counts["known"] += joined
        counts["apart"] = len(apart) - joined
        return counts

    def _count_level(self, name):
        counts = self._counts(name)
        self.levels = [(*level[:2], *(counts[k] for k in ("known", "waiting", "aside", "absent", "apart")))
                       if level[0] == name else level for level in self.levels]

    @staticmethod
    def _levels_of(key):
        """The levels that list `key` (one word can be in two)."""
        return jlpt.places()[0].get(key, ())

    def _known_with(self, cell):
        """The cells a ✓ on `cell` makes known, as the next read will say: its own, and its spelling's other readings'
        (明日 あした and あす: `jlpt.places`); one counted apart, that word alone."""
        if jlpt.is_apart(cell.key):
            return [cell]
        others = jlpt.places()[1].get(cell.key[0], set()) - {cell.key}
        return [cell] + [next(c for c in self._made(next(iter(self._levels_of(key))))[0] if c.key == key)    # vet: ok (a word's one or two other readings, at a press)
                         for key in others]

    def _known_again(self):
        """The keys painted known in place (one set, both grids'), and every level made again."""
        self.grid.known_now.clear()
        self.grid.known_now.update(key for key, (_cell, known) in self.marks.items() if known)
        self.level_made = (None, {})

    def _unpin(self):
        """Another view asked: a marked word goes where it now belongs."""
        if self.pinned:
            self.pinned.clear()
            self.level_made = (None, {})

    def _mark(self, cell, known):
        """`cell` marked known, or its ✓ taken back: everything about it on the page moves now, the cell in its place
        — its levels' bars, the chips, the group's head, the fold's line, the tile and the rail. The hundredth ✓ of a
        burst does what the first did: a level is made again only for an Undo, or a word that had left its place."""
        self.writes += 1
        if (self.detail or {}).get("read") is None:
            return
        moved, names = [c for c in self._known_with(cell) if c.key not in self.marks or
                        self.marks[c.key][1] != known], set()
        again = not known or any(c.key in self.marks and c.key not in self.pinned for c in moved)
        for c in moved:
            was = self.marks[c.key][0] if c.key in self.marks else c
            if was.state == "known" and not known:        # (its ✓ was read since: what it is without it)
                read = self.detail["read"]
                was = was._replace(state=jlpt.state(c.key, read.counts, lambda _key: False, read.aside))
            self.marks[c.key] = (was, known)
            self.pinned.add(c.key)
            (self.grid.known_now.add if known else self.grid.known_now.discard)(c.key)
            names.update(self._levels_of(c.key))
        if again:
            self.level_made = (None, {})
        for name in names:
            self._made(name)[2].clear()                   # (the groups' heads count the marks)
            self._count_level(name)
        self.bars.set_levels(self.levels, self.level)
        if self.view == "words":
            self._draw_words(keep=True)
        for beside in self._besides():
            for c in moved:
                beside.grid.update_key(c.key)
        self.page.levels_marked(self.levels)

    def _draw_words(self, keep=False):
        got = (self.detail or {}).get("read")
        if got is None or self.level is None:
            self.grid.set_cells([])
            self.set_fold(0)
            if self.detail is not None:
                parts.set_text(self.state, "")
            return
        parts.set_text(self.state, "")
        cells, _apart, shown_by = self._made(self.level)
        counts = self._counts(self.level)
        counts["absent"] += counts["aside"]
        # Coming up when it opens; a level with nothing coming up opens on every word (never under the last ✓)
        if not (keep and self.pinned):
            self.filter = None if self.pick == "waiting" and not counts["waiting"] else self.pick
        swatches = {"known": "accent", "waiting": "jlpt-coming", "absent": ("cut", True)}
        self.chips.set_chips([(key, f"{words}  {parts.n(counts[key])}",
                               strings.JLPT_FILTER_TIP.format(what=strings.JLPT_FILTER_WHAT[key]), swatches[key])
                              for key, words in strings.JLPT_FILTERS], self.filter)
        if self.filter not in shown_by:
            shown = [c for c in cells if self.filter is None or c.state == self.filter
                     or (self.filter == "absent" and c.state == "aside")]
            heads = {}
            if self.filter == "waiting":                  # 3B: the first two shows by name, then the rest
                shown, heads = word_heads(shown, self.detail.get("shows") or {}, self.grid.known_now)
            shown_by[self.filter] = (shown, heads)
        self.grid.set_cells(*shown_by[self.filter], keep=keep)
        n = counts["apart"]                               # (the fold stays under its last ✓)
        self.set_fold(n or len(_apart), parts.plural(strings.JLPT_APART, n).format(n=parts.n(n)))
        self._draw_apart()

    def _fold_moved(self, opened):
        """The fold pressed: its words placed before it shows (a shut fold makes and places nothing); the panel's place
        and the fill follow the section's new height (`resizeEvent`)."""
        if opened:
            self._draw_apart()

    def _draw_apart(self):
        """The level's words Surasura can't count yet in the fold's own grid, while it is open."""
        if not self.opened or self.level is None or (self.detail or {}).get("read") is None:
            return
        if self.apart is None:
            self.apart = Beside(self, self.fold)
            self.apart.grid.known_now = self.grid.known_now       # one set of ✓s: a word is known in both or neither
            self.fold_box.addWidget(self.apart)
        self.apart.grid.set_cells([jlpt.Cell(w.word, w.reading, jlpt.apart_key(w), "apart", 0, None)
                                   for w in self._made(self.level)[1]])

    def _peek(self, cell, beside=None):
        """1B: the word the pointer rested on (or pressed) in the panel — the word and reading at once, its meaning
        and lines from the kept read, else one worker read (dropped from the panel if another word is shown by then)."""
        from app.qt.stats_page import _settings
        from app.services import jlpt_words
        beside = beside or self.beside
        known = cell.state == "known" or cell.key in self.grid.known_now
        settings = _settings(self.page.shell) if self.page is not None else None
        mine = not jlpt.is_apart(cell.key) and jlpt_words.can_mine(settings)
        meanings = (settings or {}).get("journey_meanings")
        if meanings != self.looks_meanings:               # the journey's *Meanings* changed: the kept reads are old
            self.looks.clear()
            self.looks_meanings = meanings
        hit = self.looks.get(cell.key)
        beside.grid.set_peeked(cell.key)
        beside.panel.show_word(cell, known, hit, mine, cell.key in self.carded)
        if hit is not None:
            return
        language = self.page.language if self.page is not None else "ja"
        bridge.run_in_worker(jlpt_words.look, language, cell.key, cell.word,
                             cell.uses > 0 or jlpt.is_apart(cell.key), settings,
                             lambda: beside.panel.cell is not None and beside.panel.cell.key == cell.key,
                             then=lambda got, key=cell.key: self._looked(key, got, mine, meanings),
                             failed=lambda _info, key=cell.key: self._looked(key, jlpt_words.Look("", []), mine,
                                                                             meanings, keep=False))

    def _looked(self, key, got, mine, meanings=None, keep=True):
        """A read landed: kept only when it read under the *Meanings* the kept reads follow now (a change meanwhile:
        the next rest reads again) and only when it read (a failed read is shown empty, never kept: the next rest
        tries again). None: never read, the panel had moved on (`look`'s `wanted`) — back on the word since, its own rest's read
        is under way."""
        if sip.isdeleted(self) or got is None:
            return
        if keep and meanings == self.looks_meanings:
            self.looks[key] = got
        for beside in self._besides():
            if beside.panel.cell is not None and beside.panel.cell.key == key:
                beside.panel.show_look(got, mine)

    def _know_word(self, beside=None):
        """✓ Known: the word written known (the shell's `mark_words`, a worker; a word counted apart by its own mark,
        `grammar_marks`), dimmed in place at once; the toast's Undo takes it back."""
        beside = beside or self.beside
        cell = beside.panel.cell
        shell = self.page.shell if self.page is not None else None
        services = getattr(shell, "services", None)
        if cell is None or services is None or not hasattr(services, "mark_words"):
            return
        language, key, asked = self.page.language, cell.key, None
        if jlpt.is_apart(key):                            # this word alone: never KnownWord.json (its key is another's)
            from app.services import grammar_marks
            write, marks = grammar_marks.apply, [jlpt.mark_id(cell)]
            more, undo = (True, grammar_marks.WORDS), grammar_marks.undo
        else:
            marks, more, undo = [(key[0], "known")], (), services.undo_marks
            asked = services.hand_marks.asked(language, marks)            # (kept until it is written: MARKS-HOLD)
            write = functools.partial(services.mark_asked, asked)
        self._mark(cell, True)                            # at once: the cell, the panel and every number about it
        beside.panel.show_word(cell, True, self.looks.get(key), beside.panel.mine, key in self.carded)

        def refused(why):
            _say_why(shell, why, cell.word)
            self._unknow(cell)

        def done(result):
            if result is None or not getattr(result, "done", False) or getattr(result, "error", None):
                refused(result)
                return
            if sip.isdeleted(self):
                return
            self.writes += 1                              # (a read begun before the write landed can't know it)
            self.page.follow()
            toasts = getattr(shell, "toasts", None)
            if toasts is not None:
                toasts.show(strings.JLPT_WORD_KNOWN_TOAST.format(word=cell.word),
                            undo=lambda: bridge.run_in_worker(undo, language, result.undo_id, *more[1:],
                                                              then=lambda r: _say_why(shell, r)
                                                              if getattr(r, "error", None) else self._unknow(cell),
                                                              failed=lambda info: _say_why(shell, info[0]),
                                                              tier=window_idle.T1))
        if press.run(beside.panel.know, "jlpt-known:" + "|".join(key), write, language, marks, *more,
                     then=done, failed=lambda info: refused(info[0]), win=shell) is None and asked is not None:
            services.hand_marks.asked(language, (), instead=asked)     # (this word's press under way writes it)

    def _unknow(self, cell):
        """`cell`'s ✓ taken back (its Undo, or a write that failed): as it was, in its place."""
        if sip.isdeleted(self):
            return
        key = cell.key
        self._mark(cell, False)
        for beside in self._besides():
            shown = beside.panel.cell
            if shown is not None and shown.key == key:
                beside.panel.show_word(self.marks.get(key, (cell,))[0], False, self.looks.get(key), beside.panel.mine,
                                       key in self.carded)
        self.page.follow()

    def _card_word(self):
        """⛏: a card asked for the word (`jlpt_words.ask_card`: the journey's *Add now*), then the thinking glyph."""
        from app.qt.stats_page import _settings
        from app.services import jlpt_words
        cell = self.panel.cell
        if cell is None or self.page is None or cell.key in self.carded:
            return
        shell, key = self.page.shell, cell.key

        def done(got):
            if sip.isdeleted(self):
                return
            why = (got or {}).get("why")
            if (got or {}).get("state") == "dropped":
                toasts = getattr(shell, "toasts", None)
                if toasts is not None:
                    toasts.show(strings.JLPT_CARD_DROPPED.get(why, strings.JLPT_CARD_DROPPED["known"]).format(
                        word=cell.word))
                return
            self.carded.add(key)
            if self.panel.cell is not None and self.panel.cell.key == key:
                self.panel.asked = True
                self.panel.show_look(self.panel.look, self.panel.mine)
        press.run(self.panel.card, f"jlpt-card:{key[0]}", jlpt_words.ask_card, self.page.language, key[0], key[1],
                  _settings(shell), then=done, win=shell)

    # --- 〜 Grammar ---------------------------------------------------------------------------------------------- #
    def _draw_grammar(self):
        self.set_fold(0)
        table = (self.detail or {}).get("grammar")
        if self.detail is None or not table:
            self._clear_rows()
            parts.set_text(self.g_state, strings.JLPT_READING if self.detail is None else strings.JLPT_NO_GENERATE)
            parts.show(self.g_state, True)
            parts.show(self.g_head, False)
            for _words, link, body in self.g_folds.values():
                parts.show(link, False)
                body.setVisible(False)
            return
        waiting, met, basics, absent = grammar_groups(table, (
            set(self.detail.get("known_points") or ()) - self.point_marks.keys()) | {
                point for point, known in self.point_marks.items() if known})
        unread = table.get("unread") or 0
        parts.set_text(self.g_state, strings.JLPT_UNREAD.format(n=parts.n(unread)) if unread else "")
        parts.show(self.g_state, unread)
        parts.set_text(self.g_head, f"{strings.JLPT_WAITING_HEAD}  {parts.n(len(waiting))}")
        parts.show(self.g_head, True)
        made = [(point.id, row) for point, row in waiting]     # (its card's lines too: the rows the list keeps)
        if made != self.g_made:                           # the list set once per change of it, never per draw
            self.g_card.put_away()
            self.g_hover = None
            self.g_made = made
            self.g_list.set_items(waiting)
        for key, items in (("met", [p.pattern for p in met]), ("basics", [p.pattern for p, _r in basics]),
                           ("absent", None)):
            words, link, body = self.g_folds[key]
            count = absent if key == "absent" else len(items)
            parts.set_text(link, f"{words}  {parts.n(count)}  ›" if items else f"{words}  {parts.n(count)}")
            parts.show(link, count)
            parts.set_text(body, " · ".join(items or ()))
            if not items:
                body.setVisible(False)

    def _clear_rows(self):
        self.g_card.put_away()
        self.g_hover = None
        self.g_list.set_items([])
        self.g_made = None

    def _grammar_hovered(self, row):
        """The pointer on a list row (−1: off them): the card of the row it left put away, the rest timed again."""
        self.g_rest.stop()
        if row != self.g_hover:
            self.g_card.put_away()
        self.g_hover = row if row >= 0 else None
        if self.g_hover is not None:
            self.g_rest.start()

    def _grammar_rested(self):
        item = self.g_list.item(self.g_hover)
        if item is None or not self.g_list.isVisible():
            return
        point, row = item
        if grammar_lines(row) or point.formation:
            rect = self.g_list.row_rect(self.g_hover)
            self.g_card.show_for(point, row, QRect(self.g_list.viewport().mapTo(self.grammar, rect.topLeft()),
                                                   rect.size()))

    def _know(self, point_id):
        """✓ I know this: the point written known (`grammar_marks`, on a worker), the toast's Undo takes it back."""
        if self.page is None:
            return
        from app.services import grammar_marks
        language, shell = self.page.language, self.page.shell
        pattern = next((p.pattern for p in jlpt.points() if p.id == point_id), point_id)
        self._mark_point(point_id, True)                  # at once: the row moves to Met (the write follows)

        def refused(why):                                 # the write failed: as it was, and why
            _say_why(shell, why, pattern)
            self._mark_point(point_id, False)

        def done(result):
            if result is None or not getattr(result, "done", False) or getattr(result, "error", None):
                refused(result)
                return
            self.writes += 1                              # (a read begun before the write landed can't know it)
            toasts = getattr(shell, "toasts", None)
            if toasts is not None:
                toasts.show(strings.JLPT_KNOWN_TOAST.format(pattern=pattern),
                            undo=lambda: self._undo(language, result.undo_id, point_id))

        bridge.run_in_worker(grammar_marks.apply, language, [point_id], then=done,
                             failed=lambda info: refused(info[0]), tier=window_idle.T1)

    def _mark_point(self, point_id, known):
        """A grammar point known, or not any more: the list, its count and *Met* move now; no library read (nothing
        else counts them)."""
        if sip.isdeleted(self):
            return
        self.writes += 1
        self.point_marks[point_id] = known
        if self.view == "grammar":
            self._draw()

    def _undo(self, language, undo_id, point_id):
        from app.services import grammar_marks
        shell = self.page.shell if self.page is not None else None
        bridge.run_in_worker(grammar_marks.undo, language, undo_id, tier=window_idle.T1,
                             failed=lambda info: _say_why(shell, info[0]),
                             then=lambda r: _say_why(shell, r) if getattr(r, "error", None)
                             else self._mark_point(point_id, False))
