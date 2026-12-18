"""The Stats tab's board (STATS-ADAPT round 2, 2026-12-17; TheForge tracks/window/work/stats-adapt/DESIGN2.md § 1): six
tiles, each a section's one figure and one small picture — How far (the whole width), the milestone with the record's
two newest, then Titles · Hours · Words & cards · Piyo — and the rail a press folds them into: one cut with ribs, each
section's name and figure, the vein under the open one, ‹ and ✕ back to the board. The page (`stats_page.StatsPage`)
opens the section's slab under the rail; Esc and Back close it through the window's router (`register_overlay`),
never the window. Every word is a label or a tooltip; the painted parts paint shapes only, in the theme's colours by
name. No motion of its own: the swap is instant (the design's 260 ms fade is phase 2's, with its sweep entry)."""
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import (QAbstractButton, QBoxLayout, QGridLayout, QHBoxLayout, QPushButton, QSizePolicy,
                             QVBoxLayout, QWidget)

from app import theme
from app.qt import rows, strings, style
from app.qt import settings_controls as sc
from app.qt.stats_parts import Gem, Readout, label, n, outline, plural, px, set_text, show, size, stone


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
        return self.box.sizeHint()

    def minimumSizeHint(self):
        return self.box.minimumSize()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            return
        super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = theme.RADII["r"]
        p.setBrush(rows.c("settings-slab-tint" if self.tint else "slab"))
        hot = self.underMouse() or self.hasFocus()
        p.setPen(QPen(rows.c("accent" if hot else "line-hi"), 2 if self.hasFocus() else 1))
        p.drawRoundedRect(r, radius, radius)
        p.end()


class MiniBars(QWidget):
    """A small tile's bars: each value's share of the tallest, in the accent on its wash (Titles: Current's titles by
    words known; Hours: twelve months)."""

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


class MiniRoad(QWidget):
    """The strip's road: the stones at 22 px on one string, no names (the tile's tooltip names them) — cut reached,
    the ring today, an outline for the next."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.states = []
        self.setFixedHeight(size("stats-road-small") + px(6))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_states(self, states):
        if list(states) != self.states:
            self.states = list(states)
            self.update()

    def paintEvent(self, _event):
        if not self.states:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        h = size("stats-road-small")
        count = len(self.states)
        step = (self.width() - h) / max(1, count - 1)
        y = self.height() / 2
        xs = [h / 2 + i * step for i in range(count)]
        today = next((i for i, s in enumerate(self.states) if s == "ring"), count - 1)
        p.setPen(QPen(style.qcolor(theme.ROW_COLOURS["string"]), 1))
        p.drawLine(QPointF(xs[0], y), QPointF(xs[today], y))
        if today < count - 1:
            p.setPen(QPen(style.qcolor(theme.ROW_COLOURS["string"]), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(xs[today], y), QPointF(xs[-1], y))
        for i, state in enumerate(self.states):
            if state == "rock":
                outline(p, QPointF(xs[i], y), h * 0.9, 71 + i)
            else:
                stone(p, QPointF(xs[i], y), h, state, 21 + i)
        p.end()


class Entry(QWidget):
    """The strip's record line: a stone (cut sapphire; Piyo's jade) and the entry's words · its month."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.piyo = False
        self.seed = 51
        line = QHBoxLayout(self)
        line.setContentsMargins(px(26), 0, 0, 0)
        line.setSpacing(px(10))
        self.words = label("", "statsname", self)
        self.month = label("", "statsfig", self)
        line.addWidget(self.words, 1)
        line.addWidget(self.month)
        self.setFixedHeight(px(26))

    def set_entry(self, words, month, piyo, seed):
        set_text(self.words, words)
        set_text(self.month, month)
        if (piyo, seed) != (self.piyo, self.seed):
            self.piyo, self.seed = piyo, seed
            self.update()

    def paintEvent(self, _event):
        from app.qt.stats_ach import _record_stone
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _record_stone(p, QPointF(px(9), self.height() / 2), size("stats-record-stone"), self.piyo, self.seed)
        p.end()


