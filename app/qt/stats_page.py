"""The Stats tab (Sonic's feature 1, 2026-12-13; Mattias's #990, a main tab; redrawn in the design language by
STATS-ADAPT, 2026-12-17 — TheForge tracks/window/work/stats-adapt/DESIGN.md, round 2 DESIGN2.md): how far the learner
has come in this language, read only. Round 2 (PROVISIONAL, DESIGN2 § 7 call 1): **the board** — a head line, then six
tiles (`stats_board.Board`), each a section's one figure; a press folds them into the rail and opens that section's
slab under it (Esc, Back, ‹ and ✕ give the board back, never close the window). `LAYOUT = "scroll"` keeps round 1's
one scrolling page instead (the quiet list at the left, a press scrolls there). Either way the order is How far → the
milestone and achievements → Titles → Hours → Words & cards → Piyo. The figures are `app.services.stats.read`'s, on a
worker; this only draws them, and only when they changed (a return to the tab reads again, but draws nothing new).

Built the first time its tab shows (`shell.mount_stats`), never on the first frame's path. It reads when shown (again
once REREAD_S has passed) and when the window's language changes (`set_language`): never another language's figures,
nor an older read's that answered late.
"""
import math
import time

from PyQt6 import sip
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app import theme
from app.qt import bridge, rows, strings, style, tooltip
from app.qt import settings_frame as frame
from app.qt import stats_parts as parts

REREAD_S = 2.0                  # shown again: read again, once this long after the last read
SECTIONS = ("overview", "achievements", "media", "hours", "words", "piyo")    # the sections, in order (round 2)
LAYOUT = "board"                # "board" (round 2's lean) · "scroll" (round 1's page): DESIGN2 § 7 call 1, PROVISIONAL


def _settings(shell):
    services = getattr(shell, "services", None)
    try:
        return services.settings.get() if services is not None else None
    except Exception:
        return None


def _n(value):
    return f"{int(value):,}"


