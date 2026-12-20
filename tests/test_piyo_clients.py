"""Piyo in every AI app (2026-12-13): Claude Code's plugin is also Codex's (its manifest, marketplace and skill policy
files; its hook input and rollout transcript read as Claude Code's), and Claude Desktop gets Piyo's commands as MCP
prompts, a skill zip to upload and a setup that points at Settings → Developer → Edit Config. Codex is followed from its
docs (developers.openai.com/plugins/build/plugins, learn.chatgpt.com/docs/hooks): no Codex ran these.

**Why it matters:** a learner on Codex or Claude Desktop gets Piyo's day, commands and answer guard too, and a hook
that misreads another app's transcript must stay silent rather than block or crash.
"""
import json
import os
import zipfile

from app import piyo_hooks as hooks
from app import piyo_skills
from app import practice_rounds as pr
from app.cli import mcp_server
from tests.test_mcp_server import _set_up
from tests.test_piyo_hooks import BRIEF

EXE = (r"C:\Program Files\Surasura\surasura-cli.exe", ["mcp"], {})


def test_the_plugin_is_codexs_too_with_the_same_version_and_learner_only_skills_kept_explicit():
    files = hooks.plugin_files("surasura-cli piyo-hook")
    claude = json.loads(files["piyo/.claude-plugin/plugin.json"])
    codex = json.loads(files["piyo/.codex-plugin/plugin.json"])
    assert codex["name"] == "piyo" and codex["version"] == claude["version"] and codex["skills"] == "./skills/"
    market = json.loads(files[".agents/plugins/marketplace.json"])
    entry = market["plugins"][0]
    assert market["name"] == "surasura" and entry["source"] == {"source": "local", "path": "./piyo"}
    assert entry["policy"]["installation"] == "AVAILABLE"
    for name, (_about, learner_only, _body) in piyo_skills.SKILLS.items():
        policy = files.get(f"piyo/skills/{name}/agents/openai.yaml")
        assert (policy == "policy:\n  allow_implicit_invocation: false\n") if learner_only else policy is None, name
    matcher = json.loads(files["piyo/hooks/hooks.json"])["hooks"]["PreToolUse"][0]["matcher"]
    assert "apply_patch" in matcher.split("|") and "Write" in matcher.split("|")


def _deny(payload):
    text, code = hooks.handle("pre-tool", payload)
    assert code == 0
    return json.loads(text)["hookSpecificOutput"] if text else None


def test_codexs_patch_and_shell_into_piyos_files_are_denied_and_elsewhere_allowed():
    _set_up("ja")
    pr.ensure_folders("ja")
    folder = pr.folder("ja")
    data = os.path.dirname(folder)
    patch = f"*** Begin Patch\n*** Update File: {os.path.join(folder, 'reviews.json')}\n@@\n-a\n+b\n*** End Patch\n"
    assert _deny({"tool_name": "apply_patch", "tool_input": {"input": patch}})["permissionDecision"] == "deny"
    relative = "*** Begin Patch\n*** Add File: practice/sessions/x.md\n+hi\n*** End Patch\n"
    assert _deny({"tool_name": "apply_patch", "tool_input": relative, "cwd": data})          # its input as a string
    other = "*** Begin Patch\n*** Add File: notes.md\n+hi\n*** End Patch\n"
    assert _deny({"tool_name": "apply_patch", "tool_input": {"input": other}, "cwd": data}) is None
    slash = folder.replace("\\", "/")
    assert _deny({"tool_name": "shell", "tool_input": {"command": ["bash", "-lc", f'rm "{slash}/reviews.json"']}})
    assert _deny({"tool_name": "exec_command", "tool_input": {"cmd": f'cat "{slash}/reviews.json"'}}) is None


def _rollout(tmp_path, *items):
    """A Codex rollout: ("start", brief) · ("say", text) · ("save", results); its MCP results wrapped as Codex's."""
    lines, n = [{"type": "session_meta", "payload": {"id": "x"}}], 0
    for kind, value in items:
        n += 1
        if kind == "start":
            lines.append({"type": "response_item", "payload": {"type": "function_call", "call_id": f"c{n}",
                          "name": "mcp__surasura__surasura_practice_start", "arguments": '{"kind": "cloze"}'}})
            lines.append({"type": "response_item", "payload": {"type": "function_call_output", "call_id": f"c{n}",
                          "output": json.dumps({"content": [{"type": "text",
                                                             "text": json.dumps(value, ensure_ascii=False)}]})}})
        elif kind == "save":
            lines.append({"type": "response_item", "payload": {"type": "function_call", "call_id": f"c{n}",
                          "name": "mcp__surasura__surasura_save_round",
                          "arguments": json.dumps({"round_id": BRIEF["round_id"], "results": value})}})
        else:
            lines.append({"type": "response_item", "payload": {"type": "message", "role": "assistant",
                          "content": [{"type": "output_text", "text": value}]}})
        lines.append({"type": "event_msg", "payload": {"type": "token_count"}})
    path = tmp_path / "rollout-2026-12-13T10-00-00-abc.jsonl"
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    return str(path)


