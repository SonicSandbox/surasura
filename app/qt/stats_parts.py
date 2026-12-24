"""The Stats tab's shared parts (STATS-ADAPT, 2026-12-17; the design language's frame, TheForge
tracks/window/work/stats-adapt/DESIGN.md): a section's slab (its question, its ?, a big count at its right, its body,
the fold), the readout box, a picture beside its rows (stacked when the column is narrow), a stone, a thin bar, a
title's bar row and a row of kind chips. Every word is a label or a tooltip; the painted parts paint shapes only, in the
theme's colours by name."""
from contextlib import contextmanager

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (QApplication, QBoxLayout, QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                             QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from app import theme
from app.qt import rows, strings, style, tooltip
from app.qt import settings_controls as sc
from app.qt import settings_frame as frame


def f():
    return theme.text_factor(style.current()[1])


READING_ICON = "book"            # Reading's hours mark (`rows.icon`): they come from your reading speed


def px(value):
    return round(value * f())


def size(name):
    return round(theme.size(name, style.current()[1]))


def n(value):
    """A count as the tab writes one: 15,406."""
    return f"{int(value):,}"


def plural(form, count):
    """A (one, many) pair of strings -> the one that fits `count`."""
    return form[0] if count == 1 else form[1]


def label(text, name, parent, wrap=False):
    w = style.styled(QLabel(text, parent), name)
    w.setWordWrap(wrap)
    return w


class CutLine(frame.Elided):
    """A line whose words can be any length (a title in it): whole while there is room, then it ends in … and its hover
    says it whole. It asks its row for `most` at the most: a long one made the page wider than the window, and what
    stood last was cut off (STATS-SMALL)."""

    def __init__(self, most, parent=None):
        self.most = most
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def minimumSizeHint(self):
        hint = self.sizeHint()
        return QSize(min(hint.width(), px(self.most)), hint.height())

    def setText(self, words):
        super().setText(words)
        self._hover()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._hover()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._hover()

    def _hover(self):
        """Its own hover only while it is cut; else the tile's under it (a press is the tile's either way)."""
        cut = self.width() < self.sizeHint().width()
        whole = self.text() if cut else ""
        if self.toolTip() != whole:
            self.setToolTip(whole)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not cut)


def set_text(w, text):
    """A label's words, set only when they changed (a read that changed nothing repaints nothing)."""
    if w.text() != text:
        w.setText(text)


def show(w, on):
    if w.isHidden() == bool(on):
        w.setVisible(bool(on))


def stone(p, centre, height, state, seed):
    """One of the window's stones (`stone_shapes`, the route's sapphire): 'cut' (reached) · 'rock' (to come) · 'ring'
    (you are here), its 28-unit box drawn `height` high round `centre`."""
    from app.qt import stones
    ops, _box = frame._stone(state, seed)
    k = height / frame._STONE_BOX
    p.save()
    p.translate(centre)
    p.scale(k, k)
    stones.paint_ops(p, ops)
    p.restore()


_OUTLINES = {}


def outline(p, centre, height, seed):
    """A stone not reached yet as its outline alone (round 2's record and *Next*): the cut stone's silhouette (its
    faces united, made once per seed), stroked thin in `ink-faint` (decoration), no fill."""
    from PyQt6.QtGui import QPainterPath, QPolygonF
    path = _OUTLINES.get(seed)
    if path is None:
        ops, _box = frame._stone("cut", seed)
        path = QPainterPath()
        for op in ops:
            if op[0] in ("fill", "plane"):
                face = QPainterPath()
                face.addPolygon(QPolygonF([QPointF(x, y) for x, y in op[1]]))
                path = path.united(face)
        path = _OUTLINES[seed] = path.simplified()
    k = height / frame._STONE_BOX
    p.save()
    p.translate(centre)
    p.scale(k, k)
    pen = QPen(rows.c("ink-faint"), 1.2 / k)            # (`line-hi` was lost on the tint in the shots)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.restore()


class Gem(QWidget):
    """A Houseki member's small gem (`theme.SUITE`), where that member touches the page: Piyo's jade before Piyo's
    question — the page's one sprinkle."""

    def __init__(self, member, parent=None):
        super().__init__(parent)
        self.member = member
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(px(14), px(14))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        base, light, edge = theme.SUITE[self.member]
        side = min(self.width(), self.height()) - 2
        sc.paint_gem(p, QPointF(self.width() / 2, self.height() / 2), side, side, style.qcolor(base),
                     style.qcolor(edge), style.qcolor(light))
        p.end()


