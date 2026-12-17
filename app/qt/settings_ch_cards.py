"""*How should your card look?* — Card look's chapter (the Settings revamp, S8; r7, DESIGN-LANGUAGE § 2.2).

`attach(page)` fills the chapter's picture (`card_picture.CardLook`: his newest card Surasura made, else the sample)
and draws its three rows (`settings_page.CONTROLS`; each row keeps its kind, so Reset this chapter, Undo, export and
search go on as for any row):
- *Surasura adds* (`card_adds`): the chips (`FillChips`: a glyph and a name, a short vein under each one in). While
  *Every field* is chosen, Readings and Pitch wear the lock: they never write over what a card holds (`backfill.MAKING`).
- *into* (`junban_backfill_replace`) and *when* (`junban_auto_backfill`): two tiles each, with a small drawing.
  *Every field* is press-only (Backfill forces it too, `backfill.py`): choosing it writes *When I press* with it, and
  *By itself* while it is on writes *Empty fields* with it — one write, one Undo.
Without 順 Junban (or with it off) the card shows as it is and the rows don't.

*Fill cards…* (S9) is the module's (`modules/junban/qt_fill_place.py`, lazy-imported: no module, no button): placed
under *when* and shown while *When I press* is, it opens the cards Backfill would fill in the three rows' place (the page
holds them hidden, `page.hold_rows`), and the card above shows the lit row's card with what the fill writes in it.
"""
from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from app import scrub, theme
from app.qt import applog, bridge, press
from app.qt import card_picture
from app.qt import settings_catalog as catalog
from app.qt import settings_ch_cards_strings as CS
from app.qt import settings_controls as sc
from app.qt import settings_page
from app.qt import settings_strings as S
from app.qt import style
from app.services import card_look

PICTURE = "card_picture"
REPLACE, AUTO = "junban_backfill_replace", "junban_auto_backfill"
WATCHED = {catalog.FILLS_KEY, catalog.MARKS_KEY, REPLACE, AUTO, "enable_junban"}
OPTION_ROWS = (catalog.CARD_ADDS, REPLACE, AUTO)     # the rows the fill list stands in for while it is open (S9)
STALE = WATCHED | {"junban_backfill_deck", "junban_backfill_cards", "junban_backfill_fields",
                   "junban_backfill_note_languages", "junban_url", "anki_connect_url"}     # a preview made before one of these is stale
MAKING = ("furigana", "pitch")           # `backfill.MAKING`, when the module is absent


def _making():
    try:
        from modules.junban import backfill
        return tuple(backfill.MAKING)
    except ImportError:
        return MAKING


# --- the chips ------------------------------------------------------------------------------------------------------ #
class FillChips(sc.Tablets):
    """*Surasura adds*: one chip a part, glyph and name, any number in — a chip that's in is raised (the lit tablet;
    never a vein, a choice's one pick: Q31), with no tick (the chips are the card's parts). `set_locked(keys)`: those
    wear 🔒 and its tip."""

    def __init__(self, keys, value=None, tooltip=None, name=None, parent=None):
        self.locked = frozenset()
        options = [(key, CS.OPTIONS[catalog.CARD_ADDS][key], CS.CHIPS[key][2]) for key in keys]
        super().__init__(options, multi=True, value=value, tooltip=tooltip, name=name, parent=parent)
        self.setMouseTracking(True)

    def set_locked(self, keys):
        keys = frozenset(keys or ())
        if keys != self.locked:
            self.locked = keys
            self.updateGeometry()
            self.update()

    def _tick_w(self, fm, pad):
        return 0.0

    def _entries(self):
        return [("option", v, f"{l}  🔒" if v in self.locked else l) for v, l, _t in self._options]

    def _part_tip(self, pos):
        _i, part, _cross = self._at(pos)
        if part is not None and part[0] == "option" and part[1] in self.locked:
            return CS.LOCKED_TIP
        return super()._part_tip(pos)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(sc._font("chip", 400))
        radius = theme.RADII["button-sm"]
        enabled = self.isEnabled()
        for i, (_kind, key, label, r, _cross) in enumerate(self._parts()):
            lit = key in self._picked
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sc._c("settings-tablet-on" if lit and enabled else "settings-tablet"))
            p.drawRoundedRect(r, radius, radius)
            p.setPen(self._ink(lit))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, scrub.shown(label))
            if self.hasFocus() and i == self._cursor:
                sc.paint_ring(p, r, radius)
        p.end()


