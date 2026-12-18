"""Stats round 4 (STATS-ADAPT, Sonic 12-17; look4): the goal title's stone is its cover, cut to a square — the cached
picture only, a drawn cut without one, never asked online; Hours' tile as a shelf weighted by hours (the switch); the
reading hours' 📖 opens *Reading speed*; `covers.decoded`'s online flag never shadows its own `ask`."""
import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtTest import QTest

from app.qt import covers, strings
from app.services import stats

GOAL_JA = "ラジオ雑談 〜深夜二時の放送室〜"
GOAL_ZH = "那些年，我们一起追的女孩"


def _paint_goal(qapp, title, ref):
    from app.qt.stats_road import goal_cover
    img = QImage(40, 40, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    goal_cover(p, QPointF(20, 20), 32, title, ref, 1.0)
    p.end()
    return img


@pytest.mark.parametrize("title", [GOAL_JA, GOAL_ZH])
def test_a_goal_without_a_cached_cover_is_a_drawn_cut_and_nothing_is_asked_online(qapp, monkeypatch, title):
    # Why: the road may never download (covers_download's switch, Sonic's round-4 rule); no file → the drawn cut
    asked = []
    monkeypatch.setattr(covers, "ask", lambda refs, gone=False: asked.append(refs) or 0)
    monkeypatch.setitem(covers._online, "fetcher", object())             # the switch on: still never asked from here
    img = _paint_goal(qapp, title, [7, "anilist", None, "cache:none-such.jpg", False])
    assert asked == []
    assert img.pixelColor(20, 20).alpha() == 255, "the cut fills its square"
    assert img.pixelColor(1, 1).alpha() == 0, "nothing painted outside it"
    img = _paint_goal(qapp, title, None)                                 # no record at all: the same cut
    assert img.pixelColor(20, 20).alpha() == 255


def test_a_shown_title_still_asks_its_cover_online_when_the_switch_is_on(qapp, monkeypatch):
    # Why (a round-3 regression): `decoded`'s flag was named `ask` and shadowed `covers.ask` — a library row's first
    # paint with covers on raised TypeError ('bool' is not callable)
    asked = []
    monkeypatch.setattr(covers, "ask", lambda refs, gone=False: asked.append(refs) or 0)
    monkeypatch.setitem(covers._online, "fetcher", object())
    ref = (9, "generated", None, None, False)
    assert covers.decoded(ref, 40, 60, 1.0) is None
    assert asked == [(ref,)]
    assert covers.decoded(ref, 40, 60, 1.0, online=False) is None and len(asked) == 1


def test_the_road_paints_a_goal_stone_as_its_cover_and_others_as_outlines(qapp, monkeypatch):
    from app.qt import stats_road
    painted = []
    monkeypatch.setattr(stats_road, "goal_cover", lambda p, c, side, title, ref, dpr, on_ready=None:
                        painted.append((title, ref, side)))
    road = stats_road.NextRoad(board=True)
    road.resize(1116, 200)
    ref = (7, "anilist", None, "cache:w6.jpg", False)
    ahead = [("5,000 words", "508 to go", "", "words", None), ("1,000 cards", "963 of 1,000", "", "ach", None),
             (GOAL_JA, "within reach ≈ May 2027", "", "goal", ref)]
    road.show_road([], 0, "", ahead, 0.4)
    road.resize(1116, road.height())
    road.grab()
    assert painted and painted[-1][:2] == (GOAL_JA, ref)
    assert road._goal(2) and not road._goal(1) and not road._goal(0)
    road.resize(380, road.height())                                     # stacked rows: the goal's mark is its cover too
    road._lay(force=True)
    painted.clear()
    road.grab()
    assert [x[0] for x in painted] == [GOAL_JA]


def test_the_road_reads_the_goal_cover_from_the_figures(qapp):
    # the reach row carries the title's key and cover (bank schema 2) through `achievements.ahead` to the road
    from app.qt.stats_board import road_show
    from app.qt.stats_road import NextRoad
    from app.services import achievements
    ref = [7, "anilist", None, "cache:w6.jpg", False]
    figures = {"month": "2026-12", "known": {"total": 0, "undated": 0, "months": []},
               "reach": [[GOAL_ZH, "2027-05", "w6", ref]]}
    road = NextRoad(board=True)
    road_show(road, figures, [], board=True)
    goal = [a for a in road.ahead if a[3] == "goal"]
    assert goal and goal[0][0] == GOAL_ZH and goal[0][4] == tuple(ref)
    assert strings.ACH_REACH_TIP.format(pct=stats.REACH_PCT).split(":")[1].strip().startswith("you would know 90 %")
    old = [x for x in achievements.ahead({"month": "2026-12", "reach": [["旧い", None]]}, []) if x["kind"] == "goal"]
    assert old and old[0]["cover"] is None and old[0]["title"] == "旧い", "an older bank's two-field row still reads"


def test_the_shelf_weights_each_spine_by_its_hours_and_keeps_inside_the_tile(qapp):
    from app.qt.stats_road import CoverShelf
    from app.qt.stats_parts import px, size
    shelf = CoverShelf()
    spines = [("夏の終わりの手紙", None, 22.0), ("灯りの島", None, 2.0), ("我们的少年时代", None, 0.0),
              ("雪国の郵便局", None, 40.0)]
    shelf.show_spines(spines)
    w = shelf.widths(300)
    assert len(w) == 4 and sum(w) + px(2) * 3 == pytest.approx(300)
    assert min(w) >= size("stats-shelf-min") - 1e-6, "a title with no hours is still a spine"
    assert w[3] > w[0] > w[1] >= w[2]
    many = [(f"第{k}話", None, 1.0) for k in range(200)]
    shelf.show_spines(many)
    w = shelf.widths(300)
    assert sum(w) + px(2) * (len(w) - 1) <= 300 + 1e-6 and len(w) < 200, "as many as fit, never past the edge"
    shelf.show_spines([])
    assert shelf.widths(300) == []


def test_the_hours_tile_switch_builds_the_shelf(qapp, monkeypatch):
    from app.qt import stats_board
    from app.qt.stats_road import CoverShelf, CoverStrip
    monkeypatch.setattr(stats_board, "HOURS_TILE", "shelf")
    assert isinstance(stats_board.Board().d_covers, CoverShelf)
    monkeypatch.setattr(stats_board, "HOURS_TILE", "covers")
    assert isinstance(stats_board.Board().d_covers, CoverStrip)


def test_the_reading_rows_mark_opens_reading_speed_by_click_and_by_key(qapp):
    # Why: reading hours come from *Reading speed*; the 📖 says so and opens it (no new setting)
    from app.qt.stats_figures import HoursSection
    from app.qt.stats_parts import Link
    hours = HoursSection(False)
    titles = [{"key": "r1", "title": "風の通り道", "status": "finished", "kind": "reading", "hours": 12.0,
               "finished_hours": 12.0},
              {"key": "s1", "title": "海辺の図書館", "status": "finished", "kind": "shows", "hours": 20.0,
               "finished_hours": 20.0}]
    hours.show_figures({"hours": {"total": 32.0, "undated": 0.0, "months": [["2026-12", 32.0]]}, "month": "2026-12",
                        "titles": titles})
    links = hours.kinds.findChildren(Link)
    assert len(links) == 1 and links[0].icon == "book" and "📖" not in links[0].text()
    assert links[0].toolTip() == strings.STATS_READING_TIP and links[0].accessibleName().startswith("Reading")
    pressed = []
    hours.speed.connect(lambda: pressed.append(1))
    QTest.mouseClick(links[0], Qt.MouseButton.LeftButton)
    QTest.keyClick(links[0], Qt.Key.Key_Return)
    assert pressed == [1, 1]
    hours.show_figures({"hours": stats.empty(), "month": "2026-12", "titles": titles[1:]})
    assert hours.kinds.findChildren(Link) == [] or all(not l.isVisible() for l in hours.kinds.findChildren(Link))


def test_reading_speed_is_a_setting_the_settings_page_can_reveal():
    # the 📖's target names a real row (the catalog's), never a made-up key
    from app.qt import settings_catalog
    located = settings_catalog.locate("chars_per_minute")
    assert located is not None and located[1] == "chars_per_minute"
    assert settings_catalog.ROW["chars_per_minute"].keys == ("logic.selection.chars_per_minute",)
