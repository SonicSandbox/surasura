"""The Settings page (W3.3 P3; the RUNBOOK's P3 row and its register's resolutions; the old mock's page, mock-g16
:585–645 and `settingsHTML` / `sectionCard` / `findBox`, flat — RS-1; the foundation brief §2 *Overlays and
Settings*, §4: the page on the ground, its sections layer-0 slabs, the top hairline lit, the lower edge darker, no side
edges).

`SettingsPage(shell_or_services, language)`: on the left the switch (Settings · Tools) over the quiet list of
chapters under their acts' heads (the one in view lit; a click glides the page there on the motion clock, reduced
motion jumps); on the right one scroll area holding the search, the setup route (*Your setup*'s stones), then each
act's lead over its chapter slabs. A slab: its question head, its rows, its ⁂ fold (opened in place; its tip *More
options*, *Fewer options* when open). The page **decides nothing**: what a row shows, when it shows and what a
change writes are `settings_catalog`'s; the page paints it and hands every change to the settings service.

- **Rows** from the catalog, one widget each (`RowView`): its label in bold and its one-line help under it, its control
  on the right (`settings_controls`); a `sub` row indented, group names above their rows. A door row's buttons open
  `windows.OPENERS` (each shown only while its opener is registered and `windows.available` says so; the modules looked
  for on a worker, as `windows._Doors` does). Status, custom and action rows are laid out with an empty slot
  their own package fills (`custom_row(row_id)`: P4, P5, P8, P9, P11).
- **Saving:** a control's `changed(v)` → `catalog.change(row, settings, language, v)` → `services.settings.set(changes)`
  — only when there is something to write; nothing at build, search, fold or reveal, nothing for the same value. A
  per-language key (`catalog.PER_LANGUAGE`) is written as `set({}, update=…)` (the lead's S1 merge: onto the file's own
  value at write time); its control keeps the value it showed until that write lands. Never `save_settings` or
  `save_keys` from here.
- **Refresh:** a landed write (`bridge.settings_written(keys)`) re-reads only the rows showing those keys (signals
  blocked, repainted only when the value moved: S19) and asks every row's `when` again; a language switch asks them for
  the new language without rebuilding.
- **A choice never moves the page** (brief §2 ✅, "It shouldn't move"): Qt's focus scroll stays Tab's alone (a click
  never `ensureWidgetVisible`s), and a change that shows or hides rows keeps the changed control's place in the
  viewport: its y is taken before, the layout settled and the scroll bar corrected in the same turn, before a paint
  (`_keeping`).
- **Search** filters by `catalog.find`: group names hidden, *More options* opened where a row matches, empty slabs
  hidden, *No setting matches "q".* when none does; cleared, the folds are as they were. `/` on the page focuses it; Esc
  in it clears it first (the shell's router sends Esc on to the focused widget).
- **`reveal(target)`** (a row id or key, or a section id; `known`, `mine_line`, `soon_line`): the row's *More options*
  opened if needed, the page glided so the row stands at the top third, the row washed once (1.6 s; reduced motion a
  steady 1 s) — the only scroll the page makes by itself.
- **Built in slices** (B4): the frame (nav and search) at once, then the rows in slices of at most 4 ms a turn of the
  event loop (`QTimer.singleShot(0)`), the slab a reveal needs first, then from the top; `ready` when done; each slice's
  time in `slice_ms`. A reveal of a slab not built yet (`open_setting`: a click on a Settings link) builds that slab
  whole in the turn after it, once the tab and its frame have painted, as the nav's click does (SETTINGS-OPEN: its 35
  rows a slice or two each, the loop's layout and paint between, took ~1 s of the open's 1.5). The rows other packages
  fill (`attach_later`) are attached just before the first row of their sections is built, not at the mount.
"""
import bisect
import math
import os
import sys
import time
from collections import Counter
from contextlib import contextmanager

from PyQt6 import sip
from PyQt6.QtCore import QByteArray, QEvent, QPoint, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFontMetricsF, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (QApplication, QBoxLayout, QCheckBox, QFileDialog, QGridLayout, QHBoxLayout,
                             QLabel, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from app import scrub, settings_manager, theme
from app.qt import applog, bridge, logos, motion, style, windows
from app.qt import press as qpress
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_frame as frame
from app.qt import settings_live
from app.qt import settings_walk
from app.qt import settings_strings as S
from app.qt.tooltip import AboutMark
from app.services import settings as settings_service
from app.services import window_idle

SLICE_MS = 4.0                  # the GUI thread's step (charter §4): what a slice may take
BUILD_MS = 2.5                  # rows built and shown until then; the section's layout fills the rest
BIG = 10 ** 6                   # a number field's ceiling where the catalog names none
# What a store line reveals until P6 draws it (the RUNBOOK: until then, the switch's row / the Content section)
FALLBACK = {"mine_line": "connect_enabled", "soon_line": "library", "connect_enabled": "connect_needs_miner",
            # a chapter that shows nothing now: Card look with 順 off (its fills are 順's) -> 順's own switch
            "card": "enable_junban"}
PLACEHOLDER_KINDS = ("status", "custom", "action")
_STACKED = catalog.STACKED + catalog.PICTURES   # rows stacked always (a chapter's picture: its slot alone, S5)
TITLE_ASIDE = ("slider", "levels")     # rows whose title line holds controls too (`RowView.aside`), the rest under it
LINE_ROWS = ("known_from_anki", "connect_needs_miner", "junban_scope")   # rows whose line `catalog.help_line` writes
# S8a (the Settings revamp, BUILD-PLAN § 6): a chapter's own control for one of its value rows — row id ->
# `factory(row, value, settings, page)` -> a control with `value()`, `set_value(v)` and `changed(v)` (or None: the
# kind's own). Filled by the chapter files from their `attach`; the row keeps its kind, so its writes, *Reset this
# chapter*, `_show_value`, export and search go on as for any row of that kind
CONTROLS = {}
SETTLE_MORE = 4                 # `hold`: layout passes after the first settle while the held row still moves
SEARCH_SETTLE_MS = 200          # PERF-FIX: a typed search answered once the typing pauses this long (PROVISIONAL)
# `_settle`'s passes: one per level a size change climbs, from the deepest widget under the body (a field's edit, 8
# down) to the body the scroll area resizes. Fewer and a line re-flowed deep in a row (Your setup's, 5 down) reached
# the body a turn late: the page squeezed a row to fit, then slid once it grew (AD-1). Each empty pass costs nothing.
# (S13: a Tools row sits in its tool's panel, under the shelf's board and its holder: one level deeper. S14: and in
# its panel's picture or fold: one more.)
SETTLE_PASSES = 12

# The sections' icons: the old mock's line icons (mock-g16 `<symbol id="i-…">`, 16 × 16), drawn in a text colour.
ICONS = {
    "star": (1.4, '<path d="M8 1.8l1.9 4 4.3.5-3.2 2.9.9 4.3L8 11.4l-3.9 2.1.9-4.3L1.8 6.3l4.3-.5z"/>'),
    "words": (1.4, '<rect x="2" y="2.5" width="12" height="11" rx="2"/><path d="M5 6h6M5 8.5h6M5 11h3.5"/>'),
    "anki": (1.4, '<rect x="3.4" y="1.8" width="8.4" height="11" rx="1.4" transform="rotate(-8 7.6 7.3)"/>'
                  '<path d="M8.4 5.2l.7 1.4 1.5.2-1.1 1 .3 1.5-1.4-.7-1.3.7.2-1.5-1.1-1 1.5-.2z" fill="currentColor"'
                  ' stroke="none"/>'),
    "order": (1.5, '<path d="M4 3v10M2 11l2 2 2-2M8 4h6M8 8h4.5M8 12h3"/>'),
    "fill": (1.4, '<rect x="2.2" y="2.2" width="11.6" height="11.6" rx="2"/><path d="M5 6h6M5 9h3"/>'
                  '<path d="M10.5 9.5l1.2 1.2 2.1-2.4" stroke-width="1.6"/>'),
    "level": (1.5, '<path d="M2 12.5h12"/><rect x="3" y="8" width="2.2" height="4.5" rx=".6"/>'
                   '<rect x="6.9" y="5.5" width="2.2" height="7" rx=".6"/><rect x="10.8" y="3" width="2.2" height="9.5"'
                   ' rx=".6"/>'),
    "text": (1.4, '<path d="M3.8 1.8h5.6l2.9 2.9v9.5H3.8z"/><path d="M9.4 1.8v2.9h2.9M5.9 8h4.3M5.9 10.4h4.3"/>'),
    "content": (1.4, '<rect x="2" y="2.5" width="4.5" height="11" rx="1"/><rect x="8" y="2.5" width="6" height="5"'
                     ' rx="1"/><rect x="8" y="9" width="6" height="4.5" rx="1"/>'),
    "inbox": (1.4, '<path d="M2 9.2l1.8-6h8.4l1.8 6v3.6a1.2 1.2 0 0 1-1.2 1.2H3.2A1.2 1.2 0 0 1 2 12.8z"/>'
                   '<path d="M2 9.2h3.4l.9 1.6h3.4l.9-1.6H14"/>'),
    "link": (1.5, '<path d="M6.8 9.2a2.8 2.8 0 0 0 4 0l2.2-2.2a2.8 2.8 0 0 0-4-4l-.8.8"/>'
                  '<path d="M9.2 6.8a2.8 2.8 0 0 0-4 0L3 9a2.8 2.8 0 0 0 4 4l.8-.8"/>'),
    "reading": (1.4, '<path d="M1.8 3.2c2.2-.9 4.4-.6 6.2.8 1.8-1.4 4-1.7 6.2-.8v9.6c-2.2-.9-4.4-.6-6.2.8-1.8-1.4-4-1.7'
                     '-6.2-.8z"/><path d="M8 4v9.6"/>'),
    "sentence": (1.4, '<path d="M2 4.5h12M2 8h9M2 11.5h6"/><path d="M12.5 10.5l1.5 1.5-1.5 1.5"/>'),
    "export": (1.5, '<path d="M8 10V2.5M5 5.2l3-2.9 3 2.9"/><path d="M3 9.5v3a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1v-3"/>'),
    "app": (1.4, '<rect x="2" y="2.5" width="12" height="11" rx="2"/><path d="M2 5.5h12"/>'
                 '<circle cx="4" cy="4" r=".5" fill="currentColor"/><circle cx="5.6" cy="4" r=".5" fill="currentColor"/>'),
    "search": (1.6, '<circle cx="7" cy="7" r="4.6"/><path d="M10.5 10.5L14 14"/>'),
    # S12: *What are you practicing?*'s four tiles (r7's: the scale, and the kinds' drama · book · anime marks)
    "scale": (1.15, '<path d="M8 2.5v11M5 13.5h6M3 4.8h10M3 4.8L1.5 9a1.7 1.7 0 0 0 3 0zM13 4.8L11.5 9a1.7 1.7 0 0 0 3 0z"/>'),
    "k-drama": (1.15, '<rect x="1.8" y="3.2" width="12.4" height="8.8" rx="1.8"/><path d="M6 14.4h4"/>'
                      '<circle cx="8" cy="6.4" r="1.35"/><path d="M5.5 10.6c.5-1.25 1.35-1.9 2.5-1.9s2 .65 2.5 1.9"/>'),
    "k-book": (1.15, '<path d="M3 3.1a1.3 1.3 0 0 1 1.3-1.3h8.4v10.4H4.3A1.3 1.3 0 0 0 3 13.5z"/>'
                     '<path d="M3 13.5a1.3 1.3 0 0 0 1.3 1.3h8.4v-2.6"/>'),
    "k-anime": (1.15, '<rect x="1.8" y="3.2" width="12.4" height="8.8" rx="1.8"/><path d="M6 14.4h4"/>'
                      '<path d="M8 5.2l.75 1.55 1.7.22-1.25 1.17.32 1.68L8 9l-1.52.82.32-1.68-1.25-1.17 1.7-.22z"'
                      ' fill="currentColor" stroke="none"/>'),
    "chev": (1.8, '<path d="M6 3.5L10.5 8 6 12.5"/>'),
    "chev-open": (1.8, '<path d="M3.5 6L8 10.5 12.5 6"/>'),
}
_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" stroke="{ink}" stroke-width="{w}" '
        'stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
_PIXMAPS = {}


def _f():
    return theme.text_factor(style.current()[1])


def _px(n):
    return round(n * _f())


def icon_pixmap(name, colour, size_name, dpr=None):
    """A section icon in a theme colour (by name) at a size token, drawn once per (icon, colour, size, ratio)."""
    dpr = dpr or (QApplication.primaryScreen().devicePixelRatio() if QApplication.primaryScreen() else 1.0)
    side = theme.size(size_name, style.current()[1])
    ink = style.colours()[colour]
    key = (name, ink, side, dpr)
    if key not in _PIXMAPS:
        width, body = ICONS[name]
        svg = _SVG.format(ink=ink[:7], w=width, body=body.replace("currentColor", ink[:7]))
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        n = max(1, round(side * dpr))
        pix = QPixmap(n, n)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(p, QRectF(0, 0, n, n))
        p.end()
        pix.setDevicePixelRatio(dpr)
        _PIXMAPS[key] = pix
    return _PIXMAPS[key]


# Made once: two dicts, never one — a row may share its section's id (`level`), and one dict then gave the section's
# place the row's tuple (FIX-PKMRZK: `_above` compared an int with a tuple and the build stopped short of `ready`)
_SECTION_ORDER = {}             # section id -> its place
_ORDER = {}                     # row id -> (its section's place, under More options, its index)
_ORDER_OF = [None]              # the ROWS it was made from (made again if a test swaps ROWS, as `catalog.rows`)


def _made():
    if _ORDER_OF[0] is not catalog.ROWS:
        _SECTION_ORDER.clear()
        _SECTION_ORDER.update({section.id: i for i, section in enumerate(catalog.SECTIONS)})
        _ORDER.clear()
        _ORDER.update({r.id: (_SECTION_ORDER[r.section], bool(r.adv), i) for i, r in enumerate(catalog.ROWS)})
        _ORDER_OF[0] = catalog.ROWS


def _place(row):
    _made()
    return _ORDER[row.id]


def _above(row, widget):
    """Whether `row`, built, stands above `widget` (a row's view, else a slab) on the page: an earlier section, or in
    the same one an earlier row of its part (a section's own rows first, its *More options* under them). A row built
    inside or under a slab never moves the slab's top."""
    place = _place(row)
    other = getattr(widget, "row", None)
    if other is not None:
        return place < _place(other)
    section = getattr(widget, "section", None)
    return section is not None and place[0] < _SECTION_ORDER[section.id]


def warm_icons():
    """(The GUI thread, the window's idle after its start: SETTINGS-OPEN 2.) What the page's first open draws, one
    piece a step: QIcon's enums made (its first look-up makes all of them, 150 theme icons among them), then the
    search's icon (`icon_pixmap` keeps it; S3's list and fold draw no icon) — ~100 ms of the click's frame at the first
    open. -> the steps, each a call of a few ms."""
    def enums():
        QIcon.__dict__                          # (sip: the type's lazy attributes at once, its enums among them)

    def drawn(name, colour, size_name):
        return lambda: icon_pixmap(name, colour, size_name)
    steps = [enums]
    steps.append(drawn("search", theme.SETTINGS_TEXT["placeholder"], "settings-search-icon"))
    return steps


def _show(widget, shows):
    """`widget` shown or hidden — only when that changes. A widget made into a shown slab is hidden-but-not-yet-shown
    until the layout's queued show reaches it: it is hidden explicitly here, or that show would bring a row back whose
    `when` says no (a row built hidden after its slab first showed)."""
    explicit = widget.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)
    if widget.isHidden() == shows or not explicit:
        _unsized(widget, shows)
        widget.setVisible(shows)


def _unsized(widget, shows):
    """A widget shown for the first time under a paused layout (`SettingsPage._paused`) given no room yet: never
    sized, Qt shows it at a default 100 × 30 at its parent's top left — over the rows there, which repainted (WC F2:
    *More options*' first open painted its section's head) — until the layout places it."""
    if shows and not widget.testAttribute(Qt.WidgetAttribute.WA_Resized):
        widget.resize(0, 0)


def _shown_in(layouts):
    """What `layouts` hold and which of it shows: (`SettingsPage._paused`'s before and after)."""
    out = []
    for layout in layouts:
        items = (layout.itemAt(i) for i in range(layout.count()))
        out.append(tuple((w, w.isHidden()) for w in (it.widget() for it in items) if w is not None))
    return out


def _alive(w):
    try:
        return w is not None and not sip.isdeleted(w)
    except RuntimeError:
        return False


