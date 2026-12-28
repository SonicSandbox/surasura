"""Settings' Tools screen, the shelf (`app/qt/settings_tools.py`; Settings revamp S13, Tools r2): the tiles' states
(bright, dim, amber), the veiled tile, one panel open at a time under its own row, Esc / Back shutting it and never the
window, a search finding a tool by its name, and nothing read on this thread as Tools opens."""
import inspect
import threading
from types import SimpleNamespace

import pytest

from PyQt6.QtWidgets import QAbstractButton, QApplication, QLabel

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


def _ukai(page, fact):
    """Ukai's live read landed as `fact`: Live keeps it and says so (`moved`) — the shelf follows that signal alone."""
    page.live.facts["ukai"] = fact
    page.live.moved.emit("ukai")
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
    _ukai(page, (None, 2))
    QApplication.processEvents()
    assert slab.tiles["ukai"].state.level == tools_shelf.NEEDS
    mark = slab.needs_mark
    assert mark.isVisibleTo(page) and mark.words == T.NEEDS_ONE and "Ukai" in mark.toolTip()
    assert page.tools_list.lines["ukai"].needs
    assert all("need" not in tab.text().lower() for tab in page.side_tabs.values())
    mark.click()
    assert slab.opened == "ukai"
    _ukai(page, ({"version": "0.4.2"}, 0))                       # paired: the mark goes, still with its tip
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
    assert slab.named("tsubasa") and slab.panels["tsubasa"].isVisibleTo(page)
    assert slab.panels["tsubasa"].said.isVisibleTo(page) and slab.panels["tsubasa"].said.text() == T.NOTHING_TO_SET
    assert not slab.panels["hato"].isVisibleTo(page)                   # only what the search found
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


def test_a_search_over_an_open_panel_shows_its_matches_then_gives_the_open_panel_back(qapp):
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    slab.tiles["hato"].click()
    page.search.edit.setText("Backfill")                               # another tool, by its name
    QApplication.processEvents()
    assert slab.panels["backfill"].isVisibleTo(page) and not slab.panels["hato"].isVisibleTo(page)
    assert router_free_shut(slab) is None                               # Esc's hook stands down while searching
    page.search.edit.setText("")
    QApplication.processEvents()
    assert slab.opened == "hato" and slab.panels["hato"].isVisibleTo(page)
    assert [t for t, p in slab.panels.items() if p.isVisibleTo(page)] == ["hato"]
    page.close()


def router_free_shut(slab):
    """Shut as Esc would while a search stands: nothing happens (the search field keeps its Esc)."""
    slab.shut()
    return None if slab.opened == "hato" else slab.opened


def test_a_reveal_of_a_tools_row_opens_its_panel_and_of_tools_itself_lands_on_the_shelf(qapp):
    page, _store = make_page(ALL_ON, "ja")
    assert page.reveal("junban_phrases")
    QApplication.processEvents()
    slab = page.slabs["tools"]
    assert page.side == "tools" and slab.opened == "card_order"
    assert page.rows["junban_phrases"].isVisibleTo(page)
    slab.open(None)
    assert page.reveal("tools") and slab.opened is None                # the chapter: its shelf, no panel forced open
    page.close()


def test_a_panel_never_opens_under_a_tile_off_the_shelf(qapp):
    """AI voice in a Chinese library: its tile is gone, so neither a press nor a reveal opens its panel."""
    page, _store = make_page(ALL_ON, "zh")
    slab = _tools(page)
    st.open_tool(page, "ai_voice")
    slab.show_row("ai_audio")
    assert slab.opened is None and not slab.panels["ai_voice"].isVisibleTo(page)
    page.close()


