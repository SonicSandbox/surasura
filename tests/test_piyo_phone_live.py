"""A round played live from the phone (app/piyo_phone/live.py), with a stand-in for Claude Code and for the voice. What
a wrong answer would cost: a round the learner played that isn't kept, or one they never answered counted as practice."""
import json
import os
import sys
import textwrap
import threading
import time
from datetime import datetime, timedelta

import pytest

from app import piyo_phone
from app import practice_rounds as pr
from app.piyo_phone import Refused, live, voices
from tests.test_piyo_phone_prepare import FakeVoice

ON = {"piyo_phone": True, "piyo_phone_claude": True, "target_language": "ja"}
ASKED = {"kind": "chat", "source": "known", "words": 2, "role": "friend"}
WORDS = [{"word": "傘", "reading": "カサ", "lines": []}]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HEAD = '''
import json, os, sys, time
asked = sys.stdin.buffer.read().decode("utf-8")
resumed = "--resume" in sys.argv
closing = asked.startswith("The learner has finished")
with open(LOG, "a", encoding="utf-8") as f:
    f.write(json.dumps([asked, resumed, os.path.basename(os.getcwd())]) + "\\n")
def say(**event):
    sys.stdout.buffer.write((json.dumps(event) + "\\n").encode()); sys.stdout.flush()
def used(name, given, told):
    say(type="assistant", message={"content": [{"type": "tool_use", "id": name, "name": "mcp__surasura__surasura_" + name,
                                               "input": given}]})
    say(type="user", message={"content": [{"type": "tool_result", "tool_use_id": name, "content": json.dumps(told)}]})
def end(text, error=False):
    say(type="result", session_id="s", result=text, is_error=error); sys.exit()
def start():
    used("practice_start", {}, {"round_id": ID, "round": {"kind": "chat", "words": 2}, "round_words": WORDS})
'''
PLAIN = """
    if not resumed:
        start()
        end("【friend】雨だね。\\nIt rains.")
    end("うん、傘ある？")
    """


class Clock:
    now = None

    def __call__(self):
        return self.now


