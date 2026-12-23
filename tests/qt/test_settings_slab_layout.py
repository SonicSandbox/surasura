"""S11a: a chapter's rows in sight laid as `catalog.MAIN_LAYOUT` says (`Slab.flow_main`) — Journey's picture beside
its rows (stacked, picture above, when the width can't hold both), App's rows two to a line in catalog order (one
column at a narrow width); every other chapter one column. Reveal, search and the fold work as anywhere, and a change
inside a laid-out chapter repaints nothing above it."""

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QWidget

from app.qt import motion
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_page as sp
from tests.qt import work_counts as wc
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, change, make_page


class Word(QLabel):
    """A stand-in for a chapter's picture (the shelf's journey word): JourneyWord's own sizes, 380 wide, 240 at least."""

    def sizeHint(self):
        return QSize(380, 236)

    def minimumSizeHint(self):
        return QSize(240, 236)


def _slab(section_id, row_ids, picture=True):
    """A chapter's slab alone, its rows `row_ids` (catalog order) each holding a control 260 wide at least (a choice's
    chips), its picture the stand-in when `picture`."""
    slab = sp.Slab(next(s for s in catalog.SECTIONS if s.id == section_id), False)
    views = {}
    for index, row in enumerate(catalog.rows(section_id)):
        if row.id in catalog.PICTURES:
            if not picture:
                continue
            view = sp.RowView(row, slab.main)
            view.slot.layout().addWidget(Word("支度  したく  preparations", view.slot))
            view.set_words(row.label, "a help line no picture shows")
        elif row.id in row_ids:
            view = sp.RowView(row, slab.main)
            chips = QWidget(view.slot)
            chips.setMinimumSize(260, 30)
            view.slot.layout().addWidget(chips)
        else:
            continue
        slab.place(view, index, False)
        views[row.id] = view
    return slab, views


def _laid(slab, width):
    slab.resize(width, 900)
    slab.show()
    QApplication.processEvents()
    slab.flow_main()
    QApplication.processEvents()


JOURNEY = ("journey_word_size", "journey_sentence_size", "journey_pitch", "journey_meanings")
APP = ("text_size", "updates", "app_motion", "telemetry_enabled")


def test_the_table_names_journey_beside_and_app_grid_and_only_known_chapters():
    """The two shelf chapters r7 lays out, and nothing the page doesn't know (Card look's own slice adds it)."""
    assert catalog.MAIN_LAYOUT == {"card": "beside", "journey": "beside", "app": "grid"}
    assert set(catalog.MAIN_LAYOUT) <= set(catalog.CHAPTERS)


def test_beside_puts_the_picture_left_and_its_rows_right_at_960_and_stacks_them_at_420(qapp):
    """r7's journey: the word on the left, the five controls on the right, the rows in catalog order and centred on
    it; too narrow for both (420), the picture above and the rows under it, each across the slab. The picture keeps
    its slot alone (S5a): no label, ? or help beside it, beside or stacked."""
    slab, views = _slab("journey", JOURNEY)
    picture = views["journey_picture"]
    rows = [views[i] for i in JOURNEY]
    try:
        _laid(slab, 960)
        assert slab.main_split is True
        assert picture.label.isHidden() and picture.help.isHidden() and picture.mark.isHidden()
        assert picture.geometry().right() < min(v.x() for v in rows)
        assert len({v.x() for v in rows}) == 1
        assert [v.y() for v in rows] == sorted(v.y() for v in rows)
        assert picture.width() >= 240 and rows[0].width() >= 260
        top, bottom = rows[0].y(), rows[-1].geometry().bottom()
        assert abs((top + bottom) / 2 - picture.geometry().center().y()) <= 2      # (the rows centred on the word)
        _laid(slab, 420)
        assert slab.main_split is False
        assert picture.geometry().bottom() < rows[0].y()
        assert {v.x() for v in rows + [picture]} == {picture.x()} and {v.width() for v in rows} == {picture.width()}
        assert picture.label.isHidden() and picture.help.isHidden() and picture.mark.isHidden()
    finally:
        slab.deleteLater()


def test_a_picture_filled_after_its_rows_are_laid_is_laid_out_as_it_fills(qapp):
    """S12 (S11a's #2): a chapter file that fills its picture after the slab was laid (Card look's card, read late)
    has the split asked again the turn after it fills — with no width change and no page pass to ask it: an empty
    picture stood beside its rows; a drawing too wide to stand beside them stacks the chapter."""
    slab, views = _slab("journey", JOURNEY, picture=False)
    try:
        row = next(r for r in catalog.rows("journey") if r.id in catalog.PICTURES)
        picture = sp.RowView(row, slab.main)
        slab.place(picture, 0, False)
        _laid(slab, 960)
        assert slab.main_split is True                  # (an empty picture's least width: beside)
        wide = QWidget(picture.slot)
        wide.setMinimumSize(800, 200)
        picture.slot.layout().addWidget(wide)           # its drawing arrives, after the slab was laid
        assert wait_until(lambda: slab.main_split is False, 2)
        QApplication.processEvents()
        slab.main_box.activate()
        assert wait_until(lambda: picture.geometry().bottom() < min(views[i].y() for i in JOURNEY), 2)
    finally:
        slab.deleteLater()