@pytest.mark.parametrize("found, state", [(False, "not_found"), (None, "")])
def test_tsubasa_not_found_goes_dim_and_a_failed_look_says_nothing(qapp, monkeypatch, found, state):
    monkeypatch.setattr(st, "tsubasa_version", lambda: found)
    page, _store = make_page(ALL_ON, "zh")
    slab = _tools(page)
    assert wait_until(lambda: "tsubasa" in slab.facts, 5)
    QApplication.processEvents()
    tile = slab.tiles["tsubasa"]
    assert tile.state.say == state
    assert tile.state.level == (tools_shelf.AWAY if found is False else None)
    page.close()


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_torii_has_its_tile_and_line_where_it_is_found_and_none_without(qapp, monkeypatch, lang):
    """Read on a worker, as tsubasa's version; nothing to set, so its tile opens nothing."""
    asked = []
    for found in (None, "0.1.0"):
        monkeypatch.setattr(st, "torii_version", lambda: asked.append(threading.current_thread()) or found)
        page, _store = make_page(ALL_ON, lang)
        slab = _tools(page)
        assert wait_until(lambda: slab.first_done and len(asked) == (1 if found is None else 2), 5)
        assert wait_until(lambda: slab.facts.get("torii") == found, 5)
        QApplication.processEvents()
        tile, line = slab.tiles["torii"], page.tools_list.lines["torii"]
        assert tile.isHidden() is line.isHidden() is (found is None)
        if found is not None:
            assert T.STATES["reads"] in tile.toolTip() and tile.accessibleName() == "Torii"
            tile.click()
            assert slab.opened is None and not slab.panels["torii"].isVisibleTo(page)
        page.close()
    assert threading.main_thread() not in asked


# --- S14: the panels -------------------------------------------------------------------------------------------------- #
def _open(page, tool):
    slab = _tools(page)
    slab.open(tool)
    QApplication.processEvents()
    return slab, slab.panels[tool]


def test_every_tools_row_stands_in_its_own_tools_panel_and_still_writes_its_own_key(qapp):
    """The rows moved from Connections are the catalog's own (`ROWS_OF`): each lands in its tool's panel, in its place
    there (`PLACE_OF`), and a press writes the key it always wrote (export / import and the targets guard unchanged)."""
    page, store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    for row_id, tool in st.TOOL_OF.items():
        view = page.rows.get(row_id)
        if view is None:                                   # Ukai's three: not in the catalog yet (UKAI-SYNC-2WAY)
            assert row_id in T.UKAI_ROWS
            continue
        assert slab.panels[tool].isAncestorOf(view), row_id
        place = st.PLACE_OF.get(row_id, "rows")
        layout = slab.panels[tool].places[place]
        assert any(layout.itemAt(i).widget() is view for i in range(layout.count())), (row_id, place)
    # every switch among them, pressed in its panel, writes the one key it always wrote
    toggles = [r for r in st.TOOL_OF if r in sp.catalog.ROW and sp.catalog.ROW[r].kind == "toggle"]
    assert len(toggles) >= 6
    pressed = 0
    for row_id in toggles:
        st.open_tool(page, st.TOOL_OF[row_id], fold=True)
        view = page.rows[row_id]
        if view.isHidden() or not view.controls:
            continue
        store.calls.clear()
        view.controls[0]._toggle()                                  # a press (Space): the switch flips
        QApplication.processEvents()
        assert [set(changes) for changes, _update in store.calls] == [set(sp.catalog.ROW[row_id].keys)], row_id
        pressed += 1
    assert pressed >= 4                                             # the ones shown with ALL_ON, each pressed
    page.close()


def test_card_orders_switch_stands_in_sight_and_its_other_rows_wait_in_the_panels_fold(qapp):
    page, _store = make_page(ALL_ON, "ja")
    slab, panel = _open(page, "card_order")
    assert page.rows["enable_junban"].isVisibleTo(page)
    assert not panel.fold.isVisibleTo(page) and panel.more.isVisibleTo(page)
    shown = [r for r in st.ROWS_OF["card_order"][1:] if not page.rows[r].isHidden()]
    assert panel.more.count == len(shown) > 0                       # ⁂ N: the rows the fold holds, as shown now
    panel.more.click()
    QApplication.processEvents()
    assert panel.fold.isVisibleTo(page) and all(page.rows[r].isVisibleTo(page) for r in shown)
    panel.more.click()                                              # again: shut
    QApplication.processEvents()
    assert not panel.fold.isVisibleTo(page)
    # a search finds a folded row: the fold stands open for it, its handle aside
    page.search.edit.setText("auto")
    assert wait_until(lambda: panel.fold.isVisibleTo(page), 5)
    assert not panel.more.isVisibleTo(page)
    page.close()


