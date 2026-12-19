"""Piyo's extras after Fluent (PIYO-FLUENT s3 extras, 2026-12-13): the pace against the learner's own plan, the round
words to look at in Anki, last week's report, dictation rounds, a listening round's audio in the minutes and the
strengths of the last three sessions. Real Japanese rounds and real WAV files.

**Why it matters:** a tutor that knows its student says early when they fall behind their own plan, and how little a
day would catch up; a word missed again and again in Piyo is one to look at in Anki; a dictation's line shown before
it is typed is a spent exercise.
"""
import json
import os
import wave
from datetime import date, datetime, timedelta

import pytest

from app import practice_insights as insights, practice_rounds as pr
from app.cli import mcp_server
from tests.test_mcp_server import _data, _run, _set_up, _state, _write_list
from tests.test_piyo_today import _round, _today

pytest.importorskip("mcp")


def _made(days_ago, **fields):
    """A profile made `days_ago` days ago, with `fields`."""
    pr.set_profile("ja", **fields)
    path = os.path.join(pr.folder("ja"), pr.PROFILE)
    data = json.load(open(path, encoding="utf-8"))
    data["created"] = (datetime.now() - timedelta(days=days_ago)).isoformat(timespec="seconds")
    if "daily_minutes_set" in data:
        data["daily_minutes_set"] = data["created"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def test_pace_on_track_behind_and_just_started():
    _set_up("ja")
    now = datetime.now().replace(hour=21, minute=0, second=0, microsecond=0)
    _made(1, daily_minutes=20)
    assert insights.pace("ja", now)["status"] == "just_started"
    _made(9, daily_minutes=20)                              # 10 days with today
    for n in range(10):
        _round(started=now - timedelta(days=n, hours=1), ended_after=20)
    got = insights.pace("ja", now)
    assert got["status"] == "on_track" and got["minutes"] == 200 and got["goal_minutes"] == 200
    _made(19, daily_minutes=20)                             # the same 200 minutes over 20 days: half the goal
    got = insights.pace("ja", now)
    assert got["status"] == "a_little_behind" and got["practice_days"] == 10
    assert got["add_per_day"] == 18                         # (400 × 0.8 − 200) / 7, rounded up


def test_pace_counts_the_levels_and_weeks_and_names_the_next_milestone():
    _set_up("ja")
    now = datetime(2026, 12, 13, 12, 0)
    target = (now.date() + timedelta(weeks=40)).isoformat()
    _made(30, level="N4", target_level="N2", target_date=target,
          plan=["Milestone 1 (2026-11): kana", "Milestone 2 (2027-03): N3 grammar", "Milestone 3 (2027-09): N2"])
    got = insights.pace("ja", now)
    assert got["levels_to_go"] == 2 and got["weeks_left"] == 40.0 and got["weeks_per_level"] == 20.0
    assert got["next_milestone"].startswith("Milestone 2")
    _made(30, level="beginner", target_level="N5", target_date="2026-01-01")
    got = insights.pace("ja", now)
    assert got["status"] == "target_date_passed" and got["levels_to_go"] == 1
    assert insights._rung("HSK 3", "zh") == 3 and insights._rung("N3", "zh") is None


def test_anki_check_lists_round_words_missed_more_than_right_and_nothing_else():
    _set_up("ja")
    now = datetime.now()
    def a_round(results):
        rid = pr.new_id()
        pr.save("ja", rid, start={"round": {"kind": "cloze"}, "words": [{"word": "冒険"}, {"word": "議事録"}]})
        pr.save("ja", rid, results=results)
    a_round([{"word": "冒険", "ok": False}, {"word": "議事録", "ok": False}])
    a_round([{"word": "冒険", "ok": False}, {"word": "議事録", "ok": True}, {"word": "Q1", "ok": False}])
    a_round([{"word": "議事録", "ok": True}])
    got = insights.anki_check("ja", now)
    assert [r["word"] for r in got] == ["冒険"] and got[0]["misses"] == 2 and got[0]["right"] == 0


def test_last_weeks_report_is_written_once_and_never_for_an_empty_week():
    _set_up("ja")
    pr.set_profile("ja", daily_minutes=15)
    now = datetime(2026, 11, 30, 9, 0)                      # a Monday: last week is 2026-W48
    assert insights.weekly_report("ja", datetime(2026, 11, 30, 2, 0)) is None     # before 04:00 Sunday isn't done
    miss = {"word": "Q1", "ok": False, "category": "particles", "pattern": "は vs が"}
    _round("cloze", datetime(2026, 11, 25, 20, 0), ended_after=20, results=[miss, {"word": "Q2", "ok": True}])
    _round("chat", datetime(2026, 11, 27, 20, 0), ended_after=10)
    path = insights.weekly_report("ja", now)
    assert path.endswith(os.path.join("sessions", "week-2026-W48.md"))
    text = open(path, encoding="utf-8").read()
    assert text.startswith("# Week 2026-W48 · 2026-11-23 to 2026-11-29")
    assert "30 min on 2 days (goal 15 min a day: met on 1)" in text and "recognition 1/2 (50%)" in text
    assert "particles (1)" in text
    assert insights.weekly_report("ja", now) is None        # once
    assert open(os.path.join(os.path.dirname(path), insights.CHECKED)).read().strip() == "2026-W48"


def test_a_week_missed_while_away_gets_its_report_and_an_empty_week_none():
    _set_up("ja")
    _round("chat", datetime(2026, 11, 4, 20, 0), ended_after=10)          # 2026-W45; W46-W48 nothing
    path = insights.weekly_report("ja", datetime(2026, 11, 30, 9, 0))
    assert path.endswith("week-2026-W45.md")
    assert [n for n in sorted(os.listdir(os.path.dirname(path))) if n.startswith(("week-", "."))] == [
        insights.CHECKED, "week-2026-W45.md"]


def test_a_new_daily_goal_counts_from_the_day_it_was_set():
    _set_up("ja")
    _made(60, name="Sora")
    pr.set_profile("ja", daily_minutes=30)                  # set today, months after set-up
    assert insights.pace("ja")["status"] == "just_started"
    got = insights.pace("ja", datetime.now().replace(hour=8))
    assert got["goal_minutes"] == 0                         # this morning: no day missed yet


def _wav(path, seconds):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * int(8000 * seconds))


