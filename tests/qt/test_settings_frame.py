"""The Settings page's frame (the Settings revamp, S3; DESIGN-LANGUAGE § 2.1–2.2, r7's page, Tools r2's switch): the
route on top, the *Settings · Tools* switch, the quiet list.

What a wrong answer would cost: a route stone that says another chapter's answer, or whose press lands nowhere (Card with
順 and Connect off showed an empty chapter); Tools' rows on the Settings scroll again (順's switch at the page's end:
turning it off moved the page under the hand, S2 row 11); a search that only finds what the side shown holds; a reveal
of a Tools row that glides to a slab on the screen not shown; a list line that shows its answer always (r7: names only,
the answer on hover) or reads a stale one.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, QPointF
from PyQt6.QtGui import QEnterEvent
from PyQt6.QtWidgets import QApplication

from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, make_page


def _enter(widget):
    QApplication.sendEvent(widget, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(widget.mapToGlobal(
        widget.rect().topLeft()).toPointF() + QPointF(5, 5))))


# --- the route ------------------------------------------------------------------------------------------------------ #
def test_the_route_is_eight_stones_in_its_order_each_saying_its_chapters_answer(qapp):
    """Eight stones, the route's order; each stone's answer is `route_answers`' for its chapter (the same words the
    catalog gives, never a neighbour's), and its tooltip names the stone first."""
    page, store = make_page(ALL_ON, "ja")
    assert list(page.route.stones) == list(catalog.ROUTE) and len(catalog.ROUTE) == 8
    want = dict(catalog.route_answers(store.get(), "ja", page._figures()))
    for chapter, stone in page.route.stones.items():
        assert stone.answer == want[chapter]
        assert stone.toolTip().startswith(S.ROUTE_NAMES[chapter])
        assert stone.accessibleName() == S.ROUTE_NAMES[chapter]
    assert page.route.isVisibleTo(page)


def test_a_long_answer_never_widens_the_route_past_its_stones_least(qapp):
    """A stone elides its answer to its width, so the route asks only its stones' least widths: before, a button's
    own policy made each whole answer the least, and the eight answers at Large widened the page past its view."""
    page, _store = make_page(ALL_ON, "ja")
    least = page.route.layout().minimumSize().width()
    for chapter, stone in page.route.stones.items():
        stone.set_answer("14〜30字の文・ふつうの長さ、字幕と本と記事から" * 3, "cut")
        stone.updateGeometry()
    QApplication.processEvents()
    assert page.route.layout().minimumSize().width() == least
    assert least <= max(page.route.head.minimumSizeHint().width() + page.route.walk_button.minimumSizeHint().width(),
                        sum(s.minimumSizeHint().width() for s in page.route.stones.values())) + 40


def test_route_stones_draw_at_r7s_size_and_an_answered_one_paints_its_answer_under_its_name(qapp):
    """r7 draws each stone in a 28-unit box (`viewBox="-14 -14 28 28"`) in its 36 px: a stone ~16–20 px, the ring ~31.
    Before, each stone was stretched to fill the box (~34 px, about twice r7's). The answer line: a cut stone's only
    (r7 hides a ring's or a rock's, keeping its room), drawn under the name."""
    from app.qt.settings_frame import _stone
    page, _store = make_page(ALL_ON, "ja")
    stone = page.route.stones["level"]
    k = stone.stone_scale()
    assert k == pytest.approx(stone.stone_height() / 28)                     # r7's box, at every text size
    for state in ("cut", "rock"):
        for seed in range(1, 9):
            x0, y0, x1, y1 = _stone(state, seed)[1]
            share = max(x1 - x0, y1 - y0) * k / stone.stone_height()
            assert 0.45 <= share <= 0.7, (state, seed, share)                # (was 1.0: every stone filled its box)
    x0, _y0, x1, _y1 = _stone("ring", 1)[1]
    assert (x1 - x0) * k <= stone.stone_height()                             # the ring stays inside its box
    stone.resize(stone.sizeHint())
    stone.set_answer("", "cut")
    bare = stone.grab().toImage()
    stone.set_answer("ふつう", "cut")
    assert stone.said() == "ふつう"
    said = stone.grab().toImage()
    under = range(stone.height() - 12, stone.height())                       # the answer's line, under the name
    assert any(bare.pixel(x, y) != said.pixel(x, y) for x in range(stone.width()) for y in under)
    stone.set_answer("ふつう", "rock")
    assert stone.said() == ""                                                # to come: no answer under it (r7)


def test_a_write_moves_only_its_stones_answer(qapp):
    """Spoilers' answer follows a value written from elsewhere; the other stones keep theirs (nothing else repainted)."""
    page, store = make_page(dict(ALL_ON, logic={"spoilers": "allowed"}), "ja")
    before = {c: s.answer for c, s in page.route.stones.items()}
    store.outside({"logic.spoilers": "none"})
    QApplication.processEvents()
    after = {c: s.answer for c, s in page.route.stones.items()}
    moved = [c for c in catalog.ROUTE if before[c] != after[c]]
    assert moved == ["spoil"], moved


