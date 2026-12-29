"""*Your words* (W3.3 P10; the window's spec 01 §1.2 n16): the words you know and the Ignore list (the Blacklist is
merged into the Ignore list since Kotoba-WS2), one language at a time — the main window's, followed when idle.

A tab per list, **Known** first (Mado-LT 4, words PROVISIONAL): every word you know, however it became known, newest
first, each with its reading and where it came from (`word_lists.read`), and its ✓ lit — a click on it (or Delete) and
the word is *Still learning* (`word_marks`' "learning", through `Services.mark_words`: the numbers follow), its ○ shown
in place at once; a click on the ○ puts it back (the word's own mark before that write; a word Still learning from
before: Known). The row changes in place, nothing read again. KNOWN-UNMARK: a press never waits — its mark joins the
write under way's next one (a burst of presses: two writes, the numbers following once each); rows picked (Ctrl /
Shift click, Ctrl+A on the rows shown) turn together by one action in one write; a write of many words holds *Undo*. The Ignore tab: the list's words, ✕ on each (Delete on
the current row too; a KnownWord.json entry only after the in-window question, `confirm.ask`). Each tab: a search (a
known word's reading too) and the count; an *Add* field (Enter commits; several words
separated by spaces); *Paste text…*: the text read by the library's own tokenizer in a child process of its own
(`word_lists.find_words`: the tokenizer never loads here; closing the window, hiding the text or a new paste kills it),
each word found a chip to keep or drop — a new word kept, one already known or ignored dropped, one already on the
list shown and fixed — then *Add N words*. A chip adds the word's `Word` (the lemma), shown by its spelling. Every read
and write is `app/services/word_lists.py`'s, on a worker; the window decides nothing. After an add or a ✕ only the rows
that changed are inserted or removed (S19); every row is made again only for a list or language switch, or a read
that changed many rows. A row is made only when the view asks for it (`_Words`, Mado-LT 6): 10,000 known words open,
answer a search and take a ✓ in steps under the Qt guide's 4 ms.
"""
import bisect
import functools
import itertools
import re
import time

from PyQt6.QtCore import QAbstractListModel, QEvent, QModelIndex, QRect, QSortFilterProxyModel, Qt
from PyQt6.QtGui import QBrush, QPalette
from PyQt6.QtWidgets import (QAbstractItemView, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget,
                             QListWidgetItem, QPlainTextEdit, QPushButton, QStyledItemDelegate,
                             QStyleOptionViewItem, QWidget)

from app import scrub
from app.journey_render import _hira
from app.qt import bridge, confirm, style
from app.qt import press as qpress
from app.qt import word_lists_strings as s
from app.qt.windows import SecondaryWindow, say_in_bar, show
from app.services import window_idle, word_lists

WORD = Qt.ItemDataRole.UserRole                           # a row's word, as the list holds it
SOURCE = Qt.ItemDataRole.UserRole + 1                     # where it is held: "list" · "known" · "names" · "learning"
FIND = Qt.ItemDataRole.UserRole + 2                       # what the search looks in: the word, and a known word's reading
KNOWN_ROW = Qt.ItemDataRole.UserRole + 3                  # True on a Known tab's row (its mark ✓ / ○, never ✕)
_SPLIT = re.compile(r"[\s,、，]+")                          # the Add field's words
_REBUILD_OVER = 100                                       # rows changed by one read past which every row is made again
_FACE = {Qt.ItemDataRole.DisplayRole: 0, Qt.ItemDataRole.EditRole: 0, Qt.ItemDataRole.AccessibleTextRole: 0,
         Qt.ItemDataRole.ToolTipRole: 1, FIND: 2}         # the roles `_face` answers: its text, tip and search text
_ROLES = frozenset(_FACE) | {WORD, SOURCE, KNOWN_ROW}     # every role a row answers


class _RemoveDelegate(QStyledItemDelegate):
    """Paints the row's mark at its end — ✕ on a row that can be taken off (not a name); on the Known tab ✓ (known, the
    accent) or ○ (Still learning, violet: `accent-2`, the word card's) — and a click on it calls `on_remove(index)`.
    `not_now()` true (a write under way): every ✕ painted greyed — "not now" (round 8 row 45, IK-4)."""

    def __init__(self, view, on_remove, not_now=lambda: False):
        super().__init__(view)
        self.on_remove = on_remove
        self.not_now = not_now

    def mark_colour(self, option, index=None):
        """The mark's ink: the row's text (✕), the accent (✓), violet (○), or greyed as a greyed button's words are
        (`ink-faint`) while not now — never a ✓ or ○ (KNOWN-UNMARK: a mark's press joins the next write)."""
        source = _known_source(index) if index is not None else None
        if source is None and self.not_now():
            return style.qcolor(style.colours()["ink-faint"])
        if source in s.WORD_LISTS_KNOWN_MARK_INK:
            return style.qcolor(style.colours()[s.WORD_LISTS_KNOWN_MARK_INK[source]])
        return option.palette.color(QPalette.ColorRole.Text)

    def mark_glyph(self, index):
        """The mark painted: ✓ or ○ on a Known tab's row (its word known, or Still learning), ✕ on any other."""
        return s.WORD_LISTS_KNOWN_MARK.get(_known_source(index)) or s.WORD_LISTS_REMOVE_MARK

    def initStyleOption(self, option, index):
        """Qt's own, for the one role a row here paints — its text (Mado-LT 6): the six others Qt's own asks of every row in
        view at every paint (font, alignment, ink, check, icon, background) no row sets, and each is a call into the
        Python model, twice through the proxy."""
        option.index = index
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if text is not None:
            option.features |= QStyleOptionViewItem.ViewItemFeature.HasDisplay
            option.text = text
        option.text = scrub.shown(option.text)             # (Report a problem's picture: a name in a list scrubbed)
        option.backgroundBrush = QBrush()
        option.styleObject = None

    def mark_rect(self, option):
        side = option.rect.height()
        return QRect(option.rect.right() - side, option.rect.top(), side, side)

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if _entry_at(index)[1] == "names":
            return
        painter.save()
        painter.setPen(self.mark_colour(option, index))
        painter.drawText(self.mark_rect(option), Qt.AlignmentFlag.AlignCenter, self.mark_glyph(index))
        painter.restore()

    def editorEvent(self, event, model, option, index):
        if (event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton
                and index.data(SOURCE) != "names" and self.mark_rect(option).contains(event.position().toPoint())):
            self.on_remove(index)
            return True
        return super().editorEvent(event, model, option, index)


