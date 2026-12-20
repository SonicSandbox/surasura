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
  are in the hover. A known word's panel has no buttons; a word not in your library has its meaning and ✓ only. The
  words Surasura can't count yet are in the fold.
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
import os
from bisect import bisect_right
from collections import Counter

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app import scrub, theme
from app.qt import bridge, press, rows, strings
from app.qt import stats_parts as parts
from app.qt.rows import TEXT
from app.qt.stats_board import LevelBars, jlpt_headline
from app.services.jlpt_words import mark_span  # noqa: F401  (the grammar's mark; tests read it here)

SHOWN = 120                     # grid cells placed a batch: the first at open, the next as the scroll nears the end
GRAMMAR_SHOWN = 4               # waiting grammar rows made a batch, the same way (one batch a layout pass:
#                                 a 12-row batch held the window's thread ~90 ms on two cores, STATS-BUILD s3)
AHEAD = 1.0                     # ... the next batch once the placed end is this many views below the view's bottom
PEEK_LINES = 3                  # the panel's lines (the picker's best first)
CARD_LINES = 6                  # the grammar card's lines (the table keeps `jlpt.EXAMPLES`)


def _detail(language, settings):
    """(A worker.) What the open section draws: the library's JLPT read (`jlpt.read`: counts and the known tests), the
    study order's first files and the show each place is in (3B's names), the last Generate's grammar table and the
    grammar points marked known."""
    from app import jlpt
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
    cells = {level: jlpt.cells(level, got.counts, got.known, got.aside, first) for level in jlpt.LEVELS} \
        if got is not None else {}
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
    shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, max(0, int(width)))
    TEXT.draw(p, x, y_mid, shown, role, width + 2, ink, elide=False)
    cut = shown != text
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
        self._x = self._y = 0.0
        self._rest = QTimer(self)
        self._rest.setSingleShot(True)
        self._rest.setInterval(theme.MOTION["tooltip-delay"])
        self._rest.timeout.connect(self._rested)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(0)

    # --- placing ---------------------------------------------------------------------------------------------- #
    def set_cells(self, cells, heads=None):
        """The cells to show and their groups' heads ({first cell's index: words}); the first batch placed."""
        cells, heads = list(cells), dict(heads or {})
        if (cells, heads) == (self.cells, self.heads):
            return
        self.cells, self.heads = cells, heads
        self._replace(SHOWN)

    def _replace(self, count):
        self.items, self._tops, self.placed, self.hover = [], [], 0, None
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
            pen, brush, ink = looks["lit" if lit else state if state in ("waiting", "known") else None]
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
            if not look.lines and cell.uses > 0:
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


