"""The setup wizard (W3.5 part 3; the signed draft `wizard-draft/WIZARD-DRAFT.md` + its pictures, WZ-1…WZ-7, RS-7;
the window's spec 05 §5.8; the contract `w35wiz/contract.md`).

Six pages inside the window — *Your language · What you know · Your shows · Card order · Cards made for you · Your list* —
each a picture that says what you get, a title that says the benefit, at most one short line, and its choices with the
recommended one already chosen, so most people just press *Next* (Enter). The frame: the header (the mark, *Surasura*,
*Finish later*), the step list on the left (words only; the iris vein beside where you are, ✓ on the steps passed), the
footer (*Back* · *Skip* · *Next*; page 1 has neither *Back* nor *Skip*; page 6's *Next* reads **Generate**).

**It decides nothing:** every rule is `app/services/setup_wizard.py`'s (the writes, the preselects, the Anki look, the
first sync, the library's rows, the level's numbers, Generate) and `app/services/anki_miner_setup.py`'s (Anki Miner's
state and its install route). This module paints their answers and asks them on workers (`bridge.run_in_worker`); the
GUI thread never waits.

- **Saving:** each page saves its own keys on *Next* (`setup_wizard.save`, one `set` call), nothing earlier; *Skip*
  writes nothing; *Back* keeps the choices (the pages keep their state). Page 2's *From Anki* starts the first
  known-words sync (an `anki-sync` job, the user's own act): its result goes to the window's bar and the wizard's
  footer, and never holds the page. Page 5 writes only when Anki Miner is ready (otherwise *Next* goes on as *Skip*
  does). Page 6's **Generate** saves the level, writes `onboarding_completed` (`finish`), asks the window's Generate and
  closes onto Current when that run ends; its *Skip* finishes without Generate. *Finish later* writes nothing more.
- **Keys:** Tab between groups; ← → within a choice channel (one Tab stop each) and on the level; Space toggles a switch;
  Enter is *Next* / **Generate** (on a page that can't go on — Anki not open on *Card order* — Enter is *Skip*), by the
  wizard's own key handling: no button is a default one, and Enter on another button (*Skip*, *Back*, *Finish later*,
  *Check again*…) does nothing — those act on Space or a click, as themselves. **One action per press:** a held key's
  repeats are no presses, and *Next* / *Skip* take a press only once the page shown was painted and a double click's
  time has gone since it came up (`settled`), so a double click or a quick second Enter never saves a page unseen —
  page 4's consent among them. **Esc
  does nothing here** (WZ-6): the wizard registers no overlay, so the shell's `EscapeRouter` hands Esc on and the main
  window is never closed; the mouse's Back button is the router's too.
- **Looks:** every colour from `app/theme.py` through `style` (no literal); the pictures are painted. Each painted part
  repaints only when what it shows changed (S19). A page change is instant: `app/qt/motion.py` offers no light-up for
  a page (the tab switch has none to borrow), so nothing fades; a switch's gem slides on the one clock (reduced motion:
  it jumps).
"""
import math
import os
import re
import threading
import time
from functools import lru_cache

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetricsF, QLinearGradient, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
                             QLabel, QLayout,
                             QPlainTextEdit, QBoxLayout, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from app import ankiconnect_addon, path_utils, scrub, settings_manager, theme
from app.qt import addon_steps, applog, bridge, confirm, motion, settings_strings, strings, style, windows
from app.qt import press as qpress
from app.qt import wizard_strings as S
from app.services import press as press_service
from app.services import tools_found

PAGES = ("language", "known", "shows", "order", "cards", "level")      # the contract's ids, in order
ORDER = PAGES[:5] + ("watching",) + PAGES[5:]     # ONB-3: the steps as shown (*Watching now* before the sort)
BUSY = ("queued", "running", "cancelling")      # a Generate under way (`generate.QUEUED` / `RUNNING` / `CANCELLING`)
ROWS_SHOWN = 6                                  # page 3's rows; the rest are "and N more"
YOUTUBE_DOOR = "youtube-downloader"             # alpha 8: page 3's *YouTube…* shows while the downloader's door does
COUNT_AGAIN_MS = 3000                           # page 6 asks for its numbers again while it says *Counting…* —
COMING_IN = ("extract", "youtube")     # jobs that bring a title in: while one runs the library isn't empty for good
COUNT_MOST_MS = 30000                           # each time twice as long after, up to this (and when the indexer ran)
INDEX_FRESH_S = 10                              # page 6's *Reading N files…*: an indexer log older than this is no run's
ASK_WAIT_S = 600                               # the install's question waits this long for an answer, then is No
SAVED_WAIT = 10                                 # s: D1's check after sorting waits at most this long for its places
GLYPH_GEM = {"ja": "sapphire", "zh": "ruby"}    # page 1's wash under each glyph
# The wizard's type sizes, as multiples of the theme's roles (theme.TYPE has no wizard roles yet: the notes carry the
# theme.py patch that names them). The title is `first-run-heading` × 1.3; the glyphs and the big numbers are larger.
TITLE_SCALE, SENTENCE_SCALE, GLYPH_SCALE, NUMBER_SCALE = 1.3, 1.45, 3.5, 2.0


def services_api():
    """The wizard's Qt-free rules (worker S's module; imported when the wizard opens)."""
    from app.services import setup_wizard
    return setup_wizard


def miner_api():
    """Anki Miner's look and install route (worker M's module)."""
    from app.services import anki_miner_setup
    return anki_miner_setup


def thaw(value):
    from app.services import settings as settings_service
    return settings_service.thaw(value)


# --- the look's small helpers ------------------------------------------------------------------------------------------ #
def _f():
    return theme.text_factor(style.current()[1])


def _px(n):
    return round(n * _f())


def _c(name):
    return style.qcolor(style.colours()[name])


def _font(role, weight=None, scale=1.0, families=None):
    """A type role (× the text size × `scale`) as a QFont, in `families` (default: the application's)."""
    f = QFont(QApplication.font())
    if families:
        f.setFamilies(list(families))
    px, drawn = theme.font(role, style.current()[1])
    f.setPointSizeF(px * scale * style.PT_PER_PX)
    f.setWeight(QFont.Weight(weight or drawn))
    return f


def _iris(x0, x1, y=0.0):
    g = QLinearGradient(QPointF(x0, y), QPointF(x1, y))
    for pos, colour in theme.IRIS.get(style.current()[0], theme.IRIS[theme.DEFAULT_THEME]):
        g.setColorAt(pos, style.qcolor(colour))
    return g


def _ring(p, rect, radius=6):
    """The 2 px accent focus ring (the GUI rule), inside `rect`."""
    p.setPen(QPen(_c("accent"), 2.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(rect).adjusted(1, 1, -1, -1), radius, radius)


def _gem(rect, kind="sapphire"):
    """A gem's fill: its light at the top left, its base at the edge (the redesign's gems, flat)."""
    base, light, _edge = theme.GEM[kind]
    g = QRadialGradient(QPointF(rect.left() + rect.width() * 0.38, rect.top() + rect.height() * 0.32),
                        rect.width() * 0.7)
    g.setColorAt(0.0, style.qcolor(light))
    g.setColorAt(1.0, style.qcolor(base))
    return g


@lru_cache(maxsize=None)
def sheet(text_size):
    """The wizard's own rules over the application's stylesheet (scoped to `#wizard`; every colour a theme token).
    🧭 They belong in `style.stylesheet()` (a later patch: style.py is another agent's file now)."""
    c = {k: style.qss_colour(v) for k, v in theme.colours().items()}
    on_accent = style.qss_colour(theme.FIXED["on-accent"])
    f = theme.text_factor(text_size)

    def font(role, weight=None, scale=1.0):
        size, drawn = theme.font(role, text_size)
        return f"font-size: {round(size * scale * style.PT_PER_PX, 3)}pt; font-weight: {weight or drawn};"
    hint = QFontMetricsF(_font("key-hint")).horizontalAdvance(S.KEY_ENTER)
    room = style.press_room(text_size)                    # round 8 row 45: a pressed link's arc
    return f"""
QWidget#wizard {{ background: {c['bg']}; }}
QWidget#wizhead, QWidget#wizfoot {{ background: {c['frame']}; }}
QScrollArea#wizscroll {{ background: transparent; border: 0; }}
QLabel#wiztitle {{ color: {c['ink']}; {font('first-run-heading', 600, TITLE_SCALE)} }}
QLabel#wizline {{ color: {c['ink-dim']}; {font('hero-sub')} }}
QLabel#wizhint {{ color: {c['ink-dim']}; {font('footer')} }}
QLabel#wizlabel {{ color: {c['ink']}; {font('body', 400)} }}
QLabel#wizgroup {{ color: {c['ink']}; {font('body', 600)} }}
QLabel#wizsub {{ color: {c['ink-dim']}; {font('row-sub')} }}
QLabel#wizpath {{ color: {c['ink']}; {font('row-sub')} }}
QLabel#wizrec {{ color: {c['accent']}; {font('eyebrow')} letter-spacing: 1px; }}
QLabel#wizsay {{ color: {c['ink-dim']}; {font('footer')} }}
QLabel#wizclosed {{ color: {c['warn']}; {font('body', 600)} }}
QLabel#wizrowname {{ color: {c['ink']}; {font('row-title')} }}
QLabel#wizrowline {{ color: {c['ink-dim']}; {font('row-sub')} }}
QLabel#wizbig {{ color: {c['ink']}; {font('first-run-heading', 600, NUMBER_SCALE)} }}
QLabel#wizbig[tone="ok"] {{ color: {c['ok']}; }}
QLabel#wizbig[tone="warn"] {{ color: {c['warn']}; }}
QLabel#wizbigsub {{ color: {c['ink-dim']}; {font('body', 400)} }}
QLabel#wizkey {{ color: {on_accent}; {font('key-hint', 400)} background: transparent; }}
QPushButton#wizlater, QPushButton#wizquiet, QPushButton#wizlink {{ background: transparent; border: 0;
  color: {c['ink-dim']}; padding: 0 {round(10 * f)}px; {font('button', 400)} }}
QPushButton#wizquiet {{ color: {c['ink']}; }}
QPushButton#wizlink {{ text-decoration: underline; padding: 0; }}
QPushButton#wizlater:hover, QPushButton#wizquiet:hover, QPushButton#wizlink:hover {{ color: {c['ink']}; }}
QPushButton#wizlater:focus, QPushButton#wizquiet:focus, QPushButton#wizlink:focus {{ border: 2px solid {c['accent']};
  border-radius: 6px; padding: 0 {round(10 * f) - 2}px; }}
QPushButton#wizquiet:disabled, QPushButton#wizlater:disabled {{ color: {c['ink-faint']}; }}
QPushButton#wiznext {{ min-width: {round(92 * f)}px; min-height: {round(36 * f)}px;
  padding: 0 {round(13 * f + hint + 8)}px 0 {round(13 * f + hint * 0.4)}px; {font('button', 700)} }}
QPushButton#wizstar {{ background: transparent; border: 0; color: {c['ink']}; padding: 0; {font('body', 600)} }}
QPushButton#wizstar:focus {{ border: 2px solid {c['accent']}; border-radius: 6px; }}
QPushButton#wizlink[presses="end"], QPushButton#wizstar[presses="end"] {{ padding: 0 {2 * room}px 0 0; }}
QPushButton#wizlink[presses="end"]:focus, QPushButton#wizstar[presses="end"]:focus {{
  padding: 0 {2 * room - 2}px 0 0; }}
"""


# --- the frame's parts -------------------------------------------------------------------------------------------------- #
class StepList(QWidget):
    """The steps, words only: the number (✓ once passed), the name; the iris vein beside the step you're on.
    `ids` / `names`: another guide's own steps (VOICE-SETUP: the AI voice's four), setup's by default."""

    def __init__(self, parent=None, ids=None, names=None):
        super().__init__(parent)
        self.setAccessibleName(S.STEPS_NAME)
        self.current, self.passed = 0, frozenset()
        self.names = names or S.STEPS
        self.ids = tuple(ids or ORDER)      # the steps shown (ONB-1: + *Your start* while the first cards wait)
        self.warned = frozenset()           # ONB-2: steps with a decision waiting (a folder couldn't be read): amber
        self.paints = 0

    def set_state(self, current, passed, ids=None, warned=None):
        passed, ids = frozenset(passed), tuple(ids or self.ids)
        warned = self.warned if warned is None else frozenset(warned)
        if (current, passed, ids, warned) == (self.current, self.passed, self.ids, self.warned):
            return
        grew = ids != self.ids
        self.current, self.passed, self.ids, self.warned = current, passed, ids, warned
        here = self.names[ids[current]]
        self.setAccessibleDescription(S.STEP_HERE_NAME.format(name=here) + "".join(
            S.STEP_WARN_NAME.format(name=self.names[pid]) for pid in ids if pid in warned))
        if grew:
            self.updateGeometry()
        self.update()

    def row_h(self):
        return _px(39)

    def sizeHint(self):
        return QSize(int(round(theme.size("wizard-steps", style.current()[1]))), self.row_h() * len(self.ids) + _px(40))

    def paintEvent(self, _event):
        self.paints += 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        h, top = self.row_h(), _px(36)
        small, name_font, here_font = _font("mini", 400), _font("body", 400), _font("body", 700)
        for i, pid in enumerate(self.ids):
            y = top + i * h
            here, done = i == self.current, i in self.passed and i != self.current
            if here:
                vein = QLinearGradient(QPointF(0, y + h * 0.18), QPointF(0, y + h * 0.82))
                for pos, colour in theme.IRIS.get(style.current()[0], theme.IRIS[theme.DEFAULT_THEME]):
                    vein.setColorAt(pos, style.qcolor(colour))
                p.fillRect(QRectF(_px(20), y + h * 0.18, 2, h * 0.64), vein)
            p.setFont(small)
            p.setPen(_c("ink") if here else _c("ink-dim"))
            mark = "✓" if done else str(i + 1)
            p.drawText(QRectF(_px(30), y, _px(16), h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, mark)
            p.setFont(here_font if here else name_font)
            p.setPen(_c("ink") if here else _c("ink-dim"))
            p.drawText(QRectF(_px(60), y, self.width() - _px(64), h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.names[pid])
            if pid in self.warned:                        # ONB-2: amber = a decision (Qt guide §3), Back shows why
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_c("warn"))
                p.drawEllipse(QPointF(_px(60) + QFontMetricsF(p.font()).horizontalAdvance(self.names[pid]) + _px(9),
                                      y + h / 2), _px(3.5), _px(3.5))
        p.end()


class Hairline(QWidget):
    """The header's lower edge: the frame's edge at rest; while the list is made, the iris grows along it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(2)
        self.value = None

    def set_value(self, value):
        value = None if value is None else max(0.0, min(1.0, float(value)))
        if value != self.value:
            self.value = value
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), _c("frame-edge"))
        if self.value is not None:
            w = self.width() * self.value
            p.fillRect(QRectF(0, 0, w, self.height()), _iris(0, max(1.0, self.width())))
        p.end()


class NextButton(QPushButton):
    """*Next* (or **Generate**) with its key, *Enter*, inside it (the draft's)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("wiznext")
        self.setProperty("kind", "primary")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAutoDefault(False)                        # Enter is the wizard's own (`SetupWizard.keyPressEvent`)
        self.setDefault(False)
        self.key = QLabel(S.KEY_ENTER, self)
        self.key.setObjectName("wizkey")
        self.key.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def mouseDoubleClickEvent(self, event):
        event.accept()                                    # a double click's second press is no press (AD-3)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.key.adjustSize()
        self.key.move(self.width() - self.key.width() - _px(14), (self.height() - self.key.height()) // 2)


# --- choices ------------------------------------------------------------------------------------------------------------- #
class Choice(QAbstractButton):
    """One option of a choice channel (the vein under the chosen one). A channel is one Tab stop — the chosen option —
    and ← → move the choice within it."""

    def __init__(self, key, title, tip, parent=None, line="", recommended=False, dot=None, small=False):
        super().__init__(parent)
        self.key, self.title, self.line, self.recommended, self.dot, self.small = (key, title, line, recommended,
                                                                                    dot, small)
        self.setCheckable(True)
        self.setAutoExclusive(False)
        self.setText(title)
        self.setToolTip(tip)
        self.setAccessibleName(title)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.channel = None
        self._keyed = False
        self.paints = 0

    def set_parts(self, line=None, recommended=None, dot=False):
        """The sub line, the *Recommended* mark and the dot ("ok" · "off" · None) — repainted only when they changed."""
        new = (self.line if line is None else line, self.recommended if recommended is None else recommended,
               self.dot if dot is False else dot)
        if new != (self.line, self.recommended, self.dot):
            self.line, self.recommended, self.dot = new
            self.updateGeometry()                         # its words' width moved (`minimumSizeHint`)
            if self.channel is not None:
                self.channel.updateGeometry()
                self.channel.fit()
            self.update()

    def sizeHint(self):
        return QSize(_px(150), _px(42 if self.small else 76))

    def minimumSizeHint(self):
        return QSize(self.needed_width(), self.sizeHint().height())     # never narrower than its words

    def needed_width(self):
        """The width its words are drawn in (`paintEvent`): the dot, the title and *Recommended*; the line."""
        pad = _px(16 if not self.small else 12)
        title = QFontMetricsF(_font("body", 600)).horizontalAdvance(self.title)
        if self.dot:
            title += _px(10) + _px(10)
        if self.recommended:
            rec = _font("eyebrow")
            rec.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 110)
            title += _px(12) + QFontMetricsF(rec).horizontalAdvance(S.RECOMMENDED)
        line = QFontMetricsF(_font("row-sub")).horizontalAdvance(self.line) if self.line and not self.small else 0
        return math.ceil(2 * pad + max(title, line)) + 1

    def focusInEvent(self, event):
        self._keyed = event.reason() != Qt.FocusReason.MouseFocusReason
        super().focusInEvent(event)

    def keyPressEvent(self, event):
        if self.channel is not None and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.channel.step(self, -1 if event.key() == Qt.Key.Key_Left else 1)
            return
        super().keyPressEvent(event)

    def _paint_ground(self, p):
        p.fillRect(self.rect(), _c("row-hover") if self.underMouse() and not self.isChecked() else _c("surface"))

    def _paint_vein(self, p, y, x0, x1):
        p.fillRect(QRectF(x0, y, x1 - x0, 2), _iris(x0, x1))

    def paintEvent(self, _event):
        self.paints += 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        self._paint_ground(p)
        pad = _px(16 if not self.small else 12)
        chosen = self.isChecked()
        title_font = _font("body", 600)
        fm = QFontMetricsF(title_font)
        if self.small:
            x = (self.width() - fm.horizontalAdvance(self.title)) / 2
            base = (self.height() + fm.ascent() - fm.descent()) / 2
        else:
            x = pad
            base = pad + fm.ascent() + _px(4)
        if self.dot:
            d = _px(10)
            dot = QRectF(x, base - fm.ascent() / 2 - d / 2 - _px(1), d, d)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_gem(dot, "emerald") if self.dot == "ok"
                       else style.qcolor(theme.mix(theme.GEM["emerald"][0], 35, style.colours()["cut"])))
            p.drawEllipse(dot)
            x += d + _px(10)
        p.setFont(title_font)
        p.setPen(_c("ink") if chosen or not self.small else _c("ink-dim"))
        title = scrub.shown(self.title)                     # (scrubbed while Report a problem takes a picture)
        p.drawText(QPointF(x, base), title)
        end = x + fm.horizontalAdvance(title)
        if self.recommended:
            rec = _font("eyebrow")
            rec.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 110)
            p.setFont(rec)
            p.setPen(_c("accent"))
            p.drawText(QPointF(end + _px(12), base - _px(1)), S.RECOMMENDED)
        if self.line and not self.small:
            p.setFont(_font("row-sub"))
            p.setPen(_c("ink-dim"))
            p.drawText(QPointF(pad, base + _px(22)), scrub.shown(self.line))     # (Anki's status: may name a profile)
        if chosen:
            if self.small:
                self._paint_vein(p, self.height() - _px(8), x - _px(2), end + _px(2))
            else:
                self._paint_vein(p, self.height() - _px(8), pad - _px(4), self.width() - pad)
        if self.hasFocus() and self._keyed:
            _ring(p, self.rect())
        p.end()


class GlyphChoice(Choice):
    """Page 1's two big glyphs, 日本語 and 中文, each over a faint wash of its gem, its English name under it."""

    def __init__(self, key, parent=None):
        super().__init__(key, S.LANGUAGE_WORDS[key], S.LANGUAGE_TIPS[key], parent)
        self.glyph = S.LANGUAGE_GLYPHS[key]
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(_px(430), _px(250))

    def needed_width(self):
        glyph = QFontMetricsF(_font("first-run-heading", 700, GLYPH_SCALE, theme.font_families(self.key)))
        name = QFontMetricsF(_font("body", 400))
        return math.ceil(2 * _px(30) + max(glyph.horizontalAdvance(self.glyph), name.horizontalAdvance(self.title))) + 1

    def paintEvent(self, _event):
        self.paints += 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        r = QRectF(self.rect())
        p.fillRect(r, _c("surface"))
        wash = QRadialGradient(QPointF(r.width() * 0.55, 0), r.width() * 0.62)
        light = theme.GEM[GLYPH_GEM[self.key]][0]
        wash.setColorAt(0.0, style.qcolor(theme.mix(light, 55, "transparent")))
        wash.setColorAt(1.0, style.qcolor(theme.mix(light, 0, "transparent")))
        p.fillRect(r, wash)
        chosen = self.isChecked()
        pad = _px(30)
        glyph = _font("first-run-heading", 700, GLYPH_SCALE, theme.font_families(self.key))
        fm = QFontMetricsF(glyph)
        p.setFont(glyph)
        p.setPen(_c("ink") if chosen else style.qcolor(theme.mix(style.colours()["ink"], 80, style.colours()["cut"])))
        word_y = r.height() - _px(30)
        p.drawText(QPointF(pad, word_y - _px(26) - fm.descent()), self.glyph)
        p.setFont(_font("body", 400))
        p.setPen(_c("ink"))
        p.drawText(QPointF(pad, word_y), self.title)
        if chosen:
            self._paint_vein(p, r.height() - _px(15), pad, r.width() - pad)
        if self.hasFocus() and self._keyed:
            _ring(p, self.rect())
        p.end()


class Channel(QWidget):
    """A pick between options side by side (no walls between them but the ground's hairline): one chosen, one Tab
    stop, ← → within."""
    changed = pyqtSignal(str)

    def __init__(self, name, parent=None, gap=1):
        super().__init__(parent)
        self.setAccessibleName(name)
        self.choices = []
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(gap)

    def _needed(self):
        """The width its choices' words take side by side (each at least its own: `Choice.minimumSizeHint`)."""
        return sum(ch.needed_width() for ch in self.choices) + self.row.spacing() * max(0, len(self.choices) - 1)

    def minimumSizeHint(self):
        # as narrow as one choice: narrower than all side by side, they stack (`resizeEvent`)
        least = self.row.minimumSize()
        return QSize(max((ch.needed_width() for ch in self.choices), default=0), least.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self):
        way = (QBoxLayout.Direction.LeftToRight if self.width() >= self._needed()
               else QBoxLayout.Direction.TopToBottom)
        if self.row.direction() != way:                   # the words never cut: one above another when narrow
            self.row.setDirection(way)
            self.updateGeometry()

    def add(self, choice):
        choice.channel = self
        choice.clicked.connect(lambda _c=False, ch=choice: self.choose(ch.key, user=True))
        self.choices.append(choice)
        self.row.addWidget(choice, 1)
        return choice

    def value(self):
        return next((ch.key for ch in self.choices if ch.isChecked()), None)

    def choice(self, key):
        return next((ch for ch in self.choices if ch.key == key), None)

    def choose(self, key, user=False):
        """Check `key` alone (signals blocked: a restored choice is not a click); `changed` only for the user's."""
        for ch in self.choices:
            on = ch.key == key
            if ch.isChecked() != on:
                ch.blockSignals(True)
                ch.setChecked(on)
                ch.blockSignals(False)
                ch.update()
            policy = Qt.FocusPolicy.TabFocus if on else Qt.FocusPolicy.NoFocus
            if ch.focusPolicy() != policy:
                ch.setFocusPolicy(policy)
        if user:
            self.changed.emit(key)

    def step(self, current, delta):
        shown = [ch for ch in self.choices if not ch.isHidden()]
        if current not in shown:
            return
        i = max(0, min(len(shown) - 1, shown.index(current) + delta))
        target = shown[i]
        if target is not current:
            self.choose(target.key, user=True)
            target.setFocus(Qt.FocusReason.TabFocusReason)

    def focus(self):
        chosen = next((ch for ch in self.choices if ch.isChecked()), None)
        if chosen is not None:
            chosen.setFocus(Qt.FocusReason.TabFocusReason)


class Switch(QAbstractButton):
    """A switch: its gem slides and lands on the one clock (reduced motion: it jumps). Space toggles it."""

    def __init__(self, name, tip, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setAccessibleName(name)
        self.setToolTip(S.SWITCH_TIP.format(name=name, tip=tip))      # no words: it names itself first (the wiring)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(theme.size("switch-w") + 10, theme.size("switch-h") + 4)
        self._pos = 0.0
        self._keyed = False
        self.toggled.connect(self._slide)

    def set_quiet(self, on):
        """Set without a click and without the slide (a loaded choice)."""
        self.blockSignals(True)
        self.setChecked(bool(on))
        self.blockSignals(False)
        self._at(1.0 if on else 0.0)

    def _at(self, pos):
        self._pos = pos
        self.update()

    def _slide(self, on):
        start, end = self._pos, 1.0 if on else 0.0
        motion.clock().animate(motion.duration("switch-knob"), lambda t: self._at(start + (end - start) * t),
                               kind="move", owner=self, on_end=lambda: self._at(end))

    def focusInEvent(self, event):
        self._keyed = event.reason() != Qt.FocusReason.MouseFocusReason
        super().focusInEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(_c("line-hi"), 1.0))
        p.setBrush(_c("accent-wash") if self.isChecked() else _c("cut"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 2
        knob = QRectF(r.left() + 1 + self._pos * (r.width() - d - 2), r.top() + 1, d, d)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_gem(knob) if self.isChecked() else _c("ink-faint"))
        p.drawEllipse(knob)
        if self.hasFocus() and self._keyed:
            _ring(p, self.rect(), self.height() / 2)
        p.end()


class SwitchRow(QWidget):
    """A switch with its name, *Recommended* when it is, and its one line; a picture before it when given."""

    def __init__(self, name, line, tip, parent=None, recommended=False, picture=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, _px(6), 0, _px(6))
        row.setSpacing(_px(14))
        if picture is not None:
            row.addWidget(picture)
        words = QVBoxLayout()
        words.setSpacing(_px(2))
        head = QHBoxLayout()
        head.setSpacing(_px(10))
        self.name = _label("wizlabel", name, self, wrap=True)
        head.addWidget(self.name, 1)
        self.rec = _label("wizrec", S.RECOMMENDED, self)
        self.rec.setVisible(recommended)
        head.addWidget(self.rec)
        words.addLayout(head)
        self.line = _label("wizsub", line, self, wrap=True)
        self.line.setVisible(bool(line))
        words.addWidget(self.line)
        row.addLayout(words, 1)
        self.switch = Switch(name, tip, self)
        row.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)


def _label(name, text="", parent=None, wrap=False):
    lab = QLabel(text, parent)
    lab.setObjectName(name)
    lab.setTextFormat(Qt.TextFormat.PlainText)
    lab.setWordWrap(wrap)
    return lab


def _button(text, tip, slot, parent=None, name=None, kind=None):
    b = QPushButton(text, parent)
    b.setToolTip(tip)
    b.setAccessibleName(text)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)                               # never Enter's: a button acts on Space or a click (AD-1)
    b.setDefault(False)
    if name:
        b.setObjectName(name)
    if kind:
        b.setProperty("kind", kind)
    b.clicked.connect(lambda _c=False: slot())
    return b


class _PageScroll(QScrollArea):
    """Scrolls up and down only, so it asks for its page's least width (never a page cut at the right)."""

    def minimumSizeHint(self):
        page = self.widget()
        least = super().minimumSizeHint()
        if page is None:
            return least
        return QSize(page.minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width(), least.height())

    def eventFilter(self, obj, event):
        # (QScrollArea watches its page) the page's layout changed — decks or rows came in: its least width is asked
        # again, never left cut at the right until another page shows
        if obj is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return super().eventFilter(obj, event)


def _scrolled(page):
    """`page` in a frameless scroll area: at its full height when the window is shorter than it (the text, the
    pictures and the buttons are never squeezed into each other), the window's height otherwise; never sideways."""
    area = _PageScroll()
    area.setObjectName("wizscroll")
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    area.setWidget(page)                                  # (the page solid, the wizard's own ground, as this makes it: a
    area.viewport().setAutoFillBackground(False)          # notch paints the strip it uncovers)
    return area


def _path_words(name, text, parent, language):
    """A row's path, its middle left out when the row is narrow (`style.MiddleWords`: whole on hover)."""
    lab = style.MiddleWords(text, parent)
    lab.setObjectName(name)
    f = lab.font()
    f.setFamilies(list(theme.path_font_families(language)))      # a path's ¥ is a backslash again
    lab.setFont(f)
    return lab


_breakable = style.breakable                         # (a sentence with a path in it wraps inside the path)


