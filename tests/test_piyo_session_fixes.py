"""Fixes from the first real practice sessions with Fluent's layouts (Piyo learning, 2026-12-13): a multiple-choice
question checked with its option letter as the answer, a paused round's minutes, the dashboard's days studying, and a
reading read aloud by the AI's own voice counted as listening.

**Why it matters:** a check that fails every multiple-choice question sends the AI around its own guard; an hour's
pause counted as practice makes the day's minutes and goal untrue; and listening practice that never shows up leaves
the learner's Listening level at 0 however much they listen.
"""
import json
import os
from datetime import datetime, timedelta

from app import piyo_screens, practice_rounds as pr
from app.cli import mcp_server
from tests.test_mcp_server import _set_up
from tests.test_practice import _checker


def test_a_choices_option_letter_as_the_answer_is_no_leak():
    checker = _checker("ja", ["猫が好きです"])
    question = "猫はどこにいますか？ a) 家 b) 公園 c) 学校"
    got = checker.check(question, mode="prompt", answers=["b"])
    assert got["pass"], got["reasons"]
    assert got["answers"] == [{"word": "b", "found": False, "how": "option label"}]
    shown = checker.check("The answer is park. Where is the cat?", mode="prompt", answers=["park"])
    assert not shown["pass"]                                   # a real answer word still counts


def _minutes(started, stamps, ended=None):
    at = lambda m: (started + timedelta(minutes=m)).isoformat(timespec="seconds")
    data = {"started": at(0), "saved": at(stamps[-1]), "round": {"kind": "reading"},
            "results": [{"ok": True, "at": at(m)} for m in stamps]}
    if ended is not None:
        data["ended"] = at(ended)
    return pr.minutes_of(data)


def test_a_rounds_long_pause_counts_as_a_pause_not_as_practice():
    start = datetime(2026, 12, 13, 20, 19)
    # the real round: answers at 3-6 minutes, an hour away, answers again, ended at 71
    assert _minutes(start, [3, 4, 5, 6, 62, 63, 64, 67, 69], ended=71) == 6 + pr.PAUSE_MINUTES_MOST + 9
    assert _minutes(start, [2, 5, 9, 15], ended=18) == 18        # no pause: start to end, as before
    assert _minutes(start, [10], ended=45) == 10 + pr.PAUSE_MINUTES_MOST
    assert _minutes(start, [3, 90]) == 3 + pr.PAUSE_MINUTES_MOST   # not ended: to its last save, gaps capped


def test_progress_says_how_many_days_were_practised_and_since_when():
    _set_up("ja")
    now = datetime.now()
    for back in (1, 3, 3, 5):
        rid = pr.new_id(now - timedelta(days=back))
        pr.save("ja", rid, start={"round": {"kind": "chat"}, "words": []})
        path = os.path.join(pr.folder("ja"), rid + ".json")
        data = json.load(open(path, encoding="utf-8"))
        data["started"] = data["saved"] = (now - timedelta(days=back)).isoformat(timespec="seconds")
        json.dump(data, open(path, "w", encoding="utf-8"))
    got = pr.progress("ja", now=now)
    assert got["days_practised"] == 3
    assert got["first_practised"] == (now - timedelta(days=5)).date().isoformat()
    assert "{days_practised} (since {first_practised})" in piyo_screens.DASHBOARD


def test_a_reading_heard_through_the_ais_own_voice_counts_as_listening():
    _set_up("ja")
    rid = pr.new_id()
    pr.save("ja", rid, start={"round": {"kind": "reading"}, "words": []},
            results=[{"word": "Q1", "ok": True, "kind": "listen"}, {"word": "Q2", "ok": False, "kind": "listen"}])
    got = pr.progress("ja")
    assert "listening" in got["skills_last"]
    assert "save each result with kind listen" in mcp_server.READING_QUESTIONS
    assert pr.SKILLS["listen"] == "listening"


def test_a_round_saved_only_at_its_end_keeps_its_whole_time():
    start = datetime(2026, 12, 13, 20, 0)
    data = {"started": start.isoformat(), "ended": (start + timedelta(minutes=45)).isoformat(),
            "results": [{"ok": True, "at": (start + timedelta(minutes=45)).isoformat()}]}
    assert pr.minutes_of(data) == 45                           # nothing in between says it paused