def test_the_answer_guard_reads_a_codex_rollout_and_its_last_message(tmp_path):
    tmp = tmp_path
    path = _rollout(tmp, ("start", BRIEF), ("say", "＿＿は危険だが、価値がある。（ヒント：冒険）"))
    assert hooks.piyo_conversation(path)
    assert hooks.open_answers(path) == ["冒険", "議事録"]
    text, _ = hooks.handle("stop", {"transcript_path": path})
    assert "「冒険」" in json.loads(text)["reason"]
    # Codex's own last message wins over the transcript's
    clean = {"transcript_path": path, "last_assistant_message": "＿＿は危険だが、価値がある。何が入る？"}
    assert hooks.handle("stop", clean) == ("", 0)
    saved = _rollout(tmp, ("start", BRIEF), ("save", [{"word": "冒険", "ok": True}]), ("say", "冒険、正解！"))
    assert hooks.open_answers(saved) == ["議事録"]
    junk = tmp / "rollout-junk.jsonl"
    junk.write_text('{"type": "response_item", "payload": "?"}\nnot json\n', encoding="utf-8")
    assert hooks.handle("stop", {"transcript_path": str(junk)}) == ("", 0)


def test_the_day_line_names_codexs_way_to_start(monkeypatch):
    _set_up("ja")
    monkeypatch.setattr(hooks, "_language", lambda: "ja")
    monkeypatch.setattr(pr, "profile", lambda language: {"name": "M", "daily_minutes": 20})
    monkeypatch.setattr(hooks, "_keeps", lambda: True)
    monkeypatch.delenv("PLUGIN_ROOT", raising=False)
    pr.ensure_folders("ja")
    piyo = pr.folder("ja")                          # ADAPT-991 (a): the day line only in Piyo's folder
    assert "/piyo:learn" in hooks.handle("session-start", {"transcript_path": "C:/x/abc.jsonl", "cwd": piyo})[0]
    codex = hooks.handle("session-start", {"transcript_path": "C:/x/.codex/sessions/rollout-1.jsonl",
                                           "cwd": piyo})[0]
    assert "/piyo:learn" not in codex and 'Say "learn with Piyo"' in codex
    monkeypatch.setenv("PLUGIN_ROOT", "C:/plugins/piyo")
    assert "/piyo:learn" not in hooks.handle("session-start", {"cwd": piyo})[0]


def test_codex_and_desktop_setups_add_the_plugin_and_the_skill_when_there_is_a_folder():
    folder = r"C:\Users\x\User Files\piyo-plugin"
    codex = mcp_server.setup_text("codex", EXE, plugin=folder)
    assert 'codex plugin marketplace add "C:\\Users\\x\\User Files\\piyo-plugin"' in codex and "/hooks" in codex
    assert "codex plugin" not in mcp_server.setup_text("codex", EXE)
    desktop = mcp_server.setup_text("claude-desktop", EXE, plugin=folder)
    assert "Settings → Developer → Edit Config" in desktop and "%APPDATA%" not in desktop
    assert os.path.join(folder, hooks.DESKTOP_ZIP) in desktop and "Customize → Skills" in desktop
    assert "Upload a skill" not in mcp_server.setup_text("claude-desktop", EXE)
    for app in ("codex", "claude-desktop"):
        assert mcp_server.setup_text(app, EXE, plugin=folder).rstrip("\n").splitlines()[-1].startswith("Once it's added")


def test_the_desktop_skill_zip_holds_one_piyo_skill_with_every_command_and_is_written_once():
    _set_up("ja")
    path = hooks.write_desktop_skill()
    with zipfile.ZipFile(path) as z:
        assert z.namelist() == ["piyo/SKILL.md"]
        text = z.read("piyo/SKILL.md").decode("utf-8")
    assert text.startswith("---\nname: piyo\n")
    for name, (_about, _only, body) in piyo_skills.SKILLS.items():
        assert f"## {name}" in text and body in text
    stamp = os.path.getmtime(path)
    assert hooks.write_desktop_skill() == path and os.path.getmtime(path) == stamp
    assert os.path.isfile(os.path.join(os.path.dirname(path), hooks.MARKER))


def test_every_piyo_command_is_an_mcp_prompt_for_apps_without_the_plugin():
    from tests.test_mcp_server import _run, _state

    async def calls(client):
        listed = await client.list_prompts()
        got = await client.get_prompt("piyo-review", {"request": "only particles"})
        return listed, got
    listed, got = _run(_state(), calls)
    names = {p.name for p in listed.prompts}
    assert {f"piyo-{n}" for n in piyo_skills.SKILLS if n not in ("learn", "setup")} <= names
    assert {"learn", "setup"} <= names
    text = got.messages[0].content.text
    assert 'surasura_practice_start(kind="review")' in text and "only particles" in text
    review = next(p for p in listed.prompts if p.name == "piyo-review")
    assert [a.name for a in review.arguments] == ["request"] and "Started only" not in review.description


def test_the_ready_guard_reads_the_learners_message_in_a_codex_rollout(tmp_path):
    def rollout(said):
        lines = [{"type": "response_item", "payload": {"type": "message", "role": "assistant",
                  "content": [{"type": "output_text", "text": "Type ready."}]}},
                 {"type": "response_item", "payload": {"type": "message", "role": "user",
                  "content": [{"type": "input_text", "text": said}]}}]
        path = tmp_path / "rollout-2026-12-13T10-00-00-r.jsonl"
        path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
        return str(path)
    def play(path):
        return hooks.handle("pre-tool", {"tool_name": "mcp__surasura__surasura_listening_status",
                                         "transcript_path": path, "tool_input": {"round_id": "r", "play": True}})[0]
    assert play(rollout("ready")) == ""
    assert "deny" in play(rollout("how does this work?"))
