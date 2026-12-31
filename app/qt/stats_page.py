"""The Stats tab (Sonic's feature 1, 2026-12-13; PR 990's PR 990, a main tab; redrawn in the design language by
STATS-ADAPT, 2026-12-17 — TheForge tracks/window/work/stats-adapt/DESIGN.md, round 2 DESIGN2.md): how far the learner
has come in this language, read only. **The board** (Sonic 12-17: board A, no left list) — a head line, then six
tiles (`stats_board.Board`), each a section's one figure; a press folds them into the rail and opens that section's
slab under it (Esc, Back, ‹ and ✕ give the board back, never close the window). The order: How far → the milestone and
achievements → Titles → Hours → Words & cards → Piyo. The figures are `app.services.stats.read`'s, on a worker; this
only draws them.

**Banked** (round 3, Sonic 12-17: "so it feels instant and then updates"): the tab paints the last figures kept
(`stats.banked`, one small file) at once, reads again on a worker, then W4 (the words you needed, the slow part) on its
own, and redraws only the sections whose figures changed (`KEYS`): an equal read draws nothing. Each read is banked.

**Never without the window's counts** (STATS-WAITS): *New / episode* and *Lines you follow* are the window's live
numbers, asked for after the first frame. Until they are in nothing is read or banked — the last good figures stand, or
*Reading…* —, and the page reads as they come (`_heard_numbers`), and once more when they change.

Built the first time its tab shows (`shell.mount_stats`), never on the first frame's path. It reads when shown (again
once REREAD_S has passed) and when the window's language changes (`set_language`): never another language's figures,
nor an older read's that answered late.
"""
import math
import time

from PyQt6 import sip
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from app import theme
from app.qt import bridge, rows, strings, style, tooltip
from app.qt import stats_parts as parts
from app.qt.stats_board import ROW
from app.services import window_idle

FOLLOW_MS = 1000                # after the last ✓ of a burst: one read (what a ✓ moves in sight has moved at the press)
REREAD_S = 2.0                  # shown again: read again, once this long after the last read
# The figures each section (its slab and its tile) reads: a read redraws a section only when one of them changed
KEYS = {"overview": ("known", "made", "hours", "current", "month", "milestones", "library", "passed"),
        "achievements": ("known", "month", "hours", "titles", "sweep", "made", "piyo_history", "reach", "today",
                         "current"),
        "media": ("titles", "then_now", "current"),
        "hours": ("hours", "hours_finished", "titles", "ukai", "month", "kept_since", "known"),
        "words": ("known", "made", "month", "needed", "titles", "hours"),
        "piyo": ("piyo", "piyo_keeping", "piyo_history", "today", "month"),
        "jlpt": ("jlpt",)}
