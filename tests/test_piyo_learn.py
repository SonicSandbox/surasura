"""Fluent's commands in Piyo (PIYO-FLUENT s4): the day screen's fixed status and menu (/piyo:learn), a skill per
practice (/piyo:writing…) in the plugin Surasura writes, the session-complete close, and the feedback's retype and
difficulty steps. Real Japanese rounds; Anki stands in through `anki_words`, never the learner's own.

**Why it matters:** the learner opens the same screen every day and picks from the same menu; a skill that names a
tool Surasura doesn't have, or starts a 20-minute session by itself, breaks the day.
"""
import json
import re
from datetime import datetime, timedelta

import pytest

from app import piyo_hooks, piyo_skills, practice_rounds as pr
from app.cli import mcp_server
from tests.test_mcp_server import _data, _run
from tests.test_piyo_today import _kept, _round, _today

pytest.importorskip("mcp")

MISS = {"word": "Q1", "ok": False, "category": "particles", "severity": "yellow", "score": 5}
HIT = {"word": "Q2", "ok": True, "score": 9}


def test_the_menu_is_fixed_and_says_what_wasnt_practised_lately(monkeypatch):
    state = _kept()
    pr.set_profile("ja", name="Mattias", level="N3", target_level="N1", daily_minutes=30)
    _round("write", datetime.now() - timedelta(days=5), results=[HIT])
    _round("chat", datetime.now() - timedelta(minutes=40), results=[HIT, MISS])
    got = _data(_today(state, monkeypatch))
    menu = {row["key"]: row for row in got["menu"]}
    assert [row["n"] for row in got["menu"]] == list(range(1, 8))
    assert list(menu) == ["writing", "conversation", "words", "reading", "listening", "review", "surprise"]
    assert menu["writing"]["since"] == (datetime.now() - timedelta(days=5)).date().isoformat()
    assert "since" not in menu["conversation"]                      # practised today
    assert menu["reading"]["since"] == "never" and "since" not in menu["surprise"]
    assert menu["review"]["due"] == got["reviews_due"]
    status = got["status"]
    assert status["streak"] == 1 and status["level"] == "N3" and status["target_level"] == "N1"
    assert status["accuracy"] == 67 and status["daily_minutes"] == 30
    assert status["focus"]["what"] == "particles"
    assert "type a number or a name" in got["how_to_use"]


def test_an_eased_pattern_is_named_for_praise():
    now = datetime.now()
    _kept()
    for days in (8, 9, 10):                                         # three the week before, one this week
        _round("cloze", now - timedelta(days=days), results=[MISS])
    _round("cloze", now - timedelta(days=1), results=[MISS])
    seen = pr.progress("ja", now=now)
    assert seen["patterns"][0]["fewer_lately"] is True
    assert seen["skills_last"]["recognition"] == (now - timedelta(days=1)).date().isoformat()
    status = mcp_server.today_status({}, seen, 0, None)
    assert status["eased"] == ["particles"]


def test_a_round_done_says_how_to_close_with_its_answers():
    state = _kept()
    round_id = _round("cloze", datetime.now() - timedelta(minutes=15))
    got = _data(_run(state, lambda client: client.call_tool("surasura_save_round", {
        "round_id": round_id, "results": [HIT, MISS], "done": True, "summary": "cloze on particles",
        "strengths": ["readings"], "focus_next": ["は vs が"]})))
    assert got["ended"] is True and got["answers"] == {"right": 1, "of": 2}
    assert "session complete" in got["how_to_close"] and got["streak"] >= 1


def test_feedback_asks_for_a_retype_and_steps_the_difficulty():
    text = mcp_server.feedback_rule("ja")
    assert "type the corrected version" in text and "under half" in text and "over 70%" in text


def _tools():
    state = _kept()
    got = _run(state, lambda client: client.list_tools())
    return {tool.name for tool in got.tools}


def test_every_skill_names_only_tools_surasura_has_and_only_progress_starts_by_itself():
    tools = _tools()
    for name in piyo_skills.SKILLS:
        text = piyo_skills.skill_text(name)
        head = text.split("---")[1]
        assert f"name: {name}" in head
        about = re.search(r"^description: (.*)$", head, re.M).group(1)
        assert json.loads(about)                                    # a quoted string: YAML reads it whole
        assert ("disable-model-invocation: true" in head) == (name != "progress")
        for tool in re.findall(r"surasura_\w+", text):
            assert tool in tools, (name, tool)


def test_the_plugin_carries_the_skills_and_a_version_that_follows_them(monkeypatch):
    files = piyo_hooks.plugin_files("surasura-cli piyo-hook")
    assert "piyo/skills/learn/SKILL.md" in files and "piyo/skills/progress/SKILL.md" in files
    version = json.loads(files["piyo/.claude-plugin/plugin.json"])["version"]
    assert version == json.loads(piyo_hooks.plugin_files("surasura-cli piyo-hook")["piyo/.claude-plugin/plugin.json"])["version"]
    monkeypatch.setitem(piyo_skills.SKILLS, "learn", ("changed", True, "changed"))
    changed = json.loads(piyo_hooks.plugin_files("surasura-cli piyo-hook")["piyo/.claude-plugin/plugin.json"])
    assert changed["version"] != version


def test_a_chat_a_reading_and_a_writing_task_are_run_as_fluents_are(monkeypatch):
    state = _kept()

    def rules(kind):
        got = _data(_run(state, lambda client: client.call_tool("surasura_practice_start", {"kind": kind, "words": 2, "source": "soon"})))
        return " ".join(got["rules"])
    chat, reading, write = rules("chat"), rules("reading"), rules("write")
    assert "getting the message across first" in chat and "role-play" in chat
    assert "true-or-false" in reading and "quote the line" in reading
    assert "Scenario, Task and Requirements" in write and "offer a rewrite" in write