@pytest.fixture
def played(tmp_path, monkeypatch):
    """played(*bodies, **settings) -> a Live whose Claude Code is a script; .id its practice round, .asked() its turns."""
    monkeypatch.setenv(piyo_phone.PREVIEW, "1")
    monkeypatch.setattr(voices, "usable", lambda _line: None)
    monkeypatch.setattr(voices, "Voice", FakeVoice)
    monkeypatch.setattr(voices, "to_mp3", lambda wav, path: open(path, "wb").write(b"mp3" + wav))
    FakeVoice.said, FakeVoice.faults = [], 0
    log, script, kept = tmp_path / "asked.txt", tmp_path / "standin.py", []

    def make(*bodies, **settings):
        round_id = pr.new_id()
        script.write_text(f"LOG, ID, WORDS, ROOT = {str(log)!r}, {round_id!r}, {WORDS!r}, {ROOT!r}\n" + HEAD + "".join(map(textwrap.dedent, bodies)),
                          encoding="utf-8")
        clock = Clock()
        clock.now = datetime.now()
        now = dict(ON, **settings)
        found = live.Live(lambda: now, program=[sys.executable, str(script)], now=clock)
        found.id, found.clock, found.settings = round_id, clock, now
        found.asked = lambda: [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        kept.append(found)
        return found
    yield make
    for found in kept:
        found.close()


def _closed(found, seconds=20):
    until = time.monotonic() + seconds
    while any(not r.closed for r in found._rounds.values()) and time.monotonic() < until:
        time.sleep(0.02)
    assert all(r.closed for r in found._rounds.values())


def _until(test, seconds=15):
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "it never came"
        time.sleep(0.02)


def _saved(found):
    return pr._read(pr._path("ja", found.id), "ja")


def test_a_round_goes_on_in_one_session_is_read_aloud_and_kept_from_its_first_turn(played):
    found = played(PLAIN)
    first = found.start(ASKED)
    (friend, english) = first["messages"]
    assert friend["text"] == "【friend】雨だね。" and english == {"text": "It rains.", "audio": None}
    assert open(found.audio(friend["audio"]), "rb").read() == b"mp3wav" and FakeVoice.said == ["雨だね。"]
    assert [w["word"] for w in _saved(found)["words"]] == ["傘"]       # (Claude never saved it)
    second = found.say(first["session"], "うん、雨だね")
    assert second["session"] == first["session"] and second["messages"][0]["text"] == "うん、傘ある？"
    (start, said) = found.asked()
    assert 'kind="chat"' in start[0] and 'role="friend"' in start[0] and not start[1]
    assert said == ["うん、雨だね", True, start[2]]


def test_the_learners_own_words_said_back_are_not_read_aloud(played):
    found = played("""
        if not resumed:
            start(); end("何？")
        end("【friend】雨だね。\\n雨だ")
        """)
    session = found.start(ASKED)["session"]
    FakeVoice.said = []
    assert [m["audio"] is None for m in found.say(session, "雨だ")["messages"]] == [False, True]
    assert FakeVoice.said == ["雨だね。"]


def test_finish_answers_at_once_and_claude_sums_the_round_up(played):
    found = played("""
        if closing:
            time.sleep(1)
            used("save_round", {"round_id": ID, "done": True}, {"saved": True})
            end("ok")
        """, PLAIN)
    session = found.start(ASKED)["session"]
    found.clock.now += timedelta(seconds=30)        # (the round's own start is the real time)
    found.say(session, "うん")
    said = found.clock.now
    asked = time.monotonic()
    assert found.end(session) == {"session": session, "messages": [], "ended": True} == found.end(session)
    assert time.monotonic() - asked < 0.8
    _closed(found)
    assert [turn[0][:11] for turn in found.asked()][2:] == ["The learner"]
    assert _saved(found)["ended"] == said.replace(microsecond=0).isoformat(timespec="seconds")
    assert os.path.exists(pr.session_path("ja", _saved(found)))
    assert not [n for n in os.listdir(found._folder()) if n.startswith("live-")]
    assert found.say(session, "まだ？")["ended"] and found.say("ffff", "x") is None and found.end("ffff") is None


def test_a_round_never_answered_leaves_nothing_and_costs_no_turn(played):
    found = played(PLAIN)
    found.end(found.start(ASKED)["session"])
    _closed(found)
    assert len(found.asked()) == 1 and _saved(found) is None


def test_an_old_round_done_again_is_never_removed(played):
    found = played("""
        used("save_round", {"round_id": ID}, {"saved": True}); end("雨だね。")
        """)
    pr.save("ja", found.id, start={"round": {"kind": "chat"}, "words": WORDS})
    path = pr._path("ja", found.id)
    data = json.load(open(path, encoding="utf-8"))
    data["started"] = (datetime.now() - timedelta(days=2)).isoformat(timespec="seconds")
    json.dump(data, open(path, "w", encoding="utf-8"))
    found.end(found.start(ASKED)["session"])
    _closed(found)
    assert _saved(found) == data


def test_a_quiet_round_is_closed_at_the_learners_last_message(played):
    found = played(PLAIN)
    session = found.start(ASKED)["session"]
    found.clock.now += timedelta(seconds=30)        # (the round's own start is the real time)
    found.say(session, "うん")
    last = found.clock.now
    found.clock.now += timedelta(minutes=14)
    assert found.sweep() and not found._rounds[session].closing
    found.clock.now += timedelta(minutes=2)
    found.sweep()
    _closed(found)
    assert _saved(found)["ended"] == last.replace(microsecond=0).isoformat(timespec="seconds")
    assert found.sweep() is False


def test_a_leftover_that_is_held_open_never_stops_a_round(played, monkeypatch):
    found, remove = played(PLAIN), os.remove
    os.makedirs(found._folder(), exist_ok=True)
    for name in ("live-0", "live-1.mcp.json"):
        open(os.path.join(found._folder(), name), "w").close()

    def held(path, *args, **kw):
        if str(path).endswith("live-0"):
            raise PermissionError(path)
        return remove(path, *args, **kw)
    monkeypatch.setattr(os, "remove", held)
    assert found.start(ASKED)["messages"] and not os.path.exists(os.path.join(found._folder(), "live-1.mcp.json"))


def test_a_new_round_closes_the_one_before_it(played):
    found = played(PLAIN)
    old = found.start(ASKED)["session"]
    new = found.start(ASKED)["session"]
    assert found.say(old, "まだ？") == {"session": old, "messages": [], "ended": True}
    assert found.say(new, "うん")["messages"]


def test_a_stop_ends_a_turn_and_marks_the_round_without_asking(played):
    found = played("""
        if resumed:
            time.sleep(60)
        """, PLAIN)
    session = found.start(ASKED)["session"]
    got = []
    turn = threading.Thread(target=lambda: got.append(found.say(session, "うん")))
    turn.start()
    while len(found.asked()) < 2:
        time.sleep(0.02)
    with pytest.raises(Refused) as busy:
        found.say(session, "ねえ")
    assert busy.value.status == 409
    found.stop()
    turn.join(10)
    assert got == [{"session": session, "messages": [], "ended": True}]
    assert _saved(found)["ended"] and len(found.asked()) == 2


def test_the_limit_is_said_and_ends_the_round(played):
    limit = "You've hit your session limit · resets 3pm"
    found = played(f"end({limit!r}, True)")
    with pytest.raises(Refused) as first:
        found.start(ASKED)
    assert first.value.status == 503 and str(first.value) == limit
    found = played(f"""
        if resumed:
            end({limit!r}, True)
        """, PLAIN)
    session = found.start(ASKED)["session"]
    answer = found.say(session, "うん")
    assert answer == {"session": session, "messages": [{"text": limit, "audio": None}], "ended": True}
    _closed(found)
    assert _saved(found)["ended"] and len(found.asked()) == 3


def test_a_voice_that_is_taken_or_slow_leaves_the_text(played, monkeypatch):
    found = played(PLAIN)
    FakeVoice.faults = 1
    first = found.start(ASKED)
    assert [m["audio"] for m in first["messages"]] == [None, None]
    monkeypatch.setattr(live, "TURN_S", 14)

    class Slow(FakeVoice):
        def __enter__(self):
            time.sleep(30)
    monkeypatch.setattr(voices, "Voice", Slow)
    asked = time.monotonic()
    assert found.say(first["session"], "うん")["messages"] == [{"text": "うん、傘ある？", "audio": None}]
    assert time.monotonic() - asked < 16


def test_a_voice_that_stands_still_holds_a_reply_only_a_while(played, monkeypatch):
    found, gone, answered = played(PLAIN), [], threading.Event()
    session = found.start(ASKED)["session"]
    monkeypatch.setattr(live, "VOICE_S", 1.0)

    class Stuck(FakeVoice):
        def __enter__(self):
            answered.wait(60)
            return self

        def __exit__(self, *_exc):
            gone.append(1)
    monkeypatch.setattr(voices, "Voice", Stuck)
    before = len(FakeVoice.said)
    assert found.say(session, "うん")["messages"] == [{"text": "うん、傘ある？", "audio": None}]
    assert not gone                                                 # (the voice still stood there)
    answered.set()
    _until(lambda: gone)
    assert len(FakeVoice.said) == before                            # (nobody waits for it any more: the voice is let go)


def test_a_message_sent_again_gets_the_answer_it_missed(played):
    """The phone lost the network while Claude answered: the same message, by its id, is no second one."""
    found = played(PLAIN)
    session = found.start(ASKED)["session"]
    first = found.say(session, "うん", "m1")
    assert found.say(session, "うん", "m1") == first and len(found.asked()) == 2
    assert found.say(session, "うん", "m2")["messages"] and len(found.asked()) == 3     # (said twice on purpose)
    assert found.say(session, "うん")["messages"] and len(found.asked()) == 4
    assert next(iter(found._rounds[session].kept.values())).said == 3


def test_a_message_sent_again_while_it_is_answered_waits_for_that_answer(played):
    found, got = played("""
        if resumed:
            time.sleep(2)
        """, PLAIN), []
    session = found.start(ASKED)["session"]
    turn = threading.Thread(target=lambda: got.append(found.say(session, "うん", "m1")))
    turn.start()
    _until(lambda: len(found.asked()) == 2)
    assert found.say(session, "うん", "m1")["messages"]
    turn.join(10)
    assert got[0]["messages"] and len(found.asked()) == 2


def test_a_message_that_failed_is_asked_again(played):
    found = played("""
        if resumed and not os.path.exists(LOG + "2"):
            open(LOG + "2", "w").close(); end("broken", True)
        """, PLAIN)
    session = found.start(ASKED)["session"]
    with pytest.raises(Refused):
        found.say(session, "うん", "m1")
    assert found.say(session, "うん", "m1")["messages"] and len(found.asked()) == 3


def test_a_round_closed_after_midnight_is_no_practice_that_day(played):
    """Silent since 23:50, closed at 00:05: Claude's last save, and what it saved in it, belong to the day before."""
    found = played("""
        if closing:
            sys.path.insert(0, ROOT)
            from app import practice_rounds as pr
            pr.save("ja", ID, notes=["late"], results=[{"word": "傘", "ok": True}], done=True, summary="ok")
            used("save_round", {"round_id": ID}, {"saved": True})
            end("Saved.")
        """, PLAIN)
    session = found.start(ASKED)["session"]
    found.say(session, "うん")
    last = datetime.now().replace(microsecond=0) - timedelta(days=1)
    path = pr._path("ja", found.id)
    data = _saved(found)
    data["started"] = data["saved"] = (last - timedelta(minutes=5)).isoformat()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    found._rounds[session].heard = last
    found._close_soon(found._rounds[session])
    _closed(found)
    data = _saved(found)
    assert data["session"]["summary"] == "ok"                       # (its last turn did save)
    assert {data["ended"], data["saved"], data["notes"][0]["at"], data["results"][0]["at"]} == {last.isoformat()}
    now = pr.progress("ja")
    assert now["last_practised"] == last.date().isoformat() and now["days_in_a_row"] == 1


def test_what_cannot_be_played_is_refused_before_claude_is_asked(played):
    for settings, status in (({"piyo_phone_claude": False}, 503), ({"target_language": "zh"}, 503)):
        with pytest.raises(Refused) as why:
            played(PLAIN, **settings).start(ASKED)
        assert why.value.status == status
    found = played(PLAIN)
    for wrong in ({"kind": "dictation"}, {"words": 21}, {"words": True}, {"role": 'x", y="'}, {"source": "all"},
                  {"model": "--help"}, {"model": ["x"]}):
        with pytest.raises(Refused) as why:
            found.start(dict(ASKED, **wrong))
        assert why.value.status == 400
    session = found.start(ASKED)["session"]
    for text in ("", "  ", None, "あ" * 4001):
        with pytest.raises(Refused):
            found.say(session, text)
    assert len(found.asked()) == 1


def test_a_learner_who_keeps_no_rounds_gets_none(played):
    found = played(PLAIN, practice_keep_rounds=False)
    session = found.start(ASKED)["session"]
    assert found.say(session, "うん")["messages"] and _saved(found) is None


def test_a_stop_while_a_line_is_read_aloud_ends_the_round_at_once(played, monkeypatch):
    found, reading = played(PLAIN), threading.Event()
    session = found.start(ASKED)["session"]

    class Slow(FakeVoice):
        def __enter__(self):
            reading.set()
            time.sleep(12)
    monkeypatch.setattr(voices, "Voice", Slow)
    threading.Thread(target=lambda: found.say(session, "うん")).start()
    assert reading.wait(20)
    asked = time.monotonic()
    found.stop()
    assert time.monotonic() - asked < 3 and found._rounds[session].closed and _saved(found)["ended"]


def test_a_round_that_outlives_a_stop_is_closed_afterwards(played):
    found = played(PLAIN)
    session = found.start(ASKED)["session"]
    found.say(session, "うん")
    with found._rounds[session].turn:
        found.stop(wait=0.1)
        assert not found._rounds[session].closed
    _closed(found)
    assert _saved(found)["ended"]


def test_the_learners_last_word_ends_the_round_not_the_answer_to_it(played, monkeypatch):
    found = played(PLAIN)
    session, ask = found.start(ASKED)["session"], found._ask

    def slow(*given):
        found.clock.now += timedelta(minutes=2)
        return ask(*given)
    monkeypatch.setattr(found, "_ask", slow)
    found.clock.now += timedelta(seconds=30)        # (the round's own start is the real time)
    said = found.clock.now
    found.say(session, "うん")
    found.clock.now += timedelta(minutes=16)
    found.sweep()
    _closed(found)
    assert _saved(found)["ended"] == said.replace(microsecond=0).isoformat(timespec="seconds")


@pytest.mark.parametrize("answers", [0, 1])
def test_a_second_round_in_the_same_talk_ends_the_first_or_leaves_no_trace_of_it(played, answers):
    second = pr.new_id()
    body = f"""
        if asked == "復習":
            used("practice_start", {{}}, {{"round_id": {second!r}, "round": {{"kind": "review"}}, "round_words": WORDS}})
            end("はい")
        """
    found = played(body, PLAIN)
    session = found.start(ASKED)["session"]
    for _ in range(answers):
        found.say(session, "うん")
    found.clock.now += timedelta(minutes=5)
    changed = found.clock.now
    found.say(session, "復習")
    found.clock.now += timedelta(minutes=5)
    found.say(session, "うん")
    found.end(session)
    _closed(found)
    first = _saved(found)
    assert first["ended"] == changed.replace(microsecond=0).isoformat(timespec="seconds") if answers else first is None
    assert pr._read(pr._path("ja", second), "ja")["ended"]
    closing = found.asked()[-1][0]                  # (what it isn't asked to save, it doesn't end)
    assert second in closing and (found.id in closing) == bool(answers)


def test_a_round_that_could_not_be_saved_is_saved_as_it_closes(played, monkeypatch):
    found, save = played(PLAIN), pr.save
    monkeypatch.setattr(pr, "save", lambda *_a, **_k: (_ for _ in ()).throw(OSError("held open")))
    session = found.start(ASKED)["session"]
    found.say(session, "うん")
    monkeypatch.setattr(pr, "save", save)
    found.end(session)
    _closed(found)
    assert _saved(found)["ended"]


def test_a_turn_that_took_too_long_closes_the_round_without_another(played, monkeypatch):
    found = played("""
        if resumed:
            time.sleep(60)
        """, PLAIN)
    session = found.start(ASKED)["session"]
    monkeypatch.setattr(live, "TURN_S", 2)
    assert found.say(session, "うん")["ended"]
    _closed(found)
    assert len(found.asked()) == 2 and _saved(found)["ended"]


def test_what_is_japanese_enough_to_read_aloud():
    assert live.spoken("【friend】傘、持ってる？") == "傘、持ってる？"
    assert live.spoken("傘 = umbrella, something you hold") is None
    assert live.spoken("！？") is None
    assert live.spoken("穴があく（あながあく）") == "穴があく" and live.spoken("（えっ）") == "（えっ）"
