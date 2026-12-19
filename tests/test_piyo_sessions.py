"""Piyo's setup and sessions (PIYO-FLUENT s3, after Fluent's setup and session records): the profile keeps every setup
field, starting over keeps the old one beside it, a round's end (done) writes its session file in markdown and carries
its focus_next into the next round's brief, and a round's minutes are capped. Real Japanese rounds and mistakes.

**Why it matters:** a tutor that forgets what it planned with the learner, or what to work on next, can't bring them
to the level they want; and a learner's old profile is theirs, never thrown away.
"""
import json
import os
from datetime import date, datetime, timedelta

import pytest

from app import practice_rounds as pr
from app.cli import mcp_server
from tests.test_mcp_server import _data, _run, _set_up, _state, _write_list

SETUP = {"name": "Sora", "explain_in": "Swedish", "level": "N4", "target_level": "N2", "target_date": (date.today() + timedelta(days=365)).isoformat(),
         "daily_minutes": 30, "goal": "anime without subtitles", "style": "immersive",
         "focus": ["listening", "particles"], "interests": ["Dungeon Meshi", "cooking"],
         "plan": ["Mon-Fri: reviews, then a round on today's Anki words", "Sat: a listening round",
                  "Milestone 1 (2027-03): N3 grammar in mix rounds"]}
START = {"round": {"words": 1, "role": "friend", "kind": "write", "source": "known"},
         "words": [{"word": "冒険", "orth": "冒険", "reading": "ボウケン", "lines": []}]}


def test_profile_keeps_every_setup_field_and_refuses_a_bad_date_or_minutes():
    _set_up("ja")
    got = pr.set_profile("ja", **SETUP)
    assert got == SETUP and pr.missing(got) == []
    assert pr.missing({"name": "Sora"}) == ["explain_in", "level", "target_level", "daily_minutes", "goal", "plan"]
    for bad, says in (({"target_date": "next spring"}, "YYYY-MM-DD"), ({"daily_minutes": 600}, "5 to 240"),
                      ({"plan": ["x" * 121]}, "120 characters"), ({"focus": list("abcdef")}, "At most 5 focus")):
        with pytest.raises(ValueError, match=says):
            pr.set_profile("ja", **bad)
    assert pr.profile("ja") == SETUP
    assert pr.set_profile("ja", daily_minutes="", focus=[])["level"] == "N4"         # "" and [] clear one
    assert "daily_minutes" not in pr.profile("ja") and "focus" not in pr.profile("ja")
    for sub in ("sessions", "backups"):
        assert os.path.isdir(os.path.join(pr.folder("ja"), sub))


def test_start_over_keeps_the_old_profile_beside_it():
    _set_up("ja")
    pr.set_profile("ja", **SETUP)
    pr.set_profile("ja", start_over=True, name="Matti", level="N3")
    assert pr.profile("ja") == {"name": "Matti", "level": "N3"}
    pr.set_profile("ja", start_over=True, level="N2")
    kept = sorted(f for f in os.listdir(pr.folder("ja")) if f.startswith("profile-"))
    stamp = datetime.now().strftime("%Y%m%d")
    assert kept == [f"profile-{stamp}-2.json", f"profile-{stamp}.json"]
    old = json.load(open(os.path.join(pr.folder("ja"), f"profile-{stamp}.json"), encoding="utf-8"))
    assert old["name"] == "Sora" and old["plan"] == SETUP["plan"]


def test_a_done_round_writes_its_session_file_with_mistakes_and_focus_next():
    _set_up("ja")
    round_id = pr.new_id()
    pr.save("ja", round_id, start=START)
    pr.save("ja", round_id, results=[
        {"word": "task 1", "ok": False, "category": "particles", "severity": "yellow", "score": 6,
         "pattern": "は vs が for a new topic", "note": "冒険は始まった → 冒険が始まった"},
        {"word": "task 2", "ok": True, "score": 9}])
    data = pr.save("ja", round_id, done=True, summary="Two short diary entries about an adventure.",
                   strengths=["natural casual speech"], focus_next=["が for a new topic"])
    assert data["ended"] and data["session"]["focus_next"] == ["が for a new topic"]
    text = open(pr.session_path("ja", data), encoding="utf-8").read()
    for words in ("write with friend", "1 of 2 right · mean score 7.5/10", "Words: 冒険",
                  "| task 1 | particles | yellow | は vs が for a new topic | 冒険は始まった → 冒険が始まった |",
                  "## Strengths", "- natural casual speech", "## Focus next", "- が for a new topic",
                  "Two short diary entries"):
        assert words in text, words


def test_summary_strengths_and_focus_go_only_with_done_and_stay_short():
    _set_up("ja")
    round_id = pr.new_id()
    pr.save("ja", round_id, start=START)
    with pytest.raises(ValueError, match="go with done=true"):
        pr.save("ja", round_id, focus_next=["particles"])
    with pytest.raises(ValueError, match="at most 3"):
        pr.save("ja", round_id, done=True, focus_next=["a", "b", "c", "d"])
    assert "ended" not in pr.load("ja", round_id)


