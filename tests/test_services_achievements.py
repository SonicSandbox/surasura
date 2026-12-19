"""The Stats tab's Achievements (the user's mock, 2026-12-17): rules over the figures `stats.read` gives, each earned
date worked out from the history, nothing stored. Only totals that never go backwards."""
import pytest

from app.services import achievements as ach

KNOWN = {"total": 5600, "undated": 300, "months": [["2026-08", 900], ["2026-09", 2600], ["2026-10", 5100],
                                                   ["2026-11", 5900], ["2026-12", 5600]]}   # a deck change: down
HOURS = {"total": 104.0, "undated": 4.0, "months": [["2026-09", 40.0], ["2026-10", 50.0], ["2026-12", 10.0]]}
MADE = {"total": 1100, "undated": 0, "months": [["2026-10", 600], ["2026-11", 450], ["2026-12", 50]]}
TITLES = [{"key": f"w{i}", "status": "finished", "done": d, "hours": h, "cards": c}
          for i, (d, h, c) in enumerate((("2026-09", 30.0, 0), ("2026-11", 40.0, 2), ("2026-11", 5.0, 0)))] + \
         [{"key": "w9", "status": "current", "done": None, "hours": 9.0, "cards": 7}]
FIGURES = {"known": KNOWN, "hours": HOURS, "made": MADE, "titles": TITLES, "month": "2026-12",
           "sweep": {"count": 2, "first": "2026-10"},
           "piyo_history": {"rounds": ["2026-12-01", "2026-12-02", "2026-12-03"],
                            "answers": [["2026-12-01", True]] * 30 + [["2026-12-03", False]] * 25}}


def _by_key(figures=FIGURES):
    return {a["key"]: a for a in ach.read(figures)}


def test_word_tiers_from_the_peak_dated_the_month_the_line_crossed():
    got = _by_key()
    assert got["words-1000"]["month"] == "2026-09" and got["words-5000"]["month"] == "2026-10"
    assert got["words-100"]["earned"] and got["words-100"]["month"] is None, "inside the undated words: no month"
    assert got["words-5000"]["earned"], "today's 5,600 after a peak of 5,900: earned stays earned"
    assert got["words-7500"]["have"] == 5900 and not got["words-7500"]["earned"]
    assert got["words-7500"]["close"] and not got["words-15000"]["close"], "close: half the way or more"


def test_hours_cards_and_titles_finished_dated_by_their_running_totals():
    got = _by_key()
    assert got["hours-50"]["month"] == "2026-10", "4 undated + 40 + 50 crosses 50 in October"
    assert got["hours-100"]["month"] == "2026-12"
    assert got["finished-1"]["month"] == "2026-09" and not got["finished-5"]["earned"]
    assert got["finished-1"]["have"] == 3
    assert got["finished-hours-50"]["month"] == "2026-11", "30 h in Sep, 45 more in Nov"
    assert got["cards-1000"]["month"] == "2026-11" and got["cards-1000"]["have"] == 1100
    assert got["wide-net"]["have"] == 2 and not got["wide-net"]["earned"], "titles with a card, Current too"


def test_the_clean_sweep_is_rare_and_dated_by_its_first_watch():
    got = _by_key()
    assert got["sweep"]["earned"] and got["sweep"]["rare"] and got["sweep"]["month"] == "2026-10"
    none = _by_key(dict(FIGURES, sweep={"count": 0, "first": None}))
    assert not none["sweep"]["earned"] and none["sweep"]["have"] == 0


def test_piyo_over_every_kept_round():
    got = _by_key()
    assert got["piyo-first"]["month"] == "2026-12" and got["piyo-answers-50"]["earned"]
    assert got["piyo-right-100"]["have"] == 30 and not got["piyo-right-100"]["earned"]
    assert got["piyo-week"]["have"] == 3 and not got["piyo-week"]["earned"], "three days running so far"
    run = dict(FIGURES, piyo_history={"rounds": [f"2026-11-{d:02d}" for d in (1, 2, 3, 4, 5, 6, 8, 9)] +
                                                ["2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13", "2026-11-14"],
                                      "answers": []})
    week = _by_key(run)["piyo-week"]
    assert week["earned"] and week["month"] == "2026-11" and week["have"] == 7
    assert [a["key"] for a in ach.read(dict(FIGURES, piyo_history=None)) if a["group"] == "piyo"] == ["piyo-first"]


def test_next_milestone_and_its_forecast():
    got = ach.next_milestone(KNOWN, "2026-12")
    assert got["now"] == 5900 and got["prev"] == 5000 and got["next"] == 7500 and got["togo"] == 1600
    assert got["share"] == pytest.approx(900 / 2500)
    assert got["pace"] == pytest.approx((5900 - 2600) / 3), "the peak's gain over the last 3 months"
    assert got["when"] == "2027-01", "1,600 to go at 1,100 a month: about a month and a half from mid-December"
    assert ach.next_milestone(KNOWN, "2026-12")["when"] == ach._month_on("2026-12", 1)
    soon = ach.next_milestone({"total": 7400, "undated": 0, "months": [["2026-09", 4000], ["2026-12", 7400]]},
                              "2026-12")
    assert soon["when"] == "2027-01", "100 to go: next month at the soonest, never this one"
    flat = ach.next_milestone({"total": 10, "undated": 10, "months": []}, "2026-12")
    assert flat["next"] == 1000 and flat["when"] is None and flat["pace"] == 0


def test_the_road_runs_oldest_first_to_today_and_the_next_milestone():
    road = ach.road(FIGURES, ach.read(FIGURES))
    assert road[0] == ["started", "2026-08", None]
    assert ["finished-1", "2026-09", None] in road and ["hours-100", "2026-12", None] in road
    assert ["words", "2026-10", 5000] in road and ["cards-1000", "2026-11", None] in road
    assert road[-2] == ["today", "2026-12", None] and road[-1] == ["next", "2027-01", 7500]
    assert ach._month_on("2026-11", 3) == "2027-02" and ach._month_on("2026-02", -3) == "2025-11"
    assert [r[1] for r in road[:-1]] == sorted(r[1] for r in road[:-1])


def test_close_to_unlocking_the_nearest_three():
    close = ach.closest(ach.read(FIGURES), 3)
    assert len(close) == 3 and all(not a["earned"] for a in close)
    shares = [a["have"] / a["need"] for a in close]
    assert shares == sorted(shares, reverse=True) and close[0]["key"] == "hours-250" or shares[0] >= 0.4
