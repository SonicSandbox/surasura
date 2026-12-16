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
from PyQt6.QtWidgets import QAbstractButton, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app import scrub, theme
from app.qt import applog, bridge, style
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_frame as frame
from app.qt import settings_tools_strings as T
from app.qt.settings_page import Slab, _alive
from app.services import tools_shelf
from app.services.tools_shelf import APPS, AWAY, HERE, NEEDS, SMALL

# Each tool's catalog rows (the `tools` chapter), in its panel in the catalog's order. A row of the chapter not named
# here is never shown (AniList, More from Houseki: `when=_never` until they exist).
ROWS_OF = {
    "anki_miner": ("anki_miner", "connect_anki_miner_profile"),
    "hato": ("hato", "jimaku"),
    "ukai": ("ukai",),
    "piyo": ("practice_ai", "practice_keep_rounds"),
    "card_order": ("enable_junban", "junban_scope", "junban_phrases", "junban_off_list", "junban_later_flag",
                   "junban_later_suspend", "junban_auto_reorder", "junban_auto_actions", "put_back"),
    "ai_voice": ("ai_audio",),
    "youtube": ("enable_youtube_transcripts", "enable_youtube_preview"),
}
TOOL_OF = {row_id: tool for tool, rows in ROWS_OF.items() for row_id in rows}
UNSHOWN = ("anilist", "more_from_houseki")       # the chapter's rows no tool holds (hidden until they exist)
# A panel's door to the tool's own window, when it has one and no row of its own here (Backfill: its window)
DOORS = {"backfill": "backfill"}
NO_PANEL = ("tsubasa",)                           # ships inside Surasura, nothing to set: its tile opens nothing
LOGOS = {"anki_miner": "anki_miner", "hato": "hato", "ukai": "ukai", "piyo": "piyo", "tsubasa": "tsubasa"}


def _f():
    return theme.text_factor(style.current()[1])


def _px(n):
    return round(n * _f())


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
            tip = T.TSUBASA_TIP.format(state=state)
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
        if self.small:
            h = _px(14) + max(name, _px(26)) + _px(6) + line + _px(7) + state + _px(14)
        else:
            h = _px(22) + self._logo_px() + _px(12) + name + _px(3) + line + _px(14) + state + _px(20)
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

    def _name_line(self, p, top, rect, centre_x=None, left=None):
        """Its name (and its native name, dim) on one line at `top`, centred on `centre_x` or from `left`."""
        name_font = sc._font("settings-tile-name")
        native_font = sc._font("settings-tile-line")
        name, native = scrub.shown(self.name), scrub.shown(self.native)
        tag = scrub.shown(T.BETA.upper()) if self.tool in T.BETA_TAGGED else ""
        fm_name, fm_small = QFontMetricsF(name_font), QFontMetricsF(native_font)
        gap = _px(6)
        extra = scrub.shown(native) or tag
        width = fm_name.horizontalAdvance(name) + (gap + fm_small.horizontalAdvance(extra) if extra else 0)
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
        room = rect.width() - 2 * _px(8)
        words = fm.elidedText(scrub.shown(text), Qt.TextElideMode.ElideRight, int(room))
        p.drawText(QRectF(rect.left() + _px(8), top, room, fm.height()), int(Qt.AlignmentFlag.AlignHCenter), words)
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
        top = rect.top() + _px(22)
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
        line_top = rect.top() + _px(14)
        mid = line_top + max(name_h, box) / 2
        name_w = QFontMetricsF(sc._font("settings-tile-name")).horizontalAdvance(scrub.shown(self.name))
        extra = T.BETA.upper() if self.tool in T.BETA_TAGGED else ""
        extra_w = (_px(6) + QFontMetricsF(sc._font("settings-tile-line")).horizontalAdvance(extra)) if extra else 0
        width = box + _px(9) + name_w + extra_w
        x = rect.center().x() - width / 2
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


