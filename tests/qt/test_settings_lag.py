"""Settings and the bug's press lag (alpha 9.1 try, round 1: "why does it always lag when i'm going through settings?",
report 3: "It lags when I open up the debug screen"). Measured at 250 %: a switch's step 142 ms, a search keystroke
253 ms, *More options* 74 ms; the causes, each pinned here:

- Qt lays out every ancestor of a widget it shows at once, so each row shown laid the whole page out again (clearing a
  search: 126 rows, ~100 ms) — the page's layouts are paused while rows are shown and hidden, laid out once after;
- a word-wrapped label lays its text out again on every ask, and every layout asks each of ~270 lines at two widths or
  more — a row's label and help remember their height per width and text (`Words`);
- the scrolled body wasn't opaque, so every wheel notch and glide frame painted the whole page in view (Qt's
  scroll by moving what is on screen can't be seen offscreen: its own ground is pinned here, the frames in the bench);
- each row's rule was asked twice a pass, every slab re-tinted after each section, and a landed write that can move a
  door ran the whole pass twice;
- the picture's scrub asked each of ~630 shown widgets for `shown_fit` through PyQt's own getattr (~11 µs each when the
  widget lacks it: ~7 ms of the press).
"""
import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QEvent, QObject, QPoint, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication, QGridLayout, QLabel, QWidget

from app.qt import report as report_ui
from app.qt import settings_catalog as catalog
from app.qt import settings_page as sp
from app.qt import style
from tests.qt.test_settings_page import ALL_ON, make_page, open_all_folds, shown_views

JA_LABEL = "JPDBやJitenに載っていない片仮名の名前（ブシン、ゼーリエ）を一語として数える"
ZH_HELP = "按你自己的文本给生词排序：最常见、你最快能读懂的句子里的词排在前面"


class _Counter(QObject):
    """Events of `kind` reaching widgets of `cls`, counted while installed on the application."""

    def __init__(self, kind, cls):
        super().__init__()
        self.kind, self.cls, self.n = kind, cls, 0

    def eventFilter(self, obj, event):
        if event.type() == self.kind and isinstance(obj, self.cls):
            self.n += 1
        return False


def _lines(box):
    """A container's shown rows by line, top to bottom: one row a line in a slab's own rows; the fold's grid two to a
    line (S3: `Slab.flow`), each line's left to right."""
    views = [box.itemAt(i).widget() for i in range(box.count())]
    shown = [(i, v) for i, v in enumerate(views) if isinstance(v, sp.RowView)]
    if not isinstance(box, QGridLayout):
        return [[v] for _i, v in shown]
    lines = {}
    for i, v in shown:
        line, col, _rows, _cols = box.getItemPosition(i)
        lines.setdefault(line, []).append((col, v))
    return [[v for _c, v in sorted(lines[n], key=lambda cv: cv[0])] for n in sorted(lines)]


def _laid_out_in_order(page, flush=False):
    """Every shown row of every container laid out: a height, below the line before, never overlapping it (and in the
    fold's two columns, a line's rows side by side, never over each other). `flush` (no group name shown between, as
    while searching): each line right under the one before, the first at its container's top — where the layout puts
    it, never where it stood before the pass."""
    for slab in page.slabs.values():
        if slab.isHidden():
            continue
        for box in (slab.main_box, slab.adv_box):
            lines = [[v for v in line if v.isVisibleTo(page)] for line in _lines(box)]
            lines = [line for line in lines if line]
            if flush and lines and box is slab.main_box:
                assert lines[0][0].y() == box.contentsMargins().top(), lines[0][0].row.id
            for line in lines:
                for left, right in zip(line, line[1:]):
                    assert left.geometry().right() < right.geometry().left(), (left.row.id, right.row.id)
            for above, below in zip(lines, lines[1:]):
                assert all(v.height() > 0 for v in above + below), [v.row.id for v in below]
                bottom = max(v.geometry().bottom() for v in above)
                top = min(v.geometry().top() for v in below)
                ids = ([v.row.id for v in above], [v.row.id for v in below])
                assert bottom < top, ids
                if flush:
                    gap = box.verticalSpacing() if isinstance(box, QGridLayout) else box.spacing()
                    assert top == bottom + 1 + max(0, gap), ids


def _settled(turns=5):
    for _ in range(turns):
        QApplication.processEvents()