def test_the_folds_handle_shown_again_is_placed_once_at_its_own_height(qapp, monkeypatch):
    """*Junban* off empties Card order's fold (its handle hidden), on brings it back: the handle comes back at its own
    height, placed once in the page's pass. (S14 core 4/8: its foot was laid out at the foot's old height first,
    squeezing the handle, then grown by the panel: moved three times on a cold page.)"""
    from PyQt6.QtCore import QEvent, QObject
    from tests.qt.test_settings_page import change

    class Geometry(QObject):
        def __init__(self):
            super().__init__()
            self.heights = []

        def eventFilter(self, obj, event):
            if event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
                self.heights.append(obj.height())
            return False

    from app.qt import windows
    # (no window's door here: *Put back*'s row stands in the fold whatever Junban says once another file's windows
    # were found — the fold must empty with Junban)
    monkeypatch.setattr(windows, "available", lambda *_a, **_k: False)
    page, _store = make_page(ALL_ON, "ja")
    slab, panel = _open(page, "card_order")
    toggle = page.rows["enable_junban"].controls[0]
    tall = panel.more.height()
    change(toggle, False)
    QApplication.processEvents()
    assert not panel.more.isVisibleTo(page)
    seen = Geometry()
    panel.more.installEventFilter(seen)
    change(toggle, True)
    QApplication.processEvents()
    panel.more.removeEventFilter(seen)
    assert panel.more.isVisibleTo(page) and panel.more.height() == tall
    assert len(seen.heights) <= 2 and all(h == tall for h in seen.heights), seen.heights   # (a move + its resize)
    page.close()


def test_ukais_panel_unpaired_shows_its_pairing_and_its_three_settings_waiting_with_no_control(qapp):
    page, store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    page.set_found("ukai_on", True)                                # the door's Ukai class on: its tile stands
    _ukai(page, (None, 0))
    slab.open("ukai")
    QApplication.processEvents()
    panel = slab.panels["ukai"]
    assert panel.picture.isAncestorOf(page.rows["ukai"])           # the pairing stands in the picture
    assert panel.picture.stones.at == 0                              # nothing read says Ukai is in the browser
    assert panel.foot_words.text() == T.FOOT["browser"]
    waiting = [r for r in T.UKAI_ROWS if r not in sp.catalog.ROW]
    assert sorted(slab.ukai_waiting) == sorted(waiting)
    for row_id, line in slab.ukai_waiting.items():
        assert line.isVisibleTo(page)
        assert not line.findChildren(QAbstractButton)                # nothing to press: no key is written
        texts = [w.text() for w in line.findChildren(QLabel)]
        assert texts == [T.UKAI_ROWS[row_id], T.UKAI_NOT_YET]
    _ukai(page, ({"version": "1.0.2"}, 12))
    assert panel.picture.stones.at == 3 and panel.foot_words.text() == "Paired · 1.0.2"
    assert store.calls == []
    page.close()


def test_anki_miners_stones_light_in_sapphire_as_its_card_checks_and_say_each_step_on_hover(qapp):
    page, _store = make_page(ALL_ON, "ja")
    slab, panel = _open(page, "anki_miner")
    stones = panel.picture.stones
    assert stones.at is None and "not read yet" in stones.toolTip()
    slab.set_fact("miner", {"anki_miner": "ok", "anki_miner_version": "ok", "anki_miner_profile": "needs-you"})
    assert stones.at == 2
    assert stones.toolTip().splitlines() == ["Installed: done", "Up to date: done", "Profile: next", "Set up: not yet"]
    assert st.gem_of("anki_miner") == theme.GEM["sapphire"] and st.gem_of("ukai") == theme.SUITE["ukai"]
    page.close()


def test_ai_voice_stands_by_place_and_its_voices_are_read_on_a_worker_after_the_first_build(qapp, monkeypatch):
    reads = []
    monkeypatch.setattr(st, "listening_voices",
                        lambda: reads.append(threading.current_thread()) or ["Woman, 20s", "Man, 30s"])
    page, _store = make_page(ALL_ON, "ja", wait=False)
    assert reads == []
    assert wait_until(lambda: page.built, 20)
    slab, panel = _open(page, "ai_voice")
    assert [h.text() for h in panel.heads] == [T.VOICE_PLACES["cards"], T.VOICE_PLACES["rounds"]]
    assert wait_until(lambda: panel.voices.text() == "Woman, 20s · Man, 30s", 5)
    assert reads and all(t is not threading.main_thread() for t in reads)
    panel.rounds_door.click()                                       # Piyo's door: Piyo's panel
    QApplication.processEvents()
    assert slab.opened == "piyo"
    page.close()


