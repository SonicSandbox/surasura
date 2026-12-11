"""PRESTUDY-NEW (3.0.27; Sonic's pick (b), 12-10): on the window's Current row, a pre-studied episode whose list has
words new since its mark — words he hasn't looked at, waiting before Connect makes their cards — carries a lit core
inlaid in its stone, and the stone's tip says how many: *● 3 new words since you pre-studied it*. When he has stepped
onto them all in the journey, the core and the line go.

The count comes with the window's one feed (the store's waiting rows, `Store.prestudy_counts`, read only when the store
moved), never at a paint; a count that moves rebuilds and repaints that show's row alone.

What a wrong answer would cost a learner: a stone that says nothing while words wait (he can't tell why Connect holds
them), a core that stays after he looked at them all, an un-marked episode lit, or every row repainted at each step.

On the window's synthetic seed (invented titles; Japanese and Chinese libraries), through the stand-in store.
"""
import os
import re

import pytest

pytest.importorskip("PyQt6")

from app import stone_shapes  # noqa: E402
from app.qt import stones  # noqa: E402
from app.services import stone_plan  # noqa: E402
from tests.qt.conftest import wait_until  # noqa: E402
from tests.qt.test_current import _settings, _stones_sheet, current, seeded  # noqa: E402,F401 (fixtures)
from tests.qt.test_rows_prestudied import LANGUAGES, STAMP, _blits, _parts, _row_with, window  # noqa: E402,F401


def _tip(lst, i, ep_id):
    tips = [tip for name, _r, tip, payload in _parts(lst, i) if name == "stone" and payload.id == ep_id]
    assert len(tips) == 1
    return tips[0].split("\n")


def _marked(seed, lst):
    """(entry index, row, plan item, episode) of a stone in play, marked pre-studied and read back by the window."""
    i, row, item = _row_with(lst, "stone")
    ep = row.episodes[item.index]
    seed.library.commit(items=[{"id": ep.id, "prestudied_at": STAMP}])
    assert wait_until(lambda: lst.model().entries[i][1] is not row)
    return i, lst.model().entries[i][1], item, ep


@pytest.mark.parametrize("language", LANGUAGES)
def test_words_new_since_the_mark_light_the_stones_core_and_its_tip_counts_them_until_he_looked(window, monkeypatch,
                                                                                               language):
    """Three words join the marked episode: that row alone is rebuilt, its stone's add is blitted once as its lit twin,
    and the tip says *● 3 new words since you pre-studied it* under the Pre-studied line; one left says *1 new word*;
    none left (every one stepped onto): the plain add again, no line — each time that row alone."""
    seed, win = window(language)
    lst = current(win)
    i, row, item, ep = _marked(seed, lst)
    assert not any("new word" in ln for ln in _tip(lst, i, ep.id))
    seed.library.set_waiting({ep.id: 3})
    assert wait_until(lambda: lst.model().entries[i][1] is not row)
    assert lst.model().changed == [i], "that show's row alone"
    lit = lst.model().entries[i][1]
    assert lit.episodes[item.index].pn_new == 3
    assert [it.core for it in stone_plan.plan_of(lit).items if it.kind == "stone" and it.index == item.index] == [True]
    drawn = _blits(monkeypatch)
    lst.viewport().repaint()
    pres = [w for w in drawn if w[0] == "pre"]
    assert len(pres) == 1 and pres[0][-1] == "core" and pres[0][1:3] == (item.state, item.variant % stones.VARIANTS)
    lines = _tip(lst, i, ep.id)
    assert lines[1] == "✧ Pre-studied on 21 Nov" and lines[2] == "● 3 new words since you pre-studied it"
    seed.library.set_waiting({ep.id: 1})
    assert wait_until(lambda: lst.model().entries[i][1] is not lit)
    assert lst.model().changed == [i]
    assert _tip(lst, i, ep.id)[2] == "● 1 new word since you pre-studied it"
    one = lst.model().entries[i][1]
    lst.viewport().repaint()                        # its own paint done (the core, still lit) before the last step
    drawn.clear()
    seed.library.set_waiting({})
    assert wait_until(lambda: lst.model().entries[i][1] is not one)
    assert lst.model().changed == [i]
    lst.viewport().repaint()
    pres = [w for w in drawn if w[0] == "pre"]
    assert len(pres) == 1 and pres[0][-1] != "core", "looked at them all: the plain add"
    assert not any("new word" in ln for ln in _tip(lst, i, ep.id))


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_count_on_an_episode_not_pre_studied_lights_nothing(window, language):
    """Rows left from an un-marked episode (the store keeps them for a re-mark) never light a stone: the feed's count
    is of marked episodes, and a stone's core needs the mark too (`stone_plan.is_new`)."""
    seed, win = window(language)
    lst = current(win)
    i, row, item = _row_with(lst, "stone")
    ep = row.episodes[item.index]
    seed.library.set_waiting({ep.id: 4})
    seed.library.commit(items=[{"id": ep.id, "added_at": "2026-12-01T00:00:00.000000Z"}])   # a feed move to read
    assert wait_until(lambda: lst.model().entries[i][1] is not row)
    now = lst.model().entries[i][1]
    assert not any(getattr(it, "core", False) for it in stone_plan.plan_of(now).items)
    assert not any("new word" in (tip or "") for _n, _r, tip, _p in _parts(lst, i))
    assert not stone_plan.is_new(ep._replace(pn_new=4)), "a count without the mark"
    assert stone_plan.is_new(ep._replace(pn_new=4, prestudied=STAMP))
    assert not stone_plan.is_new(ep._replace(pn_new=0, prestudied=STAMP))
    assert not stone_plan.is_new(ep._replace(prestudied=STAMP, pn_new=None)), "a cache from before the count: no core"


