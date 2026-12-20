"""Stats, cut from stone — the shape function (STATS-CUT; TheForge tracks/window/work/stats-facet/BUILD-SPEC.md § 2, § 6).
Qt-free: what a bar's display list must hold whatever paints it. Keys are real ones: the JLPT levels, shipped sample
titles (こたつ日和, 夜市の味) and a Chinese title (zh has no JLPT bars; its Titles bars and milestones take the cut)."""
import itertools
import json
import math
import os
import re

import pytest

from app import stats_cut, theme

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN = os.path.join(HERE, "Test Resources", "stats_cut", "n4_700x10_known83_coming15.json")
LEVELS = ("N5", "N4", "N3", "N2", "N1")
TITLES = ("title:こたつ日和", "title:夜市の味", "title:夜市的味道")
WELLS = {stats_cut.WELL, stats_cut.WALL, stats_cut.WALL_SHADOW, stats_cut.LIP, stats_cut.LIP_SMALL}
COLOURS = theme.colours()


def _names(c):
    return {c} if isinstance(c, str) else {c[0], c[1]}


def _luma(hex_colour):
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return .2126 * r + .7152 * g + .0722 * b


def _inside(pt, poly):
    """Even-odd point in polygon."""
    x, y = pt
    inside = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def test_same_key_same_stone():
    # Why: a stone is its key's for good — the same in any process, on any PC, under any hash seed. The golden list
    # was made once from the mock's own code (tools/shapes3.py, op for op), so a drift in the port fails here too
    a = stats_cut.hewn(700, 10, "N4", .83, .15)
    assert a == stats_cut.hewn(700, 10, "N4", .83, .15)
    with open(GOLDEN, encoding="utf-8") as f:
        golden = json.load(f)
    assert json.loads(json.dumps(a)) == golden
    assert len(a) == 27, "a level's bar at 700 px is 27 flat shapes (the spec's cost row)"


def test_no_two_keys_alike():
    # Why: every level and title is its own stone, as the app's own stones are
    outlines = {key: stats_cut.stone(700, 10, key)["bed"] for key in LEVELS + TITLES}
    for a, b in itertools.combinations(outlines, 2):
        assert outlines[a] != outlines[b], (a, b)


@pytest.mark.parametrize("key,h", [("N4", 10), ("title:夜市的味道", 6), ("mile:200h", 12)])
def test_resize_keeps_the_stone(key, h):
    # Why: breaks sit at px from the left end, so a wider window shows more of the same stone — never a reshuffle.
    # Only the narrow bar's own right end (its last 60 px: the corner, the last run, a chip that would cross it) is
    # its own; every break, facet depth and tone left of it is the wide bar's too
    def left(g):
        return ([q for q in g["bed"] if q[0] < 640],
                [(f[0], f[2]) for f in g["faces"] if f[4] < 640])
    assert left(stats_cut.stone(700, h, key)) == left(stats_cut.stone(900, h, key))


def test_numbers_move_only_the_join():
    # Why: one more known word moves where the colours meet, nothing else (the outline never sees the numbers)
    h = 10
    a, b = stats_cut.hewn(700, h, "N3", .50, .2), stats_cut.hewn(700, h, "N3", .51, .2)
    assert a[0] == b[0], "the well's outline is the same"

    def far_left(ops):
        return [op for op in ops if op[0] == "poly" and max(x for x, _ in op[1]) < 350 - h - 1]
    assert far_left(a) and far_left(a) == far_left(b)
    assert a != b


@pytest.mark.parametrize("key,w,h,known,coming", [("N4", 700, 10, .5, .3), ("N1", 900, 10, .2, .6),
                                                  ("title:こたつ日和", 62, 6, .85, 0), ("mile:2500", 446, 12, .66, 0)])
def test_connected_no_gap(key, w, h, known, coming):
    # Why: known and coming up are one stone, told apart by colour only: no gap, no dark seam, no well inside it
    ops = stats_cut.hewn(w, h, key, known, coming)
    stone = [op[1] for op in ops if op[0] == "poly" and not (_names(op[2]) & WELLS)]
    end = w * (known + coming) - max(1.2, h * .2) - 1
    for x in range(2, int(end)):
        assert any(_inside((x + .5, h / 2), poly) for poly in stone), f"a gap at x = {x}"
    first = next(i for i, op in enumerate(ops) if op[0] == "poly" and not (_names(op[2]) & WELLS))
    assert not [op for op in ops[first:] if _names(op[2]) & WELLS], "no well colour drawn over the stone"