def test_minutes_are_capped_per_round_and_need_both_times():
    start = datetime(2026, 12, 13, 20, 0)
    def of(minutes, key="ended"):
        return pr.minutes_of({"started": start.isoformat(), key: (start + timedelta(minutes=minutes)).isoformat()})
    assert of(0.2) == 1 and of(17) == 17 and of(17, "saved") == 17 and of(60 * 12) == pr.ROUND_MINUTES_MOST
    assert pr.minutes_of({"started": start.isoformat()}) == 0
    assert pr.minutes_of({"started": start.isoformat(), "ended": (start - timedelta(hours=1)).isoformat()}) == 0


def test_the_next_brief_carries_the_last_sessions_focus_and_the_end_rule():
    _set_up("ja")
    _write_list()
    state = _state()
    state.keep_rounds = lambda: True
    async def calls(client):
        first = _data(await client.call_tool("surasura_practice_start", {"words": 1, "kind": "chat", "source": "soon"}))
        await client.call_tool("surasura_save_round", {"round_id": first["round_id"]})
        ended = _data(await client.call_tool("surasura_save_round", {
            "round_id": first["round_id"], "done": True, "summary": "A chat about the station.",
            "strengths": ["kept the chat going"], "focus_next": ["に vs で for places"]}))
        second = _data(await client.call_tool("surasura_practice_start", {"words": 1, "kind": "chat",
                                                                          "source": "soon"}))
        return first, ended, second
    first, ended, second = _run(state, calls)
    assert mcp_server.END_RULE in first["rules"] and "last_session" not in first
    assert first["set_up"] is False and mcp_server.NOT_SET_UP in first["rules"]
    assert second["set_up"] is False and mcp_server.NOT_SET_UP not in second["rules"]   # once a conversation
    # ADAPT-991 (b): a name from practice/ on, never the full path (it holds the learner's account name)
    from app.path_utils import get_user_files_path
    assert ended["session_file"].startswith("practice/sessions/") and not os.path.isabs(ended["session_file"])
    assert ended["ended"] is True and ended["minutes"] >= 1
    assert os.path.isfile(os.path.join(get_user_files_path("ja"), *ended["session_file"].split("/")))
    assert second["last_session"]["focus_next"] == ["に vs で for places"]
    assert mcp_server.LAST_SESSION_RULE in second["rules"]


def test_the_setup_prompt_names_every_question_and_the_profile_call():
    async def calls(client):
        return await client.get_prompt("setup", {})
    text = _run(_state(), calls).messages[0].content.text
    for words in ("surasura_profile with nothing", "start_over=true", "what to call them", "the language to explain "
                  "in", "level now", "the level they aim at", "by when", "minutes a day", "why they learn",
                  "how they like to learn", "focus on", "placement check of 5", "mode=\"prompt\"", "a week's schedule",
                  "milestones", "target_date (YYYY-MM-DD)", "keeping rounds is off", "offer a first round",
                  "never words"):
        assert words in text, words


# --- the server's own hooks: the day's backup, the shape before a write ------------------------------------------ #
def test_the_first_save_of_the_day_backs_up_and_the_second_does_not():
    _set_up("ja")
    first = pr.new_id()
    pr.save("ja", first, start=START)                      # nothing to copy before the very first round
    day = os.path.join(pr.folder("ja"), "backups", datetime.now().strftime("%Y%m%d"))
    assert not os.path.isdir(day)
    second = pr.new_id()
    pr.save("ja", second, start=START)                     # the day's first write with something kept: copied
    assert os.listdir(day) == [first + ".json"]
    pr.save("ja", second, notes=["が for a new topic"])
    assert os.listdir(day) == [first + ".json"]            # once a day
    assert pr.backup_to("ja", "precompact").endswith(os.path.join("backups", "precompact"))
    assert sorted(os.listdir(os.path.join(pr.folder("ja"), "backups", "precompact"))) == sorted(
        [first + ".json", second + ".json"])


def test_old_dated_backups_go_and_nothing_else_does():
    _set_up("ja")
    pr.save("ja", pr.new_id(), start=START)
    backups = os.path.join(pr.folder("ja"), "backups")
    now = datetime(2026, 12, 13, 9, 0)
    for name in ("20261101", "20261114", "20261113", "precompact", "mine"):
        os.makedirs(os.path.join(backups, name), exist_ok=True)
    pr.backup_today("ja", now=now)
    assert sorted(os.listdir(backups)) == ["20261113", "20261114", "20261213", "mine", "precompact"]   # 30 days kept
    assert len([f for f in os.listdir(pr.folder("ja")) if f.endswith(".json")]) == 1     # the round never goes


def test_a_wrong_shape_is_never_written():
    _set_up("ja")
    pr.set_profile("ja", level="N4")
    before = open(os.path.join(pr.folder("ja"), pr.PROFILE), encoding="utf-8").read()
    assert not pr.profile_shape_ok({"level": 4}) and not pr.profile_shape_ok({"plan": "one line"})
    assert pr.profile_shape_ok({"level": "N4", "later_field": {"x": 1}})
    import app.practice_rounds as module
    real = module.profile_shape_ok
    module.profile_shape_ok = lambda data: False
    try:
        with pytest.raises(ValueError, match="came out of shape"):
            pr.set_profile("ja", level="N3")
    finally:
        module.profile_shape_ok = real
    assert open(os.path.join(pr.folder("ja"), pr.PROFILE), encoding="utf-8").read() == before