class GrammarRow(QWidget):
    """One waiting grammar point (look.html § C): its pattern, level and meaning, *unlocks n lines · m titles*, a line
    of your own with the grammar marked, ✓ *I know this* at its right (`known(point id)`). Resting on it shows its card
    (`entered` / `left` to the section)."""

    known = pyqtSignal(str)
    entered = pyqtSignal(object)
    left = pyqtSignal(object)

    def __init__(self, point, row, parent=None):
        super().__init__(parent)
        self.point_id = point.id
        self.point, self.row = point, row
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(parts.px(12))
        text = QVBoxLayout()
        text.setSpacing(parts.px(2))
        head = QHBoxLayout()
        head.setSpacing(parts.px(10))
        self.pattern = parts.label(point.pattern + (" ≈" if point.plain else ""), "settingsquestion", self)
        if point.plain:
            self.pattern.setToolTip(strings.JLPT_PLAIN_TIP)
        head.addWidget(self.pattern)
        head.addWidget(parts.label(point.level, "statsdim", self))
        head.addWidget(parts.label(point.meaning, "statsfig", self), 1)
        unlocks = parts.label(parts.plural(strings.JLPT_UNLOCKS, row["clear"]).format(
            clear=parts.n(row["clear"]), files=parts.n(row["files"])), "settingsstate", self)
        unlocks.setToolTip(strings.JLPT_UNLOCKS_TIP)
        head.addWidget(unlocks)
        text.addLayout(head)
        self.example = parts.label("", "statsfig", self, wrap=True)
        self.example.setTextFormat(Qt.TextFormat.RichText)
        ex = row.get("example")
        if ex:
            line = ex[2]
            span = mark_span(line, point.pattern)
            from html import escape
            amber = theme.STATUS["warn"]                  # the new-thing-in-a-line mark's amber (ruled 12-15)
            shown = escape(line) if span is None else (
                escape(line[:span[0]]) + f'<span style="color:{amber}; text-decoration: underline;">'
                + escape(line[span[0]:span[1]]) + "</span>" + escape(line[span[1]:]))
            title = os.path.splitext(os.path.basename(ex[0] or ""))[0]
            self.example.setText(strings.JLPT_EXAMPLE_LINE.format(line=shown, faint=rows.c("ink-faint").name(),
                                                                   title=escape(title)))
        parts.show(self.example, ex)
        text.addWidget(self.example)
        box.addLayout(text, 1)
        self.know = QPushButton(strings.JLPT_KNOW, self)
        self.know.setProperty("kind", "statschip")
        self.know.setToolTip(strings.JLPT_KNOW_TIP)
        self.know.setAccessibleName(strings.JLPT_KNOW_TIP.split("\n")[0] + ": " + point.pattern)
        self.know.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.know.setCursor(Qt.CursorShape.PointingHandCursor)
        self.know.clicked.connect(lambda _c=False: self.known.emit(self.point_id))
        box.addWidget(self.know, 0, Qt.AlignmentFlag.AlignTop)

    def lines(self):
        """The card's lines: the table's kept ones (`examples`, its example first), else its one example."""
        got = self.row.get("examples") or ([self.row["example"]] if self.row.get("example") else [])
        return [ex for ex in got if isinstance(ex, (list, tuple)) and len(ex) > 2 and ex[2]][:CARD_LINES]

    def enterEvent(self, event):
        self.entered.emit(self)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.left.emit(self)
        super().leaveEvent(event)


