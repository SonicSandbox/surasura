"""The Stats window (Sonic's feature 1, 2026-12-13; `app/qt/stats_window.py`): four figures, read only.

What a wrong answer would cost a learner: a figure drawn from another language, or from an older read that answered
late; a total with no bars, or bars with no total; a show's % unlike the main window's; an empty window with no word on
what to do; a window that writes to the store or the known words file. The rules are `app.services.stats`'
(tests/test_services_stats.py); here, what the window draws of them.
"""
import pytest

pytest.importorskip("PyQt6")

from app.qt import shell, strings, windows
from app.qt.stats_window import StatsWindow
from app.services import stats
from tests.qt.conftest import wait_until
from tests.qt.test_wiring import problems

FIGURES = {
    "known": {"total": 1234, "undated": 200, "months": [["2026-10", 1100], ["2026-11", 1180], ["2026-12", 1234]]},
    "made": {"total": 57, "undated": 0, "months": [["2026-10", 30], ["2026-11", 0], ["2026-12", 27]]},
    "hours": {"total": 12.5, "undated": 0.0, "months": [["2026-11", 10.0], ["2026-12", 2.5]]},
    "coverage": [[2, "夜市の味", 92.5, 1850, 2000], [1, "星屑ステーション", 90.0, 45, 50]],
    "store": True,
}


@pytest.fixture
def main(qapp):
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    yield win
    win.close()
    services.shutdown(0.5)


def _open(main):
    w = next(op for op in windows.OPENERS if op.name == "stats").open(main)
    assert isinstance(w, StatsWindow)
    assert wait_until(lambda: w.figures is not None)
    return w


def _rows(w):
    return [[w.coverage.topLevelItem(i).text(c) for c in range(3)] for i in range(w.coverage.topLevelItemCount())]


def test_the_window_draws_each_figure_its_total_its_bars_and_the_coverage_table(main, monkeypatch):
    asked = []
    monkeypatch.setattr(stats, "read", lambda language, *a: asked.append(language) or FIGURES)
    w = _open(main)
    assert asked == [w.language]
    assert w.known.total.text() == "1,234" and w.known.note.text() == strings.STATS_UNDATED.format(n=200)
    assert w.known.bars.months == FIGURES["known"]["months"] and w.known.span.text() == "2026-10 – 2026-12"
    assert w.made.total.text() == "57" and not w.made.note.isVisibleTo(w)
    assert w.hours.total.text() == "12.5 h" and w.hours.bars.months == FIGURES["hours"]["months"]
    assert _rows(w) == [["夜市の味", "92.5 %", "1,850 of 2,000"], ["星屑ステーション", "90.0 %", "45 of 50"]]
    assert w.coverage.isVisibleTo(w) and not w.coverage_empty.isVisibleTo(w)
    found, _walked = problems(w)
    assert found == []
    # one of its kind: a second open raises the same window
    assert next(op for op in windows.OPENERS if op.name == "stats").open(main) is w
    w.close()


def test_a_month_bar_names_its_month_and_figure_under_the_pointer(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    w = _open(main)
    bars = w.made.bars
    bars.resize(300, 72)
    assert bars._at(0) == ["2026-10", 30] and bars._at(299) == ["2026-12", 27] and bars._at(150) == ["2026-11", 0]
    w.close()


def test_with_no_library_the_window_says_what_to_do_and_shows_no_table(main, monkeypatch):
    empty = {"known": dict(stats.EMPTY), "made": dict(stats.EMPTY), "hours": dict(stats.EMPTY), "coverage": [],
             "store": False}
    monkeypatch.setattr(stats, "read", lambda language, *a: empty)
    w = _open(main)
    for fig in (w.known, w.made, w.hours):
        assert fig.total.text() == strings.STATS_NONE_YET and not fig.bars.isVisibleTo(w)
    assert not w.coverage.isVisibleTo(w) and w.coverage_empty.text() == strings.STATS_NO_LIBRARY
    w._show(w.language, w.reads, dict(empty, store=True))       # a library, never Generated
    assert w.coverage_empty.text() == strings.STATS_COVERAGE_EMPTY
    w.close()


def test_an_older_read_or_another_languages_is_never_drawn(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    w = _open(main)
    old = w.reads
    drawn = []
    real_show = w._show
    w._show = lambda *a: drawn.append(a) or real_show(*a)
    w.read()                                                     # the newest read: answered and drawn first
    assert wait_until(lambda: len(drawn) == 1)
    late = dict(FIGURES, coverage=[[9, "古い", 10.0, 1, 10]])
    w._show(w.language, old, late)                               # the first read, answering after the second
    assert _rows(w)[0][0] == "夜市の味"
    w._show("zh" if w.language != "zh" else "ja", w.reads, late)  # another language's
    assert _rows(w)[0][0] == "夜市の味" and all(r[0] != "古い" for r in _rows(w))
    w.close()


def test_the_window_reads_the_real_figures_on_a_worker_with_nothing_there(main):
    # the test root holds no library and no known words: every figure its empty state, nothing raised
    w = _open(main)
    assert w.figures["store"] is False and w.figures["coverage"] == []
    assert w.known.total.text() == strings.STATS_NONE_YET
    w.close()


def test_a_failed_read_says_why_and_a_language_switch_never_leaves_the_old_figures(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    w = _open(main)
    assert w.known.total.text() == "1,234"

    def broken(language, *a):
        raise RuntimeError("busy")
    monkeypatch.setattr(stats, "read", broken)
    w.language_changed("zh" if w.language != "zh" else "ja")
    assert w.known.total.text() == strings.STATS_NONE_YET and not w.coverage.isVisibleTo(w)
    assert wait_until(lambda: w.status.text() == strings.STATS_READ_FAILED.format(why="busy"))
    w.close()


def test_the_hours_note_shows_from_three_minutes_and_one_month_shows_alone(main, monkeypatch):
    few = dict(FIGURES, hours={"total": 1.0, "undated": 0.04, "months": [["2026-12", 0.96]]})
    monkeypatch.setattr(stats, "read", lambda language, *a: few)
    w = _open(main)
    assert not w.hours.note.isVisibleTo(w) and w.hours.span.text() == "2026-12"
    w._show(w.language, w.reads, dict(few, hours=dict(few["hours"], undated=0.05)))
    assert w.hours.note.isVisibleTo(w)
    w.close()


def test_the_window_brought_forward_reads_again(main, monkeypatch):
    from app.qt import stats_window
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    monkeypatch.setattr(stats_window, "REREAD_S", 0.0)
    w = _open(main)
    before = w.reads
    from PyQt6.QtCore import QEvent
    w.event(QEvent(QEvent.Type.WindowActivate))
    assert w.reads == before + 1
    w.close()
