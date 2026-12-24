"""The Stats tab's board (STATS-ADAPT round 2, 2026-12-17; TheForge tracks/window/work/stats-adapt/DESIGN2.md § 1): six
tiles, each a section's one figure and one small picture — How far (the whole width), the milestone with the record's
two newest, then Titles · Hours · Words & cards · Piyo — and the rail a press folds them into: one cut with ribs, each
section's name and figure, the vein under the open one, ‹ and ✕ back to the board. The page (`stats_page.StatsPage`)
opens the section's slab under the rail; Esc and Back close it through the window's router (`register_overlay`),
never the window. Every word is a label or a tooltip; the painted parts paint shapes only, in the theme's colours by
name. No motion of its own: the swap is instant (the design's 260 ms fade is phase 2's, with its sweep entry); the
milestone's glow is `stats_road.Glow`'s. Round 3 (DESIGN3.md): How far leads with the words known and the hours immersed,
the milestone tile is the road (`stats_road.NextRoad`), Hours shows the newest finished covers."""
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import (QAbstractButton, QBoxLayout, QGridLayout, QHBoxLayout, QPushButton, QSizePolicy,
                             QVBoxLayout, QWidget)

from app import scrub, theme
from app.qt import rows, strings, style, tooltip
from app.qt import settings_controls as sc
from app.qt.stats_parts import CutLine, Face, Gem, label, n, plural, px, set_text, show, size

# The board's row of small tiles, left to right (Sonic, 2026-12-18): the one place its order lives — the board's grid,
# its Tab order and the rail (`stats_page.SECTIONS`) all follow it. A key this build has no tile for is skipped.
ROW = ("jlpt", "media", "words", "hours", "piyo")
JLPT_BAR = 0.9                  # the tile's headline: the lowest level you know less than this share of (SPEC § 9 Q1)


class Tile(QAbstractButton):
    """A tile (DESIGN2 § 1.1): a slab (`slab`, or the tint) a press opens; on hover its 1 px ring goes `line-hi` →
    `accent`, no lift, no shadow, no icon; Tab reaches it, Enter or Space opens it; its accessible name is its name and
    figure. Its content is laid in `box`."""

    def __init__(self, key, tint=False, parent=None):
        super().__init__(parent)
        self.key = key
        self.tint = tint
        self.figure = ""
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.box = QVBoxLayout(self)
        self.box.setSpacing(px(6))
        self.set_figure("")

    def restyle(self, pad=(18, 22)):
        self.box.setContentsMargins(px(pad[1]), px(pad[0]), px(pad[1]), px(pad[0]))

    def set_figure(self, figure):
        """Its figure as the tooltip and the accessible name say it."""
        self.figure = figure
        name = strings.STATS_TILES[self.key]
        tip = strings.STATS_TILE_TIP.format(name=name, figure=figure) if figure else \
            strings.STATS_TILE_TIP_BARE.format(name=name)
        if self.toolTip() != tip:
            self.setToolTip(tip)
        words = f"{name}: {figure}" if figure else name
        if self.accessibleName() != words:
            self.setAccessibleName(words)

    def sizeHint(self):
        hint = self.box.sizeHint()
        return hint.expandedTo(QSize(0, getattr(self, "floor", 0)))

    def minimumSizeHint(self):
        return self.box.minimumSize().expandedTo(QSize(0, getattr(self, "floor", 0)))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def enterEvent(self, event):
        from app.qt.sort_screen import Mark
        for bird in self.findChildren(Mark):              # round 5: the pointer coming in wakes its bird for two beats
            if bird.isVisible() and hasattr(bird, "beat"):
                bird.beat()
        super().enterEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        corner = getattr(self, "corner", None)            # round 5 B: Piyo's chick, 16 px in from the top right
        if corner is not None:
            corner.move(self.width() - corner.width() - px(16), px(16))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = theme.RADII["r"]
        p.setBrush(rows.c("settings-slab-tint" if self.tint else "slab"))
        hot = self.underMouse() or self.hasFocus()
        rest = rows.c("line-hi")
        if getattr(self, "glow_ring", False):             # the milestone's tile: the theme's glow ring at rest
            from app.qt.stats_road import _glow
            rest = _glow()[0]
        p.setPen(QPen(rows.c("accent") if hot else rest, 2 if self.hasFocus() else 1))
        p.drawRoundedRect(r, radius, radius)
        p.end()


