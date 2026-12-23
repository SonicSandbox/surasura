"""Settings › Your shelf (S11 of the Settings revamp; BUILD-PLAN § 1.1 *YOUR SHELF*, § 2 S11; r7 `shot-11-shelf`,
`shot-12-journey-app`): the pictures and the one drawn row of its three chapters, filled into the slots the page leaves
(`custom_row`).

`attach(page)` -> `ShelfChapters`: called once by whoever mounts the page (`shell.settings_attaches`), just before the
first row of its chapters is built — never by the page itself.

- **Library** — *Where are your shows and books?* Its picture is your folders, one line each (`FolderList`: the path,
  cut in the middle when narrow, and its count, from the shell's looks exactly as *Library folders* reads them —
  `settings_sources._heard`, `count_words`; nothing read here); at most `MAX_LINES`, then *+ N more* opens the folders'
  window. *A new episode* (`NewEpisode`): *Joins its show* · *Waits in New arrivals*, one choice over the placing rules'
  two defaults (hato's and your folders': `settings_manager.placing_rules`); rules of your own light neither — a third
  choice, *Your own*, shows only while it is the lit one, and the full editor (*Where new arrivals go*) is in the fold.
  A pick writes through the placing rules' own row (`catalog.change`), so the two can't disagree.
- **Journey page** — *How should a word look on your page?* Its picture is one word as the journey shows it
  (`JourneyWord`: 支度 したく and its line for Japanese, r7's; 牛肉面 and a line of night_market for Chinese): its size,
  its pitch line (tones for Chinese), its meaning, the line's size and where it is from follow the five rows under it as
  they are written — the same keys, read through the journey's one table (`journey_settings`), so the journey's own ⚙
  and the page agree. Drawn at its largest height always: a choice never moves the page.
- **App** — no picture (`NO_PICTURE`): its rows are the chapter (Text size · Updates · Motion · Usage counts; *Updates*
  one choice over two keys, `catalog.UPDATES`), the rest in the fold.

Every painted text goes through `scrub.shown` (the picture-mode audit); nothing here reads a file, the library or Anki.
GUI_Design_Guidelines_Qt: the page's controls and label styles, theme colours only, a tooltip on every control.
"""
from collections.abc import Mapping

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app import scrub, settings_manager, theme
from app.qt import applog, style
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_ch_shelf_strings as W
from app.qt import settings_sources
from app.qt.settings_rules import _SourceWords
from app.services import journey_settings as J

ROWS = ("library_picture", "new_episode", "journey_picture")       # the slots this fills (`shell.settings_attaches`)
NO_PICTURE = ("app_picture",)            # App's chapter is its rows (r7): its picture slot stays hidden
MAX_LINES = 5                            # folders shown in the picture; the rest behind *+ N more*
JOURNEY_KEYS = ("journey_word_size", "journey_sentence_size", "journey_pitch", "journey_meanings", "source_display",
                J.MEANING_SIZE)
WORD_PX = {"s": 34, "m": 44, "l": 56}    # the sample word, px at M (the journey's S · M · L)
SENTENCE_PX = {"s": 15.5, "m": 18, "l": 22}
JOIN, WAIT, OWN = "after-show", "wait", "own"


def _f():
    return theme.text_factor(style.current()[1])


def _alive(w):
    return w is not None and not sip.isdeleted(w)


def attach(page):
    """The shelf's slots filled into `page` -> its `ShelfChapters` (kept by the page as a child)."""
    return ShelfChapters(page)


# --- reading (pure) ---------------------------------------------------------------------------------------------- #
def episode_choice(settings):
    """*A new episode* as the placing rules read it: JOIN when hato's and your folders' rules both place it after its
    show, WAIT when both wait, else OWN (rules of your own: no tile of the two is true)."""
    held = settings.get("placing_rules") if isinstance(settings, Mapping) else None
    rules = settings_manager.placing_rules(held)
    picked = {rules.get(source) for source in settings_manager.placing_rules()}
    return picked.pop() if len(picked) == 1 and picked <= {JOIN, WAIT} else OWN


