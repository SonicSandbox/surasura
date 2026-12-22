"""One question to the tutor (app/piyo_phone/tutor.py), with a stand-in for Claude Code. What a wrong answer would cost:
Japanese nobody checked shown to the learner as checked, or an answer in a shape the app can't read."""
import json
import os
import sys
import textwrap
import threading
import time

import pytest

from app import piyo_phone
from app.piyo_phone import Refused, tutor

ON = {"piyo_phone": True, "piyo_phone_claude": True}
ASKED = {"helper": "why", "language": "ja", "model": "claude-sonnet-5-6", "system": "Explain.",
         "context": "Right answer: 食べた", "user": "The learner answered: 食べる"}


@pytest.fixture
def asks(tmp_path, monkeypatch):
    """asks(body, settings) -> a Tutor whose Claude Code is a script with check(text, passed) and end(text, error)."""
    monkeypatch.setenv(piyo_phone.PREVIEW, "1")

    def make(body, settings=ON):
        script = tmp_path / "standin.py"
        script.write_text(textwrap.dedent('''
            import json, sys, time
            asked = sys.stdin.buffer.read().decode("utf-8")
            system = open(sys.argv[sys.argv.index("--append-system-prompt-file") + 1], encoding="utf-8").read()
            def say(**event):
                sys.stdout.buffer.write((json.dumps(event) + "\\n").encode()); sys.stdout.flush()
            def check(text, passed=True, mode="chat"):
                say(type="assistant", message={"content": [{"type": "tool_use", "id": text,
                    "name": "mcp__surasura__surasura_check_text", "input": {"text": text}}]})
                say(type="user", message={"content": [{"type": "tool_result", "tool_use_id": text,
                    "content": json.dumps({"pass": passed, "mode": mode})}]})
            def end(text, error=False):
                say(type="result", session_id="s", result=text, is_error=error); sys.exit()
            ''') + textwrap.dedent(body), encoding="utf-8")
        return tutor.Tutor(lambda: settings, program=[sys.executable, str(script)])
    return make


def _refused(found, asked=ASKED):
    with pytest.raises(Refused) as why:
        found.ask(asked)
    return why.value.status


def test_an_answer_comes_with_what_the_phone_sent_as_its_brief(asks):
    found = asks('''
        assert asked == "The learner answered: 食べる" and system.startswith("Explain.") and "食べた" in system
        check("昨日食べた。"); end("It was 昨日: 食べた.")
        ''')
    assert found.ask(ASKED) == {"text": "It was 昨日: 食べた.", "checked": True}


def test_japanese_nobody_checked_is_refused(asks):
    assert _refused(asks('end("It was 昨日.")')) == 502
    assert _refused(asks('check("昨日食べた。", mode="prompt"); end("It was 昨日.")')) == 502      # (shows no answer: no more)
    assert _refused(asks('check("昨日食べた。", False); end("It was 昨日.")')) == 502
    assert asks('end("Use 食べた here.")').ask(ASKED)["checked"]            # (it stood in the question)


@pytest.mark.parametrize("helper,reply,shown", [
    ("judge", '```json\n{"verdict": "close", "line": "Small slip."}\n```', {"verdict": "close", "line": "Small slip."}),
    ("judge", '{"verdict": "right", "line": "x"}', None), ("judge", "Close.", None),
    ("hint", '{"hint": "It is past."}', {"hint": "It is past."}), ("hint", '{"hint": 3}', None),
    ("chat", "Hello", {"text": "Hello"}), ("why", " ", None)])
def test_each_helper_has_its_shape(helper, reply, shown):
    assert tutor.shaped(helper, reply) == shown


def test_what_isnt_a_question_and_what_cant_be_answered(asks, monkeypatch):
    found = asks('end("ok")')
    for wrong in ({"helper": "x"}, {"helper": []}, {"language": "en"}, {"model": "--help"}, {"model": {}}, {"user": ""},
                  {"system": None}, {"context": "x" * 20_001}):
        assert _refused(found, dict(ASKED, **wrong)) == 400
    assert _refused(asks('end("ok")', {"piyo_phone": True})) == 503
    assert _refused(asks('end("usage limit reached", True)')) == 503
    assert _refused(asks('end("broken", True)')) == 502
    monkeypatch.setattr(tutor, "SECONDS", 1)
    assert _refused(asks("time.sleep(30)")) == 504


def _asking(found, got, asked=ASKED):
    thread = threading.Thread(target=lambda: got.append(_refused(found, asked)))
    thread.start()
    while found._run is None or not found._one.locked():
        time.sleep(0.01)
    time.sleep(0.5)
    return thread


def test_a_new_question_ends_the_one_nobody_waits_for_and_a_stop_ends_any(asks):
    found, got = asks("""
        if "食べる" in asked:
            time.sleep(30)
        end("ok")
        """), []
    first = _asking(found, got)
    asked = time.monotonic()
    assert found.ask(dict(ASKED, user="Next?")) == {"text": "ok", "checked": True}
    assert time.monotonic() - asked < 10
    first.join(10)
    second = _asking(found, got)
    found.close()
    second.join(10)
    assert got == [504, 504] and _refused(found) == 503


def test_a_question_asked_as_the_switch_goes_off_never_starts(asks, monkeypatch):
    now = dict(ON)
    found = asks('end("ok")', now)
    turned = tutor.claude_run.Run

    def off(**more):
        now.clear()
        found.stop()                                # (the stop that comes with the switch finds nothing yet)
        return turned(**more)
    monkeypatch.setattr(tutor.claude_run, "Run", off)
    assert _refused(found) == 503