class _Scroll(QScrollArea):
    """The page's scroll area: Qt scrolls a focused widget into view only when focus moved by Tab
    (`focusNextPrevChild`), never for a click — a choice never moves the page."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.tab_scrolls = 0

    def focusNextPrevChild(self, forward):
        moved = super().focusNextPrevChild(forward)        # Qt's own: ensureWidgetVisible(the new focus) — Tab's only
        if moved:
            self.tab_scrolls += 1
        return moved


class _Body(QWidget):
    """The scrolled body, opaque: it paints its own ground (the stylesheet's `settingsbody` colour), so a scroll moves
    what is already on screen and paints only the strip it uncovers — Qt moves a widget that way only when it is
    opaque; before, every wheel notch and glide frame painted the whole page in view (a9.1). Its contents static: a
    new height (rows shown or hidden) paints only the part it gained, never the page in view again (WC F1, F2)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(event.rect(), style.qcolor(style.colours()["content"]))
        p.end()


class Search(QWidget):
    """The big search (the mock's `.set-top .find`): a cut with the search icon, the field and its `/` hint. Esc in it
    clears it first; empty, Esc goes on (the shell's router)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        style.styled(self, "settingsfind")
        row = QHBoxLayout(self)
        self.icon = QLabel(self)
        self.edit = QLineEdit(self)
        self.edit.setObjectName("settingssearch")
        self.edit.setPlaceholderText(S.SEARCH_PLACEHOLDER)
        self.edit.setAccessibleName(S.SEARCH_NAME)
        self.edit.setToolTip(S.SEARCH_KEY_TIP)
        self.edit.setClearButtonEnabled(False)
        self.edit.installEventFilter(self)
        self.kbd = QLabel(self)
        self.kbd.setObjectName("settingskbd")
        self.kbd.setText(S.SEARCH_KEY)
        self.kbd.setToolTip(S.SEARCH_KEY_TIP)
        row.addWidget(self.icon)
        row.addWidget(self.edit, 1)
        row.addWidget(self.kbd, 0, Qt.AlignmentFlag.AlignVCenter)     # S12 (S3 #18): r7's small inset key, not
        self.setFocusProxy(self.edit)                                  # the field's full height
        self.restyle()

    def restyle(self):
        f = _f()
        self.layout().setContentsMargins(round(12 * f), 0, round(10 * f), 0)
        self.layout().setSpacing(round(8 * f))
        size = style.current()[1]
        self.setFixedHeight(round(theme.size("settings-search-h", size)))
        self.setMaximumWidth(round(theme.size("settings-search-max", size)))
        self.icon.setPixmap(icon_pixmap("search", theme.SETTINGS_TEXT["placeholder"], "settings-search-icon"))
        self.edit.ensurePolished()         # (above the scroll it is polished as it shows: the stylesheet's colour
        #                                    would then cover the placeholder's set here)
        pal = self.edit.palette()          # the app's placeholder is the faint ink: here the proven role (S5)
        pal.setColor(QPalette.ColorRole.PlaceholderText, style.qcolor(style.colours()[theme.SETTINGS_TEXT["placeholder"]]))
        self.edit.setPalette(pal)

    def eventFilter(self, obj, event):
        if obj is self.edit and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            if self.edit.text():
                self.edit.clear()
                return True                       # used: the search cleared first
        return False


class Slab(QWidget):
    """A chapter (S3; DESIGN-LANGUAGE § 2.1): a layer-0 slab (the stylesheet's `settingsslab`, tinted every other one)
    holding ① its question as its title, the ? beside it (`why`: what you get, Kantan-S2 — no subtitles) · ② its picture
    (the chapter's first row, a slot its chapter file fills) · ③ its rows · ④ the fold: the glyph, its count and a
    chevron (`more`); opened in place, its rows in two columns on a ground a little darker (`adv`), and *↺ Reset this
    chapter* its last line (`reset`). Only while something is missing, its needs line with *Show me* under the question
    (`set_needs`). A chapter without a question (App, Tools) takes its name."""

    def __init__(self, section, tint, parent=None):
        super().__init__(parent)
        style.styled(self, "settingsslab")
        self.section = section
        self.setProperty("tint", "true" if tint else "false")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.head = QWidget(self)
        head = QHBoxLayout(self.head)
        self.name = Words(self.head)
        self.name.setObjectName("settingsquestion")
        self.name.setWordWrap(True)
        self.name.setText(S.QUESTIONS.get(section.id, section.name))
        self.name.setAccessibleName(S.QUESTIONS.get(section.id, section.name))
        self.why = HelpMark(self.head)                 # what you get, behind its ? (Kantan-S2)
        self.why.set_about(section.name, S.SECTION_WHY.get(section.id, ""))
        self.why.setVisible(bool(S.SECTION_WHY.get(section.id)))
        head.addWidget(self.name, 1000)
        head.addWidget(self.why, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        box.addWidget(self.head)
        self.about = QWidget(self)                     # S1: what it needs while that's missing (shown only then)
        about = QVBoxLayout(self.about)
        self.needs = QWidget(self.about)
        needs = QHBoxLayout(self.needs)
        needs.setContentsMargins(0, 0, 0, 0)
        self.needs_line = QLabel(self.needs)
        self.needs_line.setObjectName("settingshelp")
        self.show_me = sc.Door(S.SHOW_ME, tooltip=S.SHOW_ME_PLAIN, parent=self.needs)    # (its place: `set_needs`)
        needs.addWidget(self.needs_line)
        needs.addWidget(self.show_me)
        needs.addStretch(1)
        about.addWidget(self.needs)
        self.needs_now = None                          # (the line, the row *Show me* reveals) shown, or None
        box.addWidget(self.about)
        self.about.setVisible(False)
        self.main = QWidget(self)
        # (Mado-LT 5) its rows' container and the fold's paint nothing, as the column: resized (a row's height
        # changed: a folder list's second line gone), only what moved repaints — never the rows above in view
        self.main.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
        self.main_box = QVBoxLayout(self.main)
        self.main_box.setContentsMargins(0, 0, 0, 0)
        self.main_box.setSpacing(0)
        self.main_box.addStretch(1)                    # (rows go in before it: `place`) — and below: the slack a box laid
        #                                                out inside its old height goes to a stretch, never to a row
        #                                                (Mado-LT 5: one row's height changed moved every row above it)
        self.main_layout = catalog.MAIN_LAYOUT.get(section.id)     # S11a: "beside" / "grid" (`flow_main`), or None
        self.main_grid = None
        self.main_items = []                           # [(catalog index, widget)] of a laid-out chapter, in order
        self.main_flowed, self.main_split, self.main_flowed_width = (), None, None
        self.main_picture_least = None                 # the picture's least width at the last flow (`_picture_filled`)
        if self.main_layout:
            self.main_grid = QGridLayout()
            self.main_grid.setContentsMargins(0, 0, 0, 0)
            self.main_grid.setVerticalSpacing(0)
            self.main_box.insertLayout(0, self.main_grid)
            self.main.installEventFilter(self)         # its width moved (`eventFilter`): laid again
        box.addWidget(self.main)
        self.more_row = QWidget(self)
        more = QHBoxLayout(self.more_row)
        self.more = frame.FoldGlyph(self.more_row)
        more.addWidget(self.more)
        more.addStretch(1)
        box.addWidget(self.more_row)
        self.more_row.setVisible(False)
        self.adv = QWidget(self)
        self.adv.setObjectName("settingsfold")
        self.adv.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.adv.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)          # (as `main`, above)
        adv = QVBoxLayout(self.adv)
        adv.setSpacing(0)
        self.adv_box = QGridLayout()                   # two columns, in place (`flow`)
        self.adv_box.setContentsMargins(0, 0, 0, 0)
        self.adv_box.setVerticalSpacing(0)
        self.adv_box.setColumnStretch(0, 1)
        self.adv_box.setColumnStretch(1, 1)
        adv.addLayout(self.adv_box)
        # *↺ Reset this chapter*: the fold's last line (the changed mark ruled B, 2026-12-15) — always lit, so a row's
        # change never repaints it (S19); with nothing to put back it says so
        self.reset_line = QWidget(self.adv)
        reset = QHBoxLayout(self.reset_line)
        reset.setContentsMargins(0, 0, 0, 0)
        self.reset = sc.Door(S.RESET_SECTION, tooltip=S.RESET_SECTION_TIP, parent=self.reset_line)
        reset.addWidget(self.reset)
        reset.addStretch(1)
        adv.addWidget(self.reset_line)
        self.reset_line.setVisible(any(catalog.resets(row) for row in catalog.rows(section.id)))
        adv.addStretch(1)
        box.addWidget(self.adv)
        box.addStretch(1)
        self.adv.setVisible(False)
        self.placed = {"main": [], "adv": []}          # catalog index of each widget placed, per container
        self.adv_items = []                            # [(catalog index, widget)] in the fold, in order (`flow`)
        self.flowed = ()                               # the fold's widgets as laid in its two columns now
        self.flowed_wide = frozenset()                 # ... and those of them laid across both (`_wide`)
        self.flowed_width = None                       # ... at this rows' width (None: ask the rows again)
        # resized (a row shown or hidden in it), only what changed repaints: the part it gained and the edge its
        # rounded corners and bottom border move to (`resizeEvent`) — never its head and rows above (WC F1, F2)
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
        self.restyle()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        old, new = event.oldSize(), event.size()
        if old.isValid():
            edge = theme.RADII["r"] + 2                # the corners' radius and the borders
            if old.height() != new.height():
                self.update(0, min(old.height(), new.height()) - edge, new.width(), edge)
            if old.width() != new.width():
                self.update(min(old.width(), new.width()) - edge, 0, edge, new.height())
                if self.flowed:
                    self.flow()                        # a row that no longer fits half the fold goes across (and back)

    def eventFilter(self, obj, event):
        # S11a: `main`'s own width, not the slab's — a paused page (`SettingsPage._paused`) resizes the slab with its
        # layouts off, and `main` takes its width only as they resume
        if obj is self.main and event.type() == QEvent.Type.Resize and self.main_items \
                and event.oldSize().width() != event.size().width():
            self.flow_main()
        elif event.type() == QEvent.Type.LayoutRequest and obj is not self.main and self.main_items:
            # S12: a picture filled after its rows (its chapter's drawing put in its slot, its layout asked again):
            # when its least width moved, the split is asked again — the turn after, the drawing laid
            QTimer.singleShot(0, self._picture_filled)
        return False

    def _picture_filled(self):
        if not _alive(self):
            return
        pictures = [w for _i, w in self.main_items if not w.isHidden()        # (shown ones, as `flow_main` measures)
                    and getattr(getattr(w, "row", None), "id", None) in catalog.PICTURES]
        least = pictures[0].minimumSizeHint().width() if pictures else None
        if least != self.main_picture_least:
            self.main_flowed_width = None
            self.flow_main()

    def place(self, widget, index, adv):
        """`widget` into its container at the place of its catalog `index` (a slice may build out of order); a fold
        row waits for `flow` to give it its column, a laid-out chapter's row for `flow_main`."""
        placed = self.placed["adv" if adv else "main"]
        at = bisect.bisect(placed, index)
        placed.insert(at, index)
        if adv:
            self.adv_items.insert(at, (index, widget))
        elif self.main_grid is not None:
            self.main_items.insert(at, (index, widget))
            if getattr(getattr(widget, "row", None), "id", None) in catalog.PICTURES:
                widget.slot.installEventFilter(self)    # (its drawing may come after: `_picture_filled`)
        else:
            self.main_box.insertWidget(at, widget)

    def flow(self):
        """The fold's shown rows laid in two columns, in order: a group's name, a stacked row and a block of links
        across both; the rest two to a line. Only when what shows (or its order) moved. -> True when laid again."""
        shown = tuple(w for _i, w in self.adv_items if not w.isHidden())
        if (shown, self.main.width()) == (self.flowed, self.flowed_width):
            return False                               # (no row asked its size: a refresh that moved nothing)
        wide = self._wide(shown)
        self.flowed_width = self.main.width()
        if (shown, wide) == (self.flowed, self.flowed_wide):
            return False
        for w in self.flowed:
            if _alive(w):
                self.adv_box.removeWidget(w)
        line = col = 0
        for w in shown:
            row = getattr(w, "row", None)
            across = row is None or row.kind in ("links",) + TITLE_ASIDE or row.id in _STACKED or w in wide
            if across:
                if col:
                    line, col = line + 1, 0
                self.adv_box.addWidget(w, line, 0, 1, 2)
                line += 1
            else:
                self.adv_box.addWidget(w, line, col)
                line, col = (line + 1, 0) if col else (line, 1)
        self.flowed, self.flowed_wide = shown, wide
        return True

    def flow_main(self):
        """S11a: a `catalog.MAIN_LAYOUT` chapter's shown rows laid again, in order — "beside": its picture left, its
        rows right, centred on it (stacked, picture above, when the width can't hold the picture's least width and the
        widest row's); "grid": two to a line (one column when a row's least width is more than half), a group's name,
        a stacked row and a block of links across both, as the fold's. Only once `main` has a width of its own, and
        only when what shows or the split moved (asked again as what shows, `main`'s width or the text size moves).
        -> True when laid again."""
        if self.main_grid is None or not self.main.testAttribute(Qt.WidgetAttribute.WA_Resized):
            return False                               # (not laid out yet: its first width asks, `eventFilter`)
        shown = tuple(w for _i, w in self.main_items if not w.isHidden())
        if (shown, self.main.width()) == (self.main_flowed, self.main_flowed_width):
            return False                               # (no row asked its size: a refresh that moved nothing)
        self.main_flowed_width = self.main.width()
        pictures = [w for w in shown if getattr(getattr(w, "row", None), "id", None) in catalog.PICTURES]
        rows = [w for w in shown if w not in pictures]
        self.main_picture_least = pictures[0].minimumSizeHint().width() if pictures else None
        m, gap = self.main_box.contentsMargins(), self.main_grid.horizontalSpacing()
        room = self.main.width() - m.left() - m.right()
        least = max((w.minimumSizeHint().width() for w in rows), default=0)
        one = m.left() + m.right() + max([least] + [w.minimumSizeHint().width() for w in pictures])
        if self.main_layout == "beside":
            split = bool(pictures and rows) and pictures[0].minimumSizeHint().width() + gap + least <= room
        else:
            split = len(rows) > 1 and least <= (room - gap) / 2
        laid = (shown, split) != (self.main_flowed, self.main_split)
        if laid:
            self._lay_main(shown, pictures, rows, split)
        # its least width the one column's, whatever it shows now: split, it never holds the page wider than a
        # stacked chapter would (the window narrowed, `main` narrows and stacks it). Set last: growing `main` here
        # resizes it at once, and that resize lays it again (`eventFilter`) — after this pass, never inside it
        if self.main.minimumWidth() != one:
            self.main.setMinimumWidth(one)
        return laid

    def _lay_main(self, shown, pictures, rows, split):
        g = self.main_grid
        for w in self.main_flowed:
            if _alive(w):
                g.removeWidget(w)
        for line in range(g.rowCount()):
            g.setRowStretch(line, 0)
        beside = split and self.main_layout == "beside"
        g.setColumnStretch(0, 0 if beside else 1)
        g.setColumnStretch(1, 1 if split else 0)
        self.main_flowed, self.main_split = shown, split
        if beside:                                     # a stretch line above and below: the rows centred (r7)
            g.addWidget(pictures[0], 0, 0, len(rows) + 2, 1, Qt.AlignmentFlag.AlignVCenter)
            g.setRowStretch(0, 1)
            g.setRowStretch(len(rows) + 1, 1)
            for line, w in enumerate(rows, 1):
                g.addWidget(w, line, 1)
            return
        line = col = 0                                 # (a picture is `_STACKED`: across, above its rows)
        for w in shown:
            row = getattr(w, "row", None)
            if not split or row is None or row.kind in ("links",) + TITLE_ASIDE or row.id in _STACKED:
                if col:
                    line, col = line + 1, 0
                g.addWidget(w, line, 0, 1, 2)
                line += 1
            else:
                g.addWidget(w, line, col)
                line, col = (line + 1, 0) if col else (line, 1)

    def _wide(self, shown):
        """The fold's rows whose least width is more than half the slab's rows' width: laid across both columns, so an
        open fold never asks the page for more than its column (large text, the window's least width)."""
        m = self.adv.layout().contentsMargins()
        width = self.main.width() - m.left() - m.right()
        if width <= 0:
            return frozenset()
        half = (width - self.adv_box.horizontalSpacing()) / 2
        return frozenset(w for w in shown if w.minimumSizeHint().width() > half)

    def set_needs(self, need, where=""):
        """S1: the needs line — `need` (its words, the row *Show me* reveals) shown, None hidden; only when it moved."""
        if need == self.needs_now:
            return
        self.needs_now = need
        if need is not None:
            self.needs_line.setText(need[0])
            self.show_me.setToolTip(S.SHOW_ME_TIP.format(where=where))
            self.show_me.setAccessibleName(S.SHOW_ME_NAME.format(need=need[0], show=S.SHOW_ME))
        if self.about.isHidden() == (need is not None):
            self.about.setVisible(need is not None)

    def set_open(self, opened, count):
        self.more.set_state(opened, count)                 # repainted only when it changes (S19)

    def restyle(self):
        f = _f()
        top, side = theme.SPACING["settings-slab-pad"]
        gap = theme.SPACING["settings-chapter-gap"]
        row_x = theme.SPACING["settings-row"][1]       # a row's own side margin: the slab's padding less it
        self.head.layout().setContentsMargins(round(side * f), round(top * f), round(side * f), round(gap * f))
        self.head.layout().setSpacing(round(10 * f))
        self.about.layout().setContentsMargins(round(side * f), 0, round(side * f), round(gap * f))
        self.about.layout().setSpacing(round(8 * f))
        self.needs.layout().setSpacing(round(8 * f))
        inner = round((side - row_x) * f)
        self.main.layout().setContentsMargins(inner, 0, inner, 0)
        self.more_row.layout().setContentsMargins(round(side * f), round(8 * f), round(side * f), round(14 * f))
        self.adv.layout().setContentsMargins(inner, round(4 * f), inner, round(top * f))
        self.adv_box.setHorizontalSpacing(round((theme.SPACING["settings-fold-gap"] - 2 * row_x) * f))
        self.reset_line.layout().setContentsMargins(round(row_x * f), round(10 * f), 0, 0)
        self.more.updateGeometry()
        self.setMaximumWidth(round(theme.size("settings-column-max", style.current()[1])))
        self.flowed_width = None                       # a text size: the rows' least widths asked again at the next flow
        if self.main_grid is not None:
            self.main_grid.setHorizontalSpacing(self.adv_box.horizontalSpacing())   # (the fold's two columns apart)
            self.main_flowed_width = None              # (as the fold's: the rows' least widths asked again)


# a9.1 (Sonic: "the subtitles unless it's absolutely needed, to be hidden with a ? hover icon instead. To keep settings
# extremely clean"): a row's description — its catalog help line — stands behind a ? beside its label (`HelpMark`),
# except on these rows, where the learner must read it before pressing (PROVISIONAL; the register lists why): data
# leaving this computer, something that replaces or deletes for good, and Anki Miner's credit (Sonic's own words). A
# live line in its place — a state, a warning, a readout — always shows (`described`).
HELP_SHOWN = frozenset((
    "known_import",              # may replace your known words
    "updates",                   # asks GitHub at start (S11: the check and its install, one choice)
    "telemetry_enabled",         # what the counts never hold
    "covers_download",           # what goes to AniList and YouTube
    "remove_downloaded_covers",  # deletes for good: what stays
    "practice_ai",               # what goes to that AI's company
    "enable_koe",                # each sentence goes to Google
    "anki_miner",                # Sonic's credit to its maker
    # (S1's three what-you-get lines — Cards made for you, its needs-Anki-Miner line, hato — went behind their ?:
    # Kantan-S2, Sonic 2026-11-13, "I don't like subtitles"; *Set up Anki Miner ›* stays, the action)
))


def described(row, text):
    """Whether `text` is `row`'s own description (its catalog help, a live word in it filled in: *Anki's own setting for
    {deck}…*), not a live line standing in its place."""
    if not row.help or not text:
        return False
    if "{" not in row.help:
        return text == row.help
    import re
    pattern = "".join(".+" if part.startswith("{") else re.escape(part)
                      for part in re.split(r"(\{[^}]*\})", row.help) if part)
    return re.fullmatch(pattern, text, re.DOTALL) is not None


# Help cards (§4.1, §6.4): the rows whose ? opens their area's help card on a click (its description stays the hover)
ROW_CARDS = {"connect_enabled": "cards", "mine_line": "current", "anki_sync_auto": "known",
             "placing_rules": "arrivals", "keep_watched": "stones", "finish_cards": "finished",
             "enable_junban": "junban", "card_adds": "backfill",
             "level": "level"}


# S12: r7's glyph boxes before the three Anki moves' names (Flags): the name's own first glyph, drawn in its colour in
# a small cut square (the strings keep the glyph: search, export and the screen reader read it there)
GLYPH_BOXES = {"loop_swap_flag": ("⇄", theme.STATUS["ok"]), "loop_ignore_flag": ("✕", theme.ANKI_FLAG[1]),
               "known_from_anki": ("✓", theme.STATUS["ok"])}


class GlyphBox(QWidget):
    """A row name's glyph in a small square (`GLYPH_BOXES`): the cut's ground, the glyph in the colour of the flag its
    row's control holds (Anki's flag colours, as the flag picker draws them: the lead, S12 review #5) — `colour` only
    while no flag is picked."""

    def __init__(self, glyph, colour, parent=None):
        super().__init__(parent)
        self.glyph, self.colour = glyph, colour
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.restyle()

    def picked(self):
        """The flag (1 … 7) its row's control holds — Swap's or Ignore's pick, *I know it*'s flag — or None."""
        controls = getattr(self.parentWidget(), "controls", None) or ()
        control = controls[0] if controls else None
        try:
            n = control.flag() if hasattr(control, "flag") else control.value() if control is not None else None
        except Exception:                      # noqa: BLE001 — a control mid-build: the row's own colour
            return None
        return n if isinstance(n, int) and not isinstance(n, bool) and n in theme.ANKI_FLAG else None

    def restyle(self):
        side = _px(30)
        if self.width() != side or self.height() != side:
            self.setFixedSize(side, side)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(style.qcolor(style.colours()["cut"]))
        p.drawRoundedRect(QRectF(self.rect()), _px(7), _px(7))
        font = self.font()
        font.setPixelSize(_px(16))
        font.setBold(True)
        p.setFont(font)
        flag = self.picked()
        p.setPen(style.qcolor(theme.ANKI_FLAG[flag] if flag is not None else self.colour))
        p.drawText(QRectF(self.rect()), int(Qt.AlignmentFlag.AlignCenter), scrub.shown(self.glyph))
        p.end()


class HelpMark(AboutMark):
    """A row's ? (a9.1) — and a section's (Kantan-S2: what it gets you): its description in the bubble on hover, on
    keyboard focus (Tab) and on a click or Enter / Space (`tooltip.AboutMark`; the bubble's own rules: wrapped to its
    width). A row with a help card (`ROW_CARDS`, `card`): a click or Enter / Space opens that card instead (its hover
    says so)."""

    card = None

    def __init__(self, parent=None):
        super().__init__(S.HELP_MARK, parent)

    def set_about(self, label, text):
        if text and self.card is not None:
            from app.services import help_cards
            if help_cards.available(self.card):
                text = S.HELP_MARK_CARD.format(text=text)
        super().set_about(S.HELP_MARK_NAME.format(label=label) if label else S.HELP_MARK, text)

    def _ask(self):
        if self.card is not None and self.toolTip().endswith(S.HELP_MARK_CARD.split("{text}", 1)[1]):
            from app.qt import help_card
            help_card.open_card(self, self.card)
            return
        super()._ask()


class Words(QLabel):
    """A row's word-wrapped label or help line whose height for a width is worked out once per (width, its minimum
    width, text) — the minimum moves as a row stacks (`RowView.arrange`), and Qt answers at the larger of the two: Qt lays
    the text out again on every ask, and the page's every layout asks each of its ~270 lines at two widths or more
    (~5 ms a pass at 250 %, a9.1). Forgotten when the font, the style or the margins change."""

    FORGETS = (QEvent.Type.FontChange, QEvent.Type.StyleChange, QEvent.Type.ContentsRectChange,
               QEvent.Type.LayoutDirectionChange)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._heights = {}

    def heightForWidth(self, width):
        key = (width, self.minimumWidth(), self.text())
        height = self._heights.get(key)
        if height is None:
            if len(self._heights) >= 8:
                self._heights.clear()
            height = self._heights[key] = super().heightForWidth(width)
        return height

    def changeEvent(self, event):
        if event.type() in self.FORGETS:
            self._heights.clear()
        super().changeEvent(event)


class RowView(QWidget):
    """One setting row (the mock's `.srow`): its label (its ? beside it: `HelpMark`) and help on the left, its control
    (and doors) on the right, in `slot`; when the row is too narrow for both side by side (text size L in a narrow
    window), its words stand above its control (B4). The level stands stacked always (S7): its label and *Automatic*
    (`aside`) on top, the slider the row's full width under them, its readout (the help line) under the slider. A
    `links` block (a9.1) stands stacked too: its title, then its buttons evenly across. Washed once by a reveal
    (`wash`, 0 … 1, painted under its children)."""

    def __init__(self, row, parent=None):
        super().__init__(parent)
        self.setObjectName("settingsrow")
        self.row = row
        self.wash = 0.0
        self.controls = []                    # the value controls, in order (the level: its slider, then Automatic)
        self.doors = {}                       # opener name -> Door
        self.links = {}                       # a `links` block's page name -> its button (a9.1)
        self.stacked = None                   # the words above the control (True) or beside it (False)
        # its slot alone, no label, ? or line: a chapter's picture (S5), or tiles that are its chapter's picture when
        # the chapter's own control draws them (S12, `catalog.UNTITLED`; a page without the chapter keeps its title)
        self.bare = row.id in catalog.PICTURES or row.id in catalog.UNTITLED and row.id in CONTROLS
        self.label = Words(self)
        self.label.setObjectName("settingssublabel" if row.sub else "settingslabel")
        self.label.setWordWrap(True)
        self.help = Words(self)
        self.help.setObjectName("settingshelp")
        self.help.setWordWrap(True)
        self.mark = HelpMark(self)
        self.mark.card = ROW_CARDS.get(getattr(row, "id", None))
        self.quiet_why = None                     # YT3-ROW: a quiet row's why behind its ? (`catalog.QUIET_ASIDE`)
        self.tag = QLabel(S.ROW_TAGS.get(getattr(row, "id", None), ""), self)    # S1: its tool's name, small
        self.tag.setObjectName("settingshelp")
        self.tag.setVisible(bool(self.tag.text()))
        self.title = QHBoxLayout()                # the label, its tool's name, its ?, room after
        self.glyph = None
        if getattr(row, "id", None) in GLYPH_BOXES:   # S12: r7's glyph box before the name
            self.glyph = GlyphBox(*GLYPH_BOXES[row.id], parent=self)
            self.title.addWidget(self.glyph, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title.addWidget(self.label, 1000)    # (as wide as its words, `_fit_title`; the room after takes the rest)
        self.title.addWidget(self.tag, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title.addStretch(1)
        self._least = 0                           # the words' minimum width beside the control (`arrange`)
        self.slot = QWidget(self)
        self.slot.setObjectName("settingsslot")
        slot = QHBoxLayout(self.slot)
        slot.setContentsMargins(0, 0, 0, 0)
        self.aside = self.words = None
        if row.kind in TITLE_ASIDE and not self.bare:   # the level; a "levels" row's presets beside its title
            line = QVBoxLayout(self)
            top = QHBoxLayout()
            top.addLayout(self.title, 1)
            self.aside = QHBoxLayout()
            top.addLayout(self.aside)
            line.addLayout(top)
            self.title_line, self.aside_under = top, False     # (the aside under the title when both don't fit)
            line.addWidget(self.slot)
            line.addWidget(self.help)
            self.stacked = True
        elif self.bare:                       # a chapter's picture (S5) or its tiles (S12): its slot alone across the
            line = QVBoxLayout(self)          # row — the slab's question is its title, so no label, ? or help
            self.words = QVBoxLayout()        # (never laid out)
            line.addWidget(self.slot)
            line.addWidget(self.help)         # (a live line only, under it: *Card sentences*' quiet line, S12)
            self.stacked = True
        elif row.kind == "links" or row.id in catalog.STACKED:
            if row.kind != "links":               # the choices packed from the left at their own size, never spread
                slot.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            line = QVBoxLayout(self)
            self.words = QVBoxLayout()
            self.words.addLayout(self.title)
            self.words.addWidget(self.help)
            line.addLayout(self.words)
            line.addWidget(self.slot)
            self.stacked = True
        else:
            line = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
            self.words = QVBoxLayout()
            self.words.addLayout(self.title)
            self.words.addWidget(self.help)
            line.addLayout(self.words, 1)
            self.words.setAlignment(Qt.AlignmentFlag.AlignTop)    # the words together at the top beside a tall control
            # a list grows downward from the row's top (a folder added never moves the control the click was on)
            line.addWidget(self.slot, 0, self._slot_align(False))
        line.setSizeConstraint(QBoxLayout.SizeConstraint.SetNoConstraint)
        self.set_words(row.label, row.help)
        self.restyle()

    def _slot_align(self, stacked):
        if stacked:
            return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        return Qt.AlignmentFlag.AlignTop if self.row.kind == "list" else Qt.AlignmentFlag.AlignVCenter

    def _words_min(self):
        return round(theme.size("settings-words-min", style.current()[1]))

    def side_by_side(self):
        """The width the words and the control need beside each other (the words never squeezed below their
        minimum: S7's `known_from_anki`)."""
        m = self.layout().contentsMargins()
        # a custom slot that narrows further once stacked says what it needs beside the words (`slot_needs`)
        needs = next((w.slot_needs for w in self.slot.children() if getattr(w, "slot_needs", None)), None)
        slot = needs() if needs is not None else self._across() or self.slot.minimumSizeHint().width()
        return m.left() + m.right() + self._words_least() + self.layout().spacing() + slot

    def _words_least(self):
        """The words' least width beside the control: `settings-words-min`, or less for a short name with no line in
        sight (S12: r7's half columns put *Motion*, *Updates* on the left of their controls) — its name, tool tag and ?
        on one line."""
        least = self._words_min()
        if not self.help.isHidden() or not self.label.text():
            return least
        title = [w for w in (self.glyph, self.tag, self.mark) if w is not None and not w.isHidden()]
        one_line = (self.label.maximumWidth() + sum(w.sizeHint().width() for w in title)
                    + self.title.spacing() * len(title))
        return min(least, one_line)

    def minimumSizeHint(self):
        """As narrow as the stacked row: the page never cuts a control at its right edge, it stacks the row (B4); a
        `links` block as narrow as its widest button (its buttons stack too, `arrange`), a custom row with a door as
        narrow as the wider of the two."""
        hint = super().minimumSizeHint()
        m = self.layout().contentsMargins()
        slot = self.slot.minimumSizeHint().width()
        if self.row.kind == "links" or self._parts():
            slot = max((b.minimumSizeHint().width() for b in self._parts()), default=0)
        if self.aside is not None:              # (its title's controls, on their own line under the words: `arrange`)
            slot = max(slot, self.aside.minimumSize().width())
        words = 0 if self.bare else self._words_min() // 2    # (a picture shows no words)
        return QSize(m.left() + m.right() + max(slot, words), hint.height())

    def arrange(self, width=None):
        """Side by side when `width` (the row's own) holds both, else the words above the control; a `links` block's
        buttons side by side when they fit, else one under another."""
        if self.row.kind == "links":
            self._arrange_links(self.width() if width is None else width)
            return
        if self.aside is not None:
            self._arrange_aside(self.width() if width is None else width)
            return
        if self.row.id in _STACKED:
            return                                      # (stacked always: the words, then the control under them)
        width = self.width() if width is None else width
        if self._parts():
            self._arrange_links(width)
        stacked = width < self.side_by_side()
        if stacked == self.stacked:
            return
        self.stacked = stacked
        line = self.layout()
        line.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        line.setAlignment(self.slot, self._slot_align(stacked))
        # stacked, a cell taller than the row (its neighbour in the fold's line) gives its slack to the slot, whose
        # control sits at its top — never to the words above it: that moved the control, and the page's anchor scrolled
        # every row above in view (FRICTION-SETTINGS: *Videos kept elsewhere* beside *Tidy now*, a folder taken off)
        line.setStretchFactor(self.words, 0 if stacked else 1)
        line.setStretchFactor(self.slot, 1 if stacked else 0)
        least = 0 if stacked else self._words_least()
        self._least = least
        self.help.setMinimumWidth(least)
        self._fit_title()

    def _arrange_aside(self, width):
        """The title's controls (`aside`) beside its words when the row holds both, else on a line of their own under
        them: the page never cuts a control (B4) — *Sentences from*'s presets and tick are wider than a narrow page."""
        m = self.layout().contentsMargins()
        title = [w for w in (self.label, self.tag, self.mark) if not w.isHidden()]
        words = sum(self.label.maximumWidth() if w is self.label else w.sizeHint().width() for w in title)
        need = (m.left() + m.right() + words + self.title.spacing() * max(0, len(title) - 1)
                + self.title_line.spacing() + self.aside.sizeHint().width())
        under = width < need
        if under == self.aside_under:
            return
        self.aside_under = under
        (self.title_line if under else self.layout()).removeItem(self.aside)
        self.aside.setParent(None)
        if under:
            self.layout().insertLayout(1, self.aside)
        else:
            self.title_line.addLayout(self.aside)
        self.aside.setAlignment(Qt.AlignmentFlag.AlignLeft if under else Qt.AlignmentFlag(0))

    def _parts(self):
        """What stands one under another when the row can't hold it on one line: a `links` block's buttons; a custom
        row's own part and its door (*Library folders*: at large text the two held the whole page wider than its view)."""
        if self.row.kind == "links":
            return list(self.links.values())
        if self.row.kind == "custom" and self.doors:
            box = self.slot.layout()
            return [box.itemAt(i).widget() for i in range(box.count())]
        return []

    def _across(self):
        """The width `_parts` need on one line (0: none)."""
        parts = self._parts()
        return sum(w.minimumSizeHint().width() for w in parts) + self.slot.layout().spacing() * max(0, len(parts) - 1)

    def _arrange_links(self, width):
        m, box = self.layout().contentsMargins(), self.slot.layout()
        across = width - m.left() - m.right() >= self._across()
        direction = QBoxLayout.Direction.LeftToRight if across else QBoxLayout.Direction.TopToBottom
        if box.direction() != direction:
            box.setDirection(direction)
            if self.row.kind == "custom":                 # (its door at its own size, never stretched under the part)
                for w in self._parts():
                    box.setAlignment(w, Qt.AlignmentFlag(0) if across else Qt.AlignmentFlag.AlignLeft)

    def _fit_title(self):
        """The ? right after the label's last word (a9.1): the label never wider than its words on one line — it wraps
        as before when the row is narrower — and never held wider by the words' minimum (the help line holds that)."""
        text = self.label.text()
        self.label.ensurePolished()
        natural = 0
        if text:                                  # as QLabel lays a wrapped line out (bearings, hinting), with room
            metrics = QFontMetricsF(self.label.font())
            laid = metrics.boundingRect(QRectF(0, 0, 1e6, 1e6), int(Qt.TextFlag.TextWordWrap), text).width()
            m = self.label.contentsMargins()
            natural = math.ceil(max(laid, metrics.horizontalAdvance(text))) + m.left() + m.right() + \
                2 * self.label.margin() + 4
        if self.label.maximumWidth() != max(1, natural):
            self.label.setMaximumWidth(max(1, natural))
        least = min(self._least, natural)
        if not self.tag.isHidden():               # S1: its tool's name beside it fits in the words' width too (the
            least = max(0, least - self.tag.sizeHint().width() - self.title.spacing())   # label wraps, never under it)
        if self.label.minimumWidth() != least:
            self.label.setMinimumWidth(least)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange(event.size().width())

    def set_words(self, label, help_):
        """The label, and the line under it: a live line, or a description on a `HELP_SHOWN` row (the level's readout
        too), in sight; any other description behind the ? (its text kept in `help`, hidden: one rule, every row). A
        chapter's picture shows none of them (its question is the slab's title)."""
        if self.bare:                         # (a tile row's live line stays: why its tiles are quiet — never a
            live = self.row.id in catalog.UNTITLED and help_ and not described(self.row, help_)    # description)
            label, help_ = "", help_ if live else ""
        if self.glyph is not None and label.startswith(self.glyph.glyph):    # (its glyph in the box, not twice)
            label = label[len(self.glyph.glyph):].lstrip()
        self.label.setText(label)
        self.label.setVisible(bool(label))
        self._fit_title()
        self.help.setText(help_)
        own = described(self.row, help_)
        shown = bool(help_) and (not own or self.row.id in HELP_SHOWN or self.row.kind == "slider")
        if self.help.isHidden() == shown:
            self.help.setVisible(shown)
        # (shown, its ? stays only when it opens the row's help card: S1's *Cards made for you*)
        about = (help_ if self.mark.card else "") if shown and own else help_ if own else \
            self.row.help if "{" not in self.row.help else ""
        self.mark.set_about(label, (self.quiet_why or about) if label else "")

    def restyle(self):
        f = _f()
        pad_y, pad_x = theme.SPACING["settings-row"]
        left = theme.SPACING["settings-sub-indent"] if self.row.sub else pad_x
        self.layout().setContentsMargins(round(left * f), round(pad_y * f), round(pad_x * f), round(pad_y * f))
        self.layout().setSpacing(round((6 if self.row.kind in TITLE_ASIDE else 14) * f))
        self.slot.layout().setSpacing(round(8 * f))
        self.title.setSpacing(round((10 if self.glyph is not None else 6) * f))
        if self.glyph is not None:
            self.glyph.restyle()
        self._fit_title()                         # a new text size: the label's words measured again
        self.label.ensurePolished()
        if self.aside is not None:
            self.aside.setSpacing(round(8 * f))
        else:
            self.words.setSpacing(round((8 if self.row.kind == "links" else 1) * f))
        for c in self.controls:
            c.restyle()
        if self.row.id in logos.ROWS:         # PL: the service's cleared logo before its words, at this size
            logos.show(self)
        if self.row.kind == "links":                                    # a new size: its buttons measured again
            self._arrange_links(self.width())
        elif self.aside is not None:                                    # a new size: the title's controls too
            self._arrange_aside(self.width())
        elif self.row.kind not in TITLE_ASIDE and self.row.id not in _STACKED and self.stacked is not None:
            #                                                           a new text size: asked again (a row not
            self.stacked = None                                         # yet laid out is asked at its first resize)
            self.arrange()

    def set_wash(self, level):
        level = max(0.0, min(1.0, level))
        if level != self.wash:
            self.wash = level
            self.update()

    def paintEvent(self, event):
        if self.wash <= 0:
            return
        p = QPainter(self)
        colour = style.qcolor(style.colours()["settings-row-wash"])
        colour.setAlphaF(colour.alphaF() * self.wash)
        p.fillRect(self.rect(), colour)
        p.end()


def auto_change(row, on, slider):
    """Automatic's toggle on the level row: on, Automatic alone; off, the band the slider shows (Automatic's, while it
    was on) written with it — 2.x's D3: the list doesn't change the moment you switch it off (W3.1b B1)."""
    if on:
        return {row.keys[1]: True}
    return {row.keys[1]: False, row.keys[0]: slider.value()}


class _TwoParts(QWidget):
    """Two lines of controls side by side, or the second under the first when the width can't hold both: the page
    never cuts a control (B4). Its minimum is the wider part alone."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parts = (QHBoxLayout(), QHBoxLayout())
        box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSizeConstraint(QBoxLayout.SizeConstraint.SetNoConstraint)
        for part in self.parts:
            part.setContentsMargins(0, 0, 0, 0)
            box.addLayout(part)

    def _across(self):
        shown = [p for p in self.parts if p.sizeHint().width() > 0]
        return sum(p.sizeHint().width() for p in shown) + self.layout().spacing() * max(0, len(shown) - 1)

    def sizeHint(self):
        return QSize(self._across(), super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(max(p.minimumSize().width() for p in self.parts), super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fold(event.size().width())

    def fold(self, width):
        under = QBoxLayout.Direction.TopToBottom if width < self._across() else QBoxLayout.Direction.LeftToRight
        if self.layout().direction() != under:
            self.layout().setDirection(under)
            self.updateGeometry()


class SourceLevels(QWidget):
    """*Sentences from* (SOURCE-PREF): a line per kind of content (`catalog.source_kinds`: *What is it?*'s names, then
    Video) — its name (Video's ? says what Video is)
    and its ▲ — ▼ (`sc.Levels`) — and `head`, which the row puts beside its title: the presets (`sc.Choice`; the lit
    one worked out from the lines, *Custom* an option only while it is the lit one, so never picked) and *Spoken words
    count double* (Japanese only; greyed while every line is Normal). One value, as the catalog's: {lines key: {kind:
    level}, tick key: bool}; each change — a line, a preset, the tick — is one `changed` with the whole of it, so one
    save and the page's toast with its Undo."""
    changed = pyqtSignal(object)

    def __init__(self, value, language, name=None, parent=None):
        super().__init__(parent)
        self.language = language
        self._value = self._clean(value)
        if name:
            self.setAccessibleName(name)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.lines = {}
        for n, kind in enumerate(catalog.source_kinds()):
            words = self._name(kind)
            title = QHBoxLayout()
            label = QLabel(words, self)
            label.setObjectName("settingssublabel")
            title.addWidget(label)
            if kind == "video":
                mark = HelpMark(self)
                mark.set_about(words, S.SOURCE_VIDEO_ABOUT)
                title.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
            title.addStretch(1)
            line = sc.Levels([(level, "", S.SOURCE_LEVELS[level]) for level in catalog.SOURCE_LEVELS], "normal",
                             name=words)
            line.changed.connect(lambda level, k=kind: self._set_line(k, level))
            self.grid.addLayout(title, n, 0)
            self.grid.addWidget(line, n, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.lines[kind] = line
        self.grid.setColumnStretch(0, 1)
        self.head = _TwoParts()                         # the presets, then the tick (under them on a narrow page)
        pick, spoken = self.head.parts
        words = QLabel(S.SOURCE_PRESETS_NAME, self.head)
        words.setObjectName("settingsaffix")
        self.presets = sc.Choice(self._preset_options("all_normal"), "all_normal", name=S.SOURCE_PRESETS_NAME,
                                 parent=self.head)
        self.presets.changed.connect(self._choose)
        self.tick = QCheckBox(S.SOURCE_SPOKEN, self.head)
        self.tick.toggled.connect(self._set_tick)
        self.tick_mark = HelpMark(self.head)
        self.tick_mark.set_about(S.SOURCE_SPOKEN, S.SOURCE_SPOKEN_ABOUT)
        for part, ws in ((pick, (words, self.presets)), (spoken, (self.tick, self.tick_mark))):
            for w in ws:
                part.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
            part.addStretch(1)
        japanese = language == "ja"                     # Chinese: no spoken words yet (§ 5.4)
        self.tick.setVisible(japanese)
        self.tick_mark.setVisible(japanese)
        self.setFocusProxy(self.presets)                # (Tab reaches the presets, then each line)
        self._show()
        self.restyle()

    def _hold_room(self):
        """The presets as wide as they are with Custom showing, so Custom coming or going never moves the row (a
        choice never moves the page)."""
        metrics = QFontMetricsF(sc._font("segmented"))
        pad = self.presets._pads()[1]
        names = catalog.source_presets(self.language) + ["custom"]
        self.presets.setMinimumWidth(sum(math.ceil(metrics.horizontalAdvance(S.SOURCE_PRESETS[n]) + 2 * pad)
                                         for n in names))

    @staticmethod
    def _name(kind):
        from app.qt import strings
        return S.SOURCE_VIDEO if kind == "video" else strings.ITEM_TYPES.get(kind, kind)

    @staticmethod
    def _clean(value):
        if not isinstance(value, dict):
            raise TypeError(f"Sentences from takes {{key: value}}: {value!r}")
        return {catalog.SOURCE_LINES_KEY: catalog.source_lines(value.get(catalog.SOURCE_LINES_KEY)),
                catalog.SOURCE_SPOKEN_KEY: value.get(catalog.SOURCE_SPOKEN_KEY) is True}

    def _preset_options(self, lit):
        names = catalog.source_presets(self.language) + (["custom"] if lit == "custom" else [])
        return [(name, S.SOURCE_PRESETS[name], S.SOURCE_PRESET_TIPS[name]) for name in names]

    def value(self):
        return {catalog.SOURCE_LINES_KEY: dict(self._value[catalog.SOURCE_LINES_KEY]),
                catalog.SOURCE_SPOKEN_KEY: self._value[catalog.SOURCE_SPOKEN_KEY]}

    def set_value(self, value):
        """Show `value` — no signal."""
        self._value = self._clean(value)
        self._show()

    def _show(self):
        lines = self._value[catalog.SOURCE_LINES_KEY]
        for kind, line in self.lines.items():
            level = lines.get(kind, "normal")
            if line.value() != level:
                line.set_value(level)
        lit = catalog.source_preset(self._value, self.language)
        self.presets.set_options(self._preset_options(lit), lit)
        self.tick.blockSignals(True)
        self.tick.setChecked(self._value[catalog.SOURCE_SPOKEN_KEY])
        self.tick.blockSignals(False)
        self.tick.setEnabled(bool(lines))
        self.tick.setToolTip(S.SOURCE_SPOKEN_ABOUT if lines else S.SOURCE_SPOKEN_GREY)

    def _emit(self, value):
        value = self._clean(value)
        if value == self._value:
            return
        self._value = value
        self._show()
        self.changed.emit(self.value())

    def _set_line(self, kind, level):
        value = self.value()
        if level == "normal":
            value[catalog.SOURCE_LINES_KEY].pop(kind, None)
        else:
            value[catalog.SOURCE_LINES_KEY][kind] = level
        self._emit(value)

    def _choose(self, preset):
        if preset not in catalog.SOURCE_PRESETS:
            return                                      # (Custom is never picked: it is only ever the lit one)
        value = catalog.source_value(preset)
        if self.language != "ja":                       # the tick is Japanese's alone: a Chinese preset leaves it
            value[catalog.SOURCE_SPOKEN_KEY] = self._value[catalog.SOURCE_SPOKEN_KEY]
        self._emit(value)

    def _set_tick(self, on):
        value = self.value()
        value[catalog.SOURCE_SPOKEN_KEY] = bool(on)
        self._emit(value)

    def restyle(self):
        f = _f()
        self.grid.setHorizontalSpacing(round(8 * f))
        self.grid.setVerticalSpacing(round(2 * f))
        for box in (self.head.layout(), *self.head.parts):
            box.setSpacing(round(8 * f))
        for control in (self.presets, *self.lines.values()):
            control.restyle()
        self._hold_room()
        self.head.fold(self.head.width())               # (a new text size: one line or two, measured again)
        self.head.updateGeometry()


class SettingsPage(QWidget):
    """The Settings tab's page. `shell_or_services`: the shell (its services, bridge, doors) or the services alone (a
    test, or the page standalone: it makes its own bridge, and a door asks through `door_asked`). `found`: the optional
    modules and the reveal gate as a catalog `ctx` (a test's); None looks for them on a worker."""

    ready = pyqtSignal()                      # every row built
    door_asked = pyqtSignal(str)              # a door's opener name, when the page has no shell to open it in
    row_built = pyqtSignal(str)               # a row's widget placed (P4: its live words filled then)
    language_set = pyqtSignal(str)            # `set_language` done (P4: the live rows read again)
    waiting_seen = pyqtSignal(object)         # S12: the new cards waiting in Anki, as the footer's mark heard them
    looked = pyqtSignal()                     # row 13: the tools' gates answered or moved (the rules row follows)

    def __init__(self, shell_or_services, language=None, parent=None, found=None):
        super().__init__(parent)
        self.setObjectName("settingspage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        is_shell = hasattr(shell_or_services, "services")
        self.shell = shell_or_services if is_shell else None
        self.services = shell_or_services.services if is_shell else shell_or_services
        self.store = self.services.settings
        heard = getattr(self.shell, "bridge", None)
        self.bridge = heard if heard is not None else bridge.Bridge(settings=self.store, parent=self)
        self.language = language or self.store.get().get("target_language") or "ja"
        self._found = frozenset(found) if found is not None else None     # None: still being looked for
        self._road = None                     # the known-words road the user chose (page state, never a key)
        self._ukai_paired = False             # Ukai paired, as its row read it (UKAI-TIDY Q3: its sub-rows' `when`)
        self._card_types = False              # 66 a: Anki Miner's profile marks both card types (Card's *front*)
        self._query = ""
        self._open = set()                    # the sections whose More options the user opened
        self.side = "settings"                # the switch's side shown: "settings" (the chapters) or "tools" (S3)
        self._overlay = {}                    # per-language key -> [the whole value shown, landings when written]
        self._landings = 0
        self._last = None                     # the control the last change came from: what a later relayout keeps
        self._scroll_anim = None
        self._wash_anim = None
        self._washed = None
        self._wash_timer = None
        self._reveal_wanted = None
        self._revealed = None                 # a reveal made while the build goes on: aimed at again after each slice
        self.rows = {}                        # row id -> RowView, once built
        self.slabs = {}                       # section id -> Slab, once built
        self.held_rows = frozenset()          # row ids their chapter holds hidden for now (`hold_rows`)
        self.nav = {}                         # section id -> its nav button
        self.slots = {row.id: self._slot(row) for row in catalog.ROWS if row.kind in PLACEHOLDER_KINDS}
        self.paints = Counter()               # row id -> times a refresh repainted it (S19)
        self.slice_ms = []                    # each build slice's time on the GUI thread
        self.between_ms = []                  # the event loop's own work between two slices (layout, paint)
        self._slice_end = None
        self.built_order = []                 # the sections in the order their first row was built
        self.built = False
        self._attaches = []                   # [(attach, its sections)] not run yet (`attach_later`), in their order
        self._held = []                       # the page's reads held until its first build turn is over, else None
        self.last_toast = None                # (message, undo) of the last *Saved* / reset toast (EZ2-9)
        self._build_frame()
        order = {section.id: i for i, section in enumerate(catalog.SECTIONS)}      # built in the page's order (the
        self._queue = sorted(enumerate(catalog.ROWS), key=lambda item: order[item[1].section])   # heads': EZ-4)
        self.takes = {}                       # row id -> fn(value) -> True when it handled the change itself (P4)
        self.bridge.settings_written.connect(self._written)
        self.live = settings_live.Live(self)  # P4: the live rows (after `_written`: its repaint comes second)
        seen = getattr(self.shell, "sources_seen", None)
        if seen is not None:
            seen.connect(self._sources_seen)  # S3: the route's *Shelf* counts the folders once a listing landed
        windows._ROWS.add(self)               # told when the doors' modules have been looked for (`refresh`)
        if self._found is None:
            QTimer.singleShot(0, self._look)
        if not _WARMED:
            self.after_first_build(lambda: bridge.run_in_worker(_warm, then=_warmed, failed=_warm_failed))
        QTimer.singleShot(0, self._slice)

    # --- the frame: the switch, the quiet list, the search and the route, at once --------------------------------- #
    def _build_frame(self):
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        self.nav_panel = style.styled(QWidget(self), "settingsnav")
        self.nav_panel.setAccessibleName(S.NAV_NAME)
        nav = QVBoxLayout(self.nav_panel)
        # S3 (Tools r2): *Settings* · *Tools* above the list — Tools on its own screen (`set_side`)
        self.switch = QWidget(self.nav_panel)
        self.switch.setAccessibleName(S.SWITCH_NAME)
        self.switch.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)    # never squeezed (L, short)
        switch = QHBoxLayout(self.switch)
        switch.setContentsMargins(0, 0, 0, 0)
        self.side_tabs = {"settings": frame.SwitchTab(S.SWITCH_SETTINGS, S.SWITCH_SETTINGS_TIP, self.switch),
                          "tools": frame.SwitchTab(S.SWITCH_TOOLS, S.SWITCH_TOOLS_TIP, self.switch)}
        for side, tab in self.side_tabs.items():
            tab.setChecked(side == self.side)
            tab.clicked.connect(lambda _c=False, s=side: self._side_pressed(s))
            switch.addWidget(tab)
        switch.addStretch(1)
        nav.addWidget(self.switch)
        # the quiet list (r7): the acts' heads and the chapters' names, nothing else; the answer on hover. It scrolls
        # under the switch when the page is shorter than it (Large text, a short window): never the window's least height
        self.list_scroll = QScrollArea(self.nav_panel)
        self.list_scroll.setObjectName("settingslistscroll")
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        listed = QWidget()
        listed.setObjectName("settingslistbody")
        self.list_scroll.setWidget(listed)
        nav.addWidget(self.list_scroll, 1)
        from app.qt import settings_tools       # S13: the Tools side's own list (its tools), in the list's place there
        self.tools_list = settings_tools.ToolsList(self, self.nav_panel)
        self.tools_list.setVisible(False)
        nav.addWidget(self.tools_list, 1)
        nav = QVBoxLayout(listed)
        nav.setContentsMargins(0, 0, 0, 0)
        self.nav_heads = {}                   # act id -> its head above its chapters
        for act, chapters in catalog.ACTS:
            label = QLabel(S.HEADS[act].upper(), self.nav_panel)
            label.setObjectName("settingslisthead")
            label.setAccessibleName(S.HEADS[act])
            self.nav_heads[act] = label
            nav.addWidget(label)
            for chapter in chapters:
                name = S.SECTIONS[chapter]
                b = frame.ListLine(chapter, name, self.answer_of, self.nav_panel)
                b.setToolTip(S.CHANGE_TIP.format(section=name))
                b.setAccessibleName(name)
                b.clicked.connect(lambda _c=False, s=chapter: self.go_to(s))
                self.nav[chapter] = b
                nav.addWidget(b)
        nav.addStretch(1)
        line.addWidget(self.nav_panel)
        line.addWidget(style.separator(self, vertical=True))
        # the search above the scroll, so it is in view wherever the page is (Sonic 2026-11-18, SPEC-r2 §0.5: "the
        # search bar still there"); the scroll under it
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.right = right                    # (S4: walking pins the route here, in the search's place)
        self.top = QWidget(self)
        top = QHBoxLayout(self.top)
        self.search = Search(self.top)
        self._typed = None                    # the text the last key typed (`textEdited` comes before `textChanged`)
        self._search_wait = QTimer(self)      # typing on: the rows answer once it pauses (`_searched`)
        self._search_wait.setSingleShot(True)
        self._search_wait.setInterval(SEARCH_SETTLE_MS)
        self._search_wait.timeout.connect(self._search_settled)
        self.search.edit.textEdited.connect(self._edited)
        self.search.edit.textChanged.connect(self._searched)
        top.addWidget(self.search)
        top.addStretch(1)
        right.addWidget(self.top)
        self.scroll = _Scroll(self)
        self.scroll.setObjectName("settingsscroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        frame.RoomBar.give(self.scroll)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.body = style.styled(_Body(), "settingsbody")
        outer = QHBoxLayout(self.body)
        self.column = QWidget(self.body)
        self.column.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)     # (it paints nothing: as the body)
        outer.addWidget(self.column, 1)
        outer.addStretch(0)
        self.column_box = QVBoxLayout(self.column)
        self.column_box.setContentsMargins(0, 0, 0, 0)
        self.nothing = QLabel(self.column)
        self.nothing.setObjectName("settingshint")
        self.nothing.setVisible(False)
        self.column_box.addWidget(self.nothing)
        self.column_box.addStretch(1)
        # the setup route first (r7: *Your setup*, eight stones; S4 walks it), then each act's lead over its chapters
        self.route = frame.Route(catalog.ROUTE, self.column)
        self.route.pressed.connect(self._route_pressed)
        self._column_insert(self.route, (-1, 0))
        self.walk = settings_walk.Walk(self)  # S4: *▶ Walk it again* walks the route here, a chapter at a time
        self.route.walk.connect(self.walk.start)
        self.after_first_build(self.walk.load)     # (its progress: local data, read on a worker)
        order = {section.id: i for i, section in enumerate(catalog.SECTIONS)}
        self.leads = {}
        for act, chapters in catalog.ACTS:
            lead = frame.ActLead(act, self.column)
            lead.setVisible(False)
            self.leads[act] = lead
            self._column_insert(lead, (order[chapters[0]], 0))
        self.scroll.setWidget(self.body)
        right.addWidget(self.scroll, 1)
        line.addLayout(right, 1)
        self.scroll.verticalScrollBar().valueChanged.connect(self._light_nav)
        self.scroll.verticalScrollBar().actionTriggered.connect(self._let_go)     # a wheel, a drag, a key: the user's
        self.scroll.verticalScrollBar().valueChanged.connect(self._scrolled)    # Tab's focus scroll, anyone's setValue
        self.scroll.verticalScrollBar().rangeChanged.connect(self._ranged)      # a layout's clamp is nobody's scroll
        self._apply_sizes()
        settings, ctx = self._settings(), self._ctx()
        for chapter, b in self.nav.items():
            b.setVisible(self._section_shows(chapter, settings, ctx))
        self._show_heads()
        self._show_route()

    def _column_insert(self, widget, key):
        """`widget` into the column at its place in the page's order (`key`: (the section's order, 0 for an act's lead
        or the route, 1 for a slab)) — among the keyed widgets there; the search's *No setting matches* stays under."""
        widget.column_key = key
        at = sum(1 for i in range(self.column_box.count())
                 if (w := self.column_box.itemAt(i).widget()) is not None and getattr(w, "column_key", key) < key)
        self.column_box.insertWidget(at, widget)

    def _show_heads(self):
        """An act's head in the list shown while any of its chapters' lines is (EZ-4); only when that moved."""
        for act, chapters in catalog.ACTS:
            label = self.nav_heads[act]
            shows = any(not self.nav[c].isHidden() for c in chapters)
            if label.isHidden() == shows:
                label.setVisible(shows)

    def _show_leads(self):
        """An act's lead on the page shown while any of its chapters' slabs is; only when that moved."""
        for act, chapters in catalog.ACTS:
            shows = self.walk.chapter is None and any((slab := self.slabs.get(c)) is not None and not slab.isHidden()
                                                      for c in chapters)
            lead = self.leads[act]
            if lead.isHidden() == shows:
                _unsized(lead, shows)
                lead.setVisible(shows)

    # --- Settings · Tools (S3; Tools r2): two screens over one page ------------------------------------------------ #
    def on_side(self, section_id):
        """Whether `section_id`'s slab belongs to the side shown now (Tools' rows on Tools, the chapters on Settings)."""
        return (section_id == "tools") == (self.side == "tools")

    def _side_pressed(self, side):
        """A press on the switch: a walk on is left first (a click-away, as ✕; *Settings* too: all settings), then
        that side."""
        self.walk.leave()
        self.set_side(side)

    def set_side(self, side):
        """*Settings* or *Tools*: that side's slabs shown (a search shows its matches on both), the list and the route
        with Settings only; the page from its top. Only when the side moved."""
        for name, tab in self.side_tabs.items():
            if tab.isChecked() != (name == side):
                tab.setChecked(name == side)
        if side == self.side:
            return
        self.walk.leave()                     # (a Tools row revealed from elsewhere: the walk is left where it is)
        self.side = side
        self._let_go()
        self.list_scroll.setVisible(side == "settings")
        self.tools_list.setVisible(side == "tools")
        if side == "tools":
            self._finish_build_of("tools")
        self._refresh_visibility(anchor=None, fallback=False)
        self.scroll.verticalScrollBar().setValue(0)

    def _show_route(self):
        """The route shown on the Settings side while nothing is searched (or the search names setup: `WALK_FINDS`)
        and no walk is on, its answers read again and its stones as the route's progress says (each stone repainted
        only when its own moved); walking, the pinned route's stones. -> the chapters repainted."""
        shows = self.side == "settings" and self.walk.chapter is None and (not self._query.strip()
                                                                           or self._walk_found())
        if self.route.isHidden() == shows:
            _unsized(self.route, shows)
            self.route.setVisible(shows)
        try:
            if not shows:
                self.walk.show_route()
                return []
            answers = catalog.route_answers(self._settings(), self.language, self._figures())
            carry_on, states = self.walk.route_view()
            self.route.set_walk(carry_on)
        except Exception as e:                                    # noqa: BLE001 — an answer never stops the page
            applog.log("settings", f"the route's answers: {type(e).__name__}: {e}")
            return []
        return self.route.show_answers(answers, states)

    def _route_pressed(self, chapter):
        """A route stone: its chapter — a search standing (one for setup shows the route) cleared first, so the chapter
        it hid shows (or typed and still waiting for its answer: `_searched`)."""
        if self.search.edit.text():
            self.search.edit.clear()
        self.go_to(chapter)

    def _walk_found(self):
        """S4: a search for setup (*set up again*, *wizard*, *walk*: `S.WALK_FINDS`) shows the route and its button —
        where *Set up again* was found before."""
        q = self._query.strip().casefold()
        words = S.WALK_FINDS.split()
        return len(q) >= 3 and (any(w.startswith(q) for w in words) or (" " in q and q in S.WALK_FINDS))

    def _figures(self):
        """What the answers read beyond the settings (`catalog.answers`): the known-words count the live rows read,
        the library's folders the shell holds — nothing read here."""
        figures = {}
        live = getattr(self, "live", None)
        known = getattr(live, "facts", {}).get("known") if live is not None else None
        if known is not None:
            figures["known"] = known
        sources = getattr(self.shell, "sources", None)
        if sources is not None and getattr(self.shell, "sources_listed", False):     # () before a listing is unread
            figures["folders"] = len(tuple(sources))
        return figures

    def _sources_seen(self, _summary):
        """(The shell's `sources_seen`.) A listing landed: *Shelf*'s answer read again."""
        if _alive(self):
            self._show_route()

    def answer_of(self, chapter):
        """A chapter's answer for its list line's hover (pure; "" when its words can't be read)."""
        try:
            return catalog.answers(self._settings(), self.language, self._figures()).get(chapter, "")
        except Exception:                                         # noqa: BLE001 — a hover never stops the page
            return ""

    def _apply_sizes(self):
        f = _f()
        size = style.current()[1]
        top, right, bottom, left = theme.SPACING["settings-nav"]
        self.nav_panel.layout().setContentsMargins(round(left * f), round(top * f), round(right * f), round(bottom * f))
        self.nav_panel.layout().setSpacing(round(2 * f))
        self.list_scroll.widget().layout().setSpacing(round(2 * f))
        self.switch.layout().setSpacing(round(19 * f))
        self.switch.layout().setContentsMargins(round(9 * f), 0, 0, round(10.5 * f))     # r7: the list's text edge
        self.nav_panel.setFixedWidth(round(theme.size("settings-list-w", size)))
        top, side, bottom = theme.SPACING["settings-main"]
        gap = round(theme.SPACING["settings-slab-gap"] * f)
        # the page's top margin above the pinned search; the scrolled body starts a slab's gap under it
        self.top.layout().setContentsMargins(round(side * f), round(top * f), round(side * f), gap)
        self.body.layout().setContentsMargins(round(side * f), 0, round(side * f), round(bottom * f))
        self.column.setMaximumWidth(round(theme.size("settings-column-max", size)))
        self.column_box.setSpacing(gap)
        self.search.restyle()
        self.route.restyle()
        self.walk.restyle()
        for part in [*getattr(self, "leads", {}).values(), *self.side_tabs.values()]:   # their height: a live text
            part.updateGeometry()                                                       # size sends no FontChange

    def restyle(self):
        """A text size applied live (the shell's `set_look`; Qt sends no event the painted parts could catch): every
        size the page set read again and every control's `restyle()` — the control last changed keeps its place."""
        with self._keeping(self._last):
            self._apply_sizes()
            for slab in self.slabs.values():
                slab.restyle()
            for view in self.rows.values():
                view.restyle()
            for slab in self.slabs.values():
                slab.flow_main()                    # S11a: split or stacked at the new size's least widths

    # --- the settings as the page shows them ---------------------------------------------------------------------- #
    def _settings(self):
        """The service's settings, with each per-language value whose write is still on its way as the page shows it."""
        settings = self.store.get()
        if not self._overlay:
            return settings
        settings = settings_service.thaw(settings)
        for key, (whole, _seen) in self._overlay.items():
            settings_service.put(settings, key, whole)
        return settings

    def _ctx(self):
        ctx = set(self._found or ())
        if self._found is not None:
            ctx.add("looked")                 # row 13: a "needs <tool>" line waits for the look, never shown before it
        if self._road:
            ctx.add(self._road)
        if self._ukai_paired:
            ctx.add("ukai_paired")
        if self._card_types:
            ctx.add("card_types")
        return frozenset(ctx)

    def set_ukai_paired(self, on):
        """Ukai paired or not, as its row reads it (`settings_live._ukai`): its four sub-rows show only while it is
        (UKAI-TIDY Q3) — shown or hidden when it moved."""
        if self._ukai_paired != bool(on):
            self._ukai_paired = bool(on)
            self._refresh_visibility()

    def set_card_types(self, on):
        """66 a: whether the profile Connect mines with marks both card types, as Card's read found (`settings_ch_cards`):
        *front*, under the card, shows only while it does, and the card with it while 順 is off (CARD-BUILD:
        `catalog._card_or_front`) — shown or hidden when it moved."""
        if self._card_types != bool(on):
            self._card_types = bool(on)
            self._refresh_visibility()

    def set_found(self, token, on):
        """Row 13: a tool's gate seen again since the look (Anki Miner's card checked: `miner_found`) — the rows shown
        again when it moved. Before the look answers, nothing: the look finds it itself."""
        if self._found is None or (token in self._found) == bool(on):
            return
        self._found = self._found | {token} if on else self._found - {token}
        self._refresh_visibility()
        self.looked.emit()

    def _look(self):
        """The optional modules and the Speech reveal gate, looked for on a worker (a file look); the doors' modules
        with them (`windows._FOUND`) — after the first build turn (`after_first_build`)."""
        self.after_first_build(self._look_now)

    def _look_now(self):
        wanted = sorted({op.module for op in windows.OPENERS if op.module} - set(windows._FOUND) - windows._LOOKING)
        windows._LOOKING.update(wanted)
        bridge.run_in_worker(_look_for, wanted, self._settings(), then=self._looked,
                             failed=lambda info: self._look_failed(wanted, info))

    def _look_failed(self, wanted, info):
        """The page's look failed (its tools, its lists): the doors' modules looked for again by the window's own look,
        alone (YT-DOOR: kept as looking, + Add's YouTube entry stayed out for the session)."""
        applog.log("settings", f"looking for the modules: {info[1]}")
        windows._LOOKING.difference_update(wanted)
        windows.look()

    def _looked(self, answer):
        if not _alive(self):
            return
        found, doors = answer
        if doors:
            windows._found(doors)               # tells every door row, this page's `refresh` among them
        self._found = frozenset(found)
        self._refresh_visibility()
        self.looked.emit()

    # --- building, in slices -------------------------------------------------------------------------------------- #
    def _slot(self, row):
        slot = QWidget()
        slot.setObjectName(f"slot-{row.id}")
        box = QHBoxLayout(slot)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(round(8 * _f()))
        return slot

    def custom_row(self, row_id):
        """The empty slot a status, summary, custom or action row lays out on its right (P4 / P5 / P8 / P9 / P11 fill
        it: add widgets to its layout). Made with the page, placed when the row is built. KeyError for another row."""
        return self.slots[row_id]

    def hold_rows(self, row_ids, on, anchor=None):
        """`row_ids` hidden by their chapter for now — something of its own stands in their place (Card look's fill
        list, S9) — or (`on` False) shown again as their rules say. `anchor` keeps its place in the viewport."""
        held = self.held_rows | frozenset(row_ids) if on else self.held_rows - frozenset(row_ids)
        if held != self.held_rows:
            self.held_rows = held
            self._refresh_visibility(anchor=anchor)

    def row(self, row_id):
        """The row's widget (`RowView`: its `label`, `help`, `slot`, `controls`, `doors`), or None until built."""
        return self.rows.get(row_id)

    def after_first_build(self, read):
        """`read()` — a call that hands work to a worker (the page's first reads, a row's look) — made in the turn
        after the page's first build turn (the section a Settings link opened, built whole; else the first slice), or
        at once after it (SETTINGS-OPEN 2: at the page's making, its reads, `_warm` and the modules' looks ran on
        workers beside that turn and took Python's lock from it). In the order given; one that fails is logged."""
        if self._held is None:
            read()
        else:
            self._held.append(read)

    def _first_build_over(self):
        """The first build turn is over: the held reads go in the next turn (the turn's paint first)."""
        held, self._held = self._held, None
        if held:
            QTimer.singleShot(0, lambda: self._run_held(held))

    def _run_held(self, held):
        if not _alive(self):
            return
        for read in held:
            try:
                read()
            except Exception as e:                  # one read never keeps the others from going
                applog.log("settings", f"a first read not started: {e!r}")

    def attach_later(self, attach, rows):
        """`attach(page)` — a package filling the slots of `rows` (`custom_row`) — run just before the first row of
        those rows' sections is built, or at once when one is built already (SETTINGS-OPEN: at the mount the six took
        150–340 ms of the click's stretch, beside the page's first reads; later each of the others took 1–4 ms). A
        reveal or `shows` that reads a fallback row's slot runs its section's first. One that fails is logged; the
        rest go on."""
        sections = frozenset(catalog.ROW[row_id].section for row_id in rows)
        self._attaches.append((attach, sections))
        if self.built or any(view.row.section in sections for view in self.rows.values()):
            self._attach_for(sections)

    def _attach_for(self, sections=None):
        """The waiting attaches for any of `sections` (None: every one), in the order they were given."""
        if not self._attaches:
            return
        due = [item for item in self._attaches if sections is None or item[1] & sections]
        self._attaches = [item for item in self._attaches if item not in due]
        for attach, _sections in due:
            try:
                attach(self)
            except Exception as e:                  # one package's rows never keep the page from opening
                applog.log("shell", f"settings rows not attached ({attach.__module__}): {e!r}")

    def _slice(self):
        if not _alive(self):
            return
        window_idle.slice_ran()               # no rest between slices: the lock as at rest past LONG_S (OPEN-GAP)
        t0 = time.perf_counter()
        if self._slice_end is not None:
            self.between_ms.append((t0 - self._slice_end) * 1000)   # the loop's own turn between: layout, paint
        anchor = self._anchor_for_build()
        above = []                            # a row built above `anchor` (only then can it have moved)
        nothing = self.nothing.isHidden()
        with self._keeping(anchor, fallback=False, moved=lambda: bool(above) or self.nothing.isHidden() != nothing):
            settings, ctx = self._settings(), self._ctx()
            matches = self._matches(settings, ctx)
            touched = []                      # the sections this slice built rows in, in order
            openers = {op.name: op for op in windows.OPENERS}
            while self._queue and (time.perf_counter() - t0) * 1000 < BUILD_MS:
                if not _WARMED and _WARM_ROWS(self._queue[0][1]):
                    break                     # its module is still being imported on the worker: never raced here
                index, row = self._queue.pop(0)
                if self._build_guarded(index, row, settings):
                    if anchor is not None and not above and _above(row, anchor):
                        above.append(row.id)
                    if row.section not in touched:
                        touched.append(row.section)
            for section_id in touched:        # shown in the slice that built them: each section once, not per row
                self._show_section(section_id, settings, ctx, matches, openers, tint=False)
            if touched:
                self._tint()
            self._show_nothing(matches)
        if above or self._off_aim() or not self._queue:
            self._aim()                       # (rows only below a reveal already at its third: it stands there; the
                                              # last slice aims once, its own rows laid out first)
        self._slice_end = time.perf_counter()
        self.slice_ms.append((self._slice_end - t0) * 1000)
        if self._reveal_wanted is not None and self._section_built(catalog.locate(self._reveal_wanted)[0]):
            target, self._reveal_wanted = self._reveal_wanted, None
            self.reveal(target)
        if self._held is not None and self._reveal_wanted is None:
            self._first_build_over()          # (a section still wanted: `_build_wanted` ends the first turn)
        if self._queue:
            QTimer.singleShot(0 if _WARMED or not _WARM_ROWS(self._queue[0][1]) else WARM_WAIT_MS, self._slice)
            return
        self._attach_for()                    # (a package whose sections built no row: attached all the same)
        self.built = True
        self._revealed = None
        self._tab_order()                     # Tab follows the page, not the build (a reveal first; S3: each slab's fold
                                              # handle and Reset are made with it, before its rows)
        self._light_nav()
        self.ready.emit()

    def _tab_order(self):
        chain = [self.search.edit]
        for section in catalog.SECTIONS:
            slab = self.slabs.get(section.id)
            if slab is None:
                continue
            if hasattr(slab, "tab_chain"):                        # S13: Tools' tiles, then each row's panels
                chain += slab.tab_chain(self.rows)
                continue
            handle = [slab.more]                                  # S3: the fold's handle above its rows, as drawn
            for row in catalog.rows(section.id):
                if row.adv and handle:
                    chain.append(handle.pop())
                view = self.rows.get(row.id)
                if view is not None:
                    chain += [w for w in view.findChildren(QWidget)
                              if w.focusPolicy() & Qt.FocusPolicy.TabFocus and w.parentWidget() is not None]
            chain += handle + [slab.reset]                        # *↺ Reset this chapter*: the fold's last line
        for a, b in zip(chain, chain[1:]):
            QWidget.setTabOrder(a, b)
        self.walk.order_tabs()                                    # S4: walking, Back and Next after the chapter

    def _section_built(self, section_id):
        return not any(row.section == section_id for _i, row in self._queue)

    def _prioritise(self, section_id):
        """`section_id`'s rows first in what is left to build (a reveal's slab before the rest)."""
        first = [item for item in self._queue if item[1].section == section_id]
        self._queue = first + [item for item in self._queue if item[1].section != section_id]

    def _aim(self):
        """A reveal made while the build goes on: its row put at the top third again once the slabs above it are built
        (the page could not scroll that far before). Held until the build ends or the user scrolls or acts."""
        widget = self._revealed
        if widget is None or not _alive(widget) or not widget.isVisible():
            return
        if self._scroll_anim is not None and self._scroll_anim.alive:
            return                                         # the glide asks the row's place each frame itself
        self._settle()
        bar = self.scroll.verticalScrollBar()
        end = max(0, min(bar.maximum(), round(self._y_in_body(widget) - self.scroll.viewport().height() / 3)))
        if bar.value() != end:
            self._scroll_to(end)

    def _off_aim(self):
        """Whether a reveal made while the build goes on is not yet where `_aim` puts it, read from the page as the loop
        last laid it out (no settle): a reveal clamped by a short page is aimed again once the rows below it are laid
        out (the next slice reads the grown range; the build's last slice aims in any case)."""
        widget = self._revealed
        if widget is None or not _alive(widget) or not widget.isVisible():
            return False
        bar = self.scroll.verticalScrollBar()
        end = max(0, min(bar.maximum(), round(self._y_in_body(widget) - self.scroll.viewport().height() / 3)))
        return bar.value() != end

    def _scroll_to(self, value):
        """The page's own scroll (a glide, a reveal's aim, the never-moves correction): never lets a reveal go."""
        self._own_scroll = True
        try:
            self.scroll.verticalScrollBar().setValue(value)
        finally:
            self._own_scroll = False

    def _scrolled(self, *_args):
        """A scroll the page didn't make itself (Tab focus's `ensureWidgetVisible`, anyone's `setValue`) lets a held
        reveal go, as the user's scroll does (the time lens's H7) — never the clamp a shorter page makes."""
        clamp, self._clamp = getattr(self, "_clamp", None), None
        if getattr(self, "_own_scroll", False) or (clamp is not None and _args and _args[0] == clamp):
            return
        self._let_go()

    def _ranged(self, low, high):
        """The scroll range moved (a relayout): the value Qt clamps into it in the same call (`setRange` emits
        `rangeChanged`, then the clamped `valueChanged`) is no one's scroll. Known by its value, never by a timer: a
        timer still pending let a real scroll after the relayout pass for the clamp (GitHub's #97 run 1)."""
        value = self.scroll.verticalScrollBar().value()      # still the value before the clamp
        self._clamp = min(max(value, low), high) if value < low or value > high else None

    def _let_go(self, *_args):
        """The user scrolled, went to a section or changed a setting: a reveal stops aiming at its row, and its wash
        ends (a washed row is what the build's slices keep in place: it would pull the page back to it)."""
        self._revealed = None
        if getattr(self, "_washed", None) is not None:
            self._end_wash()

    def _anchor_for_build(self):
        """What a slice keeps in place: a revealed row (its wash may be over: held until the build ends), else the
        first row in view (slabs built above it later)."""
        for widget in (self._revealed, self._washed):
            if self._in_view(widget):
                return widget
        if self.scroll.verticalScrollBar().value() > 0:
            return self._top_widget()
        return None

    def _slab(self, section_id):
        slab = self.slabs.get(section_id)
        if slab is None:
            order = [s.id for s in catalog.SECTIONS]
            index = order.index(section_id)
            if section_id == "tools":                  # S13: the shelf, each tool's rows in its panel
                from app.qt import settings_tools
                slab = settings_tools.ToolsSlab(catalog.SECTIONS[index], False, self.column, self)
            else:
                slab = Slab(catalog.SECTIONS[index], tint=False, parent=self.column)
            slab.more.clicked.connect(lambda _c=False, s=section_id: self.fold(s))
            slab.show_me.clicked.connect(lambda _c=False, s=slab: s.needs_now and self.reveal(s.needs_now[1]))
            slab.reset.clicked.connect(lambda _c=False, s=section_id: self.reset_section(s))
            self._column_insert(slab, (index, 1))                  # among the slabs and leads, in order
            self.slabs[section_id] = slab
            self.built_order.append(section_id)
            slab.setVisible(False)
            slab.ensurePolished()
        return slab

    def _build_guarded(self, index, row, settings):
        """`_build_row`, never ending the build: a row that can't be built is logged and left out, the rest go on and
        `ready` still fires (B2). -> True when it was built."""
        if self._attaches:
            self._attach_for(frozenset((row.section,)))      # its section's packages first: their slots filled
        try:
            self._build_row(index, row, settings)
            return True
        except Exception as e:                                    # noqa: BLE001 — one row never stops the page
            applog.log("settings", f"{row.id}: not built: {type(e).__name__}: {e}")
            return False

    def _build_row(self, index, row, settings):
        slab = self._slab(row.section)
        view = RowView(row, slab.adv if row.adv else slab.main)
        if "{" in row.label or "{" in row.help:                # a live word (the version, the deck): its owner's
            view.set_words(_live(row.label), _live(row.help))
        elif row.id in LINE_ROWS:                  # a line of its own: the states picked (a7, DIAGNOSIS 3); a need
            view.set_words(row.label, catalog.help_line(row, settings, self.language))   # (S2); Junban's deck
        if row.kind in PLACEHOLDER_KINDS:
            view.slot.layout().addWidget(self.slots[row.id])
        else:
            self._make_controls(view, row, settings)
        for name in row.door:
            label, tip = S.ROW_DOORS.get(row.id, {}).get(name) or S.DOORS[name]
            door = sc.Door(label, tooltip=tip, name=label, parent=view.slot)
            door.clicked.connect(lambda _c=False, n=name: self.open_door(n))
            view.slot.layout().addWidget(door)      # (a9.1's switch with its own door went with the YouTube preview)
            view.doors[name] = door
        self._show_doors(view, settings)
        if row.group:
            group = QLabel(slab)
            group.setObjectName("settingsgroup")
            group.setText(S.GROUPS[row.group].upper())
            group.setAccessibleName(S.GROUPS[row.group])
            slab.place(group, index - 0.5, row.adv)
            view.group = group
        else:
            view.group = None
        slab.place(view, index, row.adv)
        self.rows[row.id] = view
        if row.id in catalog.QUIET:
            self._quiet(view, settings, self._ctx())
        view.ensurePolished()                 # the style's work done in this slice, not when its slab first shows
        self.row_built.emit(row.id)

    def _make_controls(self, view, row, settings):
        kind, tip, name = row.kind, row.tip or None, row.label or None
        if kind == "door" or (kind not in ("link", "links") and not row.keys and row.id != "known_road"):
            return
        if kind == "link":
            link = qpress.room(sc.Door(S.LINK_OPEN, tooltip=tip, name=name, parent=view.slot))
            link.clicked.connect(lambda _c=False, b=link, u=S.LINK_URLS[row.id]: qpress.open(self.shell, u, control=b))
            view.slot.layout().addWidget(link)
            return
        if kind == "links":                      # a9.1: a button per page, evenly across the block, each one width
            for page in row.options:
                label, page_tip, url = S.LINKS[page]
                link = qpress.room(sc.Door(label, tooltip=page_tip, name=label, parent=view.slot))
                link.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                link.clicked.connect(lambda _c=False, b=link, u=url: qpress.open(self.shell, u, control=b))
                view.slot.layout().addWidget(link, 1)
                view.links[page] = link
            return
        value = None
        try:
            value = self._shown(row, settings)
            control = self._control(row, value, settings, tip, name)
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            # a hand-edited value no control can take (an unknown band, a list for a number): the row shows the
            # default until the user picks — nothing written by showing it; the rest of the page builds (B2)
            applog.log("settings", f"{row.id}: shown at its default, the file's value can't be shown: {e}")
            held = value
            value = self._shown(row, catalog.defaults())
            if kind == "slider" and isinstance(held, dict):
                value = {**value, row.keys[1]: bool(held.get(row.keys[1]))}     # Automatic as the file holds it
            control = self._control(row, value, catalog.defaults(), tip, name)
        if control is None:
            return
        control.changed.connect(lambda v, r=row, c=control: self._changed(r, v, c))
        if view.glyph is not None:               # (its box takes the picked flag's colour: S12)
            control.changed.connect(lambda _v, g=view.glyph: g.update())
        view.controls.append(control)
        view.slot.layout().addWidget(control)
        if kind == "levels":                     # *Sentences from*: the presets and the tick beside its title
            if view.aside is not None:       # (none on a bare row: S12's *Sentences from*)
                view.aside.addWidget(control.head)
        if row.id in catalog.PROGRAM_ROWS:       # *Videos open in* / *Books open in*: the program's picker
            self._program_controls(view, row, control, settings)
        if kind == "slider":                     # *Automatic* beside the slider: the row's other key
            words = QLabel(view.slot)
            words.setObjectName("settingsaffix")
            words.setText(S.LEVEL_AUTOMATIC)
            auto_tip = S.LEVEL_AUTOMATIC_TIP.format(
                n=catalog.value_of(settings, "logic.selection.auto_max_words"))
            auto = sc.Toggle(value[row.keys[1]], tooltip=auto_tip, name=S.LEVEL_AUTOMATIC)
            auto.changed.connect(lambda v, r=row, c=auto, s=control: self._changed(r, auto_change(r, v, s), c))
            view.controls.append(auto)
            place = view.aside if view.aside is not None else view.slot.layout()
            place.addWidget(words)
            place.addWidget(auto)
        if view.aside is not None:              # its title's controls in: beside or under, at the row's width now
            view.arrange()

    def _control(self, row, value, settings, tip, name):
        """`row`'s value control showing `value` (raises ValueError / TypeError for a value it can't take): its
        chapter's own (`CONTROLS`), else its kind's."""
        own = CONTROLS.get(row.id)
        if own is not None:
            control = own(row, value, settings, self)
            if control is not None:
                return control
        kind = row.kind
        if kind == "toggle":
            control = sc.Toggle(value, tooltip=tip, name=name)
        elif kind in ("choice", "cards", "select"):
            opts = list(catalog.options(row, settings, self.language))
            if value not in [v for v, _l, _line in opts]:      # a value no option names (hand-edited), or a move's
                opts.append((value, S.OPTIONS.get(row.id, {}).get(value, str(value)), ""))   # flag another took: kept
            tips = catalog.option_tips(row, settings)
            if kind == "cards":
                control = sc.Cards([(v, label, line) for v, label, line in opts], value, tooltip=tip, name=name)
            else:
                cls = sc.Choice if kind == "choice" else sc.Select
                control = cls([(v, label, tips.get(v)) for v, label, _line in opts], value, tooltip=tip, name=name)
        elif kind == "tablets":
            tips = S.OPTION_TIPS.get(row.id, {})
            opts = [(v, label, tips.get(v)) for v, label, _line in catalog.options(row, settings, self.language)]
            control = sc.Tablets(opts, multi=True, value=value, tooltip=tip, name=name)
        elif kind == "list":
            control = sc.Tablets(None, value=value, add_label=S.FOLDER_ADD, tooltip=tip, name=name)
            control.on_add = lambda c=control: self._add_folder(c)
        elif kind == "slider":
            bands = [(band, label) for band, label, _line in catalog.options(row, settings, self.language)]
            control = sc.LevelSlider(bands, value[row.keys[0]], tooltip=tip, name=name)    # its own hint: names apart
        elif kind == "number":
            low, high = row.bounds or (None, None)
            control = sc.NumberField(0 if low is None else low, BIG if high is None else high, value or 0,
                                     tooltip=tip, name=name)
        elif kind == "range":
            low, high = row.bounds or (None, None)
            control = sc.Range(0 if low is None else low, BIG if high is None else high, tuple(value), tooltip=tip,
                               name=name)
        elif kind == "text":
            control = sc.TextField(value, tooltip=tip, name=name)
        elif kind == "levels":
            control = SourceLevels(value, self.language, name=name)
        else:
            return None
        return control

    def _shown(self, row, settings):
        """What `row`'s controls show: the catalog's value, the road with the page's choice, several switches as the
        keys on."""
        if row.id == "known_road":
            return catalog.known_road(settings, self.language, self._ctx())
        if row.id == "strategy":                   # WL-4: a list chosen whose file is gone reads the level (`chosen`)
            return catalog.chosen(settings, self.language, self._ctx())
        return catalog.control_value(row, settings, self.language)

    def _quiet(self, view, settings, ctx):
        """WL-4 (WHITELIST § 3.3): a row the choice silences — its controls greyed, its line *Off while … picks your
        words* (the level's readout is `settings_live`'s) — or lit again as it was; only what changed is touched. Its
        value is kept and never written. YT3-ROW: a `catalog.QUIET_ASIDE` mode's line stands behind the row's ?
        instead (*Needs Anki Miner's speech model*), its description back there once lit."""
        row = view.row
        mode = catalog.quiet(row, settings, self.language, ctx)
        lit = mode is None
        for control in view.controls:
            if control.isEnabled() != lit:
                control.setEnabled(lit)
        if row.kind != "slider":
            line = catalog.help_line(row, settings, self.language, ctx)
            why = S.QUIET[mode] if mode in catalog.QUIET_ASIDE else None    # YT3-ROW: its why behind the ? only,
            if view.help.text() != line or view.quiet_why != why:              # its name greyed with its switch (as
                view.quiet_why = why                                           # Tools' tile name: not here yet)
                view.label.setEnabled(why is None)
                view.set_words(row.label, line)

    def _show_value(self, view, settings):
        """Put the settings' value in `view`'s controls (no signal) -> True when one moved."""
        row = view.row
        if not view.controls:
            if row.id == "anki_decks":
                self._show_decks(view, settings)
            return False
        value = self._shown(row, settings)
        if row.id in LINE_ROWS and row.id != "connect_needs_miner":    # its line names the states picked (a7,
            view.set_words(row.label, catalog.help_line(row, settings, self.language))   # DIAGNOSIS 3), Junban's deck
        values = [value[row.keys[0]], value[row.keys[1]]] if row.kind == "slider" else [value]
        moved = False
        if row.id in catalog.MOVE_ROWS and row.kind == "select":     # Mado-LT: another move took or freed a flag
            opts = list(catalog.options(row, settings, self.language))
            if value not in [v for v, _l, _line in opts]:
                opts.append((value, S.OPTIONS.get(row.id, {}).get(value, str(value)), ""))   # held: shown, kept
            tips = catalog.option_tips(row, settings)
            moved = view.controls[0].set_options([(v, label, tips.get(v)) for v, label, _line in opts])
        elif row.id in catalog.MOVE_ROWS and row.kind == "tablets":  # Known's states: as built (a flag held drops)
            tips = S.OPTION_TIPS.get(row.id, {})
            moved = view.controls[0].set_options(
                [(v, label, tips.get(v)) for v, label, _line in catalog.options(row, settings, self.language)])
        if row.id in catalog.PROGRAM_ROWS:                 # the program's name on its choice, *Change…* once kept
            label, tip = catalog.program_label(row, settings)
            moved = view.controls[0].set_label("program", label, tip)
            view.change.setVisible(bool(catalog.program(row, settings)))
        for control, v in zip(view.controls, values):
            if control.value() == v:
                continue
            control.blockSignals(True)
            try:
                control.set_value(v)
                moved = True
            except (ValueError, TypeError) as e:           # a value no option names: what it showed stays
                applog.log("settings", f"{row.id}: {e}")
            finally:
                control.blockSignals(False)
        if moved and view.glyph is not None:
            view.glyph.update()
        return moved

    def _show_decks(self, view, settings):
        decks = " · ".join(catalog.value(view.row, settings, self.language) or [])
        label = getattr(view, "decks", None)
        if label is None:
            label = view.decks = QLabel(view.slot)
            label.setObjectName("settingsvalue")
            view.slot.layout().insertWidget(0, label)
        label.setText(decks)
        label.setVisible(bool(decks))

    # --- doors ---------------------------------------------------------------------------------------------------- #
    def _show_doors(self, view, settings, openers=None):
        if openers is None:
            openers = {op.name: op for op in windows.OPENERS}
        if view.row.id == "anki_decks":
            self._show_decks(view, settings)
        for name, door in view.doors.items():
            op = openers.get(name)
            shows = op is not None and windows.available(op, settings, self.language)
            if door.isHidden() == shows:
                door.setVisible(shows)

    def refresh(self):
        """The doors asked again (`windows._found`: the modules were looked for; a write that can move a door), the
        rows with them in the same pass: a door row shows once one of its doors is there (S1)."""
        if not _alive(self):
            return
        self._refresh_visibility(anchor=self._last, doors=True)

    def open_door(self, name):
        """A door's click: its window, through the shell (`windows.launch`: a failure said in the bar), or `door_asked`."""
        op = next((op for op in windows.OPENERS if op.name == name), None)
        if self.shell is not None and op is not None:
            windows.launch(self.shell, op)
        else:
            self.door_asked.emit(name)

    # --- *Videos open in* / *Books open in*: the program chosen (Sonic 2026-11-05) --------------------------------- #
    def _program_controls(self, view, row, control, settings):
        """A program row's *Change…* beside its choice (shown once a program is kept), and its "program" choice taken
        here while none is kept: the picker first (`takes`)."""
        change = sc.Door(S.PROGRAM_CHANGE, tooltip=S.PROGRAM_CHANGE_TIP, name=S.PROGRAM_CHANGE, parent=view.slot)
        change.clicked.connect(lambda _c=False, r=row: self._pick_program(r))
        view.slot.layout().addWidget(change)
        view.change = change
        change.setVisible(bool(catalog.program(row, settings)))
        self.takes[row.id] = lambda value, r=row: self._take_program(r, value)

    def _take_program(self, row, value):
        """`takes`' hook: "program" picked while no program is kept opens the picker (-> True: handled here); any other
        change is the catalog's to write (-> False)."""
        if value != "program" or catalog.program(row, self._settings()):
            return False
        return self._pick_program(row)

    def _pick_program(self, row):
        """*Choose a program…* / *Change…*: a program picked (the system's own file dialog, as the folders' is), then
        both keys written in one change — the choice "program" and the program's path. Cancelled: nothing written, the
        choice shows the settings' value again. -> True (the change is handled here)."""
        settings = self._settings()
        kept = catalog.program(row, settings)
        path, _filter = QFileDialog.getOpenFileName(self, S.PROGRAM_PICK_TITLE[row.id],
                                                    os.path.dirname(kept) if kept else "",
                                                    S.PROGRAM_FILTER.get(sys.platform, ""))
        from app.services import play
        if path and not play.program_allowed(path):        # (a name typed past the filter: a .bat, a .lnk)
            applog.log("settings", f"{row.id}: not a program ▶ can start: {os.path.basename(path)}")
            path = ""
        if path:
            changes = {row.keys[0]: "program", catalog.PROGRAM_ROWS[row.id]: os.path.normpath(path)}
            self.store.set({k: v for k, v in changes.items() if catalog.value_of(settings, k) != v})
        view = self.rows.get(row.id)
        if view is not None:
            self._show_value(view, self._settings())        # cancelled: back to what is saved; picked: shown at once
        return True

    def _add_folder(self, control):
        folder = QFileDialog.getExistingDirectory(self, S.FOLDER_PICK_TITLE)
        if folder:
            control.add_item(os.path.normpath(folder))

    # --- saving ---------------------------------------------------------------------------------------------------- #
    def _changed(self, row, value, control):
        """A control's change → the catalog's keys → the settings service (only what there is to write); EZ2-9: the row
        flashes and *✓ Saved* offers its Undo."""
        self._last = control
        self._let_go()
        take = self.takes.get(row.id)
        if take is not None and take(value):
            return                            # its owner wrote it (P4: the shell's text size)
        if row.id == "known_road":
            self._road = f"road:{value}"
            self._refresh_visibility(anchor=control)
            return
        before = self._settings()
        written = self._write_row(row, value, before)
        if written is None:
            return
        self._refresh_visibility(anchor=control)
        self._saved(row, before, written)

    def _write_row(self, row, value, settings):
        """`value` for `row` through the catalog to the service, as its control's change writes it -> what was written
        ({key: value}; a per-language row's whole new value), or None when there was nothing to write."""
        try:
            changes, update = catalog.change(row, settings, self.language, value)
        except (ValueError, TypeError) as e:
            applog.log("settings", f"{row.id}: {e}")
            return None
        if row.keys[0] in catalog.PER_LANGUAGE:
            if update is None:
                return None
            key = row.keys[0]
            self._overlay[key] = [changes[key], self._landings]          # shown until the merge lands (S1)
            self.store.set({}, update=update, keys=(key,))               # named: its listeners hear it (WL-4)
            from app.qt import settings_store
            settings_store.kick_on_release(settings, changes, self.store, win=self.shell)   # the cap changed:
            #                                                                     Connect looks again
            return changes
        if not changes:
            return None
        self._write(settings, changes)
        return changes

    def _write(self, settings, changes):
        """`changes` to the service, and what such a write sets going."""
        changes = settings_manager.ukai_stamped(settings, changes)      # UKAI-SYNC-2WAY: an Undo's time is now
        self.store.set(changes)
        if "known_score" in changes:                # COMPREHENSION-1: the rows and the journey repaint at once
            painted = getattr(self.shell, "score_changed", None)
            if painted is not None:
                painted(changes["known_score"])
        if "logic.spoilers" in changes:             # SPOILER-SAFE (B2): the stones' dashed ✓ at once
            painted = getattr(self.shell, "spoilers_changed", None)
            if painted is not None:
                painted({"logic": {"spoilers": changes["logic.spoilers"]}})
        from app.qt import settings_store
        settings_store.resume_connect(settings, changes)             # the automation row on: Connect's marks
        settings_store.kick_on_release(settings, changes, self.store, win=self.shell)  # trust turned on: the
        #                                                                    waiting ones mine

    # --- Fine-tune: saved with Undo, a changed row's dot, *↺ Reset section* (EZ-4, EZ2-9; PROVISIONAL) ---------- #
    def _saved(self, row, before, written):
        """A row saved (EZ2-9): it flashes, and *✓ Saved*'s Undo puts it back as `before` held it — a per-language row
        through its own merge (this language's entry only), any other its written keys as they were."""
        view = self.rows.get(row.id)
        if view is not None and view.isVisible():
            self._wash(view)
        # *Your path* ④: the learner picked which words get a card — since the mining model (Kantan-MO) the level, or
        # *Cards for every new word* (*Words to make cards from* retired)
        if {"logic.selection.band", "logic.selection.auto", "connect_every_word"} & set(written):
            moment = getattr(self.shell, "path_moment", None)
            if moment is not None:
                moment("yours")
        if row.keys[0] in catalog.PER_LANGUAGE:
            old_value, language = catalog.control_value(row, before, self.language), self.language

            def undo():
                if self.language == language:          # (another language shown since: its entry isn't this one)
                    self._write_row(row, old_value, self._settings())
        else:
            old = {key: catalog.plain(catalog.value_of(before, key)) for key in written}

            def undo():
                self._write(self._settings(), old)
        self._toast(S.SAVED, lambda: self._undo(undo))

    def _undo(self, write):
        """A toast's Undo: its write, the rows shown again (the control last changed keeps its place)."""
        if not _alive(self):
            return
        self._let_go()
        write()
        self._refresh_visibility(anchor=self._last)

    def _toast(self, message, undo):
        """The window's toast with its Undo (a page alone has none: it keeps the last in `last_toast`, as a test reads
        it). *✓ Saved* reads *Saving…* until the change is in the file (`_say_saved`): never said of one that waits."""
        self.last_toast = (message, undo)
        toasts = getattr(self.shell, "toasts", None)
        if toasts is None:
            return
        if message == S.SAVED and self._waiting():
            toasts.show(S.SAVING, undo=undo, becomes=S.SAVED)
        else:
            toasts.show(message, undo=undo)

    def _waiting(self):
        waiting = getattr(self.store, "waiting", None)             # (a test's stand-in may have none)
        return waiting is not None and waiting()

    def _say_saved(self):
        """A write landed: the toast that said *Saving…* says *✓ Saved*, once nothing of the page's waits any more."""
        toasts = getattr(self.shell, "toasts", None)
        if toasts is not None and toasts.text == S.SAVING and not self._waiting():
            toasts.reword(S.SAVED)

    def reset_section(self, section_id):
        """*↺ Reset section*: every row shown here that it puts back (`catalog.resets`: never usage counts, updates,
        automation, the language or a per-language value) at its default, in one write; a row its owner writes (the
        text size, Motion: `takes`) through its owner. The toast's Undo puts each one back as it was."""
        self._let_go()
        settings, ctx = self._settings(), self._ctx()
        matches = self._matches(settings, ctx)             # (a search showing some of its rows: only those)
        rows = [row for row in catalog.rows(section_id) if row.id in self.rows and self._visible(row, settings, ctx)
                and (matches is None or row.id in matches)]
        changes = catalog.reset_changes([row for row in rows if row.id not in self.takes], settings, self.language)
        owned = []
        for row in rows:
            if row.id not in self.takes or not catalog.resets(row) or catalog.is_default(row, settings, self.language):
                continue
            default = catalog.default_value(row, self.language)
            if self.takes[row.id](default):
                owned.append((row, catalog.control_value(row, settings, self.language)))
            else:
                try:
                    changes.update(catalog.change(row, settings, self.language, default)[0])
                except (ValueError, TypeError) as e:
                    applog.log("settings", f"{row.id}: not reset: {e}")
        if not changes and not owned:
            self._toast(S.RESET_NOTHING, None)                       # nothing differs here: nothing written
            return
        if changes:
            self._write(settings, changes)
        slab = self.slabs.get(section_id)
        self._last = slab.reset if slab is not None else None
        self._refresh_visibility(anchor=self._last)
        old = {key: catalog.plain(catalog.value_of(settings, key)) for key in changes}

        def undo():
            for row, was in owned:
                self.takes[row.id](was)
            if old:
                self._write(self._settings(), old)
        self._toast(S.RESET_DONE.format(section=S.SECTIONS[section_id]), lambda: self._undo(undo))

    def _words(self, row, settings):
        try:
            return catalog.words_of(row, settings, self.language)
        except (ValueError, TypeError, KeyError, AttributeError):
            return ""

    def _written(self, keys):
        """A write landed (anyone's): the rows showing its keys read again, every row's `when` asked again."""
        if not _alive(self):
            return
        self._landings += 1
        self._say_saved()
        keys = set(keys)
        settings = self.store.get()
        for key, (whole, seen) in list(self._overlay.items()):
            mine = catalog.ROW[catalog.rows_for([key])[0]]
            if (catalog.value(mine, settings, self.language) == catalog.value(mine, {key: whole}, self.language)
                    or self._landings - seen >= 2):              # landed (or overtaken by another write: the file's)
                del self._overlay[key]
                keys.add(key)
        language = settings.get("target_language") or "ja"
        if "target_language" in keys and language != self.language:
            self.set_language(language)
            return
        settings = self._settings()
        for row_id in dict.fromkeys(catalog.rows_for(keys) + catalog.lines_for(keys)):
            view = self.rows.get(row_id)
            if view is None or (view.row.keys and view.row.keys[0] in self._overlay):
                continue
            if self._show_value(view, settings):
                self.paints[row_id] += 1
        self._refresh_visibility(anchor=self._last, doors=windows._moves_doors(keys))

    def set_language(self, language):
        """The main window's language changed: every row asked again for it (the Japanese / Chinese rows), the
        per-language values read again; nothing rebuilt. The road starts again from that language's decks."""
        self.language = language
        self._road = None
        settings = self._settings()
        for view in self.rows.values():
            if self._show_value(view, settings):
                self.paints[view.row.id] += 1
        self._refresh_visibility(anchor=self._last, doors=True)
        self.language_set.emit(language)

    # --- what shows ------------------------------------------------------------------------------------------------ #
    def _matches(self, settings, ctx):
        if not self._query.strip():
            return None
        found = set(catalog.find(self._query, settings, self.language, ctx))
        pictures = found & set(catalog.PICTURES)
        if pictures:                 # S11: a picture comes with a row the page shows (a door row with no door: hidden)
            openers = {op.name: op for op in windows.OPENERS}
            shown = {catalog.ROW[r].section for r in found - pictures
                     if self._visible(catalog.ROW[r], settings, ctx, openers)}
            found -= {r for r in pictures if catalog.ROW[r].section not in shown}
        return found

    def _visible(self, row, settings, ctx, openers=None):
        """The catalog's `when`, and for a door row at least one of its doors there (registered in `windows.OPENERS`
        and available): a door row with no door never shows as a bare label (RUNBOOK 🧭 2). `openers`: the
        registry by name, made once per pass by the caller (else here). A row its chapter holds (`hold_rows`) never shows."""
        if row.id in self.held_rows or not catalog.visible(row, settings, self.language, ctx):
            return False
        if row.kind != "door":
            return True
        if openers is None:
            openers = {op.name: op for op in windows.OPENERS}
        return any(name in openers and windows.available(openers[name], settings, self.language) for name in row.door)

    def _section_shows(self, section_id, settings, ctx, openers=None):
        return any(self._visible(row, settings, ctx, openers) for row in catalog.rows(section_id))

    def _refresh_visibility(self, anchor=None, fallback=True, doors=False):
        """Every row's `when` (and the search) asked again; only what changed is shown or hidden; the anchor keeps its
        place in the viewport. `doors`: each door asked again first (`refresh`), in the same pass."""
        settings, ctx = self._settings(), self._ctx()
        matches = self._matches(settings, ctx)
        openers = {op.name: op for op in windows.OPENERS}
        with self._keeping(anchor, fallback=fallback), self._paused():
            if doors:
                for view in self.rows.values():
                    if view.doors:
                        self._show_doors(view, settings, openers)
            for row_id in catalog.QUIET:               # WL-4: the rows the choice silences, greyed or lit again
                view = self.rows.get(row_id)
                if view is not None:
                    self._quiet(view, settings, ctx)
            strategy = self.rows.get("strategy")       # a list found or gone (the look): the choice as a run reads it
            if strategy is not None:
                self._show_value(strategy, settings)
            for section in catalog.SECTIONS:
                self._show_section(section.id, settings, ctx, matches, openers, tint=False)
            self._tint()
            self._show_route()
            self._show_nothing(matches)
        self._light_nav()

    @contextmanager
    def _paused(self):
        """Rows shown and hidden with the page's layouts paused, laid out once as the pass ends: Qt lays out every
        ancestor of a widget it shows at once, so each row shown laid the whole page out again — a search cleared
        showed 126 rows in ~100 ms at 250 % (a9.1). Resumed in one pass from the top (WC F1–F3): every size asked
        afresh first (a row shown or hidden under a paused layout never told its slab's), the body given its new
        height by the scroll area, then each layout laid out at its container's final size, outermost first — resumed
        deepest first, each one laid out inside its container's old size and again once the body grew: every slab
        moved twice and the page in view repainted, rows above the change too. Nested: the outermost resumes.
        Only the slabs whose rows moved are asked afresh (PERF-FIX): a slab whose rows all stayed keeps its laid-out
        size, so the page's pass moves it and lays nothing inside it again (each key of a search asked all ~14 slabs'
        ~270 lines their heights again, ~960 asks and 261 resizes a key)."""
        if getattr(self, "_pausing", False):
            yield
            return
        groups = []                               # (a slab's layouts, the layouts it watches); the page's last
        for slab in self.slabs.values():
            own = [slab.main_box, slab.adv.layout(), slab.layout()] + list(getattr(slab, "inner_boxes", ()))
            watched = own + [slab.adv_box]                                   # (the options' rows: nested in adv)
            if slab.main_grid is not None:
                watched.append(slab.main_grid)                               # (S11a: in main)
            groups.append((own, watched))
        page = [self.column_box, self.body.layout()]
        groups.append((page, page))
        before = [_shown_in(watched) for _own, watched in groups]
        self._pausing = True
        for own, _watched in groups:
            for layout in own:
                layout.setEnabled(False)
        try:
            yield
        finally:
            self._pausing = False
            for own, _watched in groups:
                for layout in own:
                    layout.setEnabled(True)
            moved = [_shown_in(watched) != was for (_own, watched), was in zip(groups, before)]
            if not any(moved):                    # nothing shown, hidden or put in: nothing to lay out again
                for own, _watched in groups:
                    for layout in own:
                        if layout.parentWidget().isVisible():
                            layout.activate()     # (a row's own change, if any, as it asked)
            else:
                moved[-1] = True                  # (the page's own: its slabs' sizes moved)
                for (own, _watched), asked in zip(groups, moved):
                    for layout in own:
                        if asked:                 # deepest first: sizes asked afresh, nothing laid out yet
                            layout.invalidate()
                            layout.parentWidget().updateGeometry()
                        elif layout.parentWidget().isVisible():
                            layout.activate()     # (a slab that stayed: only a row's own change, as it asked)
                # the body at its new height: the scroll area resizes it, and the resize lays each layout out in turn
                # from the top, each at its container's final size (an invalidated layout lays out as its widget
                # resizes)
                QApplication.sendEvent(self.scroll, QEvent(QEvent.Type.LayoutRequest))

    def _show_section(self, section_id, settings, ctx, matches, openers=None, tint=True):
        """`section_id`'s nav button, slab, rows, group names and fold shown as the rules (and the search) say — each
        row's rule asked once. `tint`: the slabs tinted again after (a pass over every section tints once, at its
        end)."""
        if openers is None:
            openers = {op.name: op for op in windows.OPENERS}
        visible = {row.id: self._visible(row, settings, ctx, openers) for row in catalog.rows(section_id)}
        nav = self.nav.get(section_id)                       # (Tools has no line in the list: its own screen)
        nav_shows = any(visible.values())
        if nav is not None and nav.isHidden() == nav_shows:
            nav.setVisible(nav_shows)
            self._show_heads()
        slab = self.slabs.get(section_id)
        if slab is None:
            return
        any_main = adv_count = 0
        groups = {False: [], True: []}                       # per container: [group label, any row under it shown]
        shown = {row.id: visible[row.id] and (matches is None or row.id in matches) for row in catalog.rows(section_id)
                 if row.id in self.rows}
        if not any(shown.values()) and not slab.isHidden():
            slab.setVisible(False)                           # hidden first: its rows then change unseen (S3)
        for row in catalog.rows(section_id):
            view = self.rows.get(row.id)
            if view is None:
                continue
            shows = shown[row.id]
            _show(view, shows)
            if row.adv:
                adv_count += shows
            else:
                any_main += shows
            if view.group is not None:
                groups[row.adv].append([view.group, False])
            elif row.kind == "links":                        # a block of its own: never under the name above it
                groups[row.adv].append([None, False])        # (Michi-LP: Beta stood over the links alone)
            if shows and groups[row.adv]:
                groups[row.adv][-1][1] = True
        for group, shows in groups[False] + groups[True]:
            if group is None:
                continue
            shows = shows and matches is None                # group names hidden while searching
            _show(group, shows)
        slab.flow()                                          # the fold's shown rows into its two columns
        slab.flow_main()                                     # S11a: beside its picture / two to a line
        # the fold: its rows, and *↺ Reset this chapter* as its last line (a chapter with no fold rows still has it)
        folds = adv_count > 0 or (not slab.reset_line.isHidden() and (matches is None or section_id in self._open))
        folds = folds and self.walk.chapter is None          # S4: walking shows the chapter's own rows, its fold shut
        opened = folds and (section_id in self._open or (matches is not None and adv_count > 0))
        if slab.adv.isHidden() == opened:
            _unsized(slab.adv, opened)
            slab.adv.setVisible(opened)
        if slab.more_row.isHidden() == folds:
            _unsized(slab.more_row, folds)
            slab.more_row.setVisible(folds)
        slab.set_open(opened, adv_count)
        named = getattr(slab, "named", None)                # S13: a tool found by its name alone (tsubasa)
        found = bool(any_main or adv_count) or (matches is not None and named is not None and named(self._query))
        slab_shows = found and (matches is not None or self.on_side(section_id)) \
            and self.walk.chapter in (None, section_id)      # S4: walking, the chapter walked alone
        if slab.isHidden() == slab_shows:
            slab.setVisible(slab_shows)
        if tint:
            self._tint()

    def _tint(self):
        """Every other shown section tinted (the mock's `nth-of-type(even)`), counted over the slabs shown; each act's
        lead shown with its chapters."""
        self._show_leads()
        n = 0
        for section in catalog.SECTIONS:
            slab = self.slabs.get(section.id)
            if slab is None or slab.isHidden():
                continue
            tint = "true" if n % 2 else "false"
            n += 1
            if slab.property("tint") != tint:
                slab.setProperty("tint", tint)
                slab.style().unpolish(slab)
                slab.style().polish(slab)
                slab.update()

    def _show_nothing(self, matches):
        none = matches is not None and not matches and self.route.isHidden()     # (S4: setup found: the route)
        if none:
            self.nothing.setText(S.SEARCH_NONE.format(q=self._query.strip()))
        if self.nothing.isHidden() == none:
            self.nothing.setVisible(none)

    def fold(self, section_id):
        """*More options* / *Fewer options*: the section's other rows open or close in place (below the button)."""
        if section_id in self._open:
            self._open.discard(section_id)
        else:
            self._open.add(section_id)
        self._refresh_visibility(anchor=self.slabs[section_id].more)

    def folds(self):
        """The sections whose More options the user opened."""
        return set(self._open)

    # --- search ---------------------------------------------------------------------------------------------------- #
    def _edited(self, text):
        """A key typed (Qt says `textEdited` before `textChanged`): `_searched` then knows the change was typed."""
        self._typed = text

    def _searched(self, text):
        """The search's words changed. Typed (a letter added or taken back, the field not emptied): the letter shows in
        the field at once, and the rows answer once the typing pauses `SEARCH_SETTLE_MS` — a word typed is one pass,
        not one a key (PERF-FIX: each key laid the page out, 4.4 s a key on a laptop at 250 %). Emptied, or set by the
        page itself (Esc, a reveal, a walk, a test's `setText`): at once."""
        typed, self._typed = self._typed, None
        if typed == text and text.strip():
            self._search_wait.start()                # (again: the pause counts from the newest key)
            return
        self._search_wait.stop()
        self._search_now(text)

    def _search_settled(self):
        self._search_now(self.search.edit.text())

    def _search_due(self):
        """A typed search still waiting for the typing to pause: answered now (a chapter pressed meanwhile is judged by
        the search the field shows, not the one before it, and no late answer hides it under its glide)."""
        if self._search_wait.isActive():
            self._search_wait.stop()
            self._search_now(self.search.edit.text())

    def _search_now(self, text):
        """The search answered: rows hidden and shown, nothing rebuilt, nothing settled or corrected on it (S3); the
        rows are laid out once as the pass ends (`_paused`). The search stands above the scroll (always in view): its
        matches are shown from the page's top, wherever the page was."""
        self._query = text
        self._let_go()
        self._refresh_visibility(anchor=None, fallback=False)
        self.scroll.verticalScrollBar().setValue(0)

    def focus_search(self):
        """`/`: the search focused (it stands above the scroll: always in view, the page stays where it is). Walking:
        nothing (the search is the walk's head's place)."""
        if self.walk.chapter is not None:
            return
        self._let_go()
        self.search.edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search.edit.selectAll()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Slash and not isinstance(QApplication.focusWidget(), QLineEdit):
            self.focus_search()
            event.accept()
            return
        super().keyPressEvent(event)

    # --- the nav, scrolling and the reveal ------------------------------------------------------------------------- #
    def _y_in_body(self, widget):
        return widget.mapTo(self.body, QPoint(0, 0)).y()

    def _light_nav(self, *_args):
        """The section in view lit: the last shown slab whose top is above the viewport's top third."""
        bar = self.scroll.verticalScrollBar()
        line = bar.value() + self.scroll.viewport().height() / 3
        lit = None
        for section in catalog.SECTIONS:
            slab = self.slabs.get(section.id)
            if slab is None or slab.isHidden():
                continue
            if lit is None or self._y_in_body(slab) <= line:
                lit = section.id
        lit = lit if self.side == "settings" else None
        lit = self.walk.chapter or lit                # S4: walking, the chapter walked
        for section_id, b in self.nav.items():       # one lit, by hand: a QButtonGroup takes Tab from all but one
            if b.isChecked() != (section_id == lit):
                b.setChecked(section_id == lit)
                if section_id == lit:
                    self.list_scroll.ensureWidgetVisible(b, 0, 0)     # a list taller than the page: the lit line in it

    def go_to(self, section_id):
        """The nav's click: the page glides so the section's slab stands at the top (reduced motion: a jump). A walk
        on is left first, where it is."""
        self.walk.leave()
        self._search_due()
        self._let_go()
        if section_id in FALLBACK and not self._section_shows(section_id, self._settings(), self._ctx()):
            self.reveal(FALLBACK[section_id])         # a route stone on a chapter that shows nothing (Card, 順 off)
            return
        if not self.on_side(section_id):
            self.set_side("tools" if section_id == "tools" else "settings")
        self._light_nav()                     # a click toggled its button: the lit one is the section in view until the glide
        self._finish_build_of(section_id)
        slab = self.slabs.get(section_id)
        if slab is None or slab.isHidden():
            return
        self._settle()
        self._glide(slab, lambda: self._y_in_body(slab) - _px(theme.SPACING["settings-search-gap"]))

    def _finish_build_of(self, section_id):
        """A section wanted now (the nav, a reveal): its rows built at once if a slice hasn't yet."""
        if self._section_built(section_id):
            return
        self._prioritise(section_id)
        settings = self._settings()
        with self._keeping(self._anchor_for_build()), self._paused():
            while self._queue and self._queue[0][1].section == section_id:
                index, row = self._queue.pop(0)
                self._build_guarded(index, row, settings)
            ctx = self._ctx()
            self._show_section(section_id, settings, ctx, self._matches(settings, ctx))

    def _glide(self, owner, target_y):
        """Scroll on the motion clock to `target_y()` (asked each frame: a slab built above meanwhile is counted)."""
        bar = self.scroll.verticalScrollBar()
        if self._scroll_anim is not None and self._scroll_anim.alive:
            self._scroll_anim.stop()
        start = bar.value()

        def frame(v):
            if _alive(owner):
                end = max(0, min(bar.maximum(), round(target_y())))
                self._scroll_to(round(start + (end - start) * v))
        self._scroll_anim = motion.clock().animate(theme.SETTINGS_MOTION["page-scroll"], frame, kind="move", owner=self)

    def shows(self, target):
        """Whether `target` (a row id or key, a section id) is shown on this page now — for this learner's settings and
        what was found — as `reveal` would light it, never a fallback's row (the feature guide's *Show me*)."""
        located = catalog.locate(target)
        if located is None:
            return False
        _section_id, row_id = located
        if row_id is None:
            return True
        if row_id in FALLBACK:
            self._attach_for(frozenset((catalog.ROW[row_id].section,)))     # (its slot filled before it is read)
        if row_id in FALLBACK and row_id in self.slots and not self.slots[row_id].layout().count():
            return False
        return bool(self._visible(catalog.ROW[row_id], self._settings(), self._ctx()))

    def reveal(self, target):
        """Bring a setting into view (W3.1a's three clicks; P7's `open_setting`): `target` a row id, a key, a section id
        or `known` / `mine_line` / `soon_line`. Its *More options* opened if needed, glided to the top third, washed
        once. -> False when the target names nothing."""
        located = catalog.locate(target)
        if located is None:
            return False
        self.walk.leave()                             # S4: a setting shown from elsewhere: the walk left where it is
        section_id, row_id = located
        settings, ctx = self._settings(), self._ctx()
        if row_id in FALLBACK:
            self._attach_for(frozenset((catalog.ROW[row_id].section,)))     # (its slot filled before it is read)
        if row_id is None and section_id in FALLBACK and not self._section_shows(section_id, settings, ctx):
            section_id, row_id = catalog.locate(FALLBACK[section_id])     # a chapter with nothing shown: its fallback
        if row_id is not None and (not self._visible(catalog.ROW[row_id], settings, ctx)
                                   or (row_id in FALLBACK and not self.slots[row_id].layout().count())):
            fallback = FALLBACK.get(row_id, section_id)
            section_id, row_id = catalog.locate(fallback)
            if row_id is not None and not self._visible(catalog.ROW[row_id], settings, ctx):
                row_id = None
        if not self.on_side(section_id):              # S3: a Tools row on Tools' own screen, a chapter's on Settings'
            if self.search.edit.text() and self._section_built(section_id):      # (a typed one waiting too)
                self.search.edit.clear()              # (first: one visibility pass, not the side's and then the clear's)
            self.set_side("tools" if section_id == "tools" else "settings")
        if not self._section_built(section_id):
            if self._reveal_wanted is None:
                QTimer.singleShot(0, self._build_wanted)    # the turn after: the tab and its frame painted first
            self._reveal_wanted = row_id or section_id
            self._prioritise(section_id)
            return True
        if self.search.edit.text():                   # (a typed search still waiting too: its answer would come)
            self.search.edit.clear()                  # a reveal shows the row: the search would hide it
        row = catalog.ROW.get(row_id) if row_id else None
        if row is not None and row.adv and section_id not in self._open:
            self._open.add(section_id)
            self._refresh_visibility(anchor=self.slabs[section_id].more)
        slab = self.slabs.get(section_id)
        if row_id and hasattr(slab, "show_row"):
            slab.show_row(row_id)                     # S13: a tool's row: its panel opened first
        self._settle()
        if row_id:
            view = self.rows.get(row_id)
        else:                                         # S13: Tools' rows sit in shut panels: the shelf is the landing
            view = None if hasattr(slab, "show_row") else self._first_shown_row(section_id)
        widget = view if view is not None else slab
        if widget is None or widget.isHidden():
            return False
        self._glide(widget, lambda: self._y_in_body(widget) - self.scroll.viewport().height() / 3)
        if not self.built:
            self._revealed = widget
        if view is not None:
            self._wash(view)
        return True

    def _build_wanted(self):
        """(The turn after a reveal of a slab not built yet.) That slab built whole now (`_finish_build_of`), then the
        reveal made — never left to the slices, which build a row or two a turn with the loop's layout and paint
        between. A slice that got there first has made it already."""
        target = self._reveal_wanted
        if not _alive(self):
            return
        if target is not None:
            located = catalog.locate(target)
            self._finish_build_of(located[0])
            if self._reveal_wanted == target and self._section_built(located[0]):
                self._reveal_wanted = None
                self.reveal(target)
        if self._held is not None:
            self._first_build_over()

    def revealed_section(self):
        """The section a reveal made while the page builds brought (or is bringing) into view, else None (the page
        opened at its top)."""
        if self._reveal_wanted is not None:
            located = catalog.locate(self._reveal_wanted)
            return located[0] if located else None
        widget = self._revealed
        row = getattr(widget, "row", None)
        if row is not None:
            return row.section
        section = getattr(widget, "section", None)
        return getattr(section, "id", None)

    def _first_shown_row(self, section_id):
        for row in catalog.rows(section_id):
            view = self.rows.get(row.id)
            if view is not None and not view.isHidden():
                return view
        return None

    def _wash(self, view):
        """The revealed row washed once: the wash fades over 1.6 s on the clock; reduced motion, steady for 1 s."""
        self._end_wash()
        self._washed = view
        view.set_wash(1.0)
        if motion.clock().mode.reduced:
            self._wash_timer = QTimer(self)
            self._wash_timer.setSingleShot(True)
            self._wash_timer.timeout.connect(self._end_wash)
            self._wash_timer.start(theme.SETTINGS_MOTION["row-wash-steady"])
            return
        self._wash_anim = motion.clock().animate(theme.SETTINGS_MOTION["row-wash"],
                                                 lambda v: _alive(view) and view.set_wash(1.0 - v),
                                                 self._end_wash, kind="fade", points="linear", owner=view,
                                                 on_end=self._end_wash)

    def _end_wash(self):
        view, self._washed = self._washed, None
        if self._wash_timer is not None:
            self._wash_timer.stop()
            self._wash_timer = None
        anim, self._wash_anim = self._wash_anim, None
        if anim is not None and anim.alive:
            anim.stop()
        if view is not None and _alive(view):
            view.set_wash(0.0)

    # --- a choice never moves the page ----------------------------------------------------------------------------- #
    def _settle(self):
        """The layouts done now, in this turn (before a paint): the rows shown or hidden, the slabs, the body and the
        scroll bar's range."""
        for _ in range(SETTLE_PASSES):
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)

    def _in_view(self, widget):
        if widget is None or not _alive(widget) or not widget.isVisible() or not self.scroll.isAncestorOf(widget):
            return False
        vp = self.scroll.viewport()
        top = widget.mapTo(vp, QPoint(0, 0)).y()
        return top + widget.height() > 0 and top < vp.height()

    def _top_widget(self):
        """The first row (else slab) in view: what a relayout keeps in place when no control asked."""
        vp = self.scroll.viewport()
        for section in catalog.SECTIONS:
            slab = self.slabs.get(section.id)
            if slab is None or slab.isHidden():
                continue
            top = slab.mapTo(vp, QPoint(0, 0)).y()
            if top + slab.height() <= 0:
                continue
            for row in catalog.rows(section.id):
                view = self.rows.get(row.id)
                if view is not None and view.isVisible() and view.mapTo(vp, QPoint(0, 0)).y() + view.height() > 0:
                    return view
            return slab.top_in_view(vp) if hasattr(slab, "top_in_view") else slab    # S13: the shelf's rows
        return None

    @contextmanager
    def hold(self, widget=None):
        """`with page.hold(widget): …` — a row's own late change (a worker's answer shown, a line filled, a part shown
        or hidden) keeps the reader's place: `widget`'s top keeps its y in the viewport when it is in view, else the
        first row in view does (a row above the reader growing never slides the page). Settled and corrected in the
        same turn, before a paint. Safe to nest; a dead page or widget holds nothing."""
        if not _alive(self):
            yield
            return
        with self._keeping(widget if _alive(widget) else None, stable=True):
            yield

    @contextmanager
    def _keeping(self, anchor=None, fallback=True, stable=False, moved=None):
        """Whatever runs inside shows or hides rows; `anchor` (else, with `fallback`, the first row in view) keeps its y
        in the viewport: the layout settled and the scroll bar corrected in the same turn. `stable` (`hold`): settled
        again until the anchor stops moving (a help line re-wrapped after the first pass: FX-connect), at most
        `SETTLE_MORE` more passes. `moved()` False (a slice that built rows only below the anchor): nothing above it
        changed, so nothing is settled here — the loop lays the page out in its own turn (SETTINGS-OPEN 2: a settle a
        slice, the whole page laid out ten passes deep, while a reveal's row stood in view)."""
        if not self._in_view(anchor):
            anchor = self._top_widget() if fallback else None
        vp, bar = self.scroll.viewport(), self.scroll.verticalScrollBar()
        y0 = anchor.mapTo(vp, QPoint(0, 0)).y() if anchor is not None else None
        try:
            yield
        finally:
            if y0 is not None and moved is not None and not moved():
                y0 = None                     # (nothing above the anchor changed: it stands where it was)
            if y0 is not None:                # nothing in view to keep: the loop lays out in its own turn
                self._settle()
                if stable and _alive(anchor):
                    y = anchor.mapTo(vp, QPoint(0, 0)).y()
                    for _ in range(SETTLE_MORE):
                        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
                        y, last = anchor.mapTo(vp, QPoint(0, 0)).y(), y
                        if y == last:
                            break
            if y0 is not None and _alive(anchor) and anchor.isVisible():
                dy = anchor.mapTo(vp, QPoint(0, 0)).y() - y0
                if dy:
                    self._scroll_to(bar.value() + dy)


_WARMED = []                          # [True] once `_warm` has run in this process (or failed: then a slice imports)
WARM_WAIT_MS = 2                      # a slice whose row needs a module still importing waits this long, then asks again


def _WARM_ROWS(row):
    """Whether building `row` imports what `_warm` imports (the level's bands, the video folders, Card look's chips: its
    chapter is attached at its first row): built only once the worker has imported them — a slice meeting that import
    mid-way waited on Python's import lock (89.6 ms, IK S5)."""
    return row.kind == "slider" or row.id == "connect_video_folders" or row.section == "card"


def _warmed(_value=None):
    if not _WARMED:
        _WARMED.append(True)


def _warm_failed(info):
    applog.log("settings", f"warming: {info[1]}")
    _warmed()


def _warm():
    """(A worker.) The modules a row's value reads the first time, imported here so no slice waits for them."""
    from app import word_selection  # noqa: F401
    from app.connect import videos  # noqa: F401
    catalog.defaults()
    try:
        catalog.card_chips("ja")                                 # Card look's chips: Backfill's fills (順, optional)
    except Exception as e:                                       # a 順 that can't load: its row's own, as before
        applog.log("settings", f"warming the chips: {e!r}")


def _look_for(wanted, settings=None):
    """(A worker.) -> (the catalog's ctx: the modules found + "koe_revealed" + the tools found, "hato_found" and
    "miner_found" (row 13); the doors' modules {name: found})."""
    found = set(catalog.installed_modules()) | _tools_found(settings) | _ukai_on() | _phone_on() | lists_found()
    if "modules.koe" in found:
        try:
            import importlib
            if importlib.import_module("modules.koe").is_revealed():
                found.add("koe_revealed")
        except Exception as e:                                   # the gate unread: Speech stays hidden
            applog.log("settings", f"the Speech gate: {e}")
    return found, windows._look_for(wanted)


def lists_found():
    """(A worker.) WL-4: the languages with a word list of their own -> {"list:ja", …} (`word_list.path`: one folder
    listing a language) — so the page shows *Choose words by* as a run reads it without a look at the disk itself."""
    from app import word_list
    found = set()
    for language in catalog.LANGUAGES:
        try:
            if word_list.path(language):
                found.add(f"list:{language}")
        except OSError:
            pass
    return found


def _ukai_on():
    """(A worker.) 鵜 Ukai's row (UKAI-S2) shows only while the door's Ukai class is on (`door.EXTENSION_ON`, on
    since 3.0.28: Ukai inside) and its module is here (`door.ukai_on`, the rule Connect reads too) -> {"ukai_on"} or
    none."""
    from app import door
    return {"ukai_on"} if door.ukai_on() else set()


def _phone_on():
    """(A worker.) Piyo on the phone's rows show only in a Surasura that has it (`piyo_phone.available`) ->
    {"piyo_phone_on"} or none."""
    from app import piyo_phone
    return {"piyo_phone_on"} if piyo_phone.available() else set()


def _tools_found(settings):
    """(A worker.) Row 13: hato and Anki Miner as the one look finds them (`services.tools_found`) -> their ctx
    tokens. A look that fails leaves its tool out: its rows stay hidden, nothing written."""
    from app.services import tools_found
    found = tools_found.tools_found(settings, log=lambda text: applog.log("settings", text))
    return ({"hato_found"} if found.hato else set()) | ({"miner_found"} if found.miner != tools_found.MISSING else set())


def _live(text):
    """A label or help line with a live word in it: the version filled in; a word only its owner knows (the deck)
    leaves the line empty until that owner sets it (`RowView.set_words`)."""
    if "{version}" in text:
        from app import __version__
        text = text.replace("{version}", __version__)
    return "" if "{" in text else text
