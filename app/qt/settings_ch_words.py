"""The *Your words* chapters' own drawing (the Settings revamp, S5; r7's *Known words*, *Level* and *One word*).

- **Known words' picture** (`know_picture`): where the known words come from (Anki, or a list), its light (the last
  sync's state, `settings_live.connection` — never a probe), the count and a two-part bar: the words Anki gave, and the
  head start a list gave beyond them (KnownWord.json's entries' `source`: Migaku's `List`, Jiten's `Jiten API`). One
  worker read (`read_known_split`), again when words are marked, a sync or an import writes, or the language changes.
- **Level** (`level`'s own control through `settings_page.CONTROLS`): the word over each stop, the slider, the % under
  each stop and the readout box (% of your content · *every N h* once · words to learn). The numbers are the level read
  `settings_live` already makes on a worker (`read_level` → `word_selection.band_previews`, one pass over the token
  store's unknown words, read when the level row is built and when the store, the known words or a level key move —
  never at the window's start nor at Generate; the words over the stops are one more walk down that sorted list). The
  picture row (`level_picture`) stays hidden: the control is the whole picture.
- **One word's picture** (`words_picture`): the pre-cut passage (`app/assets/settings_passages/<lang>.json`, cut by
  `scripts/build_settings_passages.py` with the real analyzer: the window never loads a tokenizer), its marks as the
  three switches stand, and *N words to learn here*. It stands above the switches (r7 puts it beside them: S5a's
  picture row spans the row). The switches are two tablets each (`PAIRS`), through `CONTROLS`.
"""
import html
import json
import os

from PyQt6.QtCore import QObject, QRectF, Qt
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app.qt import bridge
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_live
from app.qt import settings_page
from app.qt import settings_words_strings as W

KNOWN_ID, WORDS_ID, LEVEL_ID = "know_picture", "words_picture", "level"
HIDDEN = ("level_picture",)          # Level's picture is its row's control (`LevelControl`): this row never shows
# the slots this file fills (`shell.settings_attaches`): Level's hidden picture is one, so `attach` runs (and registers
# the controls) before Level's section is built, even when the page opens there
ROWS = (KNOWN_ID, HIDDEN[0], WORDS_ID)
PASSAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "settings_passages")
SWITCH_KEYS = ("logic.ignore_names", "logic.phrase_rows", "logic.count_song_lyrics")


# --- the reads (a worker's; Qt-free) -------------------------------------------------------------------------------- #
def read_known_split(language):
    """(known words, of them the head start beyond Anki's) from KnownWord.json: the known words as every figure counts
    them (`anki_sync.known_figure`: word rows, and the words only sentences make known — never a sentence row); Anki's
    side the words its sync wrote (`anki_sync.SOURCE`) and every sentence's words (only its sync writes sentences), a
    word Anki and a list both hold counted there; the rest — a list, a deck file, your own marks — the head start.
    (0, 0): no file."""
    from app import anki_sync
    try:
        _data, words = anki_sync._read_known_file(language)
    except anki_sync._KnownFileError:
        return 0, 0
    words = [w for w in words or () if isinstance(w, dict)]
    figure = anki_sync.known_figure(language, words)
    anki_words, _sentences = anki_sync.figure_keys([w for w in words if w.get("source") == anki_sync.SOURCE], language)
    anki = len(anki_words - figure.folded) + figure.sentence_words
    return figure.total, max(0, figure.total - anki)


_passages = {}


def passage(language):
    """The shipped passage of `language` (its JSON), read once; None when there is none (a broken file is logged)."""
    if language not in _passages:
        try:
            with open(os.path.join(PASSAGES, f"{language}.json"), encoding="utf-8") as f:
                data = json.load(f)
            _passages[language] = data if isinstance(data, dict) and data.get("lines") else None
        except (OSError, ValueError) as e:
            from app.qt import applog
            applog.log("settings", f"one word: no passage for {language}: {e!r}")
            _passages[language] = None
    return _passages[language]


def cut_key(settings, language):
    """The passage's cut for the switches as they stand: names · idioms (Japanese only) · songs, each 1 / 0."""
    names, phrases, songs = (bool(catalog.value_of(settings, key)) for key in SWITCH_KEYS)
    return f"{int(names)}{int(phrases and language == 'ja')}{int(songs)}"