def test_a_stones_press_goes_to_its_chapter(qapp):
    page, _store = make_page(ALL_ON, "ja")
    page.route.stones["spoil"].click()
    assert page.side == "settings"
    assert wait_until(lambda: page.nav["spoil"].isChecked(), 5)


def test_card_with_junban_and_connect_off_falls_back_to_junbans_switch_on_tools(qapp):
    """Card look shows nothing while 順 and Connect are off: its stone's press lands on 順's switch (Tools' screen),
    never on an empty chapter (716d6ffc)."""
    page, _store = make_page(dict(ALL_ON, enable_junban=False, connect_enabled=False), "ja")
    page.route.stones["card"].click()
    assert page.side == "tools"
    view = page.rows["enable_junban"]
    assert wait_until(lambda: view.isVisibleTo(page), 5)


# --- the switch ----------------------------------------------------------------------------------------------------- #
def test_tools_rows_stand_only_on_tools_screen_and_the_chapters_only_on_settings(qapp):
    page, _store = make_page(ALL_ON, "ja")
    assert page.side == "settings" and page.side_tabs["settings"].isChecked()
    assert not page.slabs["tools"].isVisibleTo(page) and page.slabs["know"].isVisibleTo(page)
    page.side_tabs["tools"].click()
    QApplication.processEvents()
    assert page.side == "tools" and page.side_tabs["tools"].isChecked() and not page.side_tabs["settings"].isChecked()
    assert page.slabs["tools"].isVisibleTo(page)
    assert not any(page.slabs[c].isVisibleTo(page) for c in catalog.CHAPTERS)
    assert not page.route.isVisibleTo(page)                   # the route is the Settings side's
    assert not any(b.isChecked() for b in page.nav.values())  # no chapter lit on Tools
    page.side_tabs["settings"].click()
    QApplication.processEvents()
    assert not page.slabs["tools"].isVisibleTo(page) and page.route.isVisibleTo(page)


def test_a_search_shows_its_matches_on_both_sides(qapp):
    """順 (Tools) and a chapter's row both found from the Settings side: a search is never one screen's."""
    page, _store = make_page(ALL_ON, "ja")
    page.search.edit.setText("順")
    QApplication.processEvents()
    assert page.slabs["tools"].isVisibleTo(page)
    assert page.rows["enable_junban"].isVisibleTo(page)
    assert not page.route.isVisibleTo(page)                   # the route steps aside while a search stands
    page.search.edit.clear()
    QApplication.processEvents()
    assert not page.slabs["tools"].isVisibleTo(page) and page.route.isVisibleTo(page)


def test_a_reveal_of_a_tools_row_switches_to_tools_and_back(qapp):
    page, _store = make_page(ALL_ON, "ja")
    assert page.reveal("enable_junban")
    assert page.side == "tools" and page.side_tabs["tools"].isChecked()
    assert wait_until(lambda: page.rows["enable_junban"].isVisibleTo(page), 5)
    assert page.reveal("known")
    assert page.side == "settings"


def test_the_switch_names_its_sides_and_carries_tips(qapp):
    page, _store = make_page(ALL_ON, "ja")
    tabs = page.side_tabs
    assert (tabs["settings"].text(), tabs["tools"].text()) == (S.SWITCH_SETTINGS, S.SWITCH_TOOLS)
    assert tabs["settings"].toolTip() == S.SWITCH_SETTINGS_TIP and tabs["tools"].toolTip() == S.SWITCH_TOOLS_TIP


# --- the quiet list ------------------------------------------------------------------------------------------------- #
def test_the_quiet_list_is_names_only_under_the_acts_heads(qapp):
    page, _store = make_page(ALL_ON, "ja")
    assert list(page.nav) == list(catalog.CHAPTERS)            # no Tools, no ★ Your setup line
    for act, chapters in catalog.ACTS:
        assert page.nav_heads[act].text() == S.HEADS[act].upper()
        for chapter in chapters:
            line = page.nav[chapter]
            assert line.text() == S.SECTIONS[chapter].replace("&", "&&") and line.icon().isNull()
            assert line.answer == ""                          # nothing said until the pointer comes


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_list_line_shows_its_chapters_answer_on_hover_read_fresh(qapp, language):
    """The answer is asked as the pointer comes in (`catalog.answers`), so a value written since shows its new words."""
    page, store = make_page(dict(ALL_ON, logic={"spoilers": "allowed"}), language)
    line = page.nav["spoil"]
    _enter(line)
    first = line.answer
    assert first and first == catalog.answers(store.get(), language, page._figures())["spoil"]
    store.outside({"logic.spoilers": "none"})
    QApplication.sendEvent(line, QEvent(QEvent.Type.Leave))
    _enter(line)
    assert line.answer != first
    assert line.answer == catalog.answers(store.get(), language, page._figures())["spoil"]


def test_a_hover_that_cannot_read_its_answer_says_nothing(qapp, monkeypatch):
    page, _store = make_page(ALL_ON, "ja")
    monkeypatch.setattr(catalog, "answers", lambda *a, **k: (_ for _ in ()).throw(ValueError("hand-edited")))
    assert page.answer_of("level") == ""


