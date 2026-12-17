"""The Stats tab's Achievements (Mattias's section, #990; redrawn in the design language by STATS-ADAPT, 2026-12-17;
Sonic 12-17: the ring, the road and *Close to unlocking* kept, the badges behind a fold): the ring to the next
known-words milestone with its forecast and the nearest achievements beside it, the road so far as the window's stones
on a string (cut = reached, ring = today, rock = next), and every achievement behind the fold, a line each. Rules in
`app.services.achievements`; this only draws them. Counted from what you have now: an achievement can go away."""
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from app import theme
from app.qt import rows, strings, style, tooltip
from app.qt.stats_parts import Bar, Slab, label, n, plural, px, set_text, show, size, stone

ROAD_MOST = 8                   # stones on the road: the start, the newest ones, today and the next


def ach_words(a):
    """An achievement -> (its name, what it asks, its state's words, its mark)."""
    from app.services import stats
    need = n(a["need"])
    if a["kind"] == "finished" and a["need"] == 1:
        name, desc = strings.ACH_FIRST_FINISH
    else:
        name = strings.ACH_NAMES[a["kind"]].format(need=need)
        desc = strings.ACH_DESCS[a["kind"]].format(need=need)
    if a["earned"]:
        state = stats.month_name(a["month"]) if a["month"] else strings.ACH_EARNED_UNDATED
        mark = strings.ACH_MARK_RARE if a["rare"] else strings.ACH_MARK_EARNED
    else:
        state = strings.ACH_PROGRESS.format(have=n(_whole(a["have"])), need=need)
        mark = strings.ACH_MARK_PCT.format(pct=int(100 * a["have"] / a["need"]) if a["need"] else 0)
    return name, desc, state, mark


def _whole(v):
    return int(v) if isinstance(v, float) else v


class Ring(QWidget):
    """The share of the way to the next milestone, as an arc; its figure and words are labels inside."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.share = 0.0
        self.setFixedSize(size("stats-ring"), size("stats-ring"))
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addStretch(1)
        self.now = label("", "settingsfigure", self)
        self.words = label(strings.ACH_RING_WORDS, "settingsfigurecaption", self)
        for w in (self.now, self.words):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(w)
        box.addStretch(1)

    def set_ring(self, now, share, name):
        set_text(self.now, now)
        share = max(0.0, min(1.0, share))
        if share != self.share:
            self.share = share
            self.update()
        self.setAccessibleName(name)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = px(10)
        r = QRectF(self.rect()).adjusted(w, w, -w, -w)
        p.setPen(QPen(rows.c("accent-wash"), w))
        p.drawEllipse(r)
        if self.share > 0:
            p.setPen(QPen(rows.c("accent"), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, 90 * 16, -int(360 * 16 * self.share))
        p.end()


class _Dot(QWidget):
    """A step's stone on the road (a label above it, one under it): 'cut' reached · 'ring' today · 'rock' next."""

    def __init__(self, state, seed, parent=None):
        super().__init__(parent)
        self.state, self.seed = state, seed
        self.setFixedHeight(size("settings-route-stone"))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event):
        if not self.state:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        stone(p, QPointF(self.width() / 2, self.height() / 2), self.height(), self.state, self.seed)
        p.end()