# --- a panel ------------------------------------------------------------------------------------------------------- #
class Panel(QWidget):
    """A tool's panel, under its row of tiles: its name (shown only while a search stands), then its rows (the page's
    `RowView`s, in the catalog's order), or a door to the tool's own window."""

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
        self.rows = QVBoxLayout()
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        box.addLayout(self.rows)
        self.placed = []                          # the catalog index of each row placed, in order
        self.door = None
        self.said = None
        if tool in NO_PANEL:                      # nothing to set: a search finds it by name, and this says why
            self.said = QLabel(T.NOTHING_TO_SET, self)
            self.said.setObjectName("settingshint")
            self.said.setWordWrap(True)
            self.rows.addWidget(self.said)
        self.restyle()

    def place(self, widget, index):
        at = bisect.bisect(self.placed, index)
        self.placed.insert(at, index)
        self.rows.insertWidget(at, widget)

    def add_door(self, door):
        self.door = door
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(door)
        line.addStretch(1)
        self.rows.addLayout(line)

    def shown_rows(self):
        return [w for i in range(self.rows.count()) if (w := self.rows.itemAt(i).widget()) is not None
                and w is not self.said and not w.isHidden()]

    def restyle(self):
        row_x = theme.SPACING["settings-row"][1]
        self.layout().setContentsMargins(0, _px(6), 0, _px(10))
        self.name.setContentsMargins(round(row_x * _f()), _px(10), 0, _px(2))
        if self.said is not None:
            self.said.setContentsMargins(round(row_x * _f()), _px(4), 0, _px(6))
        if self.door is not None:
            self.rows.itemAt(self.rows.count() - 1).layout().setContentsMargins(round(row_x * _f()), _px(12), 0,
                                                                                 _px(8))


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
        page.after_first_build(self._read_tsubasa)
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
        self.needs_mark.updateGeometry()

    # --- where the page's rows go ------------------------------------------------------------------------------ #
    def place(self, widget, index, adv):
        """A row into its tool's panel; a group's name (the old holding place's headings) and a row no tool holds
        into the unseen bin."""
        row = getattr(widget, "row", None)
        tool = TOOL_OF.get(row.id) if row is not None else None
        if tool is None:
            widget.setParent(self._bin)
            return
        self.panels[tool].place(widget, index)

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
        return q in catalog._fold(" ".join((name, native, line, T.GLYPHS.get(tool, ""))))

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
            self.shelf = tools_shelf.tiles(self._settings_read(), self.page.language, self.page._ctx(), facts)
        except Exception as e:                                # noqa: BLE001 — a state never stops the page
            applog.log("settings", f"the tools' states: {type(e).__name__}: {e}")
            return
        for tool, tile in self.tiles.items():
            state = self.shelf[tool]
            tile.set_state(state)
        if self.opened is not None and not self.shelf[self.opened].shows:
            self.opened = None
        self.needs_mark.set_needs(tools_shelf.needs(self.shelf))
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
            if panel.isHidden() == shows:
                panel.setVisible(shows)
        hook = self.opened is not None and not searching
        if self.escape.isHidden() == hook:
            self.escape.setVisible(hook)
        needs = bool(self.needs_mark.words) and not searching
        if self.needs_mark.isHidden() == needs:
            self.needs_mark.setVisible(needs)

    def _facts_moved(self, _what=None):
        if _alive(self):
            with self.page._paused():
                self.refresh()

    def _read_tsubasa(self):
        bridge.run_in_worker(tsubasa_version, then=self._tsubasa,
                             failed=lambda info: applog.log("settings", f"tsubasa's version: {info[1]}"))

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
        if tool is not None and tool != self.opened and not self.searching and self.shelf[tool].shows:
            self.opened = tool
            self._lay()
            tools_list = getattr(self.page, "tools_list", None)
            if tools_list is not None:
                tools_list.show_states(self.shelf, self.opened)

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
        return chain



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
        box.addStretch(1)
        self.restyle()

    def answer_of(self, tool):
        state = self.states.get(tool)
        return state_words(state) if state is not None else ""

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


def open_tool(page, tool):
    """A tool opened from anywhere on the page (its list line): Tools shown, its slab built, its panel open and in
    view; tsubasa (no panel) brought into view."""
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
    tools_list = getattr(page, "tools_list", None)
    if tools_list is not None:
        tools_list.show_states(slab.shelf, slab.opened)
