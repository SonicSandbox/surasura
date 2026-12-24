"""The Settings page's frame (the Settings revamp, S3; DESIGN-LANGUAGE § 2.1–2.2, r7's page and Tools r2's switch): the
painted pieces the page (`settings_page`) lays out around its chapters. Nothing here reads or writes a setting.

- **`ListLine`** — a line of the quiet list: the chapter's name and nothing else. The lit one (where you are) carries a
  2.5 px iris bar at its left; under the pointer it shows its chapter's answer at its right (`answer`, asked of the
  page as the pointer comes in), dim. No gem (the changed mark is ruled B: none).
- **`SwitchTab`** — *Settings* · *Tools* above the list: the chosen one in bright ink with the vein under it.
- **`ActLead`** — an act's lead over its first chapter: a small aquamarine gem, the act's name in caps, then a groove.
- **`Route`** — *Your setup*: the eight route chapters as stones on one string, each with its name and answer (cut =
  answered, ring = next, rock = to come: the route's progress, `settings_walk`), and *▶ Walk it again* (or *▶ Carry
  on*) at its head's right. A stone is a button: a press goes to its chapter. `compact` (S4, walking): the stones
  smaller, names only, no head — pinned over the chapter walked.
- **`FoldGlyph`** — the fold's handle: three gems on their channels, the count and a chevron (› closed, ⌄ open). No
  word; its tooltip names it.
- **`RoomBar`** — a page's scroll bar that keeps its room (Settings, Stats): the page's width never moves with its height.
"""
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QFontMetricsF, QPainter, QPainterPath, QPalette, QPen
from PyQt6.QtWidgets import (QAbstractButton, QHBoxLayout, QLabel, QPushButton, QScrollBar, QSizePolicy, QVBoxLayout,
                             QWidget)

from app import scrub, theme
from app.qt import style
from app.qt import settings_controls as sc
from app.qt import settings_strings as S


def _f():
    return theme.text_factor(style.current()[1])


def _px(n):
    return round(n * _f())


def _size(name):
    return theme.size(name, style.current()[1])


class RoomBar(QScrollBar):
    """The up-and-down bar of a page whose height changes under the hand (`RoomBar.give(scroll)`): always in its place,
    drawing nothing while there is nothing to scroll. One that comes and goes made the page 10 px wider and narrower as
    a tool's panel shut and opened: every tile laid out and painted again for each press."""

    @classmethod
    def give(cls, scroll):
        scroll.setVerticalScrollBar(cls(scroll))
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)

    def paintEvent(self, event):
        if self.maximum() > self.minimum():
            super().paintEvent(event)


class Elided(QLabel):
    """One line of words cut with … at its width (Stats' words and titles): one line high whatever it says, never wider
    than the room it is given — new words never move the page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)

    def paintEvent(self, event):
        if not self.text():
            return
        p = QPainter(self)
        rect = self.contentsRect()
        # (scrubbed before it is cut: a folder or profile name in a picture never shows half)
        words = self.fontMetrics().elidedText(scrub.shown(self.text()), Qt.TextElideMode.ElideRight, rect.width())
        self.style().drawItemText(p, rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                                  self.palette(), self.isEnabled(), words, QPalette.ColorRole.WindowText)
        p.end()


class ListLine(QPushButton):
    """One chapter in the quiet list (stylesheet `settingslistline`): its name; lit, the iris bar at its left; under
    the pointer, its answer at its right (`answer_of(chapter)` asked as the pointer comes in: a pure read)."""

    def __init__(self, chapter, name, answer_of, parent=None):
        super().__init__(name.replace("&", "&&"), parent)     # "&" shown, never a mnemonic
        self.setObjectName("settingslistline")
        self.chapter = chapter
        self.answer_of = answer_of
        self.answer = ""
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _read_answer(self):
        """Its answer asked now; a screen reader hears it after the name (the hover's words, on focus too)."""
        answer = self.answer_of(self.chapter) or ""
        if answer != self.answer:
            self.answer = answer
            self.setAccessibleDescription(answer)

    def enterEvent(self, event):
        self._read_answer()
        self.update()
        super().enterEvent(event)

    def focusInEvent(self, event):
        self._read_answer()
        super().focusInEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if self.isChecked():                              # the lit line: the iris bar at its left
            h = self.height() - 2 * _px(6)
            sc.paint_vein(p, QRectF(0, (self.height() - h) / 2, theme.SETTINGS_VEIN["height"], h), vertical=True)
        if self.underMouse() and self.answer:
            p.setFont(sc._font("settings-state"))
            p.setPen(sc._c(theme.SETTINGS_TEXT["help"]))
            name = QFontMetricsF(self.font()).horizontalAdvance(self.text()) + _px(9) + _px(12)
            room = QRectF(name, 0, self.width() - name - _px(9), self.height())
            words = QFontMetricsF(p.font()).elidedText(scrub.shown(self.answer), Qt.TextElideMode.ElideRight,
                                                       int(room.width()))
            p.drawText(room, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), words)
        p.end()


