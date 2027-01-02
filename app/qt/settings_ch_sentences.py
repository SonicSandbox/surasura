"""The *Your sentences* chapters' own drawing (the Settings revamp, S7; r7's Practicing, Card line, Length, Spoilers).

Each chapter's picture is its value row's own control (`settings_page.CONTROLS`), so the picture rows stay hidden
(`HIDDEN`: they are this file's slots, so `attach` runs — and registers the controls — before those sections build):
- **Practicing** (`sentence_sources`): four tiles (Balanced · Speaking · Reading · Anime: the presets they write,
  `settings_catalog.SOURCE_PRESETS`), the kinds as chips (a press: ▲ more → ▼ less → as the others; the mix is then
  your own and no tile is lit), a real line from the lit tile's kind, *Spoken words count double* (Japanese only) and
  *Say them out loud* → Piyo's row, shown only once Piyo has kept a round (`practice_rounds.last_round`).
- **Card line** (`connect_sentence_dial`, with Connect): Best | Nearest, each a real line, a string of stones (where
  you are, where the line comes from) and a name; Best names its title and episode (a library line), Nearest's other
  new word has the amber dotted underline.
- **Length** (`sentence_length`): Short 8–20 · Medium 14–30 · Long 24–60, each with a real line, and the band
  (0–80): drag an end and the length is *Your own*. One write per release (both ends and `sentence_length_chosen`,
  `settings_catalog.change`), never per move. *Never longer than* (`max_chars`) 80 · 150 · 300 stays apart.
- **Spoilers** (`spoilers`): None · Next episode · Any, drawn on the show at the top of Current (S12; nine
  sample episodes, three watched, without one).

The lines are `settings_examples.examples(language)`'s (the learner's own after a Generate, shipped samples until
then: a sample's tooltip says so), read once per page and language on a worker, when the first of these controls is
built — never at Settings' open nor at Generate.
"""
import html

from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app import scrub, theme
from app.qt import bridge
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_page
from app.qt import settings_sentences_strings as T

FOCUS_ID, LINE_ID, LENGTH_ID, MAX_ID, SPOIL_ID = (
    "sentence_sources", "connect_sentence_dial", "sentence_length", "max_chars", "spoilers")
HIDDEN = ("focus_picture", "line_picture", "length_picture", "spoil_picture")
ROWS = HIDDEN                       # the slots this file fills (`shell.settings_attaches`)
SIZES = {"short": (8, 20), "medium": (14, 30), "long": (24, 60)}   # = settings_examples.SIZES (a test holds them)
RULER = 80                          # the band's scale, 0–80 characters
LEAST_GAP = 4                       # the band's ends at least this far apart
MAX_CHOICES = (80, 150, 300)
CAP_MOST = 9999                 # *Your own*'s field: a line longer than this never shows (S12)
CAP_LEAST = 20                  # … and at least the top of Short (the lead, S12 review #3: a cap of 5 left no examples)
STONES = 12                         # the card line's string: where you are, where each line comes from (r7)
HERE, BEST_AT = 2, 9
EPISODES, WATCHED = 9, 3


# --- the lines: one worker read per page and language ---------------------------------------------------------------- #
def _examples(page, then):
    """Call `then(examples)` with `settings_examples.examples(page.language)` — at once when this page has them for its
    language, else once the one worker read answers (shipped samples if it fails)."""
    held = getattr(page, "_s7_examples", None)
    language = page.language
    if held is not None and held[0] == language:
        if held[1] is not None:
            then(held[1])
        else:
            held[2].append(then)
        return
    waiting = [then]
    page._s7_examples = (language, None, waiting)

    def answer(data):
        if not settings_page._alive(page) or page._s7_examples[2] is not waiting:
            return
        page._s7_examples = (language, data, [])
        for call in waiting:
            call(data)

    def failed(_info):
        from app.services import settings_examples
        answer(settings_examples.shipped(language))

    from app.services import settings_examples
    bridge.run_in_worker(settings_examples.examples, language, then=answer, failed=failed)


def _later(control, page, fill):
    """`fill(examples)` on `control` once the lines are read, unless it is gone by then."""
    _examples(page, lambda data: fill(data) if settings_page._alive(control) else None)


