"""The Stats tab's Media (PR 990's section; redrawn in the design language by STATS-ADAPT, 2026-12-17): every
title of this language, filtered the learner's way — which titles (a segmented choice) and which kinds (chips), sorted
by a column's head — six rows in sight and the rest behind the fold (filled only while it is open), the picked title
beside the table (its cover beside its name, 5A; its new words episode by episode). The rows are `stats.titles`', the orders `stats.sort_titles`', the
filters `stats.filter_titles`'; this only draws them."""
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QSizePolicy, QStyledItemDelegate,
                             QStyleOptionViewItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from app import scrub
from app.qt import rows, strings
from app.qt import settings_controls as sc
from app.qt.stats_parts import (Beside, Chips, Readout, Slab, label, n, plural, px, set_text, show, size)

PCT_ROLE = Qt.ItemDataRole.UserRole + 1
SUB_ROLE = Qt.ItemDataRole.UserRole + 2
IN_SIGHT = 6                    # rows in sight; the rest behind the fold
OPEN_MOST = 14                  # opened, the table's height in rows (more scroll inside it)
HEADS = tuple("\n".join(name.rsplit(" ", 1)) for name in strings.STATS_COLUMNS)      # (*Words you / know*: a column no
#                                 wider than its figures need; a title is read first and gives way last, KNOWN-KEPT)
COLUMN_OF = {v: k for k, v in strings.STATS_SORT_BY.items()}      # an order -> its column's head
FIRST_WAY = {"easiest": Qt.SortOrder.AscendingOrder}              # an order's own way (fewest new words first); the
#                                                                   rest the most first


def _month_name(month):
    from app.services import stats
    return stats.month_name(month) if month else ""


def unit(kind, short=False):
    return strings.STATS_UNITS.get(kind, ("episode", "ep"))[1 if short else 0]


def per_episode(value):
    """New words an episode, as the table writes them: a tenth under 10, whole above."""
    return f"{value:.1f}" if value < 10 else n(round(value))


def _ground(option, p):
    """A cell's ground alone (washed when its row is picked): its words are drawn by the delegate."""
    back = QStyleOptionViewItem(option)
    back.text = ""
    option.widget.style().drawControl(option.widget.style().ControlElement.CE_ItemViewItem, back, p, option.widget)


class _Two(QStyledItemDelegate):
    """A cell's words and, dim under them, a second line (a title's kind and where it is; *✓ 3 ready*)."""

    def sizeHint(self, option, index):
        size_ = super().sizeHint(option, index)
        return QSize(size_.width(), max(size("stats-table-row"), option.fontMetrics.height() * 2 + px(14)))

    def paint(self, p, option, index):
        self.initStyleOption(option, index)
        _ground(option, p)
        r = QRectF(option.rect).adjusted(px(10), px(7), -px(6), -px(7))
        fm = option.fontMetrics
        sub = index.data(SUB_ROLE) or ""
        top = r.top() if sub else r.center().y() - fm.height() / 2
        p.save()
        p.setPen(rows.c("ink"))
        p.drawText(QRectF(r.left(), top, r.width(), fm.height()), int(Qt.AlignmentFlag.AlignLeft),
                   fm.elidedText(scrub.shown(option.text), Qt.TextElideMode.ElideRight, int(r.width())))
        if sub:
            p.setPen(rows.c("ink-dim"))
            p.drawText(QRectF(r.left(), top + fm.height() + 2, r.width(), fm.height()), int(Qt.AlignmentFlag.AlignLeft),
                       fm.elidedText(scrub.shown(sub), Qt.TextElideMode.ElideRight, int(r.width())))
        p.restore()


class _PctBar(QStyledItemDelegate):
    """Words you know: a thin bar of the share (one colour at every share), its figure beside it."""

    def paint(self, p, option, index):
        pct = index.data(PCT_ROLE)
        self.initStyleOption(option, index)             # its words: the cell's own ("88 %"), read aloud too
        _ground(option, p)                              # picked: washed as the row's other cells (finding 6)
        if pct is None:
            p.save()
            p.setPen(rows.c("ink-dim"))
            p.drawText(QRectF(option.rect).adjusted(px(10), 0, 0, 0),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), scrub.shown(option.text))
            p.restore()
            return
        r = QRectF(option.rect).adjusted(px(10), 0, -px(6), 0)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fm = option.fontMetrics
        text_w = fm.horizontalAdvance("100 %") + 6
        track = QRectF(r.left(), r.center().y() - 3, max(10.0, r.width() - text_w - 8), 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c("accent-wash"))
        p.drawRoundedRect(track, 3, 3)
        p.setBrush(rows.c("accent"))
        p.drawRoundedRect(QRectF(track.left(), track.top(), track.width() * max(0.0, min(pct, 100.0)) / 100, 6), 3, 3)
        p.setPen(rows.c("ink"))
        p.drawText(QRectF(track.right() + 8, r.top(), text_w, r.height()),
                   int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), scrub.shown(option.text))
        p.restore()


