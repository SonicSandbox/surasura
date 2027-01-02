"""Piyo's Claude Code hooks (app/piyo_hooks.py, PIYO-FLUENT s3, after Fluent's): the leak guard on a cloze round's
real transcript, the guard on Piyo's files, the day's summary, the backups, the plugin Surasura writes, and the CLI
branch. Transcripts are written as Claude Code writes them (JSON lines; tool_use and tool_result blocks).

**Why it matters:** a drill whose answer shows is a spent item that would count as learnt; a direct edit of a round
or the reviews file could cost the learner their history; and a hook that speaks outside Piyo, or fails loudly, would
get in the way of everything else the learner does with Claude Code.
"""
import io
import json
import os
import subprocess
import sys
from datetime import datetime

import pytest

from app import piyo_hooks as hooks
from app import practice_reviews, practice_rounds as pr
from tests.test_mcp_server import _set_up

BRIEF = {"language": "ja", "round": {"words": 2, "role": "friend", "kind": "cloze", "source": "known"},
         "round_words": [{"word": "冒険", "reading": "ぼうけん", "lines": []},
                         {"word": "議事録", "reading": "ぎじろく", "lines": []}], "round_id": "20261213-200000-aaaaaaaa"}


def _transcript(tmp_path, *turns):
    """A transcript: ("start", brief) · ("check", answers) · ("read", text) · ("save", results) · ("say", text) ·
    ("user", text)."""
    lines, n = [], 0
    for kind, value in turns:
        n += 1
        if kind == "start":
            lines.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{n}",
                          "name": "mcp__surasura__surasura_practice_start", "input": {"kind": "cloze"}}]}})
            lines.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{n}",
                          "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}]}})
        elif kind == "check":
            lines.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{n}",
                          "name": "mcp__surasura__surasura_check_text",
                          "input": {"text": "…", "mode": "prompt", "answers": value}}]}})
        elif kind == "read":
            lines.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{n}",
                          "name": "mcp__surasura__surasura_check_text", "input": {"text": value, "mode": "reading"}}]}})
        elif kind == "save":
            lines.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"t{n}",
                          "name": "mcp__surasura__surasura_save_round",
                          "input": {"round_id": BRIEF["round_id"], "results": value}}]}})
        elif kind == "say":
            lines.append({"type": "assistant", "message": {"content": [{"type": "text", "text": value}]}})
        else:
            lines.append({"type": "user", "message": {"content": value}})
    path = tmp_path / "transcript.jsonl"
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    return str(path)


def _stop(path, active=False):
    text, code = hooks.handle("stop", {"transcript_path": path, "stop_hook_active": active})
    assert code == 0
    return json.loads(text) if text else None


def test_stop_blocks_a_cloze_question_that_shows_its_open_answer(tmp_path):
    shown = _transcript(tmp_path, ("start", BRIEF), ("check", ["冒険"]), ("say",
                        "【friend】一行目だよ。\n\n＿＿は危険だが、価値がある。（ヒント：冒険）"))
    block = _stop(shown)
    assert block["decision"] == "block" and "「冒険」" in block["reason"] and "save no result" in block["reason"]
    later = _transcript(tmp_path, ("start", BRIEF), ("say", "＿＿は危険だが、価値がある。\n\n次は議事録の話だよ。"))
    assert "「議事録」" in _stop(later)["reason"]               # a word still to come shows: blocked too


def test_stop_lets_feedback_on_an_answered_item_and_a_clean_question_through(tmp_path):
    clean = _transcript(tmp_path, ("start", BRIEF), ("check", ["冒険"]), ("say", "＿＿は危険だが、価値がある。何が入る？"))
    assert _stop(clean) is None
    after = _transcript(tmp_path, ("start", BRIEF), ("check", ["冒険"]), ("user", "冒険"),
                        ("save", [{"word": "冒険", "ok": True, "score": 9}]), ("check", ["議事録"]),
                        ("say", "✅ 冒険、正解！\n\n会議の＿＿を確認してください。何が入る？"))
    assert _stop(after) is None


def test_stop_keeps_fluents_structure_checks(tmp_path):
    after_prompt = _transcript(tmp_path, ("start", BRIEF), ("say", "## Q1\n\n＿＿は危険だ。\n\n**Type your answer:**\n\n冒険"))
    assert "after the prompt line" in _stop(after_prompt)["reason"]
    key = _transcript(tmp_path, ("start", BRIEF), ("say", "## Q1\n\nAnswer: 冒険\n\n**Type your answer:**"))
    assert "answer line" in _stop(key)["reason"]