# --- the tiles' drawings -------------------------------------------------------------------------------------------- #
class Drawing(QWidget):
    """A tile's small drawing: `empty` (your line stays, Surasura's fill the rest), `every` (Surasura's on every
    line), `auto` (a card going round), `press` (a button under the pointer). Grey is yours, blue Surasura's."""

    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def sizeHint(self):
        f = sc._f()
        return QSize(round(46 * f), round(34 * f))

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        f = sc._f()
        yours, ours = QColor(theme.CARD["dim"]), sc._c("accent")
        box = QRectF(0, 0, 40 * f, 30 * f)
        if self.kind in ("empty", "every"):
            p.setPen(QPen(yours, 1))
            p.setBrush(style.qcolor(theme.FIXED["tile-sketch"]))
            p.drawRoundedRect(box, 5, 5)
            p.setPen(Qt.PenStyle.NoPen)
            for i, w in enumerate((0.45, 0.7, 0.6, 0.5)):
                p.setBrush(yours if self.kind == "empty" and i == 0 else ours)
                p.drawRoundedRect(QRectF(7 * f, (5 + 5.5 * i) * f, (40 - 14) * f * w / 0.7, 2.5 * f), 1, 1)
        elif self.kind == "auto":
            card = QRectF(12 * f, 3 * f, 16 * f, 24 * f)
            p.setPen(QPen(yours, 1))
            p.setBrush(style.qcolor(theme.FIXED["tile-sketch"]))
            p.drawRoundedRect(card, 3, 3)
            p.setPen(QPen(ours, 1.6 * f))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for i in range(3):
                p.drawLine(QPointF(15 * f, (9 + 5 * i) * f), QPointF(25 * f, (9 + 5 * i) * f))
            p.drawArc(QRectF(2 * f, 4 * f, 12 * f, 18 * f), 100 * 16, 80 * 16)
            p.drawArc(QRectF(26 * f, 8 * f, 12 * f, 18 * f), 280 * 16, 80 * 16)
        else:                                               # press: a button, the pointer on it
            p.setPen(QPen(yours, 1))
            p.setBrush(style.qcolor(theme.FIXED["tile-sketch"]))
            p.drawRoundedRect(QRectF(2 * f, 8 * f, 34 * f, 13 * f), 4, 4)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ours)
            p.drawRoundedRect(QRectF(9 * f, 13.5 * f, 20 * f, 2.5 * f), 1, 1)
            tip = QPainterPath(QPointF(30 * f, 17 * f))
            for x, y in ((30, 28), (33, 25), (36, 29), (37.5, 28), (34.5, 24), (38, 24)):
                tip.lineTo(QPointF(x * f, y * f))
            tip.closeSubpath()
            p.setBrush(yours)
            p.drawPath(tip)
        p.end()


DRAWINGS = {REPLACE: {False: "empty", True: "every"}, AUTO: {True: "auto", False: "press"}}


