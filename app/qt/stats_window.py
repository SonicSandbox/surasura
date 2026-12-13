"""The Stats window (Sonic's feature 1, 2026-12-13): four figures from what Surasura already keeps — words known over
time, cards made, hours watched (each a total and a bar a month) and coverage by show (a table). Read only, on a
worker (`app.services.stats.read`); the rules are that module's, this only draws them. Opened from Settings › App's
*Your stats* (`windows.OPENERS`), one of its kind; re-read when the language changes or the window is shown again.
"""
import time

from PyQt6.QtCore import QEvent, QRectF, QSize, Qt
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (QAbstractItemView, QGridLayout, QHeaderView, QLabel, QSizePolicy, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

from app.qt import bridge, rows, strings, windows
from app.qt.windows import SecondaryWindow

WINDOW = "stats"
REREAD_S = 2.0                  # a window brought forward reads again, once this long after its last read


def open_window(shell):
    """The window, one of its kind (raised when open)."""
    return windows.show(shell, WINDOW, StatsWindow)


def _settings(shell):
    services = getattr(shell, "services", None)
    try:
        return services.settings.get() if services is not None else None
    except Exception:
        return None


class MonthBars(QWidget):
    """A bar a month, each its share of the tallest; a month with none a thin line. Its tooltip names each month's
    figure as the pointer moves over it."""

    def __init__(self, fmt, parent=None):
        super().__init__(parent)
        self.months = []
        self.fmt = fmt                                    # a month's value -> its words ("12", "3.5 h")
        self.paints = 0
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(360, 72)

    def set_months(self, months):
        months = [list(m) for m in months]
        if months != self.months:
            self.months = months
            self.setToolTip("")
            self.update()

    def _at(self, x):
        if not self.months or self.width() <= 0:
            return None
        k = int(x * len(self.months) / self.width())
        return self.months[max(0, min(len(self.months) - 1, k))]

    def leaveEvent(self, event):
        self.setToolTip("")
        super().leaveEvent(event)

    def mouseMoveEvent(self, event):
        m = self._at(event.position().x())
        self.setToolTip(strings.STATS_MONTH_TIP.format(month=m[0], value=self.fmt(m[1])) if m else "")
        super().mouseMoveEvent(event)

    def paintEvent(self, _event):
        self.paints += 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect())
        p.setBrush(rows.c("line"))
        p.drawRect(QRectF(r.left(), r.bottom() - 1, r.width(), 1))
        top = max((v for _m, v in self.months), default=0)
        if not self.months or top <= 0:
            return
        slot = r.width() / len(self.months)
        gap = min(4.0, slot * 0.2)
        p.setBrush(rows.c("accent"))
        for k, (_m, v) in enumerate(self.months):
            h = (r.height() - 2) * v / top
            if h > 0:
                p.drawRoundedRect(QRectF(r.left() + k * slot + gap / 2, r.bottom() - 1 - h, slot - gap, h), 2, 2)


