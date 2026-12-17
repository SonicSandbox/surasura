"""The Stats tab's Hours and Words & cards (the user's mock, 2026-12-17): the months' bars, the titles the hours and
cards came from, hours by kind and how it adds up. The figures are `stats.read`'s and the small rules beside it
(`last_months`, `mean_lately`, `top_titles`, `by_kind`, `adds_up`); this only draws them. Every word here is a label:
the bars paint shapes only."""
from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from app.qt import rows, strings
from app.qt.stats_parts import heading, label, n, plural, slab

KIND_COLOURS = ("accent", "accent-deep", "accent-2", "ink-dim", "ring", "warn")


class MonthBars(QWidget):
    """A bar a month, each its share of the tallest, this month lit; the month under the pointer lit too and said
    (`hovered(index or -1)`, its tooltip)."""

    hovered = pyqtSignal(int)

    def __init__(self, tip, height=170, parent=None):
        super().__init__(parent)
        self.months = []
        self.tip_of = tip                                 # (month, value) -> its words
        self.hover = -1
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(520, self.height())

    def set_months(self, months):
        self.months = [list(m) for m in months]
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
            return
        slot = r.width() / len(self.months)
        gap = min(8.0, slot * 0.2)
        last = len(self.months) - 1
        for k, (_m, v) in enumerate(self.months):
            h = max(2.0, (r.height() - 2) * v / top) if v > 0 else 2.0
            p.setBrush(rows.c("ink" if k == self.hover else ("accent" if k == last else "accent-deep")))
            p.drawRoundedRect(QRectF(r.left() + k * slot + gap / 2, r.bottom() - 1 - h, slot - gap, h), 3, 3)


