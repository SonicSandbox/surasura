"""The Stats tab (Sonic's feature 1, 2026-12-13; a main tab after the user's mock, 2026-12-17): how far the learner has
come in this language, read only. A side menu like Settings' (each section once it is built: Overview now) beside the
section shown. The figures are `app.services.stats.read`'s, on a worker; this only draws them.

Built the first time its tab shows (`shell.mount_stats`), never on the first frame's path. It reads when shown (again
once REREAD_S has passed, so a Generate or a card made since shows) and when the window's language changes
(`set_language`): never another language's figures, nor an older read's that answered late.
"""
import math
import time

from PyQt6 import sip
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                             QWidget)

from app.qt import bridge, rows, strings, style
from app.qt import stats_parts as parts

REREAD_S = 2.0                  # shown again: read again, once this long after the last read
SECTIONS = ("overview", "media", "hours", "words", "piyo", "achievements")    # the side menu's sections, in order
CARD_GOES = ("words", "hours", "words", "piyo")          # where each Overview card's link goes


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
        self.setAccessibleName(strings.STATS_CHART)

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
        return QRectF(self.LEFT, self.TOP, max(1.0, self.width() - self.LEFT - 6), max(1.0, self.height() - self.TOP - 1))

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
        area = QPainterPath(line)
        area.lineTo(QPointF(points[-1].x(), plot.bottom()))
        area.lineTo(QPointF(points[0].x(), plot.bottom()))
        area.closeSubpath()
        wash = QColor(rows.c("accent"))
        wash.setAlphaF(0.10)
        p.fillPath(area, wash)
        p.setPen(QPen(rows.c("accent"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(line)
        at = {m: i for i, (m, _v) in enumerate(self.months)}
        for month, tier in self.dots():                   # the milestones: a dot, its figure above
            i = at.get(month)
            if i is None:
                continue
            pt = points[i]
            p.setPen(QPen(rows.c("content"), 2))
            p.setBrush(rows.c("accent-2"))
            p.drawEllipse(pt, 6, 6)
            p.setPen(rows.c("ink"))
            words = strings.STATS_CHART_MARK.format(n=_n(tier))
            w = p.fontMetrics().horizontalAdvance(words) + 4
            left = min(max(pt.x() - w / 2, plot.left()), plot.right() - w)
            p.drawText(QRectF(left, pt.y() - 26, w, 16), int(Qt.AlignmentFlag.AlignCenter), words)
        if self.hover is not None:
            pt = points[self.hover]
            p.setPen(QPen(rows.c("content"), 2))
            p.setBrush(rows.c("accent"))
            p.drawEllipse(pt, 4.5, 4.5)


def _month(month):
    from app.services import stats
    return stats.month_name(month)


class _Card(QWidget):
    """One of Overview's four: its name, its figure and a line under it."""

    def __init__(self, tip, parent=None):
        super().__init__(parent)
        style.styled(self, "settingsslab")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setToolTip(tip)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        self.label = style.styled(QLabel("", self), "statscardlabel")
        self.value = style.styled(QLabel("", self), "statscardvalue")
        self.sub = style.styled(QLabel("", self), "statscardsub")
        self.sub.setWordWrap(True)
        for w in (self.label, self.value, self.sub):
            lay.addWidget(w)
        lay.addStretch(1)
        self.link = None

    def link_to(self, section, go):
        """A link under the figure to the section that says more of it."""
        self.link = QPushButton(strings.STATS_CARD_LINK.format(section=section).replace("&", "&&"), self)
        self.link.setProperty("kind", "link")
        self.link.setToolTip(strings.STATS_CARD_LINK_TIP.format(section=section))
        self.link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.link.clicked.connect(go)
        self.layout().insertWidget(3, self.link, 0, Qt.AlignmentFlag.AlignLeft)

    def show_figure(self, label, value, sub="", up=False):
        self.label.setText(label)
        self.value.setText(value)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))
        if self.sub.property("tone") != ("up" if up else ""):
            self.sub.setProperty("tone", "up" if up else "")
            self.sub.style().unpolish(self.sub)
            self.sub.style().polish(self.sub)
        self.setAccessibleName(strings.STATS_CARD_NAME.format(label=label, value=value))


class StatsPage(QWidget):
    def __init__(self, shell, language, parent=None):
        super().__init__(parent)
        self.setObjectName("statspage")
        self.shell = shell
        self.language = language
        self.figures = None                               # the figures as last drawn (None: not read yet)
        self.reads = 0                                    # reads asked: only the newest answer is drawn
        self.read_at = 0.0
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        # --- the side menu
        rail = style.styled(QWidget(self), "settingsnav")
        rail.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rail.setAccessibleName(strings.STATS_SECTIONS_NAME)
        rail.setFixedWidth(220)
        nav = QVBoxLayout(rail)
        nav.setContentsMargins(14, 20, 14, 20)
        nav.setSpacing(2)
        self.nav = {}
        for section in SECTIONS:
            b = QPushButton(strings.STATS_SECTIONS[section].replace("&", "&&"), rail)   # "&" shown, no mnemonic
            b.setObjectName("settingsnavitem")
            b.setProperty("kind", "stats")                # the lit one marked plainly (the user, 2026-12-17)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(strings.STATS_SECTIONS[section])
            b.clicked.connect(lambda _c=False, s=section: self.go_to(s))
            self.nav[section] = b
            nav.addWidget(b)
        nav.addStretch(1)
        note = style.styled(QLabel(strings.STATS_RAIL_NOTE, rail), "statsnote")
        note.setWordWrap(True)
        nav.addWidget(note)
        line.addWidget(rail)
        line.addWidget(style.separator(self, vertical=True))
        # --- the section shown
        scroll = QScrollArea(self)
        scroll.setObjectName("settingsscroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        body = style.styled(QWidget(scroll), "statsbody")
        body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        scroll.setWidget(body)
        line.addWidget(scroll, 1)
        box = QVBoxLayout(body)
        box.setContentsMargins(30, 26, 30, 40)
        box.setSpacing(18)
        self.status = style.styled(QLabel("", body), "statsstatus")
        self.status.setVisible(False)
        box.addWidget(self.status)
        from app.qt.stats_figures import HoursSection, WordsSection
        from app.qt.stats_media import MediaSection
        from app.qt.stats_ach import AchievementsSection
        from app.qt.stats_piyo import PiyoSection
        self.scroll = scroll
        self.overview = self._build_overview(body)
        self.sections = {"overview": self.overview, "media": MediaSection(body), "hours": HoursSection(body),
                         "words": WordsSection(body), "piyo": PiyoSection(body),
                         "achievements": AchievementsSection(body)}
        self.sections["achievements"].go.connect(self.go_to)
        for w in self.sections.values():                  # one shown at a time (never a stack: its height is the
            box.addWidget(w)                              # tallest section's, and Overview would scroll past its end)
        box.addStretch(1)
        self.go_to("overview")
        self._blank()

    def _build_overview(self, parent):
        page = QWidget(parent)
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(22)
        head = QVBoxLayout()
        head.setSpacing(4)
        self.eyebrow = style.styled(QLabel("", page), "statseyebrow")
        self.hero = style.styled(QLabel("", page), "statshero")
        self.hero.setWordWrap(True)
        self.hero_sub = style.styled(QLabel("", page), "statsherosub")
        for w in (self.eyebrow, self.hero, self.hero_sub):
            head.addWidget(w)
        box.addLayout(head)
        grid = QGridLayout()
        grid.setSpacing(14)
        self.cards = [_Card(tip, page) for tip in (strings.STATS_KNOWN_TIP, strings.STATS_HOURS_TIP,
                                                   strings.STATS_MADE_TIP, strings.STATS_PIYO_TIP)]
        for k, card in enumerate(self.cards):
            goes = CARD_GOES[k]
            if goes in SECTIONS:                          # a link only to a section that is there
                card.link_to(strings.STATS_SECTIONS[goes], lambda _c=False, s=goes: self.go_to(s))
            grid.addWidget(card, 0, k)
            grid.setColumnStretch(k, 1)
        box.addLayout(grid)
        slab = style.styled(QWidget(page), "settingsslab")
        slab.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        inner = QVBoxLayout(slab)
        inner.setContentsMargins(18, 16, 18, 14)
        inner.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(style.styled(QLabel(strings.STATS_CHART, slab), "statsh2"))
        top.addStretch(1)
        top.addWidget(style.styled(QLabel(strings.STATS_CHART_HELP, slab), "statsnote"))
        inner.addLayout(top)
        self.chart = KnownChart(slab)
        inner.addWidget(self.chart)
        self.chart_span = style.styled(QLabel("", slab), "statsnote")
        self.chart_span.setContentsMargins(KnownChart.LEFT, 0, 0, 0)
        inner.addWidget(self.chart_span)
        self.chart_empty = style.styled(QLabel(strings.STATS_CHART_EMPTY, slab), "statsnote")
        self.chart_empty.setWordWrap(True)
        inner.addWidget(self.chart_empty)
        box.addWidget(slab)
        pair = QHBoxLayout()
        pair.setSpacing(16)
        easy, easy_box = parts.slab(page)
        top = QHBoxLayout()
        top.addWidget(parts.label(strings.STATS_EASY, "statsh2", easy))
        top.addStretch(1)
        self.all_media = QPushButton(strings.STATS_ALL_MEDIA, easy)
        self.all_media.setProperty("kind", "link")
        self.all_media.setToolTip(strings.STATS_ALL_MEDIA_TIP)
        self.all_media.setCursor(Qt.CursorShape.PointingHandCursor)
        self.all_media.clicked.connect(lambda: self.go_to("media"))
        top.addWidget(self.all_media)
        easy_box.addLayout(top)
        self.easy_rows = []
        for _ in range(3):
            row = QWidget(easy)
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 8, 0, 0)
            names = QVBoxLayout()
            names.setSpacing(1)
            title = parts.label("", "statscardvalue2", row)
            sub = parts.label("", "statscardlabel", row)
            names.addWidget(title)
            names.addWidget(sub)
            line.addLayout(names, 1)
            badge = parts.label("", "statsbadge", row)
            line.addWidget(badge)
            easy_box.addWidget(row)
            self.easy_rows.append((row, title, sub, badge))
        self.easy_none = parts.label(strings.STATS_EASY_NONE, "statsnote", easy, wrap=True)
        easy_box.addWidget(self.easy_none)
        easy_box.addStretch(1)
        pair.addWidget(easy, 3)
        from app.qt.stats_ach import CloseList
        close, close_box = parts.slab(page)
        top = QHBoxLayout()
        top.addWidget(parts.label(strings.STATS_CLOSE, "statsh2", close))
        top.addStretch(1)
        self.all_ach = QPushButton(strings.STATS_ALL_ACH, close)
        self.all_ach.setProperty("kind", "link")
        self.all_ach.setToolTip(strings.STATS_ALL_ACH_TIP)
        self.all_ach.setCursor(Qt.CursorShape.PointingHandCursor)
        self.all_ach.clicked.connect(lambda: self.go_to("achievements"))
        top.addWidget(self.all_ach)
        close_box.addLayout(top)
        self.close = CloseList(close)
        close_box.addWidget(self.close)
        close_box.addStretch(1)
        pair.addWidget(close, 2)
        box.addLayout(pair)
        return page

    def _show_easy(self, titles):
        from app.services import stats
        from app.qt.stats_media import per_episode
        easy = stats.sort_titles([t for t in titles if t.get("status") == "current" and t.get("new") is not None],
                                 "easiest")[:3]
        for k, (row, title, sub, badge) in enumerate(self.easy_rows):
            row.setVisible(k < len(easy))
            if k >= len(easy):
                continue
            t = easy[k]
            title.setText(t["title"])
            sub.setText(strings.STATS_KINDS.get(t.get("kind"), ""))
            ready = t.get("ready") or 0
            badge.setText(strings.STATS_EASY_READY.format(n=ready) if ready else
                          strings.STATS_EASY_NEW.format(n=per_episode(t["new"])))
            badge.setProperty("tone", "ready" if ready else "")
            badge.style().unpolish(badge)
            badge.style().polish(badge)
        self.easy_none.setVisible(not easy)

    # --- the side menu ------------------------------------------------------------------------------------------ #
    def go_to(self, section):
        """Show `section` (its menu item lit), from its top."""
        was = next((b for b in self.nav.values() if b.hasFocus()), None)
        self.nav[section].setChecked(True)
        if was is not None:                               # the keyboard's ring follows: never on another section
            self.nav[section].setFocus(Qt.FocusReason.OtherFocusReason)
        for key, w in self.sections.items():
            w.setVisible(key == section)
        self.section = section
        self.scroll.verticalScrollBar().setValue(0)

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
            if self.figures is None:
                self.hero.setVisible(False)               # never "Reading…" under the line that says it failed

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
        self.hero.setText(strings.STATS_READING)
        self.hero.setVisible(True)
        self.hero_sub.setVisible(False)
        for card, label in zip(self.cards, (strings.STATS_KNOWN, strings.STATS_HOURS, strings.STATS_MADE,
                                            strings.STATS_PIYO)):
            card.show_figure(label, "–")
        self.chart.set_data([], [])
        self.chart.setVisible(False)
        self.chart_span.setVisible(False)
        self.chart_empty.setVisible(False)
        self.status.setVisible(False)
        self._show_easy([])
        self.easy_none.setVisible(False)
        self.close.show_close([])
        self.close.none.setVisible(False)
        for key in SECTIONS[1:]:
            self.sections[key].show_figures({})

    def _show(self, language, asked, figures):
        if language != self.language or asked != self.reads:
            return                                        # an older read, or another language's
        from app.services import stats
        self.figures = figures
        self.status.setVisible(False)
        self.hero.setVisible(True)
        known, made, hours = figures["known"], figures["made"], figures["hours"]
        month = figures.get("month")
        lang = strings.LANGUAGE_NAMES.get(self.language, self.language)
        months = known.get("months") or []
        self.eyebrow.setText(strings.STATS_SINCE.format(language=lang, since=stats.month_name(months[0][0]))
                             if months else strings.STATS_YOUR.format(language=lang))
        current = figures.get("current") or {}
        if current.get("pct") is None:
            self.hero.setText(strings.STATS_HERO_NONE)
            self.hero_sub.setVisible(False)
        else:
            self.hero.setText(strings.STATS_HERO.format(pct=int(current["pct"])))     # down: never 100 % short of it
            titles = current.get("titles") or 0
            self.hero_sub.setText(strings.STATS_HERO_SUB_ONE if titles == 1 else strings.STATS_HERO_SUB.format(n=titles))
            self.hero_sub.setVisible(True)
        # the four cards
        if known.get("total") or months:
            gain = stats.this_month(known, month, running=True)
            self.cards[0].show_figure(strings.STATS_KNOWN, _n(known["total"]),
                                      strings.STATS_GAIN.format(n=_n(gain)) if gain > 0 else "", up=gain > 0)
        else:
            self.cards[0].show_figure(strings.STATS_KNOWN, strings.STATS_NONE_YET)
        if hours.get("total"):
            self.cards[1].show_figure(strings.STATS_HOURS, strings.STATS_HOURS_VALUE.format(h=float(hours["total"])),
                                      strings.STATS_HOURS_FINISHED.format(h=float(figures.get("hours_finished") or 0)))
        else:
            self.cards[1].show_figure(strings.STATS_HOURS, strings.STATS_NONE_YET)
        if made.get("total"):
            now = stats.this_month(made, month)
            self.cards[2].show_figure(strings.STATS_MADE, _n(made["total"]),
                                      strings.STATS_MONTH_MADE.format(n=_n(now)) if now else "")
        else:
            self.cards[2].show_figure(strings.STATS_MADE, strings.STATS_NONE_YET)
        self._show_piyo(figures)
        self._show_easy(figures.get("titles") or [])
        for key in SECTIONS[1:]:
            self.sections[key].show_figures(figures)
        from app.services import achievements
        self.close.show_close(achievements.closest(self.sections["achievements"].all, 3))
        # the chart
        self.chart.set_data(months, figures.get("milestones") or [])
        self.chart.setVisible(bool(months))
        self.chart_span.setText(strings.STATS_SPAN.format(first=stats.month_name(months[0][0]),
                                                          last=stats.month_name(months[-1][0])) if months else "")
        self.chart_span.setVisible(len(months) > 1)
        self.chart_empty.setVisible(not months)

    def _show_piyo(self, figures):
        piyo = figures.get("piyo") or {}
        card = self.cards[3]
        if not figures.get("piyo_keeping", True):
            card.show_figure(strings.STATS_PIYO, strings.STATS_PIYO_OFF, strings.STATS_PIYO_OFF_SUB)
            return
        if not piyo.get("rounds"):
            card.show_figure(strings.STATS_PIYO, strings.STATS_PIYO_NOT_YET, strings.STATS_PIYO_NOT_YET_SUB)
            return
        lately = piyo.get("lately") or {}
        sub = strings.STATS_PIYO_LATELY.format(right=lately.get("right", 0), of=lately["of"]) if lately.get("of") else ""
        days = piyo.get("days_in_a_row") or 0
        if days > 0:
            card.show_figure(strings.STATS_PIYO_STREAK, strings.STATS_DAY if days == 1 else
                             strings.STATS_DAYS.format(n=days), sub)
        else:
            card.show_figure(strings.STATS_PIYO, parts.plural(strings.STATS_ROUNDS, piyo["rounds"]).format(n=piyo["rounds"]), sub)