class _Words(QAbstractListModel):
    """The list's rows, each made from its entry only when the view asks for it — no item per word (Mado-LT 6: 10,020
    known words were 10,020 items made in one ~130 ms step on the window's thread). It shows the search's rows itself:
    `finds` (each entry's search text, casefolded, made with the read on the worker) scanned on a keystroke, `rows` the
    entries shown (None: every one) — a Qt filter would ask `data()` of every row, here in Python (~14 ms a keystroke
    at 10,000)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries = []                                 # every entry, in order (tuples: word, source, reading, …)
        self.finds = []                                   # each entry's search text, casefolded
        self.needle = ""                                  # the search, casefolded ("": none)
        self.rows = None                                  # the places in `entries` shown, in order (None: every one)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.entries if self.rows is None else self.rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role not in _ROLES:                            # (half a row's paint asks roles no row holds: none made)
            return None
        row = index.row()
        if not index.isValid() or row >= (len(self.entries) if self.rows is None else len(self.rows)):
            return None
        entry = self.entries[row if self.rows is None else self.rows[row]]
        if role == WORD:
            return entry[0]
        if role == SOURCE:
            return entry[1]
        if role == KNOWN_ROW:
            return len(entry) > 3 and entry[3] is not None
        return _face(*entry)[_FACE[role]]

    def flags(self, index):
        return (Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable) if index.isValid() else Qt.ItemFlag.NoItemFlags

    def _matching(self, start, finds):
        return [start + i for i, find in enumerate(finds) if self.needle in find]

    def fill(self, entries, finds):
        """Every row made again: the list as read (a list or language switch, a read that changed many rows)."""
        self.beginResetModel()
        self.entries, self.finds = list(entries), list(finds)
        self.rows = self._matching(0, self.finds) if self.needle else None
        self.endResetModel()

    def search(self, text):
        """The rows whose search text holds `text`, in any case ("": every row): one scan of the search texts."""
        needle = text.casefold()
        if needle != self.needle:
            self.beginResetModel()
            self.needle = needle
            self.rows = self._matching(0, self.finds) if needle else None
            self.endResetModel()

    def splice(self, start, end, entries, finds):
        """Entries [start, end) replaced by `entries` (their search texts `finds`): only the rows of those removed, and
        the new ones inserted where the search shows them (S19)."""
        if self.rows is None:
            if end > start:
                self.beginRemoveRows(QModelIndex(), start, end - 1)
                del self.entries[start:end], self.finds[start:end]
                self.endRemoveRows()
            if entries:
                self.beginInsertRows(QModelIndex(), start, start + len(entries) - 1)
                self.entries[start:start], self.finds[start:start] = entries, finds
                self.endInsertRows()
            return
        a, b = bisect.bisect_left(self.rows, start), bisect.bisect_left(self.rows, end)
        if b > a:
            self.beginRemoveRows(QModelIndex(), a, b - 1)
            del self.rows[a:b]
            self.endRemoveRows()
        self.entries[start:end], self.finds[start:end] = entries, finds   # (the rows shown: the same entries, moved)
        shift = len(entries) - (end - start)
        if shift:
            self.rows[a:] = [r + shift for r in self.rows[a:]]
        new = self._matching(start, finds)
        if new:
            self.beginInsertRows(QModelIndex(), a, a + len(new) - 1)
            self.rows[a:a] = new
            self.endInsertRows()

    def place(self, row):
        """Row `row`'s place in `entries`."""
        return row if self.rows is None else self.rows[row]

    def row_of(self, at):
        """The row showing entry `at` (None: the search hides it)."""
        if self.rows is None:
            return at if 0 <= at < len(self.entries) else None
        row = bisect.bisect_left(self.rows, at)
        return row if row < len(self.rows) and self.rows[row] == at else None

    def set_entries(self, changed):
        """{at: entry} (their search texts unchanged: ✓ / ○ marks): one repaint of the rows shown between the first and
        the last of them — the view paints only the rows in view (one press: its row alone)."""
        rows = []
        for at, entry in changed.items():
            self.entries[at] = entry
            row = self.row_of(at)
            if row is not None:
                rows.append(row)
        if rows:
            self.dataChanged.emit(self.index(min(rows), 0), self.index(max(rows), 0))


def _entry_at(index):
    """The entry `index`'s row shows, read from the list's own model in Python: the paint asks it of every row in view,
    and `index.data()` would go through Qt and back into Python twice (the proxy, then the model) for each role."""
    model = index.model()
    if isinstance(model, QSortFilterProxyModel):
        index, model = model.mapToSource(index), model.sourceModel()
    return model.entries[model.place(index.row())]


def _known_source(index):
    """A Known tab's row: where its word is held ("known" · "learning"); None on any other row."""
    entry = _entry_at(index)
    return entry[1] if len(entry) > 3 and entry[3] is not None else None


class _WordsView(QListView):
    """The list; Delete takes the current word off (never Backspace: it corrects the list's keyboard search)."""

    def __init__(self, parent, on_delete):
        super().__init__(parent)
        self.on_delete = on_delete

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete and self.currentIndex().isValid():
            self.on_delete(self.currentIndex())
            return
        super().keyPressEvent(event)