class Board(QWidget):
    """The six tiles (DESIGN2 § 1.1): How far across, the strip under it, then the four small tiles in a row — two by
    two under `stats-reflow` (150 % at 1280), when the strip stacks too. `opened(key)` on a press."""

    opened = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(strings.STATS_BOARD_NAME)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.tiles = {}
        # A · How far
        a = self.tiles["overview"] = Tile("overview", False, self)
        head = QHBoxLayout()
        head.addWidget(label(strings.STATS_QUESTIONS["overview"], "settingsquestion", a), 1)
        self.a_count = label("", "settingscount", a)
        self.a_count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.a_count)
        a.box.addLayout(head)
        from app.qt.stats_page import KnownChart
        self.chart = KnownChart(a)
        self.chart.setMinimumHeight(size("stats-board-chart"))
        self.chart.setFixedHeight(size("stats-board-chart"))
        a.box.addWidget(self.chart)
        self.a_readout = Readout(3, a, compact=True)
        a.box.addWidget(self.a_readout)
        # B · the milestone and the record's two newest
        b = self.tiles["achievements"] = Tile("achievements", True, self)
        self.b_line = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.b_line.setSpacing(px(22))
        left = QHBoxLayout()
        left.setSpacing(px(18))
        from app.qt.stats_ach import Ring
        self.ring = Ring(b, small=True)
        left.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(px(4))
        self.b_next = label("", "settingsrowname", b)
        self.b_togo = label("", "settingsstate", b)
        self.road = MiniRoad(b)
        words.addWidget(self.b_next)
        words.addWidget(self.b_togo)
        words.addWidget(self.road)
        left.addLayout(words, 1)
        self.b_left = QWidget(b)
        self.b_left.setLayout(left)
        left.setContentsMargins(0, 0, 0, 0)
        self.b_rib = style.separator(b, vertical=True)
        right = QVBoxLayout()
        right.setSpacing(px(4))
        right.setContentsMargins(0, 0, 0, 0)
        self.b_ach = label("", "statshead", b)
        right.addWidget(self.b_ach)
        self.entries = [Entry(b), Entry(b)]
        for e in self.entries:
            right.addWidget(e)
        self.b_none = label(strings.STATS_STRIP_NONE, "settingsstate", b)
        right.addWidget(self.b_none)
        right.addStretch(1)
        self.b_right = QWidget(b)
        self.b_right.setLayout(right)
        self.b_line.addWidget(self.b_left, 62)
        self.b_line.addWidget(self.b_rib)
        self.b_line.addWidget(self.b_right, 38)
        b.box.addLayout(self.b_line)
        # C–F
        self.small = QGridLayout()
        self.small.setContentsMargins(0, 0, 0, 0)
        self.small_parts = {}
        for key in ("media", "hours", "words", "piyo"):
            t = self.tiles[key] = Tile(key, False, self)
            name_line = QHBoxLayout()
            name_line.setSpacing(px(8))
            if key == "piyo":
                name_line.addWidget(Gem("piyo", t), 0, Qt.AlignmentFlag.AlignVCenter)
            name_line.addWidget(label(strings.STATS_TILES[key], "statsdim", t))
            name_line.addStretch(1)
            t.box.addLayout(name_line)
            figure = label("", "settingscount", t)
            unit = label(strings.STATS_TILE_UNITS[key], "statsfig", t)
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
            else:
                picture = MiniBars(t)
            t.box.addWidget(picture)
            state = label("", "settingsstate", t)
            t.box.addWidget(state)
            t.box.addStretch(1)
            self.small_parts[key] = (figure, picture, state)
        self.box.addWidget(a)
        self.box.addWidget(b)
        self.box.addLayout(self.small)
        for key, t in self.tiles.items():
            _transparent_children(t)
            t.clicked.connect(lambda _c=False, k=key: self.opened.emit(k))
        self.columns = None
        self.restyle()

    def restyle(self):
        gap = px(12)
        self.box.setSpacing(gap)
        self.small.setHorizontalSpacing(gap)
        self.small.setVerticalSpacing(gap)
        pads = {"overview": (12, 22), "achievements": (8, 22)}
        for key, t in self.tiles.items():
            t.restyle(pads.get(key, (14, 18)))
            if key not in ("overview", "achievements"):
                t.setMinimumHeight(size("stats-tile-h"))
        self.tiles["overview"].setMinimumHeight(size("stats-tile-hero"))
        self.tiles["achievements"].setMinimumHeight(size("stats-strip"))
        self.columns = None
        self._lay(self.width() or size("stats-board"))

    def _lay(self, width):
        """Four in a row, or two by two (and the strip stacked) under `stats-reflow`."""
        columns = 4 if width >= size("stats-reflow") else 2
        if columns == self.columns:
            return
        self.columns = columns
        for k, key in enumerate(("media", "hours", "words", "piyo")):
            t = self.tiles[key]
            self.small.removeWidget(t)
            self.small.addWidget(t, k // columns, k % columns)
        for c in range(4):
            self.small.setColumnStretch(c, 1 if c < columns else 0)
        stacked = columns == 2
        self.b_line.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        self.b_rib.setVisible(not stacked)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay(event.size().width())

    # --- the figures ------------------------------------------------------------------------------------------- #
    def show_figures(self, figures, figure_of):
        """Every tile from `stats.read`'s figures; `figure_of(key)` is the section's one figure (the rail's too)."""
        from app.services import achievements, stats
        for key, t in self.tiles.items():
            t.set_figure(figure_of(key))
        known = figures.get("known") or {}
        months = known.get("months") or []
        set_text(self.a_count, strings.STATS_ANSWER["overview"].format(n=n(known.get("total") or 0))
                 if known.get("total") else "")
        self.chart.set_data(months, figures.get("milestones") or [])
        show(self.chart, months)
        self.a_readout.set_cells(overview_cells(figures))
        # B
        month = figures.get("month")
        all_ = achievements.read(figures) if figures else []
        ahead = achievements.next_milestone(known, month) if month else None
        if ahead and ahead["next"]:
            set_text(self.b_next, strings.STATS_STRIP_NEXT.format(n=n(ahead["next"])))
            set_text(self.b_togo, strings.STATS_STRIP_TOGO.format(togo=n(ahead["togo"]),
                                                                  when=stats.month_name(ahead["when"]))
                     if ahead["when"] else strings.STATS_STRIP_TOGO_NO_PACE.format(togo=n(ahead["togo"])))
            self.ring.set_ring("", ahead["share"], strings.ACH_RING_NAME.format(
                now=n(ahead["now"]), pct=int(100 * ahead["share"]), next=n(ahead["next"])))
        else:
            set_text(self.b_next, strings.STATS_STRIP_PAST if ahead else "")
            set_text(self.b_togo, "")
            self.ring.set_ring("", 1.0 if ahead else 0.0, "")
        road = achievements.road(figures, all_) if figures else []
        from app.qt.stats_ach import ROAD_MOST
        if len(road) > ROAD_MOST:
            tail = 2 if road[-1][0] == "next" else 1
            road = road[:1] + road[-(ROAD_MOST - 1):]
        self.road.set_states(["rock" if s == "next" else ("ring" if s == "today" else "cut") for s, _m, _f in road])
        rec = achievements.record(all_)
        set_text(self.b_ach, strings.STATS_STRIP_ACH.format(n=rec["count"]))
        newest = achievements.newest(all_, 2)
        from app.qt.stats_ach import entry_words
        for e, a in zip(self.entries, newest + [None] * 2):
            show(e, a)
            if a:
                e.set_entry(entry_words(a), stats.month_name(a["month"]) if a["month"] else strings.ACH_EARLIER,
                            a["group"] == "piyo", 51 + int(a.get("need") or 0) % 23)
        show(self.b_none, figures and not newest)
        # C · Titles
        titles = figures.get("titles") or []
        current = figures.get("current") or {}
        fig, bars, state = self.small_parts["media"]
        set_text(fig, strings.STATS_PCT.format(pct=int(current["pct"])) if current.get("pct") is not None else "–")
        going = sorted((t for t in titles if t.get("status") == "current" and t.get("pct") is not None),
                       key=lambda t: -t["pct"])[:6]
        bars.set_values([t["pct"] for t in going])
        count = sum(1 for t in titles if t.get("status") == "current")
        set_text(state, then_now_line(figures) or (plural(strings.STATS_N_TITLES_GOING, count).format(n=count)
                                                   if count else strings.STATS_TILE_EMPTY))
        # D · Hours
        hours = figures.get("hours") or {}
        fig, bars, state = self.small_parts["hours"]
        twelve = stats.last_months(hours, month) if month else []
        set_text(fig, strings.STATS_TILE_HOURS.format(h=stats.mean_lately(hours, month))
                 if month and hours.get("months") else "–")
        bars.set_values([v for _m, v in twelve])
        best = max(twelve, key=lambda mv: mv[1]) if twelve and any(v for _m, v in twelve) else None
        set_text(state, strings.STATS_TILE_BEST.format(month=stats.month_name(best[0])) if best else
                 strings.STATS_TILE_EMPTY)
        # E · Words & cards
        made = figures.get("made") or {}
        fig, word, state = self.small_parts["words"]
        set_text(fig, n(made.get("total") or 0) if made.get("total") else "–")
        top = (figures.get("needed") or [None])[0]
        set_text(word, top[0] if top else "")
        set_text(state, plural(strings.STATS_NEEDED_TIMES, top[1]).format(n=n(top[1])) if top else
                 (strings.STATS_TILE_CARDS if made.get("total") else strings.STATS_TILE_NO_CARDS))
        # F · Piyo
        p = figures.get("piyo") or {}
        fig, cells, state = self.small_parts["piyo"]
        days = p.get("days_in_a_row") or 0
        working = figures.get("piyo_keeping", True) and stats.piyo_mode(p) in ("full", "light")
        set_text(fig, n(days) if working and days else "–")
        today = figures.get("today")
        if today and working:
            from datetime import date
            cells.set_cells(stats.calendar(p.get("days") or {}, date.fromisoformat(today))[-7:])
        lately = p.get("lately") or {}
        set_text(state, strings.STATS_TILE_RIGHT.format(right=lately.get("right", 0), of=lately.get("of", 0))
                 if working and lately.get("of") else strings.STATS_TILE_NO_PIYO)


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
    shows the board again. Under 820 px names only."""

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
        self.restyle()

    def _button(self, words, tip):
        b = QPushButton(words, self)
        b.setProperty("kind", "statsrail")
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(tip)
        b.setAccessibleName(tip.split("\n")[0])
        b.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        return b

    def restyle(self):
        self.setFixedHeight(size("stats-rail"))
        self.line.setContentsMargins(px(4), px(3), px(4), px(5))

    def set_figures(self, figure_of):
        """Each entry's words: its name and its one figure (names only under 820 px)."""
        narrow = self.width() and self.width() < px(820)
        for key, b in self.entries.items():
            name = strings.STATS_TILES[key]
            figure = figure_of(key)
            self.figures[key] = figure
            words = name if narrow or not figure else f"{name}  {figure}"
            if key == "piyo":
                words = "     " + words                  # room for the gem painted at its left
            if b.text() != words:
                b.setText(words.replace("&", "&&"))
            tip = strings.STATS_RAIL_TIP.format(name=name, figure=figure) if figure else \
                strings.STATS_TILE_TIP_BARE.format(name=name)
            if b.toolTip() != tip:
                b.setToolTip(tip)
                b.setAccessibleName(tip.split("\n")[0])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for key, b in self.entries.items():
            gem = getattr(b, "gem", None)
            if gem is not None:
                s = gem.sizeHint()
                gem.setGeometry(px(12), (b.height() - s.height()) // 2, s.width(), s.height())

    def light(self, key):
        self.key = key
        for k, b in self.entries.items():
            if b.isChecked() != (k == key):
                b.setChecked(k == key)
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