class MiniBars(QWidget):
    """A small tile's bars: each value's share of the tallest, in the accent on its wash (Hours: twelve months; Titles'
    are its covers, `TitleCovers`)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.setFixedHeight(size("stats-tile-pic"))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, values):
        values = [max(0.0, float(v or 0)) for v in values]
        if values != self.values:
            self.values = values
            self.update()

    def paintEvent(self, _event):
        if not self.values:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        top = max(self.values) or 1.0
        count = len(self.values)
        gap = px(4)
        w = max(2.0, (self.width() - gap * (count - 1)) / count)
        for i, v in enumerate(self.values):
            h = max(2.0, self.height() * v / top)
            x = i * (w + gap)
            p.setBrush(rows.c("accent-wash"))
            p.drawRoundedRect(QRectF(x, 0, w, self.height()), 2, 2)
            p.setBrush(rows.c("accent"))
            p.drawRoundedRect(QRectF(x, self.height() - h, w, h), 2, 2)
        p.end()


class LevelBars(QWidget):
    """The JLPT tile's picture and its section's level switch (YARDSTICK, look.html § A; STATS-BUILD, Sonic's 4A): one
    bar a level, N5 → N1, a name at its left — three tones in one channel, the words you know (the accent), the words
    of that level coming up in your library (`jlpt-coming`, the mid tone) and the empty channel for the rest, a small
    gap between parts; the section's bars end in their figure (*83 % · 506 of 611*: the share `jlpt_headline` reads,
    over the words Surasura can count). The chips under them carry the same swatches: the legend. `lit` is the level
    the headline or the section is about. **The one painter of the bars** (`paint_bar`: the tile's and the section's;
    STATS-FACET's look drops in there). Each bar's numbers in the bubble on a rest (`event`: never a tooltip set per
    move). `picked(level)` on a press: the section's switch, and the tile's way straight to that level (STATS-SMALL; a
    press beside the bars is the tile's own). `pressable`: the section's form, taller and with its figures. The name
    under the pointer is lit: only its row is painted again."""

    picked = pyqtSignal(str)

    def __init__(self, parent=None, pressable=False):
        super().__init__(parent)
        self.levels = []
        self.lit = None
        self.hover = None                                 # the level under the pointer, and the one pressed on
        self.held = None
        self.pressable = pressable
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restyle()

    def restyle(self):
        self.setFixedHeight(px(5 * (26 if self.pressable else 16)))       # five rows: a name and its bar each
        self.update()

    def set_levels(self, levels, lit=None):
        levels = [tuple(level) for level in levels]
        if (levels, lit) != (self.levels, self.lit):
            self.levels, self.lit = levels, lit
            self.update()

    def _figures_w(self):
        """The section's figure column at the bars' right (*83 %* right-aligned in its own column, then *506 of
        611*): none on the tile."""
        return px(150) if self.pressable else 0

    def _rows(self):
        count = len(self.levels) or 1
        step = self.height() / count
        name_w = px(30)
        bar_w = max(1.0, self.width() - name_w - self._figures_w())
        high = min(step * 0.56, px(14)) if self.pressable else step * 0.56
        return [(level, QRectF(name_w, i * step + (step - high) / 2, bar_w, high),
                 QRectF(0, i * step, self.width(), step)) for i, level in enumerate(self.levels)]

    def level_at(self, pos):
        for level, _bar, row in self._rows():
            if row.contains(QPointF(pos)):
                return level
        return None

    @staticmethod
    def figures(level):
        """(share 0–1, known, countable) — the words Surasura can't count (`apart`) left out, as the headline's."""
        countable = (level[1] or 0) - (level[6] if len(level) > 6 else 0) or 0
        return (level[2] / countable if countable else 1.0), level[2], countable

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:
            for level, _bar, row in self._rows():
                if row.contains(QPointF(e.pos())):
                    tips = getattr(self.window(), "tooltips", None)
                    if tips is not None:
                        tip = strings.JLPT_BAR_TIP if self.pressable else strings.JLPT_BAR_TILE_TIP
                        tips.request(self, row.toRect(), tip.format(
                            level=level[0], known=n(level[2]), total=n(self.figures(level)[2]), waiting=n(level[3])))
                    return True
            e.ignore()                                    # no level there: the tile's own tip
            return False
        return super().event(e)

    def mouseMoveEvent(self, event):
        tips = getattr(self.window(), "tooltips", None)
        if tips is not None:
            tips.hide_part_unless(self, event.position().toPoint())
        self._hovered(self.level_at(event.position()))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hovered(None)
        super().leaveEvent(event)

    def _hovered(self, level):
        name = level[0] if level is not None else None
        if name != self.hover:
            was, self.hover = self.hover, name
            for of, _bar, row in self._rows():
                if of[0] in (was, name):
                    self.update(row.toAlignedRect())

    def mousePressEvent(self, event):
        level = self.level_at(event.position()) if event.button() == Qt.MouseButton.LeftButton else None
        self.held = level[0] if level is not None else None
        if level is None:
            event.ignore()                                # no bars yet, or another button: the tile's press

    def mouseReleaseEvent(self, event):
        held, self.held = self.held, None
        if held is None:
            event.ignore()                                # its press was the tile's: so is its end
            return
        level = self.level_at(event.position())
        if level is not None and level[0] == held:        # let go on the level it was pressed on, as a button
            self.picked.emit(held)

    def paintEvent(self, event):
        if not self.levels:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        exposed = QRectF(event.rect())
        for level, bar, row in self._rows():
            if not row.intersects(exposed):
                continue
            name = level[0]
            lit = name == self.lit
            p.setPen(rows.c("ink" if lit or name == self.hover else "ink-dim"))
            p.drawText(QRectF(0, row.y(), bar.x() - px(4), row.height()),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), name)
            share, known, countable = self.figures(level)
            paint_bar(p, bar, known, level[3], countable, dim=not lit and self.lit is not None)
            if self.pressable:
                pct, of = strings.JLPT_BAR_FIGURE
                fig_x = bar.right() + px(10)
                pct_w = px(42)
                p.setPen(rows.c("ink" if lit else "jlpt-known-ink"))
                font = p.font()
                bold = QFont(font)
                bold.setWeight(QFont.Weight.DemiBold)
                p.setFont(bold)
                p.drawText(QRectF(fig_x, row.y(), pct_w, row.height()),
                           int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                           scrub.shown(pct.format(pct=int(share * 100))))
                p.setFont(font)
                p.setPen(rows.c("ink-dim"))
                p.drawText(QRectF(fig_x + pct_w + px(10), row.y(), self.width() - fig_x - pct_w - px(10),
                                  row.height()), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                           scrub.shown(of.format(known=n(known), of=n(countable))))
        p.end()


def paint_bar(p, bar, known, coming, total, dim=False):
    """One JLPT bar in `bar` (4A): the empty channel (`cut`), then from its left the known part (the accent) and the
    coming-up part (`jlpt-coming`), a small gap between parts; `dim` a level other than the lit one (its parts a little
    quieter). Filled rects only — no gradient, no effect — so a later look (STATS-FACET) changes this one place."""
    if bar.width() <= 0 or bar.height() <= 0:            # squeezed to nothing (a narrow channel): nothing to paint
        return
    total = total or 1
    radius = min(bar.height() / 2, px(4))
    gap = px(2)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(rows.c("cut"))
    p.drawRoundedRect(bar, radius, radius)
    if dim:
        p.setOpacity(0.72)
    k = bar.width() * min(1.0, max(0, known) / total)
    w = bar.width() * min(1.0 - k / bar.width(), max(0, coming) / total)
    if k > 0:
        p.setBrush(rows.c("accent"))
        p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(k, radius * 2), bar.height()), radius, radius)
    if w > gap:
        p.setBrush(rows.c("jlpt-coming"))
        left = bar.x() + k + (gap if k > 0 else 0)
        p.drawRect(QRectF(left, bar.y(), max(0.0, min(w - (gap if k > 0 else 0), bar.right() - left)), bar.height()))
    p.restore()


def jlpt_headline(levels):
    """The tile's level (look.html § A, call 2): the lowest level you know less than `JLPT_BAR` of — counted over the
    words Surasura can count (`apart` left out) — and its share; the last level when none is under it. None: no
    levels."""
    if not levels:
        return None
    for level in levels:
        countable = (level[1] or 0) - (level[6] or 0)
        share = (level[2] / countable) if countable else 1.0
        if share < JLPT_BAR:
            return level, share
    last = levels[-1]
    countable = (last[1] or 0) - (last[6] or 0)
    return last, (last[2] / countable) if countable else 1.0


class TitleCovers(QWidget):
    """Titles' tile (TITLES-COVERS, Sonic's look-titles-2, 2026-12-18): each Current title's cover IS its bar — one
    portrait height, the part up to the title's known % (0–100) at full strength, the part above it the same cover
    faded (`theme.STATS_COVER_FADE`), a quiet edge where the two meet (none at 0 or 100 %); no numbers. Up to six, side
    by side, trimmed narrower when the tile is. The picture is the one already on this computer (`covers.decoded`,
    never asked online, as `stats_road.CoverStrip`), else the app's generated cover, faded the same way. The pointer on
    a cover rings it and says *<title> · 84 % you know*; a press on it opens that title (`opened(key)`); a press or a
    pause anywhere else is the tile's."""

    opened = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []                                    # [(key, title, cover record, known %, tip)], highest first
        self.shown = 0
        self.hover = None
        self._faded = {}                                  # a picture's cacheKey → its faded copy (the shown covers')
        self.setAccessibleName(strings.STATS_TILES["media"])
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.restyle()

    def restyle(self):
        self.margin = px(3)                               # room for the hover ring round the first cover and the edges
        self.setFixedHeight(size("stats-title-cover-h") + 2 * self.margin)
        self.update()

    def show_titles(self, rows):
        rows = [tuple(r) for r in rows]
        if rows == self.rows:
            return
        self.rows = rows
        self.shown = len(rows)
        self._faded.clear()
        self.setAccessibleDescription("; ".join(r[4] for r in rows))
        self._moved()

    def _moved(self):
        """The covers changed or moved under a resting pointer: no ring, and no bubble naming what was there."""
        self.hover = None
        tips = getattr(self.window(), "tooltips", None)
        if tips is not None:
            tips.hide_part_unless(self, QPoint(-1, -1))
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._moved()

    def tip(self, k):
        return self.rows[k][4]

    # --- where each cover is ------------------------------------------------------------------------------------ #
    def rect_of(self, k):
        gap = size("stats-title-cover-gap")
        w = float(size("stats-title-cover-w"))
        if self.shown and self.width():                   # six trimmed to fit (Sonic's Q2): narrower, never fewer
            w = min(w, (self.width() - 2 * self.margin - gap * (self.shown - 1)) / self.shown)
        w = max(1.0, w)
        return QRectF(self.margin + k * (w + gap), self.margin, w, self.height() - 2 * self.margin)

    def known_rect(self, k):
        """The full-strength part: the title's known % of the cover's height, from its bottom."""
        r = self.rect_of(k)
        h = r.height() * max(0.0, min(100.0, self.rows[k][3])) / 100
        return QRectF(r.left(), r.bottom() - h, r.width(), h)

    def edge(self, k):
        """The y where the known part meets the fade, or None (all known, or none: no meeting)."""
        pct = self.rows[k][3]
        return None if pct <= 0 or pct >= 100 else self.known_rect(k).top()

    def at(self, pos):
        for k in range(self.shown):
            if self.rect_of(k).contains(QPointF(pos)):
                return k
        return None

    # --- the pointer ---------------------------------------------------------------------------------------------- #
    def mouseMoveEvent(self, event):
        k = self.at(event.position())
        if k != self.hover:
            self.hover = k
            self.update()
        tips = getattr(self.window(), "tooltips", None)
        if tips is not None:
            tips.hide_part_unless(self, event.position().toPoint())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self.hover is not None:
            self.hover = None
            self.update()
        super().leaveEvent(event)

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:
            k = self.at(e.pos())
            if k is None:                                 # off the covers: the tile's own tip
                e.ignore()
                return False
            tips = getattr(self.window(), "tooltips", None)
            if tips is not None:
                tips.request(self, self.rect_of(k).toAlignedRect(), self.tip(k))
            return True
        return super().event(e)

    def mousePressEvent(self, event):
        k = self.at(event.position()) if event.button() == Qt.MouseButton.LeftButton else None
        if k is None:
            event.ignore()                                # the tile's press: Titles opened as a whole
            return
        self.opened.emit(self.rows[k][0])

    def mouseReleaseEvent(self, event):
        event.ignore()

    # --- painting ------------------------------------------------------------------------------------------------- #
    def _picture(self, title, ref, r, dpr):
        from app.qt import covers as qcovers
        from app.services.view_rows import CoverRef
        w, h = round(r.width()), round(r.height())
        held = CoverRef(*ref) if ref else None
        pix = qcovers.decoded(held, w, h, dpr, "tile", on_ready=self.update, online=False) if held is not None else None
        return pix if pix is not None else rows.cover(title, w, h, dpr, large=True)

    def _greyed(self, pix):
        """`pix` greyed by the fade's `grey` (its own alpha kept), made once a picture."""
        key = pix.cacheKey()
        hit = self._faded.get(key)
        if hit is not None:
            return hit
        image = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        grey = image.convertToFormat(QImage.Format.Format_Grayscale8)
        out = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.drawImage(0, 0, image)
        p.setOpacity(theme.STATS_COVER_FADE["grey"])
        p.drawImage(0, 0, grey)
        p.setOpacity(1.0)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(0, 0, image)                          # the grey has no alpha: the picture's own corners again
        p.end()
        faded = QPixmap.fromImage(out)
        faded.setDevicePixelRatio(pix.devicePixelRatio())
        if len(self._faded) >= 12:                        # a decode landing replaces a cover's picture: keep it small
            self._faded.clear()
        self._faded[key] = faded
        return faded

    def paintEvent(self, _event):
        if not self.shown:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        dpr = self.devicePixelRatioF()
        fade = theme.STATS_COVER_FADE
        radius = theme.RADII["cover-stack"]
        for k in range(self.shown):
            _key, title, ref, _pct, _tip = self.rows[k]
            r = self.rect_of(k)
            pix = self._picture(title, ref, r, dpr)
            path = QPainterPath()
            path.addRoundedRect(r, radius, radius)
            p.save()
            p.setClipPath(path)
            p.fillRect(r, rows.c("cut"))
            p.setOpacity(fade["strength"])
            p.drawPixmap(r.toRect(), self._greyed(pix))
            p.setOpacity(1.0)
            known = self.known_rect(k)
            if known.height() > 0:
                p.save()
                p.setClipRect(known, Qt.ClipOperation.IntersectClip)
                p.drawPixmap(r.toRect(), pix)
                p.restore()
            edge = self.edge(k)
            if edge is not None:
                p.setPen(QPen(rows.faded("ink", fade["edge"]), 1))
                y = round(edge) + 0.5
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.restore()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(rows.faded("ink", fade["ring"]), 1))
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
            if k == self.hover:
                p.setPen(QPen(rows.c("accent"), 1.5))
                p.drawRoundedRect(r.adjusted(-1.75, -1.75, 1.75, 1.75), radius + 1.5, radius + 1.5)
        p.end()


