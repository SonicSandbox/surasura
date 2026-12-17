"""The Stats tab's small shared parts (`stats_page` and its sections): a number's words, a slab, a label, a row of
chips (one picked, a signal with its key) and the section heading."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app.qt import style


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


def slab(parent, margins=(18, 16, 18, 16), spacing=10, name="settingsslab"):
    """A card's ground (Settings' slab, or `name`'s) and its column -> (widget, layout)."""
    w = style.styled(QWidget(parent), name)
    w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    box = QVBoxLayout(w)
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    return w, box


def well(parent):
    """A sunk box inside a slab (a detail's figure) -> (widget, layout)."""
    w = style.styled(QWidget(parent), "statswell")
    w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    box = QVBoxLayout(w)
    box.setContentsMargins(10, 8, 10, 8)
    box.setSpacing(2)
    return w, box


def heading(parent, title, sub=""):
    """A section's heading and the line under it -> (widget, its sub label)."""
    w = QWidget(parent)
    box = QVBoxLayout(w)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(4)
    box.addWidget(label(title, "statshero", w))
    line = label(sub, "statsherosub", w, wrap=True)
    box.addWidget(line)
    return w, line


class Chips(QWidget):
    """A row of chips, one picked at a time: `picked(key)` when the learner picks one. `set_chips([(key, words,
    tip)])` makes them again (a filter whose choices come from the figures), keeping the pick when it's still there."""

    picked = pyqtSignal(str)

    def __init__(self, title=None, parent=None):
        super().__init__(parent)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(6)
        if title:
            head = label(title.upper(), "statseyebrow", self)
            head.setMinimumWidth(46)
            self.row.addWidget(head)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        self.key = None
        self._tail = None

    def set_chips(self, chips, key=None):
        for b in self.buttons.values():
            self.group.removeButton(b)
            b.hide()                                      # gone at once, never beside its new self
            b.setParent(None)
            b.deleteLater()
        self.buttons = {}
        if self._tail is not None:
            self.row.removeItem(self._tail)
        for k, words, tip in chips:
            b = QPushButton(words.replace("&", "&&"), self)       # "&" shown, never a mnemonic
            b.setProperty("kind", "statschip")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, k=k: self._pick(k))
            self.group.addButton(b)
            self.row.addWidget(b)
            self.buttons[k] = b
        self.row.addStretch(1)
        self._tail = self.row.itemAt(self.row.count() - 1)
        want = key if key in self.buttons else (self.key if self.key in self.buttons else
                                                 next(iter(self.buttons), None))
        self.choose(want)

    def choose(self, key):
        """Pick `key` without telling anyone (the section's own state)."""
        self.key = key
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def _pick(self, key):
        if key != self.key:
            self.key = key
            self.picked.emit(key)