def test_a_listening_rounds_minutes_are_its_audio():
    _set_up("ja")
    from app import listening
    rid = pr.new_id()
    listening.keep_record("ja", rid, ["冒険は楽しい。", "議事録を書く。"])
    data = pr.load("ja", rid)
    assert pr.minutes_of(data) == 0                         # not voiced yet
    for n in (1, 2):
        _wav(os.path.join(pr.folder("ja"), rid, "lines", f"{n:02d}.wav"), 75)
    assert pr.minutes_of(data) == 2                         # 150 s heard once


def test_last_session_carries_the_strengths_of_the_last_three():
    _set_up("ja")
    for n, strength in enumerate(("て-form", "keigo", "counters", "particles")):
        rid = pr.new_id(datetime.now() - timedelta(hours=4 - n))
        pr.save("ja", rid, start={"round": {"kind": "chat"}, "words": []})
        pr.save("ja", rid, done=True, strengths=[strength], focus_next=[f"next {n}"])
    got = pr.last_session("ja")
    assert got["focus_next"] == ["next 3"] and got["sessions"] == 3
    assert got["strengths_lately"] == ["particles", "counters", "keigo"]


def test_dictation_starts_with_its_rules_or_says_why_it_cant(monkeypatch):
    _set_up("ja")
    _write_list()
    from app import listening
    monkeypatch.setattr(listening, "why_not", lambda *_a: None)
    from tests.test_piyo_today import TODAYS
    monkeypatch.setattr(mcp_server, "anki_words", lambda *_a, **_k: list(TODAYS))     # known words stand in for Anki
    async def start(client):
        return await client.call_tool("surasura_practice_start", {"words": 2, "kind": "dictation"})
    brief = _data(_run(_state(), start))
    text = " ".join(brief["rules"])
    assert "surasura_listening_round" in text and "Never show the lines" in text and "pattern" in text
    assert "surasura_listening_round" in brief["next"]
    monkeypatch.setattr(listening, "why_not", lambda *_a: "Surasura's voices aren't installed.")
    said = _run(_state(), start)
    assert said.is_error and "needs Surasura's voices" in said.content[0].text
    monkeypatch.setattr(listening, "why_not", lambda *_a: None)
    async def soon(client):
        return await client.call_tool("surasura_practice_start", {"kind": "dictation", "source": "soon"})
    said = _run(_state(), soon)
    assert said.is_error and "only words the learner knows" in said.content[0].text


