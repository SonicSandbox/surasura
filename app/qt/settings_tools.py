"""Settings' Tools screen (the Settings revamp, S13–S15; Tools r2, ratified 2026-12-15): the shelf, each tool's panel
under its own row, and the quiet list beside it. The page (`settings_page`) keeps its catalog rows, its writes, its
search and its reveal; this file lays the `tools` chapter's rows out as tools.

- **`ToolsSlab`** — the `tools` chapter's slab (a `Slab`): *Your tools* as its title, *N needs you* at its right (the
  amber stone + the count; a press opens the first tool that needs you; none on the tab: ruled). Under it the shelf:
  the apps (`tools_shelf.APPS` + the veiled tile) and, under them, the small tiles (`tools_shelf.SMALL`). A press on a
  tile opens that tool's panel **under its own row** (one at a time; again shuts it); Esc and Back shut it, never the
  window. Each catalog row of the chapter goes into its tool's panel (`ROWS_OF`): the page still builds, shows, hides,
  writes and reveals it as any row. While a search stands the tiles step aside and each tool with a match shows its
  panel with its name over it (a tool found by its name alone: its name).
- **`Tile`** — one tool: its logo (an app) or its glyph (a small tile), its name, ≤ 4 words, one state: a stone in the
  tool's own colour (`theme.SUITE`: Ukai citrine, Piyo jade, hato opal, tsubasa amethyst; Anki Miner and the built-ins
  Surasura's sapphire) and its word. Bright = here, dim = not on this computer, amber = needs you. The open one wears
  the vein under it.
- **`VeiledTile`** — the outline of a torii gate on a dashed setting: no name, no words, no colour, no tooltip, no list
  line, nothing to press (Sonic, 2026-12-15).
- **`ToolsList`** — the quiet list on the Tools side: *Apps* · *In Surasura* and the tools' names; under the pointer the
  state; an amber stone on a line that needs you; the open tool's line lit; a press opens it.

The tiles' states are `app/services/tools_shelf.py`'s (pure). What they read is what the page already holds: the
settings, its look (`ctx`: the modules, `miner_found`, `ukai_on`) and its live reads (`Live.facts`: hato, Ukai); only
tsubasa's version is read here, once, on a worker after the page's first build turn. Nothing is read at the making.
"""
import bisect

from PyQt6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QAbstractButton, QBoxLayout, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy,
                             QVBoxLayout, QWidget)

from app import scrub, theme
from app.qt import applog, bridge, confirm, style
from app.qt import press as qpress
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_frame as frame
from app.qt import settings_tools_strings as T
from app.qt.settings_page import HelpMark, Slab, _alive
from app.services import press as press_service
from app.services import tools_shelf, tools_space, window_idle
from app.services.tools_shelf import APPS, AWAY, HERE, NEEDS, SMALL

# Each tool's catalog rows (the `tools` chapter), in its panel in the catalog's order. A row of the chapter not named
# here is never shown (AniList, More from Houseki: `when=_never` until they exist).
ROWS_OF = {
    "anki_miner": ("anki_miner",),
    "hato": ("hato", "jimaku"),
    # Ukai's three under → UKAI (`PLACE_OF`), then the short watch, Surasura's own (train 146: the Ukai stack's rows)
    # UKAI-SETUP: *Add Ukai to your browser* first, as its stones go (In Chrome → Pair → Lines arrive)
    "ukai": ("ukai_setup", "ukai") + tuple(T.UKAI_ROWS) + ("ukai_short_watch_minutes", "ukai_watch_first"),
    "piyo": ("practice_ai", "practice_keep_rounds", "piyo_phone", "piyo_phone_link"),
    "card_order": ("enable_junban", "junban_scope", "junban_phrases", "junban_off_list", "junban_later_flag",
                   "junban_later_suspend", "junban_auto_reorder", "junban_auto_actions", "put_back"),
    "ai_voice": ("ai_audio",),
    "youtube": ("enable_youtube_transcripts", "youtube_hear_auto", "youtube_line_sound"),
}
TOOL_OF = {row_id: tool for tool, rows in ROWS_OF.items() for row_id in rows}
# S14: where a row stands in its panel (r2) — in the picture, under the stones (the rows that show the tool's state),
# in the fold (⁂ N: Card order's rows under its switch), in AI voice's *On your cards*; any other: the rows
PLACE_OF = {"anki_miner": "picture", "hato": "picture", "ukai": "picture", "ukai_setup": "picture", "ai_audio": "cards",
            **{row_id: "fold" for row_id in ROWS_OF["card_order"][1:]},
            **{row_id: "reach" for row_id in T.UKAI_ROWS}}
UNSHOWN = ("anilist", "more_from_houseki")       # the chapter's rows no tool holds (hidden until they exist)
# A panel's door to the tool's own window, when it has one and no row of its own here (Backfill: its window)
DOORS = {"backfill": "backfill"}
ENDED = (press_service.DONE, press_service.FAILED)   # S15: a press that ended (an owner's remove: Space measures again)
NO_PANEL = ("tsubasa", "torii")                   # nothing to set: its tile opens nothing (tsubasa ships inside)
LOGOS = {"anki_miner": "anki_miner", "hato": "hato", "ukai": "ukai", "piyo": "piyo", "tsubasa": "tsubasa"}


def _f():
    return theme.text_factor(style.current()[1])


def _px(n):
    return round(n * _f())


def _pad(small):
    """A tile's padding (top, bottom, words' side inset), scaled: `theme.SPACING["settings-tool-pad"]`."""
    top, bottom, inset = theme.SPACING["settings-tool-pad-small" if small else "settings-tool-pad"]
    return _px(top), _px(bottom), _px(inset)


def gem_of(tool):
    """A tool's stone colours (base, light, edge): its member's own gem (`theme.SUITE`), else Surasura's sapphire —
    Anki Miner's logo is black and white, and the built-ins are the window's own (r2)."""
    return theme.SUITE.get(tool) or theme.GEM["sapphire"]


def state_words(tile):
    """A tile's state in words ("" when not known yet)."""
    if not tile.say:
        return ""
    return T.STATES[tile.say].format(value=tile.value)


def paint_state_stone(p, centre, side, tool, level, lit=True):
    """The state's stone: the tool's own gem (here and on), a grey one (here and off, or not on this computer), the
    amber one (needs you). Flat, two facets (`sc.paint_gem`)."""
    if level == NEEDS:
        warn = style.qcolor(style.colours()["warn"])
        sc.paint_gem(p, centre, side, side * 1.1, warn, warn.darker(150), warn.lighter(130))
        return
    if level == HERE and lit:
        base, light, edge = gem_of(tool)
        sc.paint_gem(p, centre, side * 0.8, side * 1.1, style.qcolor(light), style.qcolor(base), style.qcolor(edge))
        return
    grey = sc._c("ink-faint")
    sc.paint_gem(p, centre, side * 0.8, side * 1.1, grey, grey.darker(140), grey.lighter(130))