# The sections, in order: How far, the milestone, then the board's row (`stats_board.ROW`, its one place)
SECTIONS = ("overview", "achievements") + tuple(key for key in ROW if key in KEYS)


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
        self.hours = {}
        self.hover = None
        self.bird = None                                  # round 5 A: Surasura's bird at the line's end (`set_perch`)
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(strings.STATS_CHART_NAME)

    def sizeHint(self):
        return QSize(640, 220)

    PERCH = 40                  # round 5 A: the column right of the plot the bird stands in (nothing runs under it)

    def set_perch(self, on):
        """Round 5 A (DESIGN5 § 2): the bird stands on today's point in place of the ring, in a column of its own."""
        from app.qt.stats_road import bird
        if on and self.bird is None:
            self.bird = bird(28, self)
            self.bird.setVisible(False)
        elif not on and self.bird is not None:
            self.bird.deleteLater()
            self.bird = None
        self._place_bird()
        self.update()

    def _place_bird(self):
        if self.bird is None:
            return
        self.bird.setVisible(bool(self.months))
        if self.months:
            pt = self._point(len(self.months) - 1)
            self.bird.move(round(pt.x() - self.bird.width() / 2 + self.bird.bird * 0.3),
                           round(pt.y() - self.bird.height() / 2))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_bird()

    def set_data(self, months, marks, hours=None):
        """`hours` (round 3, the board's How far): the hours a month, as bars behind the line (no axis of their own;
        a bar's month and hours in the line's tooltip)."""
        self.months = [list(m) for m in months]
        self.marks = [list(m) for m in marks]
        self.hours = {m: float(h or 0) for m, h in (hours or ())}
        self.hover = None
        self.setToolTip("")
        self.setAccessibleDescription("; ".join(self.tip(i) for i in range(len(self.months))))
        self._place_bird()
        self.update()

    # --- reading it ------------------------------------------------------------------------------------------- #
    def top(self):
        """The y axis' top: the tallest month rounded up so its thirds are round figures."""
        high = max((v for _m, v in self.months), default=0)
        if high <= 0:
            return 3
        unit = 3 * 10 ** max(0, int(math.log10(high)) - 1)
        return int(math.ceil(high / unit) * unit)

    def _small(self):
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, self.font().pointSizeF() * 0.85))
        return small

    def _plot(self):
        right = self.PERCH if self.bird is not None else 6
        left = max(self.LEFT, QFontMetricsF(self._small()).horizontalAdvance(_n(self.top())) + 10)    # its widest figure
        return QRectF(left, self.TOP, max(1.0, self.width() - left - right), max(1.0, self.height() - self.TOP - 9))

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
            tip = strings.STATS_CHART_TIP.format(month=name, n=_n(value))
        else:
            tip = strings.STATS_CHART_TIP_GAIN.format(month=name, n=_n(value), gain=_n(value - self.months[i - 1][1]))
        if self.hours.get(month):
            tip += "\n" + strings.STATS_CHART_HOURS_TIP.format(month=name, h=self.hours[month])
        return tip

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
        p.setFont(self._small())
        top = self.top()
        for k in range(4):                                # the grid at thirds, its figures on the left
            y = plot.bottom() - plot.height() * k / 3
            p.setPen(QPen(rows.c("line-hi" if k == 0 else "line"), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(rows.c("ink-dim"))
            p.drawText(QRectF(0, y - 8, plot.left() - 8, 16), int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                       _n(round(top * k / 3)))
        if not self.months:
            p.end()
            return
        points = [self._point(i) for i in range(len(self.months))]
        tallest = max((self.hours.get(m, 0.0) for m, _v in self.months), default=0.0)
        if tallest > 0:                                   # round 3: the hours a month behind the line, 45 % high at most
            n = len(self.months)
            slot = plot.width() / max(1, n - 1) if n > 1 else plot.width()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rows.c("accent-wash"))
            for i, (m, _v) in enumerate(self.months):
                h = self.hours.get(m, 0.0)
                if h <= 0:
                    continue
                bar = plot.height() * 0.45 * h / tallest
                w = max(2.0, slot * 0.55)
                x = min(max(points[i].x() - w / 2, plot.left()), plot.right() - w)
                p.drawRoundedRect(QRectF(x, plot.bottom() - bar, w, bar), 2, 2)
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
        if self.bird is None:
            stone(p, points[-1], size("stats-stone") * 1.6, "ring", 7)     # today: the window's ring (A: the bird)
        if self.hover is not None:
            pt = points[self.hover]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rows.c("ink"))
            p.drawEllipse(pt, 3.5, 3.5)
        p.end()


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
        return self.answer_from(self.figures)

    @staticmethod
    def answer_from(figures):
        total = (figures.get("known") or {}).get("total") or 0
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


class Sections(dict):
    """The sections made so far, by key. `sections[key]` makes one at its first opening, with the figures the page has
    by then (SOONER-WINDOW: all seven were made and filled at the page's first open, which shows none of them);
    walking them, `in` and `get` meet only those made."""

    def __init__(self, page):
        super().__init__()
        self.page = page

    def __missing__(self, key):
        self[key] = slab = self.page._made(key)
        return slab