class WordListsWindow(SecondaryWindow):
    def __init__(self, shell, language=None):
        super().__init__(shell, s.WORD_LISTS_NAME, language)
        self.kind = s.WORD_LISTS_KINDS[0][0]
        self.entries = None                               # the list as last read (None: not read yet)
        self.sentences = ([], [])                         # the Known tab's sentence rows and their search texts
        self.figure = None                                # the Known tab's figure (`Listing.figure`; None: not read)
        self.spelled = {}                                 # a set phrase's key -> its spelling, as its row shows it
        self.list_paints = 0                              # how many times the rows were rebuilt (S19)
        self.candidates = None                            # the chips as last found (None: none asked)
        self._asked = 0                                   # the newest read: an older answer is dropped
        self._finds = 0                                   # the newest find: an older answer is dropped
        self.question = None                              # the open question (a known-words entry's removal)
        self.cleared = {}                                 # Known tab: {word: its mark before} made Still learning here
        # KNOWN-UNMARK: a ✓ / ○ press never waits — {word: (the row's mark wanted, the row as last written)} waits in
        # `pending` and goes in the next write; `sent` is the write under way (one at a time); `batch` the last write
        # of many words, for its Undo: [(word, the row's mark it puts back)]
        self.pending, self.sent, self.batch = {}, None, None
        self.asked = None                                 # `pending`'s number in `hand_marks` (`_hold`)
        self.writes = 0                                   # the mark writes made (a burst of presses: at most two)
        self._listing = 0                                 # a list write (Add, ✕) under way: marks wait for it
        self._places = {}                                 # {word: its place in `entries`}, made with the read
        self._turned = {}                                 # Known: {word: its row's mark} turned since the newest read
        #                                                   that left with no mark write out (`_still_wanted`)
        pasting = self._pasting = [None]                  # the paste whose child is running (`word_lists.Paste`)
        self.destroyed.connect(lambda *_a: pasting[0] is not None and pasting[0].cancel())   # gone with its main window

        self.kinds = QWidget(self)                        # one of the two lists, as the main window's tabs are
        self.kinds.setAccessibleName(s.WORD_LISTS_KINDS_NAME)
        row = QHBoxLayout(self.kinds)
        row.setContentsMargins(0, 0, 0, 0)
        self.kind_group = QButtonGroup(self.kinds)
        self.kind_group.setExclusive(True)
        self.kind_buttons = {}
        for kind, label, tip in s.WORD_LISTS_KINDS:
            b = QPushButton(label, self.kinds)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setAccessibleName(label)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.clicked.connect(lambda _c=False, k=kind: self.show_kind(k))
            self.kind_group.addButton(b)
            self.kind_buttons[kind] = b
            row.addWidget(b)
        row.addStretch(1)
        self.kind_buttons[self.kind].setChecked(True)
        self.body.addWidget(self.kinds)

        row = QHBoxLayout()
        self.search = QLineEdit(self)
        self.search.setPlaceholderText(s.WORD_LISTS_SEARCH)
        self.search.setAccessibleName(s.WORD_LISTS_SEARCH_NAME)
        self.search.textChanged.connect(self._filter)
        row.addWidget(self.search, 1)
        self.count = QLabel(self)
        self.count.setObjectName("windowline")
        self.count.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.count)
        # KNOWN-COUNT: the sentences an "Also read" field synced are no words — folded under ⁂, shown in the list
        # only when it is opened (PROVISIONAL)
        self.fold = self._button(s.WORD_LISTS_SENTENCES.format(n=0), s.WORD_LISTS_SENTENCES_TIP, self._toggle_sentences,
                                 row)
        self.fold.setCheckable(True)
        self.fold.setVisible(False)
        self.body.addLayout(row)

        self.model = _Words(self)                         # every entry; it shows the search's rows itself
        # A Qt proxy in front of it, never filtering: the view lays out every row by asking `index()` of each, which a
        # Python model answers through Python (~20 ms at 10,000 rows); the proxy answers from its own table, in C++.
        self.shown = QSortFilterProxyModel(self)
        self.shown.setSourceModel(self.model)
        self.list = _WordsView(self, self._delete_index)
        self.list.setModel(self.shown)
        self.list.setObjectName("windowlist")
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.list.setUniformItemSizes(True)
        self.list.setToolTip(s.WORD_LISTS_LIST_TIPS[self.kind])
        self.list.setAccessibleName(s.WORD_LISTS_LIST_NAME)
        self.list.setItemDelegate(_RemoveDelegate(self.list, self._remove_index, self.busy))
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)    # (Known: many picked at once)
        self.list.selectionModel().selectionChanged.connect(lambda *_a: self._picked_changed())
        self.list.selectionModel().currentChanged.connect(lambda *_a: self._picked_changed())
        self.body.addWidget(self.list, 1)

        row = QHBoxLayout()                               # Known: the picked words' one action, and a batch's Undo
        self.picked_button = self._button(s.WORD_LISTS_PICKED_LEARNING.format(n=0), s.WORD_LISTS_PICKED_TIP,
                                          self.mark_picked, row)
        self.undo_button = self._button(s.WORD_LISTS_UNDO, s.WORD_LISTS_UNDO_TIP.format(n=0), self.undo_batch, row)
        row.addStretch(1)
        self.picked_button.setVisible(False)
        self.undo_button.setVisible(False)
        self.body.addLayout(row)

        row = QHBoxLayout()
        self.add_field = QLineEdit(self)
        self.add_field.setPlaceholderText(s.WORD_LISTS_ADD_FIELD)
        self.add_field.setAccessibleName(s.WORD_LISTS_ADD_FIELD_NAME)
        self.add_field.setToolTip(s.WORD_LISTS_ADD_FIELD_TIP)
        self.add_field.returnPressed.connect(self.add_typed)
        row.addWidget(self.add_field, 1)
        self.add_button = qpress.room(self._button(s.WORD_LISTS_ADD, s.WORD_LISTS_ADD_TIP, self.add_typed, row))
        self.paste_button = self._button(s.WORD_LISTS_PASTE, s.WORD_LISTS_PASTE_TIP, self._toggle_paste, row)
        self.paste_button.setCheckable(True)
        self.loans_button = self._button(s.WORD_LISTS_LOANS, s.WORD_LISTS_LOANS_TIP, self._toggle_loans, row)
        self.loans_button.setCheckable(True)              # (YARDSTICK: Japanese only, `_loans_shown`)
        self.body.addLayout(row)

        self.text = QPlainTextEdit(self)
        self.text.setPlaceholderText(s.WORD_LISTS_TEXT_HINT)
        self.text.setAccessibleName(s.WORD_LISTS_TEXT_NAME)
        self.text.setTabChangesFocus(True)
        self.text.setVisible(False)
        self.body.addWidget(self.text)
        row = QHBoxLayout()
        self.find_button = self._button(s.WORD_LISTS_FIND, s.WORD_LISTS_FIND_TIP, self.find, row)
        row.addStretch(1)
        self.add_kept_button = self._button(s.WORD_LISTS_ADD_KEPT.format(n=0), s.WORD_LISTS_ADD_KEPT_TIP,
                                            self.add_kept, row, "primary")
        self.find_button.setVisible(False)
        self.add_kept_button.setVisible(False)
        self.chips = QListWidget(self)
        self.chips.setObjectName("windowlist")
        self.chips.setFlow(QListView.Flow.LeftToRight)
        self.chips.setWrapping(True)
        self.chips.setResizeMode(QListView.ResizeMode.Adjust)
        self.chips.setSpacing(4)
        self.chips.setToolTip(s.WORD_LISTS_CHIPS_TIP)
        self.chips.setAccessibleName(s.WORD_LISTS_CHIPS_NAME)
        self.chips.itemChanged.connect(lambda _item: self._kept_changed())
        self.chips.setVisible(False)
        self.body.addWidget(self.chips)
        self.body.addLayout(row)

        # *Loanwords…* (YARDSTICK, SPEC § 2.3): the library's katakana loanwords as chips — the easy ones kept, the
        # tricky ones (made in Japan, another source language) dropped — marked known in one press; the window's
        # *Undo* takes that press back (`undo_marks`). Read by `jlpt.read_loans` on a worker; nothing marked before it.
        self.loans = None                                 # [jlpt.Loan] as last read (None: not read)
        self.loans_undo = None                            # (language, undo id, n): the last loanword press, for Undo
        self._loans_asked = 0
        self._list_room = 0                               # the list's height when a sheet was first asked for (`_grow`)
        self.loan_chips = QListWidget(self)
        self.loan_chips.setObjectName("windowlist")
        self.loan_chips.setFlow(QListView.Flow.LeftToRight)
        self.loan_chips.setWrapping(True)
        self.loan_chips.setResizeMode(QListView.ResizeMode.Adjust)
        self.loan_chips.setSpacing(4)
        self.loan_chips.setToolTip(s.WORD_LISTS_LOANS_CHIPS_TIP)
        self.loan_chips.setAccessibleName(s.WORD_LISTS_LOANS_NAME)
        self.loan_chips.itemChanged.connect(lambda _item: self._loans_kept_changed())
        self.loan_chips.setVisible(False)
        self.body.addWidget(self.loan_chips)
        row = QHBoxLayout()
        row.addStretch(1)
        self.loans_mark = qpress.room(self._button(s.WORD_LISTS_LOANS_MARK.format(n=0), s.WORD_LISTS_LOANS_MARK_TIP,
                                                   self.mark_loans, row, "primary"))
        self.loans_mark.setVisible(False)
        self.body.addLayout(row)
        self._loans_shown()
        self.read()

    def _button(self, label, tip, slot, row, kind=None):
        b = QPushButton(label, self)
        b.setToolTip(tip)
        b.setAccessibleName(label)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        if kind:
            b.setProperty("kind", kind)
        b.clicked.connect(lambda _c=False: slot())
        row.addWidget(b)
        return b

    # --- reading ---------------------------------------------------------------------------------------------- #
    def read(self, then_say=None):
        self._asked += 1
        if self.sent is None and not self.pending:
            self._turned = {}                             # (every mark written before this read: the file has them)
        asked, kind, language = self._asked, self.kind, self.language
        if self.entries is None:
            self.say(s.WORD_LISTS_READING)
        bridge.run_in_worker(_read, kind, language,
                             then=self.alive(lambda got: self._show(asked, got[0], then_say, got[1:])),
                             failed=self.alive(lambda info: self.say(s.WORD_LISTS_READ_FAILED.format(why=info[0]))))

    def _show(self, asked, listing, line=None, made=None):
        """`made`: the entries as tuples and their search texts, made with the read on the worker (`_read`)."""
        if asked != self._asked:
            return                                        # read for a list or a language the window has left
        entries, finds = made[:2] if made else _made(listing)
        self.sentences = tuple(made[2:4]) if made and len(made) > 3 else _made(listing, sentences=True)
        by_word = made[4] if made and len(made) > 4 else _made_by_word(entries, self.sentences[0])
        self.figure = listing.figure
        if self.fold.isChecked() and self.sentences[0]:
            entries, finds = entries + self.sentences[0], finds + self.sentences[1]
        self._fold_shown()
        entries = self._still_wanted(entries)
        if entries != self.entries:                       # touched only when the words changed (S19)
            self._update_rows(entries, finds)
            self.entries = entries
            self.list_paints += 1
        self._places, self.spelled = by_word
        self._count()
        lines = [line] if line else []
        if listing.error:
            lines.append(listing.error)
        elif not entries and not line:
            lines.append(s.WORD_LISTS_EMPTY)
        self.say(" · ".join(lines))
        self._picked_changed()

    def _still_wanted(self, entries):
        """A Known read that answers the file as it was before rows were turned (pressed, put back, waiting or written
        meanwhile): those rows as the window shows them, never dropped — the read after an *Add* keeps its words (one
        pass, only then)."""
        wanted = self._turned
        if not wanted or self.kind != word_lists.KNOWN:
            return entries
        return [(e[0], wanted[e[0]]) + tuple(e[2:]) if e[0] in wanted and e[1] in s.WORD_LISTS_KNOWN_MARK else e
                for e in entries]

    def _update_rows(self, entries, finds):
        """The model brought to `entries` (their search texts `finds`) from `self.entries` (the rows it holds): the run
        of rows that differs, past the common start and end, removed and the new ones inserted — an add's rows, a ✕'s
        row. Every row made again for a first read (a list or language switch) or a read that changed more than
        `_REBUILD_OVER` rows."""
        old = self.entries
        if old is not None:
            start, n = 0, min(len(old), len(entries))
            while start < n and old[start] == entries[start]:
                start += 1
            end_old, end_new = len(old), len(entries)
            while end_old > start and end_new > start and old[end_old - 1] == entries[end_new - 1]:
                end_old -= 1
                end_new -= 1
            if (end_old - start) + (end_new - start) <= _REBUILD_OVER:
                self.model.splice(start, end_old, entries[start:end_new], finds[start:end_new])
                return
        self.model.fill(entries, finds)

    def _count(self):
        n, shown = len(self.model.entries), self.model.rowCount()
        if self.kind == word_lists.KNOWN and self.figure is not None and shown == n and not self.fold.isChecked():
            n = shown = self.figure                       # the known words as every figure counts them (KNOWN-COUNT)
        text = (s.WORD_LISTS_COUNT_SHOWN.format(shown=shown, n=n) if shown != n
                else s.WORD_LISTS_COUNT_ONE if n == 1 else s.WORD_LISTS_COUNT.format(n=n))
        if self.count.text() != text:
            self.count.setText(text)

    def _fold_shown(self):
        """The ⁂ fold: on the Known tab while it holds sentences, its count and tip."""
        n = word_lists.sentence_count(self.sentences[0]) if self.kind == word_lists.KNOWN else 0
        self.fold.setVisible(n > 0)
        if n:
            label = s.WORD_LISTS_SENTENCES.format(n=n)
            if self.fold.text() != label:
                self.fold.setText(label)
                self.fold.setAccessibleName(label)

    def _toggle_sentences(self):
        """⁂ pressed: the sentence rows shown at the list's end, or folded away again — no read (they came with it)."""
        if self.entries is None or self.kind != word_lists.KNOWN:
            return
        folded = set(self.sentences[0])
        words = [e for e in self.entries if e not in folded]
        finds = [_find(*e).casefold() for e in words]
        if self.fold.isChecked():
            words, finds = words + self.sentences[0], finds + self.sentences[1]
        self._update_rows(words, finds)
        self.entries = words
        self._count()
        self._picked_changed()

    def _filter(self, text):
        """The search's rows shown; the current word stays current while the search still shows it."""
        current = self.shown.mapToSource(self.list.currentIndex())
        at = self.model.place(current.row()) if current.isValid() else None
        self.model.search(text.strip())
        row = self.model.row_of(at) if at is not None else None
        if row is not None:
            self.list.setCurrentIndex(self.shown.mapFromSource(self.model.index(row, 0)))
        self._count()
        self._picked_changed()                            # (the picks go with the reset, never a signal: their action)

    def show_kind(self, kind):
        """The words you know (`known`) or the Ignore list (`ignore`), read on a worker."""
        if not self.kind_buttons[kind].isChecked():
            self.kind_buttons[kind].setChecked(True)
        if kind == self.kind:
            return
        self._drop_question()
        self.kind = kind
        self.list.setToolTip(s.WORD_LISTS_LIST_TIPS[kind])
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection if kind == word_lists.KNOWN
                                   else QAbstractItemView.SelectionMode.SingleSelection)
        self.batch = None                                 # (its Undo is the Known tab's, for the rows it showed)
        self.entries = None
        self.sentences, self.figure = ([], []), None
        self.fold.setChecked(False)
        self._fold_shown()
        self.model.fill([], [])
        self._count()
        self._picked_changed()
        self.read()
        if self.candidates is not None:                   # the chips' marks name the list: asked again for this one
            self.find()

    def language_changed(self, language):
        self._drop_question()
        self._stop_paste()
        self.cleared, self.pending, self.batch, self._turned = {}, {}, None, {}   # (the switch waits for every
        #                                                                           write: none waits now)
        self.loans, self.loans_undo = None, None
        self.entries = None
        self.model.fill([], [])
        self._picked_changed()
        self._clear_chips()
        self._loans_shown()
        self.read()

    # --- writing ---------------------------------------------------------------------------------------------- #
    def _delete_index(self, index):
        """Delete on the list: the picked rows' action on the Known tab when more than one is picked, else the current
        row's mark."""
        if index.data(KNOWN_ROW) and self.question is None and sum(
                r.height() for r in self.list.selectionModel().selection()) > 1:
            self.mark_picked()
        else:
            self._remove_index(index)

    def _remove_index(self, index):
        if self.question is not None:
            return
        word, source = index.data(WORD), index.data(SOURCE)
        if word and index.data(KNOWN_ROW):
            self.mark_known_row(word)                     # (never "not now": it joins the next write)
        elif self.busy():
            return
        elif word and source == "list":
            self.remove(word, source)
        elif word and source == "known":
            self.ask_remove_known(word)

    def ask_remove_known(self, word):
        """A KnownWord.json entry can't come back from here (an add goes on the list): asked first, in the window."""
        kind, language = self.kind, self.language

        def answered(yes):
            self.question = None
            if yes and (kind, language) == (self.kind, self.language):
                self.remove(word, "known")
        self.question = confirm.ask(self, s.WORD_LISTS_KNOWN_REMOVE.format(word=self.spelled.get(word, word)),
                                    s.WORD_LISTS_KNOWN_REMOVE_BODY,
                                    s.WORD_LISTS_KNOWN_REMOVE_YES, s.WORD_LISTS_KNOWN_REMOVE_YES_TIP,
                                    default_no=True, danger=True, on_answer=answered)
        return self.question

    def _drop_question(self):
        """The question no longer stands (the window shows another list or language): dropped, never answered."""
        if self.question is not None:
            self.question.drop()
            self.question = None

    def remove(self, word, source="list"):
        self._write(False, [word], source)

    # --- the Known tab's ✓: Still learning, and back (Mado-LT 4); never waiting, many at once (KNOWN-UNMARK) ------- #
    def mark_known_row(self, word):
        """`word`'s ✓ (or ○) on the Known tab: its row turned at once — a known word Still learning, a Still learning
        one known again — and its mark joins the next write (`_turn`): never a wait for the write under way."""
        at = self._row_of(word)
        if at is not None and getattr(self.shell, "services", None) is not None:
            self._turn({at: "learning" if self.entries[at][1] == "known" else "known"})

    def mark_picked(self):
        """The rows picked (Ctrl / Shift click, Ctrl+A on the rows shown): each known one Still learning — or, when the
        current row is Still learning, each Still learning one known again — at once, in one write."""
        if self.kind != word_lists.KNOWN or not self.entries or getattr(self.shell, "services", None) is None:
            return
        after, changes = self._picked_after(), {}
        for picked in self.list.selectionModel().selection():
            for row in range(picked.top(), picked.bottom() + 1):     # (the proxy's rows are the model's: it never
                at = self.model.place(row)                            # filters or sorts)
                if self.entries[at][1] != after:
                    changes[at] = after
        self._turn(changes)

    def undo_batch(self):
        """*Undo*: the last write of many words put back as one — each row turned back at once, in one write. After a
        loanword press: that press (`undo_marks`), whatever was marked since by another window."""
        if self.loans_undo is not None:
            self._undo_loans()
            return
        batch, self.batch = self.batch, None
        changes = {}
        for word, back in batch or ():
            at = self._row_of(word)
            if at is not None:
                changes[at] = back
        self._turn(changes)
        self._picked_changed()

    def _turn(self, changes):
        """{at: the row's mark wanted, "learning" or "known"}: those rows turned at once (one repaint), each word's mark
        waiting in `pending` for the next write — sent now when none is under way. A word turned back before its write
        went has nothing left to write."""
        rows = {}
        for at, after in changes.items():
            entry = self.entries[at]
            if entry[1] == after or entry[1] not in s.WORD_LISTS_KNOWN_MARK:
                continue
            word = entry[0]
            held = self.pending.get(word)
            written = held[1] if held else entry
            if written[1] == after:
                del self.pending[word]                    # pressed back before it was written: nothing to write
            else:
                self.pending[word] = (after, written)
            rows[at] = (word, after) + tuple(entry[2:])
        if not rows:
            return
        self._set_rows(rows)                              # (a read on its way keeps them: `_still_wanted`)
        self._send()
        self._picked_changed()

    def _marks_of(self, pending):
        """What writes `pending`: a word made Still learning here goes back to its mark before (its ○: that word alone,
        never its whole write); one Still learning from before is marked Known."""
        return [(word, "learning" if after == "learning" else self.cleared.get(word, "known") if word in self.cleared
                 else "known") for word, (after, _written) in pending.items()]

    def _hold(self):
        """The marks waiting, kept until they are written (`hand_marks`): a close in between loses none."""
        services = getattr(self.shell, "services", None)
        if services is not None:
            self.asked = services.hand_marks.asked(self.language, self._marks_of(self.pending), instead=self.asked)

    def _send(self):
        """The marks waiting, written in one `mark_words` on a worker (the numbers follow once) — when no write is under
        way; else they go when it answers."""
        services = getattr(self.shell, "services", None)
        self._hold()
        if self.sent is not None or self._listing or not self.pending or services is None:
            return
        sent, self.pending = self.pending, {}
        asked, self.asked = self.asked, None
        marks = self._marks_of(sent)
        language = self.language
        if self.gone:                                     # closed while they waited: written all the same, the bar says
            shell, spelled = self.shell, self.spelled     # what was done (nothing left to paint)
            bridge.run_in_worker(services.mark_asked, asked, language, marks,
                                 then=lambda result: say_in_bar(shell, _marked_line(*_answer(result), sent, spelled)),
                                 failed=lambda info: say_in_bar(shell, _marked_line(*_answer(info[0]), sent, spelled)),
                                 tier=window_idle.T1)
            return
        self.sent = sent
        self.writes += 1
        self.begin_write()
        if qpress.run(None, "words:learning", services.mark_asked, asked, language, marks, win=self,
                      then=lambda result: self._marked(language, sent, result),
                      failed=lambda info: self._marked(language, sent, info[0])) is None:
            self.sent, self.pending, self.asked = None, {**sent, **self.pending}, asked   # (nothing started: they go
            #                                                                               with the next)
            self.end_write()
        self._writing()

    def _marked(self, language, sent, result):
        """A write of marks answered: each row kept (a word made Still learning keeps its mark before, for its ○) or
        put back with why; the marks pressed meanwhile go now; a write of many words holds its *Undo*."""
        error, done = _answer(result)
        self.sent = None
        line = _marked_line(error, done, sent, self.spelled)
        if self.gone:                                     # the window closed meanwhile: the bar says what was done
            say_in_bar(self.shell, line)
            self._send()                                  # (and the marks pressed meanwhile still go)
            return
        mine = language == self.language
        rows = {}
        for word, (after, written) in sent.items():
            now = written if error else (word, after) + tuple(written[2:])
            if mine and not error:
                if word in done and after == "learning":
                    self.cleared[word] = done[word][1]
                else:
                    self.cleared.pop(word, None)          # known again, or already as the row says
            held = self.pending.get(word)
            if held is None:
                rows[word] = now
            elif held[0] == now[1]:
                del self.pending[word]                    # pressed back meanwhile, and this write refused: as it is
            else:
                self.pending[word] = (held[0], now)
        if mine and done:
            self.batch = ([(word, "learning" if got[1] == "learning" else "known") for word, got in done.items()]
                          if len(done) > 1 else None)     # (one word: its ○ is its Undo)
            self.loans_undo = None                        # (the Undo is the last write's)
        self._send()                                      # (before this one ends: a language switch waits for them)
        self.end_write(line)
        self._writing()
        if mine and self.kind == word_lists.KNOWN and self.entries is not None:
            changed = {}
            for word, entry in rows.items():
                at = self._row_of(word)
                if at is not None and self.entries[at] != entry:
                    changed[at] = entry                   # refused: the row as it was
            self._set_rows(changed)
        self._picked_changed()
        self.say(line)

    def _picked_after(self):
        """What the picked rows' action makes them: the current row's word decides (known: Still learning)."""
        index = self.list.currentIndex()
        if not index.isValid() or not self.list.selectionModel().isSelected(index):
            picked = self.list.selectionModel().selection()
            index = self.shown.index(picked[0].top(), 0) if len(picked) else index
        return "learning" if not index.isValid() or _entry_at(index)[1] == "known" else "known"

    def _picked_changed(self):
        """The Known tab's action for the rows picked (their count; `_picked_after` its label) and the *Undo* of a write
        of many words: each shown only while it can act, its words changed only when they change (S19)."""
        known = self.kind == word_lists.KNOWN and bool(self.entries)
        n = sum(r.height() for r in self.list.selectionModel().selection()) if known else 0
        if n:
            label = (s.WORD_LISTS_PICKED_LEARNING if self._picked_after() == "learning"
                     else s.WORD_LISTS_PICKED_KNOWN).format(n=n)
            if self.picked_button.text() != label:
                self.picked_button.setText(label)
                self.picked_button.setAccessibleName(label)
        if self.picked_button.isVisible() != bool(n):
            self.picked_button.setVisible(bool(n))
        undo = (known and bool(self.batch)) or self.loans_undo is not None
        if undo:
            tip = s.WORD_LISTS_UNDO_TIP.format(n=self.loans_undo[2] if self.loans_undo is not None else len(self.batch))
            if self.undo_button.toolTip() != tip:
                self.undo_button.setToolTip(tip)
        if self.undo_button.isVisible() != undo:
            self.undo_button.setVisible(undo)

    def _row_of(self, word):
        """The row of `word` in the list shown now (None: not there), by the read's own map (`_made_by_word`): a press
        never walks the list — but for a word it isn't true of now (a sentence folded away, or one marked and kept)."""
        entries, at = self.entries or (), self._places.get(word)
        if at is None or (at < len(entries) and entries[at][0] == word):
            return at if entries else None
        return next((i for i, entry in enumerate(entries) if entry[0] == word), None)

    def _set_rows(self, rows):
        """{at: entry}: those entries changed, their rows alone painted again (S19)."""
        for at, entry in rows.items():
            self.entries[at] = entry
            self._turned[entry[0]] = entry[1]
        self.model.set_entries(rows)

    def add_typed(self):
        words = [w for w in _SPLIT.split(self.add_field.text()) if w]
        if words and not self.busy():
            self.add_field.clear()
            self._write(True, words, control=self.add_button)

    def add_kept(self):
        words = [w for w, on in self.kept()]
        if words and not self.busy():
            self._clear_chips()
            self._write(True, words)

    def _write(self, adding, words, source=None, control=None):
        """`word_lists.add` (`adding`) or `.remove` of `words` on a worker; then the list is read again with the
        write's line. Round 8 row 45: `control`'s arc (*Add*), or the window's corner arc (a row's ✕, *Add N kept*,
        whose chips go as it is pressed), painted before the worker — never greyed; one write at a time."""
        if self.busy():
            return
        kind, language = self.kind, self.language
        write = word_lists.add if adding else word_lists.remove
        args = (kind, language, list(words)) + (() if adding else (source,))
        follow = getattr(getattr(self.shell, "services", None), "words_marked", None)

        @functools.wraps(write)
        def fn(*a):                                       # (the worker) Known / Ignore: the window's numbers follow
            change = write(*a)
            if follow is not None and change.done and kind in ("ignore", word_lists.KNOWN):
                follow(language)
            return change
        self.begin_write()
        self._listing += 1                                # (marks pressed meanwhile wait for it: `_written`)
        if qpress.run(control, "words:write", fn, *args, win=self,
                      then=lambda change: self._written(kind, language, _line(change, adding, self.spelled)),
                      failed=lambda info: self._written(kind, language,
                                                        s.WORD_LISTS_WRITE_FAILED.format(why=info[0]))) is None:
            self._listing -= 1
            self.end_write()                              # (one under way: the window was busy, nothing started)
        self._writing()

    def _writing(self):
        """While a write is under way the list's other controls are greyed — "not now" (IK-4, as the frequency lists'
        Add / Remove and Koe's Save / Remove): every row's ✕ (and Delete), *Add* and its field, *Add N kept*; the
        pressed one keeps its look and its arc (*Add*)."""
        add = not self.busy() or qpress.mark(self.add_button) is not None
        for w in (self.add_button, self.add_field):
            if w.isEnabled() != add:
                w.setEnabled(add)
        self.list.viewport().update()                     # the ✕ marks greyed, or back
        self._kept_changed()

    def _written(self, kind, language, line):
        self._listing -= 1
        if self.gone:                                     # the window closed meanwhile: the bar says what was done
            if line:
                say_in_bar(self.shell, line)
            self._send()                                  # (and the marks pressed meanwhile still go)
            return
        self._send()                                      # marks pressed meanwhile (before this ends: a language
        self.end_write(line)                              # switch waits for them too)
        self._writing()                                   # (after: no write under way, every control back)
        if (kind, language) == (self.kind, self.language):
            self.read(then_say=line)

    # --- pasted text -> chips --------------------------------------------------------------------------------- #
    def _toggle_paste(self):
        on = self.paste_button.isChecked()
        if on:
            self._sheet_asked()
        else:
            self._stop_paste()                            # hidden: the text isn't being read any more
        for w in (self.text, self.find_button):
            w.setVisible(on)
        self.chips.setVisible(on and bool(self.candidates))
        self.add_kept_button.setVisible(on and bool(self.candidates))
        self._grow()
        if on:
            self.text.setFocus(Qt.FocusReason.OtherFocusReason)

    def find(self):
        text = self.text.toPlainText()
        if not text.strip():
            return
        self._stop_paste()                                # an older paste's child: killed, its answer dropped
        self._finds += 1
        asked, kind, language = self._finds, self.kind, self.language
        paste = self._pasting[0] = word_lists.Paste()
        self.say(s.WORD_LISTS_FINDING)
        bridge.run_in_worker(word_lists.find_words, text, language, kind, paste,
                             then=self.alive(lambda found: self._found(asked, language, found)),
                             failed=self.alive(lambda info: self._find_failed(asked, info)))

    def _stop_paste(self):
        """The running paste's child killed (none: nothing); its answer is dropped."""
        paste, self._pasting[0] = self._pasting[0], None
        if paste is not None:
            paste.cancel()

    def _find_failed(self, asked, info):
        """The paste's child failed or timed out: said, the chips as they were. A cancelled one says nothing."""
        if asked != self._finds:
            return                                        # asked again since: the newer paste speaks
        self._pasting[0] = None
        if isinstance(info[0], word_lists.Cancelled):
            if self.status.text() == s.WORD_LISTS_FINDING:
                self.say("")
            return
        self.say(s.WORD_LISTS_FIND_FAILED.format(why=info[0]))

    def _found(self, asked, language, found):
        if language != self.language or asked != self._finds:
            return                                        # found for a language the window left, or asked again
        self._pasting[0] = None
        self.say("" if found else s.WORD_LISTS_FOUND_NONE)
        self.candidates = list(found)
        self.chips.blockSignals(True)                     # the marks, loaded: not a keep or drop
        self.chips.clear()
        for c in self.candidates:
            item = QListWidgetItem(c.spelling)
            item.setData(WORD, c.word)
            item.setToolTip(s.WORD_LISTS_CHIP[c.status].format(spelling=c.spelling))
            if c.status == "listed":
                item.setFlags(Qt.ItemFlag.ItemIsSelectable)           # shown, fixed: it is on the list already
                item.setCheckState(Qt.CheckState.Checked)
            else:
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                              | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if c.status == "new" else Qt.CheckState.Unchecked)
            self.chips.addItem(item)
        self.chips.blockSignals(False)
        on = self.paste_button.isChecked()
        self.chips.setVisible(on and bool(self.candidates))
        self.add_kept_button.setVisible(on and bool(self.candidates))
        self._grow()
        self._kept_changed()

    def kept(self):
        """The chips that would be added: [(word, True)], in the text's order."""
        out = []
        for i in range(self.chips.count()):
            item = self.chips.item(i)
            if item.flags() & Qt.ItemFlag.ItemIsEnabled and item.checkState() == Qt.CheckState.Checked:
                out.append((item.data(WORD), True))
        return out

    def _kept_changed(self):
        n = len(self.kept())
        self.add_kept_button.setText(s.WORD_LISTS_ADD_KEPT_ONE if n == 1 else s.WORD_LISTS_ADD_KEPT.format(n=n))
        self.add_kept_button.setAccessibleName(self.add_kept_button.text())
        self.add_kept_button.setEnabled(n > 0 and not self.busy())

    def closeEvent(self, event):
        super().closeEvent(event)
        if self.gone:
            self._stop_paste()                            # closed mid-paste: its child killed

    # --- loanwords (YARDSTICK) --------------------------------------------------------------------------------- #
    def _loans_shown(self):
        """*Loanwords…* only for Japanese (Chinese writes loanwords in characters: nothing to wave through)."""
        ja = self.language == "ja"
        self.loans_button.setVisible(ja)
        if not ja and self.loans_button.isChecked():
            self.loans_button.setChecked(False)
        self._toggle_loans(read=False)

    def _toggle_loans(self, read=True):
        on = self.loans_button.isChecked()
        if on and read:
            self._sheet_asked()
        self.loan_chips.setVisible(on and bool(self.loans))
        self.loans_mark.setVisible(on and bool(self.loans))
        self._grow()
        if on and read:
            self.read_loans()

    def _sheet_asked(self):
        """A sheet's press: the list's height now is the room it keeps while a sheet shows (`_grow`). Taken once: a sheet
        closed and opened again finds the window grown already, and never grows it again. Not while maximised: a room
        that size would grow the window to the screen's bottom once the learner sets it back."""
        if not self._list_room and self.isVisible() and not (self.isMaximized() or self.isFullScreen()):
            self.layout().activate()                      # (laid out first: a hidden line's room is the list's)
            self._list_room = self.list.height()

    def _grow(self):
        """A sheet shown (the loanwords' or the pasted text's chips): the window grows to hold it, up to the screen's room
        below it, so the word list keeps its rows (s6's shot at 150 %: squeezed to three) — the rows it had, not only
        its own hint's: a window opened while *Reading…* showed, or made taller, gave the list more (FLAKE-YARDSTICK:
        GitHub's 218 px back to 192). It never shrinks back (as *Library folders* and Sources grow)."""
        if not self.isVisible():
            return
        self.layout().activate()
        above_hint = max(0, self._list_room - self.list.sizeHint().height())
        need = self.layout().sizeHint().height() + above_hint - self.height()
        screen = self.screen()
        room = screen.availableGeometry().bottom() - self.frameGeometry().bottom() if screen is not None else need
        grow = min(need, room)
        if grow > 0:
            self.resize(self.width(), self.height() + grow)

    def read_loans(self):
        """The library's loanwords read on a worker (`jlpt.read_loans`); an older answer is dropped."""
        from app import jlpt
        self._loans_asked += 1
        asked, language = self._loans_asked, self.language
        self.say(s.WORD_LISTS_LOANS_READING)
        bridge.run_in_worker(jlpt.read_loans, language,
                             then=self.alive(lambda got: self._loans_read(asked, language, got)),
                             failed=self.alive(lambda info: self._loans_read(asked, language, None)))

    def _loans_read(self, asked, language, got):
        if asked != self._loans_asked or language != self.language:
            return                                        # asked again since, or the window left that language
        self.loans = list(got or ())
        self.say(s.WORD_LISTS_LOANS_UNREAD if got is None else "" if self.loans else s.WORD_LISTS_LOANS_NONE)
        self.loan_chips.blockSignals(True)                # the marks, loaded: not a keep or drop
        self.loan_chips.clear()
        for loan in self.loans:
            item = QListWidgetItem(loan.word)
            item.setData(WORD, loan.word)
            item.setToolTip(s.WORD_LISTS_LOAN[loan.kind].format(word=loan.word, uses=loan.uses))
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if loan.kind == "easy" else Qt.CheckState.Unchecked)
            self.loan_chips.addItem(item)
        self.loan_chips.blockSignals(False)
        self._toggle_loans(read=False)
        self._loans_kept_changed()

    def loans_kept(self):
        """The loanwords the press would mark known, most used first."""
        return [self.loan_chips.item(i).data(WORD) for i in range(self.loan_chips.count())
                if self.loan_chips.item(i).checkState() == Qt.CheckState.Checked]

    def _loans_kept_changed(self):
        n = len(self.loans_kept())
        label = s.WORD_LISTS_LOANS_MARK_ONE if n == 1 else s.WORD_LISTS_LOANS_MARK.format(n=n)
        if self.loans_mark.text() != label:
            self.loans_mark.setText(label)
            self.loans_mark.setAccessibleName(label)
        self.loans_mark.setEnabled(n > 0)

    def mark_loans(self):
        """The kept loanwords marked known in one write (`Services.mark_words`: the list's own Known mark, its dated
        copy of KnownWord.json first); the window's *Undo* takes this press back."""
        services = getattr(self.shell, "services", None)
        words = self.loans_kept()
        if not words or services is None:
            return
        language, marks = self.language, [(w, "known") for w in words]
        asked = services.hand_marks.asked(language, marks)
        self.begin_write()
        if qpress.run(self.loans_mark, "words:loans", services.mark_asked, asked, language, marks,
                      win=self, then=lambda result: self._loans_marked(language, result),
                      failed=lambda info: self._loans_marked(language, info[0])) is None:
            services.hand_marks.asked(language, (), instead=asked)     # (the press under way writes them)
            self.end_write()

    def _loans_marked(self, language, result):
        error, done = _answer(result)
        line = (s.WORD_LISTS_WRITE_FAILED.format(why=error) if error
                else s.WORD_LISTS_LOANS_DONE.format(n=len(done)))
        self.end_write(line)
        if self.gone:
            say_in_bar(self.shell, line)
            return
        undo_id = getattr(result, "undo_id", None)
        if done and undo_id is not None and language == self.language:
            self.loans_undo, self.batch = (language, undo_id, len(done)), None
        self.say(line)
        if done and language == self.language:
            self.read()                                   # the words now known (the Known tab), and the sheet again
            if self.loans_button.isChecked():
                self.read_loans()
        self._picked_changed()

    def _undo_loans(self):
        services = getattr(self.shell, "services", None)
        held, self.loans_undo = self.loans_undo, None
        if services is None or held is None:
            return
        language, undo_id, _n = held
        self.begin_write()
        if qpress.run(None, "words:loans-undo", services.undo_marks, language, undo_id, win=self,
                      then=lambda result: self._loans_undone(language, result),
                      failed=lambda info: self._loans_undone(language, info[0])) is None:
            self.loans_undo = held
            self.end_write()
        self._picked_changed()

    def _loans_undone(self, language, result):
        error, _done = _answer(result)
        line = s.WORD_LISTS_WRITE_FAILED.format(why=error) if error else s.WORD_LISTS_LOANS_UNDONE
        self.end_write(line)
        if self.gone:
            say_in_bar(self.shell, line)
            return
        self.say(line)
        if language == self.language:
            self.read()
            if self.loans_button.isChecked():
                self.read_loans()

    def _clear_chips(self):
        """The chips gone (the pasted text kept: Find words reads it again)."""
        self.candidates = None
        self.chips.clear()
        self.chips.setVisible(False)
        self.add_kept_button.setVisible(False)


