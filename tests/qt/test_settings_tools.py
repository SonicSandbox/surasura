"""Settings' Tools screen, the shelf (`app/qt/settings_tools.py`; Settings revamp S13, Tools r2): the tiles' states
(bright, dim, amber), the veiled tile, one panel open at a time under its own row, Esc / Back shutting it and never the
window, a search finding a tool by its name, and nothing read on this thread as Tools opens."""
import inspect
import threading
from types import SimpleNamespace

import pytest

from PyQt6.QtWidgets import QAbstractButton, QApplication

from app import theme
from app.qt import settings_page as sp
from app.qt import settings_tools as st
from app.qt import settings_tools_strings as T
from app.qt import shell
from app.services import tools_shelf
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, EVERYTHING, Recorder, make_page


def _tools(page):
    page.set_side("tools")
    page._finish_build_of("tools")
    slab = page.slabs["tools"]
    QApplication.processEvents()
    return slab


def _ukai(page, slab, fact):
    """Ukai's live read landed as `fact` (Live's own read wins over the slab's, as in the window)."""
    slab.facts["ukai"] = fact
    page.live.facts["ukai"] = fact
    slab.refresh()
    QApplication.processEvents()


def _page_with_router(language="ja"):
    """A page in a stand-in window: the shell's own Esc / Back router, the page its main window."""
    store = Recorder(dict(ALL_ON, target_language=language))
    router = shell.EscapeRouter(None)
    fake = SimpleNamespace(services=SimpleNamespace(settings=store), register_overlay=router.register)
    page = sp.SettingsPage(fake, language, found=EVERYTHING)
    router.main = page
    page.resize(1100, 700)
    page.show()
    assert wait_until(lambda: page.built, 20)
    return page, router


# --- the states ------------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_shelf_stands_each_found_tool_bright_and_ai_voice_only_for_a_japanese_library(qapp, language):
    page, store = make_page(ALL_ON, language)
    slab = _tools(page)
    shown = {tool for tool, tile in slab.tiles.items() if tile.isVisibleTo(page)}
    assert shown >= {"anki_miner", "hato", "piyo", "card_order", "backfill", "youtube", "tsubasa"}
    assert ("ai_voice" in shown) is (language == "ja")                # the voice reads Japanese
    assert slab.tiles["card_order"].state.level == tools_shelf.HERE
    assert slab.tiles["card_order"].toolTip().startswith(T.TOOLS["card_order"][0] + ": " + T.STATES["on"])
    assert page.slabs["tools"].veiled.isVisibleTo(page)
    assert store.calls == []                                          # the shelf writes nothing
    page.close()


def test_a_tool_not_on_this_computer_goes_dim_and_says_get(qapp):
    page, _store = make_page(ALL_ON, "ja", found=EVERYTHING - {"miner_found"})
    slab = _tools(page)
    tile = slab.tiles["anki_miner"]
    assert tile.isVisibleTo(page) and tile.state.level == tools_shelf.AWAY
    assert st.state_words(tile.state) == T.STATES["get"] and T.STATES["get"] in tile.toolTip()
    page.close()


def test_a_tool_that_needs_you_goes_amber_and_the_head_counts_it_while_the_tab_says_nothing(qapp):
    """Ukai unpaired: its tile amber, *1 needs you* beside *Your tools* (its tip names Ukai), the list's line marked;
    the side's tab carries no count (ruled). A press on the mark opens Ukai's panel."""
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    page.set_found("ukai_on", True)
    _ukai(page, slab, (None, 2))
    QApplication.processEvents()
    assert slab.tiles["ukai"].state.level == tools_shelf.NEEDS
    mark = slab.needs_mark
    assert mark.isVisibleTo(page) and mark.words == T.NEEDS_ONE and "Ukai" in mark.toolTip()
    assert page.tools_list.lines["ukai"].needs
    assert all("need" not in tab.text().lower() for tab in page.side_tabs.values())
    mark.click()
    assert slab.opened == "ukai"
    _ukai(page, slab, ({"version": "0.4.2"}, 0))                       # paired: the mark goes, still with its tip
    assert not mark.isVisibleTo(page) and mark.toolTip() == T.NEEDS_TIP_NONE
    page.close()


