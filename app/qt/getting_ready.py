"""The window while an update reads every file again (FIRST-START, 3.0.29; Sonic's yes 2026-12-18, the mock's A; every
word PROVISIONAL): one calm slab in the list pages' place, the header, the tabs and the phase strip still there.

When: only while the scheduler's whole re-read runs (`services.gentle`: FILES, then LIST — a token-store schema or
tokenizer identity the update moved), never on a normal start nor a version-only update. Settings stays open (its tab
shows Settings, never this), *⚙ Settings* goes there, and *Open my list anyway ›* shows the list as it was for the rest
of this start — the hold goes on (it never releases the scheduler). The end gives way to the list by itself (the
shell's toast says how long it took).

What it shows: the four stones (*Opened ✓ · Your files n / N · Your list · Ready*: ✓ done, ◉ now, ○ to come), a bar, and
the figures — the indexer's own count (`setup_load.read_count` on its log, as setup's load screen reads it) and the
time left from its rate over the last RATE_WINDOW_S (`estimate`, Qt-free); before READY_GUESS_AFTER_S, *Reading N
files*, never a guess. The list's share is half the files' time (the warm Generate after a re-read: lib20k 96 s after
172 s; lib2k 11.5 s after 22 s). No motion: the bar only fills (reduced motion changes nothing).
"""
import time

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from app import theme
from app.qt import strings, style

LOOK_MS = 500                   # the count read again (the indexer writes its line every 0.5 s)
RATE_WINDOW_S = 15.0            # the rate is the files read over this many seconds
READY_GUESS_AFTER_S = 15.0      # no time left told before this much of the count
LIST_SHARE = 0.5                # the list's time after a re-read, as a share of the files' (measured 0.52–0.56)
FILES, LIST = "files", "list"   # `gentle.FILES` / `gentle.LIST` (never imported here: the window's thread)


def estimate(samples, total, now):
    """(done, seconds left) from the count's samples [(monotonic time, done)], oldest first — seconds None while the
    count is younger than READY_GUESS_AFTER_S or the files read in the last RATE_WINDOW_S are none; the list's share
    added (LIST_SHARE of the files' whole time at that rate). (0, None) with no sample."""
    if not samples:
        return 0, None
    first_t = samples[0][0]
    t, done = samples[-1]
    if not total or now - first_t < READY_GUESS_AFTER_S:
        return done, None
    window = [s for s in samples if t - s[0] <= RATE_WINDOW_S] or samples[-1:]
    span, read = t - window[0][0], done - window[0][1]
    if span <= 0 or read <= 0:
        return done, None
    rate = read / span
    return done, (total - done) / rate + LIST_SHARE * total / rate


def say_left(seconds):
    """*about 3 min* / *under a minute*, from seconds."""
    if seconds < 60:
        return "under a minute"
    return f"{round(seconds / 60)} min"


def say_took(seconds):
    """*4 min 34 s* / *38 s*."""
    seconds = int(round(seconds))
    return f"{seconds // 60} min {seconds % 60} s" if seconds >= 60 else f"{seconds} s"


class Heard(QObject):
    """The scheduler's stage changes, carried to the window's thread (`gentle.on_reread` calls `stage.emit`)."""
    stage = pyqtSignal(object)


