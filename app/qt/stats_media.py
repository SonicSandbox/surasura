"""The Stats tab's Media (the user's mock, 2026-12-17): every title of this language, sorted and filtered the learner's
way to find what to watch next — a table (words known, lines followed, new words an episode, hours) and the picked
title's detail (its new words episode by episode, the ready ones lit). The rows are `stats.titles`', the orders
`stats.sort_titles`', the filters `stats.filter_titles`'; this only draws them."""
from PyQt6.QtCore import QRectF, QSize, Qt
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QSizePolicy, QStyledItemDelegate,
                             QStyleOptionViewItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from app import scrub
from app.qt import rows, strings
from app.qt.stats_parts import Chips, heading, label, n, plural, slab, well

PCT_ROLE = Qt.ItemDataRole.UserRole + 1
SUB_ROLE = Qt.ItemDataRole.UserRole + 2


def unit(kind, short=False):
    return strings.STATS_UNITS.get(kind, ("episode", "ep"))[1 if short else 0]


def per_episode(value):
    """New words an episode, as the table writes them: a tenth under 10, whole above."""
    return f"{value:.1f}" if value < 10 else n(round(value))


class _Title(QStyledItemDelegate):
    """A title and, dim under it, its kind and where it is."""

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        return QSize(size.width(), option.fontMetrics.height() * 2 + 14)

    def paint(self, p, option, index):
        self.initStyleOption(option, index)
        back = QStyleOptionViewItem(option)               # the row's ground alone: its words are drawn below
        back.text = ""
        option.widget.style().drawControl(option.widget.style().ControlElement.CE_ItemViewItem, back, p, option.widget)
        r = QRectF(option.rect).adjusted(8, 6, -6, -6)
        fm = option.fontMetrics
        p.save()
        p.setPen(rows.c("ink"))
        p.drawText(QRectF(r.left(), r.top(), r.width(), fm.height()), int(Qt.AlignmentFlag.AlignLeft),
                   fm.elidedText(scrub.shown(option.text), Qt.TextElideMode.ElideRight, int(r.width())))
        p.setPen(rows.c("ink-dim"))
        p.drawText(QRectF(r.left(), r.top() + fm.height() + 2, r.width(), fm.height()), int(Qt.AlignmentFlag.AlignLeft),
                   fm.elidedText(scrub.shown(index.data(SUB_ROLE) or ""), Qt.TextElideMode.ElideRight, int(r.width())))
        p.restore()


class _PctBar(QStyledItemDelegate):
    """Words you know: a thin bar of the share, its figure beside it."""

    def paint(self, p, option, index):
        pct = index.data(PCT_ROLE)
        if pct is None:
            return super().paint(p, option, index)
        self.initStyleOption(option, index)             # its words: the cell's own ("88 %"), read aloud too
        r = QRectF(option.rect).adjusted(4, 0, -4, 0)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fm = option.fontMetrics
        text_w = fm.horizontalAdvance("100 %") + 6
        track = QRectF(r.left(), r.center().y() - 3, max(10.0, r.width() - text_w - 8), 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c("accent-wash"))
        p.drawRoundedRect(track, 3, 3)
        p.setBrush(rows.c("accent" if pct >= 90 else "accent-deep"))
        p.drawRoundedRect(QRectF(track.left(), track.top(), track.width() * max(0.0, min(pct, 100.0)) / 100, 6), 3, 3)
        p.setPen(rows.c("ink"))
        p.drawText(QRectF(track.right() + 8, r.top(), text_w, r.height()),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), scrub.shown(option.text))
        p.restore()


