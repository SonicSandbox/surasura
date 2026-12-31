"""The Stats tab's Achievements (PR 990's section; redrawn in the design language by STATS-ADAPT, 2026-12-17;
round 2, DESIGN2.md § 4: a record, not a game): the ring to the next known-words milestone with its forecast, the road
as the window's stones on a string (cut = reached, ring = today, rock = next), then *What you have done*, a dated ledger
newest first (a month a line, the title's name where there is one, Piyo's in its jade), *Next*: the three nearest as
outlines with *have of need*, and the further ones behind the fold. No points, levels, totals to complete or bars on
earned things. Rules in `app.services.achievements`; this only draws them. Counted from what you have now: an
achievement can go away."""
from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from app import theme
from app.qt import rows, strings, style, tooltip
from app.qt import settings_frame as frame
from app.qt.stats_parts import CutLine, Slab, label, n, outline, px, set_text, show, size, stone

ROAD_MOST = 8                   # stones on the road: ＋N, the newest earned, the next three (round 3)
ROAD_EVERY = False              # DESIGN2 § 7 call 4: every stone (7b) instead of eight (7a, the lean). PROVISIONAL
ACH_COUNT = "so_far"            # round 3, a dev switch (Sonic 12-17: "may want to play around with"): "so_far" →
                                # *17 so far* (the lean) · "of_total" → *17 of 35*. PROVISIONAL, never in Settings


def count_words(achievements, form=None, road=False):
    """The record's count in ACH_COUNT's form: *17 so far* or *17 of 35*; on the road (round 5) *17 behind you*."""
    earned = sum(1 for a in achievements if a["earned"])
    if (form or ACH_COUNT) == "of_total":
        return strings.ACH_OF_TOTAL.format(n=earned, of=len(achievements))
    return (strings.ACH_BEHIND if road else strings.ACH_SO_FAR).format(n=earned)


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

    def __init__(self, parent=None, small=False):
        super().__init__(parent)
        self.share = 0.0
        self.small = small                                # the board's strip: the arc alone
        side = size("stats-ring-small" if small else "stats-ring")
        self.setFixedSize(side, side)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addStretch(1)
        self.now = label("", "settingsfigure", self)
        if small:
            self.now.setVisible(False)
        self.words = label(strings.ACH_RING_WORDS, "settingsfigurecaption", self)
        self.words.setVisible(not small)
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
        w = px(6 if self.small else 10)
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


def entry_words(a):
    """An earned achievement's words on the record: its name, with the title it was earned on when there is one."""
    name, _desc, _state, _mark = ach_words(a)
    return strings.ACH_ENTRY_WHAT.format(name=name, what=a["what"]) if a.get("what") else strings.ACH_ENTRY.format(name=name)


def _record_stone(p, centre, h, piyo, seed):
    """A record's stone: cut sapphire (the route's), or Piyo's jade gem where Piyo's practice earned it."""
    if piyo:
        from app.qt import settings_controls as sc
        base, light, edge = theme.SUITE["piyo"]
        sc.paint_gem(p, centre, h * 0.8, h, style.qcolor(base), style.qcolor(edge), style.qcolor(light))
    else:
        stone(p, centre, h, "cut", seed)


