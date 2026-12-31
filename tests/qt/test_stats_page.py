"""The Stats tab (the user's mock, 2026-12-17; `app/qt/stats_page.py`): a fifth main tab in place of PR 990's window, read
only. Redrawn by STATS-ADAPT (DESIGN2/3.md): a board of six tiles, each a section's one figure; a press folds the
board into the rail and opens that section's slab under it; Esc, Back, ‹ and ✕ give the board back.

What a wrong answer would cost a learner: a figure from another language, or from an older read that answered late; a
tab that blocks the window while it reads; a tile that points at a section that isn't there; a Piyo slab that says
"not yet" to someone whose rounds simply aren't kept; a page that writes. The rules are `app.services.stats`'
(tests/test_services_stats.py); here, what the tab draws of them. The bank (paint the last figures at once) has its
own tests (test_stats_round3.py): here it is stubbed, so no test paints another test's banked figures.
"""
import os
import subprocess
import sys

import pytest

pytest.importorskip("PyQt6")

from app.qt import stats_parts, settings_catalog, shell, strings, windows
from app.qt import stats_page
from app.qt.stats_page import StatsPage
from app.services import stats
from tests.qt.conftest import wait_until
from tests.qt.test_wiring import problems

PIYO = {"rounds": 12, "answers": 140, "lately": {"right": 17, "of": 20}, "days_in_a_row": 5, "last_practised": None,
        "patterns": [], "accuracy": {}, "levels": {}}
TITLES = [
    {"key": "w1", "title": "夜市の味", "status": "current", "kind": "shows", "episodes": 3, "pct": 88.3, "lines": 60.0,
     "eps": [5, 0, 6], "new": 11 / 3, "ready": 1, "hours": 0.4, "finished_hours": 0.2, "cards": 3, "done": None,
     "seen": "2026-12", "cover": None},                  # (a show half in Finished: 0.2 h of it there)
    {"key": "w2", "title": "星屑ステーション", "status": "finished", "kind": "films", "episodes": 1, "pct": 99.0,
     "lines": None, "eps": [1], "new": 1.0, "ready": 0, "hours": 1.8, "finished_hours": 1.8, "cards": 5,
     "done": "2026-12", "seen": "2026-12", "cover": None},
    {"key": "w3", "title": "旅の手帖", "status": "current", "kind": "youtube", "episodes": 2, "pct": 55.0, "lines": 10.0,
     "eps": [40, 30], "new": 35.0, "ready": 0, "hours": 0.0, "finished_hours": 0.0, "cards": 1, "done": None,
     "seen": None, "cover": None},
]
FIGURES = {
    "known": {"total": 1234, "undated": 200, "months": [["2026-10", 1100], ["2026-11", 1180], ["2026-12", 1234]]},
    "made": {"total": 57, "undated": 0, "months": [["2026-10", 30], ["2026-11", 0], ["2026-12", 27]]},
    "hours": {"total": 12.5, "undated": 0.0, "months": [["2026-11", 10.0], ["2026-12", 2.5]]},
    "coverage": [["w2", "星屑ステーション", 99.0, 1980, 2000]],
    "store": True,
    "current": {"pct": 87.4, "titles": 3, "known": 874, "counted": 1000},
    "hours_finished": 2.0,                              # the titles' finished_hours summed: one thing, counted once
    "milestones": [["2026-10", 1000]],
    "month": "2026-12",
    "today": "2026-12-17",
    "piyo": PIYO,
    "piyo_keeping": True,
    "titles": TITLES,
    "sweep": {"count": 0, "first": None, "title": None},
    "piyo_history": None,
    "library": {"known": 8600, "counted": 10000},
    "passed": 1_200_000,
    "then_now": {"w1": [71.0, 88.3, "added", "2026-08"]},
    "needed": [["気持ち", 42, "2026-11"], ["大丈夫", 30, "2026-10"]],
    "ukai": None,
    "reach": [],
    "kept_since": "2026-10",
}
FIGURES_ZH = dict(
    FIGURES,
    known={"total": 860, "undated": 0, "months": [["2026-11", 700], ["2026-12", 860]]},
    current={"pct": 81.0, "titles": 1, "known": 810, "counted": 1000},
    titles=[dict(TITLES[0], key="z1", title="隐秘的角落", pct=81.0),
            dict(TITLES[1], key="z2", title="流浪地球")],
    then_now={},
    needed=[["觉得", 25, "2026-11"]],
)
EMPTY = {"known": stats.empty(), "made": stats.empty(), "hours": stats.empty(), "coverage": [], "store": False,
         "current": {"pct": None, "titles": 0, "known": 0, "counted": 0}, "hours_finished": 0.0, "milestones": [],
         "month": "2026-12", "today": "2026-12-17", "piyo": None, "piyo_keeping": True, "titles": [],
         "sweep": {"count": 0, "first": None, "title": None}, "piyo_history": None,
         "library": {"known": 0, "counted": 0}, "passed": 0, "then_now": {}, "needed": [], "ukai": None, "reach": [],
         "kept_since": None}
BANKED = []                                             # the languages banked, in order (the stubbed `stats.bank`)


@pytest.fixture(autouse=True)
def no_bank(monkeypatch):
    """No banked figures painted, nothing banked to disk: each read's bank call is only counted (the W4 step's end)."""
    BANKED.clear()
    monkeypatch.setattr(stats, "banked", lambda language, *a, **k: None)
    monkeypatch.setattr(stats, "bank", lambda language, figures, *a, **k: BANKED.append(language) or True)


@pytest.fixture
def main(qapp):
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    yield win
    win.close()
    services.shutdown(0.5)