class Bar(QWidget):
    """One thin bar: `share` of its width (0–1), in `colour`."""

    def __init__(self, colour="accent", height=10, parent=None):
        super().__init__(parent)
        self.share = 0.0
        self.colour = colour
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_share(self, share):
        self.share = max(0.0, min(1.0, share))
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect())
        p.setBrush(rows.c("accent-wash"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if self.share > 0:
            p.setBrush(rows.c(self.colour))
            p.drawRoundedRect(QRectF(r.left(), r.top(), max(r.height(), r.width() * self.share), r.height()),
                              r.height() / 2, r.height() / 2)


class Split(QWidget):
    """One bar split by kind: [(share, colour)], a 2 px gap between."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parts = []
        self.setFixedHeight(14)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_parts(self, parts):
        self.parts = list(parts)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect())
        total = sum(s for s, _c in self.parts)
        if total <= 0:
            return
        x = r.left()
        room = r.width() - 2 * (len(self.parts) - 1)
        for s, colour in self.parts:
            w = room * s / total
            p.setBrush(rows.c(colour))
            p.drawRoundedRect(QRectF(x, r.top(), max(1.0, w), r.height()), 3, 3)
            x += w + 2


class Swatch(QWidget):
    def __init__(self, colour, parent=None):
        super().__init__(parent)
        self.colour = colour
        self.setFixedSize(10, 10)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c(self.colour))
        p.drawRoundedRect(QRectF(self.rect()), 2, 2)


class _Cards(QWidget):
    """A row of four figures: a name, the figure, a line under it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(14)
        self.cells = []
        for k in range(4):
            w, box = slab(self, margins=(16, 14, 16, 14), spacing=4)
            name, value, sub = label("", "statscardlabel", w), label("", "statscardvalue", w), \
                label("", "statscardsub", w, wrap=True)
            for x in (name, value, sub):
                box.addWidget(x)
            box.addStretch(1)
            grid.addWidget(w, 0, k)
            grid.setColumnStretch(k, 1)
            self.cells.append((w, name, value, sub))

    def show_cards(self, cards):
        for (w, name, value, sub), (a, b, c) in zip(self.cells, cards):
            name.setText(a)
            value.setText(b)
            sub.setText(c)
            sub.setVisible(bool(c))
            w.setAccessibleName(strings.STATS_CARD_NAME.format(label=a, value=b))


class _Months(QWidget):
    """A slab: its name, a line that says the month under the pointer (else the year's), the bars and their months."""

    def __init__(self, title, tip, height, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        w, box = slab(self)
        outer.addWidget(w)
        top = QHBoxLayout()
        top.addWidget(label(title, "statsh2", w))
        top.addStretch(1)
        self.line = label("", "statsherosub", w)
        top.addWidget(self.line)
        box.addLayout(top)
        self.bars = MonthBars(tip, height, w)
        self.bars.setAccessibleName(title)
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
            x = label("", "statsnote", self)
            x.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.names.addWidget(x, 1)
            self.name_labels.append(x)
        for k, x in enumerate(self.name_labels):
            x.setVisible(k < len(months))
            if k < len(months):
                x.setText(stats.month_name(months[k][0])[:3])
        self.line.setText(rest_line)

    def _hovered(self, i):
        self.line.setText(self.bars.tip_of(*self.bars.months[i]) if i >= 0 else self.rest_line)


class _TitleBars(QWidget):
    """Titles, a bar each (its share of the first) and its figure, made again each read."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(9)
        self.grid.setColumnStretch(1, 1)
        self.lines = []

    def show_rows(self, lines):
        """lines: [(title, share 0–1, figure's words)]."""
        for parts in self.lines:
            for w in parts:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.lines = []
        for k, (title, share, words) in enumerate(lines):
            name = label(title, "statscardvalue2", self)
            name.setMaximumWidth(260)
            name.setToolTip(title)
            bar = Bar("accent", 10, self)
            bar.set_share(share)
            figure = label(words, "statsnote", self)
            self.grid.addWidget(name, k, 0)
            self.grid.addWidget(bar, k, 1)
            self.grid.addWidget(figure, k, 2)
            self.lines.append((name, bar, figure))


class HoursSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(22)
        head, _sub = heading(self, strings.STATS_HOURS_HEAD, strings.STATS_HOURS_SUB)
        box.addWidget(head)
        self.cards = _Cards(self)
        box.addWidget(self.cards)
        self.months = _Months(strings.STATS_HOURS_BY_MONTH,
                              lambda m, v: strings.STATS_HOURS_MONTH_TIP.format(month=_month(m), h=float(v)), 180, self)
        box.addWidget(self.months)
        line = QHBoxLayout()
        line.setSpacing(16)
        fin, fin_box = slab(self)
        top = QHBoxLayout()
        top.addWidget(label(strings.STATS_FIN_HEAD, "statsh2", fin))
        top.addStretch(1)
        self.fin_sum = label("", "statsnote", fin)
        top.addWidget(self.fin_sum)
        fin_box.addLayout(top)
        self.fin = _TitleBars(fin)
        fin_box.addWidget(self.fin)
        self.fin_rest = label("", "statsnote", fin, wrap=True)
        fin_box.addWidget(self.fin_rest)
        fin_box.addStretch(1)
        line.addWidget(fin, 3)
        kinds, self.kind_box = slab(self)
        self.kind_box.addWidget(label(strings.STATS_BY_KIND, "statsh2", kinds))
        self.split = Split(kinds)
        self.kind_box.addWidget(self.split)
        self.kind_lines = QVBoxLayout()
        self.kind_lines.setSpacing(6)
        self.kind_box.addLayout(self.kind_lines)
        self.kind_note = label(strings.STATS_BY_KIND_NOTE, "statsnote", kinds, wrap=True)
        self.kind_box.addWidget(self.kind_note)
        self.kind_box.addStretch(1)
        self.kind_rows = []
        line.addWidget(kinds, 2)
        box.addLayout(line)

    def show_figures(self, figures):
        from app.services import stats
        hours = figures.get("hours") or stats.empty()
        month = figures.get("month") or ""
        titles = figures.get("titles") or []
        months = (figures.get("known") or {}).get("months") or hours.get("months") or []
        since = stats.month_name(months[0][0]) if months else ""
        current = [t for t in titles if t.get("status") == "current"]
        finished = [t for t in titles if t.get("status") == "finished"]
        self.cards.show_cards([
            (strings.STATS_ALL_TIME, strings.STATS_HOURS_VALUE.format(h=float(hours.get("total") or 0)),
             strings.STATS_SINCE_SHORT.format(since=since) if since else ""),
            (strings.STATS_IN_FINISHED, strings.STATS_HOURS_VALUE.format(h=float(figures.get("hours_finished") or 0)),
             plural(strings.STATS_N_TITLES, len(finished)).format(n=len(finished))),
            (strings.STATS_IN_CURRENT, strings.STATS_HOURS_VALUE.format(h=sum(t.get("hours") or 0 for t in current)),
             plural(strings.STATS_N_TITLES_GOING, len(current)).format(n=len(current))),
            (strings.STATS_A_MONTH, strings.STATS_HOURS_VALUE.format(h=stats.mean_lately(hours, month)) if month
             else "–", strings.STATS_LAST_3)])
        twelve = stats.last_months(hours, month) if month else []
        best = max(twelve, key=lambda mv: mv[1]) if twelve and any(v for _m, v in twelve) else None
        line = strings.STATS_HOURS_YEAR.format(h=sum(v for _m, v in twelve), month=_month(best[0])) if best else ""
        if (hours.get("undated") or 0) >= 0.05:
            line = strings.STATS_HOURS_UNDATED.format(line=line, h=hours["undated"]) if line else \
                strings.STATS_UNDATED_HOURS.format(h=hours["undated"])
        self.months.show_months(twelve, line)
        top, rest_n, rest = stats.top_titles(titles, "hours", "finished", 5)
        most = top[0]["hours"] if top else 1
        self.fin.show_rows([(t["title"], t["hours"] / most, strings.STATS_HOURS_VALUE_ROW.format(h=t["hours"]))
                            for t in top])
        fin_hours = sum(t.get("hours") or 0 for t in finished)
        self.fin_sum.setText(plural(strings.STATS_FIN_SUM, len(finished)).format(n=len(finished), h=fin_hours) if finished else "")
        self.fin_rest.setText(plural(strings.STATS_FIN_REST, rest_n).format(n=rest_n, h=rest) if rest_n else
                              ("" if top else strings.STATS_FIN_NONE))
        self.fin_rest.setVisible(bool(self.fin_rest.text()))
        kinds = stats.by_kind(titles)
        colours = {k: KIND_COLOURS[i % len(KIND_COLOURS)] for i, (k, _h) in enumerate(kinds)}
        self.split.set_parts([(h, colours[k]) for k, h in kinds])
        for parts in self.kind_rows:
            for w in parts:
                self.kind_lines.removeWidget(w)           # (its layout sits in a slab: out of it by hand)
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.kind_rows = []
        for k, h in kinds:
            row = QWidget(self)
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(8)
            line.addWidget(Swatch(colours[k], row))
            line.addWidget(label(strings.STATS_KINDS.get(k, k), "statscardvalue2", row))
            line.addStretch(1)
            line.addWidget(label(strings.STATS_HOURS_VALUE_ROW.format(h=h), "statsnote", row))
            self.kind_lines.addWidget(row)
            self.kind_rows.append((row,))
        self.kind_note.setVisible(any(k == "reading" for k, _h in kinds))
        self.split.setVisible(bool(kinds))


class WordsSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(22)
        head, _sub = heading(self, strings.STATS_WORDS_HEAD, strings.STATS_WORDS_SUB)
        box.addWidget(head)
        self.cards = _Cards(self)
        box.addWidget(self.cards)
        line = QHBoxLayout()
        line.setSpacing(16)
        self.months = _Months(strings.STATS_CARDS_BY_MONTH,
                              lambda m, v: plural(strings.STATS_CARDS_MONTH_TIP, v).format(month=_month(m), n=n(v)), 160, self)
        line.addWidget(self.months, 3)
        src, src_box = slab(self)
        src_box.addWidget(label(strings.STATS_CARD_SOURCES, "statsh2", src))
        self.sources = _TitleBars(src)
        src_box.addWidget(self.sources)
        self.sources_none = label(strings.STATS_CARD_SOURCES_NONE, "statsnote", src, wrap=True)
        src_box.addWidget(self.sources_none)
        src_box.addStretch(1)
        line.addWidget(src, 2)
        box.addLayout(line)
        adds, adds_box = slab(self)
        adds_box.addWidget(label(strings.STATS_ADDS_UP, "statsh2", adds))
        grid = QHBoxLayout()
        grid.setSpacing(16)
        self.ratios = []
        for words in (strings.STATS_CARDS_PER_HOUR, strings.STATS_WORDS_PER_HOUR, strings.STATS_CARDED):
            cell = QVBoxLayout()
            value = label("", "statscardvalue", adds)
            cell.addWidget(value)
            cell.addWidget(label(words, "statsnote", adds, wrap=True))
            grid.addLayout(cell, 1)
            self.ratios.append(value)
        adds_box.addLayout(grid)
        box.addWidget(adds)

    def show_figures(self, figures):
        from app.services import stats
        known = figures.get("known") or stats.empty()
        made = figures.get("made") or stats.empty()
        month = figures.get("month") or ""
        titles = figures.get("titles") or []
        twelve = stats.last_months(made, month) if month else []
        gain = stats.this_month(known, month, running=True) if month else 0
        current = [t for t in titles if t.get("status") == "current" and t.get("lines") is not None]
        lines = sum(t["lines"] for t in current) / len(current) if current else None
        self.cards.show_cards([
            (strings.STATS_KNOWN, n(known.get("total") or 0) if known.get("total") else strings.STATS_NONE_YET,
             strings.STATS_GAIN.format(n=n(gain)) if gain > 0 else ""),
            (strings.STATS_MADE, n(made.get("total") or 0) if made.get("total") else strings.STATS_NONE_YET,
             strings.STATS_THIS_YEAR.format(n=n(sum(v for _m, v in twelve))) if made.get("total") else ""),
            (strings.STATS_LINES, strings.STATS_PCT.format(pct=int(lines)) if lines is not None else "–",
             strings.STATS_LINES_SUB),
            (strings.STATS_NEW_A_MONTH, strings.STATS_NEW_A_MONTH_VALUE.format(
                n=n(round(stats.mean_lately(known, month, running=True)))) if month and known.get("months") else "–",
             strings.STATS_LAST_3)])
        self.months.show_months(twelve, plural(strings.STATS_CARDS_YEAR, sum(v for _m, v in twelve)).format(
            n=n(sum(v for _m, v in twelve)))
                                if twelve else "")
        top, _rest_n, _rest = stats.top_titles(titles, "cards", None, 5)
        most = top[0]["cards"] if top else 1
        self.sources.show_rows([(t["title"], t["cards"] / most, n(t["cards"])) for t in top])
        self.sources_none.setVisible(not top)
        up = stats.adds_up(known, int(made.get("total") or 0), float((figures.get("hours") or {}).get("total") or 0))
        self.ratios[0].setText(strings.STATS_ABOUT.format(v=f"{up['cards_per_hour']:.1f}")
                               if up["cards_per_hour"] is not None else "–")
        self.ratios[1].setText(strings.STATS_ABOUT.format(v=n(round(up["words_per_hour"])))
                               if up["words_per_hour"] is not None else "–")
        carded = up["carded"]                             # (a word carded from two episodes counts twice: past 100
        self.ratios[2].setText(strings.STATS_PCT.format(pct=int(carded))    # it says nothing true)
                               if carded is not None and carded <= 100 else "–")


def _month(m):
    from app.services import stats
    return stats.month_name(m)