# --- drawing parts --------------------------------------------------------------------------------------------------- #
class _Line(QWidget):
    """A real line, wrapped: its word lit (the accent, underlined), another new word amber with a dotted underline
    (`warn`), the rest ink — or all dimmer while its tile isn't the lit one. Takes no click."""

    def __init__(self, role="settings-sample", parent=None):
        super().__init__(parent)
        self.role, self.line, self.bright = role, None, True
        self.doc = QTextDocument(self)
        self.doc.setDocumentMargin(0)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.restyle()

    def set_line(self, line, bright=None):
        if (line or {}) == self.line and (bright is None or bright == self.bright):
            return
        self.line = line or {}
        if bright is not None:
            self.bright = bright
        self._build()

    def light(self, bright):
        if bright != self.bright:
            self.bright = bright
            self._build()

    def restyle(self):
        self.doc.setDefaultFont(sc._font(self.role))
        self._build()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.FontChange and \
                self.doc.defaultFont().families() != sc._font(self.role).families():     # another language's face
            self.restyle()
        super().changeEvent(event)

    def text(self):
        return (self.line or {}).get("text", "")

    def _build(self):
        line = self.line or {}
        text = line.get("text", "")
        ink = sc._c("ink" if self.bright else "ink-faint")
        lit = sc._c("accent")
        amber = QColor(theme.STATUS["warn"])
        if not self.bright:
            lit.setAlphaF(0.55)
            amber.setAlphaF(0.55)
        marks = []
        word = line.get("word")
        if isinstance(word, (list, tuple)) and len(word) == 2:
            marks.append((word[0], word[1], "word"))
        for other in line.get("other") or ():
            if isinstance(other, (list, tuple)) and len(other) == 2:
                marks.append((other[0], other[1], "other"))
        self.doc.clear()
        cursor = QTextCursor(self.doc)
        block = QTextBlockFormat()
        block.setLineHeight(118, 1)            # ProportionalHeight, of the font's own line: r7's 1.6 of its size
        cursor.setBlockFormat(block)

        def put(part, colour, under=None):
            if not part:
                return
            f = QTextCharFormat()
            f.setForeground(colour)
            if under is not None:
                f.setUnderlineStyle(under)
                f.setUnderlineColor(colour)
            cursor.insertText(part, f)
        at = 0
        for start, end, kind in sorted(marks):
            if not (0 <= start < end <= len(text)) or start < at:
                continue                            # (a span off the text, or over another: left plain)
            put(text[at:start], ink)
            if kind == "word":
                put(text[start:end], lit, QTextCharFormat.UnderlineStyle.SingleUnderline)
            else:
                put(text[start:end], amber, QTextCharFormat.UnderlineStyle.DotLine)
            at = end
        put(text[at:], ink)
        self.updateGeometry()
        self.update()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        self.doc.setTextWidth(max(1, width))
        return int(self.doc.size().height() + 1)

    def sizeHint(self):
        return QSize(round(160 * sc._f()), self.heightForWidth(self.width() if self.width() > 1 else 240))

    def minimumSizeHint(self):
        return QSize(round(80 * sc._f()), self.heightForWidth(self.width() if self.width() > 1 else 240))

    def paintEvent(self, _event):
        self.doc.setTextWidth(max(1, self.width()))
        p = QPainter(self)
        self.doc.drawContents(p)
        p.end()


class _Stones(QWidget):
    """A string of stones (r7's `row8`): `states` per stone — "gem" (a sapphire), "dim" (a faint one), "dark" (a
    pebble) — and a ring round stone `ring` (where you are)."""

    def __init__(self, states, ring, parent=None):
        super().__init__(parent)
        self.states, self.ring, self.bright = list(states), ring, True
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def light(self, bright):
        if bright != self.bright:
            self.bright = bright
            self.update()

    def sizeHint(self):
        return QSize(round(len(self.states) * 26 * sc._f()), round(26 * sc._f()))

    def minimumSizeHint(self):
        # (11 a stone: *Spoilers*' three tiles fit the smallest window at text size L; at 14 they widened the whole page)
        return QSize(round(len(self.states) * 11 * sc._f()), round(26 * sc._f()))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setOpacity(1.0 if self.bright else 0.6)
        n = len(self.states)
        step = min(self.width() / max(n, 1), 31 * sc._f())
        side = min(step * 0.62, 13 * sc._f())
        y = self.height() / 2
        base, light, edge = (QColor(c) for c in theme.GEM["sapphire"])
        pebble, pebble_edge = sc._c("ink-faint"), sc._c("cut")
        for i, state in enumerate(self.states):
            centre = QPointF(step * (i + 0.5), y)
            if i == self.ring:
                p.setPen(QPen(QColor(theme.GEM["emerald"][1]), max(1.0, 1.3 * sc._f())))
                p.setBrush(Qt.BrushStyle.NoBrush)
                r = side * 0.95
                p.drawEllipse(centre, r, r)
            if state == "gem" or state == "dim":
                p.save()
                if state == "dim":
                    p.setOpacity(p.opacity() * 0.45)
                sc.paint_gem(p, centre, side * 0.85, side, base, edge, light)
                p.restore()
            else:
                pb = QColor(pebble)
                pb.setAlphaF(0.55)
                sc.paint_gem(p, centre, side * 0.7, side * 0.62, pb, pebble_edge, pb.lighter(115))
        p.end()


class _Tiles(sc.ChoiceTiles):
    """`sc.ChoiceTiles` whose slots' drawings dim and brighten with their tile's words (`light(bright)`) and take a
    new text size with it (`restyle`)."""

    def set_value(self, value):
        if self._find(value) == self._index:
            return                           # (the page's refresh after any write: nothing moved, nothing painted)
        super().set_value(value)

    def restyle(self):
        super().restyle()
        for tile in getattr(self, "tiles", ()):
            for part in tile.slot.findChildren(QWidget):
                if part.parent() is tile.slot and hasattr(part, "restyle"):
                    part.restyle()

    def _light(self):
        super()._light()
        for i, tile in enumerate(self.tiles):
            for part in tile.slot.findChildren(QWidget):
                if hasattr(part, "light") and part.parent() is tile.slot:
                    part.light(i in (self._index, self._hover))


