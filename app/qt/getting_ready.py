"""The window while an update reads every file again (FIRST-START, 3.0.29; Sonic's yes 2026-12-18, the mock's A as
mocked; every word PROVISIONAL): one calm slab in the list pages' place, the header, the tabs and the phase strip still
there.

When: only while the scheduler's whole re-read runs (`services.gentle`: FILES, then LIST — a token-store schema or
tokenizer identity the update moved), never on a normal start nor a version-only update. Settings stays open (its tab
shows Settings, never this), *⚙ Settings* and *Tools* go there, and *Open my list anyway ›* shows the list as it was
for the rest of this start — the hold goes on (it never releases the scheduler). The end gives way to the list by
itself (the shell's toast says how long it took).

The look is Settings' design language (DESIGN-LANGUAGE.md; the mock's A, drawn with the pieces Settings already
paints): the act's lead (a small aquamarine gem, the version in caps, a groove: `settings_frame.ActLead`); the title
and its ? (`tooltip.AboutMark`); the four stones on one string (*Opened · Your files n / N · Your list · Ready*: the
route's stones, cut = done, ring = now, rock = to come); the well with its gem (the slider's: a cut, the lit share,
the iris vein under it, the sapphire gem at its end); the two figures in a cut (*46 % done · ≈ 3 min left*); then the
rows *Waits* (dim chips) and *Meanwhile* (the two doors and the quiet way out).

The figures: the indexer's own count (`setup_load.read_count` on its log, as setup's load screen reads it) and the
time left from its rate over the last RATE_WINDOW_S (`estimate`, Qt-free); before READY_GUESS_AFTER_S, *Reading N
files*, never a guess. The list's share is half the files' time (the warm Generate after a re-read: lib20k 96 s after
172 s; lib2k 11.5 s after 22 s). No motion of its own: the lit share and the gem move with the count (reduced motion
changes nothing).

Paused (NEEDS-TRUE; `set_paused`): with ス paused nothing here goes on until the learner resumes it, so the line under
the well says so in place of the figures (*Reading 2,000 files · paused*; the count and the well stand) with *Resume*
under it; a chip whose own circle is paused says that in its tip, never *goes on by itself*.
"""
import time

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFontMetricsF, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app import scrub, theme
from app.qt import settings_controls as sc
from app.qt import settings_frame as frame
from app.qt import strings, style, tooltip
from app.services import phase

LOOK_MS = 500                   # the count read again (the indexer writes its line every 0.5 s)
RATE_WINDOW_S = 15.0            # the rate is the files read over this many seconds
READY_GUESS_AFTER_S = 15.0      # no time left told before this much of the count
GAPS = tuple(n / 10 for n in range(10, 0, -1))      # NEEDS-LATE: the share of the slab's empty space kept (`_fit`)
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
    """*≈ 3 min* / *< 1 min*, from seconds (the right figure)."""
    if seconds < 60:
        return strings.READY_LEFT_UNDER
    return strings.READY_LEFT.format(minutes=round(seconds / 60))


def say_took(seconds):
    """*4 min 34 s* / *38 s*."""
    seconds = int(round(seconds))
    return f"{seconds // 60} min {seconds % 60} s" if seconds >= 60 else f"{seconds} s"


class Heard(QObject):
    """The scheduler's stage changes, carried to the window's thread (`gentle.on_reread` calls `stage.emit`)."""
    stage = pyqtSignal(object)