class StatsPage(QWidget):
    def __init__(self, shell, language, parent=None):
        super().__init__(parent)
        self.setObjectName("statspage")
        self.shell = shell
        self.language = language
        self.figures = None                               # the figures as last drawn (None: not read yet)
        self.banked_figures = None                        # the figures the bank holds (written or read)
        self.landed = 0                                   # the last read landed in full (`reads`' number)
        self.reads = 0                                    # reads asked: only the newest answer is drawn
        self.read_at = 0.0
        self.marked = float("-inf")                       # when a word was last marked, or its mark taken back
        self.counts = None                                # the version of the window's counts in the last read
        self.waits = False                                # a read was asked before they were in: made as they come
        self.keeps = True                                 # the last read had them: banked (none to be had: shown only)
        self.draws = 0                                    # figures drawn (a read that changed nothing draws nothing)
        self.drawn = {}                                   # section -> times it was drawn (a read redraws the changed)
        self.painted_at = None                            # seconds from the page's making to its first figures
        self.made_at = time.perf_counter()
        self.open_key = None                              # the board's open section (None: the board)
        right = QVBoxLayout(self)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        # --- the rail: a section open under it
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
        # --- the page: a head line, then the board (or the open section's slab)
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("settingsscroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        parts.frame.RoomBar.give(self.scroll)
        self.body = style.styled(QWidget(self.scroll), "settingsbody")
        outer = QHBoxLayout(self.body)
        outer.addStretch(1)
        self.column = QWidget(self.body)
        for still in (self.body, self.column):            # a new height paints only what it gained (as Settings')
            still.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
        outer.addWidget(self.column, 100)
        outer.addStretch(1)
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
        self.column_box.addWidget(self.board)
        from app.qt.stats_ach import AchievementsSection
        from app.qt.stats_figures import HoursSection, WordsSection
        from app.qt.stats_media import MediaSection
        from app.qt.stats_jlpt import JlptSection
        from app.qt.stats_piyo import PiyoSection
        self.kinds = {"overview": OverviewSection, "achievements": AchievementsSection, "media": MediaSection,
                      "hours": HoursSection, "words": WordsSection, "piyo": PiyoSection, "jlpt": JlptSection}
        self.sections = Sections(self)
        self.board.c_covers.opened.connect(self._open_title)
        self.board.level_opened.connect(self._open_level)
        self.column_box.addStretch(1)
        self.scroll.setWidget(self.body)
        right.addWidget(self.scroll, 1)
        self.section = "overview"
        self._follow = QTimer(self)
        self._follow.setSingleShot(True)
        self._follow.setInterval(FOLLOW_MS)
        self._follow.timeout.connect(self._follow_now)
        heard = getattr(shell, "bridge", None)
        if heard is not None and hasattr(heard, "stats_banked"):       # (a test's stand-in window may have none)
            heard.words_marked.connect(self._heard_marked)
            heard.stats_banked.connect(self._banked)
            heard.numbers_moved.connect(self._heard_numbers)
        self._row()
        self._apply_sizes()
        self._blank()
        self._from_bank()

    def _made(self, key):
        """`key`'s section, hidden, its figures drawn: above the column's stretch, as every one before it."""
        slab = self.kinds[key](SECTIONS.index(key) % 2 == 1, self.column)
        slab.setVisible(False)
        self.column_box.insertWidget(self.column_box.count() - 1, slab)
        if key == "jlpt":
            slab.page = self
        elif key == "hours":
            slab.covers.opened.connect(self._open_title)
            slab.speed.connect(self.open_speed)
        slab.show_figures(self.figures or {})
        return slab

    def _row(self):
        """The board's row and the rail for this language: JLPT only for Japanese (YARDSTICK)."""
        keys = [key for key in SECTIONS if key != "jlpt" or self.language == "ja"]
        self.board.set_row(keys)
        for key, entry in self.rail.entries.items():
            parts.show(entry, key in keys)          # vet: ok — the rail's seven entries over the row's six keys
        if self.open_key is not None and self.open_key not in keys:
            self.close_section()

    def _apply_sizes(self):
        f = parts.f()
        _top, side, _bottom = theme.SPACING["settings-main"]
        top, bottom = theme.SPACING["settings-slab-gap"], 4          # one screen at 100 and 125 % (DESIGN2 § 1.4)
        self.body.layout().setContentsMargins(round(side * f), round(top * f), round(side * f), round(bottom * f))
        self.rail_row.layout().setContentsMargins(round(side * f), round(top * f), round(side * f), 0)
        self.rail.setMaximumWidth(parts.size("settings-column-max"))
        self.head.layout().setSpacing(round(10 * f))
        self._column_width()
        self.column_box.setSpacing(round(10 * f))

    def restyle(self):
        """Another text size (the window's `set_look`): the page's own sizes, and the words fitted by measure again."""
        from app.qt.stats_road import NextRoad
        self._apply_sizes()
        for slab in self.sections.values():
            slab.restyle()
        self.board.restyle()
        for road in self.findChildren(NextRoad):
            road._lay(True)
        self.rail.restyle()

    def _column_width(self):
        """The board's column is wider (1,160) than a slab's (960: round 1's, so nothing in it is redrawn)."""
        self.column.setMaximumWidth(parts.size("stats-board" if self.open_key is None else "settings-column-max"))

    def answer_of(self, section):
        """A section's one figure (a tile's and the rail's): a pure read of what's drawn, or, until the section is
        made, of the figures it will draw — by the section's own rule either way (`answer_from`)."""
        try:
            slab = self.sections.get(section)
            return slab.answer() if slab is not None else self.kinds[section].answer_from(self.figures or {})
        except Exception:                                 # noqa: BLE001 — a hover never stops the page
            return ""

    # --- the board ----------------------------------------------------------------------------------------------- #
    def open_section(self, key):
        """A tile or a rail entry pressed: the board folds into the rail, `key`'s slab opens under it (the window's
        router closes the rail on Esc and Back: `close_section`)."""
        if key not in SECTIONS or (key == "jlpt" and self.language != "ja"):
            return
        if not self.registered:
            register = getattr(self.shell, "register_overlay", None)
            if register is not None:
                register(self.rail)                       # Esc and Back close it (the router), never bound here
            self.registered = True
        first = self.open_key is None
        opened = self.sections[key]                       # (its first opening makes it)
        self.open_key = key
        self.section = key
        if first:
            self.board.setVisible(False)
            self.head.setVisible(False)
            self.rail_row.setVisible(True)
            self.rail.setVisible(True)
        for slab in self.sections.values():
            parts.show(slab, slab is opened)
        self.rail.set_figures(self.answer_of)
        self.rail.light(key)
        self._column_width()
        self.scroll.verticalScrollBar().setValue(0)
        entry = self.rail.entries.get(key)
        if first and entry is not None and self.board.tiles.get(key) is not None and self.board.tiles[key].hasFocus():
            entry.setFocus(Qt.FocusReason.TabFocusReason)

    go_to = open_section

    def _open_title(self, key):
        """A cover pressed (Hours' finished, the board's Titles): Titles opened with that title picked."""
        self.open_section("media")
        if key:
            try:
                self.sections["media"].pick(key)
            except Exception:                             # noqa: BLE001 — a title filtered out: Titles as it is
                pass

    def _open_level(self, level):
        """A level's bar pressed on the JLPT tile: its section at that level (the tile keeps its own)."""
        self.open_section("jlpt")
        self.sections["jlpt"].set_level(level)

    def open_speed(self):
        """Reading's 📖 pressed (round 4): Settings at *Reading speed* (`logic.selection.chars_per_minute`, the setting
        the reading hours come from: `stats._hours_reader` → `word_selection.file_hours`)."""
        opener = getattr(self.shell, "open_setting", None)
        if opener is not None:
            opener("chars_per_minute")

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

    # --- reading ------------------------------------------------------------------------------------------------ #
    def _from_bank(self):
        """The last figures kept, drawn at once (the window's thread: one small file read); the read follows."""
        from app.services import stats
        try:
            figures = stats.banked(self.language)
        except Exception:                                 # noqa: BLE001 — no bank: the read draws it
            figures = None
        if figures:
            self._show(self.language, self.reads, figures)
            self.banked_figures = self.figures

    def showEvent(self, event):
        super().showEvent(event)
        if self.reads == 0 or time.monotonic() - self.read_at >= REREAD_S:
            self.read()

    def _heard_marked(self, language):
        if language == self.language:
            self.follow()

    def follow(self):
        """A word was marked, or its mark taken back (here, on a word card, in the journey): one read once the burst is
        over — out of sight, at the next open."""
        self.marked = time.monotonic()
        self._owe()

    def _heard_numbers(self, told):
        """The window's counts landed or changed: the read that waited for them, now; else one once they rest, unless
        the last read had them — out of sight, at the next open. `told`: their language (None: whichever waits, there
        are none to come)."""
        if told not in (None, self.language):
            return
        if self.waits:
            if self.isVisible():
                self.read()
        elif self._counts_version() != self.counts:
            self._owe()

    def _owe(self):
        self.read_at = float("-inf")
        self._follow.start()

    def _counts_version(self):
        from app.services import stats
        return stats.numbers_version(getattr(getattr(self.shell, "services", None), "writer", None))

    def _counts_to_come(self, services):
        """Whether the window's counts for this language are still on their way (never where there is no library)."""
        from app.services import stats
        writer = getattr(services, "writer", None)
        if writer is None:
            switching = getattr(services, "switching", None)
            return switching is not None and switching()
        return not stats.numbers_in(writer, self.language)

    def _follow_now(self):
        if not self.isVisible():
            return
        banking = getattr(getattr(self.shell, "services", None), "banking", None)
        if self.landed < self.reads or (banking is not None and banking()):
            self._follow.start()                          # one under way can't know this ✓: one more once it is in,
        else:                                             # never a second beside it (at 20,000 files a read is long)
            self.read()

    def levels_marked(self, levels):
        """A ✓ in the JLPT section, or its Undo: the tile's and the rail's figure move with the section's own count."""
        self.marked = time.monotonic()
        if self.figures is None:
            return
        self.figures = dict(self.figures, jlpt=[list(level) for level in levels])
        self.board.show_figures(self.figures, self.answer_of, ["jlpt"])
        self.rail.set_figures(self.answer_of)

    def _banked(self, told):
        """A Generate or a known-words sync landed and its figures are banked (`Services._rebank_stats`): drawn while
        the page is in sight — the read is done, none is made here — and the JLPT section's own lists read again. Out
        of sight: read at the next open. Figures read before the last ✓ never stand over what the page knows of it: one
        read has both. `told`: (the language, when their read began, the version of the counts it had — None: there
        were none, nothing is banked and the page reads for itself)."""
        language, began, *counts = told
        if language != self.language:
            return
        if not self.isVisible():
            self.read_at = float("-inf")
            return
        if began <= self.marked:
            self.follow()
            return
        if counts and counts[0] != self._counts_version():
            self._owe()
            return
        from app.services import stats
        figures = stats.banked(language)
        if not figures:
            return
        if figures.get("jlpt") is None:
            figures["jlpt"] = (self.figures or {}).get("jlpt")
        self.reads += 1                                   # (an older read still under way draws nothing)
        self._show(language, self.reads, figures)
        self.landed, self.banked_figures = self.reads, self.figures
        self.counts, self.waits, self.keeps = self._counts_version(), False, True
        self._follow.stop()                               # (the counts' change that began it is in it)
        jlpt = self.sections.get("jlpt")
        if jlpt is not None and jlpt.isVisible():
            jlpt.load()

    def read(self):
        """Everything but W4 on a worker, drawn where it changed and banked; then W4 alone (`_read_needed`). Not before
        the window's counts are in (`_heard_numbers`)."""
        from app.services import stats
        language = self.language
        self.waits = self._counts_to_come(getattr(self.shell, "services", None))
        if self.waits:
            self.read_at = float("-inf")
            return
        self._follow.stop()                               # (what it was owed for is in this one)
        self.counts = self._counts_version()              # (before the counts: a change meanwhile is one more read)
        self.reads += 1
        asked = self.reads
        self.read_at = time.monotonic()
        settings = _settings(self.shell)
        writer = getattr(getattr(self.shell, "services", None), "writer", None)
        numbers = stats.live_numbers(writer, language)
        self.keeps = stats.counted(numbers) or getattr(writer, "numbers", None) is None
        kept = {}                                         # KnownWord.json's entries, for W4's read: parsed once a read

        def work():
            return stats.plain(stats.read(language, None, None, settings, None, numbers, needed_too=False, kept=kept))

        bridge.run_in_worker(work,
                             then=lambda figures: self._alive() and self._read_back(language, asked, figures, kept),
                             failed=lambda info: self._alive() and self._failed(asked, info))

    def _read_back(self, language, asked, figures, kept):
        if language != self.language or asked != self.reads:
            return
        figures["needed"] = (self.figures or {}).get("needed") or []      # W4 kept as drawn until its own read
        figures["jlpt"] = (self.figures or {}).get("jlpt")                # the JLPT tile's too (read beside W4)
        self._show(language, asked, figures)
        self._read_needed(language, asked, kept)

    def _read_needed(self, language, asked, kept):
        from app.services import stats
        settings = _settings(self.shell)
        writes = self._jlpt_writes()

        def work():                                       # (the levels first: the library's counts they read are W4's)
            levels = stats.jlpt_levels(language, settings, kept=kept)
            needed = stats.read_needed(language, None, settings, entries=kept.pop("entries", None),
                                       counts=kept.pop("counts", None))
            return stats.plain(needed), stats.plain(levels)

        bridge.run_in_worker(work,
                             then=lambda got: self._alive() and self._needed_back(language, asked, *got, writes=writes),
                             failed=lambda _info: self._alive() and self._bank(language, asked), tier=window_idle.T1)

    def _jlpt_writes(self):
        """The ✓s made in the JLPT section (none before it is made: a ✓ there needs it open)."""
        jlpt = self.sections.get("jlpt")
        return jlpt.writes if jlpt is not None else 0

    def _needed_back(self, language, asked, needed, jlpt=None, writes=None):
        if language != self.language or asked != self.reads or self.figures is None:
            return
        if writes is not None and writes != self._jlpt_writes():
            jlpt = self.figures.get("jlpt")               # a ✓ since this read began: as it stands (its read follows)
        if needed != self.figures.get("needed") or jlpt != self.figures.get("jlpt"):
            self._show(language, asked, dict(self.figures, needed=needed, jlpt=jlpt))
        self._bank(language, asked)

    def _bank(self, language, asked):
        """The figures drawn, kept for the next open (on a worker)."""
        from app.services import stats
        if language != self.language or asked != self.reads or not self.figures:
            return
        self.landed = asked                               # this read has landed in full (its W4 step done or failed)
        figures = self.figures
        if not self.keeps or figures == self.banked_figures:
            return                                        # made without counts, or in the bank already (S19)
        self.banked_figures = figures
        bridge.run_in_worker(lambda: stats.bank(language, figures))

    def _alive(self):
        return not sip.isdeleted(self)

    def _failed(self, asked, info):
        if asked == self.reads:
            self.landed = asked                           # (over: the next one waits for nothing)
            self.status.setText(strings.STATS_READ_FAILED.format(why=info[0]))
            self.status.setVisible(True)
            if self.since.text() == strings.STATS_READING:
                self.since.setText("")                    # never "Reading…" under the failure

    def set_language(self, language):
        """The window's language changed: never the old one's figures under the new one's read."""
        if language == self.language:
            return
        self.language = language
        self.figures = self.banked_figures = None
        self.reads += 1                                   # (one under way draws nothing, and nothing waits for it)
        self.landed = self.reads
        self._follow.stop()
        self._row()
        self._blank()
        self._from_bank()
        self.read()

    def _blank(self):
        lang = strings.LANGUAGE_NAMES.get(self.language, self.language)
        self.eyebrow.setText(strings.STATS_YOUR.format(language=lang))
        self.since.setText(strings.STATS_READING)
        self.status.setVisible(False)
        for slab in self.sections.values():
            slab.show_figures({})
        self.board.show_figures({}, self.answer_of)
        self.rail.set_figures(self.answer_of)

    def changed(self, figures):
        """The sections whose figures differ from those drawn (all of them on the first draw)."""
        if self.figures is None:
            return list(SECTIONS)
        moved = {k for k in set(figures) | set(self.figures) if figures.get(k) != self.figures.get(k)}
        return [key for key in SECTIONS if moved.intersection(KEYS[key])]

    def _show(self, language, asked, figures):
        if language != self.language or asked != self.reads:
            return                                        # an older read, or another language's
        self.status.setVisible(False)
        if figures == self.figures:
            return                                        # nothing changed: nothing drawn again (the review's 5)
        from app.services import stats
        keys = self.changed(figures)
        self.figures = figures
        self.draws += 1
        if self.painted_at is None:
            self.painted_at = time.perf_counter() - self.made_at
        months = (figures.get("known") or {}).get("months") or []
        from app.services import achievements
        from app.qt.stats_board import greeting
        parts.set_text(self.since, greeting(figures, achievements.read(figures)))       # round 5: Surasura talking
        self.head_why.set_about(strings.STATS_SECTIONS_NAME, strings.STATS_HEAD_WHY + (
            "\n" + strings.STATS_HEAD_SINCE.format(month=stats.month_name(months[0][0])) if months else ""))
        with parts.one_pass(self.board):                  # (a tile's words, its strip, its row: laid out once, not each)
            for key in [key for key in keys if key in self.sections]:       # (one not made yet draws them when it is)
                self.sections[key].show_figures(figures)
                self.drawn[key] = self.drawn.get(key, 0) + 1
            self.board.show_figures(figures, self.answer_of, keys)
        self.rail.set_figures(self.answer_of)