# --- a tile ------------------------------------------------------------------------------------------------------- #
class Tile(QAbstractButton):
    """One tool on the shelf (see the module's doc). `small`: a small tile (glyph and name on one line)."""

    def __init__(self, tool, small, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.small = small
        self.name, self.native, self.line = T.TOOLS[tool]
        self.state = tools_shelf.Tile(True, None, "", "")
        self.opened = False
        self.logo = None
        self._asked = None                        # the logo's (px, dpr) asked for
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor if tool not in NO_PANEL else Qt.CursorShape.ArrowCursor)
        self.setAccessibleName(self.name)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._describe()

    def _describe(self):
        state = state_words(self.state) or T.STATE_UNKNOWN
        if self.tool in NO_PANEL:
            tip = (T.TORII_TIP if self.tool == "torii" else T.TSUBASA_TIP).format(state=state)
        else:
            tip = (T.TILE_TIP_OPEN if self.opened else T.TILE_TIP).format(name=self.name, state=state)
        if self.toolTip() != tip:
            self.setToolTip(tip)
        said = f"{self.line} · {state_words(self.state)}" if self.state.say else self.line
        if self.accessibleDescription() != said:
            self.setAccessibleDescription(said)

    def set_state(self, state):
        """Its state (`tools_shelf.Tile`) — repainted only when it moved."""
        if state == self.state:
            return False
        self.state = state
        self._describe()
        self.update()
        return True

    def set_open(self, opened):
        if opened == self.opened:
            return
        self.opened = opened
        self._describe()
        self.update()

    # --- size ----------------------------------------------------------------------------------------------------- #
    def _logo_px(self):
        return _px(52)

    def sizeHint(self):
        name = QFontMetricsF(sc._font("settings-tile-name")).height()
        line = QFontMetricsF(sc._font("settings-tile-line")).height()
        state = QFontMetricsF(sc._font("settings-state")).height()
        top, bottom, _inset = _pad(self.small)
        if self.small:
            h = top + max(name, _px(26)) + _px(6) + line + _px(7) + state + bottom
        else:
            h = top + self._logo_px() + _px(12) + name + _px(3) + line + _px(14) + state + bottom
        return QSize(_px(150), round(h))

    def minimumSizeHint(self):
        return QSize(_px(96), self.sizeHint().height())

    # --- paint ---------------------------------------------------------------------------------------------------- #
    def _want_logo(self):
        name = LOGOS.get(self.tool)
        if name is None:
            return
        px = _px(24) if self.small else self._logo_px()
        dpr = self.devicePixelRatioF()
        if self._asked == (px, dpr):
            return
        self._asked = (px, dpr)
        from app.qt import logos

        def landed(pixmap, asked=(px, dpr)):
            if _alive(self) and self._asked == asked:
                self.logo = pixmap
                self.update()
        logos.logo(name, px, landed, dpr=dpr)

    def paintEvent(self, _event):
        self._want_logo()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect())
        radius = theme.RADII["settings-tile"]
        sc.paint_cut(p, rect, radius)
        bright = self.state.level != AWAY
        hover = self.underMouse() and self.tool not in NO_PANEL
        p.setOpacity(1.0 if bright else 0.5)
        if self.small:
            self._paint_small(p, rect, hover)
        else:
            self._paint_app(p, rect, hover)
        p.setOpacity(1.0)
        if self.opened:                                    # the open tool: the vein under it (r2)
            h = theme.SETTINGS_VEIN["height"]
            inset = theme.SETTINGS_VEIN["inset-tile"]
            bottom = rect.bottom() + 1 - theme.SETTINGS_VEIN["lift-tile"]
            sc.paint_vein(p, QRectF(inset, bottom - h, rect.width() - 2 * inset, h))
        if self.hasFocus():
            sc.paint_ring(p, rect, radius)
        p.end()

    def fit_name(self, room):
        """Its name and the small word beside it (its native name, else BETA) in `room` px: at large text the small
        word goes first, then the name is elided (scrubbed before it is elided)."""
        name = scrub.shown(self.name)                    # (measured; the cut below scrubs its own copy)
        extra = scrub.shown(self.native) or (scrub.shown(T.BETA.upper()) if self.tool in T.BETA_TAGGED else "")
        fm_name = QFontMetricsF(sc._font("settings-tile-name"))
        extra_w = _px(6) + QFontMetricsF(sc._font("settings-tile-line")).horizontalAdvance(extra) if extra else 0
        if extra and fm_name.horizontalAdvance(name) + extra_w > room:
            extra = ""
        return fm_name.elidedText(scrub.shown(self.name), Qt.TextElideMode.ElideRight, int(max(room, 0))), extra

    def _name_line(self, p, top, rect, centre_x=None, left=None):
        """Its name (and its native name, dim) on one line at `top`, centred on `centre_x` or from `left`."""
        name_font = sc._font("settings-tile-name")
        native_font = sc._font("settings-tile-line")
        native = scrub.shown(self.native)
        tag = scrub.shown(T.BETA.upper()) if self.tool in T.BETA_TAGGED else ""
        fm_name, fm_small = QFontMetricsF(name_font), QFontMetricsF(native_font)
        gap = _px(6)
        inset = _pad(self.small)[2]
        room = (rect.right() - inset - left) if centre_x is None else (rect.width() - 2 * inset)
        name, extra = self.fit_name(room)
        extra_w = gap + fm_small.horizontalAdvance(extra) if extra else 0
        width = fm_name.horizontalAdvance(name) + extra_w
        x = (centre_x - width / 2) if centre_x is not None else left
        h = fm_name.height()
        p.setFont(name_font)
        p.setPen(sc._c(theme.SETTINGS_TEXT["label"]))
        p.drawText(QRectF(x, top, fm_name.horizontalAdvance(name) + 2, h), int(Qt.AlignmentFlag.AlignVCenter), name)
        if extra:
            p.setFont(native_font)
            p.setPen(sc._c("ink-faint" if tag and not native else theme.SETTINGS_TEXT["help"]))
            x2 = x + fm_name.horizontalAdvance(name) + gap
            p.drawText(QRectF(x2, top, rect.right() - x2, h), int(Qt.AlignmentFlag.AlignVCenter), extra)
        return h

    def _words(self, p, text, top, rect, role, colour):
        font = sc._font(role)
        p.setFont(font)
        p.setPen(sc._c(colour))
        fm = QFontMetricsF(font)
        inset = _pad(self.small)[2]
        room = rect.width() - 2 * inset
        words = fm.elidedText(scrub.shown(text), Qt.TextElideMode.ElideRight, int(room))
        p.drawText(QRectF(rect.left() + inset, top, room, fm.height()), int(Qt.AlignmentFlag.AlignHCenter), words)
        return fm.height()

    def _state_line(self, p, top, rect):
        """The stone and its word, centred together."""
        word = state_words(self.state)
        font = sc._font("settings-state")
        fm = QFontMetricsF(font)
        stone = _px(9)
        gap = _px(8)
        shown = scrub.shown(word)
        width = stone + (gap + fm.horizontalAdvance(shown) if shown else 0)
        x = rect.center().x() - width / 2
        if self.state.level is not None:
            paint_state_stone(p, QPointF(x + stone / 2, top + fm.height() / 2), stone, self.tool, self.state.level,
                              lit=self.state.say not in ("off",))
        if shown:
            p.setFont(font)
            needs = self.state.level == NEEDS
            p.setPen(sc._c("warn" if needs else theme.SETTINGS_TEXT["help"]))
            if needs:
                font.setWeight(font.Weight.DemiBold)
                p.setFont(font)
            p.drawText(QRectF(x + stone + gap, top, fm.horizontalAdvance(shown) + 2, fm.height()),
                       int(Qt.AlignmentFlag.AlignVCenter), shown)

    def _paint_app(self, p, rect, hover):
        top = rect.top() + _pad(False)[0]
        side = self._logo_px()
        if self.logo is not None and not self.logo.isNull():
            w = self.logo.width() / self.logo.devicePixelRatio()
            p.drawPixmap(QPointF(rect.center().x() - w / 2, top), self.logo)
        top += side + _px(12)
        top += self._name_line(p, top, rect, centre_x=rect.center().x()) + _px(3)
        top += self._words(p, self.line, top, rect, "settings-tile-line",
                           theme.SETTINGS_TEXT["label"] if hover else theme.SETTINGS_TEXT["help"]) + _px(14)
        self._state_line(p, top, rect)

    def _paint_small(self, p, rect, hover):
        name_h = QFontMetricsF(sc._font("settings-tile-name")).height()
        box = _px(26)
        line_top = rect.top() + _pad(True)[0]
        mid = line_top + max(name_h, box) / 2
        inset = _pad(True)[2]
        name, extra = self.fit_name(rect.width() - 2 * inset - box - _px(9))      # what it will show, centred
        name_w = QFontMetricsF(sc._font("settings-tile-name")).horizontalAdvance(name)
        extra_w = (_px(6) + QFontMetricsF(sc._font("settings-tile-line")).horizontalAdvance(extra)) if extra else 0
        width = box + _px(9) + name_w + extra_w
        x = max(rect.left() + _pad(True)[2], rect.center().x() - width / 2)
        self._paint_glyph(p, QRectF(x, mid - box / 2, box, box))
        self._name_line(p, mid - name_h / 2, rect, left=x + box + _px(9))
        top = line_top + max(name_h, box) + _px(6)
        top += self._words(p, self.line, top, rect, "settings-tile-line",
                           theme.SETTINGS_TEXT["label"] if hover else theme.SETTINGS_TEXT["help"]) + _px(7)
        self._state_line(p, top, rect)

    def _paint_glyph(self, p, box):
        """A small tile's mark: its glyph in a small box (順 · 補 · 彩), YouTube's play mark, tsubasa's logo."""
        if self.tool in LOGOS:
            if self.logo is not None and not self.logo.isNull():
                w = self.logo.width() / self.logo.devicePixelRatio()
                h = self.logo.height() / self.logo.devicePixelRatio()
                p.drawPixmap(QPointF(box.center().x() - w / 2, box.center().y() - h / 2), self.logo)
            return
        p.save()
        p.setPen(QPen(sc._c("line"), 1.0))
        p.setBrush(sc._c("cut"))
        r = theme.RADII["settings-tile"] * 0.6
        p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), r, r)
        ink = sc._c(theme.SETTINGS_TEXT["label"])
        if self.tool == "youtube":                       # a play mark: a rounded box and its triangle (no logo: not
            inner = QRectF(0, 0, box.width() * 0.56, box.height() * 0.4)     # cleared, `logos.CLEARED`)
            inner.moveCenter(box.center())
            p.setPen(QPen(ink, max(1.0, _px(1.4))))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(inner, inner.height() * 0.3, inner.height() * 0.3)
            c, k = box.center(), inner.height() * 0.32
            tri = QPainterPath(QPointF(c.x() - k * 0.75, c.y() - k))
            tri.lineTo(QPointF(c.x() + k, c.y()))
            tri.lineTo(QPointF(c.x() - k * 0.75, c.y() + k))
            tri.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink)
            p.drawPath(tri)
        elif self.tool == "torii":                       # its gate's outline, as the veiled tile draws it
            p.setPen(QPen(ink, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(gate_path(box.adjusted(_px(3), _px(3), -_px(3), -_px(3))))
        else:
            font = sc._font("settings-tile-name")
            p.setFont(font)
            p.setPen(ink)
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), scrub.shown(T.GLYPHS.get(self.tool, "")))
        p.restore()


# --- the veiled tile ------------------------------------------------------------------------------------------------ #
# A torii gate's outline in a 64-unit box (round 1's stand-in gate, drawn as its outline only): the top beam, the tie
# beam, the two posts. Its name is never shown, said or tipped (Sonic, 2026-12-15).
_GATE = (((5, 15), (59, 15), (55, 24), (9, 24)),
         ((13, 29), (51, 29), (51, 34), (13, 34)),
         ((18, 24), (25, 24), (23, 55), (15, 55)),
         ((39, 24), (46, 24), (49, 55), (41, 55)))