def _split_path(text):
    """(the words, a Windows path that ends them) — a fix's steps end in the file to pick (*…choose file: C:\\…*): the
    path goes on its own line, whole and copyable. ("", "") for nothing; (text, "") when no path ends it."""
    found = _PATH_AT_END.search(text or "")
    if not found:
        return text or "", ""
    return text[:found.start()].rstrip(), found.group(0).strip()


_PATH_AT_END = re.compile(r"(?<!\S)[A-Za-z]:\\\S(?:.*\S)?\.\w+\s*$", re.S)


def _set_text(label, text):
    if label.text() != text:
        label.setText(text)


def _show(widget, on):
    if widget.isHidden() == bool(on):
        widget.setVisible(bool(on))


def _enable(widget, on):
    if widget.isEnabled() != bool(on):
        widget.setEnabled(bool(on))


def closed_words(look):
    """(line, what to do or "", the From Anki card's short line) for an Anki that didn't answer (§C11): open without
    AnkiConnect answering, closed, or can't tell which (`setup_wizard.anki_look`'s `running`: an Anki process seen,
    none, or None)."""
    if not ankiconnect_addon.needs_addon(look):          # the one rule Settings' row reads too
        return S.ANKI_CLOSED, "", S.ANKI_CLOSED
    if look.get("running") is None:
        return S.ANKI_UNSURE, S.ANKI_UNSURE_HOW, S.ANKI_UNSURE_CARD
    return S.ANKI_NO_CONNECT, S.ANKI_NO_CONNECT_HOW, S.ANKI_NO_CONNECT_CARD


def _closed_part(wiz, parent):
    """*Anki isn't open* (or why it didn't answer) + *Check again*; under them, while AnkiConnect may be missing, *Copy
    code* and the three steps (`addon_steps.AddonSteps`, Settings' row shows the same). *Check again* also runs by
    itself once Anki answers (`addon_steps.Watch`, armed by `_say_closed`). -> (the part, its line, the steps, the
    button)."""
    part = QWidget(parent)
    col = QVBoxLayout(part)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(_px(6))
    row = QHBoxLayout()
    row.setSpacing(_px(14))
    line = _label("wizclosed", S.ANKI_CLOSED, part)
    row.addWidget(line)
    button = qpress.room(_button(S.CHECK_AGAIN, S.CHECK_AGAIN_TIP, lambda: wiz.look_anki(button), part))
    row.addWidget(button)
    row.addStretch(1)
    col.addLayout(row)
    # 3.0.1 (AC-5: setup's Anki step first): *Install AnkiConnect for me* above *Copy code*, where the install can
    steps = addon_steps.AddonSteps(lambda text, tip: _button(text, tip, lambda: None, part), "wizsub", wiz.say, part,
                                   url=wiz.anki_url, checked=wiz.look_anki, timer=addon_steps.ticker(wiz.shell))
    col.addWidget(steps)
    part.watch = addon_steps.Watch(part, addon_steps.ticker(wiz.shell), wiz.anki_url, wiz.look_anki)
    return part, line, steps, button


def _say_closed(line, steps, look, watch=None):
    """The closed part's words for `look`; its watch armed while Anki said nothing the learner must answer (a
    permission prompt is theirs, in Anki)."""
    words, todo, _card = closed_words(look)
    _set_text(line, words)
    if todo:
        steps.set_unsure((look or {}).get("running") is None)
    steps.want(bool(todo))                                # an install under way keeps it on screen (Anki closed)
    if watch is not None:
        watch.arm(not (look or {}).get("say"), (look or {}).get("running"))


def _tabular(font):
    """Tabular figures (Qt 6.7+): a count that grows doesn't jiggle (the window's rule for numbers)."""
    if hasattr(QFont, "Tag"):
        try:
            font.setFeature(QFont.Tag("tnum"), 1)
        except (TypeError, AttributeError):
            pass
    return font


def _started_over():
    """(A worker.) The newest whole Started-over backup to put back (`profile_reset.backups`), or None."""
    from app import profile_reset
    return next((b for b in profile_reset.backups() if b.get("kind") == profile_reset.STARTED_OVER
                 and not b.get("stopped")), None)


def _count(pair, n):
    """(one, many) for `n`: *1 episode*, *412 episodes*."""
    n = int(n or 0)
    return pair[0] if n == 1 else pair[1].format(n=n)


class FlowLayout(QLayout):
    """Items left to right, wrapping to the next line (page 2's decks, page 5's buttons, Settings' Anki Miner card)."""

    def __init__(self, parent=None, spacing=8):
        super().__init__(parent)
        self._items = []
        self._gap = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect, move):
        x, y, line = rect.x(), rect.y(), 0
        for item in self._items:
            if item.widget() is not None and item.widget().isHidden():
                continue
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and line > 0:
                x, y, line = rect.x(), y + line + self._gap, 0
            if move:                                      # never past the line's end (a button wider than it)
                item.setGeometry(QRect(QPoint(x, y), QSize(min(hint.width(), rect.right() + 1 - x), hint.height())))
            x += hint.width() + self._gap
            line = max(line, hint.height())
        return y + line - rect.y()


DECK_CHIP_MAX = 420                 # a deck chip's widest (px × the text size): inside the least window's page


class DeckChip(QAbstractButton):
    """A deck as a tablet: ✓ when it is read, its name, its studied cards."""

    def __init__(self, name, count, parent=None):
        super().__init__(parent)
        self.name, self.count = name, count
        self.setCheckable(True)
        self.setText(name)
        self.setAccessibleName(name)
        self.setToolTip(S.DECK_TIP.format(deck=name, n=count or 0))
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._keyed = False

    def _parts(self):
        return _font("body", 400), _font("row-sub", 400)

    def sizeHint(self):
        name_f, count_f = self._parts()
        w = (_px(12) + _px(20) + QFontMetricsF(name_f).horizontalAdvance(self.name) + _px(8)    # `paintEvent`'s
             + QFontMetricsF(count_f).horizontalAdvance(S.DECK_CARDS.format(n=self.count or 0)) + _px(14))  # sums
        return QSize(min(math.ceil(w), _px(DECK_CHIP_MAX)), _px(34))   # a long name shortened (`paintEvent`)

    def focusInEvent(self, event):
        self._keyed = event.reason() != Qt.FocusReason.MouseFocusReason
        super().focusInEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        on = self.isChecked()
        p.fillRect(self.rect(), _c("accent-wash") if on else _c("raised"))
        p.fillRect(QRectF(0, 0, self.width(), 1), _c("line-hi"))
        name_f, count_f = self._parts()
        base = (self.height() + QFontMetricsF(name_f).ascent() - QFontMetricsF(name_f).descent()) / 2
        x = _px(12)
        if on:
            p.setFont(count_f)
            p.setPen(_c("accent"))
            p.drawText(QPointF(x, base), "✓")
        x += _px(20)
        p.setFont(name_f)
        p.setPen(_c("ink") if on else _c("ink-dim"))
        count = QFontMetricsF(count_f).horizontalAdvance(S.DECK_CARDS.format(n=self.count or 0))
        name = QFontMetricsF(name_f).elidedText(scrub.shown(self.name), Qt.TextElideMode.ElideMiddle,
                                                max(0.0, self.width() - x - _px(8) - count - _px(14)))
        p.drawText(QPointF(x, base), name)                # (whole in its tooltip and its name for a reader)
        x += QFontMetricsF(name_f).horizontalAdvance(name) + _px(8)
        p.setFont(count_f)
        p.setPen(_c("ink-dim"))
        p.drawText(QPointF(x, base), S.DECK_CARDS.format(n=self.count or 0))
        if self.hasFocus() and self._keyed:
            _ring(p, self.rect(), 4)
        p.end()


class Dot(QWidget):
    """One of Connect's setup checks, summed up: a dot and its name (status is never colour alone: the tooltip and the
    accessible name say its state)."""

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.name, self.state = name, "off"
        self.setAccessibleName(S.DOT_NAME.format(name=name, state=S.DOT_STATE["off"]))

    def set_state(self, state, tip):
        state = state if state in S.DOT_STATE else "off"
        if state != self.state:
            self.state = state
            self.setAccessibleName(S.DOT_NAME.format(name=self.name, state=S.DOT_STATE[state]))
            self.update()
        if self.toolTip() != (tip or ""):
            self.setToolTip(tip or "")

    def sizeHint(self):
        return QSize(math.ceil(_px(18) + QFontMetricsF(_font("body", 400)).horizontalAdvance(self.name)), _px(24))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        d = _px(10)
        r = QRectF(0, (self.height() - d) / 2, d, d)
        p.setPen(Qt.PenStyle.NoPen)
        if self.state == "ok":
            p.setBrush(_gem(r, "emerald"))
        elif self.state == "warn":
            p.setBrush(_c("warn"))
        else:
            p.setBrush(style.qcolor(theme.mix(theme.GEM["emerald"][0], 30, style.colours()["cut"])))
        p.drawEllipse(r)
        f = _font("body", 400)
        p.setFont(f)
        p.setPen(_c("ink") if self.state != "off" else _c("ink-dim"))
        fm = QFontMetricsF(f)
        p.drawText(QPointF(_px(18), (self.height() + fm.ascent() - fm.descent()) / 2), self.name)
        p.end()


# --- the pictures (each says what you get; decoration, never a control) ------------------------------------------------ #
class FadedSentence(QWidget):
    """Page 2: a sentence with every known word faded and the one new word bright, the vein under it."""

    def __init__(self, language, parent=None):
        super().__init__(parent)
        self.language = language
        self.setAccessibleName(S.KNOWN_SENTENCE_NAME)

    def set_language(self, language):
        if language != self.language:
            self.language = language
            self.update()

    def sizeHint(self):
        return QSize(_px(600), _px(62))

    def paintEvent(self, _event):
        words, new = S.KNOWN_SENTENCE.get(self.language, S.KNOWN_SENTENCE["ja"])
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        faded = _font("first-run-heading", 400, SENTENCE_SCALE, theme.font_families(self.language))
        bright = _font("first-run-heading", 700, SENTENCE_SCALE, theme.font_families(self.language))
        gap = _px(18)
        fm = QFontMetricsF(faded)
        drawn = sum(QFontMetricsF(bright if i == new else faded).horizontalAdvance(w) for i, w in enumerate(words))
        k = min(1.0, self.width() / max(1.0, drawn + gap * (len(words) - 1)))   # narrower than the line: smaller
        if k < 1.0:
            p.scale(k, k)
        base = fm.ascent() + _px(6)
        x = 0.0
        dim = style.qcolor(theme.mix(style.colours()["ink-faint"], 70, style.colours()["bg"]))
        for i, word in enumerate(words):
            font = bright if i == new else faded
            p.setFont(font)
            p.setPen(_c("ink") if i == new else dim)
            p.drawText(QPointF(x, base), word)
            w = QFontMetricsF(font).horizontalAdvance(word)
            if i == new:
                p.fillRect(QRectF(x, base + fm.descent() + _px(3), w, 2), _iris(x, x + w))
            x += w + gap
        p.end()


class CardsPicture(QWidget):
    """Page 4: four new cards scattered (*Today*), then the same four in the order you'll meet them (*With
    Surasura*), the next one ringed."""

    TILTS = (-3.0, 2.0, -2.0, 3.0)

    def __init__(self, language, parent=None):
        super().__init__(parent)
        self.language = language
        self.setAccessibleName(S.ORDER_PICTURE_NAME)

    def set_language(self, language):
        if language != self.language:
            self.language = language
            self.update()

    def sizeHint(self):
        return QSize(_px(490), _px(140))

    def paintEvent(self, _event):
        words = S.ORDER_CARDS.get(self.language, S.ORDER_CARDS["ja"])
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        label_w, card_w, card_h, gap = _px(70), _px(96), _px(58), _px(10)
        k = min(1.0, self.width() / max(1, label_w + len(words) * (card_w + gap)))   # narrower: all of it, smaller
        if k < 1.0:
            p.scale(k, k)
        word_f = _font("body", 700, 1.25, theme.font_families(self.language))
        small = _font("mini", 400)
        rows = ((S.ORDER_TODAY, words, False), (S.ORDER_WITH, tuple(reversed(words)), True))
        for r, (name, order, straight) in enumerate(rows):
            top = r * (card_h + _px(12)) + _px(4)
            p.setFont(_font("row-sub"))
            p.setPen(_c("ink-dim"))
            p.drawText(QRectF(0, top, label_w, card_h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       name)
            for i, word in enumerate(order):
                x = label_w + i * (card_w + gap)
                p.save()
                p.translate(x + card_w / 2, top + card_h / 2)
                if not straight:
                    p.rotate(self.TILTS[i])
                card = QRectF(-card_w / 2, -card_h / 2, card_w, card_h)
                p.fillRect(card, _c("raised"))
                p.fillRect(QRectF(card.left(), card.top(), card.width(), 1), _c("line-hi"))
                p.setFont(word_f)
                p.setPen(_c("ink") if straight else _c("ink-dim"))
                text_rect = card.adjusted(0, 0, 0, -_px(14) if straight else 0)
                p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, word)
                if straight:
                    p.setFont(small)
                    p.setPen(_c("ink-dim"))
                    p.drawText(card.adjusted(0, card_h * 0.55, 0, 0), Qt.AlignmentFlag.AlignHCenter
                               | Qt.AlignmentFlag.AlignTop, S.ORDER_EPISODE.format(n=S.ORDER_EPISODES[i]))
                    if i == 0:
                        p.setPen(QPen(style.qcolor(theme.ROOM["ring"]), 1.5))
                        p.setBrush(Qt.BrushStyle.NoBrush)
                        p.drawRect(card.adjusted(0.75, 0.75, -0.75, -0.75))
                p.restore()
        p.end()


class MinePicture(QWidget):
    """Page 5: a scene with its subtitle line → an Anki card (a picture, the reading, the word, the line, its audio)."""

    def __init__(self, language, parent=None):
        super().__init__(parent)
        self.language = language
        self.setAccessibleName(S.CARDS_PICTURE_NAME)

    def set_language(self, language):
        if language != self.language:
            self.language = language
            self.update()

    def sizeHint(self):
        return QSize(_px(680), _px(170))

    def paintEvent(self, _event):
        line, reading, word = S.CARDS_LINE_SAMPLE.get(self.language, S.CARDS_LINE_SAMPLE["ja"])
        fam = theme.font_families(self.language)
        c = style.colours()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        k = min(1.0, self.width() / max(1, self.sizeHint().width()))   # narrower than drawn: all of it, smaller
        if k < 1.0:
            p.scale(k, k)
        h = self.height() / k
        scene = QRectF(0, 0, _px(300), h)
        sky = QLinearGradient(QPointF(0, 0), QPointF(0, h))
        sky.setColorAt(0.0, style.qcolor(theme.mix(theme.GEM["sapphire"][0], 40, c["bg"])))
        sky.setColorAt(0.65, style.qcolor(theme.mix(theme.GEM["ruby"][0], 22, c["bg"])))
        sky.setColorAt(1.0, _c("cut"))
        p.fillRect(scene, sky)
        moon = QRectF(_px(30), _px(24), _px(58), _px(58))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(style.qcolor(theme.mix(theme.FIXED["cover-ink"], 72, c["bg"])))
        p.drawEllipse(moon)
        p.setFont(_font("body", 600, 1.05, fam))
        p.setPen(_c("ink"))
        p.drawText(scene.adjusted(0, 0, 0, -_px(14)), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                   line)
        arrow_x = scene.right() + _px(28)
        p.setFont(_font("body", 400, 1.4))
        p.setPen(_c("ink-faint"))
        p.drawText(QRectF(arrow_x, 0, _px(30), h), Qt.AlignmentFlag.AlignCenter, "→")
        card = QRectF(arrow_x + _px(48), _px(20), _px(300), h - _px(40))
        p.fillRect(card, _c("raised"))
        p.fillRect(QRectF(card.left(), card.top(), card.width(), 1), _c("line-hi"))
        top, bottom = theme.generated_cover(word)
        thumb = QRectF(card.left() + _px(18), card.top() + _px(16), _px(72), _px(54))
        g = QLinearGradient(thumb.topLeft(), thumb.bottomRight())
        g.setColorAt(0.0, style.qcolor(top))
        g.setColorAt(1.0, style.qcolor(bottom))
        p.fillRect(thumb, g)
        tx = thumb.right() + _px(14)
        p.setFont(_font("mini", 400, 1.0, fam))
        p.setPen(_c("ink-dim"))
        p.drawText(QPointF(tx, card.top() + _px(28)), reading)
        p.setFont(_font("body", 700, 1.5, fam))
        p.setPen(_c("ink"))
        p.drawText(QPointF(tx, card.top() + _px(58)), word)
        p.setFont(_font("row-sub", 400, 1.0, fam))
        p.setPen(_c("ink-dim"))
        p.drawText(QPointF(tx, card.top() + _px(82)), line)
        bars = (5, 9, 13, 7, 15, 11, 6, 12, 8, 14, 7, 10, 5, 9)
        for i, b in enumerate(bars):
            bh = _px(b)
            p.fillRect(QRectF(tx + i * _px(5), card.top() + _px(102) - bh / 2, _px(2), bh), _c("accent"))
        p.end()


class CoversPicture(QWidget):
    """Page 3: a plain tile → the show's cover."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName(S.COVERS_PICTURE_NAME)
        self.setFixedSize(_px(92), _px(46))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, h = _px(30), self.height()
        p.fillRect(QRectF(0, 0, w, h), _c("raised"))
        p.setFont(_font("mini", 400))
        p.setPen(_c("ink-faint"))
        p.drawText(QRectF(w, 0, self.width() - 2 * w, h), Qt.AlignmentFlag.AlignCenter, "→")
        top, bottom = theme.generated_cover(S.COVERS)
        g = QLinearGradient(QPointF(0, 0), QPointF(0, h))
        g.setColorAt(0.0, style.qcolor(top))
        g.setColorAt(1.0, style.qcolor(bottom))
        p.fillRect(QRectF(self.width() - w, 0, w, h), g)
        p.end()


class LevelSlider(QWidget):
    """The level: seven chambers in a well, the gem on the chosen band, its name under it, the two ends named."""
    moved = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bands, self.index = [], 0
        self.setAccessibleName(S.SLIDER_NAME)
        self.setToolTip(S.SLIDER_TIP)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._keyed = False

    def set_bands(self, bands, index):
        bands = list(bands)
        index = max(0, min(len(bands) - 1, index)) if bands else 0
        if (bands, index) != (self.bands, self.index):
            self.bands, self.index = bands, index
            self._describe()
            self.update()

    def _describe(self):
        if self.bands:
            self.setAccessibleDescription(band_name(self.bands[self.index]))

    def set_index(self, index, user=False):
        if not self.bands:
            return
        index = max(0, min(len(self.bands) - 1, index))
        if index != self.index:
            self.index = index
            self._describe()
            self.update()
            if user:
                self.moved.emit(index)

    def sizeHint(self):
        return QSize(_px(700), _px(118))

    def _xs(self):
        pad = _px(34)
        n = max(1, len(self.bands) - 1)
        return [pad + (self.width() - 2 * pad) * i / n for i in range(len(self.bands))]

    def mousePressEvent(self, event):
        xs = self._xs()
        if xs:
            x = event.position().x()
            self.set_index(min(range(len(xs)), key=lambda i: abs(xs[i] - x)), user=True)

    def keyPressEvent(self, event):
        k = event.key()
        if k in (Qt.Key.Key_Left, Qt.Key.Key_Down):
            self.set_index(self.index - 1, user=True)
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_Up):
            self.set_index(self.index + 1, user=True)
        elif k == Qt.Key.Key_Home:
            self.set_index(0, user=True)
        elif k == Qt.Key.Key_End:
            self.set_index(len(self.bands) - 1, user=True)
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        self._keyed = event.reason() != Qt.FocusReason.MouseFocusReason
        super().focusInEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.fillRect(self.rect(), _c("surface"))
        xs = self._xs()
        y = _px(38)
        if xs:
            track = QLinearGradient(QPointF(xs[0], y), QPointF(xs[-1], y))
            track.setColorAt(0.0, style.qcolor(theme.mix(theme.GEM["sapphire"][0], 60, style.colours()["cut"])))
            track.setColorAt(1.0, style.qcolor(theme.mix(style.colours()["accent-2"], 45, style.colours()["cut"])))
            p.fillRect(QRectF(xs[0], y - 1.5, xs[-1] - xs[0], 3), track)
            d = _px(12)
            for i, x in enumerate(xs):
                if i == self.index:
                    continue
                p.setPen(QPen(_c("line-hi"), 1.0))
                p.setBrush(_c("bg"))
                p.drawEllipse(QRectF(x - d / 2, y - d / 2, d, d))
            g = _px(24)
            gem = QRectF(xs[self.index] - g / 2, y - g / 2, g, g)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_gem(gem))
            p.drawEllipse(gem)
            name = band_name(self.bands[self.index])
            f = _font("body", 600)
            p.setFont(f)
            p.setPen(_c("ink"))
            fm = QFontMetricsF(f)
            w = fm.horizontalAdvance(name)
            nx = max(0.0, min(self.width() - w, xs[self.index] - w / 2))
            p.drawText(QPointF(nx, y + g / 2 + _px(8) + fm.ascent()), name)
        ends = _font("mini", 400)
        p.setFont(ends)
        p.setPen(_c("ink-dim"))
        bottom = self.height() - _px(12)
        p.drawText(QPointF(_px(34), bottom), S.SLIDER_LOW)
        p.drawText(QPointF(self.width() - _px(34) - QFontMetricsF(ends).horizontalAdvance(S.SLIDER_HIGH), bottom),
                   S.SLIDER_HIGH)
        if self.hasFocus() and self._keyed:
            _ring(p, self.rect(), 4)
        p.end()


def band_name(band):
    """A band's name as the window says it (`word_selection.band_label`: a key, or a name given as it is)."""
    from app import word_selection
    return word_selection.band_label(str(band))


# --- the pages ------------------------------------------------------------------------------------------------------------ #
class _Page(QWidget):
    """One step: its title (the benefit), at most one line, its picture and its choices. `answers()` is the contract's
    shape for the page; `load(answers)` shows them (signals blocked); `entered()` runs when the page shows."""
    id = None

    def __init__(self, wiz, title, line=""):
        super().__init__()
        self.wiz = wiz
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, _px(36), 0, _px(20))
        self.box.setSpacing(_px(14))
        self.title = _label("wiztitle", title, self, wrap=True)
        self.box.addWidget(self.title)
        self.line = _label("wizline", line, self, wrap=True)
        self.line.setVisible(bool(line))
        self.box.addWidget(self.line)

    def paintEvent(self, event):
        self.wiz.page_painted(self)                       # the page was seen: it may take a press (`settled`)
        super().paintEvent(event)

    def answers(self):
        return {}

    def kept(self):
        """What the page keeps over a language switch (its `answers`, as `load` takes them)."""
        return self.answers()

    def load(self, answers):
        """Show `answers` (a page's preselects, or what the user chose)."""

    def entered(self):
        """The page shows: what it reads is asked again on a worker."""

    def next_offered(self):
        """False while the page can't go on (Anki not open on *What you know*): *Next* hides, Enter is *Skip*."""
        return True

    def next_skips(self):
        """True while *Next* goes on as *Skip* does, nothing written (Kantan-B1: *Card order* with Anki closed)."""
        return False

    def focus_first(self):
        """Where the keyboard starts on this page (nothing: the wizard keeps it; a key's Tab finds the controls)."""

    def language_changed(self, language):
        """Page 1 changed the language: the pictures and what is read follow."""


class LanguagePage(_Page):
    id = "language"

    def __init__(self, wiz):
        super().__init__(wiz, S.LANGUAGE_TITLE, S.UPGRADE_LINE if wiz.upgrading else S.LANGUAGE_LINE)
        self.channel = Channel(S.LANGUAGE_CHOICE_NAME, self, gap=0)
        for key in ("ja", "zh"):
            self.channel.add(GlyphChoice(key, self.channel))
        self.box.addSpacing(_px(14))
        self.box.addWidget(self.channel)
        self.box.addWidget(_label("wizhint", S.LANGUAGE_HINT, self))
        # Fresh library 3.0.1 (Q2): while a Started-over backup is there, a small way back to it (found on a worker)
        self.put_back = _button(S.PUT_BACK_LINK_NAME, S.PUT_BACK_LINK_TIP, self.wiz.put_back_started, self,
                                name="wizlink")
        self.put_back.setVisible(False)
        self.box.addSpacing(_px(10))
        self.box.addWidget(self.put_back, 0, Qt.AlignmentFlag.AlignLeft)
        self.backup = None
        self.box.addStretch(1)

    def show_backup(self, entry):
        """The newest Started-over backup (`profile_reset.backups`), or None: the link names its date."""
        self.backup = entry
        if entry is not None:
            from app.qt import settings_sources
            text = S.PUT_BACK_LINK.format(date=settings_sources._when(entry.get("date")))
            _set_text(self.put_back, text)
            self.put_back.setAccessibleName(text)
        _show(self.put_back, entry is not None)

    def answers(self):
        return {"language": self.channel.value() or "ja"}

    def load(self, answers):
        self.channel.choose((answers or {}).get("language") if (answers or {}).get("language") in ("ja", "zh")
                            else "ja")

    def focus_first(self):
        self.channel.focus()                              # ← → choose at once (the draft draws the ring here)