class GettingReady(QWidget):
    """The slab. `settings` / `anyway`: its two presses. `count()` -> (done, total) or None: the indexer's count now, a
    worker's call (`look` runs it through `run`: `bridge.run_in_worker`'s signature)."""
    settings = pyqtSignal()
    anyway = pyqtSignal()

    def __init__(self, version, count=None, run=None, parent=None, clock=None):
        super().__init__(parent)
        self.setObjectName("gettingready")
        self._count, self._run = count, run
        self._clock = clock or time.monotonic
        self.stage = None
        self.samples = []
        f = theme.text_factor(style.current()[1])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(round(32 * f), round(40 * f), round(32 * f), round(24 * f))
        outer.addStretch(1)
        slab = QWidget(self)
        slab.setObjectName("statebar")                       # the state bar's raised fill: the slab's
        slab.setMaximumWidth(round(theme.size("dialog", style.current()[1]) * 1.3))
        box = QVBoxLayout(slab)
        pad = round(24 * f)
        box.setContentsMargins(pad, pad, pad, pad)
        box.setSpacing(round(10 * f))
        self.version = self._label("windowstatus", box, strings.READY_VERSION.format(version=version))
        head = QHBoxLayout()
        self.title = self._label("windowheading", head, strings.READY_TITLE)
        self.help = self._label("windowstatus", head, "?")
        self.help.setToolTip(strings.READY_HELP)
        self.help.setAccessibleName(strings.READY_HELP)
        head.addStretch(1)
        box.addLayout(head)
        self.stones = self._label("windowline", box, "")
        self.bar = QProgressBar(slab)
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        box.addWidget(self.bar)
        self.figures = self._label("windowline", box, strings.READY_READING)
        self.waits = self._label("windowstatus", box, strings.READY_WAITS)
        self.waits.setToolTip(strings.READY_WAITS_TIP)
        self.meanwhile = self._label("windowstatus", box, strings.READY_MEANWHILE)
        row = QHBoxLayout()
        self.settings_button = self._button(strings.READY_SETTINGS, strings.READY_SETTINGS_TIP, self.settings, row)
        row.addStretch(1)
        self.anyway_button = self._button(strings.READY_ANYWAY, strings.READY_ANYWAY_TIP, self.anyway, row)
        box.addLayout(row)
        line = QHBoxLayout()
        line.addStretch(1)
        line.addWidget(slab, 4)
        line.addStretch(1)
        outer.addLayout(line)
        outer.addStretch(2)
        self.timer = QTimer(self)
        self.timer.setInterval(LOOK_MS)
        self.timer.timeout.connect(self.look)
        self.show_stage(FILES)

    def _label(self, name, layout, text):
        label = QLabel(text, self)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    def _button(self, text, tip, signal, row):
        b = QPushButton(text, self)
        b.setToolTip(tip)
        b.setAccessibleName(text)
        b.clicked.connect(signal.emit)
        row.addWidget(b)
        return b

    # --- what it shows ------------------------------------------------------------------------------------------ #
    def show_stage(self, stage, count=None):
        """The stones and the figures for `stage` (FILES · LIST) and the files' `count` (done, total) or None."""
        self.stage = stage
        names = strings.READY_STONES
        files = names[1] if count is None else f"{names[1]} {strings.READY_FILES_COUNT.format(done=count[0], total=count[1])}"
        marks = ("✓", "◉", "○", "○") if stage == FILES else ("✓", "✓", "◉", "○")
        self.stones.setText("  ·  ".join(f"{m} {n}" for m, n in zip(marks, (names[0], files, names[2], names[3]))))
        if stage == LIST:
            self.bar.setRange(0, 0)
            self.figures.setText(strings.READY_LIST)
            return
        if count is None:
            self.bar.setRange(0, 0)
            self.figures.setText(strings.READY_READING)
            return
        done, total = count
        self.bar.setRange(0, max(total, 1))
        self.bar.setValue(min(done, total))
        _done, left = estimate(self.samples, total, self._clock())
        if left is None:
            self.figures.setText(strings.READY_READING_N.format(total=total))
        else:
            percent = int(100 * done / total) if total else 0
            self.figures.setText(strings.READY_FIGURES.format(percent=percent, left=say_left(left)))

    def counted(self, count):
        """(The window's thread.) A count read: kept as a sample, shown."""
        if count is None or self.stage != FILES:
            return
        now = self._clock()
        if not self.samples or self.samples[-1][1] != count[0]:
            self.samples.append((now, count[0]))
            self.samples = [s for s in self.samples if now - s[0] <= 4 * RATE_WINDOW_S] or self.samples[-1:]
        self.show_stage(FILES, count)

    def look(self):
        """The timer's: the count read on a worker (never on the window's thread)."""
        if self._count is None or self._run is None or self.stage != FILES:
            return
        self._run(self._count, then=self.counted)

    def start(self):
        self.timer.start()

    def stop(self):
        self.timer.stop()
