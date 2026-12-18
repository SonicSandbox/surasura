"""The Stats tab (the user's mock, 2026-12-17; `app/qt/stats_page.py`): a fifth main tab in place of #990's window, read
only. Step 1: its side menu (Overview only, until the other sections are built) and Overview.

What a wrong answer would cost a learner: a figure from another language, or from an older read that answered late; a
tab that blocks the window while it reads; a card that points at a section that isn't there; a Piyo card that says
"not yet" to someone whose rounds simply aren't kept; a page that writes. The rules are `app.services.stats`'
(tests/test_services_stats.py); here, what the tab draws of them.
"""
import pytest

pytest.importorskip("PyQt6")

from app.qt import settings_catalog, shell, strings, windows
from app.qt import stats_page
from app.qt.stats_page import StatsPage
from app.services import stats
from tests.qt.conftest import wait_until
from tests.qt.test_wiring import problems

PIYO = {"rounds": 12, "answers": 140, "lately": {"right": 17, "of": 20}, "days_in_a_row": 5, "last_practised": None,
        "patterns": [], "accuracy": {}, "levels": {}}
FIGURES = {
    "known": {"total": 1234, "undated": 200, "months": [["2026-10", 1100], ["2026-11", 1180], ["2026-12", 1234]]},
    "made": {"total": 57, "undated": 0, "months": [["2026-10", 30], ["2026-11", 0], ["2026-12", 27]]},
    "hours": {"total": 12.5, "undated": 0.0, "months": [["2026-11", 10.0], ["2026-12", 2.5]]},
    "coverage": [["w2", "夜市の味", 92.5, 1850, 2000]],
    "store": True,
    "current": {"pct": 87.4, "titles": 3, "known": 874, "counted": 1000},
    "hours_finished": 8.0,
    "milestones": [["2026-10", 1000]],
    "month": "2026-12",
    "piyo": PIYO,
    "piyo_keeping": True,
    "titles": [
        {"key": "w1", "title": "夜市の味", "status": "current", "kind": "shows", "episodes": 3, "pct": 88.3,
         "lines": 60.0, "eps": [5, 0, 6], "new": 11 / 3, "ready": 1, "hours": 0.4, "cards": 3, "done": None},
        {"key": "w2", "title": "星屑ステーション", "status": "finished", "kind": "films", "episodes": 1, "pct": 99.0,
         "lines": None, "eps": [1], "new": 1.0, "ready": 0, "hours": 1.8, "cards": 5, "done": "2026-12"},
        {"key": "w3", "title": "旅の手帖", "status": "current", "kind": "youtube", "episodes": 2, "pct": 55.0,
         "lines": 10.0, "eps": [40, 30], "new": 35.0, "ready": 0, "hours": 0.0, "cards": 1, "done": None},
    ],
}


@pytest.fixture
def main(qapp):
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    yield win
    win.close()
    services.shutdown(0.5)


def _show(main):
    main.show_tab("stats")
    page = main.stats_page
    assert isinstance(page, StatsPage)
    assert wait_until(lambda: page.figures is not None)
    return page


def _cards(page):
    return [(c.label.text(), c.value.text(), c.sub.text()) for c in page.cards]


def test_stats_is_a_main_tab_after_finished_and_the_old_window_and_its_door_are_gone():
    assert shell.TABS == ("current", "finished", "stats", "needs", "settings")
    assert strings.TABS["stats"][0] == "Stats"
    assert all(op.name != "stats" for op in windows.OPENERS), "the tool window is replaced by the tab"
    assert all(row.id != "stats" for row in settings_catalog.ROWS), "so is its door in Settings"


