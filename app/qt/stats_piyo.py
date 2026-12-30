"""The Stats tab's Piyo (PR 990's section; redrawn in the design language by STATS-ADAPT, 2026-12-17): how
practice with Piyo is going in this language — the last five weeks as its picture, each skill's level as five stones
beside it, the streak and answers in the readout, and right answers a week and what trips you up behind the fold. From
`practice_rounds.progress(detail=True)` and the rules beside `stats.read` (`piyo_mode`, `calendar`, `weekly`,
`skill_week`); this only draws them. Piyo's jade gem before its question is the page's one Houseki touch. Rounds not
kept: its own word, never "not yet"."""
from datetime import date

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from app.qt import rows, strings, tooltip
from app.qt import settings_controls as sc
from app.qt.stats_parts import (BarRows, Beside, Readout, Slab, label, n, plural, px, set_text, show, size, stone)

SKILL_ORDER = ("recognition", "reading", "conversation", "output", "writing")
NOT_A_SKILL = ("review",)       # Piyo × Fluent's reviews (FSRS) are a level of their own, never a skill here


def skills_of(levels):
    """The skills shown: the five, then any other Piyo reports a level for (Piyo × Fluent's listening), in its order;
    reviews never."""
    return list(SKILL_ORDER) + [s for s in levels or {} if s not in SKILL_ORDER and s not in NOT_A_SKILL]


def skill_name(skill):
    return strings.STATS_SKILL_NAMES.get(skill, skill.capitalize())


class Calendar(QWidget):
    """Five weeks, a cut a day: a day with answers filled (brighter with more), today's edge the window's ring; days
    to come only outlined."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cells = []
        self.today = None
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def _side(self):
        return size("stats-cell") + px(6)

    def sizeHint(self):
        return QSize(7 * self._side(), 5 * self._side())

    def minimumSizeHint(self):
        return self.sizeHint()

    def set_cells(self, cells, today):
        cells = [list(c) for c in cells]
        if (cells, today) == (self.cells, self.today):
            return
        self.cells = cells
        self.today = today
        self.setAccessibleDescription("; ".join(self.tip(i) for i, c in enumerate(self.cells) if not c[2]))
        self.update()

    def index_at(self, pos):
        side = self._side()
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
        side = self._side()
        gap = px(6)
        radius = px(7)
        most = max((c[1] for c in self.cells), default=0)
        for i, (day, answers, later) in enumerate(self.cells):
            r = QRectF((i % 7) * side + gap / 2, (i // 7) * side + gap / 2, side - gap, side - gap)
            if later:
                p.setPen(QPen(rows.c("line"), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
            elif answers <= 0:
                sc.paint_cut(p, r, radius)
            else:                                         # two brightnesses: the busier half of the days the accent
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(rows.c("accent" if 2 * answers > most else "accent-deep"))
                p.drawRoundedRect(r, radius, radius)
            if day == self.today:
                p.setPen(QPen(rows.c("ring"), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(-1, -1, 1, 1), radius + 1, radius + 1)
        p.end()


class Stones(QWidget):
    """A skill's level as five stones on a short string: cut up to its level, rock after."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.level = 0
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(5 * size("stats-stone") + 4 * px(8), size("stats-stone"))

    def set_level(self, level):
        level = max(0, min(5, int(level or 0)))
        if level != self.level:
            self.level = level
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        h = size("stats-stone")
        step = h + px(8)
        y = self.height() / 2
        p.setPen(QPen(rows.c("line-hi"), 1))
        p.drawLine(QPointF(h / 2, y), QPointF(h / 2 + 4 * step, y))
        for k in range(5):
            stone(p, QPointF(h / 2 + k * step, y), h * 1.45, "cut" if k < self.level else "rock", 11 + k)
        p.end()