class SwitchTab(QPushButton):
    """*Settings* or *Tools* (stylesheet `settingsswitch`): checked, its ink bright and the vein under its words."""

    def __init__(self, words, tip, parent=None):
        super().__init__(words, parent)
        self.setObjectName("settingsswitch")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tip)
        self.setAccessibleName(words)
        # never squeezed under its words: a quiet list taller than the page (Large text, a short window) took its height
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            p = QPainter(self)
            h = theme.SETTINGS_VEIN["height"]
            sc.paint_vein(p, QRectF(0, self.height() - h - 1, self.width(), h))
            p.end()


class ActLead(QWidget):
    """An act's lead: a small aquamarine gem (`SUITE["surasura"]`), the act's name in caps, then a groove to the
    column's edge. No band, no colour, no summary. `words`: a lead of its own instead of an act's (the getting-ready
    slab's version, FIRST-START)."""

    def __init__(self, act, parent=None, words=None):
        super().__init__(parent)
        self.act = act
        self.words = words or S.HEADS[act]
        self.setAccessibleName(self.words)
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)

    def sizeHint(self):
        return QSize(_px(200), round(QFontMetricsF(sc._font("settings-act")).height() + _px(8)))

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        gem = _px(9)
        mid = self.height() / 2
        base, light, edge = theme.SUITE["surasura"]
        sc.paint_gem(p, QPointF(gem / 2 + 1, mid), gem, gem, style.qcolor(base), style.qcolor(edge),
                     style.qcolor(light))
        font = sc._font("settings-act")
        font.setLetterSpacing(font.SpacingType.PercentageSpacing, 110)
        p.setFont(font)
        p.setPen(sc._c(theme.SETTINGS_TEXT["group"]))
        text = self.words.upper()
        x = gem + _px(10)
        p.drawText(QRectF(x, 0, self.width() - x, self.height()), int(Qt.AlignmentFlag.AlignVCenter), text)
        x += QFontMetricsF(font).horizontalAdvance(text) + _px(14)
        if x < self.width():                                 # the groove, then its lit lip
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            y = round(mid)
            p.fillRect(QRectF(x, y, self.width() - x, 1), sc._c("groove"))
            p.fillRect(QRectF(x, y + 1, self.width() - x, 1), sc._c("groove-lip"))
        p.end()


# --- the route ------------------------------------------------------------------------------------------------------ #
_STONES = {}
_STONE_BOX = 28.0                                      # r7's stone symbol, `viewBox="-14 -14 28 28"`


def _stone(state, seed):
    """A route stone's display list and its box (`stone_shapes`, Anki's sapphire), made once per (state, seed)."""
    key = (state, seed)
    if key not in _STONES:
        from app import stone_shapes
        ops = list(stone_shapes.stone_ops("rock" if state == "ring" else state, "sapphire", seed))
        pts = [pt for op in ops if op[0] == "fill" for pt in op[1]]
        xs, ys = [pt[0] for pt in pts], [pt[1] for pt in pts]
        if state == "ring":                              # the next one: the window's ring round its rock
            ops += stone_shapes.ring_ops()
            xs, ys = xs + [-13.0, 13.0], ys + [-13.0, 13.0]
        _STONES[key] = (tuple(ops), (min(xs), min(ys), max(xs), max(ys)))
    return _STONES[key]