@pytest.mark.parametrize("key", LEVELS + TITLES)
def test_lit_from_above(key):
    # Why: the crown toward the light, the foot always in shade and deeper — never the same band top and bottom
    g = stats_cut.stone(700, 10, key)
    for dim, pal in ((False, stats_cut.PART), (True, stats_cut.PART_DIM)):
        for part in pal.values():
            face = _luma(COLOURS[part["table"]])
            for pts, role, amt, _x0, _x1 in g["faces"][1:]:
                got = _luma(stats_cut.colour(stats_cut.tone(part["table"], part[role], amt), COLOURS))
                assert (got > face) if role == "lit" else (got < face), (dim, role, amt)

    def depth(role):
        hs = sorted(max(y for _, y in f[0]) - min(y for _, y in f[0]) for f in g["faces"][1:-2] if f[1] == role)
        return hs[len(hs) // 2]
    assert depth("shade") > depth("lit")


@pytest.mark.parametrize("w,h,known,coming", [(700, 10, 0, 0), (700, 10, 1, 0), (700, 10, .8, .5),
                                              (700, 10, -.2, -.1), (0, 10, .5, .2), (3, 10, .5, .2), (62, 6, .4, .3),
                                              (16, 10, 1, 0), (700, 10, 0, 1)])
def test_empty_and_full(w, h, known, coming):
    # Why: nothing known yet, a level finished, figures that overshoot, a bar squeezed to nothing — never an exception,
    # a NaN or a point outside the bar
    ops = stats_cut.hewn(w, h, "N2", known, coming)
    for op in ops:
        for x, y in op[1]:
            assert math.isfinite(x) and math.isfinite(y)
            assert -1 <= x <= w + 1 and -1 <= y <= h + 1, (x, y)
    if w and known <= 0 and coming <= 0:
        assert ops and all(_names(op[2]) <= WELLS for op in ops), "the well only"
    if max(0, known) + max(0, coming) >= 1:
        assert not [op for op in ops if op[0] == "line" and _names(op[2]) & WELLS], "no wall, no well shadow"


@pytest.mark.parametrize("key,w,h,known,coming,dim", [("N4", 700, 10, .83, .15, False), ("N5", 900, 10, .4, .4, True),
                                                      ("title:夜市の味", 62, 6, .7, 0, False),
                                                      ("mile:1000", 446, 12, .5, 0, True)])
def test_long_edges_are_level(key, w, h, known, coming, dim):
    # Why: an edge that drifts a fraction of a px over a long run bakes ~25× slower in QPainter's antialiased raster
    # (round 2, measured): long edges stay level and change depth in a short step
    for op in stats_cut.hewn(w, h, key, known, coming, dim=dim):
        pts = op[1] + op[1][:1] if op[0] == "poly" else op[1]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if abs(x1 - x0) > 8:
                assert y0 == y1, (op[0], (x0, y0), (x1, y1))


def _all_pieces():
    yield from stats_cut.hewn(700, 10, "N4", .83, .15)
    yield from stats_cut.hewn(200, 6, "N3", .4, .2, dim=True)
    yield from stats_cut.hewn(62, 6, "title:こたつ日和", .85, ground="slab")
    for kind in "kcn":
        yield from stats_cut.swatch(kind)[0]
    yield from stats_cut.columns(262, 62, (.66, .32, 0, 0, 1, .66, .32, 0), "こたつ日和")
    yield from stats_cut.groove(890, "jlpt")
    yield from stats_cut.slab_edge(960, "jlpt")
    yield from stats_cut.seat(458, 15, 3, 19.5)


def test_colours_are_theme_names():
    # Why: the theme holds every value (no colour is spelled in the shape code or its painter); a missing token would
    # bake a black stone
    for op in _all_pieces():
        assert _names(op[2]) <= set(COLOURS), op[2]
        assert re.fullmatch(r"#[0-9a-f]{6}", stats_cut.colour(op[2], COLOURS))
    for rel in ("app/stats_cut.py", "app/qt/stats_stone.py"):
        with open(os.path.join(HERE, os.pardir, rel), encoding="utf-8") as f:
            assert not re.findall(r"#[0-9a-fA-F]{6}\b", f.read()), rel


def test_tokens_are_the_mocks_mixes():
    # Why: the spec's Night column is what Sonic saw; each token is that value
    want = {"stats-known-lit": "#aad8f8", "stats-known-shade": "#36709e", "stats-coming-lit": "#3f7daf",
            "stats-coming-shade": "#1c3a56", "stats-known-dim": "#4e90c0", "stats-coming-dim": "#234565",
            "stats-well": "#0f1620", "stats-well-wall": "#040508", "stats-column-lit": "#4e95cb"}
    assert {k: COLOURS[k] for k in want} == want
    assert stats_cut.colour(("accent", "stats-known-lit", .5), COLOURS) == "#86c7f5"
    assert theme.size("stats-bar", "M") == 10 and theme.size("stats-bar-small", "M") < 6.5


def test_small_pieces():
    # Why: a chip's swatch is the bar's own stone, small (or the empty well); a zero share stands no column and no slot
    k, c, n = (stats_cut.swatch(kind) for kind in "kcn")
    assert k[1:] == c[1:] == n[1:] == stats_cut.SWATCH
    assert not [op for op in k[0] + c[0] if _names(op[2]) & WELLS], "a stone's swatch has no well"
    assert all(_names(op[2]) <= WELLS for op in n[0]), "not in your library: the empty well only"
    assert stats_cut.columns(262, 62, (0, 0, 0), "空") == [] and stats_cut.columns(0, 62, (1,), "空") == []
    assert len(stats_cut.columns(262, 62, (.5, 0, 1), "夜市の味")) == 6, "three shapes a standing column"
    assert stats_cut.groove(890, "jlpt") == stats_cut.groove(890, "jlpt") != stats_cut.groove(890, "titles")
    assert stats_cut.seat(0, 0, 1) != stats_cut.seat(0, 0, 2), "the seat is the gem's own outline"
