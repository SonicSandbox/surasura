"""The Stats tab's Achievements (the user's mock, 2026-12-17, its header and road from direction C): the ring to the
next known-words milestone with its forecast, four figures that open their sections, the road so far, and every
achievement by group with filters. Rules in `app.services.achievements`; this only draws them. Every word is a
label: the ring and the road's dots paint shapes only."""
from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app.qt import rows, strings
from app.qt.stats_figures import Bar
from app.qt.stats_parts import Chips, label, n, plural, slab

ROAD_MOST = 8                   # steps on the road: the start, the newest ones, today and the next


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
        state = strings.ACH_EARNED.format(month=stats.month_name(a["month"])) if a["month"] else \
            strings.ACH_EARNED_UNDATED
        if a["rare"]:
            state = strings.ACH_RARE.format(state=state)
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
        self.setFixedSize(190, 190)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addStretch(1)
        self.now = label("", "achringvalue", self)
        self.words = label(strings.ACH_RING_WORDS, "statsnote", self)
        for w in (self.now, self.words):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(w)
        box.addStretch(1)

    def sizeHint(self):
        return QSize(190, 190)

    def set_ring(self, now, share, name):
        self.now.setText(now)
        self.share = max(0.0, min(1.0, share))
        self.setAccessibleName(name)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(12, 12, -12, -12)
        p.setPen(QPen(rows.c("accent-wash"), 12))
        p.drawEllipse(r)
        if self.share > 0:
            p.setPen(QPen(rows.c("accent"), 12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(r, 90 * 16, -int(360 * 16 * self.share))
        p.setPen(QPen(rows.c("line"), 1))
        p.drawEllipse(r.adjusted(16, 16, -16, -16))


class RoadDot(QWidget):
    """A step's dot and the line on to the next: done (filled), today (ringed), ahead (hollow, dashed)."""

    def __init__(self, state, last, parent=None):
        super().__init__(parent)
        self.state, self.last = state, last
        self.setFixedHeight(16)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        y = self.height() / 2
        if not self.last:
            dashed = self.state in ("today", "next")
            pen = QPen(rows.c("line-hi" if dashed else "accent"), 2,
                       Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
            p.setPen(pen)
            p.drawLine(14, int(y), self.width(), int(y))
        colour = {"done": "accent", "today": "ring", "next": "line-hi"}[self.state]
        p.setPen(QPen(rows.c(colour), 2))
        p.setBrush(rows.c("content") if self.state == "next" else rows.c(colour))
        p.drawEllipse(QRectF(1, y - 6, 12, 12))


class CloseList(QWidget):
    """The nearest achievements not yet earned: a name, how far, a bar (Overview's *Close to unlocking*)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(10)
        self.rows = []
        self.none = label(strings.STATS_CLOSE_NONE, "statsnote", self, wrap=True)
        self.box.addWidget(self.none)

    def show_close(self, close):
        for r in self.rows:
            r.hide()
            r.setParent(None)
            r.deleteLater()
        self.rows = []
        for k, a in enumerate(close):
            name, _desc, state, _mark = ach_words(a)
            row = QWidget(self)
            box = QVBoxLayout(row)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(5)
            line = QHBoxLayout()
            line.addWidget(label(name, "statscardvalue2", row))
            line.addStretch(1)
            line.addWidget(label(state, "statsnote", row))
            box.addLayout(line)
            bar = Bar("accent-2", 8, row)
            bar.set_share(a["have"] / a["need"] if a["need"] else 0)
            box.addWidget(bar)
            row.setAccessibleName(strings.ACH_NAME.format(name=name, state=state))
            self.box.insertWidget(k, row)
            self.rows.append(row)
        self.none.setVisible(not close)


class _Figure(QPushButton):
    """A header figure that opens its section: the figure big, its words under it."""

    def __init__(self, words, section, parent=None):
        super().__init__(parent)
        self.setProperty("kind", "achfigure")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(strings.ACH_FIGURE_TIP.format(section=strings.STATS_SECTIONS[section]))
        self.section = section
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.value = label("", "achfigurevalue", self)
        self.words = label(words + " ›", "statsnote", self)
        for w in (self.value, self.words):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            box.addWidget(w)
        self.setMinimumWidth(110)

    def sizeHint(self):                                   # a button sizes to its text: this one to its labels
        return self.layout().sizeHint()

    def minimumSizeHint(self):
        return self.layout().sizeHint()

    def set_value(self, value, words=None):
        self.value.setText(value)
        if words is not None:
            self.words.setText(words + " ›")
        name = strings.ACH_FIGURE_NAME.format(value=value, label=self.words.text().rstrip(" ›"))
        self.setAccessibleName(name)                      # its words are labels: the tooltip names it first
        self.setToolTip(strings.ACH_FIGURE_FULL_TIP.format(name=name, section=strings.STATS_SECTIONS[self.section]))


class AchievementsSection(QWidget):
    go = pyqtSignal(str)                                  # a header figure: open its section

    def __init__(self, parent=None):
        super().__init__(parent)
        self.filter = "all"
        self.all = []
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(22)
        head, head_box = slab(self, margins=(28, 24, 28, 24), spacing=0)
        line = QHBoxLayout()
        line.setSpacing(32)
        self.ring = Ring(head)
        line.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(8)
        self.eyebrow = label("", "statseyebrow", head)
        self.togo = label("", "statshero", head, wrap=True)
        self.pace = label("", "statsherosub", head, wrap=True)
        for w in (self.eyebrow, self.togo, self.pace):
            words.addWidget(w)
        figures = QHBoxLayout()
        figures.setSpacing(26)
        self.figures = []
        for words_, section in strings.ACH_FIGURES:
            f = _Figure(words_, section, head)
            f.clicked.connect(lambda _c=False, s=section: self.go.emit(s))
            figures.addWidget(f)
            self.figures.append(f)
        figures.addStretch(1)
        words.addSpacing(6)
        words.addLayout(figures)
        line.addLayout(words, 1)
        head_box.addLayout(line)
        box.addWidget(head)
        road = QVBoxLayout()
        road.setSpacing(12)
        road.addWidget(label(strings.ACH_ROAD, "statsh2", self))
        self.road_line = QHBoxLayout()
        self.road_line.setSpacing(0)
        road.addLayout(self.road_line)
        self.road_steps = []
        box.addLayout(road)
        top = QHBoxLayout()
        top.addWidget(label(strings.ACH_HEAD, "statsh2", self))
        self.count = label("", "statsnote", self)
        top.addWidget(self.count)
        top.addStretch(1)
        self.chips = Chips(None, self)
        self.chips.set_chips(list(strings.ACH_FILTERS), self.filter)
        self.chips.picked.connect(self._filtered)
        top.addWidget(self.chips)
        box.addLayout(top)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(8)
        self.groups = {}
        from app.services.achievements import GROUPS
        for col, g in enumerate(GROUPS):
            colbox = QVBoxLayout()
            colbox.setSpacing(8)
            colbox.addWidget(label(strings.ACH_GROUPS[g].upper(), "achgroup", self))
            none = label(strings.ACH_GROUP_NONE, "statsnote", self)
            colbox.addWidget(none)
            colbox.addStretch(1)
            self.grid.addLayout(colbox, 0, col)
            self.grid.setColumnStretch(col, 1)
            self.groups[g] = (colbox, none, [])
        box.addLayout(self.grid)
        box.addWidget(label(strings.ACH_NOTE, "statsnote", self, wrap=True))

    def _filtered(self, key):
        self.filter = key
        self._show_groups()

    def show_figures(self, figures):
        from app.services import achievements, stats
        known = figures.get("known") or {}
        month = figures.get("month")
        self.all = achievements.read(figures) if figures else []
        ahead = achievements.next_milestone(known, month) if month else None
        if ahead and ahead["next"]:
            self.eyebrow.setText(strings.ACH_NEXT.format(next=n(ahead["next"])))
            self.togo.setText(strings.ACH_TOGO.format(togo=n(ahead["togo"]), when=stats.month_name(ahead["when"]))
                              if ahead["when"] else strings.ACH_TOGO_NO_PACE.format(togo=n(ahead["togo"])))
            self.ring.set_ring(n(ahead["now"]), ahead["share"], strings.ACH_RING_NAME.format(
                now=n(ahead["now"]), pct=int(100 * ahead["share"]), next=n(ahead["next"])))
        else:
            now = ahead["now"] if ahead else 0
            self.eyebrow.setText(strings.ACH_PAST_ALL_EYEBROW if ahead else "")
            self.togo.setText(strings.ACH_PAST_ALL.format(now=n(now)) if ahead else "")
            self.ring.set_ring(n(now), 1.0 if ahead else 0.0, strings.ACH_RING_NAME_ALL.format(now=n(now)))
        self.pace.setText(strings.ACH_PACE.format(n=n(round(ahead["pace"]))) if ahead and round(ahead["pace"]) > 0 else
                          (strings.ACH_NO_PACE if ahead else ""))
        hours = (figures.get("hours") or {}).get("total") or 0
        finished = sum(1 for t in figures.get("titles") or () if t.get("status") == "finished")
        made = (figures.get("made") or {}).get("total") or 0
        piyo = figures.get("piyo") or {}
        self.figures[0].set_value(strings.STATS_HOURS_VALUE.format(h=float(hours)))
        self.figures[1].set_value(n(finished), strings.ACH_FIGURE_ONE_TITLE if finished == 1 else
                                  strings.ACH_FIGURES[1][0])
        self.figures[2].set_value(n(made))
        streak = piyo.get("days_in_a_row") or 0
        self.figures[3].set_value(plural(strings.ACH_PIYO_DAYS, streak).format(n=streak) if streak else
                                  (plural(strings.ACH_PIYO_ROUNDS, piyo["rounds"]).format(n=piyo["rounds"])
                                   if piyo.get("rounds") else "–"))
        self._show_road(achievements.road(figures, self.all) if figures else [])
        self._show_groups()

    def _show_road(self, road):
        from app.services import stats
        for w in self.road_steps:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.road_steps = []
        if len(road) > ROAD_MOST:                         # the start, then the newest: the road stays readable
            tail = 2 if road[-1][0] == "next" else 1
            road = road[:1] + road[-(ROAD_MOST - 1):-tail] + road[-tail:]
        for k, (step, month, figure) in enumerate(road):
            w = QWidget(self)
            box = QVBoxLayout(w)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(8)
            title = strings.ACH_ROAD_STEPS[step].format(n=n(figure or 0))
            box.addWidget(label(title, "statscardvalue2", w))
            state = "next" if step == "next" else ("today" if step == "today" else "done")
            box.addWidget(RoadDot(state, k == len(road) - 1, w))
            when = strings.ACH_ROAD_NEXT_WHEN.format(month=stats.month_name(month)) if step == "next" else \
                stats.month_name(month)
            box.addWidget(label(when, "statsnote", w))
            w.setAccessibleName(strings.ACH_NAME.format(name=title, state=when))
            self.road_line.addWidget(w, 1)
            self.road_steps.append(w)

    def _show_groups(self):
        earned = sum(1 for a in self.all if a["earned"])
        self.count.setText(strings.ACH_COUNT.format(n=earned, of=len(self.all)) if self.all else "")
        keep = {"all": lambda a: True, "earned": lambda a: a["earned"], "close": lambda a: a["close"],
                "locked": lambda a: not a["earned"] and not a["close"]}[self.filter]
        for g, (colbox, none, cards) in self.groups.items():
            for c in cards:
                c.hide()
                c.setParent(None)
                c.deleteLater()
            cards.clear()
            shown = [a for a in self.all if a["group"] == g and keep(a)]
            for k, a in enumerate(shown):
                card = self._card(a)
                colbox.insertWidget(1 + k, card)
                cards.append(card)
            none.setVisible(not shown)

    def _card(self, a):
        name, desc, state, mark = ach_words(a)
        card, box = slab(self, margins=(12, 10, 12, 10), spacing=0, name="achcard")
        line = QHBoxLayout()
        line.setSpacing(11)
        m = label(mark, "achmark", card)
        m.setProperty("tone", "rare" if a["earned"] and a["rare"] else ("earned" if a["earned"] else "locked"))
        m.setAlignment(Qt.AlignmentFlag.AlignCenter)
        m.setFixedSize(38, 38)
        line.addWidget(m, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(label(name, "statscardvalue2", card))
        words.addWidget(label(desc, "statsnote", card, wrap=True))
        if not a["earned"]:
            bar = Bar("accent", 6, card)
            bar.set_share(a["have"] / a["need"] if a["need"] else 0)
            words.addSpacing(4)
            words.addWidget(bar)
        st = label(state, "achstate", card)
        st.setProperty("tone", "earned" if a["earned"] else "locked")
        words.addWidget(st)
        line.addLayout(words, 1)
        box.addLayout(line)
        card.setAccessibleName(strings.ACH_NAME.format(name=name, state=state))
        card.ach = a
        return card