def gate_path(box):
    """The gate's outline as one path (the parts united) fitted in `box`."""
    k = min(box.width(), box.height()) / 64.0
    x0 = box.center().x() - 32 * k
    y0 = box.center().y() - 32 * k
    path = QPainterPath()
    for part in _GATE:
        piece = QPainterPath(QPointF(x0 + part[0][0] * k, y0 + part[0][1] * k))
        for x, y in part[1:]:
            piece.lineTo(QPointF(x0 + x * k, y0 + y * k))
        piece.closeSubpath()
        path = path.united(piece)
    return path


class VeiledTile(QWidget):
    """What comes later: a gate's outline on a dashed setting — nothing else (see the module's doc). Not a button: it
    takes no press, no focus, no tooltip; its accessible name is empty."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = theme.RADII["settings-tile"]
        pen = QPen(sc._c("line"), 1.0)
        pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, radius, radius)
        side = min(rect.width(), rect.height()) * 0.42
        box = QRectF(0, 0, side, side)
        box.moveCenter(rect.center())
        p.setPen(QPen(sc._c("ink-faint"), max(1.0, _px(1.2))))
        p.drawPath(gate_path(box))
        p.end()


# --- the needs mark (the head's right) ------------------------------------------------------------------------------- #
class NeedsMark(QAbstractButton):
    """*N needs you* beside *Your tools*: the amber stone and the words. A press opens the first tool that needs you."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.words = ""
        self.setToolTip(T.NEEDS_TIP_NONE)
        self.setAccessibleName(T.NEEDS_TIP_NONE)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_needs(self, tools):
        n = len(tools)
        words = (T.NEEDS_ONE if n == 1 else T.NEEDS_MANY.format(n=n)) if n else ""
        names = " · ".join(T.TOOLS[tool][0] for tool in tools)
        if words != self.words:
            self.words = words
            self.setAccessibleName(words or T.NEEDS_TIP_NONE)
            self.updateGeometry()
            self.update()
        tip = T.NEEDS_TIP.format(names=names) if n else T.NEEDS_TIP_NONE
        if self.toolTip() != tip:
            self.setToolTip(tip)

    def sizeHint(self):
        fm = QFontMetricsF(sc._font("settings-row-name"))
        return QSize(round(_px(14) + _px(8) + fm.horizontalAdvance(scrub.shown(self.words)) + _px(4)),
                     round(fm.height() + _px(6)))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        side = _px(12)
        mid = self.height() / 2
        paint_state_stone(p, QPointF(side / 2 + 1, mid), side, "", NEEDS)
        font = sc._font("settings-row-name")
        p.setFont(font)
        p.setPen(sc._c("warn"))
        x = side + _px(8)
        p.drawText(QRectF(x, 0, self.width() - x, self.height()), int(Qt.AlignmentFlag.AlignVCenter),
                   scrub.shown(self.words))
        if self.hasFocus():
            sc.paint_ring(p, QRectF(self.rect()), theme.RADII["settings-tile"] * 0.5)
        p.end()


