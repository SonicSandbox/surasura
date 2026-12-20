"""Piyo's daily start and the progress after Fluent's (PIYO-FLUENT s3): surasura_today greets with the learner's day and
suggests reviews first, then a mix on their mistakes, then today's Anki words and a listening round of them; progress
adds minutes against the daily goal, a trend per skill and achievements replayed from the kept rounds. Real Japanese
rounds; Anki stands in through `anki_words`, never the learner's own.

**Why it matters:** a tutor that knows its student opens with what is due and what they learned today, and the order
matters: reviews forgotten today cost more tomorrow.
"""
import json
import os
from datetime import datetime, timedelta

import pytest

from app import practice_reviews, practice_rounds as pr
from app.cli import mcp_server
from tests.test_mcp_server import _data, _run, _set_up, _state, _write_list

pytest.importorskip("mcp")

TODAYS = [{"word": "冒険", "orth": "冒険", "kana": "ぼうけん", "reading": "ボウケン", "lines": []},
          {"word": "議事録", "orth": "議事録", "kana": "ぎじろく", "reading": "ギジロク", "lines": []}]


def _round(kind="chat", started=None, ended_after=20, results=(), language="ja"):
    """A kept round started at `started`, `ended_after` minutes long, with `results`."""
    round_id = pr.new_id(started)
    pr.save(language, round_id, start={"round": {"words": 1, "role": "friend", "kind": kind, "source": "soon"},
                                       "words": []}, results=list(results) or None)
    path = os.path.join(pr.folder(language), round_id + ".json")
    data = json.load(open(path, encoding="utf-8"))
    if started:
        data["started"] = started.isoformat(timespec="seconds")
        data["ended"] = (started + timedelta(minutes=ended_after)).isoformat(timespec="seconds")
        for item in data.get("results") or []:
            item["at"] = data["ended"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return round_id


def _today(state, monkeypatch, words=TODAYS, voice=True):
    monkeypatch.setattr(mcp_server, "anki_words", lambda *_a, **_k: list(words))
    if voice:                                           # a build with the AI voice (a dev checkout has none)
        monkeypatch.setattr(mcp_server, "listening_off", lambda _lang: None)
    return _run(state, lambda client: client.call_tool("surasura_today", {}))


def _kept():
    _set_up("ja")
    _write_list()
    state = _state()
    state.keep_rounds = lambda: True
    return state


def _clock(monkeypatch, *times):
    """Piyo's clock pinned: each read gives the next of `times`, the last one from then on -> the first. Every module
    the daily start reads the time in is pinned, the round files' stamps (`_round`, `pr.save`) too. Why (PIYO-DATE,
    tests/FLAKES.md): a round made "40 minutes ago" from the PC's clock falls on yesterday from 00:00 to 00:40, and its
    answers 20 minutes after its start on tomorrow from 23:40, so a day screen read by the real clock changed."""
    from app import piyo_screens, practice_insights
    reads = list(times)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            when = reads.pop(0) if len(reads) > 1 else reads[0]
            return when if tz is None else when.astimezone(tz)
    for module in (pr, practice_reviews, practice_insights, piyo_screens, mcp_server):
        monkeypatch.setattr(module, "datetime", Clock)
    return times[0]


def _noon(monkeypatch):
    """Piyo's clock pinned to today at noon, far from either midnight -> that time."""
    return _clock(monkeypatch, datetime.now().replace(hour=12, minute=0, second=0, microsecond=0))


def test_today_suggests_reviews_first_then_mix_then_todays_words_then_listening(monkeypatch):
    state = _kept()
    now = _noon(monkeypatch)                                # a round "30 minutes ago" is today's (PIYO-DATE)
    pr.set_profile("ja", name="Sora", explain_in="Swedish", level="N4", target_level="N2", daily_minutes=30,
                   goal="anime", plan=["Daily: a review round when due, 30 min"])
    miss = {"word": "Q1", "ok": False, "category": "particles", "severity": "yellow", "score": 5,
            "pattern": "は vs が for a new topic"}
    _round("cloze", now - timedelta(minutes=30), results=[miss])
    from tests.test_mcp_piyo_reviews import _due_now
    _due_now(now - timedelta(hours=1))                                  # the miss's hours have passed
    got = _data(_today(state, monkeypatch))
    assert got["name"] == "Sora" and got["set_up"] is True and got["streak"] == 1
    assert got["keeps_streak_today"] is True and got["minutes_today"] >= 20 and got["daily_minutes"] == 30
    assert got["reviews_due"] == 1 and got["todays_words"] == 2 and got["todays_word_list"] == ["冒険", "議事録"] and got["aim_at"][0]["category"] == "particles"
    assert [s["step"] for s in got["suggest"]] == ["review", "workout", "today's words", "listening"]
    assert "surasura_listening_round" in got["suggest"][3]["call"]
    assert "Start nothing until they pick" in got["how_to_use"]


def test_today_without_a_profile_offers_setup_and_with_anki_closed_still_answers(monkeypatch):
    state = _kept()
    def closed(*_a, **_k):
        from mcp.server.mcpserver.exceptions import ToolError
        error = ToolError("Anki is closed")
        error.anki = "closed"
        raise error
    monkeypatch.setattr(mcp_server, "anki_words", closed)
    got = _data(_run(state, lambda client: client.call_tool("surasura_today", {})))
    assert got["set_up"] is False and got["setup"] == mcp_server.NOT_SET_UP
    assert got["anki"] == "closed" and got["todays_words"] == 0
    assert [s["step"] for s in got["suggest"]] == ["story"]


def test_today_with_rounds_not_kept_says_so_and_still_offers_todays_words(monkeypatch):
    _set_up("ja")
    state = _state()
    state.keep_rounds = lambda: False
    got = _data(_today(state, monkeypatch))
    assert "Keeping practice rounds is off" in got["note"] and "streak" not in got
    assert [s["step"] for s in got["suggest"]] == ["today's words", "listening"]
    assert not os.path.exists(practice_reviews.path("ja"))


def test_a_daily_start_across_midnight_answers_for_one_day(monkeypatch):
    # PIYO-DATE: surasura_today read the clock for the streak (progress), again for keeps_streak_today, the plan's
    # weekday and the screen: a call at 23:59:59 said the learner practised 20 minutes today and hadn't kept the
    # streak today. One reading, so every line of the answer is about one day
    state = _kept()
    pr.set_profile("ja", name="Sora", level="N4", target_level="N2", daily_minutes=30,
                   plan=["Mon-Sun: a review round when due, 30 min"])
    night = datetime.now().replace(hour=23, minute=59, second=59, microsecond=0)
    _clock(monkeypatch, night - timedelta(minutes=29))
    _round("chat", night - timedelta(minutes=30), results=[{"word": "冒険", "ok": True}])
    _clock(monkeypatch, night, night + timedelta(seconds=2))                 # the first read before midnight
    got = _data(_today(state, monkeypatch))
    assert got["streak"] == 1                                               # the round read, either day
    assert got["keeps_streak_today"] is (got["minutes_today"] == 20), got
    assert got["status"]["keeps_streak_today"] is got["keeps_streak_today"]


@pytest.mark.parametrize("at, day", [("23:59:59", -1), ("00:00:00", 0), ("00:00:01", 0)])
@pytest.mark.parametrize("zone", ["local", "utc"])
def test_an_answer_counts_on_the_local_day_it_was_given(at, day, zone):
    # the day edge pinned (PIYO-DATE): an answer just before local midnight is yesterday's practice, at or after it
    # today's; a stamp written with a zone (a hand edit, another tool) is the same instant in local time
    from datetime import timezone
    _set_up("ja")
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    when = datetime.combine(midnight.date() + timedelta(days=day), datetime.strptime(at, "%H:%M:%S").time())
    round_id = _round("cloze", midnight - timedelta(hours=2), results=[{"word": "冒険", "ok": True}])
    path = os.path.join(pr.folder("ja"), round_id + ".json")
    data = json.load(open(path, encoding="utf-8"))
    stamp = when.astimezone(timezone.utc) if zone == "utc" else when
    data["saved"] = data["ended"] = data["results"][0]["at"] = stamp.isoformat(timespec="seconds")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    seen = pr.progress("ja", now=midnight + timedelta(hours=12))
    assert seen["skills_last"]["recognition"] == when.date().isoformat()
    assert seen["last_practised"] == when.date().isoformat()
    assert seen["days_in_a_row"] == 2 + day                     # yesterday's start, and today's answer when it is


def test_minutes_today_count_against_the_daily_goal():
    _set_up("ja")
    pr.set_profile("ja", daily_minutes=30)
    now = datetime.now().replace(hour=21, minute=0, second=0, microsecond=0)
    _round(started=now - timedelta(hours=3), ended_after=20)
    _round(started=now - timedelta(hours=1), ended_after=15)
    minutes = pr.progress("ja", now=now)["minutes"]
    assert minutes["today"] == 35 and minutes["daily_goal"] == 30 and minutes["goal_days_this_week"] == 1


def test_trend_reads_the_newest_three_rounds_of_a_skill():
    _set_up("ja")
    now = datetime.now().replace(hour=21, minute=0, second=0, microsecond=0)
    def answers(right, of):
        return [{"word": f"Q{n}", "ok": n < right} for n in range(of)]
    _round("cloze", now - timedelta(days=4), results=answers(2, 4))      # 50 %, too old to count
    _round("cloze", now - timedelta(days=3), results=answers(1, 4))      # 25 %
    _round("cloze", now - timedelta(days=2), results=answers(3, 4))      # 75 %
    _round("cloze", now - timedelta(days=1), results=answers(3, 4))      # 75 %
    _round("write", now - timedelta(days=1), results=answers(1, 1))      # one round: no trend yet
    trend = pr.progress("ja", now=now)["trend"]
    assert trend == {"recognition": "improving"}
    assert pr.trend_of([(1, 4, 4), (2, 3, 4), (3, 3, 4)]) == "slipping"
    assert pr.trend_of([(1, 3, 4), (2, 3, 4)]) == "steady"


def test_achievements_are_earned_once_with_their_date_and_the_rest_locked():
    _set_up("ja")
    pr.set_profile("ja", name="Sora", explain_in="Swedish", level="N4", target_level="N2", daily_minutes=10,
                   goal="anime", plan=["Daily: a review round when due, 30 min"])
    start = datetime(2026, 11, 2, 20, 0)                                 # a Monday
    for n in range(7):
        _round("review" if n == 5 else "chat", start + timedelta(days=n), ended_after=15,
               results=[{"word": "R1", "ok": True, "review": "particles-x"}] if n == 5 else ())
    got = pr.achievements("ja", now=datetime.now())              # set_up is earned the day it was made: today
    earned = {a["id"]: a["earned"] for a in got["earned"]}
    assert earned["first_round"] == "2026-11-02" and earned["streak_3"] == "2026-11-04"
    assert earned["streak_7"] == "2026-11-08" and earned["first_review"] == "2026-11-07"
    assert earned["goal_week"] == "2026-11-08" and earned["clean_week"] == "2026-11-08"
    assert "set_up" in earned and "rounds_10" not in earned
    assert {a["id"] for a in got["locked"]} >= {"rounds_10", "streak_30", "every_kind", "first_mastered"}
    assert len(got["earned"]) + len(got["locked"]) == len(pr.ACHIEVEMENTS)


def test_a_red_mistake_keeps_a_week_from_being_clean():
    _set_up("ja")
    start = datetime(2026, 11, 2, 20, 0)
    for n in range(3):
        _round("chat", start + timedelta(days=n),
               results=[{"word": "Q1", "ok": False, "severity": "red"}] if n == 1 else ())
    earned = {a["id"] for a in pr.achievements("ja", now=datetime(2026, 12, 13))["earned"]}
    assert "clean_week" not in earned and "streak_3" in earned


def test_progress_through_the_tool_carries_achievements_goal_minutes_and_trend(monkeypatch):
    state = _kept()
    pr.set_profile("ja", level="N4", target_level="N2", target_date=(datetime.now() + timedelta(weeks=10)).strftime(
        "%Y-%m-%d"))
    _round("chat", datetime.now() - timedelta(minutes=30))
    got = _data(_run(state, lambda client: client.call_tool("surasura_progress", {})))
    assert got["goal"]["target_level"] == "N2" and 9.5 <= got["goal"]["weeks_left"] <= 10
    assert got["achievements"]["earned"][0]["id"] == "first_round"
    assert "minutes" in got and "trend" in got and "achievements: earned" in got["how_to_read"]


def test_the_learn_prompt_starts_with_surasura_today():
    async def calls(client):
        return await client.get_prompt("learn", {})
    text = _run(_state(), calls).messages[0].content.text
    assert "surasura_today" in text and "60-70%" in text