def episode_changes(settings, language, choice):
    """What picking `choice` (JOIN / WAIT) writes: {"placing_rules": …} with hato's and your folders' rules set to it,
    every other source's kept — through the placing rules' own row (`catalog.change`), one source after the other.
    {} when nothing moves; ValueError for another value."""
    if choice not in (JOIN, WAIT):
        raise ValueError(f"not a choice of new_episode: {choice!r}")
    from app.services.settings import put, thaw
    row = catalog.ROW["placing_rules"]
    work, out = thaw(settings), {}
    for source in settings_manager.placing_rules():
        changes, _update = catalog.change(row, work, language, (source, choice))
        for key, value in changes.items():
            put(work, key, value)
            out[key] = catalog.plain(value)
    return out


def journey_look(settings, language, meanings=None):
    """{key: the page's value} of the six keys the picture draws, as the journey reads them (`journey_settings`).
    Meanings unchosen reads Anki Miner's dictionaries (a file): pass the value read before (`meanings`) to keep it."""
    look = {key: J.page_value(settings, key) for key in JOURNEY_KEYS if key != "journey_meanings"}
    look["journey_meanings"] = meanings if meanings is not None else J.stored_now(settings, "journey_meanings")
    look["language"] = language if language in W.SAMPLE else "ja"
    return look


