"""The Stats tab's Piyo (the user's mock, 2026-12-17, its skills chart from direction C): how practice with Piyo is
going in this language — the streak, the last five weeks, a level per skill (click one for its week), right answers a
week by kind and what trips you up. From `practice_rounds.progress(detail=True)` and the rules beside `stats.read`
(`piyo_mode`, `calendar`, `weekly`, `skill_week`); this only draws them. Rounds not kept: its own word, never "not
yet"."""
import math
from datetime import date

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from app.qt import rows, strings
from app.qt.stats_figures import Bar, _Cards
from app.qt.stats_parts import Chips, label, n, plural, slab

SKILL_ORDER = ("recognition", "reading", "conversation", "output", "writing")
NOT_A_CORNER = ("review",)      # Piyo × Fluent's reviews (FSRS) are a level of their own, never a skill on the chart


def skills_of(levels):
    """The chart's corners: the five skills, then any other Piyo reports a level for (Piyo × Fluent's listening), in
    its order; reviews never a corner."""
    return list(SKILL_ORDER) + [s for s in levels or {} if s not in SKILL_ORDER and s not in NOT_A_CORNER]


def skill_name(skill):
    return strings.STATS_SKILL_NAMES.get(skill, skill.capitalize())


class Calendar(QWidget):
    """Five weeks, a square a day, brighter with more answers; today ringed; days to come left empty."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cells = []
        self.today = None
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(300, 170)

    def set_cells(self, cells, today):
        self.cells = [list(c) for c in cells]
        self.today = today
        self.setAccessibleDescription("; ".join(self.tip(i) for i, c in enumerate(self.cells) if not c[2]))
        self.update()

    def _geometry(self):
        side = min(self.width() / 7, self.height() / 5)
        return side, 4.0

    def index_at(self, pos):
        side, _gap = self._geometry()
        if side <= 0:
            return None
        col, row = int(pos.x() // side), int(pos.y() // side)
        i = row * 7 + col
        return i if 0 <= col < 7 and 0 <= row < 5 and i < len(self.cells) else None

    def tip(self, i):
        day, answers, _later = self.cells[i]
        if day == self.today:
            return plural(strings.STATS_DAY_TIP_TODAY, answers).format(n=answers)
        d = date.fromisoformat(day)
        from app.services import stats
        day = strings.STATS_DAY_NAME.format(weekday=strings.STATS_WEEKDAYS[d.weekday()], day=d.day,
                                            month=stats.MONTHS[d.month - 1])
        return plural(strings.STATS_DAY_TIP, answers).format(day=day, n=answers)

    def mouseMoveEvent(self, event):
        i = self.index_at(event.position())
        self.setToolTip(self.tip(i) if i is not None and not self.cells[i][2] else "")
        super().mouseMoveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        side, gap = self._geometry()
        most = max((c[1] for c in self.cells), default=0)
        for i, (day, answers, later) in enumerate(self.cells):
            r = QRectF((i % 7) * side + gap / 2, (i // 7) * side + gap / 2, side - gap, side - gap)
            if later:
                p.setPen(QPen(rows.c("line"), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
            else:
                p.setPen(Qt.PenStyle.NoPen)
                if answers <= 0:
                    p.setBrush(rows.c("raised"))
                else:                                     # three brightnesses: a third of the busiest day each
                    step = min(2, int(3 * answers / (most + 1)))
                    c = QColor(rows.c("accent" if step == 2 else "accent-deep"))
                    if step == 0:
                        c.setAlphaF(0.55)
                    p.setBrush(c)
            p.drawRoundedRect(r, 5, 5)
            if day == self.today:
                p.setPen(QPen(rows.c("ring"), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), 6, 6)


class SkillsChart(QWidget):
    """A pentagon, a corner a skill, its level (0–5) out from the middle; the picked skill's corner dotted."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.levels = {}
        self.skills = list(SKILL_ORDER)
        self.picked = None
        self.setMinimumHeight(240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(340, 240)

    def set_levels(self, levels, picked):
        self.levels = dict(levels)
        self.skills = skills_of(self.levels)
        self.picked = picked
        self.setAccessibleDescription(strings.STATS_SKILLS_CHART.format(levels=", ".join(
            strings.STATS_SKILL_LINE.format(skill=skill_name(k), level=self.levels.get(k, 0))
            for k in self.skills)))
        self.update()

    def _angle(self, k):
        return -math.pi / 2 + 2 * math.pi * k / len(self.skills)

    def _corner(self, k, share):
        """A corner's point at `share` of the way out. The shape fits between a label's line above it and one below
        (the font's own height, so a bigger text size never runs into the chips under the chart, 2026-12-17)."""
        line = self.fontMetrics().height()
        top, bottom = line + 8, line + 10
        low = max(math.sin(self._angle(j)) for j in range(len(self.skills)))       # how far the lowest corner reaches
        radius = max(10.0, min(self.width() / 2 - 70, (self.height() - top - bottom) / (1 + low)))
        a = self._angle(k)
        return QPointF(self.width() / 2 + radius * share * math.cos(a), top + radius + radius * share * math.sin(a))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for share, colour in ((1.0, "line-hi"), (0.6, "line")):
            p.setPen(QPen(rows.c(colour), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolygon(QPolygonF([self._corner(k, share) for k in range(len(self.skills))]))
        shape = QPainterPath()
        pts = [self._corner(k, max(0.04, self.levels.get(s, 0) / 5)) for k, s in enumerate(self.skills)]
        shape.addPolygon(QPolygonF(pts + pts[:1]))
        wash = QColor(rows.c("accent"))
        wash.setAlphaF(0.16)
        p.fillPath(shape, wash)
        p.setPen(QPen(rows.c("accent"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(shape)
        p.setPen(rows.c("ink-dim"))
        for k, skill in enumerate(self.skills):
            name = skill_name(skill)
            at = self._corner(k, 1.0)
            w = p.fontMetrics().horizontalAdvance(name) + 6
            line = p.fontMetrics().height()
            x = at.x() - w / 2 if abs(at.x() - self.width() / 2) < 4 else (at.x() + 8 if at.x() > self.width() / 2
                                                                           else at.x() - w - 8)
            up = math.sin(self._angle(k))
            y = at.y() - line - 4 if up < -0.9 else (at.y() + 4 if up > 0.3 else at.y() - line / 2)
            p.drawText(QRectF(x, y, w, line), int(Qt.AlignmentFlag.AlignCenter), name)
        if self.picked in self.skills:
            pt = pts[self.skills.index(self.picked)]
            p.setPen(QPen(rows.c("content"), 2))
            p.setBrush(rows.c("accent"))
            p.drawEllipse(pt, 5, 5)


class PiyoSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.skill = "reading"
        self.progress = {}
        self.today = None
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(22)
        top = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(4)
        names.addWidget(label(strings.STATS_PIYO_HEAD, "statshero", self))
        self.sub = label("", "statsherosub", self, wrap=True)
        names.addWidget(self.sub)
        top.addLayout(names, 1)
        self.pill = label("", "statspill", self)
        self.pill.setToolTip(strings.STATS_PIYO_PILL_TIP)
        top.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignBottom)
        box.addLayout(top)
        self.empty, empty_box = slab(self)
        self.empty_head = label(strings.STATS_PIYO_NONE_HEAD, "statsh2", self.empty)
        self.empty_text = label(strings.STATS_PIYO_NONE_TEXT, "statsherosub", self.empty, wrap=True)
        empty_box.addWidget(self.empty_head)
        empty_box.addWidget(self.empty_text)
        self.empty.setMaximumWidth(680)
        box.addWidget(self.empty)
        self.body = QWidget(self)
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(22)
        self.cards = _Cards(self.body)
        body.addWidget(self.cards)
        line = QHBoxLayout()
        line.setSpacing(16)
        cal, cal_box = slab(self.body)
        head = QHBoxLayout()
        head.addWidget(label(strings.STATS_CALENDAR, "statsh2", cal))
        head.addStretch(1)
        head.addWidget(label(strings.STATS_CALENDAR_HELP, "statsnote", cal))
        cal_box.addLayout(head)
        days = QHBoxLayout()
        days.setSpacing(0)
        for d in strings.STATS_WEEKDAYS:
            x = label(d, "statsnote", cal)
            x.setAlignment(Qt.AlignmentFlag.AlignCenter)
            days.addWidget(x, 1)
        cal_box.addLayout(days)
        self.calendar = Calendar(cal)
        self.calendar.setAccessibleName(strings.STATS_CALENDAR)
        cal_box.addWidget(self.calendar, 1)
        line.addWidget(cal, 1)
        skills, skills_box = slab(self.body)
        head = QHBoxLayout()
        head.addWidget(label(strings.STATS_SKILLS, "statsh2", skills))
        head.addStretch(1)
        head.addWidget(label(strings.STATS_SKILLS_HELP, "statsnote", skills))
        skills_box.addLayout(head)
        self.chart = SkillsChart(skills)
        self.chart.setAccessibleName(strings.STATS_SKILLS)
        skills_box.addWidget(self.chart)
        self.chips = Chips(None, skills)
        self.chip_skills = []
        self._skill_chips(list(SKILL_ORDER))
        self.chips.picked.connect(self._picked)
        skills_box.addSpacing(10)                         # the chips clear of the chart's bottom names
        skills_box.addWidget(self.chips, 0, Qt.AlignmentFlag.AlignHCenter)
        self.skill_line = label("", "statsherosub", skills, wrap=True)
        self.skill_line.setAlignment(Qt.AlignmentFlag.AlignCenter)
        skills_box.addWidget(self.skill_line)
        self.light = label("", "statsherosub", skills, wrap=True)
        skills_box.addWidget(self.light)
        line.addWidget(skills, 1)
        body.addLayout(line)
        line = QHBoxLayout()
        line.setSpacing(16)
        weekly, weekly_box = slab(self.body)
        weekly_box.addWidget(label(strings.STATS_WEEKLY, "statsh2", weekly))
        self.weeks = QGridLayout()
        self.weeks.setHorizontalSpacing(18)
        self.weeks.setVerticalSpacing(8)
        weekly_box.addLayout(self.weeks)
        self.week_cells = []
        self.weekly_none = label(strings.STATS_WEEKLY_NONE, "statsnote", weekly, wrap=True)
        weekly_box.addWidget(self.weekly_none)
        weekly_box.addStretch(1)
        line.addWidget(weekly, 3)
        trips, self.trips_box = slab(self.body)
        self.trips_box.addWidget(label(strings.STATS_TRIPS, "statsh2", trips))
        self.trip_rows = []
        self.trips_none = label(strings.STATS_TRIPS_NONE, "statsnote", trips, wrap=True)
        self.trips_box.addWidget(self.trips_none)
        self.trips_box.addStretch(1)
        self.trips_slab = trips
        line.addWidget(trips, 2)
        body.addLayout(line)
        box.addWidget(self.body)

    def _skill_chips(self, skills):
        """A chip a corner of the chart: made again only when the skills change."""
        if skills == self.chip_skills:
            return
        self.chip_skills = list(skills)
        if self.skill not in skills:
            self.skill = "reading"
        self.chips.set_chips([(k, skill_name(k), strings.STATS_SKILL_TIP.format(skill=skill_name(k)))
                              for k in skills], self.skill)

    def _picked(self, skill):
        self.skill = skill
        self.chart.set_levels(self.progress.get("levels") or {}, skill)
        self._skill_line()

    def _skill_line(self):
        from app.services import stats
        levels = self.progress.get("levels") or {}
        line = strings.STATS_SKILL_LINE.format(skill=skill_name(self.skill),
                                               level=levels.get(self.skill, 0))
        if self.today is None:
            self.skill_line.setText(line)
            return
        keys = stats.week_keys(self.today)
        accuracy = self.progress.get("accuracy") or {}
        now = stats.skill_week(accuracy, self.skill, keys[-1])
        then = stats.skill_week(accuracy, self.skill, keys[0])
        if now is None:
            self.skill_line.setText(strings.STATS_SKILL_NO_WEEK.format(line=line))
        elif then is None:
            self.skill_line.setText(strings.STATS_SKILL_WEEK.format(line=line, now=int(now)))
        else:
            self.skill_line.setText(strings.STATS_SKILL_WEEKS.format(line=line, now=int(now), then=int(then)))

    def show_figures(self, figures):
        from app.services import stats
        keeping = figures.get("piyo_keeping", True)
        self.progress = figures.get("piyo") or {}
        today = figures.get("today")
        self.today = date.fromisoformat(today) if today else None
        mode = "off" if not keeping else stats.piyo_mode(self.progress)
        self.mode = mode
        self.sub.setText(strings.STATS_PIYO_SUBS[mode])
        self.pill.setText(strings.STATS_PIYO_PILLS[mode])
        self.pill.setProperty("tone", mode)
        self.pill.style().unpolish(self.pill)
        self.pill.style().polish(self.pill)
        self.empty.setVisible(mode in ("none", "off"))
        self.empty_text.setText(strings.STATS_PIYO_OFF_TEXT if mode == "off" else strings.STATS_PIYO_NONE_TEXT)
        self.body.setVisible(mode in ("full", "light"))
        if mode not in ("full", "light"):
            return
        p = self.progress
        lately = p.get("lately") or {}
        self.cards.show_cards([
            (strings.STATS_DAYS_IN_A_ROW, n(p.get("days_in_a_row") or 0), strings.STATS_DAYS_SUB),
            (strings.STATS_ROUNDS_KEPT, n(p.get("rounds") or 0), strings.STATS_LAST_90),
            (strings.STATS_ANSWERS, n(p.get("answers") or 0), strings.STATS_LAST_90),
            (strings.STATS_LATELY_RIGHT, strings.STATS_LATELY_VALUE.format(right=lately.get("right", 0),
                                                                           of=lately.get("of", 0))
             if lately.get("of") else "–", strings.STATS_NEWEST)])
        if self.today is not None:
            self.calendar.set_cells(stats.calendar(p.get("days") or {}, self.today), self.today.isoformat())
        full = mode == "full"
        for w in (self.chart, self.chips, self.skill_line):
            w.setVisible(full)
        self.light.setVisible(not full)
        self.light.setText(strings.STATS_SKILLS_LIGHT.format(level=(p.get("levels") or {}).get("recognition", 0)))
        self._skill_chips(skills_of(p.get("levels")))
        self.chart.set_levels(p.get("levels") or {}, self.skill)
        self._skill_line()
        self._show_weekly(stats.weekly(p.get("accuracy") or {}, self.today) if self.today else [])
        self._show_trips(p.get("patterns") or [])

    def _show_weekly(self, rows_):
        for w in self.week_cells:
            self.weeks.removeWidget(w)                    # (its grid sits in a slab: out of it by hand)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.week_cells = []
        if rows_:
            for col, words in enumerate(strings.STATS_WEEK_COLUMNS):
                self._cell(words, "statscardlabel", 0, col)
        for r, (kind, weeks) in enumerate(rows_, start=1):
            self._cell(strings.STATS_KIND_NAMES.get(kind, kind.capitalize()), "statscardvalue2", r, 0)
            for col, pct in enumerate(weeks, start=1):
                cell = self._cell("—" if pct is None else strings.STATS_PCT.format(pct=int(pct)), "statsweek", r, col)
                cell.setProperty("tone", "" if pct is None else ("good" if pct >= 80 else
                                                                  ("plain" if pct >= 60 else "low")))
                cell.style().unpolish(cell)
                cell.style().polish(cell)
        self.weekly_none.setVisible(not rows_)

    def _cell(self, words, name, r, col):
        w = label(words, name, self)
        self.weeks.addWidget(w, r, col)
        self.week_cells.append(w)
        return w

    def _show_trips(self, patterns):
        for parts in self.trip_rows:
            for w in parts:
                self.trips_box.removeWidget(w)
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.trip_rows = []
        most = max((pt.get("mistakes") or 0 for pt in patterns), default=1) or 1
        for k, pt in enumerate(patterns):
            row = QWidget(self.trips_slab)
            box = QVBoxLayout(row)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(5)
            line = QHBoxLayout()
            line.addWidget(label(strings.STATS_CATEGORY_NAMES.get(pt.get("category"), str(pt.get("category"))),
                                 "statscardvalue2", row))
            line.addStretch(1)
            m = pt.get("mistakes") or 0
            line.addWidget(label(strings.STATS_TRIPS_ONE if m == 1 else strings.STATS_TRIPS_N.format(n=m),
                                 "statsnote", row))
            box.addLayout(line)
            bar = Bar("warn", 8, row)
            bar.set_share(m / most)
            box.addWidget(bar)
            self.trips_box.insertWidget(1 + k, row)
            self.trip_rows.append((row,))
        self.trips_none.setVisible(not patterns)