def test_stop_is_silent_outside_a_piyo_conversation_and_when_stop_hook_active(tmp_path):
    other = _transcript(tmp_path, ("say", "Here's the fix.\n\nAnswer: 42"))
    assert _stop(other) is None
    shown = _transcript(tmp_path, ("start", BRIEF), ("say", "冒険は危険だ。"))
    assert _stop(shown, active=True) is None
    assert hooks.handle("stop", {}) == ("", 0)


def test_short_answers_are_left_to_the_servers_prompt_check(tmp_path):
    particle = _transcript(tmp_path, ("start", dict(BRIEF, round_words=[])), ("check", ["が", "ga", "あい"]),
                           ("say", "猫＿＿来た。何が入る？"))
    assert _stop(particle) is None
    recognize = dict(BRIEF, round=dict(BRIEF["round"], kind="recognize"))      # the word shows on purpose
    meaning = _transcript(tmp_path, ("start", recognize), ("check", ["adventure"]), ("say", "What does 冒険 mean? An adventure?"))
    assert "adventure" in _stop(meaning)["reason"]


def test_a_chat_rounds_words_are_no_secret(tmp_path):
    chat = _transcript(tmp_path, ("start", dict(BRIEF, round=dict(BRIEF["round"], kind="chat"))),
                       ("say", "【friend】冒険の話をしようよ。"))
    assert _stop(chat) is None


def test_the_prompt_reminder_only_in_a_piyo_conversation(tmp_path):
    assert hooks.handle("prompt", {"transcript_path": _transcript(tmp_path, ("say", "hi"))}) == ("", 0)
    text, _code = hooks.handle("prompt", {"transcript_path": _transcript(tmp_path, ("start", BRIEF))})
    assert text.startswith("[Piyo] If your next message poses an exercise")


def _deny(payload):
    text, code = hooks.handle("pre-tool", payload)
    assert code == 0
    return json.loads(text)["hookSpecificOutput"] if text else None


def test_pre_tool_denies_an_edit_of_a_practice_file_and_a_shell_write_but_not_a_read():
    _set_up("ja")
    pr.ensure_folders("ja")
    folder = pr.folder("ja")
    review = os.path.join(folder, "reviews.json")
    got = _deny({"tool_name": "Edit", "tool_input": {"file_path": review}})
    assert got["permissionDecision"] == "deny" and "surasura_save_round" in got["permissionDecisionReason"]
    assert _deny({"tool_name": "Write", "tool_input": {"file_path": os.path.join(folder, "sessions", "x.md")}})
    assert _deny({"tool_name": "Write", "tool_input": {"file_path": os.path.join(os.path.dirname(folder), "x.md")}}) is None
    slash = folder.replace("\\", "/")
    for command in (f'rm "{slash}/reviews.json"', f"sed -i 's/a/b/' '{slash}/profile.json'",
                    f'echo {{}} > "{slash}/reviews.json"', f'Remove-Item "{folder}\\reviews.json"',
                    f'Set-Content -Path "{folder}\\profile.json" -Value x'):
        assert _deny({"tool_name": "Bash", "tool_input": {"command": command}}), command
    for command in (f'cat "{slash}/reviews.json"', f'ls "{slash}"', f'cat "{slash}/reviews.json" > /tmp/copy.json',
                    f'Get-Content "{folder}\\profile.json"', "rm -rf build/"):
        assert _deny({"tool_name": "Bash", "tool_input": {"command": command}}) is None, command


def test_pre_tool_is_silent_when_piyo_has_no_folder_yet():
    assert hooks.handle("pre-tool", {"tool_name": "Write", "tool_input": {"file_path": "x"}}) == ("", 0)


def test_session_start_says_streak_and_reviews_due_or_offers_setup(monkeypatch):
    _set_up("ja")
    pr.ensure_folders("ja")
    monkeypatch.setattr(hooks, "_language", lambda: "ja")
    monkeypatch.setattr(hooks, "_keeps", lambda: True)
    text, _ = hooks.handle("session-start", {"cwd": pr.folder("ja")})
    assert "isn't set up yet" in text
    pr.set_profile("ja", name="Sora", daily_minutes=30)
    round_id = pr.new_id()
    pr.save("ja", round_id, start={"round": {"kind": "cloze", "role": "friend"}, "words": []})
    pr.save("ja", round_id, results=[{"word": "Q1", "ok": False, "category": "particles", "pattern": "は vs が"}])
    from tests.test_mcp_piyo_reviews import _due_now
    _due_now()
    text, _ = hooks.handle("session-start", {"cwd": pr.folder("ja")})
    assert text.startswith("[Piyo] Welcome back, Sora: 🔥 1 days in a row") and "/30 min today" in text
    assert "1 review due" in text and "learn with Piyo" in text