# --- Library: your folders ----------------------------------------------------------------------------------------- #
class FolderList(QWidget):
    """The Library's picture: one line per folder being read (its path, its count), on the cut's ground; *+ N more*
    past `MAX_LINES` (the folders' window); a line while none or while still looking. Repaints only what moved."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsfolders")
        self.setAccessibleName(W.FOLDERS_NAME)
        self.page = page
        self.shell = page.shell
        self.lines_of = getattr(self.shell, "language", None)      # (`settings_sources._heard`)
        self.sources = tuple(getattr(self.shell, "sources", ()) or ())
        self.known = bool(self.sources) or getattr(self.shell, "looks", None) is None
        self.shown = None                                            # what the lines show now
        self.paints = 0
        self.lines = []                                              # [(path label, count label)]
        box = QVBoxLayout(self)
        self.column = box
        self.empty = QLabel(self)
        self.empty.setObjectName("settingshelp")
        self.empty.setWordWrap(True)
        box.addWidget(self.empty)
        self.more = sc.Door(W.FOLDERS_MORE.format(n=0), tooltip=W.FOLDERS_MORE_TIP, parent=self)
        self.more.clicked.connect(lambda _c=False: self.page.open_door(settings_sources.WINDOW))
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        foot.addWidget(self.more)
        foot.addStretch(1)
        box.addLayout(foot)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        seen = getattr(self.shell, "sources_seen", None)
        if seen is not None:
            seen.connect(self._seen)
        self.restyle()
        self._paint()

    def _seen(self, summary):
        if not _alive(self):
            return
        if settings_sources._heard(self, summary) is None:
            return
        self.sources = tuple(summary.get("sources") or ())
        wanted = [s for s in self.sources if s.get("on", True)] if self.known else []
        if (self.known, tuple((s["path"], settings_sources.count_words(s)) for s in wanted)) == self.shown:
            return                                   # nothing moved: no hold, no layout pass
        with self.page.hold(self):
            self._paint()

    def _paint(self):
        wanted = [s for s in self.sources if s.get("on", True)] if self.known else []
        shown = (self.known, tuple((s["path"], settings_sources.count_words(s)) for s in wanted))
        if shown == self.shown:
            return
        self.shown = shown
        self.paints += 1
        lines = shown[1][:MAX_LINES]
        while len(self.lines) < len(lines):
            line = QWidget(self)
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            path = _SourceWords("", line)
            path.setObjectName("settingslabel")
            count = QLabel(line)
            count.setObjectName("settingsvalue")
            row.addWidget(path, 1)
            row.addWidget(count)
            self.column.insertWidget(len(self.lines), line)
            self.lines.append((line, path, count))
        for i, (line, path, count) in enumerate(self.lines):
            if i < len(lines):
                where, words = lines[i]
                if path._full != where:
                    path._full = where
                    path.setToolTip(where)
                    path.setAccessibleName(where)
                    path.updateGeometry()
                    path._fit()
                if count.text() != words:
                    count.setText(words)
            if line.isHidden() == (i < len(lines)):
                line.setVisible(i < len(lines))
        empty = W.FOLDERS_LOOKING if not self.known else (W.FOLDERS_NONE if not shown[1] else "")
        if self.empty.text() != empty:
            self.empty.setText(empty)
        self.empty.setVisible(bool(empty))
        rest = len(shown[1]) - len(lines)
        if rest > 0:
            self.more.setText(W.FOLDERS_MORE.format(n=rest))
            self.more.setAccessibleName(W.FOLDERS_MORE.format(n=rest))
        self.more.setVisible(rest > 0)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.StyleChange:                  # a text size applied live: padded again
            self.restyle()
            self.updateGeometry()
        super().changeEvent(event)

    def restyle(self):
        f = _f()
        pad_y, pad_x = round(14 * f), round(22 * f)
        self.column.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
        self.column.setSpacing(round(10 * f))

    def paintEvent(self, event):
        c = style.colours()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(style.qcolor(c["line"]), 1))
        p.setBrush(style.qcolor(c["cut"]))
        p.drawRoundedRect(r, theme.RADII["r"], theme.RADII["r"])
        p.end()


# --- Library: *A new episode* ------------------------------------------------------------------------------------- #
class NewEpisode(QObject):
    """*A new episode*'s choice in its row's slot (`control`): Joins its show · Waits in New arrivals, and *Your own*
    while rules of your own hold (then only). A pick writes `episode_changes` through the service; its row flashes and
    *✓ Saved* offers its Undo, as every row's."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.row = catalog.ROW["new_episode"]
        now = episode_choice(page._settings())
        self.control = sc.Choice(self._options(now), now, tooltip=self.row.tip, name=self.row.label)
        self.control.changed.connect(self.pick)
        page.custom_row("new_episode").layout().addWidget(self.control)

    def _options(self, now):
        labels, tips = catalog.S.OPTIONS["new_episode"], catalog.S.OPTION_TIPS["new_episode"]
        values = (JOIN, WAIT) + ((OWN,) if now == OWN else ())
        return [(v, labels[v], tips[v]) for v in values]

    def sync(self):
        """The choice made to match the settings (another window's write, the editor's, an Undo)."""
        if not _alive(self.control):
            return
        now = episode_choice(self.page._settings())
        if self.control.value() == now and (now == OWN) == (OWN in self.control.values()):
            return
        with self.page.hold(self.control):
            self.control.set_options(self._options(now), now)

    def pick(self, choice):
        if choice == OWN or not _alive(self.page):
            return
        page = self.page
        page._last = self.control
        page._let_go()
        before = page._settings()
        try:
            changes = episode_changes(before, page.language, choice)
        except (ValueError, TypeError) as e:
            applog.log("settings", f"new_episode: {e}")
            self.sync()
            return
        if changes:
            page.store.set(changes)
            # *✓ Saved* + Undo as every row's: this row flashes, its Undo puts the placing rules back as they were
            page._saved(self.row._replace(keys=("placing_rules",)), before, changes)
        self.sync()