class KnownPage(_Page):
    id = "known"

    def __init__(self, wiz):
        super().__init__(wiz, S.KNOWN_TITLE)
        self.sentence = FadedSentence(wiz.language, self)
        self.box.insertWidget(1, self.sentence)
        self.line.setText(S.UPGRADE_KNOWN_LINE if wiz.upgrading else S.KNOWN_LINE)
        self.line.setObjectName("wizsub")
        self.line.setVisible(True)
        self.box.addSpacing(_px(10))
        self.channel = Channel(S.KNOWN_HOW_NAME, self)
        self.anki = self.channel.add(Choice("anki", S.FROM_ANKI, S.FROM_ANKI_TIP, self.channel, line=S.CHECKING,
                                            dot="off"))
        self.imports = self.channel.add(Choice("import", S.IMPORT_LIST, S.IMPORT_LIST_TIP[wiz.language], self.channel,
                                               line=S.IMPORT_LIST_LINE[wiz.language]))
        if wiz.upgrading:                                 # known words came over: nothing more is the third way
            self.channel.add(Choice("fresh", S.KEEP_CAME_OVER, S.KEEP_CAME_OVER_TIP, self.channel,
                                    line=S.KEEP_CAME_OVER_LINE))
        else:
            self.channel.add(Choice("fresh", S.START_FRESH, S.START_FRESH_TIP, self.channel, line=S.START_FRESH_LINE))
        self.channel.changed.connect(self._picked)
        self.box.addWidget(self.channel)
        self.box.addSpacing(_px(8))
        # under the channel: the decks (From Anki, open), Anki isn't open + Check again, or the importers' doors
        self.decks_part = QWidget(self)
        decks = QVBoxLayout(self.decks_part)
        decks.setContentsMargins(0, 0, 0, 0)
        decks.setSpacing(_px(10))
        decks.addWidget(_label("wizlabel", S.DECKS, self.decks_part))
        self.deck_well = QWidget(self.decks_part)
        self.deck_well.setAccessibleName(S.DECKS_NAME)
        self.flow = FlowLayout(self.deck_well, _px(10))
        decks.addWidget(self.deck_well)
        self.no_decks = _label("wizsub", S.NO_DECKS, self.decks_part)
        decks.addWidget(self.no_decks)
        self.signal_line = _label("wizsub", S.KNOWN_FROM_ANKI_SIGNAL, self.decks_part)   # Kantan-B3 (PROVISIONAL)
        decks.addWidget(self.signal_line)
        self.box.addWidget(self.decks_part)
        self.closed_part, self.closed_line, self.closed_steps, self.btn_check = _closed_part(self.wiz, self)
        self.box.addWidget(self.closed_part)
        self.import_part = QWidget(self)
        doors = QHBoxLayout(self.import_part)
        doors.setContentsMargins(0, 0, 0, 0)
        doors.setSpacing(_px(10))
        self.doors = {}
        for name, text, tip in (("migaku", S.IMPORT_MIGAKU, S.IMPORT_MIGAKU_TIP),
                                ("jiten", S.IMPORT_JITEN, S.IMPORT_JITEN_TIP),
                                ("apkg_known", S.IMPORT_FILE, S.IMPORT_FILE_TIP)):
            b = _button(text, tip, lambda n=name: self.wiz.open_door(n), self.import_part)
            self.doors[name] = b
            doors.addWidget(b)
        self.import_line = _label("wizsub", S.IMPORT_OPTIONAL, self.import_part, wrap=True)    # *Next* needs none of
        doors.addWidget(self.import_line, 1)              # them; beside them: under them it was below a small window
        self.box.addWidget(self.import_part)
        # YARDSTICK: Your words' *Loanwords…* sheet, offered here once (SPEC § 2.3; Japanese only: `_show`) — it
        # writes through the list's Known mark, never on its own (ROLES: Setup writes each answer through its owner)
        self.loans = _button(S.KNOWN_LOANS, S.KNOWN_LOANS_TIP, self._open_loans, self)
        loans = QHBoxLayout()
        loans.addWidget(self.loans)
        loans.addStretch(1)
        self.box.addLayout(loans)
        self.box.addStretch(1)
        self.chips = {}
        self._deck_key = None
        self._how = None                     # the preselected way, until the user picks
        self._touched = False
        self._wanted = None                  # the decks the answers name (None: Anki's own preselect)
        self.deck_paints = 0

    # what the page shows
    def load(self, answers):
        answers = answers or {}
        self._how = answers.get("how") if answers.get("how") in ("anki", "import", "fresh") else "anki"
        self._touched = False
        decks = answers.get("decks")
        self._wanted = list(decks) if decks else None
        self._show()

    def _effective(self):
        """The way shown: the user's pick; untouched, the preselected one — *Import a list* in place of *From Anki*
        while Anki isn't open (the draft)."""
        how = self._how
        look = self.wiz.anki
        if not self._touched and how == "anki" and (look is None or not look.get("open")):
            # an upgrader's stand-in is *Keep what came over*: the import already brought the words (IK2-3)
            return ("fresh" if self.wiz.upgrading else "import") if look is not None else "anki"
        return how

    def _picked(self, key):
        self._how, self._touched = key, True
        self._show()

    def _show(self):
        look = self.wiz.anki
        is_open = bool(look and look.get("open"))
        if look is None:
            self.anki.set_parts(line=S.CHECKING, recommended=False, dot="off")
        elif is_open:
            self.anki.set_parts(line=S.FROM_ANKI_OPEN, recommended=True, dot="ok")
        else:
            self.anki.set_parts(line=look.get("say") or closed_words(look)[2], recommended=False, dot="off")
            _say_closed(self.closed_line, self.closed_steps, look, self.closed_part.watch)
        self.imports.set_parts(line=S.IMPORT_LIST_LINE[self.wiz.language])      # (only the doors this language has)
        if self.imports.toolTip() != S.IMPORT_LIST_TIP[self.wiz.language]:
            self.imports.setToolTip(S.IMPORT_LIST_TIP[self.wiz.language])
        how = self._effective()
        self.channel.choose(how)
        self.sentence.set_language(self.wiz.language)
        _show(self.decks_part, how == "anki" and is_open)
        # Anki not open: *Anki isn't open* + *Check again*, also while *Import a list* stands in for it untouched (the
        # draft; the intent keeper's IK-17) — gone once the learner picked another way themselves
        _show(self.closed_part, look is not None and not is_open and (how == "anki" or not self._touched))
        _show(self.import_part, how == "import")
        self.show_loans()
        if is_open:
            self._render_decks(look)
        for name, b in self.doors.items():
            _show(b, self.wiz.door(name) is not None)
        self.wiz.paint_footer()

    def show_loans(self):
        """*Loanwords…* reads the library's words: offered once it holds something (Japanese only)."""
        _show(self.loans, self.wiz.language == "ja" and not self.wiz.library_empty())

    def _open_loans(self):
        """*Loanwords…*: Your words opened on its loanword sheet (`word_lists_window.open_loans`)."""
        from app.qt import word_lists_window
        try:
            word_lists_window.open_loans(self.wiz.shell)
        except Exception as e:                            # noqa: BLE001 — a window that can't open is said, not raised
            self.wiz.say(strings.OPEN_FAILED.format(name=S.KNOWN_LOANS, why=e))

    def _render_decks(self, look):
        decks = [(name, count) for name, count in (look.get("decks") or [])]
        key = tuple(decks)
        if key != self._deck_key:
            self._deck_key = key
            self.deck_paints += 1
            for chip in self.chips.values():
                self.flow.removeWidget(chip)
                chip.deleteLater()
            self.chips = {}
            wanted = self._wanted if self._wanted is not None else list(look.get("preselected") or [])
            for name, count in decks:
                chip = DeckChip(name, count, self.deck_well)
                chip.setChecked(name in wanted)
                chip.toggled.connect(lambda _on: self.wiz.paint_footer())
                self.flow.addWidget(chip)
                chip.show()
                self.chips[name] = chip
            self.deck_well.updateGeometry()
        _show(self.no_decks, not decks)

    def keep_deck(self, deck):
        """Choice 86: `deck`, the new deck page 5's setup made and joined to the known-words decks, kept among this
        page's decks (beside the ticked ones; ticked once Anki is looked at again) — only while the page reads decks
        from Anki, as the setup joins it only to a list that isn't empty."""
        decks = self.chosen_decks()
        if self._effective() == "anki" and decks and deck not in decks:
            self._wanted = decks + [deck]

    def chosen_decks(self):
        """The ticked decks, and each saved deck the open Anki doesn't hold (another profile open, a deck renamed: R2-3)
        kept as it was — never dropped by a *Next*."""
        absent = [d for d in (self._wanted or []) if d not in self.chips] if self.chips else []
        return [name for name, chip in self.chips.items() if chip.isChecked()] + absent

    def answers(self):
        how = self._effective()
        return {"how": how, "decks": self.chosen_decks() if how == "anki" else []}

    def next_offered(self):
        if self._effective() != "anki":
            return True
        look = self.wiz.anki
        return bool(look and look.get("open")) and bool(self.chosen_decks())

    def entered(self):
        if self.wiz.anki is None or not self.wiz.anki.get("open"):
            self.wiz.look_anki()
        self._show()

    def anki_changed(self):
        self._show()

    def language_changed(self, language):
        self._deck_key = None
        self._show()


class ShowsPage(_Page):
    id = "shows"

    def __init__(self, wiz):
        super().__init__(wiz, S.SHOWS_TITLE, S.UPGRADE_SHOWS_LINE if wiz.upgrading else "")
        # --- SRC W1a: the folders your shows and books are in, read where they are (added and looked at on *Next*)
        self.folders = []                   # the folders picked, not read yet (as the dialog gave them)
        self.files = []                     # alpha 8: the files picked, brought in on *Next* (`Wizard._bring_in`)
        self.videos = {}                    # … a subtitle listed for a video picked: {subtitle: that video}
        self.folders_part = QWidget(self)
        self.folders_part.setAccessibleName(S.FOLDERS_NAME)
        fbox = QVBoxLayout(self.folders_part)
        fbox.setContentsMargins(0, 0, 0, _px(4))
        fbox.setSpacing(_px(8))
        fbox.addWidget(_label("wizgroup", S.FOLDERS, self.folders_part))
        self.folder_list = QVBoxLayout()
        self.folder_list.setSpacing(_px(6))
        fbox.addLayout(self.folder_list)
        pick = QHBoxLayout()
        pick.setSpacing(_px(14))
        # alpha 8 (Sonic): a file, a folder or YouTube — what each holds is found, never asked (no EPUB button)
        self.btn_file = _button(S.PICK_FILE, S.PICK_FILE_TIP, self.wiz.pick_files, self.folders_part)
        pick.addWidget(self.btn_file)
        self.btn_pick = qpress.room(_button(S.PICK_FOLDER, S.PICK_FOLDER_TIP, self.wiz.pick_folder,
                                            self.folders_part))
        pick.addWidget(self.btn_pick)
        self.btn_youtube = _button(S.YOUTUBE, S.YOUTUBE_TIP, self.open_links, self.folders_part)
        pick.addWidget(self.btn_youtube)
        self.skips = []                     # K6: folders inside the picked ones never read (skipped on *Next*)
        self.btn_skip = qpress.room(_button(S.SKIP_FOLDER, S.SKIP_FOLDER_TIP, self.wiz.skip_folder,
                                            self.folders_part, name="wizlink"), end=True)
        self.btn_skip.setVisible(False)
        pick.addWidget(self.btn_skip)
        self.reading_line = style.OneLine(self.folders_part)
        self.reading_line.setObjectName("wizsub")
        f = self.reading_line.font()
        _tabular(f)
        self.reading_line.setFont(f)
        self.reading_line.setVisible(False)
        self._counts = None                 # K4: the progress line's last count (the wait's end repaints it)
        pick.addWidget(self.reading_line)
        self.btn_stop = _button(S.STOP, S.STOP_TIP, self.wiz.stop_reading, self.folders_part)
        self.btn_stop.setVisible(False)
        pick.addWidget(self.btn_stop)
        pick.addStretch(1)
        fbox.addLayout(pick)
        # Kantan-B1 (A2; Mattias, 11-10: "will it move my files?" was answered only in a hover)
        self.where_line = _label("wizsub", S.PICK_WHERE_THEY_ARE, self.folders_part, wrap=True)
        fbox.addWidget(self.where_line)
        # alpha 8: *YouTube…*'s links, one a line, and the downloader's own risk tick (its setting, its words)
        self.links_part = QWidget(self.folders_part)
        lbox = QVBoxLayout(self.links_part)
        lbox.setContentsMargins(0, 0, 0, 0)
        lbox.setSpacing(_px(6))
        self.links = QPlainTextEdit(self.links_part)
        self.links.setPlaceholderText(S.YOUTUBE_HINT)
        self.links.setAccessibleName(S.YOUTUBE_NAME)
        self.links.setToolTip(S.YOUTUBE_TIP)
        self.links.setTabChangesFocus(True)
        self.links.setFixedHeight(self.links.fontMetrics().lineSpacing() * 4 + _px(16))
        lbox.addWidget(self.links)
        risk, risk_tip = _youtube_risk_words()        # the downloader's own words (one copy, the module's)
        self.yt_risk = SwitchRow(risk, S.YOUTUBE_RISK_LINE, risk_tip, self.links_part)
        self.yt_risk.switch.toggled.connect(self.wiz.youtube_risk)
        lbox.addWidget(self.yt_risk)
        self.links_part.setVisible(False)
        fbox.addWidget(self.links_part)
        # (K5 C4's *Use every core* is asked on the load screen's first long read: `SetupWizard._load_long`, Mado-FU2)
        self.refused_line = _label("wizclosed", "", self.folders_part, wrap=True)
        self.refused_line.setVisible(False)
        fbox.addWidget(self.refused_line)
        # alpha 8 (A8P-L6): a video with no subtitle beside it — its folder offered (read as *Choose a folder…* reads)
        self._its_folder = None
        self.btn_its_folder = _button(S.VIDEO_ITS_FOLDER, S.VIDEO_ITS_FOLDER_TIP,
                                      lambda: self._its_folder and self.wiz.choose_folder(self._its_folder),
                                      self.folders_part, name="wizlink")
        self.btn_its_folder.setVisible(False)
        its = QHBoxLayout()
        its.addWidget(self.btn_its_folder)
        its.addStretch(1)
        fbox.addLayout(its)
        self.box.addWidget(self.folders_part)
        self._folders_key = None
        self.folder_paints = 0
        # --- end SRC W1a
        self.rows_part = QWidget(self)
        self.rows_part.setAccessibleName(S.ROWS_NAME)
        self.rows = QVBoxLayout(self.rows_part)
        self.rows.setContentsMargins(0, _px(4), 0, _px(4))
        self.rows.setSpacing(_px(8))
        self.box.addWidget(self.rows_part)
        self.covers = SwitchRow(S.COVERS, S.COVERS_LINE[wiz.language], S.COVERS_TIP[wiz.language], self,
                                recommended=True, picture=CoversPicture())
        self.box.addWidget(self.covers)
        samples = QHBoxLayout()
        self.btn_samples = qpress.room(_button(S.SAMPLES, S.SAMPLES_TIP, self.wiz.add_samples, self,   # W3.2 Q3
                                               name="wizlink"), end=True)
        samples.addWidget(self.btn_samples)
        samples.addStretch(1)
        self.box.addLayout(samples)
        self.box.addStretch(1)
        self._rows_key = None
        self.row_paints = 0

    def load(self, answers):
        self.covers.switch.set_quiet(bool((answers or {}).get("covers", True)))
        settings = self.wiz._settings()
        self.yt_risk.switch.set_quiet(bool(settings.get("youtube_risk_acknowledged", False)))

    def answers(self):
        return {"covers": self.covers.switch.isChecked()}

    def language_changed(self, language):
        _set_text(self.covers.line, S.COVERS_LINE[language])
        self.covers.switch.setToolTip(S.SWITCH_TIP.format(name=S.COVERS, tip=S.COVERS_TIP[language]))

    def entered(self):
        for b, name in ((self.btn_file, "files"), (self.btn_pick, "folder"), (self.btn_youtube, "youtube")):
            _show(b, self.wiz.can_add(name))              # an action that can't act now isn't shown (IK-12)
        _show(self.links_part, self.links_part.isVisibleTo(self) and self.wiz.can_add("youtube"))
        self.wiz.read_rows()

    # --- alpha 8: *Choose a file…* and *YouTube…* ------------------------------------------------------------------ #
    def open_links(self):
        """*YouTube…*: the links box, opened and focused at once (pressed again: focused)."""
        _show(self.links_part, True)
        self.links.setFocus(Qt.FocusReason.OtherFocusReason)

    def link_lines(self):
        return [line.strip() for line in self.links.toPlainText().splitlines() if line.strip()]

    def has_file(self, path):
        key = os.path.normcase(os.path.normpath(path))
        return any(os.path.normcase(os.path.normpath(p)) == key for p in self.files)

    def add_file(self, path):
        if not self.has_file(path):
            self.files.append(path)
        self.refuse(None)
        self._paint_folders()

    def remove_file(self, path):
        self.files = [p for p in self.files if p != path]
        self.videos.pop(path, None)
        self._paint_folders()

    # --- SRC W1a: the folders picked, and their first look ------------------------------------------------------- #
    def has_folder(self, path):
        key = os.path.normcase(os.path.normpath(path))
        return any(os.path.normcase(os.path.normpath(p)) == key for p in self.folders)

    def add_folder(self, path):
        """A folder the store's rule accepted: listed, with *Remove*; the refusal said before goes."""
        if not self.has_folder(path):
            self.folders.append(path)
        self.refuse(None)
        self._paint_folders()

    def remove_folder(self, path):
        """*Remove* beside a folder: left out before going on (nothing was added: that happens on *Next*)."""
        self.folders = [p for p in self.folders if p != path]
        self._paint_folders()

    def add_skip(self, path):
        """K6: a folder the store's rule lets be skipped (inside a picked one): listed, with *Read it after all*."""
        key = os.path.normcase(os.path.normpath(path))
        if not any(os.path.normcase(os.path.normpath(p)) == key for p in self.skips):
            self.skips.append(path)
        self.refuse(None)
        self._paint_folders()

    def remove_skip(self, path):
        self.skips = [p for p in self.skips if p != path]
        self._paint_folders()

    def refuse(self, text):
        _set_text(self.refused_line, _breakable(text or ""))
        self.refused_line.setAccessibleName(text or "")    # a reader hears the words, not the break marks
        _show(self.refused_line, bool(text))
        if not text:
            self.offer_folder(None)

    def offer_folder(self, folder, tip=None):
        """(Alpha 8) *Choose its folder* beside the line saying a video's subtitle wasn't found (None: hidden). `tip`
        (Kantan-B3): an audiobook's words, else the video's."""
        self._its_folder = folder
        if folder:
            self.btn_its_folder.setAccessibleName(S.VIDEO_ITS_FOLDER_NAME.format(folder=folder))
            self.btn_its_folder.setToolTip(tip or S.VIDEO_ITS_FOLDER_TIP)
        _show(self.btn_its_folder, bool(folder))

    def _paint_folders(self):
        """The picked folders, each a row with *Remove* (rebuilt only when the list changed, S19)."""
        key = (tuple(self.files), tuple(self.folders), tuple(self.skips), self.wiz.reading is not None)
        if key == self._folders_key:
            return
        self._folders_key = key
        self.folder_paints += 1
        while self.folder_list.count():
            item = self.folder_list.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()                      # never painted again while its delete waits for the loop
                item.widget().deleteLater()
        for path in self.files + self.folders:          # alpha 8: the files picked first, each with *Remove* too
            remove = self.remove_file if path in self.files else self.remove_folder
            w = QWidget(self.folders_part)
            line = QHBoxLayout(w)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(_px(14))
            name = _path_words("wizrowline", path, w, self.wiz.language)
            line.addWidget(name)
            b = _button(S.FOLDER_REMOVE, S.FOLDER_REMOVE_TIP, lambda p=path, r=remove: r(p), w, name="wizlink")
            b.setAccessibleName(S.FOLDER_REMOVE_NAME.format(folder=path))
            _enable(b, self.wiz.reading is None)
            line.addWidget(b)
            line.addStretch(1)
            self.folder_list.addWidget(w)
        for path in self.skips:                           # K6: the folders inside them never read
            w = QWidget(self.folders_part)
            line = QHBoxLayout(w)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(_px(14))
            name = _path_words("wizsub", S.SKIPPED_ROW.format(folder=path), w, self.wiz.language)
            line.addWidget(name)
            b = _button(S.SKIP_REMOVE, S.SKIP_REMOVE_TIP, lambda p=path: self.remove_skip(p), w, name="wizlink")
            b.setAccessibleName(S.SKIP_REMOVE_NAME.format(folder=path))
            _enable(b, self.wiz.reading is None)
            line.addWidget(b)
            line.addStretch(1)
            self.folder_list.addWidget(w)
        _show(self.btn_skip, bool(self.folders))          # only inside a folder picked
        _enable(self.btn_skip, self.wiz.reading is None)
        _enable(self.btn_its_folder, self.wiz.reading is None)
        text = S.PICK_ANOTHER if self.folders else S.PICK_FOLDER
        if self.btn_pick.text() != text:
            self.btn_pick.setText(text)
            self.btn_pick.setAccessibleName(text)
        _enable(self.btn_pick, self.wiz.reading is None)

    def show_reading(self, found, shows):
        """The first look's progress line, *Found 412 episodes in 37 shows…*, with *Stop*."""
        self._counts = (found, shows)
        line = S.READING.format(episodes=_count(S.EPISODES, found), shows=_count(S.SHOWS_N, shows))
        from app.services.setup_wizard import BIG_LIBRARY
        _set_text(self.reading_line, S.READ_BIG.format(line=line) if found >= BIG_LIBRARY else line)   # K5
        _show(self.reading_line, True)
        _show(self.btn_stop, True)
        self._paint_folders()

    def show_waiting(self, on):
        """K4: the library is busy (another save, another look): the progress line says page 3 waits and goes on by
        itself, *Stop* still there; the next count repaints it."""
        if on:
            _set_text(self.reading_line, S.READ_WAITING)
            _show(self.reading_line, True)
        elif self._counts is not None:
            self.show_reading(*self._counts)          # going on: the count as it last stood

    def show_copying(self, done, total):
        """K5: the first look's copy, *Copying into your library: 1,204 of 25,000 files…*, with *Stop*."""
        _set_text(self.reading_line, S.COPYING.format(done=done, total=total))
        _show(self.reading_line, True)
        _show(self.btn_stop, True)

    def stopping(self):
        _enable(self.btn_stop, False)
        _set_text(self.btn_stop, S.STOPPING)

    def show_read(self, result):
        """The look ended: what it found (or that it stopped, keeping what came in), and why a folder wasn't read. The
        folders it dealt with leave the list (the next *Next* goes on); one it never reached — after a Stop, no library
        yet, a look already running — stays listed, to read or remove (never dropped unsaid); one picked meanwhile
        too."""
        result = result or {}
        _show(self.btn_stop, False)
        _enable(self.btn_stop, True)
        _set_text(self.btn_stop, S.STOP)
        if not result.get("ready", True):
            text = S.READ_NOT_READY
        elif result.get("busy"):
            text = S.READ_BUSY
        else:
            text = read_line(result, self.wiz.language)
        _set_text(self.reading_line, text)
        _show(self.reading_line, True)
        problems = [S.FOLDER_REFUSED.format(folder=p, why=why) for p, why in result.get("refused") or ()]
        problems += [S.READ_UNREACHABLE.format(folder=p) for p in result.get("unreachable") or ()]
        problems += [S.READ_FAILED.format(folder=p, why=why) for p, why in result.get("failed") or ()]
        self.refuse("\n".join(problems))
        read = set(result.get("read") or ())
        self.folders = [p for p in self.folders if p not in read]
        self.skips = [p for p in self.skips if p not in set(result.get("skips") or ())]   # K6: the ones it dealt with
        self._paint_folders()
    # --- end SRC W1a

    def show_rows(self, rows):
        rows = list(rows or [])
        key = tuple((r.get("name"), r.get("count"), r.get("folder"), r.get("ours"), r.get("kind")) for r in rows)
        if key == self._rows_key:
            return
        self._rows_key = key
        self.row_paints += 1
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for r in rows[:ROWS_SHOWN]:
            self.rows.addWidget(self._row(r))
        if len(rows) > ROWS_SHOWN:
            self.rows.addWidget(_label("wizsub", S.ROWS_MORE.format(n=len(rows) - ROWS_SHOWN), self.rows_part))
        _show(self.rows_part, bool(rows))

    def _row(self, r):
        w = QWidget(self.rows_part)
        line = QHBoxLayout(w)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(_px(14))
        name = str(r.get("name") or "")
        tile = _Tile(name, w)
        line.addWidget(tile)
        title = style.MiddleWords(name, w)                # (often a folder's name: a long one never widens the window)
        title.setObjectName("wizrowname")
        title.setMinimumWidth(_px(190))
        line.addWidget(title)
        count = row_count(r)
        folder = str(r.get("folder") or "")
        # wraps, a long folder after a backslash too (it widened the page past the window: the review's B1); a copy in
        # Surasura's own folder says so, never its tier folder's 2.x name (Hon-SM)
        said = S.ROW_LINE_OURS.format(count=count) if r.get("ours") else \
            _breakable(S.ROW_LINE.format(count=count, folder=folder)) if folder else count
        sub = _label("wizrowline", said, w, wrap=True)
        f = sub.font()
        f.setFamilies(list(theme.path_font_families(self.wiz.language)))      # a path's ¥ is a backslash again
        sub.setFont(f)
        line.addWidget(sub, 1)
        return w


def came_in(result):
    """(files, titles) a read took in (`read_folders`' `came`; without one, what it found)."""
    return (result or {}).get("came") or ((result or {}).get("found", 0), (result or {}).get("shows", 0))


def in_already(result):
    """Nothing came because every file found is in the library already (none passed over, none waiting)."""
    r = result or {}
    return bool(r.get("found")) and not (came_in(r)[0] or r.get("skipped") or r.get("waiting"))


def read_line(result, language):
    """What a finished read says: what came in (never what it only looked at), else that nothing did — and why, only
    where the look knows it (a folder refused or away is said by the line under this one)."""
    files, titles = came_in(result)
    short = strings.sources_short(result.get("short"), language)
    if files:
        line = (S.READ_STOPPED if result.get("stopped") else S.READ_DONE).format(
            episodes=_count(S.EPISODES, files), shows=_count(S.SHOWS_N, titles))
        return line.rstrip(".") + short if short else line
    if short:
        return S.NOTHING_CAME + short
    if result.get("stopped") or any(result.get(k) for k in ("refused", "unreachable", "failed")):
        return S.NOTHING_CAME + "."
    if in_already(result):
        return S.NOTHING_NEW
    if result.get("waiting"):
        return S.NOTHING_YET
    return S.NOTHING_CAME + "." if result.get("found") or result.get("skipped") else S.NOTHING_THERE


def _is_video(path):
    """A video file by its name (Connect's one rule, `runner.video_name`): setup finds its subtitle beside it."""
    from app.connect import runner
    return runner.video_name(os.path.basename(path))


def _youtube_rest():
    """(Alpha 8) The YouTube module's `(playlist_link, bring_in_rest, its stop line)`: a playlist's rest in the
    background, asked for once the first videos' fetch ended — never after the learner stopped it."""
    from modules.youtube_downloader import STOPPED, bring_in_rest, playlist_link
    return playlist_link, bring_in_rest, STOPPED


def _youtube_fetcher():
    """The YouTube module's setup fetch (`modules.youtube_downloader.fetch_first`), imported only when it is used."""
    from modules.youtube_downloader import fetch_first
    return fetch_first


def _links_asking(links, settings):
    """(BILIBILI s3) Which ticks the pasted links ask (`modules.youtube_downloader.links_asking`: each link only its
    own site's); without the module (the links box is never shown then), YouTube's, as before."""
    try:
        from modules.youtube_downloader import links_asking
        return links_asking(links, settings)
    except Exception:
        return {"youtube"}


def _youtube_risk_words():
    """(label, tip) of the downloader's risk tick, from the module; without it (the links box is never shown then),
    the label alone."""
    try:
        from modules.youtube_downloader import risk_words
        return risk_words()
    except Exception:
        return "I understand the risks", ""


def youtube_line(waiting, placed, why, playlists=0):
    """(Alpha 8) What setup's YouTube fetch says at its end: the videos in New arrivals (or placed by a rule), and why
    one didn't come; nothing came -> why (or that there was nothing to bring). `playlists`: the links that are
    playlists — their first video now, the rest coming in the background (`_youtube_rest`), said too."""
    came = waiting + placed
    if not came:
        line = S.YOUTUBE_FAILED.format(why=why or S.YOUTUBE_NONE)
    elif why:
        line = S.YOUTUBE_SOME_FAILED.format(what=_count(S.YOUTUBE_VIDEOS, came), why=why)
    else:
        line = (S.YOUTUBE_DONE if waiting else S.YOUTUBE_PLACED).format(what=_count(S.YOUTUBE_VIDEOS, came))
    if not playlists:
        return line
    return f"{line} · {_count(S.YOUTUBE_REST if came else S.YOUTUBE_REST_ONLY, playlists)}"


def row_count(row):
    """A library row's count in words: episodes, books or videos by its kind, else files."""
    n = row.get("count")
    if not isinstance(n, int):
        return ""
    one, many = S.ROW_COUNT.get(row.get("kind"), S.ROW_FILES)
    return one if n == 1 else many.format(n=n)


class _Tile(QWidget):
    """A row's placeholder cover: its first character on the generated cover's colour (W2.2's fallback)."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.title = title
        self.setFixedSize(_px(26), _px(36))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        top, _bottom = theme.generated_cover(self.title)
        p.fillRect(self.rect(), style.qcolor(theme.mix(top, 35, style.colours()["raised"])))
        p.setFont(_font("mini", 400))
        p.setPen(_c("ink-dim"))
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.title[:1])
        p.end()


class _Combo(QComboBox):
    """A menu that takes the wheel only once focused (the page scrolls under it otherwise), and never asks for a long
    deck name's width."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(16)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


def _choice_row(label, tip, parent):
    """A label and a menu on one line (the Anki Miner page's asked deck and note type) -> (row, menu)."""
    row = QWidget(parent)
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(_px(14))
    line.addWidget(_label("wizlabel", label, row))
    box = _Combo(row)
    box.setToolTip(tip)
    box.setAccessibleName(label)
    box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    box.setMinimumWidth(_px(150))
    line.addWidget(box)
    line.addStretch(1)
    return row, box