# --- the veiled tile ------------------------------------------------------------------------------------------------- #
def test_the_veiled_tile_has_no_name_no_words_no_colour_of_its_own_no_tip_and_takes_no_press(qapp):
    page, _store = make_page(ALL_ON, "ja")
    veiled = _tools(page).veiled
    assert not isinstance(veiled, QAbstractButton)
    assert veiled.accessibleName() == "" and veiled.toolTip() == "" and veiled.accessibleDescription() == ""
    assert veiled.focusPolicy() == st.Qt.FocusPolicy.NoFocus and not veiled.children()
    paint = inspect.getsource(st.VeiledTile)
    assert "QColor(" not in paint and "#" not in paint.split("def paintEvent")[1]   # the theme's own lines only
    page.close()


def test_a_tiles_stone_is_its_members_own_gem_else_sapphire(qapp):
    for tool in tools_shelf.TOOLS:
        assert st.gem_of(tool) == (theme.SUITE.get(tool) or theme.GEM["sapphire"]), tool


# --- one panel at a time ----------------------------------------------------------------------------------------------- #
def test_a_tile_opens_its_panel_under_its_own_row_another_shuts_it_and_again_shuts_it(qapp):
    page, store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert all(not p.isVisibleTo(page) for p in slab.panels.values())   # Tools opens with every panel shut
    slab.tiles["hato"].click()
    QApplication.processEvents()
    assert slab.panels["hato"].isVisibleTo(page) and page.rows["hato"].isVisibleTo(page)
    assert slab.tiles["hato"].opened and page.tools_list.lines["hato"].isChecked()
    apps_row, small_row = slab.lines[False], slab.lines[True]
    y = page._y_in_body
    assert y(apps_row) < y(slab.panels["hato"]) < y(small_row)        # under the apps' row, above the small tiles
    slab.tiles["card_order"].click()                                   # another: hato's shuts
    QApplication.processEvents()
    assert [t for t, p in slab.panels.items() if p.isVisibleTo(page)] == ["card_order"]
    assert y(slab.panels["card_order"]) > y(small_row)                 # under the small tiles' row
    slab.tiles["card_order"].click()                                   # again: shut
    assert slab.opened is None and not any(p.isVisibleTo(page) for p in slab.panels.values())
    slab.tiles["tsubasa"].click()                                      # ships inside Surasura: opens nothing
    assert slab.opened is None
    assert store.calls == []
    page.close()


def test_esc_and_back_shut_the_open_panel_and_never_the_window(qapp):
    page, router = _page_with_router("ja")
    slab = _tools(page)
    for back in (False, True):
        slab.tiles["piyo"].click()
        QApplication.processEvents()
        assert slab.panels["piyo"].isVisibleTo(page)
        assert router.escape(page, back=back) is True
        QApplication.processEvents()
        assert slab.opened is None and not slab.panels["piyo"].isVisibleTo(page)
        assert page.isVisible()
    assert router.escape(page, back=False) is False                    # nothing open: Esc goes on, the window stays
    assert page.isVisible()
    page.close()


# --- search ------------------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_search_finds_tsubasa_and_backfill_by_their_names(qapp, language):
    page, _store = make_page(ALL_ON, language)
    slab = _tools(page)
    page.search.edit.setText("tsubasa")
    QApplication.processEvents()
    assert slab.named("tsubasa") and slab.isVisibleTo(page)
    page.search.edit.setText("Backfill")
    QApplication.processEvents()
    assert slab.named("Backfill") and slab.panels["backfill"].isVisibleTo(page)
    assert slab.panels["backfill"].name.isVisibleTo(page)             # its name over it while the search stands
    page.search.edit.setText("")
    QApplication.processEvents()
    assert not slab.panels["backfill"].isVisibleTo(page)
    page.close()


# --- nothing read as it opens ----------------------------------------------------------------------------------------- #
def test_tools_reads_nothing_on_this_thread_as_it_opens(qapp, monkeypatch):
    """tsubasa's version is read once, on a worker, after the page's first build — never while the page is made or
    as Tools is switched to."""
    reads = []
    monkeypatch.setattr(st, "tsubasa_version", lambda: reads.append(threading.current_thread()) or "0.9.1")
    page, _store = make_page(ALL_ON, "ja", wait=False)
    assert reads == []
    assert wait_until(lambda: page.built, 20)
    _tools(page)
    assert wait_until(lambda: page.slabs["tools"].facts.get("tsubasa") == "0.9.1", 5)
    assert len(reads) == 1 and reads[0] is not threading.main_thread()
    assert page.slabs["tools"].tiles["tsubasa"].state.value == "0.9.1"
    page.close()