class _MonthLine(QWidget):
    """One month of the record: the year (on its first line), room for the stone the record paints on its string,
    the month, then what happened (`ink`) with the title in `ink-dim`. A month that did more than one line holds goes
    on under it (STATS-SMALL): each entry whole, never split; only a title longer than a line of its own ends in …,
    whole in its hover. Its height follows its width (`heightForWidth`), so the page lays it out once."""

    def __init__(self, year, month, ones, parent=None, did=None):
        super().__init__(parent)
        self.piyo = any(a["group"] == "piyo" for a in ones)
        self.seed = 51 + sum(int(a.get("need") or 0) for a in ones) % 23
        self.year = label(year, "statsdim", self)
        self.when = label(month, "statsfig", self)
        self.entries = []                                 # [(its *·* or None, its name, its title or None, its tag or None)]
        for k, a in enumerate(ones):
            what = None
            if a.get("what"):
                what = style.styled(frame.Elided(self), "statsdim")
                what.setText(a["what"])
            self.entries.append((label(strings.ACH_JOIN, "statsfig", self) if k else None,
                                 label(ach_words(a)[0], "statsname", self), what,
                                 label(strings.ACH_DID_THIS, "statsdim", self) if a["key"] == did else None))
        self.placed = (None, [], 1)                       # (the width, [(label, x, line, its width)], lines)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        descs = "\n".join(ach_words(a)[1] for a in ones)
        self.setToolTip(strings.ACH_ENTRY_TIP.format(desc=descs, month=month) if month else descs)
        self.setAccessibleName(strings.ACH_ENTRY_NAME.format(month=month or strings.ACH_EARLIER,
                                                             names=", ".join(entry_words(a) for a in ones)))

    def _place(self, width):
        """Where each entry stands at `width`, worked out once a width: on the line it fits, else on the next."""
        if self.placed[0] == width:
            return self.placed
        gap = px(12)
        left = px(64) + gap + px(30) + px(48) + gap
        room = max(px(60), width - left)
        out, x, line = [], 0, 0
        for join, *parts in self.entries:
            parts = [w for w in parts if w is not None]
            wide = [w.sizeHint().width() for w in parts]
            over = sum(wide) + gap * (len(parts) - 1) - room
            if over > 0 and len(parts) > 1:               # longer than a whole line: its title gives way
                k = next((i for i, w in enumerate(parts) if isinstance(w, frame.Elided)), None)
                if k is not None:
                    wide[k] = max(px(40), wide[k] - over)
            need = sum(wide) + gap * (len(parts) - 1)
            before = join.sizeHint().width() if join is not None else 0
            if join is not None:
                if x + gap + before + gap + need <= room:
                    out.append((join, left + x + gap, line, before))
                    x += gap + before + gap
                else:                                     # a new line: no *·* before its first
                    out.append((join, 0, None, 0))
                    x, line = 0, line + 1
            for w, w_wide in zip(parts, wide):
                out.append((w, left + x, line, w_wide))
                x += w_wide + gap
            x -= gap
        self.placed = (width, out, line + 1)
        return self.placed

    def heightForWidth(self, width):
        return size("stats-record-row") + (self._place(width)[2] - 1) * px(26)

    def sizeHint(self):
        return QSize(px(300), size("stats-record-row"))     # one line; more are `heightForWidth`'s, at the width it gets

    def minimumSizeHint(self):
        return QSize(0, size("stats-record-row"))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.placed = (None, [], 1)                   # its words measure otherwise now
            self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for w, x, line, wide in [(self.year, 0, 0, px(64)), (self.when, px(64) + px(12) + px(30), 0, px(48))] + \
                self._place(self.width())[1]:
            show(w, line is not None)
            if line is not None:
                high = w.sizeHint().height()
                w.setGeometry(x, round(self.stone_y() + line * px(26) - high / 2), wide, high)
                if isinstance(w, frame.Elided):
                    whole = w.text() if wide < w.sizeHint().width() else ""
                    if w.toolTip() != whole:
                        w.setToolTip(whole)

    def stone_x(self):
        return px(64) + px(12) + px(15)

    def stone_y(self):
        """Its first line's middle: the stone, the year and the month stand there, however many lines it takes."""
        return size("stats-record-row") / 2