class RouteStone(QAbstractButton):
    """One route chapter: its stone over the string, its name, its answer under it. A press goes to its chapter."""

    def __init__(self, chapter, seed, parent=None, compact=False):
        super().__init__(parent)
        self.chapter = chapter
        self.seed = seed
        self.compact = compact                         # walking (S4): smaller, its name only
        self.state = "cut"
        self.answer = ""
        self.name = S.ROUTE_NAMES[chapter]
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(self.name)
        # (it may shrink to its least, `minimumSizeHint`: its answer is elided to its width. A button's own policy
        # made each stone's whole answer the least, and the eight answers widened the page past its view at Large)
        policy = self.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Preferred)
        self.setSizePolicy(policy)
        self._describe()

    def _describe(self):
        """Its tooltip (its name first: an icon-only control's) and what a screen reader hears after the name."""
        if self.compact:                               # walking: names only — its state is what it says
            said = S.ROUTE_STATES[self.state]
            self.setToolTip(S.ROUTE_STONE_TIP.format(name=self.name, answer=said, section=S.SECTIONS[self.chapter]))
            self.setAccessibleDescription(said)
            return
        self.setToolTip(S.ROUTE_STONE_TIP.format(name=self.name, answer=self.answer or S.ROUTE_UNSAID,
                                                 section=S.SECTIONS[self.chapter]))
        self.setAccessibleDescription(S.ROUTE_STONE_SAID.format(answer=self.answer, state=S.ROUTE_STATES[self.state])
                                      if self.answer else S.ROUTE_UNSAID)            # never "not set · answered"

    def set_answer(self, answer, state):
        """Its answer and its state ('cut' · 'ring' · 'rock') — repainted only when either moved."""
        if (answer, state) == (self.answer, self.state):
            return False
        self.answer, self.state = answer, state
        self._describe()
        self.update()
        return True

    def stone_height(self):
        return _size("settings-route-stone-walk" if self.compact else "settings-route-stone")

    def stone_scale(self):
        """Pixels a shape unit: the stone's box is r7's 28 units round its centre (`viewBox="-14 -14 28 28"`), so a
        stone draws ~16–20 px in its 31.5 and the ring round it ~27 — not the stone itself stretched to the box."""
        return self.stone_height() / _STONE_BOX

    def said(self):
        """The answer under the stone: an answered (cut) stone's only — a ring or a rock is still to come (r7's
        newcomer route), and the walking route shows names alone."""
        return self.answer if self.state == "cut" and not self.compact else ""

    def sizeHint(self):
        name = QFontMetricsF(sc._font("settings-row-name"))
        line = QFontMetricsF(sc._font("settings-state"))
        width = max(name.horizontalAdvance(self.name), line.horizontalAdvance(self.answer or "")) + _px(8)
        under = 0 if self.compact else line.height() + _px(4)      # (room kept for an answer: a stone cut later)
        return QSize(round(width), round(self.stone_height() + _px(6 if self.compact else 10) + name.height() + under))

    def minimumSizeHint(self):
        return QSize(_px(40), self.sizeHint().height())

    def paintEvent(self, _event):
        from app.qt import stones
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        side = self.stone_height()
        ops, _box = _stone(self.state, self.seed)
        k = self.stone_scale()
        p.save()
        p.translate(self.width() / 2, side / 2)
        p.scale(k, k)
        stones.paint_ops(p, ops)
        p.restore()
        y = side + _px(6 if self.compact else 10)
        name = sc._font("settings-row-name")
        p.setFont(name)
        p.setPen(sc._c(theme.SETTINGS_TEXT["label" if self.state != "rock" else "help"]))     # a rock's name dim
        h = QFontMetricsF(name).height()
        p.drawText(QRectF(0, y, self.width(), h), int(Qt.AlignmentFlag.AlignHCenter), self.name)
        if self.said():
            line = sc._font("settings-state")
            p.setFont(line)
            p.setPen(sc._c(theme.SETTINGS_TEXT["help"]))
            words = QFontMetricsF(line).elidedText(scrub.shown(self.said()), Qt.TextElideMode.ElideRight, self.width())
            p.drawText(QRectF(0, y + h, self.width(), QFontMetricsF(line).height() + 2),
                       int(Qt.AlignmentFlag.AlignHCenter), words)
        if self.hasFocus():
            sc.paint_ring(p, QRectF(self.rect()), theme.RADII["settings-tile"])
        p.end()


class Route(QWidget):
    """*Your setup* (the first place to look): its head (*▶ Walk it again* at its right: `walk` on its press), then the
    eight stones on one string. `pressed(chapter)` on a stone's press. `compact` (walking): the stones alone."""
    pressed = pyqtSignal(str)
    walk = pyqtSignal()

    def __init__(self, chapters, parent=None, compact=False):
        super().__init__(parent)
        self.setAccessibleName(S.ROUTE_HEAD)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.head = self.walk_button = None
        if not compact:
            top = QHBoxLayout()
            top.setContentsMargins(0, 0, 0, 0)
            self.head = QLabel(S.ROUTE_HEAD, self)
            self.head.setObjectName("settingsroutehead")
            top.addWidget(self.head)
            top.addStretch(1)
            self.walk_button = sc.Door(S.WALK_AGAIN, tooltip=S.WALK_AGAIN_TIP, parent=self)
            self.walk_button.clicked.connect(lambda _c=False: self.walk.emit())
            top.addWidget(self.walk_button)
            box.addLayout(top)
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        self.stones = {}
        for i, chapter in enumerate(chapters):
            stone = RouteStone(chapter, 1 + i, self, compact)
            stone.clicked.connect(lambda _c=False, c=chapter: self.pressed.emit(c))
            self.stones[chapter] = stone
            line.addWidget(stone, 1)
        box.addLayout(line)
        self.restyle()

    def restyle(self):
        self.layout().setSpacing(_px(16))
        for stone in self.stones.values():
            stone.updateGeometry()

    def show_answers(self, answers, states=None):
        """[(chapter, answer)] in the route's order; `states` {chapter: 'cut' | 'ring' | 'rock'} (the route's progress,
        `settings_walk.states`; a chapter it doesn't name is cut). -> the chapters repainted."""
        states = states or {}
        return [chapter for chapter, answer in answers
                if chapter in self.stones and self.stones[chapter].set_answer(answer, states.get(chapter, "cut"))]

    def set_walk(self, carry_on):
        """The head's button: *▶ Carry on* while a walk waits part-way, else *▶ Walk it again* (only when it moved)."""
        if self.walk_button is None:
            return
        words, tip = (S.WALK_ON, S.WALK_ON_TIP) if carry_on else (S.WALK_AGAIN, S.WALK_AGAIN_TIP)
        if self.walk_button.text() != words:
            self.walk_button.setText(words)
            self.walk_button.setToolTip(tip)
            self.walk_button.setAccessibleName(words)

    def paintEvent(self, _event):
        """The string between the first stone's centre and the last's, behind them (`ROW_COLOURS["string"]`)."""
        shown = [s for s in self.stones.values() if not s.isHidden()]
        if len(shown) < 2:
            return
        p = QPainter(self)
        first, last = shown[0].geometry(), shown[-1].geometry()
        y = first.top() + shown[0].stone_height() / 2
        p.setPen(QPen(style.qcolor(theme.ROW_COLOURS["string"]), 1))
        p.drawLine(QPointF(first.center().x(), y), QPointF(last.center().x(), y))
        p.end()