def test_a_dictation_line_shown_before_it_is_typed_is_blocked(tmp_path):
    from tests.test_piyo_hooks import BRIEF, _stop
    from app import piyo_hooks as hooks
    dictation = dict(BRIEF, round=dict(BRIEF["round"], kind="dictation"))
    line = "週末は山で冒険したよ。"
    entries = [
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a", "input": {},
                                                       "name": "mcp__surasura__surasura_practice_start"}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a",
                                                  "content": json.dumps(dictation, ensure_ascii=False)}]}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "b", "input": {"lines": [line]},
                                                       "name": "mcp__surasura__surasura_listening_round"}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": f"Listen and type it! (Hint: {line})"}]}},
    ]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
    assert _stop(str(path))["decision"] == "block"
    assert hooks.open_answers(str(path))[-1] == line


def test_today_and_progress_carry_pace_anki_check_and_the_weekly_report(monkeypatch):
    _set_up("ja")
    _write_list()
    state = _state()
    state.keep_rounds = lambda: True
    _made(10, daily_minutes=30, name="Sora")
    rid = pr.new_id(datetime.now() - timedelta(days=8))
    pr.save("ja", rid, start={"round": {"kind": "cloze"}, "words": [{"word": "冒険"}]})
    pr.save("ja", rid, results=[{"word": "冒険", "ok": False}])
    pr.save("ja", rid, results=[{"word": "冒険", "ok": False}])
    data = json.load(open(os.path.join(pr.folder("ja"), rid + ".json"), encoding="utf-8"))
    # a moment in last week as the report counts it (done on Monday at REPORT_AFTER_HOURS): any day, any hour
    from app.practice_insights import REPORT_AFTER_HOURS
    data["started"] = (datetime.now() - timedelta(days=7, hours=REPORT_AFTER_HOURS)).isoformat(timespec="seconds")
    with open(os.path.join(pr.folder("ja"), rid + ".json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    got = _data(_today(state, monkeypatch))
    assert got["pace"]["status"] == "behind" and got["anki_check"][0]["word"] == "冒険"
    assert got["weekly_report"].startswith("week-") and "- 📈 Pace: behind" in got["screen"]
    progress = _data(_run(state, lambda client: client.call_tool("surasura_progress", {})))
    assert progress["pace"]["status"] == "behind" and progress["anki_check"][0]["misses"] == 2


def test_a_dictations_later_lines_stay_hidden_after_the_first_lines_result_is_saved(tmp_path):
    from tests.test_piyo_hooks import BRIEF
    from app import piyo_hooks as hooks
    dictation = dict(BRIEF, round=dict(BRIEF["round"], kind="dictation"))
    lines = ["週末は冒険したよ。", "会議の議事録を書いた。"]
    def tool(id_, name, given):
        return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": id_, "input": given,
                                                              "name": f"mcp__surasura__{name}"}]}}
    entries = [tool("a", "surasura_practice_start", {}),
               {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a",
                                                         "content": json.dumps(dictation, ensure_ascii=False)}]}},
               tool("b", "surasura_listening_round", {"lines": lines}),
               tool("c", "surasura_save_round", {"results": [{"word": "冒険", "ok": True}]})]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
    assert hooks.open_answers(str(path)) == ["議事録", lines[1]]


