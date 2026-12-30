"""The Stats tab's Hours and Words & cards (PR 990's sections, PR 990; redrawn in the design language by STATS-ADAPT,
2026-12-17): each a slab — its question, the months' bars as its picture, its rows beside them, a readout, and the
titles behind the fold. The figures are `stats.read`'s and the small rules beside it (`last_months`, `mean_lately`,
`top_titles`, `by_kind`, `adds_up`); this only draws them. Every word here is a label: the bars paint shapes only."""
from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from app.qt import rows, strings, style, tooltip
from app.qt import settings_frame as frame
from app.qt.stats_parts import (BarRows, Beside, CutLine, Gem, Readout, Slab, label, n, plural, px, set_text, show,
                                 size)



def partly_tip(partly, shown=3):
    """FRICTION-WINDOW L6: the *In Finished* cell's tip — the shows still going whose finished episodes its hours count
    (their names, the first `shown`, then how many more), "" with none."""
    if not partly:
        return ""
    names = " · ".join(t.get("title") or "" for t in partly[:shown])
    more = len(partly) - shown
    return strings.STATS_PARTLY_TIP.format(names=names) + (strings.STATS_PARTLY_MORE.format(n=more) if more > 0 else "")

class MonthBars(QWidget):
    """A bar a month, each its share of the tallest, this month lit; the month under the pointer lit too and said
    (`hovered(index or -1)`, its tooltip)."""

    hovered = pyqtSignal(int)

    def __init__(self, tip, parent=None):
        super().__init__(parent)
        self.months = []
        self.tip_of = tip                                 # (month, value) -> its words
        self.hover = -1
        self.setFixedHeight(size("stats-chart-h"))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(px(480), self.height())

    def set_months(self, months):
        months = [list(m) for m in months]
        if months == self.months:
            return
        self.months = months
        self.hover = -1
        self.setAccessibleDescription("; ".join(self.tip_of(m, v) for m, v in self.months))
        self.update()

    def index_at(self, x):
        if not self.months or self.width() <= 0:
            return -1
        return max(0, min(len(self.months) - 1, int(x * len(self.months) / self.width())))

    def mouseMoveEvent(self, event):
        i = self.index_at(event.position().x())
        if i != self.hover:
            self.hover = i
            self.setToolTip(self.tip_of(*self.months[i]) if i >= 0 else "")
            self.hovered.emit(i)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hover = -1
        self.hovered.emit(-1)
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect())
        p.setBrush(rows.c("line-hi"))
        p.drawRect(QRectF(r.left(), r.bottom() - 1, r.width(), 1))
        top = max((v for _m, v in self.months), default=0)
        if not self.months or top <= 0:
            p.end()
            return
        slot = r.width() / len(self.months)
        gap = min(px(10), slot * 0.3)
        last = len(self.months) - 1
        for k, (_m, v) in enumerate(self.months):
            h = max(2.0, (r.height() - 2) * v / top) if v > 0 else 2.0
            p.setBrush(rows.c("ink" if k == self.hover else ("accent" if k == last else "accent-deep")))
            p.drawRoundedRect(QRectF(r.left() + k * slot + gap / 2, r.bottom() - 1 - h, slot - gap, h), 3, 3)
        p.end()


