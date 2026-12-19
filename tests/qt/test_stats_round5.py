"""Stats round 5 (STATS-ADAPT, Sonic 12-17: "a surasura progress tracker", DESIGN5.md): Surasura's bird as *you* at
How far's line end, two beats then at rest — never on the road (Sonic 12-18: the mix of look 5's A and B) —, Piyo's
chick on its tile, the greeting in three states, one *this month* fact in three places, the road's warmer counts,
and the reading mark drawn (the font has no 📖)."""
import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtWidgets import QWidget

from app.qt import strings

LONG_JA = "ラジオ雑談 〜深夜二時の放送室〜"
LONG_ZH = "那些年，我们一起追的女孩"


def _known(first, last):
    return {"known": {"total": 4492, "months": [[first, 690], [last, 4492]]}, "month": last}


EARNED = {"key": "finished-hours-200", "group": "hours", "earned": True, "month": "2026-12", "need": 200,
          "have": 200, "kind": "finished-hours", "rare": False}


@pytest.mark.parametrize("first,last,want", [
    ("2026-12", "2026-12", strings.STATS_GREET_NEW),
    ("2025-01", "2026-12", strings.STATS_GREET_STEADY.format(when=strings.STATS_GREET_MONTH.format(n=24))),
    ("2024-12", "2026-12", strings.STATS_GREET_STEADY.format(when=strings.STATS_GREET_YEAR.format(n=3))),
])
def test_the_greeting_counts_your_months_from_the_first_known_word(first, last, want):
    # Why: the greeting replaces *since Jan 2025*; month 25 on is a year, never "Month 37"
    from app.qt.stats_board import greeting
    assert greeting(_known(first, last), []) == want


def test_the_greeting_names_a_milestone_earned_this_month_and_is_empty_before_a_read(monkeypatch):
    # Why: one fact (the newest earned, this month) drives the greeting, the road's ✦ new and the record's tag
    from app.qt import stats_ach, stats_board
    monkeypatch.setattr(stats_ach, "ach_words", lambda a: ("200 hours in Finished", "", "", ""))
    monkeypatch.setattr("app.services.achievements.newest", lambda all_, count=2: all_[:count])
    figures = _known("2025-01", "2026-12")
    assert stats_board.greeting(figures, [EARNED]) == strings.STATS_GREET_MILESTONE.format(
        when=strings.STATS_GREET_MONTH.format(n=24), name="200 hours in Finished")
    older = dict(EARNED, month="2026-10")
    assert stats_board.fresh(figures, [older]) is None, "last month's is history, not news"
    assert stats_board.greeting(figures, [older]).endswith("you are still here.")
    assert stats_board.greeting({}, []) == "" and stats_board.greeting({"month": "2026-12"}, []) == ""


def _road(qapp, width, big=False):
    from app.qt.stats_road import NextRoad
    road = NextRoad(big=big, board=True)
    road.resize(width, 200)
    road.show()
    earned = [(f"{n} words · Dec 2025", n == 2, 21 + n) for n in range(5)]
    ahead = [("5,000 words", "508 to go · ≈ Mar 2027", "", "words"), (LONG_ZH, "37 to go", "", "ach"),
             (LONG_JA, "within reach ≈ May 2027", "", "goal")]
    road.show_road(earned, 12, "", ahead, 0.7, "20 behind you", "latest · 50 hours in Finished")
    road.resize(width, road.height())
    road._lay(force=True)
    return road


@pytest.mark.parametrize("width", [1116, 892, 722, 420, 360])
def test_the_road_carries_no_bird_at_any_width(qapp, width):
    # Why: Sonic 12-18 — one bird on the board, at How far's line end; the road keeps only its stones and glow
    from app.qt.sort_screen import Mark
    for big in (False, True):
        road = _road(qapp, width, big)
        assert not road.findChildren(Mark) and not hasattr(road, "bird")
        road.close()


@pytest.mark.parametrize("width", [1116, 722, 520, 360])
def test_the_charts_bird_stays_inside_the_chart_at_every_width(qapp, width):
    # Why: the perch column is placed from the chart's right edge: a narrow board must never push the bird off it
    from app.qt.stats_page import KnownChart
    chart = KnownChart()
    chart.resize(width, 104)
    chart.set_perch(True)
    chart.set_data([["2025-01", 690], ["2025-09", 2100], ["2026-12", 4492]], [], [])
    chart.show()
    g = chart.bird.geometry()
    assert chart.bird.isVisibleTo(chart)
    assert 0 <= g.left() and g.right() < chart.width() and g.top() >= 0, (width, g)
    chart.close()