def _read(kind, language):
    """(on the worker) The list read, its entries as tuples and each one's search text: none made on the window's
    thread."""
    listing = word_lists.read(kind, language)
    made = _made(listing) + _made(listing, sentences=True)
    return (listing,) + made + (_made_by_word(made[0], made[2]),)


def _made(listing, sentences=False):
    entries = [tuple(e) for e in (listing.sentences if sentences else listing.entries)]
    return entries, [_find(*e).casefold() for e in entries]


def _made_by_word(entries, sentences):
    """({word: its place in the list}, {word: its spelling, where it has one}), the sentences' places after the words'
    (where ⁂ shows them)."""
    places, spelled = {}, {}
    for i, entry in enumerate(itertools.chain(entries, sentences)):
        places.setdefault(entry[0], i)
        if len(entry) > 5 and entry[5]:
            spelled[entry[0]] = entry[5]
    return places, spelled


def _shown_reading(word, reading):
    return reading if reading and _hira(reading) != _hira(word) else ""          # (a word in kana: its own reading)


def _find(word, source=None, reading=None, origin=None, created=None, spelled=None):
    """What the search looks in: the word as its row shows it (a set phrase's spelling, and its key), and a known word's
    reading as its row shows it."""
    shown = _shown_reading(spelled or word, reading) if origin is not None else ""
    word = f"{spelled} {word}" if spelled else word
    return f"{word} {shown}" if shown else word