def passage_html(data, key, colours):
    """(the passage as rich text, its words to learn) for cut `key`: a word to learn in ink, underlined; a set phrase
    as one word in the accent; the rest (grammar, a skipped name, a skipped song) faint."""
    cut = (data.get("cuts") or {}).get(key) or {"spans": [], "count": 0}
    marks = {}
    for line, start, end, kind in cut.get("spans") or ():
        marks.setdefault(line, []).append((start, end, kind))
    faint, ink, accent = colours

    def part(text, colour, under=False):
        style = f"color:{colour};" + ("text-decoration:underline;" if under else "")
        return f'<span style="{style}">{html.escape(text)}</span>' if text else ""

    lines = []
    for i, line in enumerate(data.get("lines") or ()):
        text, at, out = line.get("text", ""), 0, []
        if line.get("song"):
            out.append(part("♪ ", faint))
        for start, end, kind in sorted(marks.get(i, ())):
            out.append(part(text[at:start], faint))
            out.append(part(text[start:end], accent if kind == "phrase" else ink, under=True))
            at = end
        out.append(part(text[at:], faint))
        lines.append("".join(out))
    body = "".join(f'<p style="line-height:160%; margin:0">{line}</p>' for line in lines)     # r7's 1.6
    return body, int(cut.get("count") or 0)


