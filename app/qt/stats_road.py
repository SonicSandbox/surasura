"""The Stats tab's road and covers (STATS-ADAPT round 3, Sonic 12-17; TheForge tracks/window/work/stats-adapt/DESIGN3.md
§ 3 and § 5): one `NextRoad` on the board's milestone tile and in the opened milestone — the newest earned stones (no
words: tooltips), then the next three, the very next inside its progress arc with the theme's glow (`Glow`) — and the
`CoverStrip` of what you finished (Hours). **No two words collide:** every text owns a cell of the road's own width and
is never wider than it (a name wraps to two lines, then elides; the full words in the tooltip); under the mid band the
stones stand alone on the string and the three texts are rows under it. Every word is a label or a tooltip; the
painted parts paint shapes only, in the theme's colours by name."""
from PyQt6 import sip
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QLabel, QSizePolicy, QWidget

from app import theme
from app.qt import motion, rows, strings, style
from app.qt.stats_parts import label, outline, px, size, stone

ROAD_BANDS = ("wide", "mid", "small", "tiny")
BIRD_BACK = 54                  # round 5 B: the bird's centre this far left of the next stone's (logical px)
BIRD_ROOM = 30                  # under this much string left of the ring, the bird is hidden, never squeezed


def band_of(width):
    """The road's band by its own width (DESIGN3 § 3.3): wide ≥ 900 · mid ≥ 700 · small ≥ 400 · tiny."""
    if width >= size("stats-road-band-wide"):
        return "wide"
    if width >= size("stats-road-band-mid"):
        return "mid"
    return "small" if width >= size("stats-road-band-small") else "tiny"


def _glow():
    held = theme.GLOW.get(style.current()[0], theme.GLOW[theme.DEFAULT_THEME])
    return style.qcolor(held[0]), style.qcolor(held[1][4])       # CSS's #RRGGBBAA (QColor would read #AARRGGBB)


def fit_lines(lbl, text, width, lines):
    """`text` in `lbl` at most `lines` lines of `width` (wrapped), elided at its end past them; the label's width
    fixed to `width`. -> its height."""
    lbl.ensurePolished()                                  # the style sheet's font, not the default one
    fm = lbl.fontMetrics()
    width = max(1, int(width))
    shown = text
    if fm.horizontalAdvance(text) > width * lines:
        shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(width * lines - fm.averageCharWidth() * 2 * lines))
    if lbl.text() != shown:
        lbl.setText(shown)
    lbl.setWordWrap(lines > 1)
    lbl.setFixedWidth(width)
    used = 1 if fm.horizontalAdvance(shown) <= width else lines
    h = fm.lineSpacing() * used + 2
    lbl.setFixedHeight(h)
    return h


