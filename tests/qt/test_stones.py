"""The string's stones as ready-made pictures (W3.1a row A; the RUNBOOK's §1 *The string*, §3 speed rules).

What a wrong answer would cost: a stone that isn't the reference page's for the same seed (the kit's randomness off by
one bit draws every stone differently from the design Sonic signed); a stone that changes between two paints (the
string shimmers); a facet in a colour the theme doesn't own (a fourth palette nobody maintains); sheets that grow past
their budget at every scale and text size the window has shown (memory that only climbs); a sheet drawn on the GUI
thread (the first paint of a row stalls the window); stones that don't sit on the string's one hairline.

The kit's numbers below were read from gem-kit.js itself, run in Edge headless (2026-10-14; the page loaded the kit and
printed its `hash`, `prng`, `character`, `seedOf` and SVG): the port matched all 145 reference pictures point for point.
"""
import os
import shutil
import subprocess
import sys
import threading

import numpy as np
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QImage, QPainter

from app import theme
from app.qt import stones
from tests.qt.conftest import wait_until
from tests.qt.pixels import count, rgb_array

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(autouse=True)
def _fresh_sheets(qapp):
    # every test starts with no sheet held and leaves no build running behind it
    stones.clear()
    yield
    wait_until(lambda: not stones._BUILDING, timeout=10)
    stones.clear()


