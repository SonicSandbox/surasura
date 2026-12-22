"""The card picture (the Settings revamp, S8; r7's *How should your card look?*, DESIGN-LANGUAGE § 2.2).

One Anki card drawn in the card's own look (`theme.CARD`, not the window's): the learner's newest card Surasura made,
or the sample (`services/card_look`), with what each chip of *Surasura adds* puts on it — the word in its pitch's
colour (Pitch), the rubies over the sentence (Readings), the patterns' lines, the examples' pill, the ✦ seal (Marks).
A part the card's note type holds but that is empty on this card is a dashed slot (`EMPTY_SLOT_TIP`): Surasura fills
it. A part the note type can't hold is not drawn. Under the card: the *sample* tag, or ‹ n of 5 ›, and 🃏 *In Anki*.

Every painted text goes through `scrub.shown` (picture mode), whole, before it is wrapped; nothing is elided.
"""
from PyQt6.QtCore import QEvent, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QToolTip, QVBoxLayout, QWidget

from app import scrub, theme
from app.qt import settings_ch_cards_strings as CS
from app.qt import settings_controls as sc
from app.qt import style

# The card's own sizes (px at Medium, scaled with the text size; r7 `.card`)
PAD = 14                    # the card's inner edge
GAP = 10                    # between its parts
WORD_PX = 36                # the word
BODY_PX = 13.5              # the meaning
SENTENCE_PX = 13            # the sentence (r7's line fits the card in one)
SMALL_PX = 11               # labels, patterns, the hint
RUBY_PX = 7.5               # a reading over its kanji
PANEL = 8                   # a panel's radius
SLOT_H = 22                 # an empty part's dashed slot
LIFT = 0.06                 # a panel: the card's ink over its ground, this much
CHIP_PART = {"patterns": "patterns", "sentence": "examples", "furigana": "furigana", "pitch": "pitch"}


def _font(language, px, bold=False):
    f = QFont(QApplication.font())
    f.setFamilies(list(theme.font_families(language)))
    f.setPixelSize(max(1, round(px * sc._f())))
    f.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    return f


def _ink(name, alpha=None):
    c = QColor(theme.CARD[name])
    if alpha is not None:
        c.setAlphaF(alpha)
    return c


def paint_runs(p, fm, text, tones, x, y, ink):
    """`text` drawn from `x` in one line, each run of characters in its pitch's colour (`tones`: a pattern or None a
    character; None: `ink`)."""
    start = 0
    for end in range(1, len(text) + 1):
        if end < len(text) and tones[end] == tones[start]:
            continue
        p.setPen(QColor(theme.PITCH_TEXT[tones[start]]) if tones[start] else ink)
        p.drawText(QRectF(x + fm.horizontalAdvance(text[:start]), y, fm.horizontalAdvance(text[start:end]) + 1,
                          fm.height()), Qt.AlignmentFlag.AlignLeft, scrub.shown(text[start:end]))
        start = end