# --- one layout for a pass, never one per row shown -------------------------------------------------------------- #
@pytest.mark.parametrize("query, came_back", [
    ("an", 20),          # a match in most sections: rows come back inside slabs that stayed shown
    ("zzzz", 80),        # nothing matched: every slab comes back (each slab shown re-laid the column, unpaused)
])
def test_clearing_a_search_lays_the_page_out_once_not_once_per_row(qapp, query, came_back):
    """Clearing a search shows nearly every row again. Each row shown in a shown slab moved every row under it (97
    rows: 1,526 moves), each slab shown moved every slab under it; paused, a few moves a row and a slab. Counted with
    the layout settled before and after (the adversary's SHOULD-1: one turn left the search's own work in the count)."""
    page, store = make_page(ALL_ON, "ja")
    open_all_folds(page)                              # (S2: most rows sit in the chapters' folds — open, they come back)
    _settled()
    page.search.edit.setText(query)
    _settled()
    hidden = [v for v in page.rows.values() if not v.isVisibleTo(page)]
    moves, slab_moves = _Counter(QEvent.Type.Move, sp.RowView), _Counter(QEvent.Type.Move, sp.Slab)
    qapp.installEventFilter(moves)
    qapp.installEventFilter(slab_moves)
    try:
        page.search.edit.setText("")
        _settled()
    finally:
        qapp.removeEventFilter(moves)
        qapp.removeEventFilter(slab_moves)
    shown = shown_views(page)
    assert len([v for v in hidden if v.isVisibleTo(page)]) > came_back
    assert moves.n <= 5 * len(shown), (moves.n, len(shown))
    assert slab_moves.n <= 3 * len(page.slabs), (slab_moves.n, len(page.slabs))     # the column laid out once too
    _laid_out_in_order(page)
    assert store.calls == []


def test_a_keystroke_with_the_search_in_view_lays_the_rows_out_before_the_loops_turn(qapp):
    """The one pass with nothing to settle (S3: the search in view): the paused layouts are laid out as they resume,
    so the rows left stand flush before any paint — never a frame with gaps where the hidden rows were."""
    page, _store = make_page(ALL_ON, "ja")
    page.search.edit.setText("an")                    # (no processEvents: what the next paint would show)
    _laid_out_in_order(page, flush=True)
    page.search.edit.setText("ann")
    _laid_out_in_order(page, flush=True)


def test_a_switch_that_shows_a_sections_rows_lays_them_out_before_the_first_paint(qapp):
    """Junban off hides its section's rows, on brings them back: laid out in the same turn (no frame of rows piled at
    the top of their slab), and every paused layout running again."""
    page, _store = make_page(ALL_ON, "ja")
    control = page.rows["enable_junban"].controls[0]
    for on in (False, True):
        control.set_value(on)
        control.changed.emit(on)                     # the page's own path: its pass, then the write landing
        _laid_out_in_order(page)                     # (before the loop's turn: no paint has come in between)
    layouts = [page.column_box, page.body.layout()]
    for slab in page.slabs.values():
        layouts += [slab.layout(), slab.main_box, slab.adv.layout()]
    assert all(layout.isEnabled() for layout in layouts)


def test_a_pass_that_fails_midway_leaves_no_layout_paused(qapp, monkeypatch):
    page, _store = make_page(ALL_ON, "ja")
    real = page._show_section

    def broken(section_id, *a, **k):
        if section_id == "ahead":
            raise RuntimeError("a rule that broke")
        return real(section_id, *a, **k)
    monkeypatch.setattr(page, "_show_section", broken)
    with pytest.raises(RuntimeError):
        page._refresh_visibility()
    assert page.column_box.isEnabled() and page.body.layout().isEnabled()
    assert all(s.main_box.isEnabled() and s.layout().isEnabled() for s in page.slabs.values())
    assert not page._pausing


