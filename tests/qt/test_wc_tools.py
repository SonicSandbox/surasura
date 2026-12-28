"""Work counts on Settings' Tools screen and each tool's panel (COUNT-PAGES, 2026-12-22; the rules in
`tests/qt/work_counts.py`): what a tile's press, its panel shut and a notch cost — counted, never timed. What a wrong
answer would cost a learner: a page laid out again for every tool, or a panel made anew at each press.
"""
import pytest

pytest.importorskip("PyQt6")
from app import theme
from tests.qt import work_counts as wc
from tests.qt.test_settings_page import ALL_ON, EVERYTHING, make_page
from tests.qt.test_settings_tools import _tools, _ukai
from tests.qt.test_wc_settings import _click


@pytest.fixture(scope="module")
def page(qapp, tmp_path_factory):
    with wc.module_env(tmp_path_factory, "tools"):
        p, store = make_page(ALL_ON, "ja", found=EVERYTHING | {"ukai_on"})
        wc.kept(p)
        p.store_ = store
        yield p
        wc.close_kept(p)


@pytest.fixture(autouse=True)
def _home(page, monkeypatch):
    wc.home(monkeypatch, "tools")
    yield
    page.slabs["tools"].open(None)
    page.scroll.verticalScrollBar().setValue(0)
    wc.settle()


def _all_shown(page):
    """Tools with every tile in, Ukai's live read landed."""
    slab = _tools(page)
    wc.rest(300)
    _ukai(page, (None, 0))
    wc.rest()
    assert [t for t in slab.panels if not slab.shelf[t].shows] == ["torii"]      # (no torii.json here: never shown)
    return slab


@wc.counts("app/qt/settings_tools.py:ToolsSlab", "open", "scroll")
def test_tools_shown_again_makes_nothing_and_a_notch_paints_the_strip_it_uncovers(page):
    slab = _all_shown(page)
    page.set_side("settings")
    wc.rest()
    with wc.measure(page) as w:
        page.set_side("tools")
        wc.rest()
    assert w.created == 0 and w.deleted == 0, w.report()
    slab.open("ukai")
    wc.rest(300)
    vp, bar = page.scroll.viewport(), page.scroll.verticalScrollBar()
    bar.setValue(0)
    wc.pointer_away(page.scroll)
    v0 = bar.value()
    with wc.measure(page) as w:
        wc.notch(page.scroll)                                     # (over a tile: the page under it takes it)
    moved = wc.exposed(v0, bar.value())
    assert moved > 0, w.report()
    assert w.union_in(wc.rect_in_window(vp)) <= (moved + wc.STRIP_SLACK_PX) * vp.width(), (moved, w.report())
    assert w.paints_outside(vp, bar) == [] and w.hints == 0 and w.created == 0, w.report()


@wc.counts("app/qt/settings_tools.py:ToolsSlab", "press")
@wc.counts("tools › anki_miner", "open", "press")
@wc.counts("tools › hato", "open", "press")
@wc.counts("tools › ukai", "open", "press")
@wc.counts("tools › piyo", "open", "press")
@wc.counts("tools › card_order", "open", "press")
@wc.counts("tools › backfill", "open", "press")
@wc.counts("tools › ai_voice", "open", "press")
@wc.counts("tools › youtube", "open", "press")
def test_each_tools_panel_opens_and_shuts_in_one_pass_making_nothing_and_painting_nothing_above_it(page):
    slab = _all_shown(page)
    wrong = []
    for tool, panel in slab.panels.items():
        if tool in ("tsubasa", "torii"):                          # (nothing to set: its tile opens nothing, below)
            continue
        slab.open(tool)                                           # (shown once: what it reads is in, unmeasured)
        wc.rest(200)
        page.scroll.ensureWidgetVisible(slab.tiles[tool], 0, 150)
        wc.settle()
        for move in ("shut", "open"):
            wc.pointer_away(page.scroll)
            before = page.scroll.verticalScrollBar().value()
            with wc.measure(page) as w:
                _click(slab.tiles[tool])
                wc.rest(200)
            assert panel.isHidden() == (move == "shut"), (tool, w.report())
            unit = wc.one_pass(page.body, page)                       # (the page as the press left it)
            held = page.scroll.verticalScrollBar().value() == before      # (a page that glided moved what it shows)
            # (R4: its tile, what stands under its row of tiles, the bar's length; the list beside it marks its line)
            view, line = wc.rect_in_window(page.scroll), wc.rect_in_window(slab.tiles[tool].parentWidget())
            edge = theme.RADII["r"] + 2                               # (the slab's bottom border, moved: `Slab.resizeEvent`)
            under = max(line.bottom() + 1 - edge, view.top())
            out = w.paints_outside_rect(view.adjusted(0, under - view.top(), 0, 0),
                                        wc.rect_in_window(slab.tiles[tool]), wc.rect_in_window(page.tools_list),
                                        wc.rect_in_window(page.scroll.verticalScrollBar()))
            if (w.created or w.deleted or out or w.hints > unit * wc.PASS_SLACK
                    or w.most_moved()[0] > wc.MOVES_PER_PASS + (0 if held else 1)):
                wrong.append((tool, move, unit, out[:3], w.report()))
    assert not wrong, "\n".join(map(str, wrong))


