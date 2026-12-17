"""S10 (the Settings revamp): Ahead's three starts and Flags' controls on the page — `settings_ch_flags` attached as the
shell attaches it. The flag pickers and *I know it*'s tablets keep their rows' kinds, so the page's own write, Undo and
refresh go on; Ahead's tiles write through setup's own `_start_writes` and the window's writer."""
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app.connect import review_loop
from app.connect.settings_values import cap_of
from app.qt import settings_catalog as catalog
from app.qt import settings_ch_flags as ch
from app.qt import settings_page as sp
from app.services import setup_wizard
from tests.qt.test_settings_page import ALL_ON, EVERYTHING, make_page

ON = dict(ALL_ON, connect_enabled=True)


class Writer:
    """The window's writer, as Ahead's tiles use it: `set_options(mine_line=)` queued, `reason()` None while it can
    write; the library's reader holds what landed."""

    def __init__(self, line=20, reason=None):
        self.line, self.why, self.asked = line, reason, []

    def reason(self):
        return self.why

    def set_options(self, mine_line=None):
        self.asked.append(mine_line)
        return len(self.asked)

    def pending(self):                      # a line asked stays queued until the test lands it (`line = …`)
        return int(bool(self.asked) and self.asked[-1] != self.line)

    def options(self):
        return {"mine_line": self.line}


@pytest.fixture
def chapter_page(qapp, monkeypatch):
    """`make_page` with Ahead + Flags attached as the shell attaches them (before their sections' first rows)."""
    monkeypatch.setattr(sp, "CONTROLS", dict(sp.CONTROLS))
    made = []
    real = sp.SettingsPage.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        self.attach_later(ch.attach, (ch.PICTURE, ch.SWAP_ROW))
    monkeypatch.setattr(sp.SettingsPage, "__init__", init)

    def make(data=ON, language="ja", writer=None):
        page, store = make_page(dict(data), language, found=EVERYTHING, size=(1100, 2600), wait=False)
        if writer is not None:
            page.services = SimpleNamespace(settings=store, writer=writer, library=writer)
        from tests.qt.test_settings_page import wait_until
        assert wait_until(lambda: page.built, 20)
        QApplication.processEvents()
        made.append(page)
        return page, store
    yield make
    for page in made:
        page.close()


def _land(store):
    store.land()
    QApplication.processEvents()


def _controls(page):
    return tuple(page.rows[r].controls[0] for r in (ch.SWAP_ROW, ch.IGNORE_ROW, ch.KNOWN_ROW))


def _press(control, value):
    """A person's press on `control`'s part for `value` (a flag number, or a term)."""
    if isinstance(control, ch.FlagPicker):
        r = control._rects()[value - 1]
    else:
        r = next(part[3] for part in control._parts() if part[1] == value)
    QTest.mouseClick(control, Qt.MouseButton.LeftButton, pos=r.center().toPoint())
    QApplication.processEvents()


# --- Flags ------------------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_three_rows_draw_r7s_controls_green_for_swap_red_for_ignore(chapter_page, language):
    page, _store = chapter_page(language=language)
    swap, ignore, known = _controls(page)
    assert isinstance(swap, ch.FlagPicker) and isinstance(ignore, ch.FlagPicker) and isinstance(known, ch.KnownFlags)
    assert swap.value() == 3 and ignore.value() == 1                     # green, red: the defaults
    assert swap.other == 1 and ignore.other == 3                         # each other's: dim, a swap
    assert known.value() == ["suspended", "marked"] and known.flag() is None
    assert [p[0] for p in known._parts()] == ["option", "option", "bed"]     # ＋ flag
    assert swap.dashed and not ignore.dashed                             # *suspended or not* · *Suspend* +


def test_swap_pressed_on_ignores_red_swaps_them_in_one_write_and_one_undo(chapter_page):
    page, store = chapter_page()
    swap, ignore, _known = _controls(page)
    _press(swap, 1)
    assert store.calls[-1][0] == {"loop_swap_flag": 1, "loop_ignore_flag": 3}
    _land(store)
    assert swap.value() == 1 and ignore.value() == 3 and swap.other == 3 and ignore.other == 1
    _message, undo = page.last_toast
    undo()
    _land(store)
    assert review_loop.move_flags(store.get()) == {review_loop.IGNORE: 1, review_loop.SWAP: 3}
    assert swap.value() == 3 and ignore.value() == 1


def test_a_flag_i_know_it_holds_is_dim_in_the_moves_and_a_press_on_it_writes_nothing(chapter_page):
    page, store = chapter_page(dict(ON, known_from_anki=["suspended", "flag:4"]))
    swap, ignore, known = _controls(page)
    assert 4 in swap.blocked and 4 in ignore.blocked and known.flag() == 4
    calls = len(store.calls)
    _press(swap, 4)
    assert len(store.calls) == calls and swap.value() == 3