# --- a row's words remember their height ---------------------------------------------------------------------------- #
@pytest.mark.parametrize("text, then", [(JA_LABEL, ZH_HELP), (ZH_HELP, "")])
def test_a_rows_words_answer_as_qt_does_and_forget_with_their_text_font_and_style(qapp, text, then):
    words, plain = sp.Words(), QLabel()
    for label in (words, plain):
        label.setWordWrap(True)
        label.setText(text)

    def same():
        for width in (120, 240, 241, 480):
            assert words.heightForWidth(width) == plain.heightForWidth(width), width
    same()
    for label in (words, plain):
        label.setText(then)                          # new words (a live line, the picture's scrub)
    same()
    bigger = QFont(words.font())
    bigger.setPointSizeF(bigger.pointSizeF() * 1.6)
    for label in (words, plain):
        label.setFont(bigger)                        # text size L
    same()
    for label in (words, plain):
        label.setStyleSheet("QLabel { padding: 9px 14px; }")      # the stylesheet's margins
    same()
    for label in (words, plain):
        label.setContentsMargins(3, 0, 11, 0)
    same()
    for minimum in (300, 0):                         # a row stacking or not moves its words' minimum (`arrange`)
        for label in (words, plain):
            label.setMinimumWidth(minimum)
        same()


def test_a_rows_label_and_help_are_words_that_remember(qapp):
    page, _store = make_page(ALL_ON, "ja")
    page.fold("library")                       # (S2: the row is Library's fold's: laid out once it opens)
    _settled()
    # (a fold row: since S11's rows joined the fold, split_length's label is laid out at a width its row never asked —
    # the same height, 33 px; register S11 row 16)
    view = page.rows["fresh_library"]
    assert isinstance(view.label, sp.Words) and isinstance(view.help, sp.Words)
    words = view.label                         # (a9.1, Mado-S: the help line waits behind the ?: the label is laid out)
    width = words.width()
    key = (width, words.minimumWidth(), words.text())
    assert key in words._heights                                     # the page's layout asked it at the width it has
    known = dict(words._heights)
    assert words.heightForWidth(width) == known[key]
    assert words._heights == known                                   # answered from what it remembered