def test_beside_with_no_picture_in_sight_is_one_column(qapp):
    """A picture its chapter file hasn't filled (or the search hid): nothing to stand beside, the rows one column."""
    slab, views = _slab("journey", JOURNEY, picture=False)
    try:
        _laid(slab, 960)
        assert slab.main_split is False
        assert len({views[i].x() for i in JOURNEY}) == 1
    finally:
        slab.deleteLater()


def test_grid_lays_rows_two_to_a_line_in_catalog_order_at_960_and_one_column_at_420(qapp):
    """r7's App: Text size · Updates on the first line, Motion · Usage counts on the second; at 420 a row can't fit
    half, so one column in the same order."""
    slab, views = _slab("app", APP, picture=False)
    rows = [views[i] for i in APP]
    try:
        _laid(slab, 960)
        assert slab.main_split is True
        assert rows[0].y() == rows[1].y() < rows[2].y() == rows[3].y()
        assert rows[0].x() == rows[2].x() < rows[1].x() == rows[3].x()
        assert abs(rows[0].width() - rows[1].width()) <= 1                     # two equal columns
        _laid(slab, 420)
        assert slab.main_split is False
        assert len({v.x() for v in rows}) == 1 and [v.y() for v in rows] == sorted({v.y() for v in rows})
    finally:
        slab.deleteLater()


def test_a_short_name_in_a_half_column_stands_left_of_its_control_and_a_named_line_keeps_its_room(qapp):
    """S12 (r7's App): in a half column *Motion* — a short name, its line behind its ? — needs only its own width
    beside the control, so the name sits on its left (it stacked above at Medium before); *Updates* keeps its line in
    sight (what it asks GitHub: `HELP_SHOWN`), so its words keep `settings-words-min`."""
    slab, views = _slab("app", APP, picture=False)
    try:
        for view in views.values():
            view.set_words(view.row.label, view.row.help)
        _laid(slab, 960)
        assert slab.main_split is True
        motion = views["app_motion"]
        assert motion.help.isHidden() and motion._words_least() < motion._words_min()
        assert motion.stacked is False
        assert motion.label.geometry().right() < motion.slot.geometry().left()
        updates = views["updates"]
        assert not updates.help.isHidden() and updates._words_least() == updates._words_min()
    finally:
        slab.deleteLater()


def test_the_layout_follows_the_slabs_width_both_ways_without_being_asked(qapp):
    """The window narrowed and widened again: the slab's rows container's own resize stacks and splits it again — no
    pass over the page needed (a paused page resizes the slab with its layouts off)."""
    slab, views = _slab("app", APP, picture=False)
    try:
        _laid(slab, 960)
        for width, split in ((420, False), (960, True), (420, False)):
            slab.resize(width, 900)
            QApplication.processEvents()
            assert slab.main_split is split, width
            assert (views["text_size"].y() == views["updates"].y()) is split
    finally:
        slab.deleteLater()


def test_a_grid_chapters_picture_goes_across_above_its_rows(qapp):
    """A picture in a grid chapter (App draws none today) stands across the top, its rows two to a line under it."""
    slab, views = _slab("app", APP)
    try:
        _laid(slab, 960)
        picture = views["app_picture"]
        assert slab.main_split is True
        assert picture.geometry().bottom() < views["text_size"].y() == views["updates"].y()
        assert picture.width() > views["text_size"].width() + views["updates"].width()
    finally:
        slab.deleteLater()


def test_an_unnamed_chapter_keeps_its_one_column_box(qapp):
    """A chapter the table doesn't name lays its rows as before: straight into its column, no grid."""
    slab, views = _slab("library", ())
    try:
        assert slab.main_grid is None and slab.main_items == [] and slab.flow_main() is False
    finally:
        slab.deleteLater()


# --- the real page ---------------------------------------------------------------------------------------------- #
# The page's App and Journey with room for their layouts at the test's text size (M): Journey's picture shown (its
# chapter file gives it a `when` on the shelf's branch), and *Motion* two choices, as r7's switch — its three (*Follow
# Windows · Full · Reduced*) are 464 px at least at M, more than half the widest column (the lead's to settle, S11a).
# App's main rows hide by no setting since S11 made the two update rows one (*Updates*): the test's own *Motion* shows
# only while updates are checked (`_roomy`), so *Updates* Off still takes a row out of the grid and puts it back.
ROOMY = dict(ALL_ON, update_check_enabled=True, auto_update_enabled=False, app_motion="full")