class Face(QLabel):
    """A Houseki member's own picture (round 5, DESIGN5 § 2 B: Piyo's chick on its tile and by its question), `side`
    logical px square, from its cleared logo (`logos.logo`: decoded once, on a worker); nothing drawn until it lands,
    nothing at all when the file is missing. Still: a picture, never a moving or speaking mascot."""

    def __init__(self, member, side, parent=None):
        super().__init__(parent)
        self.member = member
        self.side = side
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.restyle()

    def restyle(self):
        from app.qt import logos
        side = px(self.side)
        self.setFixedSize(side, side)

        def got(pixmap):
            if not sip.isdeleted(self) and pixmap is not None:
                self.setPixmap(pixmap)
        logos.logo(self.member, side, got, dpr=self.devicePixelRatioF() or None)


@contextmanager
def one_pass(widget):
    """What shows or hides inside `widget` laid out once, from the page down (Settings' `_paused`, for one slab): laid
    out as it showed, a slab's parts were squeezed into its old height and grown again, each painted anew."""
    layouts, area = [], widget
    while area is not None and not isinstance(area, QScrollArea):
        if area.layout() is not None:
            layouts.append(area.layout())
        area = area.parentWidget()
    for layout in layouts:
        layout.setEnabled(False)
    try:
        yield
    finally:
        for layout in layouts:                            # deepest first: sizes asked afresh, nothing laid out yet
            layout.setEnabled(True)
            layout.invalidate()
            layout.parentWidget().updateGeometry()
        if area is not None:                              # the page at its new height, then each part at its last size
            QApplication.sendEvent(area, QEvent(QEvent.Type.LayoutRequest))