def test_add_a_flag_offers_ankis_seven_less_swaps_and_ignores_and_its_tablet_presses_out(chapter_page):
    page, store = chapter_page()
    _swap, _ignore, known = _controls(page)
    assert known.blocked == {1, 3}
    _press(known, None)                                                  # ＋ flag (the bed)
    assert known.picking and [p[1] for p in known._parts() if p[0] == "flag"] == list(range(1, 8))
    calls = len(store.calls)
    _press(known, 1)                                                     # Ignore's red: not on offer
    assert len(store.calls) == calls and known.picking
    _press(known, 4)
    assert store.calls[-1][0] == {"known_from_anki": ["suspended", "marked", "flag:4"], catalog.CHOSEN: True}
    assert not known.picking and known.flag() == 4
    _land(store)
    _press(known, "flag:4")                                              # pressed out: ＋ flag again
    assert store.calls[-1][0]["known_from_anki"] == ["suspended", "marked"]
    assert [p[0] for p in known._parts()][-1] == "bed"


def test_esc_closes_the_flag_picker_and_never_reaches_the_window(chapter_page):
    page, _store = chapter_page()
    known = _controls(page)[2]
    known._activate(("bed", None))
    known.setFocus()
    QTest.keyClick(known, Qt.Key.Key_Escape)
    assert not known.picking


def test_with_connect_off_only_i_know_it_shows(chapter_page):
    page, _store = chapter_page(dict(ALL_ON, connect_enabled=False))
    page._settle()
    assert page.rows[ch.KNOWN_ROW].isVisibleTo(page)
    assert not page.rows[ch.SWAP_ROW].isVisibleTo(page) and not page.rows[ch.IGNORE_ROW].isVisibleTo(page)
    assert not page.slots[ch.PICTURE].isVisibleTo(page) or not page.rows.get(ch.PICTURE) or \
        not page.rows[ch.PICTURE].isVisibleTo(page)                     # no cards made: no start to pick


# --- Ahead ------------------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_tile_writes_setups_three_values_for_this_language_and_lights(chapter_page, language):
    other = "zh" if language == "ja" else "ja"
    writer = Writer(line=20)
    page, store = chapter_page(dict(ON, connect_backlog_cap={other: 120}), language, writer=writer)
    tiles = page.flags_chapter.tiles
    assert tiles.value() == "full"                                       # 300 (the default) and the line at 20
    tiles._choose(tiles.values().index("small"))
    assert writer.asked == [3]
    _land(store)
    settings = store.get()
    assert cap_of(settings["connect_backlog_cap"], language) == 50 and cap_of(settings["connect_backlog_cap"], other) == 120
    assert setup_wizard._start_writes({"start": "small"}, settings, language) == {}     # setup reads it as small
    assert tiles.value() == "small"                                      # held while the library catches up
    writer.line = 3
    page.flags_chapter._light()
    assert tiles.value() == "small"
    _message, undo = page.last_toast                                     # one Undo for all three
    undo()
    _land(store)
    assert cap_of(store.get()["connect_backlog_cap"], language) == 300 and writer.asked[-1] == 20


def test_a_hand_set_cap_lights_no_tile_and_a_library_that_cant_be_written_says_why(chapter_page):
    writer = Writer(line=20, reason="read-only")
    page, store = chapter_page(dict(ON, connect_backlog_cap={"ja": 120}), "ja", writer=writer)
    tiles = page.flags_chapter.tiles
    assert tiles.value() is None
    tiles._choose(tiles.values().index("small"))
    assert writer.asked == [] and "read-only" in page.last_toast[0]
    _land(store)
    assert cap_of(store.get()["connect_backlog_cap"], "ja") == 50          # the cap is written all the same
    assert tiles.value() is None                                         # the line didn't move: no start lit
    tiles._choose(tiles.values().index("full"))                          # full's line is the line now: nothing asked
    assert writer.asked == [] and page.last_toast[0] != page.last_toast[0].replace("Saved", "")
    _land(store)
    assert tiles.value() == "full"


def test_a_language_switch_drops_the_line_asked_of_the_last_library(chapter_page):
    # why (review S10 #3, #4): ja's pending line lit zh's tiles until zh's store happened to hold it
    writer = Writer(line=20)
    page, _store = chapter_page(dict(ON, connect_backlog_cap=300), "ja", writer=writer)
    chapter = page.flags_chapter
    chapter.tiles._choose(chapter.tiles.values().index("small"))
    assert chapter.line() == 3                                           # held: queued, not landed
    chapter._switched("zh")
    assert chapter._asked_line is None and chapter.line() == 20


def test_a_press_that_writes_nothing_leaves_the_tiles_saying_what_holds(chapter_page):
    # why (review S10 #6): the library read-only and the values already the start's: nothing lands, the press
    # must not leave a tile lit that the settings don't hold
    writer = Writer(line=7, reason="read-only")
    page, store = chapter_page(dict(ON, connect_backlog_cap=300), "ja", writer=writer)
    tiles = page.flags_chapter.tiles
    assert tiles.value() is None                                         # 300 but the line at 7
    calls = len(store.calls)
    tiles._choose(tiles.values().index("full"))
    assert len(store.calls) == calls and tiles.value() is None and "read-only" in page.last_toast[0]


