"""The wall (FIN-WALL): Finished's titles as their covers side by side, a title opening in place.

`Wall` is the rows' list (`rows.RowsView`: its model, picks, presses' marks, ⋯, tooltips, dropped files) with another
geometry: `visualRect` and `indexAt` answer a cover's place. The model's entries are Finished's as before; a month has no
place of its own (its name shows beside the scroll bar while it moves: `_Month`, in the page's margin, off the pictures).

- **Fast by how it draws:** covers are opaque pictures of whole device pixels (`covers.Tiles`), copied as they are under
  an unscaled painter; every place lies on a whole device pixel (`rows.whole_step`). A cover not read yet is an empty
  place, never a stand-in drawn to be thrown away; a title with no picture gets its two-colour cover a few a frame.
- **Loading:** the first screen is read while the page is still hidden and the window rests, so it is simply there. Else
  what is in sight is read first, from the eye outward; then the rows a scroll comes to. `motion.Usher` lights it in.
- **A title opens in place** (`_Panel`, one clock): the rows part, its cover goes to the panel's left. At rest nothing runs.
  A frame of it moves the lines of covers as they stand on the screen and paints only what changed (`_slid`).
"""
import math
import time

from PyQt6.QtCore import QModelIndex, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QRegion, QTransform
from PyQt6.QtWidgets import QAbstractItemView, QWidget

from app import scrub, theme
from app.qt import covers, motion, rows, stones, strings, style, title_art
from app.services import view_rows

CELL, CELL_H, GAP, TOP = 106, 150, 8, 6                    # px at 100 %, times the text size (the approved picture's)
PANEL = 1.4                                                # an open title's height, in covers (the approved picture's)
AHEAD = 2                                                  # screens read ahead of a scroll
STILL_S = .15                                              # the wall rests this long after a scroll
HIDDEN_MB = 20                                             # of the covers' room kept while another tab shows
DRAW_MS = 5                                                # a frame's room for two-colour covers


class _Up(rows._Picks):
    """What Esc and Back close on the wall: the picks first, then the open title (one overlay of the shell's router)."""

    def isVisible(self):
        return self.view.isVisible() and (super().isVisible() or self.view.model().open_key is not None)

    def close(self):
        if super().isVisible():
            super().close()
        else:
            self.view.open_title(None)