def test_pre_compact_and_session_end_back_up():
    _set_up("ja")
    pr.save("ja", pr.new_id(), start={"round": {"kind": "chat"}, "words": []})
    text, _ = hooks.handle("pre-compact", {"cwd": pr.folder("ja")})
    copies = [n for n in os.listdir(os.path.join(pr.folder("ja"), "backups")) if n.startswith("precompact-")]
    assert "backed up" in text and len(copies) == 1
    assert os.listdir(os.path.join(pr.folder("ja"), "backups", copies[0]))
    hooks.handle("session-end", {"cwd": os.path.join(pr.folder("ja"), "sessions")})     # a folder inside it counts
    assert os.path.isdir(os.path.join(pr.folder("ja"), "backups", datetime.now().strftime("%Y%m%d")))


def test_the_day_the_report_and_the_backups_stay_in_piyos_folder(monkeypatch, tmp_path):
    """ADAPT-991 (a): the plugin's hooks are Piyo's, not every Claude Code session's on the PC. A session opened in
    another project, or one whose cwd isn't given, gets no day line, writes no weekly report and makes no backup;
    the same session opened in Piyo's folder (a language's practice/) gets all three."""
    from app import practice_insights
    _set_up("ja")
    monkeypatch.setattr(hooks, "_language", lambda: "ja")
    monkeypatch.setattr(hooks, "_keeps", lambda: True)
    pr.set_profile("ja", name="Sora", daily_minutes=30)
    pr.save("ja", pr.new_id(), start={"round": {"kind": "chat"}, "words": []})
    backups, sessions = (os.path.join(pr.folder("ja"), sub) for sub in ("backups", "sessions"))
    import shutil
    shutil.rmtree(os.path.join(backups, datetime.now().strftime("%Y%m%d")))    # the save's own: session-end's again
    before = sorted(os.listdir(backups))
    elsewhere = tmp_path / "another-project"
    elsewhere.mkdir()
    for payload in ({}, {"cwd": str(elsewhere)}, {"cwd": os.path.dirname(pr.folder("ja"))}):
        assert hooks.handle("session-start", payload) == ("", 0), payload
        assert hooks.handle("pre-compact", payload) == ("", 0), payload
        assert hooks.handle("session-end", payload) == ("", 0), payload
    assert sorted(os.listdir(backups)) == before
    assert not os.path.exists(os.path.join(sessions, practice_insights.CHECKED))     # no weekly report looked at
    text, _ = hooks.handle("session-start", {"cwd": pr.folder("ja")})
    assert text.startswith("[Piyo] Welcome back, Sora")
    assert os.path.exists(os.path.join(sessions, practice_insights.CHECKED))
    assert "backed up" in hooks.handle("pre-compact", {"cwd": pr.folder("ja")})[0]
    hooks.handle("session-end", {"cwd": pr.folder("ja")})
    assert os.path.isdir(os.path.join(backups, datetime.now().strftime("%Y%m%d")))


def test_the_deny_reason_names_piyos_folder_never_its_full_path():
    """ADAPT-991 (b): the reason goes to the AI; the full path holds the learner's account name."""
    _set_up("ja")
    pr.ensure_folders("ja")
    folder = pr.folder("ja")
    for tool in ({"tool_name": "Write", "tool_input": {"file_path": os.path.join(folder, "profile.json")}},
                 {"tool_name": "Bash", "tool_input": {"command": f'rm "{folder}/reviews.json"'}}):
        reason = _deny(tool)["permissionDecisionReason"]
        assert "practice/" in reason and os.path.dirname(folder) not in reason, reason