class Steps(QWidget):
    """The four stones on one string (Settings' route stones, `settings_frame._stone`), each with its name and one
    line under it: ✓ in green under a cut stone, the files' count under the ring while they are read. Painted only when
    its stones or lines moved (`set_steps`)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.marks = ("cut", "ring", "rock", "rock")
        self.lines = (strings.READY_DONE_MARK, "", "", "")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(self.text())

    def set_steps(self, marks, lines):
        """Its stones ('cut' · 'ring' · 'rock' each) and the lines under them. -> whether anything moved."""
        marks, lines = tuple(marks), tuple(lines)
        if (marks, lines) == (self.marks, self.lines):
            return False
        self.marks, self.lines = marks, lines
        self.setAccessibleName(self.text())
        self.update()
        return True

    def text(self):
        """What it says, in words (its accessible name): *Opened ✓ · Your files 500 / 2,000 · Your list · Ready*."""
        return "  ·  ".join(f"{name} {line}".strip() for name, line in zip(strings.READY_STONES, self.lines))

    def _stone_px(self):
        return frame._size("settings-route-stone")

    def sizeHint(self):
        name = QFontMetricsF(sc._font("settings-row-name")).height()
        line = QFontMetricsF(sc._font("settings-state", tabular=True)).height()
        return QSize(frame._px(400), round(self._stone_px() + frame._px(8) + name + line + frame._px(4)))

    def minimumSizeHint(self):
        return QSize(frame._px(240), self.sizeHint().height())

    def paintEvent(self, _event):
        from app.qt import stones
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        n = len(self.marks)
        cell = self.width() / n
        side = self._stone_px()
        mid = side / 2
        p.setPen(QPen(style.qcolor(theme.ROW_COLOURS["string"]), max(1.0, frame._px(2))))
        p.drawLine(QPointF(cell / 2, mid), QPointF(self.width() - cell / 2, mid))   # the string, behind the stones
        k = side / frame._STONE_BOX
        name_font, line_font = sc._font("settings-row-name"), sc._font("settings-state", tabular=True)
        name_h, line_h = QFontMetricsF(name_font).height(), QFontMetricsF(line_font).height()
        top = side + frame._px(8)
        for i, (mark, name, line) in enumerate(zip(self.marks, strings.READY_STONES, self.lines)):
            ops, _box = frame._stone(mark, 1 + i)
            p.save()
            p.translate(cell * (i + 0.5), mid)
            p.scale(k, k)
            stones.paint_ops(p, ops)
            p.restore()
            p.setFont(name_font)
            p.setPen(sc._c("ink" if mark != "rock" else "ink-dim"))            # a stone to come: its name dim
            p.drawText(QRectF(i * cell, top, cell, name_h), int(Qt.AlignmentFlag.AlignHCenter), scrub.shown(name))
            if line:
                p.setFont(line_font)
                p.setPen(sc._c("ok" if mark == "cut" else "ink-dim"))
                p.drawText(QRectF(i * cell, top + name_h, cell, line_h + 2), int(Qt.AlignmentFlag.AlignHCenter),
                           scrub.shown(line))
        p.end()


class Well(QWidget):
    """The bar as the slider's well: a cut, the lit share in the toggle's lit fill, the iris vein under it, the
    sapphire gem at its end (`settings_controls.paint_cut` / `paint_vein` / `paint_gem`, the slider's eight-sided cut).
    `set(done, total)`: total 0 = nothing lit, the gem at its start. Painted only when the share moved."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.done = self.total = 0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set(self, done, total):
        total = max(0, total or 0)
        done = min(max(0, done or 0), total)
        if (done, total) != (self.done, self.total):
            self.done, self.total = done, total
            self.update()

    def share(self):
        return self.done / self.total if self.total else 0.0

    def sizeHint(self):
        return QSize(frame._px(400), frame._px(34))

    def minimumSizeHint(self):
        return QSize(frame._px(120), frame._px(34))

    def paintEvent(self, _event):
        p = QPainter(self)
        gem, h, inset = frame._px(26), frame._px(18), frame._px(3)
        well = QRectF(gem / 2, (self.height() - h) / 2 - frame._px(2), max(0.0, self.width() - gem), h)
        sc.paint_cut(p, well, h / 2)
        run = max(0.0, well.width() - 2 * inset)
        at = well.left() + inset + run * self.share()
        lit = QRectF(well.left() + inset, well.top() + inset, at - well.left() - inset, h - 2 * inset)
        if lit.width() > 0:
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sc._c("toggle-lit"))
            p.drawRoundedRect(lit, lit.height() / 2, lit.height() / 2)
            p.fillRect(QRectF(lit.left() + lit.height() / 2, lit.top(), max(0.0, lit.width() - lit.height()), 1),
                       sc._c("toggle-lip"))
            p.restore()
            sc.paint_vein(p, QRectF(well.left() + frame._px(8), well.bottom() + frame._px(3),
                                    max(0.0, at - well.left() - frame._px(8)), max(1.0, frame._px(2))))
        sc.paint_gem(p, QPointF(at, well.center().y()), gem, gem, sc._c("gem-sapphire"), sc._c("gem-sapphire-shade"),
                     sc._c("gem-sapphire-facet"), cut="slider")
        p.end()


