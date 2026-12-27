"""*How far ahead should cards be ready?* and *In Anki, how do you tell Surasura?* — Ahead's and Flags' chapters (the
Settings revamp, S10; r7, DESIGN-LANGUAGE § 2).

`attach(page)` fills Ahead's picture with its three starts and draws Flags' three rows (`settings_page.CONTROLS`; each
row keeps its kind, so Reset this chapter, Undo, export and search go on as for any row):
- **Ahead** (`AheadTiles`): *Try it small · Full start · Pre-studied only* — setup's own starts (`setup_wizard.START_SIZES`),
  written through setup's own `_start_writes` (this language's cap, Pre-studied's switch) and the window's writer (the
  store's line), so *Your start* and the page can't disagree. A hand-set start lights no tile (`catalog.ahead_start`);
  its three values sit in the fold.
- **Swap / Ignore** (`FlagPicker`): Anki's seven flags, one job per flag (`review_loop.move_flags`): the other move's
  flag is dim, and picking it swaps the two (`catalog.flag_swap`); *I know it*'s flag is dim and never picked.
- ***I know it*** (`KnownFlags`): Suspended · Marked + **＋ flag** (one flag at most; Swap's and Ignore's not on offer),
  under the "and" rule (`known_signal.terms`): every state pressed in must be on the card. Its write carries
  `known_from_anki_chosen` (`catalog.change`).
A tablet that's in is raised (Q31: a multi-pick never wears a choice's vein); a flag picked wears the vein (one pick).
"""
import math

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QLabel, QWidget

from app import scrub, theme
from app.connect import review_loop, settings_values
from app.qt import applog
from app.qt import settings_catalog as catalog
from app.qt import settings_ch_flags_strings as FS
from app.qt import settings_controls as sc
from app.qt import settings_page
from app.qt import settings_strings as S
from app.qt import strings
from app.services import setup_wizard

PICTURE = "ahead_picture"
SWAP_ROW, IGNORE_ROW, KNOWN_ROW = "loop_swap_flag", "loop_ignore_flag", "known_from_anki"
CAP_ROW = "connect_backlog_cap"
MOVE_OF = {SWAP_ROW: review_loop.SWAP, IGNORE_ROW: review_loop.IGNORE}
WATCHED = {SWAP_ROW, IGNORE_ROW, KNOWN_ROW}
AHEAD_WATCHED = {"connect_backlog_cap", setup_wizard.PRESTUDIED_KEY}
LINE_DEFAULT = 20               # the store's line while unread (`settings_store.MINE_LINE_DEFAULT`)
DIM = 0.28                      # a flag on offer elsewhere: its colour this strong


def _flag_path(r, f):
    """Anki's flag in `r`: a pole and a notched pennant."""
    w, h = r.width(), r.height()
    s = min(w, h) * 0.62
    x0, y0 = r.center().x() - s * 0.38, r.center().y() - s * 0.5
    path = QPainterPath(QPointF(x0, y0))
    for x, y in ((x0 + s * 0.8, y0), (x0 + s * 0.62, y0 + s * 0.24), (x0 + s * 0.8, y0 + s * 0.48),
                 (x0 + s * 0.1, y0 + s * 0.48), (x0 + s * 0.1, y0 + s), (x0, y0 + s)):
        path.lineTo(QPointF(x, y))
    path.closeSubpath()
    return path


def _paint_flag(p, r, n, strength=1.0):
    colour = QColor(theme.ANKI_FLAG[n])
    colour.setAlphaF(strength)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(colour)
    p.drawPath(_flag_path(r, sc._f()))


def _join_w(fm):
    return fm.horizontalAdvance(FS.JOIN) + 2 * round(7 * sc._f())


def _paint_join(p, x, r, enabled):
    p.setPen(sc._c(theme.SETTINGS_TEXT["greyed" if not enabled else "unchosen"]))
    p.drawText(QRectF(x, r.top(), r.left() - x, r.height()), Qt.AlignmentFlag.AlignCenter, scrub.shown(FS.JOIN))