# --- the body is opaque: a scroll moves what is on screen ---------------------------------------------------------- #
def test_the_body_paints_its_own_ground(qapp):
    page, _store = make_page(ALL_ON, "ja")
    assert page.body.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
    image = page.body.grab().toImage()
    margin = page.body.layout().contentsMargins()
    ground = image.pixelColor(max(0, margin.left() // 2), image.height() // 2)
    assert ground == style.qcolor(style.colours()["content"])


# --- one ask per row, one tint, one pass per landed write -------------------------------------------------------------- #
def test_a_pass_asks_each_rows_rule_once_and_tints_once(qapp, monkeypatch):
    page, _store = make_page(ALL_ON, "ja")
    asked, tints = [], []
    real_visible, real_tint = catalog.visible, page._tint
    monkeypatch.setattr(catalog, "visible", lambda row, *a, **k: asked.append(row.id) or real_visible(row, *a, **k))
    monkeypatch.setattr(page, "_tint", lambda: tints.append(True) or real_tint())
    page._refresh_visibility()
    assert sorted(asked) == sorted(row.id for row in catalog.ROWS)
    assert tints == [True]


def test_a_landed_write_that_can_move_a_door_is_one_pass(qapp, monkeypatch):
    page, _store = make_page(ALL_ON, "ja")
    passes = []
    real = page._refresh_visibility
    monkeypatch.setattr(page, "_refresh_visibility", lambda *a, **k: passes.append(k.get("doors")) or real(*a, **k))
    page._written(["enable_junban"])
    assert passes == [True]
    passes.clear()
    page._written(["split_length"])
    assert passes == [False]


# --- the bug's press: the scrub asks a widget's class ---------------------------------------------------------------- #
def test_picture_mode_asks_each_widgets_class_for_shown_fit_never_the_widget(qapp, monkeypatch):
    """Every `shown_fit` is a method of its class; the scrub's walk asks the class (PyQt's own getattr on a widget that
    lacks the name searched Qt's properties first: ~7 ms over Settings at 250 %), and still fits each one."""
    class Fits(QLabel):
        fitted = 0

        def shown_fit(self):
            Fits.fitted += 1

    window = QWidget()
    Fits(window)
    for _ in range(5):
        QLabel("Downloads", window)
    window.show()
    looked = []
    real = QWidget.__getattribute__

    def watch(self, name):
        if name == "shown_fit":
            looked.append(self)
        return real(self, name)
    try:
        with monkeypatch.context() as patched:
            patched.setattr(QWidget, "__getattribute__", watch, raising=False)
            with report_ui.PictureMode(window, report_ui.scrub.Identity()):
                pass
    finally:
        window.close()
    assert Fits.fitted == 2                                    # fitted scrubbed, then whole again
    assert all(isinstance(w, Fits) for w in looked)            # only the one that has it was asked on itself


# --- PERF-FIX: a typed search answers once the typing pauses; a pass lays out only the slabs it moved ----------- #
# The probe (tests/qt/bench_gestures.py, 2026-12-19): each key of a search laid the whole page out — 17.9 ms p95 a key
# at 150 % against 3.0.20's 8.0, and 4.4 s twice on a laptop at 250 % on battery (Send report #6GX059).
def _typed(page, monkeypatch):
    """The answers the search gave (`_search_now`'s words), in order."""
    answers = []
    real = page._search_now

    def answered(text):
        answers.append(text)
        real(text)
    monkeypatch.setattr(page, "_search_now", answered)
    return answers


def _key_typed(edit, ch):
    """One key carrying `ch`, as a keyboard (or the IME's commit) sends it: QTest's own mapping can't send 例."""
    from PyQt6.QtGui import QKeyEvent
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(edit, QKeyEvent(kind, Qt.Key.Key_unknown, Qt.KeyboardModifier.NoModifier, ch))


@pytest.mark.parametrize("language, word, found", [("ja", "kanji", "names_kanji"), ("ja", "例文", "card_adds"),
                                                   ("zh", "telemetry", "telemetry_enabled")])
def test_a_typed_word_shows_each_letter_at_once_and_is_answered_once_when_the_typing_pauses(qapp, monkeypatch,
                                                                                            language, word, found):
    """Every key is heard at once — its letter in the field, nothing else waits on it — and the rows answer once the
    typing pauses: one pass for the word, never one a key (the first key alone hid ~60 rows and laid the rest out)."""
    from PyQt6.QtTest import QTest
    from tests.qt.conftest import wait_until
    page, store = make_page(ALL_ON, language)
    _settled()
    answers = _typed(page, monkeypatch)
    shown_before = shown_views(page)
    for i, ch in enumerate(word):
        _key_typed(page.search.edit, ch)
        assert page.search.edit.text() == word[:i + 1]          # the key heard: its letter in the field at once
        assert page._search_wait.isActive() and answers == []   # the rows wait for the typing to pause
    assert shown_views(page) == shown_before                     # nothing hidden or laid out yet
    assert wait_until(lambda: answers, 2) and answers == [word]  # one pass, for the whole word
    _settled()
    assert page._query == word and len(shown_views(page)) < len(shown_before)
    assert page.rows[found].isVisibleTo(page)
    expected = shown_views(page)
    page.search.edit.setText("")
    page.search.edit.setText(word)                               # the same words set at once: the same rows
    assert shown_views(page) == expected
    assert store.calls == []


def test_a_search_emptied_by_a_key_or_set_by_the_page_answers_at_once_and_drops_the_typed_wait(qapp, monkeypatch):
    """Emptying it (Backspace over a selection, Esc) answers at once — a typed word still waiting is dropped, never
    answered after — and so does a search the page sets itself (a test's `setText`, a reveal's clear)."""
    from PyQt6.QtTest import QTest
    from tests.qt.conftest import wait_until
    page, _store = make_page(ALL_ON, "ja")
    _settled()
    answers = _typed(page, monkeypatch)
    every = len(shown_views(page))
    QTest.keyClicks(page.search.edit, "audio")
    page.search.edit.selectAll()
    QTest.keyClick(page.search.edit, Qt.Key.Key_Backspace)
    assert answers == [""] and not page._search_wait.isActive()
    assert not wait_until(lambda: len(answers) > 1, 0.4)        # the typed "audio" never answered late
    assert len(shown_views(page)) == every
    QTest.keyClicks(page.search.edit, "names")
    QTest.keyClick(page.search.edit, Qt.Key.Key_Escape)          # Esc in it clears it first: at once
    assert answers == ["", ""] and page.search.edit.text() == ""
    QTest.keyClicks(page.search.edit, "kanj")
    page.search.edit.setText("kanji")                            # set by the page: at once, the typed wait dropped
    assert answers == ["", "", "kanji"] and not page._search_wait.isActive()
    assert page.rows["names_kanji"].isVisibleTo(page)


def test_a_reveal_or_the_route_clears_a_typed_search_still_waiting_for_its_answer(qapp, monkeypatch):
    """A search typed and not answered yet still stands in the field: a reveal (and the route's stone, the walk)
    clears it first, as an answered one — else its late answer would hide the row just shown."""
    from PyQt6.QtTest import QTest
    from tests.qt.conftest import wait_until
    page, _store = make_page(ALL_ON, "ja")
    _settled()
    QTest.keyClicks(page.search.edit, "zzzz")                    # (it would hide every row)
    assert page._search_wait.isActive() and page._query == ""
    assert page.reveal("names_kanji")
    assert page.search.edit.text() == "" and not page._search_wait.isActive()
    assert not wait_until(lambda: page._query, 0.4)
    _settled()
    assert page.rows["names_kanji"].isVisibleTo(page)
    QTest.keyClicks(page.search.edit, "zzzz")
    page._route_pressed("words")                                 # a route stone: its chapter, the search cleared
    assert page.search.edit.text() == "" and not page._search_wait.isActive()
    QTest.keyClicks(page.search.edit, "zzzz")
    page.walk.loaded, page.walk.progress = False, None           # (the walk from a fresh start: no read waited on)
    page.walk.start()                                            # the walk: what the search hid shows again first
    assert page.search.edit.text() == "" and not page._search_wait.isActive()
    page.walk.leave()
    assert not wait_until(lambda: page._query, 0.4)


@pytest.mark.parametrize("typed, shown", [("kanji", True), ("zzzz", False)])
def test_a_chapter_pressed_while_a_typed_search_waits_is_judged_by_that_search_and_no_late_answer_hides_it(
        qapp, monkeypatch, typed, shown):
    """The nav's chapter pressed inside the typing's pause: the search the field shows is answered first, so the
    chapter shows (and the page glides to it) only if that search finds it — never judged by the search before it and
    then hidden under its glide by the late answer."""
    from PyQt6.QtTest import QTest
    from tests.qt.conftest import wait_until
    page, _store = make_page(ALL_ON, "ja")
    _settled()
    answers = _typed(page, monkeypatch)
    QTest.keyClicks(page.search.edit, typed)
    assert page._search_wait.isActive() and answers == []
    page.go_to("words")                                          # (names_kanji's chapter)
    assert answers == [typed] and not page._search_wait.isActive() and page._query == typed
    assert page.slabs["words"].isHidden() is not shown
    assert not wait_until(lambda: len(answers) > 1, 0.4)        # nothing answered late
    _settled()
    assert page.slabs["words"].isHidden() is not shown


def test_spaces_typed_alone_are_answered_at_once_as_an_empty_search(qapp, monkeypatch):
    """A space or two typed into an empty field find what an empty search finds: no wait, every row stays."""
    from PyQt6.QtTest import QTest
    page, _store = make_page(ALL_ON, "zh")
    _settled()
    answers = _typed(page, monkeypatch)
    every = len(shown_views(page))
    QTest.keyClicks(page.search.edit, "  ")
    assert answers == [" ", "  "] and not page._search_wait.isActive()
    _settled()
    assert len(shown_views(page)) == every


def test_more_options_opened_in_one_chapter_asks_the_other_chapters_far_fewer_heights_than_every_slab_laid_out(
        qapp, monkeypatch):
    """A fold's pass lays out again only the slab whose rows moved: the other chapters keep their laid-out sizes. Laid
    out again whole (every slab counted as moved: the pass before PERF-FIX), the same folds asked the other chapters'
    lines ~755 heights a fold; now ~445 (the rest: the pass's own anchor and settle asks, not the slabs')."""
    page, _store = make_page(ALL_ON, "ja")
    _settled()
    slab_of = {id(w): sid for sid, slab in page.slabs.items() for w in slab.findChildren(sp.Words)}
    asks = []
    real = sp.Words.heightForWidth
    monkeypatch.setattr(sp.Words, "heightForWidth",
                        lambda self, width: (asks.append(slab_of.get(id(self))), real(self, width))[1])

    def others():
        count = 0
        for chapter in ("words", "focus"):
            for _turn in ("open", "close", "open", "close"):
                asks.clear()
                page.fold(chapter)
                _settled()
                assert chapter in asks                           # its own lines: laid out at their new place
                count += sum(1 for a in asks if a != chapter)
        return count
    now = others()                                               # (first: the first folds' extra asks counted here)
    monkeypatch.setattr(sp, "_shown_in", lambda layouts: object())   # every slab "moved": all laid out again
    whole = others()
    assert whole > 0 and now < 0.75 * whole