def _answer(monkeypatch, figures=FIGURES, asked=None, of=None):
    """`stats.read` and `stats.read_needed` answering `figures` (or `of[language]`), each read's language noted."""
    def pick(language):
        return of[language] if of else figures

    def read(language, *a, **k):
        if asked is not None:
            asked.append(language)
        return pick(language)
    monkeypatch.setattr(stats, "read", read)
    monkeypatch.setattr(stats, "read_needed", lambda language, *a, **k: pick(language).get("needed") or [])


def _settle(page, _before=None):
    """Wait for a read to land in full: its figures drawn and its W4 (`read_needed`) step done (`landed`; an equal
    read is no longer banked again, round 6)."""
    assert wait_until(lambda: page.figures is not None and page.reads and page.landed == page.reads)
    return page


def _show(main):
    main.show_tab("stats")
    page = main.stats_page
    assert isinstance(page, StatsPage)
    return _settle(page, 0)


def _reread(page):
    before = len(BANKED)
    page.read()
    return _settle(page, before)


def _texts(cells):
    return [figure.text() for _cell, figure, _caption in cells]


def _choose(choice, value):
    choice._choose(choice.values().index(value))         # as a press on it does: `changed` told


def _table(media):
    t = media.table
    return [t.topLevelItem(i).text(0) for i in range(t.topLevelItemCount())]


def test_stats_is_a_main_tab_after_finished_and_the_old_window_and_its_door_are_gone():
    # why: the tab replaces PR 990's tool window and its Settings door; two ways in would drift apart
    assert shell.TABS == ("current", "finished", "stats", "needs", "settings")
    assert strings.TABS["stats"][0] == "Stats"
    assert all(op.name != "stats" for op in windows.OPENERS), "the tool window is replaced by the tab"
    assert all(row.id != "stats" for row in settings_catalog.ROWS), "so is its door in Settings"


def test_the_tab_is_built_the_first_time_it_shows_and_draws_how_far(main, monkeypatch):
    # why: never on the first frame's path; built once; How far's figures are the read's, W4 redraws Words alone
    asked = []
    _answer(monkeypatch, asked=asked)
    assert main.stats_page is None, "never built on the first frame's path"
    page = _show(main)
    assert asked == [main.language]
    assert {k: v for k, v in page.figures.items() if k != "jlpt"} == stats.plain(FIGURES)   # (+ the JLPT read's)
    assert page.eyebrow.text() == strings.STATS_YOUR.format(language=strings.LANGUAGE_NAMES[main.language])
    from app.qt.stats_board import greeting
    from app.services import achievements
    assert page.since.text() == greeting(page.figures, achievements.read(page.figures)) != "", "round 5: the greeting"
    assert page.head_why.toolTip().endswith(strings.STATS_HEAD_SINCE.format(month="Oct 2026")), "the date moved into the ?"
    board = page.board
    assert board.a_count.text() == "1,234" and board.a_hours.text() == strings.STATS_IMMERSED_VALUE.format(h=12.5)
    assert board.a_quiet.text() == strings.STATS_QUIET_LINE.format(pct=86, v="1.2 M")
    assert board.chart.months == FIGURES["known"]["months"] and board.chart.hours == {"2026-11": 10.0, "2026-12": 2.5}
    overview = page.sections["overview"]
    assert overview.count.text() == "1,234"
    assert overview.count_caption.text() == strings.STATS_KNOWN_COUNT + " · " + strings.STATS_GAIN.format(n="54")
    assert _texts(overview.readout.cells) == ["87 %", "≈ 12.5 h", "57"]
    assert overview.chart.months == FIGURES["known"]["months"] and overview.chart.marks == FIGURES["milestones"]
    assert overview.span.text() == strings.STATS_SPAN.format(first="Oct 2026", last="Dec 2026")
    assert page.drawn == {}, "no section is made or drawn before it is opened"
    for key in ("words", "media"):
        page.open_section(key)
    page.close_section()
    page._show(page.language, page.reads, dict(page.figures, needed=[]))
    assert page.drawn == {"words": 1}, "W4's own figures redraw Words & cards alone"
    found, _walked = problems(page)
    assert found == []
    main.show_tab("current")
    main.show_tab("stats")
    assert main.stats_page is page, "built once"


def test_each_tile_shows_its_sections_one_figure(main, monkeypatch):
    # why: the board is the page's first answer; a tile's figure and its rail entry's must be the section's own
    _answer(monkeypatch)
    page = _show(main)
    earned = sum(1 for a in page.sections["achievements"].all if a["earned"])
    assert {k: t.figure for k, t in page.board.tiles.items()} == {
        "jlpt": "",                                                 # (no JLPT levels in these figures)
        "overview": strings.STATS_ANSWER["overview"].format(n="1,234"),
        "achievements": strings.STATS_ANSWER["achievements"].format(n=earned),
        "media": strings.STATS_ANSWER["media"][1].format(n="3"),
        "hours": strings.STATS_ANSWER["hours"].format(h=12.5),
        "words": strings.STATS_ANSWER["words"][1].format(n="57"),
        "piyo": strings.STATS_ANSWER["piyo"][1].format(n=5)}
    parts = page.board.small_parts
    fig, covers, state = parts["media"]
    assert fig.text() == "87 %" and [r[3] for r in covers.rows] == [88.3, 55.0], "Current's titles, the best known first"
    assert state.text() == strings.STATS_THEN_NOW_TILE.format(title="夜市の味", then=71, now=88)
    fig, _bars, state = parts["hours"]
    assert fig.text() == strings.STATS_TILE_HOURS.format(h=12.5 / 3)
    assert not page.board.d_covers.isHidden() and state.text() == strings.STATS_TILE_NEWEST.format(
        title="星屑ステーション", month="Dec 26"), "the newest finished title's cover"
    fig, word, state = parts["words"]
    assert (fig.text(), word.text()) == ("57", "気持ち")
    assert state.text() == strings.STATS_NEEDED_TIMES[1].format(n="42")
    fig, cells, state = parts["piyo"]
    assert fig.text() == "5" and len(cells.cells) == 7
    assert state.text() == strings.STATS_TILE_RIGHT.format(right=17, of=20)