# --- Journey page: one word ------------------------------------------------------------------------------------- #
class JourneyWord(QWidget):
    """The journey page's picture: the sample word (`W.SAMPLE`) as the journey draws it with the six keys now — its
    size, the pitch line over it (Japanese) or its reading in the pitch ink (tones, Chinese), its meaning (English, or
    your dictionaries' words) at the meaning size (DEF-SIZE), its line at the sentence size with the word underlined,
    and where the line is from (the source's mark, its name too, or only on hover). Always its largest height: a choice never moves the page."""

    def __init__(self, look, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsjourneyword")
        self.setAccessibleName(W.WORD_NAME)
        self.setToolTip(W.WORD_TIP)
        self.look = dict(look)
        self.paints = 0
        self.bottom = 0.0                                    # the last paint's lowest drawn y (a test reads it)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.StyleChange:                  # a text size applied live: sized again
            self.updateGeometry()
            self.update()
        super().changeEvent(event)

    def set_look(self, look):
        """-> True when it moved (repainted only then)."""
        look = dict(look)
        if look == self.look:
            return False
        self.look = look
        self.update()
        return True

    def _fonts(self, word_size=None, sentence_size=None):
        f = _f()
        word = sc._font("settings-question")
        word.setPixelSize(round(WORD_PX.get(word_size or self.look["journey_word_size"], WORD_PX["m"]) * f))
        word.setWeight(600)
        sentence = sc._font("settings-sample")
        sentence.setPixelSize(round(SENTENCE_PX.get(sentence_size or self.look["journey_sentence_size"],
                                                    SENTENCE_PX["m"]) * f))
        small = sc._font("settings-state")
        return word, sentence, small

    def _meaning_font(self, size=None):
        """The meaning's font: the picture's small text at the meaning size (DEF-SIZE: % of today's)."""
        font = sc._font("settings-state")
        pct = size or J.page_value({J.MEANING_SIZE: self.look.get(J.MEANING_SIZE)}, J.MEANING_SIZE)
        font.setPointSizeF(font.pointSizeF() * pct / 100)
        return font

    def sizeHint(self):
        word, sentence, small = self._fonts("l", "l")          # the largest: the height never changes
        meaning = self._meaning_font(max(J.MEANING_SIZES))
        f = _f()
        h = (QFontMetricsF(word).height() + 2 * QFontMetricsF(small).height() + QFontMetricsF(meaning).height()
             + QFontMetricsF(sentence).height() + 82 * f)     # the paint's 60f of gaps + 22f under the last line
        return QSize(round(380 * f), round(h))

    def minimumSizeHint(self):
        return QSize(round(240 * _f()), self.sizeHint().height())

    def paintEvent(self, event):
        self.paints += 1
        c = style.colours()
        f = _f()
        sample = W.SAMPLE[self.look.get("language", "ja")]
        japanese = self.look.get("language", "ja") == "ja"
        word_font, sentence_font, small = self._fonts()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(style.qcolor(c["line"]), 1))
        p.setBrush(style.qcolor(c["cut"]))
        p.drawRoundedRect(box, theme.RADII["r"], theme.RADII["r"])
        centre = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
        y = 22 * f
        pitch = self.look["journey_pitch"] == "shown"
        # the word, and over it its pitch line (heiban: a rise into a flat line, as the journey draws 支度)
        wm = QFontMetricsF(word_font)
        word_w = wm.horizontalAdvance(scrub.shown(sample["word"]))     # measured as drawn: scrubbed
        x0 = (box.width() - word_w) / 2
        if japanese and pitch:
            pen = QPen(style.qcolor(theme.PITCH["heiban"]), max(1.5, 2 * f))
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            line = QPainterPath(QPointF(x0, y + 8 * f))
            line.lineTo(QPointF(x0 + word_w * 0.22, y))
            line.lineTo(QPointF(x0 + word_w, y))
            p.drawPath(line)
        y += 12 * f
        p.setFont(word_font)
        p.setPen(style.qcolor(c["ink"]))
        p.drawText(QRectF(0, y, box.width(), wm.height()), centre, scrub.shown(sample["word"]))
        y += wm.height()
        sm = QFontMetricsF(small)
        p.setFont(small)
        p.setPen(style.qcolor(theme.PITCH["heiban"] if pitch and not japanese else c["ink-dim"]))
        p.drawText(QRectF(0, y, box.width(), sm.height()), centre, scrub.shown(sample["reading"]))
        y += sm.height() + 6 * f
        meaning = sample["en"] if self.look["journey_meanings"] == "en" else sample["yours"]
        meaning_font = self._meaning_font()
        mm = QFontMetricsF(meaning_font)
        p.setFont(meaning_font)
        p.setPen(style.qcolor(c["ink-dim"]))
        p.drawText(QRectF(0, y, box.width(), mm.height()), centre, scrub.shown(meaning))
        y += mm.height() + 14 * f
        # the line, the word in it underlined in the accent
        p.setFont(sentence_font)
        tm = QFontMetricsF(sentence_font)
        before, _word, after = sample["sentence"].partition(sample["word"])
        parts = ((before, c["ink"], False), (sample["word"], c["accent"], True), (after, c["ink"], False))
        total = sum(tm.horizontalAdvance(scrub.shown(text)) for text, _ink, _under in parts)
        x = (box.width() - total) / 2
        for text, ink, under in parts:
            w = tm.horizontalAdvance(scrub.shown(text))
            p.setPen(style.qcolor(ink))
            p.drawText(QRectF(x, y, w + 1, tm.height()), Qt.AlignmentFlag.AlignLeft, scrub.shown(text))
            if under:
                p.setPen(QPen(style.qcolor(ink), max(1.0, f)))
                p.drawLine(QPointF(x, y + tm.ascent() + 3 * f), QPointF(x + w, y + tm.ascent() + 3 * f))
            x += w
        y += tm.height() + 6 * f
        # where it is from: its mark; the mark and its name; or nothing until the pointer is on the line
        where = self.look["source_display"]
        if where != "hover":
            name = sample["source"] if where == "icon_name" else ""
            p.setFont(small)
            mark = 14 * f
            text_w = sm.horizontalAdvance(scrub.shown(name)) + (6 * f if name else 0)
            mx = (box.width() - mark - text_w) / 2
            _tv_mark(p, QRectF(mx, y + (sm.height() - mark) / 2, mark, mark), style.qcolor(theme.GEM[SAMPLE_GEM][1]))
            if name:
                p.setPen(style.qcolor(c["ink-dim"]))
                p.drawText(QRectF(mx + mark + 6 * f, y, text_w + 2, sm.height()), Qt.AlignmentFlag.AlignLeft,
                           scrub.shown(name))
        self.bottom = y + sm.height()
        p.end()