@functools.lru_cache(maxsize=1024)                      # (a row's face, made once while it is in view)
def _face(word, source, reading=None, origin=None, created=None, spelled=None):
    """A row of the list, as the view asks for it: (text, tip, search text) — the word, marked by where it is held,
    with its tip. A Known tab's row (`origin` given): the word, its reading and where it came from; its tip says since
    when it is known (or that it is Still learning). `spelled`: a set phrase's spelling (`word_lists.Entry.shown`),
    shown in place of `word`, its key (良く遣るた is よくやった)."""
    find = _find(word, source, reading, origin, created, spelled)
    word = spelled or word
    if origin is not None:
        shown = _shown_reading(word, reading)
        text = (s.WORD_LISTS_KNOWN_ROW if shown else s.WORD_LISTS_KNOWN_ROW_BARE).format(
            word=word, reading=shown, origin=s.WORD_LISTS_ORIGINS[origin])
        if source == "learning":
            tip = s.WORD_LISTS_ROW_LEARNING
        elif created:
            tip = s.WORD_LISTS_ROW_KNOWN_SINCE.replace("{date}", _date(created))
        else:
            tip = s.WORD_LISTS_ROW_KNOWN_UNDATED
    elif source == "known":
        text, tip = s.WORD_LISTS_MARK_KNOWN.format(word=word), s.WORD_LISTS_ROW_KNOWN
    elif source == "names":
        text, tip = s.WORD_LISTS_MARK_NAMES.format(word=word), s.WORD_LISTS_ROW_NAMES
    else:
        text, tip = word, s.WORD_LISTS_ROW_LIST
    return text, tip.format(word=word), find