def test_a_long_name_at_large_text_drops_its_small_word_then_elides_and_never_runs_past_the_tile(qapp):
    tile = st.Tile("ukai", False)
    full = st.QFontMetricsF(st.sc._font("settings-tile-name")).horizontalAdvance("Ukai")
    assert tile.fit_name(1000) == ("Ukai", "鵜飼")
    name, extra = tile.fit_name(full + 2)
    assert (name, extra) == ("Ukai", "")                            # the native name goes first
    name, extra = tile.fit_name(full / 2)
    assert name.endswith("…") and extra == ""


def test_tools_opens_with_no_call_off_the_machine(qapp, monkeypatch):
    """Network guard: making the page, switching to Tools and opening every panel connects nowhere."""
    import socket
    calls = []
    monkeypatch.setattr(socket.socket, "connect", lambda self, *a: calls.append(a))
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: calls.append(a))
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    for tool in slab.panels:
        slab.open(tool)
        QApplication.processEvents()
    assert wait_until(lambda: "tsubasa" in slab.facts and slab.voices_asked, 10)   # the worker reads done too
    for _ in range(20):
        QApplication.processEvents()
    assert calls == []
    page.close()


def test_the_listening_voices_are_read_when_the_pages_look_answers_after_the_first_build(qapp, monkeypatch):
    """The window makes the page with no look handed in: AI voice's tile stands only once the look answers, and the
    voices are read then (once), never before the first build turn. The look finds the AI voice's module even where
    it isn't (GitHub's public checkout has no `modules/irodori`): the read after the look is what is proved here."""
    from app.qt import settings_catalog as catalog
    found = catalog.installed_modules
    monkeypatch.setattr(catalog, "installed_modules", lambda: found() | {"modules.irodori"})
    monkeypatch.setattr(st, "listening_voices", lambda: ["Woman, 20s"])
    page, _store = make_page(ALL_ON, "ja", found=None)
    slab = _tools(page)
    assert wait_until(lambda: slab.shelf["ai_voice"].shows, 20)
    assert wait_until(lambda: slab.panels["ai_voice"].voices.text() == "Woman, 20s", 10)
    page.close()


def test_ukais_rows_once_in_the_catalog_stand_under_its_sign(qapp):
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    page.set_found("ukai_on", True)
    _ukai(page, (None, 0))
    slab.open("ukai")
    panel = slab.panels["ukai"]
    landed = QLabel("a row UKAI-SYNC-2WAY lands")                   # where the page would place such a row
    panel.place(landed, 10_000, st.PLACE_OF["ukai_badge"])
    QApplication.processEvents()
    sign = panel.extra[0]
    assert page._y_in_body(sign) < page._y_in_body(landed)
    if "ukai_auto_record" in sp.catalog.ROW:     # train 146: the rows landed (the Ukai stack) — the catalog finds it
        assert not slab.ukai_waiting                                 # while paired, as the page shows it
        found = {"ukai_on", "ukai_paired"}
        assert "ukai_auto_record" in sp.catalog.find("Record by itself", {"connect_enabled": True}, "ja", found)
        # FRICTION-SETTINGS (UXDEBT-WEB 13): the clips are Connect's cards' — with Connect off it never shows
        assert "ukai_auto_record" not in sp.catalog.find("Record by itself", {}, "ja", found)
    else:
        assert slab.named("Record by itself")                      # a waiting row's name finds Ukai
    page.close()


def test_a_row_that_changed_while_its_panel_was_shut_opens_at_its_full_height(qapp):
    """Ukai pairs while its panel is shut (its *Forget Ukai* comes): opened, the row stands at its height for its
    width — the door never cut at its foot. (The unstyled test font fits it either way; the styled reproduction is
    the shot `reviews/s14-shots/s14-ukai-paired.png`.)"""
    page, _store = make_page(ALL_ON, "ja", size=(1280, 800))
    slab = _tools(page)
    page.set_found("ukai_on", True)
    _ukai(page, (None, 0))
    slab.open("ukai")
    QApplication.processEvents()
    slab.open(None)
    QApplication.processEvents()
    page.live._ukai({"version": "1.0.2"}, 12)                       # paired while shut: Live draws its row's part
    slab.open("ukai")
    row = page.rows["ukai"]
    door = [w for w in row.findChildren(QAbstractButton) if w.isVisible() and w.accessibleName()]
    picture = slab.panels["ukai"].picture
    assert door and wait_until(lambda: all(picture.rect().contains(w.mapTo(picture, w.rect().bottomRight()))
                                           and row.rect().contains(w.mapTo(row, w.rect().bottomRight()))
                                           for w in door), 3)
    page.close()