# S12 (Sonic 2026-12-16): the sample's line shows the real source icon — the journey's own mark for its kind (both
# samples are shows: `templates/journey/page.html` KIND_PATH tv, in its kind's gem, KIND_GEM's sapphire)
SAMPLE_GEM = "sapphire"


def _tv_mark(p, rect, colour):
    """The journey's *tv* mark (its 16-unit path: a screen 12 x 8 at (2, 3.5), r 1.5, and its stand) in `rect`."""
    u = rect.width() / 16
    p.save()
    p.setBrush(Qt.BrushStyle.NoBrush)
    pen = QPen(colour, max(1.0, 1.5 * u))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawRoundedRect(QRectF(rect.x() + 2 * u, rect.y() + 3.5 * u, 12 * u, 8 * u), 1.5 * u, 1.5 * u)
    p.drawLine(QPointF(rect.x() + 6 * u, rect.y() + 14 * u), QPointF(rect.x() + 10 * u, rect.y() + 14 * u))
    p.restore()


# --- the chapters ---------------------------------------------------------------------------------------------- #
class ShelfChapters(QObject):
    """The shelf's three slots, filled once: `folders` (Library's picture), `episode` (*A new episode*), `word`
    (Journey page's picture). Each follows the settings as writes land (`bridge.settings_written`)."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.folders = FolderList(page)
        page.custom_row("library_picture").layout().addWidget(self.folders, 1)
        self.episode = NewEpisode(page)
        self.word = JourneyWord(journey_look(page._settings(), page.language))
        page.custom_row("journey_picture").layout().addWidget(self.word, 1)
        page.bridge.settings_written.connect(self._written)
        page.language_set.connect(lambda _language: self._look(read_meanings=False))

    def _look(self, read_meanings):
        """The word's look again: the page's language (Chinese draws its own word), the keys as written; Meanings read
        again only when its key was written (unchosen, it reads a file)."""
        if not _alive(self.word):
            return
        meanings = None if read_meanings else self.word.look.get("journey_meanings")
        self.word.set_look(journey_look(self.page._settings(), self.page.language, meanings))

    def _written(self, keys):
        if not _alive(self.page):
            return
        keys = set(keys)
        if "placing_rules" in keys:
            self.episode.sync()
        if keys & set(JOURNEY_KEYS):
            self._look(read_meanings="journey_meanings" in keys)