class PiyoSection(Slab):
    """*How is practice with Piyo going?*"""

    def __init__(self, tint, parent=None):
        super().__init__("piyo", tint, parent, gem="piyo", face="piyo")
        self.progress = {}
        self.today = None
        self.mode = None
        self.tag = label("", "statstag", self.head)
        self.tag.setToolTip(strings.STATS_PIYO_PILL_TIP)
        self.tag_why = tooltip.AboutMark(strings.HELP_MARK, self.head)
        self.aside.addWidget(self.tag, 0, Qt.AlignmentFlag.AlignVCenter)
        self.aside.addWidget(self.tag_why, 0, Qt.AlignmentFlag.AlignVCenter)
        self.empty = label("", "settingsstate", self.inner, wrap=True)
        self.body.addWidget(self.empty)
        self.main = QWidget(self.inner)
        main = QVBoxLayout(self.main)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(px(22))
        cal = QWidget(self)
        cbox = QVBoxLayout(cal)
        cbox.setContentsMargins(0, 0, 0, 0)
        cbox.setSpacing(px(8))
        cbox.addWidget(label(strings.STATS_CALENDAR, "statshead", cal))
        days = QHBoxLayout()
        days.setSpacing(0)
        self.calendar = Calendar(cal)
        self.calendar.setAccessibleName(strings.STATS_CALENDAR)
        self.weekday_heads = []
        for d in strings.STATS_WEEKDAYS:
            x = label(d, "statsfig", cal)
            x.setAlignment(Qt.AlignmentFlag.AlignCenter)
            days.addWidget(x)
            self.weekday_heads.append(x)
        days.addStretch(1)
        cbox.addLayout(days)
        cbox.addWidget(self.calendar)
        cbox.addStretch(1)
        side = QWidget(self)
        sbox = QVBoxLayout(side)
        sbox.setContentsMargins(0, 0, 0, 0)
        sbox.setSpacing(px(14))
        sbox.addWidget(label(strings.STATS_SKILLS, "statshead", side))
        self.skill_grid = QGridLayout()
        self.skill_grid.setHorizontalSpacing(px(14))
        self.skill_grid.setVerticalSpacing(px(14))
        sbox.addLayout(self.skill_grid)
        sbox.addStretch(1)
        self.skill_rows = {}
        self.beside = Beside(cal, side, self.main)
        main.addWidget(self.beside)
        self.readout = Readout(3, self.main)
        main.addWidget(self.readout)
        self.body.addWidget(self.main)
        # the fold: right answers a week, what trips you up, the rounds kept
        self.fold_box.addWidget(label(strings.STATS_WEEKLY, "statshead", self.fold))
        self.weeks = QGridLayout()
        self.weeks.setHorizontalSpacing(px(26))
        self.weeks.setVerticalSpacing(px(8))
        self.fold_box.addLayout(self.weeks)
        self.week_cells = []
        self.weekly_none = label(strings.STATS_WEEKLY_NONE, "settingsstate", self.fold, wrap=True)
        self.fold_box.addWidget(self.weekly_none)
        self.fold_box.addSpacing(px(8))
        self.fold_box.addWidget(label(strings.STATS_TRIPS, "statshead", self.fold))
        self.trips = BarRows(self.fold, name_w=200)
        self.fold_box.addWidget(self.trips)
        self.trips_none = label(strings.STATS_TRIPS_NONE, "settingsstate", self.fold, wrap=True)
        self.fold_box.addWidget(self.trips_none)
        self.fold_box.addSpacing(px(8))
        kept = QHBoxLayout()
        kept.addWidget(label(strings.STATS_ROUNDS_KEPT_ROW, "statsname", self.fold))
        kept.addStretch(1)
        self.kept = label("", "statsfig", self.fold)
        kept.addWidget(self.kept)
        self.fold_box.addLayout(kept)
        self.folded.connect(lambda opened: opened and self._show_fold())
        self.restyle()

    def restyle(self):
        super().restyle()
        if hasattr(self, "calendar"):
            for x in self.weekday_heads:
                x.setFixedWidth(self.calendar._side())
            self.calendar.updateGeometry()

    def answer(self):
        return self.answer_from({"piyo": self.progress})

    @staticmethod
    def answer_from(figures):
        days = (figures.get("piyo") or {}).get("days_in_a_row") or 0
        return plural(strings.STATS_ANSWER["piyo"], days).format(n=days) if days else ""

    def _skills(self, levels):
        """A row a skill (name · five stones · *3 of 5*), made only for a skill not shown yet."""
        light = self.mode == "light"
        want = [k for k in skills_of(levels) if not light or (levels or {}).get(k)]
        for k, parts in self.skill_rows.items():
            for w in parts:
                show(w, k in want)                        # vet: ok — at most five skills, a list of five
        for k in want:
            if k in self.skill_rows:
                continue
            r = len(self.skill_rows)
            name = label(skill_name(k), "statsname", self)
            stones_ = Stones(self)
            fig = label("", "statsfig", self)
            fig.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.skill_grid.addWidget(name, r, 0)
            self.skill_grid.addWidget(stones_, r, 1, Qt.AlignmentFlag.AlignVCenter)
            self.skill_grid.addWidget(fig, r, 2)
            self.skill_rows[k] = (name, stones_, fig)
        for k in want:
            name, stones_, fig = self.skill_rows[k]
            level = (levels or {}).get(k, 0)
            stones_.set_level(level)
            set_text(fig, strings.STATS_SKILL_LEVEL.format(level=level))
            tip = self._skill_tip(k, level)
            for w in (name, stones_, fig):
                if w.toolTip() != tip:
                    w.setToolTip(tip)
            stones_.setAccessibleName(strings.STATS_SKILL_STONES.format(skill=skill_name(k), level=level))

    def _skill_tip(self, skill, level):
        from app.services import stats
        line = strings.STATS_SKILL_LINE.format(skill=skill_name(skill), level=level)
        if self.today is None:
            return line
        keys = stats.week_keys(self.today)
        accuracy = self.progress.get("accuracy") or {}
        now = stats.skill_week(accuracy, skill, keys[-1])
        then = stats.skill_week(accuracy, skill, keys[0])
        if now is None:
            return strings.STATS_SKILL_NO_WEEK.format(line=line)
        if then is None:
            return strings.STATS_SKILL_WEEK.format(line=line, now=int(now))
        return strings.STATS_SKILL_WEEKS.format(line=line, now=int(now), then=int(then))

    def show_figures(self, figures):
        from app.services import stats
        keeping = figures.get("piyo_keeping", True)
        self.progress = figures.get("piyo") or {}
        today = figures.get("today")
        self.today = date.fromisoformat(today) if today else None
        mode = "off" if not keeping else stats.piyo_mode(self.progress)
        self.mode = mode
        set_text(self.tag, strings.STATS_PIYO_PILLS[mode])
        show(self.tag, figures)
        self.tag_why.set_about(strings.STATS_PIYO_PILLS[mode], strings.STATS_PIYO_TAG_WHY.get(mode, ""))
        working = mode in ("full", "light")
        set_text(self.empty, strings.STATS_PIYO_OFF_TEXT if mode == "off" else strings.STATS_PIYO_NONE_STATE)
        show(self.empty, figures and not working)
        show(self.main, working)
        p = self.progress
        self.set_fold(3 if working else 0)
        if not working:
            return
        lately = p.get("lately") or {}
        days = p.get("days_in_a_row") or 0
        self.readout.set_cells([
            (plural(strings.ACH_PIYO_DAYS, days).format(n=days), strings.STATS_IN_A_ROW + " · " + strings.STATS_DAYS_SUB
             if days else strings.STATS_IN_A_ROW),
            (strings.STATS_LATELY_VALUE.format(right=lately.get("right", 0), of=lately.get("of", 0))
             if lately.get("of") else "–", strings.STATS_LATELY),
            (n(p.get("answers") or 0), strings.STATS_ANSWERS_90)])
        if self.today is not None:
            self.calendar.set_cells(stats.calendar(p.get("days") or {}, self.today), self.today.isoformat())
        self._skills(p.get("levels") or {})
        if self.opened:
            self._show_fold()

    def _show_fold(self):
        from app.services import stats
        p = self.progress or {}
        self._show_weekly(stats.weekly(p.get("accuracy") or {}, self.today) if self.today else [])
        patterns = p.get("patterns") or []
        most = max((pt.get("mistakes") or 0 for pt in patterns), default=1) or 1
        self.trips.show_rows([(strings.STATS_CATEGORY_NAMES.get(pt.get("category"), str(pt.get("category"))),
                               (pt.get("mistakes") or 0) / most,
                               strings.STATS_TRIPS_ONE if pt.get("mistakes") == 1 else
                               strings.STATS_TRIPS_N.format(n=pt.get("mistakes") or 0)) for pt in patterns])
        show(self.trips_none, not patterns)
        set_text(self.kept, n(p.get("rounds") or 0))

    def _show_weekly(self, rows_):
        for w in self.week_cells:
            self.weeks.removeWidget(w)                    # (its grid sits in a slab: out of it by hand)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.week_cells = []
        if rows_:
            for col, words in enumerate(strings.STATS_WEEK_COLUMNS):
                self._cell(words, "statsfig", 0, col)
        for r, (kind, weeks) in enumerate(rows_, start=1):
            self._cell(strings.STATS_KIND_NAMES.get(kind, kind.capitalize()), "statsname", r, 0)
            for col, pct in enumerate(weeks, start=1):
                self._cell("—" if pct is None else strings.STATS_PCT.format(pct=int(pct)),
                           "statsfaint" if pct is None else "statsname", r, col)
        show(self.weekly_none, not rows_)

    def _cell(self, words, name, r, col):
        w = label(words, name, self.fold)
        self.weeks.addWidget(w, r, col)
        self.week_cells.append(w)
        return w