class EpisodeBars(QWidget):
    """A title's new words, episode by episode: a bar each, its share of the most; an episode with none (ready to
    watch) lit in the ring's colour."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.unit = "episode"
        self.setMinimumHeight(72)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(260, 72)

    def set_values(self, values, unit_name):
        self.values = list(values)
        self.unit = unit_name
        self.setAccessibleName(strings.STATS_DETAIL_EPS.format(unit=unit_name))
        self.setAccessibleDescription("; ".join(self.tip(i) for i in range(len(self.values))))
        self.update()

    def index_at(self, x):
        if not self.values or self.width() <= 0:
            return None
        return max(0, min(len(self.values) - 1, int(x * len(self.values) / self.width())))

    def tip(self, i):
        return plural(strings.STATS_DETAIL_EP_TIP, self.values[i]).format(unit=self.unit.capitalize(), i=i + 1, n=n(self.values[i]))

    def mouseMoveEvent(self, event):
        i = self.index_at(event.position().x())
        self.setToolTip(self.tip(i) if i is not None else "")
        super().mouseMoveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c("line-hi"))
        p.drawRect(QRectF(r.left(), r.bottom() - 1, r.width(), 1))
        if not self.values:
            return
        top = max(max(self.values), 1)
        slot = r.width() / len(self.values)
        gap = min(3.0, slot * 0.25)
        for k, v in enumerate(self.values):
            h = max(3.0, (r.height() - 2) * v / top)
            p.setBrush(rows.c("ring" if v == 0 else "accent-deep"))
            p.drawRoundedRect(QRectF(r.left() + k * slot + gap / 2, r.bottom() - 1 - h, max(1.0, slot - gap), h), 2, 2)


class MediaSection(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []                                    # every title, as last read
        self.shown = []                                   # the table's, sorted and filtered
        self.sort = "easiest"
        self.status = "current"                         # what to watch next: Current first (All a click away)
        self.kind = None
        self.picked = None                                # the detail's title key
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(16)
        head, self.summary = heading(self, strings.STATS_MEDIA)
        box.addWidget(head)
        self.sorts = Chips(strings.STATS_SORT, self)
        self.sorts.set_chips([(k, *strings.STATS_SORTS[k]) for k in ("easiest", "known", "hours", "cards", "recent")],
                             self.sort)
        self.sorts.picked.connect(self._sorted)
        box.addWidget(self.sorts)
        filters = QHBoxLayout()
        filters.setSpacing(12)
        self.statuses = Chips(strings.STATS_SHOW, self)
        self.statuses.set_chips([(k, strings.STATS_STATUSES[k], strings.STATS_STATUS_TIP)
                                 for k in ("all", "current", "finished", "ready")], self.status)
        self.statuses.picked.connect(self._status)
        filters.addWidget(self.statuses)
        self.kinds = Chips(None, self)
        self.kinds.picked.connect(self._kind)
        filters.addWidget(self.kinds, 1)
        box.addLayout(filters)
        self.help = label(strings.STATS_SORT_HELP[self.sort], "statsnote", self, wrap=True)
        box.addWidget(self.help)
        line = QHBoxLayout()
        line.setSpacing(16)
        table_slab, table_box = slab(self, margins=(10, 10, 10, 8))
        self.table = QTreeWidget(table_slab)
        self.table.setObjectName("statstable")
        self.table.setAccessibleName(strings.STATS_MEDIA)
        self.table.setRootIsDecorated(False)
        self.table.setUniformRowHeights(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setColumnCount(len(strings.STATS_COLUMNS))
        self.table.setHeaderLabels(list(strings.STATS_COLUMNS))
        header = self.table.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 150)
        fm = header.fontMetrics()
        for col in (2, 3, 4):                             # each as wide as its heading (its figures are shorter)
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(col, max(fm.horizontalAdvance(strings.STATS_COLUMNS[col]) + 28,
                                               fm.horizontalAdvance("00.0 / video") + 20))
        for col, tip in enumerate(strings.STATS_COLUMN_TIPS):
            self.table.headerItem().setToolTip(col, tip)
        self.table.setItemDelegateForColumn(0, _Title(self.table))
        self.table.setItemDelegateForColumn(1, _PctBar(self.table))
        self.table.setMinimumHeight(560)
        self.table.itemSelectionChanged.connect(self._selected)
        table_box.addWidget(self.table)
        self.empty = label(strings.STATS_NOTHING_MATCHES, "statsnote", table_slab, wrap=True)
        table_box.addWidget(self.empty)
        line.addWidget(table_slab, 5)
        self.detail = self._build_detail()
        line.addWidget(self.detail, 2)
        box.addLayout(line)

    def _build_detail(self):
        w, box = slab(self, spacing=10)
        w.setAccessibleName(strings.STATS_DETAIL_NAME)
        w.setMinimumWidth(300)
        w.setMaximumWidth(400)
        self.d_status = label("", "statseyebrow", w)
        self.d_title = label("", "statsh2", w, wrap=True)
        self.d_sub = label("", "statsnote", w)
        for x in (self.d_status, self.d_title, self.d_sub):
            box.addWidget(x)
        figs = QHBoxLayout()
        figs.setSpacing(8)
        self.d_figs = []
        for words in (strings.STATS_DETAIL_KNOWN, strings.STATS_DETAIL_CARDS, strings.STATS_DETAIL_HOURS):
            cell, cell_box = well(w)
            value = label("", "statsh2", cell)
            cell_box.addWidget(value)
            cell_box.addWidget(label(words, "statscardlabel", cell, wrap=True))
            figs.addWidget(cell, 1)
            self.d_figs.append(value)
        box.addLayout(figs)
        self.d_eps_head = label("", "statseyebrow", w)
        box.addWidget(self.d_eps_head)
        self.d_bars = EpisodeBars(w)
        box.addWidget(self.d_bars)
        legend = QHBoxLayout()
        self.d_first = label("1", "statsnote", w)
        self.d_legend = label(strings.STATS_DETAIL_LEGEND, "statsnote", w)
        self.d_last = label("", "statsnote", w)
        legend.addWidget(self.d_first)
        legend.addStretch(1)
        legend.addWidget(self.d_legend)
        legend.addStretch(1)
        legend.addWidget(self.d_last)
        box.addLayout(legend)
        self.d_note = label("", "statsherosub", w, wrap=True)
        box.addWidget(self.d_note)
        box.addStretch(1)
        return w

    # --- the learner's picks ------------------------------------------------------------------------------------ #
    def _sorted(self, key):
        self.sort = key
        self.help.setText(strings.STATS_SORT_HELP[key])
        self._fill()

    def _status(self, key):
        self.status = key
        self._fill()

    def _kind(self, key):
        self.kind = None if key == "all" else key
        self._fill()

    def pick(self, key):
        """Show `key`'s detail (and light its row)."""
        for i in range(self.table.topLevelItemCount()):
            item = self.table.topLevelItem(i)
            if item.data(0, Qt.ItemDataRole.UserRole) == key:
                self.table.setCurrentItem(item)
                return

    def _selected(self):
        items = self.table.selectedItems()
        if items:
            self.picked = items[0].data(0, Qt.ItemDataRole.UserRole)
            self._show_detail()

    # --- drawing ------------------------------------------------------------------------------------------------ #
    def show_figures(self, figures):
        self.rows = list(figures.get("titles") or [])
        present = [k for k in ("shows", "films", "youtube", "reading", "audio", "other")
                   if any(r.get("kind") == k for r in self.rows)]
        self.kinds.set_chips([("all", strings.STATS_EVERY_KIND, strings.STATS_KIND_TIP)] +
                             [(k, strings.STATS_KINDS[k], strings.STATS_KIND_TIP) for k in present],
                             self.kind or "all")
        if self.kind not in present:
            self.kind = None
        self.kinds.setVisible(len(present) > 1)
        self._fill()

    def _fill(self):
        from app.services import stats
        self.shown = stats.sort_titles(stats.filter_titles(self.rows, self.status, self.kind), self.sort)
        hours = sum(r.get("hours") or 0 for r in self.shown)
        pcts = [r["pct"] for r in self.shown if r.get("pct") is not None]
        self.summary.setText(plural(strings.STATS_MEDIA_SUMMARY, len(self.shown)).format(n=len(self.shown), h=round(hours),
                                                                pct=int(sum(pcts) / len(pcts)))
                             if pcts else plural(strings.STATS_MEDIA_SUMMARY_SHORT, len(self.shown)).format(n=len(self.shown), h=round(hours)))
        self.table.blockSignals(True)
        self.table.clear()
        for r in self.shown:
            kind = strings.STATS_KINDS.get(r.get("kind"), "")
            status = strings.STATS_STATUS_NAMES.get(r.get("status"), "")
            new = r.get("new")
            item = QTreeWidgetItem([
                r["title"], strings.STATS_PCT.format(pct=int(r["pct"])) if r.get("pct") is not None else "–",
                strings.STATS_PCT.format(pct=int(r['lines'])) if r.get("lines") is not None else "–",
                strings.STATS_NEW_PER.format(n=per_episode(new), unit=unit(r.get("kind"), short=True))
                if new is not None else "–",
                strings.STATS_HOURS_ABOUT.format(h=float(r.get("hours") or 0))])
            item.setData(0, Qt.ItemDataRole.UserRole, r["key"])
            item.setData(1, PCT_ROLE, r.get("pct"))
            item.setData(0, SUB_ROLE, strings.STATS_ROW_SUB.format(kind=kind, status=status))
            item.setToolTip(0, r["title"])
            if new is not None:
                item.setForeground(3, rows.c("ring" if new < 4 else ("ink" if new < 12 else "warn")))
            self.table.addTopLevelItem(item)
        self.table.blockSignals(False)
        self.table.setVisible(bool(self.shown))
        self.empty.setText(strings.STATS_NOTHING_MATCHES if self.rows else strings.STATS_NO_TITLES)
        self.empty.setVisible(not self.shown)
        keys = [r["key"] for r in self.shown]
        self.detail.setVisible(bool(keys))
        if keys:
            self.pick(self.picked if self.picked in keys else keys[0])

    def _show_detail(self):
        r = next((r for r in self.rows if r["key"] == self.picked), None)
        if r is None:
            return
        u = unit(r.get("kind"))
        units = u + "s"
        self.d_status.setText(strings.STATS_STATUS_NAMES.get(r.get("status"), "").upper())
        self.d_title.setText(r["title"])
        self.d_sub.setText(strings.STATS_DETAIL_SUB.format(kind=strings.STATS_KINDS.get(r.get("kind"), ""),
                                                           n=r.get("episodes") or 0,
                                                           units=u if r.get("episodes") == 1 else units))
        self.d_figs[0].setText(strings.STATS_PCT.format(pct=int(r["pct"])) if r.get("pct") is not None else "–")
        self.d_figs[1].setText(n(r.get("cards") or 0))
        self.d_figs[2].setText(strings.STATS_DETAIL_HOURS_VALUE.format(h=float(r.get("hours") or 0)))
        eps = r.get("eps") or []
        self.d_eps_head.setText(strings.STATS_DETAIL_EPS.format(unit=u).upper())
        self.d_bars.set_values(eps, u)
        self.d_last.setText(str(len(eps)) if eps else "")
        for x in (self.d_eps_head, self.d_bars, self.d_first, self.d_legend, self.d_last):
            x.setVisible(bool(eps))
        ready = r.get("ready") or 0
        if r.get("status") == "finished":
            note = strings.STATS_NOTE_FINISHED
        elif ready:
            note = strings.STATS_NOTE_READY_ONE.format(unit=u) if ready == 1 else \
                strings.STATS_NOTE_READY.format(n=ready, units=units)
        elif eps and 0 in eps:
            zeros = eps.count(0)
            note = strings.STATS_NOTE_ZERO_ONE.format(unit=u) if zeros == 1 else \
                strings.STATS_NOTE_ZERO.format(n=zeros, units=units)
        elif eps:
            note = plural(strings.STATS_NOTE_GENTLEST, min(eps)).format(unit=u, n=n(min(eps)))
        else:
            note = strings.STATS_NOTE_NONE.format(unit=u)
        self.d_note.setText(note)