class WeekCells(QWidget):
    """Piyo's tile: this week's seven days, Monday first — a day's answers as the accent's strength, a day still to
    come only outlined (`stats.calendar`'s last seven)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cells = []
        self.setFixedHeight(size("stats-tile-pic"))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_cells(self, cells):
        cells = [tuple(c) for c in cells]
        if cells != self.cells:
            self.cells = cells
            self.update()

    def paintEvent(self, _event):
        if not self.cells:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        most = max((c[1] for c in self.cells), default=0) or 1
        gap = px(6)
        side = min(self.height() * 0.62, (self.width() - gap * 6) / 7)
        y = (self.height() - side) / 2
        for i, (_day, answers, later) in enumerate(self.cells):
            r = QRectF(i * (side + gap), y, side, side)
            if later:
                p.setPen(QPen(rows.c("line-hi"), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
            elif answers:
                p.setPen(Qt.PenStyle.NoPen)
                colour = rows.c("accent")
                colour = type(colour)(colour)
                colour.setAlphaF(0.3 + 0.7 * answers / most)
                p.setBrush(colour)
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(rows.c("accent-wash"))
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), px(4), px(4))
        p.end()


class Board(QWidget):
    """The six tiles (DESIGN2 § 1.1, round 3's DESIGN3 § 1): How far across — the words known and the hours immersed
    side by side, the chart with the hours behind the line —, the milestone under it (the road, its next stone
    glowing), then the four small tiles in a row — two by two under `stats-reflow` (150 % at 1280). `opened(key)` on a
    press."""

    opened = pyqtSignal(str)
    level_opened = pyqtSignal(str)                        # a level pressed on the JLPT tile

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(strings.STATS_BOARD_NAME)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.tiles = {}
        # A · How far: the words known ┃ the hours immersed, the chart, one quiet line
        a = self.tiles["overview"] = Tile("overview", False, self)
        self.a_head = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.a_head.setSpacing(px(10))
        self.a_question = label(strings.STATS_QUESTIONS["overview"], "settingsquestion", a)
        self.a_head.addWidget(self.a_question, 1)
        figs = QHBoxLayout()
        figs.setSpacing(px(14))
        self.a_count = label("", "settingscount", a)
        self.a_words = label(strings.STATS_KNOWN_WORDS, "statsfig", a)
        self.a_rib = style.separator(a, vertical=True)
        self.a_rib.setFixedHeight(px(28))
        self.a_hours = label("", "settingscount", a)
        self.a_immersed = label(strings.STATS_IMMERSED, "statsfig", a)
        self.a_why = tooltip.AboutMark(strings.HELP_MARK, a)
        self.a_why.set_about(strings.STATS_IMMERSED_HEAD, strings.STATS_IMMERSED_TIP)
        for w, room in ((self.a_count, 0), (self.a_words, 7), (self.a_rib, None), (self.a_hours, 0), (self.a_immersed, 7)):
            if room is None:
                figs.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
                continue
            w.setContentsMargins(0, 0, 0, px(room))
            figs.addWidget(w, 0, Qt.AlignmentFlag.AlignBottom)
        figs.addWidget(self.a_why, 0, Qt.AlignmentFlag.AlignVCenter)
        figs.addStretch(1)
        self.a_figs = QWidget(a)
        self.a_figs.setLayout(figs)
        figs.setContentsMargins(0, 0, 0, 0)
        self.a_head.addWidget(self.a_figs, 0)
        a.box.addLayout(self.a_head)
        from app.qt.stats_page import KnownChart
        self.chart = KnownChart(a)
        self.chart.setMinimumHeight(size("stats-board-chart"))
        self.chart.setFixedHeight(size("stats-board-chart"))
        self.chart.set_perch(True)                        # round 5 (Sonic 12-18): the bird is *you are here* at the line's end
        a.box.addWidget(self.chart)
        self.a_quiet = label("", "statsfig", a)
        a.box.addWidget(self.a_quiet)
        # B · the road: the newest earned, the next three, the very next glowing
        b = self.tiles["achievements"] = Tile("achievements", True, self)
        b.glow_ring = True
        from app.qt.stats_road import NextRoad
        self.road = NextRoad(b, board=True)
        b.box.addWidget(self.road)
        # C–F
        self.small = QGridLayout()
        self.small.setContentsMargins(0, 0, 0, 0)
        self.small_parts = {}
        self.small_units = {}
        for key in ROW:                                   # built in the row's order: Tab walks it as it reads
            t = self.tiles[key] = Tile(key, False, self)
            t.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)   # a row's tiles one height
            name_line = QHBoxLayout()
            name_line.setSpacing(px(8))
            if key == "piyo":                              # round 5 (Sonic 12-18): Piyo's chick in the corner, in place of its gem
                t.corner = Face("piyo", 40, t)
            name_line.addWidget(label(strings.STATS_TILES[key], "statsdim", t))
            name_line.addStretch(1)
            t.box.addLayout(name_line)
            figure = label("", "settingscount", t)
            unit = label(strings.STATS_TILE_UNITS[key] if key != "jlpt" else "", "statsfig", t)
            self.small_units[key] = unit
            figure_line = QHBoxLayout()
            figure_line.setSpacing(px(8))
            unit.setContentsMargins(0, 0, 0, px(7))
            figure_line.addWidget(figure, 0, Qt.AlignmentFlag.AlignBottom)
            figure_line.addWidget(unit, 0, Qt.AlignmentFlag.AlignBottom)
            figure_line.addStretch(1)
            t.box.addLayout(figure_line)
            if key == "words":
                picture = label("", "settingsfigure", t)
                picture.setFixedHeight(size("stats-tile-pic"))
                picture.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            elif key == "piyo":
                picture = WeekCells(t)
            elif key == "jlpt":
                picture = self.c_levels = LevelBars(t)
                picture.picked.connect(self.level_opened)
            elif key == "media":                          # TITLES-COVERS: each cover the bar
                picture = self.c_covers = TitleCovers(t)
            else:
                picture = MiniBars(t)
            t.box.addWidget(picture)
            if key == "hours":                            # round 3: the newest finished titles' covers (Sonic 12-17)
                from app.qt.stats_road import CoverStrip
                self.d_covers = CoverStrip(t, tile=True)
                t.box.addWidget(self.d_covers)
                self.d_covers.setVisible(False)
            # (a title of any length, on these two: never wider than its tile, whole in its hover)
            state = style.styled(CutLine(180, t), "settingsstate") if key in ("media", "hours") else label("", "settingsstate", t)
            t.box.addWidget(state)
            t.box.addStretch(1)
            self.small_parts[key] = (figure, picture, state)
        self.box.addWidget(a)
        self.box.addWidget(b)
        self.box.addLayout(self.small)
        for key, t in self.tiles.items():
            _transparent_children(t)
            t.clicked.connect(lambda _c=False, k=key: self.opened.emit(k))
        self.a_why.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self._row = ROW                                   # the tiles shown (`set_row`)
        self.c_covers.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)   # a cover's press is its title's
        self.c_levels.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)   # a level's is that level
        self.columns = None
        self.setMinimumWidth(1)                           # its tiles follow its width: side by side they held it wide,
        self.restyle()                                    # and a window made narrower cut the last ones off

    def row(self):
        """The small tiles shown, in `ROW`'s order."""
        return list(self._row)

    def set_row(self, keys):
        """The small tiles shown, in `ROW`'s order (`keys`: those to show; JLPT only for Japanese)."""
        row = tuple(key for key in ROW if key in keys)
        if row != self._row:
            self._row = row
            for key in ROW:
                show(self.tiles[key], key in row)
            self.columns = None
            self._lay(self.width() or size("stats-board"))

    def restyle(self):
        gap = px(12)
        self.box.setSpacing(gap)
        self.small.setHorizontalSpacing(gap)
        self.small.setVerticalSpacing(gap)
        pads = {"overview": (14, 22), "achievements": (8, 22)}
        for key, t in self.tiles.items():
            t.restyle(pads.get(key, (14, 18)))
            t.floor = size("stats-tile-h")
        self.c_covers.restyle()
        self.c_levels.restyle()
        # Every tile's content sets its height (an explicit minimum would let the scroll squeeze it under it: the
        # road's words were cut at 150 %, then Titles' line ran over its covers — TITLES-COVERS); these are floors
        self.tiles["overview"].floor = size("stats-tile-hero")
        self.tiles["achievements"].floor = size("stats-strip")
        self.columns = None
        self._lay(self.width() or size("stats-board"))

    def _lay(self, width):
        """The row's tiles shown (`set_row`: JLPT for Japanese only) side by side, or under `stats-reflow`, or where
        their own words need more, in two rows (three over two; two by two without JLPT); How far's two figures under
        its question there too."""
        keys = self._row
        need = sum(self.tiles[key].minimumSizeHint().width() for key in keys) + px(12) * (len(keys) - 1)
        wide = width >= max(size("stats-reflow"), need)
        columns = len(keys) if wide else (len(keys) + 1) // 2
        if columns == self.columns:
            return
        self.columns = columns
        for key in ROW:
            self.small.removeWidget(self.tiles[key])
        for k, key in enumerate(keys):
            self.small.addWidget(self.tiles[key], k // columns, k % columns)
        for c in range(len(ROW)):
            self.small.setColumnStretch(c, 1 if c < columns else 0)
        self.a_head.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        for t in self.tiles.values():                     # a tile's own height follows what it now holds
            t.box.invalidate()
            t.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay(event.size().width())

    # --- the figures ------------------------------------------------------------------------------------------- #
    def show_figures(self, figures, figure_of, keys=None):
        """The tiles of `keys` (every tile: None) from `stats.read`'s figures; `figure_of(key)` is the section's one
        figure (the rail's too)."""
        for key, t in self.tiles.items():
            t.set_figure(figure_of(key))
        for key in keys if keys is not None else self.tiles:
            getattr(self, "_tile_" + key)(figures)
        self._lay(self.width())

    def _tile_overview(self, figures):
        known = figures.get("known") or {}
        hours = figures.get("hours") or {}
        set_text(self.a_count, n(known.get("total") or 0) if known.get("total") else "")
        show(self.a_words, known.get("total"))
        set_text(self.a_hours, strings.STATS_IMMERSED_VALUE.format(h=float(hours.get("total") or 0)) if figures else "")
        show(self.a_rib, known.get("total"))
        self.chart.set_data(known.get("months") or [], figures.get("milestones") or [], hours.get("months") or [])
        show(self.chart, known.get("months"))
        set_text(self.a_quiet, quiet_line(figures))

    def _tile_achievements(self, figures):
        from app.services import achievements
        all_ = achievements.read(figures) if figures else []
        road_show(self.road, figures, all_, board=True)

    def _tile_jlpt(self, figures):
        """Five bars, N5 → N1 (call 2: the original tile, look.html § A); the headline the lowest level known under
        90 %, *n Nx words in your library* under it."""
        levels = figures.get("jlpt") or []
        fig, bars, state = self.small_parts["jlpt"]
        unit = self.small_units["jlpt"]
        head = jlpt_headline(levels)
        bars.set_levels(levels, head[0][0] if head else None)
        set_text(fig, head[0][0] if head else "–")
        set_text(unit, strings.STATS_TILE_UNITS["jlpt"].format(pct=int(head[1] * 100)) if head else "")
        waiting = head[0][3] if head else 0
        swatch = strings.JLPT_SWATCH.format(colour=rows.c("jlpt-coming").name())   # the mid tone's legend (4A)
        set_text(state, strings.JLPT_WAITING_LINE.format(swatch=swatch, n=n(waiting), level=head[0][0]) if waiting else
                 (strings.JLPT_ALL_KNOWN if head and head[1] >= JLPT_BAR else ""))

    def _tile_media(self, figures):
        titles = figures.get("titles") or []
        current = figures.get("current") or {}
        fig, covers, state = self.small_parts["media"]
        set_text(fig, strings.STATS_PCT.format(pct=int(current["pct"])) if current.get("pct") is not None else "–")
        going = sorted((t for t in titles if t.get("status") == "current" and t.get("pct") is not None),
                       key=lambda t: -t["pct"])[:6]
        covers.show_titles([(t.get("key") or "", t["title"], tuple(t.get("cover") or ()) or None, float(t["pct"]),
                             strings.STATS_TITLE_COVER_TIP.format(title=t["title"], pct=int(t["pct"])))
                            for t in going])
        count = sum(1 for t in titles if t.get("status") == "current")
        set_text(state, then_now_line(figures) or (plural(strings.STATS_N_TITLES_GOING, count).format(n=count)
                                                   if count else strings.STATS_TILE_EMPTY))

    def _tile_hours(self, figures):
        from app.services import stats
        from app.qt.stats_road import cover_rows
        hours = figures.get("hours") or {}
        month = figures.get("month")
        fig, bars, state = self.small_parts["hours"]
        set_text(fig, strings.STATS_TILE_HOURS.format(h=stats.mean_lately(hours, month))
                 if month and hours.get("months") else "–")
        covers = cover_rows(figures, 7)
        show(self.d_covers, covers)
        show(bars, not covers)
        if covers:
            self.d_covers.show_covers(covers)
            newest = covers[0]
            set_text(state, strings.STATS_TILE_NEWEST.format(title=newest[1], month=newest[3]) if newest[3]
                     else newest[1])
            return
        twelve = stats.last_months(hours, month) if month else []
        bars.set_values([v for _m, v in twelve])
        best = max(twelve, key=lambda mv: mv[1]) if twelve and any(v for _m, v in twelve) else None
        set_text(state, strings.STATS_TILE_BEST.format(month=stats.month_name(best[0])) if best else
                 strings.STATS_TILE_EMPTY)

    def _tile_words(self, figures):
        made = figures.get("made") or {}
        fig, word, state = self.small_parts["words"]
        set_text(fig, n(made.get("total") or 0) if made.get("total") else "–")
        top = (figures.get("needed") or [None])[0]
        set_text(word, top[0] if top else "")
        set_text(state, plural(strings.STATS_NEEDED_TIMES, top[1]).format(n=n(top[1])) if top else
                 ("" if made.get("total") else strings.STATS_TILE_NO_CARDS))      # (its unit says *cards you made*)

    def _tile_piyo(self, figures):
        from app.services import stats
        p = figures.get("piyo") or {}
        fig, cells, state = self.small_parts["piyo"]
        days = p.get("days_in_a_row") or 0
        working = figures.get("piyo_keeping", True) and stats.piyo_mode(p) in ("full", "light")
        set_text(fig, n(days) if working and days else "–")
        today = figures.get("today")
        if today and working:
            from datetime import date
            cells.set_cells(stats.calendar(p.get("days") or {}, date.fromisoformat(today))[-7:])
        else:
            cells.set_cells([])                           # another language's week, or rounds no longer kept: none
        lately = p.get("lately") or {}
        set_text(state, strings.STATS_TILE_RIGHT.format(right=lately.get("right", 0), of=lately.get("of", 0))
                 if working and lately.get("of") else strings.STATS_TILE_NO_PIYO)


def quiet_line(figures):
    """How far's one quiet line (round 3): W3 and W2, *86 % of every word in your library · ≈ 1.2 M words heard and
    read*; "" before a read."""
    lib = figures.get("library") or {}
    passed = figures.get("passed") or 0
    if not lib.get("counted") and not passed:
        return ""
    share = int(100 * lib["known"] / lib["counted"]) if lib.get("counted") else 0
    return strings.STATS_QUIET_LINE.format(pct=share, v=big_number(passed))


def fresh(figures, all_):
    """The newest earned when it was earned this month (round 5, DESIGN5 § 4: one fact, three places — the greeting,
    the road's *✦ new*, the record's *you did this* — and all three go quiet together), else None. Months, not days:
    an achievement keeps only its month."""
    from app.services import achievements
    newest = achievements.newest(all_, 1)
    month = figures.get("month")
    return newest[0] if newest and month and newest[0].get("month") == month else None


def greeting(figures, all_):
    """The line after *Your 日本語* (round 5, DESIGN5 § 3): *Month 1. It all counts from here.* in the first month,
    *Month 23, and new this month: 200 hours in Finished.* in a month something was earned, else *Month 23, and you
    are still here.*; from month 25, *Year 3*. Counted from the first month a word became known; "" before that."""
    from app.qt.stats_ach import ach_words
    months = (figures.get("known") or {}).get("months") or []
    month = figures.get("month")
    if not months or not month:
        return ""
    (y0, m0), (y1, m1) = (int(v) for v in months[0][0].split("-")[:2]), (int(v) for v in month.split("-")[:2])
    k = max(1, (y1 - y0) * 12 + (m1 - m0) + 1)
    if k == 1:
        return strings.STATS_GREET_NEW
    when = strings.STATS_GREET_MONTH.format(n=k) if k <= 24 else strings.STATS_GREET_YEAR.format(n=(k - 1) // 12 + 1)
    one = fresh(figures, all_)
    if one is not None:
        return strings.STATS_GREET_MILESTONE.format(when=when, name=ach_words(one)[0])
    return strings.STATS_GREET_STEADY.format(when=when)


def ahead_words(figures, all_):
    """The road's next three in words (`achievements.ahead`: one source for the board's road and the opened
    milestone's channels, 6A) -> [(name, line, tip, the `ahead` entry)]."""
    from app.services import achievements, stats
    from app.qt.stats_ach import ach_words
    out = []
    for x in achievements.ahead(figures, all_) if figures else []:
        if x["kind"] == "words":
            name = strings.ACH_ROAD_STEPS["words"].format(n=n(x["need"]))
            line = strings.ACH_NEXT_TOGO.format(togo=n(x["togo"]), when=stats.month_name(x["when"])) if x["when"] \
                else strings.ACH_NEXT_TOGO_NO_PACE.format(togo=n(x["togo"]))
        elif x["kind"] == "goal":
            name = x["title"]
            line = strings.ACH_REACH.format(month=stats.month_name(x["when"])) if x["when"] else strings.ACH_REACH_NOW
        else:
            name = ach_words(x["a"])[0]
            line = strings.ACH_TOGO_ONLY.format(togo=n(max(0, int(x["need"]) - int(x["have"]))))
        tip = strings.ACH_NEXT_STONE_TIP.format(name=name, line=line)
        if x["kind"] == "goal":
            tip += "\n" + strings.ACH_REACH_TIP.format(pct=stats.REACH_PCT)
        out.append((name, line, tip, x))
    return out


def channel_rows(figures, all_):
    """6A (Sonic, 2026-12-19): the opened milestone's channels from the road's next three (`ahead_words`) ->
    [(name, where you are, to go, when, tip, share 0–1, 6+ Months title or None, its cover record or None, key)],
    the nearest first (the largest share), a 6+ Months title last. Its share: its known % of `stats.REACH_PCT`
    (the title's row in the figures' titles), 0 when not known."""
    from app.services import stats
    pcts = {t.get("key"): t.get("pct") for t in (figures or {}).get("titles") or []}
    out = []
    for name, _line, tip, x in ahead_words(figures, all_):
        if x["kind"] == "goal":
            pct = pcts.get(x.get("title_key"))
            where = strings.ACH_CHANNEL_GOAL.format(pct=int(pct)) if pct is not None else strings.ACH_CHANNEL_GOAL_NO_PCT
            share = min(1.0, max(0.0, (pct or 0) / stats.REACH_PCT))
            togo = strings.ACH_CHANNEL_REACH
            when = strings.ACH_CHANNEL_WHEN.format(when=stats.month_name(x["when"])) if x["when"] \
                else strings.ACH_CHANNEL_NOW
            out.append((name, where, togo, when, tip, share, x["title"], tuple(x.get("cover") or ()) or None, "goal"))
            continue
        have, need = x["have"] or 0, x["need"] or 0
        where = strings.ACH_HAVE_OF.format(have=n(int(have)), need=n(int(need)))
        togo = strings.ACH_TOGO_ONLY.format(togo=n(max(0, int(need) - int(have))))
        when = strings.ACH_CHANNEL_WHEN.format(when=stats.month_name(x["when"])) if x.get("when") else ""
        share = min(1.0, max(0.0, float(x["share"] or 0.0)))
        out.append((name, where, togo, when, tip, share, None, None, x["key"]))
    out.sort(key=lambda r: (r[6] is not None, -r[5]))     # vet: ok — three rows at most (`achievements.ahead`)
    return out


def road_show(road, figures, all_, board=False):
    """The road's words from the figures (board and opened milestone): the newest earned, the next three."""
    from app.services import achievements, stats
    from app.qt.stats_ach import ach_words, count_words
    earned, more = achievements.road_earned(all_)
    stones = []
    for k, a in enumerate(earned):
        name = ach_words(a)[0]
        tip = strings.ACH_ROAD_EARNED_TIP.format(name=name, month=stats.month_name(a["month"]) if a["month"]
                                                 else strings.ACH_EARLIER)
        stones.append((tip, a["group"] == "piyo", 21 + k))
    told = ahead_words(figures, all_)
    share = (told[0][3]["share"] or 0.0) if told else 0.0
    ahead = [(name, line, tip, x["kind"], tuple(x.get("cover") or ()) or None) for name, line, tip, x in told]
    count = count_words(all_, road=True) if board else ""
    newest = achievements.newest(all_, 1)
    new = strings.ACH_NEW if newest and fresh(figures, all_) is not None else strings.ACH_LATEST
    latest = new.format(name=ach_words(newest[0])[0]) if board and newest else \
        (strings.ACH_FIRST_NEXT if board and figures and not newest else "")
    road.show_road(stones, more, strings.ACH_ROAD_MORE_TIP.format(n=more), ahead, share, count, latest)


def _transparent_children(tile):
    for child in tile.findChildren(QWidget):
        child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)


def big_number(v):
    """W2's words heard and read: 1.2 M, 840 K, else the count."""
    if v >= 1_000_000:
        return strings.STATS_MILLIONS.format(v=v / 1_000_000)
    if v >= 10_000:
        return strings.STATS_THOUSANDS.format(v=v / 1_000)
    return n(v)


def overview_cells(figures):
    """How far's readout (round 2): W3 first — your words' share of every word in your library —, W2 — the words
    heard and read —, the hours watched."""
    lib = figures.get("library") or {}
    hours = figures.get("hours") or {}
    share = 100 * lib["known"] / lib["counted"] if lib.get("counted") else None
    passed = figures.get("passed") or 0
    return [(strings.STATS_PCT.format(pct=int(share)) if share is not None else "–", strings.STATS_LIBRARY_PCT,
             strings.STATS_LIBRARY_TIP),
            (strings.STATS_PASSED_VALUE.format(v=big_number(passed)) if passed else "–", strings.STATS_PASSED,
             strings.STATS_PASSED_TIP),
            (strings.STATS_HOURS_VALUE.format(h=float(hours.get("total") or 0)) if hours.get("total") else "–",
             strings.STATS_WATCHED)]


def then_now_line(figures):
    """Titles' tile line (W1): the Current title that grew most, *こたつ日和: 71 → 93 %*; "" with none."""
    then = figures.get("then_now") or {}
    best = None
    for t in figures.get("titles") or ():
        tn = then.get(t.get("key"))
        if tn and (best is None or tn[1] - tn[0] > best[1][1] - best[1][0]):
            best = (t, tn)
    if best is None:
        return ""
    return strings.STATS_THEN_NOW_TILE.format(title=best[0]["title"], then=int(best[1][0]), now=int(best[1][1]))


class Rail(QWidget):
    """The board folded (DESIGN2 § 1.2): one cut with ribs — ‹, each section's name and figure, ✕ — the vein under
    the open one. An overlay of the window's router: Esc and Back close it (`closed`), as ‹ and ✕ do; the page then
    shows the board again. Its words are fitted to its width (`_fit`: measured, never a fixed width): names and figures
    when all of them fit, else the names, else the longest names end in …; the hover always says both."""

    PAD = 8                     # each side of an entry's words, at least (style.py's `statsrail`)

    picked = pyqtSignal(str)
    closed = pyqtSignal()

    def __init__(self, keys, parent=None):
        super().__init__(parent)
        self.setAccessibleName(strings.STATS_RAIL_NAME)
        self.line = QHBoxLayout(self)
        self.line.setSpacing(0)
        self.back = self._button(strings.STATS_RAIL_BACK, strings.STATS_RAIL_BACK_TIP)
        self.back.clicked.connect(lambda _c=False: self.close())
        self.line.addWidget(self.back)
        self.entries = {}
        for key in keys:
            b = self._button(strings.STATS_TILES[key], strings.STATS_TILE_TIP_BARE.format(name=strings.STATS_TILES[key]))
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, k=key: self.picked.emit(k))
            if key == "piyo":
                b.gem = Gem("piyo", b)
            self.entries[key] = b
            self.line.addWidget(b, 1)
        self.close_button = self._button(strings.STATS_RAIL_CLOSE, strings.STATS_RAIL_CLOSE_TIP)
        self.close_button.clicked.connect(lambda _c=False: self.close())
        self.line.addWidget(self.close_button)
        self.key = None
        self.figures = {}
        self.setMinimumWidth(1)                           # its words follow its width, never the other way
        self.restyle()

    def _button(self, words, tip):
        b = QPushButton(words.replace("&", "&&"), self)
        b.setProperty("kind", "statsrail")
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(tip)
        b.setAccessibleName(tip.split("\n")[0])
        b.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        return b

    def restyle(self):
        self.setFixedHeight(size("stats-rail"))           # (another text size: another height, so `_fit` runs)
        self.line.setContentsMargins(px(4), px(3), px(4), px(5))

    def set_figures(self, figure_of):
        """Each entry's name and its one figure: its hover, and its words as they fit (`_fit`)."""
        for key, b in self.entries.items():
            name = strings.STATS_TILES[key]
            figure = figure_of(key)
            self.figures[key] = figure
            tip = strings.STATS_RAIL_TIP.format(name=name, figure=figure) if figure else \
                strings.STATS_TILE_TIP_BARE.format(name=name)
            if b.toolTip() != tip:
                b.setToolTip(tip)
                b.setAccessibleName(tip.split("\n")[0])
        self._fit()

    def _fit(self):
        """The entries' words for the rail's width: name + figure, the names alone, or the names cut with …"""
        shown = {key: b for key, b in self.entries.items() if not b.isHidden()}
        if not shown or not self.figures:
            return
        for b in shown.values():
            b.ensurePolished()
        fm = next(iter(shown.values())).fontMetrics()
        lead = {key: "     " if key == "piyo" else "" for key in shown}      # room for the gem painted at its left
        names = {key: lead[key] + strings.STATS_TILES[key] for key in shown}
        full = {key: names[key] + (f"  {self.figures[key]}" if self.figures.get(key) else "") for key in shown}
        m = self.line.contentsMargins()
        room = (self.width() - m.left() - m.right() - self.back.sizeHint().width() - self.close_button.sizeHint().width()
                - len(shown) * 2 * (px(self.PAD) + 1))

        def wide(words):
            return {key: fm.horizontalAdvance(w) + 2 for key, w in words.items()}
        words = full if sum(wide(full).values()) <= room else names
        need = wide(words)
        if sum(need.values()) > room:                     # the short names whole, the long ones share what is left
            left, most = max(0, room), 0
            order = sorted(need.values())
            for i, w in enumerate(order):
                most = max(left // (len(order) - i), fm.horizontalAdvance("…") + 1)
                if w > most:
                    break
                left -= w
            words = {key: fm.elidedText(scrub.shown(w), Qt.TextElideMode.ElideRight, most) for key, w in words.items()}
        for key, b in shown.items():
            said = words[key].replace("&", "&&")           # a mnemonic never eats "Words & cards"' ampersand
            if b.text() != said:
                b.setText(said)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()
        for key, b in self.entries.items():
            gem = getattr(b, "gem", None)
            if gem is not None:
                s = gem.sizeHint()
                gem.setGeometry(px(12), (b.height() - s.height()) // 2, s.width(), s.height())

    def light(self, key):
        for k, b in self.entries.items():
            if b.isChecked() != (k == key):               # (a press on the lit one unchecks it: Qt's own)
                b.setChecked(k == key)
        if key != self.key:
            self.key = key
            self.update()

    def closeEvent(self, event):
        super().closeEvent(event)
        if event.isAccepted():
            self.closed.emit()

    def paintEvent(self, _event):
        p = QPainter(self)
        sc.paint_cut(p, QRectF(self.rect()), px(10))
        p.setPen(QPen(rows.c("line"), 1))
        buttons = [self.back] + list(self.entries.values()) + [self.close_button]
        for b in buttons[1:]:                             # a rib left of every part but the first
            g = b.geometry()
            x = round(g.left()) + 0.5
            p.drawLine(QPointF(x, g.top() + px(8)), QPointF(x, g.bottom() - px(8)))
        b = self.entries.get(self.key)
        if b is not None:
            g = b.geometry()
            sc.paint_vein(p, QRectF(g.left() + px(14), g.bottom() - px(2), g.width() - px(28), px(2.5)))
        p.end()