def _roomy(mp):
    rows = tuple(r._replace(when=None) if r.id == "journey_picture" else
                 r._replace(options=("full", "reduced"), when=catalog._on("update_check_enabled")) if r.id == "app_motion"
                 else r for r in catalog.ROWS)
    mp.setattr(catalog, "ROWS", rows)
    mp.setattr(catalog, "ROW", {r.id: r for r in rows})


@pytest.fixture
def journey_word(monkeypatch):
    """`build(size)`: the page with its rows `_roomy`, the stand-in in Journey's picture slot before its rows are built
    (as a chapter file's attach fills it)."""
    _roomy(monkeypatch)

    def build(size=(1600, 760)):
        page, store = make_page(ROOMY, size=size, wait=False)
        page.custom_row("journey_picture").layout().addWidget(Word("支度  したく  preparations"))
        assert wait_until(lambda: page.built, 20)
        wc.settle()
        return page, store
    return build


def _beside(page):
    slab = page.slabs["journey"]
    picture = page.rows["journey_picture"]
    shown = [w for w in slab.main_flowed if w is not picture]
    return slab.main_split and all(w.x() > picture.geometry().right() for w in shown)


def test_reveal_search_and_the_fold_work_inside_a_beside_and_a_grid_chapter(qapp, journey_word):
    """Reveal a row: it shows, in its place beside the word. A search: only what it finds shows, laid again (one row
    found: one column), and clearing it lays the chapter as before. The fold opens under the laid-out rows and moves
    none of them."""
    page, store = journey_word((1600, 760))                     # (the column at its widest: room for both)
    try:
        assert page.rows["journey_picture"].minimumSizeHint().width() >= 240
        assert _beside(page), [(w.row.id, w.minimumSizeHint().width()) for w in page.slabs["journey"].main_flowed]
        app = page.slabs["app"]
        assert app.main_split is True, [(w.row.id, w.minimumSizeHint().width()) for w in app.main_flowed]
        before = {i: page.rows[i].geometry() for i in ("text_size", "updates", "app_motion")}
        assert before["text_size"].y() == before["updates"].y() < before["app_motion"].y()

        assert page.reveal("journey_pitch")
        wc.settle()
        assert page.rows["journey_pitch"].isVisibleTo(page) and _beside(page)

        page.search.edit.setText("Motion")
        wc.settle()
        assert page.rows["app_motion"].isVisibleTo(page) and not page.rows["text_size"].isVisibleTo(page)
        assert app.main_flowed == (page.rows["app_motion"],) and app.main_split is False
        page.search.edit.setText("")
        wc.settle()
        assert app.main_split is True
        assert {i: page.rows[i].geometry() for i in before} == before

        for chapter in ("journey", "app"):
            slab = page.slabs[chapter]
            laid = {w: w.geometry() for w in slab.main_flowed}
            page.fold(chapter)
            wc.settle()
            assert slab.adv.isVisibleTo(page) and slab.adv.y() >= slab.main.geometry().bottom()
            assert {w: w.geometry() for w in slab.main_flowed} == laid
            page.fold(chapter)
            wc.settle()
    finally:
        page.close()
        page.deleteLater()


def test_a_row_hidden_in_the_grid_closes_its_gap_in_order(qapp, journey_word):
    """*Updates* Off hides *Motion* (the test's `when`, `_roomy`) and 🧪 *Test versions* (shown while the check is on):
    the row after them moves up, still in catalog order two to a line; *Tell me* again, they are back in their cells."""
    page, store = journey_word((1600, 760))
    try:
        app = page.slabs["app"]
        ids = ["text_size", "updates", "update_test_versions", "app_motion", "telemetry_enabled"]
        assert [w.row.id for w in app.main_flowed][:5] == ids
        updates_choice = page.rows["updates"].controls[0]
        change(updates_choice, "off")
        wc.settle()
        assert not {"app_motion", "update_test_versions"} & {w.row.id for w in app.main_flowed}
        assert page.rows["telemetry_enabled"].x() == page.rows["text_size"].x()    # third in sight: line 2, left
        assert page.rows["telemetry_enabled"].y() > page.rows["text_size"].y()
        change(updates_choice, "tell")
        wc.settle()
        assert [w.row.id for w in app.main_flowed][:5] == ids
    finally:
        page.close()
        page.deleteLater()