class OrderPage(_Page):
    id = "order"

    def __init__(self, wiz):
        super().__init__(wiz, S.ORDER_TITLE)
        self.picture = CardsPicture(wiz.language, self)
        self.box.addWidget(self.picture)
        self.closed_part, self.closed_line, self.closed_steps, self.btn_check = _closed_part(self.wiz, self)
        self.box.addWidget(self.closed_part)
        self.when_open = _label("wizsub", S.ORDER_WHEN_OPEN, self, wrap=True)    # Kantan-B1 (A2): with the closed part
        self.when_open.setVisible(False)
        self.box.addWidget(self.when_open)
        # 順 switched off or not in this Surasura: no control that does nothing (the intent keeper's IK-14)
        self.off_line = _label("wizclosed", S.ORDER_OFF, self, wrap=True)
        self.off_line.setVisible(False)
        self.box.addWidget(self.off_line)
        self.controls = QWidget(self)
        rows = QVBoxLayout(self.controls)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(_px(8))
        self.keep = SwitchRow(S.KEEP_ORDER, S.KEEP_ORDER_LINE, S.KEEP_ORDER_TIP, self.controls, recommended=True)
        self.keep.switch.toggled.connect(self._keep_toggled)
        rows.addWidget(self.keep)
        # Fresh-U row 2: on, the deck it moves and how many of its new cards (read on a worker, `new_cards`)
        self.moves_line = _label("wizsub", "", self.controls, wrap=True)
        self.moves_line.setVisible(False)
        rows.addWidget(self.moves_line)
        self._keep_shown = True           # the switch as the page's answers start it (`load`)
        self._keep_touched = False        # … until the learner turns it: then page 2's way never moves it
        self._moves_key = None            # (language, deck) whose new cards were counted
        self._moves_n = None              # … and how many (None: not known)
        # D29's switch off: the consent is kept, and the page says it waits for it (IK-20)
        self.automation_line = _label("wizsub", S.ORDER_AUTOMATION_OFF, self.controls, wrap=True)
        self.automation_line.setVisible(False)
        rows.addWidget(self.automation_line)
        rows.addWidget(style.separator(self.controls))
        deck = QHBoxLayout()
        deck.setSpacing(_px(14))
        deck.addWidget(_label("wizlabel", S.DECK, self.controls))
        self.deck_box = _Combo(self.controls)
        self.deck_box.setToolTip(S.DECK_PICK_TIP)
        self.deck_box.setAccessibleName(S.DECK)
        self.deck_box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.deck_box.setMinimumWidth(_px(150))
        self.deck_box.activated.connect(lambda _i: self._deck_picked())
        deck.addWidget(self.deck_box)
        deck.addStretch(1)
        rows.addLayout(deck)
        # --- Michi-C (A7B-3): the shows behind the deck's new cards, read on a worker; *Add them* when some wait
        behind = QHBoxLayout()
        behind.setSpacing(_px(14))
        self.behind_line = _label("wizsub", "", self.controls, wrap=True)
        self.behind_line.setVisible(False)
        behind.addWidget(self.behind_line, 1)
        self.btn_behind = _button(S.BEHIND_ADD, S.BEHIND_ADD_TIP, self._add_behind, self.controls)
        self.btn_behind.setVisible(False)
        behind.addWidget(self.btn_behind, 0, Qt.AlignmentFlag.AlignTop)
        rows.addLayout(behind)
        self._behind_key = None           # (language, deck) last looked at
        self._behind = None               # its offer record
        self._behind_seq = 0              # the newest look (Disc-T1: an older one's late answer never applies)
        # --- end Michi-C
        rows.addWidget(style.separator(self.controls))
        later = QVBoxLayout()                            # the words above the three (beside them they were wider
        later.setSpacing(_px(6))                          # than the least window at Large text)
        later.addWidget(_label("wizlabel", S.LATER, self.controls, wrap=True))
        self.later = Channel(S.LATER_NAME, self.controls)
        for key in ("leave", "mark", "aside"):
            self.later.add(Choice(key, S.LATER_CHOICES[key], S.LATER_TIPS[key], self.later, small=True))
        self.later.setMaximumWidth(_px(430))              # (narrower only in a window narrower than it)
        later.addWidget(self.later, 0, Qt.AlignmentFlag.AlignLeft)
        self.later_line = _label("wizsub", "", self.controls, wrap=True)    # Fresh-U row 19: what the pick does
        later.addWidget(self.later_line)
        self.later.changed.connect(self._paint_later)
        rows.addLayout(later)
        self.box.addWidget(self.controls)
        self.box.addStretch(1)
        self._deck = None
        self._deck_key = None

    def load(self, answers):
        a = answers or {}
        self._keep_shown = bool(a.get("keep_in_order", True))
        self._keep_touched = False
        self.keep.switch.set_quiet(self._keep_shown)
        self.later.choose(a.get("later") if a.get("later") in S.LATER_CHOICES else "leave")
        self._paint_later()
        self._deck = a.get("deck") or None
        self._deck_key = None
        self._show()

    def _paint_later(self, *_key):
        """The line under *Cards for words not on your list*: what the chosen one does to those cards (Fresh-U row
        19: the three said it only in their hovers)."""
        text = S.LATER_LINES.get(self.later.value(), "")
        if self.later_line.text() != text:
            self.later_line.setText(text)

    def _deck_picked(self):
        self._deck = self.deck_box.currentText() or None
        self._look_behind()
        self._look_moves()

    # --- Fresh-U row 2: the switch after *Start fresh*, and what it moves ----------------------------------------- #
    def _keep_toggled(self, _on):
        self._keep_touched = True
        self._paint_moves()

    def _follow_known(self):
        """Untouched, the switch follows page 2's way (`setup_wizard.keeps_order`): off after *Start fresh* on a new
        profile — a fresh start never moves the cards of a deck already there — and *Recommended* only beside an on."""
        if self._keep_touched:
            return
        on = self.wiz.keeps_order(self._keep_shown)
        if self.keep.switch.isChecked() != on:
            self.keep.switch.set_quiet(on)
        _show(self.keep.rec, on or not self._keep_shown)

    def _look_moves(self):
        """The deck's new cards counted once per (language, deck) on a worker (`setup_wizard.new_cards`: Anki read
        only)."""
        deck = self.deck_box.currentText() or None
        key = (self.wiz.language, deck)
        if not deck or key == self._moves_key:
            self._paint_moves()
            return
        self._moves_key, self._moves_n = key, None
        self._paint_moves()
        count = getattr(self.wiz.api, "new_cards", None)
        if count is None:
            return
        settings = self.wiz._settings()

        def done(n):
            if self._moves_key == key:
                self._moves_n = n
                if n is None:
                    self._moves_key = None         # (Anki closed meanwhile: counted again when it answers)
                self._paint_moves()
        bridge.run_in_worker(count, thaw(settings), deck, then=self.wiz.alive(done),
                             failed=self.wiz.alive(lambda _info: done(None)))

    def _paint_moves(self):
        n, deck = self._moves_n, (self._moves_key or (None, None))[1]
        on = self.keep.switch.isChecked() and bool(n) and deck == (self.deck_box.currentText() or None)
        if on:
            _set_text(self.moves_line, _breakable(S.KEEP_ORDER_MOVES[0].format(deck=deck) if n == 1 else
                                                  S.KEEP_ORDER_MOVES[1].format(n=n, deck=deck)))
        _show(self.moves_line, on)

    # --- Michi-C (A7B-1…A7B-3): the shows behind the deck's new cards ------------------------------------------------- #
    def _look_behind(self):
        """Asked once per (language, deck) on a worker (`setup_wizard.backlog_shows`: Anki read only; the page's deck,
        not saved yet); the line says *Looking…* meanwhile. Nothing without 順 here or with Anki closed."""
        deck = self.deck_box.currentText() or None
        key = (self.wiz.language, deck)
        if not deck or key == self._behind_key:
            return
        self._behind_key, self._behind = key, None
        self._behind_seq += 1
        seq = self._behind_seq
        _set_text(self.behind_line, S.BEHIND_LOOKING)
        _show(self.behind_line, True)
        _show(self.btn_behind, False)
        language, settings, api = self.wiz.language, self.wiz._settings(), self.wiz.api

        def look():
            return api.backlog_shows(language, settings, deck)

        def done(record):
            if self._behind_seq == seq and self._behind_key == key:     # (two looks for one deck: the newer one's)
                self._behind = record
                if record is None:
                    self._behind_key = None        # (Anki closed meanwhile: asked again when it answers)
                self._paint_behind()
        bridge.run_in_worker(look, then=self.wiz.alive(done), failed=self.wiz.alive(lambda _info: done(None)))

    def _waiting_behind(self):
        return [s for s in (self._behind or {}).get("shows") or () if s.get("state") == "waiting" and s.get("ids")]

    def _paint_behind(self):
        from app.services import needs
        record = self._behind
        if not record:
            _show(self.behind_line, False)
            _show(self.btn_behind, False)
            return
        k = len(self._waiting_behind())
        found = any(s.get("state") != "away" for s in record.get("shows") or ())
        tail = ((S.BEHIND_WAIT[0] if k == 1 else S.BEHIND_WAIT[1].format(k=k)) if k else
                S.BEHIND_IN if found else S.BEHIND_NONE)
        _set_text(self.behind_line, f"{needs.backlog_head(record)} {tail}")
        _show(self.behind_line, True)
        _show(self.btn_behind, bool(k))

    def _add_behind(self):
        """*Add them*: `needs.give_shows`, the window's writer (one Undo) — the one add path *Needs you* uses too."""
        from app.qt import needs as qneeds
        waiting = self._waiting_behind()
        if qneeds.give_shows(self.wiz.shell, [i for s in waiting for i in s["ids"]], len(waiting),
                             self.wiz.language) is not None:
            _set_text(self.behind_line, S.BEHIND_ADDED)
            _show(self.btn_behind, False)
        else:                                       # (the window's bar is under the page: said here)
            _set_text(self.behind_line, S.BEHIND_NOT_ADDED)
    # --- end Michi-C

    def _decks(self):
        look = self.wiz.anki or {}
        return [name for name, _count in (look.get("decks") or [])]

    def _show(self):
        look = self.wiz.anki
        off = self.wiz.junban_off()
        _set_text(self.off_line, off or "")
        _show(self.off_line, bool(off))
        is_open = bool(look and look.get("open")) and not off
        _show(self.closed_part, not off and look is not None and not is_open)
        _show(self.when_open, not off and look is not None and not is_open)
        if look is not None and not look.get("open"):
            _say_closed(self.closed_line, self.closed_steps, look, self.closed_part.watch)
        _show(self.controls, is_open)
        _show(self.automation_line, is_open and not settings_manager.automation(self.wiz._settings()))
        self.picture.set_language(self.wiz.language)
        decks = self._decks()
        if self._deck and self._deck not in decks:
            decks.append(self._deck)                      # the saved deck stays chosen though this Anki lacks it (R2-3)
        if is_open and tuple(decks) != self._deck_key:
            self._deck_key = tuple(decks)
            self.deck_box.blockSignals(True)
            self.deck_box.clear()
            self.deck_box.addItems(decks)
            self.deck_box.blockSignals(False)
        if is_open:
            want = self._deck if self._deck in decks else next(
                (d for d in self.wiz.known_decks() if d in decks), decks[0] if decks else None)
            index = self.deck_box.findText(want) if want else -1
            if self.deck_box.currentIndex() != index:
                self.deck_box.blockSignals(True)
                self.deck_box.setCurrentIndex(index)
                self.deck_box.blockSignals(False)
            self._look_behind()
            self._look_moves()
        self.wiz.paint_footer()

    def answers(self):
        return {"keep_in_order": self.keep.switch.isChecked(), "deck": self.deck_box.currentText() or None,
                "later": self.later.value() or "leave"}

    def next_offered(self):
        """Kantan-B1 (A2, the walk's dead end: Anki closed left only a small *Skip*): once Anki was looked for, *Next*
        stays — with Anki closed it goes on as *Skip* does (`next_skips`: nothing written)."""
        return self.wiz.anki is not None and not self.wiz.junban_off()

    def next_skips(self):
        look = self.wiz.anki
        return not (look and look.get("open"))

    def entered(self):
        if not self.wiz.junban_off() and (self.wiz.anki is None or not self.wiz.anki.get("open")):
            self.wiz.look_anki()
        self._behind_key = None            # looked at again: page 3's reading may have taken shows in since
        self._moves_key = None             # … and its new cards counted again (cards made or studied meanwhile)
        self._follow_known()
        self._show()

    def anki_changed(self):
        self._show()

    def language_changed(self, language):
        self._deck_key = None
        self._show()


class CardsPage(_Page):
    id = "cards"

    def __init__(self, wiz):
        super().__init__(wiz, S.CARDS_TITLE, S.CARDS_LINE)
        self._say_language(wiz.language)
        self.picture = MinePicture(wiz.language, self)
        self.box.addWidget(self.picture)
        self.box.addSpacing(_px(12))
        state = QHBoxLayout()
        state.setSpacing(_px(12))
        self.dot = Dot("", self)
        self.dot.setFixedWidth(_px(14))
        state.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        # the words take the row's whole width and wrap (a fix's sentence and its steps run long: they were squeezed
        # beside the buttons into one line's height, Sonic's first try); the buttons go under them; steps by hand
        # (a fix that leads with the update, or ends in a file to pick) go last, the path on its own line, copyable
        words = QVBoxLayout()
        words.setSpacing(_px(2))
        self.head = QHBoxLayout()
        self.head.setSpacing(_px(10))
        self.name = _label("wizlabel", S.MINER_LOOKING, self, wrap=True)
        self.head.addWidget(self.name, 1)
        self.rec = _label("wizrec", S.RECOMMENDED, self)
        self.head.addWidget(self.rec)
        self.head.addStretch(0)
        words.addLayout(self.head)
        self.sub = _label("wizsub", "", self, wrap=True)
        words.addWidget(self.sub)
        self.acts = QWidget(self)                         # the buttons, wrapping to a second line when narrow
        acts_box = QVBoxLayout(self.acts)
        acts_box.setContentsMargins(0, _px(6), 0, 0)
        acts = FlowLayout(None, _px(12))
        acts_box.addLayout(acts)
        self.btn_install = qpress.room(_button(S.INSTALL, S.INSTALL_TIP, self.wiz.install_miner, self.acts))
        acts.addWidget(self.btn_install)
        self.btn_setup = qpress.room(_button(S.FINISH_SETUP, S.FINISH_SETUP_TIP, self.wiz.finish_miner_setup,
                                             self.acts))        # A4M1-2: Anki Miner's own setup, run by Surasura
        acts.addWidget(self.btn_setup)
        self.btn_open = qpress.room(_button(S.OPEN_MINER, S.OPEN_MINER_TIP, self.wiz.open_miner_window,
                                            self.acts))         # AM-DICT: the learner's own dictionaries, its window's
        acts.addWidget(self.btn_open)
        self.btn_check = qpress.room(_button(S.CHECK_AGAIN, S.MINER_CHECK_TIP,
                                             lambda: self.wiz.look_miner(self.btn_check), self.acts))
        acts.addWidget(self.btn_check)
        self.btn_star = qpress.room(_button(f"{S.STAR}  {S.STAR_ASK} {S.STAR_LINK}", S.STAR_TIP,
                                            lambda: self.wiz.open_star(self.btn_star), self.acts, name="wizstar"),
                                    end=True)
        acts.addWidget(self.btn_star)
        # A4M1-2b: what Surasura can't tell from your settings — the deck, the note type Anki Miner fills — chosen
        # here, never in Anki Miner's window; shown after a *Finish its setup* that asked (`show_ask`)
        self.ask_part = QWidget(self)
        ask = QVBoxLayout(self.ask_part)
        ask.setContentsMargins(0, _px(8), 0, 0)
        ask.setSpacing(_px(6))
        self.ask_line = _label("wizsub", "", self.ask_part, wrap=True)
        ask.addWidget(self.ask_line)
        self.deck_row, self.ask_deck = _choice_row(S.MINER_DECK, S.MINER_DECK_TIP, self.ask_part)
        ask.addWidget(self.deck_row)
        self.note_row, self.ask_note = _choice_row(S.MINER_NOTE_TYPE, S.MINER_NOTE_TYPE_TIP, self.ask_part)
        ask.addWidget(self.note_row)
        # Zh-C (Sonic: "use his card although they may have their own so they can map it"): Chinese offers Anki Miner
        # Note first — its page when Anki lacks it — and a note type of your own is mapped here, field by field
        self.get_note = qpress.room(_button(S.GET_AM_NOTE, S.GET_AM_NOTE_TIP, self._get_note, self.ask_part))
        self.get_note_url = None
        self.get_note.setVisible(False)
        ask.addWidget(self.get_note, 0, Qt.AlignmentFlag.AlignLeft)
        self.map_part = QWidget(self.ask_part)
        grid = QGridLayout(self.map_part)
        grid.setContentsMargins(0, _px(4), 0, 0)
        grid.setHorizontalSpacing(_px(14))
        grid.setVerticalSpacing(_px(4))
        grid.addWidget(_label("wizlabel", S.MAP_ROLES["word"], self.map_part), 0, 0)
        self.map_word = _label("wizsub", "", self.map_part)
        self.map_word.setToolTip(S.MAP_WORD_TIP)
        grid.addWidget(self.map_word, 0, 1)
        self.map_boxes, self.map_note = {}, None
        from app.connect import miner_settings          # standard library only
        for i, role in enumerate(miner_settings.MAPPED["zh"], 1):
            grid.addWidget(_label("wizlabel", S.MAP_ROLES.get(role, role), self.map_part), i, 0)
            box = _Combo(self.map_part)
            box.setToolTip(S.MAP_ROLE_TIPS.get(role, S.MAP_ROLE_TIP))
            box.setAccessibleName(S.MAP_ROLES.get(role, role))
            box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            box.setMinimumWidth(_px(150))
            grid.addWidget(box, i, 1)
            self.map_boxes[role] = box
        grid.setColumnStretch(2, 1)
        self.map_part.setVisible(False)
        ask.addWidget(self.map_part)
        self.ask_note.currentIndexChanged.connect(self._note_picked)
        self.ask_part.setVisible(False)
        words.addWidget(self.ask_part)
        words.addWidget(self.acts)
        self.steps = _label("wizsub", "", self, wrap=True)
        self.steps.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.steps.setContentsMargins(0, _px(10), 0, 0)
        self.steps.setVisible(False)
        words.addWidget(self.steps)
        path_row = QHBoxLayout()
        path_row.setContentsMargins(0, _px(4), 0, 0)
        path_row.setSpacing(_px(10))
        # the path whole, wrapping at its backslashes; never mouse-selected (the breaks drawn there would be copied
        # with it): *Copy path* copies it as it is
        self.path = _label("wizpath", "", self, wrap=True)
        self.path.setAccessibleName(S.PATH_NAME)
        self.path.setToolTip(S.PATH_NAME)
        self.path_text = ""
        f = self.path.font()
        f.setFamilies(list(theme.path_font_families(wiz.language)))           # a path's ¥ is a backslash again
        self.path.setFont(f)
        self.path.setVisible(False)
        path_row.addWidget(self.path, 1)
        self.btn_copy = _button(S.COPY_PATH, S.COPY_PATH_TIP, self._copy_path, self)
        self.btn_copy.setVisible(False)
        path_row.addWidget(self.btn_copy, 0, Qt.AlignmentFlag.AlignTop)
        words.addLayout(path_row)
        state.addLayout(words, 1)
        self.make = Switch(S.MINER_READY, S.MINER_READY_TIP, self)
        state.addWidget(self.make, 0, Qt.AlignmentFlag.AlignVCenter)
        self.box.addLayout(state)
        # *Open Anki when Surasura opens* is Connect's (P4.1 row 4.1.1, alpha 3 IK-4): shown and saved only while
        # *Make cards for me* is shown and on — as Settings shows it only with Connect on
        self.open_anki = SwitchRow(S.OPEN_ANKI, S.OPEN_ANKI_LINE, S.OPEN_ANKI_TIP, self)
        self.box.addWidget(self.open_anki)
        self.make.toggled.connect(lambda _on: self._show_open_anki())
        dots = QHBoxLayout()
        dots.setSpacing(_px(20))
        self.dots = [Dot(name, self) for name in S.DOTS]
        for d in self.dots:
            dots.addWidget(d)
        dots.addStretch(1)
        self.box.addLayout(dots)
        loading = QHBoxLayout()
        loading.setSpacing(_px(12))
        self.progress = QProgressBar(self)
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName(S.DOWNLOADING_NAME)
        loading.addWidget(self.progress, 1)
        self.progress_line = _label("wizsub", "", self)
        loading.addWidget(self.progress_line)
        self.btn_cancel = qpress.room(_button(S.CANCEL_DOWNLOAD, S.CANCEL_DOWNLOAD_TIP, self.wiz.cancel_install,
                                              self))
        loading.addWidget(self.btn_cancel)
        self.loading = QWidget(self)
        self.loading.setLayout(loading)
        self.loading.setVisible(False)
        self.box.addWidget(self.loading)
        self.busy_line = _label("wizsub", S.INSTALL_BUSY, self, wrap=True)
        self.busy_line.setVisible(False)
        self.box.addWidget(self.busy_line)
        star = QHBoxLayout()
        self.star_quiet = qpress.room(_button(f"{S.STAR}  {S.STAR_ASK} {S.STAR_LINK}", S.STAR_TIP,
                                              lambda: self.wiz.open_star(self.star_quiet), self, name="wizlink"),
                                      end=True)
        star.addWidget(self.star_quiet)
        star.addStretch(1)
        self.box.addLayout(star)
        self.box.addStretch(1)
        self._wanted = True
        self.look = None
        self._paint(None)

    def load(self, answers):
        self._wanted = bool((answers or {}).get("make_cards", True))
        self.make.set_quiet(self._wanted)
        self.open_anki.switch.set_quiet(bool((answers or {}).get("open_anki", False)))
        self._show_open_anki()

    def ready(self):
        return bool(self.look) and self.look.get("state") == "ready"

    def offered(self):
        """Whether *Make cards for me* is shown: the shared rule's *ready* answer (`services.tools_found`, WZ-4: on by
        default once Anki Miner is ready; Settings and *Needs you* ask its *installed* answer)."""
        return bool(self.look) and tools_found.make_cards_shown(tools_found.miner_level(self.look.get("state")),
                                                                ready=True)

    def answers(self):
        """The switch's answer; None while it isn't shown (a False would turn Connect off on *Set up again*)."""
        return {"make_cards": self.make.isChecked() if self.offered() else None,
                "open_anki": self.open_anki.switch.isChecked() if self._open_anki_shown() else None}

    def kept(self):
        return {"make_cards": self.make.isChecked(),      # the switches as left, shown or not (a language switch)
                "open_anki": self.open_anki.switch.isChecked()}

    def _open_anki_shown(self):
        return self.offered() and self.make.isChecked()

    def _show_open_anki(self):
        _show(self.open_anki, self._open_anki_shown())

    def show_progress(self, done, total):
        """The download's progress with *Cancel* (None, None: it ended; *Cancel* leaves once every byte is in: his
        installer opens then, and the route no longer looks at it). Repainted only when a tenth of a percent moved."""
        running = done is not None
        _show(self.loading, running)                      # (*Install* never greyed: its arc turns, round 8 row 45)
        if not running:
            return
        _show(self.btn_cancel, not total or done < total)
        value = round(1000 * done / total) if total else 0
        if self.progress.value() != value:
            self.progress.setValue(value)
            _set_text(self.progress_line, S.DOWNLOADING.format(mb=done / 1048576, of=(total or 0) / 1048576))

    def show_busy(self, busy):
        _show(self.busy_line, busy)

    def entered(self):
        self.wiz.look_miner()

    def show_look(self, look):
        self.look = look
        self._paint(look)

    def _paint(self, look):
        state = (look or {}).get("state")
        fix = (look or {}).get("fix") or None
        ready = state == "ready"
        if look is None:
            name, sub, dot = S.MINER_LOOKING, "", "off"
        elif ready:
            name = S.MINER_READY
            sub = S.MINER_READY_LINE.format(version=look.get("version") or "")
            dot = "ok"
        elif state == "missing":
            name, sub, dot = S.MINER_MISSING, S.MINER_MISSING_LINE, "off"
        else:                                             # too-old · needs-setup: only you can fix it
            name = (fix or {}).get("say") or S.MINER_MISSING
            sub = (fix or {}).get("do") or ""
            dot = "warn"
        update = bool((fix or {}).get("update")) and not ready      # Surasura's update is the fix: its button
        sub, path = _split_path(sub)
        by_hand = bool(path)                              # the steps go under the buttons, the path on its own line
        if update and path:                               # before 3.7: the update first (option A), its profile by hand
            version = str((look or {}).get("version") or "").strip()     # Fresh-U row 8: the one found, named
            name = S.MINER_UPDATE_FIRST_HAVE.format(version=version) if version else S.MINER_UPDATE_FIRST
            sub = f"{S.MINER_BY_HAND}\n{sub}" if sub else ""
        _set_text(self.name, _breakable(name))            # (neither is selected: a path in them may break)
        _set_text(self.sub, "" if by_hand else _breakable(sub))
        _show(self.sub, bool(sub) and not by_hand)
        _set_text(self.steps, sub if by_hand else "")
        _show(self.steps, bool(sub) and by_hand)
        self.path_text = path
        _set_text(self.path, _breakable(path))
        self.path.setAccessibleDescription(path)          # a reader hears the path, not its break marks
        _show(self.path, bool(path))
        _show(self.btn_copy, bool(path))
        self.head.setStretchFactor(self.name, 0 if ready else 1)     # *Recommended* beside the name, not far right
        self.dot.set_state(dot, S.MINER_FIX_TIP if dot == "warn" else "")
        _show(self.rec, ready)
        _show(self.make, self.offered())                  # absent unless Anki Miner is ready (WZ-4)
        self._show_open_anki()
        _show(self.btn_star, look is not None and not ready)
        _show(self.star_quiet, ready)                     # the star line stays, quieter, once it's ready
        _show(self.btn_install, state in ("missing", "too-old") or update)
        older = state == "too-old" or update
        text, tip = (S.UPDATE_MINER, S.UPDATE_MINER_TIP) if older else (S.INSTALL, S.INSTALL_TIP)
        if self.btn_install.text() != text or self.btn_install.toolTip() != tip:      # only what changed (S19)
            self.btn_install.setText(text)
            self.btn_install.setToolTip(tip)
            self.btn_install.setAccessibleName(text)
        _show(self.btn_setup, bool((fix or {}).get("setup")) and not ready and not update and not self.wiz.setup_failed)
        if ready or not (fix or {}).get("setup"):
            self.show_ask(None)                           # nothing left to choose
        _show(self.btn_check, look is not None and not ready and (state != "missing" or self.wiz.install_opened))
        _show(self.btn_open, bool((fix or {}).get("reimport")) and not ready)
        _show(self.acts, any(not b.isHidden() for b in (self.btn_install, self.btn_setup, self.btn_check, self.btn_open,
                                                        self.btn_star)))
        dots = (look or {}).get("dots") or []
        for i, d in enumerate(self.dots):
            _name, st, tip = dots[i] if i < len(dots) else (None, "off", "")
            d.set_state(st, tip or S.DOT_NAME.format(name=d.name, state=S.DOT_STATE.get(st, S.DOT_STATE["off"])))
        self.wiz.paint_footer()

    def show_ask(self, asked):
        """A4M1-2b: the deck or the note type *Finish its setup* asked for (`miner_settings.plan`'s choices, Surasura's
        own first and chosen), else None: hidden."""
        asked = asked or {}
        decks, notes, new = asked.get("deck"), asked.get("note_type"), asked.get("new")
        for row, box, items in ((self.deck_row, self.ask_deck, decks), (self.note_row, self.ask_note, notes)):
            if items:
                box.clear()
                for i in items:                           # choice 86: a deck Anki lacks yet is named as new
                    box.addItem(S.MINER_NEW_DECK.format(deck=i) if box is self.ask_deck and new and i == new
                                else str(i), str(i))
                box.setCurrentIndex(0)
            _show(row, bool(items))
        mapping = asked.get("why") == "map"
        line = (S.MINER_ASK_FIELDS.format(note=asked.get("note") or "") if asked.get("why") == "fields"
                else " ".join(filter(None, (S.MAP_PROBLEMS.get(asked.get("problem"), ""),
                                            S.MINER_ASK_MAP.format(note=asked.get("note") or "")))) if mapping
                else S.MINER_ASK_NEW_DECK if decks and new else S.MINER_ASK_DECK if decks
                else S.MINER_ASK_NOTE_ZH if notes and asked.get("get") else S.MINER_ASK_NOTE if notes else "")
        _set_text(self.ask_line, line)
        self.get_note_url = asked.get("get") if notes else None
        _show(self.get_note, bool(self.get_note_url))
        self._show_map(asked if mapping else None)
        _show(self.ask_part, bool(decks or notes))

    def _show_map(self, asked):
        """Zh-C: the note type's fields, each role's menu at the proposal (or the learner's map back), for `asked`'s
        note type; None: hidden."""
        self.map_note = (asked or {}).get("note")
        if asked:
            fields = [str(f) for f in asked.get("note_fields") or ()]
            _set_text(self.map_word, fields[0] if fields else "")
            for role, box in self.map_boxes.items():
                box.clear()
                box.addItem(S.MAP_NONE, "")
                for f in fields[1:]:
                    box.addItem(f, f)
                at = box.findData(str((asked.get("map") or {}).get(role) or ""))
                box.setCurrentIndex(max(at, 0))
        _show(self.map_part, bool(asked))

    def _note_picked(self, _index):
        """Another note type picked while a map shows: the map was for the one asked (the next press asks again)."""
        if self.map_note is not None:
            _show(self.map_part, self.ask_note.currentData() == self.map_note)

    def _get_note(self):
        """*Get Anki Miner Note…*: its release page in the browser, on a worker (`press.open`)."""
        if self.get_note_url:
            qpress.open(self.wiz, self.get_note_url, control=self.get_note)

    def chosen(self):
        """What the learner picked in the asked rows -> {"deck", "note_type"} (None where not asked), or None."""
        if self.ask_part.isHidden():
            return None
        out = {"deck": self.ask_deck.currentData() or None if not self.deck_row.isHidden() else None,
               "note_type": self.ask_note.currentData() or None if not self.note_row.isHidden() else None}
        if not self.map_part.isHidden() and out["note_type"] == self.map_note:     # Zh-C: the learner's map
            out["fields"] = {role: box.currentData() or "" for role, box in self.map_boxes.items()}
        return out

    def _copy_path(self):
        QApplication.clipboard().setText(self.path_text)
        self.wiz.say(S.PATH_COPIED)

    def _say_language(self, language):
        """The cards' line, in the page's language (Chinese cards since Zh-C: their own line, with pinyin)."""
        _set_text(self.line, S.CARDS_LINE_ZH if language == "zh" else S.CARDS_LINE)

    def language_changed(self, language):
        self._say_language(language)
        self.picture.set_language(language)
        f = self.path.font()
        f.setFamilies(list(theme.path_font_families(language)))
        self.path.setFont(f)
        self.look = None
        self.show_ask(None)
        self._paint(None)