# --- the chapter ---------------------------------------------------------------------------------------------------- #
class CardChapter:
    """One page's Card look: the picture, the chips, the two pairs of tiles, kept in step with the settings."""

    def __init__(self, page):
        self.page = page
        self.chips = self.tiles = None
        self.tile_rows = {}
        self.place = None                     # the module's `FillPlace` (S9), once *when* is built with the module here
        self.look = card_picture.CardLook()
        slot = page.custom_row(PICTURE)
        slot.layout().addWidget(self.look)
        self.look.browse.connect(self._browse)
        self.cards = [card_look.sample(page.language)]
        self._show()
        page.bridge.settings_written.connect(self._written)
        page.language_set.connect(self._language)
        page.after_first_build(self.read)

    # --- the card ------------------------------------------------------------------------------------------- #
    def read(self):
        settings, language = self.page._settings(), self.page.language
        kept = card_look.kept(settings, language)
        if kept:
            self._got(kept, language)
            return
        bridge.run_in_worker(card_look.read, settings, language, then=lambda cards: self._got(cards, language),
                             failed=lambda info: applog.log("settings", f"the card not read: {info[0]!r}"))

    def _got(self, cards, language=None):
        """His cards, once read — dropped when the page moved to the other language meanwhile."""
        if cards and settings_page._alive(self.look) and language in (None, self.page.language):
            self.cards = list(cards)
            self._show()

    def _language(self, language):
        """The window's language changed: that language's chips, its sample, then its cards."""
        if not settings_page._alive(self.look):
            return
        if self.chips is not None:
            keys = catalog.card_chips(language)
            self.chips.set_options([(key, CS.OPTIONS[catalog.CARD_ADDS][key], CS.CHIPS[key][2]) for key in keys])
            self.chips.set_value(catalog.value(catalog.ROW[catalog.CARD_ADDS], self.page._settings(), language))
        self.cards = [card_look.sample(language)]
        if self.place is not None and settings_page._alive(self.place):
            self.place.set_language(language)
        self._show()
        self.read()

    def _show(self):
        settings, language = self.page._settings(), self.page.language
        fills = bool(catalog.card_chips(language)) and catalog.value_of(settings, "enable_junban") is True
        if fills:
            chips = catalog.value(catalog.ROW[catalog.CARD_ADDS], settings, language)
        else:                                  # no 順: the card as it is, every part it holds
            chips = list(CS.CHIPS)
        self.look.picture.fills = fills
        self.look.show_cards(self.cards, chips, language)

    def _browse(self, card):
        if not card or card.get("note_id") is None:
            return
        press.run(self.look.anki, f"card_look:browse:{card['note_id']}", card_look.browse, self.page._settings(),
                  card, failed=lambda info: self.page._toast(CS.IN_ANKI_FAILED.format(why=info[0]), None))

    # --- the rows' controls (`settings_page.CONTROLS`) ------------------------------------------------------ #
    def chips_control(self, row, value, settings):
        keys = catalog.card_chips(self.page.language)
        if not keys:
            return None
        self.chips = FillChips(keys, value, name=CS.ROWS[catalog.CARD_ADDS][0])
        self.chips.changed.connect(lambda v: self.look.set_chips(v))
        self._lock(settings)
        return self.chips

    def tiles_control(self, row, value, settings):
        options = [(v, CS.OPTIONS[row.id][v], CS.OPTION_LINES[row.id][v], CS.OPTION_TIPS[row.id][v])
                   for v in row.options]
        tiles = sc.ChoiceTiles(options, value, name=CS.ROWS[row.id][0])
        for v in row.options:
            tiles.slot(v).layout().addWidget(Drawing(DRAWINGS[row.id][v]), 0, Qt.AlignmentFlag.AlignLeft)
        self.tile_rows[row.id] = tiles
        self.page.takes[row.id] = lambda v, r=row: self._take(r, v)
        self._lines(settings)
        if row.id == AUTO:
            self._make_place(tiles)
        return tiles

    # --- the fill in place (S9; the module's widget) ---------------------------------------------------------- #
    def _make_place(self, tiles):
        """*Fill cards…* under *when*: the module's, placed once in the chapter's rows (just after *when*); it follows
        *when*'s row shown or hidden (`_Follow`)."""
        tiles.installEventFilter(_Follow(tiles, self._show_place))
        if self.place is not None and settings_page._alive(self.place):
            self._show_place()
            return
        try:
            from modules.junban import qt_fill_place
        except ImportError:
            return
        slab = self.page.slabs.get("card")
        if slab is None:
            return
        self.place = qt_fill_place.FillPlace(self.page, slab.main)
        slab.installEventFilter(_Follow(slab, self._show_place))    # a row hidden while its slab was: asked on show
        self.place.opened.connect(self._opened)
        self.place.lit.connect(self._lit)
        index = next(i for i, r in enumerate(catalog.ROWS) if r.id == AUTO)
        slab.place(self.place, index + 0.5, False)
        self._show_place()

    def _show_place(self):
        """The bar shows with *when* and *When I press* chosen; the list, while it is open."""
        place = self.place
        if place is None or not settings_page._alive(place):
            return
        tiles = self.tile_rows.get(AUTO)
        slab = self.page.slabs.get("card")
        shows = place.is_open or (
            tiles is not None and settings_page._alive(tiles) and slab is not None and tiles.isVisibleTo(slab)
            and catalog.value_of(self.page._settings(), AUTO) is not True)
        if place.isHidden() == shows:
            place.setVisible(shows)

    def _opened(self, on):
        self.page.hold_rows(OPTION_ROWS, on, anchor=self.look)
        self._show_place()

    def _lit(self, note):
        """The lit row's card (None: his cards again)."""
        if not settings_page._alive(self.look):
            return
        card = card_look.place(note, self.page._settings(), self.page.language) if note else None
        if card is None:
            self._show()
            return
        settings = self.page._settings()
        chips = catalog.value(catalog.ROW[catalog.CARD_ADDS], settings, self.page.language)
        self.look.picture.fills = True
        self.look.show_cards([card], chips, self.page.language)

    def _take(self, row, value):
        """*Every field* is press-only: a choice that would leave both on writes the other key with it (one write,
        one Undo). Anything else: the row's own write (False)."""
        if value is not True:
            return False
        other = AUTO if row.id == REPLACE else REPLACE
        settings = self.page._settings()
        if catalog.value_of(settings, other) is not True:
            return False
        changes = {row.id: True, other: False}
        self.page._write(settings, changes)
        self.page._saved(row, settings, changes)
        return True

    # --- kept in step ---------------------------------------------------------------------------------------- #
    def _lock(self, settings):
        if self.chips is not None:
            self.chips.set_locked(_making() if catalog.value_of(settings, REPLACE) is True else ())

    def _lines(self, settings):
        """While *Every field* is chosen, *when*'s tiles say so: *By itself* fills empty fields only, *When I press*
        shows the cards first."""
        tiles = self.tile_rows.get(AUTO)
        if tiles is None:
            return
        every = catalog.value_of(settings, REPLACE) is True
        for v, tile in zip((True, False), tiles.tiles):
            line = (CS.AUTO_EMPTY_ONLY if v else CS.PRESS_FIRST) if every else CS.OPTION_LINES[AUTO][v]
            tile.line.setText(line)
            tile.line.setVisible(bool(line))

    def _written(self, keys):
        keys = set(keys or ())
        if STALE & keys and self.place is not None and settings_page._alive(self.place):
            self.place.stale()
        if not WATCHED & keys or not settings_page._alive(self.look):
            return
        settings = self.page._settings()
        self._lock(settings)
        self._lines(settings)
        self._why(settings)
        self._show()
        self._show_place()

    def _why(self, settings):
        slab = self.page.slabs.get("card")
        if slab is not None and S.SECTION_WHY.get("card"):
            slab.why.setVisible(catalog.value_of(settings, "enable_junban") is True)


class _Follow(QObject):
    """*when*'s tiles shown or hidden (its row's rule, a search, the fold): `then()`."""

    def __init__(self, parent, then):
        super().__init__(parent)
        self.then = then

    def eventFilter(self, _obj, event):
        if event.type() in (QEvent.Type.Show, QEvent.Type.Hide):
            self.then()
        return False


def _chapter(page):
    return getattr(page, "card_chapter", None)


def _chips(row, value, settings, page):
    chapter = _chapter(page)
    return chapter.chips_control(row, value, settings) if chapter is not None else None


def _tiles(row, value, settings, page):
    chapter = _chapter(page)
    return chapter.tiles_control(row, value, settings) if chapter is not None else None


def attach(page):
    """Card look filled into `page` -> its `CardChapter`."""
    page.card_chapter = chapter = CardChapter(page)
    settings_page.CONTROLS.update({catalog.CARD_ADDS: _chips, REPLACE: _tiles, AUTO: _tiles})
    chapter._why(page._settings())
    return chapter