def _picture(sheet, what):
    """The picture's pixels as an (h, w, 4) BGRA array (premultiplied), cut from its sheet."""
    _i, src, _anchor, _size = sheet.entries[what]
    image = sheet.images[0].copy(src.toRect()).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    ptr = image.constBits()
    ptr.setsize(image.sizeInBytes())
    arr = np.frombuffer(ptr, np.uint8).reshape(image.height(), image.bytesPerLine() // 4, 4)[:, :image.width(), :]
    return arr.copy()


# --- The kit's randomness, bit-exact ---------------------------------------------------------------------------------- #
@pytest.mark.parametrize("seed, salt, expected", [
    (1, 1, 1364121231), (7, 2, 1837757736), ("abc", 3, 2384471743), ("ナルト", 1, 378038239),
    ("w|v#3", 0, 1717057024), (123456, 2, 3200350893),
])
def test_the_seed_hash_is_gem_kits_fnv1a_to_the_bit(seed, salt, expected):
    # Edge ran gem-kit.js's `hash` on these: Japanese text counts by its UTF-16 units, as JavaScript does
    assert stones.hash_seed(seed, salt) == expected


@pytest.mark.parametrize("seed, salt, expected", [
    (1, 1, [0.9568336715456098, 0.4768093437887728, 0.8521551778540015]),
    (1, 2, [0.14855472487397492, 0.1554363719187677, 0.11284433212131262]),
    (42, 3, [0.7413041219115257, 0.3926021046936512, 0.47206294094212353]),
    ("ナルト", 1, [0.358169533777982, 0.7395981450099498, 0.9667044556699693]),
])
def test_mulberry32_gives_the_kits_numbers_exactly(seed, salt, expected):
    r = stones.prng(seed, salt)
    assert [r(), r(), r()] == expected                     # equal floats, not approximately


def test_the_character_and_the_trillions_seed_match_the_kit():
    c = stones.character(1)
    assert c["rot"] == -0.7028905502520502
    assert c["v"][:3] == [-0.7580271270126104, 0.9609729801304638, 0.9277478768490255]
    assert len(c["v"]) == 56
    assert stones.seed_of("tri:1") == 3469 and stones.seed_of("tri:ep-12") == 5373 and stones.seed_of("ナルト") == 6257


def test_a_cut_stone_is_the_reference_pages_stone_corner_for_corner():
    # gem-kit's stone('cut', 'anime', 1, {imp: .7}) as Edge wrote it: the crown facet, then the dark lower facet
    ops = stones.stone_ops("cut", "sapphire", 1)
    crown = [(round(x, 2), round(y, 2)) for x, y in ops[0][1]]
    assert crown == [(-0.81, -7.88), (-4.5, -1.13), (1.48, -1.16)]
    assert ops[0][2] == (0xd6, 0xe7, 0xff) and ops[0][3] == .95       # the edge colour at .95
    dark = ops[5]
    assert [(round(x, 2), round(y, 2)) for x, y in dark[1]] == [(5.44, 2.95), (-1.16, 8.05), (-1.7, 2.87)]
    assert dark[2] == (0x13, 0x33, 0x71)                              # mix(base, black, .35), rounded as the kit
    rock = stones.stone_ops("rock", "emerald", 2)
    assert [(round(x, 2), round(y, 2)) for x, y in rock[0][1]] == [(-0.36, -1.24), (1.37, -6.69), (7.77, -4.2)]
    assert rock[0][2] == (0x4a, 0x50, 0x59)


def test_the_trillion_is_the_reference_pages_play_stone():
    # list-r14m's trillionSVG(true, 34, 'video', 1): its first facet (before the whole stone's 5.63° turn)
    ops = stones.trillion_ops("ruby", 1)
    assert ops[0][2] == (0xeb, 0x7f, 0x94) and ops[1][2] == (0x79, 0x1a, 0x2e)
    assert len([op for op in ops if op[0] == "fill"]) == 10              # three facets a side and the table


# --- Same seed, same picture ---------------------------------------------------------------------------------------- #
def test_the_same_seed_draws_identical_pixels_and_two_seeds_differ(qapp):
    a, b = stones.build(1.5, "M"), stones.build(1.5, "M")
    for what in [("stone", "cut", "ruby", 3, "next"), ("stone", "rock", "emerald", 0, "waiting"),
                 ("ore", "sapphire", 2, 1, 1), ("group", "emerald", 120), ("trillion", stones.UNLINKED)]:
        assert np.array_equal(_picture(a, what), _picture(b, what)), what
    one, two = _picture(a, ("stone", "raw", "sapphire", 0, "watched")), _picture(a, ("stone", "raw", "sapphire", 1, "watched"))
    assert one.shape != two.shape or not np.array_equal(one, two)
    # every variant of a state and gem is its own stone
    shapes = {_picture(a, ("stone", "cut", "emerald", v, "watched")).tobytes() for v in range(stones.VARIANTS)}
    assert len(shapes) == stones.VARIANTS


def test_a_cut_stones_lit_facet_holds_its_gems_light(qapp):
    sheet = stones.build(2.0, "L")
    for gem, (base, light, edge) in theme.GEM.items():
        rgb = rgb_array(sheet.images[0].copy(sheet.entries[("stone", "cut", gem, 0, "next")][1].toRect()))
        assert count(rgb, light, 3) >= 150, gem                       # two facets in the light, unmixed
        assert count(rgb, base, 3) >= 80, gem
        for other, colours in theme.GEM.items():
            if other != gem:
                assert count(rgb, colours[1], 3) == 0, (gem, other)    # never another gem's light


def test_the_ring_is_the_rooms_cyan(qapp):
    sheet = stones.build(2.0, "M")
    rgb = rgb_array(sheet.images[0].copy(sheet.entries[("ring", "next")][1].toRect()))
    assert count(rgb, theme.ROOM["ring"], 6) >= 100


# --- The sheet: its set, its anchors, its budget ---------------------------------------------------------------------- #
def test_the_sheet_holds_the_whole_fixed_set(qapp, monkeypatch):
    monkeypatch.setattr(stones, "FOLLOWS_TEXT_SIZE", True)        # the mechanism, were the string to follow the size
    sheet = stones.build(1.0, "S")
    singles = [w for w in sheet.entries if w[0] == "stone"]
    assert len(singles) == 3 * 3 * stones.VARIANTS * 3
    assert len([w for w in sheet.entries if w[0] == "group"]) == 9
    assert len([w for w in sheet.entries if w[0] == "ore"]) == 3 * 4 * 4 * 2
    assert {w[1] for w in sheet.entries if w[0] == "trillion"} == set(theme.GEM) | {stones.UNLINKED}
    assert {w[1] for w in sheet.entries if w[0] == "ring"} == set(stones.SIZES)
    # the sizes follow the reference (a watched stone 11 × 17 × 1.15; the next × 1.22; waiting × .84) and the text size
    w_, n_, s_ = (sheet.size_of(("stone", "cut", "sapphire", 0, size)).height() for size in ("watched", "next", "waiting"))
    assert n_ > w_ > s_
    assert 17 * 1.15 <= w_ <= 17 * 1.15 + 5
    large = stones.build(1.0, "L")
    assert large.size_of(("group", "ruby", 60)).height() > sheet.size_of(("group", "ruby", 60)).height() * 1.2


def test_the_anchors_put_every_stones_vertical_centre_on_one_line(qapp):
    sheet = stones.build(2.0, "M")
    for what, (_i, src, anchor, _size) in sheet.entries.items():
        if what[0] not in ("stone", "ring"):
            continue
        alpha = _picture(sheet, what)[:, :, 3]
        rows = np.nonzero(alpha.max(axis=1) > 40)[0]
        centre = (rows[0] + rows[-1] + 1) / 2                         # device px from the picture's top
        assert abs(centre - anchor.y() * sheet.dpr) <= 1.0, (what, centre, anchor.y() * sheet.dpr)
    # and a blit lands it there: drawn with its anchor on y = 40, its middle is on 40
    image = QImage(80, 80, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    sheet_1 = stones.build(1.0, "M")
    sheet_1.draw(p, QPointF(40, 40), ("stone", "raw", "ruby", 2, "next"))
    p.end()
    ptr = image.constBits()
    ptr.setsize(image.sizeInBytes())
    alpha = np.frombuffer(ptr, np.uint8).reshape(80, 80, 4)[:, :, 3]
    rows = np.nonzero(alpha.max(axis=1) > 40)[0]
    assert abs((rows[0] + rows[-1] + 1) / 2 - 40) <= 1.0


def test_sheets_at_every_scale_and_text_size_stay_within_the_budget_oldest_dropped(qapp, monkeypatch):
    monkeypatch.setattr(stones, "FOLLOWS_TEXT_SIZE", True)        # the worst case: a sheet per text size too
    order = [(dpr, size) for dpr in (1.0, 1.5, 2.0) for size in ("S", "M", "L")]
    landed = []
    for key in order:
        sheet = stones.build(*key)
        assert sheet.bytes == sum(im.width() * im.height() * 4 for im in sheet.images)
        stones._landed(stones._key(*key), sheet)
        landed.append(stones._key(*key))
        held = list(stones._SHEETS)
        assert stones.held_bytes() <= stones.BUDGET_BYTES
        assert held[-1] == landed[-1]                                 # the newest always stays
        assert held == landed[-len(held):]                            # what went is the oldest, in order
    assert len(stones._SHEETS) < len(order)                           # the nine together are over 16 MB: some went
    assert stones.held_bytes() > 0


def test_the_sheet_is_built_off_the_gui_thread_and_get_answers_none_until_it_lands(qapp, monkeypatch):
    builds, ready, signalled = [], [], []
    real = stones.build

    def counted(dpr, size):
        builds.append(threading.get_ident())
        return real(dpr, size)

    monkeypatch.setattr(stones, "build", counted)
    stones.notifier().ready.connect(signalled.append)
    assert stones.get(1.25, "M", ready=ready.append) is None
    assert stones.get(1.25, "M") is None                              # still building: no second build
    assert wait_until(lambda: ready, timeout=10)
    sheet = ready[0]
    assert len(builds) == 1 and builds[0] != threading.get_ident()    # drawn on a worker
    assert sheet.thread_id != threading.get_ident()
    assert stones.get(1.25, "M") is sheet                             # then it is the sheet, at once
    assert signalled == [(1.25, "M")]                                 # the view repaints once
    assert stones.held_bytes() == sheet.bytes


def test_AD13_clear_lets_go_of_a_hold_no_window_will_release(qapp, monkeypatch):
    """A window built but never painted nor destroyed (a test's, dropped) holds every build back; `clear()` lets go of
    it and its deferred builds, so the next ask starts its build at once instead of waiting forever."""
    started = []
    monkeypatch.setattr(stones, "_start", started.append)
    stones.clear()
    stones.hold(object())                                             # a window that never paints, never goes
    assert stones.get(1.75, "M") is None and started == []           # deferred
    stones.clear()
    assert not stones._HELD and not stones._DEFERRED and (1.75, "M") not in stones._BUILDING
    assert stones.get(1.75, "M") is None and started == [(1.75, "M")]
    stones._BUILDING.pop((1.75, "M"), None)                           # (never built: the stand-in started nothing)


def test_AD13_the_window_fixture_lets_go_of_a_hold_a_test_left_behind():
    """The per-test fixture (tests/qt/conftest.py) releases whatever hold the last test left: the order of the tests
    never decides whether rows paint with their stones."""
    assert not stones._HELD
    stones.hold(object())                                             # left behind on purpose: the next test sees none


def test_AD13_no_hold_is_left_from_the_test_before():
    assert not stones._HELD


def test_nothing_is_built_when_the_module_loads():
    # The first frame is never held up for the stones: importing the module draws nothing and starts no worker.
    code = ("import os; os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
            "from PyQt6.QtWidgets import QApplication; app = QApplication([])\n"
            "from app.qt import stones, rows, shell\n"
            "from PyQt6.QtCore import QThreadPool\n"
            "assert not stones._SHEETS and not stones._BUILDING and not stones._notifier\n"
            "assert QThreadPool.globalInstance().activeThreadCount() == 0\n")
    env = dict(os.environ)
    env.pop("QT_SCALE_FACTOR", None)
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


# --- The keys a row asks with ------------------------------------------------------------------------------------------ #
def test_a_files_variant_is_stable_and_spread():
    assert stones.variant_of("葬送のフリーレン|1", 0) == stones.variant_of("葬送のフリーレン|1", 0)
    seen = [stones.variant_of("葬送のフリーレン|1", i) for i in range(48)]
    assert all(0 <= v < stones.VARIANTS for v in seen)
    assert len(set(seen)) == stones.VARIANTS                          # 48 episodes use every variant
    assert seen != [stones.variant_of("ぼっち・ざ・ろっく！|", i) for i in range(48)]


@pytest.mark.parametrize("n, bucket", [(1, 0), (11, 0), (12, 1), (35, 1), (36, 2), (119, 2), (120, 3), (400, 3)])
def test_an_ores_size_bucket(n, bucket):
    assert stones.size_bucket(n) == bucket


@pytest.mark.parametrize("mined, n, step", [(0, 13, 0), (1, 13, 1), (6, 13, 1), (7, 13, 2), (12, 13, 2), (13, 13, 3)])
def test_an_ores_mined_step(mined, n, step):
    assert stones.mined_step(mined, n) == step


def test_by_default_the_string_keeps_the_references_size_at_every_text_size(qapp):
    # Why: the reference draws the string in plain px; scaled with the text, a twelve-still-to-come row runs out of room
    # at 1024 Medium (worker C's finding). One sheet per device-pixel ratio, whatever the text size.
    assert stones.FOLLOWS_TEXT_SIZE is False
    assert stones._key(1.5, "S") == stones._key(1.5, "L") == stones._key(1.5, "M")
    small, large = stones.build(1.0, "S"), stones.build(1.0, "L")
    what = ("stone", "cut", "sapphire", 0, "watched")
    assert small.size_of(what) == large.size_of(what)


def test_a_stone_variant_is_the_string_plans_one_hash():
    from app.services import stone_plan
    for key, i in (("p12", 0), ("p12", 7), ("work-9", 130)):
        assert stones.variant_of(key, i) == stone_plan.variant(key, i)


# --- J-STONES (3.0.19; journey v3 SPEC §2.4): pre-studied's add, baked in the same sheet ---------------------------- #

def test_the_sheet_holds_the_add_for_every_single_group_and_ore(qapp):
    """One add per single (state × variant × size) and its twin with the lit core (PRESTUDY-NEW), one per cut group
    and ore picture, and the sparkle alone."""
    sheet = stones.build(1.0, "M")
    pres = [w for w in sheet.entries if w[0] == "pre"]
    singles = [w for w in pres if w[1] in stones.STATES]
    assert len([w for w in singles if len(w) == 4]) == 3 * stones.VARIANTS * 3
    assert sorted(w[:4] for w in singles if w[-1] == "core") == sorted(w for w in singles if len(w) == 4)
    assert len([w for w in pres if w[1] == "group"]) == 3 and len([w for w in pres if w[1] == "ore"]) == 4 * 4 * 2
    assert ("pre", "spark") in sheet.entries


@pytest.mark.parametrize("dpr", (1.0, 1.5, 2.0))
def test_the_add_leaves_the_stones_box_where_it_was_and_hangs_its_sparkle_outside(qapp, dpr):
    """The stone's own picture is the same with or without the add (the add is a second blit on the stone's point);
    the add's sheen lies on the stone (inside its picture's box), and its sparkle reaches past the box's top right."""
    sheet = stones.build(dpr, "M")
    for state in stones.STATES:
        for v in range(stones.VARIANTS):
            for size in stones.SIZES:
                stone = sheet.rect_of(("stone", state, "emerald", v, size), QPointF(100, 100))
                for add in (("pre", state, v, size), ("pre", state, v, size, "core")):     # PRESTUDY-NEW's twin too
                    add = sheet.rect_of(add, QPointF(100, 100))
                    assert add.left() >= stone.left() - 1 / dpr and add.bottom() <= stone.bottom() + 1 / dpr
                    assert add.right() > stone.right() and add.top() < stone.top(), (state, v, size)


def test_the_add_is_drawn_on_the_stone_never_instead_of_it(qapp):
    """Blitted over its stone, the add changes only the sheen's side of it (from its top right, the mock's gradient)
    and adds the sparkle beside it; the stone's lower left, where the sheen has faded, is untouched."""
    sheet = stones.build(1.0, "M")
    what = ("stone", "raw", "ruby", 2, "next")

    def blit(*whats):
        image = QImage(80, 80, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        p = QPainter(image)
        for w in whats:
            sheet.draw(p, QPointF(40, 40), w)
        p.end()
        ptr = image.constBits()
        ptr.setsize(image.sizeInBytes())
        return np.frombuffer(ptr, np.uint8).reshape(80, 80, 4).astype(int)
    plain, added = blit(what), blit(what, ("pre", "raw", 2, "next"))
    changed = np.abs(added - plain).sum(axis=2) > 24
    assert changed.any()
    rows = np.nonzero(plain[:, :, 3].max(axis=1) > 40)[0]
    lower = rows[0] + (rows[-1] - rows[0]) * 3 // 4
    assert not changed[lower:, :40].any(), "the stone's lower left (the sheen gone, as the mock's) is its own"
    outside = changed & (plain[:, :, 3] < 8)
    assert outside[:rows[0] + 6, 40:].any(), "the sparkle, past the stone's top right"


def test_the_geometry_imports_without_qt():
    """The journey's headless render reads the stones' pictures from `app/stone_shapes.py`: it must never import
    PyQt6 (Charter S17)."""
    probe = ("import sys; sys.modules['PyQt6'] = None; import app.stone_shapes as s; "
             "print(len(s.pictures()), len(s.pre_pictures()))")
    env = dict(os.environ, PYTHONPATH=ROOT)
    proc = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-2000:]
    total, pre = (int(x) for x in proc.stdout.split())
    assert pre == 2 * 3 * stones.VARIANTS * 3 + 3 + 32 + 1 and total > pre     # each single's add and its lit twin


# --- PERF-FIX: a display list painted again at its scale comes from one picture ------------------------------------ #
# Stats' stones (`stats_parts.stone` → `paint_ops`) rebuilt every facet's polygon on every paint: 1,728 polygons for a
# Stats paint, 170 ms of the tab's first view; the laptop held 1.0–2.2 s there (the probe's register, row 2).
def _route_stone(state="cut", seed=3):
    from app.qt import settings_frame as frame
    return frame._stone(state, seed)[0]                 # (the list Stats, the route and setup paint: made once)


def _painted(ops, dpr=2.5, centre=(30.5, 31.25), k=1.9, rotate=0.0, opacity=1.0):
    """`ops` painted as `stats_parts.stone` paints a stone (translated to its centre, scaled), into a 64 × 64 logical
    image at `dpr` on the room's ground. -> its RGB array."""
    image = QImage(round(64 * dpr), round(64 * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(0xFF1B1D24)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setOpacity(opacity)
    p.translate(QPointF(*centre))
    p.rotate(rotate)
    p.scale(k, k)
    stones.paint_ops(p, ops)
    p.end()
    return rgb_array(image)


def _count_paints(monkeypatch):
    painted = []
    real = stones._paint
    monkeypatch.setattr(stones, "_paint", lambda p, ops: (painted.append(p.device()), real(p, ops))[1])
    return painted


@pytest.mark.parametrize("state, seed", [("cut", 3), ("ring", 1), ("rock", 7)])
def test_a_list_painted_again_at_its_scale_is_drawn_from_one_picture_that_looks_as_painted(qapp, monkeypatch,
                                                                                            state, seed):
    """The first paint at a scale paints the list as it is; the second makes its picture once (in device pixels); the
    third and after build nothing — and each is the list painted with its origin on the nearest device pixel (here
    30.5 × 2.5 = 76.25 → 76, 31.25 × 2.5 = 78.125 → 78: ≤ ½ a device pixel), to a level or two of rounding."""
    ops = _route_stone(state, seed)
    painted = _count_paints(monkeypatch)
    first = _painted(ops)
    assert len(painted) == 1                             # as it is
    second = _painted(ops)
    assert len(painted) == 2 and isinstance(painted[1], QImage)      # ... its picture made (into its own image)
    for _ in range(5):
        again = _painted(ops)
    assert len(painted) == 2                             # every paint after: the picture, no polygon made
    ground = np.array([0x1B, 0x1D, 0x24])
    assert (np.abs(first.astype(int) - ground).max(axis=2) > 24).sum() > 1000      # (a stone: a rock ~1,700 px)
    stones.clear()
    snapped = _painted(ops, centre=(76 / 2.5, 78 / 2.5))  # (cleared: painted as it is, at the whole pixel)
    for shown in (second, again):
        assert np.abs(shown.astype(int) - snapped.astype(int)).max() <= 3


def test_a_turned_or_faded_painter_and_a_new_scale_paint_the_list_as_it_is(qapp, monkeypatch):
    """A picture is only ever blitted 1:1: a painter turned or faded paints the list itself every time, and a scale not
    painted before paints it itself first (a stone growing in a motion never makes a picture a frame)."""
    ops = _route_stone()
    painted = _count_paints(monkeypatch)
    for _ in range(3):
        _painted(ops, rotate=12)
        _painted(ops, opacity=0.5)
    assert len(painted) == 6 and stones._PICTURES == {}
    for k in (1.0, 1.1, 1.2, 1.3):                       # (a motion's frames: each scale new)
        _painted(ops, k=k)
    assert len(painted) == 10 and stones._PICTURES == {}
    _painted(ops, dpr=1.5)
    _painted(ops, dpr=1.5)
    _painted(ops, dpr=1.5)
    assert len(painted) == 12 and len(stones._PICTURES) == 1   # at its own ratio: its own picture


def test_a_painter_blending_another_way_paints_the_list_as_it_is(qapp, monkeypatch):
    """A picture is drawn over the ground as the list would be (source over): a painter set to blend another way
    (adding light, a mask's destination-in) paints the list itself, every time."""
    ops = _route_stone("ring", 1)
    painted = _count_paints(monkeypatch)
    image = QImage(160, 160, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(2.5)
    for mode in (QPainter.CompositionMode.CompositionMode_Plus, QPainter.CompositionMode.CompositionMode_DestinationIn):
        for _ in range(3):
            p = QPainter(image)
            p.setCompositionMode(mode)
            p.translate(QPointF(30.5, 31.25))
            p.scale(1.9, 1.9)
            stones.paint_ops(p, ops)
            p.end()
    assert len(painted) == 6 and stones._PICTURES == {}


def test_the_pictures_kept_stay_within_their_count_and_bytes_oldest_first_and_clear_drops_them(qapp, monkeypatch):
    monkeypatch.setattr(stones, "PICTURES_KEPT", 3)
    lists = [_route_stone("cut", seed) for seed in range(1, 6)]
    for ops in lists:
        _painted(ops)
        _painted(ops)
    assert len(stones._PICTURES) == 3 and len(stones._SEEN) <= 3
    kept = [entry[0] for entry in stones._PICTURES.values()]
    assert kept == lists[2:]                             # the oldest went first
    assert stones._picture_bytes[0] == sum(entry[1].sizeInBytes() for entry in stones._PICTURES.values())
    monkeypatch.setattr(stones, "PICTURES_BYTES", 1)     # (over its bytes: the newest alone stays)
    _painted(lists[0])
    _painted(lists[0])
    assert list(stones._PICTURES.values())[0][0] is lists[0] and len(stones._PICTURES) == 1
    stones.clear()
    assert stones._PICTURES == {} and stones._SEEN == {} and stones._picture_bytes[0] == 0


# --- The sheet kept as a file (SOONER-WINDOW) ---------------------------------------------------------------------------- #
# What a wrong answer would cost: a stone of an older drawing, or half a picture, shown beside a row for good; a start
# that waits for a picture it has; a folder that grows by a sheet with every release.
def _files():
    folder = os.path.join(os.environ["SURASURA_TEST_ROOT"], "local", "stones")
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def _same(a, b):
    return (list(a.entries.items()) == list(b.entries.items()) and len(a.images) == len(b.images)
            and all(x == y and x.format() == y.format() for x, y in zip(a.images, b.images)))


@pytest.mark.parametrize("dpr", [1.0, 1.25, 1.5, 2.0])
def test_a_sheet_read_from_its_file_is_the_drawn_one_pixel_for_pixel(qapp, dpr):
    key = stones._key(dpr, "M")
    drawn = stones.build(*key)
    assert stones._read_sheet(key) is None                            # nothing kept yet
    assert stones._write_sheet(key, drawn)
    read = stones._read_sheet(key)
    assert read.from_file and not drawn.from_file
    assert _same(read, drawn)
    assert (read.dpr, read.text_size, read.bytes) == (drawn.dpr, drawn.text_size, drawn.bytes)
    a, b = (QImage(60, 60, QImage.Format.Format_ARGB32_Premultiplied) for _ in range(2))
    for image, sheet in ((a, drawn), (b, read)):                      # ... and as a row blits it
        image.fill(0)
        p = QPainter(image)
        sheet.draw(p, QPointF(30, 30), ("stone", "cut", "ruby", 2, "next"))
        p.end()
    assert a == b


def test_the_next_start_reads_the_sheet_and_draws_nothing(qapp, monkeypatch):
    builds, wrote, write = [], [], stones._write_sheet
    real = stones.build
    monkeypatch.setattr(stones, "build", lambda *key: builds.append(key) or real(*key))
    monkeypatch.setattr(stones, "_write_sheet", lambda *a: wrote.append(write(*a)))
    assert stones.get(1.25, "M") is None
    assert wait_until(lambda: wrote, timeout=10) and wrote == [True]  # drawn, shown, kept (Windows shows a file's name
    #                                                                   while it is swapped in, and refuses to open it)
    first = stones.get(1.25, "M")
    stones.clear()                                                    # the next start
    ready = []
    assert stones.get(1.25, "M", ready=ready.append) is None          # (never read on the window's thread)
    assert wait_until(lambda: ready, timeout=10)
    assert builds == [(1.25, "M")]
    assert ready[0].from_file and ready[0].thread_id != threading.get_ident()
    assert _same(ready[0], first)


@pytest.mark.parametrize("harm", ["empty", "cut short", "a pixel", "the table", "another file", "a folder"])
def test_a_damaged_file_is_drawn_anew_and_mended(qapp, monkeypatch, harm):
    key = stones._key(1.0, "M")
    drawn = stones.build(*key)
    stones._write_sheet(key, drawn)
    path = stones._sheet_path(key)
    with open(path, "rb") as f:
        data = bytearray(f.read())
    if harm == "empty":
        data = b""                                                    # a file a power cut left with no bytes
    elif harm == "cut short":
        data = data[:len(data) // 2]
    elif harm == "a pixel":
        data[-1000] ^= 1
    elif harm == "the table":
        data[len(stones.SHEET_MAGIC) + 40] ^= 1
    elif harm == "another file":
        data = "これは画像ではない".encode("utf-8") * 50
    os.remove(path)
    if harm == "a folder":
        os.mkdir(path)
    else:
        with open(path, "wb") as f:
            f.write(data)
    assert stones._read_sheet(key) is None
    ready, wrote, write = [], [], stones._write_sheet
    monkeypatch.setattr(stones, "_write_sheet", lambda *a: wrote.append(write(*a)))
    stones.get(*key, ready=ready.append)
    assert wait_until(lambda: ready, timeout=10)
    assert not ready[0].from_file and _same(ready[0], drawn)
    assert wait_until(lambda: wrote, timeout=10)                      # (never by reading it: a file held open on
    assert wrote == [harm != "a folder"]                              # Windows can't be swapped, and the write gives up)
    assert (stones._read_sheet(key) is not None) == (harm != "a folder")     # the next start has it again


def test_another_drawing_another_version_or_another_font_never_finds_the_old_picture(qapp, monkeypatch, tmp_path):
    key = stones._key(1.0, "M")
    stones._write_sheet(key, stones.build(*key))
    first = stones._mark()

    def marked(**patches):
        with monkeypatch.context() as patched:
            for (where, name), value in patches.pop("of").items():
                patched.setattr(where, name, value, raising=False)
            patched.setattr(stones, "_MARK", [])
            mark = stones._mark()
            assert (stones._read_sheet(key) is None) == (mark != first)
        return mark

    assert marked(of={}) == first
    for name in ("app.stone_shapes", "app.theme", "app.qt.stones"):                    # the recipe, a colour, the painting
        module = sys.modules[name]
        copy = tmp_path / "copy.py"
        shutil.copy2(module.__file__, copy)
        assert marked(of={(module, "__file__"): str(copy)}) == first
        st = os.stat(copy)
        os.utime(copy, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))                 # saved again, as long as before
        assert marked(of={(module, "__file__"): str(copy)}) != first, name
        copy.write_bytes(copy.read_bytes() + b"#")
        os.utime(copy, ns=(st.st_atime_ns, st.st_mtime_ns))                            # another length, the old date
        assert marked(of={(module, "__file__"): str(copy)}) != first, name
    program = tmp_path / "Surasura.exe"                                                # a built program: its own file
    program.write_bytes(b"one build")
    built = {(sys, "frozen"): True, (sys, "executable"): str(program)}
    one = marked(of=dict(built))
    program.write_bytes(b"another build")
    assert len({first, one, marked(of=dict(built))}) == 3
    with monkeypatch.context() as patched:
        patched.setattr("app.__version__", "9.9.9")
        assert stones._read_sheet(key) is None
    real = stones._count_path
    with monkeypatch.context() as patched:                                              # the digits in another font
        patched.setattr(stones, "_count_path", lambda text, x, y, size: real(text, x, y, size * 1.01))
        patched.setattr(stones, "_MARK", [])
        assert stones._mark() != first


def test_the_mark_is_the_same_at_every_start():
    """A set's order, and a string's hash, differ from one process to the next: the mark must not."""
    code = ("import os, sys; os.environ['QT_QPA_PLATFORM'] = 'offscreen'; sys.path.insert(0, sys.argv[1]); "
            "from PyQt6.QtGui import QGuiApplication; a = QGuiApplication([]); from app.qt import stones; "
            "print(stones._mark())")
    marks = set()
    for seed in ("1", "2"):
        out = subprocess.run([sys.executable, "-c", code, ROOT], capture_output=True, text=True, timeout=60,
                             env=dict(os.environ, PYTHONHASHSEED=seed))
        marks.add(out.stdout.strip())
    assert len(marks) == 1 and len(marks.pop()) == 16, out.stderr


def test_old_files_go_and_two_windows_leave_each_others_alone(qapp, monkeypatch):
    key = stones._key(1.0, "M")
    sheet = stones.build(*key)
    stones._write_sheet(key, sheet)
    folder = os.path.dirname(stones._sheet_path(key))
    ours = os.path.basename(stones._sheet_path(key))
    old = ["stones-3.0.27-0123456789abcdef-1-M.sheet", f"stones-3.0.1-{stones._mark()}-1-M.sheet"]
    for name in old + [ours + ".1.2.part", ours + ".3.4.part", "メモ.txt"]:
        with open(os.path.join(folder, name), "wb") as f:
            f.write(b"x")
    long_ago = os.path.getmtime(stones._sheet_path(key)) - stones.PART_LEFT_S - 60
    os.utime(os.path.join(folder, ours + ".1.2.part"), (long_ago, long_ago))
    stones._write_sheet(key, sheet)
    # another version's and another drawing's go, and a half file a crash left; one being written now stays
    assert _files() == sorted([ours, ours + ".3.4.part", "メモ.txt"])
    for n, dpr in enumerate((1.25, 1.5, 1.75, 2.0)):                  # a window carried over many screens
        os.utime(stones._sheet_path(key), (long_ago, long_ago))
        stones._write_sheet((dpr, "M"), sheet)
    kept = [name for name in _files() if name.endswith(".sheet")]
    assert len(kept) == stones.SHEETS_KEPT and ours not in kept       # the newest stay


def test_two_windows_starting_at_once_both_get_a_whole_sheet(qapp):
    key = stones._key(1.0, "M")
    sheet = stones.build(*key)
    wrong, stop = [], threading.Event()

    def read():
        while not stop.is_set():
            got = stones._read_sheet(key)
            if got is not None and not _same(got, sheet):
                wrong.append(got)

    readers = [threading.Thread(target=read) for _ in range(2)]
    writers = [threading.Thread(target=lambda: [stones._write_sheet(key, sheet) for _ in range(15)]) for _ in range(2)]
    for t in readers + writers:
        t.start()
    for t in writers:
        t.join(30)
    stop.set()
    for t in readers:
        t.join(30)
    assert not wrong
    stones._write_sheet(key, sheet)
    assert _same(stones._read_sheet(key), sheet)
    assert [n for n in _files() if n.endswith(".part")] == []


def test_a_drive_that_takes_no_file_leaves_the_stones_drawn_as_ever(qapp, monkeypatch):
    def full(*_a, **_k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(stones.os, "replace", full)
    ready = []
    stones.get(1.0, "M", ready=ready.append)
    assert wait_until(lambda: ready, timeout=10)
    assert not stones._write_sheet((1.0, "M"), ready[0])
    assert [n for n in _files() if n.endswith(".sheet")] == []