class _Figure(QWidget):
    """One figure: its name, its total, a line for what came before the dates, its bars and their first and last
    month."""

    def __init__(self, name, tip, fmt, parent=None):
        super().__init__(parent)
        self.fmt = fmt
        self.setToolTip(tip)
        self.setAccessibleName(name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.name = QLabel(name, self)
        self.name.setObjectName("wordsub")
        self.total = QLabel("", self)
        self.total.setObjectName("pageheading")
        self.note = QLabel("", self)
        self.note.setObjectName("barline")
        self.bars = MonthBars(fmt, self)
        self.bars.setAccessibleName(strings.STATS_BARS_NAME.format(name=name))
        self.span = QLabel("", self)
        self.span.setObjectName("barline")
        for w in (self.name, self.total, self.note, self.bars, self.span):
            lay.addWidget(w)

    def show_figure(self, figure, note=""):
        months = figure.get("months") or []
        self.total.setText(self.fmt(figure.get("total") or 0) if (figure.get("total") or months) else
                           strings.STATS_NONE_YET)
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.bars.set_months(months)
        self.bars.setAccessibleDescription("; ".join(strings.STATS_MONTH_TIP.format(month=m, value=self.fmt(v))
                                                     for m, v in months))
        self.bars.setVisible(bool(months))
        self.span.setText(strings.STATS_SPAN.format(first=months[0][0], last=months[-1][0]) if len(months) > 1 else
                          (months[0][0] if months else ""))
        self.span.setVisible(bool(months))


class StatsWindow(SecondaryWindow):
    def __init__(self, shell, language=None):
        super().__init__(shell, strings.STATS_NAME, language, scroll=True)
        self.figures = None                               # the figures as last read (None: not read yet)
        self.reads = 0                                    # reads asked: only the newest answer is drawn
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        self.known = _Figure(strings.STATS_KNOWN, strings.STATS_KNOWN_TIP, lambda v: f"{int(v):,}", self)
        self.made = _Figure(strings.STATS_MADE, strings.STATS_MADE_TIP, lambda v: f"{int(v):,}", self)
        self.hours = _Figure(strings.STATS_HOURS, strings.STATS_HOURS_TIP,
                             lambda v: strings.STATS_HOURS_TOTAL.format(h=float(v)), self)
        for col, fig in enumerate((self.known, self.made, self.hours)):
            grid.addWidget(fig, 0, col)
            grid.setColumnStretch(col, 1)
        self.body.addLayout(grid)
        self.coverage_name = QLabel(strings.STATS_COVERAGE, self)
        self.coverage_name.setObjectName("wordsub")
        self.coverage_name.setToolTip(strings.STATS_COVERAGE_TIP)
        self.body.addWidget(self.coverage_name)
        self.coverage = QTreeWidget(self)
        self.coverage.setObjectName("windowlist")
        self.coverage.setAccessibleName(strings.STATS_COVERAGE)
        self.coverage.setToolTip(strings.STATS_COVERAGE_TIP)
        self.coverage.setRootIsDecorated(False)
        self.coverage.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.coverage.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.coverage.setColumnCount(len(strings.STATS_COVERAGE_COLUMNS))
        self.coverage.setHeaderLabels(list(strings.STATS_COVERAGE_COLUMNS))
        header = self.coverage.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(strings.STATS_COVERAGE_COLUMNS)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.coverage.setMinimumHeight(180)
        self.body.addWidget(self.coverage, 1)
        self.coverage_empty = QLabel("", self)
        self.coverage_empty.setObjectName("pagewaiting")
        self.coverage_empty.setWordWrap(True)
        self.body.addWidget(self.coverage_empty)
        self.read_at = 0.0                                # when the last read was asked (monotonic)
        self._blank()
        self.read()

    def _blank(self):
        """Nothing read for this language yet: each figure empty, no table (a header over nothing) and no word."""
        for fig in (self.known, self.made, self.hours):
            fig.show_figure({"total": 0, "undated": 0, "months": []})
        self.coverage.clear()
        self.coverage.setVisible(False)
        self.coverage_empty.setText("")
        self.coverage_empty.setVisible(False)

    def event(self, e):
        # brought forward again (a second open raises it, or a click on it): read again, so a Generate or a card
        # made since shows; never more often than REREAD_S
        if e.type() == QEvent.Type.WindowActivate and self.figures is not None \
                and time.monotonic() - self.read_at >= REREAD_S:
            self.read()
        return super().event(e)

    # --- reading ---------------------------------------------------------------------------------------------- #
    def read(self):
        from app.services import stats
        language = self.language
        self.reads += 1
        asked = self.reads
        self.read_at = time.monotonic()
        self.say(strings.STATS_READING)
        bridge.run_in_worker(stats.read, language, None, None, _settings(self.shell),
                             then=self.alive(lambda figures: self._show(language, asked, figures)),
                             failed=self.alive(lambda info: self._failed(asked, info)))

    def _failed(self, asked, info):
        if asked == self.reads:
            self.say(strings.STATS_READ_FAILED.format(why=info[0]))

    def _show(self, language, asked, figures):
        if language != self.language or asked != self.reads:
            return                                        # an older read, or another language's
        self.figures = figures
        known, made, hours = figures["known"], figures["made"], figures["hours"]
        self.known.show_figure(known, strings.STATS_UNDATED.format(n=known["undated"]) if known["undated"] else "")
        self.made.show_figure(made, strings.STATS_UNDATED.format(n=made["undated"]) if made["undated"] else "")
        self.hours.show_figure(hours, strings.STATS_UNDATED_HOURS.format(h=hours["undated"])
                               if hours["undated"] >= 0.05 else "")
        self.coverage.clear()
        for _work, title, pct, known_n, counted in figures["coverage"]:
            item = QTreeWidgetItem([title, f"{pct:.1f} %", strings.STATS_COVERAGE_COUNT.format(known=known_n,
                                                                                               counted=counted)])
            item.setToolTip(0, title)
            for col in (1, 2):
                item.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.coverage.addTopLevelItem(item)
        empty = "" if figures["coverage"] else (strings.STATS_COVERAGE_EMPTY if figures["store"]
                                                else strings.STATS_NO_LIBRARY)
        self.coverage.setVisible(bool(figures["coverage"]))
        self.coverage_empty.setText(empty)
        self.coverage_empty.setVisible(bool(empty))
        self.say("")

    def language_changed(self, language):
        self.figures = None
        self._blank()                                     # never the other language's figures under its read
        self.read()