class GrammarCard(QWidget):
    """2A: a grammar row's card, under it (above it near the list's end) — how the point is formed and up to six of
    your lines with the grammar marked, each with its source. Painted from the table (no read); the pointer passes
    through it to the rows below."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.row = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setVisible(False)

    def show_for(self, row):
        self.row = row
        lines = row.lines()
        pad = parts.px(14)
        l_fm, f_fm = TEXT.metrics("stats-peek-line"), TEXT.metrics("stats-peek-meaning")
        self.line_h = l_fm.height() + parts.px(6)
        high = pad * 2 + f_fm.height() + (parts.px(10) + len(lines) * self.line_h if lines else 0)
        width = min(max(parts.size("stats-grammar-card-w"), row.width() // 2), row.width())
        parent = self.parentWidget()
        at = row.mapTo(parent, QPoint(0, row.height() + parts.px(4)))
        if at.y() + high > parent.height():
            at = row.mapTo(parent, QPoint(0, -high - parts.px(4)))
        self.setGeometry(at.x(), max(0, at.y()), width, high)
        self.raise_()
        if self.isHidden():                               # once: after it, put away by its size (`put_away`)
            self.show()
        self.update()

    def put_away(self):
        """Out of sight without a hide (each show costs ~10 ms on the window's thread): no row, no size."""
        self.row = None
        if not self.size().isEmpty():
            self.setGeometry(0, 0, 0, 0)

    def paintEvent(self, _event):
        row = self.row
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
        TEXT.draw(p, pad, y, row.point.formation or row.point.meaning, "stats-peek-meaning", width,
                  rows.c("overlay-ink-dim"))
        y = pad + f_fm.height() + parts.px(10)
        source_w = width * 0.3
        for path, _no, text in row.lines():
            source = os.path.splitext(os.path.basename(path or ""))[0]
            sw, _c = TEXT.draw(p, pad + width - source_w, y + l_fm.height() / 2, source, "stats-peek-source",
                               source_w, rows.c("overlay-ink-faint"), align="right")
            paint_line(p, pad, y + l_fm.height() / 2, max(0, width - sw - parts.px(10)), text,
                       mark_span(text, row.point.pattern), "stats-peek-line", rows.c("ink"), "new")
            y += self.line_h
        p.end()


def grammar_groups(table, known_points):
    """(waiting [(Point, row)], met [Point], basics [(Point, row)], absent count) from the grammar table: waiting =
    a point with a line in the counted files, not met nor marked, not a basic — ranked by its clear lines (the lines it
    unlocks), then the study order's first meeting (sooner first); met = met in set-aside content or marked known;
    absent = a point found at build with no line here and not met. Pure."""
    from app import jlpt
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


def word_heads(cells, shows):
    """3B's heads for Coming up's cells: (the cells in group order, {first cell's index: words}) — the first two shows
    by name (*First in …* · *Then in …*, each with its count), then *Later* for the rest; no heads when no show is
    named (before a Generate's clear lines, a place with no file)."""
    from app.services import jlpt_words
    groups = jlpt_words.groups(cells, shows)
    if not any(show for show, _c in groups):
        return list(cells), {}
    out, heads = [], {}
    for n, (show, members) in enumerate(groups):
        words = (strings.JLPT_GROUP_REST if show is None else
                 (strings.JLPT_GROUP_FIRST if n == 0 else strings.JLPT_GROUP_THEN).format(show=show))
        heads[len(out)] = words + strings.JLPT_GROUP_COUNT.format(n=parts.n(len(members)))
        out.extend(members)
    return out, heads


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
        self.grammar_limit = GRAMMAR_SHOWN
        self.detail = None
        self.level_made = (None, {})                      # (the read, {level: (cells, apart, counts, {chip: shown})})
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
        self.beside = QWidget(self.words)                 # the grid, and room at its right for the panel (1B)
        self.beside_box = QHBoxLayout(self.beside)
        self.beside_box.setContentsMargins(0, 0, 0, 0)
        self.grid = WordGrid(self.beside)
        self.grid.rested.connect(self._peek)
        self.beside_box.addWidget(self.grid, 1, Qt.AlignmentFlag.AlignTop)
        self.beside_box.addSpacing(0)
        wbox.addWidget(self.beside)
        self.panel = WordPanel(self.words)                # placed by hand: it keeps in sight as the grid scrolls
        self.panel.know.clicked.connect(lambda _c=False: self._know_word())
        self.panel.card.clicked.connect(lambda _c=False: self._card_word())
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
        self.g_rows = QVBoxLayout()
        self.g_rows.setSpacing(parts.px(16))
        gbox.addLayout(self.g_rows)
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
        self.g_made = []                                  # the waiting rows' signature the rows were made for
        self.apart = parts.label("", "statsfig", self.fold, wrap=True)
        self.apart.setToolTip(strings.JLPT_APART_TIP)
        self.fold_box.addWidget(self.apart)
        self.row_widgets = []
        self._lay_panel_room()

    def restyle(self):
        super().restyle()
        if hasattr(self, "panel"):
            self.panel.restyle()
            self.grid.restyle()
            self._lay_panel_room()

    def _lay_panel_room(self):
        gap = parts.px(20)
        item = self.beside_box.itemAt(1)
        if item is not None and item.spacerItem() is not None:
            item.spacerItem().changeSize(self.panel.width() + gap, 0)
            self.beside_box.invalidate()
        self.beside.setMinimumHeight(self.panel.height())

    # --- the figures ------------------------------------------------------------------------------------------ #
    def answer(self):
        head = jlpt_headline(self.levels)
        return strings.STATS_ANSWER["jlpt"].format(level=head[0][0], pct=int(head[1] * 100)) if head else ""

    def show_figures(self, figures):
        if figures != self.figures:
            self.looks.clear()                            # a new read (a Generate, a sync): the panel reads again
        self.figures = figures
        self.levels = [tuple(level) for level in (figures.get("jlpt") or [])]
        head = jlpt_headline(self.levels)
        if self.level is None and head:
            self.level = head[0][0]
        self.bars.set_levels(self.levels, self.level)
        self._question()
        if self.isVisible():
            self.load()

    def showEvent(self, event):
        super().showEvent(event)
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
        if self.detail is None:
            parts.set_text(self.state, strings.JLPT_READING)
        bridge.run_in_worker(_detail, language, _settings(self.page.shell),
                             then=lambda got: self._landed(asked, language, got),
                             failed=lambda info: self._landed(asked, language, None))

    def _landed(self, asked, language, got):
        if sip.isdeleted(self) or asked != self.asked or self.page is None or language != self.page.language:
            return
        if got is None:                                   # a failed read keeps what is drawn (or shows nothing)
            got = self.detail if self.detail is not None else {"read": None, "grammar": None}
        got["language"] = language
        self.detail = got
        self.grid.known_now.clear()                       # (the read holds every ✓ written before it)
        self._draw()

    def set_level(self, level):
        if level != self.level:
            self.level = level
            self.bars.set_levels(self.levels, level)
            self._question()
            self._draw()

    def set_view(self, view):
        self.view = view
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

    def _filtered(self, key):
        self.pick = key
        self._draw_words()

    def _draw(self):
        if self.view == "words":
            self._draw_words()
        else:
            self._draw_grammar()
        QTimer.singleShot(0, self._scrolled)

    # --- 3A: the fill as you scroll, and the panel kept in sight ----------------------------------------------- #
    def _scrolled(self, _value=None):
        if sip.isdeleted(self) or self.area is None or not self.isVisible():
            return
        view = self.area.viewport()
        if self.view == "words":
            bottom = self.grid.mapFrom(view, QPoint(0, view.height())).y()
            if self.grid.ensure(bottom + AHEAD * view.height()):
                self.beside.updateGeometry()
            self._place_panel()
        else:
            self.g_card.put_away()
            self.g_rest.stop()
            bottom = self.grammar.mapFrom(view, QPoint(0, view.height())).y()
            self._grammar_ensure(bottom + AHEAD * view.height())

    def _place_panel(self):
        """1B: the panel at the grid's right, kept in sight while the grid scrolls past (never above the grid's top,
        never below its end)."""
        grid = self.beside.geometry()
        x = grid.x() + self.grid.width() + parts.px(20)
        top = grid.y()
        if self.area is not None:
            seen = self.words.mapFrom(self.area.viewport(), QPoint(0, 0)).y() + parts.px(12)
            top = max(top, min(seen, grid.y() + max(self.grid.height(), self.panel.height()) - self.panel.height()))
        if self.panel.pos() != QPoint(x, top):
            self.panel.move(x, top)
        if not self.panel.isVisible() and self.words.isVisible():
            self.panel.show()
            self.panel.raise_()

    # --- Words -------------------------------------------------------------------------------------------------- #
    def _draw_words(self):
        from app import jlpt
        got = (self.detail or {}).get("read")
        if got is None or self.level is None:
            self.grid.set_cells([])
            self.set_fold(0)
            if self.detail is not None:
                parts.set_text(self.state, "")
            return
        parts.set_text(self.state, "")
        held, made = self.level_made
        if held is not self.detail:                       # a new read: every level made again
            made = {}
            self.level_made = (self.detail, made)
        if self.level not in made:                        # once a level a read (a switch back reads none of it)
            cells, apart = (self.detail.get("cells") or {}).get(self.level) or \
                jlpt.cells(self.level, got.counts, got.known, got.aside, self.detail.get("first"))
            counts = Counter(c.state for c in cells)     # one pass (the chips' four counts)
            counts["absent"] += counts["aside"]
            made[self.level] = (cells, apart, counts, {})
        cells, apart, counts, shown_by = made[self.level]
        # Coming up when it opens; a level with nothing coming up opens on every word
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
                shown, heads = word_heads(shown, self.detail.get("shows") or {})
            shown_by[self.filter] = (shown, heads)
        self.grid.set_cells(*shown_by[self.filter])
        self.set_fold(len(apart), parts.plural(strings.JLPT_APART, len(apart)).format(n=parts.n(len(apart))))
        parts.set_text(self.apart, " · ".join(f"{w.word}（{w.reading}）" for w in apart))

    def _peek(self, cell):
        """1B: the word the pointer rested on (or pressed) in the panel — the word and reading at once, its meaning
        and lines from the kept read, else one worker read (dropped from the panel if another word is shown by then)."""
        from app.qt.stats_page import _settings
        from app.services import jlpt_words
        known = cell.state == "known" or cell.key in self.grid.known_now
        settings = _settings(self.page.shell) if self.page is not None else None
        mine = jlpt_words.can_mine(settings)
        meanings = (settings or {}).get("journey_meanings")
        if meanings != self.looks_meanings:               # the journey's *Meanings* changed: the kept reads are old
            self.looks.clear()
            self.looks_meanings = meanings
        hit = self.looks.get(cell.key)
        self.grid.peeked = cell.key
        self.grid.update()
        self.panel.show_word(cell, known, hit, mine, cell.key in self.carded)
        if hit is not None:
            return
        language = self.page.language if self.page is not None else "ja"
        bridge.run_in_worker(jlpt_words.look, language, cell.key, cell.word, cell.uses > 0, settings,
                             then=lambda got, key=cell.key: self._looked(key, got, mine, meanings),
                             failed=lambda _info, key=cell.key: self._looked(key, jlpt_words.Look("", []), mine,
                                                                             meanings, keep=False))

    def _looked(self, key, got, mine, meanings=None, keep=True):
        """A read landed: kept only when it read under the *Meanings* the kept reads follow now (a change meanwhile:
        the next rest reads again) and only when it read (a failed read is shown empty, never kept: the next rest
        tries again)."""
        if sip.isdeleted(self):
            return
        if keep and meanings == self.looks_meanings:
            self.looks[key] = got
        if self.panel.cell is not None and self.panel.cell.key == key:
            self.panel.show_look(got, mine)

    def _know_word(self):
        """✓ Known: the word written known (the shell's `mark_words`, a worker), dimmed in place at once; the toast's
        Undo takes it back."""
        cell = self.panel.cell
        shell = self.page.shell if self.page is not None else None
        services = getattr(shell, "services", None)
        if cell is None or services is None or not hasattr(services, "mark_words"):
            return
        language, key = self.page.language, cell.key
        self.grid.known_now.add(key)                      # at once: the cell and the panel known
        self.grid.update()
        self.panel.show_word(cell, True, self.looks.get(key), self.panel.mine, key in self.carded)

        def done(result):
            if sip.isdeleted(self):
                return
            if result is None or not getattr(result, "done", False) or getattr(result, "error", None):
                self._unknow(key)
                return
            toasts = getattr(shell, "toasts", None)
            if toasts is not None:
                toasts.show(strings.JLPT_WORD_KNOWN_TOAST.format(word=cell.word),
                            undo=lambda: bridge.run_in_worker(services.undo_marks, language, result.undo_id,
                                                              then=lambda _r: self._unknow(key),
                                                              failed=lambda _i: None))
        press.run(self.panel.know, f"jlpt-known:{key[0]}", services.mark_words, language, [(key[0], "known")],
                  then=done, failed=lambda _info: self._unknow(key), win=shell)

    def _unknow(self, key):
        if sip.isdeleted(self):
            return
        self.grid.known_now.discard(key)
        self.grid.update()
        cell = self.panel.cell
        if cell is not None and cell.key == key:
            self.panel.show_word(cell, cell.state == "known", self.looks.get(key), self.panel.mine,
                                 key in self.carded)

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
        waiting, met, basics, absent = grammar_groups(table, self.detail.get("known_points"))
        self.g_waiting = waiting
        unread = table.get("unread") or 0
        parts.set_text(self.g_state, strings.JLPT_UNREAD.format(n=parts.n(unread)) if unread else "")
        parts.show(self.g_state, unread)
        parts.set_text(self.g_head, f"{strings.JLPT_WAITING_HEAD}  {parts.n(len(waiting))}")
        parts.show(self.g_head, True)
        made = [(point.id, row.get("clear"), row.get("files"), tuple(row.get("example") or ()))
                for point, row in waiting]
        if made != self.g_made:                           # rows made once per change of the list, never per draw
            self._clear_rows()
            self.g_made = made
            self.grammar_limit = 0
            self._grammar_more(GRAMMAR_SHOWN)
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
        for w in self.row_widgets:
            self.g_rows.removeWidget(w)
            w.hide()
            w.deleteLater()
        self.row_widgets = []
        self.g_made = []

    def _grammar_more(self, count):
        waiting = getattr(self, "g_waiting", [])
        start, stop = self.grammar_limit, min(len(waiting), self.grammar_limit + count)
        for point, row in waiting[start:stop]:
            w = GrammarRow(point, row, self.grammar)
            w.known.connect(self._know)
            w.entered.connect(self._grammar_entered)
            w.left.connect(self._grammar_left)
            self.g_rows.addWidget(w)
            self.row_widgets.append(w)
        self.grammar_limit = stop
        return stop - start

    def _grammar_ensure(self, bottom):
        """3A for grammar: the next rows made once the made ones end above `bottom` (the grammar's coordinates)."""
        if not self.row_widgets or self.grammar_limit >= len(getattr(self, "g_waiting", [])):
            return False
        last = self.row_widgets[-1]
        want = last.heightForWidth(last.width()) if last.hasHeightForWidth() else last.sizeHint().height()
        if (len(self.row_widgets) > 1 and last.y() <= self.row_widgets[-2].y()) or last.height() * 4 < want * 3:
            return False      # its rows not placed yet, or squeezed into the old height (a placed row is ~its want):
            #                   the section's resize asks again once they are
        if last.mapTo(self.grammar, QPoint(0, last.height())).y() >= bottom:
            return False
        return bool(self._grammar_more(GRAMMAR_SHOWN))

    def _grammar_entered(self, row):
        self.g_hover = row
        self.g_rest.start()

    def _grammar_left(self, row):
        if self.g_hover is row:
            self.g_hover = None
        self.g_rest.stop()
        if self.g_card.row is row:
            self.g_card.put_away()

    def _grammar_rested(self):
        row = self.g_hover
        if row is not None and not sip.isdeleted(row) and row.isVisible() and (row.lines() or row.point.formation):
            self.g_card.show_for(row)

    def _know(self, point_id):
        """✓ I know this: the point written known (`grammar_marks`, on a worker), the toast's Undo takes it back."""
        if self.page is None:
            return
        from app import jlpt
        from app.services import grammar_marks
        language = self.page.language
        pattern = next((p.pattern for p in jlpt.points() if p.id == point_id), point_id)
        if self.detail is not None:                       # at once: the row moves to Met (the write follows)
            self.detail["known_points"] = set(self.detail.get("known_points") or ()) | {point_id}
            self._draw_grammar()

        def done(result):
            if result is None or not getattr(result, "done", False) or getattr(result, "error", None):
                self.load()                               # the write failed: what the file says
                return
            self.load()                                   # what the file now says (a read begun before the write)
            toasts = getattr(self.page.shell, "toasts", None)
            if toasts is not None:
                toasts.show(strings.JLPT_KNOWN_TOAST.format(pattern=pattern),
                            undo=lambda: self._undo(language, result.undo_id))

        bridge.run_in_worker(grammar_marks.apply, language, [point_id], then=done,
                             failed=lambda _info: self.load())

    def _undo(self, language, undo_id):
        from app.services import grammar_marks
        bridge.run_in_worker(grammar_marks.undo, language, undo_id, then=lambda _r: self.load(),
                             failed=lambda _info: self.load())