def test_the_plugin_is_written_into_surasuras_own_data_folder_never_user_files():
    """ADAPT-991 (d): User Files is the learner's data; the plugin is this install's own (it names its program)."""
    from app import path_utils
    _set_up("ja")
    root = hooks.write_plugin((r"C:\Program Files\Surasura\surasura-cli.exe", ["mcp"], {}))
    assert root == hooks.plugin_folder() == os.path.join(path_utils.get_local_data_path(), hooks.PLUGIN)
    assert os.path.isfile(os.path.join(root, "piyo", "hooks", "hooks.json"))
    assert not os.path.exists(os.path.join(path_utils.get_user_files_path(), hooks.PLUGIN))
    assert hooks.write_desktop_skill() == os.path.join(root, hooks.DESKTOP_ZIP)


def test_a_failing_hook_is_silent_and_never_stops_the_ai(monkeypatch):
    def boom(_payload):
        raise RuntimeError("settings.json mid-save")
    monkeypatch.setitem(hooks.HANDLERS, "session-start", boom)
    assert hooks.handle("session-start", {}) == ("", 0)
    assert hooks.handle("nope", {}) == ("", 2)


def test_the_plugin_is_written_once_with_this_installs_cli_and_kept_when_not_ours():
    _set_up("ja")
    command = (r"C:\Program Files\Surasura\surasura-cli.exe", ["mcp"], {})
    root = hooks.write_plugin(command)
    files = json.load(open(os.path.join(root, "piyo", "hooks", "hooks.json"), encoding="utf-8"))["hooks"]
    assert set(files) == {"SessionStart", "UserPromptSubmit", "Stop", "PreToolUse", "PreCompact", "SessionEnd"}
    assert files["Stop"][0]["hooks"][0]["command"] == '"C:/Program Files/Surasura/surasura-cli.exe" piyo-hook stop'
    assert "Write|Edit" in files["PreToolUse"][0]["matcher"]
    market = json.load(open(os.path.join(root, ".claude-plugin", "marketplace.json"), encoding="utf-8"))
    assert market["name"] == "surasura" and market["plugins"][0]["name"] == "piyo"
    stamp = os.path.getmtime(os.path.join(root, "piyo", "hooks", "hooks.json"))
    hooks.write_plugin(command)
    assert os.path.getmtime(os.path.join(root, "piyo", "hooks", "hooks.json")) == stamp     # unchanged: not written
    os.remove(os.path.join(root, hooks.MARKER))
    assert hooks.write_plugin((r"D:\Other\surasura-cli.exe", ["mcp"], {})) is None             # not ours any more
    assert "Program Files" in open(os.path.join(root, "piyo", "hooks", "hooks.json"), encoding="utf-8").read()
    source = hooks.hook_command((sys.executable, ["-m", "app.cli", "mcp"], {"PYTHONPATH": r"C:\src\surasura"}))
    assert source.startswith('PYTHONPATH="C:/src/surasura" "') and source.endswith('" -m app.cli piyo-hook')


def test_the_claude_code_setup_adds_the_plugin_step_only_with_a_plugin_folder():
    """ADAPT-991 (a): the plugin goes into Piyo's folder only (project scope), never every project on the PC."""
    from app.cli import mcp_server
    command = (r"C:\Program Files\Surasura\surasura-cli.exe", ["mcp"], {})
    assert "claude plugin" not in mcp_server.setup_text("claude-code", command)
    plugin = r"C:\Users\sora\AppData\Local\Houseki\Surasura\k\piyo-plugin"   # no space: quoted all the same (bash)
    piyo = r"C:\Users\sora\User Files\ja\practice"
    assert "claude plugin" not in mcp_server.setup_text("claude-code", command, plugin=plugin)     # no folder to go in
    text = mcp_server.setup_text("claude-code", command, plugin=plugin, piyo=piyo)
    assert f'claude plugin marketplace add "{plugin}"' in text
    assert f'cd "{piyo}" && claude plugin install piyo@surasura --scope project' in text
    assert "claude plugin install piyo@surasura\n" not in text                     # user scope: every project
    assert piyo in text.splitlines()[-1]                                             # where to open Claude Code
    assert text.rstrip("\n").splitlines()[-1].startswith("Once it's added")


def test_cli_piyo_hook_reads_stdin_and_never_opens_the_json_channel(project_root, tmp_path):
    path = _transcript(tmp_path, ("start", BRIEF), ("say", "冒険は危険だ。"))
    run = subprocess.run([sys.executable, "-m", "app.cli", "piyo-hook", "stop"], cwd=str(project_root),
                         input=json.dumps({"transcript_path": path}).encode("utf-8"), capture_output=True, timeout=60)
    assert run.returncode == 0
    answer = json.loads(run.stdout.decode("utf-8"))
    assert answer["decision"] == "block" and "冒険" in answer["reason"]
    out = io.StringIO()
    assert hooks.main(["stop"], stdin=io.StringIO(""), stdout=out) == 0 and out.getvalue() == ""
    assert hooks.main(["sideways"], stdin=io.StringIO("{}"), stdout=out) == 2