def test_a_page_grown_past_its_view_and_back_keeps_its_width_and_shows_no_bar_it_cant_use(page):
    """The cause of the page painted anew at each press: its scroll bar came and went with the panel, so every tile
    was laid out 10 px a page narrower, then wider. Its room is kept; with nothing to scroll it draws nothing."""
    slab, bar = _all_shown(page), page.scroll.verticalScrollBar()
    slab.open(None)
    wc.rest(200)
    width, tile = page.body.width(), slab.tiles["hato"].size()
    assert bar.maximum() == 0, bar.maximum()                      # (every panel shut: the page fits)
    ground = bar.grab().toImage()
    at = {ground.pixel(x, y) for x in range(ground.width()) for y in range(0, ground.height(), 7)}
    assert len(at) == 1, "the bar is drawn with nothing to scroll"
    slab.open("hato")
    wc.rest(200)
    assert bar.maximum() > 0
    assert (page.body.width(), slab.tiles["hato"].size()) == (width, tile)


def test_a_panels_rows_have_their_height_in_the_turn_it_opens(page):
    """Its rows take their width as the panel opens, and a wrapped line's height follows its width: without a second
    look in the same turn, YouTube's and AI voice's rows kept the height of a narrow row until the next one (the page's
    scroll bar coming in used to lay them out again by luck)."""
    slab, seen, late = _all_shown(page), 0, []
    for tool, panel in slab.panels.items():
        slab.open(None)
        wc.rest(60)
        slab.open(tool)
        if tool in ("tsubasa", "torii"):                          # (nothing to open)
            continue
        assert slab.opened == tool
        for row in panel.shown_rows():
            if row.isVisible() and row.hasHeightForWidth():
                seen += 1
                if row.height() != row.heightForWidth(row.width()):
                    late.append((tool, row.row.id, row.height(), row.heightForWidth(row.width())))
    assert seen > 5 and not late, (seen, late)


@pytest.mark.parametrize("tool", ["tsubasa", "torii"])
def test_a_tile_with_nothing_to_set_opens_nothing_and_lays_nothing_out(page, tool):
    slab = _all_shown(page)
    slab.set_fact("torii", "0.1.0" if tool == "torii" else None)
    wc.rest(200)
    page.scroll.ensureWidgetVisible(slab.tiles[tool], 0, 150)
    wc.pointer_away(page.scroll)
    with wc.measure(page) as w:
        _click(slab.tiles[tool])
    assert slab.panels[tool].isHidden() and w.hints == 0 and w.created == 0, w.report()
    assert w.paints_outside(slab.tiles[tool]) == [], w.report()
    slab.set_fact("torii", None)


@wc.counts("tools › torii", "open", "press")
def test_a_search_shows_toriis_one_line_and_takes_it_away_making_nothing(page):
    """Its tile opens nothing: its panel (one line, why there is nothing to set) stands only while a search names it."""
    slab = _all_shown(page)
    slab.set_fact("torii", "0.1.0")
    page.search.edit.setText("Torii")                             # (once unmeasured: what a search builds is in)
    wc.rest(200)
    page.search.edit.setText("")
    wc.rest(200)
    for text, hidden in (("Torii", False), ("", True)):
        with wc.measure(page) as w:
            page.search.edit.setText(text)
            wc.rest(200)
        assert slab.panels["torii"].isHidden() is hidden and w.created == 0, w.report()
    slab.set_fact("torii", None)