def test_a_month_on_the_chart_names_its_words_and_its_gain(main, monkeypatch):
    # why: the chart's only words are its tooltips; a wrong month or gain there is the learner's wrong figure
    _answer(monkeypatch)
    page = _show(main)
    chart = page.sections["overview"].chart
    chart.resize(300, 220)
    assert chart.index_at(0) == 0 and chart.index_at(299) == 2 and chart.index_at(150) == 1
    assert chart.tip(0) == strings.STATS_CHART_TIP.format(month="Oct 2026", n="1,100")
    assert chart.tip(2) == strings.STATS_CHART_TIP_GAIN.format(month="Dec 2026", n="1,234", gain="54")
    assert "Dec 2026" in chart.accessibleDescription()
    # the board's chart carries the hours a month behind the line: its tooltip says them too
    assert page.board.chart.tip(2).endswith("\n" + strings.STATS_CHART_HOURS_TIP.format(month="Dec 2026", h=2.5))
    # two milestones reached in one month: one dot, named for the higher (never two labels on one spot)
    chart.set_data(FIGURES["known"]["months"], [["2026-10", 1000], ["2026-10", 2500], ["2026-12", 5000]])
    assert chart.dots() == [["2026-10", 2500], ["2026-12", 5000]]


def test_with_nothing_read_yet_every_tile_says_so_and_piyo_tells_not_used_from_not_kept(main, monkeypatch):
    # why: an empty library must read as "nothing yet", never a 0 % or a stale figure; not kept is not "not yet"
    _answer(monkeypatch, EMPTY)
    page = _show(main)
    board, parts = page.board, page.board.small_parts
    assert page.eyebrow.text() == strings.STATS_YOUR.format(language=strings.LANGUAGE_NAMES[main.language])
    assert page.since.text() == ""
    assert board.a_count.text() == "" and board.chart.isHidden()
    for key in ("overview", "media", "hours", "words", "piyo"):
        assert board.tiles[key].figure == "", key
    assert [parts[k][0].text() for k in ("media", "hours", "words", "piyo")] == ["–"] * 4
    assert [parts[k][2].text() for k in ("media", "hours", "words", "piyo")] == [
        strings.STATS_TILE_EMPTY, strings.STATS_TILE_EMPTY, strings.STATS_TILE_NO_CARDS, strings.STATS_TILE_NO_PIYO]
    assert board.road.latest.full == strings.ACH_FIRST_NEXT
    overview = page.sections["overview"]
    assert overview.chart.isHidden() and overview.empty.isVisibleTo(overview)
    media = page.sections["media"]
    assert media.empty.text() == strings.STATS_NO_TITLES and media.empty.isVisibleTo(media)
    words = page.sections["words"]
    assert words.needed.isHidden(), "no words you needed until W4 has some"
    piyo = page.sections["piyo"]
    assert piyo.tag.text() == strings.STATS_PIYO_PILLS["none"] and piyo.empty.text() == strings.STATS_PIYO_NONE_STATE
    page._show(page.language, page.reads, dict(EMPTY, piyo={**PIYO, "rounds": 0}))
    assert piyo.tag.text() == strings.STATS_PIYO_PILLS["none"], "no rounds kept yet is not yet"
    page._show(page.language, page.reads, dict(EMPTY, piyo_keeping=False))
    assert piyo.tag.text() == strings.STATS_PIYO_PILLS["off"] and piyo.empty.text() == strings.STATS_PIYO_OFF_TEXT
    assert piyo.empty.isVisibleTo(piyo) and piyo.main.isHidden()


def test_an_older_read_or_another_languages_is_never_drawn(main, monkeypatch):
    # why: a read that answers late (or for the language just left) must never overwrite the newest figures
    _answer(monkeypatch)
    page = _show(main)
    old = page.reads
    _reread(page)
    assert page.reads == old + 1
    late = dict(FIGURES, known=dict(FIGURES["known"], total=10), current=dict(FIGURES["current"], pct=10.0))
    page._show(page.language, old, late)
    assert page.board.a_count.text() == "1,234" and page.board.small_parts["media"][0].text() == "87 %"
    other = "zh" if page.language != "zh" else "ja"
    page._show(other, page.reads, late)
    assert page.board.a_count.text() == "1,234" and page.board.small_parts["media"][0].text() == "87 %"
    page._show(page.language, page.reads, dict(page.figures, current=dict(FIGURES["current"], pct=99.6)))
    assert page.board.small_parts["media"][0].text() == "99 %", "rounded down: 100 % only when it is"


def test_a_language_switch_blanks_the_old_figures_and_a_failed_read_says_so(main, monkeypatch):
    # why: never the old language's figures under the new one's read; a failure is said, never a blank page
    _answer(monkeypatch)
    page = _show(main)
    other = "zh" if page.language != "zh" else "ja"

    def busy(language, *a, **k):
        raise RuntimeError("busy")
    monkeypatch.setattr(stats, "read", busy)
    page.set_language(other)
    assert page.language == other and page.figures is None
    assert page.eyebrow.text() == strings.STATS_YOUR.format(language=strings.LANGUAGE_NAMES[other])
    assert page.since.text() == strings.STATS_READING
    assert page.board.a_count.text() == "" and page.board.small_parts["media"][0].text() == "–"
    assert all(t.figure == "" for k, t in page.board.tiles.items() if k != "achievements")
    assert wait_until(lambda: page.status.text() == strings.STATS_READ_FAILED.format(why="busy"))
    assert page.status.isVisibleTo(page)
    assert page.since.text() == "", "never 'Reading…' under the failure"


