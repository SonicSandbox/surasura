"""PREVIEW-FIRST: a new preview goes in at the start (Sonic's wish of 2026-12-31; every word PROVISIONAL).

`goes_in(app, settings, asked) -> (went, line)` is called by `shell.main()` after the start gate and before the library
opens. No preview to put in (every PC without a preview feed; most starts of one with it): at once, no window. Else a
small window — *Getting Preview .27…*, a hairline, *Not now* — while `UpdateService.install_at_start` works on a thread.
`went`: the swapper is armed (by this start, or by one a moment before it: `steps_aside`), this process ends now and Surasura opens again in the new version. Else `line` is what the
window says in its bar once it is open (why it didn't go in), or "" (nothing to do, or *Not now*). `asked()`: another
start handed this one words meanwhile (Piyo's *Send report*): this version opens for them, never lost in the swap."""
import os
import threading

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from app import path_utils, theme
from app.qt import bridge, strings, style, tooltip
from app.services import window_idle

_KEPT = []            # the armed service: its locks are held until this process ends


def number(version):
    """`3.0.29.27` -> ".27"; a version with no preview number: itself."""
    parts = str(version).split(".")
    return f".{parts[3]}" if len(parts) == 4 else str(version)


class Going(QWidget):
    """The small window. `ended(outcome)` leaves the loop; ✕ and Esc are *Not now*."""

    def __init__(self, app, version):
        super().__init__(None, Qt.WindowType.Window)
        self.app, self.outcome, self.not_now, self.looping = app, None, threading.Event(), False
        style.apply(app)
        self.setObjectName("startgate")
        self.setWindowTitle(strings.WORDMARK_NAME)
        self.setWindowIcon(QIcon(path_utils.get_icon_path()))
        f = theme.text_factor(style.current()[1])
        root = QVBoxLayout(self)
        root.setContentsMargins(*[round(24 * f)] * 4)
        root.setSpacing(round(12 * f))
        self.heading = QLabel(strings.PREVIEW_FIRST.format(n=number(version)), self)
        self.heading.setObjectName("windowheading")
        self.line = QLabel(strings.PREVIEW_FIRST_LINE, self)
        self.line.setObjectName("windowline")
        self.line.setWordWrap(True)
        self.bar = QProgressBar(self)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(2)
        self.bar.setRange(0, 0)
        self.button = QPushButton(strings.PREVIEW_NOT_NOW, self)
        self.button.setToolTip(strings.PREVIEW_NOT_NOW_TIP)
        self.button.setAccessibleName(strings.PREVIEW_NOT_NOW)
        self.button.clicked.connect(lambda _c=False: self.leave())
        for w in (self.heading, self.line, self.bar):
            root.addWidget(w)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.button)
        root.addLayout(row)
        self.setMinimumWidth(round(theme.size("dialog", style.current()[1])))
        self.tips = tooltip.Tooltips(parent=self).install(app)
        self.relay = bridge.Relay(self)
        self.relay.said.connect(self._said)

    def _said(self, what):
        kind, value = what
        if kind == "progress":
            self.bar.setRange(0, 100)
            self.bar.setValue(value)
        elif kind == "waits" and not self.not_now.is_set():
            self.line.setText(strings.PREVIEW_FIRST_WAITS.format(who=value))
        elif kind == "ended":
            self.outcome = value
            self.tips.uninstall(self.app)
            self.hide()
            self.deleteLater()
            if self.looping:
                self.app.exit(0)

    def leave(self):
        self.not_now.set()
        self.button.setEnabled(False)
        self.line.setText(strings.PREVIEW_FIRST_LEAVING)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.leave()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        if self.outcome is None:
            event.ignore()
            self.leave()


def goes_in(app, settings=None, asked=None):
    from app import update_checker
    if not os.environ.get(update_checker.PREVIEW_FEED_ENV):
        return False, ""
    from app.services import settings as settings_service
    from app.services import updates
    from app.services.jobs import JobRegistry
    svc = updates.UpdateService(settings or settings_service.SettingsService(), JobRegistry(), on_quit=lambda: None)
    if svc.steps_aside():
        return True, ""
    info = svc.preview_for_start()
    if info is None:
        return False, ""
    win = Going(app, info.version)
    say, last = win.relay.call, [None]

    def progress(done, total):
        pct = int(done * 100 / total) if total else 0
        if pct != last[0]:
            last[0] = pct
            say(("progress", pct))

    def work():
        stop = lambda: "not now" if win.not_now.is_set() or (asked is not None and asked()) else ""   # noqa: E731
        outcome = ("broke", "")
        try:
            outcome = svc.install_at_start(info, progress=progress, stop=stop, waits=lambda names: say(
                ("waits", ", ".join(sorted({n.split(" — ")[0] for n in names})))))
        finally:
            say(("ended", outcome))
    win.show()
    window_idle.thread(work, name="update-at-start", tier=window_idle.T1).start()
    if win.outcome is None:
        keep = app.quitOnLastWindowClosed()
        app.setQuitOnLastWindowClosed(False)
        win.looping = True
        try:
            app.exec()
        finally:
            win.looping = False
            app.setQuitOnLastWindowClosed(keep)
    result, why = win.outcome or ("stopped", "")
    if result == "installed":
        _KEPT.append(svc)
        return True, ""
    if result in ("stopped", "told"):
        return False, ""
    words = strings.PREVIEW_WAITS_NEXT if result == "busy" else strings.PREVIEW_NOT_IN
    return False, words.format(n=number(info.version), why=why)