# --- Swap's and Ignore's picker --------------------------------------------------------------------------------------- #
class FlagPicker(sc.Choice):
    """Anki's seven flags, one picked (raised, its vein under it). `lead`: the move's other half, drawn before the flags
    and never pressed (*suspended or not*, dashed; *Suspend* +). `other`: the other move's flag — dim, and picking it
    swaps the two (the catalog writes both); `blocked`: *I know it*'s flag — dim, never picked."""

    def __init__(self, move, value, lead, dashed, tooltip=None, name=None, parent=None):
        self.move, self.lead, self.dashed = move, lead, dashed
        self.other, self.blocked = None, frozenset()
        options = [(n, FS.FLAG_NAMES[n - 1], None) for n in catalog.MOVE_FLAGS]
        super().__init__(options, self._held(value), tooltip=tooltip, name=name, parent=parent)
        self.setMouseTracking(True)

    def _held(self, value):
        """A hand-edited value that isn't a flag reads as the move's default (`review_loop.move_flags`)."""
        ok = not isinstance(value, bool) and value in catalog.MOVE_FLAGS
        return value if ok else review_loop.FLAG_DEFAULTS[self.move]

    def set_value(self, value):
        super().set_value(self._held(value))

    def set_options(self, options, value=None):
        """The flags offered (the page's refresh: `catalog.options`): the others are *I know it*'s, blocked. -> True
        when that moved."""
        offered = {v for v, *_rest in options}
        blocked = frozenset(n for n in catalog.MOVE_FLAGS if n not in offered)
        if blocked == self.blocked:
            return False
        self.blocked = blocked
        self.update()
        return True

    def set_other(self, n):
        if n != self.other:
            self.other = n
            self.update()

    def _choose(self, i):
        if self._options[i][0] in self.blocked:
            return
        super()._choose(i)

    def _part_tip(self, pos):
        i = self._at(pos)
        if i is None:
            return None
        n = self._options[i][0]
        colour = FS.FLAG_NAMES[n - 1]
        if n in self.blocked:
            return FS.FLAG_KNOWN_TIP.format(colour=colour)
        if n == self.other and n != self.value():
            other = review_loop.SWAP if self.move == review_loop.IGNORE else review_loop.IGNORE
            return FS.FLAG_SWAPS_TIP.format(colour=colour, move=FS.MOVE_NAMES[other])
        return FS.FLAG_TIP.format(colour=colour)

    # --- geometry ------------------------------------------------------------------------------------------- #
    def _lead_rect(self):
        fm = QFontMetricsF(sc._font("chip", 400))
        h = sc._px("settings-pill-h")
        return QRectF(0, 0, math.ceil(fm.horizontalAdvance(self._lead_text()) + 2 * sc._px("settings-pill-pad-x")), h)

    def _lead_text(self):
        return f"{FS.PAUSE}  {self.lead}"

    def _rects(self):
        fm = QFontMetricsF(sc._font("chip", 400))
        h = sc._px("settings-pill-h")
        gap = round(4 * sc._f())
        x = self._lead_rect().right() + (round(10 * sc._f()) if self.dashed else _join_w(fm))
        out = []
        for _n in catalog.MOVE_FLAGS:
            out.append(QRectF(x, 0, math.ceil(h * 1.05), h))
            x = out[-1].right() + gap
        return out

    def _rest(self, i):
        r = self._rects()[i]
        inset = r.width() * 0.22
        return (r.left() + inset, r.right() - inset)

    # --- paint ---------------------------------------------------------------------------------------------- #
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(sc._font("chip", 400))
        radius = theme.RADII["button-sm"]
        enabled = self.isEnabled()
        lead = self._lead_rect()
        if self.dashed:
            pen = QPen(sc._c(theme.SETTINGS_TEXT["greyed"]), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(lead.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
            p.setPen(self._ink(False))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sc._c("settings-tablet-on" if enabled else "settings-tablet"))
            p.drawRoundedRect(lead, radius, radius)
            p.setPen(self._ink(True))
        p.drawText(lead, Qt.AlignmentFlag.AlignCenter, scrub.shown(self._lead_text()))
        rects = self._rects()
        if not self.dashed:
            _paint_join(p, lead.right(), rects[0], enabled)
        for i, ((n, _label, _t), r) in enumerate(zip(self._options, rects)):
            lit = i == self._index
            if lit:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(sc._c("settings-tablet-on" if enabled else "settings-tablet"))
                p.drawRoundedRect(r, radius, radius)
            dim = n in self.blocked or (n == self.other and not lit)
            _paint_flag(p, r, n, (DIM if dim else 0.85 if not lit else 1.0) * (1.0 if enabled else 0.5))
        if enabled:
            sc.paint_vein(p, self._vein_rect(self.vein()))
        if self.hasFocus():
            sc.paint_ring(p, rects[self._cursor], radius)
        p.end()


# --- *I know it* -------------------------------------------------------------------------------------------------------- #
class KnownFlags(sc.Tablets):
    """Suspended · Marked + one flag at most (`known_from_anki`'s terms, the "and" rule). **＋ flag** opens Anki's seven
    in place (Swap's and Ignore's dim, never picked: `blocked`); a flag picked is a tablet — press it out to take it
    away. A state that's in is raised, never a vein or a tick (Q31)."""

    def __init__(self, value, tooltip=None, name=None, parent=None):
        self.blocked = frozenset()
        self.picking = False
        self._moves = None      # {move: flag} as the reader reads them (the chapter keeps it), for a tip's words
        options = [(term, label, None) for term, label in settings_values.KNOWN]
        super().__init__(options, multi=True, value=value, tooltip=tooltip, name=name, parent=parent)
        self.setMouseTracking(True)

    def flag(self):
        """The flag picked (1 … 7), or None."""
        return next((int(v[5:]) for v, _l, _t in self._options if v in self._picked and v.startswith("flag:")), None)

    def set_options(self, options):
        """The terms offered (the page's refresh: `catalog.options`): a flag not among them is Swap's or Ignore's,
        blocked. The picks are kept as saved (a clash is said in the row's line). -> True when that moved."""
        offered = {v for v, *_rest in options}
        blocked = frozenset(n for n in catalog.MOVE_FLAGS if f"flag:{n}" not in offered)
        if blocked == self.blocked:
            return False
        self.blocked = blocked
        self.update()
        return True

    def _tick_w(self, fm, pad):
        return 0.0

    def _entries(self):
        out = [("option", term, f"{glyph}  {word}") for term, (glyph, word) in FS.KNOWN_STATES.items()]
        flags = [int(v[5:]) for v, _l, _t in self._options if v in self._picked and v.startswith("flag:")]
        out += [("option", f"flag:{n}", FS.FLAG_NAMES[n - 1]) for n in flags]     # (two: hand-edited, both shown)
        if not flags and self.picking:
            out += [("flag", m, FS.FLAG_NAMES[m - 1]) for m in catalog.MOVE_FLAGS]
        elif not flags:
            out.append(("bed", None, FS.ADD_FLAG))
        return out

    def _layout(self, width):
        fm = QFontMetricsF(sc._font("chip", 400))
        h = sc._px("settings-pill-h")
        pad = sc._px("settings-pill-pad-x")
        join, gap = _join_w(fm), round(4 * sc._f())
        x = y = 0.0
        out, before = [], None
        for kind, key, label in self._entries():
            label = scrub.shown(label)
            if kind == "flag":
                w = math.ceil(h * 1.05)
            else:
                w = math.ceil(fm.horizontalAdvance(label) + 2 * pad + (h * 0.6 if str(key).startswith("flag:") else 0))
            if before is not None:
                x += gap if kind == "flag" and before == "flag" else join
            if x > 0 and width > 0 and x + w > width:
                x, y = 0.0, y + h + round(6 * sc._f())
            out.append((kind, key, label, QRectF(x, y, w, h), None))
            x += w
            before = kind
        return out

    def _activate(self, part):
        if not self.isEnabled():
            return
        kind, key = part[0], part[1]
        if kind == "bed":
            self.picking = True
            self._cursor = len(FS.KNOWN_STATES)
            self.updateGeometry()
            self.update()
            return
        if kind == "flag":
            if key in self.blocked:
                return
            self._picked = {v for v in self._picked if not v.startswith("flag:")} | {f"flag:{key}"}
            self.picking = False
            self._describe()
            self.updateGeometry()
            self.update()
            self.changed.emit(self.value())
            return
        if str(key).startswith("flag:"):        # the flag's tablet pressed out: it leaves, ＋ flag comes back
            self.picking = False
            self.updateGeometry()
        self._pick(key)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.picking:      # the picker closes; never the window (Esc rule)
            self.picking = False
            self.updateGeometry()
            self.update()
            event.accept()
            return
        super().keyPressEvent(event)

    def _part_tip(self, pos):
        _i, part, _cross = self._at(pos)
        if part is None:
            return None
        kind, key = part[0], part[1]
        if kind == "bed":
            return FS.ADD_FLAG_TIP
        if kind == "flag":
            colour = FS.FLAG_NAMES[key - 1]
            if key in self.blocked:
                flags = self._moves or {}
                move = next((m for m, n in flags.items() if n == key), review_loop.SWAP)
                return FS.FLAG_MOVE_TIP.format(colour=colour, move=FS.MOVE_NAMES[move])
            return FS.FLAG_TIP.format(colour=colour)
        if str(key).startswith("flag:"):
            return FS.FLAG_OUT_TIP
        return None

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(sc._font("chip", 400))
        radius = theme.RADII["button-sm"]
        pad = sc._px("settings-pill-pad-x")
        enabled = self.isEnabled()
        right, before = None, None
        for i, (kind, key, label, r, _cross) in enumerate(self._parts()):
            if right is not None and r.left() > right and not (kind == "flag" and before == "flag"):
                _paint_join(p, right, r, enabled)
            right, before = r.right(), kind
            if kind == "bed":
                p.setPen(QPen(sc._c(theme.SETTINGS_TEXT["greyed"]), 1, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
                p.setPen(self._ink(False))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, scrub.shown(label))
            elif kind == "flag":
                _paint_flag(p, r, key, (DIM if key in self.blocked else 0.9) * (1.0 if enabled else 0.5))
            else:
                lit = key in self._picked
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(sc._c("settings-tablet-on" if lit and enabled else "settings-tablet"))
                p.drawRoundedRect(r, radius, radius)
                text = r
                if str(key).startswith("flag:"):
                    glyph = QRectF(r.left() + pad * 0.6, r.top(), r.height() * 0.6, r.height())
                    _paint_flag(p, glyph, int(key[5:]), 1.0 if enabled else 0.5)
                    text = r.adjusted(glyph.width() + pad * 0.3, 0, 0, 0)
                p.setPen(self._ink(lit))
                p.drawText(text, Qt.AlignmentFlag.AlignCenter, scrub.shown(label))
            if self.hasFocus() and i == self._cursor:
                sc.paint_ring(p, r, radius)
        p.end()


# --- Ahead's starts --------------------------------------------------------------------------------------------------- #
class Stones(QWidget):
    """A start's small drawing: the episodes it covers, lit, then the ones after, grey (pre-studied: the two you went
    through, starred)."""
    COUNTS = {"small": (3, 5), "full": (20, 0), "prestudied": (2, 6)}

    def __init__(self, start, parent=None):
        super().__init__(parent)
        self.start = start
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def sizeHint(self):
        return QSize(round(150 * sc._f()), round(26 * sc._f()))

    def minimumSizeHint(self):
        return QSize(round(60 * sc._f()), round(26 * sc._f()))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        f = sc._f()
        lit, grey = self.COUNTS[self.start]
        n = lit + grey
        step = min(16 * f, self.width() / max(1, n))
        size = min(step * 0.82, 12 * f)
        cy = self.height() / 2
        base, light, _edge = theme.GEM["sapphire"]
        for i in range(n):
            cx = step * i + step / 2
            p.setPen(Qt.PenStyle.NoPen)
            if i < lit:
                gem = QPainterPath(QPointF(cx, cy - size * 0.6))
                for x, y in ((cx + size * 0.42, cy - size * 0.25), (cx + size * 0.42, cy + size * 0.3),
                             (cx, cy + size * 0.6), (cx - size * 0.42, cy + size * 0.3), (cx - size * 0.42, cy - size * 0.25)):
                    gem.lineTo(QPointF(x, y))
                gem.closeSubpath()
                p.setBrush(QColor(light if self.start == "prestudied" else base))
                p.drawPath(gem)
                if self.start == "prestudied":
                    p.setBrush(QColor(theme.STONE["pre-spark"]))     # J-STONES: pre-studied's sparkle
                    p.drawEllipse(QPointF(cx + size * 0.45, cy - size * 0.55), size * 0.12, size * 0.12)
            else:
                p.setBrush(QColor(theme.CARD["dim"]))
                p.drawEllipse(QPointF(cx, cy), size * 0.36, size * 0.33)
        p.end()


class AheadTiles(sc.ChoiceTiles):
    """The starts this Surasura offers (`setup_wizard.starts`), each with its drawing."""

    def __init__(self, value=None, parent=None):
        options = []
        for start in setup_wizard.starts():
            name, line, tip = FS.TILES[start]
            n, cap = setup_wizard.START_SIZES[start]
            options.append((start, name, line.format(n=n), tip.format(cap=cap)))
        super().__init__(options, value, name=FS.TILES_NAME)
        for start in setup_wizard.starts():
            self.slot(start).layout().addWidget(Stones(start), 0, Qt.AlignmentFlag.AlignLeft)


# --- the chapter ------------------------------------------------------------------------------------------------------- #
class FlagsChapter:
    """One page's Ahead tiles and Flags controls, kept in step with the settings (and the store's line)."""

    def __init__(self, page):
        self.page = page
        self.pickers = {}
        self.known = None
        self.tiles = None
        self._asked_line = None             # a tile's line, until the library holds it
        self._heard = None
        slot = page.slots.get(PICTURE)
        if slot is not None:
            self.tiles = AheadTiles(self.lit())
            self.tiles.changed.connect(self._start)
            slot.layout().addWidget(self.tiles)
        page.bridge.settings_written.connect(self._written)
        page.language_set.connect(self._switched)
        self.now = None                         # S12: *N now* beside *Waiting at most* (r7)
        page.row_built.connect(self._built)
        page.waiting_seen.connect(self._waiting)
        switched = getattr(page.shell, "library_switched", None)
        if switched is not None:                # a language switch's new library bridge (after Settings followed)
            switched.connect(self._switched)
        self._hear()

    # --- Ahead ----------------------------------------------------------------------------------------------- #
    def _built(self, row_id):
        if row_id != CAP_ROW or row_id not in self.page.rows:
            return
        view = self.page.rows[row_id]
        self.now = QLabel(view.slot)
        self.now.setObjectName("settingsaffix")
        self.now.hide()                         # (nothing said until a count is heard)
        view.slot.layout().addWidget(self.now)
        self._waiting(getattr(getattr(self.page.shell, "anki_mark", None), "waiting", None))

    def _waiting(self, n):
        """The new cards waiting in Anki now (the status service's count, the footer's *Anki · N waiting*): none
        heard yet (no backlog file), nothing said."""
        if self.now is None or not settings_page._alive(self.now):
            return
        words = "" if n is None else FS.WAITING_NOW.format(n=max(0, int(n)))
        if words != self.now.text():
            self.now.setText(words)
            self.now.setVisible(bool(words))

    def _switched(self, *_args):
        """Another language's library: its bridge heard, a line asked of the last one dropped, the tiles lit again."""
        self._asked_line = None
        self._light()

    def _hear(self):
        heard = getattr(self.page.shell, "library_bridge", None)
        if heard is self._heard:
            return
        old, self._heard = self._heard, heard
        for bridge_, connect in ((old, False), (heard, True)):
            if bridge_ is None:
                continue
            try:
                (bridge_.library_changed.connect if connect else bridge_.library_changed.disconnect)(self._light)
            except (TypeError, RuntimeError):
                pass

    def line(self):
        """The store's *Mine automatically* line (a tile's, until the library holds it), or None while unread."""
        reader = getattr(self.page.services, "library", None)
        try:
            options = reader.options() if reader is not None else {}
        except Exception:
            options = {}
        held = options.get("mine_line", LINE_DEFAULT) if options else None
        if self._asked_line is not None:
            writer = getattr(self.page.services, "writer", None)
            try:
                waiting = bool(writer.pending()) if writer is not None else False
            except Exception:
                waiting = False
            if held == self._asked_line or not waiting:     # landed, or no longer on the writer's queue
                self._asked_line = None
            else:
                return self._asked_line
        return None if held is None else int(held)

    def lit(self):
        return catalog.ahead_start(self.page._settings(), self.page.language, self.line())

    def _light(self, *_args):
        self._hear()
        if self.tiles is not None and settings_page._alive(self.tiles):
            lit = self.lit()
            if self.tiles.value() != lit:
                self.tiles.set_value(lit)

    def _start(self, start):
        """A tile pressed: setup's own writes (this language's cap, Pre-studied's switch) and the store's line, one
        toast with one Undo putting all three back."""
        page, language = self.page, self.page.language
        settings = page._settings()
        before = (catalog.value_of(settings, "connect_backlog_cap"), settings.get(setup_wizard.PRESTUDIED_KEY),
                  self.line())
        changes = setup_wizard._start_writes({"start": start}, settings, language)
        self._write(settings, changes, setup_wizard.START_SIZES[start][1])
        why = self._set_line(setup_wizard.START_SIZES[start][0])
        if not changes and (why or self._asked_line is None):       # nothing written: the tiles say what holds
            self._light()
        said = FS.LINE_NOT_WRITTEN.format(why=strings.store_reason(why)) if why else S.SAVED     # (the cap and the switch are written)
        page._toast(said, lambda: page._undo(lambda: self._put_back(language, before)))

    def _write(self, settings, changes, cap):
        page = self.page
        rest = {k: v for k, v in changes.items() if k != "connect_backlog_cap"}
        if "connect_backlog_cap" in changes:            # this language's cap, merged at write time (setup's own)
            page.store.set(rest, update=setup_wizard._cap_update(page.language, cap), keys=("connect_backlog_cap",))
            from app.qt import settings_store
            settings_store.kick_on_release(settings, changes, page.store, win=page.shell)    # Connect looks again
        elif rest:
            page._write(settings, rest)

    def _set_line(self, n):
        """The store's line to `n` through the window's writer -> why it can't be written now, else None."""
        writer = getattr(self.page.services, "writer", None)
        if writer is None or n == self.line():
            return None
        why = writer.reason()
        if why is not None:
            return why
        self._asked_line = n
        try:
            if writer.set_options(mine_line=n) is None:     # refused after all (`Writer.reason` raced)
                self._asked_line = None
        except Exception as e:                          # the store refused: said in the log, the tiles follow it
            self._asked_line = None
            applog.log("settings", f"Ahead: the line not written: {e!r}")
        return None

    def _put_back(self, language, before):
        if self.page.language != language:              # another language shown since: its entry isn't this one
            return
        cap, prestudied, line = before
        settings = self.page._settings()
        from app.connect.settings_values import cap_of
        changes = {}
        held_cap = cap_of(cap if cap is not None else 300, language)
        if cap_of(settings.get("connect_backlog_cap", 300), language) != held_cap:
            changes["connect_backlog_cap"] = held_cap
        if setup_wizard.prestudied_here() and settings.get(setup_wizard.PRESTUDIED_KEY) != prestudied:
            changes[setup_wizard.PRESTUDIED_KEY] = prestudied is True
        self._write(settings, changes, held_cap)
        if line is not None:
            self._set_line(line)

    # --- Flags ----------------------------------------------------------------------------------------------- #
    def picker(self, row, value, settings):
        move = MOVE_OF[row.id]
        swap = move == review_loop.SWAP
        picker = FlagPicker(move, value, FS.SWAP_LEAD if swap else FS.IGNORE_LEAD, dashed=swap, tooltip=row.tip,
                            name=row.label)
        picker.set_options(catalog.options(row, settings, self.page.language))
        self.pickers[row.id] = picker
        self._marks(settings)
        return picker

    def known_control(self, row, value, settings):
        self.known = KnownFlags(value, tooltip=row.tip, name=row.label)
        self.known.set_options(catalog.options(row, settings, self.page.language))
        self._marks(settings)
        return self.known

    def _marks(self, settings):
        flags = review_loop.move_flags(settings)
        for row_id, picker in self.pickers.items():
            if settings_page._alive(picker):
                other = review_loop.IGNORE if MOVE_OF[row_id] == review_loop.SWAP else review_loop.SWAP
                picker.set_other(flags[other])
        if self.known is not None:
            self.known._moves = flags

    def _written(self, keys):
        keys = set(keys or ())
        if keys & WATCHED:
            self._marks(self.page._settings())
        if keys & AHEAD_WATCHED:
            self._light()


def _chapter(page):
    return getattr(page, "flags_chapter", None)


def _picker(row, value, settings, page):
    chapter = _chapter(page)
    return chapter.picker(row, value, settings) if chapter is not None else None


def _known(row, value, settings, page):
    chapter = _chapter(page)
    return chapter.known_control(row, value, settings) if chapter is not None else None


def attach(page):
    """Ahead's tiles and Flags' controls filled into `page` -> its `FlagsChapter`."""
    page.flags_chapter = chapter = FlagsChapter(page)
    settings_page.CONTROLS.update({SWAP_ROW: _picker, IGNORE_ROW: _picker, KNOWN_ROW: _known})
    return chapter
