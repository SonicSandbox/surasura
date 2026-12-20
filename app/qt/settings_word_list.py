"""Settings › Level › *Your word list* (WL-4; WHITELIST § 3.1, 3.4, 3.5 — *Choose words by* Sonic's Q1, the caution
his Q3, the choice a language's own his Q7; every other word PROVISIONAL): the row under *Choose words by* while
*Word list* is chosen, drawn into the slot the page leaves for it (`custom_row`). The window decides nothing: the list's
file, its reading and its four cells are `app/word_list.py`'s; the choice is written through the catalog.

`attach(page)` -> `WordListRow`: called once by whoever mounts the page (the shell's `settings_attaches`).

- **Choosing *Word list*** (`page.takes["strategy"]`): with this language's list there, written at once. With none,
  the picker opens first (.txt, .csv): a file chosen is read (refused: the bar says why, nothing copied or written,
  the choice back as it was), copied in (`word_list.add`: the list it replaces to the trash, kept), then the choice
  written — in that order. **Cancel puts the choice back** where it was, with nothing written (no signal).
- **The row:** the list's name · its size · *Change…* · *Remove…*; the caution in the warning ink with its `?` (the
  one visible explainer, by Sonic's call: § 3.5); the four cells — *to learn here* · *you know* · *not in your
  library* (*Copy*) · *only in longer words* (*See ›*) — equal, each with its share, and one stacked bar under them.
  Read on a worker (`word_list.line`: kept until the list, the map or the known words move) when the row shows, when
  the list changes, after a Generate and after words are marked; never on a paint.
- ***Change…*** picks another file (the old one's dated copy kept in the trash); ***Remove…*** asks with the shared
  confirmation (Cancel the default), then the file goes to the trash and the choice goes back to Level in one write.
- A list chosen whose file is gone: *Your list isn't there any more…* + *Choose a list…* (the level picks meanwhile,
  as a run reads it).
- Every press reacts at once (`press`); the bar and the level's readout follow each change of the list.
"""
import os
import shutil

from PyQt6 import sip
from PyQt6.QtCore import QObject, QRectF, Qt
from PyQt6.QtGui import QGuiApplication, QPainter
from PyQt6.QtWidgets import QFileDialog, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app import word_list
from app.qt import applog, bridge, confirm, rows, windows
from app.qt import press as qpress
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_strings as S

ROW_ID = "word_list"
CELLS = ("learn", "known", "missing", "inside")                # the line's order (§ 3.4)
INK = {"learn": "accent", "known": "ok", "missing": "ink-faint", "inside": "line-hi"}    # each cell's swatch and bar
BUSY = ("queued", "running", "cancelling")
SEE_MAX = 200                                                  # *See ›*'s lines shown at most


# --- the work, on a worker ---------------------------------------------------------------------------------------- #
def read_line(language, settings):
    """(A worker.) -> ("list", `word_list.Line`) · ("none", None): no list for `language` · ("error", why)."""
    try:
        found = word_list.line(language, settings)
    except (OSError, ValueError) as e:
        return "error", str(e)
    return ("list", found) if found is not None else ("none", None)


def add_list(src, language, settings):
    """(A worker.) `src` made `language`'s list: read first — a file that isn't a .txt / .csv, is too big or can't be
    read raises (ValueError / OSError) with nothing copied — then copied in (`word_list.add`; the same list again
    changes nothing). -> its `Line`."""
    if not os.path.basename(src).lower().endswith(word_list.EXTENSIONS):
        raise ValueError(S.WL_PICK_FILTER)
    word_list.read(src, language, word_list._script(language, settings))
    try:
        word_list.add(src, language)
    except shutil.SameFileError:
        pass
    return word_list.line(language, settings)


def attach(page):
    """*Your word list* filled into `page`'s slot -> its `WordListRow`."""
    return WordListRow(page)


# --- the look ------------------------------------------------------------------------------------------------------ #
class _Swatch(QWidget):
    """A cell's colour, a small square (its bar's segment's)."""

    def __init__(self, ink, parent=None):
        super().__init__(parent)
        self.ink = ink
        side = round(9 * sc._f())
        self.setFixedSize(side, side)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(rows.c(self.ink))
        p.drawRoundedRect(QRectF(self.rect()), 2, 2)
        p.end()