def test_the_tab_is_built_the_first_time_it_shows_and_draws_overview(main, monkeypatch):
    asked = []
    monkeypatch.setattr(stats, "read", lambda language, *a: asked.append(language) or FIGURES)
    assert main.stats_page is None, "never built on the first frame's path"
    page = _show(main)
    assert asked == [main.language]
    assert page.eyebrow.text() == strings.STATS_SINCE.format(language=strings.LANGUAGE_NAMES[main.language],
                                                             since="Oct 2026")
    assert page.hero.text() == strings.STATS_HERO.format(pct=87)
    assert page.hero_sub.text() == strings.STATS_HERO_SUB.format(n=3)
    assert _cards(page) == [
        (strings.STATS_KNOWN, "1,234", strings.STATS_GAIN.format(n="54")),
        (strings.STATS_HOURS, "≈ 12.5 h", strings.STATS_HOURS_FINISHED.format(h=8.0)),
        (strings.STATS_MADE, "57", strings.STATS_MONTH_MADE.format(n="27")),
        (strings.STATS_PIYO_STREAK, strings.STATS_DAYS.format(n=5), strings.STATS_PIYO_LATELY.format(right=17, of=20)),
    ]
    # the side menu: only the sections built so far, Overview lit
    assert [b.text().replace("&&", "&") for b in page.nav.values() if not b.isHidden()] == \
        [strings.STATS_SECTIONS[k] for k in stats_page.SECTIONS]
    assert page.nav["overview"].isChecked()
    assert page.chart.months == FIGURES["known"]["months"] and page.chart.marks == FIGURES["milestones"]
    assert page.chart_span.text() == strings.STATS_SPAN.format(first="Oct 2026", last="Dec 2026")
    found, _walked = problems(page)
    assert found == []
    main.show_tab("current")
    main.show_tab("stats")
    assert main.stats_page is page, "built once"