def _date(ms):
    """A known word's date as the window says it: 22 Nov 2026 (the PC's own time)."""
    try:
        day = time.localtime(ms / 1000)
    except (OverflowError, OSError, ValueError):
        return "?"
    return f"{day.tm_mday} {time.strftime('%b %Y', day)}"


def _answer(result):
    """A write of marks' answer (`mark_words`' result, or what broke) -> (why it was refused, else "";
    {word: (word, its mark before, after)} for the words it changed)."""
    if isinstance(result, (str, Exception)):              # (a break with no words still says what broke)
        error = str(result) or type(result).__name__
    else:
        error = result.error
    return error, ({} if error else {d[0]: d for d in result.done})


def _marked_line(error, done, sent, spelled=None):
    """The status line for a write of marks: why it was refused; a word's own line; or how many words each way. A set
    phrase is named by its spelling (`spelled`: key -> spelling), never its key."""
    spelled = spelled or {}
    if error:
        return s.WORD_LISTS_WRITE_FAILED.format(why=error)
    parts = []
    for after, many, one in (("learning", s.WORD_LISTS_N_LEARNING, s.WORD_LISTS_STILL_LEARNING),
                             ("known", s.WORD_LISTS_N_KNOWN, s.WORD_LISTS_KNOWN_AGAIN)):
        words = [word for word in done if sent.get(word, (None,))[0] == after]   # vet: ok — two passes, one a mark
        if len(words) == 1:
            parts.append(one.format(word=spelled.get(words[0], words[0])))
        elif words:
            parts.append(many.format(n=len(words)))
    if not parts:                                         # nothing changed: each word was already as its row says
        word = spelled.get(next(iter(sent)), next(iter(sent))) if len(sent) == 1 else \
            s.WORD_LISTS_N_WORDS.format(n=len(sent))
        return s.WORD_LISTS_WRITE_FAILED.format(why=s.WORD_LISTS_UNCHANGED.format(word=word))
    return " · ".join(parts)