class Record(QWidget):
    """*What you have done*: the earned ones as a ledger, newest first — a month a line on one string down the page,
    each line's stone on it; the undated under *Earlier*, no month invented."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(strings.ACH_RECORD_NAME)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(0)
        self.lines = []
        self.made = None

    def show_record(self, rec, did=None):
        """`did`: the key of the newest earned when it was earned this month (`stats_board.fresh`), tagged *you did
        this* (round 5); None: no tag."""
        from app.services import stats
        made = [(m, [(a["key"], a.get("what")) for a in ones]) for m, ones in rec["months"]] + \
            [("", [(a["key"], a.get("what")) for a in rec["earlier"]])] + [did]
        if made == self.made:
            return
        self.made = made
        for w in self.lines:
            self.box.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.lines = []
        year = None
        for month, ones in rec["months"]:
            shown_year = month[:4] if month[:4] != year else ""
            year = month[:4]
            name = stats.month_name(month)
            line = _MonthLine(shown_year, name.split(" ")[0] if " " in name else name, ones, self, did)
            self.box.addWidget(line)
            self.lines.append(line)
        if rec["earlier"]:
            line = _MonthLine(strings.ACH_EARLIER, "", rec["earlier"], self)
            self.box.addWidget(line)
            self.lines.append(line)
        self.update()

    def paintEvent(self, _event):
        if not self.lines:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        x = self.lines[0].x() + self.lines[0].stone_x()
        first, last = (line.y() + line.stone_y() for line in (self.lines[0], self.lines[-1]))
        p.setPen(QPen(style.qcolor(theme.ROW_COLOURS["string"]), 1))
        if last > first:
            p.drawLine(QPointF(x, first), QPointF(x, last))
        h = size("stats-record-stone")
        for line in self.lines:
            _record_stone(p, QPointF(x, line.y() + line.stone_y()), h, line.piyo, line.seed)
        p.end()


class _Outline(QWidget):
    """A stone not yet reached: its outline alone (1 px `line-hi`, no fill), never a grey rock on this page."""

    def __init__(self, seed, parent=None):
        super().__init__(parent)
        self.seed = seed
        side = size("stats-record-stone") + px(6)
        self.setFixedSize(side, side)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        outline(p, QPointF(self.width() / 2, self.height() / 2), size("stats-record-stone"), self.seed)
        p.end()


class NextUp(QWidget):
    """*Next*: the nearest not yet earned, an outline each with *have of need*, in plain `ink-dim`; no bar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(px(10))
        self.grid.setVerticalSpacing(px(10))
        self.cells = []
        self.made = None

    def show_next(self, ones, columns=3):
        made = [(a["key"], a["have"]) for a in ones]
        if made == self.made:
            return
        self.made = made
        for w in self.cells:
            self.grid.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.cells = []
        for k, a in enumerate(ones):
            name, desc, _state, _mark = ach_words(a)
            have = strings.ACH_HAVE_OF.format(have=n(_whole(a["have"])), need=n(a["need"]))
            cell = QWidget(self)
            line = QHBoxLayout(cell)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(px(8))
            line.addWidget(_Outline(61 + k, cell))
            what = style.styled(CutLine(120, cell), "statsname")      # (names wider than the page's column widened it)
            what.setText(name)
            line.addWidget(what)
            line.addWidget(label(have, "statsfig", cell))
            line.addStretch(1)
            cell.setToolTip(desc)
            cell.setAccessibleName(strings.ACH_NEXT_NAME.format(name=name, have=n(_whole(a["have"])), need=n(a["need"])))
            self.grid.addWidget(cell, k // columns, k % columns)
            self.cells.append(cell)


class AchievementsSection(Slab):
    """*What's your next milestone?* (round 3, DESIGN3 § 3.4: one column, nothing beside anything) — the forecast
    sentence, wrapped across the width, then *YOUR ROAD* with *N behind you · latest · …*, a channel a milestone ahead
    (6A, `stats_road.Channels`: the road's next three — 6+ Months titles within reach among them — the nearest bright),
    then the record, and the fold with the rest not earned. 6A replaced round 3's road here (the glowing arc, the
    earned stones: their count is the head's line) and the bottom's *Next* (the same next three again: Sonic's issue
    with "the next three milestones" at the bottom, 2026-12-19); the board's tile keeps the road."""

    def __init__(self, tint, parent=None):
        super().__init__("achievements", tint, parent)
        self.all = []
        self.figures = {}
        self.togo = label("", "settingsroutehead", self.inner, wrap=True)
        self.body.addWidget(self.togo)
        self.body.addSpacing(px(12))
        road_head = QHBoxLayout()
        road_head.addWidget(label(strings.ACH_ROAD_HEAD, "statshead", self.inner))
        road_head.addStretch(1)
        self.road_count = label("", "statsfig", self.inner)
        road_head.addWidget(self.road_count)
        self.pace = tooltip.AboutMark(strings.HELP_MARK, self.inner)
        road_head.addWidget(self.pace, 0, Qt.AlignmentFlag.AlignVCenter)
        self.body.addLayout(road_head)
        from app.qt.stats_road import Channels
        self.road = Channels(self.inner)
        self.body.addWidget(self.road)
        self.body.addWidget(style.separator(self.inner))
        self.done_head = label("", "statshead", self.inner)
        self.body.addWidget(self.done_head)
        self.record = Record(self.inner)
        self.body.addWidget(self.record)
        self.further = NextUp(self.fold)
        self.fold_box.addWidget(self.further)
        self.folded.connect(lambda opened: opened and self._show_further())

    def answer(self):
        return self._answer(self.all)

    @classmethod
    def answer_from(cls, figures):
        from app.services import achievements
        return cls._answer(achievements.read(figures) if figures else [])

    @staticmethod
    def _answer(all_):
        earned = sum(1 for a in all_ if a["earned"])
        return strings.STATS_ANSWER["achievements"].format(n=earned) if all_ else ""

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
        else:
            set_text(self.togo, strings.ACH_PAST_ALL.format(now=n(ahead["now"])) if ahead else "")
        self.pace.set_about(strings.ACH_ROAD, strings.ACH_PACE.format(n=n(round(ahead["pace"])))
                            if ahead and round(ahead["pace"]) > 0 else (strings.ACH_NO_PACE if ahead else ""))
        from app.qt.stats_board import channel_rows
        self.road.show_channels(channel_rows(figures, self.all) if figures else [])
        newest = achievements.newest(self.all, 1)
        set_text(self.road_count, " · ".join(([count_words(self.all, road=True)] if self.all else [])
                                             + ([strings.ACH_LATEST.format(name=ach_words(newest[0])[0])] if newest
                                                else [])))
        rec = achievements.record(self.all)
        set_text(self.done_head, strings.ACH_DONE_HEAD.format(n=count_words(self.all)) if self.all else "")
        show(self.done_head, rec["count"])
        from app.qt.stats_board import fresh
        did = fresh(figures, self.all) if self.all else None
        self.record.show_record(rec, did["key"] if did else None)
        further = self._further()
        self.set_fold(len(further))
        if self.opened:
            self._show_further()

    def _further(self):
        """The fold: every milestone not earned that no channel shows (a channel keeps the milestone's key)."""
        shown = {r[8] for r in self.road.rows}
        return [a for a in self.all if not a["earned"] and a["key"] not in shown]

    def _show_further(self):
        self.further.show_next(self._further(), columns=2)