class LevelPage(_Page):
    id = "level"

    def __init__(self, wiz):
        super().__init__(wiz, S.LEVEL_TITLE, S.LEVEL_LINE)
        head = QHBoxLayout()
        head.addWidget(_label("wizgroup", S.LEVEL, self))
        head.addStretch(1)
        head.addWidget(_label("wizlabel", S.AUTOMATIC, self))
        self.auto = Switch(S.AUTOMATIC, S.AUTOMATIC_TIP, self)
        self.auto.toggled.connect(self._auto_toggled)
        head.addWidget(self.auto)
        head.addWidget(_label("wizrec", S.RECOMMENDED, self))
        self.box.addLayout(head)
        self.slider = LevelSlider(self)
        self.slider.moved.connect(self._moved)
        self.box.addWidget(self.slider)
        self.box.addSpacing(_px(14))
        numbers = QHBoxLayout()
        numbers.setSpacing(_px(56))
        self.big = {}
        for key, sub in (("words", S.WORDS), ("coverage", S.COVERAGE), ("every", S.EVERY)):
            col = QVBoxLayout()
            col.setSpacing(0)
            big = _label("wizbig", S.NONE_YET, self)
            col.addWidget(big)
            col.addWidget(_label("wizbigsub", sub, self, wrap=True))
            numbers.addLayout(col)
            self.big[key] = big
        numbers.addStretch(1)
        numbers.setContentsMargins(0, 0, 0, 0)
        self.numbers_part = QWidget(self)
        self.numbers_part.setLayout(numbers)
        self.box.addWidget(self.numbers_part)
        self.counting = _label("wizsub", S.COUNTING, self, wrap=True)
        self.box.addWidget(self.counting)
        self.box.addStretch(1)
        discord = QHBoxLayout()                           # 3.0: one small line, the last page's (a link)
        self.discord = qpress.room(_button(S.DISCORD, S.DISCORD_TIP, lambda: wiz.open_discord(self.discord), self,
                                           name="wizlink"), end=True)
        discord.addWidget(self.discord)
        discord.addStretch(1)
        self.box.addLayout(discord)
        self.numbers = None
        self.reading = None                 # Kantan-B1: the files the indexer reads while counting (None: not reading)
        self._band = None                   # the band the user moved to (None: Automatic's)
        self._shown = None
        self.number_paints = 0
        _show(self.numbers_part, False)

    def load(self, answers):
        a = answers or {}
        self.auto.set_quiet(bool(a.get("automatic", True)))
        self._band = a.get("band") or None
        self._paint()

    def answers(self):
        automatic = self.auto.isChecked()
        band = None
        if not automatic:
            bands = (self.numbers or {}).get("bands") or []
            band = bands[self.slider.index] if bands and 0 <= self.slider.index < len(bands) else self._band
        return {"automatic": automatic, "band": band}

    def entered(self):
        if (self.numbers or {}).get("empty"):             # (that answer is the last visit's: asked again now)
            self.show_numbers(None)
        self.wiz.read_numbers(fresh=True)
        self.wiz.read_start_offered()

    def show_numbers(self, numbers, reading=None):
        """`reading` (Kantan-B1): how many files the indexer reads while nothing is counted yet (None: not reading)."""
        self.numbers, self.reading = numbers, reading
        self._paint()
        self.wiz.paint_footer()                           # (*Add a title* in *Generate*'s place, or back)

    def counted(self):
        """The numbers are in (bands to show): not while counting, nor for a library with nothing in it."""
        return bool((self.numbers or {}).get("bands"))

    def _auto_toggled(self, on):
        if on:
            self._band = None
        else:
            bands = (self.numbers or {}).get("bands") or []
            if bands and self.slider.index < len(bands):
                self._band = bands[self.slider.index]
        self._paint()

    def _moved(self, index):
        bands = (self.numbers or {}).get("bands") or []
        if index < len(bands):
            self._band = bands[index]
        if self.auto.isChecked():
            self.auto.setChecked(False)                   # moving the gem picks one yourself (the pop's rule)
        self._paint()

    def _band_now(self):
        n = self.numbers or {}
        bands = n.get("bands") or []
        if self.auto.isChecked() or self._band not in bands:
            for band in (n.get("auto_band") if self.auto.isChecked() else None, n.get("chosen")):
                if band in bands:
                    return band
            return bands[0] if bands else None
        return self._band

    def _paint(self):
        n = self.numbers
        counted = self.counted()
        if not counted:                                   # Disc-T1: nothing to count is said, never *Counting* for
            empty = None if self.wiz.fetching is not None else (n or {}).get("empty")  # good (YouTube's videos coming:
            # still); Kantan-B1 (A2): while the indexer reads, how many files it reads
            counting = _count(S.READING_FILES, self.reading) if self.reading else S.COUNTING
            _set_text(self.counting, {"library": S.NO_SHOWS, "arrivals": S.NO_SORTED}.get(empty, counting))
        _show(self.counting, not counted)
        _show(self.numbers_part, counted)
        if not counted:
            return
        bands = list(n.get("bands") or [])
        band = self._band_now()
        self.slider.set_bands(bands, bands.index(band) if band in bands else 0)
        words, coverage, every = (number_for(n, k, band) for k in ("words", "coverage", "every_hours"))
        shown = (words, coverage, every)
        if shown == self._shown:
            return
        self._shown = shown
        self.number_paints += 1
        _set_text(self.big["words"], S.WORDS_N.format(n=words) if isinstance(words, (int, float)) else S.NONE_YET)
        _set_text(self.big["coverage"], S.COVERAGE_N.format(pct=coverage) if isinstance(coverage, (int, float))
                  else S.NONE_YET)
        if isinstance(every, (int, float)):
            from app.qt import settings_live              # the level's readout in Settings: the same figure
            text = (S.EVERY_N.format(h=settings_live._hours(every)) if every >= 1
                    else S.EVERY_MIN.format(m=max(1, round(every * 60))))
        else:
            text = S.NONE_YET
        _set_text(self.big["every"], text)
        from app.services import view_rows
        tone = view_rows.pct_tone(coverage if isinstance(coverage, (int, float)) else None)
        if self.big["coverage"].property("tone") != tone:
            self.big["coverage"].setProperty("tone", tone)
            self.big["coverage"].style().unpolish(self.big["coverage"])
            self.big["coverage"].style().polish(self.big["coverage"])

    def language_changed(self, language):
        self.numbers, self.reading, self._shown = None, None, None
        self._paint()


@lru_cache(maxsize=None)
def _stone(state, seed, sparkle=False):
    """A stone's display list (the window's own stones, `app/stone_shapes.py`) and its box -> (ops, (x0, y0, x1, y1));
    `sparkle`: pre-studied's add over it (the journey's mark)."""
    from app import stone_shapes
    ops = list(stone_shapes.stone_ops(state, "sapphire", seed))
    if sparkle:
        ops += stone_shapes.pre_ops(state, seed)
    pts = [pt for op in ops if op[0] == "fill" for pt in op[1]]
    xs, ys = [pt[0] for pt in pts], [pt[1] for pt in pts]
    return tuple(ops), (min(xs), min(ys), max(xs), max(ys))


class StartChoice(Choice):
    """One start of *Your start* (ONB-1): its stones (the episodes it covers, in Anki's blue; the rest as rock), the
    days it lasts at the daily pace (*counting* while the list is made), its name and its two lines."""

    STONES = {"small": (8, 3, False), "full": (20, 20, False), "prestudied": (8, 2, True)}   # (shown, lit, sparkle)

    def __init__(self, key, parent=None):
        super().__init__(key, S.START_NAMES[key], S.START_TIPS[key], parent, recommended=key == "full")
        self.big = self.unit = ""
        self.lines = ("", "")

    def sizeHint(self):
        return QSize(_px(300), _px(300))

    def needed_width(self):
        title = QFontMetricsF(_font("body", 600)).horizontalAdvance(self.title)
        if self.recommended:
            rec = _font("eyebrow")
            rec.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 110)
            title += _px(12) + QFontMetricsF(rec).horizontalAdvance(S.RECOMMENDED)
        sub = QFontMetricsF(_font("row-sub"))
        return math.ceil(2 * _px(26) + max([title] + [sub.horizontalAdvance(x) for x in self.lines])) + 1

    def set_numbers(self, big, unit, lines):
        """The big figure (days, or empty while counting), its unit and the two lines — repainted only on a change."""
        new = (big, unit, tuple(lines))
        if new != (self.big, self.unit, self.lines):
            self.big, self.unit, self.lines = new
            self.updateGeometry()
            if self.channel is not None:
                self.channel.updateGeometry()
                self.channel.fit()
            self.update()

    def paintEvent(self, _event):
        from app.qt import stones
        self.paints += 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        self._paint_ground(p)
        pad = _px(26)
        shown, lit, sparkle = self.STONES[self.key]
        step = min(_px(34), (self.width() - 2 * pad) / max(1, shown))
        for i in range(shown):                            # the stones: one an episode, Anki's blue where cards come
            ops, (x0, y0, x1, y1) = _stone("raw" if i < lit else "rock", 1 + i % 8, sparkle and i < lit)
            k = min(step * 0.8 / max(1e-6, x1 - x0), _px(26) / max(1e-6, y1 - y0))
            p.save()
            p.translate(pad + i * step - x0 * k, _px(70) - (y0 + y1) / 2 * k)
            p.scale(k, k)
            stones.paint_ops(p, ops)
            p.restore()
        base = self.height() - _px(118)
        if self.key == "prestudied":                      # no count: it goes at the learner's own pace
            star = _font("first-run-heading", 400, 0.6)
            p.setFont(star)
            p.setPen(_c("accent"))
            p.drawText(QPointF(pad, base), "✦")
            x = pad + QFontMetricsF(star).horizontalAdvance("✦") + _px(12)
        else:
            big = _font("first-run-heading", 600, 0.9)
            p.setFont(big)
            p.setPen(_c("ink") if self.big else _c("ink-faint"))
            text = self.big or "· · ·"
            p.drawText(QPointF(pad, base), text)
            x = pad + QFontMetricsF(big).horizontalAdvance(text) + _px(10)
        p.setFont(_font("row-sub"))
        p.setPen(_c("ink-dim"))
        p.drawText(QPointF(x, base), self.unit)
        title_font = _font("body", 600)
        y = base + _px(40)
        p.setFont(title_font)
        p.setPen(_c("ink"))
        p.drawText(QPointF(pad, y), self.title)
        if self.recommended:
            rec = _font("eyebrow")
            rec.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 110)
            p.setFont(rec)
            p.setPen(_c("accent"))
            p.drawText(QPointF(pad + QFontMetricsF(title_font).horizontalAdvance(self.title) + _px(12), y - _px(1)),
                       S.RECOMMENDED)
        p.setFont(_font("row-sub", 400, 1.0, theme.font_families(getattr(self.channel, "language", None) or "ja")))
        p.setPen(_c("ink-dim"))
        for n, line in enumerate(self.lines):
            if line:
                p.drawText(QPointF(pad, y + _px(30) * (n + 1)), scrub.shown(line))     # (a title: scrubbed in shots)
        if self.isChecked():
            self._paint_vein(p, self.height() - _px(14), pad - _px(4), self.width() - pad)
        if self.hasFocus() and self._keyed:
            _ring(p, self.rect())
        p.end()


def start_words(key, numbers, cap):
    """Pure: one start's (big figure, unit, (line 1, line 2)) from `setup_wizard.start_numbers`' answer."""
    n = (numbers or {}).get(key) or {}
    if key == "prestudied":
        return "", S.START_PACE_WORD, (S.START_PRE_LINE, S.START_PRE_LINE_2)
    days, cards = n.get("days"), n.get("cards")
    big = str(days) if isinstance(days, int) else ""
    unit = (S.START_DAY if days == 1 else S.START_DAYS) if big else S.START_COUNTING
    wait = S.START_CARDS.format(n=cards, cap=cap) if isinstance(cards, int) else S.START_WAIT.format(cap=cap)
    if key == "small":
        labels = (numbers or {}).get("top_labels") or ()
        show = (numbers or {}).get("top") or ""
        if show and labels:
            first = S.START_SHOW_EPS.format(show=show, first=labels[0], last=labels[-1]) if len(labels) > 1 else \
                S.START_SHOW_EP.format(show=show, first=labels[0])
        else:
            first = S.START_NEXT_N.format(n=n.get("episodes") or 3)
        return big, unit, (first, wait)
    titles = n.get("titles") or 0
    first = S.START_NEXT_N.format(n=n.get("episodes") or 20)
    if titles:
        first = S.START_NEXT_EPS.format(eps=first, titles=S.START_TITLES.get(titles) or S.START_TITLES_N.format(n=titles))
    return big, unit, (first, wait)


WATCH_SEARCH_MS = 200                                     # the search box asks once typing pauses this long
WATCH_TILE_W, WATCH_COVER_H = 112, 158                    # a show's tile (× the text size): its width, its cover's height