def _line(change, adding, spelled=None):
    """The status line for a `word_lists.Change`; a set phrase named by its spelling (`spelled`), never its key."""
    if change.error:
        return change.error
    spelled, parts = spelled or {}, []
    if change.done:
        verb = s.WORD_LISTS_ADDED if adding else s.WORD_LISTS_REMOVED
        parts.append(verb.format(words=", ".join(spelled.get(w, w) for w in change.done)))
    if change.skipped:
        verb = s.WORD_LISTS_ALREADY if adding else s.WORD_LISTS_NOT_THERE
        parts.append(verb.format(words=", ".join(spelled.get(w, w) for w in change.skipped)))
    if change.backup:
        parts.append(s.WORD_LISTS_BACKUP)
    return " · ".join(parts)


def open_window(shell):
    """The door (`windows.OPENERS`' "word-lists"): one window per main window, raised when open."""
    return show(shell, "word-lists", WordListsWindow)


def open_loans(shell):
    """Setup's offer (YARDSTICK, the known-words page): Your words opened on its *Loanwords…* sheet (Japanese only:
    for another language the window opens as it is)."""
    w = open_window(shell)
    if w is not None and w.loans_button.isVisibleTo(w) and not w.loans_button.isChecked():
        w.loans_button.setChecked(True)
        w._toggle_loans()
    return w