class GettingReady(QWidget):
    """The slab. `settings` / `tools` / `anyway` / `resume` (ス, while it is paused): its presses. `count()` ->
    (done, total) or None: the indexer's count now, a worker's call (`look` runs it through `run`:
    `bridge.run_in_worker`'s signature)."""
    settings = pyqtSignal()
    tools = pyqtSignal()
    anyway = pyqtSignal()
    resume = pyqtSignal()

    def __init__(self, version, count=None, run=None, parent=None, clock=None):
        super().__init__(parent)
        self.setObjectName("gettingready")
        self._count, self._run = count, run
        self._clock = clock or time.monotonic
        self.stage = None
        self.paused = frozenset()        # the circles paused now (`set_paused`)
        self.count = None                # the files' last count shown (done, total)
        self.samples = []
        self.told = None                 # the last time left told (seconds): kept through a stall, never back to words
        px = frame._px
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        slab = QFrame(self)
        slab.setObjectName("readyslab")
        slab.setStyleSheet(f"QFrame#readyslab {{ background: {sc._c('slab').name()}; border: 1px solid "
                           f"{sc._c('line').name()}; border-radius: {px(12)}px; }}")
        slab.setMaximumWidth(round(theme.size("dialog", style.current()[1]) * 1.15))
        self.box = box = QVBoxLayout(slab)
        self._spaces = []                # the taller gaps between its parts: (the spacer, its px)
        self.lead = frame.ActLead(None, slab, words=strings.READY_VERSION.format(version=version))
        box.addWidget(self.lead)
        head = QHBoxLayout()
        head.setSpacing(px(10))
        self.title = QLabel(strings.READY_TITLE, slab)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setFont(sc._font("first-run-heading", 600))
        self.title.setStyleSheet(f"color: {sc._c('ink').name()};")
        head.addWidget(self.title)
        self.help = tooltip.AboutMark(strings.READY_HELP_MARK, slab)
        self.help.set_about(strings.READY_TITLE, strings.READY_HELP)
        head.addWidget(self.help)
        head.addStretch(1)
        box.addLayout(head)
        self._space(8)
        self.stones = Steps(slab)
        box.addWidget(self.stones)
        self._space(4)
        self.bar = Well(slab)
        box.addWidget(self.bar)
        self.words = QLabel(strings.READY_READING, slab)       # before the figures can be told, and the list's stage
        self.words.setObjectName("windowline")
        self.words.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        box.addWidget(self.words)
        resume = QHBoxLayout()
        resume.addStretch(1)
        self.resume_button = self._button(*strings.PHASE_RESUME, self.resume, resume)
        self.resume_button.hide()
        resume.addStretch(1)
        box.addLayout(resume)
        self.figures = QFrame(slab)
        self.figures.setObjectName("readyfigures")
        self.figures.setStyleSheet(f"QFrame#readyfigures {{ background: {sc._c('cut').name()}; border-radius: "
                                   f"{px(9)}px; }}")
        self.cells = cells = QHBoxLayout(self.figures)
        self.percent, self.left = (self._figure(cells, caption) for caption in (strings.READY_PERCENT_CAP,
                                                                                 strings.READY_LEFT_CAP))
        self.figures.hide()
        box.addWidget(self.figures)
        self._space(6)
        box.addWidget(self._rule(slab))
        waits = QHBoxLayout()
        waits.setSpacing(px(6))
        waits.addWidget(self._row_name(strings.READY_WAITS_NAME, slab))
        self.chips = [self._chip(glyph, word, slab) for glyph, word in strings.READY_WAITS_CHIPS]
        for chip in self.chips:
            waits.addWidget(chip)
        waits.addStretch(1)
        box.addLayout(waits)
        box.addWidget(self._rule(slab))
        row = QHBoxLayout()
        row.setSpacing(px(8))
        row.addWidget(self._row_name(strings.READY_MEANWHILE_NAME, slab))
        self.settings_button = self._button(strings.READY_SETTINGS, strings.READY_SETTINGS_TIP, self.settings, row)
        self.tools_button = self._button(strings.READY_TOOLS, strings.READY_TOOLS_TIP, self.tools, row)
        row.addStretch(1)
        self.anyway_button = self._button(strings.READY_ANYWAY, strings.READY_ANYWAY_TIP, self.anyway, row)
        self.anyway_button.setObjectName("windowlink")          # quiet: a link, never a third door
        self.anyway_button.setProperty("plain", True)
        box.addLayout(row)
        box.addWidget(self._rule(slab))
        line = QHBoxLayout()
        line.addStretch(1)
        line.addWidget(slab, 4)
        line.addStretch(1)
        outer.addLayout(line)
        outer.addStretch(2)
        self.timer = QTimer(self)
        self.timer.setInterval(LOOK_MS)
        self.timer.timeout.connect(self.look)
        self._fitted = None             # (its height, its slab's least) as the last fit left them
        self._gaps(GAPS[0])
        self.show_stage(FILES)

    def _space(self, height):
        self.box.addSpacing(frame._px(height))
        self._spaces.append((self.box.itemAt(self.box.count() - 1).spacerItem(), height))

    def _gaps(self, share):
        """The slab's empty space at `share` of its own."""
        def px(v):
            return round(frame._px(v) * share)
        self.gaps = share
        self.layout().setContentsMargins(frame._px(32), px(32), frame._px(32), px(24))
        self.box.setContentsMargins(frame._px(24), px(22), frame._px(24), px(18))
        self.box.setSpacing(px(10))
        self.cells.setContentsMargins(frame._px(6), px(12), frame._px(6), px(12))
        for spacer, height in self._spaces:
            spacer.changeSize(0, px(height))
        self.box.invalidate()

    def _fit(self):
        """NEEDS-LATE: in a window too low for all of it (the smallest one, *Resume* or the figures shown) the empty
        space gives way, never its letters and stones: Qt would take the height from them. Its own fitting lays the
        slab out again: that one finds the height and the parts it fitted, and ends there."""
        if (self.height(), self.box.minimumSize().height()) == self._fitted:
            return
        was = self.gaps
        for share in GAPS:
            if share != self.gaps:
                self._gaps(share)
            margins = self.layout().contentsMargins()
            if self.box.minimumSize().height() + 2 + margins.top() + margins.bottom() <= self.height():
                break
        self._fitted = (self.height(), self.box.minimumSize().height())
        if self.gaps != was:
            self.layout().invalidate()

    def event(self, event):
        """Its height, or what it shows, moved: its gaps with it."""
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self._fit()
        return super().event(event)

    def _figure(self, cells, caption):
        cell = QVBoxLayout()
        cell.setSpacing(0)
        figure, under = QLabel(self.figures), QLabel(caption, self.figures)
        figure.setFont(sc._font("settings-figure", tabular=True))
        figure.setStyleSheet(f"color: {sc._c('ink').name()};")
        under.setFont(sc._font("settings-figure-caption"))
        under.setStyleSheet(f"color: {sc._c('ink-dim').name()};")
        for label in (figure, under):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            cell.addWidget(label)
        cells.addLayout(cell, 1)
        return figure

    def _row_name(self, text, parent):
        label = QLabel(text, parent)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setFont(sc._font("settings-row-name"))
        label.setStyleSheet(f"color: {sc._c('ink').name()};")
        label.setMinimumWidth(frame._px(116))
        return label

    def _chip(self, glyph, word, parent):
        """A dim chip (`settings-chip`'s radius): its glyph faint, its word dim; the wait's line in its tooltip."""
        chip = QLabel(strings.READY_CHIP.format(faint=sc._c("ink-faint").name(), glyph=glyph, word=word), parent)
        chip.setTextFormat(Qt.TextFormat.RichText)
        chip.setFont(sc._font("settings-state"))
        chip.setStyleSheet(f"QLabel {{ color: {sc._c('ink-dim').name()}; border: 1px solid {sc._c('line-hi').name()}; "
                           f"border-radius: {round(theme.RADII['settings-chip'] * theme.text_factor(style.current()[1]))}px; "
                           f"padding: {frame._px(3)}px {frame._px(9)}px; }}")
        chip.setToolTip(strings.READY_WAITS_TIP)
        chip.setAccessibleName(strings.READY_CHIP_NAME.format(word=word, tip=strings.READY_WAITS_TIP))
        return chip

    def _rule(self, parent):
        rule = QFrame(parent)
        rule.setFrameShape(QFrame.Shape.HLine)
        rule.setStyleSheet(f"color: {sc._c('line').name()};")
        return rule

    def _button(self, text, tip, signal, row):
        b = QPushButton(text, self)
        b.setToolTip(tip)
        b.setAccessibleName(text)
        b.clicked.connect(signal.emit)
        row.addWidget(b)
        return b

    # --- what it shows ------------------------------------------------------------------------------------------ #
    def _words(self, text):
        """The line under the well in place of the figures (no time can be told yet, the list's stage, or paused)."""
        self.figures.hide()
        self.words.setText(strings.READY_PAUSED.format(what=text) if self._held() else text)
        self.words.show()

    def _held(self):
        """Is ス paused: the files' read and the list's Generate wait for its resume."""
        return phase.SURASURA in self.paused

    def set_paused(self, circles):
        """NEEDS-TRUE: the circles paused now (the shell's, on the press): said at once, *Resume* shown while ス is one;
        resumed, the time left is told again only from a new rate."""
        circles, held = frozenset(circles), self._held()
        if circles == self.paused:
            return
        self.paused = circles
        for chip, circle, (_glyph, word) in zip(self.chips, strings.READY_WAITS_CIRCLES, strings.READY_WAITS_CHIPS):
            tip = strings.PAUSED_WAITS.format(what=word, circle=strings.PAUSED_CIRCLE[circle]) if circle in circles \
                else strings.READY_WAITS_TIP
            chip.setToolTip(tip)
            chip.setAccessibleName(tip if circle in circles else strings.READY_CHIP_NAME.format(word=word, tip=tip))
        if self._held() != held:
            self.samples, self.told = [], None
            self.resume_button.setVisible(self._held())
            self.show_stage(self.stage, self.count)

    def show_stage(self, stage, count=None):
        """The stones, the well and the figures for `stage` (FILES · LIST) and the files' `count` (done, total) or
        None."""
        self.stage, self.count = stage, count
        done_mark = strings.READY_DONE_MARK
        if stage == LIST:
            self.stones.set_steps(("cut", "cut", "ring", "rock"), (done_mark, done_mark, "", ""))
            self.bar.set(1, 1)
            self._words(strings.READY_LIST)
            return
        if count is None:
            self.stones.set_steps(("cut", "ring", "rock", "rock"), (done_mark, "", "", ""))
            self.bar.set(0, 0)
            self._words(strings.READY_READING)
            return
        done, total = count
        self.stones.set_steps(("cut", "ring", "rock", "rock"),
                              (done_mark, strings.READY_FILES_COUNT.format(done=done, total=total), "", ""))
        self.bar.set(done, total)
        _done, left = estimate(self.samples, total, self._clock())
        if self._held() or left is None and self.told is None:
            self._words(strings.READY_READING_N.format(total=total))
            return
        self.told = left if left is not None else self.told      # a stall (one big file) keeps the last time told
        left = self.told
        self.percent.setText(strings.READY_PERCENT.format(percent=int(100 * done / total) if total else 0))
        self.left.setText(say_left(left))
        self.words.hide()
        self.figures.show()

    def counted(self, count):
        """(The window's thread.) A count read: kept as a sample, shown."""
        if count is None or self.stage != FILES:
            return
        now = self._clock()
        if self._held():
            pass                                                 # (a count its last run left: no rate)
        elif not self.samples or self.samples[-1][1] != count[0]:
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