def test_a_language_switch_reads_the_new_languages_figures_both_ways(main, monkeypatch):
    # why: ja and zh each draw their own titles and words; a switch back reads again, never keeps the other's
    asked = []
    _answer(monkeypatch, asked=asked, of={"ja": FIGURES, "zh": FIGURES_ZH})
    page = _show(main)
    first = page.language
    other = "zh" if first != "zh" else "ja"
    for language in (other, first):
        before = len(BANKED)
        page.set_language(language)
        _settle(page, before)
        want = {"ja": FIGURES, "zh": FIGURES_ZH}[language]
        assert wait_until(lambda: BANKED and BANKED[-1] == language), "a new language's figures are banked"
        assert page.eyebrow.text() == strings.STATS_YOUR.format(language=strings.LANGUAGE_NAMES[language])
        assert page.board.a_count.text() == f"{want['known']['total']:,}"
        assert [r["title"] for r in page.sections["media"].rows] == [t["title"] for t in want["titles"]]
        assert page.board.small_parts["words"][1].text() == want["needed"][0][0]
    assert asked == [first, other, first]


def test_the_tab_reads_the_real_figures_on_a_worker_with_nothing_there(main):
    # why: the real read (no stubs) must run off the window's thread and land as the empty state, never an error
    page = _show(main)
    assert page.figures["store"] is False and page.figures["current"]["pct"] is None
    assert page.board.a_count.text() == "" and page.board.small_parts["media"][0].text() == "–"
    assert not page.status.isVisibleTo(page)


def test_shown_again_the_tab_reads_again(main, monkeypatch):
    # why: a Generate between two looks must show; REREAD_S keeps a quick tab flick from reading twice
    _answer(monkeypatch)
    monkeypatch.setattr(stats_page, "REREAD_S", 0.0)
    page = _show(main)
    before, banked = page.reads, len(BANKED)
    main.show_tab("current")
    main.show_tab("stats")
    assert page.reads == before + 1
    _settle(page, banked)


def test_a_whats_new_note_can_point_at_the_stats_tab():
    # why: the guide names places by the window's tabs; a missing Stats would leave a note pointing nowhere
    from app.services import guide
    assert guide.TABS == shell.TABS, "the guide's places are the window's tabs"


# --- Media ----------------------------------------------------------------------------------------------------------- #
def test_media_sorts_filters_and_shows_the_picked_titles_episodes(main, monkeypatch):
    # why: Titles answers "what do I watch next": its filters, its column orders and the picked title must agree
    _answer(monkeypatch)
    page = _show(main)
    page.open_section("media")
    media = page.sections["media"]
    head = media.table.header().sectionClicked.emit
    assert _table(media) == ["夜市の味", "旅の手帖"], "opens on Current, easiest first: what to watch next"
    _choose(media.statuses, "finished")
    assert media.sort == "recent" and _table(media) == ["星屑ステーション"], "Finished untouched: latest finished first"
    _choose(media.statuses, "ready")
    assert _table(media) == ["夜市の味"]
    _choose(media.statuses, "all")
    assert _table(media) == ["星屑ステーション", "夜市の味", "旅の手帖"], "easiest first: fewest new words an episode"
    assert media.summary.text() == strings.STATS_MEDIA_SUMMARY[1].format(n=3, h=2, pct=80)
    head(1)
    assert media.sort == "known" and _table(media) == ["星屑ステーション", "夜市の味", "旅の手帖"]
    head(2)
    assert media.sort == "lines" and _table(media) == ["夜市の味", "旅の手帖", "星屑ステーション"], "none still last"
    head(2)
    assert _table(media) == ["旅の手帖", "夜市の味", "星屑ステーション"], "again: the other way, none still last"
    head(4)
    assert media.sort == "hours" and _table(media) == ["星屑ステーション", "夜市の味", "旅の手帖"]
    head(0)
    assert media.sort == "hours", "Title has no order of its own"
    _choose(media.statuses, "finished")
    assert media.sort == "hours", "a pressed order is kept through a filter"
    _choose(media.statuses, "all")
    head(3)
    assert media.sort == "easiest" and _table(media) == ["星屑ステーション", "夜市の味", "旅の手帖"]
    assert set(media.kinds.buttons) == {"shows", "films", "youtube"}, "only the kinds there are; none lit is every kind"
    media.kinds.buttons["youtube"].click()
    assert _table(media) == ["旅の手帖"]
    media.kinds.buttons["youtube"].click()
    assert len(_table(media)) == 3, "pressed again: every kind"
    media.pick("w1")
    assert media.d_title.text() == "夜市の味" and media.d_bars.values == [5, 0, 6]
    assert media.d_note.text() == strings.STATS_NOTE_READY_ONE.format(unit="episode")
    assert _texts(media.d_figs.cells) == ["88 %", "3", strings.STATS_DETAIL_HOURS_VALUE.format(h=0.4)]
    assert media.d_then.text() == strings.STATS_THEN_NOW["added"].format(then=71, now=88, month="Aug 2026")
    media.pick("w2")
    assert media.d_note.text() == strings.STATS_NOTE_FINISHED and media.d_then.isHidden()
    _choose(media.statuses, "finished")
    media.kinds.buttons["youtube"].click()
    assert _table(media) == [] and media.empty.text() == strings.STATS_NOTHING_MATCHES
    assert media.empty.isVisibleTo(media) and media.detail.isHidden()
    found, _walked = problems(page)
    assert found == []