# --- after the whole-branch review (2026-12-13) ------------------------------------------------------------------ #
def test_a_mix_warm_up_that_names_its_word_is_not_blocked(tmp_path):
    mix = dict(BRIEF, round=dict(BRIEF["round"], kind="workout"))
    assert _stop(_transcript(tmp_path, ("start", mix), ("say", "Warm-up: 冒険 はどういう意味?"))) is None


def test_two_bold_lines_in_feedback_are_not_blocked_when_no_exercise_is_open(tmp_path):
    done = _transcript(tmp_path, ("start", BRIEF), ("save", [{"word": "冒険", "ok": True}, {"word": "議事録", "ok": True}]),
                       ("say", "**Write this down:** great round.\n\n**Write tomorrow:** a diary entry."))
    assert _stop(done) is None


def test_pre_tool_denies_a_copy_in_and_allows_unrelated_writes_beside_a_read():
    _set_up("ja")
    pr.ensure_folders("ja")
    slash = pr.folder("ja").replace("\\", "/")
    for command in (f'cp old.json "{slash}/20261201-000000-aaaaaaaa.json"',
                    f'Copy-Item x.json "{pr.folder("ja")}\\reviews.json"', f'del "{pr.folder("ja")}\\reviews.json"'):
        assert _deny({"tool_name": "Bash", "tool_input": {"command": command}}), command
    for command in (f'ls "{slash}" && rm build.log', f'grep ac "{slash}/reviews.json"',
                    f'cat "{slash}/profile.json" | grep sc'):
        assert _deny({"tool_name": "Bash", "tool_input": {"command": command}}) is None, command


def test_precompact_keeps_the_newest_five_copies(monkeypatch):
    _set_up("ja")
    pr.save("ja", pr.new_id(), start={"round": {"kind": "chat"}, "words": []})
    backups = os.path.join(pr.folder("ja"), "backups")
    for n in range(7):
        os.makedirs(os.path.join(backups, f"precompact-20261201-00000{n}"))
    hooks.handle("pre-compact", {"cwd": pr.folder("ja")})
    kept = sorted(n for n in os.listdir(backups) if n.startswith("precompact-"))
    assert len(kept) == 5 and kept[0] == "precompact-20261201-000003"


def _play(path, play=True, name="mcp__surasura__surasura_listening_status"):
    return _deny({"tool_name": name, "transcript_path": path, "tool_input": {"round_id": "r1", "play": play}})


def test_the_player_opens_only_once_the_learner_has_typed_ready(tmp_path):
    """The instructions come first and the audio only when the learner says so (the learner's report, 2026-12-13:
    the audio started while the instructions were still on screen)."""
    asked = _transcript(tmp_path, ("user", "/piyo:listening"), ("say", "Type each line as you hear it. Type ready."))
    got = _play(asked)
    assert got["permissionDecision"] == "deny" and "ready" in got["permissionDecisionReason"]
    assert _play(asked, play=False) is None                       # asking how it's coming along is fine
    assert _deny({"tool_name": "mcp__surasura__surasura_listening_round", "transcript_path": asked,
                  "tool_input": {"lines": ["x"]}}) is None
    for said in ("ready", "Ready!", "I'm ready.", "redo", "Klar", "準備OK", "準備できた！", "好了", "准备好了", "レディ"):
        assert _play(_transcript(tmp_path, ("say", "Type ready."), ("user", said))) is None, said
    for said in ("what do I do?", "not ready yet", "ready? what's that"):
        assert _play(_transcript(tmp_path, ("say", "Type ready."), ("user", said))), said
    # its polling after ready (tool results are no learner message), in blocks as Claude Code writes them
    blocks = _transcript(tmp_path, ("user", [{"type": "text", "text": "ready"}]), ("say", "Starting it."),
                         ("check", ["x"]))
    assert _play(blocks) is None
    assert _play(_transcript(tmp_path, ("user", "ready"), ("user", "wait, again?"))) is not None