def test_a_text_size_applied_live_asks_split_or_stacked_again(qapp, journey_word):
    """A text size applied while the page is open (the shell's `set_look` → `restyle`) with `main`'s width unchanged
    (a size whose column is no wider): App's grid is asked again at the rows' new least widths — a row grown past half
    stacks it, back again splits it. (The row's growth stands in for the size's: the restyle alone asks; the test's
    fonts barely grow, and a new size's column width would ask through the resize.)"""
    page, store = journey_word((1600, 760))
    app = page.slabs["app"]
    motion_row = page.rows["app_motion"]
    width = app.main.width()
    try:
        assert app.main_split is True
        motion_row.minimumSizeHint = lambda: QSize(width * 3 // 4, 40)        # (as `flow_main` reads it)
        page.restyle()
        wc.settle()
        assert app.main.width() == width and app.main_split is False
        assert len({page.rows[i].x() for i in ("text_size", "updates", "app_motion")}) == 1
        del motion_row.minimumSizeHint
        page.restyle()
        wc.settle()
        assert app.main_split is True
    finally:
        page.close()
        page.deleteLater()


def test_a_group_name_or_a_stacked_row_in_a_grid_goes_across_both_columns(qapp):
    """As the fold's two columns: a group's name (a label with no row) stands across, and the rows after it start a
    new line — never a name in a half cell beside a row."""
    slab, views = _slab("app", APP, picture=False)
    group = QLabel("UPDATES", slab.main)
    slab.place(group, list(r.id for r in catalog.rows("app")).index("updates") - 0.5, False)
    try:
        _laid(slab, 960)
        assert slab.main_split is True
        assert group.x() == views["text_size"].x() and group.width() > views["text_size"].width() * 1.5
        assert views["text_size"].geometry().bottom() < group.y() < views["updates"].y()
        assert views["updates"].y() == views["app_motion"].y()
    finally:
        slab.deleteLater()


# --- repaints: the test_wc_settings style ------------------------------------------------------------------------ #
@pytest.fixture(scope="module")
def wc_page(qapp, tmp_path_factory):
    with wc.module_env(tmp_path_factory, "settings_slab_layout"), pytest.MonkeyPatch.context() as mp:
        _roomy(mp)
        mode = motion.clock().mode
        was = mode.setting
        mode.set_setting("full")
        p, store = make_page(ROOMY, "ja", size=(1600, 760))
        wc.kept(p)
        wc.settle()
        p.store_ = store
        yield p
        wc.close_kept(p)
        mode.set_setting(was)


def _in_view(page, widget):
    page.scroll.ensureWidgetVisible(widget, 0, 150)
    wc.settle()
    return widget


def test_a_choice_in_the_grid_repaints_only_inside_its_own_row(wc_page, monkeypatch):
    """*Motion* pressed on another value, in App's 2 × 2: its own row repaints, nothing laid out again, no widget."""
    page = wc_page
    assert page.slabs["app"].main_split is True
    wc.home(monkeypatch, "settings_slab_layout")
    view = _in_view(page, page.rows["app_motion"])
    choice = view.controls[0]
    assert isinstance(choice, sc.Choice)
    before = choice.value()
    target = 1 if before == "full" else 0
    back = ("full", "reduced").index(before)
    try:
        with wc.measure(page) as w:
            QTest.mouseClick(choice, Qt.MouseButton.LeftButton, pos=choice._rects()[target].center().toPoint())
        assert choice.value() != before, w.report()
        assert w.paints_outside(view) == [], w.report()
        assert w.created == 0, w.report()
    finally:
        QTest.mouseClick(choice, Qt.MouseButton.LeftButton, pos=choice._rects()[back].center().toPoint())
        page.store_.land()
        wc.settle()


def test_a_switch_that_reflows_the_grid_repaints_nothing_above_its_chapter(wc_page, monkeypatch):
    """*Updates* Off and *Tell me* (*Motion* hides, `_roomy`): App's grid laid again (a row gone, then back) — the slab and the page below it
    repaint, nothing above the chapter; no widget made or deleted (hidden, never rebuilt)."""
    page = wc_page
    wc.home(monkeypatch, "settings_slab_layout")
    view = _in_view(page, page.rows["updates"])
    updates_choice = view.controls[0]
    slab = page.slabs["app"]
    bar = page.scroll.verticalScrollBar()          # App is the page's last chapter: kept off the scroll's end, so the
    bar.setValue(bar.maximum() - 160)              # grid's lost line never pulls the whole view down (a clamp)
    wc.settle()
    assert wc.rect_in_window(view).bottom() <= wc.rect_in_window(page.scroll.viewport()).bottom()
    top = wc.rect_in_window(slab.main).top()
    below = QRect(0, top, page.width(), page.height() - top)
    bar_rect = wc.rect_in_window(bar)
    try:
        for _ in range(2):
            with wc.measure(page) as w:
                change(updates_choice, "tell" if updates_choice.value() == "off" else "off")
            assert w.paints_outside_rect(below, bar_rect) == [], w.report()
            assert w.created == 0 and w.deleted == 0, w.report()
    finally:
        if updates_choice.value() == "off":
            change(updates_choice, "tell")
        page.store_.land()
        wc.settle()
