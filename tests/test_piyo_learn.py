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
from tests.test_piyo_today import _kept, _noon, _round, _today

pytest.importorskip("mcp")

MISS = {"word": "Q1", "ok": False, "category": "particles", "severity": "yellow", "score": 5}
HIT = {"word": "Q2", "ok": True, "score": 9}


def test_the_day_screen_is_fluents_word_for_word_and_says_what_wasnt_practised_lately(monkeypatch):
    state = _kept()
    now = _noon(monkeypatch)                    # a round "40 minutes ago" is today's, its answers too (PIYO-DATE)
    pr.set_profile("ja", name="Sora", level="N3", target_level="N1", daily_minutes=30)
    _round("write", now - timedelta(days=5), results=[HIT])
    _round("chat", now - timedelta(minutes=40), results=[HIT, MISS])
    got = _data(_today(state, monkeypatch))
    menu = {row["key"]: row for row in got["menu"]}
    assert list(menu) == ["writing", "speaking", "vocabulary", "reading", "review", "surprise", "listening"]
    assert menu["surprise"]["call"] == 'surasura_practice_start(kind="workout")'
    screen = got["screen"]
    assert "Soraさん！ 👋" in screen.splitlines()[0]
    for line in ("**Today's Status:**", "- 🔥 Streak: 1 day", f"- 📚 Review items due: {got['reviews_due']}",
                 "- 🎯 Focus area: particles", "- ⭐ Level: N3 → N1 (67% right lately)",
                 "**What would you like to practice today?**", "2. 🗣️ Speaking (typed conversation)",
                 "3. 📖 Vocabulary (flashcard drills) — not practised yet",
                 f"5. 🔄 Spaced Review (today's {got['reviews_due']} due items)", "6. 🎲 Surprise me! (adaptive mix)",
                 "**Type a number or skill name:**"):
        assert line in screen.splitlines(), line
    five_days = (now - timedelta(days=5)).strftime("%m/%d")
    assert f"1. 📝 Writing (emails, letters, forms) — you haven't practised it since {five_days}" in screen
    assert _data(_today(state, monkeypatch))["screen"] == screen            # the same every time
    assert "exactly as it is" in got["how_to_use"]


def test_an_eased_pattern_is_named_for_praise(monkeypatch):
    _kept()
    now = _noon(monkeypatch)                    # yesterday's round's answers are yesterday's too (PIYO-DATE)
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
    assert got["close_screen"].startswith("## 📚 Vocabulary Session Complete!") and got["streak"] >= 1
    assert "close_screen" in got["how_to_close"]


def test_each_kind_lays_its_round_out_on_fluents_screens(monkeypatch):
    state = _kept()

    def brief(kind):
        return _data(_run(state, lambda client: client.call_tool("surasura_practice_start", {
            "kind": kind, "words": 2, "source": "soon"})))
    assert brief("chat")["screens"]["opening"].startswith("# 🗣️ Japanese Speaking Practice")
    assert brief("reading")["screens"]["summary"].startswith("## 📊 Reading Session Complete!")
    assert brief("write")["screens"]["item"].startswith("## ✍️ Writing Exercise")
    cloze = brief("cloze")["screens"]
    assert "**Complete the sentence:**" in cloze["cloze"] and "recognize" not in cloze
    assert "Lay the round out on these `screens`" in " ".join(brief("cloze")["rules"])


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


def test_the_greeting_is_in_chinese_for_chinese():
    from app import piyo_screens
    morning = datetime(2026, 1, 5, 8, 0)
    assert piyo_screens.greeting("zh", "Sora", morning) == "早上好，Sora！"
    assert piyo_screens.greeting("ja", "Sora", morning) == "おはよう、Soraさん！"
    assert "Chinese Speaking Practice" in piyo_screens.screens("chat", "zh")["opening"]


def test_no_ai_voice_means_no_listening_on_the_menu_or_in_the_plan(monkeypatch):
    """A build without the AI voice (Piyo learning, 2026-12-13: a local build has no modules/irodori): the day screen
    says why Listening isn't there, its menu entry has no call, and the plan suggests no listening step."""
    from app import listening
    monkeypatch.setattr(listening, "why_not", lambda *_a, **_k: listening.NO_VOICE)
    state = _kept()
    pr.set_profile("ja", name="Sora", level="N3", target_level="N1", daily_minutes=30)
    got = _data(_today(state, monkeypatch, voice=False))
    row = {r["key"]: r for r in got["menu"]}["listening"]
    assert row["call"] is None and row["unavailable"] == listening.NO_VOICE
    assert "7. 🎧 Listening (type what Surasura says) — not available: " + listening.NO_VOICE in got["screen"]
    assert "listening" not in [s["step"] for s in got["suggest"]]


def test_a_sessions_missed_words_come_back_in_piyos_reviews_never_said_to_be_anki():
    # the user (2026-12-19): Piyo said "Need more practice: … Anki brings them back", meaning its own reviews. Piyo's
    # reviews bring a miss's mistake back (practice_reviews); Anki's schedule is Anki's, and Piyo can't see it
    from app import piyo_screens
    screens = [text for table in (piyo_screens.WRITING, piyo_screens.SPEAKING, piyo_screens.READING,
                                  piyo_screens.VOCABULARY, piyo_screens.REVIEW, piyo_screens.MIX)
               for text in table.values()]
    assert not [t for t in screens if re.search(r"Anki (brings|will bring|takes|shows)", t)]
    assert "your reviews bring" in piyo_screens.VOCABULARY["summary"]