# --- Known words' picture ------------------------------------------------------------------------------------------- #
class _SplitBar(QWidget):
    """Two parts side by side: Anki's (emerald) and a list's head start (the accent), as long as their counts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parts = (0, 0)
        self.setFixedHeight(max(4, round(6 * sc._f())))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_parts(self, anki, listed):
        if (anki, listed) != self.parts:
            self.parts = (anki, listed)
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        w, h = self.width(), self.height()
        p.setBrush(sc._c("groove"))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        anki, listed = self.parts
        total = anki + listed
        if total <= 0:
            p.end()
            return
        gap = 2 if anki and listed else 0
        left = (w - gap) * anki / total
        if anki:
            p.setBrush(sc._c("emerald"))
            p.drawRoundedRect(QRectF(0, 0, left, h), h / 2, h / 2)
        if listed:
            p.setBrush(sc._c("accent"))
            p.drawRoundedRect(QRectF(left + gap, 0, w - left - gap, h), h / 2, h / 2)
        p.end()


class KnownPicture(QObject):
    """Known words' picture: `light`, `source`, `count`, `bar`, `anki_line`, `list_line`; `numbers` the last read."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.numbers = None
        self.asked = 0
        self._build(page.custom_row(KNOWN_ID))
        b = page.bridge
        b.words_marked.connect(lambda language: self.read() if language == page.language else None)
        self._heard = None
        b.automation_changed.connect(self._automation)       # a sync or an import moved the known words
        b.settings_written.connect(lambda *_a: self.paint())
        page.language_set.connect(self._language)
        page.after_first_build(self.read)

    def _automation(self, state):
        """Read again only when the sync's state or the known count moved (it also speaks for every Generate step);
        the light repaints with it."""
        heard = (getattr(state, "sync", None), getattr(state, "known", None))
        if heard != self._heard:
            self._heard = heard
            self.read()

    def _language(self, _language):
        self.numbers = None                          # another language's count never stands under this one's
        self.paint()
        self.read()

    def _build(self, slot):
        f = sc._f()
        box = QFrame(slot)
        box.setObjectName("settingsknown")
        column = QVBoxLayout(box)
        column.setContentsMargins(round(22 * f), round(18 * f), round(22 * f), round(16 * f))
        column.setSpacing(round(10 * f))
        top = QHBoxLayout()
        top.setSpacing(round(10 * f))
        self.light = QLabel("●", box)
        self.source = QLabel(box)
        self.source.setFont(sc._font("settings-tile-name"))
        count = QVBoxLayout()
        count.setSpacing(0)
        self.count = QLabel(W.KNOWN_READING, box)
        self.count.setFont(sc._font("settings-count", tabular=True))
        self.count.setAlignment(Qt.AlignmentFlag.AlignRight)
        known = QLabel(W.KNOWN, box)
        known.setFont(sc._font("settings-figure-caption"))
        known.setAlignment(Qt.AlignmentFlag.AlignRight)
        count.addWidget(self.count)
        count.addWidget(known)
        top.addWidget(self.light)
        top.addWidget(self.source)
        top.addStretch(1)
        top.addLayout(count)
        column.addLayout(top)
        self.bar = _SplitBar(box)
        column.addWidget(self.bar)
        under = QHBoxLayout()
        self.anki_line, self.list_line = QLabel(box), QLabel(box)
        for line in (self.anki_line, self.list_line):
            line.setFont(sc._font("settings-state"))
            line.setTextFormat(Qt.TextFormat.RichText)
        under.addWidget(self.anki_line)
        under.addStretch(1)
        under.addWidget(self.list_line)
        column.addLayout(under)
        box.setStyleSheet(f"QFrame#settingsknown {{ background: {sc._c('cut').name()}; border-radius: "
                          f"{round(12 * f)}px; }}")
        slot.layout().addWidget(box)
        self.box = box
        self.paint()

    def read(self):
        if not settings_page._alive(self.page):
            return
        self.asked += 1
        asked, language = self.asked, self.page.language
        bridge.run_in_worker(read_known_split, language,
                             then=lambda answer: self._read(asked, language, answer),
                             failed=lambda _info: self._read(asked, language, None))

    def _read(self, asked, language, answer):
        if not settings_page._alive(self.page) or asked != self.asked or language != self.page.language:
            return                                   # a newer read is on its way, or the page is gone
        self.numbers = answer
        self.paint()

    def paint(self):
        """Its words and colours from the last read and the road, Anki's light from the live rows' last answer."""
        if not settings_page._alive(self.page):
            return
        settings = self.page._settings()
        road = catalog.known_road(settings, self.page.language, self.page._ctx())
        self.source.setText(W.KNOWN_FROM.get(road, W.KNOWN_FROM["anki"]))
        live = getattr(self.page, "live", None)
        facts = getattr(live, "facts", {}) or {}
        report, sync = facts.get("report"), facts.get("sync")
        lit, state = settings_live.connection(report, sync) if (report or sync) else (None, "unknown")
        if state in ("syncing", "unknown", "checking"):
            lit = None                               # no answer yet: grey, never "didn't answer"
        self.light.setVisible(road == "anki")
        self.light.setStyleSheet(f"color: {sc._c('emerald' if lit else 'ink-faint' if lit is None else 'bad').name()};")
        self.light.setToolTip(W.KNOWN_LIGHT[lit])
        if self.numbers is None:
            self.count.setText(W.KNOWN_READING)
            self.anki_line.setText("")
            self.list_line.setText("")
            self.bar.set_parts(0, 0)
            return
        total, listed = self.numbers
        anki = total - listed
        self.count.setText(W.KNOWN_COUNT.format(n=total))
        self.bar.set_parts(anki, listed)
        self.anki_line.setText(W.KNOWN_ANKI_LINE.format(n=anki, words=html.escape(W.KNOWN_ANKI)) if anki else "")
        self.list_line.setText(W.KNOWN_LIST_LINE.format(n=listed, words=html.escape(W.KNOWN_LIST)) if listed else "")


# --- Level's control ------------------------------------------------------------------------------------------------ #
class _Stops(QWidget):
    """A line of labels, each centred over its stop's x (`place`)."""

    def __init__(self, n, role, parent=None):
        super().__init__(parent)
        self.labels = []
        for _i in range(n):
            label = QLabel(self)
            label.setFont(sc._font(role, tabular=True))
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.labels.append(label)
        self.xs = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.labels[0].sizeHint().height() if self.labels else 0)

    def place(self, xs):
        self.xs = list(xs)
        width = (self.width() / max(1, len(self.labels))) if self.labels else 0
        for label, x in zip(self.labels, self.xs):
            left = min(max(0.0, x - width / 2), self.width() - width)      # the end stops' words kept whole
            label.setGeometry(round(left), 0, round(width), self.height())