def test_two_flags_hand_edited_are_both_shown(chapter_page):
    # why (review S10 #7): a hidden second flag still counts under "and" — it must show, to press out
    page, _store = chapter_page(dict(ON, known_from_anki=["flag:2", "flag:4"]))
    known = _controls(page)[2]
    assert [p[1] for p in known._parts()] == ["suspended", "marked", "flag:2", "flag:4"]


def test_every_painted_word_goes_through_scrub(chapter_page, monkeypatch):
    # why: a picture-mode shot never shows a learner's words unscrubbed (the page's rule)
    from app import scrub
    seen = []
    real = scrub.shown
    monkeypatch.setattr(scrub, "shown", lambda text: seen.append(text) or real(text))
    page, _store = chapter_page()
    for control in _controls(page):
        image = QImage(control.size(), QImage.Format.Format_ARGB32)
        control.render(image)
    assert any("Suspended" in t for t in seen) and any("suspended or not" in t for t in seen)


def test_each_moves_name_stands_behind_its_glyph_box_and_the_glyph_is_said_once(chapter_page, monkeypatch):
    """S12 (r7): ⇄ ✕ ✓ drawn as boxes before the three names, in their colours (the font's own glyphs were boxes);
    the label drops its glyph (never twice) while the strings keep it, and the box paints it through scrub."""
    from app import scrub
    from app.qt import settings_strings as S
    seen = []
    real = scrub.shown
    monkeypatch.setattr(scrub, "shown", lambda text: seen.append(text) or real(text))
    page, _store = chapter_page()
    for row_id, (glyph, colour) in sp.GLYPH_BOXES.items():
        view = page.row(row_id)
        assert view.glyph is not None and view.glyph.isVisibleTo(page), row_id
        assert view.glyph.glyph == glyph and view.glyph.colour == colour
        named = S.ROWS[row_id][0] if row_id in S.ROWS else ""
        assert named.startswith(glyph) and not view.label.text().startswith(glyph), (row_id, view.label.text())
        view.glyph.grab()
        assert glyph in seen, row_id


def test_a_list_in_a_moves_flag_never_crashes_the_build_or_a_refresh(chapter_page):
    # why (S12, the board's 12-16 note): a hand-edited list where one flag belongs crashed the page's refresh once;
    # the reader (`move_flags`) reads it as its default, and the page shows what the reader reads
    page, store = chapter_page(dict(ON, loop_swap_flag=[3], loop_ignore_flag=[5, 6]))
    swap, ignore, _known = _controls(page)
    assert (swap.value(), ignore.value()) == tuple(review_loop.move_flags(store.get()).get(m)
                                                   for m in (review_loop.SWAP, review_loop.IGNORE))
    store.file["loop_ignore_flag"] = [[1]]
    page.refresh()
    assert ignore.value() == review_loop.move_flags(store.get())[review_loop.IGNORE]


def test_waiting_at_most_says_how_many_wait_now_as_the_footer_heard_it(chapter_page):
    """S12 (r7): *Waiting at most* · *N now* — the status service's count (the footer's *Anki · N waiting*), never a
    read of its own; nothing said until a count is heard."""
    page, _store = chapter_page()
    page.fold("ahead")
    page.waiting_seen.emit(None)
    now = page.flags_chapter.now
    assert now is not None and now.isHidden()
    page.waiting_seen.emit(1420)
    assert now.text() == "· 1,420 now" and now.isVisibleTo(page)
    page.waiting_seen.emit(None)
    assert now.isHidden()


def test_each_glyph_box_takes_the_colour_of_the_flag_its_row_picked(chapter_page):
    """S12 (the lead's ruling): ⇄ and ✕ are drawn in their move's flag colour (Anki's, as the picker draws them) and
    follow a new pick; ✓ with no flag of its own keeps its green."""
    from app import theme
    from tests.qt.test_settings_page import wait_until
    page, _store = chapter_page()
    swap, ignore, _known = _controls(page)
    boxes = {row_id: page.row(row_id).glyph for row_id in sp.GLYPH_BOXES}
    assert boxes["loop_swap_flag"].picked() == swap.value() == 3
    assert boxes["loop_ignore_flag"].picked() == ignore.value() == 1
    assert boxes["known_from_anki"].picked() is None                 # no flag: the row's own colour
    _press(swap, 4)
    assert wait_until(lambda: boxes["loop_swap_flag"].picked() == 4, 5)
    image = boxes["loop_swap_flag"].grab().toImage()
    blue = QColor(theme.ANKI_FLAG[4])
    assert any(max(abs(image.pixelColor(x, y).red() - blue.red()), abs(image.pixelColor(x, y).green() - blue.green()),
                   abs(image.pixelColor(x, y).blue() - blue.blue())) <= 24
               for y in range(image.height()) for x in range(image.width())), "⇄ drawn in the picked flag's blue"