class KnownChart(QWidget):
    """The known words over time: a line over its months (a running total), its area washed under it, a dot on each
    milestone's month, and the month under the pointer named in a tooltip with its words and its gain."""

    LEFT = 44                   # the y axis' figures, left of the plot
    TOP = 26                    # room for a milestone's figure above its dot

    def __init__(self, parent=None):
        super().__init__(parent)
        self.months = []
        self.marks = []
        self.hover = None
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(strings.STATS_CHART_NAME)

    def sizeHint(self):
        return QSize(640, 220)

    def set_data(self, months, marks):
        self.months = [list(m) for m in months]
        self.marks = [list(m) for m in marks]
        self.hover = None
        self.setToolTip("")
        self.setAccessibleDescription("; ".join(self.tip(i) for i in range(len(self.months))))
        self.update()

    # --- reading it ------------------------------------------------------------------------------------------- #
    def top(self):
        """The y axis' top: the tallest month rounded up so its thirds are round figures."""
        high = max((v for _m, v in self.months), default=0)
        if high <= 0:
            return 3
        unit = 3 * 10 ** max(0, int(math.log10(high)) - 1)
        return int(math.ceil(high / unit) * unit)

    def _plot(self):
        return QRectF(self.LEFT, self.TOP, max(1.0, self.width() - self.LEFT - 6), max(1.0, self.height() - self.TOP - 9))

    def index_at(self, x):
        n = len(self.months)
        if n <= 1:
            return 0 if n else None
        plot = self._plot()
        k = round((x - plot.left()) * (n - 1) / plot.width())
        return max(0, min(n - 1, k))

    def tip(self, i):
        month, value = self.months[i]
        name = _month(month)
        if i == 0:
            return strings.STATS_CHART_TIP.format(month=name, n=_n(value))
        return strings.STATS_CHART_TIP_GAIN.format(month=name, n=_n(value), gain=_n(value - self.months[i - 1][1]))

    def dots(self):
        """The milestones as drawn: one dot a month, named for the highest reached in it."""
        out = {}
        for month, tier in self.marks:
            out[month] = max(tier, out.get(month, 0))
        return [[m, t] for m, t in sorted(out.items())]

    def _point(self, i):
        plot = self._plot()
        n = len(self.months)
        x = plot.left() + (plot.width() * i / (n - 1) if n > 1 else plot.width() / 2)
        y = plot.bottom() - plot.height() * self.months[i][1] / self.top()
        return QPointF(x, y)

    # --- the pointer ------------------------------------------------------------------------------------------ #
    def mouseMoveEvent(self, event):
        i = self.index_at(event.position().x())
        if i != self.hover:
            self.hover = i
            self.setToolTip(self.tip(i) if i is not None else "")
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hover = None
        self.setToolTip("")
        self.update()
        super().leaveEvent(event)

    # --- painting --------------------------------------------------------------------------------------------- #
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        plot = self._plot()
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() * 0.85))
        p.setFont(small)
        top = self.top()
        for k in range(4):                                # the grid at thirds, its figures on the left
            y = plot.bottom() - plot.height() * k / 3
            p.setPen(QPen(rows.c("line-hi" if k == 0 else "line"), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(rows.c("ink-dim"))
            p.drawText(QRectF(0, y - 8, self.LEFT - 8, 16), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                       _n(round(top * k / 3)))
        if not self.months:
            return
        points = [self._point(i) for i in range(len(self.months))]
        if self.hover is not None:                        # the month under the pointer: a band behind it
            n = len(self.months)
            slot = plot.width() / max(1, n - 1)
            x = points[self.hover].x()
            p.fillRect(QRectF(max(plot.left(), x - slot / 2), plot.top(), min(slot, plot.width()), plot.height()),
                       QColor(rows.c("accent").red(), rows.c("accent").green(), rows.c("accent").blue(), 20))
        line = QPainterPath(points[0])
        for pt in points[1:]:
            line.lineTo(pt)
        p.setPen(QPen(rows.c("accent"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(line)
        at = {m: i for i, (m, _v) in enumerate(self.months)}
        from app.qt.stats_parts import px, size, stone
        for k, (month, tier) in enumerate(self.dots()):    # the milestones: a cut stone, its figure above
            i = at.get(month)
            if i is None:
                continue
            pt = points[i]
            stone(p, pt, size("stats-stone") * 1.6, "cut", 41 + k)
            p.setPen(rows.c("ink-dim"))
            words = strings.STATS_CHART_STONE.format(n=_n(tier))
            w = p.fontMetrics().horizontalAdvance(words) + 4
            left = min(max(pt.x() - w / 2, plot.left()), plot.right() - w)
            p.drawText(QRectF(left, pt.y() - px(30), w, 16), int(Qt.AlignmentFlag.AlignCenter), words)
        stone(p, points[-1], size("stats-stone") * 1.6, "ring", 7)     # today: the window's ring
        if self.hover is not None:
            pt = points[self.hover]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rows.c("ink"))
            p.drawEllipse(pt, 3.5, 3.5)


def _month(month):
    from app.services import stats
    return stats.month_name(month)


class OverviewSection(parts.Slab):
    """*How far have you come?* — the known words (the big count), their months as the picture (milestones as stones,
    today a ring), and a readout: the share of Current's words known, the hours watched, the cards made."""

    def __init__(self, tint, parent=None):
        super().__init__("overview", tint, parent)
        self.figures = {}
        self.chart = KnownChart(self.inner)
        self.chart.setMinimumHeight(parts.size("stats-chart-h") + parts.px(30))
        self.body.addWidget(self.chart)
        self.span = parts.label("", "statsfig", self.inner)
        self.span.setContentsMargins(KnownChart.LEFT, 0, 0, 0)
        self.body.addWidget(self.span)
        self.empty = parts.label(strings.STATS_CHART_EMPTY, "settingsstate", self.inner, wrap=True)
        self.body.addWidget(self.empty)
        self.readout = parts.Readout(3, self.inner)
        self.body.addWidget(self.readout)
        self.wow = parts.Readout(2, self.inner)          # round 2: W3 and W2, a second row
        self.body.addWidget(self.wow)

    def answer(self):
        total = (self.figures.get("known") or {}).get("total") or 0
        return strings.STATS_ANSWER["overview"].format(n=_n(total)) if total else ""

    def show_figures(self, figures):
        from app.services import stats
        self.figures = figures
        known, made, hours = figures.get("known") or {}, figures.get("made") or {}, figures.get("hours") or {}
        month = figures.get("month")
        months = known.get("months") or []
        if known.get("total") or months:
            gain = stats.this_month(known, month, running=True) if month else 0
            self.set_count(_n(known.get("total") or 0), strings.STATS_KNOWN_COUNT +
                           (" · " + strings.STATS_GAIN.format(n=_n(gain)) if gain > 0 else ""))
        else:
            self.set_count("")
        current = figures.get("current") or {}
        titles = current.get("titles") or 0
        self.readout.set_cells([
            (strings.STATS_PCT.format(pct=int(current["pct"])) if current.get("pct") is not None else "–",
             strings.STATS_IN_CURRENT_PCT + " · " + parts.plural(strings.STATS_N_TITLES, titles).format(n=titles)
             if current.get("pct") is not None else strings.STATS_HERO_NONE),
            (strings.STATS_HOURS_VALUE.format(h=float(hours.get("total") or 0)) if hours.get("total") else "–",
             strings.STATS_WATCHED),
            (_n(made.get("total") or 0) if made.get("total") else "–", strings.STATS_CARDS_MADE)])
        from app.qt.stats_board import overview_cells
        self.wow.set_cells(overview_cells(figures)[:2])
        parts.show(self.wow, figures)
        self.chart.set_data(months, figures.get("milestones") or [])
        parts.show(self.chart, months)
        parts.set_text(self.span, strings.STATS_SPAN.format(first=stats.month_name(months[0][0]),
                                                            last=stats.month_name(months[-1][0])) if months else "")
        parts.show(self.span, len(months) > 1)
        parts.show(self.empty, figures and not months)


class StatsPage(QWidget):
    def __init__(self, shell, language, parent=None):
        super().__init__(parent)
        self.setObjectName("statspage")
        self.shell = shell
        self.language = language
        self.layout_kind = LAYOUT
        self.figures = None                               # the figures as last drawn (None: not read yet)
        self.reads = 0                                    # reads asked: only the newest answer is drawn
        self.read_at = 0.0
        self.draws = 0                                    # figures drawn (a read that changed nothing draws nothing)
        self.open_key = None                              # the board's open section (None: the board)
        board = self.layout_kind == "board"
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        # --- the quiet list (the scroll only): the six names, the section's figure on hover
        self.nav_panel = style.styled(QWidget(self), "settingsnav")
        self.nav_panel.setAccessibleName(strings.STATS_SECTIONS_NAME)
        nav = QVBoxLayout(self.nav_panel)
        self.nav = {}
        for section in SECTIONS:
            name = strings.STATS_SECTIONS[section]
            b = frame.ListLine(section, name, self.answer_of, self.nav_panel)
            b.setToolTip(strings.STATS_LIST_TIP.format(section=name))
            b.setAccessibleName(name)
            b.clicked.connect(lambda _c=False, s=section: self.go_to(s))
            self.nav[section] = b
            nav.addWidget(b)
        nav.addStretch(1)
        line.addWidget(self.nav_panel)
        self.nav_rule = style.separator(self, vertical=True)
        line.addWidget(self.nav_rule)
        self.nav_panel.setVisible(not board)
        self.nav_rule.setVisible(not board)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        line.addLayout(right, 1)
        # --- the rail (the board only): a section open under it
        from app.qt.stats_board import Board, Rail
        self.rail_row = QWidget(self)
        rail_line = QHBoxLayout(self.rail_row)
        rail_line.addStretch(1)
        self.rail = Rail(SECTIONS, self.rail_row)
        rail_line.addWidget(self.rail, 100)
        rail_line.addStretch(1)
        self.rail.picked.connect(self.open_section)
        self.rail.closed.connect(self.close_section)
        self.rail_row.setVisible(False)
        self.registered = False
        right.addWidget(self.rail_row)
        # --- the page: a head line, then the board or the six slabs
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("settingsscroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = style.styled(QWidget(self.scroll), "settingsbody")
        outer = QHBoxLayout(self.body)
        if board:
            outer.addStretch(1)
        self.column = QWidget(self.body)
        outer.addWidget(self.column, 100 if board else 1)
        outer.addStretch(1 if board else 0)
        self.column_box = QVBoxLayout(self.column)
        self.column_box.setContentsMargins(0, 0, 0, 0)
        self.head = QWidget(self.column)
        head = QHBoxLayout(self.head)
        head.setContentsMargins(0, 0, 0, 0)
        self.gem = parts.Gem("surasura", self.head)       # the page is Surasura's own count (DESIGN2 § 3, touch 1)
        self.eyebrow = parts.label("", "settingsroutehead", self.head)
        self.since = parts.label("", "settingsstate", self.head)
        self.head_why = tooltip.AboutMark(strings.HELP_MARK, self.head)
        self.head_why.set_about(strings.STATS_SECTIONS_NAME, strings.STATS_HEAD_WHY)
        head.addWidget(self.gem, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.eyebrow)
        head.addWidget(self.since, 0, Qt.AlignmentFlag.AlignBottom)
        head.addStretch(1)
        head.addWidget(self.head_why)
        self.column_box.addWidget(self.head)
        self.status = parts.label("", "settingsstate", self.column, wrap=True)
        self.status.setVisible(False)
        self.column_box.addWidget(self.status)
        self.board = Board(self.column)
        self.board.opened.connect(self.open_section)
        self.board.setVisible(board)
        self.column_box.addWidget(self.board)
        from app.qt.stats_ach import AchievementsSection
        from app.qt.stats_figures import HoursSection, WordsSection
        from app.qt.stats_media import MediaSection
        from app.qt.stats_piyo import PiyoSection
        made = {"overview": OverviewSection, "achievements": AchievementsSection, "media": MediaSection,
                "hours": HoursSection, "words": WordsSection, "piyo": PiyoSection}
        self.sections = {}
        for k, key in enumerate(SECTIONS):
            slab = made[key](k % 2 == 1, self.column)
            self.sections[key] = slab
            self.column_box.addWidget(slab)
            slab.setVisible(not board)
        self.overview = self.sections["overview"]
        self.column_box.addStretch(1)
        self.scroll.setWidget(self.body)
        right.addWidget(self.scroll, 1)
        self.scroll.verticalScrollBar().valueChanged.connect(self._light_nav)
        self.section = "overview"
        self._apply_sizes()
        self._light_nav()
        self._blank()

    def _apply_sizes(self):
        f = parts.f()
        top, right, bottom, left = theme.SPACING["settings-nav"]
        self.nav_panel.layout().setContentsMargins(round(left * f), round(top * f), round(right * f), round(bottom * f))
        self.nav_panel.layout().setSpacing(round(2 * f))
        self.nav_panel.setFixedWidth(parts.size("settings-list-w"))
        top, side, bottom = theme.SPACING["settings-main"]
        gap = round(theme.SPACING["settings-slab-gap"] * f)
        if self.layout_kind == "board":                   # the board: one screen at 100 and 125 % (DESIGN2 § 1.4)
            top, bottom = theme.SPACING["settings-slab-gap"], 4
        self.body.layout().setContentsMargins(round(side * f), round(top * f), round(side * f), round(bottom * f))
        self.rail_row.layout().setContentsMargins(round(side * f), round(top * f), round(side * f), 0)
        self.rail.setMaximumWidth(parts.size("settings-column-max"))
        self.head.layout().setSpacing(round(10 * f))
        self._column_width()
        self.column_box.setSpacing(round(10 * f) if self.layout_kind == "board" else gap)

    def _column_width(self):
        """The board's column is wider (1,160) than a slab's (960: round 1's, so nothing in it is redrawn)."""
        board = self.layout_kind == "board" and self.open_key is None
        self.column.setMaximumWidth(parts.size("stats-board" if board else "settings-column-max"))

    def answer_of(self, section):
        """A section's one figure (the list line's under the pointer, a tile's and the rail's): a pure read of what's
        drawn."""
        try:
            return self.sections[section].answer()
        except Exception:                                 # noqa: BLE001 — a hover never stops the page
            return ""

    # --- the board ----------------------------------------------------------------------------------------------- #
    def open_section(self, key):
        """A tile or a rail entry pressed: the board folds into the rail, `key`'s slab opens under it (the window's
        router closes the rail on Esc and Back: `close_section`)."""
        if self.layout_kind != "board" or key not in self.sections:
            return
        if not self.registered:
            register = getattr(self.shell, "register_overlay", None)
            if register is not None:
                register(self.rail)                       # Esc and Back close it (the router), never bound here
            self.registered = True
        first = self.open_key is None
        self.open_key = key
        self.section = key
        if first:
            self.board.setVisible(False)
            self.head.setVisible(False)
            self.rail_row.setVisible(True)
            self.rail.setVisible(True)
        for k, slab in self.sections.items():
            parts.show(slab, k == key)
        self.rail.set_figures(self.answer_of)
        self.rail.light(key)
        self._column_width()
        self.scroll.verticalScrollBar().setValue(0)
        entry = self.rail.entries.get(key)
        if first and entry is not None and self.board.tiles.get(key) is not None and self.board.tiles[key].hasFocus():
            entry.setFocus(Qt.FocusReason.TabFocusReason)

    def close_section(self):
        """The rail closed (‹, ✕, Esc, Back): the board again, the keyboard on the tile that was open."""
        if self.open_key is None:
            return
        key, self.open_key = self.open_key, None
        self.rail_row.setVisible(False)
        for slab in self.sections.values():
            parts.show(slab, False)
        self.board.setVisible(True)
        self.head.setVisible(True)
        self._column_width()
        self.scroll.verticalScrollBar().setValue(0)
        tile = self.board.tiles.get(key)
        if tile is not None and self.isVisible():
            tile.setFocus(Qt.FocusReason.TabFocusReason)

    # --- the quiet list (the scroll) ------------------------------------------------------------------------------ #
    def go_to(self, section):
        """The scroll: `section`'s slab at the top (its line lit). The board: that section opened."""
        if self.layout_kind == "board":
            self.open_section(section)
            return
        slab = self.sections[section]
        self.section = section
        self.scroll.verticalScrollBar().setValue(slab.mapTo(self.body, slab.rect().topLeft()).y()
                                                 - round(theme.SPACING["settings-slab-gap"] * parts.f()))
        self._light_nav()

    def _light_nav(self, *_args):
        """The section in view lit: the last slab whose top is above the viewport's top third (Settings' rule)."""
        if self.layout_kind == "board":
            return
        bar = self.scroll.verticalScrollBar()
        at = bar.value() + self.scroll.viewport().height() / 3
        lit = SECTIONS[0]
        for key in SECTIONS:
            slab = self.sections[key]
            if slab.mapTo(self.body, slab.rect().topLeft()).y() <= at:
                lit = key
        if bar.value() >= bar.maximum() > 0:              # the page's end: the last slab, however short
            lit = SECTIONS[-1]
        for key, b in self.nav.items():
            if b.isChecked() != (key == lit):
                b.setChecked(key == lit)

    # --- reading ------------------------------------------------------------------------------------------------ #
    def showEvent(self, event):
        super().showEvent(event)
        if self.reads == 0 or time.monotonic() - self.read_at >= REREAD_S:
            self.read()

    def read(self):
        from app.services import stats
        language = self.language
        self.reads += 1
        asked = self.reads
        self.read_at = time.monotonic()
        bridge.run_in_worker(stats.read, language, None, None, _settings(self.shell), None, self._numbers(language),
                             then=lambda figures: self._alive() and self._show(language, asked, figures),
                             failed=lambda info: self._alive() and self._failed(asked, info))

    def _numbers(self, language):
        """The window's live numbers for `language` ({item id: (known, counted, n_new, ks)}: the Current list's *N new*
        and *Known sentences*), a copy taken here; None without them (another language's, or no library yet)."""
        services = getattr(self.shell, "services", None)
        numbers = getattr(getattr(services, "writer", None), "numbers", None)
        if numbers is None or getattr(numbers, "language", language) != language:
            return None
        try:
            return dict(numbers()[1] or {})
        except Exception:
            return None

    def _alive(self):
        return not sip.isdeleted(self)

    def _failed(self, asked, info):
        if asked == self.reads:
            self.status.setText(strings.STATS_READ_FAILED.format(why=info[0]))
            self.status.setVisible(True)

    def set_language(self, language):
        """The window's language changed: never the old one's figures under the new one's read."""
        if language == self.language:
            return
        self.language = language
        self.figures = None
        self._blank()
        self.read()

    def _blank(self):
        lang = strings.LANGUAGE_NAMES.get(self.language, self.language)
        self.eyebrow.setText(strings.STATS_YOUR.format(language=lang))
        self.since.setText(strings.STATS_READING)
        self.status.setVisible(False)
        for key in SECTIONS:
            self.sections[key].show_figures({})
        self.board.show_figures({}, self.answer_of)
        self.rail.set_figures(self.answer_of)

    def _show(self, language, asked, figures):
        if language != self.language or asked != self.reads:
            return                                        # an older read, or another language's
        self.status.setVisible(False)
        if figures == self.figures:
            return                                        # nothing changed: nothing drawn again (the review's 5)
        from app.services import stats
        self.figures = figures
        self.draws += 1
        months = (figures.get("known") or {}).get("months") or []
        parts.set_text(self.since, strings.STATS_SINCE_SHORT.format(since=stats.month_name(months[0][0]))
                       if months else "")
        for key in SECTIONS:
            self.sections[key].show_figures(figures)
        self.board.show_figures(figures, self.answer_of)
        self.rail.set_figures(self.answer_of)
        self._light_nav()