def test_media_draws_chinese_titles_after_a_switch_to_zh(main, monkeypatch):
    # why: language matters to the rows: zh's own titles and its own detail, nothing of ja's left in the table
    _answer(monkeypatch, of={"ja": FIGURES, "zh": FIGURES_ZH})
    page = _show(main)
    if page.language != "zh":
        before = len(BANKED)
        page.set_language("zh")
        _settle(page, before)
    page.open_section("media")
    media = page.sections["media"]
    assert _table(media) == ["隐秘的角落"]
    _choose(media.statuses, "all")
    assert _table(media) == ["流浪地球", "隐秘的角落"]
    media.pick("z1")
    assert media.d_title.text() == "隐秘的角落" and media.d_then.isHidden()


def test_each_read_takes_the_windows_live_numbers_for_its_language_only(main, monkeypatch):
    # why: Media's "N new" comes from the window's live numbers; another language's would be the wrong titles' counts
    asked = []
    monkeypatch.setattr(stats, "read", lambda language, *a, **k: asked.append(a) or FIGURES)
    monkeypatch.setattr(stats, "read_needed", lambda language, *a, **k: FIGURES["needed"])

    class Numbers:
        language = main.language

        def __call__(self):
            return 7, {1: (9, 10, 0, (4, 3, 1))}
    monkeypatch.setattr(main.services, "writer", type("W", (), {"numbers": Numbers()})(), raising=False)
    page = _show(main)
    assert asked[-1][-1] == {1: (9, 10, 0, (4, 3, 1))}
    Numbers.language = "zh" if main.language != "zh" else "ja"
    page.read()
    assert page.waits and len(asked) == 1, "another language's numbers are never read as this one's: its own are to come"


# --- Hours and Words & cards ------------------------------------------------------------------------------------- #
READING = {"key": "w4", "title": "こころ", "status": "current", "kind": "reading", "episodes": 4, "pct": 71.0,
           "lines": None, "eps": [12, 9, 8, 10], "new": 9.75, "ready": 0, "hours": 3.0, "finished_hours": 0.0,
           "cards": 0, "done": None, "seen": "2026-12", "cover": None}


def test_hours_draws_its_readout_months_kinds_and_in_finished_by_title(main, monkeypatch):
    # why: In Finished and its titles count one thing; Reading's hours come from a setting, so its row opens it
    opened = []
    monkeypatch.setattr(main, "open_setting", lambda target: opened.append(target))
    _answer(monkeypatch, dict(FIGURES, titles=TITLES + [READING]))
    page = _show(main)
    page.board.tiles["hours"].click()
    assert page.open_key == "hours"
    hours = page.sections["hours"]
    # In Current: 夜市の味's 0.4 h less its 0.2 h already In Finished, and こころ's 3.0 (round 6: never counted twice)
    assert _texts(hours.readout.cells) == ["≈ 12.5 h", "≈ 3.2 h", "≈ 2.0 h", "≈ 4.2 h"]
    done = [t for t in TITLES + [READING] if t["status"] == "finished"]
    partly = [t for t in TITLES + [READING] if t["status"] != "finished" and t["finished_hours"] > 0]
    assert hours.readout.cells[2][2].text() == strings.STATS_IN_FINISHED + " · " + \
        stats_parts.plural(strings.STATS_N_TITLES, len(done)).format(n=len(done)), \
        "FRICTION-WINDOW L6: titles finished, the strip's one count"
    assert partly and all(t["title"] in hours.readout.cells[2][0].toolTip() for t in partly), \
        "a show half in Finished is named in the cell's tip"
    assert hours.months.bars.months[-1] == ["2026-12", 2.5] and len(hours.months.bars.months) == 12
    assert [name.text() for name, _b, _f in hours.kinds.lines] == ["Reading", "Films", "Shows"], "a 0 left out"
    figures = [f.text() for _n, _b, f in hours.kinds.lines]
    assert figures[0] == "≈ 3.0 h"
    marks = [getattr(f, "icon", None) for _n, _b, f in hours.kinds.lines]
    assert marks == ["book", None, None], "only Reading's hours are a guess (a drawn book, never 📖: tofu)"
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    mark = hours.kinds.lines[0][2]
    assert wait_until(lambda: mark.width() > 0)                   # laid out: a click lands inside it
    QTest.mouseClick(mark, Qt.MouseButton.LeftButton)
    QTest.keyClick(mark, Qt.Key.Key_Return)
    assert opened == ["chars_per_minute"] * 2, "its mark opens Reading speed, by the pointer and the keyboard"
    assert not hours.more_row.isHidden()
    hours.toggle_fold()
    fin = [(name.text(), f.text()) for name, _b, f in hours.fin.lines]
    assert fin == [("星屑ステーション", "≈ 1.8 h"), ("夜市の味", "≈ 0.2 h")], "Finished's hours by title, the most first"
    shown = sum(t["finished_hours"] for t in TITLES if t["title"] in dict(fin))
    assert hours.readout.cells[2][1].text() == strings.STATS_HOURS_VALUE.format(h=shown), "the fold adds up to it"
    found, _walked = problems(page)
    assert found == []


def test_words_and_cards_draw_the_facts_readout_needed_words_and_sources(main, monkeypatch):
    # why: How it adds up is division over the read's figures; the words you needed arrive with W4's own read
    _answer(monkeypatch)
    page = _show(main)
    page.board.tiles["words"].click()
    words = page.sections["words"]
    assert page.open_key == "words" and words.count.text() == "57"
    assert _texts(words.facts.cells) == ["≈ 345", "35 %"]
    assert _texts(words.readout.cells) == ["≈ 4.6", "≈ 11", "42 %"]
    shown = [(w.text(), u.text()) for cell, w, u in words.needed_cells if not cell.isHidden()]
    assert shown == [("気持ち", strings.STATS_NEEDED_TIMES[1].format(n="42")),
                     ("大丈夫", strings.STATS_NEEDED_TIMES[1].format(n="30"))]
    assert words.needed.isVisibleTo(words)
    words.toggle_fold()
    assert [name.text() for name, _b, _f in words.sources.lines] == ["星屑ステーション", "夜市の味", "旅の手帖"]
    found, _walked = problems(page)
    assert found == []