class _TileIcon(QLabel):
    """A tile's drawn mark (`settings_page.ICONS`): its tile's ink — bright chosen or under the pointer, else dim."""

    def __init__(self, icon, parent=None):
        super().__init__(parent)
        self.icon, self.bright = icon, False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._draw()

    def _draw(self):
        self.setPixmap(settings_page.icon_pixmap(self.icon, "ink" if self.bright else "ink-dim", "settings-tile-icon"))

    def light(self, bright):
        if bright != self.bright:
            self.bright = bright
            self._draw()

    def restyle(self):
        self._draw()


def _box(parent):
    box = QFrame(parent)
    box.setObjectName("s7box")
    f = sc._f()
    box.setStyleSheet(f"QFrame#s7box {{ background: {sc._c('cut').name()}; border-radius: {round(10 * f)}px; }}")
    return box


def _small(text, parent, role="settings-state", colour="ink-dim"):
    label = QLabel(text, parent)
    label.setFont(sc._font(role))
    label.setStyleSheet(f"color: {sc._c(colour).name()};")
    return label


def _sample_tip(widget, line):
    widget.setToolTip(T.SAMPLE_TIP if (line or {}).get("sample") else "")


# --- Practicing ------------------------------------------------------------------------------------------------------ #
class _Chip(QWidget):
    """One kind as a chip: its name and ▲ / ▼ (none: as the others). Pressed by its `_Chips`."""

    def __init__(self, kind, name, parent):
        super().__init__(parent)
        self.kind, self.name, self.level = kind, name, "normal"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.restyle()

    def restyle(self):
        self.setFont(sc._font("settings-state"))
        self.updateGeometry()

    def words(self):
        glyph = T.CHIP_GLYPH[self.level]
        return f"{self.name} {glyph}" if glyph else self.name

    def sizeHint(self):
        f = sc._f()
        width = self.fontMetrics().horizontalAdvance(self.words())
        return QSize(round(width + 22 * f), round(sc._px("settings-chip-h")))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        f = sc._f()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        lit = self.level != "normal"
        p.setPen(QPen(sc._c("accent" if self.level == "more" else "line"), 1))
        p.setBrush(sc._c("accent-wash" if self.level == "more" else "cut"))
        p.drawRoundedRect(r, 7 * f, 7 * f)
        p.setFont(sc._font("settings-state"))
        p.setPen(sc._c("ink" if lit else "ink-dim"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, scrub.shown(self.words()))
        p.end()


class _Chips(sc._Control):
    """The kinds as chips, wrapped onto as many lines as the width needs. `changed(lines)` on a press."""

    def __init__(self, names, parent=None):
        super().__init__(T.FOCUS_TIP, None, parent)
        self.chips = [_Chip(kind, name, self) for kind, name in names]
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._cursor = 0

    def set_lines(self, lines):
        if lines == self.lines():
            return
        for chip in self.chips:
            chip.level = lines.get(chip.kind, "normal")
            chip.update()
        self._place(self.width())

    def lines(self):
        return {chip.kind: chip.level for chip in self.chips if chip.level != "normal"}

    def _place(self, width, move=True):
        f = sc._f()
        gap = round(6 * f)
        x = y = 0
        line_h = 0
        for chip in self.chips:
            size = chip.sizeHint()
            if x and x + size.width() > width:
                x, y = 0, y + line_h + gap
            if move:
                chip.setGeometry(x, y, size.width(), size.height())
            x += size.width() + gap
            line_h = size.height()
        return y + line_h

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(width, move=False)

    def sizeHint(self):
        return QSize(round(600 * sc._f()), self.heightForWidth(self.width() if self.width() > 1 else 600))

    def minimumSizeHint(self):
        return QSize(round(120 * sc._f()), self.heightForWidth(self.width() if self.width() > 1 else 600))

    def resizeEvent(self, event):
        self._place(self.width())
        super().resizeEvent(event)

    def restyle(self):
        for chip in self.chips:
            chip.restyle()
        self._place(self.width())
        super().restyle()

    def focusInEvent(self, event):
        self.setAccessibleDescription(self.chips[self._cursor].words())
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.update()
        super().focusOutEvent(event)

    def paintEvent(self, _event):
        if self.hasFocus():                  # Tab's cursor: a ring round the chip Space would press
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            sc.paint_ring(p, QRectF(self.chips[self._cursor].geometry()).adjusted(-2, -2, 2, 2), 9 * sc._f())
            p.end()

    def _at(self, pos):
        for chip in self.chips:
            if chip.geometry().contains(pos.toPoint()):
                return chip
        return None

    def _part_tip(self, pos):
        chip = self._at(pos)
        return T.CHIP_TIP.format(kind=chip.name, level=T.CHIP_LEVEL[chip.level]) if chip else None

    def _press(self, chip):
        chip.level = {"normal": "more", "more": "less", "less": "normal"}[chip.level]
        self._place(self.width())
        chip.update()
        self.changed.emit(self.lines())

    def mouseReleaseEvent(self, event):
        chip = self._at(event.position())
        if chip is not None and event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._cursor = self.chips.index(chip)
            self._press(chip)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self._cursor = (self._cursor + (1 if key == Qt.Key.Key_Right else -1)) % len(self.chips)
            self.setAccessibleDescription(self.chips[self._cursor].words())
            self.update()
        elif key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._press(self.chips[self._cursor])
            self.setAccessibleDescription(self.chips[self._cursor].words())
            self.update()
        else:
            super().keyPressEvent(event)


def _kind_name(kind):
    from app.qt import settings_strings as S, strings
    return S.SOURCE_VIDEO if kind == "video" else strings.ITEM_TYPES.get(kind, kind)


class PractisingControl(sc._Control):
    """*What are you practicing?*: the tiles, the chips, the line, the tick and Piyo. Its value is the row's
    ({lines key: {kind: level}, tick key: bool}); a tile writes its preset's lines and keeps the tick."""

    def __init__(self, value, page, tooltip=None, name=None, parent=None):
        super().__init__(None, name, parent, focus=Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        from app.qt import settings_strings as S
        self.page, self.language = page, page.language
        self._value = self._clean(value)
        self.head = QWidget(self)                    # (the page puts a "levels" row's head beside its title: none)
        self.head.hide()
        f = sc._f()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(round(12 * f))
        self.tiles = _Tiles([(preset, label, "", S.SOURCE_PRESET_TIPS.get(preset))
                             for preset, label, _key in T.FOCUS_TILES], self._lit(), tooltip=T.FOCUS_TIP,
                            name=name, parent=self)
        for preset, _label, _key in T.FOCUS_TILES:       # S12: r7's mark over each tile's name
            tile = self.tiles.tiles[self.tiles._find(preset)]
            tile.slot.layout().addWidget(_TileIcon(T.FOCUS_ICONS[preset], tile.slot), 0, Qt.AlignmentFlag.AlignHCenter)
            tile.name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.tiles._light()
        self.tiles.changed.connect(self._tile)
        self.chips = _Chips([(kind, _kind_name(kind)) for kind in T.CHIP_ORDER if kind in catalog.source_kinds()],
                            self)
        self.chips.set_lines(self._value[catalog.SOURCE_LINES_KEY])
        self.chips.changed.connect(self._chips)
        self.box = _box(self)
        row = QHBoxLayout(self.box)
        row.setContentsMargins(round(22 * f), round(14 * f), round(22 * f), round(14 * f))
        self.line = _Line("settings-sample", self.box)
        self.source = _small("", self.box)
        row.addWidget(self.line, 1)
        row.addWidget(self.source, 0, Qt.AlignmentFlag.AlignBottom)
        column.addWidget(self.tiles)
        column.addWidget(self.chips)
        column.addWidget(self.box)
        # *Spoken words count double* (Japanese only, SOURCE-PREF): its line hidden in another language
        self.tick = sc.Toggle(self._value[catalog.SOURCE_SPOKEN_KEY], tooltip=S.SOURCE_SPOKEN_ABOUT,
                              name=S.SOURCE_SPOKEN)
        self.tick.changed.connect(self._ticked)
        self.tick_row = self._line_of(S.SOURCE_SPOKEN, self.tick)
        self.tick_row.setVisible(self.language == "ja")
        column.addWidget(self.tick_row)
        self.piyo = sc.Door(T.PIYO, tooltip=T.PIYO_TIP, name=T.SAY_OUT_LOUD)
        self.piyo.clicked.connect(lambda: page.reveal("practice_ai") if settings_page._alive(page) else None)
        self.piyo_row = self._line_of(T.SAY_OUT_LOUD, self.piyo)
        self.piyo_row.hide()                         # shown once Piyo has kept a round (`_read_piyo`)
        column.addWidget(self.piyo_row)
        self.examples = None
        self._grey()
        self._show_line()
        _later(self, page, self._read)
        self._read_piyo()
        page.language_set.connect(self._language)

    def _language(self, language):
        """Another language on the same page: its lines, its Piyo, its tick (the page writes the values again)."""
        if not settings_page._alive(self) or language == self.language:
            return
        self.language = language
        self.tick_row.setVisible(language == "ja")
        self.piyo_row.hide()
        self.examples = None
        self._show_line()
        _later(self, self.page, self._read)
        self._read_piyo()

    def restyle(self):
        for part in (self.tiles, self.chips, self.line, self.tick):
            part.restyle()
        self.source.setFont(sc._font("settings-state"))
        for row in (self.tick_row, self.piyo_row):
            row.findChild(QLabel).setFont(sc._font("settings-row-name"))
        super().restyle()

    def _line_of(self, words, control):
        holder = QWidget(self)
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(_small(words, holder, "settings-row-name", "ink"), 1)
        row.addWidget(control, 0, Qt.AlignmentFlag.AlignRight)
        return holder

    def _read_piyo(self):
        from app.qt import settings_live
        language = self.language
        bridge.run_in_worker(settings_live.read_piyo, language,
                             then=lambda last: self._piyo(last) if settings_page._alive(self)
                             and language == self.language else None,
                             failed=lambda _info: None)

    def _piyo(self, last):
        self.piyo_row.setVisible(last is not None)

    @staticmethod
    def _clean(value):
        if not isinstance(value, dict):
            raise TypeError(f"Practising takes {{key: value}}: {value!r}")
        return {catalog.SOURCE_LINES_KEY: catalog.source_lines(value.get(catalog.SOURCE_LINES_KEY)),
                catalog.SOURCE_SPOKEN_KEY: value.get(catalog.SOURCE_SPOKEN_KEY) is True}

    def _lit(self):
        """The tile whose preset's lines are the value's (the tick aside: it is its own line), else None."""
        lines = self._value[catalog.SOURCE_LINES_KEY]
        for preset, _label, _key in T.FOCUS_TILES:
            if catalog.SOURCE_PRESETS[preset][0] == lines:
                return preset
        return None

    def value(self):
        return {catalog.SOURCE_LINES_KEY: dict(self._value[catalog.SOURCE_LINES_KEY]),
                catalog.SOURCE_SPOKEN_KEY: self._value[catalog.SOURCE_SPOKEN_KEY]}

    def set_value(self, value):
        value = self._clean(value)
        if value == self._value:
            return
        self._value = value
        self.tiles.set_value(self._lit())
        self.chips.set_lines(self._value[catalog.SOURCE_LINES_KEY])
        self.tick.set_value(self._value[catalog.SOURCE_SPOKEN_KEY])
        self._grey()
        self._show_line()

    def _emit(self):
        self._grey()
        self._show_line()
        self.changed.emit(self.value())

    def _tile(self, preset):
        self._value[catalog.SOURCE_LINES_KEY] = dict(catalog.SOURCE_PRESETS[preset][0])
        self.chips.set_lines(self._value[catalog.SOURCE_LINES_KEY])
        self._emit()

    def _chips(self, lines):
        self._value[catalog.SOURCE_LINES_KEY] = catalog.source_lines(lines)
        self.tiles.set_value(self._lit())
        self._emit()

    def _ticked(self, on):
        self._value[catalog.SOURCE_SPOKEN_KEY] = bool(on)
        self.changed.emit(self.value())

    def _grey(self):
        from app.qt import settings_strings as S       # the tick counts only beside a line: greyed while none
        some = bool(self._value[catalog.SOURCE_LINES_KEY])
        self.tick.setEnabled(some)
        self.tick.setToolTip(S.SOURCE_SPOKEN_ABOUT if some else S.SOURCE_SPOKEN_GREY)

    def _read(self, examples):
        if self.page._s7_examples[0] != self.language:
            return                               # (an answer for the language before)
        self.examples = examples
        self._show_line()

    def _show_line(self):
        lit = self._lit()
        key = dict((preset, k) for preset, _l, k in T.FOCUS_TILES).get(lit, "balanced")
        focus = (self.examples or {}).get("focus") or {}
        line = focus.get(key)
        if line is None:                     # a kind the library has no line of (zh ships no anime line): Balanced's
            key, line = "balanced", focus.get("balanced")
        self.line.set_line(line)
        kind = (line or {}).get("kind")
        self.source.setText(T.FROM_ANYWHERE if key == "balanced" or kind not in T.FROM else T.FROM[kind])
        _sample_tip(self.box, line)


def _practising(row, value, settings, page):
    return PractisingControl(value, page, tooltip=row.tip, name=row.label)


# --- Card line ------------------------------------------------------------------------------------------------------- #
def best_words(line):
    """Best's line under its name: its title and episode for a library line, r7's words for a sample or none."""
    line = line or {}
    title = line.get("title")
    if line.get("sample") or not title:
        return T.BEST_LINE
    title = scrub.shown(str(title))
    episode = line.get("episode")
    if isinstance(episode, int) and not isinstance(episode, bool):
        return T.BEST_FROM_EPISODE.format(title=title, n=episode)
    return T.BEST_FROM.format(title=title)


def nearest_words(line):
    """Nearest's line under its name, as rich text: where it comes from, and its other new words in amber."""
    n = (line or {}).get("others") or 0
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        return html.escape(T.NEAREST_LINE)
    more = T.NEAREST_MORE.get(n) or T.NEAREST_MORE_N.format(n=n)
    amber = theme.STATUS["warn"]
    return (f"{html.escape(T.NEAREST_LINE)} · <span style=\"color:{amber}; text-decoration: underline\">"
            f"{html.escape(more)}</span>")


def _card_line(row, value, settings, page):
    if value not in dict(T.LINE_TILES):
        raise ValueError(f"{row.id}: not a card line: {value!r}")        # the page shows the default (B2)
    tiles = _Tiles([(v, label, " ") for v, label in T.LINE_TILES], value, tooltip=row.tip, name=row.label)
    lines = {}
    for v, _label in T.LINE_TILES:
        slot = tiles.slot(v).layout()
        line = _Line("settings-sample-wide", tiles.slot(v))
        at = BEST_AT if v == "best" else HERE
        stones = _Stones(["gem" if i == at else "dark" for i in range(STONES)], HERE, tiles.slot(v))
        slot.addWidget(line)
        slot.addStretch(1)
        slot.addWidget(stones)
        lines[v] = line
    for tile in tiles.tiles:
        tile.line.setTextFormat(Qt.TextFormat.RichText)
    tiles._light()

    def fill(examples):
        got = (examples or {}).get("line") or {}
        for i, (v, _label) in enumerate(T.LINE_TILES):
            line = got.get(v)
            lines[v].set_line(line)
            tile = tiles.tiles[i]
            tile.line.setText(html.escape(best_words(line)) if v == "best" else nearest_words(line))
            _sample_tip(tile, line)
    fill(None)
    _later(tiles, page, fill)
    page.language_set.connect(lambda _language: _later(tiles, page, fill) if settings_page._alive(tiles) else None)
    return tiles


# --- Length ---------------------------------------------------------------------------------------------------------- #
def size_of(pair):
    """The tile `pair` is, or None (your own)."""
    for size, ends in SIZES.items():
        if tuple(pair) == ends:
            return size
    return None


class _MiniBand(QWidget):
    """A tile's size on the 0–80 scale: a faint track and its part lit."""

    def __init__(self, ends, parent=None):
        super().__init__(parent)
        self.ends, self.bright = ends, False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedHeight(round(6 * sc._f()))

    def light(self, bright):
        if bright != self.bright:
            self.bright = bright
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        h, w = self.height(), self.width()
        track = sc._c("line")
        track.setAlphaF(0.45)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        lo, hi = self.ends
        p.setBrush(sc._c("accent") if self.bright else sc._c("ink-faint"))
        p.drawRoundedRect(QRectF(w * lo / RULER, 0, w * (hi - lo) / RULER, h), h / 2, h / 2)
        p.end()


class _Band(sc._Control):
    """The band with two ends on 0–80 (ticks every 10, each end's number over it). Dragging moves it (`moved`); the
    release says it once (`changed((low, high))`). Keys: Left / Right move the high end by one, with Shift the low; a
    held key says it once, at its release. A saved high end past 80 sits at the scale's end, its own number over it."""

    def __init__(self, pair, tooltip=None, name=None, parent=None):
        super().__init__(tooltip, name, parent)
        self.pair = list(pair)
        self.held = None
        self.moved = None
        self.setMinimumHeight(round(48 * sc._f()))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(round(420 * sc._f()), round(48 * sc._f()))

    def set_pair(self, pair):
        if list(pair) != self.pair:
            self.pair = list(pair)
            self.update()

    def _track(self):
        pad = 12 * sc._f()
        return pad, max(1.0, self.width() - 2 * pad)

    def _x(self, n):
        left, span = self._track()
        return left + span * min(max(n, 0), RULER) / RULER

    def _n(self, x):
        left, span = self._track()
        return round((x - left) / span * RULER)

    def _move(self, end, n):
        lo, hi = self.pair
        if end == 0:
            lo = max(0, min(hi - LEAST_GAP, n))
        else:                                # (a saved end past the scale is kept until moved below the scale's end)
            hi = min(max(RULER, hi) if n >= RULER else RULER, max(lo + LEAST_GAP, n))
        if [lo, hi] != self.pair:
            self.pair = [lo, hi]
            self.update()
            if self.moved is not None:
                self.moved(tuple(self.pair))
            return True
        return False

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.isEnabled():
            return
        x = event.position().x()
        self.held = min((0, 1), key=lambda e: abs(self._x(self.pair[e]) - x))
        self._start = tuple(self.pair)

    def mouseMoveEvent(self, event):
        if self.held is not None:
            self._move(self.held, self._n(event.position().x()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.held is not None:
            self.held = None
            if tuple(self.pair) != self._start:
                self.changed.emit(tuple(self.pair))

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            if not event.isAutoRepeat():
                self._start = tuple(self.pair)
            end = 0 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self._move(end, self.pair[end] + (1 if key == Qt.Key.Key_Right else -1))
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right) and not event.isAutoRepeat():
            if tuple(self.pair) != getattr(self, "_start", tuple(self.pair)):
                self.changed.emit(tuple(self.pair))
            return
        super().keyReleaseEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        f = sc._f()
        y = self.height() * 0.5
        left, span = self._track()
        p.setPen(QPen(sc._c("line"), max(1.0, 2 * f)))
        p.drawLine(QPointF(left, y), QPointF(left + span, y))
        lo, hi = self.pair
        p.setPen(QPen(sc._c("accent"), max(2.0, 4 * f), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(self._x(lo), y), QPointF(self._x(hi), y))
        p.setFont(sc._font("settings-state"))
        fm = p.fontMetrics()
        p.setPen(sc._c("ink-faint"))
        for t in range(0, RULER + 1, 10):
            words = str(t)
            at = QPointF(self._x(t) - fm.horizontalAdvance(words) / 2, y + 8 * f + fm.ascent())
            p.drawText(at, scrub.shown(words))
        base, light, edge = (QColor(c) for c in theme.GEM["sapphire"])
        side = 14 * f
        p.setFont(sc._font("settings-state", 700))
        fm = p.fontMetrics()
        for n in (lo, hi):
            centre = QPointF(self._x(n), y)
            sc.paint_gem(p, centre, side * 1.1, side, base, edge, light)
            p.setPen(sc._c("ink"))
            words = str(n)
            at = QPointF(centre.x() - fm.horizontalAdvance(words) / 2, y - side * 0.7 - fm.descent())
            p.drawText(at, scrub.shown(words))
        if self.hasFocus():
            sc.paint_ring(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), 8 * f)
        p.end()


class LengthControl(sc._Control):
    """*Which length do you like most?*: the three tiles (a real line each, its size on the scale) and the band under
    them, named for the tile it is or *Your own*. Its value is the row's (low, high)."""

    def __init__(self, value, page, tooltip=None, name=None, parent=None):
        super().__init__(None, name, parent, focus=Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        pair = self.pair = self._clean(value)
        f = sc._f()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(round(12 * f))
        self.tiles = _Tiles([(size, label) for size, label in T.LENGTH_TILES], size_of(pair), tooltip=tooltip,
                            name=name, parent=self)
        self.lines = {}
        for size, _label in T.LENGTH_TILES:
            slot = self.tiles.slot(size).layout()
            line = _Line("settings-sample", self.tiles.slot(size))
            slot.addWidget(line)
            slot.addStretch(1)
            slot.addWidget(_MiniBand(SIZES[size], self.tiles.slot(size)))
            self.lines[size] = line
        self.tiles._light()
        self.tiles.changed.connect(self._tile)
        self.box = _box(self)
        row = QHBoxLayout(self.box)
        row.setContentsMargins(round(22 * f), round(10 * f), round(22 * f), round(10 * f))
        row.setSpacing(round(20 * f))
        self.said = _small("", self.box, "settings-row-name", "ink")
        self.said.setMinimumWidth(round(90 * f))
        self.band = _Band(pair, tooltip=T.LENGTH_BAND_TIP, name=name, parent=self.box)
        self.band.moved = self._moving
        self.band.changed.connect(self._dragged)
        row.addWidget(self.said)
        row.addWidget(self.band, 1)
        row.addWidget(_small(T.LENGTH_UNIT, self.box))
        column.addWidget(self.tiles)
        column.addWidget(self.box)
        self._say(pair)
        _later(self, page, self._read)
        page.language_set.connect(lambda _l: _later(self, page, self._read) if settings_page._alive(self) else None)

    @staticmethod
    def _clean(value):
        """(low, high) whole numbers, low ≥ 0 and at most high — else ValueError (the page shows the default, B2)."""
        try:
            pair = tuple(value)
        except TypeError:
            raise ValueError(f"Length takes (low, high): {value!r}") from None
        if len(pair) != 2 or not all(isinstance(n, int) and not isinstance(n, bool) for n in pair) \
                or not 0 <= pair[0] <= pair[1]:
            raise ValueError(f"Length takes (low, high): {value!r}")
        return pair

    def restyle(self):
        self.tiles.restyle()
        for label in self.box.findChildren(QLabel):
            label.setFont(sc._font("settings-row-name" if label is self.said else "settings-state"))
        self.band.restyle()
        super().restyle()

    def _read(self, examples):
        got = (examples or {}).get("length") or {}
        for size, line in self.lines.items():
            line.set_line(got.get(size))
            _sample_tip(self.tiles.tiles[[s for s, _l in T.LENGTH_TILES].index(size)], got.get(size))

    def _say(self, pair):
        size = size_of(pair)
        self.said.setText(dict(T.LENGTH_TILES)[size] if size else T.LENGTH_OWN)

    def value(self):
        return tuple(self.pair)

    def set_value(self, value):
        pair = self._clean(value)
        if pair == self.pair:
            return
        self.pair = pair
        self.tiles.set_value(size_of(self.pair))
        self.band.set_pair(self.pair)
        self._say(self.pair)

    def _tile(self, size):
        self.pair = SIZES[size]
        self.band.set_pair(self.pair)
        self._say(self.pair)
        self.changed.emit(self.value())

    def _moving(self, pair):                 # a drag under way: the name and the lit tile follow, nothing written
        self.tiles.set_value(size_of(pair))
        self._say(pair)

    def _dragged(self, pair):
        self.pair = tuple(pair)
        self._moving(pair)
        self.changed.emit(self.value())


def _length(row, value, settings, page):
    return LengthControl(value, page, tooltip=row.tip, name=row.label)


def _max_chars(row, value, settings, page):
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{row.id}: not a number: {value!r}")
    return _Cap(value, tooltip=row.tip, name=row.label)


class _Cap(sc._Control):
    """*Never longer than*: 80 · 150 · 300 · *Your own* (r7) — *Your own* opens a number field beside the choice,
    holding the number now; a number typed there writes. A number no choice names (set by hand, an undo, an import)
    shows as *Your own* with it. Its value: the number."""

    OWN = "own"

    def __init__(self, value, tooltip=None, name=None, parent=None):
        super().__init__(tooltip, name, parent, focus=Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._value = self._clean(value)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(round(8 * sc._f()))
        self.choice = sc.Choice([(n, str(n)) for n in MAX_CHOICES] + [(self.OWN, T.CAP_OWN, T.CAP_OWN_TIP)],
                                self._picked(), tooltip=tooltip, name=name, parent=self)
        self.field = sc.NumberField(CAP_LEAST, CAP_MOST, self._value, suffix=T.LENGTH_UNIT, tooltip=T.CAP_OWN_TIP,
                                    name=T.CAP_OWN, parent=self)
        row.addWidget(self.choice)
        row.addWidget(self.field)
        row.addStretch(1)
        self.field.setVisible(self._picked() == self.OWN)
        self.choice.changed.connect(self._chose)
        self.field.changed.connect(self._typed)

    @staticmethod
    def _clean(value):
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError(f"max_chars: not a number: {value!r}")
        return value

    def _picked(self):
        return self._value if self._value in MAX_CHOICES else self.OWN

    def _chose(self, picked):
        if picked == self.OWN:                       # the field opens on the number now: nothing written yet
            self.field.set_value(self._value)
            self.field.show()
            self.field.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        self.field.hide()
        if picked != self._value:
            self._value = picked
            self.changed.emit(picked)

    def _typed(self, n):
        if n != self._value:
            self._value = n
            self.changed.emit(n)

    def value(self):
        return self._value

    def set_value(self, value):
        value = self._clean(value)
        if value == self._value and self.choice.value() in (self._picked(), self.OWN):
            return                               # (the page's refresh after any write: nothing moved — *Your own*
            #                                      picked and nothing typed yet keeps its field open)
        self._value = value
        self.choice.set_value(self._picked())
        self.field.set_value(value)
        self.field.setVisible(self._picked() == self.OWN)

    def restyle(self):
        self.choice.restyle()
        self.field.restyle()


# --- Spoilers -------------------------------------------------------------------------------------------------------- #
def spoil_states(reach, show=None):
    """(the stones, the ring) for a tile reaching `reach` of the sample's nine (three watched, the fourth the one you're
    on). `show` (S12): the learner's own — (its episodes, the one you're on, as an index) — drawn instead, at most nine
    stones around the one you're on: the same reach past it (None: watched only; Next: one more; Any: to its end)."""
    episodes, here = show or (EPISODES, WATCHED)
    last = episodes if reach >= EPISODES else min(episodes, here + reach - WATCHED)
    start = max(0, min(here - WATCHED, episodes - EPISODES))
    return (["gem" if i < here else "dim" if i < last else "dark" for i in range(start, min(episodes, start + EPISODES))],
            here - start)


def spoil_show(page):
    """S12 (Sonic: the learner's real show, not the sample's): Current's first row in the library reader's newest view
    (`library_reader.view`, as `settings_store.follow` reads it: no read of its own) — (its episodes, Up next's index);
    None while there is none, or it has one episode, or every one is watched (the sample's nine then)."""
    reader = getattr(getattr(page, "services", None), "library", None)
    try:
        view = reader.view() if reader is not None else None
        row = view.rows[0] if view is not None and view.rows else None
        eps = tuple(getattr(row, "episodes", None) or ())
        if len(eps) < 2 or all(e.watched for e in eps):
            return None
        return len(eps), int(row.next_index)
    except Exception:                      # noqa: BLE001 — a view of another shape: the sample's stones
        return None


def _spoilers(row, value, settings, page):
    if value not in [v for v, _n, _l, _r in T.SPOIL_TILES]:
        raise ValueError(f"{row.id}: not a spoilers value: {value!r}")
    tips = catalog.S.OPTION_TIPS.get(row.id, {})        # *None*'s own hover: what ⏳ means (SPOILER-SAFE, 12-09)
    tiles = _Tiles([(v, name, line, tips.get(v)) for v, name, line, _r in T.SPOIL_TILES], value, tooltip=row.tip,
                   name=row.label)
    show = spoil_show(page)
    for v, _n, _l, reach in T.SPOIL_TILES:
        tiles.slot(v).layout().addWidget(_Stones(*spoil_states(reach, show), tiles.slot(v)))
    tiles._light()
    return tiles


def attach(page):
    """S7: the *Your sentences* chapters' own controls (`settings_page.CONTROLS`); their picture rows stay hidden."""
    settings_page.CONTROLS.update({FOCUS_ID: _practising, LINE_ID: _card_line, LENGTH_ID: _length,
                                   MAX_ID: _max_chars, SPOIL_ID: _spoilers})
    for row_id in HIDDEN:
        page.custom_row(row_id).layout().addWidget(QWidget())        # (holds nothing: its row never shows)