# --- a panel's setup stones (S14) ------------------------------------------------------------------------------------ #
class StoneString(QWidget):
    """An app's setup steps on a string (r2): a stone per step in the tool's own gem once done, the window's ring on the
    next one, grey for the rest; each step's word under its stone (scrubbed, then elided to its share). Nothing lit or
    ringed until read (`at` None)."""

    def __init__(self, tool, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.codes, self.at = tools_shelf.STEPS.get(tool, ()), None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._describe()

    def set_steps(self, codes, at):
        if (tuple(codes), at) == (self.codes, self.at):
            return False
        self.codes, self.at = tuple(codes), at
        self._describe()
        self.update()
        return True

    def state_of(self, i):
        if self.at is None:
            return "unknown"
        return "done" if i < self.at else ("next" if i == self.at else "later")

    def _describe(self):
        said = "\n".join(T.STEP_TIP.format(step=T.STEPS[code], state=T.STEP_STATES[self.state_of(i)])
                         for i, code in enumerate(self.codes))
        if self.toolTip() != said:
            self.setToolTip(said)
            self.setAccessibleDescription(said)

    def sizeHint(self):
        word = QFontMetricsF(sc._font("settings-state")).height()
        return QSize(_px(240), round(_px(8) + _px(18) + _px(10) + word + _px(6)))

    def paintEvent(self, _event):
        n = len(self.codes)
        if not n:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = sc._font("settings-state")
        fm = QFontMetricsF(font)
        share = self.width() / n
        side, mid = _px(15), _px(8) + _px(9)
        xs = [share * (i + 0.5) for i in range(n)]
        p.setPen(QPen(sc._c("line"), 1.0))
        p.drawLine(QPointF(xs[0], mid), QPointF(xs[-1], mid))                  # the string
        base, light, edge = gem_of(self.tool)
        grey = sc._c("ink-faint")
        for i, x in enumerate(xs):
            state = self.state_of(i)
            centre = QPointF(x, mid)
            if state == "done":
                sc.paint_gem(p, centre, side * 0.8, side * 1.1, style.qcolor(light), style.qcolor(base),
                             style.qcolor(edge))
            else:
                sc.paint_gem(p, centre, side * 0.7, side, grey, grey.darker(140), grey.lighter(130))
            if state == "next":                                                  # you are here: the window's ring
                p.setPen(QPen(style.qcolor(style.colours()["ring"]), max(1.0, _px(1.5))))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(centre, side * 0.85, side * 0.85)
            p.setFont(font)
            p.setPen(sc._c(theme.SETTINGS_TEXT["label"] if state in ("done", "next") else theme.SETTINGS_TEXT["help"]))
            room = share - _px(6)
            word = fm.elidedText(scrub.shown(T.STEPS[self.codes[i]]), Qt.TextElideMode.ElideRight, int(room))
            p.drawText(QRectF(x - room / 2, mid + _px(10) + _px(4), room, fm.height()),
                       int(Qt.AlignmentFlag.AlignHCenter), word)
        p.end()


class Picture(QWidget):
    """An app panel's picture (r2's *setup* box): its stones over the rows that show its state (Anki Miner's card,
    hato's, Ukai's pairing), on the cut."""

    def __init__(self, tool, parent=None):
        super().__init__(parent)
        self.setObjectName(f"toolpicture-{tool}")
        box = QVBoxLayout(self)
        box.setSpacing(0)
        self.stones = StoneString(tool, self)
        box.addWidget(self.stones)
        self.rows = QVBoxLayout()
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        box.addLayout(self.rows)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        sc.paint_cut(p, QRectF(self.rect()), theme.RADII["settings-tile"])
        p.end()


# --- a panel ------------------------------------------------------------------------------------------------------- #
class Panel(QWidget):
    """A tool's panel, under its row of tiles (r2): its name (shown only while a search stands); its picture (an
    app's stones and the rows that show its state) beside its rows (above them when narrow); its fold (⁂ N: the rows
    under the first, Card order's eight); its foot (the fold's handle, what the tool is in a few words). AI voice: its
    two places side by side. Rows are the page's `RowView`s, each in its place in the catalog's order."""

    def __init__(self, tool, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.setObjectName(f"toolpanel-{tool}")
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)            # (as the slab's `main`)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.rule = style.separator(self)
        box.addWidget(self.rule)
        self.name = QLabel(T.TOOLS[tool][0].upper(), self)
        self.name.setObjectName("settingsgroup")
        self.name.setAccessibleName(T.TOOLS[tool][0])
        self.name.setVisible(False)
        box.addWidget(self.name)
        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        box.addLayout(self.body)
        self.picture = Picture(tool, self) if tool in tools_shelf.STEPS else None
        if self.picture is not None:              # its height for its width (a row in it wraps), at the top
            side = QVBoxLayout()
            side.addWidget(self.picture)
            side.addStretch(1)
            self.body.addLayout(side, 5)
        self.rows = QVBoxLayout()
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        column = QVBoxLayout()                    # the rows at the top beside a taller picture, never stretched
        column.addLayout(self.rows)
        column.addStretch(1)
        self.body.addLayout(column, 6)
        self.places = {"rows": self.rows}
        if self.picture is not None:
            self.places["picture"] = self.picture.rows
        self.heads, self.voices, self.rounds_door = [], None, None
        if tool == "ai_voice":                    # by place (r2): *On your cards* · *In listening rounds*
            halves = QHBoxLayout()
            self.halves = halves
            self.rows.addLayout(halves)
            self.places["cards"] = self._half(halves, "cards")
            rounds = self._half(halves, "rounds")
            self.voices = QLabel("", self)        # the listening voices' names, read after the first build turn
            self.voices.setObjectName("settingsvalue")
            self.voices.setWordWrap(True)
            self.voices.setToolTip(T.VOICE_ROUNDS_TIP)
            rounds.addWidget(self.voices)
            self.rounds_door = sc.Door(T.PIYO_DOOR, tooltip=T.PIYO_DOOR_TIP, name=T.PIYO_DOOR, parent=self)
            self.rounds_line = QHBoxLayout()
            self.rounds_line.addWidget(self.rounds_door)
            self.rounds_line.addStretch(1)
            rounds.addLayout(self.rounds_line)
            rounds.addStretch(1)
        self.fold = QWidget(self)
        self.fold.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
        self.fold_rows = QVBoxLayout(self.fold)
        self.fold_rows.setContentsMargins(0, 0, 0, 0)
        self.fold_rows.setSpacing(0)
        self.fold.setVisible(False)
        box.addWidget(self.fold)
        self.places["fold"] = self.fold_rows
        self.foot = QWidget(self)
        foot = QHBoxLayout(self.foot)
        self.more = frame.FoldGlyph(self.foot)
        self.more.setVisible(False)
        # the handle at its own height, and the foot never under its rows' minimum: shown, it is placed once in a pass
        # (its foot laid out at the foot's old height first squeezed it, then the panel grew the foot: moved twice)
        self.more.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        foot.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        foot.addWidget(self.more)
        foot.addStretch(1)
        self.foot_words = QLabel("", self.foot)
        self.foot_words.setObjectName("settingshelp")
        foot.addWidget(self.foot_words)
        self.foot.setVisible(False)
        box.addWidget(self.foot)
        self.fold_open = False
        self.placed = {}                          # place -> the catalog index of each row placed there, in order
        self.views = []                           # every row placed, any place
        self.door = None
        self.said = None
        self.extra = []                           # the panel's own lines (Ukai's sign and rows to come)
        if tool in NO_PANEL:                      # nothing to set: a search finds it by name, and this says why
            self.said = QLabel(T.NOTHING_TO_SET_TORII if tool == "torii" else T.NOTHING_TO_SET, self)
            self.said.setObjectName("settingshint")
            self.said.setWordWrap(True)
            self.rows.addWidget(self.said)
        self.restyle()

    def _half(self, halves, place):
        half = QVBoxLayout()
        half.setSpacing(0)
        head = QLabel(T.VOICE_PLACES[place], self)
        head.setObjectName("settingslabel")
        head.setAccessibleName(T.VOICE_PLACES[place])
        half.addWidget(head)
        self.heads.append(head)
        rows = QVBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        half.addLayout(rows)
        if place == "cards":
            half.addStretch(1)                    # (the rounds' half adds its voices and door first)
        halves.addLayout(half, 1)
        return rows

    def set_voices(self, names):
        words = " · ".join(names)
        if self.voices is not None and self.voices.text() != words:
            self.voices.setText(words)

    def place(self, widget, index, where="rows"):
        where = where if where in self.places else "rows"
        layout = self.places[where]
        placed = self.placed.setdefault(where, [])
        at = bisect.bisect(placed, index)
        placed.insert(at, index)
        layout.insertWidget(at, widget)
        self.views.append(widget)

    def add_door(self, door):
        self.door = door
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(door)
        line.addStretch(1)
        self.rows.addLayout(line)

    def add_line(self, widget):
        """A line of the panel's own after its rows (Ukai's → sign and its rows to come)."""
        self.rows.addWidget(widget)
        self.extra.append(widget)

    def shown_rows(self):
        return [w for w in self.views if not w.isHidden()]

    def folded(self):
        return [w for w in self.views if w.parentWidget() is self.fold and not w.isHidden()]

    def lay(self, searching):
        """The fold (open while a search stands), its handle's count, the foot's words — only what moved."""
        folded = len(self.folded())
        opened = folded > 0 and (self.fold_open or searching)
        if self.fold.isHidden() == opened:
            self.fold.setVisible(opened)
        handle = folded > 0 and not searching
        self.more.set_state(opened, folded)        # (its count first: shown at its width)
        if self.more.isHidden() == handle:
            self.more.setVisible(handle)
        foot = handle or bool(self.foot_words.text())
        if self.foot.isHidden() == foot:
            self.foot.setVisible(foot)
        if self.isHidden():
            self.direct(self.parentWidget().width() if self.parentWidget() is not None else None)

    def asked_afresh(self):
        """Every size in it asked again as it is shown (a row's state moved while it was shut: Ukai paired, a door
        shown), so the page's one pass lays it out at its real size — never cut, never one turn late. What stands
        inside a row first, deepest first: a notice shown in Anki Miner's card while the panel was shut told nothing
        above the card, and the pass gave the card less than its words' width."""
        for widget in [self.picture, *self.views, *self.extra]:
            if widget is not None:
                for layout in reversed(widget.findChildren(QLayout)):
                    layout.invalidate()
                    layout.parentWidget().updateGeometry()
                widget.updateGeometry()
        inner = [self.picture.layout()] if self.picture is not None else []
        for layout in (*inner, self.layout(), self.body, self.rows, *self.places.values()):
            layout.invalidate()

    def settle(self):
        """(The turn after it opens.) A row whose height is not yet its height for its width (its state moved while the
        panel was shut and its width came with this pass) laid out again, once."""
        stale = [w for w in self.views if w.isVisible() and w.hasHeightForWidth()
                 and w.height() != w.heightForWidth(w.width())]
        if stale:
            self.asked_afresh()
            self.layout().activate()

    def set_foot(self, words):
        if self.foot_words.text() != words:
            self.foot_words.setText(words)

    def direct(self, width=None):
        """The picture beside the rows, or above them when narrow (on a resize, a restyle, before it shows)."""
        if self.picture is None:
            return
        width = self.width() if width is None else width
        wanted = (QBoxLayout.Direction.LeftToRight if width >= _px(620) else QBoxLayout.Direction.TopToBottom)
        if self.body.direction() != wanted:
            self.body.setDirection(wanted)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.direct(event.size().width())

    def restyle(self):
        row_x = round(theme.SPACING["settings-row"][1] * _f())
        self.direct()
        self.layout().setContentsMargins(0, _px(6), 0, _px(10))
        self.name.setContentsMargins(row_x, _px(10), 0, _px(2))
        # the rows keep their own side margins; only a picture is set in from the panel's edge
        self.body.setContentsMargins(row_x if self.picture is not None else 0, _px(10) if self.picture else 0, 0, 0)
        self.body.setSpacing(_px(18))
        if self.picture is not None:
            self.picture.layout().setContentsMargins(_px(14), _px(12), _px(14), _px(10))
        self.foot.layout().setContentsMargins(row_x, _px(10), row_x, 0)
        if self.said is not None:
            self.said.setContentsMargins(row_x, _px(4), 0, _px(6))
        for head in self.heads:
            head.setContentsMargins(row_x, _px(8), 0, _px(6))
        if self.voices is not None:
            self.halves.setSpacing(_px(28))
            self.voices.setContentsMargins(row_x, 0, row_x, _px(10))
            self.rounds_line.setContentsMargins(row_x, 0, 0, _px(10))
        if self.door is not None:
            for i in range(self.rows.count()):
                item = self.rows.itemAt(i)
                if item.layout() is not None:
                    item.layout().setContentsMargins(row_x, _px(12), 0, _px(8))


class _EscapeHook(QWidget):
    """Registered with the window's Esc and Back (`register_overlay`): shown while a panel is open from its tile, so Esc
    and Back shut that panel — never the window, and never a search's panels (the search field keeps its Esc)."""

    def __init__(self, slab):
        super().__init__(slab)
        self.slab = slab
        self.setFixedSize(0, 0)
        self.setVisible(False)

    def closeEvent(self, event):
        super().closeEvent(event)
        self.slab.shut()


# --- the slab ------------------------------------------------------------------------------------------------------ #
class ToolsSlab(Slab):
    """The `tools` chapter's slab, made by the page (`settings_page._slab`): a `Slab` with the shelf in it (see the
    module's doc)."""

    def __init__(self, section, tint, parent, page):
        self.page = page
        super().__init__(section, tint, parent)
        self.name.setText(T.HEAD)
        self.name.setAccessibleName(T.HEAD)
        self.why.setVisible(False)
        self.needs_mark = NeedsMark(self.head)
        self.needs_mark.setVisible(False)
        self.needs_mark.clicked.connect(self._open_needed)
        self.head.layout().addWidget(self.needs_mark, 0, Qt.AlignmentFlag.AlignVCenter)
        # the slab's own fold has no place here (a tool's rows stand in its panel): its parts kept, unseen
        self._bin = QWidget(self)
        self._bin.setVisible(False)
        for part in (self.more_row, self.adv):
            self.layout().removeWidget(part)
            part.setParent(self._bin)
        self.opened = None                    # the tool whose panel is open from its tile
        self.searching = False
        self.shelf = tools_shelf.tiles({}, page.language, frozenset(), {})
        self.facts = {}
        self._build_shelf()
        self.escape = _EscapeHook(self)
        register = getattr(page.shell, "register_overlay", None)
        if register is not None:
            register(self.escape)
        live = getattr(page, "live", None)
        if live is not None and hasattr(live, "moved"):
            live.moved.connect(self._facts_moved)
        self.first_done = self.voices_asked = self.space_asked = False
        self.space_gen, self.voice_phase = 0, None
        # S15: *What's taking space?* — its own card in the page's column, under this slab (shown with it)
        self.space = SpaceArea(page.column)
        self.space.setVisible(False)
        for thing, line in self.space.lines.items():
            line.action.clicked.connect(lambda _c=False, t=thing: self.space_press(t))
        self.space.install.action.clicked.connect(lambda _c=False: open_tool(self.page, "ai_voice"))
        # its lines shown or hidden in the page's pass are the pass's to lay out, body first (unwatched, the pass laid
        # the page out at the old body height: an open panel above squeezed and widened for a turn as a measure came)
        self.inner_boxes += [self.space.layout(), self.space.card.layout(), self.space.box]
        page._column_insert(self.space, ([s.id for s in catalog.SECTIONS].index(section.id), 2))
        page.after_first_build(self._first_reads)
        self.restyle()

    # --- the shelf -------------------------------------------------------------------------------------------- #
    def _build_shelf(self):
        self.board = QWidget(self.main)               # static, as the slab's `main`: a panel shut repaints what moved
        self.board.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
        board = QVBoxLayout(self.board)
        board.setContentsMargins(0, 0, 0, 0)
        self.tiles, self.panels, self.lines = {}, {}, {}
        self.inner_boxes = [board]            # the page pauses these with its own (`_paused`): one pass, nothing twice
        for small, tools in ((False, APPS), (True, SMALL)):
            line = QWidget(self.board)
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            for tool in tools:
                tile = Tile(tool, small, line)
                tile.clicked.connect(lambda _c=False, t=tool: self.press(t))
                tile.setVisible(self.shelf[tool].shows)          # a module's tool waits for the look
                row.addWidget(tile, 1)
                self.tiles[tool] = tile
            if not small:
                self.veiled = VeiledTile(line)
                row.addWidget(self.veiled, 1)
            self.lines[small] = line
            board.addWidget(line)
            holder = QWidget(self.board)
            holder.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
            hold = QVBoxLayout(holder)
            hold.setContentsMargins(0, 0, 0, 0)
            hold.setSpacing(0)
            for tool in tools:
                panel = Panel(tool, holder)
                panel.setVisible(False)
                hold.addWidget(panel)
                self.panels[tool] = panel
                panel.more.clicked.connect(lambda _c=False, t=tool: self.fold(t))
                if panel.rounds_door is not None:
                    panel.rounds_door.clicked.connect(lambda _c=False: self.open("piyo"))
                if tool == "ukai":
                    self._ukai_lines(panel)
                door = DOORS.get(tool)
                if door is not None:
                    from app.qt import settings_strings as S
                    label, tip = S.DOORS[door]
                    button = sc.Door(label, tooltip=tip, name=label, parent=panel)
                    button.clicked.connect(lambda _c=False, n=door: self.page.open_door(n))
                    panel.add_door(button)
            board.addWidget(holder)
            self.inner_boxes += [hold] + [p.layout() for t, p in self.panels.items() if t in tools]
        self.main_box.insertWidget(0, self.board)

    def _ukai_lines(self, panel):
        """Ukai's → sign (its ? says how they travel), then a place for each of its three settings the catalog doesn't
        hold yet: its name and *Not here yet*, no control, no key (UKAI-SYNC-2WAY lands the rows: `ROWS_OF`)."""
        sign = QWidget(panel)
        line = QHBoxLayout(sign)
        line.setContentsMargins(0, 0, 0, 0)
        arrow = QLabel(T.UKAI_SIGN, sign)
        arrow.setObjectName("settingsgroup")
        arrow.setAccessibleName(T.UKAI_REACH)
        line.addWidget(arrow)
        mark = HelpMark(sign)
        mark.set_about(T.UKAI_REACH, T.UKAI_REACH_TIP)
        line.addWidget(mark)
        line.addStretch(1)
        panel.add_line(sign)
        self.ukai_mark = mark
        reach = QVBoxLayout()                     # Ukai's three, under the sign: their rows once in the catalog
        reach.setContentsMargins(0, 0, 0, 0)
        reach.setSpacing(0)
        panel.rows.addLayout(reach)
        panel.places["reach"] = reach
        self.ukai_waiting = {}
        for row_id, name in T.UKAI_ROWS.items():
            if row_id in catalog.ROW:
                continue
            row = QWidget(panel)
            row.setObjectName(f"toolwaits-{row_id}")
            box = QHBoxLayout(row)
            label = QLabel(name, row)
            label.setObjectName("settingslabel")
            box.addWidget(label)
            box.addStretch(1)
            said = QLabel(T.UKAI_NOT_YET, row)
            said.setObjectName("settingshelp")
            said.setToolTip(T.UKAI_NOT_YET_TIP)
            box.addWidget(said)
            reach.addWidget(row)
            panel.extra.append(row)
            self.ukai_waiting[row_id] = row

    def restyle(self):
        super().restyle()
        if not hasattr(self, "board"):
            return
        gap = round(theme.SPACING["settings-tile-gap"] * _f())
        row_x = theme.SPACING["settings-row"][1]
        self.board.layout().setContentsMargins(round(row_x * _f()), 0, round(row_x * _f()), 0)
        self.board.layout().setSpacing(gap)
        for line in self.lines.values():
            line.layout().setSpacing(gap)
        for tile in self.tiles.values():
            tile.updateGeometry()
        h = self.tiles[APPS[0]].sizeHint().height()
        self.veiled.setFixedHeight(h)
        for panel in self.panels.values():
            panel.restyle()
        row_y, row_x = theme.SPACING["settings-row"]
        for widget in self.panels["ukai"].extra:
            widget.layout().setContentsMargins(round(row_x * _f()), round(row_y * _f()), round(row_x * _f()),
                                               round(row_y * _f()))
        self.needs_mark.updateGeometry()
        if hasattr(self, "space"):
            self.space.restyle()

    def setVisible(self, visible):
        """(The page shows and hides the slab.) Space shows with it."""
        super().setVisible(visible)
        if hasattr(self, "space"):
            self._show_space()

    # --- where the page's rows go ------------------------------------------------------------------------------ #
    def place(self, widget, index, adv):
        """A row into its tool's panel; a group's name (the old holding place's headings) and a row no tool holds
        into the unseen bin."""
        row = getattr(widget, "row", None)
        tool = TOOL_OF.get(row.id) if row is not None else None
        if tool is None:
            widget.setParent(self._bin)
            return
        self.panels[tool].place(widget, index, PLACE_OF.get(row.id, "rows"))

    def flow(self):
        """(Each visibility pass.) The tiles' states read again; while a search stands, each tool with a match shows
        its panel with its name over it, the tiles aside. -> False (no fold to lay out)."""
        self.refresh()
        return False

    def named(self, query):
        """Whether a tool's name or line holds `query` (the page shows this slab for it while a search stands)."""
        q = catalog._fold(query).strip()
        return bool(q) and any(self._is_named(tool, q) for tool in self.tiles)

    def _is_named(self, tool, q):
        if not self.shelf[tool].shows:
            return False
        name, native, line = T.TOOLS[tool]
        waiting = " ".join(T.UKAI_ROWS[r] for r in getattr(self, "ukai_waiting", {})) if tool == "ukai" else ""
        return q in catalog._fold(" ".join((name, native, line, T.GLYPHS.get(tool, ""), waiting)))

    # --- states ------------------------------------------------------------------------------------------------- #
    def _settings_read(self):
        settings = self.page._settings()
        return {key: catalog.value_of(settings, key) for key in tools_shelf.KEYS}

    def refresh(self):
        """Every tile's state as the settings, the look and the live reads say; the panels shown as the search or
        the open tile says. Only what moved is repainted or shown."""
        live = getattr(self.page, "live", None)
        facts = dict(self.facts)
        if live is not None:
            for key in ("hato", "ukai"):
                if key in live.facts:
                    facts[key] = live.facts[key]
        try:
            settings = self._settings_read()
            self.shelf = tools_shelf.tiles(settings, self.page.language, self.page._ctx(), facts)
        except Exception as e:                                # noqa: BLE001 — a state never stops the page
            applog.log("settings", f"the tools' states: {type(e).__name__}: {e}")
            return
        for tool, tile in self.tiles.items():
            state = self.shelf[tool]
            tile.set_state(state)
        for tool, panel in self.panels.items():
            if panel.picture is not None:
                panel.picture.stones.set_steps(*tools_shelf.steps(tool, settings, self.page.language, facts))
            code, value = tools_shelf.foot(tool, self.shelf[tool], facts)
            panel.set_foot(T.FOOT[code].format(value=value) if code else "")
        if self.opened is not None and not self.shelf[self.opened].shows:
            self.opened = None
        self.needs_mark.set_needs(tools_shelf.needs(self.shelf))
        self.space.offer_install(self.shelf["ai_voice"].shows)
        self._want_voices()
        self._lay()
        tools_list = getattr(self.page, "tools_list", None)
        if tools_list is not None:
            tools_list.show_states(self.shelf, self.opened)

    def _lay(self):
        query = catalog._fold(self.page._query).strip()
        searching = bool(query)
        self.searching = searching
        for small, line in self.lines.items():
            if line.isHidden() != searching:
                line.setVisible(not searching)
        for tool, tile in self.tiles.items():
            shows = self.shelf[tool].shows
            if tile.isHidden() == shows:
                tile.setVisible(shows)
            tile.set_open(tool == self.opened and not searching)
        for tool, panel in self.panels.items():
            if searching:
                shows = self.shelf[tool].shows and (bool(panel.shown_rows()) or self._is_named(tool, query))
            else:
                shows = tool == self.opened and self.shelf[tool].shows
            if panel.name.isHidden() == searching:
                panel.name.setVisible(searching)
            panel.lay(searching)
            if panel.isHidden() == shows:
                if shows:
                    panel.asked_afresh()          # a row that changed while it was shut: its size asked again
                panel.setVisible(shows)
        hook = self.opened is not None and not searching
        if self.escape.isHidden() == hook:
            self.escape.setVisible(hook)
        needs = bool(self.needs_mark.words) and not searching
        if self.needs_mark.isHidden() == needs:
            self.needs_mark.setVisible(needs)
        self._show_space()

    def _facts_moved(self, _what=None):
        if _alive(self):
            with self.page._paused():
                self.refresh()

    def set_fact(self, key, value):
        """A fact another part of the page read (Anki Miner's card: `miner`), the tiles and stones redrawn."""
        if _alive(self) and self.facts.get(key) != value:
            self.facts[key] = value
            with self.page._paused():
                self.refresh()

    def _first_reads(self):
        """(After the page's first build turn.) tsubasa's version; the listening voices once AI voice stands."""
        self.first_done = True
        bridge.run_in_worker(tsubasa_version, then=self._tsubasa,
                             failed=lambda info: applog.log("settings", f"tsubasa's version: {info[1]}"))
        bridge.run_in_worker(torii_version, then=lambda version: self.set_fact("torii", version),
                             failed=lambda info: applog.log("settings", f"Torii: {info[1]}"),
                             tier=window_idle.T1)
        self._want_voices()
        self._hear_owners()
        self._want_space()

    def _want_voices(self):
        """The listening voices read once, on a worker — only after the first build turn and once AI voice's tile
        stands (the page's look may answer later: each refresh asks again until it does)."""
        if self.voices_asked or not self.first_done or not self.shelf["ai_voice"].shows:
            return
        self.voices_asked = True
        bridge.run_in_worker(listening_voices, then=self._voices,
                             failed=lambda info: applog.log("settings", f"the listening voices: {info[1]}"))

    def _voices(self, names):
        if _alive(self):
            with self.page._paused():
                self.panels["ai_voice"].set_voices(names)

    # --- Space (S15) ------------------------------------------------------------------------------------------ #
    def _show_space(self):
        """Space shown while this slab is and no search stands; once shown (after the first build turn), measured."""
        shows = not self.isHidden() and not self.searching
        if self.space.isHidden() == shows:
            self.space.setVisible(shows)
        if shows:
            self._want_space()

    def _want_space(self):
        """The sizes: the session's measure (painted the next turn, never inside the page's pass that showed Space),
        else measured on a worker — only after the page's first build turn and once Space shows (nothing is measured
        at the making, nor for a page never on Tools). Only the newest ask paints (`space_gen`)."""
        if self.space_asked or not self.first_done or self.space.isHidden():
            return
        self.space_asked = True
        gen = self.space_gen
        kept = tools_space.cached(self.page.language)
        if kept is not None:
            QTimer.singleShot(0, lambda: self._spaced(kept, gen))
            return
        bridge.run_in_worker(measure_space, dict(self.page._settings() or {}), self.page.language,
                             then=lambda space: self._spaced(space, gen),
                             failed=lambda info: self._space_failed(info, gen))

    def _spaced(self, space, gen=None):
        if not _alive(self) or gen not in (None, self.space_gen):
            return
        tools_space.keep(space, self.page.language)
        size = space.sizes.get("ai_voice")
        self.facts["ai_voice_size"] = size.bytes if size is not None else 0
        with self.page._paused():
            self.space.show_space(space)
            self.refresh()
        tools_list = getattr(self.page, "tools_list", None)
        if tools_list is not None:
            tools_list.show_space(space)
        if getattr(self, "space_wanted", False):                # the list's *Space* pressed before its lines came
            QTimer.singleShot(0, lambda: _alive(self) and self.bring_space())

    def bring_space(self):
        """Space glided to the top (the list's *Space*); its lines not measured yet, again once they are."""
        self.space_wanted = self.space.space is None
        self.page._glide(self.space, lambda: self.page._y_in_body(self.space) - _px(14))

    def _space_failed(self, info, gen=None):
        applog.log("settings", f"Tools' space: {info[1] if len(info) > 1 else info}")
        if _alive(self) and gen in (None, self.space_gen):
            self.space_asked = False                      # read again the next time Space shows
            with self.page._paused():
                self.space.show_failed()

    def measure_again(self, *_answer):
        """(A remove or an install ended, here or anywhere.) The old lines gone at once, the session's measure
        forgotten, measured again while Space shows (else when it next does); an older ask still out paints nothing."""
        if not _alive(self):
            return
        tools_space.forget()
        self.space_gen += 1
        self.space_asked = False
        self.facts.pop("ai_voice_size", None)
        with self.page._paused():
            self.space.show_space(None)
            self.refresh()
        tools_list = getattr(self.page, "tools_list", None)
        if tools_list is not None:
            tools_list.show_space(None)
        self._want_space()

    def _hear_owners(self):
        """(After the first build turn.) An owner's remove ending wherever it was pressed (the window's presses:
        AI voice's row, Library's *Remove downloaded covers*, Space's own), and the AI voice's setup run ending (an
        install, or one stopped half-way): measured again."""
        qpress.presses_of(getattr(self.page, "shell", None)).subscribe(self._owner_pressed)
        try:
            from modules.irodori import setup
        except Exception:                                  # noqa: BLE001 — no AI voice here: nothing to watch
            return
        self.voice_phase = setup.JOB.state.get("phase")
        relay = bridge.Relay(self)
        relay.said.connect(lambda state, installing=setup.INSTALLING: self._voice_setup(state, installing))
        setup.JOB.watch(relay.call)
        self.destroyed.connect(lambda *_a, call=relay.call, job=setup.JOB: job.unwatch(call))

    def _owner_pressed(self, press):
        if _alive(self) and press.key in tools_space.REMOVE_KEYS and press.state in ENDED:
            QTimer.singleShot(0, lambda: _alive(self) and self.measure_again())

    def _voice_setup(self, state, installing):
        if not _alive(self):
            return
        was, self.voice_phase = self.voice_phase, (state or {}).get("phase")
        if was == installing and self.voice_phase != installing:
            self.measure_again()

    def space_press(self, thing):
        """A line's press: its owner's remove (AI voice: its row's, which asks first; Covers and the YouTube lines'
        sound: asked here, their remove having no question of its own), or — a tool with no remove in Surasura — its
        panel."""
        if thing in tools_space.PANELS:
            open_tool(self.page, tools_space.PANELS[thing])
            return
        space = self.space.space
        size = space.sizes.get(thing) if space is not None else None
        if thing == "ai_voice":
            row = _ai_voice_row(self.page)
            if row is None:
                applog.log("settings", "Tools' space: AI voice's row isn't here")
                return
            row.start_remove(control=self.space.lines[thing].action, size=size.bytes if size is not None else None)
            return
        if thing == "line_sounds":
            self.asking = confirm.ask(self.page, T.SOUNDS_ASK, T.SOUNDS_ASK_BODY.format(
                size=tools_space.words(size.bytes if size else 0)), T.SOUNDS_YES, T.SOUNDS_YES_TIP,
                default_no=True, danger=True, on_answer=lambda yes: yes and self._remove_sounds())
            return
        body = T.COVERS_ASK_BODY_SIZE.format(size=tools_space.words(size.bytes)) if size else T.COVERS_ASK_BODY
        self.asking = confirm.ask(self.page, T.COVERS_ASK, body, T.COVERS_YES, T.COVERS_YES_TIP,
                                  default_no=True, danger=True, on_answer=lambda yes: yes and self._remove_covers())

    def _remove_covers(self):
        """Covers' own remove (`settings_live.remove_covers`: the fetcher's, on a worker; the bar says how it went);
        its press's end is heard as any owner's (`_hear_owners`)."""
        live = getattr(self.page, "live", None)
        if live is not None and _alive(self):
            live.remove_covers()

    def _remove_sounds(self):
        """The YouTube lines' sound removed (`settings_live.remove_line_sounds`, on a worker), as `_remove_covers`."""
        live = getattr(self.page, "live", None)
        if live is not None and _alive(self):
            live.remove_line_sounds()

    def _tsubasa(self, version):
        if _alive(self):
            self.facts["tsubasa"] = version
            with self.page._paused():
                self.refresh()

    # --- opening -------------------------------------------------------------------------------------------- #
    def press(self, tool):
        """A tile's press: its panel opened under its row (another shut), or shut when it was open."""
        if tool in NO_PANEL or tool not in self.panels:
            return
        self.open(None if self.opened == tool else tool)

    def open(self, tool):
        """`tool`'s panel open (None: every panel shut), as one pass of the page's layout."""
        if tool == self.opened or (tool is not None and (tool not in self.panels or tool in NO_PANEL
                                                          or not self.shelf[tool].shows)):
            return
        self.opened = tool
        with self.page._paused():
            self._lay()
        if tool is not None:
            self.panels[tool].settle()        # (its rows have their width now: their heights in this turn too)
        tools_list = getattr(self.page, "tools_list", None)
        if tools_list is not None:
            tools_list.show_states(self.shelf, self.opened)
        if tool is not None:
            QTimer.singleShot(0, lambda: _alive(self) and self._bring(tool))

    def shut(self):
        """(Esc, Back.) The open panel shut."""
        if self.opened is not None and not self.searching:
            self.open(None)

    def _bring(self, tool):
        """The opened tool's tile and the top of its panel in view (the page glides only when they aren't)."""
        if self.opened != tool:
            return
        self.panels[tool].settle()
        page, tile = self.page, self.tiles[tool]
        bar = page.scroll.verticalScrollBar()
        top = page._y_in_body(tile)
        bottom = page._y_in_body(self.panels[tool]) + min(self.panels[tool].height(), _px(220))
        view = page.scroll.viewport().height()
        if top >= bar.value() and bottom <= bar.value() + view:
            return
        page._glide(tile, lambda: min(page._y_in_body(tile) - _px(14),
                                      page._y_in_body(self.panels[tool]) + _px(220) - view))

    def show_row(self, row_id):
        """(The page's reveal.) The panel holding `row_id` opened, so the row can be brought into view."""
        tool = TOOL_OF.get(row_id)
        if tool is not None and PLACE_OF.get(row_id) == "fold" and not self.panels[tool].fold_open:
            self.panels[tool].fold_open = True                  # a row in the fold: the fold opened under it
            if tool == self.opened:
                self.panels[tool].lay(self.searching)
        if tool is not None and tool != self.opened and not self.searching and self.shelf[tool].shows:
            self.opened = tool
            self._lay()
            tools_list = getattr(self.page, "tools_list", None)
            if tools_list is not None:
                tools_list.show_states(self.shelf, self.opened)

    def fold(self, tool):
        """A panel's ⁂ handle: its fold opened, or shut."""
        panel = self.panels[tool]
        panel.fold_open = not panel.fold_open
        with self.page._paused():
            panel.lay(self.searching)

    def _open_needed(self):
        needed = tools_shelf.needs(self.shelf)
        if needed:
            self.open(needed[0])

    def top_in_view(self, viewport):
        """(The page's anchor when none of the chapter's rows is in view.) The first row of tiles in view — what a
        panel growing above the reader keeps in place — else the slab."""
        for line in self.lines.values():
            if line.isVisible() and line.mapTo(viewport, QPoint(0, 0)).y() + line.height() > 0:
                return line
        return self

    # --- Tab -------------------------------------------------------------------------------------------------- #
    def tab_chain(self, rows):
        """Tab's order through the screen: the needs mark, each row of tiles, then its panels' rows."""
        chain = [self.needs_mark]
        for small, tools in ((False, APPS), (True, SMALL)):
            chain += [self.tiles[tool] for tool in tools]
            for tool in tools:
                panel = self.panels.get(tool)
                if panel is None:
                    continue
                for row_id in ROWS_OF.get(tool, ()):
                    view = rows.get(row_id)
                    if view is not None:
                        chain += [w for w in view.findChildren(QWidget)
                                  if w.focusPolicy() & Qt.FocusPolicy.TabFocus and w.parentWidget() is not None]
                if panel.door is not None:
                    chain.append(panel.door)
                if panel.rounds_door is not None:
                    chain.append(panel.rounds_door)
                if tool == "ukai":
                    chain.append(self.ukai_mark)
                chain.append(panel.more)
        return chain



def _ai_voice_row(page):
    """AI voice's own row (`modules.irodori.qt_settings.AiAudioRow`, in the `ai_audio` slot), or None (its module
    absent, or not attached yet)."""
    slot = getattr(page, "slots", {}).get("ai_audio")
    if slot is None:
        return None
    return next((w for w in slot.findChildren(QWidget) if hasattr(w, "start_remove")), None)


def tsubasa_version():
    """(A worker.) tsubasa's version as its package says it; "" when it is here but names none (its program, run by
    Connect: `fit_check.find_tsubasa`); False when it is not found; None when the look failed (not known)."""
    try:
        from importlib import metadata
        return metadata.version("tsubasa-sync")
    except Exception:                                     # noqa: BLE001 — no package: its program, else none
        pass
    try:
        from app.connect import fit_check
        return "" if fit_check.find_tsubasa() else False
    except Exception:                                     # noqa: BLE001 — a look that fails: not known
        return None


def torii_version():
    """(A worker.) Torii's version ("" when it names none), or None: not on this computer (`app/torii.find`)."""
    from app import torii
    entry = torii.find()
    return entry["version"] if entry is not None else None


def listening_voices():
    """(A worker.) The listening rounds' voices by name, the default first (`modules.irodori`'s packs); [] without."""
    try:
        from modules.irodori import listen
        packs = listen._listening_packs()
        ids = sorted(sorted(packs), key=lambda k: k != listen.DEFAULT_VOICE)          # (as `listen.voices`)
        return [packs[v].get("name") or v for v in ids]
    except Exception:                                     # noqa: BLE001 — no voice module, or a broken pack: none
        return []


# --- Space (S15): *What's taking space?* -------------------------------------------------------------------------- #
class SpaceBar(QWidget):
    """A thing's share of the biggest (r2): the groove, the vein to its share — never less than its own height."""

    def __init__(self, parent=None, dashed=False):
        super().__init__(parent)
        self.share = 0
        self.dashed = dashed                              # a thing not here (r2): the groove, a dashed outline in it
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(_px(120), _px(6))

    def minimumSizeHint(self):
        return QSize(_px(24), _px(6))

    def set_share(self, share):
        if share != self.share:
            self.share = share
            self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        h = _px(6)
        groove = QRectF(0, (self.height() - h) / 2, self.width(), h)
        p.setBrush(sc._c("groove"))
        p.drawRoundedRect(groove, h / 2, h / 2)
        if self.dashed:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(sc._c("line-hi"), 1.0, Qt.PenStyle.DashLine))
            p.drawRoundedRect(groove.adjusted(0.5, 0.5, -0.5, -0.5), h / 2, h / 2)
        p.end()
        if self.share > 0:
            p = QPainter(self)
            sc.paint_vein(p, QRectF(groove.left(), groove.top(), max(h, groove.width() * self.share / 100), h))
            p.end()