class CardPicture(QWidget):
    """The card itself, painted. `show_card(card, chips, language)`: the card (`card_look.place` / `sample`), the
    chips pressed in (keys of `CS.CHIPS`)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.card, self.chips, self.language = None, frozenset(), "ja"
        self.fills = True                    # False (no 順 Junban): nothing fills, so no empty slots
        self.every = False                   # *every word* under Pitch: each word of the sentence in its pitch's colour
        self._slots = []                     # the dashed slots drawn last: [QRectF], for their tip
        self._height = 0
        self.setMouseTracking(True)
        self.setAccessibleName(CS.CARD_NAME)

    def show_card(self, card, chips, language):
        self.card, self.chips, self.language = card, frozenset(chips or ()), language
        self.setAccessibleDescription(scrub.shown(card["word"]) if card else "")
        self._height = self._draw(None)
        self.updateGeometry()
        self.update()

    def shows(self, part):
        """True when `part` (a key of `CS.CHIPS`) is on the card as drawn: pressed in and the card can hold it."""
        return part in self.chips and self._state(part) is not None

    def _state(self, chip):
        """A chip's part on this card: "full", "empty" (a dashed slot) or None (not drawn)."""
        card = self.card or {}
        if chip == "marks":
            return "full" if card.get("marks") else None
        part = CHIP_PART[chip]
        full = {"patterns": bool(card.get("patterns")), "examples": bool(card.get("examples")),
                "furigana": bool(card.get("readings") or any(r for _t, r, _w in card.get("sentence") or ())),
                "pitch": bool(card.get("pitch"))}[part]
        if full:
            return "full"
        if self.fills and (card.get("sample") or part in (card.get("has") or ())):
            return "empty"
        return None

    def _width(self):
        return round(sc._px("settings-card-picture-w"))

    def sizeHint(self):
        return QSize(self._width(), self._height or self._draw(None))

    def minimumSizeHint(self):
        return self.sizeHint()

    # --- paint ------------------------------------------------------------------------------------------------- #
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        self._draw(p)
        p.end()

    def _draw(self, p):
        """The card laid out top to bottom; painted when `p` is given -> its height."""
        f, card, lang = sc._f(), self.card, self.language
        w = self._width()
        pad, gap = PAD * f, GAP * f
        inner = w - 2 * pad
        if p is not None:
            path = QPainterPath()
            r = theme.RADII["settings-card-picture"]
            path.addRoundedRect(QRectF(0, 0, w, self.height()), r, r)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_ink("ground"))
            p.drawPath(path)
            self._slots = []
        if not card:
            return round(pad * 2 + WORD_PX * f)
        y = pad
        # ① the word, in its pitch's colour while Pitch is on (atamadaka is drawn here only: large)
        word_font = _font(lang, WORD_PX, bold=True)
        fm = QFontMetricsF(word_font)
        wide = fm.horizontalAdvance(scrub.shown(card["word"]))
        if wide > inner:                     # a long word (a phrase, a sentence-card's front): shrunk to fit
            word_font.setPixelSize(max(1, int(word_font.pixelSize() * inner / wide)))
            fm = QFontMetricsF(word_font)
        pitch = card.get("pitch") if "pitch" in self.chips else None
        if p is not None:
            p.setFont(word_font)
            p.setPen(QColor(theme.PITCH[pitch]) if pitch in theme.PITCH else _ink("ink"))
            p.drawText(QRectF(pad, y, inner, fm.height()), Qt.AlignmentFlag.AlignCenter, scrub.shown(card["word"]))
        y += fm.height() + gap
        # ② the sentence, on its panel; its readings over the kanji while Readings is on
        if card.get("sentence"):
            y = self._sentence(p, card, pad, y, inner) + gap
        # ③ patterns · the ✦ seal · examples' pill
        rest = []
        for chip in ("patterns", "marks", "sentence"):
            state = self._state(chip) if chip in self.chips else None
            if state:
                rest.append((chip, state))
        for chip, state in rest:
            y = self._part(p, chip, state, pad, y, inner) + gap * 0.6
        # ④ the meaning, on its panel
        if card.get("meaning"):
            body = _font(lang, BODY_PX)
            box = self._wrapped(body, card["meaning"], inner - 2 * pad * 0.6)
            h = box + pad * 1.2
            if p is not None:
                self._panel(p, QRectF(pad, y, inner, h))
                p.setFont(body)
                p.setPen(_ink("ink"))
                p.drawText(QRectF(pad * 1.6, y + pad * 0.6, inner - pad * 1.2, box),
                           Qt.TextFlag.TextWordWrap, scrub.shown(card["meaning"]))
            y += h + gap
        # ⑤ the hint band
        if card.get("hint"):
            small = _font(lang, SMALL_PX)
            line = f"{CS.HINT_LABEL}　{card['hint']}"
            box = self._wrapped(small, line, inner - pad)
            h = box + pad * 0.8
            if p is not None:
                p.setPen(QPen(_ink("dim", 0.45), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(QRectF(pad, y, inner, h), PANEL, PANEL)
                p.setFont(small)
                p.setPen(_ink("dim"))
                p.drawText(QRectF(pad * 1.5, y + pad * 0.4, inner - pad, box), Qt.TextFlag.TextWordWrap,
                           scrub.shown(line))
            y += h + gap
        return round(y - gap + pad)

    def _wrapped(self, font, text, width):
        fm = QFontMetricsF(font)
        return fm.boundingRect(QRectF(0, 0, width, 10 ** 6), Qt.TextFlag.TextWordWrap, scrub.shown(text)).height()

    def _panel(self, p, rect):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(style.qcolor(theme.FIXED["card-panel"]))
        p.drawRoundedRect(rect, PANEL, PANEL)

    def _tones(self, card):
        """Each character of the sentence's pitch pattern (None: plain), while *every word* is chosen and the card's
        furigana holds the colours, or would: an empty field gets them only with its readings."""
        text = "".join(t for t, _r, _w in card["sentence"])
        tones = [None] * len(text)
        held = self._state("furigana") if "pitch" in self.chips and self.every else None
        if held == "full" or held == "empty" and "furigana" in self.chips:
            for start, end, kind in card.get("pitches") or ():
                tones[start:end] = [card.get("pitch") if kind == "kifuku" else kind] * (end - start)
        return tones

    def _sentence(self, p, card, x, y, inner):
        """The sentence's parts, wrapped by part (a part is never split), rubies above while Readings is on; each word
        in its pitch's colour while *every word* is chosen (`_tones`: the lines break where they did)."""
        f, lang = sc._f(), self.language
        body, ruby = _font(lang, SENTENCE_PX), _font(lang, RUBY_PX)
        fm, rm = QFontMetricsF(body), QFontMetricsF(ruby)
        readings = "furigana" in self.chips
        line_h = fm.height() + (rm.height() if readings else 0)
        pad = PAD * f * 0.6
        room = inner - 2 * pad
        pieces, tones, at = [], self._tones(card), 0
        for text, reading, is_word in card["sentence"]:
            shown, tone = scrub.shown(text), tones[at:at + len(text)]
            at += len(text)
            if shown != text:                                             # (picture mode: another text, no colours)
                tone = [None] * len(shown)
            if not reading and fm.horizontalAdvance(shown) > room:      # a long piece with no reading (a Chinese
                pieces += [(c, "", is_word, [k]) for c, k in zip(shown, tone)]    # line, a sentence without furigana):
            else:                                                         # by its characters, so it wraps
                pieces.append((shown, reading, is_word, tone))
        lines, cur, cur_w = [], [], 0.0
        for shown, reading, is_word, tone in pieces:
            pw = fm.horizontalAdvance(shown)
            if cur and cur_w + pw > room:
                lines.append((cur, cur_w))
                cur, cur_w = [], 0.0
            cur.append((shown, scrub.shown(reading) if readings else "", is_word, pw, tone))
            cur_w += pw
        if cur:
            lines.append((cur, cur_w))
        h = len(lines) * line_h + 2 * pad
        if p is not None:
            self._panel(p, QRectF(x, y, inner, h))
            word_ink = card.get("pitch") if "pitch" in self.chips else None
            word_ink = QColor(theme.PITCH_TEXT[word_ink]) if word_ink in theme.PITCH_TEXT else sc._c("accent")
            ly = y + pad
            for parts, lw in lines:
                lx = x + (inner - lw) / 2
                for shown, reading, is_word, pw, tone in parts:
                    base = ly + (rm.height() if readings else 0)
                    if reading:
                        p.setFont(ruby)
                        p.setPen(_ink("dim"))
                        p.drawText(QRectF(lx - pw, ly, pw * 3, rm.height()), Qt.AlignmentFlag.AlignCenter,
                                   scrub.shown(reading))
                    p.setFont(body)
                    if is_word or len(set(tone)) < 2:
                        kind = tone[0] if tone else None
                        p.setPen(word_ink if is_word else QColor(theme.PITCH_TEXT[kind]) if kind else _ink("ink"))
                        p.drawText(QRectF(lx, base, pw + 1, fm.height()), Qt.AlignmentFlag.AlignLeft,
                                   scrub.shown(shown))
                    else:                               # a part holding several words: each run in its own colour
                        paint_runs(p, fm, shown, tone, lx, base, _ink("ink"))
                    lx += pw
                ly += line_h
        return y + h

    def _part(self, p, chip, state, x, y, inner):
        """One chip's part: its lines (patterns), the ✦ seal (marks), the examples' pill; a dashed slot when empty."""
        f, lang, card = sc._f(), self.language, self.card
        small = _font(lang, SMALL_PX)
        fm = QFontMetricsF(small)
        if state == "empty":
            rect = QRectF(x, y, inner, SLOT_H * f)
            if p is not None:
                pen = QPen(_ink("dim", 0.6), 1, Qt.PenStyle.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(rect, PANEL / 2, PANEL / 2)
                glyph, name, _tip = CS.CHIPS[chip]
                p.setFont(small)
                p.setPen(_ink("dim"))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, scrub.shown(f"{glyph} {name}"))
                self._slots.append(rect)
            return y + rect.height()
        if chip == "patterns":
            lines = [CS.PATTERNS_LABEL.get(lang, CS.PATTERNS_LABEL["ja"])] + list(card["patterns"])
            if p is not None:
                p.setFont(small)
                for i, line in enumerate(lines):
                    p.setPen(_ink("dim") if i == 0 else _ink("ink"))
                    p.drawText(QRectF(x, y + i * fm.height(), inner, fm.height()), Qt.AlignmentFlag.AlignLeft,
                               scrub.shown(line))
            return y + len(lines) * fm.height()
        if chip == "marks":
            side = fm.height() * 1.4
            if p is not None:
                rect = QRectF(x + inner - side, y, side, side)
                p.setPen(QPen(sc._c("accent"), 1))
                p.setBrush(style.qcolor(theme.FIXED["card-slot"]))
                p.drawRoundedRect(rect, 5, 5)
                p.setFont(small)
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, scrub.shown(CS.CHIPS["marks"][0]))
            return y + side
        # examples: the pill, then the first one
        pill = CS.EXAMPLES_PILL.get(lang, CS.EXAMPLES_PILL["ja"])
        pw = fm.horizontalAdvance(scrub.shown(pill)) + 14 * f
        line = card["examples"][0]
        box = self._wrapped(small, line, inner - pw - 8 * f)
        if p is not None:
            p.setFont(small)
            p.setPen(QPen(_ink("dim", 0.6), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(x, y, pw, fm.height() + 4), 8, 8)
            p.setPen(_ink("dim"))
            p.drawText(QRectF(x, y, pw, fm.height() + 4), Qt.AlignmentFlag.AlignCenter, scrub.shown(pill))
            p.setPen(_ink("ink"))
            p.drawText(QRectF(x + pw + 8 * f, y + 2, inner - pw - 8 * f, box), Qt.TextFlag.TextWordWrap,
                       scrub.shown(line))
        return y + max(box, fm.height() + 4)

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:
            at = e.pos().toPointF()     # (a QHelpEvent has pos() / globalPos(): position() is a pointer event's)
            if any(r.contains(at) for r in self._slots):
                QToolTip.showText(e.globalPos(), CS.EMPTY_SLOT_TIP, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.FontChange:     # the text size: measured again
            self._height = self._draw(None)
            self.updateGeometry()
        super().changeEvent(event)


class CardLook(QWidget):
    """The picture and its footer: the *sample* tag, or ‹ n of N › over the cards read; 🃏 *In Anki* (not for the
    sample). `browse(card)` is asked on the press (the chapter runs it on a worker); `stepped(i)` after ‹ ›."""

    stepped = pyqtSignal(int)
    browse = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cards, self.at, self.chips, self.language = [], 0, frozenset(), "ja"
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(round(10 * sc._f()))
        self.picture = CardPicture(self)
        box.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignLeft)
        foot = QHBoxLayout()
        foot.setContentsMargins(0, 0, 0, 0)
        self.tag = QLabel(CS.SAMPLE, self)
        self.tag.setObjectName("settingshint")
        self.tag.setToolTip(CS.SAMPLE_TIP)
        self.back = self._button(CS.PREVIOUS, CS.PREVIOUS_TIP, lambda: self._step(-1))
        self.count = QLabel("", self)
        self.count.setObjectName("settingshelp")
        self.on = self._button(CS.NEXT, CS.NEXT_TIP, lambda: self._step(1))
        self.anki = self._button(CS.IN_ANKI, CS.IN_ANKI_TIP, lambda: self.browse.emit(self.card()))
        self.anki.setObjectName("")
        for w in (self.tag, self.back, self.count, self.on):
            foot.addWidget(w)
        foot.addStretch(1)
        foot.addWidget(self.anki)
        box.addLayout(foot)
        self.foot = foot

    def _button(self, text, tip, then):
        b = QPushButton(text, self)
        b.setObjectName("windowlink")
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setAutoDefault(False)
        b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        b.clicked.connect(lambda _c=False: then())
        return b

    def card(self):
        return self.cards[self.at] if self.cards else None

    def show_cards(self, cards, chips=None, language=None):
        """`cards`: his (newest first) or [the sample]; the first shown."""
        cards = list(cards or ())
        if cards != self.cards:                 # (the same cards, their colours made: the one on screen stays)
            same = [c.get("note_id") for c in cards] == [c.get("note_id") for c in self.cards]
            self.cards, self.at = cards, self.at if same else 0
        if language is not None:
            self.language = language
        if chips is not None:
            self.chips = frozenset(chips)
        self._show()

    def set_chips(self, chips):
        self.chips = frozenset(chips or ())
        self._show()

    def _step(self, by):
        at = max(0, min(len(self.cards) - 1, self.at + by))
        if at != self.at:
            self.at = at
            self._show()
            self.stepped.emit(at)

    def _show(self):
        card = self.card()
        sample = bool(card and card.get("sample"))
        self.picture.show_card(card, self.chips, self.language)
        many = not sample and len(self.cards) > 1
        self.tag.setVisible(sample)
        for w in (self.back, self.count, self.on):
            w.setVisible(many)
        if many:
            self.count.setText(CS.STEP.format(n=self.at + 1, of=len(self.cards)))
            self.back.setEnabled(self.at > 0)
            self.on.setEnabled(self.at < len(self.cards) - 1)
        self.anki.setVisible(bool(card) and not sample and card.get("note_id") is not None)