class Glow(motion.Spinner):
    """The next milestone's stone inside its progress arc, with the theme's glow (`theme.GLOW`: its soft colour as a
    halo round the arc, breathing 55 → 100 → 55 % once each `stats-breathe`; still at 80 % under reduced motion or the
    freeze). On the clock only while shown and its window isn't minimised (the spinner's rules)."""

    def __init__(self, big=False, parent=None):
        arc = size("stats-road-next-big" if big else "stats-road-next")
        super().__init__("pulse", parent, size=round(arc + 2 * size("stats-road-halo")), period="stats-breathe")
        self.arc = arc
        self.share = 0.0
        self.seed = 43
        self.set_running(True)

    def set_share(self, share):
        share = max(0.0, min(1.0, float(share or 0.0)))
        if share != self.share:
            self.share = share
            self.update()

    def strength(self):
        """The halo's strength now: 0.8 still; on the clock 0.55 → 1 → 0.55 (ease-in-out each half)."""
        if not self.on_clock:
            return 0.8
        half = self.phase * 2.0
        rise = motion.ease(half, theme.EASE_IN_OUT) if half < 1.0 else 1.0 - motion.ease(half - 1.0, theme.EASE_IN_OUT)
        return 0.55 + 0.45 * rise

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = self.arc / 2
        _ring, soft = _glow()
        k = self.strength()
        halo = QRadialGradient(c, self.width() / 2)
        inner = QColor(soft)
        inner.setAlphaF(soft.alphaF() * k * 0.25)
        edge = QColor(soft)
        edge.setAlphaF(soft.alphaF() * k)
        clear = QColor(soft)
        clear.setAlphaF(0.0)
        at = r / (self.width() / 2)
        halo.setColorAt(0.0, inner)
        halo.setColorAt(max(0.0, at - 0.01), inner)
        halo.setColorAt(at, edge)
        halo.setColorAt(1.0, clear)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(c, self.width() / 2, self.height() / 2)
        w = max(3.0, self.arc * 0.09)
        box = QRectF(c.x() - r + w / 2, c.y() - r + w / 2, 2 * r - w, 2 * r - w)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(rows.c("accent-wash"), w))
        p.drawEllipse(box)
        if self.share > 0:
            p.setPen(QPen(rows.c("accent"), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(box, 90 * 16, -int(360 * 16 * self.share))
        stone(p, c, self.arc * 0.47, "rock", self.seed)
        p.end()


def bird(side, parent=None):
    """The Surasura mark as *you* on the page (round 5, DESIGN5 § 2): the load screen's beating bird."""
    from app.qt.sort_screen import Mark

    class Bird(Mark):
        """`sort_screen.Mark` on a clear ground (it stands on a slab, not the screen's ground), `BEATS` slow beats when
        it appears or `beat()` is asked (the pointer entering its tile), then at rest in the mark's own pose; still under
        reduced motion or the freeze (the spinner's own rules). It never takes the pointer."""

        ground = None
        BEATS = 2

        def __init__(self):
            super().__init__(side, parent)
            self.setAccessibleName(strings.STATS_BIRD_NAME)
            self.rest = QTimer(self)
            self.rest.setSingleShot(True)
            self.rest.timeout.connect(lambda: self.set_running(False))
            self.beat()

        def beat(self):
            self.set_running(True)
            self.rest.start(self.BEATS * motion.duration("mark-flap"))

        def showEvent(self, event):
            if not self.running:
                self.beat()
            super().showEvent(event)

    return Bird()


class NextRoad(QWidget):
    """The road (DESIGN3 § 3): ＋N, the newest earned (cut sapphire; Piyo's jade), then the next three — the first in
    its glowing arc, two outlines on a dashed string — each with its name and its line in a cell of its own. `board`:
    the count (*17 so far*) and the newest under the earned stones (the opened milestone says them in its label row).
    `big`: the opened milestone's arc (72)."""

    def __init__(self, parent=None, big=False, board=False, with_bird=False):
        super().__init__(parent)
        self.big = big
        self.board = board
        self.setAccessibleName(strings.STATS_ROAD_NAME)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.earned = []                                  # [(tip, piyo, seed)], oldest first
        self.more = 0
        self.more_tip = ""
        self.ahead = []                                   # [(name, line, tip, kind)]
        self.band = None
        self.stones = []                                  # [(centre, kind, ...)] as last laid
        self.plus = label("", "statsfaint", self)
        self.count = label("", "statsdim", self)
        self.latest = label("", "statsfig", self)
        self.names = [label("", "statsname", self) for _ in range(3)]
        self.lines = [label("", "statsfig", self) for _ in range(3)]
        self.names[2].setObjectName("statsdim")
        self.count.full = self.latest.full = ""
        self.glow = Glow(big, self)
        self.bird = bird(26, self) if with_bird else None     # round 5 B: you, on the string before the next stone
        if self.bird is not None:
            self.bird.setVisible(False)
        self.made = None
        self.setMouseTracking(True)

    # --- the words ---------------------------------------------------------------------------------------------- #
    def show_road(self, earned, more, more_tip, ahead, share, count="", latest=""):
        made = (tuple(earned), more, more_tip, tuple(ahead), share, count, latest)
        if made == self.made:
            return
        self.made = made
        self.earned, self.more, self.more_tip = list(earned), more, more_tip
        self.ahead = list(ahead)[:3]
        self.glow.set_share(share)
        self.glow.setVisible(bool(self.ahead))
        self.plus.setText(strings.STATS_ROAD_MORE.format(n=more) if more else "")
        self.plus.setToolTip(more_tip)
        self.count.full, self.latest.full = count, latest
        for k in range(3):
            if k < len(self.ahead):
                name, line, tip = self.ahead[k][:3]
                self.names[k].setToolTip(tip)
                self.lines[k].setToolTip(tip)
                self.names[k].full, self.lines[k].full = name, line
            else:
                self.names[k].full = self.lines[k].full = ""
        names = [f"{a[0]}: {a[1]}" for a in self.ahead]
        self.setAccessibleDescription("; ".join(names))
        self.band = None
        self._lay(force=True)

    # --- the cells ---------------------------------------------------------------------------------------------- #
    def _lay(self, force=False):
        width = self.width() or size("stats-board")
        band = band_of(width)
        if band == self.band and not force and getattr(self, "_laid_w", None) == width:
            return
        self.band, self._laid_w = band, width
        arc = self.glow.width()
        top = 0
        cy = top + arc / 2
        keep = 5 if band == "wide" else (3 if band in ("mid", "small") else 2)
        earned = self.earned[-keep:]
        hidden = self.more + len(self.earned) - len(earned)
        self.plus.setText(strings.STATS_ROAD_MORE.format(n=hidden) if hidden else "")
        step = size({"wide": "stats-road-step", "mid": "stats-road-step-mid"}.get(band, "stats-road-step-small"))
        plus_w = size("stats-road-plus") if hidden else 0
        x = 0.0
        if hidden:
            self.plus.adjustSize()
            self.plus.setGeometry(0, round(cy - self.plus.height() / 2), round(plus_w), self.plus.height())
        self.plus.setVisible(bool(hidden))
        x = plus_w
        stones = []
        for k, (tip, piyo, seed) in enumerate(earned):
            stones.append((QPointF(x + step * (k + 0.5), cy), "earned", piyo, seed, tip))
        zone = x + step * len(earned)
        rest = max(1.0, width - zone)
        n = len(self.ahead)
        cells = []
        if band in ("wide", "mid") and n:
            if band == "wide":
                first = min(size("stats-road-next-cell"), rest * 0.45)
            else:
                first = rest * 0.4
            widths = [first] + [(rest - first) / max(1, n - 1)] * (n - 1) if n > 1 else [rest]
            cx = zone
            for w in widths:
                cells.append((cx, w))
                cx += w
        else:
            gap = rest / max(1, n)
            cells = [(zone + gap * k, gap) for k in range(n)]
        for k, (cx, w) in enumerate(cells):
            stones.append((QPointF(cx + w / 2 if band in ("wide", "mid") else cx + min(w / 2, arc),
                                   cy), "next", k, 61 + k, self.ahead[k][2]))
        self.stones = stones
        if n:
            c = stones[len(earned)][0]
            self.glow.move(round(c.x() - arc / 2), round(c.y() - arc / 2))
        if self.bird is not None:
            self._perch(stones[len(earned)][0] if n else None, zone, step)
        # the texts
        y = top + arc + px(2)
        bottom = y
        stacked = band in ("small", "tiny")
        if not stacked:
            for k in range(3):
                shown = k < n
                self.names[k].setVisible(shown)
                self.lines[k].setVisible(shown)
                if not shown:
                    continue
                cx, w = cells[k]
                inner = w - px(12)
                h1 = fit_lines(self.names[k], self.names[k].full, inner, 2)
                h2 = fit_lines(self.lines[k], self.lines[k].full, inner, 1)
                for lbl in (self.names[k], self.lines[k]):
                    lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
                self.names[k].move(round(cx + px(6)), round(y))
                self.lines[k].move(round(cx + px(6)), round(y + h1 + px(2)))
                bottom = max(bottom, y + h1 + px(2) + h2)
            on = self.board and zone > px(60)
            self.count.setVisible(on and bool(self.count.full))
            self.latest.setVisible(on and bool(self.latest.full))
            if on:
                inner = zone - px(12)
                hc = fit_lines(self.count, self.count.full, inner, 1)
                hl = fit_lines(self.latest, self.latest.full, inner, 1)
                self.count.move(0, round(y))
                self.latest.move(0, round(y + hc + px(2)))
                bottom = max(bottom, y + hc + px(2) + hl)
        else:
            self.count.setVisible(False)
            self.latest.setVisible(False)
            rows_ = n if band == "small" else min(n, 2)
            indent = px(26)
            inner = width - indent
            yy = y + px(6)
            self.row_marks = []
            for k in range(3):
                shown = k < rows_
                self.names[k].setVisible(shown)
                self.lines[k].setVisible(shown)
                if not shown:
                    continue
                h1 = fit_lines(self.names[k], self.names[k].full, inner, 2)
                h2 = fit_lines(self.lines[k], self.lines[k].full, inner, 1)
                for lbl in (self.names[k], self.lines[k]):
                    lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
                self.names[k].move(indent, round(yy))
                self.lines[k].move(indent, round(yy + h1 + px(2)))
                self.row_marks.append(QPointF(px(9), yy + h1 / 2))
                yy += max(px(44), h1 + px(2) + h2 + px(8))
            bottom = yy
        h = round(bottom + px(4))
        if self.height() != h:
            self.setFixedHeight(h)
            QTimer.singleShot(0, self._grow)              # (after the layout pass that resized it)
        self.update()

    def _grow(self):
        """The tile or the slab holding the road takes its new height."""
        if sip.isdeleted(self):
            return
        w = self.parentWidget()
        while w is not None and not w.isWindow():         # up to the scroll's page: each layout measures again
            if w.layout() is not None:
                w.layout().invalidate()
            w.updateGeometry()
            w = w.parentWidget()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay()

    def text_rects(self):
        """Every shown text's rectangle (the no-collision test's)."""
        return [w.geometry() for w in [self.plus, self.count, self.latest] + self.names + self.lines
                if w.isVisible() and w.text()]

    # --- the shapes --------------------------------------------------------------------------------------------- #
    def _perch(self, ring, zone, step):
        """The bird on the string `BIRD_BACK` left of the next stone, heading for it — hidden when the string left of
        the ring is under `BIRD_ROOM` or the bird would touch the newest earned stone."""
        b = self.bird
        if ring is None:
            b.setVisible(False)
            return
        x = ring.x() - px(BIRD_BACK)
        left_of_ring = ring.x() - self.glow.arc / 2 - zone
        earned_edge = zone - (step / 2 - size("stats-road-stone") / 2 if self.earned else 0)
        fits = left_of_ring >= px(BIRD_ROOM) and x - b.bird / 2 >= earned_edge + px(4) and \
            x + b.bird / 2 <= ring.x() - self.glow.arc / 2
        b.setVisible(fits)
        if fits:                                          # its feet on the string: the bird's foot is its lower third
            b.move(round(x - b.width() / 2), round(ring.y() - b.height() * 0.62))
            b.raise_()

    def paintEvent(self, _event):
        if not self.stones:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        string = style.qcolor(theme.ROW_COLOURS["string"])
        y = self.stones[0][0].y()
        earned = [s for s in self.stones if s[1] == "earned"]
        nexts = [s for s in self.stones if s[1] == "next"]
        x0 = (earned[0][0].x() if earned else (nexts[0][0].x() if nexts else 0))
        if self.plus.isVisible():
            p.setPen(QPen(string, 1, Qt.PenStyle.DotLine))
            p.drawLine(QPointF(self.plus.geometry().right() + px(4), y), QPointF(x0, y))
        if nexts:
            p.setPen(QPen(string, 1))
            p.drawLine(QPointF(x0, y), QPointF(nexts[0][0].x() - self.glow.arc / 2, y))
            p.setPen(QPen(string, 1, Qt.PenStyle.DashLine))
            for a, b in zip(nexts, nexts[1:]):
                p.drawLine(QPointF(a[0].x() + (self.glow.arc / 2 if a is nexts[0] else size("stats-road-stone-2") / 2), y),
                           QPointF(b[0].x() - size("stats-road-stone-2") / 2, y))
        elif len(earned) > 1:
            p.setPen(QPen(string, 1))
            p.drawLine(QPointF(x0, y), QPointF(earned[-1][0].x(), y))
        from app.qt.stats_ach import _record_stone
        goal = size("stats-road-goal-big" if self.big else "stats-road-goal")
        for centre, kind, a, seed, _tip in self.stones:
            if kind == "earned":
                _record_stone(p, centre, size("stats-road-stone"), a, seed)
            elif a > 0 and self._goal(a):
                goal_cover(p, centre, goal, self.ahead[a][0], self.ahead[a][4], self.devicePixelRatioF(), self.update)
            elif a > 0:
                outline(p, centre, size("stats-road-stone-2" if a == 1 else "stats-road-stone-3"), seed)
        for k, c in enumerate(getattr(self, "row_marks", None) or () if self.band in ("small", "tiny") else ()):
            if self._goal(k):
                goal_cover(p, c, size("stats-road-stone-2"), self.ahead[k][0], self.ahead[k][4],
                           self.devicePixelRatioF(), self.update)
            else:
                outline(p, c, size("stats-road-stone-3"), 71 + k)
        p.end()

    def _goal(self, k):
        """The k-th of the next three is a goal title (its stone is its cover, round 4)."""
        return k < len(self.ahead) and len(self.ahead[k]) > 4 and self.ahead[k][3] == "goal"

    def event(self, e):
        if e.type() == e.Type.ToolTip:                   # a stone's words under the pointer
            at = e.position() if hasattr(e, "position") else QPointF(e.pos())
            for centre, kind, _a, _seed, tip in self.stones:
                half = (self.glow.arc if kind == "next" else size("stats-road-stone") + px(8)) / 2
                if abs(at.x() - centre.x()) <= half and abs(at.y() - centre.y()) <= half and tip:
                    from PyQt6.QtWidgets import QToolTip
                    QToolTip.showText(e.globalPos(), tip, self)
                    return True
        return super().event(e)


def goal_cover(p, centre, side, title, ref, dpr, on_ready=None):
    """A goal title's stone on the road (round 4, Sonic 12-17: "a cutout square of the thumbnail / cover"): its cover
    (or thumbnail) centre-cut to a `side` square, the theme's `cover-goal` corners and a `line-hi` ring — only the
    picture already on this computer (`covers.decoded`, never asked online); none: a drawn cut with the title's first
    character."""
    from PyQt6.QtGui import QFont, QPainterPath
    from app.qt import covers as qcovers
    from app.services.view_rows import CoverRef
    r = QRectF(centre.x() - side / 2, centre.y() - side / 2, side, side)
    radius = theme.RADII["cover-goal"] * side / 28
    pix = None
    if ref:
        try:
            pix = qcovers.decoded(CoverRef(*ref), round(side), round(side), dpr, "row", on_ready=on_ready, online=False)
        except Exception:                                 # noqa: BLE001 — a bad record: the drawn cut
            pix = None
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.save()
    p.setClipPath(path)
    if pix is not None:
        p.drawPixmap(r.toRect(), pix)
    else:
        p.fillRect(r, rows.c("cut"))
        font = QFont(p.font())
        font.setPixelSize(max(6, round(side * 0.5)))
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(rows.c("ink-faint"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, (title or "·").strip()[:1] or "·")
    p.restore()
    p.setPen(QPen(rows.c("line-hi"), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


class CoverStrip(QWidget):
    """What you finished (DESIGN3 § 5): one row of covers, newest first, its month under each (*‹ Nov 26*: came in
    already finished), as many whole ones as fit, then ＋N. The picture is the one the title's row shows when it is on
    this computer (`covers.decoded`, never asked online: nothing is downloaded from here), else the app's generated
    cover. `tile`: the board's small strip (seven, no months, no keys). One Tab stop: ← → move, Enter opens."""

    opened = pyqtSignal(str)                              # a title's key (None-like "" for ＋N)

    def __init__(self, parent=None, tile=False):
        super().__init__(parent)
        self.tile = tile
        self.covers = []                                  # [(key, title, ref, month words, tip)]
        self.shown = 0
        self.focus_at = 0
        self.months = []
        self.setAccessibleName(strings.STATS_COVERS_NAME)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if not tile:
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setMouseTracking(True)
        self.more = label("", "statsfig", self)
        self.more.setVisible(False)
        self._size()

    def _size(self):
        if self.tile:
            self.cw, self.ch = size("stats-cover-tile-w"), size("stats-cover-tile-h")
        else:
            k = 1.0
            if self.width() and self.width() < size("stats-cover-small-at"):
                k = 44 / 72
            elif self.width() and self.width() < size("stats-cover-narrow-at"):
                k = 56 / 72
            self.cw, self.ch = size("stats-cover-w") * k, size("stats-cover-h") * k
        self.gap = px(6) if self.tile else size("stats-cover-gap")
        month_h = 0 if self.tile or (self.width() and self.width() < size("stats-cover-small-at")) else px(22)
        self.month_h = month_h
        self.setFixedHeight(round(self.ch + month_h))

    def show_covers(self, covers):
        covers = [tuple(c) for c in covers]
        if covers == self.covers:
            return
        self.covers = covers
        self._lay()

    def _lay(self):
        self._size()
        width = self.width() or size("settings-column-max")
        fits = max(0, int((width + self.gap) // (self.cw + self.gap)))
        count = len(self.covers)
        if count > fits and not self.tile:
            fits = max(0, int((width - px(44) + self.gap) // (self.cw + self.gap)))
        self.shown = min(count, fits if not self.tile else min(fits, 7))
        for w in self.months:
            w.deleteLater()
        self.months = []
        if self.month_h:
            for k in range(self.shown):
                m = QLabel(self.covers[k][3], self)
                m.setObjectName("statsfig")
                m.setAlignment(Qt.AlignmentFlag.AlignHCenter)
                m.setGeometry(round(k * (self.cw + self.gap)), round(self.ch + px(3)), round(self.cw), round(self.month_h - px(3)))
                m.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                m.show()
                self.months.append(m)
        left = count - self.shown
        self.more.setVisible(bool(left) and not self.tile)
        if left and not self.tile:
            self.more.setText(strings.STATS_COVERS_MORE.format(n=left))
            self.more.setToolTip(strings.STATS_COVERS_MORE_TIP.format(n=left))
            self.more.adjustSize()
            self.more.move(round(self.shown * (self.cw + self.gap)), round((self.ch - self.more.height()) / 2))
        self.setAccessibleDescription("; ".join(c[4] for c in self.covers[:self.shown]))
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay()

    def _rect(self, k):
        return QRectF(k * (self.cw + self.gap), 0, self.cw, self.ch)

    def _at(self, pos):
        for k in range(self.shown):
            if self._rect(k).contains(QPointF(pos)):
                return k
        return None

    def paintEvent(self, _event):
        if not self.shown:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        dpr = self.devicePixelRatioF()
        from app.qt import covers as qcovers
        from app.services.view_rows import CoverRef
        radius = theme.RADII["cover-stack" if self.tile else "cover-tile"]
        for k in range(self.shown):
            key, title, ref, _month, _tip = self.covers[k]
            r = self._rect(k)
            held = CoverRef(*ref) if ref else None
            pix = qcovers.decoded(held, round(r.width()), round(r.height()), dpr, "tile", on_ready=self.update, online=False) \
                if held is not None else None
            if pix is None:
                pix = rows.cover(title, round(r.width()), round(r.height()), dpr, large=True)
            from PyQt6.QtGui import QPainterPath
            path = QPainterPath()
            path.addRoundedRect(r, radius, radius)
            p.save()
            p.setClipPath(path)
            p.drawPixmap(r.toRect(), pix)
            p.restore()
            hot = self.hasFocus() and k == self.focus_at
            p.setPen(QPen(rows.c("accent" if hot else "line"), 2 if hot else 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        p.end()

    def event(self, e):
        if e.type() == e.Type.ToolTip and not self.tile:
            k = self._at(e.pos())
            if k is not None:
                from PyQt6.QtWidgets import QToolTip
                QToolTip.showText(e.globalPos(), self.covers[k][4], self)
                return True
        return super().event(e)

    def mousePressEvent(self, event):
        k = self._at(event.position().toPoint()) if not self.tile else None
        if k is not None:
            self.opened.emit(self.covers[k][0])
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        if self.tile or not self.shown:
            return super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if event.key() == Qt.Key.Key_Left else 1
            self.focus_at = max(0, min(self.shown - 1, self.focus_at + step))
            self.setAccessibleName(self.covers[self.focus_at][4])
            self.update()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.covers[self.focus_at][0])
            return
        super().keyPressEvent(event)


class CoverShelf(QWidget):
    """Hours' tile, the other picture (round 4, Sonic 12-17: "covers or something creative"; `stats_board.HOURS_TILE`):
    what you finished as spines on a shelf, newest at the left, each as wide as its share of the hours (a long show a
    wide spine, a film a thin one, never under `stats-shelf-min`). A spine is the middle of its cover, the cached
    picture only (`covers.decoded`, never online), else the app's generated cover; the shelf is a groove under them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.spines = []                                  # [(title, cover record, hours)], newest first
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(round(size("stats-cover-tile-h") + px(3)))

    def show_spines(self, spines):
        spines = [tuple(x) for x in spines]
        if spines != self.spines:
            self.spines = spines
            self.setAccessibleDescription("; ".join(x[0] for x in spines))
            self.update()

    def widths(self, width=None):
        """Each spine's width: `stats-shelf-min` and its share of the rest by hours; as many as fit at the minimum."""
        width = float(width or self.width() or size("stats-tile-small"))
        gap, least = px(2), size("stats-shelf-min")
        fits = max(0, int((width + gap) // (least + gap)))
        held = self.spines[:fits]
        if not held:
            return []
        free = width - gap * (len(held) - 1) - least * len(held)
        total = sum(max(0.0, float(h or 0)) for _t, _r, h in held) or 1.0
        return [least + free * max(0.0, float(h or 0)) / total for _t, _r, h in held]

    def paintEvent(self, _event):
        if not self.spines:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        from PyQt6.QtGui import QPainterPath
        from app.qt import covers as qcovers
        from app.services.view_rows import CoverRef
        dpr = self.devicePixelRatioF()
        h = size("stats-cover-tile-h")
        radius = theme.RADII["cover-stack"]
        x = 0.0
        for (title, ref, _hours), w in zip(self.spines, self.widths()):
            r = QRectF(x, 0, w, h)
            pix = None
            if ref:
                try:
                    pix = qcovers.decoded(CoverRef(*ref), round(w), round(h), dpr, "stack", on_ready=self.update,
                                          online=False)
                except Exception:                         # noqa: BLE001 — a bad record: the generated cover
                    pix = None
            if pix is None:
                pix = rows.cover(title, max(1, round(w)), round(h), dpr)
            path = QPainterPath()
            path.addRoundedRect(r, radius, radius)
            p.save()
            p.setClipPath(path)
            p.drawPixmap(r.toRect(), pix)
            p.restore()
            p.setPen(QPen(rows.c("line"), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
            x += w + px(2)
        y = h + px(1)
        p.setPen(QPen(rows.c("groove"), 1))               # the shelf: a groove, its lit lip under it
        p.drawLine(QPointF(0, y), QPointF(self.width(), y))
        p.setPen(QPen(rows.c("groove-lip"), 1))
        p.drawLine(QPointF(0, y + 1), QPointF(self.width(), y + 1))
        p.end()


def shelf_rows(figures, count=24):
    """The finished titles as the shelf shows them -> [(title, cover record, hours)], newest finished first."""
    return [(t, ref, h) for _k, t, ref, _w, _tip, h in _finished(figures, count)]


def cover_rows(figures, count=None):
    """The finished titles as the strip shows them -> [(key, title, cover record, month words, tooltip)]: newest
    finished first, the undated last as *‹ <the month the library began>*."""
    return [row[:5] for row in _finished(figures, count)]


def _finished(figures, count=None):
    """cover_rows' rows, each with its hours last."""
    from app.services import stats
    since = figures.get("kept_since")
    done = [t for t in figures.get("titles") or () if t.get("status") == "finished"]
    done.sort(key=lambda t: (t.get("done") is None, "" if t.get("done") is None else _neg(t["done"])))
    out = []
    for t in done[:count] if count else done:
        h = float(t.get("hours") or 0.0)
        if t.get("done"):
            name = stats.month_name(t["done"])
            words, tip = _short(t["done"]), strings.STATS_COVER_TIP.format(title=t["title"], month=name, h=h)
        elif since:
            name = stats.month_name(since)
            words = strings.STATS_COVER_MONTH_BEFORE.format(month=_short(since))
            tip = strings.STATS_COVER_TIP_BEFORE.format(title=t["title"], month=name, h=h)
        else:
            words, tip = "", strings.STATS_COVER_TIP_UNDATED.format(title=t["title"], h=h)
        out.append((t.get("key") or "", t["title"], t.get("cover"), words, tip, h))
    return out


def _neg(month):
    """A month as a key that sorts newest first."""
    return "".join(chr(0x7f - ord(ch)) for ch in month)


def _short(month):
    """"2026-10" -> "Oct 26" (fits under a 72 px cover)."""
    from app.services import stats
    name = stats.month_name(month)
    return f"{name[:3]} {name[-2:]}" if len(name) >= 8 else name