# --- the review's (S3 register) -------------------------------------------------------------------------------------- #
def test_shelf_counts_the_folders_only_once_a_listing_landed_and_follows_each_listing(qapp):
    """Before the library's listing lands the shell's sources are () — *0 folders* would be a guess, so Shelf says
    nothing; each listing (`sources_seen`) reads it again."""
    from types import SimpleNamespace
    from PyQt6.QtCore import QObject, pyqtSignal
    from app.qt import settings_page as sp
    from tests.qt.test_settings_page import EVERYTHING, Recorder

    class Shell(QObject):
        sources_seen = pyqtSignal(object)

    shell = Shell()
    shell.services = SimpleNamespace(settings=Recorder(dict(ALL_ON, target_language="ja")))
    shell.sources, shell.sources_listed = (), False
    page = sp.SettingsPage(shell, "ja", found=EVERYTHING)
    page.resize(1100, 700)
    page.show()
    assert wait_until(lambda: page.built, 20)
    assert page.route.stones["library"].answer == ""
    shell.sources = ({"id": 1, "path": "E:\\アニメ"}, {"id": 2, "path": "D:\\動画\\日本語"})
    shell.sources_listed = True
    shell.sources_seen.emit({"language": "ja", "sources": list(shell.sources)})
    assert page.route.stones["library"].answer == S.ANSWERS["library"].format(n=2)


def test_the_switch_a_stone_and_a_hover_write_nothing(qapp):
    page, store = make_page(ALL_ON, "ja")
    page.set_side("tools")
    page.set_side("settings")
    page.route.stones["level"].click()
    _enter(page.nav["length"])
    QApplication.processEvents()
    assert store.calls == []


def test_a_list_line_pressed_on_tools_goes_back_to_settings_and_lands(qapp):
    page, _store = make_page(ALL_ON, "ja")
    page.set_side("tools")
    page.nav["spoil"].click()
    assert page.side == "settings" and page.slabs["spoil"].isVisibleTo(page)
    assert wait_until(lambda: page.nav["spoil"].isChecked(), 5)


def test_tab_meets_the_folds_handle_before_its_rows_and_reset_last(qapp):
    page, _store = make_page(ALL_ON, "ja")
    page.fold("level")
    slab = page.slabs["level"]
    seen, w = [], slab.more
    for _ in range(80):
        seen.append(w)
        if w is slab.reset:
            break
        w = w.nextInFocusChain()
    assert seen[-1] is slab.reset, "Reset this chapter follows its fold's rows"
    folded = [r.id for r in catalog.rows("level") if r.adv and r.id in page.rows]
    inside = {r for r in folded if any(page.rows[r].isAncestorOf(x) for x in seen)}
    assert inside, "the fold's rows come between the handle and Reset"


def test_the_quiet_list_never_sets_the_pages_least_height_and_its_switch_keeps_its_words_at_large(qapp):
    """At Large text the list is taller than the page in a short window (1024 × 720 less the header and footer): it
    scrolls under the switch, never making the window taller than the screen allows (670 / 770 px of least height
    before), and the switch is never squeezed under its words (a live text size left it 14 px tall)."""
    from app.qt import style
    page, _store = make_page(ALL_ON, "ja", size=(1024, 560))
    try:
        style.apply(qapp, "night", "L", "ja")
        page.restyle()
        QApplication.processEvents()
        assert page.minimumSizeHint().height() < 400
        for tab in page.side_tabs.values():
            assert tab.height() >= tab.sizeHint().height()
        page.go_to("app")
        assert wait_until(lambda: page.nav["app"].isChecked(), 5)
        line, view = page.nav["app"], page.list_scroll.viewport()
        top = line.mapTo(view, line.rect().topLeft()).y()
        assert 0 <= top and top + line.height() <= view.height()       # the lit line in sight in its list
    finally:
        style.apply(qapp, "night", "M", "ja")


# --- a chapter's picture (S5) ---------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("picture", ["know_picture", "length_picture", "app_picture"])
def test_a_pictures_row_is_its_slot_alone_across_the_row(qapp, picture):
    """A chapter's picture row shows no label, ? or help (the slab's question is its title, r7) and its slot spans the
    row's whole width at any width — a picture drawn beside a label would repeat the question and halve the drawing."""
    from PyQt6.QtWidgets import QLabel
    from app.qt.settings_page import RowView
    row = catalog.ROW[picture]
    view = RowView(row)
    drawing = QLabel("少年は首を傾げた。", view.slot)
    view.slot.layout().addWidget(drawing)
    view.set_words(row.label, "a help line no picture shows")
    for width in (420, 960):
        view.resize(width, 160)
        view.show()
        QApplication.processEvents()
        assert view.label.isHidden() and view.help.isHidden() and view.mark.isHidden() and view.tag.isHidden()
        m = view.layout().contentsMargins()
        assert view.slot.width() == width - m.left() - m.right(), (width, view.slot.width())
        assert view.stacked is True
    view.deleteLater()
