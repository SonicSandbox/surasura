"""Work counts on Settings' Tools screen and each tool's panel (COUNT-PAGES, 2026-12-22; the rules in
`tests/qt/work_counts.py`): what a tile's press, its panel shut and a notch cost — counted, never timed. What a wrong
answer would cost a learner: a page laid out again for every tool, or a panel made anew at each press.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QRect

from tests.qt import work_counts as wc
from tests.qt.test_settings_page import ALL_ON, EVERYTHING, make_page
from tests.qt.test_settings_tools import _tools, _ukai
from tests.qt.test_wc_settings import _click, _wheel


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
    assert all(slab.shelf[tool].shows for tool in slab.panels), {t: slab.shelf[t].shows for t in slab.panels}
    return slab


@wc.counts("app/qt/settings_tools.py:ToolsSlab", "open", "scroll")
def test_tools_shown_again_makes_nothing_and_a_notch_paints_the_strip_it_uncovers(page):
    slab = _all_shown(page)
    page.set_side("settings")
    wc.rest()
    with wc.measure(page) as w:
        page.set_side("tools")
        wc.rest()
    print("TOPEN", w.report())
    assert w.created == 0 and w.deleted == 0, w.report()
    slab.open("ukai")
    wc.rest(300)
    vp, bar = page.scroll.viewport(), page.scroll.verticalScrollBar()
    bar.setValue(0)
    wc.pointer_away(page.scroll)
    v0 = bar.value()
    with wc.measure(page) as w:
        _wheel(vp)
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
def test_each_tools_panel_opens_and_shuts_in_one_pass_making_nothing_and_painting_nothing_above_its_tile(page):
    slab = _all_shown(page)
    wrong = []
    for tool, panel in slab.panels.items():
        if tool == "tsubasa":                                     # (nothing to set: its tile opens nothing, below)
            continue
        slab.open(tool)                                           # (shown once: what it reads is in, unmeasured)
        wc.rest(200)
        page.scroll.ensureWidgetVisible(slab.tiles[tool], 0, 150)
        wc.settle()
        unit = wc.one_pass(page.body, page)
        for move in ("shut", "open"):
            wc.pointer_away(page.scroll)
            top, before = wc.rect_in_window(slab.tiles[tool]).top(), page.scroll.verticalScrollBar().value()
            with wc.measure(page) as w:
                _click(slab.tiles[tool])
                wc.rest(200)
            assert panel.isHidden() == (move == "shut"), (tool, w.report())
            held = page.scroll.verticalScrollBar().value() == before      # (a page that glided moved what it shows)
            above = w.paints_outside_rect(QRect(0, top, page.width(), page.height()),    # (the list marks its line)
                                          wc.rect_in_window(page.scroll.verticalScrollBar()),
                                          wc.rect_in_window(page.tools_list)) if held else []
            print("TPANEL", tool, move, held, unit, above[:3], w.report()[:330])
            if (w.created or w.deleted or above or w.hints > unit * wc.PASS_SLACK
                    or w.most_moved()[0] > wc.MOVES_PER_PASS + (0 if held else 1)):
                wrong.append((tool, move, unit, above[:3], w.report()))
    assert not wrong, "\n".join(map(str, wrong))


def test_tsubasas_tile_opens_nothing_and_lays_nothing_out(page):
    slab = _all_shown(page)
    page.scroll.ensureWidgetVisible(slab.tiles["tsubasa"], 0, 150)
    wc.pointer_away(page.scroll)
    with wc.measure(page) as w:
        _click(slab.tiles["tsubasa"])
    assert slab.panels["tsubasa"].isHidden() and w.hints == 0 and w.created == 0, w.report()
    assert w.paints_outside(slab.tiles["tsubasa"]) == [], w.report()
