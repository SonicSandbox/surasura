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