class SpaceLine(QWidget):
    """One thing on this computer: its name (Covers: their number beside it), its bar, its size and — its owner's
    remove (AI voice, Covers) or its panel (Anki Miner, hato, YouTube: no remove in Surasura). `install` (AI voice
    not here, r2): dim, a dashed bar, *+ 5.0 GB* and *Install*, which opens its panel."""

    def __init__(self, thing, parent=None, install=False):
        super().__init__(parent)
        self.thing = thing
        self.setObjectName(f"toolspace-{thing}" + ("-install" if install else ""))
        box = QHBoxLayout(self)
        name, _small = T.SPACE_NAMES[thing]
        self.label = QWidget(self)                        # its name and the small words beside it: one column
        named = QHBoxLayout(self.label)
        named.setContentsMargins(0, 0, 0, 0)
        self.name = QLabel(name, self.label)
        self.name.setObjectName("settingslabel")
        self.small = QLabel("", self.label)
        self.small.setObjectName("settingshelp")
        self.small.setVisible(False)
        named.addWidget(self.name)
        named.addWidget(self.small)
        named.addStretch(1)
        self.bar = SpaceBar(self, dashed=install)
        self.size = QLabel("", self)
        self.size.setObjectName("settingsvalue")
        self.size.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if install:
            self.name.setEnabled(False)                       # greyed (r2's dim line): not on this computer
            self.size.setEnabled(False)
            self.action = QPushButton(T.SPACE_INSTALL, self)
            self.action.setToolTip(T.SPACE_INSTALL_DOOR)              # (its sizes once measured)
            self.action.setAccessibleName(T.SPACE_ACTION_NAME.format(name=name, action=T.SPACE_INSTALL))
        elif thing in tools_space.REMOVES:
            self.action = qpress.room(QPushButton(T.SPACE_REMOVE, self), end=True)
            self.action.setToolTip(T.SPACE_REMOVE_TIPS[thing])
            self.action.setAccessibleName(T.SPACE_ACTION_NAME.format(name=name, action=T.SPACE_REMOVE))
        else:
            self.action = QPushButton(T.SPACE_OPEN, self)
            self.action.setToolTip(T.SPACE_OPEN_TIP.format(name=name))
            self.action.setAccessibleName(T.SPACE_ACTION_NAME.format(name=name, action=T.SPACE_OPEN))
        self.action.setObjectName("windowlink")
        self.action.setProperty("plain", "true")                  # r2: plain words, no underline (the stylesheet's)
        self.action.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        box.addWidget(self.label)
        box.addWidget(self.bar, 1)
        box.addWidget(self.size)
        box.addWidget(self.action)
        self.ruled = False                                # a hairline over it: every line but the first (r2)

    def set_ruled(self, ruled):
        if ruled != self.ruled:
            self.ruled = ruled
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.ruled:
            p = QPainter(self)
            p.setPen(QPen(sc._c("needs-row-border"), 1.0))
            side = self.layout().contentsMargins().left()
            p.drawLine(QPointF(side, 0.5), QPointF(self.width() - side, 0.5))
            p.end()

    def set_size(self, size, share):
        words = tools_space.words(size.bytes)
        if self.size.text() != words:
            self.size.setText(words)
        small = T.SPACE_NAMES[self.thing][1].format(n=f"{size.files:,}")
        if self.small.text() != small:
            self.small.setText(small)
            if self.small.isHidden() == bool(small):
                self.small.setVisible(bool(small))
        self.bar.set_share(share)

    def restyle(self, side, name_w):
        box = self.layout()
        box.setContentsMargins(side, _px(4), side, _px(4))
        box.setSpacing(_px(20))
        self.label.layout().setSpacing(_px(8))
        self.setMinimumHeight(_px(46))
        # r2's columns: the name (150, or the longest name's), the bar, the size (76), the action (84)
        self.label.setFixedWidth(name_w)
        self.size.setFixedWidth(_px(76))
        self.action.setFixedWidth(_px(84))