# --- Piyo -------------------------------------------------------------------------------------------------------- #
FULL = dict(PIYO, kinds=["chat", "cloze"], days={"2026-12-17": 6, "2026-12-15": 2},
            levels={"recognition": 3, "reading": 4, "conversation": 2, "output": 1, "writing": 0},
            accuracy={"cloze": [{"week": "2026-W48", "right": 5, "of": 10}, {"week": "2026-W51", "right": 9, "of": 10}],
                      "quiz": [{"week": "2026-W51", "right": 1, "of": 10}]},
            patterns=[{"category": "particles", "mistakes": 4, "example": {}},
                      {"category": "word_choice", "mistakes": 1, "example": {}}])


def _piyo(main, monkeypatch, **changes):
    _answer(monkeypatch, dict(FIGURES, **changes))
    page = _show(main)
    page.go_to("piyo")
    return page, page.sections["piyo"]


def _visible_skills(piyo):
    return [k for k, (name, _s, _f) in piyo.skill_rows.items() if not name.isHidden()]


def test_piyo_in_full_draws_the_streak_calendar_skills_weeks_and_mistakes(main, monkeypatch):
    # why: full practice shows every part; a skill's line must name its own week, not another skill's
    page, piyo = _piyo(main, monkeypatch, piyo=FULL)
    assert page.open_key == "piyo"
    assert piyo.tag.text() == strings.STATS_PIYO_PILLS["full"] and piyo.main.isVisibleTo(piyo)
    assert not piyo.empty.isVisibleTo(piyo)
    assert _texts(piyo.readout.cells) == ["5 days", "17 of 20", "140"]
    cells = piyo.calendar.cells
    assert len(cells) == 35 and cells[31] == ["2026-12-17", 6, False] and cells[34][2] is True
    assert _visible_skills(piyo) == ["recognition", "reading", "conversation", "output", "writing"]
    name, stones, fig = piyo.skill_rows["reading"]
    assert stones.level == 4 and fig.text() == "4 of 5"
    assert name.toolTip() == "Reading: level 4 of 5 · no answers this week yet"
    assert piyo.skill_rows["recognition"][0].toolTip() == \
        "Recognition: level 3 of 5 · 50 % right this week, 50 % four weeks ago"
    piyo.toggle_fold()
    texts = [w.text() for w in piyo.week_cells]
    assert texts[:5] == list(strings.STATS_WEEK_COLUMNS) and "Fill the gap" in texts and "90 %" in texts
    assert [name.text() for name, _b, _f in piyo.trips.lines] == ["Particles", "Word choice"]
    assert piyo.kept.text() == "12"
    found, _walked = problems(page)
    assert found == []


@pytest.mark.parametrize("changes,mode", [
    ({"piyo": dict(PIYO, kinds=["cloze", "quiz"], levels={"recognition": 3})}, "light"),
    ({"piyo": dict(PIYO, rounds=0, kinds=[])}, "none"),
    ({"piyo": None, "piyo_keeping": False}, "off"),
])
def test_piyo_light_none_and_not_kept_each_say_so(main, monkeypatch, changes, mode):
    # why: light exercises show only the skill they level; no rounds and rounds not kept each say their own words
    page, piyo = _piyo(main, monkeypatch, **changes)
    assert piyo.tag.text() == strings.STATS_PIYO_PILLS[mode]
    assert piyo.main.isVisibleTo(piyo) == (mode == "light") and piyo.empty.isVisibleTo(piyo) == (mode != "light")
    fig, _cells, state = page.board.small_parts["piyo"]
    if mode == "light":
        assert _visible_skills(piyo) == ["recognition"] and "3" in piyo.skill_rows["recognition"][2].text()
        assert fig.text() == "5"
    else:
        assert (fig.text(), state.text()) == ("–", strings.STATS_TILE_NO_PIYO)
        assert piyo.empty.text() == (strings.STATS_PIYO_OFF_TEXT if mode == "off" else strings.STATS_PIYO_NONE_STATE)


def test_the_skills_take_a_skill_piyo_adds_but_never_reviews(main, monkeypatch):
    """Piyo × Fluent (#991) adds listening and a review level: listening becomes a row of its own, reviews never."""
    # why: a skill Piyo adds must show without a release; a review level is not a skill and would mislead
    levels = dict(FULL["levels"], listening=2, review=4)
    page, piyo = _piyo(main, monkeypatch, piyo=dict(FULL, levels=levels))
    assert _visible_skills(piyo) == ["recognition", "reading", "conversation", "output", "writing", "listening"]
    assert "review" not in piyo.skill_rows
    name, _stones, fig = piyo.skill_rows["listening"]
    assert name.text() == "Listening" and fig.text() == "2 of 5"
    assert name.toolTip().startswith("Listening: level 2 of 5")
    found, _walked = problems(page)
    assert found == []