class Road(QWidget):
    """*Your road so far*: a step a stone on one string — its name above, its month under."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(strings.STATS_ROAD_NAME)
        self.line = QHBoxLayout(self)
        self.line.setContentsMargins(0, 0, 0, 0)
        self.line.setSpacing(0)
        self.steps = []
        self.made = None

    def show_road(self, steps):
        """[(name, when, state, tip)] — made again only when they changed."""
        steps = [tuple(s) for s in steps]
        if steps == self.made:
            return
        self.made = steps
        for w in self.steps:
            self.line.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.steps = []
        for k, (name, when, state, tip) in enumerate(steps):
            w = QWidget(self)
            box = QVBoxLayout(w)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(px(6))
            top = label(name, "statsname" if state else "statsfaint", w)
            under = label(when, "statsfig", w)
            for x in (top, under):
                x.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            w.dot = _Dot(state, 21 + k, w)
            box.addWidget(top)
            box.addWidget(w.dot)
            box.addWidget(under)
            w.setToolTip(tip)
            w.setAccessibleName(strings.ACH_NAME.format(name=name, state=when))
            self.line.addWidget(w, 1)
            self.steps.append(w)
        self.update()

    def paintEvent(self, _event):
        """The string from the first stone's centre to the last's, behind them; dashed past today."""
        stones_ = [w for w in self.steps if w.dot.state]
        if len(stones_) < 2:
            return
        p = QPainter(self)
        y = stones_[0].y() + stones_[0].dot.y() + stones_[0].dot.height() / 2
        today = next((w for w in stones_ if w.dot.state == "ring"), stones_[-1])
        x0 = stones_[0].geometry().center().x()
        x1 = today.geometry().center().x()
        x2 = stones_[-1].geometry().center().x()
        p.setPen(QPen(style.qcolor(theme.ROW_COLOURS["string"]), 1))
        p.drawLine(QPointF(x0, y), QPointF(x1, y))
        if x2 > x1:
            p.setPen(QPen(style.qcolor(theme.ROW_COLOURS["string"]), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x1, y), QPointF(x2, y))
        p.end()


class CloseList(QWidget):
    """The nearest achievements not yet earned: a name, how far, a bar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(px(12))
        self.rows = []
        self.made = None
        self.none = label(strings.STATS_CLOSE_NONE, "settingsstate", self, wrap=True)
        self.box.addWidget(self.none)

    def show_close(self, close):
        made = [(a["kind"], a["need"], a["have"]) for a in close]
        if made == self.made:
            return
        self.made = made
        for r in self.rows:
            self.box.removeWidget(r)
            r.hide()
            r.setParent(None)
            r.deleteLater()
        self.rows = []
        for k, a in enumerate(close):
            name, desc, state, _mark = ach_words(a)
            row = QWidget(self)
            box = QVBoxLayout(row)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(px(6))
            line = QHBoxLayout()
            line.addWidget(label(name, "statsname", row))
            line.addStretch(1)
            line.addWidget(label(state, "statsfig", row))
            box.addLayout(line)
            bar = Bar(6, row)
            bar.set_share(a["have"] / a["need"] if a["need"] else 0)
            box.addWidget(bar)
            row.setToolTip(desc)
            row.setAccessibleName(strings.ACH_NAME.format(name=name, state=state))
            self.box.insertWidget(k, row)
            self.rows.append(row)
        show(self.none, not close)


class _Badge(QWidget):
    """An achievement, a line: its stone (cut = earned, rock = not yet), its name, and at the right its month or how
    far; what it asks in its tooltip."""

    def __init__(self, a, parent=None):
        super().__init__(parent)
        name, desc, state, _mark = ach_words(a)
        if a["earned"] and a["rare"]:
            state = f"{state} · {strings.STATS_ACH_RARE}"
        self.earned = a["earned"]
        self.ach = a
        line = QHBoxLayout(self)
        line.setContentsMargins(px(26), 0, 0, 0)
        line.setSpacing(px(8))
        line.addWidget(label(name, "statsname" if a["earned"] else "statsdim", self))
        line.addStretch(1)
        line.addWidget(label(state, "statsfig", self))
        self.setFixedHeight(px(30))
        self.setToolTip(strings.STATS_ACH_ROW_TIP.format(desc=desc, state=state))
        self.setAccessibleName(strings.ACH_NAME.format(name=name, state=state))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        h = size("stats-stone")
        stone(p, QPointF(px(9), self.height() / 2), h * 1.45, "cut" if self.earned else "rock",
              31 + (self.ach.get("need") or 0) % 17)
        p.end()