class ShowTile(Choice):
    """ONB-3: one show on *Watching now* — its cover through the window's one door (`covers.pixmap_for`: its own picture
    once decoded, the generated one meanwhile; the read finds the covers before the words, so they are mostly there),
    its title and its line under it (each cut with … to the tile), the ring and the vein on the chosen one."""

    def __init__(self, key, tip, parent=None):
        super().__init__(key, S.WATCH_CHOICE_NAME, tip, parent)     # (named while hidden: its show's title later)
        self.cover = None
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_show(self, key, row):
        """The tile shows `row` (a New arrivals row): repainted only when what it shows changed."""
        self.key = key
        title = getattr(row, "cover_title", None) or row.title
        shown = (title, row.line or row.media_word or "", getattr(row, "cover", None))
        if shown != (self.title, self.line, self.cover):
            self.title, self.line, self.cover = shown
            self.setText(title)
            self.setAccessibleName(title)
            self.update()

    def sizeHint(self):
        return QSize(_px(WATCH_TILE_W), _px(WATCH_COVER_H + 62))

    def minimumSizeHint(self):
        return self.sizeHint()

    def needed_width(self):
        return self.sizeHint().width()

    def paintEvent(self, _event):
        from app.qt import covers as qcovers
        self.paints += 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w, high = self.width(), _px(WATCH_COVER_H)
        pix = qcovers.pixmap_for(self.cover, self.title, w, high, self.devicePixelRatioF() or 1.0, "tile",
                                 on_ready=self._ready)
        if pix is not None and not pix.isNull():
            p.drawPixmap(0, 0, pix)
        chosen = self.isChecked()
        if chosen:
            p.setPen(QPen(_c("accent"), _px(2)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(_px(1), _px(1), w - _px(2), high - _px(2)), _px(6), _px(6))
        title_font = _font("body", 600)
        fm = QFontMetricsF(title_font)
        base = high + _px(10) + fm.ascent()
        p.setFont(title_font)
        p.setPen(_c("ink") if chosen else _c("ink-dim"))
        p.drawText(QPointF(0, base), fm.elidedText(scrub.shown(self.title), Qt.TextElideMode.ElideRight, w))
        if self.line:
            sub = _font("row-sub")
            sfm = QFontMetricsF(sub)
            p.setFont(sub)
            p.setPen(_c("ink-dim"))
            p.drawText(QPointF(0, base + fm.descent() + _px(6) + sfm.ascent()),
                       sfm.elidedText(scrub.shown(self.line), Qt.TextElideMode.ElideRight, w))
        if chosen:
            self._paint_vein(p, self.height() - _px(4), 0, w)
        if self.hasFocus() and self._keyed:
            _ring(p, self.rect())
        p.end()

    def _ready(self):
        if not sip.isdeleted(self):
            self.update()


class WatchingPage(_Page):
    """ONB-3's *What are you watching right now?* — before the sort (Sonic ~13:4x): his shows newest first by their
    files' dates (`setup_wizard.watching_rows`, ≤ 8 on a worker), the newest pre-picked, a search box for the rest
    (`watching_search`), *None of these*; *I'm on* an episode marks the ones before it watched. Its *Next* places
    the pick through New arrivals' own call (the wizard's `_watch`); the page decides nothing."""
    id = "watching"
    NONE = ""

    def __init__(self, wiz):
        super().__init__(wiz, "")
        from app.qt.settings_controls import Select, TextField
        from app.qt.tooltip import AboutMark, FitTitle
        from app.services.setup_wizard import WATCHING_SHOWN
        self.title.hide()                                 # the title with its ? after it (no subtitle: Qt guide §3)
        words = QHBoxLayout()
        words.setSpacing(_px(10))
        self.heading = FitTitle(S.WATCH_TITLE, self)
        self.heading.setObjectName("wiztitle")
        self.heading.setWordWrap(True)
        words.addWidget(self.heading, 1000, Qt.AlignmentFlag.AlignVCenter)
        self.about = AboutMark(strings.HELP_MARK, self)
        self.about.set_about(S.WATCH_ABOUT_NAME, S.WATCH_ABOUT)
        words.addWidget(self.about, 0, Qt.AlignmentFlag.AlignVCenter)
        words.addStretch(1)
        self.box.insertLayout(0, words)
        self.search = TextField(placeholder=S.WATCH_SEARCH, tooltip=S.WATCH_SEARCH_TIP, name=S.WATCH_SEARCH,
                                parent=self)
        self.search.edit.textEdited.connect(self._typed)
        self.box.addWidget(self.search, 0, Qt.AlignmentFlag.AlignLeft)
        self.channel = Channel(S.WATCH_CHOICE_NAME, self, gap=_px(14))
        self.channel.row.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.tiles = [self.channel.add(ShowTile(f"slot{n}", S.WATCH_TILE_TIP.format(title=S.WATCH_CHOICE_NAME),
                                                self.channel)) for n in range(WATCHING_SHOWN)]
        for tile in self.tiles:                           # (named while hidden too: the wiring walk reads them all)
            tile.setAccessibleName(S.WATCH_CHOICE_NAME)
        self.none = self.channel.add(Choice(self.NONE, S.WATCH_NONE, S.WATCH_NONE_TIP, self.channel, small=True))
        self.channel.row.removeWidget(self.none)          # (in the channel for ← →, shown under the tiles)
        self.channel.fit = lambda: None                   # (one row always: as many tiles as the width holds, `_fits`)
        self.channel.changed.connect(lambda _key: (self._show_episodes(), self._show_more()))
        self.box.addWidget(self.channel)
        self.said = _label("wizsub", "", self, wrap=True)     # a state: no hit, still finding the shows
        self.said.setVisible(False)
        self.box.addWidget(self.said)
        on = QHBoxLayout()
        on.setSpacing(_px(10))
        self.episode_name = _label("wizsub", S.WATCH_EPISODE, self)
        on.addWidget(self.episode_name)
        self.episode = Select([(0, "—")], tooltip=S.WATCH_EPISODE_TIP, name=S.WATCH_EPISODE, parent=self)
        on.addWidget(self.episode)
        on.addStretch(1)
        self.box.addLayout(on)
        foot = QHBoxLayout()
        foot.setSpacing(_px(8))
        foot.addWidget(self.none)
        self.more = _label("wizsub", "", self)            # *· 14 more in the next step* (the sort's titles)
        foot.addWidget(self.more)
        foot.addStretch(1)
        self.box.addLayout(foot)
        self.box.addWidget(_label("wizhint", S.WATCH_HINT, self))
        self.box.addStretch(1)
        self.rows = None                                  # the newest shows read (None: not read yet)
        self.total = 0                                    # … New arrivals' titles to watch (the sort's, but the pick)
        self.listed = ([], "")                            # … the rows given to show (and what is said), before the cut
        self.shown_rows = []                              # … the tiles' rows (the search's when it found some)
        self.picked = None                                # (key, episode) kept over a search and a page entry
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(WATCH_SEARCH_MS)
        self._timer.timeout.connect(lambda: self.wiz.search_watching(self.search.edit.text()))
        self._show_rows([])

    def answers(self):
        key = self.channel.value()
        row = next((r for r in self.shown_rows if r.key == key), None)
        return {"row": row, "episode": int(self.episode.value() or 0) if row is not None else 0}

    def load(self, answers):
        pass                                              # (nothing saved: the pick is a place in the library)

    def entered(self):
        self.wiz.read_watching()

    def next_offered(self):
        return self.rows is not None

    def focus_first(self):
        self.channel.focus()

    def language_changed(self, language):
        self.rows, self.picked = None, None
        self.search.edit.setText("")
        self._show_rows([])

    def _typed(self, _text):
        self._timer.start()

    def show_newest(self, rows, total=None):
        """`watching_rows`' answer: the newest shows, the newest pre-picked (unless a pick is kept); `total`: New
        arrivals' titles to watch in all."""
        self.rows = list(rows or ())
        self.total = len(self.rows) if total is None else total
        if not self.search.edit.text().strip():
            self._show_rows(self.rows)
        self.wiz.paint_footer()                           # (ONB-FIX: *Next* comes with the tiles — `next_offered`)

    def show_found(self, query, rows):
        """The search's answer for `query` (dropped when the box moved on); an empty box shows the newest again."""
        if query != self.search.edit.text():
            return
        if not query.strip():
            self._show_rows(self.rows or [])
            return
        self._show_rows(rows, said="" if rows else S.WATCH_NO_HIT)

    def _fits(self):
        """How many tiles the page's width holds in one row (at least one, at most the tiles there are)."""
        step = _px(WATCH_TILE_W) + self.channel.row.spacing()
        room = self.width() - self.box.contentsMargins().left() - self.box.contentsMargins().right()
        return max(1, min(len(self.tiles), (room + self.channel.row.spacing()) // step))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if len(self.listed[0]) > len(self.shown_rows) or len(self.shown_rows) > self._fits():
            self._show_rows(*self.listed)                 # (the width moved: as many tiles as it holds now)

    def _show_rows(self, rows, said=""):
        kept = self.answers()["row"] if self.shown_rows else None
        self.listed = (list(rows), said)
        self.shown_rows = list(rows)[:self._fits()]
        for tile, row in zip(self.tiles, self.shown_rows + [None] * len(self.tiles)):
            if row is None:
                tile.key = None
                _show(tile, False)
                continue
            tile.set_show(row.key, row)
            tile.setToolTip(S.WATCH_TILE_TIP.format(title=tile.title))
            _show(tile, True)
        _set_text(self.said, said)
        _show(self.said, bool(said))
        keys = [r.key for r in self.shown_rows]
        want = self.picked[0] if self.picked else (kept.key if kept is not None else None)
        self.channel.choose(want if want in keys else (keys[0] if keys and not self.picked else self.NONE))
        self._show_episodes()
        self._show_more()

    def _show_more(self):
        """*· N more in the next step*: the titles the sort will hold (all of them but the pick)."""
        n = self.total - (1 if self.channel.value() not in (None, self.NONE) else 0)
        _set_text(self.more, S.WATCH_MORE.format(n=n) if n > 0 else "")
        _show(self.more, n > 0)

    def _show_episodes(self):
        """*I'm on*: the picked show's episodes (hidden for a show of one, or none picked)."""
        key = self.channel.value()
        row = next((r for r in self.shown_rows if r.key == key), None)
        episodes = list(getattr(row, "episodes", None) or ()) if row is not None else []
        if len(episodes) > 1:
            self.episode.set_options([(n, ep.label) for n, ep in enumerate(episodes)])
            kept = self.picked[1] if self.picked and self.picked[0] == key else 0
            self.episode.set_value(kept if kept < len(episodes) else 0)
        for w in (self.episode_name, self.episode):
            _show(w, len(episodes) > 1)

    def keep(self):
        """The pick kept (Back and Next again, a search): its key and episode."""
        a = self.answers()
        self.picked = (a["row"].key, a["episode"]) if a["row"] is not None else (self.NONE, 0)


class StartPage(_Page):
    """ONB-1's *How would you like to start?* — after *Your list*, on the learner's own content (his top show, its
    episodes at once; the card numbers fill in as the list is made). Its *Start* is the yes: the wizard writes the
    start (`setup_wizard.save(START)`) and logs it (`start_cards`) — this page decides nothing."""
    id = "start"

    def __init__(self, wiz):
        super().__init__(wiz, "")
        from app.qt.tooltip import AboutMark, FitTitle
        self.title.hide()                                 # the title with its ? after it (no subtitle: Qt guide §3)
        words = QHBoxLayout()
        words.setSpacing(_px(10))
        self.heading = FitTitle(S.START_TITLE, self)
        self.heading.setObjectName("wiztitle")
        self.heading.setWordWrap(True)
        words.addWidget(self.heading, 1000, Qt.AlignmentFlag.AlignVCenter)
        self.about = AboutMark(strings.HELP_MARK, self)
        self.about.set_about(S.START_ABOUT_NAME, S.START_ABOUT)
        words.addWidget(self.about, 0, Qt.AlignmentFlag.AlignVCenter)
        words.addStretch(1)
        self.box.insertLayout(0, words)
        self.top = _label("wizsub", "", self, wrap=True)  # a state: his show at the top, the daily pace
        self.box.addWidget(self.top)
        self.channel = Channel(S.START_CHOICE_NAME, self, gap=_px(8))
        self.channel.language = wiz.language
        self.cards = {}
        from app.services import setup_wizard
        for key in setup_wizard.starts():
            self.cards[key] = self.channel.add(StartChoice(key, self.channel))
        self.box.addSpacing(_px(8))
        self.box.addWidget(self.channel)
        self.box.addWidget(_label("wizhint", S.START_HINT, self))
        self.box.addStretch(1)
        self.items = None                                 # `start_items`' ids (read once a page entry; None: not yet)
        self.numbers = None
        self.cap = {k: setup_wizard.START_SIZES[k][1] for k in self.cards}
        self._shown = None
        self.number_paints = 0

    def answers(self):
        return {"start": self.channel.value() or "full"}

    def load(self, answers):
        from app.services import setup_wizard
        key = (answers or {}).get("start")
        self.channel.choose(key if key in self.cards else setup_wizard.START_DEFAULT)

    def entered(self):
        self.wiz.read_start()

    def focus_first(self):
        self.channel.focus()

    def language_changed(self, language):
        self.channel.language = language
        self.items, self.numbers, self._shown = None, None, None

    def show_numbers(self, numbers):
        """`setup_wizard.start_numbers`' answer (None: nothing read yet) — repainted only when it moved (S19)."""
        if numbers == self._shown:
            return
        self._shown = self.numbers = numbers
        self.number_paints += 1
        n = numbers or {}
        top = []
        if n.get("top"):
            top.append(S.START_TOP.format(title=n["top"]))
        if n.get("per_day"):
            top.append(S.START_PACE.format(n=n["per_day"]))
        _set_text(self.top, " · ".join(top))
        _show(self.top, bool(top))
        for key, card in self.cards.items():
            card.set_numbers(*start_words(key, n, self.cap[key]))


def _index_reading(chores, numbers):
    """(A worker.) Kantan-B1 (A2: page 6 said *Counting your shows…* over an empty graph while the samples were read):
    while the numbers aren't in and the window's indexer reads, how many files it reads (its log's newest count,
    `setup_load.read_count`, the load screen's) — else None."""
    if chores is None or (numbers or {}).get("bands") or (numbers or {}).get("empty"):
        return None
    try:
        if not chores.indexing():
            return None
        from app.services import setup_load
        got = setup_load.read_count(chores.index_log(), time.time_ns() - INDEX_FRESH_S * 1_000_000_000)
    except Exception:                                     # (no count: *Counting* stays, as before)
        return None
    return got[1] if got else None


def number_for(numbers, key, band):
    """One of `level_numbers`' figures (`words` · `coverage` · `every_hours`) for `band`: from its `numbers` per band,
    else the chosen band's own (None when it can't be said)."""
    per_band = numbers.get("numbers")
    if isinstance(per_band, dict) and isinstance(per_band.get(band), dict):
        return per_band[band].get(key)
    return numbers.get(key) if band == numbers.get("chosen") else None


# --- the wizard ------------------------------------------------------------------------------------------------------------ #
class SetupWizard(QWidget):
    """The wizard's frame and its six pages. `finished(how)`: "later" (*Finish later*), "done" (*Skip* on the last
    page, or a Generate that couldn't start) or "generated" (the window's Generate ended)."""
    finished = pyqtSignal(str)

    def __init__(self, shell, parent=None, api=None, miner=None, resort=None):
        super().__init__(parent)
        style.styled(self, "wizard")
        self.shell = shell
        self.resort = resort                # Fresh library: *Change folders…* — `resort(changes)` on *Next* (P11)
        self.services = shell.services
        self.api = api if api is not None else services_api()
        self.miner = miner if miner is not None else miner_api()
        settings = self._settings()
        self.language = settings.get("target_language") if settings.get("target_language") in ("ja", "zh") else "ja"
        self.anki = None                    # the newest `anki_look` answer for the language (pages 2 and 4)
        self.presses = press_service.Presses()      # round 8 row 45: the wizard's presses (`app/qt/press.py`)
        self._anki_press = self._miner_press = self._cancel_press = None   # a *Check again* / *Cancel* turning
        self._anki_seq = 0
        self._anki_looking = False
        self._miner_seq = 0
        self._numbers_seq = 0
        self._rows_seq = 0
        self.install_opened = False         # *Install* opened the releases page: the page offers *Check again*
        self.installing = None              # the install route's cancel (a threading.Event) while it runs
        self.setting_up = False             # A4M1-2: Anki Miner's own setup running (*Finish its setup*)
        self.setup_failed = False           # … and it didn't finish once this session: not offered again
        self.index = 0
        self.passed = set()
        self.generating = False
        self._saw_busy = False
        self._start_offered = False         # ONB-1: *Your start* follows *Your list* (D1's first cards wait for a yes)
        self._starting = None               # … its *Start* pressed: the press, until its worker answers
        self._start_seq = 0
        self._start_reading = self._start_again = False     # … its numbers read on a worker (one at a time)
        self._offer_seq, self._offering = 0, False      # ONB-FIX: the sort's end being saved (D1's line: `_offer_cards`)
        self._start_asking = 0              # … `start_offered` looks on a worker (*Your start* not decided while > 0)
        self._made_unseen = False           # … the list made before *Your start* was decided (the close waits for it)
        self._gone = False
        self._stopped = False               # the window's quit began: no question is asked from here on
        self._shown_at, self._painted = 0.0, False      # the page shown: when it came up, whether it was painted
        self._fresh = {}                    # Next / Skip: was its press taken on a settled page (`settled`)
        self._offered = None                # *Next* offered on the page shown (None: not painted yet)
        self._synced = None                 # (language, decks) of the first sync started (one per change, AD-10)
        self._count_wait = COUNT_AGAIN_MS   # page 6's next ask while it counts (twice as long each time)
        self._junban_found = None           # modules/junban looked for on a worker (None: not known yet)
        self.saves = []                     # (page, answers) as each *Next* saved them (what the wizard asked)
        self._shows_saved = None            # Mado-SB: page 3's answers last written (`_save_shows`)
        self._adds = False                  # the last page's button is *Add a title* (`_nothing_in`)
        self._finished = False              # `finish` written (Generate, or *Skip* on the last page)
        self.reading = None                 # SRC W1a: page 3's first look running (its Stop: a threading.Event)
        self._read_seq = 0
        self.covered = None                 # Mado-O: the sort screen over the wizard, or None (ONB-2: no load cover)
        self._run = None                    # … the load (`sort_screen.LoadRun`; its state is `_load`)
        self._read_done = False             # ONB-2: the behind read reached its end (or nothing came)
        self._read_said = None              # … its line said in the footer (taken off when it ends)
        self._read_ids = []                 # … the items its scan took in (D1's line after the sort)
        self._watch_seq = 0                 # ONB-3: *Watching now*'s newest shows, read on a worker
        self._watch_placed = None           # … (key, episode, last id) of the show placed at Current's top
        self._watch_keys = None             # … New arrivals' keys its last read was given (a new view: read again)
        self._sync_running = False          # page 2's first known-words sync under way (the load's last step waits)
        self.fetching = None                # alpha 8: page 3's YouTube fetch under way (the load waits for it last)
        self.looking = 0                    # … videos picked as files whose subtitles are being looked for
        self.youtube_said = ""              # … and what its end said
        self.youtube_came = 0               # … and how many videos it brought (the sort screen offers them)
        self.youtube_playlists = 0          # … and how many of its links were playlists (their rest comes after)
        # the folder and file pickers (the system's own dialogs; tests replace them)
        self.pick_dialog = lambda title, start: QFileDialog.getExistingDirectory(self, title, start)
        self.pick_files_dialog = self._pick_files_dialog
        self.upgrading = self._upgrading(settings)      # brought over from 2.x: shown once, its choices picked (WZ-8)
        answers = self._preselect(self.language)
        self._build()
        for page in self.pages:
            page.load(answers.get(page.id) or {})
        self.reading_now = {}               # *Change folders…*: the folders read now, {normcase(path): root id}
        if self.resort is not None:
            self._resort_page()
        self.setStyleSheet(sheet(style.current()[1]))
        windows.follow_doors(self)          # the doors (YouTube) shown once the modules were looked for
        adder = self._adder()               # --- W3.2 Q3: what + Add hands the writer shows in page 3's rows
        if adder is not None:
            adder.given.connect(self._added)
        self._heard = None                  # the window's library bridge heard (a language switch makes another)
        self._hear()
        switched = getattr(shell, "library_switched", None)
        if switched is not None:            # ONB-FIX c: page 1's language shows another library, through its own bridge
            switched.connect(self._hear)
        bridge.run_in_worker(windows.module_present, "junban", then=self.alive(self._junban_looked),
                             failed=lambda info: applog.log("wizard", f"looking for 順: {info[0]}"))
        closing = getattr(shell, "closing", None)
        if closing is not None:             # the quit began: a question still open answers No, a download stops
            closing.connect(self._shell_closing)
        heard = getattr(shell, "bridge", None)
        if heard is not None and hasattr(heard, "indexed"):
            heard.indexed.connect(self._indexed)
        if self.resort is None:                         # Fresh library (Q2): a Started-over backup to put back?
            bridge.run_in_worker(_started_over, then=self.alive(self.pages[0].show_backup),
                                 failed=lambda info: applog.log("wizard", f"looking for backups: {info[0]}"))
        self._go(PAGES.index("shows") if self.resort is not None else self._reopen_index(settings))

    # --- reading the settings ------------------------------------------------------------------------------------ #
    def _settings(self):
        return self.services.settings.get()

    def junban_off(self):
        """Why page 4 offers no control (順 switched off, or not in this Surasura), else None."""
        if self._settings().get("enable_junban") is False:
            return S.ORDER_OFF
        return S.ORDER_ABSENT if self._junban_found is False else None

    def _junban_looked(self, found):
        self._junban_found = bool(found)
        self.pages[3]._show()

    def _upgrading(self, settings):
        try:
            return bool(getattr(self.api, "upgrading", lambda _s: False)(thaw(settings)))
        except Exception as e:
            applog.log("wizard", f"upgrading: {e}")
            return False

    def _reopen_index(self, settings):
        """ONB-2: the step setup opens on — the one after the furthest saved with *Next* (`reopen_at`; closed mid-setup,
        it opens where it was), the steps before it passed (✓); never past *Your list*. Page 1 when nothing was
        saved."""
        try:
            furthest = getattr(self.api, "reopen_at", lambda _s: None)(thaw(settings))
        except Exception as e:
            applog.log("wizard", f"reopen at: {e}")
            furthest = None
        ids = [page.id for page in self.pages]
        if furthest not in ids:
            return 0
        target = min(ids.index(furthest) + 1, ids.index("level"))      # (*Watching now* shown: the window's view
        self.passed.update(range(target))                               # may not hold its shows yet at the open)
        return target

    def _comes_back(self):
        """Closed now, setup opens again at the next start (`setup_wizard.should_open`): never finished (a 2.x
        profile's is: its pages are shown once, `_seen`)."""
        return not (self._finished or self._settings().get("onboarding_completed") is True)

    def _seen(self):
        """A 2.x profile's wizard closing unfinished: its pages seen, so it opens once (*Skip* / close keep the rest)."""
        if not self.upgrading or self._finished:
            return
        self._finished = True
        try:
            self.api.seen(self.services.settings)
        except Exception as e:
            applog.log("wizard", f"seen: {e}")

    def _preselect(self, language):
        try:
            pre = self.api.preselect(thaw(self._settings()), language) or {}
        except Exception as e:                            # a broken preselect still opens the wizard, on the draft's
            applog.log("wizard", f"preselect: {e}")
            pre = {}
        out = {pid: dict(pre.get(pid) or {}) for pid in PAGES}
        out["language"].setdefault("language", language)
        return out

    # --- building ----------------------------------------------------------------------------------------------- #
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = style.styled(QWidget(self), "wizhead")
        row = QHBoxLayout(head)
        top, side, bottom = theme.SPACING["header"]
        row.setContentsMargins(side, top, side, bottom)
        row.setSpacing(12)
        from app.qt.shell import Mark, Wordmark
        row.addWidget(Mark(path_utils.get_icon_path(), head))
        row.addWidget(Wordmark(head))
        row.addStretch(1)
        self.btn_later = _button(S.FINISH_LATER, S.FINISH_LATER_TIP, self.finish_later, head, name="wizlater")
        row.addWidget(self.btn_later)
        root.addWidget(head)
        self.hairline = Hairline(self)
        root.addWidget(self.hairline)
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        self.steps = StepList(self)
        self.steps.setFixedWidth(round(theme.size("wizard-steps", style.current()[1])))
        middle.addWidget(self.steps)
        self.stack = QStackedWidget(self)
        self.pages = [LanguagePage(self), KnownPage(self), ShowsPage(self), OrderPage(self), CardsPage(self),
                      WatchingPage(self), LevelPage(self), StartPage(self)]
        self.by_id = {page.id: page for page in self.pages}
        self.waiting = None                               # ONB-2: the load screen shown inside the page that waits
        for page in self.pages:                           # a page taller than the window scrolls, never squeezed
            self.stack.addWidget(_scrolled(page))
        middle.addWidget(self.stack, 1)
        middle.addSpacing(_px(70))
        root.addLayout(middle, 1)
        foot = style.styled(QWidget(self), "wizfoot")
        foot.setMinimumHeight(_px(66))                    # (taller only for a line that wraps to a third line)
        row = QHBoxLayout(foot)
        row.setContentsMargins(_px(36), 0, _px(28), 0)
        row.setSpacing(_px(14))
        self.btn_back = _button(S.BACK, S.BACK_TIP, self.back, foot, name="wizquiet")
        row.addWidget(self.btn_back)
        row.addStretch(0)                                 # (the line, when shown, takes the room: it wraps there)
        self.say_line = _label("wizsay", "", foot, wrap=True)      # a long line wraps, never pushes or is cut
        self.say_line.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.say_line.setVisible(False)
        row.addWidget(self.say_line, 1)
        self.btn_skip = _button(S.SKIP, S.SKIP_TIP, lambda: self._pressed_through(self.btn_skip, self.skip), foot,
                                name="wizquiet")
        row.addWidget(self.btn_skip)
        self.btn_next = NextButton(foot)
        self.btn_next.clicked.connect(lambda _c=False: self._pressed_through(self.btn_next, self.next))
        row.addWidget(self.btn_next)
        for b in (self.btn_skip, self.btn_next):          # a press (mouse, Space, a reader's click) on a settled page
            b.pressed.connect(lambda b=b: self._fresh.__setitem__(b, self.settled()))
        root.addWidget(foot)
        self.footer = foot

    def keyPressEvent(self, event):
        """Enter is *Next* (the wizard's own: no button here is a default one) — a held key's repeats and a page not
        settled yet take nothing, and on another button Enter does nothing (that button acts on Space or a click, as
        itself). Esc is left alone (WZ-6) — but *Change folders…*'s Esc is its *Back* (nothing changed)."""
        if event.key() == Qt.Key.Key_Escape and self.resort is not None:
            event.accept()
            self.finish_later()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            focus = self.focusWidget()
            if event.isAutoRepeat() or not self.settled() or (isinstance(focus, QPushButton)
                                                               and focus is not self.btn_next):
                return
            self.enter()
            return
        super().keyPressEvent(event)

    # --- one action per press (AD-1 … AD-3) -------------------------------------------------------------------- #
    def settled(self):
        """Does the page shown take a press? Once it was painted and a double click's time has gone since it came up:
        the second click of a double click, or a quick second Enter, never lands on a page the learner hasn't seen."""
        return self._painted and (time.monotonic() - self._shown_at) * 1000 >= QApplication.doubleClickInterval()

    def _rearm(self):
        """The page shown changed under the learner (Anki's look came back, *Next* came up): a press waits again."""
        self._shown_at = time.monotonic()
        self._fresh.clear()

    def page_painted(self, page):
        if page is self.pages[self.index]:
            self._painted = True

    def _pressed_through(self, button, act):
        """A click on *Next* / *Skip*: `act` only when its press came on a settled page."""
        if self._fresh.pop(button, False):
            act()

    # --- the footer --------------------------------------------------------------------------------------------- #
    @property
    def page(self):
        return self.pages[self.index]

    def paint_footer(self):
        """*Back* · *Skip* · *Next* for the page shown (each repainted only when it changed)."""
        if not hasattr(self, "btn_next"):
            return
        last = self.page.id == "level"
        start = self.page.id == StartPage.id              # ONB-1: the list is made behind it; *Start* goes on
        busy = (self.generating and not start) or self._first_look()       # Generate, or page 3's first look
        _show(self.btn_back, self.index > 0 and self.resort is None and not start)
        _show(self.btn_skip, self.index > 0 and self.resort is None and self.waits() is None)
        offered = (self.page.next_offered() and self.waits() is None) or busy     # (ONB-2: none while it waits)
        if offered and self._offered is False:
            self._rearm()                                 # *Next* just came up: its first press waits (R2-1)
        self._offered = offered                           # (Kantan-B1: Anki's answer re-arms too, `_anki_looked`)
        _show(self.btn_next, offered)
        text, tip = (S.GENERATE, S.GENERATE_TIP) if last else (S.START, S.START_TIP) if start else (S.NEXT, S.NEXT_TIP)
        adds, self._adds = self._adds, last and self._nothing_in()
        if self._adds:
            text, tip = S.ADD_TITLE, S.ADD_TITLE_TIP
        if self._adds != adds and last:
            self._rearm()                                 # another action under the pointer: its first press waits
        if self.resort is not None:
            text, tip = S.RESORT_NEXT, S.RESORT_NEXT_TIP
        elif self.page.next_skips():
            tip = S.ORDER_NEXT_TIP                        # Kantan-B1: on as *Skip* goes (Anki closed)
        if self.btn_next.text() != text:
            self.btn_next.setText(text)
            self.btn_next.setAccessibleName(text)
        if self.btn_next.toolTip() != tip:
            self.btn_next.setToolTip(tip)
        later = S.FINISH_LATER_TIP if self._comes_back() else S.CLOSE_SETUP_TIP
        if self.resort is None and self.btn_later.toolTip() != later:
            self.btn_later.setToolTip(later)              # (the list asked for: setup is finished from there on)
        for b in (self.btn_back, self.btn_skip, self.btn_next):
            if b.isEnabled() == busy:
                b.setEnabled(not busy)
        _show(self.btn_next.key, not busy)                 # the key's hint only while Enter does something

    def _nothing_in(self):
        """The library is surely empty (the last page's own count said so) and nothing is on its way into it: a read, a
        YouTube fetch, a book being split, samples or files being copied, a video's subtitle looked for."""
        if (self.by_id["level"].numbers or {}).get("empty") != "library" or self.generating or self.looking or \
                self.reading is not None or self.fetching is not None or self.waits() is not None or \
                qpress.live(self, "wizard:samples"):
            return False
        pending = getattr(getattr(self.services, "writer", None), "pending", None)
        jobs = getattr(getattr(self.services, "registry", None), "live", None)
        return not (pending and pending()) and not (jobs and any(j.kind in COMING_IN for j in jobs()))

    def say(self, text):
        text = text or ""
        _set_text(self.say_line, _breakable(text))
        self.say_line.setAccessibleName(text)             # a reader hears the words, not the break marks
        _show(self.say_line, bool(text))

    # --- moving between pages ------------------------------------------------------------------------------------- #
    def _go(self, index):
        self.index = max(0, min(len(self.shown()) - 1, index))
        self._shown_at, self._painted = time.monotonic(), False        # a press waits until it was seen (`settled`)
        self._offered = None
        self._fresh.clear()
        if self.say_line.text() and self.say_line.text() == getattr(self, "samples_said", None):
            self.say("")                                  # the samples' line is page 3's (AD-12)
        self._unsay_copied()
        self.stack.setCurrentIndex(self.index)             # instant: no page light-up to borrow (module docstring)
        self.steps.set_state(self.index, self.passed, self.shown())
        self.page.entered()
        self._show_wait()
        self.paint_footer()
        if self.index == 0:
            self.start_focus()
        elif self.focusWidget() is None or not self.focusWidget().isVisible():
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def shown(self):
        """The steps this setup shows: the six, then *Your start* while D1's first cards wait for its yes (ONB-1)."""
        return ORDER + ((StartPage.id,) if self._start_offered else ())

    def held(self):
        """A press waits: Generate running (but not under *Your start*: the list is made behind it), page 3's first
        look, a screen over the wizard, or *Start* pressed."""
        return ((self.generating and self.page.id != StartPage.id) or self._first_look()
                or self.covered is not None or self._starting is not None)

    def _first_look(self):
        """Page 3's first look runs and page 3 is shown (ONB-2: elsewhere it runs behind the pages)."""
        return self.reading is not None and self.page.id == "shows"

    def start_focus(self):
        """Where the keyboard starts (page 1: the glyphs, so ← → choose at once)."""
        self.page.focus_first()

    def enter(self):
        """Enter: *Next* (or **Generate**); *Skip* on a page that can't go on (never while Anki is being looked
        for: the answer may yet let it go on)."""
        if self.held() or self.waits() is not None or (self._anki_looking and self.page.id in ("known", "order")):
            return
        if self.page.next_offered():
            self.next()
        elif self.index > 0:
            self.skip()

    def next(self):
        if self.held() or self._gone:
            return
        page = self.page
        if not page.next_offered():
            return
        if page.next_skips():
            self.skip()                                    # Kantan-B1: Anki closed on *Card order*: nothing written
            return
        if page.id == "shows" and (qpress.live(self, "wizard:pick") or qpress.live(self, "wizard:skip")):
            page.refuse(S.FOLDER_STILL_CHECKING)          # a folder chosen or skipped, its check not back: going on
            return                                        # now read a folder he said to skip (its answer takes this line)
        if self.resort is not None:
            self._resort_next()
            return
        if page.id == "shows":
            if self.looking:                               # (A8P-7) a video's subtitle still being looked for
                page.refuse(S.VIDEO_STILL_LOOKING)
                return
            links = page.link_lines() if not page.links_part.isHidden() else []
            asking = _links_asking(links, self.services.settings.get()) if links else set()
            if "youtube" in asking and not page.yt_risk.switch.isChecked():
                page.refuse(S.YOUTUBE_NEEDS_RISK.format(risk=page.yt_risk.name.text()))          # (the downloader's own guard: asked here, never skipped)
                return
            if "bilibili.com" in asking:                   # (BILIBILI s3) no second sign-in here: where it is set
                page.refuse(S.YOUTUBE_BILIBILI_SIGN_IN)
                return
            if page.files:                                 # alpha 8: brought in now, nothing waits for them
                if not self._bring_in_files(list(page.files)):
                    page.refuse(S.FILES_NOT_ADDED)        # (the writer refused: they stay listed, nothing lost)
                    return
                page.files = []
                page._paint_folders()
            if links and self.fetching is not None:
                page.refuse(S.YOUTUBE_BUSY)                # (the last links still coming: these stay in the box)
                return
            self._save_shows(page)                         # Mado-SB: Next goes on — written before the read and the
            page.refuse(None)                              # fetch, so the sort pad asks its titles' covers
            if links:
                page.links.setPlainText("")
                self._fetch_youtube(links)
            if page.folders:
                self._read_folders(list(page.folders))     # SRC W1a → ONB-2: the read starts and runs behind the pages
                self._advance()                            # (Back here shows its live count; page 3's rows follow it)
                return
            if self.fetching is not None:                  # YouTube alone (ONB-2): the read behind waits for its
                self._load_begin()                         # videos; *Watching now* waits on them as on a scan
                self._load_youtube()
                self._advance()
                return
        if page.id == "level" and self._adds:             # (what the button says; nothing written, setup goes on)
            self._go(PAGES.index("shows"))
            return
        answers = page.answers()
        if page.id == "level":
            self._generate(answers)
            return
        if page.id == StartPage.id:
            self._start(answers)
            return
        if page.id == WatchingPage.id:
            self._watch(answers)
            return
        if page.id != "shows":                            # (page 3's answers were written above: `_save_shows`)
            self._save(page.id, answers)
        if page.id == "language" and answers.get("language") != self.language:
            self._language_changed(answers["language"])
        if page.id == "known" and answers.get("how") == "anki" and answers.get("decks"):
            synced = (self.language, tuple(answers["decks"]))
            if synced != self._synced:                    # Back and Next again over the same decks: no second sync
                self._synced = synced
                self._first_sync(list(answers["decks"]))
        self._advance()

    def _advance(self):
        self.passed.add(self.index)
        target = self.index + 1
        if self.pages[target].id == WatchingPage.id and not self._watch_needed():
            self.passed.add(target)                       # ONB-3: nothing to pick from: passed by (as the sort's)
            target += 1
        self._go(target)

    def skip(self):
        """Nothing written; on *Your list*, setup finishes without Generate; on *Your start* (ONB-1) setup closes with
        the first cards unanswered — *Needs you*'s *Make cards* card asks again."""
        if self.held() or self.index == 0:
            return
        if self.page.id == StartPage.id:
            self._close("done")
            return
        if self.page.id == WatchingPage.id:
            self._watch({"row": None})                    # (nothing placed: the sort still comes, as *None of these*)
            return
        if self.page.id == "level":
            self._finish()
            self._close("done")
            return
        self._advance()

    def back(self):
        if self.held() or self.index == 0 or self.page.id == StartPage.id:
            return                                        # (*Your start*: the list is already being made)
        target = self.index - 1
        if self.pages[target].id == WatchingPage.id and not self._watch_needed():
            target -= 1                                   # (ONB-3: passed by going back too)
        self._go(target)                                  # the pages keep their choices

    def finish_later(self):
        """Close and keep what was saved: never `onboarding_completed` (the contract). *Change folders…*: *Back* to the
        sheet — nothing changed."""
        self._close("later")

    def put_back_started(self):
        """Page 1's *Put back what you had (from <date>)*: its confirm (the sheet's own), then the restart that puts it
        back (`settings_sources.put_back`): the window opens as it was then, no setup."""
        entry = self.pages[0].backup
        if entry is None or self._gone:
            return
        from app.qt import settings_sources
        settings_sources.act(self.shell, ("put-back", entry), parent=self)

    # --- Fresh library: *Change folders…* (the spec §6.1 step 4, P11) -------------------------------------------- #
    def _resort_page(self):
        """The folders page alone: the folders read now listed (each with *Remove*: stop reading it), *Choose a
        folder…* and *Skip a folder…* as in setup, each pick checked by the store's own rule; no files, no YouTube, no
        steps; *Next* is *Sort again* and never reads a folder (`_resort_next`)."""
        page = self.pages[PAGES.index("shows")]
        for row in getattr(self.shell, "sources", None) or ():
            if row.get("on", True) and row.get("path"):
                self.reading_now[os.path.normcase(os.path.normpath(row["path"]))] = row["id"]
                page.folders.append(row["path"])
        self.steps.setVisible(False)
        for w in (page.covers, page.btn_samples):         # setup's own: none of them is a folder change
            w.setVisible(False)
            w.setProperty("resort-hidden", True)
        _set_text(self.btn_later, S.RESORT_BACK)
        self.btn_later.setToolTip(S.RESORT_BACK_TIP)
        self.btn_later.setAccessibleName(S.RESORT_BACK)
        page._paint_folders()

    def resort_changes(self):
        """What *Change folders…* changed -> {"add": [path], "stop": [root id], "skip": [path]}."""
        page = self.pages[PAGES.index("shows")]
        kept = {os.path.normcase(os.path.normpath(p)) for p in page.folders}
        return {"add": [p for p in page.folders if os.path.normcase(os.path.normpath(p)) not in self.reading_now],
                "stop": [root for key, root in self.reading_now.items() if key not in kept],
                "skip": list(page.skips)}

    def _resort_next(self):
        """*Sort again*: the wizard closes, then `resort(changes)` — Sort again over the window (the changes applied
        after its reset's commit, before the re-read: P11). Nothing is read here."""
        changes, then = self.resort_changes(), self.resort
        self._close("resort")
        then(changes)

    def _save(self, page_id, answers):
        self.saves.append((page_id, dict(answers)))
        try:
            before = self._settings()
            changes = self.api.save(self.services.settings, page_id, answers, self.language)
            if changes:
                from app.qt import settings_store
                settings_store.resume_connect(before, changes)          # *Make cards for me* on: Connect's marks
        except Exception as e:
            applog.log("wizard", f"saving {page_id}: {e}")
            windows.say_in_bar(self.shell, str(e))
            self.say(str(e))                              # the bar is under the wizard (AD-11)
            return False
        return True

    def _save_shows(self, page):
        """Page 3's *Show covers*, written when *Next* leaves the page for the read (Mado-SB): the load and the sort pad
        come before the page's own save, and their titles' covers are asked online only while `covers_download` is
        on (the fetcher reads it at every request) — so the pad shows the covers as they come. Written again only
        when the choice changed since: a second write would ask every title on screen again (`shell._settings_written`)."""
        answers = page.answers()
        if answers != self._shows_saved and self._save("shows", answers):
            self._shows_saved = dict(answers)            # (a write that failed is tried again at the next *Next*)

    def _finish(self):
        self._finished = True
        try:
            self.api.finish(self.services.settings)
        except Exception as e:
            applog.log("wizard", f"finish: {e}")

    def _close(self, how):
        if self._gone:
            return
        self._gone = True
        self._seen()
        self._stop_workers()
        if self._run is not None and self._run.behind:    # ONB-2: closed mid-read: the run let go (what it read is
            self._end_read()                              # kept; the window's indexer goes on)
        heard = getattr(self.shell, "bridge", None)
        for signal, slot in ((getattr(heard, "generate_changed", None), self._generate_state),
                             (getattr(heard, "indexed", None), self._indexed),
                             (getattr(self.shell, "closing", None), self._shell_closing)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError, AttributeError):
                pass
        self.finished.emit(how)

    def _stop_workers(self):
        """No worker left waiting on the wizard: a download under way stops (nothing is left half-made) and a question
        still open is answered No at once, its card gone with it."""
        self._stopped = True
        self.cancel_install()
        self.stop_reading()                               # page 3's look stops between files, keeping what came in
        for ask in self.findChildren(_AskFromWorker):
            ask.answer_now(False)
            if ask.card is not None and not sip.isdeleted(ask.card):
                ask.card.drop()

    def _shell_closing(self):
        """(`shell.closing`) The window's quit began — ✕, or the update's hand-over — with the wizard up (AD-4)."""
        if not self._gone and not sip.isdeleted(self):
            self._seen()
            self._stop_workers()

    def alive(self, fn):
        """`fn`, dropped once the wizard closed or was deleted: a worker's late answer is never painted."""
        def call(*args):
            if not self._gone and not sip.isdeleted(self):
                return fn(*args)
            return None
        return call

    # --- the language ------------------------------------------------------------------------------------------- #
    def _language_changed(self, language):
        """Page 1 picked another language: the pages that hang on it — the decks of *What you know* and *Card order* —
        start again from that language's preselects (their ✓ gone: not passed for this language yet); the others keep
        what was chosen and saved (AD-9) and only read again what they show for it."""
        self.language = language
        self.anki = None
        self._start_offered = False                       # (ONB-1: read again for this language on *Your list*)
        if self._run is not None and self._run.behind:    # ONB-2: Back to page 1 mid-read: the other library's read
            self.stop_reading()                           # stops between files (what it took in is kept)
            self._end_read()
        self._read_done, self._read_ids, self._watch_placed, self._watch_keys = False, [], None, None
        self._warn("shows", False)
        self._anki_seq += 1
        self._anki_looking = False
        self._unpress("_anki_press")
        self._unpress("_miner_press")
        answers = self._preselect(language)
        for page in self.pages[1:]:
            again = page.id in ("known", "order")
            kept = None if again else page.kept()
            page.language_changed(language)
            page.load((answers.get(page.id) or {}) if again else kept)
            if again:
                self.passed.discard(self.pages.index(page))

    # --- Anki (pages 2 and 4) ------------------------------------------------------------------------------------- #
    def _pressed(self, control, name):
        """Round 8 row 45: `control` pressed — its arc turns at once (painted before the worker), kept as `name` until
        its answer lands (`_unpress`). A press meanwhile keeps the one turning."""
        if control is not None and getattr(self, name) is None:
            setattr(self, name, qpress.begin(control, f"wizard:{name}", win=self))

    def _unpress(self, name, failed=False):
        p = getattr(self, name)
        setattr(self, name, None)
        if p is not None:
            qpress.end(p, self, failed=failed)

    def _unsay_copied(self):
        """*Copy code*'s line ("paste it into Anki…") goes once Anki is in or another page shows (A8A-4)."""
        if self.say_line.accessibleName() == ankiconnect_addon.COPIED_LINE:
            self.say("")

    def anki_url(self):
        """The one AnkiConnect address every Anki caller reads (the closed part's watch asks it on each look)."""
        from app import anki_connect
        return anki_connect.address(thaw(self._settings()))

    def look_anki(self, control=None):
        """`anki_look` on a worker; pages 2 and 4 repaint from its answer. `control`: *Check again*, pressed (its arc
        turns until the answer lands, round 8 row 45; the look already under way answers it)."""
        if self._gone:
            return
        self._pressed(control, "_anki_press")
        if self._anki_looking:
            return
        self._anki_looking = True
        self._anki_seq += 1
        seq, language = self._anki_seq, self.language
        closed = {"open": False, "say": None, "decks": [], "preselected": []}
        bridge.run_in_worker(self.api.anki_look, thaw(self._settings()), language,
                             then=self.alive(lambda look: self._anki_looked(look, seq, language)),
                             failed=self.alive(lambda info: self._anki_looked(dict(closed, say=str(info[0])), seq,
                                                                              language)))

    def _anki_looked(self, look, seq, language):
        if seq != self._anki_seq or language != self.language:
            return
        self._anki_looking = False
        self._unpress("_anki_press")
        self.anki = dict(look or {})
        if self.anki.get("open"):
            self._unsay_copied()
            addon_steps.answered()                      # an install's done line goes: AnkiConnect is in
        if self.page.id in ("known", "order"):
            self._rearm()                               # its controls change now: never a press aimed before (R2-1)
        for page in self.pages:
            if hasattr(page, "anki_changed"):
                page.anki_changed()

    def known_decks(self):
        """The decks page 2 reads (page 4's deck is preselected from them)."""
        return self.pages[1].chosen_decks()

    def library_empty(self):
        """The window's own view of this language's library holds nothing (no read of its own; no view yet: False)."""
        view = getattr(getattr(self.services, "library", None), "view", lambda: None)()
        counts = getattr(view, "counts", None)
        return counts is not None and view.language == self.language and not any(counts)

    def keeps_order(self, shown):
        """Page 4's switch, untouched, for page 2's way (`setup_wizard.keeps_order`); `shown` when it can't be told."""
        rule = getattr(self.api, "keeps_order", None)
        if rule is None:
            return bool(shown)
        try:
            return bool(rule(thaw(self._settings()), self.pages[1].answers().get("how"), shown))
        except Exception as e:
            applog.log("wizard", f"keeps_order: {e}")
            return bool(shown)

    def _first_sync(self, decks):
        """The first known-words sync, the user's own (the wizard's *Next* is that act): an `anki-sync` job; its result
        in the window's bar and the wizard's footer."""
        relay = bridge.Relay(self.shell)
        services, language, settings = self.services, self.language, thaw(self._settings())

        def ended(result):
            if not sip.isdeleted(relay):
                relay.deleteLater()
            self._synced_now()
            line = sync_line(result)
            if line:
                windows.say_in_bar(self.shell, line)
            if not self._gone and not sip.isdeleted(self) and (line or self.say_line.text() == S.SYNC_STARTED):
                self.say(line)                            # its outcome (over any line since), or nothing more to say
        relay.said.connect(ended)

        def start():
            return self.api.first_sync(services.registry, settings, language, decks, relay.call,
                                       automation=lambda: getattr(services, "automation", None))

        def not_started(why):
            self._synced = None                           # Next again may try again
            if not sip.isdeleted(relay):
                relay.deleteLater()
            self._synced_now()
            windows.say_in_bar(self.shell, why)
            if not self._gone and not sip.isdeleted(self):
                self.say(why)                             # the bar is under the wizard (AD-11)

        def started(job):
            if job is None:
                not_started(strings.ANKI_UPDATE_WAITS)
        self.say(S.SYNC_STARTED)
        self._sync_running = True
        bridge.run_in_worker(start, then=started, failed=lambda info: not_started(str(info[0])))

    # --- the doors and the library (page 2's importers, page 3) ------------------------------------------------------ #
    def door(self, name):
        op = next((o for o in windows.OPENERS if o.name == name), None)
        if op is None or not windows.available(op, self._settings(), self.language):
            return None
        return op

    def open_door(self, name):
        """An importer's (or YouTube's) window, through the window's own `windows.launch`; a door that can't open is
        said in the wizard too, as the bar says it (the bar is under the wizard, AD-11)."""
        op = self.door(name)
        if op is None:
            return

        def opening(shell, _open=op.open):
            try:
                return _open(shell)
            except Exception as e:
                if not self._gone and not sip.isdeleted(self):
                    self.say(strings.OPEN_FAILED.format(name=op.label, why=e))
                raise                                     # `launch` logs it and says it in the bar
        windows.launch(self.shell, op._replace(open=opening))

    def refresh(self):
        """(`windows.follow_doors`) The modules were looked for: the doors shown again."""
        if self._gone or sip.isdeleted(self):
            return
        if self.page.id == "shows":
            self.page.entered()
        elif self.page.id == "known":
            self.page.anki_changed()

    # --- W3.2 Q3: page 3's add actions are + Add's (`shell.adder`, app/qt/add_menu.py); the doors are the wizard's own
    def _adder(self):
        return getattr(self.shell, "adder", None)

    def can_add(self, name):
        """Whether page 3's `name` ("files", "folder", "youtube") acts now: Files while the window can copy into its
        library (+ Add's own rule); Folder while the page reads folders itself, else as + Add's; YouTube while the
        downloader's door is available (the module there, `enable_youtube_transcripts`). *Change folders…*: folders
        only (files and videos aren't folders: + Add's)."""
        if self.resort is not None and name != "folder":
            return False
        if name == "youtube":
            return self.door(YOUTUBE_DOOR) is not None
        if name == "folder" and self.can_read_folders():
            return True
        adder = self._adder()
        return adder is not None and bool(adder.entries((name,)))

    # --- alpha 8 (Sonic's try): *Choose a file…* — what it is found by `path_utils.file_kind`, brought in on *Next*
    def pick_files(self):
        """*Choose a file…*: the system's file dialog (subtitles, texts and EPUBs; one or more); each file read by the
        one rule (`path_utils.file_kind`) and listed with *Remove*; one Surasura doesn't read is said, never listed."""
        if self.reading is not None or self._gone:
            return
        page = self.pages[2]
        start = os.path.dirname(page.files[-1]) if page.files else windows.content_folder()   # (Fresh-U row 11)
        from app import audiobooks
        refused, videos, audio = [], [], None
        page.offer_folder(None)
        offers = self.can_add("folder") and self.can_read_folders()
        for path in self.pick_files_dialog(S.PICK_FILE_TITLE, start) or ():
            path = os.path.normpath(path)
            if path_utils.file_kind(path) is not None:
                page.add_file(path)
            elif _is_video(path):
                videos.append(path)                       # alpha 8 (A8P-L6): its subtitle looked for beside it
            elif audiobooks.is_audio(path):               # Kantan-B3: an audiobook, read in its folder — never "only"
                refused.append((S.FILE_AUDIOBOOK if offers else S.FILE_AUDIOBOOK_PLAIN).format(
                    name=os.path.basename(path)))
                audio = audio or os.path.dirname(path)
            else:
                refused.append(S.FILE_NOT_READ.format(name=os.path.basename(path)))
        if refused:
            page.refuse("\n".join(refused))
        if audio and offers:
            page.offer_folder(audio, S.AUDIOBOOK_ITS_FOLDER_TIP)
        if videos:
            self._subtitles_of(videos, refused)

    def _subtitles_of(self, videos, refused):
        """(Alpha 8, A8P-L6; Sonic's "Yes do that", 2026-10-31) Videos chosen as files: each one's subtitle found beside it by the
        library's one pairing rule (`sources.subtitles_for_video`, on a worker; the best when several) and listed as
        the file brought in; none found -> said, with *Choose its folder* (the first such video's). Said at once."""
        from app import sources
        page, language = self.pages[2], self.language
        page.refuse("\n".join(refused + [S.VIDEO_LOOKING.format(name=os.path.basename(videos[0]))]))
        self.looking += 1                                  # (*Next* waits for the answer: A8P-7)

        def answered(answers):
            self.looking = max(0, self.looking - 1)
            if self._gone or sip.isdeleted(self):
                return
            if language != self.language:                  # (the page is the other language's now)
                page.refuse(None)
                return
            offers = self.can_add("folder") and self.can_read_folders()
            lines, said, offer = list(refused), [], None
            for video, subs in answers:
                name = os.path.basename(video)
                if not subs:
                    lines.append((S.VIDEO_NO_SUBTITLE if offers else S.VIDEO_NO_SUBTITLE_PLAIN).format(name=name))
                    offer = offer or os.path.dirname(video)
                    continue
                page.add_file(subs[0])
                page.videos[subs[0]] = video               # (its item names this video: ▶ and mining find it)
                words = S.VIDEO_SUBTITLE if len(subs) == 1 else S.VIDEO_SUBTITLE_BEST
                said.append(words.format(name=name, subtitle=os.path.basename(subs[0]), n=len(subs)))
            page.refuse("\n".join(lines))
            if said:
                self.say("\n".join(said))                  # (what comes in is news, never a refusal)
            if offer is not None and offers:
                page.offer_folder(offer)

        def failed(info):
            answered([(v, []) for v in videos])
        bridge.run_in_worker(lambda: [(v, sources.subtitles_for_video(v, language)) for v in videos],
                             then=self.alive(answered), failed=self.alive(failed))

    def _pick_files_dialog(self, title, start):
        from app import audiobooks
        from app.connect import runner
        patterns = " ".join("*" + ext for ext in path_utils.BOOK_EXTENSIONS + path_utils.CONTENT_EXTENSIONS
                            + runner.VIDEO_EXTENSIONS + audiobooks.AUDIO_EXTENSIONS)   # Kantan-B3: audiobooks too
        paths, _chosen = QFileDialog.getOpenFileNames(self, title, start, S.PICK_FILE_FILTER.format(patterns=patterns))
        return paths

    def _bring_in_files(self, paths):
        """*Next* with files picked: the texts given to + Add's writer at once (the top of Current, its toast and Undo:
        the Explorer drop's path); each book split by Extract's own child (`app/extract.py`, its default split, into
        Current) on a job of its own. Nothing waits for them; each book's end is said in the bar and here. -> False when
        the writer took none of the texts (a library that can't be saved now: nothing is lost)."""
        texts = [p for p in paths if path_utils.file_kind(p) == "text"]
        books = [p for p in paths if path_utils.file_kind(p) == "book"]
        adder = self._adder()
        if texts:
            chosen = {p: v for p, v in self.pages[2].videos.items() if p in texts}
            if adder is None or adder.add_files(texts, **({"origin": chosen} if chosen else {})) is None:
                return False
            self.say(S.FILES_ADDED.format(what=_count(S.FILES_N, len(texts))))
        for book in books:
            self._extract_book(book)
        return True

    def _extract_book(self, path):
        """One EPUB through Extract's child (the name its own, or Extract's proposal when taken), as `extract`'s job."""
        from app import extract, importers_view
        from app.services import tools
        language, name, shell = self.language, importers_view.default_name(path), self.shell
        relay = bridge.Relay(parent=shell)
        found = {"result": None, "why": None}

        def said(line):
            if not self._gone and not sip.isdeleted(self):
                self.say(line)
            windows.say_in_bar(shell, line)

        def ended(code):
            if not sip.isdeleted(relay):
                relay.deleteLater()
            key, values = importers_view.extract_outcome(code, found["result"], found["why"])
            if key in ("done", "already"):
                said(S.BOOK_ADDED.format(name=values.get("name") or name, parts=values.get("parts") or 0))
            else:
                said(S.BOOK_FAILED.format(name=name, why=strings.EXTRACT_EMPTY if key == "empty"
                                          else found["why"] or strings.IMPORTERS_FAILED_PLAIN))
        relay.said.connect(ended)

        def line(text):
            result = extract.parse_result(text)
            if result is not None:
                found["result"] = result
            else:
                found["why"] = importers_view.error_of(text) or found["why"]

        def start(answer):
            free = answer.proposal if answer.taken else answer.name
            if not free:
                relay.call(extract.EXIT_REFUSED)
                return
            length = str(self._settings().get("split_length") or extract.DEFAULT_LENGTH)
            tools.run(self.services.registry, "extract", strings.EXTRACT_NAME,
                      ["extract.py", "--language", language, f"--file={path}", f"--name={free}", "--section", "now",
                       "--split", "length", f"--value={length}", "--parts", "0"],
                      on_line=line, on_end=relay.call, on_quit="wait")
        bridge.run_in_worker(extract.check_name, name, language, then=start,
                             failed=lambda info: said(S.BOOK_FAILED.format(name=name, why=info[0])))

    # --- alpha 8: *YouTube…* — each line's first video, in the background, ending with the load screen ---------------
    def youtube_risk(self, on):
        """The links box's risk tick: the downloader's own `youtube_risk_acknowledged`, saved at once (as its window
        saves it: the user's own tick, never on open)."""
        try:
            self.services.settings.set({"youtube_risk_acknowledged": bool(on)})
        except Exception as e:
            applog.log("wizard", f"youtube risk: {e}")

    def _fetch_youtube(self, links):
        """The links' first videos, fetched by the module on a `youtube` job (`fetch_first`); its end hands the
        transcripts to New arrivals (the downloader's own seam, `windows.youtube_arrivals`) and says what came in or
        why not — on the load screen's side line, here and in the bar. The load's last step waits for it. A link that
        is a playlist (Sonic: "it should still get the whole playlist"): its rest comes in after, in the background
        (`bring_in_rest`: a job of its own, behind this one; never waited for), and the end line says so."""
        try:
            link_of, rest, stopped = _youtube_rest()
            playlists = list(dict.fromkeys(p for p in map(link_of, links) if p))
        except Exception as e:                            # the module gone or broken: the first videos alone
            applog.log("wizard", f"youtube playlists: {e}")
            playlists, rest, stopped = [], None, None
        self.youtube_playlists = len(playlists)
        self.fetching = {"links": len(links)}
        self._youtube_side(S.YOUTUBE_FETCHING.format(what=_count(S.YOUTUBE_VIDEOS, len(links))))
        shell, language = self.shell, self.language

        def ended(created, problems):
            if playlists and problems != [stopped]:        # (stopped: the learner changed their mind — no rest)
                try:
                    rest(shell, language, playlists)
                except Exception as e:
                    applog.log("wizard", f"youtube rest: {e}")
            elif playlists:
                self.youtube_playlists = 0
            self._youtube_ended(created, problems)
        try:
            _youtube_fetcher()(self.shell, links, self.language, lambda _line: None, ended)
        except Exception as e:                            # the module gone or broken: said, setup goes on
            self.youtube_playlists = 0
            self._youtube_ended([], [str(e) or type(e).__name__])

    def _youtube_side(self, text):
        screen = self._load_screen()
        if screen is not None:
            screen.set_side(text)

    def _youtube_ended(self, created, problems):
        """The fetch ended: its transcripts handed to New arrivals (then the line), or why nothing came."""
        why = (problems or [""])[0]
        if not created:
            self._youtube_landed(0, 0, why or S.YOUTUBE_HAD)
            return
        try:
            windows.youtube_arrivals(self.shell, then=lambda waiting, placed, missed: self._youtube_landed(
                waiting, placed, why or (S.YOUTUBE_NOT_ADDED if missed else "")))(list(created))
        except Exception as e:                            # no library, another library, read-only: said
            self._youtube_landed(0, 0, str(e))

    def _youtube_landed(self, waiting, placed, why):
        line = youtube_line(waiting, placed, why, self.youtube_playlists)
        if self._gone or sip.isdeleted(self):
            windows.say_in_bar(self.shell, line)
            return
        self.fetching = None
        self.youtube_came += waiting + placed
        self.youtube_said = line
        self._youtube_side(line)
        self.say(line)
        if why:
            self.pages[2].refuse(line)                    # what didn't come, on the page too (it stays said)
            self._warn("shows", True)                     # (ONB-2: setup went on: the amber dot, Back says why)
        load = self._load
        if load is not None and load["step"] == "youtube":
            if self.youtube_came or load["ids"]:
                self._load_sort()
            else:                                         # nothing came in at all: the read ends with nothing
                self._load_empty()
        if self.page.id == "level" and not self.by_id["level"].counted():
            self.read_numbers(fresh=True)                 # Disc-T1: the last page counts what came, at once

    def _added(self, _text=None):
        """+ Add handed something to the writer: the rows read again (now, and as the library's view moves)."""
        if not self._gone and not sip.isdeleted(self) and self.page.id == "shows":
            self.read_rows()

    def add_samples(self):
        """*Try it with samples first*: the bundled samples copied into the empty tier folders (`seed_samples`, the
        Content Manager's own), on a worker; the disk sync takes them in and the rows follow."""
        language = self.language

        def done(n):
            self.samples_said = S.SAMPLES_ADDED_LINE.format(n=n) if n else S.SAMPLES_NONE
            self.say(self.samples_said)
            self.read_rows()
        # round 8 row 45: its arc from the press (never greyed); one copy at a time — a press meanwhile does nothing
        qpress.run(self.pages[2].btn_samples, "wizard:samples", self.api.add_samples, language,
                   then=self.alive(done), failed=self.alive(lambda info: self.say(str(info[0]))), win=self)
    # --- end W3.2 Q3

    # --- SRC W1a: the folders your shows and books are in (page 3) ---------------------------------------------- #
    def can_read_folders(self):
        """Page 3 offers its folders when the services can read them (`folder_refused`, `read_folders`)."""
        return callable(getattr(self.api, "read_folders", None))

    def pick_folder(self):
        """*Choose a folder…*: the system's folder dialog; the folder picked is checked by the store's own rule on a
        worker (`folder_refused`) — refused, its reason in plain words; else listed."""
        if self.reading is not None or self._gone or qpress.live(self, "wizard:pick"):
            return                                        # (one under way: a second press opens nothing, P5-A1)
        page = self.pages[2]
        start = page.folders[-1] if page.folders else windows.content_folder()     # (Fresh-U row 11)
        path = self.pick_dialog(S.PICK_TITLE, start)
        if path:
            self.choose_folder(path)

    def choose_folder(self, path):
        """A folder chosen (the dialog's, or alpha 8's *Choose its folder* beside a video with no subtitle): checked by
        the store's own rule on a worker (`folder_refused`) — refused, its reason in plain words; else listed."""
        if self.reading is not None or self._gone or qpress.live(self, "wizard:pick"):
            return
        page = self.pages[2]
        path = os.path.normpath(path)
        page.offer_folder(None)
        if page.has_folder(path):
            return
        refused = getattr(self.api, "folder_refused", None)
        if refused is None:
            page.add_folder(path)
            return
        language = self.language

        def checked(why):
            if language != self.language:
                page.refuse(None)                         # (the page is the other language's now: no wait said there)
                return
            if why:
                page.refuse(S.FOLDER_REFUSED.format(folder=path, why=why))
            else:
                page.add_folder(path)
        qpress.run(page.btn_pick, "wizard:pick", refused, language, path, then=self.alive(checked),   # round 8 row 45:
                   failed=self.alive(lambda info: page.refuse(S.FOLDER_REFUSED.format(folder=path, why=info[1]))),
                   win=self)                                      # its arc while the folder is checked

    def skip_folder(self):
        """K6 *Skip a folder…*: the system's folder dialog, starting in the last folder picked; the folder is checked by
        the store's own rule on a worker (`skip_refused`: inside a folder picked or read, never one itself) — refused,
        its reason in the page's refusal line; else listed, skipped on *Next* before the first look."""
        page = self.pages[2]
        if self.reading is not None or self._gone or not page.folders or qpress.live(self, "wizard:skip"):
            return
        path = self.pick_dialog(S.SKIP_TITLE, page.folders[-1])
        if not path:
            return
        path = os.path.normpath(path)
        refused = getattr(self.api, "skip_refused", None)
        if refused is None:
            return
        language, chosen = self.language, list(page.folders)

        def checked(why):
            if language != self.language:
                page.refuse(None)
                return
            if why:
                page.refuse(S.FOLDER_REFUSED.format(folder=path, why=why))
            else:
                page.add_skip(path)
        qpress.run(page.btn_skip, "wizard:skip", refused, language, path, chosen, then=self.alive(checked),
                   failed=self.alive(lambda info: page.refuse(S.FOLDER_REFUSED.format(folder=path, why=info[1]))),
                   win=self)                                      # round 8 row 45: its arc while it is checked

    def _read_folders(self, paths):
        """*Next* with folders picked: each added and given setup's first look (`read_folders`) on a worker — never the
        window's thread — its progress on the page with *Stop*; then the rows read again, and Needs you looks for its
        line (D1). The page stays: the next *Next* goes on."""
        page = self.pages[2]
        stop = threading.Event()
        self.reading = stop
        self._read_seq += 1
        seq, language = self._read_seq, self.language
        skips = list(page.skips)                              # K6: skipped before each folder's first look
        progress = bridge.Relay(self)
        def heard(said):                                      # (on,) K4's wait · ("copy", done, total) K5 · (found, shows)
            if len(said) == 1:
                page.show_waiting(*said)
            elif said[0] == "copy":
                page.show_copying(*said[1:])
            else:
                page.show_reading(*said)
            self._load_said(said)
        progress.said.connect(lambda said: self.alive(heard)(said))
        page.refuse(None)
        page.show_reading(0, 0)
        self.paint_footer()
        self._warn("shows", False)
        self._load_begin()                                    # ONB-2: the one read, behind the pages (no cover)

        def ended(result):
            if not sip.isdeleted(progress):
                progress.deleteLater()
            if seq != self._read_seq:
                return
            self.reading = None
            self._rearm()                                     # the page changed under the learner: a press waits
            if skips:                                         # K6: the skips inside a folder it read are done with
                read = [os.path.normcase(os.path.normpath(p)) + os.sep for p in (result or {}).get("read") or ()]
                result = dict(result or {}, skips=[s for s in skips
                                                   if any(os.path.normcase(s).startswith(r) for r in read)])
            page.show_read(result)
            said = result or {}                       # ONB-2: a folder refused, or kept to try again: amber, Back says why
            nothing = said.get("ready", True) and not (came_in(said)[0] or said.get("stopped") or in_already(said))
            self._warn("shows", bool(nothing or said.get("failed") or said.get("busy") or not said.get("ready", True)))
            self.paint_footer()
            self.read_rows()
            self._load_scanned(result)
            if nothing and self.page.id != "shows":           # said where he is now too, until he leaves that page
                self._read_said = page.reading_line.text()
                self.say(self._read_said)
        shell = self.shell

        def needs_look():
            """D1's line, offered by the look: Needs you reads again — the wizard closed meanwhile (*Finish later*
            mid-look) or not."""
            needs = getattr(shell, "needs_you", None)
            if needs is not None and not sip.isdeleted(needs):
                needs.refresh()

        def failed(info):
            ended({"failed": [(p, str(info[1])) for p in paths], "read": list(paths)})
        waiting = lambda on: progress.call((on,))      # noqa: E731 (K4: the library busy, page 3 waits)
        copying = lambda done, total: progress.call(("copy", done, total))   # noqa: E731 (K5: the copy's count)
        read = (lambda *a: self.api.read_folders(*a, skips=skips, waiting=waiting, copying=copying)) if skips else \
            (lambda *a: self.api.read_folders(*a, waiting=waiting, copying=copying))
        bridge.run_in_worker(read, language, paths, lambda found, shows: progress.call((found, shows)),
                             stop.is_set, then=lambda result: (self.alive(ended)(result), needs_look()),
                             failed=lambda info: (self.alive(failed)(info), needs_look()))

    def use_every_core(self, on):
        """K5 C4: *Use every core* (the load screen's, `_load_long`), saved at once — the copy's and the indexer's pools
        read it as they open, so a read after the flip takes it (Settings › Content's row is the same key)."""
        try:
            self.services.settings.set({"use_every_core": bool(on)})
        except Exception as e:
            applog.log("wizard", f"use every core: {e}")

    def stop_reading(self):
        """*Stop*: the look stops between files; what it took in is kept."""
        if self.reading is not None and not self.reading.is_set():
            self.reading.set()
            if not self._gone and not sip.isdeleted(self):
                self.pages[2].stopping()
    # --- end SRC W1a

    def read_rows(self):
        self._rows_seq += 1
        seq, language = self._rows_seq, self.language
        bridge.run_in_worker(self.api.library_rows, thaw(self._settings()), language,
                             then=self.alive(lambda rows: seq == self._rows_seq and language == self.language
                                             and self.pages[2].show_rows(rows)),
                             failed=lambda info: applog.log("wizard", f"library rows: {info[0]}"))

    # --- Mado-O: the load screen, then the sort screen (Sonic 2026-10-30) ------------------------------------------ #
    # After page 3's *Next* with folders (or YouTube's links alone): the read runs behind the pages (ONB-2) — the first
    # scan, the covers from disk, the indexing, and the waits for page 2's sync and YouTube's videos, each with its
    # count (`sort_screen.LoadScreen`, shown only inside a page that waits on it); *What are you watching right now?*
    # then opens the sort of every title in New arrivals (`sort_screen.SortScreen`, over the wizard: `_cover`). Each
    # step is the service that owns it; *Stop* keeps what is done; a step with nothing to do is passed by.
    def _cover(self, widget):
        """`widget` over the whole wizard (None: nothing), the one before it gone."""
        old, self.covered = self.covered, widget
        if widget is not None:
            widget.setParent(self)
            widget.setGeometry(self.rect())
            widget.show()
            widget.raise_()
            widget.setFocus(Qt.FocusReason.OtherFocusReason)
        if old is not None and old is not widget and not sip.isdeleted(old):
            held = self.focusWidget()
            if widget is None and held is not None and (held is old or old.isAncestorOf(held)):
                self.setFocus(Qt.FocusReason.OtherFocusReason)     # the keyboard to setup itself, whose Enter is *Next*:
            old.hide()                                    # a hide gave it to *Finish later*, where Enter does nothing
            qpress.let_go(old)                            # (a sort screen hears its own DeferredDelete: Qt-C2)
        QApplication.postEvent(self, QEvent(QEvent.Type.LayoutRequest))   # the window's room asked again (`_Cover`)

    def minimumSizeHint(self):
        """Its own, and the room of what covers it (the load and sort screens are placed by geometry, outside its
        layout): the window's minimum makes room for both (`first_run._Cover`)."""
        hint = super().minimumSizeHint()
        covered = getattr(self, "covered", None)
        if covered is not None and not sip.isdeleted(covered):
            hint = hint.expandedTo(covered.minimumSizeHint())
        return hint

    def _covered_wraps(self):
        covered = getattr(self, "covered", None)
        return covered if covered is not None and not sip.isdeleted(covered) and covered.hasHeightForWidth() else None

    def hasHeightForWidth(self):
        return super().hasHeightForWidth() or self._covered_wraps() is not None

    def heightForWidth(self, width):
        """(As `minimumSizeHint`: the height its own words and its cover's take at `width`.)"""
        own = super().heightForWidth(width) if super().hasHeightForWidth() else -1
        covered = self._covered_wraps()
        return own if covered is None else max(own, covered.heightForWidth(width))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.covered is not None and not sip.isdeleted(self.covered):
            self.covered.setGeometry(self.rect())

    def _load_screen(self):
        """The read's load screen (ONB-2: kept for the page that waits on it, `waiting`), or None."""
        from app.qt import sort_screen
        screen = self.waiting
        return screen if isinstance(screen, sort_screen.LoadScreen) and not sip.isdeleted(screen) else None

    @property
    def _load(self):
        """The load's state ({"step", "ids", "stopped", "indexed", "since"}: `sort_screen.LoadRun.state`), or None."""
        run = self._run
        return run.state if run is not None and not run.ended else None

    @_load.setter
    def _load(self, value):
        if value is None:
            run, self._run = self._run, None
            if run is not None and not sip.isdeleted(run):
                run.ended = True                          # (its cover is the wizard's: whoever set None took it off)
                run.deleteLater()

    def _load_begin(self):
        """The load's one sequence (`sort_screen.LoadRun`, P12), its setup-only waits wired in — ONB-2: behind the
        pages, its screen shown only inside a page that waits on it (`waits`); its end is the read's (`_read_ready`),
        and the sort opens from *What are you watching right now?* (`_watch`)."""
        from app.qt import sort_screen
        self._end_read()
        self._read_done = False
        self._run = sort_screen.LoadRun(self.shell, self._behind_cover, door="setup", stop_scan=self.stop_reading,
                                        language=lambda: self.language, sort=lambda: self._load_sort(),
                                        empty=self._load_empty, sync_running=lambda: self._sync_running,
                                        fetching=lambda: self.fetching is not None, long_read=self._load_long,
                                        parent=self, behind=True, told=self.alive(self._read_told))
        screen = self._run.begin()
        if self.fetching is not None:                     # alpha 8: YouTube's line beside the task, from the start
            screen.set_side(S.YOUTUBE_FETCHING.format(what=_count(S.YOUTUBE_VIDEOS, self.fetching["links"])))

    def _load_long(self, screen):
        """Mado-FU2 (Fresh-U 19a, Sonic 2026-11-13; was page 3's): the load's first long read asks *Use every core* on
        the load screen — shown as saved, saved the moment it flips; its words in its hover, no line under it."""
        row = SwitchRow(S.EVERY_CORE, "", S.EVERY_CORE_TIP)
        row.switch.set_quiet(bool(self._settings().get("use_every_core", False)))
        row.switch.toggled.connect(self.use_every_core)
        screen.add_offer(row)

    def _load_said(self, said):
        """The scan's progress, as page 3 hears it: the wait, the copy's count, or what it found."""
        if self._run is not None:
            self._run.said(said)

    def _load_stop(self):
        """*Stop*: the step under way keeps what it did and the sorting comes up (`LoadRun.stop`)."""
        if self._run is not None:
            self._run.stop()

    def _load_scanned(self, result):
        """The scan ended: nothing taken in — the page again, with what it says (a refusal, nothing found), unless
        YouTube's videos came or still come (alpha 8); else the load's next step."""
        run = self._run
        if run is None or run.state is None:
            return
        ids = list((result or {}).get("ids") or ())
        if not ids and (self.fetching is not None or self.youtube_came):
            run.state["ids"] = ids
            self._load_youtube()
            return
        self._read_ids = list(ids)                        # (D1's line after the sort: `_watching_sorted`)
        run.scanned(ids)
        if run.behind:
            self._show_wait()                             # (*Watching now* waited for the scan alone)

    def _load_empty(self):
        self._end_read()
        self._read_done = True                            # (nothing came: *Watching now* passed by, *Your list* says so)
        self._show_wait()

    def _load_indexed(self, language):
        if self._run is not None:
            self._run.indexed(language)

    def _synced_now(self):
        self._sync_running = False
        if self._run is not None and not self._gone and not sip.isdeleted(self):
            self._run.synced()

    def _load_youtube(self):
        if self._run is not None:
            self._run.youtube()

    def _load_sort(self):
        """The read's last step ended (ONB-2): the read's end — the sort opens after *What are you watching right
        now?* (`_watch`), never over the read."""
        if self._run is not None:
            self._read_ready()

    def _offer_cards(self, ids):
        """The sort's end, in order, once its last places are saved (setup's sort, behind or covered): the window's
        indexer asked — the shows it put in Current count now (ONB-FIX: the read's words step came before the sort,
        when a plain folder's shows were all in New arrivals, which it doesn't count: *Your list*'s numbers come from
        this run, `_indexed`) — then D1's cards line looked for; then *Your start* decided from that saved line
        (`read_start_offered`: never a look taken before the line was written)."""
        language, shell = self.language, self.shell
        self._offer_seq += 1
        seq, self._offering = self._offer_seq, True

        def offered(_yes):
            self.alive(self._cards_offered)(seq)          # (first: a Needs you that can't redraw never holds it)
            needs = getattr(shell, "needs_you", None)
            try:
                if needs is not None and not sip.isdeleted(needs):
                    needs.refresh()
            except Exception as e:
                applog.log("wizard", f"needs you after sorting: {e}")
        offer = getattr(self.api, "sorted_offer", None)
        services = getattr(shell, "services", None)
        writer, chores = getattr(services, "writer", None), getattr(services, "chores", None)

        def once_saved(language, ids):
            """(A worker.) Once the sort's last places are saved (the writer idle; at most SAVED_WAIT s) — *Done*
            pressed straight after a key never asks before its place landed: the indexer, then D1's check."""
            end = time.monotonic() + SAVED_WAIT
            while writer is not None and writer.pending() and time.monotonic() < end:
                time.sleep(0.05)
            if chores is not None:
                try:
                    chores.index(force=True)              # (returns at once: one check, one indexer at a time)
                except Exception as e:                    # (no count now: D1's line is still looked for)
                    applog.log("wizard", f"the indexer after sorting: {e}")
            return offer(language, ids) if callable(offer) else False

        def failed(info):
            applog.log("wizard", f"cards line after sorting: {info[0]}")
            offered(False)
        bridge.run_in_worker(once_saved, language, list(ids), then=offered, failed=failed)

    def _cards_offered(self, seq):
        """The sort's end is saved (D1's line written or not): *Your start* is decided now, from the saved line."""
        if seq == self._offer_seq:
            self._offering = False
            self.read_start_offered()
    # --- end Mado-O

    # --- ONB-2: the read behind the pages (Sonic § 102, ~13:4x: setup goes on; a loading page only where it's needed)
    def _end_read(self):
        """The read's run let go (its state gone; the indexer goes on in the window) and its screen off the pages."""
        self._load = None
        self._set_wait(None)

    def _behind_cover(self, widget):
        """The behind run's `cover`: its load screen kept for the page that waits (None: gone)."""
        from app.qt import sort_screen
        self._set_wait(widget if isinstance(widget, sort_screen.LoadScreen) else None)

    def _set_wait(self, screen):
        old, self.waiting = self.waiting, screen
        if old is not None and old is not screen and not sip.isdeleted(old):
            self.stack.removeWidget(old)
            old.hide()
            qpress.let_go(old)
        if screen is not None and old is not screen:
            self.stack.addWidget(screen)
        self._show_wait()

    def waits(self):
        """What the page shown waits on from the read, or None: *Watching now* the scan (its shows), *Your list* the
        whole read (every word, Anki's known words, YouTube's videos). Never another page: they need nothing of it."""
        run = self._run
        if run is None or not run.behind or run.ended or run.state is None or self._read_done:
            return None
        pid = self.page.id
        if pid == WatchingPage.id and self.waits_scan():
            return run.state["step"]
        if pid == "level":
            return run.state["step"]
        return None

    def _show_wait(self):
        """The page, or its load screen in its place (the steps, *Back* and *Finish later* stay live)."""
        if not hasattr(self, "btn_next"):
            return
        screen = self.waiting
        want = screen if (screen is not None and not sip.isdeleted(screen) and self.waits() is not None) else None
        current = self.stack.currentWidget()
        if want is not None and current is not want:
            self.stack.setCurrentWidget(want)
        elif want is None and current is not self.stack.widget(self.index):
            self.stack.setCurrentIndex(self.index)
            self.page.entered()                           # (it waited: what it shows is read now)
        if want is None and self._read_said and self.say_line.accessibleName() == self._read_said:
            self.say("")
            self._read_said = None
        self.paint_footer()

    def _read_told(self, text):
        """A step's line: on the load screen, and in the footer of a page that doesn't wait (the read goes on)."""
        if text != self._read_said and self.waits() is None and self.page.id not in ("shows", StartPage.id) and \
                (not self.say_line.accessibleName() or self.say_line.accessibleName() == self._read_said):
            self._read_said = text
            self.say(text)

    def _read_ready(self):
        """The behind read reached its end (or *Stop*): what it read is kept, a waiting page shows itself."""
        self._read_done = True
        self._end_read()
        if self.page.id == "level":
            self.read_numbers(fresh=True)

    def _warn(self, pid, on):
        warned = set(self.steps.warned)
        (warned.add if on else warned.discard)(pid)
        self.steps.set_state(self.index, self.passed, self.shown(), warned)

    # --- ONB-3: *What are you watching right now?* ----------------------------------------------------------------- #
    def _arrival_view(self):
        return self.shell.__dict__.get("_arrivals_view")

    def _arrival_keys(self):
        view = self._arrival_view()
        return tuple(r.key for r in getattr(view, "arrivals", None) or ()) if view is not None else ()

    def _watch_needed(self):
        """*Watching now* has something to offer: the read still finding shows, its scan or YouTube's fetch having
        taken some in (the window's view may not have them yet), or New arrivals holding a title."""
        if self.waits_scan() or self._read_ids or self.youtube_came:
            return True
        view = self._arrival_view()
        return bool(view is not None and any(getattr(r, "group", "new") != "watched"
                                             for r in getattr(view, "arrivals", None) or ()))

    def waits_scan(self):
        """The read is still finding the shows: its scan, or YouTube's videos when no folder brought any."""
        run = self._run
        if run is None or not run.behind or run.ended or run.state is None or self._read_done:
            return False
        step = run.state["step"]
        return step == "scan" or (step == "youtube" and not self._read_ids and self.fetching is not None)

    def read_watching(self):
        """The newest shows on a worker (`watching_rows` over the view's New arrivals) — once the scan has ended."""
        if self.waits_scan() or not callable(getattr(self.api, "watching_rows", None)):
            return
        view = self._arrival_view()
        rows = list(getattr(view, "arrivals", None) or ()) if view is not None else []
        page = self.by_id[WatchingPage.id]
        keys = tuple(r.key for r in rows)
        if page.rows is not None and keys == self._watch_keys:
            return                                        # (Back and Next again, the same view: its tiles stand)
        self._watch_keys = keys
        total = sum(1 for r in rows if getattr(r, "group", "new") != "watched")     # (the sort's titles, the pick's)
        self._watch_seq += 1
        seq, language = self._watch_seq, self.language
        bridge.run_in_worker(self.api.watching_rows, language, rows,
                             then=self.alive(lambda got: seq == self._watch_seq and language == self.language
                                             and page.show_newest(got, total)),
                             failed=self.alive(lambda info: (applog.log("wizard", f"watching rows: {info[0]}"),
                                                             page.show_newest([r for r in rows if getattr(
                                                                 r, "group", "new") != "watched"][:len(page.tiles)],
                                                                 total))))

    def search_watching(self, query):
        if not callable(getattr(self.api, "watching_search", None)):
            return
        page = self.by_id[WatchingPage.id]
        view = self._arrival_view()
        language, rows = self.language, list(getattr(view, "arrivals", None) or ()) if view is not None else []
        bridge.run_in_worker(self.api.watching_search, language, rows, query,
                             then=self.alive(lambda got: language == self.language and page.show_found(query, got)),
                             failed=lambda info: applog.log("wizard", f"watching search: {info[0]}"))

    def _watch(self, answers):
        """*Next* on *Watching now*: the pick to the top of Current (New arrivals' own call; *I'm on* marks the
        episodes before it watched), then the sort for the rest, its Current picks in under the show."""
        from app.qt import arrivals, sort_screen
        page = self.by_id[WatchingPage.id]
        page.keep()
        row, episode = answers.get("row"), answers.get("episode") or 0
        moves = getattr(self.shell, "moves", None)
        placed = self._watch_placed                       # (key, episode, its last id): placed by an earlier Next
        after = placed[2] if placed is not None else None     # (None of these after a pick: the sort goes under it)
        if row is not None and moves is not None and (placed is None or placed[:2] != (row.key, episode)):
            from app.services import setup_wizard
            said = S.WATCH_PLACED.format(title=row.title)
            writer = getattr(getattr(self.shell, "services", None), "writer", None)
            try:                                          # (a pick that can't be written: logged, the sort comes)
                last = setup_wizard.watching_place(
                    lambda ids, where: arrivals.give_place(moves, said, ids, where, keys=(row.key,), toast=False),
                    lambda ids: writer.set_watched(ids, label=said) if writer is not None else None,
                    row, episode)
            except Exception as e:
                applog.log("wizard", f"watching pick: {e}")
                last = None
            if last is not None:
                self._watch_placed, after = (row.key, episode, last), last
        view = self._arrival_view()
        left = [r for r in getattr(view, "arrivals", None) or () if row is None or r.key != row.key]
        if not left:
            self._watching_sorted()
            return
        screen = sort_screen.SortScreen(self.shell, door="setup", after=after)
        screen.closed.connect(self.alive(self._watching_sorted))
        self._cover(screen)

    def _watching_sorted(self, _how=None):
        """The sort's *Done* (or nothing left to sort): D1's cards line looked for, then *Your list*."""
        self._cover(None)
        self._offer_cards(self._read_ids)
        self._advance()

    # --- Anki Miner (page 5) -------------------------------------------------------------------------------------------- #
    def look_miner(self, control=None):
        """Anki Miner's look on a worker; page 5 repaints from it. `control`: *Check again*, pressed (its arc turns
        until the newest look answers, round 8 row 45)."""
        self._pressed(control, "_miner_press")
        self._miner_seq += 1
        seq, language = self._miner_seq, self.language

        def looked(look):
            if seq == self._miner_seq and language == self.language:
                self._unpress("_miner_press")
                self.pages[4].show_look(look)

        def broke(info):
            applog.log("wizard", f"Anki Miner's look: {info[0]}")
            if seq == self._miner_seq:
                self._unpress("_miner_press", failed=True)
        bridge.run_in_worker(self.miner.look, thaw(self._settings()), language, then=self.alive(looked),
                             failed=self.alive(broke))

    def install_miner(self):
        """*Install Anki Miner…*: its route on a worker (Sonic's yes, 2026-10-15: the installer from Anki Miner's GitHub
        release). Before any byte the worker asks here, in the window (`confirm.ask`: *Download* · *Not now*), and waits
        for the answer on its own thread; the download shows its progress with *Cancel* on the page; when the route
        ends the page looks again (`installer-closed`, `busy`) or offers *Check again* (`opened-releases`)."""
        if self.installing is not None or self._stopped:
            return
        page = self.pages[4]
        cancel = threading.Event()
        self.installing = cancel
        p = qpress.begin(page.btn_install, "wizard:install", win=self)    # round 8 row 45: its arc, never greyed
        progress = bridge.Relay(self)
        progress.said.connect(lambda done_total: self.alive(page.show_progress)(*done_total))
        ask = _AskFromWorker(self)
        page.show_progress(None, None)

        def done(answer):
            self.installing = None
            if p is not None:
                qpress.end(p, self)
            self._unpress("_cancel_press")
            progress.deleteLater()
            ask.deleteLater()
            page.show_progress(None, None)
            self.install_opened = self.install_opened or answer == "opened-releases"
            page.show_busy(answer == "busy")
            # `cancelled`: the learner's own Cancel, no browser (the route's result once M's route returns it: the
            # W-fix notes, For the lead)
            self.say({"opened-releases": S.INSTALL_OPENED, "cancelled": S.INSTALL_STOPPED}.get(answer, ""))
            if answer != "declined":
                self.look_miner()

        def failed(info):
            self.installing = None
            if p is not None:
                qpress.end(p, self, failed=True)
            self._unpress("_cancel_press")
            page.show_progress(None, None)
            self.say(str(info[0]))
        registry = getattr(self.services, "registry", None)
        install = getattr(self.miner, "install_as_job", None)
        if install is not None and registry is not None:            # the bar lists it once the learner says yes
            install_it = lambda: install(registry, lambda d, t: progress.call((d, t)), cancel, lambda _r: None, confirm=ask)
        else:
            install_it = lambda: self.miner.install(lambda d, t: progress.call((d, t)), cancel, lambda _r: None, confirm=ask)
        begin, settings, language = getattr(self.miner, "begin_rebuild", None), thaw(self._settings()), self.language
        said = bridge.Relay(self.shell)
        said.said.connect(lambda text: windows.say_in_bar(self.shell, text))

        def run():
            answer = install_it()
            if answer == "installer-closed" and begin is not None and begin(settings):
                from app.qt import first_run          # an update: its dictionaries made ready in the same press
                first_run.rebuild_dictionaries(said.call, registry, settings, language)
            return answer
        bridge.run_in_worker(run, then=self.alive(done), failed=self.alive(failed))

    def open_miner_window(self):
        """AM-DICT: *Open Anki Miner* for the learner's own dictionaries (its *Reimport All*), on a worker; never a
        second window beside an open one."""
        settings, found = thaw(self._settings()), {}

        def target():
            from app.connect import anki_miner
            found["open"] = anki_miner.window_open()
            return None if found["open"] else anki_miner.find(settings)
        qpress.open(self, target, control=self.pages[4].btn_open, key="wizard:open-miner",
                    then=lambda opened: None if opened else self.say(
                        S.MINER_ALREADY_OPEN if found["open"] else S.MINER_NOT_FOUND),
                    failed=lambda info: self.say(S.MINER_NOT_OPENED.format(info[0])))

    def finish_miner_setup(self):
        """*Finish its setup* (A4M1-2, lean taken — PROVISIONAL): Anki Miner's own setup run by Surasura on a worker
        (`anki_miner_setup.finish_setup_as_job`: the bottom bar lists it), the button's arc turning until it ends; then
        the bar says how it went and the page looks again. No Cancel: it can't be stopped part-way."""
        if self.setting_up or self.installing is not None or self._stopped:
            return
        self.setting_up = True
        page = self.pages[4]
        p = qpress.begin(page.btn_setup, "wizard:miner-setup", win=self)
        settings, language, chosen = thaw(self._settings()), self.language, page.chosen()
        save = getattr(getattr(self.services, "settings", None), "set", None)    # Surasura's own profile's name

        def done(answer):
            self.setting_up = False
            if p is not None:
                qpress.end(p, self, failed=answer[0] in ("failed", "busy", "missing"))
            if answer[0] == "failed":
                self.setup_failed = True    # review A2-3 / A2-5: not offered again here (the service: this session)
            # A4M1-2b: chosen here, never in Anki Miner — and only on the language it was asked for (review: a
            # language switched while the setup ran never gets the other's decks)
            if answer[0] != "busy":         # busy: the choice stays for the next press (intent keeper)
                page.show_ask(answer[1] if answer[0] == "ask" and language == self.language else None)
            # choice 86: the new deck taken joined this language's known-words decks — page 2 keeps it, so a Back and
            # Next there never writes its list without it (review MUST)
            from app.connect import miner_settings
            taken = (chosen or {}).get("deck")
            if answer[0] in ("set-up", "ask") and language == self.language and taken == \
                    miner_settings.new_deck(language):
                self.pages[1].keep_deck(chosen["deck"])
            detail = answer[1] if isinstance(answer[1], str) else (answer[1] or {}).get("said") or ""
            if answer[0] in ("set-up", "ask", "busy") and detail:      # busy: what it set before (review)
                detail = " " + detail
            self.say(S.SETUP_SAID.get(answer[0], "").format(detail=detail))
            self.look_miner()

        def failed(info):
            self.setting_up = False
            if p is not None:
                qpress.end(p, self, failed=True)
            self.say(str(info[0]))
        registry = getattr(self.services, "registry", None)
        # round 2 R2-3: on a daemon thread of its own, never the window's pool — Anki Miner's setup may outlive the
        # window (it finishes by itself), and the quit never waits for a pool worker stuck on it
        ended = bridge.Relay(self)
        ended.said.connect(lambda result: self.alive(done if result[0] == "answer" else failed)(result[1]))
        miner = self.miner

        def run():
            try:
                ended.call(("answer", miner.finish_setup_as_job(registry, settings, language, chosen=chosen,
                                                                save=save)))
            except Exception as e:
                ended.call(("failed", (e,)))
        threading.Thread(target=run, name="anki-miner-setup", daemon=True).start()

    def cancel_install(self):
        """*Cancel*: the download stops between its pieces; the button's arc turns until the route has ended (round 8
        row 45)."""
        if self.installing is not None:
            self._pressed(self.pages[4].btn_cancel, "_cancel_press")
            self.installing.set()

    def open_star(self, control=None):
        """The ⭐ page in the browser, opened on a worker (`press.open`: never the window's thread), `control`'s arc
        turning meanwhile."""
        qpress.open(self, self.miner.STAR_URL, control=control)

    def open_discord(self, control=None):
        """Surasura's Discord in the browser (the last page's line), as `open_star` opens its page."""
        qpress.open(self, settings_strings.DISCORD_URL, control=control)

    # --- the level and Generate (page 6) ----------------------------------------------------------------------------- #
    def read_numbers(self, fresh=False):
        """`level_numbers` on a worker; `fresh` (the page shown): its asking-again starts at its shortest wait."""
        if fresh:
            self._count_wait = COUNT_AGAIN_MS
        self._numbers_seq += 1
        seq, language = self._numbers_seq, self.language
        count, chores = self.api.level_numbers, getattr(getattr(self.shell, "services", None), "chores", None)

        def read(settings, language):
            numbers = count(settings, language)
            return numbers, _index_reading(chores, numbers)
        bridge.run_in_worker(read, thaw(self._settings()), language,
                             then=self.alive(lambda got: self._numbers(got, seq, language)),
                             failed=self.alive(lambda info: self._numbers_failed(info, seq, language)))

    def _numbers(self, got, seq, language):
        if seq != self._numbers_seq or language != self.language:
            return
        numbers, reading = got
        self.by_id["level"].show_numbers(numbers, reading)
        if not self.by_id["level"].counted():                   # still counting (or no shows yet): asked again while shown,
            self._count_later(seq)                        # each time twice as long after, and when the indexer ran

    def _numbers_failed(self, info, seq, language):
        """A count that raised: logged, and asked again as one not ready yet (Disc-T1: never *Counting* for good)."""
        applog.log("wizard", f"level numbers: {info[0]}")
        if seq == self._numbers_seq and language == self.language and not self.by_id["level"].counted():
            self._count_later(seq)

    def later(self, ms, fn):
        QTimer.singleShot(ms, fn)

    def _count_later(self, seq):
        wait = self._count_wait
        self._count_wait = min(COUNT_MOST_MS, wait * 2)
        self.later(wait, self.alive(lambda: self._count_tick(seq)))

    def _count_tick(self, seq):
        if self.page.id != "level" or seq != self._numbers_seq:
            return                                        # the page left, or asked again since
        if self.window().isMinimized():
            self.later(self._count_wait, self.alive(lambda: self._count_tick(seq)))      # nothing asked while away
            return
        self.read_numbers()

    def _indexed(self, language):
        """(`bridge.indexed`) The indexer ran: page 6, still counting for that language, asks at once (IK-18); the
        load screen's indexing step looks whether its work is done."""
        if not self._gone and not sip.isdeleted(self):
            self._load_indexed(language)
        if (not self._gone and not sip.isdeleted(self) and self.page.id == "level" and language == self.language
                and not self.by_id["level"].counted()):
            self.read_numbers()

    def _generate(self, answers):
        """**Generate**: the level saved, setup finished (`onboarding_completed`), the window's Generate asked; the
        footer says *Making your list…* with the hairline until that run ends, then the wizard closes onto Current."""
        self._save("level", answers)
        self._finish()
        self.generating = True
        self._saw_busy = False
        self.hairline.set_value(0.0)
        self.say(S.MAKING)
        self.paint_footer()
        b = getattr(self.shell, "bridge", None)
        if b is not None:
            b.generate_changed.connect(self._generate_state)
        bridge.run_in_worker(self.api.generate, self.services, then=self.alive(self._accepted),
                             failed=self.alive(lambda info: self._accepted(False, str(info[0]))))
        if self._start_offered:                           # ONB-1: on to *Your start* at once, the list made behind
            self.say(S.MAKING_SHORT_NO_PCT)
            self._advance()

    def _accepted(self, ok, why=None):
        if ok:
            return
        windows.say_in_bar(self.shell, why or S.NOT_STARTED)
        if self.page.id != StartPage.id:
            self._close("done")
            return
        self.generating = False                           # *Your start* stays: its *Start* doesn't need the list
        self.hairline.set_value(None)
        self.say(why or S.NOT_STARTED)
        self.paint_footer()

    def _generate_state(self, state):
        """The window's Generate, heard as the header hears it (`bridge.generate_changed`)."""
        if self._gone or not self.generating or getattr(state, "quiet", False):
            return                                        # an automatic run's states are never the learner's (AD-7)
        name = getattr(state, "state", None)
        if name in BUSY:
            self._saw_busy = True
            from app.services import generate as generate_module
            pct = generate_module.percent(state)
            self.hairline.set_value(0.0 if pct is None else pct / 100.0)
            if self.page.id == StartPage.id:
                self.say(S.MAKING_SHORT.format(pct=pct) if pct is not None else S.MAKING_SHORT_NO_PCT)
            else:
                self.say(S.MAKING_PCT.format(pct=pct) if pct is not None else S.MAKING)
        elif self._saw_busy:
            self.hairline.set_value(1.0)
            if self.page.id != StartPage.id:
                if self._start_pending():                 # ONB-FIX: *Your start* not decided yet: the close waits
                    self._made_unseen = True              # for it (`_start_looked`)
                    return
                self._close("generated")
                return
            self._made()

    def _made(self):
        """ONB-1: the list is made under *Your start*; the page stays for its yes."""
        self._made_unseen = False
        self.generating = False
        self.hairline.set_value(None)
        self.say("")
        self.paint_footer()
        self.read_start(again=True)                       # (its cards are counted now)

    # --- ONB-1: *Your start* (page 7, while D1's first cards wait for a yes) ----------------------------------------- #
    def _start_pending(self):
        """ONB-FIX: *Your start* isn't decided yet — the sort's end still being saved, or a look still out."""
        return self._offering or self._start_asking > 0

    def read_start_offered(self):
        """(*Your list* shown, and once the sort's end is saved.) Is *Your start* next (`start_offered`, a small file
        read)? On a worker; the steps follow. Never while the sort's end is being saved: it asks once D1's line is
        written (`_cards_offered`), so the look reads the saved line."""
        offered = getattr(self.api, "start_offered", None)
        if offered is None or self.resort is not None or self._offering:
            return
        language = self.language
        self._start_asking += 1

        def failed(info):
            applog.log("wizard", f"your start: {info[0]}")
            self._start_looked(False, language)
        bridge.run_in_worker(offered, thaw(self._settings()), language,
                             then=self.alive(lambda got: self._start_looked(got, language)),
                             failed=self.alive(failed))

    def _start_looked(self, offered, language):
        """The look's answer: the steps follow on *Your list*. Generate pressed before it came: on to *Your start* now,
        as the press would have gone (or, the list already made with no start to offer, closed as it would have)."""
        self._start_asking = max(0, self._start_asking - 1)
        offered = bool(offered)
        if language == self.language and self.page.id == "level" and offered != self._start_offered:
            self._start_offered = offered                 # (*Your start* itself never changed under it: not on "level")
            self.steps.set_state(self.index, self.passed, self.shown())
            if offered and self.generating:
                if not self._made_unseen:
                    self.say(S.MAKING_SHORT_NO_PCT)
                self._advance()
                if self._made_unseen:
                    self._made()
                return
        if self._made_unseen and not self._start_pending() and self.page.id == "level":
            self._close("generated")

    def read_start(self, again=False):
        """*Your start*'s numbers on a worker: the episodes each start covers (`start_items`, once a page entry; `again`
        keeps them), then `start_numbers` against the window's view. One read at a time; a change meanwhile reads once
        more after it (the view can be 20k episodes: never on this thread, never a pile of reads)."""
        page = self.by_id["start"]
        if self._start_reading:
            self._start_again = True
            return
        self._start_reading, self._start_again = True, False
        self._start_seq += 1
        seq, language, api = self._start_seq, self.language, self.api
        items = page.items if again and page.items is not None else None
        reader = getattr(self.services, "library", None)
        per_day = self._settings().get("words_per_day")

        def read():
            got = items if items is not None else api.start_items(language)
            return got, api.start_numbers(got, reader.view() if reader is not None else None, per_day)

        def failed(info):
            applog.log("wizard", f"your start's numbers: {info[0]}")
            self._start_read(None, seq, language)
        bridge.run_in_worker(read, then=self.alive(lambda got: self._start_read(got, seq, language)),
                             failed=self.alive(failed))

    def _start_read(self, got, seq, language):
        self._start_reading = False
        page = self.by_id["start"]
        if got is not None and seq == self._start_seq and language == self.language:
            page.items, numbers = got
            page.show_numbers(numbers)
        if self._start_again and self.page.id == StartPage.id:
            self.read_start(again=True)

    def _hear(self):
        """Follow the views of the library the window shows now (its bridge: a language switch makes another and stops
        the old one — `settings_store`'s rule). ONB-FIX c: setup heard only the bridge it opened with, so after page
        1's zh *Watching now* got its tiles only when New arrivals was full as it opened (train 96's stress red). Each
        page reads the view as it is when it opens (`entered`), so a switch (page 1 only) needs no read of its own."""
        heard = getattr(self.shell, "library_bridge", None)
        if heard is self._heard:
            return
        old, self._heard = self._heard, heard
        if old is not None and not sip.isdeleted(old):
            for slot in (self._added, self._library_moved):
                try:
                    old.library_changed.disconnect(slot)
                except (TypeError, RuntimeError):     # never connected, or already gone
                    pass
        if heard is not None:
            heard.library_changed.connect(self._added)
            heard.library_changed.connect(self._library_moved)

    def _library_moved(self, _view=None):
        """(`library_changed`) The window's view moved — the list being made: *Your start*'s numbers again; the read's
        shows reaching New arrivals: *Watching now*'s tiles again (ONB-3: the scan ends before the window's view has
        them)."""
        if self._gone or sip.isdeleted(self):
            return
        if self.page.id == StartPage.id:
            self.read_start(again=True)
        elif self.page.id == "known":
            self.page.show_loans()
        elif self.page.id == WatchingPage.id and self.waits() is None and self._watch_keys != self._arrival_keys():
            self.read_watching()

    def _start(self, answers):
        """*Start*, the yes: the start written through its owners (`save(START)`: *Keep up to*, PRESTUDIED-MINE's
        switch), then on a worker the settings flushed and D1's line answered with the start's mine line
        (`start_cards`: Connect makes that many episodes' cards). Its arc turns on *Start* from the press; done, the
        wizard closes (the list, if still being made, goes on in the window's header)."""
        if self._starting is not None or self._gone or not self._save(StartPage.id, answers):
            return
        start, language, api, settings = answers.get("start"), self.language, self.api, self.services.settings

        def run():
            settings.flush(10)                            # (Connect reads the cap from the file)
            return api.start_cards(language, thaw(settings.get()), start)
        self._starting = qpress.run(self.btn_next, "wizard:start", run, then=self.alive(self._started),
                                    failed=self.alive(self._start_failed), win=self)

    def _started(self, _ids):
        try:
            made = strings.NEEDS_FIRST_CARDS_MADE         # (D1's own words: cards made by themselves from now on)
            if settings_manager.paused(self._settings() or {}, "miner"):
                made = strings.NEEDS_FIRST_CARDS_MADE_PAUSED      # (nothing starts while Anki Miner is paused)
            windows.say_in_bar(self.shell, made)
        finally:
            self._close("started")                        # (never a wizard held by its own *Start*)

    def _start_failed(self, info):
        applog.log("wizard", f"your start: {info[0]}")
        windows.say_in_bar(self.shell, S.START_FAILED)
        self._close("done")                               # (D1's card stays in *Needs you*: its answer taken back)


class _AskFromWorker(QObject):
    """The install's `confirm`: called on the route's worker, it asks the GUI thread for the in-window confirmation and
    waits there — on the worker, never the GUI thread — for the answer (No when the wizard closes meanwhile)."""
    asked = pyqtSignal()

    def __init__(self, wiz):
        super().__init__(wiz)
        self.wiz = wiz
        self._event = threading.Event()
        self._answer = False
        self.reimport, self.again = [], []
        self.card = None
        self.asked.connect(self._ask, Qt.ConnectionType.QueuedConnection)
        self._gate = bridge.Gate(self)                    # the worker reaches it only so (`bridge.Gate`)
        # the wizard gone with its window (a question's card answers nothing then): the worker waits no longer
        wiz.destroyed.connect(lambda *_a, event=self._event: event.set())

    def __call__(self):
        self._event.clear()
        self._answer = False
        from app.connect import am_release
        # AM-DICT (this worker's read): named before the yes
        self.reimport, self.again = am_release.reimports(), am_release.downloads_again()
        self._gate.emit("asked")
        if not self._gate.open:                           # the wizard is gone
            return False
        self._event.wait(ASK_WAIT_S)
        return self._answer

    def _ask(self):
        if sip.isdeleted(self.wiz) or self.wiz._gone or self.wiz._stopped:
            self.answer_now(False)
            return
        self.card = confirm.ask(self.wiz, S.INSTALL_ASK_TITLE, S.install_body(self.reimport, self.again), S.INSTALL_ASK_YES,
                                S.install_yes_tip(self.reimport), no=S.INSTALL_ASK_NO, no_tip=S.INSTALL_ASK_NO_TIP,
                                on_answer=self.answer_now)
        # a card dropped with its window (✕, a hide) answers nothing: its end is the No (AD-4) — after a yes, nothing
        self.card.destroyed.connect(lambda *_a: self.answer_now(False))

    def answer_now(self, yes):
        """The answer, the first one only (a card's end after *Download* never turns it to No)."""
        if self._event.is_set():
            return
        self._answer = bool(yes)
        self._event.set()


def sync_line(result):
    """The first sync's result in words (the Anki window's own lines)."""
    from app import anki_window as AW
    kind, n = AW.result_view(result)
    if kind == "error":
        return n.get("text") or ""
    if kind == "synced":
        return strings.ANKI_SYNCED.format(**n)
    return ""