class LevelControl(sc._Control):
    """Level's whole picture (r7): the word over each stop, `slider` (`sc.LevelSlider`, no names under it), the % under
    each stop (the chosen one bright) and the readout box. `value()` / `set_value()` / `changed` are the slider's;
    `set_previews(previews, freq)` gives it the level read's numbers (`settings_live._paint_level`)."""

    def __init__(self, bands, value, tooltip=None, name=None, parent=None):
        super().__init__(None, None, parent, focus=Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.bands = list(bands)
        self.previews, self.freq, self.answered = None, True, False
        f = sc._f()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(round(6 * f))
        self.band = QLabel(self)
        self.band.setFont(sc._font("settings-row-name"))
        self.band.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.words = _Stops(len(self.bands), "settings-tile-name", self)
        self.slider = sc.LevelSlider(self.bands, value, tooltip=tooltip, name=name, parent=self, one_name=True)
        self.slider.set_named(False)
        self.slider.changed.connect(self._moved)
        self.percents = _Stops(len(self.bands), "settings-state", self)
        self.box = QFrame(self)
        self.box.setObjectName("settingsreadout")
        self.box.setStyleSheet(f"QFrame#settingsreadout {{ background: {sc._c('cut').name()}; border-radius: "
                               f"{round(10 * f)}px; }}")
        cells = QHBoxLayout(self.box)
        cells.setContentsMargins(round(22 * f), round(14 * f), round(22 * f), round(14 * f))
        self.figures = []
        for i in range(3):
            cell = QVBoxLayout()
            cell.setSpacing(0)
            figure, caption = QLabel(self.box), QLabel(self.box)
            figure.setFont(sc._font("settings-figure", tabular=True))
            caption.setFont(sc._font("settings-figure-caption"))
            caption.setStyleSheet(f"color: {sc._c('ink-dim').name()};")
            cell.addWidget(figure)
            cell.addWidget(caption)
            if i:
                rule = QFrame(self.box)
                rule.setFrameShape(QFrame.Shape.VLine)
                rule.setStyleSheet(f"color: {sc._c('line').name()};")
                cells.addWidget(rule)
            cells.addLayout(cell, 1)
            self.figures.append((figure, caption))
        self.empty = QLabel(W.LEVEL_EMPTY, self)
        self.empty.setFont(sc._font("settings-state"))
        self.empty.setStyleSheet(f"color: {sc._c('ink-dim').name()};")
        for widget in (self.band, self.words, self.slider, self.percents, self.box, self.empty):
            column.addWidget(widget)
        self._paint()

    # --- the control's face (the page's) -------------------------------------------------------------------- #
    def value(self):
        return self.slider.value()

    def set_value(self, value):
        self.slider.set_value(value)
        self._paint()

    def busy(self):
        return self.slider.busy()

    def set_previews(self, previews, freq=True, answered=True):
        """The level read's numbers ({band: preview} or None: no store yet) and whether the level picks the words
        (`freq`; Coverage % or a word list: the box hides, the row's line names what picks)."""
        self.previews, self.freq, self.answered = previews, bool(freq), bool(answered)
        self._paint()

    def _moved(self, value):
        self._paint()
        self.changed.emit(value)

    # --- drawing -------------------------------------------------------------------------------------------- #
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event):
        super().showEvent(event)
        self._place()

    def _place(self):
        xs = [self.slider.chamber(i).x() + self.slider.x() for i in range(len(self.bands))]
        self.words.place(xs)
        self.percents.place(xs)

    def _paint(self):
        keys = [key for key, _name in self.bands]
        chosen = keys.index(self.value()) if self.value() in keys else 0
        self.band.setText(dict(self.bands).get(self.value(), ""))
        previews = self.previews or {}
        for i, key in enumerate(keys):
            preview = previews.get(key) or {}
            word, percent = preview.get("word") or "", preview.get("coverage_percent")
            label = self.words.labels[i]
            label.setText(word)
            label.setToolTip(W.LEVEL_WORD_TIP.format(word=word) if word else "")
            label.setStyleSheet(f"color: {sc._c('ink' if i <= chosen else 'ink-faint').name()};")
            pct = self.percents.labels[i]
            pct.setText(W.LEVEL_PERCENT.format(percent=percent) if isinstance(percent, (int, float)) else "")
            weight = "font-weight: 700;" if i == chosen else ""
            pct.setStyleSheet(f"color: {sc._c('ink' if i == chosen else 'ink-faint').name()}; {weight}")
        preview = previews.get(self.value())
        self.box.setVisible(bool(preview) and self.freq)
        self.empty.setVisible(self.previews is None and self.freq and self.answered)    # (never before a read)
        if preview:
            hours = preview.get("hours_between")
            every = ""
            if hours and hours > 0:
                every = (W.LEVEL_EVERY_MIN.format(minutes=max(1, round(hours * 60))) if hours < 1 else
                         W.LEVEL_EVERY_H.format(hours=settings_live._hours(hours)))
            texts = ((W.LEVEL_PERCENT.format(percent=preview.get('coverage_percent', 0)), W.LEVEL_COVERAGE),
                     (every, W.LEVEL_EVERY_LINE if every else ""),
                     (W.KNOWN_COUNT.format(n=preview.get('word_count', 0)), W.LEVEL_WORDS))
            for (figure, caption), (big, small) in zip(self.figures, texts):
                figure.setText(big)
                caption.setText(small)


