"""*Link a phone* (Piyo on the phone, `app/piyo_phone`; PROVISIONAL): a card over the window with the link as a QR code
and as text, how long it lasts, and the phones linked, each with *Unlink*. Opened from Settings' *Linked phones* row
(`settings_live`). The code works only while the card is open. What the card shows is worked out on a worker
(`service.Phone`): this file draws it. Never modal; Esc, Back, *Done* or a click beside it closes it,
and so does a phone linking.
"""
from PyQt6.QtCore import QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app import theme
from app.qt import confirm, style
from app.qt import settings_controls as sc
from app.qt import settings_strings as S
from app.qt.settings_live import _Backed, _Card

QUIET = 4                           # the light border a reader needs, in modules
MODULE = 5                          # one module's side, before the text size's factor


class QrCode(QWidget):
    """A QR code, always black on white: a camera reads no other way round in every light, whatever the theme."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.setAccessibleName(S.PHONE_QR_NAME)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def show_rows(self, rows):
        self.rows = rows
        self.updateGeometry()
        self.update()

    def module(self):
        return max(3, round(MODULE * theme.text_factor(style.current()[1])))

    def sizeHint(self):
        side = (len(self.rows or [()] * 33) + 2 * QUIET) * self.module()
        return QSize(side, side)

    def paintEvent(self, _event):
        p = QPainter(self)
        try:
            p.fillRect(self.rect(), Qt.GlobalColor.white)
            m = self.module()
            for r, row in enumerate(self.rows):
                for c, dark in enumerate(row):
                    if dark:
                        p.fillRect((c + QUIET) * m, (r + QUIET) * m, m, m, Qt.GlobalColor.black)
        finally:
            p.end()


class PhoneCard(_Card):
    """`on_refresh()` asks for another code (this one ran out), `on_unlink(phone, button)` a phone's *Unlink*."""
    how = "dialog"
    shadow_name = "dialog"

    def __init__(self, window, on_refresh, on_unlink, on_close=None):
        super().__init__(window, _Backed, on_close)
        self.setObjectName("settingscredits")
        self.setAccessibleName(S.PHONE_TITLE)
        self._on_refresh, self._on_unlink = on_refresh, on_unlink
        self.left = 0
        self.unlinks = {}                       # phone id -> its button
        f = theme.text_factor(style.current()[1])
        box = QVBoxLayout(self)
        pad = round(20 * f)
        box.setContentsMargins(pad, pad, pad, pad)
        box.setSpacing(round(10 * f))
        title = QLabel(S.PHONE_TITLE, self)
        title.setObjectName("confirmtitle")
        box.addWidget(title)
        self.steps = self._line(S.PHONE_STEPS)
        self.steps.setToolTip(S.PHONE_STEPS_TIP)
        box.addWidget(self.steps)
        self.qr = QrCode(self)
        box.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignHCenter)
        self.text = self._line("")
        self.text.setAccessibleName(S.PHONE_TEXT_NAME)
        self.text.setToolTip(S.PHONE_TEXT_TIP)
        self.text.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.text)
        self.clock = self._line("")
        self.clock.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        box.addWidget(self.clock)
        self.phones = QVBoxLayout()
        box.addLayout(self.phones)
        row = QHBoxLayout()
        row.addStretch(1)
        self.done = sc.Door(S.PHONE_DONE, tooltip=S.PHONE_DONE_TIP, parent=self)
        self.done.clicked.connect(lambda _c=False: self.close())
        row.addWidget(self.done)
        box.addLayout(row)
        self.tick = QTimer(self)
        self.tick.setInterval(1000)
        self.tick.timeout.connect(self._second)

    def _line(self, text):
        label = QLabel(text, self)
        label.setObjectName("confirmline")
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    def show_link(self, text, left, rows):
        self.text.setText(text)
        self.qr.show_rows(rows)
        self.left = left
        self._say_left()
        self.tick.start()
        self._fit()

    def show_phones(self, phones):
        while self.phones.count():
            line = self.phones.takeAt(0).widget()
            line.hide()
            line.deleteLater()
        self.unlinks = {}
        for phone in phones:
            line = QWidget(self)
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            words = self._line(S.PHONE_LINKED.format(name=phone["name"], day=phone["linked"][:10]))
            row.addWidget(words, 1)
            button = sc.Door(S.PHONE_UNLINK, tooltip=S.PHONE_UNLINK_TIP.format(name=phone["name"]),
                             name=f"{S.PHONE_UNLINK}: {phone['name']}", parent=line)
            button.clicked.connect(lambda _c=False, ph=phone, b=button: self._on_unlink(ph, b))
            row.addWidget(button)
            self.unlinks[phone["id"]] = button
            self.phones.addWidget(line)
            line.show()
        self._fit()

    def _second(self):
        self.left = max(0, self.left - 1)
        self._say_left()
        if self.left == 0:
            self.tick.stop()
            self._on_refresh()

    def _say_left(self):
        self.clock.setText(S.PHONE_LEFT.format(minutes=self.left // 60, seconds=self.left % 60))

    def closeEvent(self, event):
        self.tick.stop()
        super().closeEvent(event)

    def _fit(self):
        if self.isVisible():
            self.place()

    def place(self):
        w = self._window
        self.ensurePolished()
        self.layout().activate()
        width = min(round(theme.size("dialog", style.current()[1])), max(1, w.width() - 2 * confirm.MARGIN))
        height = min(self.layout().totalHeightForWidth(width), max(1, w.height() - 2 * confirm.MARGIN))
        self.setGeometry((w.width() - width) // 2, max(0, (w.height() - height) // 2), width, height)

    def paintEvent(self, _event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(style.qcolor(style.colours()["surface"]))
            radius = theme.RADII["dialog"]
            p.drawRoundedRect(QRectF(self.rect()), radius, radius)
        finally:
            p.end()