def test_the_bird_beats_twice_then_rests_and_is_still_under_the_freeze(qapp, monkeypatch):
    # Why: calm, not a game — two beats when it appears, then at rest; reduced motion / the freeze: never moves
    from app.qt import freeze
    from app.qt.stats_road import bird
    host = QWidget()
    host.show()
    freeze.set_frozen(False)
    b = bird(26, host)
    b.show()
    assert b.running and b.rest.isActive(), "beating, with its rest timed"
    b.rest.timeout.emit()
    assert not b.running and b.angle == 0.0, "at rest in the mark's own pose"
    b.beat()
    assert b.running, "the pointer coming in wakes it again"
    freeze.set_frozen(True)
    b._sync()
    assert not b.on_clock and b.angle == 0.0
    assert not b.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent), "a clear ground: it stands on a slab"
    host.close()


def test_the_board_has_one_bird_at_how_fars_line_end_and_piyos_chick_on_its_tile(qapp):
    # Why: Sonic 12-18 — the bird at the end of the first graph, Piyo on Piyo; two birds would stop meaning *you*
    from app.qt import stats_board
    from app.qt.sort_screen import Mark
    from app.qt.stats_parts import Face, Gem
    assert not hasattr(stats_board, "LIFT"), "one look, no switch"
    board = stats_board.Board()
    birds = board.findChildren(Mark)
    assert birds == [board.chart.bird]
    piyo = board.tiles["piyo"]
    assert piyo.findChildren(Face) and not piyo.findChildren(Gem)


def test_piyos_section_wears_its_chick(qapp):
    # Why: B's Piyo by the section's question is kept with the mix
    from app.qt.stats_parts import Face
    from app.qt.stats_piyo import PiyoSection
    section = PiyoSection(False)
    assert section.findChildren(Face)


def test_the_charts_perch_keeps_the_plot_out_from_under_the_bird(qapp):
    # Why: the bird stands in a column of its own: no bar or grid line runs under it
    from app.qt.stats_page import KnownChart
    chart = KnownChart()
    chart.resize(800, 120)
    chart.set_data([["2025-01", 690], ["2026-12", 4492]], [], [])
    plain = chart._plot().right()
    chart.set_perch(True)
    assert chart._plot().right() == chart.width() - chart.PERCH < plain
    assert chart.bird.isVisibleTo(chart)
    chart.set_data([], [], [])
    assert not chart.bird.isVisibleTo(chart), "no line, no bird"


def test_the_record_tags_only_this_months_newest(qapp):
    # Why: *you did this* is one quiet line on one row, gone with the month
    from app.qt.stats_ach import Record
    rec = {"months": [["2026-12", [dict(EARNED, what=None)]], ["2026-10", [dict(EARNED, key="hours-100")]]],
           "earlier": [], "count": 2}
    record = Record()
    record.show_record(rec, "finished-hours-200")
    tagged = [w for w in record.findChildren(QWidget) if getattr(w, "text", None) and w.text() == strings.ACH_DID_THIS]
    assert len(tagged) == 1 and tagged[0].parent() is record.lines[0]
    record.show_record(rec, None)
    qapp.processEvents()
    assert not [w for w in record.findChildren(QWidget)
                if getattr(w, "text", None) and w.text() == strings.ACH_DID_THIS and not w.isHidden()
                and w.parent() in record.lines]


def test_the_road_says_behind_you_and_the_ledger_keeps_so_far():
    # Why: warmer words on the road; the ledger's head stays a count (DESIGN5 § 3)
    from app.qt.stats_ach import count_words
    all_ = [EARNED, dict(EARNED, key="b"), dict(EARNED, key="c", earned=False)]
    assert count_words(all_, road=True) == strings.ACH_BEHIND.format(n=2)
    assert count_words(all_) == strings.ACH_SO_FAR.format(n=2)
    assert count_words(all_, form="of_total", road=True) == strings.ACH_OF_TOTAL.format(n=2, of=3)


def test_the_reading_mark_is_drawn_not_an_emoji(qapp):
    # Why: 📖 drew as a white box (the app's font has no glyph): the mark is painted, in the words' dim ink
    from PyQt6.QtGui import QColor, QImage, QPainter
    from app.qt import rows
    img = QImage(20, 20, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    rows.icon(p, "book", QRectF(2, 2, 16, 16), QColor("#ffffff"))
    p.end()
    inked = sum(1 for x in range(20) for y in range(20) if img.pixelColor(x, y).alpha() > 0)
    assert 20 < inked < 200, "an outline, not a filled box"
    assert not hasattr(strings, "STATS_READING_MARK")