class AchievementsSection(Slab):
    """*What's your next milestone?*"""

    def __init__(self, tint, parent=None):
        super().__init__("achievements", tint, parent)
        self.all = []
        self.figures = {}
        top = QHBoxLayout()
        top.setSpacing(px(40))
        self.ring = Ring(self.inner)
        top.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(px(10))
        forecast = QHBoxLayout()
        forecast.setSpacing(px(10))
        self.togo = label("", "settingsroutehead", self.inner, wrap=True)
        self.pace = tooltip.AboutMark(strings.HELP_MARK, self.inner)
        forecast.addWidget(self.togo, 1000)
        forecast.addWidget(self.pace, 0, Qt.AlignmentFlag.AlignVCenter)
        forecast.addStretch(1)
        words.addLayout(forecast)
        words.addSpacing(px(8))
        words.addWidget(label(strings.STATS_CLOSE, "statshead", self.inner))
        self.close = CloseList(self.inner)
        words.addWidget(self.close)
        words.addStretch(1)
        top.addLayout(words, 1)
        self.body.addLayout(top)
        self.body.addSpacing(px(6))
        self.body.addWidget(label(strings.ACH_ROAD, "statshead", self.inner))
        self.road = Road(self.inner)
        self.body.addWidget(self.road)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(px(28))
        self.grid.setVerticalSpacing(px(4))
        self.groups = {}
        from app.services.achievements import GROUPS
        for col, g in enumerate(GROUPS):
            colbox = QVBoxLayout()
            colbox.setSpacing(px(2))
            colbox.addWidget(label(strings.ACH_GROUPS[g].upper(), "statshead", self.fold))
            colbox.addStretch(1)
            self.grid.addLayout(colbox, 0, col)
            self.grid.setColumnStretch(col, 1)
            self.groups[g] = (colbox, [])
        self.fold_box.addLayout(self.grid)
        self.made = None
        self.folded.connect(lambda opened: opened and self._show_groups())

    def answer(self):
        earned = sum(1 for a in self.all if a["earned"])
        return strings.STATS_ANSWER["achievements"].format(n=earned, of=len(self.all)) if self.all else ""

    def show_figures(self, figures):
        from app.services import achievements, stats
        self.figures = figures
        known = figures.get("known") or {}
        month = figures.get("month")
        self.all = achievements.read(figures) if figures else []
        ahead = achievements.next_milestone(known, month) if month else None
        if ahead and ahead["next"]:
            set_text(self.togo, strings.ACH_TOGO.format(togo=n(ahead["togo"]), when=stats.month_name(ahead["when"]))
                     if ahead["when"] else strings.ACH_TOGO_NO_PACE.format(togo=n(ahead["togo"])))
            self.ring.set_ring(n(ahead["now"]), ahead["share"], strings.ACH_RING_NAME.format(
                now=n(ahead["now"]), pct=int(100 * ahead["share"]), next=n(ahead["next"])))
        else:
            now = ahead["now"] if ahead else 0
            set_text(self.togo, strings.ACH_PAST_ALL.format(now=n(now)) if ahead else "")
            self.ring.set_ring(n(now), 1.0 if ahead else 0.0, strings.ACH_RING_NAME_ALL.format(now=n(now)))
        self.pace.set_about(strings.ACH_ROAD, strings.ACH_PACE.format(n=n(round(ahead["pace"])))
                            if ahead and round(ahead["pace"]) > 0 else (strings.ACH_NO_PACE if ahead else ""))
        self.close.show_close(achievements.closest(self.all, 3) if self.all else [])
        self._show_road(achievements.road(figures, self.all) if figures else [])
        earned = sum(1 for a in self.all if a["earned"])
        self.set_fold(len(self.all), strings.STATS_ACH_EARNED_STATE.format(n=earned, of=len(self.all))
                      if self.all else "")
        if self.opened:
            self._show_groups()

    def _show_road(self, road):
        from app.services import stats
        earlier = []
        if len(road) > ROAD_MOST:                         # the start, then the newest: the road stays readable
            tail = 2 if road[-1][0] == "next" else 1
            keep = road[-(ROAD_MOST - 2):-tail]
            earlier = road[1:len(road) - len(keep) - tail]
            road = road[:1] + keep + road[-tail:]
        steps = []
        for k, (step, month, figure) in enumerate(road):
            title = strings.ACH_ROAD_STEPS[step].format(n=n(figure or 0))
            state = "rock" if step == "next" else ("ring" if step == "today" else "cut")
            when = strings.ACH_ROAD_NEXT_WHEN.format(month=stats.month_name(month)) if step == "next" else \
                stats.month_name(month)
            steps.append((title, when, state, f"{title}: {when}"))
            if k == 0 and earlier:
                names = ", ".join(strings.ACH_ROAD_STEPS[s].format(n=n(fig or 0)) for s, _m, fig in earlier)
                steps.append((strings.STATS_ROAD_MORE.format(n=len(earlier)), "", "",
                              strings.STATS_ROAD_MORE_TIP.format(names=names)))
        self.road.show_road(steps)

    def _show_groups(self):
        made = [(a["kind"], a["need"], a["earned"], a["have"], a.get("month"), a.get("rare")) for a in self.all]
        if made == self.made:
            return
        self.made = made
        for g, (colbox, badges) in self.groups.items():
            for b in badges:
                colbox.removeWidget(b)
                b.hide()
                b.setParent(None)
                b.deleteLater()
            badges.clear()
            shown = [a for a in self.all if a["group"] == g]
            shown.sort(key=lambda a: not a["earned"])     # earned first, each part in its order
            for k, a in enumerate(shown):
                badge = _Badge(a, self.fold)
                colbox.insertWidget(1 + k, badge)
                badges.append(badge)
