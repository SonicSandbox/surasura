"""Stats, cut from stone — baked once a size, laid down at every paint (STATS-CUT; TheForge
tracks/window/work/stats-facet/BUILD-SPEC.md § 5, § 6). Counted in bakes and shape calls, never timed: a paint that has
its picture works nothing out; a resize bakes one picture a turn of the event loop, never in the paint."""
import pytest
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

from app import stats_cut, theme
from app.qt import stats_stone, style
from tests.qt.conftest import wait_until

LEVELS = [("N5", .92, .05), ("N4", .83, .15), ("N3", .41, .30), ("N2", .12, .20), ("N1", .02, .05)]


class Bars(QWidget):
    """Five JLPT bars as the level list lays them: one picture each, the lit level N4."""
    def __init__(self, levels=LEVELS):
        super().__init__()
        self.levels = list(levels)
        self.resize(760, 20 * len(self.levels) + 20)

    def bar(self, i):
        return QRectF(10, 10 + i * 20, self.width() - 20, 10)

    def paintEvent(self, event):
        p = QPainter(self)
        for i, (key, known, coming) in enumerate(self.levels):
            stats_stone.paint_stone_bar(p, self.bar(i), key, known, coming, dim=key != "N4")
        p.end()


@pytest.fixture(autouse=True)
def fresh(qapp, monkeypatch):
    monkeypatch.setattr(stats_stone, "SETTLE_MS", 0)
    stats_stone.clear()
    stats_stone._state["dpr"] = None
    yield
    stats_stone.clear()


@pytest.fixture
def bars(qapp):
    made = []

    def make(levels=LEVELS):
        w = Bars(levels)
        made.append(w)
        return w
    yield make
    for w in made:
        w.close()
        w.deleteLater()


def _settled(w):
    w.show()
    w.repaint()
    assert wait_until(lambda: stats_stone.waiting() == 0)
    w.repaint()


def _spy(monkeypatch):
    calls = {"hewn": 0}
    real = stats_cut.hewn

    def hewn(*args, **kwargs):
        calls["hewn"] += 1
        return real(*args, **kwargs)
    monkeypatch.setattr(stats_cut, "hewn", hewn)
    return calls


def test_no_repaint_rebuild(bars, monkeypatch):
    # Why: a paint that has its picture lays it down and does nothing else — no shape worked out, nothing baked
    w = bars()
    _settled(w)
    calls, before = _spy(monkeypatch), stats_stone.baked()
    for _ in range(50):
        w.repaint()
    assert calls["hewn"] == 0 and stats_stone.baked() == before and stats_stone.waiting() == 0


def test_the_first_paint_bakes_at_most_four(bars):
    # Why: bars never seen before are baked in their first paint (never a blank or flat bar by surprise), but at most
    # four in a turn; the fifth lays down the empty well and waits its turn
    w = bars()
    before = stats_stone.baked()
    img = w.grab().toImage()
    assert stats_stone.baked() - before == stats_stone.FIRST_PAINT and stats_stone.waiting() == 1
    well = QColor(theme.colours()[stats_cut.WELL])
    assert img.pixelColor(int(w.bar(4).center().x()), int(w.bar(4).center().y())) == well
    assert img.pixelColor(14, int(w.bar(0).center().y())) != well, "a baked bar shows its stone"
    assert wait_until(lambda: stats_stone.waiting() == 0)
    assert stats_stone.baked() - before == len(LEVELS)


def test_one_bar_a_turn(bars):
    # Why: a resize never bakes in the paint (tier 1: what he's looking at stays smooth); each bar lays its old picture
    # down, cut to the bar, and the queue bakes one picture a turn of the event loop, updating that bar only
    w = bars()
    _settled(w)
    turns = {"n": 0}
    stats_stone._timer().timeout.connect(lambda: turns.__setitem__("n", turns["n"] + 1))
    before = stats_stone.baked()
    w.resize(980, w.height())
    img = w.grab().toImage()
    assert stats_stone.baked() == before, "nothing baked in the resize's paint"
    assert stats_stone.waiting() == len(LEVELS)
    background = img.pixelColor(2, 2)
    for i in range(len(LEVELS)):
        assert img.pixelColor(14, int(w.bar(i).center().y())) != background, f"bar {i} still shows its stone"
    assert wait_until(lambda: stats_stone.waiting() == 0)
    assert stats_stone.baked() - before == len(LEVELS) <= turns["n"], "one bake a turn, never two"


def test_new_numbers_keep_the_geometry(bars, monkeypatch):
    # Why: one more known word redoes the display list and one bake, never the stone's edges
    w = bars()
    _settled(w)
    misses, before = stats_cut.stone.cache_info().misses, stats_stone.baked()
    key, known, coming = w.levels[2]
    w.levels[2] = (key, known + 3 / 740, coming)
    w.repaint()
    assert wait_until(lambda: stats_stone.waiting() == 0)
    assert stats_stone.baked() - before == 1
    assert stats_cut.stone.cache_info().misses == misses


def test_sub_pixel_change_bakes_nothing(bars, monkeypatch):
    # Why: a number that moves the join by less than a device pixel shows nothing new: nothing is asked or baked
    w = bars()
    _settled(w)
    calls, before = _spy(monkeypatch), stats_stone.baked()
    key, known, coming = w.levels[1]
    w.levels[1] = (key, known + .2 / 740, coming - .1 / 740)
    w.repaint()
    assert stats_stone.waiting() == 0 and stats_stone.baked() == before and calls["hewn"] == 0


def _paint_at(dpr, w=700.0, h=10.0):
    target = QPixmap(round((w + 20) * dpr), round((h + 20) * dpr))
    target.setDevicePixelRatio(dpr)
    target.fill(Qt.GlobalColor.transparent)
    p = QPainter(target)
    stats_stone.paint_stone_bar(p, QRectF(10, 10, w, h), "N4", .83, .15)
    stats_stone.paint_swatch(p, QRectF(10, 0, theme.size("stats-swatch-w", style.current()[1]),
                                       theme.size("stats-swatch-h", style.current()[1])), "k")
    p.end()


def test_scale_change_drops_pictures(qapp):
    # Why: a picture is at the device's scale; at a new scale it is baked again, never stretched
    _paint_at(1.0)
    assert {pm.devicePixelRatio() for pm in stats_stone._pictures.values()} == {1.0}
    _paint_at(1.5)
    pms = list(stats_stone._pictures.values())
    assert {pm.devicePixelRatio() for pm in pms} == {1.5}
    assert max(pm.width() for pm in pms) == 1050, "700 px at 150 %"


def test_the_pictures_are_capped(qapp):
    # Why: memory stays bounded however many titles a long table shows (BUILD-SPEC § 5 rule 8)
    target = QPixmap(100, 10)
    p = QPainter(target)
    for i in range(stats_stone.PICTURES + 40):
        stats_stone._state["spent"] = 0                # (each its own turn: baked in its first paint)
        stats_stone.paint_stone_bar(p, QRectF(0, 2, 62, 6), f"title:{i}", .5)
    p.end()
    assert len(stats_stone._pictures) == stats_stone.PICTURES
    QApplication.processEvents()