# --- Achievements ------------------------------------------------------------------------------------------------ #
def test_achievements_draw_the_forecast_road_record_and_the_goal_line(main, monkeypatch):
    # why: the milestone is a record, not a game: the road's next stones, the dated ledger and a title within reach
    from app.qt import stats_road
    from app.qt.stats_ach import count_words
    figures = dict(FIGURES, piyo=FULL, sweep={"count": 1, "first": "2026-11", "title": "夜市の味"},
                   piyo_history={"rounds": ["2026-12-01"], "answers": [["2026-12-01", True]] * 30},
                   reach=[["雨音の町", "2027-05", "w9", None]])
    _answer(monkeypatch, figures)
    page = _show(main)
    page.board.tiles["achievements"].click()
    assert page.open_key == "achievements"
    a = page.sections["achievements"]
    # 6A (STATS-BUILD, Sonic 2026-12-19): the opened milestone is a channel a milestone ahead; the board keeps the road
    assert isinstance(a.road, stats_road.Channels) and isinstance(page.board.road, stats_road.NextRoad)
    assert a.togo.text().startswith("1,266 words to go. At your pace, about ")
    names = {r[0]: r for r in a.road.rows}
    assert len(a.road.rows) == 3 and a.road.rows[-1][8] == "goal", "the milestone, the nearest other, a title last"
    assert strings.ACH_ROAD_STEPS["words"].format(n="2,500") in names
    goal = names["雨音の町"]
    assert goal[4].endswith(strings.ACH_REACH_TIP.format(pct=stats.REACH_PCT))
    assert goal[3] == strings.ACH_CHANNEL_WHEN.format(when="May 2027") and goal[2] == strings.ACH_CHANNEL_REACH
    assert [r[5] for r in a.road.rows[:2]] == sorted((r[5] for r in a.road.rows[:2]), reverse=True), "nearest first"
    assert strings.ACH_NAMES["sweep"] == "Every word known"
    names = [line.accessibleName() for line in a.record.lines]
    assert any(x.startswith("Nov: ") and "Every word known · 夜市の味" in x for x in names), names
    assert a.done_head.text() == strings.ACH_DONE_HEAD.format(n=count_words(a.all))
    assert a.road_count.text().startswith(count_words(a.all, road=True))
    from app.qt.stats_board import fresh
    new = strings.ACH_NEW if fresh(page.figures, a.all) is not None else strings.ACH_LATEST    # round 5: ✦ new this month
    assert page.board.road.latest.full.startswith(new.format(name=""))
    assert len(a.road.cells) == 3 and not hasattr(a, "next_head"), "6A is the bottom's next three: no second list"
    assert not {r[8] for r in a.road.rows} & {x["key"] for x in a._further()}, "the fold never repeats a channel"
    found, _walked = problems(page)
    assert found == []


# --- Redraws ----------------------------------------------------------------------------------------------------- #
def test_a_second_read_leaves_no_old_row_in_the_slabs_layouts(main, monkeypatch):
    # why: rows made again on each read must replace the old ones, never pile up under them
    page, piyo = _piyo(main, monkeypatch, piyo=FULL)
    hours = page.sections["hours"]
    hours.toggle_fold()
    piyo.toggle_fold()

    def counts():
        return (hours.kinds.grid.count(), hours.fin.grid.count(), piyo.weeks.count(), piyo.trips.grid.count(),
                piyo.skill_grid.count())
    before, draws = counts(), page.draws
    for i in range(1, 4):
        titles = [dict(t, hours=t["hours"] * (1 + i), finished_hours=t["finished_hours"] * (1 + i))
                  for t in TITLES]                       # (the same kinds and titles: their hours alone move)
        patterns = [dict(p, mistakes=p["mistakes"] + i) for p in FULL["patterns"]]
        page._show(page.language, page.reads, dict(page.figures, titles=titles, piyo=dict(FULL, patterns=patterns)))
    assert page.draws == draws + 3, "each read changed: each drawn"
    assert counts() == before


def test_an_equal_read_draws_nothing_and_a_change_redraws_only_its_sections(main, monkeypatch):
    # why: a read that changed nothing must not repaint the page under the learner (the bank's promise)
    _answer(monkeypatch)
    page = _show(main)
    draws, drawn = page.draws, dict(page.drawn)
    _reread(page)
    assert page.draws == draws and page.drawn == drawn
    assert page.changed(dict(page.figures, piyo_keeping=False)) == ["piyo"]
    assert page.changed(dict(page.figures, needed=[])) == ["words"]