def test_the_count_is_read_with_the_feed_never_at_a_paint(window, monkeypatch):
    """The store's count is read when the store moved, once a look — repainting the list reads nothing."""
    seed, win = window("ja")
    lst = current(win)
    i, row, item, ep = _marked(seed, lst)
    seed.library.set_waiting({ep.id: 2})
    assert wait_until(lambda: lst.model().entries[i][1].episodes[item.index].pn_new == 2)
    from tests.fixtures import standin_store
    calls = []
    real = standin_store.StandinStore.prestudy_counts
    monkeypatch.setattr(standin_store.StandinStore, "prestudy_counts", lambda self: calls.append(1) or real(self))
    for _ in range(5):
        lst.viewport().repaint()
        _parts(lst, i)
    assert calls == []


def test_every_pre_studied_stone_has_its_lit_twin_on_the_sheet_and_the_core_stays_inside_the_stone(qapp):
    """Each single's add has a twin with the core, same size and anchor (a blit on the stone's point lands the core on
    its centre: the string never moves); the core's discs sit inside the stone's own box, clipped to its outline."""
    sheet = stones.build(1.0, "M")
    adds = [w for w in sheet.entries if w[0] == "pre" and len(w) == 4 and w[1] in stones.STATES]
    assert adds and len(adds) == len(stones.STATES) * stones.VARIANTS * len(stones.SIZES)
    for w in adds:
        twin = w + ("core",)
        assert twin in sheet
        assert sheet.size_of(twin) == sheet.size_of(w) and sheet.entries[twin][2] == sheet.entries[w][2]
    for state in stones.STATES:
        stone = stone_shapes.stone_ops(state, stones.GEMS[0], stones.SEEDS[0])
        x0, y0, x1, y1 = stone_shapes._box(stone)
        ops = stone_shapes.core_ops(stone)
        assert ops[0][0] == "clip" and ops[-1] == ("unclip",)
        for op in ops[1:-1]:
            xs, ys = [p[0] for p in op[1]], [p[1] for p in op[1]]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            assert min(xs) >= x0 - 1e-9 and max(xs) <= x1 + 1e-9 and min(ys) >= y0 - 1e-9 and max(ys) <= y1 + 1e-9
            if op is ops[-2]:                       # the heart, never cut: on the stone's centre
                assert abs(cx - (x0 + x1) / 2) < 1e-6 and abs(cy - (y0 + y1) / 2) < 1e-6
        # Sonic's pick (a), 12-11: the stone's own blue lit from inside — the halo, the core, the white heart
        assert [op[2] for op in ops[1:-1]] == [stone_shapes._fixed(n) for n in ("pre-core-halo", "pre-core",
                                                                                 "pre-core-heart")]