class _Bar(QWidget):
    """The four cells as one stacked bar, each segment its count's share of the list."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.counts = (0, 0, 0, 0)
        self.setFixedHeight(round(6 * sc._f()))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_counts(self, counts):
        counts = tuple(counts)
        if counts != self.counts:
            self.counts = counts
            self.update()

    def paintEvent(self, _event):
        total = sum(self.counts)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        r = QRectF(self.rect())
        p.setBrush(rows.c("line"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if not total:
            p.end()
            return
        p.setClipRect(r)
        x = r.left()
        for name, n in zip(CELLS, self.counts):
            w = r.width() * n / total
            if w > 0:
                p.setBrush(rows.c(INK[name]))
                p.drawRect(QRectF(x, r.top(), w, r.height()))
            x += w
        p.end()


class WordListRow(QObject):
    """`name`, `size`, `change`, `remove`, `caution` (+ its `about` ?), `cells` {cell: (number, share, button)}, `bar`,
    `inside` (*See ›*'s list), `status` (a waiting, a missing number, a failure), `gone` (+ `choose`): the row's parts.
    `line`: the `Line` shown (None: none read yet); `said`: every line said in the bar, for the record."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.shell = page.shell
        self.line = None
        self.read_for = None              # the language the shown line is of
        self.asked = 0                    # reads asked: only the newest answer is shown
        self.asking = None                # *Remove…*'s question while it is open
        self.said = []
        self._generating = None
        # the picker, replaceable by a test: (title) -> a path or ""
        self.open_file = lambda title: QFileDialog.getOpenFileName(page, title, "", S.WL_PICK_FILTER)[0]
        self._build(page.custom_row(ROW_ID))
        page.takes["strategy"] = self._take
        page.language_set.connect(lambda _language: self.read())
        b = page.bridge
        b.settings_written.connect(self._written)
        b.words_marked.connect(lambda language: self.read() if language == page.language else None)
        b.generate_changed.connect(self._generated)
        page.after_first_build(self.read)

    # --- building --------------------------------------------------------------------------------------------- #
    def _build(self, slot):
        label = catalog.ROW[ROW_ID].label
        body = QWidget(slot)
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(round(6 * sc._f()))
        top = QHBoxLayout()
        self.name = QLabel(body)
        self.name.setObjectName("settingsvalue")
        self.size = QLabel(body)
        self.size.setObjectName("settingshelp")
        self.change = qpress.room(sc.Door(S.WL_CHANGE, tooltip=S.WL_CHANGE_TIP, name=f"{label}: {S.WL_CHANGE}"))
        self.change.clicked.connect(lambda _c=False: self.change_list())
        self.remove = qpress.room(sc.Door(S.WL_REMOVE, tooltip=S.WL_REMOVE_TIP, name=f"{label}: {S.WL_REMOVE}"))
        self.remove.clicked.connect(lambda _c=False: self.ask_remove())
        for widget in (self.name, self.size):
            top.addWidget(widget)
        top.addStretch(1)
        top.addWidget(self.change)
        top.addWidget(self.remove)
        column.addLayout(top)
        warn = QHBoxLayout()
        self.caution = QLabel(S.WL_CAUTION, body)
        self.caution.setObjectName("settingswarn")
        self.caution.setWordWrap(True)
        from app.qt.settings_page import HelpMark
        self.about = HelpMark(body)
        self.about.set_about(S.WL_CAUTION, S.WL_CAUTION_ABOUT)
        warn.addWidget(self.caution, 1)
        warn.addWidget(self.about, 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(warn)
        self.grid = QWidget(body)
        grid = QGridLayout(self.grid)
        grid.setContentsMargins(0, round(4 * sc._f()), 0, 0)
        grid.setHorizontalSpacing(round(12 * sc._f()))
        grid.setVerticalSpacing(round(2 * sc._f()))
        self.cells = {}
        for i, cell in enumerate(CELLS):
            grid.setColumnStretch(i, 1)                     # four equal cells (his 6: clean and symmetrical)
            number = QLabel(self.grid)
            number.setObjectName("settingsnumber")
            named = QWidget(self.grid)
            line = QHBoxLayout(named)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(round(5 * sc._f()))
            line.addWidget(_Swatch(INK[cell], named), 0, Qt.AlignmentFlag.AlignVCenter)
            words = QLabel(S.WL_CELLS[cell], named)
            words.setObjectName("settingshelp")
            line.addWidget(words, 1)
            named.setToolTip(S.WL_CELL_TIPS[cell])
            small = QWidget(self.grid)
            below = QHBoxLayout(small)
            below.setContentsMargins(0, 0, 0, 0)
            share = QLabel(small)
            share.setObjectName("settingshelp")
            below.addWidget(share)
            button = None
            if cell == "missing":
                button = sc.Door(S.WL_COPY, tooltip=S.WL_COPY_TIP, name=f"{label}: {S.WL_COPY}")
                button.clicked.connect(lambda _c=False: self.copy_missing())
            elif cell == "inside":
                button = sc.Door(S.WL_SEE, tooltip=S.WL_SEE_TIP, name=f"{label}: {S.WL_SEE}")
                button.clicked.connect(lambda _c=False: self.see_inside())
            if button is not None:
                below.addWidget(button)
            below.addStretch(1)
            grid.addWidget(number, 0, i)
            grid.addWidget(named, 1, i)
            grid.addWidget(small, 2, i)
            self.cells[cell] = (number, share, button)
        self.bar = _Bar(self.grid)
        grid.addWidget(self.bar, 3, 0, 1, len(CELLS))
        column.addWidget(self.grid)
        self.inside = QLabel(body)
        self.inside.setObjectName("settingshelp")
        self.inside.setWordWrap(True)
        self.inside.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.inside.hide()
        column.addWidget(self.inside)
        self.status = QLabel(body)
        self.status.setObjectName("settingshelp")
        self.status.setWordWrap(True)
        column.addWidget(self.status)
        gone = QHBoxLayout()
        self.gone = QLabel(S.WL_GONE, body)
        self.gone.setObjectName("settingshelp")
        self.gone.setWordWrap(True)
        self.choose = qpress.room(sc.Door(S.WL_CHOOSE, tooltip=S.WL_CHOOSE_TIP, name=f"{label}: {S.WL_CHOOSE}"))
        self.choose.clicked.connect(lambda _c=False: self.change_list())
        gone.addWidget(self.gone, 1)
        gone.addWidget(self.choose)
        column.addLayout(gone)
        body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        slot.layout().addWidget(body, 1)
        self.body = body
        self._show(None)

    def alive(self):
        return self.page is not None and not sip.isdeleted(self.page)

    # --- reading ---------------------------------------------------------------------------------------------- #
    def _wanted(self):
        """Whether the row shows for the page's language (*Word list* saved, its file there or gone): read only then
        (a learner choosing Level reads nothing)."""
        return catalog.chosen(self.page._settings(), self.page.language) == "list"

    def read(self, force=False):
        """The line read on a worker (`read_line`) while the row shows (`force`: whatever the choice); the newest
        answer only."""
        if not self.alive():
            return
        self.asked += 1                       # (first: a read still on its way when the list stops showing is dropped)
        if not (force or self._wanted()):
            return
        asked, language = self.asked, self.page.language
        if self.read_for != language:
            self._show(None)                  # another language's numbers never stand under this one's choice
            self.status.setText(S.WL_READING)
            self.status.show()
        bridge.run_in_worker(read_line, language, catalog.plain(self.page._settings()),
                             then=lambda answer: self._read(asked, language, answer),
                             failed=lambda info: self._read(asked, language, ("error", str(info[0]))))

    def _read(self, asked, language, answer):
        if not self.alive() or asked != self.asked or language != self.page.language:
            return
        kind, found = answer
        self.read_for = language
        if kind == "none":
            self.page.set_found(f"list:{language}", False)          # (a file gone: the level picks, the page says)
        self._show(found if kind == "list" else None, gone=kind == "none",
                   why=S.WL_FAILED.format(why=found) if kind == "error" else "")

    def _show(self, line, gone=False, why=""):
        """`line`'s name, size and cells (None: none to show); `gone`: the list isn't there any more; `why`: a failure."""
        self.line = line
        has = line is not None
        for widget in (self.name, self.size, self.change, self.remove, self.caution):
            widget.setVisible(has)
        self.about.setVisible(has)
        if has:
            self.name.setText(line.name)
            self.size.setText(S.WL_WORDS.format(n=line.entries))
        cells = line.cells if has else None
        self.grid.setVisible(cells is not None)
        if cells is not None:
            counts = tuple(len(getattr(cells, cell)) for cell in CELLS)
            total = sum(counts) or 1
            for cell, n in zip(CELLS, counts):
                number, share, button = self.cells[cell]
                number.setText(S.WL_COUNT.format(n=n))
                share.setText(S.WL_SHARE.format(p=round(100 * n / total)))
                if button is not None:
                    button.setEnabled(n > 0)
            self.bar.set_counts(counts)
        if cells is None or not cells.inside:
            self.inside.hide()
        elif self.inside.isVisible():
            self.inside.setText(self._inside_text())
        status = why or (S.WL_NO_NUMBERS if has and cells is None else "")
        self.status.setText(status)
        self.status.setVisible(bool(status))
        self.gone.setVisible(gone)
        self.choose.setVisible(gone or bool(why))     # (a list that can't be read: another one chosen here)

    def _written(self, keys):
        """A write landed: the choice moved to *Word list* (here or by an import) → its numbers read."""
        if self.alive() and set(keys) & {"strategy", "strategy_by_language", "zh_script"}:
            self.read()

    def _generated(self, state):
        """A Generate's end: its library map moved — the numbers read again (a kept answer when nothing moved)."""
        before, self._generating = self._generating, state
        if getattr(before, "state", None) in BUSY and getattr(state, "state", None) not in BUSY:
            self.read()

    # --- choosing Word list (the picker first) --------------------------------------------------------------- #
    def _take(self, value):
        """`page.takes["strategy"]`: *Word list* chosen with no list for this language opens the picker first (and
        writes once a file is in); with one there, the page writes it as any choice. -> True when taken here."""
        if value != "list":
            return False
        page = self.page
        language, settings, ctx = page.language, page._settings(), page._ctx()
        if "looked" in ctx and f"list:{language}" in ctx:
            return False
        before = catalog.chosen(settings, language, ctx)
        if "looked" in ctx:
            self._pick(language, before)
        else:                                 # the look hasn't answered yet: one folder look first
            bridge.run_in_worker(word_list.path, language,
                                 then=lambda found: self._found(language, before, found),
                                 failed=lambda _info: self._found(language, before, None))
        return True

    def _found(self, language, before, found):
        if not self.alive() or language != self.page.language:
            return
        if found:
            self.page.set_found(f"list:{language}", True)
            self._choose_list(language)
        else:
            self._pick(language, before)

    def _choice(self):
        view = self.page.row("strategy")
        return view.controls[0] if view is not None and view.controls else None

    def _back(self, before):
        """The choice shown as `before` again — no signal, nothing written (a picker cancelled, a list refused)."""
        control = self._choice()
        if control is None or control.value() == before:
            return
        control.blockSignals(True)
        try:
            control.set_value(before)
        finally:
            control.blockSignals(False)

    def _pick(self, language, before=None):
        """The picker; a file chosen goes in on a worker (`add_list`), then — choosing (`before` given) — the choice
        is written. Cancel: the choice back as it was (`before`), nothing written."""
        path = self.open_file(S.WL_PICK_TITLE)
        if not path:
            if before is not None:
                self._back(before)
            return None
        control = at = None
        if before is None:                    # *Change…* / *Choose a list…*: its own arc
            control = self.change if self.change.isVisible() else self.choose
        elif self._choice() is not None:      # choosing: the choice marked where it is
            at = qpress.widget_mark(self._choice())
        return qpress.run(control, f"settings:{ROW_ID}:add", add_list, os.path.normpath(path), language,
                          catalog.plain(self.page._settings()), at=at, win=self.shell,
                          then=lambda line: self._added(language, before, line),
                          failed=lambda info: self._refused(language, before, info))

    def _added(self, language, before, line):
        if not self.alive():
            return
        self.say(S.WL_ADDED.format(name=line.name) if line is not None else "")
        if language != self.page.language:
            return
        self.page.set_found(f"list:{language}", True)
        if before is not None:
            self._choose_list(language)
        self.read_for = language
        self._show(line)
        self._list_moved()

    def _refused(self, language, before, info):
        applog.log("settings", f"word list: {info[1] if info and len(info) > 1 else info}")
        if not self.alive():
            return
        self.say(S.WL_CANT_READ.format(why=info[0] if info else ""))
        if before is not None and language == self.page.language:
            self._back(before)

    def _choose_list(self, language):
        """*Word list* written for `language` (its list is in) as the choice's own change writes it, with its Undo."""
        page = self.page
        if language != page.language:
            return
        row = catalog.ROW["strategy"]
        before = page._settings()
        written = page._write_row(row, "list", before)
        if written is None:
            return
        page._refresh_visibility(anchor=self._choice())
        page._saved(row, before, written)

    def change_list(self):
        """*Change…* (or *Choose a list…*): another file for this language's list; the choice stays."""
        if not self.alive():
            return None
        return self._pick(self.page.language)

    # --- removing --------------------------------------------------------------------------------------------- #
    def ask_remove(self):
        if not self.alive() or self.line is None or self._asking():
            return None
        language, name = self.page.language, self.line.name

        def answered(yes):
            self.asking = None
            if yes:
                self.remove_list(language)
        self.asking = confirm.ask(self.page, S.WL_REMOVE_TITLE, S.WL_REMOVE_BODY.format(name=name), S.WL_REMOVE_YES,
                                  S.WL_REMOVE_YES_TIP, default_no=True, danger=True, on_answer=answered)
        return self.asking

    def _asking(self):
        """*Remove…*'s card still open (a card whose window hid answers nothing: it never holds the press after)."""
        card = self.asking
        return card is not None and not sip.isdeleted(card) and card.isVisible()

    def remove_list(self, language):
        """The file to the trash on a worker; then the choice back to Level in one write (PROVISIONAL)."""
        if not self.alive() or language != self.page.language:
            return None
        return qpress.run(self.remove, f"settings:{ROW_ID}:remove", word_list.remove, language, win=self.shell,
                          then=lambda _gone: self._removed(language),
                          failed=lambda info: self.say(S.WL_FAILED.format(why=info[0] if info else "")))

    def _removed(self, language):
        if not self.alive():
            return
        self.say(S.WL_REMOVED)
        if language != self.page.language:
            return
        page = self.page
        page.set_found(f"list:{language}", False)
        row = catalog.ROW["strategy"]
        before = page._settings()
        if page._write_row(row, "freq", before) is not None:
            page._refresh_visibility(anchor=self._choice())
        self.read_for = None
        self._show(None)
        self._list_moved()

    # --- the cells' presses ------------------------------------------------------------------------------------ #
    def copy_missing(self):
        """*Copy*: the words not in your library on the clipboard, one a line (instant: no pending)."""
        if self.line is None or self.line.cells is None:
            return
        missing = self.line.cells.missing
        words = S.WL_COPY_SEP.join(missing)
        QGuiApplication.clipboard().setText(words)
        self.say(S.WL_COPIED.format(n=len(missing)))

    def see_inside(self):
        """*See ›*: the words met only inside longer ones, shown under the cells (a second press hides them)."""
        if self.line is None or self.line.cells is None:
            return
        if self.inside.isVisible():
            self.inside.hide()
            return
        self.inside.setText(self._inside_text())
        self.inside.show()

    def _inside_text(self):
        """*See ›*'s lines, the first `SEE_MAX` (one label: a long list is never laid out whole on the window's thread)."""
        inside = self.line.cells.inside
        lines = [S.WL_INSIDE_LINE.format(word=word, longer=longer) for word, longer in inside[:SEE_MAX]]
        if len(inside) > SEE_MAX:
            lines.append(S.WL_INSIDE_MORE.format(n=len(inside) - SEE_MAX))
        return "\n".join(lines)

    # --- telling the others ---------------------------------------------------------------------------------- #
    def _list_moved(self):
        """The list's file moved with the choice unchanged (no write to hear): the level's readout and the bar's chip
        read again."""
        live = getattr(self.page, "live", None)
        if live is not None:
            live._level_moved(now=True)
        read_level = getattr(self.shell, "_read_level", None)
        if read_level is not None:
            read_level()

    def say(self, text):
        if not text:
            return
        self.said.append(text)
        if self.shell is not None and hasattr(self.shell, "bar_line"):
            windows.say_in_bar(self.shell, text)