# --- The board, its rail, the section under it ----------------------------------------------------------------------- #
def test_a_tile_opens_its_section_under_the_rail_and_esc_back_and_close_give_the_board_back(main, monkeypatch):
    """Why: the board's detail is an overlay of the window's router — Esc, Back, ‹ and ✕ must return to the six tiles
    and never close the main window (the Qt guide's Esc rule); the rail lights the open section, one at a time."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    _answer(monkeypatch)
    page = _show(main)
    assert page.board.isVisible() and not page.rail.isVisible()
    assert list(page.board.tiles) == list(stats_page.SECTIONS) == ["overview", "achievements", "jlpt", "media",
                                                                   "words", "hours", "piyo"], "how far, then the milestone"
    page.board.tiles["hours"].click()
    assert page.open_key == "hours" and page.rail.isVisible() and not page.board.isVisible()
    assert page.sections["hours"].isVisible() and not page.sections["media"].isVisible()
    assert [k for k, b in page.rail.entries.items() if b.isChecked()] == ["hours"], "one lit at a time"
    page.rail.entries["piyo"].click()                             # section to section: one press, never back first
    assert page.open_key == "piyo" and page.sections["piyo"].isVisible() and not page.sections["hours"].isVisible()
    assert [k for k, b in page.rail.entries.items() if b.isChecked()] == ["piyo"]
    QTest.keyClick(page.rail.entries["piyo"], Qt.Key.Key_Escape)
    assert page.open_key is None and page.board.isVisible() and main.isVisible(), "Esc: the board, the window stays"
    page.board.tiles["words"].click()
    QTest.mouseClick(page.rail, Qt.MouseButton.BackButton)
    assert page.open_key is None and page.board.isVisible() and main.isVisible(), "Back: the same"
    for way in (page.rail.back, page.rail.close_button):
        page.board.tiles["media"].click()
        way.click()
        assert page.open_key is None and page.board.isVisible()
    assert problems(page)[0] == [], "every tile and rail button tipped and connected"


# --- A section made when it is first opened (SOONER-WINDOW) ---------------------------------------------------------- #
# What a wrong answer would cost: a tile or a rail entry whose figure isn't its section's; a section that opens empty, or
# with the figures of a moment ago; a cover pressed that opens Titles at another one; a ✓ taken back by an older read.
LEVELS = [["N5", 684, 612, 40, 12, 20, 0], ["N4", 640, 402, 120, 60, 58, 0], ["N3", 1740, 498, 700, 300, 242, 0]]


@pytest.mark.parametrize("figures, language", [(FIGURES, "ja"), (FIGURES_ZH, "zh"), (EMPTY, "ja"), (EMPTY, "zh")])
def test_the_board_opens_with_no_section_made_and_says_what_each_section_will(main, monkeypatch, figures, language):
    _answer(monkeypatch, figures)
    monkeypatch.setattr(stats, "jlpt_levels", lambda lang, *a, **k: LEVELS if lang == "ja" and figures is FIGURES else [])
    main.show_tab("stats")
    page = main.stats_page
    page.set_language(language)
    _settle(page)
    assert dict(page.sections) == {}, "the board alone"
    keys = [key for key in stats_page.SECTIONS if key != "jlpt" or language == "ja"]
    before = {key: page.answer_of(key) for key in keys}
    assert dict(page.sections) == {}, "asking for a figure makes no section"
    assert bool(before["overview"]) == (figures is not EMPTY)
    for n, key in enumerate(keys, 1):
        page.open_section(key)
        assert len(page.sections) == n and page.sections[key].isVisible()
        assert page.answer_of(key) == before[key], key
        assert [k for k, slab in page.sections.items() if slab.isVisible()] == [key]
    page.close_section()
    assert not any(slab.isVisible() for slab in page.sections.values()) and page.board.isVisible()
    made = dict(page.sections)
    page.open_section(keys[0])
    assert dict(page.sections) == made, "made once"


def test_a_section_opened_after_a_change_shows_the_newest_figures(main, monkeypatch):
    _answer(monkeypatch)
    page = _show(main)
    page._show(page.language, page.reads, dict(page.figures, titles=page.figures["titles"][:1]))
    page.open_section("media")
    assert len(page.sections["media"].rows) == 1
    page.set_language("zh")                                       # (its read is still on its way)
    page.open_section("words")
    assert page.answer_of("words") == "" and page.answer_of("media") == "", "never the language just left"
    _settle(page)
    assert page.sections["words"].figures == page.figures


@pytest.mark.parametrize("n", [0, 2])                             # (two of Current: the board shows no other)
def test_a_title_pressed_on_the_board_opens_titles_at_it_when_titles_was_never_opened(main, monkeypatch, n):
    _answer(monkeypatch)
    page = _show(main)
    title = page.figures["titles"][n]
    page.board.c_covers.opened.emit(title["key"])
    media = page.sections["media"]
    assert page.open_key == "media" and media.isVisible()
    from PyQt6.QtCore import Qt
    assert media.table.currentItem().data(0, Qt.ItemDataRole.UserRole) == title["key"]


def test_a_mark_in_a_section_made_while_a_read_was_out_stands_over_that_read(main, monkeypatch):
    # why: the read began before JLPT was ever opened; the ✓ made since is in the page's figures, not in the read's
    _answer(monkeypatch)
    monkeypatch.setattr(stats, "jlpt_levels", lambda *a, **k: LEVELS)
    page = _show(main)
    writes = page._jlpt_writes()                                  # as `_read_needed` takes it, the section not made
    assert writes == 0 and "jlpt" not in page.sections
    page.open_section("jlpt")
    moved = [[*LEVELS[0][:2], LEVELS[0][2] + 1, *LEVELS[0][3:]], *LEVELS[1:]]
    page.sections["jlpt"].writes += 1                             # (a ✓ there, as `_mark` counts and tells it)
    page.levels_marked(moved)
    page._needed_back(page.language, page.reads, [], LEVELS, writes=writes)
    assert page.figures["jlpt"] == moved


@pytest.mark.parametrize("size", ["S", "L"])
def test_a_section_first_opened_after_the_text_size_changed_is_as_one_made_at_that_size(main, monkeypatch, size):
    _answer(monkeypatch)
    page = _show(main)
    try:
        main.set_look(size)
        assert dict(page.sections) == {}
        fresh = StatsPage(None, page.language)
        fresh.figures = page.figures
        for key in ("overview", "achievements", "media", "hours", "words", "piyo"):
            page.open_section(key)
            page.sections[key].ensurePolished()
            assert page.sections[key].layout().contentsMargins() == fresh.sections[key].layout().contentsMargins(), key
            assert page.sections[key].body.spacing() == fresh.sections[key].body.spacing(), key
        main.set_look("M")                                        # ... and it follows the next change as every one does
        assert page.sections["media"].body.spacing() == StatsPage(None, page.language).sections["media"].body.spacing()
    finally:
        main.set_look("M")


def test_the_bird_never_outlives_its_page(tmp_path):
    """Why: a page can now be freed for good, and the bird's timer called into it once it was gone: the program ended
    (0xC0000005). A process of its own: a red here would end the whole run."""
    code = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
from PyQt6.QtWidgets import QApplication, QWidget
app = QApplication([])
from app.qt import stats_road, style
style.apply(app, "night", "M", "ja")
def run(seconds):
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        app.processEvents()
for _ in range(30):
    top = QWidget()
    top.kept = [top, stats_road.bird(40, top)]
    top.show()
    app.processEvents()
    top.kept[1].rest.start(150)
    run(.02)
run(.5)
print("alive", flush=True)
os._exit(0)
"""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out = subprocess.run([sys.executable, "-c", code, root], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
    assert "alive" in out.stdout, (out.returncode, out.stderr[-800:])