def _level(row, value, settings, page):
    bands = [(band, label) for band, label, _line in catalog.options(row, settings, page.language)]
    return LevelControl(bands, value[row.keys[0]], tooltip=row.tip, name=row.label)


# --- One word: the passage and the switches as pairs ---------------------------------------------------------------- #
def _pair(row, value, settings, page):
    if not isinstance(value, bool):
        raise ValueError(f"{row.id}: not a switch's value: {value!r}")        # the page shows the default (B2)
    options = [(v, label) for v, label in W.PAIRS[row.id]]
    return sc.Tablets(options, multi=False, value=value, tooltip=row.tip, name=row.label)


class WordsPicture(QObject):
    """One word's picture: `text` (the passage, marked as the switches stand), `count` (*N words to learn here*);
    `key` the cut shown."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.key = None
        self._build(page.custom_row(WORDS_ID))
        page.bridge.settings_written.connect(lambda *_a: self.paint())
        page.language_set.connect(lambda _language: self.paint())

    def _build(self, slot):
        f = sc._f()
        box = QFrame(slot)
        box.setObjectName("settingspassage")
        box.setStyleSheet(f"QFrame#settingspassage {{ background: {sc._c('cut').name()}; border-radius: "
                          f"{round(12 * f)}px; }}")
        column = QVBoxLayout(box)
        column.setContentsMargins(round(22 * f), round(18 * f), round(22 * f), round(14 * f))
        column.setSpacing(round(12 * f))
        self.text = QLabel(box)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setWordWrap(True)
        self.text.setFont(sc._font("settings-sample"))
        self.text.setToolTip(W.PASSAGE_TIP)
        rule = QFrame(box)
        rule.setFrameShape(QFrame.Shape.HLine)
        rule.setStyleSheet(f"color: {sc._c('line').name()};")
        self.count = QLabel(box)
        self.count.setTextFormat(Qt.TextFormat.RichText)
        self.count.setFont(sc._font("settings-state"))
        for widget in (self.text, rule, self.count):
            column.addWidget(widget)
        slot.layout().addWidget(box)
        self.box = box
        self.paint()

    def paint(self):
        if not settings_page._alive(self.page):
            return
        language = self.page.language
        data = passage(language)
        self.box.setVisible(data is not None)
        if data is None:
            return
        key = (language, cut_key(self.page._settings(), language))
        if key == self.key:
            return
        self.key = key
        colours = tuple(sc._c(name).name() for name in ("ink-faint", "ink", "accent"))
        text, count = passage_html(data, key[1], colours)
        self.text.setText(text)
        self.count.setText(W.PASSAGE_COUNT_LINE.format(n=count, words=html.escape(W.PASSAGE_COUNT)))


def attach(page):
    """S5: the *Your words* chapters' pictures and own controls (`settings_page.CONTROLS`: Level, the three switches)."""
    settings_page.CONTROLS[LEVEL_ID] = _level
    for row_id in W.PAIRS:
        settings_page.CONTROLS[row_id] = _pair
    page.custom_row(HIDDEN[0]).layout().addWidget(QWidget())      # (holds nothing: its row never shows)
    page.ch_words = (KnownPicture(page), WordsPicture(page))