class EpisodeBars(QWidget):
    """A title's new words, episode by episode: a bar each, its share of the most; an episode with none (ready to
    watch) a small tick on the line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.unit = "episode"
        self.setFixedHeight(px(64))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)

    def sizeHint(self):
        return QSize(px(220), px(64))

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
        return plural(strings.STATS_DETAIL_EP_TIP, self.values[i]).format(unit=self.unit.capitalize(), i=i + 1,
                                                                          n=n(self.values[i]))

    def mouseMoveEvent(self, event):
        i = self.index_at(event.position().x())
        self.setToolTip(self.tip(i) if i is not None else "")
        super().mouseMoveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0, 0, 0, -px(8))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c("line-hi"))
        p.drawRect(QRectF(r.left(), r.bottom() - 1, r.width(), 1))
        if not self.values:
            p.end()
            return
        top = max(max(self.values), 1)
        slot = r.width() / len(self.values)
        gap = min(3.0, slot * 0.25)
        for k, v in enumerate(self.values):
            x = r.left() + k * slot + gap / 2
            w = max(1.0, slot - gap)
            if v == 0:                                    # ready: a tick under the line
                cx, y = x + w / 2, r.bottom() + px(4)
                tick = QPainterPath(QPointF(cx - px(3), y))
                tick.lineTo(QPointF(cx - px(1), y + px(2)))
                tick.lineTo(QPointF(cx + px(3.5), y - px(2.5)))
                pen = QPen(rows.c("ink-dim"), 1.4)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(tick)
                p.setPen(Qt.PenStyle.NoPen)
                continue
            h = max(3.0, (r.height() - 2) * v / top)
            p.setBrush(rows.c("accent-deep"))
            p.drawRoundedRect(QRectF(x, r.bottom() - 1 - h, w, h), 2, 2)
        p.end()


class _Cut(QWidget):
    """A cut's ground (the picked title beside the table)."""

    def paintEvent(self, _event):
        p = QPainter(self)
        sc.paint_cut(p, QRectF(self.rect()), px(9))
        p.end()