class FoldGlyph(QAbstractButton):
    """The fold's handle (stylesheet-free, painted): three sapphire gems on their channels, the count, a chevron (›
    closed, ⌄ open). Its tooltip names it; a screen reader hears *More options · N*."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsmore")
        self.opened = False
        self.count = 0
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(S.MORE_TIP)
        self.setAccessibleName(S.MORE_TIP)
        self.setAccessibleDescription(S.MORE_COUNT.format(n=0))

    def enterEvent(self, event):                           # lit under the pointer (`underMouse` in the paint)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def set_state(self, opened, count):
        if (opened, count) == (self.opened, self.count):
            return False
        self.opened, self.count = opened, count
        self.setToolTip(S.FEWER_TIP if opened else S.MORE_TIP)
        self.setAccessibleName(S.FEWER_TIP if opened else S.MORE_TIP)
        self.setAccessibleDescription(S.MORE_COUNT.format(n=count))
        self.updateGeometry()
        self.update()
        return True

    def _parts(self):
        fm = QFontMetricsF(sc._font("settings-fold-count", tabular=True))
        glyph = _px(19)
        count = fm.horizontalAdvance(str(self.count)) if self.count else 0
        return glyph, count, _px(8)

    def sizeHint(self):
        glyph, count, chev = self._parts()
        gap = _px(9)
        return QSize(round(glyph + (gap + count if count else 0) + gap + chev + _px(4)), _px(26))

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        glyph, count, chev = self._parts()
        mid = self.height() / 2
        lit = self.underMouse() or self.hasFocus() or self.opened
        channel = sc._c("ink-dim" if lit else "ink-faint")
        gem = _px(6)
        for row, at in ((-1, 0.68), (0, 0.30), (1, 0.55)):     # three channels, a gem on each (r7's ⁂ handle)
            y = mid + row * _px(5.5)
            p.setPen(QPen(channel, 1.2))
            p.drawLine(QPointF(_px(2), y), QPointF(glyph, y))
            sc.paint_gem(p, QPointF(_px(2) + (glyph - _px(2)) * at, y), gem, gem * 0.9, sc._c("gem-sapphire"),
                         sc._c("gem-sapphire-shade"), sc._c("gem-sapphire-facet"))
        x = glyph + _px(9)
        if self.count:
            p.setFont(sc._font("settings-fold-count", tabular=True))
            p.setPen(sc._c(theme.SETTINGS_TEXT["help"]))
            p.drawText(QRectF(x, 0, count + 2, self.height()), int(Qt.AlignmentFlag.AlignVCenter), str(self.count))
            x += count + _px(9)
        path = QPainterPath()                                # the chevron: › closed, ⌄ open
        h = chev / 2
        if self.opened:
            path.moveTo(x, mid - h / 2)
            path.lineTo(x + h, mid + h / 2)
            path.lineTo(x + 2 * h, mid - h / 2)
        else:
            path.moveTo(x + h / 2, mid - h)
            path.lineTo(x + h * 1.5, mid)
            path.lineTo(x + h / 2, mid + h)
        pen = QPen(sc._c(theme.SETTINGS_TEXT["more"]), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        if self.hasFocus():
            sc.paint_ring(p, QRectF(self.rect()), 4)
        p.end()