def test_todays_plan_lines_are_read_by_their_days():
    plan = ["Mon-Fri: review + mix, 20 min", "Sat: a story with today's words", "Tue, Thu: dictation",
            "Daily: Anki first", "Milestone 1 (2027-03): N3 grammar", "Fri-Mon: a listening round"]
    tuesday, saturday = datetime(2026, 12, 8), datetime(2026, 12, 12)
    assert mcp_server.plan_for(plan, tuesday) == [plan[0], plan[2], plan[3]]
    assert mcp_server.plan_for(plan, saturday) == [plan[1], plan[3], plan[5]]


def test_a_missing_plan_asks_for_the_plan_alone_and_the_profile_offers_claude_codes_hooks():
    _set_up("ja")
    pr.set_profile("ja", name="Sora", explain_in="Swedish", level="N4", target_level="N2", daily_minutes=30,
                   goal="anime")
    from app import piyo_hooks
    piyo_hooks.write_plugin((r"C:\Program Files\Surasura\surasura-cli.exe", ["mcp"], {}))
    got = _data(_run(_state(), lambda client: client.call_tool("surasura_profile", {})))
    assert got["missing"] == ["plan"] and got["how_to_set_up"] == mcp_server.PLAN_ONLY
    piyo = pr.folder("ja")                          # ADAPT-991 (a): installed in Piyo's folder only
    assert got["claude_code_hooks"]["commands"][1] == f'cd "{piyo}" && claude plugin install piyo@surasura --scope project'
    assert got["claude_code_hooks"]["commands"][0].endswith(f'"{piyo_hooks.plugin_folder()}"')
    assert "Milestone N (YYYY-MM)" in mcp_server.SETUP_PROMPT and "Mon-Fri" in mcp_server.SETUP_PROMPT


def test_drills_on_past_mistakes_never_announce_the_mistake():
    assert mcp_server.NO_RECALL in mcp_server.review_rules("friend", [])
    assert mcp_server.NO_RECALL in mcp_server.workout_rules("friend", [])


def _answers(now, *answers):
    """One cloze round with `answers`: (word, ok, days ago) each, its time its own."""
    rid = pr.new_id()
    words = sorted({w for w, _ok, _ago in answers})
    pr.save("ja", rid, start={"round": {"kind": "cloze"}, "words": [{"word": w} for w in words]})
    pr.save("ja", rid, results=[{"word": w, "ok": ok} for w, ok, _ago in answers])
    path = os.path.join(pr.folder("ja"), rid + ".json")        # `save` stamps each answer now: set each its own time
    data = json.load(open(path, encoding="utf-8"))
    for item, (_w, _ok, ago) in zip(data["results"], answers):
        item["at"] = (now - timedelta(days=ago)).isoformat(timespec="seconds")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def test_anki_check_lets_a_word_go_once_it_is_answered_right_after_its_misses():
    # the user (2026-12-19): the same four words every day, though they were answered right since. A word got right
    # after its misses is no longer one they keep missing
    _set_up("ja")
    now = datetime.now()
    _answers(now, ("冒険", False, 3), ("冒険", False, 3), ("冒険", False, 3), ("冒険", True, 2), ("冒険", True, 2),
             ("議事録", False, 3), ("議事録", False, 3), ("議事録", True, 2),
             ("夕立", False, 3), ("夕立", True, 3), ("夕立", False, 2), ("夕立", False, 1))
    assert [r["word"] for r in insights.anki_check("ja", now)] == ["夕立"]


def test_anki_check_lets_a_word_go_when_its_last_miss_is_old():
    # missed twice a month ago and not met since: not one they keep missing *now*
    _set_up("ja")
    now = datetime.now()
    assert insights.ANKI_RECENT_DAYS == 14
    _answers(now, ("冒険", False, 30), ("冒険", False, 30), ("議事録", False, 20), ("議事録", False, 13))
    assert [r["word"] for r in insights.anki_check("ja", now)] == ["議事録"]