def test_the_ready_guard_is_in_the_plugins_pre_tool_matcher():
    import re
    matcher = json.loads(hooks.plugin_files("x")["piyo/hooks/hooks.json"])["hooks"]["PreToolUse"][0]["matcher"]
    assert re.fullmatch(matcher, "mcp__surasura__surasura_listening_status")
    assert re.fullmatch(matcher, "mcp__plugin_x_surasura__surasura_listening_status")
    assert re.fullmatch(matcher, "Write") and not re.fullmatch(matcher, "mcp__surasura__surasura_save_round")


def _speak(path, name="mcp__irodori__speak"):
    return _deny({"tool_name": name, "transcript_path": path, "tool_input": {"text": "夜の遠吠え。…"}})


def test_a_reading_read_aloud_waits_for_ready_too(tmp_path):
    """A reading round heard through the AI's own voice tool: the round's description first, the voice once the learner
    has typed ready (the learner's report, 2026-12-18: Irodori read the story before they could type ready)."""
    story = _transcript(tmp_path, ("user", "Kör hörförståelse"), ("start", BRIEF), ("read", "夜の遠吠え…"))
    for name in ("mcp__irodori__speak", "mcp__irodori__open_reader", "mcp__plugin_x_tts__say"):
        got = _speak(story, name)
        assert got["permissionDecision"] == "deny" and "ready" in got["permissionDecisionReason"], name
    assert _speak(_transcript(tmp_path, ("user", "Kör hörförståelse"), ("read", "夜の遠吠え…"))) is not None
    # once they've typed ready, and any later turn (hear it again, read me this line) is theirs to ask
    assert _speak(_transcript(tmp_path, ("start", BRIEF), ("read", "…"), ("say", "Type ready."),
                              ("user", "ready"))) is None
    assert _speak(_transcript(tmp_path, ("start", BRIEF), ("read", "…"), ("say", "Q1"),
                              ("user", "can you read it again?"))) is None
    assert _speak(_transcript(tmp_path, ("user", "read this aloud: 猫"))) is None
    # other tools of the turn are left alone
    assert _deny({"tool_name": "mcp__irodori__list_voices", "transcript_path": story, "tool_input": {}}) is None


def test_voices_written_to_files_pass_in_the_turn_that_set_up_a_round(tmp_path):
    """A voice written to a file (`play` false: the phone's packs, made on the PC) is heard by no one now, so it needs
    no ready; voicing aloud, the reader window and Surasura's own player still wait for it."""
    story = _transcript(tmp_path, ("user", "Bygg dagens paket"), ("start", BRIEF), ("read", "夜の遠吠え…"))

    def speak(name, given):
        return _deny({"tool_name": name, "transcript_path": story, "tool_input": given})
    for quiet in (False, "false", "False"):
        assert speak("mcp__irodori__speak", {"text": "夜の遠吠え。", "play": quiet}) is None, quiet
    for loud in ({"text": "夜の遠吠え。"}, {"text": "夜の遠吠え。", "play": True}, {"text": "…", "play": "true"}):
        assert speak("mcp__irodori__speak", loud)["permissionDecision"] == "deny", loud
    assert speak("mcp__irodori__open_reader", {"text": "…", "play": False})["permissionDecision"] == "deny"


def test_the_voice_guard_is_in_the_plugins_pre_tool_matcher():
    import re
    matcher = json.loads(hooks.plugin_files("x")["piyo/hooks/hooks.json"])["hooks"]["PreToolUse"][0]["matcher"]
    for name in ("mcp__irodori__speak", "mcp__irodori__open_reader", "mcp__tts__say", "mcp__x__read_aloud"):
        assert re.fullmatch(matcher, name), name
    assert not re.fullmatch(matcher, "mcp__irodori__list_voices")


def test_a_reading_read_aloud_asks_for_ready_and_then_says_one_short_line():
    from app.cli import mcp_server
    rule = mcp_server.READING_QUESTIONS[mcp_server.READING_QUESTIONS.index("Read aloud"):]
    assert "type ready" in rule and "voicing nothing" in rule
    assert rule.index("type ready") < rule.index("voice it") < rule.index("one short line")


def test_a_dictations_rules_ask_for_ready_before_the_player_opens():
    from app.cli import mcp_server
    rules = " ".join(mcp_server.dictation_rules("friend", ["冒険"]))
    assert "type ready" in rules and "never open the player in that reply" in rules
    assert rules.index("type ready") < rules.index("play=true")
    assert "type ready" in mcp_server.NEXT[mcp_server.DICTATION]
