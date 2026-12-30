"""Stats round 3 (STATS-ADAPT, Sonic 12-17; DESIGN3.md): a title's time counts once (Ukai's minutes vs its length),
6+ Months titles within reach from Generate's own numbers, the bank (paint the last figures at once, redraw only what
changed), the road's words that never collide, the glow still under reduced motion, both achievement counts."""
import os
import re

import pytest

from app.services import stats

LONG_JA = "ぼっち・ざ・ろっく！ 第十二話 きらきらひかる、きらきら光る星の下で"
LONG_ZH = "那些年，我们一起追的女孩 · 第二季 · 再见了青春的夏天与蝉鸣"


def test_ukai_minutes_count_once_the_longer_and_videos_outside_the_library_are_added():
    # an episode of 24 min marked watched that Ukai timed for 30 min (a rewatch): 30 min once, never 54
    items = [{"id": 1, "rel_path": "a.srt", "watched": 1, "watched_at": "2026-12-01T10:00:00"},
             {"id": 2, "rel_path": "b.srt", "watched": 0}]       # Ukai timed it, not marked watched: its minutes
    ms = 1765584000000                                          # 2025-12-13
    sessions = [("youtube:aaaaaaaaaaa", ms, 1800), ("youtube:bbbbbbbbbbb", ms, 600), ("netflix:1", ms, 3600)]
    timed, rest = stats.ukai_split(sessions, {"youtube:aaaaaaaaaaa": 1, "youtube:bbbbbbbbbbb": 2}.get)
    hours = stats.hours_watched(items, lambda _rel: 0.4, timed)
    assert hours["total"] == pytest.approx(0.5 + 600 / 3600)
    assert rest["total"] == pytest.approx(1.0)                  # the Netflix video outside the library
    both = stats.add_hours(hours, rest)
    assert both["total"] == pytest.approx(hours["total"] + 1.0)
    # shorter than its length: the length counts
    timed_short, _ = stats.ukai_split([("youtube:aaaaaaaaaaa", ms, 60)], {"youtube:aaaaaaaaaaa": 1}.get)
    assert stats.hours_watched(items[:1], lambda _rel: 0.4, timed_short)["total"] == pytest.approx(0.4)


def test_no_ukai_module_or_log_means_no_sessions_and_the_hours_as_before(monkeypatch):
    import builtins
    real = builtins.__import__

    def refuse(name, *a, **k):
        if name.startswith("modules.ukai"):
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", refuse)
    assert stats.ukai_sessions("ja") == []
    assert stats.ukai_split([], lambda _k: None) == ({}, {"total": 0, "undated": 0.0, "months": []})


@pytest.mark.parametrize("title", ["夜行列車の記録", "我们的少年时代"])
def test_a_goal_title_within_reach_only_from_its_own_history(title):
    rows = [{"key": "w1", "title": title, "status": "goal", "pct": 80.0},
            {"key": "w2", "title": "旅の手帖", "status": "goal", "pct": 70.0},       # no then → now: left out
            {"key": "w3", "title": "台所の小話", "status": "goal", "pct": 95.0},     # already as easy as Current
            {"key": "w4", "title": "雨音", "status": "current", "pct": 99.0}]
    rows[0]["cover"] = [7, "anilist", None, "cache:w1.jpg", False]
    then = {"w1": [72.0, 80.0, "added", "2026-08"], "w3": [88.0, 95.0, "added", "2026-08"]}
    # round 4 (Sonic 12-17): one fixed bar for everyone, 90 % of the title's words known, not Current's share
    assert stats.REACH_PCT == 90
    got = stats.within_reach(rows, then, "2026-12")
    assert got[0] == ["台所の小話", None, "w3", None]             # within reach now, first
    assert got[1] == [title, "2027-05", "w1", rows[0]["cover"]]  # 2 points a month: 10 to go → 5 months; its cover rides
    assert stats.within_reach(rows, {}, "2026-12") == []                       # no history: nothing guessed
    assert stats.within_reach(rows, then, None) == []                          # no month: nothing
    # a higher bar moves the month, never the rule: 95 % is 8 months for w1, w3 is there now
    assert stats.within_reach(rows, then, "2026-12", bar=95)[1][1] == "2027-08"