class TitleCover(QWidget):
    """5A (Sonic, 2026-12-19): the picked title's cover beside its name in the panel — the picture already on this
    computer (`covers.decoded`, never asked online: the Stats tab's rule), else the app's generated cover; painted
    again when its decode lands."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.title, self.ref = "", None
        self.setFixedSize(round(size("stats-detail-cover-w")), round(size("stats-detail-cover-h")))

    def _landed(self):                                    # (a decode that lands after the panel went: none)
        from PyQt6 import sip
        if not sip.isdeleted(self):
            self.update()

    def set_cover(self, title, ref):
        title, ref = title or "", tuple(ref) if ref else None
        if (title, ref) != (self.title, self.ref):
            self.title, self.ref = title, ref
            self.update()

    def paintEvent(self, _event):
        from app import theme
        from app.qt import covers as qcovers
        from app.services.view_rows import CoverRef
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r, dpr = QRectF(self.rect()), self.devicePixelRatioF()
        pix = None
        if self.ref:
            try:
                pix = qcovers.decoded(CoverRef(*self.ref), self.width(), self.height(), dpr, "tile",
                                      on_ready=self._landed, online=False)
            except Exception:                             # noqa: BLE001 — a bad record: the generated cover
                pix = None
        if pix is None:
            pix = rows.cover(self.title, self.width(), self.height(), dpr, large=True)
        radius = theme.RADII["cover-tile"]
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        p.save()
        p.setClipPath(path)
        p.drawPixmap(self.rect(), pix)
        p.restore()
        p.setPen(QPen(rows.c("line"), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        p.end()


class MediaSection(Slab):
    """*How well do you know each title?*"""

    def __init__(self, tint, parent=None):
        super().__init__("media", tint, parent)
        self.rows = []                                    # every title, as last read
        self.shown = []                                   # the table's, sorted and filtered
        self.sort = "easiest"
        self.way = FIRST_WAY.get(self.sort, Qt.SortOrder.DescendingOrder)
        self.sort_pressed = False                         # a head pressed: the learner's order, kept through a filter
        self.status = "current"                         # what to watch next: Current first (All a press away)
        self.kind = None
        self.picked = None                                # the picked title's key
        self.filled = None                                # the table's rows as last filled (keys, how many)
        controls = QHBoxLayout()
        controls.setSpacing(px(14))
        self.statuses = sc.Choice(strings.STATS_STATUS_CHOICE, self.status, name=strings.STATS_STATUS_CHOICE_NAME,
                                  tooltip=strings.STATS_STATUS_TIP, parent=self.inner)
        self.statuses.changed.connect(self._status)
        controls.addWidget(self.statuses)
        self.kinds = Chips(self.inner)
        self.kinds.picked.connect(self._kind)
        controls.addWidget(self.kinds)
        controls.addStretch(1)
        self.body.addLayout(controls)
        self.summary = label("", "settingsstate", self.inner)
        self.body.addWidget(self.summary)
        left = QWidget(self)
        lbox = QVBoxLayout(left)
        lbox.setContentsMargins(0, 0, 0, 0)
        self.table = QTreeWidget(left)
        self.table.setObjectName("statstable")
        self.table.setAccessibleName(strings.STATS_MEDIA)
        self.table.setRootIsDecorated(False)
        self.table.setUniformRowHeights(True)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setColumnCount(len(strings.STATS_COLUMNS))
        self.table.setHeaderLabels(list(HEADS))
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        header = self.table.header()
        header.setStretchLastSection(False)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.sectionClicked.connect(self._head)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
        for col, tip in enumerate(strings.STATS_COLUMN_TIPS):
            key = strings.STATS_SORT_BY.get(col)
            self.table.headerItem().setToolTip(col, strings.STATS_SORT_TIP.format(help=strings.STATS_SORT_HELP[key])
                                               if key else tip)
        two = _Two(self.table)
        self.table.setItemDelegateForColumn(0, two)
        self.table.setItemDelegateForColumn(1, _PctBar(self.table))
        self.table.setItemDelegateForColumn(2, two)
        self.table.setItemDelegateForColumn(3, two)
        self.table.setItemDelegateForColumn(4, two)
        self.table.itemSelectionChanged.connect(self._selected)
        lbox.addWidget(self.table)
        self.empty = label(strings.STATS_NOTHING_MATCHES, "settingsstate", left, wrap=True)
        lbox.addWidget(self.empty)
        lbox.addStretch(1)
        self.detail = self._build_detail()
        self.beside = Beside(left, self.detail, self.inner, side_name="stats-panel-w")
        self.body.addWidget(self.beside)
        self.folded.connect(lambda _o: self._fill())
        self._widths()

    def toggle_fold(self):                                # the fold is the table itself, growing in place
        super().toggle_fold()
        self.fold.setVisible(False)

    def restyle(self):
        super().restyle()
        if hasattr(self, "table"):
            self.filled = None                            # (filled again, its columns with it: `_widths`)
            self._fill()

    def _widths(self):
        """The figures' columns, each as wide as its heading or its longest figure (*next: 12 to learn* under one); the
        title takes all the rest."""
        self.table.ensurePolished()
        self.table.header().ensurePolished()
        head, cell = self.table.header().fontMetrics(), self.table.fontMetrics()
        under = {self.table.topLevelItem(i).data(3, SUB_ROLE) or "" for i in range(self.table.topLevelItemCount())}
        for col, (figures, room) in enumerate((({"100 %"}, 56), ({"100 %"}, 18), ({"00.0 / video"} | under, 18),
                                               ({"≈ 000.0"}, 18)), 1):                        # (56: the bar beside it)
            self.table.setColumnWidth(col, max(max(cell.horizontalAdvance(x) for x in figures) + px(room),
                                               max(head.horizontalAdvance(x) for x in HEADS[col].split("\n")) + px(26)))

    def _build_detail(self):
        w = _Cut(self)
        w.setAccessibleName(strings.STATS_DETAIL_NAME)
        box = QVBoxLayout(w)
        box.setContentsMargins(px(18), px(16), px(18), px(16))
        box.setSpacing(px(8))
        self.d_title = label("", "settingsrowname", w, wrap=True)
        self.d_sub = label("", "settingsstate", w)
        head = QHBoxLayout()                                        # 5A: the cover beside its name
        head.setSpacing(px(14))
        self.d_cover = TitleCover(w)
        head.addWidget(self.d_cover, 0, Qt.AlignmentFlag.AlignVCenter)
        names = QVBoxLayout()
        names.setSpacing(px(2))
        names.addStretch(1)
        names.addWidget(self.d_title)
        names.addWidget(self.d_sub)
        names.addStretch(1)
        head.addLayout(names, 1)
        box.addLayout(head)
        self.d_figs = Readout(3, w, compact=True)
        box.addWidget(self.d_figs)
        self.d_then = label("", "statsname", w, wrap=True)          # W1: then → now (round 2)
        box.addWidget(self.d_then)
        box.addSpacing(px(6))
        self.d_eps_head = label("", "statshead", w)
        box.addWidget(self.d_eps_head)
        self.d_bars = EpisodeBars(w)
        box.addWidget(self.d_bars)
        legend = QHBoxLayout()
        self.d_first = label("1", "statsfig", w)
        self.d_legend = label(strings.STATS_EPS_NONE, "statsfig", w)
        self.d_last = label("", "statsfig", w)
        legend.addWidget(self.d_first)
        legend.addStretch(1)
        legend.addWidget(self.d_legend)
        legend.addStretch(1)
        legend.addWidget(self.d_last)
        box.addLayout(legend)
        self.d_note = label("", "settingsstate", w, wrap=True)
        box.addWidget(self.d_note)
        box.addStretch(1)
        return w

    def answer(self):
        return self.answer_from({"titles": self.rows})

    @staticmethod
    def answer_from(figures):
        titles = len(figures.get("titles") or [])
        return plural(strings.STATS_ANSWER["media"], titles).format(n=n(titles)) if titles else ""

    # --- the learner's picks ------------------------------------------------------------------------------------ #
    def _head(self, col):
        key = strings.STATS_SORT_BY.get(col)
        if key is None:                                   # Title: no order of its own (the indicator stays)
            self._indicate()
            return
        first = FIRST_WAY.get(key, Qt.SortOrder.DescendingOrder)
        if key == self.sort and self.sort_pressed:
            self.way = Qt.SortOrder.AscendingOrder if self.way == Qt.SortOrder.DescendingOrder else \
                Qt.SortOrder.DescendingOrder
        else:
            self.sort, self.way = key, first
        self.sort_pressed = True
        self._fill()

    def _status(self, key):
        self.status = key
        if not self.sort_pressed:                         # Finished, untouched: the latest finished first
            self.sort = "recent" if key == "finished" else "easiest"
            self.way = FIRST_WAY.get(self.sort, Qt.SortOrder.DescendingOrder)
        self._fill()

    def _kind(self, key):
        self.kind = key
        self._fill()

    def pick(self, key):
        """Show `key`'s title beside the table (and light its row)."""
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

    def _indicate(self):
        col = COLUMN_OF.get(self.sort)
        header = self.table.header()
        header.setSortIndicatorShown(col is not None)
        if col is not None:
            header.setSortIndicator(col, self.way)

    # --- drawing ------------------------------------------------------------------------------------------------ #
    def show_figures(self, figures):
        self.rows = list(figures.get("titles") or [])
        self.then = dict(figures.get("then_now") or {})   # W1, round 2: then → now by title
        seen = {r.get("kind") for r in self.rows}
        present = [k for k in ("shows", "films", "youtube", "reading", "audio", "other") if k in seen]
        if self.kind not in present:
            self.kind = None
        self.kinds.set_chips([(k, strings.STATS_KINDS[k], strings.STATS_KIND_CHIP_TIP.format(kind=strings.STATS_KINDS[k]))
                              for k in present], self.kind)
        show(self.kinds, len(present) > 1)
        self.filled = None
        self._fill()

    def _ordered(self):
        from app.services import stats
        rows_ = stats.sort_titles(stats.filter_titles(self.rows, self.status, self.kind), self.sort)
        if self.way == FIRST_WAY.get(self.sort, Qt.SortOrder.DescendingOrder):
            return rows_
        field = {"easiest": "new", "known": "pct", "lines": "lines", "hours": "hours", "cards": "cards",
                 "recent": "done"}[self.sort]
        have = [r for r in rows_ if r.get(field) is not None]
        return have[::-1] + [r for r in rows_ if r.get(field) is None]        # none still last

    def _fill(self):
        self.shown = self._ordered()
        self._indicate()
        hours = sum(r.get("hours") or 0 for r in self.shown)
        pcts = [r["pct"] for r in self.shown if r.get("pct") is not None]
        set_text(self.summary, plural(strings.STATS_MEDIA_SUMMARY, len(self.shown)).format(
            n=len(self.shown), h=round(hours), pct=int(sum(pcts) / len(pcts))) if pcts else
            plural(strings.STATS_MEDIA_SUMMARY_SHORT, len(self.shown)).format(n=len(self.shown), h=round(hours)))
        more = max(0, len(self.shown) - IN_SIGHT)
        self.set_fold(more)
        rows_ = self.shown if self.opened else self.shown[:IN_SIGHT]       # the rest made only while the fold is open
        keys = tuple(r["key"] for r in rows_)
        if keys != self.filled:
            self.filled = keys
            self.table.blockSignals(True)
            self.table.clear()
            items = [self._item(r) for r in rows_]
            self.table.addTopLevelItems(items)
            self.table.blockSignals(False)
            self._widths()
        self._height(len(rows_))
        show(self.table, self.shown)
        set_text(self.empty, strings.STATS_NOTHING_MATCHES if self.rows else strings.STATS_NO_TITLES)
        show(self.empty, not self.shown)
        show(self.detail, keys)
        if keys:
            self.pick(self.picked if self.picked in keys else keys[0])

    def _item(self, r):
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
        if r.get("ready"):
            item.setData(3, SUB_ROLE, strings.STATS_READY_ROW.format(n=r["ready"]))
        elif self.status == "ready" and r.get("next_learn") is not None:     # ✓ Ready's fallback (OPEN 72 c)
            item.setData(3, SUB_ROLE, strings.STATS_LEARN_ROW.format(n=r["next_learn"]))
        item.setToolTip(0, r["title"])
        return item

    def _height(self, count):
        """The table as tall as its rows (opened: at most OPEN_MOST, the rest scrolled inside it)."""
        row = size("stats-table-row")
        if self.table.topLevelItemCount():
            row = max(row, self.table.sizeHintForRow(0))
        rows_ = min(count, OPEN_MOST) if self.opened else count
        self.table.setFixedHeight(self.table.header().sizeHint().height() + rows_ * row + 2)

    def _show_detail(self):
        r = next((r for r in self.rows if r["key"] == self.picked), None)
        if r is None:
            return
        u = unit(r.get("kind"))
        units = u + "s"
        set_text(self.d_title, r["title"])
        self.d_cover.set_cover(r["title"], r.get("cover"))
        set_text(self.d_sub, strings.STATS_DETAIL_SUB.format(kind=strings.STATS_KINDS.get(r.get("kind"), ""),
                                                             n=r.get("episodes") or 0,
                                                             units=u if r.get("episodes") == 1 else units))
        self.d_figs.set_cells([
            (strings.STATS_PCT.format(pct=int(r["pct"])) if r.get("pct") is not None else "–", strings.STATS_DETAIL_KNOWN),
            (n(r.get("cards") or 0), strings.STATS_DETAIL_CARDS),
            (strings.STATS_DETAIL_HOURS_VALUE.format(h=float(r.get("hours") or 0)), strings.STATS_DETAIL_HOURS)])
        tn = getattr(self, "then", {}).get(r["key"])
        set_text(self.d_then, strings.STATS_THEN_NOW[tn[2]].format(then=int(tn[0]), now=int(tn[1]),
                                                                   month=_month_name(tn[3])) if tn else "")
        show(self.d_then, tn)
        eps = r.get("eps") or []
        set_text(self.d_eps_head, strings.STATS_DETAIL_EPS.format(unit=u))
        self.d_bars.set_values(eps, u)
        set_text(self.d_last, str(len(eps)) if eps else "")
        for x in (self.d_eps_head, self.d_bars, self.d_first, self.d_last):
            show(x, eps)
        show(self.d_legend, eps and 0 in eps)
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
        set_text(self.d_note, note)