def test_the_lit_core_is_the_stones_own_blue_on_the_window_and_the_journey_page_alike():
    """Sonic's pick (a), 12-11 (the second accent read as the wrong colour): the core is the sapphire's light face lit
    toward its edge round a white heart, worked out from the gem's tokens — and the journey page spells the same
    three in Night (its Light: the same halo and heart, the core 60/40). Never the teal ring, the learned green or the
    second accent it replaced: a lit core must not read as *next*, *learned* or the purple it was."""
    from app import theme
    light, base, edge = theme.GEM["sapphire"][1], theme.GEM["sapphire"][0], theme.GEM["sapphire"][2]
    night = {"pre-core-halo": light, "pre-core": theme.mix(light, 45, edge, 55), "pre-core-heart": theme.STONE["white"]}
    assert {k: theme.STONE[k] for k in night} == night
    assert base not in night.values()
    with open(os.path.join(os.path.dirname(__file__), "..", "..", "templates", "journey", "page.html"),
              encoding="utf-8") as f:
        css = f.read()
    blocks = css.split(':root[data-theme="light"] {', 1)
    root, light_block = blocks[0].rsplit(":root {", 1)[1].split("}", 1)[0], blocks[1].split("}", 1)[0]

    def tokens(block):
        return dict(re.findall(r"--(pre-core(?:-halo|-heart)?):(#[0-9a-f]{6})", block))
    assert tokens(root) == night
    assert tokens(light_block) == dict(night, **{"pre-core": theme.mix(light, 60, edge, 40)})
    for colour in set(night.values()) | set(tokens(light_block).values()):
        assert colour not in (theme.ROOM["ring"], theme.STATUS["ok"], theme._OWN["night"]["accent-2"])


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_count_is_read_only_when_the_store_moved_and_a_failed_read_is_read_again(language):
    """The review of the row (s5): a look that the store didn't move (an estimate, a card count due, a release) reads
    no count — the draw's write and a step's both move the store; and a count read that fails (a busy moment) keeps
    the last counts and is read at the next look, even one the store didn't move: else, after he stepped onto the
    last word, the core stayed lit until something else wrote. Through the reader's own count step."""
    from app.services import library_reader
    from tests.fixtures import window_seed

    class Handle:
        def __init__(self):
            self.calls, self.fail, self.counts = 0, False, {7: 3}

        def prestudy_counts(self):
            self.calls += 1
            if self.fail:
                raise RuntimeError("database is locked")
            return dict(self.counts)

    seed = window_seed.build(language=language)
    reader = library_reader.LibraryReader(seed.opener, language=language, numbers=seed.numbers, mining=seed.mining)
    h = Handle()
    reader._pn = reader._pn_counts(h, True)
    assert reader._pn == {7: 3} and h.calls == 1
    assert reader._pn_counts(h, False) is reader._pn and h.calls == 1, "the store didn't move: nothing read"
    h.fail, h.counts = True, {}
    assert reader._pn_counts(h, True) == {7: 3} and h.calls == 2, "a failed read keeps the last counts"
    assert reader._pn_failed, "…and opens the next look's gate"
    h.fail = False
    assert reader._pn_counts(h, False) == {} and h.calls == 3, "read again though the store didn't move"
    assert not reader._pn_failed
    assert reader._pn_counts(h, False) is reader._pn and h.calls == 3, "read once: nothing more until the store moves"


def test_a_count_read_that_failed_lights_the_core_at_the_next_look_with_no_other_write(window, monkeypatch):
    """The draw wrote 2 waiting words, and the window's count read hit a busy moment three looks running (past the
    one card-count look a move brings): the next look reads it again though nothing else wrote since — the core lights
    without waiting for another store write."""
    seed, win = window("ja")
    lst = current(win)
    i, row, item, ep = _marked(seed, lst)
    from tests.fixtures import standin_store
    real, failed = standin_store.StandinStore.prestudy_counts, []

    def once_busy(self):
        if len(failed) < 3:
            failed.append(1)
            raise RuntimeError("database is locked")
        return real(self)
    monkeypatch.setattr(standin_store.StandinStore, "prestudy_counts", once_busy)
    seed.library.set_waiting({ep.id: 2})
    assert wait_until(lambda: lst.model().entries[i][1].episodes[item.index].pn_new == 2), "read again, lit"
    assert failed == [1, 1, 1]