def test_the_bank_keeps_the_figures_and_reads_back_only_its_own_language(tmp_path, monkeypatch):
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path))
    figures = stats.plain({"known": {"total": 4492, "months": [["2026-12", 4492]]}, "then_now": {"w1": (71.2, 93.4)},
                           "titles": [{"title": "こたつ日和", "cover": None}]})
    assert stats.banked("ja") is None                           # none yet
    assert stats.bank("ja", figures)
    assert stats.banked("ja") == figures
    assert stats.banked("zh") is None                           # another language's never
    with open(stats.bank_path("ja"), "w", encoding="utf-8") as f:
        f.write("{half")                                        # unreadable: as if none
    assert stats.banked("ja") is None
    assert not stats.rebank("zh")                               # never opened Stats in zh: nothing read or written


def _road(qapp, width, big=False):
    from app.qt.stats_road import NextRoad
    road = NextRoad(big=big, board=True)
    road.resize(width, 200)
    earned = [(f"{n} words · Dec 2025", n == 2, 21 + n) for n in range(5)]
    ahead = [("5,000 words", "508 to go · ≈ Mar 2027", "", "words"), (LONG_ZH, "963 of 1,000", "", "ach"),
             (LONG_JA, "within reach ≈ May 2027", "", "goal")]
    road.show_road(earned, 12, "", ahead, 0.7, "17 so far", "latest · 50 hours in Finished")
    road.resize(width, road.height())
    road._lay(force=True)
    return road


@pytest.mark.parametrize("width", [1116, 892, 722, 420, 360])
def test_the_roads_words_never_collide_and_stay_inside_it(qapp, width):
    road = _road(qapp, width)
    rects = road.text_rects()
    for i, a in enumerate(rects):
        assert a.left() >= 0 and a.right() <= width, (width, a)
        for b in rects[i + 1:]:
            assert not a.intersects(b), (width, a, b)
    assert road.band == {1116: "wide", 892: "mid", 722: "mid", 420: "small", 360: "tiny"}[width]


def test_the_glow_is_still_under_reduced_motion_and_the_freeze(qapp, monkeypatch):
    monkeypatch.setenv("SURASURA_FREEZE_MOTION", "1")
    road = _road(qapp, 1116)
    assert not road.glow.on_clock and road.glow.strength() == pytest.approx(0.8)


def test_both_achievement_counts_and_the_renamed_sweep():
    from app.qt import stats_ach, strings
    some = [{"earned": True}, {"earned": False}, {"earned": True}]
    assert stats_ach.count_words(some, "so_far") == "2 so far"
    assert stats_ach.count_words(some, "of_total") == "2 of 3"
    assert strings.ACH_NAMES["sweep"] == "Every word known"
    assert "no new words left" in strings.ACH_DESCS["sweep"]


def test_each_section_lists_every_figure_it_reads():
    # a read redraws a section only when one of its KEYS changed: a key it reads but doesn't list would go stale
    from app.qt import stats_page
    files = {"media": "stats_media", "hours": "stats_figures", "piyo": "stats_piyo", "achievements": "stats_ach"}
    here = os.path.join(os.path.dirname(stats_page.__file__))
    for key, name in files.items():
        with open(os.path.join(here, name + ".py"), encoding="utf-8") as f:
            reads = set(re.findall(r'figures\.get\("([a-z_]+)"', f.read()))
        if key == "hours":
            reads -= {"needed"}                                 # (stats_figures holds Words too: its own keys)
        assert reads <= set(stats_page.KEYS[key]) | set(stats_page.KEYS["words"]), (key, reads)


def test_the_page_paints_the_bank_at_once_then_redraws_only_what_changed(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path))
    from app.qt import stats_page
    banked = stats.plain({"known": {"total": 4492, "undated": 0, "months": [["2026-11", 4300], ["2026-12", 4492]]},
                          "month": "2026-12", "today": "2026-12-17", "titles": [], "piyo": None, "needed": []})
    stats.bank("ja", banked)
    page = stats_page.StatsPage(None, "ja")
    assert page.figures == banked and page.draws == 1           # drawn before any read came back
    for key in stats_page.SECTIONS:
        page.open_section(key)
    before = dict(page.drawn)
    page._show("ja", page.reads, dict(banked, piyo_keeping=False))     # only Piyo's figures moved
    moved = {k for k in page.drawn if page.drawn[k] != before.get(k)}
    assert moved == {"piyo"}
    page._show("ja", page.reads, dict(banked, piyo_keeping=False))
    assert page.draws == 2                                      # an equal read draws nothing