class Slab(QWidget):
    """A section (DESIGN-LANGUAGE § 2.1's chapter): a slab (`settingsslab`, every other one tinted) holding ① its
    question as its title, the ? beside it (one line, `STATS_WHY`), a big count at its right when it has one · ② its body
    (`body`: the picture, its rows, its readout) · ③ the fold: the glyph, its count and a state line; opened in place on
    the fold's darker ground (`fold_box`), `folded(opened)` told."""

    folded = pyqtSignal(bool)

    def __init__(self, key, tint, parent=None, gem=None, face=None):
        super().__init__(parent)
        style.styled(self, "settingsslab")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("tint", "true" if tint else "false")
        self.key = key
        self.opened = False
        question = strings.STATS_QUESTIONS[key]
        self.setAccessibleName(question)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.head = QWidget(self)
        head = QHBoxLayout(self.head)
        self.gem = None
        if face:                                          # round 5 B: the member's face in place of its gem
            self.gem = Face(face, 48, self.head)
            head.addWidget(self.gem, 0, Qt.AlignmentFlag.AlignVCenter)
            head.addSpacing(px(14) - head.spacing())
        elif gem:
            self.gem = Gem(gem, self.head)
            head.addWidget(self.gem, 0, Qt.AlignmentFlag.AlignVCenter)
        self.question = label(question, "settingsquestion", self.head, wrap=True)
        self.why = tooltip.AboutMark(strings.HELP_MARK, self.head)
        self.why.set_about(strings.STATS_SECTIONS[key], strings.STATS_WHY.get(key, ""))
        head.addWidget(self.question, 1000, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.why, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        self.aside = QHBoxLayout()                        # a tag at the right (Piyo's mode)
        head.addLayout(self.aside)
        counts = QVBoxLayout()
        counts.setSpacing(0)
        self.count = label("", "settingscount", self.head)
        self.count_caption = label("", "settingsstate", self.head)
        for w in (self.count, self.count_caption):
            w.setAlignment(Qt.AlignmentFlag.AlignRight)
            w.setVisible(False)
            counts.addWidget(w)
        head.addLayout(counts)
        box.addWidget(self.head)
        self.inner = QWidget(self)
        self.body = QVBoxLayout(self.inner)
        box.addWidget(self.inner)
        self.more_row = QWidget(self)
        more = QHBoxLayout(self.more_row)
        self.more = frame.FoldGlyph(self.more_row)
        self.more.clicked.connect(lambda _c=False: self.toggle_fold())
        self.more_state = label("", "settingsstate", self.more_row)
        more.addWidget(self.more)
        more.addWidget(self.more_state)
        more.addStretch(1)
        box.addWidget(self.more_row)
        self.more_row.setVisible(False)
        self.fold = style.styled(QWidget(self), "settingsfold")
        self.fold.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.fold_box = QVBoxLayout(self.fold)
        box.addWidget(self.fold)
        self.fold.setVisible(False)
        self.fold.resize(0, 0)                            # (first shown at Qt's own 100 x 30, it painted that much)
        # (as Settings' slab) a fold opened or shut paints what it uncovers and the edge that moved (`resizeEvent`),
        # never the head and the picture above it again
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
        self.restyle()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        old, new = event.oldSize(), event.size()
        if old.isValid():
            edge = theme.RADII["r"] + 2                   # the corners' radius and the borders
            if old.height() != new.height():
                self.update(0, min(old.height(), new.height()) - edge, new.width(), edge)
            if old.width() != new.width():
                self.update(min(old.width(), new.width()) - edge, 0, edge, new.height())

    def restyle(self):
        top, side = theme.SPACING["settings-slab-pad"]
        gap = theme.SPACING["settings-chapter-gap"]
        self.head.layout().setContentsMargins(px(side), px(top), px(side), px(gap))
        self.head.layout().setSpacing(px(10))
        self.body.setContentsMargins(px(side), 0, px(side), px(top))
        self.body.setSpacing(px(gap))
        self.more_row.layout().setContentsMargins(px(side), 0, px(side), px(14))
        self.more_row.layout().setSpacing(px(10))
        self.fold_box.setContentsMargins(px(side), px(18), px(side), px(top))
        self.fold_box.setSpacing(px(16))
        if self.gem is not None:
            self.gem.updateGeometry()
        self.more.updateGeometry()

    def set_count(self, figure, caption=""):
        """The big count at the head's right (e.g. *4,492* · *known*); "" hides it."""
        set_text(self.count, figure)
        set_text(self.count_caption, caption)
        show(self.count, figure)
        show(self.count_caption, figure and caption)

    def set_fold(self, count, state=""):
        """The fold's count (0: no fold) and the state line beside its glyph."""
        what = strings.STATS_FOLD_WHAT.get(self.key, "")
        if self.more.set_state(self.opened, count) or self.more.toolTip() not in (
                strings.STATS_FOLD_TIP.format(what=what), strings.STATS_FOLD_FEWER.format(what=what)):
            tip = (strings.STATS_FOLD_FEWER if self.opened else strings.STATS_FOLD_TIP).format(what=what)
            self.more.setToolTip(tip)
            self.more.setAccessibleName(tip)
        set_text(self.more_state, state)
        show(self.more_row, count)
        if not count and self.opened:
            self.toggle_fold()

    def toggle_fold(self):
        self.opened = not self.opened
        self.folded.emit(self.opened)                     # (filled before it shows: a row put into a fold in sight
        with one_pass(self):                              # laid the page out again, once a row)
            self.fold.setVisible(self.opened)
            self.set_fold(self.more.count, self.more_state.text())


class Readout(QWidget):
    """The readout box (DESIGN-LANGUAGE § 2.2, the level's): a cut holding a few figures, each big with a short
    caption under it, ribs between. Four figures go two by two when the box is narrow."""

    def __init__(self, count, parent=None, compact=False):
        super().__init__(parent)
        self.count = count
        self.compact = compact                            # small (beside Media's table): row-name figures
        self.columns = None
        self.grid = QGridLayout(self)
        self.cells = []
        for _ in range(count):
            cell = QWidget(self)
            box = QVBoxLayout(cell)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(px(2))
            figure = label("", "settingsrowname" if compact else "settingsfigure", cell)
            caption = label("", "settingsfigurecaption", cell, wrap=True)
            caption.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            box.addWidget(figure)
            box.addWidget(caption, 1)
            self.cells.append((cell, figure, caption))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.restyle()

    def restyle(self):
        side = 12 if self.compact else 22
        self.grid.setContentsMargins(px(side), px(10 if self.compact else 14), px(side), px(10 if self.compact else 14))
        self.grid.setHorizontalSpacing(px(18 if self.compact else 36))
        self.grid.setVerticalSpacing(px(14))
        self._lay(self.width() or 900, force=True)

    def _lay(self, width, force=False):
        columns = self.count if self.count < 4 or width >= px(620) else 2
        if columns == self.columns and not force:
            return
        self.columns = columns
        for cell, _f, _c in self.cells:
            self.grid.removeWidget(cell)
        for i, (cell, _f, _c) in enumerate(self.cells):
            self.grid.addWidget(cell, i // columns, i % columns)
        for c in range(4):
            self.grid.setColumnStretch(c, 1 if c < columns else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay(event.size().width())

    def set_cells(self, cells):
        """[(figure, caption[, tip])] — only what changed is set."""
        for (cell, figure, caption), parts in zip(self.cells, cells):
            set_text(figure, parts[0])
            set_text(caption, parts[1])
            tip = parts[2] if len(parts) > 2 else ""
            if cell.toolTip() != tip:
                cell.setToolTip(tip)
            name = f"{parts[0]} {parts[1]}"
            if cell.accessibleName() != name:
                cell.setAccessibleName(name)

    def paintEvent(self, _event):
        p = QPainter(self)
        sc.paint_cut(p, QRectF(self.rect()), px(10))
        p.setPen(QPen(rows.c("line"), 1))
        gap = self.grid.horizontalSpacing()
        for cell, _f, _c in self.cells:              # a rib left of every cell but a row's first
            g = cell.geometry()
            if g.left() > self.grid.contentsMargins().left() + 1:
                x = round(g.left() - gap / 2) + 0.5
                p.drawLine(QPointF(x, g.top() + 2), QPointF(x, g.bottom() - 2))
        p.end()


class Beside(QWidget):
    """A section's picture at the left and its rows at the right (`stats-side-w` wide), one under the other while the
    column is narrower than `stats-stack-at` (150 %, Large text, a small window)."""

    def __init__(self, picture, side, parent=None, side_name="stats-side-w"):
        super().__init__(parent)
        self.picture, self.side, self.side_name = picture, side, side_name
        self.lay = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        picture.setParent(self)
        side.setParent(self)
        self.lay.addWidget(picture, 1)
        self.lay.addWidget(side, 0)
        self.stacked = None
        self.restyle()

    def restyle(self):
        self.lay.setSpacing(px(32))
        self.stacked = None
        self._lay(self.width() or 900)

    def _lay(self, width):
        stacked = width < size("stats-stack-at")
        if stacked == self.stacked:
            return
        self.stacked = stacked
        self.lay.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        if stacked:
            self.side.setMinimumWidth(0)
            self.side.setMaximumWidth(16777215)
        else:
            self.side.setFixedWidth(size(self.side_name))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._lay(event.size().width())


class Bar(QWidget):
    """One thin bar: `share` of its width (0–1), in the accent, on its wash."""

    def __init__(self, height=6, parent=None):
        super().__init__(parent)
        self.share = 0.0
        self.bar_h = height
        self.setFixedHeight(px(height))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_share(self, share):
        share = max(0.0, min(1.0, share))
        if share != self.share:
            self.share = share
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect())
        p.setBrush(rows.c("accent-wash"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if self.share > 0:
            p.setBrush(rows.c("accent"))
            p.drawRoundedRect(QRectF(r.left(), r.top(), max(r.height(), r.width() * self.share), r.height()),
                              r.height() / 2, r.height() / 2)
        p.end()


class Link(QLabel):
    """A figure that opens something (round 4: the reading hours' 📖 opens *Reading speed*): the hand over it, one Tab
    stop, a click or Enter / Space emits `pressed`; its tooltip says where it goes. `icon` (a `rows.icon` kind) is
    drawn after the words, in the words' own dim ink — drawn, not a glyph: the app's font has no 📖 (round 5: tofu)."""

    pressed = pyqtSignal()
    ICON = 14                   # the drawn icon's side, and the gap before it is a third of that

    def __init__(self, text, name, parent=None, icon=None):
        super().__init__(text, parent)
        style.styled(self, name)
        self.icon = icon
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        if icon:
            self.setContentsMargins(0, 0, px(self.ICON + self.ICON // 3), 0)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.icon:
            return
        side = px(self.ICON)
        p = QPainter(self)
        box = QRectF(self.width() - side, (self.height() - side) / 2, side, side)
        rows.icon(p, self.icon, box, rows.c("ink-dim"), max(1.2, side / 10))
        p.end()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.pressed.emit()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.pressed.emit()
            return
        super().keyPressEvent(event)


class BarRows(QWidget):
    """Rows of a name, a thin bar (its share) and a figure: [(name, share 0–1, figure's words[, tip[, mark tip]])],
    made again only when they changed. A row with a mark tip (round 4: Reading's hours come from your reading speed)
    shows its figure as a `Link` with a drawn book (`READING_ICON`): a press emits `marked(name)`."""

    marked = pyqtSignal(str)

    def __init__(self, parent=None, name_w=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setColumnStretch(1, 1)
        self.name_w = name_w
        self.lines = []
        self.shown = None
        self.restyle()

    def restyle(self):
        self.grid.setHorizontalSpacing(px(14))
        self.grid.setVerticalSpacing(px(12))

    def show_rows(self, lines):
        lines = [tuple(x) for x in lines]
        if lines == self.shown:
            return
        self.shown = lines
        for parts in self.lines:
            for w in parts:
                self.grid.removeWidget(w)
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self.lines = []
        for k, line in enumerate(lines):
            title, share, words = line[:3]
            name = label(title, "statsname", self)
            if self.name_w:
                name.setMaximumWidth(px(self.name_w))
            name.setToolTip(line[3] if len(line) > 3 else title)
            bar = Bar(6, self)
            bar.set_share(share)
            mark = line[4] if len(line) > 4 else ""
            if mark:
                figure = Link(words, "statsfig", self, icon=READING_ICON)
                figure.setToolTip(mark)
                figure.setAccessibleName(strings.STATS_FIGURE_NAME.format(title=title, words=words))
                figure.setAccessibleDescription(mark)
                figure.pressed.connect(lambda title=title: self.marked.emit(title))
            else:
                figure = label(words, "statsfig", self)
            figure.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.grid.addWidget(name, k, 0)
            self.grid.addWidget(bar, k, 1, Qt.AlignmentFlag.AlignVCenter)
            self.grid.addWidget(figure, k, 2)
            self.lines.append((name, bar, figure))


_SWATCHES = {}


def swatch(colour, dashed=False):
    """A chip's swatch (the bars' legend): a small square of the theme's `colour` — `dashed`, the empty channel's
    outline (*Not in your library*) — painted once a theme, text size and screen."""
    side, dpr = px(10), 2.0
    key = (style.current(), colour, dashed, side)
    icon = _SWATCHES.get(key)
    if icon is None:
        pm = QPixmap(round(side * dpr), round(side * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(0.5, 0.5, side - 1, side - 1)
        if dashed:
            pen = QPen(rows.c("line-hi"), 1)
            pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(rows.c(colour))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rows.c(colour))
        p.drawRoundedRect(r, px(2), px(2))
        p.end()
        icon = _SWATCHES[key] = QIcon(pm)
    return icon


class Chips(QWidget):
    """A row of kind chips (DESIGN-LANGUAGE § 2.2): none lit is every kind; a press lights one, a press on the lit one
    puts it out. `picked(key or None)`. `set_chips([(key, words, tip)])` makes them again only when they changed; a
    chip `(key, words, tip, swatch)` carries its swatch (`swatch`: the JLPT bars' legend, STATS-BUILD 4A)."""

    picked = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(px(6))
        self.group = QButtonGroup(self)
        self.group.setExclusive(False)
        self.buttons = {}
        self.key = None
        self.made = None

    def set_chips(self, chips, key=None):
        chips = [tuple(c) for c in chips]
        same = self.made is not None and [(c[0], c[3:]) for c in chips] == [(c[0], c[3:]) for c in self.made]
        if chips != self.made and same:                   # the same chips, new figures (a level switch): in place
            self.made = chips
            for k, words, tip, *_mark in chips:
                b = self.buttons[k]
                if b.text() != words.replace("&", "&&"):
                    b.setText(words.replace("&", "&&"))
                if b.toolTip() != tip:
                    b.setToolTip(tip)
        elif chips != self.made:
            self.made = chips
            for b in self.buttons.values():
                self.group.removeButton(b)
                self.row.removeWidget(b)
                b.hide()
                b.setParent(None)
                b.deleteLater()
            self.buttons = {}
            for k, words, tip, *mark in chips:
                b = QPushButton(words.replace("&", "&&"), self)       # "&" shown, never a mnemonic
                if mark and mark[0]:
                    b.setIcon(swatch(*mark[0]) if isinstance(mark[0], tuple) else swatch(mark[0]))
                    b.setIconSize(QSize(px(10), px(10)))
                b.setProperty("kind", "statschip")
                b.setCheckable(True)
                b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setToolTip(tip)
                b.clicked.connect(lambda _c=False, k=k: self._pick(k))
                self.group.addButton(b)
                self.row.addWidget(b)
                self.buttons[k] = b
        self.choose(key if key in self.buttons else None)

    def choose(self, key):
        """Light `key` (None: none) without telling anyone."""
        self.key = key
        for k, b in self.buttons.items():
            if b.isChecked() != (k == key):
                b.setChecked(k == key)

    def _pick(self, key):
        self.choose(None if key == self.key else key)
        self.picked.emit(self.key)