class _Month(QWidget):
    """The month the wall stands at, in the page's margin beside the scroll bar: *Dec / ’26*, only while it moves."""

    def __init__(self, view, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.view, self.name, self.shown = view, "", 0.0
        self.hide()

    def show_at(self, name):
        bar, h = self.view.verticalScrollBar(), round(30 * rows.fz())
        at = bar.mapTo(self.parentWidget(), QPoint(bar.width(), 0))
        y = round((bar.height() - h) * bar.value() / max(1, bar.maximum()))
        self.setGeometry(at.x(), at.y() + y, self.parentWidget().width() - at.x(), h)
        self.name, self.shown = name, 1.0
        self.setVisible(" " in name)                # (*Earlier* has no date to name)
        self.update()

    def fade(self, k):
        self.shown = 1.0 - k
        self.setVisible(self.shown > 0 and not self.isHidden())
        self.update()

    def paintEvent(self, _event):
        month, _sp, year = self.name.partition(" ")
        p, h = QPainter(self), self.height() / 2
        p.setOpacity(self.shown)
        for text, y in ((month[:3], h * .55), ("’" + year[-2:], h * 1.45)):
            rows.TEXT.draw(p, 0, y, text, "disk-mark", self.width(), rows.c("ink-dim"), weight=450, align="centre", elide=False,
                           dpr=self.devicePixelRatioF())


class _Panel:
    __slots__ = ("key", "k", "start", "to")

    def __init__(self, key):
        self.key, self.k, self.start, self.to = key, 0.0, 0.0, 1.0


class WallDelegate(rows.RowDelegate):
    def parts(self, entry, rect, near=None):
        if entry[0] != rows.FINISHED:
            return super().parts(entry, rect, near)
        row, out = entry[1], []
        panel = self.view.panel_rect(row.key)
        if panel is not None:
            g = self.view.panel_parts(row, panel)
            out += [("put-back", g["back"], strings.FIN_PUT_BACK_TIP, None), ("more", g["more"], strings.FIN_MORE_TIP, None)]
            out += [("fin-ep", r, self.view.ep_tip(ep), ep) for ep, _at, r in g["eps"]]
            out += [(name, r, tip, None) for name, r, tip in self.view.line_parts(row, g)]
            out += [("open", g["cover"], strings.FIN_CLOSE_TIP, None), ("panel", panel, self.view.tile_tip(row), None)]
        if rows.finished_pre(row):
            out.append(("pre", self.pre_rect(rect), rows.pre_names(rows.finished_pre(row)), None))
        back, more = self.tile_acts(rect)
        return out + [("put-back", back, strings.FIN_PUT_BACK_TIP, None), ("more", more, strings.FIN_MORE_TIP, None),
                      ("open", rect, self.view.tile_tip(row), None)]

    @staticmethod
    def tile_acts(r):
        """(*Put back*'s rect, ⋯'s) at a cover's foot."""
        f = rows.fz()
        side, inset = round(24 * f), round(5 * f)
        more = QRect(r.right() + 1 - inset - side, r.bottom() + 1 - inset - side, side, side)
        return QRect(r.left() + inset, more.top(), more.left() - 4 - r.left() - inset, side), more

    def drop_unsheeted(self, dpr):
        """The stones' sheet landed: no picture with a stone in it is kept here, so what shows one is painted again."""
        super().drop_unsheeted(dpr)
        return True

    @staticmethod
    def pre_rect(r):
        side = round(22 * rows.fz())
        return QRect(r.right() + 1 - side, r.top(), side, side)

    def paint(self, p, option, index):
        entry = self._entry(index)
        if entry[0] != rows.FINISHED:
            return super().paint(p, option, index)
        from PyQt6.QtWidgets import QStyle
        lit = bool(option.state & QStyle.StateFlag.State_MouseOver) or self.view.focus_visible
        self.view.dress(p, entry[1], option.rect, 1.0 if lit else 0.0, self.view.focus_visible)


class Wall(rows.RowsView):
    add_requested = pyqtSignal()                    # the first empty place: *Add what you finished before…*
    at = {}                                         # entry index -> its place (class defaults: Qt asks while it is made)
    order, panels, months, cols, q, dpr, cw, ch, xs, step, head, ph = (), (), (), 1, 1, 1.0, CELL, CELL_H, (0,), 158, TOP, 0
    _laid = large = None                            # the entries its places were worked out for (`large`: made by now)
    _scrolled, _read_to = 0.0, None                 # when it was last scrolled · the last row of covers it read past

    def __init__(self, name, tooltips=None, parent=None):
        super().__init__(name, tooltips, parent)
        self.delegate = WallDelegate(self)
        self.setItemDelegate(self.delegate)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)       # (a bar come or gone moves no cover)
        self.ground = rows.c("case-stone").rgb()
        self.lip = (rows.c("case-lip").rgb(), rows.c("case-lip-hi").rgb())
        self.hole = None                            # an empty place, drawn once at this size
        self.tiles = covers.Tiles(self._covers_in, owner=self)
        self.large = covers.Tiles(self._large_in, room_mb=8, owner=self)
        self.usher = motion.Usher(self, self._lit)
        self.art = title_art.TitleArt(self, self._art_moved)
        self.ghosts, self.figures = (), {}          # Goal's covers for the empty places · `stats.finished_page`'s answer
        self.panels = []
        self.picked_ep = None                       # the open title's episode the ring is on (its id)
        self.ep_first = 0                           # ... and the first episode its line shows
        self._adding = False                        # a press began on *Add what you finished before…*
        self.glow = {}                              # row key -> how far its hover look is in
        self._glowing = set()
        self._anim = None
        self._parting = False                       # an opening's frame is setting its places now
        self._drawn = {}                            # a title with no picture -> its two-colour cover at this size
        self._to_draw = []
        self.month = _Month(self, parent or self)
        self.picks = _Up(self)
        self._draw_timer = QTimer(self)
        self._draw_timer.setSingleShot(True)
        self._draw_timer.timeout.connect(self._draw_some)
        self.verticalScrollBar().valueChanged.connect(self._month_shows)

    # --- where everything is ---------------------------------------------------------------------------------------- #
    def _in_step(self):
        """(Before a place is asked for.) Rows came or went and Qt's layout is still to come: laid out now."""
        if self.large is not None and self._laid is not self.model().entries:
            self._lay()

    def update(self, *what):
        """A title painted again: its cover, and its panel while it is open."""
        if what and isinstance(what[0], QModelIndex):
            where = QRegion(self.visualRect(what[0]))
            for x in self.panels:
                if self._row_of_key(x.key) == what[0].row():
                    where += self.panel_rect(x.key)
            self.viewport().update(where)
        else:
            super().update(*what)

    def doItemsLayout(self):
        self._lay()
        QAbstractItemView.doItemsLayout(self)

    def resizeEvent(self, event):
        QAbstractItemView.resizeEvent(self, event)
        self._lay()
        self.updateGeometries()
        self.usher.arrived()

    def _width(self):
        """The covers' room across; hidden, what it will be (the shown list's: `RowsView.warm_like`)."""
        like = self.warm_like
        if self.isVisible() or like is None or like is self:
            return self.viewport().width()
        return like.width() - self.verticalScrollBar().sizeHint().width()

    def showEvent(self, event):
        self._lay()
        self.usher.over()
        if not event.spontaneous() and self.order:
            self.usher.arrive(self._light_ways(*self._in_sight()))
        super().showEvent(event)

    def _light_ways(self, a, b):
        """How far along the light's way each place a..b is, and an open title's panel, from the top left corner to the
        bottom right one (`motion.Usher.arrive`)."""
        across, down = max(1, self.cols - 1), max(1, (b - 1) // self.cols - a // self.cols)
        ways = {n: (n % self.cols / across + (n // self.cols - a // self.cols) / down) / 2 for n in range(a, b)}
        for x in self.panels:
            n = self._place_of(x.key)
            if n in ways:
                ways[x.key] = min(1.0, (0.5 + (n // self.cols - a // self.cols + 1) / down) / 2)
        return ways

    def _lay(self):
        self._laid = self.model().entries
        self.dpr = self.viewport().devicePixelRatioF() or 1.0
        q = self.q = rows.whole_step(self.dpr)
        f = rows.fz()
        snap = lambda v: max(q, round(v / q) * q)
        w, gap = self._width(), snap(GAP * f)
        self.cols = max(2, round((w + gap) / (CELL * f + gap)))
        self.cw = max(q, int((w - gap * (self.cols - 1)) / self.cols) // q * q)
        self.ch = snap(self.cw * CELL_H / CELL)
        self.xs = [round(i * (w - self.cw) / (self.cols - 1) / q) * q for i in range(self.cols)]
        self.step, self.ph = self.ch + gap, snap(self.ch * PANEL) + gap
        self.head, self.order, self.months, month = snap(TOP), [], [], ""
        for i, (kind, payload, _l) in enumerate(self.model().entries):
            if kind == rows.FINISHED:
                self.order.append(i)
                self.months.append(month)
            elif kind == rows.MONTH:
                month = payload
            elif kind == rows.EMPTY:
                self.head = snap(self.delegate.sizeHint(None, self.model().index(i, 0)).height())
        self.at = {i: n for n, i in enumerate(self.order)}
        d = self.dpr
        look = ((round(self.cw * d), round(self.ch * d)), theme.RADII["cover-tile"] * d, self.ground, self.lip)
        if look[0] != self.tiles.size:
            self._drawn.clear()
            self.hole = None
        self.tiles.set_look(*look)
        self.tiles.screens((self.viewport().height() // self.step + 1) * self.cols)
        big = self.ph - gap
        self.large.set_look((round(snap(big * CELL / CELL_H) * d), round(big * d)), *look[1:])
        keys = {self.model().entries[i][1].key for i in self.order}
        self.panels = [x for x in self.panels if x.key in keys]
        if self.model().open_key not in keys:
            self.model().open_key = None
        self.art.set_look(title_art.Look(self.xs[-1] + self.cw, self.large.size[1] / d, self.large.size[0] / d, 0, d, f,
                                         self.ground, rows.c("case-night").rgb(), self.lip, theme.RADII["cover-tile"]))
        self.art.follow(self._row_named(self.model().open_key))

    def set_ghosts(self, refs):
        """Goal's covers for the empty places after *Add…*."""
        refs = tuple(r for r in refs if covers.showable(r))
        if refs != self.ghosts:
            self.ghosts = refs
            self.viewport().update()

    def set_figures(self, figures):
        self.figures = figures
        if self.panels:
            self.viewport().update()

    def _row_named(self, key):
        i = self._row_of_key(key) if key is not None else None
        return None if i is None else self.model().entries[i][1]

    def _art_moved(self):
        """The open title's art came, or its light went up a little."""
        self.viewport().update(self.panel_rect(self.model().open_key) or QRect())

    def _place_of(self, key):
        row = self._row_of_key(key)
        return self.at.get(row)

    def _y(self, line):
        """A line of covers' top in the whole wall, the open panels above it counted as far as they are open."""
        y = self.head + line * self.step
        for x in self.panels:
            n = self._place_of(x.key)
            if n is not None and n // self.cols < line:
                y += self._h(x)
        return y

    def _h(self, panel):
        return round(panel.k * self.ph / self.q) * self.q

    def places(self):
        """Every place: the titles', *Add…*'s, and Goal's faint ones to the end of its line."""
        return (len(self.order) // self.cols + 1) * self.cols

    def place_rect(self, n):
        return QRect(self.xs[n % self.cols], self._y(n // self.cols) - self.verticalScrollBar().value(), self.cw, self.ch)

    def panel_rect(self, key):
        x = next((x for x in self.panels if x.key == key), None)
        n = self._place_of(key)
        if x is None or n is None:
            return None
        return QRect(0, self.place_rect(n).top() + self.step, self.xs[-1] + self.cw, max(0, self._h(x) - self.step + self.ch))

    def visualRect(self, index):
        self._in_step()
        entries, i = self.model().entries, index.row()
        n = self.at.get(i) if index.isValid() else None
        if n is not None and self.xs:
            return self.place_rect(n)
        if index.isValid() and i < len(entries) and entries[i][0] == rows.EMPTY:
            return QRect(0, -self.verticalScrollBar().value(), self.viewport().width(), self.head)
        return QRect()

    def indexAt(self, pos):
        self._in_step()
        for x in self.panels:
            r = self.panel_rect(x.key)
            if r is not None and r.contains(pos):
                return self.model().index(self._row_of_key(x.key), 0)
        n = self._place_at(pos)
        return self.model().index(self.order[n], 0) if n is not None and n < len(self.order) else QModelIndex()

    def _place_at(self, pos):
        line = self._line_at(pos.y())
        for k in range(self.cols):
            if line >= 0 and self.place_rect(line * self.cols + k).contains(pos):
                return line * self.cols + k
        return None

    def _line_at(self, y):
        """The last line whose top is at or above `y` (the viewport's)."""
        y += self.verticalScrollBar().value()
        line = (y - self.head) // self.step
        while line > 0 and self._y(line) > y:
            line -= 1
        return line

    def updateGeometries(self):
        bar, h = self.verticalScrollBar(), self.viewport().height()
        last = (self.places() - 1) // self.cols
        bar.setRange(0, max(0, math.ceil((self._y(last + 1) - h) / self.q) * self.q))
        bar.setPageStep(h)
        bar.setSingleStep(max(self.q, round(self.step / 3 / self.q) * self.q))

    def scrollContentsBy(self, _dx, dy):
        self._scrolled = time.monotonic()
        self.usher.arrived()
        line = self._line_at(0 if dy > 0 else self.viewport().height())
        if line != self._read_to:                   # a new row of covers: the ones after it are read before they come
            self._read_to = line
            a, here, past, b = self._ahead()
            refs = self._refs(a, here)[::-1] if dy > 0 else self._refs(past, b)
            for ref in refs:
                self.tiles.get(ref)                 # (wanted soon: the last to go)
            self.tiles.ask(refs, now=False)
        if self._parting:
            return                                  # (an opening's own frame, the last too: it moves the lines itself)
        if self._moving():
            self.viewport().update()
        else:
            self.viewport().scroll(0, dy)

    def scrollTo(self, index, hint=QAbstractItemView.ScrollHint.EnsureVisible):
        r = self.visualRect(index)
        if r.isValid():
            whole = self.panel_rect(self.model().entries[index.row()][1].key) if self.panels else None
            bottom, h, bar = (whole or r).bottom() + 1, self.viewport().height(), self.verticalScrollBar()
            if r.top() < 0 or hint == QAbstractItemView.ScrollHint.PositionAtTop:
                bar.setValue(bar.value() + r.top() - self.head)
            elif bottom > h:
                bar.setValue(bar.value() + min(-(-(bottom - h) // self.q) * self.q, r.top()))

    def moveCursor(self, action, _modifiers):
        A, n, last = QAbstractItemView.CursorAction, self.at.get(self.currentIndex().row(), -1), len(self.order) - 1
        if last < 0:
            return QModelIndex()
        page = max(1, self.viewport().height() // self.step) * self.cols
        by = {A.MoveLeft: -1, A.MovePrevious: -1, A.MoveRight: 1, A.MoveNext: 1, A.MoveUp: -self.cols,
              A.MoveDown: self.cols, A.MovePageUp: -page, A.MovePageDown: page}
        to = 0 if action == A.MoveHome or n < 0 else last if action == A.MoveEnd else n + by.get(action, 0)
        if to < 0:
            to = 0 if action in (A.MoveLeft, A.MovePrevious, A.MovePageUp) else n
        return self.model().index(self.order[min(to, last)], 0)

    # what the rows' list asks of its own geometry
    def _in_sight(self, screens=0, h=None):
        """(first, past the last) place on screen (`h` high), with `screens` more each way."""
        h = h or self.viewport().height()
        a, b = self._line_at(-screens * h), self._line_at(h + screens * h)
        return max(0, a) * self.cols, min(self.places(), (b + 1) * self.cols)

    def _ahead(self):
        """(first read ahead, first on screen, past the last on screen, past the last read ahead): no more each way than
        the covers' room holds beside the screen's own (a large window: else the ones ahead would push those out)."""
        (a, b), (here, past) = self._in_sight(AHEAD), self._in_sight()
        each = max(0, self.tiles.fits() - (past - here)) // 2
        return max(a, here - each), here, past, min(b, past + each)

    def _on_screen(self):
        a, b = self._in_sight()
        return [(self.order[n], self.place_rect(n)) for n in range(a, min(b, len(self.order)))]

    def _near(self):
        a, b = self._in_sight(1)
        return (self.order[a], self.order[min(b, len(self.order)) - 1]) if a < len(self.order) else (0, 0)

    def _anchor(self):
        on = next(((i, r) for i, r in self._on_screen() if r.bottom() > 0), None)
        return None if on is None else (self.model().keys[on[0]], on[1].top())

    def _repaint_spliced(self, _shown):
        return False

    def _warm_hovered(self):
        pass

    def _warm_one(self):
        """At rest: the covers a scroll comes to next; hidden, the first screen's, so the page is simply there (the
        oldest others let go). The shown list first, as it moves or warms its own rows."""
        like = self.warm_like
        if not self.isVisible():
            if like is None or like is self or not like.isVisible():
                return
            if like._warm.isActive() or like.parting is not None or \
                    time.monotonic() - like._moved < rows.WARM_IDLE_MS / 1000:
                self._rest()
                return
            self._lay()
            a, b = self._in_sight(h=like.window().height())
            ways = self._light_ways(a, b)           # (in the light's own order: it finds the ones it meets first)
            refs = [r for n in sorted(range(a, b), key=ways.get) for r in self._refs(n, n + 1)]
            for n in range(a, min(b, len(self.order))):       # ... and the titles with no picture, a few a turn
                row = self.model().entries[self.order[n]][1]
                if row.cover is None or self.tiles.get(row.cover) is None and not self.tiles.coming(row.cover):
                    self._plain(row.cover_title)
            for ref in refs:
                self.tiles.get(ref)                 # (used now: the last to go)
            self.tiles.trim(HIDDEN_MB)
            self.tiles.ask(refs, now=False, hidden=True)
        else:
            a, _here, _past, b = self._ahead()
            self.tiles.ask(self._refs(a, b), now=False)
            if self.month.isVisible():
                motion.clock().animate(theme.MOTION["month-stays"], self.month.fade, points="linear", kind="fade",
                                       owner=self)

    def _month_shows(self):
        a, _b = self._in_sight()
        if not self._moving() and self.isVisible() and a < len(self.months):
            self.month.show_at(self.months[a])

    # --- the covers ------------------------------------------------------------------------------------------------- #
    def _refs(self, a, b):
        entries = self.model().entries
        return [r for r in (entries[self.order[n]][1].cover for n in range(a, min(b, len(self.order)))) if r is not None]

    def _covers_in(self, refs):
        if self.isVisible():
            if self.usher.arriving:                 # (the light brings up those it hasn't reached)
                refs = self.usher.came(refs)
            if refs and time.monotonic() - self._scrolled > STILL_S:       # (under a scroll a cover is simply there)
                self.usher.land(refs)
            if self.usher.began is not None and not any(self.tiles.coming(r) for r in self._refs(*self._in_sight())):
                self.usher.over()                   # the last one on screen is in
            self._lit(refs)                         # in the next frame, whatever its light

    def _large_in(self, _refs):
        """An open title's cover at its panel's size: painted where it is, the rest of the wall stays."""
        where = QRegion()
        for x in self.panels:
            r = self.panel_rect(x.key)
            if r is not None:
                where += r
                where += self._flying(x, r).toAlignedRect().adjusted(-1, -1, 1, 1)
        self.viewport().update(where)

    def _lit(self, keys):
        """The places of `keys` (covers, or titles with none) painted again; None: every place, or as the page opens those
        whose light changed."""
        if keys is None:
            where = QRegion() if self.usher.stepped else QRegion(self.viewport().rect())
            for n in self.usher.stepped:
                where += self.place_rect(n) if isinstance(n, int) else self.panel_rect(n) or QRect()
            return self.viewport().update(where)
        keys, entries, where = set(keys), self.model().entries, QRegion()
        for i, r in self._on_screen():
            row = entries[i][1]
            if row.cover in keys or row.cover_title in keys:
                where += r
        self.viewport().update(where)

    def _eye(self):
        at = self.viewport().mapFromGlobal(self.cursor().pos())
        return at if self.viewport().rect().contains(at) else QPoint(self.viewport().width() // 4, 0)

    def _ask(self, missing):
        """(A paint found places without their picture.) Read now, nearest the eye first."""
        eye, mid = self._eye(), QPoint(self.cw // 2, self.ch // 2)
        if self.usher.arriving:
            near = sorted(missing, key=lambda m: m[0].x() / self.viewport().width() + m[0].y() / self.viewport().height())
        else:
            near = sorted(missing, key=lambda m: (m[0].topLeft() + mid - eye).manhattanLength())
        fresh = self.tiles.unasked([ref for _r, ref in near])
        if time.monotonic() - self._scrolled > STILL_S:           # (what a scroll comes to lights up as it lands)
            self.usher.begin((eye.x(), eye.y()), math.hypot(self.viewport().width(), self.viewport().height()))
        if fresh:
            QTimer.singleShot(0, lambda: self.tiles.ask(fresh, now=True))     # (after this frame: never beside it)

    def _plain(self, title):
        """The two-colour cover of a title with no picture, or None: drawn a few a frame (`_draw_some`)."""
        if scrub.drawing():                         # (a picture being taken: its own cover, scrubbed, never kept)
            return rows.cover(title, self.cw, self.ch, self.dpr, large=True)
        pix = self._drawn.get(title)
        if pix is None and title not in self._to_draw:
            self._to_draw.append(title)
            if not self._draw_timer.isActive():
                self._draw_timer.start(0)
        return pix

    def _cut(self, picture=None):
        """`picture` lying in the stone as the covers read from disk do; None: an empty place, to its bottom."""
        pix = QPixmap(*self.tiles.size)
        pix.fill(rows.c("case-hole"))
        p = QPainter(pix)
        if picture is not None:
            p.drawPixmap(pix.rect(), picture)
        covers.cut_in(p, pix.width(), pix.height(), self.tiles.radius, self.lip, deep=picture is None)
        covers.cut_corners(p, pix.width(), pix.height(), self.tiles.radius, self.ground)
        p.end()
        return pix

    def _draw_some(self):
        until, done = motion.clock().now() + DRAW_MS, []
        while self._to_draw:
            title = self._to_draw.pop(0)
            self._drawn[title] = self._cut(rows.cover(title, self.cw, self.ch, self.dpr, large=True))
            done.append(title)
            if motion.clock().now() >= until:
                break
        if len(self._drawn) > 400:                  # (the oldest go: each is drawn again in a fraction of a frame)
            for title in list(self._drawn)[:200]:
                del self._drawn[title]
        if self.isVisible():
            if self.usher.arriving:
                done = self.usher.came(done)
            self.usher.land(done)
            self._lit(done)
        if self._to_draw:
            self._draw_timer.start(0)

    # --- the drawing ------------------------------------------------------------------------------------------------ #
    def paintEvent(self, event):
        self._follow_ratio()
        self._in_step()
        p, clip, d = QPainter(self.viewport()), event.region(), self.dpr
        entries, n_titles = self.model().entries, len(self.order)
        a, b = self._in_sight()
        missing, dressed, places, lacks, y0 = [], [], [], {}, 0
        for n in range(a, b):
            if n == a or n % self.cols == 0:
                y0 = self._y(n // self.cols) - self.verticalScrollBar().value()
            r = QRect(self.xs[n % self.cols], y0, self.cw, self.ch)
            if clip.intersects(r):
                places.append((n, r))
        gaps = QRegion(clip)                                         # the ground between the places only: a cover is
        for _n, r in places:                                         # whole, and painting under it is half its cost
            gaps -= QRegion(r)
        for x in self.panels:                                        # (an open one's corners alone show the stone)
            r, edge = self.panel_rect(x.key) or QRect(), theme.RADII["cover-tile"]
            if r.height() > 2 * edge:
                gaps -= QRegion(r.adjusted(0, edge, 0, -edge)) + QRegion(r.adjusted(edge, 0, -edge, 0))
        if not gaps.isEmpty():
            p.setClipRegion(gaps)
            p.fillRect(event.rect(), rows.c("case-stone"))
            p.setClipping(False)
        if entries and entries[0][0] == rows.EMPTY:
            option = self.viewOptions() if hasattr(self, "viewOptions") else None
            self._paint_empty(p, option)
        p.setWorldTransform(QTransform.fromScale(1 / d, 1 / d))      # one unit = one device pixel: covers are copied
        opening = {x.key: x.k for x in self.panels}
        for n, r in places:
            if n >= n_titles:
                self._paint_place(p, r, n - n_titles, d)
                continue
            row = entries[self.order[n]][1]
            self.delegate.paints += 1
            ref = row.cover
            pix, name = self.tiles.get(ref) if ref is not None else None, ref
            if pix is None:
                if ref is not None and self.tiles.coming(ref):
                    missing.append((r, ref))
                else:
                    name = row.cover_title
                    pix = self._plain(name)
            if pix is None and self.usher.arriving and not self.usher.set_off:
                lacks.setdefault(name, []).append(n)
            light = self.usher.light(name) if pix is not None else 0.0
            if n in self.usher.late:
                light = self.usher.up(n) if pix is not None else 0.0
                pix = pix if light else None
            if light < 1.0:
                self._paint_slot(p, r, d)
            if pix is not None:
                away = 1.0 - 0.65 * opening.get(row.key, 0.0)
                if light == 1.0 and (away < 1.0 or pix.hasAlphaChannel()):
                    p.fillRect(QRect(round(r.x() * d), round(r.y() * d), *self.tiles.size), rows.c("case-stone"))
                light *= away
                if light < 1.0:
                    p.setOpacity(light)
                p.drawPixmap(QRect(round(r.x() * d), round(r.y() * d), *self.tiles.size), pix)
                if light < 1.0:
                    p.setOpacity(1.0)
            if row.key in self.glow or row.key in self.picked_rows or row.studying or self.marked \
                    or row.prestudied:
                dressed.append((row, r))
        p.resetTransform()
        for row, r in dressed:
            self.dress(p, row, r, self.glow.get(row.key, 0.0), self._focus_key() == row.key)
        for x in self.panels:
            self._paint_panel(p, x, clip)
        if self.usher.arriving:
            if lacks:
                self.usher.await_(lacks)
            self._paint_light(p, places + [(x.key, self.panel_rect(x.key)) for x in self.panels])
        p.end()
        self.usher.go()
        if missing:
            self._ask(missing)

    def _paint_light(self, p, places):
        """The page as it opens: what the light hasn't reached lies under a thin dark, and where it passes a top edge
        shines."""
        veil, shine, edge = QColor(rows.c("case-stone")), QColor(rows.c("ink")), theme.RADII["cover-tile"]
        for n, r in places:
            dim = self.usher.dim(n)
            if r is None or dim <= 0:
                continue
            k = self.usher.glint(n)
            if n not in self.usher.late:            # (those come up out of their empty place)
                veil.setAlphaF(dim)
                p.fillRect(r, veil)
            if k > 0:
                g = QLinearGradient(r.left() + edge, 0, r.right() - edge, 0)
                for at, a in ((0, 0), (.5, .9 * k), (1, 0)):
                    shine.setAlphaF(a)
                    g.setColorAt(at, shine)
                p.fillRect(QRectF(r.left() + edge, r.top(), r.width() - 2 * edge, 1.5), g)

    def _paint_empty(self, p, _option):
        from PyQt6.QtWidgets import QStyleOptionViewItem
        option = QStyleOptionViewItem()
        option.rect = self.visualRect(self.model().index(0, 0))
        rows.RowDelegate.paint(self.delegate, p, option, self.model().index(0, 0))

    def _paint_slot(self, p, r, d):
        """A place whose cover is still to come: empty at rest, lighter as the usher's light runs over it."""
        k = max(0.0, (self.usher.place(r.center().x(), r.center().y()) - motion.Usher.REST) / (1 - motion.Usher.REST))
        at = QRect(round(r.x() * d), round(r.y() * d), *self.tiles.size)
        self.hole = self.hole or self._cut()
        p.drawPixmap(at, self.hole)
        if k > 0:
            p.fillRect(at, rows.faded("raised", k))

    def _paint_place(self, p, r, k, d):
        """An empty place: *Add…* in the first, a Goal title's cover, faint, in the next ones."""
        p.save()
        p.scale(d, d)
        ref = self.ghosts[k - 1] if 0 < k <= len(self.ghosts) else None
        pix = self.tiles.get(ref, dim=True) if ref is not None else None
        self.hole = self.hole or self._cut()
        p.drawPixmap(r, pix or self.hole)
        if pix is None and ref is not None and self.tiles.coming(ref, dim=True):
            self.tiles.ask([ref], now=False, dim=True)
        if k == 0:
            p.setFont(rows.TEXT.font("row-sub", dpr=d))
            p.setPen(rows.c("ink-dim"))
            p.drawText(QRectF(r).adjusted(6, 6, -6, -6), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       scrub.shown("＋\n" + strings.FIN_IMPORT))
        p.restore()

    def dress(self, p, row, r, k, focused=False):
        """What a cover shows over itself: under the hand or the keyboard (`k` of it) its title, *Put back* and ⋯; its
        ring when picked; the arrow while its cards are studied first; a press's arc."""
        f, d = rows.fz(), self.dpr
        marked = self.marked_part(row.episodes) if self.marked else None
        k = 1.0 if marked else k
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = theme.RADII["cover-tile"]
        if k > 0:
            p.setOpacity(k)
            g = QLinearGradient(0, r.top() + r.height() * .25, 0, r.bottom())
            g.setColorAt(0, rows.faded("shadow", 0))
            g.setColorAt(.55, rows.faded("shadow", .84))
            g.setColorAt(1, rows.faded("shadow", .96))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawRoundedRect(QRectF(r), radius, radius)
            back, more = self.delegate.tile_acts(r)
            p.setBrush(rows.c("raised"))
            p.drawRoundedRect(QRectF(back), theme.RADII["button-sm"], theme.RADII["button-sm"])
            rows.TEXT.draw(p, back.left(), back.center().y() + .5, strings.FIN_PUT_BACK, "button-sm", back.width(),
                           rows.c("ink"), weight=550, align="centre", dpr=d)
            if marked:
                self.delegate._paint_marked(p, more)
            else:
                rows.icon(p, "more", QRectF(more).adjusted(4, 4, -4, -4), rows.c("ink-dim"))
            p.setFont(rows.TEXT.font("row-sub", 600, d))
            p.setPen(rows.c("ink"))
            p.drawText(QRectF(r.left() + 7, back.top() - 40 * f, r.width() - 14, 36 * f),
                       Qt.AlignmentFlag.AlignBottom | Qt.TextFlag.TextWrapAnywhere, scrub.shown(rows.heard_title(row)))
        picked = row.key in self.picked_rows
        if picked or focused or k > 0:
            p.setOpacity(1.0 if picked or focused else k)
            p.setPen(QPen(rows.c("ring" if focused else "accent"), 2.5 if picked else 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(r).adjusted(1, 1, -1, -1), radius, radius)
        p.setOpacity(1.0)
        if row.studying:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rows.faded("shadow", .78))
            box = QRectF(r.left() + 5, r.top() + 5, 20 * f, 20 * f)
            p.drawEllipse(box)
            rows.icon(p, "up", box.adjusted(4, 4, -4, -4), rows.c("accent"), width=1.6)
        if rows.finished_pre(row):                  # J-STONES: pre-studied, at its shoulder
            sheet = stones.get(d, style.current()[1])
            if sheet is not None:
                sheet.draw(p, QPointF(r.right() - 9 * f, r.top() + 9 * f), ("pre", "spark"))
        p.restore()

    # --- an open title ---------------------------------------------------------------------------------------------- #
    def tile_tip(self, row):
        pct, _tone = view_rows.shown(row, self.delegate.score)
        status = row.status.tip if self.has_status(row) else ""
        return " · ".join(t for t in (row.title, row.line, row.date, f"{round(pct)} %" if pct is not None else "",
                                      status, strings.ROWS_STUDYING if row.studying else "") if t)

    @staticmethod
    def has_status(row):
        """Finished: only *Mining…* and its cards in Anki (*✓ N*)."""
        return row.status is not None and row.status.kind in ("in_anki", "mining")

    def ep_tip(self, ep):
        pct, _tone = view_rows.shown(ep, self.delegate.score)
        pre = strings.ROWS_STONE_PRE.format(date=rows.pre_day(ep.prestudied)).strip(" ·\n") if ep.prestudied else ""
        return " · ".join(t for t in (ep.label, ep.title, strings.FIN_KNOWN.format(pct=round(pct)) if pct is not None else "",
                                      pre) if t)

    def title_line(self, row):
        """*12 episodes · 4.9 h · 71 → 94 % known · Nov 2* — what isn't known is left out."""
        hours, grew = self.figures.get("hours") or {}, self.figures.get("grew") or {}
        h = sum(hours.get(e.id, 0.0) for e in row.episodes)
        had = [grew[e.id] for e in row.episodes if e.id in grew]
        out = [row.line] + ([strings.STATS_HOURS_VALUE_ROW.format(h=h)] if h else [])
        if had:
            then, now = (round(100 * sum(x[i] for x in had) / sum(x[i + 1] for x in had)) for i in (0, 2))
            out.append(strings.FIN_GREW.format(then=then, now=now) if now > then else strings.FIN_KNOWN.format(pct=now))
        return " · ".join(t for t in out + [row.date] if t)

    def panel_parts(self, row, r):
        """Where an open title's pieces are in its panel `r`. Its lines stand in the height of the whole panel, so they
        keep their place while it opens."""
        f, h = rows.fz(), round(self.large.size[1] / self.dpr)
        cw = round(self.large.size[0] / self.dpr)
        x, side = cw + round(24 * f), round(30 * f)
        top = r.top() + max(0, round((h - 178 * f) / 2))        # (title, line, stones, numbers, the picked one's line)
        clear = title_art.clear_part(r.width(), h, f, title_art.is_video(row.cover))    # its wide art's own: no words there
        more = QRect(r.right() + 1 - clear - side, r.top() + round(10 * f), side, side)
        w = round(rows.TEXT.metrics("button-sm", 550).horizontalAdvance(strings.FIN_PUT_BACK) + 24 * f)
        y, room = top + round(98 * f), more.right() - x - round(30 * f)     # (the last number off the brighter art)
        eps, most = row.episodes, max(1, int(room // (18 * f)) + 1)
        first = min(self.ep_first, max(0, len(eps) - most))
        if len(eps) > most:                         # more than the line holds: a stretch of it, moved on when one at its
            k = next((n for n, e in enumerate(eps) if e.id == self.picked_ep), 0)       # edge is picked, else it stays
            if not first < k < first + most - 1:    # under the hand
                first = min(max(0, k - most // 2), len(eps) - most)
        self.ep_first = first
        shown = eps[first:first + most]
        gap = min(64 * f, room / max(1, len(shown) - 1)) if len(shown) > 1 else 0
        half = max(9 * f, min(gap, 40 * f) / 2)
        line = [(e, QPointF(x + 10 * f + n * gap, y), QRect(round(x + 10 * f + n * gap - half), round(y - 16 * f),
                                                           round(2 * half), round(50 * f))) for n, e in enumerate(shown)]
        back = QRect(more.left() - 8 - w, more.top(), w, side)
        return {"cover": QRect(r.left(), r.top(), cw, r.height()), "x": x, "more": more, "y": y, "title": top + 26 * f,
                "line": top + 52 * f, "said": y + 54 * f, "room": back.left() - x - 16, "back": back, "eps": line,
                "first": first}

    def line_parts(self, row, g):
        """Under an open title's name: [(name, rect, tip)] — what the title is, *Studying its cards first*, its cards in
        Anki."""
        f, x, y, out = rows.fz(), g["x"], g["line"], []
        h, end = round(20 * f), g["x"] + g["room"]
        w = min(round(rows.TEXT.metrics("row-sub", dpr=self.dpr).horizontalAdvance(self.title_line(row))) + 2, g["room"])
        pct, _tone = view_rows.shown(row, self.delegate.score)
        out.append(("pct", QRect(x, round(y - h / 2), w, h),
                    self.delegate._fin_pct_tip(row) if pct is not None else self.tile_tip(row)))
        x += w + round(14 * f)
        if row.studying and x + self.delegate._studying_w() <= end:
            out.append(("studying", QRect(x, round(y - h / 2), self.delegate._studying_w(), h), strings.ROWS_STUDYING_TIP))
            x += self.delegate._studying_w() + round(14 * f)
        if self.has_status(row):
            size = rows.pill_size(row.status)
            if x + size.width() <= end:
                out.append(("status", QRect(x, round(y - size.height() / 2), size.width(), size.height()),
                            rows.status_tip(row.status)))
        return out

    def _paint_panel(self, p, panel, clip):
        r, i = self.panel_rect(panel.key), self._row_of_key(panel.key)
        if r is None or i is None or not clip.intersects(r.adjusted(0, -self.step, 0, 0)):
            return
        row, k, d, f = self.model().entries[i][1], panel.k, self.dpr, rows.fz()
        g = self.panel_parts(row, r)
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        radius, art = theme.RADII["cover-tile"], self.art.of(row)
        under = art is None or art[1:] != (True, 1.0)       # (nothing is painted under the art: a quarter of a frame)
        p.setClipRect(r if under else QRect(r.left(), r.top(), g["cover"].width() + 1, r.height()))
        p.setPen(Qt.PenStyle.NoPen)                 # cut into the stone too, its lower edge lit
        p.setBrush(rows.c("case-lip"))
        p.save()
        p.setClipRect(r.adjusted(0, max(0, r.height() - radius - 2), 0, 0), Qt.ClipOperation.IntersectClip)
        p.drawRoundedRect(QRectF(r), radius, radius)
        p.restore()
        p.setBrush(rows.c("case-night"))            # (its art's blacks are this colour: it has no edge)
        p.drawRoundedRect(QRectF(r).adjusted(0, 0, 0, -1.3), radius, radius)
        for x, y, a in ((0, 9 * f, .9), (4 * f, 0, .5)):
            dark = QLinearGradient(r.left(), r.top(), r.left() + x, r.top() + y)
            dark.setColorAt(0, rows.faded("shadow", a))
            dark.setColorAt(1, rows.faded("shadow", 0))
            p.fillRect(QRectF(r.left(), r.top(), x or r.width(), y or r.height()), dark)
        p.setClipRect(r)
        self._paint_art(p, art, r, k, d)
        p.setOpacity(max(0.0, (k - .3) / .7))
        title = rows.heard_title(row)
        room = g["room"]
        rows.TEXT.draw(p, g["x"], g["title"], title, "hero-title", room, rows.c("ink"), dpr=d)
        for name, at, _tip in self.line_parts(row, g):
            if name == "pct":
                rows.TEXT.draw(p, at.left(), g["line"], self.title_line(row), "row-sub", at.width(), rows.c("ink-dim"), dpr=d)
            elif name == "studying":
                self.delegate._paint_studying(p, at.left(), g["line"], d)
            else:
                rows.paint_pill(p, row.status, at, d, audio=row.media_word == "audio")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c("raised"))
        p.drawRoundedRect(QRectF(g["back"]), 7, 7)
        rows.TEXT.draw(p, g["back"].left(), g["back"].center().y() + .5, strings.FIN_PUT_BACK, "button-sm", g["back"].width(),
                       rows.c("ink"), weight=550, align="centre", dpr=d)
        if self.marked and self.marked_part(row.episodes):
            self.delegate._paint_marked(p, g["more"])
        else:
            rows.icon(p, "more", QRectF(g["more"]).adjusted(7, 7, -7, -7), rows.c("ink"))
        p.setOpacity(1.0)
        eps, sheet = g["eps"], stones.get(d, style.current()[1])
        end = eps[0][1].x() + (eps[-1][1].x() - eps[0][1].x()) * k      # the stones run out along their line
        p.setPen(QPen(style.qcolor(theme.ROW_COLOURS["string"]), 1.5))
        p.drawLine(QPointF(eps[0][1].x(), g["y"]), QPointF(end, g["y"]))
        every = max(1, math.ceil(26 * f / max(1.0, eps[1][1].x() - eps[0][1].x()))) if len(eps) > 1 else 1
        for n, (ep, at, _r) in enumerate(eps):
            here = QPointF(min(at.x(), end), at.y())
            if sheet is not None:
                sheet.draw(p, here, ("stone", "cut", "sapphire", (g["first"] + n) % 8, "watched"))
                if ep.prestudied:
                    sheet.draw(p, here + QPointF(7 * f, -8 * f), ("pre", "spark"))
            if k == 1.0 and (n % every == 0 or ep.id == self.picked_ep):
                rows.TEXT.draw(p, at.x() - 20, at.y() + 24 * f, str(g["first"] + n + 1), "row-sub", 40,
                               rows.c("ink" if ep.id == self.picked_ep else "ink-dim"), align="centre", dpr=d)
            if k == 1.0 and ep.id == self.picked_ep:
                p.setPen(QPen(rows.c("ring"), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(at, 14 * f, 14 * f)
                rows.TEXT.draw(p, g["x"], g["said"], self.ep_tip(ep), "row-title", room, rows.c("ink"), dpr=d)
        p.setClipping(False)
        big = self.large.get(row.cover) if row.cover is not None else None
        pix = big or (self.tiles.get(row.cover) if row.cover is not None else None) or self._drawn.get(row.cover_title)
        if big is None and row.cover is not None and self.large.coming(row.cover):
            self.large.ask([row.cover], now=True)
        if pix is not None:                         # its cover on its way from the wall
            p.drawPixmap(self._flying(panel, r), pix, QRectF(pix.rect()))
        p.restore()

    def _flying(self, panel, r):
        """Where an open title's cover is, between its place in the wall and its panel's left."""
        tile, d = self.place_rect(self._place_of(panel.key)), self.dpr
        to = (r.left(), r.top(), round(self.large.size[0] / d), round(self.large.size[1] / d))
        return QRectF(*(a + (b - a) * panel.k for a, b in zip(tile.getRect(), to)))

    def _paint_art(self, p, art, r, k, d):
        """Its wide art, copied pixel for pixel; drawn larger or smaller only until the one for a new size is made."""
        if art is None:
            return
        pix, as_large, light = art
        left = self.large.size[0]
        to = QRect(round(r.left() * d) + left, round(r.top() * d), round(r.width() * d) - left, self.large.size[1])
        p.save()
        if k < 1.0:
            p.setClipRect(r.adjusted(0, 0, 0, -2))  # (the panel's own lower edge, until the art's is there)
        p.setWorldTransform(QTransform.fromScale(1 / d, 1 / d))
        p.setOpacity(light)
        if as_large:
            p.drawPixmap(to.topLeft(), pix)
        else:
            p.drawPixmap(to, pix)
        p.restore()

    # --- opening and closing ------------------------------------------------------------------------------------------ #
    def _moving(self):
        return self._anim is not None and self._anim.alive

    def toggle(self, index):
        entry = self.model().entries[index.row()]
        if entry[0] == rows.FINISHED:
            self.open_title(None if self.model().open_key == entry[1].key else entry[1].key)

    def open_title(self, key):
        """`key`'s title opens in place, the open one closes (None: that alone), both on one clock; asked again half-way
        it goes on from where it stands. What was pressed stays under the hand, its panel whole in the window."""
        model, bar = self.model(), self.verticalScrollBar()
        held = key if key is not None else model.open_key
        if held is None or self._place_of(held) is None:
            return
        if self._moving():
            self._anim.stop()
        model.open_key, self.picked_ep, self.ep_first = key, None, 0
        self.art.open(self._row_named(key))
        if key is not None and all(x.key != key for x in self.panels):
            self.panels.append(_Panel(key))
        line, was = self._place_of(held) // self.cols, self.place_rect(self._place_of(held)).top()
        for x in self.panels:
            x.start, x.to = x.k, 1.0 if x.key == key else 0.0
            x.k = x.to
        top = self._y(line)
        room = self.viewport().height()
        end = max(0, self._y((self.places() - 1) // self.cols + 1) - room)
        go = top - was
        if key is not None:
            go = min(max(go, top + self.step + self.ph - room), top)
        go, start = max(0, min(end, go)), bar.value()
        for x in self.panels:
            x.k = x.start

        def frame(v):
            was, self._parting = self._stood(), True
            try:
                for x in self.panels:
                    x.k = x.start + (x.to - x.start) * v
                self.updateGeometries()
                bar.setValue(round((start + (go - start) * v) / self.q) * self.q)
            finally:
                self._parting = False
            moves, painted = self._slid(was)
            for rect, dy in moves:
                self.viewport().scroll(0, dy, rect)
            self.viewport().update(painted)

        def done():
            changed = QRegion()
            for x in self.panels:                   # (a closed one's cover lies in the wall again)
                changed += self.place_rect(self._place_of(x.key)) if not x.to else self.panel_rect(x.key)
            self.panels = [x for x in self.panels if x.to]
            self._anim = None
            self.art.stands()
            self.updateGeometries()
            self.viewport().update(changed)
        self._anim = motion.clock().animate(theme.MOTION["title-open"], frame, on_done=done, owner=self)
        self.opened.emit(key)

    def _stood(self):
        """Where an opening's pieces are, before a frame moves them: (the lines that are open, how far down each band of
        covers between them lies, where each band but the last ends, each panel's place and its cover's)."""
        bar = self.verticalScrollBar().value()
        lines = sorted({self._place_of(x.key) // self.cols for x in self.panels if self._place_of(x.key) is not None})
        ends = [self._y(n + 1) - bar for n in lines]
        down = [-bar] + [y - self.head - (n + 1) * self.step for n, y in zip(lines, ends)]
        rects = {x.key: self.panel_rect(x.key) for x in self.panels}
        return lines, down, ends, {x.key: (rects[x.key], self._flying(x, rects[x.key]).toAlignedRect())
                                   for x in self.panels if rects[x.key] is not None}

    def _slid(self, was):
        """From where the pieces stood (`_stood`) to where they stand now -> ([(rect, dy): what it holds moves down by dy],
        the region to paint). A band of covers, its open title at its foot, moves as it is; painted again are the title's
        cover on its way, its words in their light, its panel's foot, and what wasn't on screen."""
        now, view = self._stood(), self.viewport().rect()
        if was[0] != now[0] or self.usher.arriving:
            return [], QRegion(view)
        w, h, moves, order, painted = view.width(), view.height(), [], [], QRegion()
        tops, was_ends, ends = (lambda e: [0] + e), was[2] + [h], now[2] + [h]
        for n, (a, b, to_a, to_b, x, y) in enumerate(zip(tops(was[2]), was_ends, tops(now[2]), ends, was[1], now[1])):
            dy = y - x
            # what stays of it, on screen before and after
            a, b = max(a, to_a - dy, 0, -dy), min(b, to_b - dy, h, h - dy) if n < len(was[2]) else min(h, h - dy)
            bare = QRegion(QRect(0, max(0, to_a), w, max(0, min(h, to_b) - max(0, to_a))))
            if b > a:
                bare -= QRegion(QRect(0, a + dy, w, b - a))
                if dy:
                    moves.append((n, QRect(0, min(a, a + dy), w, b - a + abs(dy)), dy))
            painted += bare
        for n, rect, dy in moves:                   # a band never lands on one still to be moved
            above = next((i for i, m in enumerate(order) if m[0] == n - 1), None)
            if above is not None and ends[n - 1] > was_ends[n - 1]:
                order.insert(above, (n, rect, dy))
            else:
                order.append((n, rect, dy))
        for key, (r, cover) in now[3].items():
            line = self._place_of(key) // self.cols
            n = now[0].index(line)
            dy, end, (old, flew) = now[1][n] - was[1][n], now[2][n], was[3][key]
            painted += self.place_rect(self._place_of(key))
            painted += cover.adjusted(-1, -1, 1, 1)
            painted += flew.adjusted(-1, -1, 1, 1).translated(0, dy)
            over = flew.adjusted(-1, -1, 1, 1) & QRect(0, was[2][n], w, h)       # (what hung over the line below)
            if not over.isEmpty():
                painted += over.translated(0, now[1][n + 1] - was[1][n + 1])
            foot = min(old.bottom() + dy, r.bottom()) - theme.RADII["cover-tile"] - 3
            if foot < r.top() + 2 * theme.RADII["cover-tile"] or sum(x // self.cols == line for x in
                                                                     map(self._place_of, now[3])) > 1:
                foot = r.top()                      # (hardly open; or two of one line, one over the other)
            painted += QRect(0, foot, w, max(0, end - foot))
            painted += self._words(key, r)
        return [(rect, dy) for _n, rect, dy in order], painted & view

    def _words(self, key, r):
        """All of an open title's panel that its words, stones and buttons stand in (`panel_parts`)."""
        f, h, left = rows.fz(), self.large.size[1] / self.dpr, round(self.large.size[0] / self.dpr)
        clear = title_art.clear_part(r.width(), round(h), f, title_art.is_video(self._row_named(key).cover))
        top = r.top() + round(max(0, (h - 178 * f) / 2))
        return QRect(left, min(r.top() + round(10 * f), top), r.width() - clear - left + 2, round(178 * f) + top - r.top()) & r

    def forget_open(self):
        """Another library's titles are coming, whose keys can be the same ones: nothing stands open, nor its figures."""
        if self._moving():
            self._anim.stop()
        self.model().open_key, self.picked_ep, self.ep_first = None, None, 0
        self.panels, self._anim, self.figures = [], None, {}
        self.art.clear()
        self.updateGeometries()
        self.viewport().update()

    def pick_ep(self, ep):
        self.picked_ep = None if self.picked_ep == ep.id else ep.id
        self.viewport().update(self.panel_rect(self.model().open_key) or QRect())

    def mark_ids(self, *args, **kw):
        """(A press's mark: on its cover at once, and on the open title's ⋯.)"""
        shown = super().mark_ids(*args, **kw)
        if self.panels:
            self.viewport().update(self.panel_rect(self.panels[-1].key) or QRect())
        return shown

    def _act(self, idx, part):
        if part[0] == "fin-ep":
            self.pick_ep(part[3])
        elif part[0] != "panel":
            super()._act(idx, part)

    # --- the hand and the keyboard ------------------------------------------------------------------------------------ #
    def part_at(self, pos):
        n = self._place_at(pos)
        if n is not None and n == len(self.order) and not self.indexAt(pos).isValid():
            return QModelIndex(), ("add", self.place_rect(n), strings.FIN_IMPORT_TIP, None)
        return super().part_at(pos)

    def _on_add(self, event):
        part = self.part_at(event.pos())[1] if event.button() == Qt.MouseButton.LeftButton else None
        return part is not None and part[0] == "add"

    def mousePressEvent(self, event):
        self._adding = self._on_add(event)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        adding, self._adding = self._adding and self._on_add(event), False
        super().mouseReleaseEvent(event)
        if adding:
            self.add_requested.emit()

    def _focus_key(self):
        row = self._focus_row()
        return None if row is None else getattr(self.model().entries[row][1], "key", None)

    def _retouch(self):
        entries = self.model().entries
        want = {entries[r][1].key for r in (self._hover, self._focus_row())
                if r is not None and r < len(entries) and entries[r][0] == rows.FINISHED}
        for key, to in [(k, 1.0) for k in want - self._glowing] + [(k, 0.0) for k in self._glowing - want]:
            motion.clock().animate(theme.MOTION["hover"], lambda v, key=key, a=self.glow.get(key, 0.0), to=to:
                                   self._glow_to(key, a + (to - a) * v, to), kind="fade", owner=self)
        self._glowing = want
        under = next((entries[r][1] for r in (self._hover, self._focus_row()) if r is not None and r < len(entries)
                      and entries[r][0] == rows.FINISHED), None)
        self.art.near(under)

    def _glow_to(self, key, value, to):
        if (key in self._glowing) != bool(to):
            return                                  # (the hand came back, or left, meanwhile: the newer one has it)
        self.glow[key] = value
        if not value:
            self.glow.pop(key)
        self._repaint_key(key)

    def keyPressEvent(self, event):
        idx, key = self.currentIndex(), event.key()
        entry = self.model().entries[idx.row()] if idx.isValid() else None
        if entry is not None and entry[0] == rows.FINISHED and \
                not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            # Enter opens a title, Enter on the open one its ⋯ (every option, without the menu key); Space opens, closes
            if key == Qt.Key.Key_Space or \
                    key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.model().open_key != entry[1].key:
                self._show_focus(True)
                self.toggle(idx)
                event.accept()
                return
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and self.model().open_key == entry[1].key:
                eps, step = entry[1].episodes, 1 if key == Qt.Key.Key_Right else -1
                at = next((n for n, e in enumerate(eps) if e.id == self.picked_ep), None)
                to = (0 if step > 0 else len(eps) - 1) if at is None else min(max(0, at + step), len(eps) - 1)
                if to != at:
                    self.pick_ep(eps[to])
                event.accept()
                return
        super().keyPressEvent(event)