def test_a_month_on_the_chart_names_its_words_and_its_gain(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    chart = _show(main).chart
    chart.resize(300, 220)
    assert chart.index_at(0) == 0 and chart.index_at(299) == 2 and chart.index_at(150) == 1
    assert chart.tip(0) == strings.STATS_CHART_TIP.format(month="Oct 2026", n="1,100")
    assert chart.tip(2) == strings.STATS_CHART_TIP_GAIN.format(month="Dec 2026", n="1,234", gain="54")
    assert "Dec 2026" in chart.accessibleDescription()
    # two milestones reached in one month: one dot, named for the higher (never two labels on one spot)
    chart.set_data(FIGURES["known"]["months"], [["2026-10", 1000], ["2026-10", 2500], ["2026-12", 5000]])
    assert chart.dots() == [["2026-10", 2500], ["2026-12", 5000]]


def test_with_nothing_read_yet_each_part_says_so_and_piyo_tells_not_used_from_not_kept(main, monkeypatch):
    empty = {"known": stats.empty(), "made": stats.empty(), "hours": stats.empty(), "coverage": [], "store": False,
             "current": {"pct": None, "titles": 0, "known": 0, "counted": 0}, "hours_finished": 0.0,
             "milestones": [], "month": "2026-12", "piyo": None, "piyo_keeping": True}
    monkeypatch.setattr(stats, "read", lambda language, *a: empty)
    page = _show(main)
    assert page.eyebrow.text() == strings.STATS_YOUR.format(language=strings.LANGUAGE_NAMES[main.language])
    assert page.hero.text() == strings.STATS_HERO_NONE and not page.hero_sub.isVisibleTo(page)
    assert [v for _l, v, _s in _cards(page)] == [strings.STATS_NONE_YET] * 3 + [strings.STATS_PIYO_NOT_YET]
    assert _cards(page)[3][0] == strings.STATS_PIYO
    assert not page.chart.isVisibleTo(page) and page.chart_empty.isVisibleTo(page)
    page._show(page.language, page.reads, dict(empty, piyo={**PIYO, "rounds": 0}))
    assert _cards(page)[3][1] == strings.STATS_PIYO_NOT_YET, "no rounds kept yet is not yet"
    page._show(page.language, page.reads, dict(empty, piyo_keeping=False))
    assert _cards(page)[3][1:] == (strings.STATS_PIYO_OFF, strings.STATS_PIYO_OFF_SUB)


def test_an_older_read_or_another_languages_is_never_drawn(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    page = _show(main)
    old = page.reads
    page.read()
    assert wait_until(lambda: page.reads == old + 1 and page.figures is not None)
    page._show(page.language, old, dict(FIGURES, current=dict(FIGURES["current"], pct=10.0)))
    assert page.hero.text() == strings.STATS_HERO.format(pct=87)
    other = "zh" if page.language != "zh" else "ja"
    page._show(other, page.reads, dict(FIGURES, current=dict(FIGURES["current"], pct=10.0)))
    assert page.hero.text() == strings.STATS_HERO.format(pct=87)
    page._show(page.language, page.reads, dict(FIGURES, current=dict(FIGURES["current"], pct=99.6)))
    assert page.hero.text() == strings.STATS_HERO.format(pct=99), "rounded down: 100 % only when it is"


def test_a_language_switch_blanks_the_old_figures_and_reads_the_new_ones(main, monkeypatch):
    asked = []
    monkeypatch.setattr(stats, "read", lambda language, *a: asked.append(language) or FIGURES)
    page = _show(main)
    other = "zh" if page.language != "zh" else "ja"

    def slow(language, *a):
        raise RuntimeError("busy")
    monkeypatch.setattr(stats, "read", slow)
    page.set_language(other)
    assert page.language == other and page.figures is None
    assert page.hero.text() == strings.STATS_READING, "never the other language's figures under its read"
    assert wait_until(lambda: page.status.text() == strings.STATS_READ_FAILED.format(why="busy"))
    assert not page.hero.isVisibleTo(page), "never 'Reading…' under the failure"


def test_the_tab_reads_the_real_figures_on_a_worker_with_nothing_there(main):
    page = _show(main)
    assert page.figures["store"] is False and page.figures["current"]["pct"] is None
    assert _cards(page)[0][1] == strings.STATS_NONE_YET


def test_shown_again_the_tab_reads_again(main, monkeypatch):
    from app.qt import stats_page
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    monkeypatch.setattr(stats_page, "REREAD_S", 0.0)
    page = _show(main)
    before = page.reads
    main.show_tab("current")
    main.show_tab("stats")
    assert page.reads == before + 1


def test_a_whats_new_note_can_point_at_the_stats_tab():
    from app.services import guide
    assert guide.TABS == shell.TABS, "the guide's places are the window's tabs"


# --- Media ----------------------------------------------------------------------------------------------------------- #
def _table(page):
    t = page.sections["media"].table
    return [t.topLevelItem(i).text(0).split("\n")[0] for i in range(t.topLevelItemCount())]


def test_overview_names_the_three_easiest_titles_in_current_and_opens_media(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    page = _show(main)
    shown = [(t.text(), b.text()) for row, t, _s, b in page.easy_rows if not row.isHidden()]
    assert shown == [("夜市の味", strings.STATS_EASY_READY.format(n=1)),
                     ("旅の手帖", strings.STATS_EASY_NEW.format(n="35"))], "Current's only, easiest first"
    page.all_media.click()
    assert page.section == "media" and page.nav["media"].isChecked()
    assert page.sections["media"].isVisibleTo(page) and not page.overview.isVisibleTo(page)


def test_media_sorts_filters_and_shows_the_picked_titles_episodes(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    page = _show(main)
    page.nav["media"].click()
    media = page.sections["media"]
    assert _table(page) == ["夜市の味", "旅の手帖"], "opens on Current: what to watch next"
    media.statuses.buttons["all"].click()
    assert _table(page) == ["星屑ステーション", "夜市の味", "旅の手帖"], "easiest first: fewest new words an episode"
    assert media.summary.text() == strings.STATS_MEDIA_SUMMARY[1].format(n=3, h=2, pct=80)
    media.sorts.buttons["known"].click()
    assert _table(page) == ["星屑ステーション", "夜市の味", "旅の手帖"]
    media.sorts.buttons["hours"].click()
    assert _table(page) == ["星屑ステーション", "夜市の味", "旅の手帖"]
    media.sorts.buttons["cards"].click()
    assert _table(page) == ["星屑ステーション", "夜市の味", "旅の手帖"]
    media.sorts.buttons["recent"].click()
    assert _table(page)[0] == "星屑ステーション" and media.help.text() == strings.STATS_SORT_HELP["recent"]
    media.statuses.buttons["current"].click()
    assert _table(page) == ["夜市の味", "旅の手帖"]
    media.statuses.buttons["ready"].click()
    assert _table(page) == ["夜市の味"]
    media.statuses.buttons["all"].click()
    assert set(media.kinds.buttons) == {"all", "shows", "films", "youtube"}
    media.kinds.buttons["youtube"].click()
    assert _table(page) == ["旅の手帖"]
    media.kinds.buttons["all"].click()
    media.sorts.buttons["easiest"].click()
    media.pick("w1")
    assert media.d_title.text() == "夜市の味" and media.d_bars.values == [5, 0, 6]
    assert media.d_note.text() == strings.STATS_NOTE_READY_ONE.format(unit="episode")
    assert media.d_figs[0].text() == strings.STATS_PCT.format(pct=88) and media.d_figs[1].text() == "3"
    media.pick("w2")
    assert media.d_note.text() == strings.STATS_NOTE_FINISHED
    media.statuses.buttons["finished"].click()
    media.kinds.buttons["youtube"].click()
    assert _table(page) == [] and media.empty.text() == strings.STATS_NOTHING_MATCHES
    assert not media.detail.isVisibleTo(page)
    found, _walked = problems(page)
    assert found == []


def test_each_read_takes_the_windows_live_numbers_for_its_language_only(main, monkeypatch):
    asked = []
    monkeypatch.setattr(stats, "read", lambda language, *a: asked.append(a) or FIGURES)

    class Numbers:
        language = main.language

        def __call__(self):
            return 7, {1: (9, 10, 0, (4, 3, 1))}
    monkeypatch.setattr(main.services, "writer", type("W", (), {"numbers": Numbers()})(), raising=False)
    page = _show(main)
    assert asked[-1][-1] == {1: (9, 10, 0, (4, 3, 1))}
    Numbers.language = "zh" if main.language != "zh" else "ja"
    page.read()
    assert wait_until(lambda: len(asked) == 2)
    assert asked[-1][-1] is None, "another language's numbers are never read as this one's"


# --- Hours and Words & cards ------------------------------------------------------------------------------------- #
def test_hours_and_words_draw_their_cards_months_and_titles(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    page = _show(main)
    page.cards[1].link.click()
    assert page.section == "hours"
    hours = page.sections["hours"]
    assert [v.text() for _w, _n, v, _s in hours.cards.cells] == ["≈ 12.5 h", "≈ 8.0 h", "≈ 0.4 h", "≈ 4.2 h"]
    assert hours.months.bars.months[-1] == ["2026-12", 2.5] and len(hours.months.bars.months) == 12
    assert [p[0].text() for p in hours.fin.lines] == ["星屑ステーション"], "Finished titles only, a 0 left out"
    assert [p[0].findChildren(type(hours.fin_sum))[0].text() for p in hours.kind_rows] == ["Films", "Shows"]
    page.cards[2].link.click()
    words = page.sections["words"]
    assert page.section == "words"
    assert [v.text() for _w, _n, v, _s in words.cards.cells] == ["1,234", "57", "35 %", "≈ 345"]
    assert [p[0].text() for p in words.sources.lines] == ["星屑ステーション", "夜市の味", "旅の手帖"]
    assert [r.text() for r in words.ratios] == ["≈ 4.6", "≈ 11", "42 %"]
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
    figures = dict(FIGURES, today="2026-12-17", **changes)
    monkeypatch.setattr(stats, "read", lambda language, *a: figures)
    page = _show(main)
    page.go_to("piyo")
    return page, page.sections["piyo"]


def test_piyo_in_full_draws_the_streak_calendar_skills_weeks_and_mistakes(main, monkeypatch):
    page, piyo = _piyo(main, monkeypatch, piyo=FULL)
    assert piyo.pill.text() == strings.STATS_PIYO_PILLS["full"] and piyo.body.isVisibleTo(page)
    assert not piyo.empty.isVisibleTo(page)
    assert [v.text() for _w, _n, v, _s in piyo.cards.cells] == ["5", "12", "140", "17 of 20"]
    cells = piyo.calendar.cells
    assert len(cells) == 35 and cells[31] == ["2026-12-17", 6, False] and cells[34][2] is True
    assert piyo.chart.levels["reading"] == 4 and piyo.chart.isVisibleTo(page) and not piyo.light.isVisibleTo(page)
    assert piyo.skill_line.text() == "Reading: level 4 of 5 · no answers this week yet"
    piyo.chips.buttons["recognition"].click()
    assert piyo.skill_line.text() == "Recognition: level 3 of 5 · 50 % right this week, 50 % four weeks ago"
    assert piyo.chart.picked == "recognition"
    texts = [w.text() for w in piyo.week_cells]
    assert texts[:5] == list(strings.STATS_WEEK_COLUMNS) and "Fill the gap" in texts and "90 %" in texts
    assert [r[0].findChildren(type(piyo.sub))[0].text() for r in piyo.trip_rows] == ["Particles", "Word choice"]
    found, _walked = problems(page)
    assert found == []


@pytest.mark.parametrize("changes,mode", [
    ({"piyo": dict(PIYO, kinds=["cloze", "quiz"], levels={"recognition": 3})}, "light"),
    ({"piyo": dict(PIYO, rounds=0, kinds=[])}, "none"),
    ({"piyo": None, "piyo_keeping": False}, "off"),
])
def test_piyo_light_none_and_not_kept_each_say_so(main, monkeypatch, changes, mode):
    page, piyo = _piyo(main, monkeypatch, **changes)
    assert piyo.pill.text() == strings.STATS_PIYO_PILLS[mode] and piyo.sub.text() == strings.STATS_PIYO_SUBS[mode]
    assert piyo.body.isVisibleTo(page) == (mode == "light") and piyo.empty.isVisibleTo(page) == (mode != "light")
    if mode == "light":
        assert piyo.light.isVisibleTo(page) and not piyo.chart.isVisibleTo(page) and "level 3" in piyo.light.text()
    if mode == "off":
        assert piyo.empty_text.text() == strings.STATS_PIYO_OFF_TEXT


# --- Achievements ------------------------------------------------------------------------------------------------ #
def test_achievements_draw_the_ring_figures_road_groups_and_filters(main, monkeypatch):
    figures = dict(FIGURES, today="2026-12-17", piyo=FULL, sweep={"count": 1, "first": "2026-11"},
                   piyo_history={"rounds": ["2026-12-01"], "answers": [["2026-12-01", True]] * 30})
    monkeypatch.setattr(stats, "read", lambda language, *a: figures)
    page = _show(main)
    close = page.close
    assert close.rows and len(close.rows) <= 3 and not close.none.isVisibleTo(page)
    page.all_ach.click()
    assert page.section == "achievements"
    a = page.sections["achievements"]
    assert a.ring.now.text() == "1,234" and a.eyebrow.text() == "NEXT MILESTONE · 2,500 WORDS"
    assert a.togo.text().startswith("1,266 words to go. At your pace, about ")
    assert [f.value.text() for f in a.figures] == ["≈ 12.5 h", "1", "57", "5 days"]
    assert a.figures[1].words.text() == "title finished ›"
    steps = [s.findChildren(type(a.count))[0].text() for s in a.road_steps]
    assert steps[0] == "Started" and "Today" in steps and steps[-1] == "2,500 words"
    names = {g: [c.ach["key"] for c in cards] for g, (_b, _n, cards) in a.groups.items()}
    assert "words-1000" in names["words"] and "sweep" in names["watching"] and "piyo-first" in names["piyo"]
    sweep = next(c for c in a.groups["watching"][2] if c.ach["key"] == "sweep")
    assert sweep.accessibleName() == "Clean sweep: Earned Nov 2026 · rare"
    a.chips.buttons["earned"].click()
    assert all(c.ach["earned"] for _b, _n, cards in a.groups.values() for c in cards)
    a.chips.buttons["locked"].click()
    assert all(not c.ach["earned"] and not c.ach["close"] for _b, _n, cards in a.groups.values() for c in cards)
    a.figures[0].click()
    assert page.section == "hours"
    found, _walked = problems(page)
    assert found == []


def test_a_second_read_leaves_no_old_row_in_the_slabs_layouts(main, monkeypatch):
    page, piyo = _piyo(main, monkeypatch, piyo=FULL)
    hours = page.sections["hours"]
    counts = (hours.kind_lines.count(), piyo.weeks.count(), piyo.trips_box.count())
    for _ in range(3):
        page.reads += 1
        page._show(page.language, page.reads, page.figures)
    assert (hours.kind_lines.count(), piyo.weeks.count(), piyo.trips_box.count()) == counts


def test_the_skills_chart_takes_a_skill_piyo_adds_but_never_reviews(main, monkeypatch):
    """Piyo × Fluent (#991) adds listening and a review level: listening becomes a corner and a chip, reviews never."""
    levels = dict(FULL["levels"], listening=2, review=4)
    page, piyo = _piyo(main, monkeypatch, piyo=dict(FULL, levels=levels))
    assert piyo.chart.skills == ["recognition", "reading", "conversation", "output", "writing", "listening"]
    assert list(piyo.chips.buttons) == piyo.chart.skills
    piyo.chips.buttons["listening"].click()
    assert piyo.skill_line.text().startswith("Listening: level 2 of 5")
    found, _walked = problems(page)
    assert found == []


@pytest.mark.parametrize("extra", [{}, {"listening": 2}])
def test_the_skills_charts_names_stay_inside_it_clear_of_the_chips(main, monkeypatch, extra):
    """The user (2026-12-17): the chips covered the bottom of "Output". Every corner's name is drawn inside the chart,
    a font's line from its bottom edge at most, and the chips start below the chart."""
    import math
    page, piyo = _piyo(main, monkeypatch, piyo=dict(FULL, levels=dict(FULL["levels"], **extra)))
    chart = piyo.chart
    line = chart.fontMetrics().height()
    for k in range(len(chart.skills)):
        at = chart._corner(k, 1.0)
        up = math.sin(chart._angle(k))
        bottom = at.y() + 4 + line if up > 0.3 else (at.y() + line / 2 if up >= -0.9 else at.y() - 4)
        assert 0 <= at.y() - (line + 4 if up < -0.9 else 0) and bottom <= chart.height()
    assert piyo.chips.geometry().top() >= chart.geometry().bottom()


def test_the_lit_section_is_marked_and_the_keyboard_ring_follows_it(main, monkeypatch):
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    page = _show(main)
    page.nav["overview"].setFocus()
    page.go_to("hours")
    assert page.nav["hours"].isChecked() and page.nav["hours"].objectName() == "statsnavitem"
    assert [k for k, b in page.nav.items() if b.isChecked()] == ["hours"], "one lit at a time"
    assert page.nav["hours"].hasFocus() or not page.isActiveWindow()


# --- Round 2 (STATS-ADAPT 1b, DESIGN2.md): the board, its rail, the detail under it ----------------------------------- #
def test_a_tile_opens_its_section_under_the_rail_and_esc_back_and_close_give_the_board_back(main, monkeypatch):
    """Why: the board's detail is an overlay of the window's router — Esc, Back, ‹ and ✕ must return to the six tiles
    and never close the main window (the Qt guide's Esc rule); the rail lights the open section."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    monkeypatch.setattr(stats_page, "LAYOUT", "board")
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    page = _show(main)
    assert page.board.isVisible() and not page.rail.isVisible()
    assert list(page.board.tiles) == list(stats_page.SECTIONS) == ["overview", "achievements", "media", "hours",
                                                                   "words", "piyo"], "how far, then the milestone"
    page.board.tiles["hours"].click()
    assert page.open_key == "hours" and page.rail.isVisible() and not page.board.isVisible()
    assert page.sections["hours"].isVisible() and not page.sections["media"].isVisible()
    assert page.rail.entries["hours"].isChecked() and not page.rail.entries["media"].isChecked()
    page.rail.entries["piyo"].click()                             # section to section: one press, never back first
    assert page.open_key == "piyo" and page.sections["piyo"].isVisible() and not page.sections["hours"].isVisible()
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


def test_the_scroll_layout_keeps_round_ones_list_in_the_new_order(main, monkeypatch):
    """Why: DESIGN2 § 7 call 1 is still Sonic's — the scroll stays one switch away, in the new order."""
    monkeypatch.setattr(stats_page, "LAYOUT", "scroll")
    monkeypatch.setattr(stats, "read", lambda language, *a: FIGURES)
    page = _show(main)
    assert not page.board.isVisible() and page.nav_panel.isVisible()
    assert [k for k in page.nav] == ["overview", "achievements", "media", "hours", "words", "piyo"]
    assert all(page.sections[k].isVisible() for k in page.sections)
