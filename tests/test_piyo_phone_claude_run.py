"""The learner's Claude Code run for a pack (app/piyo_phone/claude_run.py), with a stand-in program: never the real one.
What a wrong answer would cost: their plan spent by a run nobody can stop, an API key billed, or a tool that reaches
past the work folder."""
import json
import os
import sys
import textwrap
import threading
import time

import pytest

from app.piyo_phone import claude_run


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "2026-11-22-day"
    path.mkdir()
    return str(path)


def _run(tmp_path, body):
    script = tmp_path / "standin.py"
    script.write_text("import json, os, sys, time\nsay = lambda **e: print(json.dumps(e), flush=True)\n"
                      + textwrap.dedent(body), encoding="utf-8")
    return claude_run.Run(program=[sys.executable, str(script)])


def test_a_turn_reads_the_prompt_in_its_folder_and_gives_the_session_and_the_last_words(tmp_path, folder):
    run = _run(tmp_path, """
        prompt = sys.stdin.buffer.read().decode("utf-8")
        open("pack.json", "w", encoding="utf-8").write(prompt)
        print("not json", flush=True)
        say(type="system", session_id="s-1")
        say(type="result", session_id="s-1", result="Done.\\nBye", is_error=False)
        """)
    answer = run.turn("冒険 を", folder, seconds=30)
    assert answer == claude_run.Answer("s-1", "Done. Bye", False, False, False, "Done.\nBye")
    assert open(os.path.join(folder, "pack.json"), encoding="utf-8").read() == "冒険 を"


@pytest.mark.parametrize("words, limit", [("You've hit your session limit · resets 5am", True),
                                          ("Claude usage limit reached.", True), ("Not logged in", False),
                                          ("You're out of time", False)])
def test_the_plan_s_limit_is_told_from_other_failures(tmp_path, folder, words, limit):
    run = _run(tmp_path, f"say(type='result', session_id='s', result={words!r}, is_error=True)")
    answer = run.turn("x", folder, seconds=30)
    assert (answer.text, answer.limit, answer.failed) == (words, limit, True)


def test_a_program_that_only_complains_is_quoted(tmp_path, folder):
    run = _run(tmp_path, "sys.exit(\"error: unknown option '--restricted'\")")
    answer = run.turn("x" * 200_000, folder, seconds=30)
    assert answer.failed and "unknown option" in answer.text


SLEEPER = """
    import subprocess
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdout=sys.stdout)
    open("child", "w").write(str(child.pid))
    say(type="system", session_id="s")
    time.sleep(60)
    """


def _alive(pid):
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import subprocess
    return str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout


@pytest.mark.skipif(sys.platform != "win32", reason="taskkill ends the children")
def test_a_turn_past_its_time_ends_with_what_it_started(tmp_path, folder):
    began = time.monotonic()
    answer = _run(tmp_path, SLEEPER).turn("x", folder, seconds=2)
    assert answer.ended and answer.session == "s" and time.monotonic() - began < 20
    assert not _alive(int(open(os.path.join(folder, "child")).read()))


def test_a_stop_ends_the_turn_and_every_later_one(tmp_path, folder):
    run = _run(tmp_path, SLEEPER)
    got = []
    turn = threading.Thread(target=lambda: got.append(run.turn("x", folder, seconds=60)))
    turn.start()
    end = time.monotonic() + 10
    while not os.path.exists(os.path.join(folder, "child")) and time.monotonic() < end:
        time.sleep(0.05)
    run.stop()
    turn.join(20)
    assert got and got[0].ended
    assert run.turn("x", folder, seconds=60).ended


@pytest.mark.parametrize("last, text", [("say(type='result', session_id='s', result='Done', is_error=False)", "Done"),
                                        ("sys.stderr.write('it broke\\n')", "it broke")])
def test_something_it_leaves_running_never_holds_the_turn(tmp_path, folder, last, text):
    run = _run(tmp_path, f"""
        import subprocess
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(40)"], stdout=sys.stdout)
        {last}
        """)
    began = time.monotonic()
    answer = run.turn("x", folder, seconds=60)
    assert (answer.text, answer.ended) == (text, False) and time.monotonic() - began < 20


def test_it_is_told_what_it_may_do_and_no_key_goes_with_it(folder, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("SURASURA_X", "1")
    args = claude_run.arguments(folder, "s-1")
    assert "--restricted" in args and "--strict-mcp-config" in args and args[-2:] == ["--resume", "s-1"]
    assert args[args.index("--tools") + 1] == "Read,Write,Edit"
    assert "save_round" not in args[args.index("--allowedTools") + 1]
    server = json.load(open(args[args.index("--mcp-config") + 1], encoding="utf-8"))["mcpServers"]["surasura"]
    assert server["args"][-1] == "mcp" and server["env"]["SURASURA_X"] == "1"
    assert server["env"]["PYTHONSAFEPATH"] == "1"
    assert "ANTHROPIC_API_KEY" not in claude_run.environment()
    assert os.listdir(folder) == []                             # (nothing of ours where it reads and writes)
    claude_run.clean(folder)
    assert os.listdir(os.path.dirname(folder)) == [os.path.basename(folder)]


def test_a_run_without_files_gets_none_and_its_own_words_by_file(folder):
    tutor = claude_run.Profile(("check_text",), system="長い" * 20_000, kept=False, model="claude-haiku-5-5")
    args = claude_run.arguments(folder, profile=tutor)
    assert args[args.index("--tools") + 1] == "" and args[args.index("--model") + 1] == "claude-haiku-5-5"
    assert args[args.index("--allowedTools") + 1] == "mcp__surasura__surasura_check_text"
    assert "--no-session-persistence" in args and len(" ".join(args)) < 4000
    assert open(args[args.index("--append-system-prompt-file") + 1], encoding="utf-8").read() == tutor.system
    claude_run.clean(folder)
    assert os.listdir(os.path.dirname(folder)) == [os.path.basename(folder)]
    with pytest.raises(ValueError):
        claude_run.arguments(folder, profile=tutor._replace(model="--help"))


def test_each_tool_used_comes_with_what_it_was_given_and_what_it_told(tmp_path, folder):
    run = _run(tmp_path, """
        use = lambda i, name, **given: say(type="assistant", message={"content": [
            {"type": "text", "text": "x"}, {"type": "tool_use", "id": i, "name": name, "input": given}]})
        got = lambda i, content: say(type="user", message={"content": [
            {"type": "tool_result", "tool_use_id": i, "content": content}]})
        use("1", "mcp__surasura__surasura_check_text", text="雨だ。")
        use("2", "mcp__surasura__surasura_save_round", round_id="r")
        got("2", "Surasura couldn't write it")
        got("1", [{"type": "text", "text": json.dumps({"pass": True})}])
        use("3", "never answered")
        say(type="result", session_id="s", result="ok", is_error=False)
        """)
    assert run.turn("x", folder, seconds=30).calls == (
        ("save_round", {"round_id": "r"}, {}), ("check_text", {"text": "雨だ。"}, {"pass": True}))


def test_half_a_character_from_a_phone_never_holds_a_turn(tmp_path, folder):
    run = _run(tmp_path, """
        say(type="result", session_id="s", result=sys.stdin.buffer.read().decode("utf-8"), is_error=False)
        """)
    assert run.turn("a\ud800b", folder, seconds=10).whole == "a?b"


def test_no_program_is_said(folder, monkeypatch):
    monkeypatch.setattr(claude_run, "find", lambda: None)
    with pytest.raises(FileNotFoundError):
        claude_run.Run().turn("x", folder)