class MonthChart(QWidget):
    """A section's picture: a state line at the right over the bars (the month under the pointer, else the year's),
    the bars and their months' names."""

    def __init__(self, name, tip, parent=None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(px(10))
        top = QHBoxLayout()
        top.addWidget(label(name, "statshead", self))
        top.addStretch(1)
        self.line = style.styled(CutLine(260, self), "settingsstate")
        top.addWidget(self.line)
        box.addLayout(top)
        self.bars = MonthBars(tip, self)
        self.bars.setAccessibleName(name)
        self.bars.hovered.connect(self._hovered)
        box.addWidget(self.bars)
        self.names = QHBoxLayout()
        self.names.setSpacing(0)
        box.addLayout(self.names)
        self.name_labels = []
        self.rest_line = ""

    def show_months(self, months, rest_line):
        from app.services import stats
        self.rest_line = rest_line
        self.bars.set_months(months)
        while len(self.name_labels) < len(months):
            x = label("", "statsfig", self)
            x.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.names.addWidget(x, 1)
            self.name_labels.append(x)
        for k, x in enumerate(self.name_labels):
            show(x, k < len(months))
            if k < len(months):
                set_text(x, stats.month_name(months[k][0])[:3])
        set_text(self.line, rest_line)

    def _hovered(self, i):
        self.line.setText(self.bars.tip_of(*self.bars.months[i]) if i >= 0 else self.rest_line)


class Facts(QWidget):
    """A column of a few figures, each big with its caption under it (a section's rows beside its picture)."""

    def __init__(self, count, parent=None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, px(30), 0, 0)
        box.setSpacing(px(22))
        self.cells = []
        for _ in range(count):
            cell = QWidget(self)
            c = QVBoxLayout(cell)
            c.setContentsMargins(0, 0, 0, 0)
            c.setSpacing(px(2))
            figure = label("", "settingsfigure", cell)
            caption = label("", "settingsfigurecaption", cell, wrap=True)
            c.addWidget(figure)
            c.addWidget(caption)
            box.addWidget(cell)
            self.cells.append((cell, figure, caption))
        box.addStretch(1)

    def set_facts(self, facts):
        for (cell, figure, caption), (a, b) in zip(self.cells, facts):
            set_text(figure, a)
            set_text(caption, b)
            cell.setAccessibleName(strings.STATS_CELL_NAME.format(figure=a, caption=b))


def _month(m):
    from app.services import stats
    return stats.month_name(m)


class HoursSection(Slab):
    """*Where did your hours go?* — the hours a month, by kind beside them, the four totals, and In Finished by title
    behind the fold (the same hours as the readout's *In Finished*: `stats.titles`' `finished_hours`)."""

    speed = pyqtSignal()                                  # the 📖 on Reading pressed: *Reading speed* opens

    def __init__(self, tint, parent=None):
        super().__init__("hours", tint, parent)
        self.months = MonthChart(strings.STATS_HOURS_BY_MONTH,
                                 lambda m, v: strings.STATS_HOURS_MONTH_TIP.format(month=_month(m), h=float(v)), self)
        side = QWidget(self)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(px(14))
        s.addWidget(label(strings.STATS_BY_KIND_HEAD, "statshead", side))
        self.kinds = BarRows(side, name_w=110)
        self.kinds.marked.connect(lambda _name: self.speed.emit())
        s.addWidget(self.kinds)
        s.addStretch(1)
        self.beside = Beside(self.months, side, self.inner)
        self.body.addWidget(self.beside)
        self.readout = Readout(4, self.inner)
        self.body.addWidget(self.readout)
        from app.qt.stats_road import CoverStrip           # round 3: what you finished, its covers and months
        self.covers_head = label("", "statshead", self.inner)
        self.body.addWidget(self.covers_head)
        self.covers = CoverStrip(self.inner)
        self.body.addWidget(self.covers)
        self.ukai = QWidget(self.inner)                   # W5 (round 2): Ukai's timed hours, its citrine gem beside
        u = QHBoxLayout(self.ukai)
        u.setContentsMargins(px(22), 0, 0, 0)
        u.setSpacing(px(10))
        u.addWidget(Gem("ukai", self.ukai), 0, Qt.AlignmentFlag.AlignVCenter)
        self.ukai_value = label("", "settingsrowname", self.ukai)
        u.addWidget(self.ukai_value)
        u.addWidget(label(strings.STATS_UKAI, "settingsstate", self.ukai))
        self.ukai_only = label("", "settingsstate", self.ukai)
        u.addWidget(self.ukai_only)
        u.addStretch(1)
        self.ukai.setToolTip(strings.STATS_UKAI_TIP)
        self.body.addWidget(self.ukai)
        self.ukai.setVisible(False)
        self.fold_box.addWidget(label(strings.STATS_FIN_BY_TITLE, "statshead", self.fold))
        self.fin = BarRows(self.fold, name_w=260)
        self.fold_box.addWidget(self.fin)
        self.fin_rest = label("", "settingsstate", self.fold, wrap=True)
        self.fold_box.addWidget(self.fin_rest)
        self.folded.connect(lambda opened: opened and self._show_fold())
        self.figures = {}

    def answer(self):
        return self.answer_from(self.figures)

    @staticmethod
    def answer_from(figures):
        total = (figures.get("hours") or {}).get("total") or 0
        return strings.STATS_ANSWER["hours"].format(h=float(total)) if total else ""

    def show_figures(self, figures):
        from app.services import stats
        self.figures = figures
        hours = figures.get("hours") or stats.empty()
        month = figures.get("month") or ""
        titles = figures.get("titles") or []
        months = (figures.get("known") or {}).get("months") or hours.get("months") or []
        since = stats.month_name(months[0][0]) if months else ""
        current = [t for t in titles if t.get("status") == "current"]
        # FRICTION-WINDOW L6: one count of finished titles on the board — the strip's rule (`status` finished); a show
        # still going with finished episodes is named in the cell's tip, its hours in the cell's as before
        finished = [t for t in titles if t.get("status") == "finished"]
        partly = [t for t in titles if t.get("status") != "finished" and (t.get("finished_hours") or 0) > 0]
        self.readout.set_cells([
            (strings.STATS_HOURS_VALUE.format(h=float(hours.get("total") or 0)),
             strings.STATS_ALL_TIME + (" · " + strings.STATS_SINCE_SHORT.format(since=since) if since else ""),
             strings.STATS_IMMERSED_TIP),
            (strings.STATS_HOURS_VALUE.format(h=sum(max(0.0, (t.get("hours") or 0) - (t.get("finished_hours") or 0))
                                                    for t in current)),     # its Finished episodes are In Finished's
             strings.STATS_IN_CURRENT + " · " + plural(strings.STATS_N_TITLES_GOING, len(current)).format(n=len(current))),
            (strings.STATS_HOURS_VALUE.format(h=float(figures.get("hours_finished") or 0)),
             strings.STATS_IN_FINISHED + " · " + plural(strings.STATS_N_TITLES, len(finished)).format(n=len(finished)),
             partly_tip(partly)),
            (strings.STATS_HOURS_VALUE.format(h=stats.mean_lately(hours, month)) if month else "–",
             strings.STATS_A_MONTH, strings.STATS_A_MONTH_TIP)])
        ukai = figures.get("ukai")
        timed = ukai and ukai[0] >= stats.UKAI_SHOWN_S
        set_text(self.ukai_value, strings.STATS_UKAI_VALUE.format(h=ukai[0] / 3600) if timed else "")
        show(self.ukai, timed)
        only = (ukai[2] if ukai and len(ukai) > 2 else 0) / 3600
        set_text(self.ukai_only, "· " + strings.STATS_UKAI_ONLY.format(h=only) if timed and only >= 0.5 else "")
        from app.qt.stats_road import cover_rows
        done = cover_rows(figures)
        set_text(self.covers_head, strings.STATS_FINISHED_HEAD.format(n=len(done)))
        show(self.covers_head, done)
        show(self.covers, done)
        self.covers.show_covers(done)
        twelve = stats.last_months(hours, month) if month else []
        best = max(twelve, key=lambda mv: mv[1]) if twelve and any(v for _m, v in twelve) else None
        line = strings.STATS_HOURS_YEAR.format(h=sum(v for _m, v in twelve), month=_month(best[0])) if best else ""
        if (hours.get("undated") or 0) >= 0.05:
            line = strings.STATS_HOURS_UNDATED.format(line=line, h=hours["undated"]) if line else \
                strings.STATS_UNDATED_HOURS.format(h=hours["undated"])
        self.months.show_months(twelve, line)
        kinds = stats.by_kind(titles)
        most = kinds[0][1] if kinds else 1
        self.kinds.show_rows([(strings.STATS_KINDS.get(k, k), h / most, strings.STATS_HOURS_VALUE_ROW.format(h=h))
                              + ((strings.STATS_KINDS.get(k, k), strings.STATS_READING_TIP) if k == "reading" else ())
                              for k, h in kinds])
        top, _rest_n, _rest = stats.top_titles(titles, "finished_hours", None, 5)
        self.set_fold(len(top))
        if self.opened:
            self._show_fold()

    def _show_fold(self):
        from app.services import stats
        titles = self.figures.get("titles") or []
        top, rest_n, rest = stats.top_titles(titles, "finished_hours", None, 5)
        most = top[0]["finished_hours"] if top else 1
        self.fin.show_rows([(t["title"], t["finished_hours"] / most,
                             strings.STATS_HOURS_VALUE_ROW.format(h=t["finished_hours"])) for t in top])
        set_text(self.fin_rest, plural(strings.STATS_FIN_REST, rest_n).format(n=rest_n, h=rest) if rest_n else "")
        show(self.fin_rest, rest_n)


class WordsSection(Slab):
    """*How do your words and cards add up?* — cards made a month, new words a month and lines followed beside them,
    how it adds up, and where the cards came from behind the fold."""

    def __init__(self, tint, parent=None):
        super().__init__("words", tint, parent)
        self.months = MonthChart(strings.STATS_CARDS_BY_MONTH,
                                 lambda m, v: plural(strings.STATS_CARDS_MONTH_TIP, v).format(month=_month(m), n=n(v)),
                                 self)
        self.facts = Facts(2, self)
        self.beside = Beside(self.months, self.facts, self.inner)
        self.body.addWidget(self.beside)
        self.readout = Readout(3, self.inner)
        self.body.addWidget(self.readout)
        needed_head = QHBoxLayout()                       # W4 (round 2): the words you needed most, five
        needed_head.setSpacing(px(10))
        self.needed_head = label(strings.STATS_NEEDED_HEAD.upper(), "statshead", self.inner)
        self.needed_why = tooltip.AboutMark(strings.HELP_MARK, self.inner)
        self.needed_why.set_about(strings.STATS_NEEDED_HEAD, strings.STATS_NEEDED_WHY)
        needed_head.addWidget(self.needed_head)
        needed_head.addWidget(self.needed_why, 0, Qt.AlignmentFlag.AlignVCenter)
        needed_head.addStretch(1)
        self.body.addLayout(needed_head)
        self.needed = QWidget(self.inner)
        self.needed_row = QHBoxLayout(self.needed)
        self.needed_row.setContentsMargins(0, 0, 0, 0)
        self.needed_row.setSpacing(px(28))
        self.needed_cells = []
        for _ in range(5):
            cell = QWidget(self.needed)
            box = QVBoxLayout(cell)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(px(2))
            word = style.styled(frame.Elided(cell), "settingsfigure")            # (whole in the cell's hover)
            uses = label("", "settingsfigurecaption", cell, wrap=True)
            uses.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            box.addWidget(word)
            box.addWidget(uses, 1)
            self.needed_row.addWidget(cell, 1)
            self.needed_cells.append((cell, word, uses))
        self.needed_row.addStretch(0)
        self.body.addWidget(self.needed)
        self.fold_box.addWidget(label(strings.STATS_CARD_SOURCES, "statshead", self.fold))
        self.sources = BarRows(self.fold, name_w=260)
        self.fold_box.addWidget(self.sources)
        self.folded.connect(lambda opened: opened and self._show_fold())
        self.figures = {}

    def answer(self):
        return self.answer_from(self.figures)

    @staticmethod
    def answer_from(figures):
        made = (figures.get("made") or {}).get("total") or 0
        return plural(strings.STATS_ANSWER["words"], made).format(n=n(made)) if made else ""

    def show_figures(self, figures):
        from app.services import stats
        self.figures = figures
        known = figures.get("known") or stats.empty()
        made = figures.get("made") or stats.empty()
        month = figures.get("month") or ""
        titles = figures.get("titles") or []
        twelve = stats.last_months(made, month) if month else []
        self.set_count(n(made.get("total") or 0) if made.get("total") else "",
                       strings.STATS_CARDS_MADE)
        current = [t for t in titles if t.get("status") == "current" and t.get("lines") is not None]
        lines = sum(t["lines"] for t in current) / len(current) if current else None
        self.facts.set_facts([
            (strings.STATS_NEW_A_MONTH_VALUE.format(n=n(round(stats.mean_lately(known, month, running=True))))
             if month and known.get("months") else "–", strings.STATS_NEW_A_MONTH),
            (strings.STATS_PCT.format(pct=int(lines)) if lines is not None else "–",
             strings.STATS_LINES + " · " + strings.STATS_LINES_SUB)])
        self.months.show_months(twelve, plural(strings.STATS_CARDS_YEAR, sum(v for _m, v in twelve)).format(
            n=n(sum(v for _m, v in twelve))) if twelve else "")
        up = stats.adds_up(known, int(made.get("total") or 0), float((figures.get("hours") or {}).get("total") or 0))
        carded = up["carded"]                             # (a word carded from two episodes counts twice: past 100
        self.readout.set_cells([                          # it says nothing true)
            (strings.STATS_ABOUT.format(v=f"{up['cards_per_hour']:.1f}") if up["cards_per_hour"] is not None else "–",
             strings.STATS_CARDS_PER_HOUR),
            (strings.STATS_ABOUT.format(v=n(round(up["words_per_hour"]))) if up["words_per_hour"] is not None else "–",
             strings.STATS_WORDS_PER_HOUR),
            (strings.STATS_PCT.format(pct=int(carded)) if carded is not None and carded <= 100 else "–",
             strings.STATS_CARDED)])
        needed = figures.get("needed") or []
        for (cell, word, uses), w in zip(self.needed_cells, needed + [None] * 5):
            show(cell, w)
            if w:
                times = plural(strings.STATS_NEEDED_TIMES, w[1]).format(n=n(w[1]))
                known = strings.STATS_NEEDED_KNOWN.format(month=stats.month_name(w[2]))
                set_text(word, w[0])
                set_text(uses, times)
                cell.setToolTip(strings.STATS_NEEDED_TIP.format(word=w[0], times=times, known=known))
                cell.setAccessibleName(cell.toolTip())
        self.needed_row.setStretch(5, 5 - len(needed[:5]))                # fewer than five: each keeps its fifth
        for x in (self.needed_head, self.needed_why, self.needed):
            show(x, needed)
        top, _rest_n, _rest = stats.top_titles(titles, "cards", None, 5)
        self.set_fold(len(top))
        if self.opened:
            self._show_fold()

    def _show_fold(self):
        from app.services import stats
        top, _rest_n, _rest = stats.top_titles(self.figures.get("titles") or [], "cards", None, 5)
        most = top[0]["cards"] if top else 1
        self.sources.show_rows([(t["title"], t["cards"] / most, n(t["cards"])) for t in top])