class SpaceArea(QWidget):
    """*What's taking space?* (S15; r2's ON THIS PC): its group's name, then a card — the question, the total and the
    free space at its right, one line per thing found, biggest first. In the page's column under the Tools slab
    (`ToolsSlab`), shown with it, never while a search stands. Until measured: *…* and no lines."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("toolspace")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.group = QLabel(T.SPACE_GROUP.upper(), self)
        self.group.setObjectName("settingsgroup")
        self.group.setAccessibleName(T.SPACE_GROUP)
        box.addWidget(self.group)
        self.card = style.styled(QWidget(self), "settingsslab")
        self.card.setProperty("tint", "false")
        card = QVBoxLayout(self.card)
        card.setSpacing(0)
        head = QHBoxLayout()
        self.head = head
        self.question = QLabel(T.SPACE_HEAD, self.card)
        self.question.setObjectName("settingsquestion")
        self.question.setAccessibleName(T.SPACE_HEAD)
        head.addWidget(self.question)
        head.addStretch(1)
        self.total = QLabel(T.SPACE_MEASURING, self.card)
        self.total.setObjectName("settingsquestion")
        self.free = QLabel("", self.card)
        self.free.setObjectName("settingshelp")
        self.free.setToolTip(T.SPACE_FREE_TIP)
        head.addWidget(self.total, 0, Qt.AlignmentFlag.AlignBaseline)
        head.addWidget(self.free, 0, Qt.AlignmentFlag.AlignBaseline)
        card.addLayout(head)
        self.box = QVBoxLayout()
        self.box.setSpacing(0)
        card.addLayout(self.box)
        self.lines = {}
        self.order = ()
        for thing in tools_space.THINGS:
            line = SpaceLine(thing, self.card)
            line.setVisible(False)
            self.lines[thing] = line
            self.box.addWidget(line)
        self.install = SpaceLine("ai_voice", self.card, install=True)     # AI voice not here: what it would take
        self.install.setVisible(False)
        self.box.addWidget(self.install)
        self.none = QLabel(T.SPACE_NONE, self.card)
        self.none.setObjectName("settingshint")
        self.none.setVisible(False)
        card.addWidget(self.none)
        for hidden in (*self.lines.values(), self.install, self.none):
            hidden.resize(0, 0)            # first shown inside the page's pass: no default 100 x 30 painted over the head
        box.addWidget(self.card)
        self.space = None
        self.voice_here = False                           # AI voice's tile shows (a Japanese library, its module here)
        self.restyle()

    def show_space(self, space):
        """The lines as `space` says (None: not measured yet) — biggest first; only what moved."""
        self.space = space
        total = T.SPACE_MEASURING if space is None else tools_space.words(tools_space.total(space))
        if self.total.text() != total:
            self.total.setText(total)
        free = "" if space is None or space.free is None else T.SPACE_FREE.format(free=tools_space.words(space.free))
        if self.free.text() != free:
            self.free.setText(free)
        order = tuple(tools_space.order(space))
        if order != self.order:
            self.order = order
            for at, thing in enumerate(order):                       # biggest first, the rest after (hidden)
                self.box.removeWidget(self.lines[thing])
                self.box.insertWidget(at, self.lines[thing])
                self.lines[thing].set_ruled(at > 0)
        for thing, line in self.lines.items():
            shows = thing in order
            if shows:
                line.set_size(space.sizes[thing], tools_space.share(space, thing))
            if line.isHidden() == shows:
                line.setVisible(shows)
        self._show_install()
        self.restyle()

    def offer_install(self, voice_here):
        """(The shelf's refresh.) AI voice's tile shows or not: its install line follows, once measured."""
        if voice_here != self.voice_here:
            self.voice_here = voice_here
            self._show_install()

    def _show_install(self):
        """The dim *AI voice · + 5.0 GB · Install* line, last (r2): measured, AI voice's tile showing, nothing of it on
        this computer (a voice stopped half-way has its own line, its size and *Remove*)."""
        sizes = self.space.install if self.voice_here and self.space is not None else None
        shows = sizes is not None and "ai_voice" not in self.space.sizes
        if shows:
            words = T.SPACE_INSTALL_SIZE.format(size=tools_space.words(sizes[0]))
            if self.install.size.text() != words:
                self.install.size.setText(words)
                self.install.action.setToolTip(T.SPACE_INSTALL_TIP.format(cpu=tools_space.words(sizes[0]),
                                                                          gpu=tools_space.words(sizes[1])))
            self.install.set_ruled(bool(self.order))
        if self.install.isHidden() == shows:
            self.install.setVisible(shows)
        none = self.space is not None and not self.order and not shows      # (the look may show the tile later)
        if none and self.none.text() != T.SPACE_NONE:
            self.none.setText(T.SPACE_NONE)
        if self.none.isHidden() == none:
            self.none.setVisible(none)

    def show_failed(self):
        """The measure failed: no total, a line saying so (read again the next time Space shows)."""
        self.show_space(None)
        self.total.setText("")
        self.none.setText(T.SPACE_CANT)
        self.none.setVisible(True)

    def restyle(self):
        """The slab's own padding and width (a chapter's: `Slab.restyle`), its lines' columns as r2's."""
        f = _f()
        top, side = theme.SPACING["settings-slab-pad"]
        top, side = round(top * f), round(side * f)
        self.setMaximumWidth(round(theme.size("settings-column-max", style.current()[1])))
        self.card.layout().setContentsMargins(0, top, 0, top)
        self.head.setContentsMargins(side, 0, side, round(theme.SPACING["settings-chapter-gap"] * f))
        self.head.setSpacing(_px(10))
        self.none.setContentsMargins(side, 0, side, 0)
        shown = [line for line in self.lines.values() if not line.isHidden()] or list(self.lines.values())
        name_w = max([_px(150)] + [line.label.sizeHint().width() for line in shown])
        for line in (*self.lines.values(), self.install):
            line.restyle(side, name_w)


def measure_space(settings, language):
    """(A worker.) `tools_space.measure`, logged with how long it took (the budget, measured: the register)."""
    space = tools_space.measure(settings, language)
    applog.log("settings", f"Tools' space measured in {space.seconds * 1000:.0f} ms")
    return space


# --- the quiet list on Tools ---------------------------------------------------------------------------------------- #
class ToolLine(frame.ListLine):
    """A tool in the quiet list: its name; under the pointer, its state; an amber stone at its right while it needs
    you; lit while its panel is open."""

    def __init__(self, tool, answer_of, parent=None):
        super().__init__(tool, T.TOOLS[tool][0], answer_of, parent)
        self.needs = False

    def set_needs(self, needs):
        if needs != self.needs:
            self.needs = needs
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.needs and not self.underMouse():
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            side = _px(12)
            paint_state_stone(p, QPointF(self.width() - side / 2 - _px(10), self.height() / 2), side, "", NEEDS)
            p.end()


class ToolsList(QWidget):
    """The quiet list on the Tools side (see the module's doc)."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self.page = page
        self.setAccessibleName(T.LIST_NAME)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.heads, self.lines = {}, {}
        self.states = {}
        for head, tools in (("apps", APPS), ("in_surasura", SMALL)):
            label = QLabel(T.LIST_HEADS[head].upper(), self)
            label.setObjectName("settingslisthead")
            label.setAccessibleName(T.LIST_HEADS[head])
            self.heads[head] = label
            box.addWidget(label)
            for tool in tools:
                line = ToolLine(tool, self.answer_of, self)
                line.setToolTip(T.TOOLS[tool][2])
                line.setAccessibleName(T.TOOLS[tool][0])
                line.clicked.connect(lambda _c=False, t=tool: open_tool(self.page, t))
                line.setVisible(tool in APPS + ("tsubasa",))
                self.lines[tool] = line
                box.addWidget(line)
        label = QLabel(T.SPACE_GROUP.upper(), self)                  # S15: ON THIS PC · Space (its total)
        label.setObjectName("settingslisthead")
        label.setAccessibleName(T.SPACE_GROUP)
        self.heads["on_this_pc"] = label
        box.addWidget(label)
        self.space_words = ""
        self.space_line = frame.ListLine("space", T.SPACE_LIST, self.answer_of, self)
        self.space_line.setCheckable(False)
        self.space_line.setToolTip(T.SPACE_HEAD)
        self.space_line.setAccessibleName(T.SPACE_LIST)
        self.space_line.clicked.connect(lambda _c=False: open_space(self.page))
        box.addWidget(self.space_line)
        box.addStretch(1)
        self.restyle()

    def answer_of(self, tool):
        if tool == "space":
            return self.space_words
        state = self.states.get(tool)
        return state_words(state) if state is not None else ""

    def show_space(self, space):
        """Space's line says the total under the pointer once measured."""
        self.space_words = tools_space.words(tools_space.total(space)) if space is not None else ""

    def show_states(self, shelf, opened):
        """The lines as the shelf says: shown with their tile, the amber stone, the open one lit."""
        self.states = dict(shelf)
        for tool, line in self.lines.items():
            state = shelf[tool]
            if line.isHidden() == state.shows:
                line.setVisible(state.shows)
            line.set_needs(state.level == NEEDS)
            lit = tool == opened
            if line.isChecked() != lit:
                line.setChecked(lit)
        for head, tools in (("apps", APPS), ("in_surasura", SMALL)):
            shows = any(not self.lines[t].isHidden() for t in tools)
            if self.heads[head].isHidden() == shows:
                self.heads[head].setVisible(shows)

    def restyle(self):
        self.layout().setSpacing(round(2 * _f()))


def open_space(page):
    """*What's taking space?* brought into view from the list: Tools shown, its slab built, Space at the top."""
    if page.side != "tools":
        page.set_side("tools")
    page._finish_build_of("tools")
    slab = page.slabs.get("tools")
    if slab is None:
        return
    slab.bring_space()


def open_tool(page, tool, fold=False):
    """A tool opened from anywhere on the page (its list line): Tools shown, its slab built, its panel open and in
    view (`fold`: its fold open too); tsubasa (no panel) brought into view."""
    if page.side != "tools":
        page.set_side("tools")
    page._finish_build_of("tools")
    slab = page.slabs.get("tools")
    if slab is None:
        return
    if tool in NO_PANEL:
        tile = slab.tiles[tool]
        page._glide(tile, lambda: page._y_in_body(tile) - _px(14))
    else:
        slab.open(tool)
        if fold and not slab.panels[tool].fold_open:
            slab.fold(tool)
    tools_list = getattr(page, "tools_list", None)
    if tools_list is not None:
        tools_list.show_states(slab.shelf, slab.opened)
